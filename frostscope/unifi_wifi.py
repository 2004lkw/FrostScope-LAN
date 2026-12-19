"""Normalize reported client radio data without inferring a band from a channel."""

import re
from collections import Counter, defaultdict


def mac(value):
    if not isinstance(value, str):
        return ""
    raw = value.strip().lower().replace("-", ":")
    if re.fullmatch("[0-9a-f]{12}", raw):
        raw = ":".join(raw[i : i + 2] for i in range(0, 12, 2))
    if not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", raw):
        return ""
    return "" if raw in ("00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff") else raw


def number(value):
    if isinstance(value, str) and re.fullmatch(r"-?\d{1,5}", value.strip()):
        return int(value)
    if type(value) in (int, float) and -1000 <= value <= 10000:
        return round(value)
    return None


def band(row):
    for key in ("radio", "radio_band", "radioBand", "band", "wifiBand", "frequencyBand"):
        value = re.sub(r"[\s_-]", "", str(row.get(key, "")).lower()).removesuffix("hz")
        if value in ("ng", "2g", "2.4g", "2.4"):
            return "2.4 GHz"
        if value in ("na", "5g", "5"):
            return "5 GHz"
        if value in ("6e", "6g", "6"):
            return "6 GHz"
    for key in ("frequencyMHz", "frequencyMhz", "frequency", "freq"):
        mhz = number(row.get(key))
        if mhz is None:
            continue
        if 2400 <= mhz <= 2500:
            return "2.4 GHz"
        if 4900 <= mhz < 5925:
            return "5 GHz"
        if 5925 <= mhz <= 7125:
            return "6 GHz"
    return ""


def reading(row):
    wifi = {}
    for source in (row, row.get("wireless"), row.get("wifi")):
        if not isinstance(source, dict):
            continue
        if "band" not in wifi and (name := band(source)):
            wifi["band"] = name
        if "dbm" in wifi:
            continue
        for key in ("signalDbm", "signalStrengthDbm", "rssiDbm", "signal", "rssi"):
            dbm = number(source.get(key))
            # The controller can report a positive RSSI relative to noise instead of dBm.
            if dbm is not None and -110 <= dbm < 0:
                wifi["dbm"] = dbm
                wifi["bars"] = 1 + sum(dbm >= cut for cut in (-80, -75, -70, -60))
                break
    return wifi


def needs_station(d):
    if d["kind"] == "Wireless":
        return not d["mac"] or not {"band", "dbm"} <= d["wifi"].keys()
    return d["kind"] == "Client" or (d["kind"] == "Wired" and not d["mac"])


def supplement(devices, stations):
    """Only fill missing fields for this site's in-scope clients. Never add hosts."""
    by_mac = defaultdict(list)
    by_ip = defaultdict(list)
    counts = Counter(d["ip"] for d in devices)
    for station in stations:
        addr = mac(station.get("mac"))
        if addr:
            by_mac[addr].append(station)
        ip = station.get("ip")
        if isinstance(ip, str) and ip in counts:
            by_ip[ip].append(station)
    for d in devices:
        if not needs_station(d):
            continue
        if d["mac"]:
            matches = by_mac[d["mac"]]
        elif counts[d["ip"]] == 1:
            matches = by_ip[d["ip"]]
        else:
            continue
        if len(matches) != 1:
            continue
        station = matches[0]
        addr = mac(station.get("mac"))
        if not addr or station.get("ip") not in (None, "", d["ip"]) or len(by_mac[addr]) != 1:
            continue
        wired = station.get("is_wired")
        if (wired is True and d["kind"] == "Wireless") or (wired is False and d["kind"] == "Wired"):
            continue
        d["mac"] = addr
        if d["kind"] == "Client" and type(wired) is bool:
            d["kind"] = "Wired" if wired else "Wireless"
        if d["kind"] == "Wireless":
            d["wifi"] = {**reading(station), **d.get("wifi", {})}
