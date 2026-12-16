"""The Lite migration's Review window: Check Floor slots keeps it open, says the slots are being read with the slot
checker's progress, and makes the Review again by itself when the check ends (a check that fails or cannot start plans
nothing from the slots). The window is large, its rows scroll, and each row's status is short, its reason on a line of its
own. A fake Floor; temporary folders; the page piece in node with a stand-in DOM."""
import json
import subprocess
import tempfile
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import lite_migration_ui as ui_words  # noqa: E402
import test_lite_migration_ui as base  # noqa: E402
from test_lite_migration_ui import UiBase, NODE  # noqa: E402

SRC = Path(__file__).resolve().parents[1] / 'src'


class CheckFromTheReviewTests(UiBase):
    def reviewed_with_a_slot_from_memory(self, **kw):
        self.remembered = [4]
        self.feed()
        job = self.job(slot_total=lambda: 126, **kw)
        job.act('review')
        self.assertEqual([u['slot'] for u in job.view()['unread']], [4])
        return job

    def test_the_window_stays_and_says_the_slots_are_being_read(self):
        job = self.reviewed_with_a_slot_from_memory()
        job.act('check')
        view = job.view()
        self.assertEqual(self.checked, [True])
        self.assertEqual(view['state'], 'checking')
        self.assertEqual(view['checking'], {'checked': 0, 'of': 126, 'paused': False})
        self.assertEqual(view['rows'], [])                     # (the old plan is not offered while the slots are read)

    def test_the_checkers_progress_is_shown(self):
        job = self.reviewed_with_a_slot_from_memory()
        job.act('check')
        job.slot_status({'type': 'automaticSlotStatus', 'state': 'verifying', 'checked': 7, 'pending': 8})
        self.assertEqual(job.view()['checking'], {'checked': 7, 'of': 126, 'paused': False})
        job.slot_status({'type': 'automaticSlotStatus', 'state': 'verification-paused', 'checked': 7})
        self.assertTrue(job.view()['checking']['paused'])
        job.slot_status({'type': 'automaticSlotStatus', 'state': 'verifying', 'checked': 130})
        self.assertEqual(job.view()['checking']['of'], 130)  # (never "130 of 126")

    def test_the_review_is_made_again_when_the_check_ends(self):
        job = self.reviewed_with_a_slot_from_memory()
        job.act('check')
        self.remembered = []                                   # (the check read slot 4 back)
        self.feed()
        job.slot_status({'type': 'automaticSlotStatus', 'state': 'complete', 'checked': 6})
        view = job.view()
        self.assertEqual(view['state'], 'review')
        self.assertEqual(view['unread'], [])
        self.assertIn(4, self.rows(view))
        self.assertIsNone(view['checking'])

    def test_a_partial_check_also_makes_the_review_again(self):
        job = self.reviewed_with_a_slot_from_memory()
        job.act('check')
        job.slot_status({'type': 'automaticSlotStatus', 'state': 'complete-partial', 'checked': 5})
        view = job.view()
        self.assertEqual(view['state'], 'review')
        self.assertEqual([u['slot'] for u in view['unread']], [4])

    def test_a_check_that_fails_plans_nothing(self):
        for state in ('disconnected', 'discovery-timeout', 'verification-stopped', 'native-discovery-fault',
                      'check-all-unavailable'):
            with self.subTest(state=state):
                self.checked.clear()
                job = self.reviewed_with_a_slot_from_memory()
                job.act('check')
                job.slot_status({'type': 'automaticSlotStatus', 'state': state, 'checked': 3})
                view = job.view()
                self.assertEqual(view['state'], 'review')
                self.assertEqual((view['rows'], view['sends']), ([], 0))
                self.assertIn('could not be read', view['error'])
                self.assertIsNone(view['checking'])
                self.assertEqual([u['slot'] for u in view['unread']], [4])     # (so Check Floor slots is offered again)

    def test_a_check_reset_by_hx_edit_ends_the_wait(self):
        # (HX Edit's slot checker drops an asked check when the slots are invalidated as a whole, the Floor reconnects,
        # or the slot list changes: it says verification-needed and reads no further)
        job = self.reviewed_with_a_slot_from_memory()
        job.act('check')
        for state, checked in (('verification-requested', 0), ('verifying', 2), ('verification-needed', 0)):
            job.slot_status({'type': 'automaticSlotStatus', 'state': state, 'checked': checked})
        view = job.view()
        self.assertEqual((view['state'], view['rows'], view['checking']), ('review', [], None))
        self.assertIn('reset by HX Edit', view['error'])
        self.assertEqual([u['slot'] for u in view['unread']], [4])
        job.act('check')
        self.assertEqual((self.checked, job.view()['state']), ([True, True], 'checking'))

    def test_verification_needed_before_the_check_starts_is_not_its_end(self):
        job = self.reviewed_with_a_slot_from_memory()
        job.act('check')
        job.slot_status({'type': 'automaticSlotStatus', 'state': 'verification-needed', 'checked': 0})
        self.assertEqual(job.view()['state'], 'checking')

    def test_a_slot_read_cancelled_by_another_action_keeps_the_wait(self):
        job = self.reviewed_with_a_slot_from_memory()
        job.act('check')
        job.slot_status({'type': 'automaticSlotStatus', 'state': 'verifying', 'checked': 2})
        job.slot_status({'type': 'automaticSlotStatus', 'state': 'preparation-cancelled', 'checked': 2})
        view = job.view()
        self.assertEqual((view['state'], view['error']), ('checking', None))
        self.assertTrue(view['checking']['paused'])
        job.slot_status({'type': 'automaticSlotStatus', 'state': 'complete', 'checked': 6})
        self.assertEqual(job.view()['state'], 'review')

    def test_a_check_that_cannot_start_plans_nothing(self):
        job = self.reviewed_with_a_slot_from_memory(check_slots=lambda: False)
        job.act('check')
        view = job.view()
        self.assertEqual((view['state'], view['rows']), ('review', []))
        self.assertIn('could not be read', view['error'])

    def test_close_while_checking_stops_waiting(self):
        job = self.reviewed_with_a_slot_from_memory()
        job.act('check')
        job.act('close')
        self.assertEqual(job.view()['state'], 'idle')
        job.slot_status({'type': 'automaticSlotStatus', 'state': 'complete', 'checked': 6})
        self.assertEqual(job.view()['state'], 'idle')         # (no Review opens by itself after a Close)

    def test_the_checkers_status_is_ignored_unless_the_review_asked_for_the_check(self):
        job = self.job()
        for state in ('verifying', 'complete', 'disconnected'):
            job.slot_status({'type': 'automaticSlotStatus', 'state': state, 'checked': 1})
        self.assertEqual((job.view()['state'], job.view()['error']), ('idle', None))

    def test_no_second_check_or_review_while_checking(self):
        job = self.reviewed_with_a_slot_from_memory()
        job.act('check')
        job.act('check')
        job.act('review')
        self.assertEqual((self.checked, job.view()['state']), ([True], 'checking'))


