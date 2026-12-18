"""Preview "as Lite" across a profile change or the next tone (Floor run 2026-12-18), and no raw model symbol in a notice.

A. A profile changed while a preview "as Lite" played put the block back to NAM Lite 16 in between (the end before the
next start), and the next start then failed: "The selected block changed while the preview was sent". Now the block
keeps the temporary NAM A2 Lite and only its number changes (tone_view.js swapAsLite); it goes back to its own model at
a real end only, Undo going back over every step. A card never says "Playing on" when nothing plays.

B. "HD2_AmpNAMLite16" with an OK: restoreAsLite's read-back of the model was named like its sentence ("back") and hid
it, so the raw symbol was the close's notice. Notices are also made plain on both sides (plain_notice,
workbenchPlainNotice)."""
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tests'))

from test_focus_view import NODE, run_js, run_js_source   # noqa: E402

TONE_VIEW = (ROOT / 'src' / 'tone_view.js').read_text(encoding='utf-8')
LITE16 = 'HD2_AmpNAMLite16'


def function_source(name, source=TONE_VIEW):
    """One of tone_view.js's own functions (two-space indent), as it is."""
    start = source.index(f'\n  function {name}(') + 1
    end = source.index('\n  }\n', start) + len('\n  }\n')
    return source[start:end]


# (the pieces of the session the functions use, with a block and HX Edit's undo position kept in plain objects)
STUBS = r'''
const NAM_BLOCKS = {HD2_AmpNAMLite: 'NAM A2 Lite', HD2_AmpNAMPedal: 'NAM Pedal', HD2_AmpNAMLite16: 'NAM Lite 16', HD2_AmpNAMLite14: 'NAM Lite 14'};
const optimizedTargets = true, contextVersion = 1;
const sent = [], replies = [];
const block = {model: 'HD2_AmpNAMLite', slot: 40};
let position = 11;          // (HX Edit's undo position; each step +1, each Undo back one, the steps kept to undo)
const steps = [];
const send = message => sent.push(message);
const undoIndex = () => position;
const boundModel = () => block.model;
const storeSlotNow = () => block.slot;
const publishTarget = () => {};
const poll = (request, next) => { try { const value = next(true); if (value) replies.push(value); } catch (error) { replies.push({error: error.message}); } };
const step = (model, slot) => { steps.push({model: block.model, slot: block.slot}); Object.assign(block, {model, slot}); position += 1; };
const targetBinding = {
  setIndex: (editor, dsp, name, slot) => step(block.model, slot),
  setModelCapture: (editor, dsp, name, model, slot) => step(model, slot),
  undo: () => { Object.assign(block, steps.pop()); position -= 1; },
};
// (as Lite playing: Lite 16 on its own Model 1 (position 10), made the A2 Lite on Model 40 (position 11))
steps.push({model: 'HD2_AmpNAMLite16', slot: 1});
let active = {targetVersion: 3, context: 1, tile: {block: 'b'}, undoAfter: 11,
              transfer: {store: true, slot: 40, cid: 'aa', editor: 'e', dsp: 0, block: 'block0'},
              origin: {undo: 10, slot: 1, block: 'block0', model: 'HD2_AmpNAMLite16'}};
'''


@unittest.skipUnless(NODE, 'node is not installed')
class SwapTests(unittest.TestCase):
    PIECES = STUBS + function_source('swapAsLite') + function_source('putBackModel') + function_source('restoreAsLite')

    def run_piece(self, expression):
        return run_js_source(self.PIECES, expression)

    def test_a_new_profile_keeps_the_temporary_lite_and_gives_the_old_number_back(self):
        got = self.run_piece('(swapAsLite({targetVersion: 3, cid: "bb"}, 41), {block, active, sent, replies})')
        self.assertEqual(got['block'], {'model': 'HD2_AmpNAMLite', 'slot': 41})        # (never back to Lite 16)
        self.assertEqual(got['active']['origin']['model'], LITE16)                    # (the way back is kept)
        self.assertEqual(got['active']['origin']['trail'], [11])
        self.assertEqual(got['active']['transfer']['slot'], 41)
        self.assertEqual(got['replies'], [{'slot': 41, 'store': True, 'freeSlots': [], 'swapped': True}])
        self.assertIn({'type': 'storePreviewEnded', 'number': 40, 'cid': 'aa', 'state': 'restored'}, got['sent'])
        self.assertEqual([m['number'] for m in got['sent'] if m['type'] == 'storePreviewAsLite'], [41])

    def test_the_real_end_goes_back_over_every_step_with_the_blocks_own_controls(self):
        got = self.run_piece('(swapAsLite({targetVersion: 3, cid: "bb"}, 41), swapAsLite({targetVersion: 3, cid: "cc"}, 42),'
                             ' {how: putBackModel(active.transfer, active.origin), block, position})')
        self.assertEqual(got['how'], 'undo')
        self.assertEqual(got['block'], {'model': LITE16, 'slot': 1})
        self.assertEqual(got['position'], 10)

    def test_a_changed_block_is_not_swapped(self):
        got = self.run_piece('(() => { block.model = "HD2_AmpNAMLite16"; try { swapAsLite({targetVersion: 3}, 41); return "swapped"; }'
                             ' catch (error) { return error.message; } })()')
        self.assertIn('The block changed while the preview played', got)

    def test_the_close_says_back_to_its_block_in_words(self):
        # (B: the notice was the raw model symbol read back after the restore)
        got = self.run_piece('(() => { let said = null; const ended = (state, words) => { said = [state, words]; return {}; };'
                             ' restoreAsLite({action: "close"}, active.transfer, active.origin, ended, () => ({})); return said; })()')
        self.assertEqual(got, ['restored', 'Back to NAM Lite 16.'])

    def test_no_sentence_in_restore_as_lite_is_shadowed(self):
        body = function_source('restoreAsLite')
        self.assertEqual(len(re.findall(r'\b(?:let|const) back\b', body)), 1)


