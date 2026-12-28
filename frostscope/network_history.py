"""One compressed view of the inventory after each completed run. No previews or credentials."""

import json
import zlib
from ipaddress import IPv4Address

from . import dns_records, oui, reachability, scope, unifi
from .store import get, now, rows, settings

RETENTION = 30 * 86400


def present_devices(devices):
    # Format only response copies. The controller cache and snapshots retain
    # original names, even when several addresses share a device model.
    oui.annotate(devices)
    for device in devices:
        device["name"] = unifi.display_name(device)


def imported(db):
    inventory = scope.Inventory(settings(db))
    return {
        ip: label for ip, label in db.execute("SELECT ip,label FROM imported_devices") if ip in inventory
    }


def inventory_rows(db, cfg, cached, listed):
    """Only materialize known records outside active scope, even for very large prefixes."""
    inventory = scope.Inventory(cfg)
    labels = dict(db.execute("SELECT ip,label FROM host_labels"))
    pinned = {r[0] for r in db.execute("SELECT ip FROM host_favorites")}
    history = {r["ip"]: r for r in db.execute("SELECT * FROM host_seen")}
    known = labels.keys() | cached.keys() | history.keys() | pinned | listed.keys()
    if cfg["unifi"]:
        known.update(
            r[0] for r in db.execute("SELECT ip FROM unifi_clients UNION SELECT ip FROM unifi_dns")
        )
    for ip in known - inventory.targets:
        if ip not in listed and ip not in inventory:
            continue
        host = dict(
            ip=ip,
            inventory_only=True,
            excluded=False,
            ping="untested",
            status="Unknown",
            web=[],
            services=[],
            last=None,
            latency=None,
            checked=None,
        )
        if ip in labels:
            host["device_name"] = labels[ip]
        if ip in pinned:
            host["pinned"] = True
        if ip in history:
            host.update(first_seen=history[ip]["first"], last_seen=history[ip]["last"])
        yield host


def visible(h):
    return (
        not h.get("inventory_only")
        or "imported_name" in h
        or any(h.get(k) for k in ("device_name", "pinned", "last_seen", "dns_aliases", "unifi"))
    )


def current(db, plugin, *, for_snapshot=False, include_imports=True):
    cfg = settings(db)
    hosts = reachability.network(db)
    listed = (
        imported(db)
        if include_imports and db.execute("SELECT 1 FROM imported_devices LIMIT 1").fetchone()
        else {}
    )
    cached = {}
    if plugin and cfg["pihole"]:
        try:
            servers, _ = plugin.configured()
            cached = dns_records.aliases(db, servers)
        except (ValueError, OSError):
            cached = {}
    if cfg["map_networks"]:
        hosts.extend(inventory_rows(db, cfg, cached, listed))
        hosts.sort(key=lambda h: IPv4Address(h["ip"]))
    for h in hosts:
        if h["ip"] in listed:
            h["imported_name"] = listed[h["ip"]]
        if not h["excluded"] and h["ip"] in cached:
            h["dns_aliases"] = cached[h["ip"]]
    if cfg["unifi"]:
        unifi.enrich(db, hosts)
        if not for_snapshot:
            for host in hosts:
                if "unifi" in host:
                    present_devices(host["unifi"]["devices"])
    return [h for h in hosts if visible(h)]


def prune(db):
    db.execute("DELETE FROM network_history WHERE ts<?", (now() - RETENTION,))


def capture(db, plugin, run):
    # Derive vendors at read time, including for scans saved before OUI lookup.
    hosts = current(db, plugin, for_snapshot=True)
    entries = {
        s["id"]: dict(s)
        for s in db.execute(
            "SELECT id,title,label,ip,port,url,landing,code FROM sites WHERE state='online'"
        )
    }
    for h in hosts:
        h["web"] = [entries[w["id"]] for w in h["web"]]
    cfg = settings(db)
    data = dict(
        hosts=hosts, ping=cfg["ping"], services=cfg["services"], boundaries=scope.map_boundaries(cfg)
    )
    payload = zlib.compress(json.dumps(data, separators=(",", ":")).encode(), level=4)
    prune(db)
    db.execute(
        "INSERT OR REPLACE INTO network_history(run,ts,responding,data) VALUES(?,?,?,?)",
        (run, now(), sum(h["status"] == "Responding" for h in hosts), payload),
    )


def recent(db, until=None, before=None):
    if until is None:
        until = now() + 1
    if before is None:
        before = 2**63 - 1
    if not 0 <= until < 2**63 or not 0 < before < 2**63:
        raise ValueError("Invalid date or scan ID.")
    return rows(
        db,
        """SELECT h.run,h.ts,h.responding,r.mode,r.replies,r.hits,r.service_hits
          FROM network_history h JOIN runs r ON h.run=r.id
          WHERE h.ts>=? AND h.ts<? AND h.run<? ORDER BY h.ts DESC,h.run DESC LIMIT 101""",
        (now() - RETENTION, until, before),
    )


def read(db, run):
    if type(run) is not int or not 0 < run < 2**63:
        raise ValueError("Choose a saved scan.")
    row = db.execute(
        """SELECT h.data,h.ts,r.mode FROM network_history h JOIN runs r ON h.run=r.id
          WHERE h.run=? AND h.ts>=?""",
        (run, now() - RETENTION),
    ).fetchone()
    if not row:
        raise ValueError("This scan has no network snapshot in the last 30 days.")
    data = json.loads(zlib.decompress(row["data"]))
    cfg = settings(db)
    names = get(db, "unifi_names", {})
    for host in data["hosts"]:
        if not cfg["unifi"]:
            host.pop("unifi", None)
        elif host.get("unifi"):
            item = host["unifi"]
            if any(r["id"] not in names for r in item["devices"] + item["dns"]):
                host.pop("unifi")
            else:
                present_devices(item["devices"])
                if not cfg["pihole"]:
                    item["warnings"] = []
        if not cfg["pihole"]:
            host.pop("dns_aliases", None)
        if not cfg["reverse_dns"]:
            for field in ("hostname", "named_at", "name_state"):
                host.pop(field, None)
    data["hosts"] = [h for h in data["hosts"] if visible(h)]
    return dict(**data, ts=row["ts"], run=run, mode=row["mode"])
