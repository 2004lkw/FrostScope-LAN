"""Record-level comparison and reversible changes to Pi-hole v6 local DNS."""

import csv
import io
import ipaddress
import json
import re
from collections import defaultdict

from . import sightings
from .store import rows


def hostname(value):
    name = value.strip().lower().removesuffix(".")
    if len(name) > 253 or not all(re.fullmatch("[a-z0-9_-]{1,63}", part) for part in name.split(".")):
        raise ValueError
    return name


def parse(dns):
    result = defaultdict(set)
    for line in dns["hosts"]:
        fields = line.split()
        if len(fields) < 2:
            raise ValueError
        addr = ipaddress.ip_address(fields[0])
        kind = "A" if addr.version == 4 else "AAAA"
        for name in fields[1:]:
            result[hostname(name), kind].add(str(addr))
    for entry in dns["cnameRecords"]:
        fields = entry.split(",")
        if len(fields) not in (2, 3):
            raise ValueError
        target = hostname(fields[1])
        if len(fields) == 3:
            ttl = int(fields[2])
            if not 0 <= ttl <= 2147483647:
                raise ValueError
            target += "," + str(ttl)
        result[hostname(fields[0]), "CNAME"].add(target)
    return result


def triples(dns):
    return {(n, k, v) for (n, k), values in parse(dns).items() for v in values}


def entry(key, action=None):
    name, kind, value = key
    record = dict(name=name, kind=kind, value=value)
    if action:
        record["action"] = action
    return record


def key(row):
    return row["name"], row["kind"], row["value"]


def normalize(raw):
    """Only exact, individual resource records may be edited."""
    if not isinstance(raw, list) or not 1 <= len(raw) <= 2000:
        raise ValueError("Stage between 1 and 2,000 changes.")
    ops = {}
    for r in raw:
        try:
            action = r["action"]
            if action not in ("add", "delete"):
                raise ValueError
            name = hostname(r["name"])
            kind = r["kind"].strip().upper()
            value = r["value"].strip()
            if kind == "CNAME":
                target, *ttl = value.split(",")
                value = hostname(target)
                if name == value or len(ttl) > 1:
                    raise ValueError
                if ttl:
                    if not re.fullmatch("[0-9]{1,10}", ttl[0]) or int(ttl[0]) > 2147483647:
                        raise ValueError
                    value += "," + str(int(ttl[0]))
            else:
                addr = ipaddress.ip_address(value)
                if kind != ("A" if addr.version == 4 else "AAAA") or "%" in value:
                    raise ValueError
                value = str(addr)
        except (KeyError, TypeError, AttributeError, ValueError):
            raise ValueError("Use a DNS name and a matching A, AAAA or CNAME value.") from None
        triple = name, kind, value
        if triple in ops and ops[triple] != action:
            raise ValueError(f"Both adding and deleting {name} with the same value. Remove one change.")
        ops[triple] = action
    return [entry(k, a) for k, a in sorted(ops.items(), key=lambda item: item[1] == "add")]


def imported(text):
    if not isinstance(text, str):
        raise ValueError("Select a UTF-8 CSV file.")
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")), strict=True)
    result = []
    try:
        for row in reader:
            fields = {k.lower().strip(): v for k, v in row.items()}
            if "record" in fields and fields["type"] in ("hosts", "cnameRecords"):
                dns = {"hosts": [], "cnameRecords": [], fields["type"]: [fields["record"]]}
                result.extend(entry(t, "add") for t in sorted(triples(dns)))
            else:
                result.append(
                    dict(action="add", name=fields["name"], kind=fields["type"], value=fields["value"])
                )
            if len(result) > 2000:
                raise ValueError
    except (KeyError, TypeError, AttributeError, ValueError, csv.Error):
        raise ValueError(
            f"Check CSV row {reader.line_num}. Use Name, Type, Value and at most 2,000 records."
        ) from None
    return normalize(result)


def modify(old, ops):
    """Keep sibling names on a hosts line, original spelling and unrelated entries."""
    drops = {key(o) for o in ops if o["action"] == "delete"}
    added = {key(o) for o in ops if o["action"] == "add"}
    hosts = []
    for line in old["hosts"]:
        raw, *names = line.split()
        ip = ipaddress.ip_address(raw)
        kind = "A" if ip.version == 4 else "AAAA"
        kept = [n for n in names if (hostname(n), kind, str(ip)) not in drops]
        if kept:
            hosts.append(line if names == kept else " ".join([raw, *kept]))
    aliases = [
        line for line in old["cnameRecords"] if not triples(dict(hosts=[], cnameRecords=[line])) & drops
    ]
    for n, k, v in sorted(added - triples(old)):
        if k == "CNAME":
            aliases.append(f"{n},{v}")
        else:
            hosts.append(f"{v} {n}")
    updated = dict(hosts=hosts, cnameRecords=aliases)
    index = parse(updated)
    for name, kind, value in added:
        cname = (name, "CNAME")
        if len(index[name, kind]) > 1 or (
            cname in index and any((name, k) in index for k in ("A", "AAAA"))
        ):
            raise ValueError(f"Conflicting value for {name}. Stage an explicit edit or delete first.")
        if kind == "CNAME":
            visited = set()
            while (name, "CNAME") in index:
                if name in visited or len(visited) >= 64 or len(index[name, "CNAME"]) != 1:
                    raise ValueError("This CNAME would create a loop or ambiguous alias.")
                visited.add(name)
                name = next(iter(index[name, "CNAME"])).split(",")[0]
    return updated


