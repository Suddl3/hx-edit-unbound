"""Mac slice 8-3: the NAM A2 Full's rules in the Mac binding (target_binding_macos.js), as target_binding.js has them:
fullRefusal (the same rules and words as focus_view.FocusView._full_refused), dropEngine (the Floor's own engine off
path 2 in HX Edit's buffer, flags 0), the Full's Model and the store numbers up to 128 (fullBlock, liteStore,
pedalStore), the second read of a fresh block's Index (lastReread), and the launcher's fullBlock when the copy's model
definitions have the NAM A2 Full. The replays run on test_mac_target_binding's model of HX Edit."""

import json
import os
from pathlib import Path
import importlib.util
import re
import sys
import tempfile
import unittest

import msgpack

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import focus_view  # noqa: E402
from test_mac_target_binding import NODE, TheBinding  # noqa: E402

MAC = (SRC / 'target_binding_macos.js').read_text(encoding='utf-8')
WIN = (SRC / 'target_binding.js').read_text(encoding='utf-8')
FULL, ENGINE, LITE, PEDAL, DELAY = ('HD2_AmpNAMA2Full', 'HD2_AmpNAMEngine', 'HD2_AmpNAMLite', 'HD2_AmpNAMPedal',
                                    'HD2_DelayVintageDigital')
ENGINES = ['HD2_AmpNAMLite', 'HD2_AmpNAMPedal']


