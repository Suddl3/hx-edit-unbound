"""While path 1 holds a NAM A2 Full block, path 2 is its engine's (the Floor puts the engine there and it takes all of
DSP 2), also before HX Edit shows the engine: the Workbench shows path 2 taken (its places greyed, no add, no drop, a
label on its row) and a read-only stand-in for the engine until HX Edit shows the real one. Deleting or undoing the Full
frees path 2. Builds without the NAM Full are unchanged. The page's own code runs here in node; no HX Edit, no device."""
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
NODE = shutil.which('node')
FULL, ENGINE, LITE = 'HD2_AmpNAMA2Full', 'HD2_AmpNAMEngine', 'HD2_AmpNAMLite'
MODELS = {FULL: {'name': 'NAM A2 Full', 'tint': [1, 2, 3], 'pictures': ['full.png']}, ENGINE: {'name': '-'},
          LITE: {'name': 'NAM A2 Lite', 'pictures': []}, 'HD2_DelayTest': {'name': 'Delay', 'pictures': []}}
ENDS = [{'dsp': d, 'id': i, 'model': 'HD2_AppDSPFlow1Input' if i == 'inputA' else 'HD2_AppDSPFlowOutput', 'input': 1, 'output': 1}
        for d in (0, 1) for i in ('inputA', 'outputA')]


def block(dsp, place, model):
    return {'dsp': dsp, 'id': f'block{place + 4 * dsp}', 'model': model, 'position': place, 'path': 0, 'enabled': True}


def source(name):
    return (ROOT / name).read_text(encoding='utf-8')


def run_node(script):
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, 'piece.cjs')
        path.write_text(script, encoding='utf-8')
        run = subprocess.run([NODE, str(path)], capture_output=True, text=True, encoding='utf-8', timeout=30)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout)


def layout(expression):
    return run_node(source('workbench_layout.js') + f'\nprocess.stdout.write(JSON.stringify({expression}).replace(/[\\u007f-\\uffff]/g, '
                                                    'c => "\\\\u" + c.charCodeAt(0).toString(16).padStart(4, "0")));')


@unittest.skipUnless(NODE, 'node is not installed')
class LockRuleTests(unittest.TestCase):
    def test_path_2_is_the_engines_while_a_full_is_on_path_1(self):
        cases = [(ENDS + [block(0, 1, FULL)], MODELS), (ENDS + [block(0, 1, LITE)], MODELS), (ENDS, MODELS),
                 (ENDS + [block(0, 1, FULL)], {LITE: {}}), (ENDS + [block(1, 0, FULL)], MODELS)]
        found = layout('[' + ', '.join(f'workbenchFullLock({json.dumps(b)}, {json.dumps(m)})' for b, m in cases) + ']')
        # (a Full on path 1; a Lite; nothing; a build without the NAM Full; a Full on path 2, which the Floor refuses)
        self.assertEqual(found, [True, False, False, False, False])
        self.assertEqual(layout('WORKBENCH_FULL_LOCK_WORDS'), 'Used by the NAM Full’s engine')

    def test_the_engines_stand_in_until_hx_edit_shows_the_engine(self):
        full = ENDS + [block(0, 1, FULL)]
        shown = layout(f'workbenchFullEngineShown({json.dumps(full)}, {json.dumps(MODELS)})')
        self.assertEqual(shown[-1], {'dsp': 1, 'id': 'full-engine', 'model': ENGINE, 'position': 0, 'path': 0, 'enabled': True, 'standIn': True})
        # drawn at path 2's first place
        paths = layout(f'workbenchPaths(workbenchFullEngineShown({json.dumps(full)}, {json.dumps(MODELS)}), {{}}, [])')
        self.assertEqual(paths[1]['a'][0]['id'], 'full-engine')
        # the real engine reported: no stand-in (never both); no Full, or a build without it: as before
        for blocks, models in ((full + [block(1, 0, ENGINE)], MODELS), (ENDS + [block(0, 1, LITE)], MODELS), (full, {LITE: {}})):
            self.assertEqual(layout(f'workbenchFullEngineShown({json.dumps(blocks)}, {json.dumps(models)})'), blocks)


    def test_the_engine_is_known_by_its_model(self):
        # another block on path 2 (never put there while locked) is drawn as it is; the stand-in takes the first free place
        user = block(1, 0, 'HD2_DelayTest')
        for blocks, place in ((ENDS + [block(0, 1, FULL), user], 1), (ENDS + [block(0, 1, FULL), dict(user, path=1)], 0)):
            paths = layout(f'workbenchPaths(workbenchFullEngineShown({json.dumps(blocks)}, {json.dumps(MODELS)}), {{}}, [])')
            self.assertEqual(paths[1]['a'][place]['id'], 'full-engine')
            self.assertTrue(paths[1]['a'][0] == user or paths[1]['b'][0]['id'] == 'block4')
        # the real engine at any place: no stand-in
        engine = dict(block(1, 3, ENGINE), id='block9')
        shown = ENDS + [block(0, 1, FULL), user, engine]
        self.assertEqual(layout(f'workbenchFullEngineShown({json.dumps(shown)}, {json.dumps(MODELS)})'), shown)
        # path 2's lane A full: the lock still holds, no stand-in
        packed = ENDS + [block(0, 1, FULL)] + [dict(block(1, k, 'HD2_DelayTest'), id=f'block{k + 4}') for k in range(8)]
        self.assertEqual(layout(f'workbenchFullEngineShown({json.dumps(packed)}, {json.dumps(MODELS)})'), packed)

