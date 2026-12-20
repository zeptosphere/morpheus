"""SYM-02 introduction validation, admission and authority-side grant issuance."""
from __future__ import annotations

import logging
import threading

from .context import new_uuid
from .dynamic import (GENERIC_KIND, KINDS, MESSENGER_HOOKS, OPERATIONS, PROTOCOL2,
                      grant_expired, iso_utc, new_grant_id, now_utc, parse_utc)
from .errors import SymError

logger = logging.getLogger("morpheus.sym")
_LOCK = threading.RLock()

INTRO_FIELDS = {"kind", "entityId", "authorityId", "grantId", "scopeId",
                "operations", "hooks", "expiresAt"}


def _is_exact_id(value):
    return isinstance(value, str) and 1 <= len(value) <= 2048 and ":" in value


def _validate_record(sym, peer, rec, policy):
    if not isinstance(rec, dict) or set(rec) != INTRO_FIELDS:
        return "malformed introduction record"
    kind = rec.get("kind")
    if kind not in KINDS:
        return "unsupported introduction kind"
    if kind not in policy.admit_kinds:
        return "introduction kind %s is not admitted from this peer" % kind
    if not _is_exact_id(rec.get("entityId")) or not _is_exact_id(rec.get("scopeId")):
        return "invalid entityId or scopeId"
    if rec.get("authorityId") != peer.id:
        return "authorityId does not match the authenticated peer"
    if not isinstance(rec.get("grantId"), str) or len(rec["grantId"]) != 36:
        return "invalid grantId"
    try:
        import uuid
        uuid.UUID(rec["grantId"])
    except Exception:
        return "invalid grantId"
    operations = rec.get("operations")
    hooks = rec.get("hooks")
    if not isinstance(operations, list) or not operations \
            or not all(isinstance(o, str) for o in operations) \
            or any(o not in OPERATIONS for o in operations) or len(set(operations)) != len(operations):
        return "invalid operations"
    if not isinstance(hooks, list) or not all(isinstance(h, str) and h for h in hooks) \
            or len(set(hooks)) != len(hooks):
        return "invalid hooks"
    if any(op not in policy.admit_operations for op in operations):
        return "operation is outside admission ceiling"
    if "invoke" in operations and any(h not in policy.admit_hooks for h in hooks):
        return "hook is outside admission ceiling"
    if "invoke" not in operations and hooks:
        return "hooks require invoke permission"
    try:
        exp = parse_utc(rec.get("expiresAt"))
    except Exception:
        return "invalid expiresAt"
    now = now_utc()
    if exp <= now:
        return "grant has expired"
    max_life = sym.dynamic.limits["maxGrantLifetimeSeconds"]
    if exp > now + __import__("datetime").timedelta(seconds=max_life + sym.dynamic.clock_skew):
        return "grant expiry exceeds the permitted lifetime"
    if kind == "room-invitation":
        if rec["entityId"] != rec["scopeId"]:
            return "room-invitation scope must be the room itself"
        if "get" not in operations:
            return "room-invitation must include get"
    if kind == "room-message":
        if rec["scopeId"] == rec["entityId"]:
            return "room-message scope must be its room"
        if set(operations) != {"get"} or hooks:
            return "room-message grants must be GET-only with no hooks"
    return None


def _policy(sym, peer):
    policy = sym.dynamic.peer(peer.id)
    if policy is None or not policy.admit_enabled:
        return None
    return policy


