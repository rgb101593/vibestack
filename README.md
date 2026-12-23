# Vibestack

**A development workflow for people who build software with coding agents.** Give one agent the outcome you want. It keeps track of the work, chooses when to bring in help, checks what actually reached the user and updates the instructions people rely on.

[Set up the Codex pilot](docs/setup.md) · [Read the skill](skills/vibeon/SKILL.md) · [Explore the workflow](vault/Vibestack.md) · [Run the tests](#verify-the-installation)

You ask for a CSV export of the filtered table. The agent builds it. The tests pass. You click **Download** and get every row in the database.

Vibestack makes that last click part of the job.

The agent you talk to is called **Main**. For the export, Main should open the page, apply a filter, download the file and compare it with the visible rows. If Main can only check a local build, you should know exactly which build passed and what still needs checking in production.

## Install in one command

Open a terminal at the root of the project where you want Vibestack. You’ll need macOS or Linux, Git, curl, Python 3.9+ and a repository with at least one commit. [Review the installer](install.py) before running code from GitHub.

```sh
curl -fsSL https://raw.githubusercontent.com/rgb101593/vibestack/main/install.py | python3 -I -B -
```

The guide fetches the current GitHub main branch in a temporary folder. It reads the Main chat ID from Codex when available. Otherwise, ask the target chat for its `CODEX_THREAD_ID` and paste it into the prompt. Choose which hooks to add, confirm the target and wait for **Self-test passed**.

Open that chat and type `$vibeon`. For `/vibeon` and automatic recovery, choose both hooks and review project and hook trust in Codex. A fresh installation starts off. No account credentials, second chat or background services are required.

[Installing from inside a Codex chat, an existing clone or a reviewed revision](docs/setup.md)

## Try it on one small fix

Vibestack ships as a **Codex skill**, Python helpers and optional project hooks. Start with a disposable Git project that has a broken local link. After setup, send this in the registered Main chat.

```text
$vibeon Fix the broken help link on the settings page.
Open the destination and check that it shows the right article.
```

A useful reply names the link, where it goes now and what Main saw when it opened the page. A one-line fix can stay in that single conversation.

| In your registered Main chat | What happens |
| --- | --- |
| `$vibeon` or `/vibeon` | Start planning. A question or idea stays in planning. |
| `/vibeon Fix the export and compare it with the filtered table` | Authorize that bounded change and its checks. |
| `/vibeon build <task>` | Give an explicit build instruction. |
| `/vibeon errand` or `/vibeon project` | Older spellings for the same workflow. Both accept a task. |
| `/vibeoff` | Stop new workflow work. Main accounts for anything already running. |

`$vibeon` is the native Codex skill invocation. The optional trusted prompt hook recognizes a leading `/vibeon` in chat text, including in an existing chat. Installation leaves the workflow off. On first use, Main asks where documentation belongs if the project has no mapping. A second chat is optional.

## What happens between the request and “done”?

```mermaid
flowchart TD
    A["Describe the outcome"] --> B["Main checks scope, existing work and project rules"]
    B --> C{"Authorized to build?"}
    C -->|Planning| D["Return findings or a proposal"]
    C -->|Yes| E{"Who should do the work?"}
    E -->|Default| F["Main works directly"]
    E -->|Independent batch| G["Fresh subagent"]
    E -->|Continuity| H["Existing paired worker"]
    F --> I["Main checks the result the user asked for"]
    G --> I
    H --> I
    I -->|Needs work| J["Repair within scope or explain a verified blocker"]
    I -->|Verified| K["Check release, documentation and cleanup"]
    K --> L["Report what shipped and what remains open"]
```

- **Before changing anything**, Main checks the current working copy, open commitments, relevant documentation and project-specific instructions. Your existing debugging, design, testing and release procedures still apply.
- **When a side question comes up**, Main answers it and continues the original task unless you changed direction or asked to pause.
- **When something looks blocked**, Main checks the specific account, client or resource the task requires. If the check is inconclusive, the report says so.
- **Before reporting success**, Main checks the requested outcome. A merged fix, a deployed fix and the first successful scheduled run are three separate facts.

For substantive bugs in a GitHub project, Main links the issue, fix and acceptance evidence. The project's CI checks and deployment approvals stay in place. [Task closeout](skills/vibeon/references/follow-through.md) · [Issues and delivery](skills/vibeon/references/github-delivery.md)

## When is a second agent worth it?

Giving a small job to a second agent can take longer than doing it. Main still has to explain the work, wait for a result and check the answer. **Main handles ordinary development by default**, including substantial work when keeping it together is more efficient.

| Route | Good fit | What Main checks |
| --- | --- | --- |
| Main alone | A focused fix, a decision, a short guide or a batch one script can handle | The changed behavior and user-facing result |
| Fresh subagent | A large independent comparison, a noisy log review or parallel read-only checks | Scope, model, worker identity, returned work and the acceptance check |
| Paired executor | A sequence of jobs that reuse working state, a restart-sensitive task or your explicit request | The existing chat, permission, delivery receipt, current assignment and result |

A designated project specialist keeps ownership of their part. Parallel reads need separate scopes and a stable source. One owner controls each shared writable resource.

A fresh worker gets a bounded assignment without inheriting the whole conversation. A paired worker keeps its existing chat and selected settings. You can authorize routine work for that pair, approve just one assignment or choose to be asked each time. Standing permission stays with the named pair. Creating a dedicated chat requires an explicit request and a model choice.

The helpers track assignments. Main uses the host’s tools to start or contact workers when authorized. If delivery is uncertain, Main reconciles the existing assignment before sending anything else.

[How routing works](skills/vibeon/references/routing.md) · [Paired delivery](skills/vibeon/references/delegation.md) · [Multiple teams in one repository](skills/vibeon/references/multiple-pairs.md)

## Models change. How does Vibestack keep up?

The current [routing profile](skills/vibeon/routing.json) pairs **Astra 6.3 Ultra** as Main with **Terra 6.1 Ultra** for a suitable fresh assignment. You choose Main in the host. The profile checks for an exact match and never switches your model. A project can use a different Main and keep working directly.

We tried three identical tasks with Main alone, a fresh worker and a separate worker chat. All nine final results passed. Main alone had the lowest total estimated cost and shortest combined time. The fresh worker saved a little on record reconciliation and finished the code fix faster. That small test informed the default. It leaves plenty to learn about long-running, related tasks.

A new model can enter as a **candidate** for a particular kind of work. Benchmark it on the same inputs, include review and retries, then activate the profile only where the results justify it. A candidate cannot take live work automatically. Existing paired model choices survive an upgrade.

[Benchmark method and profile changes](skills/vibeon/references/routing.md#changing-the-model-mix)

## What keeps a green check honest?

A scheduled export can finish on time and still leave yesterday’s file in the shared folder. Main records the expected destination, format and local date, then opens the file where the reader gets it. A mismatch keeps the result partial. For recurring reports, Main can also compare the dates, column order, zeroes and subtotals. A matching grand total alone can hide missing rows.

Vibestack compares the requirements with the readback Main supplies. The helper can catch a mismatch. Main still has to open the correct client or file and provide trustworthy evidence.

## Picking up where you left off

Each task has its own local record. Once the work and its dependencies settle, the task moves out of the active list. You can reopen it under the same ID. After seven days, a later update trims repeated history while keeping the final evidence and worker identities.

Before a substantial assignment, Vibestack checks the installation, task storage and any required worker access. A failed registration leaves the previous checkpoint in place. Main gets a recovery instruction before dependent work continues. [Storage, health and recovery](skills/vibeon/references/follow-through.md#check-the-workflow-before-execution)

For longer work, Main keeps a compact checkpoint with the task, completed steps, evidence, outstanding assignments and next action. The trusted recovery hook can restore that context after compaction or a restart. Main checks it against the latest instruction before continuing. A worker's old reply cannot stand in for the current result.

On a supported Codex client, you can use native Persistent mode for a longer build. Give Main an explicit stopping point.

```text
/vibeon Check all twenty help links. Fix broken local targets.
Stop after verifying the rendered pages. Leave publication to me.
```

Codex controls continuation. Vibestack records the stop condition, respects holds and approvals, and stops automatic repair after two unsuccessful returns for the same finding. Workers receive only their assignments. [Recovery and limits](skills/vibeon/references/recovery.md)

## Documentation that follows the work

Keep living documentation in the project or in a shared workspace. Markdown in an Obsidian vault is one option. Vibestack’s own [project notes](vault/INDEX.md) live here in the repository.

Main follows your project's writer and review rules. It can draft a short update directly or assign a larger batch. Main checks each changed claim against current evidence and checks what the reader can actually see. A guide waiting for upload remains pending.

The optional publisher can deliver an accepted Git-backed documentation package to a configured Dropbox folder while chats are idle. It verifies the files after delivery. Main checks the meaning of the changed instructions in the reader copy. Other destinations use the project's own process.

[Documentation workflow](skills/vibeon/references/documentation.md) · [Optional publisher](skills/vibeon/references/publishing.md)

## Where do all those temporary files go?

On an enrolled Mac, disposable work goes into a managed task folder. Main checks that useful outputs are saved and no worker or publication still needs the files.

| File type | Cleanup rule |
| --- | --- |
| Recognized compiler modules | Eligible immediately at verified closeout |
| Disposable scripts, logs and screenshots | Eligible after seven days |
| Report copies | Require a verified durable match, a separate seven-day wait and another match at removal |
| Originals, backups, unclassified files and explicit holds | Protected |

A late edit restarts the wait. The optional daily cleanup job runs without opening a chat. Files outside managed storage can appear in a preview, but the cleaner leaves them alone. [Cleanup, retention and preview](skills/vibeon/references/cleanup.md)

## How we measure success

The question is how much work it took to produce a result you could use. A high handoff count earns no points.

For substantive tasks, Main records the expected and observed result, evidence and model settings. The [outcome evaluator](skills/vibeon/scripts/outcomes.py) groups comparable assignments and reports first-pass quality, verified completion, elapsed time, rework, user interventions and Main's context usage.

**Cost per accepted outcome** includes failed attempts, handoffs, worker calls, Main review and repairs. The [cost helper](skills/vibeon/scripts/cost.py) uses supplied charges or usage and dated rates. Missing coverage stays visible. The package does not collect your bill or install a recurring review.

[Evaluation guide and record format](skills/vibeon/references/evaluation.md)

## Verify the installation

From the Vibestack checkout, run the isolated tests with Python 3.9 or later on macOS or Linux.

```sh
python3 -B -m unittest discover -s tests
```

The suite uses disposable projects and simulated host events. To check a real installation, run the small help-link task above and inspect the result. For an existing pilot, upgrade each enrolled working copy from the reviewed checkout.

```sh
python3 -B skills/vibeon/scripts/vibestack.py upgrade --project /path/to/project
```

An upgrade preserves the registered chats, preferences and task records. Each active chat reconciles the new release on its next applicable turn.

## Platform support

**Codex is the first working integration.** The workflow is designed around responsibilities that travel across coding agents. Each integration needs its own way to handle activation, model selection, delegation and recovery. Claude Code and other hosts are planned. The optional macOS cleanup service and Dropbox publisher have separate setup steps.

[Setup and removal](docs/setup.md) · [Cross-platform design](docs/shareable-release.md) · [Project notes](vault/INDEX.md)

## Influences

- Task-specific handoffs draw on [pstack](https://github.com/cursor/plugins/tree/main/pstack).
- Checking what the user actually experiences draws on [gstack](https://github.com/garrytan/gstack).
- Systematic debugging and verification draw on [Superpowers](https://github.com/obra/superpowers).
- Recording lessons that prevent repeat mistakes draws on [Compound Engineering](https://github.com/EveryInc/compound-engineering-plugin).
