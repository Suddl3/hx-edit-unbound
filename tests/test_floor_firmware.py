import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import msgpack

import floor_firmware
from floor_firmware import FloorFirmware, FloorStore
from nam_catalog import ROOT, prepare_copy


BASELINE = ROOT / 'build' / 'HX Edit' / 'res'


class FloorFirmwareProfileTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop('HX_EDIT_FLOOR_FIRMWARE', None)

    def test_default_is_the_standard_image(self):
        firmware = floor_firmware.profile({})
        self.assertEqual((firmware.nam_cost, firmware.pedal, firmware.source), (3600, False, 'default'))
        self.assertEqual(firmware.nam_load, 36.0)

    def test_settings_then_environment(self):
        firmware = floor_firmware.profile({'floorFirmware': {'namCost': 3250}})
        self.assertEqual((firmware.nam_load, firmware.pedal, firmware.source), (32.5, False, 'settings'))
        os.environ['HX_EDIT_FLOOR_FIRMWARE'] = '{"pedal": true, "pedalCost": 900}'
        firmware = floor_firmware.profile({'floorFirmware': {'namCost': 3250}})
        self.assertEqual((firmware.nam_cost, firmware.pedal, firmware.pedal_load, firmware.source),
                         (3600, True, 9.0, 'environment'))
        self.assertEqual(firmware.describe(), 'NAM A2 Lite 36% + NAM Pedal 9%')

    def test_bad_values_are_refused(self):
        for data in ({'namCost': 32.5}, {'namCost': 900}, {'namCost': True}, {'pedal': 'yes'},
                     {'pedalCost': 50}, {'layers': True}, []):
            with self.assertRaises(ValueError):
                floor_firmware.profile({'floorFirmware': data})
        os.environ['HX_EDIT_FLOOR_FIRMWARE'] = 'not json'
        with self.assertRaisesRegex(ValueError, 'not valid JSON'):
            floor_firmware.profile({})

    def test_record_round_trip_and_legacy_pedal_flag(self):
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(floor_firmware.recorded(temp), FloorFirmware(source='build'))
            Path(temp, 'nam-pedal.flag').write_text('x', encoding='ascii')
            self.assertTrue(floor_firmware.recorded(temp).pedal)          # copies built before the record
            firmware = FloorFirmware(nam_cost=3250, pedal=True, pedal_cost=800, source='settings')
            floor_firmware.record(temp, firmware)
            back = floor_firmware.recorded(temp)
            self.assertEqual((back.nam_cost, back.pedal, back.pedal_cost, back.source), (3250, True, 800, 'build'))


class FloorIdentityTests(unittest.TestCase):
    def test_reply_sets_costs_and_pedal(self):
        firmware = floor_firmware.from_identity({'fmt': 1, 'blocks': [[380, 3250]], 'feat': ['pair', 'mirror']})
        self.assertEqual((firmware.nam_cost, firmware.pedal, firmware.source), (3250, False, 'floor'))
        firmware = floor_firmware.from_identity({'fmt': 1, 'blocks': [[380, 3600], [768, 900]], 'feat': []})
        self.assertEqual((firmware.nam_load, firmware.pedal, firmware.pedal_cost), (36.0, True, 900))

    def test_unknown_replies_are_ignored(self):
        for reply in (None, [], {}, {'fmt': 2, 'blocks': [[380, 3600]]}, {'fmt': 1, 'blocks': [[768, 850]]},
                      {'fmt': 1, 'blocks': [[380, 99999]]}, {'fmt': 1, 'blocks': 'x'}):
            self.assertIsNone(floor_firmware.from_identity(reply))


STORE_TABLE = {'fmt': 2, 'n': 128, 'lo': 1, 'hi': 128, 'layout': 0x1234ABCD, 'vmap': 0x00C0FFEE5EED, 'put_max': 960}
STORE = FloorStore(fmt=2, n=128, lo=1, hi=128, layout=0x1234ABCD, vmap=0x00C0FFEE5EED, put_max=960)


