# Morpheus specification review

**16 December 2026 · Decisions recorded** · [SPEC-6 draft 2](SPEC-6-DRAFT.md) · [Current contract](SPEC.md) · [Evidence](RECONSTRUCTION.md)

## Decisions

| ID | Agreed direction | Effect on the draft |
| --- | --- | --- |
| D1 | PUT supplies the full object. PATCH changes a subset. | S6-12–14 replace draft 1's omission exception. An ordinary editor uses PATCH to change its fields. |
| D2 | The approved specification is authoritative. | S6-03 requires adjudication of discrepancies. A test failure alone cannot redefine an obligation. |
| D3 | Backend storage is outside conformance. | S6-20 covers observable persistence. Graph databases, SQL and flat files are all eligible. |
| D4 | Privileged operations require authorisation. | S6-08–09 define outcomes. Credentials and identity technology belong to the agreed profile. |
| D5 | Compatibility follows the API, object structure and observable behaviour for the capabilities claimed. | S6-04 and S6-15–22 separate server support, individual object requirements and migration choices. |

The decisions settle the direction. JSON Patch as the specific encoding,
permission granularity, response codes, revision mechanics and the capability
declaration format remain draft design choices. The current Python server
continues to implement its existing write path.

## Why D1 changes the earlier proposal

An editor sees a title and body. A map also uses coordinates and the note
has a private hook. The original proposal preserved only the hidden section
on PUT. It still allowed an editor to erase the coordinates.

| Request | Expected outcome under draft 2 |
| --- | --- |
| Authorised PATCH replacing only the title | The body, coordinates and hook survive. |
| Partial editor sends its public representation as PUT | Refuse the replacement without changing the note. |
| Fully authorised PUT omits optional coordinates and the hook | Remove both if policy allows removal. Otherwise refuse the request. |
| PATCH fails on a later operation | Commit none of the operations. Preserve metadata and run no update hook. |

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

1. Inventory clients that write public projections, including Fieldbook.
   Keep current PUT behaviour while those clients depend on it.
2. Implement and advertise atomic PATCH. Establish separate authority for
   field edits and complete replacement. Coordinate revision checks with
   hook, migration and background writes.
3. Move partial editors to PATCH. Confirm that omitted public and private
   fields survive. Never retry a failed PATCH as an automatic replacement PUT.
4. Introduce full PUT under an explicitly selected version or coordinated
   cutover. Reject partial writers before removing the old omission exception.
   Keep the previous client and server combination available for rollback.
5. Exercise the acceptance cases, record the results and publish the approved
   text with a dated change register entry. Keep historical results tied
   to the profile under which they were obtained.

## Acceptance cases

These are proposed checks for draft 2. No passing SPEC-6 result is claimed.

| ID | Fixture and operation | Required observation |
| --- | --- | --- |
| A01 | Edit a title by PATCH on a note with coordinates and a hook | Read back all untouched fields and invoke the retained behaviour. |
| A02 | PUT the same public projection as a partial editor | Refusal and unchanged full object. |
| A03 | Authorised full PUT omits removable optional public and private fields | Both disappear. Required envelope and server metadata remain valid. |
| A04 | Patch two fields, with a failing test after the first change | No partial state, revision change or lifecycle invocation. |
| A05 | Two writes test the same version and change the same field | At most one succeeds at that version. Repeat with an intervening hook save. |
| A06 | Test, copy or move a field outside the caller's authority | Refusal without leaking or modifying protected content. |
| A07 | Patch creates a state rejected by the type schema | Refusal leaves prior state intact. |
| A08 | Test an event-capable server with a static note and a subscribing entity | The static note requires no subscription. The subscriber receives the promised event. |
| A09 | Run equivalent methods in two runtimes with controlled input | Compare outputs, errors, persisted state and event effects. Ignore native storage. |
| A10 | Destination cannot execute the incoming source language | Record the migration outcome separately from server conformance. |

## Other findings

| ID | Finding | Action and evidence |
| --- | --- | --- |
| F1 · Header spelling | CH-004 called for case and precedence tests. The ordinary HTTP adapter can normalise header spelling before transmission. | Added three spelling cases and a conflicting-credential case using a case-preserving HTTP client in remote mode. All four passed in both profiles. |
| F2 · Refused replacement | A refusal status alone says little about stored state. | Added a rejected Python module replacement check that rereads the full prior object. Added a public omission check as the control for D1. |
| F3 · Test profile | §13 describes a provisional profile and historical inputs. Its sample key differs from the current fixture key. | Use [Conformance](CONFORMANCE.md) for reproduction. Declare the actual key convention and fixture profile. Preserve historical results as separate evidence. |
| F4 · Coverage | The HTTP-mode result includes a local storage check. A local run of this Python code cannot prove another server is compatible. | Report local, HTTP-mode and candidate results separately. Next run the portable cases against an independently built target. |
| F5 · Evidence inventory | The earlier text refers to an uncertainty register, captures and historical evidence files absent from the uploaded checkout. | Preserve those references in the archive. Do not claim that the historical evidence was recovered. Track duplicate header handling and incomplete exchange captures as unresolved. |
| F6 · Legacy identifiers | Generated migration IDs and media contexts still contain legacy identifiers. Changing prose cannot migrate persisted data. | Apply S6-21. Decide a new namespace separately and test round trips with old IDs before any migration. |
| F7 · Recovery | §11 allows compatible growth and reports extras separately. A verified bundle can still differ from an exact checkpoint. | Keep the baseline verifier. Use the stronger [operations check](OPERATIONS.md) for exact restores. |
| F8 · Document authority | The current README and guides describe SPEC-5. Publishing the draft as a second active contract would create competing rules. | Keep a single active SPEC.md. Switch the cross-references as one release change after approval. |

