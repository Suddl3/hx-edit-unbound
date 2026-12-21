"""Per-block looks on the Floor (hx-unbound-floor CONTRACT 7, its block table): a block's own look inside one preset.

The look kept ("default": the default for its kind even in a preset with a background), what goes to the Floor tools
(floor_send.stored_blocks, only with tools and firmware that have the table: blocks_on), the draft (floor_live's two
looks), the one panel for the selected block in Focus Mode and the Workbench, and its words (floor_packs.js tabNote).
No HX Edit, no Floor."""
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import floor_live  # noqa: E402
import floor_send  # noqa: E402
import focus_view  # noqa: E402
from focus_view import DRAFT_KEY, LOOKS_KEY  # noqa: E402
import test_workbench_floor_send as packs_tests  # noqa: E402
from test_workbench_floor_send import run_js_source  # noqa: E402
from test_floor_presets import unmoved  # noqa: E402

SCENES = {'studio': {}, 'dusk': {}, 'aurora': {}}
PICTURES = {'model:amp_a.png': {}, 'capture:tweed_bassman': {}}
MODELS = {'HD2_AmpA': {'key': 'amp'}, 'HD2_DelayTest': {'key': 'delay'}}
PRESET = {'setlist': 0, 'number': 5, 'name': 'Clean'}
HERE = {'setlist': 0, 'number': 5}


def change(settings, **asked):
    return focus_view.look_change(settings, dict({'scope': 'block', 'preset': HERE, 'key': 'HD2_AmpA'}, **asked), PRESET,
                                  SCENES, PICTURES, MODELS)


def keep(settings, **asked):
    got = change(settings, **asked)
    return dict(settings, **got)


class KeptTests(unittest.TestCase):
    def test_the_kind_default_inside_a_preset_with_a_background(self):
        whole = {LOOKS_KEY: {'0:5': {'name': 'Clean', 'scene': 'dusk', 'blocks': {}}}}
        settings = keep(whole, default=True)
        self.assertEqual(settings[LOOKS_KEY]['0:5']['blocks'], {'HD2_AmpA': {'default': True}})
        settings = keep(settings, scene='aurora')                 # its own: no longer the default
        self.assertEqual(settings[LOOKS_KEY]['0:5']['blocks'], {'HD2_AmpA': {'scene': 'aurora'}})
        settings = keep(settings, default=True)
        settings = keep(settings, scene=None)                     # back to the preset's: nothing of its own
        self.assertEqual(settings[LOOKS_KEY]['0:5']['blocks'], {})

    def test_the_default_says_nothing_without_a_preset_background(self):
        self.assertEqual(change({}, default=True), {})            # (it is what the block has anyway)
        self.assertEqual(focus_view._choice({'default': True, 'scene': 'dusk'}), {'scene': 'dusk'})
        self.assertEqual(focus_view._choice({'default': 'yes'}), {})


