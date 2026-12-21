"""A capture or a model dropped BETWEEN two blocks of the chain (Classic): ONE undo step that one Undo takes back
whole and one Redo puts back whole, the block never a plain IR or on slot 1 in between. Seen live on 2026-12-06: a
capture dropped between two blocks went in as HX Edit's IR paste, then two more writes made it a NAM block and set
its slot, three Undos; a model went in as HX Edit's paste of a favorite file (1.5 to 4.7 s).

The editor now inserts the block itself (tone_view insertBetween, target_binding insertBlock): the blocks after the
place move as HX Edit's own drop would move them (its own list of moves, 0x263fa0), then the block is added with its
slot, all inside one undo step. The drop hook's own code and insertBlock's own code run here against a fake HX Edit
that keeps one undo step per open/close (and per write with the top bit outside one), as HX Edit does. HX Edit's list
of moves is given per case (reading it from HX Edit's memory, plannedMoves, needs HX Edit). No HX Edit, device or
browser."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TONE = (ROOT / 'src' / 'tone_view.js').read_text(encoding='utf-8')
BINDING = (ROOT / 'src' / 'target_binding.js').read_text(encoding='utf-8')
NODE = shutil.which('node')

HARNESS = r'''
// ---- a fake HX Edit edit buffer: blocks of one path, its undo list ----
let blocks, undo, redo, group, calls, sent, full;
const copy = () => JSON.parse(JSON.stringify(blocks));
function record(before) { undo.push(before); redo = []; }
const native = {
  0x5123c0: (editor, dsp, name, cell, flags) => { const at = cell.value;
    if (blocks.some(b => b.path === at >> 16 && b.position === (at & 0xffff))) return -1;
    const b = blocks.find(x => x.name === name.text); const before = copy();
    b.path = at >> 16; b.position = at & 0xffff; if (!group && (flags >>> 0) & 0x80000000) record(before); calls.push('move ' + name.text); return 0; },
  0x4ff300: (editor, dsp, symbol, cell, flags) => { const at = cell.value;
    if (full) { calls.push('add refused'); return -8611; }   // (HX Edit: "Operation failed due to DSP overload")
    if (blocks.some(b => b.path === at >> 16 && b.position === (at & 0xffff))) return -1;
    const before = copy(); let k = 0; while (blocks.some(b => b.name === 'block' + k)) k++;
    blocks.push({name: 'block' + k, path: at >> 16, position: at & 0xffff, model: symbol.text, index: 1});
    if (!group && (flags >>> 0) & 0x80000000) record(before); calls.push('add ' + symbol.text); return 0; },
  0x4ffa80: () => { group = copy(); return 0; },
  // (closed with a refusal, HX Edit keeps no step and puts nothing back: endCompoundOperation completes the step only
  // for a result >= 0, and its undo manager has no way to cancel one: Mac disassembly, docs/MAC-PLAN.md 3-3b)
  0x5044b0: (editor, result) => { if (result >= 0) record(group); group = null; return 0; },
};
// ---- target_binding's own insertBlock, on that fake ----
const editorReady = () => true, fail = message => { throw new Error(message); };
const editorEntry = (editor, slot, rva) => rva;
function NativeFunction(rva) { return native[rva]; }
const emptyVariant = () => { const v = {value: 0, writeU32() {}, add: () => ({writeU32: x => { v.value = x; }})}; return v; };
const string = text => ({text}), destroyVariant = () => {};
const symbolPattern = /^[A-Za-z0-9_]{3,64}$/, engines = new Set(['HD2_AmpNAMLite']), IR_MODEL = /^HD2_ImpulseResponse\d{3,4}[A-Za-z]*$/;
const blockCells = () => blocks.map(b => ({name: b.name, path: b.path, position: b.position}));
function setIndex(editor, dsp, name, slot, flags) {
  const before = copy(); blocks.find(b => b.name === name).index = slot;
  if (!group && flags !== 0) record(before); calls.push('slot ' + slot);
}
%(insert)s
const targetBinding = {
  insertBlock,
  addCapture: (editor, dsp, row, col, symbol, slot) => { calls.push('addCapture ' + symbol + ' ' + slot); return 'blockX'; },
  addModel: (editor, dsp, row, col, symbol) => { calls.push('addModel ' + symbol); },
  setModel: (editor, dsp, name, symbol) => { calls.push('setModel ' + name + ' ' + symbol); },
  setIndex: (editor, dsp, name, slot) => { calls.push('setIndex ' + name + ' ' + slot); },
  peekModel: (editor, dsp, name) => { const b = blocks.find(x => x.name === name); return b ? {model: b.model, index: b.index} : null; },
};
// ---- what the drop hook sees ----
const XGFI = 0x58474649, LBIR = 0x6c626972, REPLACE = 0;
const base = {add: offset => offset};
let hook = null, plan = null, droppingDrag = null, dropMode = null, dropRefused = false, dropReplace = false, irReplace = null;
let pickerNamFollow = null, runNamFollow = null;
const Interceptor = {attach: (target, callbacks) => { if (target === 0x412560) hook = callbacks; }};
const send = message => sent.push(message), undim = () => {}, namDropFull = () => null, namRoomOn = () => null,
  fullRefused = () => null;   // (the NAM A2 Full's rules: tests/test_full_guard_js.py)
const namView = {isNamSlot: () => true, clearIrPick: () => {}, installedCaptures: () => [], queueSidebarAction: () => {}};
const cursorController = () => ({isNull: () => true}), controllerReady = () => false, block = () => '';
const plannedMoves = () => plan;
const cellAt = (model, row, col) => { const b = blocks.find(x => x.path === row && x.position === col);
  return {isNull: () => !b, readU32: () => 0, empty: !b, name: b ? b.name : ''}; };
const cellEmpty = object => object.empty ? 1 : 0, blockName = object => object.name;
%(hook)s

function run(c) {
  blocks = c.blocks; full = !!c.full; undo = []; redo = []; group = null; calls = []; sent = []; plan = c.plan; pickerNamFollow = null;
  const start = copy();
  const info = {byte: 2, readU8() { return this.byte; }, writeU8(v) { this.byte = v; }, isNull: () => false};
  const entry = c.slot ? {isNull: () => false, readU32: () => LBIR, add: () => ({readPointer: () => ({readU32: () => c.slot - 1})})}
                       : {isNull: () => false, readU32: () => XGFI};
  const fields = {0x8: {}, 0x10: 1, 0x14: {}, 0x18: {}, 0x48: c.mode, 0x4c: c.row, 0x50: c.col};
  const D = {add: o => ({readS32: () => fields[o], readU32: () => fields[o], readPointer: () => fields[o]})};
  droppingDrag = {window: {}, fromPicker: c.picker !== false, symbol: c.slot ? null : 'HD2_CompressorDeluxeComp'};
  const args = [null, 0, entry, info];
  hook.onEnter.call({context: {ecx: D}}, args);
  const result = {after: copy(), steps: undo.length, hxEdit: info.readU8() !== 0, calls,
                  trace: sent.filter(m => m.reason === 'drop-replace').map(m => m.stage)};
  const sort = list => list.sort((a, b) => a.name < b.name ? -1 : 1);
  result.undoneEqualsStart = false; result.redoneEqualsAfter = false;
  if (undo.length) {
    const after = copy(); blocks = undo.pop(); redo.push(after);
    result.undoneEqualsStart = JSON.stringify(sort(copy())) === JSON.stringify(sort(start));
    undo.push(copy()); blocks = redo.pop();
    result.redoneEqualsAfter = JSON.stringify(sort(copy())) === JSON.stringify(sort(after));
  }
  return result;
}
'''

AMP = {'name': 'block0', 'path': 0, 'position': 0, 'model': 'HD2_AmpSoldano', 'index': 0}
IR = {'name': 'block1', 'path': 0, 'position': 1, 'model': 'HD2_ImpulseResponse1024', 'index': 9}
COMP = {'name': 'block2', 'path': 0, 'position': 2, 'model': 'HD2_CompressorRedSqueeze', 'index': 0}


@unittest.skipUnless(NODE, 'Node.js is not installed')
class InsertBetweenTests(unittest.TestCase):
    def drop(self, case):
        insert = BINDING[BINDING.index('  function insertBlock('):BINDING.index('  // The Workbench: a block removed')]
        start = TONE.index('    function insertBetween(D, info, symbol, slot) {')
        hook = TONE[start:TONE.index('    Interceptor.attach(base.add(0x513620), {', start)]
        source = HARNESS % {'insert': insert, 'hook': hook}
        source += f'\nprocess.stdout.write(JSON.stringify(run({json.dumps(case)})));'
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, 'insert.cjs')
            script.write_text(source, encoding='utf-8')
            done = subprocess.run([NODE, str(script)], capture_output=True, text=True, timeout=30)
        if done.returncode:
            self.fail(done.stderr)
        return json.loads(done.stdout)

    def place(self, result, name):
        block = next(b for b in result['after'] if b['name'] == name)
        return block['path'], block['position']

    def assertOneStep(self, result):
        self.assertFalse(result['hxEdit'], 'HX Edit must not insert it again')
        self.assertEqual(result['steps'], 1)
        self.assertTrue(result['undoneEqualsStart'], 'one Undo puts the chain back exactly')
        self.assertTrue(result['redoneEqualsAfter'], 'one Redo puts the insert back whole')

    def test_capture_after_a_block_is_one_step_on_its_slot(self):
        result = self.drop({'blocks': [AMP, IR], 'mode': 3, 'row': 0, 'col': 0, 'slot': 24,
                            'plan': [{'name': 'block1', 'row': 0, 'col': 2}]})
        self.assertOneStep(result)
        new = next(b for b in result['after'] if b['name'] == 'block2')
        self.assertEqual((new['path'], new['position'], new['model'], new['index']), (0, 1, 'HD2_AmpNAMLite', 24))
        self.assertEqual(self.place(result, 'block1'), (0, 2))
        # the block is added on its engine and gets its slot inside the step: never a plain IR, never slot 1 after it
        self.assertEqual(result['calls'], ['move block1', 'add HD2_AmpNAMLite', 'slot 24'])
        self.assertIn('inserted', result['trace'])

    def test_capture_before_a_block_goes_on_that_blocks_place(self):
        result = self.drop({'blocks': [AMP, IR], 'mode': 2, 'row': 0, 'col': 1, 'slot': 17,
                            'plan': [{'name': 'block1', 'row': 0, 'col': 2}]})
        self.assertOneStep(result)
        new = next(b for b in result['after'] if b['name'] == 'block2')
        self.assertEqual((new['position'], new['index']), (1, 17))

    def test_a_capture_from_the_nam_tab_is_inserted_the_same_way(self):
        result = self.drop({'blocks': [AMP, IR], 'mode': 3, 'row': 0, 'col': 0, 'slot': 17, 'picker': False,
                            'plan': [{'name': 'block1', 'row': 0, 'col': 2}]})
        self.assertOneStep(result)
        self.assertEqual(result['calls'], ['move block1', 'add HD2_AmpNAMLite', 'slot 17'])

    def test_two_blocks_shift_in_hx_edits_order(self):
        result = self.drop({'blocks': [AMP, IR, COMP], 'mode': 3, 'row': 0, 'col': 0, 'slot': 24,
                            'plan': [{'name': 'block2', 'row': 0, 'col': 3}, {'name': 'block1', 'row': 0, 'col': 2}]})
        self.assertOneStep(result)
        self.assertEqual(self.place(result, 'block1'), (0, 2))
        self.assertEqual(self.place(result, 'block2'), (0, 3))
        self.assertEqual(result['calls'][:2], ['move block2', 'move block1'])

    def test_a_model_between_blocks_is_one_quick_step(self):
        result = self.drop({'blocks': [AMP, IR], 'mode': 3, 'row': 0, 'col': 0, 'slot': None,
                            'plan': [{'name': 'block1', 'row': 0, 'col': 2}]})
        self.assertOneStep(result)
        self.assertEqual(result['calls'], ['move block1', 'add HD2_CompressorDeluxeComp'])

    def test_no_plan_is_left_to_hx_edit_untouched(self):
        # (HX Edit would move a split or a mixer, or has no plan: plannedMoves gives null)
        result = self.drop({'blocks': [AMP, IR], 'mode': 3, 'row': 0, 'col': 0, 'slot': 24, 'plan': None})
        self.assertTrue(result['hxEdit'])
        self.assertEqual(result['steps'], 0)
        self.assertEqual(result['calls'], [])
        self.assertIn('insert-left-to-hx-edit', result['trace'])

    def test_a_plan_that_does_not_add_up_is_left_to_hx_edit_untouched(self):
        # the place is still taken after the moves (here: no move at all), and a move onto a taken place
        for plan in ([], [{'name': 'block1', 'row': 0, 'col': 0}], [{'name': 'block9', 'row': 0, 'col': 2}]):
            with self.subTest(plan=plan):
                result = self.drop({'blocks': [AMP, IR], 'mode': 3, 'row': 0, 'col': 0, 'slot': 24, 'plan': plan})
                self.assertTrue(result['hxEdit'])
                self.assertEqual(result['steps'], 0)
                self.assertEqual(result['calls'], [])

    def test_an_insert_zone_of_another_kind_is_left_to_hx_edit(self):
        result = self.drop({'blocks': [AMP, IR], 'mode': 1, 'row': 0, 'col': 0, 'slot': None,
                            'plan': [{'name': 'block1', 'row': 0, 'col': 2}]})
        self.assertTrue(result['hxEdit'])
        self.assertEqual(result['calls'], [])

    def test_empty_place_and_onto_block_drops_are_unchanged(self):
        empty = self.drop({'blocks': [AMP, IR], 'mode': 2, 'row': 0, 'col': 3, 'slot': 24, 'plan': None})
        self.assertEqual(empty['calls'], ['addCapture HD2_AmpNAMLite 24'])
        model_empty = self.drop({'blocks': [AMP, IR], 'mode': 2, 'row': 0, 'col': 3, 'slot': None, 'plan': None})
        self.assertEqual(model_empty['calls'], ['addModel HD2_CompressorDeluxeComp'])
        onto = self.drop({'blocks': [AMP, IR], 'mode': 0, 'row': 0, 'col': 1, 'slot': None, 'plan': None})
        self.assertEqual(onto['calls'], ['setModel block1 HD2_CompressorDeluxeComp'])
        for result in (empty, model_empty, onto):
            self.assertFalse(result['hxEdit'])
            self.assertNotIn('inserted', result['trace'])

    def test_a_refused_add_puts_the_moved_blocks_back(self):
        # A capture between two blocks on a DSP HX Edit counts as full: the blocks after the place have moved when the
        # add is refused (-8611). They are moved back inside the step, so the chain is as it was, with no step to undo.
        result = self.drop({'blocks': [AMP, IR, COMP], 'mode': 3, 'row': 0, 'col': 0, 'slot': 24, 'full': True,
                            'plan': [{'name': 'block2', 'row': 0, 'col': 3}, {'name': 'block1', 'row': 0, 'col': 2}]})
        self.assertEqual(sorted((b['name'], b['path'], b['position']) for b in result['after']),
                         [('block0', 0, 0), ('block1', 0, 1), ('block2', 0, 2)])
        self.assertEqual(result['steps'], 0)
        self.assertEqual(result['calls'], ['move block2', 'move block1', 'add refused', 'move block1', 'move block2'])
        self.assertFalse(result['hxEdit'])                                  # (refused: said, not left to HX Edit)
        self.assertIn('insert-failed', result['trace'])


if __name__ == '__main__':
    unittest.main()
