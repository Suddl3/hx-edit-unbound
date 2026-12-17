"""Mac phase 1, slice 6-1: the slot check's host on macOS (floor_host_macos.py). What the Windows launcher's navigation
mode gives nam_view.js and the slot check (start-hx-edit-nam.pyw run_editor): Floor memory read at launch and kept from
the view's messages, the library's payload metadata, the slot check's config, and NavigationHost on IOKit's connection
watch. No Frida, no HX Edit: the script and the watch are stand-ins."""

import json
from pathlib import Path
import sys
from threading import Event
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from floor_host_macos import MacFloorHost, SLOT_CHECK_CONFIG  # noqa: E402
from floor_memory import FloorMemory  # noqa: E402
from nam_library import Library  # noqa: E402

CONTENT = 'a' * 64


class TheHost(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.folder = tempfile.TemporaryDirectory()
        root = Path(self.folder.name)
        self.library = Library(root / 'NAM Library')
        memory = FloorMemory(self.library.folder)
        memory.receive({'type': 'slotMemory', 'slot': 9, 'name': 'Clean 9', 'contentId': CONTENT})
        memory.receive({'type': 'presetUsage', 'setlist': 2, 'preset': 1, 'slots': [3]})
        self.workspace = root / 'work'
        self.workspace.mkdir()
        self.lines = []
        self.host = MacFloorHost(self.workspace, library=self.library, record=self.lines.append,
                                 watch_factory=Mock())

    def tearDown(self):
        self.host.close()
        self.folder.cleanup()

    def test_the_view_gets_what_it_reads_from_floor_memory(self):
        options = self.host.view_options()
        self.assertIs(options['nativeDiscovery'], True)
        self.assertEqual(options['rememberedSlots'], FloorMemory(self.library.folder).slots())
        self.assertTrue(options['rememberedSlots'])
        self.assertEqual(options['presetUsage'], FloorMemory(self.library.folder).presets())
        self.assertIn('favoriteSlots', options)
        self.assertEqual(options['payloadMetadata'], self.library.payload_metadata())
        json.dumps(options)                                  # (composed into the script as JSON)

    def test_the_tone_side_gets_the_previews_floor_memory_knows(self):
        # (slice 2-2: a preview of ours found in User IR 128 is replaced without asking, tone_view.js ownPreviews)
        self.assertEqual(self.host.tone_options(), {'ownPreviews': [], 'leftoverPreview': None})
        self.assertTrue(self.host.receive({'type': 'previewOwned', 'name': 'Tone a1b2c3'}))
        again = MacFloorHost(self.workspace, library=self.library, record=self.lines.append, watch_factory=Mock())
        self.assertEqual(again.tone_options()['ownPreviews'], ['Tone a1b2c3'])
        self.assertNotIn('ownPreviews', self.host.view_options())   # (the tone side's, not the view's)
        json.dumps(again.tone_options())

    def test_the_tone_side_gets_the_leftover_preview_floor_memory_keeps(self):
        # (slice 2-3: a preview left on a block by a quit or crash, put back at the next launch; tone_view.js
        # leftoverPreview from the .pyw)
        record = {'dsp': 0, 'block': 'block3', 'originalSlot': 3, 'name': 'Tone a1b2c3'}
        self.assertTrue(self.host.receive({'type': 'tonePreviewState', 'state': record}))
        again = MacFloorHost(self.workspace, library=self.library, record=self.lines.append, watch_factory=Mock())
        self.assertEqual(again.tone_options()['leftoverPreview'], record)
        self.assertIn('Tone a1b2c3', again.tone_options()['ownPreviews'])   # (the record's name is ours too)
        self.assertTrue(again.receive({'type': 'tonePreviewState', 'state': None}))
        third = MacFloorHost(self.workspace, library=self.library, record=self.lines.append, watch_factory=Mock())
        self.assertIsNone(third.tone_options()['leftoverPreview'])
        self.assertNotIn('leftoverPreview', self.host.view_options())   # (the tone side's, not the view's)
        json.dumps(again.tone_options())

    def test_the_slot_check_is_the_windows_navigation_config(self):
        config = self.host.slot_check_config()
        self.assertEqual({key: config[key] for key in SLOT_CHECK_CONFIG}, SLOT_CHECK_CONFIG)
        self.assertEqual(SLOT_CHECK_CONFIG, {'repeat': True, 'automatic': True, 'requireHostMonitor': True})
        self.assertRegex(config['request'], r'^[0-9a-f]{32}$')
        self.assertNotEqual(config['request'], self.host.slot_check_config()['request'])

    def test_the_host_runs_on_the_mac_watch_with_tone_events(self):
        script, detached = Mock(), Event()
        self.host.attach(script, detached)
        factory = self.host.watch_factory
        self.assertEqual(factory.call_count, 1)
        import device_watch_macos
        self.assertIs(factory.call_args.kwargs['presence'], device_watch_macos.floor_presence)
        self.host.navigation.connection_changed({'generation': 1, 'ready': True, 'present': True})
        # (slice 2-4: tone_macos.js holds a preview when the Floor's connection changes)
        self.assertEqual([call.args[0]['type'] for call in script.post.call_args_list], ['toneDeviceChange', 'hostDeviceChange'])
        factory.return_value.start.return_value = True
        self.assertTrue(self.host.start())

    def test_messages_reach_floor_memory_and_the_host(self):
        script = Mock()
        self.host.attach(script, Event())
        self.assertTrue(self.host.receive({'type': 'favoriteSlot', 'name': 'Clean', 'slot': 9}))
        self.assertTrue(self.host.receive({'type': 'slotMemory', 'slot': 11, 'name': 'Lead', 'contentId': 'b' * 64}))
        self.assertEqual(FloorMemory(self.library.folder).favorites(), {'Clean': 9})
        self.assertIn(11, [entry[0] if isinstance(entry, (list, tuple)) else entry.get('slot')
                           for entry in FloorMemory(self.library.folder).slots()])
        inventory = {'type': 'floorInventory', 'epoch': 2, 'state': 'verified', 'entries': [[9, CONTENT]]}
        self.assertTrue(self.host.receive(inventory))
        self.assertIn({'type': 'floorInventory', 'epoch': 2, 'state': 'verified', 'verifiedSlots': 1}, self.lines)
        self.host.navigation.service = Mock()
        self.host.receive({'type': 'automaticSlotPrepare', 'token': '1:1'})
        self.host.navigation.service.prepare.assert_called_once()
        self.assertEqual(script.post.call_args.args[0]['type'], 'automaticSlotPrepared')

    def test_what_is_traced_keeps_structure_only(self):
        self.host.attach(Mock(), Event())
        for kind in ('automaticSlotStatus', 'floorInventoryPresentation', 'libraryConnectionGuard',
                     'librarySlotEvidenceResult'):
            self.host.receive({'type': kind, 'state': 'x', 'name': 'Clean', 'path': '/Volumes/Work/a.wav'})
        self.host.receive({'type': 'irExportObservation', 'stage': 'invalidated', 'reason': 'r', 'slot': 9,
                           'path': '/Volumes/Work/a.wav', 'name': 'Clean'})
        self.assertTrue(self.lines)
        for line in self.lines:
            self.assertNotIn('name', line)
            self.assertNotIn('path', line)
        self.assertIn({'type': 'slotVerificationEvent', 'stage': 'invalidated', 'reason': 'r', 'slot': 9}, self.lines)

    def test_a_failing_handler_is_logged_not_raised(self):
        self.host.attach(Mock(), Event())
        self.host.memory = Mock()
        self.host.memory.receive.side_effect = OSError('disk full')
        self.assertTrue(self.host.receive({'type': 'favoriteSlot', 'name': 'Clean', 'slot': 9}))
        self.assertTrue(any(line.get('event') == 'floor-host-failed' for line in self.lines))

    def test_other_messages_are_not_its(self):
        self.host.attach(Mock(), Event())
        for kind in ('ready', 'convert', 'toneStart', 'sidebarWidth', 'toneTrace'):
            self.assertFalse(self.host.receive({'type': kind}), kind)


if __name__ == '__main__':
    unittest.main()
