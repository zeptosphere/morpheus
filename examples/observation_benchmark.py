#!/usr/bin/env python3
"""Measure operation latency with OBSERVATION-01 disabled and enabled.

    .venv/bin/python examples/observation_benchmark.py [--iterations 400]

Runs in-process Flask test-client operations against fresh file storage, so the
numbers include storage I/O. Two enabled modes are reported: immediate
(flushIntervalSeconds=0) and buffered (flushIntervalSeconds=5).
"""
import argparse
import json
import pathlib
import shutil
import sys
import tempfile
import time

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.api import create_app  # noqa: E402
from app.config import Config  # noqa: E402

KEY = "dev-key-123"
HDR = {"X-API-Key": KEY, "X-Actor": "urn:actor:benchmark",
       "Content-Type": "application/json"}


def measure(root, observation, iterations):
    root = pathlib.Path(root)
    cfg = Config()
    cfg.storage_path = str(root)
    cfg.schema_path = str(root / "schemas")
    cfg.start_background = False
    cfg.dev_api_key = KEY
    if observation is not None:
        cfg.observation = observation
    app = create_app(cfg)
    client = app.test_client()
    oid = "urn:bench:entity:1"
    obj = {"@context": "urn:bench:1", "@type": "Note", "@id": oid,
           "title": "bench", "value": 0}
    r = client.put("/objects/" + oid, json=obj, headers=HDR)
    assert r.status_code == 201
    started = time.perf_counter()
    for _ in range(iterations):
        r = client.get("/objects/" + oid, headers=HDR)
        assert r.status_code == 200
    read_s = time.perf_counter() - started
    started = time.perf_counter()
    for i in range(1, iterations + 1):
        obj["value"] = i
        r = client.put("/objects/" + oid, json=obj, headers=HDR)
        assert r.status_code == 200
    update_s = time.perf_counter() - started
    if observation and observation.get("storage", {}).get("flushIntervalSeconds", 5) > 0:
        app.extensions["observation"].flush()
    if observation and observation.get("enabled"):
        diagnostics = app.extensions["observation"].diagnostics()
    else:
        diagnostics = None
    return {
        "read_avg_ms": round(read_s * 1000 / iterations, 4),
        "update_avg_ms": round(update_s * 1000 / iterations, 4),
        "read_total_s": round(read_s, 4),
        "update_total_s": round(update_s, 4),
        "diagnostics": diagnostics,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--iterations", type=int, default=400)
    args = parser.parse_args()
    base = tempfile.mkdtemp(prefix="observation-bench-")
    try:
        n = args.iterations
        disabled = measure(base + "/disabled", {"enabled": False}, n)
        immediate = measure(base + "/immediate",
                            {"enabled": True, "storage": {"flushIntervalSeconds": 0}}, n)
        buffered = measure(base + "/buffered",
                           {"enabled": True, "storage": {"flushIntervalSeconds": 5}}, n)
        report = {
            "iterations": n,
            "disabled": disabled,
            "enabled_immediate": immediate,
            "enabled_buffered": buffered,
            "overhead_x_immediate": {
                "read": round(immediate["read_avg_ms"] / disabled["read_avg_ms"], 2) if disabled["read_avg_ms"] else None,
                "update": round(immediate["update_avg_ms"] / disabled["update_avg_ms"], 2) if disabled["update_avg_ms"] else None,
            },
            "overhead_x_buffered": {
                "read": round(buffered["read_avg_ms"] / disabled["read_avg_ms"], 2) if disabled["read_avg_ms"] else None,
                "update": round(buffered["update_avg_ms"] / disabled["update_avg_ms"], 2) if disabled["update_avg_ms"] else None,
            },
        }
        print(json.dumps(report, indent=2))
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
