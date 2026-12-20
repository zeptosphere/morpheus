"""SYM-02 dynamic introduction, resolution and Messenger experiment tests."""
import json
import os
import pathlib
import time
import urllib.parse
import uuid

import pytest

import sym_support as ss

A_MAILBOX = "urn:uuid:aaaa0000-0000-4000-8000-000000000001"
B_MAILBOX = "urn:uuid:bbbb0000-0000-4000-8000-000000000002"
ROOM = "urn:uuid:cccc0000-0000-4000-8000-000000000003"
LOCAL_ROOM = "urn:uuid:dddd0000-0000-4000-8000-000000000004"
MESSAGE_CONTEXT = "urn:zeptosphere:example:messaging:1"


def object_file(data_dir, oid):
    return pathlib.Path(data_dir) / "objects" / (urllib.parse.quote(oid, safe="") + ".json")


def read_state(data_dir):
    import sqlite3
    path = pathlib.Path(data_dir, "sym-02.db")
    if not path.exists():
        return {"routes": {}, "grants": {}}
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    try:
        routes = {}
        for row in conn.execute("SELECT * FROM routes"):
            routes[row["entity_id"]] = {
                "entityId": row["entity_id"], "authorityId": row["authority_id"],
                "kind": row["kind"], "scopeId": row["scope_id"], "source": row["source"],
                "state": row["state"], "introducedAt": row["introduced_at"],
                "expiresAt": row["expires_at"], "grantId": row["grant_id"],
                "lastVerifiedAt": row["last_verified_at"],
            }
        grants = {}
        for row in conn.execute("SELECT * FROM grants"):
            grants[row["grant_id"]] = {
                "grantId": row["grant_id"], "entityId": row["entity_id"],
                "authorityId": row["authority_id"], "recipientServerId": row["recipient_server_id"],
                "operations": json.loads(row["operations"] or "[]"),
                "hooks": json.loads(row["hooks"] or "[]"),
                "scopeId": row["scope_id"], "expiresAt": row["expires_at"],
                "issuedAt": row["issued_at"], "state": row["state"],
                "kind": row["kind"], "revokedAt": row["revoked_at"],
            }
        return {"routes": routes, "grants": grants}
    finally:
        conn.close()


