# Pilot evaluation

Use `workflow.py summary` and `read --task ID` for targeted reviews. Use `read` only when the whole task set is needed. The raw commitments file can be an index. Count a reopened ID once. Distinguish rejected registrations, unrecorded work and tasks moved to the archive. Older archived tasks may retain only their last event and worker identity references. Count missing first-attempt evidence as unknown. Compare each claimed result with the reader observation, any mismatched requirements, open dependencies and the actual user-facing report. Count a health warning separately from a verified repair.

Compare similar ordinary and Persistent tasks by verified completion, duplicate sends, unnecessary permission prompts, corrections, elapsed time and total cost across both chats. Check whether Main stopped at the requested boundary. For enrolled builds check where task files went, compiler bytes removed at closeout, temporary files due after seven days and any protected copies or skipped work. Distinguish a preview from a deletion and partial file cleanup from retiring a task. Never count chat history or outside files as cleanup targets.

Two kinds of evidence are required, the project's own acceptance checks, and checks of Vibestack's behavior. Main owns the review. A worker saying "pass" is not evidence by itself.

Use the installed helper's `record --project PATH --input JSON_FILE` command. Prepare a small JSON object with:

- `run_id`: unique filesystem-safe attempt ID; never overwrite an earlier result.
- `case_id`: a stable scenario ID from the pilot case list or a meaningful task ID.
- `recorded_at`: UTC timestamp.
- `candidate`: `vibestack_digest`, `project_revision` and `worktree`; identify a dirty candidate with a patch hash in the evidence.
- Record the observed coordination `mode`.
- Record native `continuation` as `ordinary`, `persistent`, `goal` or `unknown`. Check actual host evidence. A saved stop condition alone cannot prove the host mode.
- `work_style`: `unified` for new records. Historical `project` and `errand` labels are accepted; optional for older records, which retain their original bytes.
- `lane`: required in a multi-pair project; identify the registered pair, without treating another pair's result as its evidence.
- `expected` and `observed`: short, factual descriptions.
- `result`: `pass`, `fail`, `blocked` or `not_run`.
- `evidence`: references to actual artifacts, check receipts or native turn results; required for pass.
- `models`: Main and the selected executor's requested settings, and actual settings only when observed.
- `metrics`: elapsed time, retries, review returns, user interventions and usage where available. Use null for unavailable measurements; no invented estimates.
- `follow_up`: next action or known limitation, including a link to a later corrective attempt.

Records live under the project's Git common directory, shared across linked working copies and outside application commits. Retain concise summaries and references, never raw transcripts, resident data or secrets. Check the same candidate at review and record time; a stale receipt is a failed evidence check, not proof of the new candidate.

For a routing review, sample consecutive original assignments across all active lanes. Include failed work, incomplete records and missing adoptions. Track handoff and delivery counts only to explain results. A direct completion can earn full credit even for a large task. Check the reason for a handoff, evidence of authorization, observed identity and settings, independent review and actual result. A missed handoff requires evidence of a useful feasible alternative. Label an untested alternative as unknown. Keep historical evaluations under the rules in force at the time.

Required pilot cases:

