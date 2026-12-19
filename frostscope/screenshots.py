"""Render previously verified local pages through a networkless Chromium worker."""

import base64
import http.client
import json
import re
import socket
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from . import probe, scope
from .store import app_log, now, settings

SOCKET = Path("/run/frostscope/browser.sock")
MIB = 1024 * 1024
MAX_FILE = 3 * MIB
PNG = b"\x89PNG\r\n\x1a\n"
ASSET = re.compile(
    r"/[a-zA-Z0-9/@_~.,+-]+\.(?:css|js|mjs|svg|png|jpg|jpeg|gif|ico|webp|avif|woff2?|ttf|otf|json|wasm)$",
    re.I,
)
UNSAFE = re.compile(
    r"(?:^|[/_.-])(?:delete|remove|reset|reboot|shutdown|logout|restart|erase|update|apply|toggle|disable|enable|password|credentials|token|backup|secret|api|admin-api)(?:[/_.-]|$)",
    re.I,
)
TYPES = {"document", "script", "stylesheet", "font", "image", "fetch", "xhr"}


def destination(site, cfg):
    """Take only a saved, checked landing page. Do not accept a URL from the API."""
    if (
        not cfg["previews"]
        or cfg["screenshot_mode"] == "off"
        or site["state"] == "historical"
        or site["ip"] not in scope.ips(cfg["ranges"])
        or site["port"] not in scope.ports(cfg["ports"])
    ):
        return None
    denied = scope.blocked(cfg["exclude"])
    if (site["ip"], None) in denied or (site["ip"], site["port"]) in denied:
        return None
    url = site["landing"] or site["url"]
    u = urlsplit(url)
    if (
        u.hostname != site["ip"]
        or u.scheme not in ("http", "https")
        or u.username is not None
        or u.password is not None
        or u.fragment
    ):
        return None
    port = u.port or (443 if u.scheme == "https" else 80)
    if (site["ip"], port) in denied or port not in scope.ports(cfg["ports"]):
        return None
    path = u.path or "/"
    if url != probe.origin(site["ip"], port, u.scheme) + path or not probe.destination(
        url, url, site["ip"], port, cfg
    ):
        return None
    return url


def resource(root, url, kind):
    if (
        kind not in TYPES
        or not isinstance(url, str)
        or len(url) > 2048
        or not url.isascii()
        or re.search(r"[\x00-\x20\\#\x7f]", url)
    ):
        return False
    if kind == "document":
        return url == root
    url, base = urlsplit(url), urlsplit(root)
    return (
        url.scheme == base.scheme
        and url.netloc == base.netloc
        and ASSET.fullmatch(url.path) is not None
        and not UNSAFE.search(url.path)
        and not url.path.startswith("//")
        and ".." not in url.path
        and "//" not in url.path
        and re.fullmatch(r"[\w=.,+&-]{0,256}", url.query, re.ASCII) is not None
        and not re.search(r"(?i)token|key=|pass|secret|auth|session|action", url.query)
    )


def fetch(url, kind, timeout):
    """Anonymous GET. No inherited cookies, redirects, proxy, auth or client headers."""
    u = urlsplit(url)
    host = str(scope.private(u.hostname))
    conn = (
        http.client.HTTPSConnection(host, u.port, timeout=timeout, context=probe.TLS)
        if u.scheme == "https"
        else http.client.HTTPConnection(host, u.port, timeout=timeout)
    )
    try:
        conn.request(
            "GET",
            (u.path or "/") + ("?" + u.query if u.query else ""),
            headers={
                "User-Agent": "Mozilla/5.0 FrostScope-Preview",
                "Accept": "*/*",
                "Accept-Encoding": "identity",
                "Connection": "close",
            },
        )
        res = conn.getresponse()
        mime = res.getheader("Content-Type", "application/octet-stream").split(";")[0].strip().lower()
        if (
            res.status != 200
            or res.getheader("Content-Disposition")
            or not re.fullmatch(r"[\w.+-]+/[\w.+-]+", mime)
        ):
            return None
        if (kind == "document") != (mime in ("text/html", "application/xhtml+xml")):
            return None
        data = res.read(MAX_FILE + 1)
        if not data or len(data) > MAX_FILE:
            return None
        return mime, data
    finally:
        conn.close()


def render(url, permitted):
    """One bounded transaction. The untrusted page can only request local assets."""
    end = time.monotonic() + 32
    total = 0
    main = False
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(2)
        sock.connect(str(SOCKET))
        with sock.makefile("rb") as reader:

            def send(obj):
                sock.sendall(json.dumps(obj, separators=(",", ":")).encode() + b"\n")

            send({"url": url})
            for _ in range(92):
                remaining = end - time.monotonic()
                if remaining <= 0 or not permitted():
                    raise ValueError("Preview cancelled.")
                sock.settimeout(remaining)
                line = reader.readline(4 * MIB + 256)
                if not line or not line.endswith(b"\n"):
                    break
                msg = json.loads(line)
                if "image" in msg and main:
                    png = base64.b64decode(msg["image"], validate=True)
                    if (
                        png.startswith(PNG)
                        and 80 < len(png) <= MAX_FILE
                        and png[16:24] == b"\0\0\x05\0\0\0\x03 "
                        and png.endswith(b"IEND\xaeB\x60\x82")
                    ):
                        return png
                    break
                if "error" in msg:
                    break
                kind, target = msg.get("kind"), msg.get("get")
                reply = {"id": msg.get("id")}
                first = kind == "document"
                if first != main and total < 15 * MIB and resource(url, target, kind) and permitted():
                    try:
                        data = fetch(target, kind, max(0.1, min(3, end - time.monotonic())))
                    except (http.client.HTTPException, OSError, ValueError):
                        data = None
                    if data:
                        mime, raw = data
                        total += len(raw)
                        main = True
                        reply.update(mime=mime, data=base64.b64encode(raw).decode())
                if first and "data" not in reply:
                    break
                send(reply)
    raise ValueError("Page did not render.")


