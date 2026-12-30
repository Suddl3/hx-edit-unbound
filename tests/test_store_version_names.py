"""A Floor whose capture store holds its captures: the library names a capture's versions by the block that plays them
(A2 Lite, Lite 16, Lite 14, Pedal, Full) on its cards, its page's version rows and its Put on Floor picker; each card
badges every version the capture has (solid on the Floor, outlined only on this PC); a capture the NAM A2 Full can play
has a Full row; the ticked row and the Put on Floor picker are one choice. IR-slot builds keep their words."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import nam_library  # noqa: E402
from nam_library import Library, floor_where  # noqa: E402
from test_focus_view import NODE  # noqa: E402
from test_lite_store_ui import FAKE_DOM  # noqa: E402


def page():
    return (ROOT / 'workbench.html').read_text(encoding='utf-8')


def between(text, start, end):
    begin = text.index(start)
    return text[begin:text.index(end, begin) + len(end)]


def node_value(source, expression):
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder, 'piece.cjs')
        script.write_text(source + f'\nprocess.stdout.write(JSON.stringify({expression}));', encoding='utf-8')
        run = subprocess.run([NODE, str(script)], capture_output=True, text=True, encoding='utf-8', timeout=30)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout)


BADGE = (ROOT / 'engine_badge.js').read_text(encoding='utf-8').replace("'use strict';", '')
LAYOUT = (ROOT / 'workbench_layout.js').read_text(encoding='utf-8')

# ac30_g12m_5_normal on a store build with the NAM A2 Full: Lite 14 at Model 8, Lite 16 only on this PC
AC30 = {'id': 'ac', 'name': 'ac30_g12m_5_normal', 'gear': 'amp', 'irSlots': [], 'versionSlots': {}, 'canTrain': True,
        'versions': [{'key': 'light14', 'label': 'Lighter', 'quality': 'same'}, {'key': 'light16', 'label': 'Light', 'quality': 'same'}],
        'defaultVersion': 'light14', 'floorModels': {'light14': 8}, 'fullCapable': True,
        'floorLite': {'light14': {'state': 'on-floor', 'idx': 8}}, 'floorStore': None}
READY = {'state': 'ready', 'words': ''}
STORE = {'state': 'ready', 'words': '', 'live': True, 'lite': True,
         'variants': {'original': READY, 'light16': READY, 'light14': READY, 'pedal': READY}}


@unittest.skipUnless(NODE, 'node is not installed')
class BadgeTests(unittest.TestCase):
    def test_every_version_the_capture_has_in_the_badge_order(self):
        found = node_value(BADGE, f'[engineBadgeVersions({json.dumps(AC30)}, true), engineBadgeVersions({json.dumps(AC30)}, false), '
                                  f'engineBadgeVersions(Object.assign({{}}, {json.dumps(AC30)}, {{fullCapable: false}}), true), '
                                  'engineBadgeVersions({floorModels: {full: 4, original: 3}, versions: [], fullCapable: false}, false)]')
        self.assertEqual(found[0], [{'key': 'original', 'onFloor': False}, {'key': 'light16', 'onFloor': False},
                                    {'key': 'light14', 'onFloor': True}, {'key': 'full', 'onFloor': False}])
        self.assertEqual([b['key'] for b in found[1]], ['original', 'light16', 'light14'])      # (no NAM A2 Full here)
        self.assertEqual([b['key'] for b in found[2]], ['original', 'light16', 'light14'])      # (not an A2 Full capture)
        self.assertEqual(found[3], [{'key': 'original', 'onFloor': True}, {'key': 'full', 'onFloor': True}])   # (stored: shown)

    def test_a_version_only_on_this_pc_is_outlined_and_says_so(self):
        found = node_value(BADGE, '["light16", "light14"].map((k, i) => { const n = engineBadgeNodeAt(k, i === 1, '
                                  '(tag, cls, text) => ({tag, cls, text, setAttribute() {}})); return [n.cls, n.text, n.title]; })')
        self.assertEqual(found, [['eng eng-light16 eng-pc', 'L16', 'Plays in a NAM Lite 16 block · only on this PC'],
                                 ['eng eng-light14', 'L14', 'Plays in a NAM Lite 14 block']])
        self.assertIn('.eng.eng-pc {', BADGE)


class FullCapableTests(unittest.TestCase):
    """Whether the NAM A2 Full can play a capture: a quick look at its .nam (the converter still decides at Put on Floor)."""

    @staticmethod
    def model(channels, bottleneck=None):
        return {'architecture': 'WaveNet', 'config': {'layers': [{
            'input_size': 1, 'condition_size': 1, 'channels': channels, 'bottleneck': channels if bottleneck is None else bottleneck,
            'head': {'out_channels': 1, 'kernel_size': 16, 'bias': True}}]}, 'weights': [0.0]}

    def add(self, library, data, n):
        return library.add_data(json.dumps(data).encode(), f'Capture {n}.nam', name=f'Capture {n}')[0]

    def test_an_a2_slimmable_capture_can_be_a_full_and_a_small_one_cannot(self):
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder, 'lib'))
            slim = {'architecture': 'SlimmableContainer', 'weights': [],
                    'config': {'submodels': [{'max_value': .5, 'model': self.model(3)}, {'max_value': 1, 'model': self.model(8)}]}}
            a = self.add(library, slim, 1)
            b = self.add(library, self.model(3), 2)
            c = self.add(library, self.model(8, bottleneck=4), 3)
            entries = library.entries()
            self.assertEqual([entries[k]['fullCapable'] for k in (a, b, c)], [True, False, False])
            self.assertTrue(nam_library.library_row(a, entries[a], lite_store=True)['fullCapable'])
            self.assertFalse(nam_library.library_row(b, entries[b], lite_store=True)['fullCapable'])


class WhereWordsTests(unittest.TestCase):
    ENTRY = {'floorStore': {'state': 'on-floor', 'idx': 4},
             'floorLite': {'original': {'state': 'on-floor', 'idx': 3}, 'light14': {'state': 'on-floor', 'idx': 8},
                           'light16': {'state': 'on-floor', 'idx': 9}}}

    def test_a_store_build_names_the_blocks(self):
        # (in the badges' one order: A2, L16, L14, Pedal, Full)
        self.assertEqual(floor_where(self.ENTRY, lite_store=True), 'A2 Lite: Model 3 · Lite 16: Model 9 · Lite 14: Model 8 · Full: Model 4')

    def test_other_builds_keep_their_words(self):
        self.assertEqual(floor_where(self.ENTRY), 'Full: Model 4 · Lite: Model 3 · Light 16: Model 9 · Lighter 14: Model 8')


class DefaultWordsTests(unittest.TestCase):
    def test_the_status_after_ticking_names_the_block_on_a_store_build(self):
        import tone_preview
        words = tone_preview.default_version_words
        self.assertEqual(words('light14', True, True), 'Drags now use the Lite 14 version of this capture.')
        self.assertEqual(words('original', True, True), 'Drags now use the A2 Lite version of this capture.')
        self.assertEqual(words('light16', True, False),
                         'Drags will use the Lite 16 version once the Floor can play it; until then the A2 Lite version.')
        self.assertEqual(words('light14', False, True), 'Put on Floor as Lite (IR slot) now uses the Lighter version of this capture.')
        self.assertEqual(words('original', False, True), 'Put on Floor as Lite (IR slot) now uses the original of this capture.')


def page_prelude(lib, status, extra=''):
    text = page()
    pieces = [between(text, 'const unitShare = units =>', ';\n'), between(text, 'function liteSlotPage()', '\n'),
              between(text, 'function badged(tag, cls, name, badges)', '\n'),
              text[text.index('const STORE_VARIANTS'):text.index("// A capture's versions (stage 5 part 3)")],
              between(text, 'const VERSION_INFO = {', '\nfunction chooseLighter(')[:-len('\nfunction chooseLighter(')],
              between(text, '// ---- library versions: one name and one choice', '// ---- end of library versions\n')]
    return (FAKE_DOM + 'Object.prototype.setAttribute = function () {};\n'
            'Object.defineProperty(Object.prototype, "childElementCount", {get() { return (this.children || []).length; }});\n' + BADGE + '\n' + LAYOUT + '\n' +
            f'let lib = {json.dumps(lib)}, floorStatus = {json.dumps(status)}, levelSession = "open", state = {{blocks: []}}, usage = [], usageRead = null, usageOpen = () => false, catalog = {{models: {{}}}};\n'
            'const askedAll = [], ask = (...a) => askedAll.push(a), confirmBox = async () => false, chooseLighter = () => {}, chooseLayers = () => {},\n'
            '  setView = () => {}, toast = () => {}, setlistOf = () => 0, current = () => null, isChain = () => false;\n'
            'let drawn = 0; const drawLibrary = () => { drawn++; };\n'
            'const putFull = (target, c) => askedAll.push(["putFull", c.slot, c.variant]);\n'
            'const all = n => [n.text || "", ...(n.children || []).flatMap(c => typeof c === "object" && c ? all(c) : [String(c)])].join("");\n'
            + extra + '\n' + '\n'.join(pieces))


STATUS = {'navigation': True, 'busy': False, 'can_install': True, 'full_load': 1, 'engine_load': 75, 'nam_load': 36,
          'lite16_load': 28, 'lite14_load': 25.75, 'lite16_block': True, 'lite14_block': True}


@unittest.skipUnless(NODE, 'node is not installed')
class StorePageTests(unittest.TestCase):
    LIB = {'floorStore': STORE, 'storeSlots': {'state': 'read', 'lite': True, 'nextFree': 9}}

    def rows(self, row, lib=None, status=None, then=''):
        lib = dict(lib or self.LIB, rows=[row])
        source = page_prelude(lib, STATUS if status is None else status)
        return node_value(source, f'(() => {{ const row = {json.dumps(row)}; const box = libVersions(row); const rows = '
                                  'made.filter(n => /^ver( |$)/.test(n.cls || "")).map(n => ({on: / on( |$)/.test(n.cls), '
                                  'badges: n.children[1].children[0].children.filter(c => typeof c === "object" && /^eng /.test(c.cls)).map(c => [c.text, c.cls]), '
                                  'name: n.children[1].children[0].children.filter(c => typeof c === "string").join(""), text: all(n), '
                                  'buttons: ((n.children[3] || {children: []}).children).filter(b => b.tag === "button").map(b => [b.text, b.disabled]), '
                                  'notes: ((n.children[3] || {children: []}).children).filter(b => b.cls === "note2 vwhy").map(b => b.text), '
                                  'press: t => ((n.children[3] || {children: []}).children).find(b => b.text === t).onclick()})); '
                                  f'{then} return {{head: made.find(n => n.tag === "h5").text, rows: rows.map(r => Object.assign({{}}, r, {{press: undefined}})), asked, askedAll}}; }})()')

    def test_the_rows_are_named_by_their_block_and_the_full_has_its_own(self):
        found = self.rows(AC30)
        rows = found['rows']
        self.assertEqual(found['head'], 'Versions \u00b7 drags use the ticked one')
        # (one badge order everywhere: A2, L16, L14, Pedal, Full, whatever the store numbers)
        self.assertEqual([r['name'] for r in rows], ['A2 Lite', 'Lite 16', 'Lite 14', 'Full'])
        self.assertEqual([r['badges'] for r in rows], [[['A2', 'eng eng-original eng-pc']], [['L16', 'eng eng-light16 eng-pc']],
                                                       [['L14', 'eng eng-light14']], [['Full', 'eng eng-full eng-pc']]])
        words = ' '.join(r['text'] for r in rows)
        self.assertNotIn('Light', words)
        self.assertNotIn('Lighter', words)
        original, light16, light14, full = rows
        self.assertIn('NAM A2 Full', full['text'])
        self.assertIn('Only on this PC', full['text'])
        self.assertIn('1% of DSP 1 + all of DSP 2', full['text'])
        self.assertNotIn('or NAM A2 Full', original['text'])           # (the Full is its own row)
        self.assertIn('On the Floor: Model 8', light14['text'])
        self.assertTrue(light14['on'])                                  # (the ticked one)

    def test_each_row_has_its_own_action(self):
        rows = self.rows(AC30)['rows']
        original, light16, light14, full = rows
        self.assertEqual(full['buttons'], [['Put on Floor \u2192 Model 9', False]])
        self.assertEqual(original['buttons'], [['Put on Floor \u2192 Model 9', False]])
        self.assertEqual(light16['buttons'], [['Put on Floor \u2192 Model 9', False], ['Delete from PC', False]])
        self.assertEqual(light14['buttons'], [['Put on block', False], ['Remove from Floor', False], ['Delete from PC', False]])
        found = self.rows(AC30, then='rows[3].press("Put on Floor \u2192 Model 9"); rows[1].press("Put on Floor \u2192 Model 9"); '
                                     'rows[2].press("Remove from Floor"); rows[2].press("Put on block");')
        self.assertEqual(found['asked'], [['storeSend', 'ac', None], ['storeSend', 'ac', 'light16'], ['storeRemove', 'ac', 'light14']])
        self.assertEqual(found['askedAll'], [['levels', {'do': 'useVersion', 'arg': 'ac', 'key': 'light14'}]])

    def test_a_greyed_button_says_why_on_the_row(self):
        rows = self.rows(AC30, status=dict(STATUS, can_install=False))['rows']
        self.assertEqual(rows[2]['buttons'][0], ['Put on block', True])
        self.assertIn('Select a NAM block in the chain to use this.', rows[2]['notes'])
        rows = self.rows(AC30, lib={'floorStore': STORE, 'storeSlots': {'state': 'not-read', 'lite': True}})['rows']
        self.assertEqual(rows[0]['buttons'], [['Put on Floor', True]])
        self.assertEqual(rows[0]['notes'], ['The Floor\u2019s capture store is not read yet.'])
        rows = self.rows(AC30, lib={'floorStore': STORE, 'storeSlots': {'state': 'read', 'lite': True, 'nextFree': None}})['rows']
        self.assertEqual(rows[0]['notes'], ['The Floor\u2019s capture store is full.'])
        # (the Floor's own words for a version its firmware has no block for: named by the block too)
        import floor_firmware
        no_lite16 = dict(STORE, variants=dict(STORE['variants'], light16={'state': 'no-block', 'words': floor_firmware.STORE_NO_BLOCK['light16']}))
        rows = self.rows(AC30, lib={'floorStore': no_lite16, 'storeSlots': self.LIB['storeSlots']})['rows']
        self.assertEqual(rows[1]['buttons'][0], ['Put on Floor', True])
        self.assertEqual(rows[1]['notes'], ['This Floor firmware has no NAM Lite 16 block, so the Lite 16 version saves no DSP on it.'])
        self.assertNotIn('Light', ' '.join(r['text'] for r in rows))

    def test_without_hx_edit_the_buttons_are_greyed_with_why(self):
        rows = self.rows(AC30, status=dict(STATUS, navigation=False))['rows']
        light16, light14 = rows[1], rows[2]
        self.assertEqual(light14['buttons'], [['Put on block', True], ['Remove from Floor', False], ['Delete from PC', True]])
        self.assertEqual(light14['notes'], ['Connect HX Edit to use this.'])
        self.assertEqual(light16['buttons'], [['Put on Floor \u2192 Model 9', False], ['Delete from PC', True]])
        self.assertEqual(light16['notes'], ['Connect HX Edit to use this.'])

    def test_the_version_on_the_selected_block_can_still_come_off(self):
        status = dict(STATUS, block_slot=8, block_model='HD2_AmpNAMLite14')
        found = self.rows(AC30, status=status, then='rows[2].press("Remove from Floor");')
        light14 = found['rows'][2]
        self.assertIn('On the block', light14['text'])
        self.assertEqual(light14['buttons'], [['Remove from Floor', False], ['Delete from PC', False]])
        self.assertEqual(found['asked'], [['storeRemove', 'ac', 'light14']])

    def test_a_stored_full_goes_on_the_block_from_its_row(self):
        row = dict(AC30, floorModels={'light14': 8, 'full': 4}, floorStore={'state': 'on-floor', 'idx': 4})
        found = self.rows(row, then='rows[3].press("Put on block");')
        self.assertEqual([r['name'] for r in found['rows']], ['A2 Lite', 'Lite 16', 'Lite 14', 'Full'])
        self.assertEqual(found['rows'][3]['buttons'], [['Put on block', False], ['Remove from Floor', False]])
        self.assertIn('On the Floor: Model 4', found['rows'][3]['text'])
        self.assertEqual(found['askedAll'], [['putFull', 4, 'full']])
        self.assertNotIn('Full: Model 4', found['rows'][0]['text'])      # (the original's row says only its own)

    def test_waiting_and_held_copies_are_said(self):
        row = dict(AC30, floorLite={'light14': {'state': 'on-floor', 'idx': 8}, 'light16': {'state': 'pending', 'queued': 'send', 'text': ''}})
        rows = self.rows(row, then='rows[1].press("Cancel");')
        self.assertEqual(rows['rows'][1]['buttons'], [['Cancel', False], ['Delete from PC', False]])
        self.assertEqual(rows['rows'][1]['notes'], ['Waiting to go to the Floor.'])
        self.assertEqual(rows['asked'], [['storeRemove', 'ac', 'light16']])

    def test_no_full_row_for_a_capture_the_full_cannot_play(self):
        rows = self.rows(dict(AC30, fullCapable=False))['rows']
        self.assertEqual([r['name'] for r in rows], ['A2 Lite', 'Lite 16', 'Lite 14'])     # (no Full row)

    def test_no_page_level_put_on_floor(self):
        source = page_prelude(dict(self.LIB, rows=[AC30]), STATUS)
        found = node_value(source, f'(() => {{ libStoreActions({json.dumps(AC30)}); return made.filter(n => n.tag === "select" || n.tag === "button").length; }})()')
        self.assertEqual(found, 0)

    def test_the_store_names_in_the_facts(self):
        source = page_prelude(self.LIB, STATUS)
        found = node_value(source, f'storeVariantFacts({json.dumps(AC30)}, {json.dumps(STORE)}).map(f => [f.key, f.name, f.has])')
        self.assertEqual(found, [['original', 'A2 Lite', True], ['light16', 'Lite 16', True], ['light14', 'Lite 14', True],
                                 ['pedal', 'Pedal', False], ['full', 'Full', True]])
        found = node_value(source, f'storeVariantFacts({json.dumps(dict(AC30, fullCapable=False))}, {json.dumps(STORE)}).find(f => f.key === "full")')
        self.assertFalse(found['has'])
        self.assertEqual(found['why'], 'Not an A2 Full capture (8 channels needed)')

    def test_the_card_badges_and_pill(self):
        source = page_prelude({'floorStore': STORE, 'rows': [AC30]}, STATUS)
        found = node_value(source, f'[libCardBadges({json.dumps(AC30)}).map(n => [n.text, n.cls]), libCardPill({json.dumps(AC30)})]')
        self.assertEqual(found[0], [['A2', 'eng eng-original eng-pc'], ['L16', 'eng eng-light16 eng-pc'], ['L14', 'eng eng-light14'],
                                    ['Full', 'eng eng-full eng-pc']])
        self.assertEqual(found[1], '')                  # (one pill on a store card: "Floor · Model 8", no version pill over it)
        text = page()
        self.assertEqual(text.count("badged('b', '', row.name, libCardBadges(row))"), 1)      # (the list; a card's badges have a line of their own)
        self.assertIn('const versions = libCardBadges(row), strip = el(\'span\', \'engs\')', text)    # (the cards)
        self.assertIn('const pill = libCardPill(row);', text)
        self.assertIn("storeFloor ? '\\uff0b Make another version\\u2026' : '\\uff0b Make a lighter version\\u2026'", text)
        self.assertIn('text-overflow: ellipsis; white-space: nowrap; color: var(--faint); border: 1px solid #2a2e38; }', text)


@unittest.skipUnless(NODE, 'node is not installed')
class IrSlotPageTests(unittest.TestCase):
    def test_an_ir_slot_build_keeps_its_names_rows_and_pill(self):
        row = dict(AC30, floorModels={}, floorLite={}, fullCapable=True)
        source = page_prelude({'floorStore': {'state': 'unknown', 'words': ''}, 'rows': [row]}, STATUS)
        found = node_value(source, f'(() => {{ libVersions({json.dumps(row)}); '
                                   'return [made.filter(n => /^ver( |$)/.test(n.cls || "")).map(n => n.children[1].children[0].children.filter(c => typeof c === "string").join("")), '
                                   f'libCardPill({json.dumps(row)}), libCardBadges({json.dumps(row)}).length]; }})()')
        self.assertEqual(found, [['Original', 'Lighter', 'Light'], 'Lighter', 0])


OFFER = {'state': 'ready', 'words': '', 'live': True, 'lite': {'state': 'ready', 'words': ''}, 'listRead': True, 'nextFree': 12,
         'variants': {'original': READY, 'light16': READY, 'light14': READY, 'pedal': READY}, 'ownFree': {}}


@unittest.skipUnless(NODE, 'node is not installed')
class ToneTrayTests(unittest.TestCase):
    """TONE3000's tray on a store build: no version dropdown, one Put on Floor a version the tone has (its A2 Lite, the
    Full on a Full build, the versions the library keeps), and where each one is once it is on the Floor."""

    def run_tray(self, expression, lib=None):
        text = page()
        source = (f'let lib = {json.dumps(lib or {})};\n' + between(text, 'const TONE_PUT = ', '\n') +
                  between(text, '// ---- TONE3000 store buttons', '// ---- end of TONE3000 store buttons\n'))
        return node_value(source, expression)

    def test_one_button_a_version_with_its_number(self):
        found = self.run_tray(f'toneStoreButtons({json.dumps(OFFER)}, [], null)')
        self.assertEqual([(b['key'], b['label'], b['ok'], b['on']) for b in found],
                         [('original', 'Put on Floor as A2 Lite \u2192 Model 12', True, ''),
                          ('full', 'Put on Floor as Full \u2192 Model 12', True, '')])
        found = self.run_tray(f'toneStoreButtons({json.dumps(dict(OFFER, state="no-full", words="No Full block."))}, ["light16"], null)')
        self.assertEqual([b['key'] for b in found], ['original', 'light16'])      # (no Full on this build; a kept Lite 16)

    def test_a_version_on_the_floor_says_where_instead(self):
        row = {'id': 'ac', 'floorLite': {'original': {'state': 'on-floor', 'idx': 12}}, 'floorStore': {'state': 'pending', 'queued': 'send'}}
        found = self.run_tray(f'toneStoreButtons({json.dumps(OFFER)}, [], {json.dumps(row)})')
        self.assertEqual([(b['key'], b['ok'], b['on']) for b in found],
                         [('original', False, 'On the Floor: Model 12 (A2 Lite)'), ('full', False, 'Going to the Floor\u2026')])

    def test_a_version_at_its_amps_number(self):
        offer = dict(OFFER, ownFree={'ac:original': 8, 'ac:full': 8})
        row = {'id': 'ac', 'floorNumbers': {'original': 8}}
        found = self.run_tray(f'toneStoreButtons({json.dumps(offer)}, [], {json.dumps(row)})')
        self.assertEqual([(b['label'], b['ok'], b['on']) for b in found],
                         [('Put on Floor as A2 Lite \u2192 Model 8', False, 'On the Floor: Model 8 (A2 Lite)'),
                          ('Put on Floor as Full \u2192 Model 8', True, '')])

    def test_an_old_copy_is_put_on_floor_again(self):
        row = {'id': 'ac', 'floorLite': {'original': {'state': 'needs-resend', 'idx': 12}}, 'floorStore': {'state': 'damaged', 'idx': 4, 'queued': 'send'}}
        found = self.run_tray(f'toneStoreButtons({json.dumps(OFFER)}, [], {json.dumps(row)})')
        self.assertEqual([(b['key'], b['label'], b['ok'], b['on']) for b in found],
                         [('original', 'Put on Floor again', True, ''), ('full', 'Put on Floor as Full \u2192 Model 12', False, 'On the Floor: Model 4 (Full)')])
        self.assertEqual(found[0]['note'], 'The Floor holds an older or damaged copy of the A2 Lite version (Model 12).')

    def test_a_full_store_says_why(self):
        found = self.run_tray(f'toneStoreButtons({json.dumps(dict(OFFER, nextFree=None))}, [], null)')
        self.assertEqual([(b['label'], b['ok'], b['why']) for b in found][0],
                         ('Put on Floor as A2 Lite', False, 'The Floor\u2019s capture store is full.'))

    def test_the_free_count_is_the_stores_on_a_store_build(self):
        ss = {'state': 'read', 'lite': True, 'lo': 1, 'hi': 128, 'used': 15, 'free': 113}
        self.assertEqual(self.run_tray('trayFreeWords(true, 1)', {'storeSlots': ss}), ['Free store numbers ', '113'])
        self.assertEqual(self.run_tray('trayFreeWords(true, 1)', {'storeSlots': dict(ss, state='not-read')}), ['Free store numbers ', '\u2026'])
        self.assertEqual(self.run_tray('trayFreeWords(false, 7)', {'storeSlots': ss}), ['Free slots on the Floor ', '7'])

    def test_the_tray_uses_them_and_follows_the_library(self):
        text = page()
        tray = between(text, 'function drawTray() {', 'function libraryRow(')
        self.assertIn('const row = libOf(playing), notes = [];', tray)
        self.assertIn('toneStoreButtons(store, t.keptVersions, row)', tray)
        self.assertIn("'Open in the library'", tray)
        self.assertNotIn("el('select')", tray[tray.index('if (store.lite) {'):tray.index('if (!playing.kept)')])
        self.assertIn('trayFreeWords(!!t.storeBuild, floorFree())', tray)
        self.assertIn("drawLibrary(); drawDrawer(); drawLiteMigration(); drawTray(); heldOver(); return; }", text)
        preview = (ROOT / 'tone_preview.py').read_text(encoding='utf-8')
        self.assertIn("item['libId'] = kept['id']", preview)


class StoreKindNamesTests(unittest.TestCase):
    """The store panel's Kind column and the chain tiles name a stored capture by its block."""

    def test_block_names(self):
        import floor_lite_store as fls
        self.assertEqual(fls.VARIANT_NAMES, {'full': 'Full', 'original': 'A2 Lite', 'light16': 'Lite 16', 'light14': 'Lite 14', 'pedal': 'Pedal'})
        self.assertEqual([fls.kind_name(2, n) for n in (0, 16, 14)], ['A2 Lite', 'Lite 16', 'Lite 14'])
        self.assertIs(nam_library.STORE_NAMES, fls.VARIANT_NAMES)

    def test_ir_slot_builds_keep_theirs(self):
        self.assertEqual(floor_where({'floorLite': {'light16': {'state': 'on-floor', 'idx': 5}}}), 'Light 16: Model 5')