class SentTests(unittest.TestCase):
    LOOKS = {LOOKS_KEY: {'0:5': {'name': 'Clean', 'scene': 'dusk', 'blocks': {
        'HD2_AmpA': {'default': True, 'picture': 'model:amp_a.png'}, 'slot:21': {'scene': 'aurora', 'picture': 'capture:tweed_bassman'},
        'HD2_DelayTest': {'picture': 'model:gone.png'}}}}}

    def setUp(self):
        # (a Floor whose presets were never moved: each preset's number is setlist * 128 + its place)
        patch = mock.patch.object(floor_send, 'preset_numbers', return_value=unmoved({'0:5': 'Clean'}))
        patch.start()
        self.addCleanup(patch.stop)

    def test_stored_blocks_as_the_floor_tools_take_them(self):
        with mock.patch.object(floor_send, 'hx_edit_res', return_value=Path('res')), \
                mock.patch.object(focus_view, 'picture_symbols', return_value={'amp_a.png': 'HD2_AmpA'}):
            got = floor_send.stored_blocks(self.LOOKS)
        self.assertEqual(got, {'5': {'HD2_AmpA': {'default': True, 'picture': 'model:HD2_AmpA'},
                                     'slot:21': {'scene': 'aurora', 'picture': 'capture:tweed_bassman'}}})

    def test_the_draft_is_shown_not_saved(self):
        settings = dict(self.LOOKS, **{DRAFT_KEY: {'key': '0:5', 'look': {'name': 'Clean', 'blocks': {'HD2_AmpA': {'scene': 'studio'}}}}})
        with mock.patch.object(floor_send, 'hx_edit_res', return_value=None):
            self.assertEqual(floor_send.stored_blocks(settings, shown=True), {'5': {'HD2_AmpA': {'scene': 'studio'}}})
            saved = floor_send.stored_blocks(settings)
        self.assertEqual(saved['5']['slot:21'], {'scene': 'aurora', 'picture': 'capture:tweed_bassman'})

    def test_blocks_go_only_with_tools_and_firmware_that_have_the_table(self):
        good = {'firmware': {'artPacks': True, 'version': 1, 'blocks': True}}
        for contract, seen, want in ((7, good, True), (6, good, False), (7, {'firmware': {'artPacks': True, 'version': 1, 'blocks': False}}, False),
                                     (7, {'firmware': {'artPacks': False, 'version': 1, 'blocks': True}}, False), (7, {}, False),
                                     (7, {'firmware': {'artPacks': True, 'version': 2}}, False),     # ver 2 alone: no block table
                                     (7, {'firmware': None}, False)):
            with mock.patch.object(floor_send, 'tools_root', return_value='root'), \
                    mock.patch.object(floor_send, 'tools_contract', return_value=contract):
                self.assertEqual(floor_send.blocks_on({}, seen), want, (contract, seen))
        with mock.patch.object(floor_send, 'tools_root', return_value=None):
            self.assertFalse(floor_send.blocks_on({}, good))

    def test_the_block_table_is_blk_in_the_firmware_feat(self):
        def blocks(feat, ver=1):
            firmware = {'artPacks': True, 'names': 'helix', 'version': ver, 'answers': True, 'identify': True}
            if feat is not None:
                firmware['feat'] = feat
            return floor_send.seen_from_status({'event': 'status', 'ok': True, 'firmware': firmware}, 1)['firmware']['blocks']
        self.assertIs(blocks(['mirror', 'meter', 'focus', 'art', 'blk']), True)
        self.assertIs(blocks(['mirror', 'meter', 'focus', 'art'], ver=2), False)      # a ver 2 of another branch: no table
        self.assertIsNone(blocks(None))                                                 # tools that give no feat: can't tell

    def test_the_live_look_shows_a_block_draft(self):
        settings = dict(self.LOOKS, **{DRAFT_KEY: {'key': '0:5', 'look': {'name': 'Clean', 'scene': 'dusk', 'blocks': {'HD2_AmpA': {'scene': 'studio'}}}}})
        store = {'backgrounds': {'assign': {'scenes': list(SCENES), 'stored': {'5': 'dusk'}, 'blocks': floor_send.stored_blocks(self.LOOKS)}}}
        shown = floor_live.LiveLook._shown.__get__(floor_live.LiveLook.__new__(floor_live.LiveLook))
        with mock.patch.object(floor_send, 'tools_root', return_value='root'), \
                mock.patch.object(floor_send, 'tools_contract', return_value=7), \
                mock.patch.object(floor_send, 'hx_edit_res', return_value=None):
            got = shown(store, settings)
            self.assertEqual(got['backgrounds']['assign']['blocks'], {'5': {'HD2_AmpA': {'scene': 'studio'}}})
            no_blocks = {'backgrounds': {'assign': {'scenes': list(SCENES), 'stored': {'5': 'dusk'}}}}
            self.assertIsNone(shown(no_blocks, settings), "tools or firmware without the table: no block draft to show")


