# Morpheus server specification · SPEC-6

**Draft 3 · 17 December 2026 · Authorised content replacement · Implementation pending**

[Decisions](DECISIONS.md) · [Frozen SPEC-5](references/SPEC-5.md) · [Verification](TRACEABILITY.md)

A content editor can replace the public content of an object without seeing
or controlling its private information. A more focused edit can change one
field. Both operations preserve the identity of the entity and remain subject
to its rules.

**Version boundary.** [SPEC-5](references/SPEC-5.md) remains the reference for the current
release. This checkout preserves omitted private metadata on PUT. It lacks
the field-level controls and PATCH operation specified in this draft.

Draft 3 supersedes draft 2's whole-object PUT rule. Sections 4 and 5 define
the agreed distinction between content, protected information and server
state. The patch format, detailed response codes, revision mechanics and
capability declaration remain proposed engineering choices.

## 1. Scope and authority

**S6-01 · Compatibility claim.** Identify the specification revision, the
capabilities claimed, the test configuration, known differences and the
evidence for the claim. An implementation may choose any internal language,
storage engine, framework or process model consistent with that claim.

**S6-02 · Interpretation.** In this draft, “must” denotes an obligation,
“may” a permitted choice. The numbered rules below take precedence over
incorporated clauses. Examples, diagrams, historical observations and test
counts are explanatory. The defect exclusions of frozen §0 apply throughout.
No test may require an excluded defect.

**S6-03 · Disagreements.** Under the proposed policy, the approved text
governs a compatibility claim. If a test and an obligation disagree, record
both outcomes and leave the disputed claim unresolved until reviewed.
Correct the text or the test through a recorded decision. Identify any
accepted deviation in the result. A passing run establishes evidence only
for the exercised conditions.

For SPEC-5 reports, retain the original suite-first rule. A test failure
against SPEC-6 must identify the disputed clause and the observed exchange.
Neither a passing test nor current implementation practice amends approved text.

## 2. Scope of compatibility

**S6-04 · Core and declared capabilities.** A server claiming the proposed
Morpheus core must implement the object model, identity and resolution,
authorised representations, collection reads, GET, PUT, PATCH and DELETE
with the semantics below. A server must satisfy every obligation of each
additional capability it declares. The declaration must name its supported
operations, versions, constraints and evidence. A published statement is
sufficient for this draft. No discovery endpoint is prescribed.

| Capability | What to verify when claimed |
| --- | --- |
| Entity methods and rendering | Parameters, result, refusal, state transition and promised side effects |
| Event publication | Event structure, delivery to applicable subscriptions and declared failure semantics |
| Subscriptions | Registration or stored subscription, filter matching and receipt of relevant events |
| Schedules and pending work | Trigger conditions, activation, state changes and failure outcomes |
| Migrations, media, transfer or provider services | The corresponding declared operation and observable results in §§7–10 |

A server's capabilities and an object's requirements are separate. A static
note need not publish or subscribe to anything. A server claiming subscription
support must still pass the subscription cases on a suitable fixture.
A missing subscription capability rules out hosting an object that depends
on it, even if an ordinary GET succeeds.

### Worked compatibility decision

An instrument exposes `refresh`. Given the same controlled quotation, its
contract requires a new price, a recorded observation, a specified result
and one price-change event when a threshold is crossed. Check the invocation,
the next read and the subscriber's receipt. Repeat with an unchanged price
to check the absence of a spurious event.

A Rust implementation can meet this contract using a native function.
If the caller also needs to upload and execute arbitrary Python hooks, that
is a separate runtime capability. A native implementation of one method
does not establish general Python support.

Hosting suitability requires all capabilities needed by the object and
evidence of the promised behaviour. A receiving server may decline an
unsupported object. A change of runtime may require a separately agreed
conversion and validation of its behaviour. Universal import, a common
physical store and federation are outside this contract.

## 3. Objects, identity and names

**S6-05 · Stored representation.** An ordinary write must establish
`@id`, `@type` and `@context` under the base schema in frozen §2. The
request path supplies the ID. Validate the final state against that schema and the applicable type schema. In strict mode an unknown type
fails validation. Additional properties are permitted subject to the
configured schemas.

