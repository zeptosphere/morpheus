# SPEC-INDEX — routes, configuration, hook sandbox

The mechanical half of the specification, generated from the code: which routes exist,
what may be configured, and what a hook may use. Written by `make_spec.py`, so it cannot drift.
and the hook sandbox cannot drift from what runs. Semantics are written by hand and
checked against the source.

Generated 2026-12-08T17:31:39 from `$HOME/Dropbox/sodea/app/server`.

**What this document is for.** It answers *could this be rebuilt?* — the requirements
register answers *may this change?*, and `tests/` answers *is it right?* An
implementation is conformant when it passes the suite with `MORPHEUS_TARGET` set; see
`CONFORMANCE.md`.

## 1. The object

Everything in the space is an object. An object is a JSON document with a fixed
envelope and any number of further fields:

| field | required | meaning |
|---|---|---|
| `@context` | yes | `https://sodea.org/context/1` in practice; any string is accepted |
| `@id` | yes | the identity, never changed, `urn:…` or a slug path |
| `@type` | yes | a string, e.g. `Note`, `Requirement`, `HookSet` |
| `slug` | yes in practice | the human name; see §2 |
| `version` | server-set | `1` on create, `+1` on every write |
| `_private` | optional | hidden from the collection view; holds `hooks`, `slugAliases`, access rules |
| everything else | optional | the object's own data, unvalidated beyond the envelope |

The validator requires `@context`, `@id` and `@type`, and allows any other field
(`additionalProperties: true`). A per-type schema may be supplied in `schemas/<type>.json`;
`strict_schemas` is `false` in the deployed configuration, so it is advisory.

## 2. Slugs and identity

- A slug is lower-case letters, digits, `-` and `_`, segments joined by `/`; no empty
  segment, no leading or trailing `/`. Anything else is refused with `400`.
- An object is addressable by `@id` and, when it has one, by its slug: `/objects/<slug>`
  resolves to the same object.
- Creation is `PUT /objects/<@id>`. There is no `POST /objects`: the identity is the
  caller's, not the server's.
- A duplicate slug is refused with `409`, and the response names the object holding it.
- A slug may be renamed. The previous slug is kept in `_private.slugAliases` and keeps
  resolving; another object may not claim an alias.
- Deleting an object leaves **both its `@id` and its slug** answering `410` rather than
  `404`, so a client can tell *gone* from *never there*. Re-creating at the same `@id`
  clears the tombstone.
- Listing order is unspecified; a client must not depend on it.

## 3. HTTP surface

47 routes, read from the application's own URL map.

| path | methods | endpoint |
|---|---|---|
| `/` | GET | `index` |
| `/activities/` | GET | `activities_page` |
| `/activities/<path:filename>` | GET | `activities_asset` |
| `/design` | GET | `design_bare` |
| `/design/` | GET | `design_page` |
| `/design/<path:filename>` | GET | `design_asset` |
| `/events` | POST | `events_api.inject_event` |
| `/fountain` | GET | `fountain_bare` |
| `/fountain/` | GET | `fountain` |
| `/fountain/<path:filename>` | GET | `fountain` |
| `/health/live` | GET | `live` |
| `/health/ready` | GET | `ready` |
| `/inspire` | GET | `inspire_bare` |
| `/inspire/` | GET | `inspire_page` |
| `/inspire/<path:filename>` | GET | `inspire_asset` |
| `/laws` | GET | `laws_page_bare` |
| `/laws/` | GET | `laws_page` |
| `/library` | GET | `library_bare` |
| `/library/` | GET | `library_page` |
| `/library/<path:filename>` | GET | `library_asset` |
| `/login` | GET, POST | `login` |
| `/logout` | GET | `logout` |
| `/map` | GET | `map_bare` |
| `/map/` | GET | `map_page` |
| `/map/<path:filename>` | GET | `map_asset` |
| `/media` | POST | `upload_media` |
| `/media/<path:filename>` | GET | `serve_media` |
| `/media/<path:filename>` | DELETE | `delete_media` |
| `/migrations/<path:mid>` | GET | `migrations.get_migration` |
| `/migrations/apply` | POST | `migrations.apply` |
| `/migrations/preview` | POST | `migrations.preview` |
| `/migrations/undo` | POST | `migrations.undo` |
| `/notes` | GET | `notes_bare` |
| `/notes/` | GET | `notes_index` |
| `/notes/<path:filename>` | GET | `notes_asset` |
| `/objects` | GET | `list_objects` |
| `/objects/<path:oid>` | GET | `get_object` |
| `/objects/<path:oid>` | PUT | `put_object` |
| `/objects/<path:oid>` | DELETE | `delete_object` |
| `/objects/<path:oid>/history` | GET | `object_history` |
| `/objects/<path:oid>/hooks/<hook>` | POST | `run_hook` |
| `/objects/<path:oid>/render` | GET | `render_object` |
| `/portfolio/` | GET | `portfolio_page` |
| `/portfolio/<path:filename>` | GET | `portfolio_asset` |
| `/public/objects` | GET | `list_public_objects` |
| `/public/objects/<path:oid>` | GET | `get_public_object` |
| `/static/<path:filename>` | GET | `static` |

