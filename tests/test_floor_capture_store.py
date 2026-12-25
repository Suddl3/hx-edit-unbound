"""floor_capture_store: the editor's side of the Floor's capture store (command 0x13), against a fake Floor and a fake
hx_ctl. No device. The ids and the capture bytes here are made up."""
from contextlib import contextmanager
import random
import sys
import tempfile
import unittest
from pathlib import Path
import zlib

import floor_capture_store as fcs
from floor_capture_store import (P, R, StoreClient, StoreEntry, TransportError, PrelaunchTransport, LOCKED_MESSAGE,
                                 BUSY_MESSAGE, FULL_MESSAGE, MISMATCH_MESSAGE, NOT_MOUNTED_MESSAGE)
import floor_firmware
from floor_firmware import FloorStore

STORE = FloorStore(fmt=2, n=128, lo=1, hi=128, layout=0x1234ABCD, vmap=0x00C0FFEE5EED, put_max=960)
RAW_LEN = 48428                            # a Full's raw values v1 (the size does not matter to the client)
OPS = {v: k for k, v in fcs.OP.items()}


def capture(seed=1, size=RAW_LEN, **over):
    raw = random.Random(seed).randbytes(size)
    meta = {'layout': STORE.layout, 'vmap': STORE.vmap, 'crc32': zlib.crc32(raw), 'cid': bytes([seed]) * 16,
            'name': f'Capture {seed}'}
    meta.update(over)
    return raw, meta


class FakeFloor:
    """The Floor's 0x13 as the plans describe it, with faults to inject. fail = {(op, n): code | 'silent' | 'empty' |
    'lost'}: the n-th (1-based) request of that op fails that way ('lost': done, then no reply).
    The write gate is `armed`: locked at boot (0), opened by ARM_WRITES with the "WRIT" word, and locked again by the
    firmware itself after a COMMIT or DELETE (auto_relock, as the release firmware does); drop_gate = {(op, n)}: the
    gate falls (the firmware's timeout) just before that request. COMMIT and DELETE answer -68 while it is locked.
    mount: 'mounted', or the store not mounted, as INFO's key 35 says it: 'blank' (never formatted: the first arm formats
    it), 'pending', 'foreign', 'given-up', 'unsaid' (mounted 0 and no key 35), 'late' (the LIST does not mount it, the
    INFO after it does). Not mounted, LIST answers no entries whatever the files hold.

    The version region ("one amp, one number", floor_store_contract's last section), as the Floor builds it
    (hx-unbound-floor db94457, m4/nam_store_cmd.s): with versions=True the store also has 5 slots per number in a region
    of its own. BEGIN with an amp id (P['amp']) at number idx (amp 0 or idx -1: BAD_PARAMS; idx out of range: BAD_INDEX)
    puts the file in the slot its kind word names (VERSION_PLACES); a readable version (state ok or needs-resend) of
    another amp at that number is refused AMP_OTHER at BEGIN only (COMMIT does not look again), an unknown layer byte
    REFUSED; the place itself: empty, or anything with REPLACE, else needs-fix OUT_OF_STEP and anything else OCCUPIED. A
    refused BEGIN, plain or not, leaves the session there was. LIST with places=1 lists file n (place 0, no amp key) and
    the slots (place 1..5, amp id; a damaged or not-ours slot as {idx, place, state} only), with idx only that number;
    its start is clamped to 128 as the Floor's (op_list), plain LIST included. SUMMARY answers per used number its filled
    places (mask), the damaged / not-ours ones (bad) and the first other slot's amp id (0: none), always all four keys.
    DELETE with a place: an id must be the slot's (BAD_INDEX; a damaged slot with an id BAD_PARAMS), without one a damaged
    slot only (BAD_PARAMS), an empty slot BAD_INDEX. vmount: the region's own mount: 'mounted'; 'blank' (INFO vmounted 2,
    every slot free; the first version operation while armed formats it); 'unmounted' (not ours: INFO vmounted 0, vfree
    0). LIST and SUMMARY never answer NOT_MOUNTED: they list what is mounted; a version BEGIN starts its session anyway,
    and its COMMIT and a DELETE with a place answer NOT_MOUNTED. Without versions (the default) it is the v0.10.0 store:
    an amp id, places and a place are ignored (as that firmware ignores keys it does not know: the file goes to file n),
    SUMMARY is BAD_PARAMS. Its faults (fail, drop_gate, mount, arm_refuses) apply to the new operations as to the old."""

    IDLE_ST = {'pending': 0, 'blank': 2, 'foreign': 3 | 2 << 8, 'given-up': 4 | 4 << 8}    # (bits 8..15: the tries)

    def __init__(self, armed=0, put_max=960, store=None, fail=None, uptime_ok=1, auto_relock=True, drop_gate=(),
                 arm_refuses=None, mount='mounted', versions=False, vmount='mounted'):
        self.mount = mount
        self.versions, self.vmount = versions, vmount
        self.region = {}                    # (idx, place) -> dict(cid, name, crc, data, state, kind, layers, amp)
        self.armed, self.put_max, self.uptime_ok = armed, put_max, uptime_ok
        self.auto_relock, self.drop_gate, self.arm_refuses = auto_relock, set(drop_gate), arm_refuses
        self.files = {}                     # idx -> dict(cid, name, crc, data, state)
        self.staging = None
        self.fail = dict(fail or {})
        self.log, self.counts = [], {}      # [(op, params)]
        self.commits = 0

    def ops(self):
        """The store's own operations (the gate's ARM_WRITES left out: see all_ops)."""
        return [op for op, _ in self.log if op != 'ARM_WRITES']

    def all_ops(self):
        return [op for op, _ in self.log]

    def gate_log(self):
        """[1 arm / 0 lock] of every ARM_WRITES request, in order."""
        return [p[P['flag']] for op, p in self.log if op == 'ARM_WRITES']

    def params(self, op):
        return [p for o, p in self.log if o == op]

    def request(self, cmd, params):
        assert cmd == 0x13
        op = OPS[params[P['op']]]
        self.log.append((op, params))
        n = self.counts[op] = self.counts.get(op, 0) + 1
        if (op, n) in self.drop_gate:
            self.armed = 0
        fault = self.fail.get((op, n))
        if fault == 'silent':
            raise TransportError(None, 'timed out')
        if isinstance(fault, int):
            raise TransportError(fault)
        if fault == 'empty':
            return {}
        try:
            result = getattr(self, 'do_' + op.lower())(params)
        finally:
            if self.auto_relock and op in ('COMMIT', 'DELETE'):          # done or failed: the firmware locks it
                self.armed = 0
        if fault == 'lost':
            raise TransportError(None, 'timed out')
        return result

    def do_info(self, params):
        if self.mount == 'late':
            self.mount = 'mounted'
        info = {R['fmt']: STORE.fmt, R['n']: STORE.n, R['file_max']: 48556, R['put_max']: self.put_max, R['mounted']: 1,
                R['free']: STORE.n - len(self.files), R['uptime_ok']: self.uptime_ok, R['layout']: STORE.layout,
                R['vmap']: STORE.vmap, R['armed']: self.armed}
        if self.mount != 'mounted':
            info.update({R['mounted']: 0, R['fmt']: None, R['free']: 0})
            if self.mount in self.IDLE_ST:
                info[R['idle_st']] = self.IDLE_ST[self.mount]
        else:
            info[R['idle_st']] = 5                                  # (HOST: mounted by an operation)
        if self.versions:
            vmounted = {'mounted': fcs.VREGION_MOUNTED, 'blank': fcs.VREGION_BLANK}.get(self.vmount, fcs.VREGION_NONE)
            vfree = {'mounted': fcs.VERSION_SLOTS - len(self.region), 'blank': fcs.VERSION_SLOTS}.get(self.vmount, 0)
            info.update({R['vmounted']: vmounted, R['vfree']: vfree})
        return info

    def _vmount(self):
        """The region's mount for a version operation: a blank region is formatted when the gate is open."""
        if self.vmount == 'blank' and self.armed:
            self.vmount = 'mounted'
        return self.vmount == 'mounted'

    BARE = (1, 2)                           # (damaged, not ours: listed without a header)

    def do_arm_writes(self, params):
        if params.get(P['magic']) != fcs.ARM_MAGIC or params.get(P['flag']) not in (0, 1):
            raise TransportError(fcs.BAD_PARAMS)
        if params[P['flag']] and self.arm_refuses is not None:
            raise TransportError(self.arm_refuses)
        self.armed = params[P['flag']]
        if self.armed and self.mount == 'blank':
            self.mount = 'mounted'                                  # (the armed mount formats a blank store)
        return {R['armed']: self.armed}

    def do_list(self, params):
        start, count = min(params.get(P['start'], 0), STORE.n), params.get(P['count'], 16)   # (the Floor's clamp)
        if not 0 < count <= 16:
            raise TransportError(fcs.BAD_PARAMS)
        places = self.versions and params.get(P['places'], 0)
        if places not in (0, 1, False):
            raise TransportError(fcs.BAD_PARAMS)
        if places and P['idx'] in params and not STORE.lo <= params[P['idx']] <= STORE.hi:
            raise TransportError(fcs.BAD_INDEX)
        items = [] if self.mount != 'mounted' else [
            {R['idx']: i, R['kind']: fcs.kind_word(f.get('kind', 1), f.get('layers')), R['name']: f['name'].encode(),
             R['cid']: f['cid'], R['length']: len(f['data']), R['crc']: f['crc'], R['layout']: STORE.layout,
             R['state']: f['state']}
            for i, f in sorted(self.files.items())]
        if places:
            for item in items:
                item[R['place']] = 0                                # (file n: place 0, no amp key)
            if self._vmount():                                      # (a region not mounted: no slots, no refusal)
                items += [{R['idx']: n, R['place']: k, R['state']: f['state']} if f['state'] in self.BARE else
                          {R['idx']: n, R['kind']: fcs.kind_word(f['kind'], f['layers']), R['name']: f['name'].encode(),
                           R['cid']: f['cid'], R['length']: len(f['data']), R['crc']: f['crc'],
                           R['layout']: STORE.layout if f['kind'] == 1 else 0,
                           R['state']: f['state'], R['place']: k, R['amp']: f['amp']}
                          for (n, k), f in sorted(self.region.items())]
            items.sort(key=lambda item: (item[R['idx']], item[R['place']]))
            if isinstance(params.get(P['idx']), int):
                items = [item for item in items if item[R['idx']] == params[P['idx']]]
        return {R['total']: len(items), R['entries']: items[start:start + count]}

    def do_summary(self, params):
        if not self.versions:
            raise TransportError(fcs.BAD_PARAMS)                    # (v0.10.0: no such operation)
        numbers = {}
        if self.mount == 'mounted':
            for i in self.files:
                numbers.setdefault(i, [0, 0, 0])[0] |= 1
        if self._vmount():                                          # (a region not mounted: file n only, no refusal)
            for (n, k), f in sorted(self.region.items()):
                numbers.setdefault(n, [0, 0, 0])[0] |= 1 << k
                if f['state'] in self.BARE:
                    numbers[n][2] |= 1 << k                         # bad: damaged or not ours
                elif not numbers[n][1]:
                    numbers[n][1] = f['amp']                        # (the first other slot's)
        entries = [{R['idx']: n, R['mask']: mask, R['bad']: bad, R['amp']: amp}
                   for n, (mask, amp, bad) in sorted(numbers.items())]
        return {R['total']: len(entries), R['entries']: entries}

    def amp_at(self, n):
        """The amp id of the readable version files at number n (state ok or needs-resend; None: none), the Floor's
        BEGIN scan: a damaged, not-ours or needs-fix slot is not another amp."""
        return next((f['amp'] for (i, _), f in sorted(self.region.items()) if i == n and f['state'] in (0, 3)), None)

    def damage(self, n, variant, state=1):
        """Make the version slot of `variant` at n damaged (state 1), or not ours (2): the Floor lists either without its
        header (amp id, store id, name, kind)."""
        self.region[(n, fcs.VERSION_PLACES[variant])]['state'] = state

    @staticmethod
    def place_of(kind, layers):
        for variant, (k, lay) in fcs.VARIANTS.items():
            if k == kind and (lay or 0) == (layers or 0):
                return fcs.VERSION_PLACES[variant]
        return None

    def put_version(self, n, variant, cid, amp, data=b'v', name='Version', state=0):
        """Set up a version file at number n (a test's starting store)."""
        kind, layers = fcs.VARIANTS[variant]
        self.region[(n, fcs.VERSION_PLACES[variant])] = dict(cid=cid, name=name, crc=zlib.crc32(data), data=data,
                                                            state=state, kind=kind, layers=layers, amp=amp)

    def put_file(self, n, cid, variant='full', data=b'x', name='There', state=0):
        """Set up a file at file n (a v0.10.0 capture)."""
        kind, layers = fcs.VARIANTS[variant]
        self.files[n] = dict(cid=cid, name=name, crc=zlib.crc32(data), data=data, state=state, kind=kind, layers=layers)

    def do_begin(self, params):
        if self.versions and P['amp'] in params:
            return self._begin_version(params)
        idx, flag = params[P['idx']], params.get(P['flag'])
        if idx == -1:
            idx = next((i for i in range(STORE.lo, STORE.hi + 1) if i not in self.files), None)
            if idx is None:
                raise TransportError(fcs.STORE_FULL)
        if not STORE.lo <= idx <= STORE.hi:
            raise TransportError(fcs.BAD_INDEX)
        if (idx in self.files or any(f['cid'] == params[P['cid']] for f in self.files.values())) and not flag:
            raise TransportError(fcs.OCCUPIED)
        kind, layers = fcs.split_kind(params.get(P['kind'], 1))
        self.staging = dict(token=params[P['token']], idx=idx, total=params[P['total']], crc=params[P['crc']],
                            cid=params[P['cid']], name=params[P['name']].decode(), data=b'', replace=bool(flag),
                            kind=kind, layers=layers)
        return {R['token']: params[P['token']], R['idx']: idx, R['put_max']: self.put_max}

    def _begin_version(self, params):
        idx, flag, amp = params.get(P['idx']), params.get(P['flag']), params[P['amp']]
        if not isinstance(amp, int) or isinstance(amp, bool) or not 0 < amp < 1 << 32 or idx in (None, -1):
            raise TransportError(fcs.BAD_PARAMS)
        if not isinstance(idx, int) or not STORE.lo <= idx <= STORE.hi:
            raise TransportError(fcs.BAD_INDEX)
        kind, layers = fcs.split_kind(params[P['kind']])
        place = self.place_of(kind, layers)
        if place is None:
            raise TransportError(fcs.REFUSED)                       # (a layer byte no version has)
        if self._vmount():                                          # (not mounted: the session starts, COMMIT says)
            there = self.amp_at(idx)
            if there is not None and there != amp:
                raise TransportError(fcs.AMP_OTHER)
            held = self.region.get((idx, place))
            if held is not None and not flag:
                raise TransportError(fcs.OUT_OF_STEP if held['state'] == 4 else fcs.OCCUPIED)
        self.staging = dict(token=params[P['token']], idx=idx, total=params[P['total']], crc=params[P['crc']],
                            cid=params[P['cid']], name=params[P['name']].decode(), data=b'', replace=bool(flag),
                            kind=kind, layers=layers, amp=amp, place=place)
        return {R['token']: params[P['token']], R['idx']: idx, R['put_max']: self.put_max}

    def do_put(self, params):
        s = self.staging
        assert s and params[P['token']] == s['token']
        data = params[P['data']]
        assert len(data) <= self.put_max
        if params[P['offset']] != len(s['data']):
            raise TransportError(fcs.OUT_OF_STEP)
        s['data'] += data
        return {R['next_offset']: len(s['data'])}

    def do_commit(self, params):
        s = self.staging
        if not self.armed:
            raise TransportError(fcs.LOCKED)
        assert s and params[P['token']] == s['token'] and bool(params.get(P['flag'])) == s['replace']
        if len(s['data']) != s['total'] or zlib.crc32(s['data']) != s['crc']:
            raise TransportError(fcs.CRC_MISMATCH)
        if 'amp' in s:                                              # (a version: its slot in the region; the amp
            if not self._vmount():                                  # was checked at BEGIN only, as on the Floor)
                raise TransportError(fcs.NOT_MOUNTED)
            self.region[(s['idx'], s['place'])] = dict(cid=s['cid'], name=s['name'], crc=s['crc'], data=s['data'],
                                                       state=0, kind=s['kind'], layers=s['layers'], amp=s['amp'])
            self.staging = None
            self.commits += 1
            return {R['idx']: s['idx'], R['crc']: s['crc']}
        self.files[s['idx']] = dict(cid=s['cid'], name=s['name'], crc=s['crc'], data=s['data'], state=0,
                                    kind=s.get('kind', 1), layers=s.get('layers'))
        self.staging = None
        self.commits += 1
        return {R['idx']: s['idx'], R['crc']: s['crc']}

    def do_abort(self, params):
        self.staging = None
        return {R['next_offset']: 0}

    def do_delete(self, params):
        if not self.armed:
            raise TransportError(fcs.LOCKED)
        idx = params[P['idx']]
        if self.versions and P['place'] in params:
            if not 1 <= params[P['place']] <= 5:
                raise TransportError(fcs.BAD_PARAMS)
            if not STORE.lo <= idx <= STORE.hi:
                raise TransportError(fcs.BAD_INDEX)
            if not self._vmount():
                raise TransportError(fcs.NOT_MOUNTED)
            key = (idx, params[P['place']])
            if key not in self.region:
                raise TransportError(fcs.BAD_INDEX)
            if P['cid'] in params:                                  # (an id that is sent must match; a damaged slot
                if self.region[key]['state'] == 1:                  # has none to match: -3)
                    raise TransportError(fcs.BAD_PARAMS)
                if params[P['cid']] != self.region[key]['cid']:
                    raise TransportError(fcs.BAD_INDEX)
            elif self.region[key]['state'] != 1:                    # (without one: a damaged slot only; not ours -3)
                raise TransportError(fcs.BAD_PARAMS)
            del self.region[key]
            return {R['idx']: idx}
        if idx not in self.files:
            raise TransportError(fcs.BAD_INDEX)
        # as the firmware's op_delete / ce_delete: the damaged flag clears a damaged (G/G) file and nothing else; without
        # it a damaged file is refused and the id must be the file's own
        if params.get(P['flag']) == 1:
            if self.files[idx]['state'] != 1:
                raise TransportError(fcs.BAD_PARAMS)
        else:
            if self.files[idx]['state'] == 1:
                raise TransportError(fcs.BAD_PARAMS)
            if params.get(P['cid']) != self.files[idx]['cid']:
                raise TransportError(fcs.BAD_INDEX)
        del self.files[idx]
        return {R['idx']: idx}

    def do_read(self, params):
        f = self.files[params[P['idx']]]
        return f['data'][params[P['offset']]:params[P['offset']] + params[P['length']]]

    def do_select(self, params):
        return {R['idx']: params[P['idx']]}


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def client(floor=None, store=STORE, **kw):
    floor = floor or FakeFloor()
    return StoreClient(floor, store, token=iter(range(1, 100)).__next__, **kw), floor


