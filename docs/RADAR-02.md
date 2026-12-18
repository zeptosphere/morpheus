# RADAR-02 — Relationship Radar

**18 December 2026 · implementation report · `docs/SPEC.md` remains SPEC-5**

RADAR-02 implements an active entity that discovers and indexes references between entities in
an authorised local entity space, makes unidirectional references navigable in both directions,
and exposes unresolved references without treating them as proof of nonexistence. All behaviour
is Graphe; the source entities remain authoritative and are never modified by discovery.

## 1. Entity

Live m1 entity:

```json
{
  "@id": "urn:uuid:80000000-0000-4000-8000-000000000010",
  "@type": "Radar",
  "name": "Relationship Radar",
  "description": "Discovers and indexes relationships between entities.",
  "scope": "local",
  "capabilities": ["incomingRelationships", "outgoingRelationships", "unresolvedRelationships"],
  "lastScan": "2026-12-18T19:23:51Z",
  "statistics": {"entitiesScanned": 508, "relationshipsFound": 1593, "unresolvedRelationships": 90},
  "index": [{"source": "…", "target": "…", "path": "/…", "resolved": true}]
}
```

The index is derived knowledge, not an independent relationship entity. Five independent
behaviour entities (each with a BEHAVIOUR-INTERFACE-01 `description` and `interface`) back the
hooks:

| Hook | Behaviour | Version on m1 | Role |
|---|---|---|---|
| `scan` | `urn:uuid:80000000-0000-4000-8000-000000000088` | 3 | rebuild index, statistics and lastScan in one governed patch; return statistics |
| `incoming` | `urn:uuid:80000000-0000-4000-8000-000000000089` | 2 | `{"entity": "<id>"}` → entries with `target == entity` |
| `outgoing` | `urn:uuid:80000000-0000-4000-8000-000000000090` | 2 | `{"entity": "<id>"}` → entries with `source == entity` |
| `unresolved` | `urn:uuid:80000000-0000-4000-8000-000000000091` | 2 | entries with `resolved == false` |
| `describe` | `urn:uuid:80000000-0000-4000-8000-000000000092` | 1 | name, capabilities, scope, lastScan, statistics |

Only `scan` is authorised by its binding to `query` and `patch` (`queryTypes: ["*"]`, target the
Radar, `patchPaths: ["/index","/statistics","/lastScan"]`); the other four do no entity
operations. All hooks are `runtime: graphe`; no JavaScript/Python hooks are used.

## 2. Scan procedure

1. `query({})` returns the public projections visible to the `graphe` principal; entities whose
   `@id` equals the executing Radar's own `self/@id` are excluded so its derived index never
   becomes a source of further relationships.
2. Collect entities' `@id` values as `identities`.
3. `flatMap` over entities and `walk` each public projection into scalar leaves with RFC 6901
   paths; nested objects and arrays are traversed in insertion/index order. Metadata paths
   `/@id`, `/@context`, `/slug`, `/route` and `/source` are excluded.
4. Keep leaves whose value passes `isReference` (syntactic canonical reference test).
5. Map each reference to `{source, target, path, resolved}`; `resolved` is true iff `target` is
   in `identities` (via array `member`; `any` provides the equivalent predicate and is unit
   tested).
6. Count entities, entries and unresolved entries; replace `/index`, `/statistics` and
   `/lastScan` in a single governed `patch`; return the statistics object.

Because the patch is the last step, a failed or incomplete scan leaves the previous completed
index, statistics and timestamp untouched. A public field pointing to a restricted or missing
target can produce `resolved: false`; a reference inside `_private` is not traversed because
only public projections are walked. The Relationship Radar itself is never scanned, and a
second scan does not grow the index.

## 3. New generic Graphe expressions

| Expression | Semantics | Why required |
|---|---|---|
| `walk` | recursive scalar leaves `{path, value}` with valid RFC 6901 escaping; deterministic object/array order; `null` included; scalar root path `""`; no reference following; depth/loop/value budgets | arbitrary nested public structures need all scalar locations |
| `isReference` | returns true only for strings matching a colon-qualified `urn:` identifier or a Morpheus slug path (at least one `/`); non-strings and URLs are false; syntactic, never resolves | identify canonical reference syntax without retrieval |
| `any` | short-circuiting collection predicate with child lexical scope; strict boolean `where`; empty → false; budgets apply | generic existence predicate used in the resolution logic and tested with `walk`/`isReference` |

`flatMap` (from CAPABILITY-RADAR-01) and `not` (from RELATIONSHIP-RADAR-01) were reused.
`entries`, `typeOf`, `member` and `concat`/`distinct` remain generic expressions from the
earlier experiments. No Radar-specific primitive was introduced.

