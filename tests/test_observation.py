"""OBSERVATION-01 acceptance tests."""
import datetime
import json
import os
import tempfile

import pytest

from app.api import create_app
from app.config import Config
from app.storage.file import FileStoragePlugin
from app.observation.config import ObservationConfigError, parse_config
from app.observation.engine import ObservationEngine, diff_entities
from app.sym.context import make_context

KEY_OWNER = "urn:actor:owner"
HDR = {"X-API-Key": "dev-key-123", "Content-Type": "application/json"}
CTX = "urn:test:observation:1"


def _app(root, obs=None, graphe=None):
    cfg = Config()
    cfg.storage_path = str(root)
    cfg.schema_path = str(root) + "/schemas"
    cfg.start_background = False
    cfg.dev_api_key = "dev-key-123"
    if obs is not None:
        cfg.observation = obs
    if graphe is not None:
        cfg.graphe = graphe
    app = create_app(cfg)
    app.config.update(TESTING=True)
    return app, cfg


def _client(app):
    return app.test_client()


def _hdr(actor=None, extra=None):
    h = dict(HDR)
    if actor is not None:
        h["X-Actor"] = actor
    if extra:
        h.update(extra)
    return h


def _put(c, oid, obj, actor=KEY_OWNER):
    r = c.put("/objects/" + oid, json=obj, headers=_hdr(actor))
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    return r


def _get(c, oid, actor=None):
    h = {"X-API-Key": "dev-key-123"}
    if actor is not None:
        h["X-Actor"] = actor
    return c.get("/objects/" + oid, headers=h)


def _patch(c, oid, doc, actor=KEY_OWNER):
    h = _hdr(actor)
    h["Content-Type"] = "application/json-patch+json"
    return c.patch("/objects/" + oid, json=doc, headers=h)


def _stats(c, oid, actor=KEY_OWNER):
    r = c.get("/objects/" + oid + "/stats", headers=_hdr(actor))
    assert r.status_code == 200, (r.status_code, r.get_data(as_text=True))
    return r.get_json()


def _note(oid, **fields):
    obj = {"@context": CTX, "@type": "Note", "@id": oid, "title": "x"}
    obj.update(fields)
    return obj


OBS = {"enabled": True, "storage": {"flushIntervalSeconds": 0}}