class DynPair:
    """Two disposable SYM-02 servers (Alpha = user A, Beta = user B / authority)."""

    def __init__(self, tmp_path, alpha_dynamic=None, beta_dynamic=None, limits=None,
                 alpha_admit_ops=None, alpha_callers=None, alpha_admit_hooks=None,
                 beta_admit_ops=None, beta_callers=None, beta_admit_hooks=None,
                 alpha_routes=None, beta_routes=None):
        self.base_dir = str(tmp_path)
        os.makedirs(self.base_dir, exist_ok=True)
        self.alpha_id = str(uuid.uuid4())
        self.beta_id = str(uuid.uuid4())
        self.alpha_port = ss.free_port()
        self.beta_port = ss.free_port()
        self.secret_alpha_to_beta = uuid.uuid4().hex + uuid.uuid4().hex
        self.secret_beta_to_alpha = uuid.uuid4().hex + uuid.uuid4().hex
        self.env = dict(os.environ)
        self.env["ALPHA_TO_BETA_SECRET"] = self.secret_alpha_to_beta
        self.env["BETA_TO_ALPHA_SECRET"] = self.secret_beta_to_alpha
        limits = limits or {}

        def peer_entry(endpoint, out_ref, in_ref, principal):
            return {
                "endpoint": endpoint,
                "credentialRef": out_ref,
                "inboundCredentialRef": in_ref,
                "principal": principal,
                "protocol": "sym/2",
                "inbound": {"targets": [], "operations": [], "hooks": []},
                "outbound": {"callers": [], "targets": [], "operations": [], "hooks": []},
            }

        common_limits = {
            "maxIntroductionsPerRequest": 20,
            "maxRoutes": 100,
            "maxRoutesPerScope": 50,
            "maxGrantLifetimeSeconds": 3600,
        }
        common_limits.update(limits)

        def dynamic_for(peer_id, mailbox, local_name, peer_name,
                        admit_ops=None, callers=None, admit_hooks=None):
            return {
                "enabled": True,
                "limits": common_limits,
                "peers": {
                    peer_id: {
                        "admit": {"kinds": ["room-invitation", "room-message"],
                                  "callers": callers or ["operator", "hook"],
                                  "operations": admit_ops or ["get", "invoke"],
                                  "hooks": admit_hooks or ["listMessages", "sendMessage"],
                                  "mailbox": mailbox},
                        "export": {"kinds": ["room-invitation", "room-message"],
                                   "operations": ["get", "invoke"],
                                   "hooks": ["listMessages", "sendMessage"],
                                   "maxGrantLifetimeSeconds": 3600},
                    }
                },
                "messenger": {"enabled": True, "local": {"operator": local_name},
                              "peers": {peer_id: peer_name}},
            }

        alpha_sym = {
            "enabled": True, "serverId": self.alpha_id,
            "peers": {self.beta_id: peer_entry(
                "http://127.0.0.1:%d" % self.beta_port,
                "ALPHA_TO_BETA_SECRET", "BETA_TO_ALPHA_SECRET", "sym:beta")},
            "routes": alpha_routes or {},
            "dynamic": alpha_dynamic if alpha_dynamic is not None
            else dynamic_for(self.beta_id, A_MAILBOX, "Alice", "Bob",
                             admit_ops=alpha_admit_ops, callers=alpha_callers,
                             admit_hooks=alpha_admit_hooks),
        }
        beta_sym = {
            "enabled": True, "serverId": self.beta_id,
            "peers": {self.alpha_id: peer_entry(
                "http://127.0.0.1:%d" % self.alpha_port,
                "BETA_TO_ALPHA_SECRET", "ALPHA_TO_BETA_SECRET", "sym:alpha")},
            "routes": beta_routes or {},
            "dynamic": beta_dynamic if beta_dynamic is not None
            else dynamic_for(self.alpha_id, B_MAILBOX, "Bob", "Alice",
                             admit_ops=beta_admit_ops, callers=beta_callers,
                             admit_hooks=beta_admit_hooks),
        }
        self.alpha = ss.Server("alpha", self.base_dir, self.alpha_port, {"sym": alpha_sym}, self.env)
        try:
            self.beta = ss.Server("beta", self.base_dir, self.beta_port, {"sym": beta_sym}, self.env)
        except Exception:
            self.alpha.stop()
            raise

    def stop(self):
        for srv in (getattr(self, "alpha", None), getattr(self, "beta", None)):
            if srv:
                srv.stop()

    def restart(self):
        self.alpha.restart(self.env)
        self.beta.restart(self.env)

    def api_alpha(self, method, path, json_body=None, headers=None, content_type=None, key=True):
        h = {"X-API-Key": ss.TEST_KEY} if key else {}
        h.update(headers or {})
        return ss.http(self.alpha.base, method, path, json_body=json_body, headers=h,
                       content_type=content_type)

    def api_beta(self, method, path, json_body=None, headers=None, content_type=None, key=True):
        h = {"X-API-Key": ss.TEST_KEY} if key else {}
        h.update(headers or {})
        return ss.http(self.beta.base, method, path, json_body=json_body, headers=h,
                       content_type=content_type)


def mailbox_entity(mid, owner):
    return {"@context": MESSAGE_CONTEXT, "@type": "Mailbox", "@id": mid,
            "owner": owner, "rooms": []}


def room_entity(rid, title="SYM-02 lab", participants=None):
    return {"@context": MESSAGE_CONTEXT, "@type": "MessageRoom", "@id": rid,
            "title": title, "participants": participants or ["Alice", "Bob"], "messages": []}


def provision_dyn(pair):
    ss.provision(pair.api_alpha, A_MAILBOX, mailbox_entity(A_MAILBOX, "Alice"))
    ss.provision(pair.api_beta, B_MAILBOX, mailbox_entity(B_MAILBOX, "Bob"))
    ss.provision(pair.api_beta, ROOM, room_entity(ROOM))


