# Commitments, routing and completion

Use `scripts/workflow.py` for substantive tasks at any task size. This is a coordination ledger, not permission to execute a backlog. Main owns its ledger; different Main/executor pairs remain separate. State survives task switches, off and compaction. Do not import old transcripts or infer commitments from unverified historical summaries during installation.

Read with `read --project ROOT --session MAIN`. Mutations use `update --project ROOT --session MAIN --expected-version N --input FILE`; use the returned version for the next change. Write one compact JSON operation at a time:

```json
{"action":"add","task_id":"heading-fix","objective":"Correct the summary heading","authority":"User request in the current turn"}
```

Register each distinct accepted unfinished request before switching work. Existing pilots adopt this on their next substantive turn: reconcile the current checkpoint and latest user steering, add confirmed outstanding work, and preserve ambiguities as blocked. Installation never rewrites an active assignment. A completed subset is not the whole commitment.

## Verify the requested outcome

At registration use `objective` for the user's actual request. Use `outcome_surface` for the output the user will rely on, including the required period, population, filters or destination. It defaults to the objective for existing records. Use `request_kind: assess` for a question that can be answered either way. Deliveries default to `deliver`. On an open legacy task, `action: define_outcome` can bind the surface and request kind once, using evidence from the original request.

For example, a user asks whether a published chart covers every requested site and week. Count the expected site/week/metric combinations and inspect the chart or the exact data it renders under its real filters. Record missing combinations. A count of downloaded files supports a progress update, even if every download succeeded. It cannot establish chart coverage.

```json
{"action":"outcome","task_id":"chart-coverage","outcome_check":{"surface":"Published chart, both sites, weeks 1–4","basis":"direct","coverage":"full","verdict":"no","observed":"The chart shows seven of the eight requested points. Site B has no value for week 3."},"evidence":["Chart reader snapshot, revision 42, week 3"]}
```

Use the same surface label registered for the task when recording a conclusive verdict. The observation and evidence must identify what Main actually inspected. Supporting evidence can yield `partial` or `unknown`. For a universal claim, a direct, decisive counterexample can establish “no” with partial coverage; supply `counterexample` explaining exactly which required case fails. A negative assessment can finish the investigation. A missed delivery stays open or blocked.

Use `workflow.py pre-report --project ROOT --session MAIN --task ID --claim yes` before an affirmative answer. For completion, record `state: done` with the check already saved or supplied as `outcome_check` on that operation, then run the same command with `--claim done`. Existing routing, documentation, issue and business checks also apply. Older completions remain readable. For a new claim against one, inspect the current output and record evidence first. Remeasure after an input, candidate, requested scope or reader output changes. The helper checks the structure and consistency of Main's observation; Main is responsible for its truth.

## Before reporting a blocker

Check the required prerequisite on the specific client, account, resource and environment named by the current assignment. A CLI login result cannot establish whether a desktop session can perform the step. If access is unavailable, describe the actual access attempt and the remaining uncertainty. Continue independently authorized work.

On `add`, set `blocker_surface` when the prerequisite is already known. For a dependency discovered later, cite what makes it necessary in `requirement`. Record the result and receipt, then run `workflow.py pre-report --project ROOT --session MAIN --task ID --claim blocked`. For a user hold or mandatory approval use `explicit_hold` or `required_approval` with the actual instruction or rule as the surface. Recheck an old blocked record before repeating the claim.

```json
{"action":"state","task_id":"design-review","state":"blocked","evidence":["Desktop access check for this assignment"],"blocker_check":{"task_id":"design-review","basis":"direct","required_surface":"Project design workspace in the desktop app","checked_surface":"Project design workspace in the desktop app","requirement":"Project instructions assign this review to the desktop workspace","observed":"The requested workspace opened a sign-in prompt","next_action":"Sign in to that workspace"}}
```

## Task scratch

On enrolled builds, use the returned `scratch_path` from a substantial route or assignment. For a tiny task that needs temporary files, allocate explicitly. Follow the [task scratch procedure](cleanup.md). The assigned executor uses the same task through the guarded command runner after native delivery is confirmed. An unenrolled task proceeds normally without managed scratch. Existing commitments and arbitrary folders are never automatically adopted. Keep durable outputs in their proper destinations.

Before completion or cancellation, keep managed scratch explicitly or verify durable outputs, worker returns and publication obligations. In the latter case include `"outputs_durable":true` with evidence in the state update or record `scratch_confirm` separately. Read the closeout result for immediate cache cleanup. When the task has saved report duplicates under `copies/`, verify their durable local matches with `scratch.py verify-copies`. Leave unverified files protected. Review any reported outside paths without deleting them. A subsequent change or new obligation disarms cleanup. Release a keep only when retention is no longer needed and confirm again to start the timer.

```json
{"action":"scratch_confirm","task_id":"heading-fix","outputs_durable":true,"no_dependent_worker":true,"no_pending_publication":true,"evidence":["Reviewed durable outputs and reconciled worker and publication obligations"]}
```

## Route before substantial execution

