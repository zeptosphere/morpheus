# GRAPHE-01 — Executable behaviour in entity space: implementation report
> **Superseded — 20 December 2026.** Graphe is discontinued and was never served as a product.
> The code in `app/graphe/` is retained only for the RADAR and BEHAVIOUR-INTERFACE experiments
> that still import it; do not enable it or build on it in new work. This report is kept as the
> historical record.


**18 December 2026 · experimental laboratory · stable contract unchanged (SPEC-5)**

This report records the GRAPHE-01 experiment: a behaviour is an ordinary persistent entity
carrying structured JSON instructions, and Morpheus interprets it through the ordinary hook
path using the governed operations already shared by client, hook and SYM. It is a laboratory
for discovering Graphe, not a language specification or a production deployment.

## 1. Baseline and working method

- **Baseline inspected before coding:** the SYM-01 review follow-up on `zs1` branch `sym-01`,
  commit `b82a4c0` (same Morpheus tree as public `zeptosphere/morpheus` branch `sym-01`
  `6aa539e`), reconciled to upstream `main` `f0c93e31` (SPEC-5 + erratum E01). Baseline suite:
  **104 passed** (78 upstream baseline + 14 PATCH + 9 SYM unit + 3 two-server integration).
- **Dirty state at start:** only two unrelated files under `examples/apps/notes/`
  (`app.js`, `index.html`) were modified in the working tree before this work; they were left
  untouched and are not part of the Graphe change.
- **Branch:** `graphe-01`, cut from `sym-01`. Disposable data stores only; no production server,
  no stable SPEC change, no deployment.
- **Final suite:** **176 passed** — 104 baseline + 31 Graphe unit (`tests/test_graphe_unit.py`)
  + 29 Graphe integration (`tests/test_graphe.py`) + 4 RADAR-01 acceptance tests (`tests/test_radar.py`, including two
  behaviour-interface tests) + 2 CAPABILITY-RADAR-01 tests (`tests/test_capability_radar.py`) + 2 RELATIONSHIP-RADAR-01 tests (`tests/test_relationship_radar.py`) + 2 RADAR-02 tests (`tests/test_radar02.py`) + 2 RADAR-03 tests (`tests/test_radar03.py`), including the two-server script, the `query`/`map`/`filter`/`contains`/
  `count`/`now` extensions and the operator reapproval endpoint (originally 148 at the first
  report; see CH-008–CH-011).

## 2. What is in the repository

New experimental package `app/graphe/`:

| File | Role |
|---|---|
| `errors.py` | `GrapheError` with safe structured codes, status map and effect propagation; `GrapheConfigError`; `operation_error()` mapping |
| `grammar.py` | native JSON grammar validator (static over the whole tree), RFC 6901 pointers, safe numeric/JSON checks, behaviour payload validation, limits |
| `policy.py` | operator binding allowlist and operation/target/hook/patch-path/create-payload policy |
| `evaluator.py` | bounded evaluator, lexical scopes, budget, expression/statement semantics, missing-value distinction |
| `runtime.py` | hook entry, behaviour resolution through the governed read path, revision pin, future verification stage, shared local budget, logging, operation delegation |

Changed:

- `app/hooks/engine.py` — additive descriptor `runtime: "graphe"`; Graphe branch in
  `execute_hook`; static compile check skips/validates Graphe descriptors; legacy Python/JS hooks
  unchanged.
- `app/sym/dispatcher.py` — additive **local-only** `dispatch_create(payload, policy, ctx)`; not
  a SYM wire operation and no route/authority selection.
- `app/api.py` — `GrapheRuntime` wiring, `_local_create` governed local creation, Graphe error
  envelope/trace/location in `_local_invoke`; stable PUT/GET/PATCH/DELETE semantics unchanged.
- `app/config.py` — `graphe: dict = {}`, independent of `sym.enabled`.
- `tests/graphe_support.py`, `tests/test_graphe_unit.py`, `tests/test_graphe.py` — fixtures and
  G01–G14 coverage; `tests/sym_support.py` gained optional `extra_alpha`/`extra_beta` config for
  the two-server helper.
- `examples/graphe_two_server.py` — repeatable single-command local/remote trials L and R.
- `docs/GRAPHE-01.md` (this page), `docs/CHANGELOG.md` CH-007, `README.md` documentation link.

## 3. Behaviour as an ordinary entity

A behaviour is a normal Morpheus object with a public `graphe` payload:

```json
{
  "@context": "urn:example:graphe:1",
  "@type": "Behaviour",
  "@id": "urn:uuid:9a9a9a9a-9a9a-49a9-89a9-9a9a9a9a9a9a",
  "name": "Forward flight delay",
  "graphe": {
    "language": "graphe/0.1",
    "instructions": [
      {"invoke": {
        "target": {"ref": {"root": "self", "path": "/packaging"}},
        "hook": "receiveDelay",
        "params": {"object": {"minutes": {"ref": {"root": "event", "path": "/minutes"}}}}},
       "as": "result"},
      {"return": {"ref": {"root": "vars", "path": "/result"}}}
    ]
  },
  "_private": {"acl": {"read": ["owner", "graphe"], "write": ["owner", "graphe"]}}
}
```

