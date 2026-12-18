"""SYM-01 two-server integration tests: real Morpheus processes on loopback."""
import json
import pathlib
import re
import urllib.parse

import pytest

import sym_support as ss

JP = "application/json-patch+json"


def api_for(pair, srv):
    def call(method, path, json_body=None, headers=None, content_type=None):
        return pair.api(srv, method, path, json_body=json_body, headers=headers,
                        content_type=content_type)
    return call


def norm(value):
    if isinstance(value, dict):
        return {k: norm(v) for k, v in value.items() if k != "lastModified"}
    if isinstance(value, list):
        return [norm(v) for v in value]
    return value


def object_file(data_dir, oid):
    return pathlib.Path(data_dir) / "objects" / (urllib.parse.quote(oid, safe="") + ".json")


def run_trial(tmp_path, local_mode):
    """The same client operations against a fresh pair; both objects on Alpha or P on Beta."""
    routes_alpha = {} if local_mode else None
    pair = ss.Pair(pathlib.Path(tmp_path), routes_alpha=routes_alpha)
    try:
        alpha_api = api_for(pair, pair.alpha)
        beta_api = api_for(pair, pair.beta)
        ss.provision(alpha_api, ss.S_ID, ss.shipment_object())
        p_fixture = ss.packaging_object(acl={
            "read": ["owner", "hook", "sym:alpha"],
            "write": ["owner", "hook", "sym:alpha"],
        })
        if local_mode:
            ss.provision(alpha_api, ss.P_ID, p_fixture)
        else:
            ss.provision(beta_api, ss.P_ID, p_fixture)
        authority_api = alpha_api if local_mode else beta_api

        out = {}
        actor = {"X-Actor": "owner"}
        # 1. client reads P through Alpha
        status, public_p, _ = pair.client("GET", "/objects/" + ss.P_ID, headers=actor)
        assert status == 200
        assert "_private" not in public_p
        out["read"] = norm(public_p)

        # 2. client PATCHes an agreed public field through Alpha
        patch = [{"op": "test", "path": "/version", "value": 1},
                 {"op": "replace", "path": "/description", "value": "Reviewed by owner"}]
        status, patched, _ = pair.client("PATCH", "/objects/" + ss.P_ID, json_body=patch,
                                         headers={"X-API-Key": ss.TEST_KEY, "X-Actor": "owner"},
                                         content_type=JP)
        assert status == 200, patched
        assert patched["version"] == 2
        out["patched"] = norm(patched)

        # private hooks and unrelated fields survive the public patch
        full = authority_api("GET", "/objects/%s?full=1" % ss.P_ID)[1]
        assert full["_private"]["owner"] == "alice"
        assert full["_private"]["hooks"]["receiveDelay"]["code"] == ss.P_HOOK
        assert full["_private"]["acl"]["write"] == ["owner", "hook", "sym:alpha"]
        assert full["extra"] == {"keep": True}
        assert full["thresholdMinutes"] == 60 and full["version"] == 2

        # 3/4. invoke S.flightDelay below threshold through Alpha
        status, res30, _ = pair.client("POST", "/objects/%s/hooks/flightDelay" % ss.S_ID,
                                       json_body={"minutes": 30},
                                       headers={"X-API-Key": ss.TEST_KEY})
        assert status == 200, res30
        out["invoke30"] = res30
        assert res30["packaging"]["lastDelayMinutes"] == 30
        assert res30["packaging"]["handlingRequested"] is False

        status, p30, _ = pair.client("GET", "/objects/" + ss.P_ID, headers=actor)
        assert status == 200
        assert p30["lastDelayMinutes"] == 30 and p30["handlingRequested"] is False
        assert p30["description"] == "Reviewed by owner" and p30["version"] == 2
        assert p30["executions"] == 1

        # 5. above threshold
        status, res90, _ = pair.client("POST", "/objects/%s/hooks/flightDelay" % ss.S_ID,
                                       json_body={"minutes": 90},
                                       headers={"X-API-Key": ss.TEST_KEY})
        assert status == 200, res90
        out["invoke90"] = res90
        assert res90["packaging"]["lastDelayMinutes"] == 90
        assert res90["packaging"]["handlingRequested"] is True

        status, p90, _ = pair.client("GET", "/objects/" + ss.P_ID, headers=actor)
        assert status == 200
        assert p90["lastDelayMinutes"] == 90 and p90["handlingRequested"] is True
        assert p90["executions"] == 2
        out["finalP"] = norm(p90)

        status, s_final, _ = pair.client("GET", "/objects/" + ss.S_ID)
        assert status == 200
        assert s_final["lastFlightDelay"] == 90
        out["finalS"] = norm(s_final)

        # placement: P lives on exactly one host
        out["p_on_alpha"] = object_file(pair.alpha.data_dir, ss.P_ID).exists()
        out["p_on_beta"] = object_file(pair.beta.data_dir, ss.P_ID).exists()
        out["s_on_alpha"] = object_file(pair.alpha.data_dir, ss.S_ID).exists()
        if local_mode:
            assert out["p_on_alpha"] and not out["p_on_beta"]
        else:
            assert out["p_on_beta"] and not out["p_on_alpha"]
        assert out["s_on_alpha"]

        out["alpha_log"] = pair.alpha.log_text()
        out["beta_log"] = pair.beta.log_text()
        out["full_private"] = full["_private"]["owner"]
        return out
    finally:
        pair.stop()


