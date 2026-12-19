import csv
import io
import json
import ssl
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask

from frostscope import network_history, store, transfer, unifi
from frostscope import unifi_api as api
from frostscope import unifi_wifi as wifi

IP = "192.168.50.4"
MAC = "02:00:00:00:ab:cd"
SERVER = dict(address="https://192.168.50.1", fingerprint="", key="fixture")


def device(**fields):
    return api.device({"type": "WIRELESS", "macAddress": MAC, "ipAddress": IP, **fields}, False, {IP})


def station(**fields):
    return dict({"ip": IP, "mac": MAC, "is_wired": False, "radio": "na", "signal": -67}, **fields)


class RadioTests(unittest.TestCase):
    def test_dbm_and_band(self):
        for value, bars in [
            (-55, 5),
            (-60, 5),
            (-61, 4),
            (-70, 4),
            (-71, 3),
            (-75, 3),
            (-76, 2),
            (-80, 2),
            (-81, 1),
            (-95, 1),
        ]:
            self.assertEqual(wifi.reading(dict(signal=value)), dict(dbm=value, bars=bars))
        for invalid in [None, False, "", "bad", {}, 37, -127, 0]:
            self.assertEqual(wifi.reading(dict(signal=invalid, rssi=38)), {})
        for radio, band in [("ng", "2.4 GHz"), ("na", "5 GHz"), ("6e", "6 GHz")]:
            self.assertEqual(wifi.band(dict(radio=radio)), band)
        self.assertEqual(wifi.reading(dict(channel=5, radio_proto="ax", wifiGeneration=6)), {})
        self.assertEqual(
            wifi.reading(dict(wireless={"frequencyMHz": 5955, "signalDbm": "-53"})),
            dict(band="6 GHz", dbm=-53, bars=5),
        )
        self.assertEqual(wifi.band({"frequency": 2412}), "2.4 GHz")
        self.assertEqual(wifi.band({"radioBand": "5_GHZ"}), "5 GHz")
        self.assertNotIn("wifi", device(type="WIRED", signal=-50, radio="ng"))
        self.assertNotIn("wifi", device(type="VPN", signal=-50, radio="ng"))
        self.assertEqual(device(macAddress="02-00-00-00-AB-CD")["mac"], MAC)

    def test_conflicting_client_matches_are_ignored(self):
        for stats in [
            [station(is_wired=True)],
            [station(ip="192.168.50.8")],
            [station(mac="02:00:00:00:00:02")],
            [station(), station()],
        ]:
            d = device()
            wifi.supplement([d], stats)
            self.assertEqual(d["wifi"], {})
        d = device(macAddress="")
        wifi.supplement([d], [station(), station(mac="02:00:00:00:00:02")])
        self.assertFalse(d["mac"])
        wifi.supplement([d, device()], [station()])
        self.assertFalse(d["mac"])
        wifi.supplement([d], [station()])
        self.assertEqual(d["mac"], MAC)
        self.assertEqual(d["wifi"], dict(band="5 GHz", dbm=-67, bars=4))

    def test_supplement_missing_values_only(self):
        d = device(signalDbm=-90)
        wifi.supplement([d], [station()])
        self.assertEqual(d["wifi"], dict(band="5 GHz", dbm=-90, bars=1))
        wired = device(type="WIRED", macAddress="")
        wifi.supplement([wired], [station(is_wired=True)])
        self.assertEqual(wired["mac"], MAC)
        self.assertNotIn("wifi", wired)

    @patch("frostscope.unifi_api.http.client.HTTPSConnection")
    def test_uses_same_site_and_key_over_verified_https(self, https):
        conn = https.return_value
        conn.sock.getpeercert.return_value = b"test"
        reply = conn.getresponse.return_value
        reply.status = 200
        reply.read.return_value = json.dumps(dict(meta={"rc": "ok"}, data=[station()])).encode()
        d = device()
        api.client_stats(SERVER, "office-a", [d])
        ctx = https.call_args.kwargs["context"]
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertEqual(conn.request.call_args.args, ("GET", "/proxy/network/api/s/office-a/stat/sta"))
        self.assertEqual(conn.request.call_args.kwargs["headers"]["X-API-Key"], SERVER["key"])
        self.assertEqual(d["wifi"]["bars"], 4)
        for invalid in ("../bad", "default/test", "", None, 7):
            with self.assertRaises(api.Unavailable):
                api.client_stats(SERVER, invalid, [device()])
        with self.assertRaises(api.Unavailable):
            api.client_stats(dict(SERVER, fingerprint="ab" * 32), "office-b", [device()])
        self.assertEqual(conn.request.call_count, 1)

    def test_multi_site_optional_errors_and_scope(self):
        def pages(server, path, deadline):
            if path == "/sites":
                return [dict(id=s, internalReference="ref-" + s) for s in ("a", "b", "c", "d", "e")]
            if not path.endswith("/clients"):
                return []
            item = dict(type="WIRELESS", macAddress=MAC, ipAddress=IP)
            if path == "/sites/c/clients":
                item.update(type="WIRED")
            elif path == "/sites/d/clients":
                item.update(ipAddress="192.168.50.7")
            elif path == "/sites/e/clients":
                item.update(signal=-82, radio="6e")
            return [item]

        def read(*args, station_site, **kwargs):
            if station_site == "ref-b":
                raise api.Unavailable("Access denied.")
            return dict(data=[station(), station(ip="192.168.50.9", mac="02:00:00:00:00:02")])

        with (
            patch.object(api, "pages", side_effect=pages),
            patch.object(api, "request", side_effect=read) as req,
        ):
            sites, warn = api.fetch(SERVER, {IP})
        self.assertEqual([c.kwargs["station_site"] for c in req.call_args_list], ["ref-a", "ref-b"])
        self.assertEqual([len(s["devices"]) for s in sites], [1, 1, 1, 0, 1])
        self.assertEqual(sites[0]["devices"][0]["wifi"]["bars"], 4)
        self.assertEqual(sites[1]["devices"][0]["wifi"], {})
        self.assertEqual(sites[4]["devices"][0]["wifi"]["band"], "6 GHz")
        self.assertIn("Wi-Fi", warn)

    def test_history_and_exports_keep_actual_measurements(self):
        with (
            tempfile.TemporaryDirectory() as path,
            store.Store(path).open(True) as db,
            Flask(__name__).app_context(),
        ):
            store.put(db, "settings", dict(unifi=True, ranges=IP, scheduled=False))
            store.put(db, "unifi_names", dict(a="Lab"))
            db.execute("INSERT INTO runs(id,mode) VALUES(1,'full')")
            devices = [device(radio="na", signal=-64)]
            sites = [dict(name="Lab", id="lab", devices=devices, dns=[])]
            unifi.cache(db, "a", sites, "", store.now())
            network_history.capture(db, None, 1)
            cols = ["UniFi MAC", "UniFi Wi-Fi band", "UniFi signal (dBm)", "UniFi signal (1-5)"]

            def export(hosts):
                data = transfer.network_file(hosts, "csv", columns=cols, unifi=True)
                return list(csv.reader(io.StringIO(data.data.decode("utf-8-sig"))))[1]

            self.assertEqual(export(network_history.current(db, None)), [MAC, "5 GHz", "-64", "4"])
            db.execute("UPDATE unifi_state SET error='Offline'")
            self.assertEqual(export(network_history.current(db, None)), [MAC, "", "", ""])
            self.assertEqual(export(network_history.read(db, 1)["hosts"]), [MAC, "5 GHz", "-64", "4"])
            devices[:] = [device()]
            unifi.cache(db, "a", sites, "", store.now())
            self.assertEqual(export(network_history.current(db, None)), [MAC, "", "", ""])
            store.put(db, "settings", dict(unifi=False, ranges=IP, scheduled=False))
            self.assertNotIn("unifi", network_history.read(db, 1)["hosts"][0])
            self.assertNotIn(cols[-1], transfer.report_fields()["network"])
