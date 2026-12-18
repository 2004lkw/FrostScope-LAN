import csv
import io
import tempfile
import unittest
from unittest.mock import patch

from frostscope import probe, reachability, store
from frostscope.app import create
from frostscope.updates import ReleaseError


class LogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.app = create(tmp.name, "test-only-secret-never-log")
        self.client = self.app.test_client()
        self.client.environ_base["HTTP_X_FROSTSCOPE"] = "1"
        self.store = self.app.extensions["store"]
        self.client.post("/api/login", json={"password": "test-only-secret-never-log"})

    def logs(self, **filters):
        response = self.client.get("/api/logs", query_string=filters)
        self.assertEqual(response.status_code, 200)
        return response.json["items"]

    def test_access_and_validation(self):
        for path in ("/api/logs", "/api/logs.csv"):
            self.assertEqual(self.app.test_client().get(path).status_code, 401)
            for query in ("source=other", "level=bad", "before=-1", "q=" + "x" * 121):
                self.assertEqual(self.client.get(path + "?" + query).status_code, 400)

    def test_login_and_release_failure_do_not_include_secrets(self):
        self.client.post("/api/login", json={"password": "private-input", "code": "private-code"})
        with patch(
            "frostscope.updates.latest",
            side_effect=ReleaseError("DNS lookup failed for api.github.com."),
        ):
            response = self.client.post("/api/updates", json={"action": "check"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("DNS lookup", self.logs(source="application", level="error")[0]["message"])
        self.assertEqual(len(self.logs(level="warning")), 1)
        self.assertEqual(self.logs(source="scanner"), [])
        for path in ("/api/logs", "/api/logs.csv"):
            data = self.client.get(path).data
            for secret in (b"test-only-secret", b"private-input", b"private-code"):
                self.assertNotIn(secret, data)

    def test_order_retention_paging_and_filtered_csv(self):
        with self.store.open(True) as db:
            for n in range(store.LOG_LIMIT):
                store.scan_log(db, n + 1, f"Result {n}")
            store.app_log(db, "Bad connection", "warning")
            store.scan_log(db, 1, "One 'literal' 100% _", "warning")
            count = db.execute("SELECT COUNT(*) FROM log_entries").fetchone()[0]
            self.assertEqual(count, store.LOG_LIMIT)
        first = self.client.get("/api/logs?source=combined").json
        self.assertEqual(len(first["items"]), 100)
        self.assertTrue(first["more"])
        self.assertEqual([r["source"] for r in first["items"][:2]], ["scanner", "application"])
        before = first["items"][-1]["id"]
        with self.store.open(True) as db:
            store.app_log(db, "Newer")
        self.assertEqual(self.logs(before=before)[0]["id"], before - 1)
        self.assertEqual(len(self.logs(q="'literal' 100% _")), 1)
        self.assertEqual(len(self.logs(q="sCaN #1", level="warning")), 1)
        report = self.client.get("/api/logs.csv?source=scanner&level=warning")
        data = list(csv.DictReader(io.StringIO(report.data.decode("utf-8-sig"))))
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["Message"], "One 'literal' 100% _")
        self.assertEqual(data[0]["Scan ID"], "1")

    def test_scan_milestones_restart_and_inventory_reset(self):
        with (
            patch.object(reachability, "ping", return_value=("unavailable", None)),
            patch.object(probe, "check", return_value=None),
        ):
            response = self.client.post(
                "/api/scan", json={"mode": "targeted", "ranges": "192.168.50.9", "ports": "80"}
            )
            self.app.extensions["jobs"].worker.join(5)
        run = response.json["id"]
        messages = self.logs(source="scanner")
        self.assertTrue(all(row["run"] == run for row in messages))
        self.assertIn("started", messages[-1]["message"])
        self.assertIn("completed", messages[0]["message"])
        self.assertIn("Ping unavailable", self.logs(level="warning")[0]["message"])
        with self.store.open(True) as db:
            db.execute("INSERT INTO runs(mode,state) VALUES('scheduled','running')")
        store.Store(self.root)
        self.assertIn("interrupted", self.logs(source="scanner")[0]["message"])
        self.client.post("/api/inventory/reset", json={"confirmation": "CLEAR"})
        self.assertEqual(self.logs(source="scanner"), [])
        self.assertIn("cleared", self.logs(source="application")[0]["message"])
