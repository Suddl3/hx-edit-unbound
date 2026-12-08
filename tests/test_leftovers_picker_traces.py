"""Trace lines for three block-picker faults whose cause needs a live run (leftovers 2026-12-04, items 1-3): a drop
between two blocks that is slow, Ctrl+Z that does nothing while the picker's list has the focus, a stray outline on a
row. The code runs only inside HX Edit, so the checks are on its text."""
from pathlib import Path
import unittest

TONE = (Path(__file__).resolve().parents[1] / 'src' / 'tone_view.js').read_text(encoding='utf-8')


class TraceTests(unittest.TestCase):
    def test_1_the_drop_says_how_long_hx_edits_own_drop_took(self):
        end = TONE[TONE.index('  function endChainDrag(dropIt) {'):TONE.index('  let dropRefused = false;')]
        self.assertIn('const dropAt = Date.now();', end)
        self.assertIn('const took = Date.now() - dropAt;', end)
        self.assertIn("stage: 'dropped', slot: drag.slot, effect, ms: Date.now(), took, paste,", end)

    def test_1_paste_is_the_drop_delegates_mode_not_the_drag_key(self):
        # (review 2026-12-06: drag.info + 4 is the key passed to find; the mode is the drop delegate's +0x48)
        end = TONE[TONE.index('  function endChainDrag(dropIt) {'):TONE.index('  let dropRefused = false;')]
        self.assertNotIn('paste = drag.info.add(4)', end)
        self.assertLess(end.index('dropMode = null;'), end.index('native.drop(drag.window'))
        self.assertLess(end.index('native.drop(drag.window'), end.index('const paste = dropMode;'))
        start = TONE.index('Interceptor.attach(base.add(0x412560), {')
        hook = TONE[start:TONE.index('if (entry.isNull()) return;', start)]
        self.assertIn('dropMode = D.add(0x48).readS32();', hook)

    def test_1_the_drop_says_how_many_undo_steps_it_made(self):
        # HX Edit's undo position (editor+0x294) before the drop hook and after it: one drop should be one step.
        start = TONE.index('Interceptor.attach(base.add(0x412560), {')
        hook = TONE[start:TONE.index('    });', TONE.index('      onLeave() {', start))]
        self.assertIn('this.undoFrom = this.undoEditor.add(0x294).readS32();', hook)
        self.assertIn("stage: 'undo-steps', from: this.undoFrom, to, took: Date.now() - this.undoMs", hook)

    def test_2_ctrl_z_in_the_picker_says_whether_hx_edit_undid(self):
        self.assertIn('let undoKey = null, undoKeyReports = 20;', TONE)
        self.assertIn("if ((key === 0x5a || key === 0x59) && (chainDragApi.keyState(0x11) & 0x8000) !== 0) {", TONE)
        self.assertIn("stage: 'undo-key', key: seen.key, focused: seen.focused,", TONE)
        self.assertIn('before: seen.before, after, changed: after !== seen.before});', TONE)

    def test_3_the_focus_given_back_names_its_row(self):
        hold = TONE[TONE.index('  function holdFocus() {'):TONE.index('  let focusBackReports = 20;')]
        self.assertIn('giveFocus(list, 1, 1);', hold)
        self.assertIn("stage: 'focus-back', grid: !!keep.grid, row, ms: Date.now()", hold)


if __name__ == '__main__':
    unittest.main()
