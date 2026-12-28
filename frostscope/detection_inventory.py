"""Local DNS and device consistency checks. No network I/O or DNS writes."""

from collections import Counter, defaultdict
from ipaddress import ip_address, ip_network
from statistics import median

from launcher import version

from . import VERSION, unifi
from .detection_health import DAY, near

DOCS = tuple(
    map(ip_network, ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24", "2001:db8::/32", "3fff::/20"))
)
BENCHMARK = ip_network("198.18.0.0/15")


def literal(name):
    try:
        return ip_address(name)
    except ValueError:
        return None


def address(name, value):
    ip = ip_address(value)
    local = name == "localhost" or name.endswith(".localhost")
    result = {
        "unspecified": ip.is_unspecified,
        "loopback": ip.is_loopback and not local,
        "multicast": ip.is_multicast,
        "link": ip.is_link_local,
        "example": any(ip in net for net in DOCS),
        "localhost": local and not ip.is_loopback,
    }
    if ip.version == 4:
        result.update(broadcast=value == "255.255.255.255", benchmark=ip in BENCHMARK)
    else:
        result["mapped"] = ip.ipv4_mapped is not None
    return result


class DnsIndex:
    """Keep each local alias traversal within its own responding server."""

    def __init__(self, view):
        self.online = {n["slot"]: n for n in view["nodes"] if n["online"]}
        self.tables = defaultdict(lambda: defaultdict(set))
        self.direct = defaultdict(set)
        self.holds = set()
        for row in view["records"]:
            name, kind, value = row["name"], row["kind"], row["value"]
            if row["held"]:
                self.holds.add((name, kind, value))
                continue
            for slot in self.online.keys() & set(row["slots"]):
                self.tables[slot][name].add((kind, value))
                if kind == "A":
                    self.direct[value].add(name)

    def aliases(self, name, value, source):
        dest, _, ttl = value.partition(",")
        targets = {}
        lifetime = set()
        loops = external = many = deep = long = False
        endings = set()
        for slot in source:
            table = self.tables[slot]
            targets[slot] = {v.split(",")[0] for k, v in table[name] if k == "CNAME"}
            lifetime.update(
                v.split(",")[1] for k, v in table[name] if k == "CNAME" and v.startswith(dest + ",")
            )
            many |= len(targets[slot]) > 1
            external |= dest not in table
            visited = {name}
            current = dest
            while True:
                if current in visited:
                    loops |= dest != name
                    break
                values = table.get(current, ())
                aliases = {v.split(",")[0] for k, v in values if k == "CNAME"}
                ips = frozenset(v for k, v in values if k in ("A", "AAAA"))
                if not aliases:
                    if ips:
                        endings.add(ips)
                    long |= len(visited) >= 4
                    break
                if len(aliases) != 1 or ips:
                    break
                if len(visited) >= 64:
                    deep = True
                    break
                visited.add(current)
                current = next(iter(aliases))
        for slot, table in self.tables.items():
            if slot not in targets and name in table:
                values = {v.split(",")[0] for k, v in table[name] if k == "CNAME"}
                if values:
                    targets[slot] = values
        result = {
            "alias-split": len({frozenset(v) for v in targets.values()}) > 1,
            "alias-many": many,
            "ttl": len(lifetime) > 1,
            "self": name == dest,
            "loop": loops,
            "chain": long,
            "external": external,
            "literal": literal(dest) is not None,
            "divergent": len(endings) > 1,
            "short-target": "." in name and "." not in dest,
            "alias-depth": deep,
        }
        if ttl.isdecimal():
            result.update({"ttl-zero": int(ttl) == 0, "ttl-long": int(ttl) > 7 * DAY})
        return result

    def signals(self, row, scope, names, now):
        name, kind, value = row["name"], row["kind"], row["value"]
        present = self.online.keys() & set(row["slots"])
        if not present or row["held"]:
            return {}
        missing = sorted(self.online.keys() - present)
        others = [
            c
            for c in row["clashes"]
            if self.online.keys() & set(c["slots"]) and (name, c["kind"], c["value"]) not in self.holds
        ]
        checks = {
            "alias-address": any(
                any((k == "CNAME") != (kind == "CNAME") for k, _ in self.tables[s][name])
                for s in present
            ),
            "local": name.endswith(".local"),
            "short": "." not in name,
            "numeric": literal(name) is not None,
            "hyphen": any(p.startswith("-") or p.endswith("-") for p in name.split(".")),
        }
        if len(self.online) >= 2:
            checks["missing"] = (
                row["status"] == "Missing"
                and missing
                and "Missing on " + ", ".join(self.online[s]["node"] for s in missing) + "."
            )
        if len(self.online) >= 2 or others:
            checks["multiple"] = bool(others)
        if row.get("tracked") and not row.get("uncertain"):
            last = row.get("last_seen")
            checks["stale"] = (
                last and now - last > 30 * DAY and f"Last seen {(now - last) // DAY} days ago."
            )
            checks["unseen"] = not last
        result = {"dns": checks}
        if kind == "CNAME":
            checks.update(self.aliases(name, value, present))
            if len(self.online) < 2:
                checks.pop("alias-split")
            if len(present) < 2:
                checks.pop("divergent")
        else:
            result["address"] = address(name, value)
            checks["underscore"] = "_" in name
            if kind == "A":
                checks["scope"] = value not in scope
                checks["fanout"] = len(self.direct[value]) >= 8
                ptr = names.get(value)
                if ptr and ptr["state"] == "resolved" and len(self.direct[value]) == 1 and not others:
                    checks["ptr"] = ptr["hostname"].rstrip(".").lower() != name.lower()
        return result


def live(host):
    return [d for d in host.get("unifi", {}).get("devices", ()) if d["live"]]


class IdentityIndex:
    def __init__(self, hosts):
        self.labels = Counter()
        self.ptr = Counter()
        self.ips = defaultdict(set)
        self.firmware = defaultdict(set)
        for h in hosts:
            if h["label"]:
                self.labels[h["label"].casefold()] += 1
            if h.get("hostname"):
                self.ptr[h["hostname"]] += 1
            for d in live(h):
                if d["mac"]:
                    self.ips[d["mac"]].add(h["ip"])
                if d["kind"] == "Infrastructure" and d.get("model") and d.get("firmware"):
                    self.firmware[d["model"]].add(d["firmware"])

    def signals(self, h, ping, ptr, web, services, now):
        label = h["label"]
        name = h.get("hostname")
        result = {
            "favorite": h["favorite"] and not name and not label,
            "labels": self.labels[label.casefold()] > 1,
            "new": h["first"] and now - DAY <= h["first"] <= now,
        }
        if h["checked"] and h["last"]:
            result["dormant"] = (
                h["favorite"] and now - h["last"] >= 30 * DAY and now - h["checked"] < DAY
            )
        if len(web) >= 3:
            result["partial"] = sum(s["state"] == "offline" for s in web) >= 2 and any(
                s["state"] == "online" and now - s["last"] <= DAY for s in web
            )
        if ptr:
            if name:
                result["ptr-shared"] = self.ptr[name] > 1
                result["ptr-change"] = h["renamed"]
            if ptr["resolved"]:
                result["ptr-lost"] = ptr["state"] == "unknown"
                result["ptr-timeout"] = ptr["state"] == "timeout"
        if ping and ping["state"] in ("reply", "silent"):
            silent = ping["state"] == "silent"
            check = ping["checked"]
            if not silent and ping["latency"] is not None:
                ms = ping["latency"]
                result["slow"] = ms >= 250 and f"Round trip {ms:g} ms."
            result["silent-web"] = silent and any(
                s["state"] == "online" and near(s["last"], check) for s in web
            )
            if services:
                result["silent-service"] = silent and any(
                    s["responding"] and near(s["last"], check) for s in services
                )
            result["lost"] = (
                silent
                and ping["last"]
                and h["last"] < check
                and not result["silent-web"]
                and not result.get("silent-service")
            )
            result["import"] = h["imported"] and not h["last"]
        return result

    def radio(self, h, ping):
        entries = live(h)
        if not entries:
            return {}
        macs = {d["mac"] for d in entries if d["mac"]}
        wireless = [d for d in entries if d["kind"] == "Wireless"]
        signals = [d for d in wireless if d.get("wifi", {}).get("dbm") is not None]
        simultaneous = [
            d["wifi"]["dbm"]
            for d in signals
            if ping
            and ping["state"] == "reply"
            and ping["latency"] is not None
            and near(ping["checked"], d["last"])
        ]

        def disagree(field):
            return any(len({field(d) for d in entries if d["mac"] == m and field(d)}) > 1 for m in macs)

        values = {
            "macs": len(macs) > 1,
            "ips": any(len(self.ips[m]) > 1 for m in macs),
            "dual": any(
                {"Wired", "Wireless"}.issubset({d["kind"] for d in entries if d["mac"] == m})
                for m in macs
            ),
            "controllers": len({d["id"] for d in entries}) > 1,
            "names": disagree(unifi.display_name),
            "local": any(int(m[:2], 16) & 3 == 2 for m in macs),
            "firmware": any(
                d["kind"] == "Infrastructure"
                and d.get("firmware")
                and len(self.firmware.get(d.get("model"), ())) > 1
                for d in entries
            ),
            "churn": h["changes"] >= 3,
        }
        if wireless:
            values["bands"] = disagree(lambda d: d.get("wifi", {}).get("band"))
            values["missing-band"] = any(not d["wifi"].get("band") for d in signals)
            values["missing-signal"] = any(
                d.get("wifi", {}).get("band") and d["wifi"].get("dbm") is None for d in wireless
            )
        if signals:
            dbm = min(d["wifi"]["dbm"] for d in signals)
            values["weak"] = dbm < -80 and f"Signal {dbm} dBm."
            values["marginal"] = -80 <= dbm < -70 and f"Signal {dbm} dBm."
        if simultaneous:
            ms = ping["latency"]
            values["latency"] = (
                min(simultaneous) < -70 and ms >= 150 and f"{min(simultaneous)} dBm and {ms:g} ms."
            )
            values["strong-delay"] = (
                min(simultaneous) >= -60 and ms >= 250 and f"{min(simultaneous)} dBm and {ms:g} ms."
            )
        fresh = {n["name"].lower() for n in h["unifi"].get("dns", ()) if n["fresh"]}
        if fresh and h.get("hostname"):
            values["dns"] = h["hostname"].lower() not in fresh
        return values


def operations(runs, period, snapshots, cfg, updates, controllers, dns, now):
    result = {}
    ended = [r for r in runs if r["ended"]]
    if ended:
        result.update(
            failed=ended[0]["state"] == "failed", interrupted=ended[0]["state"] == "interrupted"
        )
    if len(ended) >= 3:
        result["cancelled"] = all(r["state"] == "cancelled" for r in ended[:3])
    if len(ended) >= 10:
        result["failure-rate"] = sum(r["state"] in ("failed", "interrupted") for r in ended[:10]) >= 3
    full = [r for r in ended if r["mode"] in ("full", "scheduled")]
    completed = [r for r in full if r["state"] == "completed"]

    def duration(r):
        return r["ended"] - r["started"]

    if period and full:
        scheduled = [r for r in completed if r["mode"] == "scheduled"]
        if len(scheduled) >= 3:
            result["overrun"] = all(duration(r) > period for r in scheduled[:3])
        result["missed"] = now - full[0]["ended"] > 3 * period and not any(
            r["state"] == "running" for r in runs
        )
    if completed:
        latest = completed[0]
        if latest["total"] is not None and latest["done"] is not None:
            result["incomplete"] = latest["done"] < latest["total"]
        if now - latest["ended"] < DAY:
            result["snapshot"] = latest["id"] not in snapshots
        if cfg["ping"] and latest["pings"]:
            result["ping"] = latest["ping_errors"] == latest["pings"]
            result["ping-partial"] = 0 < latest["ping_errors"] < latest["pings"]
        others = []
        for r in completed[1:6]:
            if any(r[k] != latest[k] for k in ("ranges", "ports")):
                break
            others.append(r)
        if len(others) >= 3:
            recent = others[:3]
            result["empty"] = latest["hits"] == 0 and min(r["hits"] for r in recent) >= 5
            if cfg["ping"] and latest["pings"] and all(r["pings"] == latest["pings"] for r in recent):
                result["ping-drop"] = (
                    not latest["ping_errors"]
                    and not latest["replies"]
                    and min(r["replies"] for r in recent) >= 10
                )
            if (
                cfg["services"]
                and latest["service_checks"]
                and all(r["service_checks"] == latest["service_checks"] for r in recent)
            ):
                result["services"] = (
                    not latest["service_hits"] and min(r["service_hits"] for r in recent) >= 5
                )
        if len(others) >= 5:
            times = median(duration(r) for r in others)
            if all(r["total"] == latest["total"] for r in others):
                result["duration"] = duration(latest) >= max(times + 60, 2 * times)
            typical = median(r["hits"] for r in others)
            result["drop"] = (
                typical >= 10
                and 0 < latest["hits"] < typical / 2
                and f"{latest['hits']} replies against a median of {typical}."
            )
        result["new"] = latest["added"] >= 10 and latest["added"] * 4 >= latest["hits"]
    if updates.get("checked"):
        result["update"] = bool(updates.get("message"))
        if updates.get("latest"):
            newer = version(updates["latest"]) > version(VERSION)
            result["image"] = newer and not updates.get("compatible")
            result["available"] = newer and updates.get("compatible")
    if controllers:
        result["controller"] = any(c["error"] for c in controllers)
        result["controller-stale"] = any(c["success"] and now - c["checked"] > 3600 for c in controllers)
    if dns and dns["nodes"]:
        servers = {s["address"] for s in dns["nodes"]}
        if dns.get("results"):
            result["dns-error"] = any(dns["results"].get(s, {}).get("error") for s in servers)
        result["dns-pending"] = any(
            x["address"] in servers and now - x["ts"] > 3600 for x in dns.get("pending", ())
        )
        saved = [n["last"]["ts"] for n in dns["nodes"] if n.get("last")]
        if saved:
            result["dns-backup"] = min(saved) < now - 30 * DAY
    return result
