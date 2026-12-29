"""Look sync, stage 1 (firmware-tests/LOOK-SYNC-DESIGN.md): HX Edit shows gear the way the Floor has it.

gear_follow.follow decides (library choice, the Floor's side, the packs on this PC -> what HX Edit shows and what waits);
floor_send.floor_gear reads the Floor's side from the last reading kept for the library (floor-seen.json), and keeps it
across a start that finds no Floor; nam_catalog names the copy and lets the panes show the other names. No HX Edit, no
Floor."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import msgpack

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
import floor_send  # noqa: E402
import focus_view  # noqa: E402
import gear_follow  # noqa: E402
import nam_catalog  # noqa: E402
from gear_follow import follow  # noqa: E402

BOTH = {'named': True, 'plain': True}
NONE = {'named': False, 'plain': False}
WANTS = {'helix-3d': ('helix', '3d'), 'real-3d': ('real', '3d'), 'real-named': ('real', 'named'), 'real-plain': ('real', 'plain')}


class FollowTests(unittest.TestCase):
    """The one decision: what HX Edit shows, from the library's choice, the Floor's side and the packs here."""

    def waiting(self, out):
        return {w['what']: (w['want'], w['floor'], w['why']) for w in out['waiting']}

    def test_no_floor_shows_the_librarys_own_choice(self):
        for choice, (names, pictures) in WANTS.items():
            with self.subTest(choice=choice):
                out = follow(choice, None, BOTH)
                self.assertEqual((out['names'], out['pictures']), (names, pictures))
                self.assertEqual(out['follows'], {'names': False, 'pictures': False})
                self.assertEqual((out['waiting'], out['missing'], out['needs_pack']), ([], None, None))

    def test_a_floor_whose_side_is_unknown_is_not_followed(self):
        # (an old firmware that does not say its names; a manifest not trusted; a send stopped part way: both None)
        for floor in ({}, {'names': None, 'pictures': None}, {'names': 'loud', 'pictures': 'shiny'}):
            for choice, (names, pictures) in WANTS.items():
                with self.subTest(floor=floor, choice=choice):
                    out = follow(choice, floor, BOTH)
                    self.assertEqual((out['names'], out['pictures'], out['waiting']), (names, pictures, []))
                    self.assertEqual(out['follows'], {'names': False, 'pictures': False})

    def test_every_choice_against_every_floor_state_with_the_packs_here(self):
        for choice, (want_names, want_pictures) in WANTS.items():
            for floor_names in ('helix', 'real'):
                for floor_pictures in ('3d', 'named', 'plain'):
                    with self.subTest(choice=choice, names=floor_names, pictures=floor_pictures):
                        out = follow(choice, {'names': floor_names, 'pictures': floor_pictures}, BOTH)
                        # HX Edit shows the Floor's, both parts
                        self.assertEqual((out['names'], out['pictures']), (floor_names, floor_pictures))
                        self.assertEqual(out['follows'], {'names': True, 'pictures': True})
                        self.assertIsNone(out['missing'])
                        # and the library's choice waits where it differs: names for a firmware, pictures for a send
                        expected = {}
                        if want_names != floor_names:
                            expected['names'] = (want_names, floor_names, 'firmware')
                        if want_pictures != floor_pictures:
                            expected['pictures'] = (want_pictures, floor_pictures, 'send')
                        self.assertEqual(self.waiting(out), expected)

    def test_names_and_pictures_follow_separately(self):
        # real names with 3D pictures on the Floor; the library wants Helix names with 3D
        out = follow('helix-3d', {'names': 'real', 'pictures': '3d'}, NONE)
        self.assertEqual((out['names'], out['pictures']), ('real', '3d'))
        self.assertEqual(self.waiting(out), {'names': ('helix', 'real', 'firmware')})
        # only the names known (a manifest that can't be trusted): the pictures stay the library's
        out = follow('real-named', {'names': 'helix', 'pictures': None}, BOTH)
        self.assertEqual((out['names'], out['pictures']), ('helix', 'named'))
        self.assertEqual(out['follows'], {'names': True, 'pictures': False})
        # only the pictures known (a firmware without real names says nothing of them): the names stay the library's
        out = follow('real-3d', {'names': None, 'pictures': 'plain'}, BOTH)
        self.assertEqual((out['names'], out['pictures']), ('real', 'plain'))
        self.assertEqual(out['follows'], {'names': False, 'pictures': True})
        self.assertEqual(self.waiting(out), {'pictures': ('3d', 'plain', 'send')})

    def test_a_firmware_without_real_names_shows_helix_names(self):
        out = follow('real-named', {'names': 'helix', 'pictures': 'named'}, BOTH)
        self.assertEqual((out['names'], out['pictures']), ('helix', 'named'))
        self.assertEqual(self.waiting(out), {'names': ('real', 'helix', 'firmware')})

    def test_a_floor_pack_this_pc_lacks_keeps_the_3d_renders_and_says_so(self):
        # the test library: its art\\real-gear is empty, the Floor has real gear with logos
        for choice in WANTS:
            with self.subTest(choice=choice):
                out = follow(choice, {'names': 'real', 'pictures': 'named'}, NONE)
                self.assertEqual((out['pictures'], out['missing']), ('3d', 'named'))
                self.assertTrue(out['follows']['pictures'])
        # only the other pack here: still 3D for the Floor's
        out = follow('real-plain', {'names': 'real', 'pictures': 'named'}, {'plain': True})
        self.assertEqual((out['pictures'], out['missing']), ('3d', 'named'))
        self.assertEqual(self.waiting(out), {'pictures': ('plain', 'named', 'send')})
        # the same choice as the Floor's, pack not here: nothing waits, the pack is what is needed
        out = follow('real-named', {'names': 'real', 'pictures': 'named'}, [])
        self.assertEqual((out['pictures'], out['missing'], out['needs_pack'], out['waiting']), ('3d', 'named', 'named', []))

    def test_without_a_floor_a_choice_whose_pack_is_missing_shows_3d(self):
        out = follow('real-plain', None, {'named': True})
        self.assertEqual((out['names'], out['pictures'], out['needs_pack'], out['missing']), ('real', '3d', 'plain', None))
        self.assertEqual(follow('real-named', None, ['named'])['pictures'], 'named')     # (any collection of variants)

    def test_an_unknown_choice_counts_as_helix_3d(self):
        self.assertEqual(gear_follow.wanted('loud'), ('helix', '3d'))
        self.assertEqual((follow(None, None, BOTH)['names'], follow(None, None, BOTH)['pictures']), ('helix', '3d'))

    def test_what_the_copy_must_wait_for(self):
        self.assertEqual(gear_follow.differs({'names': 'real', 'pictures': '3d'}, {'names': 'helix', 'pictures': '3d'}), ['names'])
        self.assertEqual(gear_follow.differs({'names': 'real', 'pictures': 'named'}, {'names': 'real', 'pictures': 'named'}), [])
        self.assertEqual(gear_follow.differs(None, {'names': 'real'}), [])


class FloorSideTests(unittest.TestCase):
    """floor_send.floor_gear: the Floor's side from the last reading kept for this library."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def manifest(self, overlay, names='real', **more):
        return dict({'at': 2000, 'ok': True, 'store': True, 'manifest_state': 'ok',
                     'manifest': {'packs': {'gear': {'base': '3d', 'overlay': overlay}}},
                     'firmware': {'artPacks': True, 'names': names, 'version': 1}}, **more)

    def test_a_reading_with_the_floors_manifest(self):
        floor_send.save_seen(self.manifest({'id': 'real-gear', 'variant': 'plain'}), self.folder)
        self.assertEqual(floor_send.floor_gear(self.folder), {'names': 'real', 'pictures': 'plain'})
        floor_send.save_seen(self.manifest(None, names='helix'), self.folder)
        self.assertEqual(floor_send.floor_gear(self.folder), {'names': 'helix', 'pictures': '3d'})
        floor_send.save_seen(self.manifest({'id': 'real-gear'}), self.folder)       # (no variant: the named pack)
        self.assertEqual(floor_send.floor_gear(self.folder)['pictures'], 'named')

    def test_a_start_without_the_floor_keeps_the_last_known_state(self):
        floor_send.save_seen(self.manifest({'id': 'real-gear', 'variant': 'named'}), self.folder)
        floor_send.save_seen({'at': 3000, 'ok': False, 'why': 'not-connected', 'message': 'No Floor found'}, self.folder)
        self.assertEqual(floor_send.floor_gear(self.folder), {'names': 'real', 'pictures': 'named'})
        floor_send.save_seen({'at': 3100, 'ok': False, 'why': 'busy', 'message': 'in use'}, self.folder)
        self.assertEqual(floor_send.floor_gear(self.folder), {'names': 'real', 'pictures': 'named'})

    def test_names_changed_by_the_floors_own_setting_are_followed_at_once(self):
        # (Global Settings > Unbound > Model Names works without a restart: the kept reading's names are older than that)
        floor_send.save_seen(self.manifest({'id': 'real-gear', 'variant': 'named'}, names='helix'), self.folder)
        before = floor_send.load_seen(self.folder)
        self.assertTrue(floor_send.note_names('real', self.folder))
        self.assertEqual(floor_send.floor_gear(self.folder), {'names': 'real', 'pictures': 'named'})
        self.assertEqual(floor_send.load_seen(self.folder), dict(before, firmware=dict(before['firmware'], names='real')))
        self.assertFalse(floor_send.note_names('real', self.folder))
        self.assertFalse(floor_send.note_names(None, self.folder))
        self.assertEqual(floor_send.floor_gear(self.folder)['names'], 'real')

    def test_names_are_not_made_up_for_a_floor_whose_reading_says_none(self):
        self.assertFalse(floor_send.note_names('real', self.folder))                # (never read)
        self.assertIsNone(floor_send.load_seen(self.folder))
        floor_send.save_seen(self.manifest(None, names=None), self.folder)
        self.assertFalse(floor_send.note_names('real', self.folder))
        self.assertIsNone(floor_send.floor_gear(self.folder)['names'])

    def test_untrusted_readings_are_not_followed(self):
        trusted = self.manifest({'id': 'real-gear', 'variant': 'named'})
        for name, reading in (('stale manifest', dict(trusted, manifest=None, manifest_state='stale')),
                              ('no manifest', dict(trusted, manifest=None, manifest_state='none')),
                              ('send stopped part way', dict(trusted, partial=True)),
                              ('no picture store', dict(trusted, store=False, manifest=None))):
            with self.subTest(name):
                floor_send.save_seen(trusted, self.folder)
                floor_send.save_seen(reading, self.folder)
                self.assertEqual(floor_send.floor_gear(self.folder), {'names': 'real', 'pictures': None})
        # a firmware that can't say what pictures it has: neither part
        floor_send.save_seen(trusted, self.folder)
        floor_send.save_seen({'at': 3000, 'ok': False, 'why': 'unsupported', 'message': '',
                              'firmware': {'artPacks': False, 'names': None, 'version': None}}, self.folder)
        self.assertIsNone(floor_send.floor_gear(self.folder))

    def test_a_send_stopped_part_way_on_this_pc_stops_the_pictures_following(self):
        floor_send.save_seen(self.manifest({'id': 'real-gear', 'variant': 'named'}), self.folder)
        _, sent_path, _ = floor_send.paths(self.folder)
        Path(str(sent_path) + '.partial').write_text('{}')
        self.assertEqual(floor_send.floor_gear(self.folder), {'names': 'real', 'pictures': None})

    def test_a_finished_send_is_what_the_floor_holds(self):
        _, sent_path, _ = floor_send.paths(self.folder)
        sent_path.write_text(json.dumps({'packs': {'gear': {'base': '3d', 'overlay': {'id': 'real-gear', 'variant': 'plain'}}}}))
        floor_send.save_seen(floor_send.seen_from_status({'event': 'done'}, 2000), self.folder)
        self.assertEqual(floor_send.floor_gear(self.folder)['pictures'], 'plain')

    def test_a_reading_kept_before_this_version_is_read_the_same(self):
        seen = self.manifest({'id': 'real-gear', 'variant': 'plain'}, names=None)
        (self.folder / floor_send.SEEN_FILE).write_text(json.dumps(seen))           # (no "gear" in it)
        self.assertEqual(floor_send.floor_gear(self.folder), {'names': None, 'pictures': 'plain'})
        self.assertIsNone(floor_send.floor_gear(self.folder / 'none'))

    def test_what_hx_edit_shows_from_the_settings_and_the_reading(self):
        art = self.folder / 'art'
        (art / 'plain').mkdir(parents=True)
        (art / 'plain' / 'amp.png').write_bytes(b'png')
        floor_send.save_seen(self.manifest({'id': 'real-gear', 'variant': 'plain'}), self.folder)
        with mock.patch.object(floor_send, 'ART_DIR', art):
            shown = floor_send.gear_shown({}, self.folder)
            self.assertEqual((shown['names'], shown['pictures']), ('real', 'plain'))
            self.assertEqual(floor_send.shown_folder('plain', {}), art / 'plain')
            self.assertIsNone(floor_send.shown_folder('named', {}))                     # (no pictures: none to show)
            self.assertIsNone(floor_send.shown_folder('3d', {}))
            # a launch without the Floor: the library's own
            alone = floor_send.gear_shown({}, self.folder, floor=False)
            self.assertEqual((alone['names'], alone['pictures'], alone['follows']), ('helix', '3d', {'names': False, 'pictures': False}))
        with mock.patch.object(floor_send, 'ART_DIR', self.folder / 'empty'):          # (the test library: no pack)
            shown = floor_send.gear_shown({}, self.folder)
            self.assertEqual((shown['pictures'], shown['missing']), ('3d', 'plain'))


