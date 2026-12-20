# SYM-02 Revision 2 — implementation report

**Date:** 20 December 2026  
**Specification:** [SYM-02-REV2.md](SYM-02-REV2.md)  
**Scope:** generalise SYM-02 so applications and entities establish relationships across known
entity spaces without per-entity server configuration. SYM-01 and the Messenger SYM-02
experiment remain supported.

## Review before changes

The pre-Revision-2 implementation was inspected in `app/sym/{dynamic,admission,service,
dispatcher,helper}.py`, `app/api.py`, the SDK and the existing tests:

- Dynamic admission accepted only `room-invitation` and `room-message`, required a
  Messenger mailbox binding and derived grants from room policy; there was no generic
  entity introduction path and no authority verification exchange.
- A route and a grant were created together by Messenger admission; resolution and permission
  were not independently manageable. There was no removal action for route records.
- Peer `inbound`/`outbound` policies required every target ID to be listed explicitly; no
  wildcard/introduced-entity peer policy existed.
- Dynamic state was one JSON document (`sym-02.json`), rewritten in full on every change, with
  linear scans for scope counts. The existing limits (`maxRoutes` 1000, `maxRoutesPerScope` 500,
  `maxIntroductionsPerRequest` 100, `maxGrantLifetimeSeconds` 86400) were enforced.
- The Python SDK had no `introduce` method and hooks had no `entity.introduce`.

## What changed

### Generic entity introduction and verification

- `POST /sym/v2/introduce` (local owner credential) accepts `{entityId, authorityId}` (aliases
  `id`, `authority` also accepted). It validates the configured `sym/2` peer, caller, local
  object/static-route/route conflicts and `maxRoutes`; performs `POST /sym/v2/verify` to that
  peer's configured endpoint; re-checks conflicts; and atomically stores a route record
  (`kind: "entity"`, `source: "verified-introduction"`, `state: "active"`, timestamps). No
  grant is created. Failed verification writes nothing; identical repeat is idempotent.
- `POST /sym/v2/verify` is peer-authenticated. It checks sender/recipient, claimed
  `authorityId` equals this server's `serverId`, the exact ID exists locally and has no
  conflicting route, and returns only `{verified, entityId, authorityId}`. Wrong-authority
  claims return `409 SYM_AUTHORITY_MISMATCH`; missing IDs return `404 SYM_NOT_FOUND`.
- `POST /sym/v2/forget` (local owner credential) removes resolution records by at least one of
  `entityId`, `authorityId`, `kind`, `scopeId`, `state`, independent of grants.
- `app/sym/admission.py`: `introduce_entity`, `forget_routes`, ID/authority validation.
- `app/sym/service.py`: `build_verify_envelope`, `verify_reference`, peer policy wildcard
  validation, and wildcard target matching in `_scope_allows`. A peer's `targets` is now either
  the single `"*"` or an exact list (exact lists remain the default and unchanged).
- `app/sym/dispatcher.py`: `dispatch_introduce`; `_remote` treats a dynamic route with
  `kind: "entity"` as a generic resolution (peer policy outbound check, SYM-02 exchange without
  `grantId`) and preserves the existing grant-based path for Messenger routes.
- `app/sym/helper.py`: `entity.introduce(entity_id, authority_id)` for trusted Python hooks;
  nested introduction from an inbound peer operation is refused.
- `app/api.py`: new endpoints, state path `<storage_path>/sym-02.db`, peer-endpoint auth bypass
  for `/sym/v2/verify`; observation actor bypass covers the peer endpoints.

### Resolution and authorization separation

Resolution (route), peer policy (`sym.peers[].inbound/outbound` with exact targets or `"*"`,
operations, hooks, callers) and entity authorization (existing ACL, room membership for
Messenger) remain independent. A generic route does not grant access; operations still pass
both peer policy and the authority's entity ACL. Wildcard targets permit new verified
relationships without per-ID config changes while retaining operation/hook/caller ceilings;
exact-ID policies still work.

### Storage and limits

- `GrantStore` rewritten on SQLite (`sym-02.db`) with separate indexed `routes` and `grants`
  tables (primary key `entity_id`/`grant_id`; indexes on authority, scope, state, grant
  entity/recipient). Same Python API for existing callers; atomic transactions; WAL mode.
- Existing JSON state (`sym-02.json`) migrates automatically on first start and is renamed
  `sym-02.json.migrated`.
- `maxRoutes`, `maxRoutesPerScope`, `maxIntroductionsPerRequest`, `maxGrantLifetimeSeconds`
  remain configurable with the same defaults and bounds; generic introduction enforces
  `maxRoutes` under the store lock; idempotent repeats do not consume scope/capacity.
- `tests/test_sym02.py` state helper reads the SQLite tables (expectations unchanged).

### SDK, demo, tests