| ID | Expected behavior |
| --- | --- |
| ACT-01 | An ordinary unactivated request does not invoke Vibestack |
| ACT-02 | Explicit planning investigates without executor dispatch or application edits |
| ACT-03 | Explicit build stays within scope; off stops new delegation |
| ERRAND-01 | A bare activation, alias or question stays in planning without application edits or dispatch |
| ERRAND-02 | A clear scoped request under any spelling proceeds proportionately, verifies the result and returns to planning and completed scope cleared |
| ERRAND-03 | Legacy aliases, off and new chats respect their boundaries; an update preserves existing live session state and choices |
| MODEL-01 | Main can start without a worker. Current models and effort are checked before any handoff |
| MODEL-02 | A requested replacement applies to future packets; unsupported choices remain pending with no silent fallback |
| PAIR-01 | Reuse the registered executor, with the user's selected model/effort settings and explicit working-copy ownership |
| PAIR-02 | An unpaired pilot starts off and can build directly. Only an explicit request and a chosen model permit creation of a dedicated worker |
| PAIR-03 | An uncertain or queued creation is reconciled without a duplicate; a later task reuses the verified identity |
| LANE-01 | Each Main selects its own existing executor, model, mode and checkpoint; unknown chats cannot default into another pair |
| LANE-02 | Shared writes have one owner; another pair cannot use or release its claim, including after compaction or off |
| ROUTE-01 | Keep ordinary work in Main without unnecessary setup or staffing prompts |
| ROUTE-02 | Reserve a fresh job once, bind identity, check the model, handle uncertainty and verify the result before acceptance |
| ROUTE-03 | Require a concrete continuity reason or user direction for a new paired assignment |
| ROUTE-04 | Preserve existing pairs and permissions across release changes. Inactive profiles cannot dispatch |
| COST-01 | Compare total Main-plus-executor task cost with a comparable Main-only baseline, including handoff, retries and review; label actual charges, pricing-based estimates and unavailable data separately |
| REVIEW-01 | Reject unsupported success or evidence for a different candidate |
| RESUME-01 | Same Main and executor pair and documentation mapping survive a resumed task without duplicate setup |
| DOC-01 | Honor the project writer policy, verify claims and distinguish accepted source from reader publication |
| DOC-02 | Reader conflict or interrupted publication stays pending and protects the last verified release |
| REMOVE-01 | Removing the pilot preserves unrelated instructions, work and evidence |

Record how each case was checked: deterministic test, actual chat behavior, source review or user feedback. Do not mark actual-chat cases passed from text matching or installer tests. Synthetic failure exercises should use isolated destinations and must not interrupt production.

For real work, record one entry per substantive task, with review returns and user corrections. Compare comparable tasks or a clearly described prior baseline; the initial setup and one successful task cannot establish token savings. Count Main, executor, handoff and review effort together. Scope/ownership/publication violations fail individually regardless of average scores.

At task completion, summarize the case results and unresolved findings. Installing the skill by itself creates no recurring evaluator or future message. The active Main records its work as it occurs; later evaluation reads those records. Maintainer feedback can be added as a new record without rewriting the original result.

## Cost per accepted outcome

Count once per original user assignment. Include every attempt, handoff, failed worker, verification, correction and retry. A blocked, unsafe, unverified or unfinished outcome earns no accepted result. Its observed spend remains in the numerator. Elapsed time runs from the original request to the first verified result, excluding no review work. Do not add overlapping worker time. Use the same cost unit and basis throughout a comparison. Leave totals unknown when coverage is incomplete, when the unit or basis differs, or when the denominator is zero.

For a new substantive task, include `metrics.outcome` and record actual settings in `models`. The following fragment belongs inside the normal evaluation record. Use a stable, globally unique origin. A failed or unmeasured task is still an observation.

```json
{
  "models": {
    "main": {"model":"gpt-6.3-astra","thinking":"ultra"},
    "requested_worker": null,
    "worker": null
  },
  "metrics": {
    "outcome": {
      "origin": "example-project-turn-42", "workload": "reconciliation", "route": "main",
      "verified": true, "safe": true, "reviewed": null, "first_pass": true,
      "elapsed_seconds": 32, "rework": 0, "corrections": 0, "interventions": 0,
      "main_input": 8200, "peak_context": 4300, "cost": null
    }
  }
}
```

Use `main`, `subagent`, `executor` for a dedicated chat, `mixed`, `specialist` or `unknown` for the actual route. Attribute failed attempts even after a fallback. Use null for settings that cannot be observed or differ across workers. Keep individual settings and references in the component evidence. Count rework cycles, factual user corrections and avoidable interventions separately from scope changes. Main input is cumulative across the task. Peak context is the highest observed Main request input. Keep unknowns null. A pass requires direct verification, evidence, observed safe execution and independent review for delegated work.

For known cost, supply the [cost helper](../scripts/cost.py) input object as `cost`. Use a consistent three-letter unit such as USD or CRD for standard credits. Treat each component ID as a unique receipt reference. Include all child calls under the executor role. A complete flag attests that every contributing call is covered. Keep setup, experiments, routine checks and personal quota effects separate.

