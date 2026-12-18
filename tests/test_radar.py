"""RADAR-01 acceptance tests: an ordinary Radar entity with three Graphe behaviours."""
import re

from app.api import create_app
from app.config import Config

import radar_support as rs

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
    return client.post("/objects/%s/hooks/%s" % (rs.RADAR_ID, hook),
                       json=params or {}, headers=HDR)


def _provision(client):
    _put(client, rs.SCAN_ID, rs.behaviour_object(rs.SCAN_ID, "Title Radar — scan", rs.scan_payload()))
    _put(client, rs.SEARCH_ID, rs.behaviour_object(rs.SEARCH_ID, "Title Radar — search", rs.search_payload()))
    _put(client, rs.DESCRIBE_ID, rs.behaviour_object(rs.DESCRIBE_ID, "Title Radar — describe", rs.describe_payload()))
    _put(client, rs.RADAR_ID, rs.radar_object())
    for oid, title in rs.NOTE_IDS:
        _put(client, oid, rs.note_object(oid, title))
    _put(client, rs.DOCUMENT_ID, rs.document_object())
    _put(client, rs.UNTITLED_ID, rs.note_object(rs.UNTITLED_ID, None))
    _put(client, rs.RESTRICTED_ID, rs.note_object(
        rs.RESTRICTED_ID, "Secret cold note",
        {"_private": {"acl": {"read": ["owner"], "write": ["owner"]}}}))


def test_radar_scan_search_describe_update_delete_and_restart(tmp_path):
    client = _app(tmp_path, rs.graphe_config())
    _provision(client)
    radar = _get(client, rs.RADAR_ID)
    assert radar["version"] == 1 and radar["index"] == [] and radar["lastScan"] is None
    assert radar["@type"] == "Radar" and radar["scope"] == "local"
    assert radar["capabilities"] == ["titleSearch"]

    # describe before scan, and search on the empty index, do not modify the Radar
    r = _invoke(client, "describe")
    assert r.status_code == 200, r.get_data(as_text=True)
    d = r.get_json()
    assert d["scope"] == "local" and d["capabilities"] == ["titleSearch"]
    assert d["indexSize"] == 0 and d["lastScan"] is None
    r = _invoke(client, "search", {"text": "cold"})
    assert r.status_code == 200 and r.get_json() == []
    assert _get(client, rs.RADAR_ID)["version"] == 1

    # scan indexes every visible title-bearing object, whatever its type
    r = _invoke(client, "scan")
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json() == 4
    radar = _get(client, rs.RADAR_ID)
    assert radar["version"] == 2 and len(radar["index"]) == 4
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", radar["lastScan"])
    entries = {e["entity"]: e for e in radar["index"]}
    assert set(entries) == {oid for oid, _ in rs.NOTE_IDS} | {rs.DOCUMENT_ID}
    assert rs.RESTRICTED_ID not in entries and rs.UNTITLED_ID not in entries
    for oid, title in rs.NOTE_IDS:
        assert entries[oid] == {"entity": oid, "type": "Note", "title": title}
    assert entries[rs.DOCUMENT_ID] == {
        "entity": rs.DOCUMENT_ID, "type": "Document", "title": "Cold chain documentation"}

    # case-insensitive substring search; miss returns [] and does not change the Radar
    for text in ("cold", "COLD", "ClImAtEs"):
        r = _invoke(client, "search", {"text": text})
        assert r.status_code == 200, r.get_data(as_text=True)
        got = r.get_json()
        expected = 1 if text.lower() == "climates" else 3
        assert len(got) == expected
    r = _invoke(client, "search", {"text": "no-such-word"})
    assert r.status_code == 200 and r.get_json() == []
    assert _get(client, rs.RADAR_ID)["version"] == 2

    d = _invoke(client, "describe").get_json()
    assert d["indexSize"] == 4 and d["lastScan"] == radar["lastScan"]
    assert _get(client, rs.RADAR_ID)["version"] == 2

    # modify a title, rescan, search reflects the new title
    _put(client, rs.NOTE_IDS[2][0], rs.note_object(rs.NOTE_IDS[2][0], "Sailing in cold weather"))
    assert _invoke(client, "scan").get_json() == 4
    got = _invoke(client, "search", {"text": "cold"}).get_json()
    assert len(got) == 4
    assert any(e["title"] == "Sailing in cold weather" for e in got)

    # delete an entity, rescan
    _delete(client, rs.NOTE_IDS[1][0])
    assert _invoke(client, "scan").get_json() == 3
    got = _invoke(client, "search", {"text": "cold"}).get_json()
    assert {e["title"] for e in got} == {
        "Travelling in cold climates", "Sailing in cold weather", "Cold chain documentation"}

    # restart over the same store: Radar and behaviour state persist
    before = _get(client, rs.RADAR_ID)
    client2 = _app(tmp_path, rs.graphe_config())
    d = _invoke(client2, "describe").get_json()
    assert d["indexSize"] == 3 and d["lastScan"] == before["lastScan"]
    got = _invoke(client2, "search", {"text": "COLD"}).get_json()
    assert len(got) == 3
    assert _get(client2, rs.RADAR_ID)["version"] == before["version"]