### Collection and query

`GET /objects` answers `{"@context": "https://sodea.org/context/1", "@graph": [ … ]}` — an
envelope, not a bare array. Query parameters narrow it and may be combined:

- `?type=<@type>` — objects of that type
- `?tag=<tag>` — objects whose `tags` list contains it
- `?prefix=<s>` — objects whose `@id` starts with `s`
- `?full=1` — include `_private`; requires the write credential, otherwise `401`

A `PUT` body may omit `@id`; the identity is the path's. When it is present it must
agree with the path, or the write is refused (`400`).

### Status codes

- `200` a read, a hook that returned, a migration that ran
- `201` an object was created (a `PUT` of an `@id` that did not exist)
- `400` a malformed object, a malformed slug, a hook that will not compile, a hook asked
  for that the object does not have
- `401` no credential; the body carries `{"login": "/login"}` for scripts
- `403` an access rule refused this identity
- `404` no such object or route
- `409` a slug already taken; a migration applied twice; an object edited since preview
- `410` the object was deleted
- `415` a media upload of a type not allowed

## 4. Authentication

- `auth_mode` is `password` (a password, no accounts) or `none` (no password at all;
  a dev key may still guard writes). Both are legitimate deployments and both must work.
- Configured with `auth_password`; a signed cookie `morpheus_session` carries the
  identity, `session_days` (default 30) decides its life, `HttpOnly`, `SameSite=Lax`,
  `Secure` on https.
- A script authenticates with the `X-API-Key` header set to the configured dev key,
  or with an `Authorization` header whose scheme names the same key.
- An anonymous browser (`Accept: text/html`) is redirected `302` to `/login?next=…`; an
  anonymous script (`Accept: application/json`) receives `401` with the login path.
- `/health/live`, `/health/ready`, `/login` and the public prefix (`/public/…`) answer
  without a credential.
- An object is *public* when its `@id` starts with one of `public_prefixes` (defaults
  `urn:dev:sodea`, `urn:dev:skystrategy`). `/public/objects` lists only those, and
  `/public/objects/<id>` refuses anything outside the prefix with `403`.
- Changing `session_secret` invalidates every issued cookie; changing the password does not.

## 5. Storage

- `storage_backend` is `file` (the default) or `mongo`.
- The file backend keeps the whole space as one JSON document under `storage_path`,
  replaced atomically; one process may hold it at a time.
- `version` increments on every successful write. There is **no stored history of previous
  bodies**: `GET /objects/<id>/history` is price history for instruments, not revisions.
- Backups are bundles written by `app/backup.py` (`build_bundle`, `import_bundle`,
  `verify_bundle`); a bundle restores into an empty instance with ids, links, schedules
  and access rules intact.

## 6. Hooks

A hook is code held in the object, under `_private.hooks.<name>`, with the shape
`{"language": "python"|"js", "code": "…"}` or a reference `{"$ref": "hooks/x#name"}`.

```python
def run(obj, params, save, load, delete):
    ...
```

- Python hooks run **in the server process**, with no timeout; JavaScript hooks run in a
  subprocess and are killed at `hook_timeout` (2000 ms by default).
- Python builtins are restricted to: `Exception`, `KeyError`, `ValueError`, `bool`, `dict`, `enumerate`, `float`, `int`, `isinstance`, `len`, `list`, `max`, `min`, `print`, `range`, `sorted`, `str`, `sum`.
- Injected names: `datetime_now`, `fetch_page`, `http_get`, `json`, `llm`, `logger`, `publish`, `search`.
- `load()` takes an `@id`, not a slug.
- `save(obj)` writes the object given to it — the subject, or a new object. It does not
  bump `version` when called from a hook.
