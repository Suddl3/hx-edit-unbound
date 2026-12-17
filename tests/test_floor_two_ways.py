"""The capture's one "On the Floor" section: its two ways, "Put on Floor as Lite (IR slot)" and "Put on Floor as
Full (store slot)", where it is ("Lite: IR 12 · Full: Model 3" / "Not on the Floor"), and the same two ways for a TONE3000
preview. Synthetic captures, a fake Floor; no device, no HX Edit."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_capture_store as fcs  # noqa: E402
import floor_raw_converter  # noqa: E402
import nam_library  # noqa: E402
from nam_library import Library, floor_where, library_row  # noqa: E402
import tone_preview  # noqa: E402

from test_floor_store_live import READY, FakeFloor, FakeScript  # noqa: E402
from floor_store_live import LiveStore  # noqa: E402
from test_floor_store_queue import add, converter  # noqa: E402

NODE = shutil.which('node')


class WhereTests(unittest.TestCase):
    def test_where_a_capture_is_in_one_line(self):
        self.assertEqual(floor_where({}), 'Not on the Floor')
        self.assertEqual(floor_where(None), 'Not on the Floor')
        self.assertEqual(floor_where({'irSlots': [12]}), 'Lite: IR 12')
        self.assertEqual(floor_where({'irSlots': [40, 12]}), 'Lite: IR 12, 40')
        self.assertEqual(floor_where({'floorStore': {'state': 'on-floor', 'idx': 3}}), 'Full: Model 3')
        self.assertEqual(floor_where({'irSlots': [12], 'floorStore': {'state': 'on-floor', 'idx': 3}}), 'Lite: IR 12 · Full: Model 3')
        self.assertEqual(floor_where({'floorStore': {'state': 'needs-resend', 'idx': 3}}), 'Full: Model 3 (to re-send)')
        self.assertEqual(floor_where({'floorStore': {'state': 'damaged', 'idx': 3}}), 'Full: Model 3 (damaged)')
        self.assertEqual(floor_where({'floorStore': {'state': 'pending', 'queued': 'send'}}), 'Not on the Floor')

    def test_every_library_row_carries_it(self):
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder, 'lib'))
            a = add(library, 1)
            self.assertEqual(library_row(a, library.entries()[a])['floorWhere'], 'Not on the Floor')
            library.record_floor_result(a, 'done', state='on-floor', idx=7, crc=1)
            self.assertEqual(library_row(a, library.entries()[a])['floorWhere'], 'Full: Model 7')

    def test_the_words(self):
        self.assertEqual((nam_library.FLOOR_LITE_ACTION, nam_library.FLOOR_FULL_ACTION, nam_library.FLOOR_FULL_REMOVE),
                         ('Put on Floor as Lite (IR slot)', 'Put on Floor as Full (store slot)', 'Remove Full from Floor'))


class PageTests(unittest.TestCase):
    def test_the_workbench_section_has_both_ways_and_says_where(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        floor = page[page.index('function libFloorActions(row)'):page.index('function libStoreActions(row)')]
        self.assertIn("el('span', 'note2 where', row.floorWhere || 'Not on the Floor')", floor)
        self.assertIn("el('button', 'btn pri', storeShown() ? 'Put on Floor as Lite (IR slot)' : verified ? 'Use on the selected block' : 'Put on the Floor')", floor)
        self.assertIn("if (!liteFloor && storeShown()) box.append(el('span', 'note2 where', row.floorWhere || 'Not on the Floor'));", floor)
        self.assertIn("ask('levels', {do: verified ? 'use' : 'load', arg: row.id})", floor)        # the same behaviour
        store = page[page.index('function libStoreActions(row)'):]
        self.assertIn("el('button', 'btn', 'Put on Floor as Full (store slot)')", store)
        self.assertIn("libAsk('storeSend', row)", store)
        self.assertNotIn("'NAM Full capture on the Floor'", page)                                    # one section only

    def test_the_card_has_both_ways_in_view_and_says_where(self):
        card = (ROOT / 'library_card.html').read_text(encoding='utf-8')
        footer = card[card.index('<footer>'):card.index('</footer>')]
        menu = footer[footer.index('<div id="menuActions"'):footer.index('</div>')]
        # a Floor without a store (floorStore.shown not true) sees the words and buttons as before the store...
        self.assertIn('<button id="install" disabled>Load on Floor</button>', footer)
        self.assertIn('<button id="storeSend" hidden disabled>Put on Floor as Full (store slot)</button>', footer)
        self.assertIn('<button id="storeRemove" hidden disabled>Remove Full from Floor</button>', footer)
        self.assertIn('<hr id="storeRule" hidden>', card)
        # ... one that has a store gets the store's words, and the store's buttons shown
        self.assertIn("const storeShown = () => floorStore.shown === true;", card)
        self.assertIn("q('#storeSend').hidden = remove.hidden = q('#storeRule').hidden = lite || !storeShown();", card)
        self.assertNotIn('storeSend', menu)                       # in view, not only in the ⋯ menu (which still has it)
        self.assertIn('data-for="storeSend"', card)
        self.assertIn("'On the Floor: ' + where : 'Not on the Floor'", card)
        # Use and Load still told apart: a capture already in a slot is used from it
        self.assertIn("q('#install').textContent = !storeShown() ? (verified ? 'Use on Floor' : 'Load on Floor')\n"
                      "      : verified ? 'Put on Floor as Lite (IR slot) · use slot ' + capture.irSlots[0] : 'Put on Floor as Lite (IR slot)';", card)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_full_is_dimmed_with_the_reason_when_the_floor_has_no_store(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        piece = page[page.index('function libStoreActions(row)'):page.index("// A capture's versions (stage 5 part 3)")]
        dom = '''const made = [];
function el(tag, cls, text) { const node = {tag, cls, text, children: [], style: {}, dataset: {}, disabled: false, title: '',
  append(...items) { this.children.push(...items); }}; made.push(node); return node; }
const libAsk = () => {};
function storeShown() { return !!(lib && lib.floorStore && lib.floorStore.shown === true); }
'''
        words = 'Update your Floor firmware: its capture store is an older version'

        def run_with(floor_store):
            source = dom + f'let lib = {json.dumps({"floorStore": floor_store})};\n' + piece
            source += ("\nlibStoreActions({id: 'x', floorStore: null});"
                       "\nconst full = made.find(n => n.text === 'Put on Floor as Full (store slot)');"
                       "\nprocess.stdout.write(JSON.stringify(full ? [full.disabled, full.title] : null));")
            with tempfile.TemporaryDirectory() as folder:
                script = Path(folder, 'piece.cjs')
                script.write_text(source, encoding='utf-8')
                run = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding='utf-8', timeout=30)
            self.assertEqual(run.returncode, 0, run.stderr)
            return json.loads(run.stdout)
        # a Floor that reports a store, an older one: the Full button is there, dimmed, with the reason
        self.assertEqual(run_with({"state": "update-floor", "words": words, "shown": True}), [True, words])
        # a Floor without a store (shown false, or not said): no Full button at all
        self.assertIsNone(run_with({"state": "no-store", "words": words, "shown": False}))
        self.assertIsNone(run_with({"state": "update-floor", "words": words}))

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_ir_slot_panel_has_no_store_parts_on_a_floor_without_a_store(self):
        # Floor slots > an IR slot holding a library capture (floorTwoWays): a Floor without a store keeps the words from
        # before the store and gets no Full button; a Floor with one gets both store words.
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        piece = page[page.index('function floorTwoWays(libRow)'):page.index('function drawFloorSlots() {')]
        dom = '''const made = [];
function el(tag, cls, text) { const node = {tag, cls, text, children: [], style: {}, dataset: {}, disabled: false, title: '',
  append(...items) { this.children.push(...items); }}; made.push(node); return node; }
const libAsk = () => {}, ask = () => {};
function storeShown() { return !!(lib && lib.floorStore && lib.floorStore.shown === true); }
let floorStatus = {navigation: true, can_install: true, busy: false}, levelSession = 'open';
'''

        def texts(floor_store, row):
            source = dom + f'let lib = {json.dumps({"floorStore": floor_store})};\n' + piece
            source += f"\nprocess.stdout.write(JSON.stringify(floorTwoWays({json.dumps(row)}).map(b => [b.text, b.title])));"
            with tempfile.TemporaryDirectory() as folder:
                script = Path(folder, 'piece.cjs')
                script.write_text(source, encoding='utf-8')
                run = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding='utf-8', timeout=30)
            self.assertEqual(run.returncode, 0, run.stderr)
            return json.loads(run.stdout)
        no_store = 'This Floor firmware has no capture store.'
        loose = {'id': 'x', 'slotState': 'unverified', 'irSlots': [], 'floorStore': None}
        in_slot = {'id': 'x', 'slotState': 'verified', 'irSlots': [9], 'floorStore': None}
        for floor_store in ({"state": "no-store", "words": no_store, "shown": False}, {"state": "unknown", "words": no_store}):
            loose_two, slot_two = texts(floor_store, loose), texts(floor_store, in_slot)
            self.assertEqual([t for t, _ in loose_two], ['Put on the Floor'])
            self.assertEqual([t for t, _ in slot_two], ['Use on the selected block'])
            self.assertFalse(any('store' in t.lower() or 'store' in w.lower() for t, w in loose_two + slot_two))
        shown = texts({"state": "ready", "words": "", "live": True, "shown": True}, in_slot)
        self.assertEqual([t for t, _ in shown], ['Put on Floor as Lite (IR slot)', 'Put on Floor as Full (store slot)'])

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_a_send_that_did_not_go_can_be_clicked_again(self):
        # A live failure leaves {state: pending, message} (a new send) or {state: on-floor | needs-resend | damaged, message} with
        # nothing queued: the row says "Click again to retry", so the button must be there to click.
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        pieces = (page[page.index('function libStoreActions(row)'):page.index("// A capture's versions (stage 5 part 3)")]
                  + page[page.index('function floorTwoWays(libRow)'):page.index('function drawFloorSlots() {')])
        dom = '''const made = [];
function el(tag, cls, text) { const node = {tag, cls, text, children: [], style: {}, dataset: {}, disabled: false, title: '',
  append(...items) { this.children.push(...items); }}; made.push(node); return node; }
const libAsk = () => {}, ask = () => {};
function storeShown() { return !!(lib && lib.floorStore && lib.floorStore.shown === true); }
let floorStatus = {navigation: true, can_install: true, busy: false}, levelSession = 'open';
let lib = {floorStore: {state: 'ready', words: '', live: true, shown: true}};
function states(held) {
  made.length = 0; libStoreActions({id: 'x', floorStore: held});
  const send = made.find(n => n.text === 'Put on Floor as Full (store slot)'), remove = made.find(n => n.text === 'Remove Full from Floor');
  const two = floorTwoWays({id: 'x', slotState: 'unverified', irSlots: [], floorStore: held});
  return [send.disabled, remove.disabled, two[1].disabled];
}
'''
        code = ("process.stdout.write(JSON.stringify(["
                "states({state: 'pending', message: 'Not sent through HX Edit: x. Click again to retry.'}),"
                "states({state: 'on-floor', idx: 3, message: 'Not sent through HX Edit: x. Click again to retry.'}),"
                "states({state: 'needs-resend', idx: 3, message: 'Not sent through HX Edit: x. Click again to retry.'}),"
                "states({state: 'needs-resend', idx: 3, queued: 'send'})]));")
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, 'piece.cjs')
            script.write_text(dom + pieces + '\n' + code, encoding='utf-8')
            run = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        pending, removed, resend, waiting = json.loads(run.stdout)
        self.assertEqual(pending, [False, True, False])        # a new send: Send again
        self.assertEqual(removed, [True, False, True])         # a remove that did not go: Remove again
        self.assertEqual(resend, [False, False, False])        # a re-send that did not go: Send (or Remove) again
        self.assertEqual(waiting, [True, False, True])         # queued (a launch without the live sender): waits


class ToneTests(unittest.TestCase):
    """A TONE3000 preview's "Put on Floor as Full (store slot)": kept, then as an imported .nam."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(Path(self.folder.name, 'lib'))
        self.said = []

    def kept(self):
        """What the preview keeps: a .nam that becomes a library capture (as TonePreview's keep())."""
        source = Path(self.folder.name, 'download.nam')
        source.write_text(json.dumps({'architecture': 'WaveNet', 'weights': [9.0], 'config': {}}), encoding='utf-8')
        kept = {'path': source, 'name': 'Tone 9', 'gear': 'amp', 'source': 'tone3000'}

        def keep():
            if 'id' not in kept:
                kept['id'] = self.library.add(kept['path'], name=kept['name'], gear=kept['gear'], source=kept['source'])
            return True
        return keep, kept

    def test_it_is_kept_and_sent_at_once_through_hx_edit(self):
        floor = FakeFloor()
        script = FakeScript(floor)
        live = LiveStore(lambda name, *a: {'ready': True} if name == 'floor_store_status' else script(*a))
        live.note({'type': 'floorStoreLive', 'event': 'ready'})
        keep, kept = self.kept()
        tray = [{'trial': 4}]
        convert = converter()
        with patch.object(fcs, '_default_convert', lambda path, timeout: convert(path)):
            thread = tone_preview.tone_full(keep, kept, tray, 4, live, self.library, READY, self.said.append)
            thread.join(30)
        self.assertTrue(tray[0]['kept'])
        held = self.library.entries()[kept['id']]['floorStore']
        self.assertEqual((held['state'], held['idx']), ('on-floor', 1))
        self.assertEqual(self.said[-1], 'Sent to the Floor: Model 1')

    def test_without_hx_edits_link_it_is_queued_as_an_imported_nam_is(self):
        keep, kept = self.kept()
        with patch.object(fcs, '_default_convert', lambda path, timeout: None):
            tone_preview.tone_full(keep, kept, [], 4, None, self.library, READY, self.said.append).join(30)
        self.assertEqual([(q['id'], q['action']) for q in self.library.floor_queue()], [(kept['id'], 'send')])
        self.assertEqual(self.said[-1], nam_library.FLOOR_WAITING['send'])

    def test_not_an_a2_full_capture_is_refused_with_why(self):
        keep, kept = self.kept()

        def refuse(path, timeout):
            raise floor_raw_converter.NamRawError('needs 8 channels')
        with patch.object(fcs, '_default_convert', refuse):
            tone_preview.tone_full(keep, kept, [], 4, None, self.library, READY, self.said.append).join(30)
        self.assertEqual(self.library.floor_queue(), [])
        self.assertEqual(self.said[-1], nam_library.FLOOR_NOT_A2_FULL)

    def test_a_floor_without_a_store_says_so(self):
        from floor_firmware import FloorFirmware
        keep, kept = self.kept()
        old = FloorFirmware(source='floor', store_update='floor', full=True, engine=True)
        tone_preview.tone_full(keep, kept, [], 4, None, self.library, old, self.said.append).join(30)
        self.assertEqual(self.library.floor_queue(), [])
        self.assertIn('Update your Floor firmware', self.said[-1])

    def test_nothing_to_keep_says_so(self):
        self.assertIsNone(tone_preview.tone_full(lambda: False, None, [], 4, None, self.library, READY, self.said.append))
        self.assertIn('no longer available', self.said[-1])

    def test_the_pages_and_the_route(self):
        side = (ROOT / 'tone_side.html').read_text(encoding='utf-8')
        self.assertIn("full.onclick = () => say('full:' + t.trial);", side)
        # a Floor with a store gets the store's words and the Full button; one without keeps the words and buttons as before it
        self.assertIn("liteWords = store.shown ? 'Put on Floor as Lite (IR slot)' : 'Load on Floor';", side)
        self.assertIn("free.length ? liteWords + ' · slot ' + free[0] : liteWords", side)
        self.assertIn("acts.append(stop, load, ...(store.shown ? [full] : []));", side)
        card = (ROOT / 'tone_card.html').read_text(encoding='utf-8')
        self.assertIn('Save + Put on Floor as Full (store slot)', card)
        self.assertIn("save.textContent = store.shown ? 'Save + Put on Floor as Lite (IR slot)' : 'Save to PC + Floor';", card)
        self.assertIn('>Save to PC + Floor</button>', card)
        self.assertIn("full.hidden = trial == null || !data.navigation || !store.shown;", card)
        self.assertIn("full.onclick = () => host.postMessage('full:' + trial);", card)
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("full.onclick = () => ask('tray', {do: 'full', trial: t.trial});", page)
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("preview.tone_action(f'full:{trial}')", launcher)
        preview = (ROOT / 'tone_preview.py').read_text(encoding='utf-8')
        self.assertIn("elif command == 'full' and argument == str(trial):", preview)
        # the popped-out window's side panel passes only the tray's own actions on (ToneBrowser.IsSideAction)
        self.assertIn(r'keep:\d{1,6}|full:\d{1,6}|save:', (ROOT / 'tone_browser.cs').read_text(encoding='utf-8'))
        self.assertTrue(__import__('re').fullmatch(r'keep:\d{1,6}|full:\d{1,6}|save:\d{1,6}:\d{1,3}', 'full:12'))
        self.assertIn("'full': self.full_offer()}", preview)


