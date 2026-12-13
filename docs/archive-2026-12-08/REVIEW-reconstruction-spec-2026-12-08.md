# Review — Morpheus reconstruction specification (server-only revision)

Read in full, then checked against the source in `~/Dropbox/sodea/app/server` and against a
running instance. Every claim below names the file or the request that settles it.

## Verdict

This is a real behavioural contract, and it is **better than the specification I wrote**. It
found five of my errors and one bug in my own generator. It is not yet sufficient on its own,
for three reasons: a few statements are wrong, a few contracts are still unnamed, and — the
larger problem — it mixes three kinds of statement without labelling them, so an implementer
cannot tell what a test may assert.

## What it corrects in mine

| My SPEC said | The server does | Evidence |
|---|---|---|
| the space is one JSON document | one file per object, `objects/<percent-encoded id>.json`, `.tmp` then replace | `storage/file.py:17-40` |
| a slug rename keeps the old slug | aliases are the caller's; the server only reads them | `api.py:108,135`; captured: rename → old slug `404` |
| a deleted object answers `410` | `404`; no tombstone anywhere | captured; no `410` in the source |
| every object with `onEvent` receives an event | `_private.subscriptions` matched on `eventType` and filter keys | `events/engine.py:30-56` |
| `schedule: {"every": "1h"}` | `_private.schedule.interval`, default `1s` | `events/scheduler.py:33-37` |
| 26 configuration fields | 28 — my field grep dropped names containing digits (`auth0_domain`) | `dataclasses.fields(Config)`; fixed in my generator |
| an unknown history range is `400` | `502` | `api.py:504` |
| media accepts extension names as content types | MIME keys only; 40 MB ceiling; `413` | `api.py:421-429` |

## What is wrong

**1. §5, the render failure body.** It says `{msg:"HOOK failed: ERROR"}`. The server names the
hook that failed:

```http
GET /objects/urn:scratch:boom/render        (object whose to_text raises)
→ 500  {"@id":"urn:scratch:boom","msg":"to_text failed: the hook refused"}
```

`api.py`, in `render_object`: `"msg": "%s failed: %s" % (name, exc)`. Reproduce that, not the
invented string — a client that keys on it will look for the wrong text.

That was the only statement I could falsify. Everything else I tested held: the slug regex
character for character (`api.py:88`), the PUT order — hooks, then slug, then schema
(`api.py` `put_object`) — `check_hooks` skipping `$ref` and non-Python languages
(`hooks/engine.py:88-106`), the exact dev-key refusal text (`auth.py:35`), the gate's open
paths (`api.py:203`), `quote(path, safe="/")` on the login redirect, the cookie format and the
weak `sha256(time) * 2` fallback secret (`session.py`), the 0.1 s scheduler sleep, the 400-character
generic-text truncation, `ExchangeRate` → `pair + "=X"`, the migration id
`urn:dev:sodea:migration:` + `uuid4().hex[:12]`, `VOLATILE = ("version","lastModified")` in the
bundle digest, and the media filename guard. This document was derived with care.

**2. §13 is a review, not a specification.** The table of "earlier SPEC-1 assertion vs actual
source" is about my document. Inside a normative text it will be stale the day the code moves,
and it tells an implementer nothing about what to build.

**3. §13's security list is in the wrong place.** It is accurate and worth having — but a
reader building from this document will take "unbounded direct event recursion" as behaviour to
reproduce. It belongs in a separate review, with the compatibility profile stating explicitly
that defects are not requirements.

**4. Half the formatting rules are incidental, not contract.** "Python `str()` on the value",
"the first six keys of a dict", "`…` after 400 characters" — these describe an implementation
that happens to be Python. Unless a client parses the generic text, an implementer should be
free to differ, and the document should say so. As written, a conformance test cannot tell which
of these it must assert.

## What is missing

**1. The order of the alias and slug scan.** §2 says "first match", but not in what order the
objects are scanned. The file backend lists by `glob("*.json")`, i.e. filesystem order. Two
objects may claim the same alias — the document itself notes that aliases are not checked for
uniqueness — so resolution is **nondeterministic**. Either state that, or state the order.

**2. `tag` is a substring test when `tags` is a string.** `tag in (o.get("tags") or [])` on a
note whose `tags` is `"lawsoflife"` matches `?tag=law`. It is an accident of the code; it is
unspecified, and a second implementation will not reproduce it by accident.

**3. Media record ids truncate the digest to 16 hex characters.** Two different files could
share a record. Nothing says what happens then, and the delete path reconstructs the record id
the same way — so a truncation collision also collides on deletion.

**4. No single list of the hooks the server itself fires.** `onCreate`, `onUpdate`, `onEvent`,
`onTick`, the work hook, `to_<as>`, `to_text` are scattered through §4–§7. A builder needs that
list in one place, with what each receives.

**5. The read guarantee of the atomic write is not stated.** "No locking" is, and "atomic
replace" is, but not the consequence a client may rely on: a concurrent reader sees the old file
or the new one, never a partial one.

**6. `slug: ""`** is neither described nor obviously covered — the regex refuses it, so `400`,
but the document only says the field "may be null".

## What is superfluous

1. The §13 comparison with my specification (see above).
2. The security inventory, in this document.
3. Python-specific formatting rules presented as requirements.
4. "Malformed nested structures sometimes cause uncaught exceptions" — untestable as written.
   Name the cases or drop the sentence.
5. The §14 test inventory: good content, but it is a test plan and it duplicates what an
   executable suite should carry. Keep it as an appendix, marked non-normative.
6. The render chain is described three times (§4 table, §5, §6).

## The structural recommendation

Tag every paragraph as one of three things, or split the document:

- **contract** — a client or a second implementation may rely on it; a test may assert it.
- **incidental** — true of this implementation, not required; an implementer may differ.
- **defect** — observed, not to be reproduced; belongs in the review, not the contract.

Then §14's acceptance procedure becomes possible to run: the executable suite asserts only the
contract, and every difference found is either a bug in the candidate or a paragraph that was
misfiled as contract when it was incidental.

## One correction to the document's own framing

It calls itself "source-derived candidate specification, not yet independently
conformance-tested". That is exactly right, and it is the one thing still missing before it can
be trusted: **a second implementation built from it alone**. The acceptance procedure in §14 is
good; it needs a suite beside it to mean anything.