def test_observation_lifecycle_interactions_evolution_and_no_recursion(tmp_path):
    app, _ = _app(tmp_path, OBS)
    c = _client(app)
    oid = "urn:obs:note:1"
    _put(c, oid, _note(oid, title="one", count=1))
    v1 = c.get("/objects/" + oid, headers=_hdr()).get_json()
    assert v1["version"] == 1 and v1["lastModified"]

    # read by a declared actor, then by an undeclared caller
    assert _get(c, oid, KEY_OWNER).status_code == 200
    assert _get(c, oid).status_code == 200

    # content-only update
    _put(c, oid, _note(oid, title="two", count=1))
    after_content = _stats(c, oid)
    assert after_content["_stats"]["evolution"]["contentChanges"] == 1
    assert after_content["_stats"]["evolution"]["structureChanges"] == 0
    assert after_content["_stats"]["lifecycle"]["lastChangedAt"]
    assert after_content["_stats"]["interactions"]["incoming"]["read"] == {
        "success": 3, "failed": 0}
    actors = after_content["_stats"]["actors"]
    assert actors[KEY_OWNER]["attribution"] == "declared"
    assert actors[KEY_OWNER]["incoming"]["update"] == 1
    assert actors["unknown"]["identity"] is None
    assert actors["unknown"]["attribution"] == "unknown"

    # successful no-op update: interaction counted, not a content change
    _put(c, oid, _note(oid, title="two", count=1))
    after_noop = _stats(c, oid)
    assert after_noop["_stats"]["evolution"]["contentChanges"] == 1
    assert after_noop["_stats"]["interactions"]["incoming"]["update"]["success"] == 2

    # add property
    r = _patch(c, oid, [{"op": "add", "path": "/extra", "value": "x"}])
    assert r.status_code == 200, r.get_data(as_text=True)
    # change value type only
    r = _patch(c, oid, [{"op": "replace", "path": "/count", "value": "one"}])
    assert r.status_code == 200
    # add canonical reference property
    ref = "urn:uuid:88888888-8888-4888-8888-888888888888"
    r = _patch(c, oid, [{"op": "add", "path": "/ref", "value": ref}])
    assert r.status_code == 200
    st = _stats(c, oid)
    ev = st["_stats"]["evolution"]
    assert ev["contentChanges"] == 4
    assert ev["propertiesAdded"] == 2
    assert ev["propertyTypesChanged"] == 1
    assert ev["structureChanges"] == 3
    assert ev["referencesAdded"] == 1

    # remove property containing the reference
    r = _patch(c, oid, [{"op": "remove", "path": "/ref"}])
    assert r.status_code == 200
    st = _stats(c, oid)
    assert st["_stats"]["evolution"]["propertiesRemoved"] == 1
    assert st["_stats"]["evolution"]["referencesRemoved"] == 1

    # hooks added, changed, removed through PUT; their code is never exposed
    code1 = {"language": "python", "code": "def run(obj, params, save, load, delete):\n    return 1\n"}
    code2 = {"language": "python", "code": "def run(obj, params, save, load, delete):\n    return 2\n"}
    base = _note(oid, title="two", count="one", extra="x")
    base["_private"] = {"hooks": {"ping": code1}}
    _put(c, oid, base)
    st = _stats(c, oid)
    assert st["_stats"]["evolution"]["hooksAdded"] == 1
    assert st["_stats"]["evolution"]["hooksChanged"] == 0
    base["_private"] = {"hooks": {"ping": code2}}
    _put(c, oid, base)
    st = _stats(c, oid)
    assert st["_stats"]["evolution"]["hooksChanged"] == 1
    base["_private"] = {}
    _put(c, oid, base)
    st = _stats(c, oid)
    assert st["_stats"]["evolution"]["hooksRemoved"] == 1
    assert "def run" not in json.dumps(st)
    # structural/metadata comparisons exclude version and lastModified
    same = diff_entities({"@id": "a", "version": 1, "lastModified": "x", "v": 1},
                         {"@id": "a", "version": 9, "lastModified": "y", "v": 1})
    assert same["contentChanges"] == 0 and same["structureChanges"] == 0

    # lifecycle fields
    lc = st["_stats"]["lifecycle"]
    assert lc["createdAt"] and lc["observationStartedAt"] and lc["firstAccessedAt"]
    assert lc["lastAccessedAt"] and lc["lastChangedAt"] and lc["lastActiveAt"]
    # retrieval does not observe itself
    before = json.dumps(st, sort_keys=True)
    for _ in range(3):
        assert json.dumps(_stats(c, oid), sort_keys=True) == before
    # versions/semantic timestamps unaffected by statistics updates
    got = c.get("/objects/" + oid, headers=_hdr()).get_json()
    assert got["version"] >= 1 and got["title"] == "two"
    assert _get(c, oid, KEY_OWNER).status_code == 200
    # stats GET does not add a read to the entity
    st2 = _stats(c, oid)
    assert st2["_stats"]["interactions"]["incoming"]["read"]["success"] == 5


