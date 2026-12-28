"""Bounded, unauthenticated HTTP checks. No cookies, external requests or embedded resources."""

import asyncio
import html
import re
import ssl
import time
from contextlib import suppress
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup, Comment, NavigableString

from . import scope, web_facts

SECURE = {443, 4443, 5001, 7443, 8006, 8043, 8443, 8444, 8843, 9443, 10443}
TLS = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
TLS.check_hostname = False
TLS.verify_mode = ssl.CERT_NONE  # Observe private web responses, never send credentials here.
TLS.set_alpn_protocols(["http/1.1"])
SAFE_TAGS = set(
    "h1 h2 h3 h4 h5 h6 header footer nav main section article aside div span b em i small strong button label p ul li ol br hr pre a table thead tbody tr th td".split()
)
STYLE = re.compile(
    r"(?:background(?:-color)?|color|font-size|font-weight|text-align|padding|margin|border-radius)\s*:\s*[a-z0-9 #.%,-]{1,32}",
    re.I,
)


def miniature(soup):
    # Rebuild an inert document from text and a tiny tag/style allowlist.
    budget = [180, 1800]

    def render(node, depth=0):
        if depth > 22 or min(budget) <= 0 or isinstance(node, Comment):
            return ""
        if isinstance(node, NavigableString):
            text = " ".join(str(node).split())[: min(300, budget[1])]
            budget[1] -= len(text)
            return html.escape(text) + " " if text else ""
        if node.name in (
            "style",
            "script",
            "iframe",
            "noscript",
            "head",
            "svg",
            "template",
            "textarea",
            "object",
            "select",
            "option",
            "canvas",
        ):
            return ""
        if node.has_attr("hidden") or node.get("aria-hidden") == "true":
            return ""
        if node.name == "input":
            return "<div class=field></div>" if node.get("type") != "hidden" else ""
        budget[0] -= 1
        inner = "".join(render(c, depth + 1) for c in node.children)
        if node.name not in SAFE_TAGS:
            return inner
        styles = ";".join(
            x.strip() for x in node.get("style", "").split(";")[:12] if STYLE.fullmatch(x.strip())
        )
        return f'<{node.name} style="{styles}">{inner}</{node.name}>'

    source = soup.body or soup
    doc = render(source)
    if len(re.sub("<.*?>", "", doc).strip()) < 3:
        return ""
    return doc if len(doc) <= 16000 else ""


def read_page(body, mime, preview, facts=None):
    if "html" not in mime.lower() and b"<html" not in body[:1500].lower():
        return "", "", False
    soup = BeautifulSoup(body.decode("utf-8", "replace"), "html.parser")
    title = " ".join(soup.title.get_text(" ", strip=True).split())[:140] if soup.title else ""
    admin = bool("pi-hole" in title.lower() and soup.find("a", href="/admin/"))
    if facts is not None and soup.html and re.search(rb"</html\s*>\s*$", body, re.I):
        with suppress(Exception):
            facts["page"] = web_facts.positive(web_facts.markup(soup))
    return title, miniature(soup) if preview else "", admin


def origin(ip, port, scheme):
    suffix = "" if (port, scheme) in ((80, "http"), (443, "https")) else f":{port}"
    return f"{scheme}://{ip}{suffix}"


async def request(ip, port, scheme, path, cfg):
    try:
        reader, writer = await asyncio.wait_for(asyncio.open_connection(ip, port), cfg["timeout"] / 1000)
    except (OSError, TimeoutError):
        # The port itself did not answer. Switching web protocols cannot help.
        raise ConnectionRefusedError from None
    try:
        facts = {}
        if scheme == "https":
            await writer.start_tls(TLS, server_hostname=ip, ssl_handshake_timeout=3)
            # Collect only the date window, before a short-lived peer can close.
            with suppress(Exception):
                facts["cert"] = web_facts.window(
                    writer.get_extra_info("ssl_object").getpeercert(binary_form=True)
                )
        base = origin(ip, port, scheme)
        host = base.split("://")[1]
        writer.write(
            (
                f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: FrostScope/0.2\r\n"
                "Accept: */*\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n"
            ).encode("ascii")
        )
        await writer.drain()
        head = await reader.readuntil(b"\r\n\r\n")
        lines = head.decode("latin1").split("\r\n")
        match = re.match(r"HTTP/1\.[01] ([1-5]\d\d)(?:\s|$)", lines[0])
        if not match:
            raise ValueError("No HTTP status")
        headers = {a.lower(): b.strip() for a, _, b in (line.partition(":") for line in lines[1:])}
        code = int(match[1])
        mime = headers.get("content-type", "").split(";")[0][:85]
        body = b""
        if "html" in mime or not mime or code == 400:
            try:
                async with asyncio.timeout(1.5):
                    if "chunked" in headers.get("transfer-encoding", "").lower():
                        while len(body) < 32768:
                            n = int((await reader.readline()).split(b";")[0], 16)
                            if n <= 0:
                                break
                            body += await reader.readexactly(min(32768 - len(body), n))
                            if len(body) < 32768:
                                await reader.readexactly(2)
                    else:
                        limit = min(int(headers.get("content-length", 32768)), 32768)
                        while len(body) < limit:
                            part = await reader.read(limit - len(body))
                            if not part:
                                break
                            body += part
            except (ValueError, TimeoutError, EOFError, OSError):
                pass
        if (
            scheme == "http"
            and code == 400
            and any(x in body.lower() for x in (b"https port", b"requires tls", b"plain http request"))
        ):
            raise ValueError("Requires TLS")
        # Diagnostics cannot invalidate a working HTTP response. Keep flags and dates only.
        with suppress(Exception):
            facts.update(web_facts.delivery(lines, code, body, reader.at_eof(), time.time(), cfg))
        try:
            title, doc, admin = read_page(
                body,
                mime,
                cfg["previews"],
                facts
                if code == 200 and len(body) < 32768 and "short-body" not in facts.get("wire", ())
                else None,
            )
        except Exception:
            title, doc, admin = "", "", False
        follow = ""
        if code in REDIRECTS:
            follow = headers.get("location", "")
            # The redirect body is a placeholder, not the linked page.
            title, doc = "", ""
        elif admin and path == "/":
            follow = "/admin/"
        return dict(url=base + path, code=code, mime=mime, title=title, preview=doc, facts=facts), follow
    finally:
        writer.close()


