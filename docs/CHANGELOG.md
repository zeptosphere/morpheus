# Change register — the specification

**The file is the unit.** `SPEC.md` is amended in place. Every amendment gets an entry here: dated,
quoting the sentence before and after, naming the section and any test that must change with it.
Revisions are numbered — SPEC-5 as supplied, then 5.1, 5.2, … — and the number lives in the file's
header so that a copy on someone's disk can be dated against this register.

This replaced a clause-per-obligation register, tried and retired on 8 December 2026 (CH-003). The
reason is recorded there: the extraction was lossy, the audit that made it trustworthy cost as much
as the extraction, and the document is a reasoned argument that does not survive being cut into
independent statements.

## How to amend

1. Edit `SPEC.md`.
2. Add an entry below: id, date, section, kind, the sentence before, the sentence after, the reason,
   and the tests that carry it.
3. Run the suite. If behaviour changed, the test changes in the same pass — **a change to the
   contract with no change to a test is unverified**, and this register says so rather than
   pretending otherwise.
4. Bump the revision in the header.

Kinds: `correction` (the document was wrong), `clarification` (the document was right and unclear),
`obligation` (a new requirement), `withdrawal` (a requirement removed), `finding` (something true
that needs a decision), `method` (how we work, no contract change).

## Entries

### CH-001 · 2026-12-08 · baseline

SPEC-5 as supplied: reconstruction-informed candidate, 8,447 words, §3 clarified at the wire level.
Not yet independently conformance-tested in the revision that produced it — although an
implementation was built from it and passed 57 of 58 assertions before that revision's successor.

### CH-002 · 2026-12-08 · finding · §2 · owner decision needed

**The document contradicts itself about the storage format.** In one paragraph:

> `UTF-8, indent 2, ensure_ascii=False.`

and, four sentences later:

> `indentation and Unicode serialization style are incidental.`

An implementation that writes compact JSON is conformant under the second sentence and not under
the first. One of the two must go. The reference writes indented UTF-8, so keeping "contract" costs
nothing today — but it binds every future implementation to a serialisation detail that no client
reads.

### CH-003 · 2026-12-08 · method · no contract change

**Clause-per-obligation was tried and retired.** §2 and §3 were split into 57 `Clause` objects in
the space, rendered back into the document between hash-guarded markers, with each clause naming
the test that asserts it and the document rebuilt by a rendering script.

What it found, and would not have found by reading:

- two fragments of §2 without a clause — that a save requires `@id`, and that the atomic guarantee
  rests on "no competing writer corrupting the staging file";
- one clause that overstated the contract (indentation, see CH-002);
- **two contract statements the suite does not assert** — header case-insensitivity, and
  `X-API-Key` taking precedence over `Authorization` — which are precisely the two behaviours that
  cost a candidate build 44 and 1 assertions (CH-004).

What it cost, and why it went: the split was lossy (three fragments lost on the first pass, two
clauses imprecise), the audit needed to trust it — 46 fragments mapped by hand — cost as much as
the split, and the result was two artefacts to keep in step with one file. It also failed once in a
way the file cannot: the generator emptied §3 because a section filter did not match, and wrote it.
The text came back from the register; the lesson did not need repeating.

The register is kept — with everything else the app held — in
`docs/archive-2026-12-08/design-app-objects.json`, and the sections were restored byte-for-byte.

### CH-004 · 2026-12-08 · finding · §3 · action pending

**Two behaviours the contract states, that the suite does not assert.**

| section | statement | consequence |
|---|---|---|
| §3.1 | HTTP field names are matched case-insensitively (`X-API-Key`, `X-Api-Key`, `x-api-key`) | a candidate that copied Werkzeug headers into a plain dict lost **44 of 45** assertions |
| §3.1 | a nonempty `X-API-Key` takes precedence over `Authorization`, even when invalid | no test sends both, so a wrong precedence passes |

Action: two tests, `test_a_key_header_name_is_matched_in_any_case` and
`test_a_key_takes_precedence_over_a_bearer`, raising the conformance pack from 58 assertions to 60.
Not yet done: the number 58 is quoted elsewhere.

### CH-005 · 2026-12-08 · withdrawal · the design app

**The app is retired and its register removed, on instruction.** *"Let's retire the design app. For
now it serves no purpose. Also remove objects related to the specifications and requirements."*

Removed: the three `/design` routes, the static tree, the `apps/design` record and its registry
entry, 19 `Requirement` objects, 57 `Clause` objects, and the hook sets `hooks/requirement` and
`hooks/clause` — **79 objects**, exported first and read back before a single delete was sent.

The exceptions are archive paths and notes that merely use the word: nothing else was touched.
`docs/evidence.md` survives the register it was seeded from, because its content is the mapping,
not the objects.
### CH-006 · 2026-12-18 · finding · experimental PATCH and SYM-01 layer (no stable SPEC amendment)

**Experimental additions on the `sym-01` line, disabled by default; `docs/SPEC.md` is not amended.**
The branch is reconciled to the latest Morpheus baseline (`zeptosphere/morpheus` `main`
`f0c93e31`, including SPEC-5 errata E01 — omitted populated `_private` survives PUT — and the
17 December docs/proposal set). It then adds `PATCH /objects/{id}` implementing the owner-confirmed
**SPEC-6 draft 3** contract (JSON Patch, atomic apply/test, protected identity/server/structural
fields, one revision and one `onUpdate` per committed change, status map 400/403/404/409/415/422,
`Accept-Patch` on OPTIONS) and the optional SYM-01 multi-server layer (`app/sym/`,
`POST /sym/v1/operations`, configured peers/routes, governed `entity.get/patch/invoke` for Python
hooks). Private-state governance is enforced by explicit `_private.acl.private` authority (the
local owner credential is administrator; peers/hooks need an explicit grant), and inbound SYM
rejects a locally present entity that is also routed to another authority (409
`SYM_ROUTE_CONFLICT`). Both remain experimental and are not represented as stable contracts.
Tests: **104 passed** (78 reconciled baseline + `tests/test_patch.py` 14 +
`tests/test_sym_unit.py` 9 + `tests/test_sym.py` 3). Implementation, baseline reconciliation,
acceptance coverage and limits: `docs/SYM-01.md`.

