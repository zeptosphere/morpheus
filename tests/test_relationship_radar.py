"""RELATIONSHIP-RADAR-01 acceptance tests."""
import re

from app.api import create_app
from app.config import Config

import relationship_radar_support as rs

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
    return client.post("/objects/%s/hooks/%s" % (rs.REL_RADAR_ID, hook),
                       json=params or {}, headers=HDR)


def _provision(client):
    _put(client, rs.REL_SCAN_ID, rs.behaviour_object(rs.REL_SCAN_ID, "Relationship Radar — scan", rs.scan_payload()))
    _put(client, rs.REL_SEARCH_ID, rs.behaviour_object(rs.REL_SEARCH_ID, "Relationship Radar — search", rs.search_payload()))
    _put(client, rs.REL_INSPECT_ID, rs.behaviour_object(rs.REL_INSPECT_ID, "Relationship Radar — inspect", rs.inspect_payload()))
    _put(client, rs.REL_DESCRIBE_ID, rs.behaviour_object(rs.REL_DESCRIBE_ID, "Relationship Radar — describe", rs.describe_payload()))
    _put(client, rs.REL_RADAR_ID, rs.relationship_radar_object())
    for obj in rs.demo_entities():
        _put(client, obj["@id"], obj)


def _edges(radar):
    return {(e["from"], e["predicate"], e["to"]) for e in radar["index"]}