def test_observation_legacy_hook_graphe_attribution_and_shared_behaviour(tmp_path):
    target_id = "urn:obs:target:1"
    hook_id = "urn:obs:hook:1"
    bad_id = "urn:obs:hook:bad"
    beh_id = "urn:uuid:77777777-7777-4777-8777-777777777777"
    a_id, b_id = "urn:obs:shared:a", "urn:obs:shared:b"
    graphe_cfg = {
        "enabled": True, "principal": "graphe",
        "bindings": [
            {"subject": a_id, "hook": "touch", "behaviour": beh_id, "revision": 1,
             "principal": "graphe", "operations": ["patch"], "targets": [a_id],
             "patchPaths": ["/touched"]},
            {"subject": b_id, "hook": "touch", "behaviour": beh_id, "revision": 1,
             "principal": "graphe", "operations": ["patch"], "targets": [b_id],
             "patchPaths": ["/touched"]},
        ],
    }
    app, cfg = _app(tmp_path, OBS, graphe=graphe_cfg)
    c = _client(app)
    api_actor = "urn:actor:api-caller"

    _put(c, target_id, _note(target_id, value=1))
    legacy_code = (
        "def run(obj, params, save, load, delete):\n"
        "    t = load(%r)\n"
        "    t['value'] = t.get('value', 0) + 1\n"
        "    save(t)\n"
        "    return {'ok': True}\n" % target_id
    )
    _put(c, hook_id, {"@context": CTX, "@type": "HookSet", "@id": hook_id,
                      "_private": {"hooks": {"bump": {"language": "python", "code": legacy_code}}}})
    fail_code = ("def run(obj, params, save, load, delete):\n"
                 "    raise ValueError('boom')\n")
    _put(c, bad_id, {"@context": CTX, "@type": "HookSet", "@id": bad_id,
                     "_private": {"hooks": {"fail": {"language": "python", "code": fail_code}}}})

    r = c.post("/objects/" + hook_id + "/hooks/bump", json={}, headers=_hdr(api_actor))
    assert r.status_code == 200, r.get_data(as_text=True)
    r = c.post("/objects/" + bad_id + "/hooks/fail", json={}, headers=_hdr(api_actor))
    assert r.status_code == 400

    hs = _stats(c, hook_id)
    bump = hs["_stats"]["behaviours"]["bump"]
    assert bump["invocations"] == 1 and bump["successful"] == 1 and bump["failed"] == 0
    assert bump["totalDurationMs"] >= 0
    assert bump["actors"][api_actor]["attribution"] == "declared"
    assert bump["behaviours"]["legacy"]["invocations"] == 1
    assert hs["_stats"]["interactions"]["incoming"]["invoke"] == {"success": 1, "failed": 0}
    assert hs["_stats"]["interactions"]["outgoing"]["read"]["success"] == 1
    assert hs["_stats"]["interactions"]["outgoing"]["update"]["success"] == 1

    bs = _stats(c, bad_id)
    fail = bs["_stats"]["behaviours"]["fail"]
    assert fail["invocations"] == 1 and fail["failed"] == 1 and fail["successful"] == 0
    assert bs["_stats"]["interactions"]["incoming"]["invoke"] == {"success": 0, "failed": 1}

    ts = _stats(c, target_id)
    assert ts["_stats"]["interactions"]["incoming"]["read"]["success"] >= 1
    assert ts["_stats"]["interactions"]["incoming"]["update"]["success"] >= 1
    assert ts["_stats"]["actors"][hook_id]["attribution"] == "runtime-established"
    assert ts["_stats"]["actors"][hook_id]["incoming"]["read"] == 1
    assert api_actor not in ts["_stats"]["actors"]

    # shared Graphe behaviour across two subjects
    payload = {"language": "graphe/0.1", "instructions": [
        {"patch": {"target": {"ref": {"root": "self", "path": "/@id"}},
                   "document": {"array": [
                       {"literal": {"op": "add", "path": "/touched", "value": True}}]}}},
        {"return": True},
    ]}
    behaviour_obj = {
        "@context": CTX, "@type": "Behaviour", "@id": beh_id,
        "name": "Shared touch",
        "description": "Marks one subject as touched.",
        "interface": {"version": "1.0", "subject": {}, "parameters": {},
                      "returns": {"type": "boolean"}, "effects": ["patch"]},
        "graphe": payload,
        "_private": {"acl": {"read": ["owner", "graphe"], "write": ["owner", "graphe"]}},
    }
    _put(c, beh_id, behaviour_obj)
    for oid, name in ((a_id, "A"), (b_id, "B")):
        obj = _note(oid, name=name)
        obj["_private"] = {"hooks": {"touch": {"runtime": "graphe", "behaviour": beh_id,
                                               "revision": 1}}}
        _put(c, oid, obj)
    for oid in (a_id, b_id):
        r = c.post("/objects/" + oid + "/hooks/touch", json={}, headers=_hdr(api_actor))
        assert r.status_code == 200, (oid, r.status_code, r.get_data(as_text=True))
        st = _stats(c, oid)
        hookstats = st["_stats"]["behaviours"]["touch"]
        assert hookstats["invocations"] == 1 and hookstats["successful"] == 1
        assert hookstats["behaviours"][beh_id]["revision"] == 1
        assert st["_stats"]["interactions"]["incoming"]["update"]["success"] == 1
        assert st["_stats"]["interactions"]["outgoing"]["update"]["success"] == 1
        assert st["_stats"]["actors"][oid]["attribution"] == "runtime-established"
        assert st["_stats"]["actors"][api_actor]["attribution"] == "declared"

    usage_stats = _stats(c, beh_id)
    usage = usage_stats["_stats"]["behaviours"]["$usage"]
    assert usage["invocations"] == 2 and usage["successful"] == 2
    assert set(usage["subjects"]) == {a_id, b_id}
    assert usage["revisions"]["1"]["invocations"] == 2


