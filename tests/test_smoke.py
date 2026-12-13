"""Smoke tests for the consolidated Morpheus server.

Run:  .venv/bin/python -m pytest -q
These are the acceptance criteria of the consolidation plan, in code.
"""
import json
import shutil

import pytest

try:                       # the local app, when the suite runs in-process
    from app.api import create_app
    from app.config import Config
except ImportError:        # a conformance run against another implementation
    create_app = Config = None


import support


@pytest.fixture(autouse=True)
def _empty_space(request):
    support.clean_before_each_test(request)



KEY = {"X-API-Key": "dev-key-123"}
BASE = "urn:dev:sodea:test"


@pytest.fixture()
def client(tmp_path):
    if support.REMOTE:
        yield support.remote_client()
        return
    cfg = Config()
    cfg.storage_path = str(tmp_path)
    cfg.schema_path = str(tmp_path / "schemas")
    cfg.start_background = False
    app = create_app(cfg)
    app.config.update(TESTING=True)
    yield app.test_client()
    shutil.rmtree(tmp_path, ignore_errors=True)


def spec(**extra):
    obj = {"@context": "https://sodea.org/context/dev", "@type": "SpecEntry", "title": "hello"}
    obj.update(extra)
    return obj


def test_full_view_requires_a_credential(client):
    """_private carries hooks and the ownership record; it needs the write credential."""
    oid = "%s:private-view" % BASE
    client.put("/objects/%s" % oid, json=spec(_private={"hooks": {"x": {
        "language": "python", "code": "def run(obj, params, save, load, delete):\n    return {}"}}}), headers=KEY)

    assert client.get("/objects/%s" % oid).status_code == 200          # public view
    assert client.get("/objects/%s?full=1" % oid).status_code == 401   # private view, no key
    assert client.get("/objects?full=1").status_code == 401            # nor the whole collection

    with_key = client.get("/objects/%s?full=1" % oid, headers=KEY)
    assert with_key.status_code == 200
    assert "_private" in with_key.get_json()


# --------------------------------------------------------------------- basics
def test_index_and_health(client):
    assert client.get("/").get_json()["name"] == "Morpheus"
    assert client.get("/health/live").get_json() == {"status": "ok"}
    assert client.get("/health/ready").status_code == 200


# --------------------------------------------------------------------- auth
def test_write_requires_key(client):
    r = client.put("/objects/%s:auth" % BASE, json=spec())
    assert r.status_code == 401


def test_dev_key_accepted_as_bearer(client):
    """The editor sends Authorization: Bearer <dev key>; the server accepts either header."""
    r = client.put("/objects/%s:bearer" % BASE, json=spec(),
                   headers={"Authorization": "Bearer dev-key-123"})
    assert r.status_code == 201


def test_wrong_bearer_is_rejected(client):
    r = client.put("/objects/%s:bearer-bad" % BASE, json=spec(),
                   headers={"Authorization": "Bearer not-the-key"})
    assert r.status_code == 401


def test_events_requires_key(client):
    r = client.post("/events", json={"eventType": "Anything"})
    assert r.status_code == 401


# --------------------------------------------------------------------- objects
def test_create_then_update_versions(client):
    oid = "%s:versions" % BASE
    r1 = client.put("/objects/%s" % oid, json=spec(), headers=KEY)
    assert r1.status_code == 201
    assert r1.get_json()["version"] == 1
    assert "lastModified" in r1.get_json()

    r2 = client.put("/objects/%s" % oid, json=spec(title="changed"), headers=KEY)
    assert r2.status_code == 200
    assert r2.get_json()["version"] == 2


def test_collection_shape_and_private_stripping(client):
    oid = "%s:shape" % BASE
    client.put("/objects/%s" % oid, json=spec(_private={"hooks": {}}), headers=KEY)

    body = client.get("/objects").get_json()
    assert "@graph" in body
    assert body["@graph"][0]["@id"] == oid
    assert "_private" not in body["@graph"][0]

    full = client.get("/objects?full=1", headers=KEY).get_json()["@graph"][0]
    assert "_private" in full


def test_invalid_object_is_rejected(client):
    r = client.put("/objects/%s:bad" % BASE, json={"title": "no type"}, headers=KEY)
    assert r.status_code == 400


# --------------------------------------------------------------------- hooks
def test_python_hook_returns_result(client):
    oid = "%s:hook-py" % BASE
    obj = spec(_private={"hooks": {"shout": {
        "language": "python",
        "code": "def run(obj, params, save, load, delete):\n"
                "    return {'title': obj['title'].upper(), 'echo': params.get('word', '')}",
    }}})
    client.put("/objects/%s" % oid, json=obj, headers=KEY)

    r = client.post("/objects/%s/hooks/shout" % oid, json={"word": "x"}, headers=KEY)
    assert r.status_code == 200
    assert r.get_json() == {"title": "HELLO", "echo": "x"}


