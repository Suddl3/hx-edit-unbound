"""The NAM A2 Full (383) and its engine (517) in the
catalog of the prepared HX Edit copy, so the Full can be placed from HX Edit Unbound. Only when the Floor's own answer lists
both blocks; a catalog for any other Floor is byte for byte what it was. Synthetic where it can be; the real catalog files
(HX Edit 3.82, not in the repo) are used only when they are on this PC, and the tests skip without them."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import msgpack

import floor_firmware
from floor_firmware import FloorFirmware
import nam_catalog
from nam_catalog import ROOT, floor_catalog_loads, patch_catalog

FILES = ('Helix.sym', 'HelixModelDefs.bin', 'HX_ModelCatalog.bin')
REPLY = {'fmt': 1, 'blocks': [[380, 3600], [383, 100], [517, 7500]], 'feat': []}


def baseline():
    for folder in (ROOT / 'build' / 'HX Edit' / 'res',
                   Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')) / 'Line6' / 'HX Edit' / 'res'):
        if all((folder / name).is_file() for name in FILES):
            return folder
    return None


BASE = baseline()
INPUTS_3_82 = ['4bcba30c7e7bb87a', '5af0a86090aafae9', '8af49069e80fbee7']     # sha-256 (16 digits) of HX Edit 3.82's three files


def patched(**loads):
    temp = tempfile.TemporaryDirectory()
    res = Path(temp.name, 'res')
    res.mkdir()
    for name in FILES:
        shutil.copy(BASE / name, res / name)
    patch_catalog(res, **loads)
    return temp, res


def digest(res):
    return [hashlib.sha256((res / name).read_bytes()).hexdigest()[:16] for name in FILES]


class FloorProfileTests(unittest.TestCase):
    def test_the_two_blocks_and_their_costs_are_learned_from_the_answer(self):
        firmware = floor_firmware.from_identity({**REPLY, 'blocks': [[380, 3600], [383, 120], [517, 7400]]})
        self.assertEqual((firmware.full, firmware.engine, firmware.full_cost, firmware.engine_cost), (True, True, 120, 7400))
        self.assertEqual((floor_firmware.FULL_SYMBOL, floor_firmware.ENGINE_SYMBOL), ('HD2_AmpNAMA2Full', 'HD2_AmpNAMEngine'))
        plain = floor_firmware.from_identity({**REPLY, 'blocks': [[380, 3600]]})
        self.assertEqual((plain.full, plain.engine, plain.full_cost, plain.engine_cost), (False, False, 100, 7500))

    def test_the_catalog_loads_follow_the_floors_own_costs(self):
        firmware = floor_firmware.from_identity({**REPLY, 'blocks': [[380, 3250], [383, 120], [517, 7400]]})
        loads = floor_catalog_loads(firmware)
        self.assertEqual((loads['nam_load'], loads['full_load'], loads['engine_load']), (32.5, 1.2, 74.0))
        for blocks in ([[380, 3600]], [[380, 3600], [383, 100]], [[380, 3600], [517, 7500]]):       # both or neither
            loads = floor_catalog_loads(floor_firmware.from_identity({**REPLY, 'blocks': blocks}))
            self.assertEqual((loads['full_load'], loads['engine_load']), (None, None), blocks)
        self.assertEqual(floor_catalog_loads(FloorFirmware())['full_load'], None)

    def test_the_copys_record_says_it_has_them_only_when_it_does(self):
        full = floor_firmware.from_identity(REPLY)
        plain = floor_firmware.from_identity({**REPLY, 'blocks': [[380, 3600]]})
        with tempfile.TemporaryDirectory() as folder:
            floor_firmware.record(folder, plain)
            keys = sorted(json.loads(Path(folder, floor_firmware.RECORD).read_text(encoding='utf-8')))
            self.assertEqual(keys, ['lite14', 'lite14_cost', 'lite16', 'lite16_cost', 'nam_cost', 'pedal', 'pedal_cost'])
            built = floor_firmware.recorded(folder)
            self.assertEqual((built.full, built.engine), (False, False))
            floor_firmware.record(folder, full)
            data = json.loads(Path(folder, floor_firmware.RECORD).read_text(encoding='utf-8'))
            self.assertEqual((data['full'], data['full_cost'], data['engine_cost']), (True, 100, 7500))
            built = floor_firmware.recorded(folder)
            self.assertEqual((built.full, built.engine, built.full_cost, built.engine_cost), (True, True, 100, 7500))
            # a copy recorded before this has neither
            Path(folder, floor_firmware.RECORD).write_text(json.dumps({'nam_cost': 3600, 'pedal': False, 'pedal_cost': 750}),
                                                           encoding='utf-8')
            self.assertFalse(floor_firmware.recorded(folder).full)

    def test_prepare_copy_hands_the_loads_to_the_catalog(self):
        source = (ROOT / 'nam_catalog.py').read_text(encoding='utf-8')
        self.assertIn("patch_catalog(resources, False, floor.pedal, **floor_catalog_loads(floor))", source)


@unittest.skipUnless(BASE, 'needs the HX Edit 3.82 catalog files (src/build/HX Edit/res, or the installed HX Edit)')
class CatalogTests(unittest.TestCase):
    def test_without_them_the_catalog_is_byte_for_byte_what_it_was(self):
        if digest(BASE) != INPUTS_3_82:
            self.skipTest('another HX Edit than the 3.82 these digests were taken on')
        # (the digests of the two catalogs of HX Edit 3.82 as patch_catalog made them before the Full existed)
        for loads, expected in ((dict(layers=False, pedal=False, nam_load=36.0),
                                 ['70329ea500366398', '5dcf88b9c7bc1e9f', '847abcd603d17f12']),
                                (dict(layers=False, pedal=True, nam_load=32.5, pedal_load=7.5, lite16_load=27.5, lite14_load=25.5),
                                 ['8d478f5d795dccfb', '327ebe26de98bef9', '4a5a2a099cf75d9b'])):
            with self.subTest(loads=loads):
                temp, res = patched(**loads)
                self.addCleanup(temp.cleanup)
                self.assertEqual(digest(res), expected)
                # and the same with the two loads given as nothing
                temp2, res2 = patched(**loads, full_load=None, engine_load=None)
                self.addCleanup(temp2.cleanup)
                self.assertEqual(digest(res2), expected)

    def test_with_them_383_and_517_are_in_the_catalog(self):
        temp, res = patched(layers=False, pedal=True, nam_load=36.0, pedal_load=7.5, full_load=1.0, engine_load=75.0)
        self.addCleanup(temp.cleanup)
        symbols = json.loads((res / 'Helix.sym').read_bytes())
        self.assertEqual((symbols[383]['symbol'], symbols[517]['symbol']), ('HD2_AmpNAMA2Full', 'HD2_AmpNAMEngine'))
        self.assertEqual(symbols[383]['parameters'], symbols[380]['parameters'])            # the Full has Lite's knobs
        self.assertEqual(symbols[517]['parameters'], ['Index'])                               # the engine, its Model only
        original = json.loads((BASE / 'Helix.sym').read_bytes())
        self.assertEqual([i for i, s in enumerate(symbols) if s != original[i]], [380, 383, 517, 768])
        defs = {m['symbolicID\0']: m for m in msgpack.unpackb((res / 'HelixModelDefs.bin').read_bytes())}
        full, engine = defs['HD2_AmpNAMA2Full\0'], defs['HD2_AmpNAMEngine\0']
        self.assertEqual((full['name\0'], full['load\0'], engine['name\0'], engine['load\0']), ('NAM A2 Full\0', 1.0, '-\0', 75.0))
        model = full['params\0'][0]
        self.assertEqual((model['name\0'], model['min\0'], model['max\0'], model['default\0']), ('Model\0', 1, 128, 1))
        knob = engine['params\0'][0]
        self.assertEqual((knob['name\0'], knob['min\0'], knob['max\0'], knob['default\0']), ('Model\0', 3, 5, 4))
        # their Model is a plain number: Lite's knob (ir_select) would show the IR slots' names
        self.assertEqual((model['displayType\0'], knob['displayType\0']), ('integer_slider\0', 'integer_slider\0'))
        lite = defs['HD2_AmpNAMLite\0']['params\0']
        self.assertEqual(lite[0]['displayType\0'], 'ir_select\0')                           # (Lite's own is untouched)
        self.assertEqual([p['symbolicID\0'] for p in full['params\0'][1:]], [p['symbolicID\0'] for p in lite[1:]])
        self.assertEqual([p['symbolicID\0'] for p in engine['params\0']], ['Index\0', '@enabled\0', '@bypassvolume\0'])
        catalog = msgpack.unpackb((res / 'HX_ModelCatalog.bin').read_bytes())
        folder = next(c for c in next(c for c in catalog['categories\0'] if c['name\0'] == 'Amp\0')['subcategories\0']
                      if c['name\0'] == 'NAM\0')
        self.assertEqual([m['id\0'] for m in folder['models\0']],
                         ['HD2_AmpNAMLite\0', 'HD2_AmpNAMPedal\0', 'HD2_AmpNAMA2Full\0', 'HD2_AmpNAMEngine\0'])   # the engine last

    def test_only_both_loads_together_add_them(self):
        for loads in (dict(full_load=1.0), dict(engine_load=75.0)):
            temp, res = patched(layers=False, pedal=False, nam_load=36.0, **loads)
            self.addCleanup(temp.cleanup)
            self.assertEqual(json.loads((res / 'Helix.sym').read_bytes())[383]['symbol'],
                             json.loads((BASE / 'Helix.sym').read_bytes())[383]['symbol'])


def installed_exe():
    folder = ROOT / 'build' / 'HX Edit'
    if not (folder / 'HX Edit.exe').is_file():
        folder = Path(os.environ.get('HX_EDIT_SOURCE_DIRECTORY') or
                      Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')) / 'Line6' / 'HX Edit')
    return (folder / 'HX Edit.exe').is_file()


@unittest.skipUnless(installed_exe(), 'needs HX Edit 3.82 (src/build/HX Edit, or the installed one)')
class CategoryTests(unittest.TestCase):
    """With --nam-category (the launcher's default) the NAM folder is replaced by the NAM categories."""

    def setUp(self):
        for name in ('nam_catalog.load_settings', 'nam_catalog.read_custom_names'):
            mocked = patch(name, return_value={})
            mocked.start()
            self.addCleanup(mocked.stop)

    CACHE = {}                                   # (a prepared copy takes seconds: one per reply for the whole class)

    @classmethod
    def tearDownClass(cls):
        for temp, _, _ in cls.CACHE.values():
            temp.cleanup()
        cls.CACHE.clear()

    def prepared(self, reply):
        key = json.dumps(reply, sort_keys=True)
        if key not in self.CACHE:
            temp = tempfile.TemporaryDirectory()
            res = nam_catalog.prepare_copy(temp.name, floor=floor_firmware.from_identity(reply)).parent / 'res'
            nam_catalog.patch_nam_category(res)
            self.CACHE[key] = (temp, msgpack.unpackb((res / 'HX_ModelCatalog.bin').read_bytes()), res)
        return self.CACHE[key][1:]

    def rows(self, catalog):
        """{category: [model ids of every side]}"""
        return {c['name\0'].rstrip('\0'): [m['id\0'].rstrip('\0') for side in c.get('subcategories\0') or []
                                           for m in side['models\0']] for c in catalog['categories\0']}

    def test_the_full_is_in_a_category_of_its_own_as_a_plain_row_on_every_side_and_the_engine_on_all_only(self):
        catalog, res = self.prepared(REPLY)
        rows = self.rows(catalog)
        self.assertEqual(rows['NAM Full'], ['HD2_AmpNAMA2Full', 'HD2_AmpNAMEngine', 'HD2_AmpNAMA2Full', 'HD2_AmpNAMA2Full'])
        for name, ids in rows.items():
            if name != 'NAM Full':
                self.assertFalse({'HD2_AmpNAMA2Full', 'HD2_AmpNAMEngine'} & set(ids), name)   # nowhere else, NAM Pedal included
        category = next(c for c in catalog['categories\0'] if c['name\0'] == 'NAM Full\0')
        self.assertEqual([(side['name\0'], side['id\0']) for side in category['subcategories\0']],
                         [(name + '\0', ident) for name, ident in nam_catalog.PICKER_SIDES])    # the sides of every NAM category
        sides = [[m['name\0'] for m in side['models\0']] for side in category['subcategories\0']]
        # (the engine's "-" row is there for HX Edit to draw a preset's engine block; on All only, the Full on every side;
        # no capture-group tag spaces)
        self.assertEqual(sides, [['NAM A2 Full\0', '-\0'], ['NAM A2 Full\0'], ['NAM A2 Full\0']])
        self.assertEqual(len({c['id\0'] for c in catalog['categories\0']}), len(catalog['categories\0']))
        self.assertTrue((res / 'icons_category' / nam_catalog.NAM_FULL_CATEGORY[1]).is_file())
        self.assertEqual(rows['NAM Amp'], ['HD2_AmpNAMLite'] * 3)                             # the others keep their rows

    def test_the_workbench_lists_the_full_under_one_all_tab_from_the_real_catalog(self):
        import focus_view
        _, res = self.prepared(REPLY)
        lists = focus_view.catalog(res, {})['lists']
        full = next(group for group in lists if group['name'] == 'NAM Full')
        self.assertEqual(full['folders'], [{'name': 'All', 'models': ['HD2_AmpNAMA2Full']}])   # no Guitar / Bass tab; the engine's row is in the catalog, the page never offers it

    def test_a_floor_without_the_full_has_no_such_category_and_the_rest_is_as_it_was(self):
        plain = {'fmt': 1, 'blocks': [[380, 3600], [768, 750]], 'feat': []}
        catalog, _ = self.prepared(plain)
        rows = self.rows(catalog)
        self.assertNotIn('NAM Full', rows)
        self.assertEqual(rows['NAM Pedal'], ['HD2_AmpNAMLite', 'HD2_AmpNAMPedal'] * 3)
        with_full, _ = self.prepared({**plain, 'blocks': plain['blocks'] + [[383, 100], [517, 7500]]})
        rows_full = self.rows(with_full)
        rows_full.pop('NAM Full')
        self.assertEqual(rows_full, rows)                                                     # nothing else moved


if __name__ == '__main__':
    unittest.main()
