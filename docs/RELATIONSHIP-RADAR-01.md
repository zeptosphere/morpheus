# RELATIONSHIP-RADAR-01 — Relationship Radar experiment

**18 December 2026 · experimental laboratory · generic Graphe extensions documented in
`docs/GRAPHE-01.md` (CH-015); `docs/SPEC.md` remains SPEC-5**

The Relationship Radar discovers how entities refer to one another: it walks the public fields
of the local entity space and indexes an edge for every string or array value that is the id of
an existing visible entity. It is an ordinary `Radar` entity with four Graphe behaviours
(`scan`, `search`, `inspect`, `describe`); there is no relationship subsystem in Morpheus and
no schema change. Four generic expressions — `entries`, `typeOf`, `member` and `not` — were
introduced because walking fields and testing values genuinely required them (§5).

## 1. What counts as a relationship

There is no built-in relationship schema in Morpheus; a relationship is an application
convention (see `docs/CONCEPTS.md`). For this experiment a relationship is inferred from
**existing fields**:

- a public top-level field whose string value is exactly an existing entity id, or
- a public top-level array field containing such id strings.

The target must exist and be visible to the `graphe` principal (`query` returns public objects
only). Metadata and identity fields are excluded from inference: `@context`, `@type`, `@id`,
`slug`, `route`, `source`, `body`, `lastModified`, `version`, `capabilities`, `index`.
Nested objects are not traversed in this phase, and self-edges are dropped. An edge records the
field name as its predicate; no predicate vocabulary or inverse consistency is enforced (if an
entity stores both `parents` and `children`, both edges are indexed independently).

Index entry shape:

```json
{
  "from": "notes/…",
  "fromType": "Note",
  "predicate": "topic",
  "to": "topics/dare"
}
```

## 2. Relationship Radar entity and behaviours

| Role | Identity | Notes |
|---|---|---|
| Relationship Radar | `urn:uuid:80000000-0000-4000-8000-000000000010` | `@type: Radar`, scope `local`, its own four capability declarations, `index: []`, `lastScan: null` |
| scan | `urn:uuid:80000000-0000-4000-8000-000000000088` | query all → `entries` fields → exclude metadata → scalar and array branches → existing-id `member` check → `distinct` → `patch` index/lastScan → `count` |
| search | `urn:uuid:80000000-0000-4000-8000-000000000089` | case-insensitive substring on `from`, `fromType`, `predicate` and `to`, combined with `concat` and `distinct` |
| inspect | `urn:uuid:80000000-0000-4000-8000-000000000090` | `{"entity":"<id>"}` → `{entity, outgoing, incoming}` |
| describe | `urn:uuid:80000000-0000-4000-8000-000000000091` | name/type/scope/capabilities, `indexSize`, `coveredEntities`, `predicates`, `lastScan` |

All four hooks are `runtime: graphe`; the behaviours and the Radar carry
BEHAVIOUR-INTERFACE-01 declarations and the Radar declares its four capabilities using the
Capability Radar declaration shape. Bindings in m1's `graphe.bindings` grant only
`query`/`patch` on the Radar to scan (`queryTypes: ["*"]`, `patchPaths: ["/index","/lastScan"]`);
search, inspect and describe perform no entity operations.

## 3. Live m1 result (18 December 2026)

`scan` on the live 490-object space ran in **2.37 s** and indexed **123 edges** across **94
covered entities** and 9 predicates: `parent`, `practice`, `topic`, `noteRef`, `parents`,
`children`, `dependsOn`, `members`, `fxRefs`.

Examples observed:

- `describe` → `indexSize: 123`, `coveredEntities: 94`, `lastScan: 2026-12-18T19:18:56Z`;
- `search {"text":"parents"}` → 19 `parents` edges (for example
  `topics/open-multiclass → topics/open`);
- `search {"text":"no-such-edge"}` → `[]`;
- `inspect {"entity":"notes/the-end-of-cnc-49b6c5"}` → `{outgoing: [], incoming: []}`;
- sample index edges include `documents/architecture-section-07 —parent→ documents/architecture`
  and `notes/inspire-… —topic→ topics/dare`;
- the 32 title-only matches and the 458-entry Radar index produced no false edges.

The Title Radar and Capability Radar were unaffected; after the Relationship Radar was added,
Capability Radar was rescanned and now reports 11 capabilities across 4 entities.

## 4. Use with the other Radars

- Title Radar answers *what information exists* (458 titled objects).
- Capability Radar answers *what operations exist* (11 declared capabilities across 4 entities).
- Relationship Radar answers *what refers to what* (123 inferred edges across 94 entities).

For example, Relationship Radar can find which notes carry a `topic` edge to `topics/dare`,
while Title Radar searches titles and Capability Radar finds a translator. No combined Space
Radar or graph traversal was built in this experiment.

## 5. Generic Graphe expressions added, and why

| Expression | Semantics | Why required |
|---|---|---|
| `entries` | object → array of `{key, value}` in object order; non-object → `GRAPHE_TYPE` | field names are not known statically; scan must walk public object properties |
| `typeOf` | returns `null`/`boolean`/`string`/`number`/`array`/`object`; booleans are not numbers | scan must distinguish scalar and array fields (and skip objects) |
| `member` | `{"member":{"value":expr,"items":expr}}` structural JSON membership; items must be an array | a value is an edge target only if it is an existing visible entity id |
| `not` | strict boolean negation | exclude metadata fields and self-edges |

All are pure expressions with no authority or API change and existing loop-item/node/time/
value limits. Unit tests cover field enumeration, all JSON types, structural equality without
bool/number coercion, membership and negation errors.

## 6. Tests and demo

```bash
.venv/bin/python examples/relationship_radar_demo.py
.venv/bin/python -m pytest -q tests/test_relationship_radar.py   # 2 passed
.venv/bin/python -m pytest -q tests/test_graphe_unit.py          # 27 passed
.venv/bin/python -m pytest -q                                  # 168 passed
```

`tests/test_relationship_radar.py` covers scalar and array references, exclusion of metadata,
self-edges, missing and restricted targets, nested objects, search across all four fields with
deduplication, inspect outgoing/incoming, add/delete/rescan, restart persistence, Graphe-only
hooks and budget refusal. `examples/relationship_radar_demo.py` prints the same flow as JSON.

## 7. Limitations and out of scope

- Only top-level fields whose values are strings or arrays of strings are inspected; nested
  objects and arrays of objects are ignored.
- Both the source and target must be visible to the `graphe` principal; a reference to a
  hidden or missing entity is silently omitted rather than reported as a dangling edge.
- The predicate is the field name. There is no predicate vocabulary, inverse inference,
  type checking, schema validation or confidence score.
- `search` is case-insensitive substring matching over the four entry fields; `inspect`
  returns the indexed edges of one entity, not transitive paths or graph queries.
- The live scan is expensive relative to the title/capability scans (2.37 s, about 490 objects
  and several thousand field entries); it needs the raised m1 limits (`maxNodes 200000`,
  `maxBindings 100000`, `maxLoopItems 20000`, `timeoutSeconds 30`). Nested-field traversal,
  stored relationship declarations and a combined Space Radar are future work.