class FloorStoreIdentityTests(unittest.TestCase):
    """The `store` table of the 0x4f reply (builds with the capture store): fixed at build time, so `armed` and the
    mount state are not here (0x13 INFO says those)."""

    def identity(self, store=None, ver=2, **table):
        reply = {'fmt': 1, 'blocks': [[380, 3600]], 'feat': ['store'], 'ver': ver}
        if store is not None or table:
            reply['store'] = {**STORE_TABLE, **table} if store is None else store
        return floor_firmware.from_identity(reply)

    def test_store_table_is_read(self):
        firmware = self.identity(STORE_TABLE)
        self.assertEqual(firmware.store, STORE)
        self.assertEqual((firmware.nam_cost, firmware.pedal, firmware.source), (3600, False, 'floor'))
        self.assertEqual(firmware.store.hi - firmware.store.lo + 1, firmware.store.n)

    def test_no_store_table_means_no_store(self):
        self.assertIsNone(self.identity().store)
        self.assertIsNone(FloorFirmware().store)
        self.assertIsNone(floor_firmware.from_dict({'namCost': 3250}, 'settings').store)
        self.assertIsNone(floor_firmware.profile({'floorFirmware': {'namCost': 3250}}).store)

    def test_ids_as_numbers_or_hex_text(self):
        for layout, vmap in ((0x1234ABCD, 0x00C0FFEE5EED), ('1234abcd', 'c0ffee5eed'), ('0x1234ABCD', '0x00C0FFEE5EED'),
                             (b'1234ABCD', b'00c0ffee5eed')):
            with self.subTest(layout=layout):
                self.assertEqual(self.identity(layout=layout, vmap=vmap).store, STORE)

    def test_a_malformed_store_is_no_store_but_keeps_the_profile(self):
        bad = ({'fmt': True}, {'fmt': 2.0}, {'n': 127}, {'n': 64}, {'n': '64'}, {'lo': 0}, {'lo': 129, 'hi': 128, 'n': 0}, {'hi': 127},
               {'put_max': 0}, {'put_max': 961}, {'put_max': 960.0}, {'put_max': True}, {'layout': 'xyz'},
               {'layout': ''}, {'layout': -1}, {'layout': None}, {'layout': True}, {'layout': bytes([255, 254])},
               {'vmap': 2 ** 64}, {'vmap': [1]}, 'store', [1, 2], 5, {})
        for store in bad:
            with self.subTest(store=store):
                table = store if not isinstance(store, dict) or store == {} else {**STORE_TABLE, **store}
                firmware = self.identity(table)
                self.assertIsNotNone(firmware)
                self.assertIsNone(firmware.store)
                self.assertEqual(firmware.nam_cost, 3600)
        for missing in STORE_TABLE:
            with self.subTest(missing=missing):
                self.assertIsNone(self.identity({k: v for k, v in STORE_TABLE.items() if k != missing}).store)

    def test_the_store_is_not_remembered_recorded_or_compared(self):
        firmware = self.identity(STORE_TABLE)
        self.assertEqual(firmware, FloorFirmware(nam_cost=3600, source='floor'))
        saved = {}
        with patch('nam_catalog.save_setting', lambda k, v: saved.update({k: v})):
            floor_firmware.remember(firmware)
        self.assertEqual(saved, {'floorFirmwareSeen': {'namCost': 3600, 'pedal': False}, 'floorStoreSeen': True})
        self.assertIsNone(floor_firmware.from_dict(saved['floorFirmwareSeen'], 'remembered').store)
        with tempfile.TemporaryDirectory() as temp:
            floor_firmware.record(temp, firmware)
            self.assertNotIn('store', json.loads(Path(temp, floor_firmware.RECORD).read_text(encoding='utf-8')))
            self.assertIsNone(floor_firmware.recorded(temp).store)

    def test_ask_floor_carries_the_store_through_a_raw_reply(self):
        reply = {b'fmt': 1, b'blocks': [[380, 3600]], b'feat': [b'store'], b'ver': 2,
                 b'store': {b'fmt': 2, b'n': 128, b'lo': 1, b'hi': 128, b'layout': 0x1234ABCD, b'vmap': 0x00C0FFEE5EED,
                            b'put_max': 960}}
        self.assertEqual(floor_firmware.from_identity(floor_firmware._text(reply)).store, STORE)

    def test_the_contract_numbers_the_firmware_is_built_to(self):
        import floor_store_contract
        from floor_store_contract import IDENTIFY_FMT, SLOT_HI, SLOT_LO, SLOT_N, STORE_FMT
        self.assertEqual((IDENTIFY_FMT, STORE_FMT, SLOT_LO, SLOT_HI, SLOT_N), (1, 2, 1, 128, 128))
        self.assertFalse(hasattr(floor_store_contract, 'IDENTIFY_VER'))            # (`ver` says nothing about the store)
        self.assertEqual((STORE.fmt, STORE.lo, STORE.hi, STORE.n), (STORE_FMT, SLOT_LO, SLOT_HI, SLOT_N))

    def test_a_store_this_editor_writes_has_no_update_to_ask_for(self):
        for ver in (1, 2, 3, None, 'x'):                    # the store is told by its table: `ver` plays no part
            with self.subTest(ver=ver):
                firmware = self.identity(STORE_TABLE, ver=ver)
                self.assertEqual((firmware.store, firmware.store_update), (STORE, None))
        self.assertFalse(hasattr(self.identity(STORE_TABLE), 'ver'))

    def test_an_older_store_is_no_store_and_says_the_floor_must_update(self):
        # the first store format: format 1, user numbers 8..71 (whatever `ver` the reply carries)
        old = {**STORE_TABLE, 'fmt': 1, 'n': 64, 'lo': 8, 'hi': 71}
        for ver in (1, 2, None, 0):
            with self.subTest(ver=ver):
                firmware = self.identity(old, ver=ver)
                self.assertEqual((firmware.store, firmware.store_update, firmware.nam_cost), (None, 'floor', 3600))

    def test_a_newer_store_is_no_store_and_says_the_editor_must_update(self):
        for ver in (1, 2):
            firmware = self.identity({**STORE_TABLE, 'fmt': 3}, ver=ver)
            self.assertEqual((firmware.store, firmware.store_update), (None, 'editor'))

    def test_no_store_table_asks_for_no_update(self):
        for ver in (1, 2, None):
            firmware = self.identity(ver=ver)
            self.assertEqual((firmware.store, firmware.store_update), (None, None))
        self.assertIsNone(self.identity('store').store_update)                      # a malformed table: nothing to say

    def test_the_update_fact_is_not_remembered_recorded_or_compared(self):
        firmware = self.identity({**STORE_TABLE, 'fmt': 1}, ver=1)
        self.assertEqual(firmware, FloorFirmware(nam_cost=3600, source='floor'))
        with tempfile.TemporaryDirectory() as temp:
            floor_firmware.record(temp, firmware)
            data = json.loads(Path(temp, floor_firmware.RECORD).read_text(encoding='utf-8'))
            self.assertFalse({'ver', 'store_update', 'store'} & set(data))

    def test_whether_the_store_parts_are_shown(self):
        # (the Floor's answer now; without one, whether the last Floor that answered had a store)
        saved = {}
        with patch('nam_catalog.save_setting', lambda k, v: saved.update({k: v})):
            for table, shown in ((STORE_TABLE, True), ({**STORE_TABLE, 'fmt': 1}, True), ({**STORE_TABLE, 'fmt': 3}, True),
                                 (None, False), ('store', False)):
                with self.subTest(table=table):
                    firmware = self.identity(table) if table is not None else self.identity()
                    self.assertEqual(floor_firmware.store_shown(firmware, {'floorStoreSeen': not shown}), shown)
                    floor_firmware.remember(firmware)
                    self.assertIs(saved['floorStoreSeen'], shown)
        for firmware in (None, FloorFirmware(source='remembered'), FloorFirmware(source='assumed')):
            self.assertTrue(floor_firmware.store_shown(firmware, {'floorStoreSeen': True}))
            self.assertFalse(floor_firmware.store_shown(firmware, {'floorStoreSeen': False}))
            self.assertFalse(floor_firmware.store_shown(firmware, {}))

    def test_a_reply_without_ver_still_has_its_store(self):
        firmware = floor_firmware.from_identity({'fmt': 1, 'blocks': [[380, 3600]], 'feat': ['store'], 'store': STORE_TABLE})
        self.assertEqual((firmware.store, firmware.store_update), (STORE, None))


