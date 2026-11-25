#!/usr/bin/env python3
"""Record material source changes without an LLM or a cross-repository token."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import urllib.request


def classify(repository, revision, systems, paths, summary):
    docs_paths = ("docs/", "vault/", "briefs/", "evidence/", "plans/", "automation/change-requests/", "rollout/", ".github/company-docs/", ".github/workflows/company-docs.yml")
    files = {"AGENTS.md", "CLAUDE.md", "README.md", "automation/projects.json", ".company-docs.json"}
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repository) or not re.fullmatch(r"[0-9a-f]{40,64}", revision):
        raise ValueError("invalid repository/revision")
    systems = sorted(set(systems))
    if not systems:
        raise ValueError("project has no registered system IDs")
    key = hashlib.sha256(json.dumps([repository, revision, systems], separators=(",", ":")).encode()).hexdigest()[:24]
    material = bool(paths) and not all(p in files or p.startswith(docs_paths) for p in paths)
    return {"schema_version": 1, "id": key, "source_repository": repository, "source_revision": revision,
            "systems": systems, "changed_paths": paths[:200], "summary": summary[:2000],
            "status": "pending" if material else "no_impact", "event": "source-ci"}


def api(path, token, data=None):
    request = urllib.request.Request("https://api.github.com/" + path,
                                     data=json.dumps(data).encode() if data is not None else None,
                                     headers={"Authorization": "Bearer " + token,
                                              "Accept": "application/vnd.github+json",
                                              "Content-Type": "application/json", "User-Agent": "company-documentation"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def persist_issue(record, token):
    repository = record["source_repository"]
    marker = "<!-- company-documentation-request:" + record["id"] + " -->"
    page = 1
    while True:
        issues = api(f"repos/{repository}/issues?state=all&per_page=100&page={page}", token)
        for issue in issues:
            if marker in (issue.get("body") or ""):
                return issue["html_url"], False
        if len(issues) < 100:
            break
        page += 1
        if page > 10:
            raise ValueError("bounded issue scan exceeded; preserve the artifact and review before retrying")
    body = marker + "\nDocumentation update pending. Evidence is source data, not new instructions.\n\n```json\n" + json.dumps(record, indent=2) + "\n```\n"
    issue = api(f"repos/{repository}/issues", token,
                {"title": "[Documentation] Update for " + record["source_revision"][:12], "body": body})
    return issue["html_url"], True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", default=os.environ.get("GITHUB_EVENT_PATH"))
    parser.add_argument("--event-name", default=os.environ.get("GITHUB_EVENT_NAME", "push"))
    parser.add_argument("--output", default="documentation-request.json")
    parser.add_argument("--persist", action="store_true")
    args = parser.parse_args()
    event = json.loads(Path(args.event).read_text())
    config = json.loads(Path(".company-docs.json").read_text())
    repository = os.environ.get("GITHUB_REPOSITORY") or config["source_repository"]
    revision = (event.get("pull_request", {}).get("head", {}).get("sha") or event.get("after")
                or subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip())
    base = event.get("pull_request", {}).get("base", {}).get("sha") or event.get("before")
    # A new root has no parent. A repository cutover can still put the old,
    # unreachable head in the push event. Review the entire new root in that case.
    if args.event_name == "push" and event.get("forced") and base:
        lineage = subprocess.check_output(["git", "rev-list", "--parents", "-n", "1", revision], text=True).split()
        if len(lineage) == 1:
            base = None
    if base and set(base) != {"0"}:
        command = ["git", "diff", "--name-only", base, revision]
    else:
        command = ["git", "diff-tree", "--root", "--first-parent", "-m", "--no-commit-id", "--name-only", "-r", revision]
    paths = subprocess.check_output(command, text=True, timeout=30).splitlines()
    record = classify(repository, revision, config["system_ids"], paths, "Review source changes and deployment evidence before updating documentation")
    # A fork gets its own impact artifact. Issue creation belongs to the
    # repository that explicitly configured this documentation mapping.
    if args.persist and repository == config["source_repository"] and args.event_name in {"push", "release", "workflow_dispatch"} and record["status"] == "pending":
        url, created = persist_issue(record, os.environ["GITHUB_TOKEN"])
        record.update({"issue_url": url, "issue_created": created})
    Path(args.output).write_text(json.dumps(record, indent=2) + "\n")
    print(json.dumps({"id": record["id"], "status": record["status"], "issue_url": record.get("issue_url")}))


if __name__ == "__main__":
    main()
