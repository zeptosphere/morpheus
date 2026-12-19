"""Entity space dashboard overview aggregation tests."""
from app.api import create_app
from app.config import Config


HDR = {"X-API-Key": "dev-key-123", "Content-Type": "application/json"}


def _app(root):
    cfg = Config()
    cfg.storage_path = str(root)
    cfg.schema_path = str(root) + "/schemas"
    cfg.start_background = False
    cfg.dev_api_key = "dev-key-123"
    cfg.observation = {"enabled": True, "storage": {"flushIntervalSeconds": 0}}
    app = create_app(cfg)
    app.config.update(TESTING=True)
    return app


def test_overview_by_type_size_and_actor_directions(tmp_path):
    app = _app(tmp_path)
    c = app.test_client()
    actor = "urn:actor:reader"
    other = "urn:actor:other"
    note = {"@context": "urn:test:overview", "@type": "Note", "@id": "urn:test:note:one",
            "title": "one", "tags": ["x"]}
    reader = {"@context": "urn:test:overview", "@type": "Application",
              "@id": actor, "title": "Reader"}
    r = c.put("/objects/urn:test:note:one", json=note, headers={**HDR, "X-Actor": "urn:actor:owner"})
    assert r.status_code in (200, 201)
    r = c.put("/objects/" + actor, json=reader, headers={**HDR, "X-Actor": "urn:actor:owner"})
    assert r.status_code in (200, 201)

    # reader calls the Note
    r = c.get("/objects/urn:test:note:one", headers={**HDR, "X-Actor": actor})
    assert r.status_code == 200
    # other calls the reader entity
    r = c.get("/objects/" + actor, headers={**HDR, "X-Actor": other})
    assert r.status_code == 200
    # a no-actor read produces unknown attribution
    r = c.get("/objects/urn:test:note:one", headers={"X-API-Key": "dev-key-123"})
    assert r.status_code == 200

    r = c.get("/observation/overview", headers=HDR)
    assert r.status_code == 200, r.get_data(as_text=True)
    data = r.get_json()
    assert data["totals"]["objects"] == 2
    assert data["totals"]["observedObjects"] == 2
    assert data["totals"]["bytes"] > 0

    # by type: two objects, two types
    types = {row["type"]: row for row in data["byType"]}
    assert set(types) == {"Note", "Application"}
    assert types["Note"]["count"] == 1 and types["Note"]["observed"] == 1
    assert types["Application"]["count"] == 1

    # size buckets cover every object and sum to the total
    assert sum(b["count"] for b in data["size"]["buckets"]) == 2
    assert sum(b["bytes"] for b in data["size"]["buckets"]) == data["totals"]["bytes"]
    assert data["size"]["summary"]["min"] > 0

    # actor table: reader called the Note, and was called by other
    actors = {row["key"]: row for row in data["actors"]}
    assert actor in actors
    assert actors[actor]["attribution"] == "declared"
    assert actors[actor]["calling"]["total"] == 1
    assert actors[actor]["calling"]["ops"]["read"]["success"] == 1
    assert actors[actor]["beingCalled"]["total"] == 2  # create by owner + read by other
    assert actors[actor]["beingCalled"]["ops"]["read"]["success"] == 1
    assert "unknown" in actors
    assert actors["unknown"]["identity"] is None

    # per-object callers/callees
    objs = {o["id"]: o for o in data["observedObjects"]}
    note_obs = objs["urn:test:note:one"]
    callers = {a["identity"]: a for a in note_obs["callers"]}
    assert actor in callers and callers[actor]["ops"]["read"]["success"] == 1
    reader_obs = objs[actor]
    assert any(c["identity"] == other for c in reader_obs["callers"])
    assert any(c["identity"] == "urn:test:note:one" for c in reader_obs["callees"])
    # retrieval of the overview does not create observations
    assert data["observation"]["enabled"] is True