def invite(pair, room=ROOM, peer=None, ttl=None, grant_id=None):
    body = {"room": room, "peer": peer or pair.alpha_id}
    if ttl is not None:
        body["ttlSeconds"] = ttl
    if grant_id is not None:
        body["grantId"] = grant_id
    return pair.api_beta("POST", "/sym/v2/invitations", json_body=body)


def basic_flow(tmp_path):
    pair = DynPair(tmp_path)
    try:
        provision_dyn(pair)
        status, body, _ = invite(pair)
        assert status == 200, body
        grant_id = body["grantId"]
        assert grant_id
        # mailbox relationship was added on the recipient
        status, mb, _ = pair.api_alpha("GET", "/objects/" + A_MAILBOX, key=False)
        assert status == 200 and ROOM in mb["rooms"]
        # room resolves through Alpha; no shadow object
        status, room, _ = pair.api_alpha("GET", "/objects/" + ROOM, key=False)
        assert status == 200 and room["title"] == "SYM-02 lab"
        assert object_file(pair.beta.data_dir, ROOM).exists()
        assert not object_file(pair.alpha.data_dir, ROOM).exists()
        # local collection on Alpha does not include remote room
        status, listing, _ = pair.api_alpha("GET", "/objects?type=MessageRoom", key=False)
        assert status == 200 and all(o.get("@id") != ROOM for o in listing["@graph"])
        # A sends through Alpha
        status, sent, _ = pair.api_alpha("POST", "/objects/%s/hooks/sendMessage" % ROOM,
                                         json_body={"text": "Hello from Alice"})
        assert status == 200, sent
        x = sent["messageId"]
        assert sent["sender"] == "Alice"
        # new message resolves through Alpha
        status, msg, _ = pair.api_alpha("GET", "/objects/" + x, key=False)
        assert status == 200 and msg["sender"] == "Alice" and msg["text"] == "Hello from Alice"
        assert object_file(pair.beta.data_dir, x).exists()
        assert not object_file(pair.alpha.data_dir, x).exists()
        # B reads X locally on Beta and sends Y
        status, listing, _ = pair.api_beta("POST", "/objects/%s/hooks/listMessages" % ROOM,
                                           json_body={})
        assert status == 200 and listing["messageIds"] == [x], listing
        status, sent_b, _ = pair.api_beta("POST", "/objects/%s/hooks/sendMessage" % ROOM,
                                          json_body={"text": "Hello from Bob"})
        assert status == 200 and sent_b["sender"] == "Bob", sent_b
        y = sent_b["messageId"]
        # A refreshes through Alpha: list grows and Y is introduced
        status, listing, _ = pair.api_alpha("POST", "/objects/%s/hooks/listMessages" % ROOM,
                                            json_body={})
        assert status == 200 and listing["messageIds"] == [x, y], listing
        status, msg_y, _ = pair.api_alpha("GET", "/objects/" + y, key=False)
        assert status == 200 and msg_y["sender"] == "Bob" and msg_y["text"] == "Hello from Bob"
        assert not object_file(pair.alpha.data_dir, y).exists()
        return {"pair": pair, "x": x, "y": y, "grant": grant_id}
    except Exception:
        pair.stop()
        raise


def test_dynamic_introduction_discovery_and_placement(tmp_path):
    result = basic_flow(tmp_path / "remote")
    pair = result["pair"]
    try:
        logs_a = pair.alpha.log_text()
        logs_b = pair.beta.log_text()
        assert "sym inbound" in logs_b and "v2" in logs_b
        assert "sym outbound" in logs_a and "v2" in logs_a
        assert "Hello from Alice" not in logs_a and "Hello from Alice" not in logs_b
        assert pair.secret_alpha_to_beta not in logs_a + logs_b
    finally:
        pair.stop()


