"""A NAM Full capture from the Captures drawer on a store build: dragged onto a "+" of path 1 it adds a NAM A2 Full block
with Model = its store number (one undo step; the Floor puts the Full's engine on path 2 itself, as for a Full picked in
the block picker), dragged or clicked onto a NAM A2 Full block it sets that block's Model. Refused where the Full cannot
go: path 2, a path 2 holding other blocks (the engine takes all of DSP 2), a Full already in the preset, a build without
the NAM Full. Lite rows and IR-slot builds go on as before. The page's, the driver's and the binding's own code run here
(node); no HX Edit, no device."""
import json
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import focus_view  # noqa: E402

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


def block(dsp, place, model, n=None, **more):
    return {'dsp': dsp, 'id': f'block{n if n is not None else place + 4 * dsp}', 'model': model, 'position': place, 'path': 0,
            'enabled': True, **more}


ENDS = [{'dsp': d, 'id': i, 'model': 'HD2_AppDSPFlow1Input' if i == 'inputA' else 'HD2_AppDSPFlowOutput'}
        for d in (0, 1) for i in ('inputA', 'outputA')]
FULL_ROW = {'slot': 5, 'name': 'Jet City', 'icon': '', 'gear': 'amp', 'id': 'a', 'variant': 'full', 'kindName': 'Full', 'state': 'ok'}
LITE_ROW = {'slot': 3, 'name': 'Fig', 'icon': '', 'gear': 'pedal', 'id': 'b', 'variant': 'original', 'kindName': 'Lite', 'state': 'ok'}
MODELS = {FULL: {'name': 'NAM A2 Full'}, ENGINE: {'name': '-'}, LITE: {'name': 'NAM A2 Lite'}}


@unittest.skipUnless(NODE, 'node is not installed')
class FullDropRuleTests(unittest.TestCase):
    """workbenchFullDrop: where a Full row may go and what it asks."""

    def drop(self, item, target, blocks, models=MODELS):
        layout = source('workbench_layout.js')
        return run_node(layout + f'\nprocess.stdout.write(JSON.stringify(workbenchFullDrop({json.dumps(item)}, {json.dumps(target)}, '
                                 f'{json.dumps(blocks)}, {json.dumps(models)})));')

    def test_a_plus_on_path_1_adds_a_full_block_with_its_store_number(self):
        found = self.drop(FULL_ROW, {'dsp': 0, 'lane': 0, 'place': 2}, ENDS + [block(0, 0, LITE)])
        self.assertEqual(found, {'action': 'add', 'value': {'dsp': 0, 'lane': 0, 'place': 2, 'symbol': FULL, 'slot': 5}})

    def test_a_plus_on_path_2_is_refused(self):
        self.assertIsNone(self.drop(FULL_ROW, {'dsp': 1, 'lane': 0, 'place': 0}, ENDS))

    def test_path_2_holding_a_block_leaves_no_room_for_the_engine(self):
        self.assertIsNone(self.drop(FULL_ROW, {'dsp': 0, 'lane': 0, 'place': 1}, ENDS + [block(1, 3, 'HD2_DelayTest')]))
        # (the Full's own engine alone on path 2 is no obstacle: the Floor pairs it with the new Full)
        self.assertEqual(self.drop(FULL_ROW, {'dsp': 0, 'lane': 1, 'place': 1}, ENDS + [block(1, 0, ENGINE)])['action'], 'add')

    def test_one_full_per_preset_but_its_model_can_change(self):
        blocks = ENDS + [block(0, 0, FULL), block(1, 0, ENGINE)]
        self.assertIsNone(self.drop(FULL_ROW, {'dsp': 0, 'lane': 0, 'place': 3}, blocks))
        self.assertEqual(self.drop(FULL_ROW, blocks[-2], blocks),
                         {'action': 'set', 'value': {'dsp': 0, 'id': 'block0', 'key': 'Index', 'value': 5, 'phase': 'single'}})

    def test_a_full_row_never_goes_on_a_lite_block_and_a_lite_row_is_not_a_full(self):
        lite = block(0, 0, LITE)
        self.assertIsNone(self.drop(FULL_ROW, lite, ENDS + [lite]))
        self.assertIsNone(self.drop(LITE_ROW, {'dsp': 0, 'lane': 0, 'place': 2}, ENDS))

    def test_the_new_full_block_is_seen_and_picked_without_its_model_read(self):
        # (focusSnapshot reads a Full block's Model as its fullModel, not as a slot: the add is seen by its model at its place, as an IR's or a
        # capture's by its slot; the pending tile then gives way and the new block is picked)
        add = {'dsp': 0, 'lane': 0, 'place': 2, 'symbol': FULL, 'slot': 5}
        made = ENDS + [block(0, 2, FULL)]
        layout = source('workbench_layout.js')
        found = run_node(layout + f'\nconst add = {json.dumps(add)}, made = {json.dumps(made)};\n'
                         'process.stdout.write(JSON.stringify([workbenchAdded(made, add, "x") && workbenchAdded(made, add, "x").id, '
                         'workbenchPending(made, {action: "add", ...add}, "x").settled, workbenchAdded(made, {...add, place: 3}, "x")]));')
        self.assertEqual(found, ['block2', True, None])

    def test_a_build_without_the_full_or_a_damaged_row_is_refused(self):
        self.assertIsNone(self.drop(FULL_ROW, {'dsp': 0, 'lane': 0, 'place': 2}, ENDS, {LITE: {}}))
        self.assertIsNone(self.drop({**FULL_ROW, 'state': 'damaged'}, {'dsp': 0, 'lane': 0, 'place': 2}, ENDS))


