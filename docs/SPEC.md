# Morpheus — SPEC-5: server-only reconstruction contract

**Baseline:** `app.zip` supplied 8 December 2026; application identifies itself as `Morpheus`, `1.0.0-consolidated`. **Status:** reconstruction-informed candidate; SPEC-4 was independently exercised according to the supplied feedback, but this revision has not been tested.

## 0. Scope and interpretation

You are building to this document and to the conformance suite. The suite is the arbiter; where the two disagree, record the discrepancy and follow the suite for the judged compatibility profile. Do not silently choose between them. A suite assertion that requires an excluded security defect must be escalated as a profile conflict rather than silently implemented. Where neither specifies an observable outcome, register the question; do not silently guess. Completion requires the supplied suite to pass and every implementation decision and deviation to be recorded. A passing suite is evidence for its tested domain, not proof of all possible behaviour.

**Contract:** only outcomes observable by HTTP requests (including sequences of hook calls and their side effects), interoperable persisted files or externally observable service exchanges are required. Configuration is judged by its observable effects. Internal structure, algorithms, language, framework, function names outside portable interfaces, thread models and performance optimizations are incidental by default. **Incidental:** descriptive reference behaviour may differ; tests must not assert it. **Defect exclusion:** observed undesirable behaviour is not a required outcome and must not be silently fixed; document every deviation, its affected inputs and expected effects. Defect exclusions override baseline descriptions. Appendices are non-normative except where explicitly referenced as test inputs. Ordering is unspecified unless required; normalize generated timestamps and IDs only as declared by the suite. JSON object key order is irrelevant except in explicitly specified canonical digest inputs. Unspecified malformed-input outcomes are recorded as uncertainties, not new requirements.

The archive contains application modules and static assets, not the deployment launcher, live configuration, external schemas, external mounts, installed dependency versions, operational tools or original conformance suite. These cannot be reconstructed exactly from the archive. Scope revision: the bundled app/static tree and all app-specific hosting routes are excluded from reconstruction and conformance. Fountain, Notes and other client applications are independent products. Generic configurable directory mounting is retained as a server capability, not a requirement to bundle any application. Authentication remains in scope; its historical default redirect is retained for protocol compatibility, without requiring the destination application to exist. No class-specific runtime exists beyond type-schema validation. No object federation or distributed execution is present.

### Cross-cutting defect exclusions

These exclusions apply throughout, even where baseline procedural descriptions retain the observed behaviour for clarity: missing access checks or untrusted actor identity, unrestricted CORS origins, absent metrics instrumentation, malformed non-object PUT bodies and malformed hook maps, unsafe redirects, weak secret generation, unrestricted network or filesystem access, insufficient hook isolation and resource limits, unbounded direct event recursion, unsafe cache headers for protected resources, migration plan tampering, null/absence loss during undo, media digest-prefix collisions, and unsafe concurrent writes or duplicate work execution. Stronger security and consistency are permitted in these cases. No requirement to expose an exploit or reproduce data loss. For valid authorized operations, preserve the documented request/response and state transitions. Internal timing, logging, temporary filenames, metrics implementation and framework-dependent formatting are incidental unless explicitly part of a public format or configured semantic limit.

## 1. Configuration and boot

Defaults (JSON values):

```json
{
  "storage_backend":"file", "storage_path":"./data", "mongo_uri":"", "mongo_db":"morpheus_db",
  "schema_path":"./schemas", "strict_schemas":false,
  "auth_mode":"auto", "dev_api_key":"dev-key-123", "auth0_domain":"", "auth0_audience":"",
  "llm_base_url":"https://api.deepseek.com", "llm_model":"deepseek-chat", "llm_models":"deepseek-chat,deepseek-flash",
  "llm_api_key":"", "llm_max_tokens":700, "search_count":8, "fetch_max_chars":12000, "llm_timeout":40.0,
  "mounts":{}, "auth_password":"", "session_secret":"", "session_days":30,
  "hook_timeout":2000, "max_hook_memory":10485760,
  "cors_enabled":true, "debug":false, "start_background":true,
  "public_prefixes":["urn:dev:sodea","urn:dev:skystrategy"]
}
```

For configuration loading, start with defaults, overlays JSON file properties (unknown keys raise ValueError `Unknown configuration key: KEY`), then environment overrides. Only these nonempty environment variables are recognized: MONGO_URI sets mongo_uri and switches file to mongo if MORPHEUS_STORAGE is absent; MORPHEUS_STORAGE sets backend; MORPHEUS_DEV_KEY sets dev_api_key; AUTH0_DOMAIN and AUTH0_AUDIENCE set their counterparts. **Incidental:** the reference Config() constructor alone does not read environment; its load method applies overrides. auto chooses auth0 when domain is truthy, otherwise dev; any resolved mode other than auth0 uses dev. **Incidental:** reference as_dict masks nonempty dev_api_key and mongo_uri with `***`, not other secrets. No automatic type conversion of JSON configuration. Use `auth_mode: "dev"` for the deterministic test profile. The documented modes are `auto`, `dev`, `auth0`; `none` is not a no-authentication mode. The reference falls back to dev for unrecognized resolved modes; do not use that fallback as a test configuration. Backend name is lowercased for dispatch; empty means file; mongo requires URI; unknown backend fails initialization. When cors_enabled is true, support cross-origin requests according to the deployment’s security policy. **Defect exclusion:** the reference permits all origins using Flask-CORS defaults; unrestricted origins are not required. **Incidental:** debug has no effect within the reference factory itself.

Events are synchronous. If start_background is true, scheduled hooks and pending work are processed as specified in §7. False disables both, not events. Register the specified routes, including optional metrics. The source does not define host/port, TLS termination, process manager, or shutdown protocol.

## 2. Objects, storage and validation

Base schema (JSON Schema draft 2020-12):

```json
{"$schema":"https://json-schema.org/draft/2020-12/schema","type":"object","required":["@context","@id","@type"],"properties":{"@context":{"oneOf":[{"type":"string"},{"type":"object"},{"type":"array"}]},"@id":{"type":"string"},"@type":{"type":"string"},"version":{"type":"integer"},"lastModified":{"type":"string"},"_private":{"type":"object"}},"additionalProperties":true}
```

On HTTP PUT, validate against base and then against `<schema_path>/<lowercase @type>.json` if present. Missing path/schema with strict=true fails; strict=false falls back to base. Existing schemas are enforced even when strict=false. Reads do not perform schema validation: GET and collection responses may contain records written by raw hook saves, media or migrations that would not pass PUT validation. Apply access control and projection normally; do not reject or omit a readable record solely because it fails the current schema. No general JSON-LD expansion, relationship checks or class inheritance. `slug` is optional and may be null. An explicit empty string is invalid and returns 400 on PUT. ID need only be a string in validator, and HTTP PUT assigns it from path. Top-level public projection removes exactly `_private`; nested keys remain untouched.

