#!/usr/bin/env python3
"""Run the GRAPHE-01 two-server shipment experiment: a local trial (L) and a remote trial (R).

    python examples/graphe_two_server.py [--workdir DIR]

Starts two real Morpheus processes on loopback in a temporary directory, provisions the
GRAPHE-01 fixture through the ordinary API, invokes the same Shipment.flightDelay hook
with 30, 60 and 90 minutes in both arms, and prints normalized results, where P lived,
the SYM exchange counts and Graphe operation counts.  Secrets are generated per run and
never printed.  No production server or stable contract is touched.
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

import graphe_support as gs  # noqa: E402
import sym_support as ss  # noqa: E402


def norm(value):
    if isinstance(value, dict):
        return {k: norm(v) for k, v in value.items() if k != "lastModified"}
    if isinstance(value, list):
        return [norm(v) for v in value]
    return value


def _put_for(pair, srv):
    def put(oid, obj):
        status, body, _ = pair.api(srv, "PUT", "/objects/" + oid, json_body=obj)
        if status not in (200, 201):
            raise AssertionError("provisioning %s failed: %s %s" % (oid, status, body))
        return body
    return put


def trial(workdir, local_mode):
    # Alpha forwards S.flightDelay through a Graphe behaviour.  Peer scope is deliberately
    # narrow: only the one invoke Alpha->Beta of P.receiveDelay is allowed.
    alpha_graphe = gs.graphe_config([gs.s_binding(), gs.p_binding()])
    beta_graphe = gs.graphe_config([gs.p_binding()])
    outbound_alpha = {"callers": ["graphe"], "targets": [gs.P_ID],
                      "operations": ["invoke"], "hooks": ["receiveDelay"]}
    inbound_beta = {"targets": [gs.P_ID], "operations": ["invoke"],
                    "hooks": ["receiveDelay"]}
    pair = ss.Pair(pathlib.Path(workdir), routes_alpha={} if local_mode else None,
                   routes_beta={}, outbound_alpha=outbound_alpha, inbound_beta=inbound_beta,
                   extra_alpha={"graphe": alpha_graphe}, extra_beta={"graphe": beta_graphe})
    try:
        fwd = gs.behaviour_object(gs.FWD_ID, "Forward flight delay", gs.fwd_payload())
        handle = gs.behaviour_object(gs.HANDLE_ID, "Handle delay", gs.handle_payload())
        s = gs.shipment_object()
        p = gs.packaging_object()
        if local_mode:
            put_alpha = _put_for(pair, pair.alpha)
            for oid, obj in ((gs.FWD_ID, fwd), (gs.HANDLE_ID, handle),
                             (gs.P_ID, p), (gs.S_ID, s)):
                put_alpha(oid, obj)
            p_host = pair.alpha
            p_srv = "alpha"
        else:
            put_alpha = _put_for(pair, pair.alpha)
            put_beta = _put_for(pair, pair.beta)
            put_alpha(gs.FWD_ID, fwd)
            put_alpha(gs.S_ID, s)
            put_beta(gs.HANDLE_ID, handle)
            put_beta(gs.P_ID, p)
            p_host = pair.beta
            p_srv = "beta"

        owner = {"X-API-Key": ss.TEST_KEY, "X-Actor": "owner"}
        read_headers = {"X-Actor": "owner"}
        out = {}
        status, initial, _ = pair.api(p_host, "GET", "/objects/" + gs.P_ID, headers=read_headers)
        assert status == 200, initial
        out["initialP"] = norm(initial)
        results = []
        for minutes in (30, 60, 90):
            status, res, _ = pair.client(
                "POST", "/objects/%s/hooks/flightDelay" % gs.S_ID,
                json_body={"minutes": minutes}, headers=owner)
            assert status == 200, (minutes, status, res)
            results.append(res)
        out["results"] = results
        status, final_p, _ = pair.api(p_host, "GET", "/objects/" + gs.P_ID, headers=read_headers)
        assert status == 200, final_p
        status, final_s, _ = pair.api(pair.alpha, "GET", "/objects/" + gs.S_ID, headers=read_headers)
        assert status == 200, final_s
        out["finalP"] = norm(final_p)
        out["finalS"] = norm(final_s)
        filename = gs.P_ID.replace(":", "%3A") + ".json"
        out["p_on_alpha"] = filename in os.listdir(os.path.join(pair.alpha.data_dir, "objects"))
        out["p_on_beta"] = filename in os.listdir(os.path.join(pair.beta.data_dir, "objects"))
        out["sym_outbound"] = len(re.findall(r"sym outbound ", pair.alpha.log_text()))
        out["sym_inbound"] = len(re.findall(r"sym inbound ", pair.beta.log_text()))
        out["graphe_alpha_remote_ops"] = sum(
            int(m) for m in re.findall(r"graphe .*? remote_ops=(\d+)", pair.alpha.log_text()))
        out["graphe_beta_local_ops"] = sum(
            int(m) for m in re.findall(r"graphe .*? local_ops=(\d+)", pair.beta.log_text()))
        out["p_host"] = p_srv
        return out
    finally:
        pair.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", default=None)
    args = parser.parse_args()
    base = args.workdir or tempfile.mkdtemp(prefix="graphe01-")
    os.makedirs(base, exist_ok=True)
    local = trial(os.path.join(base, "local"), True)
    remote = trial(os.path.join(base, "remote"), False)
    keys = ("initialP", "results", "finalP", "finalS")
    same = all(local[k] == remote[k] for k in keys)
    report = {
        "identical_normalized_results": same,
        "results": remote["results"],
        "local": {
            "placement": {"P_on_alpha": local["p_on_alpha"], "P_on_beta": local["p_on_beta"]},
            "sym_exchanges_outbound": local["sym_outbound"], "sym_inbound": local["sym_inbound"],
        },
        "remote": {
            "placement": {"P_on_alpha": remote["p_on_alpha"], "P_on_beta": remote["p_on_beta"]},
            "sym_exchanges_outbound": remote["sym_outbound"], "sym_inbound": remote["sym_inbound"],
        },
        "final_packaging": remote["finalP"],
        "final_shipment": remote["finalS"],
    }
    print(json.dumps(report, indent=2))
    ok = (same and local["sym_outbound"] == 0
          and remote["sym_outbound"] == 3 and remote["sym_inbound"] == 3
          and local["p_on_alpha"] and not local["p_on_beta"]
          and remote["p_on_beta"] and not remote["p_on_alpha"]
          and remote["results"] == [False, False, True])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
