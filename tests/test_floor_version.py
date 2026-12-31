"""floor_version: the Floor's firmware next to what this editor was made for, and its line in the Workbench."""
import json
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import floor_firmware  # noqa: E402
import floor_version  # noqa: E402
from floor_version import Check, standing  # noqa: E402
from test_floor_settings import FAKE_HX_CTL  # noqa: E402
from test_startup_problems import NODE, run_js  # noqa: E402

TABLES = json.loads((Path(__file__).parent / 'fixtures' / 'floor_unbound_tables.json').read_text(encoding='utf-8'))
SETTINGS = bytes.fromhex(TABLES['SPMNLV'])
NOW = {'fmt': 1, 'blocks': [[380, 3250]], 'feat': ['mirror'], 'ver': 1, 'set': SETTINGS}


class StandingTests(unittest.TestCase):
    def test_each_answer(self):
        def profile(**store):
            return floor_firmware.FloorFirmware(source='floor', **store)
        self.assertEqual(standing(NOW, profile()), 'current')
        self.assertEqual(standing('refused', None), 'stock')
        self.assertEqual(standing({k: v for k, v in NOW.items() if k != 'set'}, profile()), 'older')
        self.assertEqual(standing(dict(NOW, set=None), profile()), 'older')
        self.assertEqual(standing(NOW, profile(store_update='floor')), 'older')
        self.assertEqual(standing(NOW, profile(store_update='editor')), 'newer')
        self.assertEqual(standing(dict(NOW, fmt=2), None), 'newer')

    def test_no_answer_is_never_a_verdict(self):
        for said in (None, {}, {'fmt': 'x'}, {'fmt': True}, 5):
            with self.subTest(said=said):
                self.assertIsNone(standing(said, None))

    def test_both_builds_of_the_builder_page_are_current(self):
        for mix in ('SPMNLV', 'SMNLIV'):
            self.assertEqual(standing(dict(NOW, set=bytes.fromhex(TABLES[mix])), floor_firmware.FloorFirmware()), 'current')


class AskTests(unittest.TestCase):
    """What ask_floor tells it, over the settings tests' stand-in for hx_ctl."""

    def ask(self, reply, path='a floor'):
        with tempfile.TemporaryDirectory() as tools:
            Path(tools, 'hx_ctl.py').write_text(FAKE_HX_CTL, encoding='utf-8')
            sys.modules.pop('hx_ctl', None)
            self.addCleanup(sys.modules.pop, 'hx_ctl', None)
            sys.path.insert(0, tools)
            try:
                import hx_ctl
            finally:
                sys.path.pop(0)
            hx_ctl.REPLIES[0x4f] = reply(hx_ctl) if callable(reply) else reply

            @contextmanager
            def opener(_):
                yield 'link'
            check = Check()
            found = floor_firmware.ask_floor(tools, find=lambda: path, opener=opener, said=check.said)
            return found, check.settle(found)

    def test_what_the_floor_said_reaches_the_check(self):
        raw = {k.encode(): v for k, v in NOW.items()}
        found, state = self.ask(raw)
        self.assertEqual((found.nam_cost, state), (3250, 'current'))
        self.assertEqual(self.ask(lambda hx: hx.HxError('cmd 0x4f refused: status 255, error 1')), (None, 'stock'))
        self.assertEqual(self.ask(lambda hx: hx.HxError('service 1 select: unexpected reply'))[1], None)
        self.assertEqual(self.ask(lambda hx: TimeoutError('timed out'))[1], None)
        self.assertEqual(self.ask(raw, path=None), (None, None))


class LineTests(unittest.TestCase):
    def check(self, state):
        check = Check()
        check.state = state
        return check

    def test_the_line_and_its_button(self):
        for state, button in (('stock', 'Get the firmware'), ('older', 'Get the new firmware'), ('newer', None)):
            view = self.check(state).view({})
            self.assertTrue(view['text'])
            self.assertEqual((view['state'], view['button']), (state, button))
        for state in ('current', None):
            view = self.check(state).view({})
            self.assertEqual((view['text'], view['button']), ('', None))
            self.assertTrue(view['menu'])

    def test_ok_puts_it_away_until_the_firmware_changes(self):
        kept = {}
        check = self.check('stock')
        self.assertTrue(check.act('ok', save=kept.__setitem__))
        self.assertEqual(kept, {floor_version.SEEN: 'stock'})
        self.assertEqual(check.view(kept)['text'], '')
        self.assertTrue(self.check('older').view(kept)['text'])
        self.assertFalse(self.check('current').act('ok', save=self.fail))

    def test_only_its_own_buttons_and_only_the_builder_page(self):
        opened = []
        check = self.check('older')
        self.assertTrue(check.act('builder', browse=opened.append))
        self.assertEqual(opened, ['https://suddl3.github.io/hx-unbound-floor/floor-web/'])
        for value in ('https://example.com', None, 'install', {'x': 1}):
            self.assertFalse(check.act(value, browse=self.fail, save=self.fail))

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_the_page_reads_it(self):
        def shown(options):
            return run_js(['workbench_layout.js'], f'workbenchFirmwareCheck({json.dumps(options)})')
        view = self.check('older').view({})
        self.assertEqual(shown({'firmwareCheck': view}), {'text': view['text'], 'button': 'Get the new firmware'})
        self.assertEqual(shown({'firmwareCheck': self.check('newer').view({})})['button'], '')
        for options in ({'firmwareCheck': self.check('current').view({})}, {'firmwareCheck': None}, {}, None):
            self.assertIsNone(shown(options))

    def test_classic_says_it_shortly_and_not_after_ok(self):
        for state in floor_version.LINES:
            said = self.check(state).classic({})
            self.assertTrue(said)
            self.assertLessEqual(len(said), 50)               # (seen on a Floor: about 55 fit in the meter's place)
            self.assertEqual(self.check(state).classic({floor_version.SEEN: state}), '')
        self.assertEqual(self.check('current').classic({}), '')
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('FLOOR_VERSION.classic()', launcher)

    def test_the_launcher_and_the_page_are_joined(self):
        launcher = (ROOT / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn('said=FLOOR_VERSION.said)', launcher)
        self.assertIn("'firmwareCheck': FLOOR_VERSION.view() if FLOOR_VERSION is not None else None", launcher)
        self.assertIn("if name == 'firmware':", launcher)
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("$('fwnoteGet').onclick = () => ask('firmware', 'builder');", page)
        self.assertIn("ask('firmware', 'ok')", page)


if __name__ == '__main__':
    unittest.main()
