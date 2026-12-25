"""Send to Floor (floor_send.py): the models folder, the file for the Floor tool, the look waiting to be applied, the
real-gear pack download and the tool's lines; no device and no network."""
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

import floor_capture_store
import floor_send
import floor_store


class FakeLibrary:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.pictures = self.folder / 'pictures'

    def payload_metadata(self):
        return {}


class FakeMemory:
    def slots(self):
        return []


class FloorSendTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        # (HX_UNBOUND_FLOOR comes before the settings' floorTools: the contract test's run sets it for a real checkout)
        patch = mock.patch.dict('os.environ')
        patch.start()
        self.addCleanup(patch.stop)
        import os
        os.environ.pop('HX_UNBOUND_FLOOR', None)

    def test_models_folder_takes_real_gear_first_and_the_3d_set_for_the_rest(self):
        table = json.loads((floor_send.HERE / 'helix_model_icons' / 'icons.json').read_text(encoding='utf-8'))['icons']
        (stock, first), (other, second) = list(table.items())[:2]
        pack = self.root / 'named'
        pack.mkdir()
        (pack / f"{first['render']}.png").write_bytes(b'real gear')
        with mock.patch.object(floor_send, 'gear_folder', return_value=pack):
            out, counts = floor_send.models_folder({}, self.root / 'out')
        self.assertEqual((out / stock).read_bytes(), b'real gear')
        self.assertTrue((out / other).is_file() and (out / other).read_bytes() != b'real gear')
        self.assertEqual(counts['real'], 1)
        self.assertGreater(counts['3d'], 400)
        (pack / f"{first['render']}.png").write_bytes(b'real gear, newer')          # only a changed file is copied again
        with mock.patch.object(floor_send, 'gear_folder', return_value=pack):
            floor_send.models_folder({}, self.root / 'out')
        self.assertEqual((out / stock).read_bytes(), b'real gear, newer')

    def test_gear_folder_follows_the_choice_and_the_pack(self):
        art = self.root / 'art'
        (art / 'plain').mkdir(parents=True)
        (art / 'plain' / 'x.png').write_bytes(b'')
        chosen = {'realGearArt': {'folder': str(art), 'variant': 'plain'}}
        with mock.patch.object(floor_send, 'ART_DIR', art):
            self.assertEqual(floor_send.gear_folder(dict(chosen, realNames=True)), art / 'plain')
            # Show gear as decides, as in HX Edit: Helix names (Real gear names off) or real names on 3D renders send
            # the 3D set, even with a pack chosen (it used to send real gear under Helix names)
            self.assertIsNone(floor_send.gear_folder(chosen))
            self.assertIsNone(floor_send.gear_folder(dict(chosen, realNames=False, showGearAs='real-plain')))
            self.assertIsNone(floor_send.gear_folder(dict(chosen, realNames=True, showGearAs='real-3d')))
            # the downloaded pack when the choice names no folder; nothing when that pack is not here
            self.assertEqual(floor_send.gear_folder({'realNames': True, 'showGearAs': 'real-plain'}), art / 'plain')
            self.assertIsNone(floor_send.gear_folder({'realNames': True, 'showGearAs': 'real-named'}))
            self.assertIsNone(floor_send.gear_folder({}))

    def test_the_file_is_see_through_with_the_preset_looks_and_the_set(self):
        settings = {'floorLook': {'assign': {'default': 'studio', 'category': {'amp': 'synthwave'}}},
                    'presetLooks': {'1:5': {'name': 'Lead', 'scene': 'space', 'blocks': {}},
                                    '0:0': {'name': 'Clean', 'blocks': {'HD2_AmpUSDeluxeNrm': {'scene': 'aurora'}}}}}
        from test_floor_presets import unmoved
        patch = mock.patch.object(floor_send, 'preset_numbers', return_value=unmoved({'1:5': 'Lead', '0:0': 'Clean'}))
        patch.start()
        self.addCleanup(patch.stop)
        store = floor_send.store_contents(FakeLibrary(self.root), FakeMemory(), settings)
        bg = store['backgrounds']
        self.assertTrue(bg['cutout'])
        self.assertEqual(bg['assign']['stored'], {str(1 * 128 + 5): 'space'})     # a block's own scene stays off the Floor
        self.assertEqual(bg['mode'], 0)
        changed = dict(settings, presetLooks={'1:5': {'name': 'Lead', 'scene': 'deep_sea', 'blocks': {}}})
        self.assertNotEqual(floor_send.look_hash(store),
                            floor_send.look_hash(floor_send.store_contents(FakeLibrary(self.root), FakeMemory(), changed)))
        self.assertEqual(floor_send.look_hash(store),
                         floor_send.look_hash(floor_send.store_contents(FakeLibrary(self.root), FakeMemory(), settings)))

    def test_a_remembered_slot_without_a_capture_picture_is_listed_as_null(self):
        """Capture-set review E1: a look changes only the slots it lists, so a slot this editor remembers that holds no NAM
        capture now (another IR) is listed as null (the model's picture, as before); a slot it does not remember is not
        listed at all (it keeps its picture on the Floor)."""
        class Remembered:
            def slots(self):
                return [[3, 'Room IR', None], [9, 'Deluxe Reverb', 'ab' * 32]]
        store = floor_send.store_contents(FakeLibrary(self.root), Remembered(), {})
        slots = store['nam']['slots']
        self.assertEqual(set(slots), {'3', '9'})
        self.assertIsNone(slots['3'])
        self.assertIsInstance(slots['9'], dict)
        self.assertEqual(set(floor_send.slot_shas(store)), {'9'})
        self.assertEqual(floor_send.store_contents(FakeLibrary(self.root), FakeMemory(), {})['nam']['slots'], {})

    def listed(self, entries):
        """The store's last whole LIST of this launch, as the launcher hands it over (floor_store.set_store_list)."""
        floor_store.set_store_list(lambda: entries)
        self.addCleanup(floor_store.set_store_list, None)

    def store_floor(self):
        """A library whose captures the Floor's store holds (one of each kind, as the store's last LIST left the records),
        and a Floor memory with two of them still remembered in User IR slots."""
        import capture_icons
        ids = capture_icons.known_icons()
        on = lambda idx: {'idx': idx, 'state': 'on-floor'}                  # noqa: E731
        entries = {'a' * 64: {'name': 'Klon Full', 'icon': ids[0], 'floorStore': on(5)},
                   'b' * 64: {'name': 'Deluxe Lite', 'icon': ids[1], 'floorLite': {'original': on(7)}},
                   'c' * 64: {'name': 'Plexi', 'icon': ids[2], 'floorLite': {'light16': on(9)}},
                   'd' * 64: {'name': 'Tweed', 'icon': ids[3], 'floorLite': {'light14': on(11)}},
                   'e' * 64: {'name': 'Fuzz', 'icon': ids[4], 'floorLite': {'pedal': on(13)}},
                   'f' * 64: {'name': 'Waiting', 'icon': ids[5], 'floorStore': {'state': 'queued'}}}   # (no number yet)

        class Library(FakeLibrary):
            def entries(self):
                return entries

        class Remembered:
            def slots(self):
                return [[3, 'Klon Full', 'ab' * 32], [9, 'Deluxe Reverb', 'cd' * 32]]
        return Library(self.root), Remembered(), {'a' * 64: 5, 'b' * 64: 7, 'c' * 64: 9, 'd' * 64: 11, 'e' * 64: 13}, entries

    def test_on_a_floor_with_a_store_the_capture_pictures_go_by_store_number(self):
        """A Floor with a capture store plays every NAM block from it, so nam.slots is keyed by the store Model number for
        every kind (Full, Lite, Lite 16, Lite 14, Pedal); every other number is null, the old IR-slot keys too."""
        library, memory, numbers, entries = self.store_floor()
        # (once the store's LIST of this launch is known: it shows the library's numbers and nothing else;
        # test_store_pictures_unknown has the numbers no library capture holds, and the look before any LIST)
        self.listed([floor_capture_store.StoreEntry(idx=n, cid=bytes([n]) * 16) for n in numbers.values()])
        store = floor_send.store_contents(library, memory, {'floorStoreSeen': True})
        slots = store['nam']['slots']
        self.assertEqual(set(slots), {str(n) for n in range(1, 129)})
        self.assertEqual({k for k, v in slots.items() if v is not None}, {str(n) for n in numbers.values()})
        for identity, number in numbers.items():
            value = slots[str(number)]
            shown = value.get('ident') or Path(value['picture']).stem
            self.assertEqual(shown, entries[identity]['icon'])
        self.assertIsNone(slots['3'])                   # (an IR slot an earlier look named: cleared)
        self.assertIsNone(slots['20'])                  # (a store number no library capture holds: another tool's)
        self.assertEqual(store['nam']['preset_ids'], [380])
        self.assertEqual(set(store['nam']) - {'set'}, {'preset_ids', 'slots'})

    def test_on_a_floor_without_a_store_the_capture_pictures_stay_by_ir_slot(self):
        library, memory, _, _ = self.store_floor()
        today = floor_send.store_contents(FakeLibrary(self.root), memory, {})
        self.assertEqual(set(today['nam']['slots']), {'3', '9'})
        for settings in ({}, {'floorStoreSeen': False}):
            self.assertEqual(floor_send.store_contents(library, memory, settings), today)

    def test_a_change_between_ir_slots_and_store_numbers_is_a_look_to_apply(self):
        library, memory, _, _ = self.store_floor()
        sent = {'captures': {'set': {'id': 'x', 'version': 1, 'ids': ['a']}}}
        ir = floor_send.store_contents(library, memory, {})
        store = floor_send.store_contents(library, memory, {'floorStoreSeen': True})
        self.assertNotEqual(floor_send.look_hash(ir, sent), floor_send.look_hash(store, sent))
        self.assertEqual(floor_send.look_hash(store, sent),
                         floor_send.look_hash(floor_send.store_contents(library, memory, {'floorStoreSeen': True}), sent))

    def test_the_same_pictures_by_store_number_are_still_a_look_to_apply(self):
        """After a Lite migration a capture is at the store number of its old IR slot, with the same picture: the change
        of keys is still a look to apply (it clears every other number)."""
        class Library(FakeLibrary):
            def entries(self):
                return {'b' * 64: {'name': 'Deluxe Reverb', 'floorLite': {'original': {'idx': 9, 'state': 'on-floor'}}}}

        class Remembered:
            def slots(self):
                return [[9, 'Deluxe Reverb', 'cd' * 32]]
        sent = {'captures': {'set': {'id': 'x', 'version': 1, 'ids': ['a']}}}
        self.listed([floor_capture_store.StoreEntry(idx=9, cid=b'\x09' * 16, name='Deluxe Reverb', kind=2, layers=0)])
        ir = floor_send.store_contents(Library(self.root), Remembered(), {})
        store = floor_send.store_contents(Library(self.root), Remembered(), {'floorStoreSeen': True})
        self.assertEqual(floor_send.slot_shas(ir), floor_send.slot_shas(store))
        self.assertNotEqual(floor_send.look_hash(ir, sent), floor_send.look_hash(store, sent))

    def test_a_look_waits_until_it_is_applied(self):
        lib = FakeLibrary(self.root)
        settings = {'floorLook': {'assign': {'default': 'studio', 'category': {}}}}
        (self.root / floor_send.SENT_FILE).write_text(json.dumps({'written': '2026-12-02T20:00:00', 'pictures': 428,
                                                                  'scenes': ['a', 'b'], 'models_dir': 'x/models-named'}))
        state = floor_send.floor_state(lib, FakeMemory(), settings)
        self.assertTrue(state['pending'])
        self.assertEqual(state['sent']['gear'], 'real')
        floor_send.mark_applied(floor_send.store_contents(lib, FakeMemory(), settings), self.root)
        self.assertFalse(floor_send.floor_state(lib, FakeMemory(), settings)['pending'])
        settings['floorLook']['assign']['default'] = 'space'
        self.assertTrue(floor_send.floor_state(lib, FakeMemory(), settings)['pending'])

    def _pack(self, variant, extra=()):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w') as z:
            z.writestr(f'{variant}/amp_one.png', b'png one')
            z.writestr(f'{variant}/amp_two.png', b'png two')
            for name in extra:
                z.writestr(name, b'nope')
        return buffer.getvalue()

    def _download(self, data, digest, settings=None):
        class Reply(io.BytesIO):
            headers = {'Content-Length': str(len(data))}

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        art = self.root / 'art'
        saved = {}
        files = {'named': ('real-gear-named.zip', digest, len(data))}
        with mock.patch.object(floor_send, 'ART_DIR', art), mock.patch.object(floor_send, 'ART_FILES', files), \
                mock.patch.object(floor_send, '_open_asset', return_value=Reply(data)), \
                mock.patch('nam_catalog.save_setting', side_effect=lambda k, v: saved.update({k: v})),                 mock.patch.object(floor_send, '_settings', return_value=dict(settings or {})):
            seen = []
            result = floor_send.download_pack('named', lambda *a: seen.append(a))
        return art, saved, seen, result

    def test_the_pack_is_checked_unzipped_and_chosen(self):
        data = self._pack('named', extra=('../evil.png', 'named/../../evil2.png', 'readme.txt', 'other/x.png'))
        art, saved, seen, (folder, count) = self._download(data, hashlib.sha256(data).hexdigest())
        self.assertEqual(folder, art / 'named')
        self.assertEqual(count, 2)
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ['amp_one.png', 'amp_two.png'])
        self.assertFalse((self.root / 'evil.png').exists() or (art / 'evil2.png').exists())
        # where the pack is; Show gear as is kept as it was (an older file gets the choice it already meant)
        self.assertEqual(saved, {'showGearAs': 'helix-3d', 'realGearArt': {'folder': str(art), 'variant': 'named'}})
        self.assertEqual(seen[-1][:2], (len(data), len(data)))
        self.assertFalse(any(art.glob('*.part')))

    def test_a_download_does_not_change_show_gear_as(self):
        data = self._pack('named')
        art, saved, _, _ = self._download(data, hashlib.sha256(data).hexdigest(),
                                          {'showGearAs': 'real-3d', 'realNames': True, 'realGearArt': {'folder': 'x', 'variant': 'plain'}})
        self.assertEqual(saved, {'realGearArt': {'folder': str(art), 'variant': 'plain'}})

    def test_a_download_that_comes_out_wrong_is_refused(self):
        data = self._pack('named')
        with self.assertRaises(floor_send.SendError):
            self._download(data, '0' * 64)
        self.assertFalse((self.root / 'art' / 'named').exists())

    def test_a_missing_pack_says_what_to_do(self):
        import urllib.error
        error = urllib.error.HTTPError('u', 404, 'Not Found', {}, None)
        with mock.patch('urllib.request.urlopen', side_effect=error), mock.patch.object(floor_send, '_token', return_value=None):
            with self.assertRaises(floor_send.SendError) as raised:
                floor_send._open_asset('real-gear-named.zip')
        self.assertIn("unzip the pack yourself", str(raised.exception))

    def test_the_tools_lines_come_back_as_events(self):
        script = self.root / 'fake_tool.py'
        script.write_text('import json\nprint("noise")\nprint(json.dumps({"event": "progress", "done": 1, "total": 2}))\n'
                          'print(json.dumps({"event": "done", "message": "ok"}))\n', encoding='utf-8')
        events = []
        with mock.patch.object(floor_send, 'tool_command', return_value=[sys.executable, str(script)]):
            last = floor_send.run_tool('send', 'a', 'b', on_event=events.append, settings={})
        self.assertEqual(last['event'], 'done')
        self.assertEqual([e['event'] for e in events], ['progress', 'done'])

    def test_a_tool_that_dies_is_an_error(self):
        script = self.root / 'fake_tool.py'
        script.write_text('import sys\nsys.exit(5)\n', encoding='utf-8')
        with mock.patch.object(floor_send, 'tool_command', return_value=[sys.executable, str(script)]):
            last = floor_send.run_tool('look', 'a', 'b', settings={})
        self.assertEqual(last['event'], 'error')

    def test_the_tools_are_found_next_to_the_editor_or_where_settings_say(self):
        tools = self.root / 'hx-unbound-floor'
        (tools / 'helix-floor' / 'floor' / 'auto').mkdir(parents=True)
        (tools / 'helix-floor' / 'floor' / 'auto' / 'floor_look.py').write_text('')
        self.assertEqual(floor_send.tools_root({'floorTools': str(tools)}), tools.resolve())
        live = self.root / 'x.hxf.live.json'
        live.write_text('{}')
        self.assertEqual(floor_send.live_json({'floorLiveJson': str(live)}), live)

    def test_floor_tools_older_than_this_editor_are_not_used(self):
        """Capture-set review X1: Floor tools from before the capture set read no nam.set, so a send of this editor's file
        would run 30 minutes and put no capture picture on the Floor; tools from #48 unlink the slots a look leaves out.
        Either is "run setup.ps1 again" (which updates the checkout), never a send or a look."""
        tools = self.root / 'hx-unbound-floor'
        (tools / 'helix-floor' / 'floor' / 'auto').mkdir(parents=True)
        (tools / 'helix-floor' / 'floor' / 'auto' / 'floor_look.py').write_text('')
        store_input = tools / 'helix-floor' / 'floor' / 'store_input.py'
        settings = {'floorTools': str(tools)}
        lib = FakeLibrary(self.root)
        (self.root / floor_send.SENT_FILE).write_text(json.dumps({'written': '2026-12-02T20:00:00', 'scenes': ['a']}))
        for text, contract in (('FORMAT = 1\n', 0),                                          # before #48 (37bfc61)
                               ('FORMAT = 1\n    out["nam_set"] = None\n', 1),               # #48
                               ('FORMAT = 1\nCONTRACT = 2\n    out["nam_set"] = None\n', 2)):
            store_input.write_text(text, encoding='utf-8')
            self.assertEqual(floor_send.tools_contract(tools), contract)
            with mock.patch.object(floor_send, 'live_json', return_value=self.root / 'x.live.json'), \
                    mock.patch.object(floor_send, 'hx_edit_res', return_value=self.root), \
                    mock.patch.object(floor_send, 'run_tool') as tool:
                ready, missing = floor_send.readiness(settings)
                self.assertEqual(floor_send.tools_current(settings), contract >= floor_send.TOOLS_CONTRACT)
                if contract >= floor_send.TOOLS_CONTRACT:
                    self.assertFalse(any('Floor tools' in m for m in missing), missing)
                    continue
                self.assertFalse(ready)
                self.assertTrue(any('older than it: run setup.ps1 again' in m for m in missing), missing)
                with self.assertRaises(floor_send.SendError) as said:
                    floor_send.start_window('send', lib, FakeMemory(), [], settings)
                self.assertIn('run setup.ps1 again', str(said.exception))
                self.assertIsNone(floor_send.apply_look(lib, FakeMemory(), settings))        # (not at start or close)
                tool.assert_not_called()
        self.assertEqual(floor_send.tools_contract(self.root / 'nothing here'), 0)

    def _close_look(self, look_event, paint):
        """apply_look as the close runs it after the live look showed a draft: the tool's calls, and its event."""
        lib = FakeLibrary(self.root)
        (self.root / floor_send.SENT_FILE).write_text(json.dumps({'written': '2026-12-15T11:00:00', 'scenes': ['a']}))
        calls = []

        def run_tool(action, store, record, **more):
            calls.append((action, more.get('command')))
            return look_event if action == 'look' else {'event': 'painted', 'how': 'all'}
        with mock.patch.object(floor_send, 'readiness', return_value=(True, [])), \
                mock.patch.object(floor_send, 'store_contents', return_value={}), \
                mock.patch.object(floor_send, 'floor_state', return_value={'pending': False}), \
                mock.patch.object(floor_send, 'draft_on_floor', return_value='saved-draft'), \
                mock.patch.object(floor_send, 'look_store', side_effect=lambda store, sent: store), \
                mock.patch.object(floor_send, 'store_packs', return_value={}), \
                mock.patch.object(floor_send, 'missing_slots', return_value=None), \
                mock.patch.object(floor_send, 'mark_applied'), mock.patch.object(floor_send, 'note_look'), \
                mock.patch.object(floor_send, 'note_draft'), \
                mock.patch.object(floor_send, 'tools_root', return_value=self.root / 'tools'), \
                mock.patch.object(floor_send, 'tools_contract', return_value=7), \
                mock.patch.object(floor_send, 'run_tool', side_effect=run_tool):
            event = floor_send.apply_look(lib, FakeMemory(), {}, paint=paint)
        return calls, event

    def test_the_close_paints_the_floor_after_putting_the_saved_look_back(self):
        """E#71: the close's look put the saved look back in RAM and the Floor kept showing the live look's draft until
        something redrew Focus View. At the close a paint follows, the live look's own (settings "livePaint")."""
        calls, event = self._close_look({'event': 'look', 'ram': 'live'}, paint=True)
        self.assertEqual([action for action, _ in calls], ['look', 'paint'])
        self.assertEqual(calls[1][1][-4:], ['paint', '--paint', 'all', '--json'])
        self.assertEqual(event['painted'], 'all')

    def test_no_paint_unless_asked_or_when_the_look_did_not_reach_ram(self):
        calls, event = self._close_look({'event': 'look', 'ram': 'live'}, paint=False)   # (the start: HX Edit draws next)
        self.assertEqual([action for action, _ in calls], ['look'])
        self.assertNotIn('painted', event)
        calls, _ = self._close_look({'event': 'look', 'ram': 'next-open'}, paint=True)
        self.assertEqual([action for action, _ in calls], ['look'])
        calls, _ = self._close_look({'event': 'error', 'message': 'no Floor'}, paint=True)
        self.assertEqual([action for action, _ in calls], ['look'])

    def test_a_paint_follows_livepaint_and_says_when_it_failed(self):
        with mock.patch.object(floor_send, 'tools_root', return_value=self.root / 'tools'), \
                mock.patch.object(floor_send, 'tools_contract', return_value=7), \
                mock.patch.object(floor_send, 'run_tool') as tool:
            self.assertIsNone(floor_send.paint_floor({'livePaint': 'off'}))
            tool.assert_not_called()
            tool.return_value = {'event': 'painted', 'how': 'layer'}
            self.assertEqual(floor_send.paint_floor({'livePaint': 'layer'}), {'event': 'painted', 'how': 'layer'})
            self.assertEqual(tool.call_args.kwargs['command'][-4:], ['paint', '--paint', 'layer', '--json'])
        with mock.patch.object(floor_send, 'paint_floor', return_value={'event': 'error', 'message': 'gone'}):
            _, event = self._close_look({'event': 'look', 'ram': 'live'}, paint=True)
        self.assertIs(event['painted'], False)

    def test_setup_updates_floor_tools_older_than_this_editor(self):
        """setup.ps1 used to skip an existing hx-unbound-floor checkout: now it brings one older than the commit this
        editor was tested with ($FloorToolsCommit) up to it (tests/test_setup_floor_tools.py runs it)."""
        setup = (floor_send.ROOT / 'setup.ps1').read_text(encoding='utf-8')
        self.assertRegex(setup, r"(?m)^\$FloorToolsCommit = '[0-9a-f]{40}'$")
        self.assertIn('merge-base --is-ancestor $FloorToolsCommit HEAD', setup)
        self.assertIn('git -C $FloorTools merge --quiet --ff-only $FloorToolsCommit', setup)


if __name__ == '__main__':
    unittest.main()
