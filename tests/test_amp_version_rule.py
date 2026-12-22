"""The Floor's version rule in HX Edit (amp_version_rule.py, and the page's amp_rule.js run on the same cases): which amps a
block may be given, whether a version change goes, the Floor's own words when it does not, the blocking snapshots, and
the one action that puts the edited snapshot's amp on them. The Floor's cases are hx-unbound-floor
feat/version-knob-two-knobs test_version_knob_notice.py's. No HX Edit, no Floor."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))

import amp_version_rule as rule  # noqa: E402

NODE = shutil.which('node')
# {number: versions}: 9 has all three Lites, 10 too, 11 A2 Lite only, 12 A2 Lite and Lite 16, 50 nothing
TABLE = {9: frozenset({'original', 'light16', 'light14'}), 10: frozenset({'original', 'light16', 'light14'}),
         11: frozenset({'original'}), 12: frozenset({'original', 'light16'})}

# (name, variant, facts, ok, text, blocking, controllers)
CASES = [
    ('one snapshot', 'light16', dict(amps=[9, 10, 11, 9, 9, 9, 9, 12], playing=0, live=9), False,
     'Snapshot 3 has no Lite 16', [2], []),
    ('a run', 'light16', dict(amps=[9, 9, 11, 11, 11, 11, 11, 11], playing=0, live=9), False,
     'Snapshots 3-8 have no Lite 16', [2, 3, 4, 5, 6, 7], []),
    ('lists and runs', 'light16', dict(amps=[11, 9, 11, 9, 11, 11, 11, 9], playing=1, live=9), False,
     'Snapshots 1, 3, 5-7 have no Lite 16', [0, 2, 4, 5, 6], []),
    ('a pair is two', 'light16', dict(amps=[11, 11, 9, 9, 9, 9, 9, 9], playing=2, live=9), False,
     'Snapshots 1, 2 have no Lite 16', [0, 1], []),
    ('the longest', 'light16', dict(amps=[11, 11, 9, 11, 11, 9, 11, 11], playing=2, live=9), False,
     'Snapshots 1, 2, 4, 5, 7, 8 have no Lite 16', [0, 1, 3, 4, 6, 7], []),
    ('every amp has it', 'light14', dict(amps=[9, 9, 10, 10, 9, 9, 9, 9], playing=0, live=9), True, '', [], []),
    ('all eight count, unused ones too', 'light16', dict(amps=[9, 9, 9, 9, 9, 9, 9, 11], playing=0, live=9), False,
     'Snapshot 8 has no Lite 16', [7], []),
    ('empty numbers never block', 'light16', dict(amps=[9, 50, 12, 60, 9, 9, 9, 9], playing=0, live=9), True, '', [], []),
    ('playing an empty one', 'light16', dict(amps=[50, 9, 11, 9, 9, 9, 9, 9], playing=0, live=50), False,
     'Snapshot 3 has no Lite 16', [2], []),
    ('the playing one with Recall: its live amp only', 'light16',
     dict(amps=[9, 9, 11, 9, 9, 9, 9, 9], playing=2, live=9, snapshot_edits='Recall'), True, '', [], []),
    ('the playing one with Discard: its saved amp too', 'light16',
     dict(amps=[9, 9, 11, 9, 9, 9, 9, 9], playing=2, live=9, snapshot_edits='Discard'), False,
     'Snapshot 3 has no Lite 16', [2], []),
    ('Snapshot Edits not read: judged as Discard', 'light16',
     dict(amps=[9, 9, 11, 9, 9, 9, 9, 9], playing=2, live=9, snapshot_edits=None), False,
     'Snapshot 3 has no Lite 16', [2], []),
    ('the playing one lacking it live', 'light16',
     dict(amps=[9, 9, 9, 9, 9, 9, 9, 9], playing=2, live=11, snapshot_edits='Recall'), False,
     'Snapshot 3 has no Lite 16', [2], []),
    ('EXP 1 max', 'light14', dict(per_snapshot=False, live=9, controllers=[{'controller': 1, 'min': 12, 'max': 12}]),
     False, 'EXP 1 amp has no Lite 14', [], ['EXP 1']),
    ('EXP 2 min', 'light16', dict(per_snapshot=False, live=9, controllers=[{'controller': 2, 'min': 11, 'max': 10}]),
     False, 'EXP 2 amp has no Lite 16', [], ['EXP 2']),
    ('a footswitch', 'light16', dict(per_snapshot=False, live=9, controllers=[{'controller': 17, 'min': 10, 'max': 11}]),
     False, 'Footswitch amp has no Lite 16', [], ['Footswitch']),
    ('EXP 1 named first', 'light16', dict(per_snapshot=False, live=9, controllers=[
        {'controller': 8, 'min': 11, 'max': 11}, {'controller': 2, 'min': 11, 'max': 9}, {'controller': 1, 'min': 9, 'max': 11}]),
     False, 'EXP 1 amp has no Lite 16', [], ['EXP 1', 'EXP 2', 'Footswitch']),
    ('snapshots before controllers', 'light16', dict(amps=[9, 9, 11, 9, 9, 9, 9, 9], playing=0, live=9,
                                                     controllers=[{'controller': 1, 'min': 11, 'max': 11}]),
     False, 'Snapshot 3 has no Lite 16', [2], ['EXP 1']),
    ('other controllers do not count', 'light16', dict(per_snapshot=False, live=9, controllers=[
        {'controller': c, 'min': 11, 'max': 11} for c in (3, 4, 5, 18, 19)]), True, '', [], []),
    ('a fresh assignment spans 1..128, empty ends', 'light16',
     dict(per_snapshot=False, live=9, controllers=[{'controller': 1, 'min': 1, 'max': 128}]), True, '', [], []),
    ('the block\'s own amp lacking it', 'light16', dict(per_snapshot=False, live=11), False,
     'Number 11 has no Lite 16', [], []),
    ('a controller\'s amps not told', 'light16', dict(per_snapshot=False, live=9, controllers=[{'controller': 1, 'unread': True}]),
     False, rule.CONTROLLER_NOT_READ.format(name='EXP 1'), [], []),
    ('the playing snapshot not read', 'light16', dict(amps=[9] * 8, playing=None, live=11), False,
     rule.SNAPS_NOT_READ, [], []),
    ('the playing snapshot read, its live amp not', 'light16', dict(amps=[9] * 8, playing=2, live=None), False,
     rule.SNAPS_NOT_READ, [], []),
    ('an end between two steps', 'light16', dict(per_snapshot=False, live=9, controllers=[{'controller': 1, 'min': [10, 11], 'max': [9]}]),
     False, 'EXP 1 amp has no Lite 16', [], ['EXP 1']),
    ('an end on a step', 'light16', dict(per_snapshot=False, live=9, controllers=[{'controller': 1, 'min': [10], 'max': [9]}]),
     True, '', [], []),
    ('not read', 'light16', dict(amps=[9] * 8, playing=0, live=9, table=None), False, rule.NOT_READ, [], []),
    ('a snapshot not read', 'light16', dict(amps=[9, 9, None, 9, 9, 9, 9, 9], playing=0, live=9), False,
     rule.SNAPS_NOT_READ, [], []),
]


def facts(case):
    f = dict(case)
    f.setdefault('table', TABLE)
    f.setdefault('amps', [])
    return f


class RuleTests(unittest.TestCase):
    def test_the_floors_cases(self):
        for name, variant, f, ok, text, blocking, ctl in CASES:
            got = rule.version_check(variant, **facts(f))
            self.assertEqual((got['ok'], got['text'], got['blocking'], got['controllers']), (ok, text, blocking, ctl), name)

    def test_offered_amps_have_the_version(self):
        self.assertEqual(rule.offered(TABLE, 'light16'), [9, 10, 12])
        self.assertEqual(rule.offered(TABLE, 'light14'), [9, 10])
        self.assertEqual(rule.offered(TABLE, 'original'), [9, 10, 11, 12])
        self.assertEqual(rule.offered(None, 'original'), [])
        self.assertTrue(rule.may_use(TABLE, 12, 'light16'))
        self.assertFalse(rule.may_use(TABLE, 11, 'light16'))
        self.assertFalse(rule.may_use(TABLE, 50, 'original'), 'an empty number is no amp to offer')
        self.assertFalse(rule.may_use(None, 9, 'original'))

    def test_a_name_pick_comes_in_as_a2_lite(self):
        self.assertEqual(rule.name_pick(), 'original')
        self.assertEqual(rule.name_pick({'light16', 'light14'}), 'original')

    def test_the_table_from_summary_and_file_n(self):
        table = rule.table_from({9: frozenset({'original', 'light16'}), 300: frozenset({'original'})},
                                [(9, 'light14'), (20, 'light16'), (21, 'nonsense')])
        self.assertEqual(table, {9: frozenset({'original', 'light16', 'light14'}), 20: frozenset({'light16'})})
        self.assertIsNone(rule.table_from(None, [(9, 'original')]))

    def test_snapshot_edits_from_the_settings_page(self):
        view = {'categories': [{'pages': [{'rows': [{'id': 73, 'value': 'Discard'}]}]}]}
        self.assertEqual(rule.snapshot_edits_of(view), 'Discard')
        self.assertIsNone(rule.snapshot_edits_of({'categories': [{'pages': [{'rows': [{'id': 73, 'value': 'Discard', 'missing': True}]}]}]}))
        self.assertIsNone(rule.snapshot_edits_of(None))

    def test_put_the_current_amp_on_the_blocking_snapshots(self):
        check = rule.version_check('light16', **facts(dict(amps=[9, 11, 11, 9, 9, 9, 9, 9], playing=0, live=12)))
        self.assertEqual(check['blocking'], [1, 2])
        plan = rule.put_current_plan('light16', check, table=TABLE, amp=12)
        self.assertEqual(plan, [{'snapshot': 1, 'values': {'Index': 12}}, {'snapshot': 2, 'values': {'Index': 12}}])
        after = [9, 12, 12, 9, 9, 9, 9, 9]
        self.assertTrue(rule.version_check('light16', **facts(dict(amps=after, playing=0, live=12)))['ok'], 'then it goes')
        self.assertIsNone(rule.put_current_plan('light16', check, table=TABLE, amp=11), 'the amp lacks it too')
        with_exp = rule.version_check('light16', **facts(dict(amps=[9, 11, 9, 9, 9, 9, 9, 9], playing=0, live=9,
                                                             controllers=[{'controller': 1, 'min': 11, 'max': 9}])))
        self.assertIsNone(rule.put_current_plan('light16', with_exp, table=TABLE, amp=9), 'a pedal blocks as well')
        self.assertIsNone(rule.put_current_plan('light16', {'ok': True}, table=TABLE, amp=9))



class LauncherTests(unittest.TestCase):
    """focus_view's checks follow the rule: checked_version (b, c), the capture and add checks and the snapshot jobs
    (a: a Model only an amp with the block's version). The block and its reading are test_snapshot_amps' (L16 block,
    snapshots 5, 12, 12, 23, 23, 5, 12, 5; playing snapshot 2 on number 12)."""

    def setUp(self):
        import focus_view
        from floor_capture_store import Summary
        from test_snapshot_amps import LauncherTests as Snap
        self.fv, self.Snap = focus_view, Snap
        self.addCleanup(focus_view.set_version_captures, None)
        self.addCleanup(focus_view.set_store_captures, False)
        self.addCleanup(focus_view.SNAPSHOT_EDITS.update, value=None)
        focus_view.set_store_captures(True, [])
        # 5, 12: A2 Lite, Lite 16, Lite 14; 23: A2 Lite, Lite 16; 9: A2 Lite only
        focus_view.set_version_captures(Summary({5: (0b1110, 1), 12: (0b1110, 2), 23: (0b0110, 3), 9: (0b0010, 4)}))

    def model_range(self, view, low=1, high=128):
        for m in view.catalog()['models'].values():
            for p in m['params']:
                if p['id'] == 'Index':
                    p.update(min=low, max=high)
        return view

    def view(self, **kw):
        return self.model_range(self.Snap.view(**kw))

    def test_a_footswitch_on_the_model_blocks_with_the_floors_words(self):
        """The ends as HX Edit keeps them: fractions of the Model's travel (1..128 here), review MEDIUM 3."""
        L14 = 'HD2_AmpNAMLite14'
        f = lambda n: (n - 1) / 127
        view = self.view(controls={'Index': {'controller': 7, 'min': f(12), 'max': f(9)}}, numbers=[12] * 8)
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': L14}))
        self.assertEqual(self.Snap.notices(view), ['Footswitch amp has no Lite 14. Nothing was changed.'])
        exp = self.view(controls={'Index': {'controller': 2, 'min': f(5), 'max': f(23)}}, numbers=[12] * 8)
        self.assertIsNone(exp.checked_version({'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': L14}))
        self.assertEqual(self.Snap.notices(exp), ['EXP 2 amp has no Lite 14. Nothing was changed.'])
        empty = self.view(controls={'Index': {'controller': 1, 'min': 0.0, 'max': 1.0}}, numbers=[12] * 8)
        self.assertTrue(empty.checked_version({'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': L14}), 'empty ends never block')
        # (an end that is no fraction, or a Model with no range: not told, refused and said)
        for controls, view in (({'Index': {'controller': 1, 'min': 12, 'max': 23}}, self.view),
                               ({'Index': {'controller': 1, 'min': 0.1, 'max': 0.2}}, lambda **kw: self.model_range(self.Snap.view(**kw), None, None))):
            odd = view(controls=controls, numbers=[12] * 8)
            self.assertIsNone(odd.checked_version({'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': L14}))
            self.assertEqual(self.Snap.notices(odd), ['The EXP 1 amps of this block\u2019s Model could not be read, so the version '
                                                      'could not be switched. Nothing was changed.'])

    def test_the_ends_as_amps(self):
        self.assertEqual([rule.end_amps(x, 1, 128) for x in (0.0, 11 / 127, 22 / 127, 1.0)], [[1], [12], [23], [128]])
        self.assertEqual([rule.end_amps(x, 1, 128) for x in (12, -0.1, True, None, float('nan'))], [None] * 5)
        self.assertIsNone(rule.end_amps(0.5, None, None))
        # (re-check item 2: between two steps, both are judged)
        self.assertEqual(rule.end_amps(11.5 / 127, 1, 128), [12, 13])
        self.assertEqual(rule.end_amps(0.5, 1, 128), [64, 65])
        self.assertEqual(rule.controllers_of({'controller': 19, 'min': 0, 'max': 1}, 1, 128), [])
        self.assertEqual(rule.controllers_of({'controller': 6, 'min': 0.0, 'max': 1.0}, 1, 128), [{'controller': 6, 'min': [1], 'max': [128]}])
        between = rule.controllers_of({'controller': 6, 'min': 11.4 / 127, 'max': 1.0}, 1, 128)
        self.assertEqual(between, [{'controller': 6, 'min': [12, 13], 'max': [128]}])
        # (12 holds a Lite 16, 13 only an A2 Lite: rounded to 12 alone it would pass)
        table = rule.table_from({12: ['light16'], 13: ['original'], 128: ['light16']}, {})
        check = rule.version_check('light16', amps=[], table=table, per_snapshot=False, live=12, controllers=between)
        self.assertEqual((check['ok'], check['text']), (False, 'Footswitch amp has no Lite 16'))
        self.assertEqual(rule.controllers_of({'controller': 6, 'min': 12, 'max': 1.0}, 1, 128), [{'controller': 6, 'unread': True}])
        check = rule.version_check('light16', amps=[], table=TABLE, per_snapshot=False, live=9, controllers=[{'controller': 2, 'unread': True}])
        self.assertEqual((check['ok'], check['text']), (False, rule.CONTROLLER_NOT_READ.format(name='EXP 2')))
        other = rule.version_check('light16', amps=[], table=TABLE, per_snapshot=False, live=9, controllers=[{'controller': 4, 'unread': True}])
        self.assertTrue(other['ok'], 'a Variax knob is no amp the Floor checks')

    def test_the_playing_snapshot_and_snapshot_edits(self):
        L14 = 'HD2_AmpNAMLite14'
        # (snapshot 2 plays 12 now; its saved amp is 23, which has no Lite 14; every other snapshot is on 5)
        numbers = [5, 23, 5, 5, 5, 5, 5, 5]
        for edits, ok in (('Recall', True), ('Discard', False), (None, False)):
            self.fv.SNAPSHOT_EDITS['value'] = edits
            view = self.Snap.view(numbers=numbers)
            view.state['blocks'][-1]['slot'] = 12
            got = view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': L14})
            self.assertEqual(bool(got), ok, edits)
            self.assertEqual(self.Snap.notices(view), [] if ok else ['Snapshot 2 has no Lite 14. Nothing was changed.'], edits)

    def test_an_unread_playing_snapshot_refuses(self):
        """Re-check item 3: every saved amp has the version, the block plays 23 (no Lite 14) and which snapshot is
        playing is not read: refused as not read, never switched."""
        L14 = 'HD2_AmpNAMLite14'
        view = self.Snap.view(numbers=[5] * 8)
        view.state['blocks'][-1]['slot'] = 23
        view.state['snapshot'] = None
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 23, 'engine': L14}))
        self.assertEqual(self.Snap.notices(view), [rule.SNAPS_NOT_READ])
        view.state['snapshot'] = 0
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 23, 'engine': L14}))
        self.assertEqual(self.Snap.notices(view), ['Snapshot 1 has no Lite 14. Nothing was changed.'])

    def test_the_launcher_feeds_snapshot_edits(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertEqual(launcher.count('snapshot_edits_follow('), 3, 'defined, at the start, after each page reading')
        self.assertIn('focus_view.set_snapshot_edits(view)', launcher)

    def test_snapshot_edits_follow_the_settings_page(self):
        self.fv.set_snapshot_edits({'categories': [{'pages': [{'rows': [{'id': 73, 'value': 'Recall'}]}]}]})
        self.assertEqual(self.fv.SNAPSHOT_EDITS['value'], 'Recall')
        self.fv.set_snapshot_edits(None)
        self.assertIsNone(self.fv.SNAPSHOT_EDITS['value'])

    def test_a_capture_without_the_blocks_version_is_refused(self):
        L16 = 'HD2_AmpNAMLite16'
        view = self.Snap.view(controls={}, numbers=[12] * 8)
        self.assertTrue(view.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 23, 'engine': L16}))
        self.assertIsNone(view.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 9, 'engine': L16}))
        self.assertEqual(self.Snap.notices(view), ['Number 9 has no Lite 16. Nothing was changed.'])
        self.assertIsNone(view.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 60, 'engine': L16}), 'nothing there')
        self.assertEqual(self.Snap.notices(view), [], 'an empty number is not said to lack it')

    def test_a_capture_naming_another_engine_is_a_version_change(self):
        """Review HIGH 2 and re-check item 1: a capture never switches a NAM Lite block's version (the Version row does,
        keeping every snapshot's amp): asked for another version it is refused, per snapshot or not; its own version or
        no engine is judged as its own version."""
        L14, L16 = 'HD2_AmpNAMLite14', 'HD2_AmpNAMLite16'
        keeps = self.fv.FocusView.CAPTURE_KEEPS_VERSION.format(name='Lite 16')
        view = self.Snap.view()
        self.assertIsNone(view.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': L14}))
        self.assertEqual(self.Snap.notices(view), [keeps])
        self.assertIsNone(view.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': 'HD2_AmpNAMPedal'}))
        self.assertEqual(self.Snap.notices(view), [keeps])
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': L14}))
        self.assertEqual(self.Snap.notices(view), ['Snapshots 4, 5 have no Lite 14. Nothing was changed.'], 'the Version row: the rule')
        self.assertTrue(view.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 23, 'engine': L16}), 'its own type: no version change')
        self.assertIsNone(view.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 9}), 'no engine: still a Lite 16')
        self.assertEqual(self.Snap.notices(view), ['Number 9 has no Lite 16. Nothing was changed.'])
        plain = self.Snap.view(controls={}, numbers=[5] * 8)
        self.assertIsNone(plain.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': L14}), 'one amp: still the Version row')
        self.assertEqual(self.Snap.notices(plain), [keeps])

    def test_not_read_fails_closed(self):
        """Review MEDIUM 5: another block's reading, or a version Floor whose SUMMARY is not read, refuses."""
        L14 = 'HD2_AmpNAMLite14'
        view = self.Snap.view(numbers=[5] * 8)
        view.state['assign']['id'] = 'block7'
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': L14}))
        self.assertEqual(self.Snap.notices(view), [self.fv.FocusView.ASSIGN_NOT_READ])
        self.fv.set_version_captures(None, version_floor=True)
        view = self.Snap.view(controls={}, numbers=[5] * 8)
        self.assertIsNone(view.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': 'HD2_AmpNAMLite16'}))
        self.assertEqual(self.Snap.notices(view), [self.fv.FocusView.SNAP_NOT_READ])
        self.assertIsNone(view.checked_add({'dsp': 1, 'lane': 0, 'place': 3, 'slot': 5}))

    def test_an_empty_live_number_never_blocks(self):
        """Review LOW: the block's own number holding nothing is no lack."""
        view = self.Snap.view(controls={}, numbers=[60] * 8)
        self.assertTrue(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 60, 'engine': 'HD2_AmpNAMLite14'}))

    def test_the_amps_view_carries_the_table(self):
        """Review LOW: the page's table goes out with the library message."""
        import floor_amps
        from floor_capture_store import Summary

        class Library:
            def entries(self):
                return {}
        view = floor_amps.amps_view(Library(), {}, Summary({5: (0b0110, 1), 9: (0b1000, 2)}), [])
        self.assertEqual(view['held'], {'5': ['original', 'light16'], '9': ['light14']})
        self.assertIsNone(floor_amps.amps_view(Library(), {}, None, [])['held'])

    def test_an_amp_added_by_name_comes_in_as_a2_lite(self):
        view = self.Snap.view(controls={}, numbers=[12] * 8)
        added = view.checked_add({'dsp': 1, 'lane': 0, 'place': 3, 'slot': 9})
        self.assertEqual(added, {'action': 'add', 'dsp': 1, 'lane': 0, 'place': 3, 'slot': 9}, 'no engine: NAM A2 Lite')
        self.assertIsNone(view.checked_add({'dsp': 1, 'lane': 0, 'place': 3, 'slot': 9, 'engine': 'HD2_AmpNAMLite14'}))


