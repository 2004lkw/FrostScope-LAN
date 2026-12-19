"""Read-only access to the local UniFi Network integration API."""

import hashlib
import hmac
import http.client
import json
import re
import secrets
import ssl
import time
from urllib.parse import urlsplit

from . import dns_records, scope, sightings
from . import unifi_wifi as wifi

BASE = "/proxy/network/integration/v1"


class Unavailable(Exception):
    """Only safe, fixed diagnostic messages may leave this module."""


def origin(value):
    try:
        value = value.strip()
        if re.search(r"[\s?#@\\\x00-\x1f]", value):
            raise ValueError
        u = urlsplit(value if "://" in value else "https://" + value)
        if u.scheme != "https" or u.path.rstrip("/") or u.netloc.endswith(":") or u.port == 0:
            raise ValueError
        ip = scope.private(u.hostname)
        if u.port in scope.SKIP:
            raise ValueError
        return f"https://{ip}" + (f":{u.port}" if u.port and u.port != 443 else "")
    except (ValueError, TypeError, AttributeError):
        raise ValueError(
            "Enter the local console's private IPv4 address and optional HTTPS port."
        ) from None


def candidate(servers, data):
    old = next((s for s in servers if s["id"] == data.get("id")), {})
    if data.get("id") is not None and not old:
        raise ValueError("Console no longer available.")
    address = origin(data.get("address"))
    if any(s["address"] == address and s != old for s in servers):
        raise ValueError("This console is already registered.")
    name, pin, key = data.get("name"), data.get("fingerprint", ""), data.get("key", "")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80 or not name.isprintable():
        raise ValueError("Enter a location or console name of up to 80 characters.")
    if not isinstance(pin, str) or not isinstance(key, str):
        raise ValueError("Invalid console settings.")
    pin = pin.strip().replace(":", "").lower()
    if pin and not re.fullmatch("[0-9a-f]{64}", pin):
        raise ValueError("Enter the SHA-256 fingerprint of the console's HTTPS certificate.")
    same = old.get("address") == address and old.get("fingerprint") == pin
    key = key.strip() or (old["key"] if same else "")
    if not re.fullmatch(r"[!-~]{1,2048}", key):
        raise ValueError("Enter the local Network API key for this console and certificate.")
    return dict(
        id=old["id"] if same else secrets.token_hex(12),
        name=name.strip(),
        address=address,
        key=key,
        fingerprint=pin,
    )


def request(address, pin="", path=None, key=None, *, station_site=None):
    # A fingerprint lookup stops at the TLS handshake. For API calls, the connection
    # must pass the system trust store or match the independently supplied pin.
    endpoint = BASE + path if path is not None else None
    if station_site is not None:
        if path is not None or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", station_site):
            raise Unavailable("Invalid site reference.")
        endpoint = f"/proxy/network/api/s/{station_site}/stat/sta"
    u = urlsplit(origin(address))
    context = ssl.create_default_context()
    if pin or endpoint is None:
        context.check_hostname = False
        context.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=6, context=context)
    try:
        conn.connect()
        digest = hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest()
        if endpoint is None:
            return digest
        if pin and not hmac.compare_digest(pin, digest):
            raise Unavailable("Certificate changed. Check the console fingerprint.")
        conn.auto_open = False
        conn.request("GET", endpoint, headers={"X-API-Key": key, "Accept": "application/json"})
        reply = conn.getresponse()
        if reply.status in (401, 403):
            raise Unavailable("Access denied. Check the local Network API key and permissions.")
        if reply.status != 200:
            raise Unavailable(f"Network API returned HTTP {reply.status}.")
        data = reply.read(4 * 1024 * 1024 + 1)
        if len(data) > 4 * 1024 * 1024:
            raise Unavailable("Network API page too large.")
        return json.loads(data)
    except ssl.SSLCertVerificationError:
        raise Unavailable("Certificate untrusted. Verify the console SHA-256 fingerprint.") from None
    except (OSError, http.client.HTTPException):
        raise Unavailable("Cannot reach the console over HTTPS.") from None
    except (ValueError, RecursionError):
        raise Unavailable("Unexpected Network API response.") from None
    finally:
        conn.close()


