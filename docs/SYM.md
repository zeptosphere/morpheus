# SYM — server-to-server entity exchange

**Status: experimental, opt-in, disabled by default.** SYM-01 (static peers and routes) and
SYM-02 Revision 2 (generic verified entity introductions, plus the earlier Messenger grants and
adapter) are part of the Morpheus server and ship with the Quickstart, but nothing is enabled
until the operator configures `sym.enabled: true` and a peer registry. The specification is
[SYM-02-REV2.md](SYM-02-REV2.md); the historical reports are [SYM-01](SYM-01.md) and
[SYM-02](SYM-02.md); this page is the operator and developer entry point.

## What SYM is

SYM lets one Morpheus server perform a governed `get`, `patch` or `invoke` on an entity held
by another server, using the exact canonical entity ID. The authority server keeps the object
and decides access; the requesting server does not copy, mirror or own it.

- **One authority per exact ID.** There is no global registry, discovery broadcast, type or
  slug query across servers, prefix routing, multi-hop routing, relocation, replication or
  distributed transaction.
- **Exact IDs only.** Slugs and aliases are local. Remote references must be colon-containing
  IDs (`urn:uuid:...` or another routed scheme).
- **Governed operations.** `get`, `patch` (RFC 6902, same private-field rules as local) and
  `invoke` (a named Python hook) are the only operations. Remote object create/delete and
  remote full-view requests are not supported.
- **No retries.** SYM has one deadline and returns explicit outcomes. A mutation or invoke
  that may have crossed the wire reports `effect: "unknown"` on timeout or protocol failure;
  a failure before sending reports `effect: "none"`. Request and trace IDs are correlation
  metadata, not an exactly-once guarantee.
- **Opt-in per server and per peer.** A server with SYM disabled behaves exactly as before
  and returns 404 for `/sym/v1/operations`.

## The two layers

| Layer | What it adds | Wire surface |
|---|---|---|
| **SYM-01** | Static peer registry, static operator routes, peer authentication, per-peer inbound/outbound scope, hook `entity` helper | `POST /sym/v1/operations` |
| **SYM-02 (Revision 2)** | Verified generic entity introductions/resolution, plus the earlier dynamic grants for Messenger rooms and messages (recipient admission / authority export policy, invitations, revocation) | `POST /sym/v2/operations`, `POST /sym/v2/introduce`, `POST /sym/v2/verify`, `POST /sym/v2/reference`, `POST /sym/v2/forget`, `POST /sym/v2/introductions`, `POST /sym/v2/invitations`, `POST /sym/v2/revoke` |

A peer entry chooses `"protocol": "sym/1"` (default) or `"protocol": "sym/2"`. SYM-01 rules
are unchanged for `sym/1` peers. A `sym/2` operation without a `grantId` uses static SYM-01
inbound scope; with a `grantId` the authority validates the dynamic grant and scope rules.

## Configuration

Add a `sym` object to the server configuration (`config.json`). `config.example.json` carries
a disabled placeholder:

```json
"sym": {
  "enabled": false,
  "serverId": "",
  "peers": {},
  "routes": {},
  "dynamic": {"enabled": false}
}
```

A two-server example without secrets is in
[`examples/sym02/alpha.config.json`](../examples/sym02/alpha.config.json) and
[`examples/sym02/beta.config.json`](../examples/sym02/beta.config.json); the repeatable runner is
[`examples/sym02_two_server.py`](../examples/sym02_two_server.py).

### Core fields

| Field | Meaning |
|---|---|
| `enabled` | Boolean; SYM is off unless true. |
| `serverId` | Persistent logical UUID for this server. Required when enabled; must be unique across peers and cannot equal a peer ID. |
| `timeoutSeconds` | One deadline for a remote exchange (default 5). |
| `maxRequestBytes`, `maxResponseBytes` | Size caps (default 1000000 each). |
| `peers` | Map of peer UUID → peer entry (below). |
| `routes` | Static map of exact entity ID → authority peer UUID. Routes are operator configuration and survive restarts. |
| `dynamic` | SYM-02 settings; omitted or disabled keeps SYM-01 behaviour. |

### A peer entry

