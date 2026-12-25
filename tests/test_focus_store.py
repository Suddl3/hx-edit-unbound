"""Focus Mode (focus_view.html) on a Floor whose capture store holds its NAM captures: a NAM block's Model is a store
number there, never a User IR slot, so the page must not put an IR slot's number on a block. No editor, no device."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import focus_view  # noqa: E402
from test_focus_view import FakePane, resources  # noqa: E402

NODE = shutil.which('node')
PAGE = (ROOT / 'focus_view.html').read_text(encoding='utf-8')


def between(text, start, end):
    return text[text.index(start):text.index(end, text.index(start))]


# A stand-in for the few DOM pieces the page's picker touches (rows, headings, the title, the search box).
FAKE_DOM = r'''
function fakeEl(tag) {
  const e = {tag, children: [], hidden: false, disabled: false, className: '', _text: '', _html: '', title: '', onclick: null,
             style: {setProperty() {}, visibility: ''}, classList: {add() {}, remove() {}, toggle() {}, contains() { return false; }},
             append(...xs) { e.children.push(...xs); }, focus() {}, remove() {}, setAttribute() {},
             get firstChild() { return e.children[0]; }, get lastChild() { return e.children[e.children.length - 1]; },
             set textContent(v) { e._text = String(v); e.children = []; }, get textContent() { return e._text; },
             set innerHTML(v) { e._html = v; e.children = tag === 'button' ? [fakeEl('img'), fakeEl('span'), fakeEl('small')] : []; },
             get innerHTML() { return e._html; }, value: ''};
  return e;
}
const els = {};
const $ = id => els[id] || (els[id] = fakeEl('div'));
const document = {createElement: fakeEl, activeElement: null};
const scene = fakeEl('div');
const asked = [], toasts = [];
const ask = (name, value) => asked.push([name, value]);
const toast = text => toasts.push(text);
let block = null;
const current = () => block;
function shown() {                                     // what the picker's list shows: rows, headings, or its one line
  const rows = $('pickerRows');
  return {html: rows._html, items: rows.children.map(c => c.tag === 'h3' ? {h: c._text} : {name: c.children[1]._text, note: c.children[2]._text})};
}
function click(name) {
  const row = $('pickerRows').children.find(c => c.tag === 'button' && c.children[1]._text === name);
  if (!row) throw new Error('no row ' + name);
  row.onclick();
}
'''


def page_script():
    """The page's own functions for a block, its capture and the picker (with the store's, where it has them)."""
    which = between(PAGE, '// ---- which block, and what it is', '// ---- the look:')
    picker = between(PAGE, '// ---- the list you open on purpose', '// ---- Change look')
    store = between(PAGE, '// ---- the capture store', '// ---- which block, and what it is') if '// ---- the capture store' in PAGE else ''
    deck = between(PAGE, 'function controlsOf(block) {', '\nfunction wire(')
    return store + which + picker + deck


def run_page(scenario):
    layout = (ROOT / 'workbench_layout.js').read_text(encoding='utf-8') + (ROOT / 'generic_pictures.js').read_text(encoding='utf-8')
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder, 'run.cjs')
        script.write_text(layout + FAKE_DOM + 'let catalog, state, shownKey = \'\';\n' + page_script() + '\n'
                          + 'const result = (() => {' + scenario + '})();\nprocess.stdout.write(JSON.stringify(result));',
                          encoding='utf-8')
        done = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding='utf-8', timeout=30)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


CATALOG = '''catalog = {models: {HD2_AmpNAMLite: {name: 'NAM A2 Lite', category: 'Amp', tint: [1, 2, 3], pictures: ['lite.png'], params: [{id: 'Index', name: 'Model'}]},
                     HD2_AmpNAMPedal: {name: 'NAM Pedal', category: 'Amp', tint: [1, 2, 3], pictures: ['pedal.png'], params: [{id: 'Index', name: 'Model'}]},
                     HD2_AmpNAMLite16: {name: 'NAM Lite 16', category: 'Amp', tint: [1, 2, 3], pictures: [], params: [{id: 'Index', name: 'Model'}]},
                     HD2_AmpNAMA2Full: {name: 'NAM A2 Full', category: 'Amp', tint: [1, 2, 3], pictures: ['full.png'], params: [{id: 'Index', name: 'Model'}, {id: 'Drive', name: 'Drive'}]},
                     HD2_AmpNAMEngine: {name: 'NAM Engine', category: 'Amp', tint: [1, 2, 3], pictures: ['engine.png'], params: [{id: 'Level', name: 'Level'}]},
                     HD2_DelayTest: {name: 'Test Delay', category: 'Delay', tint: [1, 2, 3], pictures: [], params: []}},
           nam: ['HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'HD2_AmpNAMLite16'], nam_kinds: [{name: 'NAM Amp', gears: ['amp']}, {name: 'NAM Other', gears: []}],
           lists: [{name: 'Delay', tint: [1, 2, 3], folders: [{name: '', models: ['HD2_DelayTest']}]},
                   {name: 'NAM Full', tint: [1, 2, 3], folders: [{name: 'All', models: ['HD2_AmpNAMA2Full']}]}],
           captures: {pictures: ['pics/{icon}.png']}};
'''
# The Floor's User IR slots (state.captures, nam_view installedCaptures): slot 5 holds "Old Slot Five".
IR_STATE = '''state = {captures: [{slot: 5, name: 'Old Slot Five', gear: 'amp', icon: 'five'}], blocks: []};'''


@unittest.skipUnless(NODE, 'node is not installed')
class StorePickerTests(unittest.TestCase):
    """B2a: on a store build no picker row sends a User IR slot's number to a NAM block."""

    def test_an_ir_slot_build_lists_the_floors_ir_slot_captures_as_before(self):
        result = run_page(CATALOG + IR_STATE + '''
            block = {dsp: 0, id: 'block0', model: 'HD2_AmpNAMLite', slot: 5};
            openPicker('capture');
            const list = shown(); click('Old Slot Five');
            return {list, asked, name: capture(block).name};''')
        self.assertEqual(result['list']['items'], [{'h': 'NAM Amp'}, {'name': 'Old Slot Five', 'note': 'slot 5'}])
        self.assertEqual(result['asked'], [['capture', {'dsp': 0, 'id': 'block0', 'slot': 5}]])
        self.assertEqual(result['name'], 'Old Slot Five')

    def test_a_store_build_never_lists_ir_slot_captures_in_any_of_the_three_ways_in(self):
        for how in ("openPicker('capture');",                                   # the capture button
                    "openPicker('model'); pickedKind = 'NAM'; fillPicker();",    # the model picker's NAM chip
                    "openPicker('model'); $('pickerSearch').value = 'five'; fillPicker();"):   # a search
            with self.subTest(how=how):
                result = run_page(CATALOG + IR_STATE + '''
                    store = {lite: true};
                    block = {dsp: 0, id: 'block0', model: 'HD2_AmpNAMLite', slot: 5};
                    ''' + how + '''
                    const list = shown();
                    for (const row of $('pickerRows').children) if (row.onclick) row.onclick();
                    return {list, asked};''')
                self.assertNotIn('Old Slot Five', json.dumps(result['list']))
                self.assertEqual([a for a in result['asked'] if a[0] == 'capture'], [])

    def test_a_store_build_without_its_store_list_says_where_captures_are_picked(self):
        result = run_page(CATALOG + IR_STATE + '''
            store = {lite: true};
            block = {dsp: 0, id: 'block0', model: 'HD2_AmpNAMLite', slot: 5};
            openPicker('capture');
            return shown();''')
        self.assertIn('Pick captures in the Workbench’s Captures panel.', result['html'])


