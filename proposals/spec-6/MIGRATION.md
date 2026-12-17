# Moving clients from SPEC-5 to SPEC-6

**Proposed rehearsal** · Run against disposable spaces once a candidate exists. Keep the current server and client pair available throughout the rehearsal.

## Inventory the writers

Record each application, script, hook, worker and migration job, its principal, the fields it reads, the fields it intends to change and whether it writes directly to storage. Include stale browser tabs and scheduled clients. Copy representative objects into an isolated fixture with synthetic private data.

| Existing pattern | Proposed action | Check before cutover |
| --- | --- | --- |
| Create a new object | Keep PUT with the creation envelope. | A mismatched path and body ID fails. |
| Edit a title | Use a conditional PATCH. | A concurrent change makes the version test fail. |
| Replace public content | Send the complete authorised scope by PUT. | An omitted editable field disappears. Hidden and protected fields survive. |
| Send an empty private placeholder | Remove the placeholder. | An editor cannot clear private state explicitly or by omission. |
| Edit a method-controlled balance | Invoke the authorised posting method. | A direct edit fails even for a caller allowed to post. |
| Save from a hook or worker | Coordinate the revision with every other writer. | A stale client cannot overwrite an intervening save. |

## Rehearse a single edit

Confirm the candidate advertises `application/json-patch+json` in `Accept-Patch`. For an existing note read at revision 7, send the following body to its exact object path with the editor's credentials.

```json
[
  {"op":"test","path":"/version","value":7},
  {"op":"replace","path":"/title","value":"Swifts at dusk"}
]
```

With no additional hook save, expect revision 8 and an unchanged private hook. Repeat the old request and expect a conflict. Reread and reconcile. Never silently retry with PUT. If the server lacks PATCH, keep the old client and its existing workflow until the pair can be upgraded.

Use separate editor and administrator identities. Check the public response, read the complete state as the administrator and invoke the retained hook. Repeat with a forbidden change in the same request. Verify that neither the permitted edit nor the forbidden one took effect and that no update hook ran.

## Cutover

Run [A01–A17](DECISIONS.md#acceptance-cases) for the applicable profile and record gaps. Include one client that relies on a legacy identifier. Quiesce writers, capture a checkpoint and verify a restore before switching clients. Start with one client and compare stored state, revisions and effects. Pause rollout on a lost property, unexpected disclosure, duplicate event or unexplained revision.

## Rollback

Stop writers and event delivery. Preserve the failed state and list all post-checkpoint writes and external effects. Restore the previous server and client pair into an isolated destination. Compare object IDs, content, private rules, histories, links and pending work against the checkpoint, including extra objects. Reconcile later changes and already delivered effects before resuming. Refresh client state and discard cached revisions. A storage restore cannot retract an external transaction.

This rehearsal concerns an API upgrade within one space. Transfer to another authority is a separate agreement under S6-19.
