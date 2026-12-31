import base64
import gzip
import io
import json
import struct
import tempfile
import threading
import unittest
import zlib
from unittest.mock import MagicMock, patch

from frostscope import scope, screenshots, store
from frostscope.app import create

IP = "192.168.50.3"
URL = "http://" + IP + "/"
PREVIEW = "/api/sites/1/preview"
IMAGE = "/api/sites/1/screenshot"


class NavigationTests(unittest.TestCase):
    def test_versioned_login_files_have_literal_path_and_type_exceptions(self):
        stamp = "?timeVersion=1234567890123"
        for path, kind in (("css/reset.css", "stylesheet"), ("js/CGI-API.js", "script")):
            self.assertTrue(screenshots.resource(URL, URL + path + stamp, kind))
            for suffix in ("", "?action=1", stamp + "&action=1", "?timeVersion=doit"):
                self.assertFalse(screenshots.resource(URL, URL + path + suffix, kind))
            self.assertFalse(screenshots.resource(URL, URL + path + stamp, "fetch"))
            self.assertFalse(screenshots.resource(URL, URL + "other/" + path + stamp, kind))
            self.assertFalse(
                screenshots.resource(URL, URL.replace("http:", "https:") + path + stamp, kind)
            )

    def test_only_static_connections_are_reused_within_one_capture(self):
        def connection():
            conn = MagicMock()
            response = conn.getresponse.return_value
            response.status = 200
            response.will_close = False
            response.getheader.side_effect = {
                "Content-Type": "application/javascript",
                "Content-Encoding": "gzip",
                "Set-Cookie": "ignored",
            }.get
            response.read.return_value = gzip.compress(b"example")
            return conn

        first, second, separate, replacement = (connection() for _ in range(4))
        with patch.object(
            screenshots.http.client, "HTTPConnection", side_effect=[first, second, separate, replacement]
        ) as connect:
            with screenshots.asset_connections() as idle:
                for name in ("one.js", "two.js"):
                    self.assertEqual(
                        screenshots.fetch(URL + name, "script", 3, idle=idle)[1], b"example"
                    )
                self.assertEqual(connect.call_count, 1)
                first.sock.settimeout.assert_called_with(3)
                self.assertNotIn("Cookie", first.request.call_args.kwargs["headers"])
                self.assertNotIn("Authorization", first.request.call_args.kwargs["headers"])
                screenshots.fetch("http://" + IP + ":8080/file.js", "script", 3, idle=idle)
                screenshots.fetch(URL + "api/status", "public-json", 3, idle=idle)
                self.assertEqual(connect.call_count, 3)
                separate.close.assert_called_once()
                first.getresponse.side_effect = screenshots.http.client.RemoteDisconnected()
                self.assertEqual(
                    screenshots.fetch(URL + "three.js", "script", 3, idle=idle)[1], b"example"
                )
                self.assertEqual(connect.call_count, 4)
                first.close.assert_called_once()
                replacement.close.assert_called_once()
                second.close.assert_not_called()
            second.close.assert_called_once()

    def test_portainer_reads_follow_the_actual_document_and_base_path(self):
        html = b'<title>Portainer</title><body ng-app="portainer">'
        base = "https://" + IP + ":9443/console/"
        allowed = screenshots.login_resources(base + "index.html", html)
        self.assertFalse(screenshots.login_resources(URL, b"<title>Portainer</title>"))
        self.assertFalse(screenshots.login_resources(URL, b'<body ng-app="portainer">'))
        for path in ("api/settings/public", "api/status", "api/system/status"):
            self.assertEqual(screenshots.startup_kind(allowed, base + path, "xhr"), "public-json")
        self.assertEqual(
            screenshots.startup_kind(allowed, base + "api/users/admin/check", "fetch"),
            "setup-status",
        )
        for candidate in (
            URL + "api/status",
            base.replace("9443", "9444") + "api/status",
            base.replace(IP, "example.invalid") + "api/status",
            base + "api/status?lang=en",
            base + "api/settings",
            base + "api/users",
            base + "api/status/other",
        ):
            self.assertIsNone(screenshots.startup_kind(allowed, candidate, "fetch"))
        self.assertIsNone(screenshots.startup_kind(allowed, base + "api/status", "script"))

    def test_anonymous_status_never_reads_response_body_or_forwards_headers(self):
        with patch.object(screenshots.http.client, "HTTPConnection") as connection:
            response = connection.return_value.getresponse.return_value
            for kind, accepted in [("setup-status", (204, 404)), ("signed-out-status", (401, 403))]:
                for status in [200, 204, 301, 401, 403, 404, 500]:
                    response.status = status
                    result = screenshots.fetch(URL, kind, 1)
                    self.assertEqual(result, ("", b"", status) if status in accepted else None)
            response.read.assert_not_called()
            response.getheader.assert_not_called()
            for request in connection.return_value.request.call_args_list:
                self.assertEqual(request.args[0], "GET")
                self.assertEqual(
                    set(request.kwargs["headers"]),
                    {"User-Agent", "Accept", "Accept-Encoding", "Connection"},
                )
            response.status = 302
            with self.assertRaises(screenshots.ScriptRedirect):
                screenshots.fetch(URL + "app.js", "script", 1)

    def test_startup_response_requires_a_small_json_object(self):
        with patch.object(screenshots.http.client, "HTTPConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.getheader.side_effect = {"Content-Type": "application/json; charset=utf-8"}.get
            response.read.return_value = b'{"ok":true}'
            self.assertEqual(screenshots.fetch(URL, "public-json", 1)[1], b'{"ok":true}')
            response.read.assert_called_once_with(screenshots.MAX_STARTUP + 1)
            for data in (b"invalid", b"[{}]", b"{}" + b" " * screenshots.MAX_STARTUP):
                response.read.return_value = data
                self.assertIsNone(screenshots.fetch(URL, "public-json", 1))
            response.getheader.side_effect = {"Content-Type": "text/plain"}.get
            response.read.return_value = b"{}"
            self.assertIsNone(screenshots.fetch(URL, "public-json", 1))

    def test_console_branding_requires_signed_out_status_and_resets_on_navigation(self):
        messages = [
            ("document", ""),
            ("fetch", "api/system"),
            ("fetch", "api/users/self"),
            ("xhr", "api/users/self?_=12345678"),
            ("xhr", "api/users/self?other=12345678"),
            ("xhr", "api/system"),
            ("document", "next"),
            ("xhr", "api/users/self"),
            ("xhr", "api/system"),
        ]
        requests = [dict(id=i, get=URL + path, kind=kind) for i, (kind, path) in enumerate(messages)]
        stream = io.BytesIO(
            b"".join(json.dumps(m).encode() + b"\n" for m in requests) + b'{"error":"empty"}\n'
        )
        with (
            patch.object(screenshots.socket, "AF_UNIX", 1, create=True),
            patch.object(screenshots.socket, "socket") as sock,
            patch.object(
                screenshots,
                "fetch",
                side_effect=[
                    ("text/html", b'<title>UniFi OS</title><script src="/assets/ui.js"></script>', 200),
                    ("", b"", 401),
                    ("application/json", b"{}", 200),
                    ("text/html", b"<body>Other page</body>", 200),
                ],
            ) as fetch,
        ):
            client = sock.return_value.__enter__.return_value
            client.makefile.return_value = stream
            with self.assertRaisesRegex(screenshots.CaptureError, "device API"):
                screenshots.render(URL, lambda: True, cfg=scope.DEFAULTS)
        self.assertEqual(
            [call.args[:2] for call in fetch.call_args_list],
            [
                (URL, "document"),
                (URL + "api/users/self", "signed-out-status"),
                (URL + "api/system", "public-json"),
                (URL + "next", "document"),
            ],
        )
        replies = [json.loads(c.args[0]) for c in client.sendall.call_args_list[1:]]
        self.assertTrue(replies[0]["loginShell"])
        for i in (1, 4, 7, 8):
            self.assertEqual(replies[i], {"id": i})
        for i in (2, 3):
            self.assertEqual(replies[i], {"id": i, "statusOnly": True, "status": 401})

    def test_large_static_scripts_use_negotiated_bounded_compression(self):
        data = b"z" * (screenshots.MAX_WIRE + 1)
        self.assertEqual(screenshots.asset_reply("text/javascript", data, 200, False), {})
        reply = screenshots.asset_reply("text/javascript", data, 200, True)
        self.assertTrue(reply["deflated"])
        self.assertLess(len(json.dumps(reply)), 12 * screenshots.MIB)
        self.assertEqual(zlib.decompress(base64.b64decode(reply["data"])), data)
        self.assertEqual(screenshots.asset_reply("text/javascript", data * 2, 200, True), {})
        for name in ("webpack/fs/a:b.js", "shell.js?h=ab+cdefg/hij12345678=="):
            self.assertTrue(screenshots.resource(URL, URL + name, "script"), name)
        for name in (
            "webpack/fs/a:reset.js",
            "webpack/fs/a:b.js?action=1",
            "fs/a:b.js",
            "shell.js?h=abc/../",
        ):
            self.assertFalse(screenshots.resource(URL, URL + name, "script"), name)

    def test_blank_dynamic_login_records_only_the_blocked_request_class(self):
        messages = [
            {"get": URL, "id": 1, "kind": "document"},
            {"get": URL + "api/session?secret=private", "id": 2, "kind": "xhr"},
            {"error": "empty"},
        ]
        stream = io.BytesIO(b"".join(json.dumps(m).encode() + b"\n" for m in messages))
        with (
            patch.object(screenshots.socket, "AF_UNIX", 1, create=True),
            patch.object(screenshots.socket, "socket") as sock,
            patch.object(screenshots, "fetch", return_value=("text/html", b"<body>", 200)) as fetch,
        ):
            sock.return_value.__enter__.return_value.makefile.return_value = stream
            with self.assertRaises(screenshots.CaptureError) as error:
                screenshots.render(URL, lambda: True, cfg=scope.DEFAULTS)
        self.assertEqual(str(error.exception), screenshots.API_BLOCKED)
        self.assertNotIn("private", str(error.exception))
        fetch.assert_called_once()
        self.assertEqual(fetch.call_args.args[0], URL)

    def test_redirect_then_script_and_client_route(self):
        nav = screenshots.Navigation(URL, scope.DEFAULTS)
        nav.document(URL)
        self.assertEqual(nav.redirect("/start"), URL + "start")
        nav.document(URL + "start")
        base = f"https://{IP}:8443/"
        nav.document(base + "ui/login?next=%2F")
        self.assertEqual(nav.redirect("../signin/#/login"), base + "signin/#/login")
        nav.document(base + "signin/")
        self.assertIsNone(nav.expected)
        self.assertEqual(nav.current, base + "signin/")
        self.assertEqual(nav.redirect("?lang=en-US"), base + "signin/?lang=en-US")

    def test_document_must_start_at_saved_url_and_obey_redirects(self):
        nav = screenshots.Navigation(URL, scope.DEFAULTS)
        with self.assertRaises(screenshots.CaptureError):
            nav.document(URL + "other")
        nav.document(URL)
        nav.redirect("start")
        with self.assertRaises(screenshots.CaptureError):
            nav.document(URL + "other")
        nav.document(URL + "start")
        with self.assertRaisesRegex(screenshots.CaptureError, "kept redirecting"):
            nav.redirect("/")
        for i in range(screenshots.MAX_DOCUMENTS - 2):
            nav.document(URL + str(i))
        with self.assertRaisesRegex(screenshots.CaptureError, "kept redirecting"):
            nav.document(URL + "another")

    def test_reject_unsafe_redirects_and_script_navigation(self):
        nav = screenshots.Navigation(URL, dict(scope.DEFAULTS, exclude=IP + ":8443"))
        nav.document(URL)
        for location in (
            "//example.test/",
            "///example.test/",
            "https://example.test/login",
            "https://" + IP[:-1] + "4/",
            f"http://{IP}:32123/",
            f"https://{IP}:8443/",
            f"http://user@{IP}/",
            f"http://{IP}:bad/",
            "/logout",
            "/api/save",
            "/login?token=example",
            "/login?next=%2F%2Fexample.test",
            "/login?next=/api/modify",
            "/login?lang=en&action=start",
            "/login\r\nX-Test: test",
            "/login\\test",
            "file:///login",
        ):
            with self.subTest(location=location):
                with self.assertRaises(screenshots.CaptureError):
                    nav.redirect(location)
                with self.assertRaises(screenshots.CaptureError):
                    nav.document(location)
        nav.document(f"https://{IP}/")
        with self.assertRaises(screenshots.CaptureError):
            nav.redirect(URL + "signin")

    def test_redirect_headers_never_forward_a_body_or_an_auth_challenge(self):
        with patch.object(screenshots.http.client, "HTTPConnection") as connection:
            response = connection.return_value.getresponse.return_value
            for status, headers in [
                (301, {"Location": "/login"}),
                (200, {"Refresh": '2; URL="/login"'}),
            ]:
                response.status = status
                response.getheader.side_effect = headers.get
                self.assertEqual(
                    screenshots.fetch(URL, "document", 1),
                    screenshots.Redirect(301 if status == 301 else 302, "/login"),
                )
            response.status = 401
            response.getheader.side_effect = {"WWW-Authenticate": "Basic"}.get
            with self.assertRaisesRegex(screenshots.CaptureError, "authentication"):
                screenshots.fetch(URL, "document", 1)
            response.read.assert_not_called()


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

    def add_site(self, last, code=200, mime="text/html"):
        ip = f"192.168.50.{last}"
        with self.images.store.open(True) as db:
            store.record(
                db, ip, 80, dict(url=f"http://{ip}/", title="Fixture", code=code, mime=mime), None, 2
            )
            return db.execute("SELECT id FROM sites WHERE ip=?", (ip,)).fetchone()[0]

    def drain(self, limit):
        for _ in range(limit):
            self.assertTrue(self.images.start_next())
            with self.images.lock:
                pass
        self.assertFalse(self.images.start_next())

    def test_reading_a_preview_never_starts_or_waits_for_a_browser(self):
        self.assertIsNone(self.c.get(PREVIEW).json["captured"])
        self.assertFalse(self.c.post(PREVIEW, json={}).json["busy"])
        self.assertEqual(self.c.get(IMAGE).status_code, 404)
        self.available.assert_not_called()
        self.render.assert_not_called()
        self.drain(1)
        self.available.return_value = False
        self.assertEqual(self.c.get(IMAGE).data, self.render.return_value)
        self.assertEqual(self.c.get("/api/state").json["savedScreenshots"], 1)
        self.assertFalse(self.c.post(PREVIEW, json={}).json["busy"])
        self.render.assert_called_once()

    def test_recover_recent_checks_on_upgrade_and_honor_approval(self):
        with self.images.store.open(True) as db:
            db.execute("UPDATE sites SET checked=checked-600")
        self.assertFalse(self.images.start_next())
        with self.images.store.open(True) as db:
            store.put(db, "ready", True)
            store.put(db, "settings", dict(scheduled=True, screenshot_mode="hover"))
            self.assertEqual(store.settings(db)["screenshot_mode"], "scan")
        self.c.post("/api/settings", json={"screenshot_mode": "manual"})
        self.assertFalse(self.images.start_next())
        self.c.post("/api/settings", json={"screenshot_mode": "scan", "screenshot_hours": 0})
        self.drain(1)
        with self.images.store.open(True) as db:
            db.execute("UPDATE screenshots SET captured=1,attempt=1")
        self.drain(0)
        self.render.assert_called_once()
        self.c.post("/api/settings", json={"screenshot_mode": "manual", "screenshot_hours": 1})
        self.drain(1)
        self.c.post("/api/settings", json={"screenshot_mode": "off"})
        self.drain(0)
        self.assertEqual(self.c.get(IMAGE).status_code, 404)

    def test_capture_batch_skips_blocked_non_html_offline_and_out_of_scope(self):
        self.add_site(4, 401)
        self.add_site(5, 200, "text/xml")
        self.add_site(6, 404, "application/json")
        self.add_site(7, 404)
        self.add_site(8, 400)
        self.add_site(9)
        self.add_site(10)
        self.add_site(11)
        self.add_site(12)
        with self.images.store.open(True) as db:
            db.execute("UPDATE sites SET state='offline' WHERE ip LIKE '%.9'")
            db.execute("UPDATE sites SET state='historical' WHERE ip LIKE '%.10'")
        self.c.post(PREVIEW, json={"blocked": True})
        self.c.post(
            "/api/settings", json={"exclude": "192.168.50.11", "ranges": "192.168.50.3-192.168.50.11"}
        )
        self.drain(2)
        self.assertEqual(
            [c.args[0] for c in self.render.call_args_list],
            ["http://192.168.50.7/", "http://192.168.50.8/"],
        )
        self.assertEqual(self.c.get("/api/state").json["savedScreenshots"], 2)

    def test_one_failure_does_not_hold_up_other_pages_or_retry_without_a_check(self):
        self.add_site(4)
        self.render.side_effect = [TimeoutError, b"second", b"recovered"]
        self.drain(2)
        with self.images.store.open(True) as db:
            db.execute("UPDATE screenshots SET attempt=attempt-200 WHERE site=1")
            db.execute("UPDATE sites SET checked=checked-300 WHERE id=1")
        self.images.started -= 600
        self.drain(0)
        with self.images.store.open(True) as db:
            db.execute("UPDATE sites SET checked=? WHERE id=1", (store.now(),))
        self.drain(1)
        self.assertEqual(self.c.get(IMAGE).data, b"recovered")

    def test_missing_capture_retries_once_on_a_new_renderer_after_cooldown(self):
        self.images.navigation = True
        self.images.revision = "first"
        self.images.started -= 600
        self.render.side_effect = [TimeoutError, TimeoutError, b"recovered"]
        self.drain(1)
        self.images.revision = "second"
        self.drain(0)
        with self.images.store.open(True) as db:
            db.execute("UPDATE screenshots SET attempt=attempt-200")
            db.execute("UPDATE sites SET checked=checked-300")
        self.drain(1)
        with self.images.store.open(True) as db:
            db.execute("UPDATE screenshots SET attempt=attempt-200")
            self.assertEqual(db.execute("SELECT renderer FROM screenshots").fetchone()[0], "second")
        self.drain(0)
        self.images.revision = "third"
        with self.images.store.open(True) as db:
            store.put(db, "settings", dict(scheduled=False, screenshot_mode="manual"))
        self.drain(0)
        with self.images.store.open(True) as db:
            store.put(db, "settings", dict(scheduled=False))
        self.drain(1)
        self.assertEqual(self.c.get(IMAGE).data, b"recovered")

    def test_manual_request_while_busy_is_prioritized_once(self):
        self.add_site(4)
        sid = self.add_site(5)
        gate = threading.Event()
        self.render.side_effect = lambda *a, **kw: gate.wait(5) and b"ok"
        try:
            self.assertTrue(self.images.start_next())
            for _ in range(2):
                start = self.c.post(f"/api/sites/{sid}/preview", json={"force": True}).json
                self.assertTrue(start["busy"])
                self.assertFalse(start["error"])
            self.assertFalse(self.images.start_next())
        finally:
            gate.set()
        with self.images.lock:
            pass
        self.drain(2)
        self.assertEqual(
            [c.args[0] for c in self.render.call_args_list],
            [URL, "http://192.168.50.5/", "http://192.168.50.4/"],
        )

    def test_image_limit_does_not_create_an_infinite_recapture_loop(self):
        self.add_site(4)
        with patch.object(screenshots, "MIB", 1):
            self.render.return_value = b"x" * 60
            self.drain(2)
        self.assertEqual(self.c.get("/api/state").json["savedScreenshots"], 1)

    def test_error_html_must_match_the_observed_status(self):
        with patch.object(screenshots.http.client, "HTTPConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 404
            response.getheader.side_effect = {"Content-Type": "text/html"}.get
            response.read.return_value = b"<h1>Missing</h1>"
            self.assertIsNone(screenshots.fetch(URL, "document", 1))
            self.assertIsNone(screenshots.fetch(URL, "document", 1, expected_error=400))
            self.assertIsNone(screenshots.fetch(URL, "script", 1, expected_error=404))
            self.assertEqual(screenshots.fetch(URL, "document", 1, expected_error=404)[2], 404)
            response.read.return_value = b""
            with self.assertRaisesRegex(screenshots.CaptureError, "HTTP 404 returned an empty page"):
                screenshots.fetch(URL, "document", 1, expected_error=404)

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
        self.assertFalse(self.images.start_next())
        self.render.assert_not_called()
        self.assertTrue(self.c.post(PREVIEW, json={"force": True}).json["busy"])
        with self.images.lock:
            self.assertEqual(self.c.get(IMAGE).data, self.render.return_value)
        self.assertNotIn(b"fixture", self.c.get("/api/state").data)
        self.assertTrue(self.c.post(PREVIEW, json={"blocked": True}).json["blocked"])
        self.assertEqual(self.c.get(IMAGE).status_code, 404)
        self.assertFalse(self.c.post(PREVIEW, json={"force": True}).json["busy"])

    def test_cache_offline_and_exclusions(self):
        self.assertTrue(self.images.start_next())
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
        self.assertTrue(self.images.start_next())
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

    def test_http_page_redirecting_to_https_can_retry_immediately_after_trust_change(self):
        self.images.navigation = True
        self.render.side_effect = screenshots.CaptureError("Certificate verification failed.")
        self.assertTrue(self.images.start_next())
        with self.images.lock:
            self.assertIn("Certificate", self.c.get(PREVIEW).json["error"])
        self.assertFalse(self.images.start_next())
        self.render.side_effect = None
        self.assertEqual(
            self.c.post("/api/settings", json={"screenshot_auto_trust": True}).status_code, 200
        )
        self.assertTrue(self.images.start_next())
        with self.images.lock:
            self.assertEqual(self.c.get(IMAGE).data, self.render.return_value)
        self.assertIs(self.render.call_args.args[-1], True)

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

    def seed_image(self, source="upload", error=""):
        with self.images.store.open(True) as db:
            db.execute(
                """INSERT INTO screenshots(site,url,captured,attempt,image,source,error)
                   VALUES(1,?,?,?,?,?,?)""",
                (URL, store.now(), store.now(), b"previous image", source, error),
            )

    def test_screenshot_endpoint_is_read_only(self):
        self.seed_image("browser")
        raw = struct.pack(">HH", 1, 1) + bytes([120, 80, 60, 255])
        response = self.c.post(IMAGE, data=raw, content_type="application/octet-stream")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(self.c.get(IMAGE).data, b"previous image")
        self.assertNotIn("uploaded", self.c.get(PREVIEW).json)

    def test_older_screenshot_refreshed_once_with_updated_service(self):
        self.seed_image("browser")
        self.images.navigation = True
        self.images.version = "0.9.0"
        with self.images.store.open(True) as db:
            db.execute("UPDATE screenshots SET attempt=0")
        self.c.post("/api/settings", json={"screenshot_hours": 0})
        self.assertFalse(self.images.start_next())
        self.c.post("/api/settings", json={"screenshot_hours": 24})
        self.assertTrue(self.images.start_next())
        with self.images.lock:
            self.assertEqual(self.c.get(IMAGE).data, self.render.return_value)
        with self.images.store.open(True) as db:
            db.execute("UPDATE screenshots SET attempt=0")
        self.assertFalse(self.images.start_next())
        self.render.assert_called_once()

    def test_new_helper_can_replay_a_redirect_with_or_without_a_saved_landing(self):
        with self.images.store.open(True) as db:
            db.execute("UPDATE sites SET code=301")
        self.assertFalse(self.images.start_next())
        self.images.navigation = True
        self.assertTrue(self.images.start_next())
        with self.images.lock:
            self.assertEqual(self.render.call_args.args[0], URL)
        with self.images.store.open(True) as db:
            db.execute("UPDATE sites SET landing=?,landing_code=200", (URL + "old",))
        self.assertTrue(self.images.start_next())
        with self.images.lock:
            self.assertEqual(self.render.call_args.args[0], URL)
        self.assertEqual(self.render.call_count, 2)

    def test_old_upload_is_hidden_until_replaced_by_an_automatic_capture(self):
        self.seed_image()
        self.available.return_value = False
        self.assertIsNone(self.c.get(PREVIEW).json["captured"])
        self.assertEqual(self.c.get(IMAGE).status_code, 404)
        self.available.return_value = True
        self.assertTrue(self.images.start_next())
        with self.images.lock:
            self.assertEqual(self.c.get(IMAGE).data, self.render.return_value)
        with self.images.store.open() as db:
            self.assertEqual(db.execute("SELECT source FROM screenshots").fetchone()[0], "browser")

    def test_old_upload_never_counts_as_manual_approval(self):
        self.seed_image()
        self.c.post("/api/settings", json={"screenshot_mode": "manual"})
        self.assertFalse(self.images.start_next())
        self.render.assert_not_called()
        self.assertTrue(self.c.post(PREVIEW, json={"force": True}).json["busy"])
        with self.images.lock:
            self.assertEqual(self.c.get(IMAGE).data, self.render.return_value)

    def test_failed_capture_keeps_old_upload_hidden_and_throttles_retry(self):
        self.seed_image()
        self.render.side_effect = TimeoutError
        self.assertTrue(self.images.start_next())
        with self.images.lock:
            self.assertEqual(self.c.get(IMAGE).status_code, 404)
            self.assertIn("could not finish", self.c.get(PREVIEW).json["error"])
        self.assertFalse(self.images.start_next())
        self.render.assert_called_once()
        with self.images.store.open() as db:
            self.assertEqual(
                db.execute("SELECT image FROM screenshots").fetchone()[0], b"previous image"
            )

    def test_cached_browser_image_and_old_diagnostic_survive_upgrade(self):
        self.seed_image("legacy", "The page stayed blank or loading. Try again or save a screenshot.")
        self.assertEqual(self.c.get(IMAGE).data, b"previous image")
        self.assertEqual(self.c.get(PREVIEW).json["error"], "The page stayed blank or loading.")
