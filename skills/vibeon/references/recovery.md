# Task recovery

Use the existing session record for one bounded checkpoint. This is a short account of the actual task, not a second project plan or a transcript. Save it when substantive work begins, before a worker dispatch, when the worker returns, and when the result is ready for the user. Ordinary answers need no checkpoint.

The helper is `scripts/recovery.py` inside the installed skill. Read `vibestack.py status --project PATH --session SESSION` first. Save this JSON shape with `recovery.py save --project PATH --session SESSION --input FILE --expected-version N`:

```json
{
  "task_id": "summary-heading-1",
  "objective": "Correct the summary heading",
  "phase": "in_progress",
  "completed": [],
  "next_action": "Inspect the affected component",
  "evidence": [],
  "executor": null
}
```

Start with version `0` only when no checkpoint exists. Subsequent saves must use the returned version, so an outdated writer cannot overwrite newer progress. The helper supplies working-copy and revision identity. Keep lists short and link to evidence instead of embedding logs. Phases are `in_progress`, `waiting_executor`, `review`, `ready_to_report`, and `complete`. Review and completion phases require evidence references.

For a paired chat only, before dispatch include `executor` with `packet_id`, `thread_id`, and `status` (`pending`, `sent`, `uncertain`, `running`, or `returned`). A waiting checkpoint must identify its existing assignment. After uncertain delivery, reconcile that assignment through native status before sending anything again. The checkpoint never contacts a worker itself.

Before the final answer, save `ready_to_report`, with the verified outcome and next action to report it. Keep that record through the answer. On the next turn, confirm that the actual final report was delivered before acknowledging `complete` or starting a different task. A failed/incomplete task may also need a final report; evidence must describe its real outcome rather than imply success.

If newer user steering replaces an unfinished task, reconcile any worker in flight and use `--replace-task` with the new task identity. A style change alone does not cancel a worker. Turning Vibestack off suspends the checkpoint; later activation does not automatically resume it. New chats do not inherit another chat's task. Recovery in a linked working copy identifies the original copy instead of assuming the current directory owns the files.

## Native continuation

Codex owns [Persistent mode](https://learn.chatgpt.com/docs/long-running-work?surface=app). In the desktop app, enable its availability in Settings → General if needed. In Main, select GPT-6.3 Astra, choose ∞ and confirm the picker shows Persistent. Submit the usual `/vibeon` request. On a supported host an already active Main can receive `/persistent <request>`. Where `/goal` starts a separate Goal mode, keep that distinction. Do not rely on stacking commands. A prompt hook can receive either an unconsumed prefix or the underlying command. Neither proves which native mode ran.

For an authorized Persistent build, add the commitment first. Use the same checkpoint format as above and add `--stop-when 'All requested links open in the rendered help pages. Stop before publication.'` to the first save. Use the user's actual criteria. A bare activation still plans. An ordinary task needs no flag. Never start an automatic backlog scan, second goal, recurring job or worker loop.

On each continuation, check current authority and the native mode, then use `resume-next`. The field `stop_when` follows that task, scope and Main working copy. Check the real result before stopping for success. If an approval, hold or dependency prevents the next action, record the specific blocker and stop that step. A changed request, reactivation or move requires a fresh checkpoint after reconciliation. Recheck the original packet even if the task changed. A saved checkpoint cannot turn on the host or cancel a running worker.

On an unsuccessful repair of the same finding, add `--failed-repair 'evidence reference'` to the save. After a verified resolution, use `--progress 'verification reference'` before starting another finding. A side question, a save or a reworded stop condition never clears the counter. At `stop_repair_limit`, stop, verify the blocker, preserve the evidence and await new direction. Do not change scope to restart retries. Use the existing cost procedure for both chats, including retries and review. Follow any user budget.

## After a side question

Keep the checkpoint and commitment under the same task ID. Save a concrete next action before waiting or switching attention. Answer a side or status question in a progress update, then continue the accepted task in the same turn. A question with a different deliverable, an explicit hold, or a correction to scope takes precedence. Carry a correction through to the existing worker under its current authority and verify acknowledgement before relying on the return.

`recovery.py resume-next --project ROOT --session MAIN` reads the checkpoint and looks up that exact commitment. For uncertain delivery reconcile the existing packet. For a sent or running packet check its native status. Verify a returned candidate and review it independently, then check the result the user asked for. Complete authorized checks, including a reader check when applicable, without waiting for the user to remind you. A future scheduled event can stay pending with a named owner and next check. When the command reports `reconcile_current`, match the latest request, worktree, scope and packet before proceeding. Never take an unrelated backlog item as substitute authority. Plan mode permits planning and read-only reconciliation. Off, explicit holds and genuine blocks stop further execution.

## Automatic context restoration

`recovery.py install --project PATH` merges one owned `SessionStart` hook into the project's `.codex/hooks.json`, preserving other hooks and session state. The matcher covers startup, resume, and compaction. It reads only the current session record; it performs no model call, transcript scan, network request, or application edit. Off sessions produce no context.

Codex requires the exact hook definition to be reviewed and trusted. Use the native hook review interface, or the host's equivalent configuration API after reviewing that exact definition. Never disable trust checks or trust unrelated hooks. Verify `hooks/list` reports the expected command, source, hash, and trusted status before claiming automatic restoration is ready. Existing loaded chats may need their next normal configuration reload; do not interrupt them to force one.

The installed hook restores progress, not tool permissions. It explicitly gives newer user instructions precedence and suppresses an old closeout directive when saved scope changes. If its saved record is malformed, it stops its continuation with a reconciliation message. A missing checkpoint falls back to saved mode/scope without inventing progress.

`recovery.py status --project PATH` checks local configuration ownership; it cannot establish host trust. Remove with `recovery.py remove --project PATH` before uninstalling the skill. Shared ignore rules remain until the last linked copy's owned hook is removed. Saved checkpoints and evaluation evidence are preserved.

The commitment ledger supplements the single current checkpoint: replacing the checkpoint does not cancel other accepted requests. Main receives outstanding-task and documentation context. On the next authorized worker turn, the current registered packet takes precedence over a stale worker checkpoint or historical task. Reconcile it with the actual packet and current user authority before acting; if these conflict, stop and report the conflict. See [follow-through](follow-through.md).

## Native jobs

Use an in-progress Main checkpoint with `executor` set to null. The commitment carries [native worker identities](routing.md#fresh-workers). On `reconcile_subagents` inspect the existing launch and host records without retrying. On `check_subagents` recover the bound workers, then verify their returns. A cancelled task still needs receipts for every outstanding job. A native child does not inherit Main’s continuation mode.
