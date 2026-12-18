"""Read-only image launcher. Only run bundled code or a signed compatible application."""

import hashlib
import io
import json
import logging
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener
from zipfile import BadZipFile, ZipFile

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

ROOT = Path(__file__).resolve().parent
KEY = Ed25519PublicKey.from_public_bytes(
    bytes.fromhex("04981a7f4f3b0f6b20bbb63705fc716e471c211f222669c896da12fc0bc45e95")
)
LIMIT = 4 * 1024 * 1024
# A change to this launcher, its trust key, or dependencies requires a fresh image.
RUNTIME = hashlib.sha256(
    b"\0".join(
        (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        for name in ("launcher.py", "requirements.txt", "Dockerfile")
    )
).hexdigest()[:20]
ASSET = f"FrostScope-app-{RUNTIME}.fsu"


def version(value):
    if not isinstance(value, str) or not re.fullmatch(
        r"(?:0|[1-9]\d{0,5})(?:\.(?:0|[1-9]\d{0,5})){2}", value, re.ASCII
    ):
        raise ValueError("Expected a stable numeric version.")
    return tuple(map(int, value.split(".")))


def verify(blob, expected, output=None):
    version(expected)
    if not 64 < len(blob) <= LIMIT:
        raise ValueError("Invalid application size.")
    try:
        KEY.verify(blob[:64], blob[64:])
        with ZipFile(io.BytesIO(blob[64:])) as archive:
            entries = archive.infolist()
            if (
                len(entries) > 150
                or len(set(archive.namelist())) != len(entries)
                or sum(i.file_size for i in entries) > 8 * LIMIT
            ):
                raise ValueError("Invalid bundle size.")
            if json.loads(archive.read("manifest.json")) != {"version": expected, "runtime": RUNTIME}:
                raise ValueError("Incompatible application bundle.")
            for entry in entries:
                name = entry.filename
                if name == "manifest.json":
                    continue
                if not re.fullmatch(
                    r"frostscope/(?:[\w-]+\.py|static/[\w-]+\.(?:css|js|html|svg))", name, re.ASCII
                ):
                    raise ValueError("Unexpected application file.")
                data = archive.read(entry)
                if output is not None:
                    dest = output / name
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with dest.open("xb") as stream:
                        stream.write(data)
            if not {
                "frostscope/__init__.py",
                "frostscope/__main__.py",
                "frostscope/app.py",
                "frostscope/static/index.html",
                "frostscope/static/app.js",
            } <= set(archive.namelist()):
                raise ValueError("Incomplete application bundle.")
    except (InvalidSignature, KeyError, BadZipFile, RuntimeError) as exc:
        raise ValueError("Application signature or archive check failed.") from exc


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        try:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            stream.close()
            Path(stream.name).unlink(missing_ok=True)
            raise
    try:
        os.replace(stream.name, path)
    finally:
        Path(stream.name).unlink(missing_ok=True)


class Releases:
    def __init__(self, folder, base):
        self.folder = Path(folder) / "updates"
        self.base = base
        self.file = self.folder / "active.json"

    def state(self):
        try:
            state = json.loads(self.file.read_bytes())
            if state["base"] == self.base and version(state["current"]) >= version(self.base):
                for name in ("previous", "pending"):
                    if state.get(name) and version(state[name]) < version(self.base):
                        raise ValueError
                return state
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return {"base": self.base, "current": self.base}

    def save(self, state):
        atomic(self.file, json.dumps(state).encode())

    def bundle(self, target):
        if version(target) <= version(self.base):
            raise ValueError("Expected a newer application.")
        return self.folder / (target + ".fsu")

    def load(self, target, output=None):
        if target != self.base:
            with self.bundle(target).open("rb") as f:
                verify(f.read(LIMIT + 1), target, output)

    def confirm(self, state, target):
        if state["current"] != target:
            state.update(previous=state["current"], current=target)
        state.pop("pending", None)
        self.save(state)
        for f in self.folder.glob("*.fsu"):
            if re.fullmatch(r"\d+\.\d+\.\d+\.fsu", f.name) and f.stem not in (
                target,
                state.get("previous"),
            ):
                try:
                    f.unlink()
                except OSError:
                    logging.warning("Could not remove old application bundle.")


def healthy(child, target):
    url = "http://127.0.0.1:" + os.getenv("PORT", "8720") + "/api/session"
    local = build_opener(ProxyHandler({}))
    end = time.monotonic() + 25
    while child.poll() is None and time.monotonic() < end:
        time.sleep(0.3)
        try:
            with local.open(url, timeout=2) as response:
                if json.load(response).get("version") == target:
                    return True
        except (OSError, ValueError):
            pass
    return False


def stop(child):
    if child and child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=6)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait()


def supervise():
    from frostscope import VERSION

    data = Path(os.getenv("FROSTSCOPE_DATA", "data")).resolve()
    releases = Releases(data, VERSION)
    child = None

    def shutdown(*_):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, shutdown)
    env = {
        **os.environ,
        "FROSTSCOPE_BASE": VERSION,
        "FROSTSCOPE_DATA": str(data),
        "PYTHONPATH": str(ROOT),
    }
    while True:
        state = releases.state()
        target = state.get("pending") or state["current"]
        with tempfile.TemporaryDirectory() as temp:
            try:
                releases.load(target, Path(temp))
                child = subprocess.Popen(
                    [sys.executable, "-m", "frostscope"],
                    cwd=ROOT if target == VERSION else temp,
                    env=env,
                )
                if not healthy(child, target):
                    raise ValueError("Startup health check failed.")
            except (OSError, ValueError):
                stop(child)
                if target == VERSION and target == state["current"]:
                    raise
                logging.error("Application failed to start. Recovering the previous release.")
                if target == state["current"]:
                    state["current"] = state.pop("previous", None) or VERSION
                elif target == state.get("previous"):
                    state.pop("previous")
                state.pop("pending", None)
                state["failure"] = target
                releases.save(state)
                continue
            except BaseException:
                stop(child)
                raise
            try:
                releases.confirm(state, target)
                while child.poll() is None:
                    time.sleep(1)
                    if releases.state().get("pending"):
                        time.sleep(1)
                        break
                if child.poll() is not None and not releases.state().get("pending"):
                    return child.returncode or 1
            finally:
                stop(child)
                child = None


if __name__ == "__main__":
    sys.exit(supervise())
