"""One amp, one number, stage 3: the live sender (floor_store_live: LiveTransport's check, AmpSender) and the launcher's
part (workbench.checked_amp, library_view's amps). Through a fake HX Edit script over the simulated store; with every
firmware that exists today nothing new is sent or shown. No device, no HX Edit."""
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

import floor_amps
import floor_capture_store as fcs
from floor_capture_store import P, StoreClient, TransportError
from floor_firmware import FloorFirmware
import floor_store_live as live
from floor_store_live import AmpSender, LiveStore, LiveTransport
import nam_library
from nam_library import Library
import workbench

from test_amp_store_sim import begin  # noqa: F401  (the simulated store's own tests run with these)
from test_floor_amps import AMPS, FIRMWARE, V010, Cable, convert, give
from test_floor_capture_store import STORE, FakeFloor
from test_floor_store_live import FakeScript
from test_floor_store_queue import add

OLD = FloorFirmware(store=V010, full=True, engine=True, source='floor', pedal=True, lite16=True, lite14=True)
FULL_ONLY = FloorFirmware(store=STORE, full=True, engine=True, source='floor')
NO_STORE = FloorFirmware(source='floor', pedal=True, lite16=True, lite14=True)


class TransportTests(unittest.TestCase):
    def test_the_regions_requests_go_through_only_on_a_version_floor(self):
        for versions in (False, True):
            script = FakeScript(FakeFloor(versions=True))
            transport = LiveTransport(script, versions=versions)
            client = StoreClient(transport, AMPS, token=iter(range(1, 100)).__next__)
            self.assertEqual(client.summary().ok, versions)
            raw, meta = convert()('a' * 64, 'original')
            self.assertEqual(client.upload_version(raw, meta, 5, 0x1234).ok, versions)
            self.assertEqual(bool(script.floor.region), versions)
            if not versions:
                self.assertFalse(any(op in ('SUMMARY', 'BEGIN') for op in script.floor.ops()))

    def test_a_region_key_slipped_into_an_old_request_is_refused_before_hx_edit(self):
        script = FakeScript(FakeFloor())
        transport = LiveTransport(script)
        for body in ({P['op']: fcs.OP['LIST'], P['places']: 1}, {P['op']: fcs.OP['BEGIN'], P['amp']: 3},
                     {P['op']: fcs.OP['DELETE'], P['place']: 2}, {P['op']: fcs.OP['SUMMARY']}):
            with self.assertRaises(TransportError):
                transport.request(0x13, body)
        self.assertEqual(script.calls, 0)
        self.assertIsNone(transport.broken)

    def test_the_live_store_makes_a_version_transport_only_for_a_version_floor(self):
        made = []
        store = LiveStore(lambda *a: None, transport_factory=lambda progress, versions=False: made.append(versions))
        for firmware in (FIRMWARE, OLD, FULL_ONLY, NO_STORE):
            store._transport(None, firmware)
        self.assertEqual(made, [True, False, False, False])

    def test_the_one_upload_budget_is_unchanged(self):
        self.assertEqual((live.LIVE_UPLOAD, round(live.LIVE_WATCHDOG, 1)), (8.0, 34.0))


class AmpSenderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.library = Library(Path(folder.name, 'lib'))
        self.a, self.b = add(self.library, 1), add(self.library, 2)
        give(self.library, self.a, 'light16', 'light14', gear='amp')
        patcher = patch.object(nam_library, 'full_capable', lambda path: True)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch.object(floor_amps, 'default_convert', lambda library, i, v, timeout=None: convert()(i, v))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.floor = FakeFloor(versions=True)
        self.script = FakeScript(self.floor)
        self.users, self.asked, self.runs = {'state': 'known', 'presets': [], 'beside': 0}, [], []

    def exports(self, name, *args):
        if name == 'floor_store_status':
            return {'ready': True}
        if name == 'floor_store_pause':
            return True
        if name == 'floor_store_users':
            self.asked.append(args)
            return self.users
        return self.script(*args)

    def sender(self):
        store = LiveStore(self.exports)
        store.note({'type': 'floorStoreLive', 'event': 'ready'})
        real = store.run

        def run(*args, **kw):
            self.runs.append((kw.get('only'), kw.get('watchdog')))
            return real(*args, **kw)
        store.run = run
        return AmpSender(store), store

    def click(self, request, identity=None, firmware=FIRMWARE):
        said = []
        sender, store = self.sender()
        thread = sender.click(self.library, identity or self.a, request, firmware, said.append)
        thread.join(60)
        self.assertFalse(thread.is_alive())
        self.assertEqual(thread.name, 'floor-store-queue')                   # (the close waits for it, as for a click)
        return said[-1], store

    def test_one_session_per_version_each_with_the_one_upload_watchdog(self):
        words, store = self.click({'do': 'send', 'num': 5, 'variants': ['original', 'light16', 'full']})
        self.assertEqual(words, 'Sent to the Floor: number 5')
        self.assertEqual([only for only, _ in self.runs],
                         [floor_amps.step_id(self.a, v) for v in ('original', 'light16', 'full')])
        self.assertEqual({watchdog for _, watchdog in self.runs}, {live.LIVE_WATCHDOG})
        self.assertEqual((sorted(self.floor.region), sorted(self.floor.files)), ([(5, 1), (5, 2)], [5]))
        self.assertEqual(floor_amps.amp_queue(self.library), [])
        self.assertIsNotNone(store.summary)
        self.assertIsNone(self.library.progress_of(floor_amps.step_id(self.a, 'live')))

    def test_stopped_partway_keeps_what_arrived_and_says_why_on_the_rest(self):
        self.floor = Cable(after=10 ** 6)
        self.script = FakeScript(self.floor)
        sender, store = self.sender()
        real = store.run

        def run(*args, **kw):
            if kw.get('only', '').endswith(':light14'):
                self.floor.after = len(self.floor.log) + 6           # (the cable goes during Lite 14)
            return real(*args, **kw)
        store.run = run
        said = []
        thread = sender.click(self.library, self.a, {'do': 'send', 'num': 9, 'variants': ['original', 'light14', 'full']},
                              FIRMWARE, said.append)
        thread.join(60)
        record = self.library.amp_record(self.a)
        states = {v: r['state'] for v, r in record['versions'].items()}
        self.assertEqual(states, {'original': 'on-floor', 'light14': 'failed', 'full': 'failed'})
        self.assertIn('stopped answering', record['versions']['light14']['message'])
        self.assertEqual(record['todo'], {})                                # (nothing goes later by itself)
        self.assertEqual(sorted(self.floor.region), [(9, 1)])
        self.assertTrue(said[-1].startswith(live.LIVE_NOT_SENT))
        view = floor_amps.amps_view(self.library, FIRMWARE)['rows'][self.a]['versions']
        self.assertEqual((view['light14']['words'], view['full']['words']), ('Did not arrive', 'Did not arrive'))

    def test_take_off_is_refused_while_a_preset_plays_the_number_and_names_it(self):
        self.click({'do': 'send', 'num': 5, 'variants': ['original']})
        self.users = {'state': 'known', 'presets': ['031 Clean Verse', '044 Jangle Pop'], 'beside': 0}
        before = list(self.floor.log)
        words, _ = self.click({'do': 'off'})
        self.assertEqual(words, live.AMP_USED.format(n=5, who='031 Clean Verse, 044 Jangle Pop'))
        self.assertEqual(self.floor.log, before)
        self.assertIn((5, 1), self.floor.region)
        self.users = {'state': 'known', 'presets': [], 'beside': 0}
        words, _ = self.click({'do': 'off'})
        self.assertEqual(words, 'Taken off the Floor: number 5')
        self.assertEqual(self.floor.region, {})

    def test_a_full_at_another_number_stays_there_while_a_preset_plays_it(self):
        self.click({'do': 'send', 'num': 5, 'variants': ['original']})
        self.floor.put_file(40, bytes.fromhex(self.a)[:16], 'full')
        self.library.reconcile_floor_list(StoreClient(self.floor, AMPS, time_cap=None).list().data)
        self.users, self.asked = {'state': 'known', 'presets': ['031 Clean Verse'], 'beside': 0}, []
        stays = live.AMP_FULL_STAYS.format(n=40, why=live.AMP_USED.format(n=40, who='031 Clean Verse'))
        words, _ = self.click({'do': 'send', 'num': 5, 'variants': ['full']})
        self.assertEqual((words, self.asked), (stays, [(40, 'full')]))
        words, _ = self.click({'do': 'send', 'num': 5, 'variants': ['light16', 'full']})     # (the rest goes)
        self.assertEqual(words, 'Sent to the Floor: number 5. ' + stays)
        self.assertEqual((sorted(self.floor.region), sorted(self.floor.files)), ([(5, 1), (5, 2)], [40]))
        self.users = {'state': 'known', 'presets': [], 'beside': 0}
        words, _ = self.click({'do': 'send', 'num': 5, 'variants': ['full']})
        self.assertEqual((words, sorted(self.floor.files)), ('Sent to the Floor: number 5', [5]))

    def test_a_replace_with_only_a_full_that_has_to_stay_takes_nothing_off(self):
        self.click({'do': 'send', 'num': 7, 'variants': ['original']}, self.b)
        self.floor.put_file(40, bytes.fromhex(self.a)[:16], 'full')
        self.library.reconcile_floor_list(StoreClient(self.floor, AMPS, time_cap=None).list().data)
        self.library.change_amp(self.a, lambda record: {'num': 7, 'versions': {}, 'todo': {}})
        self.users = {'state': 'known', 'presets': ['031 Clean Verse'], 'beside': 0}
        words, _ = self.click({'do': 'send', 'num': 7, 'variants': ['full'], 'replace': True})
        self.assertEqual(words, live.AMP_FULL_STAYS.format(n=40, why=live.AMP_USED.format(n=40, who='031 Clean Verse')))
        self.assertEqual((sorted(self.floor.region), sorted(self.floor.files)), ([(7, 1)], [40]))

    def test_the_page_drawn_last_knows_every_version_just_sent(self):
        for variants in (['original', 'full'], ['original', 'light16']):
            sender, store = self.sender()
            drawn = []
            self.library.subscribe(lambda: drawn.append(floor_amps.amps_view(
                self.library, FIRMWARE, store.summary, store.listed)['held'].get('5')))
            sender.click(self.library, self.a, {'do': 'send', 'num': 5, 'variants': variants}, FIRMWARE, lambda words: None).join(60)
            self.assertTrue(set(variants) <= set(drawn[-1]), (variants, drawn[-1]))

    def test_change_number_is_refused_too_while_a_preset_plays_it(self):
        self.click({'do': 'send', 'num': 5, 'variants': ['original']})
        self.users = {'state': 'unknown', 'reason': 'no-header'}
        words, _ = self.click({'do': 'move', 'num': 6})
        self.assertIn('Could not tell', words)
        self.assertIn((5, 1), self.floor.region)

    def test_the_dialog_learns_who_plays_a_number(self):
        sender, _ = self.sender()
        self.users = {'state': 'known', 'presets': ['031 Clean Verse'], 'beside': 1}
        self.assertEqual(sender.users(7, FIRMWARE), {'state': 'known', 'presets': ['the loaded preset', '031 Clean Verse']})
        self.assertTrue(all(args[0] == 7 for args in self.asked))

    def test_replace_through_hx_edit(self):
        floor_amps.queue_send(self.library, self.b, 7, ['original'])
        client = StoreClient(self.floor, AMPS, time_cap=None)
        for item in floor_amps.amp_queue(self.library):
            floor_amps.run_step(client, self.library, item, convert=convert())
        words, _ = self.click({'do': 'send', 'num': 7, 'variants': ['original', 'full'], 'replace': True})
        self.assertEqual(words, 'Sent to the Floor: number 7')
        self.assertEqual({f['amp'] for f in self.floor.region.values()}, {floor_amps.amp_id(self.a)})
        self.assertIsNone(self.library.amp_record(self.b))

    def test_todays_firmware_gets_nothing(self):
        for firmware in (OLD, FULL_ONLY, NO_STORE):
            self.runs, self.asked = [], []
            words, _ = self.click({'do': 'send', 'num': 5, 'variants': ['original']}, firmware=firmware)
            self.assertEqual(words, fcs.NO_VERSIONS_MESSAGE)
            self.assertEqual((self.runs, self.asked, self.script.calls), ([], [], 0))
            self.assertIsNone(self.library.amp_record(self.a))


