# Choosing who does the work

Main starts with the user's outcome and a way to verify it. Follow any explicitly assigned owner or required project specialist first. Main normally handles the entire task. There is no quota for delegation.

| What Main can establish | Route | Example |
| --- | --- | --- |
| A direct change or deterministic command is enough | `main` | Fix a link, open the destination and check the reader view |
| A large independent batch has a cheaper check than repeating the work | `subagent` with `batch` | Reconcile many records, then compare independent totals and exceptions |
| A narrow return will keep substantial intermediate output away from Main | `subagent` with `context` | Inspect verbose build logs and return the failing cases and evidence |
| Independent reads can overlap useful work on a stable source | `subagent` with `parallel` | Compare two separate input formats while Main plans the acceptance tests |
| Reusing work in an existing chat avoids rebuilding material context, or work must survive a restart | `executor` with `shared_state` or `restart` | Continue a series of related imports against the same mapping |
| The user specifically requests the paired worker | `executor` with `explicit_pair` | Continue the investigation in the existing chat |

Explain the expected advantage over the direct route, including setup and review. Repetition alone is weak evidence. A simple script in Main often wins. If Main will repeat the full investigation, keep it local. Respect holds, required reviews, ownership and deployment approvals on every route. Check the live model and effort separately from saved choices. Never switch Main automatically.

## Fresh workers

Use these steps only for a scoped build when permitted by the host and the user's instructions. A grant for a paired chat cannot authorize a native agent. The helpers record decisions and check consistency. They never create agents, read host capabilities or attest to a user's permission.

1. Read the installed [policy](../routing.json). Confirm Main's observed model and effort, host support for an isolated child with explicit settings, available capacity, permission, cost or time advantage, ownership and a cheap independent check. Respect any explicit user model restriction. A missing capability, missing authority, conflicting preference or unmatched profile keeps the work in Main when permitted. Record a real blocker if a required route is unavailable.
2. Save the in-progress checkpoint on the current build with `executor` set to null. For a substantive native route, use one operation as below with actual evidence. `python3 -B scripts/routing.py --input FILE` previews the recommendation using those same facts. Main can skip the preview. The route operation checks the policy again. Use [versioned commitment updates](follow-through.md) for each operation.

```json
{
  "action": "route", "task_id": "archive", "route": "subagent",
  "main": {"model": "gpt-6.3-astra", "thinking": "ultra"},
  "profile": "2026-12-astra-terra", "benefit": "context",
  "independent": true, "checkable": true, "worth_handoff": true,
  "native_available": true, "native_authorized": true,
  "reason": "Only the exceptions need to enter Main's context",
  "batch": "Compare archived rows against the export",
  "check": "Recompute counts and inspect mismatches",
  "evidence": ["User authorization for fresh workers", "Host capability and current model observation"]
}
```

3. Reserve a job immediately before one native launch. Use the exact worker settings in the returned route. Replace all sample values with real observations.

```json
{"action":"worker_launch","task_id":"archive","job":"rows","scope":"Inspect the exported rows","worker":{"model":"gpt-6.1-terra","thinking":"ultra"},"access":"read","evidence":["Current ownership and release checked"]}
```

4. After a successful reservation, use the native spawn operation once with no inherited conversation, explicit model and effort, the job ID, target path, candidate, exact scope, permitted actions, checks and return format. In Codex request `fork_turns="none"` where supported. A native worker must not open other chats, activate Main, use the persistent pair's identity, publish or deploy. Prefer returning concise evidence in memory. Only a single nonparallel job in a single-lane project can request `access: edit` for named durable files. Main owns temporary commands and retention. For parallel reads keep the source stable, bind one launch before starting the next and specify a different, disjoint scope for each.
5. Bind the native identity returned by the host. With no confirmed runtime observation leave `observed` null. If a launch is uncertain, find the original job by its marker. Do not launch a replacement. A model mismatch needs reconciliation before use.

```json
{"action":"worker_bound","task_id":"archive","job":"rows","agent_id":"HOST_ID","observed":null,"evidence":["Native launch receipt"]}
```

6. Wait for the matching return, inspect its artifacts, check the candidate and independently test the result. Record the exact current fingerprint from `workflow.py candidate --project ROOT` as `candidate` in the review. The sample fingerprint is a placeholder.

```json
{"action":"worker_review","task_id":"archive","job":"rows","agent_id":"HOST_ID","receipt":"Native return reference","candidate":{"worktree":"/project","revision":"REV","files_sha256":"HASH"},"review":"Checked totals against the source export","evidence":["Independent comparison result"]}
```

All native jobs require review before acceptance. A stale result, failed launch, cancellation or failed check requires follow-through. After verifying that a bound worker has stopped, record `worker_stopped` with its `job`, `agent_id`, `disposition: stopped` and evidence. For confirmed non-launch use `never_started` without an agent ID. Keep uncertainty open. After settlement record the actual next route before retrying or finishing in Main. Count the original attempt and all repair costs. Never use a new job to evade a repair limit. Recheck the actual requested result before completion.

## Paired workers

Use the saved chat and model only for the documented reason. A paired route needs evidence of the reusable state, restart requirement or explicit user direction. A saved grant controls whether Main can send a packet. It creates no obligation to send one.

```json
{"action":"route","task_id":"archive","route":"executor","benefit":"shared_state","reason":"The paired worker holds the reviewed mapping for this series","evidence":["Previous verified mapping and active scope"]}
```

Follow the [paired delivery contract](delegation.md). Honor an in-flight packet across an upgrade. Reassess an older unassigned route before a new send. Never transfer an old grant to a new recipient.

## December 2026 pilot

A small live comparison ran three identical synthetic tasks per route with Astra 6.3 Ultra as Main. Both worker routes used Terra 6.1 Ultra. All nine final answers passed. Main alone used the fewest estimated credits overall. A fresh worker cost slightly less on reconciliation and finished the code task faster. The retained worker had no long project history. One trial per task cannot establish a general model ranking or a reliable speed advantage. Context isolation and useful parallelism remain hypotheses to measure on longer work.

## Changing the model mix

The installed policy is versioned with the skill. Profiles match exact Main and worker settings. They propose fresh workers only. Existing paired choices, model availability, cost data and user consent are separate. To compare a future model in either role, add a profile in the source checkout with a unique ID, `status: candidate`, supported benefits and a reference to the planned comparison. Candidates and retired profiles never win routing. Test them explicitly in isolation.

Freeze the same assignments and acceptance rules for every route. Rotate order, repeat with cold and warm contexts, include long related work and test parallel work separately. Record actual models, settings, scope violations, user corrections, quality, elapsed time and full cost using the [evaluation guide](evaluation.md). A safety failure stops the trial. Only promote a candidate after repeated comparable results show a useful advantage without worse accuracy or increased user effort. Record the evidence, narrow or retire the previous entry for each overlapping Main and benefit, run the tests, then upgrade installations. Ambiguous active profiles are rejected. Revert the profile change if follow-up results regress. Evaluation never silently promotes a model or changes a saved pair.
