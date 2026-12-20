# SYM-02 — Dynamic entity introduction and resolution: implementation report

> **Revision 2 is current.** This page is the original SYM-02 Messenger/protocol implementation
> report, kept as history. Generic verified entity introductions, separate resolution and
> authorization, wildcard or exact peer policies, managed route removal and SQLite routing
> storage are specified in [SYM-02-REV2.md](SYM-02-REV2.md) and recorded in
> [SYM-02-REV2-REPORT.md](SYM-02-REV2-REPORT.md). Existing Messenger routes continue to work.


**20 December 2026 · experimental implementation candidate on branch `sym-02` (from `sym-01`
`b82a4c0`) · `docs/SPEC.md` remains SPEC-5 and is not amended**

This is the implementation and test report for the supplied SYM-02 specification (revision 0.1,
20 December 2026). SYM-02 is additive and disabled unless `sym.dynamic.enabled` is true. Static
SYM-01 routes, peer scopes and the stable SPEC-5 contract are unchanged.

## 1. Baseline and reconciliation

- Base: branch `sym-01` at `b82a4c0` — reconciled Morpheus baseline, SPEC-5 + errata E01,
  SPEC-6 draft 3 PATCH, SYM-01 (`app/sym/`, `/sym/v1/operations`).
- Baseline suite before changes: **104 passed**.
- Delivered changes are a clean additive set on `sym-02`; no stable Morpheus route or existing
  SYM-01 wire response was changed.
- Test suite after changes: **119 passed** (104 baseline + 12 `tests/test_sym02.py` two-server /
  placement / negative tests + 3 `tests/test_sym02_unit.py` configuration, envelope and transport
  guards).

The supplied Messenger (Dropbox `zeptosphere-python-sdk`) and the hosted Messenger app were
inspected. The hosted static app on m1 remains the earlier type-scan demo and was not cut over to
SYM-02; the experimental room/mailbox/hook path is implemented in the server adapter and the SDK
example (see §7).

## 2. Concepts and invariants as implemented

- Identity stays `@id`; no URL is embedded in an ID. A dynamic route record stores only IDs and
  provenance/lifecycle fields.
- **Discovery**, **resolution** and **authorization** remain separate:
  - discovery: local mailbox relationship (`Mailbox.rooms`) and room `messages` relationship;
  - resolution: static `sym.routes` then admitted dynamic route records, exact colon-containing ID
    only;
  - authorization: peer authentication, authority-side inbound grant, recipient-side outbound
    grant, local admission policy, existing ACLs, and room participant membership.
- Route and grant metadata are server-controlled, stored outside the object store and never
  writable by entity data or hook return values.
- Static routes take precedence; an introduction never overwrites a static route or an existing
  route to another authority (409 `SYM_ROUTE_CONFLICT` / `SYM_INTRODUCTION_REJECTED`).
- One authority per exact ID; no third-party referral, redirect, endpoint derivation or
  multi-hop routing. Nested remote forwarding remains refused.

## 3. Configuration (`sym.dynamic`)

Enabled per peer only; all peer IDs must exist in `sym.peers` and use `"protocol": "sym/2"`.
Static SYM-01 peers keep `"protocol": "sym/1"` (default). Existing SYM-01 configs without
`dynamic` behave exactly as before.

```json
"sym": {
  "enabled": true,
  "serverId": "<uuid>",
  "peers": {
    "<peer uuid>": {
      "endpoint": "http://127.0.0.1:5021",
      "credentialRef": "ALPHA_TO_BETA_SECRET",
      "inboundCredentialRef": "BETA_TO_ALPHA_SECRET",
      "principal": "sym:beta",
      "protocol": "sym/2",
      "inbound":  {"targets": [], "operations": [], "hooks": []},
      "outbound": {"callers": [], "targets": [], "operations": [], "hooks": []}
    }
  },
  "routes": {},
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
      "<peer uuid>": {
        "admit": {
          "kinds": ["room-invitation", "room-message"],
          "callers": ["operator"],
          "operations": ["get", "invoke"],
          "hooks": ["listMessages", "sendMessage"],
          "mailbox": "urn:uuid:<local mailbox id>"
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
      "peers": {"<peer uuid>": "Bob"}
    }
  }
}
```