HELD = "lib.amps.held = {'5': ['original', 'light16', 'light14'], '12': ['original', 'light16', 'light14'], '23': ['original', 'light16']};\n"


@unittest.skipUnless(NODE, 'node is needed to run the page')
class PickerTests(unittest.TestCase):
    """(a) on the page: the amp-per-snapshot picker and the block's amp picker offer only amps whose number holds the
    block's version (lib.amps.held), though the library's own record says 23's Lite 14 is on the Floor."""

    def test_the_snapshot_picker(self):
        from test_snapshot_amps import page, A, B, C
        floor = dict(original='floor', light16='floor', light14='floor')
        got = page('', "(() => { const c = snapAmpChoices(lib.amps, lib.rows, 'light14', '', null); return {floor: c.floor.map(x => x.num), "
                       "lib: c.library.filter(x => x.num === 23).map(x => [x.act, x.words])}; })()",
                   model='HD2_AmpNAMLite14', amps={A: floor, B: floor, C: floor}, extra=HELD)
        self.assertEqual(got['floor'], [5, 12])
        self.assertEqual(got['lib'], [['none', 'No Lite 14 at No. 23 on the Floor']])

    def test_the_blocks_amp_picker(self):
        from test_snapshot_amps import page, A, B, C
        floor = dict(original='floor', light16='floor', light14='floor')
        body = "const cards = el('div'); ampPickerCards(b(), cards, '', null);"
        got = page(body, "{tiles: all(cards, x => x.attrs.role === 'option').map(x => x.attrs['aria-label']), head: text(cards.children[0])}",
                   model='HD2_AmpNAMLite14', amps={A: floor, B: floor, C: floor}, extra=HELD + "options = {}; globalThis.ampsOn = () => true;")
        self.assertEqual([t.split(',')[0] for t in got['tiles']], ['Number 5', 'Number 12'])
        self.assertIn('Only amps with a Lite 14 on the Floor are listed (1 amp has none).', got['head'])