# The page's own Captures drawer: DRAWERS, its click (putLibrary) and the ask a drop makes, with the store row's refusal
# (storeCaptureVersion) as it is; the DOM, the room meter and the host are fakes.
PAGE_FAKES = r'''
const asks = [], toasts = [];
const ask = (name, value) => asks.push([name, value]), chainAsk = (name, value) => asks.push([name, value]), toast = t => toasts.push(t);
const el = () => ({}), image = () => ({}), captureUrls = () => [], namKind = () => 'NAM Amp', expander = () => ({});
const NAM_TINT = [0, 0, 0], RAIL_ICON = {}, svg = () => '', ICON = {};
const VERSION_INFO = {light14: {name: 'Lighter'}, light16: {name: 'Light'}, pedal: {name: 'Pedal'}};
let selected = null;
const current = () => selected, same = (a, b) => !!a && !!b && a.dsp === b.dsp && a.id === b.id;
const isChain = b => /^block\d{1,2}$/.test(b.id), isNam = b => catalog.nam.includes(b.model);
const fitsOn = (b, path) => !(room[path] === false);
'''


@unittest.skipUnless(NODE, 'node is not installed')
class DrawerPageTests(unittest.TestCase):
    """The drawer's drop and click in the page, per build."""

    def page(self, setup, steps):
        text = source('workbench.html')
        drawers = text[text.index('const IR_BLOCK = '):text.index('// ---- the three sizes')]
        version = text[text.index('function captureVersion('):text.index('function pickCapture(')]
        held = text[text.index('function storeHeld(row, variant)'):]
        held = held[:held.index('\n')]
        put = text[text.index('function putLibrary('):text.index('function liftLibrary(')]
        script = (source('workbench_layout.js') + PAGE_FAKES + setup + '\n' + drawers + version + held + '\n' + put +
                  '\nconst kind = DRAWERS.captures;\n' + steps + '\nprocess.stdout.write(JSON.stringify({asks, toasts}));')
        return run_node(script)

    def store(self, models=MODELS, blocks=(), room='{}'):
        rows = [FULL_ROW, LITE_ROW]
        slots = [{'idx': r['slot'], 'name': r['name'], 'state': 'ok', 'id': r['id'], 'variant': r['variant'], 'kindName': r['kindName']}
                 for r in rows]
        lib = {'storeSlots': {'state': 'read', 'lite': True, 'slots': slots}, 'rows': [{'id': 'a', 'name': 'Jet City'}, {'id': 'b', 'name': 'Fig'}],
               'floorStore': {'lite': True, 'variants': {'original': {'state': 'ready', 'words': '', 'blocks': [LITE]}}}}
        return (f'const catalog = {{nam: [{json.dumps(LITE)}], models: {json.dumps(models)}}};\nconst lib = {json.dumps(lib)};\n'
                f'const state = {{blocks: {json.dumps(ENDS + list(blocks))}, captures: [], values: {{}}}};\nconst room = {room};\n'
                'const rowOf = n => kind.items().find(c => c.slot === n);')

    def test_a_full_dropped_on_a_plus_of_path_1_is_one_add_with_its_model(self):
        found = self.page(self.store(blocks=[block(0, 0, LITE)]), 'kind.add({dsp: 0, lane: 0, place: 2}, rowOf(5));')
        self.assertEqual(found, {'asks': [['add', {'dsp': 0, 'lane': 0, 'place': 2, 'symbol': FULL, 'slot': 5}]], 'toasts': []})

    def test_the_places_a_full_row_lights_up(self):
        # (the drag's targets: path 1 with room; not path 2, not a path 1 without room for the Full itself)
        found = self.page(self.store(room='{0: true, 1: true}'),
                          'toasts.push([0, 1].map(p => kind.spot(rowOf(5), p)), [0, 1].map(p => kind.spot(rowOf(3), p)));')
        self.assertEqual(found['toasts'], [[True, False], [True, True]])
        found = self.page(self.store(room='{0: false, 1: true}'), 'toasts.push(kind.spot(rowOf(5), 0));')
        self.assertEqual(found['toasts'], [False])
        found = self.page(self.store(blocks=[block(1, 2, 'HD2_DelayTest')]), 'toasts.push(kind.spot(rowOf(5), 0));')
        self.assertEqual(found['toasts'], [False])
        # (a Full row aims at NAM A2 Full blocks, a Lite row at the Lite blocks)
        found = self.page(self.store(), 'toasts.push(kind.look(rowOf(5)), kind.look(rowOf(3)));')
        self.assertEqual(found['toasts'], [{'tile': 'full-drop', 'drag': 'full-drag'}, {'tile': 'nam-drop', 'drag': 'capture-drag'}])

    def test_a_full_onto_the_full_block_or_clicked_on_it_sets_its_model(self):
        full = block(0, 1, FULL)
        set_ask = ['set', {'dsp': 0, 'id': full['id'], 'key': 'Index', 'value': 5, 'phase': 'single'}]
        found = self.page(self.store(blocks=[full, block(1, 0, ENGINE)]),
                          f'const b = state.blocks.find(x => x.model === {json.dumps(FULL)});\n'
                          'if (kind.fits(b, rowOf(5))) kind.swap(b, rowOf(5));\nselected = b; putLibrary(kind, rowOf(5));')
        self.assertEqual(found, {'asks': [set_ask, set_ask], 'toasts': []})
        # (clicked or dropped while the selected block already plays it: nothing asked)
        found = self.page(self.store(blocks=[full]), f'selected = state.blocks.find(x => x.model === {json.dumps(FULL)}); '
                                                     'state.selected = {dsp: 0, id: selected.id}; state.values = {Index: 5}; putLibrary(kind, rowOf(5)); '
                                                     'kind.swap(selected, rowOf(5));')
        self.assertEqual(found, {'asks': [], 'toasts': []})                # (dropped on it too)

    def test_refused_cases_say_why_with_the_one_full_toast(self):
        # a second Full on a "+", a Full on a build without the NAM Full, a Full on path 2 (a Full clicked on a Lite block:
        # that block becomes the Full, E6: test_a_full_clicked_on_a_nam_block_makes_it_the_full)
        lite, full = block(0, 0, LITE), block(0, 1, FULL)
        second = self.page(self.store(blocks=[lite, full]), 'kind.add({dsp: 0, lane: 0, place: 3}, rowOf(5));')
        no_full = self.page(self.store(models={LITE: {}}), 'kind.add({dsp: 0, lane: 0, place: 3}, rowOf(5));')
        path_2 = self.page(self.store(), 'kind.add({dsp: 1, lane: 0, place: 0}, rowOf(5));')
        for found in (second, no_full, path_2):
            self.assertEqual(found['asks'], [])
            self.assertEqual(len(found['toasts']), 1)
            self.assertIn('Jet City is a NAM Full capture (Model 5). Drag it onto', found['toasts'][0])
        self.assertEqual(len({f['toasts'][0] for f in (second, no_full, path_2)}), 1)     # (one string)

    def test_a_full_clicked_on_a_nam_block_makes_it_the_full(self):
        # (E6: in place, one ask: the block's model and Model, focus_view.checked_capture with the Full as its engine)
        lite = block(0, 0, LITE)
        on_lite = self.page(self.store(blocks=[lite]), 'selected = state.blocks.find(b => b.id === "block0"); putLibrary(kind, rowOf(5));')
        self.assertEqual(on_lite, {'asks': [['capture', {'dsp': 0, 'id': 'block0', 'slot': 5, 'engine': FULL}]], 'toasts': []})
        # the rule that stops it, said with what to do: path 2 not empty, a second Full, a NAM Pedal beside it, path 2
        for blocks, words in (([lite, block(1, 0, LITE)], 'Path 2 must be empty'),
                              ([lite, block(0, 1, FULL)], 'one per preset'),
                              ([lite, block(0, 1, 'HD2_AmpNAMPedal')], 'remove the NAM Pedal first'),
                              ([block(1, 0, LITE)], 'goes on path 1'),
                              ([lite, block(0, 1, LITE), block(0, 2, LITE)], 'takes only one beside it')):
            found = self.page(self.store(blocks=blocks), f'selected = state.blocks.find(b => b.id === {json.dumps(blocks[0]["id"])}); putLibrary(kind, rowOf(5));')
            self.assertEqual(found['asks'], [], words)
            self.assertEqual(len(found['toasts']), 1, words)
            self.assertIn(words, found['toasts'][0])

    def test_a_lite_row_goes_on_as_before(self):
        found = self.page(self.store(blocks=[block(0, 0, FULL)]), 'kind.add({dsp: 1, lane: 0, place: 2}, rowOf(3));')
        self.assertEqual(found, {'asks': [['add', {'dsp': 1, 'lane': 0, 'place': 2, 'slot': 3, 'engine': LITE}]], 'toasts': []})
        self.assertFalse(self.page(self.store(blocks=[block(0, 0, FULL)]),
                                   'toasts.push(kind.fits(state.blocks.find(b => b.id === "block0"), rowOf(3)));')['toasts'][0])

    def test_an_ir_slot_build_is_unchanged(self):
        # (no store: the drawer lists the User IR slots; a capture goes on NAM A2 Lite by its slot, as before)
        setup = (f'const catalog = {{nam: [{json.dumps(LITE)}], models: {json.dumps(MODELS)}}};\nconst lib = {{rows: []}};\n'
                 f'const state = {{blocks: {json.dumps(ENDS)}, captures: [{{slot: 12, name: "Fig", icon: "", gear: "amp"}}], versionCaptures: []}};\n'
                 'const room = {};')
        found = self.page(setup, 'const c = kind.items()[0]; toasts.push(kind.look(c), kind.spot(c, 1)); kind.add({dsp: 1, lane: 0, place: 0}, c);')
        self.assertEqual(found['asks'], [['add', {'dsp': 1, 'lane': 0, 'place': 0, 'slot': 12, 'engine': LITE}]])
        self.assertEqual(found['toasts'], [{'tile': 'nam-drop', 'drag': 'capture-drag'}, True])

    def test_the_drag_uses_the_rows_targets(self):
        text = source('workbench.html')
        lift = text[text.index('function liftLibrary('):text.index('// ---- everything together')]
        self.assertIn('const look = kind.look ? kind.look(c) : kind', lift)
        self.assertIn("target.classList.toggle('off-path', !(kind.spot ? kind.spot(c, Number(target.dataset.dsp)) : fitsOn(engine, Number(target.dataset.dsp))))", lift)
        self.assertIn("under.closest('.tile.' + look.tile)", lift)
        self.assertIn('kind.fits(block, c)', lift)
        self.assertIn("if (block.model === WORKBENCH_FULL) button.classList.add('full-drop');", text)
        self.assertIn('.board.dragging.full-drag .tile.full-drop', text)