FAKE_HX_CTL = """
class HxError(Exception):
    pass
EDITOR = dict(local=0x1000, remote=0x03ED, svc=6)
REPLY = None
CLOSED = []
class Channel:
    def __init__(self, link, timeout, **stream):
        assert stream == EDITOR and link == 'link'
    def request(self, cmd, params=None):
        assert cmd == 0x4f
        if isinstance(REPLY, Exception):
            raise REPLY
        return REPLY
    def close(self):
        CLOSED.append(True)
"""


class AskFloorTests(unittest.TestCase):
    def setUp(self):
        self.tools = tempfile.TemporaryDirectory()
        self.addCleanup(self.tools.cleanup)
        Path(self.tools.name, 'hx_ctl.py').write_text(FAKE_HX_CTL, encoding='utf-8')
        import sys
        sys.modules.pop('hx_ctl', None)
        self.addCleanup(sys.modules.pop, 'hx_ctl', None)

    def ask(self, reply, path='floor'):
        from contextlib import contextmanager
        import sys

        @contextmanager
        def opener(p):
            self.assertEqual(p, 'floor')
            yield 'link'
        sys.path.insert(0, self.tools.name)
        try:
            import hx_ctl
        finally:
            sys.path.pop(0)
        hx_ctl.REPLY = reply if not callable(reply) else reply(hx_ctl)
        result = floor_firmware.ask_floor(self.tools.name, find=lambda: path, opener=opener)
        return result, hx_ctl.CLOSED

    def test_reply_with_raw_keys_gives_the_profile(self):
        firmware, closed = self.ask({b'fmt': 1, b'blocks': [[380, 3250]], b'feat': [b'pair', b'mirror']})
        self.assertEqual((firmware.nam_cost, firmware.pedal, firmware.source), (3250, False, 'floor'))
        self.assertEqual(closed, [True])

    def test_refusal_no_floor_or_failure_give_none(self):
        self.assertEqual(self.ask(lambda m: m.HxError('cmd 0x4f refused: status 255'))[0], None)
        self.assertEqual(self.ask({b'fmt': 1}, path=None)[0], None)
        self.assertEqual(self.ask(lambda m: OSError('timed out'))[0], None)
        self.assertEqual(self.ask({b'fmt': 9, b'blocks': [[380, 3600]]})[0], None)