@unittest.skipUnless(NODE, 'node is needed to run the page')
class SwitcherTests(unittest.TestCase):
    """(3) the version switcher: refused with the Floor's words, the one action that puts the edited snapshot's amp on the
    blocking snapshots, then the switch; no silent change to any snapshot. Snapshots 5, 12, 12, 23, 23, 5, 12, 5 of a
    Lite 16 block, snapshot 2 being edited (12); 23 has no Lite 14."""

    OPEN = "snapCheck = {dsp: 0, id: 'block1', to: 'light14', auto: false, making: {}, sent: {}}; const box = snapCheckBox(b(), snapState(b()));"

    def world(self, **kw):
        from test_snapshot_amps import A, B, C
        floor = dict(original='floor', light16='floor', light14='floor')
        return dict(amps={A: floor, B: floor, C: floor}, extra=HELD, **kw)

    def test_refused_with_the_floors_words_and_one_action(self):
        from test_snapshot_amps import page
        got = page(self.OPEN, "{t: text(box), go: buttons(box, 'Switch')[0].disabled, put: buttons(box, 'Put').map(x => text(x)), asked}", **self.world())
        self.assertIn('Snapshots 4, 5 have no Lite 14.', got['t'])
        self.assertTrue(got['go'], 'Switch stays greyed')
        self.assertEqual(got['put'], ['Put BRIT50 Plexi Crunch on Snapshots 4, 5 and switch'])
        self.assertEqual(got['asked'], [], 'nothing changes by itself')

    def test_the_action_puts_the_amp_then_switches(self):
        from test_snapshot_amps import page
        body = self.OPEN + """
await buttons(box, 'Put')[0].click();
const job = asked[0][1];
state.assign.snapshots[3].values.Index = 12; state.assign.snapshots[4].values.Index = 12;
state.snapJob = {token: job.token, done: true, failed: []};
snapAmpsReading(state);"""
        got = page(body, '{asked, confirmed}', **self.world())
        self.assertEqual(got['asked'][0][0], 'snapJob')
        self.assertEqual(got['asked'][0][1]['steps'], [{'snapshot': 3, 'values': {'Index': 12}}, {'snapshot': 4, 'values': {'Index': 12}}])
        self.assertIn('Then the block switches to Lite 14.', got['confirmed'][0][0])
        self.assertEqual(got['asked'][1], ['version', {'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': 'HD2_AmpNAMLite14'}])

    PUT = OPEN + """
await buttons(box, 'Put')[0].click();
const job = asked[0][1];
"""

    def test_a_preset_change_during_the_put_never_switches(self):
        """Review HIGH 1: the switch is the put job's own; another preset ends both."""
        from test_snapshot_amps import page
        body = self.PUT + """
state.preset = {setlist: 0, number: 5, name: 'Other'};
state.assign.snapshots[3].values.Index = 12; state.assign.snapshots[4].values.Index = 12;
snapAmpsReading(state);
state.snapJob = {token: job.token, done: true, failed: []};
snapAmpsReading(state); snapAmpsReading(state);"""
        got = page(body, '{asked: asked.map(a => a[0]), check: snapCheck}', **self.world())
        self.assertEqual(got, {'asked': ['snapJob'], 'check': None})

    def test_the_make_and_send_check_ends_with_its_preset(self):
        from test_snapshot_amps import page
        body = ("snapCheck = {dsp: 0, id: 'block1', to: 'light16', auto: true, making: {}, sent: {}, preset: '0:4', model: b().model};"
                "state.preset = {setlist: 0, number: 5, name: 'Other'}; snapCheckTick();")
        got = page(body, '{asked, check: snapCheck}', **self.world())
        self.assertEqual(got, {'asked': [], 'check': None})

    def test_a_put_not_set_everywhere_says_so_and_keeps_put_back(self):
        """Review MEDIUM 4: a partial put is said as it is, with Put back, and nothing is switched."""
        from test_snapshot_amps import page
        body = self.PUT + """
state.assign.snapshots[3].values.Index = 12;
state.snapJob = {token: job.token, done: true, failed: [{snapshot: 4, why: 'not-landed'}]};
snapAmpsReading(state);"""
        got = page(body, '{asked: asked.map(a => a[0]), said: snapSaid}', **self.world())
        self.assertEqual(got['asked'], ['snapJob'])
        self.assertEqual(got['said']['text'], 'Not set in Solo. Lead and Solo play No. 12 now. The block was not switched to Lite 14.')
        self.assertEqual(got['said']['back'], {'kind': 'numbers', 'numbers': [5, 12, 12, 23, 23, 5, 12, 5], 'touched': [3, 4]})

    def test_a_switch_refused_after_the_put_says_what_was_changed(self):
        from test_snapshot_amps import page
        body = self.PUT + """
state.assign.snapshots[3].values.Index = 12; state.assign.snapshots[4].values.Index = 12;
state.snapJob = {token: job.token, done: true, failed: []};
snapAmpsReading(state);
snapAmpsRefused('Number 12 has no Lite 14. Nothing was changed.');"""
        got = page(body, '{asked: asked.map(a => a[0]), said: snapSaid}', **self.world())
        self.assertEqual(got['asked'], ['snapJob', 'version'])
        self.assertEqual(got['said']['text'], 'Not switched: Number 12 has no Lite 14. Lead and Solo play No. 12 now.')
        self.assertEqual(got['said']['back']['touched'], [3, 4])

    def test_a_put_with_another_block_selected_waits_and_is_never_called_not_set(self):
        """Re-check item 4: the put ends while another block's reading is in; it waits for this block's, then checks.
        Never read back in time: said as not checked, Put back kept, no switch."""
        from test_snapshot_amps import page
        away = self.PUT + """
const mine = state.assign;
state.assign = {dsp: 0, id: 'block9', controls: {}, snapshots: []};
state.snapJob = {token: job.token, done: true, failed: []};
snapAmpsReading(state);
const waiting = {said: snapSaid, busy: !!snapJobNow};"""
        got = page(away + """
mine.snapshots[3].values.Index = 12; mine.snapshots[4].values.Index = 12; state.assign = mine;
snapAmpsReading(state);""", '{waiting, asked: asked.map(a => a[0])}', **self.world())
        self.assertEqual(got['waiting'], {'said': None, 'busy': True})
        self.assertEqual(got['asked'], ['snapJob', 'version'], 'read back on its block: checked, then switched')
        got = page(away + """
snapJobNow.at -= SNAP_JOB_MS + 1; snapAmpsReading(state);""", '{asked: asked.map(a => a[0]), said: snapSaid}', **self.world())
        self.assertEqual(got['asked'], ['snapJob'])
        self.assertEqual(got['said']['kind'], 'problem')
        self.assertEqual(got['said']['text'], 'HX Edit finished, but this block\u2019s snapshots were not read back (another block '
                                              'was selected). Select it to check them. The block was not switched to Lite 14.')
        self.assertNotIn('Not set', got['said']['text'])
        self.assertEqual(got['said']['back'], {'kind': 'numbers', 'numbers': [5, 12, 12, 23, 23, 5, 12, 5], 'touched': [3, 4]})

    def test_a_type_changed_during_the_put_never_switches(self):
        """Re-check item 5 (job.then.model): the block's type changed while the put ran (the Floor's Version knob, say):
        the put is said, Put back kept, and no switch is asked."""
        from test_snapshot_amps import page
        body = self.PUT + """
state.assign.snapshots[3].values.Index = 12; state.assign.snapshots[4].values.Index = 12;
b().model = 'HD2_AmpNAMLite';
state.snapJob = {token: job.token, done: true, failed: []};
snapAmpsReading(state);"""
        got = page(body, '{asked: asked.map(a => a[0]), said: snapSaid}', **self.world())
        self.assertEqual(got['asked'], ['snapJob'])
        self.assertEqual(got['said']['text'], 'Lead and Solo play No. 12 now. The block was not switched to Lite 14: it changed meanwhile.')
        self.assertEqual(got['said']['back']['touched'], [3, 4])

    def test_declined_changes_nothing(self):
        from test_snapshot_amps import page
        got = page("globalThis.answer = false;" + self.OPEN + "await buttons(box, 'Put')[0].click();", 'asked', **self.world())
        self.assertEqual(got, [])

    def test_no_action_when_the_edited_amp_lacks_it_too(self):
        from test_snapshot_amps import page
        got = page(self.OPEN, "{t: text(box), put: buttons(box, 'Put').length}", **self.world(now=3))
        self.assertIn('Snapshots 4, 5 have no Lite 14.', got['t'])
        self.assertEqual(got['put'], 0)

    def test_a_plain_block_with_the_model_on_exp_1(self):
        from test_snapshot_amps import page
        body = ("for (const m of Object.values(catalog.models)) for (const p of m.params) if (p.id === 'Index') { p.min = 1; p.max = 128; }"
                "state.assign.controls = {Index: {controller: 1, min: 11 / 127, max: 22 / 127}};"
                "const r = ampVersionChoices(ampCapture(b()), {block: b(), blocks: state.blocks, models: catalog.models, rule: v => snapRule(b(), v).check});")
        got = page(body, "r.segments.map(s => [s.v, s.can, s.why])", on=False, **self.world())
        self.assertIn(['light14', False, 'EXP 1 amp has no Lite 14'], got)
        self.assertIn(['original', True, 'Switch this block to NAM A2 Lite, number 12'], got)


