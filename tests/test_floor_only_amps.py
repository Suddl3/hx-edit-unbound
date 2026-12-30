"""Amps the Floor holds as versions only and this library does not know (a new PC, another library): their names, the
block's panel and Version row, the picker and amp per snapshot. Seen on a Floor 2026-12-23: "Nothing at number 100"
for a number that played."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT))

import capture_icons                                                # noqa: E402
import floor_amps                                                   # noqa: E402
import floor_capture_store as fcs                                   # noqa: E402
from test_amp_damaged import Base, store                            # noqa: E402
from test_floor_amps import FIRMWARE                                # noqa: E402

FAR = 0x0BADCAFE


class NamesTests(Base):
    def setUp(self):
        super().setUp()
        for i, version in enumerate(('original', 'light16', 'light14')):
            store(self.floor, 101, version, amp=FAR, cid=bytes([0x71 + i]) * 16)
        self.client_ = self.client()
        self.summary = self.client_.summary().data

    def names(self, known=(), names=None):
        return fcs.amp_names(self.client_, self.summary, known, names)

    def test_an_amp_the_library_does_not_know_gets_the_floors_name(self):
        listed = {e.amp: e.name for e in self.client_.list_region().data if e.amp}
        self.assertTrue(listed[FAR])
        self.assertEqual(self.names(), {FAR: listed[FAR]})
        view = floor_amps.amps_view(self.library, FIRMWARE, self.summary, self.client_.list().data, names=self.names())
        self.assertEqual(view['numbers']['101'], {'id': None, 'name': listed[FAR], 'what': 'unknown', 'amp': f'{FAR:08x}',
                         'icon': capture_icons.pick(listed[FAR]), 'gear': capture_icons.gear_of(listed[FAR]) or ''})
        self.assertEqual(view['held']['101'], ['original', 'light16', 'light14'])

    def test_nothing_is_asked_when_every_amp_is_known(self):
        before = self.client_.requests
        self.assertEqual(self.names(known={FAR}), {})
        self.assertEqual(self.names(names={FAR: 'Mine'}), {FAR: 'Mine'})
        self.assertEqual(self.client_.requests, before)

    def test_an_amp_of_the_library_keeps_the_librarys_name(self):
        self.sent(self.a, 5, ['original'])
        summary = self.client().summary().data
        amp = summary[5][1]
        view = floor_amps.amps_view(self.library, FIRMWARE, summary, None, names={amp: 'The Floor says this', FAR: 'Far'})
        self.assertEqual(view['numbers']['5']['name'], self.library.entries()[self.a]['name'])
        self.assertEqual(view['numbers']['101']['name'], 'Far')
        self.assertNotIn('icon', view['numbers']['5'])                           # (the library's row has its picture)

    def test_its_picture_and_kind_come_from_the_floors_name(self):
        name = 'MES DRECF RD Gain2 BAL O 872412'
        spot = floor_amps.amps_view(self.library, FIRMWARE, self.summary, None, names={FAR: name})['numbers']['101']
        self.assertEqual((spot['icon'], spot['gear']), ('diamond_plate_head', 'amp'))
        unnamed = floor_amps.amps_view(self.library, FIRMWARE, self.summary, None)['numbers']['101']
        self.assertNotIn('icon', unnamed)                                        # (no name, no guess: the plain drawing)

    def test_a_list_that_failed_changes_nothing(self):
        class Broken:
            def list_region(self):
                return fcs.StoreResult(False, 'failed', 'no')
        self.assertEqual(fcs.amp_names(Broken(), self.summary, (), {1: 'One'}), {1: 'One'})


AMPS_VIEW = {'shown': True, 'read': True, 'rows': {'lib': {'num': 7, 'versions': {'original': {'state': 'floor'}}}},
             'numbers': {'7': {'id': 'lib', 'name': 'Mine', 'what': 'amp'},
                         '9': {'id': None, 'name': 'Old one', 'what': 'unknown'},
                         '100': {'id': None, 'name': 'Only here', 'what': 'unknown', 'icon': 'diamond_plate_head', 'gear': 'amp'},
                         '101': {'id': None, 'name': 'Far amp', 'what': 'unknown'},
                         '102': {'id': None, 'name': '', 'what': 'damaged'}},
             'held': {'7': ['original'], '9': ['original'], '100': ['original'], '101': ['original', 'light16', 'light14']}}
SLOTS = {'state': 'read', 'lite': True, 'slots': [{'idx': 9, 'name': 'Old one', 'variant': 'original', 'state': 'ok'}]}


def node(code):
    program = (f"const A = require({json.dumps(str(ROOT / 'amp_send.js'))});"
               f"const amps = {json.dumps(AMPS_VIEW)}, slots = {json.dumps(SLOTS)}, rows = [{{id: 'lib', name: 'Mine'}}];"
               "const list = A.ampFloorList(slots, amps);"
               "const on = (model, slot) => A.ampOnBlock(amps, rows, {model, slot, dsp: 0, id: 'block0'}, list);"
               f"console.log(JSON.stringify({code}))")
    done = subprocess.run(['node', '-e', program], capture_output=True, text=True, encoding='utf-8', timeout=60)
    if done.returncode:
        raise AssertionError(done.stderr[-1500:])
    return json.loads(done.stdout)


class PageTests(unittest.TestCase):
    def test_the_list_gains_only_the_amps_nobody_else_names(self):
        got = node("list.slots.map(x => [x.idx, x.variant, x.name])")
        self.assertEqual(got, [[9, 'original', 'Old one'], [100, 'original', 'Only here'], [101, 'original', 'Far amp'],
                               [101, 'light16', 'Far amp'], [101, 'light14', 'Far amp']])
        self.assertEqual(node('slots.slots.length'), 1)                          # (the store's own pages: as they were)

    def test_the_panel_names_it_and_says_it_plays(self):
        got = node("(({name, state, missing, floorOnly}) => ({name, state, missing, floorOnly}))(on('HD2_AmpNAMLite', 100))")
        self.assertEqual(got, {'name': 'Only here', 'state': 'floor', 'missing': False, 'floorOnly': True})

    def test_a_block_whose_version_is_not_there_is_told_so_not_nothing(self):
        got = node("(({name, state, missing, amp}) => ({name, state, missing, l16: amp.versions.light16.state, a2: amp.versions.original.state}))(on('HD2_AmpNAMLite16', 100))")
        self.assertEqual(got, {'name': 'Only here', 'state': 'absent', 'missing': True, 'l16': 'absent', 'a2': 'floor'})
        self.assertEqual(node("on('HD2_AmpNAMLite', 55).name"), 'Number 55')     # (truly empty: as before)
        self.assertEqual(node("on('HD2_AmpNAMLite', 55).floorOnly === undefined"), True)

    def test_the_version_row_offers_what_the_floor_holds(self):
        got = node("A.ampVersionChoices(on('HD2_AmpNAMLite', 101), {block: {model: 'HD2_AmpNAMLite', slot: 101, dsp: 0, id: 'block0'}, blocks: []})"
                   ".segments.map(s => [s.v, s.current, s.can])")
        self.assertEqual(got, [['original', True, False], ['light16', False, True], ['light14', False, True], ['full', False, False]])

    def test_the_block_has_the_picture_picked_from_its_name(self):
        look = "(({icon, gear}) => [icon, gear])"
        self.assertEqual(node(look + "(on('HD2_AmpNAMLite', 100))"), ['diamond_plate_head', 'amp'])
        self.assertEqual(node(look + "(on('HD2_AmpNAMLite16', 100))"), ['diamond_plate_head', 'amp'])   # (no Lite 16 there)
        self.assertEqual(node(look + "(on('HD2_AmpNAMLite', 101))"), ['', ''])   # (none sent: the plain drawing, as before)

    def test_a_library_amp_is_untouched(self):
        self.assertEqual(node("[on('HD2_AmpNAMLite', 7).id, on('HD2_AmpNAMLite', 7).state, on('HD2_AmpNAMLite', 7).name]"), ['lib', 'floor', 'Mine'])


if __name__ == '__main__':
    unittest.main()
