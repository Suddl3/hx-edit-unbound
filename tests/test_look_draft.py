"""Look sync, stage 2 (docs/LIVE_LOOK.md section 11): a preset's own look is a draft until the preset is saved.

The settings' shape (focus_view.DRAFT_KEY beside presetLooks), the change made on the draft (draft_change), Save preset
and a discard (draft_saved, the launcher's preset_round from the version slots' own detector), the live look's two looks
(floor_live: the look shown to RAM, the saved one to the card), the close putting the saved look back on the Floor's
screen (floor_send.note_draft, apply_look), and the words (floor_packs.js tabNote, the draft chip). Floor tools older than
the two looks keep stage 1. No HX Edit, no Floor."""
import json
import sys
import tempfile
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
import test_floor_live as live_tests  # noqa: E402  (as modules: their classes are not collected here again)
import test_workbench_floor_send as packs_tests  # noqa: E402
from test_floor_send import FakeLibrary, FakeMemory  # noqa: E402
from test_workbench_floor_send import run_js_source  # noqa: E402
from test_floor_presets import unmoved  # noqa: E402

SCENES = {'studio': {}, 'dusk': {}, 'aurora': {}}
MODELS = {'HD2_DelayTest': {'key': 'delay'}}
PRESET = {'setlist': 0, 'number': 5, 'name': 'Clean'}
SAVED = {'name': 'Clean', 'scene': 'studio', 'blocks': {}}


def change(**more):
    return dict({'scope': 'preset', 'preset': {'setlist': 0, 'number': 5}}, **more)


def draft(look, key='0:5'):
    return {DRAFT_KEY: {'key': key, 'look': look}}


class DraftSettingsTests(unittest.TestCase):
    def test_settings_from_before_have_no_draft(self):
        for settings in ({}, {DRAFT_KEY: None}, {DRAFT_KEY: 'x'}, {DRAFT_KEY: {'key': '40:5', 'look': None}},
                         {DRAFT_KEY: {'key': '0:5', 'look': 'dusk'}}):
            with self.subTest(settings=settings):
                self.assertIsNone(focus_view.look_draft(settings))
        old = {LOOKS_KEY: {'0:5': SAVED}}
        self.assertEqual(focus_view.shown_looks(old), focus_view.preset_looks(old))

    def test_the_draft_is_shown_and_not_saved(self):
        settings = dict({LOOKS_KEY: {'0:5': SAVED, '0:6': dict(SAVED, scene='aurora')}},
                        **draft({'name': 'Clean', 'scene': 'dusk', 'blocks': {}}))
        self.assertEqual(focus_view.preset_looks(settings)['0:5']['scene'], 'studio')
        self.assertEqual(focus_view.shown_looks(settings)['0:5']['scene'], 'dusk')
        self.assertEqual(focus_view.look_view(settings)['presets']['0:5']['scene'], 'dusk')       # (the panes show it)
        patch = mock.patch.object(floor_send, 'preset_numbers', return_value=unmoved({'0:5': 'Clean', '0:6': 'Clean'}))
        patch.start()
        self.addCleanup(patch.stop)
        self.assertEqual(floor_send.stored_scenes(settings), {'5': 'studio', '6': 'aurora'})       # (the card)
        self.assertEqual(floor_send.stored_scenes(settings, shown=True), {'5': 'dusk', '6': 'aurora'})
        taken_off = dict(settings, **draft(None))                                                   # (the look taken off)
        self.assertNotIn('0:5', focus_view.shown_looks(taken_off))
        self.assertEqual(floor_send.stored_scenes(taken_off, shown=True), {'6': 'aurora'})

    def test_a_preset_or_block_change_is_a_draft(self):
        settings = {LOOKS_KEY: {'0:5': SAVED}}
        keys = focus_view.draft_change(settings, change(scene='dusk'), PRESET, SCENES, {}, MODELS)
        self.assertEqual(keys, draft({'name': 'Clean', 'scene': 'dusk', 'blocks': {}}))
        settings.update(keys)
        keys = focus_view.draft_change(settings, change(scope='block', key='HD2_DelayTest', scene='aurora'), PRESET, SCENES,
                                       {}, MODELS)
        self.assertEqual(keys, draft({'name': 'Clean', 'scene': 'dusk', 'blocks': {'HD2_DelayTest': {'scene': 'aurora'}}}))
        self.assertEqual(focus_view.preset_looks(dict(settings, **keys)), {'0:5': SAVED}, 'presetLooks as saved')
        settings.update(keys)
        # back to the saved look: no draft left
        settings.update(focus_view.draft_change(settings, change(scope='block', key='HD2_DelayTest', scene=None), PRESET,
                                                SCENES, {}, MODELS))
        self.assertEqual(focus_view.draft_change(settings, change(scene='studio'), PRESET, SCENES, {}, MODELS), {DRAFT_KEY: None})
        # taking the preset's look off is a draft too
        self.assertEqual(focus_view.draft_change({LOOKS_KEY: {'0:5': SAVED}}, change(clear=True), PRESET, SCENES, {}, MODELS),
                         draft(None))

    def test_a_default_change_with_a_draft_open_changes_the_saved_looks_only(self):
        settings = dict({LOOKS_KEY: {'0:5': SAVED}}, **draft({'name': 'Clean', 'scene': 'dusk', 'blocks': {}}))
        keys = focus_view.draft_change(settings, {'scope': 'default', 'category': 'default', 'scene': 'aurora'}, PRESET,
                                       SCENES, {}, MODELS)
        self.assertEqual(keys['floorLook']['assign']['default'], 'aurora')
        self.assertEqual(keys.get(DRAFT_KEY), draft({'name': 'Clean', 'scene': 'dusk', 'blocks': {}})[DRAFT_KEY])
        self.assertEqual(focus_view.preset_looks(dict(settings, **keys))['0:5']['scene'], 'studio')

    def test_save_preset_keeps_the_draft_where_the_preset_was_saved(self):
        settings = dict({LOOKS_KEY: {'0:5': SAVED}}, **draft({'name': 'Clean', 'scene': 'dusk', 'blocks': {}}))
        self.assertEqual(focus_view.draft_saved(settings, '0:5', 'Clean'),
                         {LOOKS_KEY: {'0:5': {'name': 'Clean', 'scene': 'dusk', 'blocks': {}}}, DRAFT_KEY: None})
        # Save As: kept under the new place and name; the preset left as it was keeps its own saved look
        self.assertEqual(focus_view.draft_saved(settings, '1:7', 'Clean 2')[LOOKS_KEY],
                         {'0:5': SAVED, '1:7': {'name': 'Clean 2', 'scene': 'dusk', 'blocks': {}}})
        self.assertEqual(focus_view.draft_saved(dict(settings, **draft(None)), '0:5', 'Clean'), {LOOKS_KEY: {}, DRAFT_KEY: None})
        self.assertEqual(focus_view.draft_saved({LOOKS_KEY: {}}, '0:5'), {})

    def test_drafts_need_floor_tools_that_take_two_looks(self):
        with mock.patch.object(floor_send, 'tools_root', return_value=Path('tools')):
            with mock.patch.object(floor_send, 'tools_contract', return_value=5):
                self.assertFalse(floor_send.drafts_on({}))
            with mock.patch.object(floor_send, 'tools_contract', return_value=6):
                self.assertTrue(floor_send.drafts_on({}))
        with mock.patch.object(floor_send, 'tools_root', return_value=None):
            self.assertTrue(floor_send.drafts_on({}))


