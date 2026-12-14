"""Mac slice 4-11: Floor look's Art packs "Show gear as" on the Mac (docs/MAC-PLAN.md, "Slice 4-11, scope").

On Windows the choice is one settings write (nam_catalog.save_gear_choice: showGearAs, realNames, realGearArt) and
everything that shows names or pictures reads the settings at its next start: the launcher renames the copy's models
(model_names, rename_stock_models), the panes take the real-gear folder (focus_view.art_folders), the Floor's send
follows gear_choice. The Mac launcher already does the first and the panes the second; what was missing is the asking:
MacLayouts answered "use" and the menu's "Real gear names" with "not on the Mac yet" and told the page realNames False."""

from pathlib import Path
import json
import os
import sys
import tempfile
import types
import unittest
from unittest import mock
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import floor_send  # noqa: E402
import nam_catalog  # noqa: E402
import workbench_macos  # noqa: E402
from test_mac_floor_look import FakeActions  # noqa: E402
from test_mac_launcher import mac_launcher  # noqa: E402
from test_workbench_macos import FakeView  # noqa: E402


class ChoosingActions(FakeActions):
    """FakeActions whose use() writes the launcher's settings as nam_catalog.save_gear_choice writes settings.json."""
    settings = None

    def use(self, choice):
        self.asked.append(('use', choice))
        if choice not in nam_catalog.GEAR_CHOICES:
            return False
        self.settings.update(showGearAs=choice, realNames=choice != 'helix-3d')
        return True


class Base(unittest.TestCase):
    def setUp(self):
        self.posted, self.traced, self.settings = [], [], {}
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=lambda: dict(self.settings),
                                                  save_setting=self.settings.__setitem__,
                                                  sleep=lambda _: None, run_apart=lambda run: run())
        self.made = []

        def made(library, say, post):
            actions = ChoosingActions(library, say, post)
            actions.settings = self.settings
            self.made.append(actions)
            return actions
        self.layouts.floor_actions = made
        self.layouts.library = types.SimpleNamespace(folder='/library')
        self.layouts.menu('workbench')

    def calls(self, name, view=None):
        return [call[1:] for call in (view or self.workbench).calls if call[0] == name]

    def notices(self, view=None):
        return [args[0] for args in self.calls('notice', view)]

    def used(self):
        return [a for actions in self.made for a in actions.asked if a[0] == 'use']


