#!/usr/bin/env python3
"""Super+E: a stream's private Codex page, Neovim, Pi and real live preview."""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import shutil
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

from entries import atomic_write, ensure_entry, entry_choices, locked, read_regular, safe_directory, uuid_string
from hyprland_control import desktop_argv, rule_args
from project_object import (RegistryError, project_workspace_lock, read_registry, read_stream_registry_view, stream_workspace_name,
                            stream_workspace_names, validate_stream_editor_workspace)
from agent_browser import app_launch_matches

PROJECT = '8e1b4cba-4b71-4b0c-902b-9ea9ea57bbc3'
CONTENT = Path(os.environ.get('ARCANE_AUTHORING_CONTENT', str(Path.home() / 'matrix/data/arcane-codex-notion/mdx-authoring')))
CODE = Path(os.environ.get('ARCANE_AUTHORING_CODE', str(Path.home() / 'matrix/projects/arcane-codex-notion')))
DATA = Path(os.environ.get('PROJECT_OBJECT_DATA_DIR', str(Path.home() / '.local/share/project-object')))
OBJECT_RUNTIME = Path(os.environ.get('PROJECT_OBJECT_RUNTIME_DIR', str(Path(os.environ.get('XDG_RUNTIME_DIR', '/run/user/' + str(os.getuid()))) / 'project-object')))
RUNTIME = OBJECT_RUNTIME.parent / 'arcane-authoring'
STATE = Path(os.environ.get('XDG_STATE_HOME', str(Path.home() / '.local/state'))) / 'arcane-authoring'
HYPRCTL = os.environ.get('ARCANE_AUTHORING_HYPRCTL', 'hyprctl')


def private_directory(path):
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return safe_directory(path)


def run(args, **kwargs):
    result = subprocess.run(args, text=True, capture_output=True, timeout=kwargs.pop('timeout', 20), **kwargs)
    if result.returncode:
        raise RuntimeError('Command failed: ' + str(args[0]) + '\n' + result.stderr[-2000:] + result.stdout[-1000:])
    return result.stdout


def query(name):
    return json.loads(run([HYPRCTL, name, '-j']))


def desktop(operation, argument):
    result = run(desktop_argv([HYPRCTL, 'dispatch', operation, argument]))
    if result.strip() != 'ok':
        raise RuntimeError('Desktop operation refused: ' + result)


def resolve_scope(workspace=None, stream_id=None):
    global PROJECT
    try:
        registry, _ = read_registry(DATA / 'projects.json', DATA)
    except (OSError, RegistryError, UnicodeDecodeError):
        # A compositor hotkey may still open the ordinary file manager when
        # project identity cannot be read. Never guess an authoring scope.
        if stream_id:
            raise
        return None
    projects = [p for p in registry['projects'] if not p.get('archivedAt') and
                (p['id'] == PROJECT if stream_id else (workspace or '').startswith(p['name'] + ' · '))]
    matches = []
    for project in projects:
        view = read_stream_registry_view(DATA, project)
        if view.get('errors'):
            raise ValueError('Stream registry needs repair: ' + '; '.join(view['errors']))
        matches.extend((project, s) for s in view['streams'] if not s.get('archivedAt') and
                       (s['id'] == stream_id if stream_id else workspace in stream_workspace_names(project['name'], s['name'])))
    if len(matches) != 1:
        if stream_id or matches:
            raise ValueError('Unknown or ambiguous active project/stream')
        return None
    project, stream = matches[0]
    PROJECT = project['id']
    return project, stream, stream_workspace_name(project['name'], stream['name'])


def process_start(pid):
    try:
        text = (Path('/proc') / str(int(pid)) / 'stat').read_text()
        return text[text.rfind(')') + 2:].split()[19]
    except (OSError, ValueError, IndexError, TypeError):
        return None


def record_window(client, **extra):
    return {k: client[k] for k in ('address', 'pid', 'class')} | {'start': process_start(client['pid'])} | extra


def same_window(record, clients, workspace):
    if not isinstance(record, dict) or not record.get('start'):
        return None
    for client in clients:
        if (client.get('mapped') and all(client.get(k) == record.get(k) for k in ('address', 'pid', 'class'))
                and process_start(client['pid']) == record['start']):
            if client.get('workspace', {}).get('name') not in (workspace if isinstance(workspace, tuple) else (workspace,)):
                raise ValueError('An authoring window was moved to another workspace; refusing to relocate it silently')
            return client
    return None