def test_radar_governance_and_limits(tmp_path):
    client = _app(tmp_path, rs.graphe_config())
    _provision(client)
    radar = _get(client, rs.RADAR_ID)
    hooks = client.get("/objects/%s?full=1" % rs.RADAR_ID, headers=HDR).get_json()["_private"]["hooks"]
    for name in ("scan", "search", "describe"):
        assert hooks[name]["runtime"] == "graphe"
        assert "code" not in hooks[name] and "language" not in hooks[name]
    # scan is refused if its execution budget is too small; the Radar is untouched
    root = tmp_path / "limit"
    c2 = _app(root, rs.graphe_config({"maxNodes": 5}))
    _provision(c2)
    r = _invoke(c2, "scan")
    assert r.status_code == 400 and r.get_json()["code"] == "GRAPHE_LIMIT"
    assert _get(c2, rs.RADAR_ID)["version"] == 1 and _get(c2, rs.RADAR_ID)["index"] == []

    # an unauthorised subject cannot invoke the Radar when the owner gate is configured
    root2 = tmp_path / "gate"
    cfg = Config()
    cfg.storage_path = str(root2)
    cfg.schema_path = str(root2 / "schemas")
    cfg.start_background = False
    cfg.graphe = rs.graphe_config()
    cfg.auth_password = "test-password"
    app = create_app(cfg)
    app.config.update(TESTING=True)
    c3 = app.test_client()
    r = c3.get("/objects/" + rs.RADAR_ID)
    assert r.status_code in (401, 302)
    r = c3.post("/objects/%s/hooks/scan" % rs.RADAR_ID, json={})
    assert r.status_code in (401, 302)


def test_behaviour_interfaces_are_discoverable_via_graphe_query(tmp_path):
    catalog_subject = "urn:uuid:80000000-0000-4000-8000-000000000090"
    catalog_behaviour = "urn:uuid:80000000-0000-4000-8000-000000000091"
    cfg = rs.graphe_config()
    cfg["bindings"].append({
        "subject": catalog_subject, "hook": "listBehaviours", "behaviour": catalog_behaviour,
        "revision": 1, "principal": "graphe", "operations": ["query"],
        "queryTypes": ["Behaviour"],
    })
    client = _app(tmp_path, cfg)
    _provision(client)
    _put(client, catalog_behaviour, {
        "@context": rs.CONTEXT, "@type": "Behaviour", "@id": catalog_behaviour,
        "name": "Behaviour catalogue",
        "description": "Lists Graphe behaviour entities with their interface declarations.",
        "interface": {
            "version": "1.0", "subject": {}, "parameters": {},
            "returns": {"type": "array", "description": "Behaviour entities.",
                        "items": {"type": "entityReference"}},
            "effects": ["query"],
        },
        "graphe": {"language": "graphe/0.1",
                   "instructions": [{"return": {"query": {"type": "Behaviour"}}}]},
    })
    _put(client, catalog_subject, {
        "@context": rs.CONTEXT, "@type": "Subject", "@id": catalog_subject,
        "name": "Behaviour catalogue subject",
        "_private": {"hooks": {"listBehaviours": {
            "runtime": "graphe", "behaviour": catalog_behaviour, "revision": 1}}},
    })
    r = client.post("/objects/%s/hooks/listBehaviours" % catalog_subject,
                    json={}, headers=HDR)
    assert r.status_code == 200, r.get_data(as_text=True)
    found = {b["@id"]: b for b in r.get_json()}
    assert {rs.SCAN_ID, rs.SEARCH_ID, rs.DESCRIBE_ID, catalog_behaviour} <= set(found)
    for bid in (rs.SCAN_ID, rs.SEARCH_ID, rs.DESCRIBE_ID, catalog_behaviour):
        b = found[bid]
        assert b["description"]
        iface = b["interface"]
        assert iface["version"] == "1.0"
        assert isinstance(iface["subject"], dict)
        assert isinstance(iface["parameters"], dict)
        assert isinstance(iface["returns"], dict)
        assert isinstance(iface["effects"], list)
    scan = found[rs.SCAN_ID]["interface"]
    assert scan["effects"] == ["query", "patch"]
    assert scan["subject"]["index"]["required"] is True
    search = found[rs.SEARCH_ID]["interface"]
    assert search["parameters"]["text"]["required"] is True
    assert search["returns"]["items"]["type"] == "object"


def test_interface_update_is_a_new_revision_subject_to_approval(tmp_path):
    client = _app(tmp_path, rs.graphe_config())
    _provision(client)
    changed = rs.behaviour_object(rs.SCAN_ID, "Title Radar — scan", rs.scan_payload())
    changed["interface"]["description"] = "Rebuilds the Title Radar index from all visible titled objects."
    _put(client, rs.SCAN_ID, changed)
    assert _get(client, rs.SCAN_ID)["version"] == 2
    r = _invoke(client, "scan")
    assert r.status_code == 409 and r.get_json()["code"] == "GRAPHE_BEHAVIOUR_REVISION"
    r = client.post("/graphe/admin/approve", json={
        "subject": rs.RADAR_ID, "hook": "scan", "behaviour": rs.SCAN_ID, "revision": 2,
    }, headers=HDR)
    assert r.status_code == 200 and r.get_json()["approved_revision"] == 2
    assert _invoke(client, "scan").get_json() == 4
    radar_full = client.get("/objects/%s?full=1" % rs.RADAR_ID, headers=HDR).get_json()
    assert radar_full["_private"]["hooks"]["scan"]["revision"] == 2
    assert _get(client, rs.SCAN_ID)["interface"]["description"] == changed["interface"]["description"]
