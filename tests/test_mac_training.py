"""Mac phase 4, slice 4-3: the training tools and Hear on Apple Silicon. The Mac's pins (requirements-train-macos.txt),
the default output's name through CoreAudio (audio_macos.py), the helper scripts shipped inside the app at
nam_tools.FIT_COMMIT (build-macos.py), and the launcher turning Versions and Hear on. No network, pip or device."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))

import audio_macos  # noqa: E402
import nam_tools  # noqa: E402


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pins(path):
    found = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if line and not line.startswith(('#', '-')):
            name, version = line.split('==')
            found[name.lower().replace('_', '-')] = version
    return found


# (the slice 4-3 experiment: what Python 3.13 on macOS arm64 needs beyond the Windows pins)
MAC_EXTRA = {'setuptools': '84.2.1', 'audioop-lts': '0.2.2', 'standard-aifc': '3.13.0', 'standard-chunk': '3.13.0',
             'standard-sunau': '3.13.0'}


class ThePins(unittest.TestCase):
    def test_the_mac_pins_are_windows_pins_with_torch_from_pypi_and_the_five_python_313_needs(self):
        windows, mac = pins(ROOT / 'requirements-train.txt'), pins(ROOT / 'requirements-train-macos.txt')
        expected = dict(windows, torch=windows['torch'].replace('+cpu', ''), **MAC_EXTRA)
        self.assertEqual(mac, expected)

    def test_no_extra_index_on_the_mac(self):
        text = (ROOT / 'requirements-train-macos.txt').read_text(encoding='utf-8')
        self.assertNotIn('--extra-index-url', text)
        self.assertNotIn('+cpu', text.split('\n# Changing')[-1])

    def test_nam_tools_reads_the_mac_file_on_the_mac(self):
        self.assertEqual(nam_tools.requirements_file('darwin').name, 'requirements-train-macos.txt')


class FakeCoreAudio:
    def __init__(self, device=73, name='HELIX Audio', fail=None):
        self.device, self.name, self.fail, self.asked = device, name, fail, []

    def get(self, object_id, selector):
        self.asked.append((object_id, selector))
        if self.fail == selector:
            raise OSError('CoreAudio said no')
        if selector == audio_macos.DEFAULT_OUTPUT:
            return self.device
        return self.name


class TheDefaultOutput(unittest.TestCase):
    def test_the_default_output_device_then_its_name(self):
        audio = FakeCoreAudio()
        self.assertEqual(audio_macos.default_output(audio), 'HELIX Audio')
        self.assertEqual(audio.asked, [(audio_macos.SYSTEM_OBJECT, audio_macos.DEFAULT_OUTPUT),
                                       (73, audio_macos.NAME)])

    def test_no_device_or_a_refusal_is_none(self):
        self.assertIsNone(audio_macos.default_output(FakeCoreAudio(device=0)))
        self.assertIsNone(audio_macos.default_output(FakeCoreAudio(fail=audio_macos.NAME)))

    def test_the_selectors_are_coreaudios_four_character_codes(self):
        self.assertEqual(audio_macos.DEFAULT_OUTPUT, int.from_bytes(b'dOut', 'big'))
        self.assertEqual(audio_macos.NAME, int.from_bytes(b'lnam', 'big'))
        self.assertEqual(audio_macos.GLOBAL, int.from_bytes(b'glob', 'big'))

    @unittest.skipUnless(sys.platform == 'darwin', 'CoreAudio is macOS only')
    def test_this_macs_default_output_reads_as_a_name(self):
        # (read-only: the name of what afplay would play on)
        name = audio_macos.default_output()
        self.assertTrue(name is None or (isinstance(name, str) and name.strip()))


class TheBuild(unittest.TestCase):
    def setUp(self):
        self.build = load('build_macos_43', SRC / 'build-macos.py')

    def test_the_mac_pins_go_beside_nam_tools_in_the_app(self):
        self.assertIn('nam_tools.py', self.build.local_imports(self.build.ENTRY_MODULES))
        self.assertIn('requirements-train-macos.txt', self.build.ROOT_FILES)

    def test_the_helper_scripts_are_the_pinned_trees_tools(self):
        # (a stand-in helix-lt-nam: the tree at the pinned commit, a later commit not taken)
        with tempfile.TemporaryDirectory() as folder:
            checkout, out = Path(folder, 'checkout'), Path(folder, 'Resources', 'helix-lt-nam-fit')

            def git(*args):
                subprocess.run(['git', '-C', str(checkout), *args], check=True, capture_output=True)
            checkout.mkdir()
            git('init', '--quiet')
            (checkout / 'tools' / 'sharc').mkdir(parents=True)
            for name in ('nam_refine.py', 'nam_pedal.py', 'nam2ir.py', 'sharc/nam_pack.py'):
                (checkout / 'tools' / name).write_text('# pinned\n', encoding='utf-8')
            (checkout / 'README.md').write_text('not shipped\n', encoding='utf-8')
            git('add', '-A')
            git('-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '--quiet', '-m', 'pinned')
            pinned = subprocess.run(['git', '-C', str(checkout), 'rev-parse', 'HEAD'], capture_output=True,
                                    text=True, check=True).stdout.strip()
            (checkout / 'tools' / 'nam_refine.py').write_text('# later\n', encoding='utf-8')
            git('-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '--quiet', '-am', 'later')
            self.build.add_fit_tools(out, checkout, pinned)
            self.assertEqual((out / 'tools' / 'nam_refine.py').read_text(encoding='utf-8'), '# pinned\n')
            self.assertTrue((out / 'tools' / 'sharc' / 'nam_pack.py').is_file())
            self.assertFalse((out / 'README.md').exists())
            self.assertIn(pinned, (out / 'UPSTREAM.txt').read_text(encoding='ascii'))
            converter = Path(folder, 'Resources', 'helix-lt-nam', 'tools', 'nam2ir.py')
            self.assertTrue(nam_tools.scripts_ready(converter))

    def test_every_script_a_bundled_module_starts_by_path_is_bundled(self):
        # (Floor run s57: Hear failed, nam_ab.RENDERER = nam_ab_render.py was run by path, never imported, so
        # local_imports left it out of the app)
        import re
        bundled = set(self.build.local_imports(self.build.ENTRY_MODULES))
        started = set()
        for name in bundled:
            for script in re.findall(r"Path\(__file__\)\.with_name\('(\w+\.py)'\)", (SRC / name).read_text(encoding='utf-8')):
                if (SRC / script).is_file():
                    started.add(script)
        self.assertIn('nam_ab_render.py', started)
        self.assertEqual(sorted(started - bundled), [])

    def test_the_build_uses_nam_tools_own_pin(self):
        text = (SRC / 'build-macos.py').read_text(encoding='utf-8')
        self.assertIn('nam_tools.FIT_COMMIT', text)
        body = text[text.index('def package('):]
        self.assertIn("add_fit_tools(resources / 'helix-lt-nam-fit'", body)


@unittest.skipIf(os.name == 'nt', 'fcntl')
class TheLauncher(unittest.TestCase):
    def setUp(self):
        self.launcher = load('mac_launcher_43', SRC / 'start-hx-edit-nam-macos.py')

    def test_versions_and_hear_are_on_with_a_floor_host_unless_turned_off(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder).resolve()
            converter = Path(folder, 'helix-lt-nam', 'tools', 'nam2ir.py')
            reamp = Path(folder, 'helix-lt-nam-fit', 'tools', 'nam_v3_input.wav')
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop('HX_EDIT_NO_OPTIMIZE', None)
                self.assertEqual(self.launcher.training_options(True, converter), {'optimize': True, 'level_di': None})
                reamp.parent.mkdir(parents=True)
                reamp.write_bytes(b'RIFF')
                self.assertEqual(self.launcher.training_options(True, converter),
                                 {'optimize': True, 'level_di': reamp})
                self.assertEqual(self.launcher.training_options(False, converter),
                                 {'optimize': False, 'level_di': None})
                os.environ['HX_EDIT_NO_OPTIMIZE'] = '1'
                self.assertFalse(self.launcher.training_options(True, converter)['optimize'])
                os.environ.pop('HX_EDIT_NO_OPTIMIZE')

    def test_tonepreview_gets_them(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        run = text[text.index('def run_editor('):text.index('def last_firmware(')]
        self.assertIn('**training_options(floor is not None, CONVERTER)', run)


if __name__ == '__main__':
    unittest.main()
