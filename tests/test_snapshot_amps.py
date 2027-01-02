"""Amp per snapshot (docs/AMP-SEND.md "Amp per snapshot", built 2026-12-20): a NAM Lite kind block on a version Floor may
play another amp in each snapshot. The switch and the list of the 8 snapshots with the amp of each (snapshot_amps.js),
Change on a row (the Floor goes to that snapshot and the amp is set there), turning it off (which amp stays), the
version change that keeps every snapshot's amp and every snapshot-controlled knob (and says what it could not put
back, with Put back), and nothing else rewritten (decision 4). The page's asks are checked by the launcher
(focus_view.checked_snap_job, checked_version, checked_assign) and run by focus_view.js (focusSnapJobStep).
No HX Edit, no Floor: node, the simulated store's SUMMARY shape, made-up amps."""
import json
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import unittest

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parents[0] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(TESTS))

import focus_view  # noqa: E402
from floor_capture_store import Summary  # noqa: E402
from test_chain_add_failures import ENDS, FULL, LITE  # noqa: E402

NODE = shutil.which('node')
AMP = (ROOT / 'amp_send.js').read_text(encoding='utf-8')
BADGE = (ROOT / 'engine_badge.js').read_text(encoding='utf-8')
SNAP = (ROOT / 'snapshot_amps.js').read_text(encoding='utf-8')
FOCUS = (ROOT / 'focus_view.js').read_text(encoding='utf-8')
RULE = (ROOT / 'amp_rule.js').read_text(encoding='utf-8')
PAGE = (ROOT / 'workbench.html').read_text(encoding='utf-8')
L16, L14, PEDAL = 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14', 'HD2_AmpNAMPedal'
A, B, C, D, E = ('a' * 64, 'b' * 64, 'c' * 64, 'd' * 64, 'e' * 64)
NAMES = ['Clean', 'Crunch', 'Rhythm', 'Lead', 'Solo', 'Ambient', 'Edge', 'Doubler']
NUMBERS = [5, 12, 12, 23, 23, 5, 12, 5]
BASS = [4, 5, 5, 6, 7, 4, 5, 4]
KNOBS = ['Index', 'Drive', 'Bass', 'Mid', 'Treble', 'Presence', 'ChVol']

# A little page for snapshot_amps.js (and amp_send.js) in node: elements, the page's asks, state, catalog
DOM = r"""
const asked = [], confirmed = [];
const node = tag => { const n = {tag, className: '', textContent: '', children: [], attrs: {}, dataset: {}, style: {setProperty(k, v) { this[k] = v; }, cssText: ''},
  title: '', tabIndex: 0, disabled: false, value: '', checked: false, offsetHeight: 100, offsetWidth: 300,
  append(...k) { for (const c of k) this.children.push(typeof c === 'string' ? {tag: '#text', textContent: c, children: [], attrs: {}} : c); },
  replaceChildren(...k) { this.children = []; this.append(...k); }, replaceWith() {}, remove() {}, contains() { return false; },
  setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return this.attrs[k] ?? null; }, querySelector() { return null; },
  get childElementCount() { return this.children.length; }, focus() {}, getBoundingClientRect() { return {left: 0, top: 0, right: 100, bottom: 20}; },
  set innerHTML(h) { this.textContent = String(h).replace(/<[^>]*>/g, ''); }, get innerHTML() { return this.textContent; },
  click() { if (this.onclick) return this.onclick({stopPropagation() {}, preventDefault() {}}); } }; return n; };
globalThis.document = {activeElement: null, head: null, body: node('body'), getElementById: () => null, querySelector: () => null};
globalThis.addEventListener = () => {}; globalThis.removeEventListener = () => {}; globalThis.innerWidth = 1366; globalThis.innerHeight = 768;
const el = (tag, cls, words) => { const n = node(tag); if (cls) n.className = cls; if (words !== undefined) n.textContent = words; return n; };
const ask = (name, value) => asked.push([name, value]);
let lib = null, state = null, catalog = {loads: {}, models: {}}, dsp = null, options = {}, shownPanel = 'x', drawn = 0;
const drawPanel = () => { drawn++; };
const image = () => el('img');
const libPicture = () => [];
const libFromWords = () => 'file';
const confirmBox = async (words, ok) => { confirmed.push([words, ok]); return globalThis.answer !== false; };
const text = n => [n.textContent, ...(n.children || []).map(text)].join(' ').replace(/\s+/g, ' ').trim();
const all = (n, test) => [...(test(n) ? [n] : []), ...(n.children || []).flatMap(c => all(c, test))];
const buttons = (n, words) => all(n, x => x.tag === 'button' && text(x).startsWith(words));
const rows = n => all(n, x => String(x.className).split(' ').includes('sa-r'));
"""


def versions(**states):
    return {v: {'state': states.get(v, 'no'), 'words': ''} for v in ('original', 'light16', 'light14', 'pedal', 'full')}


FLOOR = dict(original='floor', light16='floor', light14='floor')


def world(*, model=L16, numbers=NUMBERS, on=True, bass=BASS, now=1, amps=None, slot=None, extra=''):
    """Five made-up amps (three on the Floor at 5, 12, 23; one in the library to send; one to make), a NAM block on
    path 1 whose Model and Bass change per snapshot, Drive the same in every snapshot."""
    amps = amps or {A: FLOOR, B: FLOOR, C: FLOOR}
    names = {A: 'FNDR BFDRI VB Clean', B: 'BRIT50 Plexi Crunch', C: 'RECTO Modern Lead', D: 'VOX AC30 Chime', E: 'TWEED Bassman Edge'}
    nums = {A: 5, B: 12, C: 23}
    rows = [{'id': i, 'name': n, 'gear': 'amp', 'gearLabel': 'Amp', 'icon': ''} for i, n in names.items()]
    amp_rows = {i: {'num': nums.get(i), 'versions': versions(**amps.get(i, {})), 'todo': {}, 'message': '', 'live': ''} for i in names}
    amp_rows[D]['versions'] = versions(**amps.get(D, dict(original='pc', light16='pc', light14='make')))
    amp_rows[E]['versions'] = versions(**amps.get(E, dict(original='pc', light16='make', light14='make')))
    library = {'rows': rows, 'amps': {'shown': True, 'read': True, 'rows': amp_rows, 'nextFree': 9, 'used': 3,
                                      'numbers': {str(n): {'id': i, 'name': names[i], 'what': 'amp'} for i, n in nums.items()}}}
    block = {'dsp': 0, 'id': 'block1', 'model': model, 'position': 1, 'path': 0, 'enabled': True,
             **({'fullModel': slot or numbers[now]} if model == FULL else {'slot': slot or numbers[now]})}
    controls = {'Index': {'controller': 19}, 'Bass': {'controller': 19}} if on else {'Bass': {'controller': 19}}
    snapshots = [{'on': True, 'values': {'Index': numbers[s] if on else numbers[now], 'Bass': bass[s]}} for s in range(8)]
    params = [{'id': k, 'name': {'ChVol': 'Ch Vol', 'Drive': 'Input', 'Index': 'Model'}.get(k, k), 'min': 0, 'max': 10} for k in KNOBS]
    models = {m: {'name': m, 'params': params, 'bypass': True} for m in ('HD2_AmpNAMLite', L16, L14, PEDAL, FULL)}
    st = {'blocks': [block], 'selected': {'dsp': 0, 'id': 'block1'}, 'snapshots': NAMES, 'snapshot': now, 'preset': {'setlist': 0, 'number': 4, 'name': 'Demo'},
          'values': {'Drive': 6, 'Bass': bass[now], 'Mid': 5, 'Treble': 5, 'Presence': 5, 'ChVol': 5},
          'assign': {'dsp': 0, 'id': 'block1', 'controls': controls, 'footswitch': {}, 'snapshots': snapshots}}
    return (f'lib = {json.dumps(library)};\nstate = {json.dumps(st)};\n'
            f'catalog = {json.dumps({"loads": {}, "models": models})};\n'
            f'dsp = {json.dumps([{"used": 40, "budget": 75}, {"used": 0, "budget": 75}])};\n' + extra)


def page(body, expression, **kw):
    """Runs `body` (may await) on the page with the world, then returns `expression`."""
    source = DOM + BADGE + AMP + SNAP + RULE + world(**kw) + f'\n(async () => {{\nconst b = () => state.blocks[0];\n{body}\nprocess.stdout.write(JSON.stringify({expression}));\n}})().catch(e => {{ process.stderr.write(String(e && e.stack || e)); process.exit(1); }});'
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / 'run.cjs'
        script.write_text(source, encoding='utf-8')
        result = subprocess.run([NODE, str(script)], capture_output=True, text=True, timeout=30, encoding='utf-8')
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


def node_eval(source, expression):
    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / 'run.cjs'
        script.write_text(source + f'\nprocess.stdout.write(JSON.stringify({expression}));', encoding='utf-8')
        result = subprocess.run([NODE, str(script)], capture_output=True, text=True, timeout=30, encoding='utf-8')
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


VIEW = 'const v = snapAmpsView(b());\n'
SHOWN = "{text: v ? text(v) : null, rows: v ? rows(v).map(r => text(r)) : [], sw: v ? all(v, x => x.attrs.role === 'switch').map(x => ({checked: x.attrs['aria-checked'], disabled: x.disabled, title: x.title})) : [], asked}"


