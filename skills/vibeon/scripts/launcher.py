#!/usr/bin/env python3
"""An owned entry point from an existing chat folder to its actual code project."""
import argparse
import base64
from contextlib import ExitStack
import json
from pathlib import Path
import os
import shlex
import subprocess
import sys

import vibestack as v

BEGIN = b'# >>> vibestack launcher >>>\n'
END = b'# <<< vibestack launcher <<<\n'


def configure(project, launcher, action):
    target, common, _ = v.identify(project)
    source = Path(launcher).expanduser().resolve(strict=True)
    probe = subprocess.run(['git', '-C', str(source), 'rev-parse', '--show-toplevel'], capture_output=True, text=True)
    non_repository = probe.returncode != 0 and 'not a git repository' in probe.stderr
    if probe.returncode and not non_repository:
        raise v.Conflict('Cannot establish launcher repository identity')
    if not non_repository and Path(probe.stdout.strip()).resolve() != source:
        raise v.Conflict('Launcher must be the existing chat repository root or a non-repository coordination folder')
    if source == target or source in target.parents or target in source.parents:
        raise v.Conflict('Launcher and target must be separate project roots')
    source_common = common if non_repository else Path(v.git(source, 'rev-parse', '--path-format=absolute', '--git-common-dir')).resolve()
    receipt_dir = common / 'vibestack/launchers'
    receipt_path = receipt_dir / (v.worktree_id(source) + '.json')
    paths = {'agents': source / 'AGENTS.md', 'hooks': source / '.codex/hooks.json',
             'exclude': None if non_repository else source_common / 'info/exclude', 'link': source / '.agents/skills/vibeon'}
    block = BEGIN + (
        'Vibestack is OFF until literal /vibeon or $vibeon. Read .agents/skills/vibeon/SKILL.md. '
        f'For Vibestack, the code and coordination project is `{target}`; use that absolute path for helper --project arguments, documentation context, and application commands. '
        +
        ('This is a coordination folder, not a source repository; preserve its existing repository-selection instructions. '
         if non_repository else 'This chat folder is only an entry point; do not edit or revive its retired application. ')
        +
        'Select the Main/executor pair by the actual chat ID, never by the folder name. /vibeoff stops new work.\n'
    ).encode() + END
    ignore = b'' if non_repository else BEGIN + b'/.agents/skills/vibeon\n/.codex/hooks.json\n' + END
    link_target = str(target / '.agents/skills/vibeon')
    command = ('python3 -B ' + shlex.quote(str(target / '.agents/skills/vibeon/scripts/recovery.py'))
               + ' hook --project ' + shlex.quote(str(target)) + ' --from-cwd ' + shlex.quote(str(source)))
    group = {'matcher': '^(startup|resume|compact)$', 'hooks': [{'type': 'command', 'command': command,
             'timeout': 5, 'additionalContextLimit': 4000, 'statusMessage': 'Restoring Vibestack task context'}]}
    with ExitStack() as stack:
        for directory in sorted({common, source_common}): stack.enter_context(v.locked(directory))
        v.validate_parent_paths(target, common);v.validate_parent_paths(source, source_common)
        for directory in (source / '.codex', receipt_dir):
            if directory.is_symlink() or (directory.exists() and not directory.is_dir()): raise v.Conflict('Unsafe launcher directory')
        receipt = v.load_json(receipt_path)
        agents = v.read_regular(paths['agents'], b'');exclude = v.read_regular(paths['exclude'], b'') if paths['exclude'] else b''
        current = v.load_json(paths['hooks'], {})
        if not isinstance(current, dict) or not isinstance(current.get('hooks', {}), dict): raise v.Conflict('Invalid launcher hooks')
        groups = current.setdefault('hooks', {}).setdefault('SessionStart', [])
        if not isinstance(groups, list): raise v.Conflict('Invalid launcher SessionStart hooks')
        existing_link = v.link_target(paths['link'])
        if receipt:
            owned = base64.b64decode(receipt['block']);owned_ignore = base64.b64decode(receipt['ignore'])
            if (receipt['target'] != str(target) or receipt['source'] != str(source)
                    or existing_link != link_target or agents.count(owned) != 1 or (owned_ignore and exclude.count(owned_ignore) != 1)
                    or receipt['group'] != group or groups.count(group) != 1):
                raise v.Conflict('Owned launcher configuration was changed')
            if action == 'install': return {'result': 'already_installed', 'launcher': str(source), 'target': str(target)}
        elif action == 'remove': raise v.Conflict('No owned launcher installation')
        elif existing_link is not None or BEGIN in agents or BEGIN in exclude or group in groups:
            raise v.Conflict('Existing launcher configuration is not owned')
        if action == 'remove' and (common / 'vibestack/worktrees' / ('activation-' + v.worktree_id(source) + '.json')).exists():
            raise v.Conflict('Remove launcher activation hook first')
        if action == 'install' and not v.status(project, None)['installed']:
            raise v.Conflict('Install the target project skill first')
        touched = [p for p in [paths['agents'], paths['hooks'], paths['exclude'], receipt_path] if p is not None]
        before = {p: (v.read_regular(p), p.stat().st_mode & 0o777 if p.exists() else 0o600) for p in touched}
        try:
            if action == 'install':
                owned = v.managed_append(agents, block);owned_ignore = v.managed_append(exclude, ignore) if paths['exclude'] else b''
                groups.append(group)
                v.atomic_write(paths['agents'], agents + owned, before[paths['agents']][1])
                if paths['exclude']: v.atomic_write(paths['exclude'], exclude + owned_ignore, before[paths['exclude']][1])
                v.atomic_write(paths['hooks'], v.encoded(current), before[paths['hooks']][1])
                paths['link'].parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                os.symlink(link_target, paths['link'])
                v.atomic_write(receipt_path, v.encoded({'source': str(source), 'target': str(target), 'group': group,
                    'block': base64.b64encode(owned).decode(), 'ignore': base64.b64encode(owned_ignore).decode(),
                    'agents_missing': before[paths['agents']][0] is None, 'hooks_missing': before[paths['hooks']][0] is None}))
            else:
                updated = v.remove_managed_block(agents, owned)
                if not updated and receipt['agents_missing']: paths['agents'].unlink()
                else: v.atomic_write(paths['agents'], updated, before[paths['agents']][1])
                if paths['exclude']: v.atomic_write(paths['exclude'], v.remove_managed_block(exclude, owned_ignore), before[paths['exclude']][1])
                groups.remove(group)
                if not groups: del current['hooks']['SessionStart']
                if not current['hooks']: del current['hooks']
                if not current and receipt['hooks_missing']: paths['hooks'].unlink()
                else: v.atomic_write(paths['hooks'], v.encoded(current), before[paths['hooks']][1])
                paths['link'].unlink();receipt_path.unlink()
        except Exception:
            for p, (data, mode) in before.items():
                if data is not None: v.atomic_write(p, data, mode)
                elif p.exists(): p.unlink()
            if action == 'install' and paths['link'].is_symlink() and os.readlink(paths['link']) == link_target: paths['link'].unlink()
            if action == 'remove' and not os.path.lexists(paths['link']): os.symlink(link_target, paths['link'])
            raise
    return {'result': action + 'ed', 'launcher': str(source), 'target': str(target), 'activated': False,
            'trust': 'Review the exact launcher hook through native Codex configuration'}


def main():
    p = argparse.ArgumentParser(description=__doc__);p.add_argument('action', choices=('install', 'remove'))
    p.add_argument('--project', required=True);p.add_argument('--launcher', required=True);args=p.parse_args()
    try:
        print(json.dumps(configure(args.project, args.launcher, args.action)));return 0
    except (v.Conflict, OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr);return 1


if __name__ == '__main__': raise SystemExit(main())
