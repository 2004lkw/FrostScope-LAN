"""Authenticated, opt-in application updates from a single public release feed."""

import errno
import json
import os
import socket
import ssl
import threading
import time
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from launcher import ASSET, LIMIT, Releases, atomic, verify, version

from . import VERSION
from .store import app_log, event, get, now, put

REPO = "2004lkw/FrostScope-LAN"
HOME = "https://github.com/" + REPO + "/releases"
API = "https://api.github.com/repos/" + REPO + "/releases?per_page=10"


class GitHubOnly(HTTPRedirectHandler):
    redirected_to = None

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        if dest.scheme != "https" or dest.netloc not in {
            "github.com",
            "release-assets.githubusercontent.com",
            "objects.githubusercontent.com",
        }:
            raise ValueError("Unexpected download location.")
        self.redirected_to = dest.hostname
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class ReleaseError(ValueError):
    """A user-facing diagnosis without raw URLs, headers or exception text."""


def network_error(host, exc):
    if isinstance(exc, HTTPError):
        if exc.code == 429 or (
            exc.code == 403 and (exc.headers or {}).get("X-RateLimit-Remaining") == "0"
        ):
            return f"GitHub rate limit reached on {host} (HTTP {exc.code}). Try again later."
        if exc.code == 404:
            return f"Release or download not found on {host} (HTTP 404). Check the release on GitHub."
        return f"{host} returned HTTP {exc.code}. Check access to GitHub from the container."
    cause = exc.reason if isinstance(exc, URLError) else exc
    if isinstance(cause, socket.gaierror):
        return f"DNS lookup failed for {host}. Check the container’s DNS servers and their availability."
    if isinstance(cause, ssl.SSLCertVerificationError):
        return (
            f"Certificate verification failed for {host}. Check the host clock and trusted certificates."
        )
    if isinstance(cause, ssl.SSLError):
        return f"TLS negotiation failed with {host}. Check HTTPS access from the container."
    if isinstance(cause, TimeoutError):
        return f"HTTPS request to {host} timed out. Check outbound access on TCP port 443."
    if isinstance(cause, ConnectionRefusedError):
        return f"Connection to {host} was refused. Check outbound access on TCP port 443."
    if getattr(cause, "errno", None) in (errno.ENETUNREACH, errno.EHOSTUNREACH):
        return f"No route to {host}. Check the container’s network and gateway."
    return f"HTTPS request to {host} failed. Check the container’s connection to GitHub."


def download(url, limit):
    redirects = GitHubOnly()
    req = Request(
        url,
        headers={
            "User-Agent": "FrostScope",
            "Accept": "application/vnd.github+json" if url == API else "application/octet-stream",
        },
    )
    try:
        with build_opener(redirects).open(req, timeout=10) as response:
            data = response.read(limit + 1)
            if len(data) > limit:
                raise ValueError("Release exceeded size limit.")
            return data
    except (HTTPException, OSError) as exc:
        message = network_error(redirects.redirected_to or urlsplit(url).hostname, exc)
        if isinstance(exc, HTTPError):
            exc.close()
        raise ReleaseError(message) from exc


def newest_stable(releases):
    """Build completion order and GitHub's Latest label can disagree with version order."""
    if not isinstance(releases, list):
        raise ValueError("Unexpected release metadata.")
    best, selected = (), None
    for release in releases:
        if (
            not isinstance(release, dict)
            or release.get("draft") is not False
            or release.get("prerelease") is not False
        ):
            continue
        tag = release.get("tag_name")
        if not isinstance(tag, str) or not tag.startswith("v"):
            continue
        try:
            number = version(tag[1:])
        except ValueError:
            continue
        if number > best:
            best, selected = number, release
    return selected


