"""NAM Lite captures in the Floor's store: safeguards. Each class is one
guarantee. Everything runs: the migration against a fake Floor, the library on a temporary folder, the page
and HX Edit scripts in node against fakes. No device, no HX Edit, no launcher, never this PC's own library folder."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_capture_store as fcs  # noqa: E402
import floor_lite_migration as mig  # noqa: E402
import floor_lite_store as fls  # noqa: E402
import nam_inventory  # noqa: E402

from test_lite_store_client import LITE, LITE_READY  # noqa: E402
from test_lite_store_library import payload, wav  # noqa: E402
from test_lite_store_migration import WRITES, Base  # noqa: E402

NODE = shutil.which('node')


def source(name):
    return (ROOT / name).read_text(encoding='utf-8')


def run_node(script, timeout=30):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, 'piece.cjs')
        path.write_text(script, encoding='utf-8')
        run = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=timeout)
    if run.returncode:
        raise AssertionError(run.stderr + run.stdout)
    return json.loads(run.stdout)


def command_line(test, argv, answers=(), *, slots=None, library=None, firmware=LITE_READY):
    """floor_lite_migration.main on the test's fake Floor (Base), its library (None: none), answers to its questions."""
    answers, said = list(answers), []

    class Transport:
        def __init__(inner, tools):
            pass

        def __enter__(inner):
            return test.floor

        def __exit__(inner, *exc):
            return False
    opened = (lambda: library) if library is not None else None
    with patch.object(mig.floor_firmware, 'ask_floor', lambda tools: firmware), \
            patch('nam_inventory.scan_payloads', lambda tools: test.slots if slots is None else slots), \
            patch.object(fcs, 'PrelaunchTransport', Transport), \
            patch('nam_library.Library', opened or (lambda *a, **k: (_ for _ in ()).throw(OSError('no library')))):
        code = mig.main(argv + ['--folder', str(test.folder / 'm')], ask=lambda q: answers.pop(0), say=said.append)
    return code, said


# --- Low: unreadable IR slots, and the library's names in the plan --------------------------------------------------

class FakeChannel:
    """hx_ctl's Channel as read_payloads uses it: GET_IR_INFO / GET_IR_DATA per slot, some refused."""

    def __init__(self, slots, refuse_info=(), refuse_data=()):
        self.slots, self.refuse_info, self.refuse_data = slots, set(refuse_info), set(refuse_data)
        self.ops = []

    def request(self, command, params):
        self.ops.append(command)
        slot = params.get(0x70)
        if command == nam_inventory.GET_IR_INFO:
            if slot in self.refuse_info:
                raise self.error('refused')
            name = self.slots.get(slot, (None,))[0]
            return {0x70: slot, 0x72: 1 if name else 0, 0x6D: (name or '').encode()}
        if command == nam_inventory.GET_IR_DATA:
            if slot in self.refuse_data:
                raise self.error('refused')
            return self.slots[slot][1]
        return {}


class UnreadableSlotTests(Base):
    def setUp(self):
        super().setUp()
        hx_ctl = types.ModuleType('hx_ctl')

        class HxError(Exception):
            pass
        hx_ctl.HxError, hx_ctl.clean_name = HxError, lambda s: s.decode() if isinstance(s, bytes) else s
        FakeChannel.error = HxError
        patcher = patch.dict(sys.modules, {'hx_ctl': hx_ctl})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_read_payloads_says_which_slots_it_could_not_read(self):
        plexi = payload(seed=3)
        channel = FakeChannel({1: ('Plexi', plexi), 2: ('Odd one', plexi), 3: ('Locked', plexi), 6: ('An IR', b'RIFF' * 9)},
                              refuse_info={4}, refuse_data={3})
        found = nam_inventory.read_payloads(channel)
        self.assertEqual(dict(found), {2: ('Plexi', plexi), 3: ('Odd one', plexi)})
        self.assertEqual(found.unreadable, (4, 5))                    # (0-based 3 and 4: IR 4's data, IR 5's info)
        self.assertEqual(channel.ops[-1], nam_inventory.END_EXPORT)

    def test_no_full_is_moved_onto_an_unreadable_slots_number(self):
        found = nam_inventory.Payloads(self.slots)
        found.unreadable = (2, 6)
        result = mig.plan(found, self.client.list().data, store=LITE, firmware=LITE_READY)
        self.assertEqual(result.unreadable, [2, 6])
        self.assertEqual([(m.idx, m.to) for m in result.moves], [(9, 8)])     # 2 and 6 passed over (1, 3-5, 7 taken)
        text = '\n'.join(mig.describe(result))
        self.assertIn('IR slots that could not be read: 2, 6. What they hold is not known: no Full is moved onto those '
                      'numbers. Run it again to read them.', text)

    def test_the_dry_run_says_them_and_writes_nothing(self):
        found = nam_inventory.Payloads(self.slots)
        found.unreadable = (2,)
        code, said = command_line(self, ['--dry-run'], slots=found)
        self.assertEqual(code, 0)
        self.assertTrue(any(line.startswith('IR slots that could not be read: 2.') for line in said), said)
        self.assertFalse(WRITES & set(self.floor.all_ops()))
        self.assertFalse((self.folder / 'm').exists())


class LibraryNamesTests(Base):
    def test_the_plan_names_the_slots_captures_from_the_library(self):
        from nam_library import Library
        library = Library(self.folder / 'lib')
        data = self.slots[3][1]                                     # a kept WAV: its payload is IR 3's
        kept = fls.content_id(data)
        library.folder.mkdir(parents=True, exist_ok=True)
        (library.folder / f'{kept}.wav').write_bytes(wav(data))
        entries = library._read()
        entries[kept] = {'name': 'Plexi Lead', 'format': '.wav'}
        library._write(entries)
        self.assertEqual(library.payload_metadata(), {})            # (the index is empty until it is built)
        catalog = (library.folder / 'catalog.json').read_bytes()
        code, said = command_line(self, ['--dry-run'], library=library)
        self.assertEqual(code, 0)
        row = next(line for line in said if line.lstrip().startswith('3 '))
        self.assertIn('Plexi Lead', row)
        self.assertEqual((library.folder / 'catalog.json').read_bytes(), catalog)   # nothing written to the library
        self.assertFalse((self.folder / 'm').exists())



# --- a Full move never loses the Full -----------------------------------------------------------------------------