class PlainNoticeTests(unittest.TestCase):
    CASES = [('HD2_AmpNAMLite16', ''), ('  HD2_AmpNAMLite16. ', ''), ('Back to NAM Lite 16.', 'Back to NAM Lite 16.'),
             ('The block is HD2_AmpNAMLite14 again.', 'The block is NAM Lite 14 again.'),
             ('Back to HD2_AmpUnknownThing.', 'Back to the block.'), ('', '')]

    def test_python(self):
        from tone_preview import plain_notice
        for text, plain in self.CASES:
            self.assertEqual(plain_notice(text), plain, text)
            self.assertNotRegex(plain_notice(text), r'HD2_')

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_page(self):
        got = run_js(['workbench_layout.js'], '%s.map(workbenchPlainNotice)' % [c[0] for c in self.CASES])
        self.assertEqual(got, [c[1] for c in self.CASES])

    def test_every_notice_goes_through_it(self):
        source = (ROOT / 'src' / 'tone_preview.py').read_text(encoding='utf-8')
        self.assertIn("notice = notice and plain_notice(notice[0]) and (plain_notice(notice[0]), notice[1])", source)
        page = (ROOT / 'src' / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn('const text = workbenchPlainNotice(words);', page)               # (stickyNote, with its OK)
        self.assertIn('line.textContent = workbenchPlainNotice(words);', page)         # (toast)


class SessionTests(unittest.TestCase):
    """The next profile while a preview "as Lite" plays: as Lite again, no question, no end in between."""

    def setUp(self):
        import test_store_preview
        self.outer = test_store_preview.SessionTests('test_select_previews_from_the_borrowed_number')
        self.outer.setUp()
        self.addCleanup(self.outer.doCleanups)

    def test_the_choice_carries_over_and_the_block_only_changes_number(self):
        import nam_modes
        p, browser, store = self.outer.make()
        p.navigation_state = dict(p.navigation_state, blockModel=LITE16)
        p.optimized_target = lambda: LITE16
        p.full_target = lambda: False
        played = []

        def command(session, action, **kw):
            if action == 'audition':
                played.append(kw)
                # (tone_view.js: the block is the temporary A2 Lite now, its own model kept to go back to)
                p.navigation_state = dict(p.navigation_state, preview=True, bound=True, blockModel='HD2_AmpNAMLite',
                                          blockOwnModel=LITE16)
            return {'slot': 128, 'store': True, 'freeSlots': []}
        p.command = Mock(side_effect=command)
        with patch.object(nam_modes, 'choose_optimized', side_effect=AssertionError('no native dialog')), \
             patch.object(nam_modes, 'cached_mode', return_value=None), patch('tone_preview.read_url', return_value=b'{}'):
            self.outer.case.run_session(p, browser, 'choose:as-lite', ((11, 'token'), None))
        self.assertEqual(len(played), 2)
        self.assertTrue(all(kw.get('asLite') for kw in played))
        self.assertNotIn('swap', played[0])
        self.assertTrue(played[1].get('swap'))
        self.assertEqual([c for c in p.command.call_args_list if c.args[1] == 'storeRestore'], [])
        self.assertIsNone(store.start.call_args_list[1].args[3])          # (no end_previous: nothing put back between)
        self.assertIsNone(self.outer.case.trays[-1]['question'])          # (asked once, for the first only)


if __name__ == '__main__':
    unittest.main()