class UploadTests(unittest.TestCase):
    def test_a_long_name_is_cut_on_a_character_boundary(self):
        # (63 bytes of a name of two-byte letters would end in half of one)
        raw, meta = capture(name='é' * 40 + ' amp')
        c, floor = client()
        self.assertTrue(c.upload(raw, meta).ok)
        name = floor.params('BEGIN')[0][P['name']]
        self.assertLessEqual(len(name), 63)
        self.assertEqual(name.decode('utf-8'), 'é' * 31)           # whole letters only (62 bytes)
        self.assertEqual(len(name), 62)
        raw, meta = capture(seed=2, name='x' * 100)
        self.assertTrue(c.upload(raw, meta).ok)
        self.assertEqual(len(floor.params('BEGIN')[-1][P['name']]), 63)       # plain text still gets all 63 bytes

    def test_upload_sequence_and_chunking_at_put_max(self):
        raw, meta = capture()
        c, floor = client()
        result = c.upload(raw, meta)
        self.assertEqual((result.ok, result.status, result.idx, result.message), (True, 'ok', 1, 'Model 1'))
        self.assertEqual(floor.ops(), ['INFO', 'BEGIN'] + ['PUT'] * 51 + ['COMMIT', 'LIST'])
        puts = floor.params('PUT')
        self.assertEqual([p[P['offset']] for p in puts], list(range(0, RAW_LEN, 960)))
        self.assertEqual([len(p[P['data']]) for p in puts], [960] * 50 + [428])
        self.assertEqual(b''.join(p[P['data']] for p in puts), raw)
        self.assertEqual(floor.files[1]['data'], raw)

    def test_chunk_edges(self):
        for size, chunks in ((1, [1]), (30, [30]), (31, [31]), (32, [32]), (959, [959]), (960, [960]),
                             (961, [960, 1]), (1920, [960, 960]), (1921, [960, 960, 1])):
            with self.subTest(size=size):
                raw, meta = capture(size=size)
                c, floor = client()
                self.assertTrue(c.upload(raw, meta).ok)
                self.assertEqual([len(p[P['data']]) for p in floor.params('PUT')], chunks)

    def test_smaller_put_max_from_the_store_or_the_begin_reply(self):
        raw, meta = capture(size=2000)
        c, floor = client(store=FloorStore(**{**STORE.__dict__, 'put_max': 480}), floor=FakeFloor(put_max=480))
        self.assertTrue(c.upload(raw, meta).ok)
        self.assertEqual([len(p[P['data']]) for p in floor.params('PUT')], [480, 480, 480, 480, 80])
        c, floor = client(floor=FakeFloor(put_max=700))          # the Floor says 700 although 0x4f said 960
        self.assertTrue(c.upload(raw, meta).ok)
        self.assertEqual([len(p[P['data']]) for p in floor.params('PUT')], [700, 700, 600])

    def test_begin_carries_the_capture_and_commit_none_of_it(self):
        raw, meta = capture()
        c, floor = client()
        c.upload(raw, meta)
        begin, commit = floor.params('BEGIN')[0], floor.params('COMMIT')[0]
        self.assertEqual({k: begin[k] for k in (P['kind'], P['total'], P['crc'], P['cid'], P['layout'], P['vmap'],
                                                P['idx'], P['name'])},
                         {P['kind']: 1, P['total']: RAW_LEN, P['crc']: zlib.crc32(raw), P['cid']: meta['cid'],
                          P['layout']: STORE.layout, P['vmap']: STORE.vmap, P['idx']: -1, P['name']: b'Capture 1'})
        self.assertNotIn(P['flag'], begin)
        self.assertEqual(set(commit), {P['op'], P['token']})
        self.assertEqual(commit[P['token']], begin[P['token']])

    def test_resend_to_a_known_index_replaces(self):
        raw, meta = capture()
        c, floor = client()
        self.assertEqual(c.upload(raw, meta).idx, 1)
        raw2, meta2 = capture(seed=2)
        meta2['cid'] = meta['cid']                                   # the same capture, new values
        result = c.upload(raw2, meta2, replace_idx=1)
        self.assertEqual((result.ok, result.idx), (True, 1))
        begin, commit = floor.params('BEGIN')[1], floor.params('COMMIT')[1]
        self.assertEqual((begin[P['idx']], begin[P['flag']], commit[P['flag']]), (1, 1, 1))
        self.assertEqual(floor.ops()[-1], 'LIST')                    # confirmed by a LIST
        self.assertEqual((len(floor.files), floor.files[1]['data']), (1, raw2))

    def test_replace_index_outside_the_store_sends_nothing(self):
        raw, meta = capture()
        for idx in (0, 129, 130, -1, True):
            c, floor = client()
            self.assertFalse(c.upload(raw, meta, replace_idx=idx).ok)
            self.assertEqual(floor.log, [])

    def test_ids_may_be_text_or_numbers(self):
        raw, meta = capture(layout=f'{STORE.layout:08x}', vmap=hex(STORE.vmap), cid=(b'\x07' * 16).hex())
        c, floor = client()
        self.assertTrue(c.upload(raw, meta).ok)
        self.assertEqual(floor.params('BEGIN')[0][P['cid']], b'\x07' * 16)

    def test_a_reply_that_names_its_keys_is_read_too(self):
        class Named(FakeFloor):
            def request(self, cmd, params):
                result = super().request(cmd, params)
                names = {v: k for k, v in R.items()}
                if OPS[params[P['op']]] == 'INFO':      # (R's numbers repeat across replies: INFO's own names)
                    names = {R[k]: k for k in ('fmt', 'n', 'file_max', 'put_max', 'mounted', 'free', 'staging', 'uptime_ok',
                                               'layout', 'armed', 'vmap', 'idle_st', *fcs.INFO_EXTRAS)}
                if isinstance(result, dict) and OPS[params[P['op']]] in ('INFO', 'BEGIN'):
                    return {names[k]: v for k, v in result.items()}
                return result
        raw, meta = capture()
        c, floor = client(Named())
        self.assertTrue(c.upload(raw, meta).ok)