`isReference` mirrors Morpheus identity conventions: URN identifiers with colon-qualified
segments (`urn:uuid:…`, `urn:example:…`) and slug paths using the lower-case segment rule;
it rejects plain words, URLs (`://`), malformed paths and non-strings. Recognition is purely
syntactic.

## 4. Live m1 result (18 December 2026)

The live space contains real objects, the other Radars, and eight `radar-demo/…` sample objects
(Topic, Notes, Translator, Text tools, Travel planner, Trip, old map) created for the Radar
Explorer application. `scan` indexed:

- **508 entities scanned**
- **1,593 relationships found**
- **90 unresolved relationships**
- elapsed **1.98 s**; `lastScan: 2026-12-18T19:23:51Z`

The high count includes references stored in other Radars' public indices and in public
behaviour descriptions/instructions; the sample objects alone contribute 11 edges, for
example:

- `outgoing {"entity":"radar-demo/trip"}` → 5 entries:
  `/destination/topic → radar-demo/topic-sri-lanka`, `/notes/0 → radar-demo/notes-sri-lanka`,
  `/services/0/entity → radar-demo/translator`,
  `/services/1/entity → radar-demo/travel-planner`,
  `/backupTranslator → urn:uuid:99999999-…` (`resolved:false`);
- `incoming {"entity":"radar-demo/notes-sri-lanka"}` → 2 entries: `/notes/0` from
  `radar-demo/trip` and `/index/296/entity` from the Title Radar;
- `unresolved` → 90 entries including the sample Trip's unresolved backup translator.

## 5. Acceptance coverage

`tests/test_radar02.py` (2 tests, 48 assertions/checks including the complete expected edge
set) and `examples/radar02_demo.py` cover:

- direct reference; nested reference (`/billing/payer`); array references
  (`/items/0/supplier`, `/items/1/supplier`); multiple references to the same target preserved;
- incoming/outgoing in both directions; circular Shipment ↔ Partner references both indexed
  without recursion; unresolved target indexed with `resolved:false`;
- private reference in `_private` and restricted entity not indexed; root `/@id`, `/@context`
  and `/slug` excluded; non-references (URL, `urn:bad`, plain strings) excluded;
- modified/removed reference corrected on rescan; deleted entity's edges disappear; failed scan
  with a low budget retains the previous completed index, statistics and timestamp; restart
  persists index/statistics; read-only hooks do not change Radar or indexed entity versions;
- Radar ACL test: with an ACL granting `owner`/`graphe`, another actor is refused read and hook
  invocation of the old index;
- `scan` twice does not ingest the Relationship Radar's own index; no entry has the Radar as
  source.

Full suite: **173 passed** (30 Graphe unit, 29 `test_graphe`, 4 Title Radar, 2 Capability Radar,
2 RELATIONSHIP-RADAR-01, 2 RADAR-02).

## 6. Limitations and observations

- Local entity space only; manual full-index scan; direct references only; no graph traversal,
  no relationship classification beyond source paths, no dedicated database.
- `walk` treats strings as leaves and never follows references; scanning very large bodies/
  indices is the reason live m1 needs high Graphe limits (`maxNodes 500000`, `maxBindings
  300000`, `maxLoopItems 100000`, `timeoutSeconds 60`, 32 MiB value caps). The scan took ~2 s.
- `scan` excludes the Radar itself as required. Other Radars' public indices are ordinary
  public properties and therefore appear as reference sources (e.g. Title Radar's
  `/index/N/entity` edges); this is derived-knowledge hygiene to consider in a future revision
  if those indices should be excluded too.
- Metadata exclusion `/@context`, `/slug`, `/route`, `/source` goes beyond the literal root
  `@id` exclusion in §4.1 to avoid treating identity/context metadata as relationships; this is
  documented as an implementation choice.
- Target resolution uses `member` for budget efficiency; `any` is implemented, unit-tested and
  available as the generic predicate. Target existence does not imply accessibility beyond the
  scan scope: `resolved:true` means discovered in the authorised scan collection only.
- If scope/ACL changes, access to the Radar's old index is governed by the Radar object's ACL
  (as tested); m1 is a single-owner login-gated deployment with no per-object ACL. A
  multi-principal deployment should set Radar read/write ACLs and rescan after scope changes.
- `isReference` is syntactic: it may recognise strings that look like ids but are not intended
  as relationships, and it does not resolve aliases or remote references.

## 7. Deliverables

- Relationship Radar entity `…0010` and five behaviour entities `…0088`–`…0092`.
- Generic expressions `walk`, `isReference`, `any` (plus existing `flatMap`, `not`, `member`).
- Unit tests `tests/test_graphe_unit.py` (30 tests), acceptance tests `tests/test_radar02.py`.
- Reproducible demo `examples/radar02_demo.py` with unrelated entity types.
- Sample objects for the Radar Explorer app (`~/Dropbox/zeptosphere/radar-explorer/sample-objects.json`,
  live as `radar-demo/…`).
