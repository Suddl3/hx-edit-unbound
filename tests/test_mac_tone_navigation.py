"""Mac phase 2, slice 2-1: the TONE3000 pane as a navigation session. The TONE3000 row in HX Edit's model list opens
the same kind of session as the library page (6-2 / 6-4): bound to the NAM block selected in HX Edit, told to
TonePreview with `toneTarget` in tone_view.js publishTarget's words. A preview plays only on a NAM block on a permanent
slot (1-127), never on a NAM Pedal or NAM Lite 16 / 14 block, as Windows' navigation mode refuses them (tone_view.js
run, floorPreviewPlan); no NAM block is inserted and no model switched any more."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
VIEW = (SRC / 'tone_view.js').read_text(encoding='utf-8')


@unittest.skipUnless(NODE, 'node is not installed')
class ThePieces(unittest.TestCase):
    def run_js(self, body):
        piece = TONE[TONE.index('function toneLibraryOpen('):TONE.index('// HX Edit 3.82 arm64.')]
        bridge = TONE[TONE.index('function toneNamFromView(view) {'):TONE.index('function toneLibraryOpen(')]
        script = r'''
const NULL = {isNull: () => true};
let namImportController = NULL, toneImport = null;
const AUDITION_SLOT = 128;
const calls = [];
const view = new Proxy({}, {get: (_, name) => (...args) => { calls.push([name, ...args]); return 'answer'; }});
''' + bridge + piece + '\nconst result = {};\n' + body + '\nconsole.log(JSON.stringify(result));'
        output = subprocess.run([NODE], input=script, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    # --- the session ---
    def test_the_tone3000_row_starts_a_navigation_session_on_the_catalog(self):
        result = self.run_js(r'''
const layout = {visible: true, x: 1, y: 2, w: 300, h: 400};
result.start = toneLibraryOpen(null, 77, layout, 5, false);
result.focus = toneLibraryOpen({id: 3}, 77, layout, 5, false);
result.library = toneLibraryOpen({id: 3}, 77, layout, 5);
result.window = toneLibraryOpen(null, 0, layout, 5, false);
result.room = toneLibraryOpen(null, 77, {visible: true, w: 20, h: 400}, 5, false);
''')
        self.assertEqual(result['start'], {'type': 'toneStart', 'session': 5, 'window': 77,
                                           'bounds': {'visible': True, 'x': 1, 'y': 2, 'w': 300, 'h': 400},
                                           'navigation': True, 'library': False})
        self.assertEqual(result['focus'], {'type': 'toneFocus', 'session': 3, 'page': 'catalog'})
        self.assertEqual(result['library']['page'], 'library')
        self.assertEqual((result['window']['reason'], result['window']['stage']), ('tone-pane', 'no-window'))
        self.assertEqual((result['room']['reason'], result['room']['stage']), ('tone-pane', 'no-panel'))

    def test_save_runs_and_holds_the_export_like_the_other_edits(self):
        result = self.run_js(r'''
result.save = toneLibraryCommand('save');
result.holds = toneLibraryHolds('save', {});
result.target = toneLibraryCommand('target');
''')
        self.assertEqual(result['save'], '')
        self.assertTrue(result['holds'])
        self.assertEqual(result['target'], '')   # (the Plays on row: slice 3-6, tests/test_mac_tone_steer.py)

    # --- which blocks a preview plays on ---
    def test_a_nam_a2_lite_block_on_a_permanent_slot_previews(self):
        result = self.run_js(r'''
result.lite = tonePreviewRefusal({model: 'HD2_AmpNAMLite', slot: 3});
result.unknown = tonePreviewRefusal({model: null, slot: 127});      // (unreadable model: allowed, as on Windows)
result.first = tonePreviewRefusal({model: 'HD2_AmpNAMLite', slot: 1});
''')
        self.assertEqual(result, {'lite': '', 'unknown': '', 'first': ''})

    def test_pedal_and_lite_blocks_are_refused_in_windows_words(self):
        result = self.run_js(r'''
result.pedal = tonePreviewRefusal({model: 'HD2_AmpNAMPedal', slot: 3});
result.lite16 = tonePreviewRefusal({model: 'HD2_AmpNAMLite16', slot: 3});
result.lite14 = tonePreviewRefusal({model: 'HD2_AmpNAMLite14', slot: 3});
''')
        self.assertEqual(result['pedal'], 'This is a NAM Pedal block: it plays pedal versions only. Pick a NAM A2 Lite '
                                          'block, or the Pedal version of this capture.')
        self.assertIn(result['pedal'], VIEW)
        self.assertEqual(result['lite16'], 'This is a NAM Lite 16 block: it plays lighter versions only. Pick a NAM A2 '
                                           'Lite block to hear a tone here.')
        self.assertIn('NAM Lite 14 block', result['lite14'])
        # (Windows builds the Lite sentence from NAM_BLOCKS: its fixed parts are tone_view.js's own)
        self.assertIn('block: it plays lighter versions only. Pick a NAM A2 Lite block to hear a tone here.', VIEW)

    def test_a_block_on_128_or_on_no_permanent_slot_is_refused(self):
        result = self.run_js(r'''
result.on128 = tonePreviewRefusal({model: 'HD2_AmpNAMLite', slot: 128});
result.none = tonePreviewRefusal({model: 'HD2_AmpNAMLite', slot: null});
result.zero = tonePreviewRefusal({model: null, slot: 0});
''')
        self.assertIn(result['on128'], VIEW)
        self.assertIn('User IR 128', result['on128'])
        self.assertEqual(result['none'], 'Select an existing compatible NAM block using a permanent slot (1–127).')
        self.assertIn(result['none'], VIEW)
        self.assertEqual(result['zero'], result['none'])

    # --- what TonePreview is told ---
    def test_the_target_speaks_as_publish_target(self):
        result = self.run_js(r'''
result.ready = toneLibraryTarget({id: 2, version: 3, bound: true, label: 'L', blockSlot: 3, blockModel: 'HD2_AmpNAMLite'});
result.playing = toneLibraryTarget({id: 2, version: 3, bound: true, label: 'L', blockSlot: 3, trial: {slot: 128}});
result.on128 = toneLibraryTarget({id: 2, version: 3, bound: true, label: 'L', blockSlot: 128});
result.unbound = toneLibraryTarget({id: 2, version: 4, bound: false, blockSlot: 3, blockModel: 'HD2_AmpNAMLite'});
''')
        ready = result['ready']
        self.assertEqual((ready['blockModel'], ready['blockSlot']), ('HD2_AmpNAMLite', 3))
        self.assertEqual(ready['text'], 'Ready to audition on this NAM block.')
        self.assertEqual(result['playing']['text'], 'Auditioning in User IR 128. Input and EQ stay with this block.')
        self.assertTrue(result['playing']['preview'])
        self.assertIn('still on the preview slot (User IR 128)', result['on128']['text'])
        unbound = result['unbound']
        self.assertEqual(unbound['text'], 'Select a NAM block to audition.')
        self.assertEqual((unbound['blockModel'], unbound['blockSlot']), (None, None))
        for key in ('ready', 'playing', 'on128', 'unbound'):
            self.assertIn(result[key]['text'], VIEW, key)

    def test_the_bridge_forwards_the_preset_tree(self):
        result = self.run_js(r'''
const nam = toneNamFromView(view);
nam.presetTree();
result.calls = calls;
''')
        self.assertEqual(result['calls'], [['presetTree']])


class TheWiring(unittest.TestCase):
    def body(self, start, end):
        return TONE[TONE.index(start):TONE.index(end)]

    def test_the_row_click_starts_a_session_and_edits_nothing(self):
        body = self.body("Interceptor.replace(at('__ZN27HXModelSelectViewController14OnWidgetNotify",
                         "macAttach(at('__ZN27HXModelSelectViewController17onViewWillDestroy")
        self.assertLess(body.index('clearSelection(sender, 0, 1);'), body.index('startSession('))
        self.assertIn('nam.libraryDockPanel()', body)                # (docked where the library page docks)
        self.assertIn('parameterPanel(sender)', body)                # (else this view's own)
        self.assertNotIn("type: 'toneStart'", body)                  # (no tile-mode session any more)

    def test_no_block_is_inserted_and_no_model_switched(self):
        self.assertNotIn('handleUIModelChange', TONE)
        self.assertNotIn('chooseModel', TONE)
        body = self.body('async function apply(', 'async function restore(')
        self.assertIn('Select an existing compatible NAM block using a permanent slot (1–127).', body)
        self.assertIn('const expected = state.index + Number(original !== transfer.slot);', body)

    def test_a_session_binds_at_its_start_and_on_the_layout_poll(self):
        body = self.body('function startSession(', 'function requireTarget(')
        self.assertIn('navigation: true', body)
        self.assertIn('nam.browserSession(true)', body)
        self.assertLess(body.index('send(message)'), body.index('bindLibrary(active)'))
        self.assertLess(body.index('bindLibrary(active)'), body.index('followLayout(active)'))
        poll = self.body('async function followLayout(', '// --- The library session')
        self.assertIn('if (state.navigation) {', poll)
        self.assertIn('bindLibrary(state);', poll)
        self.assertLess(poll.index('watchPreview(state);'), poll.index('bindLibrary(state);'))   # (slice 2-3)

    def test_the_model_is_read_when_the_block_or_slot_changes(self):
        body = self.body('  function bindLibrary(state) {', '  // Every UI save')
        self.assertIn('if (changed || state.blockSlot !== seen.slot || state.storeTarget !== seen.store)', body)
        self.assertIn('state.blockModel = modelOf(seen.controller);', body)
        self.assertIn("reason: 'navigation-target'", body)
        model = self.body('function modelOf(controller) {', 'let active = null;')
        self.assertIn('nam.presetTree()', model)
        self.assertIn("['@model']", model)

    def test_a_preview_is_checked_before_the_hold_and_before_anything_is_undone(self):
        body = self.body('async function operate(', 'function listenCommands(')
        check = body.index('const refusal = tonePreviewRefusal(block);')
        self.assertLess(body.index('if (refused) throw'), check)
        self.assertLess(check, body.index('await hold(state, TONE_EXPORT_BUSY)'))
        self.assertLess(check, body.index('await restore(state, request);'))
        self.assertIn('const slot = state.trial ? state.originalSlot : nam.modelSlot();', body)
        self.assertIn('state.blockModel = modelOf(state.controller);', body)

    def test_the_next_tone_is_not_refused_while_a_preview_plays(self):
        # (2-1's Floor check: requireTarget compares HX Edit's undo position with the one before the preview, which a
        # playing preview has moved one step on: the second tone was refused "The target changed". The check before a
        # tone asks for the same block only; restore checks the preview's own steps)
        body = self.body('async function operate(', 'function listenCommands(')
        check = body[body.index("if (request.action === 'audition') {"):body.index('const refusal = tonePreviewRefusal(block);')]
        self.assertNotIn('requireTarget(state)', check)
        self.assertIn('if (!sameTarget(state)) throw', check)

    def test_every_session_is_a_navigation_session(self):
        self.assertNotIn('state.library ?', TONE)
        self.assertNotIn('active.library)', TONE)
        self.assertNotIn('active?.library', TONE)
        close = self.body('} finally {', 'function listenCommands(')
        self.assertIn('if (state.navigation) nam.browserSession(false);', close)

    def test_save_and_free_slots_stop_at_127(self):
        body = self.body('async function operate(', 'function listenCommands(')
        self.assertIn('request.slot < 1 || request.slot > 127', body)
        self.assertIn('nam.freeSlots().filter(slot => slot >= 1 && slot <= 127)', body)

    def test_the_save_preset_guard_says_windows_sentence(self):
        sentence = ('A preview is playing from User IR 128. Choose Load on Floor to keep this capture, or End preview, '
                    'before saving the preset.')
        # (main: on Windows "Load on Floor" becomes "Put on Floor as Lite (IR slot)" where the capture store is shown,
        # profile.storeShown; the Mac shows no store yet, so its sentence is the plain one)
        self.assertIn("'A preview is playing from User IR 128. Choose ' + (profile.storeShown ? 'Put on Floor as Lite (IR slot)' "
                      ": 'Load on Floor') + ' to keep this capture, or End preview, before saving the preset.'", VIEW)
        self.assertIn(sentence, TONE)
        self.assertNotIn('Use Save to Helix in TONE3000', TONE)

    def test_the_pane_leaves_sight_only_with_the_view_it_docks_in(self):
        body = self.body("macAttach(at('__ZN27HXModelSelectViewController17onViewWillDestroy",
                         "macAttach(at('__ZN27HXModelSelectViewController23handleEdLibNotification")
        self.assertIn('if (active && args[0].equals(active.controller)) active.valid = false;', body)
        self.assertIn('args[0].equals(active.owner)) active.panel = NULL;', body)


if __name__ == '__main__':
    unittest.main()
