"""HX Edit opening on its screen at once (the owner, 2026-12-12, after Floor run s88). HX Edit's prefs keep a window
place before a device is there and one per device; it opened at the first, on the built-in display, and moved to the
Floor's ~5 s later. With the Floor on USB the launcher copies the Floor's place into the first before HX Edit starts."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))

import hx_window_place_macos as place  # noqa: E402

DISPLAYS = [(0, 0, 1728, 1117), (1728, 0, 1920, 1080)]


def prefs():
    return {'WindowPosX': 694, 'StereoIRImport': 0, 'UIWidth': 1034, 'Session Server': 'line6.com',
            'ShowLibrarian': True, 'SortFavoritesBy': 0, 'UIHeight': 656,
            '0x00210001': {'WindowPosY': 3, 'WindowPosX': 1728, 'LastFileDir': '/x', 'ShowLibrarian': True,
                           'UIWidth': 1920, 'UIHeight': 985},
            'ShowBlockLabels': True, 'WindowPosY': 90}


class TheRules(unittest.TestCase):
    def test_the_device_places_are_the_entries_with_all_four(self):
        self.assertEqual(place.device_places(prefs()), {'0x00210001': (1728, 3, 1920, 985)})
        self.assertEqual(place.device_places({'a': {'WindowPosX': 1}, 'b': 3, 'c': {'WindowPosX': 'x', 'WindowPosY': 1,
                                                                                    'UIWidth': 2, 'UIHeight': 3}}), {})

    def test_one_device_place_on_a_display_becomes_the_opening_place(self):
        changed, why = place.opening_prefs(prefs(), DISPLAYS)
        self.assertEqual(why, 'placed')
        self.assertEqual([changed[key] for key in place.KEYS], [1728, 3, 1920, 985])
        self.assertEqual(list(changed), list(prefs()))                    # (every key kept, in its order)
        self.assertEqual(changed['0x00210001'], prefs()['0x00210001'])
        self.assertEqual(changed['Session Server'], 'line6.com')

    def test_what_is_left_alone(self):
        self.assertEqual(place.opening_prefs({'WindowPosX': 1}, DISPLAYS), (None, 'no-device-place'))
        two = prefs()
        two['0x00210002'] = dict(two['0x00210001'])
        self.assertEqual(place.opening_prefs(two, DISPLAYS), (None, 'several'))
        self.assertEqual(place.opening_prefs(prefs(), [(0, 0, 1728, 1117)]), (None, 'off-screen'))   # (the DELL away)
        same = prefs()
        same.update(WindowPosX=1728, WindowPosY=3, UIWidth=1920, UIHeight=985)
        self.assertEqual(place.opening_prefs(same, DISPLAYS), (None, 'already'))
        self.assertEqual(place.opening_prefs([], DISPLAYS), (None, 'no-device-place'))

    @unittest.skipIf(os.name == 'nt', 'CoreGraphics')
    def test_the_displays_are_read_on_this_mac(self):
        displays = place.attached_displays()
        self.assertTrue(displays)
        self.assertTrue(all(len(display) == 4 and display[2] > 0 and display[3] > 0 for display in displays))


class TheFile(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name, 'HX Edit Unbound.prefs')
        self.path.write_text(json.dumps(prefs(), indent=2), encoding='utf-8')
        self.lines = []

    def tearDown(self):
        self.folder.cleanup()

    def run_place(self, floors=1, displays=DISPLAYS):
        return place.open_where_the_floor_was(self.lines.append, path=self.path, floors=lambda: floors,
                                              displays=lambda: displays)

    def test_with_the_floor_the_file_gets_the_floors_place(self):
        self.assertEqual(self.run_place(), 'placed')
        written = json.loads(self.path.read_text(encoding='utf-8'))
        self.assertEqual([written[key] for key in place.KEYS], [1728, 3, 1920, 985])
        self.assertEqual(written['0x00210001'], prefs()['0x00210001'])
        self.assertEqual(self.lines, [{'type': 'windowPlace', 'event': 'placed', 'place': [1728, 3, 1920, 985],
                                       'was': [694, 90, 1034, 656]}])
        self.assertEqual([name for name in os.listdir(self.folder.name)], ['HX Edit Unbound.prefs'])

    def test_nothing_is_written_without_the_floor_off_screen_or_when_the_file_is_broken(self):
        before = self.path.read_text(encoding='utf-8')
        self.assertEqual(self.run_place(floors=0), 'no-floor')
        self.assertEqual(self.run_place(displays=[(0, 0, 1728, 1117)]), 'off-screen')
        self.assertEqual(self.path.read_text(encoding='utf-8'), before)
        self.path.write_text('{not json', encoding='utf-8')
        self.assertEqual(self.run_place(), 'unreadable')
        self.assertEqual(self.path.read_text(encoding='utf-8'), '{not json')
        self.path.unlink()
        self.assertEqual(self.run_place(), 'no-prefs')
        self.assertEqual([line['event'] for line in self.lines], ['no-floor', 'off-screen', 'unreadable', 'no-prefs'])

    def test_a_failing_floor_count_or_display_read_writes_nothing(self):
        before = self.path.read_text(encoding='utf-8')
        self.assertEqual(place.open_where_the_floor_was(self.lines.append, path=self.path, floors=lambda: 1 / 0,
                                                        displays=lambda: DISPLAYS), 'failed')
        self.assertEqual(place.open_where_the_floor_was(self.lines.append, path=self.path, floors=lambda: 1,
                                                        displays=lambda: 1 / 0), 'failed')
        self.assertEqual(self.path.read_text(encoding='utf-8'), before)

    def test_the_default_file_is_the_copys_own(self):
        # (under the home folder, which main's tests/test_no_local_paths.py keeps out of the tests by name)
        self.assertTrue(place.PREFS.is_absolute())
        self.assertEqual(place.PREFS.parts[-5:], ('Library', 'Application Support', 'Line 6', 'HX Edit Unbound',
                                                  'HX Edit Unbound.prefs'))
        copy = (SRC / 'prepare_editor_macos.py').read_text(encoding='utf-8')
        self.assertIn("plist['CFBundleName'] = 'HX Edit Unbound'", copy)


class TheLauncher(unittest.TestCase):
    def test_it_places_the_window_just_before_hx_edit_starts(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        body = text[text.index('def run_editor('):]
        call = body.index('hx_window_place_macos.open_where_the_floor_was(launch_core.trace)')
        self.assertLess(call, body.index('process = subprocess.Popen([str(editor)]'))


if __name__ == '__main__':
    unittest.main()