### CH-007 · 2026-12-18 · finding · experimental GRAPHE-01 structured-behaviour adapter (no stable SPEC amendment)

**Experimental addition on the `graphe-01` line, disabled by default and independent of
`sym.enabled`; `docs/SPEC.md` is not amended.** A behaviour is an ordinary persistent entity
carrying a public `graphe` payload (`language: graphe/0.1`, JSON expression/statement tree); a
subject hook may reference it additively with
`{"runtime":"graphe","behaviour":"<exact id>","revision":N}` in its existing `_private.hooks`
location. Morpheus validates the whole tree before execution, resolves the approved exact local
behaviour revision through the governed read path, runs a bounded interpreter with operator-
managed binding allowlists (exact targets, operations, hook names, public PATCH paths,
local-only create fields) under a restricted principal, and delegates every get/patch/invoke/
create through the existing dispatcher (SYM included). Twelve initial primitives, no textual
syntax, no raw code/load/save bypass, no remote code loading, no cryptography (the verification
stage reports operator-approved / unsigned). Tests: **148 passed** (104 reconciled baseline +
`tests/test_graphe_unit.py` 18 + `tests/test_graphe.py` 26), including the single-command
two-server trial (`examples/graphe_two_server.py`) with identical normalized results and 0/3
SYM exchanges for local/remote placement. Report, syntax, policy, coverage and deviations:
`docs/GRAPHE-01.md`.

### CH-008 · 2026-12-18 · finding · GRAPHE-01 extension: `query` primitive (thirteenth)

**Experimental addition; `docs/SPEC.md` remains SPEC-5.** The Notes application's Morpheus API
call `GET /objects?type=Note` revealed that Graphe 0.1 could not discover entities because `get`
requires a known identity. Added `{"query": {"type": "Note"}}` as a new expression primitive,
evaluated through the existing collection retrieval/visibility/public-projection path and local
only (no SYM forwarding or route consultation). Operator binding policy gains
`operations: ["query"]`, `queryTypes: [...]` and config limit `maxQueryResults` (default 100);
unauthorized types fail `GRAPHE_FORBIDDEN` before reading. Grammar rejects conditions and
non-string/extra query keys. Docs and tests updated: **151 passed** (104 baseline + 20 Graphe
unit + 27 Graphe integration), including a local Notes query test for visibility, public
projections, type allowlist and result cap. Details: `docs/GRAPHE-01.md` §4–§6, §8–§10.

### CH-009 · 2026-12-18 · finding · GRAPHE-01 extension: `map` expression (fourteenth primitive)

**Experimental addition; `docs/SPEC.md` remains SPEC-5.** Added collection transformation
expression `{"map": {"items": expr, "as": "name", "value": expr}}`: `items` must be an array;
the temporary element variable lives in a child lexical scope; `value` is evaluated once per
element; order, cardinality, duplicates and JSON `null` values are preserved; empty input gives
`[]`; non-array input is `GRAPHE_TYPE` and missing projected values are `GRAPHE_MISSING` (never
silently omitted or converted to null). Expression-only, side-effect-free, nested maps allowed;
existing no-shadowing/node/loop/time/value-size limits apply; no language-visible accumulators.
Used with `query` to extract Note slugs from the m1 Notes collection. Tests: **154 passed**
(104 baseline + 22 unit + 28 integration); docs updated `docs/GRAPHE-01.md` §4, §8–§10.

### CH-010 · 2026-12-18 · finding · self-service Graphe revision approval

**Experimental operator tooling for GRAPHE-01; `docs/SPEC.md` remains SPEC-5.** Editing a
behaviour in Iris bumps its version and requires explicit operator reapproval of the binding.
Added authenticated endpoints `GET /graphe/admin/revisions` and `POST /graphe/admin/approve`
(owner session or API key): approve verifies the requested revision equals the local behaviour
version, updates the subject hook descriptor if needed (with ordinary version bump/validation)
and persists the operator binding revision in the running config file; `server.py` records the
config path for that purpose. The VPS dashboard gained a **Graphe approvals** panel showing
approved vs behaviour version with an **Approve rev N** button. Test: **155 passed**. Details:
`docs/GRAPHE-01.md` §3/§8.

### CH-011 · 2026-12-18 · finding · GRAPHE-01 extensions for RADAR-01: filter, contains, count, now

**Experimental additions; `docs/SPEC.md` remains SPEC-5.** Generic Graphe expressions added for
the Title Radar experiment: `filter` (select array elements where a strict boolean predicate in a
child lexical scope is true; preserves order/duplicates; empty → `[]`; no side effects),
`contains` (string containment, optional Unicode-aware `ignoreCase`, no implicit conversion or
regex), `count` (array length, non-array `GRAPHE_TYPE`) and `now` (runtime-supplied UTC ISO 8601
invocation-start timestamp, constant for the whole invocation). Grammar/evaluator/runtime tests
added (24 unit tests; 159 total suite). No Radar-specific code in the Morpheus core. RADAR-01
experiment report: `docs/RADAR-01.md`.

### CH-012 · 2026-12-18 · finding · RADAR-01 refinement: query all local objects; Title Radar covers every type

**Generic Graphe change, not Radar-specific.** `query` now accepts an omitted type:
`{"query": {}}` returns the visible local entity space across all types; a binding may put
`"*"` in `queryTypes` as the all-types wildcard (specific type names still work). Policy,
grammar, evaluator, local query and unit tests updated; 159 tests pass. The Radar scan behaviour
was rebound to `queryTypes: ["*"]` and now indexes every visible object with a `title`
(Note, Document and so on), not just Notes; a Document fixture and all-objects assertions were
added to `tests/test_radar.py` and `examples/radar_demo.py`; `docs/RADAR-01.md` updated.

