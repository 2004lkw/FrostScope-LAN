"""Input validation shared by scheduling, one-off jobs, exclusions and import."""

import re
from bisect import bisect_right
from ipaddress import IPv4Address, IPv4Network
from urllib.parse import urlsplit

from . import catalog, timing

LAN = tuple(IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
DEFAULTS = {
    "ranges": "192.168.50.1-192.168.50.254",
    "map_networks": "",
    "ports": "80, 443, 3000, 5000, 5001, 8000, 8006, 8080, 8081, 8096, 8123, 8443, 9000, 9090, 9443, 10000",
    "exclude": "",
    "interval": 60,
    "interval_seconds": 0,
    "schedule_mode": "interval",
    "schedule_days": 1,
    "schedule_time": "09:00",
    "schedule_zone": "",
    "scheduled": True,
    "homepage": True,
    "previews": True,
    "screenshot_mode": "scan",
    "screenshot_hours": 24,
    "screenshot_auto_trust": False,
    "pihole": False,
    "unifi": False,
    "services": False,
    "ping": True,
    "reverse_dns": True,
    "service_devices": "",
    "service_checks": {},
    "ssh": 22,
    "telnet": 23,
    "rdp": 3389,
    "snmp": 161,
    "misses": 2,
    "timeout": 900,
    "workers": 40,
}
# A request to a raw printer port can print garbage.
SKIP = {9100, 9101, 9102}
MAX_CHECKS = 135000


def private(value):
    ip = IPv4Address(str(value))
    if not any(ip in net for net in LAN):
        raise ValueError("Only private LAN IPv4 addresses are supported.")
    return ip


def items(value):
    if not isinstance(value, str) or len(value) > 8192:
        raise ValueError("Invalid list.")
    return [s for s in re.split(r"[\s,]+", value.strip()) if s]


def map_prefixes(value, *, roots_only=False):
    """Canonical IPv4 boundaries for inventory only. Never expand a prefix to hosts."""
    parts = items(value)
    if any("/" not in part for part in parts):
        raise ValueError("Enter network map boundaries in IPv4 CIDR notation.")
    try:
        nets = sorted({IPv4Network(part, strict=False) for part in parts})
    except ValueError:
        raise ValueError("Check the network map CIDRs. Use an IPv4 address and prefix length.") from None
    if not roots_only:
        return nets
    roots = []
    for net in nets:
        if not roots or not net.subnet_of(roots[-1]):
            roots.append(net)
    return roots


class Inventory:
    """Membership test for saved inventory records, independent of active checks."""

    def __init__(self, cfg):
        self.targets = ips(cfg["ranges"])
        self.prefixes = map_prefixes(cfg.get("map_networks", ""), roots_only=True)
        self.starts = [int(n.network_address) for n in self.prefixes]
        self.excluded = blocked(cfg["exclude"])

    def __contains__(self, ip):
        if (ip, None) in self.excluded:
            return False
        if ip in self.targets:
            return True
        try:
            address = IPv4Address(ip)
        except ValueError:
            return False
        i = bisect_right(self.starts, int(address)) - 1
        return i >= 0 and address in self.prefixes[i]


def map_boundaries(cfg):
    # Unmasked IPs and ranges keep the traditional address pages in the UI.
    masks = [p for p in items(cfg["ranges"]) if "/" in p]
    masks.extend(items(cfg.get("map_networks", "")))
    return [str(net) for net in map_prefixes(",".join(masks))]


def ips(value):
    result = set()
    for part in items(value):
        if "/" in part:
            net = IPv4Network(part, strict=False)
            a, b = private(net.network_address), private(net.broadcast_address)
        else:
            start, sep, end = part.partition("-")
            if sep and not end:
                raise ValueError("Complete both ends of the IP range.")
            a, b = private(start), private(end or start)
        if not 0 <= int(b) - int(a) < 4096:
            raise ValueError("Use ascending ranges of up to 4,096 addresses.")
        result.update(str(IPv4Address(i)) for i in range(int(a), int(b) + 1))
        if len(result) > 4096:
            raise ValueError("Select up to 4,096 local addresses.")
    if not result:
        raise ValueError("Enter an IP address, IP range or CIDR network.")
    return result


def ports(value):
    result = set()
    for part in items(value):
        if not re.fullmatch(r"\d{1,5}(-\d{1,5})?", part):
            raise ValueError("Use port numbers or ranges like 8000-8010.")
        start, _, end = part.partition("-")
        if not 1 <= int(start) <= int(end or start) <= 65535 or int(end or start) - int(start) >= 256:
            raise ValueError("Choose 1–256 ports between 1 and 65535.")
        result.update(range(int(start), int(end or start) + 1))
    if result & SKIP:
        raise ValueError("Raw printer ports 9100–9102 are reserved to avoid unintended printing.")
    if not 1 <= len(result) <= 256:
        raise ValueError("Select 1–256 web ports.")
    return result


def blocked(value):
    deny = set()
    for pair in items(value):
        address, sep, number = pair.partition(":")
        if sep:
            if not number.isdecimal() or not 1 <= int(number) <= 65535:
                raise ValueError("Exclusions accept an IP or an IP:port.")
            deny.add((str(private(address)), int(number)))
        else:
            deny.update((i, None) for i in ips(address))
        if len(deny) > 8192:
            raise ValueError("Too many exclusions.")
    return deny


def validate(cfg):
    if cfg.get("screenshot_mode") == "hover":
        cfg = dict(cfg, screenshot_mode="scan")
    if cfg.get("screenshot_mode") not in ("scan", "manual", "off"):
        raise ValueError("Choose a screenshot mode.")
    for k, v in DEFAULTS.items():
        if type(cfg.get(k)) is not type(v):
            raise ValueError("Invalid setting: " + k)
    cfg = dict(cfg, map_networks="\n".join(map(str, map_prefixes(cfg["map_networks"]))))
    map_boundaries(cfg)
    for k, lo, hi in (
        ("interval", 0, 43200),
        ("screenshot_hours", 0, 720),
        ("timeout", 250, 5000),
        ("workers", 1, 48),
        ("misses", 1, 10),
    ):
        if not lo <= cfg[k] <= hi:
            raise ValueError(f"{k} must be between {lo} and {hi}.")
    timing.validate(cfg)
    for kind in catalog.LEGACY:
        if cfg[kind] != 0:
            catalog.check_port(cfg[kind])
    if cfg["service_checks"]:
        catalog.validate(cfg["service_checks"])
    cfg = {**cfg, "service_checks": catalog.validate(catalog.configured(cfg))}
    devices = {str(private(address)) for address in items(cfg["service_devices"])}
    if len(devices) > 256 or (cfg["services"] and not devices <= ips(cfg["ranges"])):
        raise ValueError("Add up to 256 individual device IPs inside the saved network scope.")
    if cfg["services"] and not catalog.enabled(cfg):
        raise ValueError("Choose a service port or turn off Services.")
    plan(cfg)
    return {k: cfg[k] for k in DEFAULTS}


def plan(cfg, target=None):
    allowed = ips(cfg["ranges"])
    selected = ips(target["ranges"]) if target else allowed
    if not selected <= allowed:
        raise ValueError("The target must be inside your configured home networks.")
    numbers = ports((target or cfg)["ports"])
    deny = blocked(cfg["exclude"])
    if len(selected) * len(numbers) > MAX_CHECKS:
        raise ValueError("Reduce this job to 135,000 address and port combinations or fewer.")
    ordered = sorted(selected, key=IPv4Address)
    return [
        (ip, p)
        for p in sorted(numbers)
        for ip in ordered
        if (ip, None) not in deny and (ip, p) not in deny
    ]


def weburl(value, allowed):
    u = urlsplit(value)
    if (
        u.scheme not in ("http", "https")
        or u.hostname not in allowed
        or u.username is not None
        or u.password is not None
        or u.query
        or u.fragment
        or u.port == 0
        or u.port in SKIP
        or len(value) > 512
        or re.search(r"[\x00-\x20\\;]", value)
    ):
        raise ValueError("Only local HTTP(S) links without credentials or query strings are accepted.")
    return u