**S6-06 · Resolution.** For an ordinary GET, render, history lookup or
explicit hook invocation, apply the first matching phase below.

| Reference | First choice | Fallback |
| --- | --- | --- |
| Contains a colon | Exact ID | Recorded ID alias |
| Contains no colon | Live slug | Recorded slug alias |

An empty reference fails. Where one phase has multiple matches, ordering
is unspecified. A write, delete, raw storage lookup or shared hook reference
uses the exact ID. An application that reads by slug must use the returned
ID to replace the same record.

**S6-07 · Relationships.** References in domain fields remain JSON values.
An ordinary deletion removes the targeted object without cascading to
other records. Rename aliases require explicit retention. Resolving a
reference within one space conveys no information about its location on
another server.

## 4. Request admission and representations

**S6-08 · Three independent decisions.** For every operation, distinguish
what the caller may see, what the caller may change and which resulting
states are valid. A readable value may be protected against direct edits.
Authority to change a value does not confer authority to change the rules
governing it. Even an authorised change must satisfy applicable invariants.

| Layer | Responsibility |
| --- | --- |
| Server | Enforce identity, revision integrity, access decisions and atomic updates. |
| Class, where used | Define the shape, property constraints and invariants shared by entities of that class. |
| Ontology, where used | Define meanings and relationships between concepts. |
| Domain API | Define permitted actions, transitions, effects and any required method calls. |
| Object | Carry instance state, private information and any instance-specific rules or behaviour. |

An implementation may combine these responsibilities. SPEC-6 prescribes
no universal policy language, class engine or ontology processor. An
implementation must enforce the rules it claims to support. If it cannot
establish permission or evaluate a mandatory constraint, it must refuse
the affected write.

**S6-09 · Privileged information.** The reserved member `_private` is a
general compartment for information restricted to privileged principals.
It may contain domain data, lists of authorised users, policies, executable
definitions, schedules and other protected properties. Its contents need
not be visible to a client that may edit the public representation.

For example, consider this illustrative privileged view. The names inside
`_private` belong to the example domain. They have no built-in policy
semantics in Morpheus.

```json
{
  "@id": "urn:example:account:123",
  "@type": "Account",
  "@context": "urn:example:accounts:1",
  "version": 7,
  "description": "Operating account",
  "balance": 500000,
  "currency": "EUR",
  "status": "active",
  "_private": {
    "balanceEditors": ["accounting-service"],
    "statusEditors": ["compliance-officer"],
    "creditLimit": 100000
  }
}
```

The account API might require a posting operation to change the balance
and a suspension operation to change the status. Membership in
`balanceEditors` could authorise posting while leaving direct balance
edits forbidden. Changing the list itself requires separate authority.
A client may read a balance without learning either list or the credit limit.

The server must enforce these distinctions for people, services and agents.
Private reads, private writes, policy administration and object deletion
each require the corresponding authority. A privileged read alone grants
no right to replace protected data. The authentication mechanism belongs
to the declared security profile.

For the legacy development credential profile only, apply frozen §3.1
including case-insensitive header names, exact values and precedence of
a nonempty key over a bearer key in the absence of a valid session.
Keep `shell_private` disabled in that profile.

**S6-10 · Projection.** Ordinary reads must omit top-level `_private`
and any other information the caller may not see. An authorised privileged
view may include only the additional fields that principal may read.
A request for a full view cannot expand the caller’s authority.
Ordinary collection reads must apply the requested filters together and
omit unreadable objects. The envelope is always an object containing
`@graph`, including `{"@graph":[]}`. Compare collections by identity unless
an explicit ordering rule applies. A missing single object with the gate
disabled resolves to 404 before the full-view credential check.

**S6-11 · Exposure.** A stored field hidden by projection is still part
of the object. Full exports and execution can use it. A compatibility
claim must state the identity profile and any restrictions imposed on
execution, public routes or privileged views. A development actor assertion
carries no proof of individual identity.

## 5. Ordinary writes

**S6-12 · PUT replaces authorised content.** Use the exact ID in
`PUT /objects/{id}`. For an existing object, PUT replaces the complete
mutable content within the caller's authorised replacement scope. A caller
can replace public content without private access. A field outside that
scope survives omission. No operation may infer authority from a field
being visible, hidden or present in the submitted document.

