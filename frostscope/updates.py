"""Authenticated, opt-in application updates from a single public release feed."""

import json
import os
import threading
import time
from http.client import HTTPException
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from launcher import ASSET, LIMIT, Releases, atomic, verify, version

from . import VERSION
from .store import event, get, now, put

REPO = "2004lkw/FrostScope-LAN"
HOME = "https://github.com/" + REPO + "/releases"
API = "https://api.github.com/repos/" + REPO + "/releases/latest"


class GitHubOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        if dest.scheme != "https" or dest.netloc not in {
            "github.com",
            "release-assets.githubusercontent.com",
            "objects.githubusercontent.com",
        }:
            raise ValueError("Unexpected download location.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, limit):
    req = Request(
        url,
        headers={
            "User-Agent": "FrostScope",
            "Accept": "application/vnd.github+json" if url == API else "application/octet-stream",
        },
    )
    try:
        with build_opener(GitHubOnly()).open(req, timeout=10) as response:
            data = response.read(limit + 1)
            if len(data) > limit:
                raise ValueError("Release exceeded size limit.")
            return data
    except (HTTPException, OSError) as exc:
        raise ValueError(
            "Could not reach the GitHub release. Check connectivity or try again later."
        ) from exc


def latest():
    try:
        data = json.loads(download(API, 512 * 1024))
        name = data["tag_name"]
        if data["prerelease"] or data["draft"] or not name.startswith("v"):
            raise ValueError
        version(name[1:])
        return name[1:], any(
            item["name"] == ASSET and item["state"] == "uploaded" for item in data["assets"]
        )
    except (KeyError, AttributeError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError("Unexpected release metadata.") from exc


class Updates:
    def __init__(self, store, jobs, plugin):
        self.store, self.jobs, self.plugin = store, jobs, plugin
        self.lock = threading.Lock()
        self.enabled = "FROSTSCOPE_BASE" in os.environ
        self.releases = Releases(store.path.parent, os.getenv("FROSTSCOPE_BASE", VERSION))

    def status(self, db):
        state = self.releases.state()
        info = get(db, "updates", {})
        tag = info.get("latest")
        failed = state.get("failure")
        return dict(
            base=self.releases.base,
            current=VERSION,
            previous=state.get("previous"),
            enabled=self.enabled,
            automatic=bool(get(db, "auto_update", False) and not failed),
            checked=info.get("checked"),
            latest=tag,
            compatible=info.get("compatible", False),
            available=bool(tag and version(tag) > version(VERSION)),
            failure=failed,
            message=info.get("message", ""),
            notes=HOME + ("/tag/v" + tag if tag else "/latest"),
            restarting=self.jobs.restarting,
            busy=self.lock.locked(),
        )

    def check(self):
        tag, compatible = latest()
        with self.store.open(True) as db:
            put(db, "updates", dict(checked=now(), latest=tag, compatible=compatible))

    def change(self, action, value=None):
        if not self.lock.acquire(False):
            raise ValueError("An update operation is already running.")
        try:
            with self.store.open() as db:
                info = self.status(db)
            if self.jobs.restarting or self.releases.state().get("pending"):
                raise ValueError("Wait for FrostScope to finish restarting.")
            if action == "check":
                self.check()
            elif not self.enabled:
                raise ValueError("Use the FrostScope Docker image to install updates.")
            elif action == "automatic" and isinstance(value, bool):
                if value and info["failure"]:
                    raise ValueError("A startup failed. Install a working release manually first.")
                with self.store.open(True) as db:
                    put(db, "auto_update", value)
                    event(db, None, "Automatic updates", "On" if value else "Off")
            elif action in ("install", "rollback"):
                self.stage(info, value, action == "rollback")
            elif action == "scheduled":
                if not info["automatic"]:
                    return
                if now() - (info["checked"] or 0) >= 86400:
                    self.check()
                    with self.store.open() as db:
                        info = self.status(db)
                if (
                    info["available"]
                    and info["compatible"]
                    and not (self.jobs.active or self.plugin.lock.locked())
                ):
                    self.stage(info, info["latest"], False, automatic=True)
            else:
                raise ValueError("Unknown update action.")
        finally:
            self.lock.release()

    def stage(self, info, target, rollback, automatic=False):
        if self.jobs.active or self.plugin.lock.locked():
            raise ValueError("Wait for the active scan or Pi-hole operation to finish.")
        try:
            if rollback:
                if not target or target != info["previous"]:
                    raise ValueError("The previous version is unavailable.")
                self.releases.load(target)
            else:
                if not info["available"] or target != info["latest"] or not info["compatible"]:
                    raise ValueError("Check for a compatible update first.")
                version(target)
                blob = download(f"{HOME}/download/v{target}/{ASSET}", LIMIT)
                verify(blob, target)
                atomic(self.releases.bundle(target), blob)
            with self.jobs.lock:
                if self.jobs.active or self.plugin.lock.locked():
                    if automatic:
                        return
                    raise ValueError("Wait for the active scan or Pi-hole operation to finish.")
                state = self.releases.state()
                if state["current"] != VERSION or state.get("pending"):
                    raise ValueError("Application changed. Reload and try again.")
                with self.store.open(True) as db:
                    if rollback:
                        put(db, "auto_update", False)
                    event(
                        db,
                        None,
                        "Rollback requested" if rollback else "Update requested",
                        f"{VERSION} → {target}",
                    )
                state.pop("failure", None)
                state["pending"] = target
                self.releases.save(state)
                self.jobs.restarting = True
        except OSError as exc:
            raise ValueError("Check free space and permissions in the data volume.") from exc

    def schedule(self):
        def tick():
            while True:
                time.sleep(60)
                if self.jobs.restarting:
                    return
                try:
                    self.change("scheduled")
                except Exception:
                    if self.jobs.restarting:
                        return
                    with self.store.open(True) as db:
                        info = get(db, "updates", {})
                        info.update(
                            message="Automatic update failed. Check for updates to retry.", checked=now()
                        )
                        put(db, "updates", info)
                    time.sleep(3540)

        if self.enabled:
            threading.Thread(target=tick, daemon=True).start()
