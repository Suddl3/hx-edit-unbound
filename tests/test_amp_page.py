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
        self.assertEqual(amp_js('ampUsersWords({state: "known", presets: []}, 7, "X")'), 'No preset opened in this editor plays number 7.')
        self.assertEqual(amp_js('ampUsersWords({state: "known", presets: [], all: true}, 7, "X")'), 'No preset on the Floor plays number 7.')
        self.assertNotIn('opened', amp_js('ampUsersWords({state: "unknown", all: true}, 7, "X")'))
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
        row = amp(7, original='old', full='pc')
        row['versions']['full']['note'] = 'At number 6 now: sending it moves it to number 7'
        spot = {'id': 'a', 'name': 'Amp A', 'what': 'amp'}
        amps = {'shown': True, 'numbers': {'6': spot, '7': spot}, 'rows': {'a': row}, 'held': {'6': ['full'], '7': ['original']}}
        rows = [{'id': 'a', 'name': 'Amp A', 'icon': 'x', 'gear': 'amp'}]
        got = amp_js(f'[6, 7].map(n => ampOnBlock({json.dumps(amps)}, {json.dumps(rows)}, {{model: "HD2_AmpNAMA2Full", fullModel: n}}))')
        self.assertEqual([(g['state'], g['missing']) for g in got], [('floor', False), ('pc', True)])
        self.assertEqual(amp_js(f'ampWaiting({json.dumps(row)})'), ['full'])   # (sent again, it moves)
        choices = amp_js(f'ampVersionChoices({json.dumps(got[0])}, {{block: {{dsp: 0, id: "block1", model: "HD2_AmpNAMA2Full"}}, blocks: []}}).segments')
        self.assertEqual([c['why'] for c in choices if c['current']], ['This block plays it'])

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
                            ('ampPickerCards', 'if (!ampsOn() ||'), ('ampTileWords', "if (!on || !on.missing || !on.amp) return '';"),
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


