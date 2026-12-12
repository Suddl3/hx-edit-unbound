"""Mac slice 4-9: the Workbench's NAM library files (Import .nam files or a folder, a capture's picture, Export) and the
Floor slots' Clear, as Windows has them (docs/MAC-PLAN.md, "Slice 4-9, scope").

Windows' pane process answers the page's "choose" itself (focus_view.cs Choose) and sends "chosen" {kind, id, paths};
on the Mac the launcher posts "choose" to the script, pane_host_macos.m's hx_choose runs NSOpenPanel on HX Edit's main
thread, and the script's "chosen" comes back to MacLayouts.receive. A picture is made the 256 px PNG in the temp folder
here (Pillow), as focus_view.cs makes it; then workbench.checked_chosen and the .pyw's three actions."""

from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import workbench  # noqa: E402
import workbench_macos  # noqa: E402
from test_workbench_macos import FakeView  # noqa: E402

PANE_JS = (SRC / 'pane_macos.js').read_text(encoding='utf-8')
HOST = (SRC / 'pane_host_macos.m').read_text(encoding='utf-8')


class FakeLibrary:
    def __init__(self):
        self.calls = []
        self.folder = '/library'

    def entries(self):
        return {'cap1': {'name': 'One'}}

    def add_picture(self, data):
        self.calls.append(('add_picture', data))
        return 'pic1'

    def set_icon(self, identity, icon):
        self.calls.append(('set_icon', identity, icon))

    def export(self, identity, directory):
        self.calls.append(('export', identity, Path(directory)))
        return Path(directory) / 'One.nam'


class Base(unittest.TestCase):
    def setUp(self):
        self.posted, self.traced = [], []
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=dict, save_setting=lambda *_: None,
                                                  sleep=lambda _: None, run_apart=lambda run: run())
        self.layouts.library = FakeLibrary()
        self.layouts.menu('workbench')
        self.posted.clear()

    def notices(self):
        return [call[1] for call in self.workbench.calls if call[0] == 'notice']


class TheChoice(Base):
    def test_each_kind_asks_the_script_for_the_macs_own_panel(self):
        for value in ({'kind': 'nam'}, {'kind': 'namFolder'}, {'kind': 'picture', 'id': 'cap1'},
                      {'kind': 'export', 'id': 'cap1'}):
            self.layouts.workbench_action('choose', value)
        self.assertEqual(self.posted, [('choose', {'kind': 'nam', 'id': None}), ('choose', {'kind': 'namFolder', 'id': None}),
                                       ('choose', {'kind': 'picture', 'id': 'cap1'}), ('choose', {'kind': 'export', 'id': 'cap1'})])
        self.assertEqual(self.notices(), [])                                  # (no "not on the Mac yet")
        self.assertNotIn('choose', workbench_macos.NOT_ON_MAC)

    def test_a_choice_the_page_could_not_make_asks_nothing(self):
        for value in ({'kind': 'other'}, {'kind': 'picture', 'id': 'nope'}, {'kind': 'export'}, {'kind': 'picture'},
                      'nam', None, {'kind': 'export', 'id': 7}):
            self.layouts.workbench_action('choose', value)
        self.assertEqual(self.posted, [])

    def test_not_while_the_workbench_is_away(self):
        self.layouts.menu('classic')
        self.posted.clear()
        self.layouts.workbench_action('choose', {'kind': 'nam'})
        self.assertEqual([p for p in self.posted if p[0] == 'choose'], [])

    def test_the_page_cannot_say_what_was_chosen(self):
        # (only the script's panel names paths; the page's own "chosen" is left quietly, as before)
        with mock.patch.object(workbench, 'import_files') as imported:
            self.layouts.workbench_action('chosen', {'kind': 'nam', 'paths': ['/x.nam']})
        imported.assert_not_called()
        self.assertIn('chosen', workbench_macos.QUIET)


