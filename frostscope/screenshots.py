"""Render previously verified local pages through a networkless Chromium worker."""

import base64
import http.client
import json
import logging
import re
import socket
import ssl
import struct
import threading
import time
import zlib
from contextlib import contextmanager
from functools import cache
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote, urljoin, urlsplit

from . import probe, renderer, scope
from .store import app_log, get, now, settings

SOCKET = Path("/run/frostscope/browser.sock")
MIB = 1024 * 1024
MAX_FILE = 3 * MIB
MAX_WIRE = 8 * MIB
MAX_ASSET = 16 * MIB
MAX_PAGE = 32 * MIB
MAX_STARTUP = 64 * 1024
PNG = b"\x89PNG\r\n\x1a\n"
ASSET = re.compile(
    r"/[a-zA-Z0-9/@_~.,+-]+\.(?:css|js|mjs|svg|png|jpg|jpeg|gif|ico|webp|avif|woff2?|ttf|otf|json|wasm)$",
    re.I,
)
WEBPACK = re.compile(r"/webpack/[\w.-]+/[\w.-]+:[\w.-]+\.(?:js|css)", re.ASCII)
UNSAFE = re.compile(
    r"(?:^|[/_.-])(?:delete|remove|reset|reboot|shutdown|logout|restart|erase|update|apply|toggle|disable|enable|password|credentials|token|backup|secret|api|admin-api)(?:[/_.-]|$)",
    re.I,
)
TYPES = {"document", "script", "stylesheet", "font", "image", "fetch", "xhr"}
MAX_DOCUMENTS = 9
HTML = ("text/html", "application/xhtml+xml")
ERROR_PAGES = (400, 404)
BLOCKED = "The page tried to leave the permitted preview scope. Open the site directly."
LOOP = "The page kept redirecting. No new screenshot was saved."
API_BLOCKED = "The page stayed blank or loading. It requested device API data that previews block."
SCRIPT_REDIRECT = (
    "The page stayed blank. The server redirected a required script instead of returning JavaScript."
)


class CaptureError(ValueError):
    """Safe diagnostic for the dashboard. Never include a URL or page content."""


class BrowserBusy(CaptureError):
    """The last Chromium instance may still be shutting down."""


class ScriptRedirect(ValueError):
    """Remember a failed script only if the document stays empty."""


class Redirect(NamedTuple):
    status: int
    location: str


def page_status(site, navigation):
    """Only known HTML pages and supported redirects can produce screenshots."""
    code = site["landing_code"] or site["code"] or 0
    mime = (site["landing_mime"] if site["landing"] else site["mime"]) or ""
    if navigation and code in probe.REDIRECTS:
        return code
    if mime.lower() in HTML or (not mime and code == 200):
        if code == 200 or code in ERROR_PAGES:
            return code
    return None


@cache
def verified_tls():
    return ssl.create_default_context()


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


def next_page(current, location, cfg):
    """Validate a single navigation against the same address and configured ports."""
    if (
        not isinstance(location, str)
        or not location
        or location.startswith("///")
        or not location.isascii()
        or len(location) > 512
        or re.search(r"[\x00-\x20\\\x7f]", location)
    ):
        raise CaptureError(BLOCKED)
    try:
        base = urlsplit(current)
        target = urlsplit(urljoin(current, location))
        ip = str(scope.private(base.hostname))
        port = base.port or (443 if base.scheme == "https" else 80)
        # Most login links need no arguments. Permit only a local return path
        # or language, never arbitrary actions, credentials or session tokens.
        if target.query:
            key, sep, value = target.query.partition("=")
            value = unquote(value)
            language = key.lower() in ("lang", "locale") and re.fullmatch(r"[a-zA-Z_-]{2,12}", value)
            local = (
                key.lower() in ("next", "redirect", "return", "returnurl", "redirect_uri")
                and re.fullmatch(r"/[a-zA-Z0-9_./-]{0,128}", value)
                and "//" not in value
                and ".." not in value
                and not UNSAFE.search(value)
                and not re.search(r"[A-Za-z0-9_-]{28,}", value)
            )
            if not sep or not (language or local):
                raise CaptureError(BLOCKED)
        if target.fragment and not re.fullmatch(r"[A-Za-z0-9_./!-]{1,120}", target.fragment):
            raise CaptureError(BLOCKED)
        path = target.path or "/"
        if "//" in path or ".." in path or UNSAFE.search(path):
            raise CaptureError(BLOCKED)
        clean = target._replace(query="", fragment="").geturl()
        checked = probe.destination(current, clean, ip, port, cfg)
    except (TypeError, ValueError) as exc:
        raise CaptureError(BLOCKED) from exc
    if not checked:
        raise CaptureError(BLOCKED)
    new_port, scheme, path = checked
    url = probe.origin(ip, new_port, scheme) + path
    if target.query:
        url += "?" + target.query
    if target.fragment:
        url += "#" + target.fragment
    return url


