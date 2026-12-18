"""CAPABILITY-RADAR-01 acceptance tests."""
import re

from app.api import create_app
from app.config import Config

import capability_radar_support as cs

KEY = "dev-key-123"
HDR = {"X-API-Key": KEY, "X-Actor": "owner"}


def _app(tmp_path, graphe):
    cfg = Config()
    cfg.storage_path = str(tmp_path)
    cfg.schema_path = str(tmp_path / "schemas")
    cfg.start_background = False
    cfg.graphe = graphe
    app = create_app(cfg)
    app.config.update(TESTING=True)
    return app.test_client()


def _put(client, oid, obj):
    r = client.put("/objects/" + oid, json=obj, headers=HDR)
    assert r.status_code in (200, 201), r.get_data(as_text=True)


def _get(client, oid):
    r = client.get("/objects/" + oid, headers=HDR)
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()


def _delete(client, oid):
    r = client.delete("/objects/" + oid, headers=HDR)
    assert r.status_code in (200, 204), r.get_data(as_text=True)


def _invoke(client, hook, params=None):
    return client.post("/objects/%s/hooks/%s" % (cs.CAPABILITY_RADAR_ID, hook),
                       json=params or {}, headers=HDR)


def _provision(client):
    _put(client, cs.CAP_SCAN_ID, cs.behaviour_object(cs.CAP_SCAN_ID, "Capability Radar — scan", cs.scan_payload()))
    _put(client, cs.CAP_SEARCH_ID, cs.behaviour_object(cs.CAP_SEARCH_ID, "Capability Radar — search", cs.search_payload()))
    _put(client, cs.CAP_INSPECT_ID, cs.behaviour_object(cs.CAP_INSPECT_ID, "Capability Radar — inspect", cs.inspect_payload()))
    _put(client, cs.CAP_DESCRIBE_ID, cs.behaviour_object(cs.CAP_DESCRIBE_ID, "Capability Radar — describe", cs.describe_payload()))
    _put(client, cs.CAPABILITY_RADAR_ID, cs.capability_radar_object())
    for obj in cs.demo_capability_entities():
        _put(client, obj["@id"], obj)