def find_pi(stream_id, workspace, clients, preferred=None):
    candidates = {}
    activity_root = Path(os.environ.get('PROJECT_OBJECT_RUNTIME_DIR', str(RUNTIME.parent / 'project-object'))) / 'pi-activity'
    for file in activity_root.glob('*.json'):
        try:
            data = json.loads(read_regular(file))
            if (data.get('projectId') != PROJECT or data.get('streamId') != stream_id
                    or not data.get('processStartTime') or process_start(data.get('pid')) != data['processStartTime']
                    or not data.get('kittyStartTime') or process_start(data.get('kittyPid')) != data['kittyStartTime']):
                continue
            matches = [c for c in clients if c.get('mapped') and c.get('pid') == data['kittyPid']
                       and c.get('workspace', {}).get('name') == workspace]
            # A shared terminal server cannot prove which OS window owns this Pi.
            if len(matches) == 1:
                candidates[matches[0]['address']] = (matches[0], data.get('updatedAt', ''))
        except (OSError, ValueError, KeyError):
            continue
    if preferred in candidates:
        return candidates[preferred][0]
    if candidates:
        return sorted(candidates.values(), key=lambda item: (item[1], item[0]['address']), reverse=True)[0][0]
    return None


def pane_geometry(monitor):
    scale = monitor['scale']
    width, height = monitor['width'], monitor['height']
    if monitor.get('transform', 0) in (1, 3, 5, 7):
        width, height = height, width
    left, top, right, bottom = monitor.get('reserved', [0, 0, 0, 0])
    x, y = monitor['x'] + left + 20, monitor['y'] + top + 20
    width, height = int(width / scale - left - right - 40), int(height / scale - top - bottom - 40)
    if width < 600 or height < 400:
        raise ValueError('Display is too small for a safe three-pane layout')
    lw, gap = int((width - 12) * .45), 12
    upper = (height - gap) // 2
    return {'nvim': (x, y, lw, upper), 'pi': (x, y + upper + gap, lw, height - upper - gap),
            'preview': (x + lw + gap, y, width - lw - gap, height)}


def arrange(windows, workspace):
    workspaces = query('workspaces')
    target = next((w for w in workspaces if w.get('name') == workspace), None)
    if target is None:
        raise ValueError('Invoking workspace no longer exists')
    monitor = next((m for m in query('monitors') if m['id'] == target['monitorID']), None)
    if monitor is None:
        raise ValueError('Editor display disappeared; layout left unchanged')
    geometries = pane_geometry(monitor)
    # Check every pane before the first irreversible layout change.
    clients = query('clients')
    for client in windows.values():
        current = same_window(record_window(client), clients, workspace)
        if current is None or current.get('grouped') or current.get('fullscreen'):
            raise ValueError('Authoring pane disappeared, is grouped or is fullscreen; layout left unchanged')
    for role, client in windows.items():
        current = same_window(record_window(client), query('clients'), workspace)
        if current is None:
            raise ValueError('Authoring window disappeared before layout')
        if current.get('grouped'):
            raise ValueError('Authoring window is grouped; ungroup it before applying the layout')
        if current.get('fullscreen'):
            raise ValueError('Authoring window is fullscreen; leave fullscreen before applying the layout')
        address = 'address:' + current['address']
        desktop('setfloating', address)
        x, y, w, h = geometries[role]
        desktop('resizewindowpixel', f'exact {w} {h},{address}')
        desktop('movewindowpixel', f'exact {x} {y},{address}')
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        clients = query('clients')
        valid = True
        for role, client in windows.items():
            live = same_window(record_window(client), clients, workspace)
            x, y, w, h = geometries[role]
            if not live or not live.get('floating') or any(abs(a - b) > 3 for a, b in zip(live['at'] + live['size'], [x, y, w, h])):
                valid = False
        if valid:
            return geometries
        time.sleep(.1)
    raise RuntimeError('Compositor did not apply the verified three-pane geometry')


def select_code(stream):
    proposed = Path(stream['mainDirectory']) if stream.get('mainDirectory') else CODE
    if not (proposed / 'workspace/scripts/dev-content.mjs').is_file():
        proposed = CODE
    if proposed.resolve() != proposed or not (proposed / 'workspace/package-lock.json').is_file():
        raise ValueError('A valid Codex development checkout is required')
    return proposed


