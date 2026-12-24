"""Where the Lite store finds helix-lt-nam's tools/nam2ir.py when no launcher set CONVERTER: the Mac app keeps
helix-lt-nam in its Resources beside the modules, Windows a folder up. Before, the Mac's was never found, so "Put on
Floor" for a Lite capture said the converter was missing although the app carries it."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import floor_lite_store  # noqa: E402


def make(base, *parts):
    path = Path(base, *parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('')
    return path


class ConverterPath(unittest.TestCase):
    def found(self, module_file):
        with mock.patch.object(floor_lite_store, 'CONVERTER', None), \
                mock.patch.object(floor_lite_store, '__file__', str(module_file)):
            return floor_lite_store.converter_path()

    def test_the_mac_apps_resources_converter_is_found(self):
        with TemporaryDirectory() as tmp:
            resources = Path(tmp, 'HX Edit NAM.app', 'Contents', 'Resources')
            module = make(resources, 'floor_lite_store.py')
            converter = make(resources, 'helix-lt-nam', 'tools', 'nam2ir.py')
            self.assertEqual(self.found(module), converter.resolve())

    def test_the_windows_layout_a_folder_up_is_still_found(self):
        with TemporaryDirectory() as tmp:
            module = make(tmp, 'src', 'floor_lite_store.py')
            converter = make(tmp, 'helix-lt-nam', 'tools', 'nam2ir.py')
            self.assertEqual(self.found(module), converter.resolve())

    def test_the_launchers_converter_wins(self):
        with mock.patch.object(floor_lite_store, 'CONVERTER', '/somewhere/nam2ir.py'):
            self.assertEqual(floor_lite_store.converter_path(), Path('/somewhere/nam2ir.py'))


if __name__ == '__main__':
    unittest.main()
