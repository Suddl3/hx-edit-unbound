"""Mac slice 9-2: a Floor whose capture store holds its NAM Lite captures (or only Pedal ones). The launcher says it to
the scripts as the .pyw does, and tone_macos.js binds such a block by its store number and puts a stored capture on it
(tone_view.js storeSlotOf, installStore). No HX Edit, no device."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import floor_firmware  # noqa: E402
import focus_view  # noqa: E402
from floor_firmware import KIND_FULL, KIND_LITE, KIND_PEDAL  # noqa: E402
from test_mac_floor_store import FLOORS, LAUNCHER, READY, mac, store_floor  # noqa: E402

NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
WINDOWS = (SRC / 'tone_view.js').read_text(encoding='utf-8')
LITE = store_floor((KIND_FULL, KIND_LITE))
PEDAL = store_floor((KIND_PEDAL,))
ID = 'c' * 64


def body_of(name):
    start = TONE.index(name)
    return TONE[start:TONE.index('\n  }\n', start) + 5]


class TheOptions(unittest.TestCase):
    def test_the_view_is_told_as_the_pyw_tells_it(self):
        for floor in FLOORS:
            got = mac(floor)[0].view_options()
            lite, pedal = floor_firmware.lite_store(floor), floor_firmware.pedal_store(floor)
            self.assertEqual(got.get('liteStore'), True if lite else None, floor)
            self.assertEqual(got.get('pedalStore'), True if pedal and not lite else None, floor)
            self.assertEqual(got.get('storeBlocks'),
                             {variant: list(floor_firmware.store_blocks(floor, variant))
                              for variant in ('original', 'light16', 'light14', 'pedal')} if lite else None, floor)
        self.assertTrue(mac(LITE)[0].view_options()['liteStore'])
        self.assertTrue(mac(PEDAL)[0].view_options()['pedalStore'])

    def test_the_binding_gets_the_views_flag(self):
        import tempfile
        from test_mac_full_rules import launcher
        module = launcher()
        with tempfile.TemporaryDirectory() as folder:
            engines = {'supportedEngines': list(module.NAM_ENGINES)}
            for options, more in (({}, {}), ({'liteStore': True}, {'liteStore': True}), ({'pedalStore': True}, {'pedalStore': True}),
                                  ({'liteStore': True, 'pedalStore': True}, {'liteStore': True})):
                self.assertEqual(module.binding_options(Path(folder), options), {**engines, **more})

    def test_the_panes_know_before_their_options_are_made(self):
        before = dict(focus_view.STORE_CAPTURES)
        try:
            for floor in FLOORS:
                mac(floor)[0].tell_panes()
                self.assertEqual((focus_view.STORE_CAPTURES['lite'], focus_view.STORE_CAPTURES['pedal']),
                                 (floor_firmware.lite_store(floor), floor_firmware.pedal_store(floor)), floor)
        finally:
            focus_view.STORE_CAPTURES.clear()
            focus_view.STORE_CAPTURES.update(before)
        main = LAUNCHER[LAUNCHER.index('def main():'):]
        self.assertLess(main.index('store_now = FloorStoreMac('), main.index('store_now.tell_panes()'))
        self.assertLess(main.index('store_now.tell_panes()'), main.index('run_editor('))

    def test_the_launcher_hands_them_on(self):
        self.assertIn('binding_options=binding_options(resources, options)', LAUNCHER)
        self.assertIn("tone_options.update({key: options[key] for key in ('liteStore', 'pedalStore') if key in options})", LAUNCHER)


def run_js(body):
    head = TONE[TONE.index('function toneLibraryOpen('):TONE.index('// HX Edit 3.82 arm64.')]
    script = 'const AUDITION_SLOT = 128;\n' + head + '\nconst result = {};\n(async () => {\n' + body + \
        '\nconsole.log(JSON.stringify(result)); })().catch(e => { console.error(e); process.exit(1); });'
    output = subprocess.run([NODE], input=script, capture_output=True, text=True, encoding='utf-8', timeout=30)
    if output.returncode:
        raise AssertionError(output.stderr)
    return json.loads(output.stdout)


@unittest.skipUnless(NODE, 'node is not installed')
class TheRules(unittest.TestCase):
    def test_which_blocks_play_a_store_number(self):
        got = run_js("""
