#!/usr/bin/env python3
"""Build the disposable test space on the 'original' instance (port 5030)."""
import json
import time
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:5030"
KEY = "dev-key-123"
CTX = "https://sodea.org/context/dev"


def call(method, path, body=None, actor=None, key=KEY):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/ld+json"}
    if key:
        headers["X-API-Key"] = key
    if actor:
        headers["X-Actor"] = actor
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


NOTE = "urn:test:space:note-2026-01-14"
WATCHER = "urn:test:space:price-watcher"
LINK = "urn:test:space:watch-link"
SECRET = "urn:test:space:restricted"

note = {
    "@context": CTX, "@type": "JournalNote", "title": "Storm over the Ardèche",
    "written": "2026-01-14T21:10:00Z",
    "body": "The river came up two metres overnight.",
    "history": [
        {"at": "2026-01-14T21:10:00Z", "text": "first draft"},
        {"at": "2026-01-15T08:02:00Z", "text": "added the river paragraph"},
        {"at": "2026-01-15T19:40:00Z", "text": "corrected the date"},
    ],
}

watcher = {
    "@context": CTX, "@type": "PriceWatcher", "title": "Wholesale price, 6 s",
    "measures": "wholesale-price", "source": "test-feed", "interval": "5s",
    "observations": [
        {"n": 1, "price": 12.77, "at": "2026-12-05T09:00:00Z", "measures": "wholesale-price"},
        {"n": 2, "price": 13.14, "at": "2026-12-05T09:00:05Z", "measures": "wholesale-price"},
    ],
    "_private": {
        "schedule": {"interval": "5s"},
        "hooks": {"onTick": {"language": "python", "code":
            "def run(obj, params, save, load, delete):\n"
            "    obs = obj.setdefault('observations', [])\n"
            "    last = obs[-1]['price'] if obs else 12.40\n"
            "    obs.append({'n': len(obs) + 1, 'price': round(last + 0.37, 2),\n"
            "                'at': datetime_now().isoformat(timespec='seconds'),\n"
            "                'measures': obj.get('measures', 'wholesale-price')})\n"
            "    save(obj)\n"
            "    return {'n': len(obs)}\n"}},
    },
}

link = {
    "@context": CTX, "@type": "WatchLink", "title": "Points at the price watcher",
    "watches": [WATCHER],
}

secret = {
    "@context": CTX, "@type": "BoardNote", "title": "Board figures, 2026 budget",
    "figure": "€ 1.42 M",
    "_private": {"acl": {"read": ["alice"], "write": ["alice"]}},
}

for oid, body in ((NOTE, note), (WATCHER, watcher), (LINK, link), (SECRET, secret)):
    status, out = call("PUT", "/objects/" + oid, body)
    print("PUT %-38s -> %s version=%s" % (oid, status, out.get("version")))

print()
print("canonical ids and URLs")
for oid in (NOTE, WATCHER, LINK, SECRET):
    print("  %-38s %s/objects/%s" % (oid, BASE, oid))

print()
print("access outcomes for %s" % SECRET)
for label, actor in (("anonymous", None), ("bob", "bob"), ("alice", "alice")):
    status, out = call("GET", "/objects/" + SECRET, actor=actor)
    print("  %-10s -> %s %s" % (label, status, (out.get("msg") or out.get("title"))[:60]))

print()
print("waiting 12 s for the restored-style schedule to tick on the original…")
time.sleep(12)
status, w = call("GET", "/objects/" + WATCHER)
print("  observations now: %d (seed was 2)" % len(w.get("observations", [])))
for o in w.get("observations", []):
    print("    n=%s price=%s at=%s" % (o.get("n"), o.get("price"), o.get("at")))
