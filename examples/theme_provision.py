#!/usr/bin/env python3
"""Provision THEME-01 ApplicationTheme entities and the preferences entity.

    python examples/theme_provision.py --base http://127.0.0.1:8001 --key KEY
    python examples/theme_provision.py --base ... --key ... --reset-preferences

Themes are upserted at stable IDs themes/parchment … themes/ink-sand. Preferences
are created only when absent unless --reset-preferences is given.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

from theme_definitions import PALETTES

PREF_ID = "urn:dev:themes:preferences"
PREF_TYPE = "ThemePreferences"


def api(base, key, method, path, body=None, actor="theme-provision"):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        base.rstrip("/") + path, data=data, method=method,
        headers={"X-API-Key": key, "Content-Type": "application/ld+json",
                 "X-Actor": actor})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def put(base, key, oid, obj, slug=None):
    body = {"@context": "https://sodea.org/context/1", "@id": oid}
    if slug is not False:
        body["slug"] = slug if slug is not None else oid
    body.update(obj)
    status, payload = api(base, key, "PUT", "/objects/" + oid, body)
    if status not in (200, 201):
        raise SystemExit("PUT %s failed: %s %s" % (oid, status, payload))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base", default="http://127.0.0.1:8001")
    p.add_argument("--key", default=os.environ.get("MORPHEUS_KEY", ""))
    p.add_argument("--reset-preferences", action="store_true")
    a = p.parse_args()
    if not a.key:
        sys.exit("--key or MORPHEUS_KEY is required")
    for tid, theme in PALETTES.items():
        put(a.base, a.key, tid, {
            "@type": "ApplicationTheme",
            "schemaVersion": 1,
            "name": theme["name"],
            "description": theme["description"],
            "appearance": theme["appearance"],
            "colors": theme["colors"],
            "status": "active",
        })
    status, _ = api(a.base, a.key, "GET", "/objects/" + PREF_ID)
    if status == 200 and not a.reset_preferences:
        print("Themes provisioned (%d). Preferences already exist at %s; left unchanged." % (len(PALETTES), PREF_ID))
    else:
        put(a.base, a.key, PREF_ID, {
            "@type": PREF_TYPE,
            "globalTheme": None,
            "applications": {},
        }, slug="theme-preferences")
        print("Themes provisioned (%d). Preferences created at %s (globalTheme unset, no overrides)." % (len(PALETTES), PREF_ID))


if __name__ == "__main__":
    main()