class CheckedAddTests(unittest.TestCase):
    """focus_view.FocusView.checked_add: the driver takes a Full add only where the page offers it."""

    def setUp(self):
        self.addCleanup(focus_view.set_store_captures, False)
        focus_view.set_store_captures(True, [SimpleNamespace(idx=5, kind=1, layers=0, state='ok'),
                                             SimpleNamespace(idx=3, kind=2, layers=0, state='ok')])

    def view(self, blocks=(), models=(FULL, LITE)):
        view = focus_view.FocusView.__new__(focus_view.FocusView)
        view.queue = queue.Queue()                                  # (a refusal's words: _full_refused)
        view.state = {'blocks': ENDS + list(blocks)}
        catalog = {'models': {m: {'params': []} for m in models},
                   'lists': [{'name': 'NAM Full', 'folders': [{'name': 'All', 'models': [FULL]}]}] if FULL in models else []}
        view.catalog = lambda: catalog
        return view

    def test_a_full_on_path_1_with_its_store_number(self):
        add = {'dsp': 0, 'lane': 0, 'place': 2, 'symbol': FULL, 'slot': 5}
        self.assertEqual(self.view().checked_add(add), {'action': 'add', 'dsp': 0, 'lane': 0, 'place': 2, 'symbol': FULL, 'slot': 5})
        self.assertIsNotNone(self.view([block(1, 0, ENGINE)]).checked_add(add))

    def test_refused_where_the_page_refuses(self):
        add = {'dsp': 0, 'lane': 0, 'place': 2, 'symbol': FULL, 'slot': 5}
        self.assertIsNone(self.view().checked_add({**add, 'dsp': 1}))                            # path 2
        self.assertIsNone(self.view([block(1, 0, 'HD2_DelayTest')]).checked_add(add))           # path 2 not free for the engine
        self.assertIsNone(self.view([block(0, 0, FULL)]).checked_add(add))                       # one Full per preset
        self.assertIsNone(self.view(models=(LITE,)).checked_add(add))                            # no NAM Full on this build
        self.assertIsNone(self.view().checked_add({**add, 'slot': 3}))                            # a Lite's number, not a Full's
        self.assertIsNone(self.view().checked_add({**add, 'slot': 129}))
        focus_view.set_store_captures(False)
        self.assertIsNone(self.view().checked_add(add))                                           # an IR-slot build

    def test_a_full_blocks_model_is_its_own_knob(self):
        # (a drop or a click on a NAM A2 Full block: the page's 'set' of Index, checked as any knob, a whole number, and
        # named in the values focus_view.js may write for that model, on any block of the chain, not only the selected)
        knob = {'symbolicID': 'Index', 'name': 'Model', 'min': 1, 'max': 128, 'default': 1, 'valueType': 0, 'displayType': 'integer_slider'}
        params = focus_view.parameters({'params': [knob]}, None, {})
        view = self.view([block(0, 1, FULL)])
        catalog = {**view.catalog(), 'models': {FULL: {'params': params}, LITE: {'params': []}}}
        view.catalog = lambda: catalog
        found = view.checked_set({'dsp': 0, 'id': 'block1', 'key': 'Index', 'value': 5, 'phase': 'single'})
        self.assertEqual(found, {'action': 'set', 'dsp': 0, 'id': 'block1', 'key': 'Index', 'phase': 'single', 'value': 5})
        self.assertIsInstance(found['value'], int)
        # (a Lite-store Floor: only a Full of the store's last LIST, not a Lite's number nor an empty one)
        for refused in (3, 128, 7.0):
            self.assertIsNone(view.checked_set({'dsp': 0, 'id': 'block1', 'key': 'Index', 'value': refused, 'phase': 'single'}))
        focus_view.set_store_captures(False)                                       # (an IR-slot build: any number, as before)
        self.assertEqual(view.checked_set({'dsp': 0, 'id': 'block1', 'key': 'Index', 'value': 128, 'phase': 'single'})['value'], 128)
        self.assertIn('Index', focus_view.frida_options({FULL: {'params': params}})['focusParameters'][FULL])
        write = source('focus_view.js')
        write = write[write.index('  function write(command) {'):write.index('  function refresh(window) {')]
        self.assertIn("const allowed = block && (command.key === '@enabled' || (parameters[block.model] || []).includes(command.key));", write)

    def test_a_lite_add_is_unchanged(self):
        # (next to a Full on path 1; path 2 is the Full's engine's then: test_chain_add_failures)
        self.assertEqual(self.view([block(0, 0, FULL)]).checked_add({'dsp': 0, 'lane': 0, 'place': 2, 'slot': 3, 'engine': LITE}),
                         {'action': 'add', 'dsp': 0, 'lane': 0, 'place': 2, 'slot': 3, 'engine': LITE})
        self.assertEqual(self.view().checked_add({'dsp': 1, 'lane': 0, 'place': 2, 'slot': 3, 'engine': LITE}),
                         {'action': 'add', 'dsp': 1, 'lane': 0, 'place': 2, 'slot': 3, 'engine': LITE})

    def test_the_scripts_take_it(self):
        script = source('focus_view.js')
        self.assertIn("(value.symbol === FOCUS_FULL_MODEL && value.dsp === 0 && Number.isInteger(value.slot) && value.slot >= 1 && value.slot <= 128 &&\n"
                      "                    value.engine === undefined)", script)
        self.assertIn('targetBinding.addCapture(editor, command.dsp, command.lane, command.place, next, command.slot);', script)


