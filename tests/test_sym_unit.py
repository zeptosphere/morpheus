"""Unit and in-process tests for SYM-01 configuration, envelopes, policy and guards."""
import json
import os
import shutil
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.api import create_app
from app.config import Config
from app.sym.errors import SymConfigError, SymError
from app.sym.service import SymService

JP = "application/json-patch+json"
KEY = {"X-API-Key": "dev-key-123"}


def _env(**extra):
    env = {
        "OUT_SECRET": "o" * 40,
        "IN_SECRET": "i" * 40,
    }
    env.update(extra)
    return env


def _base_conf(server_id=None, peer_id=None, endpoint="http://127.0.0.1:5999", **overrides):
    server_id = server_id or str(uuid.uuid4())
    peer_id = peer_id or str(uuid.uuid4())
    peer = {
        "endpoint": endpoint,
        "credentialRef": "OUT_SECRET",
        "inboundCredentialRef": "IN_SECRET",
        "principal": "sym:peer",
        "inbound": {"targets": ["urn:uuid:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"],
                    "operations": ["get", "patch", "invoke"],
                    "hooks": ["ok"]},
        "outbound": {"callers": ["operator", "hook"],
                     "targets": ["urn:uuid:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"],
                     "operations": ["get", "patch", "invoke"],
                     "hooks": ["receiveDelay"]},
    }
    conf = {
        "enabled": True,
        "serverId": server_id,
        "peers": {peer_id: peer},
        "routes": {},
    }
    conf.update(overrides)
    return conf, server_id, peer_id


# ------------------------------------------------------------------ configuration

def test_sym_disabled_by_default():
    svc = SymService({})
    assert svc.enabled is False
    assert svc.server_id is None
    assert svc.authority_of("urn:uuid:11111111-1111-4111-8111-111111111111") is None
    assert svc.peer("00000000-0000-4000-8000-000000000000") is None
    assert svc.authenticate_inbound("Bearer anything") is None


def test_sym_config_validation():
    with pytest.raises(SymConfigError):
        SymService({"enabled": "yes"})
    with pytest.raises(SymConfigError):
        SymService({"enabled": True})                      # missing serverId
    conf, _, peer_id = _base_conf()
    with pytest.raises(SymConfigError):
        SymService({"enabled": True, "serverId": "not-a-uuid"})
    # plain HTTP outside loopback is refused
    conf, _, _ = _base_conf(endpoint="http://example.org:5010")
    with pytest.raises(SymConfigError):
        SymService(conf, environ=_env())
    # https outside loopback is allowed
    conf, _, _ = _base_conf(endpoint="https://example.org:5010")
    svc = SymService(conf, environ=_env())
    assert svc.enabled
    # missing credential env variable
    conf, _, _ = _base_conf()
    with pytest.raises(SymConfigError):
        SymService(conf, environ={"OUT_SECRET": "o" * 40})
    # duplicate secrets across directions are rejected
    conf, _, _ = _base_conf()
    with pytest.raises(SymConfigError):
        SymService(conf, environ={"OUT_SECRET": "x" * 40, "IN_SECRET": "x" * 40})
    # route keys must be exact entity IDs
    conf, _, _ = _base_conf()
    conf["routes"] = {"slug/only": peer_id}
    with pytest.raises(SymConfigError):
        SymService(conf, environ=_env())
    # unknown keys are rejected
    conf, _, _ = _base_conf()
    conf["extra"] = 1
    with pytest.raises(SymConfigError):
        SymService(conf, environ=_env())


