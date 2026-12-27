import gzip
import struct
import tempfile
import unittest
import zlib
from unittest.mock import patch

from frostscope import screenshots, store
from frostscope.app import create

IP = "192.168.50.3"
URL = "http://" + IP + "/"
PREVIEW = "/api/sites/1/preview"
IMAGE = "/api/sites/1/screenshot"


class BrowserTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        app = create(tmp.name, "website-preview-test")
        self.c = app.test_client()
        self.c.environ_base["HTTP_X_FROSTSCOPE"] = "1"
        self.c.post("/api/login", json={"password": "website-preview-test"})
        self.images = app.extensions["screenshots"]
        with self.images.store.open(True) as db:
            store.put(db, "settings", dict(scheduled=False))
            store.record(
                db, IP, 80, dict(url=URL, title="Test", code=200, preview="<p>Test</p>"), None, 2
            )
        self.render = self.enterContext(
            patch.object(screenshots, "render", return_value=screenshots.PNG + b"fixture")
        )
        self.available = self.enterContext(patch.object(self.images, "available", return_value=True))

    def test_same_origin_static_assets_only(self):
        self.assertTrue(screenshots.resource(URL, URL, "document"))
        self.assertTrue(screenshots.resource(URL, URL + "assets/app.min.js?v=3", "script"))
        for tail in (
            "../x.png",
            "api/list.json",
            "api/reset.png",
            "exec",
            "index.html",
            "file.js?token=thing",
            "../",
            "foo%2Ejs",
            "config.js?type=delete&action=run",
        ):
            self.assertFalse(screenshots.resource(URL, URL + tail, "image"))
        for url in (
            "https://example.com/a.js",
            "http://192.168.50.3:9000/a.js",
            "file:///a.js",
            URL + "page",
        ):
            self.assertFalse(screenshots.resource(URL, url, "document"))
            self.assertFalse(screenshots.resource(URL, url, "script"))

    def test_no_arbitrary_urls_and_manual_approval(self):
        anon = self.c.application.test_client()
        self.assertEqual(anon.get(IMAGE).status_code, 401)
        self.assertEqual(self.c.post(PREVIEW, json={"url": URL}).status_code, 400)
        self.assertEqual(self.c.post(PREVIEW, json={}, headers={"X-FrostScope": "0"}).status_code, 403)
        self.available.return_value = False
        self.assertEqual(self.c.post(PREVIEW, json={}).json["excerpt"], "<p>Test</p>")
        self.available.return_value = True
        self.c.post("/api/settings", json={"screenshot_mode": "manual"})
        self.assertFalse(self.c.post(PREVIEW, json={}).json["busy"])
        self.render.assert_not_called()
        self.assertTrue(self.c.post(PREVIEW, json={"force": True}).json["busy"])
        with self.images.lock:
            self.assertEqual(self.c.get(IMAGE).data, self.render.return_value)
        self.assertNotIn(b"fixture", self.c.get("/api/state").data)
        self.assertTrue(self.c.post(PREVIEW, json={"blocked": True}).json["blocked"])
        self.assertEqual(self.c.get(IMAGE).status_code, 404)
        self.assertFalse(self.c.post(PREVIEW, json={"force": True}).json["busy"])

    def test_cache_offline_and_exclusions(self):
        self.c.post(PREVIEW, json={})
        with self.images.lock:
            self.assertTrue(self.c.get(PREVIEW).json["captured"])
        self.c.post(PREVIEW, json={})
        self.render.assert_called_once()
        with self.images.store.open(True) as db:
            db.execute("UPDATE screenshots SET attempt=0")
        self.render.side_effect = TimeoutError
        self.c.post(PREVIEW, json={"force": True})
        with self.images.lock:
            self.assertTrue(self.c.get(PREVIEW).json["error"])
        with self.images.store.open(True) as db:
            db.execute("UPDATE sites SET state='offline'")
        self.assertEqual(self.c.get(IMAGE).status_code, 200)
        self.assertFalse(self.c.post(PREVIEW, json={"force": True}).json["eligible"])
        self.c.post("/api/settings", json={"exclude": IP})
        self.assertEqual(self.c.get(IMAGE).status_code, 404)
        self.c.post("/api/settings", json={"previews": False})
        with self.images.store.open() as db:
            self.assertFalse(db.execute("SELECT * FROM screenshots").fetchall())

    def test_appliance_assets_are_not_actions(self):
        for kind, path in (
            ("script", "res/jquery_api/lib/jquery.js"),
            ("stylesheet", "res/jquery_api/dist/theme.css"),
            ("xhr", "res/i18n/en/messages.js"),
            ("image", "res/images/i_password.png"),
            ("image", "res/images/input_password.png"),
            ("image", "res/images/loginBtn_enable.png"),
        ):
            self.assertTrue(screenshots.resource(URL, URL + path, kind), path)
        for kind, path in (
            ("xhr", "res/jquery_api/list.json"),
            ("script", "res/jquery_api/api/theme.js"),
            ("script", "res/jquery_api/reset.js"),
            ("image", "res/images/i_password.png?token=example"),
            ("image", "res/images/i_password.png?foo=1"),
            ("image", "api/images/loginBtn_enable.png"),
            ("image", "res/images/enable.png"),
        ):
            self.assertFalse(screenshots.resource(URL, URL + path, kind), path)

    def test_tls_setting_defaults_off_and_changes_reset_failure_delay(self):
        self.assertIs(self.c.get("/api/state").json["settings"]["screenshot_auto_trust"], False)
        self.assertEqual(
            self.c.post("/api/settings", json={"screenshot_auto_trust": "true"}).status_code, 400
        )
        landing = "https://" + IP + "/ui,/login.html"
        with self.images.store.open(True) as db:
            db.execute("UPDATE sites SET code=302,landing=?,landing_code=200", (landing,))
        self.render.side_effect = screenshots.CaptureError("Certificate verification failed.")
        self.assertTrue(self.c.post(PREVIEW, json={}).json["busy"])
        with self.images.lock:
            self.assertIn("Certificate verification", self.c.get(PREVIEW).json["error"])
        self.assertIs(self.render.call_args.args[-1], False)
        self.assertEqual(self.render.call_args.args[0], landing)
        self.render.side_effect = None
        for trust in [True, False]:
            self.assertEqual(
                self.c.post("/api/settings", json={"screenshot_auto_trust": trust}).status_code, 200
            )
            self.assertTrue(self.c.post(PREVIEW, json={"force": True}).json["busy"])
            with self.images.lock:
                self.assertEqual(self.c.get(IMAGE).data, self.render.return_value)
            self.assertIs(self.render.call_args.args[-1], trust)

    def test_verified_and_opt_in_tls_are_separate(self):
        url = "https://" + IP + "/"
        with patch.object(screenshots.http.client, "HTTPSConnection") as connection:
            connection.return_value.getresponse.return_value.status = 200
            connection.return_value.getresponse.return_value.getheader.side_effect = lambda k, d="": {
                "Content-Type": "text/html",
                "Content-Encoding": "gzip",
            }.get(k, d)
            connection.return_value.getresponse.return_value.read.return_value = gzip.compress(
                b"<html>Example</html>"
            )
            for trust in (False, True, False):
                self.assertEqual(
                    screenshots.fetch(url, "document", 1, trust)[1], b"<html>Example</html>"
                )
                tls = connection.call_args.kwargs["context"]
                self.assertEqual(tls.check_hostname, not trust)
                self.assertEqual(
                    tls.verify_mode,
                    screenshots.ssl.CERT_NONE if trust else screenshots.ssl.CERT_REQUIRED,
                )

    def test_solid_color_capture_cannot_replace_the_last_image(self):
        # Black and white screens can use any of the five PNG row filters.
        header = struct.pack(">IIBBBBB", 1280, 800, 8, 2, 0, 0, 0)

        def image(lines):
            def chunk(name, content):
                return (
                    struct.pack(">I", len(content))
                    + name
                    + content
                    + struct.pack(">I", zlib.crc32(name + content))
                )

            return (
                screenshots.PNG
                + chunk(b"IHDR", header)
                + chunk(b"IDAT", zlib.compress(lines))
                + chunk(b"IEND", b"")
            )

        lines = b"".join(bytes([i % 5]) + bytes(1280 * 3) for i in range(800))
        self.assertTrue(screenshots.blank_image(image(lines)))
        self.assertFalse(screenshots.blank_image(image(lines[:-1] + b"X")))
        with self.assertRaises(ValueError):
            screenshots.blank_image(image(lines[:-1]))

    def test_upload_is_scoped_and_pinned_until_removed(self):
        raw = struct.pack(">HH", 2, 1) + bytes([120, 80, 60, 255, 1, 2, 3, 255])

        def upload(content):
            return self.c.post(IMAGE, data=content, content_type="application/octet-stream")

        self.available.return_value = False
        self.assertEqual(upload(b"").status_code, 400)
        self.assertEqual(upload(raw + b"extra").status_code, 400)
        self.assertEqual(upload(struct.pack(">HH", 1601, 1) + bytes(1601 * 4)).status_code, 400)
        self.assertEqual(self.c.post(IMAGE, json={}).status_code, 415)
        self.assertTrue(upload(raw).json["uploaded"])
        img = self.c.get(IMAGE)
        self.assertEqual(img.mimetype, "image/png")
        self.assertEqual(img.data[16:24], struct.pack(">II", 2, 1))
        self.assertEqual(zlib.decompress(img.data[41:-16]), bytes([0, 120, 80, 60, 1, 2, 3]))
        self.available.return_value = True
        self.assertFalse(self.c.post(PREVIEW, json={"force": True}).json["eligible"])
        self.render.assert_not_called()
        self.assertFalse(self.c.post(PREVIEW, json={"blocked": False}).json["uploaded"])
        self.assertEqual(self.c.get(IMAGE).status_code, 404)
        self.c.post(PREVIEW, json={"blocked": True})
        self.assertEqual(upload(raw).status_code, 400)
        self.c.post(PREVIEW, json={"blocked": False})
        self.c.post("/api/settings", json={"exclude": IP})
        self.assertEqual(upload(raw).status_code, 400)
        self.c.post("/api/settings", json={"exclude": "", "previews": False})
        self.assertEqual(upload(raw).status_code, 400)
