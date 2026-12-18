# RADAR-03 — Space Radar

**18 December 2026 · implementation report · `docs/SPEC.md` remains SPEC-5**

The Space Radar discovers specialist Radars through a common interface and delegates structured
discovery requests to them. It keeps a registry of *where knowledge can be found*, never a copy
of any specialist index. A fourth specialist Radar (Type Radar) was introduced and authorised
after the Space Radar was running; it extended the available discovery capabilities without any
change to the Space Radar's executable behaviour.

## 1. Space Radar entity and hooks

Live m1 entity `urn:uuid:80000000-0000-4000-8000-000000000011`:

```json
{
  "@type": "Radar",
  "name": "Space Radar",
  "description": "Discovers and coordinates specialist Radars.",
  "scope": "local",
  "lastScan": "2026-12-18T19:42:20Z",
  "registry": [
    {"entity": "urn:uuid:…0008", "name": "Title Radar", "capabilities": ["titleSearch"],
     "discoveredAt": "2026-12-18T19:42:20Z", "providerLastScan": "…"},
    {"entity": "urn:uuid:…0009", "name": "Capability Radar", "capabilities": ["capabilitySearch"], "…": "…"},
    {"entity": "urn:uuid:…000a", "name": "Relationship Radar",
     "capabilities": ["incomingRelationships", "outgoingRelationships", "unresolvedRelationships"], "…": "…"},
    {"entity": "urn:uuid:…000c", "name": "Type Radar", "capabilities": ["typeSearch"], "…": "…"}
  ]
}
```

Five independent Graphe behaviours, all self-describing under BEHAVIOUR-INTERFACE-01:

| Hook | Behaviour | Role |
|---|---|---|
| `scan` | `urn:uuid:80000000-0000-4000-8000-000000000098` | query `Radar` entities, exclude self, filter to binding-authorised targets, invoke `describe`, build registry, patch registry/lastScan |
| `capabilities` | `…0099` | `distinct(flatMap(registry, radar → radar.capabilities))` |
| `discover` | `…0100` | filter registry by requested capability, select authorised providers, invoke `discover`, return responses with provenance/freshness |
| `research` | `…0101` | several independent requests → separately identified result collections |
| `describe` | `…0102` | identity/purpose, known Radars, capabilities, registry scan timestamp, limitations |

Space has no `capabilities` field of its own and no specialist index.

## 2. Common Radar interface

All four specialist Radars (Title, Capability, Relationship, Type) implement:

- **`describe`** — existing describe outputs extended with `radar` (own id) and
  `discoveryCapabilities` (the discovery capability names). Existing fields remain
  (`Title` keeps `indexSize` etc; `Capability` keeps its capability declaration objects;
  `Relationship` keeps `statistics`).
- **`discover`** — accepts `{"capability": "...", "parameters": {...}}`, validates and interprets
  its own parameters, delegates to its existing specialist hooks and returns
  `{"capability": ..., "radar": self, "lastScan": ..., "results": [...]}`. Unsupported
  capabilities return an `error` marker with empty results.

Implementations do not duplicate specialist logic:

- Title `discover` (`…0093`) invokes its own existing `search` hook for `titleSearch`.
- Capability `discover` (`…0094`) invokes its own existing `search` hook for `capabilitySearch`.
- Relationship `discover` (`…0095`) invokes existing `incoming`/`outgoing`/`unresolved` hooks for
  the three relationship capabilities.
- Type Radar (`urn:uuid:80000000-0000-4000-8000-000000000012`) has `describe` (`…0096`) and
  `discover` (`…0097`); `typeSearch` executes an ordinary local `query` with a dynamic `type`
  parameter. It has no index.

Existing specialist hooks remain available unchanged.

## 3. Type Radar extensibility experiment

`tests/test_radar03.py` and `examples/radar03_demo.py` execute the required sequence:

1. Space Radar starts with Title, Capability and Relationship Radars; `scan` registers 3 Radars
   and `capabilities` returns `titleSearch`, `capabilitySearch`, `incomingRelationships`,
   `outgoingRelationships`, `unresolvedRelationships`.
2. `discover` and `research` delegate correctly; research returns separately identified
   `information` and `operation` collections.
3. Type Radar is introduced and its discovery interface is authorised in the operator config;
   Space is rescanned → registry 4 and `typeSearch` appears in `capabilities`.
4. `discover {"capability":"typeSearch","parameters":{"type":"Shipment"}}` through Space returns
   the Type Radar responses and matching Shipment objects.
5. The Space Radar's `scan` behaviour entity is unchanged: same version 1 and bit-identical
   `graphe` payload before and after; `"typeSearch"` never appears in its instructions.

Live m1 sequence confirmed the same: phase 1 registered 3 Radars (5 capabilities); after
authorising Type Radar, phase 2 registered 4 Radars (6 capabilities), typeSearch `"Translator"`
returned `radar-demo/translator`, and Space scan stayed version 1 with unchanged payload.

## 4. Generic Graphe extensions introduced

No Space-specific primitive was added. Two generic governance/collection extensions and one
query refinement were required:

- **`binding` ref root** — `{"ref":{"root":"binding","path":"/targets"}}` exposes the executing
  behaviour's own binding allowlist (principal, operations, targets, hooks, queryTypes,
  revision) read-only. Space filters candidates by `binding/targets`; the original policy check
  still enforces every operation, target and hook. Adding a new Radar requires updating operator
  config (targets/hooks/bindings), never the Space instructions.
