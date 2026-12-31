"""A block's Version (docs/AMP-SEND.md "Switching a block's version", built 2026-12-16): on a Floor whose store keeps
every version of an amp at one number, the selected NAM block's panel has one row of segments, one per version of its
amp. A pick keeps the number and changes the block's type (focus_view.checked_version, then target_binding
setModelCapture: the type, the number and the knobs as one undo step). Versions that cannot be picked stay, greyed, with
the reason; a change made on the Floor redraws the row; two Lite blocks of one amp on one DSP say what they both play.
On every other Floor nothing of it is drawn or accepted. No HX Edit, no Floor: node, the simulated store's SUMMARY shape,
and the page drawn by Edge headless."""
import html
import json
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parents[0] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(TESTS))

import focus_view  # noqa: E402
from floor_capture_store import Summary  # noqa: E402
from test_chain_add_failures import ENDS, ENGINE, FULL, LITE  # noqa: E402

NODE = shutil.which('node')
AMP = (ROOT / 'amp_send.js').read_text(encoding='utf-8')
BADGE = (ROOT / 'engine_badge.js').read_text(encoding='utf-8')
PAGE = (ROOT / 'workbench.html').read_text(encoding='utf-8')
L16, L14, PEDAL = 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal'
ID = 'a' * 64

# A little page for amp_send.js's DOM part in node: elements, the page's ask, state, catalog and room
DOM = r"""
const asked = [];
const node = tag => { const n = {tag, className: '', textContent: '', children: [], attrs: {}, dataset: {}, style: {setProperty(k, v) { this[k] = v; }}, title: '', tabIndex: 0,
  append(...k) { for (const c of k) this.children.push(typeof c === 'string' ? {tag: '#text', textContent: c, children: [], attrs: {}} : c); },
  setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return this.attrs[k] ?? null; },
  get childElementCount() { return this.children.length; }, focus() { document.activeElement = this; },
  click() { if (this.onclick) this.onclick({}); } }; return n; };
globalThis.document = {activeElement: null, head: null, getElementById: () => null, querySelector: () => null};
const el = (tag, cls, words) => { const n = node(tag); if (cls) n.className = cls; if (words !== undefined) n.textContent = words; return n; };
const ask = (name, value) => asked.push([name, value]);
let lib = null, state = null, catalog = {loads: {}, models: {}}, dsp = null, options = {}, shownPanel = 'x', drawn = 0;
const drawPanel = () => { drawn++; };
const image = () => el('img');
const libPicture = () => [];
const libFromWords = () => 'file';
const room = block => { const view = dsp && dsp[block.dsp]; return view ? {left: view.budget - view.used + (catalog.loads[block.model] || 0), budget: view.budget} : null; };
const workbenchNamLoad = (loads, symbol) => Number((loads || {})[symbol]);
const text = n => [n.textContent, ...(n.children || []).map(text)].join(' ').replace(/\s+/g, ' ').trim();
const all = (n, test) => [...(test(n) ? [n] : []), ...(n.children || []).flatMap(c => all(c, test))];
const seg = n => all(n, x => x.attrs && x.attrs.role === 'option');
"""

LOADS = {'HD2_AmpNAMLite': 36, L16: 28, L14: 25.75, PEDAL: 7.5, FULL: 1, ENGINE: 75}
MODELS = {m: {} for m in ('HD2_AmpNAMLite', L16, L14, PEDAL, FULL, ENGINE)}


def versions(**states):
    return {v: {'state': states.get(v, 'no'), 'words': ''} for v in ('original', 'light16', 'light14', 'pedal', 'full')}


def world(states, blocks, *, used=(40, 0), spill=None, shown=True, models=MODELS, gear='amp'):
    """The page's names for one amp at number 5 (id ID) and a chain."""
    amps = {'shown': shown, 'rows': {ID: {'num': 5, 'versions': versions(**states), 'todo': {}, 'message': '', 'live': ''}},
            'numbers': {'5': {'id': ID, 'name': 'Copper Lead 50', 'what': 'amp'}}, 'offered': ['original', 'light16', 'light14', 'pedal', 'full']}
    settings = {'categories': [{'pages': [{'rows': [{'id': 128, 'value': spill}]}]}]} if spill else None
    return (f'lib = {json.dumps({"rows": [{"id": ID, "name": "Copper Lead 50", "gear": gear, "icon": ""}], "amps": amps})};\n'
            f'state = {json.dumps({"blocks": blocks, "selected": {"dsp": blocks[0]["dsp"], "id": blocks[0]["id"]}})};\n'
            f'catalog = {json.dumps({"loads": LOADS, "models": models})};\n'
            f'dsp = {json.dumps([{"used": used[0], "budget": 75}, {"used": used[1], "budget": 75}])};\n'
            f'options = {json.dumps({"floorSettings": settings})};\n')


def nam(model, dsp=0, place=1, slot=5, **more):
    return {'dsp': dsp, 'id': f'block{place + 4 * dsp}', 'model': model, 'position': place, 'path': 0, 'enabled': True,
            **({'fullModel': slot} if model == FULL else {'slot': slot}), **more}


def js(source, expression):
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / 'run.cjs'
        script.write_text(source + f'\nprocess.stdout.write(JSON.stringify({expression}));', encoding='utf-8')
        result = subprocess.run([NODE, str(script)], capture_output=True, text=True, timeout=30, encoding='utf-8')
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


def row(states, blocks, expression='', **kw):
    """The row drawn for the first block: its segments [{v, selected, disabled, label}], its text and what was asked."""
    return js(DOM + BADGE + AMP + world(states, blocks, **kw) +
              'const b = state.blocks[0], on = ampCapture(b); let r = ampVersionRow(b, on);\n' + expression,
              '{seg: r ? seg(r).map(o => ({v: o.dataset.v, selected: o.attrs["aria-selected"], disabled: o.attrs["aria-disabled"] || null, '
              'label: o.attrs["aria-label"], tab: o.tabIndex})) : null, text: r ? text(r) : null, role: r ? seg(r).length && all(r, x => x.attrs && x.attrs.role === "listbox").length : 0, '
              'asked, pending: ampSwitch, said: ampSwitchSaid, drawn}')


ALL = dict(original='floor', light16='floor', light14='floor', full='floor')


@unittest.skipUnless(NODE, 'node is not installed')
class RowTests(unittest.TestCase):
    """1. One compact row of segments, the block's own version marked, listbox roles as the number picker's."""

    def test_every_version_of_an_amp_its_own_marked(self):
        got = row(ALL, [nam(L16)])
        self.assertEqual([s['v'] for s in got['seg']], ['original', 'light16', 'light14', 'full'])
        self.assertEqual([s['selected'] for s in got['seg']], ['false', 'true', 'false', 'false'])
        self.assertEqual([s['tab'] for s in got['seg']], [-1, 0, -1, -1])       # (one tab stop: the version on the block)
        self.assertEqual(got['role'], 1)
        self.assertIn('Version', got['text'])
        self.assertIn('Number 5 stays', got['text'])
        self.assertEqual(got['seg'][1]['label'], 'Lite 16, on this block.')

    def test_a_pedal_has_pedal_first_and_its_other_versions(self):
        got = row(dict(original='floor', pedal='floor'), [nam(PEDAL)], gear='pedal')
        self.assertEqual([s['v'] for s in got['seg']], ['pedal', 'original'])
        self.assertEqual(got['seg'][0]['selected'], 'true')

    def test_one_version_only_is_no_row(self):
        self.assertIsNone(row(dict(original='floor'), [nam('HD2_AmpNAMLite')])['seg'])

    def test_the_keys_move_and_pick_as_the_number_pickers(self):
        source = AMP[AMP.index('function ampVersionRow('):AMP.index('// A segment picked')]
        for key in ("'ArrowRight'", "'ArrowLeft'", "'Home'", "'End'", "'Enter'", "' '"):
            self.assertIn(key, source)
        self.assertIn("seg.setAttribute('role', 'listbox')", source)
        self.assertIn("o.setAttribute('role', 'option'); o.setAttribute('aria-selected', String(s.current));", source)
        got = row(ALL, [nam(L16)], "const list = all(r, x => x.attrs.role === 'listbox')[0];\n"
                  "document.activeElement = seg(r)[1]; list.onkeydown({key: 'ArrowRight', preventDefault() {}, stopPropagation() {}});\n"
                  "list.onkeydown({key: 'Enter', preventDefault() {}, stopPropagation() {}});")
        self.assertEqual(got['asked'], [['version', {'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': L14}]])


