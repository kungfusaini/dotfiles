"""Read-only Codex sidebar picker. Enter intentionally has no action."""
import json
from pathlib import Path
import sys

from entries import metadata, read_regular, safe_directory

CONTENT = Path.home() / 'matrix/data/arcane-codex-notion/mdx-authoring'
APP_ID = 'dev.project_object.CodexPicker'


def load_navigation(root):
    """Mirror buildPreviewNavigation's private website sidebar, without URLs.

    Source contract: workspace/src/lib/discovery/previewNavigation.ts. This is
    its native desktop projection, not the legacy saved-page hierarchy. Only
    page identities/titles and topic presence are read; nothing is registered.
    """
    root = safe_directory(root)
    catalog = json.loads(read_regular(root / 'catalog.json'))
    if catalog.get('format') != 'arcane-private-mdx/v1' or catalog.get('private') is not True:
        raise ValueError('Unsupported private catalog')
    pages = {}
    for entry in catalog['pages']:
        page, _ = metadata(root, entry)
        if page['id'] in pages:
            raise ValueError('Duplicate page identity')
        pages[page['id']] = page
    home = next((p for p in pages.values() if p.get('parentId') is None and p['slug'].lower() == 'arcane-codex'), None)
    if home is None:
        return []
    rows = [
        ('home', None, 'Home'),
        ('spaces', None, 'Spaces'),
        ('matrix', 'spaces', 'Matrix'),
        ('art-and-culture', 'spaces', 'Atelier'),
        ('fieldnotes', 'spaces', 'Fieldnotes'),
        ('collections', None, 'Collections'),
        ('library', 'collections', 'Library'),
        ('jukebox', 'collections', 'Jukebox'),
        ('cinema', 'collections', 'Cinema'),
    ]
    topics_file = root / 'topics.json'
    if topics_file.exists():
        topics = json.loads(read_regular(topics_file))
        if topics.get('format') != 'arcane-topics/v1' or not isinstance(topics.get('topics'), list):
            raise ValueError('Invalid topic registry')
        if topics['topics']:
            rows.append(('topics', None, 'Topics'))
    links = catalog.get('streamEntries', {})
    if not isinstance(links, dict) or any(not isinstance(value, str) for value in links.values()):
        raise ValueError('Invalid stream associations')
    if links:
        rows.append(('stream-pages', None, 'Stream pages'))
        for page_id in dict.fromkeys(links.values()):
            if page_id in pages:
                rows.append(('stream-page:' + page_id, 'stream-pages', pages[page_id]['title']))
    return rows


class Navigation:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.expanded = set()
        self.query = ''
        self.selected = self.rows[0][0] if self.rows else None
        self.pending_g = False

    def visible(self):
        query = self.query.strip().casefold()
        matches = {key for key, _, title in self.rows if query in title.casefold()}
        parents = {key: parent for key, parent, _ in self.rows}
        for key in list(matches):
            while parents[key] is not None:
                key = parents[key]
                matches.add(key)
        visible = []
        for row in self.rows:
            key, parent, _ = row
            if query:
                if key in matches or (parent and query in next(r[2] for r in self.rows if r[0] == parent).casefold()):
                    visible.append(row)
            elif parent is None or parent in self.expanded:
                visible.append(row)
        return visible

    def move(self, delta):
        keys = [row[0] for row in self.visible()]
        if keys:
            index = keys.index(self.selected) if self.selected in keys else 0
            self.selected = keys[(index + delta) % len(keys)]

    def edge(self, last=False):
        rows = self.visible()
        self.selected = rows[-1 if last else 0][0] if rows else None

    def toggle(self, all_rows=False):
        parents = {parent for _, parent, _ in self.rows if parent}
        if all_rows:
            self.expanded = set() if self.expanded & parents else parents
            self.query = ''
        else:
            row = next((row for row in self.rows if row[0] == self.selected), None)
            if row is None:
                return
            key = row[0] if row[0] in parents else row[1]
            if key is None:
                return
            if key in self.expanded:
                self.expanded.remove(key)
                self.selected = key
            else:
                self.expanded.add(key)


