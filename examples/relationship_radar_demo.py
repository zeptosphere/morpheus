#!/usr/bin/env python3
"""Run the RELATIONSHIP-RADAR-01 demonstration and print a JSON report.

    .venv/bin/python examples/relationship_radar_demo.py [--workdir DIR]

Creates a disposable single-server Morpheus space, provisions the Relationship
Radar and four Graphe behaviours, adds a small entity graph with scalar, array,
metadata, nested-object, missing and restricted references, then runs scan,
search, inspect, describe, update/rescan, delete/rescan and a restart.
No secrets are created or printed and no production server is touched.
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
import relationship_radar_support as rs  # noqa: E402

KEY = "relationship-demo-key"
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
    r = client.post("/objects/%s/hooks/%s" % (rs.REL_RADAR_ID, hook),
                    json=params or {}, headers=HDR)
    assert r.status_code == 200, (hook, r.status_code, r.get_data(as_text=True))
    return r.get_json()


def run(workdir):
    path = pathlib.Path(workdir)
    graphe = rs.graphe_config()
    client = client_for(path, graphe)
    put(client, rs.REL_SCAN_ID, rs.behaviour_object(rs.REL_SCAN_ID, "Relationship Radar — scan", rs.scan_payload()))
    put(client, rs.REL_SEARCH_ID, rs.behaviour_object(rs.REL_SEARCH_ID, "Relationship Radar — search", rs.search_payload()))
    put(client, rs.REL_INSPECT_ID, rs.behaviour_object(rs.REL_INSPECT_ID, "Relationship Radar — inspect", rs.inspect_payload()))
    put(client, rs.REL_DESCRIBE_ID, rs.behaviour_object(rs.REL_DESCRIBE_ID, "Relationship Radar — describe", rs.describe_payload()))
    put(client, rs.REL_RADAR_ID, rs.relationship_radar_object())
    for obj in rs.demo_entities():
        put(client, obj["@id"], obj)

    report = {}
    report["scan_count"] = invoke(client, "scan")
    radar = get(client, rs.REL_RADAR_ID)
    report["index"] = radar["index"]
    report["lastScan"] = radar["lastScan"]
    assert report["scan_count"] == 8 and len(report["index"]) == 8
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", report["lastScan"])
    report["describe"] = invoke(client, "describe")
    assert report["describe"]["indexSize"] == 8 and report["describe"]["coveredEntities"] == 6
    report["search_topic"] = invoke(client, "search", {"text": "topic"})
    report["search_NOTE"] = invoke(client, "search", {"text": "NOTE"})
    report["search_none"] = invoke(client, "search", {"text": "no-such-edge"})
    report["inspect_note1"] = invoke(client, "inspect", {"entity": rs.NOTE_1})
    report["inspect_missing"] = invoke(client, "inspect", {"entity": "urn:uuid:no-such"})
    assert len(report["search_topic"]) == 2
    assert len(report["search_NOTE"]) == 5 and report["search_none"] == []
    assert len(report["inspect_note1"]["outgoing"]) == 3
    assert len(report["inspect_note1"]["incoming"]) == 1
    assert report["inspect_missing"]["outgoing"] == [] and report["inspect_missing"]["incoming"] == []

    version_after_scan = get(client, rs.REL_RADAR_ID)["version"]
    invoke(client, "search", {"text": "topic"})
    invoke(client, "inspect", {"entity": rs.NOTE_1})
    invoke(client, "describe")
    assert get(client, rs.REL_RADAR_ID)["version"] == version_after_scan

    topic = get(client, rs.TOPIC_1)
    topic["related"] = [rs.TOPIC_2]
    put(client, rs.TOPIC_1, topic)
    report["rescan_after_add"] = invoke(client, "scan")
    assert report["rescan_after_add"] == 9

    r = client.delete("/objects/" + rs.NOTE_2, headers=HDR)
    assert r.status_code in (200, 204), r.get_data(as_text=True)
    report["rescan_after_delete"] = invoke(client, "scan")
    report["describe_after_delete"] = invoke(client, "describe")
    assert report["rescan_after_delete"] == 6
    assert report["describe_after_delete"]["coveredEntities"] == 5
    assert all(rs.NOTE_2 not in (e["from"], e["to"])
               for e in get(client, rs.REL_RADAR_ID)["index"])

    before = get(client, rs.REL_RADAR_ID)
    client2 = client_for(path, graphe)
    after = invoke(client2, "describe")
    report["restart_persisted"] = (
        after["indexSize"] == 6 and after["coveredEntities"] == 5
        and after["lastScan"] == before["lastScan"]
        and get(client2, rs.REL_RADAR_ID)["version"] == before["version"]
    )
    assert report["restart_persisted"] is True
    report["hooks"] = {
        name: {"runtime": h.get("runtime"), "behaviour": h.get("behaviour")}
        for name, h in client.get("/objects/%s?full=1" % rs.REL_RADAR_ID, headers=HDR)
        .get_json()["_private"]["hooks"].items()
    }
    report["radar_id"] = rs.REL_RADAR_ID
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", default=None)
    args = parser.parse_args()
    base = args.workdir or tempfile.mkdtemp(prefix="relationship-radar01-")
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
