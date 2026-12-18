"""Portable, offline directory exports and a strictly local CSV importer."""

import csv
import io
import json
from datetime import datetime, timezone
from html import escape

from flask import Response

from .scope import ips, weburl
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


def export(sites, fmt):
    fields = [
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
    ]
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
        ]
        for s in sites
    ]
    return table("frostscope", fields, data, fmt, (2, 3, 6))


def service_file(items, fmt):
    fields = [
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
    ]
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
        ]
        for s in items
    ]
    return table("frostscope-services", fields, data, fmt, ())


def table(name, fields, data, fmt, links):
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
    doc += f"<p>{len(data)} endpoints · {stamp(now())}</p><table><thead><tr>"
    doc += "".join("<th>" + escape(v) + "</th>" for v in fields) + "</tr></thead><tbody>"
    doc += "".join("<tr>" + "".join(cell(i, v) for i, v in enumerate(row)) + "</tr>" for row in data)
    return download(name + ".html", doc + "</tbody></table></html>", "text/html")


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
