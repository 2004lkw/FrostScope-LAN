"""Evaluate saved records at read time. The catalog and preferences never depend on matches."""

import json
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict, deque

from . import detection_health as health
from . import detection_inventory as inventory
from . import scope, services, store, timing, unifi
from .detection_catalog import RULES
from .detection_health import DAY

PREFS = "detection_preferences"


def preferences(db):
    prefs = store.get(db, PREFS, {})
    overrides = prefs.get("values", {})
    return prefs.get("revision", 0), {k: overrides.get(k, v["default"]) for k, v in RULES.items()}


def configure(db, data):
    revision, values = preferences(db)
    changes = data.get("changes")
    if type(data.get("revision")) is not int or revision != data["revision"]:
        raise ValueError("Detection settings changed. Refresh the library before saving.")
    if (
        not isinstance(changes, dict)
        or not changes
        or any(k not in RULES or type(v) is not bool for k, v in changes.items())
    ):
        raise ValueError("Choose a valid detection and an on or off setting.")
    values.update(changes)
    store.put(
        db,
        PREFS,
        dict(
            revision=revision + 1, values={k: v for k, v in values.items() if v != RULES[k]["default"]}
        ),
    )
    store.put(db, "tri_revision", store.get(db, "tri_revision", 0) + 1)
    return revision + 1


def by_ip(rows):
    result = defaultdict(list)
    for r in rows:
        result[r["ip"]].append(r)
    return result


def history(db, table):
    # Use the leading run key of each observation table. Retain only small per-record windows.
    web = table == "observations"
    result = defaultdict(lambda: deque(maxlen=20 if web else 10))
    for row in db.execute(f"""
        WITH recent AS (SELECT id,mode,started FROM runs WHERE state='completed' ORDER BY id DESC LIMIT 64)
        SELECT o.*,r.started,r.mode FROM recent r JOIN {table} o ON r.id=o.run ORDER BY r.id ASC"""):
        if web:
            result[row["site"]].append(row)
        else:
            result[row["ip"], row["kind"], row["port"]].append(row["state"])
    return result


def web_rows(db, sites, web, svc, pings, period, cfg, now):
    facts = dict(db.execute("SELECT site,data FROM web_facts"))
    shots = {}
    if cfg["previews"] and cfg["screenshot_mode"] != "off":
        shots = {
            r["site"]: r
            for r in db.execute(
                "SELECT site,url,captured,attempt,error FROM screenshots WHERE blocked=0 AND (attempt IS NOT NULL OR captured IS NOT NULL)"
            )
        }
    events = defaultdict(Counter)
    changed = dict(
        db.execute("""SELECT site,max(ts) FROM events WHERE kind IN ('URL changed','Destination changed')
                           AND site IS NOT NULL GROUP BY site""")
    )
    for site, kind, count in db.execute(
        """SELECT site,kind,count(*) FROM events WHERE ts>=? AND site IS NOT NULL GROUP BY site,kind""",
        (now - DAY,),
    ):
        events[site][kind] = count
    recent = history(db, "observations")
    labels, titles = defaultdict(set), defaultdict(set)
    landings = Counter()
    for group in web.values():
        for r in group:
            if r["label"]:
                labels[r["label"].strip().casefold()].add(r["landing"] or r["url"])
            if r["state"] == "online":
                if not r["label"]:
                    titles[r["title"].strip().casefold()].add(r["ip"])
                if r["landing"]:
                    landings[r["ip"], r["landing"]] += 1
    for r in sites:
        groups = {}
        if r["monitored"] and r["state"] != "historical":
            ip, sid = r["ip"], r["id"]
            groups["site"] = health.site(
                r,
                now,
                period,
                events[sid],
                len(labels[r["label"].strip().casefold()]) > 1,
                len(titles[r["title"].strip().casefold()]) >= 3,
                web[ip],
                svc.get(ip),
                pings.get(ip),
            )
            sequence = [o for o in reversed(recent.get(sid, ())) if o["started"] >= changed.get(sid, 0)]
            if (
                sequence
                and sequence[0]["state"] == r["state"]
                and sequence[0]["code"]
                == (r["landing_code"] or r["code"] if r["state"] == "online" else None)
            ):
                groups["history"] = health.history(sequence, period, bool(r["landing"]))
            if r["state"] == "online":
                data = json.loads(facts.get(sid, "{}"))
                groups.update(health.response(r, data, now, landings[ip, r["landing"]] > 1))
                if sid in shots:
                    groups["capture"] = health.capture(r, shots[sid], cfg, now)
                r["_facts"] = data
        yield "web", r, groups


def service_rows(db, checks, web, pings, now):
    peers = by_ip(r for r in checks if not r["excluded"])
    recent = history(db, "all_service_observations")
    closed = defaultdict(list)
    for r in checks:
        if r["monitored"] and r["last"] and r["state"] == "closed":
            closed[r["kind"], r["port"]].append(r["checked"])
    for times in closed.values():
        times.sort()
    for r in checks:
        groups = {}
        if r["monitored"]:
            ip, kind, port = r["ip"], r["kind"], r["port"]
            series = list(reversed(recent.get((ip, kind, port), ())))
            cluster = False
            if r["state"] == "closed" and r["last"]:
                times = closed[kind, port]
                cluster = (
                    bisect_right(times, r["checked"] + 300) - bisect_left(times, r["checked"] - 300) >= 3
                )
            groups["service"] = health.service(
                r, series, peers[ip], web.get(ip, ()), pings.get(ip), cluster, now
            )
        yield "service", r, groups


