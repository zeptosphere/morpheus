# OBSERVATION-01 — Entity observation and statistics layer

**18 December 2026 · implementation report · `docs/SPEC.md` remains SPEC-5**

Morpheus now has a configurable observation layer that records the existence, activity,
interactions and evolution of persistent entities. Statistics live beside the entity store,
keyed by canonical entity identity; entity documents, versions, semantic timestamps and hooks
are untouched. Morpheus collects observations and does not interpret their significance.

Observation is **disabled by default** (`observation.enabled = false`); a server that does not
configure it behaves exactly as before.

## 1. Configuration

```json
{
  "observation": {
    "enabled": true,
    "requireActor": false,
    "collect": {
      "lifecycle": true, "interactions": true, "actors": true,
      "evolution": true, "behaviours": true, "activity": true
    },
    "sources": {
      "api": true, "graphe": true, "legacyHooks": true, "sym": true, "internal": false
    },
    "scope": {"includeTypes": [], "excludeTypes": [], "excludeEntities": []},
    "retention": {"dailyAggregatesDays": 365, "maxActorsPerEntity": 1000},
    "storage": {"backend": "auto", "flushIntervalSeconds": 5}
  }
}
```

`config.example.json` carries this block with `enabled: false`. Unknown keys, wrong types and
out-of-range values raise `ObservationConfigError` at startup. Semantics:

- `enabled` is the master switch. Disabled mode creates or updates **no** statistics files,
  skips structural comparison, and does not enforce `requireActor`; existing records remain
  retrievable and re-enabling resumes without reconstructing the disabled period.
- `requireActor` requires a valid `X-Actor` on external API requests (outside `/login`,
  `/health`, static files and the SYM peer endpoint); missing or invalid returns
  `400 OBSERVATION_ACTOR_REQUIRED`. Invalid values when not required are recorded as unknown.
- `collect` enables categories independently. `scope.includeTypes` empty means all types;
  `excludeTypes` and `excludeEntities` take precedence; an entity outside scope is not recorded.
- `sources` selects operation origins; `internal` is false by default and covers Graphe
  behaviour-resolution reads and internal/event maintenance hooks invoked without a request
  context.
- `retention.dailyAggregatesDays` bounds daily activity buckets; lifetime counters remain
  independent. `maxActorsPerEntity` bounds actor records; excess is aggregated in
  `actorsOverflow` so overall counters are never lost. `0` is allowed and puts all actors into
  the overflow counter.
- `storage.backend` `auto` uses file statistics (`<storage_path>/statistics/`) beside file
  storage or a Mongo collection (`entity_statistics`) beside Mongo storage; `file`/`mongo`
  select explicitly. `flushIntervalSeconds` `0` writes every update immediately; a positive
  value buffers updates in memory and flushes every interval (daemon thread when
  `start_background` is true). Unflushed observations can be lost on an unexpected shutdown;
  this is reported as a limitation in the statistics response and documented here.

## 2. Pipeline integration and actor attribution

Observation is attached to the governed operation boundaries, once per operation — not at
every internal stage:

| Origin | Source | Actor | Attribution |
|---|---|---|---|
| External API | `api` | valid `X-Actor` header, bounded to 256 printable characters | `declared` |
| External API without actor | `api` | `null` (stored under `unknown`) | `unknown` |
| Graphe behaviour | `graphe` | executing subject entity id, set by Morpheus | `runtime-established` |
| Legacy hook | `legacyHooks` | executing subject entity id | `runtime-established` |
| SYM inbound/outbound | `sym` | known authenticated peer principal | `runtime-established` |
| Internal maintenance | `internal` | `internal` | `runtime-established` |

`OpContext` keeps the existing ACL actor unchanged and adds separate observation fields
(`observation_actor`, `actor_attribution`, `source`). Actor attribution therefore remains
informational and never confers authority or changes access decisions.

Operations observed: read (GET object, full operator GET), update (PUT existing, PATCH,
including successful no-ops and failed attempts), create (PUT new, Graphe create), delete,
hook invocation (once, inside `HookEngine`, including failures and unresolved hooks), query
(Graphe query and named `GET /objects` when the actor is a known entity), event delivery
through the existing event engine, and SYM federated interactions (direction + trace id).
Graphe internal resolution reads are marked `internal` so they are excluded by default.
Legacy hooks' `load`/`save`/`delete` helpers are wrapped during hook execution so the
operations they perform are observed without double-counting the outer invocation.

## 3. Statistics structure

Records are keyed by canonical `@id` in an independent store. Each record contains:

