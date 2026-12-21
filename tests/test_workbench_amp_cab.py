"""Amp+Cab in the Workbench's and Focus Mode's block picker (Nick, 2026-12-08: Amp, Preamp and Cab, but no Amp+Cab).

HX Edit has no Amp+Cab in its catalog file: it makes the category itself as it loads the catalog (0x3c6c50: a copy of
Amp, id 10, put before it), so a picker built from the file (focus_view.catalog) never had it. HX Edit's own picker
(0x21a470) writes an Amp+Cab row as the amp's own symbol with 0x200 more in the flags (the current cabs; 0x100 the
legacy ones). Here: the list, the page's request checked with it, the flag on the native write, the block read back
as an amp with its cab (@type 3) and the swap of an amp to the same amp with its cab. No HX Edit, device or browser."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import msgpack

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))

import focus_view  # noqa: E402

NODE = shutil.which('node')
BRIT, DELUXE, BASS, PRE = 'HD2_AmpBrit2204', 'HD2_AmpUSDeluxeNrm', 'HD2_AmpSVTNrm', 'HD2_PreampBrit2204'


def nul(value):
    if isinstance(value, dict):
        return {nul(k): nul(v) for k, v in value.items()}
    if isinstance(value, list):
        return [nul(v) for v in value]
    return value + '\0' if isinstance(value, str) else value


def resources(folder):
    """A copy of HX Edit's files as the launcher leaves them: Amp and Preamp with the All side nam_catalog puts first."""
    res = Path(folder, 'res')
    (res / 'icons_models').mkdir(parents=True)
    row = lambda symbol, name: {'id': symbol, 'name': name, 'image': 'X.png', 'params': []}
    amps = [row(BRIT, 'Brit 2204'), row(DELUXE, 'US Deluxe Nrm')], [row(BASS, 'SV Beast Nrm')]
    tree = {'categories': [
        {'name': 'Wah', 'id': 9, 'color': '0x00CC00', 'subcategories': [{'name': 'Mono', 'id': 4, 'models': []}]},
        {'name': 'Amp', 'id': 11, 'color': '0xFF0000', 'subcategories': [
            {'name': 'All', 'id': 99, 'models': amps[0] + amps[1]}, {'name': 'Guitar', 'id': 1, 'models': amps[0]},
            {'name': 'Bass', 'id': 2, 'models': amps[1]}]},
        {'name': 'Preamp', 'id': 12, 'color': '0xFF0000', 'subcategories': [
            {'name': 'All', 'id': 99, 'models': [row(PRE, 'Brit 2204')]}, {'name': 'Guitar', 'id': 1, 'models': [row(PRE, 'Brit 2204')]}]}]}
    definitions = [{'symbolicID': symbol, 'name': symbol, 'params': []} for symbol in (BRIT, DELUXE, BASS, PRE)]
    (res / 'HelixModelDefs.bin').write_bytes(msgpack.packb(nul(definitions), use_single_float=True))
    (res / 'HX_ModelCatalog.bin').write_bytes(msgpack.packb(nul(tree), use_single_float=True))
    (res / 'HelixControls.json').write_text('{}', encoding='utf-8')
    return res


class FakePane:
    def __init__(self, command, **_):
        import queue
        self.events = queue.Queue()
        self.stdin, self.stdout = self, self
    def write(self, text): pass
    def flush(self): pass
    def poll(self): return None
    def wait(self, timeout=None): return 0
    def __iter__(self): return iter(self.events.get, None)


class AmpCabListTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.res = resources(folder.name)

    def test_amp_cab_comes_before_amp_with_amps_folders_and_is_marked(self):
        lists = focus_view.catalog(self.res, {})['lists']
        self.assertEqual([group['name'] for group in lists], ['Amp+Cab', 'Amp', 'Preamp'])   # (Wah has no models here: no list)
        amp_cab, amp = lists[0], lists[1]
        self.assertIs(amp_cab['cab'], True)
        self.assertNotIn('cab', amp)
        self.assertEqual(amp_cab['folders'], [{'name': 'Guitar', 'models': [BRIT, DELUXE]}, {'name': 'Bass', 'models': [BASS]}])
        self.assertEqual(amp_cab['folders'], amp['folders'])
        self.assertIsNot(amp_cab['folders'][0]['models'], amp['folders'][0]['models'])    # (a copy, not Amp's own)
        self.assertEqual(amp_cab['tint'], amp['tint'])

    def test_the_cab_list_is_amps_own_marked_and_without_amp_there_is_none(self):
        amp = {'name': 'Amp', 'tint': [1, 2, 3], 'folders': [{'name': 'Guitar', 'models': [BRIT]}]}
        self.assertEqual(focus_view.amp_cab_list(amp),
                         {'name': 'Amp+Cab', 'tint': [1, 2, 3], 'cab': True, 'folders': [{'name': 'Guitar', 'models': [BRIT]}]})
        tree = msgpack.unpackb((self.res / 'HX_ModelCatalog.bin').read_bytes())
        tree['categories\0'] = [c for c in tree['categories\0'] if c['name\0'] != 'Amp\0']
        (self.res / 'HX_ModelCatalog.bin').write_bytes(msgpack.packb(tree, use_single_float=True))
        self.assertEqual([group['name'] for group in focus_view.catalog(self.res, {})['lists']], ['Preamp'])


class AmpCabRequestTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.view = focus_view.FocusView(resources(folder.name), process_factory=FakePane, exe='FocusView.exe')
        self.addCleanup(self.view.close)
        self.view.state = {'blocks': [{'dsp': 0, 'id': 'block1', 'model': BRIT, 'position': 1, 'path': 0},
                                      {'dsp': 0, 'id': 'block2', 'model': DELUXE, 'position': 2, 'path': 0, 'cab': True}]}

    def test_a_row_of_amp_cab_asks_for_the_amp_with_its_cab(self):
        model = lambda block, symbol, **more: self.view.checked_model({'dsp': 0, 'id': block, 'symbol': symbol, **more})
        self.assertEqual(model('block1', BRIT, cab=True), {'action': 'model', 'dsp': 0, 'id': 'block1', 'symbol': BRIT, 'cab': True})
        self.assertEqual(model('block1', DELUXE, cab=True)['cab'], True)
        self.assertEqual(model('block2', DELUXE), {'action': 'model', 'dsp': 0, 'id': 'block2', 'symbol': DELUXE})   # its cab off
        self.assertNotIn('cab', model('block1', DELUXE, cab=False))
        for refused in (model('block1', BRIT),                   # the amp it already is
                        model('block2', DELUXE, cab=True),       # the amp with its cab it already is
                        model('block1', PRE, cab=True),          # only an amp has a cab
                        model('block1', DELUXE, cab='yes'), model('block1', DELUXE, cab=1)):
            self.assertIsNone(refused)

    def test_an_amp_with_its_cab_is_added_on_an_empty_place(self):
        add = lambda **v: self.view.checked_add({'dsp': 0, 'lane': 0, 'place': 5, **v})
        self.assertEqual(add(symbol=BASS, cab=True), {'action': 'add', 'dsp': 0, 'lane': 0, 'place': 5, 'symbol': BASS, 'cab': True})
        self.assertEqual(add(symbol=BASS), {'action': 'add', 'dsp': 0, 'lane': 0, 'place': 5, 'symbol': BASS})
        for refused in (add(symbol=PRE, cab=True), add(slot=12, cab=True), add(symbol=BASS, cab='true')):
            self.assertIsNone(refused)


