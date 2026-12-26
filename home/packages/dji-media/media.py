"""Agent-first DJI catalogue. JSON request on stdin; one JSON result on stdout."""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import sqlite3
import stat
import sys
import tempfile
import threading
import time

CANCEL = threading.Event()
RESERVE = 2 * 1024**3
DEFAULT_MAX = 512 * 1024**2
SCHEMA = """
CREATE TABLE IF NOT EXISTS assets (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, bytes INTEGER NOT NULL,
 path TEXT NOT NULL, imported REAL NOT NULL, tags TEXT NOT NULL DEFAULT '[]',
 note TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS sources (
 id TEXT PRIMARY KEY, camera TEXT NOT NULL, metadata TEXT NOT NULL,
 seen REAL NOT NULL, asset TEXT REFERENCES assets(id));
"""


def check_cancel():
    if CANCEL.is_set():
        raise RuntimeError("operation cancelled; source originals retained")


def digest_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            check_cancel()
            h.update(chunk)
    return h.hexdigest()


def private_dir(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise ValueError("managed directory must not be a symlink")
    os.chmod(path, 0o700)


class Catalogue:
    def __init__(self, state, library):
        self.state, self.library = Path(state).absolute(), Path(library).absolute()
        # Do not put the database or the import destination on Portal. First slice is local only.
        for path in (self.state, self.library):
            if path.resolve().is_relative_to(Path('/mnt/portal')):
                raise ValueError("Portal destinations are not supported by this local-only tool")
        private_dir(self.state)
        self.db = sqlite3.connect(self.state / 'catalogue.sqlite3', timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def close(self):
        self.db.close()

    @contextlib.contextmanager
    def lock(self):
        with open(self.state / 'operation.lock', 'a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError('another DJI operation is active; retry when it finishes') from None
            yield

    def asset(self, asset_id):
        row = self.db.execute('SELECT * FROM assets WHERE id=?', (asset_id,)).fetchone()
        if row is None:
            raise ValueError('unknown asset id')
        result = dict(row)
        result['tags'] = json.loads(result['tags'])
        # Presence is not a new integrity check. Imports verify before catalogue insertion.
        result['present'] = Path(result['path']).is_file()
        return result

    def search(self, query='', limit=25, offset=0):
        # Literal terms, not SQL, shell syntax, or a claim of visual/semantic search.
        terms = query.casefold().split()
        found = []
        for row in self.db.execute('SELECT * FROM assets ORDER BY imported DESC, id'):
            text = ' '.join((row['name'], ' '.join(json.loads(row['tags'])), row['note'], row['id'])).casefold()
            if all(term in text for term in terms):
                found.append(row['id'])
        items, budget = [], 0
        for asset_id in found[offset:offset + limit]:
            item = self.asset(asset_id)
            item['summary'] = True
            item['note'] = item['note'][:240]
            item['tags'] = item['tags'][:10]
            cost = len(json.dumps(item, ensure_ascii=True).encode())
            if items and budget + cost > 48000:
                break
            items.append(item)
            budget += cost
        next_offset = offset + len(items)
        return {'items': items, 'total': len(found), 'offset': offset, 'limit': limit,
                'next_offset': next_offset if next_offset < len(found) else None,
                'searches': 'filenames, tags and notes only; summaries truncate notes/tags; get returns full metadata'}

    def tag(self, asset_id, add, note=None):
        item = self.asset(asset_id)
        tags = sorted(set(item['tags']) | {tag.strip() for tag in add if tag.strip()}, key=str.casefold)
        if len(tags) > 100:
            raise ValueError('an asset supports at most 100 tags')
        with self.db:
            self.db.execute('UPDATE assets SET tags=?, note=? WHERE id=?',
                            (json.dumps(tags), item['note'] if note is None else note, asset_id))
        return self.asset(asset_id)

    def import_stream(self, name, size, stream, max_bytes=DEFAULT_MAX, validate_source=None):
        if type(size) is not int or size <= 0 or size > max_bytes:
            raise ValueError('file is empty, unknown-size or exceeds max_bytes; choose a smaller file or approve a larger budget')
        name = Path(name).name
        if name in ('', '.', '..') or len(name) > 240 or any(ord(c) < 32 for c in name):
            raise ValueError('invalid media filename')
        private_dir(self.library)
        # Check before allocating scratch; no unbounded download or large hidden duplicate copies.
        if shutil.disk_usage(self.library).free < size + RESERVE:
            raise RuntimeError('insufficient space: import must leave 2 GiB free')
        staging = self.library / '.incoming'
        private_dir(staging)
        fd, temp = tempfile.mkstemp(prefix='import-', suffix='.part', dir=staging)
        temp = Path(temp)
        try:
            h, count = hashlib.sha256(), 0
            with os.fdopen(fd, 'wb') as out:
                while True:
                    check_cancel()
                    chunk = stream.read(min(1024 * 1024, size - count + 1))
                    if not chunk:
                        break
                    count += len(chunk)
                    if count > size:
                        raise ValueError('source exceeded its advertised size')
                    if shutil.disk_usage(self.library).free < RESERVE + len(chunk):
                        raise RuntimeError('free-space reserve reached during import')
                    out.write(chunk)
                    h.update(chunk)
                if count != size:
                    raise ValueError('incomplete transfer: source byte count did not match')
                out.flush()
                os.fsync(out.fileno())
            asset_id = h.hexdigest()
            if digest_file(temp) != asset_id:
                raise RuntimeError('local read-back checksum mismatch')
            if validate_source is not None:
                validate_source()  # must pass before publishing either the original or catalogue row
            old = self.db.execute('SELECT path FROM assets WHERE id=?', (asset_id,)).fetchone()
            if old:
                existing = Path(old['path'])
                if existing.is_symlink() or not existing.is_file() or digest_file(existing) != asset_id:
                    raise RuntimeError('existing catalogue copy is missing or damaged; not overwriting it')
                return {'asset': self.asset(asset_id), 'duplicate': True,
                        'verification': 'source byte count and local SHA256 read-back; not a remote camera checksum'}
            folder = self.library / asset_id
            private_dir(folder)
            final = folder / name
            # link is atomic, no overwrite. A crash after this point leaves a recoverable unindexed file.
            try:
                os.link(temp, final)
            except FileExistsError:
                if final.is_symlink() or digest_file(final) != asset_id:
                    raise RuntimeError('destination exists with different bytes; no overwrite') from None
            directory_fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
            with self.db:
                self.db.execute('INSERT INTO assets (id,name,bytes,path,imported) VALUES (?,?,?,?,?)',
                                (asset_id, name, size, str(final), time.time()))
            return {'asset': self.asset(asset_id), 'duplicate': False,
                    'verification': 'source byte count and local SHA256 read-back; not a remote camera checksum'}
        finally:
            # Only this operation's task-owned partial, never source media or previous imports.
            temp.unlink(missing_ok=True)

    def import_local(self, path, max_bytes):
        path = Path(path).expanduser()
        if path.suffix.lower() not in {'.mp4', '.mov', '.jpg', '.jpeg', '.dng'}:
            raise ValueError('supported local inputs: MP4, MOV, JPG, JPEG, DNG')
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as source:
            before = os.fstat(source.fileno())
            if not stat.S_ISREG(before.st_mode):
                raise ValueError('source must be a regular file, not a symlink or device')
            def stable():
                after = os.fstat(source.fileno())
                if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                    raise RuntimeError('source changed during import; no copy published')
            return self.import_stream(path.name, before.st_size, source, max_bytes, stable)

    def remember_sources(self, camera, files):
        items = []
        with self.db:
            for metadata in files:
                identity = [camera, metadata.get('storage'), metadata.get('path'), metadata.get('size'),
                            metadata.get('stamp') or metadata.get('date')]
                source_id = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
                self.db.execute('INSERT INTO sources (id,camera,metadata,seen) VALUES (?,?,?,?) '
                                'ON CONFLICT(id) DO UPDATE SET metadata=excluded.metadata, seen=excluded.seen',
                                (source_id, camera, json.dumps(metadata), time.time()))
                items.append(dict(metadata, source_id=source_id))
        return items


def validate(request):
    if not isinstance(request, dict):
        raise ValueError('expected a JSON object')
    allowed = {'action', 'query', 'limit', 'offset', 'asset_id', 'tags', 'note', 'path',
               'source_id', 'allow_wifi_switch', 'max_bytes'}
    if set(request) - allowed:
        raise ValueError('unknown request field')
    action = request.get('action')
    if action not in {'status', 'list', 'get', 'search', 'tag', 'import_local', 'camera_list', 'camera_import'}:
        raise ValueError('unknown action')
    for required in {'get': ('asset_id',), 'tag': ('asset_id',), 'import_local': ('path',),
                     'camera_import': ('source_id',)}.get(action, ()):
        if not request.get(required):
            raise ValueError(f'{action} requires {required}')
    for name, default, minimum, maximum in [('limit', 25, 1, 100), ('offset', 0, 0, 1000000),
                                           ('max_bytes', DEFAULT_MAX, 1, 20 * 1024**3)]:
        value = request.get(name, default)
        if type(value) is not int or not minimum <= value <= maximum:
            raise ValueError(f'invalid {name}')
    if type(request.get('allow_wifi_switch', False)) is not bool:
        raise ValueError('allow_wifi_switch must be boolean')
    for name, maximum in [('query', 500), ('note', 4000), ('path', 4096), ('asset_id', 64), ('source_id', 64)]:
        if name in request and (not isinstance(request[name], str) or len(request[name]) > maximum or '\0' in request[name]):
            raise ValueError(f'invalid {name}')
    for name in ('asset_id', 'source_id'):
        if name in request and (len(request[name]) != 64 or any(c not in '0123456789abcdef' for c in request[name])):
            raise ValueError(f'invalid {name}')
    tags = request.get('tags', [])
    if not isinstance(tags, list) or len(tags) > 50 or any(not isinstance(t, str) or len(t) > 80 for t in tags):
        raise ValueError('tags must be at most 50 short strings')
    return request


def execute(cat, req):
    validate(req)
    action = req['action']
    if action == 'status':
        return {'assets': cat.db.execute('SELECT COUNT(*) FROM assets').fetchone()[0],
                'catalogue': str(cat.state / 'catalogue.sqlite3'), 'library': str(cat.library),
                'camera_connected': False, 'camera_access': 'only on explicit camera_list/camera_import',
                'portal': 'not accessed; transfers deferred', 'reserve_bytes': RESERVE}
    if action in ('list', 'search'):
        return cat.search(req.get('query', ''), req.get('limit', 25), req.get('offset', 0))
    if action == 'get':
        return cat.asset(req['asset_id'])
    if action == 'tag':
        return cat.tag(req['asset_id'], req.get('tags', []), req.get('note'))
    if action == 'import_local':
        return cat.import_local(req['path'], req.get('max_bytes', DEFAULT_MAX))
    from camera import camera_operation
    import asyncio
    return asyncio.run(camera_operation(cat, req))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--state', default=str(Path(os.environ.get('XDG_DATA_HOME', Path.home() / '.local/share')) / 'dji-media'))
    parser.add_argument('--library', default=str(Path.home() / 'Videos/DJI'))
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: CANCEL.set())
    signal.signal(signal.SIGINT, lambda *_: CANCEL.set())
    cat = None
    try:
        raw = sys.stdin.buffer.read(65537)
        if len(raw) > 65536:
            raise ValueError('request too large')
        req = validate(json.loads(raw))
        cat = Catalogue(args.state, args.library)
        with cat.lock():
            result = execute(cat, req)
        print(json.dumps({'ok': True, 'result': result}, ensure_ascii=True))
    except Exception as error:
        # Do not expose upstream errors: they may contain SSIDs, addresses or credentials.
        safe = isinstance(error, (ValueError, KeyError)) or error.__class__ is RuntimeError
        text = str(error) if safe else f'{type(error).__name__}: operation failed; originals retained'
        print(json.dumps({'ok': False, 'error': text}))
        return 1
    finally:
        if cat is not None:
            cat.close()
    return 0


if __name__ == '__main__':
    sys.modules['media'] = sys.modules[__name__]
    sys.exit(main())