class Navigation:
    """One capture, starting at a saved page. Never trust a browser-supplied URL."""

    def __init__(self, root, cfg):
        self.current = self.expected = root
        self.cfg = cfg
        self.seen = set()

    def document(self, target):
        if self.expected is not None:
            if target != self.expected:
                raise CaptureError(BLOCKED)
        elif next_page(self.current, target, self.cfg) != target:
            raise CaptureError(BLOCKED)
        if target in self.seen or len(self.seen) >= MAX_DOCUMENTS:
            raise CaptureError(LOOP)
        self.seen.add(target)
        self.current = target
        self.expected = None

    def redirect(self, location):
        target = next_page(self.current, location, self.cfg)
        # Fragments are interpreted in Chromium, never sent over HTTP.
        expected = target.partition("#")[0]
        if expected in self.seen or len(self.seen) >= MAX_DOCUMENTS:
            raise CaptureError(LOOP)
        self.expected = expected
        return target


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
    # These versioned login assets are literal files. Do not generalize the
    # exception to reset routes, API directories or other query parameters.
    if (kind, path) in (("stylesheet", "/css/reset.css"), ("script", "/js/CGI-API.js")) and re.fullmatch(
        r"timeVersion=[0-9]{10,13}", url.query
    ):
        path = "/static/login"
    # Legacy login forms draw the password field and button using PNGs.
    # Permit these artwork names only in image directories with no arguments.
    if kind == "image" and not url.query:
        path = re.sub(
            r"/images/(?:(?:i|input)_password|loginBtn_enable)\.png$", "/images/icon.png", path
        )
    return (
        url.scheme == base.scheme
        and url.netloc == base.netloc
        and (
            ASSET.fullmatch(url.path) is not None
            or (
                kind in ("script", "stylesheet")
                and not url.query
                and WEBPACK.fullmatch(url.path) is not None
            )
        )
        and not UNSAFE.search(path.replace(":", "/"))
        and not url.path.startswith("//")
        and ".." not in url.path
        and "//" not in url.path
        and (
            re.fullmatch(r"[\w=.,+&-]{0,256}", url.query, re.ASCII) is not None
            or (
                kind in ("script", "stylesheet", "font", "image")
                and re.fullmatch(r"h=[a-zA-Z0-9+/]{20,88}={0,2}", url.query) is not None
            )
        )
        and not re.search(r"(?i)token|key=|pass|secret|auth|session|action", url.query)
    )


def login_resources(document, body):
    """Identify the loaded UI, never the port. Each navigation replaces these permissions."""
    html = body[:65536].lower()
    base = urlsplit(document)
    origin = base.scheme + "://" + base.netloc
    if re.search(rb"<title\b[^>]*>\s*portainer(?:\s+[^<]*)?</title>", html) and (
        re.search(rb"""\bng-app\s*=\s*["']portainer["']""", html) or b"portainer.io" in html
    ):
        prefix = urljoin(document, "./")
        return {
            prefix + "api/settings/public": "public-json",
            prefix + "api/status": "public-json",
            prefix + "api/system/status": "public-json",
            prefix + "api/users/admin/check": "setup-status",
        }
    if re.search(rb"<title\b[^>]*>\s*unifi os\b[^<]*</title>", html) and b"/assets/" in html:
        return {origin + "/api/users/self": "signed-out-status"}
    return {}