def pages(server, path, deadline):
    offset = 0
    while True:
        if time.monotonic() > deadline:
            raise Unavailable("Console refresh timed out.")
        page = request(
            server["address"], server["fingerprint"], f"{path}?offset={offset}&limit=100", server["key"]
        )
        if not isinstance(page, dict) or page.get("offset", offset) != offset:
            raise Unavailable("Unexpected Network API pagination.")
        data, total = page.get("data"), page.get("totalCount")
        if (
            not isinstance(data, list)
            or not all(isinstance(x, dict) for x in data)
            or type(total) is not int
            or total < 0
        ):
            raise Unavailable("Unexpected Network API response.")
        yield from data
        offset += len(data)
        if offset >= total:
            return
        if not data:
            raise Unavailable("Incomplete Network API response.")


def label(row, field):
    value = row.get(field)
    return value.strip()[:128] if isinstance(value, str) else ""


def device(item, adopted, allowed):
    ip = label(item, "ipAddress")
    if ip not in allowed:
        return None
    mac = wifi.mac(item.get("macAddress"))
    kind = "Infrastructure" if adopted else label(item, "type").title() or "Client"
    if kind in ("Wifi", "Wi-Fi", "Wlan"):
        kind = "Wireless"
    positive = label(item, "state") == "ONLINE" if adopted else True
    return dict(
        ip=ip,
        name=label(item, "name"),
        kind=kind,
        mac=mac,
        model=label(item, "model"),
        firmware=label(item, "firmwareVersion"),
        connected=label(item, "connectedAt"),
        identity=mac or label(item, "id") or kind,
        positive=positive,
        **({"wifi": wifi.reading(item)} if kind == "Wireless" else {}),
    )


def policies(items, allowed):
    table = {}
    for item in items:
        if item.get("enabled") is not True:
            continue
        try:
            name = dns_records.hostname(label(item, "domain"))
            if item.get("type") in ("A", "A_RECORD"):
                ip = str(scope.private(label(item, "ipv4Address")))
                table.setdefault((name, "A"), set()).add(ip)
            if item.get("type") in ("CNAME", "CNAME_RECORD"):
                alias = dns_records.hostname(label(item, "targetDomain"))
                table.setdefault((name, "CNAME"), set()).add(alias)
        except ValueError:
            continue
    return {
        (ip, name)
        for (name, kind), values in table.items()
        for value in values
        for ip in sightings.resolve(table, (name, kind, value))
        if ip in allowed
    }


def client_stats(server, reference, clients):
    if not isinstance(reference, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", reference):
        raise Unavailable("The console did not provide a site reference.")
    result = request(server["address"], server["fingerprint"], key=server["key"], station_site=reference)
    if not isinstance(result, dict):
        raise Unavailable("Unexpected client statistics response.")
    meta = result.get("meta", {})
    data = result.get("data")
    if (
        not isinstance(meta, dict)
        or meta.get("rc", "ok") != "ok"
        or not isinstance(data, list)
        or not all(isinstance(x, dict) for x in data)
    ):
        raise Unavailable("Client statistics unavailable on this site.")
    wifi.supplement(clients, data)


def fetch(server, allowed):
    deadline = time.monotonic() + 120
    sites = []
    pending_stats = []
    warnings = set()
    for site in pages(server, "/sites", deadline):
        sid = label(site, "id")
        if not re.fullmatch("[A-Za-z0-9_-]+", sid):
            raise Unavailable("Unexpected site identifier.")
        base = f"/sites/{sid}"
        clients = list(pages(server, base + "/clients", deadline))
        items = [device(item, False, allowed) for item in clients]
        matched = [d for d in items if d]
        if any(wifi.needs_station(d) for d in matched):
            pending_stats.append((site.get("internalReference"), matched))
        try:
            adopted = list(pages(server, base + "/devices", deadline))
            items.extend(device(item, True, allowed) for item in adopted)
        except Unavailable as e:
            warnings.add("Infrastructure unavailable. " + str(e))
        try:
            dns = policies(pages(server, base + "/dns/policies", deadline), allowed)
        except Unavailable as e:
            warnings.add("DNS policies unavailable. " + str(e))
            dns = set()
        sites.append(
            dict(id=sid, name=label(site, "name") or sid, devices=[d for d in items if d], dns=dns)
        )
    if not sites:
        raise Unavailable("The API key has no visible Network sites.")
    # Keep the primary inventory usable even if optional station data is restricted.
    for reference, matched in pending_stats:
        if time.monotonic() > deadline:
            warnings.add("Wi-Fi details timed out.")
            break
        try:
            client_stats(server, reference, matched)
        except Unavailable as e:
            warnings.add("Optional Wi-Fi details unavailable. " + str(e))
    return sites, " ".join(sorted(warnings))
