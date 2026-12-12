#!/usr/bin/env python3
"""Configure and run the local daily scratch sweep. No chat or network access."""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import plistlib
import re
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone

from scratch_store import Store, UnsafeStoreError

LABEL = 'org.vibestack.cleanup'
BASE = Path.home().resolve() / 'Library/Application Support/Vibestack Cleanup'
SETTINGS = BASE / 'settings.json'


def namespace_for(common, main):
    return hashlib.sha256(os.fsencode(str(common)) + b'\0' + main.encode()).hexdigest()


def private_dir(path, create=False):
    if path.resolve() != path:
        raise ValueError('Private location must be a canonical path')
    if create:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError('Expected a private directory owned by the current user')
    return path


def read_settings(path=None):
    path = Path(path or SETTINGS)
    private_dir(path.parent)
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_size > 65536:
            raise ValueError('Invalid private cleanup configuration')
        data = json.load(stream)
    if not isinstance(data, dict) or set(data) != {'version', 'root', 'projects'} or type(data['version']) is not int or data['version'] != 1:
        raise ValueError('Unknown cleanup configuration')
    root = data['root']
    if not isinstance(root, str) or not os.path.isabs(root) or os.path.normpath(root) != root:
        raise ValueError('Invalid scratch root')
    if not isinstance(data['projects'], dict) or not data['projects']:
        raise ValueError('No enrolled projects')
    for common, mains in data['projects'].items():
        if not os.path.isabs(common) or os.path.normpath(common) != common or not isinstance(mains, list) or not mains:
            raise ValueError('Invalid project enrollment')
        if any(not isinstance(m, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', m) or '..' in m for m in mains):
            raise ValueError('Invalid Main enrollment')
    return data


def atomic_file(path, contents):
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.cleanup-')
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def json_bytes(data):
    return (json.dumps(data, sort_keys=True, indent=2) + '\n').encode()


def sweep(settings=SETTINGS, apply=False, identity_only=False):
    data = read_settings(settings)
    permitted = {namespace_for(common, main) for common, mains in data['projects'].items() for main in mains}
    store = Store(data['root'])
    if not apply:
        return store.sweep(namespaces=permitted, include_tasks=True, identity_only=identity_only)
    base = Path(settings).parent
    lock = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if identity_only:
            return store.sweep(apply=True, namespaces=permitted, identity_only=True)
        last = base / 'last-sweep.json'
        previous = Store._read_json(last) if last.exists() else {}
        now = datetime.now(timezone.utc)
        day = now.astimezone().date()
        cutoff = (day - timedelta(days=7)).isoformat()
        days = {key: value for key, value in previous.get('days', {}).items() if cutoff <= key <= day.isoformat()}
        result = store.sweep(apply=True, namespaces=permitted)
        totals = days.setdefault(day.isoformat(), {'runs': 0, 'deleted_tasks': 0, 'deleted_bytes': 0})
        totals['runs'] += 1
        for key in ('deleted_tasks', 'deleted_files', 'deleted_bytes'):
            totals[key] = totals.get(key, 0) + result[key]
        atomic_file(last, json_bytes({'completed_at': now.isoformat(), **result, 'days': days}))
        return result
    finally:
        os.close(lock)


def enrolled_projects(projects):
    # The LaunchAgent never imports Git tools or opens an application checkout.
    import vibestack as v
    enrolled = {}
    for project in projects:
        root, common, _ = v.identify(project)
        if not v.status(str(root), None)['installed']:
            raise ValueError('Install Vibestack before enrolling a project')
        lanes = v.read_lanes(common)
        rows = list(lanes['lanes'].values()) if lanes else [v.pair_for(common, None)]
        enrolled[str(common)] = sorted(v.checked_id(row['main_thread'], 'Main ID') for row in rows)
    return enrolled


def runtime(base):
    payload = {name: Path(__file__).with_name(name).read_bytes() for name in ('cleanup_host.py', 'scratch_store.py', 'scratch_policy.py')}
    digest = hashlib.sha256()
    for name, contents in sorted(payload.items()):
        digest.update(name.encode() + b'\0' + hashlib.sha256(contents).digest())
    releases = private_dir(base / 'releases', create=True)
    release = private_dir(releases / digest.hexdigest(), create=True)
    for name, contents in payload.items():
        dest = release / name
        if os.path.lexists(dest):
            if dest.is_symlink() or not dest.is_file() or dest.read_bytes() != contents:
                raise ValueError('Installed cleanup runtime differs from its release')
        else:
            atomic_file(dest, contents)
    current = base / 'current'
    if os.path.lexists(current):
        if not current.is_symlink() or current.resolve().parent != releases:
            raise ValueError('Foreign cleanup runtime at the managed entry point')
        if current.resolve() == release:
            return
    with tempfile.TemporaryDirectory(dir=base) as stage:
        link = Path(stage) / 'current'
        link.symlink_to(release, target_is_directory=True)
        os.replace(link, current)


def install(projects, root=None):
    if sys.platform != 'darwin':
        raise ValueError('Host setup requires a macOS login session')
    enrolled = enrolled_projects(projects)
    base = private_dir(BASE, create=True)
    agents = Path.home().resolve() / 'Library/LaunchAgents'
    agents.mkdir(exist_ok=True)
    if agents.resolve() != agents or agents.stat().st_uid != os.getuid():
        raise ValueError('Unexpected LaunchAgents directory')
    plist = agents / (LABEL + '.plist')
    args = ['/usr/bin/python3', '-B', str(base / 'current/cleanup_host.py'), 'sweep', '--apply']
    job = {'Label': LABEL, 'ProgramArguments': args, 'RunAtLoad': True,
           'StartCalendarInterval': {'Hour': 3, 'Minute': 15},
           'ProcessType': 'Background', 'LowPriorityIO': True, 'Nice': 10}
    lock = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.path.lexists(plist) and (plist.is_symlink() or not plist.is_file() or plistlib.loads(plist.read_bytes()) != job):
            raise ValueError('Existing LaunchAgent differs from this cleanup job')
        if os.path.lexists(SETTINGS):
            data = read_settings()
            scratch = Path(data['root'])
            if root is not None and Path(root).expanduser() != scratch:
                raise ValueError('Changing an enrolled scratch root requires a separate migration')
            private_dir(scratch)
            # Validate identity before adding any new namespace to this store.
            Store(scratch).sweep(namespaces=frozenset())
        else:
            scratch = Path(root).expanduser() if root else base / 'scratch'
            if not scratch.is_absolute() or scratch == base or scratch == base/'current' or scratch.is_relative_to(base/'releases'):
                raise ValueError('Choose a separate absolute directory for scratch')
            ancestor = next((p for p in (scratch, *scratch.parents) if p.is_dir()), None)
            if ancestor is None or subprocess.run(['git', '-C', str(ancestor), 'rev-parse', '--git-dir'], capture_output=True).returncode == 0:
                raise ValueError('Choose a scratch location outside all source repositories')
            Store(scratch).init_root()
            data = {'version': 1, 'root': str(scratch), 'projects': {}}
        for common, mains in enrolled.items():
            known = data['projects'].get(common, [])
            for main in set(mains) - set(known):
                ns = namespace_for(common, main)
                if any(os.path.lexists(scratch / directory / ns) for directory in ('state','tasks','locks')):
                    raise ValueError('Existing scratch data in a newly requested namespace; reconcile before reenrollment')
            data['projects'][common] = sorted(set(known) | set(mains))
        runtime(base)
        atomic_file(SETTINGS, json_bytes(data))
        if not plist.exists():
            atomic_file(plist, plistlib.dumps(job))
        domain = 'gui/' + str(os.getuid())
        loaded = subprocess.run(['launchctl', 'print', domain + '/' + LABEL], capture_output=True, text=True)
        if loaded.returncode:
            subprocess.run(['launchctl', 'bootstrap', domain, str(plist)], check=True)
        elif str(plist) not in loaded.stdout or str(base/'current/cleanup_host.py') not in loaded.stdout:
            raise ValueError('Loaded service differs from the expected job')
        return {'job': LABEL, 'daily_local_time': '03:15', 'root': str(scratch),
                'projects': len(data['projects']), 'lanes': sum(map(len, data['projects'].values()))}
    finally:
        os.close(lock)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    setup = commands.add_parser('setup', help='enroll registered Main lanes and install the macOS daily job')
    setup.add_argument('--project', action='append', required=True)
    setup.add_argument('--root', help='new empty private directory on first setup')
    run = commands.add_parser('sweep', help='preview by default')
    run.add_argument('--apply', action='store_true', help='expire eligible managed scratch')
    repair = commands.add_parser('reconcile', help='verify volume and task identity without deleting payloads')
    repair.add_argument('--apply', action='store_true', help='save verified identity metadata only')
    args = parser.parse_args()
    try:
        if args.command == 'setup':
            result = install(args.project, args.root)
        else:
            result = sweep(apply=args.apply, identity_only=args.command == 'reconcile')
        print(json.dumps(result))
    except (OSError, ValueError, UnsafeStoreError, subprocess.SubprocessError) as exc:
        parser.exit(1, str(exc) + '\n')


if __name__ == '__main__':
    main()
