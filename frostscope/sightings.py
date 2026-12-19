"""Last positive observations for a saved DNS value. Never query or modify DNS."""

from collections import defaultdict

from . import catalog, scope
from .store import settings


def resolve(table, record):
    """Follow an alias only within the snapshot that actually supplied it."""
    _, kind, value = record
    if kind == "A":
        return {value}
    if kind != "CNAME":
        return set()
    target = value.split(",")[0]
    visited = set()
    while target not in visited and len(visited) < 64:
        visited.add(target)
        names = table.get((target, "CNAME"))
        ips = table.get((target, "A"))
        if not names:
            return set(ips or ())
        if ips or len(names) != 1:
            break
        target = next(iter(names)).split(",")[0]
    return set()


def observations(db, cfg):
    matches = defaultdict(list)

    def add(ip, source, stamp):
        matches[ip].append(dict(ip=ip, source=source, ts=stamp))

    for r in db.execute("SELECT ip,last FROM pings WHERE last IS NOT NULL"):
        add(r["ip"], "Ping", r["last"])
    for r in db.execute("""SELECT ip,port,last FROM sites s WHERE last IS NOT NULL
            AND state!='historical' AND (successes>1 OR NOT EXISTS (
               SELECT 1 FROM events WHERE site=s.id AND kind='Imported'))"""):
        add(r["ip"], f"Web · {r['port']}", r["last"])
    for r in db.execute("SELECT ip,kind,port,last FROM all_services WHERE last IS NOT NULL"):
        add(r["ip"], f"{catalog.label(r['kind'])} · {r['port']}", r["last"])
    if cfg.get("unifi"):
        for r in db.execute(
            "SELECT ip,MAX(last) AS last FROM unifi_clients WHERE last IS NOT NULL GROUP BY ip"
        ):
            add(r["ip"], "UniFi", r["last"])
    return matches


def annotate(db, entries, targets, unresolved):
    if not entries:
        return
    cfg = settings(db)
    monitored = scope.ips(cfg["ranges"])
    denied = scope.blocked(cfg["exclude"])
    matches = observations(db, cfg)
    for item in entries:
        key = item["name"], item["kind"], item["value"]
        addresses = sorted(targets[key])
        uncertain = key in unresolved or len(addresses) > 1 or bool(item["clashes"])
        tracked = bool(addresses) and all(
            ip in monitored and (ip, None) not in denied for ip in addresses
        )
        data = sorted(
            (x for ip in addresses for x in matches[ip]), key=lambda x: (-x["ts"], x["ip"], x["source"])
        )
        recent = data[0]["ts"] if data else None
        sources = sorted({x["source"] for x in data if x["ts"] == recent})
        item.update(
            addresses=addresses,
            tracked=tracked,
            uncertain=uncertain,
            last_seen=recent,
            seen_by=sources,
            evidence=data[:32],
        )
