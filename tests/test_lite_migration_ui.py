"""HX Edit Unbound's Lite migration UI: detect, ask, Review, Move (lite_migration_ui, on floor_lite_migration's engine).

On a Floor whose store lists the Lite kinds, NAM Lite captures still in User IR slots are found from what this launch
already knows (the slot ledger, the library's store ids, the store's last LIST), said in one line on the Workbench, and
moved only after the player's Review and Move. The UI never moves a Full: a Full on a needed number leaves that row
blocked with the command-line tool named. A fake Floor through a stand-in of the live sender; temporary folders only."""
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from floor_capture_store import StoreClient  # noqa: E402
import floor_lite_migration as mig  # noqa: E402
import floor_lite_store as fls  # noqa: E402

from test_lite_store_client import LITE, LITE_READY, LiteFloor  # noqa: E402
from test_lite_store_library import payload  # noqa: E402

WRITES = {'ARM_WRITES', 'BEGIN', 'PUT', 'COMMIT', 'DELETE', 'ABORT'}


def full_raw(seed=1):
    import random
    return random.Random(seed).randbytes(48428)


def slots():
    return {3: ('Plexi', payload(seed=3)), 4: ('Plexi L16', payload(16 / 32, seed=4)),
            5: ('Fuzz PED', payload(words=627, seed=5)), 7: ('Old', payload(seed=7)),
            9: ('Clash', payload(seed=9)), 12: ('Odd', payload(12 / 32, seed=12))}


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.floor = LiteFloor()
        self.slots = slots()
        self.floor.put(7, fls.lite_cid(self.slots[7][1]), kind=2, layers=0, data=self.slots[7][1])
        self.floor.put(9, bytes([0xF9]) * 16, kind=1, data=full_raw(9), name='Full nine')
        self.floor.put(1, bytes([0xF1]) * 16, kind=1, data=full_raw(1), name='Full one')
        self.client = StoreClient(self.floor, LITE, token=iter(range(1, 999)).__next__, time_cap=None)


class PlanWithoutFullMovesTests(Base):
    """The engine's plan for the UI (move_fulls=False): never a Full move; the row a Full is in the way of is blocked."""

    def plan(self, **kw):
        return mig.plan(self.slots, self.client.list().data, store=LITE, firmware=LITE_READY, **kw)

    def test_no_full_moves_and_the_row_is_blocked_with_the_full_and_the_cli_named(self):
        result = self.plan(move_fulls=False)
        self.assertEqual(result.moves, [])
        row = next(r for r in result.rows if r.slot == 9)
        self.assertEqual(row.action, 'blocked')
        self.assertIn('Full nine', row.why)
        self.assertIn('Model 9', row.why)
        self.assertIn('floor_lite_migration.py', row.why)
        actions = {r.slot: r.action for r in result.rows}
        self.assertEqual(actions, {3: 'send', 4: 'send', 5: 'send', 7: 'done', 9: 'blocked', 12: 'blocked'})
        self.assertEqual(result.used_after, 6)                    # 1, 3, 4, 5, 7, 9 (the Full stays at 9)
        self.assertIn('0 Full to move', '\n'.join(mig.describe(result)))

    def test_the_cli_default_still_moves_the_full(self):
        result = self.plan()
        self.assertEqual([(m.idx, m.to) for m in result.moves], [(9, 2)])
        self.assertEqual(next(r for r in result.rows if r.slot == 9).action, 'send')

    def test_a_run_of_the_ui_plan_never_touches_the_full(self):
        result = mig.migrate(self.plan(move_fulls=False), self.client, self.slots, folder=self.folder, say=lambda _: None)
        self.assertEqual(self.floor.files[9]['cid'], bytes([0xF9]) * 16)
        self.assertNotIn('DELETE', self.floor.all_ops())
        self.assertEqual({r.slot: r.result for r in result.rows if r.result},
                         {3: 'verified', 4: 'verified', 5: 'verified', 7: 'verified'})




