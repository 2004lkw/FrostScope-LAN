"""Compose integration fixture. Only the throwaway dashboard container serves assets."""

import socket
import tempfile
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from frostscope import scope, screenshots, store
from frostscope.app import create

ip = str(scope.private(socket.gethostbyname(socket.gethostname())))
hits = []


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        hits.append(self.path)
        assert not self.headers.get("Cookie")
        kind, body = {
            "/": (
                "text/html",
                b'<link href="/screen.css" rel="stylesheet"><body>Example<script src="/app.js"></script><img src="/api/delete.png"></body>',
            ),
            "/screen.css": ("text/css", b"html.captured {background:rgb(37, 136, 200)}"),
            "/app.js": (
                "application/javascript",
                b"document.documentElement.className='captured';fetch('/change',{method:'POST'})",
            ),
        }[self.path]
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Set-Cookie", "test=must-not-return")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        hits.append("POST")
        self.send_error(403)


with ThreadingHTTPServer((ip, 0), Page) as server, tempfile.TemporaryDirectory() as root:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_port
    app = create(root, "local-test-password")
    pics = app.extensions["screenshots"]
    assert pics.available()
    with pics.store.open(True) as db:
        store.put(db, "settings", dict(ranges=ip, ports=str(port), scheduled=False))
        store.record(
            db,
            ip,
            port,
            dict(url=f"http://{ip}:{port}/", code=200, title="Test", mime="text/html"),
            None,
            2,
        )
    url = f"http://{ip}:{port}/"
    # Exercise the complete queue and authenticated PNG endpoint.
    c = app.test_client()
    c.environ_base["HTTP_X_FROSTSCOPE"] = "1"
    assert c.post("/api/login", json={"password": "local-test-password"}).status_code == 200
    assert c.post("/api/sites/1/preview", json={}).json["busy"]
    with pics.lock:
        info = c.get("/api/sites/1/preview").json
    if not info["captured"]:
        print(info, hits, flush=True)
        raise AssertionError("Screenshot did not complete")
    png = c.get("/api/sites/1/screenshot").data
    assert png.startswith(screenshots.PNG)
    packed = b""
    offset = 8
    while offset < len(png):
        n = int.from_bytes(png[offset : offset + 4], "big")
        if png[offset + 4 : offset + 8] == b"IDAT":
            packed += png[offset + 8 : offset + 8 + n]
        offset += 12 + n
    assert zlib.decompress(packed)[1:4] == bytes([37, 136, 200])
    assert sorted(hits) == ["/", "/app.js", "/screen.css"], hits
    server.shutdown()
    print(
        "Chromium rendered JavaScript and CSS to the expected pixels without cookies or unsafe requests."
    )
