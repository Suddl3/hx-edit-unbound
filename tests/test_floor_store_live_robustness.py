"""floor_store_live: the hold and the discovery pause, a live failure is seen and never
left queued, a short or unreadable LIST is a failed read and changes nothing, a call that never comes back, the
session's budget holds one HX Edit timeout and a second attempt. No device, no HX Edit; the captures are made up."""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_capture_store as fcs  # noqa: E402
from floor_capture_store import P, R, StoreClient, StoreEntry  # noqa: E402
import floor_store_live as live  # noqa: E402
from floor_store_live import LiveStore, LiveTransport  # noqa: E402
from nam_library import Library, floor_cid  # noqa: E402

from test_floor_capture_store import STORE, FakeFloor, capture  # noqa: E402
from test_floor_store_queue import add, converter  # noqa: E402
from test_floor_store_live import READY, FakeScript  # noqa: E402

NODE = shutil.which('node')


class BinDropped(FakeFloor):
    """A Floor whose LIST reaches us through HX Edit without its binary fields (the risk: the firmware sends cid
    and name as bin, and HX Edit's variant may not carry them). drop: 'cid' | 'name' | 'short' (the last entry left
    out of a page, the total kept)."""

    def __init__(self, drop='cid', **kw):
        super().__init__(**kw)
        self.drop = drop

    def do_list(self, params):
        result = super().do_list(params)
        entries = result[R['entries']]
        if self.drop == 'short':
            result[R['entries']] = entries[:-1]
        else:
            for entry in entries:
                entry.pop(R[self.drop], None)
        return result


def ops(floor, name):
    return [op for op in floor.all_ops() if op == name]


class ShortListTests(unittest.TestCase):
    """StoreClient and the catalog."""

    def stored(self, floor, n=2):
        for i in range(1, n + 1):
            raw, meta = capture(i)
            self.assertTrue(StoreClient(floor, STORE, token=iter(range(1, 100)).__next__).upload(raw, meta).ok)

    def test_a_list_with_entries_without_id_or_name_is_a_failed_read(self):
        for drop in ('cid', 'name', 'short'):
            with self.subTest(drop=drop):
                floor = BinDropped(drop)
                self.stored(floor)
                result = StoreClient(floor, STORE).list()
                self.assertFalse(result.ok)
                self.assertEqual((result.status, result.message), ('list-incomplete', fcs.LIST_INCOMPLETE_MESSAGE))

    def test_a_whole_list_says_its_total_and_a_damaged_entry_with_no_name_is_whole(self):
        floor = FakeFloor()
        self.stored(floor)
        floor.files[1]['name'] = ''                     # (a damaged file's: cid of zeros, an empty name)
        listed = StoreClient(floor, STORE).list()
        self.assertTrue(listed.ok, listed)
        self.assertEqual((len(listed.data), listed.data.total), (2, 2))

    def test_a_stored_capture_whose_confirming_list_is_short_is_stored_not_failed_and_not_sent_twice(self):
        floor = BinDropped('cid')
        raw, meta = capture(3)
        result = StoreClient(LiveTransport(FakeScript(floor)), STORE, token=iter(range(1, 100)).__next__).upload(raw, meta)
        self.assertTrue(result.ok, result)
        self.assertTrue(result.unconfirmed)
        self.assertEqual((result.idx, result.message), (1, 'Model 1'))
        self.assertIn(fcs.STORED_LIST_UNREADABLE, result.detail)
        self.assertEqual(len(ops(floor, 'BEGIN')), 1)
        self.assertEqual(floor.gate_log()[-1], 0)

    def test_a_lost_commit_reply_with_a_short_list_is_not_tried_again(self):
        floor = BinDropped('cid', fail={('COMMIT', 1): 'lost'})
        raw, meta = capture(4)
        result = StoreClient(floor, STORE, token=iter(range(1, 100)).__next__).upload(raw, meta)
        self.assertFalse(result.ok)
        self.assertEqual(len(ops(floor, 'BEGIN')), 1)                    # (a second BEGIN could store a second copy)

    def test_a_remove_with_a_short_list_is_not_absent(self):
        floor = BinDropped('cid')
        self.stored(floor, 1)
        result = StoreClient(floor, STORE).delete(capture(1)[1]['cid'])
        self.assertFalse(result.ok)
        self.assertEqual(result.status, 'list-incomplete')
        self.assertEqual(len(floor.files), 1)
        self.assertEqual(ops(floor, 'DELETE'), [])

    def test_the_catalog_is_not_reconciled_from_a_short_list(self):
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder, 'lib'))
            a, b = add(library, 1), add(library, 2)
            whole = fcs.Listing([StoreEntry(idx=1, cid=floor_cid(a)), StoreEntry(idx=2, cid=floor_cid(b))])
            whole.total = 2
            self.assertEqual(library.reconcile_floor_list(whole), 2)
            library.queue_floor_action(b, 'remove')
            short = fcs.Listing([StoreEntry(idx=1, cid=floor_cid(a))])
            short.total = 2
            self.assertEqual(library.reconcile_floor_list(short), 0)
            self.assertEqual(library.entries()[b]['floorStore']['state'], 'on-floor')     # the mark stays
            self.assertEqual(library.entries()[b]['floorStore']['queued'], 'remove')      # the remove is not "done"
            bad = [StoreEntry(idx=1, cid=b'')]
            self.assertEqual(library.reconcile_floor_list(bad), 0)
            self.assertEqual(library.entries()[a]['floorStore']['state'], 'on-floor')