### CH-013 · 2026-12-18 · finding · BEHAVIOUR-INTERFACE-01: declarative interface on Graphe behaviour entities

Added the declarative `description` + `interface` convention for Graphe behaviour entities
(format version `1.0`; subject/parameters/returns value descriptors; effects vocabulary
`get`, `query`, `patch`, `create`, `invoke`; optional preconditions/examples). No Morpheus API,
Graphe expression, runtime type-enforcement or authority change; legacy JS/Python hooks are
untouched. Live m1 Graphe behaviours (Hello fetcher, Query notes, Title Radar scan/search/
describe) and test/demo fixtures now carry accurate declarations; each live edit was a normal
entity revision followed by owner approval under the existing governance mechanism. Two tests
added: interface discovery via ordinary Graphe `query` of `Behaviour`, and interface edit →
revision bump → approval required. Full suite **161 passed**. Convention and examples:
`docs/BEHAVIOUR-INTERFACE-01.md`.

### CH-014 · 2026-12-18 · finding · CAPABILITY-RADAR-01: capability discovery and three generic expressions

Added a Capability Radar as an ordinary `Radar` entity with four Graphe behaviours `scan`,
`search`, `inspect`, `describe`, indexing public capability declarations
(`capabilities: [{hook, description, parameters, returns, sideEffects}]`) from entities visible
to the local `graphe` principal. Generic Graphe expressions `flatMap`, `concat` and `distinct`
were added because the implementation required flattening declarations across entities,
combining hook-name and description matches, and deduplicating results; no Morpheus API,
authority or SYM change. Capability Radar and its four behaviours carry BEHAVIOUR-INTERFACE-01
interface declarations. Tests: 26 unit Graphe tests, 4 Title Radar tests, 2 Capability Radar
tests; full suite **165 passed**. Report: `docs/CAPABILITY-RADAR-01.md`; demo:
`examples/capability_radar_demo.py`.

### CH-015 · 2026-12-18 · finding · RELATIONSHIP-RADAR-01: relationship discovery and four generic expressions

Added a Relationship Radar as an ordinary `Radar` entity with four Graphe behaviours `scan`,
`search`, `inspect`, `describe`. It infers edges from public fields whose string or array
values are existing visible entity ids (excluding metadata fields, hidden/missing targets,
nested objects and self-edges), indexing `{from, fromType, predicate, to}` entries. Generic
Graphe expressions `entries`, `typeOf`, `member` and `not` were added because the scan required
object field enumeration, type checks, membership and negation; no Morpheus API, authority or
SYM change. Relationship Radar and its behaviours carry BEHAVIOUR-INTERFACE-01 declarations and
capability declarations. Live m1 scan indexed 123 edges across 94 entities and 9 predicates;
Capability Radar was rescanned after the new entity and now reports 11 capabilities across 4
entities. Full suite **168 passed** (27 Graphe unit, 31 integration, 4 Title Radar, 2 Capability
Radar, 2 Relationship Radar). Report: `docs/RELATIONSHIP-RADAR-01.md`; demo:
`examples/relationship_radar_demo.py`.

### CH-016 · 2026-12-18 · finding · RADAR-02: Relationship Radar rewritten to the RADAR-02 contract

Replaced the RELATIONSHIP-RADAR-01 live entity with the RADAR-02 Relationship Radar:
`description`, capability strings (`incomingRelationships`, `outgoingRelationships`,
`unresolvedRelationships`), `lastScan`, `statistics` and index entries
`{source,target,path,resolved}`. Five Graphe behaviours (`scan`, `incoming`, `outgoing`,
`unresolved`, `describe`) replace the earlier four; `scan` recursively `walk`s public
entity structures, excludes the Radar itself and metadata paths, detects references with
`isReference`, resolves targets with `member`/`any`, and patches index/statistics/lastScan in
one governed PATCH. New generic expressions `walk`, `isReference`, `any`; full suite **173
passed**. Live m1 scan: 508 entities, 1,593 relationships, 90 unresolved, 1.98 s; eight
`radar-demo/…` sample objects were seeded for the Radar Explorer app; Capability Radar rescanned
to 11 capabilities across 6 entities and Title Radar to 466 objects. Report: `docs/RADAR-02.md`.

### CH-017 · 2026-12-18 · finding · Radar Explorer app and sample space

Added the Radar Explorer single-page app on m1 at `/radars/` (source
`~/Dropbox/zeptosphere/radar-explorer/`), behind the m1 login, linked from the launch pad
(Experiments) and registered as Application `apps/radar-explorer`. It queries the live Title,
Capability and Relationship Radars through ordinary hooks: describe/scan/search, capability
inspect, relationship incoming/outgoing/unresolved, and a combined “Sri Lanka notes + translate
capability” question. Seeded eight `radar-demo/…` sample objects; rescanned live Radars
(Title 466; Capability 11 across 6 entities; Relationship 508 entities / 1,593 relationships /
90 unresolved). Report: `docs/RADAR-EXPLORER.md`.

### CH-018 · 2026-12-18 · finding · RADAR-03 Space Radar, common Radar interface, Type Radar, binding ref and invoke expression

Added Space Radar `…0011` with five Graphe behaviours (`scan`, `capabilities`, `discover`,
`research`, `describe`) managing only a registry of specialist Radars. Title, Capability and
Relationship Radars gained `discover` hooks and `describe` fields `radar` +
`discoveryCapabilities`; Type Radar `…0012` (`describe` + `discover`, dynamic `query.type`)
was added and authorised after the Space Radar was running, extending capabilities with
`typeSearch` without changing Space behaviour. Generic extensions: `binding` ref root exposing
the behaviour's own allowlist, `invoke` as an expression (map collects results without mutable
variables), and dynamic query type expression. Governance keeps explicit operator targets/hooks;
unauthorised Radars are filtered out; delegation to self is prevented; provenance fields
`discoveredAt`/`providerLastScan`/`requestedAt`/`registryScannedAt` preserved; failed scan keeps
previous registry. Tests: **176 passed** (31 unit, 2 RADAR-03); report `docs/RADAR-03.md`, demo
`examples/radar03_demo.py`; Radar Explorer now has a Space Radar tab. Live: phase 1 3 Radars/5
capabilities; phase 2 4 Radars/6 capabilities; Space scan behaviour unchanged v1.

