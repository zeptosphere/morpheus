# SYM-01 — Distributed entity operations: implementation report

**18 December 2026 · SYM-01 accepted as a successful first architectural experiment · experimental
extension; the stable contract remains SPEC-5**

This is the implementation record for the SYM-01 profile and its PATCH prerequisite. The owner
reviewed the first report and accepted SYM-01, confirmed the proposed PATCH semantics, asked for
private-state governance to be implemented and for two consistency gaps to be closed, and required
the work to be reconciled with the latest Morpheus baseline before any integration into `main`.
Those items are addressed here. SYM remains an experimental extension, disabled by default; this
is not permission to expose the trusted-hook runtime to untrusted users or peers.

## 1. Baseline and reconciliation

First inspection (18 Dec 2026, before any change): the working checkout was `zs1` `morpheus/` at
`83c35611bbb9459e180a78c303e980a91275363c` (13 Dec 2026), which was SPEC-5 and predated the PUT
erratum and the SPEC-6 material. Its baseline suite was **68 passed**.

The branch was then reconciled to the latest public Morpheus baseline
**`zeptosphere/morpheus` `main` `f0c93e318719`** (17 Dec 2026) — the same commit that carries
`proposals/spec-6/` — and that base now sits under the SYM-01 changes:

- **SPEC-5 + `docs/ERRATA.md` E01**: PUT preserves an omitted, populated `_private`; an explicit
  `_private` replaces it whole; an explicit `{}` clears it. The reference implementation change is
  present in `app/api.py`. `docs/SPEC.md` is otherwise the latest revision (its remaining changes
  are Fountain→Iris naming and `public_prefixes`).
- `shell_private: true` makes `_authorised()` true for the shell/edit apps; the **Iris** editor
  routes replace Fountain; relative `mounts` resolve from the server's working directory; the file
  backend writes a unique temporary file and `fsync`s before rename.
- The latest documentation set is included (`docs/API.md`, `DEPLOYMENT.md`, `OPERATIONS.md`,
  `DEVELOPER.md`, `PRINCIPLES.md`, `CONCEPTS.md`, `QUALITY-ATTRIBUTES.md`, `ERRATA.md`), plus
  `proposals/spec-6/` and the new upstream tests (`test_private_put.py`,
  `test_spec5_contract.py`, `test_storage_concurrency.py`).
- **Reconciled baseline suite: 78 passed.** With the SYM-01/PATCH additions the suite is
  **104 passed** (78 baseline + 14 PATCH + 9 SYM unit/in-process + 3 two-server integration).

The checkout's own SPEC-5 remains the stable contract; `docs/CHANGELOG.md` CH-006 records the
experimental additions. No upstream file was silently edited; the baseline sync is part of the
`sym-01` branch.

## 2. Owner decisions on PATCH (confirmed 18 December 2026)

| Decision | Status |
| --- | --- |
| JSON Patch encoding (RFC 6902 over RFC 6901, `application/json-patch+json`) | approved |
| PATCH response codes 400 / 401 / 403 / 404 / 409 / 415 / 422 | approved |
| Atomic PATCH updates | approved |
| Version increment on mutating PATCH (one edit, one revision) | approved |
| Protection of identity and system metadata | approved |
| Rejection of unchanged protected fields in PATCH | accepted (as implemented; `test` may read them) |
| Private-state governance | required further implementation — implemented in §3 |
| Single-hop SYM restriction | accepted for SYM-01 |
| Peer service-principal authentication | accepted for SYM-01 |

`docs/SPEC.md` remains SPEC-5. The PATCH implementation follows the approved draft 3 contract; if
the proposal is later folded into SPEC-6 the stable documents change through the change register.

## 3. Private-state governance (implemented)

A principal able to write **public** content through a peer does not thereby gain authority over
`_private`, ACLs or executable hooks. The model is:

- **Explicit private authority** on an object is the optional list `_private.acl.private`. Like
  `acl.read` and `acl.write`, it names principals. It is checked against the principal's `actor`
  for the request.
- The **local owner credential** — the development API key or the owner session (and
  `shell_private: true` where configured) — is the space administrator and holds private
  authority for local HTTP operations. This preserves existing PUT/PATCH behaviour for the
  operator.
- A **peer principal** (`sym.peers.<id>.principal`, e.g. `sym:alpha`) and the **hook principal**
  (`sym.hookPrincipal`, default `hook`) hold private authority only when `_private.acl.private`
  lists them. `acl.write` alone is not enough.