# target_binding's own addCapture and setIndex on a fake HX Edit that keeps one undo step per open/close, as HX Edit does.
BINDING_FAKE = r'''
let blocks = [], undo = 0, group = false, calls = [];
const native = {
  0x4ff300: (editor, dsp, symbol, cell, flags) => { blocks.push({name: 'block' + blocks.length, path: cell.value >> 16, position: cell.value & 0xffff, model: symbol.text, index: 1});
    if (!group && (flags >>> 0) & 0x80000000) undo++; calls.push('add ' + symbol.text); return 0; },
  0x4ffa80: () => { group = true; return 0; },
  0x5044b0: (editor, result) => { if (result >= 0) undo++; group = false; return 0; },
};
const editorReady = () => true, fail = message => { throw new Error(message); };
const editorEntry = (editor, slot, rva) => rva;
function NativeFunction(rva) { return native[rva]; }
const emptyVariant = () => { const v = {value: 0, writeU32() {}, add: () => ({writeU32: x => { v.value = x; }})}; return v; };
const string = text => ({text}), destroyVariant = () => {};
const engines = new Set(['HD2_AmpNAMLite']), IR_MODEL = /^HD2_ImpulseResponse\d{3,4}[A-Za-z]*$/;
const blockCells = () => blocks.map(b => ({name: b.name, path: b.path, position: b.position}));
function setIndex(editor, dsp, name, slot, flags) { blocks.find(b => b.name === name).index = slot; if (!group && flags !== 0) undo++; calls.push('slot ' + slot); }
'''


