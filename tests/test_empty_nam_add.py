"""An empty NAM block added from the picker's "Empty NAM block" group or TONE3000's "Browse" (E1, E4; first Floor run
2026-12-17: refused in silence, the page waited). With the catalog focus_view.py builds from HX Edit's own files (the
NAM categories in the tree, the NAM blocks left out of every list): FocusView.checked_add takes the four NAM blocks by
symbol alone on a Floor whose capture store holds its Lite captures, keeps the Floor's rules, and a refusal always says so."""
from pathlib import Path
import queue
import sys
import tempfile
import unittest

import msgpack

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import focus_view  # noqa: E402
from test_chain_add_failures import ENDS, ENGINE, FULL, block  # noqa: E402
from test_focus_view import CONTROLS, DELAY, NAM, NODE, nul, run_js  # noqa: E402

LITE, L16, L14, PEDAL = 'HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal'


def nam_def(symbol, name):
    return {**NAM, 'symbolicID': symbol, 'name': name}


def real_catalog(folder):
    """focus_view.catalog over HX Edit files shaped as the store Floor's copy: the NAM engines under "NAM Amp", the Full
    under "NAM Full" (its own list), its engine nowhere."""
    res = Path(folder, 'res')
    (res / 'icons_models').mkdir(parents=True)
    entry = lambda s, n: {'id': s, 'name': n, 'image': 'X.png', 'params': [{'Index': 'Model'}]}
    tree = {'categories': [
        {'name': 'Delay', 'id': 5, 'color': '0x00CC00', 'subcategories': [
            {'name': 'Mono', 'models': [{'id': 'HD2_DelayTest', 'name': 'Test Delay', 'image': 'FX_Delay.png', 'params': []}]}]},
        {'name': 'NAM Amp', 'id': 24, 'color': '0xB070E0', 'subcategories': [
            {'name': 'All', 'models': [entry(LITE, 'NAM A2 Lite'), entry(L16, 'NAM Lite 16'), entry(L14, 'NAM Lite 14'), entry(PEDAL, 'NAM Pedal')]}]},
        {'name': 'NAM Full', 'id': 25, 'color': '0x7F66FF', 'subcategories': [
            {'name': 'All', 'models': [entry(FULL, 'NAM A2 Full'), entry(ENGINE, 'NAM Engine')]}]}]}
    definitions = [DELAY, nam_def(LITE, 'NAM A2 Lite'), nam_def(L16, 'NAM Lite 16'), nam_def(L14, 'NAM Lite 14'),
                   nam_def(PEDAL, 'NAM Pedal'), nam_def(FULL, 'NAM A2 Full'), {'symbolicID': ENGINE, 'name': 'NAM Engine', 'params': []}]
    (res / 'HelixModelDefs.bin').write_bytes(msgpack.packb(nul(definitions), use_single_float=True))
    (res / 'HX_ModelCatalog.bin').write_bytes(msgpack.packb(nul(tree), use_single_float=True))
    (res / 'HelixControls.json').write_text(__import__('json').dumps(CONTROLS), encoding='utf-8')
    return focus_view.catalog(res)


class EmptyNamAddTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.catalog = real_catalog(cls.folder.name)

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def setUp(self):
        self.addCleanup(focus_view.set_store_captures, False)
        focus_view.set_store_captures(True, [])

    def view(self, blocks=()):
        view = focus_view.FocusView.__new__(focus_view.FocusView)
        view.queue = queue.Queue()
        view.state = {'blocks': ENDS + list(blocks), 'irs': []}
        view.catalog = lambda: self.catalog
        return view

    @staticmethod
    def notices(view):
        found = []
        while not view.queue.empty():
            kind, text = view.queue.get()
            if kind == 'notice':
                found.append(text)
        return found

    def add(self, view, symbol, dsp=0, place=1):
        return view.checked_add({'dsp': dsp, 'lane': 0, 'place': place, 'symbol': symbol})

    def test_the_real_catalog_keeps_them_out_of_every_list(self):
        listed = {s for g in self.catalog['lists'] for f in g['folders'] for s in f['models']}
        self.assertFalse(listed & {LITE, L16, L14, PEDAL})
        self.assertIn(FULL, listed)                                  # (the Full: its own list, "NAM Full")
        self.assertEqual(self.catalog['nam'], [LITE, PEDAL, L16, L14])

    def test_each_empty_nam_block_is_added_by_symbol_on_a_store_floor(self):
        for symbol in (LITE, L16, L14, PEDAL):
            with self.subTest(symbol=symbol):
                view = self.view([block(0, 0, 'HD2_DelayTest')])
                self.assertEqual(self.add(view, symbol), {'action': 'add', 'dsp': 0, 'lane': 0, 'place': 1, 'symbol': symbol})
                self.assertEqual(self.notices(view), [])
        view = self.view()
        self.assertEqual(self.add(view, FULL), {'action': 'add', 'dsp': 0, 'lane': 0, 'place': 1, 'symbol': FULL})
        # (on path 2 too, for the Lite blocks)
        self.assertEqual(self.add(self.view(), LITE, dsp=1)['symbol'], LITE)

    def test_not_on_a_floor_without_a_lite_store_and_it_says_so(self):
        focus_view.set_store_captures(False)
        view = self.view()
        self.assertIsNone(self.add(view, LITE))
        self.assertEqual(self.notices(view), [focus_view.ADD_REFUSED_SAYS])
        # (an Amp+Cab row is never a NAM block)
        view = self.view()
        focus_view.set_store_captures(True, [])
        self.assertIsNone(view.checked_add({'dsp': 0, 'lane': 0, 'place': 1, 'symbol': LITE, 'cab': True}))
        self.assertEqual(self.notices(view), [focus_view.ADD_REFUSED_SAYS])

    def test_the_floors_rules_beside_a_full(self):
        full = block(0, 0, FULL)
        view = self.view([full])
        self.assertIsNone(self.add(view, PEDAL))
        self.assertEqual(self.notices(view), [focus_view.PEDAL_BESIDE_FULL_SAYS])
        view = self.view([full])
        self.assertEqual(self.add(view, L16)['symbol'], L16)                   # (one Lite beside the Full)
        view = self.view([full, block(0, 1, LITE)])
        self.assertIsNone(self.add(view, L14, place=2))
        self.assertEqual(self.notices(view), [focus_view.LITE_BESIDE_FULL_SAYS])
        view = self.view([block(0, 0, PEDAL)])
        self.assertIsNone(self.add(view, FULL))
        self.assertEqual(self.notices(view), [focus_view.FULL_PEDAL_SAYS])
        view = self.view([block(0, 0, LITE), block(0, 1, L16)])
        self.assertIsNone(self.add(view, FULL, place=2))
        self.assertEqual(self.notices(view), [focus_view.FULL_LITES_SAYS])
        view = self.view([full, block(1, 0, ENGINE)])
        self.assertIsNone(self.add(view, LITE, dsp=1, place=1))               # (path 2 is the Full's engine's)
        self.assertEqual(self.notices(view), [focus_view.FULL_LOCK_SAYS])

    def test_full_by_a_click_passes_the_real_gate(self):
        # (E6: the page's ask('capture', {dsp, id, slot, engine: Full}) on a NAM block, store number 5 a Full)
        from types import SimpleNamespace
        focus_view.set_store_captures(True, [SimpleNamespace(idx=5, kind=1, layers=0, state='ok'),
                                             SimpleNamespace(idx=3, kind=2, layers=0, state='ok')])
        lite = block(0, 0, L16)
        view = self.view([lite])
        self.assertEqual(view.checked_capture({'dsp': 0, 'id': lite['id'], 'slot': 5, 'engine': FULL}),
                         {'action': 'capture', 'dsp': 0, 'id': lite['id'], 'slot': 5, 'engine': FULL})
        self.assertIsNone(view.checked_capture({'dsp': 0, 'id': lite['id'], 'slot': 3, 'engine': FULL}))   # (not a Full)
        pedal = block(0, 0, PEDAL)
        view = self.view([pedal])
        self.assertIsNone(view.checked_capture({'dsp': 0, 'id': pedal['id'], 'slot': 5, 'engine': FULL}))
        self.assertEqual(self.notices(view), [focus_view.FULL_OWN_PEDAL_SAYS])

    def test_a_taken_place_is_refused_out_loud(self):
        view = self.view([block(0, 1, 'HD2_DelayTest')])
        self.assertIsNone(self.add(view, LITE))
        self.assertEqual(self.notices(view), [focus_view.ADD_REFUSED_SAYS])


@unittest.skipUnless(NODE, 'node is not installed')
class ScriptGateTests(unittest.TestCase):
    """focus_view.js takes the add by symbol only with focusLiteStore (frida_options, from the same STORE_CAPTURES)."""

    def test_the_script_takes_a_nam_symbol_only_on_a_lite_store_floor(self):
        text = (ROOT / 'focus_view.js').read_text(encoding='utf-8')
        self.assertIn("(typeof value.symbol === 'string' && namEngines.includes(value.symbol) && options.focusLiteStore === true &&\n"
                      "                    value.slot === undefined && value.cab === undefined && value.engine === undefined) ||", text)
        view = focus_view.FocusView.__new__(focus_view.FocusView)
        focus_view.set_store_captures(True, [])
        self.addCleanup(focus_view.set_store_captures, False)
        self.assertTrue(focus_view.STORE_CAPTURES['lite'])

    def test_the_trays_wait_ends_on_its_own(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        start = page.index('const TONE_ADD_LATE')
        piece = page[start:page.index('function settleToneAdd', start)]
        got = run_js([], '(() => {' + '''
          const timers = []; const setTimeout = (f, ms) => timers.push([f, ms]);
          let toneAdd = {until: 1}, shownTray = 'x', said = [], drawn = 0;
          const toast = t => said.push(t), drawTray = () => drawn++, TONE_ADD_MS = 15000;
          ''' + piece + '''
          const mine = toneAdd; toneAddTimer(mine);
          toneAddTimer({other: true});
          timers[1][0]();                       // (another wait's timer: not this one)
          const kept = toneAdd === mine;
          timers[0][0]();
          return {ms: timers[0][1], kept, gone: toneAdd === null, said, drawn};
        })()''')
        self.assertEqual(got['ms'], 15100)
        self.assertTrue(got['kept'])
        self.assertTrue(got['gone'])
        self.assertEqual(got['said'], ['The NAM A2 Lite block was not added. Nothing was changed.'])
        self.assertEqual(got['drawn'], 1)
        self.assertIn("  toneAddTimer(toneAdd);\n", page)
        self.assertIn("    if (toneAdd) { toneAdd = null; shownTray = ''; drawTray(); }", page)


if __name__ == '__main__':
    unittest.main()