```json
"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb": {
  "endpoint": "https://m2.example.org",
  "credentialRef": "ALPHA_TO_BETA_SECRET",
  "inboundCredentialRef": "BETA_TO_ALPHA_SECRET",
  "principal": "sym:beta",
  "protocol": "sym/2",
  "inbound":  {"targets": [], "operations": [], "hooks": []},
  "outbound": {"callers": ["operator", "hook"], "targets": [], "operations": [], "hooks": []}
}
```

- `endpoint` is a base URL only: `https` anywhere with normal certificate verification, or
  plain `http` on loopback only. No path, query, fragment or credentials; redirects are refused.
- `credentialRef` names the environment variable holding the secret this server sends;
  `inboundCredentialRef` names the secret the peer sends to this server. Secrets are at least
  16 characters, unique per peer and direction, and must not equal the developer API key.
  **Never put secrets in `config.json`, the object store, logs or git; use environment
  variables.** The server reads them from `os.environ` at startup — e.g. `sym.env` or the
  service's environment file (mode 0600 on the server).
- `principal` is the restricted local ACL principal used for inbound operations from that
  peer. The authenticated peer ID is the identity; the envelope `from` is never trusted as
  identity and `X-Actor` is not used.
- `inbound` / `outbound` scopes list `targets` (exact entity IDs, or the single wildcard
  `"*"` which permits any exact ID resolving through this peer while still bounded by the
  operation/hook/caller lists), `operations`
  (`get`, `patch`, `invoke`), `hooks` (named hooks allowed for `invoke`) and, for outbound,
  `callers` (`operator`, `hook`). An empty scope allows nothing.
- `protocol`: `"sym/1"` (default) or `"sym/2"`; dynamic policy requires `sym/2`.

### SYM-02 dynamic settings

```json
"dynamic": {
  "enabled": true,
  "clockSkewSeconds": 0,
  "limits": {
    "maxIntroductionsPerRequest": 100,
    "maxRoutes": 1000,
    "maxRoutesPerScope": 500,
    "maxGrantLifetimeSeconds": 86400
  },
  "peers": {
    "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb": {
      "admit": {
        "kinds": ["room-invitation", "room-message"],
        "callers": ["operator"],
        "operations": ["get", "invoke"],
        "hooks": ["listMessages", "sendMessage"],
        "mailbox": "urn:uuid:aaaa0000-0000-4000-8000-000000000001"
      },
      "export": {
        "kinds": ["room-invitation", "room-message"],
        "operations": ["get", "invoke"],
        "hooks": ["listMessages", "sendMessage"],
        "maxGrantLifetimeSeconds": 3600
      }
    }
  },
  "messenger": {
    "enabled": true,
    "local": {"operator": "Alice"},
    "peers": {"bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb": "Bob"}
  }
}
```

- **`admit`** is the recipient-side policy: which kinds may be introduced, which local callers
  may use the admitted route, the operation/hook ceiling and the single local mailbox bound to
  room invitations. One mailbox per peer binding; an incoming envelope cannot name a mailbox.
- **`export`** is the authority-side ceiling for what may be offered to that peer, including
  the maximum grant lifetime.
- `messenger.local` maps the trusted local principal to one participant name for rooms hosted
  here; `messenger.peers` maps an inbound peer to its participant name. A caller-supplied sender
  field is rejected.
- Generic entity introductions do not use `dynamic.peers[].admit/export` (those Messenger
  ceilings are unchanged): they use `sym.peers[].outbound/inbound` with exact targets or `"*"`.
  The `dynamic` block only needs `enabled: true` and `limits`; Messenger additionally configures
  `dynamic.peers` and `messenger`.
- Routes and grants are stored per server in two indexed SQLite tables in
  `<storage_path>/sym-02.db` (separate from `objects/`; never exposed as an object). Route
  records hold `entityId`, `authorityId`, `kind` (`entity`, `room-invitation`, `room-message`),
  `scopeId`, source/state and lifecycle/verification timestamps. Grant records hold `entityId`,
  `authorityId`, `recipientServerId`, `scopeId`, `kind`, `operations`, `hooks`, `issuedAt`,
  `expiresAt`, `state`. No endpoint, credential, object content or message text is written
  there. A legacy `sym-02.json` is migrated once at startup and renamed `sym-02.json.migrated`.

## Resolution and authorization

1. **Local first.** Resolution uses the ordinary local rules (exact ID, then alias; slug for
   colonless references). A local object whose `@id` is also in `routes` fails closed with
   **409 `SYM_ROUTE_CONFLICT`**.
