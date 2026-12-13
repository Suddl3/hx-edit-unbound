"""NAM Lite captures in the Floor's store: the contract's kinds, the 0x4f `store` table's kinds marker and the
per-variant readiness. A table without the marker (a store for the Full only) is read exactly as before. No device."""
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

import floor_firmware  # noqa: E402
from floor_firmware import FloorFirmware, from_identity, lite_store, lite_store_status, store_status  # noqa: E402
import floor_store_contract as contract  # noqa: E402

TABLE = {'fmt': 2, 'n': 128, 'lo': 1, 'hi': 128, 'layout': 0x1234ABCD, 'vmap': 0xC0FFEE, 'put_max': 960}


def reply(table=TABLE, blocks=((380, 3250), (383, 100), (517, 7500))):
    return {'fmt': 1, 'ver': 2, 'blocks': [list(b) for b in blocks], 'store': table}


class ContractTests(unittest.TestCase):
    def test_the_kinds_and_layer_bytes(self):
        self.assertEqual((contract.KIND_FULL, contract.KIND_LITE, contract.KIND_PEDAL), (1, 2, 3))
        self.assertEqual({v: contract.VARIANTS[v] for v in contract.LITE_VARIANTS},
                         {'original': (2, 0), 'light16': (2, 16), 'light14': (2, 14), 'pedal': (3, 0)})
        self.assertEqual(contract.VARIANTS['full'], (1, None))

    def test_the_layer_byte_rides_in_key_5s_second_byte(self):
        # (request keys stop at 15, so no new key; 0x1002 = Lite 16)
        self.assertEqual(contract.kind_word(2, 16), 0x1002)
        self.assertEqual(contract.kind_word(2, 0), 2)
        self.assertEqual(contract.kind_word(3, 0), 3)
        self.assertEqual(contract.kind_word(1), 1)
        self.assertEqual(contract.split_kind(0x0E02), (2, 14))
        self.assertEqual(contract.split_kind(2), (2, 0))
        self.assertEqual(contract.split_kind(1), (1, None))
        self.assertNotIn('layers', contract.P)

    def test_each_block_takes_what_its_kernel_plays(self):
        self.assertEqual(contract.BLOCK_VARIANTS['HD2_AmpNAMLite16'], ('light16', 'light14'))
        self.assertEqual(contract.BLOCK_VARIANTS['HD2_AmpNAMLite'], ('original', 'light16', 'light14'))
        self.assertEqual(contract.BLOCK_VARIANTS['HD2_AmpNAMPedal'], ('pedal',))


class MarkerTests(unittest.TestCase):
    def test_a_table_without_the_marker_is_a_full_only_store(self):
        firmware = from_identity(reply())
        self.assertEqual(firmware.store.kinds, (1,))
        self.assertFalse(firmware.store.lite)
        self.assertFalse(lite_store(firmware))
        self.assertEqual(store_status(firmware)[0], 'ready')
        self.assertEqual(lite_store_status(firmware, 'original')[0], 'no-lite')

    def test_the_marker_lists_the_kinds(self):
        firmware = from_identity(reply({**TABLE, 'kinds': [1, 2, 3]}))
        self.assertEqual(firmware.store.kinds, (1, 2, 3))
        self.assertTrue(lite_store(firmware))

    def test_a_marker_that_cannot_be_read_is_no_store(self):
        for bad in ([], 'yes', [True], ['2'], [9]):
            firmware = from_identity(reply({**TABLE, 'kinds': bad}))
            self.assertIsNone(firmware.store, bad)

    def test_unknown_kinds_are_ignored_beside_known_ones(self):
        self.assertEqual(from_identity(reply({**TABLE, 'kinds': [2, 9, 1]})).store.kinds, (1, 2))

    def test_a_lite_only_store_needs_no_full_table(self):
        table = {k: v for k, v in TABLE.items() if k not in ('layout', 'vmap')}
        firmware = from_identity(reply({**table, 'kinds': [2, 3]}, blocks=((380, 3250), (768, 750))))
        self.assertEqual(firmware.store.kinds, (2, 3))
        self.assertEqual(store_status(firmware)[0], 'no-full')            # (the Full's own readiness is unchanged)
        self.assertEqual(lite_store_status(firmware, 'original'), ('ready', ''))
        self.assertEqual(lite_store_status(firmware, 'pedal'), ('ready', ''))
        self.assertEqual(lite_store_status(firmware, 'light16')[0], 'no-block')
        # without the marker such a table is still refused as before (a Full store needs its table ids)
        self.assertIsNone(from_identity(reply(table)).store)


class LiteReadinessTests(unittest.TestCase):
    def floor(self, **blocks):
        store = floor_firmware.FloorStore(fmt=2, n=128, lo=1, hi=128, layout=1, vmap=2, put_max=960, kinds=(1, 2, 3))
        return FloorFirmware(store=store, full=True, engine=True, source='floor', ver=2, **blocks)

    def test_each_variant_needs_its_block(self):
        self.assertEqual(lite_store_status(self.floor(), 'light16'),
                         ('no-block', 'This Floor firmware has no NAM Lite 16 block, so the Lite 16 version saves no DSP '
                                      'on it.'))
        self.assertEqual(lite_store_status(self.floor(lite16=True), 'light16'), ('ready', ''))
        self.assertEqual(lite_store_status(self.floor(lite14=True), 'light14'), ('ready', ''))
        self.assertEqual(lite_store_status(self.floor(), 'pedal')[0], 'no-block')
        self.assertEqual(lite_store_status(self.floor(), 'original'), ('ready', ''))

    def test_a_store_without_the_pedal_kind_refuses_pedal(self):
        store = floor_firmware.FloorStore(fmt=2, n=128, lo=1, hi=128, layout=1, vmap=2, put_max=960, kinds=(1, 2))
        firmware = FloorFirmware(store=store, full=True, engine=True, source='floor', ver=2, pedal=True)
        self.assertEqual(lite_store_status(firmware, 'pedal')[0], 'no-lite')
        self.assertEqual(lite_store_status(firmware, 'original')[0], 'ready')

    def test_only_a_live_answer_counts(self):
        store = floor_firmware.FloorStore(fmt=2, n=128, lo=1, hi=128, layout=1, vmap=2, put_max=960, kinds=(1, 2, 3))
        remembered = FloorFirmware(store=store, full=True, engine=True, source='remembered', ver=2)
        self.assertFalse(lite_store(remembered))
        self.assertEqual(lite_store_status(remembered, 'original')[0], 'unknown')
        self.assertFalse(lite_store(FloorFirmware()))
        self.assertEqual(lite_store_status(FloorFirmware(), 'full')[0], 'unknown-variant')


if __name__ == '__main__':
    unittest.main()