### CH-019 · 2026-12-18 · finding · OBSERVATION-01 entity observation and statistics layer

Added an opt-in, configurable observation layer (`app/observation/`) with an independent
statistics store keyed by canonical entity identity, separate from entity documents and
versions. The common operation pipeline records reads, updates, creates, deletes, queries,
hook invocations, recognised events and SYM inbound/outbound interactions once per operation,
with declared/runtime-established/unknown actor attribution (X-Actor remains informational and
never changes ACL decisions). Statistics cover lifecycle, interactions, actors and
counterparts (bounded, overflow aggregated), deterministic structural evolution (content,
properties, types, references, hooks; hooks inspected without exposing contents), behaviour
utilisation on subjects and behaviour entities (shared reuse), daily UTC activity aggregates
with retention, and federation direction/trace ids. `GET /objects/{id}/stats` is governed by
the write credential and optional per-entity `_private.acl.stats`, never observes itself, and
returns an explicit unobserved state. Disabled by default: no records created, existing
records preserved, re-enable resumes without reconstructing history. Buffered writes default
to 5 s with documented loss window. Tests: 6 new observation tests (including legacy/Graphe
attribution, shared behaviour reuse, scope/category/source exclusions, disabled/re-enable,
requireActor, buffering/restart persistence, stats ACL, deleted entities, events, SYM
federation); full suite **182 passed**. Report `docs/OBSERVATION-01.md`; benchmark
`examples/observation_benchmark.py` (buffered overhead ~5–9% in the measured benchmark).

### CH-020 · 2026-12-18 · finding · first-party app actor declarations

All first-party apps in the workspace now send a declared application identity in the
`X-Actor` HTTP header on Morpheus API calls (`urn:app:<name>` — notes, map, iris, shell, edit,
activities, inspire, library, portfolio, laws, dashboard, radar-explorer, ac-dashboard,
proteus, fieldbook). Iris was rebuilt with the header wrapper; static apps and deployed m1
mounts were updated. Application actor identities are declared and informational; ACL
decisions are unchanged and `requireActor` remains false until legacy clients are updated.

### CH-021 · 2026-12-19 · feature · Entity space dashboard in Radar Explorer

Added `GET /observation/overview` (read-only aggregate over objects and OBSERVATION-01
statistics, including X-Actor calling/being-called counts) and an **Entity space** tab in
Radar Explorer showing object counts by type, size distribution, largest objects, observation
summary, daily activity, X-Actor interactions in both directions, and observed objects with
their callers/callees. Backend deployed to m1 (app backup `app-20261219-overview.tar.gz`);
Radar Explorer static files updated. Tests: 183 passed (`tests/test_observation_overview.py`).

### CH-022 · 2026-12-19 · navigation · launchpad dashboards and Iris/Shell links

Launch pad gained a **Dashboards** section linking **Radar & Entity space** (`/radars/`, now the
default Entity space tab) and **VPS dashboard** (`/dashboard/`), with Iris, Shell and VPS
dashboard quick links in the header. Radar Explorer's header now also links Shell (with Iris
and Launch pad), and the VPS dashboard header links Iris and Shell. Sources updated in
`~/Dropbox/zeptosphere/{m1-launchpad,radar-explorer,vps-dashboard}` and deployed to m1 mounts.

### CH-023 · 2026-12-19 · feature · read-only Mail app with save-to-Morpheus

Added `app/mail/` (read-only IMAP via `/mail-api/status|folders|messages|message`, all with
`SELECT readonly` and `BODY.PEEK`), config `mail_imap_host/port/username/password/timeout`,
static `/mail/` app deployed on m1, Application `apps/mail` and registry membership, launch pad
card, and an explicit **Save to Morpheus** action storing selected messages as `@type: Email`
objects under `mail/…` with `X-Actor: apps/mail`. Credentials stay in m1's 640 config; the
password is not yet entered for `mulder@skystrategy.com`. `tests/test_mail.py` 3 tests (test count with the later change); full
suite recorded in `tests/test_mail.py` history. Live IMAP flow verified read-only against Infomaniak with the agent's
own mailbox. Docs: `docs/MAIL-APP.md`.

### CH-024 · 2026-12-19 · feature · Mail password entry from /mail/

The unconfigured `/mail/` page now carries a password field (phone-friendly). It POSTs
`/mail-api/set-password` (login-protected), which atomically stores `mail_password` in the
server config and updates the running config; the value is never returned, logged or written
into an object. Full suite **186 passed**. Credentials remain out of the object space.

### CH-025 · 2026-12-19 · feature · Mail folder visibility prefs

Mail sidebar gained **Choose** — a folder checklist with Show all / Clear / Only INBOX and a
server-stored selection (`GET/PUT /mail-api/preferences`, file `<storage_path>/mail-preferences.json`,
640) so hidden folders stay hidden across phone and desktop. Chat tests 4; full suite **187 passed**.

### CH-026 · 2026-12-19 · feature · Mail hidden messages and categories

Right-swipe on a mail row toggles app-level hidden state (no IMAP flag changes); hidden
identities and display categories persist in `mail-preferences.json` (`hiddenMessages`,
`messageCategories`; defaults `[]`/`["visible"]`). Added a **Categories** button beside
**Load older** with Visible/Hidden checkboxes and marked hidden rows; server preferences
accept partial updates. Tests updated (187 passed).

