"""Render previously verified local pages through a networkless Chromium worker."""

import base64
import http.client
import json
import re
import socket
import ssl
import struct
import threading
import time
import zlib
from functools import cache
from pathlib import Path
from urllib.parse import urlsplit

from . import probe, scope
from .store import app_log, now, settings

SOCKET = Path("/run/frostscope/browser.sock")
MIB = 1024 * 1024
MAX_FILE = 3 * MIB
MAX_ASSET = 8 * MIB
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


class CaptureError(ValueError):
    """Safe diagnostic for the dashboard. Never include a URL or page content."""


class BrowserBusy(CaptureError):
    """The last Chromium instance may still be shutting down."""


@cache
def verified_tls():
    return ssl.create_default_context()


def upload_png(data):
    """Only accept bounded canvas pixels. Never store an original file or its metadata."""
    if len(data) < 4:
        raise ValueError("Missing screenshot.")
    width, height = struct.unpack(">HH", data[:4])
    size = width * height
    if not (
        1 <= width <= 1600 and 1 <= height <= 1600 and size <= 1_024_000 and len(data) == 4 + 4 * size
    ):
        raise ValueError("Invalid screenshot size.")
    rgb = bytearray(3 * size)
    for i in range(3):
        rgb[i::3] = data[4 + i :: 4]
    stride = width * 3
    raw = b"".join(b"\0" + rgb[i : i + stride] for i in range(0, len(rgb), stride))

    def chunk(name, value):
        return struct.pack(">I", len(value)) + name + value + struct.pack(">I", zlib.crc32(name + value))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return PNG + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 3)) + chunk(b"IEND", b"")