class ErrorTests(unittest.TestCase):
    CODES = (-3, -32, -46, -60, -61, -62, -63, -64, -65, -66, -67)
    WHERE = (('BEGIN', 1), ('PUT', 2), ('COMMIT', 1))

    def test_each_error_code_aborts_and_retries_once(self):
        raw, meta = capture()
        for code in self.CODES:
            for op, n in self.WHERE:
                with self.subTest(code=code, op=op):
                    c, floor = client(FakeFloor(fail={(op, n): code}))
                    result = c.upload(raw, meta)
                    self.assertTrue(result.ok, result)
                    self.assertEqual(result.attempts, 2)
                    ops = floor.ops()
                    self.assertEqual(ops.count('BEGIN'), 2)
                    self.assertEqual(ops.count('ABORT'), 1)
                    # the ABORT comes straight after the failed request (and a LIST after a COMMIT error)
                    failed = ops.index(op) if op != 'PUT' else ops.index('PUT') + 1
                    self.assertEqual(ops[failed + 1], 'ABORT' if op != 'COMMIT' else 'ABORT')
                    self.assertEqual(floor.commits, 1)

    def test_each_error_code_then_reports_after_the_retry(self):
        raw, meta = capture()
        rows = {-32: ('busy', BUSY_MESSAGE), -61: ('full', FULL_MESSAGE)}
        for code in self.CODES:
            for op, n in self.WHERE:
                with self.subTest(code=code, op=op):
                    c, floor = client(FakeFloor(fail={(op, n): code, (op, n + (2 if op == 'PUT' else 1)): code}))
                    result = c.upload(raw, meta)
                    status, message = rows.get(code, ('failed', None))
                    self.assertEqual((result.ok, result.status, result.code, result.attempts), (False, status, code, 2))
                    if message:
                        self.assertEqual(result.message, message)
                    else:
                        self.assertTrue(result.message.startswith('Upload failed'))
                    self.assertTrue(result.keep_queued)
                    self.assertEqual((floor.ops().count('BEGIN'), floor.ops().count('ABORT'), floor.commits),
                                     (2, 2, 0))

    def test_failed_before_the_commit_says_nothing_changed(self):
        raw, meta = capture()
        c, _ = client(FakeFloor(fail={('PUT', 2): -65, ('PUT', 4): -65}))
        self.assertEqual(c.upload(raw, meta).message, fcs.FAILED_MESSAGE)
        c, _ = client(FakeFloor(fail={('COMMIT', 1): -65, ('COMMIT', 2): -65}))
        self.assertEqual(c.upload(raw, meta).message, fcs.FAILED_AFTER_COMMIT_MESSAGE)

    def test_a_commit_whose_reply_was_lost_is_found_by_the_list(self):
        raw, meta = capture()
        c, floor = client(FakeFloor(fail={('COMMIT', 1): 'lost'}))
        result = c.upload(raw, meta)
        self.assertEqual((result.ok, result.idx, result.attempts), (True, 1, 1))
        self.assertEqual((floor.ops().count('BEGIN'), floor.commits), (1, 1))

    def test_a_capture_the_floor_has_but_cannot_play_is_replaced_at_its_number(self):
        raw, meta = capture()
        floor = FakeFloor()
        floor.files[12] = dict(cid=meta['cid'], name='old', crc=1, data=b'x' * 10, state=3)      # needs re-send
        c, _ = client(floor)
        result = c.upload(raw, meta)                                # BEGIN: -67 (already stored), then REPLACE at 12
        self.assertEqual((result.ok, result.idx, result.attempts), (True, 12, 2))
        self.assertEqual(floor.params('BEGIN')[1][P['idx']], 12)
        self.assertEqual(floor.files[12]['data'], raw)

    def test_a_capture_already_good_on_the_floor_is_a_success(self):
        raw, meta = capture()
        floor = FakeFloor()
        self.assertTrue(client(floor)[0].upload(raw, meta).ok)
        result = client(floor)[0].upload(raw, meta)                 # a second launch: -67, the LIST finds it
        self.assertEqual((result.ok, result.idx, floor.commits), (True, 1, 1))

    def test_no_answer_with_a_dead_link_is_not_retried(self):
        raw, meta = capture()
        c, floor = client(FakeFloor(fail={('BEGIN', 1): 'silent', ('ABORT', 1): 'silent'}))
        result = c.upload(raw, meta)
        self.assertEqual((result.ok, result.status, result.message), (False, 'busy', BUSY_MESSAGE))
        self.assertEqual(floor.ops(), ['INFO', 'BEGIN', 'ABORT'])

    def test_no_answer_with_a_live_link_is_retried(self):
        raw, meta = capture()
        c, floor = client(FakeFloor(fail={('PUT', 5): 'silent'}))
        self.assertTrue(c.upload(raw, meta).ok)
        self.assertEqual(floor.ops().count('BEGIN'), 2)

    def test_status_zero_with_an_empty_result_is_a_failure(self):
        raw, meta = capture()
        for op in ('BEGIN', 'PUT', 'COMMIT'):
            with self.subTest(op=op, once=True):                    # the first attempt fails, the second passes
                c, floor = client(FakeFloor(fail={(op, 1): 'empty'}))
                result = c.upload(raw, meta)
                self.assertEqual((result.ok, result.attempts), (True, 2))
            with self.subTest(op=op, twice=True):
                c, floor = client(FakeFloor(fail={(op, 1): 'empty', (op, 2 if op != 'PUT' else 2): 'empty'}))
                result = c.upload(raw, meta)
                self.assertEqual((result.ok, result.status, result.attempts), (False, 'failed', 2))
                self.assertEqual(floor.ops().count('ABORT'), 2)
        with self.subTest(op='LIST', once=True):                    # the confirming LIST is empty: the next one finds it
            c, floor = client(FakeFloor(fail={('LIST', 1): 'empty'}))
            self.assertEqual((c.upload(raw, meta).ok, floor.commits), (True, 1))
        with self.subTest(op='LIST', always=True):                  # never confirmed: a failure, the capture not sent again
            c, floor = client(FakeFloor(fail={('LIST', n): 'empty' for n in range(1, 9)}))
            result = c.upload(raw, meta)
            self.assertEqual((result.ok, result.status, result.message), (False, 'failed', fcs.FAILED_AFTER_COMMIT_MESSAGE))
            self.assertEqual(floor.commits, 1)

    def test_an_empty_info_or_list_is_a_failure(self):
        for empty in ({}, None, b'', []):
            with self.subTest(empty=empty):
                class Quiet(FakeFloor):
                    def request(self, cmd, params):
                        super().request(cmd, params)
                        return empty
                c, floor = client(Quiet())
                self.assertFalse(c.info().ok)
                self.assertFalse(c.list().ok)
                raw, meta = capture()
                self.assertFalse(c.upload(raw, meta).ok)
                self.assertEqual(floor.ops().count('BEGIN'), 0)     # INFO failed first: nothing begun

    def test_an_empty_store_lists_as_a_map_not_an_empty_result(self):
        c, _ = client()
        result = c.list()
        self.assertEqual((result.ok, result.data), (True, []))

    def test_an_empty_list_is_checked_with_info_and_a_full_one_is_not(self):
        c, floor = client()
        self.assertEqual((c.list().ok, floor.ops()), (True, ['LIST', 'INFO', 'LIST']))
        raw, meta = capture()
        c.upload(raw, meta)
        floor.log.clear()
        self.assertEqual((len(c.list().data), floor.ops()), (1, ['LIST']))

    def test_a_blank_store_lists_empty_and_takes_the_first_write(self):
        c, floor = client(FakeFloor(mount='blank'))
        self.assertEqual(c.info().data['store'], 'blank')
        result = c.list()
        self.assertEqual((result.ok, result.status, result.data), (True, 'ok', []))
        self.assertNotIn('ARM_WRITES', floor.all_ops())                     # (reading never formats it)
        raw, meta = capture()
        self.assertTrue(c.upload(raw, meta).ok)                             # (the armed mount formats it)
        self.assertEqual((floor.mount, [e.idx for e in c.list().data]), ('mounted', [STORE.lo]))

    def test_an_unmounted_store_is_not_an_empty_one(self):
        # a card read error, a store of another format, an INFO that does not say: its empty LIST says nothing
        for mount in ('foreign', 'given-up', 'unsaid'):
            with self.subTest(mount=mount):
                floor = FakeFloor(mount=mount)
                floor.files[5] = dict(cid=bytes(range(16)), name='There', crc=0, data=b'x', state=0)
                c, _ = client(floor)
                result = c.list()
                self.assertEqual((result.ok, result.status, result.message), (False, 'not-mounted', NOT_MOUNTED_MESSAGE))
                self.assertTrue(result.keep_queued)
                self.assertEqual(c.info().data['store'], 'unmounted')
                self.assertNotIn('ARM_WRITES', floor.all_ops())

    def test_an_unmounted_store_is_never_written_or_read_as_empty(self):
        for mount in ('foreign', 'given-up', 'unsaid'):
            with self.subTest(mount=mount):
                c, floor = client(FakeFloor(mount=mount))
                raw, meta = capture()
                results = (c.delete(meta['cid'], 5), c.upload(raw, meta), c.read(5))
                self.assertEqual([r.status for r in results], ['not-mounted'] * 3)       # (never "absent": not there)
                self.assertFalse({'ARM_WRITES', 'BEGIN', 'DELETE', 'READ'} & set(floor.all_ops()), floor.all_ops())
        c, floor = client(FakeFloor(mount='pending'))
        self.assertEqual((c.delete(capture()[1]['cid']).status, c.upload(*capture()).status), ('busy', 'busy'))
        self.assertNotIn('ARM_WRITES', floor.all_ops())

    def test_a_store_the_floor_has_not_looked_at_yet_is_busy(self):
        c, _ = client(FakeFloor(mount='pending'))
        self.assertEqual((c.list().status, c.info().data['store']), ('busy', 'pending'))

    def test_a_store_mounted_after_the_list_is_listed_again(self):
        floor = FakeFloor(mount='late')
        floor.files[5] = dict(cid=bytes(range(16)), name='There', crc=0, data=b'x', state=0)
        c, _ = client(floor)
        result = c.list()
        self.assertEqual((result.ok, [e.idx for e in result.data], floor.ops()), (True, [5], ['LIST', 'INFO', 'LIST']))

    def test_mount_state_reads_the_low_byte_of_key_35(self):
        cases = {(1, None): 'mounted', (2, None): 'mounted', (0, 2): 'blank', (0, 2 | 7 << 8): 'blank', (0, 0): 'pending',
                 (0, 3 | 1 << 8): 'unmounted', (0, 4 | 4 << 8): 'unmounted', (0, None): 'unmounted',
                 (None, 2): 'unmounted', (0, 5): 'unmounted'}
        for (mounted, idle), want in cases.items():
            with self.subTest(mounted=mounted, idle=idle):
                self.assertEqual(fcs.mount_state({'mounted': mounted, 'idle_st': idle}), want)

    def test_a_bad_put_reply_is_a_failure(self):
        raw, meta = capture()

        class Wrong(FakeFloor):
            def do_put(self, params):
                super().do_put(params)
                return {R['next_offset']: 7}
        c, floor = client(Wrong())
        self.assertFalse(c.upload(raw, meta).ok)
        self.assertEqual(floor.ops().count('ABORT'), 2)

    def test_the_floor_not_up_long_enough_is_busy_without_a_begin(self):
        raw, meta = capture()
        c, floor = client(FakeFloor(uptime_ok=0))
        result = c.upload(raw, meta)
        self.assertEqual((result.status, result.message), ('busy', BUSY_MESSAGE))
        self.assertEqual(floor.ops(), ['INFO'])


