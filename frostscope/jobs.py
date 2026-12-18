"""One active job, cancellable from the UI. Incomplete batches never imply outages."""

import asyncio
import logging
import threading
import time

from . import probe, scope, services
from .store import get, now, put, record, rows, settings


class Jobs:
    def __init__(self, store):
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
        return get(db, "last_full", 0) + cfg["interval"] * 60

    def schedule(self):
        def tick():
            while True:
                time.sleep(5)
                try:
                    if self.active:
                        continue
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
                if mode == "services" and not services.plan(db, cfg):
                    raise ValueError("Enable Services and add a known device in Settings first.")
                if mode != "services" and not pairs:
                    raise ValueError("All selected addresses are excluded.")
                self.deny = scope.blocked(cfg["exclude"])
                plan = target or cfg
                if mode == "services":
                    plan = dict(
                        ranges="Known devices in scope",
                        ports=", ".join(
                            f"{services.PROTOCOLS[k]} {cfg[k]}" for k in services.PROTOCOLS if cfg[k]
                        ),
                    )
                known = {
                    (s["ip"], s["port"]): s["url"].split(":")[0]
                    for s in rows(db, "SELECT ip,port,url FROM sites")
                }
                # Refresh known URLs first.
                pairs.sort(key=lambda p: p not in known)
                run = db.execute(
                    """INSERT INTO runs(mode,started,state,ranges,ports,total)
                                  VALUES(?,?,'running',?,?,?)""",
                    (mode, now(), plan["ranges"], plan["ports"], len(pairs)),
                ).lastrowid
                if mode in ("scheduled", "full"):
                    put(db, "last_full", now())
            self.stop.clear()
            self.active = run
            self.worker = threading.Thread(target=self._run, args=(run, cfg, pairs, known), daemon=True)
            self.worker.start()
            return run

    def _run(self, run, cfg, pairs, known):
        state = "completed"
        reason = ""
        try:
            asyncio.run(self._scan(run, cfg, pairs, known))
            if cfg["_services"] and not self.stop.is_set():
                asyncio.run(self._services(run, cfg))
            if self.stop.is_set():
                state = "cancelled"
        except Exception:
            logging.exception("Job failed")
            state, reason = "failed", "Scan interrupted. Check the service log."
        finally:
            with self.lock:
                with self.store.open(True) as db:
                    db.execute(
                        "UPDATE runs SET state=?,ended=?,message=? WHERE id=?",
                        (state, now(), reason, run),
                    )
                self.active = None

    async def _services(self, run, cfg):
        with self.store.open(True) as db:
            items = services.plan(db, cfg)
            db.execute("UPDATE runs SET total=total+? WHERE id=?", (len(items), run))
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
                for item, result in zip(selected, results):
                    if not cfg["_blocked"]((item[0], item[2])):
                        services.save(db, run, item, result)
                db.execute("UPDATE runs SET done=done+? WHERE id=?", (len(batch), run))
            await asyncio.sleep(len(batch) / 32)

    async def _scan(self, run, cfg, pairs, known):
        cfg["_allowed_ports"] = scope.ports(cfg["ports"])
        cfg["_blocked"] = lambda pair: pair in self.deny or (pair[0], None) in self.deny
        tasks = iter(pairs)
        batch = []
        last_save = time.monotonic()
        next_start = last_save
        done = 0

        def flush():
            nonlocal last_save, done
            with self.store.open(True) as db:
                added = hits = 0
                for ip, port, result in batch:
                    if (ip, port) in self.deny or (ip, None) in self.deny:
                        continue
                    hits += bool(result)
                    if result or (ip, port) in known:
                        added += record(db, ip, port, result, run, cfg["misses"])
                db.execute(
                    "UPDATE runs SET done=done+?,hits=hits+?,added=added+? WHERE id=?",
                    (done, hits, added, run),
                )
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
