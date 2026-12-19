"""Optional Pi-hole v6 sync. Only live DNS host and alias records enter the merge."""

import hashlib
import hmac
import http.client
import ipaddress
import json
import re
import ssl
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from urllib.parse import urlsplit

from .pihole_servers import ServerList, candidate, nodes, public
from .store import app_log, event, get, now, put, rows

KEYS = ("hosts", "cnameRecords")


class Issue(Exception):
    pass


class API:
    def __init__(self, node):
        self.u = urlsplit(node["address"])
        self.secret = node.get("password", "") if node.get("auth") == "password" else ""
        self.pin = node.get("fingerprint", "")
        self.sid = None

    def call(self, method, path, body=None):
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
        for n in result.get("nodes", []):
            snap = db.execute(
                "SELECT id,ts FROM dns_snapshots WHERE address=? ORDER BY id DESC LIMIT 1",
                (n["address"],),
            ).fetchone()
            if snap:
                n["last"] = dict(snap)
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
                self.servers.write(updated)
                put(db, "dns_result", {})
                app_log(db, "Pi-hole server removed." if action == "remove" else "Pi-hole server saved.")
            return {"ok": True}
        finally:
            self.lock.release()

    def start(self, apply, revision=None):
        self.reserve()
        try:
            servers, current = self.configured()
            if revision is not None and revision != current:
                raise ValueError("The server list changed. Reload Pi-hole Sync before continuing.")
            if not servers:
                raise ValueError("Add a server in Pi-hole Sync first.")
            if apply and len(servers) < 2:
                raise ValueError("Sync requires at least two Pi-hole servers.")
            threading.Thread(target=self._job, args=(servers, apply), daemon=True).start()
        except Exception:
            self.lock.release()
            raise

    def _job(self, servers, apply):
        try:
            label = "Pi-hole Sync" if apply else "DNS comparison"
            with self.store.open(True) as db:
                app_log(db, f"{label} started for {len(servers)} servers.")
            with ThreadPoolExecutor(max_workers=4) as pool:
                reads = list(pool.map(fetch, servers))
            live = {}
            report = {"time": now(), "applied": apply, "results": {}}
            with self.store.open(True) as db:
                for n, (records, error) in zip(servers, reads):
                    addr = n["address"]
                    stat = report["results"][addr] = {"error": error}
                    if records is not None:
                        live[addr] = records
                        stat["backup"] = save(db, n, records, "Before sync" if apply else "Download")
                        stat["count"] = sum(len(x) for x in records.values())
            delta, report["conflicts"] = merge(live)
            for n in servers:
                a = n["address"]
                if a not in live:
                    continue
                info = report["results"][a]
                info["additions"] = delta[a]
                amount = sum(map(len, delta[a].values()))
                if not apply or not amount:
                    continue
                try:
                    with API(n) as client:
                        client.add(live[a], delta[a])
                    # Pi-hole can restart FTL shortly after a successful configuration
                    # change. Wait for a fresh read before moving to the next server.
                    # Do not replay a write when its outcome is uncertain.
                    for delay in (2, 2, 4, 6):
                        time.sleep(delay)
                        data, error = fetch(n)
                        if data is not None and all(
                            set(live[a][k] + delta[a][k]) <= set(data[k]) for k in KEYS
                        ):
                            break
                    else:
                        raise Issue("Write not verified. Compare before retrying. " + error)
                    with self.store.open(True) as db:
                        save(db, n, data, "After sync")
                    info["added"] = amount
                    info["count"] = sum(len(x) for x in data.values())
                except Issue as e:
                    info["error"] = str(e)
                except Exception:
                    info["error"] = "Write unverified. Refresh and compare before retrying."
            with self.store.open(True) as db:
                put(db, "dns_result", report)
                added = sum(s.get("added", 0) for s in report["results"].values())
                errors = sum(bool(s.get("error")) for s in report["results"].values())
                summary = (
                    f"{len(live)} of {len(servers)} read · {added} additions verified · "
                    f"{len(report['conflicts'])} conflicts"
                )
                event(db, None, label, summary)
                level = "warning" if errors or report["conflicts"] else "info"
                app_log(db, f"{label} finished. {summary} · {errors} errors", level)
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
