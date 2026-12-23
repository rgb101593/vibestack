---
id: VIBESTACK
title: Vibestack
lifecycle: pilot
verified: 2026-12-22
evidence: []
dependencies: []
---

# Vibestack

Vibestack helps a builder carry an agreed task through execution, review and a check of what people actually see. Main owns the result. A second agent can take a bounded assignment and return its work for review.

All code and documentation updates go to `rgb101593/vibestack`. The original beta is archived as a restart point. Vibestack is being adapted for use on any coding-agent platform. Each project chooses its models, repository, issue tracker and documentation tools. The release ships the first integration for Codex, including Python helpers, optional hooks and isolated tests. Native integrations for Claude Code and other hosts still need implementation and testing.

The [guided installer](../docs/setup.md) registers a project’s Main chat, offers optional activation and recovery hooks, and checks the installed package and task storage. It can run directly from GitHub or a reviewed checkout. A new installation stays off until activation. Review trust in Codex and configure any background services separately.

For an authorized task, Main normally works directly. A fresh worker can take a batch with a concrete cost, context or time advantage and an independent check. A paired executor stays available when earlier working state or restart continuity matters. Its saved permission applies only to that pair. Project ownership and required documentation reviewers still apply. [Routing profiles](../skills/vibeon/references/routing.md) keep current model selections separate from the workflow. Unmatched models stay with Main by default. The [evaluation](../skills/vibeon/references/evaluation.md) compares verified outcomes, full cost, speed, rework, context and the number of user interventions. Main reviews the returned work and verifies the result on the surface the user asked about before saying yes or done. A side question gets a progress reply, then Main resumes the same authorized task and worker assignment. An explicit pause or change of scope takes precedence.

One `/vibeon` covers small fixes and longer projects. The old `errand` and `project` spellings still work. Questions stay in planning, and a clear instruction to execute gives Main its scope. Before asking you to clear a blocker, Main checks the required client, account or source and records the result for that task.

The workflow checks that Main can record work before a substantial build. A failed registration leaves the prior checkpoint intact. Main reconciles the failed task ID before continuing. Each assignment has a separate record. Settled tasks leave the active list, and a later update trims repeated events after seven days. Pending publications, open issues and unfinished workers stay visible. Reopen a settled task under its original ID.

For a client test, Main checks which client and account produced the result. For a recurring report, Main compares dates, layout, zeroes and subtotals against the original requirements. Scheduled delivery needs evidence from the intended destination for the expected local date and format. The helper checks recorded observations. Main remains responsible for inspecting the actual result. [Task records and readback](../skills/vibeon/references/follow-through.md)

For a longer build, Main can use Codex Persistent mode with GPT-6.3 Astra. Codex controls continuation. Vibestack records one task and its stop condition. A side question resumes that task. Two failed repairs of the same finding stop further retries. A hold, changed scope or different working copy requires reconciliation before delegation. Routine permission requires a recorded user choice for that pair. The executor stays on its chosen model. [Recovery and limits](../skills/vibeon/references/recovery.md)

On enrolled projects, new tasks separate compiler modules, disposable work and report copies. Verified closeout can clear recognized compiler modules immediately. The daily job removes supported temporary files after seven days. A report copy needs seven days after a matching local copy is verified and must still match at removal. A late edit restarts the wait. Active tasks, explicit holds, unclassified files and old unsorted folders remain protected. Main can review a folder without waking its executor. The cleaner never removes chats or files outside managed storage. [Cleanup procedure](../skills/vibeon/references/cleanup.md)

See the [setup guide](../docs/setup.md), [workflow overview](../README.md), [skill](../skills/vibeon/SKILL.md) and [release design](../docs/shareable-release.md). The project keeps accepted high-level documentation in this folder. When a change affects an instruction, review it against the running system and check the published copy.
