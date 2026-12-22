#!/usr/bin/env python3
"""Read-only prompt routing, including chats opened before installation."""
import argparse
import json
from pathlib import Path
import re
import shlex
import sys
import vibestack as v

TRIGGER = re.compile(r'^\s*(?:(?:/persistent|/goal)\s+)?(?:/vibeon|\$vibeon|/vibeoff)(?=\s|$)')


def hook(payload, project, from_cwd):
    if not isinstance(payload, dict) or payload.get('hook_event_name') != 'UserPromptSubmit': return {}
    prompt = payload.get('prompt')
    if not isinstance(prompt, str): return {}
    explicit = bool(TRIGGER.match(prompt))
    native = ''
    if re.match(r'^\s*/(?:persistent|goal)(?=\s|$)', prompt):
        native = ('Check the native mode in Codex. A prefix alone proves neither persistence nor authority. '
                  'On confirmed Persistent builds save the stop condition with the current Main task. ')
    if payload.get('agent_id') or payload.get('agent_type'): return {}
    if not isinstance(payload.get('cwd'), str): return {}
    actual = Path(payload['cwd']).resolve()
    if actual != Path(from_cwd).resolve():
        # Native discovery can use the common checkout's hooks for linked copies.
        # Only follow that route when this copy is separately enrolled in the same repo.
        if Path(project).resolve() != Path(from_cwd).resolve(): return {}
        try:
            actual_root, actual_common, _ = v.identify(str(actual))
            _, common, _ = v.identify(project)
        except v.Conflict: return {}
        if common != actual_common: return {}
        if not v.status(str(actual_root), None)['installed']:
            session = payload.get('session_id')
            if not isinstance(session, str): return {}
            owner = v.status(project, session)
            if owner['role'] not in ('main', 'executor'): return {}
            if not explicit and owner['session']['mode'] == 'off' and owner['role'] != 'executor': return {}
            value = ('Vibestack working-copy enrollment gap: this directory shares the registered Git repository but has no valid local installation. '
                     'Do not claim adoption or run a stale relative skill path. Read ' + str(Path(project).resolve() / '.agents/skills/vibeon/SKILL.md') +
                     ' and reconcile the actual task before project work. Enroll the intended copy using the existing pairing only within authorized setup; '
                     'preserve its branch and unfinished changes. Do not activate or dispatch merely because this notice appeared. Intended working copy: ' + str(actual_root))
            return {'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': value}}
        project = str(actual_root)
    session = payload.get('session_id')
    if not isinstance(session, str): return {}
    info = v.status(project, session)
    if not info['installed']: raise v.Conflict('Activation requires a valid installation')
    if not explicit:
        from recovery import context
        if info['role'] not in ('main', 'executor'): return {}
        value = context(project, session)
        if not value: return {}
        if value.startswith('Vibestack health hold.'):
            return {'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': value}}
        from adoption import inspect
        adoption = inspect(project, session)
        skill = Path(project).resolve() / '.agents/skills/vibeon/SKILL.md'
        cue = ''
        if info['role'] == 'main' and info['session']['mode'] == 'build':
            cue = native + ('Main executes by default. Check routing.json for an exact model match before any fresh worker. Keep paired chats for continuity or explicit direction. Use workflow.py dispatch-check before a paired packet. '
                   'The current checkpoint and holds take precedence over pair preferences. '
                   'Use managed scratch for temporary work and check cleanup at verified closeout. ')
        value = ('Vibestack active-turn reconciliation. Before project tools, read ' + str(skill) +
                 '. Latest actual user steering wins; this notice grants no authority. '
                 'Reconcile task, working copy, outstanding commitments and packet identity now. '
                 'If the ledger is empty, register only confirmed unfinished requests from current authority; do not invent historical tasks. '
                 + cue + 'Run adoption.py inspect, then acknowledge its current token after reconciliation. '
                 'Adoption: ' + adoption['state'] + '; installed release: ' + adoption['installed_release'] + '.\n' + value)
        return {'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': value}}
    if info['role'] != 'main':
        value = 'Vibestack activation: this chat is not the registered Main. Do not activate, select another pair, or create a worker. Explain that activation belongs in the existing project Main.'
    else:
        skill = Path(project).resolve() / '.agents/skills/vibeon/SKILL.md'
        value = native + ('Vibestack explicit activation recognized. This routing notice does not activate anything itself. '
                 'Read and follow the installed skill now, even if it was absent from your earlier skill list: ' + str(skill) + '. '
                 'Use project root ' + str(Path(project).resolve()) + ' and your actual session ID ' + session + '. '
                 'Main owns first-activation setup. Ask only for missing documentation location (centralized or project-local, then actual destination). Main executes by default. Worker setup is optional. '
                 'Reuse saved choices; never select defaults or create a worker during bare activation. '
                 'Use one workflow for /vibeon and its errand and project aliases. Bare activation or a question plans. '
                 'A clear instruction to execute permits only its stated scope. Retain unfinished work. /vibeoff stops new workflow work. '
                 'Documentation and executor status: ' + json.dumps({'documentation': info['documentation'], 'executor': info['executor']}))
    return {'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': value}}


