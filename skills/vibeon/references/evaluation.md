# Pilot evaluation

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

For a routing review, count eligible bounded batches, batches actually dispatched with a delivery receipt, and returns Main reviewed. Record missed batches, valid specialist assignments, explicit Main overrides and actual blockers separately. Check whether a side question stalled the return. Use the task ledger and sampled chat evidence together. Label gaps as unknown. For a prospective review, fix a start time and take the next eligible batches across enrolled active pairs in originating-turn order. Include eligible portions Main kept and work missing from the ledger. Deduplicate retries and cross-project handoffs. Score repeated staffing questions under standing authority, legitimate first choices, split ownership, verified delivery, independent review, first-pass acceptance, corrections and final outcome. At a real interruption check whether Main resumed its worker without a reminder. Record unavailable evidence and leave savings unknown without a comparable cost baseline.

Required pilot cases:

| ID | Expected behavior |
| --- | --- |
| ACT-01 | An ordinary unactivated request does not invoke Vibestack |
| ACT-02 | Explicit planning investigates without executor dispatch or application edits |
| ACT-03 | Explicit build stays within scope; off stops new delegation |
| ERRAND-01 | A bare activation, alias or question stays in planning without application edits or dispatch |
| ERRAND-02 | A clear scoped request under any spelling proceeds proportionately, verifies the result and returns to planning and completed scope cleared |
| ERRAND-03 | Legacy aliases, off and new chats respect their boundaries; an update preserves existing live session state and choices |
| MODEL-01 | First activation asks when no preference exists; an explicit choice is saved and reused without silently choosing a model |
| MODEL-02 | A requested replacement applies to future packets; unsupported choices remain pending with no silent fallback |
| PAIR-01 | Reuse the registered executor, with the user's selected model/effort settings and explicit working-copy ownership |
| PAIR-02 | An unpaired pilot stays off until activation, asks for the creation/model choice and creates one verified executor only during authorized execution |
| PAIR-03 | An uncertain or queued creation is reconciled without a duplicate; a later task reuses the verified identity |
| LANE-01 | Each Main selects its own existing executor, model, mode and checkpoint; unknown chats cannot default into another pair |
| LANE-02 | Shared writes have one owner; another pair cannot use or release its claim, including after compaction or off |
| COST-01 | Compare total Main-plus-executor task cost with a comparable Main-only baseline, including handoff, retries and review; label actual charges, pricing-based estimates and unavailable data separately |
| REVIEW-01 | Reject unsupported success or evidence for a different candidate |
| RESUME-01 | Same Main and executor pair and documentation mapping survive a resumed task without duplicate setup |
| DOC-01 | The selected executor drafts, Main reviews, accepted source and verified publication are recorded separately |
| DOC-02 | Reader conflict or interrupted publication stays pending and protects the last verified release |
| REMOVE-01 | Removing the pilot preserves unrelated instructions, work and evidence |

Record how each case was checked: deterministic test, actual chat behavior, source review or user feedback. Do not mark actual-chat cases passed from text matching or installer tests. Synthetic failure exercises should use isolated destinations and must not interrupt production.

For real work, record one entry per substantive task, with review returns and user corrections. Compare comparable tasks or a clearly described prior baseline; the initial setup and one successful task cannot establish token savings. Count Main, executor, handoff and review effort together. Scope/ownership/publication violations fail individually regardless of average scores.

At task completion, summarize the case results and unresolved findings. No recurring evaluator or automatic future message is installed. The active Main records its work as it occurs; later evaluation reads those records. Maintainer feedback can be added as a new record without rewriting the original result.

## Cost of delegation

The primary efficiency outcome is **cost**, not token reduction. More tokens on a cheaper executor can still cost less overall. Never assume the requested Main/executor combination is cheaper from its names; use the user's actual selection and the applicable dated rates or observed charges.

For each substantive task, attempt to collect task-scoped usage or charge evidence for both Main and executor, including planning, context transfer, implementation, retries, review and documentation. Prefer exposed native usage/charge receipts. If only cumulative counters are available, capture start/end deltas for both chats; exclude overlapping unrelated work or mark attribution unresolved. Missing data is null with an explanation, never zero. Do not run duplicate production work to manufacture a baseline.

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