def card():
    return (ROOT / 'library_card.html').read_text(encoding='utf-8')


CARD_DOM = """
const made = [];
const document = {createElement(tag) { const node = {tag, className: '', textContent: '', title: '', disabled: false, dataset: {}, children: [],
  append(...items) { this.children.push(...items); }, setAttribute() {}}; made.push(node); return node; }};
let busy = false;
"""


@unittest.skipUnless(NODE, 'node is not installed')
class LibraryWindowTests(unittest.TestCase):
    """The separate Library window on a store build: no Put on Floor picker; each version row has its own action, named
    by its block; every version a badge, in one order."""

    def run_card(self, store, expression):
        text = card()
        badge = (ROOT / 'engine_badge.js').read_text(encoding='utf-8')
        source = (CARD_DOM + badge + f'\nlet floorStore = {json.dumps(store)};\n' + between(text, '  const STORE_VARIANTS = ', '\n') +
                  between(text, '  const storeChosen = {};', '\n  function renderLiteStore(') .rsplit('\n', 1)[0] + '\n' +
                  between(text, '  let storeRowAsked = null;', '\n  }\n'))
        return node_value(source, expression)

    STORE = {'lite': True, 'state': 'ready', 'words': '', 'live': True, 'listRead': True, 'nextFree': 20, 'ownFree': {},
             'variants': {'original': READY, 'light16': READY, 'light14': READY, 'pedal': READY}}

    def cell(self, row, key, store=None, said=None):
        return self.run_card(store or self.STORE, f'(() => {{ Object.assign(storeRowSaid, {json.dumps(said or {})}); const c = {{children: [], append(...x) {{ this.children.push(...x); }}}}; '
                             f'storeRowCell({json.dumps(row)}, {json.dumps(key)}, c); '
                             f'return c.children.map(n => [n.tag, n.textContent, n.disabled, n.dataset.act || null]); }})()')

    def test_each_row_its_own_action(self):
        self.assertEqual(self.cell(AC30, 'light14'), [['button', 'Remove from Floor', False, 'remove']])
        self.assertEqual(self.cell(AC30, 'light16'), [['button', 'Put on Floor \u2192 Model 20', False, 'send']])
        self.assertEqual(self.cell(AC30, 'full'), [['button', 'Put on Floor \u2192 Model 20', False, 'send']])
        greyed = self.cell(AC30, 'pedal')
        self.assertEqual(greyed[0][:3], ['button', 'Put on Floor', True])
        self.assertEqual(greyed[1][:2], ['small', 'This capture has no Pedal version yet (Versions: make one).'])

    def test_a_refused_remove_says_why_on_its_row(self):
        words = 'Model 8 was not removed: preset 2B uses it.'
        self.assertEqual(self.cell(AC30, 'light14', said={'ac:light14': words}),
                         [['button', 'Remove from Floor', False, 'remove'], ['small', words, False, None]])
        text = card()
        self.assertIn("storeRowAsked = button.dataset.act === 'remove' ? {id, key, at: Date.now(), text: q('#status').textContent} : null;", text)
        self.assertIn("storeRowSaid[storeRowAsked.id + ':' + storeRowAsked.key] = data.text; storeRowAsked = null;", text)

    def test_no_light_or_lighter_on_a_store_build(self):
        text = card()
        for words in ("floorStore.lite ? 'Make another version of this capture: Pedal, Lite 16 or Lite 14. The original is kept.'",
                      "const label = floorStore.lite ? vname(version.key) : version.label;",
                      "q('#chooseLight b').firstChild.textContent = floorStore.lite ? 'Lite 16 version' : 'Light version';",
                      "q('#chooseLighter b').firstChild.textContent = floorStore.lite ? 'Lite 14 version' : 'Lighter version';",
                      "(floorStore.lite ? 'Make another version of “' : 'Make a lighter version of “')",
                      "(floorStore.lite ? 'Fewer layers of ' : 'Lighter version of ')",
                      "words = {optimize: 'Make another version…', lighter: 'Fewer layers…'};", "    storeBuildWords();"):
            self.assertIn(words, text)
        preview = (ROOT / 'tone_preview.py').read_text(encoding='utf-8')
        self.assertIn("label = (nam_library.STORE_NAMES if floor_firmware.lite_store(self.floor) else", preview)
        self.assertIn('''status(f'The {"Lite 16" if floor_firmware.lite_store(self.floor) else "Light"} version needs''', preview)
        self.assertIn('''status(f'The {"Lite 14" if floor_firmware.lite_store(self.floor) else "Lighter"} version needs''', preview)

    def test_no_picker_and_block_names(self):
        text = card()
        self.assertIn("pick.hidden = put.hidden = true;", text)
        self.assertIn("const STORE_VARIANTS = [['original', 'A2 Lite'], ['light16', 'Lite 16'], ['light14', 'Lite 14'], ['pedal', 'Pedal'], ['full', 'Full']];", text)
        self.assertIn("const vname = key => floorStore.lite ? ENGINE_STORE_NAMES[key] || key : VERSION_INFO[key]?.name || key;", text)
        self.assertIn("if (floorStore.lite) storeRowCell(capture, key, floorCell);", text)
        self.assertIn("host?.postMessage((button.dataset.act === 'send' ? 'storeSend:' : 'storeRemove:') + id + tail);", text)
        self.assertIn("engineBadgeVersions(row, floorStore.state === 'ready').map(b => engineBadgeNodeAt(b.key, b.onFloor, badgeEl))", text)
        self.assertIn("storeVersionKeys(capture).map(key => versionRow(", text)

    def test_every_version_a_badge_in_one_order(self):
        badge = (ROOT / 'engine_badge.js').read_text(encoding='utf-8')
        found = node_value(badge, f'engineBadgeVersions({json.dumps(AC30)}, true)')
        self.assertEqual([(b['key'], b['onFloor']) for b in found],
                         [('original', False), ('light16', False), ('light14', True), ('full', False)])