const read = (options, model, slot) => toneStoreSlot(toneStoreKind(options), {model, slot});
const lite = {liteStore: true}, pedal = {pedalStore: true};
result.kinds = [{}, lite, pedal, {liteStore: true, pedalStore: true}, {liteStore: 1}].map(toneStoreKind);
result.slots = [read({}, 'HD2_AmpNAMLite', 5), read(lite, 'HD2_AmpNAMLite', 5), read(lite, 'HD2_AmpNAMPedal', 128),
  read(lite, 'HD2_AmpNAMLite', 129), read(lite, 'HD2_AmpNAMLite', null), read(lite, 'HD2_IR', 5),
  read(pedal, 'HD2_AmpNAMLite', 5), read(pedal, 'HD2_AmpNAMPedal', 7)];""")
        self.assertEqual(got['kinds'], ['', 'lite', 'pedal', 'lite', ''])
        self.assertEqual(got['slots'], [None, 5, 128, None, None, None, None, 7])

    def test_a_request_with_a_store_number_is_checked_as_windows_checks_it(self):
        got = run_js("""
const ask = (store, more) => toneLibraryRequest({action: 'use', identity: '%s', targetVersion: 3, ...more}, {bound: true, version: 3}, store);
const L = 'HD2_AmpNAMLite', L16 = 'HD2_AmpNAMLite16', L14 = 'HD2_AmpNAMLite14', P = 'HD2_AmpNAMPedal';
result.fine = [ask('lite', {store: 1, model: L}), ask('lite', {store: 128, model: L, version: 'light14'}),
  ask('lite', {store: 3, model: L16, version: 'light14'}), ask('lite', {store: 3, model: P, version: 'pedal'}),
  ask('lite', {store: 3}), ask('pedal', {store: 3, model: P, version: 'pedal'}), ask('pedal', {model: L}), ask('', {model: L})];
result.number = [0, 129, 1.5, '3', null].map(store => ask('lite', {store, model: L}));
result.block = [ask('lite', {store: 3, model: L14}), ask('lite', {store: 3, model: L14, version: 'light16'}),
  ask('lite', {store: 3, model: P}), ask('lite', {store: 3, model: 'toString'})];
result.version = ask('lite', {store: 3, model: L, version: 'full'});
result.elsewhere = [ask('', {store: 3, model: L}), ask('pedal', {store: 3, model: L})];
result.irslot = [ask('lite', {model: L}), ask('lite', {action: 'load', model: L}), ask('pedal', {model: P, version: 'pedal'})];
result.stale = ask('lite', {store: 3, model: L, targetVersion: 2});
result.identity = ask('lite', {store: 3, model: L, identity: 'x'});""" % ID)
        self.assertEqual(got['fine'], [''] * 8)
        self.assertEqual(set(got['number']), {'Unknown store number. Nothing was changed.'})
        self.assertEqual(set(got['block']), {'This version does not play in that block.'})
        self.assertEqual(got['version'], 'Unknown capture version.')
        self.assertEqual(set(got['elsewhere']), {'This Floor keeps NAM Lite captures in User IR slots. Nothing was changed.'})
        for words in (got['number'][0], got['block'][0], got['version'], got['elsewhere'][0]):
            self.assertIn(words, WINDOWS)
        for words in got['irslot']:
            self.assertRegex(words, 'capture store.*Nothing was changed')
        self.assertIn('changed', got['stale'])
        self.assertIn('identity', got['identity'])

    def test_the_versions_each_block_plays_are_windows(self):
        def table(text, name):
            found = re.search(r'const ' + name + r' = (\{[^}]*\});', text).group(1)
            return run_js(f'result.table = {found};')['table']
        self.assertEqual(table(TONE, 'TONE_STORE_BLOCK_VERSIONS'), table(WINDOWS, 'STORE_BLOCK_VERSIONS'))

    def test_such_a_block_takes_no_preview_and_is_named_by_its_number(self):
        got = run_js("""
