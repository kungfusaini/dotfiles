#!/usr/bin/env python3
"""Real hidden Wayland lifecycle, using workspace_exec_integration's harness.

Run via that harness with --stream-lifecycle. Real Kitty/Neovim/compositor and
source lifecycle code; synthetic idle Pi protocol and Kitty preview stand-ins.
No real accounts, content, browser profile, or Pi inference are used.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import sys
import time
import uuid
from unittest import mock

from workspace_exec_integration import wait_for

ROOT = Path(__file__).resolve().parents[1]


def start_time(pid):
    text = (Path('/proc') / str(pid) / 'stat').read_text()
    return text[text.rfind(')') + 2:].split()[19]


def fake_agent(session):
    """Real process, session file and close ACK boundary; no model invocation."""
    runtime = Path(os.environ['PROJECT_OBJECT_RUNTIME_DIR'])
    pid, kitty = os.getpid(), int(os.environ['KITTY_PID'])
    directory = runtime / 'pi-activity'
    directory.mkdir(parents=True, exist_ok=True)
    session_dir = Path(os.environ['PI_CODING_AGENT_SESSION_DIR'])
    session_dir.mkdir(parents=True, exist_ok=True)
    (session_dir / ('2026-01-01_' + session + '.jsonl')).write_text(json.dumps({'type': 'session', 'version': 3, 'id': session, 'cwd': os.getcwd()}) + '\n')
    record = {'version': 1, 'pid': pid, 'processStartTime': start_time(pid), 'kittyPid': kitty,
              'kittyStartTime': start_time(kitty), 'projectId': os.environ['PROJECT_OBJECT_ID'],
              'streamId': os.environ['PROJECT_OBJECT_STREAM_ID'], 'sessionId': session,
              'state': 'idle', 'updatedAt': '2026-12-10T00:00:00Z'}
    while True:
        target = directory / (str(pid) + '.json')
        temporary = target.with_suffix('.tmp')
        temporary.write_text(json.dumps(record))
        temporary.replace(target)
        request = runtime / 'pi-close' / (str(pid) + '.request.json')
        if request.exists():
            value = json.loads(request.read_text())
            ack = request.with_name(str(pid) + '.ack.json')
            ack.write_text(json.dumps({'version': 1, 'pid': pid, 'token': value['token'],
                                       'processStartTime': record['processStartTime']}))
        time.sleep(.025)


def exercise(args, environment, ctl, clients, root, events):
    env = dict(environment)
    for key in ('HOME', 'XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_STATE_HOME', 'XDG_CACHE_HOME', 'XDG_RUNTIME_DIR'):
        assert Path(env[key]).is_relative_to(root), 'mutable application state escapes test root: ' + key
    for key in list(env):
        if key.startswith(('PI_', 'PROJECT_OBJECT_', 'PROJECT_BROWSER_', 'PROJECT_PICKER_', 'ARCANE_AUTHORING_', 'HYPRLAND_CONTROL_TEST_')):
            env.pop(key)
    env.update(PROJECT_OBJECT_DATA_DIR=str(root / 'objects'), PROJECT_OBJECT_STATE_DIR=str(root / 'objects-state'),
               PROJECT_OBJECT_RUNTIME_DIR=str(root / 'r' / 'project-object'), PROJECT_PICKER_HYPRCTL=args.hyprctl,
               ARCANE_AUTHORING_HYPRCTL=args.hyprctl, PROJECT_PICKER_KITTY=args.kitty,
               PROJECT_OBJECT_SNAPSHOT=str(ROOT / 'bin/project-snapshot'),
               PYTHONDONTWRITEBYTECODE='1')
    bin_dir = root / 'bin'
    bin_dir.mkdir()
    for name in ('project-picker-tui', 'project-terminal', 'project-snapshot', 'project-workspace-exec'):
        (bin_dir / name).symlink_to(ROOT / 'bin' / name)
    env['PATH'] = str(bin_dir) + ':' + env['PATH']
    env['PYTHONPATH'] = ':'.join([str(ROOT / 'lib'), str(ROOT.parent / 'hyprland-control'), str(ROOT.parent / 'arcane-authoring')])
    wrapper = root / 'terminal'
    wrapper.write_text('#!' + sys.executable + '\n' +
        'import os,sys,uuid\nos.environ.update(' + repr({k: env[k] for k in ('PROJECT_OBJECT_DATA_DIR', 'PROJECT_OBJECT_STATE_DIR', 'PROJECT_OBJECT_RUNTIME_DIR', 'PROJECT_PICKER_HYPRCTL', 'PROJECT_PICKER_KITTY', 'PYTHONPATH')}) + ')\na=sys.argv[1:]\n' +
        'session=a[a.index("--session")+1] if "--session" in a else uuid.uuid4().hex\n' +
        'cut=a.index("-e") if "-e" in a else a.index("--") if "--" in a else len(a)\n' +
        'a=a[:cut]+["--config","NONE","--",' + repr(sys.executable) + ',' + repr(str(Path(__file__).resolve())) + ',"--fake-agent",session]\n' +
        'os.execv(' + repr(sys.executable) + ',[' + repr(sys.executable) + ',' + repr(str(ROOT / 'bin/project-terminal')) + ',*a])\n')
    wrapper.chmod(0o700)
    env['PROJECT_OBJECT_TERMINAL'] = str(wrapper)
    with mock.patch.dict(os.environ, env, clear=True):
        api = runpy.run_path(str(ROOT / 'bin/project-picker-tui'))
        b = type('Backend', (), {})()
        b.__dict__.update(api)
        registry = {'version': 1, 'projects': []}
        project = b.create_project(registry, 'Lifecycle Test', str(root))
        stream = b.create_stream(project, {'version': 1, 'streams': []}, 'Work', use_worktree=False)
        main, editor = b.scope_workspace_names(project, stream)
        session = b.load_session()
        ctl('dispatch', 'workspace', 'name:Unrelated')
        # A foreign pane makes preservation and the close landing observable.
        ctl('dispatch', 'exec', shlex.join([args.kitty, '--config', 'NONE', '--class', 'foreign-test', '--', 'sleep', '600']))
        wait_for(lambda: any(c['class'] == 'foreign-test' for c in clients()))
        b.enter_registered_stream(project, stream, session)
        first_main = wait_for(lambda: next((c for c in clients() if c['workspace']['name'] == main), None))
        first_main_identity = (first_main['address'], first_main['pid'], start_time(first_main['pid']))
        wait_for(lambda: json.loads(ctl('activewindow', '-j')).get('address') == first_main['address'])
        def live_records():
            return [json.loads(p.read_text()) for p in (b.RUNTIME_ROOT / 'pi-activity').glob('*.json') if _live(p)]
        original_main_session = wait_for(lambda: next((r['sessionId'] for r in live_records() if r['kittyPid'] == first_main['pid']), None))
        print('PASS real main launch: exact workspace and keyboard focus', flush=True)
        sys.path.insert(0, str(ROOT.parent / 'arcane-authoring'))
        spec = importlib.util.spec_from_file_location('hidden_authoring', ROOT.parent / 'arcane-authoring/authoring.py')
        app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(app)
        assert app.STATE.is_relative_to(root) and app.RUNTIME.is_relative_to(root)
        entry = root / 'entry.mdx'
        entry.write_text('Synthetic lifecycle test\n')
        saved_run = app.run
        def authoring_run(command, **kw):
            if command[:2] == ['project-browser', 'open']:
                token = kw['env']['PROJECT_OBJECT_LAUNCH_ID']
                role = 'vivaldi-127.0.0.1__poagent' + token + '0' * 16 + '-test'
                app.launch_terminal([args.kitty, '--config', 'NONE', '--override', 'confirm_os_window_close=0', '--class', role, '--', 'sleep', '600'],
                                    role, editor, from_hotkey=True)
                return ''
            # Route synthetic Pi launches through the source terminal wrapper.
            if command[:2] == ['project-workspace-exec', 'project-terminal']:
                command = [command[0], str(wrapper), *command[2:]]
            return saved_run(command, **kw)
        args_e = argparse.Namespace(stream=None, no_focus=False, bind_page=None)
        with mock.patch.object(app, 'entry_choices', return_value={'linked': stream['id']}), \
             mock.patch.object(app, 'ensure_entry', return_value={'id': stream['id'], 'file': str(entry)}), \
             mock.patch.object(app, 'select_code', return_value=root), \
             mock.patch.object(app, 'ensure_server', return_value=44000), \
             mock.patch.object(app, 'run', side_effect=authoring_run):
            app.open_view(args_e)
            panes = [c for c in clients() if c['workspace']['name'] == editor]
            assert len(panes) == 3, panes
            nvim = next(c for c in panes if c['class'].startswith('arcane-nvim-'))
            assert json.loads(ctl('activewindow', '-j'))['address'] == nvim['address']
            app.open_view(args_e)
            assert json.loads(ctl('activeworkspace', '-j'))['name'] == main
            app.open_view(args_e)
            assert len([c for c in clients() if c['workspace']['name'] == editor]) == 3
            print('PASS real E round trips: three owned panes reused; main preserved', flush=True)
            # Main was remembered automatically on E. Manually remove it:
            # return must restore that exact conversation, without a close first.
            ctl('dispatch', 'closewindow', 'address:' + first_main['address'])
            wait_for(lambda: not any(c['address'] == first_main['address'] for c in clients()))
            app.open_view(args_e)
            restored = wait_for(lambda: next((c for c in clients() if c['workspace']['name'] == main), None))
            assert (restored['address'], restored['pid'], start_time(restored['pid'])) != first_main_identity
            restored_session = wait_for(lambda: next((r['sessionId'] for r in live_records() if r['kittyPid'] == restored['pid']), None))
            assert restored_session == original_main_session
            wait_for(lambda: json.loads(ctl('activewindow', '-j')).get('address') == restored['address'])
            app.open_view(args_e)
            print('PASS real missing-main restoration and keyboard focus', flush=True)
            # Remove preview, return, then open again: only that pane is repaired.
            preview = next(c for c in clients() if c['class'].startswith('vivaldi-127.0.0.1__poagent'))
            ctl('dispatch', 'closewindow', 'address:' + preview['address'])
            wait_for(lambda: not any(c['address'] == preview['address'] for c in clients()))
            app.open_view(args_e)
            app.open_view(args_e)
            assert len([c for c in clients() if c['workspace']['name'] == editor]) == 3
            print('PASS real missing-pane recovery', flush=True)
            socket = app.RUNTIME / (stream['id'] + '.nvim.sock')
            subprocess.run(['nvim', '--server', str(socket), '--remote-expr', 'setline(1, "unsaved synthetic text")'], env=env, check=True)
            before = {c['address'] for c in clients()}
            try:
                b.close_stream(project, stream, session)
            except RuntimeError as error:
                assert 'unsaved' in str(error), str(error)
            else:
                raise AssertionError('unsaved Editor close was not refused')
            assert {c['address'] for c in clients()} == before
            subprocess.run(['nvim', '--server', str(socket), '--remote-expr', 'setbufvar(bufnr("%"), "&modified", 0)'], env=env, check=True)
            b.close_stream(project, stream, session)
            wait_for(lambda: all(c['workspace']['name'] not in (main, editor) for c in clients()))
            assert any(c['class'] == 'foreign-test' for c in clients())
            assert json.loads(ctl('activeworkspace', '-j'))['name'] not in (main, editor)
            print('PASS real whole-stream close: unsaved refusal, safe nvim exit, unrelated pane preserved', flush=True)
            b.enter_registered_stream(project, stream, session)
            wait_for(lambda: any(c['workspace']['name'] == main for c in clients()))
            wait_for(lambda: len([p for p in (b.RUNTIME_ROOT / 'pi-activity').glob('*.json') if _live(p)]) >= 1)
            app.open_view(args_e)
            assert len([c for c in clients() if c['workspace']['name'] == editor]) == 3
            print('PASS real close → reopen → E restoration', flush=True)
        (root / 'lifecycle-result.json').write_text(json.dumps({'status': 'pass', 'main': main, 'editor': editor,
            'coverage': 'real Kitty/Neovim/focus/placement/close; synthetic Pi and preview; no real browser/service/inference'}, indent=2))
        print('PASS hidden lifecycle; evidence: ' + str(root), flush=True)


def _live(path):
    try:
        value = json.loads(path.read_text())
        return start_time(value['pid']) == value['processStartTime']
    except (OSError, ValueError, KeyError):
        return False


if __name__ == '__main__' and sys.argv[1:2] == ['--fake-agent']:
    fake_agent(sys.argv[2])