def test_local_and_remote_trials_match(tmp_path):
    local = run_trial(tmp_path / "local", local_mode=True)
    remote = run_trial(tmp_path / "remote", local_mode=False)

    # the same client operations produce the same normalized results and state
    for key in ("read", "patched", "invoke30", "invoke90", "finalP", "finalS"):
        assert local[key] == remote[key], key

    # local run: no SYM exchange at all
    assert "morpheus.sym" not in local["alpha_log"]

    # remote run: one SYM exchange per remote operation, correlated by trace and request id
    remote_alpha = remote["alpha_log"]
    remote_beta = remote["beta_log"]
    assert "sym outbound" in remote_alpha and "sym inbound" in remote_beta
    alpha_traces = set(re.findall(r"trace=([0-9a-f-]+)", remote_alpha))
    beta_traces = set(re.findall(r"trace=([0-9a-f-]+)", remote_beta))
    assert alpha_traces and beta_traces and (alpha_traces & beta_traces)
    alpha_requests = set(re.findall(r"request=([0-9a-f-]+)", remote_alpha))
    beta_requests = set(re.findall(r"request=([0-9a-f-]+)", remote_beta))
    assert alpha_requests == beta_requests
    assert "target=" + ss.P_ID in remote_alpha and "target=" + ss.P_ID in remote_beta


def _remote_pair_for_guards(tmp_path):
    pair = ss.Pair(pathlib.Path(tmp_path))
    alpha_api = api_for(pair, pair.alpha)
    beta_api = api_for(pair, pair.beta)
    ss.provision(alpha_api, ss.S_ID, ss.shipment_object())
    ss.provision(beta_api, ss.P_ID, ss.packaging_object())
    return pair, alpha_api, beta_api