@unittest.skipUnless(NODE, 'node is not installed')
class ToneSideTests(unittest.TestCase):
    """The popped-out TONE3000 window: the same Put on Floor buttons as the Workbench's tray, no dropdown."""

    def test_same_buttons(self):
        side = (ROOT / 'tone_side.html').read_text(encoding='utf-8')
        mine = between(side, 'function toneStoreButtons(', '\n}\n')
        self.assertEqual(mine, between(page(), 'function toneStoreButtons(', '\n}\n'))
        lite = side[side.index('if (lite) {'):side.index('if (!playing.kept)')]
        self.assertNotIn("el('select')", lite)
        self.assertIn('toneStoreButtons(store, t.keptVersions, t.keptRow || null)', lite)
        self.assertIn("put.onclick = () => say('put:' + t.trial + ':' + b.key);", lite)
        preview = (ROOT / 'tone_preview.py').read_text(encoding='utf-8')
        self.assertIn("side['keptRow'] = kept_row(self.library, kept)", preview)

    def test_kept_row(self):
        import tone_preview
        with tempfile.TemporaryDirectory() as folder:
            library = Library(Path(folder))
            self.assertIsNone(tone_preview.kept_row(library, {'id': 'nope'}))
            self.assertIsNone(tone_preview.kept_row(None, {'id': 'x'}))


if __name__ == '__main__':
    unittest.main()
