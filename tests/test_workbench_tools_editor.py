"""Classic+'s Tools box starts with Editor: the chain and its Edit area back from any tool (Floor look and Levels in the
lower half, the library, TONE3000 and Floor settings in the full view), lit while nothing is over them. The tools
opened one way only before: back was the view's own "Back to the chain" or Esc."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_focus_view import run_js  # noqa: E402


def view(before, action='editor', name=None, layout='classicplus'):
    return run_js(['workbench_layout.js'], f'workbenchView({before}, {action!r}, {name!r}, {layout!r})'.replace('None', 'null'))


def lit(before, layout='classicplus'):
    return run_js(['workbench_layout.js'], f'workbenchRailOn({before}, "editor", {layout!r})')


class TheEditorButton(unittest.TestCase):
    def test_it_closes_whatever_is_over_the_chain_and_keeps_the_side_list(self):
        self.assertEqual(view("{drawer: 'presets', half: 'look', full: ''}"), {'drawer': 'presets', 'half': '', 'full': ''})
        self.assertEqual(view("{drawer: 'presets', half: 'level', full: 'library'}"), {'drawer': 'presets', 'half': '', 'full': ''})
        self.assertEqual(view("{drawer: 'captures', half: '', full: 'settings'}"), {'drawer': 'captures', 'half': '', 'full': ''})

    def test_it_is_lit_only_while_nothing_is_over_the_chain(self):
        self.assertTrue(lit("{drawer: 'presets', half: '', full: ''}"))
        self.assertFalse(lit("{drawer: 'presets', half: 'look', full: ''}"))
        self.assertFalse(lit("{drawer: 'presets', half: '', full: 'library'}"))

    def test_a_header_tile_still_goes_back_the_same_way(self):
        self.assertEqual(view("{drawer: 'presets', half: 'level', full: 'library'}", 'goto'),
                         {'drawer': 'presets', 'half': '', 'full': ''})


class ThePage(unittest.TestCase):
    def setUp(self):
        self.page = (ROOT / 'workbench.html').read_text(encoding='utf-8')

    def test_the_tools_box_starts_with_editor(self):
        at = self.page.index("const editor = button('editor', 'Editor', 'editor', '',")
        self.assertLess(at, self.page.index("editor.onclick = () => setView('editor');"))
        self.assertIn("const tools = [editor, button('tone', 'TONE3000',", self.page)
        self.assertIn("  editor: '<svg ", self.page)


if __name__ == '__main__':
    unittest.main()
