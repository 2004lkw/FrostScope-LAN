import asyncio
import csv
import io
import tempfile
import unittest
from unittest.mock import patch

from frostscope import probe, scope, services, store
from frostscope.app import create

IP = "192.168.50.20"
FINAL = f"https://{IP}/portal/index.html"


class Redirects(unittest.IsolatedAsyncioTestCase):
    async def test_https_and_relative_chain(self):
        async def request(ip, port, scheme, path, cfg):
            code, location, title = {
                (80, "http", "/"): (301, f"https://{IP}/portal/", "Moved Permanently"),
                (443, "https", "/portal/"): (302, "index.html", "Found"),
                (443, "https", "/portal/index.html"): (200, "", "Management"),
            }[port, scheme, path]
            return dict(
                url=probe.origin(ip, port, scheme) + path,
                code=code,
                mime="text/html",
                title=title,
                preview=title,
            ), location

        with patch.object(probe, "request", request):
            result = await probe.check(IP, 80, scope.DEFAULTS)
        self.assertEqual(result["landing"], FINAL)
        self.assertEqual(result["landing_code"], 200)
        self.assertEqual(result["code"], 301)
        self.assertEqual(result["title"], "Management")
        self.assertEqual(result["preview"], "Management")

    async def test_redirect_limits(self):
        start = f"http://{IP}/"
        for location in [
            "//other.test/",
            "//192.168.50.21/",
            "https://user@" + IP + "/",
            "http://" + IP + ":9100/",
            "http://" + IP + ":55555/",
            "/reset",
            "/logout",
            "/login?token=x",
            r"/\host",
            "javascript:void(0)",
            "/%72eset",
        ]:
            self.assertIsNone(probe.destination(start, location, IP, 80, scope.DEFAULTS))
        self.assertIsNone(
            probe.destination(start, FINAL, IP, 80, dict(scope.DEFAULTS, exclude=IP + ":443"))
        )
        with patch.object(probe, "request", return_value=({"code": 302, "url": start}, "/")) as mock:
            self.assertNotIn("landing", await probe.check(IP, 80, scope.DEFAULTS))
            self.assertEqual(mock.await_count, 1)

    async def test_snmp_fixture_and_tcp(self):
        ident = 0x12345678
        packet = services.discovery(ident)
        self.assertFalse(services.report(packet, ident))
        frame = bytes.fromhex(
            "020103 3010 020412345678 02021000 040100 020103 0415 3013 04050102030405 020100 020100 0400 0400 0400 3009 0400 0400 a803020100"
        )
        frame = bytes([48, len(frame)]) + frame
        self.assertTrue(services.report(frame, ident))
        self.assertFalse(services.report(frame, ident + 1))
        for n in range(len(frame)):
            self.assertFalse(services.report(frame[:n], ident))

        def close(reader, writer):
            writer.close()

        server = await asyncio.start_server(close, "127.0.0.1", 0)
        async with server:
            result = await services.check("127.0.0.1", "ssh", server.sockets[0].getsockname()[1], 1)
            self.assertEqual(result, "open")
        with patch.object(asyncio.get_running_loop(), "sock_connect", side_effect=TimeoutError):
            self.assertEqual(await services.check("127.0.0.1", "snmp", 161, 1), "unknown")


