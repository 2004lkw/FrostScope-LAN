import csv
import logging
import os
import secrets
import sqlite3
import threading
from collections import deque
from contextlib import closing
from datetime import timedelta

from flask import Flask, abort, jsonify, request, send_from_directory, session
from werkzeug.exceptions import HTTPException

from . import (
    VERSION,
    catalog,
    detections,
    dns_records,
    network_history,
    pihole,
    reachability,
    scope,
    screenshots,
    services,
    timing,
    transfer,
    tri_action,
    unifi,
)
from .access import Access
from .jobs import Jobs
from .store import (
    LOG_LIMIT,
    Store,
    app_log,
    clear_inventory,
    clear_once,
    directory,
    event,
    get,
    log_rows,
    now,
    put,
    rows,
    scan_log,
    settings,
)
from .updates import ReleaseError, Updates


def create(directory_path=None, password=None, scheduler=False):
    app = Flask(__name__, static_url_path="/assets")
    app.config.update(
        SECRET_KEY=secrets.token_bytes(40),
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,
        SESSION_COOKIE_NAME="frostscope",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Strict",
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
    )
    store = Store(directory_path or os.getenv("FROSTSCOPE_DATA", "data"))
    access = Access(store.path.parent, password)
    plugin = pihole.Plugin(store)
    jobs = Jobs(store, plugin)
    pictures = screenshots.Screenshots(store, jobs)
    app.extensions["screenshots"] = pictures
    insights = unifi.Insights(store)
    app.extensions["insights"] = insights
    updates = Updates(store, jobs, plugin, insights, pictures)
    app.extensions.update(store=store, jobs=jobs, plugin=plugin, updates=updates, access=access)
    failures = deque()
    auth_lock = threading.Lock()

    @app.before_request
    def protect():
        if not request.path.startswith("/api/"):
            return
        if request.method not in ("GET", "HEAD") and request.headers.get("X-FrostScope") != "1":
            abort(403)
        if request.path not in ("/api/login", "/api/session") and not session.get("ok"):
            abort(401)
        if jobs.restarting and request.method == "POST":
            abort(503)

    @app.after_request
    def headers(r):
        r.headers["X-Content-Type-Options"] = "nosniff"
        r.headers["Referrer-Policy"] = "no-referrer"
        r.headers["Cache-Control"] = "no-store"
        r.headers["Content-Security-Policy"] = (
            "default-src 'none'; connect-src 'self'; script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-src 'self' about:; "
            "frame-ancestors 'none'; object-src 'none'; base-uri 'none'; form-action 'self'"
        )
        return r

    @app.errorhandler(Exception)
    def fail(e):
        if isinstance(e, HTTPException):
            return jsonify(error=e.description), e.code
        if isinstance(e, ValueError):
            return jsonify(error=str(e)[:220]), 400
        if isinstance(e, (TypeError, KeyError, OverflowError, csv.Error)):
            return jsonify(error="Invalid input."), 400
        logging.exception("Request failed")
        try:
            with store.open(True) as db:
                app_log(db, f"Dashboard request failed ({type(e).__name__}).", "error")
        except sqlite3.Error:
            pass
        return jsonify(error="Request failed. Check the container log."), 500

    def body():
        data = request.get_json()
        if not isinstance(data, dict):
            raise ValueError("Expected an object.")
        return data

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    @app.get("/api/session")
    def auth():
        return jsonify(ok=bool(session.get("ok")), version=VERSION, setup=access.code is not None)

    def authenticate(change=False):
        data = body()
        with auth_lock:
            while failures and failures[0] < now() - 60:
                failures.popleft()
            if len(failures) >= 12:
                abort(429)
            if access.code is not None:
                if change:
                    abort(401)
                valid = access.setup(data.get("code"), data.get("password"))
            else:
                valid = access.verify(data.get("password"))
            if not valid:
                failures.append(now())
                with store.open(True) as db:
                    app_log(db, "Dashboard authentication failed.", "warning")
                message = "Incorrect setup code." if access.code is not None else "Incorrect passphrase."
                return jsonify(error=message), 400 if change else 401
            if change:
                if access.source == "file":
                    raise ValueError("Change the mounted password file and restart FrostScope.")
                access.save(data.get("newPassword"))
                app.config["SECRET_KEY"] = secrets.token_bytes(40)
            failures.clear()
            session.clear()
            session.update(ok=True)
            session.permanent = True
            with store.open(True) as db:
                app_log(
                    db, "Dashboard passphrase changed." if change else "Dashboard sign-in successful."
                )
        return jsonify(ok=True)

    @app.post("/api/login")
    def login():
        return authenticate()

    @app.post("/api/passphrase")
    def change_passphrase():
        return authenticate(change=True)

    @app.post("/api/logout")
    def logout():
        session.clear()
        with store.open(True) as db:
            app_log(db, "Signed out of the dashboard.")
        return jsonify(ok=True)

    @app.get("/api/logs")
    @app.get("/api/logs.csv")
    def logs():
        export = request.path.endswith(".csv")
        with store.open() as db:
            entries = log_rows(db, request.args, export)
        if export:
            return transfer.csv_file(
                "frostscope-logs.csv",
                [["Time (UTC)", "Source", "Level", "Scan ID", "Message"]]
                + [
                    [transfer.stamp(e["ts"]), e["source"], e["level"], e["run"], e["message"]]
                    for e in entries
                ],
            )
        return jsonify(items=entries[:100], more=len(entries) > 100, limit=LOG_LIMIT)

    @app.get("/api/state")
    def state():
        with store.open() as db:
            cfg = settings(db)
            sites = directory(db)
            tri_action.annotate(db, "web", sites)
            addresses = scope.ips(cfg["ranges"])
            for s in sites:
                s["has_preview"] = bool(s.pop("preview"))
            return jsonify(
                settings=cfg,
                serviceCatalog=catalog.options(db, cfg),
                exportFields=transfer.report_fields(cfg["unifi"]),
                unifiBusy=cfg["unifi"] and insights.lock.locked(),
                unifiRevision=get(db, "unifi_revision", 0) if cfg["unifi"] else 0,
                passwordSource=access.source,
                updates=updates.status(db),
                version=VERSION,
                sites=sites,
                nameRevision=get(db, "name_revision", 0),
                importedDevices=db.execute("SELECT count(*) FROM imported_devices").fetchone()[0],
                triRevision=get(db, "tri_revision", 0),
                deviceFavorites=[
                    row[0] for row in db.execute("SELECT ip FROM host_favorites ORDER BY created, rowid")
                ],
                ready=get(db, "ready", False),
                next=jobs.next_run(db),
                active=jobs.active,
                runs=rows(
                    db,
                    "SELECT r.*,h.run AS snapshot FROM runs r LEFT JOIN network_history h ON r.id=h.run AND h.ts>=? ORDER BY r.id DESC LIMIT 100",
                    (now() - network_history.RETENTION,),
                ),
                events=rows(
                    db,
                    """SELECT e.*,s.ip,s.port FROM events e LEFT JOIN sites s ON s.id=e.site
                                  ORDER BY e.id DESC LIMIT 250""",
                ),
                pingInfo=reachability.diagnosis() if cfg["ping"] else None,
                pluginBusy=plugin.lock.locked(),
                browser=pictures.available(),
                savedScreenshots=db.execute(
                    """SELECT count(*) FROM screenshots p JOIN sites s ON s.id=p.site
                    WHERE p.source IN ('browser','legacy') AND p.blocked=0
                    AND p.captured IS NOT NULL AND p.image IS NOT NULL
                    AND p.url=coalesce(nullif(s.landing,''),s.url)"""
                ).fetchone()[0],
                browserVersion=pictures.version,
                browserNavigation=pictures.navigation,
                addresses=len(addresses),
                boundaries=scope.map_boundaries(cfg),
                subnets=sorted(
                    {ip.rsplit(".", 1)[0] for ip in addresses},
                    key=lambda s: tuple(map(int, s.split("."))),
                ),
                portCount=len(scope.ports(cfg["ports"])),
            )

    def service_results():
        with store.open() as db:
            if not settings(db)["services"]:
                abort(404)
            data = services.results(
                db, request.args.get("kind", "all"), request.args.get("availability", "all")
            )
            tri_action.annotate(db, "service", data["items"])
            return data

    @app.get("/api/services")
    def list_services():
        return jsonify(service_results())

    @app.route("/api/detections", methods=["GET", "POST"])
    def detection_library():
        if request.method == "POST":
            with store.open(True) as db:
                revision = detections.configure(db, body())
            return jsonify(revision=revision)
        with store.open() as db:
            db.execute("BEGIN")
            return jsonify(tri_action.library(db, plugin))

    @app.get("/api/tri-action")
    def tri_list():
        with store.open() as db:
            db.execute("BEGIN")
            if request.args.get("picker") == "1":
                return jsonify(tri_action.choices(db, plugin))
            return jsonify(list(tri_action.entries(db, plugin)))

    @app.route("/api/tri-action/<target>", methods=["GET", "POST"])
    def tri_item(target):
        if request.method == "POST":
            with store.open(True) as db:
                tri_action.update(db, plugin, target, body())
            return jsonify(ok=True)
        with store.open() as db:
            db.execute("BEGIN")
            return jsonify(tri_action.lookup(db, plugin, target))

    @app.get("/api/network/history")
    def map_runs():
        with store.open() as db:
            return jsonify(
                network_history.recent(
                    db, request.args.get("until", type=int), request.args.get("before", type=int)
                )
            )

    @app.get("/api/network/history/<int:rid>")
    def saved_map(rid):
        with store.open() as db:
            return jsonify(network_history.read(db, rid))

    @app.post("/api/network/name")
    def name_device():
        data = body()
        ip = str(scope.IPv4Address(str(data.get("ip", ""))))
        label = data.get("label")
        if not isinstance(label, str) or len(label) > 90 or not label.isprintable():
            raise ValueError("Use a single line of up to 90 characters for the device name.")
        label = label.strip()
        with store.open(True) as db:
            inventory = scope.Inventory(settings(db))
            if ip not in inventory.targets and ip not in inventory:
                raise ValueError("Choose an address in Full network.")
            row = db.execute("SELECT label FROM host_labels WHERE ip=?", (ip,)).fetchone()
            if "previous" in data and data["previous"] != (row[0] if row else ""):
                raise ValueError("This name has changed. Reload the page before editing it again.")
            if label:
                db.execute("INSERT OR REPLACE INTO host_labels(ip,label) VALUES(?,?)", (ip, label))
            else:
                db.execute("DELETE FROM host_labels WHERE ip=?", (ip,))
            put(db, "name_revision", get(db, "name_revision", 0) + 1)
        return jsonify(ok=True)

    @app.post("/api/network/favorite")
    def favorite_device():
        data = body()
        ip = str(scope.IPv4Address(str(data.get("ip", ""))))
        favorite = data.get("favorite")
        if type(favorite) is not bool:
            raise ValueError("Choose whether to favorite this device.")
        with store.open(True) as db:
            if favorite:
                inventory = scope.Inventory(settings(db))
                if ip not in inventory.targets and ip not in inventory:
                    raise ValueError("Choose an address in Full network.")
                db.execute("INSERT OR IGNORE INTO host_favorites VALUES(?,?)", (ip, now()))
            else:
                db.execute("DELETE FROM host_favorites WHERE ip=?", (ip,))
        return jsonify(ok=True)

    @app.get("/api/network")
    def network_map():
        with store.open() as db:
            hosts = network_history.current(
                db, plugin, include_imports=request.args.get("compact") != "1"
            )
            tri_action.annotate(
                db, "service", (service for host in hosts for service in host["services"])
            )
            keys = {
                row["id"]: tri_action.key("web", row)
                for row in db.execute("SELECT id,ip,port,url,landing FROM sites WHERE state='online'")
            }
            for host in hosts:
                for reference in host["web"]:
                    reference["triKey"] = keys.get(reference["id"])
            return jsonify(hosts)

    @app.route("/api/network/imports", methods=["GET", "POST"])
    def device_list():
        if request.method != "POST":
            with store.open() as db:
                return jsonify(network_history.imported(db))
        with store.open(True) as db:
            if "csv" in request.files:
                count = transfer.import_devices(db, request.files["csv"].read())
                event(db, None, "Device list imported", f"{count:,} inventory records added or updated")
            elif body().get("confirmation") == "REMOVE LIST":
                count = db.execute("DELETE FROM imported_devices").rowcount
                event(db, None, "Device list removed", f"{count:,} imported records removed")
            else:
                raise ValueError("Choose a device list to import or confirm removal.")
            put(db, "name_revision", get(db, "name_revision", 0) + 1)
            return jsonify(count=count)

    @app.post("/api/services/verify")
    def verify_service():
        data = body()
        return jsonify(catalog.verify(data.get("name"), data.get("port")))

    @app.get("/api/services/export.<fmt>")
    def export_services(fmt):
        return transfer.service_file(service_results()["items"], fmt)

    @app.get("/api/runs/<int:rid>/services")
    def services_in_run(rid):
        with store.open() as db:
            if not settings(db)["services"]:
                abort(404)
            return jsonify(
                rows(
                    db,
                    "SELECT ip,kind,port,state FROM all_service_observations WHERE run=? ORDER BY ip,kind",
                    (rid,),
                )
            )

    @app.get("/api/runs/<int:rid>")
    def observations(rid):
        with store.open() as db:
            return jsonify(
                rows(
                    db,
                    """SELECT o.*,s.ip,s.port,s.url,s.landing,s.title,s.label FROM observations o
                            JOIN sites s ON s.id=o.site WHERE run=? ORDER BY site""",
                    (rid,),
                )
            )

    @app.route("/api/sites/<int:sid>/preview", methods=["GET", "POST"])
    def preview(sid):
        data = body() if request.method == "POST" else {}
        if set(data) - {"force", "blocked"} or type(data.get("force", False)) is not bool:
            raise ValueError("Choose a saved website to preview.")
        with jobs.lock, store.open("blocked" in data) as db:
            return jsonify(
                pictures.state(
                    db,
                    sid,
                    start=data.get("force", False) and "blocked" not in data,
                    force=data.get("force", False),
                    block=data.get("blocked"),
                )
            )

    @app.get("/api/sites/<int:sid>/screenshot")
    def screenshot(sid):
        with store.open() as db:
            state = pictures.state(db, sid)
            if not state["captured"]:
                abort(404)
            image = db.execute(
                "SELECT image FROM screenshots WHERE site=? AND captured=?", (sid, state["captured"])
            ).fetchone()
            if not image:
                abort(404)
            return app.response_class(image["image"], mimetype="image/png")

    @app.get("/api/sites/<int:sid>")
    def detail(sid):
        with store.open() as db:
            row = db.execute("SELECT preview FROM sites WHERE id=?", (sid,)).fetchone()
            if not row:
                abort(404)
            return jsonify(
                preview=row["preview"],
                events=rows(db, "SELECT * FROM events WHERE site=? ORDER BY id DESC", (sid,)),
                recent=rows(
                    db,
                    """SELECT o.*,r.started FROM observations o JOIN runs r ON r.id=o.run
                           WHERE o.site=? ORDER BY run DESC LIMIT 40""",
                    (sid,),
                ),
            )

    @app.post("/api/sites/<int:sid>")
    def patch(sid):
        data = body()
        with jobs.lock, store.open(True) as db:
            old = db.execute("SELECT * FROM sites WHERE id=?", (sid,)).fetchone()
            if not old:
                abort(404)
            if "label" in data:
                if "previous" in data and data["previous"] != old["label"]:
                    raise ValueError("This name has changed. Reload the page before editing it again.")
                put(db, "name_revision", get(db, "name_revision", 0) + 1)
            if "notes" in data and data["notes"] != old["notes"]:
                if db.execute(
                    "SELECT 1 FROM tri_notes WHERE target=?", (tri_action.key("web", old),)
                ).fetchone():
                    raise ValueError(
                        "Edit this note in Tips & Notes to keep its category and next steps."
                    )
                put(db, "tri_revision", get(db, "tri_revision", 0) + 1)
            for field, limit in (("label", 90), ("category", 40), ("notes", 1000)):
                if field in data:
                    db.execute(
                        f"UPDATE sites SET {field}=? WHERE id=?", (str(data[field]).strip()[:limit], sid)
                    )
            if "favorite" in data:
                db.execute("UPDATE sites SET favorite=? WHERE id=?", (bool(data["favorite"]), sid))
            if "excluded" in data:
                pictures.invalidate()
                if data["excluded"]:
                    db.execute("DELETE FROM screenshots WHERE site=?", (sid,))
                cfg = settings(db)
                text = old["ip"] + ":" + str(old["port"])
                parts = scope.items(cfg["exclude"])
                if data["excluded"]:
                    if text not in parts:
                        parts.append(text)
                else:
                    parts = [p for p in parts if p != text]
                cfg["exclude"] = "\n".join(parts)
                deny = scope.blocked(cfg["exclude"])
                if not data["excluded"] and (old["ip"], None) in deny:
                    raise ValueError("Remove the matching IP or range in Settings first.")
                jobs.deny = deny
                put(db, "settings", cfg)
                event(db, sid, "Excluded" if data["excluded"] else "Included", text)
        return jsonify(ok=True)

    @app.post("/api/order")
    def order():
        ids = body()["ids"]
        if not isinstance(ids, list) or len(ids) > 20000:
            raise ValueError("Invalid order.")
        with store.open(True) as db:
            db.executemany("UPDATE sites SET position=? WHERE id=?", enumerate(ids, 1))
        return jsonify(ok=True)

    @app.post("/api/settings")
    def configure():
        incoming = body()
        with jobs.lock, store.open(True) as db:
            old = settings(db)
            cfg = scope.validate(catalog.merge(old, incoming))
            if insights.lock.locked() and any(
                cfg[k] != old[k] for k in ("unifi", "ranges", "exclude", "map_networks")
            ):
                raise ValueError("Wait for the UniFi refresh to finish.")
            if plugin.lock.locked() and not cfg["pihole"]:
                raise ValueError("Wait for Pi-hole Sync to finish.")
            if not cfg["pihole"]:
                plugin.reviewed = None
            if jobs.active and any(
                old[k] != cfg[k]
                for k in (
                    "ranges",
                    "ports",
                    "workers",
                    "timeout",
                    "misses",
                    "previews",
                    "services",
                    "service_devices",
                    "service_checks",
                    "ping",
                    "reverse_dns",
                    "telnet",
                    "ssh",
                    "rdp",
                    "snmp",
                )
            ):
                raise ValueError("Finish or stop the current scan before changing its scope.")
            if not cfg["previews"]:
                db.execute("UPDATE sites SET preview=''")
            if any(
                cfg[k] != old[k]
                for k in (
                    "ranges",
                    "ports",
                    "exclude",
                    "previews",
                    "screenshot_mode",
                    "screenshot_auto_trust",
                )
            ):
                pictures.invalidate()
            if cfg["screenshot_auto_trust"] != old["screenshot_auto_trust"]:
                # An HTTP starting address may reach HTTPS in the browser.
                db.execute(
                    """UPDATE screenshots SET attempt=NULL,error=''
                    WHERE blocked=0 AND (url LIKE 'https://%'
                    OR error LIKE 'Certificate verification failed.%')"""
                )
            if not cfg["previews"] or cfg["screenshot_mode"] == "off":
                db.execute("DELETE FROM screenshots")
            if (
                cfg["scheduled"]
                and cfg["schedule_mode"] == "calendar"
                and (
                    not old["scheduled"]
                    or not get(db, "calendar_next")
                    or any(cfg[k] != old[k] for k in timing.CALENDAR_FIELDS)
                )
            ):
                put(db, "calendar_next", timing.calendar_after(cfg, now()))
            put(db, "settings", cfg)
            put(db, "ready", True)
            jobs.deny = scope.blocked(cfg["exclude"])
            app_log(
                db, "Settings saved. Automatic scans " + ("enabled." if cfg["scheduled"] else "paused.")
            )
            event(
                db,
                None,
                "Settings saved",
                f"{len(scope.ips(cfg['ranges'])):,} addresses · {len(scope.ports(cfg['ports']))} ports",
            )
        return jsonify(ok=True)

    @app.post("/api/updates")
    def update():
        data = body()
        if data.get("action") not in ("check", "install", "rollback", "automatic"):
            abort(400)
        try:
            updates.change(data["action"], data.get("value"))
        except ReleaseError as exc:
            with store.open() as db:
                return jsonify(error=str(exc), updates=updates.status(db)), 400
        with store.open() as db:
            return jsonify(updates.status(db))

    @app.post("/api/scan")
    def scan():
        data = body()
        mode = data.get("mode", "full")
        if mode not in ("full", "targeted", "services"):
            abort(400)
        if mode == "targeted" and not data.get("ranges"):
            raise ValueError("Provide a target.")
        return jsonify(id=jobs.start(mode, data if mode == "targeted" else None))

    @app.post("/api/stop")
    def stop():
        with jobs.lock:
            jobs.stop.set()
            if jobs.active:
                with store.open(True) as db:
                    scan_log(db, jobs.active, "Stop requested.", "warning")
        return jsonify(ok=True)

    @app.post("/api/export")
    def export():
        data = body()
        report = data.get("report", "websites")
        fmt, columns = data.get("format", "csv"), data.get("columns")
        with store.open() as db:
            if report == "network":
                run = data.get("run")
                snapshot = network_history.read(db, run) if run is not None else None
                hosts = snapshot["hosts"] if snapshot else network_history.current(db, plugin)
                if "addresses" in data:
                    addresses = data["addresses"]
                    if not isinstance(addresses, list) or not all(isinstance(a, str) for a in addresses):
                        raise ValueError("Select network addresses.")
                    # Keep the sorted view's order while exporting each known IP only once.
                    by_ip = {host["ip"]: host for host in hosts}
                    hosts = [by_ip[ip] for ip in dict.fromkeys(addresses) if ip in by_ip]
                return transfer.network_file(
                    hosts, fmt, columns, data.get("subnet"), snapshot, settings(db)["unifi"]
                )
            if report == "services":
                if not settings(db)["services"]:
                    abort(404)
                selected = services.results(
                    db, data.get("kind", "all"), data.get("availability", "all")
                )["items"]
                return transfer.service_file(selected, fmt, columns)
            if report != "websites":
                return transfer.history_file(db, report, fmt, columns)
            selected = directory(db)
            ids = data.get("ids")
            if ids is not None:
                if not isinstance(ids, list) or not all(type(i) is int for i in ids):
                    raise ValueError("Select a valid set of website rows.")
                wanted = set(ids)
                selected = [s for s in selected if s["id"] in wanted]
        return transfer.export(selected, fmt, columns)

    @app.post("/api/import")
    def upload():
        data = request.files["csv"].read()
        with jobs.lock:
            if jobs.active or jobs.restarting:
                raise ValueError("Wait until the current scan or update is finished.")
            with store.open(True) as db:
                added = transfer.ingest(db, data)
                app_log(db, f"Imported {added} historical entries.")
                return jsonify(added=added)

    @app.post("/api/inventory/reset")
    def reset_inventory():
        if body().get("confirmation") != "CLEAR":
            raise ValueError("Type CLEAR to confirm.")
        with jobs.lock:
            if (
                jobs.active
                or plugin.lock.locked()
                or insights.lock.locked()
                or updates.lock.locked()
                or jobs.restarting
            ):
                raise ValueError("Wait for scans, plugins and updates to finish before clearing data.")
            with store.open(True) as db:
                pictures.invalidate()
                clear_inventory(db)
                app_log(db, "Inventory and scan history cleared.", "warning")
        return jsonify(ok=True)

    @app.get("/api/backup")
    def backup():
        with store.open() as db, closing(sqlite3.connect(":memory:")) as destination:
            db.backup(destination)
            return transfer.download(
                "frostscope.sqlite3", destination.serialize(), "application/octet-stream"
            )

    @app.route("/api/unifi", methods=["GET", "POST"])
    def consoles():
        with store.open() as db:
            if not settings(db)["unifi"]:
                abort(404)
            if request.method in ("GET", "HEAD"):
                return jsonify(insights.view(db))
        return jsonify(insights.act(body()))

    @app.get("/api/pihole")
    def dns():
        with store.open() as db:
            if not settings(db)["pihole"]:
                abort(404)
            view = plugin.view(db)
            tri_action.annotate(db, "dns", view["records"])
            return jsonify(view)

    @app.post("/api/pihole", defaults={"manage": False})
    @app.post("/api/pihole/servers", defaults={"manage": True})
    def dns_action(manage):
        # Settings changes and update restarts use the same lock. Reserve the
        # plugin here, then release the jobs lock before a connection test.
        with jobs.lock, store.open() as db:
            if not settings(db)["pihole"]:
                abort(404)
            if jobs.restarting:
                abort(503)
            data = body()
            if manage:
                plugin.reserve()
            else:
                op = data.get("action")
                if op == "import":
                    return jsonify(ops=dns_records.imported(data.get("csv")))
                if op == "review":
                    return jsonify(plugin.review(db, data))
                if op not in ("refresh", "commit"):
                    abort(400)
                plugin.start(data)
                return jsonify(started=True)
        return jsonify(plugin.manage(data))

    @app.get("/api/pihole/records.csv")
    def matrix_csv():
        with store.open() as db:
            if not settings(db)["pihole"]:
                abort(404)
            return transfer.matrix_file(plugin.view(db))

    @app.get("/api/pihole/<int:sid>/records")
    def saved_records(sid):
        with store.open() as db:
            if not settings(db)["pihole"]:
                abort(404)
            return jsonify(
                [dns_records.entry(t) for t in sorted(dns_records.triples(plugin._snapshot(db, sid)))]
            )

    @app.get("/api/pihole/<int:sid>.<fmt>")
    def dns_file(sid, fmt):
        with store.open() as db:
            if not settings(db)["pihole"] or fmt not in ("csv", "json"):
                abort(404)
            snap = db.execute("SELECT * FROM dns_snapshots WHERE id=?", (sid,)).fetchone()
            if not snap:
                abort(404)
            return transfer.dns_file(snap, fmt)

    if scheduler:
        request_id = os.getenv("FROSTSCOPE_CLEAR_INVENTORY_ONCE")
        if request_id and clear_once(store, request_id):
            print("Inventory and history cleared. Settings and DNS backups preserved.", flush=True)
        with store.open(True) as db:
            app_log(db, f"FrostScope v{VERSION} started.")
            if updates.releases.state().get("failure"):
                app_log(db, "An update failed its startup check. Automatic updates are paused.", "error")
        insights.schedule()
        jobs.schedule()
        pictures.schedule()
        updates.schedule()
    return app
