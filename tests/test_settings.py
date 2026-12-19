import csv
import io
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from frostscope import catalog, scope, services, store, timing
from frostscope.app import create


def utc(value):
    return int(datetime.fromisoformat(value).replace(tzinfo=timezone.utc).timestamp())


class CalendarTests(unittest.TestCase):
    def test_wall_clock_and_anchor(self):
        cfg = dict(schedule_time="08:30", schedule_days=3, schedule_zone="America/Chicago")
        # A change to daylight time occurs between these two local mornings.
        start = utc("2026-03-06 14:30")
        self.assertEqual(timing.calendar_after(cfg, start - 1), start)
        self.assertEqual(timing.calendar_after(cfg, start), utc("2026-03-07 14:30"))
        self.assertEqual(timing.calendar_after(cfg, start, start), utc("2026-03-09 13:30"))
        # A long outage skips missed dates without resetting the original three-day cycle.
        self.assertEqual(
            timing.calendar_after(cfg, utc("2026-03-17 14:30"), start), utc("2026-03-18 13:30")
        )

    def test_gap_and_repeat(self):
        cfg = dict(schedule_time="02:30", schedule_days=1, schedule_zone="America/Chicago")
        gap = timing.calendar_after(cfg, utc("2026-03-08 06:01"))
        self.assertEqual(gap, utc("2026-03-08 08:30"))
        self.assertEqual(timing.calendar_after(cfg, gap, gap), utc("2026-03-09 07:30"))
        cfg["schedule_time"] = "01:30"
        repeat = timing.calendar_after(cfg, utc("2026-11-01 05:05"))
        self.assertEqual(repeat, utc("2026-11-01 06:30"))
        self.assertEqual(timing.calendar_after(cfg, repeat, repeat), utc("2026-11-02 07:30"))


class SettingsTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("frostscope.names.lookup", return_value=""))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.app = create(tmp.name, "demo-local-passphrase")
        self.c = self.app.test_client()
        self.c.environ_base["HTTP_X_FROSTSCOPE"] = "1"
        self.assertEqual(self.post("login", password="demo-local-passphrase").status_code, 200)
        self.store = self.app.extensions["store"]
        self.jobs = self.app.extensions["jobs"]
        with self.store.open(True) as db:
            # Persist a v0.2.1 settings document.
            store.put(
                db,
                "settings",
                dict(
                    interval=90,
                    services=True,
                    telnet=0,
                    rdp=3390,
                    service_devices="192.168.50.11 192.168.50.12",
                    exclude="192.168.50.12:1389",
                ),
            )
            store.put(db, "ready", True)
            store.put(db, "last_full", 1000)

    def post(self, path, **kwargs):
        return self.c.post("/api/" + path, json=kwargs)

    def state(self):
        return self.c.get("/api/state").get_json()

    def test_legacy_and_duration(self):
        state = self.state()
        self.assertEqual(state["next"], 6400)
        checks = state["settings"]["service_checks"]
        self.assertEqual(
            {k: v["port"] for k, v in checks.items() if v["enabled"]},
            {"ssh": 22, "rdp": 3390, "snmp": 161},
        )
        self.assertEqual(checks["telnet"], dict(port=23, enabled=False))
        self.assertFalse(checks["iis"]["enabled"])
        self.assertEqual(self.post("settings", interval=0, interval_seconds=17).status_code, 200)
        self.assertEqual(self.state()["next"], 1017)
        self.assertEqual(self.post("settings", interval=62, interval_seconds=3).status_code, 200)
        self.assertEqual(self.state()["next"], 4723)
        self.post("settings", scheduled=False)
        self.assertIsNone(self.state()["next"])
        for change in [
            dict(interval=0, interval_seconds=0),
            dict(interval=43200, interval_seconds=1),
            dict(interval_seconds=60),
            dict(interval_seconds=True),
            dict(schedule_mode="bad"),
            dict(schedule_days=0),
            dict(schedule_days=366),
            dict(schedule_time="24:01"),
            dict(schedule_zone="../invalid"),
            dict(schedule_mode="calendar"),
        ]:
            with self.subTest(change=change):
                self.assertEqual(self.post("settings", **change).status_code, 400)

    def test_calendar_save_restart_and_manual_runs(self):
        stamp = utc("2026-06-03 12:00")
        first = utc("2026-06-03 15:00")
        with patch("frostscope.app.now", return_value=stamp):
            result = self.post(
                "settings",
                schedule_mode="calendar",
                schedule_zone="UTC",
                schedule_days=4,
                schedule_time="15:00",
                ranges="192.168.50.11-192.168.50.12",
                ports="80",
            )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.state()["next"], first)
        with patch("frostscope.app.now", return_value=first + 1):
            self.assertEqual(self.post("settings", homepage=False).status_code, 200)
        self.assertEqual(self.state()["next"], first)
        with (
            patch("frostscope.jobs.threading.Thread.start"),
            patch("frostscope.jobs.now", return_value=first - 1),
        ):
            self.assertIsNone(self.jobs.start("scheduled"))
            self.jobs.start("full")
            self.assertEqual(self.state()["next"], first)
            self.jobs.active = None
        with (
            patch("frostscope.jobs.threading.Thread.start"),
            patch("frostscope.jobs.now", return_value=first + 20),
        ):
            self.jobs.start("scheduled")
            self.assertEqual(self.state()["next"], first + 4 * 86400)
            with self.assertRaises(ValueError):
                self.jobs.start("scheduled")
        restarted = create(self.store.path.parent)
        with self.store.open() as db:
            self.assertEqual(restarted.extensions["jobs"].next_run(db), first + 4 * 86400)

    def test_custom_service_and_history(self):
        with patch.object(services, "check") as check:
            self.assertEqual(self.post("services/verify", name="IIS").json["port"], 80)
            self.assertEqual(self.post("services/verify", name="LDAP").json["port"], 389)
            custom = self.post("services/verify", name="Lab server", port=8022).json
            self.assertEqual(custom["transport"], "TCP")
            check.assert_not_called()
        checks = self.state()["settings"]["service_checks"]
        checks["ldap"] = dict(port=1389, enabled=True)
        checks["ssh"] = dict(port=2222, enabled=False)
        key = custom["kind"]
        checks[key] = dict(port=8022, enabled=True)
        self.assertEqual(self.post("settings", service_checks=checks).status_code, 200)
        cfg = self.state()["settings"]
        self.assertEqual(cfg["ssh"], 0)
        self.assertEqual(cfg["service_checks"]["ssh"], checks["ssh"])
        with self.store.open(True) as db:
            plan = services.plan(db, cfg)
            self.assertIn(("192.168.50.11", "ldap", 1389), plan)
            self.assertNotIn(("192.168.50.12", "ldap", 1389), plan)
            self.assertNotIn(("192.168.50.11", "ssh", 2222), plan)
            self.assertEqual(len(plan), 7)
            services.save(db, 1, ("192.168.50.11", key, 8022), "open")
        endpoint = "/api/services?kind=tcp%3ALab%20server"
        self.assertEqual(self.c.get(endpoint).json["counts"]["reachable"], 1)
        del checks[key]
        self.assertEqual(self.post("settings", service_checks=checks).status_code, 200)
        result = self.c.get(endpoint).json
        self.assertEqual(result["counts"]["reachable"], 0)
        self.assertEqual(result["items"][0]["protocol"], "Lab server")
        self.assertTrue(any(v["kind"] == key and v["history"] for v in self.state()["serviceCatalog"]))

    def test_invalid_checks(self):
        for name, port in [
            (" ", 80),
            ("X", None),
            ("X", True),
            ("ldap", 0),
            ("A", 9101),
            ("B", 65536),
            ("<script>", 8),
            ("X", "12"),
            ("A" * 41, 4321),
        ]:
            self.assertEqual(self.post("services/verify", name=name, port=port).status_code, 400)
        checks = self.state()["settings"]["service_checks"]
        for key, row in [
            ("ldap", dict(port=22, enabled=True)),
            ("tcp:IIS", dict(port=99, enabled=False)),
            ("snmp", dict(port=161, enabled=1)),
            ("bogus", {}),
            ("iis", dict(port=0, enabled=False)),
        ]:
            self.assertEqual(self.post("settings", service_checks={**checks, key: row}).status_code, 400)
        self.assertEqual(self.state()["settings"]["service_checks"], checks)
        self.jobs.active = 1
        checks["ldaps"]["enabled"] = True
        self.assertEqual(self.post("settings", service_checks=checks).status_code, 400)
        self.assertEqual(self.post("settings", interval_seconds=11).status_code, 200)
        self.assertEqual(len(catalog.enabled(scope.DEFAULTS)), 4)

    def test_report_columns_filters_and_full_history(self):
        with self.store.open(True) as db:
            ip = "192.168.50.11"
            store.record(db, ip, 80, dict(url=f"http://{ip}/", title="Lab", code=200), None, 2)
            db.execute("UPDATE sites SET label='=Formula', notes='private notes'")
            services.save(db, 1, (ip, "ssh", 22), "open")
            services.save(db, 1, (ip, "rdp", 3390), "closed")
            db.executemany("INSERT INTO runs (mode,state) VALUES ('full',?)", [("completed",)] * 103)
            for _ in range(260):
                store.event(db, None, "Example", "=Formula")

        def report(**args):
            data = self.post("export", **args)
            self.assertEqual(data.status_code, 200)
            return list(csv.reader(io.StringIO(data.data.decode("utf-8-sig"))))

        fields = ["Label", "Website"]
        self.assertEqual(report(columns=fields), [fields, ["'=Formula", "http://192.168.50.11/"]])
        self.assertEqual(report(ids=[], columns=fields), [fields])
        self.assertEqual(
            report(report="services", columns=["Service"], availability="reachable"),
            [["Service"], ["SSH"]],
        )
        self.assertEqual(len(report(report="runs", columns=["Mode"])), 104)
        activity = report(report="activity", columns=["Message"])
        self.assertGreater(len(activity), 260)
        self.assertEqual(activity[1], ["'=Formula"])
        html = self.post("export", columns=fields, format="html").data
        self.assertIn(b'href="http://192.168.50.11/"', html)
        self.assertNotIn(b"private notes", html)
        for cols in ([], ["Notes", "Notes"], ["preview"], "all", ["Device"]):
            self.assertEqual(self.post("export", columns=cols).status_code, 400)
        self.assertEqual(self.post("export", report="unknown").status_code, 400)
