"""Mac slice 4-12: the Workbench menu's "Check Floor slots" on the Mac (docs/MAC-PLAN.md, "Slice 4-12, scope").

Windows: the .pyw posts "checkSlots" to the script (unbound_choice), nam_sidebar.js's listener asks the shared view's
checkAllSlots (every permanent slot read back, ignoring what this PC remembers, R8) and traces it. The Mac does not load
nam_sidebar.js: MacLayouts posts the same message and tone_macos.js listenCheckSlotsMac answers it the same way."""

import os
from pathlib import Path
import json
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import workbench_macos  # noqa: E402
from test_mac_launcher import mac_launcher  # noqa: E402
from test_workbench_macos import FakeView  # noqa: E402

TONE_JS = (SRC / 'tone_macos.js').read_text(encoding='utf-8')
SIDEBAR_JS = (SRC / 'nam_sidebar.js').read_text(encoding='utf-8')
NODE = shutil.which('node')


def listener():
    start = TONE_JS.index('function listenCheckSlotsMac(')
    return TONE_JS[start:TONE_JS.index('\n}\n', start) + 3]


class TheLauncher(unittest.TestCase):
    def setUp(self):
        self.posted, self.traced, self.settings = [], [], {}
        self.workbench, self.focus = FakeView(), FakeView()
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  self.workbench, self.focus, trace=self.traced.append,
                                                  load_settings=lambda: dict(self.settings),
                                                  save_setting=self.settings.__setitem__,
                                                  sleep=lambda _: None, run_apart=lambda run: run())
        self.layouts.menu('workbench')
        self.posted.clear()

    def asked(self):
        return [payload for kind, payload in self.posted if kind == 'checkSlots']

    def notices(self):
        return [call[1] for call in self.workbench.calls if call[0] == 'notice']

    def test_the_menus_check_asks_the_script(self):
        self.layouts.workbench_action('menu', 'checkSlots')
        self.assertEqual(self.asked(), [{}])                              # (the .pyw's {'type': 'checkSlots', 'payload': {}})
        self.assertEqual(self.notices(), [])                              # (no "not on the Mac yet")
        self.assertIn({'type': 'workbench', 'event': 'check-slots'}, self.traced)

    def test_the_workbench_stays(self):
        self.layouts.workbench_action('menu', 'checkSlots')
        self.assertTrue(self.layouts.workbench_on)
        self.assertFalse(self.layouts.focus_on)

    def test_out_of_sight_nothing_is_asked(self):
        self.layouts.menu('classic')
        self.posted.clear()
        self.layouts.workbench_action('menu', 'checkSlots')
        self.assertEqual(self.asked(), [])


class TheScript(unittest.TestCase):
    def test_it_answers_as_nam_sidebar_does(self):
        body = listener()
        self.assertIn("recv('checkSlots'", body)
        self.assertIn('checkAllSlots?.() === true', body)
        self.assertIn("reason: 'slot-check'", body)
        # (the same trace words as Windows' listener)
        self.assertIn("stage:started?'check-all':'check-all-unavailable'", SIDEBAR_JS.replace(' ', ''))

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_each_ask_reads_every_slot_and_listens_again(self):
        code = listener() + r"""
const handlers = {}, sent = [];
let asked = 0, answer = true;
globalThis.recv = (type, fn) => { handlers[type] = fn; return {wait() {}}; };
globalThis.send = message => sent.push(message);
listenCheckSlotsMac({checkAllSlots: () => { asked += 1; return answer; }});
handlers.checkSlots({payload: {}});
answer = false;
handlers.checkSlots({payload: {}});
listenCheckSlotsMac({});                                  // (a view without it: said as unavailable)
handlers.checkSlots({payload: {}});
console.log(JSON.stringify({asked, sent}));"""
        result = subprocess.run([NODE, '-e', code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        found = json.loads(result.stdout)
        self.assertEqual(found['asked'], 2)
        self.assertEqual([m['stage'] for m in found['sent']], ['check-all', 'check-all-unavailable', 'check-all-unavailable'])
        self.assertTrue(all(m == {'type': 'toneTrace', 'reason': 'slot-check', 'stage': m['stage']} for m in found['sent']))

    @unittest.skipIf(os.name == 'nt', 'fcntl')
    def test_the_launchers_script_listens_once_the_view_is_installed(self):
        launcher = mac_launcher()
        scripts = [(SRC / name).read_text(encoding='utf-8') for name in launcher.VIEW_SCRIPTS]
        script = launcher.compose_script(scripts, {}, 0, {}, {})
        view = script.index('namView = installNamView(')
        listen = script.index('listenCheckSlotsMac(namView)')
        self.assertLess(view, listen)
        self.assertLess(listen, script.rindex('} finally {'))
        line = script[script.rindex('\n', 0, listen) + 1:script.index('\n', listen)]
        self.assertTrue(line.startswith('try {'), line)                   # (optional: a throw leaves the rest running)

    def test_no_hex_addresses_in_it(self):
        import re
        self.assertIsNone(re.search(r'0x[0-9a-fA-F]{5,7}\b', listener()))


if __name__ == '__main__':
    unittest.main()