@unittest.skipUnless(NODE, 'node is not installed')
class CheckingPageTests(UiBase):
    piece, run_page, DRAW = base.PageTests.piece, base.PageTests.run_page, base.PageTests.DRAW

    def checking(self, **checking):
        return {**self.job().view(), 'state': 'checking', 'rows': [], 'unread': [],
                'checking': {'checked': 7, 'of': 126, 'paused': False, **checking}}

    def test_the_wait_and_the_progress(self):
        found = self.run_page(self.checking(), self.DRAW)
        text = '\n'.join(found['modal'])
        self.assertIn('Reading the Floor’s IR slots – please wait', text)
        self.assertIn('Checked 7 of 126', text)
        self.assertEqual(found['buttons'], [['Close', False]])
        self.assertIsNone(found['banner'])
        clicked = self.run_page(self.checking(), 'drawLiteMigration(); const box = body[body.length - 1]; '
                                                 'buttons(box)[0].onclick(); return asked;')
        self.assertEqual(clicked, [['library', {'do': 'liteMigration', 'value': 'close'}]])

    def test_a_paused_check_says_so_and_no_total_is_not_guessed(self):
        text = '\n'.join(self.run_page(self.checking(paused=True), self.DRAW)['modal'])
        self.assertIn('paused', text)
        text = '\n'.join(self.run_page(self.checking(of=None), self.DRAW)['modal'])
        self.assertIn('Checked 7', text)
        self.assertNotIn(' of ', text.split('Checked 7')[1].split('\n')[0])


