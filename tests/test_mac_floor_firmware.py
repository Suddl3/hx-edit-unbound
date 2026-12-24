"""Mac phase 4, slice 4-1: the Floor's firmware asked at launch (floor_firmware_macos.py). The Windows launcher asks the
Floor which NAM blocks it has (floor_firmware.detect, editor command 0x4f) before HX Edit takes the USB link, and gives
TonePreview the blocks and loads; the Mac asks the same question through the libusb link its profile scan uses
(nam_inventory_macos.UsbLink). No USB, no HX Edit: the device and pyusb are stand-ins."""

from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

import floor_firmware  # noqa: E402
from floor_firmware import FloorFirmware  # noqa: E402
import floor_firmware_macos as mac  # noqa: E402


def fake_usb(devices, backend=object()):
    """pyusb's modules as floor_firmware_macos imports them, with these devices on the bus."""
    disposed, claimed = [], []
    core = SimpleNamespace(find=lambda **kw: [d for d in devices if d.idVendor == kw['idVendor']])
    libusb1 = SimpleNamespace(get_backend=lambda find_library: backend)
    util = SimpleNamespace(claim_interface=lambda d, i: claimed.append((d, i)),
                           dispose_resources=lambda d: disposed.append(d))
    usb = SimpleNamespace(core=core, util=util, backend=SimpleNamespace(libusb1=libusb1))
    modules = {'usb': usb, 'usb.core': core, 'usb.util': util, 'usb.backend': usb.backend,
               'usb.backend.libusb1': libusb1}
    return modules, claimed, disposed


def device(product=0x4248, vendor=0x0E41):
    return SimpleNamespace(idVendor=vendor, idProduct=product)


class FindingTheFloor(unittest.TestCase):
    def find(self, devices, backend=object()):
        modules, _, _ = fake_usb(devices, backend)
        with patch.dict(sys.modules, modules):
            return mac.find_floor('/x/libusb-1.0.0.dylib')

    def test_the_one_helix_is_found(self):
        floor = device()
        self.assertIs(self.find([device(0x1234, 0x05AC), floor]), floor)

    def test_none_two_or_an_unknown_line6_product_is_none(self):
        self.assertIsNone(self.find([]))
        self.assertIsNone(self.find([device(), device(0x424A)]))
        self.assertIsNone(self.find([device(0x4250)]))

    def test_no_libusb_backend_is_none(self):
        self.assertIsNone(self.find([device()], backend=None))


class TheLink(unittest.TestCase):
    def test_the_editor_interface_is_claimed_and_always_let_go(self):
        floor = device()
        modules, claimed, disposed = fake_usb([floor])
        link = MagicMock()
        with patch.dict(sys.modules, modules), patch('nam_inventory_macos.UsbLink', return_value=link) as made:
            with mac.open_link(floor) as opened:
                self.assertIs(opened, link)
                self.assertEqual(claimed, [(floor, 0)])
                self.assertEqual(disposed, [])
            made.assert_called_once_with(floor)
            self.assertEqual(disposed, [floor])
            with self.assertRaises(RuntimeError):
                with mac.open_link(floor):
                    raise RuntimeError('the request failed')
            self.assertEqual(disposed, [floor, floor])

    def test_an_unexpected_interface_is_let_go_too(self):
        floor = device()
        modules, claimed, disposed = fake_usb([floor])
        with patch.dict(sys.modules, modules), patch('nam_inventory_macos.UsbLink', side_effect=OSError('endpoints')):
            with self.assertRaises(OSError):
                with mac.open_link(floor):
                    pass
        self.assertEqual((claimed, disposed), ([], [floor]))