def lock_once_after_delete(floor):
    """The Floor's write gate refuses one arm right after a DELETE (the store locked by itself): the move's upload then
    comes back 'locked' and the client remembers it (StoreClient.locked: nothing more would be sent)."""
    delete, arm = floor.do_delete, floor.do_arm_writes
    state = {'refuse': 0}

    def do_delete(params):
        result = delete(params)
        state['refuse'] = 1
        return result

    def do_arm_writes(params):
        if params[fcs.P['flag']] and state['refuse']:
            state['refuse'] -= 1
            raise fcs.TransportError(fcs.LOCKED)
        return arm(params)
    floor.do_delete, floor.do_arm_writes = do_delete, do_arm_writes


class FullMoveTests(Base):
    def copy(self):
        return self.folder / f'full-{"f9" * 16}-9.raw'

    def test_a_store_locked_after_the_delete_gets_the_full_back(self):
        lock_once_after_delete(self.floor)
        said = []
        result = mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, say=said.append)
        move = result.moves[0]
        self.assertTrue(move.result.startswith('not moved (put back at Model 9)'), move.result)
        self.assertTrue(move.result.endswith('(stopped)'), move.result)
        self.assertEqual((self.floor.files[9]['data'], self.floor.files[9]['kind']), (self.raw9, 1))
        self.assertEqual(self.floor.files[9]['cid'], bytes([0xF9]) * 16)
        self.assertEqual([p[fcs.P['idx']] for p in self.floor.params('BEGIN')], [9])    # (the put-back only)
        self.assertNotIn(3, self.floor.files)                                          # a locked store stops the rest
        self.assertEqual(next(r for r in result.rows if r.slot == 9).action, 'blocked')

    def test_without_the_re_arm_the_put_back_would_never_leave_the_pc(self):
        # (the fault fixed: the client remembers the lock and refuses every write after it without sending)
        lock_once_after_delete(self.floor)
        self.client.delete(bytes([0xF9]) * 16, 9, kind=1)
        refused = self.client.upload(self.raw9, {'layout': LITE.layout, 'vmap': LITE.vmap, 'cid': bytes([0xF9]) * 16,
                                                 'name': 'Full nine', 'kind': 1}, at=9)
        self.assertEqual(refused.status, 'locked')
        self.assertTrue(self.client.locked)
        begins = len(self.floor.params('BEGIN'))
        again = self.client.upload(self.raw9, {'layout': LITE.layout, 'vmap': LITE.vmap, 'cid': bytes([0xF9]) * 16,
                                               'name': 'Full nine', 'kind': 1}, at=9)
        self.assertEqual((again.status, len(self.floor.params('BEGIN'))), ('locked', begins))

    def test_any_failure_after_the_delete_puts_it_back(self):
        upload = self.client.upload

        def broken(raw, meta, replace_idx=None, *, stage_only=False, at=None):
            if at == 2:
                raise OSError('the link broke')
            return upload(raw, meta, replace_idx, stage_only=stage_only, at=at)
        self.client.upload = broken
        result = mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, say=lambda line: None)
        self.assertEqual(result.moves[0].result, 'not moved (put back at Model 9): OSError: the link broke')
        self.assertEqual(self.floor.files[9]['data'], self.raw9)
        self.assertEqual(self.floor.files[3]['data'], self.slots[3][1])               # (not a stopping store: the rest go)

    def test_a_full_that_cannot_be_put_back_is_said_with_its_restore(self):
        self.floor.fail.update({('BEGIN', n): fcs.BAD_PARAMS for n in (1, 2, 3, 4)})
        result = mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, say=lambda line: None)
        words = result.moves[0].result
        self.assertTrue(words.startswith('NOT ON THE FLOOR NOW'), words)
        self.assertIn(f'--restore "{self.copy()}"', words)
        self.assertTrue(words.endswith('(stopped)'))
        self.assertNotIn(3, self.floor.files)                                          # nothing more written
        mapping = json.loads((self.folder / mig.MAPPING).read_text(encoding='utf-8'))
        self.assertTrue(mapping['moves'][0]['result'].startswith('NOT ON THE FLOOR NOW'))
        # --restore puts it back at its old number, its name from the mapping
        code, said = command_line(self, ['--restore', str(self.copy())], answers=['YES'])
        self.assertEqual((code, said[-1]), (0, '"Full nine" is back at Model 9.'))
        self.assertEqual((self.floor.files[9]['data'], self.floor.files[9]['kind']), (self.raw9, 1))
        self.assertEqual(self.floor.files[9]['cid'], bytes([0xF9]) * 16)
        self.assertEqual(self.floor.files[9]['name'], 'Full nine')
        # a second time: it is there already, nothing sent
        begins = len(self.floor.params('BEGIN'))
        code, said = command_line(self, ['--restore', str(self.copy())], answers=['YES'])
        self.assertEqual((code, said[-1]), (0, '"Full nine" is on the Floor already, at Model 9. Nothing was sent.'))
        self.assertEqual(len(self.floor.params('BEGIN')), begins)

    def test_restore_refuses_what_it_must_not_do(self):
        self.folder.joinpath('other.raw').write_bytes(b'x')
        code, said = command_line(self, ['--restore', str(self.folder / 'other.raw')])
        self.assertEqual(code, 1)
        self.assertIn('Not a copy this tool made', said[-1])
        copy = self.folder / f'full-{"ee" * 16}-7.raw'                  # its number holds the Lite of IR 7 now
        copy.write_bytes(b'y' * 48428)
        code, said = command_line(self, ['--restore', str(copy)], answers=['YES'])
        self.assertEqual(code, 1)
        self.assertIn('Model 7 holds another capture now', said[-1])
        self.floor.uptime_ok = 0
        copy = self.folder / f'full-{"ee" * 16}-30.raw'
        copy.write_bytes(b'y' * 48428)
        code, said = command_line(self, ['--restore', str(copy)], answers=['YES'])
        self.assertEqual(code, 1)
        self.assertTrue(said[-1].startswith('Nothing sent: the Floor is not ready for writes yet'), said[-1])
        self.assertFalse({'ARM_WRITES', 'BEGIN', 'DELETE'} & set(self.floor.all_ops()))


# --- a moved Full's number in the library, and the presets on its old number ---------------------------------------

