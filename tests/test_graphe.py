"""GRAPHE-01 integration tests: shipped fixtures, negative cases and acceptance G01-G14."""
import copy
import json
import logging

import pytest

from app.api import create_app
from app.config import Config

import graphe_support as gs

KEY = "dev-key-123"
HEADERS = {"X-API-Key": KEY, "X-Actor": "owner"}
OTHER_ID = gs.OTHER_ID


def _headers(actor="owner"):
    return {"X-API-Key": KEY, "X-Actor": actor}


def _app(tmp_path, graphe, sym=None):
    cfg = Config()
    cfg.storage_path = str(tmp_path)
    cfg.schema_path = str(tmp_path / "schemas")
    cfg.start_background = False
    cfg.graphe = graphe
    if sym is not None:
        cfg.sym = sym
    app = create_app(cfg)
    app.config.update(TESTING=True)
    return app.test_client()


def _put(client, oid, obj, headers=None):
    h = _headers()
    h.update(headers or {})
    r = client.put("/objects/" + oid, json=obj, headers=h)
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    return r


def _invoke(client, oid, hook, payload=None, actor="owner"):
    return client.post("/objects/%s/hooks/%s" % (oid, hook), json=payload or {},
                       headers=_headers(actor))


def _public(client, oid, actor="owner"):
    r = client.get("/objects/" + oid, headers=_headers(actor))
    assert r.status_code == 200, (r.status_code, r.get_data(as_text=True))
    return r.get_json()


def _full(client, oid, actor="owner"):
    r = client.get("/objects/%s?full=1" % oid, headers=_headers(actor))
    assert r.status_code == 200, (r.status_code, r.get_data(as_text=True))
    return r.get_json()


def _fixture(client, bindings=None, behaviours=True, p_obj=None, s_obj=None,
             handle_payload=None, fwd_payload=None):
    if behaviours:
        _put(client, gs.FWD_ID, gs.behaviour_object(
            gs.FWD_ID, "Forward flight delay", fwd_payload or gs.fwd_payload()))
        _put(client, gs.HANDLE_ID, gs.behaviour_object(
            gs.HANDLE_ID, "Handle delay", handle_payload or gs.handle_payload()))
    _put(client, gs.P_ID, p_obj or gs.packaging_object())
    _put(client, gs.S_ID, s_obj or gs.shipment_object())


def test_g01_disabled_by_default_has_no_execution_path(tmp_path):
    client = _app(tmp_path, {"enabled": False})
    _fixture(client)
    r = _invoke(client, gs.S_ID, "flightDelay", {"minutes": 90})
    assert r.status_code == 403
    body = r.get_json()
    assert body["code"] == "GRAPHE_DISABLED"
    assert _public(client, gs.P_ID)["handlingRequested"] is False
    assert _public(client, gs.P_ID)["version"] == 1


def test_g01_legacy_python_hook_still_works_when_graphe_disabled(tmp_path):
    client = _app(tmp_path, {"enabled": False})
    legacy = {"@context": gs.CONTEXT, "@type": "Thing", "@id": "urn:uuid:legacy-1",
              "value": 1,
              "_private": {"hooks": {"bump": {"language": "python",
                                              "code": "def run(obj, params, save, load, delete):\n    obj['value'] = obj['value'] + 1\n    save(obj)\n    return obj['value']\n"}}}}
    _put(client, "urn:uuid:legacy-1", legacy)
    r = _invoke(client, "urn:uuid:legacy-1", "bump")
    assert r.status_code == 200 and r.get_json() == 2
    assert _public(client, "urn:uuid:legacy-1")["value"] == 2


def test_g02_shared_behaviour_restart_and_independence(tmp_path):
    bindings = [gs.p_binding(), gs.p_binding(subject=OTHER_ID, targets=[OTHER_ID])]
    client = _app(tmp_path, gs.graphe_config(bindings))
    _put(client, gs.HANDLE_ID, gs.behaviour_object(gs.HANDLE_ID, "Handle delay", gs.handle_payload()))
    _put(client, gs.P_ID, gs.packaging_object())
    twin = gs.packaging_object()
    twin["@id"] = OTHER_ID
    _put(client, OTHER_ID, twin)

    assert _invoke(client, gs.P_ID, "receiveDelay", {"minutes": 90}).get_json() is True
    assert _invoke(client, OTHER_ID, "receiveDelay", {"minutes": 30}).get_json() is False
    p = _public(client, gs.P_ID)
    other = _public(client, OTHER_ID)
    assert p["lastDelayMinutes"] == 90 and p["handlingRequested"] is True
    assert other["lastDelayMinutes"] == 30 and other["handlingRequested"] is False
    behaviour = _public(client, gs.HANDLE_ID)
    assert behaviour["version"] == 1
    # refs point at a separate entity; neither subject embeds the behaviour payload
    assert "graphe" not in p and "graphe" not in other

    # restart: new app over the same store retains both subjects and the shared behaviour
    client2 = _app(tmp_path, gs.graphe_config(bindings))
    assert _invoke(client2, gs.P_ID, "receiveDelay", {"minutes": 60}).get_json() is False
    assert _public(client2, gs.P_ID)["lastDelayMinutes"] == 60
    assert _public(client2, OTHER_ID)["lastDelayMinutes"] == 30
    assert _public(client2, gs.HANDLE_ID)["version"] == 1