class Asking(unittest.TestCase):
    def test_the_shared_question_gets_the_mac_link(self):
        seen = {}

        def ask_floor(tools, *, find, opener):
            seen.update(tools=tools, find=find, opener=opener)
            return 'answer'
        with patch.object(mac, 'find_floor', return_value='floor') as find:
            self.assertEqual(mac.ask('/tools', '/x/libusb', ask_floor=ask_floor), 'answer')
            self.assertEqual(seen['find'](), 'floor')
        find.assert_called_once_with('/x/libusb')
        self.assertEqual((seen['tools'], seen['opener']), ('/tools', mac.open_link))

    def test_detect_is_the_shared_one_with_the_mac_question(self):
        answer = FloorFirmware(nam_cost=3250, pedal=True, source='floor')
        with patch.object(mac, 'ask', return_value=answer) as ask, \
                patch('nam_catalog.save_setting') as save:
            got = mac.detect('/tools', '/x/libusb', settings={})
        self.assertEqual(got, answer)
        ask.assert_called_once_with('/tools', '/x/libusb')
        # (remembered as on Windows: floorFirmwareSeen, and since main's capture store whether it had one, floorStoreSeen)
        self.assertEqual([call.args[0] for call in save.call_args_list], ['floorFirmwareSeen', 'floorStoreSeen'])

    def test_no_answer_falls_back_as_on_windows(self):
        with patch.object(mac, 'ask', return_value=None):
            got = mac.detect('/tools', '/x/libusb', settings={'floorFirmwareSeen': {'namCost': 3250}})
            self.assertEqual((got.nam_cost, got.source), (3250, 'remembered'))
            self.assertEqual(mac.detect('/tools', '/x/libusb', settings={}).source, 'assumed')

    def test_asking_can_be_off(self):
        with patch.object(mac, 'ask') as ask:
            got = mac.detect('/tools', '/x/libusb', settings={'floorFirmwareAsk': False})
        ask.assert_not_called()
        self.assertEqual(got.source, 'assumed')

    def test_detect_never_raises(self):
        with patch.object(mac, 'ask', side_effect=RuntimeError('boom')):
            self.assertEqual(mac.detect('/tools', '/x/libusb', settings={}).source, 'assumed')

    def test_a_real_failure_inside_the_question_is_no_answer(self):
        # (the shared ask_floor turns any failure into None: pyusb missing, the Floor busy, a timeout)
        with patch.object(mac, 'find_floor', side_effect=ImportError('No module named usb')):
            self.assertIsNone(mac.ask(str(ROOT), '/x/libusb'))


class WhatTonePreviewGets(unittest.TestCase):
    ALL = {floor_firmware.NAM_SYMBOL: 36.0, floor_firmware.PEDAL_SYMBOL: 7.5,
           floor_firmware.LITE16_SYMBOL: 28.0, floor_firmware.LITE14_SYMBOL: 25.75}

    def options(self, firmware, loads):
        return mac.preview_options(firmware, Path('/copy/Resources'), model_loads=lambda resources: loads)

    def test_a_block_is_offered_only_when_the_floor_and_this_copy_both_have_it(self):
        every = FloorFirmware(nam_cost=3250, pedal=True, pedal_cost=700, lite16=True, lite16_cost=2800,
                              lite14=True, lite14_cost=2575, source='floor')
        got = self.options(every, self.ALL)
        self.assertEqual(got, {'nam_load': 32.5, 'pedal_block': True, 'pedal_load': 7.0, 'lite16_block': True,
                               'lite16_load': 28.0, 'lite14_block': True, 'lite14_load': 25.75})
        only_a2 = {floor_firmware.NAM_SYMBOL: 36.0}
        got = self.options(every, only_a2)
        self.assertEqual((got['pedal_block'], got['lite16_block'], got['lite14_block']), (False, False, False))
        got = self.options(FloorFirmware(source='assumed'), self.ALL)
        self.assertEqual((got['nam_load'], got['pedal_block'], got['lite16_block'], got['lite14_block']),
                         (36.0, False, False, False))

    def test_the_copys_catalog_is_read_from_its_resources(self):
        with patch('nam_catalog.model_loads', return_value={}) as loads:
            mac.preview_options(FloorFirmware(), Path('/copy/Resources'))
        loads.assert_called_once_with(Path('/copy/Resources'))


class Words(unittest.TestCase):
    def test_the_trace_says_what_answered_without_names(self):
        line = mac.trace_line(FloorFirmware(nam_cost=3250, pedal=True, source='floor'), 1.234)
        self.assertEqual(line, {'type': 'floorFirmware', 'source': 'floor', 'firmware': 'NAM A2 Lite 32.5% + NAM Pedal 7.5%',
                                'pedal': True, 'lite16': False, 'lite14': False, 'seconds': 1.23})
        self.assertEqual(mac.trace_line(FloorFirmware(source='assumed'), 0)['source'], 'assumed')



