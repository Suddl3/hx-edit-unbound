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



# The block picker on a store Floor (E1, E2): a "+" of path 1 picked, or a blank NAM A2 Full's Change capture
PICKER = r"""
const kind = (location.hash.slice(1).split('/')[1]) || 'place';
feedCatalog({lists: [
  {name: 'Distortion', tint: [230, 120, 60], folders: [{name: 'Mono', models: ['HD2_DelaySimple']}]},
  {name: 'NAM', tint: [127, 102, 255], folders: [{name: 'Mono', models: ['HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal']}]},
  {name: 'NAM Full', tint: [127, 102, 255], folders: [{name: 'Mono', models: ['HD2_AmpNAMA2Full']}]}]});
const id = 'b'.repeat(64);
const slots = kind === 'blankfull' ? [{idx: 3, id, name: 'Copper Lead', variant: 'original', state: 'ok'}]
  : [{idx: 3, id, name: 'Copper Lead', variant: 'original', state: 'ok'}, {idx: 4, id, name: 'Copper Lead', variant: 'full', state: 'ok'}];
receive({type: 'library', library: {rows: [{id, name: 'Copper Lead', gear: 'amp', icon: ''}],
  floorStore: {state: 'ready', words: '', live: true, lite: {state: 'ready'}, variants: {}},
  storeSlots: {state: 'read', lite: true, slots}}});
const blocks = kind === 'pedal' ? [nb(0, 'block1', 'HD2_AmpNAMPedal', 0, {slot: 3}), nb(0, 'block2', 'HD2_DelaySimple', 1)]
  : kind === 'blankfull' ? [nb(0, 'block1', 'HD2_AmpNAMA2Full', 0, {fullModel: 0})]
  : [nb(0, 'block2', 'HD2_DelaySimple', 0)];
feedState(blocks);
if (kind === 'blankfull') { receive({type: 'state', state: Object.assign({}, state, {selected: {dsp: 0, id: 'block1'}})}); openPicker('captures'); }
else openPlacePicker(0, 0, 3);
setTimeout(() => {
  const namRow = [...document.querySelectorAll('#insp .pcats button')].find(b => b.textContent.startsWith('NAM captures'));
  if (kind !== 'blankfull' && namRow) namRow.click();
}, 200);
setTimeout(() => {
  const panel = document.querySelector('#insp');
  const cats = [...panel.querySelectorAll('.pcats button')].map(b => b.textContent);
  const items = [...panel.querySelectorAll('.cards > *')].map(e => [e.tagName, e.textContent, e.classList.contains('full'), e.title || '']);
  done({cats, items});
}, 500);
"""


@unittest.skipUnless(EDGE, 'Microsoft Edge is not installed (the page is drawn by it headless)')
class PickerTests(unittest.TestCase):
    """E1, E2: no NAM Full category above the divider; an "Empty NAM block" group first under NAM captures; a blank NAM
    A2 Full's Change capture is no dead end."""

    @classmethod
    def setUpClass(cls):
        cls.page = Page(PICKER)

    @classmethod
    def tearDownClass(cls):
        cls.page.close()

    def test_a_place_on_path_1(self):
        got = self.page.facts('workbench/place')
        self.assertEqual(got['errors'], [])
        self.assertNotIn('NAM Full', got['cats'])
        self.assertIn('NAM', got['cats'])
        items = got['items']
        self.assertEqual(items[0][:2], ['H6', 'Empty NAM block'])
        names = [i[1] for i in items[1:6]]
        for name in ('NAM A2 Lite', 'NAM Lite 16', 'NAM Lite 14', 'NAM Pedal', 'NAM A2 Full'):
            self.assertTrue(any(name in n for n in names), (name, names))
        full = next(i for i in items[1:6] if 'NAM A2 Full' in i[1])
        self.assertFalse(full[2], full)                                     # (path 2 empty, no Pedal: it can go)
        self.assertIn('DSP 2', full[1])                                     # (its cost: 1% + DSP 2)
        self.assertEqual(items[6][:2], ['H6', 'NAM Amp'])                   # (then the captures)
        if SAVE:
            self.page.picture(PICTURES / 'picker-nam-section.png', 'workbench/place')

    def test_a_pedal_in_the_preset_greys_the_full_with_why(self):
        got = self.page.facts('workbench/pedal')
        self.assertEqual(got['errors'], [])
        full = next(i for i in got['items'] if 'NAM A2 Full' in i[1])
        self.assertTrue(full[2])
        self.assertIn('No NAM A2 Full beside a NAM Pedal', full[3])

    def test_a_blank_full_with_no_full_capture_is_no_dead_end(self):
        got = self.page.facts('workbench/blankfull')
        self.assertEqual(got['errors'], [])
        words = [i[1] for i in got['items']]
        self.assertTrue(words[0].startswith('No Full capture in the Floor’s capture store yet'), words)
        self.assertEqual(words[1:], ['Browse TONE3000', 'Open the NAM library'])
        if SAVE:
            self.page.picture(PICTURES / 'picker-blank-full.png', 'workbench/blankfull')


if __name__ == '__main__':
    unittest.main()