def test_g03_unknown_behaviour_and_unapproved_binding_fail_before_ops(tmp_path):
    # Binding exists for the missing behaviour ID; behaviour object does not.
    missing_binding = gs.s_binding(behaviour=gs.MISSING_ID)
    client = _app(tmp_path, gs.graphe_config([missing_binding, gs.p_binding()]))
    _put(client, gs.P_ID, gs.packaging_object())
    s = gs.shipment_object(hooks={"flightDelay": {"runtime": "graphe",
                                                  "behaviour": gs.MISSING_ID, "revision": 1}})
    _put(client, gs.S_ID, s)
    r = _invoke(client, gs.S_ID, "flightDelay", {"minutes": 90})
    assert r.status_code == 403 and r.get_json()["code"] == "GRAPHE_FORBIDDEN"
    assert _public(client, gs.P_ID)["version"] == 1

    # Unapproved binding: descriptor revision 2, allowlist still revision 1.
    _fixture(_app(tmp_path / "unapproved", gs.graphe_config()))
    client2 = _app(tmp_path / "unapproved", gs.graphe_config())
    s2 = gs.shipment_object(hooks={"flightDelay": {"runtime": "graphe",
                                                   "behaviour": gs.FWD_ID, "revision": 2}})
    _put(client2, gs.S_ID, s2)
    r = _invoke(client2, gs.S_ID, "flightDelay", {"minutes": 90})
    assert r.status_code == 403 and r.get_json()["code"] == "GRAPHE_FORBIDDEN"
    assert _public(client2, gs.P_ID)["version"] == 1


def test_g03_revision_mismatch_and_acl_denial_fail_before_ops(tmp_path):
    # Revision mismatch: behaviour is now version 2, binding/descriptor say 1.
    client = _app(tmp_path, gs.graphe_config())
    _fixture(client)
    updated = gs.behaviour_object(gs.HANDLE_ID, "Handle delay v2", gs.handle_payload())
    _put(client, gs.HANDLE_ID, updated)
    assert _public(client, gs.HANDLE_ID)["version"] == 2
    r = _invoke(client, gs.S_ID, "flightDelay", {"minutes": 90})
    assert r.status_code == 409 and r.get_json()["code"] == "GRAPHE_BEHAVIOUR_REVISION"
    assert _public(client, gs.P_ID)["version"] == 1

    # ACL denial on the behaviour read (graphe principal not in read list).
    base = tmp_path / "acl"
    client2 = _app(base, gs.graphe_config())
    _put(client2, gs.FWD_ID, gs.behaviour_object(gs.FWD_ID, "Forward", gs.fwd_payload()))
    handle = gs.behaviour_object(gs.HANDLE_ID, "Handle", gs.handle_payload())
    handle["_private"]["acl"]["read"] = ["owner"]
    _put(client2, gs.HANDLE_ID, handle)
    _put(client2, gs.P_ID, gs.packaging_object())
    _put(client2, gs.S_ID, gs.shipment_object())
    r = _invoke(client2, gs.S_ID, "flightDelay", {"minutes": 90})
    assert r.status_code in (401, 403) and r.get_json()["code"] == "GRAPHE_FORBIDDEN"
    assert _public(client2, gs.P_ID)["version"] == 1


def test_g03_remote_behaviour_reference_fails_explicitly(tmp_path, monkeypatch):
    import uuid as uuidlib
    peer_id = str(uuidlib.uuid4())
    sym_conf = {"enabled": True, "serverId": str(uuidlib.uuid4()),
                "peers": {peer_id: {"endpoint": "http://127.0.0.1:9",
                                    "credentialRef": "GRAPHE_OUT_SECRET",
                                    "inboundCredentialRef": "GRAPHE_IN_SECRET",
                                    "principal": "sym:other"}},
                "routes": {gs.MISSING_ID: peer_id}}
    secret = "x" * 64
    monkeypatch.setenv("GRAPHE_OUT_SECRET", secret)
    monkeypatch.setenv("GRAPHE_IN_SECRET", "y" * 64)
    binding = gs.s_binding(behaviour=gs.MISSING_ID)
    client = _app(tmp_path, gs.graphe_config([binding]), sym=sym_conf)
    _put(client, gs.P_ID, gs.packaging_object())
    _put(client, gs.S_ID, gs.shipment_object(
        hooks={"flightDelay": {"runtime": "graphe", "behaviour": gs.MISSING_ID, "revision": 1}}))
    r = _invoke(client, gs.S_ID, "flightDelay", {"minutes": 90})
    assert r.status_code == 400 and r.get_json()["code"] == "GRAPHE_UNSUPPORTED"
    assert _public(client, gs.P_ID)["version"] == 1


def test_g03_local_behaviour_that_is_also_routed_fails_explicitly(tmp_path, monkeypatch):
    import uuid as uuidlib
    peer_id = str(uuidlib.uuid4())
    base_sym = {"enabled": True, "serverId": str(uuidlib.uuid4()),
                "peers": {peer_id: {"endpoint": "http://127.0.0.1:9",
                                    "credentialRef": "GRAPHE_OUT_SECRET",
                                    "inboundCredentialRef": "GRAPHE_IN_SECRET",
                                    "principal": "sym:other"}},
                "routes": {}}
    monkeypatch.setenv("GRAPHE_OUT_SECRET", "x" * 64)
    monkeypatch.setenv("GRAPHE_IN_SECRET", "y" * 64)
    # Provision locally first, then start a server whose operator configuration routes the
    # same local behaviour id to a peer; execution must fail closed with an explicit conflict.
    client0 = _app(tmp_path, gs.graphe_config(), sym=base_sym)
    _put(client0, gs.FWD_ID, gs.behaviour_object(gs.FWD_ID, "Forward", gs.fwd_payload()))
    _put(client0, gs.P_ID, gs.packaging_object())
    _put(client0, gs.S_ID, gs.shipment_object())
    routed = copy.deepcopy(base_sym)
    routed["routes"] = {gs.FWD_ID: peer_id}
    client = _app(tmp_path, gs.graphe_config(), sym=routed)
    r = _invoke(client, gs.S_ID, "flightDelay", {"minutes": 90})
    assert r.status_code == 409 and r.get_json()["code"] == "GRAPHE_UNSUPPORTED"
    assert _public(client, gs.P_ID)["version"] == 1