The subject keeps an ordinary hook entry in its existing hook location, additively mapped to the
concrete persisted shape:

```json
"_private": {
  "acl": {"read": ["owner", "graphe"], "write": ["owner", "graphe"]},
  "hooks": {
    "flightDelay": {
      "runtime": "graphe",
      "behaviour": "urn:uuid:9a9a9a9a-9a9a-49a9-89a9-9a9a9a9a9a9a",
      "revision": 1
    }
  }
}
```

- The behaviour keeps its own identity, ACL, `_private`, version and lifecycle; the descriptor's
  revision must equal the behaviour's actual `version` and the binding's approved revision.
  Morpheus has no historical revision store here, so a mismatch **fails** instead of executing the
  latest revision (G03/G14). Explicit reapproval means updating descriptor **and** operator
  binding revision.
- Multiple subjects may reference the same behaviour; changing a subject does not alter the
  behaviour or another subject (G02). Neither the subject nor results embed the behaviour's
  `graphe` payload or `_private` merely because of the reference.
- A behaviour read permission is not permission to execute it: execution requires an
  operator-managed binding entry naming subject, hook, behaviour id, exact revision and the
  restricted execution principal. Without it the error is `GRAPHE_FORBIDDEN`.

## 4. Actual syntax (native JSON, `graphe/0.1`)

No textual syntax, parser or compiler exists. A payload is
`{"language": "graphe/0.1", "instructions": [statement, ...]}`. Static validation runs over the
whole tree — including unchosen branches — before any instruction executes.

Statements (exactly one operator each, optional `as` where shown):

| Statement | Form | Meaning |
|---|---|---|
| let | `{"let": {"name": "x", "value": expr}}` | immutable lexical binding; no shadowing/reassignment |
| if | `{"if": expr, "then": [stmt...], "else": [stmt...]?}` | strict boolean condition; selected branch in a child scope |
| forEach | `{"forEach": {"items": expr, "as": "item", "do": [stmt...]}}` | array iteration in order, child scope per iteration, max 100 items per loop |
| patch | `{"patch": {"target": expr, "document": expr}, "as": "r"?}` | governed SPEC-6 draft 3 JSON Patch |
| invoke | `{"invoke": {"target": expr, "hook": "name", "params": expr}, "as": "r"?}` | governed explicit hook invocation |
| create | `{"create": {"object": expr}, "as": "r"?}` | governed local-only creation |
| return | `{"return": expr}` | terminate the whole invocation with a JSON result |

Expressions:

- JSON strings, booleans, finite numbers, null are literals; unsafe integers (`|n| > 2^53−1`),
  NaN and infinity are rejected. `{"literal": JSON}` quotes any JSON value.
- `{"object": {key: expr, ...}}`, `{"array": [expr, ...]}` are value constructors.
- `{"ref": {"root": "self|caller|event|vars", "path": "/pointer"}}` selects via RFC 6901;
  `self` is the subject's public projection captured at invocation (never `_private`), `event` is
  the invocation params, `caller` is `{"principal": ..., "inbound": ...}` (server-attested,
  minimal; no X-Actor claim), `vars` is the current lexical bindings, and `binding` exposes the
executing behaviour's own binding allowlist (principal, operations, targets, hooks, queryTypes,
revision) read-only. The `binding` root was added for RADAR-03 so a coordinating behaviour can
filter dynamically discovered targets without bypassing policy enforcement.
- `{"get": {"target": expr, "path": pointer?}}` governed public GET with optional pointer
  selection; a missing pointer yields the missing sentinel, distinct from JSON `null`.
