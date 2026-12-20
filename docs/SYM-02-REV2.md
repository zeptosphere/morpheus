# SYM-02 specification — Revision 2

**Status: implemented experimentally in Morpheus, opt-in and disabled by default.**
Revision 2 generalises the dynamic introduction mechanism of [SYM-02](SYM-02.md): entities and
applications can establish relationships across known entity spaces without adding each entity
ID to server configuration. The earlier SYM-01 static peer protocol and the SYM-02 Messenger
experiment remain supported. The operator guide is [SYM.md](SYM.md); the implementation record
is [SYM-02-REV2-REPORT.md](SYM-02-REV2-REPORT.md).

## 1. Principles

SYM keeps three identities separate:

| Concept | Meaning |
|---|---|
| **Entity identity** | The permanent URN of the object (`urn:uuid:...` or another exact colon-containing ID). |
| **Authority identity** | The persistent `serverId` of the responsible Morpheus instance. |
| **Network endpoint** | The base URL at which a peer can be contacted, held in the peer directory. |

A resolution record stores only the entity identity and the authority identity. Moving an
authority to another endpoint changes its peer entry; individual entity routes remain valid.

SYM is a network of **known entity relationships**, not a global entity discovery or search
engine. A reference that has not been verified through an authenticated exchange never creates
or overwrites a trusted route.

## 2. Generic entity introduction

An application, SDK caller or trusted entity hook supplies a reference:

```json
{"id": "urn:uuid:6d73beb0-...", "authority": "a970ae28-55f4-47b5-b70f-4772a1bfc2d3"}
```

The local server (`POST /sym/v2/introduce`, or the governed hook helper) treats the reference as
a request to establish **resolution**, not permission:

1. **Validate the local reference.** The entity ID must be an exact colon-containing ID of at
   most 2048 characters; the authority must be a UUID and must not equal this server. The
   authority must be a configured peer with `protocol: "sym/2"`. The caller (`operator` or
   `hook`) must be listed in that peer's outbound `callers`. The reference must not collide with
   a local object, a static SYM-01 route, or a different existing route; configured `maxRoutes`
   capacity applies. Existing identical generic introductions are idempotent.
2. **Verify with the authority.** The server performs an authenticated peer request to the
   configured endpoint of the claimed authority (`POST /sym/v2/verify`): the envelope names this
   server as `from`, the authority as `to`, the exact `entityId`, and the claimed `authorityId`.
   The authority authenticates the peer credential, checks that `from` is that peer, `to` and
   `authorityId` are its own `serverId`, that the exact ID exists in its local storage, and that
   the ID does not have a conflicting route. It answers with a minimal verification record:
   `{"verified": true, "entityId": "...", "authorityId": "..."}`. No entity content, private
   field, ACL, endpoint or credential is returned. A missing entity is `404 SYM_NOT_FOUND`; a
   claim naming another authority is `409 SYM_AUTHORITY_MISMATCH`. The verification is read-only
   and never creates a route.
3. **Check conflicts again and persist the admitted resolution record.** After the exchange the
   server re-checks local/static/route conflicts and capacity, then atomically stores a route
   record (`kind: "entity"`, `source: "verified-introduction"`, `state: "active"`, authority ID,
   introduced/verified timestamps). No grant or permission record is created. A failed or
   malformed verification writes nothing and leaves any existing route untouched.
4. **Use the URN.** After success, ordinary operations (`get`, `patch`, `invoke`) need only the
   entity URN; the route supplies the authority, the peer directory supplies the endpoint and
   credential.

The mechanism is independent of entity type: any object that exists at the authority can be
verified. It uses no new cryptographic infrastructure; the existing mutually-configured peer
directory and HTTPS/loopback transport are the trust anchor.

## 3. Resolution separated from authorization

Every later operation passes three independent checks:

| Layer | Question | Mechanism |
|---|---|---|
| **Resolution** | Where does this entity reside? | Local object first; exact static `sym.routes`; admitted dynamic route (generic `entity` or Messenger scope). No route means normal 404; no remote search. |
| **Peer policy** | May these servers communicate for this operation? | `sym.peers[authority].outbound` (caller, targets, operations, hooks) at the requester; `sym.peers[requester].inbound` (targets, operations, hooks) at the authority. |
| **Entity authorization** | May this authenticated principal do this to this entity? | Existing object ACL (`_private.acl` read/write), Messenger room participant/scope checks and hook restrictions. |

**Recording a route does not grant access.** A generic route only resolves; the operation is
refused unless peer policy permits the caller/operation/hook *and* the authority's entity
authorization permits the peer principal. A peer principal (`sym:...`) is still an ordinary
restricted principal; caller delegation is not introduced.

### Peer-level policies without per-ID listing

`targets` in both `inbound` and `outbound` policy may be either:

- an exact list of entity IDs (restrictive, unchanged from SYM-01); or
- the single wildcard `"*"` — allow any exact ID that resolves to this peer, still bounded by
  `operations`, `hooks`, `callers`, route verification and the entity's own authorization.

`"*"` does not bypass entity authorization, does not allow unverified IDs (they have no route),
does not allow operations outside the listed operations/hooks, and cannot be mixed with exact
IDs. Exact-ID lists remain available and take effect as before. Messenger `admit`/`export`
policies and time-limited grants are unchanged and still govern room/message dynamic grants.

## 4. Route management

