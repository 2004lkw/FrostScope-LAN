import ast
import base64
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

import launcher
import package_app
from frostscope import VERSION, renderer
from tools import frostscope_images as images


class ImageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        (self.root / "files").mkdir()
        self.key = Ed25519PrivateKey.generate()
        self.assertEqual(images.PUBLIC, launcher.KEY.public_bytes_raw())
        self.enterContext(patch.object(images, "PUBLIC", self.key.public_key().public_bytes_raw()))
        for arch in ("amd64", "arm64"):
            for prefix in ("", "browser-"):
                name = f"FrostScope-{prefix}{arch}.tar.gz"
                (self.root / name).write_bytes(name.encode())
        self.manifest = package_app.image_manifest(self.key, self.root)

    def test_manifest_platform_and_integrity(self):
        meta = images.verify(self.manifest, VERSION, self.root)
        self.assertEqual(meta["browser"], renderer.IMAGE)
        for arch in ("amd64", "arm64"):
            name = f"FrostScope-browser-{arch}.tar.gz"
            self.assertEqual(meta["files"][name], hashlib.sha256(name.encode()).hexdigest())
        with self.assertRaises(ValueError):
            images.verify(self.manifest, "999.0.0", self.root)
        with self.assertRaises(ValueError):
            images.verify(self.manifest[:-1] + b"!", VERSION, self.root)
        with self.assertRaises(ValueError):
            images.prepare(meta, "unsupported", ["app"], self.root)

    def test_unsigned_or_corrupt_archives_never_reach_docker(self):
        meta = images.verify(self.manifest, VERSION, self.root)
        with (
            patch.object(images, "build_opener") as opener,
            patch.object(images.subprocess, "run") as load,
            redirect_stdout(io.StringIO()),
        ):
            first = b"FrostScope-browser-amd64.tar.gz"
            opener.return_value.open.side_effect = [io.BytesIO(first), io.BytesIO(b"corrupt")]
            with self.assertRaisesRegex(ValueError, "Checksum"):
                images.prepare(meta, "amd64", ["browser", "app"], self.root / "files")
            load.assert_not_called()

    def test_load_selected_service_only(self):
        meta = images.verify(self.manifest, VERSION, self.root)
        with (
            patch.object(images, "build_opener") as opener,
            patch.object(images.subprocess, "run") as load,
            patch.object(images.subprocess, "check_output", return_value="linux/arm64\n") as inspect,
            redirect_stdout(io.StringIO()),
        ):
            name = "FrostScope-browser-arm64.tar.gz"
            opener.return_value.open.return_value = io.BytesIO(name.encode())
            images.prepare(meta, "arm64", ["browser"], self.root / "files")
            load.assert_called_once_with(
                ["docker", "image", "load", "-i", str(self.root / "files" / name)], check=True
            )
            self.assertTrue(inspect.call_args.args[0][-1].endswith(":browser-" + renderer.IMAGE))

    def test_renderer_signature_is_bound_to_runtime_and_code(self):
        blob = package_app.bundle(self.key)
        with ZipFile(io.BytesIO(blob[64:])) as package:
            module = ast.parse(package.read("frostscope/_capture.py"))
            encoded = ast.literal_eval(module.body[0].value)
        data = base64.b64decode(encoded, validate=True)
        self.key.public_key().verify(data[:64], data[64:])
        self.assertTrue(data[64:].startswith(renderer.CONTEXT))
        payload = json.loads(data[64 + len(renderer.CONTEXT) :])
        self.assertEqual(payload["version"], VERSION)
        self.assertEqual(payload["runtime"], renderer.IMAGE)
        source = (launcher.ROOT / "browser/capture.mjs").read_text(encoding="utf8")
        self.assertEqual(payload["source"], source)
