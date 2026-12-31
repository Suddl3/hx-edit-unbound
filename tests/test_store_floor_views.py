"""On a Floor whose capture store holds its captures, the "on the Floor" views read the store, not the User IR slots:
the Captures drawer, the library's "On the Floor" filter, a capture's "On the Floor" line and each version's row (its
own store file at its own Model number). IR-slot builds keep what they had. No device, no HX Edit."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import nam_library  # noqa: E402
from nam_library import Library  # noqa: E402
from test_focus_view import NODE, run_js  # noqa: E402
from test_lite_store_library import add  # noqa: E402


def page():
    return (ROOT / 'workbench.html').read_text(encoding='utf-8')


def js(expression):
    # (non-ASCII words come back as \\u escapes: the console's code page cannot garble them)
    return json.loads(run_js(['workbench_layout.js'], f'JSON.stringify({expression}).replace(/[\\u007f-\\uffff]/g, '
                             "c => '\\\\u' + c.charCodeAt(0).toString(16).padStart(4, '0'))"))


class LibraryRowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a = add(self.library, 1)

    def row(self, **records):
        entries = self.library._read()
        entries[self.a].update(records)
        self.library._write(entries)
        return nam_library.library_row(self.a, self.library.entries()[self.a], lite_store=True)

    def test_a_capture_in_the_store_is_on_the_floor_with_its_model_number_per_version(self):
        row = self.row(floorStore={'state': 'on-floor', 'idx': 4},
                       floorLite={'original': {'state': 'on-floor', 'idx': 3, 'cid': '00' * 16},
                                  'light14': {'state': 'on-floor', 'idx': 8, 'cid': '01' * 16}})
        self.assertTrue(row['onFloor'])
        self.assertEqual(row['floorModels'], {'full': 4, 'original': 3, 'light14': 8})

    def test_waiting_or_absent_records_are_not_on_the_floor(self):
        row = self.row(floorLite={'light16': {'state': 'pending', 'queued': 'send'}})
        self.assertFalse(row['onFloor'])
        self.assertEqual(row['floorModels'], {})

    def test_an_ir_slot_is_on_the_floor_as_before(self):
        entries = self.library.entries()
        entries[self.a]['irSlots'] = [12]
        row = nam_library.library_row(self.a, entries[self.a])
        self.assertTrue(row['onFloor'])


@unittest.skipUnless(NODE, 'node is not installed')
class StoreViewScriptTests(unittest.TestCase):
    SS = {'state': 'read', 'lite': True, 'lo': 1, 'hi': 128, 'used': 3, 'free': 125,
          'slots': [{'idx': 1, 'name': 'Jet', 'state': 'ok', 'id': 'a', 'kind': 1, 'variant': 'full', 'kindName': 'Full'},
                    {'idx': 3, 'name': 'Fig', 'state': 'ok', 'id': 'b', 'kind': 2, 'variant': 'original', 'kindName': 'Lite'},
                    {'idx': 8, 'name': 'Not mine', 'state': 'ok', 'id': None, 'kind': 2, 'variant': 'light14', 'kindName': 'Lighter 14'}]}
    ROWS = [{'id': 'a', 'name': 'Jet City', 'icon': 'amp_1', 'gear': 'amp'}, {'id': 'b', 'name': 'Fig', 'icon': '', 'gear': 'pedal'}]

    def test_on_the_floor_reads_the_store_records_and_the_ir_slots(self):
        found = js('[workbenchOnFloor({irSlots: [], floorModels: {full: 1}}), workbenchOnFloor({irSlots: [5]}), '
                   'workbenchOnFloor({irSlots: [], floorModels: {}}), workbenchOnFloor(null)]')
        self.assertEqual(found, [True, True, False, False])

    def test_the_drawer_lists_the_stores_captures(self):
        found = js(f'workbenchStoreCaptures({json.dumps(self.SS)}, {json.dumps(self.ROWS)})')
        self.assertTrue(found['read'])
        self.assertEqual([(c['slot'], c['name'], c['icon'], c['gear'], c['id'], c['variant']) for c in found['items']],
                         [(1, 'Jet City', 'amp_1', 'amp', 'a', 'full'), (3, 'Fig', '', 'pedal', 'b', 'original'),
                          (8, 'Not mine', '', '', None, 'light14')])

    def test_the_drawer_says_when_the_store_is_not_read(self):
        found = js('[workbenchStoreCaptures({state: "not-read", lite: true, slots: []}, []), '
                   'workbenchStoreCaptures({state: "read", slots: []}, []), workbenchStoreCaptures(null, [])]')
        self.assertEqual(found[0], {'read': False, 'items': []})
        self.assertIsNone(found[1])                 # (a Full-only store: the IR slots, as before)
        self.assertIsNone(found[2])

    def test_a_versions_row_on_a_store_floor_names_its_own_model_number_only(self):
        # one Put on Floor of the Lighter 14 version: Model 8; the Light 16 version is still only on this PC
        row = {'id': 'x', 'irSlots': [], 'versionSlots': {}, 'floorModels': {'light14': 8}}
        found = js(f'["original", "light16", "light14"].map(k => workbenchStoreVersionPlace({json.dumps(row)}, k))')
        self.assertEqual([p['text'] for p in found], ['Only on this PC', 'Only on this PC', 'On the Floor: Model 8'])
        self.assertEqual([p['models'] for p in found], [[], [], [8]])
        self.assertFalse(any(p['removable'] for p in found))     # (the store's own Remove from Floor takes it off)

    def test_the_original_row_shows_its_lite_and_its_full(self):
        row = {'id': 'x', 'irSlots': [], 'floorModels': {'original': 3, 'full': 4}}
        found = js(f'workbenchStoreVersionPlace({json.dumps(row)}, "original")')
        self.assertEqual(found['text'], 'On the Floor: Model 3 · Full: Model 4')

    def test_versions_that_share_a_number_say_number(self):
        row = {'id': 'x', 'irSlots': [], 'floorModels': {'original': 3, 'full': 3}}
        found = js(f'["original", "light16", "full"].map(k => workbenchStoreVersionPlace({json.dumps(row)}, k, true, "Number").text)')
        self.assertEqual(found, ['On the Floor: Number 3', 'Only on this PC', 'On the Floor: Number 3'])

    def test_the_version_on_the_block_is_its_own_kind_where_versions_share_a_number(self):
        row = json.dumps({'floorModels': {'original': 3, 'light16': 3, 'full': 3}})
        found = js(f'["HD2_AmpNAMLite", "HD2_AmpNAMLite16", "HD2_AmpNAMLite14", "HD2_AmpNAMA2Full", "HD2_AmpUSDoubleNrm"]'
                   f'.map(m => workbenchStoreOnBlock({row}, m, 3, true))')
        self.assertEqual(found, ['original', 'light16', None, 'full', None])
        self.assertIsNone(js(f'workbenchStoreOnBlock({row}, "HD2_AmpNAMLite", 4, true)'))
        # (a store with a number of its own per version: the one at the number, as before)
        apart = json.dumps({'floorModels': {'original': 3, 'light16': 8, 'full': 3}})
        self.assertEqual(js(f'[[3, "HD2_AmpNAMLite"], [8, "HD2_AmpNAMLite"], [3, "HD2_AmpNAMA2Full"], [8, "HD2_AmpNAMA2Full"]]'
                            f'.map(([n, m]) => workbenchStoreOnBlock({apart}, m, n))'), ['original', 'light16', 'full', None])

    def test_an_old_ir_slot_copy_is_said_as_old(self):
        row = {'id': 'x', 'irSlots': [12], 'floorModels': {}}
        found = js(f'workbenchStoreVersionPlace({json.dumps(row)}, "original")')
        self.assertEqual(found['text'], 'Only on this PC · old copy in IR slot 12 (no block plays it there)')
        self.assertEqual(found['models'], [])

    def test_the_library_cards_versions_read_the_store_too(self):
        card = (ROOT / 'library_card.html').read_text(encoding='utf-8')
        start = card.index('  let slotUsage = [], floorConnected = false;')
        snippet = card[start:card.index('  function cell(', start)]
        row = {'irSlots': [], 'versionSlots': {}, 'floorModels': {'light14': 8, 'full': 1}}
        source = ('let floorStore = {lite: true};\n' + snippet + f'\nconst c = {json.dumps(row)};\n'
                  '["original", "light16", "light14", "full"].map(k => versionPlace(c, k).text)')
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'piece.js').write_text(source, encoding='utf-8')
            found = run_js([], f'JSON.stringify(eval(require("fs").readFileSync({json.dumps(str(Path(folder, "piece.js")))}, "utf8")))'
                           '.replace(/[\\u007f-\\uffff]/g, c => "\\\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"))')
        self.assertEqual(json.loads(found), ['Only on this PC', 'Only on this PC', 'On the Floor: Model 8', 'On the Floor: Model 1'])   # (the Full: a row of its own)

    def test_the_page_reads_them(self):
        text = page()
        self.assertIn('const onFloor = row => workbenchOnFloor(row);', text)
        self.assertIn('workbenchStoreCaptures(lib && lib.storeSlots, lib && lib.rows)', text)
        self.assertIn('workbenchStoreVersionPlace(row, v.key, fullRow, storeWord())', text)
        # (a capture's "On the Floor" line says where it is in the store, not "Not on the Floor yet")
        self.assertIn("row.floorWhere && row.floorWhere !== 'Not on the Floor' ? row.floorWhere", text)


class OneSendOneVersionTests(unittest.TestCase):
    """One Put on Floor of the Lighter 14 version: the store holds that one file, at its own number; the Light 16
    version stays only on this PC (each version is a store file of its own)."""

    def test_a_lighter_send_marks_the_lighter_only(self):
        from test_lite_store_library import Listing, entry
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder, 'lib'))
            a = add(library, 1)
            cid = bytes([7]) * 16
            entries = library._read()
            entries[a]['versions'] = {'light16': {'error': 0.01}, 'light14': {'error': 0.02}}
            entries[a]['floorLite'] = {'light14': {'state': 'pending', 'queued': 'send', 'cid': cid.hex()}}
            library._write(entries)
            listed = Listing([entry(8, cid, kind=2, layers=14)])
            library.reconcile_floor_list(listed, requeue=False)
            row = nam_library.library_row(a, library.entries()[a], lite_store=True)
            self.assertEqual(row['floorModels'], {'light14': 8})
            self.assertEqual(row['floorWhere'], 'Lite 14: Model 8')     # (a store build: named by its block)


def card_piece(prelude, expression):
    """Runs the library window's own Floor helpers (slotText .. the drag code) after prelude; non-ASCII as \\u escapes."""
    card = (ROOT / 'library_card.html').read_text(encoding='utf-8')
    helpers = card[card.index('  function slotText(row) {'):card.index('  // Drag a row or tile')]
    block_on = card[card.index('  function blockOn(capture) {'):card.index('  // Where a version lives')]
    badge = (ROOT / 'engine_badge.js').read_text(encoding='utf-8')
    source = (badge + '\nconst document = {getElementById: () => true};\n' + prelude + '\n' + helpers + block_on + '\n' + expression)
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, 'piece.js').write_text(source, encoding='utf-8')
        found = run_js([], f'JSON.stringify(eval(require("fs").readFileSync({json.dumps(str(Path(folder, "piece.js")))}, "utf8")))'
                       '.replace(/[\\u007f-\\uffff]/g, c => "\\\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"))')
    return json.loads(found)