def test_local_placement_same_client_calls(tmp_path):
    pair = DynPair(tmp_path)
    try:
        ss.provision(pair.api_alpha, A_MAILBOX, mailbox_entity(A_MAILBOX, "Alice"))
        mb = mailbox_entity(A_MAILBOX, "Alice")
        mb["rooms"] = [LOCAL_ROOM]
        pair.api_alpha("PUT", "/objects/" + A_MAILBOX, json_body=mb)
        ss.provision(pair.api_alpha, LOCAL_ROOM, room_entity(LOCAL_ROOM, "Local lab"))
        # identical client API calls as the remote flow
        status, room, _ = pair.api_alpha("GET", "/objects/" + LOCAL_ROOM, key=False)
        assert status == 200 and room["title"] == "Local lab"
        status, sent, _ = pair.api_alpha("POST", "/objects/%s/hooks/sendMessage" % LOCAL_ROOM,
                                         json_body={"text": "Hello local"})
        assert status == 200 and sent["sender"] == "Alice", sent
        mid = sent["messageId"]
        status, msg, _ = pair.api_alpha("GET", "/objects/" + mid, key=False)
        assert status == 200 and msg["text"] == "Hello local" and msg["sender"] == "Alice"
        status, listing, _ = pair.api_alpha("POST", "/objects/%s/hooks/listMessages" % LOCAL_ROOM,
                                            json_body={})
        assert status == 200 and listing["messageIds"] == [mid]
        assert "sym inbound" not in pair.alpha.log_text()
    finally:
        pair.stop()


def test_restart_and_revocation(tmp_path):
    result = basic_flow(tmp_path)
    pair = result["pair"]
    try:
        pair.restart()
        status, room, _ = pair.api_alpha("GET", "/objects/" + ROOM, key=False)
        assert status == 200, room
        status, sent, _ = pair.api_alpha("POST", "/objects/%s/hooks/sendMessage" % ROOM,
                                         json_body={"text": "After restart"})
        assert status == 200, sent
        z = sent["messageId"]
        status, msg, _ = pair.api_alpha("GET", "/objects/" + z, key=False)
        assert status == 200 and msg["text"] == "After restart"
        # revoke Alice's room membership on the authority
        patch = [{"op": "replace", "path": "/participants", "value": ["Bob"]}]
        status, room_b, _ = pair.api_beta("PATCH", "/objects/" + ROOM, json_body=patch,
                                          content_type="application/json-patch+json")
        assert status == 200, room_b
        status, refusal, _ = pair.api_alpha("GET", "/objects/" + ROOM, key=False)
        assert status == 403, refusal
        status, refusal, _ = pair.api_alpha(
            "POST", "/objects/%s/hooks/sendMessage" % ROOM, json_body={"text": "blocked"})
        assert status == 403, refusal
        status, refusal, _ = pair.api_alpha("GET", "/objects/" + z, key=False)
        assert status == 403, refusal
        # Bob continues locally
        status, listing, _ = pair.api_beta("POST", "/objects/%s/hooks/listMessages" % ROOM,
                                           json_body={})
        assert status == 200 and z in listing["messageIds"]
    finally:
        pair.stop()


def _intro_record(pair, entity_id, scope_id, grant_id=None, kind="room-invitation",
                  operations=None, hooks=None, expires_at=None):
    from datetime import datetime, timedelta, timezone
    if operations is None:
        operations = ["get", "invoke"] if kind == "room-invitation" else ["get"]
    if hooks is None:
        hooks = ["listMessages", "sendMessage"] if kind == "room-invitation" else []
    if expires_at is None:
        expires_at = (datetime.now(timezone.utc) + timedelta(seconds=600)).isoformat().replace("+00:00", "Z")
    return {"kind": kind, "entityId": entity_id, "authorityId": pair.beta_id,
            "grantId": grant_id or str(uuid.uuid4()), "scopeId": scope_id,
            "operations": operations, "hooks": hooks, "expiresAt": expires_at}


def _send_intro(pair, introductions, *, from_id=None, to_id=None, auth=None):
    env = {"protocol": "sym/2", "requestId": str(uuid.uuid4()),
           "from": from_id or pair.beta_id, "to": to_id or pair.alpha_id,
           "introductions": introductions}
    headers = auth if auth is not None else {"Authorization": "Bearer " + pair.secret_beta_to_alpha}
    return ss.http(pair.alpha.base, "POST", "/sym/v2/introductions",
                   json_body=env, headers=headers)