def latest():
    try:
        data = newest_stable(json.loads(download(API, 2 * 1024 * 1024)))
        if data is None or not isinstance(data.get("assets"), list):
            raise ValueError("No stable release metadata.")
        return data["tag_name"][1:], any(
            item["name"] == ASSET and item["state"] == "uploaded" for item in data["assets"]
        )
    except (KeyError, AttributeError, TypeError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("Unexpected release metadata.") from exc


class Updates:
    def __init__(self, store, jobs, plugin, insights=None, pictures=None):
        self.pictures = pictures
        self.insights = insights
        self.store, self.jobs, self.plugin = store, jobs, plugin
        self.lock = threading.Lock()
        self.enabled = "FROSTSCOPE_BASE" in os.environ
        self.releases = Releases(store.path.parent, os.getenv("FROSTSCOPE_BASE", VERSION))

    def plugins_busy(self):
        return (
            self.plugin.lock.locked()
            or (self.insights is not None and self.insights.lock.locked())
            or (self.pictures is not None and self.pictures.lock.locked())
        )

    def status(self, db):
        state = self.releases.state()
        info = get(db, "updates", {})
        tag = info.get("latest")
        failed = state.get("failure")
        return dict(
            browser=self.pictures.update_status() if self.pictures else None,
            base=self.releases.base,
            current=VERSION,
            previous=state.get("previous"),
            enabled=self.enabled,
            automatic=bool(get(db, "auto_update", False) and not failed),
            checked=info.get("checked"),
            retry_after=info.get("retry_after"),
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
        try:
            tag, compatible = latest()
        except ValueError as exc:
            message = (
                str(exc) if isinstance(exc, ReleaseError) else "Invalid release metadata from GitHub."
            )
            self.report_error(message, checking=True)
            raise ReleaseError(message) from exc
        with self.store.open(True) as db:
            put(db, "updates", dict(checked=now(), latest=tag, compatible=compatible))
            status = "compatible" if compatible else "requires a new Docker image"
            app_log(db, f"GitHub update check succeeded. Latest release v{tag} ({status}).")

    def report_error(self, message, checking=False):
        with self.store.open(True) as db:
            info = dict(checked=now()) if checking else get(db, "updates", {})
            info.update(message=message, retry_after=now() + 3600)
            put(db, "updates", info)
            app_log(db, message, "error")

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
                    app_log(db, "Automatic updates " + ("enabled." if value else "disabled."))
            elif action in ("install", "rollback"):
                self.stage(info, value, action == "rollback")
            elif action == "scheduled":
                if not info["automatic"]:
                    return
                if info["retry_after"] and now() < info["retry_after"]:
                    return
                if info["retry_after"] or now() - (info["checked"] or 0) >= 86400:
                    self.check()
                    with self.store.open() as db:
                        info = self.status(db)
                if (
                    info["available"]
                    and info["compatible"]
                    and not (self.jobs.active or self.plugins_busy())
                ):
                    self.stage(info, info["latest"], False, automatic=True)
            else:
                raise ValueError("Unknown update action.")
        finally:
            self.lock.release()

    def stage(self, info, target, rollback, automatic=False):
        if self.jobs.active or self.plugins_busy():
            raise ValueError("Wait for the active scan, screenshot or add-on operation to finish.")
        try:
            if rollback:
                if not target or target != info["previous"]:
                    raise ValueError("The previous version is unavailable.")
                self.releases.load(target)
            else:
                if not info["available"] or target != info["latest"] or not info["compatible"]:
                    raise ValueError("Check for a compatible update first.")
                version(target)
                try:
                    blob = download(f"{HOME}/download/v{target}/{ASSET}", LIMIT)
                    verify(blob, target)
                except ValueError as exc:
                    message = (
                        str(exc)
                        if isinstance(exc, ReleaseError)
                        else "Release validation failed. The application was not installed."
                    )
                    self.report_error(message)
                    raise ReleaseError(message) from exc
                atomic(self.releases.bundle(target), blob)
            with self.jobs.lock:
                if self.jobs.active or self.plugins_busy():
                    if automatic:
                        return
                    raise ValueError(
                        "Wait for the active scan, screenshot or add-on operation to finish."
                    )
                state = self.releases.state()
                if state["current"] != VERSION or state.get("pending"):
                    raise ValueError("Application changed. Reload and try again.")
                with self.store.open(True) as db:
                    if rollback:
                        put(db, "auto_update", False)
                    action = "Rollback" if rollback else "Automatic update" if automatic else "Update"
                    app_log(db, f"{action} verified. Restarting from v{VERSION} to v{target}.")
                    info = get(db, "updates", {})
                    info.pop("retry_after", None)
                    info.pop("message", None)
                    put(db, "updates", info)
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
                except ReleaseError:
                    # The precise failure and next retry are already persisted.
                    continue
                except Exception:
                    if self.jobs.restarting:
                        return
                    self.report_error("Automatic update failed. Check for updates to retry.")
                    time.sleep(3540)

        if self.enabled:
            threading.Thread(target=tick, daemon=True).start()
