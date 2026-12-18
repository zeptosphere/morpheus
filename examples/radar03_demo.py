#!/usr/bin/env python3
"""Run the RADAR-03 Space Radar + Type Radar demonstration as JSON.

    .venv/bin/python examples/radar03_demo.py [--workdir DIR]
"""
import argparse
import copy
import json
import os
import pathlib
import shutil
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from app.api import create_app  # noqa: E402
from app.config import Config  # noqa: E402
import radar_support as title  # noqa: E402
import capability_radar_support as cap  # noqa: E402
import radar02_support as rel  # noqa: E402
import radar03_support as sp  # noqa: E402

KEY = "radar03-demo-key"
HDR = {"X-API-Key": KEY, "X-Actor": "owner"}
SHIP_1 = "urn:uuid:85000000-0000-4000-8000-000000000001"
SHIP_2 = "urn:uuid:85000000-0000-4000-8000-000000000002"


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


def put(c, oid, obj):
    r = c.put("/objects/" + oid, json=obj, headers=HDR)
    assert r.status_code in (200, 201), (oid, r.get_data(as_text=True))


def get(c, oid):
    r = c.get("/objects/" + oid, headers=HDR)
    assert r.status_code == 200
    return r.get_json()


def invoke(c, oid, hook, params=None):
    r = c.post("/objects/%s/hooks/%s" % (oid, hook), json=params or {}, headers=HDR)
    assert r.status_code == 200, (hook, r.status_code, r.get_data(as_text=True))
    return r.get_json()


def provision(c):
    put(c, title.SCAN_ID, title.behaviour_object(title.SCAN_ID, "Title Radar — scan", title.scan_payload()))
    put(c, title.SEARCH_ID, title.behaviour_object(title.SEARCH_ID, "Title Radar — search", title.search_payload()))
    put(c, title.DESCRIBE_ID, title.behaviour_object(title.DESCRIBE_ID, "Title Radar — describe", title.describe_payload()))
    put(c, title.DISCOVER_ID, title.behaviour_object(title.DISCOVER_ID, "Title Radar — discover", title.discover_payload()))
    put(c, title.RADAR_ID, sp.title_radar_with_discover())
    for oid, t in title.NOTE_IDS:
        put(c, oid, title.note_object(oid, t))
    put(c, title.DOCUMENT_ID, title.document_object())

    for oid, name, payload in (
        (cap.CAP_SCAN_ID, "Capability Radar — scan", cap.scan_payload()),
        (cap.CAP_SEARCH_ID, "Capability Radar — search", cap.search_payload()),
        (cap.CAP_INSPECT_ID, "Capability Radar — inspect", cap.inspect_payload()),
        (cap.CAP_DESCRIBE_ID, "Capability Radar — describe", cap.describe_payload()),
        (cap.CAP_DISCOVER_ID, "Capability Radar — discover", cap.discover_payload()),
    ):
        put(c, oid, cap.behaviour_object(oid, name, payload))
    put(c, cap.CAPABILITY_RADAR_ID, sp.capability_radar_with_discover())
    for obj in cap.demo_capability_entities():
        put(c, obj["@id"], obj)

    for oid, name, payload in (
        (rel.SCAN_ID, "Relationship Radar — scan", rel.scan_payload()),
        (rel.INCOMING_ID, "Relationship Radar — incoming", rel.incoming_payload()),
        (rel.OUTGOING_ID, "Relationship Radar — outgoing", rel.outgoing_payload()),
        (rel.UNRESOLVED_ID, "Relationship Radar — unresolved", rel.unresolved_payload()),
        (rel.DESCRIBE_ID, "Relationship Radar — describe", rel.describe_payload()),
        (rel.DISCOVER_ID, "Relationship Radar — discover", rel.discover_payload()),
    ):
        put(c, oid, rel.behaviour_object(oid, name, payload))
    put(c, rel.RADAR_ID, sp.relationship_radar_with_discover())
    for obj in rel.demo_entities():
        put(c, obj["@id"], obj)

    for oid, name in ((SHIP_1, "Shipment One"), (SHIP_2, "Shipment Two")):
        put(c, oid, {"@context": sp.CONTEXT, "@type": "Shipment", "@id": oid, "name": name})

    for oid, payload in (
        (sp.SPACE_SCAN_ID, sp.space_scan_payload()),
        (sp.SPACE_CAPABILITIES_ID, sp.space_capabilities_payload()),
        (sp.SPACE_DISCOVER_ID, sp.space_discover_payload()),
        (sp.SPACE_RESEARCH_ID, sp.space_research_payload()),
        (sp.SPACE_DESCRIBE_ID, sp.space_describe_payload()),
    ):
        put(c, oid, sp.space_behaviour_object(oid, payload))
    put(c, sp.SPACE_ID, sp.space_radar_object())

    invoke(c, title.RADAR_ID, "scan")
    invoke(c, cap.CAPABILITY_RADAR_ID, "scan")
    invoke(c, rel.RADAR_ID, "scan")


def run(workdir):
    path = pathlib.Path(workdir)
    c = client_for(path, sp.graphe_config(include_type=False))
    provision(c)
    report = {}
    report["space_scan"] = invoke(c, sp.SPACE_ID, "scan")
    report["capabilities_before"] = invoke(c, sp.SPACE_ID, "capabilities")
    report["discover_titleSearch"] = invoke(c, sp.SPACE_ID, "discover", {
        "capability": "titleSearch", "parameters": {"text": "cold"}})
    report["research"] = invoke(c, sp.SPACE_ID, "research", {"requests": [
        {"id": "information", "capability": "titleSearch", "parameters": {"text": "cold"}},
        {"id": "operation", "capability": "capabilitySearch", "parameters": {"text": "translate"}},
    ]})
    scan_before = copy.deepcopy(get(c, sp.SPACE_SCAN_ID)["graphe"])
    assert report["space_scan"] == 3
    assert "typeSearch" not in report["capabilities_before"]
    assert report["discover_titleSearch"]["providers"] == 1
    assert len(report["discover_titleSearch"]["responses"][0]["results"]) == 3

    # introduce and authorise Type Radar; Space instructions unchanged
    c2 = client_for(path, sp.graphe_config(include_type=True))
    put(c2, sp.TYPE_DESCRIBE_ID, sp.type_behaviour_object(sp.TYPE_DESCRIBE_ID, sp.type_describe_payload()))
    put(c2, sp.TYPE_DISCOVER_ID, sp.type_behaviour_object(sp.TYPE_DISCOVER_ID, sp.type_discover_payload()))
    put(c2, sp.TYPE_ID, sp.type_radar_object())
    report["space_scan_after_type"] = invoke(c2, sp.SPACE_ID, "scan")
    report["capabilities_after_type"] = invoke(c2, sp.SPACE_ID, "capabilities")
    report["discover_typeSearch"] = invoke(c2, sp.SPACE_ID, "discover", {
        "capability": "typeSearch", "parameters": {"type": "Shipment"}})
    scan_after = get(c2, sp.SPACE_SCAN_ID)
    report["space_behaviour_unchanged"] = (
        scan_after["version"] == 1 and scan_after["graphe"] == scan_before)
    assert report["space_scan_after_type"] == 4
    assert "typeSearch" in report["capabilities_after_type"]
    assert report["space_behaviour_unchanged"] is True
    report["describe_after_type"] = invoke(c2, sp.SPACE_ID, "describe")
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--workdir", default=None)
    args = p.parse_args()
    base = args.workdir or tempfile.mkdtemp(prefix="radar03-")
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
