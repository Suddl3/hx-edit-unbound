"""One amp, one number: a damaged (or not-ours) version slot, as the Floor builds it (hx-unbound-floor db94457). LIST
returns the place with its state and nothing of the header; SUMMARY marks it in `bad`; DELETE works by number and place
(a damaged slot without an id; a not-ours one not at all); a damaged or not-ours slot is not "another amp". Through the
simulated store (FakeFloor.damage); no device, no HX Edit."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import floor_amps
import floor_capture_store as fcs
import floor_store_contract as contract
from floor_capture_store import P, R, StoreClient, StoreResult, TransportError
import floor_lite_migration as mig
import floor_store_live as live
from floor_store_live import AmpSender, LiveStore
import nam_library
from nam_library import Library
import tone_preview
import workbench

from test_amp_page import NODE, amp, amp_js
from test_amp_store_sim import begin, listing, store
from test_floor_amps import AMPS, FIRMWARE, V010, convert, give
from test_floor_capture_store import FakeFloor
from test_floor_store_live import FakeScript
from test_floor_store_queue import add

A, B = 0x11223344, 0x55667788


def summary_reply(*entries, total=None):
    return {R['total']: len(entries) if total is None else total, R['entries']: list(entries)}


class ContractTests(unittest.TestCase):
    def test_bad_is_the_next_free_reply_key_and_settled(self):
        self.assertEqual(R['bad'], 41)
        self.assertEqual(list(R.values()).count(41), 1)
        text = open(contract.__file__, encoding='utf-8').read()
        line = next(line for line in text.splitlines() if 'bad=41' in line.replace(' ', ''))
        self.assertNotIn('[proposed]', line)
        self.assertEqual(contract.BARE_STATES, (1, 2))             # (damaged, foreign: listed without a header)


class SimulatedFloorTests(unittest.TestCase):
    """FakeFloor.damage: a damaged or not-ours slot, listed without its header as the Floor does."""

    def setUp(self):
        self.floor = FakeFloor(versions=True)
        store(self.floor, 5, 'original', amp=A, cid=b'\x01' * 16)
        store(self.floor, 5, 'full', amp=A, cid=b'\x02' * 16)

    def test_summary_takes_the_amp_id_from_another_slot(self):
        self.floor.damage(5, 'original')
        reply = self.floor.request(0x13, {P['op']: fcs.OP['SUMMARY']})[R['entries']][0]
        self.assertEqual((reply[R['mask']], reply[R['bad']], reply[R['amp']]), (0b100010, 0b10, A))

    def test_a_damaged_or_not_ours_slot_lists_idx_place_and_state_only(self):
        for state in (1, 2):
            self.floor.damage(5, 'original', state)
            entry = next(e for e in listing(self.floor, {P['places']: 1}) if e[R['place']] == 1)
            self.assertEqual(entry, {R['idx']: 5, R['place']: 1, R['state']: state})
        self.floor.damage(5, 'original')
        entry = next(e for e in listing(self.floor, {P['places']: 1}) if e[R['place']] == 1)
        self.assertEqual(set(entry), {R['idx'], R['place'], R['state']})
        self.floor.damage(5, 'full')
        reply = self.floor.request(0x13, {P['op']: fcs.OP['SUMMARY']})[R['entries']][0]
        self.assertEqual((reply[R['mask']], reply[R['bad']], reply[R['amp']]), (0b100010, 0b100010, 0))

    def test_delete_without_an_id_only_on_a_damaged_slot(self):
        self.floor.armed = 1
        with self.assertRaises(TransportError):
            self.floor.request(0x13, {P['op']: fcs.OP['DELETE'], P['idx']: 5, P['place']: 5})
        self.floor.damage(5, 'full')
        self.floor.armed = 1
        self.floor.request(0x13, {P['op']: fcs.OP['DELETE'], P['idx']: 5, P['place']: 5})
        self.assertNotIn((5, 5), self.floor.region)
        self.floor.damage(5, 'original')
        self.floor.armed = 1
        with self.assertRaises(TransportError) as said:             # (a damaged slot has no id to match: -3)
            self.floor.request(0x13, {P['op']: fcs.OP['DELETE'], P['idx']: 5, P['place']: 1, P['cid']: b'\x01' * 16})
        self.assertEqual(said.exception.code, fcs.BAD_PARAMS)
        self.floor.damage(5, 'original', 2)
        self.floor.armed = 1
        with self.assertRaises(TransportError) as said:             # (not ours: never without an id either)
            self.floor.request(0x13, {P['op']: fcs.OP['DELETE'], P['idx']: 5, P['place']: 1})
        self.assertEqual(said.exception.code, fcs.BAD_PARAMS)
        self.assertIn((5, 1), self.floor.region)

    def test_an_unreadable_amp_id_is_not_another_amp_and_replace_writes_over_it(self):
        self.floor.damage(5, 'original')
        self.floor.damage(5, 'full')
        store(self.floor, 5, 'light16', amp=B, cid=b'\x03' * 16)                # (another place: no -69)
        with self.assertRaises(TransportError) as raised:
            begin(self.floor, 5, 'original', amp=B, cid=b'\x04' * 16)      # (the same place: only with REPLACE)
        self.assertEqual(raised.exception.code, fcs.OCCUPIED)
        store(self.floor, 5, 'original', amp=B, cid=b'\x04' * 16, flag=1)
        self.assertEqual(self.floor.region[(5, 1)]['amp'], B)

    def test_only_an_ok_or_needs_resend_slot_of_another_amp_counts(self):
        self.floor.damage(5, 'original')
        self.floor.damage(5, 'full', 2)
        begin(self.floor, 5, 'light16', amp=B, cid=b'\x03' * 16)                # (no readable amp: no -69)
        self.floor.region[(5, 5)]['state'] = 4                                  # (needs-fix: not read either)
        begin(self.floor, 5, 'light16', amp=B, cid=b'\x03' * 16)
        self.floor.region[(5, 5)]['state'] = 3                                  # (needs-resend: read)
        with self.assertRaises(TransportError) as raised:
            begin(self.floor, 5, 'light16', amp=B, cid=b'\x03' * 16)
        self.assertEqual(raised.exception.code, fcs.AMP_OTHER)


class ClientTests(unittest.TestCase):
    def setUp(self):
        self.floor = FakeFloor(versions=True)
        store(self.floor, 5, 'original', amp=A, cid=b'\x01' * 16)
        store(self.floor, 5, 'full', amp=A, cid=b'\x02' * 16)
        self.client = StoreClient(self.floor, AMPS, token=iter(range(1, 999)).__next__, time_cap=None)

    def test_list_accepts_an_unreadable_damaged_entry(self):
        self.floor.damage(5, 'original')
        listed = self.client.list_number(5)
        self.assertTrue(listed.ok, listed)
        entry = next(e for e in listed.data if e.place == 1)
        self.assertEqual((entry.state, entry.amp, entry.cid, entry.variant), ('damaged', 0, None, 'original'))

    def test_a_healthy_entry_without_its_amp_id_still_fails(self):
        real = self.floor.do_list

        def short(params):
            reply = real(params)
            for item in reply[R['entries']]:
                if item.get(R['place']) == 5:
                    item.pop(R['amp'])
            return reply
        self.floor.do_list = short
        self.assertEqual(self.client.list_number(5).status, 'list-incomplete')

    def test_summary_reads_bad(self):
        self.floor.damage(5, 'original')
        result = self.client.summary()
        self.assertTrue(result.ok, result)
        self.assertEqual(result.data[5], (0b100010, A))
        self.assertEqual(result.data.bad, {5: 0b10})

    def test_summary_rules(self):
        def reply(*entries):
            with patch.object(self.floor, 'do_summary', lambda params: summary_reply(*entries)):
                return self.client.summary()
        e = lambda **kw: {R[k]: v for k, v in kw.items()}
        self.assertTrue(reply(e(idx=5, mask=0b10, bad=0b10, amp=0)).ok)            # (every version slot bad: no id)
        self.assertFalse(reply(e(idx=5, mask=0b110, bad=0b10, amp=0)).ok)          # (a healthy one needs it)
        self.assertFalse(reply(e(idx=5, mask=0b10, bad=0b100, amp=A)).ok)          # (bad is a subset of mask)
        self.assertFalse(reply(e(idx=5, mask=0b10, bad=0b10, amp=A), {R['idx']: 6}).ok)   # (unreadable entry)
        self.assertTrue(reply(e(idx=5, mask=0b110, bad=0b10, amp=A)).ok)

    def test_delete_version_by_number_and_place(self):
        self.floor.damage(5, 'original')
        entry = next(e for e in self.client.list_number(5).data if e.place == 1)
        self.assertTrue(self.client.delete_version(entry).ok)
        self.assertNotIn((5, 1), self.floor.region)
        sent = self.floor.params('DELETE')[-1]
        self.assertEqual((sent[P['idx']], sent[P['place']], P['cid'] in sent), (5, 1, False))
        full = next(e for e in self.client.list_number(5).data if e.place == 5)
        self.assertTrue(self.client.delete_version(full).ok)
        self.assertEqual(self.floor.params('DELETE')[-1][P['cid']], b'\x02' * 16)

    def test_without_an_id_a_healthy_slot_is_never_deleted(self):
        stale = fcs.StoreEntry(idx=5, cid=None, place=5, state='damaged', kind=1)     # (the LIST now says it is ok)
        result = self.client.delete_version(stale)
        self.assertFalse(result.ok)
        self.assertIn((5, 5), self.floor.region)
        self.assertEqual(self.floor.params('DELETE'), [])


    def test_a_not_ours_slot_is_listed_and_only_a_replace_goes_over_it(self):
        self.floor.damage(5, 'original', 2)
        listed = self.client.list_number(5)
        self.assertTrue(listed.ok, listed)
        entry = next(e for e in listed.data if e.place == 1)
        self.assertEqual((entry.state, entry.amp, entry.cid), ('foreign', 0, None))
        result = self.client.delete_version(entry)
        self.assertEqual((result.ok, result.status, result.message), (False, 'refused', fcs.NOT_OURS_SLOT_MESSAGE))
        self.assertEqual(self.floor.params('DELETE'), [])
        raw, meta = convert()('x', 'original')
        self.assertTrue(self.client.upload_version(raw, meta, 5, A, replace=True).ok)
        self.assertEqual(self.floor.region[(5, 1)]['state'], 0)

    def test_an_unmounted_region_is_never_read_as_empty(self):
        floor = FakeFloor(versions=True, vmount='unmounted')
        floor.put_file(4, b'\x04' * 16, 'original')
        client = StoreClient(floor, AMPS, token=iter(range(1, 99)).__next__, time_cap=None)
        self.assertEqual(client.summary().status, 'not-mounted')
        self.assertEqual(client.list_number(5).status, 'not-mounted')
        self.assertEqual(client.info().data['region'], 'unmounted')
        raw, meta = convert()('x', 'original')
        self.assertEqual(client.upload_version(raw, meta, 5, A).status, 'not-mounted')
        self.assertEqual(floor.params('BEGIN'), [])

    def test_a_blank_region_is_empty_and_takes_the_first_version(self):
        floor = FakeFloor(versions=True, vmount='blank')
        client = StoreClient(floor, AMPS, token=iter(range(1, 99)).__next__, time_cap=None)
        self.assertEqual(client.info().data['region'], 'blank')
        self.assertEqual(dict(client.summary().data), {})
        raw, meta = convert()('x', 'original')
        self.assertTrue(client.upload_version(raw, meta, 5, A).ok)
        self.assertEqual(client.info().data['region'], 'mounted')


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a, self.b = add(self.library, 1), add(self.library, 2)
        give(self.library, self.a, 'light16', 'light14', gear='amp')
        give(self.library, self.b, gear='amp')
        patcher = patch.object(nam_library, 'full_capable', lambda path: True)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(floor_amps, 'default_convert', lambda library, i, v, timeout=None: convert()(i, v))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.floor = FakeFloor(versions=True)

    def client(self):
        return StoreClient(self.floor, AMPS, token=iter(range(1, 10000)).__next__, time_cap=None)

    def run_queue(self):
        client = self.client()
        return [(item['step'], floor_amps.run_step(client, self.library, item, convert=convert(), requeue=False))
                for item in floor_amps.amp_queue(self.library)]

    def sent(self, identity, number, variants):
        floor_amps.queue_send(self.library, identity, number, variants)
        self.assertTrue(all(r.ok for _, r in self.run_queue()))

    def reconcile(self):
        floor_amps.reconcile(self.library, self.client().summary().data)

    def view(self, identity=None):
        return floor_amps.amps_view(self.library, FIRMWARE, self.client().summary().data, self.client().list().data)

    def record(self, identity=None):
        return self.library.amp_record(identity or self.a)


class EngineTests(Base):
    def test_reconcile_never_turns_a_damaged_version_into_on_the_floor(self):
        self.sent(self.a, 5, ['original', 'light16'])
        self.floor.damage(5, 'light16')
        self.reconcile()
        self.assertEqual(self.record()['versions']['light16']['state'], 'damaged')
        self.assertEqual(self.record()['versions']['original']['state'], 'on-floor')
        row = self.view()['rows'][self.a]['versions']
        self.assertEqual((row['light16']['state'], row['light16']['words']), ('damaged', 'Damaged'))

    def test_a_damaged_version_made_here_is_to_send_and_the_send_replaces_it(self):
        self.sent(self.a, 5, ['original', 'light16'])
        self.floor.damage(5, 'light16')
        self.reconcile()
        self.assertEqual(self.record()['num'], 5)
        floor_amps.queue_send(self.library, self.a, 5, ['light16'])
        results = self.run_queue()
        self.assertTrue(all(r.ok for _, r in results), results)
        self.assertEqual(self.floor.region[(5, 2)]['state'], 0)
        self.assertEqual(self.floor.region[(5, 2)]['amp'], floor_amps.amp_id(self.a))
        self.assertEqual(self.record()['versions']['light16']['state'], 'on-floor')

    def test_a_damaged_version_not_made_here_is_not_offered_and_a_move_is_refused(self):
        self.sent(self.b, 5, ['original'])
        raw, meta = convert()(self.b, 'light16')
        self.client().upload_version(raw, meta, 5, floor_amps.amp_id(self.b))
        self.floor.damage(5, 'light16')
        self.reconcile()
        row = self.view()['rows'][self.b]['versions']['light16']
        self.assertEqual((row['state'], row['words']), ('damagedx', 'Damaged'))
        ok, words = floor_amps.change_number(self.library, self.b, 9)
        self.assertFalse(ok)
        self.assertIn('Lite 16', words)

    def test_take_off_clears_damaged_slots_too(self):
        self.sent(self.a, 5, ['original', 'light16', 'light14', 'full'])
        self.floor.damage(5, 'light16')
        self.floor.damage(5, 'light14')
        self.reconcile()
        floor_amps.queue_off(self.library, self.a)
        results = self.run_queue()
        self.assertTrue(all(r.ok for _, r in results), results)
        self.assertEqual((self.floor.region, self.floor.files), ({}, {}))
        self.assertIsNone(floor_amps.number_of(self.library.entries()[self.a]))

    def test_a_number_holding_only_unreadable_damaged_slots_is_taken(self):
        self.floor.put_version(7, 'original', b'\x07' * 16, 0x7777)
        self.floor.damage(7, 'original')
        view = self.view()
        self.assertEqual(view['numbers']['7']['what'], 'damaged')
        self.assertNotEqual(view['nextFree'], 7)
        floor_amps.queue_send(self.library, self.a, 7, ['original'])
        (step, result), = self.run_queue()
        self.assertEqual(result.status, 'other-amp')
        self.assertIn((7, 1), self.floor.region)
        floor_amps.queue_send(self.library, self.a, 7, ['original'], replace=True)     # (a replace clears it)
        self.assertTrue(all(r.ok for _, r in self.run_queue()))
        self.assertEqual(self.floor.region[(7, 1)]['amp'], floor_amps.amp_id(self.a))

    def test_its_own_number_with_an_unreadable_damaged_slot_is_still_its_own(self):
        self.sent(self.a, 5, ['original'])
        self.floor.damage(5, 'original')
        self.reconcile()
        self.assertEqual(self.record()['num'], 5)
        self.assertEqual(self.record()['versions']['original']['state'], 'damaged')
        self.sent(self.a, 5, ['original'])
        self.assertEqual(self.floor.region[(5, 1)]['state'], 0)


class OtherWaysTests(Base):
    """The live path, the close queue, TONE3000 / fresh number, the Lite migration and the Floor slots tab."""

    def setUp(self):
        super().setUp()
        self.floor.put_version(1, 'original', b'\x07' * 16, 0x7777)
        self.floor.damage(1, 'original')

    def test_fresh_number_skips_it(self):
        self.assertEqual(fcs.amps_fresh_number(self.client()), (2, None))

    def test_the_tone3000_card(self):
        store_ = LiveStore(lambda *a: None)
        store_.summary = self.client().summary().data
        self.assertEqual(tone_preview.card_floor_store(FIRMWARE, store_, self.client().list().data, self.library)['nextFree'], 2)

    def test_the_lite_migration_blocks_it(self):
        from test_lite_store_library import payload
        plan = mig.plan({1: ('IR 1', payload(seed=1))}, self.client().list().data, store=AMPS, firmware=FIRMWARE,
                        amps_at=set(self.client().summary().data), move_fulls=False)
        self.assertEqual(plan.rows[0].action, 'blocked')

    def test_the_floor_slots_tab_says_damaged(self):
        listed = self.client().list().data
        slots = workbench.store_slots_view(AMPS, listed, 'live', self.library.entries())
        workbench.amps_with_store(self.view(), slots, {}, self.library.entries())
        slot, = slots['slots']
        self.assertEqual((slot['idx'], slot['name'], slot['kindName']), (1, 'Damaged versions', 'Amp versions'))

    def test_the_close_queue(self):
        floor_amps.queue_send(self.library, self.a, 1, ['original'], replace=True)
        report = fcs.run_store_session(FIRMWARE, self.library, firmware_tools=None, transport=self.floor,
                                       convert_amp=convert())
        self.assertTrue(all(st == 'ok' for _, _, st in report.results), report.results)
        self.assertEqual(self.floor.region[(1, 1)]['amp'], floor_amps.amp_id(self.a))

    def test_the_live_path(self):
        script = FakeScript(self.floor)

        def exports(name, *args):
            if name == 'floor_store_status':
                return {'ready': True}
            if name == 'floor_store_pause':
                return True
            if name == 'floor_store_users':
                return {'state': 'known', 'presets': [], 'beside': 0}
            return script(*args)
        store_ = LiveStore(exports)
        store_.note({'type': 'floorStoreLive', 'event': 'ready'})
        said = []
        thread = AmpSender(store_).click(self.library, self.a, {'do': 'send', 'num': 1, 'variants': ['original'],
                                                                'replace': True}, FIRMWARE, said.append)
        thread.join(60)
        self.assertEqual(said[-1], 'Sent to the Floor: number 1')
        self.assertEqual(self.floor.region[(1, 1)]['state'], 0)


class TodaysFirmwareTests(unittest.TestCase):
    def test_a_v0_10_0_list_is_as_strict_as_before(self):
        floor = FakeFloor()
        floor.put_file(4, b'\x04' * 16, 'original')
        real = floor.do_list

        def bare(params):
            reply = real(params)
            reply[R['entries']] = [{R['idx']: 4, R['state']: 1}]         # (no id: v0.10.0 never accepts it)
            return reply
        floor.do_list = bare
        client = StoreClient(floor, V010, token=iter(range(1, 99)).__next__, time_cap=None)
        self.assertFalse(client.list().ok)
        self.assertEqual(client.summary().status, 'no-versions')


@unittest.skipUnless(NODE, 'node is not installed')
class PageTests(unittest.TestCase):
    def test_the_list_and_the_block_say_damaged(self):
        row = amp(5, original='floor', light16='damaged', full='damagedx')
        cells = amp_js(f'["light16", "full"].map(v => ampCell({json.dumps(row)}, v))')
        self.assertEqual([c['words'] for c in cells], ['Damaged', 'Damaged'])
        self.assertEqual(amp_js(f'ampButton({json.dumps(row)})')['words'], 'Send Lite 16')
        amps = {'shown': True, 'rows': {'a': row}, 'numbers': {'5': {'id': 'a', 'what': 'amp'}}}
        on = amp_js(f'ampOnBlock({json.dumps(amps)}, [{{"id": "a", "name": "Amp"}}], {{"model": "HD2_AmpNAMLite16", "slot": 5}})')
        self.assertEqual((on['state'], on['missing']), ('damaged', True))
        # (what a block plays without its version is not settled: silence or dry signal; nothing promises silence)
        self.assertEqual(amp_js('ampSilentWords("damaged", "Lite 16")'), 'Lite 16 is damaged on the Floor')
        self.assertEqual(amp_js('ampSilentWords("pc", "Lite 16")'), 'No Lite 16 on the Floor')

    def test_no_new_text_promises_silence(self):
        import re
        source = (Path(workbench.__file__).parent / 'amp_send.js').read_text(encoding='utf-8')
        texts = [t for t in re.findall(r"'([^'\n]*)'", source) if re.search(r'silen', t, re.I) and t != 'silent']
        self.assertEqual(texts, [])

    def test_a_damaged_version_this_pc_cannot_send_is_not_up_to_date(self):
        row = amp(10, original='floor', light16='damagedx', light14='make', full='floor')
        what = amp_js(f'ampButton({json.dumps(row)})')
        self.assertEqual((what['words'], what['act'], what['variants']), ('No copy on this PC', 'none', []))

    def test_a_damaged_number_is_not_free(self):
        amps = {'numbers': {'7': {'id': None, 'name': '', 'what': 'damaged'}}}
        at = amp_js(f'ampAt({json.dumps(amps)}, 7, "a")')
        self.assertFalse(at['free'])
        self.assertEqual(at['other']['what'], 'damaged')


if __name__ == '__main__':
    unittest.main()
