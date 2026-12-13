# Automatic cleanup for task files

Use one private scratch directory for expendable work on a task during authorized work. Main and the registered paired executor share it. Fresh native workers return findings in memory or make only their assigned durable edits. Main runs any temporary commands through its own lease. Never impersonate Main or give a native worker a paired identity. Store permanent scripts in the repository, deliverables at their agreed destination and publication or rollback evidence in its existing durable location.

## During work

In an enrolled build, a substantive route or assignment returns `scratch_path`. Reuse that folder. For a tiny fix that needs scratch, or to recover its path, run `allocate` from the installed scripts directory.

```sh
python3 -B scratch.py allocate --project "$PROJECT" --session "$MAIN" --task "$TASK"
python3 -B scratch.py run --project "$PROJECT" --session "$SESSION" --task "$TASK" -- your-command arguments
```

The allocation prints the absolute task directory and its managed areas. The run command starts in the task root and holds a lease until the foreground command finishes. It sets paths for that child process alone. For a command targeting source files, pass their project paths explicitly. Avoid detaching writers from a supervised command. Keep scratch active for asynchronous work and for tools that write directly to the returned path until their actual completion. An executor can run a command here once its current packet for this task and worktree has recorded delivery and is sent or running.

New tasks have three private directories with recorded identities. An older task without these directories stays protected. Never create lookalike directories to opt old files in.

| Where to write | Use for | Automatic handling |
|---|---|---|
| `compiler-cache/` | Generated Clang or Swift modules | Only .pcm and .swiftmodule files with recognized binary headers qualify at verified closeout. |
| `temporary/` | Disposable scripts, test code, logs and screenshots | Supported types expire seven days after verified closeout. |
| `copies/` | Duplicate local reports or exports that mirror a durable location | Wait seven days after verification and check all copies again at expiry. |
| Elsewhere in the task | Unsorted files, backups, unique work or anything that might be needed | Protected. Review separately. |

The runner sets `TMPDIR`, `TMP`, `TEMP` and `VIBESTACK_TEMP` to the temporary area. Put short-lived scripts there explicitly. Use `VIBESTACK_MODULE_CACHE` for the compiler’s module cache option. The runner also sets `CLANG_MODULE_CACHE_PATH` and `SWIFT_MODULECACHE_PATH`. Set the output path for report duplicates under `VIBESTACK_COPIES`. Keep production scripts, unique evidence, rollback files and original reports in their agreed durable locations. A file extension by itself cannot enroll a file. See [the supported types](../scripts/scratch_policy.py) for the exact list.

## At closeout

Before marking a task done or cancelled, Main settles its managed scratch. Use `scratch.py keep` to preserve files still needed by another worker, publication or user. Otherwise save and check the durable outputs. Include `"outputs_durable":true` and evidence in the normal done or cancelled update. This checks the worker, documentation and lease before starting retention. If scheduling fails, read `scratch_cleanup` and retry confirmation after resolving the cause. The separate `scratch_confirm` action below remains available. After the ledger accepts closeout, an automatic pass checks just this task for compiler modules. Inspect `scratch_cleanup` for deleted files, protected files or skipped work. The daily job retries eligible files. Temporary files begin their seven days at verified closeout. A task with no managed allocation needs no scratch decision. For an older closed or cancelled task, the same keep and confirm actions work after the fact. Reopening disarms the timer.

```json
{"action":"scratch_confirm","task_id":"example","outputs_durable":true,"no_dependent_worker":true,"no_pending_publication":true,"evidence":["Result saved in the accepted deliverable."]}
```

Main can run `scratch.py keep` with the same project, session and task options to retain a folder indefinitely. Use `scratch.py release` and confirm the finished task again to start a fresh retention period. Avoid placing shared dependencies in one task’s scratch folder. If a later task needs an artifact, move it to a durable location first.

Cancelling a task with a running worker preserves the assignment for reconciliation. The worker stops safely. Main verifies the native stop and any partial outputs before recording `settle_cancelled_packet` with the task, packet, thread, worktree, disposition (`stopped` or verified `never_sent`), review and evidence. A kept folder remains kept until explicitly released.

