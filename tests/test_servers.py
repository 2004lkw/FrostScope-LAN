import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from frostscope import pihole, store
from frostscope.app import create

DNS = {"hosts": ["192.0.2.2 pc.test"], "cnameRecords": ["alias.test,pc.test"]}
URL = "http://192.168.50.2"
SECRET = "synthetic-fixture-secret"


class Servers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.dict(os.environ, {k: "" for k in os.environ if k.startswith("PIHOLE_")}))
        self.app = create(tmp.name, "test-passphrase-only")
        self.plugin = self.app.extensions["plugin"]
        self.c = self.app.test_client()
        self.c.environ_base["HTTP_X_FROSTSCOPE"] = "1"
        self.c.post("/api/login", json={"password": "test-passphrase-only"})
        self.enable(True)

    def enable(self, enabled):
        response = self.c.post("/api/settings", json={"pihole": enabled, "scheduled": False})
        self.assertEqual(response.status_code, 200, response.data)

    def view(self):
        r = self.c.get("/api/pihole")
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(SECRET.encode(), r.data)
        return r.json

    def command(self, action, code=200, **data):
        data.setdefault("revision", self.view().get("revision"))
        r = self.c.post("/api/pihole/servers", json=dict(action=action, **data))
        self.assertEqual(r.status_code, code, r.data)
        self.assertNotIn(SECRET.encode(), r.data)
        self.assertFalse(self.plugin.lock.locked())
        return r.json

    def test_auth_checks_and_disable_preserves_servers_and_downloads(self):
        path = "/api/pihole/servers"
        self.assertEqual(
            self.app.test_client().post(path, json={}, headers={"X-FrostScope": "1"}).status_code, 401
        )
        self.assertEqual(self.c.post(path, json={}, headers={"X-FrostScope": "0"}).status_code, 403)
        self.command("save", address=URL, auth="none")
        with self.plugin.store.open(True) as db:
            pihole.save(db, self.view()["nodes"][0], DNS, "Download")
        self.enable(False)
        with patch.object(pihole, "fetch") as fetch:
            for path in ("/api/pihole", "/api/pihole/1.csv", "/api/pihole/1.json"):
                self.assertEqual(self.c.get(path).status_code, 404)
            for action in ("test", "save", "remove", "sync", "refresh"):
                path = "/api/pihole" if action in ("sync", "refresh") else "/api/pihole/servers"
                self.assertEqual(self.c.post(path, json={"action": action, "slot": 1}).status_code, 404)
            fetch.assert_not_called()
        self.enable(True)
        self.assertEqual(self.view()["nodes"][0]["address"], URL)
        self.assertIn(b"pc.test", self.c.get("/api/pihole/1.csv").data)

    def test_test_is_read_only_and_no_auth_never_logs_in(self):
        with patch.object(pihole.API, "call", return_value={"config": {"dns": DNS}}) as call:
            result = self.command("test", address=URL, auth="none", password=SECRET)
            call.assert_called_once_with("GET", "config/dns")
        self.assertEqual(result, {"count": 2})
        self.assertFalse(self.view()["nodes"])
        self.assertFalse(self.view()["backups"])
        self.assertFalse(self.plugin.servers.file.exists())
        with patch.object(pihole.API, "call", side_effect=pihole.Issue("Access denied")) as call:
            self.command("test", 400, address=URL, auth="password", password=SECRET)
            call.assert_called_once_with("POST", "auth", {"password": SECRET})

    def test_saved_secrets_persist_but_do_not_leave_server(self):
        self.command("save", node="Office", address=URL + ":80/admin/", auth="password", password=SECRET)
        info = self.view()
        self.assertEqual(
            info["nodes"],
            [dict(slot=1, node="Office", address=URL, auth="password", fingerprint="", online=False)],
        )
        self.command("save", slot=1, node="Kitchen", password="")
        self.assertEqual(self.view()["nodes"][0]["node"], "Kitchen")
        fresh = pihole.Plugin(store.Store(self.root))
        self.assertEqual(fresh.configured()[0][0]["password"], SECRET)
        with patch.object(
            pihole.API,
            "call",
            side_effect=[{"session": {"valid": True, "sid": "id"}}, {"config": {"dns": DNS}}, {}],
        ) as call:
            self.command("test", slot=1)
            self.assertEqual(
                [x.args for x in call.call_args_list],
                [("POST", "auth", {"password": SECRET}), ("GET", "config/dns"), ("DELETE", "auth")],
            )
        for route in ("state", "backup", "logs", "pihole"):
            r = self.c.get("/api/" + route)
            self.assertEqual(r.status_code, 200)
            self.assertNotIn(SECRET.encode(), r.data)
        for f in self.root.glob("*"):
            if f.is_file():
                self.assertNotIn(SECRET.encode(), f.read_bytes())
        if os.name == "posix":
            for f in (fresh.servers.key, fresh.servers.file):
                self.assertEqual(f.stat().st_mode & 0o077, 0)
        with patch.object(pihole, "fetch") as fetch:
            for op in ("test", "save"):
                self.command(op, 400, slot=1, address="192.168.50.4")
            fetch.assert_not_called()
        self.command("save", slot=1, auth="none")
        self.assertEqual(fresh.configured()[0][0]["password"], "")
        self.command("save", 400, slot=1, auth="password")

    def test_legacy_migration_and_removal(self):
        with patch.dict(
            os.environ,
            dict(PIHOLE_4_URL=URL, PIHOLE_4_PASSWORD=SECRET, PIHOLE_8_URL="http://192.168.50.3"),
        ):
            info = self.view()
            self.assertEqual(info["revision"], "stack")
            self.assertEqual([n["auth"] for n in info["nodes"]], ["password", "none"])
            self.command("save", slot=8, node="Hall")
            self.assertEqual(self.plugin.configured()[0][0]["password"], SECRET)
            self.command("remove", 400, slot=4, revision=info["revision"])
            with self.plugin.store.open(True) as db:
                store.put(db, "dns_result", {"time": 123, "conflicts": [{"name": "example"}]})
                pihole.save(db, info["nodes"][0], DNS, "Download")
            self.command("remove", slot=4)
            self.command("remove", slot=8)
            info = self.view()
            self.assertNotIn("conflicts", info)
            self.assertEqual(len(info["backups"]), 1)
            self.assertEqual(info["nodes"], [])
            self.assertEqual(pihole.Plugin(self.plugin.store).configured()[0], [])

    def test_bad_addresses_duplicates_and_pins(self):
        for address in (
            "",
            "192.168.50.2:",
            "https://192.168.50.2:0",
            "192.168.50.2:67890",
            "127.0.0.1",
            "169.254.169.254",
            "8.8.8.8",
            "file:///admin",
            "https://host.test",
            f"http://user:{SECRET}@192.168.50.2",
            URL + "?key=" + SECRET,
            URL + "/other",
        ):
            self.command("save", 400, address=address, auth="none")
        self.command("save", 400, address=URL, auth="password")
        self.command("save", 400, address=URL, auth="none", fingerprint="af" * 32)
        base = "https://192.168.50.2:8443"
        self.command("save", 400, address=base, auth="none", fingerprint="abcd")
        self.command(
            "save",
            address=base + "/admin/",
            auth="password",
            password=SECRET,
            fingerprint=":".join(["AF"] * 32),
        )
        self.assertEqual(self.view()["nodes"][0]["fingerprint"], "af" * 32)
        self.command("save", 400, address=base, auth="none")
        self.command("save", 400, slot=1, fingerprint="")
        self.command("test", 400, slot=1, fingerprint="cd" * 32)
        self.command("save", address="192.168.50.2", auth="none")
        self.command("save", 400, address=URL + ":80", auth="none")

    def test_missing_key_and_concurrent_sync_fail_closed(self):
        self.command("save", address=URL, auth="password", password=SECRET)
        rev = self.view()["revision"]
        with self.plugin.lock:
            r = self.c.post("/api/pihole/servers", json=dict(action="remove", slot=1, revision=rev))
            self.assertEqual(r.status_code, 400)
            self.assertEqual(self.c.post("/api/settings", json=dict(pihole=False)).status_code, 400)
        self.plugin.servers.key.unlink()
        with patch.dict(os.environ, dict(PIHOLE_1_URL=URL)):
            self.assertIn("unlock", self.view()["error"])
            self.command("remove", 400, slot=1, revision=rev)
            self.assertEqual(self.c.post("/api/pihole", json={"action": "refresh"}).status_code, 400)
            self.assertFalse(self.plugin.lock.locked())
        self.assertFalse(self.plugin.servers.key.exists())
