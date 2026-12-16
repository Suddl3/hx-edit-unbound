"""floor_store_live: "Send capture to Floor" / "Remove capture from Floor" at once while HX Edit is open, through HX Edit's
own request sender (floor_store_live.js). A fake script stands in for HX Edit's Transport::Request in front of the fake
Floor of test_floor_capture_store; the script itself is checked by floor_store_live_probe.cjs against a fake HX Edit.
No device, no HX Edit. The captures and ids are made up."""
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

import msgpack

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_capture_store as fcs  # noqa: E402
from floor_capture_store import P, StoreClient, TransportError  # noqa: E402
from floor_firmware import FloorFirmware  # noqa: E402
import floor_store_live as live  # noqa: E402
from floor_store_live import LiveStore, LiveTransport  # noqa: E402
from nam_library import Library  # noqa: E402

from test_floor_capture_store import STORE, FakeFloor, capture  # noqa: E402
from test_floor_store_queue import add, converter  # noqa: E402

NODE = shutil.which('node')
READY = FloorFirmware(store=STORE, full=True, engine=True, source='floor')


class FakeScript:
    """floor_store_live.js's floorStoreRequest as the launcher sees it, over a FakeFloor: the params arrive as msgpack (as HX
    Edit's decoder reads them), the result goes back as msgpack (as its encoder writes it: data as str). A Floor refusal is
    its code, a silent Floor HX Edit's own -28. refuse: answers to give first ({'refused': ...}), one per request."""

    def __init__(self, floor=None, refuse=(), nil_at=None):
        self.floor = floor or FakeFloor()
        self.refuse, self.nil_at = list(refuse), nil_at
        self.packed, self.calls, self.active, self.most = [], 0, 0, 0
        self.lock = threading.Lock()

    def __call__(self, packed):
        with self.lock:
            self.active += 1
            self.most = max(self.most, self.active)
        try:
            self.calls += 1
            if self.refuse:
                return self.refuse.pop(0)
            raw = bytes.fromhex(packed)
            self.packed.append(raw)
            params = msgpack.unpackb(raw, raw=True, strict_map_key=False)
            if self.nil_at is not None and len(self.packed) == self.nil_at:
                return {'rc': 0, 'nil': True}
            try:
                result = self.floor.request(0x13, params)
            except TransportError as error:
                return {'rc': error.code} if error.code is not None else {'rc': -28, 'local': 'no answer from the Floor in 5 s'}
            return {'rc': 0, 'result': msgpack.packb(result, use_bin_type=False).hex()}
        finally:
            with self.lock:
                self.active -= 1


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def through_hx(script=None, **kw):
    script = script or FakeScript()
    transport = LiveTransport(script, **kw)
    return StoreClient(transport, STORE, token=iter(range(1, 100)).__next__), transport, script