def store_capture_version(calls):
    """Runs workbench.html's own storeCaptureVersion (the picker's and the Captures drawer's path) in node with amp_rule.js,
    a version Floor's library (numbers 5: A2 Lite, Lite 16; 9: Lite 16 only) and stubs for the older store's helpers."""
    page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
    fn = page[page.index('function storeCaptureVersion('):page.index('function pickCapture(')]
    lib = {'floorStore': {'lite': True, 'variants': {}}, 'rows': [{'id': 'a', 'name': 'Plexi'}, {'id': 'b', 'name': 'Recto'}],
           'amps': {'shown': True, 'held': {'5': ['original', 'light16'], '9': ['light16']},
                    'rows': {'a': {'num': 5, 'versions': {}}, 'b': {'num': 9, 'versions': {}}}}}
    source = ((ROOT / 'amp_rule.js').read_text(encoding='utf-8') +
              f"\nconst lib = {json.dumps(lib)}; const said = []; const toast = w => said.push(w); const ampsOn = () => true;\n"
              "const workbenchStoreRowRefusal = () => ''; const workbenchStoreEngine = (vs, v, m) => m || 'HD2_AmpNAMLite16';\n"
              "const workbenchStoreNote = () => ''; const storeHeld = () => null; const WORKBENCH_VERSION_ENGINES = {original: 'HD2_AmpNAMLite'};\n"
              "const workbenchFullCaptureWords = () => '';\n" + fn +
              f"\nconsole.log(JSON.stringify({calls}.map(([c, m]) => [storeCaptureVersion(c, m), said.splice(0)])));")
    run = subprocess.run([NODE, '-e', source], capture_output=True, text=True, encoding='utf-8', timeout=60)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout)


