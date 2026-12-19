import copy
import csv
import io
import tempfile
import unittest
from unittest.mock import patch

from frostscope import dns_records as records
from frostscope import pihole
from frostscope.app import create

SITE = ("printer.test", "A", "192.168.50.9")
DELETE = records.entry(SITE, "delete")
ADD = records.entry(SITE, "add")
EMPTY = {"hosts": [], "cnameRecords": []}


class RecordTests(unittest.TestCase):
    def test_exact_deletion_preserves_siblings_and_ttl(self):
        old = dict(
            hosts=["192.168.50.9 PRINTER.test. files.test", "2001:db8::1 printer.test"],
            cnameRecords=["Alias.test,Printer.test,060", "other.test,files.test"],
        )
        changes = [
            DELETE,
            dict(action="delete", name="alias.test", kind="CNAME", value="printer.test,60"),
        ]
        result = records.modify(old, records.normalize(changes))
        self.assertEqual(result["hosts"], ["192.168.50.9 files.test", "2001:db8::1 printer.test"])
        self.assertEqual(result["cnameRecords"], ["other.test,files.test"])
        self.assertEqual(records.modify(result, changes), result)
        self.assertIn(SITE, records.triples(old))

    def test_csv_validation_and_conflicts(self):
        self.assertEqual(records.imported("Type,Record\nhosts,192.168.50.9 Printer.TEST."), [ADD])
        for raw in (
            "Name,Type,Value\nx.test,A,::1",
            "Name,Type,Value\nx.test,CNAME,x.test",
            "Name,Type,Value\nx.test,AAAA,fe80::1%eth1",
            "Name,Type,Value\nx.test,TXT,test",
            "Type,Record\nbad,2",
            "Name,Type,Value\nuser invalid,A,192.0.2.1",
        ):
            with self.assertRaises(ValueError):
                records.imported(raw)
        for change in (dict(ADD, kind="CNAME", value="target.test"), dict(ADD, value="192.0.2.22")):
            with self.assertRaises(ValueError):
                records.modify(records.modify(EMPTY, [ADD]), [change])
        with self.assertRaises(ValueError):
            records.modify(
                EMPTY, [dict(ADD, name=a, kind="CNAME", value=b) for a, b in (("a", "b"), ("b", "a"))]
            )


class ReviewTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.app = create(d.name, "dns-test-only")
        self.plug = self.app.extensions["plugin"]
        self.client = self.app.test_client()
        self.client.environ_base["HTTP_X_FROSTSCOPE"] = "1"
        self.post("login", password="dns-test-only")
        self.post("settings", pihole=True, scheduled=False, ranges="192.168.50.1-192.168.50.20")
        self.nodes = [
            dict(
                address=f"http://192.168.50.{i}", slot=i, node=f"node-{i}", auth="none", readonly=i == 3
            )
            for i in range(1, 4)
        ]
        self.plug.servers.write(self.nodes)
        self.data = {
            n["address"]: dict(
                hosts=["192.168.50.9 printer.test keep.test"], cnameRecords=["print.test,printer.test"]
            )
            for n in self.nodes
        }
        self.offline = set()
        self.writes = []

        def fake_api(api, method, path, body=None):
            a = "http://" + api.u.hostname
            if a in self.offline:
                raise pihole.Issue("Offline")
            if method == "GET":
                return {"config": {"dns": copy.deepcopy(self.data[a])}}
            self.assertEqual((method, path), ("PATCH", "config"))
            self.assertFalse(api.readonly)
            # A durable backup of the exact old content must already exist before each PATCH.
            with self.plug.store.open() as db:
                snap = db.execute(
                    "SELECT before_id FROM dns_changes WHERE address=? ORDER BY id DESC LIMIT 1", (a,)
                ).fetchone()
                self.assertEqual(self.plug._snapshot(db, snap[0]), self.data[a])
            self.writes.append(a)
            self.data[a].update(body["config"]["dns"])
            return {}

        self.enterContext(patch.object(pihole.API, "call", fake_api))
        self.enterContext(patch("frostscope.pihole.time.sleep", return_value=None))
        self.act("refresh")

    def post(self, path, code=200, **data):
        response = self.client.post("/api/" + path, json=data)
        self.assertEqual(response.status_code, code, response.data[:180])
        return response.json

    def view(self):
        return self.client.get("/api/pihole").json

    def act(self, action, code=200, **data):
        view = self.view()
        data.setdefault("revision", view["revision"])
        data.setdefault("snapshot", view["snapshot"])
        result = self.post("pihole", action=action, code=code, **data)
        self.assertTrue(self.plug.lock.acquire(timeout=5))
        self.plug.lock.release()
        return result

    def test_read_only_review_drift_and_expiry(self):
        self.assertEqual(self.view()["records"][0]["status"], "Synced")
        self.act("sync", 400)
        self.act("review", 400, mode="manual", slots=[3], ops=[DELETE])
        self.act("review", 400, mode="manual", slots=[2], ops=[DELETE], snapshot="stale")
        tok = self.act("review", mode="manual", slots=[1], ops=[DELETE])["token"]
        self.assertEqual(self.writes, [])
        self.act("refresh")
        self.act("commit", 400, token=tok)
        tok = self.act("review", mode="manual", slots=[1], ops=[DELETE])["token"]
        self.data[self.nodes[0]["address"]]["hosts"].append("192.168.50.10 changed.test")
        self.act("commit", token=tok)
        self.assertIn("changed", self.view()["pending"][0]["message"])
        self.act("commit", 400, token=tok)
        self.assertFalse(self.writes)
        self.act("refresh")
        tok = self.act("review", mode="manual", slots=[2], ops=[DELETE])["token"]
        self.post("settings", pihole=False)
        self.assertEqual(self.client.get("/api/pihole/records.csv").status_code, 404)
        self.post("settings", pihole=True)
        self.act("commit", 400, token=tok)

    def test_offline_delete_return_retry_and_restore(self):
        a, b, c = [n["address"] for n in self.nodes]
        self.offline.add(b)
        self.act("refresh")
        view = self.view()
        self.assertFalse(view["nodes"][1]["online"])
        self.assertTrue(view["nodes"][1]["last"])
        reviewed = self.act("review", mode="manual", slots=[1, 2], ops=[DELETE])
        self.assertEqual([p["online"] for p in reviewed["plans"]], [True, False])
        self.act("commit", token=reviewed["token"])
        self.assertEqual(self.writes, [a])
        info = self.view()
        pending = info["pending"][0]
        self.assertEqual(pending["address"], b)
        self.assertNotIn(SITE, records.triples(self.data[a]))
        self.assertEqual(self.data[a]["hosts"], ["192.168.50.9 keep.test"])
        self.assertIn(SITE, records.triples(self.data[c]))
        self.post("inventory/reset", confirmation="CLEAR")
        self.assertEqual(self.view()["pending"], [pending])
        self.offline.clear()
        self.act("refresh")
        self.assertTrue(next(r for r in self.view()["records"] if records.key(r) == SITE)["held"])
        self.act("review", 400, mode="sync", slots=[1, 2])
        self.assertEqual(self.writes, [a])
        retry = self.act("review", mode="retry", id=pending["id"])
        self.act("commit", token=retry["token"])
        self.assertEqual(self.writes, [a, b])
        self.assertFalse(self.view()["pending"])
        before = self.view()["history"][0]["before_id"]
        self.assertIn(records.entry(SITE), self.client.get(f"/api/pihole/{before}/records").json)
        restore = self.act("review", mode="manual", slots=[1, 2], ops=[ADD])
        self.act("commit", token=restore["token"])
        self.assertEqual(self.writes, [a, b, a, b])
        self.assertTrue(all(r["status"] == "Synced" and not r["held"] for r in self.view()["records"]))

    def test_sync_csv_and_cached_aliases(self):
        a, b, c = [n["address"] for n in self.nodes]
        self.data[a]["hosts"].extend(["192.168.50.6 lab.test", "192.168.50.7 x.test"])
        self.data[b]["hosts"].append("192.168.50.8 x.test")
        self.act("refresh")
        data = self.client.get("/api/pihole/records.csv").data.decode("utf-8-sig")
        self.assertIn("Conflict", data)
        self.assertEqual(
            len(self.act("import", csv=data)["ops"]), len(list(csv.DictReader(io.StringIO(data))))
        )
        review = self.act("review", mode="sync", slots=[1, 2])
        self.assertEqual([r["name"] for r in review["plans"][0]["ops"]], ["lab.test"])
        self.act("commit", token=review["token"])
        self.assertEqual(self.writes, [b])
        self.assertNotIn("192.168.50.6 lab.test", self.data[c]["hosts"])
        hosts = self.client.get("/api/network").json
        self.assertEqual(hosts[8]["dns_aliases"], ["keep.test", "print.test", "printer.test"])
        self.assertEqual(hosts[8]["status"], "Unknown")
        self.post("settings", pihole=False)
        self.assertNotIn("dns_aliases", self.client.get("/api/network").json[8])
