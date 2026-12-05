"""A TONE3000 preview when the preset has no NAM block (Batch 2 rules sheet, rows 4 and 5; leftovers 2026-12-04,
item 11): where the preview block goes, what is switched off while you listen, and the words when no DSP has room.
The rules only (workbench_layout.js); no HX Edit, device or browser."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

LAYOUT = Path(__file__).resolve().parents[1] / 'src' / 'workbench_layout.js'
NODE = shutil.which('node')
ROOMY = [{'used': 2000, 'budget': 9000}, {'used': 1000, 'budget': 9000}]
NEED = 4320   # (48% of a DSP: what HX Edit needs free for a NAM block, live 2026-11-26)


def blocks(*kinds, dsp=0):
    return [{'dsp': dsp, 'id': f'block{n}', 'lane': 0, 'place': n, 'kind': kind, 'enabled': True}
            for n, kind in enumerate(kinds) if kind]


@unittest.skipUnless(NODE, 'Node.js is not installed')
class PreviewBlockTests(unittest.TestCase):
    def plan(self, chain, gear='amp', dsp=ROOMY, need=NEED):
        source = (f'const L = require({json.dumps(str(LAYOUT))});'
                  f'console.log(JSON.stringify(L.workbenchPreviewBlock({json.dumps(chain)}, {json.dumps(dsp)}, {need}, '
                  f'{json.dumps(gear)})));')
        done = subprocess.run([NODE, '-e', source], capture_output=True, text=True, check=True, timeout=10)
        return json.loads(done.stdout)

    def test_an_empty_preset_gets_the_block_on_path_1(self):
        p = self.plan([])
        self.assertEqual(p['add'], {'dsp': 0, 'lane': 0, 'place': 0, 'before': True})
        self.assertEqual(p['off'], [])
        self.assertIn('Playing on a preview block, Path 1.', p['words'])

    def test_an_amp_tone_goes_before_the_amp_which_is_switched_off(self):
        chain = blocks('dynamics', None, 'amp', 'cab')          # Comp, (free), Amp, Cab
        p = self.plan(chain)
        self.assertEqual(p['add'], {'dsp': 0, 'lane': 0, 'place': 1, 'before': True})
        self.assertEqual(p['off'], [{'dsp': 0, 'id': 'block2'}])
        self.assertIn('your amp is off while you listen', p['words'])

    def test_a_pedal_tone_leaves_the_amp_on(self):
        p = self.plan(blocks(None, 'amp', 'cab'), gear='pedal')
        self.assertEqual(p['add']['place'], 0)
        self.assertEqual(p['off'], [])

    def test_an_amp_and_cab_tone_switches_the_cab_off_too(self):
        p = self.plan(blocks(None, 'amp', 'cab'), gear='full-rig')
        self.assertEqual(p['off'], [{'dsp': 0, 'id': 'block1'}, {'dsp': 0, 'id': 'block2'}])
        self.assertIn('your amp and cab are off', p['words'])

    def test_no_free_place_before_the_amp_takes_the_first_after_it(self):
        p = self.plan(blocks('amp', 'cab'))
        self.assertEqual(p['add'], {'dsp': 0, 'lane': 0, 'place': 2, 'before': False})

    def test_an_amp_already_off_is_left_alone(self):
        chain = blocks(None, 'amp')
        chain[0]['enabled'] = False
        self.assertEqual(self.plan(chain)['off'], [])

    def test_the_other_dsp_when_the_amps_is_full(self):
        p = self.plan(blocks(None, 'amp'), dsp=[{'used': 8000, 'budget': 9000}, {'used': 0, 'budget': 9000}])
        self.assertEqual(p['add'], {'dsp': 1, 'lane': 0, 'place': 0, 'before': True})
        self.assertIn('Path 2', p['words'])

    def test_no_room_on_either_dsp_changes_nothing_and_says_why(self):
        full = [{'used': 8000, 'budget': 9000}, {'used': 7000, 'budget': 9000}]
        p = self.plan(blocks('amp', 'reverb', 'delay'), dsp=full)
        self.assertIsNone(p['add'])
        self.assertEqual(p['off'], [])
        self.assertIn('Not enough room on DSP 1 or 2 for a preview block', p['words'])
        self.assertIn('keep the tone on this PC or load it on the Floor', p['words'])

    def test_no_dsp_reading_is_no_room(self):
        self.assertIsNone(self.plan([], dsp=[])['add'])


if __name__ == '__main__':
    unittest.main()
