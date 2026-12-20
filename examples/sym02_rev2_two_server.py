#!/usr/bin/env python3
"""Run the SYM-02 Revision 2 generic entity-introduction demonstration.

    python examples/sym02_rev2_two_server.py [--workdir DIR]

Starts two live Morpheus servers on loopback, creates arbitrary entities on the
authority (M1), introduces each to M2 through the Python SDK, then uses only the
entity URN for GET, PATCH and a hook invocation.  It also establishes a remote
relationship from a hook, restarts both servers, moves M1 to a new endpoint,
and checks that the admitted routes still resolve.  Secrets are generated per
run and never printed.

Requires the test helpers in tests/sym_support.py and tests/test_sym02_revision2.py
and the Zeptosphere Python SDK (MORPHEUS_SDK_PATH or the Dropbox copy).
"""
import argparse
import json
import os
import pathlib
import sys
import tempfile

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "tests"))

import sym_support as ss  # noqa: E402
import test_sym02_revision2 as r2  # noqa: E402


def run(workdir):
    pair = r2.Rev2Pair(pathlib.Path(workdir) / "rev2")
    try:
        _, m2 = pair.clients()
        entity_id = r2.new_urn()
        ss.provision(pair.api_alpha, entity_id, r2.widget(
            entity_id, name="Revision 2 demo",
            acl={"read": ["sym:beta"], "write": ["sym:beta"]},
            hooks={"ping": {"language": "python", "code": r2.PING_HOOK}}))
        introduced = m2.introduce(entity_id, pair.alpha_id)
        read = m2.get(entity_id)
        patched = m2.patch(entity_id, [{"op": "replace", "path": "/name",
                                        "value": "Patched through M2"}])
        pong = m2.invoke(entity_id, "ping", {})

        second_id = r2.new_urn()
        ss.provision(pair.api_alpha, second_id, r2.widget(
            second_id, name="Second entity",
            acl={"read": ["sym:beta"], "write": ["sym:beta"]}))
        second = m2.introduce(second_id, pair.alpha_id)

        from_hook_id = r2.new_urn()
        ss.provision(pair.api_alpha, from_hook_id, r2.widget(
            from_hook_id, name="Established by hook",
            acl={"read": ["sym:beta"], "write": ["sym:beta"]}))
        carrier = r2.new_urn()
        ss.provision(pair.api_beta, carrier, {
            "@context": r2.MESSAGE_CONTEXT, "@type": "Carrier", "@id": carrier,
            "_private": {"owner": "operator",
                         "hooks": {"link": {"language": "python", "code": r2.LINK_HOOK}}}})
        status, hook_result, _ = pair.api_beta(
            "POST", "/objects/%s/hooks/link" % carrier,
            json_body={"target": from_hook_id, "authority": pair.alpha_id})
        assert status == 200, hook_result

        pair.restart()
        m2 = r2.EntitySpace(pair.beta.base, api_key=ss.TEST_KEY)
        after_restart = m2.get(entity_id)["name"]
        pair.change_authority_endpoint()
        m2 = r2.EntitySpace(pair.beta.base, api_key=ss.TEST_KEY)
        after_move = m2.get(entity_id)["name"]

        unknown = r2.new_urn()
        try:
            m2.get(unknown)
            unknown_status = 200
        except r2.MorpheusError as exc:
            unknown_status = exc.status

        state = r2.read_state(pair.beta.data_dir)
        return {
            "authority_server": pair.alpha_id,
            "requester_server": pair.beta_id,
            "introduced": introduced,
            "sdk_get_name": read["name"],
            "sdk_patch_name": patched["name"],
            "sdk_hook_result": pong,
            "second_entity_created": second["created"],
            "hook_relationship": hook_result["introduced"],
            "route_kinds": {k: v["kind"] for k, v in state["routes"].items()},
            "routes_after_restart": sorted(state["routes"]),
            "name_after_restart": after_restart,
            "name_after_authority_endpoint_change": after_move,
            "unknown_urn_status": unknown_status,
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
        with tempfile.TemporaryDirectory(prefix="sym02-r2-") as tmp:
            print(json.dumps(run(tmp), indent=2))


if __name__ == "__main__":
    main()
