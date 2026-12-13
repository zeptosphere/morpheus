# SPEC — Morpheus, described by what it does

Every exchange below was captured from a running server: the request is the one that
was sent, the response is the one that came back. Nothing here is recalled, and where a
behaviour is surprising it is shown rather than asserted — a deleted object answers
`404`, and it is in the list below for anyone to check.

`ROUTES-AND-CONFIG.md` carries the generated half: every route from the URL map, every
configuration field, and what the hook sandbox allows.

Captured 2026-12-08T17:31:52 against http://127.0.0.1:5013 and http://127.0.0.1:5014, by `~/tmpwork/capture_contract.py`; the object census is
from the live space on port 5010 (441 objects). The conformance suite in `tests/` is the
arbiter of whether an implementation is right; this document is what it should be built to.

## 1. The object

An object is a JSON document. Its envelope is fixed and small; everything else is the
object's own data and is not validated.

| field | required | how often in the live space | meaning |
|---|---|---|---|
| `@context` | yes | 441 | the vocabulary; `https://sodea.org/context/1` in practice |
| `@id` | yes | 441 | identity, never changed; a `urn:…` or a slug path |
| `@type` | yes | 441 | a string; the object's type |
| `slug` | in practice | 441 | the human name, addressable in the URL |
| `lastModified` | no | 439 | the object's own data (str) |
| `version` | no | 439 | server-set: 1 on create, +1 on every write |
| `_private` | no | 420 | hidden from the collection view; hooks, aliases, access rules |
| `title` | no | 402 | a human title |
| `tags` | no | 395 | a list of strings; the only field the server itself filters on |
| `body` | no | 333 | the text of a note |
| `format` | no | 333 | the object's own data (str) |
| `updated` | no | 270 | the object's own data (str) |
| `created` | no | 268 | the object's own data (str) |
| `source` | no | 264 | the object's own data (dict, str) |
| `formatFixed` | no | 182 | the object's own data (str) |
| `installed` | no | 88 | the object's own data (str) |
| `number` | no | 64 | the object's own data (int) |
| `order` | no | 55 | the object's own data (int) |
| `status` | no | 34 | the object's own data (str) |
| `kind` | no | 31 | the object's own data (str) |
| `symbol` | no | 28 | the object's own data (str) |
| `currency` | no | 27 | the object's own data (str) |
| `price` | no | 27 | the object's own data (float) |
| `note` | no | 23 | the object's own data (str) |
| `supersedes` | no | 20 | the object's own data (NoneType, list) |
| `children` | no | 19 | the object's own data (list) |
| `parents` | no | 19 | the object's own data (list) |
| `x` | no | 19 | the object's own data (int) |
| `y` | no | 19 | the object's own data (int) |
| `changes` | no | 19 | the object's own data (list) |
| `evidence` | no | 19 | the object's own data (list) |
| `level` | no | 19 | the object's own data (str) |
| `reqId` | no | 19 | the object's own data (str) |
| `rev` | no | 19 | the object's own data (int) |
| `statement` | no | 19 | the object's own data (str) |
| `supersededBy` | no | 19 | the object's own data (list) |
| `account` | no | 16 | the object's own data (dict, str) |
| `name` | no | 16 | the object's own data (str) |
| `error` | no | 16 | the object's own data (NoneType) |
| `costCheck` | no | 15 | the object's own data (dict) |
| `exchange` | no | 15 | the object's own data (str) |
| `fund` | no | 15 | the object's own data (dict) |
| `isin` | no | 15 | the object's own data (NoneType, str) |
| `marketSnapshot` | no | 15 | the object's own data (dict) |
| `position` | no | 15 | the object's own data (dict) |
| `priceAt` | no | 15 | the object's own data (str) |
| `priceCurrency` | no | 15 | the object's own data (str) |
| `priceError` | no | 15 | the object's own data (NoneType) |
| `priceSource` | no | 15 | the object's own data (str) |
| `ticker` | no | 15 | the object's own data (str) |
| `value` | no | 15 | the object's own data (float) |
| `valueCurrency` | no | 15 | the object's own data (str) |
| `at` | no | 15 | the object's own data (str) |
| `changePct` | no | 15 | the object's own data (float) |
| `previousClose` | no | 15 | the object's own data (float) |
| `detailShape` | no | 14 | the object's own data (int) |
| `detailsIncomplete` | no | 14 | the object's own data (list) |
| `change` | no | 12 | the object's own data (float) |
| `region` | no | 12 | the object's own data (str) |
| `check` | no | 12 | the object's own data (dict) |
| `checkResult` | no | 12 | the object's own data (str) |
| `dependsOn` | no | 12 | the object's own data (list) |
| `fingerprint` | no | 12 | the object's own data (str) |
| `fingerprintOf` | no | 12 | the object's own data (list) |
| `lastSeen` | no | 12 | the object's own data (str) |
| `location` | no | 12 | the object's own data (dict, str) |
| `reachable` | no | 12 | the object's own data (bool) |
| `server` | no | 12 | the object's own data (NoneType, dict) |
| `purpose` | no | 11 | the object's own data (str) |
| `added` | no | 11 | the object's own data (str) |
| `noteRef` | no | 10 | the object's own data (str) |
| `referencePrice` | no | 9 | the object's own data (NoneType) |
| `lastChanged` | no | 9 | the object's own data (str) |
| `notes` | no | 9 | the object's own data (str) |
| `onObjectSpace` | no | 9 | the object's own data (bool) |
| `role` | no | 9 | the object's own data (str) |
| `dateRecoveredFrom` | no | 6 | the object's own data (str) |
| `topic` | no | 6 | the object's own data (str) |
| `members` | no | 5 | the object's own data (list) |
| `bytes` | no | 4 | the object's own data (int) |
| `file` | no | 4 | the object's own data (str) |
| `mime` | no | 4 | the object's own data (str) |
| `originalName` | no | 4 | the object's own data (str) |
| `sha256` | no | 4 | the object's own data (str) |
| `uploaded` | no | 4 | the object's own data (str) |
| `url` | no | 4 | the object's own data (str) |
| `assumption` | no | 4 | the object's own data (str) |
| `batches` | no | 4 | the object's own data (list) |
| `generatedAt` | no | 4 | the object's own data (str) |
| `generations` | no | 4 | the object's own data (int) |
| `timespans` | no | 4 | the object's own data (list) |
| `baseCurrency` | no | 3 | the object's own data (str) |
| `computedAt` | no | 3 | the object's own data (str) |
| `computedCurrency` | no | 3 | the object's own data (str) |
| `computedValue` | no | 3 | the object's own data (float) |
| `history` | no | 3 | a list the object keeps for itself (portfolios do) |
| `base` | no | 3 | the object's own data (str) |
| `pair` | no | 3 | the object's own data (str) |
| `quote` | no | 3 | the object's own data (str) |
| `rate` | no | 3 | the object's own data (float) |
| `noteFormat` | no | 3 | the object's own data (str) |
| `installDate` | no | 3 | the object's own data (str) |
| `lastDeployed` | no | 3 | the object's own data (str) |
| `rationale` | no | 3 | the object's own data (str) |
| `venueNote` | no | 2 | the object's own data (NoneType, str) |
| `counted` | no | 2 | the object's own data (int) |
| `cash` | no | 2 | the object's own data (list) |
| `cashRows` | no | 2 | the object's own data (list) |
| `cashValue` | no | 2 | the object's own data (float) |
| `converted` | no | 2 | the object's own data (int) |
| `fxRefs` | no | 2 | the object's own data (list) |
| `reconciliation` | no | 2 | the object's own data (dict) |
| `reference` | no | 2 | the object's own data (dict) |
| `unconverted` | no | 2 | the object's own data (list) |
| `practice` | no | 2 | the object's own data (str) |
| `timespan` | no | 2 | the object's own data (str) |
| `edition` | no | 2 | the object's own data (str) |
| `accounts` | no | 1 | the object's own data (list) |
| `cashNote` | no | 1 | the object's own data (str) |
| `costBasisNote` | no | 1 | the object's own data (str) |
| `missing` | no | 1 | the object's own data (list) |
| `positionsSumStatedCheck` | no | 1 | the object's own data (dict) |
| `withoutPrice` | no | 1 | the object's own data (list) |
| `pnlNote` | no | 1 | the object's own data (str) |
| `venueResolved` | no | 1 | the object's own data (str) |
| `doc` | no | 1 | the object's own data (str) |
| `fields` | no | 1 | the object's own data (dict) |
| `hooks` | no | 1 | the object's own data (list) |
| `path` | no | 1 | the object's own data (str) |
| `nameUnverified` | no | 1 | the object's own data (str) |
| `answer` | no | 1 | the object's own data (dict) |
| `defaultRadiusKm` | no | 1 | the object's own data (int) |
| `droppedPast` | no | 1 | the object's own data (list) |
| `finishedAt` | no | 1 | the object's own data (str) |
| `request` | no | 1 | the object's own data (dict) |
| `researchedAt` | no | 1 | the object's own data (str) |
| `resultCount` | no | 1 | the object's own data (int) |
| `results` | no | 1 | the object's own data (list) |
| `startedAt` | no | 1 | the object's own data (str) |
| `undated` | no | 1 | the object's own data (int) |
| `usage` | no | 1 | the object's own data (dict) |
| `owner` | no | 1 | the object's own data (str) |
| `summary` | no | 1 | the object's own data (str) |