# drawPath, fitsOn, openPlacePicker, pickRule and the Captures drawer's targets from the page, on a fake DOM.
FAKE_DOM = r"""
const made = [];
function el(tag, cls = '', text = '') {
  const node = {tag, className: cls, text, children: [], dataset: {}, title: '', disabled: false, onclick: null, onpointerdown: null,
    style: {cssText: '', setProperty() {}}, append(...xs) { this.children.push(...xs); }, setAttribute() {}, insertAdjacentHTML() {},
    get firstChild() { return this.children[0] || {style: {}}; }, set innerHTML(v) {}};
  node.classList = {add: (...c) => { node.className = (node.className + ' ' + c.join(' ')).trim(); }, toggle() {}, contains: c => node.className.split(' ').includes(c)};
  made.push(node); return node;
}
const toasts = [], asks = [];
const toast = t => toasts.push(t), ask = (n, v) => asks.push([n, v]), chainAsk = ask;
const image = () => el('img'), ICON = {jack: ''}, NEUTRAL = [0, 0, 0], NAM_TINT = [9, 9, 9];
let picking = null, layout = 'classicplus', costs = {}, shownPanel = '', shownChain = '', lastCategory = '', pickedCategory = '', pickedTab = '', pickedStereo = false, pickedKind = '', pickQuery = '';
const previewNow = () => null, same = (a, b) => !!a && !!b && a.dsp === b.dsp && a.id === b.id, pickBlock = () => {}, liftBlock = () => {};
const isNam = b => catalog.nam.includes(b.model), isIr = () => false, capture = () => null, kindOf = () => '', title = b => b.model;
const model = b => catalog.models[b.model] || {name: b.model, tint: NEUTRAL, pictures: []};
const tint = b => isNam(b) ? NAM_TINT : model(b).tint || NEUTRAL, pictures = b => model(b).pictures || [];
const smallPictures = b => (model(b).pictures || []).slice().reverse();
const gearClass = () => [], stagePictures = () => [], drawChain = () => {}, drawPanel = () => {}, metro = {open: false, toggle() {}};
let YA = 52, YB = 166, TILE_H = 104, TILE_TOP = 52, TAG = 88;
const g = {width: 800, step: 90, tile: 80, px: k => 40 + 90 * k, gap: k => 40 + 90 * k};
"""


