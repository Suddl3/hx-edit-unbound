"""The library's "Send capture to Floor" / "Remove capture from Floor": the shared queue function, both
pages (the Workbench's library and the library card's menu), their messages, and the "Model N" row. Synthetic captures
and a fake Floor answer only; no device, no HX Edit."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_capture_store as fcs  # noqa: E402
import floor_firmware  # noqa: E402
from floor_firmware import FloorFirmware  # noqa: E402
import floor_raw_converter  # noqa: E402
import nam_library  # noqa: E402
from nam_library import FLOOR_NOT_A2_FULL, Library, library_row  # noqa: E402
import workbench  # noqa: E402

from test_floor_capture_store import STORE  # noqa: E402
from test_floor_store_queue import add  # noqa: E402

NODE = shutil.which('node')
READY = FloorFirmware(store=STORE, full=True, engine=True, source='floor')


def never_checked(path):
    raise AssertionError('the converter was run')


class QueueActionTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(Path(self.folder.name, 'lib'))
        self.a = add(self.library, 1)

    def store(self):
        return self.library.entries()[self.a].get('floorStore')

    def test_a_send_is_queued_for_the_close_or_the_next_start(self):
        ok, words = fcs.queue_capture_action(self.library, self.a, 'send', READY, check=lambda path: None)
        self.assertEqual((ok, words), (True, 'Waiting: goes to the Floor when HX Edit Unbound closes, or at its next start'))
        self.assertEqual([(q['action'], q['state']) for q in self.library.floor_queue()], [('send', 'pending')])
        row = library_row(self.a, self.library.entries()[self.a])
        self.assertEqual(row['floorStoreText'], words)

    def test_a_waiting_send_can_be_cancelled_on_any_launch_a_stored_capture_cannot(self):
        # (an update / unknown / no-store launch must not trap a queued send; nothing touches the Floor either way)
        for firmware in (FloorFirmware(), FloorFirmware(store=STORE, source='floor'),
                         FloorFirmware(store=STORE, full=True, engine=True, source='remembered')):
            self.assertNotEqual(floor_firmware.store_status(firmware)[0], 'ready')
            self.library.queue_floor_action(self.a, 'send')
            ok, words = fcs.queue_capture_action(self.library, self.a, 'remove', firmware)
            self.assertTrue(ok, words)
            self.assertEqual((self.library.floor_queue(), self.store()), ([], None))
        self.library.record_floor_result(self.a, 'done', state='on-floor', idx=7, crc=1)
        ok, words = fcs.queue_capture_action(self.library, self.a, 'remove', FloorFirmware())
        self.assertFalse(ok)                                          # one on the Floor: only a Floor that said so
        self.assertEqual(self.library.floor_queue(), [])
        self.library.queue_floor_action(self.a, 'remove')
        ok, _ = fcs.queue_capture_action(self.library, self.a, 'remove', FloorFirmware())
        self.assertFalse(ok)                                          # (nor is a queued remove "a waiting send")

    def test_a_stored_capture_reads_model_n_and_can_be_removed(self):
        self.library.record_floor_result(self.a, 'done', state='on-floor', idx=7, crc=1)
        row = library_row(self.a, self.library.entries()[self.a])
        self.assertEqual(row['floorStoreText'], 'Model 7')
        ok, words = fcs.queue_capture_action(self.library, self.a, 'remove', READY)
        self.assertEqual((ok, words[:7]), (True, 'Waiting'))
        self.assertEqual([q['action'] for q in self.library.floor_queue()], ['remove'])
        ok, words = fcs.queue_capture_action(self.library, self.a, 'send', READY, check=lambda path: None)
        self.assertEqual((ok, words), (False, 'Already on the Floor'))

    def test_a_pending_send_is_cancelled_by_a_remove(self):
        fcs.queue_capture_action(self.library, self.a, 'send', READY, check=lambda path: None)
        self.assertTrue(fcs.queue_capture_action(self.library, self.a, 'remove', READY)[0])
        self.assertEqual((self.library.floor_queue(), self.store()), ([], None))

    def test_a_remove_of_what_is_not_there_says_so(self):
        self.assertEqual(fcs.queue_capture_action(self.library, self.a, 'remove', READY), (False, 'Not on the Floor'))

    def test_nothing_is_queued_unless_the_floor_said_it_can(self):
        # offered even when the Full is hidden on the Floor (the 0x4f table is fixed at build time: it still lists 383)
        cases = {'a Floor with no store': FloorFirmware(source='floor', full=True, engine=True),
                 'a store without the Full': FloorFirmware(store=STORE, source='floor'),
                 'an old store': FloorFirmware(source='floor', store_update='floor', full=True, engine=True),
                 'a newer store': FloorFirmware(source='floor', store_update='editor', full=True, engine=True),
                 'no answer (a remembered profile)': FloorFirmware(store=STORE, full=True, engine=True, source='remembered'),
                 'no profile': None}
        for what, firmware in cases.items():
            for action in ('send', 'remove'):
                with self.subTest(what=what, action=action):
                    ok, words = fcs.queue_capture_action(self.library, self.a, action, firmware, check=never_checked)
                    self.assertEqual((ok, words), (False, floor_firmware.store_status(firmware)[1]))
                    self.assertTrue(words)
                    self.assertEqual((self.library.floor_queue(), self.store()), ([], None))

    def test_an_old_store_asks_for_the_floor_firmware_update(self):
        firmware = FloorFirmware(source='floor', store_update='floor', full=True, engine=True)
        self.assertIn('Update your Floor firmware', fcs.queue_capture_action(self.library, self.a, 'send', firmware)[1])
        firmware = FloorFirmware(source='floor', store_update='editor', full=True, engine=True)
        self.assertIn('Update HX Edit Unbound', fcs.queue_capture_action(self.library, self.a, 'send', firmware)[1])

    def test_a_file_that_is_not_an_a2_full_capture_is_refused_at_once(self):
        def refuse(path):
            raise floor_raw_converter.NamRawError('3 channels')
        self.assertEqual(fcs.queue_capture_action(self.library, self.a, 'send', READY, check=refuse), (False, FLOOR_NOT_A2_FULL))
        self.assertEqual((self.library.floor_queue(), self.store()), ([], None))

    def test_a_converter_that_is_missing_or_fails_does_not_refuse_the_send(self):
        # (a plain ValueError from the converter's wrapper, a bad id or an undecodable file, is a failure too, not a refusal)
        for error in (floor_raw_converter.ConverterMissing('no tools'), floor_raw_converter.ConverterError('hung'),
                      ValueError('non-hexadecimal number found')):
            with self.subTest(error=type(error).__name__):
                def broken(path):
                    raise error
                ok, words = fcs.queue_capture_action(self.library, self.a, 'send', READY, check=broken)
                self.assertTrue(ok, words)
                self.assertEqual(len(self.library.floor_queue()), 1)
                self.library.queue_floor_action(self.a, 'remove')                   # (back to nothing queued)

    def test_the_default_check_is_the_converter_itself(self):
        seen = []
        with patch.object(fcs, '_default_convert', lambda path, timeout: seen.append((Path(path).name, timeout))):
            self.assertTrue(fcs.queue_capture_action(self.library, self.a, 'send', READY)[0])
        self.assertEqual(seen, [(self.a + '.nam', 25.0)])

    def test_unknown_things_answer_in_words_and_never_raise(self):
        self.assertEqual(fcs.queue_capture_action(self.library, self.a, 'play', READY), (False, 'Unknown action'))
        ok, words = fcs.queue_capture_action(self.library, 'f' * 64, 'send', READY, check=lambda path: None)
        self.assertFalse(ok)
        self.assertTrue(words)

    def test_the_background_queue_says_how_it_came_out_and_survives_a_bad_notice(self):
        said = []
        with patch.object(fcs, '_default_convert', lambda path, timeout: None):
            fcs.queue_in_background(self.library, self.a, 'send', READY, said.append).join(30)
        self.assertEqual(len(said), 1)
        self.assertTrue(said[0].startswith('Waiting'))
        self.assertEqual(len(self.library.floor_queue()), 1)

        def bad(words):
            raise RuntimeError('the page is gone')
        fcs.queue_in_background(self.library, self.a, 'remove', READY, bad).join(30)      # nothing escapes the thread


class WorkbenchLibraryTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(Path(self.folder.name, 'lib'))
        self.a = add(self.library, 1)

    def test_the_view_carries_what_the_floor_allows(self):
        view = workbench.library_view(self.library, None, floor_firmware.store_status(READY))
        self.assertEqual(view['floorStore'], {'state': 'ready', 'words': '', 'shown': False})     # (shown: the launcher's word)
        view = workbench.library_view(self.library, None, floor_firmware.store_status(READY), shown=True)
        self.assertEqual(view['floorStore'], {'state': 'ready', 'words': '', 'shown': True})
        stale = workbench.library_view(self.library, None, floor_firmware.store_status(
            FloorFirmware(source='floor', store_update='floor', full=True, engine=True)))
        self.assertEqual(stale['floorStore']['state'], 'update-floor')
        self.assertIn('Update your Floor firmware', stale['floorStore']['words'])
        self.assertEqual(workbench.library_view(self.library)['floorStore']['state'], 'unknown')
        self.assertEqual(workbench.library_view(self.library)['floorStore']['shown'], False)
        self.assertEqual(workbench.library_view(self.library, shown=True)['floorStore'], {'state': 'unknown', 'words': '', 'shown': True})

    def test_the_view_rows_say_model_n(self):
        self.library.record_floor_result(self.a, 'done', state='on-floor', idx=12, crc=1)
        row = workbench.library_view(self.library, shown=True)['rows'][0]
        self.assertEqual((row['floorStore']['state'], row['floorStore']['idx'], row['floorStoreText']),
                         ('on-floor', 12, 'Model 12'))

    def test_the_page_may_ask_for_them_for_a_capture_the_library_has(self):
        entries = self.library.entries()
        for do in ('storeSend', 'storeRemove'):
            self.assertEqual(workbench.checked_library({'do': do, 'id': self.a}, entries), (do, self.a, None))
            self.assertIsNone(workbench.checked_library({'do': do, 'id': 'e' * 64}, entries))
            self.assertIsNone(workbench.checked_library({'do': do, 'id': None}, entries))
        self.assertIsNone(workbench.checked_library({'do': 'storePlay', 'id': self.a}, entries))
        self.assertTrue({'storeSend', 'storeRemove'} <= set(workbench.LIBRARY_EDITS))
        self.assertIn('remove', workbench.LIBRARY_EDITS)                       # (the library's own Delete is another thing)


class LibraryCardTests(unittest.TestCase):
    """The library card's ⋯ menu: the messages storeSend / storeRemove, through TonePreview.browse."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(Path(self.folder.name, 'library'))
        self.a = add(self.library, 1)

    def browse(self, actions, floor):
        from queue import Queue
        from threading import Event
        from tone_preview import TonePreview
        browser = Mock()
        browser.actions = Queue()
        for action in actions:
            browser.actions.put(action)
        browser.next_action = lambda: 'finish' if browser.actions.empty() else browser.actions.get_nowait()
        preview = TonePreview(Mock(), self.folder.name, Path(self.folder.name, 'tools', 'nam2ir.py'), Event(), Mock(),
                              browser_factory=Mock(), library=self.library, floor=floor)
        preview.browse(browser, 1, '')
        for thread in threading.enumerate():
            if thread.name == 'floor-store-queue':
                thread.join(30)
        return browser

    def test_the_status_carries_the_stores_state(self):
        browser = self.browse([], READY)
        self.assertEqual(browser.send.call_args_list[-1].kwargs['floor_store'], {'state': 'ready', 'words': '', 'shown': True})
        browser = self.browse([], None)
        self.assertEqual(browser.send.call_args_list[-1].kwargs['floor_store']['state'], 'unknown')
        self.assertIs(browser.send.call_args_list[-1].kwargs['floor_store']['shown'], False)      # (no Floor answer: no store parts)

    def test_send_then_remove_from_the_card(self):
        with patch.object(fcs, '_default_convert', lambda path, timeout: None):
            browser = self.browse([f'storeSend:{self.a}'], READY)
        self.assertEqual([(q['action'], q['state']) for q in self.library.floor_queue()], [('send', 'pending')])
        self.assertIn('Waiting', browser.send.call_args_list[-1].kwargs['text'])
        self.assertEqual(browser.send.call_args_list[-1].kwargs['libraryView'] is not None, True)
        self.browse([f'storeRemove:{self.a}'], READY)                          # a pending send: taken back
        self.assertEqual(self.library.floor_queue(), [])

    def test_a_floor_that_cannot_says_why_and_nothing_is_queued(self):
        old = FloorFirmware(source='floor', store_update='floor', full=True, engine=True)
        browser = self.browse([f'storeSend:{self.a}'], old)
        self.assertEqual(self.library.floor_queue(), [])
        self.assertIn('Update your Floor firmware', browser.send.call_args_list[-1].kwargs['text'])
        self.assertEqual(browser.send.call_args_list[-1].kwargs['floor_store']['state'], 'update-floor')

    def test_a_capture_the_library_does_not_have_is_ignored(self):
        browser = self.browse([f'storeSend:{"d" * 64}'], READY)
        self.assertEqual(self.library.floor_queue(), [])


