"""A chain add that fails says what happened and leaves a trace of where it was going.

- The failed add's line in the trace names its target (path, lane, place, what was added) and, for a capture, the type
  the new block's Index was read as.
- A capture added on an empty place whose Index reads as an unexpected type right after the add is read once more after
  a short pause; when it still reads wrong, the block stays (one undo step: one Undo removes it) and the user is told
  that, not "HX Edit did not make that change."
- The driver refuses an add on path 2 while a NAM A2 Full is on path 1 (the Full's engine takes all of DSP 2), with the
  page's own words, on a build with the NAM Full.
- HX Edit's -2 to an add is said plainly.
The binding's, the driver's and the page's own code run here (node); no HX Edit, no device."""
import json
from pathlib import Path
import queue
import re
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
from test_workbench import run_js  # noqa: E402

NODE = shutil.which('node')
FULL, ENGINE, LITE, IR = 'HD2_AmpNAMA2Full', 'HD2_AmpNAMEngine', 'HD2_AmpNAMLite', 'HD2_ImpulseResponse1024'
ENDS = [{'dsp': d, 'id': i, 'model': 'HD2_AppDSPFlow1Input' if i == 'inputA' else 'HD2_AppDSPFlowOutput', 'input': 1, 'output': 1}
        for d in (0, 1) for i in ('inputA', 'outputA')]


def source(name):
    return (ROOT / name).read_text(encoding='utf-8')


def block(dsp, place, model):
    return {'dsp': dsp, 'id': f'block{place + 4 * dsp}', 'model': model, 'position': place, 'path': 0, 'enabled': True}


def run_node(script):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, 'piece.cjs')
        path.write_text(script, encoding='utf-8')
        run = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=30)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout)


# A fake HX Edit for target_binding's own setIndex and addCapture: one undo step per open/close kept when it closes
# with a result >= 0 (as HX Edit does); the new block's Index reads as the types in `reads`, one per read.
BINDING_FAKE = r'''
let blocks = [], undo = 0, group = false, calls = [], waits = [], reads = [], indexReread = null;
const native = {
  0x4ff300: (editor, dsp, symbol, cell, flags) => { blocks.push({name: 'block' + blocks.length, path: cell.value >> 16, position: cell.value & 0xffff, model: symbol.text, index: 1});
    calls.push('add ' + symbol.text); return 0; },
  0x4ffa80: () => { group = true; return 0; },
  0x5044b0: (editor, result) => { if (result >= 0) undo++; group = false; return 0; },
};
const editorReady = () => true, fail = message => { throw new Error('NAM target binding: ' + message); };
const editorEntry = (editor, slot, rva) => rva;
function NativeFunction(rva) { return native[rva]; }
const emptyVariant = () => { const v = {value: 0, writeU32() {}, add: () => ({writeU32: x => { v.value = x; }, writeFloat: x => { v.value = x; }})}; return v; };
const string = text => ({text}), destroyVariant = () => {};
const engines = new Set(['HD2_AmpNAMLite']), IR_MODEL = /^HD2_ImpulseResponse\d{3,4}[A-Za-z]*$/, FULL_MODEL = 'HD2_AmpNAMA2Full';
const anyLast = 128, lastSlot = () => 128;
const blockCells = () => blocks.map(b => ({name: b.name, path: b.path, position: b.position}));
function parameter(state, name) {
  const found = blocks.find(b => b.name === state.blockName);
  if (name === '@model') return {type: 10, value: found.model};
  const type = reads.length ? reads.shift() : 4;
  if (![1, 4, 5, 6, 7, 8, 10, 11].includes(type)) fail('unsupported native parameter type ' + type);
  return {type, value: found.index};
}
function writeValue(editor, dsp, name, key, value, flags) {
  blocks.find(b => b.name === name.text).index = value.value; calls.push('slot ' + value.value);
  if (!group) undo++;
  return 0;
}
function settle(ms) { waits.push(ms); }
'''


def binding_pieces():
    binding = source('target_binding.js')
    set_index = binding[binding.index('  function setIndex('):binding.index("  // HX Edit's own Redo")]
    add = "const stepOpens = open => open, stepCloses = close => close;\n" + binding[binding.index('  function addCapture('):binding.index('  // What the block picker itself does')]
    kinds = binding[binding.index('  const slotKind = '):binding.index('  function editorReady(')]
    return kinds + set_index + add