@unittest.skipUnless(NODE, 'node is not installed')
class RowTests(unittest.TestCase):
    """Each row's status stays short ("Model N", "already there", "blocked: <short reason>"); the whole reason goes on a
    line of its own below it (and on the status's hover), not on the status line."""

    def rows(self, rows):
        layout = (SRC / 'workbench_layout.js').read_text(encoding='utf-8')
        script = layout + f'\nprocess.stdout.write(JSON.stringify({json.dumps(rows)}.map(workbenchLiteRow)));'
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'rows.cjs')
            path.write_text(script, encoding='utf-8')
            run = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=30)
        if run.returncode:
            raise AssertionError(run.stderr)
        return json.loads(run.stdout)

    def test_the_short_statuses(self):
        full = ('Model 9 holds the Full capture "A very long Full capture name": HX Edit Unbound does not move a Full. '
                'Move it with the command-line tool floor_lite_migration.py (HX Edit closed; --dry-run first), which can')
        found = self.rows([
            {'slot': 3, 'to': 3, 'action': 'send', 'why': '', 'result': ''},
            {'slot': 7, 'to': 7, 'action': 'done', 'why': 'already in the store at its number', 'result': ''},
            {'slot': 9, 'to': None, 'action': 'blocked', 'why': full, 'result': ''},
            {'slot': 10, 'to': None, 'action': 'blocked', 'why': 'Model 10 holds another capture (Full)', 'result': ''},
            {'slot': 11, 'to': None, 'action': 'blocked',
             'why': 'same capture as IR 3: set presets that use Model 11 to Model 3', 'result': ''},
            {'slot': 12, 'to': None, 'action': 'blocked', 'why': 'no free number to move the Full at Model 12 to (store full)',
             'result': ''},
            {'slot': 13, 'to': 13, 'action': 'send', 'why': '', 'result': 'verified'},
            {'slot': 14, 'to': 14, 'action': 'send', 'why': '', 'result': 'failed: the store is locked'},
            {'slot': 15, 'to': 15, 'action': 'send', 'why': '', 'result': 'not sent: stopped (Stop). Review again'},
            {'slot': 127, 'to': None, 'action': 'blocked',
             'why': 'already in the store at Model 2: set presets that use Model 127 to Model 2', 'result': ''},
        ])
        self.assertEqual([(r['where'], r['status']) for r in found], [
            ('IR 3', 'Model 3'), ('IR 7', 'already there'), ('IR 9', 'blocked: a Full is at Model 9'),
            ('IR 10', 'blocked: Model 10 is taken'), ('IR 11', 'blocked: same capture as IR 3'),
            ('IR 12', 'blocked: the store is full'), ('IR 13', 'in the store, checked'), ('IR 14', 'failed'),
            ('IR 15', 'not sent'), ('IR 127', 'blocked: already at Model 2')])
        self.assertEqual(found[2]['detail'], full)
        self.assertEqual((found[0]['detail'], found[1]['detail']), ('', ''))
        self.assertEqual(found[7]['detail'], 'the store is locked')
        self.assertEqual(found[8]['detail'], 'stopped (Stop). Review again')
        self.assertEqual([r['tone'] for r in found], ['', 'ok', 'bad', 'bad', 'bad', 'bad', 'ok', 'bad', 'warn', 'bad'])
        self.assertEqual(found[4]['detail'], 'same capture as IR 3: set presets that use Model 11 to Model 3')
        self.assertTrue(all(len(r['status']) <= 40 for r in found))

    def test_an_unknown_reason_is_cut_short(self):
        found = self.rows([{'slot': 4, 'action': 'blocked', 'why': 'a reason nobody has words for yet, which goes on and '
                                                                      'on for a good while: and then some more'}])[0]
        self.assertTrue(found['status'].startswith('blocked: a reason nobody'))
        self.assertLessEqual(len(found['status']), 60)
        self.assertIn('and then some more', found['detail'])


