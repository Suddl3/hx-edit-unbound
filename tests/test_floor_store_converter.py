"""The capture converter (src/floor_raw_converter): a NAM A2 Full capture -> raw values v1, run from the hx-unbound-floor
checkout beside the editor, in a child Python of its own. The converter itself is not in this repository.

Two groups. The protocol tests run everywhere: they put a stand-in nam_full_raw.py into a temporary checkout and check what
the editor does around it (the lookup, the child process, a refusal, a crash, a hang, the scrubbed environment, nothing
written into the checkout). The real-converter tests use a synthetic capture (built here, no third-party model) and skip,
with the reason, when the checkout on this PC has no nam_full_raw.py."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zlib

import floor_raw_converter as converter

# the A2 8-channel WaveNet architecture (NeuralAmpModelerCore's A2; the same lists the converter checks)
KERNEL = [6] * 14 + [15, 15] + [6] * 7
DILATION = [1, 3, 7, 17, 41, 101, 239] * 2 + [1, 13] + [1, 3, 7, 17, 41, 101, 239]
N_WEIGHTS = 12146
RAW_BYTES = 48428


def film():
    return {'active': False, 'shift': True, 'groups': 1}


def synthetic_capture(path, *, channels=8, name='Synthetic test capture', weights=None, seed=1):
    """A plain one-layer-array WaveNet .nam with the A2 architecture and made-up weights (a stand-in for CI: no real
    capture is needed or shipped). channels != 8 makes a capture that is not an A2 Full."""
    n = len(KERNEL)
    layer = {'input_size': 1, 'condition_size': 1, 'head': {'out_channels': 1, 'kernel_size': 16, 'bias': True},
             'channels': channels, 'kernel_sizes': KERNEL, 'dilations': DILATION,
             'activation': [{'type': 'LeakyReLU', 'negative_slope': 0.01}] * n, 'bottleneck': channels,
             'head1x1': {'active': False, 'out_channels': 1, 'groups': 1}, 'layer1x1': {'active': True, 'groups': 1},
             'groups_input': 1, 'groups_input_mixin': 1,
             'gating_mode': ['none'] * n, 'secondary_activation': [None] * n, 'slimmable': None}
    for key in ('conv_pre_film', 'conv_post_film', 'input_mixin_pre_film', 'input_mixin_post_film',
                'activation_pre_film', 'activation_post_film', 'layer1x1_post_film', 'head1x1_post_film'):
        layer[key] = film()
    if weights is None:
        state, weights = seed, []
        for _ in range(N_WEIGHTS):                  # a small deterministic generator: values between -0.5 and 0.5
            state = (state * 1103515245 + 12345) & 0x7FFFFFFF
            weights.append(round(state / 0x7FFFFFFF - 0.5, 6))
    model = {'version': '0.7.0', 'architecture': 'WaveNet', 'sample_rate': 48000.0, 'weights': weights,
             'config': {'layers': [layer], 'head': None, 'head_scale': 1.0}, 'metadata': {'name': name}}
    Path(path).write_text(json.dumps(model), encoding='utf-8')
    return Path(path)


STAND_IN = '''
import hashlib, os, struct, sys
class NamRawError(ValueError):
    pass
def to_raw_v1(path):
    blob = open(path, "rb").read()
    if blob.startswith(b"refuse"):
        raise NamRawError("not an A2 Full capture: refused by the stand-in")
    if blob.startswith(b"crash"):
        raise RuntimeError("the stand-in crashed")
    if blob.startswith(b"hang"):
        import time
        time.sleep(60)
    n = 12107
    raw = struct.pack("<%dI" % n, *range(n))
    env = ",".join(sorted(k for k in os.environ if k.startswith(("NAM_", "FN", "HX_", "SSIM_"))))
    info = dict(layout=0x558F6EB3, vmap=0x8C35131C, crc32=zlib_crc(raw), cid=hashlib.sha256(blob).digest()[:16],
                name="stand-in env=" + env + " path0=" + os.path.basename(sys.path[0]) + " mods=" + ",".join(
                    sorted(m for m in ("floor_raw_converter",) if m in sys.modules)))
    return raw, info
def zlib_crc(raw):
    import zlib
    return zlib.crc32(raw) & 0xFFFFFFFF
'''


def make_checkout(folder, *, converter_source=STAND_IN):
    """A temporary hx-unbound-floor checkout: only helix-floor/floor/nam_full_raw.py (the lookup needs nothing else)."""
    floor = Path(folder, 'helix-floor', 'floor')
    floor.mkdir(parents=True)
    if converter_source is not None:
        (floor / 'nam_full_raw.py').write_text(converter_source, encoding='utf-8')
    return floor


class LookupTests(unittest.TestCase):
    def test_the_converter_folder_is_the_checkouts_floor_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            floor = make_checkout(folder)
            self.assertEqual(converter.converter_folder(root=folder), floor)

    def test_a_checkout_without_the_converter_has_no_converter_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            make_checkout(folder, converter_source=None)
            self.assertIsNone(converter.converter_folder(root=folder))
        self.assertIsNone(converter.converter_folder(root=''))

    def test_the_checkout_is_found_the_way_the_floor_tools_are(self):
        # floor_send.tools_root: HX_UNBOUND_FLOOR, the "floorTools" setting, else the folder beside the editor
        with tempfile.TemporaryDirectory() as folder:
            floor = make_checkout(folder)
            auto = floor / 'auto'
            auto.mkdir()
            (auto / 'floor_look.py').write_text('', encoding='utf-8')
            with mock.patch.dict(os.environ, {'HX_UNBOUND_FLOOR': folder}):
                self.assertEqual(Path(converter.converter_folder({})).resolve(), floor.resolve())
            with mock.patch.dict(os.environ, {'HX_UNBOUND_FLOOR': ''}):
                self.assertEqual(Path(converter.converter_folder({'floorTools': folder})).resolve(), floor.resolve())

    def test_no_checkout_is_a_converter_missing_error_with_a_message_for_the_user(self):
        with tempfile.TemporaryDirectory() as folder:
            capture = Path(folder, 'a.nam')
            capture.write_bytes(b'x')
            with mock.patch.object(converter, 'converter_folder', return_value=None):
                with self.assertRaises(converter.ConverterMissing) as caught:
                    converter.to_raw_v1(capture)
            self.assertIn('hx-unbound-floor', str(caught.exception))
            self.assertTrue(issubclass(converter.ConverterMissing, converter.ConverterError))
            self.assertFalse(issubclass(converter.ConverterError, ValueError))      # (a missing converter is not a refusal)
            self.assertTrue(issubclass(converter.NamRawError, ValueError))


class ProtocolTests(unittest.TestCase):
    """The editor's side of the child process, against a stand-in converter in a temporary checkout."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.floor = make_checkout(Path(self.temp.name, 'hx-unbound-floor'))
        self.capture = Path(self.temp.name, 'capture.nam')
        self.capture.write_bytes(b'a capture')

    def convert(self, content=None, **options):
        if content is not None:
            self.capture.write_bytes(content)
        return converter.to_raw_v1(self.capture, folder=self.floor, **options)

    def test_a_capture_converts_to_the_raw_values_and_the_ids(self):
        raw, info = self.convert()
        self.assertEqual(len(raw), RAW_BYTES)
        self.assertEqual((info['layout'], info['vmap']), (0x558F6EB3, 0x8C35131C))
        self.assertEqual(info['crc32'], zlib.crc32(raw) & 0xFFFFFFFF)
        self.assertEqual(info['cid'], hashlib.sha256(b'a capture').digest()[:16])
        self.assertEqual(len(info['cid']), 16)

    def test_a_refusal_is_a_value_error_the_queue_drops(self):
        with self.assertRaises(converter.NamRawError) as caught:
            self.convert(b'refuse this')
        self.assertIsInstance(caught.exception, ValueError)
        self.assertIn('not an A2 Full', str(caught.exception))

    def test_a_crash_is_a_converter_error_not_a_refusal(self):
        with self.assertRaises(converter.ConverterError) as caught:
            self.convert(b'crash')
        self.assertNotIsInstance(caught.exception, (ValueError, converter.ConverterMissing))
        self.assertIn('crashed', str(caught.exception))

    def test_a_hang_is_cut_off(self):
        with self.assertRaises(converter.ConverterError):
            self.convert(b'hang', timeout=1.0)

    def test_a_python_that_cannot_start_is_a_converter_error(self):
        with self.assertRaises(converter.ConverterError):
            self.convert(python=str(Path(self.temp.name, 'no-such-python.exe')))

    def test_a_folder_without_the_converter_is_missing(self):
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(converter.ConverterMissing):
                converter.to_raw_v1(self.capture, folder=empty)

    def test_a_stray_generator_switch_in_the_environment_does_not_reach_the_child(self):
        with mock.patch.dict(os.environ, {'NAM_FN6C': '1', 'FN1_NAM_FULL': 'x', 'HX_UNBOUND_FLOOR': 'y', 'SSIM_RECIPS_HW': '1'}):
            _, info = self.convert()
        # (the stand-in lists the switches it sees: only NAM_FULL_A2, which the child sets itself, to the capture)
        self.assertIn('env=NAM_FULL_A2 ', info['name'])

    def test_the_child_is_isolated_and_the_editor_process_gains_no_generator_module(self):
        _, info = self.convert()
        self.assertIn(f'path0={self.floor.name}', info['name'])     # the checkout's folder first on the child's path
        self.assertIn('mods=', info['name'])
        self.assertNotIn('nam_full_raw', sys.modules)
        self.assertNotIn(str(self.floor), sys.path)

    def test_nothing_is_written_into_the_checkout(self):
        before = sorted(p.relative_to(self.floor).as_posix() for p in self.floor.rglob('*'))
        self.convert()
        self.assertEqual(sorted(p.relative_to(self.floor).as_posix() for p in self.floor.rglob('*')), before)