**Incidental implementation interface:** storage primitives are deliberately lower-level than HTTP: load exact ID or return None; save replaces entire object, requires @id (file backend BadRequest if missing), delete exact ID if present (otherwise no-op), list all or exact top-level key/value matching (file backend), exists exact ID (file backend only). **Contract:** raw hook storage operations have no automatic validation, lifecycle hooks, version or timestamp assignment; security exclusions still apply to authorization. **Persisted format contract:** file backend creates `<storage_path>/objects/`; one JSON document per object, filename is URL percent-encoded ID (Python quote safe="") plus `.json`; UTF-8, indent 2, ensure_ascii=False. Save must publish a complete object atomically: a concurrent reader of an existing object sees the old or new complete JSON document, never a partially written document, assuming a successful replacement and no competing writer corrupting the staging file. This is not a multi-writer consistency guarantee. **Incidental:** the reference writes a sibling `.json.tmp` and replaces the target; indentation and Unicode serialization style are incidental. **Reference implementation (incidental):** read each `*.json` for list; unreadable files log warning and are skipped; individual load errors propagate. No locking, uniqueness transaction, tombstone or history file. **Mongo persisted format contract:** database mongo_db, collection `objects`, identity field @id; API projections omit Mongo `_id`. **Incidental:** native query filters, replace_one upsert, delete_one and absence of explicitly established indexes. No cross-object transaction or concurrent read-modify-write consistency is guaranteed by the reference; stronger consistency is allowed.

Resolution for GET/render/history/hook: empty reference fails. If reference contains colon, load exact ID first, then scan `_private.aliases` membership, first match. Otherwise scan live slug first, then `_private.slugAliases`, first match. No fallback to exact colonless ID. PUT/DELETE and hook storage helpers use exact IDs, not this resolution. Slug validation on PUT only: pattern `^[a-z0-9](?:[a-z0-9_-]*[a-z0-9])?(?:/[a-z0-9](?:[a-z0-9_-]*[a-z0-9])?)*$` using Python regex match semantics. Segments start/end alphanumeric. None bypasses check. Scan other objects for same slug or membership in their slugAliases; conflicts return 409. No automatic aliases on rename; caller supplies them. Aliases themselves are not validated for uniqueness. Within each resolution phase, if multiple objects match, the chosen object is unspecified; the reference scans filesystem glob order (Mongo enumeration order for Mongo). No stable ordering or tie-break is required. Clients must avoid ambiguous aliases. Deletion frees names; subsequent lookup returns 404 unless another object resolves. No stored revision history.

## 3. Authentication and ACL

### 3.1 Wire-level credential and header contract (clarified 2026-12-08)

All HTTP field **names** are matched case-insensitively, including every name in the following table. `X-API-Key`, `X-Api-Key` and `x-api-key` are the same field. Do not require a particular spelling in a normalized header map. Field values are not generally case-folded.

| Field name | Value matching / effect |
|---|---|
| `X-API-Key` | Exact case-sensitive configured key, no application-level trimming. Nonempty value takes precedence over Authorization even when invalid. |
| `Authorization` | Exact case-sensitive prefix `Bearer ` (one ASCII space), remainder compared exactly in dev mode; lowercase `bearer` is not accepted. Auth0 uses the same prefix. |
| `X-Actor` | Trim surrounding whitespace, compare actor to ACL entries case-sensitively; empty becomes absent. Caller assertion, not proof of identity. |
| `X-Suppress-Hooks` | Exactly `1` suppresses PUT lifecycle hooks; `true`, `0` and absent do not. Does not suppress migration apply hooks. |
| `X-Forwarded-Proto` | Exactly `https` (or actual secure request) sets Secure on login cookie. |
| `X-Filename` | Trim, truncate to first 200 characters; nonempty sets originalName on upload. |
| `Content-Type` | Media upload: take portion before semicolon, trim and lowercase; match MIME keys in §9. Object PUT parses JSON even with another content type. |
| `Accept` | Media-type matching determines whether an unauthenticated GET redirects or returns JSON 401 when password gate is enabled; see §3. |
| `Cookie` | Cookie name `morpheus_session` and signed token values are case-sensitive. |

A valid owner session is sufficient even with an invalid API key. An API key is not a substitute for an actor on an ACL-restricted operation. If duplicate credential fields are received, the reference framework's combination rules are not specified; see uncertainty register.

Dev credential: nonempty `X-API-Key`, otherwise exact case-sensitive `Authorization: Bearer KEY`. Must equal configured dev_api_key; invalid returns 401 `{"msg":"Missing or invalid credential (X-API-Key or Bearer dev key)"}`. Auth0 uses Bearer JWT, RS256, issuer `https://DOMAIN/`, configured audience; fetch JWKS from `https://DOMAIN/.well-known/jwks.json` with 5s timeout, cache keys indefinitely, select by kid. Missing bearer → 401 `Missing bearer token`; unmatched key → `No matching signing key`; other verification failure → `Invalid token`. **Defect exclusion:** verified claims are not forwarded to ACL evaluation by the reference factory; stronger authenticated identity binding is allowed.

Password gate is enabled if auth_password stripped is nonempty. Every in-scope request (including `/`, public routes, media, metrics, and configured directory mounts) must then have valid owner cookie or credential, except exact `/login`, `/logout`, `/health/live`, `/health/ready`, `/favicon.ico`, and paths beginning `/static/`. Without credential, GET whose Flask accept_mimetypes.accept_html is true redirects 302 to `/login?next=` + URL-quoted path (safe slash, query discarded); otherwise 401 `{"msg":"authentication required","login":"/login"}`. With gate disabled reads are generally open. **Defect exclusion:** media has no separate write guard in the reference; requiring credentials for media writes is permitted. PUT/DELETE objects, POST hooks, events and migrations always require credential or valid owner cookie, irrespective of password gate. Full object view also requires it, returning 401 `full view requires the same credential as a write` if gate has not already rejected request.

Login GET returns HTML password form; if gate disabled redirects to /notes/. POST form field password compared against untrimmed configured password via constant-time compare; wrong password returns HTML with `That is not the password.` (200). Correct sets cookie and redirects to next query value if starts with `/`, else `/notes/`. The `/notes/` default is a historical redirect target only, not a required route; clients may supply `next` to choose their own destination. Cookie name `morpheus_session`, HttpOnly, SameSite=Lax, Secure if HTTPS or X-Forwarded-Proto exactly https, Max-Age days*86400 (session_days or 30). Token `owner:EXPIRY.SIGNATURE`, expiry integer epoch seconds now + days*86400; signature base64url without padding of HMAC-SHA256(secret bytes, UTF-8 payload). Secret is UTF-8 configured session_secret or bytes read/stripped from `<storage_path>/.session_secret`; if missing, generate a cryptographically random secret and persist with restricted permissions where supported. **Defect exclusion:** the reference’s time-derived secret is not required. Existing cookies must interoperate using shared secret. Valid if signature matches, claimed user owner, expiry >= current time. Logout GET deletes cookie and redirects /login. Changing password does not invalidate tokens. **Defect exclusion:** protocol-relative redirect targets may be rejected.

