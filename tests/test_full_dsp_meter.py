"""The DSP meters with a NAM A2 Full on path 1 (Workbench, Classic+, Rig on stage and Focus Mode all draw the host's 'dsp'
message). The Floor inserts the Full's engine on path 2 itself and HX Edit's DSP figure for path 2 stays 0 until it reads
the chain again (trace 2026-12-13 18:28:48: Full added on path 1, the meter read [1.0, 0.0] while the Floor's own meter
showed path 2 at 100%). While a Full is on path 1 the pages show path 2 as all used, the engine's; builds without the Full
and every other reading are passed on as they are."""
from pathlib import Path
import queue
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import focus_view  # noqa: E402
from test_chain_add_failures import ENDS, ENGINE, FULL, LITE, block  # noqa: E402


def view_of(blocks=(), models=(FULL, ENGINE, LITE)):
    view = focus_view.FocusView.__new__(focus_view.FocusView)
    view.queue = queue.Queue()
    view.state = {'blocks': ENDS + list(blocks), 'irs': []}
    catalog = {'models': {m: {'params': []} for m in models}, 'lists': []}
    view.catalog = lambda: catalog
    view.page_ready = True
    view.written = []
    view._write = lambda prefix, value: view.written.append(value) or True
    return view


def meter(used, budget=75):
    return {'load': used + 15, 'used': used, 'budget': budget, 'level': 'green'}


class FullDspMeterTests(unittest.TestCase):

    def test_path_2_reads_all_used_while_a_full_is_on_path_1(self):
        view = view_of([block(0, 0, FULL)])
        view.dsp = [meter(1.0), meter(0.0)]
        shown = view.shown_dsp()
        self.assertEqual(shown[0], meter(1.0))                 # path 1: the Full's own 1%, as read
        self.assertEqual(shown[1]['used'], 75)
        self.assertEqual(shown[1]['budget'], 75)
        self.assertEqual(shown[1]['level'], 'red')
        self.assertEqual(view.dsp[1], meter(0.0))              # (the reading itself is kept for the measuring)

    def test_the_page_gets_the_shown_figures(self):
        view = view_of([block(0, 0, FULL)])
        view.dsp = [meter(1.0), meter(0.0)]
        view._show_dsp()
        self.assertEqual(view.written[-1]['dsp'][1]['used'], 75)

    def test_a_state_that_adds_the_full_sends_the_meter_again(self):
        view = view_of()
        view.dsp = [meter(0.0), meter(0.0)]
        view._show_dsp()
        view.state = {'blocks': ENDS + [block(0, 0, FULL)], 'irs': []}
        view._show_state = lambda: None
        view.with_pictures = lambda value: value
        view._handle('state', view.state)
        self.assertEqual(view.written[-1], {'type': 'dsp', 'dsp': [meter(0.0), {**meter(0.0), 'used': 75, 'load': 90, 'level': 'red', 'engine': True}]})

    def test_path_2_read_as_used_is_kept(self):
        view = view_of([block(0, 0, FULL), block(1, 0, ENGINE)])
        view.dsp = [meter(1.0), meter(75.0)]
        self.assertEqual(view.shown_dsp(), [meter(1.0), meter(75.0)])

    def test_no_full_on_path_1_is_unchanged(self):
        view = view_of([block(0, 0, LITE)])
        view.dsp = [meter(36.0), meter(0.0)]
        self.assertEqual(view.shown_dsp(), [meter(36.0), meter(0.0)])

    def test_a_build_without_the_full_is_unchanged(self):
        view = view_of([block(0, 0, FULL)], models=(LITE,))
        view.dsp = [meter(1.0), meter(0.0)]
        self.assertEqual(view.shown_dsp(), [meter(1.0), meter(0.0)])

    def test_no_reading_stays_none(self):
        view = view_of([block(0, 0, FULL)])
        view.dsp = [meter(1.0), None]
        self.assertEqual(view.shown_dsp(), [meter(1.0), None])


if __name__ == '__main__':
    unittest.main()
