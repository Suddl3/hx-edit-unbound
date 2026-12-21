"""Cab B of a dual cab (#86). HX Edit keeps a dual cab's second cab as a group of its own: the block's "@cab" names it
("cab0") and the group's "@model" is Cab B, written with flags 0 (watched on a Floor 2026-12-18: Classic's Cab B of a
Dual cab, HD2_CabMicIr_...WithPan, and of a Dual Legacy cab, a legacy cab). The Workbench reads it, offers the cabs of
the block's kind and asks for the change; the checks pass it on only for such a block and cab."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import msgpack

import focus_view
from test_workbench_amp_cab import FakePane, nul

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')


def resources(folder):
    res = Path(folder, 'res')
    (res / 'icons_models').mkdir(parents=True)
    row = lambda symbol: {'id': symbol, 'name': symbol, 'image': 'X.png', 'params': []}
    tree = {'categories': [{'name': 'Cab', 'id': 13, 'color': '0xFF0000', 'subcategories': [
        {'name': 'Single', 'id': 9, 'models': [row('HD2_CabMicIr_Tweed')]},
        {'name': 'Dual', 'id': 10, 'models': [row('HD2_CabMicIr_TweedWithPan'), row('HD2_CabMicIr_BlueWithPan')]},
        {'name': 'Single Legacy', 'id': 7, 'models': [row('HD2_Cab1x12Old'), row('HD2_Cab2x12Old')]},
        {'name': 'Dual Legacy', 'id': 8, 'models': [{'id': 'HD2_Cab1x12Old', 'use_subcategory': 7},
                                                     {'id': 'HD2_Cab2x12Old', 'use_subcategory': 7}]}]}]}
    symbols = ('HD2_CabMicIr_Tweed', 'HD2_CabMicIr_TweedWithPan', 'HD2_CabMicIr_BlueWithPan', 'HD2_Cab1x12Old', 'HD2_Cab2x12Old')
    (res / 'HelixModelDefs.bin').write_bytes(msgpack.packb(nul([{'symbolicID': s, 'name': s, 'params': []} for s in symbols]),
                                                            use_single_float=True))
    (res / 'HX_ModelCatalog.bin').write_bytes(msgpack.packb(nul(tree), use_single_float=True))
    (res / 'HelixControls.json').write_text('{}', encoding='utf-8')
    return res


class CabBRequests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        self.view = focus_view.FocusView(resources(folder), process_factory=FakePane, exe='FocusView.exe')
        self.addCleanup(self.view.close)
        self.view.state = {'blocks': [
            {'dsp': 1, 'id': 'block0', 'model': 'HD2_CabMicIr_TweedWithPan', 'cabB': {'id': 'cab0', 'model': 'HD2_CabMicIr_TweedWithPan'}},
            {'dsp': 0, 'id': 'block2', 'model': 'HD2_Cab1x12Old', 'cabB': {'id': 'cab1', 'model': 'HD2_Cab1x12Old'}},
            {'dsp': 0, 'id': 'block3', 'model': 'HD2_CabMicIr_Tweed'}]}

    def test_cab_b_is_one_of_its_kind(self):
        ask = lambda block, dsp, symbol: self.view.checked_cab_b({'dsp': dsp, 'id': block, 'symbol': symbol})
        self.assertEqual(ask('block0', 1, 'HD2_CabMicIr_BlueWithPan'),
                         {'action': 'cabModel', 'dsp': 1, 'id': 'cab0', 'symbol': 'HD2_CabMicIr_BlueWithPan'})
        self.assertEqual(ask('block2', 0, 'HD2_Cab2x12Old'), {'action': 'cabModel', 'dsp': 0, 'id': 'cab1', 'symbol': 'HD2_Cab2x12Old'})
        for refused in (ask('block0', 1, 'HD2_Cab2x12Old'),            # a legacy cab for a Dual cab
                        ask('block2', 0, 'HD2_CabMicIr_BlueWithPan'),  # a current cab for a Dual Legacy cab
                        ask('block0', 1, 'HD2_CabMicIr_TweedWithPan'), # the Cab B it already is
                        ask('block3', 0, 'HD2_CabMicIr_Tweed'),        # a single cab has no Cab B
                        ask('block9', 0, 'HD2_Cab2x12Old')):
            self.assertIsNone(refused)

    def test_the_launchers_route_it(self):
        if (SRC / 'workbench_macos.py').is_file():                     # (the Mac's launcher: on the Mac branch only)
            self.assertIn("'cabB': 'checked_cab_b'", (SRC / 'workbench_macos.py').read_text(encoding='utf-8'))
        self.assertIn("'cabB': view.checked_cab_b,", (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8'))


@unittest.skipUnless(NODE, 'Node.js is not installed')
class CabBReading(unittest.TestCase):
    def test_a_dual_cabs_cab_b_is_read_from_its_group(self):
        source = (SRC / 'focus_view.js').read_text(encoding='utf-8')
        reader = '''(() => { const values = {
            "0|block0|@model": "HD2_CabMicIr_TweedWithPan", "0|block0|@position": 0, "0|block0|@cab": "cab0",
            "0|cab0|@model": "HD2_CabMicIr_BlueWithPan",
            "0|block1|@model": "HD2_AmpBrit", "0|block1|@position": 1, "0|block1|@cab": "cab1", "0|cab1|@model": "HD2_Cab4x12" };
          return (dsp, place, key) => values[dsp + "|" + place + "|" + key]; })()'''
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, 'run.cjs')
            script.write_text(source + f'\nprocess.stdout.write(JSON.stringify(focusSnapshot({reader}, null, {{}}, []).blocks));', encoding='utf-8')
            done = subprocess.run([NODE, str(script)], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        blocks = {b['id']: b for b in json.loads(done.stdout)}
        self.assertEqual(blocks['block0']['cabB'], {'id': 'cab0', 'model': 'HD2_CabMicIr_BlueWithPan'})
        self.assertNotIn('cabB', blocks['block1'])                     # (an amp's cab is not a Cab B)

    def test_the_script_and_the_bindings_take_a_cab_group(self):
        script = (SRC / 'focus_view.js').read_text(encoding='utf-8')
        self.assertIn("targetBinding.setModel(editor, command.dsp, command.id, command.symbol, false, 0);", script)
        for name in ('target_binding.js', 'target_binding_macos.js'):
            if name.endswith('_macos.js') and not (SRC / name).is_file():
                continue                                               # (on the Mac branch only)
            binding = (SRC / name).read_text(encoding='utf-8')
            self.assertIn("block\\d{1,2}|cab\\d{1,2}|input[AB]", binding)
            self.assertIn("cabB = /^cab\\d{1,2}$/.test(blockName)", binding)
        page = (SRC / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("pick.onchange = () => ask('cabB', {dsp: block.dsp, id: block.id, symbol: pick.value});", page)


if __name__ == '__main__':
    unittest.main()
