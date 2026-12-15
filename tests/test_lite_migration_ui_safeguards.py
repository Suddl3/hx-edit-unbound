"""Safeguards of the Lite migration UI: a slot whose read no longer holds is not planned nor cleared, the record is
merged, not replaced, keepAt survives a lost link and says when its number is taken, the Pedal-only refusal names only
what the editor can do, Move checks its bytes against the slot list again, Stop between sends, a read-only Review keeps
the known list. A fake Floor; temporary folders."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_capture_store as fcs  # noqa: E402
import floor_lite_migration as mig  # noqa: E402
import floor_lite_store as fls  # noqa: E402
import workbench  # noqa: E402

import test_lite_migration_ui as tmu  # noqa: E402
from test_lite_migration_ui import UiBase, content, NODE  # noqa: E402
from test_lite_store_library import payload, wav  # noqa: E402
from test_lite_store_safeguards import floor_with  # noqa: E402
from test_lite_store_resend_number import Base as ResendBase  # noqa: E402
from test_lite_store_client import LITE, LITE_READY  # noqa: E402


class InvalidatedReadTests(UiBase):
    """After a full invalidate the page's ledger still shows the earlier reads (entries) while none holds (verified
    empty, remembered empty) until its refresh commits: those slots are neither planned nor cleared."""

    def refreshing(self, verified=()):
        entries = [[slot, c] for slot, c in sorted(self.read_back.items())]
        self.epoch = getattr(self, 'epoch', 100) + 1
        self.assertTrue(self.library.set_slot_inventory({
            'epoch': self.epoch, 'state': 'refreshing', 'entries': entries,
            'verified': [[slot, c] for slot, c in entries if slot in verified], 'remembered': []}))

    def test_the_ledger_keeps_only_what_still_holds(self):
        self.refreshing(verified=(3,))
        self.assertEqual(self.library.slot_contents(), {3: content(self.slots[3][1])})
        self.assertEqual(set(self.library.slot_contents(remembered=True)), {3, 4, 5, 7, 9, 12})

    def test_a_slot_changed_behind_this_pc_is_not_moved_nor_cleared(self):
        # slot 5 was read as X (its export kept); it changes to Y, reported as a full invalidate; Review and Move run
        # during the refresh
        self.refreshing(verified=(3,))
        job = self.job()
        job.act('review')
        view = job.view()
        self.assertEqual([r['slot'] for r in view['rows']], [3])
        self.assertIn(5, [u['slot'] for u in view['unread']])
        job.act('move')
        self.assertNotIn(5, self.floor.files)
        listed = self.live.listing()[0]
        self.assertEqual(workbench.old_lites_in_store(self.library.slot_contents(), self.library.content_store_ids(), listed),
                         [3])

    def test_an_inventory_without_the_verified_list_reads_as_before(self):
        self.feed()
        self.assertEqual(set(self.library.slot_contents()), {3, 4, 5, 7, 9, 12})


class RecordMergeTests(UiBase):
    """Each Move merges its rows into lite-to-store.json; earlier rows and a command-line run's Full moves stay."""

    def test_a_later_partial_move_keeps_the_earlier_rows(self):
        job = self.job()
        job.act('review')
        job.act('move')
        d20 = payload(seed=20)
        self.slots[20] = ('New', d20)
        self.read_back = {3: content(self.slots[3][1]), 20: content(d20)}
        self.wavs = {content(self.slots[3][1]): wav(self.slots[3][1]), content(d20): wav(d20)}
        self.epoch_feed()
        job = self.job()
        job.act('review')
        job.act('move')
        # a later launch: slots 4 and 5 read back, nothing known of them but the record
        self.read_back = {4: content(self.slots[4][1]), 5: content(self.slots[5][1])}
        self.wavs = {}
        self.epoch_feed()
        listed = self.client.list().data
        self.assertEqual(workbench.old_lites_in_store(self.library.slot_contents(), self.library.content_store_ids(),
                                                      listed), [4, 5])
        self.assertEqual(self.job().view()['pending'], [])

    def epoch_feed(self):
        self.epoch = getattr(self, 'epoch', 200) + 1
        entries = [[slot, c] for slot, c in sorted(self.read_back.items())]
        self.assertTrue(self.library.set_slot_inventory({'epoch': self.epoch, 'state': 'verified', 'entries': entries,
                                                         'remembered': []}))

    def test_a_command_line_runs_full_moves_stay_in_the_record(self):
        folder = self.folder / 'Migration'
        cli = mig.plan(self.slots, self.client.list().data, store=LITE, firmware=LITE_READY)
        mig.migrate(cli, self.client, self.slots, folder=folder, say=lambda _: None)
        moves = json.loads((folder / mig.MAPPING).read_text(encoding='utf-8'))['moves']
        self.assertEqual([m['idx'] for m in moves], [9])
        # a new old Lite at 20, moved by the editor
        d20 = payload(seed=20)
        self.slots[20] = ('New', d20)
        self.read_back = {20: content(d20)}
        self.wavs = {content(d20): wav(d20)}
        self.epoch_feed()
        job = self.job()
        job.act('review')
        job.act('move')
        record = json.loads((folder / mig.MAPPING).read_text(encoding='utf-8'))
        self.assertEqual([m['idx'] for m in record['moves']], [9])
        self.assertEqual({r['slot'] for r in record['rows']}, {3, 4, 5, 7, 9, 12, 20})

    def test_the_guard_also_knows_the_bytes_read_back_this_launch(self):
        job = self.job()
        job.view()                                             # (the read-back bytes, checked, noted with the library)
        listed = self.client.list().data
        self.assertEqual(workbench.old_lites_in_store(self.library.slot_contents(), self.library.content_store_ids(),
                                                      listed), [7])


