#!/usr/bin/env python3
"""Bulk maintenance driven from Hermes: selection, preview, conflict, apply."""
import json
import urllib.error
import urllib.request

BASE = "http://127.0.0.1:5030"
KEY = "dev-key-123"
CTX = "https://sodea.org/context/dev"


def call(method, path, body=None, actor=None):
    headers = {"Content-Type": "application/ld+json", "X-API-Key": KEY}
    if actor:
        headers["X-Actor"] = actor
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


N = ["urn:test:mig:note-%d" % i for i in (1, 2, 3)]
OUTSIDE = "urn:test:mig:outside"
LINK = "urn:test:mig:link"

print("— setting up the migration test set")
for i, oid in enumerate(N, 1):
    body = {"@context": CTX, "@type": "Note", "title": "Note %d" % i, "tags": ["keep"]}
    if i == 1:
        body["history"] = [{"at": "2026-01-02", "text": "created"}, {"at": "2026-02-03", "text": "revised"}]
    print("  PUT %-24s -> %s" % (oid, call("PUT", "/objects/" + oid, body)[0]))
print("  PUT %-24s -> %s" % (OUTSIDE, call("PUT", "/objects/" + OUTSIDE,
      {"@context": CTX, "@type": "Note", "title": "Outside the selection"})[0]))
print("  PUT %-24s -> %s" % (LINK, call("PUT", "/objects/" + LINK,
      {"@context": CTX, "@type": "Reference", "title": "points at note 1", "refersTo": [N[0]]})[0]))

print()
print("— preview")
body = {"name": "own-notes", "select": {"ids": N},
        "changes": [{"op": "set", "path": "owner", "value": "skystrategy"},
                    {"op": "add", "path": "tags", "value": "migrated-2026-12"}]}
status, plan = call("POST", "/migrations/preview", body)
print("  HTTP", status, "| migration", plan["@id"], "| planned", plan["planned"], "| changeable", plan["changeable"])
for item in plan["items"]:
    print("   %-22s v%s  %s" % (item["@id"], item["version"],
          "; ".join("%s %s → %s" % (c["op"], c["path"], c["to"]) for c in item["applied"])))
untouched = all("owner" not in call("GET", "/objects/" + o)[1] for o in N)
print("  nothing written by the preview:", untouched)

print()
print("— one object edited after the preview")
print("  PUT %-24s -> %s (version %s)" % (N[2], *call("PUT", "/objects/" + N[2],
      {"@context": CTX, "@type": "Note", "title": "Note 3, edited by hand", "tags": ["keep"]})[0:1],
      call("GET", "/objects/" + N[2])[1]["version"]))

print()
print("— apply")
status, result = call("POST", "/migrations/apply", {"migration": plan["@id"]})
print("  HTTP", status, "|", result["status"], result["counts"])
for r in result["results"]:
    print("   %-22s %-9s %s" % (r["@id"], r["status"], r.get("reason", "")))

print()
print("— what the space says afterwards")
for oid in N + [OUTSIDE]:
    _, o = call("GET", "/objects/" + oid)
    print("  %-22s v%s owner=%-12s tags=%s" % (oid, o["version"], o.get("owner"), o.get("tags")))
_, link = call("GET", "/objects/" + LINK)
_, note1 = call("GET", "/objects/" + N[0])
print("  link still resolves:", link["refersTo"], "->", call("GET", "/objects/" + link["refersTo"][0])[0])
print("  history preserved  :", [h["text"] for h in note1.get("history", [])])
print("  outside untouched  :", "owner" not in call("GET", "/objects/" + OUTSIDE)[1]
      and call("GET", "/objects/" + OUTSIDE)[1]["version"] == 1)
