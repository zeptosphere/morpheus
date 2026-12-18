# RADAR-01 — Title Radar experiment: implementation report

**18 December 2026 · experimental laboratory · generic Graphe extensions documented in
`docs/GRAPHE-01.md` (CH-011); `docs/SPEC.md` remains SPEC-5**

A Title Radar was built as an ordinary Morpheus entity (`@type: Radar`) whose scan, search and
describe behaviours are three independent Graphe behaviour entities. No Radar subsystem or
search engine was added to Morpheus; the only core changes are the generic Graphe expressions
`filter`, `contains`, `count` and `now` (with unit and integration tests).

## 1. Entities and hooks

| Role | Identity | Notes |
|---|---|---|
| Radar | `urn:uuid:80000000-0000-4000-8000-000000000008` | name `Title Radar`, scope `local`, capabilities `["titleSearch"]`, `index: []`, `lastScan: null` |
| scan behaviour | `urn:uuid:80000000-0000-4000-8000-000000000081` | query all local objects → filter → map → patch → count |
| search behaviour | `urn:uuid:80000000-0000-4000-8000-000000000082` | filter + contains, case-insensitive |
| describe behaviour | `urn:uuid:80000000-0000-4000-8000-000000000083` | object with name/type/scope/capabilities/indexSize/lastScan |

Radar hook descriptors (in `_private.hooks`) are ordinary Graphe references:
`scan`, `search`, `describe` each `{"runtime":"graphe","behaviour":"…","revision":1}`.
The Radar is an ordinary entity with standard identity, versioning and persistent storage.

## 2. Behaviour shapes

- **scan** — `let notes = query({})` (every locally stored object type, not only `Note`);
  `let titled = filter(notes, as note, where exists(/note/title))`; `let index = map(titled,
  as note, value {entity: /note/@id, type: /note/@type, title: /note/title})`; `patch`
  replaces `/index` with `vars.index` and `/lastScan` with `now({})`; returns
  `count(vars.index)`.
- **search** — returns `filter(self.index, as entry, where contains(entry.title, event.text,
  ignoreCase: true))`. The Radar is not modified.
- **describe** — returns `{name, type, scope, capabilities, indexSize: count(self.index),
  lastScan, search: {hook: "search", parameter: "text", matching: "case-insensitive substring
  on title"}}`.

Operator bindings in m1's `graphe.bindings` authorise the three hooks with principal `graphe`:
scan has `operations: ["query","patch"]`, `queryTypes: ["*"]` (all local object types), target
the Radar and `patchPaths: ["/index","/lastScan"]`; search and describe have no entity
operations. There are no Python or JavaScript Radar hooks.

## 3. Governance and scope

- **Local-only discovery** — `query` uses Morpheus's existing local collection retrieval,
  visibility check and public projection; it never forwards across SYM. The scan queries all
  local entity types (`{"query": {}}` with `queryTypes: ["*"]`), so a Note, Document, Topic or
  any other object with a title is indexed. The restricted discovery scope is the local server
  and the `graphe` principal's visibility, not a single type.
- **Restricted visibility** — the scan executes as the restricted `graphe` principal. In the
  acceptance fixture a `Note` restricted to `owner` is not returned by `query` and therefore
  never indexed; `_private` is never in index entries. Radar binding policy is the only
  authority granted to the behaviours.
- **Radar access** — the Radar entity carries no per-object ACL on m1 because m1 is a
  single-owner, login-gated server; every read or hook call requires the owner session or API
  key. In the password-gated acceptance test unauthenticated access is refused. The demo keeps
  the same rule; a future multi-principal deployment would grant Radar read/invoke only to
  principals allowed to see the complete index.
- **Budgets** — existing node, loop-item, binding, operation, time and value-size limits apply.
  A deliberately small node budget makes scan fail `GRAPHE_LIMIT` before touching the Radar.
  The full-size m1 experiment raised limits for the 490-object local store (458 title-bearing objects indexed).

## 4. Acceptance evidence

`tests/test_radar.py` (2 tests) and the reproducible script `examples/radar_demo.py` cover:

- collection with titled Notes, a titled Document, an untitled Note, and a restricted Note:
  scan indexes exactly the visible titled objects (4 in the demo, across `Note` and `Document`)
  and returns the count; entries have `entity`, `type`, `title`;
- word search across several titles; case-insensitive matching; a nonexistent word returns [];
- title edit + rescan; delete + rescan; index follows;
- restart over the same store retains the Radar, index and lastScan;
- search and describe leave the Radar version unchanged; scan records a UTC ISO 8601 `lastScan`;
- hooks are Graphe-only (no `code`/`language`); small budget fails cleanly; password gate blocks
  unauthenticated access.

Run:

```bash
.venv/bin/python examples/radar_demo.py
.venv/bin/python -m pytest -q tests/test_radar.py tests/test_graphe_unit.py tests/test_graphe.py
.venv/bin/python -m pytest -q      # 159 passed
```

The demo output includes `scan_count: 3`, `search_cold` and `search_COLD_ignoreCase` identical,
`search_none: []`, `describe.indexSize: 3`, rescan counts after edit/delete, and
`restart_persisted: true`.

## 5. Difficulties, missing primitives and observations

- **String-valued title test:** the requested vocabulary has `exists` but no type predicate.
  Scan filters on presence of `title`; all 458 title-bearing objects in m1 are strings today,
  but a non-string `title` would make the map/contains fail `GRAPHE_TYPE` rather than be skipped.
  A generic `isString`/`typeOf` expression is the clearest missing primitive for RADAR-02 if
  mixed types are admitted; the current filter should be read as "objects with a title", with
  the string-value check implicit in the local store's data.
- **Full index replacement** works with one `patch` on `/index` and `/lastScan`; there is no
  incremental index maintenance and no concurrency guard beyond ordinary Morpheus versioning.
- **Map/filter temporaries** are scoped and immutable, as required; no accumulators were exposed.
  The 490-object scan (458 indexed) needed larger `maxNodes`/`maxBindings`/`maxLoopItems` because each map and
  filter element charges nodes and bindings.
- **Searchable text** assumes the invocation passes `event.text`; a missing text raises
  `GRAPHE_MISSING` rather than returning no matches. The behaviour stays a pure filter and does
  not mutate the Radar.
- **Architectural observation:** the Radar is genuinely an entity-space component: its state is
  ordinary fields, its behaviours are ordinary entities and its search runs through `query`,
  `filter`, `contains`, `count`, `map`, `patch` and `now`. Moving the same entity to a
  multi-server space would require only federated query (explicitly reserved) and ACL grants
  for Radar access; no Morpheus change is implied by the Radar itself.
- **Reserved for later:** layered/federated Radars, incremental index updates, semantic search,
  per-result authorisation, richer query conditions, and string/type predicates.