if __name__ == '__main__':
    unittest.main()


class FloorViewTests(unittest.TestCase):
    """The Floor view: the User IR slots as before, and under them the Full store's numbers, each with its capture or
    "empty", from the store's LIST (through HX Edit now, else this start's), with the same two ways from each row."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.library = Library(Path(self.folder.name, 'lib'))
        self.a = add(self.library, 1)

    def entry(self, idx, cid, name='', state='ok'):
        from floor_capture_store import StoreEntry
        return StoreEntry(idx=idx, cid=cid, name=name, state=state)

    def test_the_store_slots_view(self):
        import capture_icons
        import workbench
        from test_floor_capture_store import STORE
        entries = self.library.entries()
        self.assertEqual(workbench.store_slots_view(None, None, None, entries)['state'], 'none')
        self.assertEqual(workbench.store_slots_view(STORE, None, None, entries, 'live list incomplete')['problem'],
                         'live list incomplete')
        unread = workbench.store_slots_view(STORE, None, 'start', entries)
        self.assertEqual((unread['state'], unread['source'], unread['lo'], unread['hi'], unread['slots']),
                         ('not-read', None, 1, 128, []))
        listed = [self.entry(9, bytes(16) + b'', 'From another PC'), self.entry(3, nam_library.floor_cid(self.a), 'Floor name'),
                  self.entry(200, b'\x01' * 16, 'out of range')]
        read = workbench.store_slots_view(STORE, listed, 'live', entries)
        self.assertEqual((read['state'], read['source']), ('read', 'live'))
        self.assertEqual(read['slots'], [{'idx': 3, 'name': 'Capture 1', 'state': 'ok', 'id': self.a},
                                         {'idx': 9, 'name': 'From another PC', 'state': 'ok', 'id': None,
                                          'cid': '00' * 16,       # (no library row: its store id, for its Remove)
                                          'icon': capture_icons.pick('From another PC'),    # (and its name's picture)
                                          'gear': capture_icons.gear_of('From another PC') or ''}])

    def test_the_library_view_carries_it_with_the_fourth_value(self):
        import workbench
        from test_floor_capture_store import STORE
        listed = [self.entry(5, nam_library.floor_cid(self.a))]
        view = workbench.library_view(self.library, None, ('ready', '', True, (STORE, listed, 'start')))
        self.assertEqual(view['storeSlots']['slots'][0]['idx'], 5)
        self.assertEqual(view['floorStore'], {'state': 'ready', 'words': '', 'shown': False, 'live': True})   # (shown: the launcher's word)
        view = workbench.library_view(self.library, None, ('ready', '', True, (STORE, listed, 'start')), shown=True)
        self.assertEqual(view['floorStore'], {'state': 'ready', 'words': '', 'shown': True, 'live': True})
        self.assertIsNone(workbench.library_view(self.library, None, ('ready', ''))['storeSlots'])

    def live(self, floor, ready=True):
        script = FakeScript(floor)
        live = LiveStore(lambda name, *a: {'ready': ready} if name == 'floor_store_status' else script(*a))
        live.note({'type': 'floorStoreLive', 'event': 'ready'})
        return live, script

    def test_the_listing_prefers_hx_edits_read_then_the_starts(self):
        from floor_capture_store import SessionReport
        live, _ = self.live(FakeFloor())
        self.assertEqual(live.listing(None), (None, None))
        start = SessionReport(ran=True, listed=['x'])
        self.assertEqual(live.listing(start), (['x'], 'start'))
        live.listed = ['y']
        self.assertEqual(live.listing(start), (['y'], 'live'))

    def test_reading_the_store_through_hx_edit(self):
        from test_floor_capture_store import capture, STORE
        from floor_capture_store import StoreClient
        floor = FakeFloor()
        raw, meta = capture(1)
        meta['cid'] = nam_library.floor_cid(self.a)
        StoreClient(floor, STORE, token=iter(range(1, 9)).__next__).upload(raw, meta)
        live, script = self.live(floor)
        drawn = []
        live.read_list(self.library, READY, done=lambda: drawn.append(1)).join(30)
        self.assertEqual([(e.idx, e.cid) for e in live.listed], [(1, meta['cid'])])
        self.assertEqual(drawn, [1])
        held = self.library.entries()[self.a]['floorStore']                       # the catalog follows what is there
        self.assertEqual((held['state'], held['idx']), ('on-floor', 1))
        self.assertEqual([op for op in floor.all_ops()[-1:]], ['LIST'])            # a LIST only: no gate, no write
        self.assertEqual(live.listing(None)[1], 'live')

    def test_not_read_when_hx_edit_cannot_reach_the_floor(self):
        floor = FakeFloor()
        live, script = self.live(floor, ready=False)
        drawn = []
        live.read_list(self.library, READY, done=lambda: drawn.append(1)).join(30)
        self.assertIsNone(live.listed)
        self.assertEqual((floor.log, drawn), ([], [1]))

    def test_a_click_leaves_the_store_as_its_session_read_it(self):
        floor = FakeFloor()
        live, _ = self.live(floor)
        convert = converter()
        with patch.object(fcs, '_default_convert', lambda path, timeout: convert(path)):
            live.click(self.library, self.a, 'send', READY, lambda words: None).join(30)
        self.assertEqual([e.idx for e in live.listed], [1])

    def test_the_launcher_asks_for_the_list_and_passes_it(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("if value.get('do') == 'storeList':", launcher)
        self.assertIn('live_store.read_list(library, FLOOR_SEEN, done=lambda: show_library(', launcher)
        self.assertIn('listed, source = live.listing(FLOOR_STORE_SESSION)', launcher)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_page_lists_every_number_with_its_capture_or_empty_and_the_two_ways(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        piece = page[page.index('function floorTwoWays(libRow)'):page.index('function drawFloorSlots() {')]
        dom = '''const made = [];
function el(tag, cls, text) { const node = {tag, cls, text, children: [], style: {}, dataset: {}, disabled: false, title: '',
  append(...items) { this.children.push(...items); }}; made.push(node); return node; }
const asked = [];
const ask = (kind, value) => asked.push([kind, value]);
const libAsk = (doing, row) => asked.push([doing, row.id]);
const image = () => el('img'), captureUrls = () => [], drawLibrary = () => {};
let slotQuery = '', storeSelected = null, storeAsked = false, levelSession = 'open';
function storeShown() { return !!(lib && lib.floorStore && lib.floorStore.shown === true); }
let floorStatus = {navigation: true, can_install: true, busy: false};
'''
        row = {'id': 'abc', 'slotState': 'unverified', 'irSlots': [], 'floorStore': {'state': 'on-floor', 'idx': 3}, 'floorWhere': 'Full: Model 3'}
        lib = {'rows': [row], 'floorStore': {'state': 'ready', 'words': '', 'live': True, 'shown': True},
               'storeSlots': {'state': 'read', 'source': 'live', 'lo': 1, 'hi': 128,
                              'slots': [{'idx': 3, 'name': 'Capture 1', 'state': 'ok', 'id': 'abc'},
                                        {'idx': 9, 'name': 'Other', 'state': 'ok', 'id': None}]}}

        def run(lib, code):
            source = dom + f'let lib = {json.dumps(lib)};\n' + piece + code
            with tempfile.TemporaryDirectory() as folder:
                script = Path(folder, 'piece.cjs')
                script.write_text(source, encoding='utf-8')
                done = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding='utf-8', timeout=30)
            self.assertEqual(done.returncode, 0, done.stderr)
            return json.loads(done.stdout)
        out = run(lib, '''
const list = el('div'); const shown = storeSlotRows(list);
const rows = list.children.filter(n => n.cls === 'r' || n.cls === 'r on');
const names = rows.map(r => r.children[3].text);
const side = storeSide(3);
const buttons = made.filter(n => n.tag === 'button').map(n => [n.text, n.disabled]);
process.stdout.write(JSON.stringify({shown, count: rows.length, n3: names[2], n9: names[8], n1: names[0], head: list.children[0].children[0].text, buttons, asked}));''')
        self.assertEqual((out['shown'], out['count']), (128, 128))
        self.assertEqual((out['n3'], out['n9'], out['n1']), ('Capture 1', 'Other', 'empty'))
        self.assertEqual(out['head'], 'Full store · Model 1 to 128 · read through HX Edit')
        self.assertIn(['Put on Floor as Lite (IR slot)', False], out['buttons'])
        self.assertIn(['Put on Floor as Full (store slot)', True], out['buttons'])        # already there
        self.assertIn(['Remove Full from Floor', False], out['buttons'])
        self.assertEqual(out['asked'], [])
        unread = dict(lib, storeSlots=dict(lib['storeSlots'], state='not-read', source=None, slots=[]))
        out = run(unread, '''
const list = el('div'); const shown = storeSlotRows(list); storeSlotRows(el('div'));
process.stdout.write(JSON.stringify({shown, note: list.children[1].text, asked}));''')
        self.assertEqual(out['shown'], 0)
        self.assertIn('not known yet', out['note'])
        self.assertEqual(out['asked'], [['library', {'do': 'storeList'}]])                 # asked once, through HX Edit
        none = dict(lib, storeSlots={'state': 'none', 'source': None, 'lo': None, 'hi': None, 'slots': []},
                    floorStore={'state': 'update-floor', 'words': 'Update your Floor firmware', 'shown': True})
        out = run(none, '''
const list = el('div'); storeSlotRows(list); const lite = floorTwoWays(null);
process.stdout.write(JSON.stringify({words: list.children[0].children[1].text, lite: lite.map(b => b.disabled)}));''')
        self.assertEqual(out['words'], 'Update your Floor firmware')
        self.assertEqual(out['lite'], [True, True])
        # a LIST through HX Edit that came back short: said in the header and under it, nothing shown from it
        short = dict(lib, storeSlots=dict(lib['storeSlots'], state='not-read', source=None, slots=[],
                                          problem='live list incomplete'))
        out = run(short, '''
const list = el('div'); const shown = storeSlotRows(list);
process.stdout.write(JSON.stringify({shown, head: list.children[0].children[0].text, note: list.children[1].text}));''')
        self.assertEqual(out['shown'], 0)
        self.assertEqual(out['head'], 'Full store · Model 1 to 128 · not read yet · live list incomplete')
        self.assertIn('could not be used (live list incomplete)', out['note'])
        # a Floor without a store: no store rows at all
        out = run(dict(lib, floorStore=dict(lib['floorStore'], shown=False)), '''
const list = el('div'); const shown = storeSlotRows(list);
process.stdout.write(JSON.stringify({shown, children: list.children.length, asked}));''')
        self.assertEqual((out['shown'], out['children'], out['asked']), (0, 0, []))