class MappingWriteTests(Base):
    """lite-to-store.json is replaced after every row; on Windows a file just written can be held for a moment (a scanner):
    the replace is tried again, and a record that still cannot be written does not stop the run."""

    def plan(self):
        return mig.plan(self.slots, self.client.list().data, store=LITE, firmware=LITE_READY, move_fulls=False)

    def test_a_held_file_is_tried_again(self):
        from unittest.mock import patch
        real, failures = Path.replace, []

        def replace(path, target):
            if len(failures) < 2:
                failures.append(path)
                raise PermissionError(5, 'Access is denied')
            return real(path, target)
        with patch.object(Path, 'replace', replace), patch.object(mig.time, 'sleep', lambda _: None):
            result = mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, say=lambda _: None)
        self.assertEqual(len(failures), 2)
        self.assertTrue((self.folder / mig.MAPPING).is_file())
        self.assertEqual(next(r for r in result.rows if r.slot == 3).result, 'verified')

    def test_a_record_that_cannot_be_written_does_not_stop_the_sends(self):
        from unittest.mock import patch
        said = []

        def replace(path, target):
            raise PermissionError(5, 'Access is denied')
        with patch.object(Path, 'replace', replace), patch.object(mig.time, 'sleep', lambda _: None):
            result = mig.migrate(self.plan(), self.client, self.slots, folder=self.folder, say=said.append)
        self.assertEqual({r.slot: r.result for r in result.rows if r.result},
                         {3: 'verified', 4: 'verified', 5: 'verified', 7: 'verified'})
        self.assertTrue(any('lite-to-store.json' in line for line in said))

# --- the UI: detection, Review, Move (lite_migration_ui) -------------------------------------------------------------

import floor_store_live  # noqa: E402
import lite_migration_ui as ui  # noqa: E402
from nam_library import Library  # noqa: E402
from test_lite_store_library import wav  # noqa: E402


def content(data):
    return fls.content_id(data)


class Exports:
    """The live sender's script, as LiveStore calls it: ready unless told otherwise; the pause is taken."""

    def __init__(self, ready=True, why=''):
        self.ready, self.why, self.calls = ready, why, []

    def __call__(self, name, *args):
        self.calls.append(name)
        if name == 'floor_store_status':
            return {'ready': self.ready, 'why': self.why}
        if name == 'floor_store_pause':
            return True
        raise AssertionError(f'no request goes through the script in these tests: {name}')


class UiBase(Base):
    """A Lite-store Floor (LiteFloor), the library on a temporary folder, the live sender's stand-in (LiveStore over the
    fake Floor), the slot ledger as HX Edit read it back, and the exports' raw WAVs (FloorInventoryService.payload_wavs)."""

    def setUp(self):
        super().setUp()
        self.library = Library(self.folder / 'NAM Library')
        self.exports = Exports()
        self.live = floor_store_live.LiveStore(self.exports, transport_factory=lambda progress: self.floor,
                                               status_timeout=2)
        self.session = SimpleNamespace(listed=self.client.list().data)       # (the start session's LIST)
        self.read_back = {slot: content(data) for slot, (_, data) in self.slots.items()}
        self.remembered = []
        self.wavs = {content(data): wav(data) for _, data in self.slots.values()}
        self.changes = 0
        self.checked = []
        self.feed()
        self.floor.log.clear()

    def feed(self):
        entries = [[slot, c] for slot, c in sorted(self.read_back.items())]
        self.assertTrue(self.library.set_slot_inventory({'epoch': len(entries) + 1, 'state': 'verified', 'entries': entries,
                                                         'remembered': list(self.remembered)}))

    def changed(self):
        self.changes += 1

    def job(self, **kw):
        options = dict(session=lambda: self.session, payloads=lambda: dict(self.wavs),
                       names=lambda: {slot: name for slot, (name, _) in self.slots.items()},
                       check_slots=lambda: self.checked.append(True), changed=self.changed, background=False)
        options.update(kw)
        return ui.LiteMigration(self.library, self.live, LITE_READY, **options)

    def rows(self, view):
        return {row['slot']: row for row in view['rows']}