class KeepAtTests(ResendBase):
    """A kept number (keepAt) survives a live click whose LIST was not read; a number taken since is said, and the next send is free
    to go to the lowest free number."""

    def test_keepat_survives_the_live_drop_and_the_next_list(self):
        self.remake_and_queue()
        self.library.record_floor_result(self.key, 'keep', message='link lost', keep_at=3)
        self.library.record_floor_result(self.key, 'drop', message='Not sent through HX Edit: link lost. Click again.')
        self.floor.files.pop(3)                                # (the DELETE had run)
        self.library.reconcile_floor_list(self.listed())
        self.assertEqual((self.library.floor_record(self.key) or {}).get('keepAt'), 3)
        self.assertTrue(fcs.queue_capture_action(self.library, self.key, 'send', self.firmware)[0])
        self.session()
        self.assertEqual(sorted(self.floor.files), [3])
        self.assertEqual(self.library.floor_record(self.key)['idx'], 3)

    def test_keepat_survives_a_live_click_whose_link_drops_after_the_delete(self):
        import floor_store_live as live
        from floor_store_live import LiveStore
        from test_floor_store_live import FakeScript
        self.remake_and_queue()
        self.library.record_floor_result(self.key, 'drop', message='')    # (a live click: nothing queued before it)
        floor, request = self.floor, self.floor.request

        def dropped(cmd, params):                    # every request after the DELETE: no answer (unplugged)
            if any(op == 'DELETE' for op, _ in floor.log):
                floor.log.append(('after', params))
                raise fcs.TransportError(None, 'timed out')
            return request(cmd, params)
        floor.request = dropped
        script = FakeScript(floor)

        def exports(name, *args):
            if name == 'floor_store_status':
                return {'ready': True}
            if name == 'floor_store_pause':
                return True
            return script(*args)
        store = LiveStore(exports)
        store.note({'type': 'floorStoreLive', 'event': 'ready'})
        said = []
        thread = live.click(store, self.library, self.key, 'send', self.firmware, said.append)
        thread.join(60)
        self.assertFalse(thread.is_alive())
        self.assertNotIn(3, floor.files)                       # the old copy went, the new one did not
        floor.request = request
        self.library.reconcile_floor_list(self.listed())       # the next LIST anywhere
        self.assertEqual((self.library.floor_record(self.key) or {}).get('keepAt'), 3)
        self.assertTrue(fcs.queue_capture_action(self.library, self.key, 'send', self.firmware)[0])
        self.session()
        self.assertEqual(self.library.floor_record(self.key)['idx'], 3)

    def test_a_queued_remove_still_ends_the_record(self):
        self.remake_and_queue()
        self.library.record_floor_result(self.key, 'keep', message='link lost', keep_at=3)
        self.library.record_floor_result(self.key, 'drop', message='Not sent through HX Edit: link lost. Click again.')
        self.assertTrue(fcs.queue_capture_action(self.library, self.key, 'remove', self.firmware)[0])
        self.floor.files.pop(3)
        self.library.reconcile_floor_list(self.listed())
        self.assertIsNone(self.library.floor_record(self.key))

    def test_a_kept_number_taken_since_is_said_and_given_up(self):
        self.remake_and_queue()
        for n in range(2, 6):
            self.floor.fail[('COMMIT', n)] = -68
        self.session()
        self.floor.fail.clear()
        self.floor.put(3, bytes([0xE3]) * 16, kind=1, data=b'f' * 64, name='Full three')
        report = self.session()
        self.assertEqual(sorted(self.floor.files), [3])        # nothing else sent
        record = self.library.floor_record(self.key)
        self.assertNotIn('keepAt', record)
        self.assertIn('Model 3', record['message'])
        self.assertIn('Full three', record['message'])
        self.assertNotIn(self.key, [i['id'] for i in self.library.floor_queue()])
        self.assertEqual(dict((k, s) for k, _, s in report.results)[self.key], 'refused')
        # the next Put on Floor goes to the lowest free number
        self.assertTrue(fcs.queue_capture_action(self.library, self.key, 'send', self.firmware)[0])
        self.session()
        self.assertEqual(self.library.floor_record(self.key)['idx'], 1)


