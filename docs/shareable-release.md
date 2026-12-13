# Vibestack release design

Vibestack is being adapted for use on any coding-agent platform. The shared workflow defines who owns a task, how to delegate it and what evidence is needed to close it. An integration supplies the host-specific way to start the workflow, give work to an executor and recover a saved task. Where the host lacks a capability, document the manual step or mark it unavailable.

A builder gives Main a specific outcome. Main executes by default and checks the result. An independent batch can go to a fresh worker. A continuing assignment can reuse a paired chat. Model choices live in [reviewed profiles](../skills/vibeon/references/routing.md). Each project chooses its executor, issue tracker, documentation source, reader destination and release rules. An update is complete when the instructions readers see agree with the operating evidence.

## What ships today

Codex is the first implemented integration. Its skill supports one explicitly activated workflow for small and large tasks, task recovery, independent review and evidence recording. The optional publishing adapter needs a compatible release package and a separately configured Dropbox destination. Claude Code and other coding-agent platforms are targets for future integrations. See the [Codex setup guide](setup.md) and [workflow overview](../README.md).

## Preparing a public release

Exercise a clean install and removal, a bounded task, interrupted work and a documentation change in a disposable project. Test a second harness and an alternate documentation destination before claiming support for them. Distinguish native behavior from manual steps. Publish the reviewed tree into a fresh repository with a single root commit when an earlier draft contained private material. Check the tracked files, commit metadata, remote branches and tags, and the previously exposed revisions against the new repository. Keep the development archive private. Select the license before inviting others to reuse the code. On a fork, CI saves a documentation-impact artifact. Issue creation runs only in the repository named in the documentation mapping.