@unittest.skipUnless(NODE, 'node is not installed')
class ReadTests(unittest.TestCase):
    """The 8 values and the snapshot-controlled flag of every knob of the block, as HX Edit's record has them."""

    def test_every_knob_its_flag_and_its_eight_values(self):
        got = page('', 'snapControls(state.assign, ' + json.dumps(KNOBS) + ', 8)')
        self.assertEqual(set(got), set(KNOBS))
        self.assertEqual((got['Index']['snap'], got['Index']['values']), (True, NUMBERS))
        self.assertEqual((got['Bass']['snap'], got['Bass']['values']), (True, BASS))
        for key in ('Drive', 'Mid', 'Treble', 'Presence', 'ChVol'):
            self.assertEqual((got[key]['snap'], got[key]['controller']), (False, 0), key)
            self.assertEqual(len(got[key]['values']), 8)

    def test_the_model_per_snapshot_live_where_the_player_is(self):
        # (the snapshot that is on: the block's own number, as the grid shows the live value)
        got = page("state.blocks[0].slot = 9;", 'snapAmpRead(state.assign, b(), 8, 1)')
        self.assertEqual(got['numbers'], [5, 9, 12, 23, 23, 5, 12, 5])
        self.assertTrue(got['on'])
        got = page('', 'snapAmpRead(null, b(), 8, 1)')
        self.assertFalse(got['on'])
        got = page('', 'snapAmpRead(state.assign, b(), 3, 0)')
        self.assertEqual(len(got['numbers']), 3)

    def test_the_script_reads_the_model_with_the_other_knobs(self):
        # (focusAssign reads every catalog parameter of the block, the Model's Index too: frida_options)
        names = focus_view.frida_options({L16: {'params': [{'id': k} for k in KNOBS]}})['focusParameters'][L16]
        self.assertIn('Index', names)
        got = node_eval(FOCUS.replace("'use strict';", ''), "focusAssign((g, k) => ({controller: {'dsp0.block1.Index.@controller': 19}, snapshot3: {'controllers.dsp0.block1.Index.@value': 23}}[g] || {})[k], {dsp: 0, id: 'block1'}, ['Index'])")
        self.assertEqual(got['controls']['Index'], {'controller': 19})
        self.assertEqual(got['snapshots'][3]['values'], {'Index': 23})


@unittest.skipUnless(NODE, 'node is not installed')
class PanelTests(unittest.TestCase):
    """The panel's states: off, on, an amp to send, an amp without the version, the NAM A2 Full refused."""

    def test_on_lists_the_snapshots_by_name_with_the_amp_by_name(self):
        got = page(VIEW, SHOWN)
        self.assertIn('Amp in each snapshot 3 amps in 8 snapshots', got['text'])
        self.assertEqual(got['sw'], [{'checked': 'true', 'disabled': False, 'title': 'Give this block its own amp in each snapshot.'}])
        self.assertEqual(len(got['rows']), 8)
        self.assertTrue(got['rows'][1].startswith('2 Crunch BRIT50 Plexi Crunch No. 12 Lite 16 on the Floor Change'), got['rows'][1])
        self.assertTrue(got['rows'][4].startswith('5 Solo RECTO Modern Lead No. 23'))
        self.assertIn('Change switches to that snapshot so you hear the amp. Every amp plays as Lite 16, this block’s version.', got['text'])
        cls = page(VIEW, "rows(v).map(r => r.className)")
        self.assertEqual(cls[:3], ['sa-r', 'sa-r cur', 'sa-r same'])   # (the snapshot on; Rhythm repeats Crunch's amp: greyed)
        self.assertNotRegex(got['text'].lower(), r'\block|unlock|knob')   # (nothing about the Floor's locked knob)

    def test_off_says_one_amp_and_the_switch_asks_nothing_else(self):
        got = page(VIEW, SHOWN, on=False)
        self.assertIn('Same in every snapshot: BRIT50 Plexi Crunch No. 12', got['text'])
        self.assertEqual(got['rows'], [])
        self.assertEqual(got['sw'][0]['checked'], 'false')
        got = page(VIEW + "all(v, x => x.attrs.role === 'switch')[0].click();", 'asked', on=False)
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0][0], 'snapJob')
        self.assertEqual({k: got[0][1][k] for k in ('controllers', 'steps', 'back')}, {'controllers': {'Index': 19}, 'steps': [], 'back': False})

    def test_an_amp_to_send_and_an_amp_without_the_version(self):
        amps = {A: FLOOR, B: FLOOR, C: dict(original='floor', light16='pc')}
        got = page(VIEW, SHOWN, amps=amps)
        self.assertIn('RECTO Modern Lead No. 23 Lite 16 not sent yet', got['rows'][3])
        amps = {A: FLOOR, B: FLOOR, C: dict(original='floor', light16='make')}
        got = page(VIEW, SHOWN, amps=amps)
        self.assertIn('RECTO Modern Lead No. 23 No Lite 16 yet', got['rows'][3])
        # the amp list: on the Floor first, then the library: Send and use, Make
        got = page("snapPop = {dsp: 0, id: 'block1', s: 4, ask: null, copy: null, query: ''}; const p = snapPopBox(b());",
                   "all(p, x => x.attrs.role === 'option' || /^g$/.test(x.className)).map(x => text(x))")
        self.assertEqual(got[:4], ['On the Floor as Lite 16', 'FNDR BFDRI VB Clean No. 5', 'BRIT50 Plexi Crunch No. 12', 'RECTO Modern Lead No. 23 · now'])
        self.assertEqual(got[4:7], ['In your library', 'VOX AC30 Chime Not on the Floor', 'TWEED Bassman Edge No Lite 16 yet: Make (about 6 min)'])
        self.assertIn('Use this amp in all snapshots No. 23', got)

    def test_send_and_use_asks_first_then_sends_and_uses_only_once_it_is_there(self):
        body = ("snapPop = {dsp: 0, id: 'block1', s: 4, ask: null, copy: null, query: ''}; let p = snapPopBox(b());\n"
                "all(p, x => x.attrs.role === 'option' && text(x).startsWith('VOX'))[0].click(); p = snapPopBox(b());\n"
                "const words = text(all(p, x => x.className === 'ask')[0]);\n"
                "buttons(p, 'Send and use')[0].click();\n"
                "const sent = asked.slice();\n"
                "lib.amps.rows['" + D + "'].versions.light16.state = 'floor'; lib.amps.rows['" + D + "'].num = 9; snapAmpsLibrary();\n")
        got = page(body, '{words, sent, after: asked.slice(sent.length)}')
        self.assertIn('Send VOX AC30 Chime to number 9, then use it in Solo? It goes as Lite 16 and A2 Lite. The Floor keeps playing while it is sent.', got['words'])
        self.assertEqual(got['sent'], [['library', {'do': 'ampSend', 'id': D, 'value': {'num': 9, 'variants': ['original', 'light16'], 'replace': False}}]])
        self.assertEqual(got['after'][0][0], 'snapJob')
        self.assertEqual(got['after'][0][1]['steps'], [{'snapshot': 4, 'values': {'Index': 9}}])
        # a send that waits for the close, or does not arrive: nothing is put in the snapshot, and it is said
        body2 = body.split('lib.amps.rows')[0] + "snapAmpsDone({id: '" + D + "', ok: true, queued: true});\n"
        got = page(body2, '{asked, said: snapSaid}')
        self.assertEqual([a[0] for a in got['asked']], ['library'])
        self.assertIn('goes to the Floor when HX Edit Unbound closes. Nothing was changed in Solo.', got['said']['text'])

    def test_the_full_is_refused(self):
        got = page(VIEW, SHOWN, model=FULL, on=False)
        self.assertEqual(got['sw'][0]['disabled'], True)
        self.assertEqual(got['sw'][0]['title'], 'A Full holds one amp at a time.')
        self.assertIn('A Full holds one amp at a time.', got['text'])
        got = page(VIEW + "all(v, x => x.attrs.role === 'switch')[0].click(); snapTurnOn(b());", 'asked', model=FULL, on=False)
        self.assertEqual(got, [])

    FULLS = {A: dict(FLOOR, full='floor'), B: dict(FLOOR, full='floor'), C: dict(FLOOR, full='floor')}
    HELD = "lib.amps.held = {5: ['original', 'full'], 12: ['original', 'full'], 23: ['original', 'full']};\n"

    def test_a_full_whose_amp_changes_per_snapshot_is_listed(self):
        """The Floor's Version knob can make such a block a Full and keeps its amps per snapshot: they are shown, not changed here."""
        got = page(VIEW, SHOWN, model=FULL, amps=self.FULLS)
        self.assertEqual(len(got['rows']), 8)
        self.assertIn('BRIT50 Plexi Crunch', got['rows'][1])
        self.assertNotIn('one amp at a time', got['text'])
        self.assertEqual((got['sw'][0]['checked'], got['sw'][0]['disabled']), ('true', True))
        got = page(VIEW, "all(v, x => /Change the amp/.test(x.attrs['aria-label'] || '')).map(x => x.disabled)", model=FULL, amps=self.FULLS)
        self.assertEqual(got, [True] * 8)
        got = page("const p = ampPanel(b());", 'text(p)', model=FULL, amps=self.FULLS)
        self.assertIn('Amp on this block Per snapshot', got)
        self.assertIn('12 BRIT50 Plexi Crunch snapshots 2 · 3 · 7', got)
        self.assertIn('All 3 amps have a Full on the Floor.', got)
        self.assertNotIn('Change amp in', got)
        self.assertIn('Change amp Open the NAM library', got)

    def test_such_a_full_goes_back_to_a_lite_with_every_amp(self):
        body = self.HELD + "const r = ampVersionRow(b(), ampCapture(b())); const seg = all(r, x => x.dataset && x.dataset.v === 'original')[0]; seg.click();"
        got = page(body, "{dis: seg.attrs['aria-disabled'] || null, to: snapCheck && snapCheck.to, rule: snapRule(b(), 'original').check, amp: snapRule(b(), 'original').amp}", model=FULL, amps=self.FULLS)
        self.assertEqual((got['dis'], got['to'], got['amp']), (None, 'original', 12))
        self.assertEqual((got['rule']['ok'], got['rule']['unread']), (True, False))
        got = page(body + "snapSwitch(b(), 'HD2_AmpNAMLite');", 'asked', model=FULL, amps=self.FULLS)
        self.assertEqual(got[0][0], 'version')
        self.assertEqual((got[0][1]['slot'], got[0][1]['engine']), (12, 'HD2_AmpNAMLite'))
        lacks = self.HELD.replace("23: ['original', 'full']", "23: ['full']")
        got = page(lacks, "snapRule(b(), 'original').check", model=FULL, amps=self.FULLS)
        self.assertEqual((got['ok'], got['blocking']), (False, [3, 4]))

    def test_only_on_a_version_floor(self):
        got = page('lib.amps.shown = false;' + VIEW, '{v: v === null, panel: snapAmpsPanel(b()) === null, on: snapAmpsOn(b())}')
        self.assertEqual(got, {'v': True, 'panel': True, 'on': False})
        self.assertIn('const amps = typeof snapAmpsView === \'function\' ? snapAmpsView(block) : null;', PAGE)
        self.assertLess(PAGE.index('<script src="amp_send.js">'), PAGE.index('<script src="snapshot_amps.js">'))

    def test_the_side_panel_lists_the_amps_and_their_snapshots(self):
        got = page("const p = ampPanel(b());", "text(p)")
        self.assertIn('Amp on this block Per snapshot', got)
        self.assertIn('5 FNDR BFDRI VB Clean snapshots 1 · 6 · 8 12 BRIT50 Plexi Crunch snapshots 2 · 3 · 7 23 RECTO Modern Lead snapshots 4 · 5', got)
        self.assertIn('For every amp', got)
        self.assertIn('All 3 amps have a Lite 16 on the Floor.', got)
        self.assertIn('Change amp in Crunch', got)