def test_duplicate_and_inconsistent_introduction_replay(tmp_path):
    pair = DynPair(tmp_path)
    try:
        provision_dyn(pair)
        gid = str(uuid.uuid4())
        status, body, _ = invite(pair, grant_id=gid)
        assert status == 200 and body["grantId"] == gid, body
        status2, body2, _ = invite(pair, grant_id=gid)
        assert status2 == 200 and body2["grantId"] == gid, body2
        record = _intro_record(pair, ROOM, ROOM, grant_id=gid,
                               operations=body["operations"], hooks=body["hooks"],
                               expires_at=body["expiresAt"])
        status, resp, _ = _send_intro(pair, [record])
        assert status == 200 and resp["results"][0]["accepted"] is True, resp
        # same grant id with different content is rejected and nothing changes
        bad = dict(record)
        bad["expiresAt"] = "2099-01-01T00:00:00Z"
        status, resp, _ = _send_intro(pair, [bad])
        assert status == 409 and resp["results"][0]["accepted"] is False, resp
        assert resp["results"][0]["code"] == "SYM_INTRODUCTION_REJECTED"
        state = read_state(pair.alpha.data_dir)
        assert set(state["routes"]) == {ROOM}
        assert state["grants"][gid]["state"] == "active"
    finally:
        pair.stop()


def test_forged_peer_injected_endpoint_and_conflicts(tmp_path):
    pair = DynPair(tmp_path)
    try:
        provision_dyn(pair)
        good = _intro_record(pair, ROOM, ROOM)
        status, _, _ = _send_intro(pair, [good], auth={})
        assert status == 401
        status, _, _ = _send_intro(pair, [good], auth={"Authorization": "Bearer wrong"})
        assert status == 401
        status, _, _ = _send_intro(pair, [good], from_id=str(uuid.uuid4()))
        assert status == 400
        status, _, _ = _send_intro(pair, [good], to_id=str(uuid.uuid4()))
        assert status == 400
        # third-party authority claim
        third = _intro_record(pair, ROOM, ROOM)
        third["authorityId"] = str(uuid.uuid4())
        status, resp, _ = _send_intro(pair, [third])
        assert status == 409 and resp["results"][0]["accepted"] is False
        # injected endpoint field
        injected = _intro_record(pair, ROOM, ROOM)
        injected["endpoint"] = "http://127.0.0.1:1"
        status, resp, _ = _send_intro(pair, [injected])
        assert status == 409 and resp["results"][0]["accepted"] is False
        # local object with that exact ID conflicts
        local_id = "urn:uuid:99990000-0000-4000-8000-000000000009"
        ss.provision(pair.api_alpha, local_id, {"@context": MESSAGE_CONTEXT, "@type": "Note",
                                                "@id": local_id, "title": "local"})
        conflict = _intro_record(pair, local_id, local_id)
        status, resp, _ = _send_intro(pair, [conflict])
        assert status == 409 and resp["results"][0]["accepted"] is False
        # message introduction for a room scope that was never admitted
        orphan = _intro_record(pair, str(uuid.uuid4()), str(uuid.uuid4()), kind="room-message")
        status, resp, _ = _send_intro(pair, [orphan])
        assert status == 409 and resp["results"][0]["accepted"] is False
        state = read_state(pair.alpha.data_dir)
        assert state["routes"] == {} and state["grants"] == {}
        assert object_file(pair.alpha.data_dir, ROOM).exists() is False
    finally:
        pair.stop()


