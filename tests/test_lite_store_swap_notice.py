"""NAM Lite captures in the Floor's store: a capture swap the Floor refuses is said, and traced with what was asked.
A capture put on a block of another engine is one model change and its slot (target_binding setModelCapture); HX Edit
once answered it with -8200 and the page said nothing. On such a Floor a failed capture swap now gets a short notice
(-8611, no DSP room, keeps its own words); on every other Floor the notices are as before.
Offline: no device, no HX Edit; focus_view.js runs in node."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_focus_view import NODE, run_js  # noqa: E402

REFUSED = 'NAM target binding: model change was rejected (-8200)'
NO_ROOM = 'NAM target binding: model change was rejected (-8611)'
BAD_SLOT = 'NAM target binding: unsupported block, engine or slot'


def notices(cases):
    calls = ','.join(f'focusFailureNotice({{message: {error!r}}}, {{action: {action!r}, dsp: 0}}, {store})'
                     for error, action, store in cases)
    return run_js(['focus_view.js'], '[' + calls + ']')


@unittest.skipUnless(NODE, 'node is not installed')
class CaptureSwapNoticeTests(unittest.TestCase):
    def test_a_store_floor_says_a_refused_capture_swap(self):
        self.assertEqual(notices([(REFUSED, 'capture', 'true'), (BAD_SLOT, 'capture', 'true')]),
                         ['The Floor refused the change; try again.', 'HX Edit did not make that change.'])

    def test_no_room_keeps_its_own_words(self):
        self.assertEqual(notices([(NO_ROOM, 'capture', 'true')]),
                         ['HX Edit refused it: not enough room on DSP 1 for that block by its own count. '
                          'Remove or change a block on Path 1 first.'])

    def test_other_floors_as_before(self):
        self.assertEqual(notices([(REFUSED, 'capture', 'false'), (BAD_SLOT, 'capture', 'undefined'),
                                  (REFUSED, 'model', 'true'), (REFUSED, 'add', 'false'), (REFUSED, 'undo', 'true'), (REFUSED, 'rename', 'false'),
                                  (NO_ROOM, 'add', 'false'), (REFUSED, 'look', 'true'), (REFUSED, '', 'true')]),
                         [None, None, None, 'HX Edit did not make that change.', 'HX Edit did not make that change.', 'HX Edit did not make that change.',
                          'HX Edit refused it: not enough room on DSP 1 for that block by its own count. '
                          'Remove or change a block on Path 1 first.', None, None])

    def test_wired_into_the_failure_and_its_trace(self):
        script = (ROOT / 'focus_view.js').read_text(encoding='utf-8')
        catch = script[script.index("stage: command.action ? 'swap-failed' : 'write-failed'"):]
        catch = catch[:catch.index("if (command.action === 'look')")]
        self.assertIn('...(error && error.swap', catch)     # what was asked: from, to, slot, engine
        self.assertIn('focusFailureNotice(error, command, options.focusLiteStore === true)', catch)
        swap = script[script.index('  function swap(command) {'):script.index('  // The Workbench changes the chain itself')]
        self.assertIn('error.swap = {from: model, to: next, slot:', swap)


if __name__ == '__main__':
    unittest.main()
