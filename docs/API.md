# Morpheus HTTP API

**16 December 2026** · Python server · Client reference

Use the HTTP interface to work with one object space. Examples target the
[standalone server](../README.md#run-morpheus-locally) on port 5010.
The separate Zeptosphere Quickstart uses port 5070 and its own configuration.

[Objects](#objects) · [Access](#access) · [Rendering](#rendering) · [Hooks and events](#hooks-and-events) · [Migrations](#migrations) · [Media](#media) · [Instrument history](#instrument-history) · [Operations](#operations) · [Errors](#errors)

## First request

Start Morpheus as described in the README. Use a fresh, disposable space.
The examples create a note, install a small Python hook, publish an event
and migrate the note. Run the Bash blocks in order in a second terminal.
The final block removes the sample note. The migration plan remains in the space.

```bash
base=http://127.0.0.1:5010
id=urn:example:api:field-note
key=local-note-demo
api() {
  curl -fsS -H "X-API-Key: $key" -H 'Content-Type: application/json' "$@"
}
api "$base/"
```

Expect a JSON object with `name`, `version`, `storage` and `auth`. The
development key above matches the README example. Keep real credentials out
of source files and logs. For debugging, use `curl -i` in place of
`curl -fsS` to see the status, headers and error body.

## Objects

| Method and path | Request | Successful response |
| --- | --- | --- |
| `GET /objects` | Optional filters and view | 200 with `{"@graph":[...]}` |
| `GET /objects/{ref}` | ID, slug or recorded alias | 200 with one object |
| `PUT /objects/{id}` | Complete JSON object, write credential | 201 on creation, 200 on replacement, public representation |
| `DELETE /objects/{id}` | Exact ID, write credential | 200 with `status: deleted` and `@id` |

### Create and find a note

```bash
api -X PUT "$base/objects/$id" -d '{
  "@context":"urn:example:context:1",
  "@type":"Note",
  "slug":"field/swifts",
  "title":"First sighting",
  "body":"Three swifts over the lake.",
  "tags":["fieldwork"],
  "status":"draft"
}'
api "$base/objects/field/swifts"
api "$base/objects?type=Note&prefix=urn:example:api:&tag=fieldwork"
```

The first two calls return a single object. The last call wraps matching
objects in `@graph`. A new note looks like this, with the time abbreviated.

```json
{
  "@id": "urn:example:api:field-note",
  "@context": "urn:example:context:1",
  "@type": "Note",
  "slug": "field/swifts",
  "title": "First sighting",
  "body": "Three swifts over the lake.",
  "tags": ["fieldwork"],
  "status": "draft",
  "version": 1,
  "lastModified": "…"
}
```

**Addressing.** A reference containing a colon resolves by exact ID and then
by a recorded ID alias. Otherwise the server tries a live slug and then a
slug alias. Keep the returned `@id` for updates, deletion and durable links.
A PUT to a slug path can create a different record. Use URL encoding for
reserved characters in IDs and query values. A URL fragment never reaches
the server.

**Collection parameters.** Combine `type` (exact `@type`), `prefix` (literal
start of the ID) and `tag` (member of `tags`) to narrow the result. All
supplied filters must match. An empty result is `{"@graph":[]}`. There is
no pagination or ordering guarantee. Both single and collection reads
accept `full=1` for the operator view.

**Fields.** The server takes `@id` from the PUT path. Supply `@type` as a
string and `@context` as a string, object or array. Configured type schemas
may require additional fields. A slug consists of slash-separated lowercase
segments. Start and end each segment with a letter or digit. Internal
hyphens and underscores are allowed. A conflicting slug returns 409.

### Replace without dropping another client's fields

Read the latest representation, change only the fields you understand and
send back the complete public document. This example uses Python 3 to
preserve the existing tags, body, slug and any unfamiliar public fields.

```bash
edited=$(api "$base/objects/$id" | python3 -c '
import json, sys
note = json.load(sys.stdin)
note["title"] = "Swifts over the lake"
print(json.dumps(note))')
api -X PUT "$base/objects/$id" -d "$edited"
```

The second PUT returns version 2 on a fresh run. The server assigns
`version` and `lastModified`. Omitted public fields disappear. In this
checkout, omitting `_private` preserves existing private metadata.
Supplying it replaces the whole private section. See [Design §4](DESIGN.md#4-object-operations)
for the implementation detail and its relationship to SPEC-5.

**Concurrent edits can overwrite each other.** There is no PATCH operation
or expected-version check. Even a fresh read followed by a PUT leaves a
window for another writer. Direct hook saves can also leave the version
unchanged. See [QA-06](QUALITY-ATTRIBUTES.md#qa-06--concurrent-updates--gap).

A successful PUT saves the object before running `onCreate` or `onUpdate`.
The header `X-Suppress-Hooks: 1` suppresses that PUT's lifecycle hook.
Use a follow-up GET to check persisted state when a hook may have changed
the response. Repeating a PUT can increment the version and run behaviour again.

## Access

With the default local profile, ordinary reads return public fields and
writes need a credential. A deployment password can also gate reads.

| Mechanism | Client use |
| --- | --- |
| Development key | Send `X-API-Key: <key>` or `Authorization: Bearer <key>`. A nonempty key header takes precedence. |
| Auth0 | In the configured Auth0 profile, send a bearer JWT accepted by that deployment. |
| Owner session | Submit the login form and retain the signed session cookie. The cookie authorises writes while valid. |
| Object policy | `_private.acl.read` and `_private.acl.write` can restrict actors. The development `X-Actor` header is a caller assertion. |
| Operator view | Add `?full=1` to an object or collection GET. Normally requires a write credential. The result includes private definitions and can include restricted records. |

An ordinary collection hides unreadable objects. A restricted single-object
read can return 401 for a missing actor or 403 for a disallowed actor.
Different routes apply different checks. In particular, the single-user
`shell_private` option changes operator access and password-gate admission.
Keep this experimental server in a trusted environment. See
[execution and trust](ARCHITECTURE.md#5-trust-and-execution) before enabling
additional clients or importing executable objects.

### Sessions and published objects

| Method and path | Behaviour |
| --- | --- |
| `GET /login` | HTML form when password login is enabled. Otherwise redirects to the default client. |
| `POST /login?next=/` | Form field `password`. Success sets a cookie and redirects. A failed login can return an HTML form with status 200. |
| `GET /logout` | Clears the browser cookie and redirects to login. |
| `GET /public/objects?prefix={prefix}` | Configured public namespace, returned as `@graph`. Missing prefix gives 400, disallowed prefix gives 403. |
| `GET /public/objects/{id}` | Public projection by exact URN, with optional leading `urn:`. Slug resolution does not apply. |

Public routes remain subject to the deployment gate. Treat configured
public namespaces as published data. Check the content allowed there
independently of ordinary object ACLs.

## Rendering

`GET /objects/{ref}/render?as={name}` returns JSON with `@id`, `@type`,
`version`, `as`, `rendered_by` and `text`. The default name is `text`.

```bash
api "$base/objects/field/swifts/render?as=text"
api "$base/objects/$id/render?as=json"
```

For `as=json`, parse the `text` string again if you need the embedded public
object. A regular GET is simpler for structured data. Other names select
`to_{name}`, then `to_text`, then generic rendering. A failing renderer returns
500. A renderer can run code with side effects, so consider that before
prefetching or retrying requests.

## Hooks and events

| Method and path | JSON body | Successful response |
| --- | --- | --- |
| `POST /objects/{ref}/hooks/{name}` | Parameter object, or `{}` | 200 with the hook result. A null result becomes `{"status":"ok"}`. |
| `POST /events` | `eventType` and optional `payload` | 200 with `status: accepted` and the original `event` |

Both calls require write credentials. The following example installs a
counter on the sample note. It uses the full view so it can retain any
other private definitions. Only install code you trust. Python hooks run
inside the server process.

```bash
definition=$(api "$base/objects/$id?full=1" | python3 -c '
import json, sys
note = json.load(sys.stdin)
private = note.setdefault("_private", {})
hooks = private.setdefault("hooks", {})
hooks["countVisit"] = {
    "language": "python",
    "code": """def run(obj, params, save, load, delete):
    obj[\"visits\"] = obj.get(\"visits\", 0) + 1
    save(obj)
    return {\"visits\": obj[\"visits\"]}"""
}
hooks["onEvent"] = {"$ref": note["@id"] + "#countVisit"}
private["subscriptions"] = [{"eventType": "field.visit", "filter": {"site": "lake"}}]
print(json.dumps(note))')
api -X PUT "$base/objects/$id" -d "$definition"
api -X POST "$base/objects/$id/hooks/countVisit" -d '{}'
api -X POST "$base/events" -d '{"eventType":"field.visit","payload":{"site":"lake"}}'
api "$base/objects/$id"
```

The direct call returns `{"visits":1}`. The event matches the subscription
and invokes the same code through a one-hop reference. Expect `visits: 2`
on the final read. This sample replaces the subscription list on the
disposable note. Event delivery is synchronous. Acceptance alone does
not report whether each subscriber succeeded.

An unknown subject returns 404. A missing hook or execution error returns
400. A hook may have saved state before failing. Inspect the object before
repeating operations with side effects. [Design §8](DESIGN.md#8-activation-and-coordination)
covers schedules, event results and pending work.

## Migrations

A migration is a stored plan for changing a selection of objects. Scope the
selection explicitly and inspect the preview before applying it.

| Method and path | Input | Result |
| --- | --- | --- |
| `POST /migrations/preview` | `select`, `changes`, optional `name` | 200 with a stored plan, its `@id`, `items`, `missing`, `planned`, `changeable` and `planHash`. Targets remain unchanged. |
| `GET /migrations/{plan-id}` | Full plan URN or generated suffix | 200 with the stored plan, 404 if absent |
| `POST /migrations/apply` | `{"migration":"<plan-id>"}` | 200 with `migration`, `status`, `counts` and `results` |
| `POST /migrations/undo` | Same body as apply | 200 with `migration`, `counts` and `results` |

The POST routes require a write credential. Use the returned plan ID
verbatim, including any legacy namespace. A nonempty `select.ids` takes
precedence over `select.filter`. Filters use `@type`, `prefix` and
`ids_include`. Notice the difference from the collection query's `type`.
Use only recognised keys. An unsupported filter can leave a selection
broader than intended.

```bash
plan=$(api -X POST "$base/migrations/preview" -d '{
  "name":"Review one field note",
  "select":{"ids":["urn:example:api:field-note"]},
  "changes":[{"op":"set","path":"status","value":"reviewed"}]
}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["@id"])')
api "$base/migrations/$plan"
```

Check that exactly one object is changeable and that its ID and proposed
status match the example. Then apply the plan, inspect the note and undo.

```bash
request=$(printf '{"migration":"%s"}' "$plan")
api -X POST "$base/migrations/apply" -d "$request"
api "$base/objects/$id"
api -X POST "$base/migrations/undo" -d "$request"
api "$base/objects/$id"
```

Expect one `updated` result, then one `reverted` result. The note returns
to `draft`. Undo creates another version. It cannot retract external effects.

- `set` assigns a JSON value. `add` appends a unique list item or creates a singleton list. `remove` deletes a field without a value parameter.
- Paths address nested dictionary fields with dots. Array indexes and changes to `@id`, `@context`, `@type`, `_private`, `version` or `lastModified` are outside the transformation model.
- A 200 response may include missing, skipped, failed or conflicting targets. Inspect each result. A refused plan state or hash can return 409 for the whole call.
- A partial reapply can replace the result set used by undo. Preserve prior reports and reconcile targets first. See [migration design](DESIGN.md#9-bulk-state-evolution).

## Media

| Method and path | Request and result |
| --- | --- |
| `POST /media` | Raw bytes with their MIME type and optional `X-Filename`. Returns 201 with `slug`, `url`, `sha256`, `bytes` and `mime`. |
| `GET /media/{filename}` | Fetch the returned URL for the bytes. Use `GET /objects/{slug}` for the media record. |
| `DELETE /media/{filename}` | Removes the file and associated record. Returns 200 with `deleted` and `object`. |

Send a nonempty raw body of at most 40 MiB. For example, with a local PDF,
use `curl -H "X-API-Key: $key" -H 'Content-Type: application/pdf' --data-binary @sample.pdf "$base/media"`.
Other supported types are `image/jpeg`, `image/png`, `image/gif`, `image/webp`,
`image/heic`, `image/tiff` and `image/svg+xml`. Multipart forms are unsupported.

Identical uploads can share bytes. Check references before deleting media.
Deleting just the object record leaves its file behind. Back up files
separately. Review route access and cache policy before storing sensitive
content. This implementation advertises public, immutable caching for media.

## Instrument history

`GET /objects/{ref}/history?range=1y&interval=1d` retrieves price observations
from an external provider. For object revisions, maintain a separate audit trail.

| Parameter | Default | Accepted values |
| --- | --- | --- |
| `range` | `1y` | `1d`, `5d`, `1mo`, `3mo`, `6mo`, `1y`, `2y`, `5y`, `10y`, `max` |
| `interval` | `1d` | `1m`, `5m`, `15m`, `30m`, `60m`, `1d`, `1wk`, `1mo` |

Supply a stored `symbol` or an `ExchangeRate` object with a `pair`.
The JSON result includes `points` with Unix timestamps `t` and closing values
`c`, provider metadata and a `cached` flag. Missing objects or symbols give
404. Invalid ranges, invalid intervals and provider failures can give 502.

## Operations

| Request | Successful result |
| --- | --- |
| `GET /` | Server name, version, backend and authentication mode |
| `GET /health/live` | 200 with `{"status":"ok"}` |
| `GET /health/ready` | 200 with `status: ready` and the storage backend name |
| `GET /metrics` | Optional Prometheus exposition when registered |
| `POST /sym/v1/operations` | SYM-01 peer operations (`get`, `patch`, `invoke` on an exact routed ID), when SYM is enabled and the peer is authenticated |
| `POST /sym/v2/operations` | SYM-02 peer operations (with a grant for Messenger, or a verified generic route without one), when `sym.dynamic.enabled` |
| `POST /sym/v2/introduce` | Local owner action: verify `{entityId, authorityId}` with the configured authority and persist a generic resolution route |
| `POST /sym/v2/reference` | Local owner action: return `{id, authority}` for a local or resolved entity |
| `POST /sym/v2/verify` | Peer-authenticated authority verification for a generic introduction; returns existence/authority only |
| `POST /sym/v2/forget` | Local owner action: remove resolution records matching at least one route filter |
| `POST /sym/v2/introductions` | Peer-to-peer dynamic introduction envelope, authenticated as a peer |
| `POST /sym/v2/invitations` | Local owner action: invite a peer to a room and issue a grant |
| `POST /sym/v2/revoke` | Local owner action: revoke dynamic grants |

SYM peer endpoints are experimental, opt-in and disabled by default; their
transport details, scope rules and error codes are in [SYM.md](SYM.md).

Readiness does not exercise every dependency. Backup and restore use
[client tooling](../backup.py) over ordinary object routes. Static client
mounts and the shell's UI-specific object view are outside this portable API.
Use the documented object endpoints for independent applications.

## Errors

Use HTTP status first. Many failures carry a JSON `msg` and sometimes
`@id`, `hook` or other details. A browser can receive a login redirect, and
framework errors can be HTML. Check the content type before decoding JSON.

| HTTP status | What to check |
| --- | --- |
| 400 | Validate the body, schema, slug, hook parameters or migration selection. |
| 401 | Check the deployment gate, credential and required actor. |
| 403 | Check the object policy or allowed public prefix. |
| 404 | Verify the ID, slug, media filename, plan ID or quoted symbol. |
| 409 | Inspect slug ownership or the current migration plan before retrying. |
| 413 / 415 | Check media size and MIME type. |
| 500 / 502 | Inspect renderer failures or instrument request parameters and provider availability. |

### Remove the sample note

Run this only in the disposable example space. Deletion uses an exact ID.
References elsewhere are unchanged. Repeating the deletion returns 404.

```bash
api -X DELETE "$base/objects/$id"
```

For exact response precedence and compatibility rules see [SPEC-5](SPEC.md).
For the order of internal operations see [Design](DESIGN.md). The
[conformance guide](CONFORMANCE.md) explains how to exercise another server.
