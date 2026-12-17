"""DSP shares are shown as the Floor's meter shows them, never as the firmware's units.

A DSP is 7,500 cost units on the Floor's meter (75 load units: a block's load is its firmware cost / 100), so a block's
share is cost / 75: NAM A2 Lite 3600 -> 48%, NAM Lite 16 2800 -> 37%, NAM Lite 14 2575 -> 34%, NAM Pedal 750 -> 10%, the
NAM A2 Full's 100 about 1% and its engine's 7500 all of a DSP (on the Floor: A2 Lite + Full read 49% of path 1, the
engine 100% of path 2). The costs come from the Floor's 0x4f answer. No editor."""
import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_firmware  # noqa: E402
import nam_modes  # noqa: E402
import workbench  # noqa: E402
from test_focus_view import run_js_source  # noqa: E402
from test_workbench import NODE  # noqa: E402


def text(name):
    return (ROOT / name).read_text(encoding='utf-8')


def piece(whole, start, end):
    at = whole.index(start)
    return whole[at:whole.index(end, at + len(start)) + len(end)]


class ShareTests(unittest.TestCase):

    def test_units_of_75_as_the_share_the_picker_shows(self):
        self.assertEqual([floor_firmware.share(u) for u in (32.5, 36.0, 7.5, 32.5 * 29 / 36, 28.0, 25.75, 75.0)], [43, 48, 10, 35, 37, 34, 100])

    def test_the_firmware_notice_uses_it(self):
        fw = lambda cost, pedal: floor_firmware.FloorFirmware(nam_cost=cost, pedal=pedal, source='remembered')
        self.assertIn('(NAM blocks at 43% of a DSP, NAM Pedal at 10%)', workbench.firmware_notice(fw(3250, True)))
        self.assertIn('(NAM blocks at 48% of a DSP, no NAM Pedal)', workbench.firmware_notice(fw(3600, False)))
        self.assertIn('floor_firmware.share(firmware.nam_load)', text('workbench.py'))

    def test_the_import_dialogs_modes(self):
        details = {key: detail for key, _, _, _, detail in nam_modes.MODES}
        self.assertIn('NAM A2 Lite block, about 48% of a DSP.', details['original'])
        self.assertIn('NAM Pedal block, about 10% of a DSP.', details['pedal'])
        self.assertIn('NAM Lite 16 block, about 37%.', details['16-quick'])
        self.assertIn('NAM Lite 14 block, about 34%.', details['14-standard'])
        self.assertNotIn('36% of a DSP', ' '.join(details.values()))
        self.assertNotIn('7.5% of a DSP', ' '.join(details.values()))


