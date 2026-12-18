"""Build and sign an application bundle for the matching image runtime."""

import io
import json
import os
from zipfile import ZIP_DEFLATED, ZipFile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import launcher
from frostscope import VERSION


def bundle(key, tag=VERSION, root=launcher.ROOT):
    archive = io.BytesIO()
    with ZipFile(archive, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps({"runtime": launcher.RUNTIME, "version": tag}))
        app = root / "frostscope"
        for path in sorted([*app.glob("*.py"), *app.glob("static/*")]):
            if path.is_file() and not path.is_symlink():
                z.write(path, path.relative_to(root).as_posix())
    payload = archive.getvalue()
    return key.sign(payload) + payload


if __name__ == "__main__":
    if os.getenv("GITHUB_REF_NAME") != "v" + VERSION:
        raise SystemExit("The release tag must match the application version.")
    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(os.environ.pop("FROSTSCOPE_RELEASE_KEY")))
    blob = bundle(key)
    launcher.verify(blob, VERSION)
    (launcher.ROOT / launcher.ASSET).write_bytes(blob)
