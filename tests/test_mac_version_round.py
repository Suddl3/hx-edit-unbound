"""Mac phase 1, slice 6-3: the versions' slot rules. The version round (nam_view.js versionRoundPlan) runs on the Mac
as it is; what a save or a discard cleared, or kept and why, is said beside HX Edit, as the Windows Workbench says it
(start-hx-edit-nam.pyw → workbench.notice). Only a non-empty `done` sentence is shown, and its text stays out of the
trace."""

import importlib.util
import os
from pathlib import Path
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'


def mac_launcher():
    spec = importlib.util.spec_from_file_location('start_hx_edit_nam_macos', SRC / 'start-hx-edit-nam-macos.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DONE = {'type': 'versionRound', 'stage': 'done', 'kind': 'save', 'cleared': [34], 'kept': [[11, 'used']],
        'text': 'Saved. Slot 34 (Light) was cleared: nothing else uses it. Slot 11 (the original) was kept: 012 Clean uses it.'}


@unittest.skipIf(os.name == 'nt', 'fcntl')
class TheRoundIsSaid(unittest.TestCase):
    def test_a_done_sentence_is_shown_and_kept_out_of_the_trace(self):
        launcher, lines, said = mac_launcher(), [], []
        self.assertTrue(launcher.view_message(dict(DONE), lines.append, say=said.append))
        self.assertEqual(said, [DONE['text']])
        self.assertEqual(lines, [{'type': 'versionRound', 'stage': 'done', 'kind': 'save', 'cleared': [34],
                                  'kept': [[11, 'used']]}])

    def test_nothing_else_is_shown(self):
        launcher, said = mac_launcher(), []
        for payload in ({**DONE, 'text': ''}, {**DONE, 'text': None}, {**DONE, 'text': 3},
                        {'type': 'versionRound', 'stage': 'filled', 'slot': 34, 'round': 1},
                        {'type': 'versionRound', 'stage': 'busy', 'kind': 'discard', 'text': 'x'},
                        {'type': 'versionRound', 'stage': 'save-unread'},
                        {'type': 'versionRound', 'stage': 'failed', 'error': 'boom'},
                        {'type': 'toneTrace', 'stage': 'done', 'text': 'Saved.'}):
            self.assertTrue(launcher.view_message(payload, lambda _: None, say=said.append), payload)
        self.assertEqual(said, [])

    def test_a_failing_alert_is_reported_not_raised(self):
        launcher, lines = mac_launcher(), []

        def broken(_text):
            raise OSError('no osascript')
        self.assertTrue(launcher.view_message(dict(DONE), lines.append, say=broken))
        self.assertEqual(len(lines), 1)

    def test_the_sentence_is_an_informational_alert_off_frida_s_thread(self):
        launcher, calls = mac_launcher(), []
        fake = lambda args, **_: calls.append(args) or type('R', (), {'returncode': 0})()
        with mock.patch.object(launcher.subprocess, 'run', fake):
            launcher.dialog('Saved.', note=True)
            launcher.dialog('x')
        script = ' '.join(calls[0])
        self.assertIn('as informational', script)
        self.assertNotIn('as critical', script)
        self.assertEqual(calls[0][-1], 'Saved.')
        # (the default stays the critical start-up notice)
        self.assertIn('as critical', ' '.join(calls[1]))
        source = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        body = source[source.index('def version_notice'):source.index('def dialog')]
        self.assertIn('Thread(target=dialog', body)
        self.assertIn("'note': True", body)

    def test_the_view_sends_the_sentence_the_launcher_shows(self):
        # The shared view's `done` message carries the sentence in `text` (nam_view.js runRoundWork).
        view = (SRC / 'nam_view.js').read_text(encoding='utf-8')
        self.assertIn("send({type: 'versionRound', stage: 'done', kind: work.kind, text,", view)


if __name__ == '__main__':
    unittest.main()
