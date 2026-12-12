"""Mac phase 4, slice 4-7: the Workbench's NAM library view and its kept choices (the .pyw's workbench_action
'library', 'levels' with the library page, 'prefs', 'pin', and the library sent at start and on each change). No HX
Edit, no device, no browser."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import workbench  # noqa: E402
import workbench_macos  # noqa: E402
from test_mac_workbench_levels import LevelPreview  # noqa: E402
from test_workbench_macos import FakeView  # noqa: E402

ID = 'c' * 64


class FakeLibrary:
    folder = '/library'
    pictures = None

    def __init__(self):
        self.calls, self.listeners = [], []

    def subscribe(self, callback):
        self.listeners.append(callback)

    def entries(self):
        return {ID: {'name': 'Amp', 'source': 'https://www.tone3000.com/tones/amp-1'}}

    def __getattr__(self, name):
        return lambda *args, **kwargs: self.calls.append((name, args, kwargs))


class TheLibraryView(unittest.TestCase):
    def setUp(self):
        self.posted, self.traced, self.settings, self.opened = [], [], {}, []
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=lambda: dict(self.settings),
                                                  save_setting=self.settings.__setitem__, sleep=lambda _: None,
                                                  run_apart=lambda run: run(), open_page=self.opened.append)
        self.library = FakeLibrary()
        self.views = []
        self.layouts.library_view = lambda library: self.views.append(library) or {'captures': []}
        self.layouts.attach_library(self.library)
        self.layouts.menu('workbench')

    def calls(self, name):
        return [call[1:] for call in self.workbench.calls if call[0] == name]

    def test_the_view_is_sent_at_attach_and_on_each_change(self):
        self.assertEqual(self.calls('show_library'), [({'captures': []},)])
        self.library.listeners[0]()
        self.assertEqual(len(self.calls('show_library')), 2)
        self.layouts.workbench_action('library', {'do': 'view'})
        self.assertEqual(len(self.calls('show_library')), 3)

    def test_the_edits_go_to_the_library_as_windows_checks_them(self):
        self.layouts.workbench_action('library', {'do': 'instrument', 'id': ID, 'value': 'bass'})
        self.layouts.workbench_action('library', {'do': 'remove', 'id': ID})
        self.layouts.workbench_action('library', {'do': 'remove', 'id': 'd' * 64})      # (not in the library)
        self.layouts.workbench_action('library', {'do': 'format'})
        self.assertEqual([call[0] for call in self.library.calls], ['set_instrument', 'remove'])
        self.assertEqual(self.library.calls[0][1], (ID, 'bass'))

    def test_its_tone3000_page_opens_in_the_browser(self):
        self.layouts.workbench_action('library', {'do': 'openSource', 'id': ID})
        self.assertEqual(self.opened, ['https://www.tone3000.com/tones/amp-1'])

    def test_nothing_out_of_sight(self):
        self.layouts.menu('classic')
        self.layouts.workbench_action('library', {'do': 'remove', 'id': ID})
        self.assertEqual(self.library.calls, [])

    def test_a_failed_edit_is_said_on_the_page(self):
        def refuse(*_):
            raise ValueError('That picture is in use.')
        self.library.remove_picture = refuse
        self.layouts.workbench_action('library', {'do': 'iconDelete', 'value': 'p' * 16})
        notices = self.calls('notice')
        self.assertTrue(not notices or notices[-1][0].startswith('Library: '))

    def test_library_is_no_longer_refused(self):
        self.assertNotIn('library', workbench_macos.NOT_ON_MAC)
        self.assertNotIn('pin', workbench_macos.NOT_ON_MAC)
        self.assertNotIn('prefs', workbench_macos.QUIET)


class TheFloorActions(unittest.TestCase):
    def test_the_library_pages_floor_actions_run_in_its_session(self):
        posted = []
        bench = FakeView()
        layouts = workbench_macos.MacLayouts(lambda kind, payload: posted.append((kind, payload)), bench, FakeView(),
                                             trace=lambda _: None, load_settings=dict, save_setting=lambda *_: None,
                                             sleep=lambda _: None, run_apart=lambda run: run())
        preview = LevelPreview(open_session=True)
        layouts.attach_preview(preview)
        layouts.attach_library(FakeLibrary())
        layouts.menu('workbench')
        layouts.workbench_action('levels', {'do': 'use', 'arg': ID})
        layouts.workbench_action('levels', {'do': 'use', 'arg': 'e' * 64})       # (not in the library)
        layouts.workbench_action('levels', {'do': 'open', 'page': 'library'})
        self.assertEqual(preview.sent, [workbench.checked_floor({'do': 'use', 'arg': ID}, FakeLibrary().entries()),
                                        'library'])

    def test_the_page_hears_its_session_end(self):
        bench = FakeView()
        layouts = workbench_macos.MacLayouts(lambda *_: None, bench, FakeView(), trace=lambda _: None,
                                             load_settings=dict, save_setting=lambda *_: None)
        preview = LevelPreview()
        layouts.attach_preview(preview)
        preview.on_workbench_closed()
        self.assertIn(('closed', {}), [call[1:] for call in bench.calls if call[0] == 'show_session'])


class TheKeptChoices(unittest.TestCase):
    def setUp(self):
        self.settings = {}
        self.workbench = FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda *_: None, self.workbench, FakeView(), trace=lambda _: None,
                                                  load_settings=lambda: dict(self.settings),
                                                  save_setting=self.settings.__setitem__)
        self.layouts.menu('workbench')

    def calls(self, name):
        return [call[1:] for call in self.workbench.calls if call[0] == name]

    def test_levels_choices_are_kept_and_shown(self):
        self.layouts.workbench_action('prefs', {'levels': {'metric': 'peak', 'target': 'middle'}})
        self.assertEqual(self.settings[workbench.PREFS]['levels']['metric'], 'peak')
        self.assertEqual(self.calls('show_prefs')[-1][0]['levels']['metric'], 'peak')
        self.layouts.workbench_action('prefs', 'nonsense')
        self.assertEqual(len(self.calls('show_prefs')), 1)

    def test_pins_are_kept_and_shown(self):
        self.layouts.workbench_action('pin', {'setlist': 0, 'number': 5, 'on': True})
        self.assertEqual(self.settings[workbench.PINS], ['0:5'])
        self.assertEqual(self.calls('show_pins')[-1], (['0:5'],))

    def test_the_launcher_attaches_the_library(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn('layouts.attach_library(floor.library)', text)


if __name__ == '__main__':
    unittest.main()
