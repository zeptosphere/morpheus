"""HORIZON-01 mail-to-calendar extraction tests."""
import json

import pytest

import app.horizon.api as horizon_api
from app.api import create_app
from app.config import Config
from app.horizon.extract import (ExtractionError, build_entities, extract_with_llm,
                                 parse_extraction)

HDR = {"X-API-Key": "dev-key-123", "Content-Type": "application/json", "X-Actor": "apps/mail"}


def _app(root):
    cfg = Config()
    cfg.storage_path = str(root)
    cfg.schema_path = str(root) + "/schemas"
    cfg.start_background = False
    cfg.dev_api_key = "dev-key-123"
    app = create_app(cfg)
    app.config.update(TESTING=True)
    return app


def test_parse_extraction_event_journey_and_normalisation():
    raw = json.dumps({
        "journey": {"title": "Lisbon in December", "startDate": "2026-12-23",
                    "endDate": "2026-12-25", "destinationName": "Lisbon",
                    "destinationTimeZone": "Europe/Lisbon", "status": "confirmed"},
        "events": [
            {"title": "Lunch with Marc", "category": "social", "status": "confirmed",
             "allDay": False, "start": "2026-12-25T12:30:00+01:00",
             "end": "2026-12-25T14:00:00+01:00", "timeZone": "Europe/Paris",
             "locationName": "Le Bistrot", "participants": ["Marc", "Marc"],
             "travelMinutes": 25},
            {"title": "Flight home", "category": "travel", "status": "confirmed",
             "start": "2026-12-25T18:00:00+00:00", "end": "2026-12-25T21:30:00+00:00",
             "timeZone": "Europe/Lisbon", "endTimeZone": "Europe/Paris",
             "bookingReference": "DEMO-1"},
            {"title": "Time off", "allDay": True, "startDate": "2026-12-24",
             "endDate": "2026-12-26", "timeZone": "Europe/Lisbon"},
        ],
    })
    out = parse_extraction(raw)
    assert out["journey"]["title"] == "Lisbon in December"
    assert len(out["events"]) == 3
    lunch = out["events"][0]
    assert lunch["category"] == "social" and lunch["timeZone"] == "Europe/Paris"
    assert lunch["start"] == "2026-12-25T11:30:00Z"
    assert lunch["_participants"] == ["Marc"]
    assert lunch["_location"]["name"] == "Le Bistrot"
    flight = out["events"][1]
    assert flight["endTimeZone"] == "Europe/Paris"
    assert flight["bookingReference"] == "DEMO-1"
    allday = out["events"][2]
    assert allday["allDay"] is True
    assert allday["startDate"] == "2026-12-24" and allday["endDate"] == "2026-12-26"


def test_parse_extraction_no_details_and_bad_json():
    with pytest.raises(ExtractionError) as e:
        parse_extraction('{"journey": null, "events": []}')
    assert e.value.status == 422
    with pytest.raises(ExtractionError):
        parse_extraction("not json at all")


def test_extract_with_llm_retries_bad_json_and_uses_valid_json():
    calls = []

    def flaky(prompt, system=None, max_tokens=None, temperature=0):
        calls.append(prompt)
        if len(calls) == 1:
            return "I think it is lunch next Friday."
        return '```json\n{"journey": null, "events": [{"title": "Lunch with Marc", "category": "social", "status": "confirmed", "allDay": false, "start": "2026-12-25T12:30:00+01:00", "end": "2026-12-25T14:00:00+01:00", "timeZone": "Europe/Paris"}]}\n```'

    flaky.last = {"model": "test"}
    data, usage = extract_with_llm(flaky, {"subject": "Lunch", "body": "next Friday 12:30"}, "2026-12-19 10:00", "Europe/Paris")
    assert len(calls) == 2
    assert data["events"][0]["title"] == "Lunch with Marc"
    assert usage["model"] == "test"


def test_build_entities_reuses_place_and_person_and_links_journey():
    extraction = {
        "journey": {"title": "Lisbon", "startDate": "2026-12-23", "endDate": "2026-12-25",
                    "homeTimeZone": "Europe/Paris", "destinationTimeZone": "Europe/Lisbon",
                    "status": "confirmed",
                    "_destination": {"name": "Lisbon", "address": "", "timeZone": "Europe/Lisbon"}},
        "events": [{"title": "Dinner", "category": "social", "status": "confirmed",
                    "allDay": False, "start": "2026-12-24T19:00:00Z",
                    "end": "2026-12-24T21:00:00Z", "timeZone": "Europe/Lisbon",
                    "_location": {"name": "Lisbon", "address": "", "timeZone": "Europe/Lisbon"},
                    "_participants": ["Marc"]}],
    }
    places = [{"@id": "horizon/place/lisbon", "name": "Lisbon"}]
    persons = [{"@id": "horizon/person/marc", "name": "Marc"}]
    res = build_entities(extraction, places, persons, [], {"subject": "Trip", "messageId": "m1"})
    kinds = [o["@type"] for o in res["objects"]]
    assert kinds.count("Journey") == 1 and kinds.count("CalendarEvent") == 1
    assert not any(k == "Place" for k in kinds)
    ev = next(o for o in res["objects"] if o["@type"] == "CalendarEvent")
    assert ev["place"] == "horizon/place/lisbon"
    assert ev["participants"] == ["horizon/person/marc"]
    assert ev["journey"] == res["journey"]["@id"]
    assert ev["sourceMessageId"] == "m1"
    # same email again: nothing new, event skipped
    res2 = build_entities(extraction, places, persons, [ev], {"subject": "Trip", "messageId": "m1"},
                          existing_journeys=[next(o for o in res["objects"] if o["@type"] == "Journey")])
    assert res2["objects"] == []
    assert res2["journey"].get("reused") is True
    assert res2["skipped"] and res2["skipped"][0]["title"] == "Dinner"


