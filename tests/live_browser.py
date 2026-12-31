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

from frostscope import VERSION, renderer, scope, screenshots, store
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
        assert not self.headers.get("Authorization")
        if self.path in ("/api/users/admin/check", "/api/users/self"):
            self.send_response(204 if self.path.endswith("/check") else 401)
            self.send_header("Set-Cookie", "example=must-not-return")
            self.end_headers()
            return
        if self.path == "/webpack/shell/page:bootstrap.js":
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript")
            self.end_headers()
            self.wfile.write(b"/*" + b"x" * screenshots.MAX_WIRE + b"*/")
            self.wfile.write(b"""
                (async()=>{
                    const settings=await (await fetch("/api/settings/public")).json();
                    const status=await (await fetch("/api/status")).json();
                    const setup=await fetch("/api/users/admin/check");
                    if(settings.ready&&status.ready&&setup.status===204&&!document.cookie){
                        document.documentElement.style.background='rgb(31,114,187)';
                        document.body.innerHTML='<h1>Login</h1><input type="password">';
                    }
                })()
            """)
            return
        if self.path in ("/begin", "/continue", "/loop"):
            status, location = {
                "/begin": (301, "splash"),
                "/continue": (307, "/signin/?next=%2F#/login"),
                "/loop": (302, "/loop"),
            }[self.path]
            self.send_response(status)
            self.send_header("Location", location)
            self.end_headers()
            return
        kind, body = {
            "/portal-sample": (
                "text/html",
                b'<title>Portainer</title><body ng-app="portainer">Loading...'
                b'<script src="/webpack/shell/page:bootstrap.js"></script></body>',
            ),
            "/console-sample": (
                "text/html",
                b"""<title>UniFi OS</title><body>Loading...
                <script src="/assets/ui.ab1234fe.js"></script></body>""",
            ),
            "/console-login": (
                "text/html",
                b"""<title>UniFi OS</title><body><svg width="100" height="100"></svg>
                <script src="/assets/ui.ab1234fe.js"></script></body>""",
            ),
            "/assets/ui.ab1234fe.js": (
                "application/javascript",
                b"""(async()=>{
                    const user=await fetch("/api/users/self");
                    if(location.pathname==="/console-sample"&&user.status===401){
                        location.replace("/console-login");
                        return;
                    }
                    const again=await fetch("/api/users/self?_=12345678");
                    const brand=await (await fetch("/api/system")).json();
                    if(brand.ready&&user.status===401&&again.status===401&&!(await user.text())){
                        setTimeout(()=>{
                            document.documentElement.style.background='rgb(37,130,143)';
                            document.body.innerHTML='<h1>Sign in</h1><input type="password">';
                        },3800);
                    }
                })()""",
            ),
            "/api/system": ("application/json", b'{"ready":true}'),
            "/api/settings/public": ("application/json", b'{"ready":true}'),
            "/api/status": ("application/json", b'{"ready":true}'),
            "/splash": (
                "text/html",
                b'<meta http-equiv="refresh" content="4;url=/portal"><body>Welcome</body>',
            ),
            "/portal": (
                "text/html",
                b'<body>Starting application<script>setTimeout(()=>location.replace("continue"),2450)</script>',
            ),
            "/signin/?next=%2F": (
                "text/html",
                b'<link rel="stylesheet" href="login.css"><body>Loading...'
                b'<script>if(location.hash==="#/login")setTimeout(()=>{'
                b'document.body.innerHTML="<h1>Sign in</h1><input type=password>";'
                b'document.documentElement.className="login"},1200)</script></body>',
            ),
            "/signin/login.css": ("text/css", b"html.login {background:rgb(66, 177, 238)}"),
            "/blocked": ("text/html", b'<body>Start<script>location.replace("/logout")</script>'),
            "/missing": ("text/html", b'<body style="background:rgb(62,83,170)">Not found</body>'),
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
        self.send_response(404 if self.path == "/missing" else 200)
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
    assert pics.available() and pics.managed and pics.navigation and not pics.issue
    assert pics.image == renderer.IMAGE and pics.revision
    assert pics.version == (VERSION if renderer.RELEASE else renderer.IMAGE)
    print("Isolated capture ready.", pics.image, pics.version, "Signed bundle", bool(renderer.RELEASE))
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
    assert not c.get("/api/sites/1/preview").json["busy"]
    assert not hits
    assert pics.start_next()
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
    assert not pics.start_next()
    hits.clear()
    with pics.store.open(True) as db:
        db.execute("UPDATE sites SET url=?,code=404", (url + "missing",))
    assert pics.start_next()
    with pics.lock:
        assert corner(c.get("/api/sites/1/screenshot").data) == bytes([62, 83, 170]), hits
    assert hits == ["/missing"], hits
    print("The queue captured a known HTML error page without a preview request.")
    hits.clear()
    with pics.store.open(True) as db:
        db.execute("UPDATE sites SET url=?,code=301", (url + "begin",))
    assert pics.start_next()
    with pics.lock:
        info = c.get("/api/sites/1/preview").json
    assert info["captured"] and not info["error"], (info, hits)
    final = c.get("/api/sites/1/screenshot").data
    assert corner(final) == bytes([66, 177, 238]), hits
    assert hits == [
        "/begin",
        "/splash",
        "/portal",
        "/continue",
        "/signin/?next=%2F",
        "/signin/login.css",
    ], hits
    print("Chromium followed HTTP, delayed meta, JavaScript and fragment routes to a rendered login.")
    for path, reason in [("loop", "kept redirecting"), ("blocked", "permitted preview scope")]:
        hits.clear()
        with pics.store.open(True) as db:
            db.execute("UPDATE sites SET url=?", (url + path,))
            db.execute("UPDATE screenshots SET url=?,attempt=0", (url + path,))
        assert c.post("/api/sites/1/preview", json={"force": True}).json["busy"]
        with pics.lock:
            info = c.get("/api/sites/1/preview").json
        assert reason in info["error"], (info, hits)
        assert hits == ["/" + path], hits
        assert c.get("/api/sites/1/screenshot").data == final
    for path, color, expected in [
        (
            "portal-sample",
            (31, 114, 187),
            [
                "/webpack/shell/page:bootstrap.js",
                "/api/settings/public",
                "/api/status",
                "/api/users/admin/check",
            ],
        ),
        (
            "console-sample",
            (37, 130, 143),
            [
                "/assets/ui.ab1234fe.js",
                "/api/users/self",
                "/console-login",
                "/api/users/self",
                "/api/system",
            ],
        ),
        # New captures have a fresh cache, even for the same origin and asset.
        ("console-login", (37, 130, 143), ["/assets/ui.ab1234fe.js", "/api/users/self", "/api/system"]),
    ]:
        hits.clear()
        with pics.store.open(True) as db:
            db.execute("UPDATE sites SET url=?,code=200", (url + path,))
        assert pics.start_next()
        with pics.lock:
            info = c.get("/api/sites/1/preview").json
        assert info["captured"] and not info["error"], (info, hits)
        assert hits == ["/" + path, *expected], hits
        assert corner(c.get("/api/sites/1/screenshot").data) == bytes(color), hits
    print("Isolated login pages rendered after public startup reads and a large script.")
    server.shutdown()
    print(
        "Chromium rendered JavaScript and CSS to the expected pixels without cookies or unsafe requests."
    )


class Start(BaseHTTPRequestHandler):
    def do_GET(self):
        hits.append("/start")
        self.send_response(302)
        self.send_header("Location", f"https://{ip}:{port}/ui,/login.html")
        self.end_headers()


# Self-signed device with a delayed JavaScript login and a dynamic translation.
# All names, images, and key material live only in the throwaway container.
with (
    ThreadingHTTPServer((ip, 0), Page) as server,
    ThreadingHTTPServer((ip, 0), Start) as start,
    tempfile.TemporaryDirectory() as root,
):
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
    initial = start.server_port
    threading.Thread(target=start.serve_forever, daemon=True).start()
    with pics.store.open(True) as db:
        store.put(db, "settings", dict(ranges=ip, ports=f"{initial},{port}", scheduled=False))
        store.record(
            db,
            ip,
            initial,
            dict(
                url=f"http://{ip}:{initial}/",
                code=302,
                title="Example",
                mime="text/html",
                landing=f"https://{ip}:{port}/stale.html",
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
    assert pics.start_next()
    with pics.lock:
        status = c.get(preview).json
    assert (
        hits == ["/start"] and not status["captured"] and "Certificate verification" in status["error"]
    ), status
    hits.clear()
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
        "/start",
        "/ui,/login.html",
    ], hits
    server.shutdown()
    start.shutdown()
    print("Self-signed device verified with trust off and on. The PNG shows the delayed login.")
