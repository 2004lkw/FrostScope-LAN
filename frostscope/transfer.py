"""Portable, offline directory exports and a strictly local CSV importer."""

import csv
import io
import json
from datetime import datetime, timezone
from html import escape
from ipaddress import IPv4Address, IPv4Network

from flask import Response

from .scope import Inventory, ips, weburl
from .store import event, now, record, settings


def stamp(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds") if ts else ""


def download(filename, data, mime):
    return Response(
        data, mimetype=mime, headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


def csv_file(filename, lines):
    f = io.StringIO(newline="")
    writer = csv.writer(f)
    for row in lines:
        writer.writerow(
            [
                ("'" + s if s.lstrip().startswith(("=", "+", "-", "@")) else s)
                if isinstance(s, str)
                else s
                for s in row
            ]
        )
    return download(filename, "\ufeff" + f.getvalue(), "text/csv")


def matrix_file(view):
    nodes = view["nodes"]
    lines = [
        [
            "Name",
            "Type",
            "Value",
            "Status",
            "Held from sync",
            "Matched IPv4",
            "Last seen UTC",
            "Seen by",
            "In scope",
            "Check mapping",
            *[n["node"] + " (" + n["address"] + ")" for n in nodes],
        ]
    ]
    for r in view["records"]:
        slots = []
        for n in nodes:
            state = "Present" if n["slot"] in r["slots"] else "Missing"
            if any(n["slot"] in c["slots"] for c in r["clashes"]):
                state = "Conflict"
            if not n["online"]:
                state = "Last known " + state.lower() if n.get("last") else "Unknown"
            slots.append(state)
        lines.append(
            [
                r["name"],
                r["kind"],
                r["value"],
                r["status"],
                r["held"],
                ", ".join(r["addresses"]),
                stamp(r["last_seen"]),
                ", ".join(r["seen_by"]),
                r["tracked"],
                r["uncertain"],
                *slots,
            ]
        )
    return csv_file("frostscope-dns-records.csv", lines)


def dns_file(snap, fmt):
    data = json.loads(snap["records"])
    name = f"frostscope-dns-{snap['id']}"
    if fmt == "csv":
        lines = [["Server", "Captured UTC", "Type", "Record"]]
        for key, records in data.items():
            lines.extend([snap["address"], stamp(snap["ts"]), key, v] for v in records)
        return csv_file(name + ".csv", lines)
    obj = {"server": snap["address"], "name": snap["node"], "captured": stamp(snap["ts"]), "dns": data}
    return download(name + ".json", json.dumps(obj, indent=2), "application/json")


WEBSITE_FIELDS = [
    "IP address",
    "Port",
    "Endpoint",
    "Website",
    "HTTP status of website",
    "Content type of website",
    "Verified page (2xx)",
    "Page title or device",
    "HTTP status at /",
    "Content type at /",
    "Status",
    "First seen",
    "Last seen",
    "Last checked",
    "Response ms",
    "Excluded",
    "Label",
    "Category",
    "Notes",
    "Favorite",
    "Reverse DNS",
    "DNS state",
]
SERVICE_FIELDS = [
    "Device",
    "Service",
    "Port",
    "Transport",
    "Last result",
    "First seen",
    "Last seen",
    "Checked",
    "Monitored",
    "Excluded",
    "Reverse DNS",
    "DNS state",
]
REPORT_FIELDS = {
    "websites": WEBSITE_FIELDS,
    "services": SERVICE_FIELDS,
    "network": [
        "IP address",
        "Status",
        "Ping",
        "Ping ms",
        "Last ping check",
        "Last reply",
        "Web ports",
        "Responding services",
        "Excluded",
        "Reverse DNS",
        "DNS state",
        "Pi-hole names",
        "Custom names",
        "Categories",
        "First seen",
        "Last seen",
        "Snapshot scan",
        "Snapshot UTC",
        "Device name",
        "Imported name",
    ],
    "runs": [
        "Scan ID",
        "Mode",
        "Started",
        "Ended",
        "Status",
        "Networks",
        "Ports",
        "Planned",
        "Completed",
        "Web responses",
        "New websites",
        "Service checks",
        "Service responses",
        "Ping checks",
        "Ping replies",
        "Ping unavailable",
        "Message",
    ],
    "activity": ["Event ID", "Time", "Event", "IP address", "Port", "Custom name", "Message"],
}


def export(sites, fmt, columns=None):
    data = [
        [
            s["ip"],
            s["port"],
            s["url"],
            s["landing"] or s["url"],
            s["landing_code"] or (s["code"] if not s["landing"] else ""),
            s["landing_mime"] or (s["mime"] if not s["landing"] else ""),
            s["landing"]
            if s["landing"] and (s["landing_code"] or 200) < 300
            else (s["url"] if 200 <= s["code"] < 300 else ""),
            s["title"],
            s["code"],
            s["mime"],
            s["state"],
            stamp(s["first"]),
            stamp(s["last"]),
            stamp(s["checked"]),
            s["latency"],
            bool(s["excluded"]),
            s["label"],
            s["category"],
            s["notes"],
            bool(s["favorite"]),
            s.get("hostname", ""),
            s.get("name_state", ""),
        ]
        for s in sites
    ]
    return table("websites", data, fmt, columns, (2, 3, 6))


def service_file(items, fmt, columns=None):
    data = [
        [
            s["ip"],
            s["protocol"],
            s["port"],
            s["transport"],
            s["state"],
            stamp(s["first"]),
            stamp(s["last"]),
            stamp(s["checked"]),
            s["monitored"],
            s["excluded"],
            s.get("hostname", ""),
            s.get("name_state", ""),
        ]
        for s in items
    ]
    return table("services", data, fmt, columns)


UNIFI_COLUMNS = [
    "UniFi locations",
    "UniFi names",
    "UniFi MAC",
    "UniFi DNS",
    "UniFi last seen UTC",
    "UniFi notes",
    "UniFi Wi-Fi band",
    "UniFi signal (dBm)",
    "UniFi signal (1-5)",
    "MAC vendor",
    "IEEE prefix",
]


def report_fields(unifi=False):
    return (
        {**REPORT_FIELDS, "network": REPORT_FIELDS["network"] + UNIFI_COLUMNS}
        if unifi
        else REPORT_FIELDS
    )


def extra_fields(host):
    item = host.get("unifi", {})
    devices = item.get("devices", [])
    dns = item.get("dns", [])

    radios = [d for d in devices if d["live"] and d.get("wifi")]

    def wifi_field(key):
        if len(radios) == 1:
            return radios[0]["wifi"].get(key, "")
        return ", ".join(
            f"{d['mac'] or d['name'] or d['location']} · {d['wifi'][key]}"
            for d in radios
            if key in d["wifi"]
        )

    def labels(items, key):
        return ", ".join(sorted({r[key] for r in items if r[key]}))

    def mac_field(key):
        def display(value):
            return f"{value}/{4 * len(value)}" if key == "prefix" else value

        pairs = sorted({(d["mac"], display(d[key])) for d in devices if d.get(key)})
        if len({d["mac"] for d in devices if d["mac"]}) == 1 and pairs:
            return pairs[0][1]
        return ", ".join(f"{mac} · {value}" for mac, value in pairs)

    return [
        labels(devices + dns, "location"),
        labels(devices, "name"),
        labels(devices, "mac"),
        labels(dns, "name"),
        stamp(max((r["last"] or 0 for r in devices), default=0)),
        ", ".join(item.get("warnings", [])),
        wifi_field("band"),
        wifi_field("dbm"),
        wifi_field("bars"),
        mac_field("vendor"),
        mac_field("prefix"),
    ]


def network_file(hosts, fmt, columns=None, subnet=None, snapshot=None, unifi=False):
    if subnet and subnet != "all":
        if not isinstance(subnet, str):
            raise ValueError("Choose an IPv4 network.")
        net = IPv4Network(subnet if "/" in subnet else subnet + ".0/24")
        hosts = [h for h in hosts if IPv4Address(h["ip"]) in net]
        if not hosts:
            raise ValueError("Choose a subnet within your configured network.")
    data = [
        [
            h["ip"],
            h["status"],
            h["ping"],
            h["latency"],
            stamp(h["checked"]),
            stamp(h["last"]),
            ", ".join(str(w["port"]) for w in h["web"]),
            ", ".join(f"{s['name']} {s['port']}/{s['transport']}" for s in h["services"]),
            h["excluded"],
            h.get("hostname", ""),
            h.get("name_state", ""),
            ", ".join(h.get("dns_aliases", [])),
            ", ".join(h.get("labels", [])),
            ", ".join(h.get("categories", [])),
            stamp(h.get("first_seen")),
            stamp(h.get("last_seen")),
            snapshot["run"] if snapshot else "",
            stamp(snapshot["ts"]) if snapshot else "",
            h.get("device_name", ""),
            h.get("imported_name", ""),
            *(extra_fields(h) if unifi else []),
        ]
        for h in hosts
    ]
    return table("network", data, fmt, columns, unifi=unifi)


def history_file(db, report, fmt, columns=None):
    if report == "runs":
        data = [
            [
                r["id"],
                r["mode"],
                stamp(r["started"]),
                stamp(r["ended"]),
                r["state"],
                r["ranges"],
                r["ports"],
                r["total"],
                r["done"],
                r["hits"],
                r["added"],
                r["service_checks"],
                r["service_hits"],
                r["pings"],
                r["replies"],
                r["ping_errors"],
                r["message"],
            ]
            for r in db.execute("SELECT * FROM runs ORDER BY id DESC")
        ]
    elif report == "activity":
        data = [
            [r["id"], stamp(r["ts"]), r["kind"], r["ip"], r["port"], r["label"], r["message"]]
            for r in db.execute(
                "SELECT e.*,s.ip,s.port,s.label FROM events e LEFT JOIN sites s ON s.id=e.site "
                "ORDER BY e.id DESC"
            )
        ]
    else:
        raise ValueError("Choose a valid report.")
    return table(report, data, fmt, columns)


def table(report, data, fmt, columns=None, links=(), unifi=False):
    fields = report_fields(unifi)[report]
    if report == "websites" and columns is None:
        columns = [field for field in fields if field != "Notes"]
    name = "frostscope" if report == "websites" else "frostscope-" + report
    if columns is not None:
        if (
            not isinstance(columns, list)
            or not columns
            or len(columns) > len(fields)
            or any(c not in fields for c in columns)
            or len(set(columns)) != len(columns)
        ):
            raise ValueError("Select one or more valid columns for this report.")
        order = [fields.index(c) for c in columns]
        fields = columns
        data = [[row[i] for i in order] for row in data]
        links = {i for i, old in enumerate(order) if old in links}
    if fmt == "csv":
        return csv_file(name + ".csv", [fields] + data)
    if fmt != "html":
        raise ValueError("Choose CSV or HTML.")

    def cell(index, value):
        text = escape(str(value if value is not None else ""))
        if index in links and text:
            text = f'<a target="_blank" rel="noopener noreferrer" href="{text}">{text}</a>'
        return "<td>" + text + "</td>"

    doc = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
    <title>FrostScope directory</title><style>body{background:#0a1729;color:#deeeff;font:15px system-ui;padding:20px}
    table{border-collapse:collapse}td,th{padding:12px;border-bottom:1px solid #234360;text-align:left;white-space:nowrap}
    th{background:#162a41;position:sticky;top:0}a,h1{color:#81d5ff}</style><h1>FrostScope</h1>"""
    unit = {"network": "addresses", "runs": "scans", "activity": "events"}.get(report, "endpoints")
    doc += f"<p>{len(data)} {unit} · {stamp(now())}</p><table><thead><tr>"
    doc += "".join("<th>" + escape(v) + "</th>" for v in fields) + "</tr></thead><tbody>"
    doc += "".join("<tr>" + "".join(cell(i, v) for i, v in enumerate(row)) + "</tr>" for row in data)
    return download(name + ".html", doc + "</tbody></table></html>", "text/html")


def import_devices(db, data):
    """Keep reference data out of active jobs, device labels and last-seen results."""
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    headers = {col.strip().lower(): col for col in reader.fieldnames or []}
    address = headers.get("ip address") or headers.get("ip")
    label = next((headers[k] for k in ("device name", "name", "hostname") if k in headers), None)
    if not address:
        raise ValueError("Include an IP address column and, optionally, a Device name column.")
    inventory = Inventory(settings(db))
    records = {}
    for i, row in enumerate(reader, 2):
        if i > 65537:
            raise ValueError("Import up to 65,536 rows per file.")
        raw = (row.get(address) or "").strip()
        try:
            ip = str(IPv4Address(raw))
        except ValueError:
            raise ValueError(f"Check the IPv4 address on row {i}.") from None
        if ip not in inventory:
            raise ValueError(f"Row {i} is excluded or outside your saved networks.")
        name = (row.get(label) or "").strip() if label else ""
        if not name and "imported name" in headers:
            name = (row.get(headers["imported name"]) or "").strip()
        if len(name) > 90 or not name.isprintable():
            raise ValueError(f"Use a single line of up to 90 characters for the name on row {i}.")
        if records.get(ip) and name and records[ip] != name:
            raise ValueError(f"Conflicting names for the same IP on row {i}.")
        records[ip] = name or records.get(ip, "")
    if not records:
        raise ValueError("This file has no device rows.")
    initial = db.total_changes
    db.executemany(
        """INSERT INTO imported_devices VALUES(?,?) ON CONFLICT(ip) DO UPDATE SET label=excluded.label
           WHERE imported_devices.label='' AND excluded.label!=''""",
        records.items(),
    )
    return db.total_changes - initial


def ingest(db, data):
    allowed = ips(settings(db)["ranges"])
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    if not {"Endpoint", "HTTP status at /"} <= set(reader.fieldnames or []):
        raise ValueError("Choose a FrostScope directory CSV or the original web endpoints report.")
    added = 0
    for i, row in enumerate(reader):
        if i >= 5000:
            raise ValueError("Import up to 5,000 rows at a time.")
        endpoint = row["Endpoint"]
        u = weburl(endpoint, allowed)
        ip, port = u.hostname, u.port or (443 if u.scheme == "https" else 80)
        code = int(row["HTTP status at /"])
        if not 100 <= code < 600:
            raise ValueError("Invalid status code.")
        landing = row.get("Website") or row.get("Verified page (2xx)") or ""
        if landing == endpoint:
            landing = ""
        final_status = (
            int(row["HTTP status of website"]) if landing and row.get("HTTP status of website") else None
        )
        if final_status is not None and not 100 <= final_status < 600:
            raise ValueError("Invalid destination status.")
        if landing and weburl(landing, allowed).hostname != ip:
            raise ValueError("Linked page must use the same IP.")
        dt = row.get("Last seen") or row.get("Scan date (local)")
        last = min(now(), int(datetime.fromisoformat(dt).timestamp())) if dt else now()
        hit = dict(
            url=endpoint,
            landing=landing,
            landing_code=final_status,
            landing_mime=(row.get("Content type of website") or "")[:85],
            title=(row.get("Page title or device") or "")[:140],
            code=code,
            mime=(row.get("Content type at /") or "")[:85],
        )
        added += record(db, ip, port, hit, None, 2, last, True)
        if row.get("First seen"):
            ts = int(datetime.fromisoformat(row["First seen"]).timestamp())
            db.execute("UPDATE sites SET first=min(first,?) WHERE ip=? AND port=?", (ts, ip, port))
    event(db, None, "History imported", f"{added} new endpoints")
    return added
