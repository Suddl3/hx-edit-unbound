"""Mac slice 9-6: Back up and Restore of the Floor's Unbound settings on the Mac, as the .pyw wires them
(floor_unbound_files.Files): the page's buttons, the Mac's own panels (pane_host_macos.m hx_choose), the file, the page's
answer. With the stand-in Floor of test_floor_unbound_change.py: no HX Edit, no device."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import floor_settings_macos  # noqa: E402
import workbench_macos  # noqa: E402
from test_floor_unbound_change import setup, with_table, word  # noqa: E402
from test_workbench_macos import FakeView  # noqa: E402


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'mine.json'
        self.posted, self.lines = [], []

    def make(self, changing=True, table=True):
        self.floor, changes = setup()
        self.mac = floor_settings_macos.FloorSettingsMac(trace=self.lines.append, load_settings=lambda: {})
        self.mac.reading = with_table(self.floor)
        if not table:
            self.mac.reading.table, self.mac.reading.table_state = None, 'none'
        self.mac.after_question()
        self.mac.changes = changes if changing else None
        self.view = FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)), self.view,
                                                  FakeView(), trace=self.lines.append, load_settings=dict,
                                                  save_setting=lambda *_: None, sleep=lambda _: None,
                                                  run_apart=lambda run: run())
        self.layouts.floor_settings = self.mac
        self.mac.attach_files(self.layouts.floor_settings_changed)
        self.layouts.menu('workbench')
        self.posted.clear()

    def chosen(self, kind, path=None):
        self.layouts.receive({'type': 'chosen', 'value': {'kind': kind, 'id': None, 'paths': [str(path or self.path)]}})

    def files(self):
        """The page's files part, as it was last drawn."""
        return [c[1]['floorSettings'] for c in self.view.calls if c[0] == 'show_options'][-1].get('files')


class TheFiles(Base):
    def test_the_buttons_ask_for_the_macs_panel_without_a_library(self):
        self.make()
        self.assertIsNone(self.layouts.library)
        for kind in ('settingsSave', 'settingsOpen'):
            self.layouts.workbench_action('choose', {'kind': kind, 'id': 'x'})
        self.assertEqual(self.posted, [('choose', {'kind': kind, 'id': None}) for kind in ('settingsSave', 'settingsOpen')])
        self.layouts.menu('classic')
        self.posted.clear()
        self.layouts.workbench_action('choose', {'kind': 'settingsSave'})
        self.assertEqual([p for p in self.posted if p[0] == 'choose'], [])

    def test_back_up_then_restore_only_after_the_pages_answer(self):
        self.make()
        self.assertEqual(self.mac.page()['files'], {'restore': True, 'notice': None})
        self.chosen('settingsSave')
        self.assertEqual((self.files()['notice']['state'], self.files()['notice']['file']), ('saved', 'mine.json'))
        saved = json.loads(self.path.read_text(encoding='utf-8'))
        saved['settings'] = {'0xCD': {'value': 0}}
        self.path.write_text(json.dumps(saved), encoding='utf-8')
        self.floor.calls.clear()
        self.chosen('settingsOpen')
        self.assertEqual((self.files()['notice']['state'], self.floor.calls), ('confirm', []))
        self.layouts.workbench_action('floorSettingsBack', {'do': 'restore', 'seq': self.files()['notice']['seq']})
        self.assertEqual((self.files()['notice']['state'], self.files()['notice']['changed']), ('done', 1))
        self.assertEqual(self.floor.values[58], word(paths=0))
        self.assertTrue(any(line.get('type') == 'floorUnbound' for line in self.lines))

    def test_the_put_back_questions_answer_still_goes_to_the_kept_copy(self):
        self.make()
        self.mac.keep = mock.Mock()
        self.layouts.workbench_action('floorSettingsBack', {'do': 'leave', 'at': 'x'})
        self.mac.keep.message.assert_called_once_with({'do': 'leave', 'at': 'x'})

    def test_without_changing_only_a_backup(self):
        self.make(changing=False)
        self.assertEqual(self.mac.page()['files'], {'restore': False, 'notice': None})
        self.assertNotIn('changing', self.mac.page())
        self.chosen('settingsSave')
        self.assertEqual(self.files()['notice']['state'], 'saved')
        self.chosen('settingsOpen')
        self.assertEqual((self.files()['notice']['state'], self.files()['notice']['why']), ('failed', 'off'))
        self.assertEqual(self.floor.calls, [])

    def test_a_build_that_lists_no_settings_has_no_files(self):
        self.make(table=False)
        self.assertIsNone(self.mac.files)
        self.assertNotIn('files', self.mac.page())
        self.layouts.workbench_action('choose', {'kind': 'settingsSave'})
        self.assertEqual(self.posted, [])
        self.chosen('settingsSave')
        self.assertFalse(self.path.exists())

    def test_a_path_the_check_refuses_writes_nothing(self):
        self.make()
        self.chosen('settingsSave', self.path.with_suffix('.txt'))
        self.chosen('settingsOpen')                                              # (not there)
        self.assertIsNone(self.mac.files.notice)


class TheParts(unittest.TestCase):
    def test_the_host_has_the_save_panel_and_the_open_panel(self):
        host = (SRC / 'pane_host_macos.m').read_text(encoding='utf-8')
        choose = host[host.index('void hx_choose('):]
        choose = choose[:choose.index('\n}\n')]
        for piece in ('[NSSavePanel savePanel]', '@"settingsSave"', '@"settingsOpen"', '"HX Unbound settings.json"', '@"json"',
                      '"Back up the Unbound settings"', '"Restore Unbound settings from a file"'):
            self.assertIn(piece, choose)

    def test_the_launcher_makes_the_files_after_the_changes(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertLess(text.index('floor_settings_now.attach('), text.index('floor_settings_now.attach_files('))


if __name__ == '__main__':
    unittest.main()
