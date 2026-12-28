"""Tri-Action. Local observations, review decisions and one private note per exact record."""

import hashlib
import json
import secrets
from urllib.parse import urlsplit

from . import catalog, detections, store
from .detection_catalog import RULES

CATEGORIES = ("Issue", "Improvement", "Info")
PRIORITIES = ("High", "Medium", "Low")


def digest(parts):
    return hashlib.sha256(json.dumps(parts, separators=(",", ":")).encode()).hexdigest()


def key(source, row):
    if source == "web":
        identity = [row[k] for k in ("id", "ip", "port", "url", "landing")]
    elif source == "service":
        identity = [row["ip"], row["kind"], row["port"], catalog.transport(row["kind"])]
    elif source == "device":
        identity = [row["ip"]]
    elif source == "system":
        identity = ["workspace"]
    else:
        identity = [row["name"], row["kind"], row["value"]]
    return source + "-" + digest(identity)


def subject(source, row):
    if source == "web":
        return row["url"] + (" → " + row["landing"] if row["landing"] else "")
    if source == "service":
        return (
            f"{catalog.label(row['kind'])} · {row['ip']}:{row['port']}/{catalog.transport(row['kind'])}"
        )
    if source == "device":
        return row["ip"]
    if source == "system":
        return "FrostScope workspace"
    return f"{row['name']} · {row['kind']} · {row['value']}"


def annotate(db, source, items):
    """Link a row to its exact target. Never send note bodies with badges."""
    saved = {r[0] for r in db.execute("SELECT target FROM tri_notes WHERE source=?", (source,))}
    for row in items:
        row["triKey"] = key(source, row)
        row["hasNote"] = row["triKey"] in saved or bool(row.get("notes"))


def finding(category, priority, title, evidence, steps, fact=None):
    return dict(
        category=category,
        priority=priority,
        title=title,
        evidence=evidence,
        steps=steps,
        token=digest([title, fact if fact is not None else evidence]),
    )


def website_tip(row):
    if row["excluded"] or not row["monitored"] or row["state"] == "historical":
        return
    if row["state"] == "offline":
        return finding(
            "Issue",
            "Medium",
            "Website offline",
            f"{row['misses']} consecutive checks missed this website.",
            "Check the maintenance schedule and the service status on the host. "
            "Confirm that the next scheduled check succeeds.",
            row["last"],
        )
    if row["state"] != "online":
        return
    code = row["landing_code"] if row["landing"] else row["code"]
    if code and 500 <= code < 600:
        return finding(
            "Issue",
            "High",
            f"Website returned HTTP {code}",
            "The last website response reported a server error.",
            "Review the application and proxy logs at the time of the last check. "
            "Check the upstream service and confirm the next response.",
        )
    if not row["landing"] and code in (301, 302, 303, 307, 308):
        return finding(
            "Improvement",
            "Medium",
            "Unverified redirect",
            f"HTTP {code} redirected the request. No destination was verified.",
            "Open the website details and compare the expected destination with the original URL. "
            "Check the configured hostname and redirect rules.",
        )
    if row["favorite"] and not row["label"]:
        return finding(
            "Improvement",
            "Low",
            "Name this favorite",
            "This favorite still uses its detected website title.",
            "Add a custom name in Websites so it stays recognizable when its title changes.",
        )
    if code in (401, 403):
        return finding(
            "Info",
            "Low",
            "Website restricted access",
            f"The website replied with HTTP {code}. It counts as online.",
            "Confirm this access policy is intentional. A protected sign-in page can be healthy.",
        )


def service_tip(row):
    if row["monitored"] and not row["excluded"] and row["state"] == "closed" and row["last"]:
        return finding(
            "Issue",
            "Medium",
            "Previously open port is closed",
            "The most recent check reported this TCP port closed after a previous response.",
            "Check for planned downtime or a port change. Review the service status on the host "
            "and confirm the expected port with its owner.",
            row["last"],
        )


def dns_tip(row, online):
    # Saved data from unreachable servers must never be evidence of a missing value.
    present = set(row["slots"]) & online.keys()
    if not present or row["held"]:
        return
    other = [c for c in row["clashes"] if online.keys() & set(c["slots"])]
    if other:
        return finding(
            "Info",
            "Medium",
            "Multiple DNS values",
            "The latest comparison includes other values for this name.",
            "Compare the values in Pi-hole Sync. Multiple addresses can be intentional. "
            "Confirm the intended records with the owner before making changes.",
            sorted((c["kind"], c["value"]) for c in other),
        )
    missing = sorted(online.keys() - present)
    if missing and row["status"] == "Missing":
        return finding(
            "Issue",
            "Medium",
            "Missing DNS entry",
            "Absent in the last successful comparison on "
            + ", ".join(online[s]["node"] for s in missing)
            + ".",
            "Confirm this record should be shared. In Pi-hole Sync, fetch a fresh comparison "
            "and review each proposed change before committing.",
            sorted(online[s]["address"] for s in missing),
        )