def test_observation_scope_categories_sources_actor_limit_access_and_retention(tmp_path):
    # scope
    root = tmp_path / "scope"
    excluded_id = "urn:obs:excluded:note"
    obs = {"enabled": True, "storage": {"flushIntervalSeconds": 0},
           "scope": {"includeTypes": ["Note"], "excludeTypes": ["Secret"],
                     "excludeEntities": [excluded_id]}}
    app, _ = _app(root, obs)
    c = _client(app)
    note_id, doc_id, secret_id = "urn:obs:scope:note", "urn:obs:scope:doc", "urn:obs:scope:secret"
    _put(c, note_id, _note(note_id))
    _put(c, doc_id, {"@context": CTX, "@type": "Document", "@id": doc_id, "title": "d"})
    _put(c, secret_id, {"@context": CTX, "@type": "Secret", "@id": secret_id, "title": "s"})
    _put(c, excluded_id, _note(excluded_id))
    assert _stats(c, note_id)["observed"] is True
    for oid in (doc_id, secret_id, excluded_id):
        st = _stats(c, oid)
        assert st["observed"] is False and st["entityPresent"] is True

    # categories
    root = tmp_path / "categories"
    obs = {"enabled": True, "storage": {"flushIntervalSeconds": 0},
           "collect": {"lifecycle": True, "interactions": True, "actors": False,
                       "evolution": False, "behaviours": False, "activity": False}}
    app, _ = _app(root, obs)
    c = _client(app)
    oid = "urn:obs:categories:1"
    _put(c, oid, _note(oid, title="a"))
    _put(c, oid, _note(oid, title="b"))
    st = _stats(c, oid)
    assert set(st["categories"]) == {"lifecycle", "interactions"}
    assert st["_stats"]["actors"] == {}
    assert st["_stats"]["evolution"]["contentChanges"] == 0
    assert st["_stats"]["behaviours"] == {}
    assert st["_stats"]["activity"] == {}
    assert st["_stats"]["lifecycle"]["lastChangedAt"] is not None
    assert st["_stats"]["interactions"]["incoming"]["update"]["success"] == 1

    # sources: legacy hook operations suppressed while outer API invocation remains
    root = tmp_path / "sources"
    target_id, hook_id = "urn:obs:sources:target", "urn:obs:sources:hook"
    obs = {"enabled": True, "storage": {"flushIntervalSeconds": 0},
           "sources": {"api": True, "legacyHooks": False}}
    app, _ = _app(root, obs)
    c = _client(app)
    _put(c, target_id, _note(target_id, value=1))
    code = ("def run(obj, params, save, load, delete):\n"
            "    t = load(%r)\n    t['value'] = 99\n    save(t)\n    return True\n" % target_id)
    _put(c, hook_id, {"@context": CTX, "@type": "HookSet", "@id": hook_id,
                      "_private": {"hooks": {"touch": {"language": "python", "code": code}}}})
    r = c.post("/objects/" + hook_id + "/hooks/touch", json={}, headers=_hdr("urn:actor:x"))
    assert r.status_code == 200
    assert _stats(c, hook_id)["_stats"]["behaviours"]["touch"]["invocations"] == 1
    tstats = _stats(c, target_id)
    assert "read" not in tstats["_stats"]["interactions"]["incoming"]
    assert "update" not in tstats["_stats"]["interactions"]["incoming"]

    # actor limit and overflow / access control / deleted entity / unobserved
    root = tmp_path / "limits"
    oid = "urn:obs:limits:1"
    obs = {"enabled": True, "storage": {"flushIntervalSeconds": 0},
           "retention": {"maxActorsPerEntity": 1}}
    app, _ = _app(root, obs)
    c = _client(app)
    restricted = _note(oid)
    restricted["_private"] = {"acl": {"stats": ["analyst"]}}
    _put(c, oid, restricted, actor="urn:actor:one")
    _get(c, oid, "urn:actor:two")
    st = _stats(c, oid, actor="analyst")
    assert len(st["_stats"]["actors"]) == 1
    assert st["_stats"]["actorsOverflow"]["incoming"]["read"] == 1
    assert st["truncated"] is True
    assert st["_stats"]["interactions"]["incoming"]["read"]["success"] == 1
    assert any("maxActorsPerEntity" in x for x in st["limitations"])
    # statistics ACL: ordinary read access does not authorise actor records
    assert c.get("/objects/" + oid + "/stats", headers=_hdr("intruder")).status_code == 403
    assert c.get("/objects/" + oid + "/stats", headers={"X-API-Key": "dev-key-123"}).status_code == 403
    assert _get(c, oid, "intruder").status_code == 200
    # deleted entity stats preserved
    r = c.delete("/objects/" + oid, headers=_hdr("urn:actor:one"))
    assert r.status_code == 200
    st = _stats(c, oid, actor="analyst")
    assert st["observed"] is True and st["entityPresent"] is False
    assert st["_stats"]["interactions"]["incoming"]["delete"]["success"] == 1
    assert any("no longer exists" in x for x in st["limitations"])
    assert _get(c, oid, "urn:actor:one").status_code == 404
    # neither entity nor stats: 404 with explicit unobserved observation
    r = c.get("/objects/urn:obs:missing:404/stats", headers=_hdr(KEY_OWNER))
    assert r.status_code == 404 and r.get_json()["observation"]["status"] == "unobserved"

    # retention pruning and config validation
    root = tmp_path / "retention"
    storage = FileStoragePlugin(str(root))
    eng = ObservationEngine({"enabled": True, "storage": {"flushIntervalSeconds": 0},
                             "retention": {"dailyAggregatesDays": 7}},
                            storage=storage)
    ctx = make_context(principal="operator", actor="urn:actor:a", source="api",
                       observation_actor="urn:actor:a", actor_attribution="declared")
    eng.record_operation("read", "urn:obs:retention", ctx, True, timestamp="2026-12-01T10:00:00Z")
    eng.record_operation("read", "urn:obs:retention", ctx, True, timestamp="2026-12-18T10:00:00Z")
    rec = eng._load_raw("urn:obs:retention")
    assert list(rec["activity"]) == ["2026-12-18"]
    assert rec["interactions"]["incoming"]["read"]["success"] == 2
    with pytest.raises(ObservationConfigError):
        parse_config({"unknown": True})
    with pytest.raises(ObservationConfigError):
        parse_config({"retention": {"dailyAggregatesDays": 0}})
    with pytest.raises(ObservationConfigError):
        parse_config({"sources": {"api": "yes"}})


