#!/usr/bin/env python3
"""Run the RADAR-01 Title Radar demonstration and print a JSON report.

    .venv/bin/python examples/radar_demo.py [--workdir DIR]

Creates a disposable single-server Morpheus space, provisions the three Graphe
behaviours, the Radar entity and a small Note collection, then runs scan, search,
describe, title edit + rescan, delete + rescan and a restart.  No secrets are
created or printed and no production server is touched.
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
import radar_support as rs  # noqa: E402

KEY = "radar-demo-key"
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
    return client.post("/objects/%s/hooks/%s" % (rs.RADAR_ID, hook),
                       json=params or {}, headers=HDR)


def run(workdir):
    path = pathlib.Path(workdir)
    graphe = rs.graphe_config()
    client = client_for(path, graphe)
    put(client, rs.SCAN_ID, rs.behaviour_object(rs.SCAN_ID, "Title Radar — scan", rs.scan_payload()))
    put(client, rs.SEARCH_ID, rs.behaviour_object(rs.SEARCH_ID, "Title Radar — search", rs.search_payload()))
    put(client, rs.DESCRIBE_ID, rs.behaviour_object(rs.DESCRIBE_ID, "Title Radar — describe", rs.describe_payload()))
    put(client, rs.RADAR_ID, rs.radar_object())
    for oid, title in rs.NOTE_IDS:
        put(client, oid, rs.note_object(oid, title))
    put(client, rs.DOCUMENT_ID, rs.document_object())
    put(client, rs.UNTITLED_ID, rs.note_object(rs.UNTITLED_ID, None))
    put(client, rs.RESTRICTED_ID, rs.note_object(
        rs.RESTRICTED_ID, "Secret cold note",
        {"_private": {"acl": {"read": ["owner"], "write": ["owner"]}}}))

    report = {}
    scan1 = invoke(client, "scan")
    assert scan1.status_code == 200, scan1.get_data(as_text=True)
    report["scan_count"] = scan1.get_json()
    radar = get(client, rs.RADAR_ID)
    report["index"] = radar["index"]
    report["lastScan"] = radar["lastScan"]
    assert report["scan_count"] == 4 and len(report["index"]) == 4
    assert {e["type"] for e in report["index"]} == {"Note", "Document"}
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", report["lastScan"])
    assert {e["type"] for e in report["index"]} == {"Note", "Document"}

    report["search_cold"] = [e["title"] for e in invoke(client, "search", {"text": "cold"}).get_json()]
    report["search_COLD_ignoreCase"] = [e["title"] for e in invoke(client, "search", {"text": "COLD"}).get_json()]
    report["search_none"] = invoke(client, "search", {"text": "no-such-word"}).get_json()
    report["describe"] = invoke(client, "describe").get_json()
    assert report["search_cold"] == report["search_COLD_ignoreCase"]
    assert len(report["search_cold"]) == 3 and report["search_none"] == []
    assert report["describe"]["indexSize"] == 4
    version_after_scan = get(client, rs.RADAR_ID)["version"]
    invoke(client, "search", {"text": "cold"})
    invoke(client, "describe")
    assert get(client, rs.RADAR_ID)["version"] == version_after_scan

    put(client, rs.NOTE_IDS[2][0], rs.note_object(rs.NOTE_IDS[2][0], "Sailing in cold weather"))
    report["rescan_after_title_edit"] = invoke(client, "scan").get_json()
    report["search_cold_after_edit"] = [e["title"] for e in invoke(client, "search", {"text": "cold"}).get_json()]
    assert report["rescan_after_title_edit"] == 4 and len(report["search_cold_after_edit"]) == 4

    r = client.delete("/objects/" + rs.NOTE_IDS[1][0], headers=HDR)
    assert r.status_code in (200, 204), r.get_data(as_text=True)
    report["rescan_after_delete"] = invoke(client, "scan").get_json()
    report["search_cold_after_delete"] = [e["title"] for e in invoke(client, "search", {"text": "cold"}).get_json()]
    assert report["rescan_after_delete"] == 3 and len(report["search_cold_after_delete"]) == 3

    before = get(client, rs.RADAR_ID)
    client2 = client_for(path, graphe)
    after = invoke(client2, "describe").get_json()
    report["restart_persisted"] = (
        after["indexSize"] == 3 and after["lastScan"] == before["lastScan"]
        and get(client2, rs.RADAR_ID)["version"] == before["version"]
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
    base = args.workdir or tempfile.mkdtemp(prefix="radar01-")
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
