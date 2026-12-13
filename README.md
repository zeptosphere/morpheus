# Morpheus — the object server

One process, one object space, one login. Objects are JSON files; behaviour is code stored in the
objects; applications are clients of the space, never its owners. This directory is the code and
its documentation.

## Run it

```bash
cd server
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python server.py --config ~/morpheus/config.json --host 0.0.0.0 --port 5010
```

No database, no identity provider required. The live deployment runs from `~/morpheus/app`
(rsync'd by `~/morpheus/bin/deploy.sh`), keeps its objects in `~/morpheus/data` — deliberately
outside Dropbox — and is supervised by the launchd job `com.skystrategy.morpheus`.

```bash
curl -s localhost:5010/
curl -s localhost:5010/objects -H 'X-API-Key: …'
curl -s -X PUT localhost:5010/objects/urn:dev:sodea:demo \
  -H 'X-API-Key: …' -H 'Content-Type: application/json' \
  -d '{"@context":"https://sodea.org/context/1","@type":"Note","slug":"notes/demo","title":"hello"}'
```

## Test it

```bash
python -m pytest -q                       # 68 tests, about four seconds
```

The suite is also the conformance arbiter for any second implementation — it speaks HTTP when
`MORPHEUS_TARGET` is set. `docs/CONFORMANCE.md` gives the configuration and the command.

## The documents

Three documents, each with one job. Where they disagree, the order is the order below.

| Document | Authority | Purpose |
|---|---|---|
| `docs/SPEC.md` | **normative** | the observable contract: routes, payloads, errors, precedence, defect exclusions (SPEC-5, 8 December 2026) |
| `docs/ARCHITECTURE.md` | explanatory | why the object space exists, what sits inside the boundary, the trade-offs |
| `docs/DESIGN.md` | explanatory | how the parts interact: write pipeline, activation, migrations, recovery |
| `docs/CHANGELOG.md` | **the change register** | every amendment, dated, with the sentence before and after |
| `docs/evidence.md` | operational | which test holds which section to the contract, and where the gaps are |
| `docs/CONFORMANCE.md` | operational | how to start two instances and judge an implementation |
| `docs/SPEC-WRITER-INSTRUCTION.md` | method | what to tell an AI that is writing a specification of this kind |

`docs/generated/` holds the mechanical products — the route and configuration index, and the
captured contract with a real request and response for every endpoint — produced by
`~/tmpwork/make_spec.py` and `make_spec2.py`. They are evidence, not authority.

### Amending the specification

The file is the unit. `docs/SPEC.md` is edited in place, and every amendment gets an entry in
`docs/CHANGELOG.md` — dated, quoting the sentence before and after, naming the section and the test
that must change with it. Revisions are numbered: SPEC-5 as supplied, then 5.1, 5.2, and the number
sits in the file's header.

`docs/evidence.md` maps each test to the section it holds the server to. Its purpose is the one
question a document cannot answer about itself: **which statements have no test.** That question
found the two behaviours in CH-004 that cost a candidate build 45 assertions.

A clause-per-obligation register was tried for §2 and §3 and retired — the reasons are in CH-003,
and the register itself is kept at `docs/archive-2026-12-08/clauses-section-2-and-3.json`.



`docs/archive-2026-12-08/` holds what the current set replaced: `CONTRACT.md` (the consolidation-era
interface), `SPEC-captured-contract-2026-12-08.md` and `SPEC-INDEX-2026-12-08.md` (my own
behaviour-captured specification, written before SPEC-5, and kept because it records exchanges
rather than intentions), and two reviews of the intermediate revisions.

## Layout

```
server/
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

**One implementation, not the architecture.** Morpheus is one way of meeting the responsibilities the architecture
defines; a different implementation may divide the work differently.

**What belongs here.** The server, its HTTP contract, its storage, its execution model, its tests, and the
implementation documentation — including SPEC-5, the reconstruction contract.

**What does not.** The architecture itself (see `specifications`), the clients that talk to the server (see
`entity-editor`, `browser-runtime`), or provisioning scripts (see `provisioning`).

**State.** Private. The server runs and is in use on the author's own machine. It was developed in a single private
working repository and is being moved here; that repository remains the working copy until the move is finished.

**Before this becomes public.** No licence has been chosen, so nothing here is published yet. The development key in
`app/config.py` and `tests/` is a documented default, and would need replacing rather than republishing.
