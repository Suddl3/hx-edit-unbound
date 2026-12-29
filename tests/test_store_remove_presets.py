"""Remove from Floor of a capture in the Floor's store, while presets play its number: a preset whose NAM block (of a kind
that plays the capture) is on Model N, in a block or a snapshot, would go silent, so the remove is refused and the
presets are named, as Remove from Floor of an IR slot is refused while a preset uses the slot. Only the presets opened
in this editor are known (the record of opened presets keeps the store numbers each plays); the loaded one is read live.
No device, no HX Edit: the Floor and the script are fakes, the preset scan runs in node."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_capture_store as fcs  # noqa: E402
import floor_firmware  # noqa: E402
from floor_firmware import FloorFirmware, FloorStore  # noqa: E402
from floor_memory import FloorMemory  # noqa: E402
import floor_lite_store as fls  # noqa: E402
import floor_store_live as live  # noqa: E402
from floor_store_live import LiveStore  # noqa: E402
from nam_library import Library, store_key  # noqa: E402

from test_floor_capture_store import STORE  # noqa: E402
from test_floor_store_live import READY, FakeFloor, FakeScript  # noqa: E402
from test_floor_store_queue import add, converter  # noqa: E402
from test_lite_store_client import LITE_READY, LiteFloor  # noqa: E402
from test_lite_store_library import payload  # noqa: E402

NODE = shutil.which('node')
NOBODY = {'state': 'known', 'presets': [], 'beside': 0}
ALL = ['HD2_AmpNAMA2Full', 'HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal']


class Harness(unittest.TestCase):
    """A capture on the Floor's store (Model 1) and a click of Remove from Floor through the live sender."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(Path(self.folder.name, 'lib'))
        self.a = add(self.library, 1)
        self.floor = FakeFloor()
        self.script = FakeScript(self.floor)
        self.users, self.asked, self.said = [dict(NOBODY)], [], []

    def exports(self, name, *args):
        if name == 'floor_store_status':
            return {'ready': True}
        if name == 'floor_store_pause':
            return True
        if name == 'floor_store_users':
            self.asked.append(args)
            answer = self.users[0] if len(self.users) == 1 else self.users.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return dict(answer)
        return self.script(*args)

    def store(self, ready=True):
        store = LiveStore(self.exports)
        if ready:
            store.note({'type': 'floorStoreLive', 'event': 'ready'})
        return store

    def click(self, store, action='send', identity=None, firmware=READY):
        convert = converter()
        with patch.object(fcs, '_default_convert', lambda path, timeout: convert(path)):
            thread = live.click(store, self.library, identity or self.a, action, firmware, self.said.append)
            thread.join(30)
        self.assertFalse(thread.is_alive())
        return self.library.floor_record(identity or self.a)

    def kept(self, words):
        """Refused: said, nothing sent to the Floor, the row as it was (on the Floor at Model 1), nothing left queued."""
        held = self.library.floor_record(self.a)
        self.assertEqual(self.said[-1], words)
        self.assertEqual(sorted(self.floor.files), [1])
        self.assertEqual((held['state'], held['idx']), ('on-floor', 1))
        self.assertNotIn('queued', held)
        self.assertNotIn('message', held)
        self.assertEqual(self.library.floor_queue(), [])


