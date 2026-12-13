#!/usr/bin/env python3
"""Back up, restore and verify a Morpheus object space.

    python backup.py export --url http://127.0.0.1:5030 --key dev-key-123 --out space.json
    python backup.py import --url http://127.0.0.1:5031 --key dev-key-123 --in  space.json
    python backup.py verify --url http://127.0.0.1:5031 --key dev-key-123 --in  space.json

`import --clean` also deletes objects in the target that are not in the bundle, so
a restore can be made exact. Exit code 1 if any object fails to write or any
verification check fails.
"""
import argparse
import json
import sys

from app.backup import Client, export_space, import_bundle, verify_bundle


def main(argv=None):
    ap = argparse.ArgumentParser(description="Morpheus space backup and restore")
    sub = ap.add_subparsers(dest="cmd", required=True)

    e = sub.add_parser("export", help="write every object and the execution manifest")
    e.add_argument("--url", required=True)
    e.add_argument("--key", required=True)
    e.add_argument("--out", required=True)

    i = sub.add_parser("import", help="write a bundle into a space")
    i.add_argument("--url", required=True)
    i.add_argument("--key", required=True)
    i.add_argument("--in", dest="infile", required=True)
    i.add_argument("--clean", action="store_true", help="delete objects not in the bundle")

    v = sub.add_parser("verify", help="compare a space with a bundle")
    v.add_argument("--url", required=True)
    v.add_argument("--key", required=True)
    v.add_argument("--in", dest="infile", required=True)

    args = ap.parse_args(argv)

    if args.cmd == "export":
        bundle = export_space(args.url, args.key, args.out)
        print("exported %d object(s) from %s" % (bundle["count"], args.url))
        print("  schedules: %d  hooks: %d  subscriptions: %d" % (
            len(bundle["execution"]["schedules"]),
            len(bundle["execution"]["hooks"]),
            len(bundle["execution"]["subscriptions"])))
        print("  written to %s" % args.out)
        return 0

    with open(args.infile, encoding="utf-8") as fh:
        bundle = json.load(fh)

    if args.cmd == "import":
        client = Client(args.url, args.key)
        report = import_bundle(bundle, client, clean=args.clean)
        for rid in report["deleted"]:
            print("  deleted  %s" % rid)
        for r in report["results"]:
            if r["status"] == "written":
                print("  written  %s (version %s)" % (r["@id"], r.get("version")))
            else:
                print("  FAILED   %s — %s %s" % (r["@id"], r["http"], r.get("reason")))
        bad = [r for r in report["results"] if r["status"] != "written"]
        print("imported %d of %d" % (len(report["results"]) - len(bad), len(report["results"])))
        return 1 if bad else 0

    client = Client(args.url, args.key)
    report = verify_bundle(bundle, client)
    for c in report["checks"]:
        if c["result"] != "pass":
            print("  FAIL  %-42s %-12s %s" % (c["@id"], c["check"], c["detail"]))
    print("verified %d check(s): %d passed, %d failed" % (
        len(report["checks"]), report["passed"], report["failed"]))
    if report["unexpected"]:
        print("  unexpected objects: %s" % ", ".join(report["unexpected"]))
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