REDIRECTS = {301, 302, 303, 307, 308}
HTTP_ERRORS = (EOFError, ValueError, OSError, asyncio.LimitOverrunError)


def destination(current, location, ip, port, cfg):
    """Pin every connection to the original IP. Recheck exclusions on each hop."""
    if not location or len(location) > 512 or re.search(r"[\x00-\x20\\]", location):
        return None
    u = urlsplit(urljoin(current, location))
    if (
        u.scheme not in ("http", "https")
        or u.hostname != ip
        or u.username is not None
        or u.query
        or (current.startswith("https://") and u.scheme != "https")
    ):
        return None
    new_port = u.port if u.port is not None else (443 if u.scheme == "https" else 80)
    path = u.path or "/"
    allowed = cfg.get("_allowed_ports") or scope.ports(cfg["ports"])
    blocked = cfg.get("_blocked")
    if blocked is None:
        deny = scope.blocked(cfg["exclude"])

        def blocked(pair):
            return pair in deny or (pair[0], None) in deny

    if (
        not new_port
        or (new_port != port and new_port not in allowed)
        or new_port in scope.SKIP
        or blocked((ip, new_port))
        or not re.fullmatch(r"/[\w./,-]{0,180}", path, flags=re.ASCII)
        or path.startswith("//")
        or re.search(r"[A-Za-z0-9_-]{28,}", path)
        or re.search(
            "reset|logout|reboot|delete|restart|shutdown|power|apply|exec|token|remove|erase|factory|toggle|disable|enable",
            path,
            re.I,
        )
    ):
        return None
    return new_port, u.scheme, path


async def resolve(hit, follow, ip, port, cfg):
    current = hit["url"]
    facts = hit.setdefault("facts", {})
    seen = {current}
    async with asyncio.timeout(7):
        for step in range(1, 6):
            target = destination(current, follow, ip, port, cfg)
            if not target:
                facts["stop"] = web_facts.redirect_reason(current, follow)
                return
            new_port, scheme, path = target
            current = origin(ip, new_port, scheme) + path
            if current in seen:
                facts["stop"] = "cycle"
                return
            seen.add(current)
            page, follow = await request(ip, new_port, scheme, path, cfg)
            if page["code"] in REDIRECTS:
                continue
            if 200 <= page["code"] < 300 or page["code"] in (401, 403):
                hit.update(
                    title=page["title"],
                    preview=page["preview"],
                    landing=current,
                    landing_code=page["code"],
                    landing_mime=page["mime"],
                    facts=dict(page.get("facts", {}), hops=step),
                )
            elif page["code"] >= 400:
                facts["stop"] = "landing-error"
                facts["status"] = page["code"]
            return
        facts["stop"] = "limit"


async def check(ip, port, cfg, prefer=None):
    first = prefer or ("https" if port in SECURE else "http")
    for scheme in (first, "https" if first == "http" else "http"):
        start = time.monotonic()
        try:
            hit, follow = await asyncio.wait_for(
                request(ip, port, scheme, "/", cfg), cfg["timeout"] / 1000 + 5
            )
        except ConnectionRefusedError:
            return None
        except HTTP_ERRORS:
            continue
        if follow:
            try:
                await resolve(hit, follow, ip, port, cfg)
            except TimeoutError:
                hit.setdefault("facts", {})["stop"] = "timeout"
            except HTTP_ERRORS:
                hit.setdefault("facts", {})["stop"] = "error"
        elif hit["code"] in REDIRECTS:
            hit.setdefault("facts", {})["stop"] = "empty"
        hit["latency"] = round((time.monotonic() - start) * 1000)
        return hit
    return None
