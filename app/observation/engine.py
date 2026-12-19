"""OBSERVATION-01 — configurable observation and statistics layer.

Morpheus records what happened to persistent entities without interpreting it.
Statistics live in an independent store keyed by canonical entity identity and
never modify entity documents, versions, timestamps or hooks.

This module is deliberately defensive: observation failures are logged and
counted in diagnostics, never allowed to invalidate an entity operation.
"""
from __future__ import annotations

import datetime
import json
import logging
import threading
import time
from typing import Optional

from ..graphe.grammar import is_entity_reference
from .config import COLLECT_KEYS, ObservationConfigError, parse_config
from .store import ObservationStoreError, build_statistics_store

logger = logging.getLogger("morpheus.observation")

EVOLUTION_KEYS = (
    "contentChanges", "structureChanges", "propertiesAdded", "propertiesRemoved",
    "propertyTypesChanged", "referencesAdded", "referencesRemoved",
    "hooksAdded", "hooksRemoved", "hooksChanged",
)
SYSTEM_KEYS = {"@id", "@context", "version", "lastModified", "_stats", "_private"}
INTERACTION_OPS = ("read", "update", "query", "invoke", "event", "create", "delete")
ACTOR_OVERFLOW_LIMIT = 10
MAX_ACTOR_LENGTH = 256


def normalise_actor(value):
    """Bound and validate an externally declared actor value.

    Accepts ordinary identifiers and canonical URNs (the documented form is
    urn:uuid:...). Returns None for missing, oversized or control-character values.
    The caller must not turn this into an authority decision.
    """
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > MAX_ACTOR_LENGTH:
        return None
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        return None
    return value


def _sha_payload(value):
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        return repr(value)


def _pointer_escape(token):
    return str(token).replace("~", "~0").replace("/", "~1")


def _shape(value, prefix="", out=None):
    """Object property paths and JSON-type names; arrays are values, not properties."""
    if out is None:
        out = {}
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).startswith("@"):
                continue
            path = prefix + "/" + _pointer_escape(key)
            out[path] = _json_type(item)
            if isinstance(item, dict):
                _shape(item, path, out)
    return out


def _json_type(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return "integer" if isinstance(value, int) else "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "unknown"


def _references(value, out=None):
    if out is None:
        out = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key) == "@id":
                continue
            _references(item, out)
    elif isinstance(value, list):
        for item in value:
            _references(item, out)
    elif isinstance(value, str) and is_entity_reference(value):
        out.add(value)
    return out


def _semantic(obj):
    """Semantic public content: system-managed fields, private state and stats excluded."""
    if not isinstance(obj, dict):
        return {}
    return {k: v for k, v in obj.items() if k not in SYSTEM_KEYS}


def diff_entities(old, new):
    """Deterministic structural/content comparison of two committed public states."""
    old_sem = _semantic(old)
    new_sem = _semantic(new)
    result = {key: 0 for key in EVOLUTION_KEYS}
    result["contentChanges"] = 0 if _sha_payload(old_sem) == _sha_payload(new_sem) else 1

    old_shape, new_shape = _shape(old_sem), _shape(new_sem)
    added = [p for p in new_shape if p not in old_shape]
    removed = [p for p in old_shape if p not in new_shape]
    type_changed = [p for p in new_shape if p in old_shape and new_shape[p] != old_shape[p]]
    result["propertiesAdded"] = len(added)
    result["propertiesRemoved"] = len(removed)
    result["propertyTypesChanged"] = len(type_changed)
    result["structureChanges"] = 1 if (added or removed or type_changed) else 0

    old_refs, new_refs = _references(old_sem), _references(new_sem)
    result["referencesAdded"] = len(new_refs - old_refs)
    result["referencesRemoved"] = len(old_refs - new_refs)

    old_hooks = ((old.get("_private") or {}).get("hooks") or {}) if isinstance(old, dict) else {}
    new_hooks = ((new.get("_private") or {}).get("hooks") or {}) if isinstance(new, dict) else {}
    if not isinstance(old_hooks, dict):
        old_hooks = {}
    if not isinstance(new_hooks, dict):
        new_hooks = {}
    old_names, new_names = set(old_hooks), set(new_hooks)
    result["hooksAdded"] = len(new_names - old_names)
    result["hooksRemoved"] = len(old_names - new_names)
    result["hooksChanged"] = sum(
        1 for name in old_names & new_names
        if _sha_payload(old_hooks[name]) != _sha_payload(new_hooks[name]))
    return result


