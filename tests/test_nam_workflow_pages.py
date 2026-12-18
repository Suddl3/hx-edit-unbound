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
receive({type: 'dsp', dsp: [{used: 12, budget: 75}, {used: 0, budget: 75}]});
if (kind === 'blankfull') { receive({type: 'state', state: Object.assign({}, state, {selected: {dsp: 0, id: 'block1'}})}); openPicker('captures'); }
else openPlacePicker(0, 0, 3);
setTimeout(() => {
  const namRow = [...document.querySelectorAll('#insp .pcats button')].find(b => b.textContent.startsWith('NAM captures'));
  if (kind !== 'blankfull' && namRow) namRow.click();
}, 200);
setTimeout(() => {
  const panel = document.querySelector('#insp');
  const cats = [...panel.querySelectorAll('.pcats button')].map(b => b.textContent);
  const items = [...panel.querySelectorAll('.cards > *')].map(e => [e.tagName, e.textContent, e.classList.contains('full'), e.title || '',
    (e.querySelector('.eng') || {}).textContent || '', e.querySelectorAll('img, svg').length]);
  const browse = [...panel.querySelectorAll('.cards > .tonego')][0];
  if (['browse', 'tonerefused'].includes(kind) && browse) browse.click();
  const lite = [...panel.querySelectorAll('.cards > *')].find(e => e.textContent.includes('NAM A2 Lite') && !e.classList.contains('tonego'));   // (its badge comes first)
  if (kind === 'refused' && lite) lite.click();
  let after = null;
  if (['refused', 'tonerefused'].includes(kind)) {
    const adding = () => (document.querySelector('#insp') || {}).textContent || '';
    const tray = () => (document.querySelector('.tray') || {}).textContent || '';
    const before = {panel: adding().includes('Adding NAM A2 Lite'), tray: tray().includes('Adding a NAM A2 Lite block'), toneAdd: !!toneAdd};
    // (focus_view.checked_add refused it: the launcher's notice)
    receive({type: 'notice', text: 'That block could not be added there. Nothing was changed.'});
    after = {before, panel: adding().includes('Adding NAM A2 Lite'), tray: tray().includes('Adding a NAM A2 Lite block'), toneAdd: !!toneAdd,
             toast: document.body.textContent.includes('could not be added there')};
  }
  done({cats, items, after, asked: typeof pending === 'object' && pending ? {action: pending.action, dsp: pending.dsp, lane: pending.lane, place: pending.place, symbol: pending.symbol} : null,
        toneAdd: !!toneAdd, view: view.full || view.half || view.drawer || ''});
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
        self.assertFalse(any(c == 'NAM' for c in got['cats']), got['cats'])        # (one NAM section: under the divider)
        items = got['items']
        self.assertEqual(items[0][:2], ['H6', 'Empty NAM block'])
        names = [i[1] for i in items[1:6]]
        for name, badge in (('NAM A2 Lite', 'Lite'), ('NAM Lite 16', 'L16'), ('NAM Lite 14', 'L14'), ('NAM Pedal', 'Pedal'), ('NAM A2 Full', 'Full')):
            card = next(i for i in items[1:6] if name in i[1])
            self.assertEqual(card[4], badge, card)                          # (the version badge, as the capture cards)
            self.assertGreaterEqual(card[5], 1, card)                       # (a picture: the block's own, else the NAM drawing)
        full = next(i for i in items[1:6] if 'NAM A2 Full' in i[1])
        self.assertFalse(full[2], full)                                     # (path 2 empty, no Pedal: it can go)
        self.assertIn('DSP 2', full[1])                                     # (its cost: 1% + DSP 2)
        self.assertEqual(items[6][1], 'Browse TONE3000')                    # (beside them: E4)
        self.assertEqual(items[7][:2], ['H6', 'NAM Amp'])                   # (then the captures)
        if SAVE:
            self.page.picture(PICTURES / 'picker-nam-section.png', 'workbench/place')

    def test_browse_tone3000_adds_an_empty_nam_a2_lite_there_and_opens_tone3000(self):
        got = self.page.facts('workbench/browse')
        self.assertEqual(got['errors'], [])
        self.assertEqual(got['asked'], {'action': 'add', 'dsp': 0, 'lane': 0, 'place': 3, 'symbol': 'HD2_AmpNAMLite'})
        self.assertTrue(got['toneAdd'])
        self.assertEqual(got['view'], 'tone')

    def test_a_refused_empty_nam_add_never_leaves_the_card_waiting(self):
        got = self.page.facts('workbench/refused')
        self.assertEqual(got['errors'], [])
        self.assertTrue(got['after']['before']['panel'], got['after'])        # ("Adding NAM A2 Lite..." while asked)
        self.assertFalse(got['after']['panel'], got['after'])                 # (gone once the refusal is said)
        self.assertTrue(got['after']['toast'])

    def test_a_refused_tone3000_add_ends_the_trays_wait(self):
        got = self.page.facts('workbench/tonerefused')
        self.assertEqual(got['errors'], [])
        self.assertTrue(got['after']['before']['toneAdd'], got['after'])
        self.assertFalse(got['after']['toneAdd'], got['after'])
        self.assertFalse(got['after']['tray'], got['after'])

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



# The TONE3000 tray with no NAM block in the preset (E4): the offer in place of "add one", then the flow once HX Edit
# shows the block and the tray lists it (made-up readings, as HX Edit and tone_preview would send them)
NOBLOCK = r"""
const kind = (location.hash.slice(1).split('/')[1]) || 'offer';
feedCatalog();
feedState([nb(0, 'block1', 'HD2_DelaySimple', 0), nb(0, 'block2', 'HD2_DelaySimple', 1)]);
receive({type: 'dsp', dsp: [{used: 12, budget: 75}, {used: 0, budget: 75}]});
setView('open', 'tone');
const tray = extra => receive({type: 'session', kind: 'tone', data: Object.assign({trial: null, tray: [], choices: [], target: null, preview: false,
  bound: false, none: true, ask: false, tone: {title: 'Plexi Crunch', profiles: []}, said: '', busy: false, text: ''}, extra)});
tray({});
const asks = [];
setTimeout(() => {
  const go = document.querySelector('.tray .addnam');
  const facts = {offer: go ? go.textContent : null, disabled: go ? go.disabled : null,
                 words: [...document.querySelectorAll('.tray .plays .note2')].map(e => e.textContent)};
  if (kind === 'offer') { done(facts); return; }
  go.click();
  facts.asked = pending ? {action: pending.action, dsp: pending.dsp, lane: pending.lane, place: pending.place, symbol: pending.symbol} : null;
  // HX Edit shows the block (picked), then the tray lists it
  const added = nb(0, 'block3', 'HD2_AmpNAMLite', 2, {slot: 0});
  receive({type: 'state', state: Object.assign({}, state, {blocks: state.blocks.concat([added]), selected: {dsp: 0, id: 'block3'}})});
  facts.waiting = !!toneAdd;
  if (kind === 'other') tray({none: false, choices: [{dsp: 0, id: 'block3', name: 'NAM A2 Lite'}], target: {dsp: 0, id: 'block9'}});
  else tray({none: false, choices: [{dsp: 0, id: 'block3', name: 'NAM A2 Lite'}], target: {dsp: 0, id: 'block3'}, bound: true});
  facts.after = !!toneAdd;
  setTimeout(() => done(facts), 100);
}, 400);
"""


@unittest.skipUnless(EDGE, 'Microsoft Edge is not installed (the page is drawn by it headless)')
class ToneNoBlockTests(unittest.TestCase):
    """E4: with no NAM block the tray offers to add a NAM A2 Lite on path 1 and preview there."""

    @classmethod
    def setUpClass(cls):
        cls.page = Page(NOBLOCK)

    @classmethod
    def tearDownClass(cls):
        cls.page.close()

    def test_the_offer_says_where(self):
        got = self.page.facts('workbench/offer')
        self.assertEqual(got['errors'], [])
        self.assertEqual(got['offer'], 'Add a NAM A2 Lite block and preview here')
        self.assertFalse(got['disabled'])
        self.assertTrue(any('Path 1, place 3' in w for w in got['words']), got['words'])
        if SAVE:
            self.page.picture(PICTURES / 'tone-tray-no-block.png', 'workbench/offer')

    def test_the_add_then_the_preview_on_it(self):
        got = self.page.facts('workbench/flow')
        self.assertEqual(got['errors'], [])
        self.assertEqual(got['asked'], {'action': 'add', 'dsp': 0, 'lane': 0, 'place': 2, 'symbol': 'HD2_AmpNAMLite'})
        self.assertTrue(got['waiting'])          # (HX Edit shows it; the tray does not list it yet)
        self.assertFalse(got['after'])           # (listed, the target, bound: the tone picked is asked to play: done)

    def test_another_target_is_moved_to_it(self):
        got = self.page.facts('workbench/other')
        self.assertEqual(got['errors'], [])
        self.assertTrue(got['after'])            # (the target asked; it plays once tone_preview has it bound)



# "Put on Floor as Full" with a NAM block selected (E6): the Full sent, then that block made the Full once the store
# holds it sound; a rule that stops it said at the click. The page's asks kept (spy).
FULLCLICK = r"""
const kind = (location.hash.slice(1).split('/')[1]) || 'send';
feedCatalog({lists: [{name: 'Distortion', tint: [230, 120, 60], folders: [{name: 'Mono', models: ['HD2_DelaySimple']}]}]});
const id = 'c'.repeat(64);
const lib1 = slots => ({rows: [{id, name: 'Jet City', gear: 'amp', icon: '', floorModels: slots.length ? {full: 6} : {}}],
  floorStore: {state: 'ready', words: '', live: true, lite: {state: 'ready'}, variants: {}}, storeSlots: {state: 'read', lite: true, slots}});
receive({type: 'library', library: lib1([])});
const blocks = [nb(0, 'block1', 'HD2_AmpNAMLite', 0, {slot: 3})].concat(kind === 'pedal' ? [nb(0, 'block2', 'HD2_AmpNAMPedal', 1, {slot: 4})] : []);
feedState(blocks);
window.__asks.length = 0;
const toasts = [];
const shown = () => { const t = document.querySelector('#toast'); return t && !t.hidden ? t.textContent : ''; };
libAsk('storeSend', {id, name: 'Jet City'});
toasts.push(shown());
receive({type: 'library', library: lib1([{idx: 6, id, name: 'Jet City', variant: 'full', state: 'ok'}])});
setTimeout(() => done({asks: window.__asks.filter(a => ['library', 'capture'].includes(a.name)), toasts}), 100);
"""


@unittest.skipUnless(EDGE, 'Microsoft Edge is not installed (the page is drawn by it headless)')
class FullByClickTests(unittest.TestCase):
    """E6: Put on Floor as Full with a NAM block selected makes it the Full once the store holds it; or says why not."""

    @classmethod
    def setUpClass(cls):
        cls.page = Page(FULLCLICK, spy=True)

    @classmethod
    def tearDownClass(cls):
        cls.page.close()

    def test_the_block_becomes_the_full_once_it_is_stored(self):
        got = self.page.facts('workbench/send')
        self.assertEqual(got['errors'], [])
        self.assertEqual(got['asks'], [{'name': 'library', 'value': {'do': 'storeSend', 'id': 'c' * 64}},
                                       {'name': 'capture', 'value': {'dsp': 0, 'id': 'block1', 'slot': 6, 'engine': 'HD2_AmpNAMA2Full'}}])

    def test_a_pedal_beside_it_is_said_and_the_full_is_only_sent(self):
        got = self.page.facts('workbench/pedal')
        self.assertEqual(got['errors'], [])
        self.assertEqual([a['name'] for a in got['asks']], ['library'])
        self.assertIn('remove the NAM Pedal first', got['toasts'][0])



# Nick's Floor run notes (2026-12-17): the playing card's rows, the second tone's card, the block named while it plays,
# the optimized block's question in the tray (no native dialog), and the add offered only when it fits
TRAY2 = r"""
const kind = (location.hash.slice(1).split('/')[1]) || 'card';
feedCatalog();
const id = 'a'.repeat(64), other = 'c'.repeat(64);
receive({type: 'library', library: {rows: [{id, name: 'Plexi Crunch – Bright', gear: 'amp', icon: '', floorModels: {}, floorLite: {}}],
  floorStore: {state: 'ready', words: '', live: true, lite: {state: 'ready'}, variants: {}},
  storeSlots: {state: 'read', lite: true, nextFree: 4, free: 120, slots: []}}});
const lite = nb(0, 'block1', kind === 'question' ? 'HD2_AmpNAMLite16' : 'HD2_AmpNAMLite', 0, {slot: 128});
const blocks = kind === 'noroom' ? [nb(0, 'block1', 'HD2_DelaySimple', 0)]
  : kind === 'noplace' ? [0, 1, 2, 3, 4, 5, 6, 7].map(i => nb(0, 'block' + (i + 1), 'HD2_DelaySimple', i)) : [lite];
feedState(blocks);
receive({type: 'dsp', dsp: [{used: kind === 'noroom' ? 45 : 12, budget: 75}, {used: 0, budget: 75}]});
setView('open', 'tone');
const ready = {state: 'ready', words: ''};
const full = {state: 'ready', words: '', live: true, shown: true, lite: ready, variants: {original: ready, light16: ready, light14: ready, pedal: ready}, nextFree: 4, listRead: true};
const base = {trial: null, tray: [], choices: [{dsp: 0, id: 'block1', name: 'NAM A2 Lite'}], target: {dsp: 0, id: 'block1'}, preview: false, bound: true,
  tone: {title: 'Plexi Crunch', profiles: []}, keptVersions: [], full, said: '', busy: false, optimized: true};
let data = base;
if (kind === 'card' || kind === 'heard') {
  const tray = [{key: '10:20', state: 'ready', trial: 2, kept: true, libId: id, name: 'Plexi Crunch – Bright', icon: ''}];
  if (kind === 'heard') tray.push({key: '11:21', state: 'ready', trial: null, kept: false, name: 'Jet City – Lead', icon: ''});
  data = Object.assign({}, base, {trial: 2, tray, preview: true, keptVersions: ['light16'],
                       said: 'Previewing from Model 128 of the Floor’s capture store. Nothing is saved yet.'});
}
if (kind === 'question') data = Object.assign({}, base, {choices: [{dsp: 0, id: 'block1', name: 'NAM Lite 16'}], question: {heading: 'This is a NAM Lite 16 block', tone: 'Plexi Crunch',
  choices: [{key: 'as-lite', title: 'Preview as Lite · now', detail: 'The block is a NAM A2 Lite while you listen, then NAM Lite 16 again.'},
            {key: '16-quick', title: 'Make the Lite 16 version (fast) · about 3 minutes', detail: 'Then it plays on this NAM Lite 16 block. Kept for next time.'},
            {key: '16-standard', title: 'Make the Lite 16 version (best) · about 7 minutes', detail: 'Then it plays on this NAM Lite 16 block. Kept for next time.'},
            {key: '14-standard', title: 'Make the Lite 14 version · about 6-7 minutes', detail: 'Then it plays on this NAM Lite 16 block. Kept for next time.'}]}});
if (kind === 'noroom' || kind === 'noplace') data = Object.assign({}, base, {choices: [], target: null, bound: false, none: true});
// (Floor run 2026-12-18: the next profile did not start after the one before ended: nothing plays, so no card)
if (kind === 'failed') data = Object.assign({}, base, {trial: 2, preview: false, tray: [
  {key: '10:20', state: 'ready', trial: 2, kept: false, name: 'Plexi Crunch – Bright', icon: ''},
  {key: '10:21', state: 'failed', trial: null, text: 'HX Edit did not confirm Model 5 on the block, so it is back to NAM Lite 16.', name: 'Plexi Crunch – Dark', icon: ''}]});
receive({type: 'session', kind: 'tone', data});
setTimeout(() => {
  const tray = document.querySelector('.tray'), card = tray && tray.querySelector('.np:not(.ask)'), ask = tray && tray.querySelector('.np.ask');
  const rows = card ? [...card.querySelector('.acts').children].map(e => [e.tagName, e.className, e.tagName === 'DIV' ? [...e.querySelectorAll('button')].map(b => b.textContent) : e.textContent]) : null;
  const heard = [...document.querySelectorAll('.tray .ti')].map(e => [e.querySelector('b').textContent, [...e.querySelectorAll('button')].map(b => b.textContent)]);
  const tile = document.querySelector('.tray .plays .tiles button');
  const plays = document.querySelector('.tray .plays');
  const line = card ? card.querySelector('.row small').textContent : '';
  done({line, rows, heard, tile: tile ? tile.textContent : null, question: ask ? [...ask.querySelectorAll('button')].map(b => b.textContent) : null,
        askHead: ask ? ask.querySelector('b').textContent : null, offer: !!document.querySelector('.tray .addnam'),
        notes: plays ? [...plays.querySelectorAll('.note2')].map(e => e.textContent) : [], over: !!tray && tray.scrollWidth > tray.clientWidth + 1});
}, 500);
"""


@unittest.skipUnless(EDGE, 'Microsoft Edge is not installed (the page is drawn by it headless)')
class TrayRunNotesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = Page(TRAY2)

    @classmethod
    def tearDownClass(cls):
        cls.page.close()

    def test_1_stop_first_then_the_two_put_on_floor_side_by_side_then_the_quiet_row(self):
        for size in ((1366, 768), (1000, 700)):
            got = self.page.facts('workbench/card', size)
            self.assertEqual(got['errors'], [])
            rows = got['rows']
            self.assertEqual(rows[0][:2], ['BUTTON', 'btn wide stopnow'])
            self.assertEqual(rows[1][1], 'puts')
            self.assertEqual([b.split(' \u2192')[0] for b in rows[1][2]], ['Put on Floor as Lite', 'Put on Floor as Full', 'Put on Floor as Lite 16'])
            self.assertEqual(rows[-1][1], 'quiet')
            self.assertEqual(rows[-1][2], ['Open in the library'])               # (kept already: no Keep on this PC)
            self.assertFalse(got['over'])
        if SAVE:
            self.page.picture(PICTURES / 'tone-tray-card-rows.png', 'workbench/card')

    def test_2_the_playing_tones_card_stays_and_the_earlier_one_plays_again(self):
        got = self.page.facts('workbench/heard')
        self.assertEqual(got['errors'], [])
        self.assertTrue(got['rows'])                                            # (the card of the tone playing)
        self.assertEqual(got['heard'], [['Jet City – Lead', ['Play again']]])
        if SAVE:
            self.page.picture(PICTURES / 'tone-tray-second-tone.png', 'workbench/heard')

    def test_3_the_block_tile_names_the_tone_playing_on_it(self):
        got = self.page.facts('workbench/card')
        self.assertIn('Plexi Crunch – Bright', got['tile'])
        self.assertIn('playing on NAM A2 Lite · Path 1', got['tile'])
        self.assertIn('Playing on NAM A2 Lite, Path 1.', got['line'])
        self.assertNotIn('Empty', got['tile'])
        self.assertNotIn('Empty', ''.join(r[2] if isinstance(r[2], str) else '' for r in got['rows']))

    def test_4_the_optimized_blocks_question_is_in_the_tray(self):
        got = self.page.facts('workbench/question')
        self.assertEqual(got['errors'], [])
        self.assertEqual(got['askHead'], 'This is a NAM Lite 16 block')
        self.assertTrue(got['question'][0].startswith('Preview as Lite · now'))
        self.assertTrue(got['question'][1].startswith('Make the Lite 16 version (fast) · about 3 minutes'))
        self.assertEqual(got['question'][-1], 'Cancel')
        if SAVE:
            self.page.picture(PICTURES / 'tone-tray-question.png', 'workbench/question')

    def test_6_nothing_playing_is_never_a_playing_card_and_a_failed_start_has_try_again(self):
        got = self.page.facts('workbench/failed')
        self.assertEqual(got['errors'], [])
        self.assertIsNone(got['rows'])                                          # (no "Playing on" card, no Stop)
        self.assertNotIn('playing on', got['tile'] or '')
        self.assertIn(['Plexi Crunch – Bright', ['Play again']], got['heard'])
        self.assertIn(['Plexi Crunch – Dark', ['Try again']], got['heard'])
        if SAVE:
            self.page.picture(PICTURES / 'tone-tray-failed-start.png', 'workbench/failed')

    def test_5_no_room_or_no_place_offers_no_add_and_says_why(self):
        got = self.page.facts('workbench/noroom')
        self.assertFalse(got['offer'])
        self.assertTrue(any('DSP 1 has no room for a NAM A2 Lite block' in n for n in got['notes']), got['notes'])
        self.assertTrue(any(n.startswith('A NAM Lite 16 block (37%) would fit') for n in got['notes']), got['notes'])
        got = self.page.facts('workbench/noplace')
        self.assertFalse(got['offer'])
        self.assertTrue(any('Path 1 has no free place' in n for n in got['notes']), got['notes'])
        self.assertFalse(any('would fit' in n for n in got['notes']))



# (Floor run 2026-12-18: "Back to NAM Lite 16." with an OK sat over the block panel's Polarity switch and stayed. Plain
# information is the page's one toast now, gone by itself and closed by a click; a failure keeps the notice with OK)
NOTICE = r"""
const kind = ((location.hash.slice(1).split('/')[1]) || 'calm').split('-')[0], keep = location.hash.includes('-keep');
feedCatalog();
feedState([nb(0, 'block1', 'HD2_AmpNAMLite16', 0, {slot: 1})]);
receive({type: 'dsp', dsp: [{used: 28, budget: 75}, {used: 0, budget: 75}]});
if (kind === 'calm') receive({type: 'session', kind: 'notice', data: {text: 'Back to NAM Lite 16.', calm: true}});
if (kind === 'sticky') receive({type: 'session', kind: 'notice', data: {text: 'The block did not confirm NAM Lite 16 again. Check it in HX Edit.'}});
if (kind === 'symbol') receive({type: 'session', kind: 'notice', data: {text: 'HD2_AmpNAMLite16'}});
setTimeout(() => {
  const toastLine = document.getElementById('toast'), sticky = document.querySelector('.sticky');
  const facts = {toast: toastLine.hidden ? null : toastLine.textContent, sticky: sticky ? sticky.textContent : null,
                 ok: !!(sticky && sticky.querySelector('button')), ms: [workbenchToastMs('Back to NAM Lite 16.'), workbenchToastMs('x'.repeat(200)), workbenchToastMs('x'.repeat(900))]};
  if (!toastLine.hidden) {
    // (the toast covers no control: nothing clickable under its middle and corners)
    const r = toastLine.getBoundingClientRect(), points = [[r.left + 2, r.top + 2], [r.right - 2, r.top + 2], [r.left + r.width / 2, r.top + r.height / 2], [r.left + 2, r.bottom - 2], [r.right - 2, r.bottom - 2]];
    facts.covers = points.map(([x, y]) => { toastLine.style.visibility = 'hidden'; const under = document.elementFromPoint(x, y); toastLine.style.visibility = '';
                                            return under && under.closest('button, input, select, [role="switch"], .knob, .sw') ? (under.textContent || under.className).trim().slice(0, 40) : null; })
                                .filter(Boolean);
    toastLine.click();
    facts.afterClick = !toastLine.hidden;
    if (keep) toastLine.hidden = false;           // (the picture shows it where it sits)
  }
  done(facts);
}, 500);
"""


@unittest.skipUnless(EDGE, 'Microsoft Edge is not installed (the page is drawn by it headless)')
class NoticeToastTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = Page(NOTICE)

    @classmethod
    def tearDownClass(cls):
        cls.page.close()

    def test_plain_information_is_the_toast_that_goes_by_itself(self):
        got = self.page.facts('workbench/calm')
        self.assertEqual(got['errors'], [])
        self.assertEqual(got['toast'], 'Back to NAM Lite 16.')
        self.assertIsNone(got['sticky'])                                         # (no OK to click)
        self.assertEqual(got['covers'], [])
        self.assertFalse(got['afterClick'])                                      # (a click closes it)
        self.assertEqual(got['ms'], [8000, 14000, 15000])
        if SAVE:
            self.page.picture(PICTURES / 'notice-toast.png', 'workbench/calm-keep')

    def test_a_failure_keeps_the_notice_with_ok(self):
        got = self.page.facts('workbench/sticky')
        self.assertIsNone(got['toast'])
        self.assertTrue(got['sticky'].startswith('The block did not confirm NAM Lite 16 again.'))
        self.assertTrue(got['ok'])

    def test_a_bare_model_symbol_is_never_shown(self):
        got = self.page.facts('workbench/symbol')
        self.assertIsNone(got['toast'])
        self.assertIsNone(got['sticky'])


if __name__ == '__main__':
    unittest.main()
