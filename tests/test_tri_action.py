import tempfile
import unittest
from unittest.mock import patch

from frostscope import network_history, services, store, tri_action
from frostscope.app import create

IP = "192.168.50.7"
NOTE = dict(
    action="save",
    title="Service window",
    category="Info",
    priority="Medium",
    content="Private reminder",
    steps="Check the calendar.",
    link="https://example.org/runbook",
    revision="",
)


class TriActionTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.app = create(tmp, "tri-action-test")
        self.c = self.app.test_client()
        self.c.environ_base["HTTP_X_FROSTSCOPE"] = "1"
        self.st = self.app.extensions["store"]
        self.post("login", password="tri-action-test")
        self.post("settings", scheduled=False, services=True, ranges=IP, ports="80,443")
        self.hit(503)
        self.key = self.site()["triKey"]

    def hit(self, code, landing="", final=None):
        with self.st.open(True) as db:
            store.record(
                db,
                IP,
                80,
                dict(code=code, title="Desk", url=f"http://{IP}/", landing=landing, landing_code=final),
                None,
                2,
            )

    def site(self):
        return self.c.get("/api/state").json["sites"][0]

    def items(self):
        r = self.c.get("/api/tri-action")
        self.assertEqual(r.status_code, 200)
        return r.json

    def item(self, key):
        return self.c.get("/api/tri-action/" + key).json

    def post(self, url, **data):
        response = self.c.post("/api/" + url, json=data)
        self.assertEqual(response.status_code, 200, response.data[:120])
        return response

    def test_website_and_service_notes_are_exact_and_snapshots_are_read_only(self):
        with self.st.open(True) as db:
            services.save(db, 1, (IP, "ssh", 22), "open")
            services.save(db, 1, (IP, "rdp", 22), "closed")
            db.execute("INSERT INTO runs(id,mode) VALUES(1,'full')")
        rows = self.c.get("/api/services").json["items"]
        ssh = next(r for r in rows if r["kind"] == "ssh")["triKey"]
        other = next(r for r in rows if r["kind"] == "rdp")["triKey"]
        self.post("tri-action/" + ssh, **NOTE)
        self.assertIsNone(self.item(other)["note"])
        self.assertIsNone(self.item(self.key)["note"])
        self.assertEqual(self.item(ssh)["note"]["content"], NOTE["content"])
        service = self.c.get("/api/network").json[0]["services"][0]
        self.assertEqual(service["triKey"], ssh)
        self.assertTrue(service["hasNote"])
        self.post("tri-action/" + self.key, **NOTE)
        self.assertEqual(self.site()["notes"], NOTE["content"])
        self.assertNotIn(b"Private reminder", self.post("export").data)
        self.assertIn(b"Private reminder", self.post("export", columns=["Notes"]).data)
        with self.st.open(True) as db:
            network_history.capture(db, None, 1)
        saved = self.c.get("/api/network/history/1").data
        for part in (b"Private reminder", b"triKey", b"hasNote"):
            self.assertNotIn(part, saved)
        self.assertNotIn(
            "Private reminder", self.c.get("/api/tri-action?picker=1").get_data(as_text=True)
        )
        self.post("settings", services=False)
        self.assertNotIn(ssh, str(self.items()))
        self.assertEqual(self.c.get("/api/tri-action/" + ssh).status_code, 400)
        self.post("settings", services=True)
        self.assertEqual(self.item(ssh)["note"]["title"], NOTE["title"])
        self.post("inventory/reset", confirmation="CLEAR")
        self.assertEqual(self.items(), [])

    def test_existing_notes_survive_changes_and_reattach_only_on_exact_return(self):
        self.post("sites/1", notes="Previous instructions")
        old = self.item(self.key)["note"]
        self.assertEqual(old["content"], "Previous instructions")
        self.hit(301, f"https://{IP}/login", 200)
        self.assertFalse(self.site()["hasNote"])
        self.assertFalse(self.site()["notes"])
        self.assertTrue(self.item(self.key)["archived"])
        self.assertEqual(self.item(self.key)["note"]["content"], old["content"])
        second = self.site()["triKey"]
        self.post("tri-action/" + second, **NOTE)
        self.hit(301, f"https://{IP}/admin", 503)
        self.assertNotIn("Private reminder", self.site()["notes"])
        self.assertTrue(self.item(second)["archived"])
        self.hit(301, f"https://{IP}/login", 200)
        self.assertEqual(self.site()["notes"], "Private reminder")
        self.assertFalse(self.item(second)["archived"])
        self.hit(200)
        self.assertEqual(self.site()["notes"], "Previous instructions")

    def test_invalid_stale_and_unauthorized_writes(self):
        endpoint = "/api/tri-action/" + self.key
        self.assertEqual(self.app.test_client().get(endpoint).status_code, 401)
        self.assertEqual(
            self.c.post(endpoint, headers={"X-FrostScope": "0"}, json=NOTE).status_code, 403
        )
        for changes in [
            dict(content=" "),
            dict(content="a" * 1001),
            dict(category="Other"),
            dict(link="javascript:alert(1)"),
            dict(link="https://u:p@example.org"),
            dict(link="//example.org"),
            dict(link="https://example.org/\njs"),
            dict(priority="Unspecified"),
            dict(action="execute"),
        ]:
            self.assertEqual(self.c.post(endpoint, json=NOTE | changes).status_code, 400)
        self.post("tri-action/" + self.key, **NOTE)
        revision = self.item(self.key)["note"]["revision"]
        self.assertEqual(self.c.post(endpoint, json=NOTE).status_code, 400)
        self.post("tri-action/" + self.key, **(NOTE | dict(revision=revision, title="Newer")))
        self.assertEqual(
            self.c.post(endpoint, json=dict(action="delete", revision=revision)).status_code, 400
        )
        self.assertEqual(self.item(self.key)["note"]["title"], "Newer")
        self.post(
            "tri-action/" + self.key, action="delete", revision=self.item(self.key)["note"]["revision"]
        )
        self.assertFalse(self.site()["notes"])
        self.assertIsNone(self.item(self.key)["note"])

    def test_review_checks_evidence_and_never_changes_the_underlying_site(self):
        tip = self.items()[0]["tip"]
        self.assertEqual(tip["category"], "Issue")
        url = "tri-action/" + self.key
        decision = dict(action="review", token=tip["token"], reviewed=True)
        self.post(url, **decision)
        self.assertTrue(self.item(self.key)["tip"]["reviewed"])
        self.assertEqual(self.c.post("/api/" + url, json=decision).status_code, 400)
        self.assertEqual(self.site()["code"], 503)
        self.post(url, **(decision | dict(reviewed=False)))
        self.assertFalse(self.item(self.key)["tip"]["reviewed"])
        self.hit(401)
        self.assertEqual(self.c.post("/api/" + url, json=decision).status_code, 400)
        self.assertEqual(self.items()[0]["tip"]["category"], "Info")
        self.post("sites/1", excluded=True)
        self.assertEqual(self.items(), [])
        self.post("sites/1", excluded=False)
        self.hit(200)
        self.assertEqual(self.items(), [])
        self.post("sites/1", favorite=True)
        self.assertEqual(self.items()[0]["tip"]["category"], "Improvement")
        self.post("sites/1", label="Lab")
        self.assertEqual(self.items(), [])

    def test_unanswered_checks_and_never_open_ports_are_not_issues(self):
        self.hit(200)
        with self.st.open(True) as db:
            services.save(db, 1, (IP, "ssh", 22), "closed")
            services.save(db, 1, (IP, "snmp", 161), "unknown")
        self.assertEqual(self.items(), [])
        with self.st.open(True) as db:
            services.save(db, 2, (IP, "ssh", 22), "open")
            services.save(db, 3, (IP, "ssh", 22), "closed")
        self.assertEqual(self.items()[0]["source"], "service")
        self.assertIn("Previously open", self.items()[0]["tip"]["title"])

    def test_offline_review_lasts_through_repeated_misses_and_resets_after_recovery(self):
        def miss():
            with self.st.open(True) as db:
                store.record(db, IP, 80, None, None, 2)

        miss()
        self.assertEqual(self.items(), [])
        miss()
        tip = self.items()[0]["tip"]
        self.post("tri-action/" + self.key, action="review", token=tip["token"], reviewed=True)
        miss()
        self.assertTrue(self.items()[0]["tip"]["reviewed"])
        self.hit(200)
        self.assertEqual(self.items(), [])
        miss()
        miss()
        self.assertFalse(self.items()[0]["tip"]["reviewed"])

    def test_dns_tips_require_confirmed_comparisons_and_exact_record_values(self):
        self.hit(200)
        self.post("settings", pihole=True)
        row = dict(
            name="desk.test", kind="A", value=IP, held=False, clashes=[], slots=[1], status="Missing"
        )
        view = dict(
            nodes=[
                dict(slot=1, online=True, node="East", address="East"),
                dict(slot=2, online=False, node="West", address="West"),
            ],
            records=[row],
        )
        with patch.object(self.app.extensions["plugin"], "view", return_value=view):
            self.assertEqual(self.items(), [])
            view["nodes"][1]["online"] = True
            tip = self.items()[0]
            self.assertIn("West", tip["tip"]["evidence"])
            self.assertEqual(tip["key"], self.c.get("/api/pihole").json["records"][0]["triKey"])
            self.post("tri-action/" + tip["key"], **NOTE)
            row["value"] = "192.168.50.8"
            self.assertNotEqual(tip["key"], tri_action.key("dns", row))
            self.assertIsNone(self.item(tri_action.key("dns", row))["note"])
            row["held"] = True
            self.assertTrue(self.items()[0]["archived"])
            self.post("settings", pihole=False)
            self.assertEqual(self.items(), [])
