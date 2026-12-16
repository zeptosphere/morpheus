"""Opt-in proposal checks. Deliberately excluded from default pytest discovery."""
from uuid import uuid4

import pytest
import support

KEY = {"X-API-Key": "dev-key-123"}
BASE = {"@context": "urn:example:context:1", "@type": "Note"}
PRIVATE = {"hooks": {"readTitle": {"language": "python",
           "code": "def run(obj, params, save, load, delete):\n    return obj['title']"}}}


@pytest.fixture
def existing(tmp_path):
    if support.REMOTE:
        client = support.remote_client()
    else:
        from app.api import create_app
        from app.config import Config
        client = create_app(Config(storage_path=str(tmp_path), start_background=False,
                                   schema_path=str(tmp_path / "schemas"))).test_client()
    path = "/objects/urn:example:candidate:" + uuid4().hex
    initial = dict(BASE, title="Old", body="discard", _private=PRIVATE)
    assert client.put(path, json=initial, headers=KEY).status_code == 201
    try:
        yield client, path
    finally:
        client.delete(path, headers=KEY)


def test_omission_preserves_private_behaviour(existing):
    client, path = existing
    r = client.put(path, json=dict(BASE, title="New"), headers=KEY)
    assert r.status_code == 200 and "_private" not in r.get_json()
    assert "_private" not in client.get(path).get_json()
    stored = client.get(path + "?full=1", headers=KEY).get_json()
    assert "body" not in stored and stored["_private"] == PRIVATE
    assert client.post(path + "/hooks/readTitle", json={}, headers=KEY).get_json() == "New"


@pytest.mark.parametrize("replacement", [{}, {"aliases": ["urn:example:previous"]}])
def test_explicit_private_section_replaces_in_full(existing, replacement):
    client, path = existing
    r = client.put(path, json=dict(BASE, title="New", _private=replacement), headers=KEY)
    assert r.status_code == 200
    stored = client.get(path + "?full=1", headers=KEY).get_json()
    assert stored["_private"] == replacement
    assert client.post(path + "/hooks/readTitle", json={}, headers=KEY).status_code == 400


def test_native_file_interchange_accepts_equivalent_encodings(tmp_path):
    """S6-20 is a local check of the Python file binding only."""
    if support.REMOTE:
        pytest.skip("native file binding requires direct access to an isolated store")
    import json
    from urllib.parse import quote
    from app.storage.file import FileStoragePlugin
    store = FileStoragePlugin(tmp_path)
    oid = "urn:example:field/été"
    note = dict(BASE, title="Café au lac", **{"@id": oid})
    path = tmp_path / "objects" / (quote(oid, safe="") + ".json")
    for options in ({"ensure_ascii": True, "separators": (",", ":")},
                    {"ensure_ascii": False, "indent": 4, "sort_keys": True}):
        path.write_text(json.dumps(note, **options), encoding="utf-8")
        assert store.load(oid) == note
        assert store.list() == [note]
