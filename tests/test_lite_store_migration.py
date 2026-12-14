"""The migration of NAM Lite captures from User IR slots into the store (floor_lite_migration): the plan (IR slot N
-> store number N, a Full on a needed number moved first, blocked rows with their reason, the preview slot left alone),
the dry run (nothing written), the sends, the verify, the Full move with its way back, and the IR clear only after a
second yes. A fake Floor; no device."""
import json
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_capture_store as fcs  # noqa: E402
from floor_capture_store import StoreClient  # noqa: E402
import floor_lite_migration as mig  # noqa: E402
import floor_lite_store as fls  # noqa: E402

from test_lite_store_client import LITE, LITE_READY, LiteFloor  # noqa: E402
from test_lite_store_library import payload  # noqa: E402

WRITES = {'ARM_WRITES', 'BEGIN', 'PUT', 'COMMIT', 'DELETE', 'ABORT'}


def full_raw(seed=1):
    return random.Random(seed).randbytes(48428)


def slots():
    return {3: ('Plexi', payload(seed=3)), 4: ('Plexi L16', payload(16 / 32, seed=4)),
            5: ('Fuzz PED', payload(words=627, seed=5)), 7: ('Old', payload(seed=7)),
            9: ('Clash', payload(seed=9)), 12: ('Odd', payload(12 / 32, seed=12)),
            128: ('Preview a1b2c3', payload(seed=128))}


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.floor = LiteFloor()
        self.slots = slots()
        # already migrated: the capture of slot 7 at 7; a Full at 9 (a number slot 9's Lite needs) and one at 1
        self.floor.put(7, fls.lite_cid(self.slots[7][1]), kind=2, layers=0, data=self.slots[7][1])
        self.raw9 = full_raw(9)
        self.floor.put(9, bytes([0xF9]) * 16, kind=1, data=self.raw9, name='Full nine')
        self.floor.put(1, bytes([0xF1]) * 16, kind=1, data=full_raw(1), name='Full one')
        self.client = StoreClient(self.floor, LITE, token=iter(range(1, 999)).__next__, time_cap=None)

    def plan(self):
        return mig.plan(self.slots, self.client.list().data, store=LITE, firmware=LITE_READY)