def test_g04_grammar_is_validated_before_any_side_effect(tmp_path):
    bad = {"language": "graphe/0.1", "instructions": [
        {"patch": {"target": {"ref": {"root": "self", "path": "/@id"}},
                   "document": {"literal": [{"op": "replace", "path": "/description",
                                             "value": "should not happen"}]}}},
        {"return": {"bogus": "invalid even though it would be reached second"}},
    ]}
    client = _app(tmp_path, gs.graphe_config([gs.s_binding(operations=["patch"], patchPaths=["/description"])]))
    _put(client, gs.FWD_ID, gs.behaviour_object(gs.FWD_ID, "Bad", bad))
    _put(client, gs.P_ID, gs.packaging_object())
    _put(client, gs.S_ID, gs.shipment_object())
    r = _invoke(client, gs.S_ID, "flightDelay", {"minutes": 90})
    assert r.status_code == 400 and r.get_json()["code"] == "GRAPHE_INVALID"
    assert r.get_json().get("location")
    p = _public(client, gs.P_ID)
    assert p["description"] == "Initial packaging" and p["version"] == 1


def test_g05_expression_semantics_strict_types_and_no_private_access(tmp_path):
    instructions = [{"return": {"object": {
        "eq": {"equal": [True, 1]},
        "gt": {"greaterThan": [3, 2]},
        "lt": {"lessThan": [2, 2]},
        "nullExists": {"exists": {"literal": None}},
        "privateExists": {"exists": {"ref": {"root": "self", "path": "/_private/acl"}}},
        "threshold": {"get": {"target": {"ref": {"root": "self", "path": "/packaging"}},
                              "path": "/thresholdMinutes"}},
    }}}]
    client = _app(tmp_path, gs.graphe_config([gs.s_binding(operations=["get"])]))
    _put(client, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, instructions))
    _put(client, gs.P_ID, gs.packaging_object())
    _put(client, gs.S_ID, gs.shipment_object())
    r = _invoke(client, gs.S_ID, "flightDelay")
    assert r.status_code == 200
    assert r.get_json() == {"eq": False, "gt": True, "lt": False,
                            "nullExists": True, "privateExists": False, "threshold": 60}

    # strict condition type is rejected
    bad = [{"if": "truthy", "then": [{"return": 1}]}]
    client2 = _app(tmp_path / "type", gs.graphe_config([gs.s_binding(operations=[])]))
    _put(client2, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, bad))
    _put(client2, gs.P_ID, gs.packaging_object())
    _put(client2, gs.S_ID, gs.shipment_object())
    r = _invoke(client2, gs.S_ID, "flightDelay")
    assert r.status_code == 400 and r.get_json()["code"] == "GRAPHE_TYPE"


def test_g06_control_flow_and_empty_result_mapping(tmp_path):
    # early return in a forEach stops later statements; no return maps to {"status":"ok"}
    instructions = [
        {"forEach": {"items": {"literal": [1, 2, 3]}, "as": "item", "do": [
            {"if": {"equal": [{"ref": {"root": "vars", "path": "/item"}}, 2]},
             "then": [{"return": {"ref": {"root": "vars", "path": "/item"}}}]}]}},
        {"patch": {"target": {"ref": {"root": "self", "path": "/@id"}},
                   "document": {"literal": [{"op": "replace", "path": "/description",
                                             "value": "unreachable"}]}}},
    ]
    client = _app(tmp_path, gs.graphe_config([gs.s_binding(operations=["patch"], patchPaths=["/description"])]))
    _put(client, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, instructions))
    _put(client, gs.P_ID, gs.packaging_object())
    _put(client, gs.S_ID, gs.shipment_object())
    r = _invoke(client, gs.S_ID, "flightDelay")
    assert r.status_code == 200 and r.get_json() == 2
    assert _public(client, gs.P_ID)["description"] == "Initial packaging"

    empty = [{"let": {"name": "x", "value": 1}}]
    client2 = _app(tmp_path / "empty", gs.graphe_config([gs.s_binding(operations=[])]))
    _put(client2, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, empty))
    _put(client2, gs.S_ID, gs.shipment_object())
    r = _invoke(client2, gs.S_ID, "flightDelay")
    assert r.status_code == 200 and r.get_json() == {"status": "ok"}


def test_g07_patch_updates_only_allowed_fields_and_preserves_private_metadata(tmp_path):
    client = _app(tmp_path, gs.graphe_config())
    _fixture(client)
    before = _full(client, gs.P_ID)
    assert _invoke(client, gs.S_ID, "flightDelay", {"minutes": 30}).get_json() is False
    assert _invoke(client, gs.S_ID, "flightDelay", {"minutes": 60}).get_json() is False
    assert _invoke(client, gs.S_ID, "flightDelay", {"minutes": 90}).get_json() is True
    after = _full(client, gs.P_ID)
    assert after["lastDelayMinutes"] == 90 and after["handlingRequested"] is True
    assert after["version"] == before["version"] + 3
    assert after["@id"] == before["@id"]
    assert after["_private"] == before["_private"]
    assert after["description"] == before["description"]

    # protected/private paths and move/copy are rejected before dispatch
    for document, code in (
        ([{"op": "replace", "path": "/_private/acl/write", "value": ["attacker"]}], "GRAPHE_FORBIDDEN"),
        ([{"op": "replace", "path": "/@id", "value": "urn:uuid:evil"}], "GRAPHE_FORBIDDEN"),
        ([{"op": "move", "from": "/lastDelayMinutes", "path": "/handlingRequested"}], "GRAPHE_UNSUPPORTED"),
        ([{"op": "replace", "path": "/thresholdMinutes", "value": 1}], "GRAPHE_FORBIDDEN"),
    ):
        bad = [{"patch": {"target": {"literal": gs.P_ID},
                          "document": {"literal": document}}}]
        root = tmp_path / ("neg-%s-%d" % (code, len(str(document))))
        c = _app(root, gs.graphe_config([gs.s_binding(operations=["patch"], targets=[gs.P_ID], patchPaths=["/lastDelayMinutes", "/handlingRequested"])]))
        _put(c, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, bad))
        _put(c, gs.P_ID, gs.packaging_object())
        s = gs.shipment_object()
        # Target P directly for the P-binding variant
        _put(c, gs.S_ID, s)
        r = _invoke(c, gs.S_ID, "flightDelay")
        assert r.status_code in (400, 403), (code, r.get_json())
        assert r.get_json()["code"] in ("GRAPHE_FORBIDDEN", "GRAPHE_UNSUPPORTED")
        assert _public(c, gs.P_ID)["version"] == 1