@unittest.skipUnless(NODE, 'node is needed to run the page')
class PagePathTests(unittest.TestCase):
    """Review HIGH 2: the page's own capture paths, run, not read: by name, and a row of the Captures drawer."""

    def test_by_name_comes_in_as_a2_lite_or_keeps_the_blocks_version(self):
        got = store_capture_version("[[{id: 'a', name: 'Plexi'}, null], [{id: 'a', name: 'Plexi'}, 'HD2_AmpHelixDelay'],"
                                    " [{id: 'a', name: 'Plexi'}, 'HD2_AmpNAMLite16'], [{id: 'b', name: 'Recto'}, null],"
                                    " [{id: 'a', name: 'Plexi'}, 'HD2_AmpNAMLite14']]")
        self.assertEqual(got[0], [{'slot': 5, 'engine': 'HD2_AmpNAMLite'}, []])
        self.assertEqual(got[1], [{'slot': 5, 'engine': 'HD2_AmpNAMLite'}, []])
        self.assertEqual(got[2], [{'slot': 5, 'engine': 'HD2_AmpNAMLite16'}, []])
        self.assertEqual(got[3][0]['slot'], None, 'Recto has no A2 Lite: never its Lite 16 by name')
        self.assertEqual(got[3][1], ['Number 9 has no A2 Lite. Send its A2 Lite from the NAM library first.'])
        self.assertEqual(got[4][0]['slot'], None)

    def test_a_captures_drawer_row_keeps_a_nam_blocks_version(self):
        got = store_capture_version("[[{slot: 9, variant: 'light16'}, 'HD2_AmpNAMLite'], [{slot: 5, variant: 'original'}, 'HD2_AmpNAMLite16'],"
                                    " [{slot: 9, variant: 'light16'}, null]]")
        self.assertEqual(got[0], [{'slot': None, 'engine': None}, ['Number 9 has no A2 Lite. This block keeps its type. Nothing was changed.']])
        self.assertEqual(got[1], [{'slot': 5, 'engine': 'HD2_AmpNAMLite16'}, []], 'its own version, its own type')
        self.assertEqual(got[2], [{'slot': 9, 'engine': 'HD2_AmpNAMLite16'}, []], 'a new place: the row\'s own version')

