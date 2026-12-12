"""Mac phase 4, slice 4-4: Level presets' editor side on the Mac. level_view.js (shared) runs with the Mac's adapter
(tone_macos.js toneLevelNative) over the typed binding's edit-buffer read / write (target_binding_macos.js) and
HelixEditorLibrarian::saveEditBufferTo. No HX Edit, no device."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
TONE = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
BINDING = (SRC / 'target_binding_macos.js').read_text(encoding='utf-8')


def node(script):
    result = subprocess.run([NODE, '-e', script], capture_output=True, text=True, timeout=30, cwd=ROOT)
    if result.returncode != 0:
        raise AssertionError(result.stdout + result.stderr)
    return json.loads(result.stdout.strip().splitlines()[-1])


@unittest.skipUnless(NODE, 'node is not installed')
class TheValues(unittest.TestCase):
    def test_levels_values_become_the_bindings_tags(self):
        got = node("""
const b = require('./src/target_binding_macos.js');
console.log(JSON.stringify([7, 'x', null, {float: -3.5}, {type: 1, int: 19}, {type: 1, int: 0}].map(v => b.macLevelValue(v))));
""")
        self.assertEqual(got, [{'type': 4, 'value': 7}, {'type': 10, 'value': 'x'}, {'type': 9, 'value': 0},
                               {'type': 8, 'value': -3.5}, {'type': 1, 'value': 19}, {'type': 1, 'value': 0}])

    def test_values_it_does_not_write_are_refused(self):
        got = node("""
const b = require('./src/target_binding_macos.js');
const out = [];
for (const v of [{type: 99, int: 1}, {float: NaN}, Infinity, {type: 1}]) {
  try { b.macLevelValue(v); out.push('written'); } catch (error) { out.push(String(error.message)); }
}
console.log(JSON.stringify(out));
""")
        self.assertTrue(all(text != 'written' for text in got), got)

    def test_a_read_as_windows_gives_it(self):
        # (Windows reads a bool, 0xb, as its byte: 0 / 1)
        got = node("""
const b = require('./src/target_binding_macos.js');
console.log(JSON.stringify([b.macLevelRead({type: 11, value: true}), b.macLevelRead({type: 11, value: false}),
  b.macLevelRead({type: 8, value: -2})]));
""")
        self.assertEqual(got, [{'type': 11, 'value': 1}, {'type': 11, 'value': 0}, {'type': 8, 'value': -2}])


@unittest.skipUnless(NODE, 'node is not installed')
class TheAdapter(unittest.TestCase):
    def adapter(self, body):
        piece = TONE[TONE.index('function toneLevelNative('):]
        piece = piece[:piece.index('\n}\n') + 3]
        return node(piece + body)

    def test_no_editor_or_another_build_is_refused_in_windows_words(self):
        got = self.adapter("""
const parts = editor => ({binding: {editorReady: e => e === 'ours'}, editor: () => editor, save: () => 0,
  presetHeader: () => null, connection: () => 1, transferActive: () => false, savedAt: () => 0});
const out = [];
for (const editor of [null, {isNull: () => true}, 'theirs']) {
  try { toneLevelNative(parts(editor)).editor(); out.push('ok'); } catch (error) { out.push(error.message); }
}
console.log(JSON.stringify(out));
""")
        self.assertEqual(got, ['Select a block in HX Edit first.', 'Select a block in HX Edit first.',
                               'This HX Edit does not match the reviewed build; level matching is unavailable.'])

    def test_reads_writes_and_saves_go_to_the_binding(self):
        got = self.adapter("""
const calls = [];
const editor = {isNull: () => false};
const binding = {editorReady: e => e === editor,
  editBufferRead: (...a) => { calls.push(['read', ...a.slice(1)]); return {type: 4, value: 1}; },
  editBufferWrite: (...a) => { calls.push(['write', ...a.slice(1)]); return 0; },
  saveEditBufferTo: (e, uri) => { calls.push(['save', uri]); return 0; }};
const n = toneLevelNative({binding, editor: () => editor, presetHeader: () => ({setlist: 1, preset: 2}),
  connection: () => 7, transferActive: () => true, savedAt: () => 99});
const e = n.editor();
calls.push(n.get(e, 0, 'inputA', '@input'), n.set(e, 0, 'inputA', '@input', 16, 0x80000000), n.canSave(e),
  n.save(e, 'l6device://0x00210001:/preset/1/2'), n.presetHeader(), n.connection(), n.transferActive(), n.savedAt());
console.log(JSON.stringify(calls));
""")
        self.assertEqual(got, [['read', 0, 'inputA', '@input'], ['write', 0, 'inputA', '@input', 16, 0x80000000],
                               ['save', 'l6device://0x00210001:/preset/1/2'], {'type': 4, 'value': 1}, 0, True, 0,
                               {'setlist': 1, 'preset': 2}, 7, True, 99])


class TheWiring(unittest.TestCase):
    def test_the_binding_reads_and_writes_the_level_groups_and_saves_by_name(self):
        self.assertIn("save: '__ZN20HelixEditorLibrarian16saveEditBufferToERK8L6String'", BINDING)
        api = BINDING[BINDING.rindex('return {'):]
        for name in ('editBufferRead', 'editBufferWrite', 'saveEditBufferTo', 'editorReady'):
            self.assertIn(name, api)

    def test_level_requests_run_on_hx_edits_thread_before_the_library_refusal(self):
        body = TONE[TONE.index('  async function operate(state, request) {'):]
        level = body.index("request.action.startsWith('level')")
        self.assertLess(level, body.index('toneLibraryCommand(request.action)'))
        self.assertIn('await main(() => levelAction(request))', body[level:level + 400])

    def test_the_launcher_and_the_build_carry_level_view_before_tone_macos(self):
        launcher = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn("TONE_SCRIPTS = ('level_view.js', 'tone_macos.js')", launcher)
        import importlib.util
        spec = importlib.util.spec_from_file_location('build_macos_44', SRC / 'build-macos.py')
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        self.assertIn('level_view.js', build.DATA_FILES)

    def test_level_view_carries_no_address(self):
        text = (SRC / 'level_view.js').read_text(encoding='utf-8')
        self.assertIsNone(re.search(r'\b0x[0-9a-f]{5,7}\b', text))


if __name__ == '__main__':
    unittest.main()