@unittest.skipUnless(BASELINE.is_dir(), 'requires the prepared HX Edit 3.82 baseline')
class DetectTests(unittest.TestCase):
    """floor_firmware.detect: the Floor's answer (remembered), else a hand-set profile, else the last answer, else the
    basic NAM firmware."""

    def run_detect(self, settings, answer):
        saved = {}
        with patch.dict(os.environ, {}, clear=False), patch('nam_catalog.save_setting', lambda k, v: saved.update({k: v})):
            os.environ.pop('HX_EDIT_FLOOR_FIRMWARE', None)
            os.environ.pop('HX_EDIT_FLOOR_ASK', None)
            asked = []
            got = floor_firmware.detect('tools', ask=lambda tools: asked.append(tools) or answer, settings=settings)
        return got, saved, asked

    def test_the_floor_answer_wins_and_is_remembered(self):
        pedal = FloorFirmware(nam_cost=3250, pedal=True, pedal_cost=750, source='floor')
        got, saved, asked = self.run_detect({'floorFirmwareSeen': {'namCost': 3600, 'pedal': False}}, pedal)
        self.assertEqual((got.nam_cost, got.pedal, got.source), (3250, True, 'floor'))
        self.assertEqual(saved, {'floorFirmwareSeen': {'namCost': 3250, 'pedal': True, 'pedalCost': 750}})
        self.assertEqual(asked, ['tools'])

    def test_no_answer_uses_the_last_one_else_the_basic_firmware(self):
        got, saved, _ = self.run_detect({'floorFirmwareSeen': {'namCost': 3250, 'pedal': True}}, None)
        self.assertEqual((got.nam_cost, got.pedal, got.source), (3250, True, 'remembered'))
        self.assertEqual(saved, {})
        got, _, _ = self.run_detect({}, None)
        self.assertEqual((got.nam_cost, got.pedal, got.source), (3600, False, 'assumed'))
        got, _, _ = self.run_detect({'floorFirmwareSeen': 'broken'}, None)
        self.assertEqual(got.source, 'assumed')

    def test_a_hand_set_profile_beats_the_last_answer_and_asking_can_be_off(self):
        got, _, _ = self.run_detect({'floorFirmware': {'namCost': 3250}, 'floorFirmwareSeen': {'namCost': 3600}}, None)
        self.assertEqual((got.nam_cost, got.source), (3250, 'settings'))
        got, _, asked = self.run_detect({'floorFirmwareAsk': False}, FloorFirmware(pedal=True, source='floor'))
        self.assertEqual((asked, got.pedal, got.source), ([], False, 'assumed'))


