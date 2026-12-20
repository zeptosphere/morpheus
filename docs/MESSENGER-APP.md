# Messenger — Python SDK and shared-room app

**Status:** live on m1 since 20 December 2026. Source SDK: `~/Dropbox/zeptosphere/python-sdk/`
(the unmodified `zeptosphere-python-sdk` archive); hosted app: `~/Dropbox/zeptosphere/messenger/`.

## What runs where

- **Python SDK** (`morpheus_sdk`) — ordinary Python over the existing Morpheus HTTP API; no server
  changes, no third-party packages. Installed locally at `/tmp/zs-sdk-inspect` for inspection and
  copied to Dropbox above for both Macs; the working copy used for live tests is on the VPS in
  `/tmp/zs-sdk-live/zeptosphere-python-sdk` (temporary).
- **Hosted messenger** — `https://m1.zeptosphere.org/messenger/`, behind the m1 login. Static
  files served from mount `messenger` → `/srv/morpheus/m1/mounts/messenger`. It talks to the
  existing Morpheus `/objects` API with the signed-in session and `X-Actor: apps/messenger`; no new
  server routes. Same entity types and context as the SDK examples, so the Python messenger and the
  hosted app share rooms.
- **Application entity:** `apps/messenger` (kind `served`, route `/messenger/`). Launchpad card under
  **Experiments**.
- **Demo data:** room **Zeptosphere lab** `urn:uuid:02535504-5682-44bb-884a-518995400807`, three
  messages from Alice and Bob, and a `RoomAnalysis` `urn:uuid:8c794aa1-b90b-4e41-9eb8-c9c443488d1e`
  created with `examples/inspect_room.py --save`.
- **m1 config:** mount `messenger` added; backup `config-20261220-messenger.json`; m1 restarted.
  Launchpad backup `launchpad-index-*.html`.

## Live verification (20 Dec 2026)

1. Archive unit tests: **7/7 passed**.
2. SDK smoke test on m1: create Note, patch, get, concurrent field preservation, query, stats,
   `check_version=True` conflict (`409 PATCH_TEST_FAILED`), destroy → subsequent GET `404`.
3. SDK examples end-to-end on m1: `messenger.py init` created a room; two `serve` instances
   (Alice on 8765, Bob on 8766) exchanged messages; Alice was stopped and restarted and still saw
   both messages; `inspect_room.py --save` created a `RoomAnalysis` referencing both message
   entities. Test entities were removed afterwards.
4. Hosted app: loaded signed-in at `/messenger/`; listed **Zeptosphere lab**; showed all three
   messages; sent a message from the browser and confirmed the Python SDK could read it; the test
   message was deleted. Created and deleted a test room. Final room has three seeded messages.

## Entity contract

`@context: "urn:zeptosphere:example:messaging:1"`

- `MessageRoom`: `{ "@id": "urn:uuid:…", "@type": "MessageRoom", "@context": “…", "title": "…" }`
- `Message`: `{ "@id": "urn:uuid:…", "@type": "Message", "@context": “…", "room": "<MessageRoom @id>", "sender": "…", "text": "…", "sentAt": "<ISO-8601 UTC>" }`
- `RoomAnalysis`: `{ "room": "<room @id>", "messageCount": N, "senders": {…}, "sources": ["<Message @id>", …] }`

The hosted app creates entities with fresh client UUIDs and `PUT /objects/{id}`; it reads with
`GET /objects?type=MessageRoom` and `GET /objects?type=Message` and filters messages by room
client-side. It polls every 2 s and pauses when the tab is hidden. Names are self-declared and
messages are ordinary payloads in the space — a shared laboratory room, not a private messenger.

## Files

- `~/Dropbox/zeptosphere/python-sdk/` — SDK, examples, tests, README (`MESSENGER-SDK`).
- `~/Dropbox/zeptosphere/messenger/{index.html,style.css,app.js}` — hosted app source.
- VPS mount `/srv/morpheus/m1/mounts/messenger/`; `/srv/morpheus/m1/backups/config-20261220-messenger.json`.
- `docs/CHANGELOG.md` CH-059.