def test_javascript_hook_returns_result(client):
    try:
        import subprocess
        subprocess.run(["node", "--version"], capture_output=True, check=True)
    except Exception:
        pytest.skip("node not installed")

    oid = "%s:hook-js" % BASE
    obj = spec(_private={"hooks": {"js": {
        "language": "javascript",
        "code": "(obj, params) => ({ title: obj.title.toUpperCase(), echo: params.word || '' })",
    }}})
    client.put("/objects/%s" % oid, json=obj, headers=KEY)

    r = client.post("/objects/%s/hooks/js" % oid, json={"word": "y"}, headers=KEY)
    assert r.status_code == 200
    assert r.get_json() == {"title": "HELLO", "echo": "y"}


def test_missing_hook_is_a_client_error(client):
    oid = "%s:nohook" % BASE
    client.put("/objects/%s" % oid, json=spec(), headers=KEY)
    r = client.post("/objects/%s/hooks/nope" % oid, json={}, headers=KEY)
    assert r.status_code == 400


def test_python_hook_that_does_not_compile_is_refused(client):
    """A formatter once saved a reindented hook; refuse it at write time."""
    oid = "%s:hook-broken" % BASE
    obj = spec(_private={"hooks": {"onEvent": {
        "language": "python",
        "code": "def run(obj, params, save, load, delete):\n"
                "  entries = []\n"
                "return {'recorded': len(entries)}",
    }}})
    r = client.put("/objects/%s" % oid, json=obj, headers=KEY)
    assert r.status_code == 400
    body = r.get_json()
    assert body["hook"] == "onEvent"
    assert "will not compile" in body["msg"]
    # and nothing was stored
    assert client.get("/objects/%s" % oid).status_code == 404


def test_python_hook_without_run_is_refused(client):
    oid = "%s:hook-norun" % BASE
    obj = spec(_private={"hooks": {"tick": {"language": "python", "code": "x = 1"}}})
    r = client.put("/objects/%s" % oid, json=obj, headers=KEY)
    assert r.status_code == 400
    assert "must define run" in r.get_json()["msg"]


def test_hook_by_reference_runs_the_shared_code(client):
    """One object holds the code; another answers through it and sees itself."""
    shared = "%s:shared-hooks" % BASE
    client.put("/objects/%s" % shared, json=spec(
        title="Shared hooks",
        _private={"hooks": {"shout": {
            "language": "python",
            "code": "def run(obj, params, save, load, delete):\n"
                    "    return {'ran_for': obj['title'], 'echo': params.get('word', '')}",
        }}}), headers=KEY)

    caller = "%s:ref-caller" % BASE
    r = client.put("/objects/%s" % caller, json=spec(
        title="Caller",
        _private={"hooks": {"shout": {"$ref": "%s#shout" % shared}}}), headers=KEY)
    assert r.status_code in (200, 201)

    r = client.post("/objects/%s/hooks/shout" % caller, json={"word": "x"}, headers=KEY)
    assert r.status_code == 200
    assert r.get_json() == {"ran_for": "Caller", "echo": "x"}


def test_hook_reference_without_a_hook_name_uses_the_same_name(client):
    shared = "%s:shared-same" % BASE
    client.put("/objects/%s" % shared, json=spec(
        _private={"hooks": {"to_text": {
            "language": "python",
            "code": "def run(obj, params, save, load, delete):\n"
                    "    return 'shared text for ' + obj['title']",
        }}}), headers=KEY)

    caller = "%s:ref-same" % BASE
    client.put("/objects/%s" % caller, json=spec(
        _private={"hooks": {"to_text": {"$ref": shared}}}), headers=KEY)

    r = client.post("/objects/%s/hooks/to_text" % caller, json={}, headers=KEY)
    assert r.status_code == 200
    assert r.get_json() == "shared text for hello"


def test_broken_hook_reference_fails_when_called(client):
    caller = "%s:ref-broken" % BASE
    client.put("/objects/%s" % caller, json=spec(
        _private={"hooks": {"to_text": {"$ref": "%s:nowhere#to_text" % BASE}}}), headers=KEY)
    r = client.post("/objects/%s/hooks/to_text" % caller, json={}, headers=KEY)
    assert r.status_code == 400


# --------------------------------------------------------------------- events
def test_event_runs_on_event_hook(client):
    oid = "%s:subscriber" % BASE
    obj = spec(
        counter=0,
        _private={
            "subscriptions": [{"eventType": "Ping", "filter": {}}],
            "hooks": {"onEvent": {
                "language": "python",
                "code": "def run(obj, params, save, load, delete):\n"
                        "    obj['counter'] = obj.get('counter', 0) + 1\n"
                        "    save(obj)\n"
                        "    return {'ok': True}",
            }},
        },
    )
    client.put("/objects/%s" % oid, json=obj, headers=KEY)

    r = client.post("/events", json={"eventType": "Ping", "payload": {"a": 1}}, headers=KEY)
    assert r.status_code == 200

    after = client.get("/objects/%s?full=1" % oid, headers=KEY).get_json()
    assert after["counter"] == 1


