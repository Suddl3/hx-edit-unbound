"""A preview on a Floor whose capture store holds a NAM block's captures (floor_store_preview): it borrows a free store
number through HX Edit's link, and gives it back once the block is off it. A simulated Floor (LiteFloor) behind HX
Edit's script (FakeScript); no device, no HX Edit. And TONE3000's side of it (TonePreview), with tone_view.js faked."""
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_lite_store as fls  # noqa: E402
import floor_memory  # noqa: E402
import floor_store_live  # noqa: E402
import floor_store_preview as fsp  # noqa: E402
from floor_memory import FloorMemory  # noqa: E402
from floor_store_live import LiveStore  # noqa: E402
from floor_store_preview import PreviewRefused, StorePreview  # noqa: E402
from nam_library import Library, store_key  # noqa: E402

from test_floor_store_live import FakeScript  # noqa: E402
from test_lite_store_client import FULL_ONLY, LITE_READY, LiteFloor  # noqa: E402
from test_lite_store_library import payload, wav  # noqa: E402

LITE = 'HD2_AmpNAMLite'
SRC = Path(__file__).resolve().parents[1] / 'src'


class Harness(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.library = Library(self.tmp / 'lib')
        self.memory = FloorMemory(self.library.folder)
        self.floor = LiteFloor()
        self.script = FakeScript(self.floor)
        self.users = {}             # store number -> words of a preset that plays it (floor_store_users)
        self.busy = {}              # store number -> how many times it answers "preset-busy" first
        self.asked = []
        self.said = []
        self.live = self.live_store()
        self.preview = StorePreview(self.live, self.library, LITE_READY, self.memory)

    def live_store(self, ready=True):
        def exports(name, *args):
            if name == 'floor_store_status':
                return {'ready': True}
            if name == 'floor_store_pause':
                return True
            if name == 'floor_store_users':
                number = args[0]
                self.asked.append(number)
                if self.busy.get(number):
                    self.busy[number] -= 1
                    return {'state': 'unknown', 'reason': 'preset-busy'}
                if number in self.users:
                    return {'state': 'known', 'presets': [[0, 1, self.users[number]]], 'beside': 0}
                return {'state': 'known', 'presets': [], 'beside': 0}
            return self.script(*args)
        store = LiveStore(exports)
        store.busy_wait = 0.1
        if ready:
            store.note({'type': 'floorStoreLive', 'event': 'ready'})
        return store

    def wav_file(self, seed, data=None):
        path = self.tmp / f'Preview {seed}.wav'
        path.write_bytes(wav(data if data is not None else payload(seed=seed)))
        return path

    def status(self, text, busy=False):
        self.said.append(text)

    def start(self, seed=1, model=LITE, end_previous=None, data=None):
        return self.preview.start(self.wav_file(seed, data), model, self.status, end_previous)

    def cid(self, seed=1, data=None):
        return fls.lite_cid(data if data is not None else payload(seed=seed))

    def full(self, keep=()):
        for n in range(1, 129):
            if n not in keep:
                self.floor.put(n, bytes([n]) * 16, kind=2, layers=0, name=f'Mine {n}')

    def writes(self):
        return [op for op in self.floor.ops() if op in ('BEGIN', 'PUT', 'COMMIT', 'DELETE')]

    def records(self):
        return floor_memory.store_previews(self.library.folder)

    def join(self, thread):
        if thread is not None:
            thread.join(30)
            self.assertFalse(thread.is_alive())


class BorrowTests(Harness):
    def test_first_preview_borrows_128_and_records_it_first(self):
        number = self.start()
        self.assertEqual(number, 128)
        self.assertEqual((self.floor.files[128]['kind'], self.floor.files[128]['layers']), (2, 0))
        self.assertEqual(self.floor.files[128]['cid'], self.cid())
        self.assertEqual([(r['number'], r['cid'], r['variant']) for r in self.records()], [(128, self.cid().hex(), 'original')])
        self.assertEqual(self.preview.current['number'], 128)
        self.assertTrue(any('capture store' in s for s in self.said))         # (progress words while it goes)

    def test_it_is_never_on_the_floor_in_the_lists_shown(self):
        self.floor.put(3, b'\x03' * 16, kind=2, layers=0)
        self.start()
        listed, source = self.live.listing()
        self.assertEqual((source, [e.idx for e in listed]), ('live', [3]))
        self.assertEqual(getattr(listed, 'total', None), getattr(self.live.listed, 'total', None) and 1)
        # (the library's reconcile of a LIST holding it: none of its captures is "on the Floor" at 128)
        identity = self.library.add_data(json.dumps({'architecture': 'WaveNet', 'weights': [1.0], 'config': {}}).encode(),
                                         'P.nam', name='P')[0]
        self.library.register_payload(identity, self.wav_file(1))
        self.library.reconcile_floor_list(list(self.live.listed))
        self.assertNotEqual((self.library.floor_record(store_key(identity, 'original')) or {}).get('idx'), 128)
        with patch.object(floor_memory, 'store_previews', lambda folder: []):      # (the control: unhidden, it would be)
            self.library.reconcile_floor_list(list(self.live.listed))
        self.assertEqual((self.library.floor_record(store_key(identity, 'original')) or {}).get('idx'), 128)
        # (the card's next free number skips it too)
        import tone_preview
        view = tone_preview.card_floor_store(LITE_READY, self.live, listed, self.library)
        self.assertEqual(view['nextFree'], 1)

    def test_a_second_preview_gives_the_first_number_back_first(self):
        self.start(1)
        ended = []

        def end_previous():
            ended.append(True)
            self.preview.ended(128, self.cid(1).hex(), 'restored')
        before = len(self.floor.ops())
        number = self.start(2, end_previous=end_previous)
        self.assertEqual((ended, number), ([True], 128))
        ops = [op for op in self.floor.ops()[before:] if op in ('BEGIN', 'DELETE')]
        self.assertEqual(ops[:2], ['DELETE', 'BEGIN'])                     # (emptied, then the new one put there)
        self.assertEqual(self.floor.files[128]['cid'], self.cid(2))
        self.assertEqual([r['cid'] for r in self.records()], [self.cid(2).hex()])

    def test_the_same_capture_already_stored_plays_from_its_number(self):
        data = payload(seed=4)
        raw, meta = fls.store_file(data, 'original', 'Mine')
        self.floor.put(9, meta['cid'], kind=2, layers=0, data=raw)
        number = self.start(4, data=data)
        self.assertEqual(number, 9)
        self.assertEqual(self.writes(), [])                                 # nothing uploaded, nothing deleted
        self.assertEqual(self.records(), [])
        self.join(self.preview.ended(9, meta['cid'].hex(), 'restored'))
        self.assertIn(9, self.floor.files)                                  # (the player's: it stays)

    def test_128_taken_borrows_the_highest_free(self):
        self.floor.put(128, b'\x80' * 16, kind=2, layers=0)
        self.assertEqual(self.start(), 127)
        self.assertEqual(self.floor.files[128]['cid'], b'\x80' * 16)

    def test_a_number_a_preset_plays_is_skipped(self):
        self.users[128] = 'Clean'
        self.assertEqual(self.start(), 127)

    def test_a_preset_being_read_is_waited_for_not_skipped(self):
        # (on the Floor, 2026-12-17: the first borrow after an End skipped 128 and 127 for "preset-busy")
        self.busy[128] = 5
        with patch.object(floor_store_live, 'USERS_STEP', 0.01):
            self.assertEqual(self.start(), 128)
        self.assertEqual(self.asked.count(128), 6)
        self.assertNotIn(127, self.asked)

    def test_a_preset_busy_for_long_moves_on(self):
        self.busy[128] = 50
        with patch.object(floor_store_live, 'USERS_STEP', 0.01):
            self.assertEqual(self.start(), 127)
        self.assertEqual(self.asked.count(128), fsp.BUSY_TRIES)

    def test_numbers_a_known_preset_plays_are_kept(self):
        self.assertTrue(self.memory.receive({'type': 'presetUsage', 'setlist': 0, 'preset': 2, 'name': 'Lead', 'slots': [],
                                             'store': {LITE: [128, 127]}}))
        self.assertTrue(self.memory.preset_stores())
        self.assertEqual(self.start(), 126)

    def test_a_full_store_says_so_and_changes_nothing(self):
        self.full()
        with self.assertRaises(PreviewRefused) as caught:
            self.start()
        self.assertIn('no free number', str(caught.exception))
        self.assertIn('Nothing was changed', str(caught.exception))
        self.assertEqual(self.writes(), [])
        self.assertEqual(self.records(), [])

    def test_free_numbers_all_held_say_why(self):
        self.full(keep=(40,))
        self.users[40] = 'Lead'
        with self.assertRaises(PreviewRefused) as caught:
            self.start()
        self.assertIn('Nothing was changed', str(caught.exception))
        self.assertEqual(self.writes(), [])

    def test_a_refused_upload_leaves_nothing(self):
        for n in range(1, 10):
            self.floor.fail[('BEGIN', n)] = -77         # (a refusal of the Floor's own, every try)
        with self.assertRaises(PreviewRefused) as caught:
            self.start()
        self.assertTrue(str(caught.exception).startswith('Not previewed: '))
        self.assertEqual(self.floor.files, {})
        self.assertEqual(self.records(), [])
        self.assertIsNone(self.preview.current)

    def test_an_upload_that_timed_out_is_taken_off_again(self):
        for n in range(1, 10):
            self.floor.fail[('COMMIT', n)] = 'silent'
        with self.assertRaises(PreviewRefused):
            self.start()
        self.assertNotIn(128, {n for n, f in self.floor.files.items() if f['cid'] == self.cid()})
        self.assertEqual(self.records(), [])

    def test_no_link_says_why_and_changes_nothing(self):
        preview = StorePreview(self.live_store(ready=False), self.library, LITE_READY, self.memory)
        self.assertFalse(preview.offered)
        with self.assertRaises(PreviewRefused) as caught:
            preview.start(self.wav_file(1), LITE, self.status)
        self.assertIn('Nothing was changed', str(caught.exception))
        self.assertEqual(self.floor.log, [])

    def test_a_version_the_block_does_not_play_is_refused(self):
        with self.assertRaises(PreviewRefused):
            self.start(model='HD2_AmpNAMLite16')                           # (an A2 Lite capture on a Lite 16 block)
        with self.assertRaises(PreviewRefused):
            self.start(model='HD2_AmpNAMA2Full')                           # (no preview of the Full)
        self.assertEqual(self.floor.log, [])
        self.assertEqual(self.start(model='HD2_AmpNAMPedal', data=payload(words=627, seed=5)), 128)
        self.assertEqual(self.floor.files[128]['kind'], 3)

    def test_floors_without_such_a_store_are_not_its(self):
        self.assertFalse(StorePreview(self.live, self.library, FULL_ONLY, self.memory).target(LITE))
        self.assertTrue(self.preview.target(LITE))
        self.assertFalse(self.preview.target('HD2_AmpNAMA2Full'))


class EndTests(Harness):
    def test_restored_empties_the_number(self):
        self.start()
        self.join(self.preview.ended(128, self.cid().hex(), 'restored'))
        self.assertNotIn(128, self.floor.files)
        self.assertEqual(self.records(), [])
        self.assertIsNone(self.preview.current)

    def test_a_preset_change_waits_while_a_preset_plays_it(self):
        self.start()
        self.users[128] = 'Saved one'
        self.join(self.preview.ended(128, self.cid().hex(), 'detached'))
        self.assertIn(128, self.floor.files)                                # (a preset plays it: it stays, recorded)
        self.assertEqual(len(self.records()), 1)
        del self.users[128]
        self.join(self.preview.clean(delay=0))
        self.assertNotIn(128, self.floor.files)
        self.assertEqual(self.records(), [])

    def test_kept_makes_it_the_players(self):
        self.start()
        self.assertIsNone(self.preview.ended(128, self.cid().hex(), 'kept'))
        self.assertIn(128, self.floor.files)
        self.assertEqual(self.records(), [])
        self.assertEqual([e.idx for e in self.live.listing()[0]], [128])    # (now shown: the player's)

    def test_put_on_floor_promotes_it_without_a_second_upload(self):
        self.start()
        identity = self.library.add_data(json.dumps({'architecture': 'WaveNet', 'weights': [2.0], 'config': {}}).encode(),
                                         'K.nam', name='K')[0]
        self.assertTrue(self.preview.promotes('original'))
        self.assertFalse(self.preview.promotes('light16'))
        current = self.preview.current
        begins = self.floor.ops().count('BEGIN')
        words = self.preview.keep_on_floor(self.library, identity, current)
        self.preview.ended(128, current['cid'], 'kept')
        self.assertIn('Model 128', words)
        record = self.library.floor_record(store_key(identity, 'original'))
        self.assertEqual((record['state'], record['idx']), ('on-floor', 128))
        self.assertEqual(self.floor.ops().count('BEGIN'), begins)
        self.assertEqual(self.records(), [])

    def test_a_crash_leftover_is_emptied_at_the_next_start_only_while_it_matches(self):
        self.start(1)
        self.floor.put(127, b'\x7f' * 16, kind=2, layers=0)
        # (an earlier launch's record of 127 too, whose file was replaced since: not ours to delete)
        records = self.records() + [{'number': 127, 'cid': ('ab' * 16), 'kind': 2, 'layers': 0, 'variant': 'original'}]
        self.memory.set_store_previews(records)
        memory = FloorMemory(self.library.folder)                           # (the next start)
        preview = StorePreview(self.live_store(), self.library, LITE_READY, memory)
        self.assertEqual(len(preview.records), 2)
        self.join(preview.clean(delay=0))
        self.assertNotIn(128, self.floor.files)
        self.assertEqual(self.floor.files[127]['cid'], b'\x7f' * 16)
        self.assertEqual(floor_memory.store_previews(self.library.folder), [])

    def test_a_leftover_a_loaded_preset_plays_stays(self):
        self.start(1)
        self.users[128] = 'Loaded'
        preview = StorePreview(self.live_store(), self.library, LITE_READY, FloorMemory(self.library.folder))
        self.join(preview.clean(delay=0))
        self.assertIn(128, self.floor.files)
        self.assertEqual(len(self.records()), 1)

    def test_records_survive_a_memory_save_of_other_fields(self):
        self.start()
        self.memory.receive({'type': 'pickerSide', 'category': 'amp', 'value': 'guitar'})
        self.assertEqual(len(floor_memory.store_previews(self.library.folder)), 1)


class TonePreviewTests(unittest.TestCase):
    """TONE3000's play on a store-number block: the number first, then the block (tone_view.js faked)."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)

    def test_store_keeps_and_the_session_message(self):
        import tone_preview
        from tone_preview import TonePreview
        library = Library(self.tmp / 'lib')
        p = TonePreview(Mock(), str(self.tmp), 'unused', threading.Event(), Mock(), library=library, floor=LITE_READY)
        self.assertTrue(p.store_keeps())                    # (no store preview this launch: Select Tone keeps, as before)
        p.store_preview = Mock(offered=True)
        self.assertFalse(p.store_keeps())
        p.store_preview.offered = False
        self.assertTrue(p.store_keeps())
        p.receive({'type': 'storePreviewEnded', 'number': 128, 'cid': 'ab' * 16, 'state': 'restored'})
        p.store_preview.ended.assert_called_once_with(128, 'ab' * 16, 'restored')
        q = TonePreview(Mock(), str(self.tmp), 'unused', threading.Event(), Mock(), library=library, floor=FULL_ONLY)
        self.assertFalse(q.store_keeps())
        self.assertIsNone(q.store_preview)
        self.assertTrue(tone_preview.STORE_KEPT_WORDS.startswith('In your NAM library on this PC.'))


class SessionTests(unittest.TestCase):
    """A whole TONE3000 session (test_tone_store_keep's harness) with a store preview in place."""

    def setUp(self):
        import test_tone_store_keep as keep
        self.keep = keep
        self.case = keep.StoreKeepTests('test_select_keeps_it_in_the_library_and_writes_nothing')
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def make(self, floor=LITE_READY, offered=True):
        p, browser = self.case.make(floor)
        store = Mock(offered=offered)
        store.target.side_effect = lambda model: floor is LITE_READY and model == LITE
        store.start.return_value = 128
        store.current = {'number': 128, 'cid': 'cd' * 16, 'variant': 'original', 'kind': 2, 'layers': 0}
        store.promotes.side_effect = lambda variant: variant == 'original'
        store.keep_on_floor.return_value = 'Put on Floor: Model 128.'
        p.store_preview = store
        p.command = Mock(return_value={'slot': 128, 'store': True, 'freeSlots': []})
        return p, browser, store

    def test_select_previews_from_the_borrowed_number(self):
        p, browser, store = self.make()
        self.case.run_session(p, browser)
        store.start.assert_called_once()
        calls = [c for c in p.command.call_args_list if c.args[1] == 'audition']
        self.assertEqual(len(calls), 1)
        self.assertEqual((calls[0].kwargs['store'], calls[0].kwargs['cid']), (128, 'cd' * 16))
        self.assertTrue(any('Model 128 of the Floor’s capture store' in s['text'] for s in browser.statuses()))

    def test_a_second_tone_keeps_its_card_when_the_first_ones_end_arrives_late(self):
        # (Floor run 2026-12-17: tone A, then tone B: the store preview ends A first, end_previous; that end's message
        # was handled after B played and took B's card away: a lone Preview and both under "Heard this session")
        p, browser, store = self.make()
        played = []

        def command(session, action, **kw):
            if action == 'audition':
                played.append(kw)
                if len(played) == 2:                    # (A ended before B played: the session counts it at once...)
                    p.navigation_state = dict(p.navigation_state, ends=1, preview=True)
                    # (...and its message, preview false then, reaches the actions after B played, before what follows)
                    rest = []
                    while not browser.actions.empty():
                        rest.append(browser.actions.get_nowait())
                    browser.actions.put({'navigation': dict(p.navigation_state, ends=1, preview=False)})
                    for action in rest:
                        browser.actions.put(action)
            return {'slot': 128, 'store': True, 'freeSlots': []}
        p.command = Mock(side_effect=command)
        self.case.run_session(p, browser, ((11, 'token'), None))
        self.assertEqual(len(played), 2)
        tray = self.case.trays[-1]
        playing = [i for i in tray['tray'] if i['state'] == 'ready' and i['trial'] == tray['trial']]
        self.assertEqual([i['name'] for i in playing], ['Other – Lead'])     # (B's card stays)

    def test_a_real_end_still_ends_the_card(self):
        # (Stop after the tone played: the session's state and its message both say nothing plays)
        p, browser, store = self.make()
        p.command = Mock(return_value={'slot': 128, 'store': True, 'freeSlots': []})
        p.navigation_state = dict(p.navigation_state, preview=False)
        self.case.run_session(p, browser, {'navigation': dict(p.navigation_state, ends=1, preview=False)})
        tray = self.case.trays[-1]
        self.assertEqual([i for i in tray['tray'] if i['state'] == 'ready' and i['trial'] == tray['trial']], [])

    def test_an_optimized_blocks_question_is_asked_in_the_tray_and_answered_there(self):
        # (Floor run 2026-12-17: no native dialog; the tray shows the question, the tone plays once it is answered)
        import nam_modes
        p, browser, store = self.make()
        p.navigation_state = dict(p.navigation_state, blockModel='HD2_AmpNAMLite16')
        p.optimized_target = lambda: 'HD2_AmpNAMLite16'
        p.full_target = lambda: False
        with patch.object(nam_modes, 'choose_optimized', side_effect=AssertionError('no native dialog')), \
             patch.object(nam_modes, 'cached_mode', return_value=None), patch('tone_preview.read_url', return_value=b'{}'):
            self.case.run_session(p, browser, 'choose:as-lite')
        asked = [t['question'] for t in self.case.trays if t.get('question')]
        self.assertTrue(asked)
        self.assertEqual(asked[0]['heading'], 'This is a NAM Lite 16 block')
        self.assertEqual([c['key'] for c in asked[0]['choices']], ['as-lite', '16-quick', '16-standard', '14-standard'])
        calls = [c for c in p.command.call_args_list if c.args[1] == 'audition']
        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0].kwargs.get('asLite'))
        self.assertIsNone(self.case.trays[-1]['question'])

    def test_cancel_in_the_tray_plays_nothing(self):
        import nam_modes
        p, browser, store = self.make()
        p.optimized_target = lambda: 'HD2_AmpNAMPedal'
        p.full_target = lambda: False
        with patch.object(nam_modes, 'choose_optimized', side_effect=AssertionError('no native dialog')), \
             patch.object(nam_modes, 'cached_mode', return_value=None), patch('tone_preview.read_url', return_value=b'{}'):
            self.case.run_session(p, browser, 'choose:cancel')
        self.assertEqual([c for c in p.command.call_args_list if c.args[1] == 'audition'], [])
        self.assertIsNone(self.case.trays[-1]['question'])

    def test_play_again_plays_an_earlier_tone_once_in_the_tray(self):
        p, browser, store = self.make()
        p.command = Mock(return_value={'slot': 128, 'store': True, 'freeSlots': []})
        self.case.run_session(p, browser, ((11, 'token'), None), 'again:10:20')
        tray = self.case.trays[-1]
        self.assertEqual(sorted(i['key'] for i in tray['tray']), ['10:20', '11:21'])          # (no second row for 10:20)
        self.assertEqual([i['key'] for i in tray['tray'] if i['trial'] == tray['trial']], ['10:20'])

    def test_a_refused_number_says_why_and_auditions_nothing(self):
        p, browser, store = self.make()
        store.start.side_effect = PreviewRefused('Not previewed: the Floor’s capture store has no free number for it. '
                                                 'Nothing was changed.')
        self.case.run_session(p, browser)
        self.assertEqual([c for c in p.command.call_args_list if c.args[1] == 'audition'], [])
        self.assertTrue(any('no free number' in s['text'] for s in browser.statuses()))

    def test_a_refused_block_change_gives_the_number_back(self):
        p, browser, store = self.make()
        p.command = Mock(return_value={'error': 'HX Edit did not confirm Model 128 on the block.', 'storeFree': True})
        self.case.run_session(p, browser)
        store.unplayed.assert_called_once_with(128)

    def test_put_on_floor_of_the_same_version_keeps_the_number(self):
        p, browser, store = self.make()
        clicks, _ = self.case.run_session(p, browser, 'put:1:original')
        self.assertEqual(clicks, [])                                         # (no second upload)
        self.assertIn('storeKeep', [c.args[1] for c in p.command.call_args_list])
        store.keep_on_floor.assert_called_once()

    def test_put_on_floor_of_another_version_sends_it(self):
        p, browser, store = self.make()
        clicks, _ = self.case.run_session(p, browser, 'put:1:light16')
        self.assertNotIn('storeKeep', [c.args[1] for c in p.command.call_args_list])
        store.keep_on_floor.assert_not_called()

    def test_without_the_link_select_keeps_as_before(self):
        p, browser, store = self.make(offered=False)
        self.case.run_session(p, browser)
        store.start.assert_not_called()
        p.command.assert_not_called()

    def test_a_floor_without_a_store_previews_in_128_as_before(self):
        p, browser, store = self.make(floor=FULL_ONLY)
        p.command = Mock(return_value={'slot': 128, 'freeSlots': [12]})
        self.case.run_session(p, browser)
        store.start.assert_not_called()
        calls = [c for c in p.command.call_args_list if c.args[1] == 'audition']
        self.assertEqual(len(calls), 1)
        self.assertNotIn('store', calls[0].kwargs)


