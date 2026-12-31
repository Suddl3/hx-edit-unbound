"""One amp, one number: the review's fifteen faults (2026-12-16), one test each (or more), written before each fix.
Through the simulated store and a fake HX Edit script; no device, no HX Edit."""
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

import floor_amps
import floor_capture_store as fcs
from floor_capture_store import StoreClient, StoreResult
import floor_lite_migration as mig
import floor_store_live as live
from floor_store_live import AmpSender, LiveStore
import nam_library
from nam_library import Library
import tone_preview
import workbench

from test_amp_page import NODE, amp, amp_js
from test_amp_store_sim import begin  # noqa: F401
from test_floor_amps import AMPS, FIRMWARE, convert, give, set_record
from test_floor_capture_store import FakeFloor
from test_floor_store_live import FakeScript
from test_floor_store_queue import add

SRC = Path(workbench.__file__).parent


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a, self.b = add(self.library, 1), add(self.library, 2)
        give(self.library, self.a, 'light16', 'light14', gear='amp')
        give(self.library, self.b, gear='amp')
        for name, value in (('full_capable', lambda path: True),):
            patcher = patch.object(nam_library, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = patch.object(floor_amps, 'default_convert', lambda library, i, v, timeout=None: convert()(i, v))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.floor = FakeFloor(versions=True)
        self.script = FakeScript(self.floor)
        self.users = {'state': 'known', 'presets': [], 'beside': 0}
        self.failing = {}                      # (step -> status: that step's session answers it instead of running)

    def exports(self, name, *args):
        if name == 'floor_store_status':
            return {'ready': True}
        if name == 'floor_store_pause':
            return True
        if name == 'floor_store_users':
            return self.users
        return self.script(*args)

    def store(self, ready=True):
        store = LiveStore(self.exports)
        if ready:
            store.note({'type': 'floorStoreLive', 'event': 'ready'})
        return store

    def click(self, request, identity=None):
        said, came = [], []
        sender = AmpSender(self.store())
        real = sender._step

        def step(library, item, firmware):
            if item['step'] in self.failing:       # (that step's session comes back with this status)
                return StoreResult(False, self.failing[item['step']], 'it did not go'), None
            return real(library, item, firmware)
        sender._step = step
        kw = {'outcome': came.append} if 'outcome' in sender.click.__code__.co_varnames else {}
        thread = sender.click(self.library, identity or self.a, request, FIRMWARE, said.append, **kw)
        thread.join(60)
        self.assertFalse(thread.is_alive())
        return said[-1], (came[-1] if came else None)

    def client(self):
        return StoreClient(self.floor, AMPS, token=iter(range(1, 10000)).__next__, time_cap=None)

    def run_queue(self):
        client = self.client()
        return [(item['step'], floor_amps.run_step(client, self.library, item, convert=convert(), requeue=False))
                for item in floor_amps.amp_queue(self.library)]

    def record(self, identity=None):
        return self.library.amp_record(identity or self.a)


class SendToAnotherNumberTests(Base):
    """1. A send to a number other than the amp's own is a move: the same refusal as Change number."""

    def test_a_send_that_moves_is_refused_while_a_preset_plays_the_old_number(self):
        self.click({'do': 'send', 'num': 5, 'variants': ['original']})
        self.users = {'state': 'known', 'presets': ['031 Clean Verse'], 'beside': 0}
        before = dict(self.floor.region)
        words, came = self.click({'do': 'send', 'num': 6, 'variants': ['light16']})
        self.assertEqual(words, live.AMP_USED.format(n=5, who='031 Clean Verse'))
        self.assertEqual(self.floor.region, before)
        self.assertEqual(self.record()['num'], 5)
        self.assertFalse(came and came['ok'])

    def test_a_send_to_its_own_number_asks_nobody(self):
        self.click({'do': 'send', 'num': 5, 'variants': ['original']})
        self.users = {'state': 'known', 'presets': ['031 Clean Verse'], 'beside': 0}
        words, came = self.click({'do': 'send', 'num': 5, 'variants': ['light16']})
        self.assertEqual(words, 'Sent to the Floor: number 5')
        self.assertTrue(came['ok'])


def set_full(library, identity, number):
    """A row's Full on the Floor at `number` from v0.10.0, as the LIST left its record."""
    library.record_floor_result(identity, 'done', state='on-floor', idx=number)


class QueuedTests(Base):
    """2. Without HX Edit's link: as Remove from Floor (floor_store_live.click): with a LiveStore whose script is not in
    place the presets are asked first all the same; with none, nothing can be asked and it is queued."""

    def queued(self, request, store):
        said, came = [], []
        thread = live.amp_queued(store, self.library, self.a, request, FIRMWARE, said.append, came.append)
        thread.join(60)
        return said[-1], came[-1]

    def setUp(self):
        super().setUp()
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_queue()
        self.users = {'state': 'known', 'presets': ['031 Clean Verse'], 'beside': 0}

    def test_move_off_and_a_moving_send_are_asked_first(self):
        for request in ({'do': 'move', 'num': 6}, {'do': 'off'}, {'do': 'send', 'num': 7, 'variants': ['light16']}):
            words, came = self.queued(request, self.store(ready=False))
            self.assertEqual(words, live.AMP_USED.format(n=5, who='031 Clean Verse'), request)
            self.assertFalse(came and came['ok'])
            self.assertEqual(self.record()['todo'], {}, request)
            self.assertEqual(self.record()['num'], 5)

    def test_a_full_that_has_to_come_off_another_number_is_asked_first(self):
        set_full(self.library, self.a, 40)
        words, came = self.queued({'do': 'send', 'num': 5, 'variants': ['full']}, self.store(ready=False))
        stays = live.AMP_FULL_STAYS.format(n=40, why=live.AMP_USED.format(n=40, who='031 Clean Verse'))
        self.assertEqual((words, came['ok'], self.record()['todo']), (stays, False, {}))
        words, came = self.queued({'do': 'send', 'num': 5, 'variants': ['light16', 'full']}, self.store(ready=False))
        self.assertEqual((words, self.record()['todo']['send']), (f'{live.AMP_WAITING}. {stays}', ['light16']))

    def test_without_any_live_store_it_is_queued_as_remove_from_floor_is(self):
        words, came = self.queued({'do': 'off'}, None)
        self.assertEqual(words, live.AMP_WAITING)
        self.assertEqual((came['ok'], came['queued']), (True, True))
        self.assertEqual(self.record()['todo']['off'], 5)

    def test_the_launcher_uses_it(self):
        source = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        handler = source[source.index('            def amp_action('):source.index('            def workbench_action(')]
        self.assertIn('floor_store_live.amp_queued(live_store, library, identity, asked, FLOOR_SEEN, workbench.notice, outcome)',
                      handler)
        self.assertNotIn('floor_amps.change_number(', handler)


class FailedClearOrOffTests(Base):
    """3. and 4. A clear or off that fails for any reason stops the click, is said, and leaves the amp as before."""

    def test_a_failed_off_is_said_and_not_taken_off(self):
        self.click({'do': 'send', 'num': 5, 'variants': ['original']})
        self.failing = {'off': 'failed'}
        words, came = self.click({'do': 'off'})
        self.assertTrue(words.startswith('Not taken off number 5'), words)
        self.assertFalse(came and came['ok'])
        self.assertEqual(self.record()['num'], 5)
        self.assertEqual(self.record()['versions']['original']['state'], 'on-floor')

    def test_a_failed_clear_stops_the_sends(self):
        floor_amps.queue_send(self.library, self.b, 7, ['original'])
        self.run_queue()
        self.failing = {'clear': 'failed'}
        words, came = self.click({'do': 'send', 'num': 7, 'variants': ['original'], 'replace': True})
        self.assertTrue(words.startswith('Nothing was sent'), words)
        self.assertFalse(came and came['ok'])
        self.assertEqual({f['amp'] for f in self.floor.region.values()}, {floor_amps.amp_id(self.b)})
        self.assertIsNone(self.record())
        self.assertEqual(self.record(self.b)['num'], 7)

    def test_a_move_whose_off_fails_never_happened(self):
        self.click({'do': 'send', 'num': 5, 'variants': ['original', 'light16']})
        before = self.record()
        self.failing = {'off': 'failed'}
        words, came = self.click({'do': 'move', 'num': 6})
        self.assertTrue(words.startswith('Nothing was sent'), words)
        self.assertEqual(self.record(), before)
        self.assertEqual(sorted(self.floor.region), [(5, 1), (5, 2)])
        self.assertEqual(floor_amps.amp_queue(self.library), [])

    def test_a_queued_send_waits_for_its_off(self):
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_queue()
        floor_amps.change_number(self.library, self.a, 6)
        send = next(item for item in floor_amps.amp_queue(self.library) if item['action'] == 'send')
        result = floor_amps.run_step(self.client(), self.library, send, convert=convert(), requeue=True)
        self.assertEqual(result.status, 'stopped')
        self.assertEqual(sorted(self.floor.region), [(5, 1)])


class NotMadeHereTests(Base):
    """5. A version on the Floor that this PC did not make (from another PC) is never dropped by a move."""

    def test_the_move_is_refused_naming_it(self):
        floor_amps.queue_send(self.library, self.b, 5, ['original'])
        self.run_queue()
        raw, meta = convert()(self.b, 'light16')
        self.client().upload_version(raw, meta, 5, floor_amps.amp_id(self.b))
        floor_amps.reconcile(self.library, self.client().summary().data)
        self.assertIn('light16', self.record(self.b)['versions'])
        before = self.record(self.b)
        ok, words = floor_amps.change_number(self.library, self.b, 9)
        self.assertFalse(ok)
        self.assertIn('Lite 16', words)
        self.assertEqual(self.record(self.b), before)


class OldOwnerTests(Base):
    """6. A migrated v0.10.0 amp whose file n is replaced no longer claims the number."""

    def test_the_replaced_owner_forgets_its_number(self):
        cid = b'\x20' * 16
        self.floor.put_file(20, cid, 'original')
        set_record(self.library, self.b, 'floorLite', {'original': {'state': 'on-floor', 'idx': 20, 'cid': cid.hex()}})
        floor_amps.migrate(self.library)
        self.assertEqual(self.record(self.b)['num'], 20)
        floor_amps.queue_send(self.library, self.a, 20, ['light16'], replace=True)
        self.assertTrue(all(r.ok for _, r in self.run_queue()))
        self.assertNotIn(20, self.floor.files)
        self.assertIsNone(floor_amps.number_of(self.library.entries()[self.b]))
        numbers = floor_amps.amps_view(self.library, FIRMWARE, self.client().summary().data, self.client().list().data)['numbers']
        self.assertEqual(numbers['20']['id'], self.a)


class FileNTests(Base):
    """7. A capture at file n that is not this amp's is refused without replace."""

    def test_an_unknown_capture_at_file_n_is_refused(self):
        self.floor.put_file(12, b'\x33' * 16, 'original', name='Someone else')
        floor_amps.queue_send(self.library, self.a, 12, ['light16'])
        (step, result), = self.run_queue()
        self.assertEqual(result.status, 'other-amp')
        self.assertEqual(self.floor.region, {})
        floor_amps.queue_send(self.library, self.a, 12, ['light16'], replace=True)
        self.assertTrue(all(r.ok for _, r in self.run_queue()))
        self.assertNotIn(12, self.floor.files)


class ReconcileTests(Base):
    """8. A record whose number holds nothing of it, while SUMMARY has the amp elsewhere, takes that number."""

    def test_it_takes_the_number_summary_shows(self):
        floor_amps.queue_send(self.library, self.a, 5, ['original'])
        self.run_queue()
        self.floor.region = {(8, k): f for (n, k), f in self.floor.region.items()}     # (moved from another PC)
        floor_amps.reconcile(self.library, self.client().summary().data)
        self.assertEqual(self.record()['num'], 8)
        self.assertEqual(self.record()['versions']['original']['state'], 'on-floor')


class MadeAgainTests(Base):
    """9. A version made again after it was sent is to send again, into its own slot."""

    def test_it_is_shown_to_send_and_replaces_its_slot(self):
        floor_amps.queue_send(self.library, self.a, 5, ['light16'])
        self.run_queue()
        with self.library.lock:
            entries = self.library._read(for_write=True)
            nam_library._mark_older(entries[self.a], 'light16')
            self.library._write(entries)
        view = floor_amps.amps_view(self.library, FIRMWARE)['rows'][self.a]['versions']['light16']
        self.assertEqual(view['state'], 'pc')
        floor_amps.queue_send(self.library, self.a, 5, ['light16'])
        with patch.object(floor_amps, 'default_convert', lambda library, i, v, timeout=None: convert(seed=1)(i, v)):
            client = self.client()
            results = [floor_amps.run_step(client, self.library, item, requeue=False) for item in floor_amps.amp_queue(self.library)]
        self.assertTrue(all(r.ok for r in results), results)
        self.assertEqual(self.floor.region[(5, 2)]['cid'], convert(seed=1)(self.a, 'light16')[1]['cid'])
        view = floor_amps.amps_view(self.library, FIRMWARE)['rows'][self.a]['versions']['light16']
        self.assertEqual(view['state'], 'floor')


class KeptTests(Base):
    """10. The next free number skips the numbers the Lite migration still needs."""

    def test_next_free_skips_kept(self):
        amps = floor_amps.amps_view(self.library, FIRMWARE)
        self.assertEqual(amps['nextFree'], 1)
        self.assertEqual(workbench.amps_with_store(amps, None, {1: None, 2: None}, {})['nextFree'], 3)


class OlderWaysTests(Base):
    """11. A number that holds only an amp's versions is taken for every older way of sending."""

    def setUp(self):
        super().setUp()
        floor_amps.queue_send(self.library, self.a, 1, ['original'])
        self.run_queue()

    def test_a_fresh_send_skips_it(self):
        at, why = fcs.amps_fresh_number(self.client())
        self.assertEqual((at, why), (2, None))

    def test_the_old_queued_send_skips_it(self):
        # (the v0.10.0 way: Put on Floor in the library queues one version; on a version Floor it never lands on a
        # number that holds only an amp's versions)
        from test_lite_store_library import payload, wav
        path = Path(tempfile.mkdtemp()) / 'p.wav'
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        path.write_bytes(wav(payload(words=627, seed=4)))
        give(self.library, self.b, gear='pedal')
        self.library.add_version(self.b, 'pedal', path)
        key = nam_library.store_key(self.b, 'pedal')
        self.assertTrue(fcs.queue_capture_action(self.library, key, 'send', FIRMWARE)[0])
        report = fcs.run_store_session(FIRMWARE, self.library, firmware_tools=None, transport=self.floor)
        self.assertEqual(dict((k, st) for k, _, st in report.results)[key], 'ok')
        self.assertEqual(sorted(self.floor.files), [2])
        self.assertEqual(self.library.floor_record(key)['idx'], 2)

    def test_summary_not_readable_refuses(self):
        client = self.client()
        with patch.object(client, 'summary', lambda: StoreResult(False, 'failed', 'no')):
            self.assertEqual(fcs.amps_fresh_number(client), (None, fcs.AMPS_UNREAD))

    def test_the_tone3000_card_offers_the_next_free(self):
        store = self.store()
        store.summary = self.client().summary().data
        view = tone_preview.card_floor_store(FIRMWARE, store, self.client().list().data, self.library)
        self.assertEqual(view['nextFree'], 2)
        store.summary = None
        self.assertIsNone(tone_preview.card_floor_store(FIRMWARE, store, self.client().list().data, self.library)['nextFree'])

    def test_the_migration_plan_does_not_send_onto_it(self):
        from test_lite_store_library import payload
        slots = {1: ('IR 1', payload(seed=1)), 2: ('IR 2', payload(seed=2))}
        plan = mig.plan(slots, self.client().list().data, store=AMPS, firmware=FIRMWARE, amps_at={1}, move_fulls=False)
        self.assertEqual([(r.slot, r.action) for r in plan.rows], [(1, 'blocked'), (2, 'send')])
        self.assertIn('holds an amp', plan.rows[0].why)
        source = (SRC / 'lite_migration_ui.py').read_text(encoding='utf-8')
        self.assertIn('amps_at = set(summary.data)', source)

    def test_the_floor_slots_tab_counts_it(self):
        listed = self.client().list().data
        slots = workbench.store_slots_view(AMPS, listed, 'live', self.library.entries())
        amps = floor_amps.amps_view(self.library, FIRMWARE, self.client().summary().data, listed)
        workbench.amps_with_store(amps, slots, {}, self.library.entries())
        self.assertEqual([(s['idx'], s.get('versions')) for s in slots['slots']], [(1, True)])
        self.assertEqual((slots['used'], slots['nextFree']), (1, 2))

    def test_without_the_region_nothing_changes(self):
        self.assertFalse(getattr(fcs, 'V010', None) and fcs.V010.amps)
        from test_floor_amps import V010
        floor = FakeFloor()
        client = StoreClient(floor, V010, token=iter(range(1, 100)).__next__, time_cap=None)
        self.assertFalse(getattr(client.store, 'amps', False))


@unittest.skipUnless(NODE, 'node is not installed')
class PageTests(unittest.TestCase):
    """12.-15. The send dialog and the picker."""

    def verdict(self, row, variants, said):
        return amp_js(f'ampVerdict(ampOutcome({json.dumps(row)}, {json.dumps(variants)}), {json.dumps(said)})')

    def test_done_only_when_every_version_arrived_and_the_launcher_said_so(self):
        row = amp(5, original='floor', light16='pc')
        self.assertEqual(self.verdict(row, ['original', 'light16'], None)['kind'], 'working')
        self.assertEqual(self.verdict(row, ['original', 'light16'], {'ok': False, 'words': 'x'})['kind'], 'stopped')
        nothing = self.verdict(amp(5, original='pc'), ['original'], {'ok': False, 'words': 'Model 5 is used by 031'})
        self.assertEqual(nothing, {'kind': 'nothing', 'words': 'Model 5 is used by 031.'})
        self.assertEqual(self.verdict(amp(5, original='floor'), ['original'], {'ok': True})['kind'], 'done')
        self.assertEqual(self.verdict(amp(5, original='going'), ['original'], {'ok': True, 'queued': True})['kind'], 'waiting')

    def test_the_dialog_takes_the_launchers_answer(self):
        source = (SRC / 'amp_send.js').read_text(encoding='utf-8')
        page = (SRC / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("message.kind === 'ampDone'", page)
        self.assertNotIn('2500', source)                        # (no time guess)
        self.assertIn('ampSendNow(d.row, n, left, replaceAgain)', source)      # 13
        self.assertIn('ampSendNow(d.row, n, d.variants, replaceAgain)', source)
        self.assertIn("'Replace and send '", source)
        self.assertIn('ampUsers = {};', source)                 # 14
        self.assertIn('delete ampUsers[m]', source)

    def test_chips_count_the_tiles(self):
        got = amp_js('ampChipCounts([{k: "NAM Amp"}, {k: "NAM Amp"}, {k: "NAM Pedal"}], ["", "NAM Amp", "NAM Pedal", "NAM IR"], r => r.k)')
        self.assertEqual(got, [3, 2, 1, 0])
        page = (SRC / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn('ampPickerCards(block, cards, pickQuery, top.seg)', page)


class StoppedPartOfTheWayOffTests(Base):
    """After the review: a clear or off that stops after it began may have taken some versions off already, so the page
    must not say nothing changed (outcome touched); and a click that breaks still tells the dialog it is over."""

    def test_a_replace_that_stops_after_one_version_came_off_says_the_floor_may_have_changed(self):
        self.click({'do': 'send', 'num': 7, 'variants': ['original', 'full']}, self.b)
        self.assertEqual((sorted(self.floor.region), sorted(self.floor.files)), ([(7, 1)], [7]))
        done = len(self.floor.params('DELETE'))
        self.floor.fail.update({('DELETE', done + n): -65 for n in range(2, 6)})
        words, came = self.click({'do': 'send', 'num': 7, 'variants': ['original'], 'replace': True})
        self.assertEqual(len(self.floor.region) + len(self.floor.files), 1)     # (one of the old amp's two is off)
        self.assertFalse(came['ok'])
        self.assertTrue(came['touched'])

    def test_a_refusal_touched_nothing(self):
        self.click({'do': 'send', 'num': 5, 'variants': ['original']})
        self.users = {'state': 'known', 'presets': ['031 Clean Verse'], 'beside': 0}
        _, came = self.click({'do': 'send', 'num': 6, 'variants': ['light16']})
        self.assertEqual((came['ok'], came['touched']), (False, False))

    def test_a_click_that_breaks_still_ends_the_dialog(self):
        came, said = [], []
        sender = AmpSender(self.store())
        sender._click = lambda *args: (_ for _ in ()).throw(OSError('the catalog is locked'))
        sender.click(self.library, self.a, {'do': 'send', 'num': 5, 'variants': ['original']}, FIRMWARE, said.append,
                     outcome=came.append).join(10)
        self.assertEqual([(c['ok'], c['words']) for c in came], [(False, 'Library: the catalog is locked')])

    def test_a_queued_click_that_breaks_still_ends_the_dialog(self):
        came, said = [], []
        with patch.object(floor_amps, 'queue_send', side_effect=OSError('the catalog is locked')):
            live.amp_queued(None, self.library, self.a, {'do': 'send', 'num': 5, 'variants': ['original']}, FIRMWARE,
                            said.append, came.append).join(10)
        self.assertEqual([(c['ok'], c['words']) for c in came], [(False, 'Library: the catalog is locked')])

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_page_says_nothing_changed_only_when_nothing_was_touched(self):
        self.assertEqual(amp_js("ampNothingWords(7, 'Goldline', false)"),
                         'Nothing on the Floor changed: number 7 still plays Goldline.')
        self.assertEqual(amp_js("ampNothingWords(6, '', false)"), 'Nothing on the Floor changed.')
        touched = amp_js("ampNothingWords(7, 'Goldline', true)")
        self.assertIn('may already be off', touched)
        self.assertNotIn('changed', touched)


if __name__ == '__main__':
    unittest.main()
