"""Optional UniFi enrichment. Controller data is never a source of scan targets."""

import json
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from . import scope
from . import unifi_api as api
from .pihole_servers import ServerList
from .store import app_log, get, now, put, rows, settings
from .unifi_wifi import mac

TABLES = ("unifi_clients", "unifi_dns", "unifi_changes", "unifi_state")
INTERVAL = 900


def display_name(device):
    """Hide a separate trailing pair only when the full device MAC confirms it."""
    name = device.get("name") or ""
    parts = name.rsplit(None, 1)
    if len(parts) == 2 and len(parts[1]) == 5:
        address = mac(device.get("mac"))
        if address and parts[1].lower() == address[-5:]:
            return parts[0]
    return name


def permitted(cfg):
    denied = scope.blocked(cfg["exclude"])
    return {ip for ip in scope.ips(cfg["ranges"]) if (ip, None) not in denied}


def forget(db, uid):
    for table in TABLES:
        db.execute(f"DELETE FROM {table} WHERE controller=?", (uid,))


def cache(db, uid, sites, notice, stamp):
    baseline = db.execute("SELECT success FROM unifi_state WHERE controller=?", (uid,)).fetchone()
    prior = {}
    for row in db.execute(
        "SELECT * FROM unifi_clients WHERE controller=? AND last IS NOT NULL ORDER BY last", (uid,)
    ):
        prior[row["site"], row["identity"]] = row
    db.execute("UPDATE unifi_clients SET present=0 WHERE controller=?", (uid,))
    db.execute("DELETE FROM unifi_dns WHERE controller=?", (uid,))
    for site in sites:
        sid = site["id"]
        for d in site["devices"]:
            ip = d["ip"]
            ident = d["identity"]
            detail = {k: v for k, v in d.items() if k not in ("ip", "positive", "identity")}
            detail["site"] = site["name"]
            seen = stamp if d["positive"] else None
            db.execute(
                """INSERT INTO unifi_clients VALUES (?,?,?,?,?,?,?) ON CONFLICT(controller,site,ip,identity)
                DO UPDATE SET details=excluded.details,present=excluded.present,last=coalesce(excluded.last,unifi_clients.last)""",
                (uid, sid, ip, ident, json.dumps(detail), int(bool(seen)), seen),
            )
            if not seen or not baseline or not baseline[0]:
                continue
            prev = prior.get((sid, ident))
            name = display_name(d)
            who = name or d["mac"] or d["kind"]
            if not prev:
                change = f"New · {who}"
            elif prev["ip"] != ip:
                change = f"{who} moved from {prev['ip']}"
            elif (old := display_name(json.loads(prev["details"]))) and name and old != name:
                change = f"{old} renamed to {who}"
            else:
                continue
            db.execute(
                "INSERT INTO unifi_changes(controller,ts,ip,message) VALUES (?,?,?,?)",
                (uid, stamp, ip, change),
            )
        db.executemany(
            "INSERT OR IGNORE INTO unifi_dns VALUES (?,?,?,?)",
            [(uid, site["name"], ip, name) for ip, name in site["dns"]],
        )
    db.execute("DELETE FROM unifi_changes WHERE ts<?", (stamp - 30 * 86400,))
    db.execute(
        "INSERT OR REPLACE INTO unifi_state VALUES (?,?,?,?,?,?)",
        (uid, stamp, stamp, "", notice, len(sites)),
    )


def enrich(db, hosts):
    """Attach location metadata without changing the status of any local checks."""
    eligible = {h["ip"]: h for h in hosts if not h["excluded"]}
    names = get(db, "unifi_names", {})
    meta = {r["controller"]: r for r in db.execute("SELECT * FROM unifi_state")}
    recent = now() - 2 * INTERVAL
    mapping = defaultdict(set)
    attached = defaultdict(lambda: dict(devices=[], dns=[], warnings=[]))
    for ip, h in eligible.items():
        for name in h.get("dns_aliases", ()):
            mapping[name].add(ip)
    for row in db.execute("SELECT * FROM unifi_clients ORDER BY present DESC,last DESC"):
        uid, ip = row["controller"], row["ip"]
        if ip not in eligible or uid not in names or uid not in meta:
            continue
        state = meta[uid]
        live = bool(row["present"] and not state["error"] and (state["success"] or 0) >= recent)
        attached[ip]["devices"].append(
            dict(**json.loads(row["details"]), id=uid, location=names[uid], last=row["last"], live=live)
        )
    for row in db.execute("SELECT * FROM unifi_dns ORDER BY name"):
        uid, ip = row["controller"], row["ip"]
        if ip in eligible and uid in names and uid in meta:
            state = meta[uid]
            fresh = bool(not state["error"] and (state["success"] or 0) >= recent)
            attached[ip]["dns"].append(
                dict(id=uid, location=names[uid], name=row["name"], site=row["site"], fresh=fresh)
            )
            if fresh:
                mapping[row["name"]].add(ip)
    for ip, item in attached.items():
        devices = item["devices"]
        devices.sort(key=lambda d: (d["live"], d["last"] or 0), reverse=True)
        if len({d["mac"] for d in devices if d["live"] and d["mac"]}) > 1:
            item["warnings"].append("Different MAC addresses reported at this IP")
        for entry in item["dns"]:
            others = sorted(mapping[entry["name"]] - {ip})
            if entry["fresh"] and others:
                item["warnings"].append(entry["name"] + " also points to " + ", ".join(others[:6]))
        item["live"] = any(d["live"] for d in devices)
        eligible[ip]["unifi"] = item