class CopyNamesTests(unittest.TestCase):
    """The copy's names, and the other names over them in the Workbench and Focus Mode."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        from test_focus_view import resources
        self.res = resources(self.folder)
        real = self.folder / 'real_names.csv'
        real.write_text('internal,real_name\nHD2_DelayTest,Real Delay\nHD2_DelayWide,Real Wide\n', encoding='utf-8')
        self.own = self.folder / 'custom-names.csv'
        for item in (mock.patch.object(nam_catalog, 'REAL_NAMES', real), mock.patch.dict('os.environ', {'HX_EDIT_NAM_NAMES': ''})):
            item.start()
            self.addCleanup(item.stop)

    def titles(self, names=None):
        models = focus_view.catalog(self.res, {}, None, names)['models']
        return {symbol: models[symbol]['name'] for symbol in ('HD2_DelayTest', 'HD2_DelayWide', 'HD2_DelayOther')}

    def test_a_copy_with_helix_names_shows_real_ones_in_the_panes(self):
        record = nam_catalog.name_copy(self.res, False, self.own)
        self.assertEqual((record['names'], nam_catalog.copy_names(self.res)), ('helix', 'helix'))
        self.assertEqual(nam_catalog.names_overlay(self.res, 'helix', self.own), {})
        overlay = nam_catalog.names_overlay(self.res, 'real', self.own)
        self.assertEqual(self.titles(overlay), {'HD2_DelayTest': 'Real Delay', 'HD2_DelayWide': 'Real Wide', 'HD2_DelayOther': 'Other Delay'})

    def test_a_copy_with_real_names_shows_helix_ones_in_the_panes(self):
        self.own.write_text('internal,real_name\nHD2_DelayWide,My Wide\n', encoding='utf-8')
        nam_catalog.name_copy(self.res, True, self.own)
        self.assertEqual(nam_catalog.copy_names(self.res), 'real')
        self.assertEqual(self.titles(), {'HD2_DelayTest': 'Real Delay', 'HD2_DelayWide': 'My Wide', 'HD2_DelayOther': 'Other Delay'})
        overlay = nam_catalog.names_overlay(self.res, 'helix', self.own)
        # (HX Edit's own name back; the player's own name stays)
        self.assertEqual(self.titles(overlay), {'HD2_DelayTest': 'Test Delay', 'HD2_DelayWide': 'My Wide', 'HD2_DelayOther': 'Other Delay'})
        self.assertEqual(nam_catalog.names_overlay(self.res, 'real', self.own), {})

    def test_a_copy_without_a_record_holds_helix_names(self):
        self.assertEqual(nam_catalog.copy_names(self.res), 'helix')
        self.assertIn('HD2_DelayTest', nam_catalog.names_overlay(self.res, 'real', self.own))

    def test_the_launch_names_the_copy_once_it_knows_the_floors(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        start = launcher[launcher.index('    with prepared_workspace() as workspace:'):launcher.index("    if args.floor_reference:\n        close_floor_jobs()")]
        self.assertIn('exe = prepare_copy(workspace, scan_error, hx_nam=args.hx_nam, floor=floor, names=False)', start)
        # the pictures from the last reading at once, again only if this start's reading says otherwise; the names after it
        self.assertLess(start.index('shown = start_gear(args.floor_reference)'), start.index('patch_model_art(exe.parent / \'res\', gear_pictures(shown))'))
        self.assertLess(start.index('floor_work.join()'), start.index('fresh = start_gear(True)'))
        self.assertLess(start.index('fresh = start_gear(True)'), start.index("SHOWN = name_gear(exe.parent / 'res', shown)"))
        self.assertLess(start.index("SHOWN = name_gear(exe.parent / 'res', shown)"), start.index('run_editor('))
        # prepare_copy still names the copy itself for any other caller
        copy = (ROOT / 'nam_catalog.py').read_text(encoding='utf-8')
        self.assertIn('    if names:\n        name_copy(resources, real_names_on())', copy.replace('\r\n', '\n'))

    def test_the_running_launcher_follows_a_new_reading(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8').replace('\r\n', '\n')
        follow_code = launcher[launcher.index('            def follow_floor(state):'):launcher.index('            def floor_refresh():')]
        for piece in ("view.show_gear(now, overlay)", "nam_catalog.names_overlay(exe.parent / 'res', now['names'])",
                      "later = [part for part in gear_follow.differs(now, SHOWN) if (follow.get('follows') or {}).get(part)]",
                      "state['follow'] = dict(follow, next_start=later)", 'view.notice(NEXT_START)', 'told_next[0] = True'):
            self.assertIn(piece, follow_code)
        self.assertEqual(launcher.count('follow_floor(shown)'), 2)                       # (every Art packs state: post and refresh)
        self.assertIn("NEXT_START = 'HX Edit will match your Floor at its next start.'", launcher)
        # the panes start from what the copy holds
        self.assertIn("FocusView(exe.parent / 'res', settings=nam_catalog.load_settings(), trace=trace, shown=SHOWN)", launcher)
        self.assertIn("WorkbenchView(exe.parent / 'res', settings=nam_catalog.load_settings(), trace=trace, shown=SHOWN,", launcher)

    def test_the_real_gear_names_switch_never_contradicts_the_floors_names(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8').replace('\r\n', '\n')
        menu = launcher[launcher.index("                elif name == 'realNames' and names_from_floor():"):launcher.index("                elif name == 'irDots':")]
        held = menu[:menu.index("                elif name == 'realNames':\n")]
        self.assertNotIn('save_setting', held)                                          # (the Floor's names: nothing changes)
        self.assertIn('view.notice(names_note())', held)
        self.assertIn('nam_catalog.save_setting(nam_catalog.REAL_NAMES_KEY, on)', menu[len(held):])   # (no Floor names: as before)
        self.assertIn("'realNames': names_real(), 'namesFromFloor': names_from_floor(),", launcher)
        self.assertNotIn('nam_catalog.real_names_on())', launcher.replace('nam_catalog.real_names_on() if', ''))
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn('options.namesFromFloor ? options.namesNote :', page)
        self.assertIn("'namesNote': names_note(),", launcher)

    def test_what_the_switch_says_is_true_of_the_floors_firmware(self):
        page = 'Names follow your Floor. Change them on the Floor: Global Settings > Unbound > Model Names'
        self.assertEqual(gear_follow.names_note(True), page + '.')
        self.assertEqual(gear_follow.names_note(None), page + ', if its firmware has that page.')
        self.assertEqual(gear_follow.names_note(False), 'Names follow your Floor. They come with its firmware.')

    def test_model_names_changed_on_the_settings_page_is_followed_at_once(self):
        # the launcher's settings_changed, run as it is written, with this start's reading and a change's values
        import textwrap
        from types import SimpleNamespace
        import floor_unbound
        from test_floor_unbound import NAMES, TABLES
        from test_startup_problems import launcher_module
        launcher = launcher_module()
        table = floor_unbound.read_table(TABLES['SWITCHES'])
        word = lambda value: floor_unbound.insert(table.settings[NAMES], floor_unbound.EMPTY_WORD, value)
        launcher.FLOOR_SETTINGS_READ = SimpleNamespace(state='read', table_state='table', table=table, values={62: word(0)})
        self.assertEqual((launcher.floor_names_switch(), launcher.floor_names_now()), (True, 'helix'))
        source = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8').replace('\r\n', '\n')
        start = source.index('            names_noted = [floor_names_now()]')
        code = textwrap.dedent(source[start:source.index('            if (workbench is not None and FLOOR_SETTINGS_READ', start)])
        with tempfile.TemporaryDirectory() as folder:
            floor_send.save_seen({'at': 2000, 'ok': True, 'store': True, 'firmware': {'artPacks': True, 'names': 'helix'}}, folder)
            drawn, refreshed = [], []
            changes = SimpleNamespace(values={62: word(0)})
            space = dict(vars(launcher), settings_change=changes, metronome=None, library=SimpleNamespace(folder=folder), menu_options=dict,
                         workbench=SimpleNamespace(show_options=drawn.append), floor_refresh=lambda: refreshed.append(1))
            exec(code, space)
            space['settings_changed']()                                  # (another setting changed: the page only)
            self.assertEqual((len(drawn), len(refreshed)), (1, 0))
            changes.values = {62: word(1)}
            space['settings_changed']()
            space['settings_changed']()
            self.assertEqual((len(drawn), len(refreshed)), (3, 1))       # (once, however many steps a change has)
            self.assertEqual(floor_send.floor_gear(folder)['names'], 'real')
        launcher.FLOOR_SETTINGS_READ = None                              # (no Floor read at this start)
        self.assertEqual((launcher.floor_names_switch(), launcher.floor_names_now()), (None, None))

    def test_the_start_notes_the_names_before_the_floor_is_read_for_art_packs(self):
        source = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertLess(source.index('note_floor_names(floor_names_now())'), source.index('floor_work = floor_start_work()'))
        self.assertLess(source.index('FLOOR_SETTINGS_READ = settings_read'), source.index('note_floor_names(floor_names_now())'))
        self.assertIn("state['namesSwitch'] = floor_names_switch()", source)


class PaneFollowTests(unittest.TestCase):
    def test_a_pane_draws_the_catalog_again_with_the_floors_gear(self):
        from test_focus_view import FakePane, resources
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        res = resources(tmp.name)
        panes = []
        view = focus_view.FocusView(res, process_factory=lambda command, **o: panes.append(FakePane(command)) or panes[-1],
                                    exe=Path(tmp.name, 'pane.exe'), shown={'names': 'helix', 'pictures': '3d'})
        self.addCleanup(view.close)
        self.assertEqual(view.catalog()['models']['HD2_DelayTest']['name'], 'Test Delay')
        view.set_on(True)
        view.receive({'type': 'focusBounds', 'window': 4242, 'bounds': {'x': 0, 'y': 0, 'w': 800, 'h': 600}})
        import time
        deadline = time.time() + 5
        while not panes and time.time() < deadline:
            time.sleep(.02)
        panes[0].say({'type': 'ready'})
        catalogs = lambda: [json.loads(line[2:]) for line in panes[0].lines if line.startswith('P ')
                            and json.loads(line[2:]).get('type') == 'catalog']
        while not catalogs() and time.time() < deadline:
            time.sleep(.02)
        view.show_gear({'names': 'real', 'pictures': '3d'}, {'HD2_DelayTest': 'Real Delay'})
        while len(catalogs()) < 2 and time.time() < deadline:
            time.sleep(.02)
        self.assertEqual(len(catalogs()), 2)
        self.assertEqual(catalogs()[-1]['catalog']['models']['HD2_DelayTest']['name'], 'Real Delay')
        self.assertEqual(view.shown, {'names': 'real', 'pictures': '3d'})


if __name__ == '__main__':
    unittest.main()