STORE = """store = {lite: true,
  variants: {original: {state: 'ready', words: '', blocks: ['HD2_AmpNAMLite']}, light16: {state: 'ready', words: '', blocks: ['HD2_AmpNAMLite16', 'HD2_AmpNAMLite']},
             pedal: {state: 'ready', words: '', blocks: ['HD2_AmpNAMPedal']}},
  storeSlots: {lite: true, state: 'read', slots: [
    {idx: 5, id: 'c-blue', name: 'Blue', variant: 'original', state: 'ok'}, {idx: 7, id: 'c-red', name: 'Red', variant: 'light16', state: 'ok'},
    {idx: 9, id: 'c-blue', name: 'Blue', variant: 'full', state: 'ok'}, {idx: 11, id: null, name: 'Worn', variant: 'original', state: 'damaged'}]},
  rows: [{id: 'c-blue', name: 'Blue Amp', icon: 'blue', gear: 'amp'}, {id: 'c-red', name: 'Red Amp', icon: 'red', gear: 'amp'}]};
"""
LITE = "block = {dsp: 0, id: 'block0', model: 'HD2_AmpNAMLite', slot: 5};"
FULL = "block = {dsp: 0, id: 'block1', model: 'HD2_AmpNAMA2Full', fullModel: 9};"