class GuardTests(unittest.TestCase):
    def test_a_0x4f_reply_without_a_store_sends_no_0x13(self):
        reply = {'fmt': 1, 'blocks': [[380, 3250]], 'feat': ['pair']}
        firmware = floor_firmware.from_identity(reply)
        self.assertIsNone(firmware.store)
        raw, meta = capture()
        floor = FakeFloor()
        c = StoreClient(floor, firmware.store)
        results = [c.info(), c.list(), c.upload(raw, meta), c.upload(raw, meta, replace_idx=9), c.select(9),
                   c.delete(meta['cid']), c.read(9), *c.upload_queue([(raw, meta, None)])]
        self.assertTrue(all(r.status == 'no-store' and not r.ok and not r.keep_queued for r in results))
        self.assertEqual(floor.log, [])
        self.assertEqual(StoreClient(floor).upload(raw, meta).status, 'no-store')       # the default is no store

    def test_no_store_never_opens_the_link(self):
        opened = []
        transport = PrelaunchTransport('tools', find=lambda: opened.append('find') or 'floor',
                                       opener=lambda p: opened.append('open'))
        StoreClient(transport, None).info()
        self.assertEqual(opened, [])

    def test_a_layout_or_value_map_mismatch_sends_nothing(self):
        for field_, value in (('layout', STORE.layout + 1), ('vmap', STORE.vmap ^ 1), ('layout', 'zz'), ('vmap', None)):
            with self.subTest(field=field_, value=value):
                raw, meta = capture(**{field_: value})
                c, floor = client()
                result = c.upload(raw, meta)
                self.assertFalse(result.ok)
                self.assertTrue(result.keep_queued)
                self.assertEqual(floor.log, [])
        raw, meta = capture(vmap=STORE.vmap + 1)
        self.assertEqual(client()[0].upload(raw, meta).message, MISMATCH_MESSAGE)

    def test_a_capture_the_client_cannot_send_sends_nothing(self):
        raw, meta = capture()
        for bad_raw, bad_meta in ((b'', meta), (None, meta), ('text', meta), (raw, None), (raw, {}),
                                  (raw, {**meta, 'cid': b'short'}), (raw, {**meta, 'crc32': 5})):
            with self.subTest(raw=type(bad_raw), meta=bad_meta and sorted(bad_meta)):
                c, floor = client()
                result = c.upload(bad_raw, bad_meta)
                self.assertFalse(result.ok)
                self.assertEqual(floor.log, [])

    def test_nothing_raises_into_the_launcher(self):
        raw, meta = capture()

        class Broken:
            def __init__(self, error):
                self.error = error

            def request(self, cmd, params):
                raise self.error
        for error in (RuntimeError('boom'), OSError('gone'), KeyError('k'), ValueError(), TransportError(-999)):
            with self.subTest(error=error):
                c = StoreClient(Broken(error), STORE)
                for call in (c.info, c.list, lambda: c.upload(raw, meta), lambda: c.select(9),
                             lambda: c.delete(meta['cid']), lambda: c.read(9)):
                    self.assertFalse(call().ok)
        for odd in ('text', 5, [1], [[]], {1: 2}, {R['idx']: 'x'}, b'x'):
            with self.subTest(odd=odd):
                class Odd(FakeFloor):
                    def request(self, cmd, params):
                        return odd
                c = StoreClient(Odd(), STORE)
                for call in (c.info, c.list, lambda: c.upload(raw, meta), lambda: c.select(9),
                             lambda: c.delete(meta['cid']), lambda: c.read(9)):
                    call()

    def test_list_pages_at_sixteen(self):
        floor = FakeFloor()
        for i in range(8, 8 + 40):
            floor.files[i] = dict(cid=bytes([i]) * 16, name=f'n{i}', crc=i, data=b'd', state=0)
        result = client(floor)[0].list()
        self.assertEqual([e.idx for e in result.data], list(range(8, 48)))
        self.assertEqual([(p[P['start']], p[P['count']]) for p in floor.params('LIST')], [(0, 16), (16, 16), (32, 16)])
        self.assertIsInstance(result.data[0], StoreEntry)
        self.assertEqual((result.data[0].name, result.data[0].state), ('n8', 'ok'))