ACL shape `_private.acl: {"read":["alice"],"write":["alice"]}`. Missing/non-dict/empty ACL or falsy operation allowlist permits. In the legacy profile, the actor is the stripped X-Actor header or None. **Defect exclusion:** X-Actor is an unauthenticated assertion by the caller, not proof of identity. In dev mode a client with access can assert any actor name and satisfy an ACL listing that name. The reference does not forward verified JWT claims to ACL evaluation even in Auth0 mode. A hardened implementation may bind the actor to authenticated identity instead. The ACL check itself is contract; historical gaps in its enforcement and untrusted identity binding are not. Restricted operation with no actor → 401 `object is restricted: an identity is required (X-Actor)`; actor outside allowlist → 403 `object is restricted: ACTOR may not read ID` (or write). Read ACL applied to normal collection, GET and render. Write ACL applied to existing object on PUT and DELETE; create does not check new ACL. **Defect exclusion:** the reference bypasses read ACL for full view and public/history/hook endpoints, checks migration preview/apply ACL only for truthy actor, and omits undo ACL. These bypasses are not required. Raw storage and background processing are internal capabilities; execution authorization may be strengthened.

## 4. HTTP API

JSON responses have application/json; **Incidental:** the reference uses Flask JSON serialization; JSON shape and values are the contract. JSON body readers use forced, silent parsing with falsy result replaced by `{}` unless noted. 200 default. Route variables `<path:...>` allow slash. **Incidental:** automatic HEAD and OPTIONS follow the reference framework conventions; exact generated headers and bodies are not specified. Unknown routes use framework 404. Errors below use JSON `msg` with exact indicated additional fields. For full mode use `full=1` exactly.

| Method | Path | Contract |
|---|---|---|
| GET | / | `{name:"Morpheus",version:"1.0.0-consolidated",storage:config.storage_backend,auth:resolved mode actually used}` |
| GET | /health/live | `{status:"ok"}` |
| GET | /health/ready | `{status:"ready",storage:config.storage_backend}` (no backend ping) |
| GET, POST | /login | §3 |
| GET | /logout | §3 |
| GET | /objects | list below |
| GET, PUT, DELETE | /objects/<path:oid> | CRUD below |
| GET | /objects/<path:oid>/render | §5 |
| GET | /objects/<path:oid>/history | §10 |
| POST | /objects/<path:oid>/hooks/<hook> | §6 |
| GET | /public/objects | prefix list below |
| GET | /public/objects/<path:oid> | prefix get below |
| POST | /events | §7 |
| POST | /migrations/preview | §8 |
| POST | /migrations/apply | §8 |
| POST | /migrations/undo | §8 |
| GET | /migrations/<path:mid> | §8 |
| POST | /media | §9 |
| GET, DELETE | /media/<path:filename> | §9 |
| GET | /metrics | optional §12 |

### 4.1 Collection

GET /objects accepts optional nonempty `type` (exact @type), `prefix` (literal startswith @id, no boundary check), `tag` (exact element membership in a tags array, or no match when missing/null/empty). **Incidental:** the reference uses substring membership for string-valued tags (e.g. `tags:"lawsoflife"` matches `tag=law`); tests must not require this for non-array tags. Apply all filters conjunctively, then ACL. Response MUST be a JSON object with the `@graph` array, never a bare array, including when empty (`{"@graph":[]}`). Default public projection and only readable objects. full=1 returns full objects after credential check, subject to the ACL defect exclusions in §3; unrestricted inclusion of restricted objects is not required. No pagination, sorting, field projection beyond _private, or query language.

### 4.2 Single-object CRUD

GET resolves §2, missing → 404 `{"msg":"Not Found","@id":requested}`. Full view requires write credential, returns whole object. Normal view checks read ACL (refusal includes canonical @id), returns projection.

PUT exact path ID, authorized: take JSON object body, overwrite `@id` with path; check Python hooks (§6) then slug, then base/type schema, in that order. Invalid slug 400 `{"msg":"Invalid slug: lower-case letters, digits, '-' and '_' in segments joined by '/', no empty segment, no leading or trailing '/'","slug":supplied}`; duplicate 409 `{msg:"Slug already in use",slug:slug,held_by:otherID}`. Validation errors 400 `msg="Invalid object: " + validator exception`. Load existing by exact ID and check its write ACL. Full replacement (omitted fields disappear). Assign version 1 for create, otherwise int(existing.version default 0)+1. Assign lastModified UTC ISO8601 seconds with +00:00 offset. Save BEFORE invoking onCreate/onUpdate on incoming object, if hook name present; params {}; `X-Suppress-Hooks: 1` skips this invocation. Hook failure logged but HTTP succeeds; hook return ignored except JS auto-save. Response projection of the in-memory incoming object after hook (not reloaded), 201 create or 200 update. Hooks may mutate it, so response and persisted object need not coincide. No optimistic version precondition. **Defect exclusion:** truthy non-object JSON bodies (e.g. `[1,2,3]`, `"hello"`, `42`) cause HTTP 500 with an HTML framework error page in the reference because assignment to `data["@id"]` fails. A replacement may reject non-object bodies with HTTP 400; the 500 and HTML body are not compatibility requirements. Source-derived illustration (not a captured exchange):

```http
PUT /objects/urn:example:note
X-API-Key: dev-key-123
Content-Type: application/json

{"@context":"https://sodea.org/context/1","@type":"Note","slug":"notes/one","text":"Hello"}
```

Response 201 adds @id `urn:example:note`, version 1 and lastModified; subsequent identical PUT returns 200/version 2. DELETE exact ID: missing 404 as above, check existing write ACL, remove and return `{status:"deleted","@id":oid}`; no onDelete or cascade.

### 4.3 Public prefix view

GET /public/objects requires nonempty prefix (400 `Missing prefix`); if no configured prefix is itself a string prefix of requested prefix, 403 `Prefix not allowed`. Return a JSON object `{"@graph":[...]}`, never a bare array, of projections whose IDs start with requested prefix, with reference ACL bypass excluded as a defect. GET /public/objects/<oid> prepends `urn:` unless already starts urn:. Allowed only if ID equals configured prefix or starts with it followed immediately by `:`, `/` or `#`; otherwise 403 `Object not public`. Exact load (no aliases), 404 Not Found with normalized @id. **Defect exclusion:** list prefix boundary weakness need not be reproduced; boundary enforcement is permitted. Password gate still applies.

## 5. Rendering

Resolve reference and enforce read ACL. Query `as` defaults to text when missing/empty; trim and lowercase. Response JSON `{ "@id":canonicalID,"@type":type,"version":version,"as":want,"rendered_by":name,"text":string }`. For json, name json, text is pretty-printed public object (indent 2, unescaped Unicode). Otherwise select first existing hook of `to_<want>`, `to_text`, invoke with empty params and raw storage capabilities. Failure → 500 `{msg:"<actual hook name> failed: <exception text>","@id":canonicalID}` (e.g. `{"@id":"urn:scratch:boom","msg":"to_text failed: the hook refused"}`); no fallback on failure. Dict return with text key → string representation of its value; None → generic; all else → string representation of result. String values are preserved verbatim. **Incidental:** Python str conversion of non-string values need not be reproduced exactly. rendered_by still hook name when None. If no hook name default. Generic text must provide a human-readable description of the public object, including its identity and type, without exposing `_private`. **Incidental:** reference generic text: first line title or name if truthy; next `TYPE · ID · version VERSION` (type default Object). Iterate object insertion order skipping keys starting @ and version,lastModified,title,name,_private. Scalars (including None) print `key: value` using Python str; strings longer than 400 characters truncate to 400 plus ellipsis `…`; lists print `key: N item(s)`; dicts print `key: {k1, k2, ...}` first six keys. Join lines with LF, no trailing LF. Exact formatting, field order, truncation and collection summaries of generic text are not conformance requirements. **Contract:** this is data as JSON, not an HTML renderer. Rendering can have storage side effects because hooks are not read-only.