class Directory(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("frostscope.names.lookup", return_value=""))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = create(tmp.name, "local-test-password")
        self.client = self.app.test_client()
        self.client.environ_base["HTTP_X_FROSTSCOPE"] = "1"
        self.client.post("/api/login", json={"password": "local-test-password"})
        self.store = self.app.extensions["store"]
        with self.store.open(True) as db:
            store.record(
                db,
                IP,
                80,
                dict(
                    url=f"http://{IP}/",
                    code=301,
                    title="Console",
                    landing=FINAL,
                    landing_code=200,
                    landing_mime="text/html",
                ),
                None,
                2,
            )
        self.client.post("/api/sites/1", json={"label": "Lab router"})

    def test_landing_and_custom_name(self):
        site = self.client.get("/api/state").json["sites"][0]
        self.assertEqual((site["title"], site["label"]), ("Console", "Lab router"))
        response = self.client.post("/api/export", json={"ids": [1], "format": "csv"})
        row = next(csv.DictReader(io.StringIO(response.data.decode("utf-8-sig"))))
        self.assertEqual((row["Website"], row["Endpoint"]), (FINAL, site["url"]))
        self.assertEqual((row["HTTP status of website"], row["HTTP status at /"]), ("200", "301"))
        self.assertEqual((row["Page title or device"], row["Label"]), ("Console", "Lab router"))

    def mixed_services(self):
        peers = [f"192.168.50.{n}" for n in range(21, 25)]
        cfg = dict(
            services=True,
            scheduled=False,
            service_devices=",".join(peers),
            exclude=peers[2] + ":3389",
        )
        self.assertEqual(self.client.post("/api/settings", json=cfg).status_code, 200)
        with self.store.open(True) as db:
            for kind, port, state in (
                ("ssh", 22, "open"),
                ("snmp", 161, "responded"),
                ("telnet", 23, "closed"),
            ):
                services.save(db, 1, (peers[3], kind, port), state)
            # A retired port, an excluded port and a previous reply are history only.
            services.save(db, 1, (IP, "rdp", 3390), "open")
            services.save(db, 1, (IP, "rdp", 3389), "open")
            services.save(db, 1, (peers[0], "rdp", 3389), "open")
            services.save(db, 2, (peers[0], "rdp", 3389), "unknown")
            services.save(db, 1, (peers[1], "rdp", 3389), "closed")
            services.save(db, 1, (peers[2], "rdp", 3389), "open")

    def test_protocol_totals_and_available_rows(self):
        self.mixed_services()
        overall = self.client.get("/api/services?availability=reachable").json
        self.assertEqual(overall["counts"]["reachable"], 3)
        self.assertEqual({s["kind"] for s in overall["items"]}, {"rdp", "ssh", "snmp"})
        expected = dict(all=5, reachable=1, unknown=1, closed=1, seen=4, never=1)
        for availability, count in expected.items():
            with self.subTest(availability=availability):
                data = self.client.get(f"/api/services?kind=rdp&availability={availability}").json
                self.assertEqual(data["counts"], expected)
                self.assertEqual(data["checkedDevices"], 4)
                self.assertEqual(len(data["items"]), count)
                self.assertTrue(all(s["kind"] == "rdp" for s in data["items"]))
                if availability == "reachable":
                    item = data["items"][0]
                    self.assertEqual((item["ip"], item["port"]), (IP, 3389))
                    self.assertTrue(item["responding"])
                elif availability == "unknown":
                    self.assertIsNotNone(data["items"][0]["last"])
                    self.assertFalse(data["items"][0]["responding"])
        self.assertEqual(
            self.client.get("/api/services?kind=telnet&availability=reachable").json["items"], []
        )

    def test_service_export_and_invalid_filters(self):
        self.mixed_services()
        query = "?kind=rdp&availability=reachable"
        response = self.client.get("/api/services/export.csv" + query)
        records = list(csv.DictReader(io.StringIO(response.data.decode("utf-8-sig"))))
        self.assertEqual(
            [(r["Device"], r["Port"], r["Service"]) for r in records], [(IP, "3389", "RDP")]
        )
        html = self.client.get("/api/services/export.html" + query).data
        self.assertIn(b"RDP", html)
        self.assertNotIn(b"SSH", html)
        self.assertNotIn(b"3390", html)
        self.assertIn(b"SSH", self.client.get("/api/services/export.csv").data)
        for path in ("/api/services", "/api/services/export.csv"):
            for invalid in ("?kind=bogus", "?availability=bogus"):
                self.assertEqual(self.client.get(path + invalid).status_code, 400)

    def test_service_scope_and_history(self):
        self.assertEqual(self.client.get("/api/services").status_code, 404)
        for wrong in ["192.168.50.1-192.168.50.7", "10.0.0.1", "example.org"]:
            self.assertEqual(
                self.client.post(
                    "/api/settings", json=dict(services=True, service_devices=wrong)
                ).status_code,
                400,
            )
        cfg = dict(
            services=True,
            service_devices="192.168.50.21",
            telnet=0,
            exclude=IP + ":3389",
            scheduled=False,
        )
        self.assertEqual(self.client.post("/api/settings", json=cfg).status_code, 200)
        for state in ("open", "unknown"):

            async def fake(ip, kind, port, timeout):
                return "unknown" if kind == "snmp" else state

            with (
                patch.object(services, "check", fake),
                patch.object(probe, "check") as web,
                patch("frostscope.reachability.ping", return_value=("silent", None)),
            ):
                run = self.client.post("/api/scan", json=dict(mode="services")).json["id"]
                self.app.extensions["jobs"].worker.join(4)
                web.assert_not_called()
                summary = self.client.get("/api/state").json["runs"][0]
                self.assertEqual(summary["service_checks"], 5)
                self.assertEqual(summary["service_hits"], 3 if state == "open" else 0)
                self.assertEqual((summary["hits"], summary["replies"]), (0, 0))
                self.assertEqual((summary["done"], summary["total"]), (7, 7))
        data = self.client.get("/api/services").json
        self.assertEqual((data["devices"], len(data["items"])), (2, 5))
        self.assertEqual(len(self.client.get(f"/api/runs/{run}/services").json), 5)
        for item in data["items"]:
            self.assertEqual(item["state"], "unknown")
            self.assertEqual(bool(item["last"]), item["kind"] != "snmp")
            self.assertNotEqual((item["ip"], item["port"]), (IP, 3389))
        for ext in ("csv", "html"):
            self.assertIn(b"SNMPv3", self.client.get("/api/services/export." + ext).data)
        self.assertIsNone(self.client.get("/api/state").json["next"])