- **Storage.** Resolution routes and grants are persisted in separate SQLite tables with
  indexes on `routes.entity_id` (primary key), `authority_id`, `scope_id`, `state`, and on
  `grants(entity_id)`, `(authority_id, recipient_server_id)`, `scope_id`, `state`. They live in
  `<storage_path>/sym-02.db`; records contain only IDs, kind, scope, lifecycle timestamps and
  provenance — no endpoints, credentials, content or private fields. A legacy
  `<storage_path>/sym-02.json` is migrated once on startup and renamed `sym-02.json.migrated`.
- **Capacity.** `sym.dynamic.limits` remains configurable: `maxRoutes` (default 1000), configured
  in the range 1–100000; `maxRoutesPerScope` (default 500); `maxIntroductionsPerRequest`
  (default 100); `maxGrantLifetimeSeconds` (default 86400). The generic introduction path checks
  `maxRoutes` under the store lock; idempotent introductions do not consume capacity. Resource
  protection is not removed or disabled; an administrator raises limits deliberately in config.
- **Idempotency and conflicts.** Repeating a verified generic introduction for the same route is
  idempotent (`created: false`). A local object, static route, route to another authority or
  different kind is a `409 SYM_ROUTE_CONFLICT`; capacity exhaustion is `409
  SYM_INTRODUCTION_REJECTED`. Nothing is overwritten.
- **Persistence.** Route records survive server restarts; moving the authority endpoint requires
  only the peer entry's `endpoint` change, not individual entity routes.
- **Managed removal.** `POST /sym/v2/forget` (local owner credential) removes resolution records
  matching `entityId`, `authorityId`, `kind`, `scopeId` or `state`; it returns the removed IDs.
  Grants are managed independently (`/sym/v2/revoke`): forgetting a route stops resolution but
  does not delete grants, and revoking a grant blocks access but does not delete a route.
- **Backward compatibility.** Existing SYM-01 static routes/peers and the Messenger SYM-02
  experiment (room invitation/message grants, expiry, revocation, mailbox admission) continue
  to use their existing rules. Messenger routes/grants are unchanged by generic introductions.

## 5. Interfaces

### HTTP

| Endpoint | Authentication | Purpose |
|---|---|---|
| `POST /sym/v2/introduce` | Local owner credential | Body `{entityId, authorityId}` (aliases `id`, `authority` accepted). Verify at the configured authority and persist a generic route. |
| `POST /sym/v2/reference` | Local owner credential | Body `{entityId}`. Return the shareable reference `{id, authority}`: this server's `serverId` for a local entity, or the routed authority for an entity resolved remotely. Identity explicitly does not grant access. |
| `POST /sym/v2/verify` | Peer bearer credential | Authority-side verification used by `/sym/v2/introduce`. Envelope `{protocol:"sym/2", requestId, from, to, entityId, authorityId}`. Response `{protocol, requestId, status, body}`. |
| `POST /sym/v2/forget` | Local owner credential | Remove resolution record(s) matching at least one of `entityId`, `authorityId`, `kind`, `scopeId`, `state`. Returns `{"removed":[...]}`. |
| `POST /sym/v2/operations` | Peer bearer credential | Existing SYM-02 operations; generic routes omit `grantId`, Messenger grants include it. |
| `POST /sym/v2/introductions`, `/sym/v2/invitations`, `/sym/v2/revoke` | Peer / local owner | Existing SYM-02 Messenger exchange, unchanged. |

`/sym/v2/introduce` and `/sym/v2/forget` require the local owner credential; a hook reaches the
introduction path only through the governed hook helper, never by choosing an endpoint,
credential or route table. Nested introductions from inside an inbound peer operation are
refused (`400 SYM_UNSUPPORTED`).

### Python SDK

```python
space = EntitySpace(base_url, api_key=...)
entity = space.get(entity_id)                        # only the URN is needed
reference = entity.reference()                       # {"id": urn, "authority": serverId}
result = space.introduce(reference)                  # also introduce(entity_id, authority_id)
space.patch(entity_id, patch_document)
space.invoke(entity_id, "someHook", params)
```

The SDK sends only `{entityId, authorityId}` (or `{entityId}` for a reference request) to its
own server; it never manages endpoints, peer credentials or routing tables. A remote entity
resolved through the local server reports its real authority in `reference()`, not the local
server's identity; a locally held entity reports the local `serverId`.

### Governed hooks (Python)

```python
def run(obj, params, save, load, delete):
    result = entity.introduce(params["target"], params["authority"])
    remote = entity.get(params["target"])
    return {"introduced": result, "remote": remote}
```

`entity.introduce(entity_id, authority_id)` follows the same verification, conflicts, capacity
and persistence path with the hook's restricted principal (`hook` must be in the peer's outbound
`callers`). Failure raises `EntityError` with the HTTP status and SYM code.

## 6. Out of scope

No global URN registry, broadcast search, federated collection query, automatic server
discovery, multi-hop routing, individual entity migration or authority transfer, or new
cryptographic identity infrastructure. The existing manually configured peer directory is the
trust and address directory. Verification exposes only existence and authority identity to an
already-configured peer; it does not expose entity content or ACLs.

## 7. Acceptance and breaking changes

Acceptance scenarios and verification results are recorded in
[SYM-02-REV2-REPORT.md](SYM-02-REV2-REPORT.md). The reproducible demonstration is
`examples/sym02_rev2_two_server.py`.

**Breaking changes:** state storage moves from `<storage_path>/sym-02.json` to
`<storage_path>/sym-02.db`; an existing JSON state file is migrated automatically and renamed
`sym-02.json.migrated`. Existing HTTP endpoints, SDK methods, config keys and Messenger flows
are otherwise unchanged; `targets: ["*"]` is a new accepted policy value and exact lists remain
valid. No existing ACL, grant or principal rule is weakened.
