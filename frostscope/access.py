"""Dashboard credentials live outside inventory data and never appear in exports."""

import hmac
import os
import re
import secrets
import time
from pathlib import Path

from werkzeug.security import check_password_hash, generate_password_hash

from launcher import atomic

SCRYPT = "scrypt:32768:8:3"


def secret_file(filename):
    # Do not include file contents or mount locations in client errors.
    try:
        with Path(filename).open("rb") as f:
            raw = f.read(16385)
        if len(raw) > 16384:
            raise ValueError
        value = raw.decode("utf-8").rstrip("\r\n")
        if not value or "\n" in value or "\r" in value:
            raise ValueError
        return value
    except (OSError, ValueError):
        raise ValueError(
            "Check that the mounted password file is readable and contains one line."
        ) from None


class Access:
    def __init__(self, directory, password=None):
        self.path = Path(directory) / "dashboard.scrypt"
        self.code = None
        self.expires = 0
        self.digest = None
        filename = os.getenv("FROSTSCOPE_PASSWORD_FILE") if password is None else None
        legacy = os.getenv("FROSTSCOPE_PASSWORD") if password is None else password
        self.source = "file" if filename else "legacy" if legacy else "volume"
        if filename and legacy:
            raise ValueError("Use only one dashboard password source.")
        if filename:
            self.save(secret_file(filename))
        elif self.path.exists():
            self.digest = self.path.read_text(encoding="ascii").strip()
            if not re.fullmatch(r"scrypt:32768:8:3\$[A-Za-z0-9]{16}\$[a-f0-9]{128}", self.digest):
                raise ValueError(
                    "The saved dashboard hash is invalid. Restore it or mount a password file."
                )
        elif legacy:
            # Migrate once. A stale stack variable cannot undo a later password change.
            self.save(legacy)
        else:
            self.code = secrets.token_urlsafe(18)
            self.expires = time.monotonic() + 900
            print(f"FrostScope one-time setup code (15 minutes): {self.code}", flush=True)

    def save(self, password):
        if not isinstance(password, str) or not 12 <= len(password) <= 4096:
            raise ValueError("Use a passphrase of 12 to 4,096 characters.")
        digest = generate_password_hash(password, method=SCRYPT)
        atomic(self.path, digest.encode("ascii"))
        self.digest = digest
        self.code = None

    def verify(self, password):
        return bool(
            self.digest
            and isinstance(password, str)
            and len(password) <= 4096
            and check_password_hash(self.digest, password)
        )

    def setup(self, code, password):
        if self.code is None or time.monotonic() >= self.expires:
            raise ValueError("Setup expired. Restart the container to get a new code.")
        if not isinstance(code, str) or not hmac.compare_digest(self.code.encode(), code.encode()):
            return False
        self.save(password)
        return True
