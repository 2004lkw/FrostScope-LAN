"""One compressed view of the inventory after each completed run. No previews or credentials."""

import json
import zlib

from . import dns_records, oui, reachability, unifi
from .store import get, now, rows, settings

RETENTION = 30 * 86400


def present_devices(devices):
    # Format only response copies. The controller cache and snapshots retain
    # original names, even when several addresses share a device model.
    oui.annotate(devices)
    for device in devices:
        device["name"] = unifi.display_name(device)


def current(db, plugin, *, for_snapshot=False):
    hosts = reachability.network(db)
    if plugin and settings(db)["pihole"]:
        try:
            servers, _ = plugin.configured()
            cached = dns_records.aliases(db, servers)
        except (ValueError, OSError):
            cached = {}
        for h in hosts:
            if not h["excluded"] and h["ip"] in cached:
                h["dns_aliases"] = cached[h["ip"]]
    if settings(db)["unifi"]:
        unifi.enrich(db, hosts)
        if not for_snapshot:
            for host in hosts:
                if "unifi" in host:
                    present_devices(host["unifi"]["devices"])
    return hosts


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
    data = dict(hosts=hosts, ping=cfg["ping"], services=cfg["services"])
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
    return dict(**data, ts=row["ts"], run=run, mode=row["mode"])