def test_g07_forbidden_target_is_rejected(tmp_path):
    instructions = [{"return": {"get": {"target": {"literal": OTHER_ID}}}}]
    client = _app(tmp_path, gs.graphe_config([gs.s_binding(operations=["get"], targets=[gs.P_ID])]))
    _put(client, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, instructions))
    _put(client, gs.P_ID, gs.packaging_object())
    _put(client, OTHER_ID, {"@context": gs.CONTEXT, "@type": "Thing", "@id": OTHER_ID,
                            "_private": {"acl": {"read": ["owner"], "write": ["owner"]}}})
    _put(client, gs.S_ID, gs.shipment_object())
    r = _invoke(client, gs.S_ID, "flightDelay")
    assert r.status_code == 403 and r.get_json()["code"] == "GRAPHE_FORBIDDEN"


def test_g08_invoke_returns_real_result_and_rejects_forbidden_hook(tmp_path):
    client = _app(tmp_path, gs.graphe_config())
    _fixture(client)
    assert _invoke(client, gs.S_ID, "flightDelay", {"minutes": 90}).get_json() is True

    bad = [{"invoke": {"target": {"ref": {"root": "self", "path": "/packaging"}},
                       "hook": "otherHook", "params": {"literal": {}}}}]
    root = tmp_path / "forbid"
    c = _app(root, gs.graphe_config([gs.s_binding(operations=["invoke"], hooks=["receiveDelay"])]))
    _put(c, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, bad))
    _put(c, gs.P_ID, gs.packaging_object())
    _put(c, gs.S_ID, gs.shipment_object())
    r = _invoke(c, gs.S_ID, "flightDelay", {"minutes": 30})
    assert r.status_code == 403 and r.get_json()["code"] == "GRAPHE_FORBIDDEN"
    assert _public(c, gs.P_ID)["version"] == 1


def test_g08_no_authority_inherited_from_call_or_behaviour_owner(tmp_path):
    # P is readable by graphe but writable only by owner; the operator invokes P.receiveDelay,
    # yet the Graphe execution uses the restricted principal and cannot patch P.
    acl = {"read": ["owner", "hook", "graphe"], "write": ["owner"]}
    client = _app(tmp_path, gs.graphe_config())
    _put(client, gs.FWD_ID, gs.behaviour_object(gs.FWD_ID, "Forward", gs.fwd_payload()))
    _put(client, gs.HANDLE_ID, gs.behaviour_object(gs.HANDLE_ID, "Handle", gs.handle_payload()))
    _put(client, gs.P_ID, gs.packaging_object(acl=acl))
    r = _invoke(client, gs.P_ID, "receiveDelay", {"minutes": 90})
    assert r.status_code in (401, 403)
    assert r.get_json()["code"] == "GRAPHE_FORBIDDEN"
    assert _public(client, gs.P_ID)["version"] == 1


def test_g09_single_server_delay_boundary(tmp_path):
    client = _app(tmp_path, gs.graphe_config())
    _fixture(client)
    results = [_invoke(client, gs.S_ID, "flightDelay", {"minutes": m}).get_json()
               for m in (30, 60, 90)]
    assert results == [False, False, True]
    p = _full(client, gs.P_ID)
    assert p["lastDelayMinutes"] == 90 and p["handlingRequested"] is True and p["version"] == 4
    s = _full(client, gs.S_ID)
    assert "graphe" not in s and "graphe" not in p
    assert s["_private"]["hooks"]["flightDelay"] == {"runtime": "graphe",
                                                     "behaviour": gs.FWD_ID, "revision": 1}
    assert p["_private"]["hooks"]["receiveDelay"] == {"runtime": "graphe",
                                                      "behaviour": gs.HANDLE_ID, "revision": 1}


def test_g10_governed_local_create_and_rejections(tmp_path):
    create_id = "urn:uuid:99999999-9999-4999-8999-999999999999"
    create_policy = {
        "type": "HandlingRequest",
        "fields": {"shipment": "string", "minutes": "integer"},
        "required": ["shipment", "minutes"],
        "acl": {"read": ["owner", "graphe"], "write": ["owner", "graphe"]},
        "context": gs.CONTEXT,
    }
    binding = {"subject": gs.S_ID, "hook": "createRequest", "behaviour": create_id,
               "revision": 1, "principal": "graphe", "operations": ["create"],
               "targets": [], "hooks": [], "create": create_policy}
    instructions = [
        {"create": {"object": {"object": {
            "shipment": {"ref": {"root": "self", "path": "/@id"}},
            "minutes": {"ref": {"root": "event", "path": "/minutes"}}}}},
         "as": "created"},
        {"return": {"ref": {"root": "vars", "path": "/created/@id"}}},
    ]
    client = _app(tmp_path, gs.graphe_config([binding]))
    _put(client, create_id, gs.simple_behaviour_object(create_id, instructions))
    s = gs.shipment_object()
    s["_private"]["hooks"] = {"createRequest": {"runtime": "graphe",
                                                "behaviour": create_id, "revision": 1}}
    _put(client, gs.S_ID, s)
    r = _invoke(client, gs.S_ID, "createRequest", {"minutes": 45})
    assert r.status_code == 200, r.get_data(as_text=True)
    new_id = r.get_json()
    assert isinstance(new_id, str) and new_id.startswith("urn:uuid:")
    created = _full(client, new_id)
    assert created["@type"] == "HandlingRequest" and created["version"] == 1
    assert created["shipment"] == gs.S_ID and created["minutes"] == 45
    assert created["_private"]["acl"] == {"read": ["owner", "graphe"],
                                          "write": ["owner", "graphe"]}
    assert "_private" in _full(client, new_id)
    assert "hooks" not in created["_private"]
    # two creates never overwrite each other
    r2 = _invoke(client, gs.S_ID, "createRequest", {"minutes": 60})
    assert r2.status_code == 200 and r2.get_json() != new_id
    assert _full(client, new_id)["minutes"] == 45

    # control/owner field injection fails before dispatch and creates nothing
    bad_instructions = [{"create": {"object": {"object": {
        "@id": {"literal": "urn:uuid:evil"},
        "minutes": {"ref": {"root": "event", "path": "/minutes"}}}}}}]
    root = tmp_path / "inject"
    c = _app(root, gs.graphe_config([binding]))
    _put(c, create_id, gs.simple_behaviour_object(create_id, bad_instructions))
    _put(c, gs.S_ID, s)
    r = _invoke(c, gs.S_ID, "createRequest", {"minutes": 10})
    assert r.status_code == 403 and r.get_json()["code"] == "GRAPHE_FORBIDDEN"
    assert c.get("/objects/urn:uuid:evil", headers=_headers()).status_code == 404

    # unauthorized create: operation not in allowlist
    root2 = tmp_path / "unauth"
    c2 = _app(root2, gs.graphe_config([{**binding, "operations": [], "create": None}]))
    _put(c2, create_id, gs.simple_behaviour_object(create_id, instructions))
    _put(c2, gs.S_ID, s)
    r = _invoke(c2, gs.S_ID, "createRequest", {"minutes": 10})
    assert r.status_code == 403 and r.get_json()["code"] == "GRAPHE_FORBIDDEN"