def hosts(db, cfg, allowed, pings, names, web, svc, now):
    labels = dict(db.execute("SELECT ip,label FROM host_labels"))
    imported = dict(db.execute("SELECT ip,label FROM imported_devices"))
    favorites = {r[0] for r in db.execute("SELECT ip FROM host_favorites")}
    seen = {r["ip"]: r for r in db.execute("SELECT * FROM host_seen")}
    active = set(seen) | labels.keys() | imported.keys() | favorites | web.keys() | svc.keys()
    active.update(ip for ip, p in pings.items() if p["last"])
    changes = {}
    if cfg["unifi"]:
        active.update(r[0] for r in db.execute("SELECT DISTINCT ip FROM unifi_clients WHERE present=1"))
        changes = dict(
            db.execute("SELECT ip,count(*) FROM unifi_changes WHERE ts>=? GROUP BY ip", (now - DAY,))
        )
    renamed = {
        r[0].split(" · ", 1)[0]
        for r in db.execute(
            "SELECT message FROM events WHERE kind='DNS name changed' AND ts>=?", (now - DAY,)
        )
    }
    rows = []
    for ip in sorted(ip for ip in active if ip in allowed):
        ptr = names.get(ip)
        name = ptr["hostname"] if ptr and ptr["state"] == "resolved" else ""
        rows.append(
            dict(
                ip=ip,
                excluded=False,
                label=labels.get(ip, ""),
                title=imported.get(ip, ""),
                hostname=name,
                favorite=ip in favorites,
                imported=ip in imported,
                renamed=ip in renamed,
                changes=changes.get(ip, 0),
            )
        )
    if cfg["unifi"]:
        unifi.enrich(db, rows)
    for r in rows:
        ip = r["ip"]
        observations = [*web.get(ip, ()), *svc.get(ip, ())]
        if pings.get(ip):
            observations.append(pings[ip])
        last = [o["last"] for o in observations if o["last"]]
        first = [o.get("first") for o in observations if isinstance(o, dict) and o.get("first")]
        checks = [o["checked"] for o in observations if o["checked"]]
        if ip in seen:
            first.append(seen[ip]["first"])
            last.append(seen[ip]["last"])
        last.extend(d["last"] for d in inventory.live(r) if d["last"])
        r.update(
            first=min(first, default=None),
            last=max(last, default=None),
            checked=max(checks, default=None),
        )
    return rows


def records(db, cfg, plugin, selected="", picker=False):
    now = store.now()
    period = (
        (timing.interval(cfg) if cfg["schedule_mode"] == "interval" else cfg["schedule_days"] * DAY)
        if cfg["scheduled"]
        else 0
    )
    inventory_scope = scope.Inventory(cfg)
    allowed = {ip for ip in inventory_scope.targets if ip in inventory_scope}
    sites = store.directory(db) if selected in ("", "web", "service", "device") else []
    checks = (
        services.results(db)["items"]
        if cfg["services"] and selected in ("", "service", "web", "device")
        else []
    )
    web = by_ip(r for r in sites if r["monitored"] and r["state"] != "historical")
    svc = by_ip(r for r in checks if r["monitored"])
    pings = (
        {r["ip"]: r for r in db.execute("SELECT * FROM pings") if r["ip"] in allowed}
        if cfg["ping"]
        else {}
    )
    names = (
        {r["ip"]: r for r in db.execute("SELECT * FROM host_names") if r["ip"] in allowed}
        if cfg["reverse_dns"]
        else {}
    )
    if picker:
        for r in sites:
            yield "web", r, {}
        for r in checks:
            yield "service", r, {}
    else:
        if sites and selected in ("", "web"):
            yield from web_rows(db, sites, web, svc, pings, period, cfg, now)
        if checks and selected in ("", "service"):
            yield from service_rows(db, checks, web, pings, now)
    dns = None
    if cfg["pihole"] and selected in ("", "dns", "system"):
        dns = plugin.view(db)
        if selected != "system":
            index = inventory.DnsIndex(dns)
            for r in dns["records"]:
                yield (
                    "dns",
                    dict(r, _online=index.online),
                    {} if picker else index.signals(r, allowed, names, now),
                )
    if selected in ("", "device"):
        rows = hosts(db, cfg, inventory_scope, pings, names, web, svc, now)
        index = inventory.IdentityIndex(rows)
        for r in rows:
            ip = r["ip"]
            groups = {}
            if not picker:
                groups["device"] = index.signals(
                    r, pings.get(ip), names.get(ip), web.get(ip, ()), svc.get(ip, ()), now
                )
                if cfg["unifi"]:
                    groups["wifi"] = index.radio(r, pings.get(ip))
            yield "device", r, groups
    if selected in ("", "system"):
        runs = store.rows(db, "SELECT * FROM runs ORDER BY id DESC LIMIT 64")
        snapshots = {r[0] for r in db.execute("SELECT run FROM network_history")}
        registered = store.get(db, "unifi_names", {})
        controllers = (
            [r for r in db.execute("SELECT * FROM unifi_state") if r["controller"] in registered]
            if cfg["unifi"]
            else []
        )
        updates = store.get(db, "updates", {})
        values = (
            {}
            if picker
            else inventory.operations(runs, period, snapshots, cfg, updates, controllers, dns, now)
        )
        yield (
            "system",
            dict(checked=None, _run=runs[0]["id"] if runs else None, _version=updates.get("latest")),
            {"ops": values},
        )