class FullNumberTests(Base):
    PRESETS = [[0, 3, 'Clean', [9, 12]], [1, 0, 'Lead', [4]], [2, 7, 'Not read', None], [0, 40, 'Both', [2, 9]]]

    def library(self):
        from nam_library import Library
        library = Library(self.folder / 'lib')
        entries = library._read()
        entries['f9' * 32] = {'name': 'Full nine', 'floorStore': {'state': 'on-floor', 'idx': 9}}
        library._write(entries)
        return library

    def test_the_plan_names_the_presets_seen_on_the_old_number(self):
        result = mig.plan(self.slots, self.client.list().data, store=LITE, firmware=LITE_READY, presets=self.PRESETS)
        self.assertEqual(result.moves[0].presets, ['setlist 0, preset 003 "Clean"', 'setlist 0, preset 040 "Both"'])
        text = '\n'.join(mig.describe(result))
        self.assertIn('Set every NAM Full block on Model 9 to Model 2. This PC records the IR slots of the presets opened '
                      'in HX Edit Unbound, not their Full blocks: check these presets seen using number 9', text)
        self.assertIn('    setlist 0, preset 003 "Clean"', text)
        self.assertNotIn('Lead', text)
        bare = '\n'.join(mig.describe(mig.plan(self.slots, self.client.list().data, store=LITE, firmware=LITE_READY)))
        self.assertIn('check every preset with a NAM Full block (none opened here was seen using number 9).', bare)

    def test_the_result_says_them_and_the_library_has_the_new_number(self):
        library, said = self.library(), []
        result = mig.migrate(mig.plan(self.slots, self.client.list().data, store=LITE, firmware=LITE_READY,
                                      presets=self.PRESETS),
                             self.client, self.slots, folder=self.folder, say=said.append, library=library)
        self.assertEqual(result.moves[0].result, 'moved to Model 2')
        at = said.index('Full "Full nine": moved to Model 2')
        self.assertTrue(said[at + 1].startswith('  Set every NAM Full block on Model 9 to Model 2.'))
        self.assertEqual(said[at + 2:at + 4], ['    setlist 0, preset 003 "Clean"', '    setlist 0, preset 040 "Both"'])
        store = library.entries()['f9' * 32]['floorStore']
        self.assertEqual((store['state'], store['idx']), ('on-floor', 2))
        self.assertEqual(library.floor_queue(), [])                               # (nothing queued by it)

    def test_the_command_line_reads_floor_memory_beside_the_library(self):
        library = self.library()
        (library.folder / 'floor-memory.json').write_text(json.dumps({'presets': {
            '0:3': {'setlist': 0, 'preset': 3, 'name': 'Clean', 'slots': [9]}}}), encoding='utf-8')
        code, said = command_line(self, ['--dry-run'], library=library)
        self.assertEqual(code, 0)
        self.assertIn('    setlist 0, preset 003 "Clean"', said)
        code, said = command_line(self, [], answers=['YES', 'no'], library=library)
        self.assertEqual(library.entries()['f9' * 32]['floorStore']['idx'], 2)


# --- Put on block checks the capture at N against a fresh LIST ---------------------------------------------------

A_CID, B_CID = bytes([0xA1]) * 16, bytes([0xB2]) * 16


def lite_entry(idx, cid, layers=0, kind=2, state='ok'):
    return types.SimpleNamespace(idx=idx, cid=cid, kind=kind, layers=layers, state=state, crc=7, name='There')


class FloorLive:
    """HX Edit's link with a Floor of its own: read_list reads `floor` (unless unreadable) and brings the catalog in line
    with it, as floor_store_live.LiveStore.read_list does."""
    installed, offered, listed, listed_at = True, True, None, None

    def __init__(self, floor, readable=True):
        self.floor, self.readable, self.reads = list(floor), readable, 0

    def read_list(self, library, firmware, done=None):
        import time
        from test_lite_store_library import Listing
        self.reads += 1
        if self.readable:
            self.listed, self.listed_at = Listing(self.floor), time.monotonic()
            library.reconcile_floor_list(self.listed, requeue=False)
        return None


class PutOnBlockListTests(unittest.TestCase):
    def setUp(self):
        from nam_library import Library
        from test_lite_store_editor import full_less
        from test_lite_store_library import add
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a = add(self.library, 1)
        self.floor = full_less(((380, 3250), (768, 750)))
        self.said, self.clicks = [], []
        entries = self.library._read()
        entries[self.a]['floorLite'] = {'original': {'state': 'on-floor', 'idx': 7, 'cid': A_CID.hex()}}
        self.library._write(entries)

    def put(self, live, click=None, listing=None):
        import tone_preview
        return tone_preview.put_in_store(live, self.library, self.floor, self.a, 'original',
                                         lambda words, busy=False: self.said.append(words), wait=5.0,
                                         click=click or (lambda *a: self.clicks.append(a)), listing=listing)

    def test_the_number_is_given_when_a_fresh_list_shows_the_capture_there(self):
        live = FloorLive([lite_entry(7, A_CID)])
        self.assertEqual(self.put(live), 7)
        self.assertEqual((live.reads, self.clicks), (1, []))

    def test_a_list_read_moments_ago_is_not_read_again(self):
        import time
        live = FloorLive([])
        live.listed, live.listed_at = [lite_entry(7, A_CID)], time.monotonic()
        self.assertEqual(self.put(live), 7)
        self.assertEqual(live.reads, 0)
        live.listed_at -= 60                                           # (stale: read again, and the Floor is empty now)
        self.assertIsNone(self.put(live))
        self.assertEqual(live.reads, 1)

    def test_another_capture_at_the_number_now_is_never_taken(self):
        import time
        live = FloorLive([lite_entry(7, B_CID)])

        def click(live_store, library, key, action, floor, notice):
            self.clicks.append((key, action))                          # (sent again: it lands on 12)
            entries = library._read()
            entries[self.a]['floorLite'] = {'original': {'state': 'on-floor', 'idx': 12, 'cid': A_CID.hex()}}
            library._write(entries)
            live_store.listed = [lite_entry(7, B_CID), lite_entry(12, A_CID)]
            live_store.listed_at = time.monotonic()
            return None
        self.assertEqual(self.put(live, click=click), 12)
        self.assertEqual(self.clicks, [(f'{self.a}:original', 'send')])

    def test_the_same_id_as_another_kind_is_not_the_capture(self):
        live = FloorLive([lite_entry(7, A_CID, layers=16)])            # (a Light 16 file with that id)
        self.assertIsNone(self.put(live))
        self.assertEqual(self.said[-1], 'The Floor’s capture store does not show this capture at Model 7. The block was '
                                        'not changed: read the store again in the Floor view, then try again.')
        self.assertEqual(self.clicks, [])

    def test_a_list_that_cannot_be_read_leaves_the_block_alone(self):
        live = FloorLive([lite_entry(7, A_CID)], readable=False)
        self.assertIsNone(self.put(live))
        self.assertIn('could not be checked against the Floor’s capture store just now', self.said[-1])
        self.assertEqual(self.clicks, [])

    def test_without_hx_edits_link_the_launchs_own_list_is_the_check(self):
        self.assertEqual(self.put(None, listing=lambda: [lite_entry(7, A_CID)]), 7)
        self.assertIsNone(self.put(None, listing=lambda: [lite_entry(7, B_CID)]))
        self.assertIsNone(self.put(None, listing=lambda: None))
        self.assertIn('could not be checked', self.said[-1])