@unittest.skipUnless(NODE, 'node is not installed')
class StoreNamesTests(unittest.TestCase):
    """B2: on a store build Focus Mode names, pictures and offers a NAM block's capture by its store number (Model N), as
    the Workbench does (workbench_layout.js), and the NAM A2 Full shows its capture with no Model knob."""

    def test_a_lite_block_is_named_and_pictured_from_the_store_not_the_ir_slot_of_that_number(self):
        result = run_page(CATALOG + IR_STATE + STORE + LITE + """
            const named = capture(block), pics = ownPictures(block);
            block = {dsp: 0, id: 'block2', model: 'HD2_AmpNAMLite', slot: 6};
            return {named: named.name, pics, unknown: capture(block).name, knobs: controlsOf(block).map(p => p.id)};""")
        self.assertEqual(result['named'], 'Blue Amp')
        self.assertEqual(result['pics'][0], 'pics/blue.png')
        self.assertEqual(result['unknown'], 'Model 6')
        self.assertEqual(result['knobs'], [])

    def test_the_picker_lists_the_stores_captures_with_their_block_and_model_number(self):
        result = run_page(CATALOG + IR_STATE + STORE + LITE + """
            openPicker('capture');
            const list = shown(); click('Red Amp'); click('Worn');
            return {list, asked, toasts};""")
        self.assertNotIn('Old Slot Five', json.dumps(result['list']))
        names = {item['name']: item['note'] for item in result['list']['items'] if 'name' in item}
        self.assertEqual(names, {'Blue Amp': 'Model 5 \u00b7 A2 Lite', 'Red Amp': 'Model 7 \u00b7 Lite 16', 'Worn': 'Model 11 \u00b7 A2 Lite'})
        self.assertEqual(result['asked'], [['capture', {'dsp': 0, 'id': 'block0', 'slot': 7, 'engine': 'HD2_AmpNAMLite'}]])
        self.assertEqual(len(result['toasts']), 1)
        self.assertIn('Model 11', result['toasts'][0])                     # (a damaged entry: said why, nothing asked)

    def test_a_nam_lite_block_keeps_its_version_whatever_the_capture_names(self):
        """Re-check item 1: Focus Mode's picker never switches a NAM Lite block's version (that is the Version row's,
        which keeps every snapshot's amp): a Lite 16 block given an A2 Lite capture asks for it as a Lite 16."""
        result = run_page(CATALOG + IR_STATE + STORE + """
            block = {dsp: 0, id: 'block2', model: 'HD2_AmpNAMLite16', slot: 7};
            openPicker('capture'); click('Blue Amp');
            return asked;""")
        self.assertEqual(result, [['capture', {'dsp': 0, 'id': 'block2', 'slot': 5, 'engine': 'HD2_AmpNAMLite16'}]])

    def test_another_block_takes_a_store_capture_on_the_block_that_plays_it(self):
        result = run_page(CATALOG + IR_STATE + STORE + """
            block = {dsp: 0, id: 'block3', model: 'HD2_DelayTest'};
            openPicker('model'); pickedKind = 'NAM'; fillPicker(); click('Red Amp');
            return asked;""")
        self.assertEqual(result, [['capture', {'dsp': 0, 'id': 'block3', 'slot': 7, 'engine': 'HD2_AmpNAMLite16'}]])

    def test_the_full_shows_its_capture_without_a_model_knob_and_lists_only_full_captures(self):
        result = run_page(CATALOG + IR_STATE + STORE + FULL + """
            const named = capture(block), pics = ownPictures(block), knobs = controlsOf(block).map(p => p.id);
            openPicker('capture');
            const list = shown(); click('Blue Amp');
            return {named: named.name, pics, knobs, list, asked};""")
        self.assertEqual(result['named'], 'Blue Amp')
        self.assertEqual(result['pics'][0], 'pics/blue.png')
        self.assertEqual(result['knobs'], ['Drive'])
        self.assertEqual([i for i in result['list']['items'] if 'name' in i], [{'name': 'Blue Amp', 'note': 'Model 9 \u00b7 Full'}])
        self.assertEqual(result['asked'], [['set', {'dsp': 0, 'id': 'block1', 'key': 'Index', 'value': 9, 'phase': 'single'}]])

    def test_the_fulls_engine_has_no_controls_and_no_picker_on_a_store_build_only(self):
        result = run_page(CATALOG + IR_STATE + STORE + LITE + """
            const engine = {dsp: 1, id: 'block0', model: 'HD2_AmpNAMEngine'};
            const knobs = controlsOf(engine).length;
            openPicker('capture'); block = engine; fillPicker();             // (a picker left open, then the engine picked)
            const left = picking; openPicker('model');
            store.lite = false; const irKnobs = controlsOf(engine).length;
            return {knobs, left, opened: picking, irKnobs};""")
        self.assertEqual(result, {'knobs': 0, 'left': None, 'opened': None, 'irKnobs': 1})
        draw = between(PAGE, 'function drawDeck(block) {', '\n}\n')
        self.assertIn('isFullEngine(block)', draw)                             # (no bypass for it)
        self.assertIn("$('modelButton').disabled = !/^block/.test(block.id) || isFullEngine(block);", PAGE)

    def test_a_full_whose_model_is_not_read_keeps_its_capture_button(self):
        self.assertIn("$('captureButton').hidden = !taken && !storeFull(block);", PAGE)
        result = run_page(CATALOG + IR_STATE + STORE + """
            block = {dsp: 0, id: 'block1', model: 'HD2_AmpNAMA2Full', fullModel: null};
            openPicker('capture');
            return shown().items.filter(i => i.name).map(i => i.name);""")
        self.assertEqual(result, ['Blue Amp'])

    def test_a_library_change_keeps_the_controls_a_store_change_redraws_them(self):
        result = run_page("""
            const kept = [];
            shownKey = 'deck'; takeStore({lite: false}); kept.push(shownKey);          // (an IR-slot build, as at the start)
            takeStore({lite: false, rows: [{id: 'a'}]}); kept.push(shownKey);           // a library change: the deck stays
            takeStore({lite: true}); kept.push(shownKey);                               // the Full's knob may go: drawn again
            shownKey = 'deck'; takeStore({lite: true, storeSlots: {lite: true, state: 'read', slots: []}}); kept.push(shownKey);
            return kept;""")
        self.assertEqual(result, ['deck', 'deck', '', 'deck'])
        self.assertIn("else if (message.type === 'store') takeStore(message.store);", PAGE)

    def test_a_pedal_only_store_build_offers_no_ir_slot_capture_for_a_pedal_block_only_and_names_it_by_its_model(self):
        result = run_page(CATALOG + IR_STATE + """
            store = {lite: false, pedal: true};
            block = {dsp: 0, id: 'block0', model: 'HD2_AmpNAMPedal', slot: 5};
            const named = capture(block).name;
            openPicker('capture');
            const list = shown();
            for (const row of $('pickerRows').children) if (row.onclick) row.onclick();
            const lite = capture({dsp: 0, id: 'block1', model: 'HD2_AmpNAMLite', slot: 5}).name;
            const pedalAsked = asked.slice();
            block = {dsp: 0, id: 'block1', model: 'HD2_AmpNAMLite', slot: 5};         // a Lite block there: its IR slots
            openPicker('capture'); const liteList = shown(); click('Old Slot Five');
            return {named, list, asked: pedalAsked, lite, liteList, liteAsked: asked, knobs: controlsOf({model: 'HD2_AmpNAMA2Full'}).map(p => p.id)};""")
        self.assertEqual(result['named'], 'Model 5')
        self.assertNotIn('Old Slot Five', json.dumps(result['list']))
        self.assertIn('Pick captures in the Workbench\u2019s Captures panel.', result['list']['html'])
        self.assertEqual(result['asked'], [])
        self.assertEqual(result['lite'], 'Old Slot Five')                    # (its Lite blocks still play IR slots)
        self.assertIn({'name': 'Old Slot Five', 'note': 'slot 5'}, result['liteList']['items'])
        self.assertEqual(result['liteAsked'], [['capture', {'dsp': 0, 'id': 'block1', 'slot': 5}]])
        self.assertEqual(result['knobs'], ['Index', 'Drive'])                # (no Lite store: the Full keeps its knob)

    def test_a_store_build_offers_no_bare_nam_a2_full_in_the_model_picker(self):
        for lite, offered in ((True, False), (False, True)):
            with self.subTest(lite=lite):
                result = run_page(CATALOG + IR_STATE + STORE + """
                    store.lite = """ + json.dumps(lite) + """;
                    block = {dsp: 0, id: 'block3', model: 'HD2_DelayTest'};
                    openPicker('model');
                    const chips = $('pickerKinds').children.map(c => c._text);
                    $('pickerSearch').value = 'full'; fillPicker();
                    return {chips, found: shown().items.map(i => i.name)};""")
                self.assertEqual('NAM Full' in result['chips'], offered)
                self.assertEqual('NAM A2 Full' in result['found'], offered)

    def test_a_store_not_read_yet_says_so(self):
        result = run_page(CATALOG + IR_STATE + STORE + LITE + """
            store.storeSlots = {lite: true, state: 'unknown'};
            openPicker('capture');
            return shown();""")
        self.assertIn('not read yet', result['html'])

    def test_an_ir_slot_build_is_unchanged_by_a_library_view(self):
        result = run_page(CATALOG + IR_STATE + STORE + LITE + """
            store.lite = false; store.storeSlots = null;
            openPicker('capture'); click('Old Slot Five');
            return {name: capture(block).name, asked};""")
        self.assertEqual(result, {'name': 'Old Slot Five', 'asked': [['capture', {'dsp': 0, 'id': 'block0', 'slot': 5}]]})

    def test_the_page_loads_the_workbenchs_helpers_and_its_scripts_fit_together(self):
        self.assertIn('<script src="workbench_layout.js"></script>', PAGE)
        inline = PAGE[PAGE.index('<script>') + len('<script>'):PAGE.rindex('</script>')]
        names = [n for n in ('pane_controls.js', 'workbench_layout.js', 'generic_pictures.js', 'floor_packs.js') if f'<script src="{n}">' in PAGE]
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder, 'all.js')
            script.write_text('\n'.join((ROOT / n).read_text(encoding='utf-8') for n in names) + '\n' + inline, encoding='utf-8')
            done = subprocess.run([NODE, '--check', str(script)], capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)


