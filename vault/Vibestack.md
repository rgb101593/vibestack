---
id: VIBESTACK
title: Vibestack
lifecycle: pilot
verified: 2026-12-12
evidence: []
dependencies: []
---

# Vibestack

Vibestack helps a builder carry an agreed task through execution, review and a check of what people actually see. Main owns the result. A second agent can take a bounded assignment and return its work for review.

All code and documentation updates go to `rgb101593/vibestack`. The original beta is archived as a restart point. Vibestack is being adapted for use on any coding-agent platform. Each project chooses its models, repository, issue tracker and documentation tools. The release ships the first integration for Codex, including Python helpers, optional hooks and isolated tests. Native integrations for Claude Code and other hosts still need implementation and testing.

For an authorized task, Main hands repetitive work to the selected executor and respects any project-designated specialist. At the first eligible handoff, the user can allow routine work for this project and pair, authorize just this task, or choose to be asked each time. With standing permission Main sends eligible offline work directly after checking availability. On a mixed task, the worker can run repeatable tests or prepare the factual draft while Main retains the production decision and final verification. Main reviews the returned work and verifies the result on the surface the user asked about before saying yes or done. A side question gets a progress reply, then Main resumes the same authorized task and worker assignment. An explicit pause or change of scope takes precedence.

One `/vibeon` covers small fixes and longer projects. The old `errand` and `project` spellings still work. Questions stay in planning, and a clear instruction to execute gives Main its scope. Before asking you to clear a blocker, Main checks the required client, account or source and records the result for that task.

For a longer build, Main can use Codex Persistent mode with GPT-6.3 Astra. Codex controls continuation. Vibestack records one task and its stop condition. A side question resumes that task. Two failed repairs of the same finding stop further retries. A hold, changed scope or different working copy requires reconciliation before delegation. Routine permission requires a recorded user choice for that pair. The executor stays on its chosen model. [Recovery and limits](../skills/vibeon/references/recovery.md)

On enrolled projects, routing substantial work prepares one temporary folder per task. A verified closeout can start seven-day retention in the same step. Main can keep the folder instead. A late change restarts the wait. Idle tasks and possible leftovers outside managed storage go to review. Old folders with uncertain volume identity stay protected. An individually approved migration keeps the files and clears any deadline. [Cleanup procedure](../skills/vibeon/references/cleanup.md)

See the [setup guide](../docs/setup.md), [workflow overview](../README.md), [skill](../skills/vibeon/SKILL.md) and [release design](../docs/shareable-release.md). The project keeps accepted high-level documentation in this folder. When a change affects an instruction, review it against the running system and check the published copy.