class TimeCapTests(unittest.TestCase):
    def queue(self, n):
        return [capture(seed=i + 1) + (None,) for i in range(n)]

    def test_the_cap_stops_the_queue_after_the_capture_in_hand(self):
        clock = Clock()

        class Slow(FakeFloor):
            def do_commit(self, params):
                clock.now += 12                                     # each capture takes 12 s
                return super().do_commit(params)
        floor = Slow()
        c, _ = client(floor, clock=clock, time_cap=30)
        results = c.upload_queue(self.queue(5))
        self.assertEqual([r.status for r in results], ['ok', 'ok', 'ok', 'time-cap', 'time-cap'])   # 0, 12, 24 start
        self.assertEqual(floor.commits, 3)
        sent = len(floor.log)
        self.assertTrue(all(r.keep_queued for r in results[3:]))
        c.upload(*capture(seed=9))
        self.assertEqual(len(floor.log), sent)                      # nothing more after the cap

    def test_no_retry_starts_after_the_cap(self):
        clock = Clock()

        class Slow(FakeFloor):
            def do_begin(self, params):
                clock.now += 31
                raise TransportError(fcs.WRITE_FAILED)
        floor = Slow()
        result = client(floor, clock=clock, time_cap=30)[0].upload(*capture())
        self.assertEqual(floor.ops().count('BEGIN'), 1)
        self.assertEqual((result.ok, result.attempts), (False, 1))

    def test_a_capture_in_hand_stops_at_the_hard_limit(self):
        clock = Clock()

        class Hang(FakeFloor):
            def do_put(self, params):
                clock.now += 8                                      # a stuck link: every PUT takes 8 s
                return super().do_put(params)
        floor = Hang()
        result = client(floor, clock=clock, time_cap=30)[0].upload(*capture())
        self.assertEqual((result.ok, result.status), (False, 'time-cap'))
        self.assertLess(len(floor.params('PUT')), 6)
        self.assertEqual(floor.ops().count('BEGIN'), 1)

    def test_no_cap(self):
        clock = Clock()
        c, floor = client(clock=clock, time_cap=None)
        clock.now += 1e6
        self.assertTrue(c.upload(*capture()).ok)


def gate(floor):
    """What the gate requests of a session were: [1, 0, 1, 0 ...] (arm, lock)."""
    return floor.gate_log()


class WriteGateTests(unittest.TestCase):
    """The editor arms the Floor's write gate (0x48 + "WRIT") for each write and locks it again in a `finally`;
    the firmware locks it by itself too, so a gate already locked is normal."""

    def test_an_upload_is_armed_before_the_write_and_locked_after_it(self):
        raw, meta = capture()
        c, floor = client()
        self.assertTrue(c.upload(raw, meta).ok)
        self.assertEqual(floor.all_ops(), ['INFO', 'ARM_WRITES', 'BEGIN'] + ['PUT'] * 51 + ['COMMIT', 'LIST', 'ARM_WRITES'])
        arm, lock = floor.params('ARM_WRITES')
        self.assertEqual(arm, {P['op']: 0x48, 12: 0x57524954, 13: 1})
        self.assertEqual(lock, {P['op']: 0x48, 12: 0x57524954, 13: 0})          # the lock carries the word too
        self.assertEqual((floor.armed, c.arms, c.lock_unconfirmed, c.locked), (0, 1, 0, False))

    def test_the_contract_numbers(self):
        self.assertEqual((fcs.OP['ARM_WRITES'], fcs.ARM_MAGIC, fcs.P['magic'], fcs.P['flag'], fcs.R['armed']),
                         (0x48, int.from_bytes(b'WRIT', 'big'), 12, 13, 14))
        self.assertNotIn(0x48, fcs.DEBUG_OPS)
        self.assertEqual(fcs.DEBUG_OPS, {0x40, 0x41, 0x42, 0x43, 0x44, 0x49, 0x4A})

    def test_a_gate_the_firmware_already_locked_is_fine(self):
        raw, meta = capture()
        for auto in (True, False):
            with self.subTest(auto_relock=auto):
                c, floor = client(FakeFloor(auto_relock=auto))
                self.assertTrue(c.upload(raw, meta).ok)
                self.assertEqual((gate(floor), floor.armed, c.lock_unconfirmed), ([1, 0], 0, 0))
                c.lock_unconfirmed = 0
                self.assertTrue(c._lock())                                     # locking a locked gate answers locked again

    def test_each_write_of_a_queue_arms_for_itself(self):
        # the firmware locks the gate after each COMMIT / DELETE, so a queue needs one arm per write
        for auto in (True, False):
            with self.subTest(auto_relock=auto):
                c, floor = client(FakeFloor(auto_relock=auto))
                results = c.upload_queue([capture(seed=i) + (None,) for i in (1, 2, 3)])
                self.assertEqual([r.ok for r in results], [True] * 3)
                self.assertEqual((gate(floor), floor.commits, floor.armed), ([1, 0] * 3, 3, 0))
                self.assertTrue(c.delete(bytes([2]) * 16).ok)
                self.assertTrue(c.delete(bytes([1]) * 16).ok)
                self.assertEqual((gate(floor), floor.armed), ([1, 0] * 5, 0))

    def test_the_lock_follows_every_way_a_write_can_fail(self):
        raw, meta = capture()
        cases = {'a PUT the Floor refuses': {('PUT', n): -65 for n in (2, 54)},
                 'a COMMIT it refuses': {('COMMIT', 1): -65, ('COMMIT', 2): -65},
                 'a BEGIN that gets no answer': {('BEGIN', 1): 'silent', ('ABORT', 1): 'silent'},
                 'a full store': {('BEGIN', 1): -61, ('BEGIN', 2): -61},
                 'a COMMIT whose reply is lost': {('COMMIT', 1): 'lost'}}
        for what, fail in cases.items():
            with self.subTest(what):
                c, floor = client(FakeFloor(fail=fail))
                c.upload(raw, meta)
                self.assertEqual(floor.all_ops()[-1], 'ARM_WRITES')
                self.assertEqual(floor.gate_log()[-1], 0)
                self.assertEqual(floor.gate_log().count(0), 1)                 # one lock at the end, not one per attempt
                self.assertEqual(floor.armed, 0)

    def test_the_lock_follows_an_error_that_is_not_a_store_refusal(self):
        raw, meta = capture()

        class Boom(FakeFloor):
            def do_put(self, params):
                raise RuntimeError('the fake blew up')
        c, floor = client(Boom())
        result = c.upload(raw, meta)
        self.assertEqual((result.ok, result.status), (False, 'failed'))
        self.assertEqual((floor.gate_log(), floor.armed), ([1, 0], 0))

    def test_an_arm_whose_reply_was_lost_is_still_locked(self):
        raw, meta = capture()
        c, floor = client(FakeFloor(fail={('ARM_WRITES', 1): 'lost'}))
        result = c.upload(raw, meta)
        self.assertEqual((result.ok, result.status, result.message), (False, 'busy', BUSY_MESSAGE))
        self.assertEqual((floor.all_ops(), floor.armed), (['INFO', 'ARM_WRITES', 'ARM_WRITES'], 0))
        self.assertEqual(gate(floor), [1, 0])                                  # it may have taken effect: locked at once
        self.assertFalse(c.locked)

    def test_a_refused_arm_writes_nothing_and_is_remembered(self):
        raw, meta = capture()
        for code in (fcs.BAD_PARAMS, fcs.LOCKED):
            with self.subTest(code=code):
                c, floor = client(FakeFloor(arm_refuses=code))
                results = c.upload_queue([(raw, meta, None), capture(seed=2) + (None,)])
                self.assertEqual(floor.all_ops(), ['INFO', 'ARM_WRITES', 'ARM_WRITES'])      # no BEGIN; the lock goes anyway
                self.assertEqual(gate(floor), [1, 0])
                for r in results:
                    self.assertEqual((r.ok, r.status, r.message, r.keep_queued), (False, 'locked', LOCKED_MESSAGE, True))
                self.assertEqual(results[0].code, code)
                self.assertTrue(c.locked)
                before = len(floor.log)
                c.delete(meta['cid'])
                c.upload(raw, meta)
                self.assertEqual(len(floor.log), before)                       # latched for the launch: nothing more sent

    def test_a_busy_arm_is_busy_not_locked(self):
        raw, meta = capture()
        c, floor = client(FakeFloor(arm_refuses=fcs.BUSY))
        result = c.upload(raw, meta)
        self.assertEqual((result.status, result.message, c.locked), ('busy', BUSY_MESSAGE, False))
        self.assertEqual(gate(floor), [1, 0])

    def test_a_gate_the_reply_does_not_show_open_is_a_refusal(self):
        class Liar(FakeFloor):
            def do_arm_writes(self, params):
                super().do_arm_writes(params)
                return {R['armed']: 0}
        raw, meta = capture()
        c, floor = client(Liar())
        result = c.upload(raw, meta)
        self.assertEqual((result.status, c.locked), ('locked', True))
        self.assertNotIn('BEGIN', floor.ops())

    def test_a_firmware_lock_in_the_middle_is_met_by_one_more_arm(self):
        raw, meta = capture()
        c, floor = client(FakeFloor(drop_gate={('PUT', 10)}))                  # the gate falls: COMMIT answers -68
        result = c.upload(raw, meta)
        self.assertEqual((result.ok, result.attempts, c.locked), (True, 2, False))
        self.assertEqual((gate(floor), floor.commits, floor.armed), ([1, 1, 0], 1, 0))
        self.assertEqual(floor.ops().count('ABORT'), 1)

    def test_a_second_lock_in_the_middle_fails_cleanly(self):
        raw, meta = capture()
        c, floor = client(FakeFloor(drop_gate={('PUT', 10), ('PUT', 70)}))
        result = c.upload(raw, meta)
        self.assertEqual((result.ok, result.status, result.code, result.keep_queued), (False, 'locked', fcs.LOCKED, True))
        self.assertEqual((floor.commits, floor.armed, gate(floor)[-1]), (0, 0, 0))
        self.assertEqual(floor.ops().count('BEGIN'), 2)                       # two tries, then it stops: no loop

    def test_a_delete_the_firmware_locked_first_is_re_armed_once(self):
        raw, meta = capture()
        c, floor = client()
        c.upload(raw, meta)
        floor.drop_gate = {('DELETE', 1)}
        self.assertTrue(c.delete(meta['cid']).ok)
        self.assertEqual((gate(floor), floor.files), ([1, 0, 1, 1, 0], {}))
        c, floor = client()
        c.upload(raw, meta)
        floor.drop_gate = {('DELETE', 1), ('DELETE', 2)}
        result = c.delete(meta['cid'])
        self.assertEqual((result.ok, result.status, c.locked), (False, 'locked', True))
        self.assertEqual((gate(floor), len(floor.files), floor.armed), ([1, 0, 1, 1, 0], 1, 0))

    def test_nothing_is_armed_for_what_is_not_a_write(self):
        raw, meta = capture()
        c, floor = client()
        c.upload(raw, meta)
        floor.log.clear()
        self.assertTrue(c.info().ok and c.list().ok and c.read(1).ok)
        self.assertEqual(c.delete(bytes([99]) * 16).status, 'absent')          # not on the Floor: nothing to delete
        self.assertEqual(floor.gate_log(), [])
        c, floor = client(FakeFloor(uptime_ok=0))                             # a Floor just switched on: busy before any arm
        self.assertEqual(c.upload(raw, meta).status, 'busy')
        self.assertEqual(floor.all_ops(), ['INFO'])
        clock = Clock()
        c, floor = client(clock=clock, time_cap=1)
        clock.now += 5
        self.assertEqual(c.upload(raw, meta).status, 'time-cap')
        self.assertEqual(floor.log, [])

    def test_armed_zero_in_info_is_not_a_reason_to_stop(self):
        c, floor = client(FakeFloor(armed=0))
        result = c.info()
        self.assertEqual((result.ok, result.status, result.data['armed'], c.locked), (True, 'ok', 0, False))
        self.assertTrue(c.upload(*capture()).ok)
        c, floor = client(FakeFloor(armed=1))                                  # armed by hand elsewhere: still locked after
        self.assertTrue(c.upload(*capture()).ok)
        self.assertEqual(floor.armed, 0)

    def test_a_lock_that_is_not_confirmed_is_counted_and_never_fails_the_upload(self):
        raw, meta = capture()
        c, floor = client(FakeFloor(fail={('ARM_WRITES', 2): 'silent'}))
        self.assertTrue(c.upload(raw, meta).ok)
        self.assertEqual(c.lock_unconfirmed, 1)

        class Stubborn(FakeFloor):
            def do_arm_writes(self, params):
                super().do_arm_writes(params)
                return {R['armed']: 1}                                         # says open after a lock
        c, floor = client(Stubborn())
        self.assertTrue(c.upload(raw, meta).ok)
        self.assertEqual(c.lock_unconfirmed, 1)

    def test_the_lock_is_not_held_back_by_the_time_cap(self):
        clock = Clock()

        class Slow(FakeFloor):
            def do_put(self, params):
                clock.now += 100                                               # far past the cap and its grace
                return super().do_put(params)
        raw, meta = capture()
        c, floor = client(Slow(), clock=clock, time_cap=10, hard_grace=5)
        result = c.upload(raw, meta)
        self.assertEqual(result.status, 'time-cap')
        self.assertEqual((floor.all_ops()[-1], gate(floor), floor.armed), ('ARM_WRITES', [1, 0], 0))

    def test_a_session_sends_only_the_stores_operations_and_the_gate(self):
        raw, meta = capture()
        c, floor = client()
        c.upload_queue([(raw, meta, None), capture(seed=2) + (None,)])
        c.delete(meta['cid'])
        c.read(9)
        c.list(), c.info()
        sent = {params[P['op']] for _, params in floor.log}
        self.assertLessEqual(sent, {0, 1, 2, 3, 4, 5, 6, 7, 0x48})
        self.assertFalse(sent & fcs.DEBUG_OPS)

    def test_the_developer_clients_gate_is_its_own(self):
        raw, meta = capture()
        floor = FakeFloor()
        c = StoreClient(floor, STORE, dev=True, token=iter(range(1, 100)).__next__)
        c.upload(raw, meta)
        self.assertNotIn('ARM_WRITES', floor.all_ops())