class StoreFlagTests(unittest.TestCase):
    """The page is told whether this Floor's store holds its captures (focus_view.STORE_CAPTURES), at each start."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        kept = dict(focus_view.STORE_CAPTURES)
        self.addCleanup(lambda: focus_view.STORE_CAPTURES.update(kept))
        self.panes = []
        def factory(command, **options):
            self.panes.append(FakePane(command, **options))
            return self.panes[-1]
        self.view = focus_view.FocusView(resources(folder.name), process_factory=factory, exe='FocusView.exe')
        self.addCleanup(self.view.close)

    def wait(self, test):
        deadline = time.time() + 3
        while time.time() < deadline:
            if test():
                return True
            time.sleep(.01)
        return False

    def stores(self):
        return [json.loads(line[2:]) for line in self.panes[0].lines
                if line.startswith('P ') and json.loads(line[2:]).get('type') == 'store']

    def start(self):
        self.view.set_on(True)
        self.view.receive({'type': 'focusBounds', 'window': 4242, 'bounds': {'x': 0, 'y': 0, 'w': 1920, 'h': 954}})
        self.assertTrue(self.wait(lambda: self.panes))
        self.panes[0].say({'type': 'ready'})

    def test_a_store_build_says_so_when_the_page_is_ready(self):
        focus_view.set_store_captures(True, None)
        self.start()
        self.assertTrue(self.wait(self.stores))
        self.assertIs(self.stores()[-1]['store']['lite'], True)

    def test_the_librarys_store_goes_to_the_page_trimmed(self):
        focus_view.set_store_captures(True, None)
        self.start()
        self.view.show_store({'rows': [{'id': 'c1', 'name': 'Blue', 'icon': 'b', 'gear': 'amp', 'floorModels': {'full': 9},
                                        'notes': 'x' * 500}],
                              'storeSlots': {'lite': True, 'state': 'read', 'slots': []}, 'pictures': {'up': 'data:...'},
                              'floorStore': {'state': 'ready', 'variants': {'original': {'state': 'ready', 'words': '', 'blocks': ['HD2_AmpNAMLite']}}}})
        self.assertTrue(self.wait(lambda: any(line['store'].get('rows') for line in self.stores())))
        self.assertEqual(self.stores()[-1]['store'], {
            'lite': True, 'pedal': False, 'storeSlots': {'lite': True, 'state': 'read', 'slots': []},
            'rows': [{'id': 'c1', 'name': 'Blue', 'icon': 'b', 'gear': 'amp', 'floorModels': {'full': 9}}],
            'variants': {'original': {'state': 'ready', 'words': '', 'blocks': ['HD2_AmpNAMLite']}}})

    def test_the_launcher_gives_focus_mode_the_librarys_store(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('focus.show_store(view)', launcher)
        self.assertNotIn('workbench.show_library(library_view(', launcher)      # (each goes through show_library)

    def test_a_pedal_only_store_build_says_so_and_refuses_an_ir_slot_on_a_pedal_block(self):
        focus_view.set_store_captures(False, pedal=True)
        self.start()
        self.assertTrue(self.wait(self.stores))
        self.assertEqual({k: self.stores()[-1]['store'][k] for k in ('lite', 'pedal')}, {'lite': False, 'pedal': True})
        self.view.state = {'blocks': [{'dsp': 0, 'id': 'block0', 'model': 'HD2_AmpNAMPedal', 'slot': 2},
                                      {'dsp': 0, 'id': 'block1', 'model': 'HD2_AmpNAMLite', 'slot': 2}],
                           'captures': [{'slot': 5, 'name': 'Old Slot Five'}]}
        self.assertIsNone(self.view.checked_capture({'dsp': 0, 'id': 'block0', 'slot': 5}))
        self.assertEqual(self.view.checked_capture({'dsp': 0, 'id': 'block1', 'slot': 5}),
                         {'action': 'capture', 'dsp': 0, 'id': 'block1', 'slot': 5})        # (its Lite blocks: as before)

    def test_an_ir_slot_build_says_it_has_no_store(self):
        focus_view.set_store_captures(False)
        self.start()
        self.assertTrue(self.wait(self.stores))
        self.assertIs(self.stores()[-1]['store']['lite'], False)


class PageWiringTests(unittest.TestCase):
    def test_the_page_keeps_the_store_message(self):
        self.assertIn("message.type === 'store'", PAGE)


if __name__ == '__main__':
    unittest.main()
