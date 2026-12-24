"""The NAM A2 Full's rules for the routes that change a block in HX Edit itself, not through the pages' driver: the NAM
sidebar's and library window's Use, Load and drops, TONE3000's Put on block, the capture and model drops on the chain and
a capture row chosen in HX Edit's model list (tone_view fullRefused -> target_binding fullRefusal). The same rules and
words as focus_view.FocusView._full_refused; only on a build with the NAM Full (the launcher's fullBlock)."""
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import focus_view  # noqa: E402
from test_chain_add_failures import ENGINE, FULL, LITE, NODE, run_node, source  # noqa: E402

DELAY = 'HD2_DelayTest'


def guard_piece():
    binding = source('target_binding.js')
    start = binding.index('  const fullBlock = ')
    end = binding.index('  // Focus Mode: any value of a block', start)
    return binding[start:end]


def body(text, start):
    found = text[text.index(start):]
    return found[:found.index('\n  }\n') + 4]


@unittest.skipUnless(NODE, 'node is not installed')
class FullRefusalTests(unittest.TestCase):
    """target_binding fullRefusal on a fake edit buffer: [{dsp, name, model}]."""

    def refusal(self, chain, at, full=True):
        script = (f'const options = {{fullBlock: {json.dumps(full)}}}, FULL_MODEL = {json.dumps(FULL)};\n'
                  f'const chain = {json.dumps(chain)};\n'
                  'const peekModel = (editor, dsp, name) => { const b = chain.find(c => c.dsp === dsp && c.name === name);'
                  ' return b ? {model: b.model, index: null} : null; };\n'
                  + guard_piece() +
                  f'\nprocess.stdout.write(JSON.stringify(fullRefusal({{}}, {json.dumps(at)})));')
        return run_node(script)

    @staticmethod
    def chain(*blocks):
        return [{'dsp': d, 'name': n, 'model': m} for d, n, m in blocks]

    def test_the_words_are_the_python_guards(self):
        piece = guard_piece()
        for words in (focus_view.FULL_LOCK_SAYS, focus_view.FULL_ENGINE_SAYS, focus_view.FULL_ENGINE_LEFT_SAYS,
                      focus_view.FULL_PLACE_SAYS):
            self.assertIn(f"'{words}'", piece)

    def test_the_engine(self):
        locked = self.chain((0, 'block0', FULL), (1, 'block0', ENGINE))
        left = self.chain((1, 'block0', ENGINE))
        self.assertEqual(self.refusal(locked, {'dsp': 1, 'block': 'block0', 'becomes': LITE}), focus_view.FULL_ENGINE_SAYS)
        self.assertEqual(self.refusal(locked, {'dsp': 1, 'block': 'block0', 'remove': True}), focus_view.FULL_ENGINE_SAYS)
        self.assertEqual(self.refusal(left, {'dsp': 1, 'block': 'block0'}), focus_view.FULL_ENGINE_LEFT_SAYS)
        self.assertIsNone(self.refusal(left, {'dsp': 1, 'block': 'block0', 'remove': True}))

    def test_path_2_while_a_full_is_on_path_1(self):
        locked = self.chain((0, 'block0', FULL), (1, 'block0', ENGINE))
        self.assertEqual(self.refusal(locked, {'dsp': 1, 'block': None, 'becomes': LITE}), focus_view.FULL_LOCK_SAYS)
        self.assertEqual(self.refusal(locked, {'dsp': 0, 'block': 'block0', 'to': 1}), focus_view.FULL_LOCK_SAYS)

    def test_a_block_becomes_a_full_only_where_it_fits(self):
        place = focus_view.FULL_PLACE_SAYS
        self.assertEqual(self.refusal(self.chain((1, 'block0', DELAY)), {'dsp': 1, 'block': 'block0', 'becomes': FULL}), place)
        self.assertEqual(self.refusal(self.chain((0, 'block0', DELAY), (1, 'block0', DELAY)),
                                      {'dsp': 0, 'block': 'block0', 'becomes': FULL}), place)
        self.assertEqual(self.refusal(self.chain((0, 'block0', FULL), (0, 'block1', DELAY)),
                                      {'dsp': 0, 'block': 'block1', 'becomes': FULL}), place)
        self.assertIsNone(self.refusal(self.chain((0, 'block0', DELAY), (1, 'block0', ENGINE)),
                                       {'dsp': 0, 'block': 'block0', 'becomes': FULL}))
        self.assertIsNone(self.refusal(self.chain((0, 'block0', DELAY)), {'dsp': 0, 'block': None, 'becomes': FULL}))

    def test_path_1_edits_beside_a_full_pass(self):
        chain = self.chain((0, 'block0', FULL), (0, 'block1', DELAY), (1, 'block0', ENGINE))
        for at in ({'dsp': 0, 'block': 'block1', 'becomes': LITE}, {'dsp': 0, 'block': None, 'becomes': LITE},
                   {'dsp': 0, 'block': 'block0', 'becomes': DELAY}, {'dsp': 0, 'block': 'block1'},
                   {'dsp': 0, 'block': 'block1', 'remove': True}, {'dsp': 0, 'block': 'block0', 'becomes': FULL}):
            self.assertIsNone(self.refusal(chain, at), at)

    def test_builds_without_the_full_are_unchanged(self):
        chain = self.chain((0, 'block0', FULL), (1, 'block0', ENGINE), (1, 'block1', DELAY))
        for at in ({'dsp': 1, 'block': 'block0', 'becomes': LITE}, {'dsp': 1, 'block': None, 'becomes': LITE},
                   {'dsp': 1, 'block': 'block1', 'becomes': FULL}):
            self.assertIsNone(self.refusal(chain, at, full=False), at)