class WhatWasChosen(Base):
    def chosen(self, value):
        return self.layouts.receive({'type': 'chosen', 'value': value})

    def test_nam_files_are_imported_and_said(self):
        with tempfile.TemporaryDirectory() as folder:
            nam = Path(folder) / 'a.nam'
            nam.write_text('{}')
            with mock.patch.object(workbench, 'import_files', return_value={'added': 1, 'same': 0, 'bad': [], 'more': False}) as imported:
                self.assertTrue(self.chosen({'kind': 'nam', 'id': None, 'paths': [str(nam)]}))
        imported.assert_called_once_with(self.layouts.library, [nam])
        from tone_preview import import_summary
        self.assertEqual(self.notices(), [import_summary({'added': 1, 'same': 0, 'bad': [], 'more': False})])

    def test_a_folder_is_imported_whole(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.object(workbench, 'import_files', return_value={'added': 0, 'same': 2, 'bad': [], 'more': False}) as imported:
                self.chosen({'kind': 'namFolder', 'id': None, 'paths': [folder]})
        imported.assert_called_once_with(self.layouts.library, [Path(folder)])

    def test_a_picture_becomes_the_256_px_png_and_the_captures_icon(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'photo.jpg'
            Image.new('RGB', (1000, 500), (200, 30, 30)).save(source)
            made = []
            real = workbench.checked_chosen

            def checked(value, entries, temp):
                made.extend(value['paths'])
                return real(value, entries, temp)
            with mock.patch.object(workbench, 'checked_chosen', side_effect=checked):
                self.chosen({'kind': 'picture', 'id': 'cap1', 'paths': [str(source)]})
            self.assertTrue(source.is_file())                                 # (the player's own file is kept)
        calls = self.layouts.library.calls
        self.assertEqual([c[0] for c in calls], ['add_picture', 'set_icon'])
        self.assertEqual(calls[1], ('set_icon', 'cap1', 'pic1'))
        import io
        with Image.open(io.BytesIO(calls[0][1])) as image:
            self.assertEqual((image.format, image.size), ('PNG', (256, 128)))
        made = Path(made[0])
        self.assertEqual(made.parent.resolve(), Path(tempfile.gettempdir()).resolve())
        self.assertTrue(made.name.startswith('workbench-picture-') and made.suffix == '.png')
        self.assertFalse(made.exists())                                       # (removed once kept, as on Windows)

    def test_a_small_picture_keeps_its_size(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'icon.png'
            Image.new('RGBA', (100, 80)).save(source)
            self.chosen({'kind': 'picture', 'id': 'cap1', 'paths': [str(source)]})
        import io
        with Image.open(io.BytesIO(self.layouts.library.calls[0][1])) as image:
            self.assertEqual(image.size, (100, 80))

    def test_a_file_that_is_no_picture_is_said(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / 'not.png'
            source.write_text('text')
            self.chosen({'kind': 'picture', 'id': 'cap1', 'paths': [str(source)]})
        self.assertEqual(self.layouts.library.calls, [])
        self.assertEqual(len(self.notices()), 1)
        self.assertTrue(self.notices()[0].startswith('That file could not be read: '))   # (focus_view.cs's words)

    def test_an_export_goes_to_the_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            self.chosen({'kind': 'export', 'id': 'cap1', 'paths': [folder]})
            self.assertEqual(self.layouts.library.calls, [('export', 'cap1', Path(folder))])
            self.assertEqual(self.notices(), [f'Exported to {Path(folder) / "One.nam"}'])

    def test_what_checked_chosen_refuses_does_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            for value in ({'kind': 'export', 'id': 'nope', 'paths': [folder]}, {'kind': 'nam', 'paths': ['/none.nam']},
                          {'kind': 'export', 'id': 'cap1', 'paths': []}, {'kind': 'bad', 'paths': [folder]}, None):
                with mock.patch.object(workbench, 'import_files') as imported:
                    self.assertTrue(self.chosen(value))
                imported.assert_not_called()
        self.assertEqual(self.layouts.library.calls, [])
        self.assertEqual(self.notices(), [])

    def test_a_failure_is_said_as_windows_says_it(self):
        with tempfile.TemporaryDirectory() as folder:
            with mock.patch.object(self.layouts.library, 'export', side_effect=OSError('disk full')):
                self.chosen({'kind': 'export', 'id': 'cap1', 'paths': [folder]})
        self.assertEqual(self.notices(), ['Library: disk full'])

    def test_the_panels_error_is_said(self):
        self.layouts.receive({'type': 'chosen', 'error': 'That file could not be read: no access'})
        self.assertEqual(self.notices(), ['That file could not be read: no access'])

    def test_no_library_nothing(self):
        self.layouts.library = None
        with mock.patch.object(workbench, 'import_files') as imported:
            self.assertTrue(self.chosen({'kind': 'nam', 'paths': ['/a.nam']}))
        imported.assert_not_called()


class TheClear(Base):
    def test_clear_is_checked_and_goes_to_the_page_script(self):
        self.layouts.workbench_action('clear', {'slots': [5]})
        self.assertEqual(self.posted, [('focusCommand', {'action': 'clear', 'value': {'slots': [5]}})])   # (FakeView's check)
        self.assertNotIn('clear', workbench_macos.NOT_ON_MAC)
        self.assertEqual(self.notices(), [])

    def test_a_refused_clear_posts_nothing(self):
        self.layouts.workbench_action('clear', 'bad')
        self.assertEqual(self.posted, [])

    def test_not_while_the_workbench_is_away(self):
        self.layouts.menu('classic')
        self.posted.clear()
        self.layouts.workbench_action('clear', {'slots': [5]})
        self.assertEqual([p for p in self.posted if p[0] == 'focusCommand'], [])

    def test_the_rest_stays_not_on_the_mac(self):
        self.assertEqual(workbench_macos.NOT_ON_MAC, {'tool', 'menuBar'})   # (save, export: slice 4-10)


class ThePanel(unittest.TestCase):
    def test_the_script_runs_hx_choose_on_the_main_thread(self):
        self.assertIn("new NativeFunction(library.getExportByName('hx_choose'), 'void', ['pointer', 'pointer'])", PANE_JS)
        listen = PANE_JS[PANE_JS.index('function listenChoose('):]
        self.assertIn("recv('choose'", listen)
        self.assertIn('onMain(() => choose(Memory.allocUtf8String(JSON.stringify(', listen)
        self.assertIn('\n  listenChoose();\n', PANE_JS[PANE_JS.index('  listenPanes();\n'):])   # (called at install)
        events = PANE_JS[PANE_JS.index('const chooseEvents'):]
        self.assertIn("send({type: 'chosen'", events)

    def test_the_host_has_the_panels_windows_has(self):
        choose = HOST[HOST.index('void hx_choose('):]
        choose = choose[:choose.index('\n}\n')]
        for piece in ('NSOpenPanel', 'beginSheetModalForWindow', '@"nam"', '@"namFolder"', '@"export"', '@"picture"',
                      'allowsMultipleSelection = [kind isEqual:@"nam"]', 'canChooseDirectories',
                      '"Import NAM files"', '"Export the capture to this folder"',
                      '"Import every .nam file in this folder and its subfolders"', '"Choose a picture"',
                      '@"png", @"jpg", @"jpeg", @"webp", @"gif", @"bmp"'):
            self.assertIn(piece, choose)


if __name__ == '__main__':
    unittest.main()