def test_from_email_endpoint_creates_entities_and_is_idempotent(tmp_path, monkeypatch):
    app = _app(tmp_path)
    c = app.test_client()
    extraction = {
        "journey": {"title": "Lisbon", "startDate": "2026-12-23", "endDate": "2026-12-25",
                    "homeTimeZone": "Europe/Paris", "destinationTimeZone": "Europe/Lisbon",
                    "status": "confirmed",
                    "_destination": {"name": "Lisbon", "address": "", "timeZone": "Europe/Lisbon"}},
        "events": [{"title": "Lunch with Marc", "category": "social", "status": "confirmed",
                    "allDay": False, "start": "2026-12-24T12:30:00Z",
                    "end": "2026-12-24T14:00:00Z", "timeZone": "Europe/Lisbon",
                    "_location": {"name": "Le Bistrot", "address": "", "timeZone": ""},
                    "_participants": ["Marc"]}],
    }
    monkeypatch.setattr(horizon_api, "extract_with_llm",
                        lambda llm, email, now, tz: (extraction, {"model": "fake"}))
    body = {"subject": "Lunch and Lisbon", "body": "Lunch next Thursday at 12:30…",
            "from": "marc@example.invalid", "messageId": "<m1@example.invalid>"}
    r = c.post("/horizon-api/from-email", json=body, headers=HDR)
    assert r.status_code == 201, r.get_data(as_text=True)
    data = r.get_json()
    assert data["created"]["journey"]["title"] == "Lisbon"
    assert data["created"]["events"][0]["title"] == "Lunch with Marc"
    # the new objects exist and carry provenance
    ev_obj = c.get("/objects/" + data["created"]["events"][0]["@id"], headers=HDR).get_json()
    assert ev_obj["source"] == "mail"
    assert ev_obj["sourceMessageId"] == "<m1@example.invalid>"
    assert ev_obj["place"] in data["created"]["places"]
    assert ev_obj["journey"] == data["created"]["journey"]["@id"]
    # posting the same message again does not duplicate the event/journey
    r2 = c.post("/horizon-api/from-email", json=body, headers=HDR)
    assert r2.status_code in (200, 201), r2.get_data(as_text=True)
    data2 = r2.get_json()
    assert data2["created"]["events"] == []
    assert data2["created"]["journey"].get("reused") is True
    # no details is a clean 422 from the extractor
    monkeypatch.setattr(horizon_api, "extract_with_llm",
                        lambda *a, **k: (_ for _ in ()).throw(ExtractionError("No event details", 422, "HORIZON_NO_DETAILS")))
    r3 = c.post("/horizon-api/from-email", json=body, headers=HDR)
    assert r3.status_code == 422


def test_normalize_images_accepts_valid_and_skips_invalid():
    import base64
    from app.horizon.extract import normalize_images
    png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 20).decode()
    out, warnings = normalize_images([
        {"dataUrl": "data:image/png;base64," + png},
        {"dataUrl": "data:text/html;base64,PGgxPmhpPC9oMT4="},
        {"dataUrl": "data:image/svg+xml;base64,PHN2Zy8+"},
        {"dataUrl": "not a data url"},
        {"dataUrl": "data:image/png;base64,!!!not-base64!!!"},
    ])
    assert len(out) == 1 and out[0].startswith("data:image/png;base64,")
    assert len(warnings) == 4


def test_images_are_passed_to_the_model_for_vision():
    seen = {}

    def fake(prompt, system=None, max_tokens=None, temperature=0, images=None):
        seen["images"] = images
        seen["prompt"] = prompt
        return json.dumps({"journey": None, "events": [
            {"title": "Lunch from screenshot", "category": "social", "status": "confirmed",
             "allDay": False, "start": "2026-12-25T12:30:00+01:00",
             "end": "2026-12-25T13:30:00+01:00", "timeZone": "Europe/Paris"}]})

    out, usage = extract_with_llm(fake, {"subject": "See screenshot", "body": "Details attached"},
                                  "2026-12-19 10:00", "Europe/Paris",
                                  images=["data:image/png;base64,AAAA"])
    assert seen["images"] == ["data:image/png;base64,AAAA"]
    assert "Images attached: 1" in seen["prompt"]
    assert out["events"][0]["title"] == "Lunch from screenshot"
