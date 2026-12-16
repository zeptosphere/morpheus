# Morpheus — the object server

One process, one object space, one login. Objects are JSON files; behaviour is code stored in the
objects; applications are clients of the space, never its owners. This directory is the code and
its documentation.

## Run it

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp config.example.json config.json        # set "dev_api_key" to a key of your own
python server.py --config config.json --host 127.0.0.1 --port 5010
```

No database, no identity provider required; the default keys and paths in `config.example.json`
can be changed for the run.

```bash
curl -s localhost:5010/
curl -s localhost:5010/objects -H 'X-API-Key: ***'
curl -s -X PUT localhost:5010/objects/urn:dev:sodea:demo \
  -H 'X-API-Key: ***' -H 'Content-Type: application/json' \
  -d '{"@context":"https://sodea.org/context/1","@type":"Note","slug":"notes/demo","title":"hello"}'
```

## Test it

```bash
python -m pytest -q                       # 68 tests, about four seconds
```

The suite is also the conformance arbiter for any second implementation — it speaks HTTP when
`MORPHEUS_TARGET` is set. `docs/CONFORMANCE.md` gives the configuration and the command.

## The documents

| Document | Authority | Purpose |
|---|---|---|
| `docs/SPEC.md` | **normative** | the observable contract: routes, payloads, errors, precedence, defect exclusions (SPEC-5, 8 December 2026) |
| `docs/ARCHITECTURE.md` | explanatory | why the object space exists, what sits inside the boundary, the trade-offs |
| `docs/DESIGN.md` | explanatory | how the parts interact: write pipeline, activation, migrations, recovery |
| `docs/CHANGELOG.md` | **the change register** | every amendment, dated, with the sentence before and after |
| `docs/CONFORMANCE.md` | operational | how to start two instances and judge an implementation |

Where the documents disagree, the order is the order above.

### Amending the specification

The file is the unit. `docs/SPEC.md` is edited in place, and every amendment gets an entry in
`docs/CHANGELOG.md` — dated, quoting the sentence before and after, naming the section and the test
that must change with it. Revisions are numbered: SPEC-5 as supplied, then 5.1, 5.2, and the number
sits in the file's header.

## Layout

```
server.py                CLI entry point
app/api.py               routes and wiring
app/auth.py              dev key or Auth0 JWT
app/session.py           signed cookie
app/access.py            object ACL
app/config.py            dataclass, JSON file, environment
app/hooks/               engine (python in-process, javascript subprocess), llm, web
app/events/              engine, scheduler, /events blueprint
app/migrations/          preview, apply, undo
app/storage/             plugin interface, file, mongo
app/validation/          JSON Schema, base plus per type
app/static/              the applications the server mounts: notes, map, inspire, …
tests/                   the conformance suite, and the HTTP adapter that makes it portable
docs/                    the documents above
```

## What it does not do

- **Hooks run in the server process.** Python hooks are `exec`'d in the interpreter that serves the
  request: no timeout, no memory cap, no isolation. Only JavaScript hooks are subprocessed.
- **Event delivery is synchronous** and scans every object per event.
- **The scheduler keeps its last-run times in memory**, so a restart fires every due tick at once.
- No conditional GET, no deltas, no federation, no receipts.
- Backup carries objects, not media bytes: `data/media` must be copied separately.

---

## This repository

**One implementation, not the architecture.** Morpheus is one way of meeting the responsibilities the
architecture defines; a different implementation may divide the work differently.

**State.** An experimental server, in use, and under change. It is not a release.

**Licence.** None has been chosen yet; until one is added, no rights are granted.