def allocate_port(stream_id):
    private_directory(STATE)
    with locked(STATE / 'ports.lock'):
        file = STATE / 'ports.json'
        ports = json.loads(read_regular(file)) if file.exists() else {}
        if not isinstance(ports, dict) or any(not isinstance(v, int) or v not in range(44100, 44300) for v in ports.values()):
            raise ValueError('Invalid stable preview port registry')
        if stream_id in ports:
            return ports[stream_id]
        for port in range(44100, 44300):
            if port in ports.values():
                continue
            with socket.socket() as probe:
                try:
                    probe.bind(('127.0.0.1', port))
                except OSError:
                    continue
            ports[stream_id] = port
            atomic_write(file, ports)
            return port
        raise ValueError('No free authoring preview port')


def server_ready(port, spec):
    try:
        with urlopen(f'http://127.0.0.1:{port}/api/private-content/version', timeout=2) as response:
            return response.status == 200 and bool(json.load(response).get('version'))
    except Exception:
        return False


def ensure_server(stream, code):
    port = allocate_port(stream['id'])
    spec_file = RUNTIME / (stream['id'] + '.server.json')
    spec = server_spec(stream, code, port)
    unit = 'arcane-authoring-preview@' + stream['id'] + '.service'
    active = run(['systemctl', '--user', 'show', unit, '--property=ActiveState', '--value']).strip()
    if active in ('active', 'activating'):
        if not spec_file.exists() or json.loads(read_regular(spec_file)) != spec:
            raise ValueError('Owned preview is running with different inputs; refusing to restart it')
    else:
        with socket.socket() as probe:
            try:
                probe.bind(('127.0.0.1', port))
            except OSError:
                raise ValueError('Stable preview port belongs to another process; refusing to adopt it') from None
        atomic_write(spec_file, spec)
        run(['systemctl', '--user', 'start', '--no-block', unit])
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline:
        state = run(['systemctl', '--user', 'show', unit, '--property=ActiveState', '--value']).strip()
        if state == 'failed':
            raise RuntimeError('Preview failed; inspect journalctl --user -u ' + unit)
        if state == 'active' and server_ready(port, spec):
            return port
        time.sleep(1)
    raise RuntimeError('Preview startup timed out; inspect journalctl --user -u ' + unit)


def server_spec(stream, code, port):
    spec = {'streamId': stream['id'], 'code': str(code), 'content': str(CONTENT), 'port': port}
    # Preserve running Codex preview specs; other projects use the same shared host.
    if PROJECT != '8e1b4cba-4b71-4b0c-902b-9ea9ea57bbc3':
        spec['projectId'] = PROJECT
    return spec


def serve(stream_id):
    global PROJECT
    uuid_string(stream_id)
    safe_directory(RUNTIME)
    spec = json.loads(read_regular(RUNTIME / (stream_id + '.server.json')))
    PROJECT = uuid_string(spec.get('projectId', '8e1b4cba-4b71-4b0c-902b-9ea9ea57bbc3'))
    _, stream, _ = resolve_scope(stream_id=stream_id)
    code = select_code(stream)
    if spec != server_spec(stream, code, allocate_port(stream_id)):
        raise ValueError('Preview request does not match the registered stream')
    workspace = code / 'workspace'
    if not (workspace / 'node_modules').exists():
        # Bootstrap only an absent dependency tree, never replace someone else's.
        with locked(RUNTIME / ('dependencies-' + __import__('hashlib').sha256(str(workspace).encode()).hexdigest() + '.lock')):
            if not (workspace / 'node_modules').exists():
                subprocess.run(['npm', 'ci', '--no-audit', '--no-fund'], cwd=workspace, check=True)
    if not (workspace / 'node_modules/next/dist/bin/next').is_file():
        raise ValueError('Existing dependency tree is incomplete; refusing destructive npm ci')
    environment = {**os.environ, 'ARCANE_NEXT_DIST_DIR': '.next-authoring-' + stream_id,
                   'NEXT_TELEMETRY_DISABLED': '1'}
    os.chdir(workspace)
    os.execvpe('node', ['node', 'scripts/dev-content.mjs', str(CONTENT), '--port', str(spec['port'])], environment)


def exact_class(clients, class_name, workspace):
    matches = [c for c in clients if c.get('mapped') and c.get('class') == class_name]
    if len(matches) > 1:
        raise ValueError('Duplicate authoring windows; refusing to guess')
    if matches and matches[0].get('workspace', {}).get('name') != workspace:
        raise ValueError('An existing authoring window is on another workspace')
    return matches[0] if matches else None