class ShowGearAs(Base):
    def test_the_choice_goes_to_floor_actions_and_is_kept(self):
        self.layouts.workbench_action('floor', {'do': 'use', 'choice': 'real-3d'})
        self.assertEqual(self.used(), [('use', 'real-3d')])
        self.assertEqual((self.settings['showGearAs'], self.settings['realNames']), ('real-3d', True))
        self.assertEqual(self.notices(), [])                                   # (no "not on the Mac yet")
        self.assertNotIn({'type': 'workbench', 'event': 'not-on-mac', 'name': 'floor-use'}, self.traced)

    def test_kept_the_page_gets_its_options_and_art_packs_again(self):
        self.layouts.workbench_action('floor', {'do': 'use', 'choice': 'real-named'})
        self.assertTrue(self.calls('show_options'))
        self.assertTrue(self.calls('show_options')[-1][0]['realNames'])        # (the menu's switch follows)
        self.assertTrue(self.calls('show_floor'))
        self.assertTrue(self.calls('show_floor', self.focus))                  # (both panes draw Art packs)
        self.assertIn({'type': 'floorLook', 'event': 'use', 'choice': 'real-named', 'kept': True}, self.traced)

    def test_back_to_helix_names(self):
        self.layouts.workbench_action('floor', {'do': 'use', 'choice': 'real-plain'})
        self.layouts.workbench_action('floor', {'do': 'use', 'choice': 'helix-3d'})
        self.assertEqual((self.settings['showGearAs'], self.settings['realNames']), ('helix-3d', False))
        self.assertFalse(self.calls('show_options')[-1][0]['realNames'])

    def test_an_unknown_choice_is_never_asked(self):
        # (focus_view.checked_floor_ask keeps the four choices only)
        for choice in ('real', 'helix', None, 7, ['real-3d']):
            self.layouts.workbench_action('floor', {'do': 'use', 'choice': choice})
        self.assertEqual(self.used(), [])
        self.assertFalse({'showGearAs', 'realNames'} & set(self.settings))

    def test_out_of_sight_or_without_a_library_nothing(self):
        self.layouts.menu('classic')
        self.layouts.workbench_action('floor', {'do': 'use', 'choice': 'real-3d'})
        self.layouts.menu('workbench')
        self.layouts.library = None
        self.layouts.workbench_action('floor', {'do': 'use', 'choice': 'real-3d'})
        self.assertEqual(self.used(), [])
        self.assertFalse({'showGearAs', 'realNames'} & set(self.settings))

    def test_focus_mode_asks_the_same(self):
        self.layouts.menu('focus')
        self.layouts.focus_action('floor', {'do': 'use', 'choice': 'real-3d'})
        self.assertEqual(self.used(), [('use', 'real-3d')])
        self.assertEqual(self.notices(self.focus), [])

    def test_a_failing_choice_never_stops_the_launcher(self):
        def broken(choice):
            raise OSError('settings.json is read-only')
        self.layouts.workbench_action('floor', {'do': 'refresh'})
        self.made[0].use = broken
        self.layouts.workbench_action('floor', {'do': 'use', 'choice': 'real-3d'})
        self.assertIn({'type': 'floorLook', 'event': 'packs-action-failed', 'do': 'use',
                       'error': 'settings.json is read-only'}, self.traced)

    def test_the_macs_floor_actions_write_settings_json(self):
        # (the launcher's FloorActions has no settings of its own: use() is nam_catalog.save_gear_choice)
        layouts = workbench_macos.MacLayouts(lambda *_: None, FakeView(), FakeView(), trace=lambda _: None,
                                             load_settings=dict, save_setting=lambda *_: None)
        actions = layouts.floor_actions(types.SimpleNamespace(folder='/library'), lambda *_: None, lambda *_: None)
        self.assertIsInstance(actions, floor_send.FloorActions)
        self.assertIsNone(actions.settings)
        with tempfile.TemporaryDirectory() as folder, patch.object(nam_catalog, 'SETTINGS', Path(folder) / 'settings.json'):
            self.assertTrue(actions.use('real-named'))
            written = json.loads((Path(folder) / 'settings.json').read_text(encoding='utf-8'))
        self.assertEqual((written['showGearAs'], written['realNames'], written['realGearArt']['variant']),
                         ('real-named', True, 'named'))


class TheMenusSwitch(Base):
    def test_the_page_is_told_what_the_settings_say(self):
        self.assertFalse(self.layouts.options()['realNames'])
        self.settings['realNames'] = True
        self.assertTrue(self.layouts.options()['realNames'])
        self.settings['realNames'] = 'yes'                                     # (as real_names_on: only true)
        self.assertFalse(self.layouts.options()['realNames'])

    def test_real_gear_names_flips_the_setting_as_the_pyw(self):
        self.layouts.workbench_action('menu', 'realNames')
        self.assertIs(self.settings['realNames'], True)
        self.assertTrue(self.calls('show_options')[-1][0]['realNames'])
        self.assertTrue(self.calls('show_floor'))                              # (Art packs' Show gear as follows)
        self.assertEqual(self.notices(), [])
        self.layouts.workbench_action('menu', 'realNames')
        self.assertIs(self.settings['realNames'], False)
        self.assertFalse(self.calls('show_options')[-1][0]['realNames'])

    def test_the_workbench_stays(self):
        self.layouts.workbench_action('menu', 'realNames')
        self.assertTrue(self.layouts.workbench_on)
        self.assertFalse(self.layouts.focus_on)


