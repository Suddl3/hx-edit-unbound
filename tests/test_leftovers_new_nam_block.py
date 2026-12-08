"""A capture dropped from HX Edit's block picker onto an empty place: the NAM block and its capture as one step, so it
never plays HX Edit's default capture first (leftovers 2026-12-04, item 4). This code runs only inside HX Edit, so the
checks are on its text; target_binding.addCapture itself is covered by test_workbench (one undo step)."""
from pathlib import Path
import re
import unittest

TONE = (Path(__file__).resolve().parents[1] / 'src' / 'tone_view.js').read_text(encoding='utf-8')


class DropTests(unittest.TestCase):
    def drop(self):
        start = TONE.index("      const room = namRoomOn(dsp, seen ? seen.model : null);")
        return TONE[start:TONE.index('    runNamFollow = function () {', start)]

    def test_an_empty_place_gets_the_block_with_its_capture_at_once(self):
        body = self.drop()
        self.assertIn("made = targetBinding.addCapture(editor, dsp, row, col, PICKER_CAPTURE_ENGINE, slot);", body)
        self.assertIn("const PICKER_CAPTURE_ENGINE = 'HD2_AmpNAMLite';", TONE)
        self.assertNotIn("targetBinding.addModel(editor, dsp, row, col, 'HD2_AmpNAMLite');", body)
        # (found at once: the follow-up only selects and locks it; not found: the follow-up sets the slot, as before)
        self.assertIn('if (target && !made) targetBinding.setIndex(editor, dsp, target, slot);', body)
        self.assertIn('indexSet: !!target', body)

    def test_the_pickers_own_path_says_what_played_first(self):
        self.assertIn("until: Date.now() + 3000, at: Date.now()};", TONE)
        self.assertTrue(re.search(r"stage: accepted \? 'capture-set' : 'capture-refused', slot: pending.slot,\s+first, waited\}", TONE))


if __name__ == '__main__':
    unittest.main()
