"""Tests for Horizon travel photos (destination city / hotel covers)."""
import json
import os

from app.horizon.photos import apply_event_photo, ensure_photo, event_photo_target


def test_flight_destination_comes_from_title():
    t = event_photo_target({"title": "Flight BA729 Geneva to London", "category": "travel"})
    assert t["kind"] == "city"
    assert t["key"] == "city:london"
    assert t["name"] == "London"


def test_hotel_target_uses_place_name():
    t = event_photo_target(
        {"title": "Check in at Galle Face Hotel", "category": "travel", "icon": "hotel",
         "place": "horizon/place/galle"},
        places_by_id={"horizon/place/galle": {"@id": "horizon/place/galle", "name": "Galle Face Hotel"}},
    )
    assert t["kind"] == "hotel"
    assert t["key"] == "hotel:galle face hotel"
    assert t["name"] == "Galle Face Hotel"


def test_manifest_photo_is_reused_without_network(tmp_path):
    photos = tmp_path / "photos"
    photos.mkdir()
    (photos / "city-london.jpg").write_bytes(b"x" * 100)
    (photos / "index.json").write_text(json.dumps({
        "city:london": {"cover": "/horizon/photos/city-london.jpg", "credit": "Wikimedia Commons — A (CC BY-SA 4.0)"}
    }))
    out = ensure_photo({"kind": "city", "name": "London", "key": "city:london", "query": "London skyline"}, str(tmp_path))
    assert out == {"cover": "/horizon/photos/city-london.jpg",
                   "coverCredit": "Wikimedia Commons — A (CC BY-SA 4.0)"}


def test_apply_sets_cover_only_for_travel_targets(tmp_path):
    photos = tmp_path / "photos"
    photos.mkdir()
    (photos / "city-geneva.jpg").write_bytes(b"x" * 100)
    (photos / "index.json").write_text(json.dumps({
        "city:geneva": {"cover": "/horizon/photos/city-geneva.jpg", "credit": "Wikimedia Commons — B (CC0)"}
    }))
    ev = {"title": "Flight BA736 London to Geneva", "category": "travel"}
    assert apply_event_photo(ev, {}, {}, str(tmp_path)) is True
    assert ev["cover"] == "/horizon/photos/city-geneva.jpg"
    assert ev["coverCredit"] == "Wikimedia Commons — B (CC0)"
    dinner = {"title": "New Year's Eve", "category": "social"}
    assert apply_event_photo(dinner, {}, {}, str(tmp_path)) is False


def test_journey_target_city_and_hotel():
    from app.horizon.photos import apply_journey_photo, journey_photo_target
    t = journey_photo_target({"title": "Geneva to London"})
    assert t["key"] == "city:london"
    t = journey_photo_target({"title": "Colombo stay at Galle Face Hotel"})
    assert t["key"] == "hotel:galle face hotel"


def test_hotel_target_falls_back_to_destination_city_with_diacritics():
    t = event_photo_target(
        {"title": "Hotel Villa Singala check-in", "category": "travel", "icon": "hotel",
         "place": "hp", "journey": "hj"},
        places_by_id={"hp": {"name": "Hotel Villa Singala",
                             "address": "Carrer del Far, 0, Port de Pollenca, Islas Baleares, 07470, Spain"}},
        journeys_by_id={"hj": {"title": "Stay at Hotel Villa Singala, Port de Pollença"}},
    )
    assert t["key"] == "hotel:hotel villa singala"
    assert t["fallback"]["key"] == "city:port de pollenca"
    assert t["fallback"]["name"] == "Port de Pollença"