def blank_image(png):
    """Check for a single solid color, including captures from the older Chromium image."""
    width, height, depth, mode, compression, filters, interlace = struct.unpack(">IIBBBBB", png[16:29])
    if (
        (width, height) != (1280, 800)
        or depth != 8
        or mode not in (2, 6)
        or compression
        or filters
        or interlace
    ):
        raise ValueError("Unexpected screenshot format.")
    channels = 3 if mode == 2 else 4
    stride = 1 + width * channels
    packed = bytearray()
    offset = 8
    while offset + 12 <= len(png):
        n = int.from_bytes(png[offset : offset + 4], "big")
        if png[offset + 4 : offset + 8] == b"IDAT":
            packed.extend(png[offset + 8 : offset + 8 + n])
        offset += n + 12
    stream = zlib.decompressobj()
    raw = stream.decompress(packed, stride * height + 1)
    if len(raw) != stride * height or not stream.eof:
        raise ValueError("Incomplete screenshot.")
    # A constant-color PNG has just one possible row per filter. The first
    # scanline has no previous row, so its Up and Paeth predictions differ.
    pixel = raw[1 : 1 + channels]
    full = pixel * width
    sub = pixel + bytes(len(full) - channels)
    half = bytes((v + 1) // 2 for v in pixel)
    first = [full, sub, full, pixel + half * (width - 1), sub]
    rest = [full, sub, bytes(len(full)), half + bytes(len(full) - channels), bytes(len(full))]
    for pos in range(0, len(raw), stride):
        kind = raw[pos]
        if kind > 4:
            raise ValueError("Invalid screenshot filter.")
        if raw[pos + 1 : pos + stride] != (rest if pos else first)[kind]:
            return False
    return True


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
    # Some appliances package jQuery under a directory named jquery_api.
    # Treat only that literal library directory as static. Nested API and
    # action paths still go through the normal checks.
    path = url.path
    if kind in ("stylesheet", "script") and path.lower().endswith((".css", ".js")):
        path = path.replace("/jquery_api/", "/jquery/")
    # Legacy login forms draw the password field and button using PNGs.
    # Permit these artwork names only in image directories with no arguments.
    if kind == "image" and not url.query:
        path = re.sub(
            r"/images/(?:(?:i|input)_password|loginBtn_enable)\.png$", "/images/icon.png", path
        )
    return (
        url.scheme == base.scheme
        and url.netloc == base.netloc
        and ASSET.fullmatch(url.path) is not None
        and not UNSAFE.search(path)
        and not url.path.startswith("//")
        and ".." not in url.path
        and "//" not in url.path
        and re.fullmatch(r"[\w=.,+&-]{0,256}", url.query, re.ASCII) is not None
        and not re.search(r"(?i)token|key=|pass|secret|auth|session|action", url.query)
    )


def fetch(url, kind, timeout, auto_trust=False):
    """Anonymous GET. No inherited cookies, redirects, proxy, auth or client headers."""
    u = urlsplit(url)
    host = str(scope.private(u.hostname))
    conn = (
        http.client.HTTPSConnection(
            host, u.port, timeout=timeout, context=probe.TLS if auto_trust else verified_tls()
        )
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
            or res.getheader("Content-Disposition", "").lower().split(";")[0].strip()
            not in ("", "inline")
            or not re.fullmatch(r"[\w.+-]+/[\w.+-]+", mime)
        ):
            return None
        if (kind == "document") != (mime in ("text/html", "application/xhtml+xml")):
            return None
        limit = MAX_ASSET if kind in ("script", "stylesheet") else MAX_FILE
        data = res.read(limit + 1)
        if not data or len(data) > limit:
            return None
        encoding = res.getheader("Content-Encoding", "identity").strip().lower()
        if encoding in ("gzip", "deflate"):
            stream = zlib.decompressobj(31 if encoding == "gzip" else 15)
            data = stream.decompress(data, limit + 1)
            if not data or len(data) > limit or not stream.eof or stream.unused_data:
                return None
        elif encoding != "identity":
            return None
        if mime in ("application/x-javascript", "application/octet-stream"):
            if kind == "script" and u.path.lower().endswith((".js", ".mjs")):
                mime = "application/javascript"
            elif kind == "stylesheet" and u.path.lower().endswith(".css"):
                mime = "text/css"
        return mime, data
    finally:
        conn.close()


def render(url, permitted, auto_trust=False):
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
                        if blank_image(png):
                            raise CaptureError(
                                "Chromium returned a blank page. The screenshot was not saved."
                            )
                        return png
                    break
                if msg.get("error") == "empty":
                    raise CaptureError(
                        "The page stayed blank or loading. Try again or save a screenshot."
                    )
                if msg.get("error") == "busy":
                    raise BrowserBusy("The screenshot browser is busy. Try again shortly.")
                if "error" in msg:
                    break
                kind, target = msg.get("kind"), msg.get("get")
                reply = {"id": msg.get("id")}
                first = kind == "document"
                if first != main and total < 24 * MIB and resource(url, target, kind) and permitted():
                    try:
                        data = fetch(target, kind, max(0.1, min(5, end - time.monotonic())), auto_trust)
                    except ssl.SSLCertVerificationError as exc:
                        raise CaptureError(
                            "Certificate verification failed. Check the certificate or enable "
                            "Auto-trust certificates in Settings → Workspace for trusted devices."
                        ) from exc
                    except (http.client.HTTPException, OSError, ValueError, zlib.error):
                        data = None
                    if data and total + len(data[1]) <= 24 * MIB:
                        mime, raw = data
                        total += len(raw)
                        main = True
                        reply.update(mime=mime, data=base64.b64encode(raw).decode())
                if first and "data" not in reply:
                    raise CaptureError("The saved page did not return HTML. Check the site again.")
                send(reply)
    raise ValueError("Page did not render.")


class Screenshots:
    def __init__(self, store):
        self.store = store
        self.lock = threading.Lock()
        self.busy = None
        self.generation = 0
        self.version = ""
        self.checked = 0

    def available(self):
        if not hasattr(socket, "AF_UNIX") or not SOCKET.is_socket():
            self.version = ""
            self.checked = 0
            return False
        if self.checked and time.monotonic() - self.checked < 10:
            return bool(self.version)
        version = ""
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.6)
                sock.connect(str(SOCKET))
                sock.sendall(b'{"ping":true}\n')
                with sock.makefile("rb") as reader:
                    reply = json.loads(reader.readline(256))
                if isinstance(reply, dict) and reply.get("ready") is True:
                    version = str(reply.get("version", "0.6.0"))
        except (OSError, ValueError):
            pass
        self.version = version
        self.checked = time.monotonic()
        return bool(version)

    def invalidate(self):
        self.generation += 1

    def save_uploaded(self, db, sid, png):
        site = db.execute("SELECT * FROM sites WHERE id=?", (sid,)).fetchone()
        url = destination(site, settings(db)) if site else None
        if (
            not url
            or db.execute("SELECT 1 FROM screenshots WHERE site=? AND blocked=1", (sid,)).fetchone()
        ):
            raise ValueError("Screenshots are disabled for this site.")
        if self.busy == sid:
            self.invalidate()
        self._save(db, sid, url, png, "upload")
        return self.state(db, sid)

    def _save(self, db, sid, url, png, source):
        reserved = (
            db.execute(
                "SELECT sum(length(image)) FROM screenshots WHERE source='upload' AND site!=?", (sid,)
            ).fetchone()[0]
            or 0
        )
        if reserved + len(png) > 96 * MIB:
            raise CaptureError("Screenshot storage is full. Remove a saved upload first.")
        stamp = now()
        db.execute(
            """INSERT OR REPLACE INTO screenshots(site,url,captured,attempt,image,source)
            VALUES(?,?,?,?,?,?)""",
            (sid, url, stamp, stamp, png, source),
        )
        size = db.execute("SELECT sum(length(image)) FROM screenshots").fetchone()[0] or 0
        if size <= 96 * MIB:
            return
        for r in db.execute(
            """SELECT site,length(image) AS size FROM screenshots
            WHERE image IS NOT NULL AND source!='upload' AND site!=? ORDER BY captured,site""",
            (sid,),
        ).fetchall():
            db.execute("DELETE FROM screenshots WHERE site=?", (r["site"],))
            size -= r["size"]
            if size <= 96 * MIB:
                return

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
            "SELECT url,captured,attempt,blocked,error,source FROM screenshots WHERE site=?", (sid,)
        ).fetchone()
        blocked = bool(saved and saved["blocked"])
        valid = saved and url and saved["url"] == url and not blocked
        ts = saved["captured"] if valid else None
        error = saved["error"] if valid else ""
        hours = cfg["screenshot_hours"]
        source = saved["source"] if ts else ""
        approved = cfg["screenshot_auto_trust"]
        due = not ts or bool(hours and (source == "legacy" or now() - ts >= hours * 3600))
        connected = self.available()
        eligible = bool(
            url
            and not blocked
            and source != "upload"
            and connected
            and site["state"] == "online"
            and 200 <= (site["landing_code"] or site["code"] or 0) < 300
        )
        wait = bool(valid and saved["attempt"] and now() - saved["attempt"] < (10 if force else 120))
        if start and eligible and (force or due and (ts or cfg["screenshot_mode"] == "hover")):
            if self.busy is None and not wait and self.lock.acquire(False):
                try:
                    self.busy = sid
                    threading.Thread(
                        target=self._run, args=(sid, url, self.generation, approved), daemon=True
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
            uploaded=source == "upload",
            browser=connected,
            error=error,
            busy=self.busy == sid,
            blocked=blocked,
            eligible=eligible,
            allowed=bool(url),
            excerpt=site["preview"] if cfg["previews"] else "",
        )

    def _run(self, sid, url, generation, auto_trust):
        def permitted():
            return self.generation == generation

        try:
            try:
                for attempt in range(3):
                    if not permitted():
                        return
                    try:
                        png = render(url, permitted, auto_trust)
                        break
                    except BrowserBusy:
                        if attempt == 2:
                            raise
                        time.sleep(0.4)
            except CaptureError as exc:
                png, error = None, str(exc)
            except Exception:
                png, error = (
                    None,
                    "Chromium could not finish loading the page. Try again or save a screenshot.",
                )
            with self.store.open(True) as db:
                row = db.execute("SELECT * FROM sites WHERE id=?", (sid,)).fetchone()
                if not permitted() or not row or url != destination(row, settings(db)):
                    return
                db.execute("DELETE FROM screenshots WHERE site=? AND url!=?", (sid, url))
                if png:
                    try:
                        self._save(db, sid, url, png, "browser")
                        return
                    except CaptureError as exc:
                        error = str(exc)
                db.execute(
                    """INSERT INTO screenshots(site,url,attempt,error) VALUES(?,?,?,?)
                    ON CONFLICT(site) DO UPDATE SET error=excluded.error,attempt=excluded.attempt""",
                    (sid, url, now(), error),
                )
                app_log(db, f"Screenshot unavailable for website #{sid}. {error}", "warning")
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
                            WHERE p.blocked=0 AND p.source!='upload' AND s.state='online' AND p.captured IS NOT NULL
                            AND COALESCE(p.attempt,0)<? AND p.captured<? ORDER BY p.attempt""",
                            (now() - 1800, now() - cfg["screenshot_hours"] * 3600),
                        ).fetchall()
                        for row in candidates:
                            if self.state(db, row["site"], start=True)["busy"]:
                                break
                except Exception:
                    continue

        threading.Thread(target=refresh, daemon=True).start()