```json
{"action":"route","task_id":"heading-fix","route":"executor","reason":"Bounded implementation and verification with substantial file inspection"}
```

Default suitable substantial implementation, file inspection, testing, repetitive changes and documentation drafting to the user's selected executor. Terra is the recommended execution role only when selected; do not override a different model. Main resolves consequential ambiguity and owns acceptance. Main must record an exception before keeping substantial work: `main_tiny` (handoff overhead exceeds the work), `main_decision` (unresolved consequential judgment), or `main_unavailable` (executor unavailable, busy, missing authorization or unresolved setup). Reasons must explain the actual task, not generic convenience. For a new `main_tiny` route, give `"targets": 1` and identify the single change and immediate check in the reason. Count the records, sites or cases the operator must handle individually. One mechanical command can still be a single step. A small first example can establish the rule. Classify the remaining batch separately, including repeated targets, source comparisons and test matrices. After Main resolves a decision, reassess and delegate the execution portion. Use `specialist` when project instructions designate another owner, or `user_directed` for an explicit instruction to have Main execute. Both routes take an evidence reference to the ownership instruction. For a specialist, record the actual return in `owner_receipt` and Main’s independent verification in the completion evidence. For mixed requests, track each substantive portion under its actual owner. An executor route needs a reviewed packet before completion. An undelivered route is still open. If the owner genuinely changes, record the reason and reconcile any in-flight assignment first.

For mixed work, set `route` to `executor` and name `executor_batch` and `main_keeps` together. For example, the worker can test restart behavior and duplicate suppression in an isolated fixture while Main handles the live settings and verifies the result. For a new `main_decision`, give `why_no_batch` describing what prevents an independent portion now. For `main_unavailable`, supply the current `barrier` (`busy`, `access`, `setup`, or `authority`) and its `evidence`. Another task’s expired permission does not establish a busy worker. Recheck the outstanding portion when the barrier clears.

Routing does not dispatch anything. Existing user authority, selected model, availability, lane write claim, worktree ownership and release gates still apply. Do not wake unrelated workers or fabricate model choices to satisfy the default.

## Bind and verify assignments

Before sending, record build scope and an executor route, then:

```json
{"action":"assign","task_id":"heading-fix","packet_id":"heading-fix-1","worktree":"/absolute/project-copy"}
```

This binds the saved worker and current project revision. Only one unreviewed assignment per Main is allowed. Record `packet_state` with the exact `packet_id` and `state: sent` or `running`, plus evidence referencing native delivery, before verifying a return or independently reviewing it. Use `uncertain` when delivery is unconfirmed and reconcile it without duplicate dispatch. An actual return can provide delivery evidence, but first record it through `packet_state`; do not invent a receipt. A new task never silently replaces a pending packet. Split authorized cross-repository execution into separately tracked ownership; this helper refuses worktrees outside its project's Git common directory.

Older returned packets remain readable. If a legacy returned candidate needs re-verification, first record its actual native delivery evidence with `packet_state` and `state: sent`; this preserves its returned state. If the evidence is unavailable, retain the uncertainty rather than manufacturing a record.

The worker must include a structured return with `task_id`, `packet_id`, `thread_id`, absolute `worktree` and `candidate` from `workflow.py candidate --project WORKTREE`. That fingerprint includes revision plus tracked/nonignored file bytes, including untracked artifacts; ignored outputs still need explicit separate evidence. Worker should generate it after final writes. Do not paste source contents into the ledger.

Main runs `verify-return --project ROOT --session MAIN --task TASK --expected-version N --input RETURN_JSON` **before interpreting the reply as completion**. A mismatch is a failed boundary check: retain the failure evaluation, reconcile the existing worker, and do not perform actions requested by a stale reply. The verification is identity-only. Review the actual diff and acceptance evidence independently, then record `review` with evidence. The helper rechecks that the candidate has not changed. Repaired candidates need a new matching verification. No return ever grants release authority.

## Documentation is an obligation

Add a `document` operation with `document_id`, state `needed`, evidence of the impact, and a concrete `next_action`. For no material documentation impact use `not_needed` with a rationale. States progress through `needed → drafting → review → accepted → queued → published`. `blocked` preserves the exact next action and can return to the appropriate phase after reconciliation. Store the request ID, accepted `source_revision`, `publication_job` and final `readback_receipt` as they become available. These references must be inspected through the actual docflow/publisher tools; a supplied string is not transport verification.

A source commit, a queued request and a queued publication are different milestones. Main must create/review the scoped documentation during authorized execution or record a concrete blocker. Follow the existing documentation contract; do not publish unrelated backlog. Documentation already published must be a new obligation for new material changes, never silently overwritten as the old result.

`state` operations select `open`, `blocked`, `done` or `cancelled` and require evidence. `done` requires routing, a documentation-impact assessment, no unreviewed packet, and all documentation obligations published or not needed. Use `blocked` when implementation is done but reader delivery is pending; say that precisely to the user. A cancellation requires actual newer user steering and reconciliation of any running assignment, not a desire to empty the ledger.

