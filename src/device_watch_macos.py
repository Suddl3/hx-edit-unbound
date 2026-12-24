"""The Floor's USB presence on macOS: what device_connection_watch.py reads from Windows' PnP list, read from IOKit's
registry. Counts the Line 6 Helix Floor's USB device (vendor and product as `ioreg -p IOUSB` shows them); never opens
it, never reads its serial or path. MacNotifications polls the count and reports changes as the Windows notifications
do (0 arrival, 1 removal), so ConnectionWatch runs unchanged (slice 6-1)."""
import ctypes as C
from threading import Event, Thread

VENDOR, PRODUCT = 0x0e41, 0x4248           # Line 6, Helix Floor (as device_connection_watch.py: vid_0e41&pid_4248)
DEVICE_CLASS = 'IOUSBHostDevice'
_UTF8 = 0x08000100                         # kCFStringEncodingUTF8
_SINT32 = 3                                # kCFNumberSInt32Type
_frameworks = None


def _load():
    global _frameworks
    if _frameworks is None:
        iokit = C.cdll.LoadLibrary('/System/Library/Frameworks/IOKit.framework/IOKit')
        cf = C.cdll.LoadLibrary('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
        iokit.IOServiceMatching.argtypes = [C.c_char_p]
        iokit.IOServiceMatching.restype = C.c_void_p
        iokit.IOServiceGetMatchingServices.argtypes = [C.c_uint32, C.c_void_p, C.POINTER(C.c_uint32)]
        iokit.IOServiceGetMatchingServices.restype = C.c_int
        iokit.IOIteratorNext.argtypes = [C.c_uint32]
        iokit.IOIteratorNext.restype = C.c_uint32
        iokit.IOObjectRelease.argtypes = [C.c_uint32]
        iokit.IOObjectRelease.restype = C.c_int
        cf.CFStringCreateWithCString.argtypes = [C.c_void_p, C.c_char_p, C.c_uint32]
        cf.CFStringCreateWithCString.restype = C.c_void_p
        cf.CFNumberCreate.argtypes = [C.c_void_p, C.c_int, C.c_void_p]
        cf.CFNumberCreate.restype = C.c_void_p
        cf.CFDictionarySetValue.argtypes = [C.c_void_p, C.c_void_p, C.c_void_p]
        cf.CFDictionarySetValue.restype = None
        cf.CFRelease.argtypes = [C.c_void_p]
        cf.CFRelease.restype = None
        _frameworks = iokit, cf
    return _frameworks


def iokit_count():
    """How many Helix Floors IOKit's registry holds. OSError when it cannot be read."""
    iokit, cf = _load()
    matching = iokit.IOServiceMatching(DEVICE_CLASS.encode())
    if not matching:
        raise OSError('IOKit matching unavailable')
    made = []
    try:
        for key, value in (('idVendor', VENDOR), ('idProduct', PRODUCT)):
            number = C.c_int32(value)
            name, boxed = cf.CFStringCreateWithCString(None, key.encode(), _UTF8), cf.CFNumberCreate(None, _SINT32, C.byref(number))
            made += [item for item in (name, boxed) if item]
            if not name or not boxed:
                raise OSError('IOKit matching unavailable')
            cf.CFDictionarySetValue(matching, name, boxed)
    except OSError:
        cf.CFRelease(matching)
        raise
    finally:
        for item in made:
            cf.CFRelease(item)
    iterator = C.c_uint32()
    # (the call takes the matching dictionary: not released here)
    if iokit.IOServiceGetMatchingServices(0, matching, C.byref(iterator)):
        raise OSError('IOKit registry unavailable')
    count = 0
    try:
        while True:
            service = iokit.IOIteratorNext(iterator.value)
            if not service:
                break
            count += 1
            iokit.IOObjectRelease(service)
    finally:
        iokit.IOObjectRelease(iterator.value)
    return count


def floor_presence(count=iokit_count):
    """Exactly one Floor on USB (as Windows asks for exactly one interface). OSError when IOKit cannot be read."""
    return count() == 1


class MacNotifications:
    """ConnectionWatch's api: register(changed) -> token, unregister(token) -> 0. Polls the count every `interval`
    seconds; a rise is an arrival (0), a fall a removal (1). A read that fails after registration counts as none."""

    def __init__(self, count=iokit_count, interval=0.5):
        self.count, self.interval = count, interval

    def register(self, changed):
        last = self.count()                    # (OSError here: registration failed, ConnectionWatch says not ready)
        stop = Event()

        def poll(last=last):
            while not stop.wait(self.interval):
                try:
                    now = self.count()
                except OSError:
                    now = 0
                if now != last:
                    changed(0 if now > last else 1)
                    last = now
        worker = Thread(target=poll, daemon=True, name='floor-usb-watch')
        worker.start()
        return worker, stop

    def unregister(self, token):
        worker, stop = token
        stop.set()
        worker.join(timeout=2)
        return 0
