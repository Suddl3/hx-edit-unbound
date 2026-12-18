"""Mac phase 3, slice 3-2: a preview ends at once on a block not shown, as tone_view.js restoreOwnedPreview does it
with its typed target. The block is captured through target_binding_macos.js when the preview is applied; the
give-back then reads and writes it through the edit buffer, whichever block is shown. Without a target (the binding
missing, or its capture refused) the Mac keeps slice 2-3's behaviour: the preview waits for its block (TONE_AWAY).
After a connection change the target's context has gone, as on Windows: the give-back by name writes the recorded
block's slot with setIndex while it still reads 128 and 128 holds the preview by name."""

import json
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
VIEW = (SRC / 'tone_view.js').read_text(encoding='utf-8')
NAM_VIEW = (SRC / 'nam_view.js').read_text(encoding='utf-8')


def body_of(name, source=TONE):
    """The text of a function inside installToneMac, from its line to the next function at the same indent."""
    start = source.index(name)
    following = source.find('\n  function ', start + len(name))
    following_async = source.find('\n  async function ', start + len(name))
    ends = [value for value in (following, following_async) if value > 0]
    return source[start:min(ends) if ends else len(source)]


@unittest.skipUnless(NODE, 'node is not installed')
class ThePieces(unittest.TestCase):
    def run_js(self, body):
        piece = TONE[TONE.index('function toneLibraryOpen('):TONE.index('// HX Edit 3.82 arm64.')]
        bridge = TONE[TONE.index('function toneNamFromView(view) {'):TONE.index('function toneLibraryOpen(')]
        script = r'''
const NULL = {isNull: () => true};
let namImportController = NULL, toneImport = null;
const AUDITION_SLOT = 128;
''' + bridge + piece + '\nconst result = {};\n' + body + '\nconsole.log(JSON.stringify(result));'
        output = subprocess.run([NODE], input=script, capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    def test_where_the_give_back_goes(self):
        result = self.run_js(r'''
const base = {deviceSaved: false, detached: false, same: false, target: false};
result.saved = toneGiveBackRoute({...base, deviceSaved: true, target: true});
result.detached = toneGiveBackRoute({...base, detached: true, target: true});
result.same = toneGiveBackRoute({...base, same: true, target: true});
result.typed = toneGiveBackRoute({...base, target: true});
result.away = toneGiveBackRoute(base);
''')
        self.assertEqual(result, {'saved': 'saved', 'detached': 'detached', 'same': 'same', 'typed': 'typed',
                                  'away': 'away'})

    def test_the_connection_end_writes_a_block_not_selected(self):
        result = self.run_js(r'''
const record = {dsp: 0, block: 'block4', originalSlot: 3};
const seen = {offline: false, read: true, holds: true, empty: false, record, selected: null};
result.typed = toneConnectionEndStep({...seen, typed: 128});
result.elsewhere = toneConnectionEndStep({...seen, typed: 3});
result.unknown = toneConnectionEndStep({...seen, typed: null});
result.selected = toneConnectionEndStep({...seen, typed: 128, selected: {dsp: 0, block: 'block4', slot: 128}});
result.otherSelected = toneConnectionEndStep({...seen, typed: 128, selected: {dsp: 0, block: 'block1', slot: 3}});
result.offline = toneConnectionEndStep({...seen, offline: true, typed: 128});
result.gone = toneConnectionEndStep({...seen, holds: false, empty: true, typed: 128});
''')
        self.assertEqual(result['typed'], {'kind': 'typed'})
        self.assertEqual(result['elsewhere'], {'kind': 'release'})   # (it plays its own capture: 128 only)
        self.assertEqual(result['unknown'], {'kind': 'away'})
        self.assertEqual(result['selected'], {'kind': 'restore'})
        self.assertEqual(result['otherSelected'], {'kind': 'typed'})
        self.assertEqual(result['offline'], {'kind': 'offline'})
        self.assertEqual(result['gone'], {'kind': 'gone'})


class TheWiring(unittest.TestCase):
    def test_the_bridge_passes_the_model_slider(self):
        self.assertIn('nativeModel: () => view.nativeModel()', TONE)
        self.assertIn('nativeModel: () => hasActiveModel() ? activeModel : NULL', NAM_VIEW)
        self.assertIn('targetBinding.capture(active.controller, namView.nativeModel()', VIEW)

    def test_apply_captures_the_block_before_the_preview_plays(self):
        apply = body_of('async function apply(')
        capture = apply.index('captureTarget(state, slot)')
        self.assertLess(capture, apply.index('nam.playPreview(transfer)'))
        self.assertLess(apply.index('await main(() => {'), capture)        # (on HX Edit's main thread)
        self.assertIn('if (audition)', apply[:capture + 40])
        target = body_of('function captureTarget(')
        self.assertIn('binding.capture(state.controller, nam.nativeModel(), {context: contextVersion, slot})', target)
        self.assertIn("reason: 'typed-target'", target)
        self.assertIn("'captured'", target)
        self.assertIn("'unavailable'", target)
        self.assertIn('state.target = null', target)
        self.assertNotIn('blockName', target.split("send(")[1] if "send(" in target else '')

    def test_the_end_of_a_preview_releases_the_target(self):
        end = body_of('function endTrial(')
        self.assertIn('binding.release(state.target)', end)
        self.assertIn('state.target = null', end)

    def test_restore_takes_the_typed_path_for_a_block_not_shown(self):
        restore = body_of('async function restore(')
        self.assertIn('toneGiveBackRoute(', restore)
        self.assertIn("if (where === 'typed') return restoreTyped(state, request, trial);", restore)
        # (without a target: slice 2-3's behaviour stands)
        self.assertIn("if (where === 'away' && request.action === 'autoEnd') return releaseDetached(state, request, trial, true);",
                      restore)
        typed = body_of('async function restoreTyped(')
        self.assertIn('binding.read(state.target, {context: contextVersion})', typed)
        self.assertIn('binding.restore(state.target, state.originalSlot, {context: contextVersion, expectedSlot: 128})', typed)
        self.assertIn('toneGiveBack(', typed)
        self.assertIn('same: true', typed)
        self.assertIn('release128(state, request, trial, 6000)', typed)
        self.assertIn("'restore-accepted'", typed)
        # (Windows' refreshed: the block back on screen with its control still on 128)
        self.assertIn('nam.setSlot(keep)', typed)
        self.assertIn('refreshed', typed)
        for sentence in ('The previous block rejected restoration. Preview remains in User IR 128.',
                         'The previous block did not confirm its original capture. Preview was retained.',
                         'The target context changed during cleanup. Preview was retained.'):
            self.assertIn(sentence, typed)
            self.assertIn(sentence, VIEW)

    def test_the_automatic_end_does_not_wait_with_a_target(self):
        auto = body_of('async function autoEnd(')
        self.assertIn('!typedTarget(state)', auto)

    def test_the_end_by_name_writes_through_the_binding(self):
        by_name = body_of('async function releaseByName(')
        self.assertIn('connection.present', by_name)
        self.assertIn('binding.peekSlot(', by_name)
        self.assertIn('typed', by_name)
        self.assertIn("step.kind === 'typed'", by_name)
        self.assertIn('binding.setIndex(', by_name)
        self.assertIn('record.originalSlot', by_name)

    def test_tone_writes_only_through_the_named_calls(self):
        # (the binding's writes the tone script makes: restore and setIndex; since slice 4-6 a version's setModelCapture,
        # setValues for its knobs and undo for its roll back; never these)
        for call in ('binding.setValue(', 'binding.writeTree(', 'binding.recallSnapshot('):
            self.assertNotIn(call, TONE)


if __name__ == '__main__':
    unittest.main()
