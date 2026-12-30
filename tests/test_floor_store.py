"""The Floor look file (floor_store.py): its shape and which picture each capture slot gets; no device required."""
import json
from pathlib import Path
import tempfile
import unittest

import capture_icons
import floor_store


class FloorStoreTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.addCleanup(self.folder.cleanup)
        self.ids = capture_icons.known_icons()

    def test_a_slot_gets_the_librarys_picture_else_one_picked_from_its_name_and_real_irs_get_none(self):
        chosen = self.ids[0]
        slots = {17: {'name': 'NAM P Klon Gain0 75ac5908', 'contentId': 'a' * 64},
                 21: {'name': 'Nobels LG 64 Deluxe', 'contentId': 'b' * 64},            # on the Floor, not in the library
                 2: {'name': 'Allure_59_Tweed_P10N', 'contentId': None},                # a real cab IR
                 200: {'name': 'Out of range', 'contentId': 'c' * 64}}
        got = floor_store.slot_pictures(slots, {'a' * 64: {'icon': chosen}})
        self.assertEqual(sorted(got), [17, 21])
        self.assertEqual(Path(got[17]['picture']).name, f'{chosen}.png')
        self.assertEqual(Path(got[21]['picture']).name, capture_icons.pick('Nobels LG 64 Deluxe') + '.png')
        self.assertEqual(got[17]['icon'], got[17]['picture'])
        self.assertEqual((got[17]['ident'], got[21]['ident']), (chosen, capture_icons.pick('Nobels LG 64 Deluxe')))

    def test_a_bigger_art_folder_wins_and_an_uploaded_picture_comes_from_the_library(self):
        art = self.root / 'art256'
        art.mkdir()
        (art / f'{self.ids[0]}.png').write_bytes(b'png')
        pictures = self.root / 'pictures'
        pictures.mkdir()
        (pictures / 'u_0123456789abcdef.png').write_bytes(b'png')
        slots = {1: {'name': 'x', 'contentId': 'a' * 64}, 2: {'name': 'y', 'contentId': 'b' * 64}}
        got = floor_store.slot_pictures(slots, {'a' * 64: {'icon': self.ids[0]}, 'b' * 64: {'icon': 'u_0123456789abcdef'}},
                                        pictures=pictures, art_dirs=[art])
        self.assertEqual(Path(got[1]['picture']), (art / f'{self.ids[0]}.png').resolve())
        self.assertEqual(Path(got[2]['picture']), (pictures / 'u_0123456789abcdef.png').resolve())
        self.assertEqual((got[1].get('ident'), got[2].get('ident')), (self.ids[0], None))   # (one's own picture: no id)

    def test_on_a_floor_with_a_store_every_kind_goes_by_its_store_number(self):
        on = lambda idx: {'idx': idx, 'state': 'on-floor'}                  # noqa: E731
        entries = {'a' * 64: {'name': 'Klon', 'icon': self.ids[0], 'floorStore': on(5),
                              'floorLite': {'original': on(6), 'light16': on(8), 'light14': on(10), 'pedal': on(12)}},
                   'b' * 64: {'name': 'Plexi', 'floorStore': {'state': 'queued'}},        # (waiting: no number yet)
                   'c' * 64: {'name': 'Other', 'icon': self.ids[1], 'floorStore': on(5)}}  # (a record left on a taken number)
        slots, payloads = floor_store.store_slots(entries)
        self.assertEqual({n: v['contentId'] for n, v in slots.items()},
                         {5: 'a' * 64, 6: f"{'a' * 64}:original", 8: f"{'a' * 64}:light16", 10: f"{'a' * 64}:light14",
                          12: f"{'a' * 64}:pedal"})
        got = floor_store.slot_pictures(slots, payloads)
        self.assertEqual({got[n]['ident'] for n in slots}, {self.ids[0]})

    def test_an_amps_number_shows_it_though_only_versions_are_there(self):
        on = {'state': 'on-floor'}
        entries = {'a' * 64: {'name': 'Klon', 'icon': self.ids[0], 'floorAmp': {'num': 8, 'versions': {'original': on, 'pedal': on}}},
                   'b' * 64: {'name': 'Plexi', 'icon': self.ids[1], 'floorAmp': {'num': 9, 'versions': {'original': {'state': 'failed'}}}},
                   'c' * 64: {'name': 'Other', 'icon': self.ids[1], 'floorStore': {'idx': 7, 'state': 'on-floor'},
                              'floorAmp': {'num': 7, 'versions': {'light16': on}}}}
        slots, payloads = floor_store.store_slots(entries)
        self.assertEqual({n: v['contentId'] for n, v in slots.items()}, {7: 'c' * 64, 8: f"{'a' * 64}:original"})
        self.assertEqual(floor_store.slot_pictures(slots, payloads)[8]['ident'], self.ids[0])

    def test_the_look_page_lists_the_numbers_the_look_keys_its_pictures_by(self):
        """page_view: on a Floor with a capture store (floorStoreSeen, has_store) the page's capture rows are the store
        Model numbers the look uses (capture_slots, as floor_send.store_contents), each with its library capture; else
        the User IR slots Floor memory remembers."""
        on = lambda idx: {'idx': idx, 'state': 'on-floor'}                  # noqa: E731
        icon = self.ids[0]
        entries = {'a' * 64: {'name': 'Klon', 'icon': icon, 'floorStore': on(5), 'floorLite': {'pedal': on(12)}}}

        class Library:
            pictures = None

            def entries(self):
                return entries

            def payload_metadata(self):
                return {'b' * 64: {'id': 'a' * 64, 'name': 'Klon', 'icon': icon}}
        library = Library()

        class Memory:
            def slots(self):
                return [(17, 'NAM P Klon', 'b' * 64)]
        got = floor_store.page_view(library, Memory(), {'floorStoreSeen': True})
        self.assertIs(got['by_store'], True)
        self.assertEqual([(row['slot'], row['id'], row['name'], row['version']) for row in got['slots']],
                         [(5, 'a' * 64, 'Klon', None), (12, 'a' * 64, 'Klon', 'pedal')])
        self.assertEqual({row['icon'] for row in got['slots']}, {self.ids[0]})
        for settings in ({}, {'floorStoreSeen': False}):
            got = floor_store.page_view(library, Memory(), settings)
            self.assertIs(got['by_store'], False)
            self.assertEqual([(row['slot'], row['id'], row['name']) for row in got['slots']], [(17, 'a' * 64, 'Klon')])

    def test_the_look_page_says_model_n_on_a_floor_with_a_store(self):
        page = (Path(floor_store.__file__).parent / 'library_card.html').read_text(encoding='utf-8')
        self.assertIn("(look.by_store ? 'Model ' : 'User IR ') + slot.slot", page)
        self.assertIn("look.by_store ? (look.slots.length === 1 ? ' Model number holds' : ' Model numbers hold')", page)
        import tone_preview
        source = Path(tone_preview.__file__).read_text(encoding='utf-8')
        self.assertIn('floor_store.page_view(self.library, FloorMemory(self.library.folder), load_settings())', source)

    def test_a_send_puts_the_whole_capture_set_in(self):
        art = self.root / 'full'
        art.mkdir()
        for ident in self.ids[:3]:
            (art / f'{ident}.png').write_bytes(b'png')
        store = floor_store.build({17: {'name': 'Klon', 'contentId': 'a' * 64}}, {'a' * 64: {'icon': self.ids[1]}},
                                  look={'gearArt': str(art), 'captureSet': str(art)})
        self.assertEqual(store['nam']['set'], {i: str((art / f'{i}.png').resolve()) for i in self.ids[:3]})
        # (hx-unbound-floor #48: a picture of the set by its id alone, never with picture / icon)
        self.assertEqual(store['nam']['slots']['17'], {'ident': self.ids[1]})

    def test_without_the_set_a_slot_goes_by_its_files(self):
        art = self.root / 'full'
        art.mkdir()
        (art / f'{self.ids[1]}.png').write_bytes(b'png')
        store = floor_store.build({17: {'name': 'Klon', 'contentId': 'a' * 64}}, {'a' * 64: {'icon': self.ids[1]}},
                                  look={'gearArt': str(art)})
        self.assertNotIn('set', store['nam'])
        path = str((art / f'{self.ids[1]}.png').resolve())
        self.assertEqual(store['nam']['slots']['17'], {'picture': path, 'icon': path})

    def test_the_file_has_the_agreed_shape_and_leaves_out_what_is_not_chosen(self):
        scenes = self.root / 'scenes'
        scenes.mkdir()
        look = {'scenesDir': str(scenes), 'modelsDir': str(self.root / 'missing'), 'assign': {'scenes': ['rain']}}
        store = floor_store.build({17: {'name': 'Klon', 'contentId': 'a' * 64}}, {'a' * 64: {'icon': self.ids[0]}},
                                  look=look)
        self.assertEqual(store['format'], 1)
        self.assertEqual(store['pictures']['size'], 256)
        self.assertEqual(store['backgrounds'], {'scenes_dir': str(scenes.resolve()), 'assign': {'scenes': ['rain']}})
        self.assertEqual(store['nam']['preset_ids'], [380])
        self.assertEqual(list(store['nam']['slots']), ['17'])
        self.assertEqual(store['icons'], {'size': 36})
        slot = store['nam']['slots']['17']
        self.assertTrue(Path(slot['picture']).is_absolute() and slot['icon'] == slot['picture'])
        self.assertNotIn('ident', slot)                                 # (without the set here: by its files only)
        self.assertNotIn('set', store['nam'])                           # (only a send puts the whole set in)
        if not floor_store.MODELS_DIR.is_dir():
            self.assertNotIn('models_dir', store['pictures'])
        path = floor_store.write(self.root / 'out' / 'floor-store.json', store)
        self.assertEqual(json.loads(path.read_text(encoding='utf-8')), store)
        self.assertEqual([p.name for p in path.parent.iterdir()], ['floor-store.json'])

    def test_with_no_backgrounds_chosen_the_file_carries_the_tools_default_assignment(self):
        # "Use the defaults" removes the page's choice; the Floor tool refuses a scenes folder without an assignment
        # (hx-unbound-floor#16), so the file carries the tool's default one, limited to the scenes the folder has.
        scenes = self.root / 'scenes'
        scenes.mkdir()
        for name in ('studio', 'stage', 'rack'):
            (scenes / f'{name}.png').write_bytes(b'png')
        store = floor_store.build({}, {}, look={'scenesDir': str(scenes)})
        assign = store['backgrounds']['assign']
        self.assertEqual(assign['default'], 'studio')
        self.assertEqual(assign['category']['amp'], 'stage')
        self.assertEqual(assign['category']['output'], 'rack')
        self.assertNotIn('delay', assign['category'])            # deep_sea is not in this folder
        self.assertEqual(set(assign['scenes']), {'studio', 'stage', 'rack'})
        empty = self.root / 'empty'
        empty.mkdir()
        self.assertNotIn('backgrounds', floor_store.build({}, {}, look={'scenesDir': str(empty)}))

    def test_sizes_the_firmware_cannot_take_are_refused(self):
        for look in ({'iconSize': 48}, {'iconSize': 0}, {'pictureSize': 512}, {'pictureSize': '256'}):
            with self.subTest(look=look), self.assertRaises(ValueError):
                floor_store.build({}, {}, look=look)

    def test_the_backgrounds_chosen_on_the_page_become_the_tools_assignment(self):
        known = ['studio', 'stage', 'synthwave', 'neon_rain']
        got = floor_store.assignment({'default': 'synthwave', 'category': {'amp': 'neon_rain', 'delay': 'stage',
                                                                           'made up': 'stage', 'reverb': 'missing'}}, known)
        self.assertEqual(got, {'scenes': ['synthwave', 'neon_rain', 'stage'], 'default': 'synthwave',
                               'category': {'amp': 'neon_rain', 'delay': 'stage'}, 'preset': {}})
        self.assertEqual(floor_store.assignment({'default': 'gone'}, known)['default'], 'studio')

    def test_the_page_view_lists_capture_slots_scenes_and_starts_from_the_tools_defaults(self):
        slots = {17: {'name': 'NAM P Klon Gain0', 'contentId': 'a' * 64}, 3: {'name': 'Allure', 'contentId': None},
                 21: {'name': 'Nobels LG 64 Deluxe', 'contentId': 'b' * 64}}
        got = floor_store.view(slots, {'a' * 64: {'id': 'f' * 64, 'name': 'Klon Gain=0', 'icon': self.ids[0]}})
        self.assertEqual([(row['slot'], row['id'], row['name']) for row in got['slots']],
                         [(17, 'f' * 64, 'Klon Gain=0'), (21, None, 'Nobels LG 64 Deluxe')])
        self.assertFalse(got['chosen'])
        self.assertEqual(got['defaults'], {'default': floor_store.DEFAULT_ASSIGN['default'],
                                           'category': floor_store.DEFAULT_ASSIGN['category']})
        self.assertEqual(got['assign']['default'], floor_store.DEFAULT_ASSIGN['default'])
        self.assertEqual(len(got['categories']), len(floor_store.CATEGORY_LABELS))
        if floor_store.MANIFEST.is_file():
            ids = [scene['id'] for scene in got['scenes']]
            self.assertIn('synthwave', ids)
            self.assertTrue(all(scene['thumb'].startswith('data:image/jpeg;base64,') for scene in got['scenes']))
            self.assertTrue(set(floor_store.DEFAULT_ASSIGN['category'].values()) <= set(ids))
            self.assertEqual(set(got['gear']), {'default', *floor_store.CATEGORY_LABELS})
        chosen = floor_store.view({}, {}, look={'assign': {'default': 'space', 'category': {'amp': 'stage'}}})
        self.assertTrue(chosen['chosen'])
        self.assertEqual(chosen['assign'], {'default': 'space', 'category': {'amp': 'stage'}})