class FullRemoveTests(Harness):
    def test_a_capture_no_preset_plays_comes_off(self):
        store = self.store()
        self.click(store)
        self.assertEqual(self.asked, [])                                        # (a send asks nothing)
        self.assertIsNone(self.click(store, 'remove'))
        self.assertEqual(self.asked, [(1, 'full')])
        self.assertEqual(self.said[-1], 'Removed from the Floor')
        self.assertEqual(self.floor.files, {})

    def test_opened_presets_that_play_it_keep_it_there_and_are_named(self):
        store = self.store()
        self.click(store)
        self.users = [{'state': 'known', 'presets': ['003 Clean', '012 Lead'], 'beside': 0}]
        self.click(store, 'remove')
        self.kept('Model 1 is used by 003 Clean and 1 more. Nothing was removed. If you replaced those presets, open each once, '
                  'then try again.')
        self.users = [{'state': 'known', 'presets': ['030 New Preset (as saved)'], 'beside': 0}]
        self.click(store, 'remove')
        self.kept('Model 1 is used by 030 New Preset (as saved). Nothing was removed. If you replaced that preset, open it once, '
                  'then try again.')

    def test_the_preset_being_edited_that_plays_it_unsaved_keeps_it_there(self):
        store = self.store()
        self.click(store)
        for answer in ({'state': 'known', 'presets': [], 'beside': 0, 'editing': 1},
                       {'state': 'unknown', 'reason': 'no-header', 'editing': 2}):
            with self.subTest(answer=answer):
                self.users = [answer]
                self.click(store, 'remove')
                self.kept("The preset you're editing uses Model 1 (unsaved). Change or delete that block first.")

    def test_the_loaded_preset_that_plays_it_keeps_it_there(self):
        store = self.store()
        self.click(store)
        self.users = [{'state': 'known', 'presets': [], 'beside': 2}]
        self.click(store, 'remove')
        self.kept('The loaded preset uses Model 1. Nothing was removed.')

    def test_not_known_keeps_it_there(self):
        store = self.store()
        self.click(store)
        self.users = [{'state': 'unknown', 'reason': 'unread-preset', 'preset': '007 Odd'}]
        self.click(store, 'remove')
        self.kept('Could not tell whether 007 Odd uses Model 1. Nothing was removed.')
        self.users = [RuntimeError('no such export')]                         # (a script that cannot say)
        self.click(store, 'remove')
        self.kept('Could not tell whether a preset uses Model 1. Nothing was removed.')

    def test_a_preset_being_read_is_asked_again(self):
        store = self.store()
        self.click(store)
        self.users = [{'state': 'unknown', 'reason': 'preset-busy'}, dict(NOBODY)]
        with patch.object(live, 'USERS_STEP', 0.01):
            self.assertIsNone(self.click(store, 'remove'))
        self.assertEqual(self.asked, [(1, 'full'), (1, 'full')])
        self.assertEqual(self.floor.files, {})

    def test_a_remove_queued_for_the_close_is_asked_first_too(self):
        self.click(self.store())
        store = self.store(ready=False)                                         # (the live sender is not in place)
        self.users = [{'state': 'known', 'presets': ['003 Clean'], 'beside': 0}]
        self.click(store, 'remove')
        self.kept('Model 1 is used by 003 Clean. Nothing was removed. If you replaced that preset, open it once, then try again.')
        self.users = [dict(NOBODY)]
        held = self.click(store, 'remove')
        self.assertEqual(held['queued'], 'remove')                              # (no preset plays it: it waits for the close)

    def test_a_capture_on_the_floor_whose_number_is_not_known_waits_for_the_store_to_be_read(self):
        for ready in (True, False):
            with self.subTest(live=ready):
                self.click(self.store())
                store = self.store(ready=ready)
                self.asked.clear()
                with patch.object(LiveStore, 'store_numbers', lambda *args: ()):
                    self.click(store, 'remove')
                self.kept("Read the Floor's store first (open Floor slots), then remove.")
                self.assertEqual(self.asked, [])

    def test_a_waiting_send_taken_back_asks_nothing(self):
        store = self.store(ready=False)
        self.click(store)                                                       # queued, never on the Floor
        self.click(store, 'remove')
        self.assertEqual(self.asked, [])
        self.assertEqual(self.library.floor_queue(), [])


class NotPlayedHereTests(Harness):
    def test_a_version_no_block_of_this_floor_plays_from_the_store_is_not_asked_about(self):
        self.assertFalse(live.played_here(READY, 'original'))                  # (a Full-only store: Lite blocks play IR slots)
        self.assertFalse(live.played_here(READY, None))
        self.assertTrue(live.played_here(READY, 'full'))
        self.assertTrue(live.played_here(LITE_READY, 'light14'))
        store = self.store()
        self.assertIsNone(store.number_refusal(4, 'original', READY))
        self.assertIsNone(store.users_refusal(self.library, store_key(self.a, 'original'), READY))
        self.assertEqual(self.asked, [])