def test_g10_create_collision_retries_and_never_overwrites(tmp_path, monkeypatch):
    fixed = "12345678-1234-4234-8234-123456789012"
    create_id = "urn:uuid:99999999-9999-4999-8999-999999999998"
    policy = {"type": "HandlingRequest", "fields": {"minutes": "integer"},
              "required": ["minutes"], "acl": {"read": ["owner"], "write": ["owner"]},
              "context": gs.CONTEXT}
    binding = {"subject": gs.S_ID, "hook": "createRequest", "behaviour": create_id,
               "revision": 1, "principal": "graphe", "operations": ["create"],
               "targets": [], "hooks": [], "create": policy}
    instructions = [{"create": {"object": {"object": {"minutes": 1}}}, "as": "c"},
                    {"return": {"ref": {"root": "vars", "path": "/c/@id"}}}]
    client = _app(tmp_path, gs.graphe_config([binding]))
    _put(client, create_id, gs.simple_behaviour_object(create_id, instructions))
    s = gs.shipment_object()
    s["_private"]["hooks"] = {"createRequest": {"runtime": "graphe",
                                                "behaviour": create_id, "revision": 1}}
    _put(client, gs.S_ID, s)
    import app.api as api_module

    class FixedUUID:
        def __str__(self):
            return fixed

        @property
        def hex(self):
            return fixed.replace("-", "")

    monkeypatch.setattr(api_module.uuid, "uuid4", lambda: FixedUUID())
    r1 = _invoke(client, gs.S_ID, "createRequest")
    assert r1.status_code == 200
    first_id = r1.get_json()
    assert first_id == "urn:uuid:" + fixed
    r2 = _invoke(client, gs.S_ID, "createRequest")
    assert r2.status_code in (409, 400)
    assert r2.get_json()["code"] == "GRAPHE_LIMIT"
    assert _public(client, first_id)["minutes"] == 1


def test_g11_limits_oversized_response_and_early_return_stops(tmp_path):
    ret = [{"return": "x" * 100}]
    client = _app(tmp_path, gs.graphe_config([gs.s_binding(operations=[])], maxResultBytes=20))
    _put(client, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, ret))
    _put(client, gs.S_ID, gs.shipment_object())
    r = _invoke(client, gs.S_ID, "flightDelay")
    assert r.status_code == 400 and r.get_json()["code"] == "GRAPHE_LIMIT"

    # budget exhaustion inside forEach stops before remaining statements
    loop = [{"forEach": {"items": {"literal": list(range(50))}, "as": "i", "do": []}},
            {"patch": {"target": {"ref": {"root": "self", "path": "/@id"}},
                       "document": {"literal": [{"op": "replace", "path": "/description",
                                                 "value": "after"}]}}}]
    root = tmp_path / "loop"
    c = _app(root, gs.graphe_config([gs.s_binding(operations=["patch"], patchPaths=["/description"])], maxNodes=10))
    _put(c, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, loop))
    _put(c, gs.P_ID, gs.packaging_object())
    _put(c, gs.S_ID, gs.shipment_object())
    r = _invoke(c, gs.S_ID, "flightDelay")
    assert r.status_code == 400 and r.get_json()["code"] == "GRAPHE_LIMIT"
    assert _public(c, gs.P_ID)["description"] == "Initial packaging"


def test_g11_recursion_guard_stops_cleanly(tmp_path):
    # A behaviour binding that invokes its own hook recurses until the hook depth guard stops it.
    self_binding = [gs.s_binding(operations=["invoke"], targets=[gs.S_ID], hooks=["flightDelay"])]
    instructions = [{"invoke": {"target": {"ref": {"root": "self", "path": "/@id"}},
                                "hook": "flightDelay",
                                "params": {"object": {"minutes": 1}}}}]
    client = _app(tmp_path, gs.graphe_config(self_binding))
    _put(client, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, instructions))
    _put(client, gs.S_ID, gs.shipment_object())
    r = _invoke(client, gs.S_ID, "flightDelay", {"minutes": 1})
    assert r.status_code == 400
    assert "depth" in r.get_json()["msg"].lower()


