"""The editor and the real Floor tools through the link bridge, end to end: floor_send.run_tool and the send window run
hx-unbound-floor's floor_look.py (HX_UNBOUND_FLOOR, contract 3: HX_LINK) against that repository's simulated Floor behind
a pipe (tests/floor_link_sim.py). Only HX_LINK=pipe runs here: the tools then never open USB, so nothing in this file can
reach a real Floor. Skipped without Floor tools of contract 3 (CI checks out hx-unbound-floor's main)."""
import importlib.util
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import queue
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))

import floor_send  # noqa: E402

TOOLS = Path(os.environ['HX_UNBOUND_FLOOR']).resolve() if os.environ.get('HX_UNBOUND_FLOOR') else None
SIM = TOOLS / 'tests' / 'floor_link_sim.py' if TOOLS else None
READY = bool(TOOLS) and floor_send.tools_contract(TOOLS) >= floor_send.BRIDGE_CONTRACT and SIM.is_file()


def load_sim():
    spec = importlib.util.spec_from_file_location('floor_link_sim', SIM)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def art_packs_floor(sim):
    """The simulated Floor's state with an Art packs firmware's identify answer (as hx-unbound-floor's
    tests/test_floor_manifest.Floor builds it: unbound_info's table and the manifest's sectors, here empty). The Floor
    tools' folders go at the end of sys.path, so none of their modules stands in for one of the editor's."""
    floor = TOOLS / 'helix-floor' / 'floor'
    for folder in (floor / 'auto', floor / 'auto' / 'hx', floor):
        if str(folder) not in sys.path:
            sys.path.append(str(folder))
    import msgpack
    import floor_manifest
    import unbound_info

    class State(sim.State):
        def reply(self):
            raw = unbound_info.table([(380, 3250)], {'NAM_SCREEN_MIRROR': '1', 'NAM_DSP_METER': '1', 'NAM_EMMC_ART': '1'}) + \
                self.sectors(floor_manifest.SECTOR, floor_manifest.SECTORS)
            return msgpack.unpackb(raw, raw=True, strict_map_key=False)
    return State()


@unittest.skipUnless(READY, 'needs HX_UNBOUND_FLOOR with Floor tools of contract 3 and tests/floor_link_sim.py')
class ThroughTheBridgeTests(unittest.TestCase):
    def setUp(self):
        try:
            self.sim = load_sim()
        except ImportError as error:        # (msgpack: the Floor tools' own requirement)
            self.skipTest(str(error))
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.record = self.folder / 'floor-sent.json'
        self.record.write_text('{}', encoding='utf-8')      # (a record: status asks only the identify query)
        self.settings = {'floorTools': str(TOOLS)}

    def floor(self, **kw):
        kw.setdefault('state', art_packs_floor(self.sim))
        floor = self.sim.SimFloor(**kw)
        self.addCleanup(floor.close)
        patch = mock.patch.dict(os.environ, {'HXU_LINK_PIPE': floor.name, 'HX_UNBOUND_FLOOR': str(TOOLS)})
        patch.start()
        self.addCleanup(patch.stop)
        return floor

    def status(self):
        return floor_send.run_tool('status', None, self.record, settings=self.settings, timeout=60, link='pipe',
                                   command=floor_send.status_command(self.record, self.settings))

    def test_a_reading_through_the_bridge(self):
        floor = self.floor()
        event = self.status()
        self.assertEqual((event.get('event'), event.get('link')), ('status', 'bridge'), event)
        # (the identify query first; with an empty manifest the tools read the eMMC too, by the peek: only the commands
        # the bridge port is for, hx-unbound-floor hx_ctl.BRIDGE_COMMANDS)
        self.assertEqual(floor.commands[0], 0x4F)
        self.assertLessEqual(set(floor.commands), {0x16, 0x17, 0x4F, 0x50, 0x52})
        seen = floor_send.seen_from_status(event)
        self.assertTrue(seen['ok'])

    def test_a_floor_without_the_bridge_port_is_said_and_the_window_asks(self):
        self.floor(bridge_port=False)
        event = self.status()
        self.assertEqual((event.get('event'), event.get('why'), event.get('link')), ('error', 'no-bridge-port', 'bridge'), event)
        self.assertNotIn('busy', event)
        self.assertEqual(floor_send.seen_from_status(event)['why'], 'no-bridge-port')
        window = self.window()
        self.assertEqual(window.after_bridge(event), 'ask')
        self.assertEqual(window.events.get_nowait(), {'event': 'no-bridge', 'why': 'no-bridge-port'})

    def test_no_pipe_is_bridge_gone_never_usb(self):
        name = r'\\.\pipe\hx-unbound-test-none-%d' % os.getpid() if os.name == 'nt' else str(self.folder / 'none.sock')
        with mock.patch.dict(os.environ, {'HXU_LINK_PIPE': name, 'HX_UNBOUND_FLOOR': str(TOOLS)}):
            event = self.status()
        self.assertEqual((event.get('event'), event.get('why')), ('error', 'bridge-gone'), event)

    def window(self, check=False):
        loader = SourceFileLoader('floor_send_window', str(ROOT / 'floor_send_window.pyw'))
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader('floor_send_window', loader))
        loader.exec_module(module)
        window = module.Window.__new__(module.Window)
        window.args = type('Args', (), {'store': str(self.folder / 'store.json'), 'record': str(self.record),
                                        'relaunch': '[]', 'apply': check, 'check': check, 'bridge': True})()
        window.events = queue.Queue()
        window.running = True
        window.apply, window.check, window.bridge = check, check, True
        window.reopen, window.faster = None, False
        return window

    def test_check_the_floor_again_through_the_bridge_keeps_the_reading(self):
        self.floor()
        window = self.window(check=True)
        with mock.patch.object(floor_send, '_settings', return_value=self.settings), \
                mock.patch.object(floor_send, 'close_hx_edit') as close:
            window.work()
        close.assert_not_called()                               # (HX Edit stays open)
        events = []
        while not window.events.empty():
            events.append(window.events.get())
        self.assertEqual(events[-1], {'event': 'finished', 'last': {'event': 'look', 'message': 'Your Floor was read.'}})
        seen = json.loads((self.folder / 'floor-seen.json').read_text(encoding='utf-8'))
        self.assertTrue(seen['ok'])


if __name__ == '__main__':
    unittest.main()
