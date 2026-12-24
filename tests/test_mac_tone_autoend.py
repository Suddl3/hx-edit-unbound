"""Mac phase 2, slice 2-3: previews that end by themselves, and recovery after a quit or crash mid-preview, as
tone_view.js does them in navigation mode. An Undo or Model change that moves the bound block off 128, another block
selected, a snapshot recall or a preset change ends the preview (watchPreviewLeft, invalidate, autoEnd); on the same block
it is given back as slice 2-2's restore does it (the block keeps the slot it plays now after the player moved it off
128); after a preset change 128 is cleared only while ours and unused (releaseDetachedPreview, with adoptable on an
explicit End / Close). The preview on a block is kept in Floor memory while it plays (rememberPreview) and put back at
the next launch (recoverLeftover). The Mac writes a block's slot only through the Model control shown (no typed binding
before phase 3), so another block selected ends the preview once its block is shown again."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
VIEW = (SRC / 'tone_view.js').read_text(encoding='utf-8').replace("\\'", "'")
NAM_VIEW = (SRC / 'nam_view.js').read_text(encoding='utf-8')


@unittest.skipUnless(NODE, 'node is not installed')
class ThePieces(unittest.TestCase):
    def run_js(self, body):
        piece = TONE[TONE.index('function toneLibraryOpen('):TONE.index('// HX Edit 3.82 arm64.')]
        bridge = TONE[TONE.index('function toneNamFromView(view) {'):TONE.index('function toneLibraryOpen(')]
        script = r'''
const NULL = {isNull: () => true};
let namImportController = NULL, toneImport = null;
const AUDITION_SLOT = 128;
const calls = [];
const view = new Proxy({}, {get: (_, name) => (...args) => { calls.push([name, ...args]); return 'answer'; }});
''' + bridge + piece + '\nconst result = {};\n' + body + '\nconsole.log(JSON.stringify(result));'
        output = subprocess.run([NODE], input=script, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    # --- when a requested end runs ---
    def test_an_end_runs_once_settled_on_the_block_or_detached(self):
        result = self.run_js(r'''
const c = (extra = {}) => Object.assign({by: 'x', settleUntil: 1000, waiting: false, retryAt: 0}, extra);
result.none = toneAutoEndStep({cleanup: null, busy: false, now: 0, same: true, detached: false});
result.busy = toneAutoEndStep({cleanup: c(), busy: true, now: 5000, same: true, detached: false});
result.settling = toneAutoEndStep({cleanup: c(), busy: false, now: 999, same: true, detached: true});
result.same = toneAutoEndStep({cleanup: c(), busy: false, now: 1000, same: true, detached: false});
result.detached = toneAutoEndStep({cleanup: c(), busy: false, now: 1000, same: false, detached: true});
result.away = toneAutoEndStep({cleanup: c(), busy: false, now: 1000, same: false, detached: false});
result.waiting = toneAutoEndStep({cleanup: c({waiting: true, retryAt: 3000}), busy: false, now: 2000, same: false, detached: false});
result.retry = toneAutoEndStep({cleanup: c({waiting: true, retryAt: 3000}), busy: false, now: 3000, same: false, detached: false});
result.back = toneAutoEndStep({cleanup: c({waiting: true, retryAt: 3000}), busy: false, now: 2000, same: true, detached: false});
''')
        self.assertEqual((result['none'], result['busy'], result['settling']), ('none', 'none', 'wait'))
        self.assertEqual((result['same'], result['detached'], result['away']), ('run', 'run', 'run'))
        self.assertEqual((result['waiting'], result['retry'], result['back']), ('wait', 'run', 'run'))

    # --- the same block: 2-2's give-back, or the block keeps what the player put on it ---
    def test_the_player_moving_the_block_off_128_keeps_its_new_capture(self):
        result = self.run_js(r'''
const seen = extra => Object.assign({ours: true, empty: false, same: true, preview: 128, original: 3}, extra);
result.undo = toneGiveBack(seen({slot: 3, left: true}));
result.other = toneGiveBack(seen({slot: 9, left: true}));
result.notLeft = toneGiveBack(seen({slot: 9, left: false}));
result.stillOn = toneGiveBack(seen({slot: 128, left: true}));
result.nothing = toneGiveBack(seen({slot: null, left: true}));
''')
        self.assertEqual(result['undo'], {'kind': 'back'})
        self.assertEqual(result['other'], {'kind': 'kept', 'keep': 9, 'reason': 'kept-new-capture'})
        self.assertEqual(result['notLeft']['kind'], 'stay')
        self.assertIn(result['notLeft']['error'], VIEW)
        self.assertEqual(result['stillOn'], {'kind': 'set'})
        self.assertEqual(result['nothing']['kind'], 'stay')
        self.assertIn("current.slot < 1 || current.slot > 127", VIEW)       # (Windows keeps 1-127 only)

    def test_a_close_away_from_the_block_says_recovery_gives_it_back(self):
        result = self.run_js(r'''
const seen = extra => Object.assign({ours: true, empty: false, same: false, slot: null, preview: 128, original: 3}, extra);
result.end = toneGiveBack(seen({}));
result.close = toneGiveBack(seen({closing: true}));
result.away = TONE_AWAY;
''')
        self.assertIn(result['end']['error'], VIEW)        # (End keeps Windows' sentence)
        self.assertEqual(result['close']['error'], result['away'])
        self.assertEqual(result['away'], 'The preview stays on that block in User IR 128 until you select it again: '
                                         'it then gets its own capture back.')

    # --- detached (a preset change) or away (another block of this preset) ---
    def test_a_detached_128_is_cleared_only_while_ours_and_unused(self):
        result = self.run_js(r'''
const s = extra => toneDetachedStep(Object.assign({ours: true, empty: false, clearing: false, use: 'unused',
  adopting: false, adoptable: false, expired: false, away: false}, extra));
result.clear = s({});
result.gone = s({ours: false, empty: true});
result.taken = s({ours: false, empty: false});
result.cleared = s({clearing: true, ours: false, empty: true});
result.clearWait = s({clearing: true});
result.clearLate = s({clearing: true, expired: true});
result.usedWait = s({use: 'used'});
result.used = s({use: 'used', expired: true});
result.unknown = s({use: 'unknown', expired: true});
result.adopt = s({use: 'used', adoptable: true});
result.adopted = s({use: 'used', adoptable: true, adopting: true});
result.awayUsed = s({use: 'used', away: true});
result.awayUnknown = s({use: 'unknown', away: true, expired: true});
result.awayUnused = s({away: true, expired: true});
''')
        self.assertEqual(result['clear'], {'kind': 'clear'})
        self.assertEqual(result['gone'], {'kind': 'done'})
        self.assertEqual(result['taken']['kind'], 'taken')
        self.assertEqual(result['cleared'], {'kind': 'done'})
        self.assertEqual(result['clearWait'], {'kind': 'wait'})
        self.assertEqual(result['usedWait'], {'kind': 'wait'})
        self.assertEqual((result['used']['kind'], result['used']['reason']), ('retained', 'still-referenced'))
        self.assertEqual((result['unknown']['kind'], result['unknown']['reason']), ('retained', 'clear-refused'))
        self.assertEqual(result['adopt'], {'kind': 'adopt'})
        self.assertEqual(result['adopted'], {'kind': 'wait'})
        self.assertEqual((result['awayUsed'], result['awayUnknown']), ({'kind': 'away'}, {'kind': 'away'}))
        self.assertEqual(result['awayUnused'], {'kind': 'clear'})
        for key in ('taken', 'clearLate', 'used', 'unknown'):
            self.assertIn(result[key]['notice'], VIEW)                     # (Windows' sentences)

    def test_the_detached_sentences_are_windows(self):
        for sentence in ('The selected block rejected restoration. Preview remains in User IR 128.',
                         'User IR 128 could not be cleared after the preset changed. It was kept.',
                         'The preset was saved while this preview was playing, so the saved preset uses User IR 128. '
                         'Nothing was restored or cleared.',
                         'Restoring the previous block and clearing its preview…'):
            self.assertIn(sentence, VIEW)
            self.assertIn(sentence, TONE)

    # --- the record and its recovery ---
    def test_the_record_is_windows_leftover_record(self):
        result = self.run_js(r'''
result.good = toneLeftoverRecord({dsp: 0, block: 'block3', originalSlot: 3, name: 'Tone a1b2c3', extra: 1});
result.bad = [toneLeftoverRecord(null), toneLeftoverRecord({dsp: 2, block: 'block3', originalSlot: 3, name: 'T'}),
  toneLeftoverRecord({dsp: 0, block: 'cab0', originalSlot: 3, name: 'T'}),
  toneLeftoverRecord({dsp: 0, block: 'block3', originalSlot: 128, name: 'T'}),
  toneLeftoverRecord({dsp: 0, block: 'block3', originalSlot: 3, name: ''}),
  toneLeftoverRecord({dsp: 0, block: 'block3', originalSlot: 3, name: 'x'.repeat(65)})];
''')
        self.assertEqual(result['good'], {'dsp': 0, 'block': 'block3', 'originalSlot': 3, 'name': 'Tone a1b2c3'})
        self.assertEqual(result['bad'], [None] * 6)
        windows = VIEW[VIEW.index('  function leftoverRecord(value) {'):VIEW.index('  let leftover = ')]
        mac = TONE[TONE.index('function toneLeftoverRecord(value) {'):TONE.index('// Recovery at the next launch')]
        self.assertIn("/^block\\d{1,2}$/.test(value.block)", windows)
        self.assertIn("/^block\\d{1,2}$/.test(value.block)", mac)

    def test_recovery_restores_only_the_recorded_block_on_128(self):
        result = self.run_js(r'''
const record = {dsp: 0, block: 'block3', originalSlot: 3, name: 'T'};
result.none = toneRecoveryStep(record, null);
result.other = toneRecoveryStep(record, {dsp: 0, block: 'block4', slot: 128});
result.otherDsp = toneRecoveryStep(record, {dsp: 1, block: 'block3', slot: 128});
result.restore = toneRecoveryStep(record, {dsp: 0, block: 'block3', slot: 128});
result.moved = toneRecoveryStep(record, {dsp: 0, block: 'block3', slot: 9});
result.unread = toneRecoveryStep(record, {dsp: 0, block: 'block3', slot: null});
''')
        self.assertEqual((result['none'], result['other'], result['otherDsp']), ('wait', 'wait', 'wait'))
        self.assertEqual((result['restore'], result['moved'], result['unread']), ('restore', 'moved-on', 'wait'))

    # --- what the page is told ---
    def test_the_page_shows_the_end_and_preview_is_off_meanwhile(self):
        result = self.run_js(r'''
const base = {id: 2, version: 4, bound: true, label: 'L', blockSlot: 128, trial: {slot: 128}};
result.ending = toneLibraryTarget(Object.assign({}, base, {cleanup: {waiting: false}}));
result.waiting = toneLibraryTarget(Object.assign({}, base, {cleanup: {waiting: true}}));
result.retained = toneLibraryTarget(Object.assign({}, base, {retained: 'Kept because.'}));
result.ended = toneLibraryTarget({id: 2, version: 4, bound: true, label: 'L', blockSlot: 3, ends: 2, note: 'Note.'});
result.unboundNote = toneLibraryTarget({id: 2, version: 5, bound: false, ends: 2, note: 'Note.'});
''')
        for key in ('ending', 'waiting', 'retained'):
            self.assertFalse(result[key]['bound'], key)
            self.assertTrue(result[key]['preview'], key)
        self.assertEqual(result['ending']['text'], 'Restoring the previous block and clearing its preview…')
        self.assertTrue(result['waiting']['text'].startswith('The preview stays on that block'))
        self.assertEqual(result['retained']['text'], 'Kept because.')
        self.assertEqual((result['ended']['preview'], result['ended']['ends'], result['ended']['text']), (False, 2, 'Note.'))
        self.assertTrue(result['ended']['bound'])
        self.assertEqual(result['unboundNote']['text'], 'Note.')

    def test_the_bridge_forwards_what_recovery_asks(self):
        result = self.run_js(r'''
const nam = toneNamFromView(view);
nam.libraryReady(); nam.releaseLeftoverPreview('Tone a1b2c3');
result.calls = calls;
''')
        self.assertEqual(result['calls'], [['libraryReady'], ['releaseLeftoverPreview', 'Tone a1b2c3']])
        api = NAM_VIEW[NAM_VIEW.index('    abandonPreview() {'):]
        self.assertIn('    releaseLeftoverPreview(name) {', api)
        self.assertIn('    libraryReady, discoverySnapshot,', NAM_VIEW)


class TheWiring(unittest.TestCase):
    def body(self, start, end):
        return TONE[TONE.index(start):TONE.index(end)]

    def test_every_model_selector_counts_the_preset_changes(self):
        hook = self.body("macAttach(at('__ZN27HXModelSelectViewController23handleEdLibNotification",
                         '  // A preview that ends by itself (slice 2-3')
        self.assertLess(hook.index('if (TONE_CONTEXT_EVENT.test(event)) contextVersion++;'),
                        hook.index('if (!args[0].equals(state.controller)) return;'))
        self.assertIn("requestCleanup(state, 'snapshot-changed', TONE_SNAPSHOT_SETTLE)", hook)
        self.assertIn('requestCleanup(state, event, TONE_CONTEXT_SETTLE)', hook)
        self.assertIn("if (event === 'EditBuffer_PresetSavedToDevice') state.deviceSaved = true;", hook)
        # (Windows' contextEvent, the snapshot recall apart)
        def events(text, start):
            at = text.index(start)
            return set(text[text.index('(?:', at) + 3:text.index(')$/', at)].split('|'))
        windows = events(VIEW, 'const contextEvent = ')
        self.assertEqual(events(TONE, 'const TONE_CONTEXT_EVENT = '), windows - {'HelixSnapshotWillChange'})
        self.assertIn('SNAPSHOT_SETTLE_MS = 400, CONTEXT_SETTLE_MS = 1500', VIEW)
        self.assertIn('TONE_SNAPSHOT_SETTLE = 400, TONE_CONTEXT_SETTLE = 1500', TONE)

    def test_the_poll_watches_only_while_no_command_runs(self):
        watch = self.body('  function watchPreview(state) {', '  async function followLayout(')
        # (slice 2-4: nor while the session is held after a connection change or an unconfirmed upload)
        self.assertIn('if (!state.trial || state.busy || state.quarantine) { state.leftSince = 0; return; }', watch)
        self.assertIn('if (!state.cleanup && !state.retained && state.undoAfter !== undefined) {', watch)
        self.assertIn("requestCleanup(state, 'selection-changed')", watch)
        self.assertIn("requestCleanup(state, 'model-left-preview')", watch)
        self.assertIn('now - state.leftSince >= 300', watch)                  # (watchPreviewLeft's 300 ms)
        self.assertIn('state.context === contextVersion', watch)              # (re-attached only in the same preset)
        self.assertIn("seen.position + '|' + seen.block === state.key", watch)
        self.assertIn('toneAutoEndStep(', watch)
        self.assertIn('state.busy = true;', watch)
        self.assertLess(watch.index('state.busy = true;'), watch.index('autoEnd(state,'))

    def test_the_automatic_end_is_internal_and_replies_with_a_trace(self):
        auto = self.body('  async function autoEnd(state, request) {', '  function openLibrary(')
        self.assertIn('if (!away) await hold(state, TONE_EXPORT_BUSY);', auto)
        self.assertLess(auto.index('await hold('), auto.index('await restore(state, request)'))
        self.assertIn("reason: 'automatic-preview-cleanup'", auto)
        self.assertIn('if (!outcome.waiting || !state.waitTraced) {', auto)   # (a waiting block traced once)
        self.assertNotIn("type: 'toneReply'", auto)
        self.assertIn('ends: (state.ends || 0) + 1', auto)
        self.assertIn('bindLibrary(state)', auto)
        listen = self.body('  function listenCommands() {', '  function listenBrowser() {')
        self.assertIn("if (request.action === 'autoEnd') {", listen)
        self.assertNotIn('autoEnd', TONE[TONE.index('const TONE_LIBRARY_ACTIONS'):TONE.index('function toneLibraryCommand')])

    def test_restore_releases_a_detached_preview_without_its_block(self):
        body = self.body('  async function restore(', '  async function keepSaved(')
        self.assertIn("detached: state.context !== contextVersion", body)   # (slice 3-2: toneGiveBackRoute)
        self.assertIn("if (where === 'detached') return releaseDetached(state, request, trial, false);", body)
        self.assertIn("if (where === 'away' && request.action === 'autoEnd') return releaseDetached(state, request, trial, true);", body)
        self.assertLess(body.index('releaseDetached('), body.index('toneGiveBack('))
        self.assertIn("state.cleanup?.by === 'model-left-preview'", body)
        detached = self.body('  async function releaseDetached(', '  // User IR 128 once the block plays')
        self.assertIn('toneDetachedStep(', detached)
        self.assertIn('nam.previewUse(trial)', detached)
        self.assertIn('nam.clearPreview(trial)', detached)
        self.assertIn('seen.slot === trial.slot', detached)                  # (adoptable: the block plays 128)
        self.assertIn('nam.setSlot(state.originalSlot)', detached)
        self.assertIn('explicit ? 6000 : 4000', detached)                     # (Windows' times)
        self.assertIn('explicit ? 6000 : 4000', VIEW)

    def test_each_ended_preview_forgets_its_record(self):
        end = self.body('  function endTrial(state, keepRecord = false) {', '  // A preview playing: its record')
        self.assertIn('if (!keepRecord) forgetPreview();', end)   # (slice 2-4: kept only for recovery, releaseByName's away)
        remember = self.body('  function rememberPreview(state, transfer) {', '  // A preview whose block cannot')
        self.assertIn("send({type: 'tonePreviewState', state: record});", remember)
        self.assertIn('ownPreview(record.name);', remember)
        forget = self.body('  function forgetPreview(reason) {', '  let active = null;')
        self.assertIn("send({type: 'tonePreviewState', state: null});", forget)
        operate = self.body('  async function operate(', '  function listenCommands(')
        self.assertLess(operate.index('await apply(state, transfer, true);'), operate.index('rememberPreview(state, transfer)'))

    def test_the_preview_context_is_taken_when_it_starts(self):
        upload = self.body('  async function upload(', '  async function apply(')
        self.assertIn('state.context = contextVersion;', upload)

    def test_recovery_runs_on_hx_edits_thread_while_a_record_exists(self):
        recover = self.body('  function recoverLeftover() {', '  // (the loop runs only while')
        self.assertIn('if (!leftover || active?.trial || active?.busy || toneImport) return;', recover)
        self.assertIn('if (!nam.libraryReady()) return;', recover)
        self.assertIn('nam.releaseLeftoverPreview(leftover.name)', recover)
        self.assertIn("forgetPreview('preview-gone')", recover)
        self.assertIn('nam.setSlot(leftover.originalSlot)', recover)
        self.assertLess(recover.index('if (!nam.slotName(leftover.originalSlot)) return;'),
                        recover.index("forgetPreview('preview-gone')"))
        self.assertIn('now + 8000', recover)
        self.assertIn('now + 8000', VIEW)
        loop = self.body('  async function watchLeftover() {', '  if (leftover) send(')
        self.assertIn('while (leftover)', loop)
        self.assertIn('await main(() => {', loop)
        self.assertIn('let leftover = toneLeftoverRecord(options.leftoverPreview);', TONE)

    def test_the_traces_carry_no_names(self):
        for start in ("reason: 'leftover-preview'", "reason: 'automatic-preview-cleanup'",
                      "reason: 'navigation-target-invalidated'", "reason: 'preview-left'"):
            at = 0
            while (at := TONE.find(start, at)) >= 0:
                line = TONE[at:TONE.index('});', at)]
                self.assertNotIn('name', line.replace('reason', ''), line)
                at += 1


if __name__ == '__main__':
    unittest.main()