### Property rules

| Property | Ordinary replacement or patch |
| --- | --- |
| `@id` | Identity stays fixed. Reject a supplied ID that conflicts with the path. |
| `version`, `lastModified`, creation metadata where present | The server controls these values. Preserve creation metadata and assign new write metadata under S6-14. |
| `@type`, `@context`, class binding and governed names | Preserve by default. A deliberate structural change requires an operation authorised for that purpose. |
| Mutable content, including ordinary relationships | PUT replaces the authorised content scope. PATCH changes only selected properties. |
| Protected public properties | Preserve when omitted. Reject changes that exceed authority or bypass required domain operations. |
| `_private` | Preserve on omission. An explicit private change requires specific authority over every affected property, including removals. |

The scope comes from the operation contract, the existing object's rules
and the principal's authority at the start of the request. A client cannot
enlarge it by submitting new permissions. The domain contract must make
the replacement semantics clear to clients without disclosing confidential
rules. If a scope cannot be safely determined, refuse the write.

### Replacement procedure

1. **Create or replace.** Creation requires create authority and permission
   to assign the supplied initial values. Establish the identity from the
   path and require the complete creation envelope. A new record has no
   previous state to inherit. The server assigns revision metadata.
2. **Authorise the replacement.** For an existing record, determine which
   properties the caller may replace through this PUT. Preserve omitted
   fields outside that scope, including hidden fields and method-controlled
   values. Omission of an optional field inside the scope removes it.
   Enforce removal permissions and required-field constraints.
3. **Check supplied values.** Permit unchanged, readable protected fields
   to round-trip. Reject conflicting identity or server metadata and
   unauthorised changes. Reject any explicit submission of inaccessible
   private fields, including `"_private": {}` and `"_private": null`,
   without comparing or exposing their previous values.
4. **Protect nested state.** An authorised private replacement must be
   explicit. Omission of the compartment preserves it even for an
   administrator. Clearing it requires authority over every removal.
   Replacing a parent, deleting a collection or moving a value cannot bypass
   restrictions on descendants. Refuse ambiguous destructive edits.
5. **Validate and commit.** Evaluate the complete proposed state, including
   retained fields, against server invariants and applicable schema and
   domain rules. The authorisation check and commit must be consistent
   with the same prior state. On failure commit nothing and invoke no
   update behaviour. On success return 201 for creation or 200 for
   replacement with the authorised projection.

### Worked public PUT

For the account above, suppose an editor may replace only the description.
The editor sends `PUT /objects/urn:example:account:123` with this body.

```json
{"description":"Primary operating account"}
```

The result has the new description and version 8. Balance, currency, status,
identity, semantic bindings and all private values survive. The ordinary
response omits `_private`. If the editor also submits a changed balance,
reject the entire request, including the description change. If an optional
second editable field had belonged to this replacement scope, omitting it
would remove it. Use PATCH to preserve other editable content.