def test_expiry_and_revocation(tmp_path):
    pair = DynPair(tmp_path / "expiry")
    try:
        provision_dyn(pair)
        status, body, _ = invite(pair, ttl=1)
        assert status == 200, body
        time.sleep(1.4)
        status, refusal, _ = pair.api_alpha("GET", "/objects/" + ROOM, key=False)
        assert status == 403 and refusal.get("code") == "SYM_GRANT_EXPIRED", refusal
        status, listing, _ = pair.api_alpha("POST", "/objects/%s/hooks/listMessages" % ROOM,
                                            json_body={})
        assert status == 403 and listing.get("code") == "SYM_GRANT_EXPIRED", listing
    finally:
        pair.stop()

    pair = DynPair(tmp_path / "revoke")
    try:
        provision_dyn(pair)
        status, body, _ = invite(pair)
        gid = body["grantId"]
        assert status == 200
        status, revoked, _ = pair.api_beta("POST", "/sym/v2/revoke", json_body={"scopeId": ROOM})
        assert status == 200 and gid in revoked["revoked"], revoked
        status, refusal, _ = pair.api_alpha("GET", "/objects/" + ROOM, key=False)
        assert status == 403 and refusal.get("code") == "SYM_GRANT_REVOKED", refusal
    finally:
        pair.stop()

    pair = DynPair(tmp_path / "local-revoke")
    try:
        provision_dyn(pair)
        status, body, _ = invite(pair)
        gid = body["grantId"]
        assert status == 200
        status, revoked, _ = pair.api_alpha("POST", "/sym/v2/revoke", json_body={"entityId": ROOM})
        assert status == 200 and gid in revoked["revoked"], revoked
        status, refusal, _ = pair.api_alpha("GET", "/objects/" + ROOM, key=False)
        assert status == 403 and refusal.get("code") == "SYM_GRANT_REVOKED", refusal
        # a revoked grant ID cannot be revived by replay
        record = _intro_record(pair, ROOM, ROOM, grant_id=gid,
                               operations=body["operations"], hooks=body["hooks"],
                               expires_at=body["expiresAt"])
        status, resp, _ = _send_intro(pair, [record])
        assert status == 409 and resp["results"][0]["accepted"] is False
    finally:
        pair.stop()


def test_authority_unavailable_and_static_operations(tmp_path):
    result = basic_flow(tmp_path)
    pair = result["pair"]
    try:
        pair.beta.stop()
        status, body, _ = pair.api_alpha("GET", "/objects/" + ROOM, key=False)
        assert status == 503 and body.get("code") == "SYM_UNAVAILABLE", body
        pair.beta.restart(pair.env)
        status, room, _ = pair.api_alpha("GET", "/objects/" + ROOM, key=False)
        assert status == 200 and room["title"] == "SYM-02 lab"
        # dynamic grant does not permit patch
        status, body, _ = pair.api_alpha(
            "PATCH", "/objects/" + ROOM,
            json_body=[{"op": "replace", "path": "/title", "value": "hijack"}],
            content_type="application/json-patch+json")
        assert status == 403, body
        # unlisted hook
        status, body, _ = pair.api_alpha("POST", "/objects/%s/hooks/unknownHook" % ROOM,
                                         json_body={})
        assert status == 403, body
        # direct inbound v2 without a grant and outside static peer scope
        env = {"protocol": "sym/2", "requestId": str(uuid.uuid4()), "traceId": str(uuid.uuid4()),
               "from": pair.alpha_id, "to": pair.alpha_id, "target": ROOM,
               "operation": "get", "args": {}}
        # use beta as authenticated sender but claim no grant; beta's envelope targets alpha
        env["from"] = pair.beta_id
        status, body, _ = ss.http(pair.alpha.base, "POST", "/sym/v2/operations",
                                  json_body=env,
                                  headers={"Authorization": "Bearer " + pair.secret_beta_to_alpha})
        assert status == 403 and body["body"].get("code") == "SYM_FORBIDDEN", body
    finally:
        pair.stop()