`_private` carries, in the live space: `hooks` (420 objects), `schedule` (33 objects), `aliases` (5 objects), `slugAliases` (1 objects).

The three required fields are enforced (`400` otherwise); no other field is. A type may
declare more in `schemas/<type>.json`, but `strict_schemas` is `false`, so that is advisory.

### Types in the live space

- `Note` — 333
- `Topic` — 19
- `Requirement` — 19
- `Instrument` — 15
- `Index` — 12
- `Application` — 12
- `HookSet` — 10
- `Media` — 4
- `Practice` — 4
- `ExchangeRate` — 3
- `Portfolio` — 2
- `Clock` — 1
- `ApplicationRegistry` — 1
- `PortfolioTotal` — 1
- `MarketOverview` — 1
- `Class` — 1
- `Quote` — 1
- `ActivitySearch` — 1
- `Brief` — 1

## 2. Identity, slugs, aliases, deletion

- `@id` is the identity. A slug is a second name, and either may be used in a URL.
- A slug is lower-case letters, digits, `-`, `_`, segments joined by `/`.
- **Aliases are the client's, not the server's.** The server resolves `_private.aliases`
  (old ids) and `_private.slugAliases` (old slugs) when looking a reference up; it does
  not record them when a slug changes.
- **Deletion leaves nothing behind.** The object is removed and both its id and its slug
  answer `404`. There is no tombstone and no `410`.

