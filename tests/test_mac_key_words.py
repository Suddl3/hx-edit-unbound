"""Keys in tooltips, menus and hints: Ctrl as on Windows, Cmd on a Mac; a block dragged with Option held is copied there."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_focus_view import run_js  # noqa: E402


def words(key, window):
    return run_js(['pane_controls.js'], f'(() => {{ globalThis.window = {json.dumps(window)}; return [keyWords({json.dumps(key)})]; }})()')[0]


class KeyWords(unittest.TestCase):
    def test_windows_and_linux_keep_ctrl(self):
        for platform in ('Win32', 'Linux x86_64'):
            self.assertEqual(words('Redo (Ctrl+Shift+Z)', {'navigator': {'platform': platform}}), 'Redo (Ctrl+Shift+Z)')

    def test_a_mac_has_cmd(self):
        for window in ({'navigator': {'platform': 'MacIntel'}}, {'hxuMac': True, 'navigator': {'platform': 'Win32'}}):
            self.assertEqual(words('Redo (Ctrl+Shift+Z)', window), 'Redo (Cmd+Shift+Z)')
            self.assertEqual(words('Delete', window), 'Delete')
            self.assertEqual(words('', window), '')

    def test_the_pages_use_it(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("for (const id of ['save', 'undo', 'redo']) $(id).title = keyWords($(id).title);", page)
        self.assertIn('key: keyWords(entry.key)', page)
        self.assertIn("for (const id of ['undo', 'redo']) $(id).title = keyWords($(id).title);", (ROOT / 'focus_view.html').read_text(encoding='utf-8'))

    def test_option_copies_only_on_a_mac(self):
        line = next(x for x in (ROOT / 'workbench.html').read_text(encoding='utf-8').splitlines() if x.startswith('const copiesHeld'))
        ask = lambda window: run_js([], f'(() => {{ globalThis.window = {json.dumps(window)}; {line}\n return [{{ctrlKey: true}}, {{altKey: true}}, {{}}].map(copiesHeld).map(Boolean); }})()')
        self.assertEqual(ask({}), [True, False, False])
        self.assertEqual(ask({'hxuMac': True}), [True, True, False])


if __name__ == '__main__':
    unittest.main()
