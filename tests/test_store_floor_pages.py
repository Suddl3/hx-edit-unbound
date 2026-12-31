"""The Workbench and the library window on a Floor whose capture store holds its Lite captures: the Floor slots page,
the import through HX Edit's IR list, the Captures drawer and picker rows, the block panel and a capture's page. Floors
without that store keep their IR-slot pages. No Floor, no HX Edit: the pages' own code in node with stand-ins."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_firmware  # noqa: E402
from test_focus_view import NODE, run_js  # noqa: E402
import test_lite_store_ui  # noqa: E402
from test_lite_store_ui import FAKE_DOM  # noqa: E402


def page():
    return (ROOT / 'workbench.html').read_text(encoding='utf-8')


def js(expression, prelude=''):
    """The layout helpers (and prelude) in node; non-ASCII comes back as \\u escapes (the console's code page)."""
    layout = (ROOT / 'workbench_layout.js').read_text(encoding='utf-8')
    source = layout + '\n' + prelude + f'\nJSON.stringify({expression}).replace(/[\\u007f-\\uffff]/g, ' \
        'c => "\\\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"))'
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, 'piece.js').write_text(source, encoding='utf-8')
        return json.loads(run_js([], f'eval(require("fs").readFileSync({json.dumps(str(Path(folder, "piece.js")))}, "utf8"))'))


def between(text, start, end):
    at = text.index(start)
    return text[at:text.index(end, at)]


SS = {'state': 'read', 'lite': True, 'lo': 1, 'hi': 128, 'used': 14, 'slots': [{'idx': n} for n in range(1, 15)]}


@unittest.skipUnless(NODE, 'node is not installed')
class FloorSlotsPageTests(unittest.TestCase):
    def test_a_store_floor_opens_on_its_store_with_old_captures_as_clean_up(self):
        found = js(f'workbenchStoreSlotPage({json.dumps(SS)}, 3, "all")')
        self.assertEqual(found['filter'], 'full')
        self.assertEqual(found['groups'], [['Capture store', [['In the store', 14, 'full']]],
                                           ['Clean-up', [['Old Lite captures in IR slots', 3, 'captures']]]])
        self.assertEqual(found['meter']['text'], '14 of 128 store numbers used')
        self.assertEqual(found['meter']['lines'], ['0 in your library \u00b7 14 only on the Floor',
                                                  '3 old Lite captures in IR slots can be cleared under Clean-up.'])
        self.assertEqual(js(f'workbenchStoreSlotPage({json.dumps(SS)}, 3, "captures").filter'), 'captures')

    def test_the_clean_up_entry_goes_once_they_are_cleared(self):
        found = js(f'workbenchStoreSlotPage({json.dumps(SS)}, 0, "captures")')
        self.assertEqual(found['filter'], 'full')
        self.assertEqual([g[0] for g in found['groups']], ['Capture store'])
        self.assertEqual(found['meter']['lines'], ['0 in your library \u00b7 14 only on the Floor'])
        for words in ('command-line', 'floor_lite_migration', 'dry-run'):
            self.assertNotIn(words, page())

    def test_other_floors_keep_their_slots_page(self):
        self.assertEqual(js('[workbenchStoreSlotPage({state: "read", lite: false, slots: []}, 3, "all"), workbenchStoreSlotPage(null, 3, "all")]'),
                         [None, None])
        text = page()
        self.assertIn("'Captures and IRs share the Floor\u2019s 128 IR slots. Who uses a slot is known only for presets opened in this editor.'", text)
        self.assertIn("' of 128 slots used'", text)

    def test_the_page_uses_it(self):
        text = between(page(), 'function drawFloorSlots() {', '\n}\n')
        self.assertIn('const storePage = workbenchStoreSlotPage(ss, rows.filter(shows.captures).length, slotFilter);', text)
        self.assertIn('if (storePage) slotFilter = storePage.filter;', text)
        self.assertIn("meter.append(el('b', '', m.text), bar, ...m.lines.map(line => el('span', '', line)));", text)