def test_event_hook_can_trigger_a_follow_up_event(client):
    """A hook may answer an event with another event; the chain is bounded."""
    relay = "%s:relay" % BASE
    client.put("/objects/%s" % relay, json=spec(_private={
        "subscriptions": [{"eventType": "Ping", "filter": {}}],
        "hooks": {"onEvent": {
            "language": "python",
            "code": "def run(obj, params, save, load, delete):\n"
                    "    return {'trigger_event': {'eventType': 'Pong', 'payload': {'from': 'relay'}}}",
        }},
    }), headers=KEY)

    sink = "%s:sink" % BASE
    client.put("/objects/%s" % sink, json=spec(hits=0, _private={
        "subscriptions": [{"eventType": "Pong", "filter": {}}],
        "hooks": {"onEvent": {
            "language": "python",
            "code": "def run(obj, params, save, load, delete):\n"
                    "    obj['hits'] = obj.get('hits', 0) + 1\n"
                    "    obj['seenFrom'] = params['payload'].get('from')\n"
                    "    save(obj)\n"
                    "    return {'ok': True}",
        }},
    }), headers=KEY)

    client.post("/events", json={"eventType": "Ping", "payload": {}}, headers=KEY)

    after = client.get("/objects/%s?full=1" % sink, headers=KEY).get_json()
    assert after["hits"] == 1
    assert after["seenFrom"] == "relay"


def test_runaway_cascade_is_stopped(client):
    """A hook that re-emits its own event must not loop for ever."""
    oid = "%s:loop" % BASE
    client.put("/objects/%s" % oid, json=spec(hits=0, _private={
        "subscriptions": [{"eventType": "Loop", "filter": {}}],
        "hooks": {"onEvent": {
            "language": "python",
            "code": "def run(obj, params, save, load, delete):\n"
                    "    obj['hits'] = obj.get('hits', 0) + 1\n"
                    "    save(obj)\n"
                    "    return {'trigger_event': {'eventType': 'Loop', 'payload': {}}}",
        }},
    }), headers=KEY)

    r = client.post("/events", json={"eventType": "Loop", "payload": {}}, headers=KEY)
    assert r.status_code == 200

    after = client.get("/objects/%s?full=1" % oid, headers=KEY).get_json()
    assert after["hits"] <= 5        # bounded, not thousands


# --------------------------------------------------------------------- scheduler
@support.local_only
def test_tick_fires_on_schedule(tmp_path):
    cfg = Config()
    cfg.storage_path = str(tmp_path)
    cfg.schema_path = str(tmp_path / "schemas")
    cfg.start_background = True
    app = create_app(cfg)
    app.config.update(TESTING=True)
    client = app.test_client()

    oid = "%s:ticker" % BASE
    obj = spec(
        ticks=0,
        _private={
            "schedule": {"interval": "0.2s"},
            "hooks": {"onTick": {
                "language": "python",
                "code": "def run(obj, params, save, load, delete):\n"
                        "    obj['ticks'] = obj.get('ticks', 0) + 1\n"
                        "    save(obj)\n"
                        "    return None",
            }},
        },
    )
    client.put("/objects/%s" % oid, json=obj, headers=KEY)

    import time
    time.sleep(1.0)
    after = client.get("/objects/%s?full=1" % oid, headers=KEY).get_json()
    assert after["ticks"] >= 1


@support.local_only
def test_scheduler_survives_an_object_with_schedule_but_no_hook(tmp_path):
    """A schedule without an onTick hook used to kill the scheduler thread for good."""
    cfg = Config()
    cfg.storage_path = str(tmp_path)
    cfg.schema_path = str(tmp_path / "schemas")
    cfg.start_background = True
    app = create_app(cfg)
    app.config.update(TESTING=True)
    client = app.test_client()

    # the bad one: a schedule, no onTick
    client.put("/objects/%s:no-hook" % BASE, json=spec(_private={
        "schedule": {"interval": "0.1s"},
    }), headers=KEY)

    # the good one, created after it, must still tick
    good = "%s:still-ticks" % BASE
    client.put("/objects/%s" % good, json=spec(ticks=0, _private={
        "schedule": {"interval": "0.2s"},
        "hooks": {"onTick": {
            "language": "python",
            "code": "def run(obj, params, save, load, delete):\n"
                    "    obj['ticks'] = obj.get('ticks', 0) + 1\n"
                    "    save(obj)\n"
                    "    return None",
        }},
    }), headers=KEY)

    import time
    time.sleep(1.2)
    after = client.get("/objects/%s?full=1" % good, headers=KEY).get_json()
    assert after["ticks"] >= 1


# --------------------------------------------------------------------- public view
def test_public_prefix_boundary(client):
    oid = "%s:public" % BASE
    client.put("/objects/%s" % oid, json=spec(), headers=KEY)
    assert client.get("/public/objects/%s" % oid).status_code == 200

    impostor = "urn:dev:sodeaevil:thing"
    client.put("/objects/%s" % impostor, json=spec(), headers=KEY)
    assert client.get("/public/objects/%s" % impostor).status_code == 403