class LauncherTests(unittest.TestCase):
    def test_the_library_pages_get_this_launchs_store_state(self):
        from test_startup_problems import launcher_module
        launcher = launcher_module()
        with patch.object(launcher, 'FLOOR_SEEN', READY):
            self.assertEqual(launcher.library_store(), ('ready', ''))
        with patch.object(launcher, 'FLOOR_SEEN', None):
            self.assertEqual(launcher.library_store()[0], 'unknown')
        source = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        # (the view, a library change, and the Floor view's store read through HX Edit)
        self.assertEqual(source.count('library_view(library, library_trouble(), library_store(live_store), shown=store_shown(), migration=migration_view(), amps=amps_view())'), 3)
        self.assertIn('options.update(storeShown=store_shown())', source)
        with patch.object(launcher, 'FLOOR_SEEN', READY):
            self.assertTrue(launcher.store_shown())
        live = Mock(offered=True, list_problem=None)       # (list_problem: a LIST through HX Edit that could not be used)
        live.listing.return_value = (None, None)
        with patch.object(launcher, 'FLOOR_SEEN', READY):
            self.assertEqual(launcher.library_store(live), ('ready', '', True, (READY.store, None, None, None)))
        # the Workbench's message goes on a thread of its own, with this launch's Floor answer: at once through HX Edit
        # when it can (floor_store_live.click), else queued (floor_capture_store.queue_in_background)
        self.assertIn("if do in ('storeSend', 'storeRemove'):", source)
        self.assertIn("floor_store_live.click(live_store, library, identity, 'send' if do == 'storeSend' else 'remove',", source)
        self.assertIn('floor=FLOOR_SEEN if floor_reference else None,', source)       # and the library card's