- **PATCH**: any instruction whose `path` — or `from` for `move`/`copy` — begins with `_private`
  (including `test`, `copy`, `move`, `add`, `remove`) requires private authority held at the start
  of the request. Without it the response is **403 `PATCH_PRIVATE_FORBIDDEN`**: nothing is
  changed, nothing is disclosed (a `test` on `_private` is refused too). The ordinary write ACL
  still applies on top.
- **PUT**: local HTTP PUT is authenticated by the owner credential; with E01, an omitted `_private`
  is preserved and an explicit `_private` replaces it whole (empty clears). Remote PUT is
  unsupported (400 `SYM_UNSUPPORTED`).
- **Private reads**: ordinary projections omit `_private`; full view requires the owner
  credential; a remote full view is rejected without exposing private state.
- **Enforcement points**: `apply_json_patch(..., allow_private=...)`; `_local_patch` computes
  authority from the trusted execution context and the stored object; inbound SYM and hook
  contexts carry `admin=False`; the shared dispatcher is used by client, hook and peer paths.

Tests added: a remote peer with public PATCH authority is refused on `_private` owner, ACL, hook
code, `test` and new private fields, with state unchanged (`tests/test_sym.py`); in-process peer
refusals plus an explicit `acl.private` grant succeeds (`tests/test_sym_unit.py`); hook principal
refusal and explicit grant (`tests/test_patch.py`).

**Scope limit:** this is not a general class/ontology policy engine. Property-level rules beyond
the protected-field set and this explicit private-authority list are not implemented; the SPEC-6
acceptance cases that require a full per-property policy model (A11–A17 as a set) are still not
claimed.

## 4. PATCH prerequisite — SPEC-6 draft 3

- `PATCH /objects/{exact-id}`, `Content-Type: application/json-patch+json` (other media → **415**);
  `Accept-Patch: application/json-patch+json` advertised on OPTIONS.
- RFC 6902 `add`, `remove`, `replace`, `move`, `copy`, `test` over RFC 6901 pointers, applied in
  order to one deep copy. Array `-` is valid only for `add`.
- Atomic: failed `test`, malformed instruction, protected-field attempt, schema/hook failure or
  slug conflict leaves state, version and `lastModified` untouched and fires no hook.
- Statuses: `400` malformed/invalid instruction; `403` protected field or missing private
  authority; `404` missing object; `409` failed test / missing target state / occupied slug; `415`
  media type; `422` resulting state fails hook compilation or schema validation.
- Protected on PATCH: `@id`, `version`, `lastModified` (readable via `test`), `@type`, `@context`,
  the root. Protected-field modification is refused even when the value is unchanged (owner
  accepted this stricter rule). Root replacement is **400**.
- Empty or test-only patch returns 200 with the public projection; no metadata change, no hook.
- Mutating PATCH: `version` +1 once, `lastModified` set, full final-state validation, one
  `onUpdate` after commit, process-local write lock around read–modify–commit.
- Tests: `tests/test_patch.py` (14 tests).

## 5. SYM implementation

### 5.1 Files

| File | Role |
|---|---|
| `app/sym/service.py` | config validation, persistent `serverId`, peers/routes, peer authentication, policy, envelope parsing, authenticated HTTP transport |
| `app/sym/dispatcher.py` | one dispatcher: resolve → local handler or remote exchange; inbound exact-ID handler; conflict and nesting guards |
| `app/sym/context.py` | `OpContext` (principal, ACL actor, trace ID, inbound, hook, depth, admin) |
| `app/sym/helper.py` | governed `entity` global for Python hooks and `EntityError` |
| `app/sym/errors.py` | `SymConfigError`, `SymError` |
| `app/patching.py` | RFC 6902/6901 JSON Patch with protected/private checks |
| `app/api.py` | PATCH route and OPTIONS advertisement, dispatcher wiring, `/sym/v1/operations`, routed-ID guards, private-authority context |
| `app/hooks/engine.py` | trusted hook execution context, `admin=False`, depth limit |
| `app/access.py` | existing read/write ACL plus `private_authority()` |
| `app/config.py` | `sym` configuration key (disabled unless `sym.enabled`) |
| `tests/test_patch.py`, `tests/test_sym_unit.py`, `tests/test_sym.py` | PATCH, unit/in-process guards, two-server integration |
| `examples/sym_two_server.py`, `examples/sym/*.config.json` | repeatable experiment and sample configs (no secrets) |

