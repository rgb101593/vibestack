# First executor setup

Enrollment can record `executor_thread: null`. That means no executor exists, not a broken installation. Keep the workflow off at installation. Reuse a valid documentation mapping; ask for its location only when it is unresolved.

On activation, ask for the model and effort with an explicit request to create the project's dedicated executor when execution starts, as described in the skill. A bare `/vibeon` remains planning. Provision when the authorized task needs delegation, or on the first build if the user explicitly requested that timing. A small fix can stay in Main. An earlier instruction not to pre-create a worker during installation does not permit creating one then. A continuing prohibition on creation must be respected.

## Create once, through the native host

1. Read the installed `vibestack.py status` using the actual Main chat ID. Confirm the registered Main, active build scope and user-selected model/effort. If there is already an executor, reuse it. A busy, missing or archived known executor is a reconciliation issue, not permission to replace it.
2. Discover the current native `list_projects`, `create_thread`, `list_threads`, `read_thread` and `wait_threads` tools. The user must explicitly request the new executor chat. The activation question and its answer can establish this request; a saved model value alone cannot. Confirm current model/effort support and the exact project. Use the existing local project; do not create a worktree unless the user requested one.
3. Save an attempt **before** calling the native creation tool:

   ```sh
   python3 scripts/provision.py prepare --project PROJECT --session MAIN_ID --authority "Reference to the actual user request for this executor"
   ```

   Run the script from the installed skill, using its absolute path. Only a fresh result with `action: create` and `create_allowed: true` permits one native call. `reuse` means use the registered chat. `reconcile` means inspect the saved attempt; never repeat creation merely because the result is uncertain, the context compacted, or a linked copy was opened.
4. Call `create_thread` with the exact project from `list_projects`, local environment, the saved `choice.model` and `choice.thinking`, and a title containing `Vibestack Executor` plus the attempt ID. Supply a short bootstrap prompt that identifies `VIBESTACK_EXECUTOR_SETUP`, the attempt ID, Main, working copy and package digest. Ask it only to acknowledge its own identity and location and await a bounded `VIBESTACK_PACKET`. It must not edit application files, activate itself as Main, call providers, create other chats or contact Main. Do not put the application task in this initial prompt.
5. Creation is asynchronous. Persist a queued response immediately with `observe` and this JSON shape: `{"client_thread_id":"RETURNED_ID","evidence":"Native creation result"}`. A `clientThreadId` is not a usable `threadId`. Locate the existing result using the native status/list tools and the attempt marker; do not pass a client ID to thread tools or start a second creation.
6. Once a real thread ID is available, verify its host and working-copy identity through native readback and wait for bootstrap completion. Store the observation as JSON:

   ```json
   {"thread_id":"REAL_THREAD_ID","host":"local","cwd":"/absolute/project/path","evidence":"Native identity readback and completed bootstrap"}
   ```

   Bind it with `python3 scripts/provision.py observe --project PROJECT --session MAIN_ID --attempt ATTEMPT_ID --input RECEIPT.json`. The helper checks the attempt, host, working copy and existing pairing. It accepts the same result after interruption and refuses a conflicting replacement. Native observation remains Main's responsibility; a user-written JSON receipt is not independent proof.
7. Re-read status and current user instructions before sending a separate bounded assignment. If the user has switched to planning or off, retain the newly created identity and do not dispatch. Report a created user-owned chat using the native tool's required created-thread directive. Record actual creation and later reuse as separate evaluation observations.

## Uncertain results

The attempt remains durable even when the native call fails, times out or returns no usable ID. Inspect the existing project chats, the exact attempt marker and any queued client ID. Bind a verified result when found. If its existence cannot be established, report the unresolved attempt and preserve it; there is no automatic reset or blind retry. The helper cannot prove a remote chat exists, and its tests do not establish a successful live creation.
