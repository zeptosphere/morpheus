# SPEC-6 verification map

17 December 2026 · [Contract](SPEC.md) · [Acceptance cases](DECISIONS.md#acceptance-cases)

Each row covers a clause group. A case number identifies a proposed scenario. A test name identifies a related baseline check under `morpheus/tests/`. Partial means that a related assertion exists. Planned means a scenario exists without a mapped executable check. Missing means neither has been identified. Verified requires complete evidence on a named candidate. No row is verified for SPEC-6.

| Clause | Cases | Baseline example | Coverage | Remaining check |
| --- | --- | --- | --- | --- |
| S6-01 Compatibility claim | — | — | Missing | Review the declared revision, profile and exclusions. |
| S6-02 Interpretation | — | — | Missing | Check that claim wording respects mandatory and optional clauses. |
| S6-03 Disagreements | — | — | Missing | Record a deliberate suite conflict and verify adjudication against the text. |
| S6-04 Core and declared capabilities | A08 A09 A10 | `test_smoke.py::test_event_runs_on_event_hook` | Partial | Compare a static entity and subscriber on the same server. |
| S6-05 Stored representation | A07 | `test_smoke.py::test_invalid_object_is_rejected` | Partial | Reject an invalid final representation after merging retained data. |
| S6-06 Resolution | — | `test_space.py::test_an_old_id_keeps_working_through_an_alias` | Partial | Exercise exact ID and alias collisions across operations. |
| S6-07 Relationships | — | — | Missing | Delete a target and inspect surviving references. |
| S6-08 Three independent decisions | A06 A13 A14 A17 | `test_space.py::test_access_rule_denies_a_write_by_the_wrong_identity` | Partial | Separate permission to read, write and invoke. |
| S6-09 Privileged information | A02 A11 A14 A16 | `test_private_put.py::test_omission_preserves_private_behaviour` | Partial | Exercise private data with distinct principals. |
| S6-10 Projection | A02 A11 | `test_smoke.py::test_collection_shape_and_private_stripping` | Partial | Compare single, collection and privileged reads. |
| S6-11 Exposure | A06 A11 | — | Planned | Check errors, exports and hook outputs for protected data. |
| S6-12 PUT replaces authorised content | A02 A03 A11 A12 A13 A14 A15 A16 A17 | `test_spec5_contract.py::test_replacement_drops_omitted_public_fields` | Partial | Check the detailed replacement cases below. |
| S6-13 PATCH changes selected fields | A01 A04 A05 A06 A07 A13 A15 A17 | — | Planned | Test ordered operations, source permissions and atomic failure. |
| S6-14 Write metadata and activation | A03 A04 A05 | `test_smoke.py::test_create_then_update_versions` | Partial | Race hook saves against version tests and count activations. |
| S6-15 Behavioural equivalence | A08 A09 | `test_smoke.py::test_python_hook_returns_result` | Partial | Compare method results and effects across implementations. |
| S6-16 Runtime bindings | A09 | `test_smoke.py::test_javascript_hook_returns_result` | Partial | Verify the declared save semantics in each binding. |
| S6-17 Declared environment | A09 A10 | — | Planned | Compare runtime declarations with actual execution. |
| S6-18 Migration plans (when supported) | — | `test_space.py::test_apply_reports_a_conflict_for_an_object_edited_after_preview` | Partial | Exercise plan reuse, conflict precedence and undo limits. |
| S6-19 Transfer by agreement | A10 | — | Planned | Separate refusal of a transfer from compatibility. |
| S6-20 Observable persistence | — | `test_space.py::test_backup_round_trip_into_an_empty_instance` | Partial | Restart after acknowledgement and compare observable state. |
| S6-21 Existing identifiers | — | `test_space.py::test_migration_preserves_ids_links_and_history` | Partial | Round-trip legacy contexts, media and migration IDs. |
| S6-22 External services | — | `test_space.py::test_history_asks_the_source_and_caches` | Partial | Separate stubbed responses from live provider evidence. |

## PUT detail

The decimal identifiers below are proposed verification labels within S6-12. Its property table and replacement procedure remain authoritative for this draft.

| Label | Cases | Baseline example | Coverage | Obligation |
| --- | --- | --- | --- | --- |
| S6-12.1 | A02 A13 | `test_spec5_contract.py::test_replacement_drops_omitted_public_fields` | Partial | Replace authorised mutable content |
| S6-12.2 | A02 A16 | `test_private_put.py::test_omission_preserves_private_behaviour` | Partial | Preserve omitted private state |
| S6-12.3 | A03 | `test_spec5_contract.py::test_replacement_drops_omitted_public_fields` | Partial | Remove omitted optional editable fields |
| S6-12.4 | A12 | — | Planned | Reject conflicting identity |
| S6-12.5 | A12 | `test_smoke.py::test_create_then_update_versions` | Partial | Keep version metadata server-controlled |
| S6-12.6 | A11 A13 A15 | — | Planned | Reject unauthorised changes atomically |

## Baseline evidence

The SPEC-5 launch bundle includes 75 regular checks plus three private PUT regression cases. All 78 passed locally on the bundled implementation. During the earlier comparison, removing the private carry-forward rule left all 75 regular checks passing. The separate omission check failed on the changed copy. It now runs in `test_private_put.py` in the launch bundle.

That check uses a development credential. It proves preservation for its fixture. It does not show what an unprivileged user can clear. The explicit empty-section case in that file records the current replacement behaviour. Recheck it separately with an editor and an administrator under A11 and A16.

## Maintaining the map

Before approval, split compound clauses into stable assertion IDs and map inherited SPEC-5 obligations for each claimed capability. Retain retired IDs. Annotate each portable test with its IDs and report unmapped clauses and tests in both directions. Review interpretive rules by recorded inspection.

For each run, record the server revision, profile, principal, initial state, operation, expected and observed outcome, effects, and reason for each skip. Cover both acceptance and refusal. On a disposable copy, deliberately remove a critical check and confirm that the relevant test fails. Start with private preservation, identity protection and atomic PATCH rollback. Record surviving mutations as gaps. Keep local implementation checks separate from portable HTTP results.