class ScriptSourceTests(unittest.TestCase):
    """tone_view.js: the block goes back before the number is given back, and a store preview never touches User IR 128."""

    def setUp(self):
        self.view = (SRC / 'tone_view.js').read_text(encoding='utf-8')

    def body(self, name):
        start = self.view.index(f'  function {name}(')
        return self.view[start:self.view.index('\n  }\n', start)]

    def test_the_end_puts_the_block_back_then_says_so(self):
        body = self.body('restoreStorePreview')
        self.assertLess(body.index('targetBinding.setIndex(transfer.editor, transfer.dsp, transfer.block, origin.slot)'),
                        body.rindex("return ended('restored')"))
        self.assertIn("if (storeSlotNow(transfer) === transfer.slot) {", body)      # (only once it is off the number)
        self.assertIn("return ended('kept'", body)                                     # (a saved preset keeps it)
        self.assertIn("if (active.context !== contextVersion) return ended('detached');", body)

    def test_the_audition_touches_the_model_only(self):
        body = self.body('auditionStore')
        self.assertNotIn('importPreview', body)
        self.assertNotIn('clearPreview', body)
        self.assertIn('targetBinding.setIndex(editor, dsp, name, number)', body)
        self.assertIn("if (active.transfer || active.pendingTransfer || active.orphanTransfer)", body)

    def test_routing(self):
        self.assertIn("if (Number.isInteger(request.store)) return auditionStore(request);", self.view)
        self.assertIn("if (transfer.store) return restoreStorePreview(request, completed, retained);", self.view)
        self.assertIn("['close', 'end', 'bind', 'autoEnd', 'storeRestore']", self.view)
        launcher = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("'storePreviewEnded', 'storePreviewAsLite'}", launcher)
        self.assertIn('preview.store_preview.clean()', launcher)

    def test_the_script_parses(self):
        import shutil
        import subprocess
        node = shutil.which('node')
        if not node:
            self.skipTest('no node')
        run = subprocess.run([node, '--check', str(SRC / 'tone_view.js')], capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)


if __name__ == '__main__':
    unittest.main()