class PanelTests(unittest.TestCase):
    def source(self):
        return packs_tests.PacksTests.DOC + (ROOT / 'floor_packs.js').read_text(encoding='utf-8') + packs_tests.PacksTests.HELP

    def test_the_words(self):
        cases = [['block', {'blocks': True, 'drafts': True, 'draft': True, 'live': True}],
                 ['block', {'blocks': True, 'drafts': True, 'draft': False, 'live': True}],
                 ['block', {'blocks': True, 'drafts': True, 'draft': True}],
                 ['block', {'drafts': True, 'draft': True}], ['block', {'drafts': True}], ['block', None]]
        notes = run_js_source(self.source(), f'{json.dumps(cases)}.map(([t, s]) => P.tabNote(t, s))')
        self.assertEqual(notes, ['On your Floor now · save the preset to keep it.', 'On your Floor · saved with the preset.',
                                 'Save the preset to keep it · on your Floor when HX Edit closes.',
                                 'Shown here only: your Floor’s firmware can’t show a look for one block. Save the preset to keep it.',
                                 'Shown here only: your Floor’s firmware can’t show a look for one block. Saved with the preset.',
                                 'Shown here only: your Floor’s firmware can’t show a look for one block.'])

    def test_one_panel_in_both_pages(self):
        # look panel v2 (Nick, 2026-12-12): one question, one grid, the same parts and words in both pages
        for page in ('focus_view.html', 'workbench.html'):
            body = (ROOT / page).read_text(encoding='utf-8')
            for gone in ('>This preset</button>', '>Defaults</button>', 'role="tablist"', 'background comes from', "'Use for every '",
                         "'Use for the whole preset'", 'Put this preset back on the defaults', "source('own'"):
                self.assertNotIn(gone, body, (page, gone))
            for words in ("[['scene', 'Background'], ['picture', 'Picture']]", "'Apply to'", 'LW.levels(lookPart)', 'LW.hint(lookLevel, lookPart, word)',
                          "LW.clear('preset')", 'LW.clearPreset', '{ownPacks: true}', 'LW.showing'):
                self.assertIn(words, body, (page, words))

    def test_the_shared_words(self):
        got = run_js_source(self.source(), """(() => { const W = P.lookWords; return {
            levels: [W.levels('scene'), W.levels('picture')],
            kinds: [['amp', 'Amp'], ['eq', 'EQ'], ['dynamics', 'Dynamics'], ['impulse response', 'IR'], ['default', 'Everything else']].map(([k, l]) => W.level('kind', W.kindWord(k, l))),
            hints: [W.hint('block', 'scene', 'amp'), W.hint('preset', 'scene', 'amp'), W.hint('kind', 'scene', 'amp'), W.hint('block', 'picture', 'amp')],
            from: [W.from('own', 'amp'), W.from('preset', 'amp'), W.from('default', 'amp'), W.from('capture'), W.from('model')],
            follows: [W.follows('x', 'amp'), W.follows(null, 'amp')], clear: [W.clear('block', 'x', 'amp'), W.clear('block', null, 'amp'), W.clear('preset')]}; })()""")
        self.assertEqual(got['levels'], [['block', 'preset', 'kind'], ['block']])           # (a picture is the block's only)
        self.assertEqual(got['kinds'], ['Every amp', 'Every EQ', 'Every dynamics block', 'Every IR', 'Every other block'])
        self.assertEqual(got['hints'], ['Pick a background for this block, in this preset', 'Pick a background for every block in this preset',
                                        'Pick the default background for every amp, in every preset', 'Pick a picture for this block, in this preset'])
        self.assertEqual(got['from'], ['Set for this block only', 'From this preset', 'The default for every amp',
                                       'The capture’s own picture', 'The model’s own picture'])
        self.assertEqual(got['follows'], ['Follows the preset', 'Follows the amp default'])
        self.assertEqual(got['clear'], ['Follow the preset', 'Follow the amp default', 'No preset background'])

    def test_one_status_said_once(self):
        # the chip says whether the Floor is in step; while it says the preset's look is a draft, the footer says nothing
        # more for the levels the draft is about (a block's look only with the block table), never the same thing twice
        draft = {'chip': {'key': 'draft', 'tone': 'ok', 'shown': True}, 'live': True, 'drafts': True, 'draft': True, 'blocks': True}
        old = dict(draft, blocks=False)
        cases = [['block', draft], ['preset', draft], ['kind', draft], ['block', old], ['block', dict(draft, chip={'key': 'in-step', 'tone': 'ok'}, draft=False)]]
        notes = run_js_source(self.source(), f'{json.dumps(cases)}.map(([l, s]) => P.lookWords.note(l, s))')
        self.assertEqual(notes, ['', '', 'On your Floor at once.',
                                 'Shown here only: your Floor’s firmware can’t show a look for one block. Save the preset to keep it.',
                                 'On your Floor · saved with the preset.'])

    def test_the_chip_leaves_art_packs_to_the_page(self):
        state = {'chip': {'key': 'behind', 'tone': 'wait', 'why': 'gear-behind', 'now': 'named', 'floor': '3d'}}
        src = self.source() + """
const own = P.FloorChip(() => {}, {ownPacks: true}), plain = P.FloorChip(() => {});"""
        got = run_js_source(src, f"(() => {{ own.set({json.dumps(state)}); plain.set({json.dumps(state)});"
                                 " const b = n => [...(n.tag === 'button' ? [n.textContent] : []), ...n.children.flatMap(b)];"
                                 " return [b(own.el), b(plain.el)]; })()")
        self.assertNotIn('Art packs', got[0])
        self.assertIn('Art packs', got[1])

if __name__ == '__main__':
    unittest.main()