result.refused = tonePreviewRefusal({model: 'HD2_AmpNAMLite', slot: 5, store: true});
result.pedal = tonePreviewRefusal({model: 'HD2_AmpNAMPedal', slot: 128, store: true});
result.plain = tonePreviewRefusal({model: 'HD2_AmpNAMLite', slot: 5, store: false});
result.label = toneLibraryLabel('block3', 'Clean', 5, true);
const at = storeTarget => toneLibraryTarget({id: 1, version: 1, bound: true, label: 'x', blockSlot: 128, blockModel: 'HD2_AmpNAMLite', storeTarget});
result.store = at(true); result.ir = at(false);""")
        self.assertTrue(got['refused'].startswith('Preview on this Floor comes later'))
        self.assertEqual(got['pedal'], got['refused'])
        self.assertIn(got['refused'], WINDOWS)
        self.assertEqual(got['plain'], '')
        self.assertEqual(got['label'], 'block3 · Model 5')
        self.assertEqual((got['store']['blockSlot'], got['store']['bound']), (128, True))
        self.assertNotIn('preview slot', got['store']['text'])
        self.assertIn('preview slot', got['ir']['text'])


INSTALL = r"""
const block = {model: 'HD2_AmpNAMLite', index: 4}, log = [], undo = {n: 10};
let refusal = null, broken = '', deaf = false;
const editor = 'editor', controller = 'controller', send = m => log.push(m.reason);
const main = async f => f(), dspOf = () => 1, undoIndex = () => undo.n, blockOf = () => 'block3';
const until = async f => { for (let k = 0; k < 3; k++) { const r = f(); if (r) return r; } return null; };
const requireTarget = s => { if (s.gone) throw new Error('The target changed.'); };
const readSelected = () => ({controller: 'rebuilt', editor, position: 'p', block: 'block3', slot: block.index, store: true});
const store = 'lite';
const binding = {
  peekModel: () => ({model: block.model, index: block.index}), peekSlot: () => block.index,
  fullRefusal: (e, at) => { log.push(['full', at]); return refusal; }, undo: () => { undo.n--; log.push('undo'); },
  setIndex: (e, dsp, name, n) => { log.push(['setIndex', dsp, name, n]); if (!deaf) block.index = n; undo.n++; },
  setModelCapture: (e, dsp, name, model, n) => { log.push(['setModelCapture', dsp, name, model, n]); undo.n++;
    if (broken) throw new Error(broken); block.model = model; block.index = n; }};
const state = () => ({editor, controller, block: 'block3', position: 'p', key: 'p|block3', index: undo.n, valid: true});
"""


@unittest.skipUnless(NODE, 'node is not installed')
class TheInstall(unittest.TestCase):
    def run_install(self, body):
        return run_js(INSTALL + body_of('  async function installStore(state, request) {') +
                      body_of('  function rollBack(state, switching, text, uploaded) {') + """
const go = async (request, s = state()) => { log.length = 0;
  try { return {answer: await installStore(s, request), log: [...log], state: s, block: {...block}}; }
  catch (error) { return {error: error.message, log: [...log], block: {...block}}; } };
""" + body)

    def writes(self, answer):
        return [line for line in answer['log'] if isinstance(line, list) and line[0] != 'full']

    def test_the_number_alone_when_the_block_plays_the_version(self):
        got = self.run_install("result.a = await go({store: 128, model: 'HD2_AmpNAMLite', version: 'light14'});"
                               "result.same = await go({store: 128, model: 'HD2_AmpNAMLite'});")
        self.assertEqual(got['a']['answer'], {'storeSlot': 128})
        self.assertEqual(self.writes(got['a']), [['setIndex', 1, 'block3', 128]])
        state = got['a']['state']
        self.assertEqual((state['index'], state['blockModel'], state['blockSlot'], state['storeTarget'], state['controller']),
                         (11, 'HD2_AmpNAMLite', 128, True, 'rebuilt'))
        self.assertEqual((got['same']['answer'], self.writes(got['same'])), ({'storeSlot': 128}, []))

    def test_the_model_and_number_as_one_step(self):
        got = self.run_install("result.a = await go({store: 7, model: 'HD2_AmpNAMPedal', version: 'pedal'});")
        self.assertEqual(self.writes(got['a']), [['setModelCapture', 1, 'block3', 'HD2_AmpNAMPedal', 7]])
        self.assertEqual(got['a']['block'], {'model': 'HD2_AmpNAMPedal', 'index': 7})

    def test_a_refusal_writes_nothing(self):
        got = self.run_install("""
