"""File decisions for an already validated and exclusively leased task tree."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

AREAS = ('temporary', 'compiler-cache', 'copies')
TEMP_TYPES = frozenset((
    '.py .pyc .swift .sh .zsh .bash .js .jsx .ts .tsx .cjs .mjs .mts .sql '
    '.html .css .map .log .tmp .out .err .stdout .stderr .png .jpg .jpeg .webp'
).split())
MODULES = {'.pcm': (b'CPCH', bytes.fromhex('cffaedfe')), '.swiftmodule': (bytes.fromhex('e29ca80e'),)}
_DIR = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
_READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def identity(st):
    return st.st_dev, st.st_ino, st.st_mode, st.st_size, st.st_ctime_ns, st.st_mtime_ns


def visible_use(payload):
    """Check visible user processes in addition to the mandatory task lease."""
    prefix = str(payload) + '/'
    if sys.platform == 'darwin':
        result = subprocess.run(['/usr/sbin/lsof', '-nP', '-Fn', '-u', str(os.getuid())],
                                capture_output=True, timeout=6, check=True)
        if result.stderr or not result.stdout:
            raise OSError('Open file check incomplete')
        own = False
        for line in result.stdout.splitlines():
            if line.startswith(b'p'):
                own = line[1:] == str(os.getpid()).encode()
            elif not own and line.startswith(b'n/'):
                name = os.fsdecode(line[1:])
                if name == str(payload) or name.startswith(prefix):
                    return True
    elif sys.platform.startswith('linux'):
        visible = restricted = False
        for process in Path('/proc').iterdir():
            if not process.name.isdigit() or process.name == str(os.getpid()):
                continue
            try:
                if process.stat().st_uid != os.getuid():
                    continue
                descriptors = process / 'fd'
                # A process can have a public PID but a descriptor directory owned
                # by another account. Only inspect the current user's visible set.
                if descriptors.stat().st_uid != os.getuid():
                    continue
                for link in [process / 'cwd', *descriptors.iterdir()]:
                    try:
                        name = os.readlink(link)
                    except FileNotFoundError:
                        continue
                    except PermissionError:
                        # Linux may hide an individual process link (including cwd)
                        # from the same user. Keep checking all visible descriptors.
                        restricted = True
                        continue
                    visible = True
                    if name == str(payload) or name.startswith(prefix):
                        return True
            except (FileNotFoundError, ProcessLookupError):
                continue
        if restricted and not visible:
            raise OSError('Open file check unavailable')
    else:
        raise OSError('Open file check unavailable')
    return False


def file_hash(path, expected=None, *, different_from=None, forbidden_directory=None):
    """Read a regular file through no-follow directory descriptors."""
    directory = os.open('/', _DIR)
    try:
        for part in path.parts[1:-1]:
            child = os.open(part, _DIR, dir_fd=directory)
            os.close(directory)
            directory = child
            if forbidden_directory is not None:
                # Resolve the physical boundary, including case-insensitive aliases and
                # paths whose relative part descends back into managed storage.
                current = os.fstat(directory)
                if (current.st_dev, current.st_ino) == forbidden_directory:
                    raise ValueError('A durable destination cannot be inside managed storage')
        fd = os.open(path.name, _READ, dir_fd=directory)
        with os.fdopen(fd, 'rb') as stream:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid():
                raise ValueError('A verified copy requires separate user-owned regular files')
            if different_from and identity(st)[:2] == different_from[:2]:
                raise ValueError('The durable file must be independent of the scratch copy')
            if expected is not None and expected != identity(st):
                raise ValueError('Source changed during verification')
            digest = hashlib.sha256()
            for block in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(block)
            if identity(st) != identity(os.stat(path.name, dir_fd=directory, follow_symlinks=False)):
                raise ValueError('File changed during verification')
            return digest.hexdigest()
    finally:
        os.close(directory)


class Plan:
    def __init__(self, payload, record):
        self.root = payload
        self.areas = record.get('areas', {})
        self.valid = set()
        self.files = {}
        self.groups = {k: {} for k in ('compiler_cache', 'temporary', 'copies', 'protected')}

    def observe(self, path, st, parent_fd):
        rel = Path(path).relative_to(self.root)
        area = rel.parts[0]
        if stat.S_ISDIR(st.st_mode):
            if len(rel.parts) == 1 and self.areas.get(area) == st.st_ino and not st.st_mode & 0o077:
                self.valid.add(area)
            return
        if not stat.S_ISREG(st.st_mode):
            return
        label = 'protected'
        if area in self.valid:
            if area == 'temporary' and rel.suffix.lower() in TEMP_TYPES:
                label = 'temporary'
            elif area == 'copies':
                label = 'copies'
            elif area == 'compiler-cache' and rel.suffix in MODULES:
                fd = os.open(rel.name, _READ, dir_fd=parent_fd)
                try:
                    if identity(os.fstat(fd)) == identity(st) and os.read(fd, 4) in MODULES[rel.suffix]:
                        label = 'compiler_cache'
                finally:
                    os.close(fd)
        self.files[path] = identity(st)
        self.groups[label][path] = st.st_size

    def summary(self):
        return {name: {'files': len(rows), 'bytes': sum(rows.values())}
                for name, rows in self.groups.items()}

    def verify(self, destination):
        """Check each named duplicate. Never enumerate or write the destination."""
        dest = Path(destination)
        if (not dest.is_absolute() or '..' in dest.parts or dest.is_relative_to(self.root.parents[2])
                or not self.groups['copies'] or len(os.fsencode(dest)) > 1024):
            raise ValueError('Use the absolute durable destination outside scratch and populate copies first')
        store = self.root.parents[2].lstat()
        if not stat.S_ISDIR(store.st_mode):
            raise ValueError('Invalid store root')
        digest = hashlib.sha256()
        for path in sorted(self.groups['copies']):
            relative = Path(path).relative_to(self.root / 'copies')
            source = file_hash(Path(path), self.files[path])
            if file_hash(dest / relative, different_from=self.files[path],
                         forbidden_directory=(store.st_dev, store.st_ino)) != source:
                raise ValueError('The saved file does not match its task copy')
            digest.update(json.dumps([str(relative), self.files[path], source]).encode() + b'\n')
        return digest.hexdigest()

    def select(self, record, due, now, seconds):
        selected = dict(self.groups['compiler_cache'])
        if due:
            selected.update(self.groups['temporary'])
            proof = record.get('copy_proof')
            if self.groups['copies'] and proof and now - proof['at'] >= seconds:
                try:
                    if proof['digest'] == self.verify(proof['destination']):
                        selected.update(self.groups['copies'])
                except (ValueError, OSError):
                    pass  # Missing or changed copies stay protected.
        return {name: self.files[name] for name in selected}
