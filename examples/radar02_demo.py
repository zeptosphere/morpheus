#!/usr/bin/env python3
"""Run the RADAR-02 Relationship Radar demonstration and print a JSON report.

    .venv/bin/python examples/radar02_demo.py [--workdir DIR]

Uses a disposable single-server Morpheus space and unrelated entity types
(Customer, Supplier, Shipment, Partner, Invoice), including nested and array
references, duplicate targets, a circular pair, an unresolved target and a
private reference. No secrets are created or printed.
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from app.api import create_app  # noqa: E402
from app.config import Config  # noqa: E402
import radar02_support as rs  # noqa: E402

KEY = "radar02-demo-key"
HDR = {"X-API-Key": KEY, "X-Actor": "owner"}


def client_for(path, graphe):
    cfg = Config()
    cfg.storage_path = str(path)
    cfg.schema_path = str(path / "schemas")
    cfg.start_background = False
    cfg.dev_api_key = KEY
    cfg.graphe = graphe
    app = create_app(cfg)
    app.config.update(TESTING=True)
    return app.test_client()


def put(client, oid, obj):
    r = client.put("/objects/" + oid, json=obj, headers=HDR)
    assert r.status_code in (200, 201), r.get_data(as_text=True)


def get(client, oid):
    r = client.get("/objects/" + oid, headers=HDR)
    assert r.status_code == 200, r.get_data(as_text=True)
    return r.get_json()


def invoke(client, hook, params=None):
    r = client.post("/objects/%s/hooks/%s" % (rs.RADAR_ID, hook),
                    json=params or {}, headers=HDR)
    assert r.status_code == 200, (hook, r.status_code, r.get_data(as_text=True))
    return r.get_json()


def run(workdir):
    path = pathlib.Path(workdir)
    graphe = rs.graphe_config()
    client = client_for(path, graphe)
    put(client, rs.SCAN_ID, rs.behaviour_object(rs.SCAN_ID, "Relationship Radar — scan", rs.scan_payload()))
    put(client, rs.INCOMING_ID, rs.behaviour_object(rs.INCOMING_ID, "Relationship Radar — incoming", rs.incoming_payload()))
    put(client, rs.OUTGOING_ID, rs.behaviour_object(rs.OUTGOING_ID, "Relationship Radar — outgoing", rs.outgoing_payload()))
    put(client, rs.UNRESOLVED_ID, rs.behaviour_object(rs.UNRESOLVED_ID, "Relationship Radar — unresolved", rs.unresolved_payload()))
    put(client, rs.DESCRIBE_ID, rs.behaviour_object(rs.DESCRIBE_ID, "Relationship Radar — describe", rs.describe_payload()))
    put(client, rs.RADAR_ID, rs.radar_object())
    for obj in rs.demo_entities():
        put(client, obj["@id"], obj)

    report = {}
    report["scan"] = invoke(client, "scan")
    radar = get(client, rs.RADAR_ID)
    report["index"] = radar["index"]
    report["lastScan"] = radar["lastScan"]
    assert report["scan"] == {"entitiesScanned": 10, "relationshipsFound": 9,
                              "unresolvedRelationships": 1}
    assert len(report["index"]) == 9
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", report["lastScan"])
    report["incoming_customer"] = invoke(client, "incoming", {"entity": rs.CUSTOMER})
    report["outgoing_shipment"] = invoke(client, "outgoing", {"entity": rs.SHIPMENT})
    report["unresolved"] = invoke(client, "unresolved")
    report["describe"] = invoke(client, "describe")
    assert len(report["incoming_customer"]) == 3
    assert len(report["outgoing_shipment"]) == 6
    assert len(report["unresolved"]) == 1 and report["unresolved"][0]["target"] == rs.UNRESOLVED
    assert report["describe"]["statistics"] == report["scan"]
    assert all(e["source"] != rs.RADAR_ID for e in report["index"])
    assert all(e["path"] != "/@id" for e in report["index"])

    # rescan twice: the Radar's own derived index is not scanned
    assert invoke(client, "scan") == report["scan"]
    assert len(get(client, rs.RADAR_ID)["index"]) == 9

    # modify / remove references and rescan
    ship = get(client, rs.SHIPMENT)
    ship.pop("legacyOwner")
    ship["previousOwner"] = rs.PARTNER
    put(client, rs.SHIPMENT, ship)
    report["rescan_after_edit"] = invoke(client, "scan")
    report["unresolved_after_edit"] = invoke(client, "unresolved")
    assert report["rescan_after_edit"]["relationshipsFound"] == 9
    assert report["rescan_after_edit"]["unresolvedRelationships"] == 0
    assert report["unresolved_after_edit"] == []

    r = client.delete("/objects/" + rs.INVOICE, headers=HDR)
    assert r.status_code in (200, 204), r.get_data(as_text=True)
    report["rescan_after_delete"] = invoke(client, "scan")
    assert report["rescan_after_delete"]["relationshipsFound"] == 7

    before = get(client, rs.RADAR_ID)
    client2 = client_for(path, graphe)
    after = invoke(client2, "describe")
    report["restart_persisted"] = (
        after["lastScan"] == before["lastScan"] and after["statistics"] == before["statistics"]
        and get(client2, rs.RADAR_ID)["index"] == before["index"]
    )
    assert report["restart_persisted"] is True
    report["hooks"] = {
        name: {"runtime": h.get("runtime"), "behaviour": h.get("behaviour")}
        for name, h in client.get("/objects/%s?full=1" % rs.RADAR_ID, headers=HDR)
        .get_json()["_private"]["hooks"].items()
    }
    report["radar_id"] = rs.RADAR_ID
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", default=None)
    args = parser.parse_args()
    base = args.workdir or tempfile.mkdtemp(prefix="radar02-")
    os.makedirs(base, exist_ok=True)
    try:
        report = run(base)
    finally:
        if not args.workdir:
            shutil.rmtree(base, ignore_errors=True)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
