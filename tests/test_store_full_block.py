"""The NAM A2 Full block on a store build works as the Lite blocks do: its tile and its panel show the stored Full capture
at its Model (a store number, read by focus_view.js as the block's fullModel), it has no Model knob, its panel's "Capture
on this block" says its badge, name, kind, Model, engine and DSP, and "Change capture" sets its Model (the picker's Full
cards, one undo step). A Model with no stored Full is said as a Lite's unknown number is. IR-slot builds, a store for
the Full only and Floor look keep what they had. The page's and the driver's own code run here (node); no HX Edit, no
device."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_store_full_drag  # noqa: E402

ROOT = Path(__file__).resolve().parents[1] / 'src'
GENERIC = 'data:image/svg+xml,'   # (generic_pictures.js: a capture with no picture, or behind its pictures)
NODE = shutil.which('node')
FULL, ENGINE, LITE = 'HD2_AmpNAMA2Full', 'HD2_AmpNAMEngine', 'HD2_AmpNAMLite'


def source(name):
    return (ROOT / name).read_text(encoding='utf-8')


def run_node(script):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, 'piece.cjs')
        path.write_text(script, encoding='utf-8')
        run = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=30)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout)


def piece(text, start, end):
    return text[text.index(start):text.index(end, text.index(start))]


SS = {'state': 'read', 'lite': True, 'lo': 1, 'hi': 128,
      'slots': [{'idx': 1, 'name': 'Jet', 'state': 'ok', 'id': 'a', 'kind': 1, 'variant': 'full', 'kindName': 'Full'},
                {'idx': 3, 'name': 'Fig', 'state': 'ok', 'id': 'b', 'kind': 2, 'variant': 'original', 'kindName': 'Lite'}]}
ROWS = [{'id': 'a', 'name': 'Jet City', 'icon': 'amp_1', 'gear': 'amp'}, {'id': 'b', 'name': 'Fig', 'icon': 'fig_1', 'gear': 'amp'}]
STORE_LIB = {'storeSlots': SS, 'rows': ROWS, 'floorStore': {'lite': True}}
PARAMS = [{'id': 'Index', 'name': 'Model'}, {'id': 'Level', 'name': 'Level'}]
CATALOG = {'nam': [LITE, 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal'],
           'models': {FULL: {'name': 'NAM A2 Full', 'params': PARAMS, 'pictures': ['full.png'], 'picture': 'model:full'},
                      ENGINE: {'name': '-', 'params': [], 'pictures': []},
                      LITE: {'name': 'NAM A2 Lite', 'params': PARAMS, 'pictures': ['lite.png'], 'picture': 'model:lite'}},
           'captures': {'pictures': ['cap/{icon}.png']}, 'nam_kinds': [{'name': 'NAM Amp', 'gears': ['amp']}],
           'loads': {LITE: 36, FULL: 1, ENGINE: 75}}

# A fake DOM (a node keeps its children and its words) and the page's other neighbours
FAKES = r'''
const document = {getElementById: () => true};
function el(tag, cls, text) {
  return {tag, cls, text, children: [], style: {}, dataset: {}, title: '', innerHTML: '', onclick: null,
          append(...items) { this.children.push(...items); }, setAttribute() {}};
}
const image = (urls, cls) => ({tag: 'img', cls, urls, children: []});
const ICON = {swap: ''}, opened = [];
const openPicker = tab => opened.push(tab), setView = () => {};
let costs = {}, dsp = [{used: 37, budget: 75}, {used: 75, budget: 75}];
const words = node => typeof node === 'string' ? [node] : !node ? [] : [].concat(node.text !== undefined ? [String(node.text)] : [], ...(node.children || []).map(words));
const find = (node, test) => !node || typeof node !== 'object' ? null : test(node) ? node : (node.children || []).reduce((hit, n) => hit || find(n, test), null);
const panelFacts = box => {
  const head = find(box, n => n.tag === 'h5'), who = find(box, n => n.cls === 'who'), kv = find(box, n => n.cls === 'kv');
  const named = find(who, n => n.tag === 'b'), chip = find(named, n => n.tag === 'i');
  const facts = {};
  for (let i = 0; i + 1 < kv.children.length; i += 2) facts[kv.children[i].text] = kv.children[i + 1].text;
  const change = find(box, n => n.tag === 'button' && n.cls === 'btn pri');
  change.onclick();
  return {head: words(head), name: named.children.filter(n => typeof n === 'string'), badge: chip ? [chip.text, chip.cls] : null,
          sub: find(who, n => n.tag === 'small').text, pic: find(who, n => n.tag === 'img').urls[0], facts, opened};
};
'''


@unittest.skipUnless(NODE, 'node is not installed')
class FullBlockPageTests(unittest.TestCase):
    """capture, title, kindOf, pictures, controlsOf and capturePanel of the page itself, per build."""

    def run_page(self, blocks, steps, lib=STORE_LIB, catalog=CATALOG):
        text = source('workbench.html')
        pieces = [piece(text, 'const costOf = key => {', "// (the page's own changes"),
                  piece(text, 'const NEUTRAL = ', 'function current() {'),
                  piece(text, 'function controlsOf(block) {', 'const ARC_FROM'),
                  piece(text, 'function capturePanel(block) {', 'function removeBlock('),
                  piece(text, 'function pickHome(block, tab) {', 'function openPicker('),
                  piece(text, 'function pickChoices(block) {', '// The two category columns')]
        look = text[text.index('function ownPictureId(block) {'):]
        look = look[:look.index('\n', look.index('const lookPictures = '))]
        script = (source('workbench_layout.js') + source('engine_badge.js') + source('generic_pictures.js') + FAKES +
                  f'const catalog = {json.dumps(catalog)};\nlet lib = {json.dumps(lib)};\n'
                  f'const state = {{blocks: {json.dumps(blocks)}, captures: [{{slot: 1, name: "IR one", icon: "ir_1", gear: "amp"}}], irs: [], values: {{}}}};\n'
                  'let pickQuery = "", pickedKind = "", pickedCategory = "", pickedTab = "", pickedStereo = false;\n'
                  'const categoryOf = () => "NAM Full", givenPicture = () => null, room = () => null, ask = () => {};\nlet storeAsked = false;\n'
                  + '\n'.join(pieces) + '\n' + look + '\n' + steps)
        return run_node(script)

    def tile(self, block, lib=STORE_LIB):
        found = self.run_page([block], 'const b = state.blocks[0]; process.stdout.write(JSON.stringify({title: title(b), kind: kindOf(b), '
                                       'pics: pictures(b), capture: capture(b), controls: controlsOf(b).map(p => p.id), '
                                       'look: [ownPictureId(b), lookPictures(b)]}));', lib=lib)
        return found

    def panel(self, block, lib=STORE_LIB):
        return self.run_page([block], 'process.stdout.write(JSON.stringify(panelFacts(capturePanel(state.blocks[0]))));', lib=lib)

    FULL_BLOCK = {'dsp': 0, 'id': 'block1', 'model': FULL, 'position': 1, 'path': 0, 'enabled': True, 'fullModel': 1}
    LITE_BLOCK = {'dsp': 0, 'id': 'block0', 'model': LITE, 'position': 0, 'path': 0, 'enabled': True, 'slot': 3}

    def test_a_full_block_shows_its_stored_capture_and_no_model_knob(self):
        found = self.tile(self.FULL_BLOCK)
        self.assertEqual((found['title'], found['kind'], found['pics'][0]), ('Jet City', 'NAM Amp', 'cap/amp_1.png'))
        self.assertEqual(found['pics'][-2], 'full.png')                              # (the block's own picture behind it)
        self.assertTrue(found['pics'][-1].startswith(GENERIC))                       # (the generic drawing of its kind last of all)
        self.assertEqual((found['capture']['slot'], found['capture']['variant']), (1, 'full'))
        self.assertEqual(found['controls'], ['Level'])                               # (no Model knob)

    def test_its_panel_says_the_capture_on_it(self):
        found = self.panel(self.FULL_BLOCK)
        self.assertEqual(found['head'], ['Capture on this block', 'Model 1'])
        self.assertEqual((found['name'], found['badge']), (['Jet City'], ['Full', 'eng eng-full']))
        self.assertEqual((found['sub'], found['pic']), ('NAM Amp · Full', 'cap/amp_1.png'))
        self.assertEqual(found['facts']['Engine'], 'NAM A2 Full')
        self.assertEqual(found['facts']['This block'], 'about 1% of DSP 1 + all of DSP 2')
        self.assertEqual(found['opened'], ['captures'])                              # (Change capture: the picker's captures)

    def test_a_model_with_no_stored_full_is_said_as_a_lites_unknown_number(self):
        for model in (7, 3):          # (nothing at 7; a Lite at 3 is no Full)
            block = {**self.FULL_BLOCK, 'fullModel': model}
            found = self.tile(block)
            self.assertEqual(found['title'], f'Model {model}')
            self.assertEqual([url.startswith(GENERIC) for url in found['pics']], [True])   # (a capture with no picture: the generic, not the Full's stock one)
            self.assertEqual(found['controls'], ['Level'])
            panel = self.panel(block)
            self.assertEqual((panel['head'], panel['name'], panel['badge'], panel['sub']),
                             (['Capture on this block', f'Model {model}'], [f'Model {model}'], None, 'Not in the NAM library'))
        # (the Lite's own unknown number, for comparison: the same words)
        lite = self.panel({**self.LITE_BLOCK, 'slot': 7})
        self.assertEqual((lite['head'], lite['name'], lite['badge'], lite['sub']),
                         (['Capture on this block', 'Model 7'], ['Model 7'], None, 'Not in the NAM library'))

    def test_a_model_not_read_shows_no_knob_as_a_lites_slot_not_read(self):
        for model in (None, 'x', '-'):
            block = dict(self.FULL_BLOCK, fullModel=model) if model != '-' else {k: v for k, v in self.FULL_BLOCK.items() if k != 'fullModel'}
            found = self.tile(block)
            self.assertEqual((found['capture'], found['title'], found['controls']), (None, 'NAM A2 Full', ['Level']), model)
        lite = self.tile({**self.LITE_BLOCK, 'slot': None})
        self.assertEqual((lite['capture'], lite['title'], lite['controls']), (None, 'NAM A2 Lite', ['Level']))
        # (an IR-slot build: its knob, as before, read or not)
        self.assertEqual(self.tile({**self.FULL_BLOCK, 'fullModel': None}, {'rows': ROWS})['controls'], ['Index', 'Level'])

    def line(self, block, lib=STORE_LIB):
        return self.run_page([block], 'const b = state.blocks[0]; process.stdout.write(JSON.stringify(captureLineWords(b, capture(b))));', lib=lib)

    def test_classic_plus_says_the_capture_line_as_the_panel(self):
        self.assertEqual(self.line(self.FULL_BLOCK), 'NAM Amp \u00b7 Full \u00b7 Model 1 \u00b7 this block about 1% of DSP 1 + all of DSP 2')
        self.assertEqual(self.line({**self.FULL_BLOCK, 'fullModel': 7}), 'Not in the NAM library \u00b7 Model 7 \u00b7 this block about 1% of DSP 1 + all of DSP 2')
        self.assertEqual(self.line(self.LITE_BLOCK), 'NAM Amp \u00b7 A2 Lite \u00b7 Model 3 \u00b7 this block 48% of DSP 1')
        # (an IR-slot build: its IR slot, as before)
        self.assertEqual(self.line({**self.LITE_BLOCK, 'slot': 1}, {'rows': ROWS}), 'NAM Amp \u00b7 IR slot 1 \u00b7 this block 48% of DSP 1')

    def test_change_capture_on_a_full_block_lists_the_full_captures_only(self):
        steps = ('const s = pickChoices(state.blocks[0]); process.stdout.write(JSON.stringify([s.captures.map(c => c.slot), '
                 's.mine.map(c => c.slot), s.found.count, s.found.empty]));')
        found = self.run_page([self.FULL_BLOCK], steps)
        self.assertEqual(found[:3], [[1], [1], '1'])
        self.assertEqual(found[3], 'No Full capture in the Floor\u2019s capture store yet. Put one there from the NAM library.')
        self.assertEqual(self.run_page([self.LITE_BLOCK], steps)[:3], [[1, 3], [1, 3], '2'])           # (a Lite block: all, as before)
        self.assertEqual(self.run_page([{**self.FULL_BLOCK, 'fullModel': None}], steps)[:3], [[1], [1], '1'])   # (its Model not read)
        self.assertEqual(self.run_page([self.FULL_BLOCK], steps, lib={'rows': ROWS})[:3], [[1], [1], '1'])   # (IR-slot build: its IR captures)

    def test_the_picker_marks_the_full_in_use_by_its_model(self):
        cards = test_store_full_drag.PickerCardTests('test_each_card_shows_its_own_blocks_share')
        block = {**test_store_full_drag.block(0, 0, FULL), 'fullModel': 1}
        found = cards.run_page('const b = state.blocks.find(x => x.id === "block0"); const out = [facts(b, cards[0]).inUse, facts(b, cards[0]).mark];',
                               blocks=[block])
        self.assertEqual(found['out'], [True, 'in use'])
        block['fullModel'] = 2
        found = cards.run_page('const b = state.blocks.find(x => x.id === "block0"); const out = [facts(b, cards[0]).inUse, facts(b, cards[0]).mark];',
                               blocks=[block])
        self.assertEqual(found['out'], [False, 'Model 1'])

    def test_a_store_not_read_yet(self):
        lib = {**STORE_LIB, 'storeSlots': {'state': 'not-read', 'lite': True, 'slots': []}}
        found = self.tile(self.FULL_BLOCK, lib)
        self.assertEqual((found['title'], found['controls']), ('Model 1', ['Level']))

    def test_a_lite_block_is_unchanged(self):
        found = self.tile(self.LITE_BLOCK)
        self.assertEqual((found['title'], found['pics'][0], found['controls']), ('Fig', 'cap/fig_1.png', ['Level']))
        self.assertEqual((found['look'][0], found['look'][1][:2]), ('capture:fig_1', ['cap/fig_1.png', 'lite.png']))
        panel = self.panel(self.LITE_BLOCK)
        self.assertEqual((panel['head'], panel['badge'], panel['sub']), (['Capture on this block', 'Model 3'], ['A2', 'eng eng-original'], 'NAM Amp · A2 Lite'))
        self.assertEqual((panel['facts']['Engine'], panel['facts']['This block']), ('NAM A2 Lite', '48% of DSP 1 (the same for every capture)'))

    def test_an_ir_slot_build_or_a_full_only_store_is_unchanged(self):
        for lib in ({'rows': ROWS}, {**STORE_LIB, 'storeSlots': {**SS, 'lite': False}}):
            found = self.tile(self.FULL_BLOCK, lib)
            self.assertIsNone(found['capture'])                     # (not IR slot 1's capture either)
            self.assertEqual((found['title'], found['pics'], found['controls']), ('NAM A2 Full', ['full.png'], ['Index', 'Level']))

    def test_floor_look_keeps_the_full_blocks_own_picture(self):
        found = self.tile(self.FULL_BLOCK)
        self.assertEqual(found['look'], ['model:full', ['full.png']])

    def test_change_capture_opens_on_the_captures(self):
        found = self.run_page([self.FULL_BLOCK], 'pickHome(state.blocks[0]); '
                              'process.stdout.write(JSON.stringify([pickedCategory, pickedTab, pickedKind]));')
        self.assertEqual(found, ['', 'all', 'NAM Amp'])
        found = self.run_page([self.FULL_BLOCK], 'pickHome(state.blocks[0]); process.stdout.write(JSON.stringify([pickedCategory, pickedTab]));',
                              lib={'rows': ROWS})
        self.assertEqual(found, ['NAM Full', ''])                   # (an IR-slot build: its own category, as before)


# replaceWith's undo note: a Full card on the Full block is its Model, so an Undo shows the Model before at once.
REPLACE_FAKES = r'''
const asks = [];
const title = b => 'was', redrawPick = () => {}, $ = () => ({querySelector: () => null});
const choiceKey = item => 'c:' + item.capture.slot, isNam = b => catalog.nam.includes(b.model);
const pickModel = () => {}, pickCapture = (b, c) => asks.push([b.id, c.slot]);
let replaced = null, lined = null;
'''


@unittest.skipUnless(NODE, 'node is not installed')
class ReplaceStepTests(unittest.TestCase):
    def step(self, block, capture, field):
        # replaceWith, then a reading that shows the new capture on the block (settleReplaced: the "Replaced" note holds)
        text = source('workbench.html')
        steps = piece(text, 'let lastStep = null, undoShow = null', '\n}\n') + '\n}\n'
        replace = piece(text, 'function replaceWith(block, item, f) {', 'function redrawPick()')
        settle = piece(text, 'function settleReplaced() {', 'function drawPicker(')
        script = (source('workbench_layout.js') + REPLACE_FAKES + f'const catalog = {json.dumps(CATALOG)};\n' + steps + replace + settle +
                  f'\nconst block = {json.dumps(block)};\nreplaceWith(block, {{capture: {json.dumps(capture)}}}, {{}});\n'
                  f'const state = {{blocks: [{{...block, {field}: {capture["slot"]}}}], undoAt: 7}};\n'
                  'const current = () => state.blocks[0], same = (a, b) => !!a && !!b && a.dsp === b.dsp && a.id === b.id, endpointNow = () => null;\n'
                  'settleReplaced();\n'
                  'process.stdout.write(JSON.stringify({before: lastStep.before, after: lastStep.after, asks, held: !!replaced && replaced.at}));')
        return run_node(script)

    def test_a_full_on_the_full_block_notes_its_model(self):
        found = self.step({'dsp': 0, 'id': 'block1', 'model': FULL, 'fullModel': 1}, {'slot': 5, 'variant': 'full'}, 'fullModel')
        self.assertEqual((found['before'], found['after']), ({'model': FULL, 'fullModel': 1}, {'model': FULL, 'fullModel': 5}))
        self.assertEqual(found['asks'], [['block1', 5]])
        self.assertEqual(found['held'], 7)              # (its "Replaced" note holds while the block plays it)

    def test_a_lite_is_noted_as_before(self):
        found = self.step({'dsp': 0, 'id': 'block0', 'model': LITE, 'slot': 3}, {'slot': 8, 'variant': 'original'}, 'slot')
        self.assertEqual((found['before'], found['after']), ({'model': LITE, 'slot': 3}, {'model': LITE, 'slot': 8}))
        self.assertEqual(found['held'], 7)


@unittest.skipUnless(NODE, 'node is not installed')
class SnapshotTests(unittest.TestCase):
    """focus_view.js reads the NAM A2 Full block's Model as its fullModel (never its slot: an IR slot number elsewhere)."""
    READER = '''(() => { const values = {
        "0|block0|@model": "HD2_AmpNAMLite", "0|block0|@position": 0, "0|block0|@path": 0, "0|block0|Index": 3,
        "0|block1|@model": "HD2_AmpNAMA2Full", "0|block1|@position": 1, "0|block1|@path": 0, "0|block1|Index": 5,
        "0|block2|@model": "HD2_ImpulseResponse1024", "0|block2|@position": 2, "0|block2|@path": 0, "0|block2|Index": 9,
        "1|block0|@model": "HD2_AmpNAMEngine", "1|block0|@position": 0, "1|block0|@path": 0, "1|block0|Index": 1 };
      return (dsp, place, key) => key === "Index" && dsp === 0 && place === "block1" && globalThis.later ? 6 : values[dsp + "|" + place + "|" + key]; })()'''

    def test_the_full_blocks_model_is_read_as_its_own_field(self):
        found = run_node(source('focus_view.js') + f'\nconst read = {self.READER};\nconst snap = focusSnapshot(read, null, {{}}, ["HD2_AmpNAMLite"]);\n'
                         'globalThis.later = true;\nconst next = focusValues(read, snap.blocks, null, {}, ["HD2_AmpNAMLite"]);\n'
                         'process.stdout.write(JSON.stringify([snap.blocks, next.blocks]));')
        for blocks, model in zip(found, (5, 6)):
            by = {(b['dsp'], b['id']): b for b in blocks}
            self.assertEqual(by[(0, 'block1')]['fullModel'], model)
            self.assertNotIn('slot', by[(0, 'block1')])
            self.assertEqual((by[(0, 'block0')]['slot'], by[(0, 'block2')]['slot']), (3, 9))      # (a Lite's, an IR's: as before)
            self.assertNotIn('fullModel', by[(0, 'block0')])
            self.assertEqual(set(by[(1, 'block0')]) - {'dsp', 'id', 'model', 'position', 'path', 'enabled'}, set())   # (its engine: nothing read)


