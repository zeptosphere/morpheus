# CAPABILITY-RADAR-01 — Capability Radar experiment

**18 December 2026 · experimental laboratory · generic Graphe extensions documented in
`docs/GRAPHE-01.md` (CH-014); `docs/SPEC.md` remains SPEC-5**

The Capability Radar discovers what the entity space **can do**: entities publicly advertise
capabilities, and a Radar entity indexes those declarations so an application or agent can
search them and inspect their interfaces without reading executable instructions. It is an
ordinary `Radar` entity with four Graphe behaviours (`scan`, `search`, `inspect`, `describe`);
no Morpheus API, authority rule or SYM change was made. The three generic expressions
`flatMap`, `concat` and `distinct` were introduced because the implementation genuinely needed
them (see §5).

## 1. Capability declarations

An entity advertises a capability in its public `capabilities` array; the executable hook
descriptor stays in `_private.hooks`:

```json
{
  "@type": "Translator",
  "name": "Translator",
  "capabilities": [
    {
      "hook": "translate",
      "description": "Translate text into another language",
      "parameters": {"text": "string", "language": "string"},
      "returns": "string",
      "sideEffects": false
    }
  ]
}
```

Hook name is the capability name; `description`, `parameters`, `returns` and `sideEffects` are
the public interface declaration. A declaration is informational in this experiment: it does
not grant authority and is not verified against the executable hook. Ordinary entity access
rules still apply — a capability on an entity invisible to the `graphe` principal is not
indexed.

## 2. Capability Radar entity and behaviour

| Role | Identity | Notes |
|---|---|---|
| Capability Radar | `urn:uuid:80000000-0000-4000-8000-000000000009` | `@type: Radar`, scope `local`, `capabilities` holds its own four declarations, `index: []`, `lastScan: null` |
| scan behaviour | `urn:uuid:80000000-0000-4000-8000-000000000084` | `query({})` → filter entities with capability declarations → nested `map` + `flatMap` → `patch` index/lastScan → `count` |
| search behaviour | `urn:uuid:80000000-0000-4000-8000-000000000085` | filter hook and description → `concat` → `distinct` |
| inspect behaviour | `urn:uuid:80000000-0000-4000-8000-000000000086` | filter by entity then hook; return entry or `{}` |
| describe behaviour | `urn:uuid:80000000-0000-4000-8000-000000000087` | name/type/scope/capabilities, `indexSize`, `coveredEntities` via `distinct`, `lastScan` |

All four hooks are `runtime: graphe`; the four behaviour entities also carry
BEHAVIOUR-INTERFACE-01 `description` + `interface` declarations. Bindings in m1's
`graphe.bindings` grant only `query`/`patch` on the Radar to the scan behaviour, with
`queryTypes: ["*"]`, targets the Radar, and `patchPaths: ["/index","/lastScan"]`; the other
three perform no entity operations. The Radar is login-gated on m1; no per-object ACL is used
there.

Index entries have the shape:

```json
{
  "entity": "urn:uuid:…",
  "type": "Translator",
  "hook": "translate",
  "description": "Translate text into another language",
  "parameters": {"text": "string", "language": "string"},
  "returns": "string",
  "sideEffects": false
}
```

## 3. Behaviour detail

- **scan** — queries every local object (`{"query": {}}`), selects public entities whose
  `capabilities[0].hook` exists (so legacy string capability lists such as Title Radar's
  `["titleSearch"]` are skipped), builds one entry per capability with a nested `map`, flattens
  with `flatMap`, replaces `/index` and `/lastScan` with one ordinary `patch`, and returns the
  number of indexed capability entries.
- **search** — reads `event.text`, filters the index once on `hook` and once on `description`
  with Unicode-aware case-insensitive `contains`, concatenates the two collections and applies
  `distinct`. An entry matching both is returned once; first-occurrence order is preserved.
  The Radar is not modified.
- **inspect** — takes `{"entity": "<canonical id>", "hook": "<hook name>"}`, filters the index
  by entity then hook (no boolean `and` needed), and returns the matching capability entry, or
  `{}` when no capability matches. Missing parameters raise `GRAPHE_MISSING`.
- **describe** — returns the Radar's declarations, index size, number of covered entities
  (`count(distinct(map(index, …/entity)))`) and `lastScan`.

## 4. Live m1 result

The live m1 space now declares 7 capabilities across 3 entities:

- Capability Radar itself — `scan`, `search`, `inspect`, `describe`;
- Hello world fetcher (`urn:uuid:40000000-…-000000000004`) — `fetchHello` (Graphe,
  `sideEffects: true`) and `getMessages` (legacy JavaScript, `sideEffects: false`);
