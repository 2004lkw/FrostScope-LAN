"""Optional Pi-hole v6 sync. Only live DNS host and alias records enter the merge."""

import hashlib
import hmac
import http.client
import json
import secrets
import ssl
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from urllib.parse import urlsplit

from . import dns_records as records
from .dns_records import parse
from .pihole_servers import ServerList, candidate, nodes, public
from .store import app_log, event, get, now, put, rows

KEYS = ("hosts", "cnameRecords")


class Issue(Exception):
    pass


class API:
    def __init__(self, node):
        self.u = urlsplit(node["address"])
        self.readonly = node.get("readonly", False)
        self.secret = node.get("password", "") if node.get("auth") == "password" else ""
        self.pin = node.get("fingerprint", "")
        self.sid = None

    def call(self, method, path, body=None):
        if method == "PATCH" and self.readonly:
            raise Issue("Server is write-protected.")
        u = self.u
        conn = http.client.HTTPConnection(u.hostname, u.port, timeout=5)
        try:
            if u.scheme == "https":
                ctx = ssl.create_default_context()
                if self.pin:
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                conn = http.client.HTTPSConnection(u.hostname, u.port, timeout=5, context=ctx)
                conn.connect()
                if self.pin and not hmac.compare_digest(
                    hashlib.sha256(conn.sock.getpeercert(True)).hexdigest(), self.pin
                ):
                    raise Issue("TLS fingerprint mismatch. Verify the server before reconnecting.")
            headers = {
                "Content-Type": "application/json",
                "Accept": "application/json",
                "Connection": "close",
            }
            if self.sid:
                headers["X-FTL-SID"] = self.sid
            conn.request(
                method,
                "/api/" + path,
                body=json.dumps(body) if body is not None else None,
                headers=headers,
            )
            res = conn.getresponse()
            if res.status not in (200, 201, 204):
                if res.status in (401, 403):
                    if not self.secret:
                        raise Issue(
                            "This Pi-hole denied anonymous access. Check its API permissions or use Password."
                        )
                    if method == "PATCH":
                        raise Issue(
                            "Pi-hole denied the write. Check configuration permissions for this password."
                        )
                    raise Issue("Pi-hole denied access. Check the password and API permissions.")
                raise Issue(f"Pi-hole returned HTTP {res.status}. Check the v6 API and DNS settings.")
            raw = res.read(4194305)
            if len(raw) > 4194304:
                raise Issue("API response is too large.")
            return json.loads(raw) if raw else {}
        except ssl.SSLCertVerificationError:
            raise Issue(
                "Untrusted API certificate. Edit the server and enter its verified SHA-256 fingerprint."
            ) from None
        except (OSError, http.client.HTTPException):
            raise Issue(
                "No response. Check that the server is online and the API is reachable."
            ) from None
        finally:
            conn.close()

    def __enter__(self):
        if self.secret:
            session = self.call("POST", "auth", {"password": self.secret}).get("session", {})
            if not session.get("valid") or not session.get("sid"):
                raise Issue("Pi-hole authentication failed.")
            self.sid = session["sid"]
        return self

    def __exit__(self, *exc):
        if self.sid:
            with suppress(Exception):
                self.call("DELETE", "auth")
            self.sid = None

    def read(self):
        dns = self.call("GET", "config/dns")["config"]["dns"]
        for k in KEYS:
            if not isinstance(dns.get(k), list) or not all(isinstance(s, str) for s in dns[k]):
                raise Issue("Missing DNS fields. Expected Pi-hole v6.")
        return {k: dns[k] for k in KEYS}

    def add(self, old, delta):
        # Abort rather than replace records changed since the backup.
        if self.read() != old:
            raise Issue("Records changed during comparison. Refresh before merging.")
        fields = {k: old[k] + delta[k] for k in KEYS if delta[k]}
        self.call("PATCH", "config", {"config": {"dns": fields}})

    def replace(self, old, updated):
        if self.read() != old:
            raise Issue("Records changed since review. Refresh and review again.")
        fields = {key: updated[key] for key in KEYS if old[key] != updated[key]}
        if fields:
            self.call("PATCH", "config", {"config": {"dns": fields}})


def merge(live):
    """Compare semantic keys, case-insensitively. Never pick a winner on conflict."""
    tables = {id: parse(dns) for id, dns in live.items()}
    combined = defaultdict(set)
    for table in tables.values():
        for pair, values in table.items():
            combined[pair].update(values)
    conflicts = []
    additions = {id: {k: [] for k in KEYS} for id in tables}
    for name in sorted({a for a, _ in combined}):
        keys = [(name, k) for k in ("A", "AAAA", "CNAME") if (name, k) in combined]
        if any(len(combined[k]) > 1 for k in keys) or ((name, "CNAME") in keys and len(keys) > 1):
            conflicts.append(
                {
                    "name": name,
                    "values": [
                        {"address": addr, "value": kind + " " + val}
                        for addr, t in tables.items()
                        for _, kind in keys
                        for val in sorted(t.get((name, kind), ()))
                    ],
                }
            )
            continue
        for pair in keys:
            value = next(iter(combined[pair]))
            for addr, t in tables.items():
                if pair in t:
                    continue
                if pair[1] == "CNAME":
                    additions[addr]["cnameRecords"].append(f"{name},{value}")
                else:
                    additions[addr]["hosts"].append(f"{value} {name}")
    return additions, conflicts