class EncodeFails(FakeScript):
    """HX Edit's encoder cannot write the Floor's answer to a LIST back (a bin value it does not carry): the script says
    {rc: 0, nil: true, why: encode}."""

    def __call__(self, packed):
        import msgpack
        params = msgpack.unpackb(bytes.fromhex(packed), raw=True, strict_map_key=False)
        if params.get(P['op']) == fcs.OP['LIST']:
            self.floor.request(0x13, params)
            return {'rc': 0, 'nil': True, 'why': 'encode'}
        return super().__call__(packed)


class UnreadableAnswerTests(unittest.TestCase):
    """H3 when the answer itself cannot come back through HX Edit: never a closed link, never "not there"."""

    def test_an_unreadable_list_is_incomplete_and_the_link_is_not_broken(self):
        floor = FakeFloor()
        transport = LiveTransport(EncodeFails(floor))
        result = StoreClient(transport, STORE).list()
        self.assertEqual(result.status, 'list-incomplete')
        self.assertIsNone(transport.broken)

    def test_an_upload_is_stored_unconfirmed_once_and_a_remove_is_not_absent(self):
        floor = FakeFloor()
        raw, meta = capture(5)
        result = StoreClient(LiveTransport(EncodeFails(floor)), STORE, token=iter(range(1, 100)).__next__).upload(raw, meta)
        self.assertTrue(result.ok and result.unconfirmed, result)
        self.assertEqual(len(ops(floor, 'BEGIN')), 1)
        result = StoreClient(LiveTransport(EncodeFails(floor)), STORE).delete(meta['cid'])
        self.assertEqual(result.status, 'list-incomplete')
        self.assertEqual(len(floor.files), 1)

    def test_another_answer_that_cannot_be_read_is_said_as_such(self):
        transport = LiveTransport(lambda packed: {'rc': 0, 'result': 'zz'})
        result = StoreClient(transport, STORE).info()
        self.assertEqual((result.ok, result.status), (False, 'unreadable'))
        self.assertIsNone(transport.broken)