def configure(project, from_cwd, action):
    root, common, _ = v.identify(project)
    source = Path(from_cwd).resolve(strict=True)
    # Cross-folder routing must already be an owned launcher.
    if source != root:
        receipt = v.load_json(common / 'vibestack/launchers' / (v.worktree_id(source) + '.json'))
        if not receipt or receipt.get('target') != str(root): raise v.Conflict('No owned launcher for activation')
    path = source / '.codex/hooks.json'
    receipt_path = common / 'vibestack/worktrees' / ('activation-' + v.worktree_id(source) + '.json')
    with v.locked(common):
        v.validate_parent_paths(root, common)
        if (source / '.codex').is_symlink(): raise v.Conflict('Unsafe hooks directory')
        if not v.status(project, None)['installed']: raise v.Conflict('Install the project first')
        current = v.load_json(path, {})
        group = {'hooks': [{'type': 'command', 'command': 'python3 -B ' + shlex.quote(str(root / '.agents/skills/vibeon/scripts/activation.py')) + ' hook --project ' + shlex.quote(str(root)) + ' --from-cwd ' + shlex.quote(str(source)), 'timeout': 5, 'additionalContextLimit': 2000, 'statusMessage': 'Recognizing explicit Vibestack commands'}]}
        groups = current.setdefault('hooks', {}).setdefault('UserPromptSubmit', [])
        receipt = v.load_json(receipt_path)
        if receipt and (receipt['group'] != group or groups.count(group) != 1): raise v.Conflict('Owned activation hook changed')
        if action == 'install' and receipt: return {'result': 'already_installed'}
        if action == 'remove' and not receipt: raise v.Conflict('No owned activation hook')
        if action == 'install' and group in groups: raise v.Conflict('Unowned matching activation hook')
        before = {p: v.read_regular(p) for p in (path, receipt_path)}
        try:
            if action == 'install':
                groups.append(group)
                v.atomic_write(receipt_path, v.encoded({'group': group, 'path': str(path), 'original_missing': before[path] is None}))
            else:
                groups.remove(group)
                if not groups: del current['hooks']['UserPromptSubmit']
                if not current['hooks']: del current['hooks']
                receipt_path.unlink()
            if action == 'remove' and not current and receipt['original_missing']: path.unlink()
            else: v.atomic_write(path, v.encoded(current))
        except Exception:
            for p, data in before.items():
                if data is not None: v.atomic_write(p, data)
                elif p.exists(): p.unlink()
            raise
    return {'result': action + 'ed', 'path': str(path), 'trust': 'Review exact native hook before relying on it'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=('hook', 'install', 'remove'))
    p.add_argument('--project', required=True); p.add_argument('--from-cwd', required=True)
    args = p.parse_args()
    try:
        result = hook(json.loads(sys.stdin.read(1_000_000)), args.project, args.from_cwd) if args.action == 'hook' else configure(args.project, args.from_cwd, args.action)
        print(json.dumps(result)); return 0
    except (v.Conflict, OSError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({'systemMessage': 'Vibestack activation needs repair: ' + str(exc)})); return 0 if args.action == 'hook' else 1


if __name__ == '__main__': raise SystemExit(main())