def fetch(node):
    try:
        with API(node) as client:
            records = client.read()
            parse(records)
        return records, ""
    except Issue as e:
        return None, str(e)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError):
        return None, "Unsupported DNS entry or API response. Server skipped."


def save(db, node, records, reason):
    return db.execute(
        "INSERT INTO dns_snapshots(node,address,ts,records,reason) VALUES(?,?,?,?,?)",
        (node["node"], node["address"], now(), json.dumps(records), reason),
    ).lastrowid


class Plugin:
    def __init__(self, store):
        self.store = store
        self.lock = threading.Lock()
        self.servers = ServerList(store.path.parent)
        self.reviewed = None

    def configured(self):
        saved = self.servers.read()
        if saved is not None:
            return saved
        legacy = nodes()
        return legacy, "stack" if legacy else "empty"

    def view(self, db):
        result = get(db, "dns_result", {})
        try:
            servers, result["revision"] = self.configured()
            result["nodes"] = [public(n) for n in servers]
        except (ValueError, OSError) as e:
            result["nodes"] = []
            result["error"] = (
                str(e) if isinstance(e, ValueError) else "Cannot read the Pi-hole server file."
            )
        result["busy"] = self.lock.locked()
        result["backups"] = rows(
            db, "SELECT id,node,address,ts,reason FROM dns_snapshots ORDER BY id DESC LIMIT 160"
        )
        records.populate(db, result)
        return result

    def reserve(self):
        if not self.lock.acquire(False):
            raise ValueError("Wait for the current Pi-hole operation to finish.")

    def manage(self, data):
        """The route reserves the plugin while checking that it is enabled."""
        try:
            action = data.get("action")
            if action not in ("save", "remove", "test"):
                raise ValueError("Choose a server action.")
            servers, revision = self.configured()
            if data.get("revision") != revision:
                raise ValueError("The server list changed. Reload Pi-hole Sync before continuing.")
            node = candidate(servers, data)
            if action == "test":
                records, error = fetch(node)
                with self.store.open(True) as db:
                    if error:
                        app_log(db, "Pi-hole connection test failed.", "warning")
                    else:
                        app_log(db, "Pi-hole connection test passed.")
                if error:
                    raise ValueError(error)
                return {"count": sum(map(len, records.values()))}
            updated = [n for n in servers if n["slot"] != node["slot"]]
            if action == "save":
                updated.append(node)
                updated.sort(key=lambda n: n["slot"])
            with self.store.open(True) as db:
                self.reviewed = None
                self.servers.write(updated)
                put(db, "dns_result", {})
                app_log(db, "Pi-hole server removed." if action == "remove" else "Pi-hole server saved.")
            return {"ok": True}
        finally:
            self.lock.release()

    def review(self, db, data):
        self.reserve()
        try:
            self.reviewed = None
            view = self.view(db)
            if not view.get("revision") or view["revision"] != data.get("revision"):
                raise ValueError("Server list changed. Refresh before reviewing.")
            changes = records.plans(view, data)
            for plan in changes:
                if plan["online"]:
                    records.modify(self._snapshot(db, plan["backup"]), plan["ops"])
            token = secrets.token_urlsafe(32)
            sources = (
                {n["address"]: n["last"]["id"] for n in view["nodes"] if n["online"]}
                if data["mode"] == "sync"
                else {}
            )
            self.reviewed = (token, time.monotonic() + 300, view["revision"], changes, sources)
            return {"token": token, "plans": changes}
        finally:
            self.lock.release()

    @staticmethod
    def _snapshot(db, sid):
        row = db.execute("SELECT records FROM dns_snapshots WHERE id=?", (sid,)).fetchone()
        if not row:
            raise ValueError("Missing backup. Refresh records and review again.")
        return json.loads(row["records"])

    def start(self, data):
        self.reserve()
        try:
            servers, current = self.configured()
            if data.get("revision") != current:
                raise ValueError("The server list changed. Reload Pi-hole Sync before continuing.")
            if not servers:
                raise ValueError("Add a server in Pi-hole Sync first.")
            plans = []
            sources = {}
            if data["action"] == "commit":
                if (
                    not self.reviewed
                    or self.reviewed[0] != data.get("token")
                    or time.monotonic() > self.reviewed[1]
                    or self.reviewed[2] != current
                ):
                    raise ValueError("This review expired. Review the changes again.")
                plans, sources = self.reviewed[3:]
            elif data["action"] != "refresh":
                raise ValueError("Review changes before committing.")
            self.reviewed = None
            threading.Thread(target=self._job, args=(servers, plans, sources), daemon=True).start()
        except Exception:
            self.lock.release()
            raise

    def _queue(self, db, plan):
        """Persist intent before any API writes, including offline deletions."""
        addr = plan["address"]
        ops = plan["ops"]
        if plan["retry"]:
            db.execute("UPDATE dns_changes SET state='superseded' WHERE id=?", (plan["retry"],))
        for op in ops:
            if op["action"] == "delete":
                db.execute("INSERT OR IGNORE INTO dns_holds VALUES(?,?,?,?)", (addr, *records.key(op)))
        plan["id"] = db.execute(
            """INSERT INTO dns_changes(ts,address,node,ops,state,message)
            VALUES(?,?,?,?,'pending',?)""",
            (
                now(),
                addr,
                plan["node"],
                json.dumps(ops),
                "Unverified. Refresh and review before retrying.",
            ),
        ).lastrowid

    def _apply(self, node, plan, old, stat, source_changed):
        if node.get("readonly") or node["address"] != plan["address"]:
            raise Issue("Server is write-protected or changed.")
        if not plan["online"] or old is None:
            raise Issue("Offline during review or commit. Refresh, then review the pending change.")
        with self.store.open() as db:
            if source_changed or old != self._snapshot(db, plan["backup"]):
                raise Issue("Records changed since review. Refresh and review again.")
        updated = records.modify(old, plan["ops"])
        if updated != old:
            with API(node) as client:
                client.replace(old, updated)
            # FTL may restart. Repeat only the verification reads, never a write.
            for delay in (2, 2, 4, 6):
                time.sleep(delay)
                data, error = fetch(node)
                if data is not None and parse(data) == parse(updated):
                    updated = data
                    break
            else:
                raise Issue("Write not verified. Refresh before retrying. " + error)
        with self.store.open(True) as db:
            sid = save(db, node, updated, "After commit")
            db.execute(
                "UPDATE dns_changes SET state='verified',message=?,after_id=? WHERE id=?",
                ("Verified" if plan["ops"] else "Already matched", sid, plan["id"]),
            )
            for op in plan["ops"]:
                if op["action"] == "add":
                    db.execute(
                        "DELETE FROM dns_holds WHERE address=? AND name=? AND kind=? AND value=?",
                        (node["address"], *records.key(op)),
                    )
        stat.update(backup=sid, count=len(records.triples(updated)), verified=len(plan["ops"]))
        return updated

    def _job(self, servers, plans, sources):
        try:
            label = "Pi-hole commit" if plans else "DNS comparison"
            with self.store.open(True) as db:
                app_log(db, f"{label} started for {len(servers)} servers.")
                for plan in plans:
                    self._queue(db, plan)
            with ThreadPoolExecutor(max_workers=4) as pool:
                reads = list(pool.map(fetch, servers))
            report = {
                "time": now(),
                "generation": secrets.token_hex(8),
                "applied": bool(plans),
                "results": {},
            }
            live = {}
            targets = {p["address"]: p for p in plans}
            with self.store.open(True) as db:
                for node, (dns, error) in zip(servers, reads):
                    addr = node["address"]
                    stat = report["results"][addr] = {"error": error}
                    if dns is None:
                        continue
                    live[addr] = dns
                    stat["backup"] = save(
                        db, node, dns, "Before commit" if addr in targets else "Download"
                    )
                    stat["count"] = len(records.triples(dns))
                    if addr in targets:
                        db.execute(
                            "UPDATE dns_changes SET before_id=? WHERE id=?",
                            (stat["backup"], targets[addr]["id"]),
                        )
                source_changed = any(
                    live.get(a) != self._snapshot(db, sid) for a, sid in sources.items()
                )
            for node in servers:
                addr = node["address"]
                if addr not in targets:
                    continue
                stat = report["results"][addr]
                plan = targets[addr]
                try:
                    live[addr] = self._apply(node, plan, live.get(addr), stat, source_changed)
                except Issue as exc:
                    stat["error"] = str(exc)
                except Exception:
                    stat["error"] = "Change unverified. Refresh and compare before retrying."
                if stat["error"]:
                    with self.store.open(True) as db:
                        db.execute(
                            "UPDATE dns_changes SET message=? WHERE id=?", (stat["error"], plan["id"])
                        )
            _, report["conflicts"] = merge(live)
            verified = sum(s.get("verified", 0) for s in report["results"].values())
            errors = sum(bool(s["error"]) for s in report["results"].values())
            summary = (
                f"{len(live)} of {len(servers)} read · {verified} changes verified · "
                f"{len(report['conflicts'])} conflicts · {errors} errors"
            )
            with self.store.open(True) as db:
                put(db, "dns_result", report)
                event(db, None, label, summary)
                app_log(
                    db,
                    f"{label} finished. {summary}",
                    "warning" if errors or report["conflicts"] else "info",
                )
        except Exception:
            with self.store.open(True) as db:
                app_log(db, "Pi-hole operation interrupted. Review backups before retrying.", "error")
                put(
                    db,
                    "dns_result",
                    {"error": "DNS job interrupted. Review backups and compare before retrying."},
                )
        finally:
            self.lock.release()
