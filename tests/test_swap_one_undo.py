"""A capture dropped on a NAM block of another engine (the Workbench's Captures drawer, focus_view swap): the engine and
its slot are ONE undo step, as a capture added on an empty place is. Seen live on 2026-12-06: the swap was two steps
(the model, then the slot), and the first Undo left the block on the new engine and IR slot 1, "Not in the NAM
library". The Workbench's own swap() runs here against a fake HX Edit that keeps one undo step per call, as HX Edit does
for target_binding's setModel, setIndex and setModelCapture (swap_capture_probe.cjs checks that last one against
HX Edit's own undo rule). No HX Edit, device or browser."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
FOCUS = (ROOT / 'src' / 'focus_view.js').read_text(encoding='utf-8')
NODE = shutil.which('node')
LITE16, A2LITE, PEDAL = 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite', 'HD2_DistNAMPedal'

HARNESS = r'''
const ENGINES = %(engines)s;
let tree, undo, redo, sent;
const copy = () => JSON.parse(JSON.stringify(tree));
const step = change => { undo.push(copy()); redo = []; change(); };
const targetBinding = {
  peekModel: (editor, dsp, id) => ({model: tree[id].model, index: tree[id].index}),
  // a new model gets HX Edit's defaults: slot 1, a plain IR
  setModel: (editor, dsp, id, model) => step(() => { tree[id].model = model; tree[id].index = 1; }),
  setIndex: (editor, dsp, id, slot) => step(() => { tree[id].index = slot; }),
  setModelCapture: (editor, dsp, id, model, slot) => step(() => { tree[id].model = model; tree[id].index = slot; }),
};
const editor = {isNull: () => false, add: () => ({readS32: () => undo.length})};
const namEngines = ENGINES, chainBlock = /^block\d{1,2}$/, onFloor = [];
let known, changed = false;
const send = message => sent.push(message), endDrag = () => {}, finish = () => {}, costsNow = () => ({});
const focusRoom = () => null, focusCostKey = (model, slot) => model + ':' + slot;
%(swap)s
function run(block, command, then) {
  tree = {[block.id]: {model: block.model, index: block.slot}}; undo = []; redo = []; sent = [];
  known = [{dsp: 0, id: block.id, model: block.model, slot: block.slot}];
  swap({dsp: 0, id: block.id, ...command});
  const result = {after: copy(), steps: undo.length, trace: sent.filter(m => m.stage === 'swap')};
  if (undo.length) { redo.push(copy()); tree = undo.pop(); result.undone = copy();
                     undo.push(copy()); tree = redo.pop(); result.redone = copy(); }
  return result;
}
'''


@unittest.skipUnless(NODE, 'Node.js is not installed')
class SwapOneUndoTests(unittest.TestCase):
    def swap(self, block, command):
        start = FOCUS.index('  function swap(command) {')
        body = FOCUS[start:FOCUS.index('  // The Workbench changes the chain itself', start)]
        source = HARNESS % {'engines': json.dumps([A2LITE, LITE16, PEDAL]), 'swap': body}
        source += f'\nprocess.stdout.write(JSON.stringify(run({json.dumps(block)}, {json.dumps(command)})));'
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, 'swap.cjs')
            script.write_text(source, encoding='utf-8')
            done = subprocess.run([NODE, str(script)], capture_output=True, text=True, timeout=30)
        if done.returncode:
            raise AssertionError(done.stderr)
        return json.loads(done.stdout)

    def test_a_capture_on_another_engine_is_one_undo_step(self):
        # (the live case: Jcm800, NAM A2 Lite slot 18, dropped on a NAM Lite 16 block on slot 29)
        got = self.swap({'id': 'block1', 'model': LITE16, 'slot': 29}, {'action': 'capture', 'engine': A2LITE, 'slot': 18})
        self.assertEqual(got['after'], {'block1': {'model': A2LITE, 'index': 18}})
        self.assertEqual(got['steps'], 1)
        self.assertEqual(got['undone'], {'block1': {'model': LITE16, 'index': 29}}, 'one Undo: the old engine on its slot')
        self.assertEqual(got['redone'], {'block1': {'model': A2LITE, 'index': 18}}, 'one Redo: the new engine on its slot')
        self.assertEqual(got['trace'][0]['undo'], [0, 1])

    def test_a_capture_on_the_same_engine_is_its_slot_alone(self):
        got = self.swap({'id': 'block1', 'model': A2LITE, 'slot': 18}, {'action': 'capture', 'engine': A2LITE, 'slot': 20})
        self.assertEqual((got['after'], got['steps']), ({'block1': {'model': A2LITE, 'index': 20}}, 1))
        self.assertEqual(got['undone'], {'block1': {'model': A2LITE, 'index': 18}})

    def test_a_capture_with_no_engine_named_keeps_the_blocks_own(self):
        got = self.swap({'id': 'block1', 'model': LITE16, 'slot': 29}, {'action': 'capture', 'slot': 18})
        self.assertEqual((got['after'], got['steps']), ({'block1': {'model': LITE16, 'index': 18}}, 1))

    def test_another_model_is_still_one_step_of_its_own(self):
        got = self.swap({'id': 'block1', 'model': 'HD2_AmpBrit2204', 'slot': None}, {'action': 'model', 'symbol': 'HD2_AmpUSDeluxeNrm'})
        self.assertEqual((got['after']['block1']['model'], got['steps']), ('HD2_AmpUSDeluxeNrm', 1))
        self.assertEqual(got['undone']['block1']['model'], 'HD2_AmpBrit2204')

    def test_a_nam_block_made_a_full_in_place_is_one_undo_step(self):
        # (E6: Put on block / Put on Floor as Full with a NAM block selected: the NAM A2 Full with its Model, one step)
        full = 'HD2_AmpNAMA2Full'
        got = self.swap({'id': 'block1', 'model': A2LITE, 'slot': 18}, {'action': 'capture', 'engine': full, 'slot': 7})
        self.assertEqual((got['after'], got['steps']), ({'block1': {'model': full, 'index': 7}}, 1))
        self.assertEqual(got['undone'], {'block1': {'model': A2LITE, 'index': 18}}, 'one Undo: the NAM block on its own number')
        # (the Full itself: its Model alone)
        got = self.swap({'id': 'block1', 'model': full, 'slot': 7}, {'action': 'capture', 'engine': full, 'slot': 9})
        self.assertEqual((got['after'], got['steps']), ({'block1': {'model': full, 'index': 9}}, 1))

    def test_the_same_capture_again_changes_nothing(self):
        got = self.swap({'id': 'block1', 'model': A2LITE, 'slot': 18}, {'action': 'capture', 'engine': A2LITE, 'slot': 18})
        self.assertEqual(got['steps'], 0)


def test_set_model_capture_is_one_undo_step_under_hx_edits_own_rule():
    """target_binding.setModelCapture against a fake edit buffer that keeps undo steps as HX Edit 3.82 does."""
    import pytest
    if not NODE:
        pytest.skip('node not installed')
    done = subprocess.run([NODE, str(ROOT / 'tests' / 'swap_capture_probe.cjs')], capture_output=True, text=True, timeout=30, cwd=ROOT / 'src')
    assert done.returncode == 0, done.stdout + done.stderr
    assert 'swap capture probe passed' in done.stdout


if __name__ == '__main__':
    unittest.main()