CSS = """
window { background: transparent; }
.picker-shell { background: #11131a; color: #eef1f8; border-radius: 18px;
  border: 1px solid rgba(255,255,255,0.10); }
.title { font-size: 22px; font-weight: 750; margin: 24px 28px 14px; }
.search { margin: 0 24px 14px; min-height: 46px; border-radius: 12px; font-size: 15px; }
.entry-list { background: transparent; margin: 0 18px 18px; }
.entry-row { border-radius: 8px; margin: 1px 0; padding: 0; background: transparent; }
.entry-row:selected { background: #262b3a; }
.entry-row:hover { background: rgba(255,255,255,0.045); }
.row-content { min-height: 34px; padding: 0 10px; }
.entry-name { color: #eef1f8; font-size: 12px; font-weight: 650; }
.child .entry-name { font-weight: 540; }
.arrow { color: #8990a3; font-size: 12px; min-width: 16px; }
.message { color: #8d93a5; padding: 24px; }
"""


def application_class():
    # Keep the private-data projection/model independently testable without GTK.
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gdk, Gio, GLib, Gtk

    class Picker(Gtk.Application):
        def __init__(self, root=CONTENT):
            super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.FLAGS_NONE)
            self.root = root
            self.window = None
            self.model = Navigation()
            self.search_mode = False
            self.error = None
            self.rendered = None

        def do_activate(self):
            if self.window is None:
                self.build_window()
            self.model = Navigation()
            self.error = None
            try:
                self.model = Navigation(load_navigation(self.root))
            except Exception:
                # Do not expose private prose, paths or parser errors in the UI/log.
                self.error = 'Codex entries unavailable'
            self.search.set_text('')
            self.render()
            self.normal_mode()
            self.window.present()

        def build_window(self):
            Gtk.Settings.get_default().set_property('gtk-application-prefer-dark-theme', True)
            provider = Gtk.CssProvider()
            provider.load_from_data(CSS.encode())
            Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
            self.window = Gtk.ApplicationWindow(application=self, title='Codex')
            self.window.set_default_size(760, 570)
            self.window.set_decorated(False)
            shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            shell.add_css_class('picker-shell')
            shell.append(Gtk.Label(label='Codex', xalign=0, css_classes=['title']))
            self.search = Gtk.SearchEntry(placeholder_text='Search entries', css_classes=['search'])
            self.search.connect('search-changed', self.on_search)
            focus = Gtk.EventControllerFocus()
            focus.connect('enter', lambda *_: self.set_search_mode())
            self.search.add_controller(focus)
            shell.append(self.search)
            self.scroll = Gtk.ScrolledWindow(vexpand=True, hscrollbar_policy=Gtk.PolicyType.NEVER)
            self.listbox = Gtk.ListBox(css_classes=['entry-list'])
            self.listbox.set_activate_on_single_click(False)
            # No row-activated handler: even double-click/Enter cannot open anything.
            self.listbox.connect('row-selected', self.on_selected)
            self.scroll.set_child(self.listbox)
            shell.append(self.scroll)
            self.window.set_child(shell)
            keys = Gtk.EventControllerKey()
            keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
            keys.connect('key-pressed', self.on_key)
            self.window.add_controller(keys)

        def set_search_mode(self):
            self.search_mode = True
            self.model.pending_g = False

        def normal_mode(self):
            self.search_mode = False
            self.model.pending_g = False
            self.listbox.grab_focus()

        def on_search(self, _entry):
            self.model.query = self.search.get_text()
            self.render()

        def on_selected(self, _listbox, row):
            if row is not None:
                self.model.selected = row.entry_id

        def remove_tooltips(self, widget):
            # SearchEntry's built-in clear button otherwise supplies a tooltip.
            widget.set_has_tooltip(False)
            child = widget.get_first_child()
            while child:
                self.remove_tooltips(child)
                child = child.get_next_sibling()

        def render(self):
            rows = self.model.visible()
            signature = (tuple(rows), frozenset(self.model.expanded), bool(self.model.query), self.error)
            if signature == self.rendered:
                for index, (key, _, _) in enumerate(rows):
                    if key == self.model.selected:
                        self.listbox.select_row(self.listbox.get_row_at_index(index))
                        GLib.idle_add(self.reveal_selected)
                        break
                return
            self.rendered = signature
            child = self.listbox.get_first_child()
            while child:
                self.listbox.remove(child)
                child = self.listbox.get_first_child()
            selected = None
            parents = {parent for _, parent, _ in self.model.rows if parent}
            for key, parent, title in rows:
                row = Gtk.ListBoxRow(css_classes=['entry-row'] + (['child'] if parent else []))
                row.entry_id = key
                content = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12, css_classes=['row-content'])
                content.set_margin_start(28 if parent else 0)
                arrow = ('▾' if key in self.model.expanded or self.model.query else '▸') if key in parents else ''
                content.append(Gtk.Label(label=arrow, css_classes=['arrow']))
                content.append(Gtk.Label(label=title, xalign=0, ellipsize=3, hexpand=True, css_classes=['entry-name']))
                row.set_child(content)
                self.listbox.append(row)
                if key == self.model.selected:
                    selected = row
            if rows:
                self.listbox.select_row(selected or self.listbox.get_row_at_index(0))
                GLib.idle_add(self.reveal_selected)
            else:
                row = Gtk.ListBoxRow(selectable=False, activatable=False)
                row.set_child(Gtk.Label(label=self.error or ('No matching entries' if self.model.query else 'No entries'), css_classes=['message']))
                self.listbox.append(row)
            self.remove_tooltips(self.window)

        def reveal_selected(self):
            row = self.listbox.get_selected_row()
            if row:
                computed, bounds = row.compute_bounds(self.listbox)
                if computed:
                    self.scroll.get_vadjustment().clamp_page(bounds.get_y(), bounds.get_y() + bounds.get_height())
            return GLib.SOURCE_REMOVE

        def on_key(self, _controller, key, _code, state):
            control = bool(state & Gdk.ModifierType.CONTROL_MASK)
            shift = bool(state & Gdk.ModifierType.SHIFT_MASK)
            if key in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                return True
            if key == Gdk.KEY_Escape:
                if self.search_mode:
                    self.search.set_text('')
                    self.model.query = ''
                    self.render()
                    self.normal_mode()
                else:
                    self.window.close()
                return True
            if self.search_mode:
                if key == Gdk.KEY_Down or (control and key == Gdk.KEY_j):
                    self.model.move(1)
                elif key == Gdk.KEY_Up or (control and key == Gdk.KEY_k):
                    self.model.move(-1)
                else:
                    return False
            elif key in (Gdk.KEY_j, Gdk.KEY_Down):
                self.model.pending_g = False
                self.model.move(1)
            elif key in (Gdk.KEY_k, Gdk.KEY_Up):
                self.model.pending_g = False
                self.model.move(-1)
            elif key in (Gdk.KEY_slash, Gdk.KEY_KP_Divide):
                self.set_search_mode()
                self.search.grab_focus()
                return True
            elif key in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
                self.model.toggle(all_rows=shift or key == Gdk.KEY_ISO_Left_Tab)
                if not self.model.query:
                    self.search.set_text('')
            elif key == Gdk.KEY_g:
                if self.model.pending_g:
                    self.model.edge()
                self.model.pending_g = not self.model.pending_g
            elif key == Gdk.KEY_G:
                self.model.pending_g = False
                self.model.edge(last=True)
            else:
                # No other project-picker actions exist in this picker.
                return False
            self.render()
            return True

    return Picker


def main():
    return application_class()().run([sys.argv[0]])


if __name__ == '__main__':
    raise SystemExit(main())
