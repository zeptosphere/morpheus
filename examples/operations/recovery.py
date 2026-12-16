"""Offline-style checkpoint checks for a quiescent private file-backed instance."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.backup import Client, build_bundle, digest, import_bundle, verify_bundle, FORMAT


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def inventory(directory):
    result = {}
    if directory.is_symlink():
        raise SystemExit("Media directory must not be a symlink")
    if directory.exists():
        require(directory.is_dir(), "Invalid media directory")
        for path in sorted(directory.iterdir()):
            require(not path.is_symlink() and path.is_file() and not path.name.endswith(".part"),
                    "Unexpected media entry or incomplete upload")
            h = hashlib.sha256()
            with path.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    h.update(block)
            result[path.name] = h.hexdigest()
    return result


def compare(bundle, objects):
    expected = {e["@id"]: e["sha256"] for e in bundle["objects"]}
    require(len(expected) == bundle["count"] == len(bundle["objects"]), "Invalid count or duplicate ID")
    actual = {obj["@id"]: digest(obj) for obj in objects}
    require(len(actual) == len(objects) and actual == expected,
            "Object IDs or contents differ. Check the target and keep writers paused.")


def check_store(store, bundle, files):
    records = []
    for path in (store / "objects").glob("*.json"):
        require(path.is_file() and not path.is_symlink(), "Unexpected object entry")
        obj = json.loads(path.read_text(encoding="utf-8"))
        if obj.get("@type") == "Media" and obj.get("file") and obj.get("sha256"):
            require(files.get(obj["file"]) == obj["sha256"], "Media record mismatch")
        records.append(obj)
    compare(bundle, records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["export", "restore", "check"])
    parser.add_argument("config", type=Path)
    parser.add_argument("port", type=int)
    parser.add_argument("checkpoint", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    require(cfg["storage_backend"] == "file" and cfg["auth_mode"] == "dev"
            and cfg["dev_api_key"] and cfg["start_background"] is False,
            "Use the private file profile with background work paused")
    store = Path(cfg["storage_path"]).resolve(strict=True)
    folder = args.checkpoint.resolve()
    require(store != folder and store not in folder.parents and folder not in store.parents,
            "Keep the checkpoint separate from the store")
    media = store / "media"
    saved = folder / "media"
    manifest = folder / "checkpoint.json"
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.ProxyHandler({})))
    client = Client(f"http://127.0.0.1:{args.port}", cfg["dev_api_key"])
    require(client.info()["storage"] == "file", "Expected file storage")
    if args.action == "export":
        require(not folder.exists(), "Use a new checkpoint directory")
        folder.mkdir(parents=True)
        bundle = build_bundle(client)
        files = inventory(media)
        check_store(store, bundle, files)
        if media.exists():
            shutil.copytree(media, saved)
        else:
            saved.mkdir()
        require(inventory(saved) == files, "Media changed during export")
        compare(bundle, client.space())
        with (folder / "space.json").open("x", encoding="utf-8") as out:
            json.dump(bundle, out, ensure_ascii=False, indent=2)
        with manifest.open("x", encoding="utf-8") as out:
            json.dump({"media": files}, out, indent=2)
    else:
        files = json.loads(manifest.read_text(encoding="utf-8"))["media"]
        bundle = json.loads((folder / "space.json").read_text(encoding="utf-8"))
        require(bundle["format"] == FORMAT, "Unknown bundle format")
        compare(bundle, [entry["object"] for entry in bundle["objects"]])
        require(inventory(saved) == files, "Checkpoint media mismatch")
        if args.action == "restore":
            require(not client.space() and not inventory(media) and not any((store / "objects").iterdir()),
                    "Restore requires an empty target store")
            shutil.copytree(saved, media, dirs_exist_ok=True)
            report = import_bundle(bundle, client, clean=False)
            require(all(item["status"] == "written" for item in report["results"]),
                    "Partial import. Inspect the target and retry in a fresh space.")
        report = verify_bundle(bundle, client)
        require(not report["failed"] and not report["unexpected"], "Bundle verification failed")
        compare(bundle, client.space())
        require(inventory(media) == files, "Target media mismatch")
        check_store(store, bundle, files)
    print(f'{args.action} passed: {bundle["count"]} objects, {len(files)} media files')


if __name__ == "__main__":
    main()
