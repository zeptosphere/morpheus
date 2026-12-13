# Evidence — what the suite actually asserts

One row per test in the conforming suite: the test, the section of `SPEC.md` it holds the server
to, and a note where the mapping is a suggestion rather than a reading of the test.

The 31 mapped rows were seeded from the clause register that was tried on 8 December 2026 and
retired the same day; the register is archived, the mapping is content and survives it. This is
the capability worth keeping from that experiment: it answers *which statements have no test*,
which is the question that found the two defects at CH-004.

Maintained by hand and checked when a section is reviewed — not generated from a parallel
structure.

| test | section | note |
|---|---|---|
| `test_a_duplicate_slug_is_refused` | §2 |  |
| `test_a_forged_cookie_is_refused` | §3 |  |
| `test_a_key_still_works_without_a_session` | §3 |  |
| `test_a_malformed_slug_is_refused` | §2 |  |
| `test_a_renamed_slug_keeps_resolving_through_a_slug_alias` | §2 |  |
| `test_a_slug_alias_cannot_be_claimed_by_another_object` | §2 |  |
| `test_a_static_app_is_mounted_under_its_prefix` | §12 (suggested) | unmapped |
| `test_access_rule_allows_one_identity_and_denies_another` | §3 |  |
| `test_access_rule_denies_a_write_by_the_wrong_identity` | §3 |  |
| `test_access_rule_hides_the_object_from_the_collection` | §3 |  |
| `test_an_anonymous_browser_is_sent_to_the_login_page` | §3 |  |
| `test_an_anonymous_script_gets_401_with_a_pointer_to_the_login` | §3 |  |
| `test_an_expired_cookie_is_refused` | — to map | unmapped |
| `test_an_object_can_be_read_by_its_slug_path` | §2 |  |
| `test_an_object_may_be_saved_again_with_its_own_slug` | §2 |  |
| `test_an_object_without_a_symbol_has_no_history` | §10 (suggested) | unmapped |
| `test_an_old_id_keeps_working_through_an_alias` | §2 |  |
| `test_an_unknown_representation_falls_back_to_to_text` | — to map | unmapped |
| `test_apply_is_refused_a_second_time` | §8 (suggested) | unmapped |
| `test_apply_reports_a_conflict_for_an_object_edited_after_preview` | §8 (suggested) | unmapped |
| `test_apply_reports_a_no_op_as_skipped_not_failed` | §8 (suggested) | unmapped |
| `test_apply_updates_only_the_selected_objects` | §8 (suggested) | unmapped |
| `test_as_json_returns_the_object_itself` | §2 |  |
| `test_backup_round_trip_into_an_empty_instance` | §2 |  |
| `test_broken_hook_reference_fails_when_called` | §6 (suggested) | unmapped |
| `test_collection_shape_and_private_stripping` | §2 |  |
| `test_create_then_update_versions` | §2 |  |
| `test_dev_key_accepted_as_bearer` | §3 |  |
| `test_event_hook_can_trigger_a_follow_up_event` | §6 (suggested) | unmapped |
| `test_event_runs_on_event_hook` | §6 (suggested) | unmapped |
| `test_events_requires_key` | §3 |  |
| `test_full_view_requires_a_credential` | §3 |  |
| `test_health_stays_open_so_a_supervisor_can_see_the_server` | §3 |  |
| `test_history_asks_the_source_and_caches` | §10 (suggested) | unmapped |
| `test_history_refuses_an_unknown_range` | §10 (suggested) | unmapped |
| `test_hook_by_reference_runs_the_shared_code` | §6 (suggested) | unmapped |
| `test_hook_reference_without_a_hook_name_uses_the_same_name` | §6 (suggested) | unmapped |
| `test_index_and_health` | — to map | unmapped |
| `test_invalid_object_is_rejected` | §2 |  |
| `test_javascript_hook_returns_result` | §6 (suggested) | unmapped |
| `test_logout_clears_the_cookie` | §3 |  |
| `test_migration_preserves_ids_links_and_history` | §8 (suggested) | unmapped |
| `test_missing_hook_is_a_client_error` | §6 (suggested) | unmapped |
| `test_objects_can_be_listed_by_tag` | §4 (suggested) | unmapped |
| `test_preview_rejects_a_change_to_a_protected_path` | §8 (suggested) | unmapped |
| `test_preview_reports_the_objects_and_writes_nothing` | §8 (suggested) | unmapped |
| `test_public_prefix_boundary` | §4 (suggested) | unmapped |
| `test_python_hook_returns_result` | §2 |  |
| `test_python_hook_that_does_not_compile_is_refused` | §6 (suggested) | unmapped |
| `test_python_hook_without_run_is_refused` | §6 (suggested) | unmapped |
| `test_render_and_hooks_accept_a_slug_path` | §6 (suggested) | unmapped |
| `test_render_falls_back_to_a_default_text` | §5 (suggested) | unmapped |
| `test_render_honours_the_access_rule` | §3 |  |
| `test_render_runs_the_to_text_hook_when_the_object_has_one` | §6 (suggested) | unmapped |
| `test_render_uses_the_fragment_to_pick_a_representation` | §5 (suggested) | unmapped |
| `test_restore_carries_the_access_rule` | §11 (suggested) | unmapped |
| `test_restore_keeps_history_links_schedule_and_rules` | §7 (suggested) | unmapped |
| `test_runaway_cascade_is_stopped` | — to map | unmapped |
| `test_scheduler_survives_an_object_with_schedule_but_no_hook` | §6 (suggested) | unmapped |
| `test_the_cookie_survives_a_second_request_and_authorises_a_write` | — to map | unmapped |
| `test_the_login_page_itself_is_open` | §3 |  |
| `test_the_right_password_sets_a_cookie_that_opens_the_space` | §3 |  |
| `test_the_wrong_password_is_refused_and_sets_no_cookie` | §3 |  |
| `test_tick_fires_on_schedule` | §7 (suggested) | unmapped |
| `test_undo_refuses_an_object_that_moved_since_the_migration` | §8 (suggested) | unmapped |
| `test_undo_restores_the_previous_values` | §8 (suggested) | unmapped |
| `test_write_requires_key` | §3 |  |
| `test_wrong_bearer_is_rejected` | §3 |  |

## Reading it

- A row marked *suggested* has not been checked against the test body yet; treat it as a prompt.
- A behaviour in `SPEC.md` with no row here is **unverified**, however clearly it states it.
- Two such behaviours are recorded as CH-004 in the change register.
