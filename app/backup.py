"""Backup and restore of a Morpheus object space.

A space is more than its data: an object carries its hooks, its schedule, its
subscriptions and its access rules in `_private`, and those are what let a fresh
instance resume work. So the bundle is the *full* view of every object, plus a
manifest that says what execution was configured and what has to be provisioned
outside the bundle (the API key, an identity provider, a storage path).

    python backup.py export  --url http://127.0.0.1:5030 --key K --out space.json
    python backup.py import  --url http://127.0.0.1:5031 --key K --in  space.json
    python backup.py verify  --url http://127.0.0.1:5031 --key K --in  space.json

Everything goes through the HTTP contract, so the same code works against the
file backend, the mongo backend, or a remote host.
"""
import datetime
import hashlib
import json
import urllib.error
import urllib.parse
import urllib.request

FORMAT = "morpheus-backup/1"
VOLATILE = ("version", "lastModified")


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def canonical(obj):
    """A stable string for an object, ignoring what the server assigns on write."""
    body = {k: v for k, v in obj.items() if k not in VOLATILE}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(obj):
    return hashlib.sha256(canonical(obj).encode()).hexdigest()


class Client:
    def __init__(self, base, key, actor=None):
        self.base = base.rstrip("/")
        self.key = key
        self.actor = actor

    def _headers(self, suppress_hooks=False):
        h = {"Content-Type": "application/ld+json", "X-API-Key": self.key}
        if self.actor:
            h["X-Actor"] = self.actor
        if suppress_hooks:
            h["X-Suppress-Hooks"] = "1"
        return h

    def get(self, path):
        req = urllib.request.Request(self.base + path, headers=self._headers())
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read() or b"{}")

    def put(self, oid, obj, suppress_hooks=True):
        body = json.dumps(obj).encode()
        req = urllib.request.Request(
            self.base + "/objects/" + urllib.parse.quote(oid, safe=""),
            data=body, method="PUT", headers=self._headers(suppress_hooks))
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"{}")

    def delete(self, oid):
        req = urllib.request.Request(
            self.base + "/objects/" + urllib.parse.quote(oid, safe=""),
            method="DELETE", headers=self._headers())
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status

    def space(self):
        """Every object, full view."""
        return self.get("/objects?full=1")["@graph"]

    def info(self):
        return self.get("/")


# --------------------------------------------------------------------- export
def build_bundle(client):
    objects = client.space()
    entries = []
    for obj in sorted(objects, key=lambda o: o["@id"]):
        entries.append({
            "@id": obj["@id"],
            "@type": obj.get("@type"),
            "version": obj.get("version"),
            "lastModified": obj.get("lastModified"),
            "sha256": digest(obj),
            "object": obj,
        })

    schedules, hooks, subscriptions = [], [], []
    for obj in objects:
        private = obj.get("_private") or {}
        if private.get("schedule"):
            schedules.append({"@id": obj["@id"], "schedule": private["schedule"],
                              "hook": "onTick" if "onTick" in (private.get("hooks") or {}) else None})
        for name, hook in (private.get("hooks") or {}).items():
            hooks.append({"@id": obj["@id"], "name": name,
                          "language": hook.get("language"),
                          "code_sha256": hashlib.sha256(hook.get("code", "").encode()).hexdigest()})
        for sub in private.get("subscriptions") or []:
            subscriptions.append({"@id": obj["@id"], "eventType": sub.get("eventType"),
                                  "filter": sub.get("filter")})

    info = client.info()
    return {
        "format": FORMAT,
        "exportedAt": _now(),
        "server": {"name": info.get("name"), "version": info.get("version"),
                   "storage": info.get("storage"), "url": client.base},
        "count": len(entries),
        "objects": entries,
        "execution": {"schedules": schedules, "hooks": hooks, "subscriptions": subscriptions},
        "dependencies": {
            "must_be_provisioned_separately": [
                "the API key named in the target instance's config (dev_api_key / MORPHEUS_DEV_KEY)",
                "an Auth0 tenant and audience, if the target runs auth_mode=auth0",
                "the storage path or mongo database of the target instance, empty for a clean restore",
                "X-Actor identities used by access rules — asserted in dev mode, taken from the JWT subject under Auth0",
            ],
            "notes": "Hooks, schedules, subscriptions and access rules travel inside the objects; "
                     "no other server configuration is required to resume scheduled work.",
            "auth_mode": info.get("auth"),
        },
    }


