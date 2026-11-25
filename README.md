# Vibestack

**Vibestack is an opt-in Codex skill that takes a request in plain English through planning, implementation, review, release tracking and documentation.** You work in your existing project chat, called **Main**. Main can hand a well-defined piece of work to a second agent, then check the result before reporting back.

It’s built for people who ship software with coding agents. You describe the outcome and how you’ll know it works. Main keeps track of the decisions, the evidence and the loose ends you’d otherwise find next week.

**Private community preview.** The original workflow was piloted across six projects, including Vibestack itself. This edition ships the Codex skill, Python helpers, optional hooks and tests. [Setup guide](docs/setup.md) · [Workflow skill](skills/vibeon/SKILL.md) · [Community release design](docs/shareable-release.md)

## Why Vibestack

Coding agents are quick to produce changes. Someone still has to decide the scope, notice when a test passed for the wrong reason, remember that the help page describes last month’s behavior and check what actually shipped. Vibestack gives that work a home in the chat where you requested the change.

For a broken link, that can be as simple as fixing it and opening the destination. For a feature like CSV export, you might ask Main to plan the change, delegate the implementation, compare the download with the on-screen rows, and update the help page. If the code is merged and deployment is still waiting for approval, that’s what the completion report should say.

## The workflow

```mermaid
flowchart TD
    R["State the outcome and how to check it"] --> P["Plan or investigate in Main"]
    P --> A{"Has the user authorized the work?"}
    A -->|Still planning| F["Return findings or a proposed plan"]
    A -->|Yes| W{"Who should do the work?"}
    W -->|Small change or judgment call| M["Main works directly"]
    W -->|Bounded and checkable| E["Executor carries out the assignment"]
    M --> V["Main checks the change and the evidence"]
    E --> V
    V -->|Needs another pass| W
    V -->|Accepted| C["Check release and docs, then report what is done or pending"]
```

For a substantive bug, Main links the GitHub issue to the fix and its acceptance checks. The project’s CI and deployment approvals still apply. For a scheduled job, passing tests, deploying the fix and observing the first successful run are three different facts. Main reports which ones it has verified. [Task closeout](skills/vibeon/references/follow-through.md) · [GitHub issues and delivery](skills/vibeon/references/github-delivery.md)

## Main and executor

| Responsibility | Main, the chat you work with | Executor, the second chat you choose |
| --- | --- | --- |
| Decisions | Owns the scope and plan. Brings consequential choices to you. | Flags anything that changes the agreed approach. |
| Execution | Handles small fixes directly and assigns work with a clear boundary. | Implements a scoped change, investigates a file set, runs checks or drafts docs. |
| Verification | Inspects the actual change, test output and user-visible result. | Returns the work, the checks it ran and any limitations. |
| Completion | Reports what shipped, what was documented and what’s still open. | Hands back the result and identifies unfinished work. |

You choose the executor’s model and reasoning level. Main reuses the registered chat across tasks or, on an authorized build, can create one when requested and supported. A model suited to repetitive work can handle a large test or editing pass while Main handles decisions. If a project has multiple pairs, each keeps its own task state and coordinates writes to overlapping files. [Delegation](skills/vibeon/references/delegation.md) · [Multiple pairs](skills/vibeon/references/multiple-pairs.md)

## Explicit activation

Install Vibestack in the project you want to try. It starts off. On first activation, Main reuses existing choices and asks about anything missing, including where documentation lives and which executor model and reasoning level to use. [Setup and removal](docs/setup.md)

| In your Main chat | What happens |
| --- | --- |
| `/vibeon` followed by an idea or question | Start planning or investigating. |
| `/vibeon build <task>` | Carry out the agreed, scoped project work. |
| `/vibeon errand` alone or with a question | Switch to errand style and stay in planning. |
| `/vibeon errand <clear change>` | Make one small-to-medium change and verify it. |
| `/vibeon project` | Return to normal project planning. |
| `/vibeoff` | End activation and stop new delegation. Main accounts for work already in flight. |

Project style suits multi-step work. Errand style suits requests like `/vibeon errand Fix the broken link on the help page and check that it opens.` The chat keeps that style after the errand, and you give each new task its own scope. Codex’s native skill invocation is `$vibeon`. The optional prompt hook recognizes `/vibeon` as typed text in an existing chat. [Errand workflow](skills/vibeon/references/errands.md)

## Built around existing skills

Main uses the project’s own skills for debugging, design, testing and review. A short checkpoint records the current task, completed work and next step. With the recovery hook installed and trusted, a resumed chat can pick up the assignment after a restart or context compaction. On a configured Mac, the optional cleaner can remove a task’s registered temporary files seven days after confirmed closeout, once its outputs are saved and its dependencies cleared. [Recovery](skills/vibeon/references/recovery.md) · [Seven-day cleanup](skills/vibeon/references/cleanup.md)

## Documentation that follows the work

Each project can keep its living documentation in the repository or in a central workspace it already uses. Vibestack keeps its own [project notes](vault/INDEX.md) in this repository. When behavior changes, Main identifies the affected instructions, the selected executor drafts from the evidence, and Main checks the meaning against the actual result.

Routine updates can publish unattended after review if the project has a configured publisher. Main queues the accepted revision, and the reader copy is checked before the update is marked complete. A new business rule, conflicting evidence or an access change stays pending for a decision. [Documentation workflow](skills/vibeon/references/documentation.md) · [Optional publisher](skills/vibeon/references/publishing.md)

## Evaluation and existing projects

A task has two questions at the end. Did the change work? Did the agents follow the agreed process? For substantive work, Main records the expected and observed outcome, the version checked, supporting evidence and any rework. Cost estimates include Main, the executor, review and retries. Missing usage stays unknown. A savings claim needs a credible comparison with similar work at the same quality. [Evaluation guide](skills/vibeon/references/evaluation.md)

To try Vibestack on an existing project, keep its current skills and release rules, reuse an established executor if you have one, and start with one errand you can verify yourself. Then try a longer task, resume it in the same chat and check whether Main can tell you exactly where it left off. [Adoption and continuity](skills/vibeon/references/adoption.md)

## First shareable release

Codex is the working integration today. The proposed portable edition would let each project choose its agent environment, issue tracker, documentation destination and verification tools. Native adapters for other environments still need implementation and testing. You can run the current isolated suite from the repository root with `python3 -B -m unittest discover -s tests`. [Release design and acceptance criteria](docs/shareable-release.md)

## Influences

- Task-specific handoffs draw on [pstack](https://github.com/cursor/plugins/tree/main/pstack).
- Checking what the user actually experiences draws on [gstack](https://github.com/garrytan/gstack).
- Systematic debugging and verification draw on [Superpowers](https://github.com/obra/superpowers).
- Recording lessons that prevent repeat mistakes draws on [Compound Engineering](https://github.com/EveryInc/compound-engineering-plugin).
