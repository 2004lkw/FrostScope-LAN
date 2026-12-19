import csv
import io
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from frostscope import names, network_history, probe, reachability, services, store
from frostscope.app import create


class MapTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("frostscope.names.lookup", return_value=""))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = create(tmp.name, "network-test-only")
        self.client = self.app.test_client()
        self.client.environ_base["HTTP_X_FROSTSCOPE"] = "1"
        self.post("login", password="network-test-only")
        self.post(
            "settings",
            scheduled=False,
            ranges="192.168.50.252-192.168.51.5",
            ports="80 443",
            exclude="192.168.50.253 192.168.51.4:443",
            services=True,
            service_devices="192.168.50.254 192.168.51.4",
        )
        self.store = self.app.extensions["store"]

    def post(self, route, **data):
        response = self.client.post("/api/" + route, json=data)
        self.assertEqual(response.status_code, 200, response.data[:100])
        return response

    def network(self):
        return {x["ip"]: x for x in self.client.get("/api/network").json}

    def test_states_and_export(self):
        self.assertEqual(self.app.test_client().get("/api/network").status_code, 401)
        a, b, c, d, e, f = [f"192.168.51.{i}" for i in range(6)]
        self.assertEqual(self.client.get("/api/state").json["subnets"], ["192.168.50", "192.168.51"])
        with self.store.open(True) as db:
            reachability.save(
                db,
                1,
                [
                    (a, "reply", 1.1),
                    (b, "silent", None),
                    (c, "silent", None),
                    (d, "unavailable", None),
                    (e, "silent", None),
                ],
            )
            for ip in (a, c):
                store.record(db, ip, 80, dict(code=200, url=f"http://{ip}/", title="Demo"), 1, 2)
                services.save(db, 1, (ip, "ssh", 22), "open")
            services.save(db, 1, (e, "rdp", 3389), "open")
        hosts = self.network()
        self.assertEqual(len(hosts), 10)
        self.assertEqual(hosts["192.168.50.253"]["status"], "Excluded")
        self.assertEqual(hosts[a]["status"], "Responding")
        self.assertEqual(hosts[a]["latency"], 1.1)
        self.assertEqual(hosts[b]["status"], "No response")
        self.assertEqual(hosts[c]["status"], "Responding")
        self.assertEqual(hosts[c]["web"][0]["port"], 80)
        self.assertEqual(hosts[c]["services"][0]["name"], "SSH")
        self.assertEqual(hosts[d]["status"], "Unknown")
        self.assertEqual(hosts[e]["status"], "Responding")
        self.assertEqual(hosts[f]["ping"], "untested")
        report = self.post(
            "export", report="network", subnet="192.168.51", columns=["IP address", "Ping", "Status"]
        )
        data = list(csv.DictReader(io.StringIO(report.data.decode("utf-8-sig"))))
        self.assertEqual(len(data), 6)
        self.assertEqual(data[1]["Status"], "No response")
        self.post("settings", exclude=e + ":3389")
        self.assertEqual(self.network()[e]["status"], "No response")
        self.post("inventory/reset", confirmation="CLEAR")
        self.assertTrue(all(x["ping"] == "untested" and not x["web"] for x in self.network().values()))

    def run_job(self, **args):
        with (
            patch.object(reachability, "ping", return_value=("reply", 2.1)) as ping,
            patch.object(probe, "check", return_value=None),
            patch.object(services, "check", return_value="closed"),
        ):
            self.post("scan", **args)
            self.app.extensions["jobs"].worker.join(5)
        run = self.client.get("/api/state").json["runs"][0]
        self.assertEqual(run["state"], "completed")
        self.assertEqual(run["total"], run["done"])
        self.assertEqual(run["replies"], ping.await_count)
        return [args.args[0] for args in ping.await_args_list]

    def test_job_scope_and_disabled_ping(self):
        targets = self.run_job(mode="full")
        self.assertEqual(len(targets), 9)
        self.assertEqual(len(set(targets)), 9)
        self.assertNotIn("192.168.50.253", targets)
        subset = self.run_job(mode="targeted", ranges="192.168.51.3-192.168.51.4", ports="443")
        self.assertEqual(subset, ["192.168.51.3"])
        self.assertEqual(self.run_job(mode="services"), ["192.168.50.254", "192.168.51.4"])
        self.post("settings", ping=False)
        self.assertEqual(self.run_job(mode="full"), [])
        self.assertEqual(self.network()["192.168.51.3"]["status"], "Unknown")

    def test_dns_once_per_responder_and_network_history(self):
        ip = "192.168.51.3"
        target = dict(mode="targeted", ranges=ip, ports="80,443")
        with (
            patch.object(names, "lookup", return_value="first.test") as lookup,
            patch.object(
                probe,
                "check",
                return_value=dict(code=200, url=f"http://{ip}/", title="Sample", preview="fake preview"),
            ),
            patch.object(reachability, "ping", return_value=("reply", 1.8)),
        ):
            self.post("scan", **target)
            self.app.extensions["jobs"].worker.join(5)
            lookup.assert_called_once_with(ip)
        history = self.client.get("/api/network/history").json
        self.assertEqual(len(history), 1)
        rid = history[0]["run"]
        path = f"/api/network/history/{rid}"
        self.assertEqual(self.app.test_client().get(path).status_code, 401)
        with patch.object(names, "lookup", return_value="second.test"):
            self.run_job(**target)
        self.assertEqual(self.network()[ip]["hostname"], "second.test")
        self.assertTrue(
            any(e["kind"] == "DNS name changed" for e in self.client.get("/api/state").json["events"])
        )
        historic = self.client.get(path)
        self.assertNotIn(b"fake preview", historic.data)
        host = next(h for h in historic.json["hosts"] if h["ip"] == ip)
        self.assertEqual((host["hostname"], host["latency"], len(host["web"])), ("first.test", 1.8, 2))
        self.assertEqual(host["web"][0]["title"], "Sample")
        file = self.post(
            "export", report="network", run=rid, addresses=[ip], columns=["IP address", "Reverse DNS"]
        )
        self.assertEqual(
            list(csv.reader(io.StringIO(file.data.decode("utf-8-sig"))))[1:], [[ip, "first.test"]]
        )
        self.assertEqual(len(self.client.get("/api/network/history?before=2").json), 1)
        self.run_job(**target)
        self.assertEqual(self.network()[ip]["name_state"], "unknown")
        self.assertEqual(self.network()[ip]["hostname"], "second.test")
        self.post("settings", reverse_dns=False)
        self.assertNotIn(b"first.test", self.client.get(path).data)
        self.assertNotIn("hostname", self.network()[ip])
        with self.store.open(True) as db:
            db.execute(
                "UPDATE network_history SET ts=? WHERE run=?",
                (store.now() - network_history.RETENTION - 1, rid),
            )
            network_history.prune(db)
            self.assertIsNone(db.execute("SELECT * FROM network_history WHERE run=?", (rid,)).fetchone())
        self.assertEqual(self.client.get(path).status_code, 400)
        self.assertEqual(len(self.client.get("/api/network/history").json), 2)
        self.post("inventory/reset", confirmation="CLEAR")
        self.assertFalse(self.client.get("/api/network/history").json)

    def test_no_lookups_for_unavailable_or_disabled(self):
        with (
            patch.object(names, "lookup") as lookup,
            patch.object(probe, "check", return_value=None),
            patch.object(reachability, "ping", return_value=("unavailable", None)),
        ):
            self.post("scan", mode="targeted", ranges="192.168.51.3", ports="80")
            self.app.extensions["jobs"].worker.join(5)
            self.post("settings", reverse_dns=False)
            self.run_job(mode="targeted", ranges="192.168.51.3", ports="80")
            lookup.assert_not_called()

    def test_old_runs_recover_separate_service_counts_and_export(self):
        with self.store.open(True) as db:
            db.execute("INSERT INTO runs(id,hits,mode,state) VALUES (8,2,'full','completed')")
            db.execute("INSERT INTO runs(id,mode,state) VALUES (9,'services','completed')")
            services.save(db, 8, ("192.168.51.3", "rdp", 3389), "open")
            services.save(db, 8, ("192.168.51.3", "snmp", 161), "unknown")
            services.save(db, 8, ("192.168.51.4", "snmp", 161), "responded")
            services.save(db, 9, ("192.168.51.4", "ldap", 389), "closed")
        for _ in range(2):
            store.Store(self.store.path.parent)
            second, first = self.client.get("/api/state").json["runs"]
            self.assertEqual((first["service_hits"], first["service_checks"]), (2, 3))
            self.assertEqual((second["service_hits"], second["service_checks"]), (0, 1))
        columns = ["Web responses", "Service checks", "Service responses", "Ping replies"]
        report = self.post("export", report="runs", columns=columns)
        results = list(csv.reader(io.StringIO(report.data.decode("utf-8-sig"))))
        self.assertEqual(results, [columns, ["0", "1", "0", "0"], ["2", "3", "2", "0"]])


class PingTests(unittest.IsolatedAsyncioTestCase):
    async def test_permission_denied_is_not_silence(self):
        with (
            patch.object(reachability.sys, "platform", "linux"),
            patch.object(reachability.socket, "socket", side_effect=PermissionError),
        ):
            self.assertEqual(await reachability.ping("127.0.0.1", 1), ("unavailable", None))

    async def test_echo_reply_requires_matching_token(self):
        token = b"0123456789"
        loop = AsyncMock()
        loop.time = lambda: 1.0
        loop.sock_recv.side_effect = [b"\0" * 16, b"\x08" + b"\0" * 5 + token, b"\0" * 6 + token]
        with (
            patch.object(reachability.sys, "platform", "linux"),
            patch.object(reachability.socket, "socket"),
            patch.object(reachability.secrets, "token_bytes", return_value=token),
            patch.object(reachability.asyncio, "get_running_loop", return_value=loop),
        ):
            result = await reachability.ping("127.0.0.1", 1)
        self.assertEqual(result[0], "reply")
        self.assertEqual(loop.sock_recv.await_count, 3)