def test_capability_radar_scan_search_inspect_describe_update_delete_restart(tmp_path):
    client = _app(tmp_path, cs.graphe_config())
    _provision(client)
    radar = _get(client, cs.CAPABILITY_RADAR_ID)
    assert radar["version"] == 1 and radar["index"] == [] and radar["lastScan"] is None
    assert len(radar["capabilities"]) == 4

    d = _invoke(client, "describe").get_json()
    assert d["name"] == "Capability Radar" and d["scope"] == "local"
    assert d["indexSize"] == 0 and d["coveredEntities"] == 0 and d["lastScan"] is None
    assert len(d["capabilities"]) == 4
    assert _invoke(client, "search", {"text": "translate"}).get_json() == []
    assert _invoke(client, "inspect", {"entity": cs.TRANSLATOR_ID, "hook": "translate"}).get_json() == {}
    assert _get(client, cs.CAPABILITY_RADAR_ID)["version"] == 1

    r = _invoke(client, "scan")
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json() == 9
    radar = _get(client, cs.CAPABILITY_RADAR_ID)
    assert radar["version"] == 2 and len(radar["index"]) == 9
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", radar["lastScan"])
    keys = {(e["entity"], e["hook"]) for e in radar["index"]}
    expected = {(cs.CAPABILITY_RADAR_ID, h) for h in ("scan", "search", "inspect", "describe")}
    expected |= {
        (cs.TEXT_ID, "toMarkdown"), (cs.TEXT_ID, "summarise"),
        (cs.TRANSLATOR_ID, "translate"), (cs.STOCK_ID, "getQuote"),
        (cs.TRAVEL_ID, "createItinerary"),
    }
    assert keys == expected
    assert cs.HIDDEN_ID not in {e["entity"] for e in radar["index"]}
    assert cs.LEGACY_ID not in {e["entity"] for e in radar["index"]}
    assert cs.PLAIN_ID not in {e["entity"] for e in radar["index"]}
    translate = [e for e in radar["index"] if e["entity"] == cs.TRANSLATOR_ID][0]
    assert translate == {
        "entity": cs.TRANSLATOR_ID, "type": "Translator", "hook": "translate",
        "description": "Translate text into another language",
        "parameters": {"text": "string", "language": "string"},
        "returns": "string", "sideEffects": False,
    }

    # search matches hook OR description, case-insensitively, and deduplicates
    got = _invoke(client, "search", {"text": "translate"}).get_json()
    assert len(got) == 1 and got[0]["hook"] == "translate"
    got = _invoke(client, "search", {"text": "TRANSLATE"}).get_json()
    assert len(got) == 1 and got[0]["entity"] == cs.TRANSLATOR_ID
    got = _invoke(client, "search", {"text": "TEXT"}).get_json()
    assert {e["hook"] for e in got} == {"toMarkdown", "summarise", "translate"}
    got = _invoke(client, "search", {"text": "stock"}).get_json()
    assert len(got) == 1 and got[0]["hook"] == "getQuote"
    assert _invoke(client, "search", {"text": "no-such-capability"}).get_json() == []

    # inspect returns the capability interface, or null when there is no match
    one = _invoke(client, "inspect", {"entity": cs.TRANSLATOR_ID, "hook": "translate"}).get_json()
    assert one == translate
    assert _invoke(client, "inspect", {"entity": cs.TRANSLATOR_ID, "hook": "missing"}).get_json() == {}
    assert _invoke(client, "inspect", {"entity": cs.STOCK_ID, "hook": "translate"}).get_json() == {}

    d = _invoke(client, "describe").get_json()
    assert d["indexSize"] == 9 and d["coveredEntities"] == 5
    assert d["lastScan"] == radar["lastScan"]
    assert _get(client, cs.CAPABILITY_RADAR_ID)["version"] == 2

    # add a capability, rescan, search finds it
    t = _get(client, cs.TRANSLATOR_ID)
    t["capabilities"].append({
        "hook": "detectLanguage", "description": "Identify the language of a text",
        "parameters": {"text": "string"}, "returns": "string", "sideEffects": False})
    _put(client, cs.TRANSLATOR_ID, t)
    assert _invoke(client, "scan").get_json() == 10
    got = _invoke(client, "search", {"text": "detect"}).get_json()
    assert len(got) == 1 and got[0]["hook"] == "detectLanguage"
    assert _invoke(client, "describe").get_json()["coveredEntities"] == 5

    # delete an entity, rescan
    _delete(client, cs.STOCK_ID)
    assert _invoke(client, "scan").get_json() == 9
    assert _invoke(client, "search", {"text": "stock"}).get_json() == []
    d = _invoke(client, "describe").get_json()
    assert d["indexSize"] == 9 and d["coveredEntities"] == 4

    # restart over the same store
    before = _get(client, cs.CAPABILITY_RADAR_ID)
    client2 = _app(tmp_path, cs.graphe_config())
    d = _invoke(client2, "describe").get_json()
    assert d["indexSize"] == 9 and d["coveredEntities"] == 4 and d["lastScan"] == before["lastScan"]
    assert _invoke(client2, "inspect", {"entity": cs.TRANSLATOR_ID, "hook": "translate"}).get_json() == translate
    assert _get(client2, cs.CAPABILITY_RADAR_ID)["version"] == before["version"]


def test_capability_radar_hooks_are_graphe_and_limits_apply(tmp_path):
    client = _app(tmp_path, cs.graphe_config())
    _provision(client)
    full = client.get("/objects/%s?full=1" % cs.CAPABILITY_RADAR_ID, headers=HDR).get_json()
    for name in ("scan", "search", "inspect", "describe"):
        assert full["_private"]["hooks"][name]["runtime"] == "graphe"
        assert "code" not in full["_private"]["hooks"][name]
    c2 = _app(tmp_path / "limit", cs.graphe_config({"maxNodes": 5}))
    _provision(c2)
    r = _invoke(c2, "scan")
    assert r.status_code == 400 and r.get_json()["code"] == "GRAPHE_LIMIT"
    assert _get(c2, cs.CAPABILITY_RADAR_ID)["version"] == 1
    assert _get(c2, cs.CAPABILITY_RADAR_ID)["index"] == []
