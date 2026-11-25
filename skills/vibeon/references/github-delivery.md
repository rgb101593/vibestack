# GitHub issues and delivery

Record substantive bugs, regressions and blocked work in the project's actual GitHub repository. Search existing issues first and reuse the same issue for retries of one problem. Do not create issues for trivial exchanges or copy private chat transcripts, credentials or company details into a shared repository.

Before implementation, record the symptom, expected behavior, reproduction/evidence, bounded scope and acceptance criteria. Link the issue in the commitment ledger with an `issue` operation containing `task_id`, `url`, `state: open` and evidence. If GitHub or a repository is unavailable, retain a local pending obligation and state the blocker; do not invent a remote issue or choose a repository for the user.

The fix PR or commit links the issue. Record the cause, solution, exact tested revision, checks and their results, independent review scope, documentation state and deployment state. Resolve only after the stated acceptance criteria are met. A merge or passing unit test alone is not production verification. Leave unresolved native/lifecycle claims open. Record `state: resolved`, a concrete `resolution` and evidence in the ledger after inspecting the issue's final state. The helper records receipts; it does not contact GitHub or independently validate supplied evidence.

Use automatic CI for the project's applicable tests on PRs and main pushes. Reuse its existing scripts, lockfiles and checks; do not install a generic pipeline that bypasses project gates. Keep CI credentials least-privileged. Distinguish local passing tests, hosted CI, merge, deployment and runtime verification. Preserve every existing deployment approval, environment protection and release rule. A CI failure blocks acceptance. Routine documentation publication retains its separately authorized rules.

For projects without hosted CI, propose the exact offline checks from their actual release workflow before adding application pipelines. Vibestack's own workflow runs its isolated Python suite automatically and deploys nothing. Never close unrelated old issues or backfill historical evaluations automatically.