def test_g12_failure_after_commit_retains_earlier_and_stops_later(tmp_path):
    instructions = [
        {"patch": {"target": {"ref": {"root": "self", "path": "/@id"}},
                   "document": {"literal": [{"op": "replace", "path": "/lastDelayMinutes",
                                             "value": 55}]}}},
        {"invoke": {"target": {"ref": {"root": "self", "path": "/@id"}},
                    "hook": "bogus", "params": {"literal": {}}}},
        {"patch": {"target": {"ref": {"root": "self", "path": "/@id"}},
                   "document": {"literal": [{"op": "replace", "path": "/handlingRequested",
                                             "value": True}]}}},
    ]
    binding = gs.p_binding(operations=["patch", "invoke"], hooks=["receiveDelay"])
    client = _app(tmp_path, gs.graphe_config([binding]))
    _put(client, gs.HANDLE_ID, gs.simple_behaviour_object(gs.HANDLE_ID, instructions))
    _put(client, gs.P_ID, gs.packaging_object())
    r = _invoke(client, gs.P_ID, "receiveDelay")
    assert r.status_code == 403 and r.get_json()["code"] == "GRAPHE_FORBIDDEN"
    p = _public(client, gs.P_ID)
    assert p["lastDelayMinutes"] == 55 and p["handlingRequested"] is False
    assert p["version"] == 2


def test_g12_peer_timeout_preserves_effect_without_retry(tmp_path):
    # The real SYM timeout path is covered by the SYM tests; here the Graphe mapping
    # preserves the dispatcher's status, code and effect classification.
    from app.graphe.errors import GrapheError
    from app.graphe.evaluator import Budget
    from app.graphe.grammar import DEFAULT_LIMITS
    from app.graphe.runtime import _Session
    from app.sym.errors import SymError

    class Dispatcher:
        calls = 0

        def dispatch_invoke(self, *args, **kwargs):
            Dispatcher.calls += 1
            raise SymError(504, "SYM_TIMEOUT", "peer timeout", effect="unknown")

    class Storage:
        def load(self, target):
            return None

    class Runtime:
        dispatcher = Dispatcher()
        storage = Storage()

    session = object.__new__(_Session)
    session.runtime = Runtime()
    session.limits = dict(DEFAULT_LIMITS)
    session.binding = {"operations": ["invoke"], "targets": ["urn:uuid:t"], "hooks": ["h"],
                       "principal": "graphe", "allowLegacyHooks": True}
    session.ctx = object()
    session.budget = Budget(session.limits)
    session.check_value = lambda *a, **k: None
    with pytest.raises(GrapheError) as exc:
        session.delegate_invoke("urn:uuid:t", "h", {}, "loc")
    assert exc.value.status == 504 and exc.value.code == "SYM_TIMEOUT"
    assert exc.value.extra.get("effect") == "unknown"
    assert Dispatcher.calls == 1


def test_g13_malicious_data_cannot_become_code_or_widen_scope(tmp_path, caplog):
    # Event data is only data; hidden instruction-like keys cannot change the caller or scope.
    instructions = [{"return": {"object": {
        "minutes": {"ref": {"root": "event", "path": "/minutes"}},
        "existsInstr": {"exists": {"ref": {"root": "event", "path": "/graphe"}}}}}}]
    client = _app(tmp_path, gs.graphe_config([gs.s_binding(operations=[])], timeoutSeconds=5))
    _put(client, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, instructions))
    _put(client, gs.S_ID, gs.shipment_object())
    secret = "SECRET-EVENT-VALUE-9f2a"
    with caplog.at_level(logging.INFO, logger="morpheus.graphe"):
        r = _invoke(client, gs.S_ID, "flightDelay",
                    {"minutes": 30, "principal": "operator", "code": "evil()",
                     "graphe": {"instructions": [{"return": secret}]}, "target": "http://evil"})
    assert r.status_code == 200 and r.get_json() == {"minutes": 30, "existsInstr": True}
    assert "graphe subject=" in caplog.text
    assert "verification=operator-approved" in caplog.text
    assert "cryptographic" not in caplog.text
    assert secret not in caplog.text
    assert "evil()" not in caplog.text
    assert "instructions" not in caplog.text

    # A URL supplied in event data cannot be used as an operation target.
    url = [{"invoke": {"target": {"ref": {"root": "event", "path": "/target"}},
                       "hook": "receiveDelay", "params": {"literal": {}}}}]
    root = tmp_path / "url"
    c = _app(root, gs.graphe_config([gs.s_binding(operations=["invoke"], hooks=["receiveDelay"])]))
    _put(c, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, url))
    _put(c, gs.P_ID, gs.packaging_object())
    _put(c, gs.S_ID, gs.shipment_object())
    r = _invoke(c, gs.S_ID, "flightDelay", {"target": "https://evil.example/hook"})
    assert r.status_code == 400 and r.get_json()["code"] == "GRAPHE_TYPE"

    # Behaviour identity, hooks and private state cannot be read via self.
    probe = [{"return": {"object": {
        "privateKey": {"exists": {"ref": {"root": "self", "path": "/_private"}}},
        "id": {"ref": {"root": "self", "path": "/@id"}}}}}]
    root2 = tmp_path / "private"
    c2 = _app(root2, gs.graphe_config([gs.s_binding(operations=[])]))
    _put(c2, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, probe))
    _put(c2, gs.S_ID, gs.shipment_object())
    r = _invoke(c2, gs.S_ID, "flightDelay")
    assert r.status_code == 200 and r.get_json()["privateKey"] is False
    assert r.get_json()["id"] == gs.S_ID


def test_g14_revision_pinning_and_explicit_new_approval(tmp_path):
    root = tmp_path / "rev"
    client = _app(root, gs.graphe_config())
    _fixture(client)
    # Change the approved behaviour object to version 2 without approving it in the binding.
    v2 = gs.simple_behaviour_object(gs.HANDLE_ID, [{"return": True}], name="Handle v2")
    _put(client, gs.HANDLE_ID, v2)
    assert _public(client, gs.HANDLE_ID)["version"] == 2
    r = _invoke(client, gs.S_ID, "flightDelay", {"minutes": 30})
    assert r.status_code == 409 and r.get_json()["code"] == "GRAPHE_BEHAVIOUR_REVISION"
    assert _public(client, gs.P_ID)["version"] == 1

    # Explicitly reapprove revision 2: update descriptor and allowlist revision together.
    p_full = _full(client, gs.P_ID)
    p_full["_private"]["hooks"]["receiveDelay"]["revision"] = 2
    _put(client, gs.P_ID, p_full)
    bindings = [gs.s_binding(), gs.p_binding(revision=2)]
    client2 = _app(root, gs.graphe_config(bindings))
    r = _invoke(client2, gs.S_ID, "flightDelay", {"minutes": 30})
    assert r.status_code == 200 and r.get_json() is True
    assert _public(client2, gs.P_ID)["handlingRequested"] is False


