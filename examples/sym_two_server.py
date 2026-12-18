#!/usr/bin/env python3
"""Run the SYM-01 two-server experiment: a local trial (L) and a remote trial (R).

    python examples/sym_two_server.py [--workdir DIR]

Starts two real Morpheus processes on loopback in a temporary directory, provisions the
same fixture (Shipment S and Packaging P with their hooks), runs the identical client
sequence twice — once with P local to Alpha, once with P on Beta and routed — and
prints whether the normalized results and state match, where P lived, and the SYM
exchange count.  Secrets are generated per run and never printed.

Requires the test helper module in tests/sym_support.py and the project's venv.
"""
import argparse
import json
import os
import pathlib
import re
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tests"))

import sym_support as ss  # noqa: E402

JP = "application/json-patch+json"


def api_for(pair, srv):
    def call(method, path, json_body=None, headers=None, content_type=None):
        return pair.api(srv, method, path, json_body=json_body, headers=headers,
                        content_type=content_type)
    return call


def norm(value):
    if isinstance(value, dict):
        return {k: norm(v) for k, v in value.items() if k != "lastModified"}
    if isinstance(value, list):
        return [norm(v) for v in value]
    return value


def trial(workdir, local_mode):
    pair = ss.Pair(pathlib.Path(workdir), routes_alpha={} if local_mode else None)
    try:
        alpha_api, beta_api = api_for(pair, pair.alpha), api_for(pair, pair.beta)
        acl = {"read": ["owner", "hook", "sym:alpha"],
               "write": ["owner", "hook", "sym:alpha"]}
        ss.provision(alpha_api, ss.S_ID, ss.shipment_object())
        ss.provision(alpha_api if local_mode else beta_api, ss.P_ID,
                     ss.packaging_object(acl=acl))
        actor = {"X-Actor": "owner"}
        key = {"X-API-Key": ss.TEST_KEY, "X-Actor": "owner"}
        out = {}
        out["read"] = norm(pair.client("GET", "/objects/" + ss.P_ID, headers=actor)[1])
        patch = [{"op": "test", "path": "/version", "value": 1},
                 {"op": "replace", "path": "/description", "value": "Reviewed by owner"}]
        status, body, _ = pair.client("PATCH", "/objects/" + ss.P_ID, json_body=patch,
                                      headers=key, content_type=JP)
        assert status == 200, body
        out["patched"] = norm(body)
        for minutes in (30, 90):
            status, res, _ = pair.client(
                "POST", "/objects/%s/hooks/flightDelay" % ss.S_ID,
                json_body={"minutes": minutes}, headers={"X-API-Key": ss.TEST_KEY})
            assert status == 200, res
            out["invoke%d" % minutes] = res
        out["finalP"] = norm(pair.client("GET", "/objects/" + ss.P_ID, headers=actor)[1])
        out["finalS"] = norm(pair.client("GET", "/objects/" + ss.S_ID)[1])
        filename = ss.P_ID.replace(":", "%3A") + ".json"
        out["p_on_alpha"] = filename in os.listdir(os.path.join(pair.alpha.data_dir, "objects"))
        out["p_on_beta"] = filename in os.listdir(os.path.join(pair.beta.data_dir, "objects"))
        out["outbound"] = len(re.findall(r"sym outbound ", pair.alpha.log_text()))
        out["inbound"] = len(re.findall(r"sym inbound ", pair.beta.log_text()))
        return out
    finally:
        pair.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", default=None)
    args = parser.parse_args()
    base = args.workdir or tempfile.mkdtemp(prefix="sym01-")
    os.makedirs(base, exist_ok=True)
    local = trial(os.path.join(base, "local"), True)
    remote = trial(os.path.join(base, "remote"), False)
    keys = ("read", "patched", "invoke30", "invoke90", "finalP", "finalS")
    same = all(local[k] == remote[k] for k in keys)
    report = {
        "identical_normalized_results": same,
        "local": {"placement": {"P_on_alpha": local["p_on_alpha"], "P_on_beta": local["p_on_beta"]},
                  "sym_exchanges_outbound": local["outbound"], "sym_inbound": local["inbound"]},
        "remote": {"placement": {"P_on_alpha": remote["p_on_alpha"], "P_on_beta": remote["p_on_beta"]},
                   "sym_exchanges_outbound": remote["outbound"], "sym_inbound": remote["inbound"]},
        "final_packaging": remote["finalP"],
    }
    print(json.dumps(report, indent=2))
    return 0 if same and local["outbound"] == 0 and remote["outbound"] > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
