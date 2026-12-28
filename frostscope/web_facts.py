"""Derive small, non-content observations from the response already in memory."""

import codecs
import json
import re
from collections import defaultdict
from datetime import timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit

from cryptography import x509

from . import timing

DAY = 86400


def date(value):
    try:
        result = parsedate_to_datetime(value)
        if result.tzinfo is None:
            result = result.replace(tzinfo=timezone.utc)
        return result.timestamp()
    except (ValueError, OverflowError, TypeError, OSError, IndexError):
        return None


def integer(value):
    if re.fullmatch(r"[0-9]{1,18}", value):
        return int(value)
    return None


def tokens(values):
    return [x.strip().lower() for v in values for x in v.split(",") if x.strip()]


def repeated(values):
    return len(values) != len(set(values))


def positive(signals):
    return [k for k, v in signals.items() if v]


def cache_fields(fields, mime, code, encoded):
    h = {k: v[-1] for k, v in fields.items() if v}
    age = integer(h.get("age", "0"))
    directives = defaultdict(set)
    for part in tokens(fields["cache-control"]):
        name, _, value = part.partition("=")
        directives[name.strip()].add(value.strip().strip('"'))

    def invalid(key):
        return any(integer(v) is None for v in directives.get(key, ()))

    ttl = directives.get("max-age", set())
    lifetime = integer(next(iter(ttl))) if len(ttl) == 1 else None
    positive_ttl = (lifetime or 0) > 0
    vary = tokens(fields["vary"])
    shared = "public" in directives and not {"private", "no-store"} & directives.keys()
    cacheable = (positive_ttl or shared) and "no-store" not in directives
    return {
        "age-invalid": age is None,
        "age-multiple": len(set(fields["age"])) > 1,
        "invalid-ttl": invalid("max-age"),
        "invalid-shared": invalid("s-maxage"),
        "duplicate-ttl": len(ttl) > 1,
        "privacy": "private" in directives and "public" in directives,
        "nostore-ttl": "no-store" in directives and positive_ttl,
        "stored": "no-store" in directives and (age or 0) > 0,
        "immutable-zero": "immutable" in directives and lifetime == 0,
        "revalidate": "must-revalidate" in directives and "stale-while-revalidate" in directives,
        "stale-window": invalid("stale-while-revalidate"),
        "error-window": invalid("stale-if-error"),
        "stale": age is not None
        and lifetime is not None
        and age > lifetime
        and not {"stale-if-error", "stale-while-revalidate", "s-maxage"} & directives.keys(),
        "very-long": "html" in mime and (lifetime or 0) > 7 * DAY,
        "expires": "expires" in h and h["expires"] not in ("0", "-1") and date(h["expires"]) is None,
        "etag": "etag" in h and not re.fullmatch(r'(?:W/)?"[!#-\x7e\x80-\xff]*"', h["etag"]),
        "etag-duplicate": len(set(fields["etag"])) > 1,
        "vary-all": "*" in vary,
        "vary-repeat": repeated(vary),
        "encoding-key": cacheable and encoded and not {"*", "accept-encoding"}.intersection(vary),
        "language-key": shared
        and "content-language" in h
        and "alternates" in h
        and not {"*", "accept-language"}.intersection(vary),
        "revalidation-cost": "no-cache" in directives
        and code == 200
        and not {"etag", "last-modified"} & h.keys(),
    }