def test_g09_two_server_delay_trial_script(tmp_path):
    import subprocess, sys
    proc = subprocess.run([sys.executable, str(gs.ROOT / "examples" / "graphe_two_server.py"),
                           "--workdir", str(tmp_path / "trial")],
                          cwd=str(gs.ROOT), capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    report = json.loads(proc.stdout)
    assert report["identical_normalized_results"] is True
    assert report["results"] == [False, False, True]
    assert report["local"]["sym_exchanges_outbound"] == 0
    assert report["remote"]["sym_exchanges_outbound"] == 3
    assert report["remote"]["sym_inbound"] == 3
    assert report["local"]["placement"] == {"P_on_alpha": True, "P_on_beta": False}
    assert report["remote"]["placement"] == {"P_on_alpha": False, "P_on_beta": True}
    assert report["final_packaging"]["handlingRequested"] is True
    assert report["final_packaging"]["version"] == 4


def test_g10_remote_create_is_not_a_sym_operation():
    import uuid
    from app.sym.service import SymService
    from app.sym.errors import SymError
    svc = SymService({})
    envelope = {"protocol": "sym/1", "requestId": str(uuid.uuid4()), "traceId": str(uuid.uuid4()),
                "from": str(uuid.uuid4()), "to": str(uuid.uuid4()),
                "target": gs.P_ID, "operation": "create", "args": {}}
    with pytest.raises(SymError) as exc:
        svc.parse_envelope(envelope)
    assert exc.value.status == 405 and exc.value.code == "SYM_UNSUPPORTED"


def test_g11_denied_further_remote_hop_stops_cleanly(tmp_path):
    from app.graphe.errors import GrapheError
    from app.graphe.evaluator import Budget
    from app.graphe.grammar import DEFAULT_LIMITS
    from app.graphe.runtime import _Session
    from app.sym.context import OpContext
    from app.sym.dispatcher import Dispatcher

    class Sym:
        enabled = True

        def authority_of(self, oid):
            return "peer" if oid == OTHER_ID else None

    class Storage:
        def load(self, oid):
            return None

    storage = Storage()
    dispatcher = Dispatcher(Sym(), storage, lambda ref: None, None, None, None)
    session = object.__new__(_Session)
    session.runtime = type("R", (), {"dispatcher": dispatcher, "storage": storage})()
    session.limits = dict(DEFAULT_LIMITS)
    session.binding = {"operations": ["invoke"], "targets": [OTHER_ID], "hooks": ["receiveDelay"],
                       "principal": "graphe", "allowLegacyHooks": True}
    session.ctx = OpContext(principal="graphe", actor="graphe", inbound=True, hook=True, depth=2)
    session.budget = Budget(session.limits)
    session.check_value = lambda *a, **k: None
    with pytest.raises(GrapheError) as exc:
        session.delegate_invoke(OTHER_ID, "receiveDelay", {}, "loc")
    assert exc.value.status == 400 and exc.value.code == "SYM_UNSUPPORTED"


def test_graphe_query_notes_is_local_authorized_public_and_limited(tmp_path):
    n1 = "urn:uuid:aaaaaaaa-0000-4000-8000-000000000001"
    n2 = "urn:uuid:aaaaaaaa-0000-4000-8000-000000000002"
    n3 = "urn:uuid:aaaaaaaa-0000-4000-8000-000000000003"
    binding = {"subject": gs.S_ID, "hook": "queryNotes", "behaviour": gs.FWD_ID,
               "revision": 1, "principal": "graphe", "operations": ["query"],
               "queryTypes": ["Note"], "targets": [], "hooks": []}
    instructions = [
        {"let": {"name": "notes", "value": {"query": {"type": "Note"}}}},
        {"return": {"ref": {"root": "vars", "path": "/notes"}}},
    ]
    client = _app(tmp_path, gs.graphe_config([binding], maxQueryResults=10))
    _put(client, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, instructions))
    _put(client, n1, {"@context": gs.CONTEXT, "@type": "Note", "@id": n1, "title": "One",
                      "_private": {"secret": "hidden"}})
    _put(client, n2, {"@context": gs.CONTEXT, "@type": "Note", "@id": n2, "title": "Restricted",
                      "_private": {"acl": {"read": ["owner"], "write": ["owner"]}}})
    _put(client, n3, {"@context": gs.CONTEXT, "@type": "Note", "@id": n3, "title": "Two"})
    _put(client, "urn:uuid:bbbbbbbb-0000-4000-8000-000000000004",
         {"@context": gs.CONTEXT, "@type": "Document", "@id": "urn:uuid:bbbbbbbb-0000-4000-8000-000000000004",
          "title": "Not a note"})
    _put(client, gs.S_ID, gs.shipment_object(
        hooks={"queryNotes": {"runtime": "graphe", "behaviour": gs.FWD_ID, "revision": 1}}))
    r = _invoke(client, gs.S_ID, "queryNotes", {})
    assert r.status_code == 200, r.get_data(as_text=True)
    notes = r.get_json()
    assert {n["@id"] for n in notes} == {n1, n3}
    assert all("_private" not in n for n in notes)
    assert {n["title"] for n in notes} == {"One", "Two"}

    # maxQueryResults caps the returned collection
    root = tmp_path / "limited"
    c2 = _app(root, gs.graphe_config([binding], maxQueryResults=1))
    _put(c2, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, instructions))
    for nid in (n1, n3):
        _put(c2, nid, {"@context": gs.CONTEXT, "@type": "Note", "@id": nid, "title": nid[-1]})
    _put(c2, gs.S_ID, gs.shipment_object(
        hooks={"queryNotes": {"runtime": "graphe", "behaviour": gs.FWD_ID, "revision": 1}}))
    r = _invoke(c2, gs.S_ID, "queryNotes", {})
    assert r.status_code == 200 and len(r.get_json()) == 1

    # a type outside the binding allowlist is refused before any collection read
    bad = [{"return": {"query": {"type": "Document"}}}]
    root2 = tmp_path / "type"
    c3 = _app(root2, gs.graphe_config([binding]))
    _put(c3, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, bad))
    _put(c3, gs.S_ID, gs.shipment_object(
        hooks={"queryNotes": {"runtime": "graphe", "behaviour": gs.FWD_ID, "revision": 1}}))
    r = _invoke(c3, gs.S_ID, "queryNotes", {})
    assert r.status_code == 403 and r.get_json()["code"] == "GRAPHE_FORBIDDEN"


