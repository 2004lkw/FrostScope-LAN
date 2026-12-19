import asyncio
import io
import tempfile
import unittest
from unittest.mock import patch

from frostscope import probe, scope, store
from frostscope.app import create


class ScopeTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(len(scope.ips(scope.DEFAULTS["ranges"])), 254)
        self.assertEqual(len(scope.ports(scope.DEFAULTS["ports"])), 16)
        self.assertEqual(len(scope.plan(scope.DEFAULTS)), 254 * 16)

    def test_target(self):
        cfg = dict(scope.DEFAULTS, exclude="192.168.50.1 192.168.50.3:443")
        pairs = scope.plan(cfg, dict(ranges="192.168.50.1-192.168.50.3", ports="442-443,443"))
        self.assertEqual(
            set(pairs), {("192.168.50.2", 442), ("192.168.50.2", 443), ("192.168.50.3", 442)}
        )
        for ip in (
            "127.0.0.1",
            "198.51.100.1",
            "169.254.169.254",
            "192.168.51.1",
            "::1",
            "192.168.50.0/16",
        ):
            with self.assertRaises(ValueError):
                scope.plan(cfg, dict(ranges=ip, ports="80"))
        for invalid in ("9100", "0", "65536", "1-65535", "-1", ""):
            with self.assertRaises(ValueError):
                scope.ports(invalid)

    def test_preview(self):
        title, doc, admin = probe.read_page(
            b"""<html><title>Pi-hole</title><body><script>evil()</script>
        <a href="/admin/" onclick="steal()">Enter</a><img src="http://example.test">
        <input value="secret"><p style="background:url(bad)">Example</p></body></html>""",
            "text/html",
            True,
        )
        self.assertEqual(title, "Pi-hole")
        self.assertTrue(admin)
        self.assertIn("Enter", doc)
        for term in ("script", "evil", "onclick", "http", "bad", "secret"):
            self.assertNotIn(term, doc)


class LocalHTTP(unittest.IsolatedAsyncioTestCase):
    async def test_root_and_approved_link(self):
        async def serve(reader, writer):
            req = await reader.readuntil(b"\r\n\r\n")
            if b"GET /admin/" in req:
                writer.write(
                    b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n<html><title>Console</title></html>"
                )
            else:
                writer.write(
                    b'HTTP/1.1 404 Not found\r\nContent-Type: text/html\r\n\r\n<html><title>Pi-hole</title><a href="/admin/">Enter</a></html>'
                )
            await writer.drain()
            writer.close()

        server = await asyncio.start_server(serve, "127.0.0.1", 0)
        async with server:
            r = await probe.check(
                "127.0.0.1", server.sockets[0].getsockname()[1], scope.DEFAULTS, "http"
            )
        self.assertEqual(r["code"], 404)
        self.assertTrue(r["landing"].endswith("/admin/"))
        self.assertEqual(r["title"], "Console")


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("frostscope.names.lookup", return_value=""))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.app = create(self.root, "test-passphrase-only")
        self.c = self.app.test_client()
        self.c.environ_base["HTTP_X_FROSTSCOPE"] = "1"
        self.c.post("/api/login", json={"password": "test-passphrase-only"})
        self.post("settings", dict(scheduled=False, ranges="192.168.50.1-192.168.50.2", ports="80"))

    def post(self, route, data):
        r = self.c.post("/api/" + route, json=data)
        self.assertEqual(r.status_code, 200, r.data)
        return r.json

    def state(self):
        return self.c.get("/api/state").json

    def scan(self, hit=True, **data):
        async def fake(ip, port, cfg, prefer=None):
            return (
                dict(url="http://" + ip + "/", title="Printer", code=401, preview="test")
                if hit
                else None
            )

        with (
            patch.object(probe, "check", fake),
            patch("frostscope.reachability.ping", return_value=("reply", 1)),
        ):
            self.post("scan", data)
            self.app.extensions["jobs"].worker.join(4)
        self.assertEqual(self.state()["runs"][0]["state"], "completed")

    def test_history(self):
        self.scan()
        a, b = self.state()["sites"]
        self.post("sites/" + str(b["id"]), {"favorite": True, "label": "Laser", "excluded": True})
        self.scan(False, mode="targeted", ranges=a["ip"], ports="80")
        self.assertEqual(self.state()["sites"][0]["state"], "missing")
        self.scan(False)
        current = self.state()["sites"]
        self.assertEqual(current[0]["state"], "offline")
        self.assertTrue(current[1]["excluded"])
        self.assertEqual(current[1]["checks"], 1)
        self.scan()
        with store.Store(self.root).open() as db:
            saved = store.directory(db)
            self.assertEqual(saved[0]["state"], "online")
            self.assertEqual(saved[1]["label"], "Laser")
        self.post("settings", {"previews": False})
        self.assertFalse(self.state()["sites"][0]["has_preview"])
        self.assertTrue(self.c.get("/api/backup").data.startswith(b"SQLite format"))

    def test_scope_guards(self):
        self.assertEqual(self.app.test_client().get("/api/state").status_code, 401)
        self.assertEqual(
            self.c.post("/api/scan", headers={"X-FrostScope": "bad"}, json={}).status_code, 403
        )
        self.assertEqual(self.c.get("/api/pihole").status_code, 404)
        self.assertEqual(
            self.c.post(
                "/api/scan", json=dict(mode="targeted", ranges="10.1.2.3", ports="80")
            ).status_code,
            400,
        )
        self.assertEqual(self.c.post("/api/settings", json={"interval": 0}).status_code, 400)
        self.assertFalse(self.state()["settings"]["scheduled"])

    def test_import_and_safe_exports(self):
        data = b"Endpoint,Page title or device,HTTP status at /,Scan date (local)\nhttp://192.168.50.1/,=unsafe<script>,200,2025-12-17\n"

        def upload(x):
            return self.c.post("/api/import", data={"csv": (io.BytesIO(x), "sample.csv")})

        self.assertEqual(upload(data).json["added"], 1)
        self.assertEqual(upload(data).json["added"], 0)
        self.assertEqual(upload(data.replace(b"192.168.50.1", b"example.org")).status_code, 400)
        self.assertEqual(self.state()["sites"][0]["state"], "historical")
        for fmt in ("csv", "html"):
            result = self.c.post("/api/export", json={"format": fmt, "ids": [1]}).data
            self.assertIn(b"192.168.50.1", result)
            if fmt == "csv":
                self.assertIn(b"'=unsafe", result)
            else:
                self.assertNotIn(b"<script>", result)
                self.assertIn(b'target="_blank"', result)