@unittest.skipUnless(NODE, 'node is not installed')
class PickerStoreTests(unittest.TestCase):
    SS = StoreViewScriptTests.SS
    ROWS = StoreViewScriptTests.ROWS

    def test_the_picker_lists_the_store_on_a_store_floor(self):
        found = js(f'workbenchPickerCaptures({json.dumps(self.SS)}, {json.dumps(self.ROWS)}, [{{slot: 12, name: "Old copy"}}])')
        self.assertEqual([c['slot'] for c in found['items']], [1, 3, 8])
        self.assertEqual((found['read'], found['count'], found['title']),
                         (True, '3', 'The NAM captures in the Floor’s capture store'))
        self.assertEqual(found['empty'], 'No capture in the Floor’s capture store yet. Put one there from the NAM library.')

    def test_not_read_is_said_not_counted(self):
        found = js('workbenchPickerCaptures({state: "not-read", lite: true, slots: []}, [], [{slot: 12, name: "Old copy"}])')
        self.assertEqual((found['read'], found['items'], found['count']), (False, [], '…'))
        self.assertEqual(found['title'], 'The Floor’s capture store is not read yet')
        self.assertIn('not read yet', found['empty'])

    def test_an_ir_slot_floor_keeps_todays_list_and_words(self):
        found = js('workbenchPickerCaptures(null, [], [{slot: 12, name: "Fig"}, {slot: 40, name: "Jet"}])')
        self.assertEqual([c['slot'] for c in found['items']], [12, 40])
        self.assertEqual((found['read'], found['count'], found['title']), (True, '2', 'The NAM captures on the Floor'))
        self.assertEqual(found['empty'], 'No capture on the Floor yet. Put one there from the NAM library.')

    def test_the_picker_uses_it(self):
        text = page()
        self.assertIn('const found = workbenchPickerCaptures(lib && lib.storeSlots, lib && lib.rows, state.captures), captures = found.items;', text)
        self.assertIn("el('b', 'num', s.found.count)", text)
        self.assertIn('nam.title = s.found.title;', text)
        self.assertNotIn("nam.title = 'The NAM captures on the Floor';", text)
        # (a choice on a store floor is a store number: "Model 3", never "IR slot 3")
        self.assertIn("(typeof c.variant === 'string' ? ', Model ' : ', IR slot ') + c.slot", text)


