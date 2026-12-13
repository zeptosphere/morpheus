"""Bulk maintenance done in the server, so every client gets the same rules.

Two calls and one stored record:

    POST /migrations/preview   selection + changes -> exact objects, changes, errors, no writes
    POST /migrations/apply     {"migration": "<id>"} -> per-object results
    GET  /migrations/<id>      the stored plan and its results

The preview is stored as an object (`urn:dev:sodea:migration:<id>`), because the
plan has to outlive the request that produced it: apply is bound to the object
IDs *and their revisions* in that plan, and an object that has moved on since
the preview is reported as a conflict rather than silently overwritten.
"""
import datetime
import hashlib
import json
import logging
import uuid

from flask import Blueprint, jsonify, request

from .. import access

logger = logging.getLogger(__name__)

OPS = ("set", "add", "remove")
MIGRATION_PREFIX = "urn:dev:sodea:migration:"


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


# --------------------------------------------------------------------- paths
def _split(path):
    return [p for p in str(path).split(".") if p]


def _read_path(obj, parts):
    cur = obj
    for p in parts:
        if not isinstance(cur, dict) or p not in cur:
            return (False, None)
        cur = cur[p]
    return (True, cur)


def _write_path(obj, parts, value):
    cur = obj
    for p in parts[:-1]:
        if not isinstance(cur.get(p), dict):
            cur[p] = {}
        cur = cur[p]
    cur[parts[-1]] = value


def _delete_path(obj, parts):
    cur = obj
    for p in parts[:-1]:
        if not isinstance(cur.get(p), dict):
            return False
        cur = cur[p]
    return cur.pop(parts[-1], None) is not None


# --------------------------------------------------------------------- plan
def _validate_change(change):
    if not isinstance(change, dict):
        return "each change must be an object with op and path"
    if change.get("op") not in OPS:
        return "op must be one of %s" % ", ".join(OPS)
    parts = _split(change.get("path", ""))
    if not parts:
        return "path is required"
    if parts[0] in ("@id", "@context", "@type", "version", "lastModified", "_private"):
        return "path %s is not editable by a migration" % change["path"]
    if change["op"] != "remove" and "value" not in change:
        return "op %s needs a value" % change["op"]
    try:
        json.dumps(change.get("value"))
    except (TypeError, ValueError):
        return "value for %s is not JSON" % change["path"]
    return None


def _propose(obj, changes):
    """Return (new_object, applied_changes, skipped_changes, errors)."""
    new = json.loads(json.dumps(obj))
    applied, skipped, errors = [], [], []
    for change in changes:
        parts = _split(change["path"])
        op = change["op"]
        if op == "set":
            had, old = _read_path(new, parts)
            if had and old == change["value"]:
                skipped.append({"op": op, "path": change["path"], "reason": "already set"})
                continue
            _write_path(new, parts, change["value"])
            applied.append({"op": op, "path": change["path"],
                            "from": old if had else None, "to": change["value"]})
        elif op == "add":
            had, old = _read_path(new, parts)
            if had and isinstance(old, list):
                if change["value"] in old:
                    skipped.append({"op": op, "path": change["path"], "reason": "already present"})
                    continue
                old.append(change["value"])
                applied.append({"op": op, "path": change["path"], "from": "list", "to": "+1"})
            elif had:
                errors.append("%s already holds a non-list value" % change["path"])
            else:
                _write_path(new, parts, [change["value"]])
                applied.append({"op": op, "path": change["path"], "from": None, "to": change["value"]})
        elif op == "remove":
            had, old = _read_path(new, parts)
            if not had:
                skipped.append({"op": op, "path": change["path"], "reason": "absent"})
                continue
            _delete_path(new, parts)
            applied.append({"op": op, "path": change["path"], "from": old, "to": None})
    return new, applied, skipped, errors


