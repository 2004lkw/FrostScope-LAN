import io
import os
import secrets
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from frostscope import services, store
from frostscope.app import create


class DashboardTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.password = secrets.token_urlsafe(22)
        self.enterContext(
            patch.dict(
                os.environ,
                FROSTSCOPE_PASSWORD="",
                FROSTSCOPE_PASSWORD_FILE="",
                FROSTSCOPE_CLEAR_INVENTORY_ONCE="",
            )
        )

    def client(self, app):
        client = app.test_client()
        client.environ_base["HTTP_X_FROSTSCOPE"] = "1"
        return client

    def test_first_setup(self):
        output = io.StringIO()
        with redirect_stdout(output):
            app = create(self.root)
        c = self.client(app)
        code = app.extensions["access"].code
        self.assertIn(code, output.getvalue())
        self.assertNotIn(code.encode(), c.get("/api/session").data)
        self.assertTrue(c.get("/api/session").json["setup"])
        self.assertEqual(c.post("/api/login", json=dict(password=self.password)).status_code, 401)
        self.assertEqual(c.post("/api/login", json=dict(code=code, password="short")).status_code, 400)
        self.assertEqual(
            c.post("/api/login", json=dict(code=code, password=self.password)).status_code, 200
        )
        self.assertFalse(c.get("/api/session").json["setup"])
        self.assertFalse(app.extensions["access"].code)
        self.assertEqual(
            c.post("/api/login", json=dict(code=code, password=secrets.token_urlsafe())).status_code, 401
        )
        self.assertEqual(
            self.client(create(self.root))
            .post("/api/login", json=dict(password=self.password))
            .status_code,
            200,
        )

    def test_expired_code_and_corrupt_hash_fail_closed(self):
        with redirect_stdout(io.StringIO()):
            app = create(self.root)
        acc = app.extensions["access"]
        acc.expires = 0
        self.assertEqual(
            self.client(app)
            .post("/api/login", json=dict(code=acc.code, password=self.password))
            .status_code,
            400,
        )
        acc.path.write_text("damaged")
        with self.assertRaises(ValueError):
            create(self.root)

    def test_migrate_rotate_and_restart(self):
        with patch.dict(os.environ, FROSTSCOPE_PASSWORD=self.password):
            original = create(self.root)
            self.assertEqual(original.extensions["access"].source, "legacy")
        digest = (self.root / "dashboard.scrypt").read_bytes()
        self.assertNotIn(self.password.encode(), digest)
        self.assertTrue(digest.startswith(b"scrypt:"))
        app = create(self.root)
        first, other = self.client(app), self.client(app)
        for c in first, other:
            self.assertEqual(c.post("/api/login", json=dict(password=self.password)).status_code, 200)
        self.assertNotIn(digest, first.get("/api/backup").data)
        self.assertEqual(first.get("/api/state").json["passwordSource"], "volume")
        new = secrets.token_urlsafe()
        self.assertEqual(
            first.post("/api/passphrase", json=dict(password="wrong", newPassword=new)).status_code, 400
        )
        self.assertEqual(
            first.post(
                "/api/passphrase", json=dict(password=self.password, newPassword=new)
            ).status_code,
            200,
        )
        self.assertTrue(first.get("/api/session").json["ok"])
        self.assertFalse(other.get("/api/session").json["ok"])
        with patch.dict(os.environ, FROSTSCOPE_PASSWORD=self.password):
            third = self.client(create(self.root))
        self.assertEqual(third.post("/api/login", json=dict(password=self.password)).status_code, 401)
        self.assertEqual(third.post("/api/login", json=dict(password=new)).status_code, 200)

    def test_mounted_secret(self):
        f = self.root / "mounted"
        f.write_text(self.password + "\n")
        with patch.dict(os.environ, FROSTSCOPE_PASSWORD_FILE=str(f)):
            c = self.client(create(self.root))
            self.assertEqual(c.post("/api/login", json=dict(password=self.password)).status_code, 200)
            self.assertEqual(c.get("/api/state").json["passwordSource"], "file")
            self.assertEqual(
                c.post(
                    "/api/passphrase",
                    json=dict(password=self.password, newPassword=secrets.token_urlsafe()),
                ).status_code,
                400,
            )
            f.write_text("")
            with self.assertRaises(ValueError):
                create(self.root)

    def seed(self):
        self.app = create(self.root, self.password)
        self.db = self.app.extensions["store"]
        self.c = self.client(self.app)
        self.c.post("/api/login", json={"password": self.password})
        self.ip = "192.168.50.19"
        with self.db.open(True) as db:
            store.put(db, "settings", dict(exclude=self.ip + ":443", services=True, pihole=True))
            store.put(db, "ready", True)
            store.put(db, "dns_result", dict(saved=True))
            store.put(db, "auto_update", True)
            db.execute(
                "INSERT INTO dns_snapshots(node,address,ts,records,reason) VALUES('Lab','test',1,'{}','test')"
            )
            db.execute("INSERT INTO runs (state) VALUES ('completed')")
            store.record(
                db, self.ip, 80, dict(url=f"http://{self.ip}/", title="Fixture", code=200), 1, 2
            )
            db.execute("UPDATE sites SET label='Lab', favorite=1, notes='test'")
            services.save(db, 1, (self.ip, "ssh", 22), "open")

    def assertCleared(self):
        with self.db.open() as db:
            for table in ("runs", "observations", "events", "sites", "service_observations", "services"):
                self.assertEqual(db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
            self.assertEqual(store.settings(db)["exclude"], self.ip + ":443")
            self.assertTrue(store.settings(db)["pihole"])
            self.assertEqual(store.get(db, "dns_result"), {"saved": True})
            self.assertTrue(store.get(db, "auto_update"))
            self.assertTrue(store.get(db, "ready"))
            self.assertEqual(db.execute("SELECT count(*) FROM dns_snapshots").fetchone()[0], 1)
            self.assertGreater(self.app.extensions["jobs"].next_run(db), store.now())

    def test_only_confirmed_idle_inventory_is_reset(self):
        self.seed()
        url = "/api/inventory/reset"
        payload = {"confirmation": "CLEAR"}
        self.assertEqual(self.client(self.app).post(url, json=payload).status_code, 401)
        self.assertEqual(self.c.post(url, json={}).status_code, 400)
        self.assertEqual(self.c.post(url, json=payload, headers={"X-FrostScope": "0"}).status_code, 403)
        for key in ("updates", "plugin"):
            with self.app.extensions[key].lock:
                self.assertEqual(self.c.post(url, json=payload).status_code, 400)
        self.app.extensions["jobs"].active = 1
        self.assertEqual(self.c.post(url, json=payload).status_code, 400)
        self.app.extensions["jobs"].active = None
        self.assertEqual(len(self.c.get("/api/state").json["sites"]), 1)
        self.assertEqual(self.c.post(url, json=payload).status_code, 200)
        self.assertCleared()
        self.assertTrue(self.c.get("/api/session").json["ok"])

    def test_operator_reset_is_transactional_and_runs_once(self):
        self.seed()
        with self.assertRaises(ValueError):
            store.clear_once(self.db, "true")
        key = "CLEAR-" + secrets.token_hex(16)
        with (
            patch.dict(os.environ, FROSTSCOPE_CLEAR_INVENTORY_ONCE=key),
            patch("frostscope.jobs.Jobs.schedule"),
            patch("frostscope.unifi.Insights.schedule"),
            patch("frostscope.screenshots.Screenshots.schedule"),
            patch("frostscope.updates.Updates.schedule"),
        ):
            with redirect_stdout(io.StringIO()):
                create(self.root, scheduler=True)
            self.assertCleared()
            with self.db.open(True) as db:
                services.save(db, 2, (self.ip, "ssh", 22), "open")
            create(self.root, scheduler=True)
        self.assertEqual(len(self.c.get("/api/services").json["items"]), 1)
