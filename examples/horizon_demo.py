#!/usr/bin/env python3
"""Seed or reset the fictional HORIZON-01 demo scenario.

    python examples/horizon_demo.py --seed --base http://127.0.0.1:8001 --key KEY
    python examples/horizon_demo.py --reset --base ... --key KEY

Only objects whose @id starts with ``horizon/demo/`` (and carry ``demo: true``)
are created or removed; personal Horizon data is never touched.
"""
import argparse
import datetime
import json
import os
import sys
import urllib.error
import urllib.request
from zoneinfo import ZoneInfo

TYPES = ("CalendarEvent", "Journey", "Possibility", "Place", "Person", "CalendarProfile")


def api(base, key, method, path, body=None, actor="owner"):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        base.rstrip("/") + path, data=data, method=method,
        headers={"X-API-Key": key, "Content-Type": "application/ld+json",
                 "X-Actor": actor})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def put(base, key, oid, obj):
    obj = dict(obj)
    obj.setdefault("@context", "https://sodea.org/context/1")
    obj["@id"] = oid
    obj["slug"] = oid
    status, body = api(base, key, "PUT", "/objects/" + oid, obj)
    if status not in (200, 201):
        raise SystemExit("PUT %s failed: %s %s" % (oid, status, body))


def wall(local_date, hhmm, tz):
    d = datetime.date.fromisoformat(local_date)
    hh, mm = [int(x) for x in hhmm.split(":")]
    return datetime.datetime(d.year, d.month, d.day, hh, mm,
                             tzinfo=ZoneInfo(tz)).astimezone(datetime.timezone.utc)


