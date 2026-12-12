# Vibestack

**Vibestack is a portable development workflow that takes a request from a plan to a checked result, with one coding agent responsible for the outcome.** That agent, called **Main**, can hand a well-defined task to an executor you choose. Main reviews the work, checks what actually reaches users and keeps the project’s documentation current.

It’s built for people who ship software with coding agents. You describe the outcome and how you’ll know it works. Main keeps track of the decisions, the evidence and the loose ends you’d otherwise find next week.

**Available for Codex.** We’re adapting Vibestack for use on any coding-agent platform. Codex is the first implemented integration. This edition includes its skill, Python helpers, optional hooks and tests. [Set up the Codex pilot](docs/setup.md) · [Codex skill](skills/vibeon/SKILL.md) · [Cross-platform design](docs/shareable-release.md)

## Try a small fix

[Set up the Codex pilot](docs/setup.md) in a throwaway project that has one broken local help link, then send `$vibeon Fix the broken help link and check that it opens.` in your registered Main chat. You should get back a short report naming the file it changed, the corrected link target, and a check showing the help page now opens without an error.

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

For a substantive bug in a GitHub project, Main uses the project’s GitHub tools to link the issue, fix and acceptance checks. The helpers record the evidence and can check the issue state before closeout. The project’s CI and deployment approvals still apply. For a scheduled job, passing tests, deploying the fix and observing the first successful run are three different facts. Main reports which ones it has verified. [Task closeout](skills/vibeon/references/follow-through.md) · [GitHub issues and delivery](skills/vibeon/references/github-delivery.md)

## Main and executor

| Responsibility | Main, the chat you work with | Executor, the second chat you choose |
| --- | --- | --- |
| Decisions | Owns the scope and plan. Brings consequential choices to you. | Flags anything that changes the agreed approach. |
| Execution | Handles small fixes directly and assigns work with a clear boundary. | Implements a scoped change, investigates a file set, runs checks or drafts docs. |
| Verification | Inspects the actual change, test output and user-visible result. | Returns the work, the checks it ran and any limitations. |
| Completion | Reports what shipped, what was documented and what’s still open. | Hands back the result and identifies unfinished work. |

Main sends repeatable batches, tests and docs drafting to your selected executor. When a specialist is designated, that specialist owns their part. Main keeps one-step fixes and independently reviews delegated work. At the first handoff you can allow routine work for that project and pair, approve just the current task, or ask Main to check each time. With standing permission, Main can send isolated tests or a factual draft straight to the executor while keeping the live change and final review.

In the Codex pilot, you choose the executor’s model and reasoning level. Main reuses the registered chat across tasks. If a project needs one, Main can create it through the host on an authorized build after you request it and choose the model. The setup helper records the attempt and checks the returned identity. If a project has multiple pairs, each keeps its own task state and coordinates writes to overlapping files. [Delegation](skills/vibeon/references/delegation.md) · [Multiple pairs](skills/vibeon/references/multiple-pairs.md)

## Explicit activation

You choose when to start the workflow. In the Codex pilot, install the skill in the project you want to try, then use the commands below in its registered Main chat. It starts off. On first activation, Main reuses existing choices and asks about any missing documentation location, executor model or reasoning level. [Codex setup and removal](docs/setup.md)

| In your Main chat | What happens |
| --- | --- |
| `/vibeon` followed by an idea or question | Start planning or investigating. |
| `/vibeon <clear change>` or `/vibeon build <task>` | Carry out the scoped work and check the result. |
| `/vibeon errand` or `/vibeon project` | Older spellings for the same workflow. Add a request or use them alone to plan. |
| `/vibeoff` | End activation and stop new delegation. Main accounts for work already in flight. |

For one broken link, Main can fix it and open the destination. For a batch of changes, it can split the work with your executor and check the return. If Main says something is blocked, it must check the specific client, account or source the step requires. Codex also accepts the native `$vibeon` invocation. An existing chat with the trusted prompt hook recognizes a leading `/vibeon`.

## Longer work with GPT-6.3 Astra

In Codex, choose GPT-6.3 Astra for Main and select **∞**. Check that the picker says **Persistent**. Give Main one request with a clear finish line, for example `/vibeon Check all twenty help links, fix broken local targets and stop after verifying the rendered pages. Do not publish.`

