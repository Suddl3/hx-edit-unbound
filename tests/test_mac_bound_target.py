"""Mac phase 1, slice 6-4: a bound target on the Mac. The library page's session (ALL CAPTURES) binds the NAM block
selected in HX Edit, tells TonePreview with `toneTarget` (as tone_view.js does on Windows), and runs Preview, Load on
Floor and Use on Floor on it: the original capture only (no versions on the Mac before phase 4)."""

import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
LAUNCHER = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
ID = 'a' * 64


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

    # --- binding ---
    def test_the_selected_nam_block_is_bound_with_a_new_version(self):
        result = self.run_js(r'''
const s = {id: 1, version: 0, bound: false};
result.first = toneLibraryBind(s, {position: 'e:0:1:2', block: 'block3', slot: 4});
result.state = {...s};
result.again = toneLibraryBind(s, {position: 'e:0:1:2', block: 'block3', slot: 9});   // another capture: same block
result.version = s.version;
result.other = toneLibraryBind(s, {position: 'e:1:0:0', block: 'block1', slot: 4});
result.version2 = s.version;
''')
        self.assertTrue(result['first'])
        self.assertEqual(result['state']['bound'], True)
        self.assertEqual(result['state']['version'], 1)
        self.assertEqual(result['state']['block'], 'block3')
        self.assertFalse(result['again'])
        self.assertEqual(result['version'], 1)
        self.assertTrue(result['other'])
        self.assertEqual(result['version2'], 2)

    def test_no_nam_block_unbinds_once(self):
        result = self.run_js(r'''
const s = {id: 1, version: 0, bound: false};
result.none = toneLibraryBind(s, null);
toneLibraryBind(s, {position: 'p', block: 'block3', slot: 4});
result.gone = toneLibraryBind(s, null);
result.state = {...s};
result.still = toneLibraryBind(s, null);
''')
        self.assertFalse(result['none'])
        self.assertTrue(result['gone'])
        self.assertEqual((result['state']['bound'], result['state']['version']), (False, 2))
        self.assertFalse(result['still'])

    def test_an_invalidated_target_is_bound_again(self):
        # (a preset change sets valid false, handleEdLibNotification: the same place is a new target)
        result = self.run_js(r'''
const s = {id: 1, version: 0, bound: false};
toneLibraryBind(s, {position: 'p', block: 'block3', slot: 4});
s.valid = false;
result.again = toneLibraryBind(s, {position: 'p', block: 'block3', slot: 4});
result.version = s.version;
''')
        self.assertTrue(result['again'])
        self.assertEqual(result['version'], 2)

    def test_nothing_is_rebound_while_a_preview_plays_or_a_command_runs(self):
        result = self.run_js(r'''
const s = {id: 1, version: 0, bound: false};
toneLibraryBind(s, {position: 'p', block: 'block3', slot: 4});
s.trial = {slot: 128};
result.playing = toneLibraryBind(s, {position: 'q', block: 'block1', slot: 4});
s.trial = null; s.busy = true;
result.busy = toneLibraryBind(s, null);
result.state = {block: s.block, version: s.version, bound: s.bound};
''')
        self.assertFalse(result['playing'])
        self.assertFalse(result['busy'])
        self.assertEqual(result['state'], {'block': 'block3', 'version': 1, 'bound': True})

    # --- what TonePreview is told ---
    def test_the_target_message(self):
        result = self.run_js(r'''
result.bound = toneLibraryTarget({id: 2, version: 3, bound: true, label: 'block3 · Clean · User IR 4', ends: 1});
result.playing = toneLibraryTarget({id: 2, version: 3, bound: true, label: 'x', trial: {slot: 128}});
result.unbound = toneLibraryTarget({id: 2, version: 4, bound: false, label: 'old'});
''')
        bound = result['bound']
        self.assertEqual(bound['type'], 'toneTarget')
        self.assertEqual((bound['session'], bound['version'], bound['bound']), (2, 3, True))
        self.assertEqual(bound['label'], 'block3 · Clean · User IR 4')
        self.assertEqual((bound['preview'], bound['quarantined'], bound['ends']), (False, False, 1))
        self.assertEqual((bound['choices'], bound['target'], bound['blockModel']), ([], None, None))
        self.assertTrue(bound['text'])
        self.assertTrue(result['playing']['preview'])
        self.assertIn('128', result['playing']['text'])
        unbound = result['unbound']
        self.assertEqual((unbound['bound'], unbound['label'], unbound['canBind']), (False, '', False))
        self.assertIn('Select a NAM block', unbound['text'])

    def test_the_label_names_the_block_its_capture_and_slot(self):
        result = self.run_js(r'''
result.named = toneLibraryLabel('block3', 'Clean', 4);
result.plain = toneLibraryLabel('block3', '', 4);
''')
        self.assertEqual(result['named'], 'block3 · Clean · User IR 4')
        self.assertEqual(result['plain'], 'block3 · NAM · User IR 4')

    # --- commands ---
    def test_what_a_library_session_runs(self):
        # (slice 2-1: one command list for the library page and the TONE3000 catalog, Save of an audition included;
        # slice 3-6: the Plays on row's target)
        result = self.run_js(r'''
result.allowed = ['close', 'end', 'bind', 'audition', 'save', 'load', 'use', 'floorRemove', 'target'].map(toneLibraryCommand);
result.refused = ['install'].map(toneLibraryCommand);
''')
        self.assertEqual(result['allowed'], [''] * 9)
        self.assertTrue(all(answer.startswith('Not on this Mac yet') for answer in result['refused']), result)

    def test_a_request_must_match_the_bound_block_and_be_the_original(self):
        result = self.run_js(r'''
const id = '%s', s = {version: 3, bound: true};
result.load = toneLibraryRequest({action: 'load', identity: id, targetVersion: 3, file: '/w/a.nam'}, s);
result.use = toneLibraryRequest({action: 'use', identity: id, targetVersion: 3}, s);
result.audition = toneLibraryRequest({action: 'audition', targetVersion: 3, file: '/w/t.nam'}, s);
result.stale = toneLibraryRequest({action: 'use', identity: id, targetVersion: 2}, s);
result.unbound = toneLibraryRequest({action: 'use', identity: id, targetVersion: 3}, {version: 3, bound: false});
result.identity = toneLibraryRequest({action: 'use', identity: 'x', targetVersion: 3}, s);
result.version = toneLibraryRequest({action: 'load', identity: id, targetVersion: 3, version: 'pedal', file: '/w/a.nam'}, s);
result.model = toneLibraryRequest({action: 'load', identity: id, targetVersion: 3, model: 'HD2_AmpNAMLite', file: '/w/a.nam'}, s);
result.pedal = toneLibraryRequest({action: 'audition', targetVersion: 3, file: '/w/t.nam', pedal: true}, s);
result.nofile = toneLibraryRequest({action: 'audition', targetVersion: 3}, s);
result.end = toneLibraryRequest({action: 'end'}, {version: 3, bound: false});
''' % ID)
        for key in ('load', 'use', 'audition', 'end'):
            self.assertEqual(result[key], '', key)
        self.assertIn('changed', result['stale'])
        self.assertIn('Select a NAM block', result['unbound'])
        self.assertIn('identity', result['identity'])
        # (slice 4-6: Load / Use of a version, or naming the block it plays in, are served; a version's preview is not)
        self.assertEqual(result['version'], '')
        self.assertEqual(result['model'], '')
        self.assertIn('this Mac', result['pedal'])
        self.assertTrue(result['nofile'])

    def test_the_bridge_forwards_what_load_and_use_need(self):
        result = self.run_js(r'''
const nam = toneNamFromView(view);
nam.verifiedCaptureSlot('%s', true); nam.shownCaptureSlots('%s'); nam.setSlot(4); nam.inventoryBusy();
nam.setWorkflowBusy(true); nam.profileLabel(4);
nam.verifiedCaptureSlot('%s', false, 'pedal'); nam.shownCaptureSlots('%s', 'light16'); nam.noteVersionFill(9, '%s', 'pedal');
result.calls = calls;
''' % (ID, ID, ID, ID, ID))
        # (slice 4-6: by version too; undefined, the original, reads as null here)
        self.assertEqual(result['calls'], [['verifiedCaptureSlot', ID, None, None, True], ['shownCaptureSlots', ID, None],
                                           ['setSlot', 4], ['inventoryBusy'], ['setWorkflowBusy', True],
                                           ['profileLabel', 4], ['verifiedCaptureSlot', ID, None, 'pedal', False],
                                           ['shownCaptureSlots', ID, 'light16'], ['noteVersionFill', 9, ID, 'pedal']])


