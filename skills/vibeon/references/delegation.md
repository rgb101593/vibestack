# A bounded assignment

Use the host's native existing-chat message tool only with user authority for that task. Discover its current schema. For the Codex desktop pilot the operation is `send_message_to_thread`; give the registered thread and host, the saved `executor.model` and `executor.thinking` from `status`, and a readable prompt. The executor's reply does not authorize new scope. The skill cannot grant messaging permission that the user has not provided.

Include these facts, omitting irrelevant detail:

| Field | Content |
| --- | --- |
| Marker and identity | `VIBESTACK_PACKET`, unique packet ID, Main identity and installed package digest |
| Executor settings | User-selected model and reasoning effort, checked against current host support |
| Outcome | A bounded result and why it matters |
| Candidate | Absolute working-copy path, repository identity, starting revision and relevant unfinished changes |
| Ownership | Exact files/resources permitted; known concurrent owners |
| Shared-project claim | For a multi-pair project, the selected lane, task ID and current write-claim token; executor checks it before writes |
| Context | Accepted definitions and targeted source references |
| Acceptance | Observable checks and expected behavior |
| Authority | Already authorized actions and any remaining release or business decisions |
| Return | Files/diff, tested candidate, commands or observations and results, limitations and next action |

Main must verify candidate and ownership before dispatch. The executor repeats that check before editing. An unexpected revision or overlapping work requires reconciliation rather than continuing from a chat's default folder. Do not send full transcripts, credentials or raw production records.

Prefer a final reply in the existing executor chat and read it through the native tools. A reply sent to Main is appropriate only when the established user authorization covers that direction. Use `wait_threads` with the returned cursor and a bounded wait, rather than polling full chat histories. A queued message is not a completed task.

Main reviews the actual patch and receipts. Repeated repairs retain a stable finding identity and stop after two unsuccessful returns. Do not rerun an unchanged complete suite simply because the result changed hands. Honor any full suite required by project merge/release rules.

Before dispatch and before accepting a return, use [the packet identity checks](follow-through.md#bind-and-verify-assignments). A worker must restore its current registered assignment after compaction and include its exact structured identity and candidate fingerprint. Main must reject an unrelated historical reply even if it describes successful work.
