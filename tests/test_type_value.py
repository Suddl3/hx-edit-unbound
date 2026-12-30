"""A value typed for a control (pane_controls.js): what the words mean, and what the box sends."""
import json
import unittest

from test_focus_view import NODE, ROOT, run_js, run_js_source

RANGES = [{'lowerBound': 0, 'upperBound': 1000, 'format': '%.0f', 'formatUnits': '%.0f Hz'},
          {'lowerBound': 1000, 'upperBound': 20000.1, 'unitsMultiplier': .001, 'format': '%.0f', 'formatUnits': '%.1f kHz'},
          {'lowerBound': 20000.1, 'upperBound': 99999, 'format': 'Off'}]
SIDES = [{'lowerBound': -999, 'upperBound': -.5, 'unitsMultiplier': -1, 'formatUnits': 'Left %.0f'},
         {'lowerBound': -.5, 'upperBound': .5, 'formatUnits': 'Center'}, {'lowerBound': .5, 'upperBound': 999, 'formatUnits': 'Right %.0f'}]
CONTROLS = {'knob': {'format': '%.1f', 'dspToDisplayScale': 10}, 'cut': {'format': RANGES}, 'pan': {'format': SIDES, 'minimumValue': -100, 'maximumValue': 100},
            'level': {'format': '%+.1f dB'}, 'ratio': {'format': '%.1f:1'}, 'mode': {'isDiscrete': True, 'format': ['A', 'B', 'C']}}
WORLD = 'globalThis.catalog = {controls: %s};' % json.dumps(CONTROLS)
PARAMS = {'knob': [0, 1], 'cut': [100, 20100], 'pan': [0, 1], 'level': [-60, 12], 'ratio': [1, 20]}

PAGE = '''(() => {
  %s
  const sent = [], said = [], values = {Drive: .5, Time: .5, Sync: false, Note: 6};
  globalThis.state = {values, loads: 1, preset: {number: 3}};
  globalThis.ask = (name, v) => sent.push([name, v.key, v.value, v.phase]);
  globalThis.toast = words => said.push(words);
  globalThis.document = {activeElement: null, createElement: () => ({style: {}, setAttribute() {}, focus() {}, select() {}, remove() { node.box = null; }})};
  const node = {style: {}, box: null, querySelector: () => node.box, replaceChildren: box => { node.box = box; }};
  const dial = {classList: {contains: () => false}};
  const el = {querySelector: s => s === '.dial, .track' ? dial : s === '.val' ? node : null, classList: {add() {}, remove() {}}};
  const p = {id: 'Drive', name: 'Drive', display: 'knob', min: 0, max: 1, sync: {switch: 'Sync', note: 'Note', min: 0}};
  let drawn = 0;
  wireControl(el, p, {dsp: 0, id: 'block1'}, () => { drawn += 1; showText(node, text(p)); });
  const key = name => ({key: name, preventDefault() {}, stopPropagation() {}});
  const type = (words, end = 'Enter') => { node.onclick(); node.box.value = words; node.box.onkeydown(key(end)); };
  %s
})()'''


@unittest.skipUnless(NODE, 'node is not installed')
class TypedValueTests(unittest.TestCase):
    def typed(self, display, words, now):
        low, high = PARAMS[display]
        return run_js(['pane_controls.js'], '(() => { %s return typedValue(%s, %s, %s); })()' % (
            WORLD, json.dumps({'id': 'X', 'display': display, 'min': low, 'max': high}), json.dumps(words), now))

    def page(self, code):
        return run_js(['pane_controls.js'], PAGE % (WORLD, code))

    def test_a_number_is_in_the_unit_shown(self):
        for display, words, now, wanted in (('knob', '7.3', .5, .73), ('knob', '7,3', .5, .73), ('level', '-6', 0, -6), ('level', '+3 dB', 0, 3),
                                            ('level', '\u22126 dB', 0, -6), ('cut', '250', 500, 250), ('cut', '2.5', 5000, 2500), ('ratio', '4', 2, 4), ('ratio', '4:1', 2, 4)):
            self.assertAlmostEqual(self.typed(display, words, now), wanted, places=9, msg=words)

    def test_the_words_shown_beside_a_number_count(self):
        for display, words, now, wanted in (('cut', '500 Hz', 5000, 500), ('cut', '1.2k', 500, 1200), ('pan', 'Left 50', .5, .25), ('pan', 'r 50', 0, .75),
                                            ('pan', '-50', .9, .25), ('pan', '50', .1, .75), ('pan', 'center', .9, .5), ('cut', 'off', 500, 20100)):
            self.assertAlmostEqual(self.typed(display, words, now), wanted, places=9, msg=words)

    def test_what_is_no_value_of_the_control_is_none(self):
        for display, words in (('knob', '10.1'), ('knob', '-1'), ('knob', ''), ('knob', 'loud'), ('level', '3 Hz'), ('cut', '5'), ('knob', '1 2')):
            self.assertIsNone(self.typed(display, words, .5 if display == 'knob' else 500), words)

    def test_enter_sends_it_once_and_the_rest_sends_nothing(self):
        found = self.page('''type('7.5'); const one = sent.splice(0); held.clear();
          type('7.5', 'Escape'); node.onclick(); node.box.onblur(); type('5.0');
          return {one, more: sent, open: node.box, said};''')
        self.assertEqual(found, {'one': [['set', 'Drive', .75, 'single']], 'more': [], 'open': None, 'said': []})

    def test_what_does_not_fit_is_said(self):
        self.assertEqual(self.page("type('11'); return [sent, said];"), [[], ['Drive goes from 0.0 to 10.0.']])

    def test_not_for_another_preset(self):
        self.assertEqual(self.page("node.onclick(); node.box.value = '7'; state.loads = 2; node.box.onkeydown(key('Enter')); return sent;"), [])

    def test_a_new_reading_leaves_the_box(self):
        self.assertEqual(self.page("node.onclick(); const box = node.box; showText(node, '1.0'); return [node.box === box, node.textContent];"), [True, None])

    def test_a_note_or_a_position_is_not_typed(self):
        self.assertEqual(self.page("values.Sync = true; node.onclick(); return [node.box, typable({min: 0, max: 2, display: 'mode'})];"), [None, False])

    def test_enter_on_the_control_opens_it_and_a_double_click_is_still_the_default(self):
        self.assertEqual(self.page("dial.onkeydown(key('Enter')); const open = !!node.box; p.default = .2; dial.ondblclick(); return [open, sent];"),
                         [True, [['set', 'Drive', .2, 'single']]])