- `admit` is the recipient-side admission policy: kinds, local callers permitted to use admitted
  routes, operation/hook ceiling, and the local mailbox bound to room invitations. One mailbox per
  peer binding; an incoming envelope cannot name a mailbox.
- `export` is the authority-side grant ceiling for that peer: kinds, operations, hooks and maximum
  grant lifetime.
- `messenger.local` maps the trusted local principal to the single participant name for rooms
  hosted here; `messenger.peers` maps an inbound peer to the single participant name on the room
  authority. A caller-supplied sender field is rejected; `X-Actor` does not select the local
  participant mapping.
- Sample configs without secrets: `examples/sym02/alpha.config.json`, `examples/sym02/beta.config.json`.
  Secrets come only from the named environment variables (≥16 characters, unique per direction,
  never the dev key; SYM-01 rules unchanged).

## 4. Persistent state model

Each server stores dynamic state in `<storage_path>/sym-02.json` (atomic temp-file + fsync + rename;
separate from `objects/`; loaded on start; never exposed as an object):

```json
{
  "version": 1,
  "routes": {
    "<entityId>": {
      "entityId": "...", "authorityId": "<peer uuid>", "scopeId": "...",
      "kind": "room-invitation | room-message", "state": "active",
      "source": "authenticated-introduction", "introducedAt": "<UTC>"
    }
  },
  "grants": {
    "<grantId>": {
      "grantId": "<uuid>", "entityId": "...", "authorityId": "<uuid>",
      "recipientServerId": "<uuid>", "scopeId": "...", "kind": "...",
      "operations": ["get", "invoke"], "hooks": ["listMessages", "sendMessage"],
      "issuedAt": "<UTC>", "expiresAt": "<UTC>", "state": "active | revoked"
    }
  }
}
```

The authority stores the inbound grant it issued; the recipient stores the admitted outbound grant
and the route. No endpoint, credential, object content or message text is written to this file.
Routes are retained after expiry/revocation for diagnostics and conflict checks; grants carry the
authoritative `active`/`revoked` state and `expiresAt`.

## 5. Protocol

All peer requests authenticate with the existing SYM-01 bearer peer credentials and use the
existing bounded, no-redirect, no-retry transport. A SYM-01-only peer is never sent a sym/2
envelope; static routes still use `/sym/v1/operations` and protocol `sym/1` unchanged.

### 5.1 Operations — `POST /sym/v2/operations`

Envelope: the SYM-01 fields plus optional `grantId`:

```json
{"protocol":"sym/2","requestId":"<uuid>","traceId":"<uuid>",
 "from":"<server uuid>","to":"<server uuid>","target":"<entityId>",
 "operation":"get | patch | invoke","args":{...},"grantId":"<uuid>"}
```

- With `grantId`: the authority validates the inbound grant (server/peer/entity/operation/hook,
  kind ceiling, revoke, expiry), then the room/membership scope rules, then dispatches the same
  local operation handler. Peer static inbound scope is not required for dynamic targets; the
  dynamic policy ceilings are.
- Without `grantId`: the existing static peer inbound scope is required (SYM-01 behaviour on a
  sym/2 peer).
- Response: `{"protocol":"sym/2","requestId":...,"status":...,"body":...,"introductions":[...]}`
  (`introductions` present only when non-empty and the operation succeeded). Errors from the
  operation use the envelope with matching HTTP status; malformed envelopes are rejected before
  execution with the SYM-01 error shapes.
- Remote response introductions are admitted only when the HTTP status is 2xx, the request ID and
  protocol match, the expected room (`scopeId == target` of the invoke) matches, and all records
  pass the recipient's admission rules atomically. On admission failure after a successful
  mutation the operation body is returned with an additive diagnostic
  `"_symIntroductionFailure": {"code": ..., "msg": ...}`; the mutation is not rolled back or retried.

### 5.2 Initial introduction — `POST /sym/v2/introductions`

Local explicit action (authority, owner credential only):