- Notes query (`urn:uuid:60000000-…-000000000006`) — `queryNotes` (`sideEffects: false`).

Observed after `scan` on 18 December 2026:

- `scan` → **7** capability entries in 0.2 s, `lastScan: 2026-12-18T18:59:46Z`;
- `describe` → `indexSize: 7`, `coveredEntities: 3`;
- `search {"text":"messages"}` → `getMessages` and `fetchHello`;
- `search {"text":"hello"}` → `fetchHello`; `search {"text":"translate"}` → `[]` until a
  translating entity declares one;
- `inspect {"entity":"urn:uuid:60000000-…-000000000006","hook":"queryNotes"}` → the
  `queryNotes` declaration; unknown hook → `{}`;
- Title Radar (`describe` → index 458), Hello fetcher and Query notes continued to operate;
  adding the declarations did not change any hook descriptor or approval.

Later on 18 December, after the Relationship Radar was added with its own four capability
declarations, the Capability Radar was rescanned and reported 11 capabilities across 4 entities.
RADAR-02 then replaced that Radar's capability strings with the RADAR-02 shape and eight
`radar-demo/…` sample objects were added; a final rescan reports **11 capabilities across 6
entities** (`lastScan: 2026-12-18T19:23:29Z`).

## 5. Generic Graphe expressions added, and why

| Expression | Semantics | Why this experiment required it |
|---|---|---|
| `flatMap` | map each element to an array in a child lexical scope and concatenate the arrays in input order; non-array input or value → `GRAPHE_TYPE`; missing → `GRAPHE_MISSING`; same loop/budget/scope/no-shadow rules as `map` | one entity can declare several capabilities, so a per-entity map yields arrays of entries that must be flattened into one capability index |
| `concat` | concatenate two or more array expressions in order, preserving duplicates; non-array operand → `GRAPHE_TYPE` | search must combine hook-name matches and description matches without introducing a boolean `or` expression |
| `distinct` | remove later structurally equal elements, preserving first-occurrence order; JSON equality without boolean/number coercion; non-array → `GRAPHE_TYPE` | an entry whose hook **and** description match would otherwise appear twice after `concat`; `describe` also uses `distinct` to count covered entities |

Each is a pure expression with no side effects, authority or API change. `flatMap` and `distinct`
check loop-item, node, binding, time and value-size limits; `concat` checks loop-item and value
limits. Unit tests cover order, duplicates, empty collections, non-array/missing errors, scope
isolation, numeric/boolean equality and budgets.

## 6. Relationship to the Title Radar and next step

The Title Radar answers *what information exists* (index 458 local title-bearing objects); the
Capability Radar answers *what operations exist* (7 declared capabilities). A Space Radar can
combine the two answers without either Radar knowing about the other: search the Title Radar
for the information (`"Sri Lanka"`), search/inspect the Capability Radar for the operation
(`"translate"` → `Translator.translate` with `text`/`language` parameters), then request
explicit execution authority before invoking. No combined Space Radar entity was built in this
experiment.

## 7. Tests and demo

```bash
.venv/bin/python examples/capability_radar_demo.py
.venv/bin/python -m pytest -q tests/test_capability_radar.py   # 2 passed
.venv/bin/python -m pytest -q tests/test_graphe_unit.py        # 26 passed
.venv/bin/python -m pytest -q                                # 165 passed
```

`tests/test_capability_radar.py` covers scan/search/inspect/describe, case-insensitive OR
search with deduplication, restricted and legacy-capability exclusion, inspect found/not-found,
capability addition and entity deletion with rescan, restart persistence, Graphe-only hooks
and budget refusal; the demo prints the same flow as JSON. The live m1 capability declarations
for Hello world fetcher (v18) and Notes query (v11) were ordinary entity revisions; the
Capability Radar and four behaviours were created as new entities.

## 8. Limitations and out of scope

- Capability declarations are descriptive; there is no runtime type enforcement and no
  automatic verification that a declared `hook`, `parameters`, `returns` or `sideEffects`
  matches the implementation. Stale declarations are possible until the owner edits and
  rescans.
- Only entities declaring capability **objects** are indexed; legacy string capability arrays
  (for example Title Radar's `["titleSearch"]`) are skipped until converted. Title Radar was
  left unchanged to preserve its RADAR-01 public structure.
- Search is plain case-insensitive substring matching on hook and description; no ranking,
  aliases or semantic search. `distinct` uses structural JSON equality.
- `inspect` returns the indexed declaration rather than reading the entity or its private hook
  descriptor; it is read-only and does not execute anything.
- Layered/federated capability discovery, automatic schema validation, parameter checking and
  the combined Space Radar are reserved for later experiments.