class PedalOnlyWordsTests(ResendBase):
    """The refusal names only what the editor can do on a Pedal-only Floor."""
    firmware = floor_with((1, 3))

    def test_the_words(self):
        self.remake_and_queue()
        self.session()
        words = self.library.floor_record(self.key)['message']
        self.assertNotIn('Remove from Floor', words)
        self.assertIn('still plays on Model 3', words)
        self.assertIn('Model 1', words)


class MoveRecheckTests(UiBase):
    """A slot whose content changed after the Review is not sent with the Review's bytes."""

    def test_a_slot_changed_since_the_review_is_not_sent(self):
        job = self.job()
        job.act('review')
        other = payload(seed=333)
        self.read_back[3] = content(other)
        self.wavs[content(other)] = wav(other)
        self.epoch = 300
        entries = [[slot, c] for slot, c in sorted(self.read_back.items())]
        self.library.set_slot_inventory({'epoch': 300, 'state': 'verified', 'entries': entries, 'remembered': []})
        job.act('move')
        view = job.view()
        self.assertNotIn(3, self.floor.files)
        self.assertNotIn(3, [r['slot'] for r in view['rows']])
        self.assertIn('changed since the Review', next(u['why'] for u in view['unread'] if u['slot'] == 3))
        self.assertEqual(self.rows(view)[4]['result'], 'verified')


class StopTests(UiBase):
    """Stop ends the run after the capture in hand; the next Review takes it up."""
    piece = tmu.PageTests.piece

    def test_stop_after_the_first_send(self):
        job, asked = None, []

        def changed():                               # (the player's Stop, once, after the first send)
            if job is not None and not asked and job.state == 'moving' and (job.progress or {}).get('done') == 1:
                asked.append(1)
                job.act('stop')
        job = self.job(changed=changed)
        job.act('review')
        job.act('move')
        view = job.view()
        rows = self.rows(view)
        self.assertEqual(view['state'], 'done')
        self.assertEqual(rows[3]['result'], 'verified')
        self.assertTrue(rows[4]['result'].startswith('not sent') and 'Stop' in rows[4]['result'])
        self.assertNotIn(4, self.floor.files)
        job.act('close')
        job.act('review')
        job.act('move')
        rows = self.rows(job.view())
        self.assertEqual({s: rows[s]['result'] for s in (3, 4, 5)}, dict.fromkeys((3, 4, 5), 'verified'))

    def test_after_a_stop_close_leaves_the_banner_to_review_the_rest(self):
        job, asked = None, []

        def changed():
            if job is not None and not asked and job.state == 'moving' and (job.progress or {}).get('done') == 1:
                asked.append(1)
                job.act('stop')
        job = self.job(changed=changed)
        job.act('review')
        job.act('move')
        job.act('close')
        view = job.view()
        self.assertFalse(view['dismissed'])
        self.assertIn(4, view['pending'])
        if NODE:
            found = tmu.PageTests.run_page(self, view, tmu.PageTests.DRAW)
            self.assertIn('Review', found['bannerButtons'])

    def test_close_after_a_whole_run_still_puts_the_banner_away(self):
        job = self.job()
        job.act('review')
        job.act('move')
        job.act('close')
        self.assertTrue(job.view()['dismissed'])

    def test_stop_is_refused_when_not_moving(self):
        job = self.job()
        job.act('stop')
        self.assertFalse(job.view()['stopping'])
        self.assertEqual(__import__('lite_migration_ui').checked({'do': 'liteMigration', 'value': 'stop'}), 'stop')