class SourceTests(unittest.TestCase):
    def test_the_panel_redraws_when_the_full_blocks_model_changes(self):
        draw = source('workbench.html')
        draw = draw[draw.index('function drawPanel() {'):]
        self.assertIn('block.fullModel ?? 0', draw[:draw.index('\n}\n')])
        text = source('workbench.html')
        self.assertIn("block.model, block.form ?? '', block.slot ?? 0, block.fullModel ?? 0, pickedCategory", text)        # (the picker)
        self.assertIn('target.slot ?? 0, target.fullModel ?? 0, title(target)', text)                     # (Classic+)
        self.assertIn('captureLineWords(block, taken)', text)


@unittest.skipUnless(NODE, 'node is not installed')
class LayoutTests(unittest.TestCase):
    def test_the_full_blocks_dsp_words(self):
        layout = source('workbench_layout.js')
        found = run_node(layout + '\nprocess.stdout.write(JSON.stringify([workbenchFullBlockDsp(1, 75), workbenchFullBlockDsp(3, 60), '
                                  'workbenchFullBlockDsp(NaN, 75), workbenchFullOnBlock({model: "HD2_AmpNAMA2Full", fullModel: 2}, null), '
                                  'workbenchFullOnBlock({model: "HD2_AmpNAMLite", fullModel: 2}, {read: true, items: []}), '
                                  'workbenchFullOnBlock({model: "HD2_AmpNAMA2Full", fullModel: null}, {read: true, items: []})]));')
        self.assertEqual(found, ['about 1% of DSP 1 + all of DSP 2', 'about 4% of DSP 1 + 80% of DSP 2', '', None, None, None])




