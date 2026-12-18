"""Elapsed intervals and local calendar schedules, independent of the Docker host's clock zone."""

import re
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CALENDAR_FIELDS = ("schedule_mode", "schedule_days", "schedule_time", "schedule_zone")


def interval(cfg):
    return cfg["interval"] * 60 + cfg["interval_seconds"]


def zone(name):
    if name == "UTC":
        return timezone.utc
    try:
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_+./-]{0,79}", name) or name.startswith(
            ("posix/", "right/")
        ):
            raise ValueError
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError("Choose a supported time zone, such as UTC.") from None


def validate(cfg):
    if cfg["schedule_mode"] not in ("interval", "calendar"):
        raise ValueError("Choose an interval or a calendar schedule.")
    if not 0 <= cfg["interval_seconds"] <= 59 or not 1 <= interval(cfg) <= 30 * 86400:
        raise ValueError("Choose an interval from 1 second to 30 days.")
    if not 1 <= cfg["schedule_days"] <= 365:
        raise ValueError("Choose a repeat period from 1 to 365 days.")
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", cfg["schedule_time"], re.ASCII):
        raise ValueError("Choose a valid scan time.")
    if cfg["schedule_zone"] or cfg["schedule_mode"] == "calendar":
        zone(cfg["schedule_zone"])


def calendar_after(cfg, timestamp, previous=None):
    """Start at the next occurrence, then advance by local dates, even across DST."""
    tz = zone(cfg["schedule_zone"])
    clock = time.fromisoformat(cfg["schedule_time"])
    today = datetime.fromtimestamp(timestamp, tz).date()
    day, step = today, 1
    if previous is not None:
        anchor = datetime.fromtimestamp(previous, tz).date()
        step = cfg["schedule_days"]
        day = anchor + timedelta(days=max(0, (today - anchor).days // step) * step)
    # fold=0 takes the earlier repeated time and shifts a nonexistent time past the gap.
    candidate = int(datetime.combine(day, clock, tzinfo=tz).timestamp())
    if candidate <= timestamp:
        candidate = int(datetime.combine(day + timedelta(days=step), clock, tzinfo=tz).timestamp())
    return candidate