def _select(storage, selector):
    """Either an explicit list of ids, or a filter. Returns (objects, missing ids)."""
    missing = []
    if not isinstance(selector, dict):
        return [], missing
    ids = selector.get("ids")
    if ids:
        objects = []
        for oid in ids:
            obj = storage.load(oid)
            if obj is None:
                missing.append(oid)
            else:
                objects.append(obj)
        return objects, missing

    filt = selector.get("filter") or {}
    if not filt:
        return [], missing
    candidates = storage.list({"@type": filt["@type"]} if filt.get("@type") else {})
    prefix = filt.get("prefix")
    if prefix:
        candidates = [o for o in candidates if str(o.get("@id", "")).startswith(prefix)]
    if filt.get("ids_include"):
        wanted = set(filt["ids_include"])
        candidates = [o for o in candidates if o.get("@id") in wanted]
    return candidates, missing


def _plan_hash(items):
    canonical = json.dumps(
        [{"@id": i["@id"], "version": i["version"], "changes": i["applied"]} for i in items],
        sort_keys=True, separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode()).hexdigest()


def create_migrations_api(storage, auth, hook_engine=None, validator=None):
    bp = Blueprint("migrations", __name__)

    def _authorised():
        @auth
        def _ok():
            return None
        return _ok() is None

    @bp.route("/migrations/preview", methods=["POST"])
    @auth
    def preview():
        body = request.get_json(force=True, silent=True) or {}
        name = body.get("name") or "migration"
        changes = body.get("changes") or []
        if not isinstance(changes, list) or not changes:
            return jsonify({"msg": "changes must be a non-empty list"}), 400

        problems = [p for p in (_validate_change(c) for c in changes) if p]
        if problems:
            return jsonify({"msg": "invalid change", "errors": problems}), 400

        objects, missing = _select(storage, body.get("select") or {})
        if not objects and not missing:
            return jsonify({"msg": "selection matched no objects"}), 400

        actor = access.actor_of(request)
        items = []
        for obj in objects:
            refusal = access.check_write(obj, actor) if actor else None
            new, applied, skipped, errors = _propose(obj, changes)
            if refusal:
                errors.append(refusal[1])
            before = {}
            for change in changes:
                parts = _split(change["path"])
                had, old = _read_path(obj, parts)
                before[change["path"]] = old if had else None
            items.append({
                "@id": obj["@id"],
                "before": before,
                "@type": obj.get("@type"),
                "version": int(obj.get("version", 0)),
                "applied": applied,
                "skipped": skipped,
                "errors": errors,
                # validity is about the object, not about whether the field happens
                # to be there already: an object that needs no change is not invalid,
                # it is a no-op, and apply says so with "skipped".
                "valid": not errors,
                "changes": bool(applied),
            })

        migration_id = MIGRATION_PREFIX + uuid.uuid4().hex[:12]
        plan = {
            "@id": migration_id,
            "@context": "https://sodea.org/context/dev",
            "@type": "Migration",
            "name": name,
            "createdAt": _now(),
            "status": "preview",
            "selector": body.get("select"),
            "changes": changes,
            "items": items,
            "missing": missing,
            "planHash": _plan_hash(items),
            "planned": len(items),
            "changeable": len([i for i in items if i["valid"] and i["changes"]]),
        }
        storage.save({**plan, "version": 1, "lastModified": _now()})
        return jsonify(plan)

    @bp.route("/migrations/apply", methods=["POST"])
    @auth
    def apply():
        body = request.get_json(force=True, silent=True) or {}
        migration_id = body.get("migration")
        plan = storage.load(migration_id) if migration_id else None
        if plan is None:
            return jsonify({"msg": "unknown migration", "migration": migration_id}), 404
        if plan.get("status") not in ("preview", "partial"):
            return jsonify({"msg": "migration already applied", "status": plan.get("status")}), 409
        if _plan_hash(plan["items"]) != plan.get("planHash"):
            return jsonify({"msg": "stored plan does not match its hash"}), 409

        actor = access.actor_of(request)
        results = []
        for item in plan["items"]:
            oid = item["@id"]
            current = storage.load(oid)
            if current is None:
                results.append({"@id": oid, "status": "missing", "reason": "deleted since preview"})
                continue
            if item.get("errors"):
                results.append({"@id": oid, "status": "failed",
                                "reason": "; ".join(item["errors"])})
                continue
            if not item.get("changes"):
                results.append({"@id": oid, "status": "skipped", "reason": "no effective change"})
                continue

            refusal = access.check_write(current, actor) if actor else None
            if refusal:
                results.append({"@id": oid, "status": "failed", "reason": refusal[1]})
                continue

            version_now = int(current.get("version", 0))
            if version_now != item["version"]:
                results.append({"@id": oid, "status": "conflict",
                                "reason": "changed since preview: version %s → %s"
                                          % (item["version"], version_now),
                                "previewVersion": item["version"], "currentVersion": version_now})
                continue

            new, applied, skipped, errors = _propose(current, plan["changes"])
            if errors or not applied:
                results.append({"@id": oid, "status": "skipped",
                                "reason": "; ".join(errors) if errors else "no effective change"})
                continue

            new["version"] = version_now + 1
            new["lastModified"] = _now()
            if validator is not None:
                try:
                    validator.validate(new)
                except Exception as exc:            # a migration must not write an invalid object
                    results.append({"@id": oid, "status": "failed",
                                    "reason": "invalid object: %s" % exc})
                    continue
            storage.save(new)
            if hook_engine is not None and "onUpdate" in (new.get("_private") or {}).get("hooks", {}):
                try:
                    hook_engine.execute_hook(new, "onUpdate", {}, storage.save, storage.load, storage.delete)
                except Exception as exc:
                    logger.warning("onUpdate hook for %s failed after migration: %s", oid, exc)
            results.append({"@id": oid, "status": "updated", "changes": applied,
                            "from": version_now, "to": version_now + 1})

        counts = {}
        for r in results:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        status = "applied" if not (counts.get("failed") or counts.get("conflict")) else "partial"
        plan.update({"status": status, "appliedAt": _now(), "results": results,
                     "counts": counts, "version": int(plan.get("version", 1)) + 1,
                     "lastModified": _now()})
        storage.save(plan)
        return jsonify({"migration": plan["@id"], "status": status, "counts": counts,
                        "results": results})

    @bp.route("/migrations/undo", methods=["POST"])
    @auth
    def undo():
        """Put back what a plan changed, object by object.

        Only an object that has not moved since the apply is reverted; one that has
        is reported as a conflict, because undoing it would quietly discard whatever
        happened after the migration.
        """
        body = request.get_json(force=True, silent=True) or {}
        migration_id = body.get("migration")
        plan = storage.load(migration_id) if migration_id else None
        if plan is None:
            return jsonify({"msg": "unknown migration", "migration": migration_id}), 404
        if plan.get("status") not in ("applied", "partial"):
            return jsonify({"msg": "nothing to undo", "status": plan.get("status")}), 409

        items = {i["@id"]: i for i in plan.get("items", [])}
        results = []
        for done in plan.get("results", []):
            if done.get("status") != "updated":
                continue
            oid = done["@id"]
            current = storage.load(oid)
            if current is None:
                results.append({"@id": oid, "status": "missing"})
                continue
            if int(current.get("version", 0)) != int(done.get("to", 0)):
                results.append({"@id": oid, "status": "conflict",
                                "reason": "changed since the migration: version %s → %s"
                                          % (done.get("to"), current.get("version"))})
                continue
            before = (items.get(oid) or {}).get("before") or {}
            for change in done.get("changes", []):
                path = change["path"]
                parts = _split(path)
                old = before.get(path)
                if old is None:
                    _delete_path(current, parts)
                else:
                    _write_path(current, parts, old)
            current["version"] = int(current["version"]) + 1
            current["lastModified"] = _now()
            storage.save(current)
            results.append({"@id": oid, "status": "reverted", "version": current["version"]})

        counts = {}
        for r in results:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        plan.update({"status": "reverted" if not counts.get("conflict") else "undo-partial",
                     "undoneAt": _now(), "undoResults": results, "undoCounts": counts,
                     "version": int(plan.get("version", 1)) + 1, "lastModified": _now()})
        storage.save(plan)
        return jsonify({"migration": plan["@id"], "counts": counts, "results": results})

    @bp.route("/migrations/<path:mid>", methods=["GET"])
    def get_migration(mid):
        key = mid if mid.startswith("urn:") else MIGRATION_PREFIX + mid
        plan = storage.load(key)
        if plan is None:
            return jsonify({"msg": "Not Found", "migration": key}), 404
        return plan

    return bp
