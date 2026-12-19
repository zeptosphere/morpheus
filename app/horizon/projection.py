"""Temporal projection for the Horizon calendar app.

Horizon is a read model: events, journeys and possibilities are ordinary Morpheus
entities; this module selects those that overlap a bounded date window so the
client never fetches the whole entity space.
"""
from __future__ import annotations

import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def parse_date(value, name="date"):
    if not isinstance(value, str) or not value:
        raise ValueError("%s is required (YYYY-MM-DD)" % name)
    try:
        return datetime.date.fromisoformat(value)
    except ValueError:
        raise ValueError("%s must be YYYY-MM-DD" % name)


def _utc_instant(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc)
    except Exception:
        return None


def _zone(name):
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        raise ValueError("Unknown IANA time zone: %s" % name)


def day_bounds(from_date, to_date, tz_name):
    """UTC bounds for inclusive local dates [from_date, to_date] in tz_name."""
    try:
        tz = _zone(tz_name)
    except ValueError:
        raise
    start = datetime.datetime.combine(from_date, datetime.time.min, tzinfo=tz)
    end_exclusive = datetime.datetime.combine(to_date + datetime.timedelta(days=1),
                                              datetime.time.min, tzinfo=tz)
    return (start.astimezone(datetime.timezone.utc),
            end_exclusive.astimezone(datetime.timezone.utc))


def event_overlaps(ev, from_date, to_date, start_utc, end_utc):
    if not isinstance(ev, dict):
        return False
    status = str(ev.get("status") or "confirmed").lower()
    if status == "cancelled":
        return True  # shown (struck through) if it overlaps
    if ev.get("allDay"):
        try:
            s = datetime.date.fromisoformat(str(ev.get("startDate") or ""))
            e = datetime.date.fromisoformat(str(ev.get("endDate") or ""))
        except Exception:
            return False
        if e <= s:
            e = s + datetime.timedelta(days=1)
        return s < (to_date + datetime.timedelta(days=1)) and e > from_date
    s = _utc_instant(ev.get("start"))
    if s is None:
        return False
    e = _utc_instant(ev.get("end")) or s
    if e < s:
        e = s
    return e > start_utc and s < end_utc


def event_sort_key(ev):
    if ev.get("allDay"):
        try:
            d = datetime.date.fromisoformat(str(ev.get("startDate") or ""))
        except Exception:
            d = datetime.date.min
        return (0, d.isoformat(), str(ev.get("@id") or ""))
    s = _utc_instant(ev.get("start"))
    return (1, s.isoformat() if s else "9999", str(ev.get("@id") or ""))


def journey_overlaps(j, from_date, to_date):
    if not isinstance(j, dict):
        return False
    try:
        s = datetime.date.fromisoformat(str(j.get("startDate") or ""))
        e = datetime.date.fromisoformat(str(j.get("endDate") or "")) if j.get("endDate") else s
    except Exception:
        return False
    if e < s:
        e = s
    return s <= to_date and e >= from_date


def _refs_of(obj):
    refs = set()
    if not isinstance(obj, dict):
        return refs
    for key in ("place",):
        if isinstance(obj.get(key), str) and obj[key]:
            refs.add(obj[key])
    for key in ("participants",):
        value = obj.get(key)
        if isinstance(value, list):
            for item in value:
                if isinstance(item, str) and item:
                    refs.add(item)
    for key in ("destinations",):
        value = obj.get(key)
        if isinstance(value, list):
            for item in value:
                if isinstance(item, str) and item:
                    refs.add(item)
    return refs


def project(events, journeys, possibilities, places, persons, profile,
            from_date, to_date, tz_name):
    start_utc, end_utc = day_bounds(from_date, to_date, tz_name)
    ev = [e for e in events if event_overlaps(e, from_date, to_date, start_utc, end_utc)]
    ev.sort(key=event_sort_key)
    jr = [j for j in journeys if journey_overlaps(j, from_date, to_date)]
    jr.sort(key=lambda j: (str(j.get("startDate") or ""), str(j.get("@id") or "")))
    ps = sorted(possibilities, key=lambda p: (str(p.get("title") or "").lower(),
                                              str(p.get("@id") or "")))
    return {
        "from": from_date.isoformat(),
        "to": to_date.isoformat(),
        "timeZone": tz_name,
        "events": ev,
        "journeys": jr,
        "possibilities": ps,
        "places": places,
        "persons": persons,
        "profile": profile,
    }