def test_remote_errors_guards_and_nested_forwarding(tmp_path):
    pair, alpha_api, beta_api = _remote_pair_for_guards(tmp_path)
    try:
        q_obj = {
            "@context": "urn:example:sym:1", "@type": "Packaging", "@id": ss.Q_ID,
            "title": "restricted", "description": "do not touch", "versionSeed": 1,
            "_private": {"acl": {"read": ["owner"], "write": ["owner"]},
                         "secret": "private-value"},
        }
        ss.provision(beta_api, ss.Q_ID, q_obj)
        r_obj = {
            "@context": "urn:example:sym:1", "@type": "Relay", "@id": ss.R_ID,
            "title": "relay",
            "_private": {"hooks": {"forward": {"language": "python", "code": ss.P_FORWARD}}},
        }
        ss.provision(beta_api, ss.R_ID, r_obj)

        # T08: unknown exact target without a route -> normal 404, no shadow object
        status, body, _ = pair.client("GET", "/objects/" + ss.NO_ROUTE_ID)
        assert status == 404
        assert not object_file(pair.alpha.data_dir, ss.NO_ROUTE_ID).exists()

        # T08: known route, target absent on the authority -> remote 404; route retained
        for _ in range(2):
            status, body, _ = pair.client("GET", "/objects/" + ss.MISSING_ID)
            assert status == 404
        assert not object_file(pair.alpha.data_dir, ss.MISSING_ID).exists()
        assert not object_file(pair.beta.data_dir, ss.MISSING_ID).exists()

        # remote full view rejected without private data
        status, body, _ = pair.client("GET", "/objects/%s?full=1" % ss.P_ID,
                                      headers={"X-API-Key": ss.TEST_KEY})
        assert status == 400 and body.get("code") == "SYM_UNSUPPORTED"
        assert "_private" not in json.dumps(body)

        # remote PUT unsupported: no local copy is created
        status, body, _ = pair.client("PUT", "/objects/" + ss.R_ID,
                                      json_body={"@context": "x", "@type": "Thing"},
                                      headers={"X-API-Key": ss.TEST_KEY})
        assert status == 400 and body.get("code") == "SYM_UNSUPPORTED"
        assert not object_file(pair.alpha.data_dir, ss.R_ID).exists()

        # Private-state governance: a peer that may patch public data cannot touch
        # _private, ACLs or executable hooks without explicit private authority.
        before_full = beta_api("GET", "/objects/%s?full=1" % ss.P_ID)[1]
        for private_patch in (
            [{"op": "replace", "path": "/_private/owner", "value": "mallory"}],
            [{"op": "add", "path": "/_private/acl/write/-", "value": "mallory"}],
            [{"op": "replace", "path": "/_private/hooks/receiveDelay/code",
              "value": "def run(obj, params, save, load, delete):\n    return {}\n"}],
            [{"op": "test", "path": "/_private/owner", "value": "alice"}],
            [{"op": "add", "path": "/_private/newHole", "value": True}],
        ):
            status, body, _ = pair.client(
                "PATCH", "/objects/" + ss.P_ID, json_body=private_patch,
                headers={"X-API-Key": ss.TEST_KEY, "X-Actor": "owner"}, content_type=JP)
            assert status == 403 and body.get("code") == "PATCH_PRIVATE_FORBIDDEN", (status, body)
        after_full = beta_api("GET", "/objects/%s?full=1" % ss.P_ID)[1]
        assert after_full == before_full

        # T11/T12: ACL refuses the peer principal; an X-Actor claim changes nothing
        status, body, _ = pair.client("GET", "/objects/" + ss.Q_ID)
        assert status == 403
        status, body, _ = pair.client("GET", "/objects/" + ss.Q_ID,
                                      headers={"X-Actor": "owner"})
        assert status == 403
        status, body, _ = pair.client(
            "PATCH", "/objects/" + ss.Q_ID,
            json_body=[{"op": "replace", "path": "/description", "value": "diverted"}],
            headers={"X-API-Key": ss.TEST_KEY, "X-Actor": "owner"}, content_type=JP)
        assert status == 403
        q_full = beta_api("GET", "/objects/%s?full=1" % ss.Q_ID)[1]
        assert q_full["description"] == "do not touch" and q_full["version"] == 1

        # direct peer calls: invalid credential, wrong sender/recipient, malformed, policy scope
        def envelop(**over):
            e = {"protocol": "sym/1", "requestId": "11111111-1111-4111-8111-111111111111",
                 "traceId": "22222222-2222-4222-8222-222222222222",
                 "from": pair.alpha_id, "to": pair.beta_id,
                 "target": ss.P_ID, "operation": "get", "args": {}}
            e.update(over)
            return e

        status, body, _ = ss.http(pair.beta.base, "POST", "/sym/v1/operations",
                                  json_body=envelop(), headers={})
        assert status == 401
        status, body, _ = ss.http(pair.beta.base, "POST", "/sym/v1/operations",
                                  json_body=envelop(),
                                  headers={"Authorization": "Bearer wrong"})
        assert status == 401
        auth = {"Authorization": "Bearer " + pair.secret_alpha_to_beta}
        status, body, _ = ss.http(pair.beta.base, "POST", "/sym/v1/operations",
                                  json_body=envelop(to="33333333-3333-4333-8333-333333333333"),
                                  headers=auth)
        assert status == 400
        status, body, _ = ss.http(pair.beta.base, "POST", "/sym/v1/operations",
                                  json_body=envelop(**{"from": "44444444-4444-4444-8444-444444444444"}),
                                  headers=auth)
        assert status == 400
        status, body, _ = ss.http(pair.beta.base, "POST", "/sym/v1/operations",
                                  json_body=envelop(operation="delete"), headers=auth)
        assert status == 405
        # peer scope: operation target and hook names must be approved
        status, body, _ = ss.http(pair.beta.base, "POST", "/sym/v1/operations",
                                  json_body=envelop(operation="invoke",
                                                    args={"hook": "unlisted", "params": {}}),
                                  headers=auth)
        assert status == 403
        reply = body
        assert reply.get("status") == 403 and reply["body"].get("code") == "SYM_FORBIDDEN"
        status, body, _ = ss.http(pair.beta.base, "POST", "/sym/v1/operations",
                                  json_body=envelop(target=ss.S_ID), headers=auth)
        assert status == 403
        p_full = beta_api("GET", "/objects/%s?full=1" % ss.P_ID)[1]
        assert p_full["version"] == 1

        # T14: a hook invoked by an inbound peer request cannot forward remotely again
        status, body, _ = pair.client(
            "POST", "/objects/%s/hooks/forward" % ss.R_ID,
            json_body={"target": ss.S_ID}, headers={"X-API-Key": ss.TEST_KEY})
        assert status == 400
        assert "nested remote forwarding" in json.dumps(body) or "SYM_UNSUPPORTED" in json.dumps(body)
        # Beta did not make a nested request to Alpha (Alpha never saw an inbound SYM call)
        assert "sym inbound" not in pair.alpha.log_text()

        # T15: correlated logs without payload, private data or secrets
        alpha_log = pair.alpha.log_text()
        beta_log = pair.beta.log_text()
        traces_a = set(re.findall(r"trace=([0-9a-f-]+)", alpha_log))
        traces_b = set(re.findall(r"trace=([0-9a-f-]+)", beta_log))
        assert traces_a and traces_b and (traces_a & traces_b)
        for text in (alpha_log, beta_log):
            assert pair.secret_alpha_to_beta not in text
            assert pair.secret_beta_to_alpha not in text
            assert "def run(" not in text
            assert "private-value" not in text
            assert "handlingRequested" not in text
    finally:
        pair.stop()