@unittest.skipUnless(NODE, 'node is not installed')
class StopButtonTests(UiBase):
    piece, run_page, DRAW = tmu.PageTests.piece, tmu.PageTests.run_page, tmu.PageTests.DRAW

    def test_the_stop_button_while_moving(self):
        job = self.job()
        job.act('review')
        moving = {**job.view(), 'state': 'moving', 'progress': {'done': 1, 'of': 3}, 'stopping': False}
        found = self.run_page(moving, self.DRAW)
        self.assertEqual(found['buttons'], [['Stop after this capture', False]])
        clicked = self.run_page(moving, 'drawLiteMigration(); const box = body[body.length - 1]; '
                                        'buttons(box)[0].onclick(); return asked;')
        self.assertEqual(clicked, [['library', {'do': 'liteMigration', 'value': 'stop'}]])
        found = self.run_page({**moving, 'stopping': True}, self.DRAW)
        self.assertEqual(found['buttons'], [['Stopping after this capture…', True]])


class ReviewKeepsTheListTests(UiBase):
    """A Review only reads: when its LIST fails, the list known before stays."""

    def test_a_failed_review_list_keeps_the_known_one(self):
        known = self.client.list().data
        self.live.listed, self.live.listed_at = known, 1.0
        for n in range(1, 50):
            self.floor.fail[('LIST', n)] = 'silent'
        job = self.job()
        job.act('review')
        self.assertIs(self.live.listing()[0], known)
        self.assertFalse(self.live.list_stale)
        self.assertEqual(job.view()['state'], 'review')


class UnreadableRecordTests(UiBase):
    """An earlier lite-to-store.json that cannot be read for a moment is tried again; one that still cannot be read is
    left as it is (this run's record is not written, and the run says so), never overwritten with this run's rows only."""

    def first_run(self):
        job = self.job()
        job.act('review')
        job.act('move')
        path = self.folder / 'Migration' / mig.MAPPING
        return path, json.loads(path.read_text(encoding='utf-8'))

    def second_run_reading(self, read_text):
        from unittest.mock import patch
        d21 = payload(seed=21)
        self.slots[21] = ('New', d21)
        self.read_back = {3: content(self.slots[3][1]), 21: content(d21)}
        self.wavs = {content(self.slots[3][1]): wav(self.slots[3][1]), content(d21): wav(d21)}
        self.epoch = getattr(self, 'epoch', 400) + 1
        self.library.set_slot_inventory({'epoch': self.epoch, 'state': 'verified', 'remembered': [],
                                         'entries': [[s, c] for s, c in sorted(self.read_back.items())]})
        job = self.job()
        job.act('review')
        with patch.object(Path, 'read_text', read_text), patch.object(mig.time, 'sleep', lambda _: None):
            job.act('move')
        return job

    def test_a_record_denied_for_a_moment_is_read_on_a_retry(self):
        path, before = self.first_run()
        real, denied = Path.read_text, []

        def read_text(self_, *a, **kw):
            if self_.name == mig.MAPPING and len(denied) < 2:
                denied.append(1)
                raise PermissionError(5, 'Access is denied')
            return real(self_, *a, **kw)
        self.second_run_reading(read_text)
        slots = {r['slot'] for r in json.loads(real(path, encoding='utf-8'))['rows']}
        self.assertEqual(slots, {r['slot'] for r in before['rows']} | {21})

    def test_a_record_that_stays_unreadable_is_not_overwritten(self):
        path, before = self.first_run()
        real = Path.read_text

        def read_text(self_, *a, **kw):
            if self_.name == mig.MAPPING:
                raise PermissionError(5, 'Access is denied')
            return real(self_, *a, **kw)
        job = self.second_run_reading(read_text)
        self.assertEqual(json.loads(real(path, encoding='utf-8'))['rows'], before['rows'])
        self.assertTrue(any('could not be read' in line for line in job.view()['lines']), job.view()['lines'])
        self.assertIn(21, self.floor.files)                     # (the send itself went)


class NoLongerReadWordsTests(UiBase):
    """Nit: a slot shown but whose read no longer holds (a refresh under way) is not called "shown from memory"."""

    def test_the_words(self):
        entries = [[slot, c] for slot, c in sorted(self.read_back.items())]
        self.library.set_slot_inventory({'epoch': 500, 'state': 'refreshing', 'entries': entries,
                                         'verified': [e for e in entries if e[0] != 5], 'remembered': [9]})
        job = self.job()
        job.act('review')
        why = {u['slot']: u['why'] for u in job.view()['unread']}
        self.assertNotIn('memory', why[5])
        self.assertIn('checked again', why[5])
        self.assertIn('memory', why[9])


if __name__ == '__main__':
    unittest.main()