class PlanTests(Base):
    def test_the_plan(self):
        result = self.plan()
        actions = {row.slot: row.action for row in result.rows}
        self.assertEqual(actions, {3: 'send', 4: 'send', 5: 'send', 7: 'done', 9: 'send', 12: 'blocked', 128: 'skip'})
        self.assertEqual([(m.idx, m.to, m.name) for m in result.moves], [(9, 2, 'Full nine')])   # 1 taken, 2 free
        self.assertIn('moves from Model 9 to Model 2', next(r for r in result.rows if r.slot == 9).why)
        self.assertIn('not a capture the store takes', next(r for r in result.rows if r.slot == 12).why)
        self.assertEqual(result.used_after, 7)                    # 1, 2, 3, 4, 5, 7, 9
        text = '\n'.join(mig.describe(result))
        self.assertIn('Presets with a NAM Full block on Model 9 must be set to 2', text)
        self.assertIn('4 to send, 1 Full to move, 1 blocked', text)

    def test_a_copy_at_its_number_that_is_not_ok_is_not_already_there(self):
        for state in (1, 3, 4):                                                   # damaged, needs-resend, needs-fix
            with self.subTest(state=state):
                self.floor.files[7]['state'] = state
                row = next(r for r in self.plan().rows if r.slot == 7)
                self.assertEqual(row.action, 'blocked')
                self.assertIn('holds this capture, but', row.why)
        self.floor.files[7]['state'] = 0
        self.assertEqual(next(r for r in self.plan().rows if r.slot == 7).action, 'done')

    def test_reading_and_planning_writes_nothing(self):
        self.plan()
        self.assertFalse(WRITES & set(self.floor.all_ops()))

    def test_blocked_rows(self):
        self.floor.put(3, bytes([0xAA]) * 16, kind=2, layers=16)                 # another Lite at 3
        self.floor.put(20, fls.lite_cid(self.slots[4][1]), kind=2, layers=16)     # slot 4's capture already at 20
        self.floor.put(5, bytes([0xBB]) * 16, kind=1)
        self.floor.files[5]['state'] = 3                                          # a Full to re-send at 5
        firmware = LITE_READY.__class__(store=LITE, full=True, engine=True, source='floor', lite16=True)
        result = mig.plan(self.slots, self.client.list().data, store=LITE, firmware=firmware)
        why = {row.slot: row.why for row in result.rows if row.action == 'blocked'}
        self.assertIn('another capture (Lite 16)', why[3])
        self.assertEqual(why[4], 'already in the store at Model 20: set presets that use Model 4 to Model 20')
        self.assertEqual(why[5], 'This Floor firmware has no NAM Pedal block.')   # (the firmware first)
        firmware = LITE_READY
        result = mig.plan(self.slots, self.client.list().data, store=LITE, firmware=firmware)
        self.assertIn('cannot be moved as it is', next(r for r in result.rows if r.slot == 5).why)

    def test_no_room_for_a_full_move(self):
        for n in range(1, 129):
            if n not in self.floor.files and (n not in self.slots or n == mig.PREVIEW_SLOT):
                self.floor.put(n, bytes([n]) * 16, kind=1)
        result = self.plan()
        self.assertEqual(result.moves, [])
        self.assertIn('store full', next(r for r in result.rows if r.slot == 9).why)

    def test_the_library_names_the_rows(self):
        class Library:
            def payload_metadata(self):
                return {fls.content_id(slots()[3][1]): {'id': 'ab' * 32, 'name': 'Plexi Lead'}}
        result = mig.plan(self.slots, self.client.list().data, store=LITE, library=Library())
        row = next(r for r in result.rows if r.slot == 3)
        self.assertEqual((row.identity, row.library_name), ('ab' * 32, 'Plexi Lead'))