@unittest.skipUnless(NODE, 'node is not installed')
class BindingTests(unittest.TestCase):
    def test_a_full_block_with_its_model_is_one_undo_step(self):
        binding = source('target_binding.js')
        start = binding.index('  const liteStore = options.liteStore === true')
        rule = binding[start:binding.index('\n', binding.index('const anyLast', start)) + 1]
        add = binding[binding.index('  function addCapture('):binding.index('  // What the block picker itself does')]
        script = ('const options = {liteStore: true};\n' + BINDING_FAKE + rule + add +
                  f"\nconst made = addCapture({{}}, 0, 0, 2, {json.dumps(FULL)}, 128);\n"
                  "let refused = ''; try { addCapture({}, 0, 0, 3, 'HD2_DelayTest', 5); } catch (e) { refused = e.message; }\n"
                  f"process.stdout.write(JSON.stringify({{made, undo, calls, blocks, refused, last: lastSlot({json.dumps(FULL)})}}));")
        found = run_node(script)
        self.assertEqual(found['undo'], 1)
        self.assertEqual(found['calls'], [f'add {FULL}', 'slot 128'])
        self.assertEqual((found['blocks'][0]['model'], found['blocks'][0]['index']), (FULL, 128))
        self.assertIn('unsupported cell, engine or slot', found['refused'])
        self.assertEqual(found['last'], 128)

    def test_set_index_takes_the_full_block(self):
        binding = source('target_binding.js')
        body = binding[binding.index('  function setIndex('):binding.index('  function setIndex(') + 900]
        self.assertIn('!(engines.has(model.value) || IR_MODEL.test(model.value)) && model.value !== FULL_MODEL', body)



