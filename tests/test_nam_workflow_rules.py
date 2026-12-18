"""The NAM workflow pass's own rules (workbench_layout.js), run in node: the picker's "Empty NAM block" group (E1) and
where the TONE3000 tray's "Add a NAM A2 Lite block and preview here" puts the block (E4)."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_focus_view import NODE, run_js as _run_js  # noqa: E402


def run_js(files, expression):
    """test_focus_view.run_js, its answer in plain ASCII (its curly quotes escaped: the console's code page drops them)."""
    return json.loads(_run_js(files, f'JSON.stringify({expression}).replace(/[\\u0080-\\uffff]/g, c => "\\\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"))'))

FULL, PEDAL, LITE = 'HD2_AmpNAMA2Full', 'HD2_AmpNAMPedal', 'HD2_AmpNAMLite'
MODELS = {LITE: {'name': 'NAM A2 Lite'}, 'HD2_AmpNAMLite16': {'name': 'NAM Lite 16'}, 'HD2_AmpNAMLite14': {'name': 'NAM Lite 14'},
          PEDAL: {'name': 'NAM Pedal'}, FULL: {'name': 'NAM A2 Full'}}
NAM = [LITE, PEDAL, 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14']


def block(dsp, place, model, lane=0):
    return {'dsp': dsp, 'id': f'block{place + 8 * lane}', 'model': model, 'position': place, 'path': lane}


@unittest.skipUnless(NODE, 'node is not installed')
class EmptyNamTests(unittest.TestCase):
    def empty(self, target, blocks, models=MODELS, nam=NAM):
        return run_js(['workbench_layout.js'], f'workbenchEmptyNamBlocks({json.dumps(target)}, {json.dumps(blocks)}, '
                                               f'{json.dumps(models)}, {json.dumps(nam)})')

    def test_the_order_and_only_what_the_firmware_has(self):
        got = self.empty({'dsp': 0, 'lane': 0, 'place': 2}, [])
        self.assertEqual([b['name'] for b in got], ['NAM A2 Lite', 'NAM Lite 16', 'NAM Lite 14', 'NAM Pedal', 'NAM A2 Full'])
        self.assertTrue(all(b['why'] == '' for b in got))
        no_full = {k: v for k, v in MODELS.items() if k != FULL}
        self.assertEqual([b['symbol'] for b in self.empty({'dsp': 0, 'lane': 0, 'place': 2}, [], no_full, [LITE, PEDAL])], [LITE, PEDAL])

    def test_the_rules_said(self):
        why = lambda target, blocks, symbol: next(b['why'] for b in self.empty(target, blocks) if b['symbol'] == symbol)
        place = {'dsp': 0, 'lane': 0, 'place': 2}
        self.assertIn('beside a NAM Pedal', why(place, [block(0, 0, PEDAL)], FULL))
        self.assertIn('Path 2 must be empty', why(place, [block(1, 0, 'HD2_DelaySimple')], FULL))
        self.assertIn('one per preset', why(place, [block(0, 0, FULL)], FULL))
        self.assertIn('the Floor refuses it', why(place, [block(0, 0, FULL)], PEDAL))
        self.assertIn('goes on path 1', why({'dsp': 1, 'lane': 0, 'place': 2}, [], FULL))
        self.assertIn('a \u201c+\u201d of path 1', why(block(0, 0, LITE), [block(0, 0, LITE)], FULL))
        # (the Full itself, picked: its own card is the one in use, not refused; a Pedal beside it is)
        full = block(0, 0, FULL)
        self.assertEqual(why(full, [full], FULL), '')


@unittest.skipUnless(NODE, 'node is not installed')
class ToneAddPlaceTests(unittest.TestCase):
    def place(self, blocks, picked=None, free=60, need=36):
        return run_js(['workbench_layout.js'], f'workbenchToneAddPlace({json.dumps(blocks)}, {json.dumps(picked)}, {free}, {need}, 75)')

    def test_the_first_free_place_of_path_1(self):
        self.assertEqual(self.place([block(0, 0, 'x'), block(0, 1, 'x'), block(1, 2, 'x')]), {'dsp': 0, 'lane': 0, 'place': 2})

    def test_the_plus_picked_on_path_1(self):
        self.assertEqual(self.place([block(0, 0, 'x')], {'dsp': 0, 'lane': 1, 'place': 5}), {'dsp': 0, 'lane': 1, 'place': 5})
        # (a "+" picked on path 2: path 1's first free place all the same)
        self.assertEqual(self.place([block(0, 0, 'x')], {'dsp': 1, 'lane': 0, 'place': 5}), {'dsp': 0, 'lane': 0, 'place': 1})

    def test_no_room_or_no_place_is_said(self):
        self.assertIn('DSP 1 has no room', self.place([], None, 30, 36)['why'])
        self.assertIn('no free place', self.place([block(0, p, 'x') for p in range(8)])['why'])



@unittest.skipUnless(NODE, 'node is not installed')
class FullInPlaceTests(unittest.TestCase):
    """E6: why the selected NAM block may not become a NAM A2 Full in place."""
    def why(self, target, blocks, models=MODELS):
        return run_js(['workbench_layout.js'], f'workbenchFullInPlaceWhy({json.dumps(target)}, {json.dumps(blocks)}, {json.dumps(models)})')

    def test_the_rules(self):
        lite = block(0, 0, LITE)
        self.assertEqual(self.why(lite, [lite]), '')
        self.assertEqual(self.why(lite, [lite, block(0, 1, LITE)]), '')                     # (one Lite beside it)
        self.assertIn('takes only one beside it', self.why(lite, [lite, block(0, 1, LITE), block(0, 2, LITE)]))
        self.assertIn('remove the NAM Pedal first', self.why(lite, [lite, block(0, 1, PEDAL)]))
        self.assertIn('does not become a NAM A2 Full', self.why(block(0, 0, PEDAL), [block(0, 0, PEDAL)]))
        self.assertIn('one per preset', self.why(lite, [lite, block(0, 1, FULL)]))
        self.assertIn('Path 2 must be empty', self.why(lite, [lite, block(1, 0, LITE)]))
        self.assertIn('goes on path 1', self.why(block(1, 0, LITE), [block(1, 0, LITE)]))
        self.assertIn('no NAM A2 Full block', self.why(lite, [lite], {LITE: {'name': 'NAM A2 Lite'}}))


if __name__ == '__main__':
    unittest.main()
