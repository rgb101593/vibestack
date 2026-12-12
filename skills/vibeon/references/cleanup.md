# Task scratch and seven-day cleanup

Use one private scratch directory for expendable work on a task during authorized work. Main and the registered executor share it. Store permanent scripts in the repository, deliverables at their agreed destination and publication or rollback evidence in its existing durable location.

## During work

In an enrolled build, a substantive route or assignment returns `scratch_path`. Reuse that folder. For a tiny fix that needs scratch, or to recover its path, run `allocate` from the installed scripts directory.

```sh
python3 -B scratch.py allocate --project "$PROJECT" --session "$MAIN" --task "$TASK"
python3 -B scratch.py run --project "$PROJECT" --session "$SESSION" --task "$TASK" -- your-command arguments
```

The allocation prints the absolute task directory. The run command starts there, sets TMPDIR, TMP and TEMP for the child process, and holds a lease until the foreground command finishes. For a command targeting source files, pass their project paths explicitly. Avoid detaching writers from a supervised command. Keep scratch active for asynchronous work and for tools that write directly to the returned path until their actual completion. An executor can run a command here once its current packet for this task and worktree has recorded delivery and is sent or running.

## At closeout

Before marking a task done or cancelled, Main settles its managed scratch. Use `scratch.py keep` to preserve files still needed by another worker, publication or user. Otherwise save and check the durable outputs. Include `"outputs_durable":true` and evidence in the normal done or cancelled update. This checks the worker, documentation and lease before starting retention. If scheduling fails, read `scratch_cleanup` and retry confirmation after resolving the cause. The separate `scratch_confirm` action below remains available. The seven days begin at confirmed closeout. A task with no managed allocation needs no scratch decision. For an older closed or cancelled task, the same keep and confirm actions work after the fact. Reopening disarms the timer.

```json
{"action":"scratch_confirm","task_id":"example","outputs_durable":true,"no_dependent_worker":true,"no_pending_publication":true,"evidence":["Result saved in the accepted deliverable."]}
```

Main can run `scratch.py keep` with the same project, session and task options to retain a folder indefinitely. Use `scratch.py release` and confirm the finished task again to start a fresh retention period. Avoid placing shared dependencies in one task’s scratch folder. If a later task needs an artifact, move it to a durable location first.

Cancelling a task with a running worker preserves the assignment for reconciliation. The worker stops safely. Main verifies the native stop and any partial outputs before recording `settle_cancelled_packet` with the task, packet, thread, worktree, disposition (`stopped` or verified `never_sent`), review and evidence. A kept folder remains kept until explicitly released.

## Review before removing anything

```sh
python3 -B scratch.py review --project "$PROJECT" --session "$MAIN"
```

Inspect the task state, worker and publication dependencies, link count, bytes and last change. Seven idle days flag an open task for review. Check the real dependency before deciding to finish, keep or cancel. The daily sweep can only see filesystem inactivity. A change after closeout restarts seven days at the next applied sweep. A preview leaves the clock alone.

Review and the done check can also suggest up to 25 paths from untracked, nonignored project files and task-named items in the system temp directory. These are filename and time matches only. Check their ownership separately. The cleaner never touches these paths.

For a `legacy` row with a changed device number and no original volume UUID, show the user the exact path, contents and disposition. Only after explicit selection, run `scratch.py migrate --project "$PROJECT" --session "$MAIN" --task "$TASK" --approved-digest "$DIGEST"` using that row’s review digest. This rechecks the metadata snapshot, owner markers, directory and lock identity, volume, links and worker. Changed, busy or linked folders stay protected. Migration keeps the folder indefinitely and clears the old timer. A separate authorized release and fresh confirmation are required for removal.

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
