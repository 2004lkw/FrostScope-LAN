"""Private Pi-hole server settings. Keep credentials out of the inventory and its exports."""

import hashlib
import json
import os
import re
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken

from launcher import atomic

from .scope import private

LIMIT = 16


def origin(value):
    """Accept a private address or a pasted Pi-hole admin URL. Store only the origin."""
    try:
        value = value.strip()
        if re.search(r"[\s?#@\\\x00-\x1f]", value):
            raise ValueError
        u = urlsplit(value if "://" in value else "http://" + value)
        default = {"http": 80, "https": 443}[u.scheme]
        if u.path.rstrip("/") not in ("", "/admin", "/api") or u.netloc.endswith(":") or u.port == 0:
            raise ValueError
        host = private(u.hostname)
        return f"{u.scheme}://{host}" + (f":{u.port}" if u.port and u.port != default else "")
    except (ValueError, AttributeError, KeyError, TypeError):
        raise ValueError("Enter a private IPv4 address or HTTP(S) URL with an optional port.") from None


def candidate(servers, data):
    slot = data.get("slot")
    old = {}
    if slot is None:
        used = {s["slot"] for s in servers}
        slot = next((i for i in range(1, LIMIT + 1) if i not in used), None)
        if slot is None:
            raise ValueError(f"Pi-hole Sync supports up to {LIMIT} servers.")
    else:
        old = next((s for s in servers if s["slot"] == slot), None)
        if type(slot) is not int or not old:
            raise ValueError("Server no longer available. Reload Pi-hole Sync.")
    if data.get("action") == "remove":
        if not old:
            raise ValueError("Choose a server to remove.")
        return old
    address = origin(data.get("address", old.get("address")))
    if any(s["address"] == address and s["slot"] != slot for s in servers):
        raise ValueError("This Pi-hole address is already in the list.")
    name = data.get("node", old.get("node", ""))
    if not isinstance(name, str) or len(name.strip()) > 80:
        raise ValueError("Use up to 80 characters for the server name.")
    pin = data.get("fingerprint", old.get("fingerprint", ""))
    if not isinstance(pin, str):
        raise ValueError("Invalid TLS fingerprint.")
    pin = pin.strip().replace(":", "").lower()
    if pin and (not address.startswith("https://") or not re.fullmatch("[0-9a-f]{64}", pin)):
        raise ValueError("A certificate fingerprint needs HTTPS and a 64-digit SHA-256 hex value.")
    mode = data.get("auth", old.get("auth"))
    if mode not in ("password", "none"):
        raise ValueError("Choose Password or No authentication.")
    password = data.get("password", "") if mode == "password" else ""
    if not isinstance(password, str) or len(password) > 1024:
        raise ValueError("Invalid Pi-hole password.")
    if mode == "password" and not password:
        # Never send a stored password to another destination or under a different TLS policy.
        if old.get("address") == address and old.get("fingerprint") == pin:
            password = old.get("password", "")
        if not password:
            raise ValueError("Enter a password for this address or choose No authentication.")
    protected = data.get("readonly", old.get("readonly", False))
    if type(protected) is not bool:
        raise ValueError("Invalid server permission.")
    return dict(
        readonly=protected,
        slot=slot,
        node=name.strip() or f"Pi-hole {slot}",
        address=address,
        auth=mode,
        password=password,
        fingerprint=pin,
    )


def nodes():
    """Keep existing stack entries usable until the first dashboard edit."""
    servers = []
    for i in range(1, LIMIT + 1):
        key = f"PIHOLE_{i}_"
        address = os.getenv(key + "URL", "").strip()
        if not address:
            continue
        password = os.getenv(key + "PASSWORD", "")
        server = candidate(
            servers,
            dict(
                node=os.getenv(key + "NAME") or f"Pi-hole {i}",
                address=address,
                auth="password" if password else "none",
                password=password,
                fingerprint=os.getenv(key + "FINGERPRINT", ""),
            ),
        )
        server["slot"] = i
        servers.append(server)
    return servers


def public(server):
    result = {k: server[k] for k in ("slot", "node", "address", "auth", "fingerprint") if k in server}
    if server.get("readonly"):
        result["readonly"] = True
    return result


class ServerList:
    def __init__(self, directory, prefix="pihole-servers", label="Pi-hole"):
        self.file = directory / (prefix + ".enc")
        self.key = directory / (prefix + ".key")
        self.label = label

    def read(self):
        try:
            payload = self.file.read_bytes()
        except FileNotFoundError:
            return None
        try:
            config = Fernet(self.key.read_bytes()).decrypt(payload)
            return json.loads(config), hashlib.sha256(payload).hexdigest()
        except (OSError, InvalidToken, ValueError):
            raise ValueError(
                f"Cannot unlock {self.label} servers. Restore the matching server file and key from the data volume."
            ) from None

    def write(self, servers):
        try:
            if not self.key.exists():
                if self.file.exists():
                    raise ValueError(f"Restore the {self.label} server key from the data volume.")
                atomic(self.key, Fernet.generate_key())
            cipher = Fernet(self.key.read_bytes())
            atomic(self.file, cipher.encrypt(json.dumps(servers).encode()))
        except OSError:
            raise ValueError(
                f"Cannot save {self.label} servers. Check the data volume permissions."
            ) from None