# --- Clear never wipes an old IR-slot Lite that is not in the store at its number ---------------------------------

class ClearOldLiteTests(unittest.TestCase):
    def setUp(self):
        import focus_view
        from nam_library import Library
        from test_lite_store_library import Listing
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.library = Library(self.root / 'NAM Library')
        self.data = payload(seed=21)                                  # a kept WAV: the capture in IR 21
        self.kept = fls.content_id(self.data)
        self.library.folder.mkdir(parents=True)
        (self.library.folder / f'{self.kept}.wav').write_bytes(wav(self.data))
        entries = self.library._read()
        entries[self.kept] = {'name': 'Plexi', 'format': '.wav'}
        self.library._write(entries)
        self.stranger = payload(seed=30)                              # IR 30: a capture this library does not know
        self.library.set_slot_inventory({'epoch': 1, 'state': 'verified', 'remembered': [],
                                         'entries': [[21, self.kept], [30, fls.content_id(self.stranger)]]})
        self.Listing = Listing
        self.addCleanup(focus_view.set_store_captures, False)

    def view(self, listed):
        import workbench
        store = ('no-full', 'x', True, (LITE, listed, 'live', None), {'original': ('ready', '')})
        return workbench.library_view(self.library, store=store)['storeSlots']

    def test_only_a_capture_the_list_shows_at_its_number_counts_as_in_the_store(self):
        cid = fls.lite_cid(self.data)
        self.assertEqual(self.view(self.Listing([lite_entry(21, cid)]))['oldInStore'], [21])
        self.assertEqual(self.view(self.Listing([lite_entry(22, cid)]))['oldInStore'], [])           # another number
        self.assertEqual(self.view(self.Listing([lite_entry(21, B_CID)]))['oldInStore'], [])         # another capture
        self.assertEqual(self.view(self.Listing([lite_entry(21, cid, layers=16)]))['oldInStore'], [])   # another kind
        self.assertEqual(self.view(self.Listing([lite_entry(21, cid, state='damaged')]))['oldInStore'], [])
        self.assertEqual(self.view(None)['oldInStore'], [])                                          # no LIST read
        # a slot shown from memory only is not known to hold it
        self.library.set_slot_inventory({'epoch': 2, 'state': 'verified', 'remembered': [21], 'entries': [[21, self.kept]]})
        self.assertEqual(self.view(self.Listing([lite_entry(21, cid)]))['oldInStore'], [])

    def test_the_migrations_mapping_names_a_capture_the_library_does_not_know(self):
        listed = self.Listing([lite_entry(30, fls.lite_cid(self.stranger), kind=2)])
        self.assertEqual(self.view(listed)['oldInStore'], [])
        folder = self.root / 'Migration'                               # (beside the library, as the tool writes it)
        folder.mkdir()
        (folder / mig.MAPPING).write_text(json.dumps({'rows': [
            {'slot': 30, 'content': fls.content_id(self.stranger), 'cid': fls.lite_cid(self.stranger).hex(),
             'variant': 'original', 'result': 'verified'}]}), encoding='utf-8')
        self.assertEqual(self.view(listed)['oldInStore'], [30])

    def test_checked_clear_refuses_an_old_lite_not_in_the_store(self):
        import focus_view
        import workbench
        view = workbench.WorkbenchView.__new__(workbench.WorkbenchView)
        view.state = {'captures': [{'slot': 21, 'id': self.kept}], 'otherCaptures': [{'slot': 30}],
                      'versionCaptures': [{'slot': 40, 'id': self.kept, 'version': 'pedal'}], 'irs': [{'slot': 5}],
                      'blocks': []}
        view.library = {'storeSlots': self.view(self.Listing([lite_entry(21, fls.lite_cid(self.data))]))}
        self.assertEqual(view.checked_clear({'slots': [30]}), {'action': 'clear', 'slots': [30]})   # a store for the Full only: as before
        focus_view.set_store_captures(True)
        self.assertEqual(view.checked_clear({'slots': [21, 5]}), {'action': 'clear', 'slots': [5, 21]})
        for slots in ([30], [40], [21, 30]):
            self.assertIsNone(view.checked_clear({'slots': slots}), slots)
        view.library = None                                             # (no store view: nothing old is cleared)
        self.assertIsNone(view.checked_clear({'slots': [21]}))
        self.assertEqual(view.checked_clear({'slots': [5]}), {'action': 'clear', 'slots': [5]})

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_page_keeps_old_rows_out_of_clear_and_of_unused_versions(self):
        layout = json.dumps(str(ROOT / 'workbench_layout.js'))
        rows = [{'slot': 21, 'old': True, 'version': 'original', 'users': []},
                {'slot': 30, 'old': True, 'version': 'pedal', 'users': []},
                {'slot': 40, 'version': 'pedal', 'users': []}, {'slot': 5, 'kind': 'ir', 'users': []}]
        got = run_node(f"""const L = require({layout});
const rows = {json.dumps(rows)};
const split = L.workbenchOldLiteClear(rows, {{oldInStore: [21]}});
const none = L.workbenchOldLiteClear(rows, null);
process.stdout.write(JSON.stringify({{clear: split.clear.map(r => r.slot), held: split.held.map(r => r.slot),
  noneHeld: none.held.map(r => r.slot), unused: L.workbenchUnusedVersions(rows).map(r => r.slot)}}));""")
        self.assertEqual(got, {'clear': [21, 40, 5], 'held': [30], 'noneHeld': [21, 30], 'unused': [40]})
        page = source('workbench.html')
        start = page.index('function askClear(rows) {')
        self.assertIn('if (liteSlotPage()) { const split = workbenchOldLiteClear(rows, lib && lib.storeSlots); '
                      'if (split.held.length) { askClearHeld(split); return; } }', page[start:start + 400])
        held = page[page.index('function askClearHeld(split) {'):start]
        self.assertIn("' · not in the store yet'", held)