@unittest.skipUnless(NODE, 'node is not installed')
class ChangeTests(unittest.TestCase):
    """Change on a row: the Floor goes to that snapshot and the amp is set there (the Model only), and it stays there."""

    def test_change_on_another_row(self):
        body = ("snapPop = {dsp: 0, id: 'block1', s: 4, ask: null, copy: null, query: ''}; const p = snapPopBox(b());\n"
                "all(p, x => x.attrs.role === 'option' && text(x).startsWith('BRIT50'))[0].click();")
        got = page(body, '{asked, job: snapJobNow}')
        self.assertEqual(len(got['asked']), 1)
        name, value = got['asked'][0]
        self.assertEqual(name, 'snapJob')
        self.assertEqual({k: value[k] for k in ('dsp', 'id', 'controllers', 'steps', 'back')},
                         {'dsp': 0, 'id': 'block1', 'controllers': {}, 'steps': [{'snapshot': 4, 'values': {'Index': 12}}], 'back': False})
        self.assertEqual(got['job']['kind'], 'change')

    def test_the_job_ends_and_the_block_is_read_back(self):
        body = ("snapChange(b(), 4, 12); const token = snapJobNow.token;\n"
                "state.snapshot = 4; state.blocks[0].slot = 12; state.snapJob = {token, done: true, failed: [], written: [4]}; snapAmpsReading(state);\n")
        got = page(body, '{job: snapJobNow, said: snapSaid}')
        self.assertEqual(got, {'job': None, 'said': None})
        body = ("snapChange(b(), 4, 12); const token = snapJobNow.token;\n"
                "state.snapshot = 4; state.blocks[0].slot = 23; state.snapJob = {token, done: true, failed: [], written: [4]}; snapAmpsReading(state);\n")
        got = page(body, 'snapSaid')
        self.assertEqual(got['text'], 'The amp in Solo reads No. 23, not No. 12. Check it on the Floor.')

    def test_one_change_at_a_time(self):
        got = page('snapChange(b(), 4, 12); snapChange(b(), 3, 5); snapTurnOn(b());', 'asked.length')
        self.assertEqual(got, 1)

    def test_use_in_all_snapshots_is_warned_and_comes_back(self):
        got = page('await snapBulk(b(), 23, [0, 1, 2, 3, 4, 5, 6, 7]);', '{confirmed, asked}')
        self.assertEqual(got['confirmed'], [['Sets 6 snapshots. The Floor steps through them for about 15 seconds and comes back to Crunch.', 'Set them']])
        value = got['asked'][0][1]
        self.assertEqual(value['back'], True)
        self.assertEqual([s['snapshot'] for s in value['steps']], [0, 1, 2, 5, 6, 7])
        self.assertTrue(all(s['values'] == {'Index': 23} for s in value['steps']))
        got = page('globalThis.answer = false; await snapBulk(b(), 23, [0, 1]);', 'asked')
        self.assertEqual(got, [])                   # (Cancel: nothing)

    def test_a_bulk_job_ends_with_put_back(self):
        body = ("await snapBulk(b(), 23, [0, 6]); const token = snapJobNow.token;\n"
                "state.assign.snapshots[0].values.Index = 23; state.snapJob = {token, done: true, failed: [{snapshot: 6, why: 'not-landed'}], written: [0]}; snapAmpsReading(state);\n"
                "const said = snapSaid; asked.length = 0; await snapPutBack(b(), said.back);")
        got = page(body, '{said, asked}')
        self.assertEqual(got['said']['text'], 'Not set in Edge. The others are.')
        self.assertEqual(got['asked'][0][1]['steps'], [{'snapshot': 0, 'values': {'Index': 5}}, {'snapshot': 6, 'values': {'Index': 12}}])


@unittest.skipUnless(NODE, 'node is not installed')
class OffTests(unittest.TestCase):
    """Turning it off asks which amp stays, the one playing picked first; then the controller goes and that amp stays."""

    def test_keep_which_amp(self):
        body = VIEW + "all(v, x => x.attrs.role === 'switch')[0].click(); const w = snapAmpsView(b());"
        got = page(body, "{text: text(all(w, x => x.className === 'sa-keep')[0]), pri: buttons(w, 'BRIT50')[0].className, asked}")
        self.assertTrue(got['text'].startswith('Keep which amp? BRIT50 Plexi Crunch (playing now) FNDR BFDRI VB Clean RECTO Modern Lead Cancel'), got['text'])
        self.assertIn('pri', got['pri'])
        self.assertEqual(got['asked'], [])

    def test_keeping_the_playing_amp_writes_no_amp(self):
        got = page("snapKeep = {dsp: 0, id: 'block1', keep: 12}; const w = snapAmpsView(b()); buttons(w, 'BRIT50')[0].click();", 'asked[0][1]')
        self.assertEqual({k: got[k] for k in ('controllers', 'steps')}, {'controllers': {'Index': 0}, 'steps': []})

    def test_keeping_another_amp_writes_it_where_the_player_is(self):
        got = page("snapKeep = {dsp: 0, id: 'block1', keep: 12}; const w = snapAmpsView(b()); buttons(w, 'RECTO')[0].click();", 'asked[0][1]')
        self.assertEqual({k: got[k] for k in ('controllers', 'steps')}, {'controllers': {'Index': 0}, 'steps': [{'snapshot': 1, 'values': {'Index': 23}}]})

    def test_turned_on_and_a_snapshot_kept_another_amp_is_said(self):
        body = ("snapTurnOn(b()); const token = snapJobNow.token;\n"
                "state.assign.controls.Index = {controller: 19}; state.snapJob = {token, done: true, failed: [], written: []}; snapAmpsReading(state);")
        got = page(body, 'snapSaid', on=False, numbers=[12, 12, 12, 7, 12, 12, 12, 12])
        self.assertIsNone(got)                     # (on: every snapshot plays the amp playing now)
        body = body.replace('state.snapJob', 'state.assign.snapshots[3].values.Index = 7; state.snapJob')
        got = page(body, 'snapSaid', on=False)
        self.assertEqual(got['text'], '1 snapshot plays another amp: Lead.')
        self.assertEqual(got['back'], {'kind': 'useAll', 'num': 12})


def assign(numbers=NUMBERS, bass=BASS, index=True, bass_by=True, on=(True,) * 8):
    controls = {**({'Index': {'controller': 19}} if index else {}), **({'Bass': {'controller': 19}} if bass_by else {})}
    return {'dsp': 0, 'id': 'block1', 'controls': controls, 'footswitch': {},
            'snapshots': [{'on': on[s], 'values': {'Index': numbers[s], 'Bass': bass[s]}} for s in range(8)]}