# ---- owner's retest at the Floor: the Full's own capture picture, and its engine on path 2 read-only ----------------
@unittest.skipUnless(NODE, 'node is not installed')
class FullPictureTests(unittest.TestCase):
    """The Full block's capture is the library's capture of that store number: by its id, else by the library's own
    record of where its Full is (row.floorModels.full), as the Lite tiles name and picture theirs (row.icon)."""

    def test_a_full_matched_by_the_librarys_record_has_its_picture(self):
        store = {'read': True, 'items': [{'slot': 1, 'name': 'Jet (Floor)', 'icon': '', 'gear': '', 'id': None, 'variant': 'full', 'state': 'ok'}]}
        rows = [{'id': 'a', 'name': 'Jet City', 'icon': 'amp_1', 'gear': 'amp', 'floorModels': {'full': 1, 'original': 3}},
                {'id': 'b', 'name': 'Fig', 'icon': 'fig_1', 'gear': 'amp', 'floorModels': {'full': 2}}]
        found = run_node(source('workbench_layout.js') + f'\nconst store = {json.dumps(store)}, rows = {json.dumps(rows)};\n'
                         'process.stdout.write(JSON.stringify([workbenchFullOnBlock({model: "HD2_AmpNAMA2Full", fullModel: 1}, store, rows), '
                         'workbenchFullOnBlock({model: "HD2_AmpNAMA2Full", fullModel: 1}, store, []), '
                         'workbenchFullOnBlock({model: "HD2_AmpNAMA2Full", fullModel: 2}, store, rows)]));')
        self.assertEqual({k: found[0][k] for k in ('slot', 'name', 'icon', 'gear', 'id', 'variant')},
                         {'slot': 1, 'name': 'Jet City', 'icon': 'amp_1', 'gear': 'amp', 'id': 'a', 'variant': 'full'})
        self.assertEqual((found[1]['name'], found[1]['icon']), ('Jet (Floor)', ''))          # (no record: the Floor's name)
        self.assertEqual(found[2], {'slot': 2, 'name': 'Model 2', 'icon': ''})                # (no Full stored there: unknown)

    def test_the_tile_and_panel_take_it(self):
        ss = {**SS, 'slots': [dict(SS['slots'][0], id=None), SS['slots'][1]]}
        rows = [dict(ROWS[0], floorModels={'full': 1}), ROWS[1]]
        page = FullBlockPageTests('test_a_store_not_read_yet')
        found = page.tile(FullBlockPageTests.FULL_BLOCK, {**STORE_LIB, 'storeSlots': ss, 'rows': rows})
        self.assertEqual((found['title'], found['pics'][0]), ('Jet City', 'cap/amp_1.png'))