class Insights:
    def __init__(self, store):
        self.store = store
        self.servers = ServerList(store.path.parent, "unifi-controllers", "UniFi")
        self.lock = threading.Lock()

    def configured(self):
        return self.servers.read() or ([], "empty")

    def view(self, db):
        servers, revision = self.configured()
        status = {r["controller"]: dict(r) for r in db.execute("SELECT * FROM unifi_state")}
        allowed = permitted(settings(db))
        changes = [
            r
            for r in rows(
                db,
                "SELECT * FROM unifi_changes WHERE ts>=? ORDER BY id DESC LIMIT 250",
                (now() - 30 * 86400,),
            )
            if r["ip"] in allowed
        ]
        return dict(
            controllers=[
                dict(
                    id=s["id"],
                    name=s["name"],
                    address=s["address"],
                    fingerprint=s["fingerprint"],
                    status=status.get(s["id"], {}),
                )
                for s in servers
            ],
            revision=revision,
            busy=self.lock.locked(),
            changes=changes,
            automatic=get(db, "unifi_auto", True),
        )

    def act(self, data, scheduled=False):
        if not self.lock.acquire(False):
            raise ValueError("Wait for the UniFi refresh to finish.")
        background = False
        try:
            with self.store.open() as db:
                cfg = settings(db)
                if not cfg["unifi"]:
                    raise ValueError("UniFi Insights is disabled.")
                if scheduled and not get(db, "unifi_auto", True):
                    return
            servers, revision = self.configured()
            if not scheduled and revision != data.get("revision"):
                raise ValueError("Console settings changed. Reload UniFi Insights.")
            action = data.get("action")
            uid = data.get("id")
            selected = [s for s in servers if uid is None or s["id"] == uid]
            if uid is not None and not selected:
                raise ValueError("Choose a saved console.")
            if action == "fingerprint":
                return dict(fingerprint=api.request(data.get("address")))
            if action == "test":
                sites, notice = api.fetch(api.candidate(servers, data), permitted(cfg))
                return dict(sites=len(sites), notice=notice)
            if action in ("remove", "save"):
                if action == "remove" and uid is None:
                    raise ValueError("Choose a console to remove.")
                new = [s for s in servers if s["id"] != uid]
                if action == "save":
                    new.append(api.candidate(servers, data))
                names = {s["id"]: s["name"] for s in new}
                with self.store.open(True) as db:
                    if uid and uid not in names:
                        forget(db, uid)
                    put(db, "unifi_revision", get(db, "unifi_revision", 0) + 1)
                    put(db, "unifi_names", names)
                    self.servers.write(new)
                return dict(ok=True)
            if action == "automatic" and type(data.get("enabled")) is bool:
                with self.store.open(True) as db:
                    put(db, "unifi_auto", data["enabled"])
                return dict(ok=True)
            if action != "refresh":
                raise ValueError("Choose a console action.")
            if scheduled:
                with self.store.open() as db:
                    last = {
                        r["controller"]: r["checked"] for r in db.execute("SELECT * FROM unifi_state")
                    }
                selected = [s for s in selected if now() - last.get(s["id"], 0) >= INTERVAL]
            if not selected:
                return dict(ok=True)
            worker = threading.Thread(target=self.refresh, args=(selected, permitted(cfg)), daemon=True)
            worker.start()
            background = True
            return dict(ok=True)
        except api.Unavailable as e:
            raise ValueError(str(e)) from None
        finally:
            if not background:
                self.lock.release()

    def pull(self, server, allowed):
        uid = server["id"]
        try:
            sites, notice = api.fetch(server, allowed)
            with self.store.open(True) as db:
                cache(db, uid, sites, notice, now())
            return True
        except Exception as exc:
            # Never surface raw controller bodies, URLs, headers or Python tracebacks.
            error = str(exc) if isinstance(exc, api.Unavailable) else "Cannot read this console."
            with self.store.open(True) as db:
                db.execute(
                    """INSERT INTO unifi_state(controller,checked,error) VALUES(?,?,?)
                    ON CONFLICT(controller) DO UPDATE SET checked=excluded.checked,error=excluded.error""",
                    (uid, now(), error),
                )
            return False

    def refresh(self, servers, allowed):
        try:
            with ThreadPoolExecutor(max_workers=3) as pool:
                total = sum(pool.map(lambda s: self.pull(s, allowed), servers))
            with self.store.open(True) as db:
                put(db, "unifi_revision", get(db, "unifi_revision", 0) + 1)
                app_log(
                    db,
                    f"UniFi Insights refreshed {total} of {len(servers)} consoles.",
                    "info" if total == len(servers) else "warning",
                )
        finally:
            self.lock.release()

    def schedule(self):
        def tick():
            while True:
                time.sleep(30)
                try:
                    with self.store.open() as db:
                        if not settings(db)["unifi"] or not get(db, "unifi_auto", True):
                            continue
                    self.act(dict(action="refresh"), scheduled=True)
                except (OSError, ValueError):
                    continue

        threading.Thread(target=tick, daemon=True).start()