### CH-027 · 2026-12-19 · feature · Mail “month” category

Added the **Month — last 30 days only** category (`month`) to the Mail Categories menu. It is
an AND date filter over the message Date header (invalid dates excluded when active) and
combines with Visible/Hidden visibility selections.

### CH-028 · 2026-12-19 · feature · Mail HTML bodies and images

Mail detail now returns sanitized `bodyHtml` and inline image metadata; full-screen reader
renders HTML in a script-blocked sandboxed iframe (sans-serif styling) so remote and inline
images display. Added read-only `/mail-api/part` (image parts only, `BODY.PEEK[]`) with
`cid:` rewriting and referrer policy; sanitizer removes active content. Tests: 188 passed.

### CH-029 · 2026-12-19 · feature · Mail attachments open in the browser/default viewer

Attachment metadata is now clickable; `/mail-api/attachment` returns the file bytes read-only
(PEEK) with its content type and filename, inline for PDF/images/Office and forced download for
HTML/SVG/XML/JS. Tests: 189 passed.

### CH-030 · 2026-12-19 · feature · Saved Email uploads PDFs/images as Media references

Saving a mail now uploads supported attachments (PDF and images, ≤40 MiB) to `/media` and
adds `media`/`mediaUrl`/`sha256` to each attachment entry plus a top-level `media` reference
array on the `Email` object; unsupported attachment types remain metadata-only with a notice.
Tests: 190 passed.

### CH-031 · 2026-12-19 · feature · Mail Morpheus category (saved messages)

Added the **Morpheus — saved messages** category; `GET /mail-api/messages` now includes
`saveId` and `saved` (checked against the object store), and the list updates a saved flag
immediately after Save to Morpheus. Tests: 190 passed.

### CH-032 · 2026-12-19 · feature · Mail reply and send

Added `Reply` in the full-screen reader with To/Cc/Subject/body, threaded `In-Reply-To` and
`References`, `POST /mail-api/send` via Infomaniak SMTP (587 STARTTLS, same device password),
Sent-folder copy via IMAP APPEND, and header-injection validation. Config adds
`mail_smtp_host`/`mail_smtp_port`. Live SMTP login verified on m1; tests 191 passed.

### CH-033 · 2026-12-19 · feature · Mail New compose and outgoing attachments

Added a top-bar **New** button for new mail and compose **Attach files** support (up to 10
attachments, 20 MiB total, base64 in `/mail-api/send`, MIME `add_attachment` in SMTP message
and Sent copy). Tests: 192 passed.

### CH-034 · 2026-12-19 · feature · Mail Reply all and 10-second new-mail polling

Added **Reply all** (addresses deduplicated and own address excluded) and `GET /mail-api/poll`
(read-only STATUS of visible folders on one IMAP connection, every 10 s; auto-reload at top or
new-mail notice; pauses when hidden). Tests: 193 passed.

### CH-035 · 2026-12-19 · feature · Mail colour schemes

Added Paper, Sepia, Slate, Sage and Midnight themes selectable in the menu, applied with CSS
variables, saved in `theme` preference (and mirrored to localStorage). Tests: 193 passed.

### CH-036 · 2026-12-19 · ui · Mail colour schemes revised

Replaced Sepia and Sage with Bright, Sunlight and Mint; the menu now offers Paper, Bright,
Sunlight, Mint, Slate and Midnight.

### CH-038 · 2026-12-19 · app · Horizon Phase 1 calendar

Added HORIZON-01 Phase 1: bounded `/horizon-api/projection` read model, static
Horizon app with Today, Horizon, Year, Explore, Journey and event CRUD, demo
seed/reset script and tests. Mounted at `/horizon/`, Application entity
`apps/horizon`, launchpad card. See `docs/HORIZON-01.md`.

### CH-039 · 2026-12-19 · design system · THEME-01 shared application themes

Added six ApplicationTheme entities, ThemePreferences entity, ApplicationTheme schema,
shared `/static/theme.js` resolver (validation, extension defaults and contrast-checked
onPrimary, precedence, aliases, caching, network fallback) and a Colour scheme picker in
all apps (app override, global default, inherit/reset, preview and save). Added six-palette
gallery, contrast report (120 checks, 0 failures), provisioning and test scripts. See
`docs/THEME-01.md`.

### CH-040 · 2026-12-19 · ui · Horizon design refinement

Restyled Horizon to the supplied editorial design: Today briefing, date-rail Horizon
timeline, Year mini-month map with journey bars, full-screen Journey detail with photos,
itinerary arrival times/zones and icons. Added optional `cover` images for Journey and
Possibility; demo seed updated and reset fixed to use owner actor.

### CH-041 · 2026-12-19 · feature · Mail to Horizon extraction

Added Mail reader **Send to Horizon** and `POST /horizon-api/from-email` using the server
LLM (`app/horizon/extract.py`) to extract a meeting/trip, validate the JSON, and create
Place/Person/Journey/CalendarEvent entities with mail provenance and idempotent re-send.
Adds 5 tests (`tests/test_horizon_email.py`); full suite 206 passed.

### CH-042 · 2026-12-19 · ui · Horizon appointment-type coloured icons

Added six coloured SVG category badges (travel, social, health, cultural, professional,
personal) and displayed them on events in Today, Horizon, Journey itinerary and event
detail; preview sheet at `/horizon/icons/preview.html`.

### CH-043 · 2026-12-19 · ui · Journey travel events on calendar days and bigger rounded icon badges

Journey-linked travel events now appear as appointments on their days in the Horizon timeline
(and Today already showed them); the mail extractor prompt requires a CalendarEvent for every
dated flight/train/hotel in a trip confirmation. Appointment icons redesigned as larger
rounded-rectangle gradient badges with richer white glyphs and accent details.

### CH-044 · 2026-12-19 · feature · Send email images to the Horizon LLM