class Harness(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(Path(self.folder.name, 'lib'))
        self.a = add(self.library, 1)
        self.floor = FakeFloor()
        self.script = FakeScript(self.floor)
        self.status = {'ready': True}
        self.said, self.traces, self.paused = [], [], []

    def exports(self, name, *args):
        if name == 'floor_store_status':
            return dict(self.status)
        if name == 'floor_store_pause':
            self.paused.append(args)
            return True
        if name == 'floor_store_users':                                        # (no preset plays it)
            return {'state': 'known', 'presets': [], 'beside': 0}
        return self.script(*args)

    def store(self, **kw):
        store = LiveStore(lambda name, *args: self.exports(name, *args), trace=self.traces.append, **kw)
        store.note({'type': 'floorStoreLive', 'event': 'ready'})
        return store

    def click(self, store, action='send', identity=None, wait=30):
        convert = converter()
        with patch.object(fcs, '_default_convert', lambda path, timeout: convert(path)):
            thread = live.click(store, self.library, identity or self.a, action, READY, self.said.append)
            thread.join(wait)
        self.assertFalse(thread.is_alive())
        return (self.library.entries().get(identity or self.a) or {}).get('floorStore')

    def not_sent(self, held, words_in=None, retry=live.RETRY):
        self.assertNotIn('queued', held or {})
        self.assertTrue(held['message'].startswith(live.LIVE_NOT_SENT + ': '), held)
        self.assertTrue(held['message'].endswith(retry), held)
        if words_in:
            self.assertIn(words_in, held['message'])
        self.assertEqual(self.said[-1], held['message'])
        self.assertEqual(self.library.floor_queue(), [])


class LiveFailureTests(Harness):
    """While the script is in place, nothing a click could not send is left for the close."""

    def test_a_remove_that_does_not_go_keeps_the_mark_says_why_and_queues_nothing(self):
        self.click(self.store())
        self.floor.fail = {('DELETE', 1): -68, ('DELETE', 2): -68}
        held = self.click(self.store(), 'remove')
        self.not_sent(held, live.STATUS_WORDS['locked'])
        self.assertEqual((held['state'], held['idx']), ('on-floor', 1))
        self.assertEqual(len(self.floor.files), 1)
        self.floor.fail, self.floor.counts = {}, {}
        self.assertIsNone(self.click(self.store(), 'remove'))                  # clicking again retries
        self.assertEqual(self.said[-1], 'Removed from the Floor')

    def test_a_closed_link_and_no_answer_are_said(self):
        self.script = FakeScript(self.floor, nil_at=5)
        self.not_sent(self.click(self.store()), live.WHY_WORDS['the link closed'])
        self.script = FakeScript(self.floor, refuse=[{'refused': 'busy'}] * 400)
        store = self.store()
        store.transport_factory = lambda progress: LiveTransport(store._request, on_progress=progress, idle_wait=0.05)
        self.not_sent(self.click(store), live.STATUS_WORDS['busy'])

    def test_the_watchdog_is_said_and_nothing_is_left_queued(self):
        def run(firmware, library, **kw):
            report = fcs.SessionReport(ran=True, watchdog=True)
            report.results.append((self.a, 'send', 'ok'))                   # (done, but cut off before the catalog knew)
            return report
        held = self.click(self.store(run=run))
        self.not_sent(held, 'took longer than')

    def test_a_session_that_ran_nothing_is_said(self):
        held = self.click(self.store(run=lambda firmware, library, **kw: None))
        self.not_sent(held, 'did not start')

    def test_the_pause_brackets_the_session(self):
        self.click(self.store())
        self.assertEqual([on for on, _ in self.paused], [True, False])
        self.assertEqual(self.paused[0][1], live.PAUSE_SECONDS)

    def test_without_the_script_the_queue_is_kept_and_said_as_before(self):
        store = LiveStore(self.exports)
        store.note({'type': 'floorStoreLive', 'event': 'unavailable', 'error': 'guard'})
        held = self.click(store)
        self.assertEqual(held['queued'], 'send')
        self.assertNotIn('message', held)

    def test_a_click_after_hx_edit_closed_is_said_not_queued(self):
        store = self.store()
        store.detached.set()
        held = self.click(store)
        self.not_sent(held, live.WHY_WORDS['detached'])
        self.assertEqual(self.floor.log, [])

    def test_a_stored_capture_with_a_short_list_says_so_and_the_view_keeps_no_partial_list(self):
        self.floor = BinDropped('cid')
        self.script = FakeScript(self.floor)
        store = self.store()
        held = self.click(store)
        self.assertEqual((held['state'], held['idx']), ('on-floor', 1))
        self.assertEqual(self.said[-1], f'Sent to the Floor: Model 1 ({fcs.STORED_LIST_UNREADABLE})')
        self.assertIsNone(store.listed)
        self.assertEqual(store.list_problem, 'live list incomplete')
        session = next(line for line in self.traces if line.get('event') == 'session')
        self.assertEqual((session['list'], session['unconfirmed']), ('list-incomplete', 1))


class ReadListTests(Harness):
    """A short or unreadable LIST on the Floor view's read, and the self-check."""

    def test_a_short_live_list_changes_nothing_and_is_said(self):
        self.click(self.store())                                               # Model 1, marked on the Floor
        self.floor.drop = 'cid'
        self.floor.__class__ = BinDropped
        store = self.store()
        store.read_list(self.library, READY).join(10)
        self.assertIsNone(store.listed)
        self.assertEqual(store.list_problem, 'live list incomplete')
        self.assertEqual(self.library.entries()[self.a]['floorStore']['state'], 'on-floor')
        line = next(line for line in self.traces if line.get('event') == 'list')
        self.assertEqual((line['ok'], line['status']), (False, 'list-incomplete'))

    def test_an_unmounted_store_changes_nothing_and_is_said(self):
        # (a card read error: LIST answers no entries; INFO says mounted 0, not blank)
        self.click(self.store())                                               # Model 1, marked on the Floor
        self.floor.mount = 'foreign'
        store = self.store()
        store.read_list(self.library, READY).join(10)
        self.assertIsNone(store.listed)
        self.assertEqual(store.list_problem, 'live list not read: the Floor could not read its capture store (not mounted)')
        self.assertEqual(self.library.entries()[self.a]['floorStore']['state'], 'on-floor')
        report = fcs.run_store_session(READY, self.library, firmware_tools=None, transport=self.floor, read_anyway=True)
        self.assertEqual((report.listed, report.list_status), (None, 'not-mounted'))
        self.assertEqual(self.library.entries()[self.a]['floorStore']['state'], 'on-floor')

    def test_the_self_check_compares_the_live_list_with_the_start_list(self):
        self.click(self.store())
        start = StoreClient(self.floor, STORE).list().data
        store = self.store()
        before = len(self.floor.all_ops())
        store.self_check(self.library, READY, start, wait=1, step=0.05).join(10)
        line = store.self_check_result
        self.assertEqual((line['status'], line['live'], line['total'], line['start'], line['match']), ('ok', 1, 1, 1, True))
        self.assertEqual(set(self.floor.all_ops()[before:]), {'LIST'})                      # read only
        self.assertNotIn('name', json.dumps(line).replace('"type"', ''))                         # counts only

    def test_the_self_check_says_a_short_list(self):
        self.click(self.store())
        self.floor.__class__, self.floor.drop = BinDropped, 'cid'
        store = self.store()
        store.self_check(self.library, READY, None, wait=1, step=0.05).join(10)
        line = store.self_check_result
        self.assertEqual((line['status'], line['live'], line['start'], line['match']), ('list-incomplete', None, None, None))

    def test_the_start_session_reads_its_list_with_nothing_queued_only_when_asked(self):
        floor = FakeFloor()
        self.assertIsNone(fcs.run_store_session(READY, self.library, firmware_tools=None, transport=floor))
        report = fcs.run_store_session(READY, self.library, firmware_tools=None, transport=floor, read_anyway=True)
        self.assertEqual((report.listed, report.list_status), ([], 'ok'))
        self.assertEqual([op for op in floor.all_ops() if op != 'LIST'], ['INFO'])     # (an empty LIST: is it mounted?)

    def test_the_launcher_offers_the_self_check(self):
        source = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("os.environ.get('HX_UNBOUND_LIVE_SELF_CHECK') == '1'", source)
        self.assertIn('read_anyway=True', source)
        self.assertIn("live_store.self_check(library, FLOOR_SEEN, getattr(FLOOR_STORE_SESSION, 'listed', None), checked)", source)
        self.assertEqual(live.SELF_CHECK, 'HX_UNBOUND_LIVE_SELF_CHECK')


class StuckTests(Harness):
    """A call that never comes back."""

    def test_a_slow_request_is_not_taken_for_a_stuck_script(self):
        # the script answers one call at a time (its JS thread): a status asked while a request of ours is out waits
        # for it. The click takes the serial lock first, so it never asks then.
        one = threading.Lock()
        script = self.script

        def exports(name, *args):
            with one:
                if name == 'floor_store_status':
                    return dict(self.status)
                if name == 'floor_store_pause':
                    return True
                if script.calls == 3:
                    time.sleep(0.6)                                            # (an HX Edit request taking its time)
                return script(*args)
        b = add(self.library, 2)
        store = LiveStore(exports, status_timeout=0.3)
        store.note({'type': 'floorStoreLive', 'event': 'ready'})
        convert = converter()
        with patch.object(fcs, '_default_convert', lambda path, timeout: convert(path)):
            threads = [live.click(store, self.library, identity, 'send', READY, self.said.append) for identity in (self.a, b)]
            for thread in threads:
                thread.join(30)
        self.assertIsNone(store.stuck)
        self.assertEqual(len(self.floor.files), 2)

    def test_a_status_that_does_not_come_back_is_bounded_and_stops_the_launch_s_calls(self):
        gate = threading.Event()
        self.addCleanup(gate.set)

        def hangs(name, *args):
            if name == 'floor_store_status':
                gate.wait(20)
            return self.exports(name, *args)
        store = LiveStore(hangs, trace=self.traces.append, status_timeout=0.2)
        store.note({'type': 'floorStoreLive', 'event': 'ready'})
        began = time.monotonic()
        self.assertEqual(store.status(), (False, 'stuck'))
        self.assertLess(time.monotonic() - began, 2.0)
        held = self.click(store, wait=5)
        self.not_sent(held, live.WHY_WORDS['stuck'], retry=live.STUCK_RETRY)
        self.assertEqual(self.floor.log, [])

    def test_a_request_that_does_not_come_back_stops_this_and_every_later_click(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        script = self.script

        def hangs(packed):
            if script.calls == 3:
                gate.wait(20)
            return script(packed)
        self.script = hangs
        store = self.store()
        store.transport_factory = lambda progress: LiveTransport(store._request, on_progress=progress, call_timeout=0.3,
                                                                 on_hung=store._hung)
        held = self.click(store, wait=20)
        self.not_sent(held, retry=live.STUCK_RETRY)
        self.assertTrue(store.stuck)
        calls = script.calls
        began = time.monotonic()
        held = self.click(store, wait=5)                                       # the next click: refused at once
        self.assertLess(time.monotonic() - began, 3.0)
        self.not_sent(held, live.WHY_WORDS['stuck'], retry=live.STUCK_RETRY)
        self.assertEqual(script.calls, calls)
        self.assertEqual(store.status(), (False, 'stuck'))

    def test_a_request_of_ours_still_inside_hx_edit_is_said(self):
        self.status = {'ready': False, 'why': 'sending', 'sending': True}
        held = self.click(self.store())
        self.not_sent(held, live.WHY_WORDS['sending'])


class RequeueTests(Harness):
    """Nothing is queued by itself from a LIST read while HX Edit is open (a copy the Floor says needs re-sending)."""

    def test_a_live_list_does_not_queue_a_resend_and_the_start_session_still_does(self):
        entry = [StoreEntry(idx=3, cid=floor_cid(self.a), state='needs-resend')]
        self.assertEqual(self.library.reconcile_floor_list(entry, requeue=False), 1)
        self.assertNotIn('queued', self.library.entries()[self.a]['floorStore'])
        self.library.reconcile_floor_list(entry)
        self.assertEqual(self.library.entries()[self.a]['floorStore']['queued'], 'send')

    def test_the_click_s_session_asks_for_no_requeue(self):
        seen = {}

        def run(firmware, library, **kw):
            seen.update(kw)
            return None
        self.click(self.store(run=run))
        self.assertIs(seen.get('requeue'), False)


class BudgetTests(Harness):
    """M3."""

    def test_one_hx_edit_timeout_and_the_second_attempt_fit_the_session(self):
        cap = fcs.client_cap(live.LIVE_WATCHDOG - fcs.JOIN_GRACE)
        self.assertGreaterEqual(cap, live.LIVE_UPLOAD + fcs.REQUEST_TIMEOUT + 1.0)        # a second attempt may start
        self.assertGreaterEqual(cap + fcs.SESSION_GRACE, 2 * live.LIVE_UPLOAD + fcs.REQUEST_TIMEOUT + 2.0)   # and end
        from test_startup_problems import launcher_module
        launcher = launcher_module()
        self.assertLessEqual(live.LIVE_WATCHDOG, launcher.CLICK_WAIT)

    def test_a_timeout_in_the_middle_of_a_send_goes_on_the_second_attempt(self):
        self.floor.fail = {('PUT', 10): 'silent'}                              # HX Edit's -28 for that one PUT
        held = self.click(self.store())
        self.assertEqual((held['state'], held['idx']), ('on-floor', 1))
        self.assertEqual(len(ops(self.floor, 'BEGIN')), 2)


@unittest.skipUnless(NODE, 'node is needed')
class PauseFlagTests(unittest.TestCase):
    """The view's own pause flag for a click's session (not the workflow's, which floorStoreBusy reads)."""

    def test_the_flag_is_its_own_and_gates_discovery(self):
        view = (ROOT / 'nam_view.js').read_text(encoding='utf-8')
        busy = view[view.index('floorStoreBusy: () =>'):]
        self.assertNotIn('floorStorePaused', busy[:busy.index('\n')])
        discovery = (ROOT / 'automatic_slot_discovery.js').read_text(encoding='utf-8')
        self.assertIn('else if(!namView.floorStorePaused?.())coordinator.tick(namView.discoverySnapshot(', discovery)
        rounds = view[view.index('  function runRoundWork() {'):]
        self.assertIn('toneImport || floorStorePaused()) {', rounds[:rounds.index('\n  }\n')])
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('pause: (on, seconds) => namView.setFloorStorePause(on, seconds)', launcher)

    def test_set_floor_store_pause_lets_a_slot_check_go_and_asks_it_again(self):
        view = (ROOT / 'nam_view.js').read_text(encoding='utf-8')
        begin = view.index('    setFloorStorePause(value, seconds) {')
        body = view[begin:view.index('\n    },\n', begin) + 7]
        code = ('let floorStorePausedUntil = 0, workflowBusy = false, libraryBrowsing = true, now = 1000;\n'
                'const Date = {now: () => now};\n'
                'const floorStorePaused = () => floorStorePausedUntil !== 0 && Date.now() < floorStorePausedUntil;\n'
                'const said = []; const discoveryPause = () => said.push("pause");\n'
                'const discoveryControls = {resumeRequestedVerification: o => { said.push("resume:" + o.allowWhileBrowsing); return true; }};\n'
                'const slotCheckTrace = (why, resumed) => said.push(why + ":" + resumed);\n'
                'const api = {' + body + '};\n'
                'api.setFloorStorePause(true, 40); const on = floorStorePaused();\n'
                'api.setFloorStorePause(true, 40);\n'
                'now += 39000; const still = floorStorePaused(); now += 2000; const expired = floorStorePaused();\n'
                'api.setFloorStorePause(true, 999); const capped = floorStorePausedUntil - now;\n'
                'api.setFloorStorePause(false); const off = floorStorePaused();\n'
                'process.stdout.write(JSON.stringify({on, still, expired, capped, off, said}));\n')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'pause.cjs')
            path.write_text(code, encoding='utf-8')
            done = subprocess.run([NODE, str(path)], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        self.assertEqual((out['on'], out['still'], out['expired'], out['off']), (True, True, False, False))
        self.assertEqual(out['capped'], 60000)                                 # never longer than 60 s
        self.assertEqual(out['said'], ['pause', 'pause', 'resume:true', 'floor-store-ended:true'])


if __name__ == '__main__':
    unittest.main()
