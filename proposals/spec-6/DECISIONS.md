# Morpheus specification review

**17 December 2026 · Decisions recorded** · [SPEC-6 draft 3](SPEC.md) · [Current contract](references/SPEC-5.md) · [Evidence](TRACEABILITY.md#baseline-evidence)

## Decisions

| ID | Agreed direction | Effect on the draft |
| --- | --- | --- |
| D1 | PUT replaces authorised mutable content. PATCH changes selected properties. | S6-08–14 protect all fields outside the operation’s scope. Public PUT requires no private access. |
| D2 | The approved specification is authoritative. | S6-03 requires adjudication of discrepancies. A test failure alone cannot redefine an obligation. |
| D3 | Backend storage is outside conformance. | S6-20 covers observable persistence. Graph databases, SQL and flat files are all eligible. |
| D4 | Privileged operations require authorisation. | S6-08–09 define outcomes. Credentials and identity technology belong to the agreed profile. |
| D5 | Compatibility follows the API, object structure and observable behaviour for the capabilities claimed. | S6-04 and S6-15–22 separate server support, individual object requirements and migration choices. |

The decisions settle the direction. JSON Patch as the specific encoding,
permission granularity, response codes, revision mechanics and the capability
declaration format remain draft design choices. The current Python server
continues to implement its existing write path.

## D1 clarification · 17 December

Draft 2 required complete control of the object for PUT. That restriction
has been withdrawn. Content replacement and private administration are
separate permissions. The same field may be readable, writable only by a
specific principal and changeable only through a defined business operation.

For a note whose title and body are editable, replacing the title alone
by PUT can remove the optional body. A PATCH of the title retains the body.
Both must preserve the note's ID and any protected or inaccessible fields.
A readable coordinate survives a PUT if outside the caller's replacement
scope. An editable coordinate inside the scope can be lost by omission.

The private compartment may carry confidential domain values as well as
permissions, hooks and schedules. The specification defines the outcomes
of enforcement. Classes, ontologies and APIs can supply richer domain rules
without requiring a universal property-policy syntax.

## Compatibility in practice

A notes server may support subscriptions while a particular static note
uses none. Test subscription support with an applicable entity. A second
server can host that static note without supporting subscriptions if the
note and its clients have no such requirement.

An instrument that promises a refresh method and a threshold event requires
both outcomes. Atlas may supply them in Rust. If Atlas cannot execute the
source object's Python hook, migrate that behaviour separately, arrange an
equivalent implementation, or keep the object on the source server.
The inability to import arbitrary Python code limits that transfer. It does
not invalidate unrelated compatibility claims.

## Transition plan

1. Inventory each client's reads and writes. Identify its replacement scope,
   protected properties and method-controlled transitions.
2. Implement access checks against the existing state. Preserve hidden
   properties on omission and validate the combined result. Review direct
   storage, hook and migration paths for the same invariants.
3. Implement and advertise atomic PATCH. Move single-field editors to
   PATCH where appropriate. Retain PUT for clients replacing their authorised
   content. Do not retry failed PATCH requests automatically as PUT.
4. Exercise the cases below with separate principals and independent reads
   of stored state. Test rollback before switching client and server profiles.
5. Record results and publish the approved text through the change register.
   Historical results remain attached to their original profile.

## Acceptance cases

These are proposed checks for draft 3. No passing SPEC-6 result is claimed.

| ID | Fixture and operation | Required observation |
| --- | --- | --- |
| A01 | Edit a title by PATCH on a note with coordinates and a hook | Read back all untouched fields and invoke the retained behaviour. |
| A02 | Public editor submits replacement content without private access | Accept. Preserve all private and protected public fields. Omit private data from the response. |
| A03 | Public PUT omits an optional editable field inside the replacement scope | Remove that field alone. Retain protected fields and advance the revision. |
| A04 | Patch two fields, with a failing test after the first change | No partial state, revision change or lifecycle invocation. |
| A05 | Two writes test the same version and change the same field | At most one succeeds at that version. Repeat with an intervening hook save. |
| A06 | Test, copy or move a field outside the caller's authority | Refusal without leaking or modifying protected content. |
| A07 | Patch creates a state rejected by the type schema | Refusal leaves prior state intact. |
| A08 | Test an event-capable server with a static note and a subscribing entity | The static note requires no subscription. The subscriber receives the promised event. |
| A09 | Run equivalent methods in two runtimes with controlled input | Compare outputs, errors, persisted state and event effects. Ignore native storage. |
| A10 | Destination cannot execute the incoming source language | Record the migration outcome separately from server conformance. |
| A11 | Editor without private access explicitly supplies private values, an empty object or null | Reject each request atomically. No clearing, disclosure or partial update. |
| A12 | Submit conflicting identity, version or creation metadata | Reject each change. An unchanged readable echo is acceptable. |
| A13 | Change a permitted description and forbidden balance together | Refuse the entire write and leave the prior revision intact. |
| A14 | A principal authorised to post tries to edit the balance directly or grant itself policy rights | Reject both. Accept a valid posting only through the specified method. |
| A15 | Replace a parent that includes protected descendants | No protected child disappears. Reject an unauthorised explicit removal. |
| A16 | A private administrator omits the compartment, then explicitly clears it with full removal authority | Preserve it on omission. Permit explicit clearing only if domain rules allow it. |
| A17 | A permitted change would violate a domain invariant | Reject the complete write, even though the actor is authorised. |

## Other findings

| ID | Finding | Action and evidence |
| --- | --- | --- |
| F1 · Header spelling | CH-004 called for case and precedence tests. The ordinary HTTP adapter can normalise header spelling before transmission. | Added three spelling cases and a conflicting-credential case using a case-preserving HTTP client in remote mode. All four passed in both profiles. |
| F2 · Refused replacement | A refusal status alone says little about stored state. | Added a rejected Python module replacement check that rereads the full prior object. Added a public omission check as the control for D1. |
| F3 · Test profile | §13 describes a provisional profile and historical inputs. Its sample key differs from the current fixture key. | Use the release conformance guide for reproduction. Declare the actual key convention and fixture profile. Preserve historical results as separate evidence. |
| F4 · Coverage | The HTTP-mode result includes a local storage check. A local run of this Python code cannot prove another server is compatible. | Report local, HTTP-mode and candidate results separately. Next run the portable cases against an independently built target. |
| F5 · Evidence inventory | The earlier text refers to an uncertainty register, captures and historical evidence files absent from the uploaded checkout. | Preserve those references in the archive. Do not claim that the historical evidence was recovered. Track duplicate header handling and incomplete exchange captures as unresolved. |
| F6 · Legacy identifiers | Generated migration IDs and media contexts still contain legacy identifiers. Changing prose cannot migrate persisted data. | Apply S6-21. Decide a new namespace separately and test round trips with old IDs before any migration. |
| F7 · Recovery | §11 allows compatible growth and reports extras separately. A verified bundle can still differ from an exact checkpoint. | Keep the baseline verifier. Use the stronger [restore rehearsal](MIGRATION.md#rollback) for exact restores. |
| F8 · Document authority | The current README and guides describe SPEC-5. Publishing the draft as a second active contract would create competing rules. | Keep a single active SPEC.md. Switch the cross-references as one release change after approval. |