- **`lifecycle`** — `createdAt` (creation timestamp for entities created under observation, or
  the creation timestamp taken from a version-1 entity document; `null` with a limitation when a
  previously modified entity's original creation date is unavailable),
  `observationStartedAt`, `firstAccessedAt`, `lastAccessedAt`, `lastChangedAt`, `lastActiveAt`.
  Historical activity before observation is never inferred.
- **`interactions`** — `incoming` and `outgoing` counters per operation (`read`, `update`,
  `query`, `invoke`, `event`, `create`, `delete`), each `{success, failed}`. Query is outgoing
  only; its results are **not** counted as reads.
- **`actors`** — per actor/counterpart keyed by identity (or `unknown`): `identity`,
  `attribution`, `firstInteractionAt`, `lastInteractionAt`, `incoming`, `outgoing`, plus
  `failedIncoming`/`failedOutgoing` when failures occur. Direction is preserved for a weighted
  interaction graph. On the target, incoming operations record the actor; on the actor entity,
  outgoing operations record the counterpart target. `actorsOverflow` aggregates operations
  beyond `maxActorsPerEntity`.
- **`evolution`** — deterministic comparison of committed public states excluding
  system-managed metadata (`@id`, `@context`, `version`, `lastModified`, `_stats`, `_private`):
  `contentChanges` (actual semantic changes; no-op updates are not content changes),
  `structureChanges` (1 per committed update whose property shape changed),
  `propertiesAdded`, `propertiesRemoved` (object property paths, RFC 6901 style),
  `propertyTypesChanged`, `referencesAdded`/`referencesRemoved` (reusing Morpheus's
  `is_entity_reference` syntactic rule, excluding the root `@id`), `hooksAdded`,
  `hooksRemoved`, `hooksChanged` (hook bindings inspected internally; protected hook contents
  are never exposed).
- **`behaviours`** — per hook on the subject: `invocations`, `successful`, `failed`,
  `firstInvocationAt`, `lastInvocationAt`, `totalDurationMs`, `runtime`, `actors` (calling
  actor statistics), and `behaviours` keyed by behaviour entity id (or `legacy`) with
  `revision`, counts and duration. Graphe behaviour entities also receive `behaviours.$usage`
  with total counts, per-revision counts and bounded per-subject usage (`subjectsOverflow`
  beyond the actor limit), so reuse across subjects is visible.
- **`activity`** — daily UTC buckets (`YYYY-MM-DD`) with `interactions` (same
  `{success, failed}` shape), `behaviours` per hook counts/duration and `evolution` counters.
  Lifetime counters are independent of bucket retention.
- **`federation`** — inbound/outbound counters per operation, `lastTraceId`, `lastDirection`,
  `lastAt` and a bounded `recentTraces` list (last 10 trace metadata entries, no content), for
  SYM interactions. Inbound observations also count as ordinary incoming operations on the
  local target under source `sym`.

## 4. Storage, retrieval and governance

- **Storage** — `app/observation/store.py`. File backend writes one JSON file per entity with
  unique temporary files, fsync and atomic replace, under `<storage_path>/statistics/`;
  Mongo backend uses a separate `entity_statistics` collection on the existing database.
  Entity storage is never written by the observation layer. Lazy record creation; records of
  deleted entities are preserved and retrieval reports `entityPresent: false` without implying
  the entity still exists. Atomic counter updates are serialised by the engine lock.
- **Retrieval** — `GET /objects/{id}/stats`, governed by the same credential as a write
  (`@writes`, API key or owner session). Response: `@id`, `observed`, `entityPresent`,
  `observation` (`enabled`, `status`, period `startedAt`/`lastObservedAt`, diagnostics),
  `categories`, `limitations`, `truncated`, and `_stats` with the collected categories.
  An existing entity without records returns `200` with `observed: false` and an explicit
  unobserved message stating this does not imply no historical interactions; neither entity
  nor record returns `404` with explicit unobserved observation. Retrieval never observes
  itself and never creates a record.
- **Explicit statistics access** — ordinary read access (public GET) does not grant access to
  statistics. In addition to the write credential, an entity may declare
  `_private.acl.stats: ["…"]`; when present, only listed actors (or the owner session) may read
  its statistics; others receive `403 OBSERVATION_FORBIDDEN`. Actor declarations are never
  used for this decision.
- **Privacy** — no request or response content, hook parameter values, credentials, tokens or
  private property values are recorded; hook implementation contents are never exposed.
- **Failure handling** — observation calls are wrapped: persistence or processing failures are
  logged, counted in diagnostics and reported in limitations, and never invalidate the
  entity operation. Successful operations remain valid even if the statistics write fails.
- **No hooks triggered** — statistics writes use the separate store and never call entity
  save/hooks; statistics retrieval triggers nothing.
- **Performance** — observation avoids traversing entities on reads; structural comparison
  runs only on committed updates when evolution/lifecycle collection is enabled. See §7 for
  measured overhead.

## 5. Files changed

- `app/observation/{config,store,engine}.py` — new observation layer.
- `app/config.py` — `observation` config block.
- `app/sym/context.py` — observation fields on `OpContext` (`source`, `actor_attribution`,
  `observation_actor`); existing ACL `actor` untouched.
- `app/api.py` — engine wiring, request actor handling, `requireActor`, observation at the
  governed operation boundaries, `GET /objects/{id}/stats`, SYM inbound federation recording,
  events request context.
- `app/hooks/engine.py` — once-per-invocation recording, legacy helper wrappers, actor
  attribution.
- `app/graphe/runtime.py` — Graphe source/actor attribution; internal resolution reads.
- `app/events/engine.py`, `app/events/api.py` — event delivery observation.
- `app/sym/dispatcher.py` — outbound federation observation.
- `config.example.json`, `tests/test_observation.py`, `examples/observation_benchmark.py`.

## 6. Acceptance tests

`tests/test_observation.py` (6 tests) covers:

1. Lifecycle counters, declared/unknown actors, read/update/create/delete interactions,
   content-only vs structural evolution, no-op updates, property add/remove/type change,
   reference add/remove, hook add/change/remove, protected hook contents absent, versions
   unaffected, statistics retrieval not observed and not triggering hooks.
2. Legacy hook utilisation and failures, runtime-established legacy actor attribution,
   shared Graphe behaviour across two subjects with behaviour-entity `$usage`, Graphe patch
   attribution.
3. Scope (`includeTypes`, `excludeTypes`, `excludeEntities` with exclusions taking precedence),
   category exclusions, source exclusion (`legacyHooks: false`), actor limit and overflow,
   statistics ACL vs ordinary read access, deleted-entity preservation, 404 unobserved state,
   retention pruning, invalid config rejection.
4. Disabled mode (no statistics directory, unobserved state, preserved statistics, no
   reconstruction on re-enable), `requireActor`, invalid actor values, buffered write loss and
   explicit flush, persistence across restart.
5. No entity hooks triggered by statistics retrieval/writes; entity version unaffected.
6. Graphe query as outgoing query without counting result reads; recognised event delivery;
   SYM inbound/outbound federation counters and matching trace id across two real servers.

Existing tests all continue to pass: **182 passed** (`176` prior + 6 observation tests).

## 7. Performance measurement

`examples/observation_benchmark.py --iterations 200` on this machine (in-process Flask test
client, file storage, includes storage I/O):

| Mode | Read avg ms | Update avg ms |
|---|---|---|
| Observation disabled | 0.1625 | 4.9573 |
| Enabled, immediate (`flushIntervalSeconds: 0`) | 3.2543 | 7.8202 |
| Enabled, buffered (`flushIntervalSeconds: 5`) | 0.1777 | 5.1985 |

Buffered mode (default) adds about **9%** to reads and **5%** to updates in this benchmark;
immediate persistence adds ~20× to reads because each observed read fsyncs a per-entity
statistics file, and ~1.6× to updates. Default buffered persistence is recommended; the
buffered loss window is documented.

## 8. Limitations and observations

- Statistics are an observational record, not a complete event journal; no raw event log is
  kept and there is no retrospective reconstruction of activity before observation began.
- `createdAt` for an entity modified before observation began cannot be recovered from the
  entity document (which stores only `lastModified`); it is reported as `null` with a
  limitation.
- `structureChanges` counts 1 per committed update whose property shape changed;
  `propertiesAdded`/`Removed`/`propertyTypesChanged` count individual property paths.
- Queries are recorded as outgoing on an identified querying entity (Graphe subject or a named
  local-entity actor on `GET /objects`); anonymous queries and queries by non-entity actors have
  no entity record and returned entities are not charged as reads.
- Failed create validation attempts and requests that fail before reaching a target entity are
  not recorded; failed reads/writes/invocations that reach an entity (including access
  refusals) are recorded with `failed` counters.
- Legacy hooks are observable where they use the provided `load`/`save`/`delete` callables;
  JavaScript `updatedObject` saves go through the same wrapper. Hooks invoked internally with
  no request context are source `internal` and are off by default.
- Known Radar scanning appears as ordinary `behaviours.scan` utilisation on Radar entities;
  operators who want it excluded from relevance observations can exclude those entities via
  `scope.excludeEntities` or restrict types. Internal maintenance is separately selectable
  through `sources.internal`.
- `federation.recentTraces` is a bounded diagnostic list (10 entries), not a complete trace
  store; full trace correlation remains in the SYM logs and the `traceId` carried on
  observations/responses.
- With `observation.enabled: false`, `GET /objects/{id}/stats` remains governed and returns the
  preserved statistics with a limitation that collection is currently disabled.

## 9. Live state (m1)

Deployed to m1/m2/m3 with the shared application code on 18 December 2026. m1 was enabled
explicitly with `observation.enabled: true` and the other defaults (`requireActor: false`,
buffered 5 s, daily aggregates 365 days, maxActorsPerEntity 1000); m2 and m3 remain disabled
by default. Config backup: `/srv/morpheus/m1/backups/config-20261218-observation.json`; app
backup: `/srv/morpheus/m1/backups/app-20261218-observation.tar.gz`. Statistics are stored
separately under `/srv/morpheus/m1/data/statistics/`.

Live verification: existing Note `notes/the-end-of-cnc-49b6c5` was read with
`X-Actor: urn:actor:oxy-live-check`; `GET /objects/{id}/stats` returned `observed: true`,
`interactions.incoming.read = {"success": 1, "failed": 0}`, `actors` containing the declared
actor, lifecycle `createdAt` from the pre-observation version-1 document and
`observationStartedAt` from the read, and the entity version remained 1.

## 10. First-party application actor identities

The first-party browser apps now declare their own application identity on API calls via
`X-Actor`, so their operations become attributed actor records rather than `unknown`:

| Application | `X-Actor` |
|---|---|
| Notes (`notes`) | `apps/notes` (Application entity) |
| Map (`map`) | `apps/map` (Application entity) |
| Activities / Nearby | `apps/nearby` (Application entity) |
| Inspire | `apps/inspire` (Application entity) |
| Library | `apps/library` (Application entity) |
| Portfolio | `apps/portfolio` (Application entity) |
| Laws of Life | `apps/laws` (Application entity) |
| Radar Explorer | `apps/radar-explorer` (Application entity) |
| Iris | `urn:app:iris` (no Application entity) |
| Shell | `urn:app:shell` |
| Edit | `urn:app:edit` |
| Dashboard | `urn:app:dashboard` |
| AC dashboard | `urn:app:ac-dashboard` |
| Proteus | `urn:app:proteus` |
| Fieldbook | `urn:app:fieldbook` |

Apps with an Application entity in the space use that entity's canonical identity
(`apps/…`), so the application is itself a persistent observed entity: a portfolio
collection read is recorded as `interactions.outgoing.query` on `apps/portfolio`. Applications
without an entity use `urn:app:<name>` (declared, informational). A collection query does not
charge the returned objects as reads; to observe access to a specific object as a read, a
client must fetch that object explicitly.

The identity is a declared application actor, not a user identity and not an authority claim;
ACL behaviour is unchanged. Legacy clients that omit the header still produce
`actors.unknown` until updated. `observation.requireActor` remains false on m1 while older
clients exist; it can be enabled once every client sends the header.

## 11. Aggregate overview endpoint and Entity space dashboard

`GET /observation/overview` (same credential as writes, owner session or API key) returns a
read-only aggregate for dashboards; it does not observe itself and never modifies statistics.
The aggregation lives in `app/observation/overview.py` and uses `StatisticsStore.records()` /
`ObservationEngine.all_records()` so buffered updates are included.

The payload contains:

- `totals` — objects, compact UTF-8 JSON bytes (mean/median), observed vs unobserved objects,
  statistics records, orphan statistics records, total interactions and X-Actor call totals;
- `byType` — per `@type`: count, bytes, average bytes, observed count, interaction totals,
  distinct actor count and last active time;
- `size` — bucket counts and bytes (`<1 KB` through `>=1 MB`), min/median/mean/max, and the 15
  largest objects (size is the compact UTF-8 JSON document length, `json.dumps(..., ensure_ascii=False, separators=(",", ":"))`);
- `stats` — aggregated interactions, evolution counters, last 45 days of activity, hook
  behaviour totals and federation counters;
- `actors` — one row per X-Actor identity (including `unknown`): `calling` (operations made
  under the identity, i.e. it called objects), `beingCalled` (operations addressed to the
  identity, i.e. objects called it), operation breakdowns, distinct object counts, callers and
  callees, attribution and first/last interaction;
- `observedObjects` — one row per object with statistics: incoming/outgoing interactions,
  `callers` / `callees` X-Actor entries and activity timestamps.

The **Radar Explorer** app (`https://m1.zeptosphere.org/radars/`) now opens on an
**Entity space** tab that renders this payload using the same style as the Radar tabs:
summary cards, objects by type, size distribution and largest objects, observation summary,
activity by day, the calling/being-called X-Actor table, and a filterable observed-objects
table showing each object's callers and callees. Deployment: backend `app/observation/` +
`/observation/overview` on m1; static files updated under `/srv/morpheus/m1/mounts/radars/`.