2. **Remote only for exact IDs.** With no local object, an exact colon-containing ID may match
   a static route (`routes`), then an admitted dynamic route. Slugs, aliases and type queries are
   never remote.
3. **Inbound is exact.** An inbound SYM operation resolves only by exact local ID; no aliases,
   slug fallback or forwarding. If that local object is also registered in `routes`, the inbound
   operation is refused with 409 `SYM_ROUTE_CONFLICT` before authorization or execution.
4. **Authorization stack.** The layers are independent: **resolution** (local object → static
   route → admitted dynamic route), **peer policy** (`sym.peers` inbound/outbound caller, target,
   operation/hook scope, or the Messenger admit/export ceilings), and **entity authorization**
   (existing object ACL and, for Messenger, room participant membership). A generic route
   (`kind: "entity"`) requires the peer policy target match (exact or `"*"`) on both sides and
   the authority's entity ACL; recording the route grants nothing. Messenger routes require a
   valid `grantId` and their dynamic policy ceilings; static peer inbound scope is not required
   when a valid `grantId` is used.
5. **One hop.** Nested remote calls inside an inbound SYM operation are refused with 400
   `SYM_UNSUPPORTED`. Local nested hook calls are bounded by `maxHookDepth` (default 8).

### Static routes and out-of-profile writes

- Route map: entity ID → authority peer ID. Unknown target with no route → ordinary 404.
  Known route with a missing/unavailable peer → 503 `SYM_UNAVAILABLE`.
- PUT to a routed ID that is not local → 400 `SYM_UNSUPPORTED`; PUT/DELETE to a local ID that
  is also routed → 409 `SYM_ROUTE_CONFLICT`; remote full view → 400 `SYM_UNSUPPORTED`.
- Raw hook `load`/`save`/`delete` remain local.

### Generic entity introduction (Revision 2)

1. A local owner, the Python SDK or a Python hook supplies `{entityId, authorityId}` to
   `POST /sym/v2/introduce` (`space.introduce(entity_id, authority_id)` /
   `entity.introduce(entity_id, authority_id)`). The server checks that the authority is a
   configured `sym/2` peer, the caller is allowed, and there is no local object, static route or
   conflicting route; capacity (`maxRoutes`) is checked.
2. The server performs an authenticated `POST /sym/v2/verify` to that peer's configured
   endpoint. The authority checks the peer credential, sender/recipient, that the claimed
   authority is its own `serverId`, that the exact ID exists locally and that it is not
   conflict-routed. It returns only `verified`, `entityId`, `authorityId` — never content or ACL.
3. On success the requester re-checks conflicts and persists a route record (`kind: "entity"`,
   `source: "verified-introduction"`, `state: "active"`, timestamps) atomically. No grant is
   created. Repeating the same introduction is idempotent; a failed or mismatched verification
   writes nothing. No route is written on the authority.
4. `Entity.reference()` / `space.reference(id)` returns the shareable `{id, authority}`
   (`space.introduce(reference)` accepts it). A remote entity resolved through the local server
   reports the real authority, not the local server; sharing identity does not grant access.
5. Subsequent `get`, `patch` and `invoke` need only the URN. The authority's entity ACL and
   peer policies still decide access; the peer principal remains restricted. Forgetting a route
   is `POST /sym/v2/forget` with at least one filter (`entityId`, `authorityId`, `kind`,
   `scopeId`, `state`); grants are managed independently with `/sym/v2/revoke`.

The full specification, including verification envelopes and conflict rules, is
[SYM-02-REV2.md](SYM-02-REV2.md).

### Messenger dynamic introductions

- An authority invites a peer to a room with `POST /sym/v2/invitations` (local owner
  credential): body `{"room": "<MessageRoom id>", "peer": "<peer uuid>",
  "ttlSeconds": <optional>, "grantId": "<optional>"}`. It checks the local room, its
  `participants`, the peer export policy and the mapped participant, stores an inbound
  `room-invitation` grant and sends the introduction envelope to `/sym/v2/introductions`.
- The recipient validates peer authentication, sender/recipient, record shape, kind/operation/
  hook ceilings, expiry and lifetime ceiling, local-object conflict, existing route/grant
  consistency, limits and mailbox binding. Admission is **all-or-nothing** for the batch;
  success appends the room to the local `Mailbox.rooms` and commits route + grant in one batch.
  Replays with the same `grantId` are idempotent; a revoked grant cannot be revived; an
  inconsistent replay is 409. An explicit rejection revokes the pending inbound grant and
  returns 409 `SYM_INTRODUCTION_REJECTED`.