def startup_kind(resources, target, kind):
    """Only browser-initiated reads of exact URLs on this document's origin."""
    if kind not in ("xhr", "fetch") or not isinstance(target, str):
        return None
    return resources.get(target)


@contextmanager
def asset_connections():
    """Keep anonymous static file connections only for this render."""
    idle = {}
    try:
        yield idle
    finally:
        for conn in idle.values():
            conn.close()


def fetch(url, kind, timeout, auto_trust=False, expected_error=None, *, idle=None):
    """Anonymous GET. No inherited cookies, redirects, proxy, auth or client headers."""
    u = urlsplit(url)
    host = str(scope.private(u.hostname))
    reuse = idle is not None and kind in ("script", "stylesheet", "image", "font")
    key = (u.scheme, host, u.port, auto_trust)
    prior = idle.pop(key, None) if reuse else None
    conn = prior or (
        http.client.HTTPSConnection(
            host, u.port, timeout=timeout, context=probe.TLS if auto_trust else verified_tls()
        )
        if u.scheme == "https"
        else http.client.HTTPConnection(host, u.port, timeout=timeout)
    )
    try:
        try:
            if prior is not None:
                conn.timeout = timeout
                conn.sock.settimeout(timeout)
            conn.request(
                "GET",
                (u.path or "/") + ("?" + u.query if u.query else ""),
                headers={
                    "User-Agent": "Mozilla/5.0 FrostScope-Preview",
                    "Accept": "*/*",
                    "Accept-Encoding": "gzip, deflate" if reuse else "identity",
                    "Connection": "keep-alive" if reuse else "close",
                },
            )
            res = conn.getresponse()
        except (ConnectionResetError, BrokenPipeError):
            if prior is None:
                raise
            # A device may silently retire a keep-alive socket. Retry this
            # single static GET on a fresh connection without pooling.
            return fetch(url, kind, timeout, auto_trust, expected_error)
        if kind == "script" and res.status in probe.REDIRECTS:
            raise ScriptRedirect
        # These login decisions need only a status. Never relay a user response,
        # challenge, cookies, redirects, or a synthetic success to the page.
        if kind == "setup-status":
            return ("", b"", res.status) if res.status in (204, 404) else None
        if kind == "signed-out-status":
            return ("", b"", res.status) if res.status in (401, 403) else None
        if kind == "document":
            if res.status in probe.REDIRECTS:
                return Redirect(res.status, res.getheader("Location", ""))
            if res.status == 401 and res.getheader("WWW-Authenticate"):
                raise CaptureError("The site requires browser authentication. Open it directly.")
            refresh = res.getheader("Refresh", "") if res.status == 200 else ""
            if refresh and (match := re.fullmatch(r"\s*\d+\s*;\s*url\s*=\s*(.+)", refresh, re.I)):
                return Redirect(302, match[1].strip().strip("\"'"))
        mime = res.getheader("Content-Type", "application/octet-stream").split(";")[0].strip().lower()
        # Render a known HTML error page as-is. A transient error during a
        # refresh must never replace a known working page or a static asset.
        error_page = kind == "document" and res.status in ERROR_PAGES and res.status == expected_error
        if (
            (res.status != 200 and not error_page)
            or res.getheader("Content-Disposition", "").lower().split(";")[0].strip()
            not in ("", "inline")
            or not re.fullmatch(r"[\w.+-]+/[\w.+-]+", mime)
        ):
            return None
        if (kind == "document") != (mime in HTML):
            return None
        limit = MAX_ASSET if kind in ("script", "stylesheet") else MAX_FILE
        if kind == "public-json":
            if mime != "application/json":
                return None
            limit = MAX_STARTUP
        data = res.read(limit + 1)
        if not data and kind == "document":
            raise CaptureError(
                f"HTTP {res.status} returned an empty page. There was nothing to capture."
            )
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
        if kind == "public-json":
            try:
                if not isinstance(json.loads(data), dict):
                    return None
            except (ValueError, RecursionError):
                return None
        if mime in ("application/x-javascript", "application/octet-stream"):
            if kind == "script" and u.path.lower().endswith((".js", ".mjs")):
                mime = "application/javascript"
            elif kind == "stylesheet" and u.path.lower().endswith(".css"):
                mime = "text/css"
        if reuse and not res.will_close and conn.sock is not None and res.isclosed():
            idle[key] = conn
        return mime, data, res.status
    finally:
        if not reuse or idle.get(key) is not conn:
            conn.close()


