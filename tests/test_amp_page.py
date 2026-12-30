"""One amp, one number, stage 4: the Workbench's amp parts (amp_send.js) and their hooks in workbench.html. The helpers
run in node; the hooks are read from the page: each one draws nothing unless the library message has `amps`, which the
launcher adds only for a Floor whose store has the version region (test_amp_live)."""
import json
from pathlib import Path
import re
import unittest

from test_focus_view import NODE, run_js_source

ROOT = Path(__file__).resolve().parents[1] / 'src'
SOURCE = (ROOT / 'amp_send.js').read_text(encoding='utf-8')


def amp_js(expression):
    # (non-ASCII comes back as \\u escapes: the console's code page would spoil it)
    return json.loads(run_js_source(SOURCE, f'JSON.stringify({expression}).replace(/[\\u007f-\\uffff]/g, '
                                            'c => "\\\\u" + c.charCodeAt(0).toString(16).padStart(4, "0"))'))


def amp(num=5, **states):
    versions = {v: {'state': states.get(v, 'no'), 'words': ''} for v in ('original', 'light16', 'light14', 'pedal', 'full')}
    return {'num': num, 'versions': versions, 'todo': {}, 'message': '', 'live': ''}


@unittest.skipUnless(NODE, 'node is not installed')
class HelperTests(unittest.TestCase):
    def test_shown_only_with_amps(self):
        self.assertEqual(amp_js('[ampsShown(null), ampsShown({}), ampsShown({amps: null}), ampsShown({amps: {shown: false}}), '
                                'ampsShown({amps: {shown: true}})]'), [False, False, False, False, True])

    def test_one_button_per_amp(self):
        cases = [(amp(None, original='pc', full='pc'), ('Send to a number…', 'pick')),
                 (amp(5, original='floor', light16='pc'), ('Send Lite 16', 'send')),
                 (amp(7, original='old', light16='pc', light14='pc', full='bad'), ('Send 3 versions', 'send')),
                 (amp(4, original='floor', light16='make', full='floor'), ('Up to date', 'none')),
                 (amp(4, original='floor', light16='noblock'), ('Up to date', 'none'))]
        for row, wanted in cases:
            got = amp_js(f'ampButton({json.dumps(row)})')
            self.assertEqual((got['words'], got['act']), wanted, row)
        going = amp(5, original='going')
        going['live'] = 'Sending A2 Lite: 40%'
        self.assertEqual(amp_js(f'ampButton({json.dumps(going)})')['words'], 'Sending A2 Lite: 40%')

    def test_the_cells_say_the_pictures_words(self):
        row = amp(9, original='floor', light16='make', light14='bad', pedal='no', full='pc')
        cells = amp_js(f'["original", "light16", "light14", "pedal", "full"].map(v => ampCell({json.dumps(row)}, v).words)')
        self.assertEqual(cells, ['On the Floor', 'Make', 'Did not arrive', '—', 'To send'])
        self.assertEqual(amp_js(f'ampCell({json.dumps(amp(None, original="pc"))}, "original").words'), 'On this PC')

    def test_the_meter(self):
        amps = {'used': 11, 'rows': {'a': amp(1, original='floor'), 'b': amp(3, light16='pc'), 'c': amp(None, original='pc')}}
        said = amp_js(f'ampMeterLines({json.dumps(amps)}, ["a", "b", "c"])')
        self.assertEqual(said['text'], '11 of 128 numbers hold an amp')
        self.assertEqual(said['line'], '1 amp has a version to send · 1 amp has no number yet')

    def test_who_is_at_a_number(self):
        amps = {'numbers': {'7': {'id': 'b', 'name': 'Other', 'what': 'amp'}, '5': {'id': 'a', 'what': 'amp'},
                            '9': {'id': 'a', 'what': 'amp', 'two': True}}}
        got = amp_js(f'[6, 5, 7, 9].map(n => ampAt({json.dumps(amps)}, n, "a"))')
        self.assertEqual([(g['free'], g['own'], bool(g['other'])) for g in got],
                         [(True, False, False), (False, True, False), (False, False, True), (False, True, True)])

    def test_the_send_dialogs_sum_and_presets(self):
        row = amp(None, original='pc', light16='make', light14='make', full='pc')
        self.assertEqual(amp_js(f'ampSum(["original", "full"], {json.dumps(row)})'),
                         {'sum': '2 versions, 56 KB', 'later': 'Lite 16 and Lite 14 can follow later, to the same number'})
        self.assertEqual(amp_js('ampUsersWords({state: "known", presets: ["031 Clean Verse", "044 Jangle Pop"]}, 7, "Copper Lead 50")'),
                         '2 presets play number 7 (031 Clean Verse, 044 Jangle Pop): they will play Copper Lead 50.')
        self.assertIn('Could not tell', amp_js('ampUsersWords({state: "unknown"}, 7, "X")'))
        # a free number: said only when presets are known to play it
        self.assertIn('they will play X', amp_js('ampFreeWords({state: "known", presets: ["031 A", "044 B"]}, 7, "X")'))
        for answer in ('null', '{state: "unknown"}', '{state: "known", presets: []}'):
            self.assertEqual(amp_js('ampFreeWords(%s, 7, "X")' % answer), '', answer)
        self.assertIn('Looking for presets', amp_js('ampUsersWords(null, 7, "X")'))

    def test_stopped_partway(self):
        row = amp(9, original='floor', light14='bad', full='floor')
        row['versions']['light14']['why'] = 'Did not arrive: the Floor stopped answering (cable out, or switched off?)'
        out = amp_js(f'ampOutcome({json.dumps(row)}, ["original", "full", "light14"])')
        self.assertEqual((out['done'], out['got'], out['of'], out['bad']), (True, 2, 3, ['light14']))
        self.assertEqual(amp_js(f'ampSentence({json.dumps(out["why"])})'), 'The Floor stopped answering (cable out, or switched off?)')

    def test_a_full_at_another_number_than_its_amps_plays_there_only(self):
        row = amp(7, original='old', full='away')
        row['versions']['full'].update(at=6, words='On the Floor at number 6')
        spot = {'id': 'a', 'name': 'Amp A', 'what': 'amp'}
        amps = {'shown': True, 'numbers': {'6': spot, '7': spot}, 'rows': {'a': row}}
        rows = [{'id': 'a', 'name': 'Amp A', 'icon': 'x', 'gear': 'amp'}]
        got = amp_js(f'[6, 7].map(n => ampOnBlock({json.dumps(amps)}, {json.dumps(rows)}, {{model: "HD2_AmpNAMA2Full", fullModel: n}}))')
        self.assertEqual([(g['state'], g['missing']) for g in got], [('floor', False), ('away', True)])
        self.assertEqual(amp_js(f'ampWaiting({json.dumps(row)})'), [])         # (nothing to send)

    def test_a_block_plays_its_version_of_the_amp_at_its_number(self):
        amps = {'shown': True, 'numbers': {'9': {'id': 'a', 'name': 'Amp A', 'what': 'amp'}},
                'rows': {'a': amp(9, original='floor', light14='bad', full='floor')}}
        rows = [{'id': 'a', 'name': 'Amp A', 'icon': 'x', 'gear': 'amp'}]
        got = amp_js(f'[{{model: "HD2_AmpNAMLite14", slot: 9}}, {{model: "HD2_AmpNAMLite", slot: 9}}, {{model: "HD2_AmpNAMA2Full", fullModel: 9}}, '
                     f'{{model: "HD2_AmpNAMLite16", slot: 3}}, {{model: "HD2_DistKinkyBoost", slot: 9}}]'
                     f'.map(b => ampOnBlock({json.dumps(amps)}, {json.dumps(rows)}, b))')
        self.assertEqual((got[0]['name'], got[0]['variant'], got[0]['state'], got[0]['missing']), ('Amp A', 'light14', 'bad', True))
        self.assertFalse(got[1]['missing'])
        self.assertFalse(got[2]['missing'])
        self.assertEqual((got[3]['state'], got[3]['name']), ('empty', 'Number 3'))
        self.assertIsNone(got[4])
        self.assertIsNone(amp_js(f'ampOnBlock({{shown: false}}, [], {{model: "HD2_AmpNAMLite", slot: 9}})'))