def verify_invoking_workspace(workspace):
    # Use the same immutable verifier as project-file-open. An explicit --stream
    # is not permission to route a terminal from an unrelated invoking workspace.
    helper = Path(shutil.which('project-workspace-exec') or '/missing/project-workspace-exec').resolve()
    implementation = helper.with_name('.project-workspace-exec-wrapped')
    api = runpy.run_path(str(implementation if implementation.exists() else helper))
    old = os.environ.get('PROJECT_OBJECT_WORKSPACE_NAME')
    try:
        # The expected target is not evidence of terminal ownership. Disable
        # the helper's environment fallback so missing/ambiguous ancestry fails.
        os.environ.pop('PROJECT_OBJECT_WORKSPACE_NAME', None)
        actual = api['invoking_workspace'](api['hypr_clients']())
    finally:
        if old is None:
            os.environ.pop('PROJECT_OBJECT_WORKSPACE_NAME', None)
        else:
            os.environ['PROJECT_OBJECT_WORKSPACE_NAME'] = old
    if actual not in (workspace if isinstance(workspace, tuple) else (workspace,)):
        raise ValueError('Explicit stream does not match the invoking terminal workspace; refusing to launch')
    return actual


def verify_picker_handoff(workspace):
    """A picker handoff must actually be a child of this generation's daemon."""
    gui = Path(shutil.which('project-picker-gui') or '/missing/project-picker-gui').resolve()
    source = gui.with_name('.project-picker-gui-wrapped')
    allowed = {str(gui), str(source)}
    runtime = Path(os.environ.get('PROJECT_OBJECT_RUNTIME_DIR', str(RUNTIME.parent / 'project-object')))
    record = json.loads(read_regular(runtime / 'picker-gui.json'))
    parent = os.getppid()
    command = record.get('command')
    argv = (Path('/proc') / str(parent) / 'cmdline').read_bytes().split(b'\0')
    if (record.get('pid') != parent or command not in allowed or os.fsencode(command) not in argv):
        raise ValueError('Entry handoff must come from the verified project picker')
    actual = query('activeworkspace')['name']
    if actual not in (workspace if isinstance(workspace, tuple) else (workspace,)):
        raise ValueError('Picker target is not the current stream workspace')
    return actual


def detach_picker_handoff():
    # The daemon can be shown on another workspace while Next starts. Do not
    # let that later GUI window become the launch helper's invoking ancestor.
    # Prove the picker or invoking terminal first, then detach the operation.
    # Placement can now use its verified companion target without an ancestor
    # main-workspace window overriding it. Never detach before scope proof.
    parent = os.getpid()
    sys.stdout.flush()
    sys.stderr.flush()
    if os.fork():
        os._exit(0)
    os.setsid()
    deadline = time.monotonic() + 5
    while os.getppid() == parent:
        if time.monotonic() >= deadline:
            raise RuntimeError('Could not detach authoring from the picker')
        time.sleep(.01)


def launch_terminal(args, class_name, workspace, *, from_hotkey=False):
    # A compositor hotkey has no terminal ancestor; open_view captures its
    # workspace once. Explicit stream handoffs must prove terminal ownership.
    if not from_hotkey:
        verify_invoking_workspace(workspace)
    # Bounded stable rule per role/stream; independent stream launches must not
    # overwrite or disable one another's focus-suppression policy.
    rule = 'arcane-authoring-terminal-' + class_name
    result = run([HYPRCTL, *rule_args(rule, {'match': {'class': '^' + re.escape(class_name) + '$'},
                 'no_initial_focus': True, 'suppress_event': 'activate activatefocus',
                 'workspace': 'name:' + workspace + ' silent'})])
    if result.strip() != 'ok':
        raise RuntimeError('Could not install exact terminal placement rule')
    try:
        environment = {**os.environ, 'PROJECT_OBJECT_WORKSPACE_NAME': workspace}
        output = run(['project-workspace-exec', *args], env=environment, timeout=30)
        print(output, end='', flush=True)
        found = exact_class(query('clients'), class_name, workspace)
        if not found:
            raise RuntimeError('New terminal identity could not be verified')
        return found
    finally:
        if run([HYPRCTL, *rule_args(rule)]).strip() != 'ok':
            raise RuntimeError('Could not disable terminal placement rule')