ENGINE_FAKES = r'''
const metro = {open: false, toggle() {}};
const document = {getElementById: () => panel}, $ = id => document.getElementById(id);
const panel = {className: '', children: [], style: {removeProperty() {}, setProperty() {}}, classList: {toggle() {}},
               replaceChildren(...items) { this.children = items; }};
function el(tag, cls, text) {
  return {tag, cls, text, children: [], style: {}, dataset: {}, title: '', innerHTML: '', onclick: null, onpointerdown: null,
          classList: {add(...c) { this.list = (this.list || []).concat(c); }}, append(...items) { this.children.push(...items); },
          setAttribute() {}, insertAdjacentHTML(where, html) { this.innerHTML += html; }};
}
const image = (urls, cls) => ({tag: 'img', cls, urls, children: []});
const asks = [], picked = [];
const chainAsk = (name, value) => asks.push([name, value]), ask = chainAsk, pickBlock = b => picked.push(b.id);
let picking = false, shownPanel = '', editFor = '', layout = 'workbench', selected = null;
const current = () => selected, same = (a, b) => !!a && !!b && a.dsp === b.dsp && a.id === b.id;
const isChain = b => /^block\d{1,2}$/.test(b.id), closePicker = () => {}, editTabs = () => ({tag: 'tabs', children: []});
const catalog = {models: {HD2_AmpNAMEngine: {name: '-', params: [{id: 'Index'}]}, HD2_AmpNAMA2Full: {name: 'NAM A2 Full', params: []}}, nam: []};
const state = {blocks: [{dsp: 0, id: 'block1', model: 'HD2_AmpNAMA2Full', position: 1, path: 0},
                        {dsp: 1, id: 'block0', model: 'HD2_AmpNAMEngine', position: 0, path: 0}]}, ICON = {};
let TILE_TOP = 52, TILE_H = 104;
const words = node => typeof node === 'string' ? [node] : !node ? [] : [].concat(node.text !== undefined ? [String(node.text)] : [], ...(node.children || []).map(words));
const all = (node, test, out = []) => { if (node && typeof node === 'object') { if (test(node)) out.push(node); (node.children || []).forEach(n => all(n, test, out)); } return out; };
'''


