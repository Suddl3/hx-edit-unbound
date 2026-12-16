"""NAM Lite captures in the Floor's store: a TONE3000 preview's Put on Floor sends its Lite to the store on a Floor
whose store holds Lite captures (kept on this PC first, then the library's own action for its store key), and exactly
as before (an IR slot) on every other Floor. No device, no HX Edit, no browser."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import floor_store_live  # noqa: E402
import tone_preview  # noqa: E402

from test_lite_store_client import LITE_READY, FULL_ONLY  # noqa: E402


class TonePutTests(unittest.TestCase):
    def put(self, variant, kept=True):
        clicks, said = [], []
        tray = [{'trial': 4}]
        with patch.object(floor_store_live, 'click', lambda live, library, key, action, floor, status: clicks.append((key, action))):
            tone_preview.tone_put(lambda: kept, {'id': 'ab' * 32} if kept else None, tray, 4, None, object(), LITE_READY,
                                  said.append, variant)
        return clicks, said, tray

    def test_the_lite_goes_by_its_store_key(self):
        clicks, said, tray = self.put('original')
        self.assertEqual(clicks, [('ab' * 32 + ':original', 'send')])
        self.assertTrue(tray[0]['kept'])

    def test_full_is_the_old_path(self):
        clicks, _, _ = self.put('full')
        self.assertEqual(clicks, [('ab' * 32, 'send')])

    def test_nothing_kept_nothing_sent(self):
        clicks, said, _ = self.put('original', kept=False)
        self.assertEqual(clicks, [])
        self.assertIn('Put on Floor', said[0])

    def test_the_offer_says_lite_only_on_a_lite_store_floor(self):
        view = tone_preview.TonePreview.__new__(tone_preview.TonePreview)
        view.live_store = None
        view.floor = LITE_READY
        self.assertEqual(view.full_offer()['lite'], {'state': 'ready', 'words': ''})
        view.floor = FULL_ONLY
        self.assertNotIn('lite', view.full_offer())

    def test_the_pages_and_the_command(self):
        source = (ROOT / 'tone_preview.py').read_text(encoding='utf-8')
        self.assertIn("put:\\d{1,6}:original", source)
        # (gap 6: every version, not the original only; the window lets each through)
        self.assertIn('Regex.IsMatch(action, @"^put:\\d{1,6}:(original|light16|light14|pedal|full)$")', (ROOT / 'tone_browser.cs').read_text(encoding='utf-8'))
        self.assertIn("and argument.partition(':')[2] in TONE_PUT_VARIANTS):", source)
        side = (ROOT / 'tone_side.html').read_text(encoding='utf-8')
        self.assertIn("lite ? say('put:' + t.trial + ':original') : say('save:' + t.trial + ':' + free[0])", side)
        card = (ROOT / 'tone_card.html').read_text(encoding='utf-8')
        self.assertIn("host.postMessage('put:' + trial + ':' + pick.value)", card)
        self.assertIn('Save + Put on Floor as Lite (IR slot)', card)            # (every other Floor: as before)


if __name__ == '__main__':
    unittest.main()
