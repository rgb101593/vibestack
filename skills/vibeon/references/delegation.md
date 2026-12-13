# A bounded assignment for a paired chat

Apply this contract only after [routing](routing.md) selects a persistent pair. Fresh subagents use a separate native lifecycle. A standing grant answers whether a message is authorized, never whether sending it is useful.

Use the host's existing-chat message tool for scoped work within the user's authorization. A previous explicit instruction for this same pair can cover the handoff. Selecting a model or starting planning alone grants no messaging authority.

Save an in-progress checkpoint for the open commitment in Main’s working copy. Before preparing a packet, check current steering and the originating permission for this assignment. On upgrade or resume, an earlier explicit grant for the same task and pair still covers it unless later instructions changed it. If that task-only grant has no ledger entry, verify the actual user turn and record the `dispatch_once` commitment update with its reference in `evidence`. Run `workflow.py dispatch-check --project PROJECT --session MAIN --task TASK` and follow its result.

| Result | Main's next step |
| --- | --- |
| `use_standing` or `use_task_permission` | Check native availability, ownership and worktree, then send the bounded packet. A newer restriction always takes precedence. |
| `offer_three_choices` | Name the proposed batch and offer **use this executor for routine work in this project**, **this task only**, and **ask each time**. |
| `ask_for_task` | Ask for this task once. Use any explicit permission already given for this task. |
| `reconcile_packet` | Locate the recorded packet and its native delivery or return before issuing another assignment. |
| `respect_current_owner` | Follow the recorded owner. Route a newly authorized independent portion explicitly before preparing a packet. |
| `reconcile_current` | Match the task, build, scope and working copy to recovery first. Respect a hold or repair limit. |
| `resolve_scope_or_state` or `resolve_executor_setup` | Reconcile the open scope, pair or model before proceeding. |

Save a durable answer with `vibestack.py dispatch-policy --project PROJECT --session MAIN --policy standing --choice routine_for_pair --user-turn UUID --source 'reference to the explicit instruction'` or `--policy ask`. Use the actual user turn ID. Check the original choice yourself. The helper validates the receipt format and registered pair. A model selection, prior feedback, old free-text setting or native Persistent session cannot supply standing permission. An answer that selects “ask each time” sets the future preference. If the same reply also authorizes the current batch, save `--policy ask` first, then record `dispatch_once` for that task. Otherwise wait for current-task permission. A task-only answer applies to that commitment and pair through continuation. The preference covers coordination with the named project, host and pair. Production actions, a different recipient and expanded scope each retain their own approval rules.

After `assign` and immediately before the first send, repeat the same check with `--packet PACKET_ID` for that newly prepared, confirmed unsent packet. Only the two use results allow dispatch. Check Codex availability and native authority separately. After an interruption or uncertain delivery, reconcile the existing assignment first. A new build needs fresh task-only permission where applicable. Worker assignments never inherit Main’s Persistent mode.

Keep one owner per shared browser or writable resource. Give the chosen executor an entire repeatable batch and let Main independently check the return. If a side question arrives while the worker is active, answer it and resume the outstanding wait, review or delivery.

Discover the host messaging tool’s current schema. For the Codex desktop pilot the operation is `send_message_to_thread`; give the registered thread and host, the saved `executor.model` and `executor.thinking` from `status`, and a readable prompt. The executor's reply does not authorize new scope. The skill cannot grant messaging permission that the user has not provided.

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

A worker can see a pending packet before Main has recorded native delivery. From the target copy, use `recovery.py delivery-check --project TARGET --session WORKER --task TASK --packet PACKET` for that exact identity. This waits at most 12 seconds for a fresh pending packet. A hold, uncertain delivery, missing evidence, identity change or expired wait never allows a start. Only `check_assignment` permits checking the actual instructions, candidate, ownership and latest authority for work. Never resend on timeout.

Prefer a final reply in the existing executor chat and read it through the native tools. A reply sent to Main is appropriate only when the established user authorization covers that direction. Use `wait_threads` with the returned cursor and a bounded wait, rather than polling full chat histories. A queued message is not a completed task.

Main reviews the actual patch and receipts. Repeated repairs retain a stable finding identity and stop after two unsuccessful returns. Do not rerun an unchanged complete suite simply because the result changed hands. Honor any full suite required by project merge/release rules.

Before dispatch and before accepting a return, use [the packet identity checks](follow-through.md#bind-and-verify-assignments). A worker must restore its current registered assignment after compaction and include its exact structured identity and candidate fingerprint. Main must reject an unrelated historical reply even if it describes successful work.