**S6-13 · PATCH changes selected fields.** Use the exact ID of an existing
object in `PATCH /objects/{id}`. This draft selects
[JSON Patch](https://www.rfc-editor.org/rfc/rfc6902) with media type
`application/json-patch+json`, [JSON Pointer](https://www.rfc-editor.org/rfc/rfc6901)
paths and [HTTP PATCH](https://www.rfc-editor.org/rfc/rfc5789) atomicity.
Advertise the accepted format via `Accept-Patch` on OPTIONS for the resource.

```http
PATCH /objects/urn:example:note:1 HTTP/1.1
Host: localhost
Content-Type: application/json-patch+json

[
  {"op":"test","path":"/version","value":7},
  {"op":"replace","path":"/title","value":"Swifts at dusk"}
]
```

The example omits credentials and transport framing. A successful edit of
version 7 produces version 8. The note's body, links, hooks and policy survive
because the operation changes only the title. A stale test fails the
whole request.

| Operation | Requested effect | Required authority |
| --- | --- | --- |
| `add` | Add or assign a member or insert an array element | Write the affected destination |
| `remove` | Delete the selected value | Remove the affected value |
| `replace` | Change an existing value | Replace the affected value |
| `move` | Remove at `from` and add at `path` | Read and remove the source, write the destination |
| `copy` | Copy from `from` to `path` | Read the source and write the destination |
| `test` | Assert JSON equality without changing state | Read the tested value |

The property protections in S6-08 through S6-12 apply equally to PATCH.
A field that requires a business operation cannot be changed through
a generic patch. Apply the following rules to the complete operation array.

1. Establish request authority and resolve the exact target. PATCH cannot
   create a missing object. Evaluate permissions against the authority held
   before the request. A change cannot grant authority to a later operation
   in that request.
2. Apply operations in order to a working copy of the complete current state.
   Check decoded source and destination pointers and every affected subtree.
   Permit reads of `version` for tests. Reject direct modification of
   `@id`, `version` or `lastModified` and replacement of the root through PATCH.
3. Validate the final state against the same object constraints as PUT.
   Intermediate states remain invisible. A failure at any point leaves the
   original state, version and timestamp intact and triggers no update hook.
4. Commit the whole change atomically against the state on which tests were
   evaluated. A concurrent change cannot invalidate a successful precondition
   between evaluation and commit. Return 200 with the authorised projection.
   An empty or test-only patch leaves metadata unchanged and fires no hook.

### Proposed write responses

| Status | Meaning |
| --- | --- |
| 400 | Malformed request or invalid patch instruction |
| 401 / 403 | Required authentication absent or invalid / authenticated principal lacks authority |
| 404 | No accessible PATCH target under the applicable disclosure policy |
| 409 | Failed JSON Patch test, conflict with current state or occupied slug |
| 415 | Unsupported patch media type |
| 422 | Well-formed PATCH produces a state that fails validation |

The mapping is a proposed Morpheus choice. Preserve existing PUT validation
errors where compatible with the authorisation rules. A failed operation
must not disclose a protected field's value.

**S6-14 · Write metadata and activation.** The proposed revision counter
starts at 1. Each committed replacement or mutating patch advances it once
and assigns a modification time. A patch with a failed test advances nothing.
Every independent change to the same stored object, including saves by hooks,
background work and migrations, must participate in the same revision policy
before clients can rely on a version test across writers. A restored space
can start a new revision sequence. Clients must reread after cutover.

For a declared lifecycle capability, a successful mutating PATCH triggers
one `onUpdate` after commit, never one per operation. Separate saves by that
hook are separate revisions. A post-commit failure cannot undo the initial
save or external effects. A PATCH without a precondition gives no general
protection against two writers changing the same field.

## 6. Behaviour and activation

**S6-15 · Behavioural equivalence.** For each supported method, specify
its name, inputs, output, errors, state transitions and observable side
effects. The server must honour these conditions on the addressed subject.
Its implementation language, code placement and internal dispatch are free.
A method client need not know which runtime performed the work.

A method may perform a controlled transition that direct edits cannot.
Its execution authority must be established separately. Validate its
effects under the applicable server and domain rules. Internal writes,
hooks and migrations must not circumvent protected-field restrictions.

**S6-16 · Runtime bindings.** When a server explicitly supports Morpheus
hook source, apply the corresponding language and reference rules in
frozen §6. Shared definitions act on the original subject. Python mutation
alone does not request persistence. A JavaScript result containing
`updatedObject` requests a save under that binding. S6-14 governs committed
changes for this draft, superseding older raw-save metadata exceptions.
A server offering native methods alone has no obligation to accept source
in another language.

Apply the following rows only to capabilities the server declares.

| Trigger | Required selection or effect |
| --- | --- |
| Creation or replacement by PUT | Run `onCreate` or `onUpdate` after the save unless the PUT suppression header is exactly `1`. |
| Render | For JSON, serialise the public representation. Otherwise select the requested renderer, then `to_text`, then generic text. A selected renderer failure gives 500. |
| Event | Match subscriptions synchronously. Process returned updates and follow-up events according to frozen §7. Acceptance does not guarantee subscriber success. |
| Schedule | Invoke due `onTick` hooks when enabled. A returned Python update alone does not persist through the scheduler. |
| Pending work | Mark the task working before invoking `work`. The hook owns successful completion. Record failure as specified in frozen §7. |
| Migration apply | Invoke `onUpdate` after a successful target save. PUT suppression does not control this operation. |

**S6-17 · Declared environment.** Identify supported source languages,
helper bindings, provider dependencies and background settings. Turning
off background work disables scheduled and pending work processing.
Synchronous events remain active. Exact trigger parameters, failure
behaviour and runtime semantics are incorporated in §10.

## 7. Collection changes and transfer

**S6-18 · Migration plans (when supported).** Preview must persist a plan while leaving
targets unchanged. Apply must validate the plan state and hash before
processing targets. Preserve the refusal order in frozen §8.2. Report
target version conflicts per item in a successful HTTP response. Distinguish
these from a plan-level 409. Undo operates on the most recent apply results
and refuses to overwrite a subsequently changed version. Operations across
several targets can finish partially.

**S6-19 · Transfer by agreement.** A server need not accept every source
object, bundle or execution language. A migration plan should identify
unsupported features and how each affected object will be handled. If the
destination claims behavioural continuity, verify the promised effects on
the destination. Preserving source text alone is insufficient.

Only servers claiming the `morpheus-backup/1` binding must implement its
bundle and digest rules in frozen §11. An importer for that binding uses
exact IDs and suppresses PUT lifecycle hooks. Copy media separately and
reconcile activation before cutover. A successful transfer does not imply
native storage compatibility.

## 8. Storage independence

**S6-20 · Observable persistence.** An acknowledged state change must be
available to subsequent authorised reads and survive an ordinary restart
of the same persistent space, subject to later authorised changes.
The client must never observe a partially applied PATCH. State any stronger
durability guarantees and the conditions under which they hold.

No backend, physical layout, file naming scheme, collection name, encoding
of stored records or native file interchange is prescribed. A graph store,
SQL database or flat files are equally permissible. Canonical serialisation
remains binding only where a declared external protocol uses it, such as
a migration hash or exchange digest.

## 9. Extensions and identifiers

**S6-21 · Existing identifiers.** Treat legacy context strings, generated
migration IDs and persisted references as data. Existing IDs must round-trip
without a branding rewrite. An identifier migration requires its own mapping,
alias and rollback decision. This draft registers no new namespace.

**S6-22 · External services.** An instrument history route retrieves provider
data. It does not expose historical object versions. Report provider and
runtime compatibility separately when those integrations are exercised.
No claim of live provider equivalence follows from a stubbed test.

## 10. Relationship to SPEC-5

The [frozen baseline](references/SPEC-5.md) supplies the detailed wire rules
below. Apply S6-01 through S6-22 first. Within a claimed capability, use the
specific operation rule before the general description. No incorporation
can impose native storage, a universal runtime or unconditional migration.
An excluded defect is never required.

| Frozen clauses | Applicability in this draft |
| --- | --- |
| §0 and §13.1 | Retain observable-result conventions, exclusions and compatible precedence rules. S6-03 governs disagreements. |
| §§1–2 | Retain the base schema, resolution and slug rules. Configuration keys and backend descriptions are reference implementation details. |
| §3 | Apply only to the matching authentication profile. S6-08 and S6-09 govern authority across all profiles. |
| §4 | Retain core collection and single-object wire formats as qualified by §§4–5 above. Public namespace, login and other optional routes apply when declared. S6-12 supersedes the earlier unqualified replacement and path-ID overwrite rules. PATCH is new. |
| §§5–7 | Apply renderer, method, runtime, helper and activation clauses to their declared capabilities only. S6-14 governs revision effects. |
| §§8–12 | Apply the corresponding declared migration, media, history, bundle, mount or metrics protocol only. Local paths and internal helpers impose no requirements. |

For a claim of full compatibility with an existing SPEC-5 client, also test
the client's actual operations against the legacy profile. In particular,
a partial editor relying on PUT needs migration. The existing suite cannot
establish SPEC-6 conformance. See [the acceptance cases](DECISIONS.md#acceptance-cases)
and [historical evidence](TRACEABILITY.md#baseline-evidence).
