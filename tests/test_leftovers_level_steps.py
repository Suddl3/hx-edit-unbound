"""A Levels scan of the player's own preset leaves no unsaved dot in the Workbench and no undo steps of its own for its
Undo (leftovers 2026-12-04, item 5): its undo positions before and after are marked (levelMark), and the page and Undo
treat them as a preview's own steps. No HX Edit, device or browser."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_focus_view import NODE, run_js  # noqa: E402
from test_nam_level import FakeHelix, LevelFlowTests  # noqa: E402

ROOT = Path(__file__).resolve().parents[1] / 'src'


class FlowMarks(LevelFlowTests):
    def test_the_own_preset_is_marked_before_and_after(self):
        helix = FakeHelix(snapshot=2)
        flow = self.flow(helix, [self.reading(-12.0), self.reading(-15.0)])
        self.run_job(flow, 'scan', [], 8)
        actions = [a for a, _ in helix.sent]
        marks = [d['phase'] for a, d in helix.sent if a == 'levelMark']
        self.assertEqual(marks, ['begin', 'end'])
        self.assertLess(actions.index('levelMark'), actions.index('levelBegin'))
        end = len(actions) - 1 - actions[::-1].index('levelMark')
        self.assertGreater(end, len(actions) - 1 - actions[::-1].index('levelRecall'))   # after the snapshot is back
        self.assertGreater(end, actions.index('levelRestore'))

    def test_a_refused_scan_marks_no_end(self):
        helix = FakeHelix()
        helix.own_b = True
        flow = self.flow(helix, [])
        self.run_job(flow, 'scan', [], 8)
        self.assertEqual([d['phase'] for a, d in helix.sent if a == 'levelMark'], ['begin'])


@unittest.skipUnless(NODE, 'Node.js is not installed')
class StepsTests(unittest.TestCase):
    def test_undo_steps_over_a_scans_eighteen_steps_as_one(self):
        found = run_js(['focus_view.js'], '[focusPreviewChain([{from: 3, to: 21, level: true}], 21, 33, true, false),'
                                          ' focusPreviewChain([{from: 3, to: 21}], 21, 33, true, false)]')
        self.assertEqual(found[0], {'count': 18, 'tainted': False, 'chain': 1})
        self.assertIsNone(found[1])

    def test_the_unsaved_mark_moves_past_them(self):
        found = run_js(['workbench_layout.js'], "workbenchPreviewMark({key: '3:31', at: 3}, '3:31', 21, {from: 3, to: 21, at: 1000}, 2000)")
        self.assertEqual(found, {'key': '3:31', 'at': 21})
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn('savedMark = workbenchPreviewMark(savedMark, after, state.undoAt, state.levelEnded, Date.now());', page)
        script = (ROOT / 'focus_view.js').read_text(encoding='utf-8')
        self.assertIn('state.levelEnded = toneView.levelEnded ? toneView.levelEnded() : null;', script)
        tone = (ROOT / 'tone_view.js').read_text(encoding='utf-8')
        self.assertIn("if (request.action === 'levelMark') {", tone)
        self.assertIn('levelEnded: () => levelEnd,', tone)


if __name__ == '__main__':
    unittest.main()
