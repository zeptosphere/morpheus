# Morpheus

**Morpheus is an experimental Python server for persistent objects.** Applications
use its HTTP API to create, read and change JSON objects. An object can also
carry behaviour that runs when something happens or when a schedule falls due.

Imagine writing a note on your phone. A desktop editor opens it later, and a
project dashboard links to it. When you replace the phone app, the other two
clients keep working. They still refer to the same note, held by Morpheus.

## Choose a starting point

- **[Run this checkout](#run-morpheus-locally)** to try the Morpheus HTTP API
  with Python and curl. Write a note, retrieve it by name and check that it
  survives a server restart. This example runs on port 5010.
- **[Explore Zeptosphere Quickstart](https://github.com/zeptosphere/quickstart)**
  to see several applications share the same objects. Edit a note in Notes,
  find the new title in Map and inspect its fields in Iris. Watch the
  heartbeat count increase every five seconds.

Quickstart is a separate repository. Its installer fetches Morpheus at a pinned
commit and sets up a separate server on port 5070; its small standard-library
Python provisioner creates the five starter entities. You can run the API
example below without installing Quickstart.

## How it works

An **object space** is the collection of objects managed by one Morpheus
instance. Each object has an identifier (`@id`), a type (`@type`) and a context
(`@context`). You choose the fields that describe the thing you are working
with. A note might have a title and text. A project might hold references to
several notes.

A **slug** gives an object a readable name such as `notes/first`. Clients can
use that name to find the object and keep its ID for a lasting reference.

A **hook** is code attached to an object. For example, a project could use a
scheduled hook to review its outstanding tasks even when the dashboard is closed.
The server must be running for scheduled work to take place.

```mermaid
flowchart TD
    A[Phone app] -->|Write note| M[Morpheus HTTP API]
    B[Desktop editor] -->|Edit note| M
    C[Project dashboard] -->|Read note| M
    M --> S[Object space]
    E[Events and schedules] --> H[Object hooks]
    H --> S
    S --> F[File storage or MongoDB]
```

Morpheus supports optional JSON Schema validation by type, object access rules,
Python and JavaScript hooks, media storage, migration previews and object
export and restore. The local example uses files and a development key.

> **Use a trusted local environment.** Python hooks run inside the server
> process without isolation, a timeout or a memory limit. Anyone who can
> supply executable hooks may be able to run code with the server's privileges.
> Keep this example on localhost and use only trusted objects and code.
> Read the [security policy](SECURITY.md) before using real data or sharing access.

## Run Morpheus locally

Use a fresh checkout on macOS or Linux with Python 3, pip, venv and curl.
Run the commands from the directory containing `server.py`. The launcher uses
Unix file locking. You do not need a separate database or identity provider.

### 1. Start the server

In the first terminal, create an environment and start a local instance.
The key below is for this disposable example only.

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
MORPHEUS_DEV_KEY=local-note-demo python server.py --config config.example.json --host 127.0.0.1 --port 5010
```

### 2. Write a note

In a second terminal, send a JSON object to the ID you want it to have.

```bash
base=http://127.0.0.1:5010/objects
curl -i -X PUT "$base/urn:example:note:1" \
  -H 'X-API-Key: local-note-demo' \
  -H 'Content-Type: application/json' \
  -d '{
    "@context": "urn:example:context:1",
    "@type": "Note",
    "slug": "notes/first",
    "title": "Field notes",
    "text": "The swifts returned today."
  }'
```

The first write returns **201 Created**. Look for `"@id": "urn:example:note:1"`
and `"version": 1` in the response. The context here is an example identifier.
The server takes the object's ID from the URL.

### 3. Read it from another client

Open a third terminal and retrieve the note by name.

```bash
curl -fsS http://127.0.0.1:5010/objects/notes/first
```

Check the returned ID. The name and the ID lead to the same object. Now close
the second terminal, stop the server with Ctrl+C and repeat the last command
from step 1 in the first terminal. Run the read again. The note is still there
because Morpheus stored it under `./data`.

To try an edit, repeat step 2 with different text. Expect **200 OK** and
version 2. A PUT replaces the public fields, so include all those you want to
keep. If you omit `_private`, the server preserves existing private fields.

## Current limits

- Each server manages its own space. There is no built-in federation or distributed execution in the stable contract. SYM-01 (static peers) and SYM-02 Revision 2 (verified generic entity introductions, separate resolution/authorization, and the earlier Messenger grants) are the opt-in experimental server-to-server layer, disabled by default; start with [docs/SYM.md](docs/SYM.md), read the [SYM-02 Revision 2 specification](docs/SYM-02-REV2.md), with the earlier reports kept as [SYM-01](docs/SYM-01.md) and [SYM-02](docs/SYM-02.md). GRAPHE-01, an experimental structured-behaviour adapter, is discontinued: never served, disabled by default, and its code is retained only for dependent RADAR experiments ([historical report](docs/GRAPHE-01.md)).
- Event delivery is synchronous and scans the space for each event.
- The scheduler keeps last-run times in memory. Due work can run again after a restart.
- Object backups exclude media bytes. Copy `data/media` separately when using the default storage path.
- The API has no conditional GET or incremental synchronisation.

## Documentation

| If you want to… | Start here |
| --- | --- |
| Install a private instance or run several spaces | [Deployment guide](docs/DEPLOYMENT.md) |
| Monitor, back up, restore or upgrade a space | [Operations](docs/OPERATIONS.md) |
| Propose a change or run local tests | [Contributing](CONTRIBUTING.md) |
| Review deployment risks or report a security concern | [Security policy](SECURITY.md) |
| Build a working application with two clients | [Developer guide](docs/DEVELOPER.md) |
| Build a client or look up a request | [HTTP API](docs/API.md) |
| Understand the principles guiding the architecture | [Principles](docs/PRINCIPLES.md) |
| Understand entities, objects and shared state | [Concepts](docs/CONCEPTS.md) |
| Understand the server boundary and design choices | [Architecture](docs/ARCHITECTURE.md) |
| Assess quality objectives, evidence and known gaps | [Quality attributes](docs/QUALITY-ATTRIBUTES.md) |
| Follow a write, hook, event, migration or restore | [Functional design](docs/DESIGN.md) |
| Check HTTP behaviour, error cases and compatibility | [Server specification (SPEC-5)](docs/SPEC.md) |
| Verify an implementation over HTTP | [Conformance guide](docs/CONFORMANCE.md) |
| Trace amendments to the specification | [Specification change register](docs/CHANGELOG.md) |
| Configure or develop with SYM server-to-server exchange (disabled by default) | [SYM operator and developer guide](docs/SYM.md) |
| Read the SYM-02 Revision 2 specification and implementation report | [SYM-02-REV2](docs/SYM-02-REV2.md) · [report](docs/SYM-02-REV2-REPORT.md) |
| Read the historical SYM implementation reports | [SYM-01](docs/SYM-01.md) · [SYM-02](docs/SYM-02.md) |
| Read the superseded GRAPHE-01 experiment (discontinued, never served) | [GRAPHE-01 historical report](docs/GRAPHE-01.md) |
| Run the RADAR-01 Title Radar experiment (Radar entity + Graphe behaviours) | [RADAR-01 report](docs/RADAR-01.md) · `examples/radar_demo.py` |
| Declare Graphe behaviour interfaces for discovery and reuse | [BEHAVIOUR-INTERFACE-01](docs/BEHAVIOUR-INTERFACE-01.md) |
| Discover executable capabilities across the entity space | [CAPABILITY-RADAR-01](docs/CAPABILITY-RADAR-01.md) · `examples/capability_radar_demo.py` |
| Discover entity-to-entity relationships from reference fields | [RELATIONSHIP-RADAR-01](docs/RELATIONSHIP-RADAR-01.md) · `examples/relationship_radar_demo.py` |
| RADAR-02 Relationship Radar: recursive reference discovery, incoming/outgoing/unresolved | [RADAR-02](docs/RADAR-02.md) · `examples/radar02_demo.py` |
| RADAR-03 Space Radar: registry of specialist Radars, delegated discover/research, Type Radar extension | [RADAR-03](docs/RADAR-03.md) · `examples/radar03_demo.py` |
| Observe entity activity, interactions, evolution and behaviour utilisation (disabled by default) | [OBSERVATION-01](docs/OBSERVATION-01.md) · `examples/observation_benchmark.py` |
| Explore configuration and sample scripts | [Example configuration](config.example.json) and [examples](examples/) |

**Known PUT exception.** Omit `_private` to preserve existing private data. Sending an empty section clears it. See [SPEC-5 errata](docs/ERRATA.md).

Architecture and design explain the implementation. SPEC-5 defines the
observable contract. Under §0, record any disagreement with the suite and
follow the suite for the tested compatibility profile. Escalate conflicts
involving excluded security defects.

## Tests and contributions

See [Contributing](CONTRIBUTING.md) first. HTTP conformance setup deletes objects in configured targets. Reserve it for disposable test instances.

With the virtual environment active, run the local suite from the repository root.

```bash
unset MORPHEUS_TARGET MORPHEUS_GUARDED
python -m pip install pytest
python -m pytest -q
```

Start with [the launcher](server.py) and [HTTP routes](app/api.py) to trace a
request. The [application packages](app/) contain storage, validation, hooks,
events and migrations. The [tests](tests/) include an HTTP adapter for testing
another implementation.

For sensitive issues, follow the [private reporting instructions](SECURITY.md#report-a-security-concern).

For a bug report, include a minimal request, the expected result and the
observed response. Remove credentials and private data. For a behaviour change,
include a test. Amend [SPEC.md](docs/SPEC.md) in place when the contract
changes, increment its revision and record the date, section, old and new
wording and affected test in [CHANGELOG.md](docs/CHANGELOG.md).

## Morpheus and Zeptosphere

[Zeptosphere](https://zeptosphere.org/) explores what becomes possible when
digital things exist independently of the tools we use. Morpheus is one
experimental implementation of that idea. The wider project also explores
questions that remain open in this server.

## Licence

Copyright © 2026 Henk Mulder.

Morpheus is licensed under the [Apache License, Version 2.0](LICENSE).
