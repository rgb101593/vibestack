# Documentation follow-through

Use the project's existing documentation mapping and release process. Read only relevant changed pages and keep source, merged, deployed and observed states distinct. Do not create another vault, replace the established queue or apply personal-project rules to company records.

Assign drafting to the selected executor and review independently in Main. The project chooses its documentation tools, accepted source and reader destination. The authoring role has no reserved application or vendor-specific session. When the accepted and reader files are the same, verify them in place against the accepted revision.

Follow the documentation process the project already uses. Record the affected pages and the operating evidence. Draft only the sections that changed. Main checks the meaning against that evidence and approves the exact revision. Follow the existing release rules, then open each affected reader page and check the changed instruction. An interrupted publication or an edit by a reader stays pending until reconciled.

For configured Dropbox delivery, use [the verified publisher and queue](publishing.md). Read `vibestack-publishing/location.json` in the documentation repository's Git common directory to locate its private runtime configuration. Locate the repository from the existing project mapping. Reuse this configuration; do not invent another destination. The Mac worker and queue live in Application Support so background execution does not require access to Documents. Main verifies accepted Git source at enqueue; the worker consumes only that protected snapshot. It uses no model, does not author documents, and does not scan or publish historical requests automatically. Activation itself installs no service.

Main validates the full release diff against the current reader manifest, including any earlier accepted changes included by the package. Queue only changes covered by established routine-publication authority; hold unrelated or consequential changes. A prepare token binds package, destination and reader revisions; it is a technical receipt for Main's review, not a request for another human approval. Enqueue only after the documentation commit is accepted on the configured branch. If a queued release becomes stale, preserve the blocked job and reconcile it instead of silently approving a new token.

After the worker finishes, inspect its actual result and journal/readback receipt before transitioning the covered documentation requests to published. A historical completion receipt alone does not establish the current reader state. On a future task, check outstanding jobs and reconcile their request states. If transport, conflict detection or recovery is unverified for a new destination, keep delivery pending. Existing application release rules continue to apply.

Project-local documentation uses the same evidence/review principles in its selected repository. Exact reader storage and sync are independent choices. Never silently change them to make a publication succeed.


## Initial documentation creation

After Main resolves the documentation destination during activation, create a `needed` obligation for the initial high-level page if no appropriate page exists. Bare activation only records setup/planning; the next authorized build includes this creation. Do not treat a mapping or queue request as the page itself.

For centralized documentation, resolve the project's catalogue entry, reuse an existing page when appropriate, and draft the missing page plus necessary catalogue/navigation/evidence entries in an isolated documentation working copy. For project-local documentation, create the chosen structured index and concise high-level page in its selected repository. Do not create another central vault or assume a sync destination.

Use the selected executor to draft from the compact project brief: purpose, actual status, main components, source repository, documentation location, release boundaries and next steps. Label planned/unverified capabilities honestly. Main independently reviews and validates, then follows existing merge and publication rules. If executor use is unavailable, record `main_unavailable` and either author the bounded draft in Main within authority or retain a concrete blocker.

Track creation and later updates through [the commitment ledger](follow-through.md#documentation-is-an-obligation). A queued request alone cannot close the task. Reconcile pending current-task documentation at closeout and on resume; this does not authorize processing an unrelated historical backlog.