## 3. Health, the login gate, and the shape of a refusal

A browser and a script are treated differently, and /health/live stays open so a supervisor can see the process without a credential.

### Liveness

```http
GET /health/live
```
→ **200**

```json
{
  "status": "ok"
}
```

### Readiness

```http
GET /health/ready
```
→ **200**

```json
{
  "status": "ready",
  "storage": "file"
}
```

### An anonymous browser is redirected

*a browser gets a redirect, not a 401*

```http
GET /objects
`Accept: text/html`
```
→ **302** · `Location: /login?next=/objects

```json
<!doctype html>
<html lang=en>
<title>Redirecting...</title>
<h1>Redirecting...</h1>
<p>You should be redirected automatically to the target URL: <a href="/login?next=/objects">/login?next=/objects</a>. If not, click the link.

```

### An anonymous script is refused

```http
GET /objects
`Accept: application/json`
```
→ **401**

```json
{
  "login": "/login",
  "msg": "authentication required"
}
```

### The login page

```http
GET /login
```
→ **200**

```json
<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#f4f1ea"><title>Sign in</title><style>
:root{--paper:#f4f1ea;--ink:#1c1a17;--soft:#5b564d;--rule:#cdc6b8;--copper:#9a5b28;
--mono:ui-monospace,"SF Mono",Menlo,monospace}
*{box-sizing:border-box}body{margin:0;min-height:100svh;display:flex;align-items:center;
justify-content:center;background:var(--paper);color:var(--ink);padding:22px;
font-family:"Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif}
form{width:100%;max-width:22rem}
p.label{font-family:var(--mono);font-size:.7rem;letter-spacing:.18em;text-transform:uppercase;
color:var(--copper);margin:0 0 14px}
h1{font-size:1.5rem;margin:0 0 18px;font-weight:600}
input{width:100%;background:#fff;border:1px solid var(--rule);border-radius:8px;padding:12px;
font:inherit;font-size:1rem;color:var(--ink)}
input:focus{outline:2px solid var(--copper);outline-offset:1px}
button{margin-top:14px;width:100%;padding:11px 16px;border-radius:999px;border:1px solid var(--ink);
background:var(--ink);color:var(--paper);font-family:var(--mono);font-size:.72rem;

… (1786 bytes in all)
```

### The login page with no password configured

*nothing to log in to*

```http
GET /login
```
→ **302** · `Location: /notes/

```json
<!doctype html>
<html lang=en>
<title>Redirecting...</title>
<h1>Redirecting...</h1>
<p>You should be redirected automatically to the target URL: <a href="/notes/">/notes/</a>. If not, click the link.

```

### Wrong password

```http
POST /login
`Content-Type: application/x-www-form-urlencoded`
```
_Body: 14 bytes of image/png_

→ **200**

```json
<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#f4f1ea"><title>Sign in</title><style>
:root{--paper:#f4f1ea;--ink:#1c1a17;--soft:#5b564d;--rule:#cdc6b8;--copper:#9a5b28;
--mono:ui-monospace,"SF Mono",Menlo,monospace}
*{box-sizing:border-box}body{margin:0;min-height:100svh;display:flex;align-items:center;
justify-content:center;background:var(--paper);color:var(--ink);padding:22px;
font-family:"Iowan Old Style","Palatino Linotype",Palatino,Georgia,serif}
form{width:100%;max-width:22rem}
p.label{font-family:var(--mono);font-size:.7rem;letter-spacing:.18em;text-transform:uppercase;
color:var(--copper);margin:0 0 14px}
h1{font-size:1.5rem;margin:0 0 18px;font-weight:600}
input{width:100%;background:#fff;border:1px solid var(--rule);border-radius:8px;padding:12px;
font:inherit;font-size:1rem;color:var(--ink)}
input:focus{outline:2px solid var(--copper);outline-offset:1px}
button{margin-top:14px;width:100%;padding:11px 16px;border-radius:999px;border:1px solid var(--ink);
background:var(--ink);color:var(--paper);font-family:var(--mono);font-size:.72rem;

… (1811 bytes in all)
```

### Right password

*sets the session cookie*

```http
POST /login
`Content-Type: application/x-www-form-urlencoded`
```
_Body: 37 bytes of image/png_

→ **302** · `Location: /notes/

```json
<!doctype html>
<html lang=en>
<title>Redirecting...</title>
<h1>Redirecting...</h1>
<p>You should be redirected automatically to the target URL: <a href="/notes/">/notes/</a>. If not, click the link.

```

## 4. Writing and reading an object

The path carries the identity, so the body need not. A write replaces the whole object: fields omitted are removed, and the answer is the public view.

### Create

*no @id in the body: the path carries the identity*

```http
PUT /objects/urn:capture:demo
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "Note",
  "slug": "notes/demo",
  "title": "A demonstration note",
  "body": "The first line.\n\nAnd a second paragraph.",
  "tags": [
    "demo",
    "capture"
  ]
}
```
→ **201**

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "urn:capture:demo",
  "@type": "Note",
  "body": "The first line.\n\nAnd a second paragraph.",
  "lastModified": "2026-12-08T14:28:38+00:00",
  "slug": "notes/demo",
  "tags": [
    "demo",
    "capture"
  ],
  "title": "A demonstration note",
  "version": 1
}
```

### Read by id

```http
GET /objects/urn:capture:demo
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "urn:capture:demo",
  "@type": "Note",
  "body": "The first line.\n\nAnd a second paragraph.",
  "lastModified": "2026-12-08T14:28:38+00:00",
  "slug": "notes/demo",
  "tags": [
    "demo",
    "capture"
  ],
  "title": "A demonstration note",
  "version": 1
}
```

### Read by slug

```http
GET /objects/notes/demo
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "urn:capture:demo",
  "@type": "Note",
  "body": "The first line.\n\nAnd a second paragraph.",
  "lastModified": "2026-12-08T14:28:38+00:00",
  "slug": "notes/demo",
  "tags": [
    "demo",
    "capture"
  ],
  "title": "A demonstration note",
  "version": 1
}
```

### Write again

*the whole object is replaced; omitted fields are gone*

```http
PUT /objects/urn:capture:demo
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "Note",
  "slug": "notes/demo",
  "title": "A renamed title",
  "body": "Short.",
  "tags": [
    "demo",
    "capture"
  ]
}
```
→ **200**

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "urn:capture:demo",
  "@type": "Note",
  "body": "Short.",
  "lastModified": "2026-12-08T14:28:38+00:00",
  "slug": "notes/demo",
  "tags": [
    "demo",
    "capture"
  ],
  "title": "A renamed title",
  "version": 2
}
```

### A body with no type

```http
PUT /objects/urn:capture:bad
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "@context": "https://sodea.org/context/1",
  "title": "no type"
}
```
→ **400**

```json
{
  "msg": "Invalid object: '@type' is a required property\n\nFailed validating 'required' in schema:\n    {'$schema': 'https://json-schema.org/draft/2020-12/schema',\n     'type': 'object',\n     'required': ['@context', '@id', '@type'],\n     'properties': {'@context': {'oneOf': [{'type': 'string'},\n                                           {'type': 'object'},\n                                           {'type': 'array'}]},\n                    '@id': {'type': 'string'},\n                    '@type': {'type': 'string'},\n                    'version': {'type': 'integer'},\n                    'lastModified': {'type': 'string'},\n                    '_private': {'type': 'object'}},\n     'additionalProperties': True}\n\nOn instance:\n    {'@context': 'https://sodea.org/context/1',\n     'title': 'no type',\n     '@id': 'urn:capture:bad'}"
}
```

### A slug that is not allowed

```http
PUT /objects/urn:capture:badslug
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "Note",
  "slug": "Notes/Upper Case"
}
```
→ **400**

```json
{
  "msg": "Invalid slug: lower-case letters, digits, '-' and '_' in segments joined by '/', no empty segment, no leading or trailing '/'",
  "slug": "Notes/Upper Case"
}
```

### A slug already taken

*the answer names the object that holds it*

```http
PUT /objects/urn:capture:second
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "Note",
  "slug": "notes/demo"
}
```
→ **409**

```json
{
  "held_by": "urn:capture:demo",
  "msg": "Slug already in use",
  "slug": "notes/demo"
}
```

## 5. The collection

The collection answers with an envelope, not a bare array, and never carries `_private`. The full view needs the write credential.

### List

```http
GET /objects
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@graph": [
    {
      "@context": "https://sodea.org/context/1",
      "@id": "urn:capture:demo",
      "@type": "Note",
      "body": "Short.",
      "lastModified": "2026-12-08T14:28:38+00:00",
      "slug": "notes/demo",
      "tags": [
        "demo",
        "capture"
      ],
      "title": "A renamed title",
      "version": 2
    }
  ]
}
```

### List by type

```http
GET /objects?type=Note
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@graph": [
    {
      "@context": "https://sodea.org/context/1",
      "@id": "urn:capture:demo",
      "@type": "Note",
      "body": "Short.",
      "lastModified": "2026-12-08T14:28:38+00:00",
      "slug": "notes/demo",
      "tags": [
        "demo",
        "capture"
      ],
      "title": "A renamed title",
      "version": 2
    }
  ]
}
```

### List by tag

```http
GET /objects?tag=demo
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@graph": [
    {
      "@context": "https://sodea.org/context/1",
      "@id": "urn:capture:demo",
      "@type": "Note",
      "body": "Short.",
      "lastModified": "2026-12-08T14:28:38+00:00",
      "slug": "notes/demo",
      "tags": [
        "demo",
        "capture"
      ],
      "title": "A renamed title",
      "version": 2
    }
  ]
}
```

### List by prefix

```http
GET /objects?prefix=notes/
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@graph": []
}
```

### The collection never carries _private

*compare with the full view below*

```http
GET /objects?type=Note
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@graph": [
    {
      "@context": "https://sodea.org/context/1",
      "@id": "urn:capture:demo",
      "@type": "Note",
      "body": "Short.",
      "lastModified": "2026-12-08T14:28:38+00:00",
      "slug": "notes/demo",
      "tags": [
        "demo",
        "capture"
      ],
      "title": "A renamed title",
      "version": 2
    }
  ]
}
```

### The full view needs the key

```http
GET /objects?full=1
`Accept: application/json`
```
→ **401**

```json
{
  "msg": "full view requires the same credential as a write"
}
```

### The full view

```http
GET /objects?full=1&prefix=urn:capture
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@graph": [
    {
      "@context": "https://sodea.org/context/1",
      "@id": "urn:capture:demo",
      "@type": "Note",
      "body": "Short.",
      "lastModified": "2026-12-08T14:28:38+00:00",
      "slug": "notes/demo",
      "tags": [
        "demo",
        "capture"
      ],
      "title": "A renamed title",
      "version": 2
    }
  ]
}
```

## 6. Rendering

`to_<as>`, then `to_text`, then a description built from the envelope.

### Render

```http
GET /objects/urn:capture:demo/render
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@id": "urn:capture:demo",
  "@type": "Note",
  "as": "text",
  "rendered_by": "default",
  "text": "A renamed title\nNote \u00b7 urn:capture:demo \u00b7 version 2\nslug: notes/demo\nbody: Short.\ntags: 2 item(s)",
  "version": 2
}
```

### Render as a representation

*to_short does not exist on this object, so to_text answers*

```http
GET /objects/urn:capture:demo/render?as=short
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@id": "urn:capture:demo",
  "@type": "Note",
  "as": "short",
  "rendered_by": "default",
  "text": "A renamed title\nNote \u00b7 urn:capture:demo \u00b7 version 2\nslug: notes/demo\nbody: Short.\ntags: 2 item(s)",
  "version": 2
}
```

### Render as JSON

```http
GET /objects/urn:capture:demo/render?as=json
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@id": "urn:capture:demo",
  "@type": "Note",
  "as": "json",
  "rendered_by": "json",
  "text": "{\n  \"@context\": \"https://sodea.org/context/1\",\n  \"@type\": \"Note\",\n  \"slug\": \"notes/demo\",\n  \"title\": \"A renamed title\",\n  \"body\": \"Short.\",\n  \"tags\": [\n    \"demo\",\n    \"capture\"\n  ],\n  \"@id\": \"urn:capture:demo\",\n  \"version\": 2,\n  \"lastModified\": \"2026-12-08T14:28:38+00:00\"\n}",
  "version": 2
}
```

## 7. Hooks

Code held in the object, run server-side, given the object and the caller's parameters, with `save`, `load` and `delete` in reach.

### A hook that will not compile

```http
PUT /objects/hooks/broken
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "HookSet",
  "slug": "hooks/broken",
  "_private": {
    "hooks": {
      "count": {
        "language": "python",
        "code": "def run(:\n"
      }
    }
  }
}
```
→ **400**

```json
{
  "hook": "count",
  "msg": "Hook 'count' will not compile: line 1: invalid syntax"
}
```

### Create a hook set

```http
PUT /objects/hooks/capture
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "HookSet",
  "slug": "hooks/capture",
  "_private": {
    "hooks": {
      "count": {
        "language": "python",
        "code": "def run(obj, params, save, load, delete):\n    return {'words': len(str(obj.get('body','')).split()),\n            'asked': params.get('x')}"
      }
    }
  }
}
```
→ **201**

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "hooks/capture",
  "@type": "HookSet",
  "lastModified": "2026-12-08T14:28:38+00:00",
  "slug": "hooks/capture",
  "version": 1
}
```