def _admit_records(sym, storage, peer, records, expected_scope=None,
                   require_kinds=None, envelope_kind="introduction"):
    """Validate and atomically admit one batch. Returns (all_ok, results, http_status)."""
    if not sym.dynamic.enabled:
        return False, [{"accepted": False, "status": 403, "code": "SYM_UNSUPPORTED",
                        "msg": "dynamic SYM admissions are not enabled"}], 403
    policy = _policy(sym, peer)
    if policy is None or not peer.supports_v2:
        return False, [{"accepted": False, "status": 403, "code": "SYM_FORBIDDEN",
                        "msg": "peer is not permitted to introduce entities"}], 403
    if not isinstance(records, list) or not records:
        return False, [{"accepted": False, "status": 400, "code": "SYM_INTRODUCTION_REJECTED",
                        "msg": "no introductions supplied"}], 400
    if len(records) > sym.dynamic.limits["maxIntroductionsPerRequest"]:
        return False, [{"accepted": False, "status": 400, "code": "SYM_INTRODUCTION_REJECTED",
                        "msg": "too many introductions in one request"}], 400

    results = []
    planned_routes = []
    planned_grants = []
    planned_mailboxes = {}
    errors = []
    seen_grants = set()
    seen_entities = set()
    now = now_utc()

    for rec in records:
        gid = rec.get("grantId") if isinstance(rec, dict) else None
        kind = rec.get("kind") if isinstance(rec, dict) else None
        error = _validate_record(sym, peer, rec, policy)
        if error is None and require_kinds is not None and kind not in require_kinds:
            error = "introduction kind %s is not expected in this exchange" % kind
        if error is None and expected_scope is not None and rec["scopeId"] != expected_scope:
            error = "introduction scope does not match the expected room"
        if error is None:
            if rec["grantId"] in seen_grants or rec["entityId"] in seen_entities:
                error = "duplicate introduction in the same batch"
        if error is None:
            if storage.load(rec["entityId"]) is not None:
                error = "an object with this exact ID already exists locally"
        if error is None:
            static_authority = sym.static_authority_of(rec["entityId"])
            if static_authority is not None:
                error = "this ID already has a static SYM-01 route; dynamic introduction cannot replace or broaden it"
            route = sym.store.route(rec["entityId"])
            if error is None and route is not None and (route.get("authorityId") != peer.id):
                error = "a route for this ID already belongs to another authority"
            if error is None and route is not None and (route.get("scopeId") != rec["scopeId"]
                                                        or route.get("kind") != rec["kind"]):
                error = "a route for this ID has a conflicting scope or kind"
        if error is None:
            existing_grant = sym.store.grant(rec["grantId"])
            if existing_grant is not None:
                keys = ("entityId", "authorityId", "operations", "hooks",
                        "scopeId", "expiresAt", "kind")
                if existing_grant.get("state") == "revoked":
                    error = "grant was revoked and cannot be revived"
                elif any(existing_grant.get(k) != rec.get(k) for k in keys) \
                        or existing_grant.get("recipientServerId") != sym.server_id:
                    error = "grant was replayed with inconsistent content"
        if error is None and kind == "room-message":
            scope_route = sym.store.route(rec["scopeId"])
            if scope_route is None or scope_route.get("authorityId") != peer.id \
                    or scope_route.get("kind") != "room-invitation":
                error = "message introduction is not tied to an admitted room"
            else:
                scope_grants = sym.store.grants_for(entityId=rec["scopeId"], authorityId=peer.id,
                                                    recipientServerId=sym.server_id,
                                                    kind="room-invitation", state="active")
                if not any(not grant_expired(g, now) for g in scope_grants):
                    error = "the admitted room grant is not active"
        if error is None and kind == "room-invitation":
            mailbox_id = policy.admit_mailbox
            if not mailbox_id:
                error = "no local mailbox binding is configured for this peer"
            else:
                mailbox = planned_mailboxes.get(mailbox_id)
                if mailbox is None:
                    mailbox = storage.load(mailbox_id)
                    if mailbox is None:
                        error = "configured local mailbox is missing"
                    elif mailbox.get("@type") != "Mailbox":
                        error = "configured local mailbox is not a Mailbox entity"
                    else:
                        mailbox = dict(mailbox)
                        rooms = list(mailbox.get("rooms") or [])
                        if rec["entityId"] not in rooms:
                            rooms.append(rec["entityId"])
                            mailbox["rooms"] = rooms
                            mailbox["version"] = int(mailbox.get("version") or 0) + 1
                            mailbox["lastModified"] = iso_utc(now)
                            planned_mailboxes[mailbox_id] = mailbox
                elif rec["entityId"] not in (mailbox.get("rooms") or []):
                    rooms = list(mailbox.get("rooms") or [])
                    rooms.append(rec["entityId"])
                    mailbox["rooms"] = rooms
                    mailbox["version"] = int(mailbox.get("version") or 0) + 1
                    mailbox["lastModified"] = iso_utc(now)
        if error is None:
            # limits (count new routes only; idempotent duplicates do not add one)
            if sym.store.route(rec["entityId"]) is None:
                if sym.store.route_count() + len(planned_routes) + 1 > sym.dynamic.limits["maxRoutes"]:
                    error = "route limit reached"
                elif sym.store.scope_route_count(rec["scopeId"]) + \
                        sum(1 for r in planned_routes if r["scopeId"] == rec["scopeId"]) + 1 \
                        > sym.dynamic.limits["maxRoutesPerScope"]:
                    error = "route limit for this scope reached"
        if error is not None:
            results.append({"grantId": gid, "entityId": rec.get("entityId") if isinstance(rec, dict) else None,
                            "kind": kind, "accepted": False, "status": 409,
                            "code": "SYM_INTRODUCTION_REJECTED", "msg": error})
            errors.append(error)
            continue
        # planned new records
        if sym.store.route(rec["entityId"]) is None:
            planned_routes.append({
                "entityId": rec["entityId"], "authorityId": peer.id,
                "source": "authenticated-introduction", "state": "active",
                "introducedAt": iso_utc(now), "kind": rec["kind"], "scopeId": rec["scopeId"],
            })
        grant_rec = {
            "grantId": rec["grantId"], "entityId": rec["entityId"],
            "authorityId": peer.id, "recipientServerId": sym.server_id,
            "operations": list(rec["operations"]), "hooks": list(rec["hooks"]),
            "scopeId": rec["scopeId"], "expiresAt": rec["expiresAt"],
            "issuedAt": iso_utc(now), "state": "active", "kind": rec["kind"],
        }
        planned_grants.append(grant_rec)
        seen_grants.add(rec["grantId"])
        seen_entities.add(rec["entityId"])
        results.append({"grantId": gid, "entityId": rec["entityId"], "kind": rec["kind"],
                        "accepted": True, "status": 200})

    if errors:
        # Batch is rejected consistently: no record is written.
        for item in results:
            if item["accepted"]:
                item["accepted"] = False
                item["status"] = 409
                item["code"] = "SYM_INTRODUCTION_REJECTED"
                item["msg"] = "batch rejected because another introduction failed"
        first_status = 409
        return False, results, first_status

    # Commit: mailbox updates first, then the route/grant batch; restore mailbox on failure.
    original_mailboxes = {}
    try:
        with _LOCK:
            for mid, mb in planned_mailboxes.items():
                original_mailboxes[mid] = storage.load(mid)
                storage.save(mb)
            sym.store.commit_batch(planned_routes, planned_grants)
    except SymError as exc:
        for mid, old in original_mailboxes.items():
            try:
                if old is not None:
                    storage.save(old)
            except Exception:
                logger.exception("could not roll back mailbox %s", mid)
        return False, [{"grantId": r.get("grantId"), "accepted": False, "status": exc.status,
                        "code": exc.code, "msg": exc.msg} for r in results], exc.status
    except Exception:
        for mid, old in original_mailboxes.items():
            try:
                if old is not None:
                    storage.save(old)
            except Exception:
                pass
        logger.exception("SYM-02 admission commit failed")
        return False, [{"grantId": r.get("grantId"), "accepted": False, "status": 500,
                        "code": "SYM_INTRODUCTION_REJECTED",
                        "msg": "admission could not be stored"} for r in results], 500
    logger.info("sym admission peer=%s admitted=%d routes=%d grants=%d",
                peer.id, len(planned_grants), len(planned_routes), len(planned_grants))
    return True, results, 200


