"""Aggregate read model for the Entity space dashboard.

This module only aggregates what OBSERVATION-01 records and what the object
store contains.  It adds no observations, interprets no significance and never
modifies entity or statistics records.
"""
from __future__ import annotations

import datetime
import json

EVOLUTION_KEYS = (
    "contentChanges", "structureChanges", "propertiesAdded", "propertiesRemoved",
    "propertyTypesChanged", "referencesAdded", "referencesRemoved",
    "hooksAdded", "hooksRemoved", "hooksChanged",
)
OPS = ("read", "update", "query", "invoke", "event", "create", "delete")
SIZE_BUCKETS = (
    ("< 1 KB", 0, 1024),
    ("1–4 KB", 1024, 4096),
    ("4–16 KB", 4096, 16384),
    ("16–64 KB", 16384, 65536),
    ("64–256 KB", 65536, 262144),
    ("256 KB–1 MB", 262144, 1048576),
    ("≥ 1 MB", 1048576, None),
)
MAX_LARGEST = 15
MAX_ACTIVITY_DAYS = 45


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(
        timespec="seconds").replace("+00:00", "Z")


def entity_size(obj):
    """Size of an entity document as compact UTF-8 JSON."""
    try:
        return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    except Exception:
        return 0


def _new_counter():
    return {}


def _add_counter(dest, src):
    if not isinstance(src, dict):
        return
    for op, val in src.items():
        if isinstance(val, dict):
            entry = dest.setdefault(op, {"success": 0, "failed": 0})
            entry["success"] = int(entry.get("success", 0)) + int(val.get("success", 0) or 0)
            entry["failed"] = int(entry.get("failed", 0)) + int(val.get("failed", 0) or 0)
        elif isinstance(val, int) and not isinstance(val, bool):
            entry = dest.setdefault(op, {"success": 0, "failed": 0})
            entry["success"] += val


def _add_flat(dest, src):
    if not isinstance(src, dict):
        return
    for op, val in src.items():
        if isinstance(val, int) and not isinstance(val, bool):
            entry = dest.setdefault(op, {"success": 0, "failed": 0})
            entry["success"] += val


def _normalise_actor_ops(success_map, failed_map):
    out = {}
    for op, val in (success_map or {}).items():
        if isinstance(val, int) and not isinstance(val, bool) and val:
            out.setdefault(op, {"success": 0, "failed": 0})["success"] += val
    for op, val in (failed_map or {}).items():
        if isinstance(val, int) and not isinstance(val, bool) and val:
            out.setdefault(op, {"success": 0, "failed": 0})["failed"] += val
    return out


def _counter_total(counter):
    if not isinstance(counter, dict):
        return 0
    total = 0
    for op, val in counter.items():
        if isinstance(val, dict):
            total += int(val.get("success", 0) or 0) + int(val.get("failed", 0) or 0)
        elif isinstance(val, int) and not isinstance(val, bool):
            total += val
    return total


def _merge_ops(dest, src):
    for op, val in (src or {}).items():
        if not isinstance(val, dict):
            continue
        entry = dest.setdefault(op, {"success": 0, "failed": 0})
        entry["success"] += int(val.get("success", 0) or 0)
        entry["failed"] += int(val.get("failed", 0) or 0)


def _later(a, b):
    if not a:
        return b
    if not b:
        return a
    return a if str(a) >= str(b) else b


def _earlier(a, b):
    if not a:
        return b
    if not b:
        return a
    return a if str(a) <= str(b) else b


def _median(values):
    if not values:
        return 0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return round((ordered[mid - 1] + ordered[mid]) / 2, 1)


def _actor_key(entry, fallback):
    if isinstance(entry, dict) and isinstance(entry.get("identity"), str) and entry["identity"]:
        return entry["identity"]
    return fallback


