"""Existing SPEC-5 obligations. Run with the isolated conformance profiles."""
import http.client
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
import support

KEY = {"X-API-Key": "dev-key-123"}


@pytest.fixture
def client(tmp_path):
    if support.REMOTE:
        return support.remote_client()
    from app.api import create_app
    from app.config import Config
    return create_app(Config(storage_path=str(tmp_path), start_background=False,
                             schema_path=str(tmp_path / "schemas"))).test_client()


def full_status(client, headers):
    if not support.REMOTE:
        return client.get("/objects?full=1", headers=headers).status_code
    # urllib's Request reformats header names. Preserve spelling on the wire.
    url = urlsplit(support.REMOTE)
    if url.scheme not in ("http", "https"):
        raise ValueError("Expected HTTP or HTTPS test target")
    transport = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
    connection = transport(url.hostname, url.port, timeout=10)
    try:
        connection.request("GET", url.path.rstrip("/") + "/objects?full=1", headers=headers)
        response = connection.getresponse()
        response.read()
        return response.status
    finally:
        connection.close()


@pytest.mark.parametrize("name", ["X-API-Key", "X-Api-Key", "x-api-key"])
def test_a_key_header_name_is_matched_in_any_case(client, name):
    assert full_status(client, {}) == 401
    assert full_status(client, {name: "dev-key-123"}) == 200


def test_a_key_takes_precedence_over_a_bearer(client):
    bearer = {"Authorization": "Bearer dev-key-123"}
    assert full_status(client, bearer) == 200
    assert full_status(client, {**bearer, "X-API-Key": "invalid-test-value"}) == 401


def test_replacement_drops_omitted_public_fields(client):
    path = "/objects/urn:example:contract:" + uuid4().hex
    base = {"@context": "urn:example:context:1", "@type": "Note"}
    assert client.put(path, json=dict(base, title="Old"), headers=KEY).status_code == 201
    try:
        assert client.put(path, json=base, headers=KEY).status_code == 200
        obj = client.get(path).get_json()
        assert "title" not in obj
        assert obj["version"] == 2
    finally:
        client.delete(path, headers=KEY)


def test_failed_replacement_preserves_prior_state(client):
    path = "/objects/urn:example:contract:" + uuid4().hex
    base = {"@context": "urn:example:context:1", "@type": "Note", "title": "Original"}
    assert client.put(path, json=base, headers=KEY).status_code == 201
    try:
        original = client.get(path + "?full=1", headers=KEY).get_json()
        bad = dict(base, title="Changed", _private={"hooks": {"example": {
            "language": "python", "code": "return 1"}}})
        assert client.put(path, json=bad, headers=KEY).status_code == 400
        assert client.get(path + "?full=1", headers=KEY).get_json() == original
    finally:
        client.delete(path, headers=KEY)