def admit_introduction_envelope(sym, storage, peer, envelope):
    """Process one authenticated /sym/v2/introductions envelope."""
    records = envelope.get("introductions")
    return _admit_records(sym, storage, peer, records)


def result_introduced_ids(body):
    """Exact IDs documented in a successful operation result (messageIds/messageId)."""
    ids = set()
    if not isinstance(body, dict):
        return ids
    for key in ("messageIds", "entityIds"):
        value = body.get(key)
        if isinstance(value, list):
            ids.update(v for v in value if isinstance(v, str) and v)
    for key in ("messageId", "entityId"):
        value = body.get(key)
        if isinstance(value, str) and value:
            ids.add(value)
    return ids


def admit_operation_introductions(sym, storage, peer, introductions, expected_scope, result_body=None):
    """Admit message introductions carried by an operation response.

    Every introduced entity ID must appear in the documented successful operation
    result result_body (messageIds/messageId/entityIds/entityId); the peer's word
    alone is not enough.
    """
    if expected_scope is None:
        return False, [{"accepted": False, "status": 409, "code": "SYM_INTRODUCTION_REJECTED",
                        "msg": "unexpected introductions in this response"}], 409
    allowed = result_introduced_ids(result_body)
    for rec in introductions:
        eid = rec.get("entityId") if isinstance(rec, dict) else None
        if eid not in allowed:
            return False, [{"grantId": rec.get("grantId") if isinstance(rec, dict) else None,
                            "accepted": False, "status": 409,
                            "code": "SYM_INTRODUCTION_REJECTED",
                            "msg": "introduced ID is not among the operation result IDs"}], 409
    return _admit_records(sym, storage, peer, introductions,
                          expected_scope=expected_scope,
                          require_kinds={"room-message"})


