#!/usr/bin/env python3
"""Run the CAPABILITY-RADAR-01 demonstration and print a JSON report.

    .venv/bin/python examples/capability_radar_demo.py [--workdir DIR]

Creates a disposable single-server Morpheus space with the Capability Radar,
its four Graphe behaviours and a small library of capability-declaring entities,
then runs scan, search, inspect, describe, update/rescan, delete/rescan and a
restart. No secrets are created or printed and no production server is touched.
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
import capability_radar_support as cs  # noqa: E402

KEY = "capability-demo-key"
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
    r = client.post("/objects/%s/hooks/%s" % (cs.CAPABILITY_RADAR_ID, hook),
                    json=params or {}, headers=HDR)
    assert r.status_code == 200, (hook, r.status_code, r.get_data(as_text=True))
    return r.get_json()


def run(workdir):
    path = pathlib.Path(workdir)
    graphe = cs.graphe_config()
    client = client_for(path, graphe)
    put(client, cs.CAP_SCAN_ID, cs.behaviour_object(cs.CAP_SCAN_ID, "Capability Radar — scan", cs.scan_payload()))
    put(client, cs.CAP_SEARCH_ID, cs.behaviour_object(cs.CAP_SEARCH_ID, "Capability Radar — search", cs.search_payload()))
    put(client, cs.CAP_INSPECT_ID, cs.behaviour_object(cs.CAP_INSPECT_ID, "Capability Radar — inspect", cs.inspect_payload()))
    put(client, cs.CAP_DESCRIBE_ID, cs.behaviour_object(cs.CAP_DESCRIBE_ID, "Capability Radar — describe", cs.describe_payload()))
    put(client, cs.CAPABILITY_RADAR_ID, cs.capability_radar_object())
    for obj in cs.demo_capability_entities():
        put(client, obj["@id"], obj)

    report = {}
    report["scan_count"] = invoke(client, "scan")
    radar = get(client, cs.CAPABILITY_RADAR_ID)
    report["index"] = radar["index"]
    report["lastScan"] = radar["lastScan"]
    assert report["scan_count"] == 9 and len(report["index"]) == 9
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", report["lastScan"])
    assert cs.HIDDEN_ID not in {e["entity"] for e in report["index"]}
    assert cs.LEGACY_ID not in {e["entity"] for e in report["index"]}

    report["search_translate"] = invoke(client, "search", {"text": "translate"})
    report["search_TRANSLATE"] = invoke(client, "search", {"text": "TRANSLATE"})
    report["search_text"] = [e["hook"] for e in invoke(client, "search", {"text": "TEXT"})]
    report["search_stock"] = [e["hook"] for e in invoke(client, "search", {"text": "stock"})]
    report["search_none"] = invoke(client, "search", {"text": "no-such-capability"})
    report["inspect_translate"] = invoke(client, "inspect", {
        "entity": cs.TRANSLATOR_ID, "hook": "translate"})
    report["inspect_missing"] = invoke(client, "inspect", {
        "entity": cs.TRANSLATOR_ID, "hook": "missing"})
    report["describe"] = invoke(client, "describe")
    assert len(report["search_translate"]) == 1 and len(report["search_TRANSLATE"]) == 1
    assert set(report["search_text"]) == {"toMarkdown", "summarise", "translate"}
    assert report["search_stock"] == ["getQuote"] and report["search_none"] == []
    assert report["inspect_translate"]["parameters"] == {"text": "string", "language": "string"}
    assert report["inspect_missing"] == {}
    assert report["describe"]["indexSize"] == 9 and report["describe"]["coveredEntities"] == 5

    version_after_scan = get(client, cs.CAPABILITY_RADAR_ID)["version"]
    invoke(client, "search", {"text": "translate"})
    invoke(client, "inspect", {"entity": cs.TRANSLATOR_ID, "hook": "translate"})
    invoke(client, "describe")
    assert get(client, cs.CAPABILITY_RADAR_ID)["version"] == version_after_scan

    t = get(client, cs.TRANSLATOR_ID)
    t["capabilities"].append({
        "hook": "detectLanguage", "description": "Identify the language of a text",
        "parameters": {"text": "string"}, "returns": "string", "sideEffects": False})
    put(client, cs.TRANSLATOR_ID, t)
    report["rescan_after_add"] = invoke(client, "scan")
    report["search_detect"] = [e["hook"] for e in invoke(client, "search", {"text": "detect"})]
    assert report["rescan_after_add"] == 10 and report["search_detect"] == ["detectLanguage"]

    r = client.delete("/objects/" + cs.STOCK_ID, headers=HDR)
    assert r.status_code in (200, 204), r.get_data(as_text=True)
    report["rescan_after_delete"] = invoke(client, "scan")
    report["search_stock_after_delete"] = invoke(client, "search", {"text": "stock"})
    report["describe_after_delete"] = invoke(client, "describe")
    assert report["rescan_after_delete"] == 9
    assert report["search_stock_after_delete"] == []
    assert report["describe_after_delete"]["coveredEntities"] == 4

    before = get(client, cs.CAPABILITY_RADAR_ID)
    client2 = client_for(path, graphe)
    after = invoke(client2, "describe")
    report["restart_persisted"] = (
        after["indexSize"] == 9 and after["coveredEntities"] == 4
        and after["lastScan"] == before["lastScan"]
        and get(client2, cs.CAPABILITY_RADAR_ID)["version"] == before["version"]
    )
    assert report["restart_persisted"] is True
    report["hooks"] = {
        name: {"runtime": h.get("runtime"), "behaviour": h.get("behaviour")}
        for name, h in client.get("/objects/%s?full=1" % cs.CAPABILITY_RADAR_ID, headers=HDR)
        .get_json()["_private"]["hooks"].items()
    }
    report["radar_id"] = cs.CAPABILITY_RADAR_ID
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", default=None)
    args = parser.parse_args()
    base = args.workdir or tempfile.mkdtemp(prefix="capability-radar01-")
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