def delivery(lines, code, body, eof, now, cfg):
    fields = defaultdict(list)
    for line in lines[1:]:
        key, sep, value = line.partition(":")
        if sep:
            fields[key.strip().lower()].append(value.strip())
    h = {key: v[-1] for key, v in fields.items()}
    content = h.get("content-type", "").lower()
    mime = content.split(";")[0].strip()
    charsets = [s.strip().strip('"') for s in re.findall(r"(?:^|;)\s*charset\s*=\s*([^;]+)", content)]
    try:
        unknown = any(not codecs.lookup(c).name for c in charsets)
    except (LookupError, ValueError):
        unknown = True
    lengths = [integer(v.strip()) for entry in fields["content-length"] for v in entry.split(",")]
    length = lengths[0] if lengths and len(set(lengths)) == 1 else None
    transfer = tokens(fields["transfer-encoding"])
    encoded = any(t != "identity" for t in tokens(fields["content-encoding"]))
    part = re.fullmatch(r"bytes (\d{1,18})-(\d{1,18})/(\d{1,18}|\*)", h.get("content-range", ""), re.I)
    start, end, size = (int(part[1]), int(part[2]), integer(part[3])) if part else (0, 0, None)
    stamp = date(h.get("date", ""))
    modified = date(h.get("last-modified", ""))
    age = integer(h.get("age", "0"))
    retry = h.get("retry-after", "")
    when = date(retry)
    delay = integer(retry)
    if when is not None and delay is None:
        delay = when - (stamp if stamp is not None else now)
    interval = (
        timing.interval(cfg)
        if cfg.get("schedule_mode") == "interval"
        else cfg.get("schedule_days", 1) * DAY
    )
    wire = {
        "no-type": 200 <= code < 300 and "content-type" not in h and (body or (length or 0) > 0),
        "invalid-type": "content-type" in h and not re.fullmatch(r"[^/;\s]+/[^/;\s]+", mime),
        "type-conflict": len({v.lower() for v in fields["content-type"]}) > 1,
        "charset-conflict": len(set(charsets)) > 1,
        "charset-invalid": unknown,
        "html-mismatch": mime
        and "html" not in mime
        and re.match(rb"\s*<(?:html\b|!doctype\s+html\b)", body[:512], re.I),
        "empty-html": code == 200 and "html" in mime and length == 0 and not transfer,
        "too-large": "html" in mime and (length or 0) > 2 * 1024 * 1024,
        "bad-length": None in lengths,
        "different-lengths": len(set(lengths) - {None}) > 1,
        "short-body": eof
        and not transfer
        and length is not None
        and len(body) < length <= 32768
        and code >= 200
        and code not in (204, 304)
        and ("html" in mime or not mime or code == 400),
        "length-on-empty": code == 204 and (length or 0) > 0,
        "transfer-length": transfer and lengths,
        "chunk-order": "chunked" in transfer and transfer[-1] != "chunked",
        "chunk-repeat": transfer.count("chunked") > 1,
        "old-transfer": lines[0].startswith("HTTP/1.0 ") and transfer,
        "unsupported-compression": encoded,
        "conflicting-connection": {"close", "keep-alive"}.issubset(tokens(fields["connection"])),
        "partial-without-range": code == 206
        and mime != "multipart/byteranges"
        and "content-range" not in h,
        "range-on-full": code == 200 and "content-range" in h,
        "range-order": end < start,
        "range-size": size is not None and end >= size,
        "range-length": part and length is not None and end >= start and end - start + 1 != length,
        "missing-allow": code == 405 and "allow" not in h,
        "invalid-retry": "retry-after" in h and delay is None,
        "expired-retry": when is not None and stamp is not None and when < stamp,
        "retry-schedule": cfg.get("scheduled") and code in (429, 503) and (delay or 0) > interval,
        "missing-challenge": code == 401 and not h.get("www-authenticate"),
        "bad-date": "date" in h and stamp is None,
        "clock-skew": stamp is not None and age is not None and abs(stamp + age - now) > 600,
        "duplicate-date": len(set(fields["date"])) > 1,
        "modified-future": modified is not None and stamp is not None and modified > stamp + 60,
        "bad-modified": "last-modified" in h and modified is None,
        "stale-warning": any(re.match(r"11[01]\s", v) for v in fields["warning"]),
    }
    return {"wire": positive(wire), "cache": positive(cache_fields(fields, mime, code, encoded))}


def window(der):
    cert = x509.load_der_x509_certificate(der)
    return [int(cert.not_valid_before_utc.timestamp()), int(cert.not_valid_after_utc.timestamp())]


def redirect_reason(current, location):
    if not location:
        return "empty"
    try:
        src = urlsplit(current)
        dest = urlsplit(urljoin(current, location))
        if dest.scheme not in ("http", "https"):
            return "scheme"
        if src.scheme == "https" and dest.scheme == "http":
            return "downgrade"
        if dest.hostname != src.hostname:
            return "external"
        if dest.query:
            return "parameters"
    except ValueError:
        pass
    return "restricted"


