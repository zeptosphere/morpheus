# Review — SPEC-3 (second iteration)

Checked against the source in `~/Dropbox/sodea/app/server` and against the running instance.
Same method as the first review: every claim below names the file or the request that settles it.

## Verdict

**This iteration holds.** All eight points from the previous review were adopted, and I
re-checked each one against the source rather than taking the revision note at its word. The
three easiest things to get wrong in a revision like this — the two different JSON
encodings of a hash, the cache header on a mounted directory, and the precedence order in a
migration apply — are all correct.

## What the revision got right, re-checked

| Change | Check |
|---|---|
| render failure names the hook | `api.py` `render_object`: `"%s failed: %s" % (name, exc)` — matches the text and my probe |
| `slug:""` is a 400 | `_check_slug`: `slug is None` returns before the regex; `""` fails `SLUG_RE` |
| alias ambiguity is unspecified | the scan is `storage.list()` → `glob("*.json")`; there is no tie-break |
| `tag` on a string is incidental | `tag in (o.get("tags") or [])` — substring when `tags` is a string |
| media digest-prefix collision excluded | `slug = "media/" + digest[:16]`; delete reconstructs the same prefix |
| hook registry | every row matches: PUT after save, migration apply, render, subscriptions, ticks, work |
| atomic read visibility | `tmp.replace(path)`; the caveat about a competing writer is the honest one |
| appendices moved out of the normative body | — |
| plan hash vs bundle digest | `_plan_hash` uses `json.dumps(..., sort_keys=True, separators=(",", ":"))` with default `ensure_ascii=True`; `backup.canonical` uses `ensure_ascii=False`. Two different encodings, both stated correctly |
| mount cache header | `_mount` sets `no-store` for HTML and leaves the framework default otherwise — §12 says exactly that |
| apply precedence | missing → errors → no change → ACL → version → recompute → validate → save; `migrations/api.py` in that order |

## What is still wrong

**1. The labels do not reach the sentences that need them.** §0 makes §1–§12 normative by
default, and then those sections narrate internals that no test can assert:

- *"Factory create_app(config=None) constructs storage, schema validator, authentication, event
  engine, hook engine, scheduler and work queue."* — nothing observable.
- *"launch work queue then scheduler as daemon threads"* — the *effect* is contract; "daemon
  threads" is not.
- *"Cache resolved schemas by lowercased type for validator lifetime"* — a performance detail.

A builder reading normative text will implement these literally and then wonder what the test
for them is. The rule that settles it: **if a sentence cannot be observed through the HTTP
surface or a persisted format, it is Incidental by default** — and the default should be
Incidental, not normative, for anything describing structure.

**2. Two statements contradict their own register.**

- §4.1 says substring matching for string-valued `tags` is *"permitted for legacy
  compatibility"* — that is normative — and then labels the same behaviour *Incidental* with
  *"tests must not require this"*. Pick one. "Permitted" cannot be asserted by a test, so the
  sentence does no work; the Incidental label is the right one.
- The cross-cutting exclusions exclude *"missing access checks"*, while §3 normatively
  specifies the 401 and 403 bodies for a restricted object. Both are right, but the document
  needs the connecting sentence: **the ACL check is contract; the gaps listed are not.**

**3. Three security behaviours are still normative and unlabelled.**

- §1: *"CORS, when enabled, permits all origins"* — a conformant implementation would have to
  keep `Access-Control-Allow-Origin: *`. It belongs in the cross-cutting exclusions.
- §12: *"Declares counter … but no instrumentation increments/observes them"* — that is a
  defect of the reference. An implementation that actually instruments is better and is
  currently non-conformant.
- **§3 never says plainly that `X-Actor` is unauthenticated.** "Actor is stripped X-Actor or
  None" reads like an identity; it is an assertion by the caller, so in dev mode any client may
  claim any identity and pass any ACL that lists it. That one sentence decides whether the ACL
  section is a security feature or a filing convention, and it is missing.

## What is still missing

**1. A JSON body that is not an object is a framework 500, not a 400.** Probed:

```
PUT /objects/urn:scratch:list   body [1,2,3]   → 500 text/html "Internal Server Error"
PUT /objects/urn:scratch:str    body "hello"   → 500 text/html
PUT /objects/urn:scratch:num    body 42        → 500 text/html
```

`data = request.get_json(...) or {}` keeps a truthy list, and `data["@id"] = oid` raises. The
"malformed nested structures" disclaimer is too vague to cover this: it is a common client
mistake, the response is HTML rather than JSON, and a hardened implementation would answer 400.
Name it, and put it in the exclusions.

**2. `/` itself is gated.** §3 lists what the password gate exempts; a reader may assume the
root is open because it is a status endpoint. It is not: `/` is behind the gate like everything
else. Say so, or add it to the exemptions (the backup client's `info()` needs the key either way).

**3. Reads are never validated.** PUT validates against base and type schema; `GET` and
`/objects` do not. An object written raw — a media record, a migration plan, anything written by
a hook's `save()` — can therefore be returned in a state that could never have been PUT. It is
true of the reference and it is not stated.

**4. `_private.hooks` that is not a dict.** `check_hooks` returns `None` for a non-dict (skips
it) and execution then raises. Two different behaviours from one malformed field, neither
specified.

## What is superfluous

Little, now that the review is a companion document. What remains:

- The `app.zip … 1.0.0-consolidated` provenance is repeated in three places.
- The internal narrative listed under (1) — it belongs in an implementation appendix, not in a
  contract.
- §14's test inventory is correctly non-normative now; it should eventually be replaced by the
  executable suite, not maintained beside it.

## The standing point

SPEC-3 is a better document than my own specification of this server, and it is now
self-consistent enough to build against. It is still, as it says of itself, **untested by a
second implementation** — and that remains the only measurement that matters. Everything I have
marked above as wrong or missing is exactly the sort of thing a builder discovers in the first
hour.