@unittest.skipUnless(NODE, 'node is not installed')
class DrawerStoreTests(unittest.TestCase):
    def test_the_header_says_the_store_is_not_read(self):
        found = js('[workbenchDrawerCount(0, {read: false, items: []}), workbenchDrawerCount(3, {read: true, items: []}), '
                   'workbenchDrawerCount(5, null)]')
        self.assertEqual(found, ['store not read yet', '3 on the Floor', '5 on the Floor'])
        self.assertIn("el('span', '', workbenchDrawerCount(all.length, storeList))", page())

    def test_a_row_a_block_cannot_play_says_why(self):
        found = js('[workbenchStoreRowRefusal({slot: 4, name: "Fig", state: "damaged"}), '
                   'workbenchStoreRowRefusal({slot: 5, name: "Jet", state: "needs-resend"}), '
                   'workbenchStoreRowRefusal({slot: 6, name: "Mine", state: "ok"}), workbenchStoreRowRefusal({slot: 7, name: "Old"})]')
        self.assertEqual(found[0], 'Model 4 (Fig) is damaged in the Floor’s capture store, so no block plays it. '
                                   'Put on Floor in the NAM library sends it again.')
        self.assertEqual(found[1], 'Model 5 (Jet) holds an older copy in the Floor’s capture store, so no block plays it. '
                                   'Put on Floor in the NAM library sends it again.')
        self.assertEqual(found[2:], ['', ''])
        text = page()
        start = text.index('function storeCaptureVersion(c, model = null) {')
        self.assertIn('const refused = workbenchStoreRowRefusal(c);\n    if (refused) { toast(refused); return {slot: null, engine: null}; }',
                      text[start:start + 600])


