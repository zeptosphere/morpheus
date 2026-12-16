"""One local server, a terminal editor and a separate read-only web client."""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = "http://127.0.0.1:5085"
KEY = secrets.token_hex(24)
BOOK = "urn:example:fieldbook:lake"
CONTEXT = "urn:example:fieldbook:1"

# The hook runs on Morpheus. Only a summary leaves the hook.
SUMMARY = """def run(obj, params, save, load, delete):
    entries = [load(ref) for ref in obj["entries"]]
    present = [entry for entry in entries if entry is not None]
    reviewed = sum(1 for entry in present if entry.get("reviewed"))
    return {"found": len(present), "reviewed": reviewed,
            "missing": len(entries) - len(present)}
"""


def request(method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Content-Type": "application/json"}
    if method != "GET":
        headers["X-API-Key"] = KEY
    with urlopen(Request(BASE + path, data=data, headers=headers,
                         method=method), timeout=5) as response:
        return json.load(response)


def read(oid):
    return request("GET", "/objects/" + oid)


def create_if_absent(obj):
    try:
        read(obj["@id"])
    except HTTPError as exc:
        if exc.code != 404:
            raise
        request("PUT", "/objects/" + obj["@id"], obj)


def initialise():
    ids = []
    for suffix, title, body in [
        ("swifts", "Swifts over the lake", "Three birds feeding low over the water."),
        ("reeds", "At the reed bed", "Heard the first warbler just after sunrise.")
    ]:
        oid = BOOK + ":" + suffix
        ids.append(oid)
        create_if_absent({"@id": oid, "@context": CONTEXT, "@type": "Note",
                          "title": title, "body": body, "reviewed": False,
                          "tags": ["fieldwork"]})
    create_if_absent({"@id": BOOK, "@context": CONTEXT, "@type": "Fieldbook",
                      "title": "Lake observations", "entries": ids,
                      "_private": {"hooks": {"summary": {
                          "language": "python", "code": SUMMARY}}}})


def show():
    for index, oid in enumerate(read(BOOK)["entries"], 1):
        try:
            note = read(oid)
        except HTTPError as exc:
            if exc.code != 404:
                raise
            print(index, "Missing:", oid)
            continue
        state = "reviewed" if note["reviewed"] else "open"
        print(f'{index}  {note["title"]}  [{state}, v{note["version"]}]')


def edit(index, title=None):
    ids = read(BOOK)["entries"]
    if not 1 <= index <= len(ids):
        raise ValueError("Choose a listed note number.")
    note = read(ids[index - 1])
    if title is None:
        note["reviewed"] = True
    else:
        note["title"] = title
    request("PUT", "/objects/" + note["@id"], note)
    show()


def console():
    initialise()
    print("Open", BASE + "/fieldbook/")
    print("Commands: list | title NUMBER NEW TITLE | review NUMBER | summary | quit")
    show()
    while True:
        try:
            parts = input("fieldbook> ").split(maxsplit=2)
            if not parts:
                continue
            if parts == ["quit"]:
                return
            if parts == ["list"]:
                show()
            elif parts == ["summary"]:
                print(request("POST", "/objects/" + BOOK + "/hooks/summary", {}))
            elif parts[0] == "title" and len(parts) == 3:
                edit(int(parts[1]), parts[2])
            elif parts[0] == "review" and len(parts) == 2:
                edit(int(parts[1]))
            else:
                print("Try: title 1 Swifts at dusk")
        except HTTPError as exc:
            print("HTTP", exc.code, exc.read().decode(errors="replace")[:200])
        except (URLError, ValueError, TimeoutError) as exc:
            print("Request or input error:", exc)


def main():
    with socket.socket() as check:
        check.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            check.bind(("127.0.0.1", 5085))
        except OSError:
            raise SystemExit("Port 5085 is unavailable. Stop the other instance first.")
    env = dict(os.environ, MORPHEUS_STORAGE="file", MORPHEUS_DEV_KEY=KEY)
    # Keep request logs out of the prompt. The data directory is ignored by Git.
    store = ROOT / "data" / "fieldbook"
    store.mkdir(parents=True, exist_ok=True)
    with (store / "server.log").open("a") as log:
        proc = subprocess.Popen(
            [sys.executable, "server.py", "--config", str(HERE / "fieldbook.json"),
             "--host", "127.0.0.1", "--port", "5085"],
            cwd=ROOT, env=env, stdout=log, stderr=log)
        try:
            for _ in range(100):
                if proc.poll() is not None:
                    break
                try:
                    # Check the per-run key before creating any objects.
                    probe = Request(BASE + "/objects?full=1",
                                    headers={"X-API-Key": KEY})
                    with urlopen(probe, timeout=1) as response:
                        if "@graph" in json.load(response) and proc.poll() is None:
                            console()
                            return
                except HTTPError:
                    break
                except (URLError, TimeoutError):
                    time.sleep(0.1)
            raise SystemExit("Cannot start Fieldbook. Check port 5085 and data/fieldbook/server.log.")
        except (EOFError, KeyboardInterrupt):
            print()
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait()


if __name__ == "__main__":
    main()
