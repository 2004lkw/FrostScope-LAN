import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import launcher
import package_app
from frostscope import VERSION
from frostscope.app import create
from frostscope.store import get
from frostscope.updates import API, ReleaseError, download, latest

NEXT = "999.1.0"
PASSWORD = "ephemeral-local-fixture"


class DownloadTests(unittest.TestCase):
    def test_release_selection_and_promotion_ignore_publication_order(self):
        assets = [{"name": launcher.ASSET, "state": "uploaded"}]

        def published(tag, **overrides):
            return dict(
                {"tag_name": tag, "draft": False, "prerelease": False, "assets": assets}, **overrides
            )

        releases = [
            published("v0.12.9"),
            published("v0.13.1", draft=True),
            published("v0.13.0", prerelease=True),
            published("v0.12.10"),
            published("v0.12.11", assets=[{"name": "other.fsu", "state": "uploaded"}]),
            published("nightly"),
            published("v1.0.0-rc"),
        ]
        for entries in (releases, list(reversed(releases))):
            with patch("frostscope.updates.download", return_value=json.dumps(entries).encode()):
                self.assertEqual(latest(), ("0.12.11", False))
            self.assertFalse(package_app.promote(entries, "0.12.9"))
            self.assertTrue(package_app.promote(entries, "0.12.12"))
        self.assertTrue(package_app.promote([], "0.12.1"))
        with patch("frostscope.updates.download", return_value=json.dumps(releases[:4]).encode()):
            self.assertEqual(latest(), ("0.12.10", True))
        with patch("frostscope.updates.download", return_value=b"[]"):
            with self.assertRaises(ValueError):
                latest()

    def test_transport_diagnostics_hide_sensitive_details(self):
        cases = [
            (URLError(socket.gaierror(-3, "private")), "DNS"),
            (URLError(ssl.SSLCertVerificationError("private")), "Certificate verification"),
            (ssl.SSLError("private"), "TLS"),
            (TimeoutError("private"), "timed out"),
            (URLError(ConnectionRefusedError("private")), "refused"),
            (HTTPError(API, 404, "private", {}, None), "HTTP 404"),
            (HTTPError(API, 403, "private", {"X-RateLimit-Remaining": "0"}, None), "rate limit"),
        ]
        for cause, match in cases:
            with self.subTest(match=match), patch("frostscope.updates.build_opener") as build:
                build.return_value.open.side_effect = cause
                with self.assertRaisesRegex(ReleaseError, match) as error:
                    download(API, 1024)
                self.assertIn("api.github.com", str(error.exception))
                self.assertNotIn("private", str(error.exception))

    def test_asset_diagnostics_use_final_hostname_only(self):
        from urllib.request import Request

        def redirect(handler):
            handler.redirect_request(
                Request("https://github.com/"),
                None,
                302,
                "",
                {},
                "https://release-assets.githubusercontent.com/private?token=private",
            )
            raise URLError(socket.gaierror(-3, "private"))

        with patch("frostscope.updates.build_opener", side_effect=redirect):
            with self.assertRaisesRegex(ReleaseError, "release-assets.githubusercontent.com") as error:
                download("https://github.com/", 1024)
        self.assertNotIn("private", str(error.exception))


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.key = Ed25519PrivateKey.generate()
        self.enterContext(patch.object(launcher, "KEY", self.key.public_key()))
        with patch.dict(os.environ, FROSTSCOPE_BASE=VERSION):
            self.app = create(self.root, PASSWORD)
        self.client = self.app.test_client()
        self.client.environ_base["HTTP_X_FROSTSCOPE"] = "1"
        self.client.post("/api/login", json={"password": PASSWORD})
        self.updates = self.app.extensions["updates"]
        self.releases = self.updates.releases
        self.meta = json.dumps(
            [
                {
                    "tag_name": "v" + NEXT,
                    "draft": False,
                    "prerelease": False,
                    "assets": [{"name": launcher.ASSET, "state": "uploaded"}],
                }
            ]
        ).encode()
        self.blob = package_app.bundle(self.key, NEXT)
        self.network = self.enterContext(
            patch(
                "frostscope.updates.download",
                side_effect=lambda url, limit: self.meta if url == API else self.blob,
            )
        )

    def change(self, action, value=None):
        return self.client.post("/api/updates", json={"action": action, "value": value})

    def test_auth_and_off_by_default(self):
        self.assertEqual(
            self.app.test_client().post("/api/updates", headers={"X-FrostScope": "1"}).status_code, 401
        )
        self.assertEqual(
            self.client.post("/api/updates", headers={"X-FrostScope": "0"}).status_code, 403
        )
        self.assertEqual(self.change("scheduled").status_code, 400)
        self.assertEqual(self.change("automatic", "true").status_code, 400)
        self.updates.change("scheduled")
        self.network.assert_not_called()

    def test_signed_only_and_version_guards(self):
        self.assertTrue(self.change("check").json["available"])
        self.assertEqual(self.change("install", "https://example.org").status_code, 400)
        with self.assertRaises(ValueError):
            launcher.verify(self.blob, VERSION)
        with self.assertRaises(ValueError):
            launcher.verify(package_app.bundle(Ed25519PrivateKey.generate(), NEXT), NEXT)
        self.blob = self.blob[:-1] + bytes([self.blob[-1] ^ 1])
        self.assertEqual(self.change("install", NEXT).status_code, 400)
        self.assertNotIn("pending", self.releases.state())
        self.meta = self.meta.replace(launcher.ASSET.encode(), b"other.fsu")
        self.assertFalse(self.change("check").json["compatible"])
        self.assertEqual(self.change("install", NEXT).status_code, 400)

    def test_retry_after_dns_failure_and_recover(self):
        self.change("automatic", True)
        self.assertTrue(self.change("check").json["available"])
        self.network.side_effect = ReleaseError("DNS lookup failed for api.github.com.")
        failure = self.change("check")
        self.assertEqual(failure.status_code, 400)
        info = failure.json["updates"]
        self.assertIn("DNS lookup", info["message"])
        self.assertFalse(info["available"])
        self.assertEqual(self.client.get("/api/state").json["updates"]["message"], info["message"])
        self.network.reset_mock()
        self.network.side_effect = None
        self.network.return_value = self.meta
        self.updates.change("scheduled")
        self.network.assert_not_called()
        self.updates.jobs.active = 2
        with patch("frostscope.updates.now", return_value=info["retry_after"]):
            self.updates.change("scheduled")
        self.network.assert_called_once()
        recovered = self.client.get("/api/state").json["updates"]
        self.assertEqual(recovered["message"], "")
        self.assertIsNone(recovered["retry_after"])
        self.assertTrue(recovered["available"])

    def test_failed_asset_download_can_be_retried_manually(self):
        self.change("check")
        self.network.side_effect = ReleaseError(
            "DNS lookup failed for release-assets.githubusercontent.com."
        )
        failure = self.change("install", NEXT)
        self.assertIn("release-assets", failure.json["updates"]["message"])
        self.assertTrue(failure.json["updates"]["available"])
        self.assertNotIn("pending", self.releases.state())
        self.network.side_effect = None
        self.network.return_value = self.meta
        self.assertEqual(self.change("check").json["message"], "")

    def test_schedule_waits_until_idle_and_preserves_preferences(self):
        self.assertTrue(self.change("automatic", True).json["automatic"])
        self.updates.jobs.active = 1
        self.updates.change("scheduled")
        self.assertEqual(self.change("install", NEXT).status_code, 400)
        self.updates.jobs.active = None
        with self.updates.plugin.lock:
            self.updates.change("scheduled")
            self.assertEqual(self.change("install", NEXT).status_code, 400)
        with self.updates.pictures.lock:
            self.updates.change("scheduled")
            self.assertTrue(self.client.get("/api/state").json["updates"]["browser"]["busy"])
            self.assertEqual(self.change("install", NEXT).status_code, 400)
        self.assertEqual(self.network.call_count, 1)
        self.updates.change("scheduled")
        self.assertEqual(self.releases.state()["pending"], NEXT)
        self.assertEqual(self.network.call_count, 2)
        self.assertEqual(self.client.post("/api/scan", json={}).status_code, 503)
        self.releases.load(NEXT, self.root / "extracted")
        self.assertTrue((self.root / "extracted/frostscope/static/app.js").exists())
        self.assertTrue((self.root / "extracted/frostscope/oui_data.py").exists())
        self.assertEqual(self.releases.bundle(NEXT).read_bytes(), self.blob)
        with self.updates.store.open() as db:
            self.assertTrue(get(db, "auto_update"))

    def test_invalid_versions(self):
        for v in ("v1", "1.0.0-alpha", "1.2.3/../../x", "4.5", "01.2.3", None):
            with self.assertRaises(ValueError):
                launcher.version(v)

    @unittest.skipIf(os.name == "nt", "POSIX process shutdown is covered by the Linux CI job")
    def test_real_restart_rollback_and_startup_failure(self):
        work = self.root / "src"
        shutil.copytree(launcher.ROOT / "frostscope", work / "frostscope")
        (work / "frostscope/__init__.py").write_text(f'VERSION = "{NEXT}"\n')
        self.blob = package_app.bundle(self.key, NEXT, work)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        key = self.key.public_key().public_bytes_raw().hex()
        boot = f"import launcher as m; m.KEY=m.Ed25519PublicKey.from_public_bytes(bytes.fromhex('{key}')); raise SystemExit(m.supervise())"
        env = {
            **os.environ,
            "PORT": str(port),
            "FROSTSCOPE_DATA": str(self.root),
            "FROSTSCOPE_PASSWORD": PASSWORD,
            "FROSTSCOPE_BIND": "127.0.0.1",
        }
        http = build_opener(ProxyHandler({}))

        def wait_for(tag, failed=False):
            for _ in range(150):
                state = self.releases.state()
                if (
                    state.get("pending")
                    or state["current"] != tag
                    or bool(state.get("failure")) != failed
                ):
                    time.sleep(0.2)
                    continue
                try:
                    with http.open(f"http://127.0.0.1:{port}/api/session", timeout=1) as r:
                        if json.load(r)["version"] == tag:
                            return
                except OSError:
                    pass
                time.sleep(0.2)
            self.fail("Did not reach " + tag)

        child = subprocess.Popen([sys.executable, "-c", boot], env=env)
        try:
            wait_for(VERSION)
            time.sleep(0.7)
            self.change("check")
            self.assertEqual(self.change("install", NEXT).status_code, 200)
            wait_for(NEXT)
            self.assertEqual(self.releases.state()["previous"], VERSION)
            self.updates.jobs.restarting = False
            with patch("frostscope.updates.VERSION", NEXT):
                self.assertEqual(self.change("rollback", VERSION).status_code, 200)
            wait_for(VERSION)
            (work / "frostscope/__main__.py").write_text("raise SystemExit(2)")
            self.blob = package_app.bundle(self.key, NEXT, work)
            self.updates.jobs.restarting = False
            self.assertEqual(self.change("install", NEXT).status_code, 200)
            wait_for(VERSION, True)
        finally:
            launcher.stop(child)