class PickerFlagTests(unittest.TestCase):
    """Issue #86: HX Edit's own picker adds a flag for the folder a tile is in (HXModelSelectViewController::
    handleUIModelChange, watched on a Floor): 0x300 a folder of id 5 (Stereo, IR's Dual), 0x200 Cab's Dual, 0x100 Cab's
    Dual Legacy, for an add and a model change. Such a folder is kept whole (borrowed tiles too) with its flag; the
    page's request carries it; the checks pass it on only for a model a folder offers with that flag."""

    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        res = Path(folder, 'res')
        (res / 'icons_models').mkdir(parents=True)
        row = lambda symbol: {'id': symbol, 'name': symbol, 'image': 'X.png', 'params': []}
        borrow = lambda symbol, number: {'id': symbol, 'use_subcategory': number}
        tree = {'categories': [
            {'name': 'Delay', 'id': 5, 'color': '0x00CC00', 'subcategories': [
                {'name': 'Mono', 'id': 4, 'models': [row('HD2_DelaySimpleDelay')]},
                {'name': 'Stereo', 'id': 5, 'models': [row('HD2_DelaySimpleDelay'), row('HD2_DelayPingPong'),
                                                       borrow('HD2_DelayMultiPass', 4)]},
                {'name': 'Legacy', 'id': 6, 'models': [row('HD2_DelayOld'), borrow('HD2_DelayOld2', 4)]}]},
            {'name': 'Cab', 'id': 13, 'color': '0xFF0000', 'subcategories': [
                {'name': 'Single', 'id': 9, 'models': [row('HD2_CabMicIr_Tweed')]},
                {'name': 'Dual', 'id': 10, 'models': [row('HD2_CabMicIr_TweedWithPan')]},
                {'name': 'Single Legacy', 'id': 7, 'models': [row('HD2_Cab1x12Old')]},
                {'name': 'Dual Legacy', 'id': 8, 'models': [borrow('HD2_Cab1x12Old', 7)]}]},
            {'name': 'IR', 'id': 14, 'color': '0x808080', 'subcategories': [
                {'name': 'Single', 'id': 4, 'models': [row('HD2_ImpulseResponse1024')]},
                {'name': 'Dual', 'id': 5, 'models': [row('HD2_ImpulseResponse1024Dual')]}]}]}
        symbols = ('HD2_DelaySimpleDelay', 'HD2_DelayPingPong', 'HD2_DelayOld', 'HD2_DelayMultiPass', 'HD2_DelayOld2',
                   'HD2_CabMicIr_Tweed', 'HD2_CabMicIr_TweedWithPan', 'HD2_Cab1x12Old', 'HD2_ImpulseResponse1024',
                   'HD2_ImpulseResponse1024Dual')
        definitions = [{'symbolicID': s, 'name': s, 'params': []} for s in symbols]
        (res / 'HelixModelDefs.bin').write_bytes(msgpack.packb(nul(definitions), use_single_float=True))
        (res / 'HX_ModelCatalog.bin').write_bytes(msgpack.packb(nul(tree), use_single_float=True))
        (res / 'HelixControls.json').write_text('{}', encoding='utf-8')
        self.res = res

    def test_each_folder_carries_the_flag_hx_edits_picker_gives_it(self):
        lists = {group['name']: group['folders'] for group in focus_view.catalog(self.res, {})['lists']}
        self.assertEqual(lists['Delay'], [
            {'name': 'Mono', 'models': ['HD2_DelaySimpleDelay']},
            {'name': 'Stereo', 'models': ['HD2_DelaySimpleDelay', 'HD2_DelayPingPong', 'HD2_DelayMultiPass'], 'flags': 0x300},
            {'name': 'Legacy', 'models': ['HD2_DelayOld']}])                     # (a borrowed tile without a flag: left out)
        self.assertEqual(lists['Cab'], [
            {'name': 'Single', 'models': ['HD2_CabMicIr_Tweed']},
            {'name': 'Dual', 'models': ['HD2_CabMicIr_TweedWithPan'], 'flags': 0x200},
            {'name': 'Single Legacy', 'models': ['HD2_Cab1x12Old']},
            {'name': 'Dual Legacy', 'models': ['HD2_Cab1x12Old'], 'flags': 0x100}])
        self.assertEqual(lists['IR'], [{'name': 'Single', 'models': ['HD2_ImpulseResponse1024']},
                                       {'name': 'Dual', 'models': ['HD2_ImpulseResponse1024Dual'], 'flags': 0x300}])
        self.assertEqual([focus_view.picker_flags(c, {'id': n}) for c, n in
                          (('Delay', 5), ('Delay', 4), ('Cab', 10), ('Cab', 8), ('Cab', 5), ('Amp', 5), ('IR', 5), ('Delay', True))],
                         [0x300, 0, 0x200, 0x100, 0, 0x300, 0x300, 0])

    def view(self, blocks=()):
        view = focus_view.FocusView(self.res, process_factory=FakePane, exe='FocusView.exe')
        self.addCleanup(view.close)
        view.state = {'blocks': list(blocks)}
        return view

    def test_an_add_is_checked_and_passed_on_with_its_flag(self):
        add = lambda **v: self.view().checked_add({'dsp': 0, 'lane': 0, 'place': 5, **v})
        made = lambda symbol, flags: {'action': 'add', 'dsp': 0, 'lane': 0, 'place': 5, 'symbol': symbol, 'flags': flags}
        self.assertEqual(add(symbol='HD2_DelaySimpleDelay', flags=0x300), made('HD2_DelaySimpleDelay', 0x300))
        self.assertEqual(add(symbol='HD2_DelayMultiPass', flags=0x300), made('HD2_DelayMultiPass', 0x300))
        self.assertEqual(add(symbol='HD2_CabMicIr_TweedWithPan', flags=0x200), made('HD2_CabMicIr_TweedWithPan', 0x200))
        self.assertEqual(add(symbol='HD2_Cab1x12Old', flags=0x100), made('HD2_Cab1x12Old', 0x100))
        self.assertEqual(add(symbol='HD2_ImpulseResponse1024Dual', flags=0x300), made('HD2_ImpulseResponse1024Dual', 0x300))
        self.assertEqual(add(symbol='HD2_DelaySimpleDelay'),
                         {'action': 'add', 'dsp': 0, 'lane': 0, 'place': 5, 'symbol': 'HD2_DelaySimpleDelay'})
        self.assertEqual(add(symbol='HD2_DelaySimpleDelay', flags=0)['symbol'], 'HD2_DelaySimpleDelay')
        for refused in (add(symbol='HD2_DelayOld', flags=0x300),                # not offered with that flag
                        add(symbol='HD2_Cab1x12Old', flags=0x200), add(symbol='HD2_DelaySimpleDelay', flags=0x100),
                        add(symbol='HD2_DelaySimpleDelay', flags=0x400), add(symbol='HD2_DelaySimpleDelay', flags=True),
                        add(symbol='HD2_DelaySimpleDelay', flags='0x300'), add(symbol='HD2_DelaySimpleDelay', flags=0x300, cab=True),
                        add(slot=12, flags=0x300)):
            self.assertIsNone(refused)

    def test_a_model_change_carries_the_flag_and_the_same_model_of_the_other_kind_is_a_change(self):
        mono = {'dsp': 0, 'id': 'block1', 'model': 'HD2_DelaySimpleDelay', 'position': 1, 'path': 0}
        stereo = {**mono, 'id': 'block2', 'position': 2, 'stereo': True}
        cab = {'dsp': 0, 'id': 'block3', 'model': 'HD2_Cab1x12Old', 'position': 3, 'path': 0}
        view = self.view([mono, stereo, cab])
        model = lambda block, symbol, **more: view.checked_model({'dsp': 0, 'id': block, 'symbol': symbol, **more})
        self.assertEqual(model('block1', 'HD2_DelaySimpleDelay', flags=0x300),
                         {'action': 'model', 'dsp': 0, 'id': 'block1', 'symbol': 'HD2_DelaySimpleDelay', 'flags': 0x300})
        self.assertEqual(model('block2', 'HD2_DelaySimpleDelay'),               # a stereo block back to mono
                         {'action': 'model', 'dsp': 0, 'id': 'block2', 'symbol': 'HD2_DelaySimpleDelay'})
        self.assertEqual(model('block3', 'HD2_Cab1x12Old', flags=0x100)['flags'], 0x100)   # (a dual cab's kind is not read)
        self.assertIsNone(model('block1', 'HD2_DelaySimpleDelay'))               # the mono block it already is
        self.assertIsNone(model('block2', 'HD2_DelaySimpleDelay', flags=0x300))  # the stereo block it already is
        self.assertIsNone(model('block1', 'HD2_DelayOld', flags=0x300))

    def test_the_page_asks_with_the_tabs_flag(self):
        page = (SRC / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("const flags = !query && !cab && !!folder && Number.isInteger(folder.flags) ? folder.flags : 0;", page)
        self.assertIn("pickModel(block, item.symbol, item.cab, item.flags)", page)
        self.assertIn("const added = flags && !cab ? {flags} : withCab;", page)
        script = (SRC / 'focus_view.js').read_text(encoding='utf-8')
        self.assertIn("targetBinding.addModel(editor, command.dsp, command.lane, command.place, next, !!command.cab, command.flags || 0)", script)
        self.assertIn("targetBinding.setModel(editor, block.dsp, block.id, next, !!command.cab, flags)", script)
        self.assertIn("if (peek(dsp, id, '@stereo') === true) block.stereo = true;", script)


@unittest.skipUnless(NODE, 'Node.js is not installed')
class AmpCabScriptTests(unittest.TestCase):
    def node(self, source):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, 'run.cjs')
            script.write_text(source, encoding='utf-8')
            done = subprocess.run([NODE, str(script)], capture_output=True, text=True, timeout=30, cwd=SRC)
        if done.returncode:
            raise AssertionError(done.stdout + done.stderr)
        return done.stdout

    def test_the_flag_hx_edits_picker_uses_reaches_the_write_and_the_add(self):
        self.assertIn('amp cab probe passed', self.node((ROOT / 'tests' / 'amp_cab_probe.cjs').read_text(encoding='utf-8')
                                                        .replace("require('../src/target_binding.js')",
                                                                 f"require({json.dumps(str(SRC / 'target_binding.js'))})")))

    def test_a_block_of_type_3_is_read_as_an_amp_with_its_cab(self):
        source = (SRC / 'focus_view.js').read_text(encoding='utf-8')
        reader = '''(() => { const values = {
            "0|block0|@model": "HD2_AmpBrit2204", "0|block0|@position": 0, "0|block0|@type": 3,
            "0|block1|@model": "HD2_AmpBrit2204", "0|block1|@position": 1, "0|block1|@type": 1 };
          return (dsp, place, key) => values[dsp + "|" + place + "|" + key]; })()'''
        blocks = json.loads(self.node(source + f'\nprocess.stdout.write(JSON.stringify(focusSnapshot({reader}, null, {{}}, []).blocks));'))
        self.assertEqual([(b['id'], b.get('cab')) for b in blocks], [('block0', True), ('block1', None)])

    def swap(self, block, command):
        script = (SRC / 'focus_view.js').read_text(encoding='utf-8')
        start = script.index('  function swap(command) {')
        body = script[start:script.index('  // The Workbench changes the chain itself', start)]
        source = '''
let tree, calls = [], sent = [];
const targetBinding = {
  peekModel: (editor, dsp, id) => ({model: tree[id].model, index: null}),
  peekValue: (editor, dsp, id, key) => key === '@type' ? (tree[id].cab ? 3 : 1) : undefined,
  setModel: (editor, dsp, id, model, withCab, picked) => { calls.push([id, model, withCab]); tree[id] = {model, cab: !!withCab}; },
};
const FOCUS_AMP_CAB_TYPE = 3, FOCUS_PICKER_FLAGS = [0x100, 0x200, 0x300], editor = {isNull: () => false, add: () => ({readS32: () => calls.length})};
const namEngines = ['HD2_AmpNAMLite'], chainBlock = /^block\\d{1,2}$/, onFloor = [];
let known, changed = false;
const send = message => sent.push(message), endDrag = () => {}, finish = () => {}, costsNow = () => ({});
const focusRoom = () => null, focusCostKey = (model, slot) => model + ':' + slot;
''' + body + f'''
const block = {json.dumps(block)};
tree = {{[block.id]: {{model: block.model, cab: !!block.cab}}}};
known = [{{dsp: 0, ...block}}];
swap({{dsp: 0, id: block.id, ...{json.dumps(command)}}});
process.stdout.write(JSON.stringify({{calls, after: tree[block.id]}}));
'''
        return json.loads(self.node(source))

    def test_an_amp_becomes_the_same_amp_with_its_cab_and_back(self):
        got = self.swap({'id': 'block1', 'model': BRIT}, {'action': 'model', 'symbol': BRIT, 'cab': True})
        self.assertEqual(got['calls'], [['block1', BRIT, True]])
        got = self.swap({'id': 'block1', 'model': BRIT, 'cab': True}, {'action': 'model', 'symbol': BRIT})
        self.assertEqual(got['calls'], [['block1', BRIT, False]])

    def test_the_same_amp_with_its_cab_again_changes_nothing(self):
        self.assertEqual(self.swap({'id': 'block1', 'model': BRIT, 'cab': True}, {'action': 'model', 'symbol': BRIT, 'cab': True})['calls'], [])
        self.assertEqual(self.swap({'id': 'block1', 'model': BRIT}, {'action': 'model', 'symbol': BRIT})['calls'], [])


