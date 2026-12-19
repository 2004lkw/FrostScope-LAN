"""One active job, cancellable from the UI. Incomplete batches never imply outages."""

import asyncio
import logging
import threading
import time
from collections import defaultdict

from . import catalog, names, network_history, probe, reachability, scope, services, timing
from .store import get, now, put, record, rows, scan_log, settings


class Jobs:
    def __init__(self, store, plugin=None):
        self.plugin = plugin
        self.store = store
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.active = None
        self.deny = set()
        self.worker = None
        self.restarting = False

    def next_run(self, db):
        cfg = settings(db)
        if not cfg["scheduled"] or not get(db, "ready", False):
            return None
        if cfg["schedule_mode"] == "calendar":
            return get(db, "calendar_next")
        return get(db, "last_full", 0) + timing.interval(cfg)

    def schedule(self):
        def tick():
            prune_at = 0
            while True:
                time.sleep(1)
                try:
                    if self.active:
                        continue
                    if now() >= prune_at:
                        with self.store.open(True) as db:
                            network_history.prune(db)
                        prune_at = now() + 3600
                    with self.store.open() as db:
                        due = self.next_run(db)
                    if due is not None and now() >= due:
                        self.start("scheduled")
                except ValueError:
                    pass
                except Exception:
                    logging.exception("Scheduler paused")
                    time.sleep(30)

        threading.Thread(target=tick, daemon=True).start()

    def start(self, mode, target=None):
        with self.lock:
            if self.restarting:
                raise ValueError("An update is restarting FrostScope.")
            if self.active:
                raise ValueError("Another scan is already running.")
            with self.store.open(True) as db:
                if mode == "scheduled":
                    due = self.next_run(db)
                    if due is None or now() < due:
                        return None
                cfg = settings(db)
                cfg["_services"] = cfg["services"] and mode != "targeted"
                pairs = [] if mode == "services" else scope.plan(cfg, target)
                targets = services.plan(db, cfg) if mode == "services" else pairs
                if mode == "services" and not targets:
                    raise ValueError("Enable Services and add a known device in Settings first.")
                if mode != "services" and not pairs:
                    raise ValueError("All selected addresses are excluded.")
                self.deny = scope.blocked(cfg["exclude"])
                plan = target or cfg
                if mode == "services":
                    plan = dict(
                        ranges="Known devices in scope",
                        ports=", ".join(
                            f"{catalog.label(k)} {port}" for k, port in catalog.enabled(cfg).items()
                        ),
                    )
                known = {
                    (s["ip"], s["port"]): s["url"].split(":")[0]
                    for s in rows(db, "SELECT ip,port,url FROM sites")
                }
                # Refresh known URLs first.
                pairs.sort(key=lambda p: p not in known)
                cfg["_ping_ips"] = list(dict.fromkeys(t[0] for t in targets)) if cfg["ping"] else []
                run = db.execute(
                    """INSERT INTO runs(mode,started,state,ranges,ports,total,service_checks)
                                  VALUES(?,?,'running',?,?,?,0)""",
                    (mode, now(), plan["ranges"], plan["ports"], len(pairs) + len(cfg["_ping_ips"])),
                ).lastrowid
                scan_log(
                    db,
                    run,
                    f"{mode.capitalize()} scan started. Ping targets: {len(cfg['_ping_ips']):,}. "
                    f"Web checks: {len(pairs):,}.",
                )
                if mode in ("scheduled", "full"):
                    put(db, "last_full", now())
                if mode == "scheduled" and cfg["schedule_mode"] == "calendar":
                    put(db, "calendar_next", timing.calendar_after(cfg, now(), due))
            self.stop.clear()
            self.active = run
            self.worker = threading.Thread(target=self._run, args=(run, cfg, pairs, known), daemon=True)
            self.worker.start()
            return run

    def _run(self, run, cfg, pairs, known):
        state = "completed"
        reason = ""
        cfg["_seen"] = defaultdict(set)
        try:
            asyncio.run(self._scan(run, cfg, pairs, known))
            if cfg["_services"] and not self.stop.is_set():
                asyncio.run(self._services(run, cfg))
            if not self.stop.is_set() and cfg["_seen"]:
                names.observe(self.store, run, cfg, self.stop)
            if self.stop.is_set():
                state = "cancelled"
        except Exception as exc:
            logging.exception("Job failed")
            state, reason = "failed", f"Scan interrupted ({type(exc).__name__})."
        finally:
            with self.lock:
                with self.store.open(True) as db:
                    db.execute(
                        "UPDATE runs SET state=?,ended=?,message=? WHERE id=?",
                        (state, now(), reason, run),
                    )
                    r = db.execute("SELECT * FROM runs WHERE id=?", (run,)).fetchone()
                    if state == "completed":
                        try:
                            network_history.capture(db, self.plugin, run)
                        except Exception:
                            logging.exception("Network snapshot failed")
                            scan_log(db, run, "Could not save this network snapshot.", "warning")
                    ping_summary = (
                        "Ping unavailable."
                        if r["pings"] and r["ping_errors"] == r["pings"]
                        else f"Ping replies: {r['replies']:,}."
                        if r["pings"]
                        else "Ping off."
                    )
                    level = {"failed": "error", "cancelled": "warning"}.get(state, "info")
                    scan_log(
                        db,
                        run,
                        f"{reason or 'Scan ' + state + '.'} {r['done']:,} of {r['total']:,} checks "
                        f"in {r['ended'] - r['started']}s. Web responses: {r['hits']:,}. "
                        f"Service responses: {r['service_hits']:,}. {ping_summary}",
                        level,
                    )
                self.active = None

    async def _services(self, run, cfg):
        with self.store.open(True) as db:
            items = services.plan(db, cfg)
            db.execute("UPDATE runs SET total=total+? WHERE id=?", (len(items), run))
            scan_log(db, run, f"Service checks planned for known devices: {len(items):,}.")
        width = min(8, cfg["workers"])
        for index in range(0, len(items), width):
            if self.stop.is_set():
                break
            batch = items[index : index + width]
            selected = [x for x in batch if not cfg["_blocked"]((x[0], x[2]))]
            results = await asyncio.gather(
                *(services.check(*x, cfg["timeout"] / 1000) for x in selected)
            )
            with self.store.open(True) as db:
                checks = hits = 0
                for item, result in zip(selected, results):
                    if not cfg["_blocked"]((item[0], item[2])):
                        services.save(db, run, item, result)
                        checks += 1
                        hits += result in services.POSITIVE
                        if result in services.POSITIVE:
                            cfg["_seen"][item[0]].add(item[2])
                db.execute(
                    """UPDATE runs SET done=done+?,service_checks=service_checks+?,
                    service_hits=service_hits+? WHERE id=?""",
                    (len(batch), checks, hits, run),
                )
            await asyncio.sleep(len(batch) / 32)

    async def _pings(self, run, cfg):
        ips = cfg["_ping_ips"]
        width = min(16, cfg["workers"])
        for start in range(0, len(ips), width):
            if self.stop.is_set():
                return
            batch = ips[start : start + width]
            selected = [ip for ip in batch if (ip, None) not in self.deny]
            results = await asyncio.gather(
                *(reachability.ping(ip, cfg["timeout"] / 1000) for ip in selected)
            )
            if self.stop.is_set():
                return
            with self.store.open(True) as db:
                for ip, (state, _) in zip(selected, results):
                    if state == "reply":
                        cfg["_seen"][ip].add(None)
                reachability.save(
                    db,
                    run,
                    [
                        (ip, *result)
                        for ip, result in zip(selected, results)
                        if (ip, None) not in self.deny
                    ],
                )
                db.execute("UPDATE runs SET done=done+? WHERE id=?", (len(batch), run))
            if start + width < len(ips):
                await asyncio.sleep(len(batch) / 32)

    async def _scan(self, run, cfg, pairs, known):
        cfg["_allowed_ports"] = scope.ports(cfg["ports"])
        cfg["_blocked"] = lambda pair: pair in self.deny or (pair[0], None) in self.deny
        if cfg["_ping_ips"]:
            await self._pings(run, cfg)
            if self.stop.is_set():
                return
            with self.store.open(True) as db:
                r = db.execute(
                    "SELECT pings,replies,ping_errors FROM runs WHERE id=?", (run,)
                ).fetchone()
                sent = r["pings"] - r["ping_errors"]
                if sent:
                    scan_log(db, run, f"Ping replies: {r['replies']:,} of {sent:,} usable checks.")
                if r["ping_errors"]:
                    scan_log(
                        db,
                        run,
                        f"Ping unavailable for {r['ping_errors']:,} addresses. "
                        + (
                            reachability.diagnosis()["message"]
                            if not sent
                            else "Check ICMP permissions or routing."
                        ),
                        "warning",
                    )
        tasks = iter(pairs)
        batch = []
        last_save = time.monotonic()
        next_start = last_save
        done = 0
        processed = 0
        next_progress = 25

        def flush():
            nonlocal last_save, done, processed, next_progress
            with self.store.open(True) as db:
                added = hits = 0
                for ip, port, result in batch:
                    if (ip, port) in self.deny or (ip, None) in self.deny:
                        continue
                    hits += bool(result)
                    if result:
                        cfg["_seen"][ip].add(port)
                    if result or (ip, port) in known:
                        added += record(db, ip, port, result, run, cfg["misses"])
                db.execute(
                    "UPDATE runs SET done=done+?,hits=hits+?,added=added+? WHERE id=?",
                    (done, hits, added, run),
                )
                processed += done
                if done and processed * 100 >= next_progress * len(pairs):
                    current = db.execute("SELECT hits,added FROM runs WHERE id=?", (run,)).fetchone()
                    scan_log(
                        db,
                        run,
                        f"Web checks: {processed:,} of {len(pairs):,}. "
                        f"Responses: {current['hits']:,}. New entries: {current['added']:,}.",
                    )
                    next_progress = (processed * 4 // len(pairs) + 1) * 25
            done = 0
            batch.clear()
            last_save = time.monotonic()

        async def work():
            nonlocal next_start, done
            for ip, port in tasks:
                if self.stop.is_set():
                    break
                due = max(time.monotonic(), next_start)
                next_start = due + 1 / 48
                await asyncio.sleep(max(0, due - time.monotonic()))
                if self.stop.is_set():
                    break
                if (ip, port) not in self.deny and (ip, None) not in self.deny:
                    hit = await probe.check(ip, port, cfg, known.get((ip, port)))
                    if self.stop.is_set() and not hit:
                        break
                    batch.append((ip, port, hit))
                done += 1
                if time.monotonic() - last_save >= 2:
                    flush()

        await asyncio.gather(*(work() for _ in range(cfg["workers"])))
        flush()