PAGES = {'workbench.html': ('libStoreActions', 'libAsk'), 'library_card.html': ('renderStoreActions',)}


class PageTests(unittest.TestCase):
    def test_both_pages_offer_the_two_actions_by_their_words(self):
        for name in PAGES:
            page = (ROOT / name).read_text(encoding='utf-8')
            for words in ('Put on Floor as Full (store slot)', 'Remove Full from Floor'):
                self.assertIn(words, page, name)
        card = (ROOT / 'library_card.html').read_text(encoding='utf-8')
        self.assertIn("host?.postMessage('storeSend:' + selected)", card)
        self.assertIn("host?.postMessage('storeRemove:' + selected)", card)
        self.assertIn('data-for="storeSend"', card)
        self.assertIn('data-for="storeRemove"', card)
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("libAsk('storeSend', row)", page)
        self.assertIn("libAsk('storeRemove', row)", page)
        self.assertIn('floorBox.append(storeBox);', page)                     # one "On the Floor" section
        self.assertIn('body.append(h, kv, ...(floorShown ? [floorBox] : []), versBox);', page)

    def test_the_words_stay_distinct_from_the_pictures_and_the_slot_text(self):
        # upstream's "Send to Floor" sends pictures; the library's "On the Floor: slot 11" is the Lite slots' text
        for state in ({'state': 'on-floor', 'idx': 3}, {'queued': 'send'}, {'queued': 'remove'}, {'queued': 'play'},
                      {'state': 'needs-resend'}, {'state': 'damaged'}):
            words = nam_library.floor_store_text(state)
            self.assertFalse(words.startswith('On the Floor'), words)
            self.assertNotIn('Send to Floor', words)
        self.assertEqual(nam_library.floor_store_text({'state': 'on-floor', 'idx': 3}), 'Model 3')
        # (the two ways are named by what they make on the Floor; the old pair "Send capture to Floor" /
        # "Remove capture from Floor" is gone. A Floor without a store keeps the words from before it: "Load on Floor",
        # "Use on Floor", "Put on the Floor" and "Save to PC + Floor", and a Floor with one has the store's)
        for name in (*PAGES, 'tone_card.html', 'tone_side.html', 'tone_view.js'):
            page = (ROOT / name).read_text(encoding='utf-8')
            for old in ('Send capture to Floor', 'Remove capture from Floor', 'Take off Floor'):
                code = '\n'.join(line for line in page.splitlines() if not line.lstrip().startswith('//'))
                self.assertNotIn(old, code, name)
        sources = {name: (ROOT / name).read_text(encoding='utf-8')
                   for name in (*PAGES, 'tone_card.html', 'tone_side.html', 'tone_view.js')}
        for name, old, new in (('library_card.html', 'Load on Floor', 'Put on Floor as Lite (IR slot)'),
                               ('library_card.html', 'Use on Floor', 'Put on Floor as Lite (IR slot) · use slot'),
                               ('workbench.html', 'Put on the Floor', 'Put on Floor as Lite (IR slot)'),
                               ('workbench.html', 'Load on Floor', 'Put on Floor as Lite (IR slot)'),
                               ('tone_card.html', 'Save to PC + Floor', 'Save + Put on Floor as Lite (IR slot)'),
                               ('tone_side.html', 'Load on Floor', 'Put on Floor as Lite (IR slot)'),
                               ('tone_view.js', 'Load on Floor', 'Put on Floor as Lite (IR slot)')):
            self.assertIn(old, sources[name], (name, old))
            self.assertIn(new, sources[name], (name, new))
        self.assertNotIn("'Send capture to Floor", sources['workbench.html'])
        piece = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        piece = piece[piece.index('function libStoreActions(row)'):]
        piece = piece[:piece.index("// A capture's versions (stage 5 part 3)")]
        self.assertNotIn('Send to Floor', piece)           # (the pictures' button keeps its own words)

    def test_the_actions_never_use_the_names_other_things_have(self):
        # 'remove' deletes from the PC, floorSend / floorRemove are the pictures' and the slot versions' own
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        start = page.index('function libStoreActions(row)')
        piece = page[start:page.index('// A capture\'s versions (stage 5 part 3)', start)]
        for taken in ("libAsk('remove'", "'floorSend'", "'floorRemove'", "ask('levels'"):
            self.assertNotIn(taken, piece)