### 5.2 Configuration (no secrets in files)

```json
{
  "sym": {
    "enabled": true,
    "serverId": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
    "hookPrincipal": "hook",
    "maxHookDepth": 8,
    "timeoutSeconds": 5,
    "maxResponseBytes": 1000000,
    "maxRequestBytes": 1000000,
    "peers": {
      "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb": {
        "endpoint": "http://127.0.0.1:5020",
        "credentialRef": "ALPHA_TO_BETA_SECRET",
        "inboundCredentialRef": "BETA_TO_ALPHA_SECRET",
        "principal": "sym:beta",
        "inbound": {"targets": ["urn:uuid:..."], "operations": ["get", "patch", "invoke"], "hooks": ["receiveDelay"]},
        "outbound": {"callers": ["operator", "hook"], "targets": ["urn:uuid:..."], "operations": ["get", "patch", "invoke"], "hooks": ["receiveDelay"]}
      }
    },
    "routes": {"urn:uuid:...": "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"}
  }
}
```

- `serverId` is a persistent logical UUID in operator recovery configuration; it survives restart
  and two active servers must not share one. Validated at startup; a server cannot be its own
  peer. `credentialRef` names the environment variable holding the secret this server sends;
  `inboundCredentialRef` names the secret the peer sends to this server. Secrets are ≥16 chars
  (test runs use 256-bit), unique per direction and peer, loaded from environment only, and must
  not equal the developer API key.
- `principal` is the restricted local ACL principal for inbound operations from that peer. The
  envelope `from` is checked against the authenticated peer id and never used as identity.
- Endpoints validated at startup: `https` anywhere with default certificate verification, plain
  `http` only on loopback; base URL only, no path/query/fragment/credentials; redirects refused.
- `routes` maps exact colon-containing entity IDs to an authority peer id; static operator
  configuration, persistent through restart. Unknown route → normal 404; known route without
  usable peer → 503 `SYM_UNAVAILABLE`.
- `sym.enabled` defaults false; a SYM-disabled deployment behaves as before and returns 404 for
  `/sym/v1/operations`.

### 5.3 Resolution, conflicts and safety rules

1. Local resolution uses the existing rules (exact ID then alias for colon references; live slug
   then slug alias for colonless references; PATCH uses the exact ID only). If a local object is
   found and its `@id` is also in `routes`, the request fails closed with **409
   `SYM_ROUTE_CONFLICT`**.
2. If there is no local object and the reference is an exact colon-containing ID with a route, the
   operation goes to the configured peer. Slugs and aliases are never remote references.
3. Otherwise the normal not-found result is returned; nothing is created, searched or broadcast.
4. **Inbound SYM** resolves the target by exact local ID only (`storage.load`) — no aliases, slug
   fallback, route lookup or forwarding. **If that local object is also registered in `routes`
   (belonging to another authority), the inbound operation is refused with 409
   `SYM_ROUTE_CONFLICT`**; the conflict is checked before authorization and execution. This is the
   authority-conflict gap raised in review; a test covers it.
5. Out-of-profile writes to routed IDs fail clearly: PUT to a routed ID that is not local → 400
   `SYM_UNSUPPORTED`; PUT/DELETE to a local and routed ID → 409 `SYM_ROUTE_CONFLICT`; remote full
   view → 400 `SYM_UNSUPPORTED`. Raw hook `load`/`save`/`delete` remain local and unchanged.

### 5.4 Wire protocol

`POST /sym/v1/operations`, authenticated JSON over HTTP. Envelope: `protocol="sym/1"`, UUID
`requestId`/`traceId`, `from`, `to`, `target`, `operation ∈ {get, patch, invoke}`, shape-checked
`args`. Unknown fields, malformed payloads, wrong protocol/UUIDs, wrong `to` or `from` rejected
before execution. Response envelope: `{"protocol":"sym/1","requestId":<echo>,"status":<int>,
"body":...}` with HTTP status equal to contained status; authentication (401) and malformed
envelope (400/405) use the ordinary error body. Caller validates protocol, request ID, HTTP status
and contained status before returning the body.

