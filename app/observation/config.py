"""OBSERVATION-01 configuration parsing and defaults."""
from __future__ import annotations

COLLECT_KEYS = ("lifecycle", "interactions", "actors", "evolution", "behaviours", "activity")
SOURCE_KEYS = ("api", "graphe", "legacyHooks", "sym", "internal")
SCOPE_KEYS = ("includeTypes", "excludeTypes", "excludeEntities")
STORAGE_KEYS = ("backend", "flushIntervalSeconds")


class ObservationConfigError(ValueError):
    """Raised when the observation configuration block is malformed."""


def _bool(container, key, label, default):
    value = container.get(key, default)
    if not isinstance(value, bool):
        raise ObservationConfigError("%s must be boolean" % label)
    return value


def _strings(container, key, label):
    value = container.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise ObservationConfigError("%s must be a list of non-empty strings" % label)
    return list(value)


def parse_config(raw):
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ObservationConfigError("observation must be an object")
    known = {"enabled", "requireActor", "collect", "sources", "scope", "retention", "storage"}
    unknown = set(raw) - known
    if unknown:
        raise ObservationConfigError("observation has unknown keys: %s" % ", ".join(sorted(unknown)))

    collect_raw = raw.get("collect") or {}
    if not isinstance(collect_raw, dict):
        raise ObservationConfigError("observation.collect must be an object")
    unknown = set(collect_raw) - set(COLLECT_KEYS)
    if unknown:
        raise ObservationConfigError("observation.collect has unknown keys: %s" % ", ".join(sorted(unknown)))
    collect = {key: _bool(collect_raw, key, "observation.collect.%s" % key, True)
               for key in COLLECT_KEYS}

    sources_raw = raw.get("sources") or {}
    if not isinstance(sources_raw, dict):
        raise ObservationConfigError("observation.sources must be an object")
    unknown = set(sources_raw) - set(SOURCE_KEYS)
    if unknown:
        raise ObservationConfigError("observation.sources has unknown keys: %s" % ", ".join(sorted(unknown)))
    default_sources = {"api": True, "graphe": True, "legacyHooks": True, "sym": True, "internal": False}
    sources = {key: _bool(sources_raw, key, "observation.sources.%s" % key, default_sources[key])
               for key in SOURCE_KEYS}

    scope_raw = raw.get("scope") or {}
    if not isinstance(scope_raw, dict):
        raise ObservationConfigError("observation.scope must be an object")
    unknown = set(scope_raw) - set(SCOPE_KEYS)
    if unknown:
        raise ObservationConfigError("observation.scope has unknown keys: %s" % ", ".join(sorted(unknown)))
    scope = {key: _strings(scope_raw, key, "observation.scope.%s" % key) for key in SCOPE_KEYS}

    retention_raw = raw.get("retention") or {}
    if not isinstance(retention_raw, dict):
        raise ObservationConfigError("observation.retention must be an object")
    unknown = set(retention_raw) - {"dailyAggregatesDays", "maxActorsPerEntity"}
    if unknown:
        raise ObservationConfigError("observation.retention has unknown keys: %s"
                                     % ", ".join(sorted(unknown)))
    days = retention_raw.get("dailyAggregatesDays", 365)
    if not isinstance(days, int) or isinstance(days, bool) or days < 1:
        raise ObservationConfigError("observation.retention.dailyAggregatesDays must be an integer >= 1")
    max_actors = retention_raw.get("maxActorsPerEntity", 1000)
    if not isinstance(max_actors, int) or isinstance(max_actors, bool) or max_actors < 0:
        raise ObservationConfigError("observation.retention.maxActorsPerEntity must be an integer >= 0")

    storage_raw = raw.get("storage") or {}
    if not isinstance(storage_raw, dict):
        raise ObservationConfigError("observation.storage must be an object")
    unknown = set(storage_raw) - set(STORAGE_KEYS)
    if unknown:
        raise ObservationConfigError("observation.storage has unknown keys: %s"
                                     % ", ".join(sorted(unknown)))
    backend = storage_raw.get("backend", "auto")
    if backend not in ("auto", "file", "mongo"):
        raise ObservationConfigError("observation.storage.backend must be 'auto', 'file' or 'mongo'")
    flush = storage_raw.get("flushIntervalSeconds", 5)
    if isinstance(flush, bool) or not isinstance(flush, (int, float)) or flush < 0:
        raise ObservationConfigError("observation.storage.flushIntervalSeconds must be a number >= 0")

    return {
        "enabled": _bool(raw, "enabled", "observation.enabled", False),
        "requireActor": _bool(raw, "requireActor", "observation.requireActor", False),
        "collect": collect,
        "sources": sources,
        "scope": scope,
        "retention": {"dailyAggregatesDays": days, "maxActorsPerEntity": max_actors},
        "storage": {"backend": backend, "flushIntervalSeconds": float(flush)},
    }
