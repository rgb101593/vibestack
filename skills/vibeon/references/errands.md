# Small and medium tasks

Errand style keeps an established project's routine work concise. A suitable errand has a clear result and bounded scope: a small fix, a related set of UI changes, a focused investigation, a wording correction or a contained maintenance task. Size alone does not establish permission or simplicity.

## Start from the request

`/vibeon errand` alone selects the style and waits for a task in planning mode. A question or request to discuss a change also stays in planning. A clear instruction such as `/vibeon errand Fix the misspelled heading on the summary page` permits that scoped change without asking the user to approve a separate plan. The same applies to the native `$vibeon errand` invocation.

Before editing, record build mode, errand style and the actual task scope. For example, adapt this to the current request and working copy:

```sh
python3 -B .agents/skills/vibeon/scripts/vibestack.py session --project . --session "$CODEX_THREAD_ID" --mode build --work-style errand --scope "Correct the requested summary heading"
```

Read the relevant instructions, current work and affected source. Reuse existing setup choices; ask only for missing decisions that affect this task. Do not create a formal plan document or reopen project design for an ordinary fix. Missing executor selection still follows the model-choice policy; an errand does not select a default silently.

For substantive errands, keep the small [recovery checkpoint](recovery.md), including a pending final report. It can be only the objective, current phase, next action and evidence references; it does not require a formal plan.

## Execute and check

Main can make a single simple change with an immediate check. Repeating that change across targets or test cases triggers a fresh routing decision. Honor an existing specialist assignment before editing. Use the registered executor, with the saved settings and a bounded packet, when delegation helps with implementation volume, a focused investigation or test execution. Preserve one writer per file and all unrelated work. Do not create or interrupt a chat for an errand.

When an enrolled errand needs disposable scratch, allocate one managed folder for that task and reuse it, including for small errands; follow the [scratch procedure](cleanup.md). An unenrolled errand proceeds normally.

Run checks suited to the changed behavior and reuse valid evidence. Visible UI changes merit a browser check where available; report any missing check honestly. Required security, financial-definition, merge and deployment rules continue to apply. A clear fix request authorizes its scoped implementation, not an unrelated redesign or release.

If the work reveals a substantial redesign, unresolved business decision or expanding scope, explain the finding and propose project-style planning for that larger work. Complete independently safe, already-authorized parts when useful. Do not silently broaden the errand or change styles on the user's behalf.

## Close the task

Report what changed or was found, what was checked, and any remaining limitation. Update affected documentation when behavior, procedures or definitions materially change. A purely cosmetic edit usually needs no high-level page update; briefly note that assessment while preserving the project's existing request rules.

For a substantive errand, record one compact evaluation with `work_style: errand`, the candidate, result, checks, review returns, elapsed time and available usage. Record failed boundaries even for small tasks. A trivial answer needs no separate record. Include a short documentation-impact assessment in `observed` or `follow_up`; use the existing schema rather than a second reporting system.

Finally run `session ... --mode plan` without a scope. This leaves errand style selected and clears the completed task. Subsequent questions remain planning; subsequent clear change requests authorize only their own scope. `/vibeon project` returns to project planning and `/vibeoff` ends activation. Either switch must reconcile any already-running work without assuming it was canceled.