| Condition | Result |
|---|---|
| unknown exact target, no route | existing 404 |
| known route, target absent at authority | remote 404; route retained; no local fallback |
| local object + route (also inbound) | 409 `SYM_ROUTE_CONFLICT` |
| invalid/missing peer credential | 401 at peer |
| out of peer scope or object ACL | 403 (`SYM_FORBIDDEN` for scope) |
| private `_private` change without private authority | 403 `PATCH_PRIVATE_FORBIDDEN` |
| unsupported op / malformed envelope | 405 / 400 `SYM_PROTOCOL_ERROR`, no side effect |
| known route, peer missing/unavailable | 503 `SYM_UNAVAILABLE`; `effect: "none"` for mutation/invoke on pre-send failure |
| peer timeout | 504 `SYM_TIMEOUT`; `effect: "unknown"` for mutation/invoke |
| malformed/mismatched response or redirect | 502 `SYM_PROTOCOL_ERROR`; `effect: "unknown"` for mutation/invoke |
| ordinary error at peer | operation status and safe body preserved |
| nested remote call inside inbound SYM | 400 `SYM_UNSUPPORTED`, no second hop |

Size caps (`maxRequestBytes`/`maxResponseBytes`), one deadline (`timeoutSeconds`), no redirects,
no automatic retries. Bearer peer credentials are accepted only at `/sym/v1/operations` and never
authorise ordinary API calls. Profile choice: nested remote calls are refused inside an inbound
SYM operation (one cross-server hop); local nested hook execution is bounded by `maxHookDepth`
(default 8). The dispatcher is shared by client routes, hook helper and inbound SYM operations.

### 5.5 Hook-side interface (Python hooks)

Injected global for trusted Python hooks (not JavaScript hooks):

```python
entity.get(target_id)                              # -> public projection dict
entity.patch(target_id, patch_document)            # -> public projection dict after commit
entity.invoke(target_id, hook_name, params=None)   # -> hook result (or {"status": "ok"})
```

Success returns the operation body (2xx). Failure raises `EntityError(status, body)` with
`.status`, `.body`, `.msg`, `.code` (e.g. `EntityError 403 [PATCH_PRIVATE_FORBIDDEN]: …`).
The hook cannot choose a principal or endpoint; context comes from the server (`hookPrincipal`,
`admin=False`; inbound/hook trace and `inbound` inherited). The same hook source runs unchanged in
local and remote trials.

### 5.6 Logging

Both ends emit structured lines on the `morpheus.sym` logger with `trace`, `request`, `from`, `to`,
`target`, `operation`, `route` and `status` (and duration). Request payloads, private fields and
credentials are never logged. Trace/request IDs are correlation metadata, not an idempotency or
exactly-once guarantee.

## 6. Experiment and evidence

Two disposable Morpheus processes on loopback with distinct server ids, stores, secrets and ports.
Fixture: **S** (`urn:uuid:11111111-…`, Shipment) on Alpha with hook `flightDelay` calling
`entity.invoke(obj.packaging, "receiveDelay", …)`; **P** (`urn:uuid:22222222-…`, Packaging) with
`thresholdMinutes` 60, `lastDelayMinutes` 0, `handlingRequested` false, hook `receiveDelay`; P's
ACL grants read/write to `owner`, `hook` and `sym:alpha` (equivalent local/remote rights; **no**
`acl.private` — so the peer can patch public fields but not private state). Same client sequence:
GET P via Alpha; PATCH P (`test /version=1`, replace `description`); invoke S.flightDelay 30 then
90; direct and Alpha reads.

```bash
.venv/bin/python -m pytest -q                 # 104 passed
.venv/bin/python examples/sym_two_server.py   # local and remote trials, summary JSON
```

Observed 18 Dec 2026: normalized results and final state identical in trials L and R; P on Alpha
only in L, on Beta only in R; 0 SYM exchanges in L; 5 correlated SYM exchanges in R; P
`lastDelayMinutes` 30→false, 90→true; `executions` 2; `version` 2 after PATCH with private hooks,
ACL and extra fields intact. The review's private-state check is in the integration test: remote
PATCH attempts on `_private` owner, ACL, hook code, `test` and new private fields all return 403
`PATCH_PRIVATE_FORBIDDEN` and leave the stored object unchanged; an explicit `acl.private` grant
(tested in-process) permits the same change.

### Acceptance coverage

