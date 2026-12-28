"""Synthetic positive cases for every published detection. No live devices or credentials."""

import json
import tempfile
import unittest
from collections import Counter
from unittest.mock import patch

from frostscope import detection_health as health
from frostscope import detection_inventory as inventory
from frostscope import probe, screenshots, store, tri_action, web_facts
from frostscope.app import create
from frostscope.detection_catalog import GROUPS, RULES
from frostscope.detection_health import DAY

NOW = 1800000000
IP = "192.168.50.10"
URL = f"http://{IP}/"
SITE = dict(
    ip=IP,
    port=80,
    id=1,
    title="Library",
    url=URL,
    landing="",
    code=200,
    landing_code=None,
    checked=NOW,
    state="online",
    mime="text/html",
    label="",
    favorite=False,
    misses=0,
    successes=1,
    last=NOW,
)
PING = dict(state="reply", latency=300, checked=NOW, last=NOW)
SERVICE = dict(
    ip=IP,
    kind="ssh",
    port=22,
    transport="TCP",
    state="open",
    checked=NOW,
    last=NOW,
    monitored=True,
    responding=True,
)


class Signals(unittest.TestCase):
    def setUp(self):
        self.seen = set()

    def add(self, family, values):
        positives = web_facts.positive(values) if isinstance(values, dict) else values
        self.seen.update(family + "." + k for k in positives)

    def groups(self, groups):
        for family, values in groups.items():
            self.add(family, values)

    def covered(self, *families):
        self.assertEqual(self.seen, {r["id"] for f in families for r in GROUPS[f]})

    def test_catalog_contract(self):
        self.assertGreaterEqual(len(RULES), 300)
        self.assertEqual(len(RULES), len({r["steps"] for r in RULES.values()}))
        self.assertEqual(len(RULES), len({r["condition"] for r in RULES.values()}))
        for k, r in RULES.items():
            with self.subTest(identity=k):
                self.assertEqual(r["id"], k)
                self.assertRegex(k, r"^[a-z]+\.[a-z0-9-]+$")
                self.assertIn(r["category"], tri_action.CATEGORIES)
                self.assertIn(r["priority"], tri_action.PRIORITIES)
                self.assertIs(type(r["default"]), bool)
                self.assertTrue(r["needs"] and r["title"] and len(r["steps"]) > 35)
                self.assertTrue(not r["link"] or r["link"].startswith("https://"))

    def test_http_and_redirects(self):
        def response(code, **facts):
            self.groups(health.response(dict(SITE, code=code), facts, NOW, False))

        self.assertFalse(any(health.response(SITE, {}, NOW, False)["http"].values()))
        for code in range(100, 600):
            response(code)
        for location in (
            "",
            "https://example.org",
            "?page=42",
            "http://example.org",
            "mailto:help@example.org",
            "/",
        ):
            response(302, stop=web_facts.redirect_reason("https://example.org/", location))
        response(302, stop=web_facts.redirect_reason(URL, "https://example.org/"))
        response(307, temporary=6)
        for reason in ("cycle", "limit", "timeout", "error", "landing-error"):
            response(301, stop=reason, status=404)
        self.groups(
            health.response(
                dict(SITE, code=301, landing=URL + "sign-in", landing_code=200), {"hops": 3}, NOW, True
            )
        )
        self.covered("http", "redirect")

    def test_delivery_and_cache(self):
        def observe(code, *headers, body=b"", version="1.1"):
            data = web_facts.delivery(
                [f"HTTP/{version} {code}", *headers],
                code,
                body,
                True,
                NOW,
                {"scheduled": True, "schedule_days": 1},
            )
            self.groups(data)
            return data

        self.assertEqual(
            observe(200, "Content-Type: text/html", "Content-Length: 2", body=b"OK"),
            {"wire": [], "cache": []},
        )
        observe(200, body=b"Hello")
        observe(
            400,
            "Content-Type: text/plain",
            "Content-Type: wrong; charset=bad-charset; charset=utf-8",
            body=b"<!doctype html>",
        )
        for value in ("0", "32768", "3000000", "-1"):
            observe(200, "Content-Type: text/html", "Content-Length: " + value)
        observe(204, "Content-Length: 1")
        observe(
            200,
            "Content-Length: 7",
            "Content-Length: 10",
            "Transfer-Encoding: chunked, gzip, chunked",
            "Connection: keep-alive, close",
            version="1.0",
        )
        observe(200, "Transfer-Encoding: chunked, gzip")
        observe(206)
        observe(200, "Content-Range: bytes 30-1/50")
        observe(206, "Content-Range: bytes 4-9/8", "Content-Length: 10")
        observe(405, "Retry-After: someday")
        observe(401, "Date: unknown", "Last-Modified: never")
        observe(503, "Retry-After: 90000")
        observe(
            429,
            "Date: Sat, 01 Jan 2000 00:00:00 GMT",
            "Date: Sat, 01 Jan 2000 01:00:00 GMT",
            "Retry-After: Sat, 01 Jan 2000 00:10:00 GMT",
            "Last-Modified: Sat, 01 Jan 2000 02:00:00 GMT",
            "Warning: 110 proxy stale",
        )
        observe(
            200,
            "Age: 2",
            "Age: bad",
            "Cache-Control: max-age=12, max-age=abc, s-maxage=abc, public, private",
            "Expires: never",
            "ETag: one",
            "ETag: two",
            "Vary: Accept, Accept, *",
        )
        observe(200, "Age: 120", "Cache-Control: no-store, max-age=60")
        observe(
            200,
            "Cache-Control: immutable, max-age=0, must-revalidate, stale-while-revalidate=x, stale-if-error=x",
        )
        observe(
            200,
            "Cache-Control: public, max-age=604801",
            "Content-Type: text/html",
            "Content-Encoding: gzip",
            "Content-Language: en",
            "Alternates: example",
        )
        observe(200, "Cache-Control: no-cache")
        self.covered("wire", "cache")

    def test_html_is_opt_in_and_complete(self):
        def collect(text):
            facts = {}
            probe.read_page(text.encode(), "text/html", False, facts)
            self.add("page", facts.get("page", []))
            return facts

        self.assertEqual(collect("<html><body>unfinished"), {})
        self.assertEqual(
            collect(
                '<html lang="en"><title>Page</title><meta name="viewport" content="width=device-width"><h1>Hello</h1></html>'
            ),
            {"page": []},
        )
        collect("<html></html>")
        collect("""<html><title></title><title>A</title><meta name="viewport" content="user-scalable=no">
        <meta name="viewport"><meta http-equiv="refresh" content="5"><meta http-equiv="refresh" content="5;url=/new">
        <meta charset="utf-8"><meta charset="latin1"><base href="/a"><base href="/b">
        <link rel="canonical" href="/a"><link rel="canonical" href="/b">
        <body><label for="no">Name</label><input type="password"><input type="image"><img src=""><iframe></iframe>
        <a href="#missing"><button></button></a><main id="x"></main><main id="x"></main>
        <h1>Example</h1><h3></h3><dialog tabindex="3" aria-describedby="missing" aria-controls="gone"></dialog>
        <span aria-labelledby="absent"></span><table><tr><td>x</td></tr><tr></tr><tr></tr></table>
        <video controls autoplay></video><script src="a"></script><script src="a"></script></body></html>""")
        self.covered("page")
        self.assertFalse(any(r["default"] for r in GROUPS["page"]))

    def test_certificates_and_screenshots(self):
        for start, end in ((-100, -5), (2, 30), (-60, 30), (-10, 12)):
            data = dict(
                cert=[NOW + start * DAY, NOW + end * DAY],
                since=NOW - 3 * DAY,
                observed=NOW,
                prior=[NOW - 40 * DAY, NOW + 4 * DAY],
            )
            self.add("cert", health.certificates(data, NOW))
        self.assertFalse(health.certificates({"cert": [NOW - DAY, NOW + 7 * DAY]}, NOW)["soon"])
        for error in (
            screenshots.BLOCKED,
            screenshots.LOOP,
            screenshots.API_BLOCKED,
            "Chromium returned a blank page.",
            "Certificate verification failed.",
            "The site requires browser authentication.",
            "Update the screenshot service to follow this redirect.",
            "The destination did not return the expected HTML page.",
            "Chromium could not finish loading the page.",
            "other URL",
        ):
            shot = dict(
                url=URL if error != "other URL" else URL + "old",
                captured=NOW - 4 * DAY,
                attempt=NOW,
                error=error,
            )
            self.add("capture", health.capture(SITE, shot, {"screenshot_hours": 24}, NOW))
        self.covered("cert", "capture")

    def test_availability(self):
        events = Counter(
            {"Title changed": 1, "URL changed": 1, "Status changed": 1, "Destination changed": 3}
        )
        for r in (
            dict(SITE, title="It works!", favorite=True),
            dict(SITE, label="Shared", title="bad\ufffd"),
            dict(SITE, title=""),
            dict(SITE, state="missing"),
            dict(SITE, state="offline", misses=4, checked=NOW - 1),
            dict(SITE, checked=NOW - 3 * DAY),
        ):
            self.add("site", health.site(r, NOW, 3600, events, True, True, [SITE], [SERVICE], PING))
        self.covered("site")

    def test_history(self):
        def sample(codes, times=()):
            rows = [
                dict(
                    state="online" if x else "offline",
                    mode="scheduled",
                    latency=times[i] if times else None,
                    code=x,
                    started=NOW - i * DAY,
                )
                for i, x in enumerate(codes)
            ]
            data = health.history(rows, 3600, True)
            self.add("history", data)
            return data

        self.assertNotIn("regression", sample([200] * 9, [1] * 9))
        sample([200, None] * 5)
        sample([200, 500, 501, 502, 429, 429, 200, 302])
        sample([401, 200] * 3)
        sample([200, 401, 403, 401])
        for code in (301, 404, 403):
            sample([code, 200, 200, 200])
        sample([200] * 10, [17000, 3100, 2500, 1000, 500, 10, 12, 20, 12, 11])
        self.covered("history")

    def test_services(self):
        other = dict(SERVICE, kind="rdp", port=3389)
        down = dict(SERVICE, state="closed", responding=False, last=NOW - 35 * DAY)
        old = [
            dict(SERVICE, monitored=False, port=2222),
            dict(SERVICE, monitored=False, kind="tcp:Custom"),
        ]

        def sample(r, states, web=SITE):
            self.add(
                "service",
                health.service(
                    r, states, [other, *old, dict(down, kind="ldap")], [web], PING, True, NOW
                ),
            )

        sample(down, ["closed", "open"] * 4)
        sample(dict(down, last=None), ["closed"] * 10)
        sample(dict(down, state="unknown"), ["unknown"] * 5)
        sample(dict(down, state="unknown", kind="snmp", transport="UDP"), ["unknown"] * 3)
        sample(SERVICE, ["open"] + ["closed"] * 9, dict(SITE, port=22))
        sample(dict(SERVICE, kind="iis", port=80), ["open"] * 5, dict(SITE, state="offline"))
        sample(down, ["closed"] * 5 + ["open"] * 5)
        self.covered("service")

    def test_dns(self):
        def record(name, value, slots=(1,), kind="CNAME", **changes):
            return dict(
                dict(
                    name=name,
                    value=value,
                    slots=slots,
                    kind=kind,
                    held=False,
                    tracked=False,
                    clashes=[],
                    status="Missing",
                ),
                **changes,
            )

        def addr(name, value, **kw):
            return record(name, value, kind="A" if ":" not in value else "AAAA", **kw)

        nodes = [dict(node="Example " + str(i), slot=i, online=True) for i in (1, 2)]
        records = [
            record("alias.example", "target,0", (1, 2)),
            record("alias.example", "target,900000", (2,)),
            record("alias.example", "second", (2,)),
            record("alias.example", "third", (2,)),
            addr("target", "192.0.2.7"),
            addr("target", "192.0.2.8", slots=(2,)),
            addr("alias.example", "192.0.2.4"),
            record("self", "self"),
            record("a", "b"),
            record("b", "a"),
            record("literal", "192.0.2.2"),
            addr("192.0.2.22", "0.0.0.0"),
            addr("-old_name.local", "127.0.0.1"),
            addr("local", "ff02::1"),
            addr("link", "fe80::1"),
            addr("all", "255.255.255.255"),
            addr("mapped", "::ffff:192.0.2.5"),
            addr("lab", "198.18.0.1"),
            addr("localhost", IP, tracked=True, last_seen=NOW - 31 * DAY),
            addr("unseen.test", "192.168.50.55", tracked=True),
            addr("multiple", "192.0.2.17", clashes=[dict(kind="A", value="192.0.2.18", slots=[2])]),
            *[addr(f"pool{i}", "192.0.2.123") for i in range(8)],
            *[record(f"hop{i}", f"hop{i + 1}") for i in range(66)],
        ]
        index = inventory.DnsIndex(dict(nodes=nodes, records=records))
        for r in records:
            self.groups(
                index.signals(r, {IP}, {IP: dict(state="resolved", hostname="current.example")}, NOW)
            )
        self.covered("dns", "address")
        # An unreachable server must never be used to complete an alias chain.
        nodes[1]["online"] = False
        chain = [record("x", "y"), record("y", "x", (2,))]
        index = inventory.DnsIndex(dict(nodes=nodes, records=chain))
        self.assertFalse(index.signals(chain[0], set(), {}, NOW)["dns"]["loop"])
        self.assertEqual(index.signals(chain[1], set(), {}, NOW), {})

    def test_device_and_radio(self):
        station = dict(
            id="one",
            name="Tablet",
            mac="02:00:00:00:00:01",
            kind="Wireless",
            live=True,
            last=NOW,
            wifi=dict(dbm=-89, band="5 GHz"),
        )
        wired = dict(station, kind="Wired", wifi={})
        infra = dict(
            station,
            kind="Infrastructure",
            mac="02:00:00:00:00:02",
            model="Example",
            firmware="1",
            wifi={},
        )
        h = dict(
            ip=IP,
            first=NOW,
            last=NOW,
            checked=NOW,
            label="Shared",
            favorite=True,
            imported=False,
            hostname="test",
            renamed=True,
            changes=4,
            unifi=dict(
                devices=[
                    station,
                    dict(station, name="Renamed", id="two", wifi=dict(band="6 GHz")),
                    wired,
                    infra,
                ],
                dns=[dict(name="old", fresh=True)],
            ),
        )
        other = dict(h, ip="192.168.50.9", unifi=dict(devices=[dict(infra, firmware="2"), station]))
        idx = inventory.IdentityIndex([h, other])
        for dbm in (-100, -72, -55):
            for host in (h, dict(h, unifi=dict(devices=[dict(station, wifi=dict(dbm=dbm))]))):
                self.add("wifi", idx.radio(host, PING))
        self.assertFalse(idx.radio(dict(h, unifi=dict(devices=[dict(station, live=False)])), PING))
        web = [SITE] + [dict(SITE, state="offline")] * 2
        silent = dict(PING, state="silent", last=NOW - 33 * DAY)
        for host, ping, state in (
            (h, PING, "resolved"),
            (h, silent, "timeout"),
            (dict(h, last=NOW - 33 * DAY), silent, "unknown"),
            (
                dict(h, label="", hostname="", imported=True, last=None),
                dict(silent, last=None),
                "unknown",
            ),
        ):
            self.add(
                "device",
                idx.signals(
                    host,
                    ping,
                    dict(resolved=1, state=state),
                    web if host == h else [],
                    [SERVICE] if host == h else [],
                    NOW,
                ),
            )
        self.covered("device", "wifi")

    def test_workspace_health(self):
        full = dict(
            mode="scheduled",
            started=NOW - DAY - 200,
            ended=NOW - DAY + 20,
            state="completed",
            id=9,
            total=100,
            done=100,
            ranges="sample",
            ports="80",
            hits=12,
            added=0,
            service_checks=10,
            service_hits=8,
            pings=25,
            replies=15,
            ping_errors=0,
        )
        cfg = dict(services=True, ping=True)
        servers = [dict(address="east", last=dict(ts=NOW - 40 * DAY))]
        dns = dict(
            nodes=servers,
            results={"east": dict(error="refresh")},
            pending=[dict(address="east", ts=NOW - DAY)],
        )
        for changes in (
            dict(state="failed"),
            dict(state="interrupted"),
            dict(state="cancelled"),
            dict(hits=1, done=30, ping_errors=1),
            dict(hits=0, replies=0, service_hits=0),
            dict(added=10, ping_errors=25),
        ):
            current = dict(full, started=NOW - DAY - 800, **changes)
            runs = [current] * 10 if changes.get("state") else [current] + [full] * 9
            updates = dict(
                checked=NOW, message="Failed", latest="999.0.0", compatible=bool(current["hits"])
            )
            controllers = [dict(error="error", success=1, checked=NOW - DAY)]
            self.add("ops", inventory.operations(runs, 120, set(), cfg, updates, controllers, dns, NOW))
        self.covered("ops")