def validate_editor_role(project, stream):
    registry, _ = read_registry(DATA / 'projects.json', DATA)
    return validate_stream_editor_workspace(DATA, registry, project, stream)


def migrate_owned_panes(state, stream, main, editor):
    clients = query('clients')
    moves = []
    for role in ('nvim', 'pi', 'preview'):
        if role == 'pi' and isinstance(state.get(role), dict) and state[role].get('class') != 'arcane-pi-' + stream['id']:
            state.pop(role, None)
            continue
        client = same_window(state.get(role), clients, (main, editor))
        if client is None or client.get('workspace', {}).get('name') == editor:
            continue
        expected = ('arcane-nvim-' if role == 'nvim' else 'arcane-pi-') + stream['id']
        owned = (app_launch_matches(client, state.get('previewLaunch')) if role == 'preview' and state.get('previewLaunch')
                 else client.get('class') == expected if role != 'preview' else False)
        if role == 'pi' and not owned:
            # Earlier authoring reused ordinary main-workspace agents. Leave
            # those sessions and windows untouched, and create a companion agent.
            state.pop('pi', None)
            continue
        if not owned or client.get('grouped') or client.get('fullscreen'):
            raise ValueError('Cannot safely relocate an existing authoring pane')
        if role == 'pi' and find_pi(stream['id'], main, clients, client['address']) != client:
            raise ValueError('Cannot verify the existing authoring agent')
        if state.get('editorWorkspace') == editor:
            raise ValueError('An authoring pane was moved to main; refusing to undo your move')
        moves.append(client)
    # Validate the full migration before moving any window.
    for client in moves:
        desktop('movetoworkspacesilent', f"name:{editor},address:{client['address']}")
        if same_window(record_window(client), query('clients'), editor) is None:
            raise ValueError('Authoring pane relocation could not be verified')


def restored_editor_pi(project, stream, editor):
    helper = Path(shutil.which('project-picker-tui') or '/missing/project-picker-tui').resolve()
    implementation = helper.with_name('.project-picker-tui-wrapped')
    api = runpy.run_path(str(implementation if implementation.exists() else helper))
    snapshot = api['read_workspace_snapshot'](project, stream)
    if not snapshot:
        return []
    live = api['live_pi_session_ids'](project, stream)
    retained = set()
    for window in snapshot.get('windows', []):
        if not isinstance(window, dict) or window.get('workspace', {}).get('name') != editor or window.get('class') != 'arcane-pi-' + stream['id']:
            continue
        for record in window.get('piSessions', []):
            session = record.get('sessionId') if isinstance(record, dict) else None
            if isinstance(session, str) and session not in live and api['session_id_exists'](project, stream, session):
                retained.add(session)
    if len(retained) > 1:
        raise ValueError('Multiple retained Editor sessions; choose which Pi session to resume explicitly')
    return ['--session', retained.pop()] if retained else []


