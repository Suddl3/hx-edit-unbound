"""Mac slices 9-4 and 9-5: one amp, one number on the Mac (the .pyw's amps_view, amp_action and the v0.10.0 records'
numbers), and the snapshot jobs with Snapshot Edits as the rule knows it. Through the simulated store; only on a Floor
whose 0x4f says its store keeps every version. No HX Edit, no device."""
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

import floor_amps  # noqa: E402
import floor_store_live  # noqa: E402
import focus_view  # noqa: E402
import nam_library  # noqa: E402
import workbench_macos  # noqa: E402
from floor_store_live import LiveStore  # noqa: E402
from nam_library import Library  # noqa: E402
from test_amp_live import FULL_ONLY, NO_STORE, OLD  # noqa: E402
from test_floor_amps import FIRMWARE, convert, give  # noqa: E402
from test_floor_capture_store import FakeFloor  # noqa: E402
from test_floor_store_live import FakeScript  # noqa: E402
from test_floor_store_queue import add  # noqa: E402
from test_mac_floor_store import LAUNCHER, mac  # noqa: E402
from test_workbench_macos import FakeView  # noqa: E402


class OnAVersionFloor(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a = add(self.library, 1)
        give(self.library, self.a, 'light16', 'light14', gear='amp')
        for patcher in (mock.patch.object(nam_library, 'full_capable', lambda path: True),
                        mock.patch.object(floor_amps, 'default_convert', lambda library, i, v, timeout=None: convert()(i, v)),
                        mock.patch.dict(focus_view.STORE_CAPTURES)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.script = FakeScript(FakeFloor(versions=True))
        self.users = {'state': 'known', 'presets': [], 'beside': 0}

    def exports(self, name, *args):
        return {'floor_store_status': {'ready': True}, 'floor_store_pause': True,
                'floor_store_users': self.users}.get(name) if name != 'floor_store_request' else self.script(*args)

    def store(self, floor=FIRMWARE, live=True, installed=True):
        store, self.traces = mac(floor)
        if live:
            store.live = LiveStore(self.exports)
            if installed:
                store.live.note({'type': 'floorStoreLive', 'event': 'ready'})
        return store

    def act(self, store, *amp):
        said, told = [], []
        store.amp_action(*amp, self.library, said.append, lambda kind, data: told.append((kind, data)))
        for thread in threading.enumerate():
            if thread.name in ('amp-users', 'floor-store-queue'):
                thread.join(60)
        return said, told


class TheAmps(OnAVersionFloor):
    def test_other_floors_get_nothing_of_it(self):
        for floor in (None, OLD, FULL_ONLY, NO_STORE):
            store = self.store(floor)
            with mock.patch.object(floor_amps, 'migrate') as migrate:
                store.migrate_amps(self.library)
            migrate.assert_not_called()
            self.assertIsNone(store.amps_view(self.library), floor)
            self.assertIsNone(focus_view.STORE_CAPTURES['versions'])
            self.assertFalse(focus_view.STORE_CAPTURES['versionFloor'])
            self.assertEqual(self.act(store, 'ampSend', self.a, {'num': 5, 'variants': ['original'], 'replace': False}), ([], []))
        self.assertEqual(self.script.calls, 0)

    def test_the_view_and_the_rules_numbers_come_from_the_live_summary_else_the_starts(self):
        store = self.store()
        view = store.amps_view(self.library)
        self.assertIn(self.a, view['rows'])
        self.assertIsNone(focus_view.STORE_CAPTURES['versions'])                # (not read: no switch is let through)
        self.assertTrue(focus_view.STORE_CAPTURES['versionFloor'])
        seen = []
        with mock.patch.object(floor_amps, 'amps_view', lambda *a, **k: seen.append((a, k)) or {}):
            store.session = mock.Mock(summary='start', listed=['l'], amp_names={1: 'start', 2: 'two'})
            store.live = mock.Mock(summary=None, amp_names={1: 'live'})
            store.live.listing.return_value = (['live list'], 'live')
            with mock.patch.object(focus_view, 'set_version_captures') as told:
                store.amps_view(self.library)
                store.live.summary = 'live'
                store.amps_view(self.library)
                store.live = None
                store.amps_view(self.library)
        self.assertEqual([a[2] for a, _ in seen], ['start', 'live', 'start'])
        self.assertEqual([a[3] for a, _ in seen], [['live list'], ['live list'], ['l']])
        self.assertEqual([k['names'] for _, k in seen], [{1: 'live', 2: 'two'}] * 2 + [{1: 'start', 2: 'two'}])
        self.assertEqual(told.call_args_list, [call for summary in ('start', 'live', 'start')
                                               for call in (mock.call(None), mock.call(summary, version_floor=True))])

    def test_a_fault_leaves_the_page_without_amps(self):
        store = self.store()
        with mock.patch.object(floor_amps, 'amps_view', side_effect=ValueError('x')), \
                mock.patch.object(floor_amps, 'migrate', side_effect=ValueError('x')):
            self.assertIsNone(store.amps_view(self.library))
            store.migrate_amps(self.library)
        self.assertEqual([line['event'] for line in self.traces], ['view-failed', 'migrate-failed'])

    def test_send_then_who_plays_it_then_take_off(self):
        store = self.store()
        said, told = self.act(store, 'ampSend', self.a, {'num': 5, 'variants': ['original', 'light16'], 'replace': False})
        self.assertEqual(said[-1], 'Sent to the Floor: number 5')
        self.assertEqual((told[-1][0], told[-1][1]['id'], told[-1][1]['ok']), ('ampDone', self.a, True))
        self.assertEqual(sorted(self.script.floor.region), [(5, 1), (5, 2)])
        store.amps_view(self.library)
        self.assertIn(5, focus_view.STORE_CAPTURES['versions'])                  # (the Version row's numbers)
        self.users = {'state': 'known', 'presets': ['01A Clean'], 'beside': 0}
        self.assertEqual(self.act(store, 'ampUsers', None, {'num': 5})[1],
                         [('ampUsers', {'num': 5, 'state': 'known', 'presets': ['01A Clean']})])
        said, told = self.act(store, 'ampOff', self.a, {})                       # (a preset plays it: refused)
        self.assertFalse(told[-1][1]['ok'])
        self.assertTrue(self.script.floor.region)
        self.users = {'state': 'known', 'presets': [], 'beside': 0}
        self.assertTrue(self.act(store, 'ampOff', self.a, {})[1][-1][1]['ok'])
        self.assertFalse(self.script.floor.region)

    def test_without_the_link_it_waits_for_the_close(self):
        for store in (self.store(live=False), self.store(installed=False)):
            said, told = self.act(store, 'ampSend', self.a, {'num': 5, 'variants': ['original'], 'replace': False})
            self.assertEqual(said, [floor_store_live.AMP_WAITING])
            self.assertTrue(told[-1][1]['queued'])
            self.assertTrue(floor_amps.amp_queue(self.library))
            self.assertEqual(self.act(store, 'ampUsers', None, {'num': 5})[1], [('ampUsers', {'num': 5, 'state': 'unknown', 'presets': []})])
            self.act(store, 'ampCancel', self.a, {})
            self.assertEqual(floor_amps.amp_queue(self.library), [])
        self.assertEqual(self.script.calls, 0)


class TheWorkbench(OnAVersionFloor):
    def layouts(self, store):
        view = FakeView()
        layouts = workbench_macos.MacLayouts(lambda *a: None, view, FakeView(), trace=lambda line: None, load_settings=dict,
                                             save_setting=lambda *a: None, sleep=lambda _: None, run_apart=lambda run: run())
        layouts.store = store
        return layouts, view

    def test_the_page_gets_the_amps_and_its_asks_go_to_the_store(self):
        store = self.store()
        store.amp_action = mock.Mock()
        layouts, view = self.layouts(store)
        with mock.patch.object(floor_amps, 'migrate', wraps=floor_amps.migrate) as migrate:
            layouts.attach_library(self.library)
        migrate.assert_called_once_with(self.library)
        self.assertIn(self.a, [c for c in view.calls if c[0] == 'show_library'][-1][1]['amps']['rows'])
        ask = {'do': 'ampSend', 'id': self.a, 'value': {'num': 5, 'variants': ['original'], 'replace': False}}
        layouts.workbench_action('library', ask)                                 # (the Workbench is not shown)
        store.amp_action.assert_not_called()
        layouts.menu('workbench')
        layouts.workbench_action('library', ask)
        layouts.workbench_action('library', {**ask, 'value': {'num': 0}})        # (not one checked_amp lets through)
        layouts.workbench_action('library', {'do': 'ampUsers', 'value': {'num': 5}})
        self.assertEqual([c.args[:4] for c in store.amp_action.call_args_list],
                         [('ampSend', self.a, ask['value'], self.library), ('ampUsers', None, {'num': 5}, self.library)])

    def test_a_snapshot_job_goes_to_the_script_only_as_its_check_leaves_it(self):
        # (slice 9-5: focus_view.FocusView.checked_snap_job, then focus_view.js runs it, as on Windows)
        posted = []
        layouts, view = self.layouts(None)
        layouts.post = lambda kind, payload: posted.append((kind, payload))
        job = {'dsp': 0, 'id': 'block1', 'token': 'sa1-1', 'steps': [{'snapshot': 4, 'values': {'Index': 5}}], 'back': False}
        layouts.workbench_action('snapJob', job)                                 # (the Workbench is not shown)
        layouts.menu('workbench')
        layouts.workbench_action('snapJob', 'bad')
        layouts.workbench_action('snapJob', job)
        self.assertEqual([p for k, p in posted if k == 'focusCommand'], [{'action': 'snap_job', 'value': job}])

    def test_another_floors_page_is_as_before(self):
        layouts, view = self.layouts(self.store(OLD))
        layouts.attach_library(self.library)
        self.assertNotIn('amps', [c for c in view.calls if c[0] == 'show_library'][-1][1])


if __name__ == '__main__':
    unittest.main()