Mail's Send to Horizon collects inline/attached images (max 4, 3 MiB each, 8 MiB total)
and posts them with the email text; Horizon validates them and sends image_url parts to
the vision-capable model. Tested live with a screenshot-only body; adds 2 unit tests
(full suite 208 passed).

### CH-045 · 2026-12-19 · ui · Dedicated hotel icon

Added a brick rounded-rectangle bed badge for hotel/stay appointments; hotel check-in/out
titles and extracted hotel events are mapped to it, distinct from the travel plane.

### CH-046 · 2026-12-19 · ui · Remove Horizon demo banner and reset control

Removed the demo banner and Reset demo control from the Horizon UI; the fictional demo was
already removed from the entity space. Demo seed/reset scripts and tests remain in the
repository for development.

### CH-047 · 2026-12-19 · fix · Distinct appointment icons restored; cultural icon

Fixed eventIconKey returning glyph names instead of badge keys, which had made most event
types fall back to the Personal icon. All categories now render their own badge; cultural
events (exhibitions, museums, festivals, concerts, arts) show the violet museum badge, with
title keyword fallback when a category is missing or personal.

### CH-048 · 2026-12-19 · ui · Year view shows the year in detail

Added a visible "The year in detail" list under the mini-month map, grouped by month with
date, appointment badge, title, time and place for every event, plus journeys with cover
thumbnail/dates; tapping opens the event or journey. Mini-month summaries are visible
again instead of screen-reader-only.

### CH-049 · 2026-12-19 · ui · Clean Year heat-map and month drill-down

Year view reduced to text-free mini-month grids with day-background colours by appointment
type (journey days amber); circles/dots/bars and all explanatory text removed. Clicking a
month name opens a month view (calendar with coloured days + event/journey list); clicking
there opens the event or journey.

### CH-050 · 2026-12-19 · feature · Nearby activities "to Horizon" button

Each Nearby result now has a "to Horizon" button that saves the activity as a Horizon
Possibility entity (title, description/note, source URL, opening hours, valid date, kind,
Nearby provenance) and links/creates a Place entity from the result's location. Idempotent
per activity; the button shows "in Horizon ✓". Verified live: test possibility appeared in
the Horizon projection and Explore list; test entities removed.

### CH-051 · 2026-12-19 · fix · Nearby event links fall back to Google when dead

Added `/activities-api/go`: "open the page" links (results and saved notes) now pass
through a server-side link check with safe public-host redirects and a short cache; a live
page redirects to the page, an unreachable/slow/non-web URL redirects to a Google search
for the result's title and place. Prompt-less URL normalization adds https:// when missing.
Tested: geneve.com event → direct; lescommunesgenevoises.ch timeout → Google; invalid
domain → Google. Adds 4 tests (full suite 212 passed).

### CH-052 · 2026-12-19 · feature · Destination and hotel photos for flight/hotel events

Added Wikimedia Commons photos (with credits) for destination cities and hotels; flight
events use destination-city covers, hotel check-in/out events use hotel covers. Thumbnails
in Today/Horizon/Journey/month entries; hero image and credit in event detail. Backfilled
11 existing events from a data backup; new mail-extracted events enriched automatically.
Adds 4 tests (full suite 216 passed).

### CH-053 · 2026-12-19 · ui · Journey confirmed panels show destination/hotel photo

Journey entities now carry covers (destination city, or hotel for stays); compact Today
"Coming up · Confirmed" panel shows a rounded thumbnail and the Horizon "Journey ·
Confirmed" panel uses the photo full-bleed. Backfilled all 6 existing journeys; new
mail-extracted journeys enriched automatically. Adds journey target test (217 passed).

### CH-054 · 2026-12-19 · fix · Hotel with no Wikimedia photo falls back to destination city

Hotel events and journeys now carry a destination-city fallback parsed from the journey title
("Stay at Hotel X, City") or the place address. When no hotel image is found, the city photo
is used instead. Added Port de Pollença photo for Hotel Villa Singala (Aug 2027) and
backfilled its check-in/check-out events and journey. Accent-insensitive photo keys fixed.
Adds fallback test (full suite 218 passed).

### CH-055 · 2026-12-20 · feature · Forward option in Mail

Added **Forward** to the Mail reader. It opens the composer with an empty recipient, a
Fwd: subject and the original message quoted under a Forwarded message header; original
attachments are included within the 20 MiB limit. Forwards are sent as new messages without
In-Reply-To/References. Verified in the live Mail app.

### CH-056 · 2026-12-20 · ui · VPS dashboard section jump buttons