class WhatReadsTheChoice(unittest.TestCase):
    """The rest is already the Mac's: HX Edit's names from the launcher's copy, the panes' pictures from the settings."""

    @unittest.skipIf(os.name == 'nt', 'fcntl')
    def test_the_launcher_renames_the_copy_from_the_settings(self):
        launcher = mac_launcher()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / 'HX Edit.app' / 'Contents' / 'MacOS').mkdir(parents=True)
            (root / 'HX Edit.app' / 'Contents' / 'MacOS' / 'HX Edit').write_bytes(b'')
            (root / 'work').mkdir()
            launcher.ROOT = root
            ran = []
            launcher.run = lambda *args: ran.append(args[0])
            with patch('nam_catalog.model_names', return_value={'HD2_X\0': 'Real X\0'}), \
                    patch('nam_catalog.rename_stock_models') as renamed:
                got = launcher.working_editor(None, root / 'work')
        self.assertEqual(got, root / 'work' / 'HX Edit.app' / 'Contents' / 'MacOS' / 'HX Edit')
        renamed.assert_called_once_with(root / 'work' / 'HX Edit.app' / 'Contents' / 'Resources', {'HD2_X\0': 'Real X\0'})
        self.assertEqual(ran, ['/usr/bin/ditto', '/usr/bin/codesign'])          # (copied, renamed, signed again)

    def test_real_names_follow_the_setting(self):
        with patch.object(nam_catalog, 'load_settings', return_value={'realNames': True}):
            on = nam_catalog.model_names(Path('/nowhere/custom-names.csv'))
        with patch.object(nam_catalog, 'load_settings', return_value={'realNames': False, 'showGearAs': 'real-3d'}):
            off = nam_catalog.model_names(Path('/nowhere/custom-names.csv'))
        self.assertEqual(on.get('HD2_AmpA30FawnBrt\0'), 'Vox AC30 Fawn B\0')
        self.assertEqual(off, {})

    def test_the_build_bundles_the_real_names(self):
        self.assertIn("'real_names.csv'", (SRC / 'build-macos.py').read_text(encoding='utf-8'))

    def test_the_panes_get_the_real_gear_pictures_from_the_settings(self):
        import focus_view
        with tempfile.TemporaryDirectory() as folder:
            art = Path(folder) / 'real-gear'
            (art / 'plain').mkdir(parents=True)
            (Path(folder) / 'Resources' / 'icons_models').mkdir(parents=True)
            settings = {'realNames': True, 'showGearAs': 'real-plain', 'realGearArt': {'folder': str(art), 'variant': 'plain'}}
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(nam_catalog.REAL_GEAR_ART_ENV, None)
                os.environ.pop('HX_EDIT_FOCUS_ART', None)
                chosen = focus_view.art_folders(Path(folder) / 'Resources', settings)
                helix = focus_view.art_folders(Path(folder) / 'Resources', dict(settings, realNames=False))
        self.assertEqual(Path(chosen['realgear']), art / 'plain')
        self.assertNotIn('realgear', helix)

    def test_mac_layouts_gives_the_panes_the_launchers_settings(self):
        text = (SRC / 'workbench_macos.py').read_text(encoding='utf-8')
        made = text[text.index('def mac_layouts('):]
        self.assertIn('FocusView(resources, settings=settings', made)
        self.assertIn('WorkbenchView(resources, settings=settings', made)

    def test_no_mac_hook_reads_the_choice(self):
        # (names and pictures are files of the copy, not code: the scripts need nothing)
        for name in ('focus_view.js', 'tone_macos.js', 'native_mac.js', 'nam_view.js', 'pane_macos.js'):
            text = (SRC / name).read_text(encoding='utf-8')
            # (pane_macos.js names the Unbound menu's Real gear names item since slice 4-13: a name, not a reading)
            self.assertNotIn('realNames', text.replace("['realNames', 'Real gear names (next start)', 'tick']", ''), name)
            self.assertNotIn('showGearAs', text, name)


class TheReadme(unittest.TestCase):
    def test_show_gear_as_is_no_longer_missing_on_macos(self):
        readme = (ROOT / 'README.md').read_text(encoding='utf-8')
        row = next(line for line in readme.splitlines() if line.startswith('| Anything with a NAM block'))
        self.assertNotIn('Show gear as', row)


if __name__ == '__main__':
    unittest.main()
