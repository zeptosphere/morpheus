"""PATCH /objects/{id}: SPEC-6 draft 3 JSON Patch prerequisite for SYM-01.

Run: .venv/bin/python -m pytest -q tests/test_patch.py
"""
import json
import shutil

import pytest

from app.api import create_app
from app.config import Config

KEY = {"X-API-Key": "dev-key-123"}
JP = "application/json-patch+json"
BASE = "urn:dev:sodea:test"


def _client(tmp_path):
    cfg = Config()
    cfg.storage_path = str(tmp_path)
    cfg.schema_path = str(tmp_path / "schemas")
    cfg.start_background = False
    app = create_app(cfg)
    app.config.update(TESTING=True)
    return app.test_client()


@pytest.fixture()
def client(tmp_path):
    c = _client(tmp_path)
    yield c
    shutil.rmtree(tmp_path, ignore_errors=True)


def _put(client, oid, obj, headers=None):
    body = {"@context": "https://sodea.org/context/dev", "@type": "Note"}
    body.update(obj)
    h = dict(KEY)
    h.update(headers or {})
    r = client.put("/objects/" + oid, json=body, headers=h)
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    return r


def _patch(client, oid, patch, headers=None):
    h = {"Content-Type": JP}
    h.update(KEY)
    h.update(headers or {})
    return client.patch("/objects/" + oid, data=json.dumps(patch), headers=h,
                        content_type=JP)


def _full(client, oid):
    return client.get("/objects/%s?full=1" % oid, headers=KEY).get_json()


def test_patch_requires_credential(client):
    oid = BASE + ":p-auth"
    _put(client, oid, {"title": "a"})
    r = client.patch("/objects/" + oid, data=json.dumps([]), content_type=JP)
    assert r.status_code == 401


def test_patch_rejects_wrong_media_type(client):
    oid = BASE + ":p-media"
    _put(client, oid, {"title": "a"})
    r = client.patch("/objects/" + oid, json=[{"op": "replace", "path": "/title", "value": "b"}],
                     headers=KEY)
    assert r.status_code == 415
    assert _full(client, oid)["title"] == "a"


def test_options_advertises_accept_patch(client):
    oid = BASE + ":p-opt"
    _put(client, oid, {"title": "a"})
    r = client.options("/objects/" + oid, headers=KEY)
    assert r.status_code in (200, 204)
    assert r.headers.get("Accept-Patch") == JP
    assert "PATCH" in r.headers.get("Allow", "")


def test_patch_changes_only_selected_field_and_preserves_private(client):
    oid = BASE + ":p-one"
    hook = ("def run(obj, params, save, load, delete):\n"
            "    obj['touched'] = int(obj.get('touched', 0)) + 1\n"
            "    save(obj)\n"
            "    return {'touched': obj['touched']}\n")
    _put(client, oid, {
        "title": "Old title", "body": "Keep this body", "coordinates": {"x": 1, "y": 2},
        "_private": {"hooks": {"onUpdate": {"language": "python", "code": hook},
                               "note": {"language": "python", "code": hook}},
                     "owner": "alice"},
    })
    before = _full(client, oid)
    assert before["version"] == 1

    r = _patch(client, oid, [{"op": "test", "path": "/version", "value": 1},
                             {"op": "replace", "path": "/title", "value": "New title"}])
    assert r.status_code == 200, r.get_data(as_text=True)
    public = r.get_json()
    assert public["title"] == "New title"
    assert "body" in public and public["body"] == "Keep this body"
    assert public["coordinates"] == {"x": 1, "y": 2}
    assert "_private" not in public
    assert public["version"] == 2 and public["@id"] == oid

    after = _full(client, oid)
    assert after["_private"]["owner"] == "alice"
    assert after["_private"]["hooks"]["note"]["code"] == hook
    assert after["touched"] == 1          # onUpdate ran once after commit

    # the retained behaviour still works
    r = client.post("/objects/%s/hooks/note" % oid, json={}, headers=KEY)
    assert r.status_code == 200 and r.get_json()["touched"] == 2