class LiteRemoveTests(Harness):
    """A Light 16 version in the store: the presets asked about are those whose blocks play it (namView.storeUsers)."""

    def setUp(self):
        super().setUp()
        light = Path(self.folder.name, 'l.nam')
        light.write_bytes(b'{}')
        self.library.add_version(self.a, 'light16', light)
        self.key = store_key(self.a, 'light16')
        self.floor = LiteFloor()
        self.script = FakeScript(self.floor)

    def click_lite(self, store, action):
        with patch.object(fls, 'payload_from_file', lambda path, variant, **kw: fls.marked(payload(seed=8), variant)):
            thread = live.click(store, self.library, self.key, action, LITE_READY, self.said.append)
            thread.join(30)
        self.assertFalse(thread.is_alive())
        return self.library.floor_record(self.key)

    def test_its_number_and_version_are_asked_and_a_preset_on_it_keeps_it(self):
        store = self.store()
        self.assertEqual(self.click_lite(store, 'send')['idx'], 1)
        self.users = [{'state': 'known', 'presets': ['005 Crunch'], 'beside': 0}]
        held = self.click_lite(store, 'remove')
        self.assertEqual(self.asked, [(1, 'light16')])
        self.assertEqual(self.said[-1], 'Model 1 is used by 005 Crunch. Nothing was removed. If you replaced that preset, '
                         'open it once, then try again.')
        self.assertEqual((held['state'], held['idx']), ('on-floor', 1))
        self.assertEqual(sorted(self.floor.files), [1])
        self.users = [dict(NOBODY)]
        self.assertIsNone(self.click_lite(store, 'remove'))
        self.assertEqual(self.floor.files, {})

    def test_the_numbers_are_the_records_and_the_lists(self):
        store = self.store()
        self.click_lite(store, 'send')
        self.assertEqual(store.store_numbers(self.library, self.key), (1,))
        listed = store.listed[0]
        store.listed = [listed, fcs.StoreEntry(idx=7, cid=listed.cid, kind=listed.kind, layers=listed.layers),
                        fcs.StoreEntry(idx=9, cid=listed.cid, kind=fcs.KIND_FULL)]       # (another kind: not this file)
        self.assertEqual(store.store_numbers(self.library, self.key), (1, 7))
        self.assertEqual(store.store_numbers(self.library, store_key(self.a, 'light14')), ())   # never stored


def js(name, source):
    if name.isupper():
        return re.search(rf'^const {name} = .*?;$', source, re.S | re.M).group(0)
    return re.search(rf'^function {name}\(.*?^}}$', source, re.S | re.M).group(0)


