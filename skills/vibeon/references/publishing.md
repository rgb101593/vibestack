# Publishing a reader vault

The publisher accepts the directory produced by a compatible release builder. The repository includes a sample release package in `tests/test_publisher.py`. Use a dedicated Dropbox folder for the reader vault. Set up a JSON configuration file containing exactly `{"dropbox_root": "/Reader/Your chosen folder"}`; the path is an exact folder within the authenticated Dropbox account, not a URL. Obtain an appropriate Dropbox OAuth token through your normal secure process and provide it to the process in `VIBESTACK_DROPBOX_TOKEN`. Never put tokens in the configuration, journal, or command line. The token and account must already have access to the configured folder. This tool does not modify sharing or permissions.

Run the script at `skills/vibeon/scripts/publisher.py`. The first step is read-only and reports changes, retained older files, the source commit, and a review token:

```
python3 skills/vibeon/scripts/publisher.py prepare --config CONFIG.json --package RELEASE_DIRECTORY
```

Review that output and the release. To publish the exact reviewed state, use a durable private journal location and pass the displayed token:

```
python3 skills/vibeon/scripts/publisher.py apply --config CONFIG.json --package RELEASE_DIRECTORY --journal JOURNAL.json --accept-review REVIEW_TOKEN
```

The review token changes if the package, destination, or reader revisions change. Prepare again and review the changes if it is rejected. The journal contains copies of previous reader bytes and the release; store it privately and durably. Each new publication needs a new journal path in an existing directory with no symlinks in its path. Keep the journal and its adjacent local lock file through completion.

If apply stops or its outcome is uncertain, use the **same** configuration and journal:

```
python3 skills/vibeon/scripts/publisher.py recover --config CONFIG.json --journal JOURNAL.json
```

Recovery resumes forward, reconciling uncertain upload acknowledgments by reading current bytes. It refuses to overwrite reader changes or a different writer's lock. Investigate conflicts and preserve the journal; do not force an unlock or discard a journal while its publication is unresolved. A remote `_Publication.lock` serializes cooperating publishers and is released after completion; it remains owned after an interruption until that journal is recovered. A completed journal reports historical completion, not a fresh verification of the current vault. Reader files omitted by a newer release are retained.

To restore the previous verified release, explicitly request rollback with the same journal:

```
python3 skills/vibeon/scripts/publisher.py rollback --config CONFIG.json --journal JOURNAL.json
```

Rollback checks all files and the marker before changing anything. It restores journal-backed prior bytes only when the current revision is one recorded as written by this journal. It removes a newly added file only by a revision-checked Dropbox `delete_v2` call for that exact file; it never deletes a folder. It verifies restored files and restores the prior marker last. If a reader edited a file or an upload acknowledgment was lost before its revision could be recorded, ownership cannot be proven and rollback stops, retaining the lock and journal. Re-run rollback after resolving the conflict; once rollback has started, forward recovery is disabled. A lost rollback acknowledgment can be reconciled from the current bytes or absence. The publisher does not automatically discard or force past unresolved changes.

Each upload is version checked, and the `_Publication.json` completion marker is written only after every release file is read back and checked. Dropbox does not provide an atomic swap of all files: readers can see a mixture during a transfer or after an interruption, even though the old marker and journal remain available. The journal backs up the previously observed content; rollback is conflict-sensitive and refuses to overwrite newer reader edits. The publisher cannot prevent edits or writes by clients that ignore its lock, and files may change after verification. The production Dropbox transport has not been live-tested merely by running the fake transport tests.

## Queued publishing

For a reviewed package, the local queue can hand publication to a deterministic worker. Create a private runtime JSON file (owner-only permissions) with absolute local paths:

```json
{
  "spool": "/absolute/private/spool",
  "publisher_config": "/absolute/private/publisher.json",
  "credentials": "/absolute/private/keychain-labels.json",
  "source_repository": "/absolute/path/to/documentation-repository",
  "accepted_ref": "refs/remotes/origin/main"
}
```

`accepted_ref` is optional and defaults to the value shown. The spool directory and journal data must remain private and durable. The credentials file contains only the OAuth app identity and Keychain labels used by `publisher_keychain.py`; do not put secret values in this file, the runtime config, review evidence, or queue jobs.

After preparing the publisher review and reviewing its release and token, explicitly enqueue it:

```
python3 skills/vibeon/scripts/publishing_queue.py enqueue --runtime RUNTIME.json --package RELEASE_DIRECTORY --review-token REVIEW_TOKEN --review-evidence "Reviewed accepted release"
python3 skills/vibeon/scripts/publishing_queue.py run --runtime RUNTIME.json
```

Enqueue runs in the authorized Main session: it resolves the accepted ref to a specific head, verifies the package commit is its ancestor, and compares every package file and the complete file list with that commit's `vault` tree. It records the accepted ref and head, a private package snapshot and its digest, the exact review token, and the review evidence. This private spool is the trust boundary: protect it from modification, because the worker validates the snapshot against its queued digest and journal identity without re-reading the source repository or Git. The worker processes only queued jobs; it does not author documentation, call a model, or scan the documentation backlog. An idle worker does not access Keychain or the network. Host scheduling is separate setup performed by the host administrator; these commands do not install or activate a launch agent.

A stopped job becomes `blocked` with a concise error and is not retried automatically; later queued jobs wait. Inspect the job and its journal, resolve the cause, then explicitly retry:

```
python3 skills/vibeon/scripts/publishing_queue.py retry --runtime RUNTIME.json --job JOB_ID
```

A job whose rollback has started cannot be requeued. Initial publishing and recovery of a matching journal do not require the source repository or accepted ref to remain available in the background session. A `published` receipt identifies whether the worker verified current content or recorded historical completion from a previously completed journal.
