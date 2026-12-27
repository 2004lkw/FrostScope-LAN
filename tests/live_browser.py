"""Compose integration fixture. Only the throwaway dashboard container serves assets."""

import datetime
import ipaddress
import socket
import ssl
import tempfile
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from frostscope import scope, screenshots, store
from frostscope.app import create

ip = str(scope.private(socket.gethostbyname(socket.gethostname())))
hits = []


def corner(png):
    packed = b""
    offset = 8
    while offset < len(png):
        n = int.from_bytes(png[offset : offset + 4], "big")
        if png[offset + 4 : offset + 8] == b"IDAT":
            packed += png[offset + 8 : offset + 8 + n]
        offset += 12 + n
    return zlib.decompress(packed)[1:4]


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        hits.append(self.path)
        assert not self.headers.get("Cookie")
        kind, body = {
            "/": (
                "text/html",
                b'<link href="/screen.css" rel="stylesheet"><body>Example<script src="/app.js"></script><img src="/api/delete.png"></body>',
            ),
            "/ui,/login.html": (
                "text/html",
                b'<link rel="stylesheet" href="/res/jquery_api/theme.css">'
                b'<body>Loading...<script src="/res/jquery_api/widget.js"></script></body>',
            ),
            "/res/jquery_api/widget.js": (
                "application/x-javascript",
                b"""fetch('/res/lang.js').then(r=>r.text()).then(title=>setTimeout(()=>{
                  history.replaceState(null,'','/login');
                  document.body.innerHTML='<label>'+title+'<input type="text"></label>';
                  document.documentElement.className='loaded';
                },1450))""",
            ),
            "/res/jquery_api/theme.css": (
                "text/css",
                b"html.loaded {background:rgb(25, 145, 155)}",
            ),
            "/res/lang.js": ("text/plain", b"Sign in"),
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
    assert pics.available() and pics.version == "0.8.0"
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
    assert not screenshots.blank_image(png)
    assert corner(png) == bytes([37, 136, 200])
    assert sorted(hits) == ["/", "/app.js", "/screen.css"], hits
    server.shutdown()
    print(
        "Chromium rendered JavaScript and CSS to the expected pixels without cookies or unsafe requests."
    )

# Self-signed device with a delayed JavaScript login and a dynamic translation.
# All names, images, and key material live only in the throwaway container.
with ThreadingHTTPServer((ip, 0), Page) as server, tempfile.TemporaryDirectory() as root:
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "test.invalid")])
    stamp = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(stamp - datetime.timedelta(minutes=1))
        .not_valid_after(stamp + datetime.timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(ip))]), False)
        .sign(key, hashes.SHA256())
    )
    pem = Path(root) / "test.pem"
    pem.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        + cert.public_bytes(serialization.Encoding.PEM)
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(pem)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app = create(root, "test-image-capture")
    pics = app.extensions["screenshots"]
    port = server.server_port
    with pics.store.open(True) as db:
        store.put(db, "settings", dict(ranges=ip, ports=f"80,{port}", scheduled=False))
        store.record(
            db,
            ip,
            80,
            dict(
                url=f"http://{ip}/",
                code=302,
                title="Example",
                mime="text/html",
                landing=f"https://{ip}:{port}/ui,/login.html",
                landing_code=200,
                landing_mime="text/html",
            ),
            None,
            2,
        )
    c = app.test_client()
    c.environ_base["HTTP_X_FROSTSCOPE"] = "1"
    assert c.post("/api/login", json={"password": "test-image-capture"}).status_code == 200
    preview = "/api/sites/1/preview"
    hits.clear()
    assert c.post(preview, json={}).json["busy"]
    with pics.lock:
        status = c.get(preview).json
    assert not hits and not status["captured"] and "Certificate verification" in status["error"], status
    assert c.post("/api/settings", json={"screenshot_auto_trust": True}).status_code == 200
    assert c.post(preview, json={"force": True}).json["busy"]
    with pics.lock:
        status = c.get(preview).json
    assert status["captured"], (status, hits)
    png = c.get("/api/sites/1/screenshot").data
    assert not screenshots.blank_image(png)
    assert corner(png) == bytes([25, 145, 155])
    assert sorted(hits) == [
        "/res/jquery_api/theme.css",
        "/res/jquery_api/widget.js",
        "/res/lang.js",
        "/ui,/login.html",
    ], hits
    server.shutdown()
    print("Self-signed device verified with trust off and on. The PNG shows the delayed login.")
