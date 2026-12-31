"""A store number with no library row on this PC (its library entry deleted, or put there from another PC): the Floor
view's Remove from Floor for it, through HX Edit (floor_store_live.LiveStore.remove_number), the launcher's checked
command (workbench.checked_store_remove), the view's store id for it, the page's button, and the Delete question's
words. A fake Floor and a fake HX Edit script, no device. The captures and ids are made up."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_capture_store as fcs  # noqa: E402
from floor_capture_store import P  # noqa: E402
import floor_store_live as live  # noqa: E402
from floor_store_live import LiveStore  # noqa: E402
from nam_library import Library, floor_cid  # noqa: E402
import workbench  # noqa: E402

from test_floor_store_live import FakeScript  # noqa: E402
from test_floor_store_queue import add  # noqa: E402
from test_lite_store_client import FULL_ONLY, LITE, LITE_READY, LiteFloor  # noqa: E402
from test_focus_view import NODE  # noqa: E402

GONE = bytes([0x33]) * 16                    # a Lite whose library entry is gone


class RemoveNumberTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(Path(self.folder.name, 'lib'))
        self.floor = LiteFloor()
        self.floor.put(3, GONE, kind=2, layers=14, name='Jet')
        self.floor.put(5, bytes([0x55]) * 16, kind=2, layers=0, name='Other')
        self.script = FakeScript(self.floor)
        self.status = {'ready': True}
        self.said, self.done = [], []
        self.users, self.asked = {'state': 'known', 'presets': [], 'beside': 0}, []

    def exports(self, name, *args):
        if name == 'floor_store_status':
            return dict(self.status)
        if name == 'floor_store_pause':
            return True
        if name == 'floor_store_users':                                  # (namView.storeUsers: who plays that number)
            self.asked.append(args)
            return dict(self.users)
        return self.script(*args)

    def store(self):
        store = LiveStore(self.exports)
        store.note({'type': 'floorStoreLive', 'event': 'ready'})
        return store

    def remove(self, store, idx=3, cid=GONE, firmware=LITE_READY):
        thread = live.remove_number(store, self.library, idx, cid, firmware, self.said.append,
                                    done=lambda: self.done.append(True))
        if thread is not None:
            thread.join(30)
            self.assertFalse(thread.is_alive())
            self.assertEqual(thread.name, fcs.QUEUE_THREAD)            # (the close waits for it)
        return thread

    def deletes(self):
        return self.floor.params('DELETE')

    def test_it_comes_off_and_the_list_is_read_again(self):
        store = self.store()
        self.remove(store)
        self.assertNotIn(3, self.floor.files)
        self.assertIn(5, self.floor.files)
        self.assertEqual([(d[P['idx']], d[P['cid']]) for d in self.deletes()], [(3, GONE)])
        self.assertEqual(self.said, ['Removed from the Floor: Model 3'])
        self.assertEqual([e.idx for e in store.listed], [5])            # (the Floor view shows the store as it is now)
        self.assertEqual(self.done, [True])

    def test_a_preset_that_plays_it_keeps_it_there_and_is_named(self):
        store = self.store()
        for users, words in (({'state': 'known', 'presets': ['003 Clean', '012 Lead'], 'beside': 0},
                              'Model 3 is used by 003 Clean and 1 more. Nothing was removed. If you replaced those presets, open each once, '
                              'then try again.'),
                             ({'state': 'known', 'presets': [], 'beside': 1}, 'The loaded preset uses Model 3. Nothing was removed.'),
                             ({'state': 'known', 'presets': [], 'beside': 0, 'editing': 1},
                              "The preset you're editing uses Model 3 (unsaved). Change or delete that block first."),
                             ({'state': 'unknown', 'reason': 'unread-preset', 'preset': '007 Odd'},
                              'Could not tell whether 007 Odd uses Model 3. Nothing was removed.')):
            with self.subTest(words=words):
                self.users = users
                self.remove(store)
                self.assertEqual(self.said[-1], words)
                self.assertEqual(self.deletes(), [])
                self.assertIn(3, self.floor.files)
        self.assertEqual(set(self.asked), {(3, 'light14')})              # (the blocks that play a Lighter 14 there)
        self.users = {'state': 'known', 'presets': [], 'beside': 0}       # none plays it now: it comes off
        self.remove(store)
        self.assertNotIn(3, self.floor.files)
        self.assertEqual(self.said[-1], 'Removed from the Floor: Model 3')

    def test_a_lite_file_on_a_store_no_lite_block_plays_comes_off_without_asking(self):
        # (a Full-only store: its Lite blocks play IR slots, so no preset plays this file as a store number)
        self.users = {'state': 'unknown', 'reason': 'bad-number'}
        self.remove(self.store(), firmware=FULL_ONLY)
        self.assertEqual(self.asked, [])
        self.assertNotIn(3, self.floor.files)
        self.assertEqual(self.said[-1], 'Removed from the Floor: Model 3')

    def test_a_full_is_asked_about_as_a_full(self):
        self.floor.put(7, bytes([0x77]) * 16, kind=1, name='Big')
        self.users = {'state': 'known', 'presets': ['004 Live'], 'beside': 0}
        self.remove(self.store(), idx=7, cid=bytes([0x77]) * 16)
        self.assertEqual(self.asked, [(7, 'full')])
        self.assertEqual(self.said[-1], 'Model 7 is used by 004 Live. Nothing was removed. If you replaced that preset, '
                         'open it once, then try again.')
        self.assertIn(7, self.floor.files)

    def test_another_capture_at_that_number_now_is_left_alone(self):
        self.floor.put(3, bytes([0x44]) * 16, kind=2, layers=14, name='New')
        self.remove(self.store())
        self.assertEqual(self.deletes(), [])
        self.assertIn(3, self.floor.files)
        self.assertEqual(self.said, ['Model 3 holds another capture now, so nothing was removed. Pick it again to see what it is.'])
        self.assertEqual(self.done, [True])

    def test_an_empty_number_is_said(self):
        self.remove(self.store(), idx=4)
        self.assertEqual(self.deletes(), [])
        self.assertEqual(self.said, ['Model 4 was already empty'])

    def test_a_capture_in_this_library_goes_through_its_own_row(self):
        identity = add(self.library, 1)
        self.floor.put(7, floor_cid(identity), kind=1, name='Capture 1')
        self.remove(self.store(), idx=7, cid=floor_cid(identity))
        self.assertEqual(self.deletes(), [])
        self.assertIn(7, self.floor.files)
        self.assertEqual(self.said, ['Model 7 is in your library, so nothing was removed: pick it again and use its Remove from Floor.'])

    def test_a_lite_this_library_knows_goes_through_its_own_row_too(self):
        identity = add(self.library, 2)
        self.library._store_cids[GONE] = (identity, 'light14')
        self.remove(self.store())
        self.assertEqual(self.deletes(), [])
        self.assertIn('is in your library', self.said[0])

    def test_a_lite_whose_library_entry_is_gone_is_not_one_of_its_rows(self):
        self.library._store_cids[GONE] = ('ab' * 32, 'light14')          # (remembered, but no row: deleted)
        self.remove(self.store())
        self.assertNotIn(3, self.floor.files)

    def test_a_damaged_file_with_no_id_is_cleared_as_damaged(self):
        self.floor.files[3].update(cid=bytes(16), state=1)
        self.remove(self.store(), cid=bytes(16))
        self.assertNotIn(3, self.floor.files)
        self.assertEqual(self.deletes()[0].get(P['flag']), 1)

    def test_a_library_that_cannot_be_read_takes_nothing_off(self):
        identity = add(self.library, 1)
        self.floor.put(7, floor_cid(identity), kind=1, name='Capture 1')
        self.library.catalog.write_text('{not json', encoding='utf-8')          # (its rows cannot be told now)
        self.remove(self.store(), idx=7, cid=floor_cid(identity))
        self.remove(self.store())
        self.assertEqual(self.deletes(), [])
        self.assertIn(7, self.floor.files)
        self.assertIn(3, self.floor.files)
        self.assertEqual(self.said[0], 'Model 7 was not removed: your NAM library on this PC cannot be read now, so '
                                       'whether it is one of its captures is not known.')

    def test_hx_edit_not_ready_sends_nothing_and_says_why(self):
        self.status = {'ready': False, 'why': 'offline'}
        self.remove(self.store())
        self.assertEqual(self.deletes(), [])
        self.assertEqual(self.said, [live.not_sent(live.WHY_WORDS['offline'])])

    def test_without_the_link_through_hx_edit_nothing_is_queued(self):
        store = LiveStore(self.exports)                                  # (its script never said it installed)
        self.assertIsNone(self.remove(store))
        self.assertEqual(self.deletes(), [])
        self.assertEqual(self.said, [live.not_sent(live.WHY_WORDS['unavailable'])])
        self.assertIsNone(self.remove(None))

    def test_a_floor_without_a_store_sends_nothing(self):
        from floor_firmware import FloorFirmware
        self.remove(self.store(), firmware=FloorFirmware(source='floor'))
        self.assertEqual(self.floor.log, [])
        self.assertEqual(self.said, [live.not_sent(live.STATUS_WORDS['no-store'])])

    def test_a_refusal_of_the_floor_is_said(self):
        self.floor.fail = {('DELETE', 1): fcs.BAD_INDEX}
        self.remove(self.store())
        self.assertIn(3, self.floor.files)
        self.assertTrue(self.said[0].startswith('Model 3 was not removed: '), self.said)


class CheckedTests(unittest.TestCase):
    def test_the_page_value_checked(self):
        good = {'do': 'storeRemoveNumber', 'value': {'idx': 3, 'cid': '33' * 16}}
        self.assertEqual(workbench.checked_store_remove(good), (3, GONE))
        for value in ({'idx': True, 'cid': '33' * 16}, {'idx': 0, 'cid': '33' * 16}, {'idx': 129, 'cid': '33' * 16},
                      {'idx': '3', 'cid': '33' * 16}, {'idx': 3, 'cid': '33' * 15}, {'idx': 3, 'cid': 'zz' * 16},
                      {'idx': 3}, None, 'x'):
            self.assertIsNone(workbench.checked_store_remove({'do': 'storeRemoveNumber', 'value': value}), value)
        self.assertIsNone(workbench.checked_store_remove({'do': 'storeRemove', 'value': good['value']}))

    def test_the_view_gives_the_store_id_of_a_number_with_no_library_row_only(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        library = Library(Path(folder.name, 'lib'))
        identity = add(library, 1)
        listed = [fcs.StoreEntry(idx=2, cid=floor_cid(identity), name='Capture 1'),
                  fcs.StoreEntry(idx=3, cid=GONE, name='Jet', kind=2, layers=14)]
        view = workbench.store_slots_view(LITE, listed, 'live', library.entries(), contents={})
        by = {slot['idx']: slot for slot in view['slots']}
        self.assertNotIn('cid', by[2])
        self.assertEqual(by[3]['cid'], '33' * 16)

    def test_the_launcher_sends_it_through_the_live_store(self):
        source = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("if value.get('do') == 'storeRemoveNumber':", source)
        self.assertIn('number = checked_store_remove(value)', source)
        self.assertIn('floor_store_live.remove_number(live_store, library, *number, FLOOR_SEEN, workbench.notice,', source)


def page():
    return (ROOT / 'workbench.html').read_text(encoding='utf-8')


@unittest.skipUnless(NODE, 'node is not installed')
class PageTests(unittest.TestCase):
    SS = {'state': 'read', 'lite': True, 'lo': 1, 'hi': 4, 'used': 2, 'free': 2, 'source': 'live',
          'slots': [{'idx': 2, 'name': 'Fig', 'state': 'ok', 'id': 'a', 'kind': 2, 'variant': 'original', 'kindName': 'Lite'},
                    {'idx': 3, 'name': 'Jet', 'state': 'ok', 'id': None, 'kind': 2, 'variant': 'light14',
                     'kindName': 'Lighter 14', 'cid': '33' * 16},
                    {'idx': 4, 'name': 'Old', 'state': 'ok', 'id': None, 'kind': 1, 'variant': 'full',
                     'kindName': 'Full', 'cid': '44' * 16}]}

    def side(self, idx, live_=True, lite=True, click=False, problem=None, more='null'):
        from test_store_floor_pages import between, js
        from test_lite_store_ui import FAKE_DOM
        text = page()
        piece = text[text.index('function floorTwoWays(libRow)'):text.index('function drawFloorSlots() {')]
        badged = between(text, 'function badged(tag, cls, name, badges)', '\n')
        ss = dict(self.SS, lite=lite)
        lib = {'rows': [{'id': 'a', 'floorWhere': 'Lite: Model 2'}],
               'floorStore': {'state': 'ready', 'lite': lite, 'live': live_, 'variants': {}}, 'storeSlots': ss,
               'problem': problem}
        prelude = (FAKE_DOM + (ROOT / 'engine_badge.js').read_text(encoding='utf-8').replace("'use strict';", '') +
                   '\nconst image = () => el("img"), captureUrls = () => [], drawLibrary = () => {};\n'
                   'const sent = [], confirmed = [];\nconst ask = (kind, value) => sent.push([kind, value]);\n'
                   'const confirmBox = (words, ok) => { confirmed.push([words, ok]); return {then: f => f(true)}; };\n'
                   'let slotQuery = "", storeSelected = null, storeAsked = false, storeRemoving = null, levelSession = "open";\n'
                   'let floorStatus = {navigation: true, can_install: true, busy: false};\n'
                   'const storeHeld = () => null, storeVariantFacts = () => [{key: "original", has: true, ready: true}];\n' + badged + '\n' + f'let lib = {json.dumps(lib)};\n' + piece)
        code = (f'(() => {{ storeSide({idx}); const b = made.filter(n => n.tag === "button"); '
                + ('b.find(n => n.text === "Remove from Floor").onclick(); ' if click else '')
                + 'const shown = () => { const n = made.length; storeSide(' + str(idx) + '); '
                  'const r = made.slice(n).find(x => x.tag === "button"); return [r.disabled, r.title]; }; '
                + f'return {{buttons: b.map(n => [n.text, n.disabled, n.title]), sent, confirmed, asked, more: {more}}}; }})()')
        return js(code, prelude)

    def test_a_number_with_no_library_row_has_remove_from_floor(self):
        found = self.side(3)
        self.assertEqual([b[:2] for b in found['buttons']], [['Remove from Floor', False]])
        found = self.side(3, click=True)
        self.assertEqual(found['sent'], [['library', {'do': 'storeRemoveNumber', 'value': {'idx': 3, 'cid': '33' * 16}}]])
        words, ok = found['confirmed'][0]
        self.assertEqual(ok, 'Remove')
        self.assertIn('Model 3', words)
        self.assertIn('This PC has no copy of it', words)

    def test_once_sent_it_waits_and_any_library_message_gives_it_back(self):
        found = self.side(3, click=True, more='[shown(), (storeRemoving = null, shown())]')
        self.assertEqual(found['more'][0], [True, 'It is coming off.'])          # (until the library message)
        self.assertEqual(found['more'][1][0], False)                              # (refused or no change: again)
        text = page()
        self.assertIn("storeSelected, storeRemoving, lib && !!lib.problem,", text)  # (the view is drawn again then)
        self.assertIn("message.library : null; storeRemoving = null;", text)

    def test_not_while_the_library_cannot_be_read(self):
        found = self.side(3, problem={'kind': 'unreadable', 'text': 'x', 'folder': 'f'})
        text, disabled, title = found['buttons'][0]
        self.assertTrue(disabled)
        self.assertIn('cannot be read now', title)

    def test_a_full_only_store_offers_it_too(self):
        found = self.side(4, lite=False)
        self.assertEqual([b[:2] for b in found['buttons']], [['Remove from Floor', False]])

    def test_without_the_link_through_hx_edit_it_says_why(self):
        found = self.side(3, live_=False)
        text, disabled, title = found['buttons'][0]
        self.assertEqual((text, disabled), ('Remove from Floor', True))
        self.assertIn('HX Edit', title)

    def test_a_library_rows_number_keeps_its_own_remove(self):
        found = self.side(2, click=True)
        self.assertEqual(found['sent'], [])
        self.assertEqual(found['asked'], [['storeRemove', 'a', 'original']])
        self.assertEqual(found['confirmed'], [])

    def test_the_delete_question_says_where_remove_is(self):
        text = page()
        self.assertNotIn('Remove from Floor takes it off', text)
        self.assertNotIn('Remove from Floor takes it off', (ROOT / 'library_card.html').read_text(encoding='utf-8'))
        self.assertIn("'The Floor keeps it in its capture store (' + storeModelsWords(row) + '). To take it off, use ' + "
                      "(storeWord() === 'Number' ? 'Take off the Floor first.' : 'Remove from Floor first, or later on its "
                      "Model number under Floor slots.')", text)


if __name__ == '__main__':
    unittest.main()