- A `$ref` is resolved **one hop, at call time**: the target's own code is compiled and
  run. Editing the target changes every referrer; deleting it fails when next called.
- A hook is compiled on write and refused with `400` if it does not compile or does not
  define `run`.

## 7. Rendering

`GET /objects/<id>/render[?as=<name>]` resolves in this order:

1. `to_<as>` when `?as=` is given and the hook exists
2. `to_text`
3. a generic description built from the envelope

The response is a JSON object, and the apps read it:

```json
{"@id": "notes/x", "@type": "Note", "version": 3,
 "as": "text", "rendered_by": "to_text", "text": "…"}
```

`rendered_by` names what answered: `to_<as>`, `to_text`, `json` or `default`. `?as=json`
returns the public view as indented JSON in `text`, with `rendered_by: json`, and never
calls a hook. A hook is called with `params = {"as": <name>}`, so a renderer can tell
which representation was asked for.

An object's text is never executed as HTML: the notes app escapes it and renders a strict
Markdown subset (`**bold**`, `*italic*`, `` `code` ``, headings, lists, `![alt](/media/<sha>)`).

## 8. Events, schedules, work

- `POST /events` publishes an event; every object with an `onEvent` hook is offered it.
- A hook may publish a follow-up event; the cascade is bounded and a runaway is stopped.
- An object carrying `schedule: {"every": "1h"}` is ticked by the scheduler, which calls
  `onTick`. One object failing does not stop the tick for the others.
- `start_background: false` disables the scheduler and the work queue (tests use it).

## 9. Migrations

- `POST /migrations/preview` — computes the change and writes nothing; returns a plan with
  an `@id` and per-object changes, or `409` if a protected path would move.
- `POST /migrations/apply` — applies it, returning `applied` with counts; refuses a second
  apply (`409`) and reports an object edited since preview as a conflict.
- `POST /migrations/undo` — reverts the values it replaced, `reverted` with counts. Only
  objects that the apply actually changed are reverted; those it skipped as no-ops keep
  their version and are not counted.

## 10. Media

- `POST /media` with a raw body stores the bytes, content-addressed by sha256, and
  returns the `Media` object and the URL.
- Allowed types: `image/jpeg`, `jpg`, `image/png`, `png`, `image/gif`, `gif`, `image/webp`, `webp`, `image/heic`, `heic`, `image/tiff`, `tif`, `image/svg+xml`, `svg`, `application/pdf`, `pdf`; anything else is `415`.
- `GET /media/<sha256>.<ext>` serves the bytes `immutable`, still behind the login.
- Bytes live outside the JSON: a note holds only `![alt](/media/<sha>)`.

## 11. Applications

- An app is a directory under `static/<name>/` mounted at `/<name>/`, serving
  `index.html` and its assets with `Cache-Control: no-store`.
- `mounts` in the configuration attaches directories outside the package.
- An app is registered as an `Application` object with a declarative `check`
  (`{"type": "http", "path": …, "expect": 200, "contains": …}`); `bin/check-apps.py`
  runs them all.

## 12. Configuration

28 fields on `Config`, each readable from the config file or the environment.

| field |
|---|
| `auth0_audience` |
| `auth0_domain` |
| `auth_mode` |
| `auth_password` |
| `cors_enabled` |
| `debug` |
| `dev_api_key` |
| `fetch_max_chars` |
| `hook_timeout` |
| `llm_api_key` |
| `llm_base_url` |
| `llm_max_tokens` |
| `llm_model` |
| `llm_models` |
| `llm_timeout` |
| `max_hook_memory` |
| `mongo_db` |
| `mongo_uri` |
| `mounts` |
| `public_prefixes` |
| `schema_path` |
| `search_count` |
| `session_days` |
| `session_secret` |
| `start_background` |
| `storage_backend` |
| `storage_path` |
| `strict_schemas` |

A minimal deployment needs `auth_password`, `dev_api_key`, `storage_backend: file` and
`storage_path`. `start_background: false` makes the server testable without timers.

## 13. What is not specified

- The exact JSON of an error body beyond `msg` and, for `401`, `login`.
- The internal layout of the storage document: implementations may store objects any way
  they like as long as the HTTP behaviour holds and a bundle round-trips.
- The notes app's Markdown renderer is not required of another implementation, except
  that object text is escaped and never executed.