## 6. Hook execution contract

`_private.hooks` maps name to `{language:"python"|"js"|"javascript",code:string}` or `{"$ref":"ID#name"}`. Default language python when missing/falsy, lowercase. On PUT, only dictionary hooks without $ref and with Python language are checked: refuse source that is not valid executable Python module code (missing/falsy source is empty), including a bare module-level `return`, `break` or `continue`, even when syntactic parsing alone accepts it. Require a top-level synchronous function definition named `run`; its signature is not checked at PUT. Do not execute source while checking it. Refusal occurs before slug/schema checks and before storage, so a failed create leaves no object and a failed replacement leaves the prior object unchanged. A hook containing `return 1` alone MUST return 400, not be stored for later execution. **Incidental:** the reference parses then compiles the module in exec mode; parsing alone is insufficient. Syntax error reason `line N: MESSAGE`; missing function reason `must define run(obj, params, save, load, delete)`. Return 400 `{msg:"Hook 'NAME' will not compile: REASON",hook:NAME}` (name Python repr). JS and unknown language pass the compile check; unsupported languages fail at execution. **Defect exclusion:** non-dictionary hook definitions and non-dictionary `_private.hooks` are skipped by the reference compile check. A non-dictionary hook map may therefore be stored, but subsequent hook execution raises when the map is accessed. A replacement may reject malformed hook maps or entries on write with 400; no exact execution exception is required for these malformed structures. Ref is resolved exactly once by splitting at first #, default target name same as invoked name if fragment empty; load exact target ID; target hook must contain code. It executes against ORIGINAL subject, not target object. No recursive ref resolution. Errors: `Hook 'NAME' not found on ID`, `Cannot resolve $ref: ID`, `$ref target 'ID#NAME' not found`, `Hook 'NAME' has no code`, `Unsupported hook language: LANG`.

Python: exec source in fresh global scope containing builtins exactly Exception, KeyError, ValueError, bool, dict, enumerate, float, int, isinstance, len, list, max, min, print, range, sorted, str, sum; injected names json (Python module), publish (event engine method), logger (server logger), datetime_now (datetime.datetime.now), http_get, llm, search, fetch_page. Call `run(obj, params, save, load, delete)` positional. obj mutable JSON dictionary, params supplied JSON or {}; save(obj) exact replacement no return, load(id) exact object or None, delete(id) no return. No automatic persistence of mutations/return, no metadata bump or validation. Exception propagated to caller policy. **Defect exclusion:** absent Python time/memory limits and inadequate isolation are not required; impose safe limits without changing ordinary hook semantics.

JavaScript: serialize obj and params as JSON, evaluate code as expression bound to hook (e.g. `(obj, params) => ({answer: params.x})`); if function call with two args, otherwise result is expression value. No async awaiting. Execution must observe hook_timeout milliseconds; no Python helper injection. Return JSON (undefined → null). **Incidental:** the reference uses a Node subprocess, temporary .js file and stdout marker `__RESULT__`, parsing everything after the first marker. The reference has no memory cap (excluded defect). Nonzero exit → `JavaScript hook failed: ` + stripped stderr or stdout first 500 chars; timeout → `JavaScript hook timed out after N ms`; missing node → `node is not installed`; no marker → `JavaScript hook produced no result`. If result is dict containing updatedObject, raw-save that value, then return entire result. **Defect exclusion:** unrestricted Node privileges and absent memory cap are not required. **Incidental:** reference removes temporary file best effort.

POST /objects/<ref>/hooks/<name>: write credential, resolve reference, missing 404; params JSON or {}; execution failure 400 `{msg:str(exception),hook:name}`; return JSON result as-is, None becomes `{status:"ok"}`. No auto version increment. **Defect exclusion:** reference does not enforce object ACL here; enforcement is permitted. Unknown hook names are otherwise allowed. See the following registry for server-initiated calls.

### Server-initiated hook registry

All calls use the subject object and the execution contract above.

| Hook | Trigger | params | Result / failure policy |
|---|---|---|---|
| `onCreate` | Successful initial PUT, after save | `{}` | §4.2; failure logged, no rollback |
| `onUpdate` | Successful replacement PUT or migration apply, after save | `{}` | §4.2 / §8.2; failure logged |
| `to_<as>` / `to_text` | Render request, selection in §5 | `{}` | Text response; failure 500 |
| `onEvent` | Each matching subscription | `{payload,eventType}` | Updates and follow-up event per §7; isolate failures |
| `onTick` | Due private schedule | `{}` | Follow-up event per §7; isolate failures |
| `work` | Pending work object after marking working | `{}` | Hook owns completion; failure persisted per §7 |

No automatic onDelete or undo hook. PUT suppression applies only to PUT lifecycle invocation, not migration apply. Explicit POST hook calls receive the supplied parameters instead.

### 6.1 HTTP helper

`http_get(url, as_json=False, timeout=5, ttl=None)` accepts exact http:// or https:// prefix of stringified url; else HookError `http_get: only http:// and https:// are allowed`. GET User-Agent `Morpheus/1.0 (object hook)`, Accept `application/json, text/csv, text/plain, */*`; read first 200000 bytes, decode UTF-8 with replacement; optionally JSON parse. Cache process-wide by (bool(as_json),url), timestamp before fetch, default TTL 60 seconds; caller TTL controls reuse; errors propagate. TLS certifi if available, else platform default.

### 6.2 LLM helper