def _empty_interactions():
    return {"incoming": {}, "outgoing": {}}


def _empty_activity_bucket():
    return {
        "interactions": _empty_interactions(),
        "behaviours": {},
        "evolution": {key: 0 for key in EVOLUTION_KEYS},
    }


def _new_record(entity_id, ts, entity=None):
    created = None
    if isinstance(entity, dict) and entity.get("version") == 1:
        lm = entity.get("lastModified")
        if isinstance(lm, str) and lm:
            created = lm
    return {
        "@id": entity_id,
        "_meta": {"schema": 1, "startedAt": ts, "lastObservedAt": ts},
        "lifecycle": {
            "createdAt": created,
            "observationStartedAt": ts,
            "firstAccessedAt": None,
            "lastAccessedAt": None,
            "lastChangedAt": None,
            "lastActiveAt": None,
        },
        "interactions": _empty_interactions(),
        "actors": {},
        "actorsOverflow": {"incoming": {}, "outgoing": {}},
        "evolution": {key: 0 for key in EVOLUTION_KEYS},
        "behaviours": {},
        "activity": {},
        "federation": {
            "inbound": {}, "outbound": {}, "recentTraces": [],
            "lastTraceId": None, "lastDirection": None, "lastAt": None,
        },
    }


def _counter_inc(container, op, success):
    entry = container.setdefault(op, {"success": 0, "failed": 0})
    entry["success" if success else "failed"] += 1


def _plain_inc(container, key):
    container[key] = int(container.get(key, 0)) + 1