def test_policy_ceilings_limits_and_failed_introduction(tmp_path):
    pair = DynPair(tmp_path / "caller", alpha_callers=["hook"])
    try:
        provision_dyn(pair)
        status, body, _ = invite(pair)
        assert status == 200, body
        status, refusal, _ = pair.api_alpha("GET", "/objects/" + ROOM, key=False)
        assert status == 403 and refusal.get("code") == "SYM_FORBIDDEN", refusal
    finally:
        pair.stop()

    pair = DynPair(tmp_path / "narrow", alpha_admit_ops=["get"])
    try:
        provision_dyn(pair)
        status, body, _ = invite(pair)
        assert status == 409 and body.get("code") == "SYM_INTRODUCTION_REJECTED", body
        assert read_state(pair.alpha.data_dir)["routes"] == {}
    finally:
        pair.stop()

    pair = DynPair(tmp_path / "routes", limits={"maxRoutes": 1})
    try:
        provision_dyn(pair)
        status, body, _ = invite(pair)
        assert status == 200, body
        status, sent, _ = pair.api_alpha("POST", "/objects/%s/hooks/sendMessage" % ROOM,
                                         json_body={"text": "mutation succeeded"})
        assert status == 200, sent
        assert sent.get("_symIntroductionFailure", {}).get("code") == "SYM_INTRODUCTION_REJECTED", sent
        assert "messageId" in sent
        # the message exists on the authority but is not resolvable through Alpha
        assert object_file(pair.beta.data_dir, sent["messageId"]).exists()
        status, refusal, _ = pair.api_alpha("GET", "/objects/" + sent["messageId"], key=False)
        assert status == 404, refusal
    finally:
        pair.stop()

    pair = DynPair(tmp_path / "lifetime", limits={"maxGrantLifetimeSeconds": 10})
    try:
        provision_dyn(pair)
        status, body, _ = invite(pair, ttl=11)
        assert status == 400, body
        status, body, _ = invite(pair, ttl=5)
        assert status == 200, body
    finally:
        pair.stop()


def test_unrelated_message_never_introduced_and_sender_is_derived(tmp_path):
    pair = DynPair(tmp_path)
    try:
        provision_dyn(pair)
        other_room = "urn:uuid:eeee0000-0000-4000-8000-000000000005"
        ss.provision(pair.api_beta, other_room, room_entity(other_room, "Other"))
        rogue = "urn:uuid:ffff0000-0000-4000-8000-000000000006"
        ss.provision(pair.api_beta, rogue, {
            "@context": MESSAGE_CONTEXT, "@type": "Message", "@id": rogue,
            "room": other_room, "sender": "Bob", "text": "not in this room",
            "sentAt": "2026-12-20T12:00:00Z"})
        patch = [{"op": "add", "path": "/messages", "value": [rogue]}]
        status, _, _ = pair.api_beta("PATCH", "/objects/" + ROOM, json_body=patch,
                                     content_type="application/json-patch+json")
        assert status == 200
        status, body, _ = invite(pair)
        assert status == 200, body
        status, listing, _ = pair.api_alpha("POST", "/objects/%s/hooks/listMessages" % ROOM,
                                            json_body={})
        assert status == 200 and listing["messageIds"] == [], listing
        state = read_state(pair.alpha.data_dir)
        assert rogue not in state["routes"]
        # sender is derived; caller-supplied sender is rejected and X-Actor changes nothing
        status, refusal, _ = pair.api_alpha(
            "POST", "/objects/%s/hooks/sendMessage" % ROOM,
            json_body={"text": "hi", "sender": "Bob"})
        assert status == 400, refusal
        status, sent, _ = pair.api_alpha(
            "POST", "/objects/%s/hooks/sendMessage" % ROOM,
            json_body={"text": "spoof check"}, headers={"X-Actor": "Bob"})
        assert status == 200 and sent["sender"] == "Alice", sent
        status, sent_b, _ = pair.api_beta(
            "POST", "/objects/%s/hooks/sendMessage" % ROOM,
            json_body={"text": "local spoof"}, headers={"X-Actor": "Alice"})
        assert status == 200 and sent_b["sender"] == "Bob", sent_b
    finally:
        pair.stop()