@unittest.skipUnless(NODE, 'node is not installed')
class VersionTests(unittest.TestCase):
    """A version change with several amps: every amp checked, the block changed, every snapshot put back as it was."""

    def test_the_version_row_checks_every_amp_first(self):
        amps = {A: FLOOR, B: dict(original='floor', light16='floor', light14='make'), C: dict(original='floor', light16='floor', light14='pc')}
        body = ("const on = ampCapture(b()); const r = ampVersionRow(b(), on); const segs = all(r, x => x.attrs.role === 'option');\n"
                "const head = text(r); segs[2].click(); const box = snapAmpsPanel(b()).check; const v = snapAmpsView(b());")
        got = page(body, "{head, segs: segs.map(s => [s.dataset.v, s.attrs['aria-disabled'] || null]), check: text(box), switchOff: buttons(box, 'Switch')[0].disabled, asked, rows: rows(v).map(r => text(r)), sum: text(v)}", amps=amps)
        self.assertIn('Version For every amp', got['head'])
        self.assertEqual(got['segs'][2], ['light14', None])              # (pickable: the check comes first)
        self.assertEqual(got['asked'], [])                               # (nothing changes until Switch)
        self.assertIn('Switch to Lite 14? FNDR BFDRI VB Clean on the Floor BRIT50 Plexi Crunch Make (about 5 min) RECTO Modern Lead Send', got['check'])
        self.assertIn('Make and send, then switch', got['check'])
        self.assertTrue(got['switchOff'])
        self.assertIn('Switching this block to Lite 14: checking its 3 amps', got['sum'])
        self.assertIn('BRIT50 Plexi Crunch No. 12 No Lite 14 yet', got['rows'][1])
        self.assertIn('RECTO Modern Lead No. 23 Lite 14 not sent yet', got['rows'][3])
        # Make and Send only on a click, each its own ask
        got = page(body + "buttons(box, 'Send')[0].click(); buttons(box, 'Make')[0].click();", 'asked', amps=amps)
        self.assertEqual(got, [['library', {'do': 'ampSend', 'id': C, 'value': {'num': 23, 'variants': ['light14'], 'replace': False}}],
                               ['levels', {'do': 'optimize', 'arg': B, 'key': 'light14'}]])

    def test_the_full_is_not_a_version_per_snapshot(self):
        amps = {A: dict(FLOOR, full='floor'), B: dict(FLOOR, full='floor'), C: dict(FLOOR, full='floor')}
        got = page("const r = ampVersionRow(b(), ampCapture(b())); const full = all(r, x => x.dataset && x.dataset.v === 'full')[0]; full.click();",
                   "{dis: full.attrs['aria-disabled'], label: full.attrs['aria-label'], asked}", amps=amps)
        self.assertEqual(got['dis'], 'true')
        self.assertIn('A Full holds one amp at a time', got['label'])
        self.assertEqual(got['asked'], [])

    SWITCH = ("const on = ampCapture(b()); const r = ampVersionRow(b(), on); all(r, x => x.attrs.role === 'option')[2].click();\n"
              "buttons(snapAmpsPanel(b()).check, 'Switch')[0].click();\n"
              "const first = asked.slice(); asked.length = 0;\n")

    def landed(self, after, extra=''):
        # the block on Lite 14, its assignments as HX Edit's reading has them after the type change
        return (self.SWITCH + f"state.blocks[0].model = '{L14}'; state.assign = {json.dumps(after)}; snapAmpsReading(state);\n"
                "const restore = asked.slice(); const token = snapJobNow && snapJobNow.token;\n" + extra)

    def test_switch_then_every_snapshot_put_back(self):
        # HX Edit dropped the Model's link (every snapshot on the amp playing) and Bass's values in two snapshots
        after = assign(numbers=[12] * 8, bass=[4, 5, 5, 6, 5, 4, 5, 5], index=False)
        got = page(self.landed(after), '{first, restore, job: snapJobNow}')
        self.assertEqual(got['first'], [['version', {'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': L14}]])
        name, value = got['restore'][0]
        self.assertEqual(name, 'snapJob')
        self.assertEqual(value['controllers'], {'Index': 19})
        self.assertTrue(value['back'])
        steps = {s['snapshot']: s['values'] for s in value['steps']}
        self.assertEqual(steps[4], {'Index': 23, 'Bass': 7})
        self.assertEqual(steps[7], {'Index': 5, 'Bass': 4})
        self.assertEqual(steps[1], {'Index': 12})                         # (the controller set again: every number written)
        for values in steps.values():
            self.assertLessEqual(set(values), {'Index', 'Bass'})          # (Drive, the same in every snapshot: never)
        self.assertEqual(got['job']['phase'], 'job')

    def test_kept_by_hx_edit_nothing_is_written(self):
        got = page(self.landed(assign()), '{restore, said: snapSaid, job: snapJobNow}')
        self.assertEqual(got['restore'], [])
        self.assertEqual(got['said']['text'], 'Done. Every snapshot kept its amp.')
        self.assertEqual(got['said']['back']['model'], L16)

    def test_a_pedal_on_another_knob_that_did_not_come_back_is_said(self):
        # (put back with the type, focus_view.js versionLinksBack; when it is not there after all, never "Done.")
        lost = assign()
        lost['controls'].pop('Drive', None)
        body = "state.assign.controls.Drive = {controller: 1, min: 0, max: 1};\n" + self.landed(lost)
        got = page(body, 'snapSaid')
        self.assertEqual((got['kind'], got['text'][:44]), ('problem', 'Could not put back the controller on Drive. '))

    def test_a_failed_put_back_is_said_and_put_back_returns(self):
        after = assign(numbers=[12] * 8, index=False)
        still = assign(numbers=[5, 12, 12, 23, 12, 5, 12, 5])              # (Solo did not take its amp)
        extra = (f"state.assign = {json.dumps(still)}; state.snapJob = {{token, done: true, failed: [{{snapshot: 4, why: 'not-confirmed'}}], written: [0, 1, 2, 3, 5, 6, 7]}}; snapAmpsReading(state);\n"
                 "const said = snapSaid; asked.length = 0; await snapPutBack(b(), said.back); const back = asked.slice();\n")
        got = page(self.landed(after, extra), '{said, back, confirmed, job: snapJobNow}')
        self.assertEqual(got['said']['kind'], 'problem')
        self.assertEqual(got['said']['text'], 'Could not put back the amp in Solo. Put back returns to Lite 16 as it was.')
        self.assertIn('Put the block back as it was: Lite 16', got['confirmed'][-1][0])
        self.assertEqual(got['back'], [['version', {'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': L16}]])
        self.assertEqual(got['job']['kind'], 'putback')

    def test_put_back_puts_back_the_snapshots_of_before(self):
        after = assign(numbers=[12] * 8, index=False)
        still = assign(numbers=[5, 12, 12, 23, 12, 5, 12, 5])
        lost = assign(numbers=[12] * 8, bass=[5] * 8, index=False, bass_by=False)
        extra = (f"state.assign = {json.dumps(still)}; state.snapJob = {{token, done: true, failed: [], written: []}}; snapAmpsReading(state);\n"
                 "await snapPutBack(b(), snapSaid.back); asked.length = 0;\n"
                 f"state.blocks[0].model = '{L16}'; state.assign = {json.dumps(lost)}; snapAmpsReading(state);\n")
        got = page(self.landed(after, extra), 'asked')
        value = got[0][1]
        self.assertEqual(value['controllers'], {'Index': 19, 'Bass': 19})
        steps = {s['snapshot']: s['values'] for s in value['steps']}
        self.assertEqual(steps[4], {'Index': 23, 'Bass': 7})
        self.assertEqual(steps[1], {'Index': 12, 'Bass': 5})

    def test_a_switch_hx_edit_does_not_make_is_said(self):
        got = page(self.SWITCH + "snapAmpsRefused('The Lite 14 version is not on the Floor for number 23. Nothing was changed.');", 'snapSaid')
        self.assertEqual(got['kind'], 'refused')
        self.assertIn('number 23', got['text'])

    def test_the_floors_version_knob_dropping_the_link_is_said(self):
        body = ("snapAmpsReading(state);\n"
                f"state.blocks[0].model = '{L14}'; state.assign = {json.dumps(assign(numbers=[12] * 8, index=False))}; snapAmpsReading(state);")
        got = page(body, 'snapSaid')
        self.assertEqual(got['text'], 'Amp per snapshot went off when the version changed.')
        self.assertEqual(got['back']['kind'], 'relink')


