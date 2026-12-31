"""Build and sign an application bundle for the matching image runtime."""

import base64
import hashlib
import io
import json
import os
import sys
from zipfile import ZIP_DEFLATED, ZipFile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import launcher
from frostscope import VERSION, renderer
from frostscope.updates import newest_stable


def capture_release(key, tag):
    """Sign only the bounded capture module, for a specific isolated runtime."""
    launcher.version(tag)
    browser = launcher.ROOT / "browser"
    if json.loads((browser / "package.json").read_bytes())["version"] != renderer.IMAGE:
        raise ValueError("Capture runtime does not match the browser image.")
    code = (browser / "capture.mjs").read_text(encoding="utf8")
    message = (
        renderer.CONTEXT
        + json.dumps(
            dict(runtime=renderer.IMAGE, version=tag, source=code), separators=(",", ":")
        ).encode()
    )
    signed = base64.b64encode(key.sign(message) + message).decode("ascii")
    if len(signed) > 98304:
        raise ValueError("Capture release is too large.")
    return f'RELEASE = "{signed}"\n'.encode()


def bundle(key, tag=VERSION, root=launcher.ROOT):
    archive = io.BytesIO()
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps({"runtime": launcher.RUNTIME, "version": tag}))
        app = root / "frostscope"
        for path in sorted([*app.glob("*.py"), *app.glob("static/*")]):
            if path.name != "_capture.py" and path.is_file() and not path.is_symlink():
                z.write(path, path.relative_to(root).as_posix())
        z.writestr("frostscope/_capture.py", capture_release(key, tag))
    payload = archive.getvalue()
    return key.sign(payload) + payload


def image_manifest(key, root=launcher.ROOT):
    """Bind Docker image filenames, digests and immutable release versions together."""
    checksums = {}
    for service in ("", "browser-"):
        for arch in ("amd64", "arm64"):
            name = f"FrostScope-{service}{arch}.tar.gz"
            with (root / name).open("rb") as stream:
                checksums[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    payload = json.dumps(
        {"app": VERSION, "browser": renderer.IMAGE, "files": checksums}, sort_keys=True
    ).encode()
    data = b"FrostScope images v1\n" + payload
    return key.sign(data) + data


def promote(releases, tag=VERSION):
    latest = newest_stable(releases)
    return latest is None or launcher.version(tag) >= launcher.version(latest["tag_name"][1:])


if __name__ == "__main__":
    if os.getenv("GITHUB_REF_NAME") != "v" + VERSION:
        raise SystemExit("The release tag must match the application version.")
    if sys.argv[1:] == ["promote"]:
        print("true" if promote(json.load(sys.stdin)) else "false")
        raise SystemExit(0)
    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(os.environ.pop("FROSTSCOPE_RELEASE_KEY")))
    if sys.argv[1:] == ["images"]:
        manifest = image_manifest(key)
        launcher.KEY.verify(manifest[:64], manifest[64:])
        (launcher.ROOT / "FrostScope-images.signed").write_bytes(manifest)
        raise SystemExit(0)
    blob = bundle(key)
    launcher.verify(blob, VERSION)
    (launcher.ROOT / launcher.ASSET).write_bytes(blob)
    # The dashboard image also ships the matching, individually signed module.
    with ZipFile(io.BytesIO(blob[64:])) as archive:
        (launcher.ROOT / "frostscope/_capture.py").write_bytes(archive.read("frostscope/_capture.py"))