class MigrateTests(Base):
    def test_a_whole_run(self):
        said, asked = [], []

        def confirm(ready):
            asked.append(ready)
            return True
        cleared = []
        result = mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, deep_verify=True,
                             confirm_clear=confirm, clear=lambda ready: cleared.extend(ready) or ready, say=said.append)
        files = self.floor.files
        for slot in (3, 4, 5, 9):
            self.assertEqual(files[slot]['data'], self.slots[slot][1], slot)
            self.assertEqual(files[slot]['cid'], fls.lite_cid(self.slots[slot][1]))
        self.assertEqual((files[4]['kind'], files[4]['layers']), (2, 16))
        self.assertEqual((files[5]['kind'], files[5]['layers']), (3, 0))
        self.assertEqual(files[2]['data'], self.raw9)                            # the Full, moved
        self.assertEqual(files[2]['cid'], bytes([0xF9]) * 16)
        self.assertNotIn(12, files)
        self.assertNotIn(128, files)
        results = {row.slot: row.result for row in result.rows}
        self.assertEqual({s: results[s] for s in (3, 4, 5, 7, 9)}, dict.fromkeys((3, 4, 5, 7, 9), 'verified'))
        self.assertEqual(asked, [[3, 4, 5, 7, 9]])
        self.assertEqual(cleared, [3, 4, 5, 7, 9])
        self.assertTrue(all(row.cleared for row in result.rows if row.slot in cleared))
        self.assertEqual(result.moves[0].result, 'moved to Model 2')
        # the copies and the mapping
        for slot in self.slots:
            self.assertEqual((self.folder / f'{fls.content_id(self.slots[slot][1])}.ir').read_bytes(), self.slots[slot][1])
        self.assertEqual((self.folder / f'full-{"f9" * 16}-9.raw').read_bytes(), self.raw9)
        mapping = json.loads((self.folder / mig.MAPPING).read_text(encoding='utf-8'))
        self.assertEqual({row['slot']: row['result'] for row in mapping['rows']}[4], 'verified')
        # every number asked for was the slot's own
        begins = [p[fcs.P['idx']] for p in self.floor.params('BEGIN')]
        self.assertEqual(begins, [2, 3, 4, 5, 9])

    def test_without_the_second_yes_nothing_is_cleared(self):
        cleared = []
        result = mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, confirm_clear=lambda ready: False,
                             clear=lambda ready: cleared.extend(ready), say=lambda line: None)
        self.assertEqual(cleared, [])
        self.assertFalse(any(row.cleared for row in result.rows))

    def test_without_a_clear_the_slots_are_said(self):
        said = []
        mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, say=said.append)
        self.assertIn('clear these in HX Edit Unbound (Floor slots, Clear): 3, 4, 5, 7, 9', said[-1])

    def test_a_full_that_cannot_go_to_its_new_number_goes_back(self):
        self.floor.fail.update({('BEGIN', 1): fcs.BAD_PARAMS, ('BEGIN', 2): fcs.BAD_PARAMS})
        result = mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, say=lambda line: None)
        self.assertTrue(result.moves[0].result.startswith('not moved (put back at Model 9)'), result.moves[0].result)
        self.assertEqual(self.floor.files[9]['data'], self.raw9)
        self.assertEqual(self.floor.files[9]['kind'], 1)
        row9 = next(r for r in result.rows if r.slot == 9)
        self.assertEqual(row9.action, 'blocked')
        self.assertEqual(self.floor.files[3]['data'], self.slots[3][1])           # the others went

    def test_a_store_not_ready_for_writes_gets_nothing(self):
        self.floor.uptime_ok = 0                                   # (right after a firmware install: the two-minute wait)
        said = []
        result = mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, say=said.append)
        self.assertFalse({'ARM_WRITES', 'DELETE', 'BEGIN'} & set(self.floor.all_ops()))
        self.assertEqual(self.floor.files[9]['data'], self.raw9)                 # the Full stays where it is
        self.assertTrue(said[0].startswith('Nothing sent: the Floor is not ready for writes yet'))
        self.assertTrue(all(r.result.startswith(('not sent', 'not done')) for r in result.rows if r.action == 'send'))

    def test_a_blank_store_is_moved_to_and_formatted_by_its_first_write(self):
        # (a Floor with a fresh store build: never formatted, INFO says mounted 0 and key 35 BLANK)
        self.floor = LiteFloor(mount='blank')
        self.client = StoreClient(self.floor, LITE, token=iter(range(1, 999)).__next__, time_cap=None)
        listed = self.client.list()
        self.assertEqual((listed.ok, listed.data), (True, []))
        said = []
        result = mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, say=said.append)
        self.assertFalse(any(line.startswith('Nothing sent') for line in said), said)
        self.assertEqual(self.floor.mount, 'mounted')
        sent = {r.slot for r in result.rows if r.action == 'send'}
        self.assertEqual(sent, {3, 4, 5, 7, 9})
        self.assertEqual(sent, set(self.floor.files))
        self.assertTrue(all(self.floor.files[n]['data'] == self.slots[n][1] for n in sent))

    def test_an_unmounted_store_gets_nothing(self):
        for mount in ('foreign', 'given-up', 'unsaid', 'pending'):
            with self.subTest(mount=mount):
                floor = LiteFloor(mount=mount)
                client = StoreClient(floor, LITE, token=iter(range(1, 999)).__next__, time_cap=None)
                plan = mig.plan(self.slots, [], store=LITE, firmware=LITE_READY)
                said = []
                mig.migrate(plan, client, self.slots, folder=self.folder, say=said.append)
                self.assertFalse({'ARM_WRITES', 'DELETE', 'BEGIN'} & set(floor.all_ops()))
                self.assertTrue(said[0].startswith('Nothing sent: the Floor'), said[0])
                self.assertIn('read its capture store yet' if mount == 'pending' else 'is not mounted', said[0])

    def test_a_full_that_can_go_nowhere_keeps_its_copy_and_its_number_gets_no_lite(self):
        self.floor.fail.update({('BEGIN', n): fcs.BAD_PARAMS for n in (1, 2, 3, 4)})
        said = []
        result = mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, say=said.append)
        copy = self.folder / f'full-{"f9" * 16}-9.raw'
        self.assertEqual(copy.read_bytes(), self.raw9)
        self.assertTrue(result.moves[0].result.startswith('NOT ON THE FLOOR NOW'), result.moves[0].result)
        self.assertIn(str(copy), result.moves[0].result)
        self.assertNotIn(9, self.floor.files)                                     # (no Lite took its number)
        self.assertEqual(next(r for r in result.rows if r.slot == 9).action, 'blocked')

    def test_the_same_capture_in_two_slots_goes_to_the_first_only(self):
        self.slots[20] = ('Plexi again', self.slots[3][1])
        result = self.plan()
        row = next(r for r in result.rows if r.slot == 20)
        self.assertEqual((row.action, row.why), ('blocked', 'same capture as IR 3: set presets that use Model 20 to Model 3'))

    def test_a_locked_store_stops_the_rest(self):
        self.floor.arm_refuses = fcs.LOCKED
        plan = self.plan()
        plan.moves = []
        next(r for r in plan.rows if r.slot == 9).action = 'blocked'
        result = mig.migrate(plan, self.client, self.slots, folder=self.folder, say=lambda line: None)
        results = [row.result for row in result.rows if row.slot in (3, 4, 5)]
        self.assertTrue(results[0].startswith('failed'))
        self.assertTrue(all(r.startswith('not sent') for r in results[1:]), results)
        self.assertEqual(self.floor.ops().count('BEGIN'), 0)

    def test_a_second_run_finds_the_first_runs_captures(self):
        mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, say=lambda line: None)
        again = self.plan()
        self.assertEqual({r.slot for r in again.rows if r.action == 'done'}, {3, 4, 5, 7, 9})
        self.assertEqual(again.sends(), [])
        self.assertEqual(again.moves, [])