### Call a hook

```http
POST /objects/hooks/capture/hooks/count
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "x": "a parameter"
}
```
→ **200**

```json
{
  "asked": "a parameter",
  "words": 0
}
```

### Call a hook that is not there

```http
POST /objects/hooks/capture/hooks/missing
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{}
```
→ **400**

```json
{
  "hook": "missing",
  "msg": "Hook 'missing' not found on hooks/capture"
}
```

### A hook given by reference

```http
PUT /objects/urn:capture:ref
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "Note",
  "slug": "notes/ref",
  "body": "one two three",
  "_private": {
    "hooks": {
      "count": {
        "$ref": "hooks/capture#count"
      }
    }
  }
}
```
→ **201**

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "urn:capture:ref",
  "@type": "Note",
  "body": "one two three",
  "lastModified": "2026-12-08T14:28:38+00:00",
  "slug": "notes/ref",
  "version": 1
}
```

### Call the referring hook

*the referenced code runs, one hop*

```http
POST /objects/urn:capture:ref/hooks/count
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "x": "through the reference"
}
```
→ **200**

```json
{
  "asked": "through the reference",
  "words": 3
}
```

### A hook that writes another object

```http
PUT /objects/urn:capture:writer
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "Note",
  "slug": "notes/writer",
  "_private": {
    "hooks": {
      "make": {
        "language": "python",
        "code": "def run(obj, params, save, load, delete):\n    target = {'@context': 'https://sodea.org/context/1', '@id': 'urn:capture:made',\n              '@type': 'Note', 'title': 'made by a hook'}\n    save(target)\n    return target['@id']"
      }
    }
  }
}
```
→ **201**

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "urn:capture:writer",
  "@type": "Note",
  "lastModified": "2026-12-08T14:28:38+00:00",
  "slug": "notes/writer",
  "version": 1
}
```