@unittest.skipUnless(NODE, 'node is not installed')
class LibraryCardStoreTests(unittest.TestCase):
    # capture A: an old copy in IR slot 5, its original at store Model 3; the selected block plays store Model 5 (capture B)
    A = {'name': 'A', 'irSlots': [5], 'pendingSlots': [], 'versionSlots': {}, 'floorModels': {'original': 3, 'light14': 8, 'full': 4},
         'floorWhere': 'Lite: IR 5 (old: move it) · Full: Model 4 · Lite: Model 3 · Lighter 14: Model 8'}
    B = {'name': 'B', 'irSlots': [], 'pendingSlots': [], 'versionSlots': {}, 'floorModels': {'original': 5}, 'floorWhere': 'Lite: Model 5'}
    NONE = {'name': 'C', 'irSlots': [], 'pendingSlots': [], 'versionSlots': {}, 'floorModels': {}, 'floorWhere': 'Not on the Floor'}

    def run_card(self, store, expression, model='HD2_AmpNAMLite', slot=5):
        prelude = (f'let floorStore = {json.dumps(store)};\nlet blockModel = {json.dumps(model)}, blockSlot = {json.dumps(slot)};\n'
                   f'const A = {json.dumps(self.A)}, B = {json.dumps(self.B)}, C = {json.dumps(self.NONE)};')
        return card_piece(prelude, expression)

    def test_on_the_block_compares_store_numbers(self):
        found = self.run_card({'state': 'ready', 'lite': True}, '[blockOn(A), blockOn(B), blockOn(C)]')
        self.assertEqual(found, [None, 'original', None])
        self.assertEqual(self.run_card({'state': 'ready', 'lite': True}, '[blockOn(A), blockOn(B)]', slot=8), ['light14', None])

    def test_an_ir_slot_floor_keeps_the_ir_slot_mark(self):
        found = self.run_card({'state': 'unknown', 'words': ''}, '[blockOn(A), blockOn(B)]')
        self.assertEqual(found, ['original', None])

    def test_the_table_column_and_the_delete_question_on_a_store_floor(self):
        found = self.run_card({'state': 'ready', 'lite': True},
                              '[slotHeader(), floorCellText(A), floorCellText(C), tileFloorText(A), tileFloorText(C), keepWords(A), keepWords(C)]')
        self.assertEqual(found[0], 'On the Floor')
        self.assertEqual(found[1], self.A['floorWhere'])
        self.assertEqual(found[2:5], ['', 'Model 3, 4, 8', ''])
        self.assertEqual(found[5], 'It stays on the Floor in its capture store as Model 3, 4, 8, so presets that use it keep working. '
                                   'To take it off, use Remove from Floor first, or later on its Model number in the Workbench’s Floor slots.')
        self.assertEqual(found[6], '')

    def test_an_ir_slot_floor_keeps_todays_column_and_question(self):
        found = self.run_card({'state': 'unknown', 'words': ''},
                              '[slotHeader(), floorCellText(A), tileFloorText(A), tileFloorText(B), keepWords(A), keepWords(B)]')
        self.assertEqual(found, ['IR slot', '', 'IR 5', '', 'It stays on the Floor in User IR 5, so presets that use it keep working.', ''])

    def test_the_card_uses_them(self):
        card = (ROOT / 'library_card.html').read_text(encoding='utf-8')
        self.assertIn("(onFloor ? '\\n\\n' + onFloor : '')", card)
        self.assertIn('const onFloor = index < 0 ? \'\' : keepWords(rows[index]);', card)
        self.assertIn("q('th button[data-key=\"irSlots\"]').textContent = slotHeader();", card)
        self.assertIn('if (liteStore()) {', card[card.index('const installed = tr.insertCell();'):])