class DraftLiveTests(unittest.TestCase):
    """The live look with a draft: two looks, the one shown to RAM and the saved one to the card."""

    setUp = live_tests.LiveTests.setUp
    popen = live_tests.LiveTests.popen
    answer = live_tests.LiveTests.answer
    applied = live_tests.LiveTests.applied
    hash_of = live_tests.LiveTests.hash_of

    def live(self, settings, contract=6):
        for patch in (mock.patch.object(floor_send, 'tools_root', return_value=self.folder),
                      mock.patch.object(floor_send, 'tools_contract', return_value=contract),
                      mock.patch.object(floor_send, 'preset_numbers', return_value=unmoved({'0:5': 'Clean'}))):
            patch.start()
            self.addCleanup(patch.stop)
        self.settings = settings
        live = floor_live.LiveLook(self.library, FakeMemory, settings=settings, popen=self.popen,
                                   on_change=self.changes.release)
        self.addCleanup(lambda: [w.end() for w in self.workers if w.code is None])
        live.start()
        self.answer(live, event='state', ram='live', icons_ram='live')
        return live

    def asks(self):
        return [a for a in self.workers[-1].asks if a['do'] == 'look']

    def test_a_draft_goes_as_two_looks_and_the_saved_one_is_marked(self):
        self.store = {'backgrounds': {'assign': {'default': 'dusk', 'stored': {}}}}
        live = self.live(dict({'linkBridge': True}, **draft({'name': 'Clean', 'scene': 'dusk', 'blocks': {}})))
        self.assertTrue(live.change())
        ask = self.asks()[-1]
        saved = self.hash_of(self.store)
        shown = dict(self.store, backgrounds={'assign': {'default': 'dusk', 'stored': {'5': 'dusk'}}})
        self.assertEqual(ask['look'], f'{saved}-{self.hash_of(shown)}')
        read = lambda key: json.loads(Path(ask[key]).read_text(encoding='utf-8'))['backgrounds']['assign']['stored']
        self.assertEqual((read('input'), read('saved')), ({'5': 'dusk'}, {}))
        self.answer(live, event='live', look=ask['look'], ram='live', saving=False, draft=True, missing_captures=[])
        self.assertEqual(self.applied()['look'], saved, 'the card holds the saved look')
        self.assertTrue(floor_send.draft_on_floor(self.folder) and live.view()['draft'])
        self.assertTrue(live.change())
        self.assertEqual(len(self.asks()), 1, 'the same draft again: nothing to send')
        # discarded: the saved look goes back to the screen (its name alone, no second file)
        live.settings = {'linkBridge': True}
        self.assertTrue(live.change())
        back = self.asks()[-1]
        self.assertEqual((back['look'], 'saved' in back), (saved, False))
        self.answer(live, event='live', look=saved, ram='live', saving=False, draft=False, missing_captures=[])
        self.assertFalse(floor_send.draft_on_floor(self.folder) or live.view()['draft'])

    def test_a_look_in_a_setlist_never_read_is_held_and_nothing_cleared(self):
        """Review of f1bb8af, item 2: no reading of a look's setlist, no number kept: the live look sends nothing (the
        worker would write the tables without it and clear it on the Floor). It waits for Apply now or the close."""
        self.store = {'backgrounds': {'assign': {'default': 'dusk', 'stored': {}}}}
        settings = {'linkBridge': True, LOOKS_KEY: {'3:27': {'name': 'Moved Lead', 'scene': 'dusk', 'blocks': {}}}}
        live = self.live(settings)
        traced = []
        live.trace = traced.append
        with mock.patch.object(floor_send, 'preset_numbers', return_value={}):
            self.assertFalse(live.change())
            self.assertFalse(live.change())
        self.assertEqual(self.asks(), [])
        self.assertEqual([t['event'] for t in traced], ['held'], 'traced once')
        self.assertEqual(traced[0]['setlists'], [3])
        with mock.patch.object(floor_send, 'preset_numbers', return_value=unmoved({'3:27': 'Moved Lead'})):
            self.assertTrue(live.change())
        self.assertEqual(len(self.asks()), 1, 'with a reading it goes')

    def test_older_floor_tools_get_one_look(self):
        self.store = {'backgrounds': {'assign': {'default': 'dusk', 'stored': {}}}}
        live = self.live(dict({'linkBridge': True}, **draft({'name': 'Clean', 'scene': 'dusk', 'blocks': {}})), contract=5)
        self.assertTrue(live.change())
        ask = self.asks()[-1]
        self.assertEqual((ask['look'], 'saved' in ask), (self.hash_of(self.store), False))


