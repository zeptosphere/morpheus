"""RADAR-03 — Space Radar and Type Radar acceptance tests."""
import copy
import json
import re

from app.api import create_app
from app.config import Config

import radar_support as title
import capability_radar_support as cap
import radar02_support as rel
import radar03_support as sp

KEY = "dev-key-123"
HDR = {"X-API-Key": KEY, "X-Actor": "owner"}
SHIP_1 = "urn:uuid:85000000-0000-4000-8000-000000000001"
SHIP_2 = "urn:uuid:85000000-0000-4000-8000-000000000002"
EXTRA_RADAR = "urn:uuid:80000000-0000-4000-8000-000000000013"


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
    assert r.status_code in (200, 201), (oid, r.get_data(as_text=True))
    return r.get_json()


def _get(client, oid):
    r = client.get("/objects/" + oid, headers=HDR)
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()


def _invoke(client, oid, hook, params=None):
    return client.post("/objects/%s/hooks/%s" % (oid, hook), json=params or {}, headers=HDR)


def _put_title(client):
    _put(client, title.SCAN_ID, title.behaviour_object(title.SCAN_ID, "Title Radar — scan", title.scan_payload()))
    _put(client, title.SEARCH_ID, title.behaviour_object(title.SEARCH_ID, "Title Radar — search", title.search_payload()))
    _put(client, title.DESCRIBE_ID, title.behaviour_object(title.DESCRIBE_ID, "Title Radar — describe", title.describe_payload()))
    _put(client, title.DISCOVER_ID, title.behaviour_object(title.DISCOVER_ID, "Title Radar — discover", title.discover_payload()))
    _put(client, title.RADAR_ID, sp.title_radar_with_discover())
    for oid, t in title.NOTE_IDS:
        _put(client, oid, title.note_object(oid, t))
    _put(client, title.DOCUMENT_ID, title.document_object())
    _put(client, title.UNTITLED_ID, title.note_object(title.UNTITLED_ID, None))


def _put_capability(client):
    for oid, name, payload in (
        (cap.CAP_SCAN_ID, "Capability Radar — scan", cap.scan_payload()),
        (cap.CAP_SEARCH_ID, "Capability Radar — search", cap.search_payload()),
        (cap.CAP_INSPECT_ID, "Capability Radar — inspect", cap.inspect_payload()),
        (cap.CAP_DESCRIBE_ID, "Capability Radar — describe", cap.describe_payload()),
        (cap.CAP_DISCOVER_ID, "Capability Radar — discover", cap.discover_payload()),
    ):
        _put(client, oid, cap.behaviour_object(oid, name, payload))
    _put(client, cap.CAPABILITY_RADAR_ID, sp.capability_radar_with_discover())
    for obj in cap.demo_capability_entities():
        _put(client, obj["@id"], obj)


def _put_relationship(client):
    for oid, name, payload in (
        (rel.SCAN_ID, "Relationship Radar — scan", rel.scan_payload()),
        (rel.INCOMING_ID, "Relationship Radar — incoming", rel.incoming_payload()),
        (rel.OUTGOING_ID, "Relationship Radar — outgoing", rel.outgoing_payload()),
        (rel.UNRESOLVED_ID, "Relationship Radar — unresolved", rel.unresolved_payload()),
        (rel.DESCRIBE_ID, "Relationship Radar — describe", rel.describe_payload()),
        (rel.DISCOVER_ID, "Relationship Radar — discover", rel.discover_payload()),
    ):
        _put(client, oid, rel.behaviour_object(oid, name, payload))
    _put(client, rel.RADAR_ID, sp.relationship_radar_with_discover())
    for obj in rel.demo_entities():
        _put(client, obj["@id"], obj)


def _put_space(client):
    for oid, payload in (
        (sp.SPACE_SCAN_ID, sp.space_scan_payload()),
        (sp.SPACE_CAPABILITIES_ID, sp.space_capabilities_payload()),
        (sp.SPACE_DISCOVER_ID, sp.space_discover_payload()),
        (sp.SPACE_RESEARCH_ID, sp.space_research_payload()),
        (sp.SPACE_DESCRIBE_ID, sp.space_describe_payload()),
    ):
        _put(client, oid, sp.space_behaviour_object(oid, payload))
    _put(client, sp.SPACE_ID, sp.space_radar_object())


def _put_type(client):
    _put(client, sp.TYPE_DESCRIBE_ID, sp.type_behaviour_object(sp.TYPE_DESCRIBE_ID, sp.type_describe_payload()))
    _put(client, sp.TYPE_DISCOVER_ID, sp.type_behaviour_object(sp.TYPE_DISCOVER_ID, sp.type_discover_payload()))
    _put(client, sp.TYPE_ID, sp.type_radar_object())


