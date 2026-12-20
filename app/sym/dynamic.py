"""SYM-02 configuration, persistent dynamic routes/grants and UTC helpers.

SYM-02 is an additive experimental profile: static SYM-01 routes and peers keep
working unchanged.  Dynamic routes and grants are server-controlled metadata,
stored beside the object store (never in ordinary object fields) and never
written from entity content.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone

from .errors import SymConfigError, SymError

PROTOCOL2 = "sym/2"
KINDS = ("room-invitation", "room-message")
GENERIC_KIND = "entity"
OPERATIONS = ("get", "patch", "invoke")
MESSENGER_HOOKS = ("listMessages", "sendMessage")

DEFAULT_LIMITS = {
    "maxIntroductionsPerRequest": 100,
    "maxRoutes": 1000,
    "maxRoutesPerScope": 500,
    "maxGrantLifetimeSeconds": 86400,
}


def now_utc():
    return datetime.now(timezone.utc)


def iso_utc(dt=None):
    dt = dt or now_utc()
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_utc(value):
    """Parse an ISO-8601 timestamp with a timezone; reject naive/invalid values."""
    if not isinstance(value, str) or not value:
        raise ValueError("timestamp must be a non-empty ISO-8601 string")
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        raise ValueError("timestamp must include a timezone")
    return dt.astimezone(timezone.utc)


def is_uuid(value):
    if not isinstance(value, str) or not value:
        return False
    try:
        uuid.UUID(value)
        return True
    except (ValueError, AttributeError, TypeError):
        return False


def canonical_uuid(value, label):
    if not is_uuid(value):
        raise SymConfigError("%s must be a UUID" % label)
    return str(uuid.UUID(value))


def _str_list(value, label, allowed=None):
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise SymConfigError("%s must be a list of non-empty strings" % label)
    if len(set(value)) != len(value):
        raise SymConfigError("%s must not contain duplicates" % label)
    if allowed is not None:
        bad = [v for v in value if v not in allowed]
        if bad:
            raise SymConfigError("%s has unsupported value(s): %s"
                                 % (label, ", ".join(sorted(bad))))
    return list(value)


def _bool(value, label):
    if not isinstance(value, bool):
        raise SymConfigError("%s must be a boolean" % label)
    return value


def _limits(value):
    if value is None:
        value = {}
    if not isinstance(value, dict):
        raise SymConfigError("sym.dynamic.limits must be an object")
    unknown = set(value) - set(DEFAULT_LIMITS)
    if unknown:
        raise SymConfigError("sym.dynamic.limits has unknown keys: %s" % ", ".join(sorted(unknown)))
    out = dict(DEFAULT_LIMITS)
    bounds = {
        "maxIntroductionsPerRequest": (1, 1000),
        "maxRoutes": (1, 100000),
        "maxRoutesPerScope": (1, 100000),
        "maxGrantLifetimeSeconds": (1, 31536000),
    }
    for key, (lo, hi) in bounds.items():
        if key in value:
            v = value[key]
            if isinstance(v, bool) or not isinstance(v, int) or v < lo or v > hi:
                raise SymConfigError("sym.dynamic.limits.%s must be an integer between %d and %d"
                                     % (key, lo, hi))
            out[key] = v
    return out


class PeerDynamic:
    def __init__(self, peer_id, admit=None, export=None):
        self.peer_id = peer_id
        self.admit_enabled = admit is not None
        self.export_enabled = export is not None
        admit = admit or {}
        export = export or {}
        if not isinstance(admit, dict):
            raise SymConfigError("sym.dynamic.peers[%s].admit must be an object" % peer_id)
        if not isinstance(export, dict):
            raise SymConfigError("sym.dynamic.peers[%s].export must be an object" % peer_id)
        allowed_admit = {"kinds", "callers", "operations", "hooks", "mailbox"}
        extra = set(admit) - allowed_admit
        if extra:
            raise SymConfigError("sym.dynamic.peers[%s].admit has unknown keys: %s"
                                 % (peer_id, ", ".join(sorted(extra))))
        self.admit_kinds = set(_str_list(admit.get("kinds"), "sym.dynamic.peers[%s].admit.kinds" % peer_id, KINDS)) \
            if "kinds" in admit else set(KINDS)
        self.admit_callers = set(_str_list(admit.get("callers"),
                                           "sym.dynamic.peers[%s].admit.callers" % peer_id))
        self.admit_operations = set(_str_list(admit.get("operations"),
                                              "sym.dynamic.peers[%s].admit.operations" % peer_id, OPERATIONS))
        self.admit_hooks = set(_str_list(admit.get("hooks"),
                                         "sym.dynamic.peers[%s].admit.hooks" % peer_id))
        mailbox = admit.get("mailbox")
        if mailbox is not None and (not isinstance(mailbox, str) or not mailbox or ":" not in mailbox):
            raise SymConfigError("sym.dynamic.peers[%s].admit.mailbox must be an exact entity ID"
                                 % peer_id)
        self.admit_mailbox = mailbox

        allowed_export = {"kinds", "operations", "hooks", "maxGrantLifetimeSeconds"}
        extra = set(export) - allowed_export
        if extra:
            raise SymConfigError("sym.dynamic.peers[%s].export has unknown keys: %s"
                                 % (peer_id, ", ".join(sorted(extra))))
        self.export_kinds = set(_str_list(export.get("kinds"), "sym.dynamic.peers[%s].export.kinds" % peer_id, KINDS)) \
            if "kinds" in export else set(KINDS)
        self.export_operations = set(_str_list(export.get("operations"),
                                               "sym.dynamic.peers[%s].export.operations" % peer_id, OPERATIONS))
        self.export_hooks = set(_str_list(export.get("hooks"),
                                          "sym.dynamic.peers[%s].export.hooks" % peer_id))
        lifetime = export.get("maxGrantLifetimeSeconds")
        if lifetime is None:
            lifetime = DEFAULT_LIMITS["maxGrantLifetimeSeconds"]
        if isinstance(lifetime, bool) or not isinstance(lifetime, int) or not 1 <= lifetime <= 31536000:
            raise SymConfigError("sym.dynamic.peers[%s].export.maxGrantLifetimeSeconds must be a positive integer"
                                 % peer_id)
        self.export_max_lifetime = lifetime


class DynamicConfig:
    def __init__(self, conf=None, known_peer_ids=None):
        self.enabled = False
        self.clock_skew = 0
        self.limits = dict(DEFAULT_LIMITS)
        self.peers = {}
        self.messenger_enabled = False
        self.messenger_local = {}
        self.messenger_peers = {}
        if conf is None:
            return
        if not isinstance(conf, dict):
            raise SymConfigError("sym.dynamic must be an object")
        if not conf:
            return
        allowed = {"enabled", "clockSkewSeconds", "limits", "peers", "messenger"}
        extra = set(conf) - allowed
        if extra:
            raise SymConfigError("sym.dynamic has unknown keys: %s" % ", ".join(sorted(extra)))
        self.enabled = _bool(conf.get("enabled", False), "sym.dynamic.enabled")
        if not self.enabled:
            return
        skew = conf.get("clockSkewSeconds", 0)
        if isinstance(skew, bool) or not isinstance(skew, int) or not 0 <= skew <= 3600:
            raise SymConfigError("sym.dynamic.clockSkewSeconds must be an integer between 0 and 3600")
        self.clock_skew = skew
        self.limits = _limits(conf.get("limits"))
        known_peer_ids = set(known_peer_ids or [])
        peers = conf.get("peers", {})
        if not isinstance(peers, dict):
            raise SymConfigError("sym.dynamic.peers must be an object")
        for raw_id, entry in peers.items():
            peer_id = canonical_uuid(raw_id, "sym.dynamic.peers key")
            if known_peer_ids and peer_id not in known_peer_ids:
                raise SymConfigError("sym.dynamic.peers[%s] is not a configured sym.peers entry" % peer_id)
            if peer_id in self.peers:
                raise SymConfigError("duplicate sym.dynamic.peers entry: %s" % peer_id)
            if not isinstance(entry, dict):
                raise SymConfigError("sym.dynamic.peers[%s] must be an object" % peer_id)
            extra = set(entry) - {"admit", "export"}
            if extra:
                raise SymConfigError("sym.dynamic.peers[%s] has unknown keys: %s"
                                     % (peer_id, ", ".join(sorted(extra))))
            self.peers[peer_id] = PeerDynamic(peer_id, entry.get("admit"), entry.get("export"))

        messenger = conf.get("messenger")
        if messenger is not None:
            if not isinstance(messenger, dict):
                raise SymConfigError("sym.dynamic.messenger must be an object")
            extra = set(messenger) - {"enabled", "local", "peers"}
            if extra:
                raise SymConfigError("sym.dynamic.messenger has unknown keys: %s"
                                     % ", ".join(sorted(extra)))
            self.messenger_enabled = _bool(messenger.get("enabled", False),
                                           "sym.dynamic.messenger.enabled")
            if self.messenger_enabled:
                local = messenger.get("local", {})
                if not isinstance(local, dict) or not all(
                        isinstance(k, str) and k and isinstance(v, str) and 0 < len(v) <= 80
                        for k, v in local.items()):
                    raise SymConfigError("sym.dynamic.messenger.local must map principal names to participant names")
                self.messenger_local = dict(local)
                peers_map = messenger.get("peers", {})
                if not isinstance(peers_map, dict):
                    raise SymConfigError("sym.dynamic.messenger.peers must be an object")
                for raw_id, participant in peers_map.items():
                    peer_id = canonical_uuid(raw_id, "sym.dynamic.messenger.peers key")
                    if known_peer_ids and peer_id not in known_peer_ids:
                        raise SymConfigError("sym.dynamic.messenger.peers[%s] is not a configured sym.peers entry"
                                             % peer_id)
                    if not isinstance(participant, str) or not participant or len(participant) > 80:
                        raise SymConfigError("sym.dynamic.messenger.peers[%s] must be a participant name"
                                             % peer_id)
                    self.messenger_peers[peer_id] = participant

    def peer(self, peer_id):
        return self.peers.get(peer_id)


class GrantStore:
    """Persistent SYM-02 resolution routes and grants in indexed SQLite tables.

    Routes and grants live in separate tables and are never written from entity
    content.  The database is local to this server; records contain only IDs and
    lifecycle metadata — no endpoints, content or secrets.  A legacy
    ``sym-02.json`` beside a new ``sym-02.db`` is migrated once.
    """

    _ROUTE_FIELDS = ("entityId", "authorityId", "kind", "scopeId", "source", "state",
                     "introducedAt", "expiresAt", "grantId", "lastVerifiedAt")
    _GRANT_FIELDS = ("grantId", "entityId", "authorityId", "recipientServerId",
                     "operations", "hooks", "scopeId", "expiresAt", "issuedAt",
                     "state", "kind", "revokedAt")

    def __init__(self, path=None):
        self.path = path
        self._lock = threading.RLock()
        if not path:
            self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        else:
            parent = os.path.dirname(os.path.abspath(path))
            os.makedirs(parent, exist_ok=True)
            self._conn = sqlite3.connect(path, check_same_thread=False)
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.row_factory = sqlite3.Row
        self._init_schema()
        if path and self._is_empty():
            self._migrate_legacy_json()

    def _init_schema(self):
        with self._lock, self._conn:
            self._conn.execute("""CREATE TABLE IF NOT EXISTS routes (
                entity_id TEXT PRIMARY KEY,
                authority_id TEXT NOT NULL,
                kind TEXT,
                scope_id TEXT,
                source TEXT,
                state TEXT NOT NULL DEFAULT 'active',
                introduced_at TEXT,
                expires_at TEXT,
                grant_id TEXT,
                last_verified_at TEXT
            )""")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_routes_authority ON routes(authority_id)")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_routes_scope ON routes(scope_id)")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_routes_state ON routes(state)")
            self._conn.execute("""CREATE TABLE IF NOT EXISTS grants (
                grant_id TEXT PRIMARY KEY,
                entity_id TEXT NOT NULL,
                authority_id TEXT,
                recipient_server_id TEXT,
                operations TEXT NOT NULL DEFAULT '[]',
                hooks TEXT NOT NULL DEFAULT '[]',
                scope_id TEXT,
                expires_at TEXT,
                issued_at TEXT,
                state TEXT,
                kind TEXT,
                revoked_at TEXT
            )""")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_grants_entity ON grants(entity_id)")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_grants_authority_recipient "
                               "ON grants(authority_id, recipient_server_id)")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_grants_scope ON grants(scope_id)")
            self._conn.execute("CREATE INDEX IF NOT EXISTS idx_grants_state ON grants(state)")

    def _is_empty(self):
        with self._lock:
            row = self._conn.execute(
                "SELECT (SELECT COUNT(*) FROM routes) + (SELECT COUNT(*) FROM grants)").fetchone()
            return int(row[0]) == 0

    def _migrate_legacy_json(self):
        if not isinstance(self.path, str) or not self.path.endswith(".db"):
            return
        legacy = self.path[:-3] + ".json"
        if not os.path.exists(legacy):
            return
        try:
            with open(legacy, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, dict) and data.get("version") == 1 \
                    and isinstance(data.get("routes"), dict) and isinstance(data.get("grants"), dict):
                with self._lock, self._conn:
                    for rec in data["routes"].values():
                        self._insert_route(rec)
                    for rec in data["grants"].values():
                        self._insert_grant(rec)
                try:
                    os.replace(legacy, legacy + ".migrated")
                except OSError:
                    pass
        except Exception as exc:
            raise SymConfigError("cannot migrate legacy SYM-02 state %s: %s" % (legacy, exc))

    @staticmethod
    def _route_dict(row):
        return {k: row[col] for k, col in zip(GrantStore._ROUTE_FIELDS, (
            "entity_id", "authority_id", "kind", "scope_id", "source", "state",
            "introduced_at", "expires_at", "grant_id", "last_verified_at"))}

    @staticmethod
    def _grant_dict(row):
        rec = {k: row[col] for k, col in zip(GrantStore._GRANT_FIELDS, (
            "grant_id", "entity_id", "authority_id", "recipient_server_id",
            "operations", "hooks", "scope_id", "expires_at", "issued_at",
            "state", "kind", "revoked_at"))}
        for key in ("operations", "hooks"):
            try:
                rec[key] = json.loads(rec[key] or "[]")
            except Exception:
                rec[key] = []
        return rec

    def _insert_route(self, rec):
        self._conn.execute(
            "INSERT OR REPLACE INTO routes (entity_id, authority_id, kind, scope_id, source, "
            "state, introduced_at, expires_at, grant_id, last_verified_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (rec.get("entityId"), rec.get("authorityId"), rec.get("kind"), rec.get("scopeId"),
             rec.get("source"), rec.get("state", "active"), rec.get("introducedAt"),
             rec.get("expiresAt"), rec.get("grantId"), rec.get("lastVerifiedAt")))

    def _insert_grant(self, rec):
        self._conn.execute(
            "INSERT OR REPLACE INTO grants (grant_id, entity_id, authority_id, "
            "recipient_server_id, operations, hooks, scope_id, expires_at, issued_at, "
            "state, kind, revoked_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (rec.get("grantId"), rec.get("entityId"), rec.get("authorityId"),
             rec.get("recipientServerId"), json.dumps(rec.get("operations") or []),
             json.dumps(rec.get("hooks") or []), rec.get("scopeId"), rec.get("expiresAt"),
             rec.get("issuedAt"), rec.get("state"), rec.get("kind"), rec.get("revokedAt")))

    def route(self, entity_id):
        if not isinstance(entity_id, str):
            return None
        with self._lock:
            row = self._conn.execute("SELECT * FROM routes WHERE entity_id = ?", (entity_id,)).fetchone()
            return self._route_dict(row) if row else None

    def routes(self):
        with self._lock:
            return [self._route_dict(r) for r in
                    self._conn.execute("SELECT * FROM routes ORDER BY entity_id").fetchall()]

    def grant(self, grant_id):
        if not isinstance(grant_id, str):
            return None
        with self._lock:
            row = self._conn.execute("SELECT * FROM grants WHERE grant_id = ?", (grant_id,)).fetchone()
            return self._grant_dict(row) if row else None

    def grants_for(self, **filters):
        columns = {"grantId": "grant_id", "entityId": "entity_id", "authorityId": "authority_id",
                   "recipientServerId": "recipient_server_id", "scopeId": "scope_id",
                   "kind": "kind", "state": "state"}
        where, values = [], []
        for key, value in filters.items():
            if key not in columns:
                raise ValueError("unknown grant filter: %s" % key)
            where.append(columns[key] + " = ?")
            values.append(value)
        query = "SELECT * FROM grants"
        if where:
            query += " WHERE " + " AND ".join(where)
        with self._lock:
            return [self._grant_dict(r) for r in self._conn.execute(query, values).fetchall()]

    def route_count(self):
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM routes").fetchone()[0])

    def authority_route_count(self, authority_id):
        with self._lock:
            return int(self._conn.execute(
                "SELECT COUNT(*) FROM routes WHERE authority_id = ?", (authority_id,)).fetchone()[0])

    def scope_route_count(self, scope_id):
        with self._lock:
            return int(self._conn.execute(
                "SELECT COUNT(*) FROM routes WHERE scope_id = ?", (scope_id,)).fetchone()[0])

    def scope_grant_count(self, scope_id):
        with self._lock:
            return int(self._conn.execute(
                "SELECT COUNT(*) FROM grants WHERE scope_id = ? AND state != 'revoked'",
                (scope_id,)).fetchone()[0])

    def put_route(self, rec):
        with self._lock:
            existing = self.route(rec["entityId"])
            if existing is not None:
                if (existing.get("authorityId") == rec.get("authorityId")
                        and existing.get("scopeId") == rec.get("scopeId")
                        and existing.get("kind") == rec.get("kind")):
                    return dict(existing), False
                raise SymError(409, "SYM_ROUTE_CONFLICT",
                               "entity %s already has a route to another authority" % rec["entityId"])
            with self._conn:
                self._insert_route(rec)
            return dict(self.route(rec["entityId"])), True

    def put_grant(self, rec):
        with self._lock:
            existing = self.grant(rec["grantId"])
            if existing is not None:
                keys = ("grantId", "entityId", "authorityId", "recipientServerId",
                        "operations", "hooks", "scopeId", "expiresAt", "kind", "state")
                if all(existing.get(k) == rec.get(k) for k in keys if k != "state") \
                        and existing.get("state") != "revoked" and rec.get("state") != "revoked":
                    return dict(existing), False
                if existing.get("state") == "revoked":
                    raise SymError(409, "SYM_INTRODUCTION_REJECTED",
                                   "grant %s was revoked and cannot be revived" % rec["grantId"])
                raise SymError(409, "SYM_INTRODUCTION_REJECTED",
                               "grant %s was replayed with inconsistent content" % rec["grantId"])
            with self._conn:
                self._insert_grant(rec)
            return dict(self.grant(rec["grantId"])), True

    def commit_batch(self, route_records=None, grant_records=None):
        """Validate and commit a whole batch atomically under one lock.

        Either every new record is stored or none is. Existing identical records
        are idempotent; any conflict raises SymError(409) before anything is written.
        """
        route_records = list(route_records or [])
        grant_records = list(grant_records or [])
        with self._lock:
            new_routes = {}
            for rec in route_records:
                eid = rec["entityId"]
                existing = self.route(eid) or new_routes.get(eid)
                if existing is not None:
                    if (existing.get("authorityId") == rec.get("authorityId")
                            and existing.get("scopeId") == rec.get("scopeId")
                            and existing.get("kind") == rec.get("kind")):
                        continue
                    raise SymError(409, "SYM_ROUTE_CONFLICT",
                                   "entity %s already has a route to another authority" % eid)
                new_routes[eid] = rec
            new_grants = {}
            for rec in grant_records:
                gid = rec["grantId"]
                existing = self.grant(gid) or new_grants.get(gid)
                if existing is not None:
                    keys = ("grantId", "entityId", "authorityId", "recipientServerId",
                            "operations", "hooks", "scopeId", "expiresAt", "kind")
                    if existing.get("state") == "revoked":
                        raise SymError(409, "SYM_INTRODUCTION_REJECTED",
                                       "grant %s was revoked and cannot be revived" % gid)
                    if all(existing.get(k) == rec.get(k) for k in keys):
                        continue
                    raise SymError(409, "SYM_INTRODUCTION_REJECTED",
                                   "grant %s was replayed with inconsistent content" % gid)
                new_grants[gid] = rec
            if new_routes or new_grants:
                try:
                    with self._conn:
                        for rec in new_routes.values():
                            self._insert_route(rec)
                        for rec in new_grants.values():
                            self._insert_grant(rec)
                except Exception:
                    raise
            return len(new_routes), len(new_grants)

    def revoke_grant(self, grant_id, now=None):
        with self._lock:
            rec = self.grant(grant_id)
            if rec is None:
                return None
            if rec.get("state") != "revoked":
                with self._conn:
                    self._conn.execute(
                        "UPDATE grants SET state = 'revoked', revoked_at = ? WHERE grant_id = ?",
                        (iso_utc(now), grant_id))
                rec = self.grant(grant_id)
            return rec

    def revoke_where(self, now=None, **filters):
        columns = {"grantId": "grant_id", "entityId": "entity_id", "authorityId": "authority_id",
                   "recipientServerId": "recipient_server_id", "scopeId": "scope_id",
                   "kind": "kind", "state": "state"}
        where, values = [], []
        for key, value in filters.items():
            if key not in columns:
                raise ValueError("unknown grant filter: %s" % key)
            where.append(columns[key] + " = ?")
            values.append(value)
        if not where:
            return []
        with self._lock:
            rows = self._conn.execute(
                "SELECT grant_id FROM grants WHERE " + " AND ".join(where) +
                " AND COALESCE(state, '') != 'revoked'", values).fetchall()
            changed = [r["grant_id"] for r in rows]
            if changed:
                with self._conn:
                    self._conn.execute(
                        "UPDATE grants SET state = 'revoked', revoked_at = ? WHERE " +
                        " AND ".join(where) + " AND COALESCE(state, '') != 'revoked'",
                        [iso_utc(now)] + values)
            return changed

    def remove_routes(self, **filters):
        """Remove resolution records matching filters; permissions/grants are untouched."""
        columns = {"entityId": "entity_id", "authorityId": "authority_id",
                   "kind": "kind", "scopeId": "scope_id", "state": "state"}
        where, values = [], []
        for key, value in filters.items():
            if key not in columns:
                raise ValueError("unknown route filter: %s" % key)
            where.append(columns[key] + " = ?")
            values.append(value)
        if not where:
            raise ValueError("at least one route filter is required")
        with self._lock:
            rows = self._conn.execute(
                "SELECT entity_id FROM routes WHERE " + " AND ".join(where), values).fetchall()
            removed = [r["entity_id"] for r in rows]
            if removed:
                with self._conn:
                    self._conn.execute("DELETE FROM routes WHERE " + " AND ".join(where), values)
            return removed

    def close(self):
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass


def new_grant_id():
    return str(uuid.uuid4())


def grant_expired(rec, now=None):
    now = now or now_utc()
    try:
        exp = parse_utc(rec.get("expiresAt"))
    except Exception:
        return True
    return exp <= now


def describe_limits(dynamic):
    return dict(dynamic.limits) if dynamic else dict(DEFAULT_LIMITS)