### Run the writing hook

```http
POST /objects/urn:capture:writer/hooks/make
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{}
```
→ **200**

```json
"urn:capture:made"
```

### Read what the hook wrote

```http
GET /objects/urn:capture:made
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "urn:capture:made",
  "@type": "Note",
  "title": "made by a hook"
}
```

## 8. Events

An event names its type and is fanned out to objects with an `onEvent` hook.

### Publish an event without a type

```http
POST /events
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "kind": "capture"
}
```
→ **400**

```json
{
  "msg": "Missing 'eventType' in event"
}
```

### Publish an event

```http
POST /events
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "eventType": "capture",
  "payload": {
    "where": "the specification"
  }
}
```
→ **200**

```json
{
  "event": {
    "eventType": "capture",
    "payload": {
      "where": "the specification"
    }
  },
  "status": "accepted"
}
```

## 9. Media

Bytes are content-addressed by sha256 and kept out of the JSON.

### Upload a picture

```http
POST /media
`Content-Type: image/png`
```
_Body: 67 bytes of image/png_

→ **201**

```json
{
  "bytes": 67,
  "mime": "image/png",
  "sha256": "ebf4f635a17d10d6eb46ba680b70142419aa3220f228001a036d311a22ee9d2a",
  "slug": "media/ebf4f635a17d10d6",
  "url": "/media/ebf4f635a17d10d6eb46ba680b70142419aa3220f228001a036d311a22ee9d2a.png"
}
```