JS = r"""
const cases = JSON.parse(process.argv[process.argv.length - 1]), out = [];
for (const c of cases) {
  const f = c.facts;
  const table = f.table === null ? null : ampRuleTable(f.table);
  const got = ampRuleCheck(c.variant, {amps: f.amps, table, perSnapshot: f.per_snapshot, playing: f.playing, live: f.live,
                                       snapshotEdits: f.snapshot_edits === undefined ? null : f.snapshot_edits, controllers: f.controllers});
  out.push({ok: got.ok, text: got.text, blocking: got.blocking, controllers: got.controllers,
            plan: ampRulePutPlan(c.variant, got, table, c.amp), offered: ampRuleOffered(table, c.variant)});
}
for (const [x, lo, hi] of [[0, 1, 128], [0.5, 1, 128], [11 / 127, 1, 128], [1, 1, 128], [12, 1, 128], [0.3, null, null], [0.25, 0, 127]])
  out.push(ampRuleEndAmps(x, lo, hi));
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, 'node is needed to run the page\'s rule')
class PageParityTests(unittest.TestCase):
    """amp_rule.js gives the same answer as amp_version_rule.py on every case."""

    def test_the_page_says_what_the_launcher_says(self):
        held = {str(n): sorted(v) for n, v in TABLE.items()}
        cases, want = [], []
        for name, variant, f, *_ in CASES:
            f = facts(f)
            js = {k: v for k, v in f.items() if k != 'table'}
            js['table'] = None if f['table'] is None else held
            amp = f.get('live') or 12
            cases.append({'variant': variant, 'facts': js, 'amp': amp})
            check = rule.version_check(variant, **f)
            want.append({'ok': check['ok'], 'text': check['text'], 'blocking': check['blocking'],
                         'controllers': check['controllers'],
                         'plan': rule.put_current_plan(variant, check, table=f['table'], amp=amp),
                         'offered': rule.offered(f['table'], variant)})
        source = (ROOT / 'amp_rule.js').read_text(encoding='utf-8') + JS
        run = subprocess.run([NODE, '-e', source, json.dumps(cases)], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        got = json.loads(run.stdout)
        ends = [rule.end_amps(x, lo, hi) for x, lo, hi in ((0, 1, 128), (0.5, 1, 128), (11 / 127, 1, 128), (1, 1, 128), (12, 1, 128), (0.3, None, None), (0.25, 0, 127))]
        self.assertEqual(got[len(CASES):], ends)
        for (name, *_), g, w in zip(CASES, got, want):
            self.assertEqual(g, w, name)

    def test_an_amp_picked_by_name(self):
        """Decision 4: a new place or another block gets the amp as A2 Lite; a NAM Lite block keeps its type and needs
        that version at the number (decision 1)."""
        amps = {'held': {'5': ['original', 'light16'], '9': ['light16']},
                'rows': {'a': {'num': 5, 'versions': {}}, 'b': {'num': 9, 'versions': {}}, 'c': {'num': None, 'versions': {}}}}
        expr = ("[ampRulePick(A, 'a', null), ampRulePick(A, 'a', 'HD2_AmpNAMLite16'), ampRulePick(A, 'a', 'HD2_AmpNAMLite14', 'Plexi'), "
                "ampRulePick(A, 'b', null, 'Recto'), ampRulePick(A, 'b', 'HD2_AmpNAMLite16'), ampRulePick(A, 'c', null, 'Vox'), "
                "ampRulePick(A, 'a', 'HD2_AmpHelixSomething')]")
        source = (ROOT / 'amp_rule.js').read_text(encoding='utf-8') + f'\nconst A = {json.dumps(amps)};\nconsole.log(JSON.stringify({expr}));'
        run = subprocess.run([NODE, '-e', source], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        got = json.loads(run.stdout)
        self.assertEqual(got[0], {'slot': 5, 'engine': 'HD2_AmpNAMLite'})
        self.assertEqual(got[1], {'slot': 5, 'engine': 'HD2_AmpNAMLite16'})
        self.assertEqual(got[2]['slot'], None)
        self.assertEqual(got[2]['why'], 'Number 5 has no Lite 14. This block keeps its type, so it cannot play Plexi.')
        self.assertEqual(got[3]['why'], 'Number 9 has no A2 Lite. Send its A2 Lite from the NAM library first.', 'never a Lite 16 by name')
        self.assertEqual(got[4], {'slot': 9, 'engine': 'HD2_AmpNAMLite16'})
        self.assertEqual(got[5]['why'], 'Vox has no number on the Floor yet: Send it from the NAM library.')
        self.assertEqual(got[6], {'slot': 5, 'engine': 'HD2_AmpNAMLite'}, 'another block becomes an A2 Lite')

    def test_the_page_loads_it_and_the_builds_ship_it(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn('<script src="snapshot_amps.js"></script>\n<script src="amp_rule.js"></script>', page)
        for build in ('build-windows.py', 'build-macos.py'):
            self.assertIn("'amp_rule.js'", (ROOT / build).read_text(encoding='utf-8'))
        self.assertIn("'amp_version_rule.py'", (ROOT / 'build-windows.py').read_text(encoding='utf-8'))



if __name__ == '__main__':
    unittest.main()