def test_patch_failed_test_rolls_back_and_does_not_advance_version(client):
    oid = BASE + ":p-test"
    hook = ("def run(obj, params, save, load, delete):\n"
            "    obj['touched'] = int(obj.get('touched', 0)) + 1\n"
            "    save(obj)\n"
            "    return {}\n")
    _put(client, oid, {"title": "a", "body": "b",
                       "_private": {"hooks": {"onUpdate": {"language": "python", "code": hook}}}})
    r = _patch(client, oid, [{"op": "replace", "path": "/title", "value": "changed"},
                             {"op": "test", "path": "/version", "value": 9}])
    assert r.status_code == 409
    obj = _full(client, oid)
    assert obj["title"] == "a" and obj["version"] == 1
    assert "touched" not in obj


def test_patch_test_only_and_empty_leave_metadata_unchanged(client):
    oid = BASE + ":p-noop"
    hook = ("def run(obj, params, save, load, delete):\n"
            "    obj['touched'] = int(obj.get('touched', 0)) + 1\n"
            "    save(obj)\n"
            "    return {}\n")
    _put(client, oid, {"title": "a",
                       "_private": {"hooks": {"onUpdate": {"language": "python", "code": hook}}}})
    before = _full(client, oid)
    r = _patch(client, oid, [{"op": "test", "path": "/title", "value": "a"}])
    assert r.status_code == 200 and r.get_json()["version"] == 1
    r = _patch(client, oid, [])
    assert r.status_code == 200 and r.get_json()["version"] == 1
    after = _full(client, oid)
    assert after["version"] == before["version"] and after["lastModified"] == before["lastModified"]
    assert "touched" not in after


def test_patch_validation_failure_is_422_and_atomic(client, tmp_path):
    schemas = tmp_path / "schemas"
    schemas.mkdir(parents=True, exist_ok=True)
    (schemas / "note.json").write_text(json.dumps({
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {"count": {"type": "integer"}},
    }))
    oid = BASE + ":p-schema"
    _put(client, oid, {"title": "a", "count": 1})
    r = _patch(client, oid, [{"op": "replace", "path": "/title", "value": "changed"},
                             {"op": "replace", "path": "/count", "value": "not an integer"}])
    assert r.status_code == 422
    obj = _full(client, oid)
    assert obj["title"] == "a" and obj["count"] == 1 and obj["version"] == 1


def test_patch_rejects_protected_fields(client):
    oid = BASE + ":p-prot"
    _put(client, oid, {"title": "a"})
    for path in ("/@id", "/version", "/lastModified", "/@type", "/@context"):
        r = _patch(client, oid, [{"op": "replace", "path": path, "value": "x"}])
        assert r.status_code in (400, 403), (path, r.status_code)
    r = _patch(client, oid, [{"op": "replace", "path": "", "value": {"@id": oid}}])
    assert r.status_code == 400
    r = _patch(client, oid, [{"op": "remove", "path": "/@id"}])
    assert r.status_code in (400, 403)
    assert _full(client, oid)["@id"] == oid


def test_patch_slug_conflict_409(client):
    a = BASE + ":p-slug-a"
    b = BASE + ":p-slug-b"
    _put(client, a, {"title": "a", "slug": "notes/a"})
    _put(client, b, {"title": "b", "slug": "notes/b"})
    r = _patch(client, b, [{"op": "replace", "path": "/slug", "value": "notes/a"}])
    assert r.status_code == 409
    assert _full(client, b)["slug"] == "notes/b"


def test_patch_is_by_exact_id_only(client):
    oid = BASE + ":p-exact"
    _put(client, oid, {"title": "a", "slug": "notes/exact"})
    r = _patch(client, "notes/exact", [{"op": "replace", "path": "/title", "value": "b"}])
    assert r.status_code == 404
    assert _full(client, oid)["title"] == "a"


