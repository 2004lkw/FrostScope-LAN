import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from frostscope import network_history, oui, pihole, store, unifi
from frostscope import unifi_api as api
from frostscope.app import create

IP = "192.168.50.5"
OTHER = "192.168.50.7"
KEY = "fixture-only-local-key"
SERVER = dict(name="Workshop", address="192.168.50.2", key=KEY)
FAV = "/api/network/favorite"
URI = "/api/unifi"


def client(ip=IP, name="Printer", mac="02:00:00:00:00:01"):
    return api.device(dict(name=name, type="WIRED", ipAddress=ip, macAddress=mac), False, {ip})


def example(*items):
    return [dict(id="location", name="Local", devices=list(items), dns={(IP, "laser.test")})], ""


class Inventory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.app = create(tmp.name, "private-test-pass")
        self.c = self.app.test_client()
        self.c.environ_base["HTTP_X_FROSTSCOPE"] = "1"
        self.c.post("/api/login", json={"password": "private-test-pass"})
        self.store = self.app.extensions["store"]
        self.insights = self.app.extensions["insights"]
        with self.store.open(True) as db:
            store.put(
                db,
                "settings",
                dict(scheduled=False, ranges="192.168.50.1-192.168.50.12", pihole=True, unifi=True),
            )

    def act(self, action, **values):
        r = self.c.post(
            URI, json=dict(action=action, revision=self.c.get(URI).json["revision"], **values)
        )
        self.assertEqual(r.status_code, 200, r.json)
        return r.json

    def test_only_a_matching_separate_mac_suffix_is_hidden(self):
        for name, addr, expected in [
            ("Workshop TV Ab:0F", "00:00:0c:44:ab:0f", "Workshop TV"),
            ("Workshop TV   ab:0f", "00-00-0C-44-AB-0F", "Workshop TV"),
            ("TV ab:0f", "00:00:0c:44:ab:0e", "TV ab:0f"),
            ("TV ab:0f", None, "TV ab:0f"),
            ("TV ab:0f", "ab:0f", "TV ab:0f"),
            ("ab:0f", "00:00:0c:44:ab:0f", "ab:0f"),
            ("TV-ab:0f", "00:00:0c:44:ab:0f", "TV-ab:0f"),
            ("TV ab:0f upstairs", "00:00:0c:44:ab:0f", "TV ab:0f upstairs"),
        ]:
            self.assertEqual(unifi.display_name(dict(name=name, mac=addr)), expected)

    def test_clean_names_in_live_history_and_export_without_changing_identity(self):
        first = client(name="Workshop TV 00:01")
        other = client(name="Workshop TV 00:02", mac="02:00:00:00:00:02")
        with self.store.open(True) as db:
            store.put(db, "unifi_names", {"a": "Workshop"})
            db.execute("INSERT INTO host_labels VALUES(?,?)", (IP, "Custom TV 00:01"))
            unifi.cache(db, "a", *example(first, other), store.now())
            db.execute("INSERT INTO runs(id,mode) VALUES(1,'full')")
            network_history.capture(db, None, 1)
            self.assertEqual(
                next(h for h in network_history.current(db, None, for_snapshot=True) if h["ip"] == IP)[
                    "unifi"
                ]["devices"][0]["name"],
                first["name"],
            )
        for view in (
            self.c.get("/api/network").json,
            self.c.get("/api/network/history/1").json["hosts"],
        ):
            host = next(h for h in view if h["ip"] == IP)
            self.assertEqual(host["device_name"], "Custom TV 00:01")
            devices = host["unifi"]["devices"]
            self.assertEqual([d["name"] for d in devices], ["Workshop TV"] * 2)
            self.assertEqual({d["mac"] for d in devices}, {first["mac"], other["mac"]})
        report = dict(report="network", addresses=[IP], columns=["UniFi names", "UniFi MAC"])
        data = self.c.post("/api/export", json=report).get_data(as_text=True)
        self.assertIn("Workshop TV", data)
        self.assertNotIn(first["name"], data)
        self.assertIn(first["mac"], data)
        self.assertIn(other["mac"], data)
        with self.store.open(True) as db:
            raw = {json.loads(r[0])["name"] for r in db.execute("SELECT details FROM unifi_clients")}
            self.assertEqual(raw, {first["name"], other["name"]})
            unifi.cache(db, "a", *example(client(name="Workshop TV"), other), store.now())
            self.assertIsNone(db.execute("SELECT message FROM unifi_changes").fetchone())
            unifi.cache(db, "a", *example(client(name="Lobby TV 00:01"), other), store.now())
            self.assertEqual(
                db.execute("SELECT message FROM unifi_changes").fetchone()[0],
                "Workshop TV renamed to Lobby TV",
            )

    def test_offline_prefix_lookup(self):
        self.assertGreater(len(oui.assignments()), 50000)
        for mac, prefix, owner in [
            ("b8-27-eb-00-00-01", "B827EB", "Raspberry Pi"),
            ("0055DA000001", "0055DA0", "Shinko Technos"),
            ("00:1b:c5:00:00:01", "001BC5000", "Converging Systems"),
            ("00:50:c2:f7:1a:bc", "0050C2F71", "RF Code"),
            ("ac:de:48:00:00:01", "ACDE48", "Private registration"),
            ("02:00:00:00:00:01", "", "Locally assigned"),
            ("01:00:5e:00:00:00", "", "Group address"),
        ]:
            vendor, matched = oui.lookup(mac)
            self.assertEqual(matched, prefix)
            self.assertIn(owner, vendor)
        for value in [None, "bad", "00:00:00:00:00:00", "ffffffffffff"]:
            self.assertEqual(oui.lookup(value), ("", ""))
        with patch.object(oui, "assignments", return_value={"00000C": "A", "00000C0": "B"}):
            self.assertEqual(oui.lookup("00000C000001"), ("B", "00000C0"))
            self.assertEqual(oui.lookup("004000000001"), ("Unknown vendor", ""))

    def test_vendor_per_mac_in_live_and_old_views_with_export_and_addon_privacy(self):
        devices = [client(IP, mac="00:00:0c:00:00:01"), client(IP)]
        with self.store.open(True) as db:
            store.put(db, "unifi_names", {"a": "Workshop"})
            unifi.cache(db, "a", example(*devices)[0], "", store.now())
            db.execute("INSERT INTO runs(id,mode) VALUES(1,'full')")
            network_history.capture(db, None, 1)
        for view in [
            self.c.get("/api/network").json,
            self.c.get("/api/network/history/1").json["hosts"],
        ]:
            linked = next(h for h in view if h["ip"] == IP)["unifi"]["devices"]
            owners = {d["mac"]: d["vendor"] for d in linked}
            self.assertIn("Cisco", owners[devices[0]["mac"]])
            self.assertEqual(owners[devices[1]["mac"]], "Locally assigned")
        cols = ["MAC vendor", "IEEE prefix"]
        report = dict(report="network", addresses=[IP], columns=cols)
        csv = self.c.post("/api/export", json=report).get_data(as_text=True)
        self.assertIn("00:00:0c:00:00:01 · Cisco", csv)
        self.assertIn("02:00:00:00:00:01 · Locally assigned", csv)
        self.assertIn("00000C/24", csv)
        self.c.post("/api/settings", json=dict(unifi=False))
        self.assertTrue(set(cols).isdisjoint(self.c.get("/api/state").json["exportFields"]["network"]))
        self.assertEqual(self.c.post("/api/export", json=report).status_code, 400)
        self.assertNotIn("Cisco", self.c.get("/api/network/history/1").get_data(as_text=True))

    def test_address_favorites(self):
        self.assertEqual(
            self.app.test_client()
            .post(FAV, json={"ip": IP, "favorite": True}, headers={"X-FrostScope": "1"})
            .status_code,
            401,
        )
        for bad in ("192.168.50.20", "example.test", "127.0.0.1"):
            self.assertEqual(self.c.post(FAV, json=dict(ip=bad, favorite=True)).status_code, 400)
        for ip in [IP, IP, OTHER]:
            self.assertTrue(self.c.post(FAV, json=dict(ip=ip, favorite=True)).json["ok"])
        self.assertEqual(self.c.get("/api/state").json["deviceFavorites"], [IP, OTHER])
        with store.Store(self.root).open(True) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM host_favorites").fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT count(*) FROM sites").fetchone()[0], 0)
            store.put(db, "settings", dict(ranges=OTHER, scheduled=False))
        self.c.post(FAV, json=dict(ip=IP, favorite=False))
        self.assertEqual(self.c.get("/api/state").json["deviceFavorites"], [OTHER])
        self.c.post("/api/inventory/reset", json={"confirmation": "CLEAR"})
        self.assertEqual(self.c.get("/api/state").json["deviceFavorites"], [])

    def test_evidence_is_per_dns_view_and_positive_only(self):
        nodes = [
            dict(node=str(i), address="http://192.168.50." + str(i), slot=i, auth="none", fingerprint="")
            for i in (1, 2)
        ]
        self.enterContext(
            patch.object(self.app.extensions["plugin"], "configured", return_value=(nodes, "fixture"))
        )
        with self.store.open(True) as db:
            pihole.save(
                db,
                nodes[0],
                dict(
                    hosts=[
                        IP + " laser.test",
                        "192.168.50.9 unused.test",
                        "2001:db8::5 v6.test",
                        "192.168.50.10 old.test",
                    ],
                    cnameRecords=[
                        "alias.test,laser.test,60",
                        "loop.test,loop.test",
                        "lost.test,elsewhere.test",
                    ],
                ),
                "Test",
            )
            pihole.save(db, nodes[1], dict(hosts=[OTHER + " elsewhere.test"], cnameRecords=[]), "Test")
            db.execute("INSERT INTO pings VALUES(?, 'silent',NULL, 1000,10)", (IP,))
            db.execute("INSERT INTO services VALUES(?, 'ssh',22,'closed',1000,15,30)", (IP,))
            db.execute("INSERT INTO pings VALUES(?, 'reply',1,50,50)", (OTHER,))
            hit = dict(url="http://" + IP, title="Printer", code=200)
            store.record(db, IP, 80, hit, None, 1, ts=20)
            store.record(db, IP, 80, None, None, 1, ts=60)
            store.record(db, "192.168.50.10", 80, hit, None, 1, ts=80, imported=True)
        records = {r["name"]: r for r in self.c.get("/api/pihole").json["records"]}
        for name in ("laser.test", "alias.test"):
            self.assertEqual(records[name]["last_seen"], 30)
            self.assertEqual(records[name]["seen_by"], ["SSH · 22"])
            self.assertEqual([e["ts"] for e in records[name]["evidence"]], [30, 20, 10])
        self.assertEqual(records["elsewhere.test"]["seen_by"], ["Ping"])
        self.assertTrue(records["unused.test"]["tracked"])
        for name in ("unused.test", "v6.test", "loop.test", "lost.test", "old.test"):
            self.assertIsNone(records[name]["last_seen"])
        self.assertTrue(records["lost.test"]["uncertain"])
        self.assertFalse(records["v6.test"]["tracked"])
        csv = self.c.get("/api/pihole/records.csv").data.decode("utf-8-sig")
        self.assertIn("Last seen UTC,Seen by", csv)
        self.assertIn("SSH · 22", csv)

    def test_offline_cache_privacy_and_reset(self):
        self.act("save", **SERVER)
        info = self.c.get(URI).json
        self.assertNotIn(KEY, json.dumps(info))
        uid = info["controllers"][0]["id"]
        self.assertNotIn(KEY.encode(), (self.root / "unifi-controllers.enc").read_bytes())
        self.assertNotIn(KEY.encode(), self.c.get("/api/backup").data)
        with patch.object(api, "fetch", return_value=example(client())):
            self.act("refresh")
            with self.insights.lock:
                pass

        def host():
            return next(r for r in self.c.get("/api/network").json if r["ip"] == IP)

        self.assertTrue(host()["unifi"]["live"])
        self.assertEqual(host()["status"], "Unknown")
        self.assertEqual(host()["unifi"]["dns"][0]["name"], "laser.test")
        with self.store.open(True) as db:
            db.execute("INSERT INTO runs(id,mode) VALUES(1,'full')")
            network_history.capture(db, None, 1)
        with patch.object(api, "fetch", side_effect=RuntimeError(KEY)):
            self.act("refresh", id=uid)
            with self.insights.lock:
                pass
        self.assertFalse(host()["unifi"]["live"])
        self.assertNotIn(KEY, self.c.get(URI).get_data(as_text=True))
        self.assertIn(
            "UniFi locations",
            self.c.post("/api/export", json=dict(report="network")).get_data(as_text=True),
        )
        self.assertEqual(self.c.post("/api/settings", json={"unifi": False}).status_code, 200)
        self.assertEqual(self.c.get(URI).status_code, 404)
        self.assertEqual(self.c.post(URI, json={"action": "refresh"}).status_code, 404)
        self.assertNotIn("unifi", host())
        self.assertNotIn("unifi", self.c.get("/api/network/history/1").get_data(as_text=True))
        self.assertNotIn(
            "UniFi locations",
            self.c.post("/api/export", json=dict(report="network")).get_data(as_text=True),
        )
        self.c.post("/api/settings", json={"unifi": True})
        self.c.post("/api/inventory/reset", json={"confirmation": "CLEAR"})
        self.assertNotIn("unifi", host())
        self.assertEqual(self.c.get(URI).json["controllers"][0]["id"], uid)

    def test_multiple_locations_and_move(self):
        for index in range(18):
            self.act("save", **dict(SERVER, address=f"192.168.50.{index + 2}", name=f"Console {index}"))
        controllers = self.c.get(URI).json["controllers"]
        self.assertEqual(len(controllers), 18)
        a, b = [d["id"] for d in controllers[:2]]
        with self.store.open(True) as db:
            for uid, device in [(a, client()), (b, client(mac="02:00:00:00:00:02"))]:
                unifi.cache(db, uid, *example(device), store.now() - 1)
            hosts = network_history.current(db, None)
            self.assertTrue(next(h for h in hosts if h["ip"] == IP)["unifi"]["warnings"])
            unifi.cache(db, a, *example(client(OTHER)), store.now())
        self.assertIn(IP, self.c.get(URI).json["changes"][0]["message"])
        self.act("remove", id=a)
        self.assertEqual(len(self.c.get(URI).json["controllers"]), 17)
        self.assertEqual(self.c.get(URI).json["changes"], [])