def markup(soup):
    """Static hints only. Missing dynamic content is never a confirmed failure."""
    tags = soup.find_all(True)
    ids = [t["id"] for t in tags if t.get("id")]
    valid = set(ids)
    anchors = valid | {t["name"] for t in soup.find_all("a", attrs={"name": True})}
    labels = {t["for"] for t in soup.find_all("label", attrs={"for": True}) if t.get_text(strip=True)}
    titles = [t for t in soup.find_all("title") if not t.find_parent(["svg", "math"])]
    meta = soup.find_all("meta")
    views = [t.get("content", "").lower() for t in meta if t.get("name", "").lower() == "viewport"]
    times = [
        re.fullmatch(r"\s*(\d{1,8})\s*(?:;\s*(?:url\s*=\s*)?(.+))?", t.get("content", ""), re.I)
        for t in meta
        if t.get("http-equiv", "").lower() == "refresh"
    ]
    headings = soup.find_all(re.compile("^h[1-6]$"))
    levels = [int(t.name[-1]) for t in headings]
    scripts = [
        (t["src"], t.get("type", ""), t.has_attr("async"), t.has_attr("defer"), t.has_attr("nomodule"))
        for t in soup.find_all("script")
        if t.get("src")
    ]
    charset = {t["charset"].lower().strip() for t in meta if t.get("charset")}
    for t in meta:
        if t.get("http-equiv", "").lower() == "content-type" and (
            m := re.search(r"charset\s*=\s*([a-z0-9_-]+)", t.get("content", ""), re.I)
        ):
            charset.add(m[1].lower())

    def named(t):
        return (
            t.get("aria-label", "").strip()
            or t.get("aria-labelledby", "").strip()
            or t.get("title", "").strip()
        )

    def content(t):
        return (
            named(t)
            or t.get_text(strip=True)
            or any(i.get("alt", "").strip() or named(i) for i in t.find_all(["img", "svg"]))
        )

    def dangling(attr):
        return any(x not in valid for t in tags if t.has_attr(attr) for x in t[attr].split())

    def visible(t):
        return not (
            t.has_attr("hidden")
            or t.get("aria-hidden") == "true"
            or t.find_parent(["template", "noscript"])
            or t.find_parent(hidden=True)
        )

    controls = [t for t in soup.find_all(["input", "textarea", "select"]) if visible(t)]
    return {
        "no-title": not titles,
        "blank-title": any(not t.get_text(strip=True) for t in titles),
        "titles": len(titles) > 1,
        "language": not (soup.html.get("lang", "").strip() or soup.html.get("xml:lang", "").strip()),
        "viewport": not views,
        "zoom": any(
            re.search(
                r"\buser-scalable\s*=\s*(?:no|0)\b|\bmaximum-scale\s*=\s*(?:0(?:\.\d+)?|1(?:\.0+)?)(?:\s|$|[,;])",
                v,
            )
            for v in views
        ),
        "viewports": len(views) > 1,
        "refresh": any(m and int(m[1]) < 30 and not m[2] for m in times),
        "meta-redirect": any(m and m[2] for m in times),
        "ids": repeated(ids),
        "labels": any(t["for"] not in valid for t in soup.find_all("label", attrs={"for": True})),
        "names": any(
            t.get("type", "").lower() not in ("hidden", "submit", "button", "image", "reset")
            and not named(t)
            and t.get("id") not in labels
            and not t.find_parent("label")
            for t in controls
        ),
        "password": any(
            t.get("type", "").lower() == "password" and not t.get("autocomplete") for t in controls
        ),
        "image-alt": any(
            visible(t)
            and not t.has_attr("alt")
            and t.get("role") not in ("none", "presentation")
            and not named(t)
            for t in soup.find_all("img")
        ),
        "image-button": any(
            t.get("type", "").lower() == "image" and not t.get("alt") and not named(t) for t in controls
        ),
        "iframe": any(visible(t) and not named(t) for t in soup.find_all(["iframe", "frame"])),
        "button": any(visible(t) and not content(t) for t in soup.find_all("button")),
        "empty-link": any(visible(t) and not content(t) for t in soup.find_all("a", href=True)),
        "broken-fragment": any(
            re.fullmatch(r"#[\w.-]+", t["href"])
            and t["href"][1:] not in anchors
            and t["href"].lower() != "#top"
            for t in soup.find_all("a", href=True)
        ),
        "heading-skip": any(b > a + 1 for a, b in zip(levels, levels[1:])),
        "empty-heading": any(visible(t) and not content(t) for t in headings),
        "main": sum(visible(t) for t in tags if t.name == "main" or t.get("role") == "main") > 1,
        "positive-tab": any(re.fullmatch(r"\+?0*[1-9]\d*", t.get("tabindex", "").strip()) for t in tags),
        "dialog": any(
            not named(t)
            for t in tags
            if t.name == "dialog" or t.get("role") in ("dialog", "alertdialog")
        ),
        "aria-label-ref": dangling("aria-labelledby"),
        "aria-description-ref": dangling("aria-describedby"),
        "aria-control-ref": dangling("aria-controls"),
        "table": any(
            t.get("role") not in ("presentation", "none")
            and t.find("td")
            and not t.find("th")
            and len(t.find_all("tr", limit=3)) >= 3
            for t in soup.find_all("table")
        ),
        "nested-action": bool(soup.select_one("a[href] button, button a[href]")),
        "media": any(
            not t.find("track", kind="captions") for t in soup.find_all("video", controls=True)
        ),
        "autoplay": any(
            not t.has_attr("muted") for t in soup.find_all(["audio", "video"], autoplay=True)
        ),
        "base": len(soup.find_all("base", href=True)) > 1,
        "charset": len(charset) > 1,
        "empty-source": any(not t["src"].strip() for t in soup.find_all(["img", "script"], src=True)),
        "dupe-script": repeated(scripts),
        "canonical": len(
            {t.get("href") for t in soup.find_all("link", rel="canonical") if t.get("href")}
        )
        > 1,
    }


def save(db, sid, old, hit, stamp):
    facts = dict(hit.get("facts") or {})
    previous = {}
    if old and old["state"] == "online" and old["url"] == hit["url"]:
        row = db.execute("SELECT data FROM web_facts WHERE site=?", (sid,)).fetchone()
        if row:
            previous = json.loads(row[0])
    if "cert" in facts:
        facts["observed"] = stamp
        same = old and old["landing"] == hit.get("landing", "")
        prior = previous.get("cert") if same else None
        facts["since"] = previous.get("since", stamp) if prior == facts["cert"] else stamp
        if prior and prior != facts["cert"]:
            facts["prior"] = prior
    if hit["code"] in (302, 303, 307):
        facts["temporary"] = previous.get("temporary", 0) + 1
    if facts:
        db.execute("INSERT OR REPLACE INTO web_facts VALUES(?,?)", (sid, json.dumps(facts)))
    else:
        db.execute("DELETE FROM web_facts WHERE site=?", (sid,))