- **`invoke` as an expression** — `{"invoke": {"target": expr, "hook": "name", "params": expr}}`
  returns the hook result as a value. Graphe variables are immutable, so a `forEach` cannot
  accumulate results; `map` over providers whose value is an `invoke` expression collects the
  results in order in one expression, with no mutable accumulator. This is the minimal generic
  result-collection mechanism assessed in §6 of the specification.
- **Dynamic query type** — `{"query": {"type": <expression>}}` now accepts an expression that
  evaluates to a string, while literal types and untyped `{"query": {}}` are unchanged. Type
  Radar uses this for `typeSearch`; `check_query` still enforces `queryTypes` against the
  resolved type at execution time.

`flatMap`, `distinct`, `forEach`, `invoke` (statement), `patch` and `query` are reused from
existing language features. `entry`-based expressions from earlier experiments remain generic.

## 5. Governance, provenance and freshness

- **Explicit targets remain effective.** The Space bindings carry explicit `targets` and `hooks`
  (`describe` for scan; `discover` for delegation). Dynamic invocation targets are resolved at
  runtime from the registry, but every invoke is checked against those exact allowlists.
- **Unauthorised Radars are ignored, not invoked.** A Radar in the space not listed in the Space
  binding targets is filtered out by `binding/targets`; the test adds an unauthorised `Radar`
  advertising `spySearch` and confirms it never enters the registry.
- **No delegation to self.** Registry scan excludes `self/@id`; `discover`/`research` binding
  targets contain only specialist Radars and omit the Space Radar. `scan` includes the Space id
  only as the governed PATCH target.
- **Provider-level controls remain.** Specialist bindings restrict `discover` to their own
  Radar and their existing hooks; Type `discover` is limited to `query` with `queryTypes: ["*"]`.
- **Provenance and freshness.** Registry entries record `discoveredAt` (Space scan time) and
  `providerLastScan` (provider's `describe.lastScan`). `discover` returns `requestedAt` (Space
  invocation start), `registryScannedAt` (Space `lastScan`), plus each provider response's
  `lastScan`. Discovery never rescans specialist Radars; tests assert provider `lastScan` is
  unchanged.
- **Failed scan.** A low-budget Space scan fails before PATCH; previous registry and lastScan
  remain intact.

## 6. Tests and live deployment

- Full suite **176 passed** (104 baseline + 31 Graphe unit + 29 integration + 4 Title Radar +
  2 Capability Radar + 2 RELATIONSHIP-RADAR-01 + 2 RADAR-02 + 2 RADAR-03).
- New unit test covers `binding` ref, dynamic query type and `invoke` expression result
  collection; `tests/test_radar03.py` covers scan/capabilities/describe, discover for all three
  specialists, research, no rescan, unauthorised Radar exclusion, self-exclusion, budget-failure
  retention and the full Type Radar extensibility sequence.
- Live m1: Space Radar `…0011`, Type Radar `…0012`; specialist describe behaviours updated and
  approved (Title describe rev 3, Capability describe rev 2, Relationship describe rev 2);
  discover behaviours `…0093`–`…0095`; Space behaviours `…0098`–`…0102`. Config backups
  `config-20261218-radar03-phase1.json` / `phase2.json`.
- Live phase 1 registry: 3 Radars, capabilities `["capabilitySearch","titleSearch",
  "incomingRelationships","outgoingRelationships","unresolvedRelationships"]`. Phase 2: 4
  Radars, adds `typeSearch`; Space scan behavior version 1 with unchanged payload.

## 7. Radar Explorer integration

The Radar Explorer at `https://m1.zeptosphere.org/radars/` gained a **Space Radar** tab:
overview card (registered Radars / capabilities / last scan), Scan registry, Capabilities,
Describe, a capability selector with sample parameters and Discover, and a Run research button
that issues independent titleSearch + capabilitySearch requests through the Space Radar.
`docs/RADAR-EXPLORER.md` records the addition.

## 8. Limitations and observations

- Local entity space only; manual registry scan; structured requests only; no natural-language
  interpretation, autonomous planning, joins or dependent multi-stage research. Research
  requests are independent.
- Capability matching is exact string membership; providers with the same capability are all
  consulted in registry order within the shared execution budget. An unavailable provider's
  invocation fails the request rather than being treated as an empty result; an unknown
  capability returns empty responses with `providers: 0`.
- Unauthorised Radars are silently excluded from the registry (by design: discovery must not
  grant execution rights); an operator who wants one admitted must add its target and bindings
  to config.
- The registry is a snapshot; freshness of provider indices is reported via `providerLastScan`
  and is not refreshed automatically. `discover` does not rescan providers.
- The `binding` root exposes only the behaviour's own allowlist; it does not expose credentials
  or other bindings. As with all Graphe execution, policy checks remain the authority.
- `invoke` as expression is governed identically to the statement form and shares the execution
  budget; `map` over many providers may exhaust `maxOperations`, which is the intended limit.
- Common interface `describe` fields `radar` and `discoveryCapabilities` were added to the three
  earlier specialist Radars; their existing fields and public structures are otherwise unchanged.
