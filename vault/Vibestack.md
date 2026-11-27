---
id: VIBESTACK
title: Vibestack
lifecycle: pilot
verified: 2026-11-27
evidence: []
dependencies: []
---

# Vibestack

Vibestack helps a builder carry an agreed task through execution, review and a check of what people actually see. Main owns the result. A second agent can take a bounded assignment and return its work for review.

All code and documentation updates go to `rgb101593/vibestack`. The original beta is archived as a restart point. Vibestack is being adapted for use on any coding-agent platform. Each project chooses its models, repository, issue tracker and documentation tools. The release ships the first integration for Codex, including Python helpers, optional hooks and isolated tests. Native integrations for Claude Code and other hosts still need implementation and testing.

During an authorized build or errand, Main hands repetitive work to the selected executor and respects any project-designated specialist. A user may allow routine dispatch to the same pair in advance. Main reviews the returned work and verifies the result on the surface the user asked about before saying yes or done. A side question gets a progress reply, then Main resumes the same authorized task and worker assignment. An explicit pause or change of scope takes precedence.

See the [setup guide](../docs/setup.md), [workflow overview](../README.md), [skill](../skills/vibeon/SKILL.md) and [release design](../docs/shareable-release.md). The project keeps accepted high-level documentation in this folder. When a change affects an instruction, review it against the running system and check the published copy.