@unittest.skipUnless(NODE, 'Node.js is not installed')
class PresetScanTests(unittest.TestCase):
    """nam_view's store scan: the numbers each NAM block of a preset plays (its Model, and snapshot values of it), and who
    plays a number with a block that plays the version removed."""

    TREE = {'global': {}, 'globalNodes': {'snapshot1': {'controllers': {'dsp1': {'block0': {'Index': {'@value': 9}}}}}},
            'dsp0': {'block0': {'@model': 'HD2_AmpNAMLite', 'Index': 5}, 'block1': {'@model': 'HD2_AmpNAMA2Full', 'Index': 5},
                     'block2': {'@model': 'HD2_AmpNAMPedal', 'Index': 128}},
            'dsp1': {'block0': {'@model': 'HD2_AmpNAMLite16', 'Index': 3},
                     'block1': {'@model': 'HD2_ImpulseResponse1024', 'Index': 7}}}
    HEADER = {'setlist': 3, 'preset': 30, 'name': 'New Preset'}

    def run_js(self, expression):
        source = (ROOT / 'nam_view.js').read_text(encoding='utf-8')
        code = '\n'.join(js(name, source) for name in (
            'STORE_BLOCK_PLAYS', 'storeModelsOf', 'presetIrSlotsLenient', 'presetStoreNumbers', 'storeModelsPlaying',
            'storeRecordUses', 'presetLabel', 'slotRefsBeside', 'storeUsersOf', 'editStoreUses'))
        run = subprocess.run(['node', '-e', code + f'\nconsole.log(JSON.stringify({expression}));'], capture_output=True,
                             text=True, encoding='utf-8', timeout=15)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        return json.loads(run.stdout)

    def test_the_numbers_each_block_plays(self):
        tree = json.dumps(self.TREE)
        self.assertEqual(self.run_js(f'presetStoreNumbers({tree}, {json.dumps(ALL)})'),
                         {'HD2_AmpNAMA2Full': [5], 'HD2_AmpNAMLite': [5], 'HD2_AmpNAMLite16': [3, 9], 'HD2_AmpNAMPedal': [128]})
        # (a Floor whose Lite blocks play IR slots: only the blocks whose Model is a store number there)
        self.assertEqual(self.run_js(f"presetStoreNumbers({tree}, ['HD2_AmpNAMA2Full', 'HD2_AmpNAMPedal', 'HD2_Junk'])"),
                         {'HD2_AmpNAMA2Full': [5], 'HD2_AmpNAMPedal': [128]})
        self.assertEqual(self.run_js(f'presetStoreNumbers({tree}, undefined)'), {})

    def test_the_blocks_and_versions_are_the_store_contracts(self):
        from floor_store_contract import BLOCK_VARIANTS
        plays = self.run_js('STORE_BLOCK_PLAYS')
        self.assertEqual({block: tuple(versions) for block, versions in plays.items()}, BLOCK_VARIANTS)

    def test_the_blocks_of_the_edit_buffer_on_the_number(self):
        chain = {0: {'block0': {'@model': 'HD2_AmpNAMLite', 'Index': 5}, 'block3': {'@model': 'HD2_AmpNAMLite16', 'Index': 5},
                     'block15': {'@model': 'HD2_AmpNAMA2FullStereo', 'Index': 5.0}},
                 1: {'block1': {'@model': 'HD2_AmpNAMPedal', 'Index': 5}, 'block2': {'@model': 'HD2_ImpulseResponse1024', 'Index': 5}}}
        peek = f'((c => (dsp, place, key) => (c[dsp] && c[dsp][place] || {{}})[key])({json.dumps(chain)}))'
        self.assertEqual(self.run_js(f"editStoreUses({peek}, 5, storeModelsPlaying('light16', {json.dumps(ALL)}))"), 2)
        self.assertEqual(self.run_js(f"editStoreUses({peek}, 5, storeModelsPlaying('full', {json.dumps(ALL)}))"), 1)
        self.assertEqual(self.run_js(f"editStoreUses({peek}, 5, storeModelsPlaying('pedal', {json.dumps(ALL)}))"), 1)
        self.assertEqual(self.run_js(f"editStoreUses({peek}, 6, storeModelsPlaying('light16', {json.dumps(ALL)}))"), 0)
        self.assertEqual(self.run_js(f"editStoreUses(() => {{ throw new Error('gone'); }}, 5, ['HD2_AmpNAMLite'])"), 0)

    def test_the_blocks_that_play_a_version(self):
        self.assertEqual(self.run_js(f"storeModelsPlaying('light14', {json.dumps(ALL)})"),
                         ['HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14'])
        self.assertEqual(self.run_js(f"storeModelsPlaying('full', {json.dumps(ALL)})"), ['HD2_AmpNAMA2Full'])
        self.assertEqual(self.run_js("storeModelsPlaying('original', ['HD2_AmpNAMA2Full', 'HD2_AmpNAMPedal'])"), [])

    def users(self, number, variant, entries=(), tree=None, saved=None):
        tree = self.TREE if tree is None else tree
        return self.run_js(f"storeUsersOf({number}, storeModelsPlaying({json.dumps(variant)}, {json.dumps(ALL)}), "
                           f"{json.dumps(self.HEADER)}, {json.dumps(list(entries))}, {json.dumps(tree)}, "
                           f"{json.dumps(saved)}, 'preset-busy')")

    def test_the_loaded_preset_on_the_number(self):
        self.assertEqual(self.users(9, 'light16'), {'state': 'known', 'presets': [], 'beside': 1})    # a snapshot
        self.assertEqual(self.users(5, 'original'), {'state': 'known', 'presets': [], 'beside': 1})
        self.assertEqual(self.users(5, 'full'), {'state': 'known', 'presets': [], 'beside': 1})
        self.assertEqual(self.users(128, 'pedal'), {'state': 'known', 'presets': [], 'beside': 1})
        # a block of another kind on the number does not play the capture there
        self.assertEqual(self.users(5, 'pedal'), {'state': 'known', 'presets': [], 'beside': 0})
        self.assertEqual(self.users(3, 'original'), {'state': 'known', 'presets': [], 'beside': 0})
        self.assertEqual(self.users(7, 'original'), {'state': 'known', 'presets': [], 'beside': 0})      # an IR block

    def test_the_opened_presets_on_the_number(self):
        entries = [['3:12', {'setlist': 3, 'preset': 12, 'name': 'Bass Pre', 'slots': [], 'store': {'HD2_AmpNAMLite': [20]}}],
                   ['1:4', {'setlist': 1, 'preset': 4, 'name': 'Live', 'slots': [], 'store': {'HD2_AmpNAMLite16': [20]}}],
                   ['3:8', {'setlist': 3, 'preset': 8, 'name': 'Old', 'slots': [20]}],              # (recorded before)
                   ['3:9', {'setlist': 3, 'preset': 9, 'name': 'Pedal', 'slots': [], 'store': {'HD2_AmpNAMPedal': [20]}}],
                   ['3:30', {'setlist': 3, 'preset': 30, 'name': 'New Preset', 'slots': [], 'store': {'HD2_AmpNAMLite': [20]}}]]
        self.assertEqual(self.users(20, 'light16', entries),
                         {'state': 'known', 'presets': ['004 Live (another setlist)', '012 Bass Pre'], 'beside': 0})
        self.assertEqual(self.users(20, 'original', entries), {'state': 'known', 'presets': ['012 Bass Pre'], 'beside': 0})
        self.assertEqual(self.users(20, 'full', entries), {'state': 'known', 'presets': [], 'beside': 0})
        unread = entries + [['3:7', {'setlist': 3, 'preset': 7, 'name': 'Odd', 'slots': None, 'store': None}]]
        self.assertEqual(self.users(20, 'full', unread), {'state': 'unknown', 'reason': 'unread-preset', 'preset': '007 Odd'})

    def test_the_loaded_preset_as_saved_and_unread(self):
        saved = {'key': '3:30', 'store': {'HD2_AmpNAMLite': [20]}}
        self.assertEqual(self.users(20, 'original', saved=saved),
                         {'state': 'known', 'presets': ['030 New Preset (as saved)'], 'beside': 0})
        self.assertEqual(self.users(20, 'original', saved={**saved, 'key': '3:31'}),
                         {'state': 'known', 'presets': [], 'beside': 0})
        self.assertEqual(self.users(20, 'original', tree=0), {'state': 'unknown', 'reason': 'preset-busy'})