`POST /sym/v2/invitations` `{"room":"<MessageRoom id>","peer":"<peer uuid>","ttlSeconds":<optional>,"grantId":"<optional>"}`

checks the local room, its `participants`, the peer export policy and the mapped participant,
stores the inbound `room-invitation` grant, and sends:

```json
{"protocol":"sym/2","requestId":"<uuid>","from":"<authority uuid>","to":"<recipient uuid>",
 "introductions":[{"kind":"room-invitation","entityId":"<room id>","authorityId":"<authority uuid>",
   "grantId":"<uuid>","scopeId":"<room id>","operations":["get","invoke"],
   "hooks":["listMessages","sendMessage"],"expiresAt":"<UTC>"}]}
```

The recipient validates the envelope, sender/recipient, peer authentication, exact record shape,
kind/operation/hook ceilings, expiry and lifetime ceiling, local-object conflict, existing
route/grant consistency, limits, and the configured mailbox binding. On success it appends the
room ID to the local `Mailbox.rooms` and commits the route + grant in one batch. The response
`{"protocol":"sym/2","requestId":...,"status":...,"results":[{grantId, entityId, kind, accepted, status, code?, msg?}]}`
is all-or-nothing: any invalid record rejects the whole batch with no change. Duplicate or
repeated valid introductions are idempotent; a revoked grant ID cannot be revived; inconsistent
replay is rejected 409.

The explicit invitation action is the only way a new scope enters an admitted relationship.
Repeat with the same `grantId` is idempotent. If acknowledgement is lost the authority may retain
the pending inbound grant; an explicit rejection revokes it and returns 409
`SYM_INTRODUCTION_REJECTED`.

### 5.3 Message introductions during an operation

The Messenger room adapter (§7) appends `room-message` records with `operations: ["get"]`,
`hooks: []`, and `scopeId` equal to the already admitted room:

- `listMessages` introduces the message IDs in the returned page (reusing an existing active
  grant for that message, otherwise issuing a new one).
- `sendMessage` creates the message locally on the authority and introduces it in the same
  response.

IDs whose grant cannot be issued (scope route limit) are omitted from the page; a successfully
created message whose introduction could not be issued still returns its `messageId`, leaving
discovery to a later list (subject to the same limit). No hook return value is scanned for IDs or
routing instructions: the adapter computes the IDs itself and the server constructs every record.

On the recipient, every `room-message` introduction must name an entity ID that appears in the
documented successful operation result (`messageIds` or `messageId`); an introduction for any
other ID rejects the whole metadata batch with `_symIntroductionFailure`.

### 5.4 Revocation

