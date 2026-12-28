"""Small, transactional, persistent directory. Never store raw HTTP responses."""

import json
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from . import catalog
from .scope import DEFAULTS

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS web_facts(site INTEGER PRIMARY KEY, data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sites(
 id INTEGER PRIMARY KEY, ip TEXT NOT NULL, port INTEGER NOT NULL,
 url TEXT NOT NULL, title TEXT DEFAULT '', landing TEXT DEFAULT '', code INTEGER,
 mime TEXT, preview TEXT DEFAULT '', latency INTEGER, first INTEGER, last INTEGER, checked INTEGER,
 state TEXT, misses INTEGER DEFAULT 0, successes INTEGER DEFAULT 0, checks INTEGER DEFAULT 0,
 label TEXT DEFAULT '', category TEXT DEFAULT '', notes TEXT DEFAULT '', favorite INTEGER DEFAULT 0,
 position INTEGER DEFAULT 0, UNIQUE(ip,port));
CREATE TABLE IF NOT EXISTS events(
 id INTEGER PRIMARY KEY, site INTEGER, ts INTEGER, kind TEXT, message TEXT);
CREATE INDEX IF NOT EXISTS site_events ON events(site,id);
CREATE TABLE IF NOT EXISTS log_entries(
 id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL,
 source TEXT NOT NULL, level TEXT NOT NULL, run INTEGER, message TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs(
 id INTEGER PRIMARY KEY, mode TEXT, started INTEGER, ended INTEGER, state TEXT,
 ranges TEXT, ports TEXT, total INTEGER, done INTEGER DEFAULT 0, hits INTEGER DEFAULT 0,
 added INTEGER DEFAULT 0, message TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS observations(
 run INTEGER, site INTEGER, state TEXT, code INTEGER, latency INTEGER, PRIMARY KEY(run,site));
CREATE TABLE IF NOT EXISTS services(
 ip TEXT, kind TEXT, port INTEGER, state TEXT, checked INTEGER, first INTEGER, last INTEGER,
 PRIMARY KEY(ip,kind,port));
CREATE TABLE IF NOT EXISTS service_observations(
 run INTEGER, ip TEXT, kind TEXT, port INTEGER, state TEXT, checked INTEGER, PRIMARY KEY(run,ip,kind,port));
-- v0.2.x only recognizes four service keys. Keep extended checks out of its queries on rollback.
CREATE TABLE IF NOT EXISTS extra_services(
 ip TEXT, kind TEXT, port INTEGER, state TEXT, checked INTEGER, first INTEGER, last INTEGER,
 PRIMARY KEY(ip,kind,port));
CREATE TABLE IF NOT EXISTS extra_service_observations(
 run INTEGER, ip TEXT, kind TEXT, port INTEGER, state TEXT, checked INTEGER, PRIMARY KEY(run,ip,kind,port));
CREATE VIEW IF NOT EXISTS all_services AS
 SELECT * FROM services UNION ALL SELECT * FROM extra_services;
CREATE VIEW IF NOT EXISTS all_service_observations AS
 SELECT * FROM service_observations UNION ALL SELECT * FROM extra_service_observations;
CREATE TABLE IF NOT EXISTS pings(
 ip TEXT PRIMARY KEY, state TEXT NOT NULL, latency REAL, checked INTEGER NOT NULL, last INTEGER);
CREATE TABLE IF NOT EXISTS network_history(
 run INTEGER PRIMARY KEY, ts INTEGER NOT NULL, responding INTEGER NOT NULL, data BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS network_history_time ON network_history(ts,run);
CREATE TABLE IF NOT EXISTS host_favorites(ip TEXT PRIMARY KEY, created INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS host_labels(ip TEXT PRIMARY KEY, label TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS imported_devices(ip TEXT PRIMARY KEY, label TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tri_notes(
 target TEXT PRIMARY KEY, source TEXT NOT NULL, subject TEXT NOT NULL,
 data TEXT NOT NULL, revision TEXT NOT NULL, updated INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS tri_reviews(
 target TEXT PRIMARY KEY, finding TEXT NOT NULL, reviewed INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS host_names(
 ip TEXT PRIMARY KEY, hostname TEXT NOT NULL, state TEXT NOT NULL, checked INTEGER NOT NULL,
 resolved INTEGER);
CREATE TABLE IF NOT EXISTS host_seen(
 ip TEXT PRIMARY KEY, first INTEGER NOT NULL, last INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS screenshots(
 site INTEGER PRIMARY KEY, url TEXT NOT NULL, captured INTEGER, attempt INTEGER,
 image BLOB, blocked INTEGER DEFAULT 0, error TEXT DEFAULT '', source TEXT DEFAULT 'legacy',
 renderer TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS unifi_state(
 controller TEXT PRIMARY KEY, checked INTEGER, success INTEGER, error TEXT, notice TEXT, sites INTEGER);
CREATE TABLE IF NOT EXISTS unifi_clients(
 controller TEXT, site TEXT, ip TEXT, identity TEXT, details TEXT, present INTEGER, last INTEGER,
 PRIMARY KEY(controller,site,ip,identity));
CREATE TABLE IF NOT EXISTS unifi_dns(
 controller TEXT, site TEXT, ip TEXT, name TEXT,
 PRIMARY KEY(controller,site,ip,name));
CREATE TABLE IF NOT EXISTS unifi_changes(
 id INTEGER PRIMARY KEY, controller TEXT, ts INTEGER, ip TEXT, message TEXT);
CREATE TABLE IF NOT EXISTS dns_changes(
 id INTEGER PRIMARY KEY, ts INTEGER, address TEXT, node TEXT, ops TEXT, state TEXT, message TEXT,
 before_id INTEGER, after_id INTEGER);
CREATE TABLE IF NOT EXISTS dns_holds(
 address TEXT, name TEXT, kind TEXT, value TEXT, PRIMARY KEY(address,name,kind,value));
CREATE TABLE IF NOT EXISTS dns_snapshots(
 id INTEGER PRIMARY KEY, node TEXT, address TEXT, ts INTEGER, records TEXT, reason TEXT);
CREATE INDEX IF NOT EXISTS dns_snapshot_server ON dns_snapshots(address,id);
"""


def now():
    return int(time.time())


def rows(db, sql, args=()):
    return [dict(row) for row in db.execute(sql, args)]


def get(db, key, default=None):
    row = db.execute("SELECT value FROM kv WHERE k=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def put(db, key, value):
    # Keep the automatic option readable by older releases on rollback.
    if key == "settings" and value.get("screenshot_mode") == "scan":
        value = dict(value, screenshot_mode="hover")
    # An older launcher must never treat a sub-minute interval as a zero-delay schedule.
    if key == "settings" and (value.get("interval") == 0 or value.get("schedule_mode") == "calendar"):
        value = dict(
            value,
            extended_schedule={
                "scheduled": value.get("scheduled", True),
                "interval": value.get("interval", 60),
            },
            scheduled=False,
            interval=max(value.get("interval", 60), 1),
        )
    db.execute("INSERT OR REPLACE INTO kv VALUES(?,?)", (key, json.dumps(value)))


def settings(db):
    cfg = {**DEFAULTS, **get(db, "settings", {})}
    if cfg["screenshot_mode"] == "hover":
        cfg["screenshot_mode"] = "scan"
    cfg.update(cfg.pop("extended_schedule", {}))
    cfg["service_checks"] = catalog.configured(cfg)
    return cfg


def clear_inventory(db):
    """Caller holds a write transaction and has excluded concurrent scans and syncs."""
    db.execute("PRAGMA secure_delete=ON")
    db.execute("DELETE FROM log_entries WHERE source='scanner'")
    for table in (
        "observations",
        "web_facts",
        "service_observations",
        "extra_service_observations",
        "events",
        "runs",
        "sites",
        "services",
        "extra_services",
        "pings",
        "host_names",
        "host_seen",
        "host_favorites",
        "host_labels",
        "imported_devices",
        "tri_notes",
        "tri_reviews",
        "unifi_state",
        "unifi_clients",
        "unifi_dns",
        "unifi_changes",
        "network_history",
        "screenshots",
    ):
        db.execute(f"DELETE FROM {table}")
    put(db, "tri_revision", get(db, "tri_revision", 0) + 1)
    put(db, "name_revision", get(db, "name_revision", 0) + 1)
    # Keep the saved interval and allow a full interval before the next scheduled scan.
    put(db, "last_full", now())


def clear_once(store, request_id):
    """Consume an explicit operator request exactly once, before the scheduler starts."""
    if not re.fullmatch(r"CLEAR-[0-9a-f]{32}", request_id):
        raise ValueError("Expected CLEAR- followed by a unique 32-character lowercase hex ID.")
    marker = "inventory_reset/" + request_id
    with store.open(True) as db:
        if get(db, marker, False):
            return False
        clear_inventory(db)
        put(db, marker, True)
    return True


def event(db, site, kind, message, ts=None):
    db.execute(
        "INSERT INTO events(site,ts,kind,message) VALUES(?,?,?,?)", (site, ts or now(), kind, message)
    )


LOG_LIMIT = 5000


def _log(db, source, level, run, message):
    # Only call with controlled messages and counts. Never capture arbitrary
    # Python logs, HTTP bodies, exception text, DNS records or setup codes.
    entry = db.execute(
        "INSERT INTO log_entries(ts,source,level,run,message) VALUES(?,?,?,?,?)",
        (now(), source, level, run, message[:400]),
    ).lastrowid
    if entry > LOG_LIMIT:
        db.execute("DELETE FROM log_entries WHERE id<=?", (entry - LOG_LIMIT,))


def app_log(db, message, level="info"):
    _log(db, "application", level, None, message)


def scan_log(db, run, message, level="info"):
    _log(db, "scanner", level, run, message)


def log_rows(db, args, export=False):
    source = args.get("source", "combined")
    level = args.get("level", "all")
    query = args.get("q", "").strip()
    before = args.get("before", "")
    if source not in ("combined", "application", "scanner") or level not in (
        "all",
        "info",
        "warning",
        "error",
    ):
        raise ValueError("Choose a log source and level.")
    if len(query) > 120 or (before and not re.fullmatch(r"[1-9][0-9]{0,17}", before)):
        raise ValueError("Invalid log search or page.")
    filters, params = [], []
    if source != "combined":
        filters.append("source=?")
        params.append(source)
    if level != "all":
        filters.append("level=?")
        params.append(level)
    if query:
        filters.append("instr(lower(message || ' ' || coalesce('Scan #' || run, '')),lower(?))>0")
        params.append(query)
    if before and not export:
        filters.append("id<?")
        params.append(int(before))
    where = " WHERE " + " AND ".join(filters) if filters else ""
    return rows(
        db,
        "SELECT * FROM log_entries" + where + " ORDER BY id DESC LIMIT ?",
        (*params, LOG_LIMIT if export else 101),
    )


class Store:
    def __init__(self, directory):
        self.path = Path(directory) / "frostscope.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.open() as db:
            db.executescript(SCHEMA)
            image_fields = {r["name"] for r in db.execute("PRAGMA table_info(screenshots)")}
            if "source" not in image_fields:
                db.execute("ALTER TABLE screenshots ADD COLUMN source TEXT DEFAULT 'legacy'")
            if "renderer" not in image_fields:
                db.execute("ALTER TABLE screenshots ADD COLUMN renderer TEXT DEFAULT ''")
            present = {row["name"] for row in db.execute("PRAGMA table_info(sites)")}
            for column, kind in (("landing_code", "INTEGER"), ("landing_mime", "TEXT")):
                if column not in present:
                    db.execute(f"ALTER TABLE sites ADD COLUMN {column} {kind}")
            run_fields = {row["name"] for row in db.execute("PRAGMA table_info(runs)")}
            for column in ("pings", "replies", "ping_errors", "service_hits"):
                if column not in run_fields:
                    db.execute(f"ALTER TABLE runs ADD COLUMN {column} INTEGER NOT NULL DEFAULT 0")
            if "service_checks" not in run_fields:
                db.execute("ALTER TABLE runs ADD COLUMN service_checks INTEGER")
            # Earlier releases, including runs made after a rollback, leave this
            # field NULL. Recover their counts once instead of on every poll.
            db.execute(
                """UPDATE runs SET (service_checks,service_hits) = (
                    SELECT count(*),count(*) FILTER (WHERE state IN ('open','responded'))
                    FROM all_service_observations WHERE run=runs.id
                ) WHERE service_checks IS NULL"""
            )
            for r in db.execute("SELECT id FROM runs WHERE state='running'"):
                scan_log(db, r["id"], "Scan interrupted by an application restart.", "warning")
            db.execute("UPDATE runs SET state='interrupted',ended=? WHERE state='running'", (now(),))

    @contextmanager
    def open(self, write=False):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()


def record(db, ip, port, hit, run, miss_limit, ts=None, imported=False):
    """Only a completed check of this exact pair changes its availability."""
    stamp = ts or now()
    old = db.execute("SELECT * FROM sites WHERE ip=? AND port=?", (ip, port)).fetchone()
    if old is None and not hit:
        return 0
    if imported and old:
        db.execute("UPDATE sites SET first=min(first,?) WHERE id=?", (stamp, old["id"]))
        return 0
    new = old is None
    if new:
        sid = db.execute(
            "INSERT INTO sites(ip,port,url,first) VALUES(?,?,?,?)", (ip, port, hit["url"], stamp)
        ).lastrowid
        event(db, sid, "Imported" if imported else "Discovered", hit["url"], stamp)
    else:
        sid = old["id"]
    if hit:
        state = "historical" if imported else "online"
        if not imported:
            from .web_facts import save as save_facts

            save_facts(db, sid, old, hit, stamp)
        if old:
            from .tri_action import website_change

            website_change(db, old, hit, state)
            if old["state"] in ("offline", "missing", "historical"):
                event(db, sid, "Online", hit["url"])
            if old["url"] != hit["url"]:
                event(db, sid, "URL changed", old["url"] + " → " + hit["url"])
            if old["title"] and hit["title"] and old["title"] != hit["title"]:
                event(db, sid, "Title changed", old["title"] + " → " + hit["title"])
            if old["landing"] != hit.get("landing", ""):
                event(
                    db,
                    sid,
                    "Destination changed",
                    (old["landing"] or old["url"]) + " → " + (hit.get("landing") or hit["url"]),
                )
            if old["code"] != hit["code"]:
                event(db, sid, "Status changed", f"HTTP {old['code']} → {hit['code']}")
        db.execute(
            """UPDATE sites SET url=?,title=?,code=?,landing=?,landing_code=?,landing_mime=?,mime=?,preview=?,latency=?,
                      last=?,checked=?,state=?,misses=0,checks=checks+1,successes=successes+1
                      WHERE id=?""",
            (
                hit["url"],
                hit["title"],
                hit["code"],
                hit.get("landing", ""),
                hit.get("landing_code"),
                hit.get("landing_mime", ""),
                hit.get("mime", ""),
                hit.get("preview", ""),
                hit.get("latency"),
                stamp,
                stamp,
                state,
                sid,
            ),
        )
    else:
        n = old["misses"] + 1
        state = "offline" if n >= miss_limit else "missing"
        if state != old["state"]:
            event(
                db, sid, "Offline" if state == "offline" else "Missed check", f"{n} consecutive misses"
            )
        db.execute(
            "UPDATE sites SET state=?,misses=?,checked=?,checks=checks+1 WHERE id=?",
            (state, n, stamp, sid),
        )
    if run:
        db.execute(
            "INSERT OR REPLACE INTO observations VALUES(?,?,?,?,?)",
            (
                run,
                sid,
                state,
                (hit.get("landing_code") or hit.get("code")) if hit else None,
                hit.get("latency") if hit else None,
            ),
        )
    return int(new)


def add_names(db, items, cfg):
    """Only join cached reverse names. Reading an inventory never contacts a device."""
    if not cfg["reverse_dns"]:
        return
    known = {r["ip"]: r for r in db.execute("SELECT * FROM host_names")}
    for item in items:
        row = known.get(item["ip"])
        if row and not item.get("excluded"):
            item.update(hostname=row["hostname"], name_state=row["state"], named_at=row["resolved"])


def directory(db):
    from .scope import blocked, ips, ports

    cfg = settings(db)
    deny = blocked(cfg["exclude"])
    scope = ips(cfg["ranges"])
    numbers = ports(cfg["ports"])
    sites = rows(db, "SELECT * FROM sites ORDER BY position,id")
    for s in sites:
        pair = s["ip"], s["port"]
        s["excluded"] = pair in deny or (s["ip"], None) in deny
        s["monitored"] = not s["excluded"] and s["ip"] in scope and s["port"] in numbers
    add_names(db, sites, cfg)
    return sites