class ExistingResponses(unittest.IsolatedAsyncioTestCase):
    async def test_only_save_diagnostics_from_the_existing_connection(self):
        from datetime import datetime, timezone
        from unittest.mock import AsyncMock, MagicMock

        # A short, complete page. The simulated server closes as soon as it replies.
        body = b"<html><body><button></button>Example content</body></html>"
        head = (
            f"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: {len(body)}\r\n"
            'Set-Cookie: session=private-value\r\nETag: "internal-tag"\r\n\r\n'
        )
        reader = AsyncMock()
        reader.at_eof = MagicMock(return_value=True)
        reader.readuntil.return_value = head.encode()
        reader.read.return_value = body
        writer = MagicMock()
        writer.start_tls = AsyncMock()
        writer.drain = AsyncMock()
        writer.get_extra_info.return_value.getpeercert.return_value = b"example"
        with (
            patch("asyncio.open_connection", new=AsyncMock(return_value=(reader, writer))) as connect,
            patch("frostscope.web_facts.x509.load_der_x509_certificate") as cert,
        ):
            cert.return_value.not_valid_before_utc = datetime.fromtimestamp(NOW - DAY, timezone.utc)
            cert.return_value.not_valid_after_utc = datetime.fromtimestamp(NOW + DAY, timezone.utc)
            response = await probe.check(IP, 443, dict(timeout=1000, previews=False))
        connect.assert_awaited_once()
        writer.write.assert_called_once()
        facts = response["facts"]
        self.assertEqual(facts["cert"], [NOW - DAY, NOW + DAY])
        self.assertIn("button", facts["page"])
        self.assertEqual(set(facts), {"page", "wire", "cache", "cert"})
        for secret in ("session", "private-value", "internal-tag", "Example content", IP):
            self.assertNotIn(secret, json.dumps(facts))

    async def test_final_response_only_and_stopped_redirects(self):
        from unittest.mock import AsyncMock

        from frostscope.scope import DEFAULTS

        initial = dict(SITE, code=302, facts={"wire": ["bad-date"]}, preview="")
        final = dict(SITE, code=200, facts={"cache": ["stored"]}, preview="", url=URL + "home")
        with patch.object(
            probe, "request", new=AsyncMock(side_effect=[(initial, "home"), (final, "")])
        ) as request:
            hit = await probe.check(IP, 80, DEFAULTS)
            self.assertEqual(hit["facts"], {"cache": ["stored"], "hops": 1})
            self.assertEqual(request.await_count, 2)
        for location, reason in (
            ("", "empty"),
            ("/", "cycle"),
            ("/path?value=private", "parameters"),
            ("https://example.org", "external"),
        ):
            with patch.object(
                probe, "request", new=AsyncMock(return_value=(dict(initial, facts={}), location))
            ) as request:
                result = await probe.check(IP, 80, DEFAULTS)
                self.assertEqual(result["facts"], {"stop": reason})
                request.assert_awaited_once()


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.app = create(self.tmp, "detection-test")
        self.store = self.app.extensions["store"]
        self.c = self.app.test_client()
        self.c.environ_base["HTTP_X_FROSTSCOPE"] = "1"
        self.c.post("/api/login", json={"password": "detection-test"})
        with self.store.open(True) as db:
            store.put(db, "settings", dict(scheduled=False, ports="80", ranges=IP))

    def library(self):
        response = self.c.get("/api/detections")
        self.assertEqual(response.status_code, 200)
        return {r["id"]: r for r in response.json["rules"]}

    def save(self, revision, changes, code=200):
        response = self.c.post("/api/detections", json=dict(revision=revision, changes=changes))
        self.assertEqual(response.status_code, code)
        if code == 200:
            self.assertEqual(response.json["revision"], revision + 1)

    def observe(self, code=503, **facts):
        with self.store.open(True) as db:
            store.record(db, IP, 80, dict(SITE, code=code, facts=facts), None, 2)

    def tips(self):
        return self.c.get("/api/tri-action").json

    def test_all_controls_are_authenticated_atomic_and_saved(self):
        self.assertEqual(self.app.test_client().get("/api/detections").status_code, 401)
        with patch("socket.create_connection", side_effect=AssertionError("network")):
            rules = self.library()
        self.assertEqual(set(rules), set(RULES))
        self.assertTrue(all(r["default"] == r["enabled"] and r["open"] == 0 for r in rules.values()))
        self.assertEqual(rules["cert.expired"]["checked"], 0)
        self.assertEqual(rules["dns.missing"]["checked"], 0)
        self.save(0, {"http.503": False, "unlisted": False}, 400)
        for invalid in (0, 1, "true", [], None):
            self.save(0, {"http.503": invalid}, 400)
        self.save(0, {k: True for k in RULES})
        self.save(0, {"http.503": False}, 400)
        self.assertTrue(all(r["enabled"] for r in self.library().values()))
        self.observe(wire=["clock-skew"], cert=[NOW - 3600, NOW + 3600])
        self.save(1, {k: False for k in RULES})
        self.assertEqual(self.tips(), [])
        self.assertFalse(any(r["enabled"] or r["open"] or r["checked"] for r in self.library().values()))
        with self.store.open(True) as db:
            store.clear_inventory(db)
            self.assertEqual(db.execute("SELECT count(*) FROM web_facts").fetchone()[0], 0)
        self.assertFalse(any(r["enabled"] for r in self.library().values()))

    def test_multiple_findings_independent_reviews_and_private_notes(self):
        self.observe(wire=["clock-skew"], page=["no-title"])
        row = self.tips()[0]
        tip = {t["id"]: t for t in row["tips"]}
        self.assertEqual(set(tip), {"http.503", "wire.clock-skew"})
        url = "/api/tri-action/" + row["key"]
        decision = dict(action="review", reviewed=True, token=tip["wire.clock-skew"]["token"])
        self.assertEqual(self.c.post(url, json=decision).status_code, 200)
        note = dict(action="save", content="Private note", revision="", category="Info", priority="Low")
        self.assertEqual(self.c.post(url, json=note).status_code, 200)
        rules = self.library()
        self.assertEqual(rules["http.503"]["open"], 1)
        self.assertEqual(rules["wire.clock-skew"]["reviewed"], 1)
        self.assertEqual(rules["http.502"]["checked"], 1)
        self.assertNotIn("Private note", json.dumps(rules))
        self.save(0, {"wire.clock-skew": False, "http.503": False})
        self.assertEqual(self.tips()[0]["tips"], [])
        self.assertEqual(self.tips()[0]["note"]["content"], "Private note")
        self.assertEqual(self.c.post(url, json=decision).status_code, 400)
        self.save(1, {"wire.clock-skew": True, "page.no-title": True})
        self.assertEqual(self.library()["wire.clock-skew"]["reviewed"], 1)
        self.assertEqual(self.library()["page.no-title"]["open"], 1)
        self.observe(200)
        self.assertEqual(self.library()["page.no-title"]["checked"], 0)

    def test_all_ids_reach_the_evaluator_and_have_independent_controls(self):
        online = {1: dict(address="example", node="Example")}
        records = {
            "web": dict(SITE, _facts={"cert": [NOW - 1, NOW + 1]}),
            "service": SERVICE,
            "device": dict(ip=IP, unifi={"devices": []}),
            "dns": dict(name="lab.example", kind="A", value=IP, _online=online, slots=[1], clashes=[]),
            "system": dict(_version="1.0.0", _run=1),
        }
        with self.store.open() as db:
            evaluation = tri_action.Evaluation(db)
            for key, rule in RULES.items():
                family, slug = key.split(".")
                source = rule["source"]
                args = source, records[source], {family: {slug: True}}
                with self.subTest(rule=key):
                    evaluation.enabled[key] = True
                    matches = evaluation.evaluate(*args)
                    self.assertEqual([x["id"] for x in matches], [key])
                    evaluation.enabled[key] = False
                    self.assertEqual(evaluation.evaluate(*args), [])
                    self.assertEqual(evaluation.counts[key], dict(checked=1, open=1, reviewed=0))

    def test_trend_recency_and_integration_gates(self):
        now = store.now()
        with self.store.open(True) as db:
            store.put(
                db, "settings", dict(scheduled=False, ports="80", ranges=IP, services=True, unifi=False)
            )
            for i in range(1, 11):
                db.execute(
                    "INSERT INTO runs(id,mode,state,started,ended) VALUES(?,'full','completed',?,?)",
                    (i, now + i, now + i),
                )
                store.record(db, IP, 80, dict(SITE, latency=800 if i > 7 else 100), i, 2, now + i)
            db.execute("INSERT INTO unifi_clients VALUES('demo','lab',?,'test','{}',1,?)", (IP, now))
            db.execute("INSERT INTO host_seen VALUES(?,?,?)", (IP, now - 30, now))
        self.assertEqual(self.library()["history.regression"]["open"], 1)
        self.assertEqual(self.library()["wifi.weak"]["checked"], 0)
        with self.store.open(True) as db:
            db.execute("UPDATE runs SET state='interrupted' WHERE id=10")
            db.execute("UPDATE runs SET state='cancelled' WHERE id=9")
        self.assertEqual(self.library()["history.regression"]["checked"], 0)
        with self.store.open(True) as db:
            store.put(db, "settings", dict(scheduled=False, ports="80", ranges=IP, exclude=IP))
        self.assertEqual(self.library()["http.503"]["checked"], 0)
        self.assertEqual(self.library()["history.regression"]["checked"], 0)

    def test_legacy_review_and_certificate_observations(self):
        now = store.now()
        self.observe(cert=[now - 100 * DAY, now + DAY])
        with self.store.open(True) as db:
            site = store.directory(db)[0]
            db.execute(
                "INSERT INTO tri_reviews VALUES(?,?,?)",
                (tri_action.key("web", site), tri_action.website_tip(site)["token"], now),
            )
        rules = self.library()
        self.assertEqual(rules["http.503"]["reviewed"], 1)
        self.assertEqual(rules["cert.soon"]["open"], 1)
        self.observe(200, cert=[now, now + 100 * DAY])
        self.save(0, {"cert.rotation": True})
        self.assertEqual(self.library()["cert.rotation"]["open"], 1)
        self.observe()
        self.assertEqual(self.library()["http.503"]["open"], 1)
        self.assertEqual(self.library()["cert.expired"]["checked"], 0)