- `{"query": {"type": "Note"}}` local collection discovery — the thirteenth primitive, added
  after the first experiment when the Notes application's `GET /objects?type=Note` could not be
  expressed. It uses Morpheus's existing collection retrieval and visibility rules, returns an
  array of authorized public entity projections, and is **local-only**: it never forwards
  across SYM or consults `sym.routes`. The type is a simple literal string; `type` is optional
  since 18 December 2026 (RADAR-01 all-objects refinement): `{"query": {}}` returns every
  locally stored entity type. No other conditions are supported yet. The binding must allow
  operation `query` and name the type — or `"*"` for all types — in `queryTypes`; results are
  capped by `maxQueryResults`. Since RADAR-03 the `type` value may also be an expression
  evaluating to a string (for example Type Radar's `typeSearch`); `check_query` checks the
  resolved type at execution time.
- `{"map": {"items": expr, "as": "name", "value": expr}}` collection transformation — the
  fourteenth primitive. `items` must evaluate to an array; `as` binds a temporary immutable
  variable for each element in a child lexical scope and `value` is evaluated once per element.
  The result is a new array preserving input order, cardinality, duplicates and JSON `null`
  values; an empty input returns `[]`. `map` is an expression (usable inside `return`, `let`,
  object/array constructors and nested maps), never a statement and never a side effect. A
  non-array input raises `GRAPHE_TYPE`; a missing projected value raises `GRAPHE_MISSING` and is
  never silently omitted or converted to null. Existing lexical no-shadowing, loop-item, node,
  time and value-size limits apply. It is not implemented with language-visible accumulators.
- `{"filter": {"items": expr, "as": "name", "where": expr}}` collection selection — the
  fifteenth primitive: `items` must be an array; `as` binds an immutable child-scope variable per
  element; `where` must evaluate to a strict boolean (otherwise `GRAPHE_TYPE`); original elements
  whose predicate is true are returned in order, preserving duplicates; empty/no-match → `[]`;
  side-effect free; `as` is not visible outside and may not shadow. Added for RADAR-01.
- `{"contains": {"text": expr, "value": expr, "ignoreCase": bool?}}` string containment — the
  sixteenth primitive. `text` and `value` must evaluate to strings (no implicit conversion;
  otherwise `GRAPHE_TYPE`); optional `ignoreCase` is a boolean literal defaulting to `false`
  and uses Unicode-aware `casefold()` matching; returns a boolean; no regular expressions.
  Added for RADAR-01.
- `{"count": expr}` array cardinality — the seventeenth primitive: expression must evaluate to
  an array; returns a non-negative integer (empty → 0); non-array → `GRAPHE_TYPE`. Added for
  RADAR-01.
- `{"now": {}}` invocation timestamp — the eighteenth primitive: takes an empty object and
  returns the runtime-supplied UTC ISO 8601 timestamp (for example `2026-12-18T17:05:23Z`);
  every `now` in one invocation returns the same invocation-start value, never a caller value.
  Added for RADAR-01.
- `{"flatMap": {"items": expr, "as": "name", "value": expr}}` flattening collection
  transformation — the nineteenth primitive, added for CAPABILITY-RADAR-01. `items` must be an
  array; `as` binds an immutable child-scope variable per element; `value` must evaluate to an
  array; the result concatenates mapped arrays in input order, preserving duplicates and empty
  results; non-array input or mapped value raises `GRAPHE_TYPE`; missing inputs raise
  `GRAPHE_MISSING`; existing loop, binding, node, time and value-size limits apply; no side
  effects and no language-visible accumulator.
- `{"concat": [expr, expr, ...]}` array concatenation — the twentieth primitive, added for
  CAPABILITY-RADAR-01. Requires at least two array expressions; preserves operand order and
  duplicates; non-array operand raises `GRAPHE_TYPE`; loop-item and value limits apply.
- `{"distinct": expr}` collection deduplication — the twenty-first primitive, added for
  CAPABILITY-RADAR-01. Requires an array; returns a new array preserving the first occurrence
  order, removing later structurally equal values (JSON equality without bool/number coercion);
  non-array raises `GRAPHE_TYPE`; input is unchanged.
- `{"entries": expr}` object field enumeration — the twenty-second primitive, added for
  RELATIONSHIP-RADAR-01. Requires an object; returns an array of `{"key": string, "value": …}`
  entries in object order; non-object raises `GRAPHE_TYPE`; no side effects.
- `{"typeOf": expr}` JSON type name — the twenty-third primitive, added for
  RELATIONSHIP-RADAR-01. Returns one of `"null"`, `"boolean"`, `"string"`, `"number"`,
  `"array"`, `"object"`; booleans are not numbers; missing values raise `GRAPHE_MISSING`.
- `{"member": {"value": expr, "items": expr}}` array membership — the twenty-fourth primitive,
  added for RELATIONSHIP-RADAR-01. Returns a boolean using structural JSON equality without
  bool/number coercion; `items` must be an array; loop-item limits apply.
- `{"not": expr}` boolean negation — the twenty-fifth primitive, added for
  RELATIONSHIP-RADAR-01. Operand must evaluate to a strict boolean; non-boolean raises
  `GRAPHE_TYPE`.
- `{"walk": expr}` recursive scalar walk — the twenty-sixth primitive, added for RADAR-02.
  Traverses nested objects/arrays in insertion/index order and returns `{"path", "value"}` for
  every scalar leaf (including `null`) with RFC 6901 escaped pointers; a scalar root has path
  `""`; no reference following; depth and loop-item/value budgets apply.
- `{"isReference": expr}` canonical reference syntax test — the twenty-seventh primitive,
  added for RADAR-02. Returns `true` only for strings matching a colon-qualified `urn:`
  identifier or a Morpheus slug path (at least one `/`); non-strings and URLs return `false`;
  syntactic only, never resolves or retrieves.
- `{"any": {"items": expr, "as": "name", "where": expr}}` collection predicate — the
  twenty-eighth primitive, added for RADAR-02. Returns `true` on the first element whose
  strict-boolean `where` is true, otherwise `false` (including empty arrays); child lexical
  scope, no-shadowing, loop/node/binding/time limits; non-array input or non-boolean predicate
  raises `GRAPHE_TYPE`.
- `{"invoke": {"target": expr, "hook": "name", "params": expr}}` governed invocation as an
  expression — the twenty-ninth primitive, added for RADAR-03 as the minimal generic
  result-collection mechanism. Returns the hook result as a value, using the same binding
  policy, depth, budget and value checks as the invoke statement. Because variables are
  immutable, `map`/`flatMap` over providers with an `invoke` value collects ordered results
  without a mutable accumulator; no Space-specific primitive was introduced.
- `{"equal": [expr, expr]}` strict structural JSON equality (no bool/number coercion; numbers
  compare numerically), `{"greaterThan": [a,b]}`, `{"lessThan": [a,b]}` finite numbers only,
  `{"exists": expr}` true for any present value including null, false only for missing; denied
  GETs still raise inside `exists`.
- Raw arrays/objects in expression positions are errors; unknown keys, wrong arity, malformed
  pointers and unknown operators fail validation before side effects.

Evaluation is left-to-right; statements are sequential; branches and each loop iteration get a
child scope; bindings are immutable; early `return` propagates out of nested blocks. If no
`return` executes, the hook result is `None`, which the existing hook path maps to
`{"status": "ok"}` (documented, tested in G06).

## 5. Configuration and policy mapping

Graphe is disabled by default (`config.graphe` empty/false), independent of `sym.enabled`. The
configuration keys are validated at startup:

```json
{
  "graphe": {
    "enabled": true,
    "principal": "graphe",
    "maxBehaviourBytes": 131072,
    "maxDepth": 32,
    "maxNodes": 1000,
    "maxLoopItems": 100,
    "maxOperations": 32,
    "maxResultBytes": 65536,
    "timeoutSeconds": 5.0,
    "maxBindings": 256,
    "maxEventBytes": 65536,
    "maxOperationBytes": 65536,
    "maxValueBytes": 65536,
    "maxQueryResults": 100,
    "bindings": [
      {
        "subject": "urn:uuid:11111111-1111-4111-8111-111111111111",
        "hook": "flightDelay",
        "behaviour": "urn:uuid:9a9a9a9a-9a9a-49a9-89a9-9a9a9a9a9a9a",
        "revision": 1,
        "principal": "graphe",
        "operations": ["invoke"],
        "targets": ["urn:uuid:22222222-2222-4222-8222-222222222222"],
        "hooks": ["receiveDelay"]
      },
      {
        "subject": "urn:uuid:22222222-2222-4222-8222-222222222222",
        "hook": "receiveDelay",
        "behaviour": "urn:uuid:66666666-6666-4666-8666-666666666666",
        "revision": 1,
        "principal": "graphe",
        "operations": ["get", "patch"],
        "targets": ["urn:uuid:22222222-2222-4222-8222-222222222222"],
        "patchPaths": ["/lastDelayMinutes", "/handlingRequested"]
      }
    ]
  }
}
```

Policy rules enforced per binding:

- **Principal:** `graphe.principal` is a configured restricted principal (not `operator` or
  `hook`); each binding must carry it. Every Graphe operation runs with that principal and
  `admin=False`. The caller's key/session and the behaviour owner's authority are not inherited;
  ordinary ACL checks on targets still apply (G08).
- **Exact targets:** `targets` are exact canonical IDs; URLs, aliases, slugs, endpoint bundles and
  caller-issued route updates are rejected. `operations` limits get/patch/invoke/create/query;
  `hooks` limits invoke hook names; `queryTypes` limits the local entity types a `query` may
  discover.
- **PATCH:** only public `add`/`replace`/`remove`/`test` instructions on the binding's listed
  `patchPaths`, compared as decoded RFC 6901 token tuples (not string prefixes). `move`/`copy`
  are rejected in Graphe even though ordinary PATCH supports them. Root, `@`-prefixed fields,
  `_private` (including ACLs and hooks), `graphe`, `slug`, `hooks` and `acl` are forbidden; a
  configured `patchPaths` entry naming them is rejected at startup. Ordinary PATCH protection,
  private-authority rules, versioning and validation still run in the handler.
- **Invoke:** legacy raw Python/JavaScript hooks are refused for Graphe bindings unless
  `allowLegacyHooks: true` is explicitly configured for an authorized trusted test; the pure
  Graphe fixture uses only Graphe descriptors. Local hook descriptors are classified by an
  internal read; for a remote target the receiver's own scope still applies. In the two-server
  fixture peers are restricted to the single `invoke` operation and `receiveDelay` hook, so no
  stronger receiver-side claim is made for Graphe-generated remote writes.
- **Capability Radar additions:** `flatMap`, `concat` and `distinct` were introduced only when
  CAPABILITY-RADAR-01 genuinely required them: flattening capability declarations across
  entities, combining hook-name and description matches, and removing entries matched by both.
  Each is a pure expression with no authority or API change; details are in
  `docs/CAPABILITY-RADAR-01.md`.
- **RADAR-03 additions:** `invoke` as an expression (collected via `map`), the `binding` ref
  root and dynamic `query.type` were introduced for Space Radar/Type Radar. Details are in
  `docs/RADAR-03.md`.
- **RADAR-02 additions:** `walk`, `isReference` and `any` were introduced for recursive
  reference discovery and target-resolution checks; `flatMap` and `not` were already present.
  Details are in `docs/RADAR-02.md`.
- **Relationship Radar additions:** `entries`, `typeOf`, `member` and `not` were introduced
  only when RELATIONSHIP-RADAR-01 needed to walk public object fields and decide whether a
  string or array value is an existing entity id. They are pure generic expressions; details
  are in `docs/RELATIONSHIP-RADAR-01.md`.
- **Query:** local-only collection discovery. The binding must include `query` in `operations`
  and the requested type in `queryTypes` (or `"*"` for any type, including the untyped
  `{"query": {}}`); without either the error is `GRAPHE_FORBIDDEN` before any collection is
  read. Results use the same storage list, `access.visible(actor)` filtering and public
  projection as `GET /objects`, never include `_private`, and are truncated to
  `maxQueryResults`. No remote discovery is attempted; distributed queries are future work.
- **Create:** additive local-only governed operation. Binding policy names `type`, allowed
  `fields`/types, `required`, optional `acl` (`read`/`write`/`private`) and `context`. The script
  supplies only plain public data (no `@`, `_`, `graphe`, hooks, ACL, hooks or ID); Morpheus
  assigns `@id = urn:uuid:<uuid4>` (collision- and route-checked, create-only, never overwrite),
  `version: 1`, `lastModified`, `@type`, `@context` and `_private.acl`, validates and stores.
  Remote create is unsupported: SYM's wire operation set is unchanged, and an inbound `create`
  envelope is rejected with 405 `SYM_UNSUPPORTED` (G10). No `onCreate` hook is applicable because
  created data cannot contain hooks. The executing principal may subsequently access the created
  entity through the configured ACL (fixture: `read`/`write` for `owner` and `graphe`).
- **Section 3.2 verification stage:** `UnsignedOperatorApprovedVerifier.verify(behaviour, binding,
  ctx)` runs after resolution/validation and before interpretation, returning
  `{"approved": true, "mode": "operator-approved", "signature": "unsigned",
  "cryptographic": false}`. `GrapheRuntime.set_verifier()` is the reserved interface for a future
  signature verifier. GRAPHE-01 makes no cryptographic claim.
- **Failure mapping:** Graphe errors use codes `GRAPHE_DISABLED`, `GRAPHE_INVALID`,
  `GRAPHE_UNSUPPORTED`, `GRAPHE_BEHAVIOUR_REVISION`, `GRAPHE_FORBIDDEN`, `GRAPHE_TYPE`,
  `GRAPHE_MISSING`, `GRAPHE_LIMIT`; downstream operation failures preserve their HTTP status,
  code and `effect` (for example a SYM timeout 504 `SYM_TIMEOUT` with `effect: "unknown"`), and
  responses include safe `traceId` and `location`, never private values, credentials or stack
  traces.

## 6. Limits, budgets and failure semantics

- Defaults as above: 128 KiB behaviour payload, AST depth 32, 1000 evaluated nodes, 100 loop items
  per loop, 32 dispatched operations, 64 KiB result/value/operation/event caps, 100 query results,
  5 s wall time, 256 bindings. All are experiment defaults, not permanent protocol limits.
- One monotonic deadline per local execution; checked before every node/operation and before
  external calls. A local nested Graphe call (for example Alpha forwards to local P) shares the
  same local budget; hook depth is inherited from the existing guard; SYM's one-hop guard still
  refuses nested remote forwarding. Across servers each enforces its own budget and SYM timeout;
  remaining deadline is not propagated (reported limitation).
- Exhaustion stops new work. Already committed operations stay committed (no distributed or
  whole-behaviour transaction); no automatic retry, compensation or exactly-once claim. In-flight
  commits are not cancelled.
- Logging: `morpheus.graphe` INFO line per invocation with trace, subject, hook, behaviour,
  revision, principal, outcome, duration, node/operation counts, local/remote operation counts
  and verification mode (`operator-approved`). Event payloads, variables, instructions, private
  fields, secrets and credentials are never logged (G13).

## 7. Two-server experiment and evidence

Fixture (`tests/graphe_support.py`, `examples/graphe_two_server.py`):

- **S** (`urn:uuid:11111111-…`) Shipment on Alpha, `packaging` = P, hook `flightDelay` =
  `{"runtime":"graphe","behaviour":FWD,"revision":1}`.
- **FWD** behaviour on Alpha forwards `event.minutes` to `self.packaging` hook `receiveDelay`
  via `invoke`, then returns the result.
- **HANDLE** behaviour: reads `thresholdMinutes` via governed `get`, patches P
  (`lastDelayMinutes` and `handlingRequested` true iff minutes **strictly greater than** the
  threshold; else false) via governed `patch`, returns the new flag via governed `get`. It is
  stored locally on the server hosting P: Alpha in trial L, Beta in trial R. FWD and HANDLE are
  independent entities.
- **P** Packaging: threshold 60, initial `lastDelayMinutes` 0, `handlingRequested` false, ACL
  read/write including `owner`, `hook`, `graphe` and `sym:alpha`; hook `receiveDelay` runtime
  graphe reference to HANDLE revision 1.
- Alpha peer policy for this experiment allows only Graphe principal `graphe`, target P,
  operation `invoke`, hook `receiveDelay`; Beta inbound policy allows only target P, operation
  `invoke`, hook `receiveDelay`; Beta routes nothing onward.

Command and observed result (18 Dec 2026, ~1.2 s for both trials):

```bash
.venv/bin/python examples/graphe_two_server.py
```

```json
{
  "identical_normalized_results": true,
  "results": [false, false, true],
  "local":  {"placement": {"P_on_alpha": true, "P_on_beta": false},
             "sym_exchanges_outbound": 0, "sym_inbound": 0},
  "remote": {"placement": {"P_on_alpha": false, "P_on_beta": true},
             "sym_exchanges_outbound": 3, "sym_inbound": 3},
  "final_packaging": {"@id": "urn:uuid:22222222-…", "handlingRequested": true,
                      "lastDelayMinutes": 90, "thresholdMinutes": 60, "version": 4},
  "final_shipment": {"@id": "urn:uuid:11111111-…", "packaging": "urn:uuid:22222222-…",
                     "version": 1}
}
```

- Normalized results and state match in both arms; 0 SYM exchanges locally, 3 Alpha→Beta
  `invoke` exchanges remotely (one per input, excluding verification reads); no shadow P on
  Alpha in R; P version 4 after three patches; S untouched; both trial objects are plain data
  and the only executable descriptors are Graphe descriptors (no Python/JS code).
- Example correlated trace (remote arm; same trace id on Alpha outbound and Beta inbound):
  - Alpha: `graphe subject=S hook=flightDelay behaviour=FWD revision=1 principal=graphe
    trace=397a19ad-… outcome=ok nodes=8 operations=1 local_ops=0 remote_ops=1
    verification=operator-approved`
  - Beta: `graphe subject=P hook=receiveDelay behaviour=HANDLE revision=1 principal=graphe
    trace=397a19ad-… outcome=ok nodes=18 operations=3 local_ops=3 remote_ops=0
    verification=operator-approved`
  - SYM: `sym outbound … operation=invoke status=200 duration_ms=10` and Beta
    `sym inbound … operation=invoke status=200 duration_ms=7`.

## 8. Test coverage and primitive coverage

```bash
.venv/bin/python -m pytest -q                            # 176 passed
.venv/bin/python -m pytest -q tests/test_graphe_unit.py  # 31 passed
.venv/bin/python -m pytest -q tests/test_graphe.py       # 29 passed
.venv/bin/python -m pytest -q tests/test_radar.py        # 4 passed
.venv/bin/python -m pytest -q tests/test_capability_radar.py  # 2 passed
.venv/bin/python -m pytest -q tests/test_relationship_radar.py  # 2 passed
.venv/bin/python -m pytest -q tests/test_radar02.py      # 2 passed
.venv/bin/python -m pytest -q tests/test_radar03.py      # 2 passed
```

Acceptance mapping:

| ID | Result | Evidence |
|---|---|---|
| G01 | passed | disabled default returns 403 `GRAPHE_DISABLED`; legacy Python hook still works; all 104 prior tests still pass |
| G02 | passed | two subjects share one behaviour, one changes without the other; restart retains both and behaviour version 1 |
| G03 | passed | unknown behaviour, routed/remote reference, local+routed conflict, unapproved binding, ACL denial, revision mismatch all fail before target ops |
| G04 | passed | invalid unchosen branch after a would-be patch fails `GRAPHE_INVALID` with location and no change; unit grammar negatives |
| G05 | passed | unit primitives, strict equality/types, null vs missing, existence; integration thresholds and private inaccessible |
| G06 | passed | unit let/forEach/if/return scope/ordering; integration early return stops later patch and no-return maps to `{"status":"ok"}` |
| G07 | passed | authorized patch fields/version/private preserved; root/protected/private/move/copy/outside-allowlist/forbidden target rejected before change |
| G08 | passed | real result returned through dispatcher; forbidden hook rejected; restricted principal cannot patch write-only-owner P despite operator invocation |
| G09 | passed | two-server script: identical normalized results [false, false, true], P version 4, 0/3 SYM exchanges, no shadow, no Python/JS descriptors |
| G10 | passed | governed create assigns UUID/version/ACL, blocks injection/unauthorized create, collision retried without overwrite; remote create rejected 405 `SYM_UNSUPPORTED` |
| G11 | passed | result-size and node/loop budget limits, hook-depth recursion guard stops cleanly; denied remote hop and early return stop remaining statements |
| G12 | passed | first patch commits, forbidden invoke fails, later patch not run; SYM timeout 504 `SYM_TIMEOUT` preserves `effect: unknown` with one attempt |
| G13 | passed | event instruction-like data stays data; URL target rejected; self private inaccessible; logs contain no secret/code/instructions; caller fixed |
| G14 | passed | behaviour version 2 with revision 1 binding fails 409 before ops; explicit revision-2 binding+descriptor executes new revision; verifier reports unsigned/operator-approved only |

Primitive coverage (all twenty-nine used/verified; invoke-expression and binding root by RADAR-03, walk/isReference/any by RADAR-02, filter/contains/count/now by RADAR-01, flatMap/concat/distinct by CAPABILITY-RADAR-01, entries/typeOf/member/not by RELATIONSHIP-RADAR-01):

| Primitive | Coverage |
|---|---|
| get | HANDLE threshold and final flag; G05; unit path/missing/denied |
| query | integration local Notes query: visible only, public projections, type allowlist, `maxQueryResults` cap; unit grammar/evaluator/policy |
| map | unit extraction/object construction/order/duplicates/null/empty/nested/non-array/missing/scope/budgets; integration query-then-map note slugs |
| filter | unit selection/order/duplicates/empty/non-array/non-boolean/missing/scope/budgets; RADAR-01 scan and search |
| contains | unit case-sensitive, ignoreCase incl. Unicode casefold, empty needle, non-string; RADAR-01 search |
| count | unit arrays/empty/non-array; RADAR-01 describe/scan |
| now | unit constant per invocation and grammar; RADAR-01 scan lastScan |
| flatMap | unit flatten/order/empty/nested/type/missing/scope/budget; CAPABILITY-RADAR-01 scan |
| concat | unit order/duplicates/empty/type/grammar; CAPABILITY-RADAR-01 search |
| distinct | unit order/structural equality/bool-vs-number/empty/type/budget; CAPABILITY-RADAR-01 search and describe coverage |
| entries | unit object field enumeration/order/empty/non-object; RELATIONSHIP-RADAR-01 scan |
| typeOf | unit all JSON types, bool vs number; RELATIONSHIP-RADAR-01 scan |
| member | unit membership/structural equality/bool-vs-number/non-array; RELATIONSHIP-RADAR-01 scan |
| not | unit boolean negation/type check; RELATIONSHIP-RADAR-01 scan |
| walk | unit nested objects/arrays/order/RFC6901 escaping/null/root scalar/depth/loop limits; RADAR-02 scan |
| isReference | unit URNs, slug paths, URL/plain/scalar/non-string rejections; RADAR-02 scan |
| any | unit true/false/empty/short-circuit/type/missing/scope/budget; RADAR-02 resolved detection |
| invoke expression | unit result collection through map; RADAR-03 scan, discover, research and Type Radar |
| binding ref | unit targets/hooks/member; RADAR-03 authorised-target filtering and governance tests |
| dynamic query type | unit literal and expression types/error; RADAR-03 Type Radar typeSearch |
| equal | unit strict equality, G06 loop branch; G05 |
| greaterThan | HANDLE threshold boundary 60; G05/unit |
| lessThan | G05 integration and unit |
| exists | G05 null/missing; G13 private; unit denied |
| let | unit and G06 binding/scope |
| if | HANDLE then/else; G06/G11/G13 |
| forEach | G06 early return; G11 budget; unit ordering/scoping |
| patch | HANDLE two-field patches; G07/G09/G12; unit policy |
| invoke | FWD → P.receiveDelay; G08/G09/G12; unit forbidden hook |
| create | G10 create/injection/collision; unit payload policy |
| return | all behaviours; G06 early return; unit no-return mapping |

## 9. Deviations, blockers and honest limits

- **Duplicate JSON keys at parsing boundaries are not detected.** Morpheus's existing JSON
  boundary (`Flask`/`json.load`) collapses duplicate keys before Graphe sees the tree, so GRAPHE-01
  validates the parsed tree and cannot reject a duplicate that was already lost. This is a
  documented deviation from §5.1; no behaviour semantics depend on it.
- **Signature verification is a reserved interface only** (`UnsignedOperatorApprovedVerifier`,
  `set_verifier`); operator-approved is not cryptographic verification and no signature is
  invented or claimed.
- **Remote limits are not a shared budget.** Local nested Graphe shares the local monotonic
  budget; across SYM each server enforces its own limits and the existing SYM timeout/size policy.
  Remaining deadline is not propagated to the peer. In-flight commits are not cancelled.
- **Receiver-side Graphe PATCH policy claim is narrow:** in the experiment peer scope permits
  `invoke` only, and P's patches run locally on the authority hosting P under that server's
  binding policy. If an operator widens peer policy to `patch`, ordinary SYM/ACL/private rules
  apply; no stronger receiver-side Graphe path policy is claimed for remote Graphe-profile
  writes.
- **Legacy raw-code hook exclusion for remote targets:** local target descriptors are inspected
  and legacy code hooks are refused unless `allowLegacyHooks`; for a remote target the source
  cannot inspect the receiver's descriptor and relies on the receiver's peer scope and the
  receiver's own execution rules. The acceptance fixture uses only Graphe descriptors.
- **`caller` is minimal** (`principal`, `inbound`) and server-attested; `X-Actor` is not treated
  as proof and no end-to-end user delegation is claimed. `self` is a public snapshot captured at
  invocation; fresh state must be read with `get` (no silent snapshot mutation).
- **No `onCreate` hook** fires for a created object because create policy forbids hooks in the
  payload; created entities are plain data. Creation is local-only; no SYM wire change.
- **Error statuses:** Graphe policy/disabled errors use 400/403/409 as mapped above; downstream
  operations preserve their own status. A failed later instruction keeps earlier commits; no
  rollback/compensation is attempted.
- Not in this phase: textual syntax, compiler, standalone execution service, arbitrary
  computation/arithmetic, LLM calls, cryptography, automatic federation, remote code loading,
  global budgets, production deployment, stable SPEC edits.

**Assessment:** the success criterion is met. The twelve original primitives were sufficient for
the shipment fixture and the two-server comparison worked unchanged with both local and remote
placement; the explicit policy and limits are enforced before side effects; create works; the
remaining items above are recorded limitations, not passed-off claims. The first post-experiment
extension, `query` (thirteenth primitive), was added on 18 December 2026 from the Notes
application's real `GET /objects?type=Note` need: local-only, access-filtered and bounded; the
`map` expression (fourteenth primitive) was added immediately after to transform the returned
collection without mutable accumulators, and is used to extract the Notes' slugs.

## 10. Observations for a possible GRAPHE-02

- **Genuinely needed:** `ref`, `get`, `invoke`, `patch`, `return`, `if`, `greaterThan`,
  `object`/`array`/`literal`, and `exists` (null vs missing and private absence were both real
  questions in the fixture). `let` was useful for intermediate results and `as` bindings.
- **Verbose / awkward:** building a JSON Patch document inside Graphe requires mixing `array`,
  `object` and `literal` per field; the two-branch if/else duplicates the patch skeleton just to
  flip one boolean. A future convenience (literal templates with holes, or a patch-specific
  constructor) would shorten behaviours without changing semantics.
- **Redundant in the fixture:** `equal`, `lessThan`, `forEach` were not required by the shipment
  behaviour itself (they were exercised by tests and are natural building blocks); no primitive
  proved harmful, but the minimum needed for this experiment was smaller than twelve.
- **Missing / next questions:** boolean `and`/`or`/`not` (not needed yet), arithmetic (deliberately
  absent; would be needed for counters), a `pick`/path helper to avoid repeated
  `{"root":"self","path":"/@id"}` expressions, and whether `forEach` iteration scope should allow
  an accumulator without mutation (immutability makes reduction awkward). Creation worked, but
  the payload constructor could be simpler; signature verification remains a future stage.
- **First extensions — `query` and `map`:** `query` was discovered from the Notes application's
  `GET /objects?type=Note` requirement; `get` only retrieves a known identity, while discovery
  needs a distinct operation. `map` followed from extracting slugs from the query result; it is
  an expression over arrays, preserving order/duplicates/null, with missing projections raising
  `GRAPHE_MISSING`. `query` remains deliberately narrow: optional `type` (or `{"query": {}}`
  for all local objects), local only, existing visibility/public-projection rules, binding
  `queryTypes` allowlist (with `"*"` wildcard) and `maxQueryResults` cap. Conditions and
  distributed discovery remain open questions for a later revision.