class TheCopysCatalog(unittest.TestCase):
    """Slice 4-1b: the copy's NAM blocks follow the Floor's profile when it is known (answered, remembered or set by
    hand), as the .pyw's prepare_copy(floor=...) does; an assumed profile leaves the catalog to the firmware question
    (an LT that never answers 0x4f keeps its layer blocks)."""

    def test_which_profiles_the_catalog_follows(self):
        for source, follows in (('floor', True), ('remembered', True), ('environment', True), ('settings', True),
                                ('assumed', False), ('default', False)):
            firmware = FloorFirmware(nam_cost=3250, source=source)
            self.assertIs(mac.catalog_profile(firmware), firmware if follows else None, source)
        self.assertIsNone(mac.catalog_profile(None))

    def test_a_copy_matches_when_its_nam_blocks_are_the_floors(self):
        pedal = FloorFirmware(nam_cost=3250, pedal=True, source='floor')
        same = {floor_firmware.NAM_SYMBOL: 32.5, floor_firmware.PEDAL_SYMBOL: 7.5, 'HD2_AmpLine6Clarity': 9.0}
        self.assertTrue(mac.copy_matches(pedal, Path('/r'), model_loads=lambda _: same))
        for loads in ({floor_firmware.NAM_SYMBOL: 36.0},                                    # the plain build's copy
                      {floor_firmware.NAM_SYMBOL: 36.0, floor_firmware.PEDAL_SYMBOL: 7.5},   # another NAM cost
                      {floor_firmware.NAM_SYMBOL: 32.5, floor_firmware.PEDAL_SYMBOL: 7.5,
                       'HD2_AmpNAMLite20': 33.0},                                            # an LT layer block too
                      {}):                                                                   # unreadable
            self.assertFalse(mac.copy_matches(pedal, Path('/r'), model_loads=lambda _: loads), loads)

    def test_a_full_floors_copy_needs_the_full_and_its_engine(self):
        full = FloorFirmware(nam_cost=3250, source='floor', full=True, engine=True)
        lite = {floor_firmware.NAM_SYMBOL: 32.5}
        both = {**lite, 'HD2_AmpNAMA2Full': 1.0, 'HD2_AmpNAMEngine': 75.0}
        self.assertTrue(mac.copy_matches(full, Path('/r'), model_loads=lambda _: both))
        self.assertFalse(mac.copy_matches(full, Path('/r'), model_loads=lambda _: lite))     # (a copy made before the fix)
        self.assertFalse(mac.copy_matches(FloorFirmware(nam_cost=3250, source='floor'), Path('/r'),
                                          model_loads=lambda _: both))


INSTALLED = Path('/Applications/Line6/HX Edit.app/Contents/Resources')


@unittest.skipUnless((INSTALLED / 'HelixModelDefs.bin').is_file(), 'requires the installed HX Edit 3.82 for macOS')
class ThePatchedCatalog(unittest.TestCase):
    """prepare_editor_macos.patch_floor_catalog on a copy of the installed HX Edit's three catalog files."""

    def patched(self, floor):
        import shutil
        import tempfile
        import nam_catalog
        from prepare_editor_macos import patch_floor_catalog
        with tempfile.TemporaryDirectory() as folder:
            resources = Path(folder)
            for name in ('Helix.sym', 'HelixModelDefs.bin', 'HX_ModelCatalog.bin'):
                shutil.copyfile(INSTALLED / name, resources / name)
            patch_floor_catalog(resources, floor)
            loads = {k: v for k, v in nam_catalog.model_loads(resources).items() if k.startswith('HD2_AmpNAM')}
            return loads, floor_firmware.recorded(resources), mac.copy_matches(floor, resources) if floor else None

    def test_the_floors_blocks_and_costs_as_on_windows(self):
        floor = FloorFirmware(nam_cost=3250, pedal=True, pedal_cost=750, source='floor')
        loads, recorded, matches = self.patched(floor)
        self.assertEqual(loads, {'HD2_AmpNAMLite': 32.5, 'HD2_AmpNAMPedal': 7.5})
        self.assertEqual((recorded.nam_cost, recorded.pedal, recorded.source), (3250, True, 'build'))
        self.assertTrue(matches)

    def test_lite_blocks_come_with_their_own_loads(self):
        floor = FloorFirmware(nam_cost=3250, lite16=True, lite16_cost=2800, lite14=True, lite14_cost=2575,
                              source='floor')
        loads, _, matches = self.patched(floor)
        self.assertEqual(loads, {'HD2_AmpNAMLite': 32.5, 'HD2_AmpNAMLite16': 28.0, 'HD2_AmpNAMLite14': 25.75})
        self.assertTrue(matches)

    def test_a_full_floor_gets_the_full_and_its_engine_as_on_windows(self):
        floor = FloorFirmware(nam_cost=3250, pedal=True, pedal_cost=750, source='floor', full=True, engine=True)
        loads, recorded, matches = self.patched(floor)
        self.assertEqual(loads, {'HD2_AmpNAMLite': 32.5, 'HD2_AmpNAMPedal': 7.5, 'HD2_AmpNAMA2Full': 1.0,
                                 'HD2_AmpNAMEngine': 75.0})
        self.assertTrue(recorded.full)
        self.assertTrue(matches)

    def test_without_a_profile_it_is_the_firmware_questions_catalog(self):
        loads, _, _ = self.patched(None)
        self.assertEqual(loads, {'HD2_AmpNAMLite': 36.0})                  # (conftest: no saved settings)


if __name__ == '__main__':
    unittest.main()