def iso(dt):
    return dt.astimezone(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def seed(base, key):
    today = datetime.date.today()
    d = lambda n: (today + datetime.timedelta(days=n)).isoformat()
    demo = {"demo": True}
    put(base, key, "horizon/demo/profile", {
        "@type": "CalendarProfile", "title": "Horizon profile",
        "homeTimeZone": "Europe/Paris", "displayTimeZone": "Europe/Paris",
        **demo,
    })
    put(base, key, "horizon/demo/place/lisbon", {
        "@type": "Place", "name": "Lisbon", "timeZone": "Europe/Lisbon",
        "address": "Lisboa, Portugal", **demo,
    })
    put(base, key, "horizon/demo/place/geneva", {
        "@type": "Place", "name": "Le Bistrot, Geneva", "timeZone": "Europe/Zurich",
        "address": "Rue de la Rôtisserie, Genève", **demo,
    })
    put(base, key, "horizon/demo/place/jura", {
        "@type": "Place", "name": "Jura", "timeZone": "Europe/Paris",
        "address": "Parc naturel régional du Haut-Jura", **demo,
    })
    put(base, key, "horizon/demo/person/marc", {
        "@type": "Person", "name": "Marc", "contact": "marc@example.invalid", **demo,
    })
    put(base, key, "horizon/demo/journey/lisbon", {
        "@type": "Journey", "title": "Lisbon in December",
        "startDate": d(4), "endDate": d(6),
        "homeTimeZone": "Europe/Paris", "destinationTimeZone": "Europe/Lisbon",
        "destinations": ["horizon/demo/place/lisbon"], "status": "confirmed",
        "cover": "/horizon/img-lisbon.jpg",
        "coverCredit": "Wikimedia Commons, Alfama Lisbon (CC BY-SA 4.0)",
        "note": "Three days by the river. Fictional demonstration journey.",
        **demo,
    })
    put(base, key, "horizon/demo/event/lunch", {
        "@type": "CalendarEvent", "title": "Lunch with Marc",
        "category": "social", "status": "confirmed", "allDay": False,
        "start": iso(wall(d(0), "12:30", "Europe/Paris")),
        "end": iso(wall(d(0), "14:00", "Europe/Paris")),
        "timeZone": "Europe/Paris", "place": "horizon/demo/place/geneva",
        "participants": ["horizon/demo/person/marc"], "travelMinutes": 25,
        "note": "A table by the window.", **demo,
    })
    put(base, key, "horizon/demo/event/flight", {
        "@type": "CalendarEvent", "title": "Flight to Lisbon",
        "category": "travel", "status": "confirmed", "allDay": False,
        "start": iso(wall(d(4), "08:15", "Europe/Paris")),
        "end": iso(wall(d(4), "09:45", "Europe/Lisbon")),
        "timeZone": "Europe/Paris", "endTimeZone": "Europe/Lisbon",
        "place": "horizon/demo/place/lisbon", "journey": "horizon/demo/journey/lisbon",
        "bookingReference": "DEMO-7Q2P", "note": "Fictional flight.", **demo,
    })
    put(base, key, "horizon/demo/event/dinner", {
        "@type": "CalendarEvent", "title": "Dinner with Marc",
        "category": "social", "status": "confirmed", "allDay": False,
        "start": iso(wall(d(4), "20:00", "Europe/Lisbon")),
        "end": iso(wall(d(4), "21:30", "Europe/Lisbon")),
        "timeZone": "Europe/Lisbon", "place": "horizon/demo/place/lisbon",
        "participants": ["horizon/demo/person/marc"], "journey": "horizon/demo/journey/lisbon",
        **demo,
    })
    put(base, key, "horizon/demo/possibility/jazz", {
        "@type": "Possibility", "title": "Jazz at the dock",
        "description": "A small club on the waterfront, late sets.",
        "place": "horizon/demo/place/lisbon",
        "validFrom": d(-10), "validTo": d(40),
        "openingHours": "Thu–Sat 21:00–01:00", "durationMinutes": 120,
        "sourceUrl": "https://example.invalid/jazz-dock",
        "status": "saved", "journey": "horizon/demo/journey/lisbon", **demo,
    })
    put(base, key, "horizon/demo/event/jazz", {
        "@type": "CalendarEvent", "title": "Jazz at the dock",
        "category": "cultural", "status": "confirmed", "allDay": False,
        "start": iso(wall(d(5), "21:00", "Europe/Lisbon")),
        "end": iso(wall(d(5), "23:00", "Europe/Lisbon")),
        "timeZone": "Europe/Lisbon", "place": "horizon/demo/place/lisbon",
        "journey": "horizon/demo/journey/lisbon",
        "possibility": "horizon/demo/possibility/jazz", **demo,
    })
    put(base, key, "horizon/demo/possibility/jura", {
        "@type": "Possibility", "title": "A walk in the Jura?",
        "description": "A winter ridge walk above the cloud line — an hour from Geneva.",
        "place": "horizon/demo/place/jura",
        "validFrom": d(-10), "validTo": d(90),
        "openingHours": "Daylight, weather permitting", "durationMinutes": 210,
        "sourceUrl": "https://example.invalid/jura-walk",
        "cover": "/horizon/img-jura.jpg",
        "coverCredit": "Wikimedia Commons, Jura mountains in winter (CC BY-SA 3.0)",
        "status": "saved", **demo,
    })
    put(base, key, "horizon/demo/possibility/maat", {
        "@type": "Possibility", "title": "MAAT — architecture and art",
        "description": "Riverside museum; architecture and contemporary art.",
        "place": "horizon/demo/place/lisbon",
        "validFrom": d(-20), "validTo": d(120),
        "openingHours": "Daily 10:00–19:00", "durationMinutes": 150,
        "sourceUrl": "https://example.invalid/maat",
        "status": "saved", **demo,
    })
    put(base, key, "horizon/demo/event/doctor", {
        "@type": "CalendarEvent", "title": "Doctor — annual check-up",
        "category": "health", "status": "confirmed", "allDay": False,
        "start": iso(wall(d(8), "09:30", "Europe/Paris")),
        "end": iso(wall(d(8), "10:00", "Europe/Paris")),
        "timeZone": "Europe/Paris", "note": "Bring the previous results.",
        "_private": {"acl": {"read": ["owner"], "write": ["owner"]}},
        **demo,
    })
    print("Seeded demo objects around %s" % today.isoformat())


def reset(base, key):
    deleted = 0
    for typ in TYPES:
        status, body = api(base, key, "GET", "/objects?type=" + typ + "&full=1")
        if status != 200:
            continue
        for obj in body.get("@graph", []):
            oid = obj.get("@id")
            if isinstance(oid, str) and oid.startswith("horizon/demo/") and obj.get("demo") is True:
                st, _ = api(base, key, "DELETE", "/objects/" + oid)
                if st == 200:
                    deleted += 1
    print("Removed %d demo objects" % deleted)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://127.0.0.1:8001")
    p.add_argument("--key", default=os.environ.get("MORPHEUS_KEY", ""))
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--seed", action="store_true")
    g.add_argument("--reset", action="store_true")
    a = p.parse_args()
    if not a.key:
        sys.exit("--key or MORPHEUS_KEY is required")
    if a.seed:
        seed(a.base, a.key)
    else:
        reset(a.base, a.key)


if __name__ == "__main__":
    main()