def test_observation_disabled_reenabled_require_actor_persistence_and_buffering(tmp_path):
    root = tmp_path / "disabled"
    oid = "urn:obs:disabled:1"
    app, _ = _app(root, {"enabled": False})
    c = _client(app)
    _put(c, oid, _note(oid, title="before observation"))
    assert _stats(c, oid)["observed"] is False
    assert _stats(c, oid)["_stats"] is None
    assert _stats(c, oid)["observation"]["status"] == "unobserved"
    # no statistics files were created while disabled
    assert not (root / "statistics").exists()

    # enabling starts from now; historical create is not reconstructed
    app, _ = _app(root, OBS)
    c = _client(app)
    assert _get(c, oid, KEY_OWNER).status_code == 200
    st = _stats(c, oid)
    assert st["observed"] is True
    assert st["_stats"]["interactions"]["incoming"]["read"]["success"] == 1
    assert "create" not in st["_stats"]["interactions"]["incoming"]
    first_obj = c.get("/objects/" + oid, headers=_hdr()).get_json()
    assert st["_stats"]["lifecycle"]["createdAt"] == first_obj["lastModified"]
    v_before = first_obj["version"]

    # disabling stops updates but preserves collected statistics
    app, _ = _app(root, {"enabled": False})
    c = _client(app)
    assert _get(c, oid, KEY_OWNER).status_code == 200
    st = _stats(c, oid)
    assert st["_stats"]["interactions"]["incoming"]["read"]["success"] == 2
    assert st["observation"]["enabled"] is False
    # re-enabling resumes and does not reconstruct the disabled period
    app, _ = _app(root, OBS)
    c = _client(app)
    assert _get(c, oid, KEY_OWNER).status_code == 200
    st = _stats(c, oid)
    assert st["_stats"]["interactions"]["incoming"]["read"]["success"] == 3
    assert c.get("/objects/" + oid, headers=_hdr()).get_json()["version"] == v_before

    # requireActor
    root = tmp_path / "require"
    obs = {"enabled": True, "requireActor": True, "storage": {"flushIntervalSeconds": 0}}
    app, _ = _app(root, obs)
    c = _client(app)
    r = c.put("/objects/urn:obs:req:1", json=_note("urn:obs:req:1"), headers=HDR)
    assert r.status_code == 400 and r.get_json()["code"] == "OBSERVATION_ACTOR_REQUIRED"
    r = c.put("/objects/urn:obs:req:1", json=_note("urn:obs:req:1"),
              headers=_hdr("x" * 300))
    assert r.status_code == 400
    r = c.put("/objects/urn:obs:req:1", json=_note("urn:obs:req:1"),
              headers=_hdr("urn:actor:ok"))
    assert r.status_code == 201
    # invalid actor when not required is recorded as unknown, not rejected
    root = tmp_path / "invalid-actor"
    app, _ = _app(root, OBS)
    c = _client(app)
    _put(c, "urn:obs:badactor:1", _note("urn:obs:badactor:1"), actor="x" * 300)
    st = _stats(c, "urn:obs:badactor:1")
    assert st["_stats"]["actors"]["unknown"]["attribution"] == "unknown"

    # buffered persistence: visible in memory, lost on abrupt restart until flushed
    root = tmp_path / "buffer"
    obs = {"enabled": True, "storage": {"flushIntervalSeconds": 5}}
    app, _ = _app(root, obs)
    c = _client(app)
    buffered_id = "urn:obs:buffer:1"
    _put(c, buffered_id, _note(buffered_id))
    assert _stats(c, buffered_id)["observed"] is True
    assert any("buffered" in x for x in _stats(c, buffered_id)["limitations"])
    app2, _ = _app(root, OBS)
    assert _stats(_client(app2), buffered_id)["observed"] is False
    app.extensions["observation"].flush()
    assert _stats(_client(app2), buffered_id)["observed"] is True

    # persistence across restart with immediate writes
    root = tmp_path / "restart"
    app1, _ = _app(root, OBS)
    c1 = _client(app1)
    rid = "urn:obs:restart:1"
    _put(c1, rid, _note(rid))
    _get(c1, rid, KEY_OWNER)
    app2, _ = _app(root, OBS)
    st = _stats(_client(app2), rid)
    assert st["_stats"]["interactions"]["incoming"]["read"]["success"] == 1
    assert "create" in st["_stats"]["interactions"]["incoming"]