@unittest.skipUnless(NODE, 'node is not installed')
class LinedStoreCaptureTests(unittest.TestCase):
    """A single click lines a capture up (the Replace box); Enter replaces with it (replaceLined)."""

    def click_then_enter(self, lib, captures, item):
        text = page()
        lined_piece = text[text.index('const isLined = (block, item) =>'):text.index('// The second click on the same choice')]
        rule = text[text.index('function pickRule(block, item, how) {'):]
        rule = rule[:rule.index('\n}\n', rule.index('function replaceLined() {')) + 3]
        layout = (ROOT / 'workbench_layout.js').read_text(encoding='utf-8')
        block = {'dsp': 0, 'id': 'block3', 'model': 'HD2_AmpNAMLite', 'slot': 1}
        source = (layout + f'\nlet lined = null, replaced = null;\nconst catalog = {{models: {{}}}}, state = {{captures: {json.dumps(captures)}}};\n'
                  f'let lib = {json.dumps(lib)};\nconst block = {json.dumps(block)}, done = [];\n'
                  'const current = () => block, room = () => null, redrawPick = () => {}, choiceDouble = () => false;\n'
                  'const choiceFacts = () => ({inUse: false, full: false}), choiceKey = item => "c:" + item.capture.slot;\n'
                  'const replaceWith = (b, item) => done.push(item.capture.slot);\n'
                  'const same = (a, b) => !!a && !!b && a.dsp === b.dsp && a.id === b.id;\n'
                  + lined_piece + rule +
                  f'\npickRule(block, {{capture: {json.dumps(item)}}}, "click");\nconst box = linedItem();\nreplaceLined();\n'
                  'JSON.stringify([box && box.capture.slot, done])')
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'piece.js').write_text(source, encoding='utf-8')
            return json.loads(run_js([], f'eval(require("fs").readFileSync({json.dumps(str(Path(folder, "piece.js")))}, "utf8"))'))

    def test_a_store_only_capture_lines_up_and_enter_replaces(self):
        ss = StoreViewScriptTests.SS
        item = js(f'workbenchStoreCaptures({json.dumps(ss)}, {json.dumps(StoreViewScriptTests.ROWS)}).items[1]')
        found = self.click_then_enter({'storeSlots': ss, 'rows': StoreViewScriptTests.ROWS, 'floorStore': {'lite': True}}, [], item)
        self.assertEqual(found, [3, [3]])

    def test_an_ir_slot_floor_still_lines_up_its_ir_captures(self):
        found = self.click_then_enter({'rows': []}, [{'slot': 12, 'name': 'Fig', 'icon': '', 'gear': 'amp'}],
                                      {'slot': 12, 'name': 'Fig', 'icon': '', 'gear': 'amp'})
        self.assertEqual(found, [12, [12]])


