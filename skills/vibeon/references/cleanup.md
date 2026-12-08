# Task scratch and seven-day cleanup

Use one private scratch directory for expendable work on a task during authorized work. Main and the registered executor share it. Store permanent scripts in the repository, deliverables at their agreed destination and publication or rollback evidence in its existing durable location.

## During work

Main allocates scratch when an active task in the commitment ledger needs it and its build scope is authorized. From the enrolled skill’s scripts directory:

```sh
python3 -B scratch.py allocate --project "$PROJECT" --session "$MAIN" --task "$TASK"
python3 -B scratch.py run --project "$PROJECT" --session "$SESSION" --task "$TASK" -- your-command arguments
```

The allocation prints the absolute task directory. The run command starts there and holds the task lock until its foreground process finishes. For a command targeting source files, pass their project paths explicitly. Avoid detaching writers from a supervised command. Keep scratch active for asynchronous work and for tools that write directly to the returned path until their actual completion. An executor can run a command here once its current packet for this task and worktree has recorded delivery and is sent or running.

## At closeout

Before marking a task done or cancelled, Main settles its managed scratch. Use `scratch.py keep` to preserve files still needed by another worker, publication or user. Otherwise save durable outputs, check that no worker or publication depends on the files, record `scratch_confirm`, then close or cancel the task. The seven days begin at confirmed closeout. A task with no managed allocation needs no scratch decision. For an older closed or cancelled task, the same keep and confirm actions work after the fact. Reopening disarms the timer.

```json
{"action":"scratch_confirm","task_id":"example","outputs_durable":true,"no_dependent_worker":true,"no_pending_publication":true,"evidence":["Result saved in the accepted deliverable."]}
```

Main can run `scratch.py keep` with the same project, session and task options to retain a folder indefinitely. Use `scratch.py release` and confirm the finished task again to start a fresh retention period. Avoid placing shared dependencies in one task’s scratch folder. If a later task needs an artifact, move it to a durable location first.

Cancelling a task with a running worker preserves the assignment for reconciliation. The worker stops safely. Main verifies the native stop and any partial outputs before recording `settle_cancelled_packet` with the task, packet, thread, worktree, disposition (`stopped` or verified `never_sent`), review and evidence. A kept folder remains kept until explicitly released.

## Host operation

The macOS user LaunchAgent runs at **03:15 local time** and when loaded. The next eligible sweep removes a directory after seven elapsed days. A sleeping or logged-out machine can delay a sweep. The job reads its private store in Application Support, so the pilots’ project folders and chats can remain closed.

```sh
python3 -B cleanup_host.py setup --project /path/to/enrolled/project
python3 -B cleanup_host.py sweep
```

Setup takes repeated project options, registers the existing Main lanes, and preserves other enrollments. The first setup may specify a dedicated empty private directory with `--root`. The default is `~/Library/Application Support/Vibestack Cleanup/scratch`. The preview returns eligible task IDs and logical file bytes. The scheduled job runs `sweep --apply` and stores its latest result plus daily totals for the current and preceding seven local dates in `last-sweep.json`. Logical bytes describe files removed. APFS snapshots, clones and metadata affect the disk space recovered.

The cleaner checks task and lock identity under the lock. It skips held or active work and unsafe trees, including Git metadata, links and mounted directories. A partial filesystem failure retains the task record for a later retry. Existing files outside this owned store remain subject to a separate read-only preview and the owner’s explicit selection of exact paths.

After a device number changes, the cleaner can reconcile the original volume UUID, directory and lock inode, and both ownership markers under the idle task lock. A previously unstamped record acquires a UUID only while its recorded identities still match. `cleanup_host.py reconcile` previews identity checks. Add `--apply` to save verified identity metadata while preserving payloads, keep flags and deadlines. A `device_changed` or `volume_unverified` result requires independent historical proof or a separate review of those exact files. A matching inode on its own cannot establish ownership.

To pause the daily service, use `launchctl bootout gui/$(id -u)/org.vibestack.cleanup`. Re-run setup to load it again; `keep` is the persistent choice for retaining an individual task.