class LockedStoreTests(unittest.TestCase):
    def test_reads_and_select_work_with_the_gate_locked(self):
        floor = FakeFloor(armed=0)
        c, _ = client(floor)
        self.assertEqual(c.info().status, 'ok')
        self.assertTrue(c.list().ok)
        self.assertTrue(c.select(9).ok)

    def test_info_reports_the_state(self):
        c, _ = client(FakeFloor(armed=1))
        result = c.info()
        self.assertTrue(result.ok)
        self.assertEqual((result.data['armed'], result.data['mounted'], result.data['free'], result.data['put_max']),
                         (1, 1, 128, 960))
        self.assertEqual((result.data['layout'], result.data['vmap']), (STORE.layout, STORE.vmap))

    def test_a_refusal_of_a_firmware_without_the_write_op_is_a_locked_row(self):
        # an older firmware answers -3 to op 0x48: the row says the store would not open, nothing is written
        c, floor = client(FakeFloor(arm_refuses=fcs.BAD_PARAMS))
        result = c.upload(*capture())
        self.assertEqual((result.status, result.code, floor.commits), ('locked', fcs.BAD_PARAMS, 0))


class SplitFloor(FakeFloor):
    """Test firmware in split COMMIT mode: COMMIT answers {idx, phase 1} and the Floor writes one more step each time it
    is asked INFO; every other operation but INFO and SELECT answers -32 while that goes on."""

    def __init__(self, steps=6, fail_at=None, never=False, **kw):
        super().__init__(**kw)
        self.steps, self.fail_at, self.never = steps, fail_at, never
        self.phase, self.done, self.result, self.writing, self.last_idx = 0, 0, 0, None, 0

    def request(self, cmd, params):
        op = OPS[params[P['op']]]
        if self.phase == 1 and op not in ('INFO', 'SELECT'):
            self.log.append((op, params))
            raise TransportError(fcs.BUSY)
        return super().request(cmd, params)

    def do_commit(self, params):
        if not self.armed:
            raise TransportError(fcs.LOCKED)
        self.writing, self.phase, self.done = self.staging, 1, 0
        self.staging = None
        return {R['idx']: self.writing['idx'], R['phase']: 1}

    def do_info(self, params):
        if self.phase == 1:
            self.done += 1
            if self.fail_at is not None and self.done >= self.fail_at:
                self.phase, self.result, self.writing = 3, -66, None
            elif self.done >= self.steps and not self.never:
                s = self.writing
                self.files[s['idx']] = dict(cid=s['cid'], name=s['name'], crc=s['crc'], data=s['data'], state=0)
                self.phase, self.result, self.last_idx, self.writing = 2, 0, s['idx'], None
                self.commits += 1
        info = super().do_info(params)
        info.update({R['phase']: self.phase, R['written']: self.done, R['result']: self.result,
                     R['commit_idx']: self.last_idx, R['commit_mode']: 1})
        return info


class SplitCommitTests(unittest.TestCase):
    def test_a_split_commit_is_followed_by_info_polls_then_the_list(self):
        raw, meta = capture()
        c, floor = client(SplitFloor(steps=6))
        result = c.upload(raw, meta)
        self.assertEqual((result.ok, result.idx, result.message), (True, 1, 'Model 1'))
        ops = floor.ops()
        commit = ops.index('COMMIT')
        self.assertEqual(ops[commit:], ['COMMIT'] + ['INFO'] * 6 + ['LIST'])      # no LIST while it runs (-32)
        self.assertEqual(floor.commits, 1)

    def test_a_list_while_the_commit_runs_is_refused_by_the_floor(self):
        # the fake's own rule (the firmware's): everything but INFO and SELECT answers -32 while a split COMMIT runs, so a
        # client that does not poll INFO fails the upload tests above
        floor = SplitFloor(steps=3)
        raw, meta = capture()
        c, _ = client(floor)
        floor.writing, floor.phase = dict(idx=1, cid=b'' * 16, name='a', crc=1, data=b''), 1
        self.assertEqual(c.list().status, 'busy')
        self.assertEqual(c.select(9).ok, True)               # SELECT is allowed while it runs

    def test_a_slow_commit_of_hundreds_of_polls_is_followed_to_the_end(self):
        raw, meta = capture()
        c, floor = client(SplitFloor(steps=450))              # SLOW_COMMIT: one sector a poll
        result = c.upload(raw, meta)
        self.assertTrue(result.ok, result)
        self.assertEqual(floor.ops().count('INFO'), 1 + 450)

    def test_a_failed_split_commit_is_a_failure_with_the_floors_code(self):
        raw, meta = capture()
        c, floor = client(SplitFloor(steps=6, fail_at=3))
        result = c.upload(raw, meta)
        self.assertFalse(result.ok)
        self.assertEqual((result.status, result.code), ('failed', -66))
        self.assertEqual(result.message, fcs.FAILED_AFTER_COMMIT_MESSAGE)
        self.assertEqual(floor.files, {})

    def test_the_poll_is_bounded_by_the_clock_not_by_a_count(self):
        clock = Clock()

        class Slow(SplitFloor):
            def request(self, cmd, params):
                clock.now += 0.5                              # every request takes half a second
                return super().request(cmd, params)
        raw, meta = capture()
        floor = Slow(never=True)
        c, _ = client(floor, clock=clock, time_cap=10, hard_grace=5)
        before = clock.now
        result = c.upload(raw, meta)
        self.assertEqual((result.ok, result.status), (False, 'time-cap'))
        self.assertLess(clock.now - before, 10 + 5 + 60 * 0.5)      # past cap + grace the polling stopped
        self.assertLess(floor.ops().count('INFO'), 100)

    def test_a_commit_still_running_from_an_earlier_session_is_waited_for(self):
        raw, meta = capture()
        floor = SplitFloor(steps=4)
        floor.writing, floor.phase, floor.last_idx = dict(idx=9, cid=b'\x09' * 16, name='old', crc=1, data=b'x'), 1, 9
        c, _ = client(floor)
        self.assertTrue(c.upload(raw, meta).ok)
        ops = floor.ops()
        self.assertEqual(ops[:2], ['INFO', 'INFO'])           # polled before the BEGIN
        self.assertLess(ops.index('INFO', 1), ops.index('BEGIN'))

    def test_sync_mode_is_untouched(self):
        raw, meta = capture()
        c, floor = client(FakeFloor())
        self.assertTrue(c.upload(raw, meta).ok)
        self.assertEqual(floor.ops().count('INFO'), 1)