class DetectionTests(UiBase):
    def test_counts_the_ir_slot_lites_the_store_does_not_hold_at_their_number(self):
        found = ui.detect({3: 'a' * 64, 7: 'b' * 64, 9: 'c' * 64},
                          {'b' * 64: (fls.lite_cid(self.slots[7][1]), 'original')}, self.session.listed)
        self.assertEqual(found, {'state': 'pending', 'slots': [3, 9]})

    def test_a_capture_stored_at_another_number_still_counts(self):
        self.floor.put(20, fls.lite_cid(self.slots[3][1]), kind=2, layers=0, data=self.slots[3][1])
        listed = self.client.list().data
        found = ui.detect({3: content(self.slots[3][1])}, {content(self.slots[3][1]): (fls.lite_cid(self.slots[3][1]),
                                                                                       'original')}, listed)
        self.assertEqual(found['slots'], [3])

    def test_no_list_is_unknown_not_a_count(self):
        self.assertEqual(ui.detect({3: 'a' * 64}, {}, None), {'state': 'unknown', 'slots': []})

    def test_the_preview_slot_is_never_counted(self):
        self.assertEqual(ui.detect({128: 'a' * 64}, {}, self.session.listed)['slots'], [])

    def test_the_banner_from_what_this_launch_knows(self):
        view = self.job().view()
        # 3, 4, 5, 9 still in IR slots; 7 is in the store at 7; 12 is no capture the store takes (its bytes are known)
        self.assertEqual(view['pending'], [3, 4, 5, 9])
        self.assertEqual(view['count'], 4)
        self.assertEqual(view['state'], 'idle')
        self.assertFalse(view['dismissed'])

    def test_slots_shown_from_memory_count_too(self):
        self.remembered = [3]
        self.feed()
        self.assertIn(3, self.job().view()['pending'])

    def test_without_a_store_id_a_slot_counts_and_with_one_it_is_matched(self):
        self.wavs.clear()                                     # (no export bytes, nothing in the library: no store ids)
        found = self.job().view()
        # (not known to be in the store: counted, but not 7, where the store holds a Lite: nothing is known to be missing)
        self.assertEqual(found['pending'], [3, 4, 5, 9, 12])
        self.assertEqual(ui.detect({7: 'd' * 64}, {}, self.session.listed)['slots'], [])
        self.floor.put(8, b'\x08' * 16, kind=1, layers=None, data=b'full')      # (a Full there plays on no Lite block: counted)
        self.assertEqual(ui.detect({8: 'd' * 64}, {}, self.client.list().data)['slots'], [8])
        self.assertNotIn(7, ui.detect({7: content(self.slots[7][1])},
                                      {content(self.slots[7][1]): (fls.lite_cid(self.slots[7][1]), 'original')},
                                      self.session.listed)['slots'])

    def test_a_stale_or_missing_list_shows_no_banner(self):
        self.session = None
        view = self.job().view()
        self.assertEqual((view['state'], view['count'], view['known']), ('idle', 0, False))

    def test_detection_sends_nothing_to_the_floor_and_is_quick(self):
        many = {n: payload(seed=1000 + n) for n in range(1, 128)}
        self.slots = {n: (f'IR {n}', data) for n, data in many.items()}
        self.read_back = {n: content(data) for n, data in many.items()}
        self.wavs = {content(data): wav(data) for data in many.values()}
        self.feed()
        job = self.job()
        job.view()                                            # (the first one reads the export bytes once)
        began = time.perf_counter()
        view = job.view()
        seconds = time.perf_counter() - began
        self.assertEqual(view['count'], 127)
        self.assertEqual(self.floor.log, [])
        self.assertEqual(self.exports.calls, [])
        self.assertLess(seconds, 0.5)

    def test_not_a_lite_store_floor_no_view(self):
        from test_lite_store_client import FULL_ONLY
        self.assertIsNone(ui.LiteMigration(self.library, self.live, FULL_ONLY, background=False).view())


