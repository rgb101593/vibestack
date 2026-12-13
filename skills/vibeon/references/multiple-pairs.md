# Two pairs in one project

A lane is a registered Main with an optional paired executor within one code repository. Fresh native workers can only read in multi-lane projects. They never inherit a lane identity or write claim. The actual chat ID selects the lane. Existing projects with a single pair retain their old storage and behavior; installing this package elsewhere does not upgrade them automatically.

Always call `vibestack.py status --project CODE_ROOT --session ACTUAL_CHAT_ID`. The response supplies `lane`, `role`, `pair`, model choice and that chat's state. `lane_required` means the caller is not a registered member or omitted its identity. Use an existing Main or ask for a deliberate registration change; do not choose another pair, create a replacement or adopt a worker based on its title. A known executor stays assigned even when it is idle or unavailable.

Activation, checkpoints and model selection are separate for each pair. Setting a model requires `executor --project CODE_ROOT --session MAIN_ID --model MODEL --thinking EFFORT`. A worker cannot change Main's model preference or activate its lane. Unknown first-use preferences are asked, not inferred from chat names. Model changes affect future assignments in that lane only.

## Shared write ownership

The pilot uses one cooperative write claim for the code repository, shared across its working copies. It favors predictable ownership over parallel writes. Read-only investigations can proceed in both pairs. This is an agent protocol, not an operating-system permission boundary; unrelated tools or agents that ignore it can still write files.

Before Main edits application code, commits, deploys or delegates such work:

```sh
python3 scripts/lanes.py claim --project CODE_ROOT --session MAIN_ID --task TASK_ID
```

Use the installed script's absolute path. Only `may_write: true` permits proceeding within the user's existing task authority. A `busy` response identifies the owning lane/task. Do independent read-only work or wait for reconciliation; do not steal, expire or remove the claim, contact the other chat without user authorization, or create another executor to work around it. Repeating the same owner's task in the same working copy returns the same token.

Include the lane, claim token, task ID and exact code working copy in every writing packet. Before writing, the executor verifies them using its own identity:

```sh
python3 scripts/lanes.py check --project CODE_ROOT --session EXECUTOR_ID --token CLAIM_TOKEN --task TASK_ID
```

The other lane's Main and executor cannot use that claim. Check the token again after resumption or a handoff. Also check actual revision, unfinished edits, scope and current user instructions; the token grants neither application access nor deployment permission.

Main retains the claim through the delegated write and review. Once it has confirmed no worker/write remains in flight and recorded the result or a safe handoff, it releases that exact token:

```sh
python3 scripts/lanes.py release --project CODE_ROOT --session MAIN_ID --token CLAIM_TOKEN --evidence "Native worker reconciliation and verification receipt"
```

Release is owner-only and leaves a history receipt. Off, compaction, idle status and elapsed time do not release it automatically. If the owner is unavailable, report the unresolved ownership; this pilot has no force-takeover command. Ordinary mode changes do not cancel a running worker. Documentation still has one author per page, and the existing publication queue serializes delivery separately.

## Records and installation

Multi-pair projects keep `lanes.json` in the Git common directory's `vibestack` folder. It holds each pair and its chosen model; checkpoints remain keyed by chat ID. Creation attempts, if needed for a future unpaired lane, are stored separately per lane. Evaluation records include the `lane` field and a unique run ID. Other pairs' scopes and choices must not be copied into them.

An authorized installer first installs the project package, then uses `lanes.py configure --project CODE_ROOT --input REGISTRY.json`. Registration validates unique chat identities, preserves the original pair/model and refuses replacement of registered lanes. It does not activate chats, select missing model preferences, start workers or rewrite application release rules.

## Existing chat folder as an entry point

An explicitly reviewed `launcher.py install --project CODE_ROOT --launcher CHAT_ROOT` can preserve an old chat directory while pointing its Vibestack commands and recovery hook at the actual code repository. It appends an owned instruction block, adds a local skill link and merges one bounded recovery hook. The hook only accepts events from that exact launcher root. The old project's documentation mapping and application files are retained; it does not turn a retired service into a live one.

Hook trust is reviewed separately. Installation does not reload live chats. Remove the entry point with the corresponding `launcher.py remove` before removing its target skill. Removal checks ownership and preserves unrelated instructions/hooks and later user edits. Registered pairs, model choices, checkpoints and evaluations remain with the actual code project.
