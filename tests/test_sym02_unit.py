"""Unit tests for SYM-02 configuration, sym/2 envelopes and transport guards."""
import json
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.sym.errors import SymConfigError, SymError
from app.sym.service import SymService


def _env():
    return {"OUT_SECRET": "o" * 40, "IN_SECRET": "i" * 40}


def _conf(protocol="sym/2", dynamic=True, **overrides):
    server_id = str(uuid.uuid4())
    peer_id = str(uuid.uuid4())
    conf = {
        "enabled": True,
        "serverId": server_id,
        "peers": {peer_id: {
            "endpoint": "http://127.0.0.1:5999",
            "credentialRef": "OUT_SECRET",
            "inboundCredentialRef": "IN_SECRET",
            "principal": "sym:peer",
            "protocol": protocol,
            "inbound": {"targets": [], "operations": [], "hooks": []},
            "outbound": {"callers": [], "targets": [], "operations": [], "hooks": []},
        }},
        "routes": {},
    }
    if dynamic:
        conf["dynamic"] = {
            "enabled": True,
            "limits": {"maxIntroductionsPerRequest": 5, "maxRoutes": 50,
                       "maxRoutesPerScope": 20, "maxGrantLifetimeSeconds": 600},
            "peers": {peer_id: {
                "admit": {"kinds": ["room-invitation", "room-message"],
                          "callers": ["operator"], "operations": ["get", "invoke"],
                          "hooks": ["listMessages", "sendMessage"],
                          "mailbox": "urn:uuid:aaaa0000-0000-4000-8000-000000000001"},
                "export": {"kinds": ["room-invitation", "room-message"],
                           "operations": ["get", "invoke"],
                           "hooks": ["listMessages", "sendMessage"],
                           "maxGrantLifetimeSeconds": 300},
            }},
            "messenger": {"enabled": True, "local": {"operator": "Alice"},
                          "peers": {peer_id: "Bob"}},
        }
        conf["dynamic"].update(overrides.pop("dynamic_overrides", {}))
    conf.update(overrides)
    return conf, server_id, peer_id


def test_sym02_config_validation():
    conf, _, _ = _conf()
    svc = SymService(conf, environ=_env())
    assert svc.dynamic.enabled and svc.dynamic.messenger_enabled
    peer = svc.peer(next(iter(svc.peers)))
    assert peer.supports_v2
    # earlier SYM-01 behaviour is unchanged when dynamic is absent
    conf2, _, _ = _conf(dynamic=False, protocol="sym/1")
    svc2 = SymService(conf2, environ=_env())
    assert not svc2.dynamic.enabled
    assert not svc2.peer(next(iter(svc2.peers))).supports_v2

    bad, _, _ = _conf(dynamic_overrides={"extra": 1})
    with pytest.raises(SymConfigError):
        SymService(bad, environ=_env())
    bad, _, _ = _conf(dynamic_overrides={"limits": {"maxRoutes": 0}})
    with pytest.raises(SymConfigError):
        SymService(bad, environ=_env())
    bad, _, _ = _conf(protocol="sym/1")
    with pytest.raises(SymConfigError):
        SymService(bad, environ=_env())        # dynamic policy needs sym/2
    bad, _, _ = _conf()
    bad["dynamic"]["peers"][str(uuid.uuid4())] = bad["dynamic"]["peers"].pop(
        list(bad["dynamic"]["peers"])[0])
    with pytest.raises(SymConfigError):
        SymService(bad, environ=_env())        # peer id is not configured
    bad, _, _ = _conf()
    bad["peers"][next(iter(bad["peers"]))]["protocol"] = "sym/9"
    with pytest.raises(SymConfigError):
        SymService(bad, environ=_env())
    bad, _, _ = _conf()
    bad["dynamic"]["messenger"]["local"] = {"operator": ""}
    with pytest.raises(SymConfigError):
        SymService(bad, environ=_env())


def test_sym02_envelope_shape_and_introduction_envelope():
    conf, server_id, peer_id = _conf()
    svc = SymService(conf, environ=_env())
    target = "urn:uuid:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
    grant_id = str(uuid.uuid4())
    env = svc.build_envelope_v2(peer_id, target, "get", {}, grant_id=grant_id)
    assert svc.parse_envelope_v2(env)["grantId"] == grant_id
    # sym/1 parser still rejects sym/2, and the v2 parser rejects sym/1
    with pytest.raises(SymError):
        svc.parse_envelope(env)
    v1 = svc.build_envelope(peer_id, target, "get", {})
    with pytest.raises(SymError):
        svc.parse_envelope_v2(v1)
    for changes in ({"protocol": "sym/1"}, {"grantId": "not-a-uuid"},
                    {"requestId": "x"}, {"from": "x"}, {"operation": "delete"},
                    {"args": {"x": 1}}, {"extra": 1}):
        bad = dict(env)
        bad.update(changes)
        with pytest.raises(SymError):
            svc.parse_envelope_v2(bad)
    intro = svc.build_introduction_envelope(peer_id, [])
    assert intro["to"] == peer_id and intro["protocol"] == "sym/2" and intro["from"] == server_id


