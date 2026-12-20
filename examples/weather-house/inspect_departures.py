#!/usr/bin/env python3
"""Inspect the Weather House departure history (separate script).

Lives on m2 (local Date and time); use m2's MORPHEUS_URL / MORPHEUS_API_KEY / MORPHEUS_ACTOR:

    MORPHEUS_URL=https://m2.zeptosphere.org MORPHEUS_API_KEY=... \
    python3 inspect_departures.py [--json] [--limit 20] [--manifest weather-house.json]

Only Departure entities belonging to the manifest's House are shown. This script is
read-only; it never writes or deletes anything.
"""
import argparse
import json
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
for _candidate in (_HERE.parent.parent / "python-sdk", _HERE.parent / "python-sdk"):
    if _candidate.is_dir() and str(_candidate) not in sys.path:
        sys.path.insert(0, str(_candidate))
from morpheus_sdk import EntitySpace


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", type=Path, default=Path("weather-house.json"))
    parser.add_argument("--json", action="store_true", help="print JSON instead of a table")
    parser.add_argument("--limit", type=int, default=0, help="show only the newest N (0 = all)")
    args = parser.parse_args()

    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    house_id = manifest["house"]
    space = EntitySpace.from_env()
    departures = []
    for entity in space.query(type="Departure"):
        if entity.get("house") != house_id:
            continue
        row = {"@id": entity.identity, "@type": entity.type, **entity.payload}
        departures.append(row)
    departures.sort(key=lambda d: str(d.get("departedAt") or ""))
    if args.limit > 0:
        departures = departures[-args.limit:]

    if args.json:
        print(json.dumps(departures, indent=2, ensure_ascii=False))
        return

    print("%d departure(s) for house %s" % (len(departures), house_id))
    print("-" * 100)
    for d in departures:
        weather = d.get("weather") or {}
        when = str(d.get("departedAt") or "?")[:19].replace("T", " ")
        back = str(d.get("returnedAt") or "")[:19].replace("T", " ")
        status = d.get("status") or ("returned" if back else "outdoors")
        temp = weather.get("temperature")
        temp_text = "" if temp is None else ("%s°C" % temp)
        print("%s | %-7s | %-24s | %-28s | %s %s" % (
            d["@id"], status, when, (d.get("bandLabel") or d.get("band") or "—"),
            weather.get("condition") or "", temp_text))
        if back:
            print("%s | returned %s" % (" " * len(d["@id"]), back.replace("2026-", "")))
        print("%s | items: %s" % (" " * len(d["@id"]), ", ".join(d.get("items") or [])))
        outfits = d.get("outfits") or {}
        for name, outfit in outfits.items():
            print("%s |   %s: %s" % (" " * len(d["@id"]), name, outfit))


if __name__ == "__main__":
    main()