@unittest.skipUnless(NODE, 'node is not installed')
class CaptureAddTests(unittest.TestCase):
    def add(self, reads, symbol=LITE, slot=5):
        script = (BINDING_FAKE + binding_pieces() + f'\nreads = {json.dumps(reads)};\n'
                  f'let made = null, error = null;\ntry {{ made = addCapture({{}}, 0, 0, 2, {json.dumps(symbol)}, {slot}); }} '
                  'catch (e) { error = e.message; }\n'
                  'process.stdout.write(JSON.stringify({made, error, undo, calls, waits, blocks, reread: indexReread}));')
        return run_node(script)

    def test_a_good_first_read_needs_no_pause(self):
        found = self.add([4])
        self.assertEqual((found['made'], found['error'], found['undo'], found['waits'], found['reread']), ('block0', None, 1, [], None))
        self.assertEqual(found['calls'], [f'add {LITE}', 'slot 5'])

    def test_an_odd_first_read_is_read_again_after_a_short_pause(self):
        for first in (7, 0):                      # (a type outside 4/5/8; a type the binding cannot read at all)
            found = self.add([first, 4])
            self.assertEqual((found['made'], found['error'], found['undo']), ('block0', None, 1), first)
            self.assertEqual(len(found['waits']), 1)
            self.assertTrue(0 < found['waits'][0] <= 100)
            self.assertEqual(found['calls'], [f'add {LITE}', 'slot 5'])
            self.assertEqual(found['blocks'][0]['index'], 5)
            # (said in the add's trace line: target_binding lastReread, focus_view add-capture-one-step)
            self.assertEqual(found['reread'], {'block': 'block0', 'first': 7 if first == 7 else 'unsupported native parameter type 0', 'then': 4})

    def test_two_odd_reads_leave_the_block_as_one_undo_step_and_say_so(self):
        found = self.add([11, 11])
        self.assertEqual((found['made'], found['undo'], len(found['blocks'])), (None, 1, 1))
        self.assertEqual(found['calls'], [f'add {LITE}'])
        self.assertIn('the block was added but its capture could not be set', found['error'])
        self.assertIn('unexpected slot value (type 11, then 11)', found['error'])
        self.assertIsNone(found['reread'])
        found = self.add([11, 0])
        self.assertIn('unsupported native parameter type 0', found['error'])
        self.assertIn('the block was added but its capture could not be set', found['error'])
        found = self.add([1, 1], symbol=IR, slot=3)
        self.assertIn('the block was added but its IR could not be set', found['error'])
        self.assertEqual(found['undo'], 1)

    def test_a_64_bit_whole_number_is_a_slot_too(self):
        # (as HX Edit keeps a block's Index after a snapshot change: a Floor, 2026-12-23; written back as a plain one)
        for kind in (6, 7):
            found = self.add([kind, kind])
            self.assertEqual((found['made'], found['error'], found['calls'][-1]), ('block0', None, 'slot 5'))
            script = (BINDING_FAKE + binding_pieces() + f'\nblocks.push({{name: "block1", path: 0, position: 0, model: {json.dumps(LITE)}, index: 1}});\n'
                      f'reads = [{kind}];\nsetIndex({{}}, 0, "block1", 3);\nprocess.stdout.write(JSON.stringify({{calls, waits, kinds: [4, 5, 6, 7, 8].map(writeKind)}}));')
            self.assertEqual(run_node(script), {'calls': ['slot 3'], 'waits': [], 'kinds': [4, 5, 4, 4, 8]})

    def test_a_refused_add_is_unchanged(self):
        script = (BINDING_FAKE + binding_pieces() + '\nnative[0x4ff300] = () => -2;\n'
                  f'let error = null;\ntry {{ addCapture({{}}, 1, 0, 2, {json.dumps(LITE)}, 5); }} catch (e) {{ error = e.message; }}\n'
                  'process.stdout.write(JSON.stringify({error, undo, waits}));')
        found = run_node(script)
        self.assertEqual(found, {'error': 'NAM target binding: adding the block was rejected (-2)', 'undo': 0, 'waits': []})

    def test_set_index_alone_says_the_type_and_does_not_wait(self):
        # (the IRs drawer's own Index change: not a new block, no pause)
        script = (BINDING_FAKE + binding_pieces() + f'\nblocks.push({{name: "block1", path: 0, position: 0, model: {json.dumps(IR)}, index: 1}});\n'
                  'reads = [11];\nlet error = null;\ntry { setIndex({}, 0, "block1", 3); } catch (e) { error = e.message; }\n'
                  'process.stdout.write(JSON.stringify({error, waits}));')
        found = run_node(script)
        self.assertEqual(found, {'error': 'NAM target binding: unexpected slot value (type 11)', 'waits': []})

    def test_the_pause_is_frida_s_own_sleep(self):
        binding = source('target_binding.js')
        self.assertIn("function settle(ms) { if (typeof Thread !== 'undefined' && Thread.sleep) Thread.sleep(ms / 1000); }", binding)
        self.assertIn('function lastReread() { const found = indexReread; indexReread = null; return found; }', binding)
        self.assertIn('addCapture, lastReread, insertBlock', binding)
        script = source('focus_view.js')
        self.assertIn("const reread = targetBinding.lastReread ? targetBinding.lastReread() : null;", script)
        self.assertIn("stage: 'add-capture-one-step', slot: command.slot, undo: [before, added, undoIndex()], ...(reread ? {reread} : {})});", script)