def open_view(args):
    requested_at = time.monotonic_ns()
    # Hotkeys inherit compositor env, not a Pi terminal. Capture the workspace
    # exactly once; explicit scoped agent calls use their verified target instead.
    origin = query('activeworkspace')['name'] if not args.stream else None
    scope = resolve_scope(workspace=origin, stream_id=args.stream)
    if scope is None:
        run(['project-picker'])
        return
    project, stream, main = scope
    workspace = validate_editor_role(project, stream)
    if any(c in workspace for c in ';[],\r\n\0'):
        raise ValueError('Workspace name cannot be represented safely')
    from_picker = getattr(args, 'from_picker', False)
    if args.stream:
        origin = verify_picker_handoff((main, workspace)) if from_picker else verify_invoking_workspace((main, workspace))
        detach_picker_handoff()
    elif origin == workspace:
        # A companion belongs to exactly one stream, so its return target is
        # that stream's main workspace, never the project-wide browser.
        if any(c.get('mapped') and c.get('workspace', {}).get('name') == main
               and c.get('class') not in ('project-picker', 'dev.project_object.Picker') for c in query('clients')):
            desktop('workspace', 'name:' + main)
        else:
            run(['project-picker-tui', '--restore-main', '--project-id', project['id'],
                 '--stream-id', stream['id'], '--requested-at', str(requested_at), '--origin', origin], timeout=60)
        return
    choices = entry_choices(CONTENT, PROJECT, stream['id'])
    if not choices['linked'] and not args.bind_page and not getattr(args, 'create_entry', False):
        run(['project-picker', '--entries', '--project-id', PROJECT, '--stream-id', stream['id']])
        return
    private_directory(RUNTIME)
    private_directory(STATE)
    # A shortcut switches only after verifying role ownership. Explicit agent
    # --no-focus handoffs can create the companion silently without switching.
    focus = not args.no_focus and not os.environ.get('PI_CODING_AGENT')
    with locked(RUNTIME / (stream['id'] + '.lock'), nonblocking=True), project_workspace_lock(RUNTIME, project['id']):
        closed_at = read_regular(RUNTIME / (stream['id'] + '.lock')).strip()
        if closed_at and (not closed_at.isdigit() or int(closed_at) >= requested_at):
            raise ValueError('Stream closed after this Editor request began; open it again deliberately')
        # Archive/close use this same lock through their lifecycle update. An
        # operation resolved before archive must not resurrect an inactive stream.
        fresh = resolve_scope(stream_id=stream['id'])
        if (fresh is None or fresh[0].get('id') != project.get('id') or fresh[1]['id'] != stream['id']
                or fresh[2] != main or validate_editor_role(fresh[0], fresh[1]) != workspace):
            raise ValueError('Stream identity changed before Editor opening; retry from its current workspace')
        project, stream, _ = fresh
        state_file = RUNTIME / (stream['id'] + '.windows.json')
        state = json.loads(read_regular(state_file)) if state_file.exists() else {}
        existing = [c for c in query('clients') if c.get('mapped') and c.get('workspace', {}).get('name') == workspace]
        if existing and state.get('editorWorkspace') != workspace:
            raise ValueError('Editor workspace already contains unowned windows; refusing to adopt it')
        # Remember main conversations before leaving them, not only during a
        # later whole-stream close. A manual main-window close can then be
        # recovered by the Editor → main toggle as well.
        run(['project-snapshot', '--remember', '--project-id', project['id'], '--stream-id', stream['id']])
        migrate_owned_panes(state, stream, main, workspace)
        state['editorWorkspace'] = workspace
        atomic_write(state_file, state)
        if focus and query('activeworkspace')['name'] == origin:
            desktop('workspace', 'name:' + workspace)
        code = select_code(stream)
        entry = ensure_entry(CONTENT, PROJECT, stream['id'], stream['name'], args.bind_page,
                             adopt_title=not getattr(args, 'create_entry', False))
        print(json.dumps({'entry': entry}), flush=True)
        port = ensure_server(stream, code)
        # Stable UUID route is deliberately supported by Codex's existing reader.
        url = f'http://127.0.0.1:{port}/project-shell-study/content-home/{entry["id"]}'
        clients = query('clients')
        saved_pi = same_window(state.get('pi'), clients, workspace)
        preferred = saved_pi['address'] if saved_pi else query('activewindow').get('address')
        pi = find_pi(stream['id'], workspace, clients, preferred)
        pi_class = 'arcane-pi-' + stream['id']
        if pi is None:
            candidate = exact_class(clients, pi_class, workspace)
            if candidate is not None:
                # A class name alone is not evidence that this is a scoped agent.
                raise ValueError('Authoring agent has no verified activity record yet; retry after it starts')
        if pi is None:
            pi = launch_terminal(['project-terminal', '--project-id', PROJECT, '--stream-id', stream['id'],
                                 '--class', pi_class, '--directory', str(Path(entry['file']).parent), '--', 'pi',
                                 *restored_editor_pi(project, stream, workspace)], pi_class, workspace,
                                 from_hotkey=True)
        state['pi'] = record_window(pi)
        atomic_write(state_file, state)
        nvim_class = 'arcane-nvim-' + stream['id']
        nvim = same_window(state.get('nvim'), query('clients'), workspace) or exact_class(query('clients'), nvim_class, workspace)
        if nvim is None:
            nvim = launch_terminal(['kitty', '--class', nvim_class, '--title', 'Codex · ' + stream['name'],
                                    '--directory', str(Path(entry['file']).parent), '--', 'nvim',
                                    '--listen', str(RUNTIME / (stream['id'] + '.nvim.sock')), '--', entry['file']], nvim_class, workspace, from_hotkey=True)
        state['nvim'] = record_window(nvim)
        atomic_write(state_file, state)
        preview = same_window(state.get('preview'), query('clients'), workspace)
        if preview is None:
            launch_id = state.get('previewLaunch') or secrets.token_hex(16)
            state['previewLaunch'] = launch_id
            atomic_write(state_file, state)
            matches = [c for c in query('clients') if c.get('mapped') and app_launch_matches(c, launch_id)]
            if len(matches) > 1:
                raise ValueError('Duplicate preview windows; refusing to guess')
            if matches:
                preview = matches[0]
                if preview.get('workspace', {}).get('name') != workspace:
                    raise ValueError('Preview was moved to another workspace')
            else:
                # Use the existing shared-profile browser router and its exact,
                # launch-scoped no-focus placement/verification path.
                run(['project-browser', 'open', url], env={**os.environ,
                    'PROJECT_OBJECT_LAUNCH_WORKSPACE_NAME': workspace, 'PROJECT_OBJECT_LAUNCH_ID': launch_id}, timeout=30)
                matches = [c for c in query('clients') if c.get('mapped') and app_launch_matches(c, launch_id)]
                if len(matches) != 1 or matches[0].get('workspace', {}).get('name') != workspace:
                    raise RuntimeError('Preview launch was not uniquely verified')
                preview = matches[0]
        state['preview'] = record_window(preview)
        atomic_write(state_file, state)
        geometry = arrange({'pi': pi, 'nvim': nvim, 'preview': preview}, workspace)
        if not args.no_focus and not os.environ.get('PI_CODING_AGENT') and query('activeworkspace')['name'] == workspace:
            desktop('focuswindow', 'address:' + nvim['address'])
        print(json.dumps({'workspace': workspace, 'url': url, 'geometry': geometry, 'windows': state}), flush=True)


