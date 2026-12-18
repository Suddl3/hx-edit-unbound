"""A capture dragged from the Captures drawer or picked in the block picker goes on the chain as its default version,
as Load and Use on Floor already put it (leftovers 2026-12-04, item 10). Before, both always used the Original's slot
on NAM A2 Lite. No HX Edit, device or browser."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import focus_view  # noqa: E402
import workbench  # noqa: E402
from test_focus_view import FakePane, resources  # noqa: E402

NODE = shutil.which('node')
LAYOUT = ROOT / 'workbench_layout.js'
ID = 'a' * 64


def js(source):
    done = subprocess.run([NODE, '-e', f'const L = require({json.dumps(str(LAYOUT))});' + source],
                          capture_output=True, text=True, check=True, timeout=10)
    return json.loads(done.stdout)


@unittest.skipUnless(NODE, 'Node.js is not installed')
class PageChoiceTests(unittest.TestCase):
    def choose(self, default, versions, models):
        rows = [{'id': ID, 'defaultVersion': default}] if default else [{'id': ID}]
        capture = {'slot': 21, 'id': ID, 'name': 'Deluxe'}
        return js(f'console.log(JSON.stringify(L.workbenchCaptureVersion({json.dumps(capture)}, {json.dumps(rows)}, '
                  f'{json.dumps(versions)}, {json.dumps(models)})));')

    def test_the_default_version_on_the_floor_is_used_with_its_block(self):
        models = {'HD2_AmpNAMLite': {}, 'HD2_AmpNAMLite16': {}, 'HD2_AmpNAMPedal': {}}
        versions = [{'slot': 40, 'id': ID, 'version': 'light16'}, {'slot': 41, 'id': ID, 'version': 'pedal'},
                    {'slot': 42, 'id': 'b' * 64, 'version': 'light16'}]
        self.assertEqual(self.choose('light16', versions, models),
                         {'slot': 40, 'engine': 'HD2_AmpNAMLite16', 'version': 'light16', 'missing': None})
        self.assertEqual(self.choose('pedal', versions, models)['slot'], 41)

    def test_the_original_when_it_is_the_default_or_the_floor_cannot_play_the_default(self):
        versions = [{'slot': 40, 'id': ID, 'version': 'light16'}]
        original = {'slot': 21, 'engine': 'HD2_AmpNAMLite', 'version': 'original', 'missing': None}
        self.assertEqual(self.choose(None, versions, {'HD2_AmpNAMLite16': {}}), original)
        self.assertEqual(self.choose('original', versions, {'HD2_AmpNAMLite16': {}}), original)
        self.assertEqual(self.choose('light16', versions, {'HD2_AmpNAMLite': {}}), original)   # no NAM Lite 16 block here

    def test_a_default_version_not_on_the_floor_yet_falls_back_to_the_original_and_says_so(self):
        found = self.choose('light16', [], {'HD2_AmpNAMLite16': {}})
        self.assertEqual(found, {'slot': 21, 'engine': 'HD2_AmpNAMLite', 'version': 'original', 'missing': 'light16'})

    def test_the_page_waits_for_the_versions_block_after_an_add(self):
        found = js('''
          const add = L.workbenchAddFollow({dsp: 0, lane: 0, place: 2, slot: 40, engine: 'HD2_AmpNAMLite16'}, null, 0);
          const blocks = [{dsp: 0, id: 'block3', position: 2, path: 0, model: 'HD2_AmpNAMLite16', slot: 40}];
          const pend = L.workbenchPending([], {action: 'add', dsp: 0, lane: 0, place: 2, slot: 40, engine: 'HD2_AmpNAMLite16'}, 'HD2_AmpNAMLite');
          console.log(JSON.stringify([!!L.workbenchAdded(blocks, add, 'HD2_AmpNAMLite'), pend.blocks[0].model]));''')
        self.assertEqual(found, [True, 'HD2_AmpNAMLite16'])

    def test_the_drawer_and_the_picker_both_ask_with_the_version(self):
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        picker = page[page.index('function pickCapture('):page.index('// After a model or a capture is clicked for a "+"')]
        self.assertIn('const v = captureVersion(c, block.isPlace ? null : block.model);', picker)
        self.assertIn('slot: v.slot, engine: v.engine', picker)
        self.assertNotIn('slot: c.slot', picker)
        drawer = page[page.index('const DRAWERS = {'):page.index('  irs: {')]
        self.assertEqual(drawer.count('const v = captureVersion(c);') + drawer.count('const v = captureVersion(c, block.model);'), 2)
        self.assertNotIn('slot: c.slot', drawer)


class CheckedTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.view = workbench.WorkbenchView(resources(folder.name), process_factory=lambda *a, **k: FakePane(a),
                                            exe='FocusView.exe', costs_file=None)
        self.addCleanup(self.view.close)
        catalog = self.view.catalog()
        self.view._catalog = {**catalog, 'models': {**catalog['models'], 'HD2_AmpNAMLite16': {'name': 'NAM Lite 16'}}}
        self.view.state = {'blocks': [{'dsp': 0, 'id': 'block2', 'model': 'HD2_AmpNAMLite', 'position': 0, 'path': 0, 'enabled': True, 'slot': 21}],
                           'captures': [{'slot': 21, 'id': ID}],
                           'versionCaptures': [{'slot': 40, 'id': ID, 'version': 'light16'},
                                               {'slot': 41, 'id': ID, 'version': 'pedal'}]}

    def test_an_add_takes_the_versions_slot_with_its_block(self):
        add = lambda **v: self.view.checked_add({'dsp': 1, 'lane': 0, 'place': 5, **v})
        self.assertEqual(add(slot=40, engine='HD2_AmpNAMLite16'),
                         {'action': 'add', 'dsp': 1, 'lane': 0, 'place': 5, 'slot': 40, 'engine': 'HD2_AmpNAMLite16'})
        self.assertEqual(add(slot=21), {'action': 'add', 'dsp': 1, 'lane': 0, 'place': 5, 'slot': 21})   # an older page
        self.assertEqual(add(slot=21, engine='HD2_AmpNAMLite')['engine'], 'HD2_AmpNAMLite')
        self.assertIsNone(add(slot=40))                                  # a version's slot on NAM A2 Lite: silent
        self.assertIsNone(add(slot=21, engine='HD2_AmpNAMLite16'))       # the original in a Lite 16 block: silent
        self.assertIsNone(add(slot=40, engine='HD2_AmpNAMPedal'))        # not that version's block
        self.assertIsNone(add(slot=41, engine='HD2_AmpNAMPedal'))        # no NAM Pedal block in this HX Edit
        self.assertIsNone(add(slot=40, engine='HD2_DelayTest'))

    def test_a_swap_takes_the_versions_slot_with_its_block(self):
        swap = lambda **v: self.view.checked_capture({'dsp': 0, 'id': 'block2', **v})
        self.assertEqual(swap(slot=40, engine='HD2_AmpNAMLite16'),
                         {'action': 'capture', 'dsp': 0, 'id': 'block2', 'slot': 40, 'engine': 'HD2_AmpNAMLite16'})
        self.assertEqual(swap(slot=21), {'action': 'capture', 'dsp': 0, 'id': 'block2', 'slot': 21})
        self.assertIsNone(swap(slot=40))
        self.assertIsNone(swap(slot=22))

    def test_hx_edits_side_plays_it_in_that_block(self):
        script = (ROOT / 'focus_view.js').read_text(encoding='utf-8')
        self.assertIn("const next = command.slot && !command.symbol ? (namEngines.includes(command.engine) ? command.engine : namEngines[0]) : command.symbol;", script)
        self.assertIn("const engine = command.action === 'capture' && (namEngines.includes(command.engine) || command.engine === 'HD2_AmpNAMA2Full') ? command.engine : null;", script)
        self.assertIn("engine: value.action === 'add' ? value.engine : undefined", script)
        self.assertIn("slot: value.slot, engine: value.engine});", script)


if __name__ == '__main__':
    unittest.main()