def asset_reply(mime, raw, status, compressed):
    """Keep each encoded message below the existing helper's 12 MiB line limit."""
    large = len(raw) > MAX_WIRE
    if large:
        if not compressed or len(raw) > MAX_ASSET:
            return {}
        raw = zlib.compress(raw, level=1)
        if len(raw) > MAX_WIRE:
            return {}
    return dict(mime=mime, data=base64.b64encode(raw).decode(), status=status, deflated=large)


def render(url, permitted, auto_trust=False, *, cfg):
    """Broker approved pages and their resources for one anonymous browser."""
    end = time.monotonic() + 32
    total = 0
    blocked_api = False
    script_redirect = False
    resources = {}
    startup_cache = {}
    nav = Navigation(url, cfg)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock, asset_connections() as idle:
        sock.settimeout(2)
        sock.connect(str(SOCKET))
        with sock.makefile("rb") as reader:

            def send(obj):
                sock.sendall(json.dumps(obj, separators=(",", ":")).encode() + b"\n")

            send({"url": url, "navigation": True, "release": renderer.RELEASE})
            for _ in range(92):
                remaining = end - time.monotonic()
                if remaining <= 0 or not permitted():
                    raise ValueError("Preview cancelled.")
                sock.settimeout(remaining)
                line = reader.readline(4 * MIB + 256)
                if not line or not line.endswith(b"\n"):
                    break
                msg = json.loads(line)
                if "image" in msg and nav.seen and nav.expected is None:
                    png = base64.b64decode(msg["image"], validate=True)
                    if (
                        png.startswith(PNG)
                        and 80 < len(png) <= MAX_FILE
                        and png[16:24] == b"\0\0\x05\0\0\0\x03 "
                        and png.endswith(b"IEND\xaeB\x60\x82")
                    ):
                        if blank_image(png):
                            raise CaptureError(
                                API_BLOCKED
                                if blocked_api
                                else "Chromium returned a blank page. The screenshot was not saved."
                            )
                        return png
                    break
                if msg.get("error") == "empty":
                    if script_redirect:
                        raise CaptureError(SCRIPT_REDIRECT)
                    raise CaptureError(
                        API_BLOCKED if blocked_api else "The page stayed blank or loading."
                    )
                if msg.get("error") == "busy":
                    raise BrowserBusy("The screenshot service was busy.")
                if msg.get("error") == "navigation":
                    raise CaptureError(BLOCKED)
                if "error" in msg:
                    break
                kind, target = msg.get("kind"), msg.get("get")
                reply = {"id": msg.get("id")}
                document = kind == "document"
                if document:
                    nav.document(target)
                    resources.clear()
                    startup_cache.clear()
                    blocked_api = False
                    script_redirect = False
                # Some consoles repeat the same signed-out check with a jQuery
                # timestamp. Reuse the actual answer from this page only.
                if kind in ("xhr", "fetch") and isinstance(target, str):
                    plain, _, stamp = target.partition("?")
                    if (
                        resources.get(plain) == "signed-out-status"
                        and plain in startup_cache
                        and re.fullmatch(r"_=[a-zA-Z0-9-]{6,24}", stamp, re.ASCII)
                    ):
                        target = plain
                startup = startup_kind(resources, target, kind) if nav.expected is None else None
                allowed = document or (
                    nav.seen
                    and nav.expected is None
                    and (startup or resource(nav.current, target, kind))
                )
                if not allowed and kind in ("fetch", "xhr") and isinstance(target, str):
                    # Keep only a diagnostic flag. Do not log the URL, send the
                    # request or change a successful screenshot's status.
                    if "api" in urlsplit(target).path.lower().split("/"):
                        blocked_api = True
                if allowed and total < MAX_PAGE and permitted():
                    try:
                        if startup and target in startup_cache:
                            data = startup_cache[target]
                        else:
                            data = fetch(
                                target,
                                startup or kind,
                                max(0.1, min(5, end - time.monotonic())),
                                auto_trust,
                                cfg.get("_page_status") if target == url else None,
                                idle=idle,
                            )
                            if startup:
                                startup_cache[target] = data
                    except ssl.SSLCertVerificationError as exc:
                        raise CaptureError(
                            "Certificate verification failed. Check the certificate or enable "
                            "Auto-trust certificates in Settings → Workspace for trusted devices."
                        ) from exc
                    except CaptureError:
                        raise
                    except ScriptRedirect:
                        script_redirect = True
                        data = None
                    except (http.client.HTTPException, OSError, ValueError, zlib.error):
                        data = None
                    if isinstance(data, Redirect):
                        location = nav.redirect(data.location)
                        if not msg.get("navigation"):
                            raise CaptureError("Update the screenshot service to follow this redirect.")
                        send(dict(reply, status=data.status, redirect=location))
                        continue
                    if data and total + len(data[1]) <= MAX_PAGE:
                        mime, raw, status = data
                        total += len(raw)
                        if document and status == 200:
                            resources = login_resources(target, raw)
                            if resources:
                                reply["loginShell"] = True
                        if startup == "signed-out-status" and status == 401:
                            # Only the logged-out UniFi shell needs the public branding.
                            resources[urljoin(nav.current, "/api/system")] = "public-json"
                        if startup in ("setup-status", "signed-out-status"):
                            reply.update(status=status, statusOnly=True)
                        else:
                            reply.update(asset_reply(mime, raw, status, msg.get("deflate") is True))
                if document and "data" not in reply:
                    raise CaptureError("The destination did not return the expected HTML page.")
                send(reply)
    raise ValueError("Page did not render.")


