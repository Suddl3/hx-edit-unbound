"""Mac phase 2, slice 2-2: borrowing User IR 128 and giving it back, as tone_view.js does it in navigation mode with
strictPreview. Before a preview, 128 is used at once when empty or holding a preview of ours by name (ownPreviews, kept
in Floor memory); anything else is asked about once ("Slot 128 is in use. Replace it to preview?") and never replaced
while the preset uses it (floorPreviewPlan, audition). Giving it back sets the block to its own slot as a new edit, then
clears 128 only while it is still ours and the preset does not use it (restoreOwnedPreview, slotGone, slotTaken,
slotKept). Save of an audition uploads to a free slot 1-127 and moves the block there without Undo (keepSaved)."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
# (tone_view.js writes "preview\'s" in single-quoted strings: compared as the page shows it)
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
const attempt = fn => { try { return {value: fn()}; } catch (error) { return {error: error.message, replace: error.replace}; } };
''' + bridge + piece + '\nconst result = {};\n' + body + '\nconsole.log(JSON.stringify(result));'
        output = subprocess.run([NODE], input=script, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    # --- User IR 128 before a preview (difference 3) ---
    def test_an_empty_128_is_used_at_once(self):
        result = self.run_js(r'''
result.empty = attempt(() => toneSlot128Plan({busy: false, empty: true, name: '', own: false, allowed: false, use: 'unused'}));
''')
        self.assertEqual(result['empty'], {'value': 'use'})

    def test_a_preview_of_ours_is_cleared_without_asking(self):
        result = self.run_js(r'''
result.own = attempt(() => toneSlot128Plan({busy: false, empty: false, name: 'Tone a1b2c3', own: true, allowed: false, use: 'unused'}));
result.unknown = attempt(() => toneSlot128Plan({busy: false, empty: false, name: 'Tone a1b2c3', own: true, allowed: false, use: 'unknown'}));
''')
        self.assertEqual(result['own'], {'value': 'clear'})
        self.assertEqual(result['unknown'], {'value': 'clear'})     # (Windows refuses on 'used' only)

    def test_anything_else_is_asked_about_once_in_windows_words(self):
        result = self.run_js(r'''
result.other = attempt(() => toneSlot128Plan({busy: false, empty: false, name: 'SVT Sweet', own: false, allowed: false, use: 'unused'}));
result.nameless = attempt(() => toneSlot128Plan({busy: false, empty: false, name: '', own: false, allowed: false, use: 'unused'}));
result.allowed = attempt(() => toneSlot128Plan({busy: false, empty: false, name: 'SVT Sweet', own: false, allowed: true, use: 'unused'}));
''')
        other = result['other']
        self.assertEqual(other['error'], 'Slot 128 is in use. Replace it to preview? It holds SVT Sweet. '
                                         'HX Edit Unbound has no record of putting it there.')
        self.assertEqual(other['replace'], [[128, 'SVT Sweet']])
        self.assertIn('Slot 128 is in use. Replace it to preview?', VIEW)
        self.assertIn('HX Edit Unbound has no record of putting it there.', VIEW)
        self.assertEqual(result['nameless']['error'], 'Slot 128 is in use. Replace it to preview?')
        self.assertEqual(result['nameless']['replace'], [[128, '']])
        self.assertEqual(result['allowed'], {'value': 'clear'})

    def test_an_unread_ir_list_is_said_and_nothing_is_replaced(self):
        # (Floor run s71: a preview asked during a link drop offered to replace "something" in an empty 128; as
        # floorPreviewPlan's unread128)
        result = self.run_js(r'''
result.unread = attempt(() => toneSlot128Plan({busy: false, unread: true, empty: false, name: '', own: false, allowed: false, use: 'unknown'}));
result.allowed = attempt(() => toneSlot128Plan({busy: false, unread: true, empty: false, name: '', own: false, allowed: true, use: 'unknown'}));
result.own = attempt(() => toneSlot128Plan({busy: false, unread: true, empty: false, name: 'Tone a1b2c3', own: true, allowed: false, use: 'unknown'}));
''')
        said = ("HX Edit is not showing the Floor's IR slots right now, so slot 128 could not be checked. "
                'Nothing was uploaded: try the preview again in a moment.')
        for key in ('unread', 'allowed', 'own'):
            self.assertEqual(result[key], {'error': said})            # (no replace: nothing offered)
        self.assertIn(said, VIEW)

    def test_the_preview_asks_whether_the_list_was_read(self):
        self.assertIn('slotsRead: () => view.slotsRead()', TONE)
        audition = TONE[TONE.index('const empty = nam.slotEmpty(AUDITION_SLOT);'):]
        audition = audition[:audition.index('send({type: \'toneTrace\', reason: \'preview-slot\'')]
        self.assertIn('const unread = !nam.slotsRead();', audition)
        self.assertIn('toneSlot128Plan({busy: nam.importBusy(), unread,', audition)

    def test_128_is_never_replaced_while_the_preset_uses_it(self):
        result = self.run_js(r'''
result.own = attempt(() => toneSlot128Plan({busy: false, empty: false, name: 'Tone a1b2c3', own: true, allowed: false, use: 'used'}));
result.allowed = attempt(() => toneSlot128Plan({busy: false, empty: false, name: 'SVT', own: false, allowed: true, use: 'used'}));
''')
        sentence = ('Slot 128 is used by this preset (a block or snapshot plays it), so it was not replaced. '
                    'Nothing was uploaded.')
        self.assertEqual(result['own']['error'], sentence)
        self.assertEqual(result['allowed']['error'], sentence)
        self.assertIn(sentence, VIEW)

    def test_a_running_import_is_refused_as_the_view_refuses_it(self):
        result = self.run_js(r'''
result.busy = attempt(() => toneSlot128Plan({busy: true, empty: true, name: '', own: false, allowed: false, use: 'unused'}));
''')
        self.assertEqual(result['busy']['error'], 'Wait for the current NAM import to finish.')
        self.assertIn(result['busy']['error'], NAM_VIEW)

    # --- giving 128 back: the block (difference 4) ---
    def test_the_block_on_128_is_set_back_to_its_own_slot(self):
        result = self.run_js(r'''
const seen = over => toneGiveBack(Object.assign({ours: true, empty: false, same: true, slot: 128, preview: 128, original: 3}, over));
result.set = seen({});
result.back = seen({slot: 3});
result.edited = seen({slot: 7});
result.away = seen({same: false, slot: null});
result.origin = seen({original: 128});
''')
        self.assertEqual(result['set']['kind'], 'set')
        self.assertEqual(result['back']['kind'], 'back')
        self.assertEqual(result['edited'], {'kind': 'stay', 'reason': 'block-edited', 'error':
                         'The original block was edited independently. Preview remains in User IR 128 for review.'})
        self.assertIn(result['edited']['error'], VIEW)
        self.assertEqual(result['away']['error'],
                         'Preview remains in User IR 128. Return to the original NAM block and choose End preview.')
        self.assertIn(result['away']['error'], VIEW)
        self.assertEqual(result['origin']['error'],
                         'The preview target or slot ownership changed. End this preview before trying again.')
        self.assertIn(result['origin']['error'], VIEW)

    def test_128_emptied_or_taken_meanwhile_ends_the_preview(self):
        result = self.run_js(r'''
result.gone = toneGiveBack({ours: false, empty: true, same: true, slot: 128, preview: 128, original: 3});
result.taken = toneGiveBack({ours: false, empty: false, same: false, slot: null, preview: 128, original: 3});
''')
        self.assertEqual(result['gone'], {'kind': 'gone', 'reason': 'already-empty'})
        self.assertEqual(result['taken']['kind'], 'taken')
        self.assertEqual(result['taken']['notice'], "Slot 128 holds something else now, so the preview's clean-up left "
                                                    'it and the block as they are.')
        self.assertIn(result['taken']['notice'], VIEW)

    # --- giving 128 back: the slot ---
    def test_128_is_cleared_only_while_ours_and_unused(self):
        result = self.run_js(r'''
const step = over => toneReleaseStep(Object.assign({clearing: false, ours: true, empty: false, use: 'unused', expired: false}, over));
result.clear = step({});
result.wait = step({use: 'unknown'});
result.used = step({use: 'used'});
result.unknown = step({use: 'unknown', expired: true});
result.gone = step({ours: false, empty: true});
result.taken = step({ours: false});
result.clearing = step({clearing: true});
result.cleared = step({clearing: true, ours: false, empty: true});
result.late = step({clearing: true, expired: true});
result.refused = toneSlotKept('clear-refused', TONE_KEPT_WHY.refused);
''')
        self.assertEqual(result['clear'], {'kind': 'clear'})
        self.assertEqual(result['wait'], {'kind': 'wait'})
        self.assertEqual(result['used']['kind'], 'kept')
        self.assertEqual(result['used']['reason'], 'still-referenced')
        self.assertEqual(result['used']['notice'],
                         'The block plays its own capture again. Slot 128 still holds the preview: another block or '
                         'snapshot of this preset uses it. It stays marked as ours, so the next preview replaces it; '
                         'Floor slots can clear it.')
        self.assertEqual(result['unknown']['reason'], 'clear-refused')
        self.assertIn('HX Edit could not say whether this preset uses it.', result['unknown']['notice'])
        self.assertEqual(result['gone'], {'kind': 'done'})
        self.assertEqual(result['taken']['kind'], 'taken')
        self.assertEqual(result['taken']['notice'], 'The block plays its own capture again. Slot 128 holds something '
                                                    'else now, so it was left as it is.')
        self.assertEqual(result['clearing'], {'kind': 'wait'})
        self.assertEqual(result['cleared'], {'kind': 'done'})
        self.assertEqual(result['late']['reason'], 'clear-not-confirmed')
        self.assertIn('the Clear was not confirmed in time.', result['late']['notice'])
        self.assertIn('HX Edit did not take the Clear.', result['refused']['notice'])
        for sentence in ('another block or snapshot of this preset uses it.', 'HX Edit could not say whether this preset uses it.',
                         'HX Edit did not take the Clear.', 'the Clear was not confirmed in time.',
                         'It stays marked as ours, so the next preview replaces it; Floor slots can clear it.',
                         result['taken']['notice']):
            self.assertIn(sentence, VIEW)

    def test_save_says_windows_sentence_when_128_is_kept(self):
        result = self.run_js('result.kept = TONE_SAVE_KEPT;')
        self.assertEqual(result['kept'], 'Capture saved, but preview slot 128 is still referenced or could not be '
                                         'checked. It was not cleared.')
        self.assertIn(result['kept'], VIEW)

    # --- the bridge ---
    def test_the_bridge_forwards_what_the_128_rules_ask(self):
        result = self.run_js(r'''
const nam = toneNamFromView(view);
nam.slotName(128); nam.slotEmpty(128); nam.slotUse(128); nam.previewUse({slot: 128}); nam.clearSlot(128);
nam.noteCapture(11, {name: 'X'});
result.idle = nam.importBusy();
toneImport = {slot: 128};
result.busy = nam.importBusy();
result.calls = calls;
result.members = Object.keys(nam);
''')
        self.assertEqual(result['calls'], [['slotName', 128], ['slotEmpty', 128], ['slotUse', 128],
                                           ['previewUse', {'slot': 128}], ['clearSlot', 128],
                                           ['noteCapture', 11, {'name': 'X'}]])
        self.assertEqual((result['idle'], result['busy']), (False, True))
        self.assertNotIn('auditionSlotEmpty', result['members'])


class TheWiring(unittest.TestCase):
    def body(self, start, end):
        return TONE[TONE.index(start):TONE.index(end)]

    def operate(self, start, end):
        body = self.body('async function operate(', 'function listenCommands(')
        return body[body.index(start):body.index(end, body.index(start))]

    def test_no_preview_path_uses_hx_edits_undo(self):
        self.assertNotIn('undoEditBuffer', TONE)
        self.assertNotIn('undoIssued', TONE)
        self.assertNotIn('Clear User IR', TONE)

    def test_the_give_back_sets_the_block_then_releases_128(self):
        body = self.body('  async function restore(', '  async function keepSaved(')
        self.assertIn('toneGiveBack(', body)
        self.assertIn('nam.setSlot(state.originalSlot)', body)
        self.assertLess(body.index('nam.setSlot(state.originalSlot)'), body.index('release128('))
        self.assertIn('state.index = undoIndex(state.editor);', body)      # (the block back is a new edit)
        release = self.body('  async function release128(', '  async function restore(')
        self.assertIn('toneReleaseStep(', release)
        self.assertIn('nam.previewUse(trial)', release)
        self.assertIn('nam.clearPreview(trial)', release)

    def test_the_next_tone_gives_back_then_plans_128_then_uploads(self):
        body = self.operate("} else if (request.action === 'audition') {", "} else if (request.action === 'save') {")
        give = body.index('await restore(state, request)')
        plan = body.index('toneSlot128Plan(')
        self.assertLess(give, plan)
        self.assertLess(plan, body.index('nam.clearSlot(AUDITION_SLOT)'))
        self.assertLess(body.index('nam.clearSlot(AUDITION_SLOT)'), body.index('await upload('))
        self.assertIn('allowed: request.replace === AUDITION_SLOT', body)
        self.assertIn('ownPreviews.has(name)', body)
        self.assertLess(body.index('await apply('), body.index('rememberPreview('))   # (2-3: ownPreview from it)

    def test_save_moves_the_block_without_undo(self):
        body = self.operate("} else if (request.action === 'save') {", '    } catch (error) {')
        self.assertIn('trial.source', body)
        self.assertIn('keepSaved(', body)
        self.assertNotIn('restore(', body)
        self.assertIn('nam.noteCapture(', body)
        keep = self.body('  async function keepSaved(', '  function openLibrary(')
        self.assertIn('nam.selectProfile(saved)', keep)
        self.assertIn('request.targetVersion !== state.version', keep)
        self.assertLess(keep.index('nam.selectProfile(saved)'), keep.index('release128('))
        self.assertIn('state.originalSlot = saved.slot', keep)

    def test_the_reply_carries_the_replace_question(self):
        body = self.operate('    } catch (error) {', '    } finally {')
        self.assertIn('if (error.replace) result.replace = error.replace;', body)

    def test_own_previews_come_from_the_launch_options_and_are_told_to_floor_memory(self):
        self.assertIn('function installToneMac(nam, options = {}, binding = null) {', TONE)
        self.assertIn('options.ownPreviews', TONE)
        own = self.body('  function ownPreview(', '  let active = null;')
        self.assertIn("send({type: 'previewOwned', name});", own)

    def test_close_and_end_say_the_give_backs_note(self):
        body = self.body('async function operate(', 'function listenCommands(')
        # (slice 2-4: Close and End share the give-back, then the unconfirmed upload's note)
        self.assertIn("} else if (request.action === 'close' || request.action === 'end') {", body)
        self.assertIn('const notes = [await restore(state, request)];', body)
        self.assertIn('result.notice = notice', body)


if __name__ == '__main__':
    unittest.main()