@unittest.skipUnless(NODE, 'node is not installed')
class PickTests(unittest.TestCase):
    """2. A pick keeps the number and asks for the type; ignored while in flight; a refusal leaves the row and says why."""

    def test_a_pick_keeps_the_number_and_changes_the_type(self):
        got = row(ALL, [nam(L16)], 'seg(r)[2].click();')
        self.assertEqual(got['asked'], [['version', {'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': L14}]])
        self.assertEqual((got['pending']['from'], got['pending']['to'], got['pending']['num']), (L16, L14, 5))
        self.assertEqual(got['drawn'], 1)
        # the Full too: its number is its Model (fullModel)
        got = row(ALL, [nam(FULL)], 'seg(r)[0].click();')
        self.assertEqual(got['asked'], [['version', {'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': 'HD2_AmpNAMLite'}]])

    def test_ignored_while_in_flight(self):
        got = row(ALL, [nam(L16)], 'seg(r)[2].click(); r = ampVersionRow(b, on); seg(r)[0].click(); seg(r)[3].click();')
        self.assertEqual(len(got['asked']), 1)
        self.assertIn('Switching…', got['text'])

    def test_the_block_itself_and_a_greyed_one_ask_nothing(self):
        got = row(dict(ALL, light14='make'), [nam(L16)], 'seg(r)[1].click(); seg(r)[2].click();')
        self.assertEqual(got['asked'], [])

    def test_seen_on_the_new_type_the_switch_is_done(self):
        got = row(ALL, [nam(L16)], "seg(r)[2].click(); state.blocks[0].model = 'HD2_AmpNAMLite14'; ampSwitchReading(state);\n"
                  "r = ampVersionRow(state.blocks[0], ampCapture(state.blocks[0]));")
        self.assertIsNone(got['pending'])
        self.assertEqual([s['selected'] for s in got['seg']], ['false', 'false', 'true', 'false'])

    def test_a_refusal_leaves_the_block_and_the_row_and_says_why(self):
        got = row(ALL, [nam(L16)], "seg(r)[2].click(); ampSwitchRefused('Not enough room on DSP 1.'); ampSwitchReading(state);\n"
                  "r = ampVersionRow(b, on);")
        self.assertIsNone(got['pending'])
        self.assertEqual([s['selected'] for s in got['seg']], ['false', 'true', 'false', 'false'])
        self.assertIn('Not switched: Not enough room on DSP 1.', got['text'])
        self.assertEqual(got['said']['kind'], 'refused')
        # and a pick works again after it
        got = row(ALL, [nam(L16)], "seg(r)[2].click(); ampSwitchRefused('x'); r = ampVersionRow(b, on); seg(r)[0].click();")
        self.assertEqual([a[1]['engine'] for a in got['asked']], [L14, 'HD2_AmpNAMLite'])

    def test_no_answer_at_all_is_given_up_and_said(self):
        got = js(DOM + BADGE + AMP, f'ampSwitchSettle({{from: "{L16}", to: "{L14}", at: 0}}, {{model: "{L16}"}}, AMP_SWITCH_MS + 1)')
        self.assertEqual(got, {'pending': None, 'said': 'HX Edit did not switch the block. It is as it was.'})

    def test_hx_edit_did_not_keep_an_assignment_it_is_said(self):
        before = {'controls': {'Drive': {'controller': 2}, 'Bass': {'controller': 0}}, 'footswitch': {'index': 3},
                  'snapshots': [{'on': True, 'values': {'Drive': 4}}, {'on': False, 'values': {'Drive': 7}}]}
        kept = js(DOM + BADGE + AMP, f'ampSwitchLost({json.dumps(before)}, {json.dumps(before)})')
        self.assertEqual(kept, [])
        after = {'controls': {}, 'footswitch': {}, 'snapshots': [{'on': True, 'values': {'Drive': 5}}, {'on': True, 'values': {'Drive': 5}}]}
        self.assertEqual(js(DOM + BADGE + AMP, f'ampSwitchLost({json.dumps(before)}, {json.dumps(after)})'),
                         ['its footswitch', 'the controller on Drive', 'its snapshot values of Drive', 'its on / off in snapshots'])
        model = {'controls': {'Index': {'controller': 1}}, 'snapshots': [{'values': {'Index': 5}}]}
        self.assertEqual(js(DOM + BADGE + AMP, f'ampSwitchLost({json.dumps(model)}, {{}})'),
                         ['the controller on Model', 'its snapshot values of Model'])
        self.assertEqual(js(DOM + BADGE + AMP, f'ampSwitchLost({json.dumps(before)}, null)'), [])     # (not read: nothing said)
        # (a pedal still there, on another range)
        pedal = lambda low, high: {'controls': {'Index': {'controller': 1, 'min': low, 'max': high}}}
        said = lambda a, b: js(DOM + BADGE + AMP, f'ampSwitchLost({json.dumps(a)}, {json.dumps(b)})')
        self.assertEqual(said(pedal(5, 12), pedal(1, 128)), ['the range on Model'])
        self.assertEqual(said(pedal(5, 12), pedal(5.0, 12.0)), [])


@unittest.skipUnless(NODE, 'node is not installed')
class GreyTests(unittest.TestCase):
    """3. What cannot be picked stays, greyed, with the reason and the existing Send or Make."""

    def facts(self, states, blocks, **kw):
        got = row(states, blocks, **kw)
        return {s['v']: (s['disabled'], s['label']) for s in got['seg']}, got

    def test_not_on_the_floor_offers_send_not_made_offers_make(self):
        facts, got = self.facts(dict(original='floor', light16='pc', light14='make', full='bad'), [nam('HD2_AmpNAMLite')])
        self.assertEqual(facts['light16'], ('true', 'Lite 16, Not on the Floor yet.'))
        self.assertEqual(facts['light14'][0], 'true')
        self.assertIn('Not made yet', facts['light14'][1])
        self.assertIn('Did not arrive', facts['full'][1])
        self.assertIn('Lite 16: Not on the Floor yet Send', got['text'])
        self.assertIn('Make', got['text'])
        # (the amp send's own Send, ampSendNow, and its Make: the dialog itself is test_amp_page's)
        got = row(dict(original='floor', light16='pc', light14='make'), [nam('HD2_AmpNAMLite')],
                  "ampSendNow = (row, n, variants) => asked.push(['send', row.id, n, variants]);\n"
                  "all(r, x => x.tag === 'button' && x.textContent === 'Make')[0].click(); all(r, x => x.tag === 'button' && x.textContent === 'Send')[0].click();")
        self.assertEqual(got['asked'][0], ['levels', {'do': 'optimize', 'arg': ID, 'key': 'light14'}])
        self.assertEqual(got['asked'][1], ['send', ID, 5, ['light16']])

    def test_does_not_fit_the_dsp_by_hx_edits_own_figure(self):
        # DSP 1 at 70 of 75 with this Lite 14 (25.75) on it: 30.75 free for the block, an A2 Lite needs 36, a Lite 16 28
        facts, _ = self.facts(ALL, [nam(L14)], used=(70, 0))
        self.assertEqual(facts['original'][0], 'true')
        self.assertIn('Does not fit DSP 1: HX Edit needs 48% free for it, 41% is free', facts['original'][1])
        self.assertIsNone(facts['light16'][0])

    def test_the_fulls_rules(self):
        cases = (([nam(L16, dsp=1, place=0)], 'A Full goes on path 1 only'),
                 ([nam(L16), nam(FULL, place=3, slot=7)], 'This preset has a NAM A2 Full already'),
                 ([nam(L16), {'dsp': 1, 'id': 'block4', 'model': 'HD2_DelaySimple', 'position': 0}], 'Path 2 must be empty'))
        for blocks, words in cases:
            facts, _ = self.facts(ALL, blocks)
            self.assertEqual(facts['full'][0], 'true', words)
            self.assertIn(words, facts['full'][1])
        facts, _ = self.facts(ALL, [nam(L16)], spill='On')
        self.assertIn('Preset Spillover is on', facts['full'][1])
        facts, _ = self.facts(ALL, [nam(L16)], spill='Off')
        self.assertIsNone(facts['full'][0])
        # the Full's engine on path 2 is no block in the way
        facts, _ = self.facts(ALL, [nam(L16), {'dsp': 1, 'id': 'block4', 'model': ENGINE, 'position': 0}])
        self.assertIsNone(facts['full'][0])

    def test_a_block_this_floor_or_hx_edit_has_not(self):
        facts, _ = self.facts(dict(ALL, light14='noblock'), [nam(L16)])
        self.assertIn('This Floor has no NAM Lite 14 block', facts['light14'][1])
        facts, _ = self.facts(ALL, [nam(L16)], models={m: {} for m in ('HD2_AmpNAMLite', L16, FULL)})
        self.assertIn('HX Edit has no NAM Lite 14 block', facts['light14'][1])