@unittest.skipUnless(NODE, 'node is not installed')
class SmallPictureTests(unittest.TestCase):
    """The chain tile and the "Capture on this block" card show a small picture: the capture's own first (its small one,
    then its large one), the block's own picture only behind it, as the panel's big picture and the drawer row do. A
    block with pictures of its own (the NAM A2 Full) never shows its own over the capture's."""
    CATALOG = {**CATALOG, 'captures': {'pictures': ['big/{icon}.png', 'small/{icon}.png']},
               'models': {**CATALOG['models'], FULL: {**CATALOG['models'][FULL], 'pictures': ['full_big.png', 'full_small.png']}}}

    def pics(self, block, lib=STORE_LIB):
        page = FullBlockPageTests('test_a_store_not_read_yet')
        return page.run_page([block], 'process.stdout.write(JSON.stringify(smallPictures(state.blocks[0])));', lib=lib, catalog=self.CATALOG)

    def test_the_full_shows_its_captures_small_picture_first(self):
        got = self.pics(FullBlockPageTests.FULL_BLOCK)
        self.assertEqual(got[:4], ['small/amp_1.png', 'big/amp_1.png', 'full_small.png', 'full_big.png'])
        self.assertEqual([url.startswith(GENERIC) for url in got[4:]], [True])       # (the generic drawing behind them all)

    def test_a_lite_and_a_block_without_a_capture_as_before(self):
        got = self.pics(FullBlockPageTests.LITE_BLOCK)
        self.assertEqual(got[:3], ['small/fig_1.png', 'big/fig_1.png', 'lite.png'])
        self.assertEqual([url.startswith(GENERIC) for url in got[3:]], [True])
        self.assertEqual(self.pics(FullBlockPageTests.FULL_BLOCK, {'rows': ROWS}), ['full_small.png', 'full_big.png'])   # (IR-slot build)

    def test_the_tile_and_the_card_use_it(self):
        text = source('workbench.html')
        self.assertIn("image(smallPictures(block), 'pic')", text[text.index('function drawPath('):text.index('function fullEngineTile(')])
        card = text[text.index('function capturePanel(block) {'):text.index('function captureLineWords(')]
        self.assertIn("who.append(image(smallPictures(block), 'pic'), words);", card)


@unittest.skipUnless(NODE, 'node is not installed')
class PathTwoFromTheChainTests(unittest.TestCase):
    """Path 2 is drawn from HX Edit's chain as read (state.blocks) and nothing else: the engine's tile shows exactly while
    HX Edit's chain holds the engine (or, the stand-in, while a Full is on path 1); nothing of it is kept by the page."""

    def lane(self, blocks):
        script = (source('workbench_layout.js') + f'\nconst models = {json.dumps({FULL: {}, ENGINE: {}})};\n'
                  f'const paths = workbenchPaths(workbenchFullEngineShown({json.dumps(blocks)}, models), {{}}, []);\n'
                  'process.stdout.write(JSON.stringify(paths[1].a.filter(Boolean).map(b => [b.id, b.model, !!b.standIn])));')
        return run_node(script)

    def test_the_engine_shows_only_while_the_chain_has_it(self):
        full = {'dsp': 0, 'id': 'block1', 'model': FULL, 'position': 1, 'path': 0}
        engine = {'dsp': 1, 'id': 'block0', 'model': ENGINE, 'position': 0, 'path': 0}
        self.assertEqual(self.lane([full, engine]), [['block0', ENGINE, False]])
        self.assertEqual(self.lane([full]), [['full-engine', ENGINE, True]])        # (HX Edit not showing it yet)
        self.assertEqual(self.lane([]), [])                                          # (the Full and the engine gone)
        self.assertEqual(self.lane([engine]), [['block0', ENGINE, False]])          # (HX Edit still holding it: shown as it holds it)