# ------------------------------------------------------------------ authority side


def ensure_message_grant(sym, room, message_id, peer_id, now=None):
    """Create or reuse a GET-only inbound grant for one message introduced to peer_id."""
    policy = sym.dynamic.peer(peer_id)
    peer = sym.peer(peer_id)
    if not sym.dynamic.enabled or policy is None or not policy.export_enabled \
            or peer is None or not peer.supports_v2:
        return None
    if "room-message" not in policy.export_kinds:
        return None
    if "get" not in policy.export_operations:
        return None
    now = now or now_utc()
    lifetime = min(policy.export_max_lifetime, sym.dynamic.limits["maxGrantLifetimeSeconds"])
    expires_at = iso_utc(now + __import__("datetime").timedelta(seconds=lifetime))
    for rec in sym.store.grants_for(entityId=message_id, authorityId=sym.server_id,
                                    recipientServerId=peer_id, kind="room-message"):
        if rec.get("state") == "active" and not grant_expired(rec, now) \
                and rec.get("scopeId") == room["@id"]:
            return rec
    if sym.store.scope_grant_count(room["@id"]) >= sym.dynamic.limits["maxRoutesPerScope"]:
        # The existing grant for this message was handled above; a new grant would exceed the limit.
        return None
    grant = {
        "grantId": new_grant_id(), "entityId": message_id,
        "authorityId": sym.server_id, "recipientServerId": peer_id,
        "operations": ["get"], "hooks": [], "scopeId": room["@id"],
        "expiresAt": expires_at, "issuedAt": iso_utc(now), "state": "active",
        "kind": "room-message",
    }
    # Authority-side inbound grant is stored; no route is recorded locally.
    try:
        sym.store.commit_batch([], [grant])
    except SymError:
        return None
    return grant