class RealConverterTests(unittest.TestCase):
    """The checkout's own converter on a synthetic capture. Skipped when this PC's hx-unbound-floor has none."""

    @classmethod
    def setUpClass(cls):
        cls.folder = converter.converter_folder({})
        if cls.folder is None and os.environ.get('REQUIRE_REAL_CONVERTER') == '1':      # (CI, once the converter is published)
            raise AssertionError('REQUIRE_REAL_CONVERTER is set but there is no hx-unbound-floor checkout with '
                                 'helix-floor/floor/nam_full_raw.py')
        if cls.folder is None:
            raise unittest.SkipTest('no hx-unbound-floor checkout with helix-floor/floor/nam_full_raw.py beside the editor '
                                    '(or at HX_UNBOUND_FLOOR): the real converter is not tested here')
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)

    def capture(self, name='synthetic.nam', **options):
        return synthetic_capture(Path(self.temp.name, name), **options)

    def test_a_synthetic_a2_capture_converts(self):
        path = self.capture(name='full.nam')
        raw, info = converter.to_raw_v1(path, folder=self.folder)
        self.assertEqual(len(raw), RAW_BYTES)
        self.assertEqual(info['crc32'], zlib.crc32(raw) & 0xFFFFFFFF)
        self.assertEqual(info['cid'], hashlib.sha256(path.read_bytes()).digest()[:16])
        self.assertEqual(info['name'], 'Synthetic test capture')
        self.assertTrue(0 < info['layout'] <= 0xFFFFFFFF and 0 < info['vmap'] <= 0xFFFFFFFF)

    def test_the_ids_do_not_depend_on_the_capture(self):
        first = converter.to_raw_v1(self.capture(name='one.nam', seed=1), folder=self.folder)
        second = converter.to_raw_v1(self.capture(name='two.nam', seed=2), folder=self.folder)
        self.assertNotEqual(first[0], second[0])
        self.assertEqual((first[1]['layout'], first[1]['vmap']), (second[1]['layout'], second[1]['vmap']))
        self.assertNotEqual(first[1]['crc32'], second[1]['crc32'])

    def test_a_capture_that_is_not_an_a2_full_is_refused(self):
        with self.assertRaises(converter.NamRawError):
            converter.to_raw_v1(self.capture(name='lite.nam', channels=3), folder=self.folder)
        junk = Path(self.temp.name, 'junk.nam')
        junk.write_bytes(b'not a model')
        with self.assertRaises(converter.NamRawError):
            converter.to_raw_v1(junk, folder=self.folder)
        with self.assertRaises(converter.NamRawError):
            converter.to_raw_v1(self.capture(name='short.nam', weights=[0.0] * 100), folder=self.folder)

    def test_the_default_lookup_finds_it_and_the_session_converter_uses_it(self):
        import floor_capture_store
        path = self.capture(name='session.nam')
        raw, info = floor_capture_store._default_convert(path, 25.0)
        self.assertEqual(len(raw), RAW_BYTES)
        self.assertEqual(info['crc32'], zlib.crc32(raw) & 0xFFFFFFFF)