class NoAutoRunTests(UiBase):
    def test_nothing_runs_by_itself(self):
        job = self.job()
        job.view()
        self.assertFalse(WRITES & set(self.floor.all_ops()))
        self.assertFalse((self.folder / 'Migration').exists())

    def test_not_now_hides_the_banner_for_this_launch(self):
        job = self.job()
        job.act('notNow')
        view = job.view()
        self.assertTrue(view['dismissed'])
        self.assertEqual(view['count'], 4)                    # (still counted: the page shows no banner)
        self.assertEqual(self.changes, 1)

    def test_move_without_a_review_does_nothing(self):
        job = self.job()
        job.act('move')
        self.assertEqual(job.view()['state'], 'idle')
        self.assertFalse(WRITES & set(self.floor.all_ops()))

    def test_review_writes_nothing(self):
        job = self.job()
        job.act('review')
        self.assertEqual(job.view()['state'], 'review')
        self.assertFalse(WRITES & set(self.floor.all_ops()))
        self.assertFalse((self.folder / 'Migration').exists())

    def test_unknown_commands_are_refused(self):
        self.assertIsNone(ui.checked({'do': 'liteMigration', 'value': 'moveFulls'}))
        self.assertIsNone(ui.checked({'do': 'liteMigration', 'value': None}))
        self.assertEqual(ui.checked({'do': 'liteMigration', 'value': 'review'}), 'review')
        for word in ('notNow', 'move', 'close', 'check'):
            self.assertEqual(ui.checked({'do': 'liteMigration', 'value': word}), word)


class ReviewTests(UiBase):
    def test_the_plan_rows(self):
        job = self.job()
        job.act('review')
        view = job.view()
        rows = self.rows(view)
        self.assertEqual({slot: row['action'] for slot, row in rows.items()},
                         {3: 'send', 4: 'send', 5: 'send', 7: 'done', 9: 'blocked', 12: 'blocked'})
        self.assertEqual((rows[3]['to'], rows[7]['to'], rows[9]['to']), (3, 7, None))
        self.assertEqual((rows[4]['kind'], rows[5]['kind']), ('Lite 16', 'Pedal'))
        self.assertIn('Full nine', rows[9]['why'])
        self.assertIn('floor_lite_migration.py', rows[9]['why'])
        self.assertEqual(view['sends'], 3)
        self.assertEqual(view['folder'], str(self.folder / 'Migration'))
        self.assertEqual(rows[3]['name'], 'Plexi')

    def test_a_slot_not_read_back_is_listed_to_check_not_planned(self):
        self.remembered = [4]
        self.feed()
        job = self.job()
        job.act('review')
        view = job.view()
        self.assertNotIn(4, self.rows(view))
        self.assertEqual([u['slot'] for u in view['unread']], [4])
        self.assertIn('Check Floor slots', view['unread'][0]['why'])
        job.act('check')
        self.assertEqual(self.checked, [True])

    def test_bytes_from_an_earlier_copy_or_the_library_are_checked_against_the_slot(self):
        self.wavs.clear()
        folder = self.folder / 'Migration'
        folder.mkdir()
        (folder / f'{content(self.slots[3][1])}.ir').write_bytes(self.slots[3][1])          # the engine's own copy
        (folder / f'{content(self.slots[4][1])}.ir').write_bytes(self.slots[5][1])          # not that slot's bytes
        job = self.job()
        job.act('review')
        view = job.view()
        self.assertEqual(self.rows(view)[3]['action'], 'send')
        self.assertIn(4, [u['slot'] for u in view['unread']])

    def test_review_reads_the_list_when_none_is_known(self):
        self.session = None
        job = self.job()
        job.act('review')
        view = job.view()
        self.assertEqual(view['state'], 'review')
        self.assertEqual(self.rows(view)[7]['action'], 'done')
        self.assertEqual(set(self.floor.all_ops()) - {'LIST', 'INFO'}, set())


