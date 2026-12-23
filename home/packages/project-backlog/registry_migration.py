"""Explicit, resumable policy/port cutover. Never run during ordinary discovery."""
import argparse
from contextlib import ExitStack, contextmanager
import fcntl
import json
import os
from pathlib import Path
import stat

from project_object import (ensure_private_directory, project_registry_lock,
                            read_registry, read_stream_registry, write_json_atomic)


@contextmanager
def lock(path):
    if path.parent.resolve() != path.parent:
        raise RuntimeError('Linked migration directories are not allowed')
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise RuntimeError('Unsafe migration lock')
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def read(path):
    if path.parent.resolve() != path.parent:
        raise RuntimeError('Linked migration directories are not allowed')
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd) as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise RuntimeError('Unsafe migration input')
        return json.load(file)


def plan(bridge, legacy):
    root = bridge.data_root()
    registry, _ = read_registry(root / 'projects.json', root)
    projects = {p['id']: p for p in registry['projects']}
    streams = {pid: read_stream_registry(root, p) for pid, p in projects.items()}
    changes = []
    port_path = root / '.backlog-default-ports.json'
    before_ports = read(port_path)
    if before_ports is not None and (not isinstance(before_ports, dict) or before_ports.get('version') != 1 or not isinstance(before_ports.get('ports'), dict)):
        raise RuntimeError('Invalid shared port registry')
    ports = dict(before_ports['ports']) if before_ports is not None else {}

    def reserve(key, port):
        bridge.canonical_uuid(key)
        if type(port) is not int or not 1 <= port <= 65535:
            raise RuntimeError('Invalid imported port')
        if key in ports and ports[key] != port:
            raise RuntimeError('Conflicting port reservation for owner')
        ports[key] = port

    for key, port in list(ports.items()):
        reserve(key, port)
    for policy in legacy.get('projects', []):
        pid = policy['projectId']
        if pid not in projects:
            raise RuntimeError('Configured project is not registered')
        from connected_records import known_ports
        for key, port in known_ports(bridge, legacy, projects[pid]).items():
            reserve(key, port)
        projects[pid]['workingRecords'] = 'backlog'
    changed_streams = set()
    for scope in legacy.get('scopes', []):
        pid, sid = scope['projectId'], scope.get('streamId')
        if pid not in projects:
            raise RuntimeError('Configured scope project is not registered')
        if sid:
            stream = next((s for s in streams[pid]['streams'] if s['id'] == sid), None)
            if stream is None:
                raise RuntimeError('Configured stream is not registered')
            if stream.get('workingRecords') == 'none':
                raise RuntimeError('Explicit stream opt-out conflicts with legacy opt-in')
            stream['workingRecords'] = 'backlog'
            changed_streams.add(pid)
        else:
            projects[pid]['workingRecords'] = 'backlog'
        reserve(sid or pid, scope['port'])
    if len(set(ports.values())) != len(ports):
        raise RuntimeError('Imported owners have colliding ports')

    def add(path, after):
        before = read(path)
        if before != after:
            changes.append({'path': str(path.relative_to(root)), 'before': before, 'after': after})

    # URLs first, stream opt-ins second, parent inheritance last. Original records
    # and old reservation files are never removed or copied into another store.
    add(port_path, {'version': 1, 'ports': ports})
    for pid in sorted(changed_streams):
        add(bridge.project_home(root, pid) / 'streams.json', streams[pid])
    add(root / 'projects.json', registry)
    return {'version': 1, 'root': str(root), 'changes': changes, 'complete': False}


def migrate(bridge, args):
    parser = argparse.ArgumentParser()
    parser.add_argument('--from-config', required=True)
    parser.add_argument('--receipt', required=True)
    parser.add_argument('--apply', action='store_true')
    options = parser.parse_args(args)
    root = bridge.data_root()
    receipt = Path(options.receipt)
    if not receipt.is_absolute() or receipt.is_relative_to(root):
        raise RuntimeError('Receipt must be an absolute private state path outside the registry')
    legacy = json.loads(Path(options.from_config).read_text())
    with ExitStack() as stack:
        stack.enter_context(project_registry_lock(root))
        registry, _ = read_registry(root / 'projects.json', root)
        for project in sorted(registry['projects'], key=lambda p: p['id']):
            home = bridge.project_home(root, project['id'])
            stack.enter_context(lock(home / '.streams.lock'))
            stack.enter_context(lock(home / '.backlog-ports.lock'))
        stack.enter_context(lock(root / '.backlog-default-ports.lock'))
        saved = read(receipt)
        value = saved if saved is not None else plan(bridge, legacy)
        if value.get('version') != 1 or value.get('root') != str(root) or not isinstance(value.get('changes'), list):
            raise RuntimeError('Invalid migration receipt')
        allowed = {root / 'projects.json', root / '.backlog-default-ports.json'} | {
            bridge.project_home(root, p['id']) / 'streams.json' for p in registry['projects']}
        for change in value['changes']:
            path = root / change['path']
            if path not in allowed or read(path) not in (change['before'], change['after']):
                raise RuntimeError('Registry changed since migration planning; refusing to overwrite')
        if options.apply:
            ensure_private_directory(receipt.parent)
            if saved is None:
                write_json_atomic(receipt, value)
            for change in value['changes']:
                path = root / change['path']
                if read(path) != change['after']:
                    write_json_atomic(path, change['after'])
            value['complete'] = True
            write_json_atomic(receipt, value)
        print(json.dumps({'applied': options.apply, 'files': len(value['changes']),
                          'reservations': len(next((c['after']['ports'] for c in value['changes'] if c['path'] == '.backlog-default-ports.json'), {})),
                          'receipt': str(receipt)}))


def policy(bridge, args):
    """Explicit policy changes only; never initialize stores or reserve ports."""
    parser = argparse.ArgumentParser()
    parser.add_argument('--project-id', required=True)
    parser.add_argument('--stream-id')
    parser.add_argument('--records', choices=('backlog', 'none', 'inherit'), required=True)
    options = parser.parse_args(args)
    pid = bridge.canonical_uuid(options.project_id)
    sid = bridge.canonical_uuid(options.stream_id, kind='Stream') if options.stream_id else None
    if not sid and options.records == 'inherit':
        raise RuntimeError('Only a stream can inherit working-record policy')
    root = bridge.data_root()
    with ExitStack() as stack:
        stack.enter_context(project_registry_lock(root))
        read(root / 'projects.json')  # Same no-follow checks as the explicit migration.
        registry, _ = read_registry(root / 'projects.json', root)
        project = bridge.find_project(registry, project_id=pid)
        if not project or project.get('archivedAt'):
            raise RuntimeError('Project is missing or archived')
        path, value, record = root / 'projects.json', registry, project
        if sid:
            home = bridge.project_home(root, pid)
            stack.enter_context(lock(home / '.streams.lock'))
            read(home / 'streams.json')
            value = read_stream_registry(root, project)
            record = next((s for s in value['streams'] if s['id'] == sid), None)
            if not record or record.get('archivedAt'):
                raise RuntimeError('Stream is missing or archived')
            path = home / 'streams.json'
        if options.records == 'inherit' or (not sid and options.records == 'none'):
            record.pop('workingRecords', None)
        else:
            record['workingRecords'] = options.records
        write_json_atomic(path, value)
        print(json.dumps({'projectId': pid, 'streamId': sid, 'workingRecords': record.get('workingRecords', 'inherit' if sid else 'none')}))
