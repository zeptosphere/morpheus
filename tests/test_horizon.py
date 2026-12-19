"""HORIZON-01 projection and time-semantics tests."""
import datetime

from app.api import create_app
from app.config import Config

HDR = {"X-API-Key": "dev-key-123", "Content-Type": "application/json"}


def _app(root, **cfg_over):
    cfg = Config()
    cfg.storage_path = str(root)
    cfg.schema_path = str(root) + "/schemas"
    cfg.start_background = False
    cfg.dev_api_key = "dev-key-123"
    for k, v in cfg_over.items():
        setattr(cfg, k, v)
    app = create_app(cfg)
    app.config.update(TESTING=True)
    return app


def _put(c, oid, obj, actor="owner"):
    body = {"@context": "https://sodea.org/context/1", "@id": oid, "slug": oid}
    body.update(obj)
    r = c.put("/objects/" + oid, json=body, headers={**HDR, "X-Actor": actor})
    assert r.status_code in (200, 201), r.get_data(as_text=True)
    return r.get_json()


def _proj(c, frm, to, tz="Europe/Paris", actor=None):
    h = {"X-API-Key": "dev-key-123"}
    if actor:
        h["X-Actor"] = actor
    r = c.get("/horizon-api/projection?from=%s&to=%s&tz=%s" % (frm, to, tz), headers=h)
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()


def test_overlap_all_day_timed_overnight_and_dst(tmp_path):
    app = _app(tmp_path)
    c = app.test_client()
    _put(c, "horizon/event/allday", {
        "@type": "CalendarEvent", "title": "Three days to yourself",
        "category": "personal", "status": "confirmed", "allDay": True,
        "startDate": "2026-12-23", "endDate": "2026-12-26", "timeZone": "Europe/Paris",
    })
    _put(c, "horizon/event/overnight", {
        "@type": "CalendarEvent", "title": "Overnight flight",
        "category": "travel", "status": "confirmed", "allDay": False,
        "start": "2026-12-24T23:30:00+01:00", "end": "2026-12-25T01:00:00+01:00",
        "timeZone": "Europe/Paris",
    })
    _put(c, "horizon/event/dst", {
        "@type": "CalendarEvent", "title": "DST morning",
        "category": "personal", "status": "confirmed", "allDay": False,
        "start": "2026-03-29T01:30:00Z", "end": "2026-03-29T03:30:00Z",
        "timeZone": "Europe/Paris",
    })
    # all-day exclusive end: 23-26 covers 23,24,25; not 26
    ids = [e["@id"] for e in _proj(c, "2026-12-24", "2026-12-24")["events"]]
    assert "horizon/event/allday" in ids and "horizon/event/overnight" in ids
    ids = [e["@id"] for e in _proj(c, "2026-12-26", "2026-12-26")["events"]]
    assert "horizon/event/allday" not in ids
    # overnight event appears on the arrival day
    ids = [e["@id"] for e in _proj(c, "2026-12-25", "2026-12-25")["events"]]
    assert "horizon/event/overnight" in ids
    # DST transition day: event instants are preserved; local day is 29 March
    ids = [e["@id"] for e in _proj(c, "2026-03-29", "2026-03-29")["events"]]
    assert "horizon/event/dst" in ids
    ids = [e["@id"] for e in _proj(c, "2026-03-30", "2026-03-30")["events"]]
    assert "horizon/event/dst" not in ids
    # same instant requested in another zone: 01:30Z is 02:30 Lisbon; still 29 Mar
    data = _proj(c, "2026-03-29", "2026-03-29", tz="Europe/Lisbon")
    assert "horizon/event/dst" in [e["@id"] for e in data["events"]]
    # display-zone boundary: 03:30Z on 29 March is still 28 March in Los Angeles
    ids = [e["@id"] for e in _proj(c, "2026-03-28", "2026-03-28", tz="America/Los_Angeles")["events"]]
    assert "horizon/event/dst" in ids
    ids = [e["@id"] for e in _proj(c, "2026-03-26", "2026-03-26", tz="America/Los_Angeles")["events"]]
    assert "horizon/event/dst" not in ids