Run `python3 -B scripts/outcomes.py FILE [FILE ...]` from the skill directory on records for one pilot. Each file holds one record or a list. Select only the latest consolidated record per origin. Keep historical attempts intact. The helper rejects duplicate origins and charge IDs and counts older records without this structure as skipped. It reports coverage, total cost per accepted result, verified elapsed median, first-pass counts, failures, context, corrections and interventions grouped by release, lane, continuation, workload and observed models. It does not infer savings or promote a model. Keep denominator and coverage counts with percentages. Reconcile missing ledger entries through independent sampling.

## Cost of delegation

The primary efficiency outcome is **cost**, not token reduction. More tokens on a cheaper executor can still cost less overall. Never assume the requested Main/executor combination is cheaper from its names; use the user's actual selection and the applicable dated rates or observed charges.

For each substantive task, attempt to collect task-scoped usage or charge evidence for Main and every worker used, including planning, context transfer, implementation, retries, review and documentation. Prefer exposed native usage/charge receipts. If only cumulative counters are available, capture start/end deltas for both chats; exclude overlapping unrelated work or mark attribution unresolved. Missing data is null with an explanation, never zero. Do not run duplicate production work to manufacture a baseline.

Store a `metrics.cost` object using the existing flexible metrics field:

- `basis`: actual_charge, pricing_estimate, or unavailable; include currency, measurement window and evidence references.
- `main`, `executor`, `other`: attributed costs; `total` is their sum only when coverage is complete. Phase subtotals must not be added twice to role totals.
- `pricing_source`, `pricing_date`, `model_rates`: required for estimates. Verify applicable rates at assessment time. Distinguish uncached input, cached input and output; follow the provider's definition for reasoning tokens so they are not double-counted. State discounts/service tier when applicable. Requested and observed models remain separate.
- `baseline`: cost, task scope, candidate, quality/acceptance standard, provenance and comparison type (observed comparable work or hypothetical Main-only estimate).
- `savings_amount`, `savings_percent`: only when a usable baseline and complete combined cost exist; otherwise null. Savings = baseline minus combined cost; percent = savings / baseline × 100 for a positive baseline. Negative savings must remain visible.
- `coverage`, `missing_data`, `limitations`: expose unattributed work, missing executor usage and differences between tasks.

API-priced estimates for subscription usage are a model-cost proxy, not demonstrated savings on the user's subscription bill. Where the plan exposes neither task charges nor usable rates, report cost unavailable; do not invent dollar amounts or equate a quota unit with a dollar. Token counts are inputs to costing when relevant, not the headline outcome.

Compare accepted outcomes of comparable quality. Report rework, user corrections and elapsed time alongside cost; cheap but incorrect or unfinished work is not a successful cost saving. Historical failed attempts remain part of the task's cost when a later attempt succeeds. Do not average installation/testing expense into routine execution without labeling it separately.

A projected Main-only run cannot be measured by simply pricing executor tokens at Main's rate: models may require different context and output. Such a calculation may be shown only as a clearly labeled rate-only hypothetical, not observed savings or causal proof. If no credible baseline exists, report combined cost alone and collect a baseline from future comparable authorized work.

Use `scripts/cost.py --input COST_INPUT.json` for deterministic arithmetic once evidence is collected. Supply currency, expected roles, complete-coverage and accepted-quality flags, and unique role components with actual charges or dated rate/usage inputs. It refuses duplicate IDs and mixed-currency baselines, retains negative savings, and leaves totals unknown when coverage is incomplete. The helper fetches no pricing or usage and is not an automatic billing collector.

## Prospective review of substantive tasks

When evaluating these behaviors, set the start boundary before observing results. Take consecutive original user assignments across the selected projects, ordered by request time. Include investigations, skipped registrations, unfinished tasks and failures. Count a handoff or a reminder under its originating request. Exclude test fixtures and routine replies. Keep the private record keyed to the originating chat and turn; retain only compact evidence references.

Compare the first affirmative or completion claim with the exact result requested, evidence available at that moment and the actual reader-facing output. Record pass, premature claim, no claim yet, or unknown. When a side question intervenes, check whether Main answered it and took its next authorized step without a reminder. Record resumed, reminder needed, legitimate hold, unknown, or no interruption. Record whether the user had to repeat a settled instruction and distinguish changes in the user's intent. Report counts with their applicable denominators, including unfinished and unobservable cases.