def test_patch_missing_object_404_and_malformed_400(client):
    r = _patch(client, BASE + ":p-missing", [{"op": "replace", "path": "/title", "value": "x"}])
    assert r.status_code == 404
    oid = BASE + ":p-malformed"
    _put(client, oid, {"title": "a"})
    r = _patch(client, oid, {"op": "replace"})
    assert r.status_code == 400
    r = _patch(client, oid, [{"op": "bogus", "path": "/title", "value": "x"}])
    assert r.status_code == 400
    r = _patch(client, oid, [{"op": "replace", "path": "title", "value": "x"}])
    assert r.status_code == 400


def test_patch_json_patch_operations(client):
    oid = BASE + ":p-ops"
    _put(client, oid, {"title": "a", "tags": ["x"], "old": {"v": 1}})
    patch = [
        {"op": "add", "path": "/tags/-", "value": "z"},
        {"op": "add", "path": "/tags/0", "value": "w"},
        {"op": "remove", "path": "/tags/1"},
        {"op": "replace", "path": "/tags/0", "value": "first"},
        {"op": "copy", "from": "/title", "path": "/subtitle"},
        {"op": "move", "from": "/old/v", "path": "/number"},
        {"op": "test", "path": "/number", "value": 1},
    ]
    r = _patch(client, oid, patch)
    assert r.status_code == 200, r.get_data(as_text=True)
    obj = r.get_json()
    assert obj["tags"] == ["first", "z"]
    assert obj["subtitle"] == "a"
    assert obj["number"] == 1
    assert obj["old"] == {}
    assert obj["version"] == 2

    r = _patch(client, oid, [{"op": "remove", "path": "/subtitle"}])
    assert r.status_code == 200 and "subtitle" not in r.get_json()
    assert r.get_json()["version"] == 3


def test_patch_array_add_out_of_range_and_test_type_semantics(client):
    oid = BASE + ":p-arr"
    _put(client, oid, {"title": "a", "tags": ["x"], "flag": True})
    r = _patch(client, oid, [{"op": "add", "path": "/tags/5", "value": "y"}])
    assert r.status_code in (400, 409)
    # JSON true is not the number 1
    r = _patch(client, oid, [{"op": "test", "path": "/flag", "value": 1}])
    assert r.status_code == 409
    r = _patch(client, oid, [{"op": "test", "path": "/flag", "value": True}])
    assert r.status_code == 200


def test_patch_private_state_requires_explicit_private_authority(client):
    oid = BASE + ":p-private"
    try_private = ("def run(obj, params, save, load, delete):\n"
                   "    return entity.patch(obj['@id'], [{'op': 'replace', 'path': '/_private/note', 'value': 'hooked'}])\n")
    _put(client, oid, {"title": "a",
                       "_private": {"note": "original",
                                    "hooks": {"tryPrivate": {"language": "python",
                                                             "code": try_private}}}})
    # the authenticated operator credential holds private authority
    r = _patch(client, oid, [{"op": "replace", "path": "/_private/note", "value": "admin"}])
    assert r.status_code == 200
    # the hook principal does not, unless the object explicitly grants it
    r = client.post("/objects/%s/hooks/tryPrivate" % oid, json={}, headers=KEY)
    assert r.status_code == 400
    assert "PATCH_PRIVATE_FORBIDDEN" in json.dumps(r.get_json())
    assert _full(client, oid)["_private"]["note"] == "admin"

    r = _patch(client, oid, [{"op": "add", "path": "/_private/acl",
                              "value": {"private": ["hook"]}}])
    assert r.status_code == 200
    r = client.post("/objects/%s/hooks/tryPrivate" % oid, json={}, headers=KEY)
    assert r.status_code == 200
    assert _full(client, oid)["_private"]["note"] == "hooked"
