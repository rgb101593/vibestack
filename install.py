#!/usr/bin/env python3
"""Guided, project-local Vibestack setup from a checkout or GitHub."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

REPO = "https://github.com/rgb101593/vibestack.git"
HOOKS = ("both", "activation", "recovery", "none")


def ask(prompt):
    if not sys.stdin.isatty():
        raise ValueError("Use a terminal or provide --yes, --hooks and a Main ID.")
    return input(prompt).strip()


def setup(args, scripts):
    import activation
    import recovery
    import vibestack as v

    root, common, _ = v.identify(args.project)
    if root != Path(args.project).expanduser().resolve():
        raise ValueError("Choose the Git project root explicitly with --project " + str(root))
    if root == scripts.parents[2]:
        raise ValueError("Run in the target project or pass --project PATH to avoid installing into the source checkout.")
    main = args.main_thread or os.environ.get("CODEX_THREAD_ID")
    if not main:
        if args.yes:
            raise ValueError("Supply --main-thread with the target Codex chat ID.")
        main = ask("Paste the target Codex Main chat ID (CODEX_THREAD_ID in that chat): ")
    v.checked_id(main, "Main chat ID")
    v.validate_parent_paths(root, common)
    project = str(root)
    info = v.status(project, main)
    if info["integrity"] not in ("valid", "not_installed"):
        raise ValueError("Existing installation is damaged or unowned. Reconcile it before installing.")
    if ((info["pair"] and info["role"] != "main") or
            (info["lanes"] and (not info["installed"] or info["role"] != "main"))):
        raise ValueError("Check Main ownership. Use the multi-lane procedure for additional checkouts.")
    digest = v.package_digest(v.package_files(scripts.parent))
    upgrade = info["installed"] and info["release"] != digest
    if upgrade and not args.upgrade:
        raise ValueError("Different release installed. Review the source and use --upgrade to replace it.")
    print("Project", root)
    print("Main", main)
    print("Package", digest)
    print("Python", sys.version.split()[0], "·", sys.platform, "·", subprocess.check_output(
        ["git", "--version"], text=True).strip())
    print("Codex CLI", shutil.which("codex") or "not on PATH (desktop is supported)")
    print("Documentation", info["documentation"]["state"], "· Existing chat and worker settings stay in place.")
    choice = args.hooks
    if choice is None:
        if args.yes:
            raise ValueError("Select --hooks both, activation, recovery or none.")
        print("Activation recognizes /vibeon. Recovery restores checkpoints on resume or compaction.")
        choice = ask("Add hooks [both / activation / recovery / none] (both): ").lower() or "both"
    if choice not in HOOKS:
        raise ValueError("Invalid hook selection.")
    if choice != "none":
        if shutil.which("python3") is None:
            raise ValueError("Hooks need python3 on PATH. Set it up or select --hooks none.")
        if (root / ".codex").is_symlink():
            raise ValueError("Unsafe .codex directory.")
        config = v.load_json(root / ".codex/hooks.json", {})
        groups = config.get("hooks", {}) if isinstance(config, dict) else None
        if not isinstance(groups, dict) or any(not isinstance(groups.get(k, []), list)
                                               for k in ("SessionStart", "UserPromptSubmit")):
            raise ValueError("Invalid existing project hook configuration.")
    action = "Upgrade" if upgrade else "Verify" if info["installed"] else "Install"
    print(action, "project skill · Add hooks", choice)
    print("Setup manages the project skill link, AGENTS.md routing, local Git metadata and selected hooks.")
    if args.yes and args.main_thread is None and Path.cwd().resolve() != root:
        raise ValueError("Run from the target root or name its Main explicitly with --main-thread.")
    if not args.yes and ask("Proceed? [y/N] ").lower() not in ("y","yes"):
        print("Cancelled without changes.")
        return
    if v.identify(project) != (root, common, info["head"]):
        raise ValueError("Project changed during setup. Review it before retrying.")
    if upgrade:
        v.upgrade(project)
    elif not info["installed"]:
        v.install(project, main, None, "local")
    # Run from the installed package, including when the source clone is temporary.
    installed = root / ".agents/skills/vibeon/scripts"

    def run(script, *params):
        p = subprocess.run([sys.executable, "-E", "-s", "-B", str(installed / script), *params, "--project", project],
                           cwd=root, capture_output=True, text=True)
        if p.returncode:
            raise ValueError((p.stderr or p.stdout).strip()[:600])
        return json.loads(p.stdout)

    if choice in ("both", "recovery"):
        recovery.configure(project, "install")
    if choice in ("both", "activation"):
        activation.configure(project, project, "install")
    status = run("vibestack.py", "status", "--session", main)
    if status["role"] != "main" or not status["installed"] or status["release"] != digest:
        raise ValueError("Installed Main or release mismatch.")
    health = run("workflow.py", "health", "--session", main, "--probe", "--release", digest)
    if health["status"] != "ready":
        raise ValueError("Health check needs attention.")
    if choice in ("both", "recovery") and not recovery.configure(project, "status")["configured"]:
        raise ValueError("Recovery hook missing.")
    if choice in ("both", "activation"):
        event = dict(hook_event_name="UserPromptSubmit", session_id=main, cwd=project, prompt="/vibeon")
        if not activation.hook(event, project, project).get("hookSpecificOutput"):
            raise ValueError("Activation routing failed.")
    print("Self-test passed. Main registered. Mode", status["session"]["mode"], "· Cleanup", health["cleanup"])
    for notice in health["notices"]:
        print("Review:", notice)
    if choice != "none":
        print("Review project and hook trust in Codex. Setup leaves both decisions to you.")
    print("Use $vibeon in Main. Reload if skill discovery is cached.")
    if health["documentation"] == "unmapped":
        print("Main will ask where documentation belongs on first activation.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=".", help="Target Git project root (defaults to current directory)")
    parser.add_argument("--main-thread", help="Target Main ID (defaults to CODEX_THREAD_ID)")
    parser.add_argument("--hooks", choices=HOOKS, help="Add selected hooks. Existing hooks are retained.")
    parser.add_argument("--upgrade", action="store_true", help="Allow replacing a different managed release")
    parser.add_argument("--yes", action="store_true", help="Skip confirmation. Requires explicit --hooks.")
    args = parser.parse_args()
    if sys.platform not in ("darwin","linux") or sys.version_info < (3,9) or not shutil.which("git"):
        raise ValueError("Use macOS or Linux with Python 3.9+ and Git.")
    if any(os.environ.get(k) for k in ("GIT_DIR","GIT_WORK_TREE","GIT_COMMON_DIR","GIT_INDEX_FILE")):
        raise ValueError("Unset Git directory overrides before setup.")
    if __file__ == "<stdin>":
        with tempfile.TemporaryDirectory(prefix="vibestack-") as tmp:
            subprocess.run(["git","clone","--quiet","--depth","1","--branch","main",REPO,tmp],check=True)
            if not args.yes:
                try:
                    terminal = open("/dev/tty", "r")
                except OSError:
                    raise ValueError("Run interactively or supply --yes --hooks both and the Main ID.")
            else:
                terminal = subprocess.DEVNULL
            return subprocess.call([sys.executable,"-I","-B",str(Path(tmp)/"install.py"),*sys.argv[1:]], stdin=terminal)
    scripts = Path(__file__).resolve().parent / "skills/vibeon/scripts"
    sys.path.insert(0, str(scripts))
    import vibestack as v
    try:
        setup(args, scripts)
    except v.Conflict as exc:
        raise ValueError(str(exc)) from exc
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError, EOFError, KeyboardInterrupt) as exc:
        print("Setup stopped.", exc, "Check the Git root, initial commit and project settings, then rerun.",file=sys.stderr)
        sys.exit(1)