def test_relationship_radar_scan_search_inspect_describe_update_delete_restart(tmp_path):
    client = _app(tmp_path, rs.graphe_config())
    _provision(client)
    radar = _get(client, rs.REL_RADAR_ID)
    assert radar["version"] == 1 and radar["index"] == [] and radar["lastScan"] is None
    assert len(radar["capabilities"]) == 4

    d = _invoke(client, "describe").get_json()
    assert d["name"] == "Relationship Radar" and d["scope"] == "local"
    assert d["indexSize"] == 0 and d["coveredEntities"] == 0 and d["lastScan"] is None
    assert _invoke(client, "search", {"text": "topic"}).get_json() == []
    i = _invoke(client, "inspect", {"entity": rs.NOTE_1}).get_json()
    assert i == {"entity": rs.NOTE_1, "outgoing": [], "incoming": []}
    assert _get(client, rs.REL_RADAR_ID)["version"] == 1

    r = _invoke(client, "scan")
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json() == 8
    radar = _get(client, rs.REL_RADAR_ID)
    assert radar["version"] == 2 and len(radar["index"]) == 8
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", radar["lastScan"])
    got = _edges(radar)
    expected = {
        (rs.NOTE_1, "topic", rs.TOPIC_1),
        (rs.NOTE_1, "related", rs.NOTE_2),
        (rs.NOTE_1, "related", rs.TOPIC_2),
        (rs.NOTE_2, "topic", rs.TOPIC_2),
        (rs.NOTE_2, "parents", rs.NOTE_1),
        (rs.DOC_1, "children", rs.PAGE_1),
        (rs.DOC_1, "dependsOn", rs.TOPIC_1),
        (rs.PAGE_1, "parent", rs.DOC_1),
    }
    assert got == expected
    # metadata, self ids, missing targets, hidden targets and nested objects produce no edges
    assert all(e["to"] != rs.HIDDEN_ID for e in radar["index"])
    assert all(e["to"] != rs.MISSING_ID for e in radar["index"])
    assert all(e["from"] != rs.HIDDEN_ID for e in radar["index"])
    assert all(e["from"] != e["to"] for e in radar["index"])
    assert not any(e["predicate"] in ("slug", "route", "nested") for e in radar["index"])
    entry = [e for e in radar["index"]
             if e["from"] == rs.NOTE_1 and e["predicate"] == "topic"][0]
    assert entry == {"from": rs.NOTE_1, "fromType": "Note",
                     "predicate": "topic", "to": rs.TOPIC_1}

    # search by source, type, predicate or target, ignoring case, distinct
    got = _invoke(client, "search", {"text": "topic"}).get_json()
    assert len(got) == 2 and {e["predicate"] for e in got} == {"topic"}
    got = _invoke(client, "search", {"text": "NOTE"}).get_json()
    assert len(got) == 5 and all(e["fromType"] == "Note" for e in got)
    got = _invoke(client, "search", {"text": rs.TOPIC_1}).get_json()
    assert {(e["from"], e["predicate"]) for e in got} == {
        (rs.NOTE_1, "topic"), (rs.DOC_1, "dependsOn")}
    got = _invoke(client, "search", {"text": "document"}).get_json()
    assert len(got) == 3 and {e["fromType"] for e in got} == {"Document", "DocumentSection"}
    assert _invoke(client, "search", {"text": "no-such-edge"}).get_json() == []

    # inspect returns outgoing and incoming edges for one entity
    i = _invoke(client, "inspect", {"entity": rs.NOTE_1}).get_json()
    assert i["entity"] == rs.NOTE_1
    assert {(e["predicate"], e["to"]) for e in i["outgoing"]} == {
        ("topic", rs.TOPIC_1), ("related", rs.NOTE_2), ("related", rs.TOPIC_2)}
    assert {(e["from"], e["predicate"]) for e in i["incoming"]} == {(rs.NOTE_2, "parents")}
    i = _invoke(client, "inspect", {"entity": rs.TOPIC_1}).get_json()
    assert i["outgoing"] == [] and len(i["incoming"]) == 2
    i = _invoke(client, "inspect", {"entity": "urn:uuid:no-such"}).get_json()
    assert i == {"entity": "urn:uuid:no-such", "outgoing": [], "incoming": []}

    d = _invoke(client, "describe").get_json()
    assert d["indexSize"] == 8 and d["coveredEntities"] == 6
    assert set(d["predicates"]) == {"topic", "related", "parents", "children", "dependsOn", "parent"}
    assert d["lastScan"] == radar["lastScan"]
    assert _get(client, rs.REL_RADAR_ID)["version"] == 2

    # add a field reference, rescan
    topic = _get(client, rs.TOPIC_1)
    topic["related"] = [rs.TOPIC_2]
    _put(client, rs.TOPIC_1, topic)
    assert _invoke(client, "scan").get_json() == 9
    assert _invoke(client, "search", {"text": rs.TOPIC_2}).get_json() != []

    # delete an entity, rescan: edges from and to it disappear
    _delete(client, rs.NOTE_2)
    assert _invoke(client, "scan").get_json() == 6
    radar = _get(client, rs.REL_RADAR_ID)
    assert all(rs.NOTE_2 not in (e["from"], e["to"]) for e in radar["index"])
    d = _invoke(client, "describe").get_json()
    assert d["indexSize"] == 6 and d["coveredEntities"] == 5

    # restart over the same store
    before = _get(client, rs.REL_RADAR_ID)
    client2 = _app(tmp_path, rs.graphe_config())
    d = _invoke(client2, "describe").get_json()
    assert d["indexSize"] == 6 and d["coveredEntities"] == 5
    assert d["lastScan"] == before["lastScan"]
    assert _edges(_get(client2, rs.REL_RADAR_ID)) == _edges(before)


def test_relationship_radar_hooks_are_graphe_and_limits_apply(tmp_path):
    client = _app(tmp_path, rs.graphe_config())
    _provision(client)
    full = client.get("/objects/%s?full=1" % rs.REL_RADAR_ID, headers=HDR).get_json()
    for name in ("scan", "search", "inspect", "describe"):
        assert full["_private"]["hooks"][name]["runtime"] == "graphe"
        assert "code" not in full["_private"]["hooks"][name]
    c2 = _app(tmp_path / "limit", rs.graphe_config({"maxNodes": 5}))
    _provision(c2)
    r = _invoke(c2, "scan")
    assert r.status_code == 400 and r.get_json()["code"] == "GRAPHE_LIMIT"
    assert _get(c2, rs.REL_RADAR_ID)["version"] == 1
    assert _get(c2, rs.REL_RADAR_ID)["index"] == []