def test_envelope_shape_validation_and_policy():
    conf, server_id, peer_id = _base_conf()
    svc = SymService(conf, environ=_env())
    peer = svc.peer(peer_id)
    assert peer is not None
    target = "urn:uuid:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    assert peer.allows_inbound(target, "get")
    assert peer.allows_inbound(target, "invoke", "ok")
    assert not peer.allows_inbound(target, "invoke", "other")
    assert peer.allows_inbound(target, "patch")                   # patch is in operations
    assert not peer.allows_inbound("urn:uuid:12345678-1234-4123-8123-123456789012", "get")
    assert peer.allows_outbound("operator", "urn:uuid:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "invoke", "receiveDelay")
    assert not peer.allows_outbound("stranger", "urn:uuid:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "invoke", "receiveDelay")
    assert not peer.allows_outbound("operator", "urn:uuid:bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb", "invoke", "other")

    valid = svc.build_envelope(peer_id, target, "invoke", {"hook": "ok", "params": {"a": 1}})
    assert svc.parse_envelope(valid)["target"] == target

    def bad(**changes):
        env = dict(valid)
        env.update(changes)
        with pytest.raises(SymError) as exc:
            svc.parse_envelope(env)
        return exc.value

    assert bad(protocol="sym/2").status == 400
    assert bad(requestId="not-a-uuid").status == 400
    assert bad(to="not-a-uuid").status == 400
    assert bad(operation="delete").status == 405
    assert bad(args={"hook": "ok"}).status == 400          # params must be an object? missing ok; wait
    assert bad(args={"hook": "ok", "params": []}).status == 400
    assert bad(args={"hook": "", "params": {}}).status == 400
    assert bad(args={"hook": "ok", "params": {}, "extra": 1}).status == 400
    assert bad(operation="get", args={"x": 1}).status == 400
    assert bad(operation="patch", args={"patch": "no"}).status == 400
    assert bad(extra=1).status == 400


# ------------------------------------------------------------------ transport edge cases

class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        self.server.hits += 1
        mode = self.server.mode
        if mode == "sleep":
            time.sleep(0.4)
            return
        if mode == "malformed":
            body = b"not-json"
            self.send_response(200)
        elif mode == "mismatch":
            body = json.dumps({"protocol": "sym/1", "requestId": "wrong",
                               "status": 200, "body": {}}).encode()
            self.send_response(200)
        elif mode == "redirect":
            self.send_response(302)
            self.send_header("Location", "http://127.0.0.1:%d/other" % self.server.server_address[1])
            body = b""
        else:
            body = b"{}"
            self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.server.hits += 1
        self.send_response(404)
        self.end_headers()


class _MalformedServer:
    def __init__(self, mode):
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.mode = mode
        self.httpd.hits = 0
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.httpd.server_address[1]

    @property
    def hits(self):
        return self.httpd.hits

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def _service_for(port, timeout=1.0):
    conf, _, peer_id = _base_conf(endpoint="http://127.0.0.1:%d" % port,
                                  timeoutSeconds=timeout)
    svc = SymService(conf, environ=_env())
    return svc, peer_id


def test_exchange_malformed_mismatch_redirect():
    for mode, expected in (("malformed", "SYM_PROTOCOL_ERROR"),
                           ("mismatch", "SYM_PROTOCOL_ERROR"),
                           ("redirect", "SYM_PROTOCOL_ERROR")):
        srv = _MalformedServer(mode)
        try:
            svc, peer_id = _service_for(srv.port)
            peer = svc.peer(peer_id)
            env = svc.build_envelope(peer_id, "urn:uuid:22222222-2222-4222-8222-222222222222",
                                     "get", {})
            with pytest.raises(SymError) as exc:
                svc.exchange(peer, env)
            assert exc.value.status == 502 and exc.value.code == expected
            assert srv.hits == 1                     # a redirect is never followed
        finally:
            srv.close()


def test_exchange_timeout_reports_unknown_effect_for_mutation():
    srv = _MalformedServer("sleep")
    try:
        svc, peer_id = _service_for(srv.port, timeout=0.1)
        peer = svc.peer(peer_id)
        env = svc.build_envelope(peer_id, "urn:uuid:22222222-2222-4222-8222-222222222222",
                                 "invoke", {"hook": "receiveDelay", "params": {}})
        with pytest.raises(SymError) as exc:
            svc.exchange(peer, env)
        assert exc.value.status == 504 and exc.value.code == "SYM_TIMEOUT"
        assert exc.value.effect == "unknown"
        env = svc.build_envelope(peer_id, "urn:uuid:22222222-2222-4222-8222-222222222222",
                                 "get", {})
        with pytest.raises(SymError) as exc:
            svc.exchange(peer, env)
        assert exc.value.status == 504 and exc.value.effect is None
    finally:
        srv.close()


# ------------------------------------------------------------------ in-process app guards

def _sym_app(tmp_path, monkeypatch, conf, password=""):
    env = _env()
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    cfg = Config()
    cfg.storage_path = str(tmp_path)
    cfg.schema_path = str(tmp_path / "schemas")
    cfg.start_background = False
    cfg.sym = conf
    cfg.auth_password = password
    app = create_app(cfg)
    app.config.update(TESTING=True)
    return app.test_client()


def test_outbound_policy_denied_before_network(tmp_path, monkeypatch):
    peer_id = str(uuid.uuid4())
    server_id = str(uuid.uuid4())
    target = "urn:uuid:cccccccc-cccc-4ccc-8ccc-cccccccccccc"
    conf, _, _ = _base_conf(server_id=server_id, peer_id=peer_id,
                            endpoint="http://127.0.0.1:5999")
    conf["routes"] = {target: peer_id}
    client = _sym_app(tmp_path, monkeypatch, conf)
    r = client.get("/objects/" + target)
    assert r.status_code == 403
    body = r.get_json()
    assert body.get("code") == "SYM_FORBIDDEN"
    # No file was created locally for the remote target.
    assert not (tmp_path / "objects" / (target.replace(":", "%3A") + ".json")).exists()


def test_route_conflict_and_remote_put_and_remote_full_view(tmp_path, monkeypatch):
    peer_id = str(uuid.uuid4())
    server_id = str(uuid.uuid4())
    local_id = "urn:uuid:dddddddd-dddd-4ddd-8ddd-dddddddddddd"
    remote_id = "urn:uuid:eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
    conf, _, _ = _base_conf(server_id=server_id, peer_id=peer_id,
                            endpoint="http://127.0.0.1:5999")
    conf["routes"] = {local_id: peer_id, remote_id: peer_id}

    # A local object that is also routed is a routing conflict (fail closed).
    objects = tmp_path / "objects"
    objects.mkdir(parents=True)
    obj = {"@context": "urn:example:1", "@type": "Thing", "@id": local_id, "title": "both"}
    fname = local_id.replace(":", "%3A") + ".json"
    (objects / fname).write_text(json.dumps(obj))
    client = _sym_app(tmp_path, monkeypatch, conf)

    r = client.get("/objects/" + local_id)
    assert r.status_code == 409 and r.get_json().get("code") == "SYM_ROUTE_CONFLICT"
    r = client.put("/objects/" + local_id, json={"@context": "x", "@type": "Thing"}, headers=KEY)
    assert r.status_code == 409 and r.get_json().get("code") == "SYM_ROUTE_CONFLICT"
    # A routed ID that is not local cannot be created locally; remote PUT is unsupported.
    r = client.put("/objects/" + remote_id, json={"@context": "x", "@type": "Thing"}, headers=KEY)
    assert r.status_code == 400 and r.get_json().get("code") == "SYM_UNSUPPORTED"
    assert not (objects / (remote_id.replace(":", "%3A") + ".json")).exists()
    # Remote full view is rejected without exposing private state.
    r = client.get("/objects/%s?full=1" % remote_id)
    assert r.status_code == 400 and r.get_json().get("code") == "SYM_UNSUPPORTED"
    r = client.delete("/objects/" + remote_id, headers=KEY)
    assert r.status_code == 400 and r.get_json().get("code") == "SYM_UNSUPPORTED"


def test_inbound_endpoint_auth_validation_policy_and_operations(tmp_path, monkeypatch):
    peer_id = str(uuid.uuid4())
    server_id = str(uuid.uuid4())
    obj_id = "urn:uuid:ffffffff-ffff-4fff-8fff-ffffffffffff"
    restricted_id = "urn:uuid:99999999-9999-4999-8999-999999999999"
    conf, _, _ = _base_conf(server_id=server_id, peer_id=peer_id)
    conf["peers"][peer_id]["inbound"] = {
        "targets": [obj_id, restricted_id],
        "operations": ["get", "patch", "invoke"],
        "hooks": ["ok"],
    }
    client = _sym_app(tmp_path, monkeypatch, conf, password="pw")

    def put_local(oid, obj):
        r = client.put("/objects/" + oid, json=obj, headers=KEY)
        assert r.status_code == 201, r.get_data(as_text=True)

    put_local(obj_id, {
        "@context": "urn:example:1", "@type": "Thing", "title": "hello",
        "_private": {"secret": "hidden",
                     "hooks": {"ok": {"language": "python",
                                      "code": "def run(obj, params, save, load, delete):\n    return {'yes': True}\n"},
                               "unlisted": {"language": "python",
                                            "code": "def run(obj, params, save, load, delete):\n    obj['ran'] = True\n    save(obj)\n    return {}\n"}}},
    })
    put_local(restricted_id, {
        "@context": "urn:example:1", "@type": "Thing", "title": "private",
        "_private": {"acl": {"read": ["owner"], "write": ["owner"]}},
    })

    def envelope(target=obj_id, operation="get", args=None, **changes):
        env = {
            "protocol": "sym/1",
            "requestId": str(uuid.uuid4()),
            "traceId": str(uuid.uuid4()),
            "from": peer_id,
            "to": server_id,
            "target": target,
            "operation": operation,
            "args": args if args is not None else {},
        }
        env.update(changes)
        return env

    def post(env, token="Bearer " + _env()["IN_SECRET"], headers=None):
        h = dict(headers or {})
        if token is not None:
            h["Authorization"] = token
        return client.post("/sym/v1/operations", data=json.dumps(env),
                           content_type="application/json", headers=h)

    # authentication
    assert post(envelope(), token=None).status_code == 401
    assert post(envelope(), token="Bearer wrong").status_code == 401

    # envelope validation
    assert post(envelope(to=str(uuid.uuid4()))).status_code == 400
    assert post(envelope(**{"from": str(uuid.uuid4())})).status_code == 400
    assert post(envelope(operation="delete")).status_code == 405

    # ordinary get: public projection only, response envelope matches request
    env = envelope()
    r = post(env)
    assert r.status_code == 200
    reply = r.get_json()
    assert reply["protocol"] == "sym/1" and reply["requestId"] == env["requestId"]
    assert reply["status"] == 200
    assert reply["body"]["title"] == "hello"
    assert "_private" not in reply["body"]

    # restricted object: ACL evaluated as the configured peer principal
    r = post(envelope(target=restricted_id))
    assert r.status_code == 403
    assert "sym:peer" in r.get_json()["body"]["msg"]

    # patch: selected field changes, private state preserved, version advances once
    r = post(envelope(operation="patch",
                      args={"patch": [{"op": "replace", "path": "/title", "value": "changed"}]}))
    assert r.status_code == 200
    assert r.get_json()["body"]["title"] == "changed"
    assert r.get_json()["body"]["version"] == 2
    full = client.get("/objects/%s?full=1" % obj_id, headers=KEY).get_json()
    assert full["_private"]["secret"] == "hidden"

    # private governance: public write authority does not grant private authority
    before_private = client.get("/objects/%s?full=1" % obj_id, headers=KEY).get_json()
    for private_patch in (
        [{"op": "replace", "path": "/_private/secret", "value": "stolen"}],
        [{"op": "replace", "path": "/_private/hooks/ok/code", "value": "x"}],
        [{"op": "add", "path": "/_private/acl", "value": {"write": ["attacker"]}}],
        [{"op": "test", "path": "/_private/secret", "value": "hidden"}],
        [{"op": "copy", "from": "/_private/secret", "path": "/publicCopy"}],
    ):
        r = post(envelope(operation="patch", args={"patch": private_patch}))
        assert r.status_code == 403, (private_patch, r.status_code, r.get_json())
        assert r.get_json()["body"]["code"] == "PATCH_PRIVATE_FORBIDDEN"
    assert client.get("/objects/%s?full=1" % obj_id, headers=KEY).get_json() == before_private

    # explicit private authority is a separate grant in _private.acl.private
    current_acl = client.get("/objects/%s?full=1" % obj_id, headers=KEY).get_json()["_private"].get("acl", {})
    new_acl = dict(current_acl)
    new_acl["private"] = ["sym:peer"]
    r = client.patch("/objects/" + obj_id,
                     data=json.dumps([{"op": "add", "path": "/_private/acl", "value": new_acl}]),
                     content_type=JP, headers=KEY)
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    r = post(envelope(operation="patch",
                      args={"patch": [{"op": "replace", "path": "/_private/secret", "value": "granted"}]}))
    assert r.status_code == 200, r.get_json()
    assert client.get("/objects/%s?full=1" % obj_id, headers=KEY).get_json()["_private"]["secret"] == "granted"
    # restore for the remaining checks
    r = client.patch("/objects/" + obj_id,
                     data=json.dumps([{"op": "replace", "path": "/_private/secret", "value": "hidden"}]),
                     content_type=JP, headers=KEY)
    assert r.status_code == 200

    # invoke an allowed hook
    r = post(envelope(operation="invoke", args={"hook": "ok", "params": {}}))
    assert r.status_code == 200 and r.get_json()["body"] == {"yes": True}

    # scope: a hook not in the peer's approved list is refused before execution
    r = post(envelope(operation="invoke", args={"hook": "unlisted", "params": {}}))
    assert r.status_code == 403 and r.get_json()["body"]["code"] == "SYM_FORBIDDEN"
    assert "ran" not in client.get("/objects/%s?full=1" % obj_id, headers=KEY).get_json()


def test_inbound_rejects_local_entity_also_routed_to_another_authority(tmp_path, monkeypatch):
    peer_id = str(uuid.uuid4())
    server_id = str(uuid.uuid4())
    target = "urn:uuid:aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    conf, _, _ = _base_conf(server_id=server_id, peer_id=peer_id)
    conf["routes"] = {target: peer_id}
    objects = tmp_path / "objects"
    objects.mkdir(parents=True)
    obj = {"@context": "urn:example:1", "@type": "Thing", "@id": target, "title": "both"}
    (objects / (target.replace(":", "%3A") + ".json")).write_text(json.dumps(obj))
    client = _sym_app(tmp_path, monkeypatch, conf)
    env = {
        "protocol": "sym/1",
        "requestId": str(uuid.uuid4()),
        "traceId": str(uuid.uuid4()),
        "from": peer_id,
        "to": server_id,
        "target": target,
        "operation": "get",
        "args": {},
    }
    r = client.post("/sym/v1/operations", data=json.dumps(env),
                    content_type="application/json",
                    headers={"Authorization": "Bearer " + _env()["IN_SECRET"]})
    assert r.status_code == 409, r.get_data(as_text=True)
    body = r.get_json()
    assert body["status"] == 409 and body["body"]["code"] == "SYM_ROUTE_CONFLICT"
