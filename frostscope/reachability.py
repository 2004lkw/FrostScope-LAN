"""One optional echo per in-scope device, and a read-only view of the latest observations."""

import asyncio
import errno
import secrets
import socket
import sys
from ipaddress import IPv4Address

from . import catalog, scope, services
from .store import now, settings


async def ping(ip, timeout):
    # Linux ping sockets supply the identifier and checksum. Never open a raw socket.
    if sys.platform != "linux":
        return "unavailable", None
    loop = asyncio.get_running_loop()
    token = secrets.token_bytes(10)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_ICMP) as sock:
            sock.setblocking(False)
            async with asyncio.timeout(timeout):
                # IPs are numeric IPv4. asyncio's resolver can reject IPPROTO_ICMP
                # before it even attempts to connect the datagram socket.
                sock.connect((ip, 0))
                start = loop.time()
                await loop.sock_sendall(sock, b"\x08\x00\x00\x00\x00\x00" + token)
                while True:
                    data = await loop.sock_recv(sock, 256)
                    if data[:2] == b"\x00\x00" and data[6:] == token:
                        return "reply", round((loop.time() - start) * 1000, 2)
    except TimeoutError:
        return "silent", None
    except OSError as exc:
        if exc.errno in (errno.EHOSTUNREACH, errno.ECONNREFUSED, errno.ETIMEDOUT):
            return "silent", None
        return "unavailable", None


def save(db, run, records):
    stamp = now()
    db.executemany(
        """INSERT INTO pings(ip,state,latency,checked,last) VALUES(?,?,?,?,?)
        ON CONFLICT(ip) DO UPDATE SET state=excluded.state, latency=excluded.latency,
            checked=excluded.checked, last=coalesce(excluded.last,pings.last)""",
        [(ip, state, ms, stamp, stamp if state == "reply" else None) for ip, state, ms in records],
    )
    db.execute(
        """UPDATE runs SET pings=pings+?, replies=replies+?, ping_errors=ping_errors+? WHERE id=?""",
        (
            len(records),
            sum(s == "reply" for _, s, _ in records),
            sum(s == "unavailable" for _, s, _ in records),
            run,
        ),
    )


def network(db):
    cfg = settings(db)
    deny = scope.blocked(cfg["exclude"])
    hosts = {
        ip: dict(
            ip=ip,
            excluded=(ip, None) in deny,
            ping="untested",
            checked=None,
            last=None,
            latency=None,
            web=[],
            services=[],
        )
        for ip in sorted(scope.ips(cfg["ranges"]), key=IPv4Address)
    }
    for s in db.execute("SELECT id,ip,port FROM sites WHERE state='online' ORDER BY port"):
        ip = s["ip"]
        if ip in hosts and not hosts[ip]["excluded"] and (ip, s["port"]) not in deny:
            hosts[ip]["web"].append(dict(id=s["id"], port=s["port"]))
    if cfg["services"]:
        active = set(services.plan(db, cfg))
        for s in db.execute(
            "SELECT ip,kind,port,state FROM all_services WHERE state IN ('open','responded') ORDER BY port"
        ):
            ip, kind, port = s["ip"], s["kind"], s["port"]
            if (ip, kind, port) in active:
                hosts[ip]["services"].append(
                    dict(name=catalog.label(kind), port=port, transport=catalog.transport(kind))
                )
    if cfg["ping"]:
        for s in db.execute("SELECT * FROM pings"):
            host = hosts.get(s["ip"])
            if host and not host["excluded"]:
                host.update(ping=s["state"], checked=s["checked"], latency=s["latency"], last=s["last"])
    for h in hosts.values():
        if h["excluded"]:
            h["status"] = "Excluded"
        elif h["web"] or h["services"] or h["ping"] == "reply":
            h["status"] = "Responding"
        elif h["ping"] == "silent":
            h["status"] = "No response"
        else:
            h["status"] = "Unknown"
    return list(hosts.values())