Added a sticky row of three buttons at the top of the VPS dashboard: Server stats
(#server-stats), Graphe approvals (#graphe-approvals), Web stats (#web-stats), with
scroll-margin so each heading lands clear of the bar. Verified on mobile and desktop.

### CH-057 · 2026-12-20 · feature · Visit stats time scales (day/week/month/year/all time)

Dashboard visit section now has Day / Week / Month / Year / All time buttons and updates
the whole Visits view (cards, tables, daily traffic and hourly bars). The VPS collector
builds per-scale GoAccess summaries in visits.json (rolling 24h, 7d, 30d, 365d and full
log) and reuses the full-log summary when a window covers the whole log. Verified: Day
3,106 requests vs All time 7,489 on 20 Dec; current log begins 17 Dec.

### CH-058 · 2026-12-20 · fix · Traffic graph follows the selected time scale

The visit traffic chart is no longer always per hour: Day shows 24 hourly bars, Week and
Month show per-day bars, and Year and All time aggregate daily data into per-month bars.
The heading changes accordingly; labels fit small screens.

### CH-059 · 2026-12-20 · feature · Python Entity SDK live and hosted Messenger app

Validated the supplied Zeptosphere Python SDK against live m1 (7 unit tests, SDK smoke test,
two-instance messenger restart test, independent RoomAnalysis). Added a hosted Messenger app at
`/messenger/` behind the m1 login using existing `/objects` APIs, mount `messenger`, launchpad
card under Experiments, Application `apps/messenger`, and a seeded **Zeptosphere lab** room with
three messages and a RoomAnalysis. SDK copied to `~/Dropbox/zeptosphere/python-sdk/`.
Report `docs/MESSENGER-APP.md`.

### CH-009 · 2026-12-20 · live scenario · SYM-02 cross-server Messenger on m1 and m2

Deployed SYM-02 onto the live m1 code line and the m2/m3 experimental app, enabled dynamic
introduction for the m1↔m2 peer, added the Henk mailbox on m1 and the **Zeptosphere lab — m2**
room and mailbox on m2, invited m1 (room added to the mailbox via the authenticated
introduction), and migrated the hosted Messenger app to mailbox discovery with room
`listMessages`/`sendMessage` hooks and a legacy fallback. Verified in the live browser: one
room list spans m1's existing rooms and the m2-hosted room; messages read from/created on m2
through m1 with no m1 shadow objects. Live-main suite: **233 passed**; backups and exact
objects in `docs/SYM-02.md` §11.

### CH-010 · 2026-12-20 · deployment · m2.zeptosphere.org public with login gate

Added Infomaniak DNS record `m2.zeptosphere.org A 54.36.190.173`, enabled the Caddy site for
m2 (HTTPS certificate issued), and enabled the owner password gate on m2 (same password as m1,
separate session secret). Unauthenticated `/objects` is refused/redirected; authenticated
requests and the m1↔m2 SYM-02 peer operations work. Caddyfile backup in `m1/backups/`.

### CH-011 · 2026-12-20 · fix · SYM-02 grant renewal and SDK HTTPS/helper

Expired one-hour grants broke m1→m2 reads (`403 grant has expired`). Raised m2's export
lifetime to 86 400 s, re-invited the room with a fresh grant ID and re-listed messages
(fresh message grants). SDK `client.py` now falls back to the macOS system CA bundle when
Python has no root certificates; added `examples/inspect_m1.sh` / `inspect_m2.sh` to fetch
the server key over SSH and run `inspect_room.py`. Verified `inspect_room.py` through m1:
5 messages, senders Fred 1 / Henk 4.

### CH-012 · 2026-12-20 · experiment · autonomous entities across m1 and m2

Ran the three-entity autonomous monitoring experiment live: DemoSensor + DemoAlarm on
m1, DemoMonitor on m2, driven only by server-side scheduled hooks and SYM-01 static
routes. Added m2 routes and hook permissions, m1 inbound targets/hook, and enabled
m2's background scheduler. Result: sensor 18→28 over 25 s, alarm raised once at 24 °C,
monitor completed with 8 observations and no failures, with no client running. Details:
`docs/AUTONOMOUS-ENTITIES.md`.

### CH-013 · 2026-12-20 · app · autonomous entities control panel

Added `/autonomous/` on m1: live cards for DemoSensor (m1), DemoMonitor (m2) and DemoAlarm
(m1), interaction arrows, 1 s polling, threshold control, Start demo (reset/arm/start) and
Reset. Static source in `~/Dropbox/zeptosphere/autonomous-panel`, mounted at
`/srv/morpheus/m1/mounts/autonomous`. Added m1 static route/outbound target and m2 inbound
target for the Monitor so m1 resolves and patches it over SYM.

### CH-014 · 2026-12-20 · dashboard · Graphe off and apps by server

Graphe is discontinued: `graphe.enabled` is false in m1, m2 and m3 configs (backups
`config-before-graphe-off-20261220.json`), and the Graphe approvals section, nav link and
fetch logic were removed from the VPS dashboard. The dashboard now has an "Apps by server"
panel built from the collector: m1 shows its nine mounted apps (`/autonomous/`, `/daily/`,
`/dashboard/`, `/horizon/`, `/launchpad/`, `/mail/`, `/messenger/`, `/radars/`,
`/signal/`); m2 and m3 have no mounts (Iris remains built in). Collector backup:
`m1/backups/m1-dashboard-collect-before-apps-20261220.py`.

### CH-015 · 2026-12-20 · dashboard · apps list includes built-in demo apps

Apps by server now probes and lists both mounted and built-in apps. m1 built-ins: iris,
notes, shell, edit, activities, inspire, library, map, portfolio, laws. m2/m3 built-ins:
iris, shell, edit, activities, inspire, library, portfolio, laws (notes and map are 404
there). Mounted: m1's nine mounts, none on m2/m3. `apps` JSON now also carries `mounted`,
`builtin` and combined `apps` lists.

### CH-016 · 2026-12-20 · deployment · align m2/m3 built-ins with m1

m2/m3 were running an older copy of the app (`/srv/morpheus/sym/app`): old Iris (Setup
button instead of Refresh) and no notes/map. Replaced it with m1's app package (backup:
`m2/backups/app-before-align-20261220.tgz`) and copied `m1/examples/apps` to
`/srv/morpheus/examples`; restarted m2/m3. `api.py` and Iris index hashes now match m1;
all ten built-ins answer 200 on m1, m2 and m3; the dashboard apps panel now shows the same
built-in set on each server.

### CH-017 · 2026-12-20 · app · The Weather House

Added the Weather House demonstration: Weather on m1 (Open-Meteo, 15-minute
scheduled `onTick` via `http_get`, stale-safe failure handling); House, Couple,
Wardrobe and Departure on m2 (5 s House schedule, 5-minute normal departures,
75 s outings, clothing rules and two variants per band, canonical UUID
Departures); cross-server Couple→Weather GET via static SYM; m1 static routes
for the presentation app. Added `weather-house` mount on m1 and the Nixie-clock
Alpine scene at `/weather-house/`. Scripts and source are in
`examples/weather-house/` and `~/Dropbox/zeptosphere/weather-house/`. Normal
mode restored (real weather, 300 s departures); history reset for a clean start.