class CloseTests(unittest.TestCase):
    """A draft the live look put on the Floor's screen: the close's look puts the saved one back, nothing to save."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.library = FakeLibrary(self.folder)
        (self.folder / floor_send.SENT_FILE).write_text(json.dumps({'scenes': ['studio']}), encoding='utf-8')
        store = {'backgrounds': {'assign': {'default': 'dusk', 'stored': {}}}}
        for name, value in (('readiness', (True, [])), ('store_contents', store), ('first_look', False),
                            ('floor_state', {'pending': False}), ('run_tool', {'event': 'look', 'ram': 'live'})):
            patch = mock.patch.object(floor_send, name, return_value=value)
            started = patch.start()
            if name == 'run_tool':
                self.tool = started
            self.addCleanup(patch.stop)

    def test_nothing_to_do_without_a_draft_on_the_floor(self):
        self.assertIsNone(floor_send.apply_look(self.library, FakeMemory(), {}))
        self.tool.assert_not_called()

    def test_a_draft_on_the_floor_is_put_back(self):
        floor_send.note_draft(self.folder, 'abc-def')
        event = floor_send.apply_look(self.library, FakeMemory(), {})
        self.assertEqual(event['event'], 'look')
        self.tool.assert_called_once()
        self.assertFalse(floor_send.draft_on_floor(self.folder))

    def test_a_look_whose_number_is_not_known_is_held(self):
        """Review of f1bb8af, item 2: the start or the close with no reading at all (the Floor's list not read): the
        Floor's preset tables stay as they are, the tool is not run."""
        settings = {LOOKS_KEY: {'3:27': {'name': 'Moved Lead', 'scene': 'dusk', 'blocks': {}}}}
        with mock.patch.object(floor_send, 'floor_state', return_value={'pending': True}), \
                mock.patch.object(floor_send, 'fresh_numbers', return_value={}):
            event = floor_send.apply_look(self.library, FakeMemory(), settings)
        self.assertEqual((event['event'], event['why']), ('error', 'numbers-unknown'))
        self.tool.assert_not_called()
        with mock.patch.object(floor_send, 'floor_state', return_value={'pending': True}), \
                mock.patch.object(floor_send, 'fresh_numbers', return_value=unmoved({'3:27': 'Moved Lead'})):
            self.assertEqual(floor_send.apply_look(self.library, FakeMemory(), settings)['event'], 'look')
        self.tool.assert_called_once()


class DraftPacksStateTests(unittest.TestCase):
    setUp = packs_tests.PacksStateTests.setUp
    state = packs_tests.PacksStateTests.state
    read = packs_tests.PacksStateTests.read
    floor_has = packs_tests.PacksStateTests.floor_has
    sent = packs_tests.PacksStateTests.sent

    def in_step(self, settings):
        self.sent(settings)
        self.floor_has(settings)
        floor_send.mark_applied(self.store, self.folder)            # (the saved look is the Floor's)
        return self.state(settings)

    def test_the_chip_says_a_draft_waits_instead_of_up_to_date(self):
        open_draft = draft({'name': 'Clean', 'scene': 'dusk', 'blocks': {}})
        self.assertEqual(self.in_step({})['chip']['key'], 'in-step')
        with mock.patch.object(floor_send, 'tools_contract', return_value=floor_send.DRAFTS_CONTRACT):
            self.assertEqual(self.in_step({})['chip']['key'], 'in-step')
            state = self.in_step(open_draft)
            self.assertEqual((state['drafts'], state['draft']), (True, True))
            self.assertEqual(state['chip'], {'key': 'draft', 'tone': 'ok', 'shown': False})
            # (the live look put it on the Floor's screen)
            live = {'phase': 'ready', 'ram': 'live', 'draft': True, 'saving': False, 'missing': [], 'scenes': []}
            shown = floor_send.packs_state(self.library, FakeMemory(), open_draft, None, 1000, live=live)
            self.assertEqual(shown['chip'], {'key': 'draft', 'tone': 'ok', 'shown': True})
            # (its block looks wait for Focus View's block table: not all on the Floor's screen, whatever the header's)
            for ram in ('live', 'next-open'):
                waits = floor_send.packs_state(self.library, FakeMemory(), open_draft, None, 1000,
                                               live=dict(live, ram=ram, blocks='next-open'))
                self.assertEqual(waits['chip'], {'key': 'draft', 'tone': 'ok', 'shown': False, 'opens': True})
            there = floor_send.packs_state(self.library, FakeMemory(), open_draft, None, 1000, live=dict(live, blocks='live'))
            self.assertEqual(there['chip'], {'key': 'draft', 'tone': 'ok', 'shown': True})
        # older Floor tools: stage 1, no draft
        state = self.in_step(open_draft)
        self.assertEqual((state['drafts'], state['draft'], state['chip']['key']), (False, False, 'in-step'))


class WordsTests(unittest.TestCase):
    def source(self):
        return packs_tests.PacksTests.DOC + (ROOT / 'floor_packs.js').read_text(encoding='utf-8') + packs_tests.PacksTests.HELP

    def test_each_tab_with_and_without_a_draft(self):
        cases = [['preset', {'drafts': True, 'draft': True, 'live': True}], ['preset', {'drafts': True, 'draft': False, 'live': True}],
                 ['preset', {'drafts': True, 'draft': True, 'live': False}], ['preset', {'drafts': True, 'draft': False}],
                 ['block', {'drafts': True, 'draft': True}], ['block', {'drafts': True}],
                 ['preset', {'live': True}], ['block', {'live': True}], ['defaults', {'drafts': True, 'draft': True, 'live': True}],
                 ['defaults', {'drafts': True, 'draft': True}]]
        notes = run_js_source(self.source(), f'{json.dumps(cases)}.map(([t, s]) => P.tabNote(t, s))')
        self.assertEqual(notes, ['On your Floor now. Save the preset to keep it.', 'Saved with the preset.',
                                 'Save the preset to keep it. On your Floor when HX Edit closes.', 'Saved with the preset.',
                                 # (a block's own look, no block table: test_block_looks has the Floor's)
                                 'Shown here only: your Floor’s firmware can’t show a look for one block. Save the preset to keep it.',
                                 'Shown here only: your Floor’s firmware can’t show a look for one block. Saved with the preset.',
                                 # (older Floor tools: stage 1's words)
                                 'On your Floor at once. It stays there even if you don’t save the preset.',
                                 'Shown here only: your Floor’s firmware can’t show a look for one block.',
                                 'On your Floor at once.', 'On your Floor when HX Edit closes.'])

    def test_the_draft_chip(self):
        chips = [{'shown': True}, {'shown': False}, {'shown': False, 'opens': True}]
        words = run_js_source(self.source(), f"{json.dumps(chips)}.map(c => P.chipView({{chip: Object.assign({{key: 'draft', tone: 'ok'}}, c)}}))")
        self.assertEqual([(w['lead'], w['rest'], w['tone']) for w in words],
                         [('On your Floor', ' · save the preset to keep it', 'ok'),
                          ('Only in HX Edit', ' · save the preset to keep it', 'ok'),
                          # (its block looks wait for Focus View's block table: never "On your Floor" meanwhile)
                          ('Shows on your Floor when Focus View opens', ' · save the preset to keep it', 'ok')])
        # the saving chip with block looks waiting (floor_live.chip gives it ram "next-open")
        live = run_js_source(self.source(), "P.chipView({chip: {key: 'live', tone: 'ok', saving: true, ram: 'next-open'}})")
        self.assertEqual((live['lead'], live['rest']), ('Saving on your Floor', ' · it shows when Focus View opens'))


class WiringTests(unittest.TestCase):
    """The launcher and the version slots' detector (source text: they need HX Edit to run)."""

    def setUp(self):
        self.launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8').replace('\r\n', '\n')
        self.nam_view = (ROOT / 'nam_view.js').read_text(encoding='utf-8').replace('\r\n', '\n')

    def test_the_detector_says_save_and_discard(self):
        usage = self.nam_view[self.nam_view.index('  function recordPresetUsage() {'):self.nam_view.index('  let lookRound = null;')]
        # the look round follows every header read, before (and apart from) the slots being readable
        self.assertLess(usage.index('    noteLookRound(key);'), usage.index('    if (slots !== null) { noteRound(key, slots);'))
        note = self.nam_view[self.nam_view.index('  function noteRound(key, slots) {'):self.nam_view.index('  function roundSaveRead(')]
        self.assertNotIn('presetRound', note)
        save = self.nam_view[self.nam_view.index('  function roundSaveRead('):self.nam_view.index('  function runRoundWork(')]
        self.assertIn("    lookSaved(key, String(header.name || ''));", save)
        self.assertIn("lookSaved(header ? header.setlist + ':' + header.preset : null, header ? String(header.name || '') : '');", save)
        self.assertLess(save.index("    lookSaved(key, "), save.index('if (!ended || ended.key !== key)'))

    def test_the_launcher_keeps_or_drops_the_draft(self):
        body = self.launcher[self.launcher.index('            look_loaded = [None]'):self.launcher.index('            told_next = [False]')]
        for piece in ("changed, look_loaded[0] = focus_view.draft_round(settings, payload, look_loaded[0])",
                      "nam_catalog.save_setting(key, kept)", 'floor_refresh()', 'floor_live_change()'):
            self.assertIn(piece, body)
        self.assertIn("if navigation and payload.get('type') == 'presetRound':", self.launcher)
        main = self.launcher[self.launcher.index('def main():'):]
        self.assertLess(main.index("drop_look_draft('start')"), main.index('floor_work = floor_start_work()'))
        self.assertLess(main.index("drop_look_draft('close')"), main.index('close_floor_jobs()'))


def look_round_js(steps):
    """nam_view.js's look round (noteLookRound / lookSaved) run in Node with HX Edit's side stubbed: steps are
    ["load", key] (a header read: recordPresetUsage, whether or not the slots can be read), ["saved"] (HX Edit's
    EditBuffer_PresetSavedToDevice: the save read pending), ["save", key] (its read). -> the presetRound messages."""
    source = (ROOT / 'nam_view.js').read_text(encoding='utf-8').replace('\r\n', '\n')
    piece = source[source.index('  let lookRound = null;'):source.index('  // --- Version slots at save time')]
    return run_js_source(f"""
let clock = 1000, roundSavedAt = 0, roundSaveTimer = null; const sent = [];
Date.now = () => (clock += 10);
const send = message => sent.push(message);
{piece}
for (const [what, key] of {json.dumps(steps)}) {{
  if (what === 'load') noteLookRound(key);
  else if (what === 'saved') {{ roundSavedAt = Date.now(); roundSaveTimer = 1; }}
  else {{ roundSaveTimer = null; lookSaved(key, 'Name'); }}
}}""", 'sent')


class LookRoundTests(unittest.TestCase):
    """The review of e9fbb4e: a preset whose IR slots can't be read never reached the version slots' round, so leaving
    it was not a discard, and a later save of another preset said it came "from" the draft's preset: taken for Save As,
    the draft was saved under the wrong preset. The look round now follows the header alone, and the launcher keeps a
    draft only for a save of the preset it knows is loaded."""

    LOOK = {'name': 'Clean', 'scene': 'dusk', 'blocks': {}}

    def settings(self):
        return dict({LOOKS_KEY: {'0:5': SAVED}}, **draft(self.LOOK))

    def run_rounds(self, messages, loaded=None, settings=None):
        """The launcher's preset_round over messages -> (the settings after, the preset it knows is loaded)."""
        settings = dict(settings or self.settings())
        for message in messages:
            changed, loaded = focus_view.draft_round(settings, message, loaded)
            settings.update(changed or {})
        return settings, loaded

    def test_the_round_follows_the_header_alone(self):
        self.assertEqual(look_round_js([['load', '0:5'], ['load', '0:5'], ['load', '0:6']]),
                         [{'type': 'presetRound', 'kind': 'loaded', 'key': '0:5'},
                          {'type': 'presetRound', 'kind': 'discard', 'from': '0:5', 'to': '0:6'}])

    def test_unreadable_slots_then_another_preset_drops_the_draft(self):
        sent = look_round_js([['load', '0:5'], ['load', '0:6']])     # (0:5's slots unreadable: no version round at all)
        settings, loaded = self.run_rounds(sent)
        self.assertIsNone(settings[DRAFT_KEY])
        self.assertEqual(settings[LOOKS_KEY], {'0:5': SAVED})
        self.assertEqual(loaded, '0:6')

    def test_unreadable_slots_then_a_save_of_another_preset_saves_the_draft_nowhere(self):
        sent = look_round_js([['load', '0:5'], ['load', '0:6'], ['saved'], ['save', '0:6']])
        self.assertEqual(sent[-1], {'type': 'presetRound', 'kind': 'save', 'key': '0:6', 'name': 'Name', 'from': '0:6'})
        settings, _ = self.run_rounds(sent)
        self.assertIsNone(settings[DRAFT_KEY])
        self.assertEqual(settings[LOOKS_KEY], {'0:5': SAVED})
        # and with the discard lost, a stale "from" (the old detector's) still saves nothing: the launcher knows 0:6 is
        # the preset loaded
        stale = [sent[0], {'type': 'presetRound', 'kind': 'loaded', 'key': '0:6'},
                 {'type': 'presetRound', 'kind': 'save', 'key': '0:6', 'name': 'Other', 'from': '0:5'}]
        self.assertEqual(focus_view.draft_round(self.settings(), stale[2], '0:6'), ({DRAFT_KEY: None}, '0:6'))
        settings, _ = self.run_rounds(stale)                           # (the "loaded" of 0:6 alone drops it)
        self.assertEqual(settings[LOOKS_KEY], {'0:5': SAVED})
        self.assertIsNone(settings[DRAFT_KEY])

    def test_save_and_save_as_keep_the_draft(self):
        settings, loaded = self.run_rounds(look_round_js([['load', '0:5'], ['saved'], ['save', '0:5']]))
        self.assertEqual(settings[LOOKS_KEY], {'0:5': dict(self.LOOK, name='Name')})
        self.assertIsNone(settings[DRAFT_KEY])
        # Save As: the header shows the new place before the save is read; the round waits for the save's read
        sent = look_round_js([['load', '0:5'], ['saved'], ['load', '1:7'], ['save', '1:7'], ['load', '1:7']])
        self.assertEqual(sent[1:], [{'type': 'presetRound', 'kind': 'save', 'key': '1:7', 'name': 'Name', 'from': '0:5'}])
        settings, loaded = self.run_rounds(sent)
        self.assertEqual(settings[LOOKS_KEY], {'0:5': SAVED, '1:7': dict(self.LOOK, name='Name')})
        self.assertEqual(loaded, '1:7')

    def test_a_save_whose_place_was_not_read(self):
        settings, _ = self.run_rounds([{'type': 'presetRound', 'kind': 'save', 'key': None, 'from': '0:5'}], loaded='0:5')
        self.assertEqual(settings[LOOKS_KEY]['0:5']['scene'], 'dusk')
        settings, _ = self.run_rounds([{'type': 'presetRound', 'kind': 'save', 'key': None, 'from': '0:5'}], loaded=None)
        self.assertEqual(settings[LOOKS_KEY], {'0:5': SAVED})          # (the loaded preset not known: dropped)

    def test_saved_then_left_is_no_discard(self):
        sent = look_round_js([['load', '0:5'], ['saved'], ['save', '0:5'], ['load', '0:6']])
        self.assertEqual(sent[-1], {'type': 'presetRound', 'kind': 'discard', 'from': '0:5', 'to': '0:6'})
        self.assertEqual(look_round_js([['load', '0:5'], ['saved'], ['load', '0:6']])[1:], [])

    def test_no_draft_nothing_to_save(self):
        self.assertEqual(focus_view.draft_round({LOOKS_KEY: {}}, {'kind': 'loaded', 'key': '0:6'}, None), (None, '0:6'))
        self.assertEqual(focus_view.draft_round(self.settings(), {'kind': 'loaded', 'key': '0:5'}, None), (None, '0:5'))
        self.assertEqual(focus_view.draft_round(self.settings(), {'kind': 'other'}, '0:5'), (None, '0:5'))


class LookMarkTests(unittest.TestCase):
    """Look sync stage 2 (settings.json "lookMarksPreset", on unless false): a look change alone leaves the preset unchanged in
    HX Edit, so a look draft marks it changed with one empty undo step (nothing written), and a draft gone on the same
    preset takes that step back by HX Edit's undo clear, only while the step is HX Edit's whole history (an Undo of it
    would send the whole preset to the Floor)."""

    STATE = {'preset': {'setlist': 0, 'number': 5, 'name': 'Clean'}, 'snapshot': 1, 'snapshots': ['A', 'B', 'C']}
    ON = {'lookMarksPreset': True}

    def look(self, scene, key='0:5', on=True):
        settings = dict({LOOKS_KEY: {'0:5': SAVED}}, **(self.ON if on is True else {} if on is None else {'lookMarksPreset': on}))
        return dict(settings, **draft(dict(SAVED, scene=scene), key)) if scene else settings

    def test_on_by_default_false_turns_it_off(self):
        # (on since the live try of 82b5c0a, 2026-12-11: the key left out marks too)
        self.assertEqual(focus_view.look_mark_step(self.look(None, on=None), self.look('dusk', on=None), self.STATE),
                         {'action': 'markLook', 'key': '0:5'})
        self.assertEqual(focus_view.look_mark_step(self.look('dusk', on=None), self.look(None, on=None), self.STATE),
                         {'action': 'unmarkLook', 'key': '0:5'})
        self.assertIsNone(focus_view.look_mark_step(self.look(None, on=False), self.look('dusk', on=False), self.STATE))
        self.assertIsNone(focus_view.look_mark_step(self.look('dusk', on=False), self.look(None, on=False), self.STATE))
        self.assertTrue(focus_view.look_marks_on({}))
        self.assertTrue(focus_view.look_marks_on({'lookMarksPreset': True}))
        self.assertFalse(focus_view.look_marks_on({'lookMarksPreset': False}))
        self.assertFalse(focus_view.look_marks_on(None))

    def test_a_draft_made_marks_the_loaded_preset(self):
        self.assertEqual(focus_view.look_mark_step(self.look(None), self.look('dusk'), self.STATE),
                         {'action': 'markLook', 'key': '0:5'})
        # (another change of the same draft: marked once)
        self.assertIsNone(focus_view.look_mark_step(self.look('dusk'), self.look('aurora'), self.STATE))
        # (the pane shows another preset, or none: no mark)
        other = dict(self.STATE, preset={'setlist': 0, 'number': 6})
        self.assertIsNone(focus_view.look_mark_step(self.look(None), self.look('dusk'), other))
        self.assertIsNone(focus_view.look_mark_step(self.look(None), self.look('dusk'), {}))

    def test_the_draft_gone_unmarks(self):
        self.assertEqual(focus_view.look_mark_step(self.look('dusk'), self.look(None), self.STATE),
                         {'action': 'unmarkLook', 'key': '0:5'})

    def test_a_default_change_neither_marks_nor_unmarks(self):
        before = self.look('dusk')
        after = dict(before, floorLook={'assign': {'default': 'aurora'}})
        self.assertIsNone(focus_view.look_mark_step(before, after, self.STATE))

    def test_unmark_only_right_after_the_mark(self):
        source = (ROOT / 'focus_view.js').read_text(encoding='utf-8').replace('\r\n', '\n')
        piece = source[source.index('function focusLookUnmark('):source.index('// FOCUS_LOOK_LATE_MS')]
        cases = [[{'key': '0:5', 'at': 7}, '0:5', 7], [{'key': '0:5', 'at': 7}, '0:5', 8], [{'key': '0:5', 'at': 7}, '0:6', 7],
                 [None, '0:5', 7], [{'key': '0:5', 'at': 7}, '0:5', None]]
        self.assertEqual(run_js_source(piece, f'{json.dumps(cases)}.map(c => focusLookUnmark(...c))'),
                         [True, False, False, False, False])

    def test_unmark_clears_only_a_mark_that_is_the_whole_history(self):
        source = (ROOT / 'focus_view.js').read_text(encoding='utf-8').replace('\r\n', '\n')
        piece = source[source.index('function focusLookUnmark('):source.index('// FOCUS_LOOK_LATE_MS')]
        mark = {'key': '0:5', 'at': 7, 'from': 6, 'alone': True}
        cases = [[mark, '0:5', 7, {'undo': True, 'redo': False}],
                 [dict(mark, alone=False), '0:5', 7, {'undo': True, 'redo': False}],   # (steps before it: kept)
                 [dict(mark, alone=None), '0:5', 7, {'undo': True, 'redo': False}],    # (not known: kept)
                 [mark, '0:5', 7, {'undo': True, 'redo': True}],                       # (a step after it was undone)
                 [mark, '0:5', 7, {'undo': False, 'redo': False}],                     # (nothing to undo: not ours)
                 [mark, '0:5', 7, {'undo': None, 'redo': None}],                       # (unread)
                 [mark, '0:5', 8, {'undo': True, 'redo': False}],                      # (a step after it)
                 [mark, '0:6', 7, {'undo': True, 'redo': False}]]
        self.assertEqual(run_js_source(piece, f'{json.dumps(cases)}.map(c => focusLookClear(...c))'),
                         [True, False, False, False, False, False, False, False])

    def test_wiring(self):
        binding = (ROOT / 'target_binding.js').read_text(encoding='utf-8').replace('\r\n', '\n')
        mark = binding[binding.index('  function markChanged(editor) {'):binding.index('  function clearUndo(editor) {')]
        # (one empty undo step: HX Edit's own open with the top bit, then its close; nothing written between)
        self.assertLess(mark.index('open(editor, 0x80000000);'), mark.index('close(editor, 0);'))
        code = '\n'.join(line for line in mark.splitlines() if not line.strip().startswith('//'))
        self.assertNotRegex(code, r'write|setValue|rename')
        self.assertIn('markChanged,', binding[binding.rindex('  return { capture'):])
        self.assertNotIn('markSnapshotName', binding)
        # (the un-mark: HX Edit's undo clear on its undo buffer, checked first; never its Undo, which sends the preset)
        clear = binding[binding.index('  function clearUndo(editor) {'):binding.index('  // HX Edit\'s IR blocks')]
        self.assertIn("buffer.readPointer().equals(base.add(0x8fa0a4))", clear)
        self.assertIn("base.add(0x291b20)", clear)
        self.assertIn('clearUndo,', binding[binding.rindex('  return { capture'):])
        view_mark = (ROOT / 'focus_view.js').read_text(encoding='utf-8').replace('\r\n', '\n')
        command = view_mark[view_mark.index('  function lookMarkCommand(command) {'):view_mark.index('  const RENAME_PRESET_MS')]
        self.assertIn('targetBinding.clearUndo(editor);', command)
        self.assertNotIn('targetBinding.undo(', command)
        self.assertIn('focusLookClear(mark, command.key, at, can)', command)
        view = (ROOT / 'focus_view.js').read_text(encoding='utf-8').replace('\r\n', '\n')
        self.assertIn("} else if (command.action === 'markLook' || command.action === 'unmarkLook') {", view)
        self.assertIn("} else if (on && ['markLook', 'unmarkLook'].includes(value.action)", view)
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8').replace('\r\n', '\n')
        self.assertEqual(launcher.count('mark_look(focus, before)') + launcher.count('mark_look(workbench, before)'), 2)
        self.assertIn('focus_view.look_mark_step(before, nam_catalog.load_settings(), view.state)', launcher)



class LookFollowTests(unittest.TestCase):
    """HX Edit's Undo and Redo drive the look ("lookMarksPreset"): the mark undone parks the draft (the saved look shown
    again), redone brings it back; a new edit, a new draft, a save, a discard, another preset, the close and the start
    drop it. No mark is made or taken back on the way."""

    PARKED = focus_view.PARKED_KEY
    LOOK = dict(SAVED, scene='dusk')

    def settings(self, **more):
        return dict({'lookMarksPreset': True, LOOKS_KEY: {'0:5': SAVED}}, **more)

    def drafted(self):
        return self.settings(**draft(self.LOOK))

    def parked(self, key='0:5', look=None):
        return self.settings(**{self.PARKED: {'key': key, 'look': look or self.LOOK}})

    def test_undo_parks_and_redo_restores(self):
        settings = self.drafted()
        keys = focus_view.look_follow(settings, 'park', '0:5')
        self.assertEqual(keys, {DRAFT_KEY: None, self.PARKED: {'key': '0:5', 'look': self.LOOK}})
        settings.update(keys)
        self.assertEqual(focus_view.shown_looks(settings)['0:5']['scene'], 'studio')     # (the saved look shown)
        self.assertIsNone(focus_view.look_draft(settings))                                # (not a draft)
        self.assertEqual(focus_view.look_draft(settings, self.PARKED), ('0:5', self.LOOK))
        keys = focus_view.look_follow(settings, 'restore', '0:5')
        self.assertEqual(keys, {DRAFT_KEY: {'key': '0:5', 'look': self.LOOK}, self.PARKED: None})
        settings.update(keys)
        self.assertEqual(focus_view.shown_looks(settings)['0:5']['scene'], 'dusk')

    def test_a_look_taken_off_parks_too(self):
        settings = self.settings(**draft(None))
        keys = focus_view.look_follow(settings, 'park', '0:5')
        self.assertEqual(keys, {DRAFT_KEY: None, self.PARKED: {'key': '0:5', 'look': None}})
        settings.update(keys)
        self.assertEqual(focus_view.look_draft(settings, self.PARKED), ('0:5', None))
        self.assertEqual(focus_view.look_follow(settings, 'restore', '0:5')[DRAFT_KEY], {'key': '0:5', 'look': None})

    def test_what_does_not_fit_does_nothing(self):
        self.assertEqual(focus_view.look_follow(dict(self.drafted(), lookMarksPreset=False), 'park', '0:5'), {})
        unset = {k: v for k, v in self.drafted().items() if k != 'lookMarksPreset'}             # (on by default)
        self.assertEqual(focus_view.look_follow(unset, 'park', '0:5')[self.PARKED], {'key': '0:5', 'look': self.LOOK})
        self.assertEqual(focus_view.look_follow(self.drafted(), 'park', '0:6'), {})          # (another preset's)
        self.assertEqual(focus_view.look_follow(self.drafted(), 'park', 'x'), {})
        self.assertEqual(focus_view.look_follow(self.settings(), 'park', '0:5'), {})          # (no draft)
        self.assertEqual(focus_view.look_follow(self.drafted(), 'restore', '0:5'), {})        # (nothing parked)
        both = dict(self.parked(), **draft(self.LOOK))
        self.assertEqual(focus_view.look_follow(both, 'restore', '0:5'), {})                  # (a draft made since)
        self.assertEqual(focus_view.look_follow(self.parked(), 'restore', '0:6'), {})
        self.assertEqual(focus_view.look_follow(self.parked(), 'other', '0:5'), {})

    def test_drop(self):
        self.assertEqual(focus_view.look_follow(self.parked(), 'drop', '0:5'), {self.PARKED: None})
        self.assertEqual(focus_view.look_follow(self.settings(), 'drop', '0:5'), {})

    def test_a_new_draft_drops_the_parked_one(self):
        keys = focus_view.draft_change(self.parked(), change(scene='aurora'), PRESET, SCENES, {}, MODELS)
        self.assertEqual(keys[DRAFT_KEY]['look']['scene'], 'aurora')
        self.assertIsNone(keys[self.PARKED])
        # (a change that leaves no draft keeps it: HX Edit can still redo the mark)
        keys = focus_view.draft_change(self.parked(), change(scene='studio'), PRESET, SCENES, {}, MODELS)
        self.assertNotIn(self.PARKED, keys)

    def test_the_rounds_drop_it(self):
        parked = self.parked()
        self.assertEqual(focus_view.draft_round(parked, {'kind': 'save', 'key': '0:5', 'from': '0:5'}, '0:5'),
                         ({self.PARKED: None}, '0:5'))
        self.assertEqual(focus_view.draft_round(parked, {'kind': 'discard', 'from': '0:5', 'to': '0:6'}, '0:5'),
                         ({self.PARKED: None}, '0:6'))
        self.assertEqual(focus_view.draft_round(parked, {'kind': 'loaded', 'key': '0:6'}, '0:5'), ({self.PARKED: None}, '0:6'))
        self.assertEqual(focus_view.draft_round(parked, {'kind': 'loaded', 'key': '0:5'}, '0:5'), (None, '0:5'))
        # (with a draft of its own as well: both handled)
        both = dict(parked, **draft(self.LOOK))
        self.assertEqual(focus_view.draft_round(both, {'kind': 'discard', 'from': '0:5', 'to': '0:6'}, '0:5'),
                         ({DRAFT_KEY: None, self.PARKED: None}, '0:6'))
        saved, _ = focus_view.draft_round(both, {'kind': 'save', 'key': '0:5', 'from': '0:5'}, '0:5')
        self.assertEqual((saved[LOOKS_KEY]['0:5']['scene'], saved[DRAFT_KEY], saved[self.PARKED]), ('dusk', None, None))

    def test_follow_from_undo_and_redo(self):
        source = (ROOT / 'focus_view.js').read_text(encoding='utf-8').replace('\r\n', '\n')
        piece = source[source.index('function focusLookUnmark('):source.index('// FOCUS_LOOK_LATE_MS')]
        mark = {'key': '0:5', 'at': 7, 'from': 6, 'parked': False}
        parked = dict(mark, parked=True)
        cases = [[mark, 'undo', 7, 6], [mark, 'undo', 7, 7],      # (the mark undone: park; an Undo that did nothing)
                 [mark, 'undo', 8, 7], [mark, 'redo', 6, 7],      # (a later step undone; a Redo while not parked)
                 [parked, 'redo', 6, 7], [parked, 'redo', 5, 6],  # (the mark redone: restore; an earlier step redone)
                 [parked, 'undo', 6, 5], [None, 'undo', 7, 6], [mark, 'undo', None, 6],
                 [{'key': '0:5', 'at': 0, 'from': 32, 'parked': False}, 'undo', 0, 32]]   # (the ring come round)
        self.assertEqual(run_js_source(piece, f'{json.dumps(cases)}.map(c => focusLookFollow(...c))'),
                         ['park', None, None, None, 'restore', None, None, None, None, 'park'])
        cases = [[mark, '0:5', True], [mark, '0:5', False], [parked, '0:5', True], [parked, '0:5', False],
                 [parked, '0:5', None], [mark, '0:6', True], [parked, '0:6', True], [parked, None, False], [None, '0:5', False]]
        self.assertEqual(run_js_source(piece, f'{json.dumps(cases)}.map(c => focusLookForget(...c))'),
                         [None, None, None, 'drop', None, 'forget', 'drop', 'drop', None])

    def test_the_position_backstop_follows_only_an_undo_below_the_mark(self):
        source = (ROOT / 'focus_view.js').read_text(encoding='utf-8').replace('\r\n', '\n')
        piece = source[source.index('function focusLookUnmark('):source.index('// FOCUS_LOOK_LATE_MS')]
        # 2026-12-11 00:14: the mark [1, 2] after a clear that left the position at 1; the page's Undo 2 -> 1
        mark = {'key': '3:2', 'at': 2, 'from': 1, 'parked': False}
        cases = [[mark, 2, 1, True],                                   # the mark undone: followed
                 [mark, 3, 1, True],                                   # with a step above it, at once
                 [mark, 2, 2, False], [mark, 2, 3, False],             # nothing moved, a new edit
                 [mark, 1, 0, True],                                   # below it already (seen once)
                 [mark, 2, 1, False],                                  # nothing to redo: a new edit come round the ring
                 [mark, 2, 1, None],                                   # (unread)
                 [dict(mark, parked=True), 2, 1, True],                # already parked (the hook or the page saw it)
                 [mark, None, 1, True], [None, 2, 1, True]]
        self.assertEqual(run_js_source(piece, f'{json.dumps(cases)}.map(c => focusLookCrossed(...c))'),
                         [True, True, False, False, False, False, False, False, False, False])
        # and the decision itself: from the mark's at, as the poll asks it
        self.assertEqual(run_js_source(piece, f"focusLookFollow({json.dumps(mark)}, 'undo', 2, 1)"), 'park')

    def test_an_alone_mark_is_undone_and_redone_without_hx_edits_undo(self):
        source = (ROOT / 'focus_view.js').read_text(encoding='utf-8').replace('\r\n', '\n')
        piece = source[source.index('function focusLookUnmark('):source.index('// FOCUS_LOOK_LATE_MS')]
        # 2026-12-11 12:56: mark [0, 1] alone; the page's Undo, then its Redo
        mark = {'key': '3:2', 'at': 1, 'from': 0, 'alone': True, 'parked': False}
        cleared = dict(mark, parked=True, cleared=True, clearedAt=1)
        clean, other = {'undo': True, 'redo': False}, {'undo': True, 'redo': True}
        cases = [[mark, 'undo', 1, clean],                          # clear
                 [dict(mark, alone=False), 'undo', 1, clean],       # other steps below: HX Edit's own Undo
                 [mark, 'undo', 1, other],                          # something to redo above it: HX Edit's own
                 [mark, 'undo', 2, clean],                          # a step above the mark: HX Edit's own
                 [mark, 'undo', 1, {'undo': None, 'redo': None}],   # unread: HX Edit's own
                 [mark, 'redo', 1, clean],                          # not parked: HX Edit's own
                 [cleared, 'redo', 1, {'undo': False, 'redo': False}],   # remark
                 [cleared, 'redo', 2, {'undo': True, 'redo': False}],    # a new edit since: no
                 [cleared, 'redo', 1, {'undo': False, 'redo': True}],    # (HX Edit has a redo: its own)
                 [dict(mark, parked=True), 'redo', 0, {'undo': False, 'redo': True}],   # parked by HX Edit's Undo
                 [cleared, 'undo', 1, clean], [None, 'undo', 1, clean], [mark, 'undo', None, clean]]
        self.assertEqual(run_js_source(piece, f'{json.dumps(cases)}.map(c => focusLookSilent(...c))'),
                         ['clear', None, None, None, None, None, 'remark', None, None, None, None, None, None])
        # a draft parked by the clear: HX Edit has nothing to redo, so only a new edit (the position moved) or another
        # preset drops it
        cases = [[cleared, '3:2', False, 1], [cleared, '3:2', False, 2], [cleared, '3:3', False, 1], [cleared, '3:2', False, None]]
        self.assertEqual(run_js_source(piece, f'{json.dumps(cases)}.map(c => focusLookForget(...c))'),
                         [None, 'drop', 'drop', None])

    def test_the_silent_path_wiring(self):
        view = (ROOT / 'focus_view.js').read_text(encoding='utf-8').replace('\r\n', '\n')
        silent = view[view.index('  function lookSilent(what, at) {'):view.index('  function followUndo() {')]
        self.assertIn('focusLookSilent(lookMark, what, at, can)', silent)
        self.assertIn('targetBinding.clearUndo(editor);', silent)
        self.assertIn('targetBinding.markChanged(editor);', silent)
        self.assertNotRegex(silent, r'targetBinding\.(undo|redo)\(')            # (never HX Edit's Undo / Redo)
        self.assertIn("lookFollow('park', {what, via: 'page-clear', from: at, to, mark});", silent)
        self.assertIn("lookFollow('restore', {what, via: 'page-remark', from: undo[0], to: undo[1], mark});", silent)
        self.assertIn('lookUnmarked = {key: lookMark.key, from: lookMark.from, to, n: ++lookCount};', silent)
        page = view[view.index("    } else if (command.action === 'redo' || command.action === 'undo') {"):view.index("    } else if (command.action === 'splitType') {")]
        self.assertIn('const silent = !!lookMark && lookSilent(command.action, before);', page)
        self.assertIn("if (lookMark && !silent) followMove(command.action, before, position(), 'page');", page)
        # the hooks (HX Edit's own Ctrl+Z) are not changed: no silent path there
        hooks = view[view.index('  function followUndo() {'):view.index('  function lookMarkCommand(command) {')]
        self.assertNotIn('lookSilent', hooks)
        self.assertIn('state.lookRedo = !!lookMark && lookMark.parked === true && lookMark.cleared === true;', view)
        self.assertIn("why: 'saved'", view)
        self.assertIn('state.redo, state.undoAt);', view)
        bench = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn('workbenchUndoRedo(state.undo, state.lookRedo === true ? true : state.redo, ownSteps, redoTrack)', bench)
        self.assertIn('!!state.lookRedo !== undoBusy.look', bench)

    def test_every_undo_path_is_followed_and_traced(self):
        view = (ROOT / 'focus_view.js').read_text(encoding='utf-8').replace('\r\n', '\n')
        move = view[view.index('  function followMove('):view.index('  function followUndo() {')]
        self.assertIn("event: 'none'", move)                                    # (a decision of nothing is traced too)
        self.assertIn('focusLookFollow(lookMark, what, from, to)', move)
        self.assertIn('lookFollow(event, {what, via, from, to, mark});', move)
        # the page's Undo / Redo: its own position before and after (the hooks never see the script's own calls)
        page = view[view.index("    } else if (command.action === 'redo' || command.action === 'undo') {"):view.index("    } else if (command.action === 'splitType') {")]
        self.assertIn("if (lookMark && !silent) followMove(command.action, before, position(), 'page');", page)
        self.assertLess(page.index('const before = lookMark ? position() : null;'), page.index('} else step();'))
        # the poll's backstop, before the mark is let go, and started at the mark
        self.assertIn("focusLookCrossed(lookMark, lookSeenAt, state.undoAt, state.redo)) followMove('undo', lookMark.at, state.undoAt, 'position');", view)
        self.assertLess(view.index('focusLookCrossed(lookMark, lookSeenAt'), view.index('const gone = focusLookForget(lookMark'))
        self.assertIn('lookSeenAt = lookMark ? lookMark.at : null;', view)
        hooks = view[view.index('  function followUndo() {'):view.index('  function lookMarkCommand(command) {')]
        self.assertIn("via: 'hook-other-editor'", hooks)

    def test_wiring(self):
        view = (ROOT / 'focus_view.js').read_text(encoding='utf-8').replace('\r\n', '\n')
        hooks = view[view.index('  function followUndo() {'):view.index('  function lookMarkCommand(command) {')]
        # (HX Edit's own Undo and Redo, hooked by the platform's adapter: native_win.js onUndoRedo)
        self.assertIn('native.onUndoRedo({', hooks)
        self.assertIn("followMove(what, from, to, 'hook');", hooks)
        adapter = (ROOT / 'native_win.js').read_text(encoding='utf-8').replace('\r\n', '\n')
        adapter = adapter[adapter.index('    onUndoRedo(callbacks) {'):adapter.index('    onKeyMessages(take) {')]
        self.assertIn("[['undo', 0x51aaf0], ['redo', 0x514bb0]]", adapter)
        self.assertIn('this.kept = callbacks.onEnter(what, this.context.ecx);', adapter)
        self.assertNotRegex(hooks, r'targetBinding\.(undo|redo|clearUndo|markChanged)')    # (nothing done to HX Edit)
        mark = view[view.index('  function lookMarkCommand(command) {'):view.index('  const RENAME_PRESET_MS')]
        self.assertIn('followUndo();', mark)                                                # (hooked at the first mark)
        self.assertIn("send({type: 'lookFollow', event, key: lookMark.key});", view)
        self.assertIn('focusLookForget(lookMark, state.preset ?', view)
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8').replace('\r\n', '\n')
        follow = launcher[launcher.index('            def follow_look(payload):'):launcher.index('            def mark_look(view, before):')]
        self.assertIn("focus_view.look_follow(nam_catalog.load_settings(), event, payload.get('key'))", follow)
        self.assertIn('floor_live_change()', follow)
        self.assertNotIn('mark_look', follow.replace('mark_look is not run', ''))
        self.assertNotIn('focusCommand', follow)
        self.assertIn("if navigation and payload.get('type') == 'lookFollow':", launcher)
        close = launcher[launcher.index('def drop_look_draft(why):'):launcher.index('def start_gear(')]
        self.assertIn('nam_catalog.save_setting(focus_view.PARKED_KEY, None)', close)


class WorkbenchLookMarkTests(unittest.TestCase):
    """The Workbench's unsaved dot and its note against the look mark (live try 2026-12-10: 3:2 kept the dot after a
    look-only Save made in HX Edit, and the note brought the dot back at the next start)."""

    @staticmethod
    def js(name, *args):
        from test_focus_view import run_js
        return run_js(['workbench_layout.js'], '%s(%s)' % (name, ', '.join(json.dumps(a) for a in args)))

    def test_a_save_in_hx_edit_moves_the_mark_to_its_position(self):
        mark, seen = {'key': '3:2', 'at': 0}, {'saved': None, 'unmarked': None}
        look = {'mark': {'key': '3:2', 'at': 1, 'from': 0}, 'saved': {'key': '3:2', 'at': 1, 'n': 1}, 'unmarked': None}
        self.assertEqual(self.js('workbenchLookMarks', mark, '3:2', 1, look, seen), {'key': '3:2', 'at': 1})
        # (a real change saved with it is saved too)
        self.assertEqual(self.js('workbenchLookMarks', mark, '3:2', 3, {**look, 'saved': {'key': '3:2', 'at': 3, 'n': 2}}, seen),
                         {'key': '3:2', 'at': 3})
        # counted once: a save already seen moves nothing
        self.assertEqual(self.js('workbenchLookMarks', mark, '3:2', 1, look, {'saved': 1, 'unmarked': None}), mark)
        # another preset's save, no reading, no state
        self.assertEqual(self.js('workbenchLookMarks', mark, '3:3', 1, look, seen), mark)
        self.assertEqual(self.js('workbenchLookMarks', mark, '3:2', None, look, seen), mark)
        self.assertEqual(self.js('workbenchLookMarks', mark, '3:2', 1, None, seen), mark)
        self.assertEqual(self.js('workbenchLookMarks', mark, '3:2', 1, look, None), mark)

    def test_the_clear_un_mark_moves_the_mark_only_when_the_look_was_the_only_change(self):
        seen = {'saved': None, 'unmarked': None}
        look = {'mark': None, 'saved': None, 'unmarked': {'key': '3:2', 'from': 0, 'to': 1, 'n': 1}}
        self.assertEqual(self.js('workbenchLookMarks', {'key': '3:2', 'at': 0}, '3:2', 1, look, seen), {'key': '3:2', 'at': 1})
        # a change below the mark (the page's mark stood lower), a position moved since, another preset, seen before
        self.assertEqual(self.js('workbenchLookMarks', {'key': '3:2', 'at': -1}, '3:2', 1, look, seen)['at'], -1)
        self.assertEqual(self.js('workbenchLookMarks', {'key': '3:2', 'at': 0}, '3:2', 2, look, seen)['at'], 0)
        self.assertEqual(self.js('workbenchLookMarks', {'key': '3:3', 'at': 0}, '3:3', 1, look, seen)['at'], 0)
        self.assertEqual(self.js('workbenchLookMarks', {'key': '3:2', 'at': 0}, '3:2', 1, look, {'saved': None, 'unmarked': 1})['at'], 0)

    def test_only_a_look_only_change_goes_without_a_note(self):
        look = {'mark': {'key': '3:2', 'at': 1, 'from': 0}, 'saved': None, 'unmarked': None}
        only = lambda mark, key, at, l=look: self.js('workbenchLookOnly', mark, key, at, l)
        self.assertTrue(only({'key': '3:2', 'at': 0}, '3:2', 1))
        # a real change after the mark, or before it (the page's mark below the look's from): a note as before
        self.assertFalse(only({'key': '3:2', 'at': 0}, '3:2', 2))
        self.assertFalse(only({'key': '3:2', 'at': -1}, '3:2', 1))           # (a carried note's mark too)
        # the mark undone (parked: the position at its from), another preset, no mark, no state
        self.assertFalse(only({'key': '3:2', 'at': 0}, '3:2', 0))
        self.assertFalse(only({'key': '3:3', 'at': 0}, '3:3', 1))
        self.assertFalse(only({'key': '3:2', 'at': 0}, '3:2', 1, {**look, 'mark': None}))
        self.assertFalse(only({'key': '3:2', 'at': 0}, '3:2', 1, None))
        # and the unsaved dot itself still shows it in the session
        self.assertTrue(self.js('workbenchUnsaved', 1, '3:2', {'key': '3:2', 'at': 0}))

    def test_the_tried_session_ends_without_a_note(self):
        # 2026-12-10 try 2: mark at 21:52:11 (0 -> 1), Save in HX Edit 21:52:18 (position kept at 1)
        mark, seen = {'key': '3:2', 'at': 0}, {'saved': None, 'unmarked': None}
        step = {'key': '3:2', 'at': 1, 'from': 0}
        before = {'mark': step, 'saved': None, 'unmarked': None}
        self.assertTrue(self.js('workbenchUnsaved', 1, '3:2', mark))                     # the dot, while not saved
        self.assertTrue(self.js('workbenchLookOnly', mark, '3:2', 1, before))            # and no note for it
        after = self.js('workbenchLookMarks', mark, '3:2', 1, {**before, 'saved': {'key': '3:2', 'at': 1, 'n': 1}}, seen)
        self.assertFalse(self.js('workbenchUnsaved', 1, '3:2', after))                   # saved: no dot, no note

    def test_wiring(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn('if (lookSeen) savedMark = workbenchLookMarks(savedMark, after, state.undoAt, looks, lookSeen);', page)
        self.assertIn('unsaved() && !workbenchLookOnly(savedMark, presetWord(), state.undoAt, state.lookMarks)', page)
        # (after the preview's rule and before the carried note's check, which may still replace the mark)
        self.assertLess(page.index('savedMark = workbenchPreviewMark('), page.index('savedMark = workbenchLookMarks('))
        self.assertLess(page.index('savedMark = workbenchLookMarks('), page.index('savedMark = workbenchCarriedMark('))
        script = (ROOT / 'focus_view.js').read_text(encoding='utf-8')
        self.assertIn("state.lookMarks = lookMarksUsed ?", script)
        self.assertIn("try { savedAt = toneView.savedAt ? toneView.savedAt() : null; }", script)
        self.assertIn('lookUnmarked = {key: command.key, from: mark.from, to: undoIndex(), n: ++lookCount};', script)
        # only after a look mark ("lookMarksPreset" off: null)
        self.assertEqual(script.count('lookMarksUsed = true;'), 1)
        self.assertLess(script.index('lookMarksUsed = true;'), script.index('followUndo(); }'))
        tone = (ROOT / 'tone_view.js').read_text(encoding='utf-8')
        self.assertIn('savedAt: () => levelSavedAt,', tone)
        self.assertIn("if (event === 'EditBuffer_PresetSavedToDevice') levelSavedAt = Date.now();", tone)


class RedoKeyTests(unittest.TestCase):
    """Ctrl+Y and Ctrl+Shift+Z do what the Redo button does whenever it is lit, a draft parked by Undo too (live
    2026-12-13: Jack Keys 3:2, Ctrl+Z parked the draft through HX Edit's own Undo, then Ctrl+Y did nothing, Ctrl+Shift+Z
    left no line at all, and only the Redo button brought the draft back)."""

    def view(self):
        return (ROOT / 'focus_view.js').read_text(encoding='utf-8').replace('\r\n', '\n')

    def piece(self):
        source = self.view()
        return source[source.index('function focusLookUnmark('):source.index('// FOCUS_LOOK_LATE_MS')]

    def test_which_keys_are_redo(self):
        ctrl, shift = {'ctrl': True, 'shift': False, 'alt': False}, {'ctrl': True, 'shift': True, 'alt': False}
        lit, look, unlit = {'redo': True, 'lookRedo': False}, {'redo': False, 'lookRedo': True}, {'redo': False, 'lookRedo': False}
        y, z = {'event': 0x100, 'key': 0x59, 'lParam': 0x150001}, {'event': 0x100, 'key': 0x5a, 'lParam': 0x2c0001}
        cases = [[y, ctrl, lit], [z, shift, lit],                   # both keys, HX Edit has a redo
                 [y, ctrl, look], [z, shift, look],                 # a draft parked by the clear (HX Edit has none)
                 [y, ctrl, unlit], [z, shift, unlit],               # nothing to redo: left to HX Edit
                 [y, ctrl, {'redo': None, 'lookRedo': False}],      # unread: left to HX Edit
                 [z, ctrl, lit],                                    # Ctrl+Z: HX Edit's own Undo
                 [y, shift, lit],                                   # Ctrl+Shift+Y: not a redo key
                 [y, {'ctrl': False, 'shift': False, 'alt': False}, lit],
                 [z, {'ctrl': True, 'shift': True, 'alt': True}, lit],
                 [dict(y, lParam=0x40150001), ctrl, lit],           # a held key's repeat: one press, one Redo
                 [dict(y, event=0x101), ctrl, lit],                 # its release
                 [dict(y, key=0x41), ctrl, lit], [None, ctrl, lit], [y, None, lit]]
        self.assertEqual(run_js_source(self.piece(), f'{json.dumps(cases)}.map(c => focusRedoKey(...c))'),
                         ['redo', 'redo', 'redo', 'redo', 'unlit', 'unlit', 'unlit', None, None, None, None, None, None, None, None, None])

    def test_the_parked_draft_comes_back_by_the_key(self):
        # The live case: the mark [0, 1] (alone: the draft is the preset's only change); Ctrl+Z through HX Edit's own
        # Undo (the hook) parks it at 0 with HX Edit able to redo; Ctrl+Y is then the page's Redo: not the silent
        # path (the mark was not cleared), HX Edit's own Redo, 0 -> 1, and the draft restored.
        mark = {'key': '3:2', 'at': 1, 'from': 0, 'alone': True, 'parked': False}
        code = f"""(() => {{
          const mark = {json.dumps(mark)}, out = [];
          out.push(focusLookFollow(mark, 'undo', 1, 0));            // Ctrl+Z, via the hook
          mark.parked = true;
          const can = {{redo: true, lookRedo: !!mark && mark.parked === true && mark.cleared === true}};
          out.push(focusRedoKey({{event: 0x100, key: 0x59, lParam: 0x150001}}, {{ctrl: true, shift: false, alt: false}}, can));
          out.push(focusLookSilent(mark, 'redo', 0, {{undo: false, redo: true}}));
          out.push(focusLookFollow(mark, 'redo', 0, 1));            // the page's Redo: HX Edit's own, followed as 'page'
          return out;
        }})()"""
        self.assertEqual(run_js_source(self.piece(), code), ['park', 'redo', None, 'restore'])

    def test_the_key_hook_is_the_pages_redo(self):
        view = self.view()
        hook = view[view.index('  const redoKeyHooks = [];'):view.index('  listen(); commands();\n  return {')]
        # (HX Edit's message loop, hooked by the platform's adapter: native_win.js onKeyMessages)
        self.assertIn('redoKeyHooks.push(...native.onKeyMessages(redoKey));', hook)
        adapter = (ROOT / 'native_win.js').read_text(encoding='utf-8').replace('\r\n', '\n')
        adapter = adapter[adapter.index('    onKeyMessages(take) {'):adapter.index("    // Research only (options.chainProbe)")]
        self.assertIn("for (const [name, at] of [['TranslateAcceleratorW', 2], ['DispatchMessageW', 0]]) {", adapter)
        self.assertIn('if (!on || message.isNull()) return false;', hook)          # Classic: HX Edit's own keys
        self.assertIn('const can = {redo: null, lookRedo: !!lookMark && lookMark.parked === true && lookMark.cleared === true};', hook)
        self.assertIn('can.redo = editor.isNull() ? null : targetBinding.canRedo(editor);', hook)
        self.assertIn('const done = focusRedoKey(seen, keys, can);', hook)
        # (no reading of HX Edit's redo for a key that is not one; a press seen at both hooks decided and traced once)
        self.assertIn('if (!focusRedoKey(seen, keys, null)) return false;', hook)
        self.assertLess(hook.index('if (!focusRedoKey(seen, keys, null)) return false;'), hook.index('targetBinding.canRedo(editor)'))
        self.assertIn("const stamp = down.time + ':' + key + ':' + seen.lParam;", hook)
        self.assertIn('time: message.add(16).readU32()', adapter)
        self.assertIn('if (stamp === redoKeySeen) return false;', hook)
        self.assertLess(hook.index('if (stamp === redoKeySeen) return false;'), hook.index('targetBinding.canRedo(editor)'))
        # (taken from HX Edit without writing its memory: an empty message in its place, and "translated" answered, so
        # HX Edit's loop neither runs its accelerator nor dispatches the key)
        self.assertIn("if (taken) askUndo('redo');", hook)
        self.assertIn('const noMessage = Memory.alloc(64);', adapter)
        self.assertIn('if (this.taken) args[at] = noMessage;', adapter)
        self.assertIn('onLeave(result) { if (this.taken && accelerator) result.replace(ptr(1)); },', adapter)
        self.assertNotIn('write', hook.replace('writes.', ''))
        self.assertNotIn('write', adapter)
        self.assertNotRegex(hook, r'targetBinding\.(undo|redo)\(')             # (the Redo runs as the page's, on a reading)
        self.assertIn('for (const one of redoKeyHooks) one.detach();', view)
        # one way in for the page's buttons and the keys
        ask = view[view.index('  function askUndo(action) {'):view.index('  const redoKeyHooks = [];')]
        self.assertIn('writes.push({action});', ask)
        self.assertIn('undoAsked = {action, at: Date.now(), from: lastUndoAt, call: null};', ask)
        self.assertIn("} else if (on && ['undo', 'redo'].includes(value.action) && writes.length < 32) {\n        askUndo(value.action);", view)
        self.assertIn('focusRedoKey,', view[view.index('module.exports'):])

    def test_the_pages_keys(self):
        # (live 2026-12-13 00:39, copy n = 11: with the focus in a pane after a click on a tile, Ctrl+Z went nowhere, the
        # pane's browser keys being off; Ctrl+Y redid through the pane's own handler)
        events = [{'key': 'z', 'ctrlKey': True}, {'key': 'y', 'ctrlKey': True}, {'key': 'Z', 'ctrlKey': True, 'shiftKey': True},
                  {'key': 'Y', 'ctrlKey': True, 'shiftKey': True}, {'key': 'z', 'ctrlKey': True, 'altKey': True},
                  {'key': 'y'}, {'key': 'z'}, {'key': 'z', 'metaKey': True}, {'key': 'a', 'ctrlKey': True}]
        want = [{'action': 'undo', 'key': 'ctrl+z'}, {'action': 'redo', 'key': 'ctrl+y'}, {'action': 'redo', 'key': 'ctrl+shift+z'},
                None, None, None, None, {'action': 'undo', 'key': 'ctrl+z'}, None]
        for name, line in (('workbench.html', "if (step && visible && !e.target.closest('input, textarea')) { e.preventDefault(); if (!e.repeat && !$(step.action).disabled) askUndo(step.action, step.key); return; }"),
                           ('focus_view.html', "if (step && visible && !e.target.closest('input, textarea')) { e.preventDefault(); if (!e.repeat) ask(step.action, {key: step.key}); return; }")):
            page = (ROOT / name).read_text(encoding='utf-8').replace('\r\n', '\n')
            fn = page[page.index('function undoKey(e) {'):page.index("addEventListener('keydown', e => {", page.index('function undoKey(e) {'))]
            self.assertEqual(run_js_source(fn, f'{json.dumps(events)}.map(undoKey)'), want, name)
            self.assertIn('  const step = undoKey(e);\n  ' + line, page, name)
            self.assertNotIn('redoKey(e)', page, name)
        bench = (ROOT / 'workbench.html').read_text(encoding='utf-8').replace('\r\n', '\n')
        self.assertIn('function askUndo(action, key) {', bench)
        self.assertIn('ask(action, key ? {key} : undefined);', bench)
        self.assertIn("$('undo').onclick = () => askUndo('undo');", bench)          # (the buttons: no key)

    def test_a_pane_key_is_traced(self):
        # the launcher passes the key on (only the three), the script traces it after the same askUndo as the button
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8').replace('\r\n', '\n')
        self.assertIn("if isinstance(value, dict) and value.get('key') in ('ctrl+z', 'ctrl+y', 'ctrl+shift+z'):\n"
                      "                            payload['key'] = value['key']\n"
                      "                        script.post({'type': 'focusCommand', 'payload': payload})", launcher)
        view = self.view()
        branch = view[view.index("      } else if (on && ['undo', 'redo'].includes(value.action) && writes.length < 32) {"):
                      view.index("      } else if (on && value.action === 'splitType'")]
        self.assertIn('askUndo(value.action);', branch)
        self.assertIn("if (['ctrl+z', 'ctrl+y', 'ctrl+shift+z'].includes(value.key) && paneKeyReports > 0) {", branch)
        self.assertIn("send({type: 'toneTrace', reason: 'focus-view', stage: 'pane-key', action: value.action, key: value.key});", branch)
        self.assertIn('let redoKeyReports = 20, paneKeyReports = 20, redoKeySeen = \'\';', view)

if __name__ == '__main__':
    unittest.main()
