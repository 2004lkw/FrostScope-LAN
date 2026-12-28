"""Pure comparisons of saved observations. Absent signals mean insufficient evidence."""

from datetime import datetime, timezone
from statistics import median

from . import screenshots
from .detection_catalog import GROUPS, RULES

DAY = 86400
SIGNALS = {prefix: tuple(rule["id"].split(".")[1] for rule in group) for prefix, group in GROUPS.items()}


def flags(group, names):
    return {slug: slug in names for slug in SIGNALS[group]}


def certificates(facts, now):
    start, end = facts["cert"]
    valid = start <= now <= end
    expires = datetime.fromtimestamp(end, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    begins = datetime.fromtimestamp(start, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    current = {
        "expired": now > end and f"Expired {expires}.",
        "future": start > now and f"Starts {begins}.",
        "soon": valid
        and end - now <= 30 * DAY
        and 3 * (end - now) <= end - start
        and f"Expires {expires}.",
    }
    if "since" in facts and facts.get("observed", 0) > facts["since"]:
        current["unchanged"] = facts["observed"] - max(facts["since"], end) >= DAY
    if "prior" in facts:
        prev, until = facts["prior"]
        current.update(shorter=end < until - 7 * DAY, rotation=start > prev and end > until)
    return current


def response(row, facts, now, shared):
    landing = row["landing"]
    code = row["landing_code"] if landing else row["code"]
    groups = {}
    if code:
        status = str(code)
        if code >= 500 and "http." + status not in RULES:
            status = "other-server"
        groups["http"] = flags("http", {status})
        if status == "other-server":
            groups["http"][status] = f"HTTP {code}."
    for group in ("wire", "cache", "page"):
        if group in facts:
            groups[group] = flags(group, set(facts[group]))
    if "cert" in facts:
        groups["cert"] = certificates(facts, now)
    if row["code"] in (301, 302, 303, 307, 308) or landing:
        stop = facts.get("stop", "unverified" if not landing else "")
        nav = flags("redirect", {stop})
        if stop == "landing-error" and facts.get("status"):
            nav[stop] = f"Destination returned HTTP {facts['status']}."
        nav.update(
            long=bool(landing) and facts.get("hops", 0) >= 3,
            shared=bool(landing) and shared,
            temporary=facts.get("temporary", 0) >= 6,
        )
        groups["redirect"] = nav
    return groups


def capture(row, shot, cfg, now):
    if shot["url"] != (row["landing"] or row["url"]):
        return {"old-url": True}
    error = shot["error"] or ""
    captured = shot["captured"] or 0
    return {
        "old-url": False,
        "blocked": error == screenshots.BLOCKED,
        "loop": error == screenshots.LOOP,
        "api": error == screenshots.API_BLOCKED,
        "empty": "blank" in error.lower() and error != screenshots.API_BLOCKED,
        "certificate": error.startswith("Certificate verification failed"),
        "auth": "requires browser authentication" in error,
        "runtime": "Update the screenshot service" in error,
        "document": "did not return the expected HTML" in error,
        "load": "could not finish loading" in error,
        "stale": captured
        and cfg["screenshot_hours"] > 0
        and now - captured > 7200 * cfg["screenshot_hours"]
        and row["last"] > captured,
        "previous": bool(error and captured and (shot["attempt"] or 0) > captured),
    }


def transitions(seq):
    return sum(a != b for a, b in zip(seq, seq[1:]))


def history(rows, period, landed):
    """Newest first, restricted to observations since the most recent identity change."""
    result = {}
    states = [r["state"] for r in rows]
    online = [s == "online" for s in states]
    n = len(rows)
    if n >= 2:
        result["recovered"] = online[0] and states[1] == "offline"
    if n >= 8:
        result["flapping"] = transitions(online[:8]) >= 4
    if n >= 10:
        hits = sum(online[:10])
        result["availability"] = hits < 8 and f"{hits} of 10 replied."
    if n >= 5:
        offline = [s == "offline" for s in states]
        episodes = sum(v and (i == 0 or not offline[i - 1]) for i, v in enumerate(offline))
        result["recurring"] = episodes >= 3 and f"{episodes} episodes in {n} checks."
    scheduled = [r["started"] for r in rows if r["mode"] == "scheduled"]
    if len(scheduled) >= 2 and period:
        result["sample-gap"] = scheduled[0] - scheduled[1] > 4 * period

    codes = [r["code"] for r in rows if r["state"] == "online" and r["code"]]
    if not codes or not online[0]:
        return result
    good = [200 <= x < 300 for x in codes]
    auth = [x in (401, 403) for x in codes]
    if len(codes) >= 3:
        result["error-recovered"] = good[0] and min(codes[1:3]) >= 500
    if len(codes) >= 4:
        was_good = all(good[1:4])
        result.update(
            {
                "auth-change": auth[0] and was_good,
                "auth-cleared": good[0] and all(auth[1:4]),
                "redirect-return": codes[0] in (301, 302, 303, 307, 308) and was_good,
                "route-lost": codes[0] in (404, 410) and was_good,
            }
        )
    if len(codes) >= 5:
        result["server-burst"] = sum(x >= 500 for x in codes[:5]) >= 3
    if len(codes) >= 6:
        result["throttle"] = codes[:6].count(429) >= 2
        result["login-loop"] = (
            all(a or b for a, b in zip(auth[:6], good[:6])) and transitions(auth[:6]) == 5
        )
    if len(codes) >= 8:
        result["mixed-results"] = len(set(codes[:8])) >= 4

    values = []
    for r in rows:
        if r["state"] != "online" or r["latency"] is None or not r["code"] or not 200 <= r["code"] < 300:
            break
        values.append(r["latency"])
    if len(values) >= 3:
        slow = min(values[:3]) >= 2000
        result["slow"] = slow and f"Latest result {values[0]:,} ms."
        result["redirect-cost"] = slow and landed
    if len(values) >= 5:
        result["trend"] = values[0] - values[4] >= 1000 and all(
            a > b for a, b in zip(values, values[1:5])
        )
    if len(values) >= 6:
        result["spike"] = values[0] > max(1000, median(values[1:6]) * 5)
    if len(values) >= 10:
        base = median(values[3:10])
        current = median(values[:3])
        result["regression"] = (
            base > 0
            and current >= base * 3
            and current >= base + 500
            and f"Median rose from {base:,} ms to {current:,} ms."
        )
        result["jitter"] = (
            max(values[:10]) - min(values[:10]) >= 2000 and sum(v >= 2000 for v in values[:10]) >= 3
        )
    return result


def near(a, b, distance=300):
    return bool(a and b and abs(a - b) <= distance)


def site(r, now, period, events, duplicates, common, others, services, ping):
    state = r["state"]
    up = state == "online"
    down = state == "offline"
    title = (r["title"] or "").strip().casefold()
    label = (r["label"] or "").strip()
    mime = (r["landing_mime"] if r["landing"] else r["mime"]) or ""
    check = r["checked"]
    current = {
        "offline": down and f"{r['misses']} consecutive misses.",
        "missed": state == "missing",
        "favorite": up and r["favorite"] and not label,
        "label-copy": bool(label and duplicates),
        "stale": check and period and now - check > max(3 * period, DAY),
        "never-back": r["successes"] == 1 and r["misses"] >= 4,
        "partial": down and any(x["state"] == "online" and x["last"] > check for x in others),
        "title-drift": events["Title changed"] > 0,
        "url-drift": events["URL changed"] > 0,
        "destination-drift": events["Destination changed"] > 0,
        "status-drift": events["Status changed"] > 0,
        "redirect-churn": events["Destination changed"] >= 3,
    }
    if not period:
        current.pop("stale")
    if up:
        current.update(
            {
                "placeholder": not label
                and title
                in (
                    "it works!",
                    "welcome to nginx!",
                    "apache2 ubuntu default page: it works",
                    "iis windows server",
                    "default page",
                    "index of /",
                ),
                "same-title": not label and title and common,
                "untitled": not title
                and not label
                and "html" in mime
                and r["code"] not in (301, 302, 303, 307, 308),
                "bad-text": "\ufffd" in title,
            }
        )
    if ping:
        current["ping-alive"] = down and ping["state"] == "reply" and near(ping["checked"], check)
    if services:
        current["service-alive"] = down and any(
            x["responding"] and near(x["checked"], check) for x in services
        )
    return current


def service(r, states, others, web, ping, cluster, now):
    positive = {"open", "responded"}
    tcp = r["transport"] == "TCP"
    up = r["responding"]
    last = r["last"]
    check = r["checked"]
    down = bool(r["state"] == "closed" and last)
    port = r["port"]
    old = [x for x in others if not x["monitored"] and x["last"]]
    result = {
        "unknown": r["state"] == "unknown" and last is not None,
        "old": last is not None and now - last >= 30 * DAY and now - check < DAY,
        "port-move": up and any(x["kind"] == r["kind"] and x["port"] != port for x in old),
        "reassigned": up
        and any(
            x["transport"] == r["transport"] and x["port"] == port and x["kind"] != r["kind"]
            for x in old
        ),
    }
    if tcp:
        result.update(
            {
                "closed": down,
                "web-live": down and any(s["state"] == "online" and near(s["last"], check) for s in web),
                "partial": down and any(x["responding"] and near(x["checked"], check) for x in others),
                "simultaneous": down
                and any(
                    x["monitored"]
                    and x["state"] == "closed"
                    and x["last"]
                    and x["kind"] != r["kind"]
                    and near(x["checked"], check, 60)
                    for x in others
                ),
                "cluster": down and cluster,
                "web-alias": up
                and r["kind"] not in ("iis", "iis_tls")
                and any(s["port"] == port and s["state"] == "online" for s in web),
                "unverified-web": up
                and r["kind"] in ("iis", "iis_tls")
                and any(s["port"] == port and s["state"] == "offline" for s in web),
            }
        )
        if ping:
            result["ping-live"] = down and ping["state"] == "reply" and near(ping["checked"], check)
    if not states or states[0] != r["state"]:
        return result
    n = len(states)
    replied = [s in positive for s in states]
    if n >= 2 and tcp:
        result["recovered"] = up and states[1] == "closed"
    if n >= 3 and r["kind"] == "snmp":
        result["snmp-lost"] = last is not None and states[:3] == ["unknown"] * 3
    if n >= 4:
        result["new"] = up and not any(replied[1:])
    if n >= 5 and tcp:
        result["unknown-run"] = last is not None and states[:5] == ["unknown"] * 5
    if n >= 8 and tcp and set(states[:8]) <= {"open", "closed"}:
        result["flapping"] = transitions(replied[:8]) >= 4
    if n >= 10:
        result.update(
            {
                "never": last is None and not any(replied),
                "intermittent": up and sum(replied[:10]) <= 2,
                "degraded": sum(replied[5:10]) >= 4 and sum(replied[:5]) <= 1,
            }
        )
    return result