def latest(db, nodes):
    for n in nodes:
        row = db.execute(
            "SELECT * FROM dns_snapshots WHERE address=? ORDER BY id DESC LIMIT 1", (n["address"],)
        ).fetchone()
        if row:
            yield n, row, json.loads(row["records"])


def aliases(db, nodes):
    """Resolve cached names within each server's snapshot, without crossing DNS views."""
    names = defaultdict(set)
    for _, _, dns in latest(db, nodes):
        table = parse(dns)
        for name, kind in table:
            if kind not in ("A", "CNAME"):
                continue
            target = name
            for _ in range(64):
                values = table.get((target, "CNAME"))
                if not values:
                    for addr in table.get((target, "A"), ()):
                        names[addr].add(name)
                    break
                if len(values) != 1:
                    break
                target = next(iter(values)).split(",")[0]
    return {ip: sorted(v) for ip, v in names.items()}


def populate(db, view):
    nodes = view["nodes"]
    online = set()
    for n in nodes:
        n["online"] = False
    present = defaultdict(list)
    by_name = defaultdict(set)
    targets = defaultdict(set)
    unresolved = set()
    for node, snap, dns in latest(db, nodes):
        node["last"] = {"id": snap["id"], "ts": snap["ts"]}
        stat = view.get("results", {}).get(node["address"], {})
        if stat.get("backup") == snap["id"] and not stat.get("error"):
            node["online"] = True
            online.add(node["slot"])
        table = parse(dns)
        for t in triples(dns):
            ips = sightings.resolve(table, t)
            if not ips and t[1] == "CNAME":
                unresolved.add(t)
            targets[t].update(ips)
            present[t].append(node["slot"])
            by_name[t[0]].add(t)
    blocked = {tuple(r) for r in db.execute("SELECT name,kind,value FROM dns_holds")}
    entries = []
    for t, slots in sorted(present.items()):
        different = [
            alt
            for alt in sorted(by_name[t[0]])
            if t != alt and (alt[1] == t[1] or "CNAME" in (alt[1], t[1]))
        ]
        status = (
            "Conflict"
            if different
            else "Missing"
            if online.difference(slots)
            else "Offline"
            if len(online) != len(nodes)
            else "Synced"
        )
        entries.append(
            dict(
                **entry(t),
                slots=slots,
                status=status,
                held=t in blocked,
                clashes=[dict(**entry(alt), slots=present[alt]) for alt in different],
            )
        )
    sightings.annotate(db, entries, targets, unresolved)
    view["records"] = entries
    for field, where in (
        ("history", "ORDER BY id DESC LIMIT 100"),
        ("pending", "WHERE state='pending' ORDER BY id DESC"),
    ):
        items = rows(db, "SELECT * FROM dns_changes " + where)
        for item in items:
            item["ops"] = json.loads(item["ops"])
        view[field] = items
    view["snapshot"] = (
        str(view.get("generation", "")) + "-" + str(view["backups"][0]["id"] if view["backups"] else 0)
    )


def plans(view, data):
    if view["snapshot"] != data.get("snapshot") or not view.get("time"):
        raise ValueError("Refresh records and review the current comparison first.")
    mode = data.get("mode")
    chosen = data.get("slots")
    nodes = {n["slot"]: n for n in view["nodes"]}
    retry = None
    if mode == "retry":
        retry = next((p for p in view["pending"] if p["id"] == data.get("id")), None)
        if not retry:
            raise ValueError("This change is no longer pending.")
        chosen = [s for s, n in nodes.items() if n["address"] == retry["address"] and n["online"]]
        if not chosen:
            raise ValueError("Refresh after the original server comes back online.")
        ops = normalize(retry["ops"])
    elif mode == "manual":
        ops = normalize(data.get("ops"))
    elif mode == "sync":
        online = {s for s, n in nodes.items() if n["online"]}
        if len(online) < 2:
            raise ValueError("Refresh with at least two servers online to sync.")
        conflicts = {r["name"] for r in view["records"] if r["clashes"]}
        ops = [
            entry(key(r), "add")
            for r in view["records"]
            if r["name"] not in conflicts and not r["held"] and online.intersection(r["slots"])
        ]
    else:
        raise ValueError("Choose a review action.")
    if (
        not isinstance(chosen, list)
        or not chosen
        or any(type(s) is not int or s not in nodes or nodes[s].get("readonly") for s in chosen)
    ):
        raise ValueError("Select one or more writable servers.")
    result = []
    for slot in sorted(set(chosen)):
        node = nodes[slot]
        if mode == "sync" and not node["online"]:
            continue
        existing = {key(r) for r in view["records"] if slot in r["slots"]}
        changes = [
            o for o in ops if not node["online"] or (key(o) in existing) == (o["action"] == "delete")
        ]
        if not changes and not retry:
            continue
        if len(changes) > 2000:
            raise ValueError("Limit the review to 2,000 changes per server.")
        result.append(
            dict(
                slot=slot,
                node=node["node"],
                address=node["address"],
                online=node["online"],
                backup=node.get("last", {}).get("id"),
                ops=changes,
                retry=retry and retry["id"],
            )
        )
    if not result:
        raise ValueError(
            "No changes needed on the selected servers. Conflicts and held deletions are skipped during sync."
        )
    return result