class MoveTests(UiBase):
    def test_move_sends_verifies_and_points_to_the_clear(self):
        job = self.job()
        job.act('review')
        job.act('move')
        view = job.view()
        self.assertEqual(view['state'], 'done')
        files = self.floor.files
        for slot in (3, 4, 5):
            self.assertEqual(files[slot]['data'], self.slots[slot][1])
        self.assertEqual(files[9]['cid'], bytes([0xF9]) * 16)            # the Full: not touched
        self.assertNotIn('DELETE', self.floor.all_ops())
        rows = self.rows(view)
        self.assertEqual({s: rows[s]['result'] for s in (3, 4, 5, 7)}, dict.fromkeys((3, 4, 5, 7), 'verified'))
        self.assertEqual(view['clear'], [3, 4, 5, 7])
        self.assertTrue(any('Floor slots' in line for line in view['lines']))
        self.assertTrue((self.folder / 'Migration' / mig.MAPPING).is_file())
        # the store's LIST after the run is the Floor view's (the Clear's oldInStore is made from it)
        listed, source = self.live.listing()
        self.assertEqual(source, 'live')
        self.assertTrue({3, 4, 5} <= {e.idx for e in listed})
        self.assertEqual(job.view()['pending'], [9])                     # (only the blocked one is left)
        self.assertEqual(view['progress'], {'done': 3, 'of': 3})

    def test_a_full_store_stops_the_rest_and_a_second_run_takes_up_the_rest(self):
        self.floor.fail.update({('BEGIN', 2): -61, ('BEGIN', 3): -61})     # (and its one retry)
        job = self.job()
        job.act('review')
        job.act('move')
        rows = self.rows(job.view())
        self.assertEqual(rows[3]['result'], 'verified')
        self.assertTrue(rows[4]['result'].startswith('failed'))
        self.assertTrue(rows[5]['result'].startswith('not sent'))
        self.assertNotIn(5, self.floor.files)
        self.assertIn('not sent', job.view()['summary'])
        # resumed: Review again, the first is already there, the rest goes
        job.act('close')
        job.act('review')
        rows = self.rows(job.view())
        self.assertEqual((rows[3]['action'], rows[4]['action'], rows[5]['action']), ('done', 'send', 'send'))
        job.act('move')
        rows = self.rows(job.view())
        self.assertEqual({s: rows[s]['result'] for s in (3, 4, 5)}, dict.fromkeys((3, 4, 5), 'verified'))

    def test_a_locked_store_stops_the_rest(self):
        for n in range(1, 40):
            self.floor.fail[('COMMIT', n)] = -68
        job = self.job()
        job.act('review')
        job.act('move')
        rows = self.rows(job.view())
        self.assertTrue(rows[3]['result'].startswith('failed'))
        self.assertTrue(rows[4]['result'].startswith('not sent') and rows[5]['result'].startswith('not sent'))

    def test_hx_edit_not_ready_sends_nothing_and_says_why(self):
        self.exports.ready, self.exports.why = False, 'not-connected'
        job = self.job()
        job.act('review')
        job.act('move')
        view = job.view()
        self.assertEqual(view['state'], 'review')
        self.assertIn('not connected', view['error'])
        self.assertFalse(WRITES & set(self.floor.all_ops()))

    def test_the_move_never_moves_a_full_even_if_the_store_changed_since_the_review(self):
        job = self.job()
        job.act('review')
        self.floor.put(3, bytes([0xF3]) * 16, kind=1, data=full_raw(3), name='Full three')   # (came since)
        job.act('move')
        rows = self.rows(job.view())
        self.assertEqual(rows[3]['action'], 'blocked')
        self.assertEqual(self.floor.files[3]['cid'], bytes([0xF3]) * 16)
        self.assertNotIn('DELETE', self.floor.all_ops())


class PayloadCacheTests(unittest.TestCase):
    def test_the_inventory_service_keeps_each_read_back_capture(self):
        from floor_inventory import FLOOR, FloorInventoryService
        with tempfile.TemporaryDirectory() as folder:
            service = FloorInventoryService(folder, clock=lambda: 0)
            data = payload(seed=42)
            prepared = service.prepare(dict(token='t', slot=5, device=FLOOR, revision=1))
            event = dict(type='irExportObservation', request='r', sequence=1, slot=5, device=FLOOR, revision=1,
                         path=prepared['path'], stage='submitted')
            service.receive(event)
            Path(prepared['path']).write_bytes(wav(data))
            result = service.receive({**event, 'stage': 'completed', 'result': 0, 'details': [0]})
            self.assertEqual(result['status'], 'matched')
            kept = service.payload_wavs()
            self.assertEqual(list(kept), [content(data)])
            self.assertEqual(ui.payload_of(kept[content(data)], content(data)), data)
            self.assertIsNone(ui.payload_of(kept[content(data)], 'f' * 64))
            service.close()