def _put_ships(client):
    for oid, name in ((SHIP_1, "Shipment One"), (SHIP_2, "Shipment Two")):
        _put(client, oid, {"@context": sp.CONTEXT, "@type": "Shipment", "@id": oid, "name": name})


def _setup(client):
    _put_title(client)
    _put_capability(client)
    _put_relationship(client)
    _put_ships(client)
    _put_space(client)
    # seed specialist indices so providerLastScan is distinct from registry discovery time
    assert _invoke(client, title.RADAR_ID, "scan").get_json() == 4
    assert _invoke(client, cap.CAPABILITY_RADAR_ID, "scan").get_json() == 9
    assert _invoke(client, rel.RADAR_ID, "scan").status_code == 200


def test_space_radar_discovery_delegation_research_and_type_radar_extensibility(tmp_path):
    client = _app(tmp_path, sp.graphe_config(include_type=False))
    _setup(client)

    # Space scan discovers the three authorised specialist Radars
    r = _invoke(client, sp.SPACE_ID, "scan")
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json() == 3
    space = _get(client, sp.SPACE_ID)
    assert space["name"] == "Space Radar"
    assert space["description"] == "Discovers and coordinates specialist Radars."
    assert space["scope"] == "local"
    assert len(space["registry"]) == 3
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", space["lastScan"])
    by_entity = {e["entity"]: e for e in space["registry"]}
    assert set(by_entity) == {title.RADAR_ID, cap.CAPABILITY_RADAR_ID, rel.RADAR_ID}
    assert by_entity[title.RADAR_ID]["name"] == "Title Radar"
    assert by_entity[title.RADAR_ID]["capabilities"] == ["titleSearch"]
    assert by_entity[cap.CAPABILITY_RADAR_ID]["capabilities"] == ["capabilitySearch"]
    assert by_entity[rel.RADAR_ID]["capabilities"] == [
        "incomingRelationships", "outgoingRelationships", "unresolvedRelationships"]
    for e in space["registry"]:
        assert e["discoveredAt"] == space["lastScan"]
        assert "providerLastScan" in e
    assert by_entity[title.RADAR_ID]["providerLastScan"] == _get(client, title.RADAR_ID)["lastScan"]

    r = _invoke(client, sp.SPACE_ID, "capabilities")
    assert r.status_code == 200
    assert set(r.get_json()) == {
        "titleSearch", "capabilitySearch", "incomingRelationships",
        "outgoingRelationships", "unresolvedRelationships"}

    # common describe fields
    d = _invoke(client, sp.SPACE_ID, "describe").get_json()
    assert d["radar"] == sp.SPACE_ID and d["name"] == "Space Radar"
    assert d["description"] == "Discovers and coordinates specialist Radars."
    assert d["scope"] == "local"
    assert len(d["radars"]) == 3
    assert set(d["capabilities"]) == set(r.get_json())
    assert d["lastScan"] == space["lastScan"]
    assert isinstance(d["limitations"], list) and d["limitations"]

    # discover delegates through the specialist discover hook and preserves provenance/freshness
    r = _invoke(client, sp.SPACE_ID, "discover", {
        "capability": "titleSearch", "parameters": {"text": "cold"}})
    assert r.status_code == 200, r.get_data(as_text=True)
    resp = r.get_json()
    assert resp["capability"] == "titleSearch"
    assert resp["registryScannedAt"] == space["lastScan"]
    assert resp["providers"] == 1 and len(resp["responses"]) == 1
    one = resp["responses"][0]
    assert one["capability"] == "titleSearch" and one["radar"] == title.RADAR_ID
    assert one["lastScan"] == _get(client, title.RADAR_ID)["lastScan"]
    assert {x["title"] for x in one["results"]} == {
        "Travelling in cold climates", "Cold storage of produce", "Cold chain documentation"}

    r = _invoke(client, sp.SPACE_ID, "discover", {
        "capability": "capabilitySearch", "parameters": {"text": "translate"}})
    one = r.get_json()["responses"][0]
    assert one["radar"] == cap.CAPABILITY_RADAR_ID and one["results"][0]["hook"] == "translate"

    r = _invoke(client, sp.SPACE_ID, "discover", {
        "capability": "incomingRelationships", "parameters": {"entity": rel.CUSTOMER}})
    one = r.get_json()["responses"][0]
    assert one["radar"] == rel.RADAR_ID and len(one["results"]) == 3

    r = _invoke(client, sp.SPACE_ID, "discover", {
        "capability": "noSuchCapability", "parameters": {}})
    assert r.status_code == 200
    assert r.get_json()["responses"] == [] and r.get_json()["providers"] == 0

    # discovery does not rescan specialist Radars
    before_scans = {x: _get(client, x)["lastScan"] for x in
                    (title.RADAR_ID, cap.CAPABILITY_RADAR_ID, rel.RADAR_ID)}
    _invoke(client, sp.SPACE_ID, "discover", {
        "capability": "titleSearch", "parameters": {"text": "cold"}})
    assert {x: _get(client, x)["lastScan"] for x in before_scans} == before_scans

    # research: independent requests, separately identified
    r = _invoke(client, sp.SPACE_ID, "research", {"requests": [
        {"id": "information", "capability": "titleSearch", "parameters": {"text": "cold"}},
        {"id": "operation", "capability": "capabilitySearch", "parameters": {"text": "translate"}},
    ]})
    assert r.status_code == 200, r.get_data(as_text=True)
    res = r.get_json()
    assert res["registryScannedAt"] == space["lastScan"] and "requestedAt" in res
    assert [x["id"] for x in res["results"]] == ["information", "operation"]
    assert [x["capability"] for x in res["results"]] == ["titleSearch", "capabilitySearch"]
    assert len(res["results"][0]["responses"][0]["results"]) == 3
    assert res["results"][1]["responses"][0]["results"][0]["hook"] == "translate"

    # Space behaviour snapshot before introducing Type Radar
    space_scan_before = _get(client, sp.SPACE_SCAN_ID)
    space_scan_payload_before = copy.deepcopy(space_scan_before["graphe"])

    # An unauthorised Radar advertising capabilities is ignored, not invoked
    _put(client, EXTRA_RADAR, {
        "@context": sp.CONTEXT, "@type": "Radar", "@id": EXTRA_RADAR,
        "name": "Unauthorised Radar", "description": "Not admitted for execution.",
        "scope": "local", "capabilities": ["spySearch"], "lastScan": None,
        "index": [],
    })
    assert _invoke(client, sp.SPACE_ID, "scan").get_json() == 3
    assert _get(client, sp.SPACE_ID)["registry"] == space["registry"]

    # Introduce Type Radar and authorise its discovery interface via config update
    client2 = _app(tmp_path, sp.graphe_config(include_type=True))
    _put_type(client2)
    r = _invoke(client2, sp.SPACE_ID, "scan")
    assert r.status_code == 200, r.get_data(as_text=True)
    assert r.get_json() == 4
    caps = _invoke(client2, sp.SPACE_ID, "capabilities").get_json()
    assert "typeSearch" in caps
    assert len(_get(client2, sp.SPACE_ID)["registry"]) == 4

    r = _invoke(client2, sp.SPACE_ID, "discover", {
        "capability": "typeSearch", "parameters": {"type": "Shipment"}})
    assert r.status_code == 200, r.get_data(as_text=True)
    resp = r.get_json()
    assert resp["providers"] == 1
    one = resp["responses"][0]
    assert one["capability"] == "typeSearch" and one["radar"] == sp.TYPE_ID
    assert {x["@id"] for x in one["results"]} == {SHIP_1, SHIP_2, rel.SHIPMENT}

    # The Space Radar's executable behaviour has not changed
    space_scan_after = _get(client2, sp.SPACE_SCAN_ID)
    assert space_scan_after["version"] == space_scan_before["version"] == 1
    assert space_scan_after["graphe"] == space_scan_payload_before
    assert "typeSearch" not in json.dumps(space_scan_after["graphe"])


def test_space_objects_are_graphe_and_bindings_guarded(tmp_path):
    client = _app(tmp_path, sp.graphe_config(include_type=False))
    _setup(client)
    _invoke(client, sp.SPACE_ID, "scan")
    full = client.get("/objects/%s?full=1" % sp.SPACE_ID, headers=HDR).get_json()
    for hook in ("scan", "capabilities", "discover", "research", "describe"):
        assert full["_private"]["hooks"][hook]["runtime"] == "graphe"
        assert "code" not in full["_private"]["hooks"][hook]
    # Space has no capabilities declaration field of its own
    assert "capabilities" not in full or not isinstance(full.get("capabilities"), list)
    # registry never contains Space Radar itself
    assert all(e["entity"] != sp.SPACE_ID for e in full["registry"])
    # a failing Space scan leaves the previous registry intact
    before = full["registry"]
    c2 = _app(tmp_path, sp.graphe_config({"maxNodes": 5}, include_type=False))
    r = _invoke(c2, sp.SPACE_ID, "scan")
    assert r.status_code == 400 and r.get_json()["code"] == "GRAPHE_LIMIT"
    after = _get(c2, sp.SPACE_ID)
    assert after["registry"] == before and after["lastScan"] == full["lastScan"]