refusal = 'The Full needs path 1.'; result.full = await go({store: 7, model: 'HD2_AmpNAMPedal', version: 'pedal'});
refusal = null; block.model = 'HD2_AmpBrit'; result.other = await go({store: 7, model: 'HD2_AmpNAMLite'});
block.model = 'HD2_AmpNAMLite'; result.gone = await go({store: 7, model: 'HD2_AmpNAMLite'}, {...state(), gone: true});""")
        self.assertEqual(got['full']['error'], 'The Full needs path 1.')
        self.assertIn(['full', {'dsp': 1, 'block': 'block3', 'becomes': 'HD2_AmpNAMPedal'}], got['full']['log'])
        self.assertEqual(got['other']['error'], 'Select a NAM block in HX Edit first. Nothing was changed.')
        self.assertEqual(got['gone']['error'], 'The target changed.')
        for answer in got.values():
            self.assertEqual(self.writes(answer), [])

    def test_a_half_taken_change_is_undone_and_an_unconfirmed_one_said(self):
        got = self.run_install("""
broken = 'NAM target binding: write was rejected (-1)'; result.half = await go({store: 7, model: 'HD2_AmpNAMPedal', version: 'pedal'});
broken = ''; deaf = true; result.deaf = await go({store: 9, model: 'HD2_AmpNAMLite'});""")
        self.assertIn('undo', got['half']['log'])
        self.assertIn('put back on NAM A2 Lite', got['half']['error'])
        self.assertEqual(got['deaf']['error'], 'Could not confirm Model 9 on the selected NAM block. Check it in HX Edit.')


@unittest.skipUnless(NODE, 'node is not installed')
class TheSelectedBlock(unittest.TestCase):
    def test_its_store_number_is_read_only_when_no_slot_control_shows(self):
        got = run_js("""
const table = {}, editor = {isNull: () => false, readPointer: () => ({equals: other => other === table})}, librarianTable = table;
let selectedController = {isNull: () => false}, shown = null, block = {model: 'HD2_AmpNAMLite', slot: 128};
const editorOf = () => editor, positionOf = () => 'p', blockOf = () => 'block3', dspOf = () => 0;
const nam = {modelSlot: () => shown}, binding = {peekModel: () => block, peekSlot: () => block.slot};
const read = (options, control, model) => {
  const store = toneStoreKind(options); shown = control; block.model = model;
""" + body_of('  function storeSlotAt(editor, dsp, block) {') + body_of('  function readSelected() {') + """
  const seen = readSelected(); return seen && [seen.slot, seen.store]; };
const lite = {liteStore: true}, pedal = {pedalStore: true};
result.seen = [read(lite, null, 'HD2_AmpNAMLite'), read(pedal, null, 'HD2_AmpNAMPedal'), read(pedal, 5, 'HD2_AmpNAMLite'),
  read(pedal, null, 'HD2_AmpNAMLite'), read({}, null, 'HD2_AmpNAMLite'), read({}, 5, 'HD2_AmpNAMLite'), read(lite, null, 'HD2_Amp')];""")
        self.assertEqual(got['seen'], [[128, True], [128, True], [5, False], None, None, [5, False], None])


class TheWiring(unittest.TestCase):
    def test_a_store_number_never_reaches_the_ir_route(self):
        install = body_of('  async function install(state, request) {')
        self.assertLess(install.index('if (request.store !== undefined) return installStore(state, request);'),
                        install.index('verifiedCaptureSlot'))
        self.assertIn('toneLibraryRequest(request, state, store)', TONE)

    def test_recovery_leaves_such_a_block_alone(self):
        # (its number 128 is store number 128, not the preview slot)
        self.assertIn('seen && !seen.store && {dsp', body_of('  function recoverLeftover() {'))
        by_name = body_of('  async function releaseByName(state, request, trial) {')
        self.assertIn('seen && !seen.store && {dsp', by_name)
        self.assertIn('storeSlotAt(state.editor, record.dsp, record.block) === null', by_name)


if __name__ == '__main__':
    unittest.main()