def test_observation_does_not_trigger_entity_hooks(tmp_path):
    """Statistics retrieval/writes never invoke entity lifecycle hooks."""
    marker_id = "urn:obs:marker:1"
    obj_id = "urn:obs:obj:1"
    app, _ = _app(tmp_path, OBS)
    c = _client(app)
    _put(c, marker_id, _note(marker_id, calls=0))
    code = (
        "def run(obj, params, save, load, delete):\n"
        "    m = load(%r)\n"
        "    m['calls'] = m.get('calls', 0) + 1\n"
        "    save(m)\n"
        "    return None\n" % marker_id
    )
    obj = _note(obj_id, title="one")
    obj["_private"] = {"hooks": {"onUpdate": {"language": "python", "code": code}}}
    _put(c, obj_id, obj)
    # create does not trigger onUpdate; one update triggers it exactly once
    _put(c, obj_id, _note(obj_id, title="two", _private=obj["_private"]))
    assert _stats(c, marker_id)["_stats"]["interactions"]["incoming"]["update"]["success"] == 1
    # reading statistics many times must not trigger any hook or add any write
    for _ in range(3):
        _stats(c, obj_id)
        _stats(c, marker_id)
    assert _stats(c, marker_id)["_stats"]["interactions"]["incoming"]["update"]["success"] == 1
    assert c.get("/objects/" + marker_id, headers=_hdr()).get_json()["calls"] == 1
    # an entity lifecycle update does not increment entity version because of stats
    got = c.get("/objects/" + obj_id, headers=_hdr()).get_json()
    assert got["version"] == 2 and got["title"] == "two"