| ID | Coverage |
|---|---|
| T01 | 78 reconciled baseline tests pass unchanged; `sym.enabled` false untouched; `test_sym_disabled_by_default` |
| T02 | `test_peer_unavailable_and_restart_persistence` (restart Alpha, same `from` id accepted by Beta, route works) |
| T03 | baseline suite + local trial + PATCH tests |
| T04 | trials compare public projection; no `_private`; `test_inbound...` public body |
| T05 | PATCH through Alpha in both trials; private/extra preserved; remote private PATCH refused unless granted |
| T06 | remote invoke via S hook; execution count; direct Beta read; P absent from Alpha |
| T07 | local/remote trials compared field by field; both thresholds; unchanged application/hook source |
| T08 | no-route 404; missing-on-authority remote 404 repeated (route retained); no shadow file |
| T09 | peer stopped → 503, `effect: none`, no retry/shadow; unit timeout → 504, `effect: unknown` |
| T10 | missing/wrong credential 401; wrong sender/recipient 400; wrong protocol/operation |
| T11 | source outbound policy 403 `SYM_FORBIDDEN`; receiver scope 403; ACL 403; private authority 403; no mutation |
| T12 | `X-Actor` claims ignored at receiver; envelope identity checked against authenticated peer; no endpoint input |
| T13 | local+routed conflict 409 (outbound and inbound); remote PUT/DELETE 400; no dual hosting |
| T14 | nested forwarding inside inbound refused (400, no second hop); malformed/mismatch/redirect 502; unsupported op 405 |
| T15 | shared trace/request IDs in logs; secrets, private values and hook source absent |

## 7. Deviations, limits and remaining questions

- **PATCH private governance scope**: explicit `acl.private` grants private authority; the
  authenticated local owner credential is administrator. There is no general per-property policy
  language, class/ontology processor or per-principal policy administration API. SPEC-6 A11–A17
  as a complete set are not claimed; the specific review requirement (peer with public write
  cannot change `_private`, ACLs or hooks without explicit private authority) is enforced and
  tested.
- **PUT** now follows the reconciled E01 behaviour: omitted populated `_private` is preserved;
  explicit `_private` replaces whole; no remote PUT.
- **Phase 1 delegation only**: remote authorization uses the configured peer service principal;
  per-user identities are not propagated. `X-Actor` remains an unverified dev assertion locally.
- **No cryptography beyond bearer secrets**: no mTLS, signed requests/objects, key rotation or
  replay controls; plain HTTP restricted to loopback, HTTPS elsewhere uses the platform trust
  store. Routes remain static operator configuration; **SYM-02 dynamic resolution is not started**.
- **Single hop**: nested remote calls are refused inside inbound operations; local hook depth is
  capped. No distributed transactions, replication, authority transfer, remote create/delete/PUT,
  remote collections/search/slug resolution, media/history federation, discovery or background
  retries.
- **Protected-field round-trip**: PATCH rejects modification of `@id`, `version`, `lastModified`,
  `@type` and `@context` even when unchanged; `test` may read them. The owner accepted this.
- **Test deployment only**: keep SYM behind the experimental profile; do not expose the
  trusted-hook runtime to untrusted peers.

## 8. Deployment notes (controlled test instances)

Two independent Morpheus processes on one host suffice for SYM-01; loopback HTTP is permitted for
the test. The 18 Dec test deployment used this shape on the VPS as `m2` and `m3`, ports
8002/8003, not exposed publicly.

1. Copy this directory (without `.venv`, tests, data) to e.g. `/srv/morpheus/sym`; create a venv
   and install `requirements.txt`.
2. Create two separate data directories and `config.json` files: each its own `serverId` UUID,
   `storage_path`, port, strong `dev_api_key`, and a peer entry describing the other server and
   its `credentialRef`/`inboundCredentialRef` environment variable names. Put the two secrets in
   a root-readable `EnvironmentFile` referenced by each unit; no secrets in JSON or shell history.
3. Run each as `python server.py --config <file> --host 127.0.0.1 --port <port>` under a service
   user with write access only to its own `data` directory (mirror `morpheus-m1.service`).
4. Provision S on the Alpha authority and P on the Beta authority through each ordinary API. They
   are disposable; delete and recreate for a clean trial; never point these instances at a
   production object store or share a `serverId`.
5. `python examples/sym_two_server.py` reproduces the experiment locally; the same operations can
   be sent to the deployed instances with Alpha's base URL and `X-API-Key` for writes
   (`X-Actor: owner` for the fixture P ACL).