class DevClientTests(unittest.TestCase):
    """The developer tool's client (dev=True): the Floor's own refusals are seen, the staging is left alone."""

    def test_a_locked_store_is_asked_for_real_and_its_own_minus_68_is_shown(self):
        raw, meta = capture()
        floor = FakeFloor(armed=0)
        c = StoreClient(floor, STORE, dev=True, token=iter(range(1, 100)).__next__)
        for _ in range(2):                                    # nothing is latched: asked again, refused again
            floor.log.clear()
            result = c.upload(raw, meta)
            self.assertEqual((result.ok, result.status, result.code), (False, 'locked', -68))
            self.assertEqual(floor.ops(), ['INFO', 'BEGIN'] + ['PUT'] * 51 + ['COMMIT'])      # one attempt, no ABORT
            self.assertEqual(floor.staging['crc'], zlib.crc32(raw))                          # the staging is still there
        self.assertFalse(c.locked)
        self.assertEqual(c.info().data['armed'], 0)
        self.assertFalse(c.locked)

    def test_a_delete_reaches_the_floor_while_locked(self):
        floor = FakeFloor(armed=0)
        floor.files[1] = dict(cid=b'\x01' * 16, name='a', crc=1, data=b'abc', state=0)
        c = StoreClient(floor, STORE, dev=True)
        result = c.delete(b'\x01' * 16)
        self.assertEqual((result.ok, result.code), (False, -68))
        self.assertEqual(floor.ops(), ['LIST', 'DELETE'])

    def test_stage_only_leaves_the_capture_in_the_staging(self):
        raw, meta = capture()
        c, floor = client(FakeFloor(armed=0))
        c.dev = True
        result = c.upload(raw, meta, stage_only=True)
        self.assertEqual((result.ok, result.status, result.idx), (True, 'staged', 1))
        self.assertEqual(floor.ops(), ['INFO', 'BEGIN'] + ['PUT'] * 51)
        self.assertEqual(floor.staging['data'], raw)

    def test_a_failed_attempt_is_not_retried_and_not_aborted(self):
        raw, meta = capture()
        floor = FakeFloor(fail={('PUT', 3): -62})
        c = StoreClient(floor, STORE, dev=True)
        result = c.upload(raw, meta)
        self.assertEqual((result.ok, result.code), (False, -62))
        self.assertEqual(floor.ops().count('BEGIN'), 1)
        self.assertNotIn('ABORT', floor.ops())

    def test_debug_sends_any_op_and_returns_the_result_whole(self):
        sent = []

        class Spy:
            def request(self, cmd, params):
                sent.append(params)
                return {14: params[13]}
        c = StoreClient(Spy(), STORE, dev=True)
        result = c.debug('ARM_WRITES', {12: fcs.ARM_MAGIC, 13: 1})
        self.assertEqual((result.ok, result.data), (True, {14: 1}))
        self.assertEqual(sent, [{1: 0x48, 12: 0x57524954, 13: 1}])
        self.assertTrue(c.debug(0x4A, {13: 1}).ok)
        self.assertEqual(sent[-1], {1: 0x4A, 13: 1})
        self.assertEqual(fcs.DEBUG_OPS, {0x40, 0x41, 0x42, 0x43, 0x44, 0x49, 0x4A})

    def test_debug_turns_a_refusal_into_a_result(self):
        class Refuser:
            def request(self, cmd, params):
                raise TransportError(-68)
        c = StoreClient(Refuser(), STORE, dev=True)
        result = c.debug('TORN', {11: 9, 12: 100})
        self.assertEqual((result.ok, result.code, result.status), (False, -68, 'error'))
        self.assertEqual(StoreClient(Refuser(), None).debug('INFO').status, 'no-store')


class OtherOpsTests(unittest.TestCase):
    def test_select(self):
        c, floor = client()
        result = c.select(9)
        self.assertEqual((result.ok, result.idx), (True, 9))
        self.assertEqual(floor.params('SELECT')[0], {P['op']: 9, P['idx']: 9})
        self.assertTrue(c.select(0).ok)                             # the built-in capture
        for bad in (-1, 129, 130, True, None):
            self.assertFalse(c.select(bad).ok)
        self.assertEqual(len(floor.params('SELECT')), 2)

    def test_select_refused_on_a_release_build(self):
        c, _ = client(FakeFloor(fail={('SELECT', 1): fcs.BAD_PARAMS}))
        result = c.select(9)
        self.assertEqual((result.ok, result.status), (False, 'unsupported'))

    def test_delete_by_cid(self):
        raw, meta = capture()
        c, floor = client()
        c.upload(raw, meta)
        result = c.delete(meta['cid'])
        self.assertEqual((result.ok, result.idx), (True, 1))
        self.assertEqual(floor.params('DELETE')[0], {P['op']: 6, P['idx']: 1, P['cid']: meta['cid']})
        self.assertEqual(floor.files, {})
        gone = c.delete(meta['cid'])
        self.assertEqual((gone.ok, gone.status), (True, 'absent'))
        self.assertEqual(len(floor.params('DELETE')), 1)

    def test_delete_a_damaged_file_by_number(self):
        floor = FakeFloor()
        floor.files[20] = dict(cid=bytes(16), name='', crc=0, data=b'x', state=1)
        c, _ = client(floor)
        entry = c.list().data[0]
        self.assertEqual(entry.state, 'damaged')
        self.assertTrue(c.delete(entry).ok)
        self.assertEqual(floor.params('DELETE')[0], {P['op']: 6, P['idx']: 20, P['flag']: 1})

    def test_read_back(self):
        raw, meta = capture(size=2500)
        c, floor = client()
        c.upload(raw, meta)
        result = c.read(1)
        self.assertEqual((result.ok, result.data), (True, raw))
        self.assertEqual([(p[P['offset']], p[P['length']]) for p in floor.params('READ')],
                         [(0, 960), (960, 960), (1920, 580)])
        self.assertEqual(c.read(9).status, 'absent')
        self.assertFalse(c.read(3).ok)
        floor.files[1]['data'] = raw[:-1] + b'\x00'                 # damaged in place: the CRC no longer fits
        floor.files[1]['crc'] = zlib.crc32(raw)
        self.assertFalse(c.read(1).ok)


AMPS_STORE = FloorStore(**{**STORE.__dict__, 'kinds': (1, 2, 3), 'versions': 1})


class PagingTests(unittest.TestCase):
    """The Floor clamps LIST's start to 128 (nam_store_cmd.s op_list, `cmp r8, #NCAP`), the expanded list (places 1,
    every number) included: past 128 every page is the one at 128 again. The client stops at a page that brings nothing
    new and says how many of the Floor's total did not come."""

    def region_floor(self, numbers=30):
        floor = FakeFloor(versions=True)
        for n in range(1, numbers + 1):
            for variant in ('original', 'light16', 'light14', 'pedal', 'full'):
                floor.put_version(n, variant, bytes([n, fcs.VERSION_PLACES[variant]]) * 8, amp=n)
        return floor

    def test_the_whole_region_past_128_stops_and_says_what_is_missing(self):
        floor = self.region_floor()                                 # (150 entries: 30 numbers x 5 versions)
        c, _ = client(floor, AMPS_STORE)
        result = c.list_region()
        self.assertEqual((result.ok, result.status), (False, 'list-incomplete'))
        self.assertEqual((len(result.data), result.data.total, result.data.missing), (144, 150, 6))
        self.assertEqual(len(set(result.data)), 144)                 # (no entry twice)
        self.assertIn('144 of the 150 entries the Floor reported came, 6 missing', result.message)
        self.assertIn('past position 128', result.detail)
        starts = [p[P['start']] for p in floor.params('LIST')]
        self.assertEqual(starts, list(range(0, 145, 16)))           # (the page at 144 is the one at 128: it stops)

    def test_a_region_that_fits_is_whole(self):
        floor = self.region_floor(25)                               # (125 entries: under the clamp)
        c, _ = client(floor, AMPS_STORE)
        result = c.list_region()
        self.assertTrue(result.ok, result)
        self.assertEqual((len(result.data), result.data.missing), (125, 0))

    def test_a_floor_that_repeats_its_page_never_loops_and_is_never_whole(self):
        floor = FakeFloor()
        for n in range(1, 21):
            floor.put_file(n, bytes([n]) * 16)
        real = floor.do_list

        def same_page(params):                                      # (start ignored: always the first page)
            return real({**params, P['start']: 0})
        floor.do_list = same_page
        c, _ = client(floor)
        result = c.list()
        self.assertEqual((result.ok, result.status), (False, 'list-incomplete'))
        self.assertIn('16 of the 20 entries the Floor reported came, 4 missing', result.detail)
        self.assertEqual(len(floor.params('LIST')), 2)

    def test_one_number_is_one_page(self):
        floor = self.region_floor(128)
        c, _ = client(floor, AMPS_STORE)
        listed = c.list_number(128)
        self.assertTrue(listed.ok, listed)
        self.assertEqual([e.place for e in listed.data], [1, 2, 3, 4, 5])
        self.assertEqual([p[P['start']] for p in floor.params('LIST')], [0])


FAKE_HX_CTL = """
class HxError(Exception):
    pass
PENDING = object()
LIBRARIAN = dict(local=0x1001, remote=0x03EF, svc=2)
HANDLER = None
OPENED, CLOSED, CALLS, ORDER = [], [], [], []
class Channel:
    def __init__(self, link, local, remote, svc, verbose=False, timeout=3.0):
        assert link.name == 'link'
        ORDER.append(('channel', len(link.reads), link.stale))
        OPENED.append(dict(local=local, remote=remote, svc=svc, timeout=timeout))
    def request(self, cmd, params=None, timeout=None, pending_wait=1.5):
        CALLS.append((cmd, params, timeout))
        return HANDLER(cmd, params)
    def close(self):
        CLOSED.append(True)
"""


class FakeLink:
    """The WinUSB link: read(timeout_ms) gives what the stream still holds, then b''."""
    name = 'link'

    def __init__(self, stale=()):
        self.stale, self.reads = list(stale), []

    def read(self, timeout_ms=100):
        self.reads.append(timeout_ms)
        return self.stale.pop(0) if self.stale else b''