### CH-018 · 2026-12-20 · app · Weather House locations

Weather House can now select among nine locations: Divonne-les-Bains, Namur,
Tannay (Vaud), London, Amsterdam, Saint-Jean-Cap-Ferrat, Puerto Pollensa,
Sevilla and Bangkok. The app selector patches the Weather entity's place and
coordinates and invokes its own `onTick` (the browser still never calls
Open-Meteo); Weather's hook builds the Open-Meteo URL from latitude/longitude
with `timezone=auto` and takes the forecast start from `current.time`.
`provision.py set-location --place <key>` does the same from the operator
side. Verified Bangkok (28.6 °C clear) and back to Divonne live; demo state
reset to Divonne, indoor, no departures.

### CH-019 · 2026-12-20 · app · Weather House scenes adapt to location

Each weather location now has its own scene in `scenes.js`: Alpine chalet and
snow (Divonne; Tannay with Lake Geneva), brick Meuse house (Namur), London
terrace with Big Ben and the Eye, Amsterdam canal gables and bridge, Cap Ferrat
villa with sea and cypress, Pollensa whitewashed beach villa, Seville courtyard
with orange tree and Giralda, and Bangkok teak house with palms, river and wat
spires. The page uses the selected place's IANA timezone for the scene's
lighting, sun/moon position and sky palette, while the Nixie clock remains on
the viewer's clock. Scene SVG is generated from `scenes.js`; the door and couple
remain common coordinates so House occupancy and Departure clothing still drive
them. Scene container aspect adjusted so edge landmarks are not cropped on a
phone. Verified all nine scenes; demo reset to Divonne, normal, indoors, live.

### CH-020 · 2026-12-20 · app · Weather House mantel redesign

Kept the house scene and redesigned everything around it: a brass-and-bottle-green
mantelpiece with bezelled Nixie tubes, engraved clock rail, date/location line,
a new weather deck (big temperature, condition, feels/wind/rain/today metrics
and five forecast tiles) and matching caption/footer styling. Added
`Cache-Control: no-store` and new asset versioning to avoid a stale frozen tab.
Verified clock seconds and weather poll live; all nine scenes and the door/couple
still render.

### CH-021 · 2026-12-20 · app · Weather House designed around the little house

Removed the Nixie clock entirely and redesigned the rest as if the only brief
were the little house: full-width hero scene, a frosted weather badge on the
landscape, a quiet house/outing plaque, an open almanac below (air-right-now
metrics and next five hours), and a minimal header carrying location, date,
live status and local place time. Weather's hook now records `currentTime` and
keeps six forecast entries so "Next hours" begins at the next hour, not the
past one. Scene and location adaptations unchanged.

### CH-022 · 2026-12-20 · app · Weather House: both figures, and staying in

The House now checks the local weather and local hour before stepping out:
quiet hours 22:00–07:00 (place local time from Weather.currentTime), and stays
in for thunderstorms, heavy rain, heavy snow, wind ≥ 45 km/h or apparent
temperature ≤ −8 / ≥ 33 °C. Reasons appear in the caption ("night — staying
in", "thunderstorm — staying in", …); limits are House fields. The couple's
two figures were overlapping because the step-bob CSS animation overrode
Tomas's SVG translate; each figure is now wrapped, separated 30 units, and the
outside scale rises to 1.6. Verified Bangkok 22:30 night skip, simulated
thunderstorm skip, and both figures visible outdoors.

### CH-023 · 2026-12-20 · app · Weather House quiet hours and no-outing feedback

Bangkok at 22:30 was inside the 22:00–07:00 quiet window, so the House was
correctly staying in, but the caption still promised "next outing in 1m" until
the next 5-minute check — which read as "no one comes out". Quiet hours moved
to 23:00–07:00 (House fields `quietStartHour`/`quietEndHour`), and the caption
now shows "night — staying in" and "resting until morning" immediately from
those fields. Verified a daytime departure at Saint-Jean-Cap-Ferrat at 16:43:29
(outdoors, outing 5) with both figures visible and larger.

### CH-024 · 2026-12-20 · app · Weather House: always out, with nightwear and umbrellas

The couple always comes out regardless of the weather or time of day. Removed
the House's night/severe-weather gate and its quiet-hour fields. The Couple now
uses the Weather `currentTime` hour with Wardrobe rules `nightStartHour: 23` /
`nightEndHour: 7` to choose a `nightwear` band (two variants: pyjamas/slippers;
nightdress/dressing gown), while still adding raincoats/umbrellas, wind scarves
or winter accessories from the weather. The app no longer shows "staying in";
it colours the figures for nightwear. Verified: Bangkok 22:30 thunderstorm →
nightwear + raincoats/umbrellas + scarves; Saint-Jean simulated thunderstorm →
House departed (outing 6) with jackets, raincoats and scarves.


### CH-025 · 2026-12-20 · SYM-02 Revision 2 · generic verified entity introductions

Generalised SYM-02 beyond Messenger: `POST /sym/v2/introduce` verifies an `{entityId,
authorityId}` reference through an authenticated `POST /sym/v2/verify` at the configured
authority, checks local/static/route conflicts and capacity, and persists a generic resolution
route (`kind: "entity"`) without creating a grant. Peer `inbound`/`outbound` policies may now
use `targets: ["*"]` (or exact lists) so new relationships need no per-ID server config, while
resolution, peer policy and entity ACL remain separate checks; `POST /sym/v2/forget` removes
routes independently of grants. Routes/grants moved to indexed SQLite (`sym-02.db`) with
automatic migration of legacy `sym-02.json`. Added SDK `EntitySpace.introduce`, hook
`entity.introduce`, `examples/sym02_rev2_two_server.py`, `tests/test_sym02_revision2.py`, the
specification `docs/SYM-02-REV2.md` and report `docs/SYM-02-REV2-REPORT.md`. Existing SYM-01 and
Messenger tests unchanged; full suite 244 passed.
