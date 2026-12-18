"""RADAR-02 Relationship Radar acceptance tests."""
import re

from app.api import create_app
from app.config import Config

import radar02_support as rs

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


def _put(client, oid, obj, headers=None):
    r = client.put("/objects/" + oid, json=obj, headers=headers or HDR)
    assert r.status_code in (200, 201), r.get_data(as_text=True)


def _get(client, oid):
    r = client.get("/objects/" + oid, headers=HDR)
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()


def _delete(client, oid):
    r = client.delete("/objects/" + oid, headers=HDR)
    assert r.status_code in (200, 204), r.get_data(as_text=True)


def _invoke(client, hook, params=None, headers=None):
    return client.post("/objects/%s/hooks/%s" % (rs.RADAR_ID, hook),
                       json=params or {}, headers=headers or HDR)


def _provision(client, radar_acl=None):
    _put(client, rs.SCAN_ID, rs.behaviour_object(rs.SCAN_ID, "Relationship Radar — scan", rs.scan_payload()))
    _put(client, rs.INCOMING_ID, rs.behaviour_object(rs.INCOMING_ID, "Relationship Radar — incoming", rs.incoming_payload()))
    _put(client, rs.OUTGOING_ID, rs.behaviour_object(rs.OUTGOING_ID, "Relationship Radar — outgoing", rs.outgoing_payload()))
    _put(client, rs.UNRESOLVED_ID, rs.behaviour_object(rs.UNRESOLVED_ID, "Relationship Radar — unresolved", rs.unresolved_payload()))
    _put(client, rs.DESCRIBE_ID, rs.behaviour_object(rs.DESCRIBE_ID, "Relationship Radar — describe", rs.describe_payload()))
    _put(client, rs.RADAR_ID, rs.radar_object(acl=radar_acl))
    for obj in rs.demo_entities():
        _put(client, obj["@id"], obj)


EXPECTED = {
    (rs.SHIPMENT, rs.CUSTOMER, "/customer", True),
    (rs.SHIPMENT, rs.PARTNER, "/partner", True),
    (rs.SHIPMENT, rs.CUSTOMER, "/billing/payer", True),
    (rs.SHIPMENT, rs.SUPPLIER, "/items/0/supplier", True),
    (rs.SHIPMENT, rs.SUPPLIER, "/items/1/supplier", True),
    (rs.SHIPMENT, rs.UNRESOLVED, "/legacyOwner", False),
    (rs.PARTNER, rs.SHIPMENT, "/primaryShipment", True),
    (rs.INVOICE, rs.PARTNER, "/issuedBy", True),
    (rs.INVOICE, rs.CUSTOMER, "/billedTo", True),
}


def _entries(radar):
    return {(e["source"], e["target"], e["path"], e["resolved"]) for e in radar["index"]}