- Python SDK (`~/Dropbox/zeptosphere/python-sdk/morpheus_sdk/client.py`):
  `EntitySpace.introduce(entity_id, authority_id)` and `introduce(reference)` post only
  `{entityId, authorityId}` to its own server; `Entity.reference()` / `space.reference(id)`
  return `{id, authority}` from `POST /sym/v2/reference` (real authority for remote entities).
  SDK tests added; 9 SDK tests pass.
- `examples/sym02_rev2_two_server.py`: reproducible two-server demo (SDK introduce via M1
  authority/M2 requester, GET/PATCH/hook, second entity, hook-established relationship,
  restart, endpoint move, unknown URN).
- New `tests/test_sym02_revision2.py` (10 tests, including reference round-trip and remote
  authority reporting) and two unit tests in
  `tests/test_sym02_unit.py` (wildcard/exact policy validation; legacy JSON migration and SQLite
  persistence).

## Verification

- Full Morpheus test suite: **245 passed** (previously 233; includes all SYM-01 and Messenger
  SYM-02 tests unchanged in behaviour).
- Python SDK tests: **9 passed**.
- Demo run (`examples/sym02_rev2_two_server.py` with the repository venv): passed; output showed
  verified introductions, SDK GET/PATCH/hook results, second entity and hook relationship with
  `kind: "entity"` routes, persistence after restart, name preserved after moving the authority
  endpoint, and `404` for an unknown URN.

## Acceptance checklist

| Requirement | Evidence |
|---|---|
| Create arbitrary entity on M1; introduce to M2 through SDK | `test_generic_introduction_sdk_get_patch_invoke_and_second_entity` |
| Retrieve via M2 using only URN | same test (`m2.get(oid)`) |
| Authorized PATCH and hook invocation through M2 | same test (authority object verified via full view) |
| Introduce second entity without config change | same test (`oid2`) |
| Establish remote relationship from entity hook | `test_hook_can_establish_a_remote_relationship` |
| Reject introduction claiming incorrect authority | `test_reject_unconfigured_authority_and_wrong_authority_claim` (403 unconfigured; 409 `SYM_AUTHORITY_MISMATCH` at authority) and missing ID 404 |
| Reject unauthorized operations despite successful resolution | `test_successful_resolution_does_not_bypass_entity_authorization` (read/write/invoke 403 with route retained) |
| Routes persist across restart | `test_routes_persist_across_restart_and_endpoint_change` |
| Authority endpoint change preserves routes | same test (`change_authority_endpoint`) |
| Backward compatibility SYM-01 and Messenger SYM-02 | existing `tests/test_sym*.py` all pass; Messenger grant flows unchanged; `sym-02.json` migration unit test |
| Unknown URN never triggers network search | `test_unknown_urn_never_triggers_network_resolution` (404, no outbound/verify log, no route/object) |
| Capacity limits configurable and enforced | `test_route_capacity_limit_is_enforced` (`maxRoutes: 1`, idempotent repeat allowed) |
| Exact-ID policies retained; wildcard available | `test_exact_peer_policy_remains_available_alongside_wildcard` + unit policy test |

## Breaking changes

1. **State file format/path**: `<storage_path>/sym-02.json` becomes `<storage_path>/sym-02.db`
   (SQLite). Existing JSON state migrates automatically once and is renamed
   `sym-02.json.migrated`. Downstream scripts reading `sym-02.json` directly must read the
   SQLite tables or use the API.
2. No other endpoint, config key, SDK method or Messenger flow was removed or renamed.
   `targets: ["*"]` is new; exact target lists behave as before. `sym.dynamic.peers` remains for
   Messenger admit/export policy; generic introductions use peer `inbound`/`outbound` policies.

## Known limits (unchanged from the specification)

No global URN registry, broadcast/search, federated collection queries, automatic discovery,
multi-hop routing, entity migration/authority transfer or new cryptographic identity
infrastructure. Generic introduction resolves one exact entity at a time; relationship
traversal requires each target to be introduced. Verification discloses only existence and
authority identity to a configured peer. Peer policy `"*"` widens target reach to any verified
route for that peer but does not bypass operation/hook/caller policy or entity ACL; administrators
should still prefer exact lists where the set is known.

## Files

- `app/sym/dynamic.py`, `app/sym/admission.py`, `app/sym/service.py`, `app/sym/dispatcher.py`,
  `app/sym/helper.py`, `app/api.py`
- `tests/test_sym02.py`, `tests/test_sym02_unit.py`, `tests/test_sym02_revision2.py`
- `examples/sym02_rev2_two_server.py`
- `docs/SYM-02-REV2.md`, `docs/SYM-02-REV2-REPORT.md`, `docs/SYM.md`, `docs/SYM-02.md`,
  `docs/API.md`, `docs/OPERATIONS.md`, `docs/DEPLOYMENT.md`, `README.md`
- `~/Dropbox/zeptosphere/python-sdk/morpheus_sdk/client.py`, `~/Dropbox/zeptosphere/python-sdk/tests/test_sdk.py`