@unittest.skipUnless(NODE, 'Node.js is not installed')
class LoadedPresetRecordTests(unittest.TestCase):
    """nam_view presetStoreRecord / storeSaveRead and the starting memory: what the record of the loaded preset keeps
    through an unsaved edit, a load of another preset and a save, run in node with HX Edit's reads stubbed."""

    def test_load_edit_discard_and_save(self):
        source = (ROOT / 'nam_view.js').read_text(encoding='utf-8')
        glue = source[source.index('  // The store numbers of the loaded preset for its record'):
                      source.index('  // --- Version slots at save time')]
        start = source[source.index('  // (a Floor with a store: the store numbers each opened preset plays'):
                       source.index('  let storeSaved = null;')]
        tops = '\n'.join(js(name, source) for name in ('STORE_BLOCK_PLAYS', 'storeModelsOf', 'presetIrSlotsLenient',
                                                        'presetStoreNumbers'))
        code = tops + r'''
const assert = require('node:assert/strict');
const storeModels = ['HD2_AmpNAMLite', 'HD2_AmpNAMA2Full'];
const presetUses = new Map([['3:12', {setlist: 3, preset: 12, name: 'Old', slots: []}],
                            ['3:13', {setlist: 3, preset: 13, name: 'Two', slots: []}]]);
const profile = {presetStores: [[3, 12, {HD2_AmpNAMLite: [4]}], [3, 13, null], [3, 99, {HD2_AmpNAMLite: [1]}]]};
''' + start + r'''
let storeSaved = null, roundSavedAt = 0, current = null;
const sent = [];
const send = message => sent.push(message);
const readCurrentPreset = () => current ? {tree: current} : {reason: 'preset-busy'};
const tree = n => ({global: {}, globalNodes: {}, dsp0: {block0: {'@model': 'HD2_AmpNAMLite', Index: n}}, dsp1: {}});
''' + glue + r'''
assert.deepEqual(presetUses.get('3:12').store, {HD2_AmpNAMLite: [4]});        // the starting memory
assert.equal(presetUses.get('3:13').store, null);
assert.equal(presetUses.has('3:99'), false);
assert.equal(presetStoreRecord('3:30', null), null);                           // not read
const A = {setlist: 3, preset: 30, name: 'A', slots: []};
presetUses.set('3:30', {...A, store: presetStoreRecord('3:30', tree(5))});     // loaded on 5
assert.deepEqual(presetUses.get('3:30').store, {HD2_AmpNAMLite: [5]});
presetUses.set('3:30', {...A, store: presetStoreRecord('3:30', tree(8))});     // edited to 8, not saved
assert.deepEqual(presetUses.get('3:30').store, {HD2_AmpNAMLite: [5, 8]});
storeSaved.since -= 10;
const B = presetStoreRecord('3:31', tree(1));                                  // another preset loaded: A as saved
assert.deepEqual(B, {HD2_AmpNAMLite: [1]});
assert.deepEqual(presetUses.get('3:30').store, {HD2_AmpNAMLite: [5]});
assert.deepEqual(sent.map(m => [m.preset, m.store]), [[30, {HD2_AmpNAMLite: [5]}]]);
presetUses.set('3:31', {setlist: 3, preset: 31, name: 'B', slots: [], store: B});
presetUses.set('3:31', {setlist: 3, preset: 31, name: 'B', slots: [], store: presetStoreRecord('3:31', tree(2))});
assert.deepEqual(presetUses.get('3:31').store, {HD2_AmpNAMLite: [1, 2]});
current = tree(2);
storeSaveRead('3:31');                                                         // saved on 2: 1 is no longer kept
assert.deepEqual(presetUses.get('3:31').store, {HD2_AmpNAMLite: [2]});
assert.deepEqual(storeSaved.store, {HD2_AmpNAMLite: [2]});
// a save that was not read (roundSavedAt after the last read): the record left keeps both
presetUses.set('3:31', {setlist: 3, preset: 31, name: 'B', slots: [], store: presetStoreRecord('3:31', tree(6))});
roundSavedAt = Date.now() + 1000;
presetStoreRecord('3:32', tree(3));
assert.deepEqual(presetUses.get('3:31').store, {HD2_AmpNAMLite: [2, 6]});
console.log('ok');
'''
        run = subprocess.run(['node'], input=code, capture_output=True, text=True, encoding='utf-8', timeout=15)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