@unittest.skipUnless(NODE, 'node is not installed')
class FullEngineTests(unittest.TestCase):
    """HX Edit's real NAM Full engine on path 2 (HD2_AmpNAMEngine): a read-only tile "NAM Full engine" with its own
    picture, not draggable; selected, only a short note: no knob, no Change model, no Delete, no bypass."""
    ENGINE = {'dsp': 1, 'id': 'block0', 'model': ENGINE, 'position': 0, 'path': 0, 'enabled': True}

    def run_page(self, steps):
        text = source('workbench.html')
        pieces = [piece(text, 'const FULL_ENGINE_SVG', '// ---- moving a block: drag it onto'),
                  piece(text, 'function removeBlock(block) {', 'function placeTarget()'),
                  piece(text, 'function drawPanel() {', '\n  if (!block) {') + '\n}\n',
                  piece(text, 'function drawEdit(block) {', '\n  editHome(target);') + '\n}\n',
                  piece(text, 'function openPicker(tab) {', 'function closePicker()')]
        script = (source('workbench_layout.js') + ENGINE_FAKES + '\n'.join(pieces) + '\n' + steps)
        return run_node(script)

    def test_the_tile_is_read_only_and_named_for_what_it_does(self):
        found = self.run_page(f'const g = {{px: () => 0, tile: 105}}, e = {json.dumps(self.ENGINE)};\n'
                              'const tile = fullEngineTile(e, g, 0, 52, null), stand = fullEngineTile({dsp: 1, id: "full-engine", model: "HD2_AmpNAMEngine", standIn: true}, g, 0, 52, null);\n'
                              'tile.onclick(); const pic = all(tile, n => /enginepic/.test(n.cls || ""))[0];\n'
                              'process.stdout.write(JSON.stringify({words: words(tile), drag: tile.onpointerdown, svg: /<svg/.test(pic.innerHTML), '
                              'img: all(tile, n => n.tag === "img").length, picked, stand: words(stand), standClick: stand.onclick, cls: tile.cls}));')
        self.assertEqual(found['words'][:2], ['NAM Full engine', 'Path 2 · all of DSP 2'])
        self.assertIsNone(found['drag'])                         # (not draggable)
        self.assertTrue(found['svg'])
        self.assertEqual(found['img'], 0)                        # (its own picture, no model picture)
        self.assertEqual(found['picked'], ['block0'])            # (selected: its note)
        self.assertEqual(found['stand'][:1], ['NAM Full engine'])
        self.assertIsNone(found['standClick'])                   # (the stand-in is no block of HX Edit's)

    def test_selected_it_shows_only_its_note(self):
        for layout in ('workbench', 'classicplus'):
            found = self.run_page(f'selected = {json.dumps(self.ENGINE)}; layout = {json.dumps(layout)}; drawPanel(); openPicker("captures"); '
                                  'process.stdout.write(JSON.stringify({words: words({children: panel.children}), '
                                  'buttons: all({children: panel.children}, n => n.tag === "button").length, picking}));')
            self.assertIn('Runs the NAM A2 Full on path 1. It comes and goes with that block.', found['words'], layout)
            self.assertIn('NAM Full engine', found['words'], layout)
            self.assertEqual(found['buttons'], 0, layout)            # (no Change model, no Delete, no bypass)
            self.assertFalse(found['picking'], layout)               # (no picker for it)

    def test_it_cannot_be_deleted(self):
        found = self.run_page(f'removeBlock({json.dumps(self.ENGINE)}); removeBlock({{dsp: 0, id: "block1", model: "HD2_DelayTest"}}); '
                              'process.stdout.write(JSON.stringify(asks));')
        self.assertEqual(found, [['remove', {'dsp': 0, 'id': 'block1'}]])

    def test_the_chain_draws_it_with_its_own_tile(self):
        text = source('workbench.html')
        self.assertIn('if (block.standIn || isFullEngine(block)) return fullEngineTile(block, g, place, y, now);', text)


@unittest.skipUnless(NODE, 'node is not installed')
class FullDeleteTests(unittest.TestCase):
    """Deleting the NAM A2 Full on path 1 is a plain remove (the Floor removes its engine itself); an engine left with no
    Full on path 1 can be removed from its note."""
    run_page = FullEngineTests.run_page
    ENGINE = FullEngineTests.ENGINE
    FULL_BLOCK = {'dsp': 0, 'id': 'block1', 'model': FULL, 'position': 1, 'path': 0, 'enabled': True}

    def test_deleting_the_full_is_one_plain_remove(self):
        # (the Floor removes the Full's engine on path 2 itself, and HX Edit shows it: seen at the unit; never asked here)
        found = self.run_page(f'removeBlock({json.dumps(self.FULL_BLOCK)}); process.stdout.write(JSON.stringify(asks));')
        self.assertEqual(found, [['remove', {'dsp': 0, 'id': 'block1'}]])
        self.assertNotIn('removeFullWithEngine', source('target_binding.js') + source('focus_view.js'))

    def test_an_engine_left_without_a_full_offers_its_removal(self):
        found = self.run_page(f'state.blocks = [{json.dumps(self.ENGINE)}]; selected = state.blocks[0]; drawPanel();\n'
                              'const button = all({children: panel.children}, n => n.tag === "button")[0]; button.onclick();\n'
                              'process.stdout.write(JSON.stringify({words: words({children: panel.children}), button: button.text, asks}));')
        self.assertEqual(found['button'], 'Remove the unused engine')
        self.assertEqual(found['asks'], [['remove', {'dsp': 1, 'id': 'block0'}]])
        self.assertIn('No NAM A2 Full is on path 1: this engine is left over and still takes all of DSP 2.', found['words'])


