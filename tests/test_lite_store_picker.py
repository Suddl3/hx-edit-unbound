"""NAM Lite captures in the Floor's store: HX Edit's catalog (the Lite blocks' Model knob a plain store number) and
the picker's check (a Lite block takes a store number holding a variant its kernel plays, never an IR slot), only on a
Floor whose store holds Lite captures. The catalog's own files are HX Edit 3.82's: those tests skip without them."""
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

import msgpack

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_firmware  # noqa: E402
import focus_view  # noqa: E402
from nam_catalog import NAM_FULL_KNOB, floor_catalog_loads  # noqa: E402

from test_floor_full_catalog import BASE, REPLY, patched  # noqa: E402

LITE_REPLY = {**REPLY, 'ver': 2, 'blocks': [[380, 3600], [516, 2800], [768, 750], [383, 100], [517, 7500]],
              'store': {'fmt': 2, 'n': 128, 'lo': 1, 'hi': 128, 'layout': 1, 'vmap': 2, 'put_max': 960, 'kinds': [1, 2, 3]}}


class LoadsTests(unittest.TestCase):
    def test_only_a_lite_store_floor_asks_for_the_store_knob(self):
        lite = floor_firmware.from_identity(LITE_REPLY)
        self.assertTrue(floor_catalog_loads(lite)['lite_store'])
        full_only = floor_firmware.from_identity({**LITE_REPLY, 'store': {k: v for k, v in LITE_REPLY['store'].items() if k != 'kinds'}})
        self.assertNotIn('lite_store', floor_catalog_loads(full_only))


@unittest.skipUnless(BASE, 'needs the HX Edit 3.82 catalog files (src/build/HX Edit/res, or the installed HX Edit)')
class CatalogTests(unittest.TestCase):
    def models(self, **loads):
        temp, res = patched(**loads)
        self.addCleanup(temp.cleanup)
        definitions = msgpack.unpackb((res / 'HelixModelDefs.bin').read_bytes())
        return {m['symbolicID\0'].rstrip('\0'): m for m in definitions}

    def test_the_lite_blocks_model_knob_is_the_store_number(self):
        loads = dict(pedal=True, lite16_load=28.0, full_load=1.0, engine_load=75.0)
        models = self.models(**loads, lite_store=True)
        for symbol in ('HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMPedal', 'HD2_AmpNAMA2Full'):
            first = models[symbol]['params\0'][0]
            self.assertEqual(first['displayType\0'], NAM_FULL_KNOB, symbol)
        old = self.models(**loads)
        self.assertNotEqual(old['HD2_AmpNAMLite']['params\0'][0]['displayType\0'], NAM_FULL_KNOB)
        self.assertEqual([p['symbolicID\0'] for p in old['HD2_AmpNAMLite']['params\0']],
                         [p['symbolicID\0'] for p in models['HD2_AmpNAMLite']['params\0']])


class Catalog:
    def __init__(self, models):
        self._models = models

    def __call__(self):
        return {'models': self._models}


class PickerCheckTests(unittest.TestCase):
    def view(self, state):
        view = focus_view.FocusView.__new__(focus_view.FocusView)
        view.state = state
        view.catalog = Catalog({'HD2_AmpNAMLite': {}, 'HD2_AmpNAMLite16': {}, 'HD2_AmpNAMLite14': {}, 'HD2_AmpNAMPedal': {}})
        return view

    def tearDown(self):
        focus_view.set_store_captures(False)

    def test_on_a_full_only_store_the_ir_slots_as_before(self):
        view = self.view({'captures': [{'slot': 12}]})
        self.assertIs(view._capture_engine(12, None), False)
        self.assertIsNone(view._capture_engine(13, None))
        self.assertIsNone(view._capture_engine(128, None))

    def test_on_a_lite_store_floor_the_store_numbers_by_kind(self):
        listed = [SimpleNamespace(idx=3, kind=2, layers=0, state='ok'), SimpleNamespace(idx=4, kind=2, layers=16, state='ok'),
                  SimpleNamespace(idx=5, kind=2, layers=14, state='ok'), SimpleNamespace(idx=6, kind=3, layers=0, state='ok'),
                  SimpleNamespace(idx=7, kind=1, layers=None, state='ok'), SimpleNamespace(idx=128, kind=2, layers=0, state='ok'),
                  SimpleNamespace(idx=9, kind=2, layers=0, state='damaged')]
        focus_view.set_store_captures(True, listed)
        view = self.view({'captures': [{'slot': 12}]})
        self.assertIsNone(view._capture_engine(12, None))                  # an IR slot is no capture there
        self.assertIs(view._capture_engine(3, None), False)
        self.assertIs(view._capture_engine(128, None), False)
        self.assertIsNone(view._capture_engine(7, None))                   # a Full's number: not for a Lite block
        self.assertIsNone(view._capture_engine(9, None))                   # damaged
        self.assertIsNone(view._capture_engine(6, None))
        self.assertEqual(view._capture_engine(6, 'HD2_AmpNAMPedal'), 'HD2_AmpNAMPedal')
        self.assertEqual(view._capture_engine(4, 'HD2_AmpNAMLite16'), 'HD2_AmpNAMLite16')
        self.assertEqual(view._capture_engine(5, 'HD2_AmpNAMLite16'), 'HD2_AmpNAMLite16')   # (its kernel plays 14)
        self.assertIsNone(view._capture_engine(3, 'HD2_AmpNAMLite16'))
        self.assertIsNone(view._capture_engine(4, 'HD2_AmpNAMLite14'))
        self.assertIs(view._capture_engine(4, None), False)                # NAM A2 Lite plays every layer class

    def test_a_lite_store_floor_whose_list_is_not_read_takes_nothing(self):
        focus_view.set_store_captures(True)
        view = self.view({'captures': [{'slot': 12}]})
        self.assertIsNone(view._capture_engine(12, None))                  # (never the IR slot)
        self.assertIsNone(view._capture_engine(3, 'HD2_AmpNAMLite16'))
        source = (Path(__file__).resolve().parents[1] / 'src' / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('focus_view.set_store_captures(floor_firmware.lite_store(floor), pedal=floor_firmware.pedal_store(floor))', source)

    def test_the_workbench_page_asks_for_a_store_number(self):
        page = (Path(__file__).resolve().parents[1] / 'src' / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn('if (lib && lib.floorStore && lib.floorStore.lite) return storeCaptureVersion(c, model);', page)
        self.assertIn('if (v.slot === null) return;', page)


if __name__ == '__main__':
    unittest.main()
