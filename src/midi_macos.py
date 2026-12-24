"""A preset loaded by MIDI Program Change on the Mac (slice 4-2, docs/MAC-PLAN.md): what nam_level.load_preset does
with winmm on Windows, through CoreMIDI. The Floor's destination is the first whose name holds "helix" in any case
(this Mac's is "HELIX   "). HX Edit follows on its own, as with a footswitch. Mac-only."""

import ctypes
import struct
from threading import Lock

COREMIDI = '/System/Library/Frameworks/CoreMIDI.framework/CoreMIDI'
COREFOUNDATION = '/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation'
UTF8 = 0x08000100                                       # kCFStringEncodingUTF8
NOT_FOUND = 'The Floor\'s MIDI port was not found (is it connected over USB?).'
NOT_SENT = 'The preset change could not be sent.'


def program_change(number, channel=1):
    """The two bytes of a Program Change: 0xC0 | (channel - 1), the number. Checked as Windows checks it."""
    if isinstance(number, bool) or not 0 <= int(number) <= 127:
        raise ValueError('Preset numbers are 000 to 127.')
    if isinstance(channel, bool) or not 1 <= int(channel) <= 16:
        raise ValueError('MIDI channels are 1 to 16.')
    return bytes([0xC0 | (int(channel) - 1), int(number)])


def packet_list(data):
    """A MIDIPacketList of one packet holding `data`, timestamp 0 (now). MIDIServices.h packs it to 4 bytes:
    numPackets u32 at 0, timeStamp u64 at 4, length u16 at 12, data at 14 (the slice 4-2 experiment, read from
    MIDIPacketListAdd's own output)."""
    data = bytes(data)
    body = struct.pack('<IQH', 1, 0, len(data)) + data
    return body + bytes(-len(body) % 4)


class CoreMidi:
    """CoreMIDI through ctypes: the destinations by name, one client and output port per process (made at first use
    and kept: a send from another thread later reuses them), MIDISend."""

    def __init__(self):
        self._lock = Lock()
        self._port = None
        midi = self.midi = ctypes.CDLL(COREMIDI)
        cf = self.cf = ctypes.CDLL(COREFOUNDATION)
        midi.MIDIGetNumberOfDestinations.restype = ctypes.c_ulong
        midi.MIDIGetNumberOfDestinations.argtypes = []
        midi.MIDIGetDestination.restype = ctypes.c_uint32
        midi.MIDIGetDestination.argtypes = [ctypes.c_ulong]
        midi.MIDIObjectGetStringProperty.restype = ctypes.c_int32
        midi.MIDIObjectGetStringProperty.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        midi.MIDIClientCreate.restype = ctypes.c_int32
        midi.MIDIClientCreate.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                          ctypes.POINTER(ctypes.c_uint32)]
        midi.MIDIOutputPortCreate.restype = ctypes.c_int32
        midi.MIDIOutputPortCreate.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        midi.MIDISend.restype = ctypes.c_int32
        midi.MIDISend.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_char_p]
        cf.CFStringCreateWithCString.restype = ctypes.c_void_p
        cf.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        cf.CFStringGetCString.restype = ctypes.c_bool
        cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        cf.CFRelease.restype = None
        cf.CFRelease.argtypes = [ctypes.c_void_p]
        self.keys = [ctypes.c_void_p.in_dll(midi, key) for key in ('kMIDIPropertyDisplayName', 'kMIDIPropertyName')]

    def _name(self, ref):
        for key in self.keys:
            text = ctypes.c_void_p()
            if self.midi.MIDIObjectGetStringProperty(ref, key, ctypes.byref(text)) != 0 or not text.value:
                continue
            buffer = ctypes.create_string_buffer(512)
            try:
                if self.cf.CFStringGetCString(text, buffer, len(buffer), UTF8):
                    return buffer.value.decode('utf-8', 'replace')
            finally:
                self.cf.CFRelease(text)
        return ''

    def destinations(self):
        """[(name, ref)] of every MIDI destination: the display name, else the name."""
        found = []
        for index in range(self.midi.MIDIGetNumberOfDestinations()):
            ref = self.midi.MIDIGetDestination(index)
            if ref:
                found.append((self._name(ref), ref))
        return found

    def _make_port(self):
        name = self.cf.CFStringCreateWithCString(None, b'HX Edit Unbound', UTF8)
        try:
            client, port = ctypes.c_uint32(), ctypes.c_uint32()
            if self.midi.MIDIClientCreate(name, None, None, ctypes.byref(client)) != 0:
                raise RuntimeError(NOT_SENT)
            if self.midi.MIDIOutputPortCreate(client, name, ctypes.byref(port)) != 0:
                raise RuntimeError(NOT_SENT)
            return port.value
        finally:
            if name:
                self.cf.CFRelease(name)

    def port(self):
        with self._lock:
            if self._port is None:
                self._port = self._make_port()
            return self._port

    def send(self, ref, data):
        if self.midi.MIDISend(self.port(), ref, packet_list(data)) != 0:
            raise RuntimeError(NOT_SENT)


_backend = None
_backend_lock = Lock()


def backend(make=CoreMidi):
    """The process's CoreMIDI backend, made once."""
    global _backend
    with _backend_lock:
        if _backend is None:
            _backend = make()
        return _backend


def load_preset(number, *, device='helix', channel=1, midi=None):
    """Load preset `number` (000-127) of the Floor's current setlist with a MIDI Program Change over USB, as a
    footswitch would (nam_level.load_preset's twin). Raises ValueError for a bad number, RuntimeError with a sentence
    when the Floor's destination is missing or the send failed."""
    data = program_change(number, channel)
    try:
        midi = midi or backend()
        wanted = device.lower()
        ref = next((ref for name, ref in midi.destinations() if wanted in name.lower()), None)
    except OSError as error:                            # (CoreMIDI could not be loaded)
        raise RuntimeError(NOT_FOUND) from error
    if ref is None:
        raise RuntimeError(NOT_FOUND)
    midi.send(ref, data)