@unittest.skipUnless(NODE, 'node is not installed')
class ToneViewRouteTests(unittest.TestCase):
    """tone_view: every route that changes a block in HX Edit itself asks fullRefused before it writes."""

    def setUp(self):
        self.view = source('tone_view.js')

    def test_the_helper_says_the_words_by_the_dsp_meter(self):
        helper = body(self.view, '  function fullRefused(editor, at) {')
        script = ('const sent = [];\nconst send = m => sent.push(m);\n'
                  'let targetBinding = {fullRefusal: (editor, at) => at.dsp === 1 ? "no" : null};\n' + helper +
                  '\nconst first = fullRefused({}, {dsp: 1, block: "block0"}), second = fullRefused({}, {dsp: 0, block: null});\n'
                  'targetBinding = null; const third = fullRefused({}, {dsp: 1});\n'
                  'process.stdout.write(JSON.stringify({first, second, third, notices: sent.filter(m => m.type === "dspNotice").map(m => m.text)}));')
        self.assertEqual(run_node(script), {'first': 'no', 'second': None, 'third': None, 'notices': ['no']})

    def pick(self, chain, dsp, name, text):
        """HX Edit's own model list (Classic's "+" and replace): a row chosen for the cell at dsp/name, through
        modelPickAt and target_binding's fullRefusal."""
        script = (f'const options = {{fullBlock: true}}, FULL_MODEL = {json.dumps(FULL)};\n'
                  f'const chain = {json.dumps(chain)};\n'
                  'const peekModel = (editor, dsp, name) => { const b = chain.find(c => c.dsp === dsp && c.name === name);'
                  ' return b ? {model: b.model, index: null} : null; };\n'
                  + guard_piece() + body(self.view, '  function modelPickAt(dsp, name, text) {') +
                  f'\nconst at = modelPickAt({json.dumps(dsp)}, {json.dumps(name)}, {json.dumps(text)});'
                  '\nprocess.stdout.write(JSON.stringify(at ? fullRefusal({}, at) : "no-pick"));')
        return run_node(script)

    def test_a_model_list_row_follows_the_full_rules(self):
        locked = FullRefusalTests.chain((0, 'block0', FULL), (1, 'block4', ENGINE))
        path2 = FullRefusalTests.chain((1, 'block4', DELAY))
        # nothing goes on path 2 while a Full is on path 1, whatever the row
        self.assertEqual(self.pick(locked, 1, '', 'US Deluxe Nrm'), focus_view.FULL_LOCK_SAYS)
        self.assertEqual(self.pick(locked, 1, 'block4', 'US Deluxe Nrm'), focus_view.FULL_ENGINE_SAYS)
        # the Full's row (a NAM category row ends in spaces): only on path 1 with path 2 empty, one per preset
        self.assertEqual(self.pick(path2, 0, '', 'NAM A2 Full  '), focus_view.FULL_PLACE_SAYS)
        self.assertEqual(self.pick([], 1, '', 'NAM A2 Full'), focus_view.FULL_PLACE_SAYS)
        self.assertEqual(self.pick(locked, 0, 'block1', 'NAM A2 Full'), focus_view.FULL_PLACE_SAYS)
        self.assertIsNone(self.pick([], 0, '', 'NAM A2 Full'))
        # path 1 beside a Full, and any row on a build or cell the rules do not touch
        self.assertIsNone(self.pick(locked, 0, 'block1', 'US Deluxe Nrm'))
        self.assertIsNone(self.pick(locked, 0, 'block0', 'US Deluxe Nrm'))
        self.assertEqual(self.pick(locked, 1, '', None), 'no-pick')

    def test_the_model_list_asks_before_hx_edit_takes_a_row(self):
        hook = body(self.view, '  function onModelEvent(controller, event, sender, data, flags) {')
        guards = [m.start() for m in re.finditer(r'modelPickRefused\(controller', hook)]
        self.assertEqual(len(guards), 2, 'both branches (with and without the navigation profile)')
        calls = [m.start() for m in re.finditer(r'modelEvent\(controller, event, sender, data, flags\)', hook)]
        # the navigation branch: after the capture rows, before HX Edit's own handler
        self.assertLess(hook.index('return chooseCapture('), guards[0])
        self.assertLess(guards[0], calls[0])
        # the plain branch: before the row is handed on
        self.assertLess(guards[1], calls[-1])
        helper = body(self.view, '  function modelPickRefused(controller, list, text) {')
        self.assertIn('fullRefused(', helper)
        self.assertIn('clearSelection(', helper)
        # every other build: nothing is read, HX Edit takes the row as before
        self.assertLess(helper.index('targetBinding?.fullBlock !== true'), helper.index('controller.add('))
        self.assertIn('fullRefusal, fullBlock, floorRecordsHeld }', source('target_binding.js'))

    def test_make_nam_block_asks_before_the_block_row(self):
        make = body(self.view, '  function makeNamBlock(gear, options = {}) {')
        self.assertLess(make.index('fullRefused('), make.index('selectRow(categoryList'))

    def test_a_capture_row_chosen_asks_first(self):
        choose = body(self.view, '  function chooseCapture(controller, list, entry) {')
        self.assertLess(choose.index('fullRefused('), choose.index('chooseStoreCapture('))
        self.assertLess(choose.index('fullRefused('), choose.index('namView.setSlot('))

    def test_the_drop_hook_asks_before_any_model_or_capture_drop(self):
        start = self.view.index('    Interceptor.attach(base.add(0x412560), {')
        hook = self.view[start:self.view.index('const full = namDropFull(D, entry);', start)]
        guard = hook.index('fullRefused(')
        self.assertLess(guard, hook.index('targetBinding.setModel('))
        self.assertLess(guard, hook.index('targetBinding.addModel('))
        self.assertRegex(hook[guard - 900:guard], r'entry\.readU32\(\) === XGFI \|\| entry\.readU32\(\) === LBIR')
        self.assertIn('info.writeU8(0);', hook[guard:guard + 300])

    def test_a_refused_drop_changes_nothing(self):
        # test_insert_between's fake HX Edit and drop hook, its guard refusing (onto block1, a model and a capture)
        import test_insert_between as tib
        harness = tib.HARNESS.replace('fullRefused = () => null;', 'fullRefused = (editor, at) => (asked.push(at), "no");'
                                      '\nconst asked = [];')
        hook = self.view[self.view.index('    function insertBetween(D, info, symbol, slot) {'):
                         self.view.index('    Interceptor.attach(base.add(0x513620), {')]
        insert = "const stepOpens = open => open, stepCloses = close => close;\n" + tib.BINDING[tib.BINDING.index('  function insertBlock('):tib.BINDING.index('  // The Workbench: a block removed')]
        blocks = [tib.AMP, tib.IR, tib.COMP]
        for case in ({'blocks': blocks, 'mode': 0, 'row': 0, 'col': 1, 'plan': None},                  # a model onto it
                     {'blocks': blocks, 'mode': 0, 'row': 0, 'col': 1, 'slot': 24, 'plan': None},      # a capture onto it
                     {'blocks': blocks, 'mode': 2, 'row': 0, 'col': 1, 'slot': 24, 'plan': []}):       # between blocks
            result = run_node(harness % {'insert': insert, 'hook': hook} +
                              f'\nconst r = run({json.dumps(case)}); process.stdout.write(JSON.stringify({{calls: r.calls, '
                              'hxEdit: r.hxEdit, refused: dropRefused, asked}));')
            self.assertEqual(result['calls'], [], case)
            self.assertFalse(result['hxEdit'], case)
            self.assertTrue(result['refused'], case)
            self.assertEqual(result['asked'][0]['dsp'], 1, case)
            self.assertEqual(result['asked'][0]['block'], 'block1' if case['mode'] == 0 else None, case)

    def block_move(self, chain, dsp, full=True):
        """HX Edit's own drag of a block in Classic ('sfoL') dropped on path dsp+1, through the real drop hook, the real
        tone_view fullRefused and target_binding fullRefusal (chain: [{dsp, name, model}], the edit buffer)."""
        import test_insert_between as tib
        hook = self.view[self.view.index('    function insertBetween(D, info, symbol, slot) {'):
                         self.view.index('    Interceptor.attach(base.add(0x513620), {')]
        insert = "const stepOpens = open => open, stepCloses = close => close;\n" + tib.BINDING[tib.BINDING.index('  function insertBlock('):tib.BINDING.index('  // The Workbench: a block removed')]
        harness = tib.HARNESS.replace('  fullRefused = () => null;', '  fullRefusedStub = null;')
        script = (f'const options = {{fullBlock: {json.dumps(full)}}}, FULL_MODEL = {json.dumps(FULL)};\n'
                  f'const chain = {json.dumps(chain)};\n'
                  'const peekModel = (editor, dsp, name) => { const b = chain.find(c => c.dsp === dsp && c.name === name);'
                  ' return b ? {model: b.model, index: null} : null; };\n'
                  + guard_piece() + body(self.view, '  function fullRefused(editor, at) {')
                  + harness % {'insert': insert, 'hook': hook} +
                  '\ntargetBinding.fullRefusal = fullRefusal; targetBinding.fullBlock = options.fullBlock;'
                  '\nblocks = []; undo = []; redo = []; group = null; calls = []; sent = [];'
                  '\nconst info = {byte: 2, readU8() { return this.byte; }, writeU8(v) { this.byte = v; }, isNull: () => false};'
                  '\nconst entry = {isNull: () => false, readU32: () => 0x73666f4c};'
                  f'\nconst fields = {{0x8: {{}}, 0x10: {dsp}, 0x14: {{}}, 0x18: {{}}, 0x48: 2, 0x4c: 0, 0x50: 0}};'
                  '\nconst D = {add: o => ({readS32: () => fields[o], readU32: () => fields[o], readPointer: () => fields[o]})};'
                  '\nhook.onEnter.call({context: {ecx: D}}, [null, 0, entry, info]);'
                  '\nprocess.stdout.write(JSON.stringify({hxEdit: info.readU8() !== 0, calls,'
                  ' notices: sent.filter(m => m.type === "dspNotice").map(m => m.text)}));')
        return run_node(script)

    def test_hx_edits_own_block_move_onto_path_2_follows_the_lock(self):
        # (seen 2026-12-13 20:39:07, Classic: the Full dragged from path 1 to path 2; HX Edit and the Floor took it)
        full = FullRefusalTests.chain((0, 'block0', FULL))
        locked = FullRefusalTests.chain((0, 'block0', FULL), (1, 'block4', ENGINE))
        for chain in (full, locked):
            moved = self.block_move(chain, 1)
            self.assertEqual(moved, {'hxEdit': False, 'calls': [], 'notices': [focus_view.FULL_LOCK_SAYS]}, chain)
        # onto path 1 beside the Full, or onto path 2 with no Full: HX Edit's own move, nothing said
        self.assertEqual(self.block_move(full, 0), {'hxEdit': True, 'calls': [], 'notices': []})
        self.assertEqual(self.block_move(FullRefusalTests.chain((0, 'block0', LITE)), 1), {'hxEdit': True, 'calls': [], 'notices': []})
        # a build without the NAM Full: unchanged
        self.assertEqual(self.block_move(full, 1, full=False), {'hxEdit': True, 'calls': [], 'notices': []})

    def test_use_load_and_put_on_block_ask_before_anything_changes(self):
        install = body(self.view, '  function installPermanent(request) {')
        guard = install.index('fullRefused(')
        self.assertLess(guard, install.index('installStore(request)'))
        self.assertLess(guard, install.index('placePermanent('))
        self.assertIn('throw new Error(refused)', install[guard:guard + 300])


class EngineDropTests(unittest.TestCase):
    """The Floor's own engine leaving HX Edit's buffer (focus_view.js -> targetBinding.dropEngine) is not a request:
    it does not go through the guard."""

    def test_drop_engine_is_not_guarded(self):
        binding = source('target_binding.js')
        self.assertNotIn('fullRefusal', body(binding, '  function dropEngine('))
        page = source('focus_view.js')
        self.assertIn('targetBinding.dropEngine(editor, step.drop);', page)
        self.assertNotIn('fullRefusal', page)


class LauncherTests(unittest.TestCase):
    def test_the_binding_knows_a_full_build(self):
        launcher = source('start-hx-edit-nam.pyw')
        self.assertRegex(launcher, r"if focus_view\.FULL_MODEL in focus_view\.model_loads\(exe\.parent / 'res'\):"
                                   r"[\s\S]{0,300}binding_options\['fullBlock'\] = True")


if __name__ == '__main__':
    unittest.main()