class _Server(BaseHTTPRequestHandler):
    mode = "malformed"
    hits = 0

    def log_message(self, *args):
        pass

    def do_POST(self):
        type(self).hits += 1
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode() or "{}")
        if self.mode == "slow":
            time.sleep(0.4)
            return
        if self.mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:1/")
            self.end_headers()
            return
        if self.mode == "malformed":
            body = {}
        else:
            body = {"protocol": "sym/2", "requestId": payload.get("requestId"),
                    "status": 200, "body": {"ok": True}}
            if self.mode == "mismatch":
                body["requestId"] = str(uuid.uuid4())
        raw = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def _service(port, timeout=1.0):
    conf, _, peer_id = _conf()
    conf["peers"][peer_id]["endpoint"] = "http://127.0.0.1:%d" % port
    conf["timeoutSeconds"] = timeout
    return SymService(conf, environ=_env()), peer_id


def test_exchange_v2_rejects_malformed_mismatch_redirect_and_timeout():
    for mode, code in (("malformed", "SYM_PROTOCOL_ERROR"),
                       ("mismatch", "SYM_PROTOCOL_ERROR"),
                       ("redirect", "SYM_PROTOCOL_ERROR"),
                       ("slow", "SYM_TIMEOUT")):
        _Server.mode = mode
        _Server.hits = 0
        srv = ThreadingHTTPServer(("127.0.0.1", 0), _Server)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            svc, peer_id = _service(srv.server_address[1], timeout=0.1 if mode == "slow" else 1.0)
            peer = svc.peer(peer_id)
            env = svc.build_envelope_v2(peer_id, "urn:uuid:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
                                        "get", {}, grant_id=str(uuid.uuid4()))
            with pytest.raises(SymError) as exc:
                svc.exchange_v2(peer, env)
            assert exc.value.code == code, (mode, exc.value)
            if mode == "slow":
                assert exc.value.effect is None
        finally:
            srv.shutdown()
            srv.server_close()


def test_policy_wildcard_and_exact_forms():
    conf, _, peer_id = _conf()
    conf["peers"][peer_id]["inbound"].update({"targets": ["*"], "operations": ["get"]})
    conf["peers"][peer_id]["outbound"].update(
        {"targets": ["*"], "operations": ["get"], "callers": ["operator"]})
    svc = SymService(conf, environ=_env())
    peer = svc.peer(peer_id)
    assert peer.allows_inbound("urn:uuid:any", "get")
    assert peer.allows_outbound("operator", "urn:uuid:any", "get")
    bad, _, bad_peer = _conf()
    bad["peers"][bad_peer]["inbound"]["targets"] = ["*", "urn:uuid:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"]
    with pytest.raises(SymConfigError):
        SymService(bad, environ=_env())
    bad, _, bad_peer = _conf()
    bad["peers"][bad_peer]["inbound"]["targets"] = ["not-an-id"]
    with pytest.raises(SymConfigError):
        SymService(bad, environ=_env())


def test_sqlite_store_migrates_legacy_json_and_persists(tmp_path):
    from app.sym.dynamic import GrantStore
    auth = str(uuid.uuid4())
    route_id = "urn:uuid:11111111-1111-4111-8111-111111111111"
    gid = str(uuid.uuid4())
    legacy = {
        "version": 1,
        "routes": {route_id: {
            "entityId": route_id, "authorityId": auth, "source": "authenticated-introduction",
            "state": "active", "introducedAt": "2026-12-20T10:00:00Z",
            "kind": "room-invitation", "scopeId": route_id}},
        "grants": {gid: {
            "grantId": gid, "entityId": route_id, "authorityId": auth,
            "recipientServerId": str(uuid.uuid4()), "operations": ["get", "invoke"],
            "hooks": ["listMessages"], "scopeId": route_id,
            "expiresAt": "2099-01-01T00:00:00Z", "issuedAt": "2026-12-20T10:00:00Z",
            "state": "active", "kind": "room-invitation"}},
    }
    (tmp_path / "sym-02.json").write_text(json.dumps(legacy))
    store = GrantStore(str(tmp_path / "sym-02.db"))
    assert store.route(route_id)["authorityId"] == auth
    assert store.grant(gid)["operations"] == ["get", "invoke"]
    assert store.commit_batch([], [{"grantId": str(uuid.uuid4()), "entityId": route_id,
                                    "authorityId": auth, "recipientServerId": "s",
                                    "operations": ["get"], "hooks": [], "scopeId": route_id,
                                    "expiresAt": "2099-01-01T00:00:00Z", "issuedAt": "2026-12-20T10:00:00Z",
                                    "state": "active", "kind": "room-message"}])[1] == 1
    store.close()
    assert (tmp_path / "sym-02.json.migrated").exists()
    reopened = GrantStore(str(tmp_path / "sym-02.db"))
    assert reopened.route(route_id)["authorityId"] == auth
    assert len(reopened.grants_for(entityId=route_id)) == 2
    reopened.close()