class DriverWordsTests(unittest.TestCase):
    def test_the_added_block_without_its_capture_is_said_plainly(self):
        out = run_js(['focus_view.js'],
                     '[focusRefusal({message: "NAM target binding: the block was added but its capture could not be set (unexpected slot value (type 7, then 7))"}, 0),'
                     ' focusRefusal({message: "NAM target binding: the block was added but its IR could not be set (x)"}, 1)]')
        self.assertEqual(out, ['The block was added, but its capture could not be set. Undo removes it.',
                               'The block was added, but its IR could not be set. Undo removes it.'])

    def test_the_floors_minus_2_to_an_add_is_said_plainly(self):
        out = run_js(['focus_view.js'],
                     '[focusRefusal({message: "NAM target binding: adding the block was rejected (-2)"}, 1),'
                     ' focusRefusal({message: "NAM target binding: model change was rejected (-2)"}, 1),'
                     ' focusRefusal({message: "NAM target binding: adding the block was rejected (-20)"}, 1),'
                     ' focusRefusal({message: "NAM target binding: adding the block was rejected (-8212)"}, 1)]')
        self.assertEqual(out, ['The Floor refused this block here (not enough DSP, or the place is taken).', None, None, None])

    def test_the_pages_notice_carries_these_words(self):
        # (focusFailureNotice: the notice the catch sends, on any Floor)
        for store in ('true', 'false'):
            out = run_js(['focus_view.js'],
                         f'[focusFailureNotice({{message: "NAM target binding: adding the block was rejected (-2)"}}, {{action: "add", dsp: 1}}, {store}),'
                         f' focusFailureNotice({{message: "NAM target binding: the block was added but its capture could not be set (x)"}}, {{action: "add", dsp: 0}}, {store}),'
                         f' focusFailureNotice({{message: "NAM target binding: adding the block was rejected (-8212)"}}, {{action: "add", dsp: 0}}, {store})]')
            self.assertEqual(out, ['The Floor refused this block here (not enough DSP, or the place is taken).',
                                   'The block was added, but its capture could not be set. Undo removes it.',
                                   'HX Edit did not make that change.'], store)

    def test_a_failed_add_names_its_target_in_the_trace(self):
        out = run_js(['focus_view.js'],
                     '[focusFailedTarget({action: "add", dsp: 1, lane: 0, place: 2, slot: 3, engine: "HD2_AmpNAMLite16"}),'
                     ' focusFailedTarget({action: "add", dsp: 0, lane: 1, place: 4, symbol: "HD2_DelayTest", cab: true}),'
                     ' focusFailedTarget({action: "ir", dsp: 0, id: "block3", slot: 9}),'
                     ' focusFailedTarget({action: "remove", dsp: 0, id: "block3"}),'
                     ' focusFailedTarget({key: "Gain", value: 3})]')
        self.assertEqual(out, [{'dsp': 1, 'lane': 0, 'place': 2, 'slot': 3, 'engine': 'HD2_AmpNAMLite16'},
                               {'dsp': 0, 'lane': 1, 'place': 4, 'symbol': 'HD2_DelayTest'},
                               {'dsp': 0, 'id': 'block3', 'slot': 9}, {}, {}])
        script = source('focus_view.js')
        self.assertIn("...focusFailedTarget(command), ...(error && error.swap && typeof error.swap === 'object' ? error.swap : {})});", script)
        self.assertIn("stage: 'add-follow-failed', error: String(error.message), ...focusFailedTarget({...follow, symbol: follow.model, action: 'add'})", script)


