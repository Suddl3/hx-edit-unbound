"""A preset left unsaved on the Floor keeps its dot, and its question before it is left, after HX Edit restarts
(leftovers 2026-12-04, item 8). HX Edit's undo position starts again at 0 after a restart, so the dot (that position
against the one at the load) said unchanged. No HX Edit, device or browser."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))

import workbench  # noqa: E402

NODE = shutil.which('node')
LAYOUT = ROOT / 'workbench_layout.js'
STATE = {'preset': {'setlist': 3, 'number': 31, 'name': 'Crunch'}, 'snapshots': [{'name': 'Rhythm'}, {'name': 'Lead'}],
         'blocks': [{'dsp': 0, 'id': 'block0', 'model': 'HD2_AmpNAMLite', 'position': 1, 'path': 0, 'enabled': True, 'slot': 21},
                    {'dsp': 0, 'id': 'block1', 'model': 'HD2_DelayTest', 'position': 2, 'path': 0, 'enabled': True}]}


def js(source):
    done = subprocess.run([NODE, '-e', f'const L = require({json.dumps(str(LAYOUT))});' + source],
                          capture_output=True, text=True, check=True, timeout=10)
    return json.loads(done.stdout)


@unittest.skipUnless(NODE, 'Node.js is not installed')
class PageTests(unittest.TestCase):
    def test_the_same_preset_and_chain_after_a_restart_is_unsaved_again(self):
        state = json.dumps(STATE)
        found = js(f'''
          const s = {state}, word = L.workbenchChainWord(s);
          const moved = JSON.parse(JSON.stringify(s)); moved.blocks[1].position = 3;
          const fresh = {{key: '3:31', at: 0}};                    // HX Edit restarted: its undo position 0
          const carried = L.workbenchCarriedMark(fresh, {{key: '3:31', word}}, '3:31', word);
          console.log(JSON.stringify([
            /^[0-9a-f]{{8}}$/.test(word), word === L.workbenchChainWord(moved),
            L.workbenchUnsaved(0, '3:31', fresh),                   // before: no dot
            L.workbenchUnsaved(0, '3:31', carried),                 // now: the dot
            L.workbenchCarriedMark(fresh, {{key: '3:32', word}}, '3:31', word) === fresh,      // another preset
            L.workbenchCarriedMark(fresh, {{key: '3:31', word: '00000000'}}, '3:31', word) === fresh,   // another chain
            L.workbenchCarriedMark(fresh, null, '3:31', word) === fresh]));''')
        self.assertEqual(found, [True, False, False, True, True, True, True])

    def test_a_passing_first_reading_does_not_end_the_check(self):
        # (review 2026-12-06: the note was checked once, on the first reading with a preset; a passing preset or a chain
        # still being read then ended the check and the note was written over)
        found = js('''
          const note = {key: '3:31', word: '0a1b2c3d'};
          console.log(JSON.stringify([
            L.workbenchCarryDone(note, '1:5', 'ffffffff', 1000, 1200, 8000),       // another preset first: go on
            L.workbenchCarryDone(note, '3:31', '12345678', 1000, 1200, 8000),      // the chain not read in full: go on
            L.workbenchCarryDone(note, '3:31', '0a1b2c3d', 1000, 1200, 8000),      // the noted preset and chain: done
            L.workbenchCarryDone(note, '1:5', 'ffffffff', 1000, 9001, 8000),       // waited long enough: done
            L.workbenchCarryDone(null, '1:5', 'ffffffff', 1000, 1000, 8000)]));    // no note: done''')
        self.assertEqual(found, [False, False, True, True, True])

    def test_the_page_keeps_the_note_and_checks_it_once(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("if (workbenchCarryDone(carriedNote, after, word, carryFirst, Date.now(), CARRY_WAIT)) {", page)
        self.assertIn("savedMark = workbenchCarriedMark(savedMark, carriedNote, after, word);", page)
        self.assertIn("if (!carryChecked || !state || !state.preset) return;", page)   # the note is kept meanwhile
        self.assertIn("ask('unsavedNote', note || {});", page)
        self.assertIn('noteUnsaved();', page)
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("nam_catalog.save_setting(UNSAVED, checked_unsaved(value))", launcher)
        # (review 2026-12-06: the prefs handler keeps only the Levels choices, not prefs()'s unsaved note beside them)
        self.assertIn("nam_catalog.save_setting(PREFS, {'levels': prefs['levels']})", launcher)
        self.assertNotIn("nam_catalog.save_setting(PREFS, prefs)", launcher)


class SettingsTests(unittest.TestCase):
    def test_the_note_is_checked_and_handed_back_with_the_prefs(self):
        good = {'key': '3:31', 'word': '0a1b2c3d'}
        self.assertEqual(workbench.checked_unsaved(good), good)
        for bad in (None, {}, {'key': '3:31'}, {'key': '3:31', 'word': 'XYZ'}, {'key': 'a:b', 'word': '0a1b2c3d'},
                    {'key': '3:31', 'word': '0a1b2c3d0'}, 'x'):
            self.assertIsNone(workbench.checked_unsaved(bad), bad)
        settings = {workbench.UNSAVED: dict(good, extra=1)}
        self.assertEqual(workbench.prefs(settings)['unsaved'], good)
        self.assertEqual(workbench.prefs_after(settings, {'levels': {}})['unsaved'], good)   # a Levels choice keeps it
        self.assertIsNone(workbench.prefs({})['unsaved'])


if __name__ == '__main__':
    unittest.main()