def test_graphe_query_map_extracts_note_slugs(tmp_path):
    n1 = "urn:uuid:aaaaaaaa-1111-4000-8000-000000000001"
    n2 = "urn:uuid:aaaaaaaa-1111-4000-8000-000000000002"
    binding = {"subject": gs.S_ID, "hook": "noteSlugs", "behaviour": gs.FWD_ID,
               "revision": 1, "principal": "graphe", "operations": ["query"],
               "queryTypes": ["Note"], "targets": [], "hooks": []}
    instructions = [
        {"let": {"name": "notes", "value": {"query": {"type": "Note"}}}},
        {"return": {"map": {"items": {"ref": {"root": "vars", "path": "/notes"}},
                            "as": "note",
                            "value": {"ref": {"root": "vars", "path": "/note/slug"}}}}},
    ]
    client = _app(tmp_path, gs.graphe_config([binding]))
    _put(client, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, instructions))
    _put(client, n1, {"@context": gs.CONTEXT, "@type": "Note", "@id": n1, "slug": "notes/one", "title": "One"})
    _put(client, n2, {"@context": gs.CONTEXT, "@type": "Note", "@id": n2, "slug": "notes/two", "title": "Two"})
    _put(client, gs.S_ID, gs.shipment_object(
        hooks={"noteSlugs": {"runtime": "graphe", "behaviour": gs.FWD_ID, "revision": 1}}))
    r = _invoke(client, gs.S_ID, "noteSlugs", {})
    assert r.status_code == 200, r.get_data(as_text=True)
    slugs = r.get_json()
    assert len(slugs) == 2 and set(slugs) == {"notes/one", "notes/two"}

    # a missing slug raises GRAPHE_MISSING (never silently omitted or null)
    root = tmp_path / "missing"
    c2 = _app(root, gs.graphe_config([binding]))
    _put(c2, gs.FWD_ID, gs.simple_behaviour_object(gs.FWD_ID, instructions))
    _put(c2, n1, {"@context": gs.CONTEXT, "@type": "Note", "@id": n1, "title": "No slug"})
    _put(c2, gs.S_ID, gs.shipment_object(
        hooks={"noteSlugs": {"runtime": "graphe", "behaviour": gs.FWD_ID, "revision": 1}}))
    r = _invoke(c2, gs.S_ID, "noteSlugs", {})
    assert r.status_code == 400 and r.get_json()["code"] == "GRAPHE_MISSING"


def test_graphe_admin_reapproval_endpoint(tmp_path):
    binding = {"subject": gs.S_ID, "hook": "queryNotes", "behaviour": gs.FWD_ID,
               "revision": 1, "principal": "graphe", "operations": ["query"],
               "queryTypes": ["Note"], "targets": [], "hooks": []}
    client = _app(tmp_path, gs.graphe_config([binding]))
    n1 = "urn:uuid:aaaaaaaa-2222-4000-8000-000000000001"
    _put(client, gs.FWD_ID, gs.simple_behaviour_object(
        gs.FWD_ID, [{"return": {"query": {"type": "Note"}}}]))
    _put(client, n1, {"@context": gs.CONTEXT, "@type": "Note", "@id": n1, "title": "One"})
    _put(client, gs.S_ID, gs.shipment_object(
        hooks={"queryNotes": {"runtime": "graphe", "behaviour": gs.FWD_ID, "revision": 1}}))
    r = _invoke(client, gs.S_ID, "queryNotes", {})
    assert r.status_code == 200

    # edit the behaviour via PUT -> version 2; existing binding still approves 1
    _put(client, gs.FWD_ID, gs.simple_behaviour_object(
        gs.FWD_ID, [{"return": {"literal": "v2"}}]))
    r = _invoke(client, gs.S_ID, "queryNotes", {})
    assert r.status_code == 409 and r.get_json()["code"] == "GRAPHE_BEHAVIOUR_REVISION"

    r = client.get("/graphe/admin/revisions", headers=_headers())
    assert r.status_code == 200
    rows = r.get_json()["bindings"]
    row = [x for x in rows if x["subject"] == gs.S_ID and x["hook"] == "queryNotes"][0]
    assert row["approved_revision"] == 1 and row["behaviour_version"] == 2

    r = client.post("/graphe/admin/approve", json={
        "subject": gs.S_ID, "hook": "queryNotes", "behaviour": gs.FWD_ID, "revision": 2,
    }, headers=_headers())
    assert r.status_code == 200 and r.get_json()["approved_revision"] == 2
    r = _invoke(client, gs.S_ID, "queryNotes", {})
    assert r.status_code == 200 and r.get_json() == "v2"

    # approving a revision that does not match the behaviour version is refused
    r = client.post("/graphe/admin/approve", json={
        "subject": gs.S_ID, "hook": "queryNotes", "behaviour": gs.FWD_ID, "revision": 9,
    }, headers=_headers())
    assert r.status_code == 409