- During room operations, the Messenger adapter issues `room-message` introductions for
  `listMessages` pages and newly created messages (`operations: ["get"]`, `hooks: []`,
  `scopeId` = the admitted room). A recipient accepts a message introduction only for an ID in
  the documented operation result; any other ID rejects the batch with
  `_symIntroductionFailure`. The mutation is not rolled back or retried.
- Revoke locally with `POST /sym/v2/revoke` (owner credential) using `grantId` or any of
  `scopeId`, `entityId`, `kind`, `authorityId`, `recipientServerId`. Marked grants are refused
  immediately with `SYM_GRANT_REVOKED`; in-flight operations are not cancelled. Removing a room
  participant blocks the room and dependent messages at the authority even before expiry. A
  recipient may revoke its own outbound grants without notifying the authority.

### Wire protocol summary

- `POST /sym/v1/operations` — SYM-01 envelope: `protocol: "sym/1"`, UUID `requestId` and
  `traceId`, `from`, `to`, `target`, `operation` in `get|patch|invoke`, shape-checked `args`.
  Response: `{"protocol":"sym/1","requestId":...,"status":<int>,"body":...}` with matching HTTP
  status.
- `POST /sym/v2/operations` — the same plus optional `grantId`; `protocol: "sym/2"`; response
  may include `introductions`. Validation order: grant/server/peer/entity/operation/hook/kind
  ceiling, revoke, expiry, scope/membership, then the ordinary local handler.
- `POST /sym/v2/introduce` — local owner action for a generic reference `{entityId, authorityId}`;
  `POST /sym/v2/reference` — local owner shareable `{id, authority}` reference (real authority
  for remote entities); `POST /sym/v2/verify` — peer-authenticated authority verification;
  `POST /sym/v2/forget` — local owner removal of route records.
- `POST /sym/v2/introductions` — inbound Messenger introduction envelopes;
  `POST /sym/v2/invitations`; `POST /sym/v2/revoke` — local owner actions.
- Peer bearer credentials are accepted only at the `/sym/...` endpoints and never authorize
  ordinary API calls. There are no redirects and no automatic retries.
- Errors use existing object statuses where applicable and safe codes: `SYM_PROTOCOL_ERROR`
  400/502, `SYM_UNSUPPORTED` 400/405, `SYM_FORBIDDEN` 403, `SYM_UNAVAILABLE` 503, `SYM_TIMEOUT`
  504, `SYM_ROUTE_CONFLICT` 409, `SYM_INTRODUCTION_REJECTED` 409/400, `SYM_GRANT_EXPIRED` 403,
  `SYM_GRANT_REVOKED` 403, `SYM_AUTHORITY_MISMATCH` 409, `SYM_NOT_FOUND` 404,
  `SYM_VERIFICATION_FAILED` (authority refused the verification). Expiry or revocation is an
  authorization failure, never a lookup at another authority.

### Hook helper (Python hooks)

Trusted Python hooks receive a governed `entity` global (JavaScript hooks do not):

```python
entity.get(target_id)                              # -> public projection dict
entity.patch(target_id, patch_document)            # -> public projection dict after commit
entity.invoke(target_id, hook_name, params=None)   # -> hook result, or {"status": "ok"}
entity.introduce(entity_id, authority_id)          # -> {"verified": true, ...} (SYM-02 R2)
```

Success returns the operation body (2xx); failure raises `EntityError(status, body)` with
`.status`, `.body`, `.msg` and `.code`. A hook cannot choose a principal or an endpoint; the
server supplies the context (`hookPrincipal`, `admin=False`, inherited trace/inbound context).
The same hook source runs unchanged for local and remote targets. Raw `load`/`save`/`delete`
in hooks remain local.

## Operator notes

**Enabling SYM (two servers, minimal)**

1. Choose a persistent UUID for each server and swap them as `serverId` and peer IDs.
2. Generate two distinct 32+ character secrets per pair: one for A→B, one for B→A. Put them in
   the environment named by `credentialRef` (outbound) and `inboundCredentialRef` (inbound):
   A's environment holds A→B and the secret B→A sends; B's holds the reverse. Keep the file
   0600 and out of git.