@unittest.skipUnless(NODE, 'node is not installed')
class PageShareTests(unittest.TestCase):

    def workbench_versions(self, nam_load, pedal_load, lite16=False, lite14=False):
        """The Workbench library panel's version lines (libVersions meta) and the "Make a lighter version" texts.
        lite16: the Floor's firmware has the NAM Lite 16 block (at 28)."""
        page = text('workbench.html')
        source = (piece(page, 'const unitShare = units =>', ';\n') + piece(page, 'const share1 = units =>', ';')
                  + f'\nconst namLoad = {nam_load}, pedalLoad = {pedal_load}, pedalBlock = true, pedalSuits = true;\n'
                  + f'const fs = {{lite16_block: {str(lite16).lower()}, lite14_block: {str(lite14).lower()}}};\n'
                  + piece(page, '  const lite16Load = Number.isFinite(fs.lite16_load)', ';\n')
                  + piece(page, '  const lite14Load = Number.isFinite(fs.lite14_load)', ';\n')
                  + piece(page, "  const meta = key => key === 'light14'", ';\n')
                  + piece(page, "  const pedalSuits = row.gear === 'pedal', full =", ';\n').replace('const pedalSuits = row.gear === \'pedal\', ', 'const ')
                  + "const option = (key, title, words) => words, lite16Name = 'Light', lite14Name = 'Lighter';\n")
        pedal = re.search(r"option\('pedal', .*?, pedalSuits\)", page).group(0)
        light = re.search(r"option\('light16', .*?, true\)", page).group(0)
        return run_js_source(source, f'[meta("original"), meta("pedal"), meta("light16"), {pedal}, {light}, meta("light14")]')

    def test_the_workbench_library_panel_on_3250_and_3600(self):
        original, pedal, light, pedal_text, light_text, _ = self.workbench_versions(32.5, 7.5)
        # (no NAM Lite 16 block: its figure after a firmware update is the Floor's own Lite 16 block's, 2800 -> 37%)
        self.assertEqual((original, pedal, light), ('43% of a DSP', '10% of a DSP', '~37% after a firmware update'))
        self.assertIn('About 30 seconds. 10% of a DSP instead of 43%.', pedal_text)
        self.assertIn('then about 37% of a DSP instead of 43%.', light_text)
        original, pedal, light, pedal_text, light_text, _ = self.workbench_versions(36, 7.5)
        self.assertEqual((original, pedal, light), ('48% of a DSP', '10% of a DSP', '~37% after a firmware update'))
        self.assertIn('10% of a DSP instead of 48%.', pedal_text)
        self.assertIn('then about 37% of a DSP instead of 48%.', light_text)
        # with the NAM Lite 16 block: its own declared figure, not the estimate
        original, pedal, light, pedal_text, light_text, lighter = self.workbench_versions(32.5, 7.5, lite16=True)
        self.assertEqual((original, light), ('43% of a DSP', '37% of a DSP'))
        self.assertIn('37% of a DSP instead of 43%. Plays in the NAM Lite 16 block on your Floor.', light_text)
        self.assertNotIn('firmware update', light_text)
        self.assertEqual(lighter, '~34% after a firmware update')        # (no NAM Lite 14 block: the Floor's own 2575)
        # with the NAM Lite 14 block too: its declared 2575 -> 25.75 units -> 34%
        self.assertEqual(self.workbench_versions(32.5, 7.5, lite16=True, lite14=True)[5], '34% of a DSP')

    def library_card(self, nam_load, pedal_load, lite16=False, lite14=False, keys=('original', 'pedal', 'light16')):
        card = text('library_card.html')
        source = (piece(card, 'let namLoad = 36, pedalLoad = 7.5, lite16Load = 28, lite14Load = 25.75;', '\n')
                  + f'let lite16Block = {str(lite16).lower()}, lite14Block = {str(lite14).lower()};\n'
                  + piece(card, 'const unitShare = units =>', ';\n') + piece(card, 'const share = units =>', ';\n')
                  + piece(card, 'function versionMeta(key) {', '\n  }\n') + f'namLoad = {nam_load}; pedalLoad = {pedal_load};\n')
        return run_js_source(source, '[' + ', '.join(f'versionMeta("{key}")' for key in keys) + ']')

    def test_the_library_window_on_3250_and_3600(self):
        self.assertEqual(self.library_card(32.5, 7.5), ['43% DSP', '10% DSP', '~37% DSP after a firmware update'])
        self.assertEqual(self.library_card(36, 7.5), ['48% DSP', '10% DSP', '~37% DSP after a firmware update'])
        self.assertEqual(self.library_card(32.5, 7.5, lite16=True), ['43% DSP', '10% DSP', '37% DSP'])
        self.assertEqual(self.library_card(32.5, 7.5, lite16=True, keys=('light14',)), ['~34% DSP after a firmware update'])
        self.assertEqual(self.library_card(32.5, 7.5, lite16=True, lite14=True, keys=('light16', 'light14')), ['37% DSP', '34% DSP'])
        card = text('library_card.html')
        self.assertIn("then about ' + unitShare(lite16Load) + '% of a DSP instead of ' + full + '.'", card)
        for page in (card, text('workbench.html')):
            self.assertNotIn('27.7 / 36', page)
            self.assertNotIn('29 / 36', page)
        self.assertNotIn('Math.round(namLoad * 29 / 36)', card)
        self.assertNotIn('Math.round(namLoad * 29 / 36)', text('workbench.html'))


if __name__ == '__main__':
    unittest.main()