## Verify saved reports

Only Main runs this after a verified closeout, with the actual durable local directory containing the same relative filenames as `copies/`.

```sh
python3 -B scratch.py verify-copies --project "$PROJECT" --session "$MAIN" --task "$TASK" --destination "$SAVED_FOLDER"
```

This reads the named files and compares their SHA-256 hashes. It never creates a backup. Use a stable, locally available destination outside managed storage. The private task record stores the destination, a digest and the verification time. The daily job reads only the corresponding saved files at expiry. If even one copy is missing, changed, linked or inaccessible, the group stays protected. Ordinary temporary files can still expire. Identical repeated verification does not extend the wait. Reopening, keeping or releasing requires fresh verification. If there is no durable match, leave the copies protected and report the dependency.

## Review before removing anything

```sh
python3 -B scratch.py review --project "$PROJECT" --session "$MAIN"
```

Inspect the task state, worker and publication dependencies, category counts, link count, bytes and last change. A category describes content. Eligibility also depends on time, the current lease, visible open files, proof and any hold. Seven idle days flag an open task for review. Check the real dependency before deciding to finish, keep or cancel. The daily sweep can only see filesystem inactivity. A change after closeout restarts seven days at the next applied sweep. A preview leaves the clock alone.

Review and the done check can also suggest up to 25 paths from untracked, nonignored project files and task-named items in the system temp directory. These are filename and time matches only. Check their ownership separately. The cleaner never touches these paths.

For a `legacy` row with a changed device number and no original volume UUID, show the user the exact path, contents and disposition. Only after explicit selection, run `scratch.py migrate --project "$PROJECT" --session "$MAIN" --task "$TASK" --approved-digest "$DIGEST"` using that row’s review digest. This rechecks the metadata snapshot, owner markers, directory and lock identity, volume, links and worker. Changed, busy or linked folders stay protected. Migration keeps the folder indefinitely and clears the old timer. A separate authorized release and fresh confirmation are required for removal.

## Host operation

The macOS user LaunchAgent runs at **03:15 local time** and when loaded. A sweep can remove eligible files while preserving their siblings. It retires a task directory only after the wait and when no protected payload remains. A sleeping or logged-out machine can delay a sweep. The job runs without waking chats, reading transcripts or dispatching work.

```sh
python3 -B cleanup_host.py setup --project /path/to/enrolled/project
python3 -B cleanup_host.py sweep
```

Setup takes repeated project options, registers the existing Main lanes, and preserves other enrollments. The first setup may specify a dedicated empty private directory with `--root`. The default is `~/Library/Application Support/Vibestack Cleanup/scratch`. The preview lists eligible file counts and logical bytes, including partial cleanups. Only full retirements count toward `deleted_tasks`. The runner skips a task when it cannot establish safe use or ownership. The scheduled job runs `sweep --apply` and stores its latest result plus daily totals for the current and preceding seven local dates in `last-sweep.json`. Logical bytes describe files removed. APFS snapshots, clones and metadata affect the disk space recovered.

The task lease is the primary protection. The cleaner also checks open paths visible to the current user. An operating system can hide individual processes, so keep every writer under the lease and never leave a detached writer running. If the visibility check is unavailable, deletion is deferred. The cleaner checks task and lock identity under the lock. It skips held or active work and unsafe trees, including Git metadata, links and mounted directories. A partial filesystem failure retains the task record for a later retry. Existing files outside this owned store remain subject to a separate read-only preview and the owner’s explicit selection of exact paths.

After a device number changes, the cleaner can reconcile the original volume UUID, directory and lock inode, and both ownership markers under the idle task lock. A previously unstamped record acquires a UUID only while its recorded identities still match. `cleanup_host.py reconcile` previews identity checks. Add `--apply` to save verified identity metadata while preserving payloads, keep flags and deadlines. A `device_changed` or `volume_unverified` result requires independent historical proof or a separate review of those exact files. A matching inode on its own cannot establish ownership.

To pause the daily service, use `launchctl bootout gui/$(id -u)/org.vibestack.cleanup`. Re-run setup to load it again; `keep` is the persistent choice for retaining an individual task.