class NoLocalCaptureTests(unittest.TestCase):
    """Every capture here is made by the test (no third-party capture, nothing read from outside the temp folder: the
    scan of every test file and the run-time guard are tests/test_no_local_paths.py)."""

    def test_the_synthetic_capture_needs_nothing_outside_its_own_folder(self):
        # (conftest refuses a .nam read from anywhere but the temp folder, so this also shows nothing else is read)
        with tempfile.TemporaryDirectory() as folder:
            path = synthetic_capture(Path(folder, 'made.nam'))
            self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['architecture'], 'WaveNet')

    def test_the_synthetic_capture_is_small_and_deterministic(self):
        with tempfile.TemporaryDirectory() as folder:
            first = synthetic_capture(Path(folder, 'a.nam'), seed=7).read_bytes()
            again = synthetic_capture(Path(folder, 'b.nam'), seed=7).read_bytes()
            other = synthetic_capture(Path(folder, 'c.nam'), seed=8).read_bytes()
        self.assertEqual(first, again)
        self.assertNotEqual(first, other)
        self.assertLess(len(first), 400_000)
        self.assertEqual(len(json.loads(first)['weights']), N_WEIGHTS)


class RequiredConverterTests(unittest.TestCase):
    def test_a_missing_converter_fails_instead_of_skipping_when_it_is_required(self):
        with mock.patch.object(converter, 'converter_folder', return_value=None):
            with mock.patch.dict(os.environ, {'REQUIRE_REAL_CONVERTER': '1'}):
                with self.assertRaises(AssertionError):
                    RealConverterTests.setUpClass()
            with mock.patch.dict(os.environ, {'REQUIRE_REAL_CONVERTER': ''}):
                with self.assertRaises(unittest.SkipTest):
                    RealConverterTests.setUpClass()


if __name__ == '__main__':
    unittest.main()