# The block picker's "NAM captures" cards: the page's own choiceFacts, pickRule, pickCapture and putFull, with the DSP
# meter, the host and the DOM as fakes. Loads are the firmware's cost / 100, 75 per DSP.
PICKER_FAKES = r"""
const asks = [], toasts = [], adding = [];
const ask = (name, value) => asks.push([name, value]), chainAsk = (name, value) => asks.push([name, value]), toast = t => toasts.push(t);
const startAdding = name => adding.push(name), drawPanel = () => {}, captureUrls = () => [], namKind = () => 'NAM Amp';
const NAM_TINT = [0, 0, 0], VERSION_INFO = {};
let swapAsked = null, costs = {};
const same = (a, b) => !!a && !!b && a.dsp === b.dsp && a.id === b.id;
const isChain = b => /^block\d{1,2}$/.test(b.id), isNam = b => catalog.nam.includes(b.model);
const fitsOn = (b, path) => !dsp[path] || dsp[path].used + workbenchNamLoad(catalog.loads, b.model) <= dsp[path].budget;
const fullLocked = () => workbenchFullLock(state.blocks, catalog.models), FULL_LOCK_SAYS = 'path 2 is the engine\'s';
"""
LOADS = {LITE: 36, 'HD2_AmpNAMLite16': 28, 'HD2_AmpNAMLite14': 25.75, 'HD2_AmpNAMPedal': 7.5, FULL: 1, ENGINE: 75}
VARIANTS = {'original': {'state': 'ready', 'words': '', 'blocks': [LITE]}, 'light16': {'state': 'ready', 'words': '', 'blocks': ['HD2_AmpNAMLite16']},
            'light14': {'state': 'ready', 'words': '', 'blocks': ['HD2_AmpNAMLite14']}, 'pedal': {'state': 'ready', 'words': '', 'blocks': ['HD2_AmpNAMPedal']}}
