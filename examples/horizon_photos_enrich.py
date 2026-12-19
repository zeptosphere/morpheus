#!/usr/bin/env python3
"""Add destination-city or hotel photos to existing Horizon flight/hotel events.

Run on the Morpheus host:
    python3 examples/horizon_photos_enrich.py [--dry-run]

Reads /srv/morpheus/m1/config.json, uses the loopback API with the dev key,
and updates only CalendarEvent objects that need a cover. Idempotent.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.parse
import urllib.request

CONFIG = "/srv/morpheus/m1/config.json"
BASE = "http://127.0.0.1:8001"


def api(method, path, key, body=None):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"X-API-Key": key, "X-Actor": "owner", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.status, json.loads(resp.read() or b"{}")


def fetch_all(typ, key):
    _, data = api("GET", "/objects?type=%s&full=1" % typ, key)
    return [o for o in data.get("@graph", []) if isinstance(o, dict)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--config", default=CONFIG)
    args = parser.parse_args()

    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from app.horizon.photos import apply_event_photo, apply_journey_photo

    cfg = json.load(open(args.config))
    key = cfg["dev_api_key"]
    photo_dir = (cfg.get("mounts") or {}).get("horizon")
    places = {p.get("@id"): p for p in fetch_all("Place", key) if p.get("@id")}
    journeys = {j.get("@id"): j for j in fetch_all("Journey", key) if j.get("@id")}
    events = fetch_all("CalendarEvent", key)
    jrows = fetch_all("Journey", key)
    updated = skipped = failed = 0
    for ev in events:
        if ev.get("cover"):
            skipped += 1
            continue
        before = ev.get("cover")
        if not apply_event_photo(ev, places, journeys, photo_dir):
            continue
        if args.dry_run:
            print("WOULD UPDATE", ev.get("@id"), "|", ev.get("title"), "->", ev.get("cover"))
            updated += 1
            continue
        try:
            api("PUT", "/objects/" + urllib.parse.quote(ev["@id"], safe=""), key, ev)
            updated += 1
            print("updated", ev.get("@id"), "|", ev.get("title"), "->", ev.get("cover"))
        except Exception as exc:
            failed += 1
            print("FAILED", ev.get("@id"), exc)
            if before:
                ev["cover"] = before
    jupdated = jskipped = jfailed = 0
    for jr in jrows:
        if jr.get("cover"):
            jskipped += 1
            continue
        if not apply_journey_photo(jr, places, photo_dir):
            continue
        if args.dry_run:
            print("WOULD UPDATE JOURNEY", jr.get("@id"), "|", jr.get("title"), "->", jr.get("cover"))
            jupdated += 1
            continue
        try:
            api("PUT", "/objects/" + urllib.parse.quote(jr["@id"], safe=""), key, jr)
            jupdated += 1
            print("updated journey", jr.get("@id"), "|", jr.get("title"), "->", jr.get("cover"))
        except Exception as exc:
            jfailed += 1
            print("FAILED JOURNEY", jr.get("@id"), exc)
    print(json.dumps({"updated": updated, "already": skipped, "failed": failed,
                      "journeysUpdated": jupdated, "journeysAlready": jskipped,
                      "journeysFailed": jfailed}))


if __name__ == "__main__":
    main()
