#!/usr/bin/env python
"""Morpheus — command line entry point.

    python server.py                              # file storage, dev key, port 5010
    python server.py --config config.json         # explicit configuration
    python server.py --host 0.0.0.0 --port 5010 --debug
"""
import argparse
import fcntl
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.api import create_app            # noqa: E402
from app.config import Config             # noqa: E402


def main():
    parser = argparse.ArgumentParser(description="Morpheus semantic object server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5010)
    parser.add_argument("--config", "-c", help="path to a JSON configuration file")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args()

    try:
        config = Config.load(args.config) if args.config else Config.load()
    except Exception as exc:
        sys.exit("Configuration error: %s" % exc)
    if args.config:
        config._config_path = os.path.abspath(args.config)

    if args.debug:
        config.debug = True

    # One server per object store. The file backend has no locking of its own, so a
    # second process pointed at the same directory would interleave writes.
    os.makedirs(config.storage_path, exist_ok=True)
    lock_path = os.path.join(config.storage_path, ".morpheus.lock")
    lock_handle = open(lock_path, "w")
    try:
        fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("Another Morpheus is already using %s" % config.storage_path)

    app = create_app(config)
    print("Morpheus on http://%s:%d  (storage=%s, auth=%s)" % (
        args.host, args.port, config.storage_backend, config.resolved_auth_mode()))
    app.run(host=args.host, port=args.port, debug=config.debug, use_reloader=False)


if __name__ == "__main__":
    main()