### Fetch the picture

```http
GET /media/ebf4f635a17d10d6eb46ba680b70142419aa3220f228001a036d311a22ee9d2a.png
`X-API-Key: <dev key>`
```
→ **200**

```json
(binary: 67 bytes of image/png)
```

### Delete the picture

```http
DELETE /media/ebf4f635a17d10d6eb46ba680b70142419aa3220f228001a036d311a22ee9d2a.png
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "deleted": "ebf4f635a17d10d6eb46ba680b70142419aa3220f228001a036d311a22ee9d2a.png",
  "object": "media/ebf4f635a17d10d6"
}
```

### A type that is not allowed

```http
POST /media
`Content-Type: text/plain`
```
_Body: 10 bytes of image/png_

→ **415**

```json
{
  "allowed": [
    "application/pdf",
    "image/gif",
    "image/heic",
    "image/jpeg",
    "image/png",
    "image/svg+xml",
    "image/tiff",
    "image/webp"
  ],
  "msg": "unsupported type",
  "type": "text/plain"
}
```

## 10. Migrations

Preview computes and writes nothing; apply runs the plan once; undo puts the values back.

### Preview a migration

```http
POST /migrations/preview
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "name": "add an owner",
  "changes": [
    {
      "op": "set",
      "path": "owner",
      "value": "skystrategy"
    }
  ],
  "select": {
    "ids": [
      "urn:capture:demo"
    ]
  }
}
```
→ **200**