class RecordTests(unittest.TestCase):
    """The record of opened presets keeps the store numbers each plays (a Floor with a store), between launches."""

    def test_store_numbers_are_kept_beside_the_slots(self):
        with tempfile.TemporaryDirectory() as folder:
            memory = FloorMemory(folder)
            memory.receive({'type': 'presetUsage', 'setlist': 3, 'preset': 12, 'name': 'Bass Pre', 'slots': [9],
                            'store': {'HD2_AmpNAMLite': [20, 5, 20], 'HD2_AmpNAMA2Full': [128], 'HD2_AmpNAMPedal': []}})
            memory.receive({'type': 'presetUsage', 'setlist': 3, 'preset': 7, 'name': 'Odd', 'slots': None, 'store': None})
            memory.receive({'type': 'presetUsage', 'setlist': 3, 'preset': 30, 'name': 'Plain', 'slots': [4]})
            for bad in ({'HD2_AmpNAMLite': [129]}, {'HD2_AmpNAMLite': [0]}, {'Other': [3]}, {'HD2_AmpNAMLite': 'x'}, [3]):
                memory.receive({'type': 'presetUsage', 'setlist': 3, 'preset': 40, 'name': 'Bad', 'slots': [], 'store': bad})
            again = FloorMemory(folder)
            self.assertEqual(again.presets(), [[3, 7, 'Odd', None], [3, 12, 'Bass Pre', [9]], [3, 30, 'Plain', [4]]])
            self.assertEqual(again.preset_stores(), [[3, 7, None],
                                                     [3, 12, {'HD2_AmpNAMA2Full': [128], 'HD2_AmpNAMLite': [5, 20]}]])

    def test_the_blocks_whose_model_is_a_store_number(self):
        pedal = FloorFirmware(store=FloorStore(fmt=2, n=128, lo=1, hi=128, layout=STORE.layout, vmap=STORE.vmap,
                                               put_max=960, kinds=(1, 3)), full=True, engine=True, source='floor',
                              pedal=True)
        self.assertEqual(floor_firmware.store_models(LITE_READY), tuple(
            ['HD2_AmpNAMA2Full', 'HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal']))
        self.assertEqual(floor_firmware.store_models(pedal), ('HD2_AmpNAMA2Full', 'HD2_AmpNAMPedal'))
        self.assertEqual(floor_firmware.store_models(READY), ('HD2_AmpNAMA2Full',))
        self.assertEqual(floor_firmware.store_models(FloorFirmware(source='floor')), ())        # no store: nothing asked
        self.assertEqual(floor_firmware.store_models(None), ())