def intro_record_for_grant(grant, message_id=None):
    return {
        "kind": grant["kind"],
        "entityId": message_id or grant["entityId"],
        "authorityId": grant["authorityId"],
        "grantId": grant["grantId"],
        "scopeId": grant["scopeId"],
        "operations": list(grant["operations"]),
        "hooks": list(grant["hooks"]),
        "expiresAt": grant["expiresAt"],
    }


def check_scope_access(sym, storage, peer_id, obj, grant):
    """Room membership / scope checks that do not live in ordinary ACLs.

    A room invitation authorises the peer's mapped participant; losing membership
    blocks the room and every message granted under its scope, even before expiry.
    """
    if obj is None or grant is None:
        return False, "missing object or grant"
    otype = obj.get("@type")
    scope_id = grant.get("scopeId")
    if sym.dynamic.messenger_enabled:
        participant = sym.dynamic.messenger_peers.get(peer_id)
        if not participant:
            return False, "peer has no Messenger participant binding"
    else:
        participant = None
    if otype == "MessageRoom":
        if grant.get("kind") != "room-invitation" or scope_id != obj.get("@id"):
            return False, "grant is not a room invitation for this room"
        room = obj
    elif otype == "Message":
        if grant.get("kind") != "room-message":
            return False, "grant is not a message grant"
        if obj.get("room") != scope_id:
            return False, "message does not belong to the grant scope"
        room = storage.load(scope_id)
        if room is None or room.get("@type") != "MessageRoom":
            return False, "message scope is not a local room"
    else:
        return True, None
    if sym.dynamic.messenger_enabled:
        participants = room.get("participants")
        if not isinstance(participants, list) or participant not in participants:
            return False, "participant %s is no longer a member of this room" % participant
    return True, None