@unittest.skipUnless(NODE, 'node is not installed')
class LockedPathPageTests(unittest.TestCase):
    def page(self, blocks, steps, models=MODELS, used=(10, 0)):
        text = source('workbench.html')
        pieces = [text[text.index('const costOf = key => {'):text.index("// (the page's own changes")],
                  text[text.index('function drawPath(p, g, now) {'):text.index('// ---- moving a block: drag it onto')],
                  text[text.index('// ---- moving a block: drag it onto'):text.index('let dragging = null, dragDone = false;')],
                  text[text.index('function openPlacePicker(dsp, lane, place) {'):text.index('function pickHome(block, tab) {')],
                  text[text.index('function pickRule(block, item, how) {'):text.index('function replaceLined() {')]]
        setup = (f'const catalog = {{nam: [{json.dumps(LITE)}], models: {json.dumps(models)}, loads: {{{json.dumps(LITE)}: 36, "HD2_DelayTest": 10}}}};\n'
                 f'const state = {{blocks: {json.dumps(blocks)}, captures: [], topology: []}};\n'
                 f'const dsp = [{{used: {used[0]}, budget: 75}}, {{used: {used[1]}, budget: 75}}];\n'
                 'const paths = () => workbenchPaths(workbenchFullEngineShown(state.blocks, catalog.models), catalog, []);\n'
                 'const plusOf = row => made.filter(n => n.text === "+" && row.children.includes(n) === false);\n')
        script = (source('workbench_layout.js') + FAKE_DOM + setup + '\n'.join(pieces) + '\n' + steps +
                  '\nprocess.stdout.write(JSON.stringify({out, toasts, asks}).replace(/[\\u007f-\\uffff]/g, '
                  'c => "\\\\u" + c.charCodeAt(0).toString(16).padStart(4, "0")));')
        return run_node(script)

    DRAW = ('const rows = paths().map(p => drawPath(p, g, null));\n'
            'const grid = rows[1].children[1], places = grid.children.filter(n => n.text === "+");\n'
            'const tiles = grid.children.filter(n => /\\btile\\b/.test(n.className) && !/\\bio\\b/.test(n.className));\n'
            'const tag = rows[1].children[0];\n'
            'const out = {classes: [...new Set(places.map(n => n.className))], disabled: places.every(n => n.disabled), clickable: places.some(n => n.onclick),\n'
            '  tiles: tiles.map(n => [n.className, n.dataset.id || null, !!n.onclick, !!n.onpointerdown, n.children[2] && n.children[2].text]),\n'
            '  label: tag.children.filter(n => n.className === "lock").map(n => n.text),\n'
            '  path1: [...new Set(rows[0].children[1].children.filter(n => n.text === "+").map(n => n.className))]};')

    def test_a_full_on_path_1_greys_path_2_and_shows_the_engines_stand_in(self):
        found = self.page(ENDS + [block(0, 1, FULL)], self.DRAW)['out']
        self.assertEqual(found['classes'], ['slot locked'])
        self.assertTrue(found['disabled'])
        self.assertFalse(found['clickable'])
        self.assertEqual(found['tiles'], [['tile standin', None, False, False, 'NAM Full engine']])     # (read-only, no id)
        self.assertEqual(found['label'], ['Used by the NAM Full’s engine'])
        self.assertEqual(found['path1'], ['slot spot', 'slot spot offered'])                                               # (path 1 as before)

    def test_the_engine_reported_replaces_the_stand_in(self):
        found = self.page(ENDS + [block(0, 1, FULL), block(1, 0, ENGINE)], self.DRAW)['out']
        # (HX Edit's own engine: read-only, named for what it does, picked for its note, never dragged)
        self.assertEqual(found['tiles'], [['tile engine', 'block4', True, False, 'NAM Full engine']])
        self.assertEqual(found['classes'], ['slot locked'])
        self.assertEqual(found['label'], ['Used by the NAM Full’s engine'])

    def test_a_user_block_on_path_2_keeps_the_lock_and_the_stand_in(self):
        found = self.page(ENDS + [block(0, 1, FULL), block(1, 0, 'HD2_DelayTest')], self.DRAW)['out']
        self.assertEqual([t[:2] for t in found['tiles']], [['tile', 'block4'], ['tile standin', None]])
        self.assertEqual(found['classes'], ['slot locked'])
        self.assertEqual(found['label'], ['Used by the NAM Full’s engine'])

    def test_without_a_full_path_2_is_as_before(self):
        # (no Full: the Full deleted or undone; and a build without the NAM Full with the same chain)
        for blocks, models in ((ENDS + [block(0, 1, LITE)], MODELS), (ENDS + [block(0, 1, FULL)], {LITE: {}, FULL + 'x': {}})):
            found = self.page(blocks, self.DRAW, models=models)['out']
            self.assertEqual(found['classes'], ['slot spot', 'slot spot offered'])
            self.assertTrue(found['clickable'])
            self.assertEqual((found['tiles'], found['label']), ([], []))

    def test_nothing_is_added_or_dropped_on_path_2_while_locked(self):
        steps = ('const out = [fitsOn({model: "HD2_DelayTest", dsp: 0}, 1), fitsOn({model: "HD2_DelayTest", dsp: 1}, 1), '
                 'fitsOn({model: "HD2_DelayTest", dsp: 1}, 0)];\n'
                 'openPlacePicker(1, 0, 2); out.push(picking);\n'
                 'pickRule({dsp: 1, id: "", model: "", isPlace: true, lane: 0, place: 2}, {symbol: "HD2_DelayTest"}, "click");')
        found = self.page(ENDS + [block(0, 1, FULL)], steps)
        # (a block moved, a drawer row or an IR dropped: fitsOn, the drag's targets; the picker and its click: refused)
        self.assertEqual(found['out'], [False, False, True, None])
        self.assertEqual(found['toasts'], ['Used by the NAM Full’s engine: nothing else goes on path 2 while the NAM A2 Full is on path 1.'] * 2)
        self.assertEqual(found['asks'], [])
        # freed once the Full is gone
        found = self.page(ENDS + [block(0, 1, LITE)], 'const out = [fitsOn({model: "HD2_DelayTest", dsp: 0}, 1)]; openPlacePicker(1, 0, 2); out.push(!!picking);')
        self.assertEqual((found['out'], found['toasts']), ([True, True], []))

    def test_the_drawers_use_the_same_targets(self):
        text = source('workbench.html')
        lift = text[text.index('function liftLibrary('):text.index('// ---- everything together')]
        self.assertIn(': fitsOn(engine, Number(target.dataset.dsp))', lift)                        # (the IR drawer)
        self.assertIn("fitsOn({model: catalog.nam[0], dsp: -1}, path)", text)                        # (a Lite row)
        self.assertIn("&& fitsOn({model: WORKBENCH_FULL, dsp: -1}, path)", text)                     # (a Full row)


    def test_the_chain_is_redrawn_when_the_lock_ends(self):
        # A Full deleted before HX Edit showed its engine: while the delete is pending the chain already hides the Full,
        # so path 2 looks the same before and after; the lock's end alone must redraw it free.
        text = source('workbench.html')
        start = text.index('function drawChain(force) {')
        cut = text.index('if (!force && key === shownChain) return;', start) + len('if (!force && key === shownChain) return;')
        steps = ('let shown = ' + json.dumps(ENDS) + ';\n'
                 'const $ = () => ({clientWidth: 900, classList: {toggle() {}}}), getComputedStyle = () => ({paddingLeft: "0", paddingRight: "0"});\n'
                 'const chainSizes = () => ({TAG: 88}), shownBlocks = () => shown, current = () => null, stageKey = () => "", previewKey = () => "";\n'
                 'let names = [];\nconst chainNames = () => names;\n'
                 + text[start:cut].replace('function drawChain(', 'function redraws(') + ' shownChain = key; return true; }\n'
                 'const out = [redraws(false), redraws(false)];\n'
                 'state.blocks = shown; out.push(redraws(false));\n'
                 # (the library came after the state: the same blocks, now with their captures' names)
                 'names = [[10, "Plexi"]]; out.push(redraws(false), redraws(false));')
        found = self.page(ENDS + [block(0, 1, FULL)], steps)['out']
        self.assertEqual(found, [True, None, True, True, None])


if __name__ == '__main__':
    unittest.main()
