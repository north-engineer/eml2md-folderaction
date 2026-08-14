"""Just enough iCalendar to describe a meeting invite in frontmatter."""

import datetime as dt
import re
from typing import Dict, List, Optional

try:
    from zoneinfo import ZoneInfo
except ImportError:                                   # pragma: no cover
    ZoneInfo = None

_ESCAPES = {"\\n": "\n", "\\N": "\n", "\\,": ",", "\\;": ";", "\\\\": "\\"}


def unfold(text: str) -> List[str]:
    """RFC 5545 line unfolding: a leading space/tab continues the line."""
    lines: List[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _unescape(value: str) -> str:
    out = value
    for src, dst in _ESCAPES.items():
        out = out.replace(src, dst)
    return out


def _split(line: str):
    """``NAME;PARAM=X:value`` -> ``(name, params, value)``."""
    idx = line.find(":")
    if idx < 0:
        return None
    head, value = line[:idx], line[idx + 1:]
    bits = head.split(";")
    name = bits[0].upper()
    params: Dict[str, str] = {}
    for bit in bits[1:]:
        if "=" in bit:
            key, val = bit.split("=", 1)
            params[key.upper()] = val.strip('"')
    return name, params, _unescape(value)


def _parse_dt(value: str, params: Dict[str, str]):
    """Return an aware/naive datetime, a date, or None."""
    value = value.strip()
    fmt_date = "%Y%m%d"
    try:
        if params.get("VALUE") == "DATE" or (len(value) == 8 and value.isdigit()):
            return dt.datetime.strptime(value, fmt_date).date()
        if value.endswith("Z"):
            return dt.datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(
                tzinfo=dt.timezone.utc)
        naive = dt.datetime.strptime(value, "%Y%m%dT%H%M%S")
    except ValueError:
        return None
    tzid = params.get("TZID")
    if tzid and ZoneInfo is not None:
        try:
            return naive.replace(tzinfo=ZoneInfo(_normalize_tzid(tzid)))
        except Exception:
            return naive
    return naive


# Outlook writes Windows timezone names; map the ones that actually show up.
_WINDOWS_TZ = {
    "Eastern Standard Time": "America/New_York",
    "Central Standard Time": "America/Chicago",
    "Mountain Standard Time": "America/Denver",
    "Pacific Standard Time": "America/Los_Angeles",
    "US Mountain Standard Time": "America/Phoenix",
    "GMT Standard Time": "Europe/London",
    "W. Europe Standard Time": "Europe/Berlin",
    "Central Europe Standard Time": "Europe/Budapest",
    "UTC": "UTC",
}


def _normalize_tzid(tzid: str) -> str:
    tzid = tzid.strip()
    if tzid.startswith("/"):                     # e.g. /freeassociation.sourceforge.net/
        tzid = tzid.rsplit("/", 1)[-1]
    return _WINDOWS_TZ.get(tzid, tzid)


def _address(value: str) -> str:
    return re.sub(r"(?i)^mailto:", "", value.strip())


class Event(dict):
    """A flattened VEVENT. Keys are only present when the invite had them."""


def parse_events(text: str) -> List[Event]:
    events: List[Event] = []
    current: Optional[Event] = None
    attendees: List[str] = []
    for line in unfold(text):
        if not line.strip():
            continue
        parsed = _split(line)
        if not parsed:
            continue
        name, params, value = parsed
        if name == "BEGIN" and value.upper() == "VEVENT":
            current, attendees = Event(), []
            continue
        if name == "END" and value.upper() == "VEVENT":
            if current is not None:
                if attendees:
                    current["attendees"] = attendees
                events.append(current)
            current = None
            continue
        if current is None:
            continue
        if name == "SUMMARY":
            current["summary"] = value.strip()
        elif name == "LOCATION":
            current["location"] = value.strip()
        elif name == "UID":
            current["uid"] = value.strip()
        elif name == "STATUS":
            current["status"] = value.strip()
        elif name == "RRULE":
            current["recurrence"] = value.strip()
        elif name == "ORGANIZER":
            current["organizer"] = _address(value)
            if "CN" in params:
                current["organizer_name"] = params["CN"]
        elif name == "ATTENDEE":
            attendees.append(_address(value))
        elif name in ("DTSTART", "DTEND"):
            when = _parse_dt(value, params)
            if when is not None:
                current[name.lower()] = when
    return events


def format_when(value) -> str:
    if isinstance(value, dt.datetime):
        return value.replace(microsecond=0).isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    return str(value)


def to_local(value, tz):
    """Convert an aware datetime into ``tz``; leave dates and naive values be."""
    if isinstance(value, dt.datetime) and value.tzinfo is not None and tz is not None:
        return value.astimezone(tz)
    return value
