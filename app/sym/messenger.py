"""Messenger room adapter for SYM-02.

MessageRoom entities expose two governed operations — `listMessages` and
`sendMessage`.  The adapter is server code, not arbitrary hook output: it derives
the participant from trusted configuration, checks room membership, creates
messages locally on the room's authority, and constructs the authenticated message
introduction metadata itself.
"""
from __future__ import annotations

import logging
import uuid

from .. import access
from .admission import (ensure_message_grant, intro_record_for_grant,
                        check_scope_access)
from .dynamic import iso_utc, now_utc
from .errors import SymError

logger = logging.getLogger("morpheus.sym")

ROOM_TYPE = "MessageRoom"
MESSAGE_TYPE = "Message"
MESSAGE_CONTEXT = "urn:zeptosphere:example:messaging:1"
MESSAGE_LIST_LIMIT = 100


class MessengerAdapter:
    def __init__(self, sym, storage, write_lock=None, validator=None):
        self.sym = sym
        self.storage = storage
        self.write_lock = write_lock
        self.validator = validator

    @property
    def enabled(self):
        return bool(self.sym.enabled and self.sym.dynamic.enabled
                    and self.sym.dynamic.messenger_enabled)

    def _participant(self, room, ctx):
        if ctx.inbound:
            participant = self.sym.dynamic.messenger_peers.get(ctx.peer_id)
        else:
            local = self.sym.dynamic.messenger_local
            participant = local.get(ctx.principal)
        if not participant:
            return None, "no Messenger participant is bound to this caller"
        participants = room.get("participants")
        if not isinstance(participants, list) or participant not in participants:
            return None, "participant %s is not a member of this room" % participant
        return participant, None

    def is_room_hook(self, room, hook):
        return (self.enabled and isinstance(room, dict)
                and room.get("@type") == ROOM_TYPE
                and hook in ("listMessages", "sendMessage"))

    def invoke(self, room, hook, params, ctx):
        if not self.enabled:
            return 403, {"msg": "Messenger SYM-02 adapter is not enabled", "code": "SYM_UNSUPPORTED"}
        if not isinstance(params, dict):
            return 400, {"msg": "params must be an object"}
        participant, refuse = self._participant(room, ctx)
        if refuse:
            return 403, {"msg": refuse, "code": "SYM_FORBIDDEN"}
        if hook == "listMessages":
            return self._list(room, participant, params, ctx)
        if hook == "sendMessage":
            return self._send(room, participant, params, ctx)
        return 404, {"msg": "unknown room hook", "hook": hook}

    def _list(self, room, participant, params, ctx):
        unknown = set(params) - {"cursor", "limit"}
        if unknown:
            return 400, {"msg": "unsupported parameters: %s" % ", ".join(sorted(unknown))}
        limit = params.get("limit", 50)
        if isinstance(limit, bool) or not isinstance(limit, int) \
                or limit < 1 or limit > MESSAGE_LIST_LIMIT:
            return 400, {"msg": "limit must be an integer between 1 and %d" % MESSAGE_LIST_LIMIT}
        cursor = params.get("cursor", 0)
        if isinstance(cursor, str) and cursor.isdigit():
            cursor = int(cursor)
        if isinstance(cursor, bool) or not isinstance(cursor, int) or cursor < 0:
            return 400, {"msg": "cursor must be a non-negative integer"}
        room_id = room["@id"]
        message_ids = room.get("messages")
        if not isinstance(message_ids, list):
            message_ids = []
        accessible = []
        for mid in message_ids:
            if not isinstance(mid, str):
                continue
            obj = self.storage.load(mid)
            if obj is None or obj.get("@type") != MESSAGE_TYPE or obj.get("room") != room_id:
                continue
            if access.check_read(obj, ctx.actor or participant):
                continue
            accessible.append(mid)
        page_ids = accessible[cursor:cursor + limit]
        if ctx.inbound and ctx.protocol == "sym/2":
            kept = []
            for mid in page_ids:
                grant = ensure_message_grant(self.sym, room, mid, ctx.peer_id)
                if grant is None:
                    continue
                rec = intro_record_for_grant(grant, mid)
                if not any(i.get("grantId") == rec["grantId"] for i in ctx.introductions):
                    ctx.introductions.append(rec)
                kept.append(mid)
            page_ids = kept
        next_cursor = str(cursor + limit) if cursor + limit < len(accessible) else None
        return 200, {"room": room_id, "messageIds": page_ids, "nextCursor": next_cursor}

    def _send(self, room, participant, params, ctx):
        unknown = set(params) - {"text", "clientMessageId"}
        if unknown:
            return 400, {"msg": "unsupported parameters: %s" % ", ".join(sorted(unknown))}
        text = params.get("text")
        if not isinstance(text, str):
            return 400, {"msg": "text is required"}
        text = text.strip()
        if not text or len(text) > 4000:
            return 400, {"msg": "text must be 1–4000 characters"}
        client_id = params.get("clientMessageId")
        if client_id is not None and (not isinstance(client_id, str) or len(client_id) > 200):
            return 400, {"msg": "clientMessageId must be a short string"}
        room_id = room["@id"]
        now = now_utc()
        mid = "urn:uuid:%s" % uuid.uuid4()
        msg = {
            "@context": room.get("@context") or MESSAGE_CONTEXT,
            "@type": MESSAGE_TYPE,
            "@id": mid,
            "version": 1,
            "lastModified": iso_utc(now),
            "room": room_id,
            "sender": participant,
            "text": text,
            "sentAt": iso_utc(now),
        }
        if client_id is not None:
            msg["clientMessageId"] = client_id
        lock = self.write_lock
        if lock:
            lock.acquire()
        try:
            if self.storage.load(mid) is not None or self.sym.authority_of(mid):
                return 409, {"msg": "could not allocate a canonical message id", "code": "SYM_INTRODUCTION_REJECTED"}
            self.storage.save(msg)
            fresh_room = self.storage.load(room_id) or dict(room)
            messages = list(fresh_room.get("messages") or [])
            if mid not in messages:
                messages.append(mid)
            fresh_room["messages"] = messages
            fresh_room["version"] = int(fresh_room.get("version") or 0) + 1
            fresh_room["lastModified"] = iso_utc(now)
            try:
                self.storage.save(fresh_room)
            except Exception:
                self.storage.delete(mid)
                raise
        finally:
            if lock:
                lock.release()
        if ctx.inbound and ctx.protocol == "sym/2":
            grant = ensure_message_grant(self.sym, fresh_room, mid, ctx.peer_id)
            if grant is not None:
                ctx.introductions.append(intro_record_for_grant(grant, mid))
        return 200, {"status": "sent", "messageId": mid, "sender": participant,
                     "sentAt": msg["sentAt"]}
