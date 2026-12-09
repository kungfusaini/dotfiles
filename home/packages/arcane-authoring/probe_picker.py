"""Run only inside private-x11-run; synthetic GTK navigation/activation probe.

Usage: PACKAGED_LIB=/nix/store/.../lib/arcane-authoring python probe_picker.py
Use the package's Python and GI_TYPELIB_PATH from its codex-picker wrapper.
"""
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, os.environ['PACKAGED_LIB'])
from picker import application_class
from test_picker import CatalogTests

import gi
gi.require_version('Gtk', '4.0')
gi.require_version('Gdk', '4.0')
gi.require_version('Gsk', '4.0')
from gi.repository import Gdk, Gio, GLib, Gsk, Gtk


def drain():
    until = time.monotonic() + 0.35
    while time.monotonic() < until:
        while GLib.MainContext.default().pending():
            GLib.MainContext.default().iteration(False)
        time.sleep(0.005)


def widgets(widget):
    yield widget
    child = widget.get_first_child()
    while child:
        yield from widgets(child)
        child = child.get_next_sibling()


fixture = CatalogTests()
fixture.setUp()
try:
    fixture.catalog['streamEntries'] = {'test': fixture.entry}
    fixture.save()
    before = fixture.snapshot()
    app = application_class()(fixture.root)
    app.set_flags(Gio.ApplicationFlags.NON_UNIQUE)
    app.register(None)
    app.activate()
    drain()
    assert app.window.get_visible()
    assert not app.search_mode, 'initial focus must be normal mode'
    assert [r[2] for r in app.model.visible()] == ['Home', 'Spaces', 'Collections', 'Stream pages']

    def key(value, modifiers=Gdk.ModifierType(0)):
        result = app.on_key(None, value, 0, modifiers)
        drain()
        return result

    def inert():
        selected = app.model.selected
        expanded = set(app.model.expanded)
        query = app.model.query
        for value in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            assert key(value)
            assert app.window.get_visible()
            assert (app.model.selected, app.model.expanded, app.model.query) == (selected, expanded, query)
        row = app.listbox.get_selected_row()
        row.emit('activate')
        drain()
        assert app.window.get_visible()
        assert app.model.selected == selected
        assert app.model.expanded == expanded

    inert()
    key(Gdk.KEY_j)
    assert app.model.selected == 'spaces'
    inert()  # Enter must not even expand a group.
    key(Gdk.KEY_Tab)
    assert 'spaces' in app.model.expanded
    key(Gdk.KEY_Down)
    assert app.model.selected == 'matrix'
    key(Gdk.KEY_k)
    assert app.model.selected == 'spaces'
    key(Gdk.KEY_Tab, Gdk.ModifierType.SHIFT_MASK)
    assert not app.model.expanded
    key(Gdk.KEY_ISO_Left_Tab, Gdk.ModifierType.SHIFT_MASK)
    assert len(app.model.expanded) == 3
    key(Gdk.KEY_G)
    assert app.model.selected == 'stream-page:' + fixture.entry
    inert()
    key(Gdk.KEY_g)
    key(Gdk.KEY_g)
    assert app.model.selected == 'home'
    key(Gdk.KEY_slash)
    assert app.search_mode
    app.search.set_text('Atelier')
    drain()
    assert [r[0] for r in app.model.visible()] == ['spaces', 'art-and-culture']
    key(Gdk.KEY_j, Gdk.ModifierType.CONTROL_MASK)
    assert app.model.selected == 'art-and-culture'
    inert()  # Also blocked while search has focus.
    key(Gdk.KEY_Escape)
    assert not app.search_mode and not app.model.query
    assert app.window.get_visible()
    assert all(not widget.get_has_tooltip() for widget in widgets(app.window)), 'No tooltips'
    assert fixture.snapshot() == before, 'Picker must not write private data'

    # Snapshot actual rendered GTK widgets without interacting with the desktop.
    paintable = Gtk.WidgetPaintable.new(app.window)
    snapshot = Gtk.Snapshot()
    paintable.snapshot(snapshot, 760, 570)
    node = snapshot.to_node()
    if node:
        texture = app.window.get_renderer().render_texture(node, None)
        texture.save_to_png('/tmp/work/codex-picker.png')

    # Long-list selection must remain visible and scroll back to the top.
    from picker import Navigation
    app.model = Navigation([('row-' + str(i), None, 'Synthetic entry ' + str(i)) for i in range(80)])
    app.render()
    drain()
    key(Gdk.KEY_G)
    assert app.scroll.get_vadjustment().get_value() > 0
    key(Gdk.KEY_g)
    key(Gdk.KEY_g)
    assert app.model.selected == 'row-0'
    assert app.scroll.get_vadjustment().get_value() <= 1  # one-pixel row margin

    # A second activation reloads the catalog, including errors, rather than
    # exposing stale rows or replacing damaged content with a new page.
    app.activate()
    drain()
    assert len(app.model.rows) == 11
    (fixture.root / 'catalog.json').write_text('broken')
    damaged = fixture.snapshot()
    app.activate()
    drain()
    assert not app.model.rows
    assert app.listbox.get_first_child().get_child().get_text() == 'Codex entries unavailable'
    key(Gdk.KEY_slash)
    app.search.set_text('test')
    drain()
    key(Gdk.KEY_Return)
    assert app.listbox.get_first_child().get_child().get_text() == 'Codex entries unavailable'
    assert fixture.snapshot() == damaged
    key(Gdk.KEY_Escape)
    key(Gdk.KEY_Escape)
    drain()
    assert not app.window.get_visible()
    print('PASS: installed GTK picker navigation, search, inert Enter/activation, no tooltips, no private writes, scrolling, reload/error states, Escape close')
finally:
    fixture.doCleanups()