class StoreImportTests(unittest.TestCase):
    STORE = floor_firmware.FloorFirmware(source='floor', store=SimpleNamespace(lite=True))
    FULL_ONLY = floor_firmware.FloorFirmware(source='floor', store=SimpleNamespace(lite=False))

    def test_a_nam_through_hx_edits_ir_import_is_refused_on_a_store_floor(self):
        with self.assertRaises(ValueError) as said:
            floor_firmware.refuse_store_import(self.STORE, ['C:/x/a.wav', 'C:/x/Fig.NAM'])
        self.assertEqual(str(said.exception), 'This Floor plays captures from its store: add the file to the NAM library, '
                                              'then drag it onto a NAM block or use Put on Floor.')

    def test_other_floors_and_plain_irs_import_as_before(self):
        for firmware in (self.FULL_ONLY, floor_firmware.FloorFirmware(), None):
            floor_firmware.refuse_store_import(firmware, ['C:/x/Fig.nam'])
        floor_firmware.refuse_store_import(self.STORE, ['C:/x/a.wav'])

    def test_the_launcher_refuses_before_it_converts_or_adds(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        branch = between(launcher, "if payload['type'] == 'convert':", "elif payload['type'] == 'stageTone':")
        refuse = branch.index("floor_firmware.refuse_store_import(FLOOR_SEEN, payload['files'])")
        self.assertLess(refuse, branch.index('choose_and_train('))
        self.assertLess(refuse, branch.index('convert_batch('))
        self.assertLess(refuse, branch.index('library.add('))


@unittest.skipUnless(NODE, 'node is not installed')
class StoreRowWordsTests(unittest.TestCase):
    def test_a_full_click_says_how_to_play_it(self):
        self.assertEqual(js('workbenchFullCaptureWords({name: "Fig", slot: 4})'),
                         'Fig is a NAM Full capture (Model 4). Drag it onto a \u201c+\u201d of path 1 (path 2 empty, one Full per preset) or onto a NAM A2 Full block.')
        self.assertIn("toast(c.variant === 'full' ? workbenchFullCaptureWords(c) : ", page())

    def test_each_store_row_names_its_block(self):
        found = js('["full", "original", "light16", "light14", "pedal"].map(v => workbenchStoreKindWords("NAM Amp", {variant: v}))'
                   '.concat([workbenchStoreKindWords("NAM Amp", {slot: 12})])')
        self.assertEqual(found, ['NAM Amp \u00b7 Full', 'NAM Amp \u00b7 A2 Lite', 'NAM Amp \u00b7 Lite 16', 'NAM Amp \u00b7 Lite 14',
                                 'NAM Amp \u00b7 Pedal', 'NAM Amp'])
        self.assertIn("words: c => [c.name || (c.variant ? 'Model ' : 'IR slot ') + c.slot, workbenchStoreKindWords(namKind(c), c)],", page())

    def choices(self, items):
        piece = between(page(), 'function choiceFacts(block, space, item) {', '\nconst choiceKey')
        prelude = ('const isNam = () => true, costOf = () => 0, captureKey = () => "", admitOf = () => 0, captureUrls = () => [];\n'
                   'const catalog = {nam: ["HD2_AmpNAMLite"], models: {}, loads: {}}, NAM_TINT = [1, 2, 3], namKind = () => "NAM Amp";\n'
                   'const lib = null, state = {blocks: [], selected: null}, same = (a, b) => !!a && !!b && a.dsp === b.dsp && a.id === b.id;\n' + piece)
        return js(f'{json.dumps(items)}.map(c => {{ const f = choiceFacts({{dsp: 0, slot: 99}}, null, {{capture: c}}); return [f.name, f.mark, f.words]; }})',
                  prelude)

    def test_the_picker_tells_two_captures_of_one_name_apart(self):
        found = self.choices([{'slot': 3, 'name': 'Fig', 'variant': 'original'}, {'slot': 4, 'name': 'Fig', 'variant': 'full'}])
        self.assertEqual(found, [['Fig \u00b7 A2 Lite', 'Model 3', 'Fig (NAM Amp \u00b7 A2 Lite, Model 3)'],
                                 ['Fig \u00b7 Full', 'Model 4', 'Fig (NAM Amp \u00b7 Full, Model 4): This Floor\u2019s firmware has no NAM A2 Full block']])

    def test_an_ir_slot_floors_picker_is_as_before(self):
        self.assertEqual(self.choices([{'slot': 12, 'name': 'Fig', 'gear': 'amp'}]), [['Fig', 'slot 12', 'Fig (NAM Amp, IR slot 12)']])


@unittest.skipUnless(NODE, 'node is not installed')
class BlockPanelTests(unittest.TestCase):
    def test_the_capture_on_a_block_is_its_store_number(self):
        found = js('[workbenchCaptureOnBlock(3, {slot: 3, name: "Fig", id: "a", gear: "amp", variant: "original"}, "NAM Amp", true), '
                   'workbenchCaptureOnBlock(5, {slot: 5, name: "Model 5", icon: ""}, "NAM Other", true), '
                   'workbenchCaptureOnBlock(8, {slot: 8, name: "Other", id: null, gear: "", variant: "full"}, "NAM Other", true)]')
        self.assertEqual(found, [{'num': 'Model 3', 'sub': 'NAM Amp \u00b7 A2 Lite'}, {'num': 'Model 5', 'sub': 'Not in the NAM library'},
                                 {'num': 'Model 8', 'sub': 'Not in the NAM library'}])

    def test_an_ir_slot_floor_keeps_its_slot(self):
        found = js('[workbenchCaptureOnBlock(3, {slot: 3, name: "Fig", gear: "amp"}, "NAM Amp", false), '
                   'workbenchCaptureOnBlock(3, {slot: 3, name: "IR slot 3", icon: ""}, "NAM Other", false)]')
        self.assertEqual(found, [{'num': 'IR slot 3', 'sub': 'NAM Amp'}, {'num': 'IR slot 3', 'sub': 'Not in the NAM library'}])
        panel = between(page(), 'function capturePanel(block) {', '\n}\n')
        self.assertIn("h.append(el('span', 'num', on.num))", panel)
        self.assertNotIn("'IR slot ' + block.slot", panel)


@unittest.skipUnless(NODE, 'node is not installed')
class OnTheFloorOnceTests(unittest.TestCase):
    WHERE = 'Full: Model 4 \u00b7 Lite: Model 3'

    def floor_actions(self, store):
        text = page()
        piece = text[text.index('function libFloorActions(row) {'):text.index('// A NAM Full capture on the Floor')]
        status = {'navigation': True, 'can_install': True, 'can_audition': True, 'busy': False, 'trial': None}
        prelude = (FAKE_DOM + 'let asked128 = "", levelSession = "open";\nconst ask = () => {}, ask128 = () => {}, confirmBox = async () => false;\n'
                   'function storeShown() { return !!(lib && lib.floorStore && lib.floorStore.shown === true); }\n'
                   f'let lib = {json.dumps({} if store is None else {"floorStore": store})};\nlet floorStatus = {json.dumps(status)};\n' + piece +
                   f'\nlibFloorActions({json.dumps({"id": "x", "irSlots": [], "floorWhere": self.WHERE})});\n')
        return js('made.map(n => n.text || "")', prelude)

    def test_the_section_does_not_repeat_the_field_on_a_store_floor(self):
        self.assertNotIn(self.WHERE, self.floor_actions({'state': 'ready', 'lite': True, 'variants': {}, 'shown': True}))
        # (an IR-slot Floor with a store: its section line as before; one without a store has no store to say where in)
        self.assertIn(self.WHERE, self.floor_actions({'state': 'ready', 'words': '', 'shown': True}))
        self.assertNotIn(self.WHERE, self.floor_actions({'state': 'no-store', 'words': '', 'shown': False}))
        self.assertNotIn(self.WHERE, self.floor_actions(None))

    def test_put_on_floor_says_only_what_is_waiting(self):
        # (a store Floor: no section-wide Put on Floor; each version row says what is waiting: test_store_version_names)
        self.assertIn("if (!storeShown() || (lib && lib.floorStore && lib.floorStore.lite)) return el('div');", page())
        self.assertIn("note(heldText || 'Waiting to go to the Floor.');", page())


class VersionRowLayoutTests(unittest.TestCase):
    """At a narrow width the version rows keep the name and its blocks readable (checked in Chrome at 420 px: see the
    report); here the structure that keeps them so."""

    def test_the_workbench_puts_the_full_dsp_under_the_name(self):
        text = page()
        self.assertIn("if (fullDsp) words.append(el('small', 'vfull', (v.key === 'full' ? '' : 'As a Full: ') + fullDsp));", text)
        self.assertNotIn("right.append(el('br'), el('small', '', 'as a Full: ' + fullDsp))", text)
        self.assertIn('max-width: 11em; } .ver em small { display: block; }', text)

    def test_the_library_window_puts_the_blocks_on_the_wide_line(self):
        card = (ROOT / 'library_card.html').read_text(encoding='utf-8')
        self.assertIn("row.append(def, cell('vname', name), meta,", card)
        self.assertIn("placeCell = cell('vplace', ...badges, versionBlock(key, capture) + ' \\u00b7 ' + place.text)", card)
        self.assertIn('  .vplace { grid-area: place; color: #8f8f8f; font-size: 11.5px; }', card)


@unittest.skipUnless(NODE, 'node is not installed')
class EngineBadgeTests(unittest.TestCase):
    """One badge per block a stored copy plays in (engine_badge.js), in every store list of the Workbench and the library
    window; nothing for an IR or a capture in a User IR slot."""

    def badges(self, expression):
        source = (ROOT / 'engine_badge.js').read_text(encoding='utf-8')
        return json.loads(run_js([], f'(() => {{ {source}\nreturn JSON.stringify({expression}); }})()'))

    def test_each_block_has_its_own_badge(self):
        found = self.badges('["full", "original", "light16", "light14", "pedal", "", null, undefined].map(engineBadgeFacts)')
        self.assertEqual(found[:5], [{'key': 'full', 'text': 'Full', 'block': 'NAM A2 Full', 'title': 'Plays in a NAM A2 Full block'},
                                     {'key': 'original', 'text': 'A2', 'block': 'NAM A2 Lite', 'title': 'Plays in a NAM A2 Lite block'},
                                     {'key': 'light16', 'text': 'L16', 'block': 'NAM Lite 16', 'title': 'Plays in a NAM Lite 16 block'},
                                     {'key': 'light14', 'text': 'L14', 'block': 'NAM Lite 14', 'title': 'Plays in a NAM Lite 14 block'},
                                     {'key': 'pedal', 'text': 'Pedal', 'block': 'NAM Pedal', 'title': 'Plays in a NAM Pedal block'}])
        self.assertEqual(found[5:], [None, None, None])
        css = (ROOT / 'engine_badge.js').read_text(encoding='utf-8')
        colours = [css[css.index(f'.eng-{key} {{ background: '):].split(';')[0].split(': ')[1] for key in ('full', 'original', 'light16', 'light14', 'pedal')]
        self.assertEqual(len(set(colours)), 5)

    def test_a_captures_stored_copies_in_order_and_the_node(self):
        self.assertEqual(self.badges('engineBadgeKeys({light14: 8, full: 4, original: 3, pedal: "x"})'), ['original', 'light14', 'full'])
        node = self.badges('(() => { const n = engineBadgeNode("light16", (tag, cls, text) => ({tag, cls, text, attrs: {}, '
                           'setAttribute(k, v) { this.attrs[k] = v; }})); return [n.tag, n.cls, n.text, n.title, n.attrs]; })()')
        self.assertEqual(node, ['i', 'eng eng-light16', 'L16', 'Plays in a NAM Lite 16 block', {'aria-label': 'Plays in a NAM Lite 16 block'}])
        self.assertIsNone(self.badges('engineBadgeNode("ir", () => ({}))'))

    def test_every_list_uses_it(self):
        text = page()
        self.assertIn('<script src="engine_badge.js"></script>', text)
        self.assertIn('const engineBadge = c => engineBadgeNode(c && c.variant, el);\nengineBadgeStyle(document);', text)
        for start, end, call in (
                ('function libraryRow(kind, c, on) {', '\n}\n', 'badge = engineBadge(c)'),                     # Captures drawer
                ('function pickChoice(block, s, item, shape) {', '\n}\n', 'engineBadge(item.capture)'),        # block picker
                ('function capturePanel(block) {', '\n}\n', 'badge = engineBadge(taken)'),                     # block panel
                ('function storeSlotRows(list) {', '\n}\n', "slot && ss.lite ? badged('b', '', slot.name || 'A capture with no name', [engineBadgeNode(slot.variant, el)]"),              # the store list
                ('function libSide(row) {', '\n}\n', 'floor.prepend(...storeBadges(row))'),                    # "On the Floor"
                ('function libVersions(row) {', '\n}\n', "engineBadgeNodeAt(v.key, Number.isInteger(models[v.key]), el)")):  # version rows
            self.assertIn(call, between(text, start, end), start)
        self.assertEqual(text.count("badged('b', '', row.name, libCardBadges(row))"), 1)          # the library's list (a card's badges have a line of their own)
        self.assertIn("...(versions.length ? [strip] : []), name,", text)                          # the library's cards: badges, then the name
        self.assertIn('function storeBadges(row) { return liteSlotPage() ? engineBadgeKeys(row && row.floorModels).map(key => engineBadgeNode(key, el)) : []; }', text)
        card = (ROOT / 'library_card.html').read_text(encoding='utf-8')
        self.assertIn('\n$engineBadge\n', card)
        self.assertIn("tile.append(picture, ...(versions.length ? [badges] : []), label, meta);", card)   # tiles
        self.assertIn("name.append(...storeBadges(row), row.name);", card)                        # table
        self.assertIn("[engineBadgeNodeAt(key, Number.isInteger(capture?.floorModels?.[key]), badgeEl)]", card)   # version rows
        self.assertIn("const storeBadges = row => liteStore() ? engineBadgeVersions(row, floorStore.state === 'ready').map(b => engineBadgeNodeAt(b.key, b.onFloor, badgeEl)) : [];", card)
        self.assertIn("engineBadge=badges", (ROOT / 'nam_library.py').read_text(encoding='utf-8'))
        self.assertIn("'engine_badge.js'", (ROOT / 'build-windows.py').read_text(encoding='utf-8'))

    def test_the_library_window_page_has_it_inline(self):
        import nam_library
        html = nam_library.render_library({})
        self.assertIn('function engineBadgeNode(variant, make, onlyHere = false)', html)
        self.assertNotIn('$engineBadge', html)


class MacStoreImportTests(unittest.TestCase):
    """The macOS launcher refuses the same way (its module needs macOS to import: its function is run on its own)."""

    def refuse(self):
        import ast
        source = (ROOT / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        tree = ast.parse(source)
        found = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'refuse_floor_store_import')
        space = {}
        exec(compile(ast.Module(body=[found], type_ignores=[]), 'macos', 'exec'), space)
        return space['refuse_floor_store_import'], source

    def test_a_store_floor_refuses_a_nam_before_it_converts(self):
        refuse, source = self.refuse()
        with self.assertRaises(ValueError) as said:
            refuse(StoreImportTests.STORE, ['/x/Fig.nam'])
        self.assertEqual(str(said.exception), floor_firmware.STORE_IMPORT_REFUSAL)
        branch = between(source, "if kind == 'convert':", "elif kind == 'stageTone':")
        self.assertLess(branch.index("refuse_floor_store_import(FLOOR_SEEN, payload['files'])"), branch.index('convert_batch('))

    def test_other_floors_and_no_floor_import_as_before(self):
        refuse, source = self.refuse()
        for floor in (None, StoreImportTests.FULL_ONLY, floor_firmware.FloorFirmware()):
            refuse(floor, ['/x/Fig.nam'])
        refuse(StoreImportTests.STORE, ['/x/a.wav'])
        self.assertIn('\nFLOOR_SEEN = None\n', source)


@unittest.skipUnless(NODE, 'node is not installed')
class NoSlotMatchTests(unittest.TestCase):
    def test_the_store_not_read_yet_is_said_alone(self):
        found = js('[workbenchNoSlotMatch(0, "full", {state: "not-read", lite: true}), workbenchNoSlotMatch(0, "full", {state: "none"}), '
                   'workbenchNoSlotMatch(0, "full", {state: "read", lite: true}), workbenchNoSlotMatch(0, "captures", {state: "not-read"}), '
                   'workbenchNoSlotMatch(2, "full", {state: "read"}), workbenchNoSlotMatch(0, "all", null), workbenchNoSlotMatch(0, "free", null)]')
        self.assertEqual(found, [False, False, True, True, False, False, False])
        self.assertIn("if (workbenchNoSlotMatch(shown, slotFilter, ss)) list.append(el('p', 'note2', 'No slot matches.'));", page())


@unittest.skipUnless(NODE, 'node is not installed')
class StoreListViewTests(unittest.TestCase):
    """The Floor slots page's store list on a store Floor: Model numbers, no preview strip, a store number's side."""
    SS = {'state': 'read', 'lite': True, 'lo': 1, 'hi': 4, 'used': 2, 'free': 2, 'source': 'live',
          'slots': [{'idx': 2, 'name': 'Fig', 'state': 'ok', 'id': 'a', 'kind': 2, 'variant': 'original', 'kindName': 'Lite'},
                    {'idx': 3, 'name': 'Jet', 'state': 'ok', 'id': None, 'kind': 2, 'variant': 'light14', 'kindName': 'Lighter 14'}]}

    def test_the_store_list_view(self):
        page_ = js(f'workbenchStoreSlotPage({json.dumps(self.SS)}, 2, "full")')
        found = js(f'[workbenchStoreListView({json.dumps(page_)}, "full", {json.dumps(self.SS)}, null), '
                   f'workbenchStoreListView({json.dumps(page_)}, "full", {json.dumps(self.SS)}, 4), '
                   f'workbenchStoreListView({json.dumps(page_)}, "full", {{state: "not-read", lite: true}}, 2), '
                   f'workbenchStoreListView({json.dumps(page_)}, "captures", {json.dumps(self.SS)}, 3), '
                   f'workbenchStoreListView(null, "all", null, 7)]')
        self.assertEqual(found[0], {'store': True, 'number': 'Model', 'use': 'State', 'preview': False, 'selected': 2})
        self.assertEqual(found[1]['selected'], 4)                  # (a number picked stays picked, empty or not)
        self.assertIsNone(found[2]['selected'])                    # (not read: nothing to show yet)
        self.assertEqual(found[3], {'store': False, 'number': 'Slot', 'use': 'Used by', 'preview': True, 'selected': 3})
        self.assertEqual(found[4], {'store': False, 'number': 'Slot', 'use': 'Used by', 'preview': True, 'selected': 7})
        text = between(page(), 'function drawFloorSlots() {', '\n}\n')
        # (the heading's first cell is the select-all box, test_floor_slots_select_all)
        self.assertIn("header.append(listView.store ? el('span', '', '') : all);\n  for (const w of [listView.number, '', 'Name', 'Kind', listView.use, '']) header.append(el('span', '', w));", text)
        self.assertIn("replaceWith(listView.preview ? preview128() : el('div', 'pv128'))", text)
        self.assertIn("replaceWith(storeSelected !== null ? storeSide(storeSelected) : storeEmptySide(ss))", text)

    def run_rows(self, code):
        text = page()
        piece = text[text.index('function floorTwoWays(libRow)'):text.index('function drawFloorSlots() {')]
        badged = between(text, 'function badged(tag, cls, name, badges)', '\n')
        prelude = (FAKE_DOM + (ROOT / 'engine_badge.js').read_text(encoding='utf-8').replace("'use strict';", '') +
                   '\nconst image = () => el("img"), captureUrls = () => [], drawLibrary = () => {}, ask = () => {};\n'
                   'let slotQuery = "", storeSelected = null, storeAsked = false, levelSession = "open";\n'
                   'function storeShown() { return !!(lib && lib.floorStore && lib.floorStore.shown === true); }\n'
                   'let floorStatus = {navigation: true, can_install: true, busy: false};\n'
                   'const storeHeld = () => null;\n' + badged + '\n' +
                   f'let lib = {json.dumps({"rows": [{"id": "a", "floorWhere": "Lite: Model 2"}], "floorStore": {"state": "ready", "lite": True, "live": True, "shown": True, "variants": {}}, "storeSlots": self.SS})};\n'
                   + piece)
        return js(code, prelude)

    def texts(self):
        return ('const all = n => [n.text || "", ...(n.children || []).flatMap(c => typeof c === "object" ? all(c) : [String(c)])];\n')

    def test_the_kind_column_names_the_block_as_its_badge(self):
        found = self.run_rows('(() => { const list = el("div"); storeSlotRows(list); '
                              'return made.filter(n => n.cls === "kind").map(n => n.children.filter(c => typeof c === "string")); })()')
        self.assertEqual([k for k in found if k], [['NAM A2 Lite'], ['NAM Lite 14']])

    def test_a_store_numbers_side_has_its_badge_and_no_clear(self):
        found = self.run_rows('(() => { const side = storeSide(3); const b = made.filter(n => n.tag === "button").map(n => n.text); '
                              'const chip = made.find(n => n.cls === "eng eng-light14"); '
                              'return [b, chip && chip.text, made.filter(n => n.tag === "b").map(n => n.text)]; })()')
        buttons, chip, bold = found
        self.assertFalse(any('Clear' in b for b in buttons))
        self.assertEqual(chip, 'L14')
        self.assertIn('A NAM Lite 14 capture, in the Floor’s capture store', bold)


@unittest.skipUnless(NODE, 'node is not installed')
class StoreMeterTests(unittest.TestCase):
    def test_the_meter_counts_the_store_only(self):
        ss = dict(SS, slots=[{'idx': n, 'id': 'c%d' % n if n <= 3 else None} for n in range(1, 15)])
        found = js(f'[workbenchStoreMeterLines({json.dumps(ss)}, 10, "Floor slots \\u2192 Clean-up"), '
                   f'workbenchStoreMeterLines({json.dumps(ss)}, 0, "Clean-up"), '
                   'workbenchStoreMeterLines({state: "not-read", lite: true, lo: 1, hi: 128}, 1, "Clean-up"), '
                   'workbenchStoreMeterLines({state: "read", lite: false, slots: []}, 4, "Clean-up")]')
        self.assertEqual(found[0]['text'], '14 of 128 store numbers used')
        self.assertEqual(found[0]['lines'], ['3 in your library · 11 only on the Floor',
                                             '10 old Lite captures in IR slots can be cleared under Floor slots → Clean-up.'])
        self.assertEqual(found[1]['lines'], ['3 in your library · 11 only on the Floor'])
        self.assertEqual((found[2]['text'], found[2]['lines']),
                         ('Capture store not read yet', ['1 old Lite capture in IR slots can be cleared under Clean-up.']))
        self.assertIsNone(found[3])                                  # (other Floors: their IR-slot meter)
        text = page()
        self.assertIn("const said = workbenchStoreMeterLines(lib.storeSlots, slotCount.captures, 'Floor slots → Clean-up');", text)
        self.assertNotIn('IRs use the IR slots', text)
        self.assertIn("'Captures and IRs share the Floor’s 128 IR slots.'", text)

    def test_captures_from_another_pc_are_counted_beside_on_the_floor(self):
        # (a tester with two computers, 2026-12-29: "On the Floor 0" with 60 captures there)
        ss = dict(SS, slots=[{'idx': n, 'id': 'c%d' % n if n <= 2 else None} for n in range(1, 61)])
        self.assertEqual(js(f'[workbenchStoreElsewhere({json.dumps(ss)}), workbenchStoreElsewhere({json.dumps(dict(ss, state="not-read"))}), '
                            'workbenchStoreElsewhere(null)]'), [58, 0, 0])
        self.assertIn("fr('Only on the Floor', elsewhere,", page())

    def test_the_library_is_drawn_again_when_the_link_is_ready(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('on_store_live.append(library_changed)', launcher)
        ready = launcher[launcher.index('live_store.note(payload)'):]
        self.assertLess(ready.index("payload.get('event') in ('ready', 'unavailable')"), ready.index('for step in on_store_live:'))

    def test_badges_go_in_one_order_everywhere(self):
        source = (ROOT / 'engine_badge.js').read_text(encoding='utf-8')
        found = json.loads(run_js([], f'(() => {{ {source}\nreturn JSON.stringify([engineBadgeKeys({{full: 4, original: 3}}), '
                                      'engineBadgeKeys({full: 2, original: 3, light14: 9}), engineBadgeOrder(["original", "full"], {full: 4, original: 3}), '
                                      'engineBadgeOrder(["original", "full"], {full: 4}), engineBadgeOrder(["light16"], {})]); })()'))
        # (one order everywhere, whatever the store numbers: A2, L16, L14, Pedal, Full)
        self.assertEqual(found, [['original', 'full'], ['original', 'light14', 'full'], ['original', 'full'], ['original', 'full'], ['light16']])
        self.assertIn("engineBadgeOrder(listed.map(v => v.key), models)", page())         # (the version rows: one row a version)
        self.assertIn("const storeVersionKeys = capture => engineBadgeVersions(capture, floorStore.state === 'ready').map(b => b.key);",
                      (ROOT / 'library_card.html').read_text(encoding='utf-8'))      # (the library window's rows and cards)


if __name__ == '__main__':
    unittest.main()


@unittest.skipUnless(NODE, 'node is not installed')
class LibraryCardLayoutTests(unittest.TestCase):
    """The library's picture cards: the version badges have a line of their own, so the name has the card's whole width."""

    def cards(self, row, store=True):
        text = page()
        piece = text[text.index("list = el('div', 'cg5');"):text.index("\n  } else {\n    list = el('div', 'lrows');")]
        prelude = (FAKE_DOM + (ROOT / 'engine_badge.js').read_text(encoding='utf-8').replace("'use strict';", '') +
                   '\nconst image = () => el("img"), libPicture = () => "", storeModelsWords = () => "Model 8, 9", libFromWords = () => "file", '
                   'libCardPill = () => "", drawLibrary = () => {}, libSelected = null, libPicked = new Set(), libPick = () => {}, rows = [' + json.dumps(row) + '];\n'
                   f'const liteSlotPage = () => {json.dumps(store)}, libFloorFull = () => false;\n' + between(text, 'function libCardBadges(row)', '\n') +
                   '\n' + between(text, 'function badged(tag, cls, name, badges)', '\n') + '\nfunction build() { let list;\n' + piece + '\nreturn list; }\n')
        return js('(() => { const card = build().children[0]; '
                  'const tree = n => typeof n === "string" ? n : {tag: n.tag, cls: n.cls || "", text: n.text || "", title: n.title, kids: n.children.map(tree)}; '
                  'return card.children.map(tree); })()', prelude)

    def test_the_badges_are_not_in_the_name_line(self):
        found = self.cards({'id': 'a', 'name': 'Fender Super Reverb', 'gearLabel': 'Amp + cab', 'floorModels': {'original': 8},
                            'versions': [{'key': 'light16'}]})
        kids = [(k['tag'], k['cls']) for k in found]
        self.assertEqual(kids[-3:], [('span', 'engs'), ('b', ''), ('small', '')])      # picture, badges, name, kind: three lines
        strip, name = found[-3], found[-2]
        self.assertEqual([c['text'] for c in strip['kids']], ['A2', 'L16'])
        self.assertEqual((name['text'], name['title'], name['kids']), ('Fender Super Reverb', 'Fender Super Reverb', []))
        self.assertNotIn('eng-pc', strip['kids'][0]['cls']); self.assertIn('eng-pc', strip['kids'][1]['cls'])                                # (only on this PC: dimmed)

    def test_no_badges_no_strip(self):
        found = self.cards({'id': 'a', 'name': 'Fig', 'floorModels': {}}, store=False)
        self.assertEqual([(k['tag'], k['cls']) for k in found[-2:]], [('b', ''), ('small', '')])
        self.assertNotIn('engs', [k['cls'] for k in found])
