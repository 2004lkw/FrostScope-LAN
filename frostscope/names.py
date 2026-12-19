"""Reverse lookups only for in-scope addresses already seen responding in this run."""

import re
import socket
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from ipaddress import IPv4Address

from . import scope
from .store import event, now, scan_log

# OS resolver calls cannot always be interrupted. Keep the pool bounded across scans.
_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="host-name")


def lookup(ip):
    try:
        name = socket.gethostbyaddr(ip)[0].rstrip(".").lower()
        if (
            0 < len(name) <= 253
            and name != ip
            and all(re.fullmatch("[a-z0-9_-]{1,63}", part) for part in name.split("."))
        ):
            return name
    except (OSError, UnicodeError):
        pass
    return ""


def resolve(ips, stop, allowed, budget=5):
    pending = {}
    todo = iter(ips)
    end = time.monotonic() + budget
    result = {}
    try:
        while not stop.is_set() and time.monotonic() < end:
            while len(pending) < 4:
                ip = next(todo, None)
                if ip is None:
                    break
                if allowed(ip):
                    pending[_POOL.submit(lookup, ip)] = ip
            if not pending:
                break
            ready, _ = wait(pending, timeout=0.1, return_when=FIRST_COMPLETED)
            for future in ready:
                ip = pending.pop(future)
                result[ip] = future.result()
    finally:
        for future, ip in pending.items():
            future.cancel()
            result[ip] = None
    return result


def observe(store, run, cfg, stop):
    seen = cfg["_seen"]

    def allowed(ip):
        return any(not cfg["_blocked"]((ip, port)) for port in seen[ip])

    candidates = scope.ips(cfg["ranges"]) & seen.keys()
    stamp = now()
    with store.open(True) as db:
        db.executemany(
            """INSERT INTO host_seen VALUES(?,?,?) ON CONFLICT(ip)
            DO UPDATE SET last=excluded.last""",
            [(ip, stamp, stamp) for ip in candidates if allowed(ip)],
        )
        if not cfg["reverse_dns"] or not candidates:
            return
        previous = {r["ip"]: r for r in db.execute("SELECT * FROM host_names")}
    # If the resolver stalls, rotate the next run toward devices that got no turn.
    ordered = sorted(
        candidates, key=lambda ip: (previous[ip]["checked"] if ip in previous else 0, IPv4Address(ip))
    )
    result = resolve(ordered, stop, allowed)
    if stop.is_set():
        return
    with store.open(True) as db:
        for ip, name in result.items():
            if not allowed(ip):
                continue
            old = previous.get(ip)
            prior = old["hostname"] if old else ""
            if name and prior and name != prior:
                event(db, None, "DNS name changed", f"{ip} · {prior} → {name}")
            state = "resolved" if name else "timeout" if name is None else "unknown"
            db.execute(
                "INSERT OR REPLACE INTO host_names VALUES(?,?,?,?,?)",
                (ip, name or prior, state, stamp, stamp if name else old["resolved"] if old else None),
            )
        scan_log(
            db,
            run,
            f"Reverse DNS resolved {sum(bool(n) for n in result.values())} of "
            f"{len(candidates)} responding addresses. {len(candidates) - sum(n is not None for n in result.values())} deferred or timed out.",
        )