`POST /sym/v2/revoke` (local owner credential, this server's grants) with `grantId` or any of
`scopeId`, `entityId`, `kind`, `authorityId`, `recipientServerId`. Marked grants are immediately
refused (`SYM_GRANT_REVOKED`); already executing operations are not cancelled. Removing a
participant from the room's `participants` blocks the room and all dependent message access on the
authority even before grant expiry. A recipient may revoke its own outbound grants locally; no
notification protocol is required.

### 5.5 Error codes

Inherited SYM-01 codes and statuses (`SYM_PROTOCOL_ERROR` 400/502, `SYM_UNSUPPORTED` 400/405,
`SYM_FORBIDDEN` 403, `SYM_UNAVAILABLE` 503, `SYM_TIMEOUT` 504, `SYM_ROUTE_CONFLICT` 409) plus:

| Code | Status | Meaning |
| --- | --- | --- |
| `SYM_INTRODUCTION_REJECTED` | 409 (400 malformed/batch limit) | record or batch rejected; conflicting/expired/missing policy or limit |
| `SYM_GRANT_EXPIRED` | 403 | grant `expiresAt` has passed |
| `SYM_GRANT_REVOKED` | 403 | grant explicitly revoked |

Errors reveal no private policy, object content or entity existence beyond the normal 403/404.
Expiry/revocation is an authorization failure, never a new authority lookup.

### 5.6 Clock and lifetime handling

Timestamps are UTC ISO-8601 and must include a timezone. Authority-side checks are strict
(`expiresAt <= now` is expired). Admission also rejects an `expiresAt` beyond
`now + min(peer export/maxGrantLifetimeSeconds) + clockSkewSeconds` as configured. No application
clock-skew grace is added on the authority; `clockSkewSeconds` is an admission upper-bound
tolerance only and never extends authority-side validity.

## 6. Messenger reference model and server adapter

`app/sym/messenger.py` is a narrow, server-controlled adapter, enabled only with
`sym.dynamic.messenger.enabled`. It handles `MessageRoom` entities:

```text
Mailbox (local)          rooms -> [room ID, ...]
MessageRoom (authority)  title, participants -> ["Alice","Bob"], messages -> [message ID, ...]
Message (authority)      room, sender, text, sentAt (existing Messenger field names)
```

`listMessages(cursor, limit)` returns a bounded page of `messageIds` and `nextCursor` (offset
pagination over the room's ordered `messages`; limit 1–100, default 50). `sendMessage(text,
clientMessageId?)` validates the text (1–4000 characters), derives the sender from trusted
configuration, creates the `Message` entity locally on the authority, appends its ID to the room's
`messages`, bumps the room version, and returns `{status, messageId, sender, sentAt}`. A failed
room save removes the newly created message. No remote POST/PUT/DELETE object operations are
added.

- Authority derives the sender from `sym.dynamic.messenger.peers[authenticated peer id]`.
- Local authority calls use `sym.dynamic.messenger.local[trusted local principal]`, not
  `X-Actor`; a caller-supplied `sender` parameter is rejected (400).
- Revoking room membership blocks list, send and message reads; the other participant is
  unaffected.
- Existing Messenger rooms without `participants`/`messages` fields are untouched and still use
  the earlier type-scan demo path. New rooms use the relationship/hook path.

## 7. SDK and client adaptation

Dropbox `~/Dropbox/zeptosphere/python-sdk/` (the supplied SDK) was adapted conservatively; the
original API and tests remain green (`7/7`):

- `Messaging`: added `create_mailbox`, `mailbox`, `rooms_of` (mailbox relationship discovery),
  `create_room(title, participants=None)`, and room-hook methods `list_messages(room, cursor, limit)`
  and `send_in_room(room, text)` using `entity.invoke("listMessages"/"sendMessage")`.
- `messenger.py`: `rooms --mailbox <id>` lists mailbox rooms; `serve --room <id>` uses the
  room-hook path when the room carries `messages`/`participants`, and falls back to the old
  query-based path for legacy rooms. The same client code and calls are used for a locally hosted
  room and a remote room resolved through the client's own server; the client has no peer URL,
  SYM credential, route or peer selection.
- The hosted static Messenger page on m1 remains the earlier demo (not migrated here); the
  reference experiment uses the Python SDK example and the repeatable runner.

## 8. Test report

Commands (project venv):

```text
python -m pytest -q tests                  # 119 passed
python examples/sym02_two_server.py        # live two-server exercise
```

Automated coverage (`tests/test_sym02.py`, `tests/test_sym02_unit.py`):

| ID | Status | Evidence |
| --- | --- | --- |
| T01 | pass | Existing 104-test suite unchanged and passing; sym/1 envelope still rejected by v2 and vice versa; static routes untouched |
| T02 | pass | unknown exact ID → 404, no route, no object |
| T03 | pass | valid invitation → persistent route + bounded grant; mailbox gains room; no per-ID config |
| T04 | pass | A sends through Alpha; X created on Beta and resolvable through Alpha; B's Y discovered via list and resolvable |
| T05 | pass | local-placement test uses identical client calls; same behavior/shape without SYM |
| T06 | pass | `GET /objects?type=MessageRoom` on Alpha contains local objects only |
| T07 | pass | both servers restarted; route/grant persisted; room and messages resolve; new message works |
| T08 | pass | repeated invitation and repeated consistent introduction idempotent; inconsistent replay 409 |
| T09 | pass | bad credential 401, wrong sender/recipient 400, third-party authority/injected endpoint rejected 409 |
| T10 | pass | object fields with routes/sym/endpoint/peer create no route and fetch nothing |
| T11 | pass | caller ceiling, operation ceiling, hook ceiling, batch limit, route/scope limits, lifetime limit tested |
| T12 | pass | rogue message in another room never listed/introduced; orphan-scope introduction rejected |
| T13 | pass | local ID conflict, conflicting route and existing static SYM-01 route rejected with no change |
| T14 | pass | dynamic grant refuses patch and unlisted hook; no-grant inbound v2 refused; ACL checks remain |
| T15 | pass | short-TTL expiry → `SYM_GRANT_EXPIRED`; authority and recipient revocation → `SYM_GRANT_REVOKED`; revoked ID not revivable |
| T16 | pass | participant removed → room/send/message reads 403 for Alice; Bob continues |
| T17 | pass | sender parameter rejected; X-Actor does not change Alice/Bob sender derivation |
| T18 | pass | peer stopped → 503 `SYM_UNAVAILABLE`, route retained, no shadow; deleted remote object → 404, route retained |
| T19 | pass (partial) | successful mutation with refused introduction returns 200 + `_symIntroductionFailure`; no automatic retry; sym/2 timeout guard unit-tested for reads (mutation timeout shares SYM-01 exchange guards) |
| T20 | pass | malformed response, request-ID mismatch and redirect unit-tested; wrong-scope/orphan metadata rejected |
| T21 | pass | remote GET returns authoritative content/version; full view still refused; no private leak |
| T22 | pass | remote PUT/DELETE fail clearly (400 `SYM_UNSUPPORTED`), no local object created |
| T23 | pass | v2 trace/request correlation in both logs; logs contain IDs/statuses only, checked free of message text and secrets |

`examples/sym02_two_server.py` output on 20 December 2026: invitation grant issued, two messages
created on Beta, both listed through Alpha after restart, room on Beta only, Alpha holding 3
routes/3 grants and Beta 3 grants, 4 outbound and 4 inbound v2 exchanges.

## 9. Deviations, limits and unresolved questions

- **Grant issuance on list/send is tied to the Messenger adapter.** Generic entity relationships
  are not traversable for introductions; a new adapter or governed export helper is needed to
  extend introduction beyond mailbox/room/message.
- **Batch rejection is whole-batch.** Narrowing an offered grant is implemented as rejection, not
  automatic reduction; the recipient never expands an offer.
- **No revocation notification.** Recipients keep their grant record until authority denial
  (`SYM_GRANT_REVOKED`); retaining a route never grants access.
- **Offset pagination** is not a snapshot cursor; appends do not disturb existing offsets under the
  reference experiment's single-writer ordering.
- **One participant per peer mapping**; no per-user delegated identity or multi-user peer
  credential multiplexing.
- **The hosted static Messenger app on m1** still uses the earlier type-scan demo; migration to
  mailbox/room-hook discovery is deferred. The server adapter and SDK example implement the
  SYM-02 path.
- **State file is file-backed** (`sym-02.json`); a mongo-backed deployment would need equivalent
  persistence for route/grant metadata.
- No global registry, cross-server type/search/slug queries, wildcard routing, multi-hop routing,
  entity relocation, replication, distributed transactions, remote object create/delete or
  automatic failover are implemented; these remain out of scope per the specification.

## 10. Deliverables

- `app/sym/dynamic.py` — dynamic config validation, UTC/expiry helpers, persistent route/grant store.
- `app/sym/admission.py` — introduction validation, atomic admission, authority invitation/grants,
  scope/membership checks.
- `app/sym/messenger.py` — server-controlled MessageRoom `listMessages`/`sendMessage` adapter.
- `app/sym/service.py` — sym/2 envelopes, dynamic resolution/grants, authenticated exchange and
  introduction transport (`/sym/v2/operations`, `/sym/v2/introductions`).
- `app/sym/dispatcher.py` — dynamic routing, outbound grant checks, response introduction
  admission, inbound scope/membership enforcement.
- `app/api.py` — `/sym/v2/operations`, `/sym/v2/introductions`, local admin `/sym/v2/invitations`
  and `/sym/v2/revoke`, room adapter wiring.
- `tests/test_sym02.py`, `tests/test_sym02_unit.py` — automated tests (15 new tests).
- `examples/sym02/alpha.config.json`, `examples/sym02/beta.config.json`,
  `examples/sym02_two_server.py` — sample configuration (no secrets) and repeatable runner.
- Dropbox SDK adaptation (`examples/messaging.py`, `examples/messenger.py`).
- This report and `docs/CHANGELOG.md` CH-007.

## 11. Live scenario on m1 and m2 (20 December 2026)

SYM-02 was deployed to the live VPS pair and exercised with the hosted Messenger app on m1:

- **Code:** merged SYM-02 ported onto the live main line (observation + Graphe kept intact) on m1
  (`/srv/morpheus/m1/app`) and on the SYM experimental app used by m2/m3 (`/srv/morpheus/sym/app`);
  backups: `m1/backups/app-before-sym02-live-*.tgz`, `m2/backups/app-before-sym02-*.tgz`,
  `config-before-sym02-*.json`. All 233 tests on the live-main port pass.
- **Config:** m1↔m2 peer protocol `sym/2`, dynamic admission/export enabled for that peer only;
  m1 mailbox `urn:uuid:11110000-0000-4000-8000-000000000001` (owner Henk, rooms include the
  existing local rooms), m2 mailbox `urn:uuid:22220000-0000-4000-8000-000000000002` (owner Fred).
  Messenger mappings: m1 local `Henk`, m2 local `Fred`, m1 peer m2 `Fred`, m2 peer m1 `Henk`.
- **Objects:** m2-hosted `MessageRoom` `urn:uuid:33330000-0000-4000-8000-000000000003`
  (“Zeptosphere lab — m2”, participants Henk/Fred) and all its `Message` entities live in m2's
  object store. m1 holds the mailbox, the existing local rooms/messages, and dynamic route/grant
  metadata only (no shadow room or messages).
- **Invitation:** explicit `POST /sym/v2/invitations` on m2 added the room to Henk's mailbox on m1;
  the first `listMessages`/`sendMessage` exchanges introduced the message IDs dynamically.
- **App:** the hosted Messenger at `https://m1.zeptosphere.org/messenger/` now discovers rooms
  through the mailbox and uses `listMessages`/`sendMessage` for rooms that carry
  `participants`/`messages`, with the legacy query path retained for the earlier local rooms.
  Verified in the live browser: room list shows the three m1 rooms and **Zeptosphere lab — m2**;
  messages from Fred (m2) and Henk (sent through m1) display; a message sent from the app was
  created on m2 and is absent from m1.
- **m3:** restarted with the same updated application code; configuration unchanged (static
  SYM-01 only).
- **m2 public entry (20 Dec 2026):** `m2.zeptosphere.org` now has an Infomaniak A record to
  `54.36.190.173`; Caddy serves it over HTTPS with a Let's Encrypt certificate and proxies to
  `127.0.0.1:8002`. m2 has a login gate using the same owner password as m1 (plus its own session
  secret); peer SYM-02 endpoints remain authenticated by peer credentials and are reachable, so
  m1↔m2 operations still work. Caddy backup: `m1/backups/Caddyfile-before-m2-20261220`.

## 12. Grant renewal and SDK access (20 December 2026)

The live m2 room's original room-invitation and message grants were issued with a one-hour
lifetime. After they expired, m1's `/objects/<room>` returned `403 grant has expired` even
though the route still existed. m2's export policy was raised to `maxGrantLifetimeSeconds:
86400` (backup: `m2/backups/config-before-grant-ttl-20261220.json`) and the room was
re-invited with a fresh `grantId` and 86 400 s TTL; the next `listMessages` call on m1
re-introduced fresh message grants. Renewal therefore requires a new invitation (a replay of
the old `grantId` is rejected as inconsistent/expired) and a fresh `listMessages`.

The Python SDK now loads the macOS system CA bundle when its default SSL context has no
CAs, and `examples/inspect_m1.sh` (or `inspect_m2.sh`) fetches `dev_api_key` over SSH and
runs `inspect_room.py` against that server. Verified through m1: `messageCount: 5`,
`senders: {Fred: 1, Henk: 4}`; the room and all five message IDs resolve through m1 while
only m2 stores them.