FAKE_DOM = r'''
const made = [];
function el(tag, cls, text) {
  const node = {tag, cls, text, children: [], style: {}, dataset: {}, disabled: false, title: '', onclick: null,
    append(...items) { this.children.push(...items); }};
  made.push(node);
  return node;
}
const asked = [];
const libAsk = (doing, row, value) => asked.push([doing, row.id, value]);
function storeShown() { return !!(lib && lib.floorStore && lib.floorStore.shown === true); }
'''


@unittest.skipUnless(NODE, 'node is not installed')
class PageScriptTests(unittest.TestCase):
    """The pages' own script for the two actions, run in node against a stand-in for the page's elements."""

    def run_node(self, source, expression):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, 'piece.cjs')
            script.write_text(source + f'\nprocess.stdout.write(JSON.stringify({expression}));', encoding='utf-8')
            run = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding='utf-8', timeout=30)
        if run.returncode:
            raise AssertionError(run.stderr)
        return json.loads(run.stdout)

    def workbench_piece(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        start = page.index('function libStoreActions(row)')
        return page[start:page.index('// A capture\'s versions (stage 5 part 3)', start)]

    def workbench(self, store, row):
        source = (FAKE_DOM + f'let lib = {json.dumps({"floorStore": store})};\n' + self.workbench_piece())
        expression = (f'(() => {{ const box = libStoreActions({json.dumps(row)}); '
                      'const buttons = made.filter(n => n.dataset.act); buttons.forEach(b => !b.disabled && b.onclick()); '
                      'return {buttons: buttons.map(b => [b.text, b.dataset.act, b.disabled, b.title]), asked, '
                      'notes: made.filter(n => n.cls === "note2").map(n => n.text)}; })()')
        return self.run_node(source, expression)

    def test_the_workbench_buttons_by_state(self):
        ready = {'state': 'ready', 'words': '', 'shown': True}
        found = self.workbench(ready, {'id': 'x', 'floorStore': None, 'floorStoreText': ''})
        self.assertEqual([(b[0], b[2]) for b in found['buttons']],
                         [('Put on Floor as Full (store slot)', False), ('Remove Full from Floor', True)])
        self.assertEqual(found['asked'], [['storeSend', 'x', None]])
        found = self.workbench(ready, {'id': 'x', 'floorStore': {'state': 'on-floor', 'idx': 5, 'queued': None},
                                       'floorStoreText': 'Model 5'})
        self.assertEqual([(b[0], b[2]) for b in found['buttons']],
                         [('Put on Floor as Full (store slot)', True), ('Remove Full from Floor', False)])
        self.assertEqual((found['asked'], found['notes']), ([['storeRemove', 'x', None]], ['Model 5']))
        found = self.workbench(ready, {'id': 'x', 'floorStore': {'state': 'pending', 'idx': None, 'queued': 'send'},
                                       'floorStoreText': 'Waiting: goes to the Floor'})
        self.assertEqual([b[2] for b in found['buttons']], [True, False])          # waiting to go: a remove takes it back
        found = self.workbench(ready, {'id': 'x', 'floorStore': {'state': 'on-floor', 'idx': 5, 'queued': 'remove'}})
        self.assertEqual([b[2] for b in found['buttons']], [True, True])
        # a Floor without a store (shown false, or not said): no store buttons and no notes at all
        for hidden in ({'state': 'no-store', 'words': 'No store', 'shown': False}, {'state': 'ready', 'words': ''}):
            found = self.workbench(hidden, {'id': 'x', 'floorStore': None, 'floorStoreText': ''})
            self.assertEqual((found['buttons'], found['asked'], found['notes']), ([], [], []), hidden)

    def test_a_send_still_waiting_can_be_cancelled_whatever_the_floor_said_at_this_launch(self):
        # (an update / unknown launch must not trap a queued send)
        waiting = {'id': 'x', 'floorStore': {'state': 'pending', 'idx': None, 'queued': 'send'}}
        for state in ({'state': 'update-floor', 'words': 'Update', 'shown': True}, {'state': 'unknown', 'words': 'Not yet', 'shown': True}):
            found = self.workbench(state, waiting)
            self.assertEqual([b[2] for b in found['buttons']], [True, False], state)      # Send dimmed, the cancel open
            self.assertEqual(found['asked'], [['storeRemove', 'x', None]])
            found = self.card(state, {'floorStore': waiting['floorStore']})
            self.assertEqual((found['send'][0], found['remove'][0]), (True, False), state)
        # ... but a capture that is on the Floor cannot be taken off one that has not answered
        found = self.workbench({'state': 'unknown', 'words': 'Not yet', 'shown': True}, {'id': 'x', 'floorStore': {'state': 'on-floor', 'idx': 5}})
        self.assertEqual([b[2] for b in found['buttons']], [True, True])

    def test_the_workbench_says_why_it_is_dimmed_and_shows_the_update_row(self):
        words = floor_firmware.STORE_UPDATE_FLOOR
        found = self.workbench({'state': 'update-floor', 'words': words, 'shown': True}, {'id': 'x', 'floorStore': None})
        self.assertEqual([b[2] for b in found['buttons']], [True, True])
        self.assertEqual({b[3] for b in found['buttons']}, {words})              # the tooltip says why
        self.assertEqual((found['asked'], found['notes']), ([], [words]))        # and the page shows it as a row

    def card_piece(self):
        page = (ROOT / 'library_card.html').read_text(encoding='utf-8')
        start = page.index("  let floorStore = { state: 'unknown', words: '' };")
        return page[start:page.index("  q('#storeSend').onclick", start)]

    def card(self, store, capture):
        source = ('const nodes = {}; const q = id => nodes[id] || (nodes[id] = {textContent: "", hidden: true, disabled: false, title: ""});\n'
                  + self.card_piece() + f'\nfloorStore = {json.dumps(store)};\nrenderStoreActions({json.dumps(capture)});')
        return self.run_node(source, '({send: [nodes["#storeSend"].disabled, nodes["#storeSend"].title], '
                                     'remove: [nodes["#storeRemove"].disabled, nodes["#storeRemove"].title], '
                                     'note: [nodes["#storeNote"].textContent, nodes["#storeNote"].hidden], '
                                     'where: [nodes["#floorWhere"].textContent, nodes["#floorWhere"].hidden]})')

    def test_the_card_menu_items_by_state(self):
        ready = {'state': 'ready', 'words': '', 'shown': True}
        found = self.card(ready, {'floorStore': None})
        self.assertEqual((found['send'][0], found['remove'][0], found['note']), (False, True, ['', True]))
        self.assertEqual(found['where'], ['Not on the Floor', False])               # a store Floor says where it is
        found = self.card(ready, {'floorStore': {'state': 'needs-resend', 'queued': None}})
        # (a copy to re-send that is not queued: a send through HX Edit that did not go; Send again retries it)
        self.assertEqual((found['send'][0], found['remove'][0]), (False, False))
        found = self.card(ready, None)                                              # no capture selected
        self.assertEqual((found['send'][0], found['remove'][0]), (True, True))
        words = floor_firmware.STORE_UPDATE_EDITOR
        found = self.card({'state': 'update-editor', 'words': words, 'shown': True}, {'floorStore': None})
        self.assertEqual((found['send'][0], found['remove'][0], found['send'][1], found['note']), (True, True, words, [words, False]))
        found = self.card({'state': 'no-store', 'words': floor_firmware.STORE_NONE, 'shown': False}, {'floorStore': None})
        self.assertEqual((found['send'][0], found['note']), (True, ['', True]))     # only an update is shown as a row
        # a Floor without a store (shown false, or not said): no "On the Floor" line and no update note, whatever the state
        for hidden in ({'state': 'update-editor', 'words': words, 'shown': False}, {'state': 'ready', 'words': ''}):
            found = self.card(hidden, {'floorStore': None, 'floorWhere': 'Lite: IR 12'})
            self.assertEqual((found['where'][1], found['note']), (True, ['', True]), hidden)


if __name__ == '__main__':
    unittest.main()