def test_radar02_scan_acceptance_queries_update_delete_restart(tmp_path):
    client = _app(tmp_path, rs.graphe_config())
    _provision(client)
    radar = _get(client, rs.RADAR_ID)
    assert radar["name"] == "Relationship Radar"
    assert radar["description"] == "Discovers and indexes relationships between entities."
    assert radar["scope"] == "local"
    assert radar["capabilities"] == rs.CAPABILITIES
    assert radar["lastScan"] is None and radar["index"] == []
    assert radar["statistics"] == {"entitiesScanned": 0, "relationshipsFound": 0,
                                  "unresolvedRelationships": 0}
    d = _invoke(client, "describe").get_json()
    assert d == {"radar": rs.RADAR_ID, "name": "Relationship Radar",
                 "capabilities": rs.CAPABILITIES,
                 "discoveryCapabilities": rs.CAPABILITIES,
                 "scope": "local", "lastScan": None,
                 "statistics": {"entitiesScanned": 0, "relationshipsFound": 0,
                                "unresolvedRelationships": 0}}
    assert _invoke(client, "incoming", {"entity": rs.CUSTOMER}).get_json() == []
    assert _invoke(client, "outgoing", {"entity": rs.SHIPMENT}).get_json() == []
    assert _invoke(client, "unresolved").get_json() == []

    before_versions = {oid: _get(client, oid)["version"]
                       for oid in (rs.CUSTOMER, rs.SHIPMENT, rs.PARTNER, rs.SUPPLIER, rs.INVOICE)}

    r = _invoke(client, "scan")
    assert r.status_code == 200, r.get_data(as_text=True)
    stats = r.get_json()
    assert stats == {"entitiesScanned": 10, "relationshipsFound": 9,
                     "unresolvedRelationships": 1}
    radar = _get(client, rs.RADAR_ID)
    assert radar["version"] == 2
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", radar["lastScan"])
    assert radar["statistics"] == stats
    assert len(radar["index"]) == 9
    assert _entries(radar) == EXPECTED
    # root identity, context, slug, private fields, private entity, non-references
    assert all(e["path"] not in ("/@id", "/@context", "/slug") for e in radar["index"])
    assert all(not e["path"].startswith("/_private") for e in radar["index"])
    assert all(e["source"] != rs.HIDDEN for e in radar["index"])
    assert all(e["source"] != rs.RADAR_ID for e in radar["index"])
    assert not any(e["path"] == "/legacyOwner" and e["resolved"] for e in radar["index"])
    entry = [e for e in radar["index"] if e["path"] == "/billing/payer"][0]
    assert entry == {"source": rs.SHIPMENT, "target": rs.CUSTOMER,
                     "path": "/billing/payer", "resolved": True}

    # incoming and outgoing in both directions; circular edges both present
    incoming = _invoke(client, "incoming", {"entity": rs.CUSTOMER}).get_json()
    assert len(incoming) == 3
    assert {(e["source"], e["path"]) for e in incoming} == {
        (rs.SHIPMENT, "/customer"), (rs.SHIPMENT, "/billing/payer"),
        (rs.INVOICE, "/billedTo")}
    outgoing = _invoke(client, "outgoing", {"entity": rs.SHIPMENT}).get_json()
    assert len(outgoing) == 6
    assert {(e["target"], e["path"], e["resolved"]) for e in outgoing} == {
        (rs.CUSTOMER, "/customer", True), (rs.PARTNER, "/partner", True),
        (rs.CUSTOMER, "/billing/payer", True), (rs.SUPPLIER, "/items/0/supplier", True),
        (rs.SUPPLIER, "/items/1/supplier", True), (rs.UNRESOLVED, "/legacyOwner", False)}
    assert len(_invoke(client, "outgoing", {"entity": rs.PARTNER}).get_json()) == 1
    assert len(_invoke(client, "incoming", {"entity": rs.SHIPMENT}).get_json()) == 1
    unresolved = _invoke(client, "unresolved").get_json()
    assert len(unresolved) == 1 and unresolved[0]["target"] == rs.UNRESOLVED
    assert unresolved[0]["resolved"] is False

    d = _invoke(client, "describe").get_json()
    assert d["statistics"] == stats and d["lastScan"] == radar["lastScan"]
    assert _get(client, rs.RADAR_ID)["version"] == 2
    assert {oid: _get(client, oid)["version"] for oid in before_versions} == before_versions

    # rescanning does not ingest the Relationship Radar's own derived index
    assert _invoke(client, "scan").get_json() == stats
    assert _entries(_get(client, rs.RADAR_ID)) == EXPECTED

    # modify and remove a reference, rescan
    ship = _get(client, rs.SHIPMENT)
    ship.pop("legacyOwner")
    ship["previousOwner"] = rs.PARTNER
    _put(client, rs.SHIPMENT, ship)
    stats = _invoke(client, "scan").get_json()
    assert stats["relationshipsFound"] == 9 and stats["unresolvedRelationships"] == 0
    radar = _get(client, rs.RADAR_ID)
    paths = {(e["path"], e["target"], e["resolved"]) for e in radar["index"]}
    assert ("/legacyOwner", rs.UNRESOLVED, False) not in paths
    assert ("/previousOwner", rs.PARTNER, True) in paths
    assert _invoke(client, "unresolved").get_json() == []

    # delete an entity, rescan
    _delete(client, rs.INVOICE)
    stats = _invoke(client, "scan").get_json()
    assert stats == {"entitiesScanned": 9, "relationshipsFound": 7,
                     "unresolvedRelationships": 0}
    assert all(e["source"] != rs.INVOICE for e in _get(client, rs.RADAR_ID)["index"])
    assert len(_invoke(client, "incoming", {"entity": rs.CUSTOMER}).get_json()) == 2

    # failed scan retains the previous completed index
    before = _get(client, rs.RADAR_ID)
    c2 = _app(tmp_path, rs.graphe_config({"maxNodes": 5}))
    r = _invoke(c2, "scan")
    assert r.status_code == 400 and r.get_json()["code"] == "GRAPHE_LIMIT"
    after = _get(c2, rs.RADAR_ID)
    assert after["index"] == before["index"]
    assert after["statistics"] == before["statistics"]
    assert after["lastScan"] == before["lastScan"]
    assert after["version"] == before["version"]

    # restart persists the index and statistics
    c3 = _app(tmp_path, rs.graphe_config())
    d = _invoke(c3, "describe").get_json()
    assert d["lastScan"] == before["lastScan"]
    assert d["statistics"] == before["statistics"]
    assert _entries(_get(c3, rs.RADAR_ID)) == _entries(before)


def test_radar02_hooks_are_graphe_read_only_and_access_controlled(tmp_path):
    client = _app(tmp_path, rs.graphe_config())
    _provision(client)
    full = client.get("/objects/%s?full=1" % rs.RADAR_ID, headers=HDR).get_json()
    for name in ("scan", "incoming", "outgoing", "unresolved", "describe"):
        assert full["_private"]["hooks"][name]["runtime"] == "graphe"
        assert "code" not in full["_private"]["hooks"][name]
    _invoke(client, "scan")
    versions = {oid: _get(client, oid)["version"]
                for oid in (rs.CUSTOMER, rs.SHIPMENT, rs.PARTNER, rs.SUPPLIER)}
    radar_before = _get(client, rs.RADAR_ID)["version"]
    for hook, params in (("incoming", {"entity": rs.CUSTOMER}),
                         ("outgoing", {"entity": rs.SHIPMENT}),
                         ("unresolved", {}), ("describe", {})):
        assert _invoke(client, hook, params).status_code == 200
    assert _get(client, rs.RADAR_ID)["version"] == radar_before
    assert {oid: _get(client, oid)["version"] for oid in versions} == versions

    # ACL-restricted Radar: owner works, another actor cannot read or invoke the old index
    root = tmp_path / "acl"
    c2 = _app(root, rs.graphe_config())
    _provision(c2, radar_acl={"read": ["owner", "graphe"], "write": ["owner", "graphe"]})
    assert _invoke(c2, "scan").status_code == 200
    assert _invoke(c2, "incoming", {"entity": rs.CUSTOMER}).status_code == 200
    other = {"X-API-Key": KEY, "X-Actor": "mallory"}
    assert c2.get("/objects/" + rs.RADAR_ID, headers=other).status_code == 403
    assert _invoke(c2, "describe", headers=other).status_code == 403
    assert _invoke(c2, "incoming", {"entity": rs.CUSTOMER}, headers=other).status_code == 403