```json
{
  "@context": "https://sodea.org/context/dev",
  "@id": "urn:dev:sodea:migration:ed4ec5aafe61",
  "@type": "Migration",
  "changeable": 1,
  "changes": [
    {
      "op": "set",
      "path": "owner",
      "value": "skystrategy"
    }
  ],
  "createdAt": "2026-12-08T14:28:38+00:00",
  "items": [
    {
      "@id": "urn:capture:demo",
      "@type": "Note",
      "applied": [
        {
          "from": null,
          "op": "set",
          "path": "owner",
          "to": "skystrategy"
        }
      ],
      "before": {
        "owner": null
      },
      "changes": true,
      "errors": [],
      "skipped": [],
      "valid": true,
      "version": 2
    }
  ],
  "missing": [],
  "name": "add an owner",
  "planHash": "6a39b0cdfa9d2f8ed98d5472729b740060d27eb7ed36a2eb0e2179bbce7320df",
  "planned": 1,
  "selector": {
    "ids": [
      "urn:capture:demo"
    ]
  },
  "status": "preview"
}
```

### Apply the migration

```http
POST /migrations/apply
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "migration": "urn:dev:sodea:migration:ed4ec5aafe61"
}
```
→ **200**

```json
{
  "counts": {
    "updated": 1
  },
  "migration": "urn:dev:sodea:migration:ed4ec5aafe61",
  "results": [
    {
      "@id": "urn:capture:demo",
      "changes": [
        {
          "from": null,
          "op": "set",
          "path": "owner",
          "to": "skystrategy"
        }
      ],
      "from": 2,
      "status": "updated",
      "to": 3
    }
  ],
  "status": "applied"
}
```

### Applying it again

*refused: a migration runs once*

```http
POST /migrations/apply
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "migration": "urn:dev:sodea:migration:ed4ec5aafe61"
}
```
→ **409**

```json
{
  "msg": "migration already applied",
  "status": "applied"
}
```

### Undo the migration

```http
POST /migrations/undo
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "migration": "urn:dev:sodea:migration:ed4ec5aafe61"
}
```
→ **200**

```json
{
  "counts": {
    "reverted": 1
  },
  "migration": "urn:dev:sodea:migration:ed4ec5aafe61",
  "results": [
    {
      "@id": "urn:capture:demo",
      "status": "reverted",
      "version": 4
    }
  ]
}
```

### The governed field after undo

```http
GET /objects/urn:capture:demo
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "urn:capture:demo",
  "@type": "Note",
  "body": "Short.",
  "lastModified": "2026-12-08T14:28:38+00:00",
  "slug": "notes/demo",
  "tags": [
    "demo",
    "capture"
  ],
  "title": "A renamed title",
  "version": 4
}
```

