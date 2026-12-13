# Clauses

## Section 2

| clause | kind | status | tests | text |
|---|---|---|---|---|
| `SC-2-01` | contract | current | `test_invalid_object_is_rejected` | A PUT validates the object against the base schema and then, when it exists, against <sche |
| `SC-2-02` | contract | current | — | With strict_schemas true a missing schema path or type schema fails the write; with it fal |
| `SC-2-03` | contract | current | — | Reads are not validated. Access control and projection are applied as usual, and a record  |
| `SC-2-04` | contract | current | — | The server performs no JSON-LD expansion, no relationship or referential check, and no cla |
| `SC-2-05` | contract | current | `test_a_malformed_slug_is_refused` | slug is optional and may be null. An empty string is invalid and is refused 400 on PUT. |
| `SC-2-06` | contract | current | `test_create_then_update_versions` | @id need only be a string to the validator; a PUT assigns it from the path, overwriting wh |
| `SC-2-07` | contract | current | `test_collection_shape_and_private_stripping`, `test_as_json_returns_the_object_itself` | The public projection removes exactly the top-level _private property; nested keys are lef |
| `SC-2-08` | contract | current | `test_python_hook_returns_result` | The storage operations a hook is given — save, load, delete — perform no validation, run n |
| `SC-2-09` | contract | current | `test_backup_round_trip_into_an_empty_instance` | File storage keeps one JSON document per object under <storage_path>/objects, named by the |
| `SC-2-10` | incidental | current | — | The reference writes a sibling .json.tmp and replaces the target. |
| `SC-2-11` | incidental | current | — | The reference lists by reading every *.json; an unreadable file is logged and skipped, whi |
| `SC-2-12` | incidental | current | — | The reference exposes storage primitives lower than HTTP: load an exact id or return None, |
| `SC-2-13` | contract | current | — | Mongo storage keeps objects in database mongo_db, collection objects, identified by @id, a |
| `SC-2-14` | contract | current | — | There is no locking, no uniqueness transaction, no tombstone, no revision-history file, an |
| `SC-2-15` | contract | current | — | No cross-object transaction and no concurrent read-modify-write consistency are promised;  |
| `SC-2-16` | contract | current | — | An empty reference does not resolve. |
| `SC-2-17` | contract | current | `test_an_object_can_be_read_by_its_slug_path`, `test_an_old_id_keeps_working_through_an_alias` | A reference containing a colon resolves by exact @id first, then by membership in some obj |
| `SC-2-18` | contract | current | — | PUT, DELETE and the storage operations available to hooks address exact ids and never reso |
| `SC-2-19` | contract | current | `test_a_malformed_slug_is_refused`, `test_an_object_may_be_saved_again_with_its_own_slug` | A slug is checked only on PUT, against ^[a-z0-9](?:[a-z0-9_-]*[a-z0-9])?(?:/[a-z0-9](?:[a- |
| `SC-2-20` | contract | current | `test_a_duplicate_slug_is_refused`, `test_a_slug_alias_cannot_be_claimed_by_another_object` | A proposed live slug may not equal another object's live slug or any of its slug aliases;  |
| `SC-2-21` | contract | current | `test_a_renamed_slug_keeps_resolving_through_a_slug_alias` | Renaming does not create an alias: aliases are supplied by the caller, and they are not th |
| `SC-2-22` | uncertainty | current | — | When several objects match within one resolution phase the choice is unspecified and no st |
| `SC-2-23` | contract | current | — | Deleting an object frees its names: a later lookup answers 404 unless another object resol |
| `SC-2-24` | incidental | current | — | The reference queries Mongo with native filters, writes with replace_one upsert, deletes w |
| `SC-2-25` | contract | current | — | Saving an object replaces it whole and requires @id; the file backend answers a bad reques |
| `SC-2-26` | contract | current | — | The atomic-publication guarantee holds assuming a successful replacement and no competing  |

Contract clauses with no test:

- `SC-2-02` — With strict_schemas true a missing schema path or type schema fails the write; with it false the write falls b
- `SC-2-03` — Reads are not validated. Access control and projection are applied as usual, and a record written by a raw hoo
- `SC-2-04` — The server performs no JSON-LD expansion, no relationship or referential check, and no class inheritance.
- `SC-2-13` — Mongo storage keeps objects in database mongo_db, collection objects, identified by @id, and the API omits Mon
- `SC-2-14` — There is no locking, no uniqueness transaction, no tombstone, no revision-history file, and no stored revision
- `SC-2-15` — No cross-object transaction and no concurrent read-modify-write consistency are promised; a stronger implement
- `SC-2-16` — An empty reference does not resolve.
- `SC-2-18` — PUT, DELETE and the storage operations available to hooks address exact ids and never resolve an alias.
- `SC-2-23` — Deleting an object frees its names: a later lookup answers 404 unless another object resolves.
- `SC-2-25` — Saving an object replaces it whole and requires @id; the file backend answers a bad request when it is missing
- `SC-2-26` — The atomic-publication guarantee holds assuming a successful replacement and no competing writer corrupting th

## Section 3

| clause | kind | status | tests | text |
|---|---|---|---|---|
| `SC-3-01` | contract | current | — | HTTP field names are matched case-insensitively, so X-API-Key, X-Api-Key and x-api-key are |
| `SC-3-02` | contract | current | — | A nonempty X-API-Key takes precedence over Authorization, even when the key is invalid. |
| `SC-3-03` | contract | current | `test_wrong_bearer_is_rejected`, `test_write_requires_key` | In dev mode the credential must equal the configured dev_api_key exactly; an invalid crede |
| `SC-3-04` | contract | current | `test_dev_key_accepted_as_bearer` | The Authorization header carries the exact case-sensitive prefix `Bearer ` followed by the |
| `SC-3-05` | contract | current | — | In Auth0 mode the bearer is an RS256 JWT for the configured issuer and audience, verified  |
| `SC-3-06` | exclusion | current | — | Verified Auth0 claims are not forwarded to ACL evaluation by the reference; binding the ac |
| `SC-3-07` | contract | current | — | The password gate is enabled when auth_password is nonempty after stripping. |
| `SC-3-08` | contract | current | `test_the_login_page_itself_is_open`, `test_health_stays_open_so_a_supervisor_can_see_the_server`, `test_an_anonymous_browser_is_sent_to_the_login_page` | With the gate enabled, every in-scope request needs a valid owner cookie or credential, ex |
| `SC-3-09` | contract | current | `test_an_anonymous_browser_is_sent_to_the_login_page`, `test_an_anonymous_script_gets_401_with_a_pointer_to_the_login` | An unauthenticated GET whose Accept header accepts HTML is redirected 302 to /login?next=< |
| `SC-3-10` | contract | current | `test_write_requires_key`, `test_events_requires_key` | PUT and DELETE of objects, POST of hooks, events and migrations always require a credentia |
| `SC-3-11` | contract | current | `test_full_view_requires_a_credential` | The full object view (full=1) requires the write credential and answers 401 "full view req |
| `SC-3-12` | contract | current | `test_the_login_page_itself_is_open` | GET /login returns an HTML password form; with the gate disabled it redirects to /notes/,  |
| `SC-3-13` | contract | current | `test_the_wrong_password_is_refused_and_sets_no_cookie`, `test_the_right_password_sets_a_cookie_that_opens_the_space` | A wrong password answers 200 with HTML containing `That is not the password.`. The supplie |
| `SC-3-14` | contract | current | `test_the_right_password_sets_a_cookie_that_opens_the_space` | The cookie is named morpheus_session, is HttpOnly and SameSite=Lax, is Secure when the req |
| `SC-3-15` | contract | current | `test_a_forged_cookie_is_refused` | The token is owner:EXPIRY.SIGNATURE — expiry in epoch seconds — signed with HMAC-SHA256 ov |
| `SC-3-16` | contract | current | — | The signing secret is the configured session_secret, or the bytes of <storage_path>/.sessi |
| `SC-3-17` | exclusion | current | — | The reference derives a secret from the clock when none is configured; that derivation is  |
| `SC-3-18` | contract | current | `test_logout_clears_the_cookie` | GET /logout deletes the cookie and redirects to /login. Changing the password does not inv |
| `SC-3-19` | exclusion | current | — | Protocol-relative redirect targets may be refused by an implementation. |
| `SC-3-20` | contract | current | `test_access_rule_allows_one_identity_and_denies_another` | An object's access list is _private.acl with read and write arrays of actor names. A missi |
| `SC-3-21` | contract | current | `test_access_rule_allows_one_identity_and_denies_another`, `test_access_rule_denies_a_write_by_the_wrong_identity` | The actor is the stripped X-Actor header, or absent. A restricted operation with no actor  |
| `SC-3-22` | contract | current | `test_access_rule_hides_the_object_from_the_collection`, `test_render_honours_the_access_rule` | The read list is applied to the collection, to GET and to render; the write list to PUT an |
| `SC-3-23` | exclusion | current | — | X-Actor is an assertion by the caller, not proof of identity: a client with access can ass |
| `SC-3-24` | exclusion | current | — | The reference bypasses the read list for the full view and for the public, history and hoo |
| `SC-3-25` | contract | current | `test_a_key_still_works_without_a_session` | A valid owner session admits the request even when the request also carries an invalid API |
| `SC-3-26` | contract | current | — | An API key is a credential, not an identity: it does not supply the actor that a restricte |
| `SC-3-27` | uncertainty | current | — | The treatment of duplicate credential fields — an X-API-Key sent twice, or differing in ca |
| `SC-3-28` | contract | current | — | With the password gate disabled, reads are generally open. |
| `SC-3-29` | contract | current | — | A client may supply the next parameter to choose its own destination after login; /notes/  |
| `SC-3-30` | exclusion | current | — | The reference has no separate write guard for media; requiring a credential for media writ |
| `SC-3-31` | exclusion | current | — | Raw storage and background processing are internal capabilities; execution authorization m |

Contract clauses with no test:

- `SC-3-01` — HTTP field names are matched case-insensitively, so X-API-Key, X-Api-Key and x-api-key are the same field; fie
- `SC-3-02` — A nonempty X-API-Key takes precedence over Authorization, even when the key is invalid.
- `SC-3-05` — In Auth0 mode the bearer is an RS256 JWT for the configured issuer and audience, verified against the issuer's
- `SC-3-07` — The password gate is enabled when auth_password is nonempty after stripping.
- `SC-3-16` — The signing secret is the configured session_secret, or the bytes of <storage_path>/.session_secret; when neit
- `SC-3-26` — An API key is a credential, not an identity: it does not supply the actor that a restricted object requires.
- `SC-3-28` — With the password gate disabled, reads are generally open.
- `SC-3-29` — A client may supply the next parameter to choose its own destination after login; /notes/ is only the default.

## Named as evidence, but the test does not exist

None.

## Suite tests no clause names

_(everything outside the sections in the register)_

`test_a_static_app_is_mounted_under_its_prefix`, `test_an_expired_cookie_is_refused`, `test_an_object_without_a_symbol_has_no_history`, `test_an_unknown_representation_falls_back_to_to_text`, `test_apply_is_refused_a_second_time`, `test_apply_reports_a_conflict_for_an_object_edited_after_preview`, `test_apply_reports_a_no_op_as_skipped_not_failed`, `test_apply_updates_only_the_selected_objects`, `test_broken_hook_reference_fails_when_called`, `test_event_hook_can_trigger_a_follow_up_event`, `test_event_runs_on_event_hook`, `test_history_asks_the_source_and_caches`, `test_history_refuses_an_unknown_range`, `test_hook_by_reference_runs_the_shared_code`, `test_hook_reference_without_a_hook_name_uses_the_same_name`, `test_index_and_health`, `test_javascript_hook_returns_result`, `test_migration_preserves_ids_links_and_history`, `test_missing_hook_is_a_client_error`, `test_objects_can_be_listed_by_tag`, `test_preview_rejects_a_change_to_a_protected_path`, `test_preview_reports_the_objects_and_writes_nothing`, `test_public_prefix_boundary`, `test_python_hook_that_does_not_compile_is_refused`, `test_python_hook_without_run_is_refused`, `test_render_and_hooks_accept_a_slug_path`, `test_render_falls_back_to_a_default_text`, `test_render_runs_the_to_text_hook_when_the_object_has_one`, `test_render_uses_the_fragment_to_pick_a_representation`, `test_restore_carries_the_access_rule`, `test_restore_keeps_history_links_schedule_and_rules`, `test_runaway_cascade_is_stopped`, `test_scheduler_survives_an_object_with_schedule_but_no_hook`, `test_the_cookie_survives_a_second_request_and_authorises_a_write`, `test_tick_fires_on_schedule`, `test_undo_refuses_an_object_that_moved_since_the_migration`, `test_undo_restores_the_previous_values`