# --- HX Edit's own drags never give a Lite block an IR slot number -----------------------------------------------

class StoreNumberMetadataTests(unittest.TestCase):
    """The store number HX Edit's drags use comes with the payload's metadata: the catalog's record from the store's last
    LIST of the same store id and kind (Library.payload_metadata 'store')."""

    def setUp(self):
        from nam_library import Library
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'NAM Library'))
        self.data = payload(seed=21)
        self.kept = fls.content_id(self.data)
        self.library.folder.mkdir(parents=True)
        (self.library.folder / f'{self.kept}.wav').write_bytes(wav(self.data))
        entries = self.library._read()
        entries[self.kept] = {'name': 'Plexi', 'format': '.wav'}
        self.library._write(entries)
        self.library.register_payload(self.kept, self.library.folder / f'{self.kept}.wav')   # (as prime_library does)

    def record(self, **record):
        entries = self.library._read()
        entries[self.kept]['floorLite'] = {'original': record}
        self.library._write(entries)

    def test_the_store_number_of_the_same_capture(self):
        before = self.library.payload_metadata()
        self.assertNotIn('store', before[self.kept])                        # (every other Floor: exactly as before)
        self.record(state='on-floor', idx=40, cid=fls.lite_cid(self.data).hex())
        self.assertEqual(self.library.payload_metadata()[self.kept], {**before[self.kept], 'store': 40})
        self.record(state='on-floor', idx=40, cid=B_CID.hex())                # another store file under the record
        self.assertNotIn('store', self.library.payload_metadata()[self.kept])
        self.record(state='pending', cid=fls.lite_cid(self.data).hex())
        self.assertNotIn('store', self.library.payload_metadata()[self.kept])


@unittest.skipUnless(NODE, 'node is not installed')
class LiteDropRuleTests(unittest.TestCase):
    def rule(self, *args):
        view = source('nam_view.js')
        piece = view[view.index("const LITE_DROP_BLOCKS = "):view.index('function installNamView(')]
        return run_node(piece + f'\nprocess.stdout.write(JSON.stringify(liteStoreDropOf(...{json.dumps(list(args))})));')

    def test_the_store_number_and_its_block_or_why_not(self):
        content = 'c' * 64
        self.assertIsNone(self.rule(21, content, {'id': 'a' * 64, 'store': 40}, False))           # every other Floor
        self.assertEqual(self.rule(21, content, {'id': 'a' * 64, 'name': 'Plexi', 'store': 40}, True),
                         {'slot': 40, 'engine': 'HD2_AmpNAMLite', 'blocks': ['HD2_AmpNAMLite'], 'name': 'Plexi'})
        self.assertEqual(self.rule(21, content, {'id': 'a' * 64, 'version': 'pedal', 'store': 9}, True)['engine'],
                         'HD2_AmpNAMPedal')
        self.assertIn('old Lite capture — migrate first', self.rule(21, content, {'id': 'a' * 64, 'name': 'Plexi'}, True)['refused'])
        self.assertIn('old Lite capture — migrate first', self.rule(21, content, None, True)['refused'])
        self.assertIn('not been read back', self.rule(21, None, None, True)['refused'])
        for number in (0, 129, 2.5, '40'):
            self.assertIn('refused', self.rule(21, content, {'id': 'a' * 64, 'store': number}, True))


def drop_harness():
    """test_insert_between's fake HX Edit and drop hook, with namView.liteStoreDrop and target_binding's setModelCapture."""
    import test_insert_between as tib
    harness = tib.HARNESS.replace('const namView = {isNamSlot: () => true,',
                                  'const namView = {liteStoreDrop: slot => LITE(slot), isNamSlot: () => true,')
    harness = harness.replace('const targetBinding = {\n  insertBlock,',
                              'const targetBinding = {\n  insertBlock,\n  setModelCapture: (editor, dsp, name, symbol, slot) => '
                              '{ calls.push(\'setModelCapture \' + name + \' \' + symbol + \' \' + slot); },')
    harness = harness.replace("engines = new Set(['HD2_AmpNAMLite'])",
                              "engines = new Set(['HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'HD2_AmpNAMLite16'])")
    assert 'liteStoreDrop' in harness and 'setModelCapture' in harness and 'HD2_AmpNAMPedal' in harness
    insert = "const stepOpens = open => open, stepCloses = close => close;\n" + tib.BINDING[tib.BINDING.index('  function insertBlock('):tib.BINDING.index('  // The Workbench: a block removed')]
    start = tib.TONE.index('    function insertBetween(D, info, symbol, slot) {')
    hook = tib.TONE[start:tib.TONE.index('    Interceptor.attach(base.add(0x513620), {', start)]
    return ('let LITE = () => null;\n' + harness % {'insert': insert, 'hook': hook}
            + '\nfunction runLite(c) { LITE = slot => (c.lite === undefined ? null : {...c.lite, asked: slot}); const r = run(c);'
              ' r.notices = sent.filter(m => m.type === "dspNotice").map(m => m.text); return r; }')


AMP = {'name': 'block0', 'path': 0, 'position': 0, 'model': 'HD2_AmpSoldano', 'index': 0}
A2 = {'name': 'block1', 'path': 0, 'position': 1, 'model': 'HD2_AmpNAMLite', 'index': 3}
IRB = {'name': 'block1', 'path': 0, 'position': 1, 'model': 'HD2_ImpulseResponse1024', 'index': 9}
PEDAL = {'slot': 40, 'engine': 'HD2_AmpNAMPedal'}
NO = {'refused': 'The capture in User IR 24 is an old Lite capture — migrate first'}


