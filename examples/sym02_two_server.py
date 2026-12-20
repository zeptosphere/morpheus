#!/usr/bin/env python3
"""Run the SYM-02 dynamic-introduction / Messenger two-server experiment.

    python examples/sym02_two_server.py [--workdir DIR]

Starts two live Morpheus processes on loopback in a temporary directory (or
--workdir), provisions the Messenger mailbox/room fixture, invites Alpha to the
room hosted on Beta with no preconfigured route or per-ID grant, exchanges
messages both ways, checks placement (authority owns the objects; recipient holds
only route/grant metadata), restarts both servers, and reports what happened.
Secrets are generated per run and never printed.

Requires the test helpers in tests/sym_support.py and tests/test_sym02.py and the
project's venv.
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
import test_sym02 as t02  # noqa: E402


def run(workdir):
    pair = t02.DynPair(pathlib.Path(workdir) / "remote")
    try:
        t02.provision_dyn(pair)
        status, invited, _ = t02.invite(pair)
        assert status == 200, invited
        status, room, _ = pair.api_alpha("GET", "/objects/" + t02.ROOM, key=False)
        assert status == 200, room
        status, sent, _ = pair.api_alpha("POST", "/objects/%s/hooks/sendMessage" % t02.ROOM,
                                         json_body={"text": "Hello from Alice"})
        assert status == 200, sent
        x = sent["messageId"]
        status, sent_b, _ = pair.api_beta("POST", "/objects/%s/hooks/sendMessage" % t02.ROOM,
                                          json_body={"text": "Hello from Bob"})
        assert status == 200, sent_b
        y = sent_b["messageId"]
        status, listing, _ = pair.api_alpha("POST", "/objects/%s/hooks/listMessages" % t02.ROOM,
                                            json_body={})
        assert status == 200, listing
        pair.restart()
        status, after, _ = pair.api_alpha("GET", "/objects/" + t02.ROOM, key=False)
        assert status == 200, after
        state_a = t02.read_state(pair.alpha.data_dir)
        state_b = t02.read_state(pair.beta.data_dir)
        return {
            "room": t02.ROOM,
            "invitation_grant": invited["grantId"],
            "message_ids": [x, y],
            "listed_through_alpha": listing["messageIds"],
            "room_on_beta_only": (t02.object_file(pair.beta.data_dir, t02.ROOM).exists()
                                  and not t02.object_file(pair.alpha.data_dir, t02.ROOM).exists()),
            "alpha_routes": sorted(state_a.get("routes", {})),
            "alpha_grants": len(state_a.get("grants", {})),
            "beta_grants": len(state_b.get("grants", {})),
            "alpha_outbound_log": len(re.findall(r"sym outbound .* v2 ",
                                                  pair.alpha.log_text())),
            "beta_inbound_log": len(re.findall(r"sym inbound .* v2 ", pair.beta.log_text())),
            "restart_room_title": after.get("title"),
        }
    finally:
        pair.stop()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workdir", help="keep the fixture here instead of a temporary directory")
    args = parser.parse_args()
    if args.workdir:
        os.makedirs(args.workdir, exist_ok=True)
        result = run(args.workdir)
        print(json.dumps(result, indent=2))
        print("workdir:", args.workdir)
    else:
        with tempfile.TemporaryDirectory(prefix="sym02-") as tmp:
            result = run(tmp)
            print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