### Preview with no changes

```http
POST /migrations/preview
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{}
```
→ **400**

```json
{
  "msg": "changes must be a non-empty list"
}
```

## 11. Aliases and deletion

Look an object up by an old name, then remove it and look again.

### An object that keeps an old slug

*the alias list is the client's, not the server's*

```http
PUT /objects/urn:capture:twin
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "Note",
  "slug": "notes/twin",
  "_private": {
    "slugAliases": [
      "notes/first-name"
    ]
  }
}
```
→ **201**

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "urn:capture:twin",
  "@type": "Note",
  "lastModified": "2026-12-08T14:28:38+00:00",
  "slug": "notes/twin",
  "version": 1
}
```

### The old slug resolves

```http
GET /objects/notes/first-name
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "urn:capture:twin",
  "@type": "Note",
  "lastModified": "2026-12-08T14:28:38+00:00",
  "slug": "notes/twin",
  "version": 1
}
```

### An old id keeps working as an alias

```http
PUT /objects/urn:capture:moved
`X-API-Key: <dev key>`, `Content-Type: application/ld+json`
```
```json
{
  "@context": "https://sodea.org/context/1",
  "@type": "Note",
  "slug": "notes/moved",
  "_private": {
    "aliases": [
      "urn:capture:before-the-move"
    ]
  }
}
```
→ **201**

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "urn:capture:moved",
  "@type": "Note",
  "lastModified": "2026-12-08T14:28:38+00:00",
  "slug": "notes/moved",
  "version": 1
}
```

### The old id resolves

```http
GET /objects/urn:capture:before-the-move
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@context": "https://sodea.org/context/1",
  "@id": "urn:capture:moved",
  "@type": "Note",
  "lastModified": "2026-12-08T14:28:38+00:00",
  "slug": "notes/moved",
  "version": 1
}
```

### Delete

```http
DELETE /objects/urn:capture:twin
`X-API-Key: <dev key>`
```
→ **200**

```json
{
  "@id": "urn:capture:twin",
  "status": "deleted"
}
```

### Read after deletion

*gone: 404, not 410 — the server keeps no tombstone*

```http
GET /objects/urn:capture:twin
`X-API-Key: <dev key>`
```
→ **404**

```json
{
  "@id": "urn:capture:twin",
  "msg": "Not Found"
}
```

### Read a deleted slug

```http
GET /objects/notes/twin
`X-API-Key: <dev key>`
```
→ **404**

```json
{
  "@id": "notes/twin",
  "msg": "Not Found"
}
```

## 12. The hook contract

```python
def run(obj, params, save, load, delete):
    ...
```

- Python hooks run **in the server process**, with no timeout. JavaScript hooks run in a
  subprocess and are killed at `hook_timeout` (2000 ms).
- Builtins are restricted (no `import`, no `open`, no `eval`) — which is a guard against
  accident, not a sandbox: a hook author can still do harm.
- Injected: `json`, `datetime_now`, `publish`, `http_get`, `llm`, `search`, `fetch_page`,
  `logger`.
- `load()` takes an `@id`. `save()` writes the dict it is given — the subject or a new
  object — and does not bump `version` for the subject.
- A `$ref` is resolved one hop at call time; a broken reference fails when called.
- A hook is compiled when written and refused (`400`) if it does not compile or has no `run`.
- `onCreate` and `onUpdate` fire on a write, unless the writer sends `X-Suppress-Hooks: 1`.

## 13. Storage and backup

- `storage_backend` is `file` (one JSON document, replaced atomically, one process at a
  time) or `mongo`.
- No previous bodies are kept: `version` counts, it does not archive.
- `app/backup.py` writes a bundle (`build_bundle`), reads one back into an empty instance
  (`import_bundle`) and checks it (`verify_bundle`), carrying ids, links, schedules and
  access rules.

## 14. Configuration

A deployment needs `auth_mode`, `dev_api_key`, `storage_backend` and `storage_path`; the
rest have defaults. `auth_mode` is `password` (one password, no accounts) or `none`.
`start_background: false` stops the scheduler and the work queue so a test can run.

## 15. Not part of the server

The route table of SPEC-1 mixed the server with the browser apps it happens to serve:
`/notes/`, `/laws/`, `/library/`, `/map/`, `/inspire/`, `/design/`, `/portfolio/`,
`/activities/`, `/fountain/`, `/signal/`, `/daily/`. Those are mounts of `static/`
directories, they carry no contract, and an implementation of the server need not have
them. They are named here so that no one mistakes them for the server's surface.

