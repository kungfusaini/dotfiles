"""Native chooser proof; run only with private-x11-run, never the live display."""
import importlib.util
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import signal
import sys
import time
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
WORK = Path('/tmp/work/entry-picker')
WORK.mkdir(parents=True, exist_ok=True)
os.environ['PROJECT_OBJECT_DATA_DIR'] = str(WORK / 'data')
os.environ['PROJECT_OBJECT_STATE_DIR'] = str(WORK / 'state')
os.environ['PROJECT_OBJECT_RUNTIME_DIR'] = str(WORK / 'runtime')
loader = SourceFileLoader('entry_picker_probe', os.environ.get('ENTRY_PICKER_GUI_SOURCE', str(ROOT / 'bin/project-picker-gui')))
spec = importlib.util.spec_from_loader(loader.name, loader)
module = importlib.util.module_from_spec(spec)
loader.exec_module(module)
Gtk, GLib = module.Gtk, module.GLib
project = {'id': '11111111-1111-4111-8111-111111111111', 'name': 'Synthetic Codex', 'mainDirectory': str(WORK)}
stream = {'id': '22222222-2222-4222-8222-222222222222', 'name': 'Classical Music'}
entry = {'id': '33333333-3333-4333-8333-333333333333', 'title': 'Journey Through Classical Music', 'file': str(WORK / 'index.mdx')}
choices = {'entries': [entry], 'linked': None}
registry = {'version': 1, 'projects': [project]}
view = {'version': 1, 'streams': [stream], 'errors': []}
backend = module.backend
backend.load_registry = lambda: registry
backend.load_stream_registry_view = lambda _: view
backend.load_session = lambda **_: {'version': 2, 'openWorkspaces': []}
backend.reconcile_session = lambda _, session: session
backend.active_workspace_name = lambda: 'Synthetic Codex · Classical Music'
backend.hypr_json = lambda _: []
backend.notify_error = lambda error: (_ for _ in ()).throw(AssertionError(error))
backend.prepare_stream_worktree = mock.Mock()
backend.enter_stream = mock.Mock()
app = module.PickerApplication(persistent=True, start_hidden=True)
app.load_agent_activity = lambda: {}
app.preload_context_cache = lambda: None
app.register(None)
app.activate()
assert app.window is not None


def drain(until=lambda: True):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        while GLib.MainContext.default().pending():
            GLib.MainContext.default().iteration(False)
        if until():
            return
        time.sleep(.01)
    raise AssertionError('Native chooser timeout')


def command(argv, **kwargs):
    assert argv == ['arcane-authoring', '--choices', '--project', project['id'], '--stream', stream['id']]
    return mock.Mock(stdout=json.dumps(choices))


with mock.patch.object(module.subprocess, 'run', side_effect=command), \
     mock.patch.object(module.subprocess, 'Popen') as launch:
    app.show_entry_page(project, stream)
    drain(lambda: not app.entry_loading)
    assert app.stack.get_visible_child_name() == 'entries'
    assert app.entry_list.get_first_child().entry_id is None
    assert app.entry_list.get_first_child().get_next_sibling().entry_id == entry['id']
    app.window.present()  # Private X11 only; never a live desktop window.
    drain(lambda: app.window.get_mapped())
    for _ in range(25):
        drain()
        time.sleep(.01)
    paintable = Gtk.WidgetPaintable.new(app.window)
    snapshot = Gtk.Snapshot()
    paintable.snapshot(snapshot, 760, 570)
    node = snapshot.to_node()
    assert node is not None
    texture = app.window.get_renderer().render_texture(node, None)
    texture.save_to_png('/tmp/work/entry-picker.png')
    # Search and actual native selection; chooser reads never launch/mutate.
    app.entry_search.set_text('Journey')
    app.filter_entry_rows()
    assert app.entry_list.get_selected_row().entry_id == entry['id']
    assert app.on_key_pressed(None, module.Gdk.KEY_Escape, 0, module.Gdk.ModifierType(0))
    launch.assert_not_called()
    backend.prepare_stream_worktree.assert_not_called()
    # Explicit link launches precisely the selected scope through authoring.
    app.show_entry_page(project, stream)
    drain(lambda: not app.entry_loading)
    app.entry_search.set_text('Journey')
    app.filter_entry_rows()
    app.open_entry_choice()
    app.open_entry_choice()  # Double activation must not spawn twice.
    drain(lambda: not app.entry_launching)
    launch.assert_called_once_with(['arcane-authoring', '--project', project['id'], '--stream', stream['id'],
                                   '--from-picker', '--bind-page', entry['id']], start_new_session=True)
    backend.enter_stream.assert_called_once_with(project, stream, app.session, False)
    launch.reset_mock()
    # A linked stream exposes only its existing entry, never a replacement action.
    choices['linked'] = entry['id']
    app.show_entry_page(project, stream)
    drain(lambda: not app.entry_loading)
    row = app.entry_list.get_first_child()
    assert row.entry_id == entry['id'] and row.get_next_sibling() is None
    app.cancel_entry_page()
    # Explicit new draft is a separate action, not same-title adoption.
    choices['linked'] = None
    app.show_entry_page(project, stream)
    drain(lambda: not app.entry_loading)
    app.open_entry_choice()
    drain(lambda: not app.entry_launching)
    launch.assert_called_once_with(['arcane-authoring', '--project', project['id'], '--stream', stream['id'],
                                   '--from-picker', '--create-entry'], start_new_session=True)
    # SIGWINCH is accepted by GLib, and the request retains its explicit scope.
    request = backend.RUNTIME_ROOT / 'entry-request.json'
    request.write_text(json.dumps({'projectId': project['id'], 'streamId': stream['id']}))
    with mock.patch.object(app, 'show_window', side_effect=lambda after_place=None: after_place()):
        source = GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGWINCH, app.show_entry_request)
        os.kill(os.getpid(), signal.SIGWINCH)
        drain(lambda: not request.exists() and not app.entry_loading)
        GLib.source_remove(source)
    assert app.entry_target == (project, stream)
    assert app.stack.get_visible_child_name() == 'entries'
    app.cancel_entry_page()
    # A failed catalog read is visible and cannot become a blank/create action.
    with mock.patch.object(module.subprocess, 'run', side_effect=RuntimeError('catalog unavailable')):
        app.show_entry_page(project, stream)
        drain(lambda: not app.entry_loading)
        assert 'catalog unavailable' in app.entry_error.get_text()
        assert app.entry_list.get_first_child() is None
        assert not app.entry_open_button.get_sensitive()
    app.cancel_entry_page()
    # Cancellation while a read is in flight cannot repopulate an abandoned page.
    import threading
    started, release = threading.Event(), threading.Event()
    def blocked(argv, **kwargs):
        started.set()
        release.wait(4)
        return command(argv, **kwargs)
    with mock.patch.object(module.subprocess, 'run', side_effect=blocked):
        app.show_entry_page(project, stream)
        assert started.wait(2)
        app.cancel_entry_page()
        release.set()
        drain()
        assert app.entry_target is None
        assert app.stack.get_visible_child_name() == 'list'

app.window.close()
app.quit()
print('Native entry chooser: search, cancel, explicit link/create, linked preservation, double activation, scoped signal, errors and stale-read cancellation pass')
