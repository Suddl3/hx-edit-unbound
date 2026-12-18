"""Mac phase 3, slice 3-6: the Workbench's preview controls on the Mac's TONE3000 session (tone_macos.js). Which block a
preview plays on while the Workbench covers HX Edit (tone_view.js steerPreview, pagePick, chooseTarget, the
steering fields and sentences of publishTarget, autoBindSelected's aim), the preview's own undo steps for the
Workbench's Undo and unsaved mark (restoreOwnedPreview's finish: previewSteps, previewEnded), End's unbinding
(afterRestore), and the session opened over the Workbench (toneOpen). Node replays of the pure pieces, checked
against Windows' words; the wiring read from the source."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
VIEW = (SRC / 'tone_view.js').read_text(encoding='utf-8')


def windows_sentence(fragment):
    """The whole string literal of tone_view.js that holds fragment (its first use)."""
    at = VIEW.index(fragment)
    left = max(VIEW.rfind("'", 0, at), VIEW.rfind('`', 0, at))
    return VIEW[left + 1:VIEW.index(VIEW[left], at)].replace('\\u2019', '\u2019')


@unittest.skipUnless(NODE, 'node is not installed')
class TheSteering(unittest.TestCase):
    """createToneSteer(host): Windows' rules on the Mac's session state."""

    def run_js(self, body):
        piece = TONE[TONE.index('function toneLibraryOpen('):TONE.index('// HX Edit 3.82 arm64.')]
        script = r'''
const AUDITION_SLOT = 128;
let now = 1000;
const sent = [];
let state = {id: 1, bound: false, version: 3, steer: null, choice: null};
let selected = null, busy = false, held = false, published = 0, unbound = 0;
const host = {
  session: () => state, busy: () => busy, held: () => held, selected: () => selected,
  name: slot => slot === 3 ? 'Deluxe Capture' : slot === 10 ? 'Other Capture' : '',
  send: message => sent.push(message), publish: () => { published++; },
  unbind: s => { unbound++; s.bound = false; s.version += 1; }, now: () => now,
};
const steer = createToneSteer(host);
const nam = (dsp, id, slot, extra = {}) => ({dsp, id, slot, model: 'HD2_AmpNAMLite', path: 0, position: 1, ...extra});
const stages = () => sent.filter(m => m.reason === 'preview-target').map(m => m.stage);
''' + piece + '\nconst result = {};\n' + body + '\nconsole.log(JSON.stringify(result));'
        output = subprocess.run([NODE], input=script, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    def test_the_only_nam_block_is_the_target_and_hx_edit_is_asked_to_select_it(self):
        result = self.run_js(r'''
const first = steer.steer({nams: [nam(0, 'block4', 3)], cursor: {dsp: 0, id: 'block1'}});
result.first = first; result.target = state.steer.target; result.ask = state.steer.ask; result.held = state.steer.held;
result.stages = stages();
// (asked again at once: the same click is not repeated before 1.5 s)
result.again = steer.steer({nams: [nam(0, 'block4', 3)], cursor: {dsp: 0, id: 'block1'}}).click;
now += 1600;
result.retry = steer.steer({nams: [nam(0, 'block4', 3)], cursor: {dsp: 0, id: 'block1'}}).click;
''')
        self.assertEqual(result['first'], {'page': {'dsp': 0, 'id': 'block1'}, 'click': {'dsp': 0, 'id': 'block4'}})
        self.assertEqual((result['target']['dsp'], result['target']['id'], result['target']['name']),
                         (0, 'block4', 'Deluxe Capture'))
        self.assertFalse(result['ask'])
        self.assertTrue(result['held'])                          # (the Workbench keeps showing block1)
        self.assertEqual(result['stages'], ['select'])
        self.assertIsNone(result['again'])
        self.assertEqual(result['retry'], {'dsp': 0, 'id': 'block4'})

    def test_two_nam_blocks_and_none_picked_ask_which(self):
        result = self.run_js(r'''
result.step = steer.steer({nams: [nam(0, 'block4', 3), nam(1, 'block0', 10)], cursor: {dsp: 0, id: 'block1'}});
result.steer = state.steer;
''')
        self.assertEqual(result['step'], {'page': {'dsp': 0, 'id': 'block1'}, 'click': None})
        self.assertIsNone(result['steer']['target'])
        self.assertTrue(result['steer']['ask'])
        self.assertFalse(result['steer']['none'])

    def test_the_workbenchs_own_nam_block_wins(self):
        result = self.run_js(r'''
result.step = steer.steer({nams: [nam(0, 'block4', 3), nam(1, 'block0', 10)], cursor: {dsp: 1, id: 'block0'}});
result.target = state.steer.target.id;
''')
        self.assertEqual(result['step'], {'page': {'dsp': 1, 'id': 'block0'}, 'click': None})
        self.assertEqual(result['target'], 'block0')

    def test_a_pedal_or_lite_block_is_shown_but_never_a_target(self):
        result = self.run_js(r'''
steer.steer({nams: [nam(0, 'block4', 3, {pedal: true}), nam(0, 'block5', 10, {pedal: true, light: true})],
             cursor: {dsp: 0, id: 'block4'}});
result.steer = state.steer;
''')
        self.assertIsNone(result['steer']['target'])
        self.assertTrue(result['steer']['none'])
        self.assertTrue(result['steer']['pedalOnly'])
        self.assertEqual([b['pedal'] for b in result['steer']['nams']], [True, True])

    def test_nothing_is_clicked_while_a_preview_step_runs(self):
        result = self.run_js(r'''
busy = true;
result.step = steer.steer({nams: [nam(0, 'block4', 3)], cursor: {dsp: 0, id: 'block1'}});
''')
        self.assertIsNone(result['step']['click'])

    def test_hx_edit_moved_by_itself_is_followed_not_fought(self):
        result = self.run_js(r'''
steer.steer({nams: [nam(0, 'block4', 3)], cursor: {dsp: 0, id: 'block1'}});           // (asks for block4)
result.moved = steer.steer({nams: [nam(0, 'block4', 3)], cursor: {dsp: 0, id: 'block2'}});   // (the Floor's knob)
result.aside = state.steer.aside; result.target = state.steer.target;
result.stages = stages();
''')
        self.assertEqual(result['moved'], {'page': {'dsp': 0, 'id': 'block2'}, 'click': None})
        self.assertTrue(result['aside'])
        self.assertIsNone(result['target'])
        self.assertEqual(result['stages'], ['select', 'moved-outside'])

    def test_the_session_over_gives_the_workbench_its_block_back(self):
        result = self.run_js(r'''
steer.steer({nams: [nam(0, 'block4', 3)], cursor: {dsp: 0, id: 'block1'}});
result.arrived = steer.steer({nams: [nam(0, 'block4', 3)], cursor: {dsp: 0, id: 'block4'}});
state = null;                                                      // (Close)
result.back = steer.steer({nams: [nam(0, 'block4', 3)], cursor: {dsp: 0, id: 'block4'}});
result.after = steer.steer({nams: [nam(0, 'block4', 3)], cursor: {dsp: 0, id: 'block1'}});
result.stages = stages();
''')
        self.assertEqual(result['arrived'], {'page': {'dsp': 0, 'id': 'block1'}, 'click': None})   # (still held)
        self.assertEqual(result['back'], {'page': {'dsp': 0, 'id': 'block1'}, 'click': {'dsp': 0, 'id': 'block1'}})
        self.assertEqual(result['after'], {'page': {'dsp': 0, 'id': 'block1'}, 'click': None})
        self.assertEqual(result['stages'], ['select', 'hold-back'])

    def test_a_block_picked_in_the_workbench(self):
        result = self.run_js(r'''
const nams = [nam(0, 'block4', 3), nam(1, 'block0', 10)];
state.choice = {dsp: 0, id: 'block4'};
steer.steer({nams, cursor: {dsp: 0, id: 'block1'}});
result.other = steer.pagePick({dsp: 0, id: 'block2'});           // (not a NAM block: the page only)
result.nam = steer.pagePick({dsp: 1, id: 'block0'});             // (a NAM block: it plays there from now on)
result.choice = state.choice;
steer.steer({nams, cursor: {dsp: 1, id: 'block0'}});              // (HX Edit selects it, as focus_view clicks it)
result.target = state.steer.target.id;
busy = true;
result.playing = steer.pagePick({dsp: 0, id: 'block4'});         // (a preview plays: the page only)
result.kept = state.choice;
result.stages = stages();
''')
        self.assertTrue(result['other'])
        self.assertFalse(result['nam'])
        self.assertEqual(result['choice'], {'dsp': 1, 'id': 'block0'})
        self.assertEqual(result['target'], 'block0')
        self.assertTrue(result['playing'])
        self.assertEqual(result['kept'], {'dsp': 1, 'id': 'block0'})
        self.assertEqual(result['stages'], ['select', 'page-only', 'picked-nam', 'page-only'])

    def test_another_preset_forgets_the_choice_and_the_hold(self):
        result = self.run_js(r'''
const nams = [nam(0, 'block4', 3), nam(1, 'block0', 10)];
state.choice = {dsp: 1, id: 'block0'};
steer.steer({nams, cursor: {dsp: 0, id: 'block1'}});
result.before = state.steer.held;
steer.presetChanged();
result.choice = state.choice;
result.after = steer.steer({nams, cursor: {dsp: 0, id: 'block1'}});
result.ask = state.steer.ask;
result.event = [TONE_PRESET_EVENT.test('EditBuffer_PresetChanged'), TONE_PRESET_EVENT.test('EditBuffer_ItemAdded')];
''')
        self.assertTrue(result['before'])
        self.assertIsNone(result['choice'])
        self.assertEqual(result['after'], {'page': {'dsp': 0, 'id': 'block1'}, 'click': None})
        self.assertTrue(result['ask'])
        self.assertEqual(result['event'], [True, False])
        self.assertIn('EditBuffer_(?:TargetDeviceChanged|DevicePresetChanged|PresetChanged|PresetContentsWillChange)',
                      VIEW[VIEW.index('Another preset: the block chosen'):])

    def test_choosing_a_block_refuses_in_windows_words(self):
        result = self.run_js(r'''
const nams = [nam(0, 'block4', 3), nam(1, 'block0', 10), nam(1, 'block1', 11, {pedal: true}),
              nam(1, 'block2', 12, {pedal: true, light: true})];
steer.steer({nams, cursor: {dsp: 0, id: 'block1'}});
const tried = request => { try { steer.choose(request); return ''; } catch (error) { return error.message; } };
result.unknown = tried({dsp: 0, block: 'block9'});
result.pedal = tried({dsp: 1, block: 'block1'});
result.light = tried({dsp: 1, block: 'block2'});
held = true;
result.held = tried({dsp: 0, block: 'block4'});
held = false;
state = null;
result.over = tried({dsp: 0, block: 'block4'});
''')
        self.assertEqual(result['unknown'], windows_sentence('is not one of this preset'))
        self.assertEqual(result['pedal'], windows_sentence('That is a NAM Pedal block'))
        self.assertEqual(result['light'], windows_sentence('That is a NAM Lite 16 / 14 block'))
        self.assertEqual(result['held'], windows_sentence('Stop the preview first'))
        self.assertEqual(result['over'], 'This TONE3000 selection is no longer active.')

    def test_a_block_chosen_unbinds_the_other_one_and_is_the_target(self):
        result = self.run_js(r'''
const nams = [nam(0, 'block4', 3), nam(1, 'block0', 10)];
steer.steer({nams, cursor: {dsp: 0, id: 'block1'}});
state.bound = true; selected = {dsp: 0, id: 'block4'};
steer.choose({dsp: 1, block: 'block0'});
result.choice = state.choice; result.target = state.steer.target.id; result.ask = state.steer.ask;
result.unbound = unbound; result.version = state.version; result.published = published;
result.aim = steer.aim();
// (bound to the chosen block already: nothing unbound)
state.bound = true; selected = {dsp: 1, id: 'block0'};
steer.choose({dsp: 1, block: 'block0'});
result.unboundAgain = unbound;
''')
        self.assertEqual(result['choice'], {'dsp': 1, 'id': 'block0'})
        self.assertEqual(result['target'], 'block0')
        self.assertFalse(result['ask'])
        self.assertEqual((result['unbound'], result['version']), (1, 4))
        self.assertGreaterEqual(result['published'], 1)
        self.assertEqual((result['aim']['dsp'], result['aim']['id']), (1, 'block0'))
        self.assertEqual(result['unboundAgain'], 1)

    def test_a_block_playing_128_keeps_its_own_name_and_slot(self):
        result = self.run_js(r'''
steer.steer({nams: [nam(0, 'block4', 3)], cursor: {dsp: 0, id: 'block4'}});
steer.steer({nams: [nam(0, 'block4', 128)], cursor: {dsp: 0, id: 'block4'}});
result.target = state.steer.target;
''')
        self.assertEqual((result['target']['name'], result['target']['own'], result['target']['slot']),
                         ('Deluxe Capture', 3, 128))


@unittest.skipUnless(NODE, 'node is not installed')
class ThePieces(unittest.TestCase):
    def run_js(self, body):
        piece = TONE[TONE.index('function toneLibraryOpen('):TONE.index('// HX Edit 3.82 arm64.')]
        script = 'const AUDITION_SLOT = 128;\n' + piece + '\nconst result = {};\n' + body + \
            '\nconsole.log(JSON.stringify(result));'
        output = subprocess.run([NODE], input=script, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    def test_the_target_message_carries_the_steering(self):
        result = self.run_js(r'''
const b = {dsp: 0, id: 'block4', name: 'Deluxe Capture', slot: 3, own: 3, lane: 0, enabled: true, pedal: false,
           position: 4, light: false};
const steer = {nams: [b, {...b, id: 'block5', pedal: true}], target: b, ask: false, none: false, held: true};
result.bound = toneLibraryTarget({id: 2, version: 5, bound: true, label: 'L', blockSlot: 3, steer});
result.ask = toneLibraryTarget({id: 2, version: 5, bound: false, steer: {nams: [b, b], target: null, ask: true}});
result.none = toneLibraryTarget({id: 2, version: 5, bound: false, steer: {nams: [], target: null, none: true}});
result.pedal = toneLibraryTarget({id: 2, version: 5, bound: false, steer: {nams: [b], target: null, none: true, pedalOnly: true}});
result.aimed = toneLibraryTarget({id: 2, version: 5, bound: false, steer: {nams: [b], target: b}});
result.plain = toneLibraryTarget({id: 2, version: 5, bound: false});
''')
        bound = result['bound']
        self.assertEqual(bound['choices'][0], {'dsp': 0, 'id': 'block4', 'name': 'Deluxe Capture', 'slot': 3, 'own': 3,
                                               'lane': 0, 'enabled': True, 'pedal': False})
        self.assertTrue(bound['choices'][1]['pedal'])
        self.assertEqual(bound['target']['id'], 'block4')
        self.assertTrue(bound['held'])
        self.assertFalse(bound['ask'])
        self.assertEqual(bound['text'], 'Ready to audition on this NAM block.')
        self.assertTrue(result['ask']['ask'])
        self.assertEqual(result['ask']['text'], windows_sentence('Which block should play it?'))
        self.assertEqual(result['none']['text'], windows_sentence('This preset has no NAM block'))
        self.assertEqual(result['pedal']['text'], windows_sentence('This preset has only NAM Pedal'))
        self.assertEqual(result['aimed']['text'], 'Pick a tone to hear it on Deluxe Capture, Path 1.')
        self.assertIn('Pick a tone to hear it on ${steer.target.name}, Path ${steer.target.dsp + 1}.', VIEW)
        self.assertEqual(result['plain']['text'], 'Select a NAM block to audition.')
        self.assertEqual((result['plain']['choices'], result['plain']['target']), ([], None))

    def test_a_bound_session_does_not_ask(self):
        result = self.run_js(r'''
result.t = toneLibraryTarget({id: 2, version: 5, bound: true, label: 'L', blockSlot: 3, steer: {nams: [], target: null, ask: true}});
''')
        self.assertFalse(result['t']['ask'])           # (Windows: ask && !bound)

    def test_a_session_aimed_elsewhere_does_not_bind_the_selected_block(self):
        result = self.run_js(r'''
const aim = {dsp: 1, id: 'block0'};
result.none = toneSteerAllows(null, {dsp: 0, id: 'block4'}, {bound: false});
result.same = toneSteerAllows(aim, {dsp: 1, id: 'block0'}, {bound: false});
result.other = toneSteerAllows(aim, {dsp: 0, id: 'block4'}, {bound: false});
result.kept = toneSteerAllows(aim, {dsp: 0, id: 'block4', key: 'k'}, {bound: true, valid: true, key: 'k'});
result.nothing = toneSteerAllows(aim, null, {bound: true});
''')
        self.assertEqual(result, {'none': True, 'same': True, 'other': False, 'kept': True, 'nothing': True})

    def test_the_target_command_runs_on_the_mac_now(self):
        result = self.run_js(r'''
result.target = toneLibraryCommand('target');
result.holds = toneLibraryHolds('target', {});
''')
        self.assertEqual(result['target'], '')
        self.assertFalse(result['holds'])

    def test_the_previews_own_undo_steps(self):
        # restoreOwnedPreview's finish: the steps from before the first preview to after the give-back; previewEnded
        # for an End / Close / automatic end that nothing else touched; the next preview counted from undoAfter + 1.
        result = self.run_js(r'''
const back = extra => tonePreviewBack({from: 4, tainted: false, undoAfter: 5, keep: 3, original: 3, after: 6,
                                       action: 'end', context: 2, now: 77, ...extra});
result.end = back({});
result.next = back({action: 'audition'});
result.tainted = back({tainted: true});
result.kept = back({keep: 10});
result.none = back({after: 4});
result.list = tonePreviewStepsAdd([{from: 1, to: 2, context: 1}, {from: 4, to: 6, context: 2}, {from: 8, to: 9, context: 2}],
                                  {from: 4, to: 6, tainted: false, context: 2, at: 77});
const many = [];
for (let i = 0; i < 20; i++) many.push({from: i, to: i + 1, context: 2});
result.many = tonePreviewStepsAdd(many, {from: 50, to: 52, context: 2}).length;
result.taint = [tonePreviewTaint(4, undefined, 4), tonePreviewTaint(4, 6, 6), tonePreviewTaint(4, 6, 7)];
''')
        self.assertEqual(result['end'], {'steps': {'from': 4, 'to': 6, 'tainted': False, 'context': 2, 'at': 77},
                                         'ended': {'from': 4, 'to': 6, 'at': 77}, 'chain': 6})
        self.assertIsNone(result['next']['ended'])
        self.assertEqual(result['next']['chain'], 6)
        self.assertIsNone(result['tainted']['ended'])
        self.assertTrue(result['tainted']['steps']['tainted'])
        self.assertEqual(result['kept'], {'steps': None, 'ended': None, 'chain': None})
        self.assertIsNone(result['none']['steps'])
        self.assertEqual(result['list'], [{'from': 8, 'to': 9, 'context': 2},
                                          {'from': 4, 'to': 6, 'tainted': False, 'context': 2, 'at': 77}])
        self.assertEqual(result['many'], 16)
        self.assertEqual(result['taint'], [False, False, True])

    def test_the_workbench_opens_a_session_at_its_own_place(self):
        result = self.run_js(r'''
const place = {visible: true, x: 10, y: 300, w: 900, h: 400, over: true};
result.start = toneLibraryOpen(null, 77, {visible: false}, 5, false, place);
result.small = toneLibraryOpen(null, 77, {visible: false}, 5, false, {visible: true, w: 30, h: 30});
result.open = toneLibraryOpen({id: 4}, 77, {visible: false}, 5, false, place);
''')
        self.assertEqual(result['start'], {'type': 'toneStart', 'session': 5, 'window': 77, 'bounds': {
            'visible': True, 'x': 10, 'y': 300, 'w': 900, 'h': 400, 'over': True}, 'navigation': True, 'library': False})
        self.assertEqual(result['small']['stage'], 'no-panel')
        self.assertEqual(result['open'], {'type': 'toneFocus', 'session': 4, 'page': 'catalog'})


class TheWiring(unittest.TestCase):
    def body(self, name):
        start = TONE.index(name)
        return TONE[start:TONE.index('\n  }\n', start)]

    def test_tone_view_has_what_focus_view_asks_for(self):
        tail = TONE[TONE.rindex('  return {'):]
        for part in ('cursorBlock', 'steerPreview', 'pagePick', 'previewing', 'previewEnded', 'previewSteps',
                     'forgetPreviewSteps'):
            self.assertIn(part + ':', tail)
        focus = (SRC / 'focus_view.js').read_text(encoding='utf-8')
        for part in ('steerPreview', 'pagePick', 'previewing', 'previewEnded', 'previewSteps', 'forgetPreviewSteps'):
            self.assertIn('toneView.' + part, focus)

    def test_end_unbinds_the_session_as_windows_afterrestore(self):
        operate = self.body('async function operate(')
        end = operate[operate.index("if (request.action === 'end') {"):]
        end = end[:end.index('} else if')]
        self.assertIn('result.ended = true', end)
        self.assertIn('unbindSession(state)', end)
        self.assertIn('active.targetVersion = ++targetVersion', VIEW[VIEW.index('function afterRestore('):])

    def test_the_target_command_chooses_through_the_steering(self):
        operate = self.body('async function operate(')
        self.assertIn("request.action === 'target'", operate)
        self.assertIn('steer.choose(request)', operate)

    def test_bind_library_waits_for_the_aimed_block(self):
        self.assertIn('toneSteerAllows(', self.body('function bindLibrary('))

    def test_the_workbench_opens_the_session_by_message(self):
        self.assertIn("recv('toneOpen'", TONE)
        self.assertIn('listenOpen();', TONE[TONE.rindex('  return {') - 600:])

    def test_the_previews_steps_are_kept_at_each_give_back(self):
        self.assertIn('previewBack(state, request', self.body('async function restore('))
        self.assertIn('previewBack(state, request', self.body('async function restoreTyped('))
        self.assertIn('previewTainted = true', self.body('async function keepSaved('))


if __name__ == '__main__':
    unittest.main()