def test_unknown_ids_object_data_and_unsupported_writes(tmp_path):
    pair = DynPair(tmp_path)
    try:
        provision_dyn(pair)
        # T02: unknown exact id before any introduction
        unknown = "urn:uuid:12121212-1212-4121-8121-121212121212"
        status, body, _ = pair.api_alpha("GET", "/objects/" + unknown, key=False)
        assert status == 404 and not object_file(pair.alpha.data_dir, unknown).exists()
        assert read_state(pair.alpha.data_dir)["routes"] == {}
        # T10: entity fields that look like routing instructions create nothing
        carrier = "urn:uuid:13131313-1313-4131-8131-131313131313"
        ss.provision(pair.api_alpha, carrier, {
            "@context": MESSAGE_CONTEXT, "@type": "Note", "@id": carrier,
            "routes": {ROOM: pair.beta_id}, "sym": {"route": pair.beta_id},
            "endpoint": "http://127.0.0.1:1", "peer": pair.beta_id})
        assert read_state(pair.alpha.data_dir)["routes"] == {}
        status, body, _ = pair.api_alpha("GET", "/objects/" + ROOM, key=False)
        assert status == 404
        # T03: introduction still required; then T22 unsupported remote writes fail
        status, body, _ = invite(pair)
        assert status == 200, body
        status, room, _ = pair.api_alpha("GET", "/objects/" + ROOM, key=False)
        assert status == 200
        status, body, _ = pair.api_alpha(
            "PUT", "/objects/" + ROOM,
            json_body={"@context": MESSAGE_CONTEXT, "@type": "MessageRoom",
                       "@id": ROOM, "title": "shadow"})
        assert status == 400 and body.get("code") == "SYM_UNSUPPORTED", body
        assert not object_file(pair.alpha.data_dir, ROOM).exists()
        status, body, _ = pair.api_alpha("DELETE", "/objects/" + ROOM)
        assert status == 400 and body.get("code") == "SYM_UNSUPPORTED", body
        # remote object absent at the authority: remote 404, route retained, no shadow
        status, sent, _ = pair.api_alpha("POST", "/objects/%s/hooks/sendMessage" % ROOM,
                                         json_body={"text": "to be removed"})
        assert status == 200, sent
        mid = sent["messageId"]
        status, _, _ = pair.api_beta("DELETE", "/objects/" + mid)
        assert status == 200
        status, body, _ = pair.api_alpha("GET", "/objects/" + mid, key=False)
        assert status == 404
        state = read_state(pair.alpha.data_dir)
        assert mid in state["routes"] and not object_file(pair.alpha.data_dir, mid).exists()
    finally:
        pair.stop()


def test_max_introductions_per_request_and_hook_ceiling(tmp_path):
    pair = DynPair(tmp_path / "batch", limits={"maxIntroductionsPerRequest": 1})
    try:
        status, body, _ = _send_intro(pair, [
            _intro_record(pair, ROOM, ROOM),
            _intro_record(pair, "urn:uuid:14141414-1414-4141-8141-141414141414",
                          "urn:uuid:14141414-1414-4141-8141-141414141414"),
        ])
        assert status == 400 and body["results"][0]["accepted"] is False, body
        assert read_state(pair.alpha.data_dir)["routes"] == {}
    finally:
        pair.stop()

    pair = DynPair(tmp_path / "hooks", alpha_admit_hooks=["sendMessage"])
    try:
        provision_dyn(pair)
        status, body, _ = invite(pair)
        assert status == 409 and body.get("code") == "SYM_INTRODUCTION_REJECTED", body
        assert read_state(pair.alpha.data_dir)["routes"] == {}
    finally:
        pair.stop()


def test_static_route_is_not_replaced_or_broadened(tmp_path):
    pair = DynPair(tmp_path / "static")
    try:
        provision_dyn(pair)
        # Add a static SYM-01 route for ROOM on Alpha, then restart Alpha.
        pair.alpha.stop()
        import json as _json
        cfg_path = pathlib.Path(pair.base_dir) / "alpha" / "config.json"
        cfg = _json.loads(cfg_path.read_text())
        cfg["sym"]["routes"][ROOM] = pair.beta_id
        cfg_path.write_text(_json.dumps(cfg))
        pair.alpha.restart(pair.env)
        status, body, _ = invite(pair)
        assert status == 409 and body.get("code") == "SYM_INTRODUCTION_REJECTED", body
        assert read_state(pair.alpha.data_dir)["routes"] == {}
    finally:
        pair.stop()