class Controller(unittest.TestCase):
    def test_origin_and_vault_reuse(self):
        for endpoint in (
            "http://192.168.50.1",
            "localhost",
            "127.0.0.1",
            "https://example.test",
            "192.168.50.1/api",
            "user@192.168.50.1",
        ):
            with self.assertRaises(ValueError):
                api.origin(endpoint)
        item = api.candidate([], SERVER)
        change = dict(item, key="")
        self.assertEqual(api.candidate([item], change)["key"], KEY)
        for field, value in (("address", OTHER), ("fingerprint", "ab" * 32)):
            with self.assertRaises(ValueError):
                api.candidate([item], {**change, field: value})

    @patch("frostscope.unifi_api.http.client.HTTPSConnection")
    def test_tls_precedes_api_key_and_no_redirects(self, https):
        conn = https.return_value
        conn.sock.getpeercert.return_value = b"fixture"
        pin = api.request(IP)
        with self.assertRaises(api.Unavailable):
            api.request(IP, "ab" * 32, "/sites", KEY)
        conn.request.assert_not_called()
        conn.getresponse.return_value.status = 302
        with self.assertRaises(api.Unavailable):
            api.request(IP, pin, "/sites", KEY)
        self.assertEqual(conn.request.call_count, 1)
        self.assertEqual(conn.request.call_args.args, ("GET", api.BASE + "/sites"))

    def test_paging_and_policies(self):
        server = api.candidate([], SERVER)

        def page(addr, pin, path, key):
            self.assertEqual(key, KEY)
            if path.startswith("/sites?"):
                return dict(data=[dict(id="site")], totalCount=1)
            if "/devices?" in path:
                raise api.Unavailable("Optional")
            if "/dns/policies?" in path:
                return dict(
                    data=[
                        dict(type="A_RECORD", domain="p.test", ipv4Address=IP, enabled=True),
                        dict(type="CNAME_RECORD", targetDomain="p.test", domain="c.test", enabled=True),
                        dict(type="A_RECORD", domain="skip.test", ipv4Address=IP, enabled=False),
                    ],
                    totalCount=3,
                )
            return dict(data=[dict(ipAddress=IP if "offset=1" in path else OTHER)], totalCount=2)

        with patch.object(api, "request", side_effect=page):
            sites, warning = api.fetch(server, {IP})
        self.assertTrue(warning)
        self.assertEqual(len(sites[0]["devices"]), 1)
        self.assertEqual(sites[0]["dns"], {(IP, "p.test"), (IP, "c.test")})