@unittest.skipUnless(BASELINE.is_dir(), 'requires the prepared HX Edit 3.82 baseline (src/build/HX Edit, not in the repo)')
class FloorCatalogTests(unittest.TestCase):
    def setUp(self):
        for name in ('nam_catalog.load_settings', 'nam_catalog.read_custom_names'):
            mocked = patch(name, return_value={})
            mocked.start()
            self.addCleanup(mocked.stop)

    def catalog(self, firmware):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        res = prepare_copy(temp.name, floor=firmware).parent / 'res'
        symbols = json.loads((res / 'Helix.sym').read_bytes())
        original = json.loads((BASELINE / 'Helix.sym').read_bytes())
        loads = {m['symbolicID\0'].rstrip('\0'): round(m['load\0'], 3)
                 for m in msgpack.unpackb((res / 'HelixModelDefs.bin').read_bytes())
                 if m['symbolicID\0'].startswith('HD2_AmpNAM')}
        changed = [i for i, s in enumerate(symbols) if s != original[i]]
        return changed, loads, floor_firmware.recorded(res)

    def test_standard_floor_matches_the_plain_catalog(self):
        changed, loads, recorded = self.catalog(FloorFirmware())
        self.assertEqual((changed, loads), ([380], {'HD2_AmpNAMLite': 36.0}))
        self.assertEqual((recorded.nam_cost, recorded.pedal), (3600, False))

    def test_pair_floor_declares_its_lower_cost(self):
        changed, loads, recorded = self.catalog(FloorFirmware(nam_cost=3250))
        self.assertEqual((changed, loads), ([380], {'HD2_AmpNAMLite': 32.5}))
        self.assertEqual(recorded.nam_cost, 3250)

    def test_pedal_floor_adds_only_the_pedal_block(self):
        changed, loads, recorded = self.catalog(FloorFirmware(nam_cost=3250, pedal=True))
        self.assertEqual(changed, [380, 768])                      # no LT layer blocks on the Floor
        self.assertEqual(loads, {'HD2_AmpNAMLite': 32.5, 'HD2_AmpNAMPedal': 7.5})
        self.assertTrue(recorded.pedal)


if __name__ == '__main__':
    unittest.main()
