"""Mac phase 1, slice 6-5: Remove from Floor on a library session (tone_view.js floorRemove, ported to tone_macos.js),
and 7b's busy case: a library command that edits waits for the slot check's export and holds the check off while it
runs, as tone_view.js run does with setWorkflowBusy on Windows."""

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
ID = 'a' * 64


@unittest.skipUnless(NODE, 'node is not installed')
class RemoveFromFloor(unittest.TestCase):
    def run_js(self, body):
        piece = TONE[TONE.index('const TONE_VERSION_KEYS'):TONE.index('// HX Edit 3.82 arm64.')]
        bridge = TONE[TONE.index('function toneNamFromView(view) {'):TONE.index('function toneLibraryOpen(')]
        script = r'''
const NULL = {isNull: () => true};
let namImportController = NULL, toneImport = null;
const AUDITION_SLOT = 128;
const calls = [];
const view = new Proxy({}, {get: (_, name) => (...args) => { calls.push([name, ...args]); return 'answer'; }});
const ID = '%s';
// A Floor: slot -> holder, slot -> users; what HX Edit's Clear was asked.
function floor(holders, users, clear) {
  const cleared = [];
  return {cleared,
    slotHolder: slot => holders[slot] || null,
    slotUsers: slot => users[slot] || {state: 'known', presets: [], favorites: 0, beside: false},
    clearSlotsChecked: slots => { cleared.push(slots); return clear ? clear(slots) : {cleared: [...slots].sort((a, b) => a - b)}; }};
}
function attempt(nam, request) {
  try { return toneFloorRemove(nam, request); } catch (error) { return {error: error.message}; }
}
''' % ID + bridge + piece + '\nconst result = {};\n' + body + '\nconsole.log(JSON.stringify(result));'
        output = subprocess.run([NODE, '-e', script], capture_output=True, text=True, timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    def test_an_unused_checked_slot_is_cleared(self):
        result = self.run_js(r'''
const nam = floor({11: {id: ID, checked: true}}, {});
result.reply = attempt(nam, {identity: ID, version: 'original', slots: [11]});
result.cleared = nam.cleared;
''')
        self.assertEqual(result['reply'], {'cleared': [11]})
        self.assertEqual(result['cleared'], [[11]])

    def test_a_version_is_matched_by_its_key(self):
        result = self.run_js(r'''
const nam = floor({12: {id: ID, version: 'light16', checked: true}, 13: {id: ID, checked: true}}, {});
result.light = attempt(nam, {identity: ID, version: 'light16', slots: [12]});
result.wrong = attempt(nam, {identity: ID, version: 'light16', slots: [13]});
result.original = attempt(nam, {identity: ID, version: 'original', slots: [12]});
result.unknown = attempt(nam, {identity: ID, version: 'heavy', slots: [12]});
result.cleared = nam.cleared;
''')
        self.assertEqual(result['light'], {'cleared': [12]})
        self.assertIn('no longer holds', result['wrong']['error'])
        self.assertIn('no longer holds', result['original']['error'])
        self.assertEqual(result['unknown']['error'], 'Unknown capture version.')
        self.assertEqual(result['cleared'], [[12]])

    def test_bad_requests_clear_nothing(self):
        result = self.run_js(r'''
const nam = floor({11: {id: ID, checked: true}}, {});
result.identity = attempt(nam, {identity: 'x', version: 'original', slots: [11]});
for (const [key, slots] of Object.entries({none: [], preview: [128], zero: [0], twice: [11, 11], text: ['11'],
    many: [1, 2, 3, 4, 5, 6, 7, 8, 9], notList: 11})) {
  result[key] = attempt(nam, {identity: ID, version: 'original', slots});
}
result.cleared = nam.cleared;
''')
        self.assertIn('identity', result['identity']['error'])
        for key in ('none', 'preview', 'zero', 'twice', 'text', 'many', 'notList'):
            self.assertEqual(result[key]['error'], 'Unknown slot. Nothing was cleared.', key)
        self.assertEqual(result['cleared'], [])

    def test_a_slot_not_read_back_or_holding_another_capture_is_refused(self):
        result = self.run_js(r'''
const nam = floor({11: {id: ID, checked: false}, 12: {id: 'b'.repeat(64), checked: true}}, {});
result.checking = attempt(nam, {identity: ID, version: 'original', slots: [11]});
result.other = attempt(nam, {identity: ID, version: 'original', slots: [12]});
result.empty = attempt(nam, {identity: ID, version: 'original', slots: [13]});
result.cleared = nam.cleared;
''')
        self.assertIn('still being checked', result['checking']['error'])
        self.assertIn('Slot 12 no longer holds', result['other']['error'])
        self.assertIn('Slot 13 no longer holds', result['empty']['error'])
        self.assertEqual(result['cleared'], [])

    def test_a_slot_something_uses_is_refused(self):
        result = self.run_js(r'''
const held = {id: ID, checked: true};
const nam = floor({11: held, 12: held, 13: held, 14: held, 15: held}, {
  11: {state: 'unknown', preset: '01A'},
  12: {state: 'known', presets: [], favorites: 0, beside: true},
  13: {state: 'known', presets: ['01B Clean', '02C'], favorites: 0},
  14: {state: 'known', presets: [], favorites: 1},
  15: {state: 'known', presets: ['01B Clean'], favorites: 0}});
for (const slot of [11, 12, 13, 14, 15]) result[slot] = attempt(nam, {identity: ID, version: 'original', slots: [slot]}).error;
result.mixed = attempt(nam, {identity: ID, version: 'original', slots: [16, 13]}).error;
result.cleared = nam.cleared;
''')
        self.assertIn('Could not tell whether 01A uses slot 11', result['11'])
        self.assertIn('The loaded preset uses slot 12', result['12'])
        self.assertIn('used by 01B Clean and 1 more', result['13'])
        self.assertIn('favorite plays slot 14', result['14'])
        self.assertEqual(result['15'], 'Slot 15 is used by 01B Clean. Nothing was cleared.')
        self.assertIn('Slot 16 no longer holds', result['mixed'])
        self.assertEqual(result['cleared'], [])            # (every slot is checked before any is cleared)

    def test_hx_edits_own_refusal_is_said(self):
        result = self.run_js(r'''
const held = {id: ID, checked: true};
result.used = attempt(floor({11: held}, {}, () => ({refused: 'used', slots: [11]})), {identity: ID, version: 'original', slots: [11]});
result.other = attempt(floor({11: held}, {}, () => ({refused: 'not-ready'})), {identity: ID, version: 'original', slots: [11]});
''')
        self.assertEqual(result['used']['error'], 'The loaded preset uses that slot. Nothing was cleared.')
        self.assertIn('could not clear', result['other']['error'])

    def test_the_bridge_forwards_what_remove_needs(self):
        result = self.run_js(r'''
const nam = toneNamFromView(view);
nam.slotHolder(11); nam.slotUsers(11); nam.clearSlotsChecked([11, 12]);
result.calls = calls;
''')
        self.assertEqual(result['calls'], [['slotHolder', 11], ['slotUsers', 11], ['clearSlotsChecked', [11, 12]]])

    def test_the_sentences_are_windows_own(self):
        # (one wording on both platforms: the page and tone_preview.py show what floorRemove throws)
        mac = TONE[TONE.index('function toneFloorRemove('):]
        mac = mac[:mac.index('\n}\n')]
        win = VIEW[VIEW.index('  function floorRemove(request) {'):]
        win = win[:win.index('\n  }\n')]
        for sentence in ('no longer holds this version. Nothing was cleared.', 'is still being checked. Try again',
                         'Nothing was cleared.`', 'An HX Edit favorite plays slot', 'Unknown slot. Nothing was cleared.',
                         'HX Edit could not clear the slot right now. Nothing was cleared.'):
            self.assertIn(sentence, win, sentence)
            self.assertIn(sentence, mac, sentence)


@unittest.skipUnless(NODE, 'node is not installed')
class TheExportHold(unittest.TestCase):
    def run_js(self, body):
        piece = TONE[TONE.index('const TONE_VERSION_KEYS'):TONE.index('// HX Edit 3.82 arm64.')]
        output = subprocess.run([NODE, '-e', piece + '\nconst result = {};\n' + body +
                                 '\nconsole.log(JSON.stringify(result));'], capture_output=True, text=True, timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    def test_commands_that_edit_wait_for_the_export(self):
        result = self.run_js(r'''
const idle = {}, previewing = {trial: {slot: 128}};
result.edit = ['audition', 'load', 'use'].map(action => toneLibraryHolds(action, idle));
result.endIdle = ['end', 'close'].map(action => toneLibraryHolds(action, idle));
result.endPlaying = ['end', 'close'].map(action => toneLibraryHolds(action, previewing));
result.none = ['bind', 'floorRemove'].map(action => toneLibraryHolds(action, previewing));
result.sentence = TONE_EXPORT_BUSY; result.wait = TONE_EXPORT_WAIT;
''')
        self.assertEqual(result['edit'], [True] * 3)
        self.assertEqual(result['endIdle'], [False, False])
        self.assertEqual(result['endPlaying'], [True, True])
        self.assertEqual(result['none'], [False, False])
        self.assertEqual(result['wait'], 12000)
        # (Windows' sentence, tone_view.js run)
        self.assertIn(result['sentence'], VIEW)


class TheWiring(unittest.TestCase):
    def body(self, start, end):
        return TONE[TONE.index(start):TONE.index(end)]

    def test_operate_holds_before_the_command_and_lets_go_at_the_reply(self):
        body = self.body('async function operate(', 'function listenCommands(')
        hold = body.index('toneLibraryHolds(request.action, state)) await hold(state, TONE_EXPORT_BUSY)')
        self.assertLess(body.index('if (refused) throw'), hold)
        self.assertLess(hold, body.index("request.action === 'floorRemove'"))
        self.assertLess(hold, body.index("await install(state, request)"))
        finale = body[body.index('} finally {'):]
        self.assertIn('if (state.held) { state.held = false; nam.setWorkflowBusy(false); }', finale)
        self.assertLess(finale.index('nam.setWorkflowBusy(false)'), finale.index("send({type: 'toneReply'"))
        self.assertIn('toneFloorRemove(nam, request)', body)
        self.assertIn('await main(() => toneFloorRemove', body)      # (on HX Edit's thread)

    def test_hold_takes_the_check_first_then_waits(self):
        body = self.body('async function hold(', 'async function letGo(')
        self.assertLess(body.index('nam.setWorkflowBusy(true)'), body.index('nam.inventoryBusy()'))
        self.assertIn('TONE_EXPORT_WAIT', body)
        self.assertIn('throw new Error(sentence)', body)
        for stage in ("'waiting'", "'held'", "'expired'"):
            self.assertIn(stage, body)

    def test_install_lets_the_check_read_back_and_holds_it_again(self):
        body = self.body('async function install(', 'async function hold(')
        wait = body.index("verifiedCaptureSlot(identity, false, version); }, 10000)")
        self.assertLess(body.index('await letGo(state)'), wait)
        self.assertLess(wait, body.index('await hold(state, '))
        self.assertLess(body.index('await hold(state, '), body.index('await place(state, slot)'))
        # (the upload no longer takes the check itself: operate holds it for the whole command)
        self.assertNotIn('setWorkflowBusy(true)', body)
        self.assertNotIn('setWorkflowBusy(false)', body)


if __name__ == '__main__':
    unittest.main()