@unittest.skipUnless(NODE, 'node is not installed')
class DrawerRowTests(unittest.TestCase):
    """A Captures drawer row's right-hand label and help: a store number on a store Floor, the IR slot elsewhere."""

    def rows(self, items):
        from test_lite_store_ui import FAKE_DOM
        text = page()
        piece = text[text.index('function libraryRow(kind, c, on) {'):text.index('function putLibrary(kind, c) {')]
        layout = (ROOT / 'workbench_layout.js').read_text(encoding='utf-8')
        badge = (ROOT / 'engine_badge.js').read_text(encoding='utf-8')
        source = (layout + badge + FAKE_DOM + 'const liftLibrary = () => {}, engineBadge = c => engineBadgeNode(c && c.variant, el);\n'
                  'const kind = {words: c => [c.name, "NAM Amp"], picture: () => el("img")};\n' + piece +
                  f'\nJSON.stringify({json.dumps(items)}.map(([c, on]) => {{ const row = libraryRow(kind, c, on); '
                  'const named = row.children[1].children[0], chip = named.children.find(n => typeof n === "object"); '
                  'return [row.children[2].text, row.title, chip ? [chip.text, chip.cls, chip.title] : null]; }))'
                  '.replace(/[\\u007f-\\uffff]/g, c => "\\\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"))')
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, 'piece.js').write_text(source, encoding='utf-8')
            return json.loads(run_js([], f'eval(require("fs").readFileSync({json.dumps(str(Path(folder, "piece.js")))}, "utf8"))'))

    def test_a_store_floor_says_model_numbers(self):
        found = self.rows([[{'slot': 2, 'name': 'Fig', 'variant': 'original', 'state': 'ok'}, False],
                           [{'slot': 5, 'name': 'Jet', 'variant': 'light14', 'state': 'damaged'}, False],
                           [{'slot': 2, 'name': 'Fig', 'variant': 'original', 'state': 'ok'}, True]])
        self.assertEqual(found[0], ['Model 2', 'Fig (Model 2 in the Floor’s capture store)', ['A2', 'eng eng-original', 'Plays in a NAM A2 Lite block']])
        self.assertEqual(found[1][:2], ['Model 5', 'Jet (Model 5 in the Floor’s capture store)\nModel 5 (Jet) is damaged in the '
                                    'Floor’s capture store, so no block plays it. Put on Floor in the NAM library sends it again.'])
        self.assertEqual(found[2][0], 'in use')
        self.assertEqual(found[1][2][0], 'L14')
        self.assertNotIn('slot', ' '.join(t + ' ' + title for t, title, _ in found))

    def test_an_ir_slot_floor_keeps_slot_numbers(self):
        found = self.rows([[{'slot': 12, 'name': 'Fig'}, False], [{'slot': 12, 'name': 'Fig'}, True]])
        self.assertEqual(found, [['slot 12', 'Fig (IR slot 12)', None], ['in use', 'Fig (IR slot 12)', None]])   # (no badge)


@unittest.skipUnless(NODE, 'node is not installed')
class FloorSlotsHeadTests(unittest.TestCase):
    def test_the_floor_slots_page_names_the_store_it_has(self):
        found = js('[workbenchFloorSlotsHead({state: "read", lite: true}), workbenchFloorSlotsHead({state: "not-read", lite: true}), '
                   'workbenchFloorSlotsHead({state: "read", lite: false}), workbenchFloorSlotsHead(null)]')
        self.assertEqual(found[:2], ['What is in the Floor’s capture store, and any old Lite captures still in its User IR slots'] * 2)
        self.assertEqual(found[2:], ['What is in each of the Floor’s 128 User IR slots and its Full store'] * 2)
        text = page()
        self.assertEqual(text.count("$('vhead').querySelector('.sub').textContent = workbenchFloorSlotsHead(ss);"), 3)
        self.assertNotIn('128 User IR slots and its Full store', text)


if __name__ == '__main__':
    unittest.main()