class TheWiring(unittest.TestCase):
    def test_the_library_session_binds_on_the_layout_poll(self):
        self.assertIn('bindLibrary(state)', TONE)
        body = TONE[TONE.index('async function followLayout('):]
        body = body[:body.index('\n  }\n')]
        self.assertIn('bindLibrary(state)', body)

    def test_the_selected_model_controller_is_kept_from_setup_model_list(self):
        self.assertIn('selectedController = this.controller', TONE)
        # (and forgotten when its view goes)
        self.assertIn('selectedController = NULL', TONE)

    def test_load_use_and_end_run_on_the_bound_block(self):
        body = TONE[TONE.index('async function place('):TONE.index('function listenCommands(')]
        for action in ("'end'", "'bind'", "'load'", "'use'"):
            self.assertIn(action, body)
        self.assertIn('toneLibraryRequest(request, state, store)', body)
        self.assertIn('loadedSlot', body)
        self.assertIn('usedSlot', body)
        self.assertIn('ended', body)

    def test_the_launcher_passes_the_target_to_tone_preview(self):
        self.assertIn("'toneTarget'", LAUNCHER[LAUNCHER.index("elif kind in {'toneStart'"):][:200])


class TheImportPanel(unittest.TestCase):
    """Found at slice 6-4's Floor check: the library page's Import (an <input type=file>) opened nothing, since a
    WKWebView shows no file panel unless its UI delegate runs one. The card view's delegate opens NSOpenPanel."""
    HOST = (SRC / 'pane_host_macos.m').read_text(encoding='utf-8')

    def test_the_card_runs_an_open_panel(self):
        self.assertIn('self.card.UIDelegate = self;', self.HOST)
        body = self.HOST[self.HOST.index('runOpenPanelWithParameters:'):]
        body = body[:body.index('\n}\n')]
        self.assertIn('NSOpenPanel', body)
        self.assertIn('webView != self.card', body)                 # (the catalog gets no panel)
        self.assertIn('allowsMultipleSelection', body)
        self.assertIn('allowsDirectories', body)
        self.assertIn('completionHandler(nil)', body)               # (cancelled: nothing chosen)


class TheBrowserTakesTheTarget(unittest.TestCase):
    """Found at slice 6-4's Floor check: TonePreview hands the pane its toneTarget with the payload's own `session`
    (browser.send('target', **payload)); MacToneBrowser.send built dict(type=kind, session=..., **data), so the
    duplicate keyword raised, the browser marked itself closed and TonePreview closed the session at once."""

    def test_a_target_with_its_own_session_is_posted_and_the_pane_stays_open(self):
        import sys
        sys.path.insert(0, str(SRC))
        from tone_browser_macos import MacToneBrowser
        posted = []

        class Script:
            def post(self, message):
                posted.append(message)
        from threading import Event
        browser = MacToneBrowser(Script(), 4, 77, {}, Event())
        self.assertTrue(browser.send('target', session=4, version=2, bound=True, type='toneTarget'))
        self.assertFalse(browser.closed.is_set())
        self.assertEqual(posted, [{'type': 'toneBrowser', 'payload': {'type': 'target', 'session': 4, 'version': 2,
                                                                       'bound': True}}])
        # (the pane's own session wins over a stray one in the data)
        browser.send('status', session=9, text='x')
        self.assertEqual(posted[-1]['payload']['session'], 4)


if __name__ == '__main__':
    unittest.main()