def test_journey_membership_and_possibility_scheduling_refs(tmp_path):
    app = _app(tmp_path)
    c = app.test_client()
    _put(c, "horizon/place/lisbon", {
        "@type": "Place", "name": "Lisbon", "timeZone": "Europe/Lisbon",
        "address": "Lisboa, Portugal",
    })
    _put(c, "horizon/person/marc", {"@type": "Person", "name": "Marc"})
    _put(c, "horizon/journey/lisbon", {
        "@type": "Journey", "title": "Lisbon in December",
        "startDate": "2026-12-23", "endDate": "2026-12-25",
        "homeTimeZone": "Europe/Paris", "destinationTimeZone": "Europe/Lisbon",
        "destinations": ["horizon/place/lisbon"], "status": "confirmed",
    })
    _put(c, "horizon/event/dinner", {
        "@type": "CalendarEvent", "title": "Dinner with Marc",
        "category": "social", "status": "confirmed", "allDay": False,
        "start": "2026-12-24T19:30:00Z", "end": "2026-12-24T21:30:00Z",
        "timeZone": "Europe/Lisbon", "place": "horizon/place/lisbon",
        "participants": ["horizon/person/marc"], "journey": "horizon/journey/lisbon",
    })
    _put(c, "horizon/possibility/jazz", {
        "@type": "Possibility", "title": "Jazz at the dock",
        "description": "Small club", "place": "horizon/place/lisbon",
        "validFrom": "2026-12-01", "validTo": "2026-12-31",
        "durationMinutes": 120, "status": "saved",
        "journey": "horizon/journey/lisbon",
    })
    data = _proj(c, "2026-12-20", "2026-12-31")
    assert [j["@id"] for j in data["journeys"]] == ["horizon/journey/lisbon"]
    assert data["places"]["horizon/place/lisbon"]["name"] == "Lisbon"
    assert data["persons"]["horizon/person/marc"]["name"] == "Marc"
    dinner = next(e for e in data["events"] if e["@id"] == "horizon/event/dinner")
    assert dinner["journey"] == "horizon/journey/lisbon"
    assert data["possibilities"][0]["journey"] == "horizon/journey/lisbon"
    # remove association without deleting entities
    dinner.pop("journey", None)
    _put(c, "horizon/event/dinner", dinner)
    data2 = _proj(c, "2026-12-20", "2026-12-31")
    assert "horizon/event/dinner" in [e["@id"] for e in data2["events"]]
    assert "journey" not in next(e for e in data2["events"] if e["@id"] == "horizon/event/dinner")
    assert [j["@id"] for j in data2["journeys"]] == ["horizon/journey/lisbon"]
    assert c.get("/objects/horizon/place/lisbon", headers=HDR).status_code == 200


def test_projection_is_bounded_and_respects_access(tmp_path):
    app = _app(tmp_path)
    c = app.test_client()
    _put(c, "horizon/event/private", {
        "@type": "CalendarEvent", "title": "Health appointment",
        "category": "health", "status": "confirmed", "allDay": False,
        "start": "2026-12-02T09:00:00Z", "end": "2026-12-02T10:00:00Z",
        "timeZone": "Europe/Paris",
        "_private": {"acl": {"read": ["owner"], "write": ["owner"]}},
    })
    _put(c, "horizon/event/other-year", {
        "@type": "CalendarEvent", "title": "Last year",
        "category": "personal", "status": "confirmed", "allDay": True,
        "startDate": "2025-06-01", "endDate": "2025-06-02", "timeZone": "Europe/Paris",
    })
    assert _proj(c, "2026-12-01", "2026-12-31")["events"][0]["@id"] == "horizon/event/private"
    assert _proj(c, "2026-12-01", "2026-12-31", actor="apps/other")["events"] == []
    assert _proj(c, "2026-06-01", "2026-06-01")["events"] == []
    # no credential is refused
    r = c.get("/horizon-api/projection?from=2026-12-01&to=2026-12-02")
    assert r.status_code == 401
    r = c.get("/horizon-api/projection?from=nope&to=2026-12-02", headers=HDR)
    assert r.status_code == 400
    r = c.get("/horizon-api/projection?from=2026-12-02&to=2026-12-01", headers=HDR)
    assert r.status_code == 400


def test_demo_reset_only_removes_demo_scenario(tmp_path):
    app = _app(tmp_path)
    c = app.test_client()
    _put(c, "horizon/demo/event/demo-one", {
        "@type": "CalendarEvent", "title": "Demo lunch", "category": "social",
        "status": "confirmed", "allDay": True, "startDate": "2026-12-02",
        "endDate": "2026-12-03", "timeZone": "Europe/Paris", "demo": True,
    })
    _put(c, "horizon/event/real-one", {
        "@type": "CalendarEvent", "title": "Real lunch", "category": "social",
        "status": "confirmed", "allDay": True, "startDate": "2026-12-02",
        "endDate": "2026-12-03", "timeZone": "Europe/Paris",
    })
    r = c.post("/horizon-api/demo/reset", headers={"X-API-Key": "dev-key-123"})
    assert r.status_code == 200
    assert r.get_json()["deleted"] == 1
    graph = c.get("/objects?type=CalendarEvent&full=1", headers=HDR).get_json()["@graph"]
    ids = [o["@id"] for o in graph]
    assert "horizon/demo/event/demo-one" not in ids
    assert "horizon/event/real-one" in ids