@unittest.skipUnless(NODE, 'node is not installed')
class StaleEngineTests(unittest.TestCase):
    """The Floor's route removes the Full's engine from path 2 when the Full leaves path 1 (deleted, its model changed,
    its add undone, in the Workbench or in HX Edit), but HX Edit's buffer keeps it (seen at the unit). The driver drops
    it from HX Edit's buffer as soon as a reading shows the Full gone: on its own, outside undo, so an Undo brings back
    the Full only and the Floor puts its own engine back."""
    FULL_BLOCK = {'dsp': 0, 'id': 'block1', 'model': FULL, 'position': 1, 'path': 0}
    ENGINE_BLOCK = {'dsp': 1, 'id': 'block0', 'model': ENGINE, 'position': 0, 'path': 0}
    DELAY = {'dsp': 0, 'id': 'block2', 'model': 'HD2_DelayTest', 'position': 2, 'path': 0}

    def stale(self, before, now, same=True):
        return run_node(source('focus_view.js') + f'\nprocess.stdout.write(JSON.stringify(focusStaleEngine({json.dumps(before)}, {json.dumps(now)}, {json.dumps(same)})));')

    def test_the_full_gone_leaves_its_engine_to_drop(self):
        self.assertEqual(self.stale([self.FULL_BLOCK, self.ENGINE_BLOCK, self.DELAY], [self.ENGINE_BLOCK, self.DELAY]), 'block0')
        # (its model changed away from the Full: the same block, another model)
        self.assertEqual(self.stale([self.FULL_BLOCK, self.ENGINE_BLOCK], [{**self.FULL_BLOCK, 'model': LITE}, self.ENGINE_BLOCK]), 'block0')

    def test_nothing_to_drop_otherwise(self):
        self.assertIsNone(self.stale([self.FULL_BLOCK, self.ENGINE_BLOCK], [self.FULL_BLOCK, self.ENGINE_BLOCK]))            # (the Full still there)
        self.assertIsNone(self.stale([self.FULL_BLOCK, self.ENGINE_BLOCK], [{**self.FULL_BLOCK, 'position': 4}, self.ENGINE_BLOCK]))   # (moved along path 1)
        self.assertIsNone(self.stale([self.ENGINE_BLOCK], [self.ENGINE_BLOCK]))                                              # (no Full before: a leftover, its button)
        self.assertIsNone(self.stale([self.FULL_BLOCK, self.ENGINE_BLOCK], [self.ENGINE_BLOCK], same=False))                 # (another preset)
        self.assertIsNone(self.stale([self.FULL_BLOCK], []))                                                                 # (no engine shown)
        other = {'dsp': 1, 'id': 'block3', 'model': 'HD2_DelayTest', 'position': 3, 'path': 0}
        self.assertIsNone(self.stale([self.FULL_BLOCK, self.ENGINE_BLOCK], [self.ENGINE_BLOCK, other]))                      # (path 2 not the engine's alone)
        self.assertIsNone(self.stale(None, [self.ENGINE_BLOCK]))                                                             # (no reading before)

    def test_the_engine_must_have_been_there_before_too(self):
        # (an engine that came with this reading is not one HX Edit kept)
        self.assertIsNone(self.stale([self.FULL_BLOCK, self.DELAY], [self.ENGINE_BLOCK, self.DELAY]))
        self.assertIsNone(self.stale([self.FULL_BLOCK, {**self.ENGINE_BLOCK, 'id': 'block5'}], [self.ENGINE_BLOCK]))

    def test_the_driver_wiring(self):
        script = source('focus_view.js')
        poll = script[script.index("        onFloor = captures(onFloor); header = presetHeader();"):script.index('      state.captures = onFloor;')]
        self.assertIn('const step = focusEngineStep(engineMemory, state.blocks, presetKey, began, !!(drag || gridJob || snapJob || addFollow || downFollow || loadingIn));', poll)
        self.assertIn('presetKey = p && presetFresh ?', poll)
        self.assertIn('targetBinding.dropEngine(editor, step.drop);', poll)
        self.assertIn("stage: 'engine-drop', id: step.drop", poll)
        self.assertEqual(poll.count("send({type: 'dspNotice', text: FOCUS_ENGINE_KEPT});"), 2)
        self.assertIn("if (/^EditBuffer_(?:DevicePresetChanged|TargetDeviceChanged|PresetContentsWillChange)$/.test(name)) engineMemory = null;", script)
        self.assertIn('pickKey = null; pickTries = 0; engineMemory = null;', script)
        self.assertIn("const FOCUS_ENGINE_KEPT = 'The NAM A2 Full is gone and the Floor has removed its engine, but HX Edit still shows the engine on path 2. "
                      "Select it and click \\u201cRemove the unused engine\\u201d.';", script)
        # the last good header standing in says so, and then never counts
        self.assertIn('presetFresh = read.standIn !== true;', script)
        self.assertIn('return lastPresetHeader ? {...lastPresetHeader, ...(header ? {} : {standIn: true})} : null;', source('nam_view.js'))