def test_observation_query_events_and_federation(tmp_path):
    # Graphe query is outgoing on the querying entity; results are not reads.
    note_a, note_b = "urn:obs:query:a", "urn:obs:query:b"
    beh_id = "urn:uuid:66666666-6666-4666-8666-666666666666"
    subject_id = "urn:obs:query:subject"
    graphe_cfg = {"enabled": True, "principal": "graphe", "bindings": [
        {"subject": subject_id, "hook": "listNotes", "behaviour": beh_id, "revision": 1,
         "principal": "graphe", "operations": ["query"], "queryTypes": ["Note"]},
    ]}
    root = tmp_path / "query"
    app, _ = _app(root, OBS, graphe=graphe_cfg)
    c = _client(app)
    _put(c, note_a, _note(note_a, title="a"))
    _put(c, note_b, _note(note_b, title="b"))
    behaviour = {"context": CTX, "@context": CTX, "@type": "Behaviour", "@id": beh_id,
                 "name": "List notes", "description": "Queries notes.",
                 "interface": {"version": "1.0", "subject": {}, "parameters": {},
                               "returns": {"type": "array"}, "effects": ["query"]},
                 "graphe": {"language": "graphe/0.1", "instructions": [
                     {"let": {"name": "notes", "value": {"query": {"type": "Note"}}}},
                     {"return": {"ref": {"root": "vars", "path": "/notes"}}}]},
                 "_private": {"acl": {"read": ["owner", "graphe"], "write": ["owner", "graphe"]}}}
    _put(c, beh_id, behaviour)
    subject = _note(subject_id, title="subject")
    subject["_private"] = {"hooks": {"listNotes": {"runtime": "graphe", "behaviour": beh_id,
                                                   "revision": 1}}}
    _put(c, subject_id, subject)
    r = c.post("/objects/" + subject_id + "/hooks/listNotes", json={},
               headers=_hdr("urn:actor:q"))
    assert r.status_code == 200, r.get_data(as_text=True)
    ss = _stats(c, subject_id)
    assert ss["_stats"]["interactions"]["outgoing"]["query"] == {"success": 1, "failed": 0}
    assert "incoming" not in ss["_stats"]["interactions"] or "query" not in ss["_stats"]["interactions"]["incoming"]
    for nid in (note_a, note_b):
        ns = _stats(c, nid)
        assert "read" not in ns["_stats"]["interactions"]["incoming"]

    # Recognised event mechanism: POST /events delivers an event to a subscriber.
    root = tmp_path / "events"
    app, _ = _app(root, OBS)
    c = _client(app)
    actor_entity = "urn:obs:events:actor"
    subscriber = "urn:obs:events:sub"
    _put(c, actor_entity, _note(actor_entity, title="actor"))
    on_event = {"language": "python", "code": "def run(obj, params, save, load, delete):\n    return None\n"}
    sub_obj = _note(subscriber, title="sub")
    sub_obj["_private"] = {
        "subscriptions": [{"eventType": "order.created"}],
        "hooks": {"onEvent": on_event},
    }
    _put(c, subscriber, sub_obj)
    r = c.post("/events", json={"eventType": "order.created", "payload": {"x": 1}},
               headers=_hdr(actor_entity))
    assert r.status_code == 200, r.get_data(as_text=True)
    sub_stats = _stats(c, subscriber)
    assert sub_stats["_stats"]["interactions"]["incoming"]["event"] == {"success": 1, "failed": 0}
    assert sub_stats["_stats"]["behaviours"]["onEvent"]["invocations"] == 1
    actor_stats = _stats(c, actor_entity)
    assert actor_stats["_stats"]["interactions"]["outgoing"]["event"] == {"success": 1, "failed": 0}

    # Federated inbound/outbound observations preserve direction and trace id.
    import sym_support as ss_sym
    obs = {"enabled": True, "storage": {"flushIntervalSeconds": 0}}
    pair = ss_sym.Pair(tmp_path / "sym", extra_alpha={"observation": obs},
                       extra_beta={"observation": obs})
    try:
        alpha_api = lambda method, path, **kw: pair.api(pair.alpha, method, path, **kw)
        beta_api = lambda method, path, **kw: pair.api(pair.beta, method, path, **kw)
        beta_api("PUT", "/objects/" + ss_sym.P_ID, json_body=ss_sym.packaging_object())
        reader = "urn:actor:sym-reader"
        st, body, _ = alpha_api("GET", "/objects/" + ss_sym.P_ID,
                                headers={"X-Actor": reader})
        assert st == 200, body
        st, alpha_stats, _ = alpha_api("GET", "/objects/" + ss_sym.P_ID + "/stats",
                                       headers={"X-Actor": reader})
        assert st == 200 and alpha_stats["observed"] is True
        st, beta_stats, _ = beta_api("GET", "/objects/" + ss_sym.P_ID + "/stats",
                                     headers={"X-Actor": "urn:actor:stats"})
        assert st == 200 and beta_stats["observed"] is True
        assert alpha_stats["_stats"]["federation"]["outbound"]["read"]["success"] == 1
        assert beta_stats["_stats"]["federation"]["inbound"]["read"]["success"] == 1
        a_trace = alpha_stats["_stats"]["federation"]["recentTraces"][0]["traceId"]
        b_trace = beta_stats["_stats"]["federation"]["recentTraces"][0]["traceId"]
        assert a_trace and a_trace == b_trace
        assert beta_stats["_stats"]["interactions"]["incoming"]["read"]["success"] >= 1
        assert beta_stats["_stats"]["actors"]["sym:alpha"]["attribution"] == "runtime-established"
    finally:
        pair.stop()