class Screenshots:
    def __init__(self, store):
        self.store = store
        self.lock = threading.Lock()
        self.busy = None
        self.generation = 0

    def available(self):
        return hasattr(socket, "AF_UNIX") and SOCKET.is_socket()

    def invalidate(self):
        self.generation += 1

    def state(self, db, sid, start=False, force=False, block=None):
        cfg = settings(db)
        site = db.execute("SELECT * FROM sites WHERE id=?", (sid,)).fetchone()
        if not site:
            raise ValueError("Unknown website.")
        url = destination(site, cfg)
        if block is not None:
            if type(block) is not bool or not url:
                raise ValueError("Invalid preview setting.")
            self.invalidate()
            db.execute("DELETE FROM screenshots WHERE site=?", (sid,))
            if block:
                db.execute("INSERT INTO screenshots(site,url,blocked) VALUES(?,?,1)", (sid, url))
        saved = db.execute(
            "SELECT url,captured,attempt,blocked,error FROM screenshots WHERE site=?", (sid,)
        ).fetchone()
        blocked = bool(saved and saved["blocked"])
        valid = saved and url and saved["url"] == url and not blocked
        ts = saved["captured"] if valid else None
        error = saved["error"] if valid else ""
        hours = cfg["screenshot_hours"]
        due = not ts or (hours and now() - ts >= hours * 3600)
        eligible = bool(
            url
            and not blocked
            and self.available()
            and site["state"] == "online"
            and 200 <= (site["landing_code"] or site["code"] or 0) < 300
        )
        wait = bool(valid and saved["attempt"] and now() - saved["attempt"] < (10 if force else 120))
        if start and eligible and (force or due and (ts or cfg["screenshot_mode"] == "hover")):
            if self.busy is None and not wait and self.lock.acquire(False):
                try:
                    self.busy = sid
                    threading.Thread(
                        target=self._run, args=(sid, url, self.generation), daemon=True
                    ).start()
                except Exception:
                    self.busy = None
                    self.lock.release()
                    raise
            elif self.busy != sid and (force or not ts):
                error = (
                    "Browser busy. Try again shortly."
                    if self.busy
                    else "Wait briefly before trying again."
                )
        return dict(
            captured=ts,
            error=error,
            busy=self.busy == sid,
            blocked=blocked,
            eligible=eligible,
            allowed=bool(url),
            excerpt=site["preview"] if cfg["previews"] else "",
        )

    def _run(self, sid, url, generation):
        def permitted():
            return self.generation == generation

        try:
            try:
                png = render(url, permitted)
            except Exception:
                png = None
            with self.store.open(True) as db:
                row = db.execute("SELECT * FROM sites WHERE id=?", (sid,)).fetchone()
                if not permitted() or not row or url != destination(row, settings(db)):
                    return
                db.execute("DELETE FROM screenshots WHERE site=? AND url!=?", (sid, url))
                stamp = now()
                if png:
                    db.execute(
                        """INSERT OR REPLACE INTO screenshots(site,url,captured,attempt,image)
                        VALUES(?,?,?,?,?)""",
                        (sid, url, stamp, stamp, png),
                    )
                    size = db.execute("SELECT sum(length(image)) FROM screenshots").fetchone()[0]
                    if size > 96 * MIB:
                        for r in db.execute(
                            "SELECT site,length(image) AS size FROM screenshots WHERE image IS NOT NULL ORDER BY captured,site"
                        ):
                            if r["site"] != sid:
                                db.execute("DELETE FROM screenshots WHERE site=?", (r["site"],))
                                size -= r["size"]
                                if size <= 96 * MIB:
                                    break
                else:
                    db.execute(
                        """INSERT INTO screenshots(site,url,attempt,error) VALUES(?,?,?,?)
                        ON CONFLICT(site) DO UPDATE SET error=excluded.error,attempt=excluded.attempt""",
                        (sid, url, stamp, "Capture unavailable. Showing the last available preview."),
                    )
                    app_log(db, f"Screenshot unavailable for website #{sid}.", "warning")
        finally:
            self.busy = None
            self.lock.release()

    def schedule(self):
        def refresh():
            while True:
                time.sleep(45)
                try:
                    if self.busy or not self.available():
                        continue
                    with self.store.open() as db:
                        cfg = settings(db)
                        if (
                            not cfg["previews"]
                            or not cfg["screenshot_hours"]
                            or cfg["screenshot_mode"] == "off"
                        ):
                            continue
                        candidates = db.execute(
                            """SELECT p.site FROM screenshots p JOIN sites s ON p.site=s.id
                            WHERE p.blocked=0 AND s.state='online' AND p.captured IS NOT NULL
                            AND p.attempt<? AND p.captured<? ORDER BY p.attempt""",
                            (now() - 1800, now() - cfg["screenshot_hours"] * 3600),
                        ).fetchall()
                        for row in candidates:
                            if self.state(db, row["site"], start=True)["busy"]:
                                break
                except Exception:
                    continue

        threading.Thread(target=refresh, daemon=True).start()
