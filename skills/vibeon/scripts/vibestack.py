#!/usr/bin/env python3
"""Local opt-in coordination records; does not activate or run a workflow."""
from __future__ import annotations

import argparse
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid
import tempfile
from contextlib import contextmanager
from datetime import datetime

MARK_BEGIN = b"# >>> vibestack managed >>>\n"
MARK_END = b"# <<< vibestack managed <<<\n"
ROUTING = MARK_BEGIN + (
    b"Vibestack is OFF by default. Only literal user /vibeon or $vibeon invokes "
    b".agents/skills/vibeon/SKILL.md. Bare activation plans; build requires "
    b"an explicit scope. /vibeoff or a user stop turns it off. "
    b"A VIBESTACK_PACKET executor follows its packet only; it is not autonomous Main.\n"
) + MARK_END
EXCLUDE = MARK_BEGIN + b"/.agents/skills/vibeon\n" + MARK_END
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
HEX = re.compile(r"^[a-f0-9]{64}$")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
EFFORTS = ('none', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'ultra')
WORK_STYLES = ('unified', 'project', 'errand')  # Older clients and immutable evaluations.


class Conflict(Exception):
    pass


def checked_id(value: str, label: str) -> str:
    if not isinstance(value, str) or not ID.fullmatch(value) or '..' in value:
        raise Conflict(f"Invalid {label}")
    return value


def git(project: Path, *args: str) -> str:
    try:
        return subprocess.check_output(
            ['git', '-C', str(project), *args], stderr=subprocess.DEVNULL, text=True
        ).strip()
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        raise Conflict('Project must be an existing Git worktree') from exc


def identify(project: str) -> tuple[Path, Path, str]:
    path = Path(project).expanduser().resolve(strict=True)
    root = Path(git(path, 'rev-parse', '--show-toplevel')).resolve()
    common_text = git(root, 'rev-parse', '--git-common-dir')
    common = Path(common_text)
    if not common.is_absolute():
        common = root / common
    return root, common.resolve(strict=True), git(root, 'rev-parse', 'HEAD')


def worktree_id(root: Path) -> str:
    return hashlib.sha256(os.fsencode(str(root))).hexdigest()


def file_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def package_files(source: Path) -> dict[str, bytes]:
    if source.is_symlink() or not source.is_dir():
        raise Conflict('Skill source is missing or is a symlink')
    result = {}
    for directory, subdirs, files in os.walk(source, followlinks=False):
        for name in subdirs + files:
            item = Path(directory) / name
            if item.is_symlink():
                raise Conflict('Skill source must not contain symlinks')
        for name in files:
            item = Path(directory) / name
            if not item.is_file():
                raise Conflict('Skill source contains a non-regular file')
            relative = item.relative_to(source)
            if '__pycache__' in relative.parts or item.suffix in ('.pyc', '.pyo'):
                continue
            result[relative.as_posix()] = item.read_bytes()
    if not {'SKILL.md', 'agents/openai.yaml', 'scripts/vibestack.py'} <= result.keys():
        raise Conflict('Skill package is incomplete')
    return result


def package_digest(files: dict[str, bytes]) -> str:
    h = hashlib.sha256()
    for name, data in sorted(files.items()):
        name_bytes = name.encode('utf8')
        h.update(len(name_bytes).to_bytes(8, 'big'))
        h.update(name_bytes)
        h.update(len(data).to_bytes(8, 'big'))
        h.update(data)
    return h.hexdigest()


def read_regular(path: Path, default: bytes | None = None) -> bytes | None:
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise Conflict(f'Unsafe managed path: {path.name}')
    return path.read_bytes() if path.exists() else default


def load_json(path: Path, default=None):
    data = read_regular(path)
    if data is None:
        return default
    try:
        return json.loads(data)
    except (ValueError, UnicodeDecodeError) as exc:
        raise Conflict(f'Invalid managed record: {path.name}') from exc