def test_peer_unavailable_and_restart_persistence(tmp_path):
    pair, alpha_api, beta_api = _remote_pair_for_guards(tmp_path)
    try:
        status, p, _ = pair.client("GET", "/objects/" + ss.P_ID)
        assert status == 200 and p["version"] == 1

        pair.beta.stop()
        status, body, _ = pair.client("GET", "/objects/" + ss.P_ID)
        assert status == 503 and body.get("code") == "SYM_UNAVAILABLE"
        status, body, _ = pair.client(
            "PATCH", "/objects/" + ss.P_ID,
            json_body=[{"op": "replace", "path": "/description", "value": "while down"}],
            headers={"X-API-Key": ss.TEST_KEY}, content_type=JP)
        assert status == 503 and body.get("code") == "SYM_UNAVAILABLE"
        assert body.get("effect") == "none"
        assert not object_file(pair.alpha.data_dir, ss.P_ID).exists()

        # restart Beta: same data, identity and route still work
        pair.beta.restart(pair.env)
        status, p, _ = pair.client("GET", "/objects/" + ss.P_ID)
        assert status == 200 and p["version"] == 1 and p["description"] == "Initial packaging"

        # T02: restart Alpha; Alpha's server id and routes persist (Beta still accepts it)
        pair.alpha.restart(pair.env)
        status, p, _ = pair.client("GET", "/objects/" + ss.P_ID)
        assert status == 200
        inbound = [line for line in pair.beta.log_text().splitlines() if "sym inbound" in line]
        assert inbound and ("from=" + pair.alpha_id) in inbound[-1]
        assert ("to=" + pair.beta_id) in inbound[-1]
    finally:
        pair.stop()