@unittest.skipUnless(NODE, 'node is not installed')
class DragTests(unittest.TestCase):
    """The drop hook's own code (pickerCaptureDrop, the IR list's and NAM tab's drops) against test_insert_between's
    fake HX Edit, the capture's IR slot 24 always, its store number 40 when it has one."""

    def drop(self, case):
        return run_node(drop_harness() + f'\nprocess.stdout.write(JSON.stringify(runLite({json.dumps(case)})));')

    def test_the_ir_lists_drop_onto_a_lite_block_sets_its_store_number(self):
        result = self.drop({'blocks': [AMP, A2], 'mode': 0, 'row': 0, 'col': 1, 'slot': 24, 'picker': False, 'plan': None,
                            'lite': {'slot': 40, 'engine': 'HD2_AmpNAMLite'}})
        self.assertEqual(result['calls'], ['setIndex block1 40'])
        self.assertFalse(result['hxEdit'])
        self.assertIn('store-capture-set', result['trace'])

    def test_onto_another_block_the_version_and_its_number_go_as_one_step(self):
        result = self.drop({'blocks': [AMP, IRB], 'mode': 0, 'row': 0, 'col': 1, 'slot': 24, 'picker': False, 'plan': None,
                            'lite': PEDAL})
        self.assertEqual(result['calls'], ['setModelCapture block1 HD2_AmpNAMPedal 40'])
        result = self.drop({'blocks': [AMP, A2], 'mode': 0, 'row': 0, 'col': 1, 'slot': 24, 'plan': None, 'lite': PEDAL})
        self.assertEqual(result['calls'], ['setModelCapture block1 HD2_AmpNAMPedal 40'])      # (from the picker)

    def test_between_two_blocks_it_is_inserted_on_its_number(self):
        for picker in (True, False):
            result = self.drop({'blocks': [AMP, IRB], 'mode': 3, 'row': 0, 'col': 0, 'slot': 24, 'picker': picker,
                                'plan': [{'name': 'block1', 'row': 0, 'col': 2}], 'lite': PEDAL})
            self.assertEqual(result['calls'], ['move block1', 'add HD2_AmpNAMPedal', 'slot 40'], picker)
            self.assertEqual(result['steps'], 1)
            self.assertTrue(result['undoneEqualsStart'])
            # (HX Edit cannot be left to paste it as an IR: without a plan it is refused)
            result = self.drop({'blocks': [AMP, IRB], 'mode': 3, 'row': 0, 'col': 0, 'slot': 24, 'picker': picker,
                                'plan': None, 'lite': PEDAL})
            self.assertEqual((result['calls'], result['hxEdit']), ([], False), picker)
            self.assertIn('lite-store-refused', result['trace'])

    def test_an_empty_place_gets_the_block_on_its_number(self):
        result = self.drop({'blocks': [AMP, IRB], 'mode': 2, 'row': 0, 'col': 3, 'slot': 24, 'plan': None,
                            'lite': {'slot': 40, 'engine': 'HD2_AmpNAMLite16'}})
        self.assertEqual(result['calls'], ['addCapture HD2_AmpNAMLite16 40'])

    def test_an_old_lite_not_in_the_store_is_refused_with_why_everywhere(self):
        for case in ({'mode': 0, 'col': 1, 'picker': False}, {'mode': 0, 'col': 1}, {'mode': 2, 'col': 3},
                     {'mode': 3, 'col': 0, 'picker': False, 'plan': [{'name': 'block1', 'row': 0, 'col': 2}]},
                     {'mode': 3, 'col': 0, 'plan': [{'name': 'block1', 'row': 0, 'col': 2}]}):
            result = self.drop({'blocks': [AMP, A2], 'row': 0, 'slot': 24, 'plan': None, **case, 'lite': NO})
            self.assertEqual((result['calls'], result['hxEdit'], result['steps']), ([], False, 0), case)
            self.assertEqual(result['notices'], [NO['refused']], case)

    def test_every_other_floor_drops_as_before(self):
        result = self.drop({'blocks': [AMP, IRB], 'mode': 2, 'row': 0, 'col': 3, 'slot': 24, 'plan': None})
        self.assertEqual(result['calls'], ['addCapture HD2_AmpNAMLite 24'])
        result = self.drop({'blocks': [AMP, A2], 'mode': 0, 'row': 0, 'col': 1, 'slot': 24, 'picker': False, 'plan': None})
        self.assertEqual(result['calls'], ['setIndex block1 24'])

    def test_a_library_capture_is_not_dragged_as_an_ir_slot_there(self):
        view = source('tone_view.js')
        body = view[view.index('  function startChainDrag(what) {'):view.index('  function chainDragTook(identity) {')]
        script = ('const AUDITION_SLOT = 128; let chainDrag = null, asked = [];\n'
                  'const chainDragApi = {windowOf: () => ({isNull: () => true})}, profile = {namCategory: true};\n'
                  'const namView = {verifiedCaptureSlot: id => { asked.push(id); return 12; }, isNamSlot: () => true, '
                  'chainPanel: () => null};\n'
                  'const run = (liteStore, what) => { asked = []; const started = new Function("liteStore", "chainDragApi", '
                  '"chainDrag", "profile", "namView", "AUDITION_SLOT", ' + json.dumps(body + '\nreturn startChainDrag;')
                  + ')(liteStore, chainDragApi, chainDrag, profile, namView, AUDITION_SLOT)(what); return [started, asked]; };\n'
                  "process.stdout.write(JSON.stringify([run(true, 'a'.repeat(64)), run(false, 'a'.repeat(64)), "
                  'run(true, {slot: 12})]));')
        lite, full_only, slot = run_node(script)
        self.assertEqual(lite, [False, []])                       # (the NAM tab's drop then puts it on as Use / Load does)
        self.assertEqual(full_only, [False, ['a' * 64]])                # (every other Floor: as before, to its IR slot)
        self.assertEqual(slot, [False, []])

    def test_a_capture_row_chosen_in_the_picker_goes_on_by_its_store_number(self):
        view = source('tone_view.js')
        body = view[view.index('  function chooseStoreCapture('):view.index('  function finishPendingCapture() {')]
        script = ('let calls = [], sent = [];\n'
                  'const controller = {add: o => ({readPointer: () => "editor", readS32: () => 0})};\n'
                  'const block = () => "block1", clearSelection = () => calls.push("deselected"), send = m => sent.push(m);\n'
                  'let model = "HD2_AmpNAMLite", index = 3, room = null;\nconst namRoomOn = () => room;\n'
                  'const targetBinding = {peekModel: () => ({model}), peekSlot: () => index,\n'
                  '  setIndex: (e, d, n, s) => calls.push(`setIndex ${n} ${s}`),\n'
                  '  setModelCapture: (e, d, n, m, s) => calls.push(`setModelCapture ${n} ${m} ${s}`)};\n'
                  + body +
                  '\nconst go = (lite, m) => { calls = []; sent = []; model = m; chooseStoreCapture(controller, {}, {slot: 24}, lite);'
                  ' return [calls, sent.filter(x => x.type === "dspNotice").map(x => x.text)]; };\n'
                  'const out = [go({slot: 40, engine: "HD2_AmpNAMLite"}, "HD2_AmpNAMLite"),'
                  ' go({slot: 40, engine: "HD2_AmpNAMPedal"}, "HD2_AmpNAMLite"), go({refused: "no"}, "HD2_AmpNAMLite")];\n'
                  'room = "full"; out.push(go({slot: 40, engine: "HD2_AmpNAMPedal"}, "HD2_AmpSoldano"));\n'
                  'process.stdout.write(JSON.stringify(out));')
        same, other, refused, full = run_node(script)
        self.assertEqual(same, [['setIndex block1 40'], []])
        self.assertEqual(other, [['setModelCapture block1 HD2_AmpNAMPedal 40'], []])
        self.assertEqual(refused, [['deselected'], ['no']])
        self.assertEqual(full, [['deselected'], ['full']])
        # (and chooseCapture takes this path first on such a Floor only: namView.liteStoreDrop is null elsewhere)
        start = view.index('  function chooseCapture(controller, list, entry) {')
        self.assertIn('const lite = namView.liteStoreDrop?.(entry.slot) || null;', view[start:start + 900])