## Verify the business result

For a release or recovery with a business outcome, set `business_outcome: true` on the `add` operation and record an `acceptance` operation before claiming success or widening it. Declared business outcomes cannot be marked `done` without verified acceptance. Use separate observations for file `transport`, actual `content`, and the `first_cycle` of a real scheduled run. For non-scheduled work use `mode: non_scheduled` and `outcome` in place of `first_cycle`. Each check has `status` (`pending`, `failed`, or `verified`) and an evidence reference describing what was observed. If a general, non-scheduled outcome involves no file delivery, `transport` may instead be `not_applicable` with a specific reason; do not use this for file delivery. Transport applicability stays fixed for that commitment. Pending and failed checks block `done` and `guard-widen`; record them honestly, then add a new acceptance operation when a correction is actually verified. Earlier observations remain in `acceptance_history`. The first acceptance record fixes its mode and category; a materially changed authorized scope needs a separate commitment, not removal of an unresolved gate.

For weekly GL use `category: weekly_gl` and record `intended_week` and `workbook_week` as objects with ISO dates `start` and `end` for seven consecutive days. Before either period is known it may be `null` while content remains pending or failed. Once set, the intended week stays fixed for that commitment. A verified content check requires both real periods; widening and completion require an exact match. Inspect the period inside the actual workbook, not its filename. For recovery of records with source-folder history, use `category: deals_recovery` and add a `source_history` check for historical source-folder mismatches; reconcile any mismatch before widening. Other work uses `category: general`. For example:

```json
{"action":"acceptance","task_id":"weekly-gl","mode":"scheduled","category":"weekly_gl","intended_week":{"start":"2026-11-23","end":"2026-11-29"},"workbook_week":{"start":"2026-11-23","end":"2026-11-29"},"checks":{"transport":{"status":"verified","evidence":"transport receipt"},"content":{"status":"verified","evidence":"workbook and period inspected"},"first_cycle":{"status":"pending","evidence":"scheduled run has not yet occurred"}}}
```

For multiple independently affected sources or workbooks, use a separate commitment and acceptance check for each source, with the content evidence identifying the actual inspected workbook. One matching period does not verify other files.

Acceptance for this recovery category must also include `source_canaries` from actual read-only checks, with one positive planned allow and one historical mismatch held without effects. Use consistent normalized, non-sensitive aliases (lowercase letters, digits, underscores or hyphens) for `expected_source`, `stored_parent` and `current_parent`; identify the underlying observations in the `source_history` evidence. For example:

```json
"source_canaries":[{"expected_source":"inbox","stored_parent":"inbox","current_parent":"inbox","disposition":"allow","side_effects":false},{"expected_source":"inbox","stored_parent":"archive","current_parent":"archive","disposition":"hold","side_effects":false}]
```

`allow` is a read-only planned disposition, not an instruction to act. Both parents must match the authorized source: matching each other in an archive folder is still a mismatch. Missing canaries, a currently allowed mismatch, or any current canary side effect blocks completion and widening. If an earlier canary allowed a mismatch or recorded effects, retain that history and provide `remediation_evidence` in a later acceptance record, along with fresh passing canaries. Independently inspect the remediation and fresh observations; a reference alone does not prove either. A changed scope requires a separately authorized commitment. Older evidence without canaries remains readable but cannot satisfy this gate. These records are assertions, so inspect their actual evidence.

Run `workflow.py guard-widen --project ROOT --session MAIN --task TASK` before widening. It refuses missing, failed or pending checks and mismatched periods. It checks recorded assertions, not the underlying systems; Main must inspect the actual referenced evidence and still obtain any separate scope or release authority. Existing ledgers remain readable without retroactively inventing acceptance observations. Do not use this gate for ordinary work with no business release outcome.

At every substantive closeout run `workflow.py pre-report --project ROOT --session MAIN --task TASK`. It reads the linked GitHub issue through `gh api`, reports its actual open/closed state or `unknown` when unavailable, and lists outstanding reader obligations and commitments plus same-issue entries. Compare this with the ledger; inspect related objectives for overlaps even when issue links differ. Reconcile discrepancies using actual evidence; a closed GitHub issue can leave reader delivery or a duplicate commitment outstanding. The command does not change either system, infer closure on a failed lookup, or grant authority to execute backlog. Name still-owed items and blockers in the report. Recovery injects a bounded summary; read the full ledger when it reports additional entries. Repeated repair attempts still stop after two unsuccessful returns for the same finding.

When `issue_mismatch` is true and GitHub shows the linked issue closed, inspect its actual resolution and acceptance evidence, then use the normal versioned `issue` update with the same URL, `state: resolved`, a concrete `resolution`, and evidence referencing that readback. This updates only the ledger; it does not imply documentation delivery or completion. If GitHub shows the issue open while the ledger says resolved, record an `issue` update with `state: open` and the observed evidence; reopen a prematurely completed commitment with a versioned `state: open` update. If observation is `unknown`, leave the discrepancy unresolved and report it; never fabricate a resolution.
