# Adoption and continuity at a turn boundary

Installation, native hook delivery, Main acknowledgement and correct behavior are separate evidence.

At each active turn, before project work (including after compaction/resume), read the current installed skill and run:

```sh
python3 -B .agents/skills/vibeon/scripts/adoption.py inspect --project PROJECT --session ACTUAL_CHAT_ID
```

Reconcile the returned actual working copy, installed release, mode/style, current scope, checkpoint, executor identity and outstanding commitments against the latest user instruction. For a worker, the current `registered_assignments` supersedes a stale worker checkpoint; reconcile the actual packet and current authority before acting, and report conflicts. If the task differs, retain older unfinished commitments and identify the newly authorized task. For missing ledgers, reconstruct only obligations confirmed by available current evidence; report uncertainty rather than importing an old transcript. Follow the recovery procedure to checkpoint before execution, not just at closeout.

After that reconciliation, acknowledge using the returned token and a concise evidence reference:

```sh
python3 -B .agents/skills/vibeon/scripts/adoption.py acknowledge --project PROJECT --session ACTUAL_CHAT_ID --token TOKEN --evidence 'Current user turn and checkpoint reconciled; pending work retained'
```

A changed release, working copy, pairing, saved mode/scope/checkpoint or commitment version invalidates that acknowledgement. Inspect again if the acknowledgement fails. It does not authorize execution or prove that the model understood the files. Do not acknowledge on another chat's behalf during installation.

The existing UserPromptSubmit hook now supplies recovery context on ordinary active turns. Off sessions stay off; unknown chats and child-agent payloads are ignored. Workers recover only registered assignments. SessionStart covers startup/resume/compact. These remain cooperative instructions, not a tool-execution firewall.

A native session that cached no hooks cannot receive an update through a hook it never loaded. Mark it **awaiting safe reload**, not adopted. Do not interrupt it. At its next user-selected safe boundary, explicitly read the current installed skill and run the reconciliation above; reload the chat/app only when safe if automatic hook delivery remains absent. Fresh-session hook delivery must be verified independently. A receipt alone never proves hook delivery, automatic compaction or restart behavior.

Before closeout run the `pre-report` check described in [follow-through](follow-through.md), then reconcile the actual GitHub issue, outstanding reader obligations and any overlapping commitments. Report **done; still owed; verification; documentation; issue/release state**. Preserve ready-to-report through delivery. Do not turn completion of one request into permission to start another.
