"""Mac phase 4, slice 4-5a: Level presets' measuring on the Mac. The measurer finds the Floor as Core Audio's
"HELIX Audio" (nam_level_measure_macos.py), and the launcher gives LevelFlow a Meter running that wrapper and CoreMIDI's
load_preset (level_options). No device, no audio, no HX Edit."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))

import nam_level  # noqa: E402
import nam_level_measure  # noqa: E402
import nam_level_measure_macos as mac  # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fake_sounddevice(devices):
    apis = [{'name': 'Core Audio'}, {'name': 'Something Else'}]
    return types.SimpleNamespace(query_devices=lambda: devices, query_hostapis=lambda index: apis[index])


def device(name, inputs, outputs, api=0):
    return {'name': name, 'hostapi': api, 'max_input_channels': inputs, 'max_output_channels': outputs}


class TheDevice(unittest.TestCase):
    def find(self, devices, kind):
        with patch.dict(sys.modules, {'sounddevice': fake_sounddevice(devices)}):
            return mac.find_device('ignored', kind)

    def test_the_floor_is_helix_audio_on_core_audio_both_ways(self):
        devices = [device('MacBook Pro Microphone', 1, 0), device('HELIX Audio', 8, 8)]
        self.assertEqual(self.find(devices, 'input'), 1)
        self.assertEqual(self.find(devices, 'output'), 1)

    def test_another_api_or_fewer_channels_is_not_the_floor(self):
        for devices in ([device('HELIX Audio', 8, 8, api=1)], [device('HELIX Audio', 2, 2)], [device('VB-Cable', 8, 8)]):
            with self.assertRaises(RuntimeError) as caught:
                self.find(devices, 'input')
            self.assertEqual(str(caught.exception),
                             'The Floor is not available as a USB audio device (HELIX Audio, 8 channels).')

    def test_the_shared_measurer_uses_it(self):
        # (measure, guitar_level and serve's ready look the device up by the module's name, so they find the Mac's)
        self.assertIs(nam_level_measure.find_device, mac.find_device)

    def test_serve_answers_ready_with_the_macs_refusal(self):
        lines, out = [json.dumps({'mode': 'ready'}) + '\n'], []
        writer = types.SimpleNamespace(write=out.append, flush=lambda: None)
        fakes = {'sounddevice': fake_sounddevice([]), 'numpy': types.ModuleType('numpy'),
                 'soundfile': types.ModuleType('soundfile')}
        with patch.dict(sys.modules, fakes):
            nam_level_measure.serve(lines, writer)
        self.assertEqual(json.loads(out[0]), {'ok': False, 'error':
                         'The Floor is not available as a USB audio device (HELIX Audio, 8 channels).'})

    def test_it_runs_from_beside_the_shared_measurer(self):
        text = (SRC / 'nam_level_measure_macos.py').read_text(encoding='utf-8')
        self.assertIn('import nam_level_measure', text)
        self.assertIn("if __name__ == '__main__':", text)


@unittest.skipIf(os.name == 'nt', 'fcntl')
class TheLauncher(unittest.TestCase):
    def setUp(self):
        self.launcher = load('launcher_45', SRC / 'start-hx-edit-nam-macos.py')

    def test_level_is_on_with_the_library(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('HX_EDIT_NO_LEVEL', None)
            options = self.launcher.level_options(True, Path('/Resources'))
        self.assertIs(options['level'], True)
        self.assertEqual(set(options['level_files']), {'meter_factory', 'load_preset'})
        import midi_macos
        self.assertIs(options['level_files']['load_preset'], midi_macos.load_preset)

    def test_off_without_the_library_or_when_asked(self):
        self.assertEqual(self.launcher.level_options(False, Path('/Resources')), {'level': False})
        with patch.dict(os.environ, {'HX_EDIT_NO_LEVEL': '1'}):
            self.assertEqual(self.launcher.level_options(True, Path('/Resources')), {'level': False})

    def test_the_meter_runs_the_mac_wrapper_shipped_in_resources(self):
        with tempfile.TemporaryDirectory() as folder:
            resources = Path(folder)
            meter = self.launcher.level_options(True, resources)['level_files']['meter_factory'](resources / 'di.wav')
        self.assertIsInstance(meter, nam_level.Meter)
        self.assertEqual(meter.measurer, resources / 'nam_level_measure_macos.py')
        self.assertEqual(meter.di, resources / 'di.wav')
        self.assertIsNone(self.launcher.level_options(True, resources)['level_files']['meter_factory'](None).di)

    def test_tonepreview_gets_them(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn('**level_options(floor is not None, ROOT)', text)


class TheBuild(unittest.TestCase):
    def setUp(self):
        self.build = load('build_45', SRC / 'build-macos.py')

    def test_both_measurers_are_shipped(self):
        shipped = self.build.local_imports(self.build.ENTRY_MODULES)
        for name in ('nam_level_measure.py', 'nam_level_measure_macos.py', 'nam_level.py', 'nam_level_flow.py',
                     'midi_macos.py'):
            self.assertIn(name, shipped)

    def test_the_app_says_why_it_records(self):
        self.assertIn('NSMicrophoneUsageDescription', self.build.INFO)
        self.assertIn('Floor', self.build.INFO['NSMicrophoneUsageDescription'])


if __name__ == '__main__':
    unittest.main()