Already using Vibestack? On a supported client you can use `/persistent` with the request. Codex controls continuation. Vibestack remembers the task, evidence, next action, stop condition and any existing assignment. The executor stays on its selected model and gets only its bounded assignment. A pause, changed scope or required approval stops further work on the affected step. Persistent can increase usage. Use an ordinary turn for quick fixes. [Codex controls](https://learn.chatgpt.com/docs/long-running-work?surface=app) · [Recovery and limits](skills/vibeon/references/recovery.md)

## Built around existing skills

Main uses the project’s own skills for debugging, design, testing and review. The trusted recovery hook brings a saved checkpoint back into the chat after a restart or context compaction. Before continuing, Main or the executor must reconcile that checkpoint with the latest user instruction, open tasks and the current assignment, then acknowledge the installed release. The field review found a worker resuming an older task, which Main caught during review.

## What gets cleaned up?

On an enrolled Mac, Main and the executor share one task folder. Once Main verifies the result and closes the task, Vibestack can clear recognized compiler modules immediately. A daily job removes supported temporary scripts, logs and screenshots after seven days. Reports in the copies folder need a matching saved file and a separate seven-day wait. The job checks the match again before removal.

Originals, unclassified files, earlier unsorted folders and explicit holds stay protected. A late edit restarts the wait. No chat needs to stay open. The cleaner leaves chat history and files outside managed storage alone. [Recovery](skills/vibeon/references/recovery.md) · [Cleanup rules and preview](skills/vibeon/references/cleanup.md)

## Documentation that follows the work

Each project can keep its living documentation in the repository or in a central workspace it already uses. Vibestack keeps its own [project notes](vault/INDEX.md) in this repository. When behavior changes, Main identifies the affected instructions, the selected executor drafts from the evidence, and Main checks the meaning against the actual result.

Project-local Markdown can be verified in place. For unattended publishing, the adapter in this repo takes an accepted Git-backed documentation package and delivers it to a configured Dropbox reader folder. Main queues a reviewed release. A separately configured worker verifies the published bytes, and Main checks the changed instructions in the reader copy. Other destinations follow the project’s own publication process. A new business rule, conflicting evidence or an access change stays pending for a decision. [Documentation workflow](skills/vibeon/references/documentation.md) · [Optional publisher](skills/vibeon/references/publishing.md)

## Evaluation and existing projects

**Pilot status on November 25, 2026.** The November 24 field review covered five projects and six registered Main/executor pairs. Vibestack joined as the sixth project the next day. Its own evaluation covered installation and local documentation. At that check its Main was off and had no executor. Existing installations require an explicit upgrade. The automated tests exercise temporary projects and simulated hook events. A live Persistent run requires separate confirmation in Codex.

A task has two questions at the end. Did the change work? Did the agents follow the agreed process? For substantive work, Main records the expected and observed outcome, the version checked, supporting evidence and any rework. The cost helper calculates from task charges or from usage and rates you supply. A full comparison includes Main, the executor, review and retries. The field evaluation lacked a comparable Main-only baseline and complete task costs, so live savings remain unknown. The maintainer’s weekly pilot review is scheduled separately from project installation. [Evaluation guide](skills/vibeon/references/evaluation.md)

To try Vibestack on an existing project, keep its current skills and release rules, reuse an established executor if you have one, and start with a small fix you can verify yourself. Then try a longer task, resume it in the same chat and check whether Main can tell you exactly where it left off. [Adoption and continuity](skills/vibeon/references/adoption.md)

## Platform support

The cross-platform design keeps the same responsibilities for planning, delegation, review and closeout. Each project chooses its models, repository, CI, issue tracker and documentation tools. What varies is how you start the workflow, hand off work and recover context. An integration can use native commands, chat creation and checkpoint hooks where the host provides them. Otherwise those steps need a manual handoff or an explicit note that the capability is unavailable.

Claude Code and other coding-agent platforms are targets for this work. Codex is the only native integration shipped today. You can run its isolated suite from the repository root with `python3 -B -m unittest discover -s tests`. [Release design and acceptance criteria](docs/shareable-release.md)

## Influences

- Task-specific handoffs draw on [pstack](https://github.com/cursor/plugins/tree/main/pstack).
- Checking what the user actually experiences draws on [gstack](https://github.com/garrytan/gstack).
- Systematic debugging and verification draw on [Superpowers](https://github.com/obra/superpowers).
- Recording lessons that prevent repeat mistakes draws on [Compound Engineering](https://github.com/EveryInc/compound-engineering-plugin).