3. Give each peer an `endpoint` reachable from the other (HTTPS, or loopback HTTP for local
   tests) and a restricted `principal` (e.g. `sym:beta`).
4. Set `routes`/scopes for static SYM-01 targets, or `dynamic` policies for SYM-02. For generic
   introductions use peer policy `targets: ["*"]` (or an exact list) plus the operations/hooks
   and callers you allow; for Messenger configure `dynamic.peers[].admit/export`. Start
   restrictive and widen deliberately.
5. Restart the servers. Check `/health/ready`; confirm a request with no route still gives 404
   and a configured but unavailable peer gives 503. Read `morpheus.sym` log lines: they carry
   `trace`, `request`, `from`, `to`, `target`, `operation`, `route` and `status` — never
   payloads, private fields or credentials.
6. Rotate a secret by changing both sides' environment values together; restart both. A
   mismatched or missing secret is 401 at the peer and never falls back to another credential.

**Dynamic grants**

- Invite with `POST /sym/v2/invitations`; the response and the recipient's state can be checked
  in `<storage_path>/sym-02.db` (read-only diagnosis; do not hand-edit while running).
- Grants have explicit `expiresAt`; the default maximum lifetime is 86400 seconds server-wide
  and can be reduced per peer by `export.maxGrantLifetimeSeconds` (the Messenger sample uses
  3600). The authority checks expiry strictly; admission rejects offers beyond the configured
  ceiling plus `clockSkewSeconds`.
- Revoke immediately with `POST /sym/v2/revoke`; removing a room participant also blocks the
  room and its messages at the authority.
- Messenger routes are retained after expiry/revocation for diagnostics and conflict checks;
  generic routes persist until removed with `POST /sym/v2/forget`. Retaining a route never
  grants access; peer policy and entity authorization decide that.

**Known limits (SYM-02)**

- Generic introductions resolve one exact entity at a time; traversing relationships
  (following a field that names another entity) still requires explicitly introducing each
  target, and there is no collection/type query across servers. Messenger dynamic introductions
  remain tied to the room adapter (`listMessages` / `sendMessage`).
- Messenger batch admission is whole-batch; narrowing an offer is rejection, not automatic
  reduction.
- No revocation notification: a recipient keeps its grant record until the authority denies it
  (`SYM_GRANT_REVOKED`). No per-user delegated identity: one participant per peer mapping.
- Offset pagination is not a snapshot cursor; the reference experiment assumes single-writer
  ordering. Hosted static Messenger apps that still use the earlier type-scan demo need
  migrating to mailbox/room-hook discovery — the server adapter and SDK example implement the
  SYM-02 path.
- Route/grant metadata is indexed SQLite (`sym-02.db`) with the existing configurable caps
  (`maxRoutes` 1000 by default, `maxRoutesPerScope`, `maxIntroductionsPerRequest`); a
  MongoDB-backed deployment needs equivalent persistence.
- No global registry, cross-server type/search/slug queries, prefix or multi-hop routing,
  relocation, replication, distributed transactions, remote create/delete or automatic failover.
- SYM-01/SYM-02 are experimental and opt-in; the stable Morpheus contract is unchanged.

## References and tests

- Specification: [SYM-02 Revision 2](SYM-02-REV2.md); implementation report:
  [SYM-02-REV2-REPORT.md](SYM-02-REV2-REPORT.md)
- Historical implementation reports: [SYM-01](SYM-01.md) · [SYM-02](SYM-02.md)
- Messenger app notes: [MESSENGER-APP.md](MESSENGER-APP.md)
- Sample configs and runner: `examples/sym02/alpha.config.json`, `examples/sym02/beta.config.json`,
  `examples/sym02_two_server.py`
- Code: `app/sym/{service,dispatcher,dynamic,admission,messenger,helper,context,errors}.py`
- Tests: `tests/test_sym.py`, `tests/test_sym_unit.py`, `tests/test_sym02.py`,
  `tests/test_sym02_unit.py`, `tests/test_sym02_revision2.py`, `tests/test_patch.py`
- Demo: `examples/sym02_rev2_two_server.py`
- Change history: `docs/CHANGELOG.md` (CH-007 SYM-02, CH-010 m2 deployment, CH-012/018 live ops)