def export_space(url, key, out_path):
    client = Client(url, key)
    bundle = build_bundle(client)
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(bundle, fh, indent=2, ensure_ascii=False)
    return bundle


# --------------------------------------------------------------------- import
def import_bundle(bundle, client, clean=False):
    """Write every object in the bundle into a space. Hooks are suppressed: a
    restore is a replay of state, not a sequence of edits."""
    if bundle.get("format") != FORMAT:
        raise ValueError("not a %s bundle" % FORMAT)

    deleted = []
    if clean:
        wanted = {e["@id"] for e in bundle["objects"]}
        for obj in client.space():
            if obj["@id"] not in wanted:
                client.delete(obj["@id"])
                deleted.append(obj["@id"])

    results = []
    for entry in bundle["objects"]:
        status, body = client.put(entry["@id"], entry["object"], suppress_hooks=True)
        if status in (200, 201):
            results.append({"@id": entry["@id"], "status": "written", "http": status,
                            "version": body.get("version")})
        else:
            results.append({"@id": entry["@id"], "status": "failed", "http": status,
                            "reason": body.get("msg")})
    return {"deleted": deleted, "results": results}


def _prefix_ok(backup_val, live_val):
    """True when `live_val` still contains everything the backup held.

    A restored object with a schedule starts working immediately, so its arrays
    may have grown since the backup. That is not a failed restore: the question
    is whether the restored content *starts with* the content that was backed up.
    """
    if backup_val == live_val:
        return True
    if isinstance(backup_val, list) and isinstance(live_val, list):
        return live_val[:len(backup_val)] == backup_val
    if isinstance(backup_val, dict) and isinstance(live_val, dict):
        return all(k in live_val and _prefix_ok(v, live_val[k]) for k, v in backup_val.items())
    return False


def _content_report(entry_obj, live_obj):
    """(result, detail) for the content check, allowing post-restore growth."""
    if digest(entry_obj) == digest(live_obj):
        return ("pass", "identical to the backup")
    grown = []
    for key, val in entry_obj.items():
        if key in VOLATILE:
            continue
        live_val = live_obj.get(key)
        if not _prefix_ok(val, live_val):
            return ("FAIL", "field %s differs" % key)
        if isinstance(val, list) and isinstance(live_val, list) and len(live_val) > len(val):
            grown.append("%s +%d" % (key, len(live_val) - len(val)))
    return ("pass", "advanced since restore: %s" % ", ".join(grown) if grown else "advanced since restore")


def verify_bundle(bundle, client):
    """Compare the live space with the bundle: content, links, rules, execution."""
    live = {o["@id"]: o for o in client.space()}
    checks = []
    for entry in bundle["objects"]:
        oid = entry["@id"]
        obj = live.get(oid)
        if obj is None:
            checks.append({"@id": oid, "check": "present", "result": "FAIL", "detail": "missing"})
            continue
        result, detail = _content_report(entry["object"], obj)
        checks.append({"@id": oid, "check": "content", "result": result, "detail": detail})
        checks.append({"@id": oid, "check": "id/url",
                       "result": "pass" if obj["@id"] == oid else "FAIL",
                       "detail": obj["@id"]})
        private = obj.get("_private") or {}
        for hook in (entry["object"].get("_private") or {}).get("hooks", {}) or {}:
            have = (private.get("hooks") or {}).get(hook)
            checks.append({"@id": oid, "check": "hook:%s" % hook,
                           "result": "pass" if have else "FAIL",
                           "detail": (have or {}).get("language")})
        if ((entry["object"].get("_private") or {}).get("schedule")):
            checks.append({"@id": oid, "check": "schedule",
                           "result": "pass" if private.get("schedule") else "FAIL",
                           "detail": json.dumps(private.get("schedule"))})
        if ((entry["object"].get("_private") or {}).get("acl")):
            checks.append({"@id": oid, "check": "acl",
                           "result": "pass" if private.get("acl") else "FAIL",
                           "detail": json.dumps(private.get("acl"))})

    extra = sorted(set(live) - {e["@id"] for e in bundle["objects"]})
    return {"checks": checks,
            "passed": len([c for c in checks if c["result"] == "pass"]),
            "failed": len([c for c in checks if c["result"] != "pass"]),
            "unexpected": extra}