def build_overview(objects, statistics, observation=None, generated_at=None):
    """Build the aggregate entity-space dashboard read model."""
    objects = [o for o in (objects or []) if isinstance(o, dict)]
    statistics = statistics if isinstance(statistics, dict) else {}
    generated_at = generated_at or _now()
    sizes = {}
    types = {}
    by_id = {}
    for obj in objects:
        oid = obj.get("@id")
        if not isinstance(oid, str) or not oid:
            continue
        size = entity_size(obj)
        typ = obj.get("@type") or "(untyped)"
        sizes[oid] = size
        types[oid] = typ
        by_id[oid] = obj

    observed_ids = [oid for oid in by_id if oid in statistics]
    orphan_ids = [oid for oid in statistics if oid not in by_id]

    # ---------------------------------------------------------------- totals + by type
    total_in, total_out = _new_counter(), _new_counter()
    evolution = {key: 0 for key in EVOLUTION_KEYS}
    for oid, rec in statistics.items():
        if not isinstance(rec, dict):
            continue
        inter = rec.get("interactions") or {}
        _add_counter(total_in, inter.get("incoming"))
        _add_counter(total_out, inter.get("outgoing"))
        ev = rec.get("evolution") or {}
        for key in EVOLUTION_KEYS:
            evolution[key] += int(ev.get(key, 0) or 0)

    type_rows = {}
    for oid, obj in by_id.items():
        typ = types.get(oid) or "(untyped)"
        row = type_rows.setdefault(typ, {
            "type": typ, "count": 0, "bytes": 0, "observed": 0,
            "incoming": {}, "outgoing": {}, "actors": set(), "lastActiveAt": None,
        })
        row["count"] += 1
        row["bytes"] += sizes.get(oid, 0)
        rec = statistics.get(oid)
        if isinstance(rec, dict):
            row["observed"] += 1
            inter = rec.get("interactions") or {}
            _add_counter(row["incoming"], inter.get("incoming"))
            _add_counter(row["outgoing"], inter.get("outgoing"))
            for entry in (rec.get("actors") or {}).values():
                if isinstance(entry, dict):
                    key = _actor_key(entry, "unknown")
                    if _counter_total(_normalise_actor_ops(entry.get("incoming"), entry.get("failedIncoming"))) \
                            or _counter_total(_normalise_actor_ops(entry.get("outgoing"), entry.get("failedOutgoing"))):
                        row["actors"].add(key)
            lc = rec.get("lifecycle") or {}
            row["lastActiveAt"] = _later(row["lastActiveAt"], lc.get("lastActiveAt"))
    by_type = []
    for row in type_rows.values():
        count = row["count"] or 1
        by_type.append({
            "type": row["type"],
            "count": row["count"],
            "bytes": row["bytes"],
            "averageBytes": round(row["bytes"] / count, 1),
            "observed": row["observed"],
            "incoming": row["incoming"],
            "outgoing": row["outgoing"],
            "actorCount": len(row["actors"]),
            "lastActiveAt": row["lastActiveAt"],
        })
    by_type.sort(key=lambda r: (-r["count"], -r["bytes"], r["type"]))

    # ---------------------------------------------------------------- size distribution
    all_sizes = list(sizes.values())
    buckets = []
    for label, low, high in SIZE_BUCKETS:
        members = [s for s in all_sizes if s >= low and (high is None or s < high)]
        buckets.append({
            "label": label, "min": low, "max": high,
            "count": len(members), "bytes": sum(members),
        })
    largest = sorted(
        ({"id": oid, "type": types.get(oid) or "(untyped)", "bytes": sizes.get(oid, 0)}
         for oid in by_id),
        key=lambda r: (-r["bytes"], r["id"]),
    )[:MAX_LARGEST]
    size_summary = {
        "min": min(all_sizes) if all_sizes else 0,
        "median": _median(all_sizes),
        "mean": round(sum(all_sizes) / len(all_sizes), 1) if all_sizes else 0,
        "max": max(all_sizes) if all_sizes else 0,
        "totalBytes": sum(all_sizes),
    }

    # ---------------------------------------------------------------- observations summary
    activity_days = {}
    behaviour_hooks = {}
    behaviour_totals = {"invocations": 0, "successful": 0, "failed": 0, "totalDurationMs": 0}
    federation = {"inbound": {}, "outbound": {}, "lastAt": None}
    for oid, rec in statistics.items():
        if not isinstance(rec, dict):
            continue
        for day, bucket in (rec.get("activity") or {}).items():
            if not isinstance(bucket, dict):
                continue
            target = activity_days.setdefault(day, {"date": day, "incoming": {}, "outgoing": {}})
            inter = bucket.get("interactions") or {}
            _add_counter(target["incoming"], inter.get("incoming"))
            _add_counter(target["outgoing"], inter.get("outgoing"))
        for hook, stats in (rec.get("behaviours") or {}).items():
            if hook == "$usage" or not isinstance(stats, dict):
                continue
            row = behaviour_hooks.setdefault(hook, {
                "hook": hook, "invocations": 0, "successful": 0, "failed": 0,
                "totalDurationMs": 0, "runtime": stats.get("runtime"),
            })
            inv = int(stats.get("invocations", 0) or 0)
            ok = int(stats.get("successful", 0) or 0)
            fail = int(stats.get("failed", 0) or 0)
            dur = int(stats.get("totalDurationMs", 0) or 0)
            row["invocations"] += inv
            row["successful"] += ok
            row["failed"] += fail
            row["totalDurationMs"] += dur
            behaviour_totals["invocations"] += inv
            behaviour_totals["successful"] += ok
            behaviour_totals["failed"] += fail
            behaviour_totals["totalDurationMs"] += dur
        fed = rec.get("federation") or {}
        _add_counter(federation["inbound"], fed.get("inbound"))
        _add_counter(federation["outbound"], fed.get("outbound"))
        federation["lastAt"] = _later(federation["lastAt"], fed.get("lastAt"))
    activity = []
    for day in sorted(activity_days):
        row = activity_days[day]
        activity.append({
            "date": day,
            "incoming": row["incoming"],
            "outgoing": row["outgoing"],
            "total": _counter_total(row["incoming"]) + _counter_total(row["outgoing"]),
        })
    activity = activity[-MAX_ACTIVITY_DAYS:]

    # ---------------------------------------------------------------- actors (X-Actor)
    entry_in, entry_out = {}, {}
    entry_objects_called, entry_objects_calling = {}, {}
    entry_attributions, entry_first, entry_last = {}, {}, {}
    actor_callers, actor_callees = {}, {}
    for oid, rec in statistics.items():
        if not isinstance(rec, dict):
            continue
        for key, entry in (rec.get("actors") or {}).items():
            if not isinstance(entry, dict):
                continue
            key = _actor_key(entry, key or "unknown")
            incoming = _normalise_actor_ops(entry.get("incoming"), entry.get("failedIncoming"))
            outgoing = _normalise_actor_ops(entry.get("outgoing"), entry.get("failedOutgoing"))
            if incoming:
                _merge_ops(entry_in.setdefault(key, {}), incoming)
                entry_objects_called.setdefault(key, set()).add(oid)
                actor_callers.setdefault(oid, {"callers": {}, "callees": {}})
                _merge_ops(actor_callers[oid]["callers"].setdefault(key, {}), incoming)
            if outgoing:
                _merge_ops(entry_out.setdefault(key, {}), outgoing)
                entry_objects_calling.setdefault(key, set()).add(oid)
                actor_callers.setdefault(oid, {"callers": {}, "callees": {}})
                _merge_ops(actor_callers[oid]["callees"].setdefault(key, {}), outgoing)
            attribution = entry.get("attribution")
            if attribution:
                entry_attributions.setdefault(key, set()).add(attribution)
            entry_first[key] = _earlier(entry_first.get(key), entry.get("firstInteractionAt"))
            entry_last[key] = _later(entry_last.get(key), entry.get("lastInteractionAt"))

    actor_keys = set(entry_in) | set(entry_out)
    own_outgoing = {}
    own_incoming = {}
    for oid, rec in statistics.items():
        if not isinstance(rec, dict):
            continue
        inter = rec.get("interactions") or {}
        out, inc = {}, {}
        _add_counter(out, inter.get("outgoing"))
        _add_counter(inc, inter.get("incoming"))
        if _counter_total(out):
            actor_keys.add(oid)
            own_outgoing[oid] = out
        if _counter_total(inc):
            own_incoming[oid] = inc

    actor_rows = []
    for key in actor_keys:
        own_rec = statistics.get(key) if isinstance(statistics.get(key), dict) else None
        if key in own_outgoing:
            calling_ops = own_outgoing[key]
        else:
            calling_ops = entry_in.get(key, {})
        # The entity's own incoming counters include every caller (including unknown).
        if key in own_incoming:
            being_ops = own_incoming[key]
        else:
            being_ops = entry_out.get(key, {})
        attribution = "unknown" if key == "unknown" else (
            "declared" if key.startswith("apps/") or key.startswith("urn:app:") else None)
        attrs = entry_attributions.get(key) or set()
        if attrs:
            attribution = next(iter(attrs)) if len(attrs) == 1 else "mixed"
        if attribution is None:
            attribution = "runtime-established" if own_rec else "unknown"
        callers = []
        callees = []
        for other, ops in sorted((actor_callers.get(key, {}).get("callers") or {}).items()):
            callers.append({"identity": other, "ops": ops})
        for other, ops in sorted((actor_callers.get(key, {}).get("callees") or {}).items()):
            callees.append({"identity": other, "ops": ops})
        # For an entity actor, its own actors map lists callers (incoming) and callees
        # (outgoing) directly; for a non-entity actor only callers exist.
        if own_rec and not callers:
            for other, entry in (own_rec.get("actors") or {}).items():
                if not isinstance(entry, dict):
                    continue
                ops = _normalise_actor_ops(entry.get("incoming"), entry.get("failedIncoming"))
                if ops:
                    callers.append({"identity": _actor_key(entry, other), "ops": ops})
        if own_rec and not callees:
            for other, entry in (own_rec.get("actors") or {}).items():
                if not isinstance(entry, dict):
                    continue
                ops = _normalise_actor_ops(entry.get("outgoing"), entry.get("failedOutgoing"))
                if ops:
                    callees.append({"identity": _actor_key(entry, other), "ops": ops})
        lc = (own_rec or {}).get("lifecycle") or {}
        first_at = entry_first.get(key) or lc.get("firstAccessedAt") or lc.get("observationStartedAt")
        last_at = entry_last.get(key) or lc.get("lastActiveAt")
        actor_rows.append({
            "key": key,
            "identity": None if key == "unknown" else key,
            "attribution": attribution,
            "calling": {
                "total": _counter_total(calling_ops),
                "ops": calling_ops,
                "objects": len(entry_objects_called.get(key, set())),
            },
            "beingCalled": {
                "total": _counter_total(being_ops),
                "ops": being_ops,
                "objects": len(entry_objects_calling.get(key, set())),
            },
            "callers": callers,
            "callees": callees,
            "firstInteractionAt": first_at,
            "lastInteractionAt": last_at,
        })
    actor_rows.sort(key=lambda r: (-(r["calling"]["total"] + r["beingCalled"]["total"]), r["key"]))

    # ---------------------------------------------------------------- observed objects
    observed_objects = []
    for oid in sorted(by_id):
        rec = statistics.get(oid)
        if not isinstance(rec, dict):
            continue
        inter = rec.get("interactions") or {}
        incoming, outgoing = {}, {}
        _add_counter(incoming, inter.get("incoming"))
        _add_counter(outgoing, inter.get("outgoing"))
        callers, callees = [], []
        for key, entry in (rec.get("actors") or {}).items():
            if not isinstance(entry, dict):
                continue
            inc_ops = _normalise_actor_ops(entry.get("incoming"), entry.get("failedIncoming"))
            out_ops = _normalise_actor_ops(entry.get("outgoing"), entry.get("failedOutgoing"))
            ident = _actor_key(entry, key or "unknown")
            if inc_ops:
                callers.append({"identity": ident, "attribution": entry.get("attribution"), "ops": inc_ops})
            if out_ops:
                callees.append({"identity": ident, "attribution": entry.get("attribution"), "ops": out_ops})
        lc = rec.get("lifecycle") or {}
        observed_objects.append({
            "id": oid,
            "type": types.get(oid) or "(untyped)",
            "bytes": sizes.get(oid, 0),
            "incoming": incoming,
            "outgoing": outgoing,
            "callers": callers,
            "callees": callees,
            "firstAt": lc.get("observationStartedAt"),
            "lastActiveAt": lc.get("lastActiveAt"),
            "lastChangedAt": lc.get("lastChangedAt"),
        })

    # ---------------------------------------------------------------- final payload
    all_sizes_count = len(all_sizes)
    obs = observation or {}
    return {
        "generatedAt": generated_at,
        "observation": {
            "enabled": bool(obs.get("enabled")),
            "diagnostics": obs.get("diagnostics") or {},
        },
        "totals": {
            "objects": len(by_id),
            "bytes": size_summary["totalBytes"],
            "meanBytes": size_summary["mean"],
            "medianBytes": size_summary["median"],
            "observedObjects": len(observed_ids),
            "unobservedObjects": max(0, all_sizes_count - len(observed_ids)),
            "statisticsRecords": len(statistics),
            "orphanStatistics": len(orphan_ids),
            "interactions": {"incoming": total_in, "outgoing": total_out},
            "actorCount": len(actor_rows),
            "actorCallsMade": sum(r["calling"]["total"] for r in actor_rows),
            "actorCallsReceived": sum(r["beingCalled"]["total"] for r in actor_rows),
        },
        "byType": by_type,
        "size": {
            "summary": size_summary,
            "buckets": buckets,
            "largest": largest,
        },
        "stats": {
            "interactions": {"incoming": total_in, "outgoing": total_out},
            "evolution": evolution,
            "activity": activity,
            "behaviours": {"totals": behaviour_totals,
                           "hooks": sorted(behaviour_hooks.values(),
                                           key=lambda r: (-r["invocations"], r["hook"]))[:20]},
            "federation": federation,
        },
        "actors": actor_rows,
        "observedObjects": observed_objects,
    }