`llm(prompt, system=None, max_tokens=None, model=None, temperature=0.2, web=False)` returns provider content text. Config read on factory creation. Missing API key raises `llm: no API key is configured on the server`. Choose explicit model or deepseek-flash when web truthy or configured/default deepseek-chat otherwise. Allowlist comma-separated config stripped; disallowed raises `llm: model MODEL_REPR is not in the allowlist (SORTED_MODELS)`. POST to stripped llm_base_url (default https://api.deepseek.com) + `/chat/completions`, JSON, Bearer configured key. Messages optional system if truthy then user; stringify contents. Payload model,messages,temperature float,max_tokens int(caller value or configured default or 700),stream false. web mode adds tools [{type:"deepseek_web_search"},{type:"deepseek_read_url"}], thinking {type:"disabled"}, removes temperature. **Defect exclusion:** reference does not cap caller max_tokens; safe ceilings are permitted. Timeout configured or 40, certifi optional. HTTP error raises `llm: the provider answered STATUS: BODY` first 200 decoded bytes; other network/JSON failures `llm: request failed: ERROR` first 160 chars. Read choices[0].message.content or empty, malformed choice → `llm: unexpected answer from the provider`; blank text → `llm: the model returned no content (finish_reason=REASON, reasoning=REPR)` reasoning first 160. Successful llm.last dictionary (initially {}) has model,promptTokens,completionTokens,totalTokens,cachedTokens,toolUse from usage.prompt_tokens,completion_tokens,total_tokens,prompt_cache_hit_tokens,server_tool_use respectively (missing null). Shared per factory, not per invocation or object.

### 6.3 Search and page fetch

`search(query,count=None,need_content=False)` requires key (`search: no API key is configured on the server`); POST `/v1/tools/search` to same base, payload query string truncated 128 chars, count int(caller or configured or 8), need_content bool. Map provider results to {title,url,summary (summary or snippet),date,site (site_name),content (provider content if requested else null)}; missing fields null. Return {query:original string,results:list,count:len}; search.last {query,results:len}, initially {}. `fetch_page(url)` requires key (`fetch_page: no API key is configured on the server`), http(s) prefix or `fetch_page: only http:// and https:// are allowed`; POST `/v1/tools/fetch` with {url}; return content or empty truncated to configured fetch_max_chars or 12000; fetch_page.last {url,chars:untruncated length,title}, initially {}. Both POST JSON Bearer key, timeout 40s fixed, certifi optional. Provider HTTP error `PATH answered STATUS: BODY` first 200 bytes; other error `PATH failed: ERROR` first 160 chars.

## 7. Event processing and background work

POST /events requires write credential, JSON event must contain eventType key or 400 `Missing 'eventType' in event`. Publish synchronously, then return `{status:"accepted",event:original}`. publish(event,depth=0) skips falsy eventType, payload defaults {}. Enumerate snapshot from storage.list; each `_private.subscriptions` element that is dict with matching eventType and all filter key/value pairs equal payload.get(key) triggers onEvent if present. No subscription → no delivery. Multiple matches → multiple invocations. Params exactly {payload,eventType}. On result dict, select truthy updatedObject or nested result.updatedObject and raw-save if truthy. If top-level trigger_event dict and depth <4, recursively publish depth+1, else drop. All per-hook errors logged and processing continues. **Defect exclusion:** direct publication must not be required to recurse without a bound. The returned-event depth limit remains contractual; implementations may bound direct publication too. Internal legacy inject_event(event_data) uses same matching and updatedObject handling but ignores trigger_event, does not skip falsy eventType first. No durable event queue, retry or deduplication required.

Scheduler: process due scheduled objects periodically. **Incidental:** the reference uses a daemon loop, samples wall-clock time once per pass, scans objects sequentially and sleeps 0.1s after each pass. Only truthy `_private.schedule`, interval from schedule.interval default `1s`. Parse by stringifying, trim/lowercase, concatenate digits/dots as numeric part and letters as unit part; invalid/missing number → 1s; units ms=.001,s=1,m=60,h=3600, unknown →1 multiplier. Maintain per-ID in-memory last_run initially 0; if now-last_run >= interval invoke onTick with {}, raw storage. Update last_run to pass time on success or exception; dict result containing trigger_event publishes it. Python updatedObject alone not saved by scheduler. Missing onTick logs failure, other objects continue. Restart loses times and ticks immediately when due; no catch-up or persistent lease.

Work queue: periodically process pending work. **Incidental:** the reference uses a daemon loop starting immediately with a 2-second sleep after each pass. **Contract:** for each stored object with top-level status exactly pending and private hooks containing work, set status working and startedAt local naive ISO seconds, raw-save before executing work with {}. Hook owns successful final state, Python return ignored, no automatic completion. On exception reload exact ID or use original, set status failed,error first 400 chars of str(exception), finishedAt local naive ISO seconds, raw-save. No version/time metadata updates other than these fields. Outer loop logs failures and continues next pass. Working objects are not retried on restart. **Incidental:** reference has no concurrency claim/lease across processes; stronger coordination is permitted.

## 8. Migrations (bulk maintenance)

All POST operations require write credential. GET plan only subject to global password gate. Plans are regular persisted objects. No atomic multi-object transaction. Paths are dot-separated dictionary keys, discard empty segments; no array indexing. Set traverses/create dicts, overwriting non-dict intermediates. Remove deletes leaf only, retains empty parent. Add appends unique JSON value to list or creates singleton list; non-list existing value is error. Equality follows Python JSON value equality. Protect first path component @id,@context,@type,version,lastModified,_private; slug is NOT protected and uniqueness is not checked by migrations.

### 8.1 Preview

```json
{"name":"archive notes","select":{"filter":{"@type":"Note","prefix":"urn:example:","ids_include":["urn:example:note"]}},"changes":[{"op":"set","path":"status","value":"archived"},{"op":"add","path":"tags","value":"archive"},{"op":"remove","path":"obsolete"}]}
```

Selection alternatively `{ids:[exact IDs]}`; nonempty ids takes precedence, preserves order and duplicates, collect missing IDs. Filter must be nonempty; @type exact, prefix startswith, ids_include membership; unknown filter keys ignored. Empty selection with no missing →400 `selection matched no objects`. changes must be nonempty list →400 `changes must be a non-empty list`. Each change dict requires op set/add/remove, nonempty path, allowed root, value except remove and JSON-serializable. Errors gathered →400 `{msg:"invalid change",errors:[...]}`. Individual strings: `each change must be an object with op and path`; `op must be one of set, add, remove`; `path is required`; `path PATH is not editable by a migration`; `op OP needs a value`; `value for PATH is not JSON`.

For each selected object, deep-copy via JSON roundtrip, run changes sequentially. Set already equal skips reason already set; otherwise applied `{op,path,from:old or null if absent,to:value}`. Add existing member skips already present; append to existing list applied `{op,path,from:"list",to:"+1"}`; create list applied from null,to:value (not list); existing non-list adds error `PATH already holds a non-list value`. Remove absent skips absent; existing applied from old,to:null. Skips shape {op,path,reason}. Errors do not stop subsequent changes. If actor present append ACL refusal message as error. Record before map from ORIGINAL object for every requested path, absent and null both encoded null. Each item {@id,before,@type,version:int(default 0),applied,skipped,errors,valid:!errors,changes:bool(applied)}. No validation of proposed schema at preview.

Return plan (200): {@id:"urn:dev:sodea:migration:" + first12 lowercase UUID4 hex,@context:"https://sodea.org/context/dev",@type:"Migration",name:body.name or "migration",createdAt:UTC seconds,status:"preview",selector:body.select,changes:input list,items,missing,planHash,planned:len(items),changeable:number valid with changes}. Hash SHA256 UTF-8 of compact sorted-key Python json.dumps (default ensure_ascii=True) of list [{@id,version,changes:item.applied}] in item order. Persist plan augmented version=1,lastModified UTC; these two fields absent from preview response. Target objects untouched, plan itself written.

### 8.2 Apply

Body `{migration:full exact plan ID}`. Missing/unknown→404 `{msg:"unknown migration",migration:provided}`. Only status preview or partial allowed; else 409 `{msg:"migration already applied",status}`. Hash mismatch→409 `stored plan does not match its hash`. Process plan items in order. Each result includes @id,status and applicable fields; precedence:

- missing current: missing, reason deleted since preview;
- item.errors: failed, reason errors joined `; `;
- !item.changes: skipped, reason no effective change;
- actor present and write denied: failed, reason ACL message;
- int(current.version default0) != item.version: conflict, reason `changed since preview: version OLD → NEW`, previewVersion,currentVersion;
- recompute proposal on current using plan.changes; errors or no applied: skipped, reason errors joined or no effective change;
- assign version+1,lastModified UTC, validate schema; failure failed, reason `invalid object: ERROR`;
- raw save, invoke onUpdate if present (failure logged, ignore suppression header), updated result {changes:applied,from:oldVersion,to:newVersion}.

Counts only statuses present. Overall status partial iff failed or conflict count nonzero, else applied (missing alone does not make partial). Persist updated plan with status,appliedAt,results,counts,increment version,lastModified. Return {migration:planID,status,counts,results}. Reapplying partial permitted, recomputes all items against original version; overwrites results (can affect undo). Conflict is per-item 200, not HTTP409.

### 8.3 Undo and lookup

Body {migration:fullID}; unknown same 404. Allow applied/partial else409 `{msg:"nothing to undo",status}`. Consider only updated results from latest apply. Missing target → { @id,status:"missing" }; version != result.to → conflict, reason `changed since the migration: version OLD → NEW`. Else restore each applied path from original item.before; null or absent → delete, otherwise write. **Defect exclusion:** loss of distinction between explicit null and absent values and leftover created containers need not be reproduced; faithful restoration is permitted. Increment version, lastModified UTC, save without schema validation, ACL or hooks. Result {@id,status:"reverted",version}. Persist plan status reverted unless conflict then undo-partial; add undoneAt,undoResults,undoCounts,increment version,lastModified. Return {migration,counts,results} (no top-level status). GET /migrations/<mid>: prepend migration prefix unless begins urn:, exact load any object, no type validation, return full plan or 404 `{msg:"Not Found",migration:key}`.

## 9. Media

Storage directory `<expanduser(storage_path)>/media`, created on upload. POST /media accepts raw bytes, not multipart. Empty →400 `empty body`; >41943040 bytes →413 `{msg:"too large",maxBytes:41943040}`. Content-Type before semicolon, stripped lowercased, must be one of MIME keys below; extension names themselves not accepted. Unsupported→415 `{msg:"unsupported type",type:normalizedMime,allowed:sorted MIME keys}`.

| MIME | Extension |
|---|---|
| image/jpeg | jpg |
| image/png | png |
| image/gif | gif |
| image/webp | webp |
| image/heic | heic |
| image/tiff | tif |
| image/svg+xml | svg |
| application/pdf | pdf |

SHA256 full lowercase hex digest D of body; filename D.ext; if file absent write filename.part then replace atomically. Record ID and slug `media/`+first16 chars of D. Load exact ID; if existing reuse record unchanged except originalName/version/lastModified; otherwise create {@context:"https://sodea.org/context/1",@id:slug,@type:"Media",slug,sha256:D,file:filename,mime,bytes:length,uploaded:local naive ISO seconds,url:"/media/"+filename,tags:["media"]}. Optional nonempty X-Filename stripped truncated 200 chars replaces originalName. version=int(existing or 0)+1, lastModified local naive ISO seconds. Raw save, no validator, slug checks or hooks. Return 201 `{slug,url,sha256,bytes,mime}` not full object. Repeated upload increments version and returns 201 even if bytes already present. Same bytes with different MIME can produce multiple files referencing same record ID; record may retain original MIME/file. **Defect exclusion:** different full digests sharing the first 16 hex characters are outside the compatibility domain. The reference reuses the first record (only originalName/version/lastModified change) and returns metadata for the newly uploaded file; deleting either file removes the shared record ID while leaving the other file. A replacement may reject such collisions; the truncated ID format remains required for noncolliding uploads. No content sniffing.

GET /media/<filename>: reject any slash or leading dot, nonexistent file →404 `{msg:"not found"}`; otherwise send file with conditional/range framework support, Cache-Control `public, max-age=31536000, immutable`. DELETE same path checks; delete storage ID `media/`+first16 chars of filename before first dot, remove file, return `{deleted:filename,object:recordID}`. No reference tracking. **Defect exclusion:** missing ACL and independent write credential checks need not be reproduced. Deleting record via object DELETE does not delete file. Media contents not included in backup bundle.

## 10. Instrument history

GET /objects/<ref>/history resolves like GET; missing standard 404. Symbol: if @type exactly ExchangeRate and pair truthy, str(pair)+`=X`; else str(symbol) if truthy; else 404 `{msg:"this object has no quoted symbol",@id:canonicalID,symbol:null}`. **Defect exclusion:** reference omits ACL check; enforcement is permitted. Query range default 1y and interval default 1d (explicit empty invalid). Allowed ranges 1d,5d,1mo,3mo,6mo,1y,2y,5y,10y,max; intervals 1m,5m,15m,30m,60m,1d,1wk,1mo. Invalid →502 with msg `range must be one of: ` or `interval must be one of: ` + lexically sorted values joined comma-space, @id and symbol.

GET `https://query1.finance.yahoo.com/v8/finance/chart/` + percent-encoded symbol + `?range=R&interval=I`, User-Agent Morpheus/1.0, timeout 10s, read at most 2000000 bytes, certifi if available. HTTP error `the quote source answered N`; other network error `the quote source could not be reached: ` + error first 80 chars; malformed JSON/chart.result[0] `the quote source returned something unexpected`. These HistoryErrors become HTTP502 `{msg,@id,symbol}`. Zip timestamp array with indicators.quote[0].close array, skip null closes, each point {t:int(timestamp),c:round(float(close),6)}. Output {symbol,range,interval,currency:meta.currency,exchange:meta.exchangeName,points,source:"yahoo",fetchedAt:UTC YYYY-MM-DDTHH:MM:SSZ,cached:false,@id:canonicalID,slug:object.slug or null}. Missing meta fields null. Process-global cache keyed symbol/range/interval, TTL 300 seconds for minute intervals and 3600 otherwise; cached response copies payload, sets cached=true, retains fetchedAt, attaches requesting object identity freshly. Cache not stored in object space. Provider response validity beyond documented structure is not guaranteed.

## 11. Backup portability

Application helper functions implement an HTTP client rather than server backup endpoints. Client(base,key,actor=None) strips trailing slash from base; headers Content-Type application/ld+json, X-API-Key, optional X-Actor, optional X-Suppress-Hooks:1. GET JSON response (empty→{}), 30s timeout; PUT percent-encoded exact ID, JSON body, default suppress hooks, returns (status,JSON) also for HTTPError; DELETE returns status, errors propagate. space() GET /objects?full=1 then @graph; info() GET /. Import/export are not HTTP routes.

Canonical digest of object excludes only top-level version,lastModified; sorted-key compact JSON with ensure_ascii=False, SHA256 UTF-8 lowercase hex. Bundle shape:

```json
{
 "format":"morpheus-backup/1", "exportedAt":"UTC ISO seconds",
 "server":{"name":"Morpheus","version":"1.0.0-consolidated","storage":"file","url":"source URL"},
 "count":1,
 "objects":[{"@id":"urn:example:note","@type":"Note","version":1,"lastModified":"timestamp","sha256":"digest","object":{"@id":"urn:example:note","@context":"example","@type":"Note","version":1,"lastModified":"timestamp"}}],
 "execution":{"schedules":[],"hooks":[],"subscriptions":[]},
 "dependencies":{"must_be_provisioned_separately":[],"notes":"see below","auth_mode":"dev"}
}
```

Objects sorted by @id, entry metadata from object (missing optional null). Execution lists follow original collection order: truthy private.schedule → {@id,schedule,hook:"onTick" if present else null}; each hook → {@id,name,language:hook.language or null,code_sha256:SHA256 UTF-8 code or empty string if missing}; each subscription → {@id,eventType,filter} (missing null). Dependencies list exact strings: `the API key named in the target instance's config (dev_api_key / MORPHEUS_DEV_KEY)`; `an Auth0 tenant and audience, if the target runs auth_mode=auth0`; `the storage path or mongo database of the target instance, empty for a clean restore`; `X-Actor identities used by access rules — asserted in dev mode, taken from the JWT subject under Auth0` (last claim describes intent, not actual identity forwarding). notes exact `Hooks, schedules, subscriptions and access rules travel inside the objects; no other server configuration is required to resume scheduled work.` This note is incomplete in practice: external credentials, schemas and services may still be necessary. export_space(url,key,out_path) writes indent2 UTF-8 unescaped Unicode JSON and returns bundle.

import_bundle(bundle,client,clean=False): require format exactly or ValueError `not a morpheus-backup/1 bundle`; optionally delete live objects absent from entry ID set, collecting deleted IDs; sequentially PUT each entry.object at entry.@id, suppress lifecycle hooks; 200/201 result {@id,status:"written",http,version:response.version}, others {@id,status:"failed",http,reason:response.msg}; return {deleted,results}. No digest verification before import; versions/timestamps regenerated by PUT; ACL and validation apply; background execution not paused. Network exceptions can stop import. Does not restore files, secrets, scheduler last_run, queue progress beyond object fields, or caches.

verify_bundle(bundle,client): map live objects by ID. Missing → check {@id,check:"present",result:"FAIL",detail:"missing"}, continue. Present content check first digest equality (`pass`, `identical to the backup`); else for each original nonvolatile top-level field check equality, list prefix equality, or recursive dictionary subset equality (extra live keys allowed); first mismatch `FAIL`, `field KEY differs`. If all match `pass`, `advanced since restore` plus `: KEY +N, ...` for grown top-level lists. Then id/url check pass if ID matches, detail actual ID (no HTTP URL probe). Each original hook name → check `hook:NAME`, pass if corresponding live hook truthy, detail language; truthy original schedule/ACL → corresponding presence check, detail Python json.dumps live value. Report {checks,passed:number pass,failed:number nonpass,unexpected:sorted live IDs not in bundle}. Content comparison does not separately traverse references to confirm targets exist. No verification of stored entry sha256 field. This is object-state backup, not full disaster recovery.

## 12. Optional directory mounting and metrics

Bundled static applications, their dedicated routes, asset caching policies and SPA fallback behaviour are out of scope. No bundled asset tree or framework static route is required. The `/static/` and `/favicon.ico` authentication exemptions in §3 describe the baseline gate only; they do not require resources to be served there.

Config mounts map name→directory path (expanduser); register `/NAME/` and `/NAME/<path:path>`; bare path framework 308 redirect to slash. Resolve path relative to root, directory means index.html; missing →404 `{msg:"not found",app:name,path:path}`; send_file conditional=True; HTML/HTM no-store, other cache framework default. **Defect exclusion:** lack of mount containment checking is not required; reject paths escaping the configured directory. No runtime application registration/check discovery by Application objects in supplied Python code. Mounting is optional at deployment (default empty map); no particular client application is required. Collisions with excluded app-specific routes are outside the server-only conformance scope.

Optional GET /metrics registered if prometheus_client import and registration succeed; return generate_latest bytes with CONTENT_TYPE_LATEST passed as mimetype. If the optional metrics endpoint is implemented, the reference metric names are http_requests_total (Total HTTP requests) and http_request_latency_seconds (Latency of HTTP requests). **Defect exclusion:** the reference declares these metrics without incrementing or observing them; actual instrumentation is permitted and encouraged. Exact counter values are not baseline compatibility assertions. Standard process/runtime metrics depend on library environment. **Incidental:** logging helper configures INFO with `%(asctime)s %(levelname)s %(message)s`; factory does not call it.

## 13. Reconstruction and judgment profile

The following is a **proposed deterministic profile**, not a claim about the configuration of the reported 58-assertion run. Use clean isolated data and schema directories, with no inherited environment overrides. All unspecified values use §1 defaults.

```json
{"storage_backend":"file","storage_path":"./conformance-data","schema_path":"./conformance-schemas","strict_schemas":false,"auth_mode":"dev","dev_api_key":"conformance-key","auth_password":"","session_secret":"conformance-only-secret","start_background":false,"cors_enabled":false,"mounts":{}}
```

Run password-gate, Auth0, strict-schema, mounted-directory, scheduler, Mongo and external-provider scenarios under separately declared profiles; fixture configuration is part of each scenario. Never use `auth_mode: none` to signify open reads. The exact launcher, target URL, suite revision and judging command must be supplied by the suite owner. Earlier SPEC-1 mentions `MORPHEUS_TARGET`, but does not establish a runnable command. No command is invented here. Until these inputs are supplied, this profile is provisional and the judgment procedure is incomplete (U-001, U-002).

### 13.1 Precedence of checks and contradictory descriptions

| Situation | Observable winner |
|---|---|
| Password gate and endpoint validation both fail | Gate refusal precedes handler refusal, except exempt paths. |
| Valid session and invalid header credential | Valid session authorizes the write/gate. |
| Nonempty invalid API key and valid Bearer key | API key wins; 401. |
| PUT invalid hook, invalid slug and invalid schema | Hook refusal first, then slug, then schema, then existing-object write ACL. |
| GET missing object and full view without credential, gate disabled | Missing object 404 precedes full-view credential 401. |
| Render as=json and representation hooks | JSON representation wins; no render hook invoked. |
| Public prefix listing versus single-object boundary checks | Separate rules in §4.3; boundary weakness excluded. |
| Auth0 identity comments versus actual actor extraction | Actual caller assertion in baseline; authenticated binding is a declared security deviation. |
| Migration preview versus no-write description in earlier documents | Preview persists plan, not target changes. |
| Migration conflict versus global 409 | Per-object version conflict is HTTP 200; plan state/hash refusals are 409. |
| Hash encodings | Plan hash uses ASCII-escaped canonical JSON; bundle digest uses unescaped Unicode. |

### 13.2 Captured exchanges: evidence gate

A worked exchange is a verbatim real request/response pair: method, path/query, request headers and body (including explicit absence), response status, headers and body, fixture identity and configuration. Sensitive credentials may be consistently redacted with a declared substitution. Never label a source-derived illustration or a reconstructed response as a capture. The supplied feedback contains abbreviated observations only, not full exchanges. In particular, it reports header-case failures in a candidate and a bare-return hook accepted incorrectly by a candidate; those are not reference captures. Earlier review reports the render 500 JSON body and malformed PUT 500 HTML, but omits full request and response headers. Complete captures are therefore outstanding for every endpoint; the accompanying JSON register lists them individually. §3–§12 remain the source-derived contracts, not recorded traffic. This revision does not satisfy the real-exchange requirement until those captures are attached.

### 13.3 Dated reconstruction findings (2026-12-08)

- Header names are case-insensitive; key values and Bearer prefix are case-sensitive. Feedback reports 44 of 45 assertions lost to a case-sensitive candidate header lookup.
- Invalid executable module code, including bare return, must be refused before persistence; parser success is not sufficient. Feedback reports the remaining assertion lost to this issue.
- Collection responses are objects containing @graph, including empty results. Feedback reports twelve assertions lost to a bare-array response in a candidate.
- Harness configuration must use a supported mode; feedback reports a wasted run using auth_mode none.
- The reported fourth build passed 57 of 58 assertions. The feedback also mentions two builder defects; their exact identities and mapping to assertions were not supplied. Do not infer the final failing test from earlier runs.

## Appendix A — Acceptance procedure (non-normative)


Give this specification, external schema files (if used), and independently authored tests to a new AI without giving it the server Python code. Require a machine-readable discrepancy register, not silent assumptions. Run both baseline and candidate under identical clean configuration with background processing disabled for deterministic HTTP tests. Normalize timestamps, UUID plan IDs and provider data only where specified. Compare status, JSON shape, persistent state and side effects after sequences, not simply route presence. Classify each difference as contract violation, incidental variation, permitted defect remediation, or specification ambiguity; only contract violations fail compatibility. Do not require insecure legacy behaviour. Stub provider calls for reproducible LLM/search/fetch/history tests. Run scheduler and work tests separately with controlled time. Verify old session cookies using a fixed shared secret, and migrate a real representative bundle with external media copied separately. Include Mongo tests if backend parity matters.

Suggested behavioural test inventory (not a substitute for an executable suite). Assert normative clauses only. Defect exclusions are separate safety/regression checks, not positive compatibility requirements:

| ID | Sequence / assertion |
|---|---|
| OBJ-01 | PUT overwrites body @id; optional slug; @context object/array accepted; version 1 then 2; replacement drops omitted field |
| OBJ-02 | Invalid slug endpoints `""`, `_a`, `a-`, `/a`, `a//b`; valid `a-b/c_d`; conflict 409 held_by |
| OBJ-03 | Rename without alias old slug 404; explicit slugAliases resolves; alias blocks other live slug; delete exact ID then slug 404 |
| OBJ-04 | Colon ID resolves by ID and private.aliases; colonless ID only via slug; PUT/DELETE never resolve alias |
| OBJ-05 | Collection @graph wrapper even when empty, type/prefix/tag intersection; full=1 includes _private for authorized objects; unauth full fails |
| OBJ-06 | Existing schema enforced nonstrict; missing strict rejected; readable raw records returned without schema revalidation |
| AUTH-01 | No password permits GET, requires write key; mixed-case header names accepted; X-API-Key precedence over Bearer; exact case-sensitive key and scheme |
| AUTH-02 | Password gate protects root, public/objects and media, not health; HTML redirect vs JSON401 |
| AUTH-03 | Login correct/wrong, cookie HMAC/expiry, logout, change secret invalidates, change password does not |
| ACL-01 | Missing identity restricted read/write401; disallowed identity403; allowed success; empty allowlist permits; do not require spoofable actor binding |
| ACL-02 | Separate security regression checks for historical ACL gaps; do not require bypasses |
| HOOK-01 | Invalid Python syntax, bare module-level return and missing run refused on PUT; verify absent object or unchanged prior state; unsupported language stored then fails execution |
| HOOK-02 | Python hook mutation without save not persisted; save replaces without version bump; lifecycle failure does not roll back; suppression exact 1 |
| HOOK-03 | One-hop late reference changes with target edit; original subject passed; missing target errors; nested ref fails |
| HOOK-04 | JS expression/function, updatedObject auto-save, null return, timeout, nonzero result and missing runtime |
| RENDER-01 | as=json text projection; to_short precedence, to_text fallback, None generic, error500; generic human-readable public description; no exact formatting assertion |
| EVENT-01 | Missing eventType400; subscription filter matching, multiple subscriptions, nonmatch ignored; sync side effects before response |
| EVENT-02 | updatedObject and nested result.updatedObject saved; returned trigger_event cascade limit; failure isolated |
| TIME-01 | Parse interval units and defaults; private schedule only; restart resets last_run; error does not stop other objects |
| WORK-01 | Pending→working persisted before run; hook owns completion; failed fields persisted; working not retried |
| MIG-01 | Preview selection/filter and persisted plan, protected path400, no-op/invalid counts, plan hash determinism |
| MIG-02 | Apply version conflict HTTP200 partial, missing/skipped/failed counts, onUpdate call and version bump |
| MIG-03 | Undo only updated targets, refuses changed version, restores original values, no hooks; null/absence loss not required |
| MEDIA-01 | Raw upload MIME and size, hash filename, record shape, duplicate version increment, immutable GET, DELETE record and file |
| HISTORY-01 | Stub provider; symbol/pair mapping, permitted ranges/intervals, null close omission, rounding, cache flag and TTL |
| BACKUP-01 | Export sorted entries, digest ignores metadata, manifest, clean restore suppresses hooks, verify append-only growth and unexpected objects |
| MOUNT-01 | With an explicitly configured temporary directory, verify bare redirect, directory index, HTML caching and missing asset response; no bundled app required |
| CONFIG-01 | Defaults, JSON overlay, unknown key error, environment precedence, backend selection, optional metrics |

## Appendix B — Source traceability and limitations (non-normative)

Reference internals: create_app(config=None) constructs storage, schema validator, authentication, event engine, hook engine, scheduler and work queue; event engine start only logs. With background enabled, work queue then scheduler start as daemon threads. The validator caches resolved schemas (including missing-schema fallbacks) by lowercased type for its lifetime. None of these internal mechanisms is a conformance requirement.

| Specification section | Source in archive |
|---|---|
| 1 | app/config.py, app/api.py:create_app, app/storage/__init__.py |
| 2 | app/validation/schema.py, app/storage/file.py, app/storage/mongo_storage.py, app/api.py:_resolve/_check_slug |
| 3 | app/auth.py, app/session.py, app/access.py, app/api.py login/gate/writes |
| 4–5 | app/api.py CRUD/public/render handlers and _default_text |
| 6 | app/hooks/engine.py, app/hooks/llm.py, app/hooks/web.py, app/api.py injected_globals |
| 7 | app/events/api.py, app/events/engine.py, app/events/scheduler.py, app/workqueue.py |
| 8 | app/migrations/api.py |
| 9 | app/api.py media handlers |
| 10 | app/history.py, app/api.py object_history |
| 11 | app/backup.py |
| 12 | app/api.py:_mount, app/observability/metrics.py, app/observability/logging.py |

Derived from source inspection and 8 December reviews, including the independent reconstruction feedback. No original suite, harness command, complete request/response capture, deployed configuration or provider credentials were supplied. The reference could not be launched in the revision environment because Flask and Flask-CORS are unavailable and dependency installation failed. No claim of byte-for-byte framework error parity, external service equivalence or complete malformed-input coverage. Bundled static client code and app-specific routes are excluded from this revision; no UI parity is required. This is a detailed candidate behavioural contract; completeness is established only by an independent implementation and differential tests. Where source, suite and document differ, record all three observations and resolve the discrepancy under §0 before declaring conformance.