def note_data(data):
    def field(name, limit):
        value = data.get(name, "")
        if not isinstance(value, str) or len(value) > limit or "\x00" in value:
            raise ValueError(f"Use up to {limit} characters for {name}.")
        return value.strip()

    category, priority = data.get("category"), data.get("priority")
    if category not in CATEGORIES or priority not in PRIORITIES:
        raise ValueError("Choose a category and priority.")
    title, content = field("title", 120), field("content", 1000)
    if not content:
        raise ValueError("Enter an admin note.")
    steps, link = field("steps", 1500), field("link", 1024)
    if link:
        url = urlsplit(link)
        if (
            url.scheme not in ("https", "http")
            or not url.hostname
            or url.username is not None
            or "\\" in link
            or url.port == 0
            or any(c.isspace() or not c.isprintable() for c in link)
        ):
            raise ValueError("Use a full HTTP or HTTPS reference link without credentials.")
    return dict(
        category=category, priority=priority, title=title, content=content, steps=steps, link=link
    )


def legacy(text):
    return dict(
        category="Info",
        priority="Low",
        title="",
        content=text,
        steps="",
        link="",
        updated=None,
        revision=digest([text]),
    )


def write_note(db, target, source, label, data):
    if data:
        db.execute(
            """INSERT OR REPLACE INTO tri_notes(target,source,subject,data,revision,updated)
               VALUES (?,?,?,?,?,?)""",
            (target, source, label, json.dumps(data), secrets.token_hex(16), store.now()),
        )
    else:
        db.execute("DELETE FROM tri_notes WHERE target=?", (target,))
    store.put(db, "tri_revision", store.get(db, "tri_revision", 0) + 1)


def website_change(db, old, hit, state):
    """Release old reviews on recovery. Only restore notes from the exact destination."""
    moved = old["url"] != hit["url"] or old["landing"] != hit.get("landing", "")
    if (old["code"], old["landing_code"], old["state"]) != (hit["code"], hit.get("landing_code"), state):
        token = key("web", old)
        db.execute(
            "DELETE FROM tri_reviews WHERE target=? OR target GLOB ? OR target GLOB ? OR target GLOB ?",
            (token, token + "/http.*", token + "/site.offline", token + "/redirect.*"),
        )
    if not moved:
        return
    previous = key("web", old)
    if old["notes"] and not db.execute("SELECT 1 FROM tri_notes WHERE target=?", (previous,)).fetchone():
        write_note(db, previous, "web", subject("web", old), legacy(old["notes"]))
    target = key("web", dict(old, url=hit["url"], landing=hit.get("landing", "")))
    row = db.execute("SELECT data FROM tri_notes WHERE target=?", (target,)).fetchone()
    db.execute(
        "UPDATE sites SET notes=? WHERE id=?", (json.loads(row[0])["content"] if row else "", old["id"])
    )


def read_note(record):
    return dict(json.loads(record["data"]), revision=record["revision"], updated=record["updated"])


def legacy_review(source, row):
    # Match reviews written before each rule had a stable identifier.
    if source == "web":
        old = website_tip(row)
        if not old:
            return None
        code = row["landing_code"] if row["landing"] else row["code"]
        rule = "http." + str(code)
        if old["title"] == "Website offline":
            rule = "site.offline"
        elif old["title"] == "Name this favorite":
            rule = "site.favorite"
        elif old["title"] == "Unverified redirect":
            rule = "redirect.unverified"
        elif rule not in RULES:
            rule = "http.other-server"
    elif source == "service":
        old = service_tip(row)
        rule = "service.closed"
    elif source == "dns":
        old = dns_tip(row, row["_online"])
        rule = "dns.multiple" if old and old["title"] == "Multiple DNS values" else "dns.missing"
    else:
        return None
    return (rule, old["token"]) if old else None


def review_fact(rule, row, detail):
    # Use durable evidence for an episode. The clock and the number of repeated misses can vary.
    if rule.startswith("cert."):
        return row["_facts"]["cert"]
    if rule.startswith("http."):
        return row["landing_code"] or row["code"]
    if rule in (
        "site.offline",
        "site.never-back",
        "service.closed",
        "service.snmp-lost",
        "service.unknown-run",
    ):
        return row["last"]
    if rule.startswith("dns."):
        return [
            sorted(n["address"] for n in row["_online"].values()),
            sorted(row["slots"]),
            sorted((c["kind"], c["value"]) for c in row["clashes"]),
        ]
    if rule.startswith("ops."):
        return row["_version"] if rule in ("ops.available", "ops.image", "ops.update") else row["_run"]
    if rule.startswith("wifi."):
        return sorted(d.get("mac", "") for d in row["unifi"]["devices"] if d["live"])
    return detail if isinstance(detail, str) else None