class LiveTransportTests(unittest.TestCase):
    def test_an_upload_through_hx_edit_is_the_same_as_over_its_own_link(self):
        raw, meta = capture(1)
        client, transport, script = through_hx()
        result = client.upload(raw, meta)
        self.assertTrue(result.ok, result)
        self.assertEqual((result.message, result.idx), ('Model 1', 1))
        direct = FakeFloor()
        StoreClient(direct, STORE, token=iter(range(1, 100)).__next__).upload(raw, meta)
        self.assertEqual(script.floor.all_ops(), direct.all_ops())               # INFO, arm, BEGIN, PUTs, COMMIT, LIST, lock
        self.assertEqual(script.floor.gate_log(), [1, 0])
        self.assertEqual(script.floor.files[1]['data'], raw)
        self.assertEqual(transport.requests, len(direct.log))

    def test_bytes_go_as_msgpack_str_never_bin_and_a_short_last_piece_as_fixstr(self):
        raw, meta = capture(2, size=960 * 2 + 10)
        client, _, script = through_hx()
        self.assertTrue(client.upload(raw, meta).ok)
        puts = [p for p in script.packed if msgpack.unpackb(p, raw=True, strict_map_key=False)[P['op']] == fcs.OP['PUT']]
        self.assertEqual(len(puts), 3)
        for packed in puts:                       # str16 (da) for a full piece, fixstr (a0 | n) for the short last one
            data = msgpack.unpackb(packed, raw=True, strict_map_key=False)[P['data']]
            header = packed[packed.index(data) - (3 if len(data) >= 32 else 1)]
            self.assertEqual(header, 0xda if len(data) >= 32 else 0xa0 | len(data))
        begin = next(p for p in script.packed if msgpack.unpackb(p, raw=True, strict_map_key=False)[P['op']] == fcs.OP['BEGIN'])
        cid = msgpack.unpackb(begin, raw=True, strict_map_key=False)[P['cid']]
        self.assertEqual(begin[begin.index(cid) - 1], 0xa0 | 16)                 # the 16-byte id: fixstr, not bin8 (c4)

    def test_each_refusal_of_the_floor_comes_through_with_its_code(self):
        raw, meta = capture(3)
        cases = [({('BEGIN', 1): -61, ('BEGIN', 2): -61}, 'full', fcs.FULL_MESSAGE),
                 ({('COMMIT', 1): -68, ('COMMIT', 2): -68}, 'locked', fcs.LOCKED_MESSAGE),
                 ({('BEGIN', 1): -46, ('BEGIN', 2): -46}, 'failed', fcs.FAILED_MESSAGE),
                 ({('BEGIN', 1): -67, ('BEGIN', 2): -67}, 'failed', fcs.FAILED_MESSAGE),
                 ({('COMMIT', 1): -64, ('COMMIT', 2): -64}, 'failed', fcs.FAILED_AFTER_COMMIT_MESSAGE),
                 ({('INFO', 1): -32}, 'busy', fcs.BUSY_MESSAGE)]
        for fail, status, message in cases:
            with self.subTest(fail=fail):
                client, _, script = through_hx(FakeScript(FakeFloor(fail=fail)))
                result = client.upload(raw, meta)
                direct = StoreClient(FakeFloor(fail=fail), STORE, token=iter(range(1, 100)).__next__).upload(raw, meta)
                self.assertEqual((result.ok, result.status, result.message, result.code),
                                 (False, status, message, direct.code))
                self.assertEqual(result.status, direct.status)
                if status != 'busy':
                    self.assertEqual(script.floor.gate_log()[-1], 0)              # the gate is locked again

    def test_a_gate_that_fell_mid_write_is_opened_once_more(self):
        raw, meta = capture(4)
        client, _, script = through_hx(FakeScript(FakeFloor(drop_gate={('COMMIT', 1)})))
        result = client.upload(raw, meta)
        self.assertTrue(result.ok, result)
        self.assertEqual(script.floor.gate_log(), [1, 1, 0])

    def test_remove_and_its_refusals(self):
        raw, meta = capture(5)
        floor = FakeFloor()
        StoreClient(floor, STORE, token=iter(range(1, 100)).__next__).upload(raw, meta)
        client, _, script = through_hx(FakeScript(floor))
        self.assertEqual(client.delete(meta['cid']).status, 'ok')
        self.assertEqual(floor.files, {})
        self.assertEqual(client.delete(meta['cid']).status, 'absent')
        StoreClient(floor, STORE, token=iter(range(1, 100)).__next__).upload(raw, meta)
        floor.fail = {('DELETE', 2): -68, ('DELETE', 3): -68}
        refused = through_hx(FakeScript(floor))[0].delete(meta['cid'])
        self.assertEqual((refused.status, refused.code), ('locked', fcs.LOCKED))

    def test_a_timeout_in_hx_edit_is_no_answer_and_the_capture_goes_on_the_second_try(self):
        raw, meta = capture(6)
        client, transport, script = through_hx(FakeScript(FakeFloor(fail={('PUT', 3): 'silent'})))
        result = client.upload(raw, meta)
        self.assertTrue(result.ok, result)
        self.assertEqual(result.attempts, 2)
        self.assertIsNone(transport.broken)                                      # a late answer is dropped by HX Edit

    def test_a_call_that_never_comes_back_stops_the_session(self):
        raw, meta = capture(7)
        hold = threading.Event()
        floor = FakeFloor()
        script = FakeScript(floor)

        def hangs(packed):
            if script.calls == 3:                                                # the BEGIN
                script.calls += 1
                hold.wait(5)
                return {'rc': -28}
            return script(packed)
        transport = LiveTransport(hangs, call_timeout=0.2)
        try:
            result = StoreClient(transport, STORE, token=iter(range(1, 100)).__next__).upload(raw, meta)
            self.assertEqual(result.status, 'busy')
            self.assertEqual(transport.broken, 'HX Edit did not answer')
            sent = len(floor.log)
            with self.assertRaises(TransportError):                              # not even the lock: it could not be told apart
                transport.final(0x13, {P['op']: fcs.OP['ARM_WRITES'], P['magic']: fcs.ARM_MAGIC, P['flag']: 0})
            self.assertEqual(len(floor.log), sent)
        finally:
            hold.set()

    def test_hx_edit_busy_with_the_floor_is_waited_for(self):
        clock = Clock()
        raw, meta = capture(8)
        script = FakeScript(refuse=[{'refused': 'busy', 'why': 'hx-edit'}] * 3)
        client, transport, _ = through_hx(script, clock=clock, sleep=clock.sleep)
        self.assertTrue(client.upload(raw, meta).ok)
        self.assertEqual(transport.busy_waits, 3)

    def test_hx_edit_busy_too_long_is_busy_and_nothing_reaches_the_floor(self):
        clock = Clock()
        raw, meta = capture(9)
        script = FakeScript(refuse=[{'refused': 'busy', 'why': 'hx-edit'}] * 1000)
        client, _, _ = through_hx(script, clock=clock, sleep=clock.sleep)
        result = client.upload(raw, meta)
        self.assertEqual((result.status, result.message), ('busy', fcs.BUSY_MESSAGE))
        self.assertEqual(script.floor.log, [])

    def test_a_script_that_cannot_send_is_no_answer_and_nothing_more_is_sent(self):
        raw, meta = capture(10)
        for why in ('transport-changed', 'not-connected', 'no-editor'):
            with self.subTest(why=why):
                script = FakeScript(refuse=[{'refused': 'not-ready', 'why': why}])
                client, transport, _ = through_hx(script)
                result = client.upload(raw, meta)
                self.assertEqual(result.status, 'busy')
                self.assertIn(why, transport.broken)
                self.assertEqual(script.floor.log, [])
                self.assertEqual(script.calls, 1)

    def test_status_zero_with_nothing_is_a_closed_link(self):
        raw, meta = capture(11)
        client, transport, script = through_hx(FakeScript(nil_at=3))
        result = client.upload(raw, meta)
        self.assertFalse(result.ok)
        self.assertEqual(transport.broken, 'the link closed')

    def test_the_script_gone_is_no_answer(self):
        def gone(packed):
            raise RuntimeError('script is destroyed')
        transport = LiveTransport(gone)
        with self.assertRaises(TransportError) as raised:
            transport.request(0x13, {P['op']: fcs.OP['INFO']})
        self.assertIsNone(raised.exception.code)
        self.assertIn('script gone', transport.broken)

    def test_one_request_at_a_time(self):
        script = FakeScript()

        def slow(packed):
            threading.Event().wait(0.01)
            return script(packed)
        transport = LiveTransport(slow)
        threads = [threading.Thread(target=transport.request, args=(0x13, {P['op']: fcs.OP['INFO']})) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
        self.assertEqual((script.calls, script.most), (8, 1))

    def test_only_store_requests_and_never_a_developer_operation(self):
        script = FakeScript()
        transport = LiveTransport(script)
        for cmd, op in ((0x4f, fcs.OP['INFO']), (0x13, fcs.OP['SELECT_STAGED']), (0x13, fcs.OP['CRAFT']), (0x13, None)):
            with self.assertRaises(TransportError):
                transport.request(cmd, {P['op']: op})
        self.assertEqual(script.calls, 0)

    def test_the_lock_still_goes_after_a_cancel(self):
        script = FakeScript()
        transport = LiveTransport(script)
        transport.cancel()
        with self.assertRaises(TransportError):
            transport.request(0x13, {P['op']: fcs.OP['INFO']})
        lock = {P['op']: fcs.OP['ARM_WRITES'], P['magic']: fcs.ARM_MAGIC, P['flag']: 0}
        self.assertEqual(transport.final(0x13, lock)[fcs.R['armed']], 0)

    def test_progress_is_told_as_the_capture_goes(self):
        raw, meta = capture(12)
        said = []
        client, _, _ = through_hx(on_progress=lambda op, done: said.append((op, done)))
        self.assertTrue(client.upload(raw, meta).ok)
        puts = [done for op, done in said if op == 'PUT']
        self.assertEqual(said[[op for op, _ in said].index('BEGIN')], ('BEGIN', 0.0))
        self.assertEqual(puts, sorted(puts))
        self.assertEqual(puts[-1], 1.0)
        self.assertIn('COMMIT', [op for op, _ in said])


class LiveStoreTests(unittest.TestCase):
    """The click: queued first, then run at once through HX Edit; the row and the status line say how it came out."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(Path(self.folder.name, 'lib'))
        self.a = add(self.library, 1)
        self.floor = FakeFloor()
        self.script = FakeScript(self.floor)
        self.status = {'ready': True}
        self.said = []
        self.rows = []
        self.paused = []
        self.users, self.asked = {'state': 'known', 'presets': [], 'beside': 0}, []                # (namView.storeUsers: no preset plays it)
        self.library.subscribe(lambda: self.rows.append(
            (self.library.entries().get(self.a) or {}).get('floorStore')))

    def exports(self, name, *args):
        if name == 'floor_store_status':
            return dict(self.status)
        if name == 'floor_store_pause':
            self.paused.append(args)
            return True
        if name == 'floor_store_users':
            self.asked.append(args)
            return self.users
        assert name == 'floor_store_request'
        return self.script(*args)

    def not_sent(self, held, words_in=None):
        """After a live failure the row says why (and that clicking again retries) and nothing is left queued."""
        self.assertNotIn('queued', held or {})
        self.assertTrue(held['message'].startswith(live.LIVE_NOT_SENT + ': '), held)
        self.assertTrue(held['message'].endswith(live.RETRY), held)
        if words_in:
            self.assertIn(words_in, held['message'])
        self.assertEqual(self.said[-1], held['message'])
        self.assertEqual(self.library.floor_queue(), [])          # nothing for the close to send by itself

    def store(self, **kw):
        store = LiveStore(self.exports, **kw)
        store.note({'type': 'floorStoreLive', 'event': 'ready'})
        return store

    def click(self, store, action='send', identity=None):
        convert = converter()
        with patch.object(fcs, '_default_convert', lambda path, timeout: convert(path)):
            thread = live.click(store, self.library, identity or self.a, action, READY, self.said.append)
            thread.join(30)
        self.assertFalse(thread.is_alive())
        self.assertEqual(thread.name, 'floor-store-queue')                       # (the close waits for it: CLICK_THREAD)
        return (self.library.entries().get(identity or self.a) or {}).get('floorStore')

    def test_send_goes_at_once_and_the_row_says_model_n(self):
        held = self.click(self.store())
        self.assertEqual((held['state'], held['idx']), ('on-floor', 1))
        self.assertNotIn('queued', held)
        self.assertEqual(self.said[-1], 'Sent to the Floor: Model 1')
        self.assertEqual(self.library.floor_queue(), [])
        self.assertEqual(len(self.floor.files), 1)
        self.assertEqual(nam_text(self.library, self.a), 'Model 1')

    def test_the_row_shows_the_progress_while_it_goes_and_then_not(self):
        self.click(self.store())
        words = [nam_library_text(row) for row in self.rows if row and row.get('live')]
        self.assertTrue(words)
        self.assertTrue(any(w.startswith(live.SENDING + ': ') and w.endswith('%') for w in words), words)
        self.assertIn(live.STORING, words)
        self.assertNotIn('live', self.rows[-1])
        row = __import__('nam_library').floor_store_row(dict(self.rows[0] or {}, state='pending', live='x'))
        self.assertTrue(row['live'])

    def test_remove_goes_at_once(self):
        self.click(self.store())
        held = self.click(self.store(), 'remove')
        self.assertIsNone(held)
        self.assertEqual(self.said[-1], 'Removed from the Floor')
        self.assertEqual(self.floor.files, {})

    def test_a_refusal_is_said_on_the_row_and_nothing_stays_queued(self):
        self.floor.fail = {('COMMIT', 1): -68, ('COMMIT', 2): -68}
        held = self.click(self.store())
        self.not_sent(held, live.STATUS_WORDS['locked'])
        self.assertEqual(held['state'], 'pending')
        for code, words in ((-61, live.STATUS_WORDS['full']), (-46, 'error -46'), (-67, 'error -67'), (-64, 'error -64')):
            with self.subTest(code=code):
                self.floor.fail = {('BEGIN' if code != -64 else 'COMMIT', n): code for n in range(1, 9)}
                self.floor.counts = {}
                held = self.click(self.store())
                self.not_sent(held, words)
        self.floor.fail, self.floor.counts = {}, {}                              # clicking again retries
        held = self.click(self.store())
        self.assertEqual((held['state'], held['idx']), ('on-floor', 1))
        self.assertNotIn('message', held)
        self.assertEqual(self.said[-1], 'Sent to the Floor: Model 1')

    def test_without_the_script_it_is_queued_as_before(self):
        store = LiveStore(self.exports)
        store.note({'type': 'floorStoreLive', 'event': 'unavailable', 'error': 'native guard failed at 477410'})
        self.assertFalse(store.offered)
        held = self.click(store)
        self.assertEqual((held['state'], held['queued']), ('pending', 'send'))
        self.assertEqual(self.floor.log, [])
        self.assertEqual(self.said[-1], __import__('nam_library').FLOOR_WAITING['send'])
        held = self.click(None)                                                  # no live store at all (another platform)
        self.assertEqual(held['queued'], 'send')

    def test_a_script_that_cannot_reach_the_floor_now_says_so_and_queues_nothing(self):
        for why in ('transport-changed', 'not-connected', 'offline', 'no-editor'):
            with self.subTest(why=why):
                self.status = {'ready': False, 'why': why}
                held = self.click(self.store())
                self.not_sent(held, live.WHY_WORDS[why])
                self.assertEqual(self.floor.log, [])
        self.assertEqual(self.paused[-1][0], False)                              # the pause always ends

    def test_a_transfer_of_ours_is_waited_for_then_it_goes(self):
        answers = [{'ready': False, 'why': 'busy'}] * 2
        store = self.store()

        def exports(name, *args):
            if name == 'floor_store_status':
                return answers.pop(0) if answers else {'ready': True}
            return self.script(*args)
        store.exports = exports
        held = self.click(store)
        self.assertEqual(held['state'], 'on-floor')

    def test_a_transfer_of_ours_that_does_not_end_is_said_and_not_queued(self):
        self.status = {'ready': False, 'why': 'busy'}
        store = self.store()
        store.busy_wait = 0.3
        held = self.click(store)
        self.not_sent(held, live.WHY_WORDS['busy'])
        self.assertEqual(self.floor.log, [])

    def test_a_playing_preview_does_not_hold_it_up(self):
        view = (ROOT / 'nam_view.js').read_text(encoding='utf-8')
        gate = view[view.index('floorStoreBusy: () =>'):]
        gate = gate[:gate.index('\n')]
        self.assertNotIn('audition', gate)
        for flag in ('exportPending', 'discoveryLocked', 'workflowBusy', 'namImportController', 'toneImport'):
            self.assertIn(flag, gate)

    def test_another_floor_job_is_said_and_not_queued(self):
        lock = threading.Lock()
        lock.acquire()
        held = self.click(self.store(job_lock=lock, job_wait=0.05))
        self.not_sent(held, live.WHY_WORDS['job'])
        self.assertEqual(self.floor.log, [])

    def test_hx_edit_closing_mid_send_is_said_and_the_close_sends_nothing(self):
        detached = threading.Event()
        store = self.store()
        store.detached = detached
        script = self.script

        def closes(packed):
            if script.calls == 4:
                detached.set()
            return script(packed)
        self.script = closes
        held = self.click(store)
        self.not_sent(held, live.WHY_WORDS['detached'])
        self.assertEqual(self.floor.files, {})
        self.assertFalse(store.offered)
        # the close's own session: nothing queued, so nothing goes to the Floor by itself
        self.assertIsNone(fcs.run_store_session(READY, self.library, firmware_tools=None, transport=FakeFloor()))

    def test_a_cancelled_waiting_send_touches_nothing(self):
        store = LiveStore(self.exports)                                          # (queued while the script was not there)
        self.click(store)
        held = self.click(self.store(), 'remove')
        self.assertIsNone(held)
        self.assertEqual(self.floor.log, [])

    def test_two_clicks_run_one_after_the_other(self):
        b = add(self.library, 2)
        store = self.store()
        convert = converter()
        with patch.object(fcs, '_default_convert', lambda path, timeout: convert(path)):
            threads = [live.click(store, self.library, identity, 'send', READY, self.said.append) for identity in (self.a, b)]
            for thread in threads:
                thread.join(30)
        self.assertEqual(self.script.most, 1)
        self.assertEqual(sorted(f['cid'] for f in self.floor.files.values()),
                         sorted(bytes.fromhex(i)[:16] for i in (self.a, b)))


def nam_library_text(store):
    import nam_library
    return nam_library.floor_store_text(store)


def nam_text(library, identity):
    return nam_library_text((library.entries().get(identity) or {}).get('floorStore'))


class ScriptTests(unittest.TestCase):
    def test_the_script_against_a_fake_hx_edit(self):
        if not NODE:
            self.skipTest('node not installed')
        result = subprocess.run([NODE, str(ROOT.parent / 'tests' / 'floor_store_live_probe.cjs')], capture_output=True,
                                text=True, timeout=60, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('floor store live probe passed', result.stdout)

    def test_the_guards_match_hx_edit_3_82_when_it_is_installed(self):
        """Reads the installed HX Edit (when there is one): each guarded function's masked hash, the masks from its own
        relocation table. Nothing of it is kept or printed."""
        import hashlib
        import ast
        import os
        import re
        exe = Path(os.environ.get('ProgramFiles(x86)', 'C:/Program Files (x86)')) / 'Line6' / 'HX Edit' / 'HX Edit.exe'
        if not exe.is_file():
            self.skipTest('HX Edit is not installed')
        data = exe.read_bytes()
        from nam_catalog import EXE_HASH
        if hashlib.sha256(data).hexdigest() != EXE_HASH:
            self.skipTest('another HX Edit than 3.82')
        pe = struct.unpack_from('<I', data, 0x3c)[0]
        count, optional = struct.unpack_from('<H', data, pe + 6)[0], struct.unpack_from('<H', data, pe + 20)[0]
        sections = [struct.unpack_from('<IIII', data, pe + 24 + optional + 40 * i + 8) for i in range(count)]

        def offset(rva):
            return next(raw + rva - va for size, va, length, raw in sections if va <= rva < va + max(size, length))
        reloc_rva, reloc_size = struct.unpack_from('<II', data, pe + 24 + 96 + 5 * 8)
        relocated, at = set(), offset(reloc_rva)
        while at < offset(reloc_rva) + reloc_size:
            page, size = struct.unpack_from('<II', data, at)
            if not size:
                break
            for k in range((size - 8) // 2):
                entry = struct.unpack_from('<H', data, at + 8 + 2 * k)[0]
                if entry >> 12 == 3:
                    relocated.update(range(page + (entry & 0xfff), page + (entry & 0xfff) + 4))
            at += size
        source = (ROOT / 'floor_store_live.js').read_text(encoding='utf-8')
        table = re.search(r"const floorStoreLiveGuards = Object\.freeze\(\{(.*?)\}\);", source, re.S).group(1)
        guards = ast.literal_eval('{' + re.sub(r'//.*', '', table) + '}')
        for rva_text, (wanted, mask) in guards.items():
            rva = int(rva_text, 16)
            self.assertEqual(mask, [i for i in range(24) if rva + i in relocated], rva_text)
            value = 0x811c9dc5
            for i, byte in enumerate(data[offset(rva):offset(rva) + 24]):
                value = ((value ^ (0 if i in mask else byte)) * 0x01000193) & 0xffffffff
            self.assertEqual(value, wanted, rva_text)


class WiringTests(unittest.TestCase):
    def test_the_names_the_launcher_calls_reach_the_scripts_exports(self):
        """frida-python's exports_sync turns a Python name into the script's (snake_case to camelCase, and lowers every
        other letter: a camelCase name would not reach the script)."""
        import re
        from frida.core import _to_camel_case
        source = (ROOT / 'floor_store_live.py').read_text(encoding='utf-8')
        called = set(re.findall(r"self\.(?:exports|_rpc)\('([a-z_]+)'", source))
        self.assertEqual(called, {'floor_store_status', 'floor_store_request', 'floor_store_pause', 'floor_store_users'})
        script = (ROOT / 'floor_store_live.js').read_text(encoding='utf-8')
        exported = set(re.findall(r'^    (floorStore[A-Za-z]+)\(', script, re.M))
        self.assertEqual({_to_camel_case(name) for name in called}, exported)


    def test_the_launcher_installs_the_script_and_offers_it_to_both_pages(self):
        source = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("'floor_store_live.js'", source)
        self.assertIn('installFloorStoreLive({editors: () => namView.floorStoreEditors(),', source)
        # (the hook on HX Edit's request function only on a Floor that reported a store; the exports answer without one)
        self.assertIn("if getattr(FLOOR_SEEN, 'source', None) == 'floor' and getattr(FLOOR_SEEN, 'store', None) is not None:\n"
                      '                live_js = ("\\nlet floorStoreLive = null; try { floorStoreLive = installFloorStoreLive(', source)
        self.assertIn('''live_js = "\\nlet floorStoreLive = null; send({type: 'floorStoreLive', event: 'unavailable', error: 'no '''
                      "capture store on this Floor'});\"", source)
        self.assertIn('+ live_js +\n', source)
        self.assertIn("rpc.exports = floorStoreLiveExports(() => floorStoreLive,\"", source)
        self.assertIn('" (number, variant) => namView.storeUsers(number, variant, (dsp, place, key) => targetBinding.peekValue("\n'
                      '                     "namView.editBuffer(), dsp, place, key)));")', source)
        self.assertIn('job_lock=FLOOR_JOB', source)
        self.assertIn('live_store.note(payload)', source)
        self.assertIn('preview.live_store = live_store', source)
        self.assertIn('floor_store_live.click(live_store, library, identity', source)
        self.assertIn('floor_store_live.click(self.live_store, self.library, identity,',
                      (ROOT / 'tone_preview.py').read_text(encoding='utf-8'))
        build = (ROOT / 'build-windows.py').read_text(encoding='utf-8')
        self.assertIn("'floor_store_live.py', 'floor_store_live.js'", build)
        view = (ROOT / 'nam_view.js').read_text(encoding='utf-8')
        self.assertIn('floorStoreEditors()', view)
        self.assertIn('floorStoreBusy:', view)

    def test_the_click_waits_inside_the_close(self):
        from test_startup_problems import launcher_module
        launcher = launcher_module()
        self.assertEqual(launcher.CLICK_THREAD, fcs.QUEUE_THREAD)
        self.assertLessEqual(live.LIVE_WATCHDOG, launcher.CLICK_WAIT)


if __name__ == '__main__':
    unittest.main()
