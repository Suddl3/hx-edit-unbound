"""The name of the Mac's default output device, through CoreAudio (slice 4-3, docs/MAC-PLAN.md): what afplay plays on.
nam_ab.default_output asks it on macOS, so Hear refuses to play on the Floor ("HELIX Audio" on this Mac), as it does
with Windows' default output. Read-only. Mac-only."""

import ctypes

COREAUDIO = '/System/Library/Frameworks/CoreAudio.framework/CoreAudio'
COREFOUNDATION = '/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation'
UTF8 = 0x08000100                                       # kCFStringEncodingUTF8


def code(text):
    """A CoreAudio four-character code."""
    return int.from_bytes(text.encode('ascii'), 'big')


SYSTEM_OBJECT = 1                                       # kAudioObjectSystemObject
DEFAULT_OUTPUT = code('dOut')                           # kAudioHardwarePropertyDefaultOutputDevice
NAME = code('lnam')                                     # kAudioObjectPropertyName
GLOBAL = code('glob')                                   # kAudioObjectPropertyScopeGlobal
MAIN = 0                                                # kAudioObjectPropertyElementMain


class Address(ctypes.Structure):
    _fields_ = [('selector', ctypes.c_uint32), ('scope', ctypes.c_uint32), ('element', ctypes.c_uint32)]


class CoreAudio:
    """AudioObjectGetPropertyData for the two properties needed: a device id, or a name (CFString)."""

    def __init__(self):
        audio = self.audio = ctypes.CDLL(COREAUDIO)
        cf = self.cf = ctypes.CDLL(COREFOUNDATION)
        audio.AudioObjectGetPropertyData.restype = ctypes.c_int32
        audio.AudioObjectGetPropertyData.argtypes = [ctypes.c_uint32, ctypes.POINTER(Address), ctypes.c_uint32,
                                                     ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p]
        cf.CFStringGetCString.restype = ctypes.c_bool
        cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        cf.CFRelease.restype = None
        cf.CFRelease.argtypes = [ctypes.c_void_p]

    def get(self, object_id, selector):
        address = Address(selector, GLOBAL, MAIN)
        if selector == NAME:
            value = ctypes.c_void_p()
        else:
            value = ctypes.c_uint32()
        size = ctypes.c_uint32(ctypes.sizeof(value))
        status = self.audio.AudioObjectGetPropertyData(object_id, ctypes.byref(address), 0, None, ctypes.byref(size),
                                                       ctypes.byref(value))
        if status != 0:
            raise OSError(f'CoreAudio answered {status}.')
        if selector != NAME:
            return value.value
        if not value.value:
            return None
        buffer = ctypes.create_string_buffer(512)
        try:
            if not self.cf.CFStringGetCString(value, buffer, len(buffer), UTF8):
                return None
            return buffer.value.decode('utf-8', 'replace')
        finally:
            self.cf.CFRelease(value)


def default_output(audio=None):
    """The default output device's name (e.g. "MacBook Pro Speakers", "HELIX Audio"), or None when it cannot be read."""
    try:
        audio = audio or CoreAudio()
        device = audio.get(SYSTEM_OBJECT, DEFAULT_OUTPUT)
        if not device:
            return None
        name = audio.get(device, NAME)
    except (OSError, AttributeError, ValueError):
        return None
    return name or None
