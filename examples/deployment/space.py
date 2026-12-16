"""Private, file-backed Morpheus example. Run from a trusted checkout."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import secrets
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def initialise(path, store):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = dict(storage_backend="file", storage_path=str(store),
                  schema_path=str(store / "schemas"), strict_schemas=False,
                  auth_mode="dev", dev_api_key=secrets.token_urlsafe(32),
                  auth_password=secrets.token_urlsafe(24),
                  session_secret=secrets.token_urlsafe(48), session_days=1,
                  public_prefixes=[], shell_private=False, cors_enabled=False,
                  debug=False, start_background=False, mounts={})
    try:
        with path.open("x") as stream:
            json.dump(config, stream, indent=2)
            stream.write("\n")
    except FileExistsError:
        raise SystemExit(f"Configuration already exists: {path}")
    print("Created", path)


def verify(config, port):
    base = f"http://127.0.0.1:{port}"
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for route in ["/health/live", "/health/ready", "/", "/objects"]:
        headers = {"Accept": "application/json"}
        if route in ("/", "/objects"):
            headers["X-API-Key"] = config.dev_api_key
        req = urllib.request.Request(base + route, headers=headers)
        with client.open(req, timeout=5) as response:
            data = json.load(response)
        if route == "/objects":
            print(route, len(data["@graph"]), "visible objects")
        else:
            print(route, data)


def serve(config, port):
    from waitress import serve as run
    from app.api import create_app

    store = Path(config.storage_path)
    store.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (store / ".morpheus.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(f"Another Morpheus is already using {store}")
        run(create_app(config), host="127.0.0.1", port=port, threads=4)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["init", "serve", "check"])
    parser.add_argument("config", type=Path)
    parser.add_argument("--store", type=Path)
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    path = args.config.expanduser().absolute()
    if args.command == "init":
        if not args.store:
            parser.error("init requires --store")
        initialise(path, args.store.expanduser().resolve())
        return
    if not args.port or not 1 <= args.port <= 65535:
        parser.error("specify --port between 1 and 65535")
    for name in ("MONGO_URI", "MORPHEUS_STORAGE", "MORPHEUS_DEV_KEY",
                 "AUTH0_DOMAIN", "AUTH0_AUDIENCE"):
        if name in os.environ:
            parser.error(f"unset {name} for this file-only example")
    from app.config import Config
    cfg = Config.load(str(path))
    if (cfg.storage_backend != "file" or not Path(cfg.storage_path).is_absolute()
            or cfg.auth_mode != "dev" or not cfg.dev_api_key
            or cfg.dev_api_key == "dev-key-123" or not cfg.auth_password.strip()
            or not cfg.session_secret or cfg.shell_private or cfg.debug or cfg.cors_enabled):
        parser.error("use the private file profile described in DEPLOYMENT.md")
    if args.command == "serve":
        serve(cfg, args.port)
    else:
        verify(cfg, args.port)


if __name__ == "__main__":
    main()