@unittest.skipUnless(NODE, 'node is not installed')
class FloorChangeTests(unittest.TestCase):
    """4. The block's type changed on the Floor (its knob) or in HX Edit: the row follows the reading."""

    def test_the_row_follows_the_blocks_type(self):
        got = row(ALL, [nam(L16)], "state.blocks[0].model = 'HD2_AmpNAMA2Full'; state.blocks[0].fullModel = 5; delete state.blocks[0].slot;\n"
                  "r = ampVersionRow(state.blocks[0], ampCapture(state.blocks[0]));")
        self.assertEqual([s['selected'] for s in got['seg']], ['false', 'false', 'false', 'true'])

    def test_a_change_under_a_switch_in_flight_wins(self):
        got = row(ALL, [nam(L16)], "seg(r)[2].click(); state.blocks[0].model = 'HD2_AmpNAMLite'; ampSwitchReading(state);\n"
                  "r = ampVersionRow(state.blocks[0], ampCapture(state.blocks[0]));")
        self.assertIsNone(got['pending'])
        self.assertIsNone(got['said'])
        self.assertEqual([s['selected'] for s in got['seg']], ['true', 'false', 'false', 'false'])

    def test_the_page_redraws_the_panel_on_a_new_type(self):
        # (drawPanel's key has the block's model, and the reading reaches the row's switch first)
        self.assertIn("const key = JSON.stringify(['block', block.dsp, block.id, block.model,", PAGE)
        self.assertIn("if (typeof ampSwitchReading === 'function') ampSwitchReading(state);", PAGE)
        self.assertIn("if (typeof ampSwitchRefused === 'function') ampSwitchRefused(message.text);", PAGE)


@unittest.skipUnless(NODE, 'node is not installed')
class TwoLiteTests(unittest.TestCase):
    """5. Two Lite blocks of one amp on one DSP: the Floor loads the lightest version and both play it (issue 76)."""

    def test_said_when_it_applies(self):
        got = row(ALL, [nam(L16), nam(L14, place=3)])
        self.assertIn('Two Lite blocks of this amp on DSP 1: the Floor loads its lightest version, Lite 14, and both play it.', got['text'])
        labels = {s['v']: s['label'] for s in got['seg']}
        self.assertIn('Both blocks play Lite 14', labels['original'])
        self.assertNotIn('Both blocks', labels['light14'])
        self.assertNotIn('Both blocks', labels['full'])

    def test_the_panel_does_not_say_the_other_version_plays(self):
        got = js(DOM + BADGE + AMP + world(ALL, [nam(L16), nam(L14, place=3)]), 'text(ampPanel(state.blocks[0]))')
        self.assertNotIn('This NAM Lite 16 block plays its Lite 16.', got)
        self.assertIn('both play it', got)
        got = js(DOM + BADGE + AMP + world(ALL, [nam(L16)]), 'text(ampPanel(state.blocks[0]))')
        self.assertIn('This NAM Lite 16 block plays its Lite 16.', got)

    def test_not_said_on_another_dsp_or_number_or_for_a_pedal(self):
        for blocks in ([nam(L16), nam(L14, dsp=1, place=0)], [nam(L16), nam(L14, place=3, slot=6)], [nam(L16), nam(PEDAL, place=3)]):
            self.assertNotIn('Lite blocks of this amp', row(ALL, blocks)['text'], blocks)


@unittest.skipUnless(NODE, 'node is not installed')
class OnlyOnAVersionFloorTests(unittest.TestCase):
    """6. Shown only when the Floor keeps several versions at a number (amps: version_store); every other Floor as now."""

    def test_nothing_without_amps(self):
        for shown in (False,):
            got = js(DOM + BADGE + AMP + world(ALL, [nam(L16)], shown=shown),
                     '[ampVersionLine(state.blocks[0]), ampPanel(state.blocks[0]), ampCapture(state.blocks[0])]')
            self.assertEqual(got, [None, None, None])
        got = js(DOM + BADGE + AMP + world(ALL, [nam(L16)]).replace('lib = ', 'lib = null; const _x = '), 'ampVersionLine(state.blocks[0])')
        self.assertIsNone(got)

    def test_the_pages_hooks_are_behind_it(self):
        self.assertIn("const versions = taken && typeof ampVersionLine === 'function' ? ampVersionLine(block) : null;", PAGE)
        self.assertIn('const versions = ampVersionRow(block, on); if (versions) box.append(versions);', AMP)
        self.assertLess(AMP.index('const on = ampCapture(block);\n  if (!on) return null;'), AMP.index('ampVersionRow(block, on); if (versions)'))
        self.assertIn('const ampCapture = block => ampsOn() ? ampOnBlock(lib.amps, lib.rows, block, ampFloorList(lib.storeSlots, lib.amps)) : null;', AMP)

    def test_the_launcher_accepts_no_switch_on_another_floor(self):
        self.addCleanup(focus_view.set_version_captures, None)
        focus_view.set_version_captures(None)
        view = CheckedTests.view([nam(L16)])
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': L14}))
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        body = launcher[launcher.index('    def amps_view():'):launcher.index('    memory = None')]
        self.assertLess(body.index('focus_view.set_version_captures(None)'), body.index('if library is None or not floor_firmware.version_store(FLOOR_SEEN):'))
        self.assertLess(body.index('if library is None or not floor_firmware.version_store(FLOOR_SEEN):'), body.index('focus_view.set_version_captures(summary, version_floor=True)'))


LAYOUT = (ROOT / 'workbench_layout.js').read_text(encoding='utf-8')
# workbench_layout.js's rule for the Lite kind beside a NAM A2 Full (workbenchFullBeside), on its own for the row's harness
BESIDE = ("const WORKBENCH_FULL = 'HD2_AmpNAMA2Full';\n" +
          LAYOUT[LAYOUT.index('const WORKBENCH_LITE_KIND'):LAYOUT.index('if (typeof module', LAYOUT.index('function workbenchFullBeside('))])
WORDS = {k: v for k, v in focus_view.BESIDE_FULL_SAYS.items()}       # (the launcher's words: the page's, with a full stop)


def page_words():
    return js(BESIDE, 'WORKBENCH_BESIDE_FULL_WORDS')