def invite_room(sym, storage, room_id, peer_id, ttl_seconds=None, grant_id=None):
    """Explicit local invitation/export action on the authority.

    Checks the local room, export policy, peer participant mapping and expiry, stores
    the authority-side grant, then sends the authenticated introduction envelope.
    """
    if not sym.enabled or not sym.dynamic.enabled:
        raise SymError(403, "SYM_UNSUPPORTED", "dynamic SYM is not enabled")
    room = storage.load(room_id)
    if room is None or room.get("@type") != "MessageRoom":
        raise SymError(404, "Not Found", "room not found")
    peer = sym.peer(peer_id)
    policy = sym.dynamic.peer(peer_id)
    if peer is None:
        raise SymError(404, "Not Found", "unknown peer")
    if not peer.supports_v2:
        raise SymError(400, "SYM_UNSUPPORTED", "peer is not SYM-02 capable")
    if policy is None or not policy.export_enabled:
        raise SymError(403, "SYM_FORBIDDEN", "peer is not permitted to receive this invitation")
    if "room-invitation" not in policy.export_kinds:
        raise SymError(403, "SYM_FORBIDDEN", "room invitations are not exported to this peer")
    participant = sym.dynamic.messenger_peers.get(peer_id)
    participants = room.get("participants")
    if not participant or not isinstance(participants, list) or participant not in participants:
        raise SymError(403, "SYM_FORBIDDEN",
                       "peer has no authorised participant in this room")
    operations = [op for op in ("get", "invoke") if op in policy.export_operations]
    if "get" not in operations:
        raise SymError(403, "SYM_FORBIDDEN", "export policy must allow room get")
    hooks = []
    if "invoke" in operations:
        hooks = [h for h in MESSENGER_HOOKS if h in policy.export_hooks]
    max_life = min(policy.export_max_lifetime, sym.dynamic.limits["maxGrantLifetimeSeconds"])
    if ttl_seconds is None:
        ttl_seconds = max_life
    if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) \
            or ttl_seconds < 1 or ttl_seconds > max_life:
        raise SymError(400, "SYM_INTRODUCTION_REJECTED",
                       "ttlSeconds must be between 1 and %d" % max_life)
    now = now_utc()
    gid = grant_id or new_grant_id()
    import uuid as _uuid
    try:
        gid = str(_uuid.UUID(str(gid)))
    except Exception:
        raise SymError(400, "SYM_INTRODUCTION_REJECTED", "invalid grantId")
    existing = sym.store.grant(gid)
    if existing is not None:
        if existing.get("authorityId") != sym.server_id or existing.get("recipientServerId") != peer_id \
                or existing.get("entityId") != room_id or existing.get("scopeId") != room_id \
                or existing.get("kind") != "room-invitation":
            raise SymError(409, "SYM_INTRODUCTION_REJECTED",
                           "grantId already exists for a different invitation")
        if existing.get("state") == "revoked":
            raise SymError(409, "SYM_INTRODUCTION_REJECTED",
                           "grantId was revoked and cannot be revived")
        grant = existing
    else:
        grant = {
            "grantId": gid, "entityId": room_id, "authorityId": sym.server_id,
            "recipientServerId": peer_id, "operations": operations, "hooks": hooks,
            "scopeId": room_id, "expiresAt": iso_utc(now + __import__("datetime").timedelta(seconds=ttl_seconds)),
            "issuedAt": iso_utc(now), "state": "active", "kind": "room-invitation",
        }
        sym.store.commit_batch([], [grant])
    record = intro_record_for_grant(grant)
    envelope = sym.build_introduction_envelope(peer_id, [record])
    try:
        status, results = sym.send_introductions(peer, envelope)
    except SymError:
        # The authority may retain the pending grant when acknowledgement is lost.
        raise
    accepted = bool(isinstance(results, list) and results and all(
        isinstance(r, dict) and r.get("accepted") is True for r in results))
    if not accepted:
        sym.store.revoke_grant(gid, now=now)
        detail = results[0] if isinstance(results, list) and results else {}
        raise SymError(409, "SYM_INTRODUCTION_REJECTED",
                       "recipient rejected the invitation: %s" % detail.get("msg", "not accepted"))
    return {"grantId": gid, "room": room_id, "peer": peer_id,
            "operations": operations, "hooks": hooks, "expiresAt": grant["expiresAt"],
            "results": results}


# ------------------------------------------------------------------ Revision 2: generic entity introductions


def _check_introduction_ids(entity_id, authority_id):
    if not _is_exact_id(entity_id) or not isinstance(entity_id, str) or len(entity_id) > 2048:
        raise SymError(400, "SYM_PROTOCOL_ERROR",
                       "entityId must be an exact ID containing a colon")
    if not isinstance(authority_id, str) or not authority_id:
        raise SymError(400, "SYM_PROTOCOL_ERROR", "authorityId must be a UUID")
    import uuid as _uuid
    try:
        authority = str(_uuid.UUID(authority_id))
    except Exception:
        raise SymError(400, "SYM_PROTOCOL_ERROR", "authorityId must be a UUID")
    return entity_id, authority


