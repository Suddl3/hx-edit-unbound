"""The NAM A2 Full's rules in the driver every view uses (focus_view.FocusView): the engine on path 2 is not changed, moved
or removed while a Full is on path 1; a block becomes a NAM A2 Full only on path 1, with path 2 empty and no other Full;
nothing goes on path 2 while a Full is on path 1. Focus Mode, the Workbench and Classic+ (a layout of the Workbench page)
ask through the same checks. Builds without the Full are unchanged."""
from pathlib import Path
import queue
import sys
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import focus_view  # noqa: E402
from test_chain_add_failures import ENDS, ENGINE, FULL, LITE, block  # noqa: E402

DELAY = 'HD2_DelayTest'


class FullGuardTests(unittest.TestCase):

    def setUp(self):
        self.addCleanup(focus_view.set_store_captures, False)
        # store number 5: a Full; 3: a Lite original
        focus_view.set_store_captures(True, [SimpleNamespace(idx=5, kind=1, layers=0, state='ok'),
                                             SimpleNamespace(idx=3, kind=2, layers=0, state='ok')])

    def view(self, blocks=(), models=(FULL, ENGINE, LITE)):
        view = focus_view.FocusView.__new__(focus_view.FocusView)
        view.queue = queue.Queue()
        view.state = {'blocks': ENDS + list(blocks), 'irs': []}
        lists = [{'name': 'Delay', 'folders': [{'name': 'All', 'models': [DELAY]}]}]
        if FULL in models:
            lists.append({'name': 'NAM Full', 'folders': [{'name': 'All', 'models': [FULL]}]})
        catalog = {'models': {m: {'params': []} for m in (*models, DELAY)}, 'lists': lists}
        view.catalog = lambda: catalog
        return view

    @staticmethod
    def notices(view):
        found = []
        while not view.queue.empty():
            kind, text = view.queue.get()
            if kind == 'notice':
                found.append(text)
        return found

    def refused(self, view, method, value, words):
        self.assertIsNone(getattr(view, method)(value), (method, value))
        self.assertEqual(self.notices(view), [words], (method, value))

    def allowed(self, view, method, value):
        command = getattr(view, method)(value)
        self.assertIsNotNone(command, (method, value))
        self.assertEqual(self.notices(view), [], (method, value))
        return command

    # ---- the engine ----------------------------------------------------------------------------------------------
    def test_the_engine_is_not_changed_to_another_model(self):
        for blocks, words in (([block(0, 0, FULL), block(1, 0, ENGINE)], focus_view.FULL_ENGINE_SAYS),
                              ([block(1, 0, ENGINE)], focus_view.FULL_ENGINE_LEFT_SAYS)):      # with its Full, or left over
            view = self.view(blocks)
            self.refused(view, 'checked_model', {'dsp': 1, 'id': 'block4', 'symbol': DELAY}, words)

    def test_a_leftover_engine_points_at_its_remove_button(self):
        self.assertEqual(focus_view.FULL_ENGINE_LEFT_SAYS,
                         'This is the NAM Full engine. Use \u201cRemove the unused engine\u201d to remove it.')
        self.refused(self.view([block(1, 0, ENGINE)]), 'checked_capture', {'dsp': 1, 'id': 'block4', 'slot': 3},
                     focus_view.FULL_ENGINE_LEFT_SAYS)

    def test_the_engine_takes_no_capture(self):
        for engine in (None, LITE):
            view = self.view([block(1, 0, ENGINE)])
            value = {'dsp': 1, 'id': 'block4', 'slot': 3, **({'engine': engine} if engine else {})}
            self.refused(view, 'checked_capture', value, focus_view.FULL_ENGINE_LEFT_SAYS)

    def test_the_engine_is_not_moved(self):
        view = self.view([block(0, 0, FULL), block(1, 0, ENGINE)])
        self.refused(view, 'checked_move', {'dsp': 1, 'id': 'block4', 'lane': 0, 'place': 3}, focus_view.FULL_ENGINE_SAYS)
        view = self.view([block(1, 0, ENGINE)])
        self.refused(view, 'checked_move', {'dsp': 1, 'id': 'block4', 'to': 0, 'lane': 0, 'place': 3},
                     focus_view.FULL_ENGINE_LEFT_SAYS)

    def test_the_engine_is_removed_only_when_no_full_is_on_path_1(self):
        view = self.view([block(0, 0, FULL), block(1, 0, ENGINE)])
        self.refused(view, 'checked_remove', {'dsp': 1, 'id': 'block4'}, focus_view.FULL_ENGINE_SAYS)
        view = self.view([block(1, 0, ENGINE)])                         # "Remove the unused engine"
        self.assertEqual(self.allowed(view, 'checked_remove', {'dsp': 1, 'id': 'block4'}),
                         {'action': 'remove', 'dsp': 1, 'id': 'block4'})

    # ---- path 2 while a Full is on path 1 ------------------------------------------------------------------------
    def test_nothing_on_path_2_changes_while_a_full_is_on_path_1(self):
        blocks = [block(0, 0, FULL), block(1, 1, DELAY)]
        self.refused(self.view(blocks), 'checked_model', {'dsp': 1, 'id': 'block5', 'symbol': FULL},
                     focus_view.FULL_LOCK_SAYS)
        self.refused(self.view(blocks), 'checked_capture', {'dsp': 1, 'id': 'block5', 'slot': 3, 'engine': LITE},
                     focus_view.FULL_LOCK_SAYS)
        self.refused(self.view([block(0, 0, FULL), block(0, 1, DELAY)]), 'checked_move',
                     {'dsp': 0, 'id': 'block1', 'to': 1, 'lane': 0, 'place': 3}, focus_view.FULL_LOCK_SAYS)

    # ---- a block becomes a NAM A2 Full ----------------------------------------------------------------------------
    def test_a_swap_into_the_full_is_refused_off_path_1_or_beside_another(self):
        cases = (([block(1, 0, DELAY)], 1, 'block4'),                                   # on path 2
                 ([block(0, 0, FULL), block(0, 1, DELAY)], 0, 'block1'),                # a second Full
                 ([block(0, 0, DELAY), block(1, 0, DELAY)], 0, 'block0'))               # path 2 not empty
        for blocks, dsp, bid in cases:
            view = self.view(blocks)
            words = focus_view.FULL_LOCK_SAYS if dsp == 1 and any(b['model'] == FULL for b in blocks) else focus_view.FULL_PLACE_SAYS
            self.refused(view, 'checked_model', {'dsp': dsp, 'id': bid, 'symbol': FULL}, words)

    def test_a_swap_into_the_full_on_path_1_with_path_2_empty_is_kept(self):
        for blocks in ([block(0, 0, DELAY)], [block(0, 0, DELAY), block(1, 0, ENGINE)]):
            view = self.view(blocks)
            self.assertEqual(self.allowed(view, 'checked_model', {'dsp': 0, 'id': 'block0', 'symbol': FULL}),
                             {'action': 'model', 'dsp': 0, 'id': 'block0', 'symbol': FULL})

    def test_a_full_capture_on_a_block_follows_the_same_rules(self):
        value = {'slot': 5, 'engine': FULL}
        self.refused(self.view([block(1, 0, DELAY)]), 'checked_capture', {'dsp': 1, 'id': 'block4', **value},
                     focus_view.FULL_PLACE_SAYS)
        self.refused(self.view([block(0, 0, FULL), block(0, 1, DELAY)]), 'checked_capture',
                     {'dsp': 0, 'id': 'block1', **value}, focus_view.FULL_PLACE_SAYS)
        self.allowed(self.view([block(0, 0, DELAY)]), 'checked_capture', {'dsp': 0, 'id': 'block0', **value})
        # the Full on path 1 takes another Full capture
        self.allowed(self.view([block(0, 0, FULL), block(1, 0, ENGINE)]), 'checked_capture',
                     {'dsp': 0, 'id': 'block0', **value})
        # (E6) never beside a NAM Pedal: the Floor refuses it
        self.refused(self.view([block(0, 0, DELAY), block(0, 1, 'HD2_AmpNAMPedal')]), 'checked_capture',
                     {'dsp': 0, 'id': 'block0', **value}, focus_view.FULL_PEDAL_SAYS)
        # (the Floor's own rules, as feat/version-switch has them) a NAM Pedal itself never becomes one; one Lite beside it
        self.refused(self.view([block(0, 0, 'HD2_AmpNAMPedal')]), 'checked_capture',
                     {'dsp': 0, 'id': 'block0', **value}, focus_view.FULL_OWN_PEDAL_SAYS)
        lite = 'HD2_AmpNAMLite'
        self.refused(self.view([block(0, 0, lite), block(0, 1, lite), block(0, 2, lite)]), 'checked_capture',
                     {'dsp': 0, 'id': 'block0', **value}, focus_view.FULL_LITES_SAYS)
        self.allowed(self.view([block(0, 0, lite), block(0, 1, lite)]), 'checked_capture', {'dsp': 0, 'id': 'block0', **value})

    def test_the_plus_picker_adds_a_full_only_where_it_fits(self):
        cell = {'lane': 0, 'place': 3}
        self.refused(self.view([]), 'checked_add', {'dsp': 1, **cell, 'symbol': FULL}, focus_view.FULL_PLACE_SAYS)
        self.refused(self.view([block(1, 0, DELAY)]), 'checked_add', {'dsp': 0, **cell, 'symbol': FULL},
                     focus_view.FULL_PLACE_SAYS)
        self.refused(self.view([block(0, 0, FULL)]), 'checked_add', {'dsp': 0, **cell, 'symbol': FULL},
                     focus_view.FULL_PLACE_SAYS)
        self.assertEqual(self.allowed(self.view([block(0, 0, DELAY)]), 'checked_add', {'dsp': 0, **cell, 'symbol': FULL}),
                         {'action': 'add', 'dsp': 0, 'lane': 0, 'place': 3, 'symbol': FULL})

    def test_a_full_capture_added_follows_the_same_rules(self):
        cell = {'lane': 0, 'place': 3}
        for value in ({'slot': 5, 'engine': FULL}, {'slot': 5, 'symbol': FULL}):
            self.refused(self.view([]), 'checked_add', {'dsp': 1, **cell, **value}, focus_view.FULL_PLACE_SAYS)
            self.refused(self.view([block(0, 0, FULL)]), 'checked_add', {'dsp': 0, **cell, **value},
                         focus_view.FULL_PLACE_SAYS)
            self.allowed(self.view([]), 'checked_add', {'dsp': 0, **cell, **value})

    # ---- path 1 beside a Full -------------------------------------------------------------------------------------
    def test_path_1_edits_beside_a_full_pass(self):
        blocks = [block(0, 0, FULL), block(0, 1, DELAY), block(0, 2, LITE), block(1, 0, ENGINE)]
        cases = (('checked_model', {'dsp': 0, 'id': 'block2', 'symbol': DELAY}),                # swap another block
                 ('checked_model', {'dsp': 0, 'id': 'block0', 'symbol': DELAY}),                # the Full itself away
                 ('checked_capture', {'dsp': 0, 'id': 'block2', 'slot': 3, 'engine': LITE}),
                 ('checked_move', {'dsp': 0, 'id': 'block1', 'lane': 1, 'place': 5}),
                 ('checked_move', {'dsp': 0, 'id': 'block0', 'lane': 0, 'place': 6}),           # the Full on path 1
                 ('checked_add', {'dsp': 0, 'lane': 0, 'place': 4, 'symbol': DELAY}),
                 ('checked_add', {'dsp': 0, 'lane': 1, 'place': 4, 'slot': 3, 'engine': LITE}),
                 ('checked_remove', {'dsp': 0, 'id': 'block1'}),
                 ('checked_remove', {'dsp': 0, 'id': 'block0'}))                                # the Full itself
        for method, value in cases:
            self.allowed(self.view(blocks), method, value)

    # ---- builds without the Full ---------------------------------------------------------------------------------
    def test_builds_without_the_full_are_unchanged(self):
        for setup in ((True, [SimpleNamespace(idx=3, kind=2, layers=0, state='ok')]), (False, None)):
            focus_view.set_store_captures(*setup)
            for models in ((LITE,), (LITE, ENGINE)):
                blocks = [block(0, 0, DELAY), block(1, 0, ENGINE), block(1, 1, DELAY)]
                view = self.view(blocks, models)
                self.allowed(view, 'checked_model', {'dsp': 1, 'id': 'block4', 'symbol': DELAY})
                self.allowed(view, 'checked_remove', {'dsp': 1, 'id': 'block4'})
                self.allowed(view, 'checked_move', {'dsp': 1, 'id': 'block4', 'lane': 0, 'place': 3})
                self.allowed(view, 'checked_move', {'dsp': 0, 'id': 'block0', 'to': 1, 'lane': 0, 'place': 3})
                self.allowed(view, 'checked_add', {'dsp': 1, 'lane': 0, 'place': 3, 'symbol': DELAY})


if __name__ == '__main__':
    unittest.main()