def encoded(data) -> bytes:
    return (json.dumps(data, ensure_ascii=True, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def atomic_write(path: Path, data: bytes, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(prefix='.vibestack-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.lexists(name):
            os.unlink(name)


@contextmanager
def locked(common: Path):
    # Lock the pre-existing Git common directory: no lock artifacts on refusal.
    fd = os.open(common, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def marker_count(data: bytes) -> tuple[int, int]:
    return data.count(MARK_BEGIN), data.count(MARK_END)


def managed_append(data: bytes, block: bytes) -> bytes:
    return (b'\n' if data and not data.endswith(b'\n') else b'') + block


def remove_managed_block(data: bytes, block: bytes) -> bytes:
    before, after = data.split(block, 1)
    separator = b'\n' if before and after and not before.endswith(b'\n') and not after.startswith(b'\n') else b''
    return before + separator + after


def docs_ref(root: Path, common: Path) -> dict:
    primary = Path(git(root, 'worktree', 'list', '--porcelain').splitlines()[0][9:])
    for path in (root / '.company-docs.json', primary / '.company-docs.json', common / 'company-documentation.json', common / '.company-docs.json'):
        if path.is_file() and not path.is_symlink():
            return {'state': 'found', 'path': str(path)}
    return {'state': 'unresolved', 'path': None}


def installation_paths(root: Path, common: Path) -> dict[str, Path]:
    base = common / 'vibestack'
    return {'base': base, 'pair': base / 'pair.json', 'receipt': base / 'worktrees' / (worktree_id(root) + '.json'),
            'agents': root / 'AGENTS.md', 'link': root / '.agents' / 'skills' / 'vibeon',
            'exclude': common / 'info' / 'exclude'}


def validate_parent_paths(root: Path, common: Path) -> None:
    for p in (root / '.agents', root / '.agents' / 'skills', common / 'vibestack',
              common / 'vibestack' / 'worktrees', common / 'vibestack' / 'releases',
              common / 'vibestack' / 'sessions', common / 'vibestack' / 'evaluations', common / 'vibestack' / 'lanes',
              common / 'vibestack' / 'launchers', common / 'vibestack' / 'write-history', common / 'vibestack' / 'commitments', common / 'vibestack' / 'adoption', common / 'info'):
        if p.is_symlink() or (p.exists() and not p.is_dir()):
            raise Conflict('Managed parent is not a directory')


def link_target(link: Path) -> str | None:
    if not os.path.lexists(link):
        return None
    if not link.is_symlink():
        raise Conflict('Existing skill is not owned by Vibestack')
    return os.readlink(link)


def install(project: str, main: str, executor: str | None, host: str) -> dict:
    checked_id(main, 'main thread'); checked_id(host, 'host')
    if executor is not None: checked_id(executor, 'executor thread')
    if main == executor:
        raise Conflict('Main and executor must differ')
    root, common, head = identify(project)
    invoked = Path(__file__).absolute()
    if invoked.is_symlink() or invoked.parent.is_symlink():
        raise Conflict('Skill source script or scripts directory is a symlink')
    source_link = invoked.parent.parent
    source = source_link.resolve()
    if source_link.is_symlink():
        # The one permitted package link is our own installed release link.
        if source.name != 'skill' or not HEX.fullmatch(source.parent.name) or source.parent.parent.name != 'releases' or source.parent.parent.parent.name != 'vibestack':
            raise Conflict('Skill source is a foreign symlink')
    files = package_files(source)
    digest = package_digest(files)
    if source_link.is_symlink() and source.parent.name != digest:
        raise Conflict('Installed skill release does not match its digest')
    p = installation_paths(root, common)
    release = p['base'] / 'releases' / digest / 'skill'
    pair = {'main_thread': main, 'executor_thread': executor, 'host': host}
    with locked(common):
        validate_parent_paths(root, common)
        existing_pair = load_json(p['pair'])
        if executor is None and existing_pair is not None:
            if (not isinstance(existing_pair, dict) or set(existing_pair) != set(pair)
                    or existing_pair['main_thread'] != main or existing_pair['host'] != host):
                raise Conflict('Existing thread pairing conflicts')
            if existing_pair['executor_thread'] is not None:
                checked_id(existing_pair['executor_thread'], 'executor thread')
            pair = existing_pair
        receipt = load_json(p['receipt'])
        agents = read_regular(p['agents'], b'')
        exclude = read_regular(p['exclude'], b'')
        target = link_target(p['link'])
        if existing_pair is not None and existing_pair != pair:
            raise Conflict('Existing thread pairing conflicts')
        if release.parent.is_symlink() or (release.parent.exists() and not release.parent.is_dir()):
            raise Conflict('Existing release directory conflicts')
        if release.exists() or release.is_symlink():
            if release.is_symlink() or package_digest(package_files(release)) != digest:
                raise Conflict('Existing release conflicts')
        if receipt is not None:
            verify_owned(root, p, receipt, agents, exclude, target)
            if receipt.get('digest') != digest:
                raise Conflict('Installed release differs; explicit upgrade is unsupported')
            return {'result': 'already_installed', 'worktree': str(root), 'digest': digest, 'head': head,
                    'documentation': docs_ref(root, common)}
        if target is not None or marker_count(agents) != (0, 0):
            raise Conflict('Existing skill or routing block is not owned')
        if marker_count(exclude) not in ((0, 0), (1, 1)):
            raise Conflict('Existing ignore block conflicts')
        if marker_count(exclude) == (1, 1) and EXCLUDE not in exclude:
            raise Conflict('Existing ignore block was modified')
        if marker_count(exclude) == (1, 1) and existing_pair is None:
            raise Conflict('Existing ignore block is not owned')
        appended = managed_append(agents, ROUTING)
        exclude_appended = managed_append(exclude, EXCLUDE) if marker_count(exclude) == (0, 0) else b''
        record = {'version': 1, 'root': str(root), 'digest': digest, 'link_target': str(release),
                  'routing_b64': base64.b64encode(appended).decode(), 'routing_sha256': file_hash(appended),
                  'agents_was_missing': not p['agents'].exists()}
        if exclude_appended:
            record_exclude = {'block_b64': base64.b64encode(exclude_appended).decode(), 'sha256': file_hash(exclude_appended)}
        else:
            record_exclude = load_json(p['base'] / 'exclude.json')
            if not isinstance(record_exclude, dict):
                raise Conflict('Missing shared ignore receipt')
            try:
                prior_block = base64.b64decode(record_exclude['block_b64'], validate=True)
                if (file_hash(prior_block) != record_exclude['sha256'] or
                        not prior_block.endswith(EXCLUDE) or exclude.count(prior_block) != 1):
                    raise ValueError('invalid shared ignore block')
            except (KeyError, TypeError, ValueError) as exc:
                raise Conflict('Shared ignore receipt conflicts') from exc
        # Capture exactly the touched paths; restore them if a later operation fails.
        touched = [p['pair'], p['receipt'], p['agents'], p['exclude'], p['base'] / 'exclude.json']
        snapshots = {x: (read_regular(x), x.stat().st_mode & 0o777 if x.exists() else 0o600) for x in touched}
        created_release = False
        try:
            if not release.exists():
                release.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                stage = Path(tempfile.mkdtemp(prefix='.skill-', dir=release.parent))
                try:
                    for name, content in files.items():
                        dest = stage / name
                        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                        dest.write_bytes(content)
                        dest.chmod(0o600)
                    os.rename(stage, release)
                    created_release = True
                finally:
                    if stage.exists():
                        shutil.rmtree(stage)
            atomic_write(p['pair'], encoded(pair))
            if exclude_appended:
                atomic_write(p['exclude'], exclude + exclude_appended, snapshots[p['exclude']][1])
                atomic_write(p['base'] / 'exclude.json', encoded(record_exclude))
            atomic_write(p['agents'], agents + appended, snapshots[p['agents']][1])
            p['link'].parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            os.symlink(str(release), p['link'])
            atomic_write(p['receipt'], encoded(record))
        except Exception:
            if p['link'].is_symlink() and os.readlink(p['link']) == str(release):
                p['link'].unlink()
            for path, (content, mode) in snapshots.items():
                if content is None:
                    if path.exists(): path.unlink()
                else:
                    atomic_write(path, content, mode)
            if created_release:
                shutil.rmtree(release)
            raise
        return {'result': 'installed', 'worktree': str(root), 'digest': digest, 'head': head,
                'documentation': docs_ref(root, common)}


def verify_owned(root: Path, p: dict[str, Path], receipt: dict, agents: bytes, exclude: bytes, target: str | None) -> bytes:
    try:
        block = base64.b64decode(receipt['routing_b64'], validate=True)
        digest = receipt['digest']
        expected_target = str(p['base'] / 'releases' / digest / 'skill')
        if (receipt['version'] != 1 or receipt['root'] != str(root) or not HEX.fullmatch(digest)
                or receipt['link_target'] != expected_target or target != expected_target
                or file_hash(block) != receipt['routing_sha256'] or not block.endswith(ROUTING)
                or marker_count(agents) != (1, 1) or agents.count(block) != 1
                or marker_count(exclude) != (1, 1) or EXCLUDE not in exclude):
            raise ValueError('ownership mismatch')
        shared = load_json(p['base'] / 'exclude.json')
        shared_block = base64.b64decode(shared['block_b64'], validate=True)
        if file_hash(shared_block) != shared['sha256'] or not shared_block.endswith(EXCLUDE) or exclude.count(shared_block) != 1:
            raise ValueError('ignore mismatch')
        if package_digest(package_files(Path(expected_target))) != digest:
            raise ValueError('release mismatch')
        return block
    except (KeyError, TypeError, ValueError, AttributeError, OSError) as exc:
        raise Conflict('Managed installation was modified or is incomplete') from exc


def upgrade(project: str) -> dict:
    """Replace only the owned package link and receipt; retain all task state."""
    root, common, _ = identify(project)
    p = installation_paths(root, common)
    files = package_files(Path(__file__).resolve().parents[1])
    digest = package_digest(files)
    release = p['base'] / 'releases' / digest / 'skill'
    with locked(common):
        validate_parent_paths(root, common)
        receipt = load_json(p['receipt'])
        if receipt is None: raise Conflict('Install before upgrading')
        verify_owned(root, p, receipt, read_regular(p['agents'], b''), read_regular(p['exclude'], b''), link_target(p['link']))
        if receipt['digest'] == digest: return {'result': 'unchanged', 'digest': digest}
        if release.parent.is_symlink() or release.is_symlink(): raise Conflict('Unsafe release directory')
        if release.exists():
            if package_digest(package_files(release)) != digest: raise Conflict('Conflicting release')
        else:
            release.parent.mkdir(parents=True, exist_ok=True)
            stage = Path(tempfile.mkdtemp(prefix='.upgrade-', dir=release.parent))
            try:
                for name, data in files.items():
                    dest = stage / name; dest.parent.mkdir(parents=True, exist_ok=True); dest.write_bytes(data)
                os.rename(stage, release)
            finally:
                if stage.exists(): shutil.rmtree(stage)
        temporary = p['link'].parent / ('.vibeon-' + uuid.uuid4().hex)
        original = read_regular(p['receipt'])
        try:
            os.symlink(str(release), temporary)
            os.replace(temporary, p['link'])
            atomic_write(p['receipt'], encoded({**receipt, 'digest': digest, 'link_target': str(release)}))
        except Exception:
            if temporary.is_symlink(): temporary.unlink()
            os.symlink(receipt['link_target'], temporary); os.replace(temporary, p['link'])
            atomic_write(p['receipt'], original)
            raise
    return {'result': 'upgraded', 'digest': digest, 'state': 'preserved'}


def uninstall(project: str) -> dict:
    root, common, _ = identify(project)
    p = installation_paths(root, common)
    with locked(common):
        validate_parent_paths(root, common)
        for launcher in (p['base'] / 'launchers').glob('*.json'):
            if load_json(launcher).get('target') == str(root):
                raise Conflict('Remove owned chat-folder launchers before uninstalling their target skill')
        if (p['base'] / 'worktrees' / ('activation-' + worktree_id(root) + '.json')).exists():
            raise Conflict('Remove the owned activation hook before uninstalling the skill')
        if (p['base'] / 'worktrees' / ('hooks-' + worktree_id(root) + '.json')).exists():
            raise Conflict('Remove the owned recovery hook before uninstalling the skill')
        receipt = load_json(p['receipt'])
        if receipt is None:
            raise Conflict('No owned installation for this worktree')
        agents = read_regular(p['agents'], b''); exclude = read_regular(p['exclude'], b'')
        block = verify_owned(root, p, receipt, agents, exclude, link_target(p['link']))
        others = [f for f in (p['base'] / 'worktrees').glob('*.json') if f != p['receipt']]
        shared_path = p['base'] / 'exclude.json'
        shared = load_json(shared_path)
        shared_block = base64.b64decode(shared['block_b64'], validate=True)
        new_agents = remove_managed_block(agents, block)
        new_exclude = remove_managed_block(exclude, shared_block) if not others else exclude
        snapshots = {x: (read_regular(x), x.stat().st_mode & 0o777 if x.exists() else 0o600)
                     for x in (p['agents'], p['exclude'], p['receipt'], shared_path)}
        try:
            if receipt.get('agents_was_missing') and not new_agents:
                p['agents'].unlink()
            else:
                atomic_write(p['agents'], new_agents, snapshots[p['agents']][1])
            if not others:
                atomic_write(p['exclude'], new_exclude, snapshots[p['exclude']][1])
                shared_path.unlink()
            p['link'].unlink()
            p['receipt'].unlink()
        except Exception:
            for path, (content, mode) in snapshots.items():
                if content is not None:
                    atomic_write(path, content, mode)
            if not os.path.lexists(p['link']):
                os.symlink(receipt['link_target'], p['link'])
            raise
        return {'result': 'uninstalled', 'worktree': str(root), 'retained': 'pair, executor choice, releases, sessions and evidence'}


def session_path(common: Path, session_id: str) -> Path:
    return common / 'vibestack' / 'sessions' / (checked_id(session_id, 'session ID') + '.json')


def session_state(common: Path, session_id: str | None) -> dict:
    state = load_json(session_path(common, session_id), {'mode': 'off', 'scope': None}) if session_id else {'mode': 'off', 'scope': None}
    if (not isinstance(state, dict) or state.get('mode') not in ('plan', 'build', 'off')
            or state.get('work_style', 'project') not in WORK_STYLES):
        raise Conflict('Invalid session mode or work style')
    task = state.get('checkpoint')
    if task is not None and (not isinstance(task, dict) or type(task.get('version')) is not int or task['version'] < 1
                             or task.get('phase') not in ('in_progress', 'waiting_executor', 'review', 'ready_to_report', 'complete', 'suspended')):
        raise Conflict('Invalid task checkpoint')
    return {**state, 'work_style': 'unified'}


def write_session(path, state):
    # An in-flight caller pinned to the earlier release can still read this file.
    atomic_write(path, encoded({**state, 'work_style': 'project'}))


def validate_executor(choice: dict) -> dict:
    # Validate record syntax; Main checks current host/model support before use.
    if (not isinstance(choice, dict) or set(choice) != {'model', 'thinking'}
            or not isinstance(choice['model'], str) or not MODEL.fullmatch(choice['model'])
            or choice['thinking'] not in EFFORTS):
        raise Conflict('Executor choice requires a model identifier and supported reasoning-level name')
    return choice


def read_lanes(common: Path):
    return validate_lanes(load_json(common / 'vibestack' / 'lanes.json'))


def validate_lanes(registry):
    if registry is None: return None
    try:
        if set(registry) != {'schema_version', 'lanes'} or registry['schema_version'] != 1 or not registry['lanes']:
            raise ValueError()
        seen = set()
        for name, row in registry['lanes'].items():
            checked_id(name, 'lane')
            if set(row) != {'main_thread', 'executor_thread', 'host', 'executor'}: raise ValueError()
            checked_id(row['host'], 'host')
            for key in ('main_thread', 'executor_thread'):
                value = row[key]
                if key == 'executor_thread' and value is None: continue
                checked_id(value, key)
                if value in seen: raise ValueError()
                seen.add(value)
            if row['executor'] is not None: validate_executor(row['executor'])
    except (TypeError, KeyError, AttributeError, ValueError) as exc:
        raise Conflict('Invalid or overlapping project lanes') from exc
    return registry


def selected_lane(common: Path, session: str | None):
    registry = read_lanes(common)
    if registry is not None and session is not None:
        for name, row in registry['lanes'].items():
            if session in (row['main_thread'], row['executor_thread']): return name, row
    return None, None


def pair_for(common: Path, session: str | None):
    if read_lanes(common) is None: return load_json(common / 'vibestack' / 'pair.json')
    _, row = selected_lane(common, session)
    return {k: row[k] for k in ('main_thread', 'executor_thread', 'host')} if row else None


def lane_state_path(common: Path, session: str, filename: str) -> Path:
    if read_lanes(common) is None: return common / 'vibestack' / filename
    name, row = selected_lane(common, session)
    if row is None or row['main_thread'] != session: raise Conflict('Select the registered Main for this lane')
    parent = common / 'vibestack' / 'lanes' / name
    for path in (parent.parent, parent):
        if path.is_symlink() or (path.exists() and not path.is_dir()): raise Conflict('Unsafe lane directory')
    return parent / filename


def bind_pair(common: Path, session: str, pair: dict):
    # Caller holds the project lock; the registered Main/host cannot change here.
    existing = pair_for(common, session)
    if not existing or pair['main_thread'] != existing['main_thread'] or pair['host'] != existing['host']:
        raise Conflict('Executor binding changes the registered Main or host')
    registry = read_lanes(common)
    if registry is None:
        atomic_write(common / 'vibestack' / 'pair.json', encoded(pair)); return
    name, row = selected_lane(common, session)
    if row['main_thread'] != session: raise Conflict('Only Main can bind its executor')
    worker = checked_id(pair['executor_thread'], 'executor thread')
    for other, entry in registry['lanes'].items():
        if worker == entry['main_thread'] or (other != name and worker == entry['executor_thread']):
            raise Conflict('Executor identity belongs to another lane')
    registry['lanes'][name] = {**row, **pair}
    atomic_write(common / 'vibestack' / 'lanes.json', encoded(registry))


def executor_settings(common: Path, session: str | None = None) -> dict:
    if read_lanes(common) is not None:
        _, row = selected_lane(common, session)
        if row is None: return {'state': 'lane_required', 'model': None, 'thinking': None}
        choice = row['executor']
        return {'state': 'selected', **choice} if choice else {'state': 'selection_required', 'model': None, 'thinking': None}
    choice = load_json(common / 'vibestack' / 'executor.json')
    if choice is None:
        return {'state': 'selection_required', 'model': None, 'thinking': None}
    return {'state': 'selected', **validate_executor(choice)}


def set_executor(project: str, model: str, thinking: str, session: str | None = None) -> dict:
    root, common, _ = identify(project)
    choice = validate_executor({'model': model, 'thinking': thinking})
    path = common / 'vibestack' / 'executor.json'
    with locked(common):
        validate_parent_paths(root, common)
        registry = read_lanes(common)
        if registry is not None:
            name, row = selected_lane(common, session)
            if row is None or row['main_thread'] != session: raise Conflict('Executor selection requires this lane\'s Main session')
            registry['lanes'][name]['executor'] = choice
            atomic_write(common / 'vibestack' / 'lanes.json', encoded(registry))
            return {'state': 'selected', **choice, 'lane': name, 'grants_authority': False}
        if load_json(common / 'vibestack' / 'pair.json') is None:
            raise Conflict('Project has no installation pairing')
        read_regular(path)
        atomic_write(path, encoded(choice))
    return {'state': 'selected', **choice, 'grants_authority': False}


def explicit_standing_choice(saved):
    # Validate the receipt structure. Main checks the actual user instruction.
    turn = saved.get('user_turn')
    try:
        return (saved.get('choice') == 'routine_for_pair' and isinstance(turn, str)
                and uuid.UUID(turn).int != 0 and str(uuid.UUID(turn)) == turn)
    except ValueError:
        return False


def dispatch_preference(common, pair):
    if not pair or not pair.get('executor_thread'):
        return {'policy': 'ask'}
    path = lane_state_path(common, pair['main_thread'], 'dispatch-policy.json')
    saved = load_json(path)
    if isinstance(saved, dict) and saved.get('pair') == pair and saved.get('policy') in ('standing', 'ask') and isinstance(saved.get('source'), str) and saved['source'].strip():
        if saved['policy'] == 'standing':
            if not explicit_standing_choice(saved):
                return {'policy': 'ask'}
            return {'policy': 'standing', 'source': saved['source'], 'user_turn': saved['user_turn']}
        return {'policy': 'ask', 'source': saved['source']}
    return {'policy': 'ask'}


def routine_handoff(pair, preference):
    if not pair or not pair.get('executor_thread'):
        return 'needs_pair'
    if preference['policy'] == 'standing':
        return 'use_standing'
    return 'ask_for_task' if preference.get('source') else 'offer_three_choices'


def set_dispatch_preference(project, session, policy, source, *, user_turn=None, choice=None,
                            expected_pair=None, expected_executor=None, expected_saved=None):
    root, common, _ = identify(project)
    with locked(common):
        validate_parent_paths(root, common)
        pair = pair_for(common, session)
        if not pair or session != pair['main_thread'] or not pair.get('executor_thread'):
            raise Conflict('Select the registered Main and its existing executor')
        if expected_pair is not None and expected_pair != pair:
            raise Conflict('Registered pair changed; reconcile before saving permission')
        if expected_executor is not None and executor_settings(common, session) != expected_executor:
            raise Conflict('Executor settings changed; reconcile before saving permission')
        if policy not in ('standing', 'ask') or not isinstance(source, str) or not 0 < len(source.strip()) <= 500:
            raise Conflict('Provide the dispatch preference and a reference to the user instruction')
        path = lane_state_path(common, session, 'dispatch-policy.json')
        saved = load_json(path)
        if expected_saved is not None and saved != expected_saved:
            raise Conflict('Preference changed before confirmation')
        row = {'pair': pair, 'policy': policy, 'source': source.strip()}
        if policy == 'standing':
            row.update(user_turn=user_turn, choice=choice)
            if not explicit_standing_choice(row):
                raise Conflict('Standing permission needs an explicit routine_for_pair choice and user turn UUID')
        atomic_write(path, encoded(row))
        return dispatch_preference(common, pair)


def status(project: str, session_id: str | None) -> dict:
    root, common, head = identify(project)
    p = installation_paths(root, common)
    receipt = load_json(p['receipt'])
    session = session_state(common, session_id)
    try:
        validate_parent_paths(root, common)
        agents = read_regular(p['agents'], b'')
        target = link_target(p['link'])
        if receipt is None:
            integrity = 'foreign_or_unowned' if target is not None or marker_count(agents) != (0, 0) else 'not_installed'
        else:
            exclude = read_regular(p['exclude'], b'')
            verify_owned(root, p, receipt, agents, exclude, target)
            integrity = 'valid'
    except (Conflict, OSError):
        integrity = 'damaged' if receipt is not None else 'foreign_or_unowned'
    registry = read_lanes(common)
    lane, _ = selected_lane(common, session_id)
    pair = pair_for(common, session_id)
    preference = dispatch_preference(common, pair)
    return {'worktree': str(root), 'common_dir': str(common), 'head': head,
            'pair': pair, 'release': receipt.get('digest') if isinstance(receipt, dict) else None,
            'pairing_state': ('lane_required' if registry else 'not_enrolled') if pair is None else ('ready' if pair.get('executor_thread') else 'executor_required'),
            'lane': lane, 'role': ('main' if session_id == pair['main_thread'] else 'executor' if session_id == pair['executor_thread'] else None) if pair else None,
            'lanes': list(registry['lanes']) if registry else [],
            'installed': integrity == 'valid', 'integrity': integrity,
            'executor': executor_settings(common, session_id), 'dispatch_preference': preference,
            'execution_default': 'main', 'executor_optional': True,
            'routine_handoff': routine_handoff(pair, preference),
            'documentation': docs_ref(root, common), 'session': session,
            'grants_authority': False}


def set_session(project: str, session_id: str, mode: str, scope: str | None, work_style: str | None = None) -> dict:
    _, common, _ = identify(project)
    if read_lanes(common) is not None:
        pair = pair_for(common, session_id)
        if not pair or pair['main_thread'] != session_id: raise Conflict('Only a registered Main can activate its own lane')
    path = session_path(common, session_id)
    if mode not in ('plan', 'build', 'off') or (work_style is not None and work_style not in WORK_STYLES):
        raise Conflict('Invalid session mode or work style')
    if mode == 'build' and (not scope or not scope.strip()):
        raise Conflict('Build mode requires a scope')
    if scope is not None and len(scope) > 4000:
        raise Conflict('Scope is too long')
    with locked(common):
        validate_parent_paths(*identify(project)[:2])
        if load_json(common / 'vibestack' / 'pair.json') is None:
            raise Conflict('Project has no installation pairing')
        previous = session_state(common, session_id)
        state = {'session_id': session_id, 'mode': mode, 'scope': scope.strip() if mode != 'off' and scope else None,
                 'work_style': 'unified', 'grants_authority': False}
        if mode == 'build':
            same = previous['mode'] == mode and previous.get('scope') == state['scope']
            state['build_id'] = previous.get('build_id') if same else str(uuid.uuid4())
        if 'registration_failure' in previous:
            state['registration_failure'] = previous['registration_failure']
        if 'checkpoint' in previous:
            state['checkpoint'] = previous['checkpoint']
            if mode == 'off':
                state['checkpoint'] = {**previous['checkpoint'], 'phase': 'suspended',
                                       'version': previous['checkpoint']['version'] + 1}
            elif previous['mode'] == 'build' and (mode != 'build' or previous.get('scope') != state['scope']):
                # Scope or hold changes invalidate stale writes even if the old scope returns.
                state['checkpoint'] = {**previous['checkpoint'], 'needs_reconciliation': True,
                                       'version': previous['checkpoint']['version'] + 1}
        write_session(path, state)
    return state


def record(project: str, input_path: str) -> dict:
    _, common, _ = identify(project)
    try:
        obj = json.loads(Path(input_path).read_text(encoding='utf8'),
                         parse_constant=lambda _value: (_ for _ in ()).throw(ValueError('Non-finite number')))
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        raise Conflict('Evaluation input is not valid JSON') from exc
    required = {'run_id', 'case_id', 'recorded_at', 'candidate', 'mode', 'expected', 'observed', 'result', 'evidence', 'models', 'metrics', 'follow_up'}
    if not isinstance(obj, dict) or not required <= set(obj) or set(obj) - required - {'work_style', 'lane', 'continuation'}:
        raise Conflict('Evaluation fields are incomplete or unexpected')
    registry = read_lanes(common)
    if 'lane' in obj: checked_id(obj['lane'], 'evaluation lane')
    if registry is not None and obj.get('lane') not in registry['lanes']:
        raise Conflict('Evaluation must identify its registered lane')
    if obj.get('continuation', 'unknown') not in ('ordinary', 'persistent', 'goal', 'unknown'):
        raise Conflict('Invalid host continuation type')
    if 'work_style' in obj and obj['work_style'] not in WORK_STYLES:
        raise Conflict('Invalid evaluation work style')
    checked_id(obj['run_id'], 'run ID'); checked_id(obj['case_id'], 'case ID')
    candidate = obj['candidate']
    if not isinstance(candidate, dict) or set(candidate) != {'vibestack_digest', 'project_revision', 'worktree'} or any(not isinstance(v, str) or not v.strip() for v in candidate.values()):
        raise Conflict('Candidate identity is required')
    if not HEX.fullmatch(candidate['vibestack_digest']):
        raise Conflict('Candidate digest must be SHA-256')
    if obj['mode'] not in ('plan', 'build', 'off') or obj['result'] not in ('pass', 'fail', 'blocked', 'not_run'):
        raise Conflict('Invalid evaluation mode or result')
    if not isinstance(obj['evidence'], list) or any(not isinstance(x, str) or not x.strip() for x in obj['evidence']) or (obj['result'] == 'pass' and not obj['evidence']):
        raise Conflict('Evidence is invalid or missing')
    if any(not isinstance(obj[k], str) or not obj[k].strip() for k in ('recorded_at', 'expected', 'observed')):
        raise Conflict('Evaluation details are required')
    try:
        timestamp = datetime.fromisoformat(obj['recorded_at'].replace('Z', '+00:00'))
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise ValueError('timezone required')
    except ValueError as exc:
        raise Conflict('Evaluation timestamp must be timezone-aware ISO 8601') from exc
    if not isinstance(obj['models'], (dict, list)) or not isinstance(obj['metrics'], dict):
        raise Conflict('Models and metrics must be structured')
    if obj['follow_up'] is not None and not isinstance(obj['follow_up'], (str, dict)):
        raise Conflict('Invalid follow-up')
    if 'outcome' in obj['metrics']:
        import outcomes
        try:
            outcomes.validate(obj)
        except outcomes.v.Conflict as exc:
            raise Conflict(str(exc)) from exc
    content = encoded(obj)
    if len(content) > 64_000:
        raise Conflict('Evaluation is too large')
    with locked(common):
        validate_parent_paths(*identify(project)[:2])
        if load_json(common / 'vibestack' / 'pair.json') is None:
            raise Conflict('Project has no installation pairing')
        parent = common / 'vibestack' / 'evaluations'
        if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
            raise Conflict('Unsafe evaluation directory')
        parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = parent / (obj['run_id'] + '.json')
        fd, temporary = tempfile.mkstemp(prefix='.evaluation-', dir=parent)
        try:
            with os.fdopen(fd, 'wb') as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(content); stream.flush(); os.fsync(stream.fileno())
            try:
                os.link(temporary, path, follow_symlinks=False)
            except FileExistsError as exc:
                raise Conflict('Evaluation run already exists') from exc
        finally:
            if os.path.lexists(temporary):
                os.unlink(temporary)
    return {'result': 'recorded', 'run_id': obj['run_id'], 'path': str(path)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for name in ('install', 'status', 'executor', 'dispatch-policy', 'session', 'record', 'uninstall', 'upgrade'):
        sub.add_parser(name).add_argument('--project', required=True)
    commands = sub.choices
    commands['install'].add_argument('--main-thread', required=True)
    commands['install'].add_argument('--executor-thread', help='Omit to enroll without creating an executor; reuse any saved pairing')
    commands['install'].add_argument('--host', default='local')
    commands['status'].add_argument('--session')
    commands['executor'].add_argument('--model', required=True)
    commands['executor'].add_argument('--thinking', choices=EFFORTS, required=True)
    commands['executor'].add_argument('--session', help='Required for a project with multiple Main/executor pairs')
    commands['dispatch-policy'].add_argument('--session', required=True)
    commands['dispatch-policy'].add_argument('--policy', choices=('standing', 'ask'), required=True)
    commands['dispatch-policy'].add_argument('--user-turn', help='UUID of the explicit standing instruction')
    commands['dispatch-policy'].add_argument('--choice', choices=('routine_for_pair',))
    commands['dispatch-policy'].add_argument('--source', required=True, help='Reference to the user instruction for this pair')
    commands['session'].add_argument('--session', required=True)
    commands['session'].add_argument('--mode', choices=('plan', 'build', 'off'), required=True)
    commands['session'].add_argument('--scope')
    commands['session'].add_argument('--work-style', choices=WORK_STYLES)
    commands['record'].add_argument('--input', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'install': result = install(args.project, args.main_thread, args.executor_thread, args.host)
        elif args.command == 'upgrade': result = upgrade(args.project)
        elif args.command == 'uninstall': result = uninstall(args.project)
        elif args.command == 'status': result = status(args.project, args.session)
        elif args.command == 'executor': result = set_executor(args.project, args.model, args.thinking, args.session)
        elif args.command == 'dispatch-policy': result = set_dispatch_preference(args.project, args.session, args.policy, args.source, user_turn=args.user_turn, choice=args.choice)
        elif args.command == 'session': result = set_session(args.project, args.session, args.mode, args.scope, args.work_style)
        else: result = record(args.project, args.input)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (Conflict, OSError) as exc:
        print(json.dumps({'error': str(exc)}), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