CARDS = [{'slot': n, 'name': name, 'icon': '', 'gear': 'amp', 'id': None, 'variant': v, 'kindName': v, 'state': 'ok'}
         for n, name, v in ((1, 'Jet', 'full'), (2, 'Fig', 'original'), (3, 'Oak', 'light16'), (4, 'Elm', 'light14'), (5, 'Ash', 'pedal'))]


@unittest.skipUnless(NODE, 'node is not installed')
class PickerCardTests(unittest.TestCase):
    """The block picker's capture cards: each at its own block's DSP share, a Full placed as the drawer's drop places it."""

    def run_page(self, steps, blocks=(), used=(10, 0), loads=LOADS, store=True, models=MODELS):
        text = source('workbench.html')
        pieces = [text[text.index('const costOf = key => {'):text.index("// (the page's own changes")],
                  text[text.index('function room(block) {'):text.index("// The picker's choices for a block")],
                  text[text.index('function captureVersion('):text.index('// After a model or a capture is clicked')],
                  text[text.index('function choiceFacts(block, space, item) {'):text.index('const choiceKey')],
                  text[text.index('function pickRule(block, item, how) {'):text.index('function replaceLined() {')],
                  text[text.index('const fullEntry = '):text.index('// A capture or an IR dragged')]]
        held = text[text.index('function storeHeld(row, variant)'):]
        pieces.append(held[:held.index('\n')])
        lib = ({'rows': [], 'floorStore': {'lite': True, 'variants': VARIANTS}} if store else {'rows': []})
        setup = (f'const catalog = {{nam: [{json.dumps(LITE)}, "HD2_AmpNAMLite16", "HD2_AmpNAMLite14", "HD2_AmpNAMPedal"], '
                 f'models: {json.dumps(models)}, loads: {json.dumps(loads)}}};\nconst lib = {json.dumps(lib)};\n'
                 f'const state = {{blocks: {json.dumps(ENDS + list(blocks))}, captures: [], versionCaptures: [], selected: null, values: {{}}}};\n'
                 f'const dsp = [{{used: {used[0]}, budget: 75}}, {{used: {used[1]}, budget: 75}}];\n'
                 f'const cards = {json.dumps(CARDS)};\n'
                 'const place = (d, n = 0) => ({dsp: d, id: "", model: "", enabled: true, isPlace: true, lane: 0, place: n});\n'
                 'const facts = (b, c) => choiceFacts(b, room(b), {capture: c});\n')
        script = (source('workbench_layout.js') + PICKER_FAKES + setup + '\n'.join(pieces) + '\n' + steps +
                  '\nprocess.stdout.write(JSON.stringify({asks, toasts, adding, out: typeof out === "undefined" ? null : out}).replace(/[\\u007f-\\uffff]/g, '
                  'c => "\\\\u" + c.charCodeAt(0).toString(16).padStart(4, "0")));')
        return run_node(script)

    def test_each_card_shows_its_own_blocks_share(self):
        found = self.run_page('const out = cards.map(c => facts(place(0), c).mark);')
        self.assertEqual(found['out'], ['1% + DSP 2', '48%', '37%', '34%', '10%'])
        # (the Floor's 0x4f figures when the catalog has them; else its declared ones: Lite 16 2,800, Lite 14 2,575)
        found = self.run_page('const out = cards.map(c => facts(place(0), c).mark);', loads={LITE: 36})
        self.assertEqual(found['out'], ['1% + DSP 2', '48%', '37%', '34%', '10%'])
        found = self.run_page('const out = cards.map(c => facts(place(0), c).mark);', loads={LITE: 36, 'HD2_AmpNAMLite16': 30})
        self.assertEqual(found['out'][2], '40%')

    def test_the_greying_uses_each_cards_own_cost(self):
        # path 1 has 30 of 75 free: the A2 Lite (36) does not fit; Lite 16, Lite 14, Pedal and the Full (1) do
        found = self.run_page('const out = cards.map(c => facts(place(0), c).full);', used=(45, 0))
        self.assertEqual(found['out'], [False, True, False, False, False])
        found = self.run_page('pickRule(place(0, 2), {capture: cards[1]}, "click"); pickRule(place(0, 2), {capture: cards[2]}, "click");', used=(45, 0))
        self.assertEqual(found['asks'], [['add', {'dsp': 0, 'lane': 0, 'place': 2, 'slot': 3, 'engine': 'HD2_AmpNAMLite16'}]])
        self.assertEqual(len(found['toasts']), 1)
        self.assertIn('does not fit', found['toasts'][0])

    def test_a_full_card_on_a_place_of_path_1_adds_its_block(self):
        found = self.run_page('pickRule(place(0, 3), {capture: cards[0]}, "click");', blocks=[block(0, 0, LITE)])
        self.assertEqual(found['asks'], [['add', {'dsp': 0, 'lane': 0, 'place': 3, 'symbol': FULL, 'slot': 1}]])
        self.assertEqual((found['toasts'], found['adding']), ([], ['Jet']))

    def test_a_full_card_where_it_cannot_go_is_greyed_and_says_why(self):
        cases = {'path 2': ('place(1)', [], 'A Full goes on path 1: the Floor puts its engine on path 2'),
                 'path 2 busy': ('place(0, 2)', [block(1, 0, 'HD2_DelayTest')], 'Path 2 must be empty: the Full\u2019s engine there takes all of DSP 2'),
                 'a Full already': ('place(0, 2)', [block(0, 0, FULL)], 'This preset has a NAM A2 Full already (one per preset)')}
        for name, (where, blocks, why) in cases.items():
            found = self.run_page(f'const out = [facts({where}, cards[0]).full, facts({where}, cards[0]).because]; '
                                  f'pickRule({where}, {{capture: cards[0]}}, "click");', blocks=blocks)
            self.assertEqual(found['out'], [True, why], name)
            self.assertEqual((found['asks'], found['toasts']), ([], ['Jet \u00b7 Full: ' + why + '.']), name)
        # on another block: greyed with where it goes; on a NAM A2 Full block: its Model
        lite = block(0, 0, LITE)
        found = self.run_page(f'const out = facts(state.blocks.find(b => b.id === "block0"), cards[0]);', blocks=[lite])
        self.assertEqual((found['out']['full'], found['out']['because']), (True, 'A Full goes on a \u201c+\u201d of path 1 or onto the NAM A2 Full block'))
        found = self.run_page(f'const b = state.blocks.find(b => b.id === "block0"); const out = facts(b, cards[0]); pickCapture(b, cards[0]);',
                              blocks=[block(0, 0, FULL)])
        self.assertEqual((found['out']['full'], found['out']['mark']), (False, 'Model 1'))
        self.assertEqual(found['asks'], [['set', {'dsp': 0, 'id': 'block0', 'key': 'Index', 'value': 1, 'phase': 'single'}]])

    def test_a_build_without_the_full_greys_its_card(self):
        found = self.run_page('const out = facts(place(0), cards[0]).because; pickRule(place(0), {capture: cards[0]}, "click");',
                              models={LITE: {'name': 'NAM A2 Lite'}})
        self.assertEqual(found['out'], 'This Floor\u2019s firmware has no NAM A2 Full block')
        self.assertEqual((found['asks'], found['toasts']), ([], ['Jet \u00b7 Full: This Floor\u2019s firmware has no NAM A2 Full block.']))
        text = source('workbench.html')
        self.assertIn("if (fullEntry(c)) {", text[text.index('function pickCapture('):text.index('// After a model or a capture is clicked')])

    def test_an_ir_slot_build_card_costs_the_a2_lite(self):
        found = self.run_page('state.captures.push({slot: 12, name: "Fig", icon: "", gear: "amp"}); '
                              'const out = facts(place(1), state.captures[0]).mark; pickRule(place(1), {capture: state.captures[0]}, "click");', store=False)
        self.assertEqual(found['out'], '48%')
        self.assertEqual(found['asks'], [['add', {'dsp': 1, 'lane': 0, 'place': 0, 'slot': 12, 'engine': LITE}]])

if __name__ == '__main__':
    unittest.main()
