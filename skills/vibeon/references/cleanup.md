# Task scratch and seven-day cleanup

Use one private scratch directory for expendable work on a task in project or errand mode. Main and the registered executor share it. Store permanent scripts in the repository, deliverables at their agreed destination and publication or rollback evidence in its existing durable location.

## During work

In either work style, Main allocates scratch when an active task in the commitment ledger needs it and its build scope is authorized. From the enrolled skill’s scripts directory:

```sh
python3 -B scratch.py allocate --project "$PROJECT" --session "$MAIN" --task "$TASK"
python3 -B scratch.py run --project "$PROJECT" --session "$SESSION" --task "$TASK" -- your-command arguments
```

The allocation prints the absolute task directory. The run command starts there and holds the task lock until its foreground process finishes. For a command targeting source files, pass their project paths explicitly. Avoid detaching writers from a supervised command. Keep scratch active for asynchronous work and for tools that write directly to the returned path until their actual completion. An executor can run a command here once its current packet for this task and worktree has recorded delivery and is sent or running.

## At closeout

Main saves the requested outputs and resolves outstanding worker and publication dependencies. For a managed task use the `scratch_confirm` ledger operation and the normal `done` transition. A closed task without confirmation keeps its files. An interrupted closeout can be retried. Reopening the commitment cancels expiry before work proceeds. A later confirmed close starts a fresh seven-day period. Turning the stack off, app restarts and the age of an existing file do not start expiry.

```json
{"action":"scratch_confirm","task_id":"example","outputs_durable":true,"no_dependent_worker":true,"no_pending_publication":true,"evidence":["Result saved in the accepted deliverable."]}
```

Main can run `scratch.py keep` with the same project, session and task options to retain a folder indefinitely. Use `scratch.py release` and confirm the finished task again to start a fresh retention period. Avoid placing shared dependencies in one task’s scratch folder. If a later task needs an artifact, move it to a durable location first.

## Host operation

The macOS user LaunchAgent runs at **03:15 local time** and when loaded. The next eligible sweep removes a directory after seven elapsed days. A sleeping or logged-out machine can delay a sweep. The job reads its private store in Application Support, so the pilots’ project folders and chats can remain closed.

```sh
python3 -B cleanup_host.py setup --project /path/to/enrolled/project
python3 -B cleanup_host.py sweep
```

Setup takes repeated project options, registers the existing Main lanes, and preserves other enrollments. The first setup may specify a dedicated empty private directory with `--root`. The default is `~/Library/Application Support/Vibestack Cleanup/scratch`. The preview returns eligible task IDs and logical file bytes. The scheduled job runs `sweep --apply` and replaces one short aggregate result in `last-sweep.json`. Logical bytes describe files removed. APFS snapshots, clones and metadata affect the disk space recovered.

The cleaner checks task and lock identity under the lock. It skips held or active work and unsafe trees, including Git metadata, links and mounted directories. A partial filesystem failure retains the task record for a later retry. Existing files outside this owned store remain subject to a separate read-only preview and the owner’s explicit selection of exact paths.

To pause the daily service, use `launchctl bootout gui/$(id -u)/org.vibestack.cleanup`. Re-run setup to load it again; `keep` is the persistent choice for retaining an individual task.