class Evaluation:
    def __init__(self, db):
        self.revision, self.enabled = detections.preferences(db)
        self.reviewed = dict(db.execute("SELECT target,finding FROM tri_reviews"))
        self.counts = {k: dict(checked=0, open=0, reviewed=0) for k in RULES}

    def evaluate(self, source, row, groups):
        tips = []
        token = None
        for group, results in groups.items():
            for slug, detail in results.items():
                identity = group + "." + slug
                if not self.enabled[identity] or detail is None:
                    continue
                count = self.counts[identity]
                count["checked"] += 1
                if not detail:
                    continue
                token = token or key(source, row)
                rule = RULES[identity]
                proof = digest([token, identity, review_fact(identity, row, detail)])
                reviewed = self.reviewed.get(token + "/" + identity) == proof
                if token in self.reviewed and token + "/" + identity not in self.reviewed:
                    reviewed = legacy_review(source, row) == (identity, self.reviewed[token])
                count["reviewed" if reviewed else "open"] += 1
                tip = {
                    k: rule[k]
                    for k in (
                        "id",
                        "title",
                        "category",
                        "priority",
                        "steps",
                        "link",
                        "condition",
                        "family",
                    )
                }
                evidence = rule["condition"] + (" " + detail if isinstance(detail, str) else "")
                tips.append(dict(tip, token=proof, reviewed=reviewed, evidence=evidence))
        tips.sort(
            key=lambda t: (
                t["reviewed"],
                PRIORITIES.index(t["priority"]),
                CATEGORIES.index(t["category"]),
            )
        )
        return tips


def library(db, plugin):
    evaluation = Evaluation(db)
    for source, row, groups in detections.records(db, store.settings(db), plugin):
        evaluation.evaluate(source, row, groups)
    return dict(
        revision=evaluation.revision,
        rules=[
            dict(rule, enabled=evaluation.enabled[k], **evaluation.counts[k])
            for k, rule in RULES.items()
        ],
    )


def entries(db, plugin, target=""):
    cfg = store.settings(db)
    evaluation = Evaluation(db)
    enabled = {
        "web": True,
        "device": True,
        "system": True,
        "service": cfg["services"],
        "dns": cfg["pihole"],
    }
    selected = target.partition("-")[0]
    if target and not enabled.get(selected):
        raise ValueError("This type of record is unavailable.")
    notes = {
        r["target"]: r
        for r in db.execute("SELECT * FROM tri_notes")
        if enabled.get(r["source"]) and (not target or target == r["target"])
    }
    for source, row, groups in detections.records(db, cfg, plugin, selected):
        tips = evaluation.evaluate(source, row, groups)
        tip = tips[0] if tips else None
        if not target and not tip and not notes and not row.get("notes"):
            continue
        token = key(source, row)
        if target and target != token:
            continue
        record = notes.pop(token, None)
        note = read_note(record) if record else legacy(row["notes"]) if row.get("notes") else None
        if not (tip or note or target):
            continue
        yield dict(
            key=token,
            source=source,
            subject=subject(source, row),
            note=note,
            tip=tip,
            tips=tips,
            site=row.get("id") if source == "web" else None,
            kind=row.get("kind") if source == "service" else None,
            archived=False,
            name=row.get("label") or row.get("title") or row.get("hostname") or row.get("name"),
            checked=row.get("checked") if source != "dns" else None,
        )
        if target:
            return
    for token, row in notes.items():
        yield dict(
            key=token,
            source=row["source"],
            subject=row["subject"],
            note=read_note(row),
            tip=None,
            archived=True,
        )


def lookup(db, plugin, target):
    item = next(entries(db, plugin, target), None)
    if not item:
        raise ValueError("This record has changed. Reopen it from the current inventory.")
    return item


def choices(db, plugin):
    """The note picker only needs current record labels and opaque references."""
    return [
        dict(
            key=key(source, row),
            source=source,
            subject=subject(source, row),
            name=row.get("label") or row.get("title") or row.get("hostname") or "",
        )
        for source, row, _ in detections.records(db, store.settings(db), plugin, picker=True)
    ]


def update(db, plugin, target, data):
    item = lookup(db, plugin, target)
    action = data.get("action")
    if action == "review":
        tip = next((t for t in item.get("tips", ()) if t["token"] == data.get("token")), None)
        if (
            not tip
            or tip["token"] != data.get("token")
            or type(data.get("reviewed")) is not bool
            or data["reviewed"] == tip["reviewed"]
        ):
            raise ValueError("This recommendation has changed. Refresh Tips & Notes.")
        reference = target + "/" + tip["id"]
        if data["reviewed"]:
            db.execute(
                "INSERT OR REPLACE INTO tri_reviews VALUES (?,?,?)",
                (reference, tip["token"], store.now()),
            )
        else:
            db.execute("DELETE FROM tri_reviews WHERE target IN (?,?)", (reference, target))
        store.put(db, "tri_revision", store.get(db, "tri_revision", 0) + 1)
        return
    if action not in ("save", "delete") or (action == "delete" and not item["note"]):
        raise ValueError("Choose a note to save or delete.")
    if item["archived"] and action == "save":
        raise ValueError("The original record is no longer current. Its note is archived.")
    if data.get("revision") != (item["note"] or {}).get("revision", ""):
        raise ValueError("Someone changed this note. Reopen it before saving.")
    note = note_data(data) if action == "save" else None
    write_note(db, target, item["source"], item["subject"], note)
    if item.get("site"):
        db.execute(
            "UPDATE sites SET notes=? WHERE id=?", (note["content"] if note else "", item["site"])
        )
