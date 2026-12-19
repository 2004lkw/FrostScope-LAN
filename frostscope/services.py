"""Optional availability checks for known devices. No sessions or credentials."""

import asyncio
import secrets
import socket
from ipaddress import IPv4Address

from . import catalog, scope
from .store import add_names, event, now, rows, settings

POSITIVE = {"open", "responded"}


def devices(db, cfg):
    allowed = scope.ips(cfg["ranges"])
    known = {r[0] for r in db.execute("SELECT DISTINCT ip FROM sites")}
    known.update(scope.items(cfg["service_devices"]))
    return sorted(allowed & known, key=IPv4Address)


def plan(db, cfg):
    if not cfg["services"]:
        return []
    deny = scope.blocked(cfg["exclude"])
    checks = catalog.enabled(cfg)
    return [
        (ip, kind, port)
        for ip in devices(db, cfg)
        for kind, port in checks.items()
        if (ip, None) not in deny and (ip, port) not in deny
    ]


def results(db, kind="all", availability="all"):
    """The selected protocol scopes every count. Availability selects the displayed rows."""
    counts = dict(reachable=0, seen=0, closed=0, unknown=0, never=0, all=0)
    cfg = settings(db)
    if (
        kind != "all" and kind not in {x["kind"] for x in catalog.options(db, cfg)}
    ) or availability not in counts:
        raise ValueError("Choose a valid service and availability filter.")
    active = set(plan(db, cfg))
    denied = scope.blocked(cfg["exclude"])
    checked = set()
    selected = []
    for item in rows(db, "SELECT * FROM all_services ORDER BY last DESC,ip,kind"):
        if kind != "all" and kind != item["kind"]:
            continue
        ip, port = item["ip"], item["port"]
        checked.add(ip)
        item["monitored"] = (ip, item["kind"], port) in active
        item["excluded"] = (ip, None) in denied or (ip, port) in denied
        item["responding"] = item["monitored"] and item["state"] in POSITIVE
        # A previous response stays in history after a timeout or a port change.
        matches = {"all", "seen" if item["last"] is not None else "never"}
        if item["responding"]:
            matches.add("reachable")
        if item["state"] in ("unknown", "closed"):
            matches.add(item["state"])
        for match in matches:
            counts[match] += 1
        if availability in matches:
            item["protocol"] = catalog.label(item["kind"])
            item["transport"] = catalog.transport(item["kind"])
            selected.append(item)
    add_names(db, selected, cfg)
    return dict(
        devices=len(devices(db, cfg)) if kind == "all" else len(checked),
        checkedDevices=len(checked),
        counts=counts,
        items=selected,
    )


def discovery(msg_id):
    # RFC 3414 section 4. Empty user, engine ID and varbind list.
    def field(tag, value):
        return bytes([tag, len(value)]) + value

    empty = field(4, b"")
    zero = field(2, b"\0")
    ident = field(2, msg_id.to_bytes(4, "big"))
    header = field(48, ident + field(2, b"\x10\x00") + field(4, b"\x04") + field(2, b"\x03"))
    params = field(4, field(48, empty + zero + zero + empty * 3))
    scoped = field(48, empty * 2 + field(160, ident + zero + zero + field(48, b"")))
    return field(48, field(2, b"\x03") + header + params + scoped)


def report(data, msg_id):
    # Accept only a correlated plaintext USM Report. Discard all device identifiers.
    def take(raw, tag):
        if len(raw) < 2 or raw[0] != tag:
            raise ValueError
        length = raw[1]
        raw = raw[2:]
        if length >= 128:
            count = length - 128
            if count not in (1, 2) or count > len(raw):
                raise ValueError
            length = int.from_bytes(raw[:count], "big")
            raw = raw[count:]
        if length > len(raw):
            raise ValueError
        return raw[:length], raw[length:]

    try:
        outer, extra = take(data, 48)
        version, rest = take(outer, 2)
        header, rest = take(rest, 48)
        correlation, header = take(header, 2)
        _, header = take(header, 2)
        _, header = take(header, 4)
        model, _ = take(header, 2)
        security, rest = take(rest, 4)
        fields, _ = take(security, 48)
        engine, _ = take(fields, 4)
        scoped, _ = take(rest, 48)
        _, scoped = take(scoped, 4)
        _, scoped = take(scoped, 4)
        pdu, _ = take(scoped, 168)
        return (
            not extra
            and version == b"\x03"
            and int.from_bytes(correlation, "big") == msg_id
            and model == b"\x03"
            and 5 <= len(engine) <= 32
            and bool(pdu)
        )
    except ValueError:
        return False


async def check(ip, kind, port, timeout):
    try:
        async with asyncio.timeout(timeout):
            if kind == "snmp":
                loop = asyncio.get_running_loop()
                msg_id = 0x01000000 + secrets.randbelow(0x7F000000)
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    sock.setblocking(False)
                    await loop.sock_connect(sock, (ip, port))
                    await loop.sock_sendall(sock, discovery(msg_id))
                    data = await loop.sock_recv(sock, 4096)
                    return "responded" if report(data, msg_id) else "unknown"
            _, writer = await asyncio.open_connection(ip, port)
            writer.close()
            await writer.wait_closed()
            return "open"
    except ConnectionRefusedError:
        return "unknown" if kind == "snmp" else "closed"
    except OSError:
        return "unknown"


def save(db, run, item, result):
    stamp = now()
    ip, kind, port = item
    prefix = "" if kind in catalog.LEGACY else "extra_"
    previous = db.execute(
        f"SELECT state,last FROM {prefix}services WHERE ip=? AND kind=? AND port=?", item
    ).fetchone()
    seen = stamp if result in POSITIVE else None
    db.execute(
        f"""INSERT INTO {prefix}services(ip,kind,port,state,checked,first,last) VALUES(?,?,?,?,?,?,?)
        ON CONFLICT(ip,kind,port) DO UPDATE SET state=excluded.state, checked=excluded.checked,
        first=coalesce({prefix}services.first,excluded.first),last=coalesce(excluded.last,{prefix}services.last)""",
        (*item, result, stamp, seen, seen),
    )
    db.execute(
        f"INSERT INTO {prefix}service_observations VALUES(?,?,?,?,?,?)", (run, *item, result, stamp)
    )
    if (previous is None or previous["state"] != result) and (seen or (previous and previous["last"])):
        event(db, None, catalog.label(kind) + " · " + result, f"{ip}:{port}")
