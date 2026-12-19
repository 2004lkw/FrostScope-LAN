import tempfile
import unittest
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