@unittest.skipUnless(NODE, 'node is not installed')
class BesideFullTests(unittest.TestCase):
    """Follow-up: the Floor's rules for the Lite kind beside a NAM A2 Full on path 1 (helix-floor/floor/fullnam_cost.py
    PRE_DOC_FN6A, FN6b, PRE_LAYERS_BESIDE_FULL True): one A2 Lite, Lite 16 or Lite 14 beside it, never a NAM Pedal; a
    Full not while path 1 holds a NAM Pedal (that block itself included) or two Lites. Greyed with the reason in the
    Version row, the picker and a Full row; refused with the same words by the launcher (the Captures drawer's drop too)."""

    def beside(self, symbol, target, blocks, models=MODELS):
        return js(BESIDE, f'workbenchFullBeside({json.dumps(symbol)}, {json.dumps(target)}, {json.dumps(blocks)}, {json.dumps(models)})')

    def test_the_launcher_says_the_pages_words(self):
        self.assertEqual({k: v + '.' for k, v in page_words().items()}, WORDS)

    def test_the_rule(self):
        full = nam(FULL, place=3, slot=7)
        place = {'dsp': 0, 'lane': 0, 'place': 5}
        w = page_words()
        cases = ((PEDAL, place, [full], w['pedal']),
                 (PEDAL, nam(LITE), [nam(LITE), full], w['pedal']),                 # (a Lite becoming a Pedal there)
                 (LITE, place, [full], ''),                                          # one Lite beside it
                 (L14, place, [nam(L16), full], w['second']),                       # a second one
                 (L14, nam(L16), [nam(L16), full], ''),                              # the one Lite changing version
                 (L14, nam(L16), [nam(L16), nam(LITE, place=2), full], w['second']),
                 (FULL, place, [nam(PEDAL)], w['fullPedal']),
                 (FULL, nam(PEDAL), [nam(PEDAL)], w['fullOwnPedal']),
                 (FULL, place, [nam(LITE), nam(L16, place=2)], w['fullLites']),
                 (FULL, nam(LITE), [nam(LITE), nam(L16, place=2)], ''),               # (it is one of the two)
                 (FULL, place, [nam(LITE)], ''),
                 (PEDAL, {'dsp': 1, 'lane': 0, 'place': 1}, [full], ''),             # (path 2: the Full's lock, not this rule)
                 (PEDAL, place, [], ''))                                             # no Full, any mix
        for symbol, target, blocks, words in cases:
            self.assertEqual(self.beside(symbol, target, blocks), words, (symbol, target, blocks))

    def test_nothing_changes_on_a_floor_without_the_full(self):
        models = {m: {} for m in ('HD2_AmpNAMLite', L16, L14, PEDAL)}
        self.assertEqual(self.beside(PEDAL, {'dsp': 0, 'lane': 0, 'place': 5}, [nam(FULL, place=3)], models), '')
        self.assertEqual(self.beside(FULL, {'dsp': 0, 'lane': 0, 'place': 5}, [nam(PEDAL)], models), '')

    def test_a_full_row_of_the_drawer(self):
        item = {'variant': 'full', 'slot': 7, 'state': 'ok', 'name': 'Copper'}
        source = LAYOUT + '\nconst models = ' + json.dumps(MODELS) + ';\n'
        place = {'dsp': 0, 'lane': 0, 'place': 5}
        got = js(source, f'[workbenchFullDrop({json.dumps(item)}, {json.dumps(place)}, {json.dumps([nam(PEDAL)])}, models), '
                         f'workbenchFullWhy({json.dumps(item)}, {json.dumps(place)}, {json.dumps([nam(PEDAL)])}, models), '
                         f'workbenchFullWhy({json.dumps(item)}, {json.dumps(place)}, {json.dumps([nam(LITE), nam(L14, place=2)])}, models), '
                         f'workbenchFullDrop({json.dumps(item)}, {json.dumps(place)}, {json.dumps([nam(LITE)])}, models).action]')
        self.assertEqual(got, [None, page_words()['fullPedal'], page_words()['fullLites'], 'add'])

    def row(self, states, blocks, **kw):
        got = js(DOM + BESIDE + BADGE + AMP + world(states, blocks, **kw) + 'const b = state.blocks[0], on = ampCapture(b); let r = ampVersionRow(b, on);\n',
                 '{seg: seg(r).map(o => ({v: o.dataset.v, disabled: o.attrs["aria-disabled"] || null, label: o.attrs["aria-label"]})), text: text(r)}')
        return {s['v']: (s['disabled'], s['label']) for s in got['seg']}, got['text']

    def test_the_version_row_greys_the_pedal_beside_a_full(self):
        facts, words = self.row(dict(original='floor', pedal='floor'), [nam(LITE), nam(FULL, place=3, slot=7)], gear='pedal')
        self.assertEqual(facts['pedal'][0], 'true')
        self.assertIn(page_words()['pedal'], facts['pedal'][1])
        self.assertIn(page_words()['pedal'], words)

    def test_the_version_row_greys_the_full_beside_a_pedal_or_two_lites(self):
        facts, _ = self.row(ALL, [nam(L16), nam(PEDAL, place=2, slot=9)])
        self.assertEqual(facts['full'][0], 'true')
        self.assertIn(page_words()['fullPedal'], facts['full'][1])
        facts, _ = self.row(ALL, [nam(L16), nam(LITE, place=2, slot=9), nam(L14, place=3, slot=8)])
        self.assertIn(page_words()['fullLites'], facts['full'][1])
        facts, _ = self.row(ALL, [nam(L16), nam(LITE, place=2, slot=9)])             # one other Lite: the Full may come
        self.assertIsNone(facts['full'][0])
        facts, _ = self.row(ALL, [nam(L16), nam(FULL, place=3, slot=7)])             # the one Lite beside a Full may switch
        self.assertIsNone(facts['light14'][0])

    def test_the_picker_asks_the_rule(self):
        facts = PAGE[PAGE.index('function choiceFacts('):PAGE.index('// Why a block on path 1 may not become')]
        self.assertEqual(facts.count('besideFull('), 2)                  # (a model card and a capture card)
        self.assertIn("because = inUse ? '' : besideFull(item.symbol, block);", facts)
        # (the Captures drawer's drop or click asks the launcher, which refuses it with the same words, said as a notice)
        self.assertIn("else if (message.type === 'notice') {", PAGE)
        self.assertIn("if (f.full) { toast(f.because ? f.name + ': ' + f.because", PAGE)      # (a greyed card picked: said)