class HookTests(unittest.TestCase):
    """Each hook is one line that does nothing without `amps` (ampsOn), so today's Floors see the page as before."""

    def page(self):
        return (ROOT / 'workbench.html').read_text(encoding='utf-8')

    def test_the_page_loads_amp_send_and_the_builds_ship_it(self):
        self.assertIn('<script src="engine_badge.js"></script>\n<script src="amp_send.js"></script>', self.page())
        for build in ('build-windows.py', 'build-macos.py'):
            self.assertIn("'amp_send.js'", (ROOT / build).read_text(encoding='utf-8'))

    def test_every_hook_is_behind_amps(self):
        page = self.page()
        hooks = {line.strip() for line in page.splitlines() if re.search(r'\bamp[A-Z]\w*\(', line) and 'amp_send.js' in line or 'ampsOn()' in line}
        self.assertEqual(len([line for line in page.splitlines() if re.search(r'\b(ampCapture|ampPanel|ampTileMark|ampPickerCards|ampSideBox|ampMeter|ampFrame|ampUsersArrived)\(', line)]), 8)
        self.assertTrue(hooks)
        # each helper the page calls returns at once without amps
        for name, guard in (('ampCapture', 'ampsOn() ? ampOnBlock('), ('ampMeter', "if (!ampsOn()) return;"),
                            ('ampPickerCards', 'if (!ampsOn() ||'), ('ampTileMark', 'if (!on || !on.missing || !on.amp) return;'),
                            ('ampFrame', "const box = document.querySelector('#vbody .lib2'), on = ampsOn() && libLayout === 'list';")):
            self.assertIn(guard, SOURCE, name)
        self.assertIn("if (typeof ampsOn === 'function' && ampsOn()) return ampSideBox(row);", page)
        self.assertIn("if (!f || (typeof ampsOn === 'function' && ampsOn())) return [];", page)
        self.assertIn("const ampBox = typeof ampPanel === 'function' && ampPanel(block); if (ampBox) return ampBox;", page)
        self.assertIn("if (!on) return null;", SOURCE)       # (ampPanel without amps)

    def test_the_messages_are_the_launchers_checked_ones(self):
        sent = set(re.findall(r"ampAsk\('(\w+)'", SOURCE))
        self.assertEqual(sent, {'ampSend', 'ampOff', 'ampMove', 'ampUsers', 'ampCancel'})
        import workbench
        self.assertTrue(sent <= set(workbench.AMP_EDITS))


if __name__ == '__main__':
    unittest.main()