class ObservationEngine:
    def __init__(self, raw_config=None, storage=None, start_background=False, clock=None, store=None):
        self.config = parse_config(raw_config)
        self.enabled = bool(self.config["enabled"])
        self.storage = storage
        self.clock = clock or (lambda: datetime.datetime.now(datetime.timezone.utc))
        if store is None:
            store = build_statistics_store(self.config, storage)
        self.store = store
        self._lock = threading.RLock()
        self._buffer = {}
        self._pending = set()
        self._stop = threading.Event()
        self._thread = None
        self.errors = 0
        self.last_error = None
        self.dropped_writes = 0
        if start_background and self.config["storage"]["flushIntervalSeconds"] > 0:
            self._thread = threading.Thread(target=self._flush_loop, name="observation-flush", daemon=True)
            self._thread.start()

    # ------------------------------------------------------------------ time / buffering
    def _now(self):
        return self.clock().astimezone(datetime.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

    def _flush_interval(self):
        return float(self.config["storage"]["flushIntervalSeconds"])

    def _flush_loop(self):
        interval = max(0.1, self._flush_interval())
        while not self._stop.wait(interval):
            self.flush()

    def flush(self):
        with self._lock:
            if not self._buffer:
                return
            pending = list(self._buffer.items())
            self._buffer.clear()
            self._pending.clear()
        for entity_id, record in pending:
            try:
                self.store.save(entity_id, record)
            except Exception as exc:
                self.errors += 1
                self.last_error = "%s: %s" % (type(exc).__name__, exc)
                self.dropped_writes += 1
                logger.warning("observation: could not persist statistics for %s: %s", entity_id, exc)

    def close(self):
        self._stop.set()
        self.flush()

    def has_stats(self, entity_id):
        return self._load_raw(entity_id) is not None

    def all_records(self):
        """All statistics records, including buffered updates, keyed by entity id."""
        try:
            records = self.store.records()
        except NotImplementedError:
            records = {}
        except Exception as exc:
            self.errors += 1
            self.last_error = "%s: %s" % (type(exc).__name__, exc)
            logger.warning("observation: could not list statistics: %s", exc)
            records = {}
        with self._lock:
            for entity_id, rec in self._buffer.items():
                records[entity_id] = rec
        return records

    def diagnostics(self):
        return {"errors": self.errors, "lastError": self.last_error,
                "droppedWrites": self.dropped_writes,
                "bufferedEntities": len(self._pending),
                "flushIntervalSeconds": self._flush_interval()}

    def _load_raw(self, entity_id):
        if entity_id in self._buffer:
            return self._buffer[entity_id]
        try:
            return self.store.load(entity_id)
        except Exception as exc:
            self.errors += 1
            self.last_error = "%s: %s" % (type(exc).__name__, exc)
            logger.warning("observation: could not read statistics for %s: %s", entity_id, exc)
            return None

    def _persist(self, records):
        for entity_id, record in records.items():
            if self._flush_interval() <= 0:
                try:
                    self.store.save(entity_id, record)
                except Exception as exc:
                    self.errors += 1
                    self.last_error = "%s: %s" % (type(exc).__name__, exc)
                    self.dropped_writes += 1
                    logger.warning("observation: could not persist statistics for %s: %s", entity_id, exc)
            else:
                self._buffer[entity_id] = record
                self._pending.add(entity_id)

    # ------------------------------------------------------------------ eligibility
    def source_allowed(self, source):
        if not self.enabled:
            return False
        return bool(self.config["sources"].get(source, False))

    def _scope_ok(self, entity_id, entity=None):
        scope = self.config["scope"]
        if entity_id in scope["excludeEntities"]:
            return False
        if entity is None:
            try:
                entity = self.storage.load(entity_id) if self.storage is not None else None
            except Exception:
                entity = None
        typ = entity.get("@type") if isinstance(entity, dict) else None
        if typ is not None:
            if typ in scope["excludeTypes"]:
                return False
            if scope["includeTypes"] and typ not in scope["includeTypes"]:
                return False
        elif scope["includeTypes"]:
            return False
        return True

    def _entity_known(self, entity_id):
        if not isinstance(entity_id, str) or not entity_id:
            return False
        try:
            if self.storage is not None:
                if hasattr(self.storage, "exists"):
                    if self.storage.exists(entity_id):
                        return True
                elif self.storage.load(entity_id) is not None:
                    return True
        except Exception:
            pass
        return self._entity_record_exists(entity_id)

    def _entity_record_exists(self, entity_id):
        if entity_id in self._buffer:
            return True
        try:
            return self.store.exists(entity_id)
        except Exception:
            return False

    def _get_record(self, recs, entity_id, ts, entity=None):
        rec = recs.get(entity_id)
        if rec is None:
            rec = self._load_raw(entity_id)
            if rec is None:
                rec = _new_record(entity_id, ts, entity)
            recs[entity_id] = rec
        meta = rec.setdefault("_meta", {"schema": 1, "startedAt": ts,
                                        "lastObservedAt": ts})
        meta["lastObservedAt"] = ts
        if "startedAt" not in meta:
            meta["startedAt"] = ts
        return rec

    # ------------------------------------------------------------------ activity
    def _prune_activity(self, rec, today_key):
        days = self.config["retention"]["dailyAggregatesDays"]
        try:
            today = datetime.date.fromisoformat(today_key)
        except Exception:
            return
        cutoff = today - datetime.timedelta(days=days - 1)
        activity = rec.get("activity") or {}
        for key in list(activity):
            try:
                if datetime.date.fromisoformat(key) < cutoff:
                    del activity[key]
            except Exception:
                continue

    def _activity_bucket(self, rec, ts):
        day = ts[:10]
        activity = rec.setdefault("activity", {})
        if day not in activity:
            activity[day] = _empty_activity_bucket()
            self._prune_activity(rec, day)
        return activity[day]

    # ------------------------------------------------------------------ actors
    def _actor_counterpart(self, rec, actor_id, attribution, ts):
        key = actor_id or "unknown"
        actors = rec.setdefault("actors", {})
        entry = actors.get(key)
        if entry is None:
            limit = self.config["retention"]["maxActorsPerEntity"]
            if len(actors) >= limit:
                return None
            entry = {
                "identity": actor_id,
                "attribution": attribution,
                "firstInteractionAt": ts,
                "lastInteractionAt": ts,
                "incoming": {},
                "outgoing": {},
            }
            actors[key] = entry
        entry["lastInteractionAt"] = ts
        return entry

    def _overflow_inc(self, rec, direction, op):
        overflow = rec.setdefault("actorsOverflow", {"incoming": {}, "outgoing": {}})
        _plain_inc(overflow.setdefault(direction, {}), op)

    def _actor_record_event(self, entry, op, success, direction):
        if entry is None:
            return
        if success:
            _plain_inc(entry.setdefault(direction, {}), op)
        else:
            key = "failedIncoming" if direction == "incoming" else "failedOutgoing"
            _plain_inc(entry.setdefault(key, {}), op)

    # ------------------------------------------------------------------ core interaction
    def _apply_event(self, recs, target_id, op, actor_id, attribution, source, success, ts,
                     entity=None, old=None, new=None):
        """Apply one observed operation to target and, when known, actor entity."""
        collect = self.config["collect"]
        rec = self._get_record(recs, target_id, ts, new or old or entity)
        evolution_delta = None

        if collect["lifecycle"]:
            lc = rec.setdefault("lifecycle", {})
            for key, default in (("createdAt", None), ("observationStartedAt", ts),
                                 ("firstAccessedAt", None), ("lastAccessedAt", None),
                                 ("lastChangedAt", None), ("lastActiveAt", None)):
                lc.setdefault(key, default)
            lc["lastActiveAt"] = ts
            if op == "read" and success:
                if not lc.get("firstAccessedAt"):
                    lc["firstAccessedAt"] = ts
                lc["lastAccessedAt"] = ts
            elif op == "create" and success:
                lc["createdAt"] = ts
                lc["lastChangedAt"] = ts
                rec.pop("deletedAt", None)
            elif op == "delete" and success:
                rec["deletedAt"] = ts

        if op == "update" and success and old is not None and new is not None \
                and (collect["evolution"] or collect["lifecycle"]):
            content_changed = (_sha_payload(_semantic(old)) != _sha_payload(_semantic(new)))
            if collect["evolution"]:
                evolution_delta = diff_entities(old, new)
                ev = rec.setdefault("evolution", {key: 0 for key in EVOLUTION_KEYS})
                for key in EVOLUTION_KEYS:
                    ev[key] = int(ev.get(key, 0)) + int(evolution_delta.get(key, 0))
            if content_changed and collect["lifecycle"]:
                rec["lifecycle"]["lastChangedAt"] = ts

        incoming_or_outgoing = "outgoing" if op == "query" else "incoming"
        if collect["interactions"] and op in INTERACTION_OPS:
            _counter_inc(rec.setdefault("interactions", _empty_interactions())
                         .setdefault(incoming_or_outgoing, {}), op, success)
            if collect["activity"]:
                bucket = self._activity_bucket(rec, ts)
                _counter_inc(bucket["interactions"][incoming_or_outgoing], op, success)
        if op == "update" and evolution_delta and collect["activity"] and collect["evolution"]:
            bucket = self._activity_bucket(rec, ts)
            for key in EVOLUTION_KEYS:
                bucket["evolution"][key] = int(bucket["evolution"].get(key, 0)) + int(evolution_delta[key])

        if collect["actors"] and op in INTERACTION_OPS:
            target_actor = self._actor_counterpart(rec, actor_id, attribution, ts)
            if target_actor is None:
                self._overflow_inc(rec, incoming_or_outgoing, op)
            else:
                self._actor_record_event(target_actor, op, success, incoming_or_outgoing)

        # Actor attribution: outgoing interaction recorded on the actor entity when it is a known entity.
        if (actor_id and op in INTERACTION_OPS and op != "query"
                and self._entity_known(actor_id) and self._scope_ok(actor_id)):
            actor_entity = None
            try:
                actor_entity = self.storage.load(actor_id) if self.storage is not None else None
            except Exception:
                actor_entity = None
            if actor_entity is not None or actor_id == target_id:
                actor_rec = self._get_record(recs, actor_id, ts, actor_entity)
                if collect["lifecycle"]:
                    lc = actor_rec.setdefault("lifecycle", {})
                    lc.setdefault("observationStartedAt", ts)
                    lc["lastActiveAt"] = ts
                if collect["interactions"]:
                    _counter_inc(actor_rec.setdefault("interactions", _empty_interactions())
                                 .setdefault("outgoing", {}), op, success)
                    if collect["activity"]:
                        _counter_inc(self._activity_bucket(actor_rec, ts)["interactions"]["outgoing"],
                                     op, success)
                if collect["actors"]:
                    counterpart = self._actor_counterpart(actor_rec, target_id, "runtime-established", ts)
                    if counterpart is None:
                        self._overflow_inc(actor_rec, "outgoing", op)
                    else:
                        self._actor_record_event(counterpart, op, success, "outgoing")
        return rec

    # ------------------------------------------------------------------ public recorders
    def record_operation(self, op, target_id, ctx, success=True, old=None, new=None,
                         entity=None, timestamp=None):
        """Record read/update/invoke/create/delete on an entity. Never raises."""
        try:
            if not self.enabled or not isinstance(target_id, str) or not target_id:
                return None
            source = getattr(ctx, "source", None) or "api"
            if not self.source_allowed(source):
                return None
            if op not in ("read", "update", "invoke", "create", "delete", "event"):
                return None
            if not self._scope_ok(target_id, new or old or entity):
                return None
            actor_id = getattr(ctx, "observation_actor", None)
            if actor_id is None:
                actor_id = getattr(ctx, "actor", None)
            actor_id = normalise_actor(actor_id)
            attribution = getattr(ctx, "actor_attribution", None)
            if not attribution:
                attribution = "unknown" if actor_id is None else "declared"
            if actor_id is None:
                attribution = "unknown"
            ts = timestamp or self._now()
            with self._lock:
                recs = {}
                self._apply_event(recs, target_id, op, actor_id, attribution, source,
                                  bool(success), ts, entity=entity, old=old, new=new)
                self._persist(recs)
            return None
        except Exception as exc:
            self.errors += 1
            self.last_error = "%s: %s" % (type(exc).__name__, exc)
            logger.warning("observation: record_operation failed: %s", exc)
            return None

    def record_query(self, actor_id, ctx, timestamp=None, entity=None):
        """Record a collection query as outgoing on the querying entity only.

        Query results are not counted as explicit reads of the returned entities.
        """
        try:
            if not self.enabled:
                return None
            source = getattr(ctx, "source", None) or "api"
            if not self.source_allowed(source):
                return None
            actor_id = normalise_actor(actor_id)
            if not actor_id or not self._entity_known(actor_id):
                return None
            if entity is None and self.storage is not None:
                try:
                    entity = self.storage.load(actor_id)
                except Exception:
                    entity = None
            if not self._scope_ok(actor_id, entity):
                return None
            ts = timestamp or self._now()
            attribution = getattr(ctx, "actor_attribution", None) or "declared"
            with self._lock:
                recs = {}
                rec = self._get_record(recs, actor_id, ts, entity)
                if self.config["collect"]["lifecycle"]:
                    rec.setdefault("lifecycle", {})["lastActiveAt"] = ts
                if self.config["collect"]["interactions"]:
                    _counter_inc(rec.setdefault("interactions", _empty_interactions())
                                 .setdefault("outgoing", {}), "query", True)
                if self.config["collect"]["activity"]:
                    _counter_inc(self._activity_bucket(rec, ts)["interactions"]["outgoing"],
                                 "query", True)
                if self.config["collect"]["actors"]:
                    # No counterpart for a collection query; still bounded by actor limits.
                    pass
                self._persist(recs)
            return None
        except Exception as exc:
            self.errors += 1
            self.last_error = "%s: %s" % (type(exc).__name__, exc)
            logger.warning("observation: record_query failed: %s", exc)
            return None

    def record_federation(self, target_id, operation, direction, ctx, success=True,
                          trace_id=None, peer=None, timestamp=None, source=None):
        """Record inbound/outbound federated interactions, preserving trace ids."""
        try:
            if not self.enabled or not isinstance(target_id, str) or not target_id:
                return None
            if source is None:
                source = getattr(ctx, "source", None) or "sym"
            if not self.source_allowed(source):
                return None
            if direction not in ("inbound", "outbound"):
                return None
            if not self._scope_ok(target_id, None):
                return None
            ts = timestamp or self._now()
            with self._lock:
                recs = {}
                rec = self._get_record(recs, target_id, ts, None)
                fed = rec.setdefault("federation", {"inbound": {}, "outbound": {}, "recentTraces": []})
                _counter_inc(fed.setdefault(direction, {}), operation, bool(success))
                fed["lastTraceId"] = trace_id
                fed["lastDirection"] = direction
                fed["lastAt"] = ts
                traces = fed.setdefault("recentTraces", [])
                if trace_id:
                    traces.append({"traceId": trace_id, "direction": direction,
                                   "operation": operation, "timestamp": ts,
                                   "peer": peer, "success": bool(success)})
                    if len(traces) > ACTOR_OVERFLOW_LIMIT:
                        del traces[:-ACTOR_OVERFLOW_LIMIT]
                self._persist(recs)
            return None
        except Exception as exc:
            self.errors += 1
            self.last_error = "%s: %s" % (type(exc).__name__, exc)
            logger.warning("observation: record_federation failed: %s", exc)
            return None

    def record_invocation(self, subject_obj, hook, descriptor, caller_ctx, success, duration_ms,
                          timestamp=None):
        """Record one hook invocation: invocation interaction + behaviour utilisation."""
        try:
            if not self.enabled or not isinstance(subject_obj, dict):
                return None
            subject_id = subject_obj.get("@id")
            if not isinstance(subject_id, str) or not subject_id:
                return None
            source = getattr(caller_ctx, "source", None) if caller_ctx is not None else None
            source = source or "internal"
            if not self.source_allowed(source):
                return None
            if not self._scope_ok(subject_id, subject_obj):
                return None
            actor_id = getattr(caller_ctx, "observation_actor", None) if caller_ctx is not None else None
            if actor_id is None and caller_ctx is not None:
                actor_id = getattr(caller_ctx, "actor", None)
            if caller_ctx is None:
                actor_id, attribution = "internal", "runtime-established"
            else:
                actor_id = normalise_actor(actor_id)
                attribution = getattr(caller_ctx, "actor_attribution", None)
                if not attribution:
                    attribution = "unknown" if actor_id is None else "declared"
                if actor_id is None:
                    attribution = "unknown"
            ts = timestamp or self._now()
            collect = self.config["collect"]
            with self._lock:
                recs = {}
                self._apply_event(recs, subject_id, "invoke", actor_id, attribution, source,
                                  bool(success), ts, entity=subject_obj)
                rec = recs[subject_id]
                behaviour_id = None
                revision = None
                runtime = "legacy"
                if isinstance(descriptor, dict):
                    if descriptor.get("runtime") == "graphe":
                        runtime = "graphe"
                        behaviour_id = descriptor.get("behaviour")
                        revision = descriptor.get("revision")
                    elif "code" in descriptor:
                        runtime = (descriptor.get("language") or "python").lower()
                if collect["behaviours"]:
                    stats = rec.setdefault("behaviours", {}).setdefault(hook, {
                        "invocations": 0, "successful": 0, "failed": 0,
                        "firstInvocationAt": None, "lastInvocationAt": None,
                        "totalDurationMs": 0, "runtime": runtime,
                        "actors": {}, "behaviours": {},
                    })
                    stats["runtime"] = runtime
                    stats["invocations"] = int(stats.get("invocations", 0)) + 1
                    stats["successful" if success else "failed"] = int(
                        stats.get("successful" if success else "failed", 0)) + 1
                    sfirst = stats.get("firstInvocationAt")
                    if not sfirst:
                        stats["firstInvocationAt"] = ts
                    stats["lastInvocationAt"] = ts
                    stats["totalDurationMs"] = int(stats.get("totalDurationMs", 0)) + max(0, int(duration_ms))
                    actor_key = actor_id or "unknown"
                    aentry = stats.setdefault("actors", {}).get(actor_key)
                    if aentry is None:
                        if len(stats.get("actors", {})) < self.config["retention"]["maxActorsPerEntity"]:
                            aentry = {"identity": actor_id, "attribution": attribution,
                                      "invocations": 0, "successful": 0, "failed": 0,
                                      "firstInvocationAt": ts, "lastInvocationAt": ts}
                            stats["actors"][actor_key] = aentry
                    if aentry is not None:
                        aentry["invocations"] += 1
                        aentry["successful" if success else "failed"] += 1
                        if not aentry.get("firstInvocationAt"):
                            aentry["firstInvocationAt"] = ts
                        aentry["lastInvocationAt"] = ts
                    bkey = behaviour_id or "legacy"
                    bentry = stats.setdefault("behaviours", {}).get(bkey)
                    if bentry is None:
                        bentry = {"runtime": runtime, "revision": revision, "invocations": 0,
                                  "successful": 0, "failed": 0, "totalDurationMs": 0,
                                  "lastInvocationAt": ts}
                        stats["behaviours"][bkey] = bentry
                    elif revision is not None:
                        bentry["revision"] = revision
                    bentry["invocations"] += 1
                    bentry["successful" if success else "failed"] += 1
                    bentry["totalDurationMs"] = int(bentry.get("totalDurationMs", 0)) + max(0, int(duration_ms))
                    bentry["lastInvocationAt"] = ts
                    if collect["activity"]:
                        ab = self._activity_bucket(rec, ts).setdefault("behaviours", {})
                        ah = ab.setdefault(hook, {"invocations": 0, "successful": 0, "failed": 0,
                                                  "totalDurationMs": 0})
                        ah["invocations"] += 1
                        ah["successful" if success else "failed"] += 1
                        ah["totalDurationMs"] += max(0, int(duration_ms))

                    # Attribute utilisation to the independent behaviour entity.
                    if runtime == "graphe" and isinstance(behaviour_id, str) and behaviour_id:
                        try:
                            behaviour_obj = self.storage.load(behaviour_id) if self.storage is not None else None
                        except Exception:
                            behaviour_obj = None
                        if isinstance(behaviour_obj, dict) and self._scope_ok(behaviour_id, behaviour_obj):
                            brec = self._get_record(recs, behaviour_id, ts, behaviour_obj)
                            if collect["lifecycle"]:
                                blc = brec.setdefault("lifecycle", {})
                                blc.setdefault("observationStartedAt", ts)
                                blc["lastActiveAt"] = ts
                            usage = brec.setdefault("behaviours", {}).setdefault("$usage", {
                                "invocations": 0, "successful": 0, "failed": 0,
                                "firstInvocationAt": None, "lastInvocationAt": None,
                                "totalDurationMs": 0, "subjects": {}, "revisions": {},
                            })
                            usage["invocations"] += 1
                            usage["successful" if success else "failed"] += 1
                            if not usage.get("firstInvocationAt"):
                                usage["firstInvocationAt"] = ts
                            usage["lastInvocationAt"] = ts
                            usage["totalDurationMs"] = int(usage.get("totalDurationMs", 0)) + max(0, int(duration_ms))
                            subjects = usage.setdefault("subjects", {})
                            limit = self.config["retention"]["maxActorsPerEntity"]
                            if subject_id not in subjects and len(subjects) >= limit:
                                usage["subjectsOverflow"] = int(usage.get("subjectsOverflow", 0)) + 1
                            else:
                                subj = subjects.setdefault(subject_id, {
                                    "invocations": 0, "successful": 0, "failed": 0,
                                    "firstInvocationAt": ts, "lastInvocationAt": ts,
                                    "totalDurationMs": 0, "hooks": {}})
                                subj["invocations"] += 1
                                subj["successful" if success else "failed"] += 1
                                if not subj.get("firstInvocationAt"):
                                    subj["firstInvocationAt"] = ts
                                subj["lastInvocationAt"] = ts
                                subj["totalDurationMs"] = int(subj.get("totalDurationMs", 0)) + max(0, int(duration_ms))
                                subj.setdefault("hooks", {})[hook] = int(subj.get("hooks", {}).get(hook, 0)) + 1
                            rev_key = str(revision) if revision is not None else "unknown"
                            rv = usage.setdefault("revisions", {}).setdefault(rev_key, {
                                "invocations": 0, "successful": 0, "failed": 0,
                                "totalDurationMs": 0})
                            rv["invocations"] += 1
                            rv["successful" if success else "failed"] += 1
                            rv["totalDurationMs"] = int(rv.get("totalDurationMs", 0)) + max(0, int(duration_ms))
                self._persist(recs)
            return None
        except Exception as exc:
            self.errors += 1
            self.last_error = "%s: %s" % (type(exc).__name__, exc)
            logger.warning("observation: record_invocation failed: %s", exc)
            return None

    # ------------------------------------------------------------------ retrieval
    def stats_response(self, entity_id, entity_present):
        rec = self._load_raw(entity_id)
        if rec is None:
            return {
                "@id": entity_id,
                "observed": False,
                "entityPresent": bool(entity_present),
                "observation": {
                    "enabled": self.enabled,
                    "status": "unobserved" if entity_present else "not-found-or-unobserved",
                    "period": None,
                    "message": ("No statistics have been collected for this entity. "
                                "An unobserved state does not imply that no historical interactions occurred."),
                },
                "categories": [],
                "limitations": ["No observations are recorded for this entity; collection may be disabled or the entity may predate the observation layer."],
                "_stats": None,
            }
        collect = self.config["collect"]
        categories = [key for key in COLLECT_KEYS if collect.get(key)]
        if rec.get("federation") and (rec["federation"].get("inbound") or rec["federation"].get("outbound")):
            categories.append("federation")
        limitations = []
        if not entity_present:
            limitations.append("The entity no longer exists; its statistics are preserved without implying that the entity still exists.")
        if not self.enabled:
            limitations.append("Observation is currently disabled; existing statistics are preserved and no new observations are being collected.")
        flush = self._flush_interval()
        if flush > 0:
            limitations.append("Statistics writes are buffered for up to %s seconds; unflushed observations may be lost on an unexpected shutdown." % flush)
        if self._pending:
            limitations.append("%d entities have buffered statistics not yet flushed." % len(self._pending))
        overflow = rec.get("actorsOverflow") or {}
        if any(overflow.get(d) for d in ("inbound", "incoming", "outbound", "outgoing")):
            limitations.append("Actor record limit maxActorsPerEntity was reached; additional actor interactions are aggregated in actorsOverflow.")
        if rec.get("lifecycle") and rec["lifecycle"].get("createdAt") is None:
            limitations.append("createdAt was not available because the entity was modified before observation began.")
        if self.errors:
            limitations.append("Observation has recorded %d processing or persistence error(s); see operational diagnostics." % self.errors)
        limitations.append("Daily aggregates are retained for %d day(s); lifetime counters are retained independently." % self.config["retention"]["dailyAggregatesDays"])
        meta = rec.get("_meta") or {}
        stats = {
            "lifecycle": rec.get("lifecycle", {}),
            "interactions": rec.get("interactions", _empty_interactions()),
            "actors": rec.get("actors", {}),
            "actorsOverflow": rec.get("actorsOverflow", {"incoming": {}, "outgoing": {}}),
            "evolution": rec.get("evolution", {key: 0 for key in EVOLUTION_KEYS}),
            "behaviours": rec.get("behaviours", {}),
            "activity": rec.get("activity", {}),
            "federation": rec.get("federation", {}),
        }
        return {
            "@id": entity_id,
            "observed": True,
            "entityPresent": bool(entity_present),
            "observation": {
                "enabled": self.enabled,
                "status": "observed" if self.enabled else "recorded",
                "period": {"startedAt": meta.get("startedAt"), "lastObservedAt": meta.get("lastObservedAt")},
                "diagnostics": self.diagnostics(),
            },
            "categories": categories,
            "limitations": limitations,
            "truncated": bool(any(overflow.get(d) for d in ("inbound", "incoming", "outbound", "outgoing"))),
            "_stats": stats,
        }