# --- installStore and setIndex run, with HX Edit's undo rule ------------------------------------------------------

@unittest.skipUnless(NODE, 'node is not installed')
class InstallStoreRunTests(unittest.TestCase):
    def test_put_on_block_is_one_undo_step_and_refuses_before_any_write(self):
        """tone_view's own installStore over target_binding's own setIndex / setModelCapture (liteStore) on a fake edit
        buffer that keeps undo steps as HX Edit 3.82 does (lite_store_install_probe.cjs)."""
        done = subprocess.run([NODE, str(ROOT.parent / 'tests' / 'lite_store_install_probe.cjs')], capture_output=True,
                              text=True, timeout=30, cwd=ROOT)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn('lite store install probe passed', done.stdout)


# --- a Pedal-only marker ([3] or [1, 3]) sends the Pedal to the store, independently of the Lite kind ---------------

def floor_with(kinds, pedal=True):
    """The Floor's 0x4f answer with a store of these kinds (a Full kind with its table ids), NAM A2 Lite and (pedal) the
    NAM Pedal block."""
    import floor_firmware
    table = {'fmt': 2, 'n': 128, 'lo': 1, 'hi': 128, 'put_max': 960, 'kinds': list(kinds)}
    if 1 in kinds:
        table.update(layout=0x1111, vmap=0x2222)
    blocks = [[380, 3250]] + ([[768, 750]] if pedal else [])
    return floor_firmware.from_identity({'fmt': 1, 'ver': 2, 'feat': ['store', 'store_emmc'], 'blocks': blocks,
                                         'store': table})


class PedalStoreTests(unittest.TestCase):
    def test_the_gate_per_kind(self):
        import floor_firmware
        for kinds, lite, pedal in (((3,), False, True), ((1, 3), False, True), ((2, 3), True, False), ((2,), True, False),
                                   ((1, 2, 3), True, False), ((1,), False, False)):
            floor = floor_with(kinds)
            self.assertIsNotNone(floor.store, kinds)
            self.assertEqual((floor_firmware.lite_store(floor), floor_firmware.pedal_store(floor)), (lite, pedal), kinds)
            self.assertEqual(floor_firmware.store_variant(floor, 'pedal'), lite or pedal, kinds)
            self.assertEqual(floor_firmware.store_variant(floor, 'original'), lite, kinds)
        self.assertEqual(floor_firmware.lite_store_status(floor_with((1, 3)), 'pedal'), ('ready', ''))
        self.assertEqual(floor_firmware.lite_store_status(floor_with((1, 3)), 'original')[0], 'no-lite')
        self.assertEqual(floor_firmware.lite_store_status(floor_with((3,), pedal=False), 'pedal')[0], 'no-block')
        self.assertFalse(floor_firmware.pedal_store(None))

    def test_the_catalog_gives_the_pedal_block_a_number_knob_only(self):
        import nam_catalog
        self.assertEqual(nam_catalog.floor_catalog_loads(floor_with((1, 3))).get('pedal_store'), True)
        self.assertNotIn('lite_store', nam_catalog.floor_catalog_loads(floor_with((1, 3))))
        self.assertNotIn('pedal_store', nam_catalog.floor_catalog_loads(floor_with((2, 3))))
        self.assertNotIn('pedal_store', nam_catalog.floor_catalog_loads(floor_with((1,))))
        from test_floor_full_catalog import BASE, patched
        if not BASE:
            self.skipTest('needs the HX Edit 3.82 catalog files')
        temp, res = patched(pedal=True, pedal_store=True)
        self.addCleanup(temp.cleanup)
        found = nam_catalog.ir_parameters(res)
        self.assertEqual((found['HD2_AmpNAMPedal'], found['HD2_AmpNAMLite']), ([], ['Index']))

    def test_put_on_block_sends_the_pedal_to_the_store_there(self):
        import tone_preview
        from nam_library import Library
        from test_lite_store_library import add
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        library = Library(Path(folder.name, 'lib'))
        a = add(library, 1)
        said, asked = [], []

        def click(live, lib, key, action, floor, notice):
            asked.append((key, action))
            entries = lib._read()
            entries[a]['floorLite'] = {'pedal': {'state': 'on-floor', 'idx': 9, 'cid': A_CID.hex()}}
            lib._write(entries)
            return None
        live = FloorLive([lite_entry(9, A_CID, kind=3, layers=0)])
        number = tone_preview.put_in_store(live, library, floor_with((1, 3)), a, 'pedal',
                                           lambda words, busy=False: said.append(words), click=click)
        self.assertEqual(number, 9)
        self.assertEqual(asked, [(f'{a}:pedal', 'send')])
        self.assertIsNone(tone_preview.put_in_store(live, library, floor_with((1, 3)), a, 'original',
                                                    lambda words, busy=False: said.append(words), click=click))
        self.assertEqual(said[-1], 'This Floor firmware keeps NAM Lite captures in User IR slots.')
        preview = source('tone_preview.py')
        self.assertIn("            if capture_version == 'pedal' and floor_firmware.pedal_store(self.floor):\n"
                      "                # (a store that takes Pedal captures without the Lite kind: the Pedal goes there, "
                      "independently)\n                install_store(identity, 'pedal', version)\n", preview)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_scripts_take_the_pedal_blocks_number_there(self):
        view = source('nam_view.js')
        start = view.index('  irParameters = liteStoreIrParameters(irParameters, profile.liteStore);')
        lines = view[start:view.index('\n', view.index('if (profile.pedalStore === true', start)) + 1]
        lite = view[view.index('const LITE_STORE_MODELS = '):view.index('function liteStoreIrParameters(')]
        rule = view[view.index('function liteStoreIrParameters('):view.index('// HX Edit\'s own drags and picker rows')]
        params = {'HD2_AmpNAMLite': ['Index'], 'HD2_AmpNAMPedal': ['Index'], 'HD2_ImpulseResponse1024': ['Index']}
        got = run_node(lite + rule + 'const run = profile => { let irParameters = ' + json.dumps(params) + ';\n' + lines
                       + 'return irParameters; };\nprocess.stdout.write(JSON.stringify([run({pedalStore: true}), run({}), '
                         'run({liteStore: true})]));')
        self.assertEqual(got[0], {**params, 'HD2_AmpNAMPedal': []})
        self.assertEqual(got[1], params)
        self.assertEqual(got[2], {**params, 'HD2_AmpNAMLite': [], 'HD2_AmpNAMPedal': [], 'HD2_AmpNAMLite16': [],
                                  'HD2_AmpNAMLite14': []})
        launcher = source('start-hx-edit-nam.pyw')
        self.assertIn("        elif floor_firmware.pedal_store(FLOOR_SEEN):", launcher)
        self.assertIn("            options['pedalStore'] = True\n", launcher)


