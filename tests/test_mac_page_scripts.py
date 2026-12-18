"""The Mac app ships every script its pages load (<script src>): a page whose script is missing stops at its first use
(the Workbench calls FloorSettings as it loads; without floor_settings.js it stayed on "Waiting for HX Edit"). Read from
the pages and build-macos.py; nothing is built."""
import importlib.util
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'


def mac_data_files():
    spec = importlib.util.spec_from_file_location('build_macos_under_test', ROOT / 'build-macos.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return set(module.DATA_FILES)


class PageScripts(unittest.TestCase):
    def test_each_shipped_page_has_its_scripts(self):
        shipped = mac_data_files()
        pages = sorted(name for name in shipped if name.endswith('.html'))
        self.assertIn('workbench.html', pages)
        for page in pages:
            for script in re.findall(r'<script\s+src="([^"]+)"', (ROOT / page).read_text(encoding='utf-8')):
                if '://' in script:
                    continue
                with self.subTest(page=page, script=script):
                    self.assertIn(script, shipped)


if __name__ == '__main__':
    unittest.main()