def introduce_entity(sym, storage, entity_id, authority_id, caller="operator"):
    """Establish a verified resolution record for an arbitrary entity reference.

    Resolution and authorization are separate: this stores a route only after the
    authority verifies the exact ID through an authenticated exchange.  Peer policy
    and the authority's entity authorization still decide every later operation.
    """
    if not sym.enabled or not sym.dynamic.enabled:
        raise SymError(403, "SYM_UNSUPPORTED", "generic SYM introductions are not enabled")
    entity_id, authority = _check_introduction_ids(entity_id, authority_id)
    if authority == sym.server_id:
        raise SymError(400, "SYM_FORBIDDEN", "an authority must be a configured peer, not this server")
    peer = sym.peer(authority)
    if peer is None:
        raise SymError(403, "SYM_FORBIDDEN", "authority %s is not a configured peer" % authority)
    if not peer.supports_v2:
        raise SymError(400, "SYM_UNSUPPORTED", "authority %s is not SYM-02 capable" % authority)
    if caller not in peer.outbound_policy.get("callers", []):
        raise SymError(403, "SYM_FORBIDDEN",
                       "principal %s may not introduce entities from %s" % (caller, authority))
    if storage.load(entity_id) is not None:
        raise SymError(409, "SYM_ROUTE_CONFLICT",
                       "an object with this exact ID already exists locally")
    if sym.static_authority_of(entity_id) is not None:
        raise SymError(409, "SYM_ROUTE_CONFLICT",
                       "this ID already has a static SYM-01 route; it cannot be replaced by an introduction")
    existing = sym.store.route(entity_id)
    if existing is not None:
        if (existing.get("authorityId") == authority
                and existing.get("kind") == GENERIC_KIND
                and existing.get("state") == "active"):
            return {"entityId": entity_id, "authorityId": authority, "kind": GENERIC_KIND,
                    "state": "active", "introducedAt": existing.get("introducedAt"),
                    "verified": True, "created": False}
        raise SymError(409, "SYM_ROUTE_CONFLICT",
                       "entity %s already has a resolution route to another authority or kind" % entity_id)
    if sym.store.route_count() >= sym.dynamic.limits["maxRoutes"]:
        raise SymError(409, "SYM_INTRODUCTION_REJECTED", "route limit reached")

    # Authenticated verification at the claimed authority; no route is written on failure.
    verified = sym.verify_reference(peer, entity_id, authority)
    if not isinstance(verified, dict) or verified.get("verified") is not True:
        raise SymError(502, "SYM_PROTOCOL_ERROR", "authority did not verify the reference")

    # Re-check local conflicts after the network exchange.
    if storage.load(entity_id) is not None:
        raise SymError(409, "SYM_ROUTE_CONFLICT",
                       "an object with this exact ID now exists locally")
    if sym.static_authority_of(entity_id) is not None:
        raise SymError(409, "SYM_ROUTE_CONFLICT",
                       "this ID now has a static SYM-01 route; it cannot be replaced by an introduction")
    if sym.store.route_count() >= sym.dynamic.limits["maxRoutes"]:
        raise SymError(409, "SYM_INTRODUCTION_REJECTED", "route limit reached")
    now = iso_utc()
    rec = {
        "entityId": entity_id, "authorityId": authority, "kind": GENERIC_KIND,
        "scopeId": None, "source": "verified-introduction", "state": "active",
        "introducedAt": now, "expiresAt": None, "grantId": None, "lastVerifiedAt": now,
    }
    stored, created = sym.store.put_route(rec)
    logger.info("sym introduce entity=%s authority=%s caller=%s created=%s",
                entity_id, authority, caller, created)
    return {"entityId": entity_id, "authorityId": authority, "kind": GENERIC_KIND,
            "state": stored.get("state"), "introducedAt": stored.get("introducedAt"),
            "verified": True, "created": created}


def forget_routes(sym, **filters):
    """Managed removal of obsolete resolution records; grants are managed separately."""
    if not sym.enabled or not sym.dynamic.enabled:
        raise SymError(403, "SYM_UNSUPPORTED", "generic SYM introductions are not enabled")
    allowed = {"entityId", "authorityId", "kind", "scopeId", "state"}
    unknown = set(filters) - allowed
    if unknown:
        raise SymError(400, "SYM_PROTOCOL_ERROR",
                       "unknown route filter(s): %s" % ", ".join(sorted(unknown)))
    if not filters:
        raise SymError(400, "SYM_PROTOCOL_ERROR", "give at least one route filter")
    try:
        removed = sym.store.remove_routes(**filters)
    except ValueError as exc:
        raise SymError(400, "SYM_PROTOCOL_ERROR", str(exc))
    logger.info("sym forget filters=%s removed=%d", ",".join(sorted(filters)), len(removed))
    return removed