class WiringTests(UiBase):
    """The Workbench's library message carries the migration's view, and the launcher routes the page's commands to it
    (and to nothing else): only Review / Not now / Move / Close / Check."""

    def test_library_view_carries_the_migration(self):
        import workbench
        from test_lite_store_ui import VARIANTS
        store = ('ready', '', True, (LITE, self.session.listed, 'start', None), VARIANTS)
        migration = self.job().view()
        view = workbench.library_view(self.library, None, store, migration=migration)
        self.assertEqual(view['liteMigration']['count'], 4)
        self.assertNotIn('liteMigration', workbench.library_view(self.library, None, store))

    def test_the_launcher_routes_the_commands_and_builds_it_on_a_lite_store_floor_only(self):
        launcher = (Path(__file__).resolve().parents[1] / 'src' / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("value.get('do') == 'liteMigration'", launcher)
        self.assertIn('lite_migration.act(command)', launcher)
        self.assertIn('LiteMigration(library, live_store, FLOOR_SEEN', launcher)
        block = launcher[launcher.index('from lite_migration_ui import LiteMigration') - 400:launcher.index('LiteMigration(')]
        self.assertIn('if floor_firmware.lite_store(FLOOR_SEEN) and library is not None:', block)
        self.assertIn('payloads=host.service.payload_wavs', launcher)
        # every library message the Workbench gets carries it
        self.assertEqual(launcher.count('library_view(library, library_trouble(), library_store(live_store))'), 0)
        self.assertEqual(launcher.count('migration=migration_view()'), 5)   # (and Focus Mode's store, at each start)



# --- the page (workbench.html, workbench_layout.js), in node against a stand-in DOM -----------------------------------

import json  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402

NODE = shutil.which('node')
SRC = Path(__file__).resolve().parents[1] / 'src'

PAGE_DOM = r"""
const made = [], asked = [], nodes = {}, body = [];
function el(tag, cls, text) {
  const node = {tag, cls: cls || '', text: text === undefined ? '' : String(text), children: [], style: {}, dataset: {},
    hidden: false, disabled: false, title: '', onclick: null, parent: null,
    append(...items) { for (const i of items) { if (i && typeof i === 'object') i.parent = this; this.children.push(i); } },
    remove() { const at = body.indexOf(this); if (at >= 0) body.splice(at, 1); this.removed = true; },
    replaceWith(other) { const at = body.indexOf(this); if (at >= 0) body.splice(at, 1, other); this.removed = true; },
    querySelector(what) { if (what === 'span') { if (!this.span) { this.span = el('span'); } return this.span; } return null; },
    focus() {}};
  made.push(node);
  return node;
}
const $ = id => nodes[id] || (nodes[id] = Object.assign(el('div'), {id}));
const document = {body: {append(node) { body.push(node); }}};
function addEventListener() {} function removeEventListener() {}
const ask = (name, value) => asked.push([name, value]);
function texts(node) { return [node.text, ...node.children.filter(c => c && typeof c === 'object').flatMap(texts)].filter(Boolean); }
function buttons(node) { return [...(node.tag === 'button' ? [node] : []), ...node.children.filter(c => c && typeof c === 'object').flatMap(buttons)]; }
"""


@unittest.skipUnless(NODE, 'node is not installed')
class PageTests(UiBase):
    def piece(self):
        page = (SRC / 'workbench.html').read_text(encoding='utf-8')
        start = page.index('// ---- the Lite migration')
        return page[start:page.index('// ---- end of the Lite migration', start)]

    def run_page(self, migration, script):
        layout = (SRC / 'workbench_layout.js').read_text(encoding='utf-8')
        source = (layout + '\n' + PAGE_DOM + f'let lib = {json.dumps({"liteMigration": migration})};\n' + self.piece()
                  + f'\nprocess.stdout.write(JSON.stringify((() => {{ {script} }})()));')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'piece.cjs')
            path.write_text(source, encoding='utf-8')
            run = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=30)
        if run.returncode:
            raise AssertionError(run.stderr)
        return json.loads(run.stdout)

    DRAW = ('drawLiteMigration(); const box = body[body.length - 1]; '
            'return {banner: $("litemig").hidden ? null : $("litemig").span.textContent, modal: body.length ? texts(box) : null, '
            'buttons: body.length ? buttons(box).map(b => [b.text, b.disabled]) : [], '
            'bannerButtons: buttons($("litemig")).map(b => b.text), asked};')

    def test_the_banner_and_its_two_answers(self):
        view = self.job().view()
        found = self.run_page(view, self.DRAW)
        self.assertEqual(found['banner'], '4 Lite captures are still in IR slots – Move them into the store?')
        self.assertEqual(found['bannerButtons'], ['Review', 'Not now'])
        self.assertIsNone(found['modal'])
        clicked = self.run_page(view, 'drawLiteMigration(); const [review, later] = buttons($("litemig")); '
                                      'review.onclick(); later.onclick(); return asked;')
        self.assertEqual(clicked, [['library', {'do': 'liteMigration', 'value': 'review'}],
                                   ['library', {'do': 'liteMigration', 'value': 'notNow'}]])

    def test_no_banner_after_not_now_with_nothing_to_move_or_while_the_review_is_open(self):
        job = self.job()
        job.act('notNow')
        self.assertIsNone(self.run_page(job.view(), self.DRAW)['banner'])
        self.assertIsNone(self.run_page({**self.job().view(), 'count': 0, 'pending': []}, self.DRAW)['banner'])
        job = self.job()
        job.act('review')
        self.assertIsNone(self.run_page(job.view(), self.DRAW)['banner'])
        self.assertIsNone(self.run_page(None, self.DRAW)['banner'])
        one = self.run_page({**self.job().view(), 'count': 1, 'pending': [3]}, self.DRAW)['banner']
        self.assertEqual(one, '1 Lite capture is still in an IR slot – Move it into the store?')

    def test_the_review_shows_the_plan_the_blocked_full_and_where_the_copies_go(self):
        job = self.job()
        job.act('review')
        found = self.run_page(job.view(), self.DRAW)
        text = '\n'.join(found['modal'])
        self.assertIn('IR 3', text)
        self.assertIn('Model 3', text)
        self.assertIn('already there', text)
        self.assertIn('Full nine', text)
        self.assertIn('floor_lite_migration.py', text)
        self.assertIn(str(self.folder / 'Migration'), text)
        self.assertIn('3 to move, 1 already in the store, 2 blocked', text)
        self.assertIn(['Move 3 captures into the store', False], found['buttons'])
        self.assertIn(['Close', False], found['buttons'])
        clicked = self.run_page(job.view(), 'drawLiteMigration(); const box = body[body.length - 1]; '
                                            'buttons(box).find(b => b.text.startsWith("Move")).onclick(); return asked;')
        self.assertEqual(clicked, [['library', {'do': 'liteMigration', 'value': 'move'}]])

    def test_the_review_offers_check_floor_slots_for_a_slot_not_read_back(self):
        self.remembered = [4]
        self.feed()
        job = self.job()
        job.act('review')
        found = self.run_page(job.view(), self.DRAW)
        self.assertIn(['Check Floor slots', False], found['buttons'])
        self.assertIn('IR 4', '\n'.join(found['modal']))

    def test_moving_then_the_result_and_the_pointer_to_clear(self):
        job = self.job()
        job.act('review')
        moving = {**job.view(), 'state': 'moving', 'progress': {'done': 1, 'of': 3}}
        found = self.run_page(moving, self.DRAW)
        self.assertIn('Moving 2 of 3…', '\n'.join(found['modal']))
        self.assertEqual(found['buttons'], [['Stop after this capture', False]])
        job.act('move')
        found = self.run_page(job.view(), self.DRAW)
        text = '\n'.join(found['modal'])
        self.assertIn('in the store, checked', text)
        self.assertIn('3 moved and verified', text)
        self.assertIn('Floor slots', text)
        self.assertEqual(found['buttons'], [['Close', False]])

    def test_the_page_draws_it_with_every_library_message(self):
        page = (SRC / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn('drawLibrary(); drawDrawer(); drawLiteMigration(); drawTray(); heldOver(); return; }', page)
        self.assertIn('<div class="fwnote litemig" id="litemig" role="status" hidden>', page)


if __name__ == '__main__':
    unittest.main()