class Screenshots:
    def __init__(self, store, jobs):
        self.store = store
        self.jobs = jobs
        self.lock = threading.Lock()
        self.busy = None
        self.generation = 0
        self.started = now()
        self.wake = threading.Event()
        self.requests = {}
        self._disconnected()

    def _disconnected(self):
        self.version = self.image = self.revision = self.issue = ""
        self.navigation = self.managed = False
        self.checked = 0

    def available(self):
        if not hasattr(socket, "AF_UNIX") or not SOCKET.is_socket():
            self._disconnected()
            return False
        if self.checked and time.monotonic() - self.checked < 10:
            return bool(self.version)
        version = image = revision = issue = ""
        navigation = managed = False
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(0.6)
                sock.connect(str(SOCKET))
                sock.sendall(json.dumps({"ping": True, "release": renderer.RELEASE}).encode() + b"\n")
                with sock.makefile("rb") as reader:
                    reply = json.loads(reader.readline(1024))
                if isinstance(reply, dict) and reply.get("ready") is True:
                    version = str(reply.get("version", "0.6.0"))
                    navigation = reply.get("navigation") is True
                    managed = reply.get("managed") is True
                    image = str(reply.get("image", version))
                    revision = str(reply.get("revision", version))
                    issue = str(reply.get("issue", ""))
                    if not issue and (not managed or image != renderer.IMAGE):
                        issue = "runtime"
        except (OSError, ValueError):
            pass
        self.version, self.image, self.revision, self.issue = version, image, revision, issue
        self.navigation, self.managed = navigation, managed
        self.checked = time.monotonic()
        return bool(version)

    def update_status(self):
        return {
            "connected": self.available(),
            "version": self.version,
            "image": self.image,
            "required": renderer.IMAGE,
            "managed": self.managed,
            "issue": self.issue,
            "busy": self.lock.locked(),
        }

    def invalidate(self):
        self.generation += 1
        self.requests.clear()
        self.wake.set()

    def _save(self, db, sid, url, png, version):
        stamp = now()
        db.execute(
            """INSERT OR REPLACE INTO screenshots(site,url,captured,attempt,image,source,renderer)
            VALUES(?,?,?,?,?,?,?)""",
            (sid, url, stamp, stamp, png, "browser", version),
        )
        size = db.execute("SELECT sum(length(image)) FROM screenshots").fetchone()[0] or 0
        if size <= 96 * MIB:
            return
        for r in db.execute(
            """SELECT site,length(image) AS size FROM screenshots
            WHERE image IS NOT NULL AND site!=? ORDER BY captured,site""",
            (sid,),
        ).fetchall():
            # Keep a marker so filling a full cache cannot cause an endless
            # cycle of evictions and immediate recaptures in the same scan.
            db.execute(
                "UPDATE screenshots SET captured=NULL,image=NULL,attempt=?,error='' WHERE site=?",
                (stamp, r["site"]),
            )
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
            "SELECT url,captured,attempt,blocked,error,source,renderer FROM screenshots WHERE site=?",
            (sid,),
        ).fetchone()
        blocked = bool(saved and saved["blocked"])
        valid = saved and url and saved["url"] == url and not blocked
        # Only browser captures count as approval or a cache hit.
        source = saved["source"] if valid else ""
        ts = saved["captured"] if source in ("browser", "legacy") else None
        error = saved["error"] if valid else ""
        # Older cached errors suggested an action that no longer exists.
        error = re.sub(r" Try again (?:or save a screenshot|shortly)\.$", "", error)
        hours = cfg["screenshot_hours"]
        # Reading a cached preview never waits for Chromium, even on a cold socket.
        connected = self.available() if start else bool(self.version)
        revision = self.revision or self.version
        newer = ts and self.navigation and saved["renderer"] != revision
        due = not ts or bool(hours and (newer or source == "legacy" or now() - ts >= hours * 3600))
        code = page_status(site, self.navigation)
        # A stored landing can be stale or omit a client-side route. Replay the
        # original browser redirect when the helper can follow every hop.
        entry = url
        if self.navigation and url and site["code"] in probe.REDIRECTS:
            entry = destination(dict(site, landing=""), cfg)
        eligible = bool(entry and not blocked and connected and site["state"] == "online" and code)
        attempt = saved["attempt"] if ts or error else None
        wait = bool(attempt and now() - attempt < (10 if force else 120))
        started = False
        if (
            start
            and not self.jobs.restarting
            and eligible
            and (force or due and (ts or cfg["screenshot_mode"] == "scan"))
            and not wait
        ):
            if self.busy is None and self.lock.acquire(False):
                try:
                    self.busy = sid
                    self.requests.pop(sid, None)
                    cfg["_page_status"] = code
                    threading.Thread(
                        target=self._run,
                        args=(sid, url, entry, self.generation, cfg, revision),
                        daemon=True,
                    ).start()
                    started = True
                except Exception:
                    self.busy = None
                    self.lock.release()
                    raise
            elif force and self.busy != sid:
                self.requests[sid] = url
                self.wake.set()
        return dict(
            captured=ts,
            browser=connected,
            error=error,
            busy=started or self.busy == sid or sid in self.requests,
            blocked=blocked,
            eligible=eligible,
            allowed=bool(url),
            excerpt=site["preview"] if cfg["previews"] else "",
        )

    def _run(self, sid, url, entry, generation, cfg, version):
        def permitted():
            return self.generation == generation

        try:
            try:
                for attempt in range(5):
                    if not permitted():
                        return
                    try:
                        png = render(entry, permitted, cfg["screenshot_auto_trust"], cfg=cfg)
                        break
                    except BrowserBusy:
                        if attempt == 4:
                            raise
                        time.sleep(0.25 * (attempt + 1))
            except CaptureError as exc:
                png, error = None, str(exc)
            except Exception:
                png, error = None, "Chromium could not finish loading the page."
            with self.store.open(True) as db:
                row = db.execute("SELECT * FROM sites WHERE id=?", (sid,)).fetchone()
                if (
                    not permitted()
                    or not row
                    or row["state"] != "online"
                    or url != destination(row, settings(db))
                    or cfg["_page_status"] != page_status(row, self.navigation)
                ):
                    return
                db.execute("DELETE FROM screenshots WHERE site=? AND url!=?", (sid, url))
                if png:
                    self._save(db, sid, url, png, version)
                    return
                # A failed first capture belongs to one renderer revision. Keep
                # the provenance of an older saved image if a refresh fails.
                db.execute(
                    """INSERT INTO screenshots(site,url,attempt,error,renderer) VALUES(?,?,?,?,?)
                    ON CONFLICT(site) DO UPDATE SET error=excluded.error,attempt=excluded.attempt,
                    renderer=CASE WHEN screenshots.captured IS NULL THEN excluded.renderer
                                  ELSE screenshots.renderer END""",
                    (sid, url, now(), error, version or ""),
                )
                app_log(db, f"Screenshot unavailable for website #{sid}. {error}", "warning")
        finally:
            self.busy = None
            self.lock.release()
            self.wake.set()

    def start_next(self):
        """Use committed website observations as the queue, including after a restart."""
        if self.lock.locked() or self.jobs.restarting or not self.available():
            return False
        with self.jobs.lock, self.store.open() as db:
            if self.lock.locked() or self.jobs.restarting:
                return False
            cfg = settings(db)
            if not cfg["previews"] or cfg["screenshot_mode"] == "off":
                return False
            while self.requests:
                sid = next(iter(self.requests))
                expected = self.requests.pop(sid)
                site = db.execute("SELECT * FROM sites WHERE id=?", (sid,)).fetchone()
                if site and destination(site, cfg) == expected:
                    if self.state(db, sid, start=True, force=True)["busy"]:
                        return True
            # Fill recently checked pages after an upgrade. With scheduling
            # disabled, only new checks in this session can trigger captures.
            since = self.started
            if cfg["scheduled"] and get(db, "ready", False):
                since = now() - 86400
            hours = cfg["screenshot_hours"]
            candidates = db.execute(
                """SELECT s.id,s.ip,s.port,s.code,s.landing_code,s.landing,s.mime,s.landing_mime
                FROM sites s LEFT JOIN screenshots p ON s.id=p.site
                AND p.url=coalesce(nullif(s.landing,''),s.url)
                WHERE s.state='online' AND s.checked>=?
                AND (p.attempt IS NULL OR (p.source='upload' AND p.error='')
                     OR (p.attempt<=? AND (p.attempt<s.checked OR
                         (p.captured IS NULL AND p.error!='' AND ? AND coalesce(p.renderer,'')!=?))))
                AND NOT EXISTS (SELECT 1 FROM screenshots b WHERE b.site=s.id AND b.blocked=1)
                AND (? OR (p.captured IS NOT NULL AND p.source IN ('browser','legacy')))
                AND (p.captured IS NULL OR p.source='upload' OR
                     (? AND (p.captured<=? OR p.source='legacy' OR (? AND p.renderer!=?))))
                ORDER BY coalesce(s.landing_code,s.code)>=400, p.captured IS NOT NULL,
                         s.favorite DESC, CASE WHEN p.error=? THEN 0 ELSE 1 END,
                         coalesce(p.attempt,0), s.id""",
                (
                    since,
                    now() - 120,
                    bool(self.navigation and self.revision),
                    self.revision,
                    cfg["screenshot_mode"] == "scan",
                    hours,
                    now() - 3600 * hours,
                    self.navigation,
                    self.revision or self.version,
                    API_BLOCKED,
                ),
            )
            addresses = scope.ips(cfg["ranges"])
            ports = scope.ports(cfg["ports"])
            denied = scope.blocked(cfg["exclude"])
            for site in candidates:
                ip, port = site["ip"], site["port"]
                if (
                    ip in addresses
                    and port in ports
                    and (ip, None) not in denied
                    and (ip, port) not in denied
                    and page_status(site, self.navigation)
                    and self.state(db, site["id"], start=True)["busy"]
                ):
                    return True
        return False

    def schedule(self):
        def refresh():
            while True:
                self.wake.clear()
                try:
                    self.start_next()
                except Exception:
                    logging.exception("Screenshot queue paused")
                self.wake.wait(10)

        threading.Thread(target=refresh, daemon=True).start()