@unittest.skipUnless(NODE, 'node is not installed')
class KnobVersionTests(unittest.TestCase):
    """A block with the same amp in every snapshot and a knob that snapshots move (Bass): HX Edit takes the link and the
    values off with the type, so the Version row's switch puts them back, after one warning."""
    ONE = dict(on=False)
    PICK = ("const row = () => ampVersionRow(b(), ampCapture(b()));\n"
            "all(row(), x => x.attrs.role === 'option')[2].click(); const early = asked.slice(); await new Promise(r => setTimeout(r, 0));\n"
            "const first = asked.slice(); asked.length = 0;\n")

    def landed(self, extra='', after=None):
        # HX Edit after the type change: Bass is no longer moved by snapshots, and every snapshot has the one playing
        after = after or assign(numbers=[12] * 8, bass=[5] * 8, index=False, bass_by=False)
        return (self.PICK + f"const busy = row();\nstate.blocks[0].model = '{L14}'; state.assign = {json.dumps(after)}; snapAmpsReading(state);\n"
                "const restore = asked.slice(); const token = snapJobNow && snapJobNow.token;\n" + extra)

    def ended(self, still, failed=()):
        return (f"state.assign = {json.dumps(still)}; state.snapJob = {{token, done: true, failed: {json.dumps(list(failed))}, written: []}}; snapAmpsReading(state);\n"
                "const line = all(row(), x => String(x.className).startsWith('sa-say'))[0];\n")

    def test_one_warning_then_the_switch(self):
        got = page(self.PICK, '{early, first, confirmed, check: snapCheck}', **self.ONE)
        self.assertEqual(got['early'], [])                                 # (nothing before the answer)
        self.assertEqual(got['first'], [['version', {'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': L14}]])
        self.assertEqual(got['confirmed'], [['Switches this block to Lite 14, then puts Bass back in every snapshot. Sets 8 snapshots. The Floor steps '
                                             'through them for about 21 seconds and comes back to Crunch. Turn down first.', 'Switch']])
        self.assertIsNone(got['check'])                                    # (one amp: no check of every amp)
        self.assertEqual(page('globalThis.answer = false;\n' + self.PICK, '{first, job: snapJobNow, own: ampSwitch}', **self.ONE), {'first': [], 'job': None, 'own': None})

    def test_every_snapshots_value_is_put_back(self):
        got = page(self.landed(), "{restore, busy: text(busy), aria: all(busy, x => x.attrs['aria-busy'] === 'true').length}", **self.ONE)
        (name, value), = got['restore']
        self.assertEqual((name, value['controllers'], value['back']), ('snapJob', {'Bass': 19}, True))
        self.assertEqual({x['snapshot']: x['values'] for x in value['steps']}, {n: {'Bass': v} for n, v in enumerate(BASS)})     # (never the amp)
        self.assertIn('Switching…', got['busy'])
        self.assertEqual(got['aria'], 1)

    def test_the_row_says_what_came_back(self):
        kept = assign(numbers=[12] * 8, index=False)
        got = page(self.landed(self.ended(kept)), '{said: snapSaid, line: text(line), back: buttons(line, "Put back").length}', **self.ONE)
        self.assertEqual((got['said']['kind'], got['said']['text']), ('done', 'Done. Every snapshot kept its values.'))
        self.assertEqual((got['line'], got['back']), ('Done. Every snapshot kept its values. Put back', 1))
        solo = assign(numbers=[12] * 8, bass=BASS[:4] + [5] + BASS[5:], index=False)
        got = page(self.landed(self.ended(solo, [{'snapshot': 4, 'why': 'not-confirmed'}])), 'text(line)', **self.ONE)
        self.assertEqual(got, 'Could not put back Bass in Solo. Put back returns to Lite 16 as it was. Put back')

    def test_what_plays_now_wins_over_the_record(self):
        # (Bass turned to 9 since Crunch came on, and 2 set in Edge in the grid: HX Edit's record has neither yet)
        body = "state.values.Bass = 9; globalThis.snapHeld = new Map([['0:block1:6:Bass', 2]]);\n"
        got = page(body + self.landed(), 'restore[0][1].steps', **self.ONE)
        self.assertEqual([x['values']['Bass'] for x in got], [4, 9, 5, 6, 7, 4, 2, 4])
        # (and once back on Crunch the block plays 9 whatever the record says: kept)
        kept = assign(numbers=[12] * 8, bass=[4, 5, 5, 6, 7, 4, 2, 4], index=False)
        self.assertEqual(page(body + self.landed(self.ended(kept)), 'snapSaid.text', **self.ONE), 'Done. Every snapshot kept its values.')

    def test_the_last_snapshots_value_still_playing_is_not_a_loss(self):
        # (a Floor, 2026-12-24: back on the first snapshot, the block's live Bass and on / off were still snapshot 8's
        # for 0.4 s, and the row said "Could not put back Bass" of values that were all there)
        kept, late = assign(numbers=[12] * 8, index=False), "state.values.Bass = 9; state.blocks[0].enabled = false;\n"
        self.assertEqual(page(self.landed(late + self.ended(kept)), 'snapSaid.text', **self.ONE), 'Done. Every snapshot kept its values.')
        # (wrong in the record and in what plays: said)
        lost = assign(numbers=[12] * 8, bass=[BASS[0], 9] + BASS[2:], index=False)
        self.assertEqual(page(self.landed(late + self.ended(lost)), 'text(line)', **self.ONE),
                         'Could not put back Bass in Crunch. Put back returns to Lite 16 as it was. Put back')

    def test_a_block_no_snapshot_moves_switches_as_before(self):
        body = "state.assign.controls = {Bass: {controller: 1, min: 0, max: 1}};\n" + self.PICK
        got = page(body, '{early, confirmed, job: snapJobNow, own: ampSwitch && ampSwitch.to}', **self.ONE)
        self.assertEqual(got, {'early': [['version', {'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': L14}]], 'confirmed': [], 'job': None, 'own': L14})

    def test_refused_where_the_floor_would_forget_it(self):
        body = SnapshotEditsDiscardTests.DISCARD + self.PICK
        got = page(body, "{first, confirmed, line: text(row())}", **self.ONE)
        self.assertEqual((got['first'], got['confirmed']), ([], []))
        self.assertIn('so the other snapshots would lose their values. Nothing was switched.', got['line'])

    def test_a_change_during_the_warning_ends_it(self):
        for change in ("state.blocks[0].model = 'HD2_AmpNAMLite'", 'state.blocks[0].slot = 5', "state.preset.number = 5", 'state.blocks = []'):
            body = self.PICK.replace('const early = asked.slice();', change + '; const early = 0;')
            self.assertEqual(page(body, '{first, job: snapJobNow}', **self.ONE), {'first': [], 'job': None}, change)

    def test_a_knob_the_new_type_has_not_leaves_the_rest(self):
        body = (f"catalog.models['{L14}'] = {{...catalog.models['{L14}'], params: catalog.models['{L14}'].params.filter(p => p.id !== 'Mid')}};\n"
                "state.assign.controls.Mid = {controller: 19}; state.assign.snapshots.forEach(s => { s.values.Mid = 3; });\n")
        got = page(body + self.landed(), 'restore[0][1]', **self.ONE)
        self.assertEqual(got['controllers'], {'Bass': 19})
        self.assertEqual({k for x in got['steps'] for k in x['values']}, {'Bass'})

    def test_put_back_is_not_offered_in_another_preset(self):
        kept = assign(numbers=[12] * 8, index=False)
        got = page('snapAmpsReading(state);\n' + self.landed(self.ended(kept)) + "state.preset.number = 9; snapAmpsReading(state);", '{said: snapSaid, row: snapRow}', **self.ONE)
        self.assertEqual(got, {'said': None, 'row': None})


@unittest.skipUnless(NODE, 'node is not installed')
class NothingElseTests(unittest.TestCase):
    """Decision 4: nothing this feature does resets or rewrites a value the player did not ask to change."""

    def test_a_plain_knob_is_never_in_a_put_back(self):
        before = assign()
        after = assign(numbers=[12] * 8, index=False)
        for s in after['snapshots']:
            s['values']['Drive'] = 9                       # (Drive is the same in every snapshot: not snapshots' to move)
        got = page('', f'snapRestorePlan({json.dumps(before)}, {json.dumps(after)}, 8)')
        for step in got['steps']:
            self.assertNotIn('Drive', step['values'])
        self.assertEqual(set(got['controllers']), {'Index'})

    def test_values_that_read_back_as_before_are_not_written(self):
        got = page('', f'snapRestorePlan({json.dumps(assign())}, {json.dumps(assign())}, 8)')
        self.assertEqual(got, {'controllers': {}, 'steps': []})
        after = assign(bass=[4, 5, 5, 6, 7, 4, 5, 9])
        got = page('', f'snapRestorePlan({json.dumps(assign())}, {json.dumps(after)}, 8)')
        self.assertEqual(got, {'controllers': {}, 'steps': [{'snapshot': 7, 'values': {'Bass': 4}}]})

    def test_a_snapshots_on_off_is_put_back_only_where_it_changed(self):
        before = assign(on=(True, False, True, True, True, True, True, True))
        got = page('', f'snapRestorePlan({json.dumps(before)}, {json.dumps(assign())}, 8)')
        self.assertEqual(got['steps'], [{'snapshot': 1, 'values': {'@enabled': False}}])

    def test_a_change_and_a_copy_write_the_model_only(self):
        got = page("snapChange(b(), 3, 5); const one = asked[0][1].steps; asked.length = 0; snapJobNow = null; await snapBulk(b(), 5, [2, 3]);",
                   '[one, asked[0][1].steps, asked[0][1].controllers]')
        self.assertEqual(got[0], [{'snapshot': 3, 'values': {'Index': 5}}])
        self.assertEqual(got[1], [{'snapshot': 2, 'values': {'Index': 5}}, {'snapshot': 3, 'values': {'Index': 5}}])
        self.assertEqual(got[2], {})

    def test_the_plain_values_are_checked_after_a_version_change(self):
        left = page('', "snapLeft(" + json.dumps(assign()) + ", " + json.dumps(assign()) + ", 8, {Drive: 6, Mid: 5}, {Drive: 5, Mid: 5})")
        self.assertEqual(left, [{'key': 'Drive', 'snapshot': 'all'}])
        words = page('', "snapLeftWords([{key: 'Drive', snapshot: 'all'}, {key: 'Index', snapshot: 4}, {key: 'Index', snapshot: 3}, {key: 'Bass', snapshot: null}], k => ({Drive: 'Input'})[k] || k, " + json.dumps(NAMES) + ")")
        self.assertEqual(words, 'Input; the amp in Solo and Lead; Bass per snapshot')

    def test_the_launcher_refuses_a_plain_knob_in_a_job(self):
        view = LauncherTests.view()
        job = {'dsp': 0, 'id': 'block1', 'token': 't1', 'steps': [{'snapshot': 3, 'values': {'Drive': 4}}]}
        self.assertIsNone(view.checked_snap_job(job))
        job['steps'][0]['values'] = {'Bass': 4}
        self.assertEqual(view.checked_snap_job(job)['steps'], [{'snapshot': 3, 'values': {'Bass': 4.0}}])

    def test_the_script_writes_a_steps_values_and_nothing_else(self):
        body = FOCUS[FOCUS.index('  function snapJobWrite(job) {'):FOCUS.index('  function snapJobStep() {')]
        self.assertIn('for (const [key, value] of Object.entries(step.values)) {', body)
        self.assertIn("if (key === 'Index') targetBinding.setIndex(editor, job.dsp, job.id, value);", body)
        self.assertEqual(body.count('targetBinding.set'), 2)