def launcher():
    spec = importlib.util.spec_from_file_location('mac_launcher_full', SRC / 'start-hx-edit-nam-macos.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def piece(text, start, end):
    """The source from start up to (not including) end."""
    at = text.index(start)
    return text[at:text.index(end, at)]


@unittest.skipUnless(NODE, 'node is not installed')
class FullRefusal(unittest.TestCase):
    run_js = TheBinding.run_js

    def refusal(self, chain, at, full=True):
        """The Mac binding's answer for a chain [(dsp, name, model)] in the edit buffer."""
        out = self.run_js(f"""
const b = mac.installTargetBindingMac({{supportedEngines: {json.dumps(ENGINES)}, fullBlock: {json.dumps(full)}}}, symbols);
for (const [dsp, name, model] of {json.dumps(chain)}) buffer[`${{dsp}}|${{name}}|@model`] = [10, model];
result.words = b.fullRefusal(editor, {json.dumps(at)});
result.fullBlock = b.fullBlock;
""")
        self.assertEqual(out['writes'], [])           # (read-only)
        self.assertEqual(out['chainLog'], [])
        self.assertEqual(out['result']['fullBlock'], full)
        return out['result']['words']

    def test_the_words_and_the_rules_are_windows(self):
        rules = piece(MAC, '  const FULL_WORDS = {', '\n  }\n') + '\n  }\n'
        self.assertEqual(rules, piece(WIN, '  const FULL_WORDS = {', '\n  }\n') + '\n  }\n')
        for words in (focus_view.FULL_LOCK_SAYS, focus_view.FULL_ENGINE_SAYS, focus_view.FULL_ENGINE_LEFT_SAYS,
                      focus_view.FULL_PLACE_SAYS):
            self.assertIn(f"'{words}'", rules)

    def test_the_engine(self):
        locked = [(0, 'block0', FULL), (1, 'block0', ENGINE)]
        left = [(1, 'block0', ENGINE)]
        self.assertEqual(self.refusal(locked, {'dsp': 1, 'block': 'block0', 'becomes': LITE}), focus_view.FULL_ENGINE_SAYS)
        self.assertEqual(self.refusal(locked, {'dsp': 1, 'block': 'block0', 'remove': True}), focus_view.FULL_ENGINE_SAYS)
        self.assertEqual(self.refusal(left, {'dsp': 1, 'block': 'block0'}), focus_view.FULL_ENGINE_LEFT_SAYS)
        self.assertIsNone(self.refusal(left, {'dsp': 1, 'block': 'block0', 'remove': True}))

    def test_path_2_while_a_full_is_on_path_1(self):
        locked = [(0, 'block0', FULL), (1, 'block0', ENGINE)]
        self.assertEqual(self.refusal(locked, {'dsp': 1, 'block': None, 'becomes': LITE}), focus_view.FULL_LOCK_SAYS)
        self.assertEqual(self.refusal(locked, {'dsp': 0, 'block': 'block0', 'to': 1}), focus_view.FULL_LOCK_SAYS)

    def test_a_block_becomes_a_full_only_where_it_fits(self):
        place = focus_view.FULL_PLACE_SAYS
        self.assertEqual(self.refusal([(1, 'block0', DELAY)], {'dsp': 1, 'block': 'block0', 'becomes': FULL}), place)
        self.assertEqual(self.refusal([(0, 'block0', DELAY), (1, 'block0', DELAY)],
                                      {'dsp': 0, 'block': 'block0', 'becomes': FULL}), place)
        self.assertEqual(self.refusal([(0, 'block0', FULL), (0, 'block1', DELAY)],
                                      {'dsp': 0, 'block': 'block1', 'becomes': FULL}), place)
        self.assertIsNone(self.refusal([(0, 'block0', DELAY), (1, 'block0', ENGINE)],
                                       {'dsp': 0, 'block': 'block0', 'becomes': FULL}))
        self.assertIsNone(self.refusal([(0, 'block0', DELAY)], {'dsp': 0, 'block': None, 'becomes': FULL}))

    def test_path_1_edits_beside_a_full_pass(self):
        chain = [(0, 'block0', FULL), (0, 'block1', DELAY), (1, 'block0', ENGINE)]
        for at in ({'dsp': 0, 'block': 'block1', 'becomes': LITE}, {'dsp': 0, 'block': None, 'becomes': LITE},
                   {'dsp': 0, 'block': 'block0', 'becomes': DELAY}, {'dsp': 0, 'block': 'block1'},
                   {'dsp': 0, 'block': 'block1', 'remove': True}, {'dsp': 0, 'block': 'block0', 'becomes': FULL}):
            self.assertIsNone(self.refusal(chain, at), at)

    def test_a_copy_without_the_full_is_unchanged(self):
        chain = [(0, 'block0', FULL), (1, 'block0', ENGINE), (1, 'block1', DELAY)]
        for at in ({'dsp': 1, 'block': 'block0', 'becomes': LITE}, {'dsp': 1, 'block': None, 'becomes': LITE},
                   {'dsp': 1, 'block': 'block1', 'becomes': FULL}):
            self.assertIsNone(self.refusal(chain, at, full=False), at)
        self.assertIsNone(self.refusal(chain, {'dsp': 2, 'block': None}))         # (no path 3)


@unittest.skipUnless(NODE, 'node is not installed')
class TheEngineDrop(unittest.TestCase):
    run_js = TheBinding.run_js

    def test_the_engine_leaves_hx_edits_buffer_with_no_undo_step(self):
        out = self.run_js(f"""
const b = mac.installTargetBindingMac({{supportedEngines: {json.dumps(ENGINES)}, fullBlock: true}}, symbols);
buffer['1|block0|@model'] = [10, '{ENGINE}']; buffer['1|block1|@model'] = [10, '{DELAY}'];
result.drop = attempt(() => b.dropEngine(editor, 'block0'));
result.left = b.peekModel(editor, 1, 'block0');
result.other = attempt(() => b.dropEngine(editor, 'block1'));
result.bad = attempt(() => b.dropEngine(editor, 'split'));
buffer['1|block2|@model'] = [10, '{ENGINE}']; removeResult = -4;
result.refused = attempt(() => b.dropEngine(editor, 'block2'));
""")
        r = out['result']
        self.assertEqual(r['drop'], {'value': True})
        self.assertIsNone(r['left'])
        # (path 2 only, flags 0: an Undo that brings the Full back does not bring this engine back from HX Edit)
        self.assertEqual(out['chainLog'], [{'op': 'remove', 'dsp': 1, 'item': 'block0', 'flags': 0},
                                           {'op': 'remove', 'dsp': 1, 'item': 'block2', 'flags': 0}])
        self.assertEqual(r['other'], {'error': 'NAM target binding: the block on path 2 is not the NAM Full engine'})
        self.assertEqual(r['bad'], {'error': 'NAM target binding: unsupported block'})
        self.assertEqual(r['refused'], {'error': 'NAM target binding: dropping the engine was rejected (-4)'})
        for error in (r['other'], r['refused']):
            self.assertIn(error['error'].split(': ', 1)[1].split(' (')[0], WIN)
        self.assertEqual(out['undoLog'], [])

    def test_the_drop_is_not_guarded_and_runs_on_the_main_thread(self):
        drop = piece(MAC, '  function dropEngine(', '\n  }\n')
        self.assertNotIn('fullRefusal', drop)
        self.assertIn('onMain();', drop)
        self.assertNotIn("not handled on macOS", MAC)


@unittest.skipUnless(NODE, 'node is not installed')
class TheStoreNumbers(unittest.TestCase):
    """A Full's Model is a store number, 1 to 128; with a Lite store (liteStore) a NAM engine's Model too, with a
    Pedal-only store (pedalStore) the NAM Pedal's only; an IR block and every other NAM block stay 1 to 127."""
    run_js = TheBinding.run_js

    def run_store(self, options):
        out = self.run_js(f"""
const b = mac.installTargetBindingMac(Object.assign({{supportedEngines: {json.dumps(ENGINES)}}}, {json.dumps(options)}), symbols);
buffer['0|block0|@model'] = [10, '{FULL}']; buffer['0|block0|Index'] = [5, 1];
buffer['0|block1|@model'] = [10, '{LITE}']; buffer['0|block1|Index'] = [5, 1];
buffer['0|block2|@model'] = [10, '{PEDAL}']; buffer['0|block2|Index'] = [5, 1];
buffer['0|block3|@model'] = [10, 'HD2_ImpulseResponse1024']; buffer['0|block3|Index'] = [8, 1];
result.set = ['block0', 'block1', 'block2', 'block3'].map(name => attempt(() => b.setIndex(editor, 0, name, 128)).error || 'set');
result.set129 = attempt(() => b.setIndex(editor, 0, 'block0', 129)).error || 'set';
result.add = ['{FULL}', '{LITE}', '{PEDAL}', 'HD2_ImpulseResponse1024'].map((symbol, i) =>
  attempt(() => b.addCapture(editor, 1, 0, i, symbol, 128)).error || 'added');
result.model = ['{LITE}', '{PEDAL}'].map(symbol => attempt(() => b.setModelCapture(editor, 0, 'block1', symbol, 128)).error || 'set');
""")
        return out['result']

    def test_without_a_store_nothing_takes_128(self):
        # (as target_binding.js: setIndex checks 128 against any store before it reads the block's model, so without
        # a store the Full's 128 is refused there too, and addCapture says the Full was added without it)
        r = self.run_store({'fullBlock': True})
        slot, cell, engine = ('NAM target binding: unsupported block or slot', 'NAM target binding: unsupported cell, engine or slot',
                              'NAM target binding: unsupported block, engine or slot')
        self.assertEqual(r['set'], [slot, slot, slot, slot])
        self.assertEqual(r['set129'], slot)
        self.assertEqual(r['add'], ['NAM target binding: the block was added but its capture could not be set '
                                    '(unsupported block or slot)', cell, cell, cell])
        self.assertEqual(r['model'], [engine, engine])

    def test_a_lite_store_takes_128_on_every_nam_engine(self):
        r = self.run_store({'liteStore': True})
        slot, cell = 'NAM target binding: unsupported block or slot', 'NAM target binding: unsupported cell, engine or slot'
        self.assertEqual(r['set'], ['set', 'set', 'set', slot])
        self.assertEqual(r['add'], ['added', 'added', 'added', cell])
        self.assertEqual(r['model'], ['set', 'set'])

    def test_a_pedal_store_takes_128_on_the_pedal_only(self):
        r = self.run_store({'pedalStore': True})
        slot, cell, engine = ('NAM target binding: unsupported block or slot', 'NAM target binding: unsupported cell, engine or slot',
                              'NAM target binding: unsupported block, engine or slot')
        self.assertEqual(r['set'], ['set', slot, 'set', slot])
        self.assertEqual(r['add'], ['added', cell, 'added', cell])
        self.assertEqual(r['model'], [engine, 'set'])

    def test_the_store_rules_are_windows(self):
        for line in ("const liteStore = options.liteStore === true, pedalStore = options.pedalStore === true;",
                     "const FULL_MODEL = 'HD2_AmpNAMA2Full';",
                     "const storeModel = symbol => symbol === FULL_MODEL || (liteStore ? engines.has(symbol) : pedalStore && symbol === 'HD2_AmpNAMPedal');",
                     "const lastSlot = symbol => (storeModel(symbol) ? 128 : 127);",
                     "const anyLast = liteStore || pedalStore ? 128 : 127;"):
            self.assertIn(line, WIN)
            self.assertIn(line, MAC)


@unittest.skipUnless(NODE, 'node is not installed')
class TheFreshIndex(unittest.TestCase):
    """addCapture's slot on the block it just added: read once more after a short pause when its Index first reads as
    another type (lastReread tells the trace), and a slot refused after the add says the block was added."""
    run_js = TheBinding.run_js

    def test_a_second_read_is_traced_once(self):
        out = self.run_js(f"""
// (the first Index read of the slot after the add comes back as a kind the binding does not read, the next as HX
// Edit's own; the read before it is the binding finding the new block, peekModel)
const real = impl.get(addresses.get('read').a);
let odd = 1, seen = 0;
impl.set(addresses.get('read').a, (editor, dsp, group, key, out) => {{
  if (stringOf(key) === 'Index' && seen++ >= 1 && odd > 0) {{ odd--; out.writeU32(3); out.add(8).writePointer(NULL); return 0; }}
  return real(editor, dsp, group, key, out);
}});
const b = mac.installTargetBindingMac({{supportedEngines: {json.dumps(ENGINES)}, fullBlock: true}}, symbols);
result.made = attempt(() => b.addCapture(editor, 0, 0, 0, '{FULL}', 12));
result.reread = b.lastReread();
result.again = b.lastReread();
result.slot = b.peekModel(editor, 0, 'block0');
""")
        r = out['result']
        self.assertEqual(r['made'], {'value': 'block0'})
        self.assertEqual(r['reread'], {'block': 'block0', 'first': 'unsupported native parameter type 3', 'then': 5})
        self.assertIsNone(r['again'])
        self.assertEqual(r['slot'], {'model': FULL, 'index': 12})
        self.assertEqual(out['undoLog'], [['begin', 0x80000000], ['end', 0]])

    def test_a_slot_refused_after_the_add_says_the_block_was_added(self):
        out = self.run_js(f"""
const real = impl.get(addresses.get('read').a);
impl.set(addresses.get('read').a, (editor, dsp, group, key, out) => {{
  if (stringOf(key) === 'Index') {{ out.writeU32(3); out.add(8).writePointer(NULL); return 0; }}
  return real(editor, dsp, group, key, out);
}});
const b = mac.installTargetBindingMac({{supportedEngines: {json.dumps(ENGINES)}}}, symbols);
result.made = attempt(() => b.addCapture(editor, 0, 0, 0, '{LITE}', 12));
result.ir = attempt(() => b.addCapture(editor, 0, 0, 1, 'HD2_ImpulseResponse1024', 12));
result.reread = b.lastReread();
""")
        r = out['result']
        self.assertEqual(r['made'], {'error': 'NAM target binding: the block was added but its capture could not be set '
                                              '(unexpected slot value (type unsupported native parameter type 3, then '
                                              'unsupported native parameter type 3))'})
        self.assertTrue(r['ir']['error'].startswith('NAM target binding: the block was added but its IR could not be set'))
        self.assertIsNone(r['reread'])
        # (one undo step each, closed with the add's own result: one Undo removes the block)
        self.assertEqual(out['undoLog'], [['begin', 0x80000000], ['end', 0], ['begin', 0x80000000], ['end', 0]])
        self.assertIn('the block was added but its ${', WIN)


@unittest.skipIf(os.name == 'nt', 'fcntl')
class TheLauncher(unittest.TestCase):
    def defs(self, folder, symbols):
        Path(folder, 'HelixModelDefs.bin').write_bytes(msgpack.packb([{'symbolicID': s, 'load': 1.0} for s in symbols]))
        return Path(folder)

    def test_a_copy_with_the_full_gets_its_rules(self):
        module = launcher()
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(module.binding_options(self.defs(folder, [LITE, FULL])),
                             {'supportedEngines': list(module.NAM_ENGINES), 'fullBlock': True})
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(module.binding_options(self.defs(folder, [LITE])), {'supportedEngines': list(module.NAM_ENGINES)})
        with tempfile.TemporaryDirectory() as folder:              # (no definitions read: no Full, as Windows)
            self.assertEqual(module.binding_options(Path(folder)), {'supportedEngines': list(module.NAM_ENGINES)})
        self.assertEqual(focus_view.FULL_MODEL, FULL)

    def test_the_script_installs_the_binding_with_them(self):
        module = launcher()
        scripts = [f'/*{n}*/' for n in range(13)]
        script = module.compose_script(scripts, [], 300, {}, {}, binding_options={'supportedEngines': ENGINES, 'fullBlock': True})
        self.assertIn('targetBinding = installTargetBindingMac({"supportedEngines": ["HD2_AmpNAMLite", "HD2_AmpNAMPedal"], '
                      '"fullBlock": true}); }', script)
        plain = module.compose_script(scripts, [], 300, {}, {})
        self.assertIn(f'targetBinding = installTargetBindingMac({json.dumps({"supportedEngines": list(module.NAM_ENGINES)})}); }}',
                      plain)
        source = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertRegex(source, r'binding_options=binding_options\(resources, options\)')


if __name__ == '__main__':
    unittest.main()