class PathTwoLockTests(unittest.TestCase):
    """focus_view.FocusView.checked_add: nothing is added on path 2 while a NAM A2 Full is on path 1."""

    def setUp(self):
        self.addCleanup(focus_view.set_store_captures, False)
        focus_view.set_store_captures(True, [SimpleNamespace(idx=5, kind=1, layers=0, state='ok'),
                                             SimpleNamespace(idx=3, kind=2, layers=0, state='ok')])

    def view(self, blocks=(), models=(FULL, LITE)):
        view = focus_view.FocusView.__new__(focus_view.FocusView)
        view.queue = queue.Queue()
        view.state = {'blocks': ENDS + list(blocks), 'irs': [{'slot': 4}]}
        lists = [{'name': 'Delay', 'folders': [{'name': 'All', 'models': ['HD2_DelayTest']}]}]
        if FULL in models:
            lists.append({'name': 'NAM Full', 'folders': [{'name': 'All', 'models': [FULL]}]})
        catalog = {'models': {m: {'params': []} for m in (*models, 'HD2_DelayTest')}, 'lists': lists}
        view.catalog = lambda: catalog
        return view

    @staticmethod
    def notices(view):
        found = []
        while not view.queue.empty():
            kind, text = view.queue.get()
            if kind == 'notice':
                found.append(text)
        return found

    def test_path_2_is_refused_with_the_pages_words(self):
        adds = ({'slot': 3, 'engine': LITE}, {'symbol': 'HD2_DelayTest'}, {'symbol': IR, 'slot': 4}, {'slot': 3})
        for add in adds:
            view = self.view([block(0, 1, FULL)])
            self.assertIsNone(view.checked_add({'dsp': 1, 'lane': 0, 'place': 2, **add}), add)
            self.assertEqual(self.notices(view), [focus_view.FULL_LOCK_SAYS], add)

    def test_path_1_and_other_presets_are_unchanged(self):
        view = self.view([block(0, 1, FULL)])
        self.assertEqual(view.checked_add({'dsp': 0, 'lane': 0, 'place': 2, 'slot': 3, 'engine': LITE}),
                         {'action': 'add', 'dsp': 0, 'lane': 0, 'place': 2, 'slot': 3, 'engine': LITE})
        self.assertEqual(self.notices(view), [])
        for blocks, models in (([block(0, 1, LITE)], (FULL, LITE)),     # no Full on path 1
                               ([], (FULL, LITE)),                       # an empty preset
                               ([block(0, 1, FULL)], (LITE,))):          # a build without the NAM Full
            view = self.view(blocks, models)
            self.assertEqual(view.checked_add({'dsp': 1, 'lane': 0, 'place': 2, 'symbol': 'HD2_DelayTest'}),
                             {'action': 'add', 'dsp': 1, 'lane': 0, 'place': 2, 'symbol': 'HD2_DelayTest'}, (blocks, models))
            self.assertEqual(self.notices(view), [])

    def test_the_words_are_the_pages(self):
        layout = source('workbench_layout.js')
        words = re.search(r"const WORKBENCH_FULL_LOCK_WORDS = '([^']*)';", layout).group(1).replace('\\u2019', '’')
        page = source('workbench.html')
        rest = re.search(r"const FULL_LOCK_SAYS = WORKBENCH_FULL_LOCK_WORDS \+ '([^']*)';", page).group(1)
        self.assertEqual(focus_view.FULL_LOCK_SAYS, words + rest)
        self.assertEqual(focus_view.FULL_LOCK_SAYS,
                         'Used by the NAM Full’s engine: nothing else goes on path 2 while the NAM A2 Full is on path 1.')


if __name__ == '__main__':
    unittest.main()
