"""The NAM workflow pass (E1-E7 of the 2026-12-17 test notes), as the Workbench draws it: drawn by Edge headless with
made-up data (workbench_edge). Set HX_WORKFLOW_PICTURES=1 to also save the pictures to workbench_edge.PICTURES."""
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from workbench_edge import EDGE, PICTURES, Page  # noqa: E402

SAVE = os.environ.get('HX_WORKFLOW_PICTURES') == '1'

# The TONE3000 tray after Select Tone on a store Floor: the tone plays (a store preview) and its card has Stop and one
# Put on Floor per version, with long names, at the tray's own width (356 px)
TRAY = r"""
feedCatalog();
const id = 'a'.repeat(64);
receive({type: 'library', library: {rows: [{id, name: 'Two-Rock Classic Reverb Signature 100 – Clean Channel (long name)', gear: 'amp', gearLabel: 'Amp', icon: '',
  floorModels: {}, floorLite: {}}], floorStore: {state: 'ready', words: '', live: true, lite: {state: 'ready'},
  variants: {original: {state: 'ready'}, light16: {state: 'ready'}, light14: {state: 'ready'}, pedal: {state: 'ready'}}},
  storeSlots: {state: 'read', lite: true, nextFree: 117, free: 12}}});
feedState([nb(0, 'block1', 'HD2_AmpNAMLite', 1, {slot: 12}), nb(0, 'block2', 'HD2_DelaySimple', 2)]);
setView('open', 'tone');
const ready = {state: 'ready', words: ''};
receive({type: 'session', kind: 'tone', data: {trial: 1, tray: [{key: '10:20', state: 'ready', trial: 1, kept: true, libId: id,
  name: 'Two-Rock Classic Reverb Signature 100 – Clean Channel (long name)', icon: ''}],
  choices: [{dsp: 0, id: 'block1', name: 'NAM A2 Lite'}], target: {dsp: 0, id: 'block1'}, preview: true, bound: true,
  tone: {title: 'Two-Rock Classic Reverb Signature 100', profiles: []}, keptVersions: ['light16', 'light14', 'pedal'],
  full: {state: 'ready', words: '', live: true, shown: true, lite: ready, variants: {original: ready, light16: ready, light14: ready, pedal: ready},
    nextFree: 117, listRead: true}, said: 'Previewing from Model 128 of the Floor’s capture store. Nothing is saved yet.', busy: false}});
setTimeout(() => {
  const tray = document.querySelector('.tray'), list = tray && tray.querySelector('.list'), card = tray && tray.querySelector('.np');
  const buttons = card ? [...card.querySelectorAll('button')] : [];
  done({tray: box(tray), card: box(card), list: box(list), trayOver: overflows(tray), listOver: overflows(list),
        buttons: buttons.map(b => [b.textContent, box(b), overflows(b)])});
}, 500);
"""


@unittest.skipUnless(EDGE, 'Microsoft Edge is not installed (the page is drawn by it headless)')
class ToneTrayFitTests(unittest.TestCase):
    """E4 (layout): after Select Tone the tray has no horizontal scroll bar; its buttons wrap or stack."""

    @classmethod
    def setUpClass(cls):
        cls.page = Page(TRAY)

    @classmethod
    def tearDownClass(cls):
        cls.page.close()

    def test_no_sideways_scroll_and_every_button_inside(self):
        for size in ((1366, 768), (1100, 700)):
            with self.subTest(size=size):
                got = self.page.facts('workbench', size)
                self.assertEqual(got['errors'], [])
                self.assertTrue(got['card'], 'no playing card')
                self.assertFalse(got['trayOver'], got)
                self.assertFalse(got['listOver'], got)
                self.assertGreaterEqual(len(got['buttons']), 4)
                for name, where, over in got['buttons']:
                    self.assertFalse(over, name)
                    self.assertLessEqual(where[2], got['list'][2] + 0.5, name)
                    self.assertGreaterEqual(where[0], got['list'][0] - 0.5, name)
        if SAVE:
            self.page.picture(PICTURES / 'tone-tray-after-select.png')


if __name__ == '__main__':
    unittest.main()
