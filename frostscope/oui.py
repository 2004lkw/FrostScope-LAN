"""Resolve existing MAC addresses locally using the longest assigned IEEE prefix."""

from functools import cache

from .unifi_wifi import mac


@cache
def assignments():
    from .oui_data import DATA

    return dict(line.split(" ", 1) for line in DATA.splitlines())


def lookup(value):
    raw = mac(value).replace(":", "").upper()
    if not raw:
        return "", ""
    flags = int(raw[:2], 16)
    if flags & 1:
        return "Group address", ""
    if flags & 2:
        return "Locally assigned", ""
    owners = assignments()
    for length in (9, 7, 6):
        prefix = raw[:length]
        if owner := owners.get(prefix):
            if owner == "Private":
                owner = "Private registration"
            return owner, prefix
    return "Unknown vendor", ""


def annotate(devices):
    for device in devices:
        device["vendor"], device["prefix"] = lookup(device.get("mac"))
