"""Deletion-safe, opt-in scratch storage. No legacy folders are adopted.

All cooperating task processes must hold a lease (``run`` does so automatically).
The reported byte count is the logical size of regular files, not disk usage.
"""
from __future__ import annotations

import contextlib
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
import time
import uuid

import scratch_policy as policy

RETENTION_SECONDS = 7 * 24 * 60 * 60
_OWNER_MARKER = ".vibestack-owner.json"
_NAMESPACE = re.compile(r"[0-9a-f]{64}\Z")
_TASK = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}\Z")


def _valid_task(task):
    return isinstance(task, str) and bool(_TASK.fullmatch(task)) and ".." not in task
_FLAGS = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_DIRECTORY", 0)


class TreeSnapshot:
    """Bounded metadata for a read-only preview or an idle-tree check."""
    def __init__(self, *, preview=False):
        self.preview = preview
        self.links = 0
        self.latest_ns = 0
        self.digest = hashlib.sha256()
        self.files = 0

    def observe(self, path, st):
        self.latest_ns = max(self.latest_ns, st.st_ctime_ns, st.st_mtime_ns)
        self.files += int(stat.S_ISREG(st.st_mode))
        fields = (path, st.st_ino, st.st_mode, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
        self.digest.update(json.dumps(fields).encode() + b"\n")


class UnsafeStoreError(RuntimeError):
    pass


def volume_uuid(path, dev):
    """Return an OS-backed filesystem UUID when available; device numbers can change."""
    try:
        if sys.platform == 'darwin':
            line = subprocess.check_output(['/bin/df', '-P', str(path)], timeout=5).splitlines()[-1]
            device = os.fsdecode(line.split()[0])
            if not device.startswith('/dev/') or os.stat(device).st_rdev != dev:
                return None
            data = subprocess.check_output(['/usr/sbin/diskutil', 'info', '-plist', device], timeout=5)
            value = plistlib.loads(data).get('VolumeUUID')
        elif sys.platform.startswith('linux'):
            value = subprocess.check_output(['findmnt', '-n', '-o', 'UUID', '-T', str(path)],
                                            stderr=subprocess.DEVNULL, text=True, timeout=5).strip()
        else:
            return None
        return str(uuid.UUID(value)) if value else None
    except (OSError, ValueError, IndexError, TypeError, AttributeError, subprocess.SubprocessError, plistlib.InvalidFileException):
        return None


class Store:
    def __init__(self, root):
        self.root = Path(os.path.abspath(os.path.expanduser(os.fspath(root))))
        self._volumes = {}

    def _volume(self, dev):
        if dev not in self._volumes:
            self._volumes[dev] = volume_uuid(self.root, dev)
        return self._volumes[dev]

    def init_root(self):
        """Explicitly initialize a new or empty root; never adopt existing content."""
        if os.path.realpath(self.root) != str(self.root):
            raise UnsafeStoreError("root must be a canonical path without symlinks")
        try:
            self.root.mkdir(mode=0o700, parents=True)
        except FileExistsError:
            pass
        st = os.lstat(self.root)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise UnsafeStoreError("root must be a private directory owned by this user")
        if any(self.root.iterdir()):
            raise UnsafeStoreError("refusing to initialize a populated root")
        for name in ("tasks", "state", "locks"):
            (self.root / name).mkdir(mode=0o700)
        marker = {"version": 1, "id": uuid.uuid4().hex, "dev": st.st_dev, "ino": st.st_ino}
        if self._volume(st.st_dev):
            marker["volume_uuid"] = self._volume(st.st_dev)
        self._write_json(self.root / ".scratch-root.json", marker)
        return self.root

    @staticmethod
    def _write_json(path, data):
        fd, name = tempfile.mkstemp(prefix=".tmp-", dir=path.parent)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(data, f, sort_keys=True, separators=(",", ":"))
                f.flush()
                os.fsync(f.fileno())
            os.replace(name, path)
            dfd = os.open(path.parent, _FLAGS)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        finally:
            if os.path.exists(name):
                os.unlink(name)

    @staticmethod
    def _read_json(path):
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1 or st.st_size > 4096:
                raise UnsafeStoreError("invalid metadata file")
            with os.fdopen(fd, "r") as f:
                fd = -1
                return json.load(f)
        finally:
            if fd >= 0:
                os.close(fd)

    def _root(self):
        try:
            return self._validate_root()
        except FileNotFoundError as exc:
            raise UnsafeStoreError("scratch root is missing or incomplete") from exc

    def _validate_root(self):
        if os.path.realpath(self.root) != str(self.root):
            raise UnsafeStoreError("root path is not canonical")
        st = os.lstat(self.root)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise UnsafeStoreError("invalid root")
        mounts = self._mountpoints()
        if str(self.root) in mounts:
            raise UnsafeStoreError("root is a mount point")
        marker = self._read_json(self.root / ".scratch-root.json")
        if not isinstance(marker, dict) or marker.get("version") != 1 or not re.fullmatch(r"[0-9a-f]{32}", str(marker.get("id", ""))) or marker.get("ino") != st.st_ino:
            raise UnsafeStoreError("invalid root identity")
        if "volume_uuid" in marker:
            if not marker["volume_uuid"] or marker["volume_uuid"] != self._volume(st.st_dev):
                raise UnsafeStoreError("unverified root volume")
        elif marker.get("dev") != st.st_dev:
            raise UnsafeStoreError("unverified root device change")
        for name in ("tasks", "state", "locks"):
            if str(self.root / name) in mounts:
                raise UnsafeStoreError("store directory is a mount point")
            self._private_dir(self.root / name, st.st_dev)
        return st.st_dev

    @staticmethod
    def _private_dir(path, dev, create=False):
        if create:
            try:
                path.mkdir(mode=0o700)
            except FileExistsError:
                pass
        st = os.lstat(path)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077 or st.st_dev != dev:
            raise UnsafeStoreError("invalid private directory: " + str(path))
        return st

    @staticmethod
    def _ids(namespace, task):
        if not isinstance(namespace, str) or not _NAMESPACE.fullmatch(namespace) or not _valid_task(task):
            raise ValueError("invalid namespace or task id")

    def _paths(self, namespace, task, create=False):
        self._ids(namespace, task)
        dev = self._root()
        dirs = []
        mounts = self._mountpoints()
        for kind in ("tasks", "state", "locks"):
            p = self.root / kind / namespace
            if str(p) in mounts:
                raise UnsafeStoreError("namespace is a mount point")
            self._private_dir(p, dev, create=create)
            dirs.append(p)
        return dirs[0] / task, dirs[1] / (task + ".json"), dirs[2] / (task + ".lock")

    @contextlib.contextmanager
    def _lock(self, path, *, exclusive=True, blocking=True, create=False):
        flags = os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        if create:
            flags |= os.O_CREAT
        fd = os.open(path, flags, 0o600)
        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1 or st.st_mode & 0o077:
                raise UnsafeStoreError("invalid lock")
            op = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
            fcntl.flock(fd, op | (0 if blocking else fcntl.LOCK_NB))
            now = os.lstat(path)
            if (st.st_dev, st.st_ino) != (now.st_dev, now.st_ino) or now.st_nlink != 1:
                raise UnsafeStoreError("lock was replaced")
            yield fd
        finally:
            os.close(fd)

    def _state(self, path, namespace, task, lock_fd, *, reconcile_device=False, preview_legacy=False):
        s = self._read_json(path)
        if (not isinstance(s, dict) or s.get("version") != 1 or s.get("namespace") != namespace or s.get("task") != task
            or type(s.get("dev")) is not int or type(s.get("ino")) is not int or type(s.get("kept")) is not bool
            or (s.get("closed_at") is not None and (type(s["closed_at"]) not in (int, float) or not 0 <= s["closed_at"] < 1e12))):
            raise UnsafeStoreError("invalid task state")
        if 'areas' in s and (not isinstance(s['areas'], dict) or set(s['areas']) != set(policy.AREAS)
                             or any(type(i) is not int or i <= 0 for i in s['areas'].values())):
            raise UnsafeStoreError('Invalid task area identity')
        if 'copy_proof' in s:
            proof = s['copy_proof']
            if (not isinstance(proof, dict) or not isinstance(proof.get('destination'), str)
                    or not isinstance(proof.get('digest'), str) or not re.fullmatch(r'[0-9a-f]{64}', proof['digest'])
                    or type(proof.get('at')) not in (int, float) or not 0 < proof['at'] < 1e12):
                raise UnsafeStoreError('Invalid durable copy proof')
        nonce = s.get("nonce")
        if not isinstance(nonce, str) or not re.fullmatch(r"[0-9a-f]{32}", nonce) or os.pread(lock_fd, 33, 0) != nonce.encode("ascii"):
            raise UnsafeStoreError("lock ownership marker changed")
        lock_st = os.fstat(lock_fd)
        if s.get("lock_ino") != lock_st.st_ino or s.get("lock_dev") != s["dev"]:
            raise UnsafeStoreError("lock identity changed")
        if "volume_uuid" in s and (not s["volume_uuid"] or s["volume_uuid"] != self._volume(lock_st.st_dev)):
            raise UnsafeStoreError("volume_unverified")
        if s["dev"] != lock_st.st_dev and not (preview_legacy or (reconcile_device and s.get("volume_uuid"))):
            raise UnsafeStoreError("device_changed")
        return s

    @staticmethod
    def _identity(path, state):
        st = os.lstat(path)
        if not stat.S_ISDIR(st.st_mode) or (st.st_dev, st.st_ino) != (state["dev"], state["ino"]) or st.st_uid != os.getuid():
            raise UnsafeStoreError("task identity changed")
        try:
            owner = Store._read_json(path / _OWNER_MARKER)
        except FileNotFoundError as exc:
            raise UnsafeStoreError("task ownership marker missing") from exc
        if owner != {"nonce": state["nonce"]}:
            raise UnsafeStoreError("task ownership marker changed")
        return st

    def open_task(self, namespace, task):
        payload, state, lock = self._paths(namespace, task, create=True)
        with self._lock(lock, create=True, blocking=False) as lock_fd:
            if state.exists():
                s = self._state(state, namespace, task, lock_fd)
                self._identity(payload, s)
                s["closed_at"] = None
                s.pop('copy_proof', None)
                s.pop('delay_cache', None)
                self._write_json(state, s)
            else:
                # A pre-existing payload is never adopted, even after an interrupted create.
                payload.mkdir(mode=0o700)
                st = os.lstat(payload)
                nonce = uuid.uuid4().hex
                os.ftruncate(lock_fd, 0)
                if os.pwrite(lock_fd, nonce.encode("ascii"), 0) != len(nonce):
                    raise OSError("incomplete lock ownership marker")
                os.fsync(lock_fd)
                self._write_json(payload / _OWNER_MARKER, {"nonce": nonce})
                record = {"version": 1, "nonce": nonce, "namespace": namespace, "task": task, "dev": st.st_dev, "ino": st.st_ino, "lock_dev": os.fstat(lock_fd).st_dev, "lock_ino": os.fstat(lock_fd).st_ino, "kept": False, "closed_at": None}
                record['areas'] = {}
                for area in policy.AREAS:
                    directory = payload / area
                    directory.mkdir(mode=0o700)
                    record['areas'][area] = directory.lstat().st_ino
                if self._volume(st.st_dev):
                    record["volume_uuid"] = self._volume(st.st_dev)
                self._write_json(state, record)
        return payload

    def _update(self, namespace, task, action):
        payload, state, lock = self._paths(namespace, task)
        with self._lock(lock, blocking=False) as lock_fd:
            s = self._state(state, namespace, task, lock_fd)
            self._identity(payload, s)
            if action in ("reopen", "keep", "release"):
                s.pop("copy_proof", None)
                s.pop("delay_cache", None)
            if action == "reopen":
                s["closed_at"] = None
            elif action == "close":
                if s["closed_at"] is None:
                    s["closed_at"] = time.time()
                    s["sealed_ns"] = time.time_ns()
            elif action == "keep":
                s["kept"] = True
            elif action == "release":
                s["kept"] = False
                s["closed_at"] = None
            self._write_json(state, s)
        return payload

    def reopen(self, namespace, task):
        return self._update(namespace, task, "reopen")

    def _existing_paths(self, namespace, task):
        """Return intact task paths, distinguishing absence from damaged records."""
        self._ids(namespace, task)
        dev = self._root()
        mounts = self._mountpoints()
        nsdirs = [self.root / kind / namespace for kind in ("tasks", "state", "locks")]
        present = []
        for directory in nsdirs:
            if str(directory) in mounts:
                raise UnsafeStoreError("namespace is a mount point")
            try:
                self._private_dir(directory, dev)
                present.append(True)
            except FileNotFoundError:
                present.append(False)
        payload = nsdirs[0] / task
        state = nsdirs[1] / (task + ".json")
        lock = nsdirs[2] / (task + ".lock")
        has_payload = present[0] and os.path.lexists(payload)
        has_state = present[1] and os.path.lexists(state)
        if not has_payload and not has_state:
            raise FileNotFoundError("task does not exist")
        if not (has_payload and has_state and all(present) and os.path.lexists(lock)):
            raise UnsafeStoreError("incomplete task records")
        return payload, state, lock

    def assert_idle(self, namespace, task):
        """Check task identity under a nonblocking exclusive lease without mutation."""
        payload, state, lock = self._existing_paths(namespace, task)
        try:
            with self._lock(lock, blocking=False) as lock_fd:
                s = self._state(state, namespace, task, lock_fd)
                self._identity(payload, s)
        except FileNotFoundError as exc:
            raise UnsafeStoreError("incomplete task records") from exc

    def retention(self, namespace, task):
        try:
            payload, state, lock = self._existing_paths(namespace, task)
        except FileNotFoundError:
            return "absent"
        with self._lock(lock, exclusive=False, blocking=False) as fd:
            record = self._state(state, namespace, task, fd)
            self._identity(payload, record)
            if record["kept"]:
                return "kept"
            return "scheduled" if record["closed_at"] is not None else "undecided"

    def ensure_open(self, namespace, task):
        """Ensure an existing task is open without excluding active shared leases."""
        payload, state, lock = self._existing_paths(namespace, task)
        try:
            with self._lock(lock, exclusive=False, blocking=False) as lock_fd:
                s = self._state(state, namespace, task, lock_fd)
                self._identity(payload, s)
                if s["closed_at"] is None:
                    return payload
        except FileNotFoundError as exc:
            raise UnsafeStoreError("incomplete task records") from exc
        try:
            return self.reopen(namespace, task)
        except FileNotFoundError as exc:
            raise UnsafeStoreError("incomplete task records") from exc

    def keep(self, namespace, task):
        self._update(namespace, task, "keep")

    def release(self, namespace, task):
        self._update(namespace, task, "release")

    def close(self, namespace, task):
        self._update(namespace, task, "close")

    def finish(self, namespace, task):
        """Called only after the Main ledger commits a verified closeout."""
        self.close(namespace, task)
        return self.sweep(apply=True, namespaces={namespace}, cache_only=task)

    def verify_copies(self, namespace, task, destination):
        payload, state, lock = self._existing_paths(namespace, task)
        with self._lock(lock, blocking=False) as fd:
            row = self._state(state, namespace, task, fd)
            if row['kept'] or row['closed_at'] is None or not row.get('areas'):
                raise UnsafeStoreError('Verify copies after confirmed closeout without a hold')
            self._identity(payload, row)
            mounts = self._mountpoints()
            if str(payload) in mounts or str(payload / _OWNER_MARKER) in mounts:
                raise UnsafeStoreError('mount')
            plan = policy.Plan(payload, row)
            directory = os.open(payload, _FLAGS)
            try:
                if os.fstat(directory).st_ino != row['ino']:
                    raise UnsafeStoreError('substitution')
                self._walk(directory, row['dev'], path=str(payload), mountpoints=mounts,
                           task_root=True, plan=plan)
            finally:
                os.close(directory)
            digest = plan.verify(destination)
            proof = row.get('copy_proof', {})
            if proof.get('digest') != digest or proof.get('destination') != str(destination):
                proof = dict(destination=str(destination), digest=digest, at=time.time())
                row['copy_proof'] = proof
                if len(json.dumps(row).encode()) > 4096:
                    raise ValueError('Destination path exceeds the private state limit')
                self._write_json(state, row)
            return {'verified': len(plan.groups['copies']), 'eligible_after': proof['at'] + RETENTION_SECONDS}

    @contextlib.contextmanager
    def lease(self, namespace, task):
        """Hold a shared lease on an explicitly open task through the caller's work."""
        payload, state, lock = self._paths(namespace, task)
        with self._lock(lock, exclusive=False) as lock_fd:
            s = self._state(state, namespace, task, lock_fd)
            self._identity(payload, s)
            if s["closed_at"] is not None:
                raise UnsafeStoreError("task is closed; reopen before running")
            mounts = self._mountpoints()
            for name, ino in s.get('areas', {}).items():
                if name not in policy.AREAS or str(payload / name) in mounts:
                    raise UnsafeStoreError('Unsafe task area')
                if self._private_dir(payload / name, s['dev']).st_ino != ino:
                    raise UnsafeStoreError('Task area replaced')
            yield payload

    @staticmethod
    def run_in(payload, argv, areas=False):
        env = {**os.environ, **dict.fromkeys(('TMPDIR', 'TEMP', 'TMP'), str(payload))}
        if areas:
            env.update(dict.fromkeys(('TMPDIR', 'TEMP', 'TMP', 'VIBESTACK_TEMP'), str(payload / 'temporary')))
            env.update(dict.fromkeys(('CLANG_MODULE_CACHE_PATH', 'SWIFT_MODULECACHE_PATH',
                                      'VIBESTACK_MODULE_CACHE'), str(payload / 'compiler-cache')))
            env['VIBESTACK_COPIES'] = str(payload / 'copies')
        return subprocess.run(argv, cwd=payload, env=env, check=False)

    def areas(self, namespace, task):
        """Return owned working paths while a task lease is held."""
        payload, state, _ = self._existing_paths(namespace, task)
        areas = self._read_json(state).get('areas', {})
        if not areas:
            return {}
        if set(areas) != set(policy.AREAS):
            raise UnsafeStoreError('Invalid task areas')
        return {name: str(payload / name) for name in policy.AREAS}

    def run(self, namespace, task, argv):
        """Run a command inside an existing task under a shared lease."""
        with self.lease(namespace, task) as payload:
            return self.run_in(payload, argv, self.areas(namespace, task))

    @staticmethod
    def _mountpoints():
        """Discover mounts, including Linux bind mounts on the same device."""
        if sys.platform.startswith("linux"):
            with open("/proc/self/mountinfo", encoding="utf-8") as f:
                lines = f.readlines()
            result = set()
            for line in lines:
                fields = line.split()
                if len(fields) < 10 or "-" not in fields:
                    raise UnsafeStoreError("cannot inspect mounts")
                result.add(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), fields[4]))
            return result
        if sys.platform == "darwin":
            output = subprocess.run(["/sbin/mount"], check=True, capture_output=True, text=True).stdout
            result = set()
            for line in output.splitlines():
                if " on " not in line or " (" not in line:
                    raise UnsafeStoreError("cannot inspect mounts")
                result.add(line.split(" on ", 1)[1].rsplit(" (", 1)[0])
            if not result:
                raise UnsafeStoreError("cannot inspect mounts")
            return result
        raise UnsafeStoreError("mount inspection unsupported")

    @staticmethod
    def _walk(fd, dev, remove=False, *, path, mountpoints, task_root=False, snapshot=None, cutoff_ns=None,
              plan=None, selected=None, prune_dirs=True):
        """Walk using directory descriptors; never follow links or cross devices."""
        total = 0
        if not os.access(".", os.W_OK | os.X_OK, dir_fd=fd):
            raise UnsafeStoreError("permission")
        names = sorted(os.listdir(fd))
        nameset = set(names)
        if {"HEAD", "objects"} <= nameset and ("refs" in nameset or "packed-refs" in nameset):
            raise UnsafeStoreError("git")
        for name in names:
            if task_root and name == _OWNER_MARKER:
                continue
            if name == ".git":
                raise UnsafeStoreError("git")
            child_path = os.path.join(path, name)
            if child_path in mountpoints:
                raise UnsafeStoreError("mount")
            st = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if st.st_dev != dev:
                raise UnsafeStoreError("mount")
            if st.st_uid != os.getuid():
                raise UnsafeStoreError("owner")
            if plan is not None:
                plan.observe(child_path, st, fd)
            if snapshot is not None:
                snapshot.observe(child_path, st)
            if cutoff_ns is not None and max(st.st_ctime_ns, st.st_mtime_ns) > cutoff_ns:
                raise UnsafeStoreError("modified")
            if stat.S_ISDIR(st.st_mode):
                child = os.open(name, _FLAGS, dir_fd=fd)
                try:
                    now = os.fstat(child)
                    if (st.st_dev, st.st_ino) != (now.st_dev, now.st_ino):
                        raise UnsafeStoreError("substitution")
                    total += Store._walk(child, dev, remove, path=child_path, mountpoints=mountpoints,
                                         snapshot=snapshot, cutoff_ns=cutoff_ns, plan=plan,
                                         selected=selected, prune_dirs=prune_dirs)
                    if remove and prune_dirs:
                        now = os.stat(name, dir_fd=fd, follow_symlinks=False)
                        if (st.st_dev, st.st_ino) != (now.st_dev, now.st_ino):
                            raise UnsafeStoreError("substitution")
                        os.rmdir(name, dir_fd=fd)
                finally:
                    os.close(child)
            elif stat.S_ISREG(st.st_mode):
                if st.st_nlink != 1:
                    raise UnsafeStoreError("hardlink")
                if remove:
                    if selected is None:
                        raise UnsafeStoreError('Removal requires a preflight selection')
                    if child_path not in selected:
                        continue
                    if selected[child_path] != policy.identity(st):
                        raise UnsafeStoreError("modified")
                total += st.st_size
                if remove:
                    now = os.stat(name, dir_fd=fd, follow_symlinks=False)
                    if (st.st_dev, st.st_ino) != (now.st_dev, now.st_ino) or now.st_nlink != 1:
                        raise UnsafeStoreError("substitution")
                    if (st.st_ctime_ns, st.st_mtime_ns, st.st_size) != (now.st_ctime_ns, now.st_mtime_ns, now.st_size):
                        raise UnsafeStoreError("modified")
                    os.unlink(name, dir_fd=fd)
            elif stat.S_ISLNK(st.st_mode):
                if snapshot is not None and snapshot.preview and not remove:
                    snapshot.links += 1
                    continue
                raise UnsafeStoreError("symlink")
            else:
                raise UnsafeStoreError("special_file")
        return total

    def review(self, namespace, task, *, approved_digest=None):
        """Inspect one idle task. Explicit migration always holds its contents."""
        payload, state, lock = self._existing_paths(namespace, task)
        with self._lock(lock, blocking=False) as fd:
            stored = self._read_json(state)
            dev = self._root()
            legacy = stored.get("dev") != dev and "volume_uuid" not in stored
            row = self._state(state, namespace, task, fd, preview_legacy=legacy, reconcile_device=True)
            mounts = self._mountpoints()
            if str(payload) in mounts or str(payload / _OWNER_MARKER) in mounts:
                raise UnsafeStoreError("mount")
            self._private_dir(payload, dev)
            self._identity(payload, {**row, "dev": dev})
            plan = policy.Plan(payload, row)
            tree = TreeSnapshot(preview=approved_digest is None)
            tree.digest.update(json.dumps(row, sort_keys=True).encode())
            tree.digest.update(str(dev).encode())
            directory = os.open(payload, _FLAGS)
            try:
                st = os.fstat(directory)
                if (st.st_dev, st.st_ino) != (dev, row["ino"]):
                    raise UnsafeStoreError("substitution")
                tree.observe(str(payload), st)
                size = self._walk(directory, dev, path=str(payload), mountpoints=mounts,
                                  task_root=True, snapshot=tree, plan=plan)
            finally:
                os.close(directory)
            digest = tree.digest.hexdigest()
            if approved_digest is not None:
                volume = self._volume(dev)
                if not legacy or not volume or approved_digest != digest:
                    raise UnsafeStoreError("review the exact legacy folder again")
                self._identity(payload, {**row, "dev": dev})
                row.update(dev=dev, lock_dev=dev, volume_uuid=volume, kept=True, closed_at=None)
                self._write_json(state, row)
                return {"task": task, "path": str(payload), "migrated": True, "kept": True}
            return {"task": task, "path": str(payload), "legacy": legacy,
                    "kept": row["kept"], "closed_at": row["closed_at"],
                    "latest_change": tree.latest_ns / 1e9, "files": tree.files,
                    "bytes": size, "links": tree.links, "categories": plan.summary(),
                    "copies_verified_at": row.get("copy_proof", {}).get("at"),
                    "review_digest": None if tree.links else digest}

    def sweep(self, apply=False, include_tasks=False, namespaces=None, identity_only=False, cache_only=None):
        if cache_only is not None and (not _valid_task(cache_only) or not namespaces or len(namespaces) != 1):
            raise ValueError('Cache closeout requires one exact enrolled task')
        dev = self._root()
        volume = self._volume(dev)
        if apply and volume and cache_only is None:
            marker_path = self.root / ".scratch-root.json"
            marker = self._read_json(marker_path)
            if "volume_uuid" not in marker:
                self._write_json(marker_path, {**marker, "volume_uuid": volume})
        if namespaces is not None:
            namespaces = frozenset(namespaces)
            if any(not isinstance(ns, str) or not _NAMESPACE.fullmatch(ns) for ns in namespaces):
                raise ValueError("invalid namespace filter")
        mountpoints = self._mountpoints()
        result = {"eligible_tasks": 0, "eligible_bytes": 0, "deleted_tasks": 0, "deleted_bytes": 0, "skipped": {},
                  "identity_updates": 0, "eligible_files": 0, "deleted_files": 0, "protected_files": 0}
        if include_tasks:
            result["eligible"] = []
        def skip(reason):
            result["skipped"][reason] = result["skipped"].get(reason, 0) + 1
        # State records are the sole authority; unknown payloads are untouched.
        for nsdir in (self.root / "state").iterdir():
            if namespaces is not None and nsdir.name not in namespaces:
                if cache_only is None:
                    skip("unregistered_namespace")
                continue
            if not _NAMESPACE.fullmatch(nsdir.name):
                skip("invalid_namespace")
                continue
            try:
                if str(nsdir) in mountpoints:
                    raise UnsafeStoreError("namespace is a mount point")
                self._private_dir(nsdir, self._root())
                entries = [nsdir / (cache_only + ".json")] if cache_only else list(nsdir.iterdir())
            except (OSError, UnsafeStoreError):
                skip("invalid_namespace")
                continue
            for entry in entries:
                if not entry.name.endswith(".json") or not _valid_task(entry.name[:-5]):
                    skip("invalid_state")
                    continue
                task = entry.name[:-5]
                try:
                    payload, state, lock = self._paths(nsdir.name, task)
                    with self._lock(lock, blocking=False) as lock_fd:
                        s = self._state(state, nsdir.name, task, lock_fd, reconcile_device=True)
                        if volume and (s["dev"] != dev or "volume_uuid" not in s):
                            # A stale device is accepted only with a previously recorded matching UUID.
                            # Matching current legacy records can acquire that independent anchor.
                            if str(payload) in mountpoints or str(payload / _OWNER_MARKER) in mountpoints:
                                raise UnsafeStoreError("mount")
                            s = {**s, "dev": dev, "lock_dev": dev, "volume_uuid": volume}
                            self._private_dir(payload, dev)
                            self._identity(payload, s)
                            if os.lstat(state).st_dev != dev or os.fstat(lock_fd).st_dev != dev:
                                raise UnsafeStoreError("mount")
                            if apply:
                                self._write_json(state, s)
                            result["identity_updates"] += 1
                        if identity_only:
                            self._identity(payload, s)
                            continue
                        if s["kept"]:
                            skip("kept")
                            continue
                        if s["closed_at"] is None:
                            idle = time.time() - state.stat().st_mtime >= RETENTION_SECONDS
                            if idle:
                                self._identity(payload, s)
                                if str(payload) in mountpoints or str(payload / _OWNER_MARKER) in mountpoints:
                                    raise UnsafeStoreError("mount")
                                directory = os.open(payload, _FLAGS)
                                try:
                                    snapshot = TreeSnapshot()
                                    snapshot.observe(str(payload), os.fstat(directory))
                                    self._walk(directory, dev, path=str(payload), mountpoints=mountpoints,
                                               task_root=True, snapshot=snapshot)
                                    idle = time.time() - snapshot.latest_ns / 1e9 >= RETENTION_SECONDS
                                finally:
                                    os.close(directory)
                            skip("review_inactive" if idle else "unconfirmed")
                            continue
                        # A missing payload may indicate a crash after rmdir.
                        try:
                            self._identity(payload, s)
                        except FileNotFoundError:
                            if apply:
                                os.unlink(state)
                                os.ftruncate(lock_fd, 0)
                            skip("missing_payload")
                            continue
                        if str(payload) in mountpoints or str(payload / _OWNER_MARKER) in mountpoints:
                            raise UnsafeStoreError("mount")
                        fd = os.open(payload, _FLAGS)
                        try:
                            st = os.fstat(fd)
                            if (st.st_dev, st.st_ino) != (s["dev"], s["ino"]):
                                raise UnsafeStoreError("substitution")
                            plan = policy.Plan(payload, s)
                            snapshot = TreeSnapshot()
                            # An interrupted final removal can leave only the ownership marker.
                            # Its recreation changes the directory time but there is no payload left.
                            if os.listdir(fd) != [_OWNER_MARKER]:
                                snapshot.observe(str(payload), st)
                            self._walk(fd, dev, path=str(payload), mountpoints=mountpoints,
                                       task_root=True, snapshot=snapshot, plan=plan)
                            sealed_ns = s.get("sealed_ns", int(s["closed_at"] * 1e9))
                            if type(sealed_ns) is not int or sealed_ns < 0 or sealed_ns > time.time_ns():
                                raise UnsafeStoreError("invalid retention timestamp")
                            if snapshot.latest_ns > sealed_ns:
                                # Never delete on the sweep that observes a late change.
                                if apply:
                                    s.update(closed_at=time.time(), sealed_ns=time.time_ns(), delay_cache=True)
                                    self._write_json(state, s)
                                skip("modified")
                                continue
                            now = time.time()
                            due = cache_only is None and now - s["closed_at"] >= RETENTION_SECONDS
                            if not s.get('areas'):
                                result['protected_files'] += len(plan.files)
                                skip("unclassified")
                                continue
                            if s.get('delay_cache') and not due:
                                skip("not_expired")
                                continue
                            selected = plan.select(s, due, now, RETENTION_SECONDS)
                            final = due and len(selected) == len(plan.files)
                            held = len(plan.groups['protected']) + sum(p not in selected for p in plan.groups['copies'])
                            result['protected_files'] += held
                            if not selected and not final:
                                skip("protected" if held else "not_expired")
                                continue
                            try:
                                busy = policy.visible_use(payload)
                            except (OSError, subprocess.SubprocessError):
                                skip("use_unknown")
                                continue
                            if busy:
                                skip("active")
                                continue
                            size = sum(f[3] for f in selected.values())
                            result["eligible_tasks"] += int(final)
                            result["eligible_files"] += len(selected)
                            result["eligible_bytes"] += size
                            if include_tasks:
                                result["eligible"].append({"namespace": nsdir.name, "task": task, "bytes": size,
                                                           "files": len(selected), "whole_task": final,
                                                           "categories": plan.summary()})
                            if apply:
                                self._identity(payload, s)
                                removed_bytes = self._walk(fd, dev, remove=True, path=str(payload),
                                                           mountpoints=mountpoints, task_root=True, cutoff_ns=sealed_ns,
                                                           selected=selected, prune_dirs=final)
                                self._identity(payload, s)
                                result["deleted_files"] += len(selected)
                                result["deleted_bytes"] += removed_bytes
                                if not final:
                                    # Advance the seal past our own directory changes only
                                    # when every remaining file still matches preflight.
                                    stamp = time.time_ns()
                                    remaining = policy.Plan(payload, s)
                                    self._walk(fd, dev, path=str(payload), mountpoints=mountpoints,
                                               task_root=True, plan=remaining)
                                    if remaining.files == {p: sig for p, sig in plan.files.items() if p not in selected}:
                                        s['sealed_ns'] = stamp
                                        self._write_json(state, s)
                                    continue
                                os.unlink(_OWNER_MARKER, dir_fd=fd)
                                try:
                                    os.rmdir(payload)
                                except OSError:
                                    # Re-establish the marker only in the still-open original directory.
                                    # An uncertain tree stays excluded if this recovery also fails.
                                    marker_fd = os.open(_OWNER_MARKER, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=fd)
                                    with os.fdopen(marker_fd, "w") as marker:
                                        json.dump({"nonce": s["nonce"]}, marker)
                                    raise
                                os.unlink(state)
                                os.ftruncate(lock_fd, 0)
                                result["deleted_tasks"] += 1
                        finally:
                            os.close(fd)
                except BlockingIOError:
                    skip("active")
                except (OSError, ValueError, TypeError, json.JSONDecodeError, UnsafeStoreError) as exc:
                    reason = str(exc) if isinstance(exc, UnsafeStoreError) and str(exc) in {"modified", "device_changed", "volume_unverified", "git", "mount", "owner", "hardlink", "symlink", "special_file", "substitution", "permission"} else "invalid_or_error"
                    skip(reason)
        return result