class PageMessageTests(unittest.TestCase):
    def setUp(self):
        self.entries = {'a' * 64: {}, 'b' * 64: {}}

    def test_the_amp_messages_are_checked(self):
        a = 'a' * 64
        good = [({'do': 'ampSend', 'id': a, 'value': {'num': 5, 'variants': ['original', 'full'], 'replace': False}},
                 ('ampSend', a, {'num': 5, 'variants': ['original', 'full'], 'replace': False})),
                ({'do': 'ampSend', 'id': a, 'value': {'num': 7, 'variants': [], 'replace': True}},
                 ('ampSend', a, {'num': 7, 'variants': [], 'replace': True})),
                ({'do': 'ampOff', 'id': a}, ('ampOff', a, {})),
                ({'do': 'ampMove', 'id': a, 'value': {'num': 9}}, ('ampMove', a, {'num': 9, 'replace': False})),
                ({'do': 'ampUsers', 'value': {'num': 128}}, ('ampUsers', None, {'num': 128}))]
        for value, wanted in good:
            self.assertEqual(workbench.checked_amp(value, self.entries), wanted)
        bad = [{'do': 'ampSend', 'id': 'c' * 64, 'value': {'num': 5, 'variants': ['original']}},
               {'do': 'ampSend', 'id': a, 'value': {'num': 0, 'variants': ['original']}},
               {'do': 'ampSend', 'id': a, 'value': {'num': 129, 'variants': ['original']}},
               {'do': 'ampSend', 'id': a, 'value': {'num': True, 'variants': ['original']}},
               {'do': 'ampSend', 'id': a, 'value': {'num': 5, 'variants': ['original', 'original']}},
               {'do': 'ampSend', 'id': a, 'value': {'num': 5, 'variants': ['tone']}},
               {'do': 'ampSend', 'id': a, 'value': {'num': 5, 'variants': []}},
               {'do': 'ampSend', 'id': a, 'value': {'num': 5, 'variants': ['original'], 'replace': 'yes'}},
               {'do': 'ampUsers', 'value': {'num': '5'}}, {'do': 'storeSend', 'id': a}, 'ampSend', None]
        for value in bad:
            self.assertIsNone(workbench.checked_amp(value, self.entries), value)

    def test_the_library_message_is_unchanged_without_amps(self):
        class Lib:
            pictures = None

            def entries(self):
                return {}
        plain = workbench.library_view(Lib())
        self.assertEqual(workbench.library_view(Lib(), amps=None), plain)
        self.assertNotIn('amps', plain)
        self.assertEqual(workbench.library_view(Lib(), amps={'shown': True})['amps'], {'shown': True, 'nextFree': 1})

    def test_the_launcher_asks_for_amps_only_on_a_version_floor(self):
        source = Path(workbench.__file__).with_name('start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        views = re.findall(r'library_(?:view|now)\(library, [^\n]*', source)
        self.assertTrue(views)
        self.assertTrue(all('amps=amps_view()' in line for line in views), views)
        body = source[source.index('    def amps_view():'):source.index('    memory = None')]
        self.assertIn('if library is None or not floor_firmware.version_store(FLOOR_SEEN):\n                return None', body)
        handler = source[source.index('            def amp_action('):source.index('            def workbench_action(')]
        self.assertIn('if not floor_firmware.version_store(FLOOR_SEEN):\n                    return', handler)
        self.assertIn('if floor_firmware.version_store(FLOOR_SEEN):\n                import floor_amps', source)


if __name__ == '__main__':
    unittest.main()