class WiringTests(unittest.TestCase):
    def test_the_launcher_gives_the_script_the_store_blocks_and_the_record(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("options['storeModels'] = list(floor_firmware.store_models(FLOOR_SEEN))", launcher)
        self.assertIn('presetStores=memory.preset_stores()', launcher)
        view = (ROOT / 'nam_view.js').read_text(encoding='utf-8')
        self.assertIn('const storeModels = storeModelsOf(profile.storeModels);', view)
        self.assertIn('if (storeModels.length) entry.store = presetStoreRecord(key, tree);', view)  # (none: as before)
        self.assertIn('    storeSaveRead(key);\n', view)                                          # a save's numbers
        self.assertIn('    storeUsers(number, variant, peek = null) {', view)
        self.assertIn('editBuffer: () => presetEditor,', view)
        self.assertIn('namView.storeUsers(number, variant, (dsp, place, key) => targetBinding.peekValue(', launcher)

    def test_the_script_answers_who_plays_a_number(self):
        script = (ROOT / 'floor_store_live.js').read_text(encoding='utf-8')
        code = script + '''
const without = floorStoreLiveExports(() => null);
const withUsers = floorStoreLiveExports(() => null, (number, variant) => ({state: 'known', presets: [variant + number], beside: 0}));
console.log(JSON.stringify([without.floorStoreUsers(4, 'full'), withUsers.floorStoreUsers(4, 'pedal')]));'''
        if not NODE:
            self.skipTest('Node.js is not installed')
        run = subprocess.run(['node', '-e', code], capture_output=True, text=True, encoding='utf-8', timeout=15)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        self.assertEqual(json.loads(run.stdout.strip().splitlines()[-1]),
                         [{'state': 'unknown', 'reason': 'no-view'}, {'state': 'known', 'presets': ['pedal4'], 'beside': 0}])


if __name__ == '__main__':
    unittest.main()