class LauncherTests(unittest.TestCase):
    """focus_view.checked_snap_job, checked_version and checked_assign: what the launcher lets through."""

    def setUp(self):
        self.addCleanup(focus_view.set_version_captures, None)
        self.addCleanup(focus_view.set_store_captures, False)
        focus_view.set_store_captures(True, [])
        # 5, 12: A2 Lite, Lite 16, Lite 14; 23: A2 Lite, Lite 16; 9: A2 Lite only
        focus_view.set_version_captures(Summary({5: (0b1110, 1), 12: (0b1110, 2), 23: (0b0110, 3), 9: (0b0010, 4)}))

    @staticmethod
    def view(model=L16, controls=None, numbers=NUMBERS, now=1):
        view = focus_view.FocusView.__new__(focus_view.FocusView)
        view.queue = queue.Queue()
        block = {'dsp': 0, 'id': 'block1', 'model': model, 'position': 1, 'path': 0, 'enabled': True,
                 **({'fullModel': numbers[now]} if model == FULL else {'slot': numbers[now]})}
        controls = {'Index': {'controller': 19}, 'Bass': {'controller': 19}} if controls is None else controls
        view.state = {'blocks': ENDS + [block], 'irs': [], 'selected': {'dsp': 0, 'id': 'block1'}, 'snapshots': NAMES, 'snapshot': now,
                      'assign': {'dsp': 0, 'id': 'block1', 'controls': controls, 'footswitch': {},
                                 'snapshots': [{'on': True, 'values': {'Index': numbers[s], 'Bass': BASS[s]}} for s in range(8)]}}
        params = [{'id': k, 'min': 0, 'max': 10} for k in KNOBS]
        catalog = {'models': {m: {'params': params, 'bypass': True} for m in (LITE, L16, L14, PEDAL, FULL)}, 'controls': {},
                   'lists': [{'name': 'NAM Full', 'folders': [{'name': 'All', 'models': [FULL]}]}]}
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

    def test_a_change_in_one_snapshot(self):
        view = self.view()
        got = view.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 'sa1-1', 'steps': [{'snapshot': 4, 'values': {'Index': 5}}], 'back': False})
        self.assertEqual(got, {'action': 'snapJob', 'dsp': 0, 'id': 'block1', 'token': 'sa1-1', 'controllers': {},
                               'steps': [{'snapshot': 4, 'values': {'Index': 5}}], 'back': False})

    def test_a_knobs_values_on_a_block_with_one_amp(self):
        # (after its version change: Bass is moved by nothing any more; the job sets Snapshots on it and every value)
        view = self.view(controls={}, numbers=[12] * 8)
        steps = [{'snapshot': n, 'values': {'Bass': v}} for n, v in enumerate(BASS)]
        got = view.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 'sa1-1', 'controllers': {'Bass': 19}, 'steps': steps, 'back': True})
        self.assertEqual((got['controllers'], got['steps'], got['back']), ({'Bass': 19}, steps, True))
        self.assertIsNone(view.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 'sa1-1', 'steps': steps, 'back': True}))     # (not without the link)

    def test_an_amp_without_the_blocks_version_is_refused_and_said(self):
        view = self.view()
        self.assertIsNone(view.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 't', 'steps': [{'snapshot': 4, 'values': {'Index': 9}}]}))
        self.assertEqual(self.notices(view), ['Number 9 has no Lite 16 on the Floor. Nothing was changed.'])
        focus_view.set_version_captures(None)
        self.assertIsNone(view.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 't', 'steps': [{'snapshot': 4, 'values': {'Index': 5}}]}))
        self.assertEqual(self.notices(view), [focus_view.FocusView.SNAP_NOT_READ])

    def test_an_amp_only_the_floors_list_knows_is_taken_as_the_capture_check_takes_it(self):
        from floor_lite_store import KIND_LITE
        entry = lambda idx, layers: type('E', (), {'idx': idx, 'kind': KIND_LITE, 'layers': layers, 'state': 'ok'})()
        focus_view.set_store_captures(True, [entry(40, 0), entry(41, 16)])
        focus_view.set_version_captures(Summary({}))
        lite = self.view(model=LITE)
        # (the Floor's rule, the owner's decision 1, 2026-12-22: an A2 Lite block takes only a number that has an A2 Lite,
        # never the Lite 16 file its kernel could play)
        self.assertTrue(lite.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 't', 'steps': [{'snapshot': 4, 'values': {'Index': 40}}]}))
        self.assertIsNone(lite.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 't', 'steps': [{'snapshot': 4, 'values': {'Index': 41}}]}))
        self.assertEqual(self.notices(lite), ['Number 41 has no A2 Lite on the Floor. Nothing was changed.'])
        l16 = self.view(model=L16)
        self.assertTrue(l16.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 't', 'steps': [{'snapshot': 4, 'values': {'Index': 41}}]}))
        l14 = self.view(model=L14)
        self.assertIsNone(l14.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 't', 'steps': [{'snapshot': 4, 'values': {'Index': 41}}]}))

    def test_on_off_and_the_model_off_snapshots(self):
        view = self.view(controls={})
        on = view.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 't', 'controllers': {'Index': 19}, 'steps': []})
        self.assertEqual((on['controllers'], on['steps']), ({'Index': 19}, []))
        # (one amp for every snapshot: the Model only where the player is)
        self.assertIsNone(view.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 't', 'steps': [{'snapshot': 4, 'values': {'Index': 5}}]}))
        self.assertTrue(view.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 't', 'steps': [{'snapshot': 1, 'values': {'Index': 5}}]}))
        view = self.view()
        off = view.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 't', 'controllers': {'Index': 0}, 'steps': [{'snapshot': 1, 'values': {'Index': 23}}]})
        self.assertEqual(off['controllers'], {'Index': 0})
        self.assertIsNone(view.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 't', 'controllers': {'Index': 0}, 'steps': [{'snapshot': 3, 'values': {'Index': 23}}]}))

    def test_the_full_is_refused_and_said(self):
        view = self.view(model=FULL, controls={})
        self.assertIsNone(view.checked_snap_job({'dsp': 0, 'id': 'block1', 'token': 't', 'controllers': {'Index': 19}, 'steps': []}))
        self.assertEqual(self.notices(view), [focus_view.FocusView.SNAP_FULL])
        self.assertIsNone(view.checked_assign({'dsp': 0, 'id': 'block1', 'field': 'controller', 'key': 'Index', 'value': 19}))
        self.assertEqual(self.notices(view), [focus_view.FocusView.SNAP_FULL])
        self.assertTrue(view.checked_assign({'dsp': 0, 'id': 'block1', 'field': 'controller', 'key': 'Bass', 'value': 19}))

    def test_the_models_range_ends_are_amp_numbers(self):
        view = self.view()
        model = view.catalog()['models'][view.state['blocks'][-1]['model']]
        own = {**model, 'params': [{**p, 'min': 1, 'max': 128} if p.get('id') == 'Index' else p for p in model['params']]}
        full = view.catalog()
        view.catalog = lambda: {**full, 'models': {**full['models'], view.state['blocks'][-1]['model']: own}}
        ask = lambda key, value: view.checked_assign({'dsp': 0, 'id': 'block1', 'field': 'min', 'key': key, 'value': value})
        self.assertEqual(ask('Index', 101)['value'], 101.0)
        self.assertEqual([ask('Index', x) for x in (0, 0.5, 12.5, 129, True)], [None] * 5)
        self.assertEqual(ask('Bass', 0.5)['value'], 0.5)
        self.assertIsNone(ask('Bass', 12))

    def test_bad_shapes_are_refused(self):
        view = self.view()
        good = {'dsp': 0, 'id': 'block1', 'token': 't', 'steps': [{'snapshot': 4, 'values': {'Index': 5}}]}
        for bad in ({**good, 'token': 'no spaces'}, {**good, 'token': 5}, {**good, 'back': 'yes'},
                    {**good, 'steps': [{'snapshot': 4, 'values': {'Index': 5}}, {'snapshot': 4, 'values': {'Index': 12}}]},
                    {**good, 'steps': [{'snapshot': 8, 'values': {'Index': 5}}]}, {**good, 'steps': [{'snapshot': 4, 'values': {}}]},
                    {**good, 'steps': [{'snapshot': 4, 'values': {'Index': True}}]}, {**good, 'controllers': {'Index': 2}},
                    {**good, 'id': 'block7'}, {**good, 'steps': [], 'controllers': {}}, 'x'):
            self.assertIsNone(view.checked_snap_job(bad), bad)
        view.state['selected'] = {'dsp': 0, 'id': 'block2'}
        self.assertIsNone(view.checked_snap_job(good))           # (only the block the reading has selected)

    def test_the_version_row_checks_every_snapshots_amp(self):
        view = self.view()
        self.assertIsNone(view.checked_version({'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': L14}))
        self.assertEqual(self.notices(view), ['Snapshots 4, 5 have no Lite 14. Nothing was changed.'])
        ok = self.view(numbers=[5, 12, 12, 5, 5, 5, 12, 5])
        self.assertEqual(ok.checked_version({'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': L14})['keep'], True)
        focus_view.set_version_captures(Summary({5: (0b101110, 1), 12: (0b101110, 2)}))
        self.assertIsNone(ok.checked_version({'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': FULL}))
        self.assertEqual(self.notices(ok), [focus_view.FocusView.SNAP_FULL_VERSION])
        # (not per snapshot: as before, only the block's own number)
        plain = self.view(controls={}, numbers=[12] * 8)
        self.assertEqual(plain.checked_version({'dsp': 0, 'id': 'block1', 'slot': 12, 'engine': L14})['engine'], L14)

    def test_the_launcher_and_the_page_carry_it(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("'snapJob': view.checked_snap_job,", launcher)
        self.assertIn("'snapValue', 'snapJob', 'splitType'", launcher)
        self.assertIn("'assign', 'snapValue', 'snapJob', 'splitType'", PAGE)


@unittest.skipUnless(NODE, 'node is not installed')
class ScriptJobTests(unittest.TestCase):
    """focus_view.js: a snapshot job steps through the snapshots (focusSnapJobStep), the one on first, and comes back."""

    SOURCE = FOCUS.replace("'use strict';", '')

    def run_steps(self, job, seens):
        script = (self.SOURCE + f"\nlet job = {json.dumps(job)}; const out = [];\n"
                  f"for (const [seen, now] of {json.dumps(seens)}) {{ const r = focusSnapJobStep(job, seen, now, 1000, 5000); out.push({{do: r.do, snapshot: r.snapshot ?? null, why: r.why || null, failed: r.failed || null}}); if (r.job) job = r.job; else break; }}")
        return node_eval(script, 'out')

    def job(self, steps, back=True, here=True):
        return {'steps': steps, 'i': 0, 'stage': 'landing', 'from': 1, 'back': back, 'here': here, 'preset': '0:4', 'at': 0, 'failed': [], 'written': []}

    def test_order_the_snapshot_on_first(self):
        got = node_eval(self.SOURCE, 'focusSnapJobOrder([{snapshot: 6}, {snapshot: 1}, {snapshot: 3}], 1).map(s => s.snapshot)')
        self.assertEqual(got, [1, 3, 6])

    def test_through_every_snapshot_and_back(self):
        steps = [{'snapshot': 1, 'values': {'Index': 5}}, {'snapshot': 4, 'values': {'Index': 23}}]
        seen = lambda snapshot, values=None: {'snapshot': snapshot, 'preset': '0:4', 'editor': True, 'values': values}
        got = self.run_steps(self.job(steps), [
            [seen(1), 10],                             # here: written at once
            [seen(1, {'Index': 5}), 200],              # read back: the next one recalled
            [seen(1), 400], [seen(4), 900],            # not landed a full second yet
            [seen(4), 1300],                           # written
            [seen(4, {'Index': 23}), 1500],            # read back: back to the snapshot that was on
            [seen(4), 1700], [seen(1), 2000]])
        self.assertEqual([g['do'] for g in got], ['write', 'recall', 'wait', 'wait', 'write', 'restore', 'wait', 'done'])
        self.assertEqual(got[1]['snapshot'], 4)
        self.assertEqual(got[-1]['failed'], [])

    def test_a_change_stays_on_its_snapshot(self):
        got = self.run_steps(self.job([{'snapshot': 4, 'values': {'Index': 23}}], back=False, here=False), [
            [{'snapshot': 4, 'preset': '0:4', 'editor': True}, 1100],
            [{'snapshot': 4, 'preset': '0:4', 'editor': True, 'values': {'Index': 23}}, 1300]])
        self.assertEqual([g['do'] for g in got], ['write', 'done'])

    def test_not_landed_or_not_read_back_is_passed_over_and_named(self):
        steps = [{'snapshot': 3, 'values': {'Index': 5}}, {'snapshot': 4, 'values': {'Index': 23}}]
        s = lambda snapshot, values=None: {'snapshot': snapshot, 'preset': '0:4', 'editor': True, 'values': values}
        got = self.run_steps(self.job(steps, here=False), [
            [s(1), 6000],                             # never reached 3: passed over, 4 recalled
            [s(4), 7100], [s(4, {'Index': 12}), 12200],   # written, never read back
            [s(1), 12300]])
        self.assertEqual([g['do'] for g in got], ['recall', 'write', 'restore', 'done'])
        self.assertEqual(got[-1]['failed'], [{'snapshot': 3, 'why': 'not-landed'}, {'snapshot': 4, 'why': 'not-confirmed'}])

    def test_another_preset_or_editor_stops_it(self):
        steps = [{'snapshot': 3, 'values': {'Index': 5}}, {'snapshot': 4, 'values': {'Index': 23}}]
        got = self.run_steps(self.job(steps, here=False), [[{'snapshot': 3, 'preset': '0:5', 'editor': True}, 1100]])
        self.assertEqual(got[0]['do'], 'abort')
        self.assertEqual([f['snapshot'] for f in got[0]['failed']], [3, 4])
        got = self.run_steps(self.job(steps, here=False), [[{'snapshot': 3, 'preset': '0:4', 'editor': False}, 1100]])
        self.assertEqual(got[0]['why'], 'editor')

    def test_the_scripts_own_check(self):
        cases = {"{dsp: 0, id: 'block1', token: 'a', steps: [{snapshot: 2, values: {Index: 12, Bass: 4.5}}], controllers: {Index: 19}}": True,
                 "{dsp: 0, id: 'block1', token: 'a', steps: [{snapshot: 2, values: {Index: 129}}]}": False,
                 "{dsp: 0, id: 'block1', token: 'a', steps: [{snapshot: 2, values: {Index: 2}}, {snapshot: 2, values: {Index: 3}}]}": False,
                 "{dsp: 0, id: 'block1', token: 'a b', steps: []}": False,
                 "{dsp: 0, id: 'block1', token: 'a', steps: [], controllers: {Index: 5}}": False,
                 "{dsp: 0, id: 'split', token: 'a', steps: []}": False}
        for value, want in cases.items():
            self.assertEqual(node_eval(self.SOURCE, f'focusSnapJobValid({value}, /^block\\d{{1,2}}$/, 128)'), want, value)

    def test_the_runner_is_wired(self):
        self.assertIn("} else if (command.action === 'snapJob') {", FOCUS)
        self.assertIn("if (snapJob) snapJob.moved = name;", FOCUS)
        self.assertIn('while (writes.length && !gridJob && !snapJob) {', FOCUS)
        self.assertIn("if (gridJob || snapJob) { writes.unshift(command); return; }", FOCUS)
        start = FOCUS[FOCUS.index("} else if (command.action === 'snapJob') {"):FOCUS.index("} else if (command.action === 'endpoint') {")]
        self.assertLess(start.index("writeTree(editor, 'controller'"), start.index('snapJob = {'))      # (controllers first)
        self.assertIn('if (steps[0].snapshot !== now) targetBinding.recallSnapshot(editor, steps[0].snapshot);', start)

    def test_the_version_rows_keep_reaches_the_swap(self):
        # (it was dropped in the script's own check of a capture, so a Version switch went as a plain capture swap)
        self.assertIn("if (value.action === 'capture' && value.keep === true) writes[writes.length - 1].keep = true;", FOCUS)


if __name__ == '__main__':
    unittest.main()


# ---- after the first live run (2026-12-20, firmware 287a0baf, a fresh empty library): amps only the Floor's list knows

FLOOR_ONLY = r"""
lib = {rows: [], amps: {shown: true, read: true, rows: {}, nextFree: 30, used: 29,
       numbers: {'9': {id: null, name: 'FNDR BFDRI VB Clean BAL2 CAB', what: 'unknown'}, '10': {id: null, name: 'BRIT50 Plexi Crunch Bal2 CAB', what: 'unknown'},
                 '11': {id: null, name: 'RECTO Modern Lead', what: 'unknown'}, '12': {id: null, name: 'TWEED Full', what: 'unknown'}}},
       storeSlots: {state: 'read', lite: true, slots: [
         {idx: 9, name: 'FNDR BFDRI VB Clean BAL2 CAB', state: 'ok', id: null, kind: 2, variant: 'original', kindName: 'A2 Lite'},
         {idx: 10, name: 'BRIT50 Plexi Crunch Bal2 CAB', state: 'ok', id: null, kind: 2, variant: 'original', kindName: 'A2 Lite'},
         {idx: 11, name: 'RECTO Modern Lead', state: 'ok', id: null, kind: 2, variant: 'light16', kindName: 'Lite 16'},
         {idx: 12, name: 'TWEED Full', state: 'ok', id: null, kind: 1, variant: 'full', kindName: 'Full'}]}};
"""


def floor_only(on=True, numbers=(9, 10, 9, 9, 9, 9, 9, 9)):
    return dict(model=LITE, numbers=list(numbers), on=on, now=0, extra=FLOOR_ONLY)


@unittest.skipUnless(NODE, 'node is not installed')
class FloorOnlyTests(unittest.TestCase):
    """An amp the library does not know, that the Floor's own list shows at a number in a version the block plays:
    offered by its Floor name and number, said plainly, played as the block's version."""

    def test_the_rows_say_on_the_floor_not_in_your_library(self):
        got = page(VIEW, SHOWN, **floor_only())
        self.assertIn('FNDR BFDRI VB Clean BAL2 CAB No. 9 On Floor, not in library', got['rows'][0])
        self.assertIn('BRIT50 Plexi Crunch Bal2 CAB No. 10 On Floor, not in library', got['rows'][1])
        self.assertNotIn('Not in your library', ' '.join(got['rows']))

    def test_the_picker_offers_them_by_floor_name_and_number(self):
        body = "snapPop = {dsp: 0, id: 'block1', s: 1, ask: null, copy: null, query: ''}; const p = snapPopBox(b());"
        got = page(body, "all(p, x => x.attrs.role === 'option' || /^g$/.test(x.className)).map(x => text(x))", **floor_only())
        self.assertEqual(got[:3], ['On the Floor as A2 Lite', 'FNDR BFDRI VB Clean BAL2 CAB No. 9 · not in library',
                                   'BRIT50 Plexi Crunch Bal2 CAB No. 10 · now · not in library'])
        self.assertNotIn('None yet', got)
        # (the Floor's rule, the owner's decision 1, 2026-12-22: a Lite 16 file is no A2 Lite, so an A2 Lite block is not
        # offered it, though its kernel could play it)
        self.assertFalse(any('RECTO' in x for x in got))
        self.assertFalse(any('TWEED Full' in x for x in got))                                # (a Full file: not for this block)
        got = page('', 'snapAmpChoices(lib.amps, [], "light16", "", lib.storeSlots).floor.map(x => x.num)', **floor_only())
        self.assertEqual(got, [11])
        got = page('', 'snapAmpChoices(lib.amps, [], "light14", "", lib.storeSlots).floor.map(x => x.num)', **floor_only())
        self.assertEqual(got, [])                                                             # (no Lite 14 file: none for a Lite 14 block)

    def test_the_panel_is_truthful_and_the_version_row_shows(self):
        got = page("const p = ampPanel(b()); const r = all(p, x => x.className === 'vsw')[0];",
                   "{t: text(p), segs: all(r, x => x.attrs.role === 'option').map(s => [s.dataset.v, s.attrs['aria-disabled'] || null])}", **floor_only(on=False, numbers=[9] * 8))
        self.assertIn('FNDR BFDRI VB Clean BAL2 CAB On the Floor, not in your library', got['t'])
        self.assertNotIn('Nothing at number', got['t'])
        self.assertNotIn('No amp is at this number', got['t'])
        self.assertIn('This NAM A2 Lite block plays its A2 Lite.', got['t'])
        self.assertEqual(got['segs'], [['original', None], ['light16', 'true'], ['light14', 'true'], ['full', 'true']])
        self.assertEqual(got['t'].count('Not on the Floor. Only an amp in your library can be made in another version.'), 1)

    def test_per_snapshot_panel_and_its_version_check(self):
        got = page("const p = ampPanel(b());", 'text(p)', **floor_only())
        self.assertIn('All 2 amps have an A2 Lite on the Floor.', got)
        self.assertNotIn('no A2 Lite', got)
        # (the block's own amp has no Lite 16 and cannot be made: the segment is greyed with why, a pick opens nothing)
        body = "const r = ampVersionRow(b(), ampCapture(b())); const seg = all(r, x => x.dataset && x.dataset.v === 'light16')[0]; seg.click();"
        got = page(body, "{dis: seg.attrs['aria-disabled'], why: seg.title, check: snapCheck, asked}", **floor_only())
        self.assertEqual(got['dis'], 'true')
        self.assertIn('Not on the Floor. Only an amp in your library can be made in another version', got['why'])
        self.assertEqual((got['check'], got['asked']), (None, []))
        # (the check itself, when another block's amps ask for it: an amp only the Floor knows cannot be made)
        got = page('', "snapVersionCheck(snapAmpRead(state.assign, b(), 8, 0), lib.amps, [], 'light16', lib.storeSlots)", **floor_only())
        self.assertEqual([l['words'] for l in got['lines']], ['Not on the Floor: needs an amp in your library'] * 2)
        self.assertEqual((got['ready'], got['doable']), (False, False))
        got = page('', "snapVersionCheck(snapAmpRead(state.assign, b(), 8, 0), lib.amps, [], 'original', lib.storeSlots)", **floor_only())
        self.assertEqual((got['ready'], [l['act'] for l in got['lines']]), (True, ['ok', 'ok']))

    def test_a_version_at_the_amps_other_number_is_not_at_this_one(self):
        # (a Floor, 2026-12-26: the snapshots play the amps' old copies, A2 Lite only; the store has their versions elsewhere)
        two = "lib.amps.held = {5: ['original'], 12: ['original'], 105: ['original', 'light16'], 112: ['original', 'light16']};\n" \
              f"lib.amps.rows['{A}'].num = 105; lib.amps.rows['{B}'].num = 112;\n"
        got = page(two + "snapCheck = {dsp: 0, id: 'block1', to: 'light16', making: {}, sent: {}};\nconst box = snapAmpsPanel(b()).check;",
                   "{check: snapVersionCheck(snapAmpRead(state.assign, b(), 8, 1), lib.amps, lib.rows, 'light16', null), text: text(box),"
                   " off: buttons(box, 'Switch').map(x => x.disabled)}", model='HD2_AmpNAMLite', numbers=[5, 12, 12, 5, 5, 5, 12, 5])
        self.assertEqual([l['words'] for l in got['check']['lines']], ['Lite 16 is No. 105', 'Lite 16 is No. 112'])
        self.assertEqual((got['check']['ready'], got['check']['doable'], got['off']), (False, False, [True]))
        self.assertNotIn('on the Floor', got['text'])
        self.assertIn('have no Lite 16. First give the snapshots the numbers above, with Change amp.', got['text'])
        # (its A2 Lite, which the block plays, is at its number; and a table not read changes nothing)
        at = "['original', 'light16'].map(v => { const a = snapAt(lib.amps, lib.rows, 5, v, null); return [a.state, snapStateWords(a.state, v, 5).words]; })"
        self.assertEqual(page(two, at), [['floor', 'A2 Lite on the Floor'], ['other', 'No Lite 16 at No. 5']])
        self.assertEqual(page('', at), [['floor', 'A2 Lite on the Floor'], ['floor', 'Lite 16 on the Floor']])

    def test_the_rule_matches_the_launchers(self):
        # (amp_send.js AMP_PLAYS is floor_store_contract.BLOCK_VARIANTS; a Floor with another rule sends its table, amps.plays)
        from floor_store_contract import BLOCK_VARIANTS
        got = node_eval(AMP.replace("'use strict';", ''), 'AMP_PLAYS')
        self.assertEqual({k: tuple(v) for k, v in got.items()}, BLOCK_VARIANTS)


@unittest.skipUnless(NODE, 'node is not installed')
class PickerCloseTests(unittest.TestCase):
    """The amp list's box follows snapPop: a change that did not come from a click inside it closes it too."""

    OPEN = ("const anchor = el('button'); snapPop = {dsp: 0, id: 'block1', s: 4, ask: null, copy: null, query: ''}; snapOpenPop(b(), anchor);\n"
            "const box = snapPopShown.box; let removed = 0; box.remove = () => { removed++; };\n")

    def test_a_change_closes_it(self):
        got = page(self.OPEN + 'snapChange(b(), 4, 12);', '{shown: snapPopShown, removed, pop: snapPop}')
        self.assertEqual(got, {'shown': None, 'removed': 1, 'pop': None})

    def test_send_and_use_landing_closes_it(self):
        body = (self.OPEN + f"snapSendUse = {{dsp: 0, id: 'block1', s: 4, rowId: '{D}', num: 9, variant: 'light16', name: 'VOX', at: 0}};\n"
                f"lib.amps.rows['{D}'].versions.light16.state = 'floor'; lib.amps.rows['{D}'].num = 9; snapAmpsReading(state); snapAmpsLibrary();")
        got = page(body, '{shown: snapPopShown, removed, asked: asked.map(a => a[0])}')
        self.assertEqual(got, {'shown': None, 'removed': 1, 'asked': ['snapJob']})

    def test_another_block_or_a_reading_closes_it(self):
        got = page(self.OPEN + "state.selected = {dsp: 0, id: 'block2'}; snapAmpsReading(state);", '{shown: snapPopShown, removed}')
        self.assertEqual(got, {'shown': None, 'removed': 1})
        got = page(self.OPEN + 'snapAmpsReading(state);', '{open: !!snapPopShown, removed}')
        self.assertEqual(got, {'open': True, 'removed': 0})                 # (a plain reading leaves it open)


class SnapshotEditsDiscardTests(unittest.TestCase):
    """Global Settings > Snapshot Edits = Discard: the Floor forgets a snapshot's changes when it is left, so a job over
    several snapshots leaves nothing and a version change would wipe the other snapshots' amps (a Floor, 2026-12-23)."""
    DISCARD = "options = {floorSettings: {categories: [{pages: [{rows: [{id: 73, value: 'Discard'}]}]}]}};\n"
    RECALL = DISCARD.replace('Discard', 'Recall')
    SAY = '{asked: asked.map(a => a[0]), said: snapSaid && snapSaid.text, kind: snapSaid && snapSaid.kind}'

    def test_a_version_change_that_would_lose_amps_is_never_asked(self):
        got = page(self.DISCARD + "snapSwitch(b(), 'HD2_AmpNAMLite');", self.SAY)
        self.assertEqual((got['asked'], got['kind']), ([], 'refused'))
        self.assertIn('Nothing was switched. Set Snapshot Edits to Recall in Settings first.', got['said'])

    def test_with_recall_or_not_read_it_goes(self):
        for options in (self.RECALL, ''):
            self.assertEqual(page(options + "snapSwitch(b(), 'HD2_AmpNAMLite');", self.SAY)['asked'], ['version'])

    def test_the_same_values_in_every_snapshot_lose_nothing(self):
        same = dict(numbers=[5] * 8, bass=[4] * 8)
        self.assertEqual(page(self.DISCARD + "snapSwitch(b(), 'HD2_AmpNAMLite');", self.SAY, **same)['asked'], ['version'])
        # (a knob other than the amp that differs is lost the same way)
        self.assertEqual(page(self.DISCARD + "snapSwitch(b(), 'HD2_AmpNAMLite');", self.SAY, numbers=[5] * 8)['asked'], [])
        # (and the playing snapshot's unsaved amp, not in HX Edit's record yet, counts)
        self.assertEqual(page(self.DISCARD + "snapSwitch(b(), 'HD2_AmpNAMLite');", self.SAY, slot=12, **same)['asked'], [])

    def test_the_check_says_it_and_switch_is_off(self):
        got = page(self.DISCARD + "snapCheck = {dsp: 0, id: 'block1', to: 'original', auto: false, making: {}, sent: {}};\n"
                   'const box = snapCheckBox(b(), snapState(b()));', "{words: text(box), off: buttons(box, 'Switch')[0].disabled}")
        self.assertTrue(got['off'])
        self.assertIn('the other snapshots would lose their amps', got['words'])
        self.assertNotIn('steps through', got['words'])

    def test_a_job_over_several_snapshots_is_refused_before_its_warning(self):
        got = page(self.DISCARD + 'await snapBulk(b(), 5, [0, 1, 2, 3, 4, 5, 6, 7]);', self.SAY[:-1] + ', confirmed}')
        self.assertEqual((got['asked'], got['confirmed'], got['kind']), ([], [], 'refused'))
        self.assertEqual(page(self.RECALL + 'await snapBulk(b(), 5, [0, 1, 2, 3, 4, 5, 6, 7]);', self.SAY)['asked'], ['snapJob'])

    def test_one_snapshots_change_still_goes_and_the_page_says_to_save(self):
        got = page(self.DISCARD + 'const view = text(snapAmpsView(b())); snapChange(b(), 3, 5);', '{asked: asked.map(a => a[0]), view}')
        self.assertEqual(got['asked'], ['snapJob'])
        self.assertIn('save the preset before you go to another snapshot', got['view'])
        self.assertNotIn('save the preset before', page(self.RECALL, 'text(snapAmpsView(b()))'))


class TileKindTests(unittest.TestCase):
    """The block tile's kind: from the capture's gear (the library's, or read from the name of an amp only the Floor knows); plain "NAM" when it is not known,
    never "NAM Other" for an amp only the Floor's list knows."""

    def test_unknown_gear_reads_nam(self):
        self.assertIn("if (taken) return 'gear' in taken ? (taken.gear ? namKind(taken) : 'NAM') : model(block).name;", PAGE)
        self.assertIn("gear: spot.gear || '', row: null,\n            amp: ampFloorOnlyRow(only, variant, held), state: 'floor', missing: false, floorOnly: true};", AMP)
