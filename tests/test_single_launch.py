"""Only one HX Edit Unbound launcher at a time: a second quick start of the shortcut shows the running editor instead
of starting another launch into the same HX Edit (2026-11-27: two launches shared one HX Edit and stalled its Floor
slot check)."""
import os
import unittest
import unittest.mock
import uuid

from test_startup_problems import launcher_module


@unittest.skipUnless(os.name == 'nt', 'Windows named mutex')
class SingleLaunch(unittest.TestCase):
    def test_a_second_claim_of_the_same_launch_is_refused(self):
        launcher = launcher_module()
        name = 'Local\\HXEditUnboundLauncherTest-' + uuid.uuid4().hex
        self.assertTrue(launcher.claim_launch(name))
        self.assertFalse(launcher.claim_launch(name))

    def test_main_stops_before_starting_anything_when_refused(self):
        launcher = launcher_module()
        shown = []
        launcher.claim_launch = lambda name=None: False
        launcher.show_running_editor = lambda: shown.append(True)
        self.assertIsNone(launcher.main())
        self.assertEqual(shown, [True])

    def test_a_second_start_with_no_editor_window_says_the_first_is_finishing(self):
        # (a reopen during the close used to do nothing at all, for up to the close bound)
        launcher = launcher_module()
        boxes = []
        launcher.claim_launch = lambda name=None: False
        launcher.editor_window = lambda: None
        launcher.message = lambda text, flags: boxes.append((text, flags))
        self.assertIsNone(launcher.main())
        self.assertEqual(boxes, [('HX Edit Unbound is finishing with the Floor, try again in a moment.', 0x40)])    # information

    def test_with_an_editor_window_it_is_brought_forward_and_no_box_is_shown(self):
        launcher = launcher_module()
        boxes = []
        launcher.editor_window = lambda: 1234
        launcher.message = lambda text, flags: boxes.append(text)
        calls = []

        class User32:
            def ShowWindow(self, window, how):
                calls.append(('show', window, how))

            def SetForegroundWindow(self, window):
                calls.append(('front', window))
        with unittest.mock.patch.object(launcher.ctypes, 'windll', type('W', (), {'user32': User32()}), create=True):
            launcher.show_running_editor()
        self.assertEqual((boxes, calls), ([], [('show', 1234, 9), ('front', 1234)]))


if __name__ == '__main__':
    unittest.main()
