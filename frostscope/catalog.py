"""Names and defaults for the existing known-device availability checks."""

import re

# The first four are also settings keys used by older releases. A zero there means off.
LEGACY = ("ssh", "telnet", "rdp", "snmp")
PRESETS = {
    "ssh": ("SSH", 22),
    "telnet": ("Telnet", 23),
    "rdp": ("RDP", 3389),
    "snmp": ("SNMPv3", 161),
    "iis": ("IIS (HTTP)", 80),
    "iis_tls": ("IIS (HTTPS)", 443),
    "ldap": ("LDAP", 389),
    "ldaps": ("LDAPS", 636),
    "dns": ("DNS", 53),
    "ftp": ("FTP", 21),
    "imap": ("IMAP", 143),
    "imaps": ("IMAPS", 993),
    "ipp": ("IPP", 631),
    "mqtt": ("MQTT", 1883),
    "mqtt_tls": ("MQTT over TLS", 8883),
    "mysql": ("MySQL", 3306),
    "nfs": ("NFS", 2049),
    "pop3": ("POP3", 110),
    "pop3s": ("POP3S", 995),
    "postgres": ("PostgreSQL", 5432),
    "smb": ("SMB", 445),
    "smtp": ("SMTP", 25),
    "submission": ("Mail submission", 587),
    "sqlserver": ("SQL Server", 1433),
    "vnc": ("VNC", 5900),
}
ALIASES = {"http": "iis", "https": "iis_tls", "snmpv3": "snmp", "mssql": "sqlserver"}
MAX_ENABLED = 32
MAX_CUSTOM = 32


def label(kind):
    # The custom name is part of the stored identity, so deleting a row keeps history legible.
    return PRESETS[kind][0] if kind in PRESETS else kind.removeprefix("tcp:")


def transport(kind):
    return "UDP" if kind == "snmp" else "TCP"


def resolve(name):
    if not isinstance(name, str):
        raise ValueError("Enter a service name.")
    name = " ".join(name.split())
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._()+/-]{0,39}", name):
        raise ValueError("Use a service name of up to 40 characters, starting with a letter or digit.")
    key = name.casefold()
    for kind, (title, _) in PRESETS.items():
        if key in (kind, title.casefold()):
            return kind
    return ALIASES.get(key, "tcp:" + name)


def check_port(port):
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("Enter a port from 1 to 65535.")
    if port in (9100, 9101, 9102):
        raise ValueError("Raw printer ports 9100–9102 are reserved.")
    return port


def verify(name, port):
    """Validate a definition only. Verification never contacts a device."""
    kind = resolve(name)
    if port is None and kind in PRESETS:
        port = PRESETS[kind][1]
    return dict(kind=kind, name=label(kind), port=check_port(port), transport=transport(kind))


def configured(cfg):
    """Read existing ports, including the pre-table format, without mutating defaults."""
    saved = cfg.get("service_checks", {})
    result = {}
    for kind, (_, default) in PRESETS.items():
        row = saved.get(kind, {})
        if kind in LEGACY:
            port = cfg[kind]
            result[kind] = dict(port=port or row.get("port", default), enabled=bool(port))
        else:
            result[kind] = dict(port=row.get("port", default), enabled=row.get("enabled", False))
    result.update((k, v) for k, v in saved.items() if k not in PRESETS)
    return result


def enabled(cfg):
    return {k: row["port"] for k, row in configured(cfg).items() if row["enabled"]}


def validate(checks):
    if not isinstance(checks, dict) or len(checks) > len(PRESETS) + MAX_CUSTOM:
        raise ValueError(f"Save up to {MAX_CUSTOM} custom services.")
    if not PRESETS.keys() <= checks.keys():
        raise ValueError("The service table is incomplete. Reload Settings and try again.")
    names = set()
    used = {}
    for kind, row in checks.items():
        if kind not in PRESETS and (not kind.startswith("tcp:") or resolve(label(kind)) != kind):
            raise ValueError("Choose a preset or add a custom TCP service.")
        if kind.casefold() in names:
            raise ValueError("Use a unique name for each service.")
        names.add(kind.casefold())
        if (
            not isinstance(row, dict)
            or set(row) != {"port", "enabled"}
            or type(row["enabled"]) is not bool
        ):
            raise ValueError("Invalid service selection.")
        port = check_port(row["port"])
        if row["enabled"]:
            key = (transport(kind), port)
            if key in used:
                raise ValueError(f"{key[0]} port {port} is already enabled for {used[key]}.")
            used[key] = label(kind)
    if len(used) > MAX_ENABLED:
        raise ValueError(f"Enable up to {MAX_ENABLED} services at a time.")
    return checks


def merge(old, incoming):
    cfg = {**old, **incoming}
    if "service_checks" in incoming:
        checks = validate(incoming["service_checks"])
        for kind in LEGACY:
            cfg[kind] = checks[kind]["port"] if checks[kind]["enabled"] else 0
    return cfg


def options(db, cfg):
    history = {row[0] for row in db.execute("SELECT DISTINCT kind FROM all_services")}
    checks = configured(cfg)
    return [
        dict(kind=k, name=label(k), transport=transport(k), preset=k in PRESETS, history=k in history)
        for k in [*checks, *sorted(history - checks.keys())]
    ]