@unittest.skipUnless(NODE, 'node is not installed')
class FullNumberTests(unittest.TestCase):
    """A Full plays from its amp's number, or from a number of its own (sent with v0.10.0)."""

    def test_a_full_block_on_a_number_of_its_own_plays_it(self):
        amps = {'shown': True, 'numbers': {'9': {'id': 'a', 'what': 'amp'}, '40': {'id': 'a', 'what': 'amp'}},
                'held': {'9': ['original'], '40': ['full']}, 'rows': {'a': amp(9, original='floor', full='pc')}}
        rows = [{'id': 'a', 'name': 'Copper Lead 50'}]
        got = amp_js(f'[40, 9].map(n => ampOnBlock({json.dumps(amps)}, {json.dumps(rows)}, {{model: "HD2_AmpNAMA2Full", fullModel: n}}))'
                     '.map(x => [x.state, x.missing])')
        self.assertEqual(got, [['floor', False], ['pc', True]])

    def test_the_tile_says_nothing_until_the_floors_table_is_read(self):
        # (seen on a Floor 2026-12-31: a block on number 10, which holds an amp whose own number is 102)
        rows = [{'id': 'a', 'name': 'Copper Lead 50', 'floorModels': {'original': 102}}]
        def says(held, number=10, **states):
            amps = {'shown': True, 'numbers': {'10': {'id': 'a', 'what': 'amp'}, '102': {'id': 'a', 'what': 'amp'}},
                    'held': held, 'rows': {'a': amp(102, **(states or {'original': 'floor'}))}}
            block = {'model': 'HD2_AmpNAMLite', 'slot': number}
            return amp_js(f'ampTileWords(ampOnBlock({json.dumps(amps)}, {json.dumps(rows)}, {json.dumps(block)}), {json.dumps(amps)})')
        self.assertEqual(says(None), '')
        self.assertEqual(says({'10': ['original'], '102': ['original']}), '')
        self.assertEqual(says({'10': ['light16'], '102': ['original']}), 'No A2 Lite')
        # at the amp's own number its record tells, with or without the table
        self.assertEqual(says(None, 102, original='pc'), 'No A2 Lite')
        self.assertEqual(says(None, 102, original='damaged'), 'Damaged')
        self.assertEqual(says(None, 102), '')

    def test_the_chain_is_drawn_anew_when_a_tiles_words_change(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        names = re.search(r'^const chainNames = .*$', page, re.M).group()
        before = 'let said = "No A2 Lite"; const state = {blocks: [1]}, capture = () => ({name: "A"}), ampTileSays = () => said;'
        got = run_js_source(f'{before} {names} const first = JSON.stringify(chainNames()); said = "";', '[first, JSON.stringify(chainNames())]')
        self.assertNotEqual(*got)

    def at_9(self, held, models):
        """An amp at 5 with its Full at 9, as an A2 Lite and a Full block on 9 read it."""
        spot = {'id': 'a', 'name': 'Amp A', 'what': 'amp'}
        amps = {'shown': True, 'numbers': {'5': spot, '9': spot}, 'rows': {'a': amp(5, original='floor', full='pc')}, 'held': held}
        rows = [{'id': 'a', 'name': 'Amp A', 'floorModels': models}]
        return amp_js(f'[{{model: "HD2_AmpNAMLite", slot: 9}}, {{model: "HD2_AmpNAMA2Full", fullModel: 9}}]'
                      f'.map(b => ampOnBlock({json.dumps(amps)}, {json.dumps(rows)}, b)).map(x => [x.state, x.missing])')

    def test_before_the_floor_is_read_the_row_says_where_the_full_is(self):
        self.assertEqual(self.at_9(None, {'original': 5, 'full': 9})[1], ['floor', False])
        self.assertEqual(self.at_9(None, {'original': 5})[1], ['pc', True])
        self.assertEqual(self.at_9({'5': ['original']}, {'original': 5, 'full': 9})[1], ['pc', True])     # (read: the Floor's word)

    def test_a_version_at_the_amps_number_does_not_play_at_the_fulls(self):
        for held in ({'5': ['original'], '9': ['full']}, None):
            self.assertEqual(self.at_9(held, {'original': 5, 'full': 9})[0], ['other', True])
        self.assertEqual(amp_js('ampSilentWords("other", "A2 Lite")'), 'No A2 Lite at this number')

    def test_auto_alone_draws_the_panel_again(self):
        """Auto going on or off on the Floor changes nothing else of the block: both panels' keys hold it."""
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        for name, kind in (('block', 'block'), ('target', 'edit')):
            key = page.split(f"const key = JSON.stringify(['{kind}', {name}.dsp", 1)[1].split('\n', 1)[0]
            self.assertIn(f'!!{name}.auto,', key)

    def test_the_version_row_of_a_block_on_auto_says_so(self):
        on = {'num': 9, 'variant': 'original', 'row': {'id': 'a'}, 'amp': amp(9, original='floor', full='floor')}
        for auto in (True, False):
            block = {'dsp': 0, 'id': 'block1', **({'auto': True} if auto else {})}
            got = amp_js(f'ampVersionChoices({json.dumps({**on, "state": "floor"})}, {{block: {json.dumps(block)}, blocks: []}})')
            self.assertEqual(got['auto'], auto)
            current = next(s for s in got['segments'] if s['current'])
            self.assertEqual(current['why'], 'This block plays it' + (', chosen by Auto: another Model may play another version' if auto else ''))

    def test_the_version_row_says_why_a_full_has_to_be_sent_again(self):
        row = amp(9, original='floor', full='pc')
        row['versions']['full']['note'] = 'On the Floor where no block plays it: send it again'
        on = {'num': 9, 'variant': 'original', 'row': {'id': 'a'}, 'amp': row}
        got = amp_js(f'ampVersionChoices({json.dumps(on)}, {{block: {{dsp: 0, id: "block1"}}, blocks: []}}).segments'
                     '.filter(s => s.v === "full").map(s => [s.why, s.offer, s.can])')
        self.assertEqual(got, [['On the Floor where no block plays it: send it again', 'send', False]])


if __name__ == '__main__':
    unittest.main()
