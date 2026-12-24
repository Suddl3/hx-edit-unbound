"""check_payload and marked refuse an untrained Lite payload (floor_lite_store.trained_for): a Lite 16 / Lite 14 store file
must have every weight past its 16 / 14 layers at zero, as nam_refine --layers leaves a trained copy. An A2 Lite merely
marked as Lite 16 keeps all 23 layers and plays on a Lite 16 block as another sound (the volume steps heard on the
owner's Floor, 2026-12-21). Synthetic payloads only."""
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

import floor_lite_store as fls  # noqa: E402


def payload(layers=0.0, live=23):
    """A payload with nonzero weights in its first `live` layers (each layer's first word 0.25), the rest zero."""
    words = list(struct.unpack('<2048f', struct.pack('<8f', .5, -.5, 3, 2.0, 1871 / 1024, 1.0, 0, layers) + bytes(8192 - 32)))
    words[8] = 0.5                                  # (the rechannel)
    for layer in range(live):
        words[fls._layer_start(layer)] = 0.25
        words[fls._layer_start(layer + 1) - 1] = -0.125
    return struct.pack('<2048f', *words)


class UntrainedTests(unittest.TestCase):
    def test_the_layers_end_where_the_weights_do(self):
        self.assertEqual(fls._layer_start(0), 61)
        self.assertEqual(fls._layer_start(16), 1375)
        self.assertEqual(fls._layer_start(23) - 8, 1871)

    def test_a_trained_copy_passes(self):
        fls.check_payload(payload(16 / 32, live=16), 'light16')
        fls.check_payload(payload(14 / 32, live=14), 'light14')
        fls.check_payload(payload(16 / 32, live=14), 'light16')    # (fewer layers are fine)
        fls.check_payload(payload(0.0, live=23), 'original')
        self.assertTrue(fls.trained_for(payload(0.0, live=23), 'original'))

    def test_an_a2_lite_marked_as_lite_16_is_refused(self):
        with self.assertRaises(fls.LiteStoreError) as said:
            fls.check_payload(payload(16 / 32, live=23), 'light16')
        self.assertEqual(str(said.exception), 'Not a trained Lite 16: its layers 17 to 23 are not empty '
                                              '(an A2 Lite marked as Lite 16?). Make the Lite 16 again.')
        with self.assertRaises(fls.LiteStoreError):
            fls.check_payload(payload(14 / 32, live=15), 'light14')
        with self.assertRaises(fls.LiteStoreError):
            fls.check_payload(payload(14 / 32, live=16), 'light14')    # (a Lite 16 marked as Lite 14)

    def test_one_weight_in_layer_17_is_enough(self):
        raw = bytearray(payload(16 / 32, live=16))
        struct.pack_into('<f', raw, 4 * (fls._layer_start(22) + 5), 1e-6)
        self.assertFalse(fls.trained_for(bytes(raw), 'light16'))
        with self.assertRaises(fls.LiteStoreError):
            fls.check_payload(bytes(raw), 'light16')

    def test_marked_never_marks_an_untrained_payload(self):
        trained = fls.marked(payload(0.0, live=16), 'light16')
        self.assertEqual(fls.variant_of(trained), 'light16')
        fls.check_payload(trained, 'light16')
        with self.assertRaises(fls.LiteStoreError):
            fls.marked(payload(0.0, live=23), 'light16')
        with self.assertRaises(fls.LiteStoreError):
            fls.marked(payload(0.0, live=15), 'light14')
        self.assertEqual(fls.marked(payload(0.0, live=23), 'original'), payload(0.0, live=23))


if __name__ == '__main__':
    unittest.main()
