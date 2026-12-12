"""Mac phase 4, slice 4-6: versions on a block. Load / Use of a library capture's version (tone_view.js installPermanent,
switchModel, keepKnobs, rollBack) on the Mac: the checks, the knobs kept, and the request no longer refused when
TonePreview names the block. No HX Edit, no device."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
ID = 'b' * 64


def piece(name, end='\n}\n'):
    start = TONE.index(name)
    return TONE[start:TONE.index(end, start) + len(end)]


@unittest.skipUnless(NODE, 'node is not installed')
class TheChecks(unittest.TestCase):
    def run_js(self, body):
        script = (piece('const TONE_NAM_BLOCKS', ';\n') + piece('const TONE_VERSION_BLOCKS', ';\n') +
                  piece('function toneVersionOf(') + piece('function toneLibraryRequest(') + body)
        result = subprocess.run([NODE, '-e', script], capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise AssertionError(result.stderr)
        return json.loads(result.stdout)

    def test_a_version_and_its_block_as_windows_checks_them(self):
        got = self.run_js("""
const out = [];
for (const request of [{}, {version: 'original'}, {model: 'HD2_AmpNAMLite'}, {version: 'pedal', model: 'HD2_AmpNAMPedal'},
    {version: 'light16', model: 'HD2_AmpNAMLite16'}, {version: 'light14', model: 'HD2_AmpNAMLite14'}, {version: 'pedal'},
    {version: 'pedal', model: 'HD2_AmpNAMLite'}, {model: 'HD2_AmpNAMPedal'}, {version: 'light20'}, {model: 'HD2_Amp'}]) {
  try { out.push(toneVersionOf(request)); } catch (error) { out.push(error.message); }
}
console.log(JSON.stringify(out));""")
        self.assertEqual(got, [{'model': None}, {'model': None}, {'model': 'HD2_AmpNAMLite'},
                               {'version': 'pedal', 'model': 'HD2_AmpNAMPedal'},
                               {'version': 'light16', 'model': 'HD2_AmpNAMLite16'},
                               {'version': 'light14', 'model': 'HD2_AmpNAMLite14'}, {'version': 'pedal', 'model': None},
                               'This version does not play in that block.', 'This version does not play in that block.',
                               'Unknown capture version.', 'Unknown NAM block for this version.'])

    def test_load_and_use_with_a_block_are_no_longer_refused_and_previews_of_versions_are(self):
        got = self.run_js("""
const state = {bound: true, version: 3};
const ask = extra => toneLibraryRequest({targetVersion: 3, identity: '%s', file: 'x.wav', ...extra}, state);
console.log(JSON.stringify([ask({action: 'load', model: 'HD2_AmpNAMLite'}),
  ask({action: 'use', version: 'pedal', model: 'HD2_AmpNAMPedal'}), ask({action: 'load', version: 'pedal', model: 'HD2_AmpNAMLite'}),
  ask({action: 'audition', pedal: true}), ask({action: 'audition', model: 'HD2_AmpNAMLite'}), ask({action: 'audition'})]));""" % ID)
        self.assertEqual(got, ['', '', 'This version does not play in that block.',
                               'Versions do not play from this Mac yet: use the original capture.',
                               'Versions do not play from this Mac yet: use the original capture.', ''])


@unittest.skipUnless(NODE, 'node is not installed')
class TheKnobs(unittest.TestCase):
    def test_the_players_knobs_go_back_where_the_new_block_has_them(self):
        script = piece('const TONE_VERSION_KNOBS', ';\n') + piece('function toneVersionKnobs(') + """
console.log(JSON.stringify([
  toneVersionKnobs({Drive: 7, Bass: 0.4, Mid: 5, '@enabled': true, Presence: 3, Polarity: false},
                   {Drive: 5, Bass: 5, Mid: 5, '@enabled': true, Polarity: 0}),
  toneVersionKnobs({}, {Drive: 5}), toneVersionKnobs({Drive: NaN}, {Drive: 5}), toneVersionKnobs(null, null)]));"""
        result = subprocess.run([NODE, '-e', script], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [{'Drive': 7, 'Bass': 0.4}, {}, {}, {}])

    def test_the_knobs_are_windows_list(self):
        win = (SRC / 'tone_view.js').read_text(encoding='utf-8')
        windows = win[win.index('const VERSION_KNOBS = '):]
        mac = TONE[TONE.index('const TONE_VERSION_KNOBS = '):]
        self.assertEqual(windows[windows.index('['):windows.index(']') + 1], mac[mac.index('['):mac.index(']') + 1])


class TheInstall(unittest.TestCase):
    def body(self):
        return piece('  async function install(state, request) {', '\n  }\n')

    def test_the_slot_is_found_by_version_and_a_new_one_noted_for_the_round(self):
        body = self.body()
        self.assertIn('nam.verifiedCaptureSlot(identity, true, version)', body)
        self.assertIn('nam.shownCaptureSlots(identity, version)', body)
        self.assertIn('nam.verifiedCaptureSlot(identity, false, version)', body)
        self.assertIn('if (request.versionPick) nam.noteVersionFill(saved.slot, identity, version);', body)
        bridge = piece('function toneNamFromView(view) {')
        self.assertIn('verifiedCaptureSlot: (identity, ask, version) => view.verifiedCaptureSlot(identity, undefined, version, ask)', bridge)
        self.assertIn('shownCaptureSlots: (identity, version) => view.shownCaptureSlots(identity, version)', bridge)
        self.assertIn('noteVersionFill: (slot, identity, version) => view.noteVersionFill?.(slot, identity, version)', bridge)

    def test_a_block_of_another_model_is_switched_through_the_binding_and_rolled_back(self):
        body = piece('  async function placeVersion(state, request, slot, model, transfer) {', '\n  }\n')
        body += piece('  function rollBack(state, switching, text, uploaded) {', '\n  }\n')
        self.assertIn('binding.setModelCapture(editor, dsp, block, model, slot)', body)
        self.assertIn('binding.setValues(editor, dsp, block, writes)', body)
        self.assertIn('binding.peekModel(editor, dsp, block)', body)
        self.assertIn('binding.undo(editor)', body)
        self.assertIn("The block was put back on ${where} with its knobs.", body)
        self.assertIn('TONE_VERSION_UNDO', TONE)


if __name__ == '__main__':
    unittest.main()