class AmpCabPageTests(unittest.TestCase):
    """The pages ask with cab true only for a row of the cab list, and mark in use only the same kind of block."""

    def test_the_workbench_carries_the_cab_from_the_row_to_the_ask(self):
        page = (SRC / 'workbench.html').read_text(encoding='utf-8')
        for piece in ("const cab = !query && !!s.group && !!s.group.cab;",
                      "inUse = item.symbol === block.model && !!item.cab === !!block.cab && (item.flags === 0x100 || item.flags === 0x200 || (item.flags === 0x300) === !!block.stereo);",
                      "ask('model', {dsp: block.dsp, id: block.id, symbol, ...added});",
                      "chainAsk('add', {dsp: block.dsp, lane: block.lane, place: block.place, symbol, ...added});",
                      "item.symbol ? pickModel(block, item.symbol, item.cab, item.flags) : pickCapture(block, item.capture);"):
            self.assertIn(piece, page)
        layout = (SRC / 'workbench_layout.js').read_text(encoding='utf-8')
        self.assertIn('asked.symbol === choice.symbol && !!asked.cab === !!choice.cab && (asked.flags || 0) === (choice.flags || 0)', layout)

    def test_focus_mode_carries_the_cab_too(self):
        page = (SRC / 'focus_view.html').read_text(encoding='utf-8')
        self.assertIn("if (cab) ask('model', {dsp: block.dsp, id: block.id, symbol, cab: true});", page)
        self.assertIn("modelRow(symbol, '', group.cab)", page)

    def test_the_script_takes_cab_only_as_true_and_passes_it_on(self):
        script = (SRC / 'focus_view.js').read_text(encoding='utf-8')
        self.assertEqual(script.count('[undefined, true].includes(value.cab)'), 2)          # a model, an add
        self.assertEqual(script.count('(value.flags === undefined || (FOCUS_PICKER_FLAGS.includes(value.flags) && !value.cab))'), 2)
        self.assertIn('targetBinding.setModel(editor, block.dsp, block.id, next, !!command.cab, flags)', script)
        self.assertIn('targetBinding.addModel(editor, command.dsp, command.lane, command.place, next, !!command.cab, command.flags || 0)', script)


if __name__ == '__main__':
    unittest.main()