def main():
    global PROJECT
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project', help='Owning project UUID (defaults to Arcane Codex for explicit stream calls)')
    parser.add_argument('--stream', help='Explicit stream UUID for an approved agent handoff')
    parser.add_argument('--choices', action='store_true', help='Read-only JSON entry choices for the project picker')
    parser.add_argument('--create-entry', action='store_true', help='Explicitly create a new private draft for this stream')
    parser.add_argument('--from-picker', action='store_true', help='Picker handoff; requires the current target workspace')
    parser.add_argument('--bind-page', help='Use this existing stable page UUID without rewriting its source')
    parser.add_argument('--no-focus', action='store_true')
    parser.add_argument('--entry-only', action='store_true', help='Create/reuse the explicit stream entry without launching UI')
    parser.add_argument('--serve', metavar='STREAM_UUID', help=argparse.SUPPRESS)
    args = parser.parse_args()
    try:
        if args.project:
            PROJECT = uuid_string(args.project)
            if not args.stream:
                raise ValueError('--project requires --stream')
        if args.choices:
            if not args.stream:
                raise ValueError('--choices requires --stream')
            _, stream, _ = resolve_scope(stream_id=args.stream)
            print(json.dumps(entry_choices(CONTENT, PROJECT, stream['id'])))
        elif args.serve:
            serve(args.serve)
        elif args.entry_only:
            if not args.stream:
                raise ValueError('--entry-only requires an explicit --stream UUID')
            _, stream, _ = resolve_scope(stream_id=args.stream)
            print(json.dumps(ensure_entry(CONTENT, PROJECT, stream['id'], stream['name'], args.bind_page)))
        else:
            open_view(args)
    except BlockingIOError:
        try:
            if not args.no_focus and not os.environ.get('PI_CODING_AGENT') and not args.stream:
                current = query('activeworkspace')['name']
                scope = resolve_scope(workspace=current)
                if scope:
                    project, stream, main = scope
                    target = validate_editor_role(project, stream)
                    state_file = RUNTIME / (stream['id'] + '.windows.json')
                    if current == main and state_file.exists() and json.loads(read_regular(state_file)).get('editorWorkspace') == target:
                        desktop('workspace', 'name:' + target)
        except (OSError, ValueError, RuntimeError, RegistryError) as error:
            print('arcane-authoring: could not return to starting Editor: ' + str(error), file=sys.stderr)
        print('arcane-authoring: this stream is already opening', flush=True)
    except Exception as error:
        print('arcane-authoring: ' + str(error), file=sys.stderr)
        if not args.entry_only and not args.serve and not args.choices:
            subprocess.run(['notify-send', '--app-name=Codex authoring', 'Could not open Codex authoring', str(error)], check=False)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