class BesideFullLauncherTests(unittest.TestCase):
    """The launcher refuses the same with the same words (focus_view._full_beside): the Version row, a model, a capture
    and an add; nothing changes on a Floor without the NAM Full."""

    def setUp(self):
        self.addCleanup(focus_view.set_version_captures, None)
        self.addCleanup(focus_view.set_store_captures, False)
        focus_view.set_store_captures(True, [])
        focus_view.set_version_captures(Summary({5: (0b010111, 0x1234)}))   # 5: A2 Lite, Lite 16, Pedal, its Full at file 5
        focus_view.set_store_captures(True, [SimpleNamespace(idx=5, kind=1, layers=None, state='ok')])
        self.addCleanup(focus_view.set_store_captures, False)

    @staticmethod
    def view(blocks, models=(FULL, ENGINE, LITE, L16, L14, PEDAL)):
        return CheckedTests.view(blocks, models)

    @staticmethod
    def notices(view):
        return CheckedTests.notices(view)

    def test_the_version_row(self):
        view = self.view([nam(LITE), nam(FULL, place=3, slot=7)])
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': PEDAL}))
        self.assertEqual(self.notices(view), [WORDS['pedal']])
        view = self.view([nam(LITE), nam(PEDAL, place=2, slot=9)])
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': FULL}))
        self.assertEqual(self.notices(view), [WORDS['fullPedal']])
        view = self.view([nam(PEDAL)])
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': FULL}))
        self.assertEqual(self.notices(view), [WORDS['fullOwnPedal']])
        view = self.view([nam(LITE), nam(L16, place=2, slot=9), nam(L14, place=3, slot=8)])
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': FULL}))
        self.assertEqual(self.notices(view), [WORDS['fullLites']])
        view = self.view([nam(LITE), nam(L16, place=2, slot=9)])                       # one other Lite: allowed
        self.assertEqual(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': FULL})['engine'], FULL)
        view = self.view([nam(LITE), nam(FULL, place=3, slot=7)])                      # the one Lite changes version
        self.assertEqual(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': L16})['engine'], L16)

    def test_a_model_a_capture_and_an_add(self):
        full = nam(FULL, place=3, slot=7)
        view = self.view([nam(LITE), full])
        view._offered = lambda cab: {PEDAL, LITE, L16, FULL}
        self.assertIsNone(view.checked_model({'dsp': 0, 'id': 'block1', 'symbol': PEDAL}))
        self.assertIsNone(view.checked_add({'dsp': 0, 'lane': 0, 'place': 5, 'symbol': PEDAL}))
        self.assertIsNone(view.checked_add({'dsp': 0, 'lane': 0, 'place': 5, 'symbol': L16}))          # a second Lite
        self.assertEqual(self.notices(view), [WORDS['pedal'], WORDS['pedal'], WORDS['second']])
        view = self.view([full, {'dsp': 0, 'id': 'block2', 'model': 'HD2_DelaySimple', 'position': 2, 'path': 0}])
        view._offered = lambda cab: {PEDAL, LITE}
        self.assertEqual(view.checked_add({'dsp': 0, 'lane': 0, 'place': 5, 'symbol': LITE})['symbol'], LITE)    # the one Lite
        view._capture_engine = lambda slot, engine, plays=None: PEDAL
        self.assertIsNone(view.checked_capture({'dsp': 0, 'id': 'block2', 'slot': 5}))                 # a capture on a Pedal
        self.assertEqual(self.notices(view), [WORDS['pedal']])
        view = self.view([nam(PEDAL), {'dsp': 0, 'id': 'block2', 'model': 'HD2_DelaySimple', 'position': 2, 'path': 0}])
        view._offered = lambda cab: {FULL}
        self.assertIsNone(view.checked_model({'dsp': 0, 'id': 'block2', 'symbol': FULL}))
        self.assertEqual(self.notices(view), [WORDS['fullPedal']])

    def test_nothing_changes_on_a_floor_without_the_full(self):
        view = self.view([nam(LITE), nam(L16, place=2, slot=9), nam(PEDAL, place=3)], models=(LITE, L16, PEDAL))
        view._offered = lambda cab: {PEDAL, LITE}
        self.assertEqual(view.checked_add({'dsp': 0, 'lane': 0, 'place': 5, 'symbol': PEDAL})['symbol'], PEDAL)
        self.assertEqual(self.notices(view), [])


class CheckedTests(unittest.TestCase):
    """2. The launcher's check (focus_view.checked_version): the number kept, a version whole at that number, the Full's
    rules; the command is a capture swap that keeps the knobs (keep)."""

    def setUp(self):
        self.addCleanup(focus_view.set_version_captures, None)
        self.addCleanup(focus_view.set_store_captures, False)
        focus_view.set_store_captures(True, [])
        summary = Summary({5: (0b100111, 0x1234), 7: (0b000010, 0x99)})      # 5: file n, A2 Lite, Lite 16, Full; 7: A2 Lite
        summary.bad[5] = 0b100000                                              # (5's Full is damaged)
        focus_view.set_version_captures(summary)

    @staticmethod
    def view(blocks, models=(FULL, ENGINE, LITE, L16, L14)):
        view = focus_view.FocusView.__new__(focus_view.FocusView)
        view.queue = queue.Queue()
        # (block1's assignments as the Workbench reads the selected block: nothing per snapshot, no controller; without a
        # reading the rule refuses, review MEDIUM 5)
        view.state = {'blocks': ENDS + list(blocks), 'irs': [], 'snapshot': 0,
                      'assign': {'dsp': 0, 'id': 'block1', 'controls': {}, 'footswitch': {}, 'snapshots': [{'values': {}} for _ in range(8)]}}
        catalog = {'models': {m: {'params': []} for m in models}, 'lists': [{'name': 'NAM Full', 'folders': [{'name': 'All', 'models': [FULL]}]}]}
        view.catalog = lambda: catalog
        return view

    @staticmethod
    def notices(view):
        found = []
        while not view.queue.empty():
            kind, text = view.queue.get()
            if kind == 'notice':
                found.append(text)
        return found

    def test_the_summary_says_what_each_number_holds_whole(self):
        self.assertEqual(focus_view.STORE_CAPTURES['versions'], {5: frozenset({'original', 'light16'}), 7: frozenset({'original'})})

    def test_a_version_at_the_blocks_number_is_a_swap_that_keeps_the_knobs(self):
        view = self.view([nam(LITE)])
        self.assertEqual(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': L16}),
                         {'action': 'capture', 'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': L16, 'keep': True})
        self.assertEqual(self.notices(view), [])

    def test_refused_and_said(self):
        view = self.view([nam(LITE)])
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': L14}))     # not at 5
        self.assertEqual(self.notices(view), ['Number 5 has no Lite 14. Nothing was changed.'])            # (the Floor's words)
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': FULL}))     # damaged there
        self.assertEqual(self.notices(view), ['Number 5 has no Full. Nothing was changed.'])
        focus_view.set_version_captures(None)
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': L16}))
        self.assertEqual(self.notices(view), [focus_view.FocusView.VERSION_NOT_READ])

    def test_never_another_number_nor_the_same_type_nor_a_block_not_nam(self):
        view = self.view([nam(LITE), {'dsp': 0, 'id': 'block2', 'model': 'HD2_DelaySimple', 'position': 2}])
        for value in ({'dsp': 0, 'id': 'block1', 'slot': 7, 'engine': L16},          # the number stays
                      {'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': LITE},         # its own type
                      {'dsp': 0, 'id': 'block2', 'slot': 5, 'engine': L16},          # not a NAM block
                      {'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': 'HD2_DelaySimple'},
                      {'dsp': 0, 'id': 'block1', 'slot': True, 'engine': L16}, 'block1'):
            self.assertIsNone(view.checked_version(value), value)
        view = self.view([nam(LITE)], models=(LITE,))                                  # HX Edit has no Lite 16
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': L16}))

    def test_a_v0_10_0_copy_at_file_n_counts(self):
        focus_view.set_store_captures(True, [SimpleNamespace(idx=7, kind=2, layers=14, state='ok')])
        view = self.view([nam(LITE, slot=7)])
        self.assertEqual(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 7, 'engine': L14})['engine'], L14)

    def test_the_fulls_rules_apply(self):
        summary = Summary({5: (0b100011, 0x1234)})
        focus_view.set_version_captures(summary)
        view = self.view([nam(LITE)])                                                  # (a Full in place 5 plays nowhere)
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': FULL}))
        self.assertEqual(self.notices(view), ['Number 5 has no Full. Nothing was changed.'])
        focus_view.set_store_captures(True, [SimpleNamespace(idx=5, kind=1, layers=None, state='ok')])    # (file 5 does)
        view = self.view([nam(LITE, dsp=1, place=0)])
        self.assertIsNone(view.checked_version({'dsp': 1, 'id': 'block4', 'slot': 5, 'engine': FULL}))
        self.assertEqual(self.notices(view), [focus_view.FULL_PLACE_SAYS])
        view = self.view([nam(LITE)])
        self.assertEqual(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': FULL})['engine'], FULL)
        # and back from the Full: its number is its Model (fullModel)
        view = self.view([nam(FULL)])
        self.assertEqual(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 5, 'engine': LITE})['engine'], LITE)

    def test_the_launcher_and_the_page_carry_it(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("'version': view.checked_version,", launcher)
        self.assertIn("'capture', 'version', 'add',", launcher)
        self.assertIn("const EDIT_ASKS = new Set(['set', 'model', 'capture', 'version',", PAGE)


# A fake HX Edit for focus_view.js's own swap: a type change takes the block's controllers off, as HX Edit does (a Floor,
# 2026-12-23), and a controller just written starts on the whole range (1..128 for the Model, 0..1 for a knob)
LINKS_FAKE = r"""
const sent = [], writes = [], editor = {isNull: () => false, add: () => ({readS32: () => 0})}, chainBlock = /^block\d{1,2}$/;
const known = [{dsp: 0, id: 'block1', model: FROM, slot: 5, cab: false}], namEngines = ['HD2_AmpNAMLite', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14'];
const keysOf = ['Index', 'Drive', 'Bass'], parameters = {HD2_AmpNAMLite: keysOf, HD2_AmpNAMLite16: keysOf, HD2_AmpNAMLite14: keysOf, HD2_AmpNAMA2Full: keysOf};
let changed = false, onFloor = [], model = FROM;
const endDrag = () => {}, costsNow = () => null, send = m => sent.push(m), finish = () => { writes.push(['finish']); };
const targetBinding = {
  peekModel: () => ({model, index: 5}), peekValue: () => undefined, peekTree: (e, group, key) => tree[group + '|' + key],
  setModelCapture: (e, dsp, id, next) => { if (REFUSED) throw new Error('refused'); model = next;
    for (const k of Object.keys(tree)) if (k.startsWith('controller|') || (FOOT && k.startsWith('footswitch|'))) delete tree[k]; writes.push(['type', next]); return []; },
  writeTree: (e, group, key, value, kind) => { if (BAD && key.endsWith(BAD)) throw new Error('HX Edit refused'); writes.push([key, value, kind]); tree[group + '|' + key] = value;
    if (key.endsWith('.@controller')) { const at = key.slice(0, -'@controller'.length), whole = key.includes('.Index.'); tree['controller|' + at + '@min'] = whole ? 1 : 0; tree['controller|' + at + '@max'] = whole ? 128 : 1; } return true; }};
"""


@unittest.skipUnless(NODE, 'node is not installed')
class LinksTests(unittest.TestCase):
    """A Version switch keeps what a pedal, a footswitch or a MIDI CC moves on the block (focus_view.js versionLinks)."""

    FOCUS = (ROOT / 'focus_view.js').read_text(encoding='utf-8')

    def swap(self, controls=None, foot=None, keep=True, to=L16, refused=False, bad=None, foot_lost=False):
        tree = {f'controller|dsp0.block1.{k}.@{f}': v for k, c in (controls or {}).items() for f, v in c.items()}
        tree.update({f'footswitch|dsp0.block1.@{f}': v for f, v in (foot or {}).items()})
        pure = self.FOCUS.replace("'use strict';", '')
        own = pure[pure.index('  const FOCUS_VERSION_KNOBS = '):pure.index('  // The Workbench changes the chain itself')]
        source = (pure[:pure.index('function installFocusView(')] + f'\nconst FROM = {json.dumps(LITE)}, REFUSED = {json.dumps(refused)}, BAD = {json.dumps(bad)}, FOOT = {json.dumps(foot_lost)}, tree = {json.dumps(tree)};\n'
                  + LINKS_FAKE + own + f"let error = null; try {{ swap({{action: 'capture', dsp: 0, id: 'block1', slot: 5, engine: {json.dumps(to)}, keep: {json.dumps(keep)}}}); }} catch (e) {{ error = e.message; }}\n")
        return js(source, '{writes, tree, error, trace: sent.filter(m => m.stage === "version-links")}')

    def test_every_version_the_launcher_asks_for_gets_in_and_is_the_blocks_type_after(self):
        # (from the launcher's command to the type written: the Full was turned away in between, on a Floor 2026-12-30)
        pure = self.FOCUS.replace("'use strict';", '')
        own = pure[:pure.index('function installFocusView(')] + '\nconst nams = ' + json.dumps([LITE, L16, L14, PEDAL]) + ';\n'
        asked = lambda **value: js(own, f'focusCaptureEngine({json.dumps(value)}, nams)')
        for engine in (LITE, L16, L14, PEDAL, FULL):
            self.assertTrue(asked(action='capture', dsp=0, id='block1', slot=5, engine=engine, keep=True), engine)
        self.assertTrue(asked(action='capture', dsp=0, id='block1', slot=5))
        self.assertFalse(asked(action='capture', dsp=0, id='block1', slot=5, engine=FULL))                # (a plain capture swap)
        self.assertFalse(asked(action='capture', dsp=1, id='block1', slot=5, engine=FULL, keep=True))     # (path 1 only)
        self.assertFalse(asked(action='capture', dsp=0, id='block1', slot=5, engine='HD2_DelaySimple', keep=True))
        command = self.FOCUS[self.FOCUS.index("(value.action === 'capture' && Number.isInteger(value.slot)"):]
        self.assertLess(command.index('focusCaptureEngine(value, namEngines)'), command.index('writes.push('))
        self.assertEqual(self.swap(to=FULL)['writes'][0], ['type', FULL])

    def test_a_pedal_on_the_model_comes_back_with_its_two_amps(self):
        got = self.swap({'Index': {'controller': 1, 'min': 5, 'max': 12}})
        # (after the type and the number: a value written to a control a pedal moves could change its range)
        self.assertEqual(got['writes'], [['type', L16], ['finish'], ['dsp0.block1.Index.@controller', 1, 'enum'],
                                         ['dsp0.block1.Index.@min', 5, 'float'], ['dsp0.block1.Index.@max', 12, 'float']])
        self.assertEqual({k: v for k, v in got['tree'].items()}, {'controller|dsp0.block1.Index.@controller': 1, 'controller|dsp0.block1.Index.@min': 5,
                                                                  'controller|dsp0.block1.Index.@max': 12})
        self.assertEqual((got['error'], got['trace'][0]['failed']), (None, []))

    def test_every_other_link_and_never_snapshots(self):
        got = self.swap({'Index': {'controller': 7, 'min': 12, 'max': 5}, 'Drive': {'controller': 18, 'cc': 64, 'min': 0.25, 'max': 0.75, 'snapshot_disable': True},
                         'Bass': {'controller': 19, 'min': 0, 'max': 1}})
        kept = got['tree']
        self.assertEqual([kept[f'controller|dsp0.block1.{k}'] for k in ('Index.@controller', 'Index.@min', 'Index.@max', 'Drive.@controller', 'Drive.@cc', 'Drive.@min', 'Drive.@max', 'Drive.@snapshot_disable')],
                         [7, 12, 5, 18, 64, 0.25, 0.75, True])
        self.assertFalse([w for w in got['writes'] if '.Bass.' in w[0]])       # (snapshot_amps.js: with each snapshot's values)

    def test_the_blocks_footswitch_only_when_hx_edit_took_it_off(self):
        foot = {'fs_index': 3, 'fs_customlabel': 'Lead', 'fs_customcolor': 4, 'fs_momentary': True, 'cc': 20}
        self.assertEqual(self.swap(foot=foot)['writes'], [['type', L16], ['finish']])
        self.assertEqual(self.swap(foot=foot, foot_lost=True)['writes'][2:], [
            ['dsp0.block1.@fs_index', 3, 'enum'], ['dsp0.block1.@fs_customlabel', 'Lead', 'text'], ['dsp0.block1.@fs_customcolor', 4, 'enum'],
            ['dsp0.block1.@fs_momentary', True, 'bool'], ['dsp0.block1.@cc', 20, 'enum']])

    def test_nothing_without_a_link_a_switch_or_a_type_change(self):
        pedal = {'Index': {'controller': 1, 'min': 5, 'max': 12}}
        self.assertEqual(self.swap()['writes'], [['type', L16], ['finish']])
        self.assertEqual(self.swap(pedal, keep=False)['writes'], [['type', L16], ['finish']])      # (another capture, not a Version switch)
        got = self.swap(pedal, refused=True)
        self.assertEqual((got['writes'], got['error']), ([], 'refused'))

    def test_a_link_hx_edit_refuses_never_stops_the_switch(self):
        got = self.swap({'Index': {'controller': 1, 'min': 5, 'max': 12}}, bad='Index.@min')
        self.assertIsNone(got['error'])
        self.assertEqual(got['trace'][0]['failed'], ['dsp0.block1.Index.@min: HX Edit refused'])
        self.assertEqual(got['tree']['controller|dsp0.block1.Index.@max'], 12)

    def undo(self, controls, after, foot=None):
        """The page's Undo: HX Edit puts the preset back without a NAM block's controllers. after: the type then."""
        tree = {f'controller|dsp0.block1.{k}.@{f}': v for k, c in controls.items() for f, v in c.items()}
        tree.update({f'footswitch|dsp0.block1.@{f}': v for f, v in (foot or {}).items()})
        pure = self.FOCUS.replace("'use strict';", '')
        own = pure[pure.index('  const FOCUS_VERSION_KNOBS = '):pure.index('  // The Workbench changes the chain itself')]
        source = (pure[:pure.index('function installFocusView(')] + f'\nconst FROM = {json.dumps(L16)}, REFUSED = false, BAD = null, FOOT = true, tree = {json.dumps(tree)};\n'
                  + LINKS_FAKE + own + 'const found = undoLinks(editor); for (const k of Object.keys(tree)) delete tree[k];\n'
                  + f'model = {json.dumps(after)}; undoLinksBack(editor, found);\n')
        return js(source, '{writes, tree, found: found.length}')

    def test_undo_and_redo_keep_the_links_of_a_nam_block(self):
        links = {'Index': {'controller': 7, 'min': 5, 'max': 12}, 'Drive': {'controller': 18, 'cc': 64, 'min': 0.25, 'max': 0.75},
                 'Bass': {'controller': 19, 'min': 0, 'max': 1}}
        got = self.undo(links, LITE, {'fs_index': 3})
        kept = got['tree']
        self.assertEqual([kept[f'controller|dsp0.block1.{k}'] for k in ('Index.@controller', 'Index.@min', 'Index.@max', 'Drive.@controller', 'Drive.@cc', 'Drive.@min', 'Drive.@max')],
                         [7, 5, 12, 18, 64, 0.25, 0.75])
        self.assertEqual(kept['footswitch|dsp0.block1.@fs_index'], 3)
        self.assertFalse([w for w in got['writes'] if '.Bass.' in w[0]])       # (never Snapshots)

    def test_undo_writes_nothing_on_a_block_that_is_no_longer_nam_or_had_no_link(self):
        pedal = {'Index': {'controller': 1, 'min': 5, 'max': 12}}
        self.assertEqual(self.undo(pedal, 'HD2_AmpBrit2204')['writes'], [])
        self.assertEqual(self.undo(pedal, None)['writes'], [])                  # (the block is gone)
        self.assertEqual(self.undo({}, LITE), {'writes': [], 'tree': {}, 'found': 0})

    def test_the_pages_undo_reads_the_links_before_the_step_and_not_for_a_look(self):
        page = self.FOCUS[self.FOCUS.index("    } else if (command.action === 'redo' || command.action === 'undo') {"):self.FOCUS.index("    } else if (command.action === 'splitType') {")]
        self.assertLess(page.index('const links = silent ? [] : undoLinks(editor);'), page.index('for (let i = 0; i < over.count; i++) step();'))
        self.assertLess(page.index('} else step();'), page.index('undoLinksBack(editor, links);'))

    def menu(self, blocks, tree, after=None, entry='5181c170020000e8', step='undo'):
        """HX Edit's own Undo or Redo (its Edit menu, Ctrl+Z), with no pane on: nothing of the chain is known, the blocks
        are read from the editor the step runs on. HX Edit's step puts the preset back without a NAM block's controllers.
        blocks, after: {"dsp0.block1": model} before and after the step."""
        pure = self.FOCUS.replace("'use strict';", '')
        own = pure[pure.index('  const FOCUS_VERSION_KNOBS = '):pure.index('  // The Workbench changes the chain itself')]
        fake = LINKS_FAKE.replace("const known = [{dsp: 0, id: 'block1', model: FROM, slot: 5, cab: false}],", 'const known = null,')
        self.assertNotEqual(fake, LINKS_FAKE)
        source = (pure[:pure.index('function installFocusView(')] + f'\nconst FROM = {json.dumps(LITE)}, REFUSED = false, BAD = null, FOOT = false, tree = {json.dumps(tree)};\n'
                  + fake + f"""
let chain = {json.dumps(blocks)}; const hooks = {{}}, seen = [];
targetBinding.peekModel = (e, dsp, id) => {{ seen.push(e); const m = chain['dsp' + dsp + '.' + id]; return m ? {{model: m, index: 5}} : null; }};
const base = {{add: rva => ({{rva, readByteArray: () => Uint8Array.from(Buffer.from({json.dumps(entry)}, 'hex')).buffer}})}};
const Interceptor = {{attach: (at, listener) => {{ hooks[at.rva] = listener; return {{detach() {{}}}}; }}}};
""" + own + f"""
const its = {{name: 'the editor of the step'}}, call = {{context: {{ecx: its}}}}, hook = hooks[{'0x51aaf0' if step == 'undo' else '0x514bb0'}];
if (hook) hook.onEnter.call(call);
for (const k of Object.keys(tree)) if (/^(controller)/.test(k) && chain[k.split('|')[1].split('.').slice(0, 2).join('.')] !== 'HD2_AmpBrit2204') delete tree[k];
chain = {json.dumps(after if after is not None else blocks)};
if (hook) hook.onLeave.call(call);
""")
        return js(source, '{writes, tree, hooks: Object.keys(hooks).map(Number), own: seen.every(e => e === its), trace: sent.map(m => m.stage)}')

    def test_hx_edits_own_undo_and_redo_keep_the_links_with_no_pane_on(self):
        tree = {'controller|dsp0.block1.Index.@controller': 1, 'controller|dsp0.block1.Index.@min': 5, 'controller|dsp0.block1.Index.@max': 12,
                'controller|dsp1.block3.Drive.@controller': 18, 'controller|dsp1.block3.Drive.@min': 0, 'controller|dsp1.block3.Drive.@max': 1,
                'controller|dsp1.block3.Drive.@cc': 64, 'footswitch|dsp0.block1.@fs_index': 3}
        for step in ('undo', 'redo'):
            got = self.menu({'dsp0.block1': L14, 'dsp1.block3': LITE}, dict(tree), {'dsp0.block1': LITE, 'dsp1.block3': LITE}, step=step)
            self.assertEqual(got['tree'], tree)
            self.assertEqual(sorted(got['hooks']), [0x514bb0, 0x51aaf0])
            self.assertTrue(got['own'])                                         # (the editor the step ran on)
            self.assertEqual(got['trace'], ['version-links', 'version-links'])

    def test_hx_edits_own_undo_writes_nothing_where_nothing_was_lost(self):
        stock = {'controller|dsp0.block1.Drive.@controller': 1, 'controller|dsp0.block1.Drive.@min': 0, 'controller|dsp0.block1.Drive.@max': 1}
        self.assertEqual(self.menu({'dsp0.block1': 'HD2_AmpBrit2204'}, dict(stock))['writes'], [])
        self.assertEqual(self.menu({'dsp0.block1': LITE}, {})['writes'], [])
        self.assertEqual(self.menu({'dsp0.block1': LITE}, dict(stock), {})['writes'], [])       # (the block is gone)
        snapshots = {'controller|dsp0.block1.Drive.@controller': 19}
        self.assertEqual(self.menu({'dsp0.block1': LITE}, snapshots)['writes'], [])              # (never Snapshots)

    def test_another_hx_edits_undo_is_left_alone_and_said(self):
        got = self.menu({'dsp0.block1': LITE}, {'controller|dsp0.block1.Drive.@controller': 1}, entry='9090909090909090')
        self.assertEqual((got['hooks'], got['writes'], got['trace']), ([], [], ['undo-links-unavailable']))


class OneUndoStepTests(unittest.TestCase):
    """2. HX Edit's side: the type, the number and the knobs as ONE undo step (target_binding setModelCapture's keep)."""

    BINDING = (ROOT / 'target_binding.js').read_text(encoding='utf-8')
    FOCUS = (ROOT / 'focus_view.js').read_text(encoding='utf-8')

    def body(self, text, start, end):
        return text[text.index(start):text.index(end, text.index(start))]

    def test_the_knobs_are_written_inside_the_models_undo_step(self):
        body = self.body(self.BINDING, '  function setModelCapture(', '  function addModel(')
        opened, closed = body.index('open(editor, 0x80000000);'), body.index('close(editor, result);')
        self.assertLess(opened, body.index("writeValue(editor, dsp, block, key, value, 0)"))
        self.assertLess(body.index('setIndex(editor, dsp, blockName, slot, 0)'), body.index('writeTyped(editor, dsp, blockName, name, writeKind(now.type), was, 0)'))
        self.assertLess(body.index('writeTyped(editor, dsp, blockName, name, writeKind(now.type), was, 0)'), closed)
        self.assertGreater(body.index('WRITE_FLAGS.refresh'), closed)               # (HX Edit's own views: not kept for undo)
        self.assertIn("!(engines.has(symbol) || (keep && symbol === FULL_MODEL))", body)   # (the Full: a Version switch only)
        self.assertIn("k !== 'Index'", body)

    def test_the_workbenchs_swap_keeps_them_for_a_version_switch_only(self):
        swap = self.body(self.FOCUS, '  function swap(command) {', '  // The Workbench changes the chain itself')
        self.assertIn('targetBinding.setModelCapture(editor, block.dsp, block.id, next, command.slot, focusVersionKnobs(editor, block));', swap)
        self.assertIn("if (command.action === 'capture' && command.keep === true) {", swap)
        self.assertLess(swap.index('focusRoom('), swap.index('setModelCapture('))
        knobs = re.search(r"const FOCUS_VERSION_KNOBS = (\[.*?\]);", self.FOCUS).group(1)
        tone = re.search(r"const VERSION_KNOBS = (\[.*?\]);", (ROOT / 'tone_view.js').read_text(encoding='utf-8')).group(1)
        self.assertEqual(knobs, tone)                     # (the same values Put on block keeps)


EDGE = next((path for path in (Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'),
                               Path(r'C:\Program Files\Microsoft\Edge\Application\msedge.exe')) if path.is_file()), None)
# The Workbench page fed made-up amps (location.hash "<layout>/<case>"); the row's place and its segments' overflow
FEED = r"""
window.__errors = [];
addEventListener('error', e => window.__errors.push(String(e.message)));
addEventListener('load', () => {
  try {
    const [lay, kind] = location.hash.slice(1).split('/');
    const knob = (id, name, value) => ({id, name, display: 'knob', value, min: 0, max: 10});
    const params = ['Drive', 'Bass', 'Mid', 'Treble', 'Presence', 'ChVol'].map(k => knob(k, k, 5));
    const m = (name, category) => ({name, category, key: category, tint: [176, 112, 224], pictures: [], params, bypass: true});
    const models = {HD2_AmpNAMLite: m('NAM A2 Lite', 'NAM'), HD2_AmpNAMLite16: m('NAM Lite 16', 'NAM'), HD2_AmpNAMLite14: m('NAM Lite 14', 'NAM'),
      HD2_AmpNAMPedal: m('NAM Pedal', 'NAM'), HD2_AmpNAMA2Full: m('NAM A2 Full', 'NAM Full'), HD2_AmpNAMEngine: m('NAM Full engine', 'NAM Full'),
      HD2_DelaySimple: {name: 'Simple Delay', category: 'Delay', key: 'Delay', tint: [109, 185, 144], pictures: [], params: [knob('Time', 'Time', 4)], bypass: true}};
    receive({type: 'catalog', catalog: {nam: ['HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14'], models, categories: [], ledColors: [],
      loads: %(loads)s, inputs: [], outputs: [], captureTabs: {}, lists: [], controls: {knob: {format: '%%.1f'}}, captures: {pictures: []},
      nam_kinds: [{name: 'NAM Amp', gears: ['amp']}, {name: 'NAM Other', gears: []}], scenes: {}, pictures: {}}});
    const id = 'a'.repeat(64), st = o => Object.fromEntries(['original', 'light16', 'light14', 'pedal', 'full'].map(k => [k, {state: o[k] || 'no', words: ''}]));
    const own = kind === 'grey' ? {original: 'floor', light16: 'pc', light14: 'floor', full: 'make'} : {original: 'floor', light16: 'floor', light14: 'floor', full: 'floor'};
    receive({type: 'library', library: {rows: [{id, name: 'Copper Lead 50', gear: 'amp', gearLabel: 'Amp', icon: ''}],
      amps: {shown: kind !== 'old', read: true, rows: {[id]: {num: 5, versions: st(own), todo: {}, message: '', live: ''}}, numbers: {'5': {id, name: 'Copper Lead 50', what: 'amp'}}, nextFree: 1, used: 1}}});
    const b = (dsp, id, model, position, extra) => ({dsp, id, model, enabled: true, path: 0, position, ...extra});
    const blocks = [b(0, 'block1', kind === 'grey' ? 'HD2_AmpNAMLite14' : 'HD2_AmpNAMLite16', 1, {slot: 5}), b(0, 'block2', 'HD2_DelaySimple', 2)];
    if (kind === 'two') blocks.push(b(0, 'block3', 'HD2_AmpNAMLite14', 3, {slot: 5}));
    receive({type: 'dsp', dsp: [{used: kind === 'grey' ? 70 : 40, budget: 75}, {used: 0, budget: 75}]});
    receive({type: 'options', options: {layout: lay}});
    receive({type: 'state', state: {blocks, selected: {dsp: 0, id: 'block1'}, values: {}, captures: [], preset: {setlist: 0, number: 4, name: 'Demo'},
      presets: null, snapshots: ['A', 'B'], snapshotColors: [1, 2], snapshot: 0, undo: null, tempo: 120, topology: ['A', 'A']}});
  } catch (e) { window.__errors.push(String(e && e.stack || e)); }
  setTimeout(() => {
    const box = e => { if (!e) return null; const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
    const row = document.querySelector('.vsw'), panel = row && (row.closest('.capt') || row.closest('.params'));
    const out = {errors: window.__errors, row: box(row), panel: box(panel), view: [innerWidth, innerHeight], capture: !!document.querySelector('.capt'), capline: (document.querySelector('.capline') || {}).textContent || '',
      overflow: row ? row.scrollWidth > row.clientWidth + 1 : null, why: [...document.querySelectorAll('.vsw-why > div')].map(d => d.scrollWidth > d.clientWidth + 1),
      clipped: row ? [...row.children].map(o => o.querySelector('.w').scrollWidth > o.querySelector('.w').clientWidth + 1) : []};
    const pre = document.createElement('pre'); pre.id = 'facts'; pre.textContent = JSON.stringify(out); document.body.append(pre);
  }, 400);
});
"""


@unittest.skipUnless(EDGE, 'Microsoft Edge is not installed (the page is drawn by it headless)')
class FitTests(unittest.TestCase):
    """1. The row fits at 1366 x 768 and at 1366 at 125 %, in each layout that shows the block panel: the Workbench and
    Rig on stage (the "Amp on this block" panel) and Classic+ (under its capture line). Classic is HX Edit's own."""

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        here = Path(cls.folder.name)
        for name in ROOT.glob('*.js'):
            shutil.copy(name, here / name.name)
        (here / 'feed.js').write_text(FEED % {'loads': json.dumps(LOADS | {'HD2_DelaySimple': 3})}, encoding='utf-8')
        (here / 'workbench.html').write_text(PAGE.replace('</body>', '<script src="feed.js"></script>\n</body>', 1), encoding='utf-8')

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def facts(self, part, scale):
        here = Path(self.folder.name)
        # (headless Edge's window keeps 24 x 92 of its own: the page's viewport is 1366 x 768 at that scale)
        run = [str(EDGE), '--headless=new', '--disable-gpu', '--hide-scrollbars', f'--user-data-dir={here / "profile"}',
               f'--window-size={round(1366 / scale) + 24},{round(768 / scale) + 92}', '--virtual-time-budget=3000',
               f'--force-device-scale-factor={scale}', '--dump-dom', (here / 'workbench.html').as_uri() + '#' + part]
        dom = subprocess.run(run, capture_output=True, timeout=90, text=True, encoding='utf-8').stdout
        found = re.search(r'<pre id="facts">(.*?)</pre>', dom, re.S)
        self.assertTrue(found, 'Edge did not draw the page')
        return json.loads(html.unescape(found.group(1)))

    def test_it_fits_in_every_layout_at_both_sizes(self):
        for scale in (1, 1.25):
            for layout in ('workbench', 'stage', 'classicplus'):
                for kind in ('normal', 'grey', 'two'):
                    with self.subTest(scale=scale, layout=layout, kind=kind):
                        got = self.facts(f'{layout}/{kind}', scale)
                        self.assertEqual(got['errors'], [])
                        self.assertLessEqual(max(abs(got['view'][0] - 1366 / scale), abs(got['view'][1] - 768 / scale)), 1.5, got['view'])
                        self.assertTrue(got['row'], 'no Version row')
                        self.assertFalse(got['overflow'])
                        self.assertFalse(any(got['clipped']), got)
                        self.assertFalse(any(got['why']), got)
                        self.assertGreaterEqual(got['row'][0], got['panel'][0])
                        self.assertLessEqual(got['row'][2], min(got['panel'][2], got['view'][0]))
                        if layout == 'classicplus':          # (its capture line names the amp's number, not "IR slot")
                            self.assertIn('· Number 5 ·', got['capline'])

    def test_another_floor_draws_no_row(self):
        got = self.facts('workbench/old', 1)
        self.assertEqual(got['errors'], [])
        self.assertIsNone(got['row'])
        self.assertTrue(got['capture'])              # (today's "Capture on this block" panel)


if __name__ == '__main__':
    unittest.main()