class CommandLineTests(Base):
    def run_main(self, argv, answers=()):
        answers, said = list(answers), []

        class Transport:
            def __init__(inner, tools):
                pass

            def __enter__(inner):
                return self.floor

            def __exit__(inner, *exc):
                return False
        with patch.object(mig.floor_firmware, 'ask_floor', lambda tools: LITE_READY), \
                patch('nam_inventory.scan_payloads', lambda tools: self.slots), \
                patch.object(fcs, 'PrelaunchTransport', Transport), \
                patch('nam_library.Library', side_effect=OSError):
            code = mig.main(argv + ['--folder', str(self.folder / 'm')], ask=lambda q: answers.pop(0), say=said.append)
        return code, said

    def test_the_dry_run_only_prints_the_plan(self):
        code, said = self.run_main(['--dry-run'])
        self.assertEqual(code, 0)
        self.assertIn('4 to send, 1 Full to move, 1 blocked', said[-1])
        self.assertFalse(WRITES & set(self.floor.all_ops()))
        self.assertFalse((self.folder / 'm').exists())

    def test_no_means_nothing_sent(self):
        code, said = self.run_main([], answers=['no'])
        self.assertEqual(said[-1], 'Nothing sent.')
        self.assertFalse(WRITES & set(self.floor.all_ops()))

    def test_yes_then_not_free(self):
        code, said = self.run_main([], answers=['YES', 'no'])
        self.assertEqual(code, 0)
        self.assertEqual(self.floor.files[3]['data'], self.slots[3][1])
        self.assertIn('clear these in HX Edit Unbound', said[-1])     # (the command line has no IR clear)

    def test_a_floor_without_the_lite_store_is_refused(self):
        said = []
        with patch.object(mig.floor_firmware, 'ask_floor', lambda tools: None):
            self.assertEqual(mig.main(['--dry-run'], say=said.append), 1)
        self.assertIn('does not keep NAM Lite captures in its store', said[0])


if __name__ == '__main__':
    unittest.main()