@unittest.skipUnless(NODE, 'node is not installed')
class EngineStepTests(unittest.TestCase):
    """focusEngineStep run over sequences of full readings: what it drops, and when."""
    FULL_BLOCK = StaleEngineTests.FULL_BLOCK
    ENGINE_BLOCK = StaleEngineTests.ENGINE_BLOCK
    DELAY = StaleEngineTests.DELAY
    WITH = [FULL_BLOCK, ENGINE_BLOCK, DELAY]
    WITHOUT = [ENGINE_BLOCK, DELAY]
    STEPS = """
let memory = null; const out = [];
for (const [blocks, key, at, busy] of READINGS) {
  if (blocks === 'reset') { memory = null; out.push('reset'); continue; }
  const step = focusEngineStep(memory, blocks, key, at, busy); memory = step.memory; out.push([step.drop, step.still]);
}
process.stdout.write(JSON.stringify(out));"""

    def run_steps(self, readings):
        # readings: [blocks, key, at, busy]; each step's [drop, still]
        return run_node(source('focus_view.js') + self.STEPS.replace('READINGS', json.dumps(readings)))

    def r(self, blocks, at, key='a|0/1', busy=False):
        return [blocks, key, at, busy]

    def drops(self, found):
        return [step if step == 'reset' else step[0] for step in found]

    def test_one_stale_reading_drops_nothing(self):
        self.assertEqual(self.run_steps([self.r(self.WITH, 0), self.r(self.WITHOUT, 2000)]), [[None, None], [None, None]])

    def test_two_readings_apart_drop_it_once(self):
        found = self.run_steps([self.r(self.WITH, 0), self.r(self.WITHOUT, 2000), self.r(self.WITHOUT, 4000), self.r(self.WITHOUT, 6000)])
        self.assertEqual(found, [[None, None], [None, None], ['block0', None], [None, 'block0']])   # (the last: HX Edit kept it after all)

    def test_back_to_back_readings_wait_for_the_gap(self):
        found = self.run_steps([self.r(self.WITH, 0), self.r(self.WITHOUT, 2000), self.r(self.WITHOUT, 2100), self.r(self.WITHOUT, 3000),
                                self.r(self.WITHOUT, 3600)])
        self.assertEqual(self.drops(found), [None, None, None, None, 'block0'])

    def test_the_full_back_in_between_drops_nothing(self):
        found = self.run_steps([self.r(self.WITH, 0), self.r(self.WITHOUT, 2000), self.r(self.WITH, 4000), self.r(self.WITHOUT, 6000)])
        self.assertEqual(self.drops(found), [None, None, None, None])

    def test_another_preset_between_the_readings_drops_nothing(self):
        found = self.run_steps([self.r(self.WITH, 0), self.r(self.WITHOUT, 2000), self.r(self.WITHOUT, 4000, key='a|0/2'),
                                self.r(self.WITHOUT, 6000, key='a|0/2')])
        self.assertEqual(self.drops(found), [None, None, None, None])
        # (another editor, the same preset number: another key)
        found = self.run_steps([self.r(self.WITH, 0), self.r(self.WITHOUT, 2000, key='b|0/1'), self.r(self.WITHOUT, 4000, key='b|0/1')])
        self.assertEqual(self.drops(found), [None, None, None])

    def test_an_unknown_or_stand_in_header_never_counts(self):
        found = self.run_steps([self.r(self.WITH, 0, key=None), self.r(self.WITHOUT, 2000, key=None), self.r(self.WITHOUT, 4000, key=None)])
        self.assertEqual(self.drops(found), [None, None, None])
        # (nor as the confirming reading)
        found = self.run_steps([self.r(self.WITH, 0), self.r(self.WITHOUT, 2000), self.r(self.WITHOUT, 4000, key=None)])
        self.assertEqual(self.drops(found), [None, None, None])

    def test_a_reset_starts_over(self):
        # (a preset event, or the pane off and on, between the readings)
        found = self.run_steps([self.r(self.WITH, 0), self.r(self.WITHOUT, 2000), ['reset', None, 0, False], self.r(self.WITHOUT, 4000),
                                self.r(self.WITHOUT, 6000)])
        self.assertEqual(self.drops(found), [None, None, 'reset', None, None])

    def test_nothing_while_a_gesture_or_load_is_open_and_after_it_closes(self):
        found = self.run_steps([self.r(self.WITH, 0), self.r(self.WITHOUT, 2000), self.r(self.WITHOUT, 4000, busy=True),
                                self.r(self.WITHOUT, 6000, busy=True), self.r(self.WITHOUT, 8000)])
        self.assertEqual(self.drops(found), [None, None, None, None, 'block0'])

    def test_a_refused_drop_is_not_tried_again(self):
        # (the driver says a refusal once; after a drop there is no Full to compare with; still once if HX Edit kept it)
        found = self.run_steps([self.r(self.WITH, 0), self.r(self.WITHOUT, 2000), self.r(self.WITHOUT, 4000), self.r(self.WITHOUT, 6000),
                                self.r(self.WITHOUT, 8000), self.r(self.WITHOUT, 10000)])
        self.assertEqual(self.drops(found), [None, None, 'block0', None, None, None])
        self.assertEqual([step[1] for step in found], [None, None, None, 'block0', None, None])

    def test_a_user_block_on_path_2_is_never_dropped(self):
        two = {'dsp': 1, 'id': 'block1', 'model': 'HD2_DelayTest', 'position': 1, 'path': 0}
        found = self.run_steps([self.r(self.WITH + [two], 0), self.r(self.WITHOUT + [two], 2000), self.r(self.WITHOUT + [two], 4000)])
        self.assertEqual(self.drops(found), [None, None, None])


# target_binding's dropEngine on a fake HX Edit: a remove with flags 0 is no undo step of its own
DROP_FAKE = r"""
let blocks = [{dsp: 0, name: 'block2', model: 'HD2_DelayTest'}, {dsp: 1, name: 'block0', model: 'HD2_AmpNAMEngine'}];
const steps = [], seen = [];
let refuse = false;
const native = {
  0x514bc0: (editor, dsp, name, flags) => { seen.push([dsp, name.text, flags >>> 0]); if (refuse) return -5;
    const at = blocks.findIndex(b => b.dsp === dsp && b.name === name.text); if (at < 0) return -1;
    const gone = blocks.splice(at, 1)[0]; if ((flags >>> 0) & 0x80000000) steps.push([gone]); return 0; },
};
const editorReady = () => true, fail = message => { throw new Error(message); };
const editorEntry = (editor, slot, rva) => rva;
function NativeFunction(rva) { return native[rva]; }
const string = text => ({text}), destroyVariant = () => {};
// (as the real peekModel: {model, index} or null, never the bare symbol)
const peekModel = (editor, dsp, name) => { const b = blocks.find(b => b.dsp === dsp && b.name === name);
  return b ? {model: b.model, index: null} : null; };
"""


@unittest.skipUnless(NODE, 'node is not installed')
class DropEngineBindingTests(unittest.TestCase):
    """The arguments only (dsp 1, the name, flags 0): that flags 0 records no undo step is this fake's rule, from the
    value-write path; HX Edit's own remove is still to be checked at the unit."""
    def run_binding(self, steps):
        binding = source('target_binding.js')
        body = binding[binding.index('  function dropEngine('):]
        body = body[:body.index('\n  }\n') + 4]
        return run_node(DROP_FAKE + body + '\n' + steps)

    def test_it_goes_from_path_2_outside_undo(self):
        found = self.run_binding('dropEngine({}, "block0"); process.stdout.write(JSON.stringify({left: blocks.map(b => b.model), steps: steps.length, seen}));')
        self.assertEqual(found, {'left': ['HD2_DelayTest'], 'steps': 0, 'seen': [[1, 'block0', 0]]})

    def test_a_refusal_is_said(self):
        found = self.run_binding('refuse = true; let said = ""; try { dropEngine({}, "block0"); } catch (e) { said = e.message; }\n'
                                 'process.stdout.write(JSON.stringify(said));')
        self.assertEqual(found, 'dropping the engine was rejected (-5)')

    def test_only_the_engine(self):
        found = self.run_binding('blocks[1].model = "HD2_DelayTest"; let said = ""; try { dropEngine({}, "block0"); } catch (e) { said = e.message; }\n'
                                 'process.stdout.write(JSON.stringify({said, seen, left: blocks.length}));')
        self.assertEqual(found, {'said': 'the block on path 2 is not the NAM Full engine', 'seen': [], 'left': 2})


if __name__ == '__main__':
    unittest.main()