class PrelaunchTransportTests(unittest.TestCase):
    def setUp(self):
        self.tools = tempfile.TemporaryDirectory()
        self.addCleanup(self.tools.cleanup)
        Path(self.tools.name, 'hx_ctl.py').write_text(FAKE_HX_CTL, encoding='utf-8')
        sys.modules.pop('hx_ctl', None)
        self.addCleanup(sys.modules.pop, 'hx_ctl', None)
        self.entered = []
        self.stale = []

    @contextmanager
    def opener(self, path):
        self.assertEqual(path, 'floor')
        self.entered.append('in')
        self.link = FakeLink(self.stale)
        try:
            yield self.link
        finally:
            self.entered.append('out')

    def transport(self, handler, path='floor'):
        sys.path.insert(0, self.tools.name)
        try:
            import hx_ctl
        finally:
            sys.path.pop(0)
        hx_ctl.HANDLER = handler
        hx_ctl.OPENED.clear(), hx_ctl.CLOSED.clear(), hx_ctl.CALLS.clear(), hx_ctl.ORDER.clear()
        self.hx = hx_ctl
        return PrelaunchTransport(self.tools.name, find=lambda: path, opener=self.opener)

    def test_opens_the_librarian_service_once_at_the_first_request_and_closes(self):
        t = self.transport(lambda cmd, params: {1: params[1]})
        self.assertEqual(self.hx.OPENED, [])                         # nothing opened yet
        self.assertEqual(t.request(0x13, {1: 0}), {1: 0})
        self.assertEqual(t.request(0x13, {1: 1}), {1: 1})
        self.assertEqual(self.hx.OPENED, [dict(local=0x1001, remote=0x03EF, svc=2, timeout=fcs.LINK_TIMEOUT)])
        self.assertEqual([(c, p) for c, p, _ in self.hx.CALLS], [(0x13, {1: 0}), (0x13, {1: 1})])
        self.assertEqual(self.hx.CALLS[0][2], fcs.REQUEST_TIMEOUT)
        self.assertEqual((self.hx.CLOSED, self.entered), ([], ['in']))
        t.close()
        t.close()
        self.assertEqual((self.hx.CLOSED, self.entered), ([True], ['in', 'out']))

    def test_the_stream_is_read_empty_before_the_channel_opens(self):
        self.stale = [b'late reply', b'more']
        t = self.transport(lambda cmd, params: {1: 1})
        t.drain = 0.5
        t.request(0x13, {1: 0})
        t.close()
        # two stale reads, then the empty one that ends the drain: all before the Channel exists (as scan_link does)
        self.assertEqual(self.hx.ORDER, [('channel', 3, [])])
        self.assertEqual(self.link.reads, [50, 50, 50])

    def test_a_cancelled_transport_sends_nothing_more(self):
        t = self.transport(lambda cmd, params: {1: 1})
        t.request(0x13, {1: 0})
        t.cancel()
        with self.assertRaises(TransportError) as caught:
            t.request(0x13, {1: 1})
        self.assertIsNone(caught.exception.code)
        self.assertEqual(len(self.hx.CALLS), 1)
        self.assertTrue(t.cancelled)
        t.close()
        self.assertEqual(self.hx.CLOSED, [True])                     # the owner thread still closes its link

    def test_a_refusal_carries_its_error_code_and_keeps_the_link(self):
        def handler(cmd, params):
            raise self.hx.HxError('cmd 0x13 refused: status 255, error -68')
        t = self.transport(handler)
        for _ in range(2):
            with self.assertRaises(TransportError) as caught:
                t.request(0x13, {1: 4})
            self.assertEqual(caught.exception.code, -68)
        self.assertEqual(len(self.hx.CALLS), 2)
        t.close()

    def test_a_refusal_without_a_number_has_no_code(self):
        def handler(cmd, params):
            raise self.hx.HxError('cmd 0x13 refused: status 255, error None')
        t = self.transport(handler)
        with self.assertRaises(TransportError) as caught:
            t.request(0x13, {})
        self.assertIsNone(caught.exception.code)

    def test_a_dead_link_is_closed_and_not_used_again(self):
        def handler(cmd, params):
            raise TimeoutError('read timed out')
        t = self.transport(handler)
        for _ in range(2):
            with self.assertRaises(TransportError) as caught:
                t.request(0x13, {})
            self.assertIsNone(caught.exception.code)
        self.assertEqual((len(self.hx.CALLS), self.hx.CLOSED, self.entered), (1, [True], ['in', 'out']))

    def test_pending_is_a_failure(self):
        t = self.transport(lambda cmd, params: self.hx.PENDING)
        with self.assertRaises(TransportError):
            t.request(0x13, {})
        with self.assertRaises(TransportError):
            t.request(0x13, {})
        self.assertEqual(len(self.hx.CALLS), 1)

    def test_no_floor_connected(self):
        t = self.transport(lambda cmd, params: {1: 1}, path=None)
        with self.assertRaises(TransportError) as caught:
            t.request(0x13, {})
        self.assertIsNone(caught.exception.code)
        self.assertEqual(self.hx.OPENED, [])

    def test_a_link_that_cannot_be_opened_is_a_transport_error(self):
        t = self.transport(lambda cmd, params: {1: 1})

        @contextmanager
        def failing(path):
            raise OSError('WinUSB: access denied')
            yield
        t.opener = failing
        with self.assertRaises(TransportError):
            t.request(0x13, {})
        with self.assertRaises(TransportError):
            t.request(0x13, {})

    def test_the_whole_thing_end_to_end(self):
        floor = FakeFloor()

        def handler(cmd, params):
            try:
                return floor.request(cmd, params)
            except TransportError as error:
                raise self.hx.HxError(f'cmd 0x{cmd:02x} refused: status 255, error {error.code}')
        t = self.transport(handler)
        raw, meta = capture()
        with t:
            c = StoreClient(t, STORE)
            self.assertTrue(c.upload(raw, meta).ok)
            self.assertEqual(floor.files[1]['data'], raw)
            self.assertEqual(floor.armed, 0)                          # armed for the write, locked again after it
            floor.arm_refuses = fcs.BAD_PARAMS
            self.assertEqual(c.upload(*capture(seed=2)).message, LOCKED_MESSAGE)
        self.assertEqual([p[13] for _, p, _ in self.hx.CALLS if p[1] == 0x48], [1, 0, 1, 0])
        self.assertEqual((len(self.hx.OPENED), self.hx.CLOSED, self.entered), (1, [True], ['in', 'out']))

    def test_the_lock_goes_out_after_cancel_on_the_link_the_worker_holds(self):
        floor = FakeFloor()

        def handler(cmd, params):
            if params[1] == fcs.OP['PUT'] and params[3] == 960 * 4:       # the watchdog's cancel arrives mid-transfer
                t.cancel()
            try:
                return floor.request(cmd, params)
            except TransportError as error:
                raise self.hx.HxError(f'cmd 0x{cmd:02x} refused: status 255, error {error.code}')
        t = self.transport(handler)
        c = StoreClient(t, STORE, token=iter(range(1, 100)).__next__)
        with t:
            result = c.upload(*capture())
            self.assertFalse(result.ok)
            self.assertTrue(t.cancelled)
        calls = [p for _, p, _ in self.hx.CALLS]
        self.assertEqual((calls[-1][1], calls[-1][13]), (0x48, 0))        # the lock still went, on the open link
        self.assertEqual((self.hx.CALLS[-1][2], floor.armed), (fcs.LOCK_TIMEOUT, 0))
        self.assertLess(len([1 for p in calls if p[1] == fcs.OP['PUT']]), 51)  # and nothing else after the cancel

    def test_final_is_never_sent_on_a_lost_or_unopened_link(self):
        t = self.transport(lambda cmd, params: {1: 1})
        with self.assertRaises(TransportError):
            t.final(0x13, {1: 0x48})
        self.assertEqual((self.hx.OPENED, self.hx.CALLS), ([], []))      # it does not open a link just to lock
        t.request(0x13, {1: 0})
        t._broken = 'read timed out'
        with self.assertRaises(TransportError):
            t.final(0x13, {1: 0x48})
        self.assertEqual(len(self.hx.CALLS), 1)
        t.close()

    def faulty(self, floor, fail_on):
        """A handler over the fake Floor whose requests fail as a timeout (not a refusal): fail_on(op, n, params) -> 'before' (the
        request never arrives), 'lost' (it is done, its reply is lost) or None."""
        counts = {}

        def handler(cmd, params):
            op = OPS[params[1]]
            counts[op] = counts.get(op, 0) + 1
            how = fail_on(op, counts[op], params)
            if how == 'before':
                raise TimeoutError('read timed out')
            try:
                result = floor.request(cmd, params)
            except TransportError as error:
                raise self.hx.HxError(f'cmd 0x{cmd:02x} refused: status 255, error {error.code}')
            if how == 'lost':
                raise TimeoutError('read timed out')
            return result
        return handler

    def test_the_lock_goes_out_on_a_fresh_stream_after_a_timeout_in_a_write(self):
        floor = FakeFloor()
        t = self.transport(self.faulty(floor, lambda op, n, params: 'before' if op == 'PUT' and n == 5 else None))
        c = StoreClient(t, STORE, token=iter(range(1, 100)).__next__)
        with t:
            result = c.upload(*capture())
            self.assertFalse(result.ok)
            self.assertEqual(floor.armed, 0)                          # the gate is locked again
            self.assertEqual((len(self.hx.OPENED), c.lock_unconfirmed), (2, 0))
            calls = [p for _, p, _ in self.hx.CALLS]
            self.assertEqual((calls[-1][1], calls[-1][13]), (0x48, 0))
            self.assertEqual(self.hx.CALLS[-1][2], fcs.LOCK_TIMEOUT)
        self.assertEqual(self.hx.CLOSED, [True, True])                # both streams closed by the owner

    def test_an_arm_whose_reply_was_lost_is_locked_on_a_fresh_stream(self):
        floor = FakeFloor()
        t = self.transport(self.faulty(floor, lambda op, n, params: 'lost' if op == 'ARM_WRITES' and n == 1 else None))
        c = StoreClient(t, STORE, token=iter(range(1, 100)).__next__)
        with t:
            self.assertFalse(c.upload(*capture()).ok)
            self.assertEqual(floor.armed, 0)                          # (it had taken effect: now locked again)
            self.assertEqual(floor.gate_log(), [1, 0])
            self.assertEqual((len(self.hx.OPENED), floor.commits), (2, 0))

    def test_the_fresh_stream_is_tried_once(self):
        floor = FakeFloor()
        t = self.transport(self.faulty(floor, lambda op, n, params: 'before' if op == 'ARM_WRITES' and n >= 2 or op == 'PUT' else None))
        c = StoreClient(t, STORE, token=iter(range(1, 100)).__next__)
        with t:
            self.assertFalse(c.upload(*capture()).ok)
            self.assertEqual(c.lock_unconfirmed, 1)                   # the lock's own request timed out too
            self.assertEqual(len(self.hx.OPENED), 2)
            with self.assertRaises(TransportError):
                t.final(0x13, {1: 0x48})                              # and no third stream
            self.assertEqual(len(self.hx.OPENED), 2)

    def test_no_stream_is_opened_for_a_lock_when_the_floor_is_gone(self):
        floor = FakeFloor()
        t = self.transport(self.faulty(floor, lambda op, n, params: 'before'))
        with self.assertRaises(TransportError):
            t.request(0x13, {1: 0})                                    # times out: the link is dropped
        t.find = lambda: None                                          # and the Floor is unplugged: nothing to open
        with self.assertRaises(TransportError):
            t.final(0x13, {1: 0x48})
        self.assertEqual(len(self.hx.OPENED), 1)


if __name__ == '__main__':
    unittest.main()
