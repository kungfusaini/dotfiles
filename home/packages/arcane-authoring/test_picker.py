"""Synthetic private-catalog and navigation regressions; no desktop required."""
import json
from pathlib import Path
import tempfile
import unittest
import uuid

import yaml

from picker import Navigation, load_navigation


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.home = str(uuid.uuid4())
        self.entry = str(uuid.uuid4())
        self.catalog = {'format': 'arcane-private-mdx/v1', 'private': True, 'pages': []}
        self.page(self.home, 'arcane-codex', 'Arcane Codex')
        self.page(self.entry, 'a-page', 'A <private> page')
        self.save()

    def page(self, key, slug, title):
        folder = self.root / 'pages' / key
        folder.mkdir(parents=True)
        data = {'format': 'arcane-private-page/v1', 'id': key, 'title': title, 'slug': slug, 'parentId': None}
        (folder / 'index.mdx').write_text('---\n' + yaml.safe_dump(data) + '---\nSecret body is not a label.\n')
        self.catalog['pages'].append({'id': key, 'directory': key})

    def save(self):
        (self.root / 'catalog.json').write_text(json.dumps(self.catalog))

    def snapshot(self):
        return {str(p.relative_to(self.root)): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}

    def test_current_website_projection_not_legacy_tree(self):
        rows = load_navigation(self.root)
        self.assertEqual([r[2] for r in rows if r[1] is None], ['Home', 'Spaces', 'Collections'])
        self.assertEqual([r[2] for r in rows if r[1] == 'spaces'], ['Matrix', 'Atelier', 'Fieldnotes'])
        self.assertEqual([r[2] for r in rows if r[1] == 'collections'], ['Library', 'Jukebox', 'Cinema'])
        self.assertNotIn(self.entry, [r[0] for r in rows])

    def test_optional_topics_links_deduplication_and_no_writes(self):
        self.catalog['streamEntries'] = {'scope-a': self.entry, 'scope-b': self.entry, 'scope-c': str(uuid.uuid4())}
        self.save()
        (self.root / 'topics.json').write_text(json.dumps({'format': 'arcane-topics/v1', 'topics': [{'id': 'x'}]}))
        before = self.snapshot()
        rows = load_navigation(self.root)
        self.assertEqual([r[2] for r in rows if r[1] is None], ['Home', 'Spaces', 'Collections', 'Topics', 'Stream pages'])
        self.assertEqual([r[2] for r in rows if r[1] == 'stream-pages'], ['A <private> page'])
        self.assertEqual(self.snapshot(), before)

    def test_empty_topics_omitted_and_empty_catalog(self):
        (self.root / 'topics.json').write_text('{"format":"arcane-topics/v1","topics":[]}')
        self.assertNotIn('Topics', [r[2] for r in load_navigation(self.root)])
        self.catalog['pages'] = []
        self.save()
        self.assertEqual(load_navigation(self.root), [])

    def test_corrupt_catalog_duplicate_identity_and_links_fail_closed(self):
        for update in ({'format': 'wrong'}, {'private': False}, {'streamEntries': []}, {'streamEntries': {'x': []}}, {'pages': self.catalog['pages'] * 2}):
            with self.subTest(update=update):
                original = dict(self.catalog)
                self.catalog.update(update)
                self.save()
                with self.assertRaises(ValueError):
                    load_navigation(self.root)
                self.catalog = original

    def test_symlink_page_and_catalog_rejected(self):
        page = self.root / 'pages' / self.entry / 'index.mdx'
        target = page.with_suffix('.saved')
        page.rename(target)
        page.symlink_to(target)
        with self.assertRaises(OSError):
            load_navigation(self.root)
        page.unlink()
        target.rename(page)
        catalog = self.root / 'catalog.json'
        catalog.rename(self.root / 'catalog.saved')
        catalog.symlink_to(self.root / 'catalog.saved')
        with self.assertRaises(OSError):
            load_navigation(self.root)

    def test_world_readable_root_rejected(self):
        self.root.chmod(0o755)
        with self.assertRaises(ValueError):
            load_navigation(self.root)


class NavigationTests(unittest.TestCase):
    def setUp(self):
        self.model = Navigation([('home', None, 'Home'), ('spaces', None, 'Spaces'), ('matrix', 'spaces', 'Matrix'), ('atelier', 'spaces', 'Atelier'), ('collections', None, 'Collections'), ('library', 'collections', 'Library')])

    def keys(self):
        return [r[0] for r in self.model.visible()]

    def test_wrap_and_edges(self):
        self.assertEqual(self.keys(), ['home', 'spaces', 'collections'])
        self.model.move(-1)
        self.assertEqual(self.model.selected, 'collections')
        self.model.move(1)
        self.assertEqual(self.model.selected, 'home')
        self.model.edge(True)
        self.assertEqual(self.model.selected, 'collections')
        self.model.edge()
        self.assertEqual(self.model.selected, 'home')

    def test_tab_toggle_parent_and_toggle_all(self):
        self.model.selected = 'spaces'
        self.model.toggle()
        self.assertIn('matrix', self.keys())
        self.model.selected = 'matrix'
        self.model.toggle()
        self.assertEqual(self.model.selected, 'spaces')
        self.assertNotIn('matrix', self.keys())
        self.model.toggle(all_rows=True)
        self.assertEqual(len(self.keys()), 6)
        self.model.toggle(all_rows=True)
        self.assertEqual(len(self.keys()), 3)

    def test_search_retains_parents_and_reveals_parent_matches(self):
        self.model.query = 'MATRIX'
        self.assertEqual(self.keys(), ['spaces', 'matrix'])
        self.model.query = 'Spaces'
        self.assertEqual(self.keys(), ['spaces', 'matrix', 'atelier'])
        self.model.toggle(all_rows=True)
        self.assertEqual(self.model.query, '')
        self.model.query = 'unmatched'
        self.assertEqual(self.keys(), [])
        self.model.move(1)
        self.model.edge()
        self.assertIsNone(self.model.selected)

    def test_empty_model_safe(self):
        model = Navigation()
        model.move(1)
        model.toggle()
        model.toggle(all_rows=True)
        model.edge()
        self.assertEqual(model.visible(), [])


if __name__ == '__main__':
    unittest.main()