if __name__ == '__main__':
    unittest.main()


class FloorStoreWriteTests(unittest.TestCase):
    """E#70: live look writes the same file from several threads at once."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.addCleanup(self.folder.cleanup)

    def test_threads_writing_one_file_at_once_all_succeed_and_leave_no_temporary_file(self):
        import threading
        path = self.root / 'floor-live-1.json'
        errors, start = [], threading.Barrier(8)

        def writer(n):
            start.wait()
            for i in range(25):
                try:
                    floor_store.write(path, {'writer': n, 'i': i})
                except Exception as error:   # noqa: BLE001 (any failure is the bug)
                    errors.append(error)

        threads = [threading.Thread(target=writer, args=(n,)) for n in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(set(json.loads(path.read_text(encoding='utf-8'))), {'writer', 'i'})
        self.assertEqual(list(self.root.glob('*.tmp')), [])

    def test_each_write_has_its_own_temporary_file(self):
        from unittest import mock
        seen = []
        real = floor_store.os.replace

        def replace(source, target):
            seen.append(Path(source).name)
            real(source, target)

        with mock.patch.object(floor_store.os, 'replace', replace):
            floor_store.write(self.root / 'floor-send.json', {})
            floor_store.write(self.root / 'floor-send.json', {})
        self.assertEqual(len(set(seen)), 2)

    def test_a_replace_windows_refuses_for_a_moment_is_tried_again(self):
        from unittest import mock
        real, calls = floor_store.os.replace, []

        def replace(source, target):
            calls.append(1)
            if len(calls) < 3:
                raise PermissionError(5, 'Access is denied')
            real(source, target)

        with mock.patch.object(floor_store.os, 'replace', replace), mock.patch.object(floor_store, 'REPLACE_PAUSE', 0):
            floor_store.write(self.root / 'a.json', {'ok': 1})
        self.assertEqual(json.loads((self.root / 'a.json').read_text(encoding='utf-8')), {'ok': 1})
        self.assertEqual(len(calls), 3)

    def test_a_replace_refused_every_time_raises_that_error_and_cleans_up(self):
        from unittest import mock
        with mock.patch.object(floor_store.os, 'replace', side_effect=PermissionError(5, 'Access is denied')), \
                mock.patch.object(floor_store, 'REPLACE_PAUSE', 0):
            with self.assertRaises(PermissionError):
                floor_store.write(self.root / 'a.json', {})
        self.assertEqual(list(self.root.iterdir()), [])