class LostDeleteReplyTests(Base):
    """H3 (after review): a DELETE that ran but whose reply was lost comes back as busy; the LIST says whether it ran."""

    def test_a_delete_whose_reply_was_lost_goes_on_with_the_move(self):
        self.floor.fail[('DELETE', 1)] = 'lost'
        result = mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, say=lambda line: None)
        self.assertEqual(result.moves[0].result, 'moved to Model 2')
        self.assertEqual((self.floor.files[2]['data'], self.floor.files[2]['cid']), (self.raw9, bytes([0xF9]) * 16))
        self.assertEqual(self.floor.files[9]['data'], self.slots[9][1])              # (and the Lite of IR 9 at 9)

    def test_a_lost_reply_and_no_list_is_said_loudly_with_the_copy(self):
        self.floor.fail[('DELETE', 1)] = 'lost'
        delete = self.client.delete

        def deleted(*args, **kwargs):
            answer = delete(*args, **kwargs)
            self.client.list = lambda: types.SimpleNamespace(ok=False, status='busy', message='no answer', data=None)
            return answer
        self.client.delete = deleted
        result = mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, say=lambda line: None)
        words = result.moves[0].result
        self.assertTrue(words.startswith('NOT KNOWN WHETHER IT IS ON THE FLOOR'), words)
        self.assertIn(f'--restore "{self.folder / ("full-" + "f9" * 16 + "-9.raw")}"', words)
        self.assertNotIn(3, self.floor.files)                                          # (stopped: nothing more written)


@unittest.skipUnless(NODE, 'node is not installed')
class StoreTargetRunTests(unittest.TestCase):
    """The selected block's store number (storeSlotOf, the Pedal branch too) and the NAM tab's drop onto a new block
    (selectedIsNam: it waited for an IR slot control a store-number block does not have), run in node."""

    def run_view(self, liteStore, pedalStore, model, model_slot=None, index=7):
        view = source('tone_view.js')
        piece = view[view.index('  const liteStore = profile.liteStore === true;'):view.index('  function boundTargetLabel(')]
        selected = view[view.index('  function selectedIsNam() {'):view.index('  // --- Keeping the open capture list current')]
        slot = view[view.index('  function namBlockSlot(controller) {'):view.index('  function undoPosition(controller) {')]
        script = (f'const profile = {json.dumps({"liteStore": liteStore, "pedalStore": pedalStore})};\n'
                  'const controller = {isNull: () => false, add: o => ({readPointer: () => "editor", readS32: () => 0})};\n'
                  'const block = () => "block1", listOwner = () => controller, cursorController = () => controller;\n'
                  f'const targetBinding = {{peekSlot: () => {index}, peekModel: () => ({{model: {json.dumps(model)}}})}};\n'
                  f'const namView = {{modelSlot: () => {json.dumps(model_slot)}}};\n'
                  + piece + slot + selected +
                  '\nprocess.stdout.write(JSON.stringify([storeSlotOf(controller), selectedIsNam()]));')
        return run_node(script)

    def test_the_selected_blocks_store_number(self):
        self.assertEqual(self.run_view(True, False, 'HD2_AmpNAMLite'), [7, True])          # a Lite store: any NAM block
        self.assertEqual(self.run_view(False, True, 'HD2_AmpNAMPedal'), [7, True])         # a Pedal-only store: the Pedal
        self.assertEqual(self.run_view(False, True, 'HD2_AmpNAMLite'), [None, False])      # (its Lite blocks: IR slots)
        self.assertEqual(self.run_view(True, True, 'HD2_AmpNAMLite'), [7, True])           # (both kinds: the Lite store)
        self.assertEqual(self.run_view(False, False, 'HD2_AmpNAMLite'), [None, False])     # every other Floor: as before
        self.assertEqual(self.run_view(False, False, 'HD2_AmpNAMLite', model_slot=21), [None, True])
        self.assertEqual(self.run_view(True, False, 'HD2_AmpNAMLite', index=200), [None, False])


class PedalQueueTests(unittest.TestCase):
    def test_a_pedal_send_is_queued_on_a_pedal_only_store_and_a_lite_is_not(self):
        import floor_capture_store
        import floor_firmware
        from nam_library import Library, store_key
        from test_lite_store_library import add
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        library = Library(Path(folder.name, 'lib'))
        a = add(library, 1)
        entries = library._read()
        entries[a].setdefault('versions', {})['pedal'] = {'quality': 'same'}
        library._write(entries)
        library.version_path(a, 'pedal').parent.mkdir(parents=True, exist_ok=True)
        library.version_path(a, 'pedal').write_bytes(b'RIFF')
        for kinds in ((3,), (1, 3)):
            floor = floor_with(kinds)
            queue = lambda key: floor_capture_store.queue_capture_action(library, key, 'send', floor,  # noqa: E731
                                                                         check=lambda path: None)
            ok, words = queue(store_key(a, 'pedal'))
            self.assertTrue(ok, (kinds, words))
            self.assertEqual(queue(store_key(a, 'original')), (False, floor_firmware.STORE_NO_LITE), kinds)

if __name__ == '__main__':
    unittest.main()
