"""Prepare verified FrostScope Docker images for Portainer or Compose."""

import argparse
import hashlib
import hmac
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

GITHUB = "https://github.com/2004lkw/FrostScope-LAN/releases/download"
REPOSITORY = "ghcr.io/2004lkw/frostscope-lan"
PUBLIC = bytes.fromhex("04981a7f4f3b0f6b20bbb63705fc716e471c211f222669c896da12fc0bc45e95")
CONTEXT = b"FrostScope images v1\n"
SERVICES = {"browser": "frostscope-browser", "app": "frostscope"}


def version(text):
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){2}", text):
        raise ValueError("Expected a numeric release version.")
    return tuple(map(int, text.split(".")))


class ReleaseOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if target.scheme != "https" or target.netloc not in (
            "github.com",
            "release-assets.githubusercontent.com",
            "objects.githubusercontent.com",
        ):
            raise ValueError("Unexpected release location.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, path, limit, digest=None):
    check = hashlib.sha256()
    with build_opener(ReleaseOnly()).open(Request(url), timeout=60) as reply, path.open("xb") as out:
        while chunk := reply.read(1024 * 1024):
            limit -= len(chunk)
            if limit < 0:
                raise ValueError("Release file exceeded its size limit.")
            out.write(chunk)
            check.update(chunk)
    if digest is not None and not hmac.compare_digest(check.hexdigest(), digest):
        raise ValueError(f"Checksum failed for {path.name}.")


def verify(blob, requested, work):
    message = blob[64:]
    if not message.startswith(CONTEXT):
        raise ValueError("Invalid image manifest.")
    try:
        from cryptography.exceptions import InvalidSignature
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    except ImportError:
        (work / "key.der").write_bytes(bytes.fromhex("302a300506032b6570032100") + PUBLIC)
        (work / "signature").write_bytes(blob[:64])
        (work / "payload").write_bytes(message)
        result = subprocess.run(
            [
                "openssl",
                "pkeyutl",
                "-verify",
                "-pubin",
                "-inkey",
                "key.der",
                "-keyform",
                "DER",
                "-rawin",
                "-in",
                "payload",
                "-sigfile",
                "signature",
            ],
            cwd=work,
            capture_output=True,
        )
        if result.returncode:
            raise ValueError("Signature check failed. Verify the release and OpenSSL 3 installation.")
    else:
        try:
            Ed25519PublicKey.from_public_bytes(PUBLIC).verify(blob[:64], message)
        except InvalidSignature as exc:
            raise ValueError("Image release signature verification failed.") from exc
    meta = json.loads(message[len(CONTEXT) :])
    if meta["app"] != requested or version(meta["browser"]) > version(requested):
        raise ValueError("Unexpected image release.")
    return meta


def image(kind, tag):
    version(tag)
    return REPOSITORY + ":" + ("browser-" if kind == "browser" else "") + tag


def prepare(meta, arch, kinds, work):
    if arch not in ("amd64", "arm64"):
        raise ValueError("The Docker host must be amd64 or arm64.")
    files = {}
    for kind in kinds:
        filename = "FrostScope-" + ("browser-" if kind == "browser" else "") + arch + ".tar.gz"
        expected = meta["files"][filename]
        if not re.fullmatch("[a-f0-9]{64}", expected):
            raise ValueError("Missing or invalid image checksum.")
        print(f"Checking {filename}", flush=True)
        fetch(f"{GITHUB}/v{meta['app']}/{filename}", work / filename, 768 << 20, expected)
        files[kind] = work / filename
    # Check every requested archive before importing any image.
    for kind, path in files.items():
        subprocess.run(["docker", "image", "load", "-i", str(path)], check=True)
        tag = image(kind, meta[kind])
        actual = subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Os}}/{{.Architecture}}", tag], text=True
        ).strip()
        if actual != "linux/" + arch:
            raise ValueError("Image platform mismatch.")
        print(f"{SERVICES[kind]}   image: {tag}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="FrostScope release number, e.g. 0.10.0")
    parser.add_argument("--load", choices=["browser", "app", "both"], default="browser")
    parser.add_argument(
        "--apply", action="store_true", help="Load verified images into the Docker engine"
    )
    args = parser.parse_args()
    version(args.version)
    kinds = list(SERVICES) if args.load == "both" else [args.load]
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        name = "FrostScope-images.signed"
        fetch(f"{GITHUB}/v{args.version}/{name}", work / name, 8192)
        meta = verify((work / name).read_bytes(), args.version, work)
        for kind in kinds:
            print(f"{SERVICES[kind]}   image: {image(kind, meta[kind])}")
        if not args.apply:
            print("Preview only. Add --apply to load these images.")
            return
        arch = subprocess.check_output(["docker", "version", "--format", "{{.Server.Arch}}"], text=True)
        prepare(meta, arch.strip(), kinds, work)
        print("Images ready. Use the printed image tags with pull_policy: never and update the stack.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, subprocess.CalledProcessError, TypeError, ValueError, KeyError) as exc:
        sys.exit(f"Image preparation stopped. {exc}")