@unittest.skipUnless(NODE, 'node is not installed')
class LargeWindowTests(UiBase):
    piece, run_page, DRAW = base.PageTests.piece, base.PageTests.run_page, base.PageTests.DRAW

    def test_a_row_has_its_status_and_its_reason_below(self):
        job = self.job()
        job.act('review')
        found = self.run_page(job.view(), 'drawLiteMigration(); const box = body[body.length - 1]; '
                              'const find = n => n.tag === "ul" ? n : n.children.filter(c => c && typeof c === "object").map(find).find(Boolean); '
                              'const list = find(box); '
                              'return list.children.map(li => li.children.map(c => [c.tag, c.cls, c.text, c.title]));')
        by_slot = {row[1][2]: row for row in found}
        self.assertEqual(by_slot['IR 3'][3][:3], ['em', 'lmstat', 'Model 3'])
        blocked = by_slot['IR 9']
        self.assertTrue(blocked[3][2].startswith('blocked: '))
        self.assertEqual(blocked[4][:2], ['small', 'lmwhy'])
        self.assertIn('floor_lite_migration.py', blocked[4][2])
        self.assertEqual(blocked[3][3], blocked[4][2])          # (the reason on hover too)

    def test_the_window_is_large_and_its_rows_scroll(self):
        page = (SRC / 'workbench.html').read_text(encoding='utf-8')
        css = page[page.index('.modal .ask3.litemigbox {'):page.index('.modal .ask3.litemigbox .litemigsum')]
        self.assertIn('width: min(1100px, calc(100% - 40px))', css)
        self.assertIn('max-height: calc(100vh - 40px)', css)
        self.assertIn('overflow-y: auto', css)
        self.assertIn('text-overflow: ellipsis', css)
        self.assertIn('position: sticky', css)                 # (the buttons stay in view on a short window)

    def test_an_unread_slot_says_so_in_its_name_cell_and_offers_the_check(self):
        self.remembered = [4]
        self.feed()
        job = self.job()
        job.act('review')
        found = self.run_page(job.view(), 'drawLiteMigration(); const box = body[body.length - 1]; '
                              'const find = n => n.tag === "ul" ? n : n.children.filter(c => c && typeof c === "object").map(find).find(Boolean); '
                              'return find(box).children.map(li => li.children.map(c => c.text));')
        self.assertIn(['', 'IR 4', '(not read)', 'not read yet', ui_words.NOT_READ], found)

    def test_a_failed_check_offers_check_floor_slots_again(self):
        self.remembered = [4]
        self.feed()
        job = self.job()
        job.act('review')
        job.act('check')
        job.slot_status({'state': 'disconnected', 'checked': 0})
        found = self.run_page(job.view(), self.DRAW)
        self.assertIn(['Check Floor slots', False], found['buttons'])


class WiringTests(unittest.TestCase):
    def test_the_launcher_passes_the_checkers_status_and_the_slot_total(self):
        source = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('lite_migration.slot_status(', source)
        self.assertIn('slot_total=', source)


if __name__ == '__main__':
    unittest.main()