@unittest.skipUnless(NODE, 'node is not installed')
class HeldValueTests(unittest.TestCase):
    """What the hand set shows for a moment; when that ends the page shows what its state says."""
    def page(self, code):
        world = PAGE % (WORLD + 'globalThis.requestAnimationFrame = f => f(); const real = setTimeout, due = []; '
                        'globalThis.setTimeout = (f, ms) => { const one = [f, ms]; due.push(one); return one; }; '
                        'globalThis.clearTimeout = one => { const i = due.indexOf(one); if (i >= 0) due.splice(i, 1); }; '
                        'const later = () => { for (const [f] of due.splice(0)) f(); }; '
                        'const ends = {}; globalThis.addEventListener = (name, f) => { ends[name] = f; }; globalThis.removeEventListener = name => { delete ends[name]; }; '
                        'let redrawn = 0; globalThis.heldOver = () => { redrawn += 1; };', code)
        return run_js(['pane_controls.js'], world)

    def test_the_state_is_drawn_when_the_hold_ends_whatever_came_meanwhile(self):
        self.assertEqual(self.page("""type('8'); const now = valueOf('Drive'); values.Drive = .2;
          const then = valueOf('Drive'); later(); return [now, then, valueOf('Drive'), redrawn];"""), [.8, .8, .2, 1])

    def test_an_earlier_hold_that_ends_takes_nothing_from_a_drag_going_on(self):
        self.assertEqual(self.page("""type('8'); dial.onpointerdown({button: 0, clientY: 100, pointerId: 1}); dial.onpointermove({clientY: 81});
          later(); const during = valueOf('Drive'); dial.onpointerup(); later(); return [Math.round(during * 1000), valueOf('Drive')];"""), [900, .5])

    def test_a_dial_drawn_anew_while_it_is_held_ends_its_drag_with_the_page(self):
        self.assertEqual(self.page("""dial.onpointerdown({button: 0, clientY: 100, pointerId: 1}); dial.onpointermove({clientY: 81});
          ends.pointerup(); later(); return [sent.map(one => one[3]), valueOf('Drive'), Object.keys(ends)];"""), [['begin', 'move', 'end'], .5, []])

    def test_what_was_begun_for_one_preset_does_nothing_to_the_next(self):
        self.assertEqual(self.page("""dial.onpointerdown({button: 0, clientY: 100, pointerId: 1}); dial.onpointermove({clientY: 81});
          state.preset = {number: 4}; dial.onpointermove({clientY: 60}); dial.onpointerup(); const drag = sent.splice(0).map(one => one[3]);
          dial.onwheel({preventDefault() {}, deltaY: -1}); state.loads = 2; later();
          return [drag, sent.map(one => one[3]), valueOf('Drive')];"""), [['begin', 'move'], ['begin', 'move'], .5])

    def test_ctrl_z_is_a_fields_own_only_after_typing_in_it(self):
        got = run_js_source('const heard = {}; globalThis.addEventListener = (name, f) => { heard[name] = f; };\n' + (ROOT / 'pane_controls.js').read_text(encoding='utf-8'), '''(() => {
          const search = {tagName: 'INPUT', type: 'search'}, box = {tagName: 'INPUT', type: 'text'}, slide = {tagName: 'INPUT', type: 'range'}, out = [];
          const press = target => { let kept = true; heard.keydown({target, ctrlKey: true, key: 'z', preventDefault() { kept = false; }}); return [ownsUndo(target), kept]; };
          globalThis.state = {values: {}}; globalThis.ask = () => {};
          heard.focusin(); out.push(press(search), press(box), press(slide));
          heard.input({target: search}); out.push(press(search)); heard.input({target: box}); out.push(press(box), press(search));
          heard.input({target: search}); setValue({dsp: 0, id: 'block1'}, 'Drive', .5, 'single'); out.push(press(search));
          return out;
        })()''')
        # (the preset's, nothing, the preset's; typed: its own; another field's typing is left; a knob turned since: the preset's)
        self.assertEqual(got, [[False, True], [True, False], [False, True], [True, True], [True, True], [False, True], [False, True]])


if __name__ == '__main__':
    unittest.main()
