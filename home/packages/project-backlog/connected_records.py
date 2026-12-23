"""Read-only, bounded snapshots for the native connected Backlog page.

Read through no-follow directory descriptors: no store initialization, path discovery,
port allocation, viewer launches or parser duplication during enumeration.
"""
import json
import os
import stat
import subprocess

LIMIT = 16 * 1024 * 1024
MAX_FILES = 4000


def candidates(bridge, config, source):
    bridge.resolve(source)
    root = bridge.data_root()
    registry, _ = bridge.read_registry(root / 'projects.json', root)
    project = bridge.find_project(registry, project_id=source['projectId'])
    streams = bridge.read_stream_registry(root, project)['streams']
    result = []
    for stream in [None, *streams]:
        if stream and stream.get('archivedAt'):
            continue
        scope = bridge.select_scope(config, project['id'], stream['id'] if stream else None)
        if scope:
            result.append((scope, stream['name'] if stream else project['name']))
    return project, result


def directory(path, parent=None):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
    if os.fstat(fd).st_uid != os.getuid():
        os.close(fd)
        raise RuntimeError('Unsafe directory owner')
    return fd


def read_file(parent, name, budget):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    with os.fdopen(fd, 'rb') as file:
        info = os.fstat(file.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise RuntimeError('Unsafe record file')
        if info.st_size > budget[0]:
            raise RuntimeError('Scope snapshot exceeds its size limit')
        raw = file.read(budget[0] + 1)
        budget[0] -= len(raw)
        budget[1] -= 1
        if budget[0] < 0 or budget[1] < 0:
            raise RuntimeError('Scope snapshot exceeds its size/file limit')
        return raw.decode('utf-8')


def files(parent, folder, budget, recursive=False, prefix='', depth=0):
    if depth > 24:
        raise RuntimeError('Document nesting exceeds the snapshot limit')
    try:
        fd = directory(folder, parent)
    except FileNotFoundError:
        if folder == 'tasks':
            raise RuntimeError('Missing tasks directory') from None
        return []
    try:
        result = []
        names = os.listdir(fd)
        if len(names) > MAX_FILES:
            raise RuntimeError('Record directory exceeds its entry limit')
        for name in sorted(names):
            if name.startswith('.'):
                continue
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if stat.S_ISLNK(info.st_mode):
                raise RuntimeError('Linked record paths are not allowed in connected views')
            if recursive and stat.S_ISDIR(info.st_mode):
                result.extend(files(fd, name, budget, True, prefix + name + '/', depth + 1))
            elif name.lower().endswith('.md') and name.lower() != 'readme.md':
                result.append({'path': prefix + name, 'content': read_file(fd, name, budget)})
        return result
    finally:
        os.close(fd)


def home_directory(bridge, home):
    root = bridge.data_root()
    fd = directory(root)
    try:
        for part in home.relative_to(root).parts:
            new = directory(part, fd)
            os.close(fd)
            fd = new
        return fd
    except BaseException:
        os.close(fd)
        raise


def store_snapshot(bridge, scope):
    home, _ = bridge.resolve(scope)
    # Walk the canonical home from a held root, never following a replaced parent.
    fd = home_directory(bridge, home)
    try:
        for part in ['issues', 'backlog']:
            new = directory(part, fd)
            os.close(fd)
            fd = new
        budget = [LIMIT, MAX_FILES]
        config = read_file(fd, 'config.yml', budget)
        records = {kind: files(fd, folder, budget, recursive=kind == 'document')
                   for kind, folder in [('task', 'tasks'), ('document', 'docs'), ('decision', 'decisions')]}
        # A scope archived during the read must not remain an active data source.
        bridge.resolve(scope)
        return {'config': config, 'records': records}
    finally:
        os.close(fd)


def known_ports(bridge, config, project):
    policies = [p for p in config.get('projects', []) if p['projectId'] == project['id']]
    # Registry-enabled streams may have an opted-out parent. They still use the
    # shared reservation registry, just like inherited project-owned stores.
    shared = not policies
    scope = {'projectId': project['id'], 'portPool': 'default' if shared else 'project'}
    home, path, _ = bridge.port_map_paths(scope)
    fd = directory(home) if shared else home_directory(bridge, home)
    allowed = config.get('defaultPorts', [16600, 19999]) if shared else policies[0]['ports']
    try:
        try:
            value = json.loads(read_file(fd, path.name, [1024 * 1024, 1]))
        except FileNotFoundError:
            value = {'version': 1, 'ports': {}}
        if not isinstance(value, dict) or value.get('version') != 1 or not isinstance(value.get('ports'), dict):
            raise RuntimeError('Invalid existing port map')
        ports = value['ports']
        for key, port in ports.items():
            bridge.canonical_uuid(key)
            valid = 1 <= port <= 65535 if type(port) is int else False
            if not valid or not allowed or (not shared and not allowed[0] <= port <= allowed[1]):
                raise RuntimeError('Invalid existing port reservation')
        if len(set(ports.values())) != len(ports):
            raise RuntimeError('Duplicate port reservation')
        return ports
    finally:
        os.close(fd)


def manifest(bridge, config, source, all_projects=False):
    if all_projects:
        return global_manifest(bridge, config, source)
    project, scopes = candidates(bridge, config, source)
    ports = known_ports(bridge, config, project)
    result = []
    total_bytes = 0
    for scope, name in scopes:
        entry = {'key': bridge.scope_key(scope), 'projectId': project['id'],
                 'streamId': scope.get('streamId'), 'name': name,
                 'port': scope.get('port', ports.get(bridge.scope_key(scope)))}
        try:
            snapshot = store_snapshot(bridge, scope)
            total_bytes += len(json.dumps(snapshot).encode('utf-8'))
            if total_bytes > 48 * 1024 * 1024:
                raise RuntimeError('Project snapshot exceeds its size limit')
            entry.update(snapshot)
            home, _ = bridge.resolve(scope)
            entry['store'] = str(home / 'issues')
        except (OSError, ValueError, RuntimeError, bridge.RegistryError) as error:
            entry['error'] = str(error)
        result.append(entry)
    # Registry corruption/archive is a failed snapshot, never an apparently empty project.
    project_after, current = candidates(bridge, config, source)
    if [(bridge.scope_key(s), n) for s, n in scopes] != [(bridge.scope_key(s), n) for s, n in current]:
        raise RuntimeError('Project scopes changed during read; refresh to retry')
    return {'projectId': project['id'], 'projectName': project_after['name'],
            'currentScope': bridge.scope_key(source), 'scopes': result}


def global_manifest(bridge, config, source):
    """Enumerate registered owners, not paths or stores discovered from disk."""
    bridge.resolve(source)
    root = bridge.data_root()

    def inventory():
        registry, _ = bridge.read_registry(root / 'projects.json', root)
        result = []
        for project in registry['projects']:
            if project.get('archivedAt'):
                continue
            streams = bridge.read_stream_registry(root, project)['streams']
            result.append((project, [s for s in streams if not s.get('archivedAt')]))
        return result

    before = inventory()
    result = []
    total_bytes = 0
    for project, streams in before:
        ports = None
        port_error = None
        for stream in [None, *streams]:
            key = stream['id'] if stream else project['id']
            scope = bridge.select_scope(config, project['id'], stream['id'] if stream else None)
            entry = {'key': key, 'projectId': project['id'], 'projectName': project['name'],
                     'streamId': stream['id'] if stream else None,
                     'name': stream['name'] if stream else project['name']}
            if not scope:
                entry['error'] = 'Backlog is not enabled for this owner'
                entry['disabled'] = True
                result.append(entry)
                continue
            try:
                if ports is None and port_error is None:
                    try:
                        ports = known_ports(bridge, config, project)
                    except (OSError, ValueError, RuntimeError, bridge.RegistryError) as error:
                        port_error = str(error)
                if port_error:
                    raise RuntimeError(port_error)
                entry['port'] = scope.get('port', ports.get(key))
                snapshot = store_snapshot(bridge, scope)
                total_bytes += len(json.dumps(snapshot).encode('utf-8'))
                if total_bytes > 48 * 1024 * 1024:
                    raise RuntimeError('Global snapshot exceeds its size limit')
                entry.update(snapshot)
                home, _ = bridge.resolve(scope)
                entry['store'] = str(home / 'issues')
            except (OSError, ValueError, RuntimeError, bridge.RegistryError) as error:
                entry['error'] = str(error)
            result.append(entry)
    # Changes in any participating registry invalidate the entire read, not just a card.
    if before != inventory():
        raise RuntimeError('Global owners changed during read; refresh to retry')
    bridge.resolve(source)
    return {'projectId': source['projectId'],
            'projectName': next(p['name'] for p, _ in before if p['id'] == source['projectId']),
            'currentScope': bridge.scope_key(source), 'allProjects': True, 'scopes': result}


def validate_owner(bridge, config, source):
    """Fresh, non-initializing check immediately before a native API mutation.

    Do not cache this result: a server/editor can outlive its registered scope.
    """
    _, scopes = candidates(bridge, config, source)
    if not any(bridge.scope_key(scope) == bridge.scope_key(source) for scope, _ in scopes):
        raise RuntimeError('Owner is not active or opted in')
    store_snapshot(bridge, source)
    return {'writable': True}


def open_owner(bridge, config, source, target, all_projects=False):
    if all_projects:
        # Global navigation is explicit; normal project navigation stays project-local.
        current = global_manifest(bridge, config, source)
        owner = next((s for s in current['scopes'] if s['key'] == target and not s.get('error')), None)
        scope = bridge.select_scope(config, owner['projectId'], owner['streamId']) if owner else None
    else:
        _, scopes = candidates(bridge, config, source)
        scope = next((s for s, _ in scopes if bridge.scope_key(s) == target), None)
    if scope is None:
        raise RuntimeError('Owner is missing, archived, foreign or not opted in')
    # Explicit navigation may reserve a port/start an owner server, but may not initialize records.
    store_snapshot(bridge, scope)
    home, _ = bridge.resolve(scope)
    expected_name = bridge.project_name(config, home / 'issues')
    scope = bridge.with_port(config, scope)
    subprocess.run(['systemctl', '--user', 'start', bridge.unit(scope)], check=True, timeout=35)
    deadline = bridge.time.monotonic() + 10
    while bridge.api_project_name(scope) != expected_name:
        if bridge.time.monotonic() > deadline:
            raise RuntimeError('Owner editor did not become ready')
        bridge.time.sleep(0.1)
    bridge.resolve(scope)
    return {'origin': f"http://127.0.0.1:{scope['port']}"}
