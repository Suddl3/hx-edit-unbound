"""Something changed at the Floor and not by the program: MIDI messages to it over USB. As a command: python midi.py c0 05 [b0 45 01 ...]"""
import ctypes
import sys
from ctypes import wintypes

winmm = ctypes.WinDLL("winmm")


class Caps(ctypes.Structure):
    _fields_ = [("mid", wintypes.WORD), ("pid", wintypes.WORD), ("version", wintypes.UINT), ("name", wintypes.WCHAR * 32),
                ("technology", wintypes.WORD), ("voices", wintypes.WORD), ("notes", wintypes.WORD), ("mask", wintypes.WORD),
                ("support", wintypes.DWORD)]


def names():
    found = []
    for number in range(winmm.midiOutGetNumDevs()):
        caps = Caps()
        winmm.midiOutGetDevCapsW(ctypes.c_size_t(number), ctypes.byref(caps), ctypes.sizeof(caps))
        found.append(caps.name)
    return found


def send(*messages):
    """Each a tuple of bytes: (0xC0, preset), (0xB0, 69, snapshot)."""
    port = next((n for n, name in enumerate(names()) if "helix" in name.lower()), None)
    if port is None:
        raise OSError(f"no MIDI port of a Helix: {names()}")
    handle = ctypes.c_void_p()
    if error := winmm.midiOutOpen(ctypes.byref(handle), port, None, None, 0):
        raise OSError(f"the MIDI port does not open: {error}")
    try:
        for message in messages:
            if error := winmm.midiOutShortMsg(handle, sum(b << 8 * i for i, b in enumerate(message))):
                raise OSError(f"MIDI not sent: {error}")
    finally:
        winmm.midiOutClose(handle)


if __name__ == "__main__":
    data = [int(b, 16) for b in sys.argv[1:]]
    cut = [i for i, b in enumerate(data) if b >= 0x80] + [len(data)]
    send(*[tuple(data[a:b]) for a, b in zip(cut, cut[1:])])
