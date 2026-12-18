"""Mac phase 4, slice 4-2: a preset loaded by MIDI Program Change on CoreMIDI (midi_macos.py), as
nam_level.load_preset does it on Windows with winmm. No device: the CoreMIDI calls sit behind a backend."""
import ctypes
from pathlib import Path
import sys
from threading import Lock
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

import midi_macos  # noqa: E402


class FakeMidi:
    def __init__(self, names, fail=False):
        self.names, self.fail, self.sent = names, fail, []

    def destinations(self):
        return [(name, 100 + index) for index, name in enumerate(self.names)]

    def send(self, ref, data):
        if self.fail:
            raise RuntimeError('The preset change could not be sent.')
        self.sent.append((ref, bytes(data)))


class TheMessage(unittest.TestCase):
    def test_a_program_change_is_two_bytes_on_the_channel(self):
        self.assertEqual(midi_macos.program_change(5), bytes([0xC0, 5]))
        self.assertEqual(midi_macos.program_change(127, channel=16), bytes([0xCF, 127]))

    def test_numbers_and_channels_out_of_range_are_refused_as_windows_does(self):
        for number in (-1, 128):
            with self.assertRaisesRegex(ValueError, 'Preset numbers are 000 to 127.'):
                midi_macos.program_change(number)
        for channel in (0, 17):
            with self.assertRaises(ValueError):
                midi_macos.program_change(1, channel=channel)

    def test_the_packet_list_is_laid_out_as_coremidi_lays_it_out(self):
        # (the slice 4-2 experiment: numPackets at 0, timeStamp at 4, length at 12, data at 14)
        self.assertEqual(midi_macos.packet_list(bytes([0xC0, 5]))[:16].hex(), '01000000' + '00' * 8 + '0200' + 'c005')

    @unittest.skipUnless(sys.platform == 'darwin', 'CoreMIDI is macOS only')
    def test_the_packet_list_matches_coremidis_own_builder(self):
        coremidi = ctypes.CDLL(midi_macos.COREMIDI)
        coremidi.MIDIPacketListInit.restype = ctypes.c_void_p
        coremidi.MIDIPacketListInit.argtypes = [ctypes.c_void_p]
        coremidi.MIDIPacketListAdd.restype = ctypes.c_void_p
        coremidi.MIDIPacketListAdd.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_uint64,
                                               ctypes.c_ulong, ctypes.c_char_p]
        data = midi_macos.program_change(42, channel=3)
        buffer = ctypes.create_string_buffer(64)
        packet = coremidi.MIDIPacketListInit(buffer)
        coremidi.MIDIPacketListAdd(buffer, 64, packet, 0, len(data), data)
        ours = midi_macos.packet_list(data)
        self.assertEqual(buffer.raw[:len(ours)], ours)


class TheLoad(unittest.TestCase):
    def test_the_floor_is_found_in_any_case_with_trailing_spaces(self):
        midi = FakeMidi(['IAC Driver Bus 1', 'HELIX   '])
        midi_macos.load_preset(7, midi=midi)
        self.assertEqual(midi.sent, [(101, bytes([0xC0, 7]))])

    def test_the_first_matching_destination_takes_it(self):
        midi = FakeMidi(['Line 6 Helix', 'HELIX   '])
        midi_macos.load_preset(0, midi=midi, channel=2)
        self.assertEqual(midi.sent, [(100, bytes([0xC1, 0]))])

    def test_no_floor_says_so_as_windows_does(self):
        midi = FakeMidi(['IAC Driver Bus 1'])
        with self.assertRaisesRegex(RuntimeError, "The Floor's MIDI port was not found"):
            midi_macos.load_preset(1, midi=midi)
        self.assertEqual(midi.sent, [])

    def test_a_bad_number_sends_nothing(self):
        midi = FakeMidi(['HELIX   '])
        with self.assertRaises(ValueError):
            midi_macos.load_preset(128, midi=midi)
        self.assertEqual(midi.sent, [])

    def test_a_failed_send_is_a_sentence(self):
        with self.assertRaisesRegex(RuntimeError, 'could not be sent'):
            midi_macos.load_preset(1, midi=FakeMidi(['HELIX   '], fail=True))


class TheCoreMidiBackend(unittest.TestCase):
    def test_the_client_and_port_are_made_once_per_process(self):
        made = []

        class Backend(midi_macos.CoreMidi):
            def __init__(self):                          # (no CoreMIDI loaded)
                self._lock, self._port = Lock(), None

            def _make_port(self):
                made.append(1)
                return 9

        backend = Backend()
        self.assertEqual((backend.port(), backend.port()), (9, 9))
        self.assertEqual(made, [1])

    def test_the_default_backend_is_kept(self):
        midi_macos._backend = None
        self.assertIs(midi_macos.backend(lambda: 'one'), midi_macos.backend(lambda: 'two'))
        midi_macos._backend = None

    def test_the_script_has_no_addresses(self):
        import re
        text = (ROOT / 'src' / 'midi_macos.py').read_text(encoding='utf-8')
        self.assertIsNone(re.search(r'\b0x[0-9a-f]{5,7}\b', text))


if __name__ == '__main__':
    unittest.main()
