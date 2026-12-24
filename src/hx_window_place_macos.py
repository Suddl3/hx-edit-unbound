"""HX Edit opening on its screen at once (the owner, 2026-12-12, after Floor run s88; Mac-only).

HX Edit's own prefs (the copy's: Line 6/HX Edit Unbound/HX Edit Unbound.prefs, JSON) keep its window's place twice:
top-level WindowPosX / WindowPosY / UIWidth / UIHeight, the window before a device is there, and the same four in an
entry per device ("0x00210001" for this Floor). HX Edit opens at the first and moves to the device's once the Floor
connects: ~5 s on the built-in display, then the DELL (s84, s87, s88). With the Floor on USB, just before HX Edit starts
(a fresh launch or the send window's relaunch: HX Edit closed either way), the launcher copies the one device place
into the top-level four, so HX Edit opens there. Several device places (no evidence which key is which device), a place
on no attached display, no Floor, any fault: nothing written, HX Edit as before."""

import json
import os
from pathlib import Path
import tempfile

PREFS = Path.home() / 'Library' / 'Application Support' / 'Line 6' / 'HX Edit Unbound' / 'HX Edit Unbound.prefs'
KEYS = ('WindowPosX', 'WindowPosY', 'UIWidth', 'UIHeight')
CORE_GRAPHICS = '/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics'


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def device_places(prefs):
    """{key: (x, y, width, height)} for every entry that holds all four as numbers."""
    if not isinstance(prefs, dict):
        return {}
    return {key: tuple(value[name] for name in KEYS) for key, value in prefs.items()
            if isinstance(value, dict) and all(_number(value.get(name)) for name in KEYS)}


def on_a_display(place, displays):
    """Whether the place's centre is on one of displays ((x, y, width, height), global top-left points)."""
    x, y, width, height = place
    cx, cy = x + width / 2, y + height / 2
    return any(dx <= cx < dx + dw and dy <= cy < dy + dh for dx, dy, dw, dh in displays)


def opening_prefs(prefs, displays):
    """(prefs with the top-level place set to the one device place, 'placed'), or (None, why)."""
    places = device_places(prefs)
    if not places:
        return None, 'no-device-place'
    if len(places) > 1:
        return None, 'several'
    place = next(iter(places.values()))
    if not on_a_display(place, displays):
        return None, 'off-screen'
    if tuple(prefs.get(name) for name in KEYS) == place:
        return None, 'already'
    changed = dict(prefs)
    for name, value in zip(KEYS, place):
        changed[name] = value
    return changed, 'placed'


def attached_displays():
    """The active displays' bounds as (x, y, width, height), global top-left points (CoreGraphics)."""
    import ctypes

    class Rect(ctypes.Structure):
        _fields_ = [('x', ctypes.c_double), ('y', ctypes.c_double), ('w', ctypes.c_double), ('h', ctypes.c_double)]
    cg = ctypes.CDLL(CORE_GRAPHICS)
    cg.CGGetActiveDisplayList.restype = ctypes.c_int32
    cg.CGGetActiveDisplayList.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_uint32)]
    cg.CGDisplayBounds.restype = Rect
    cg.CGDisplayBounds.argtypes = [ctypes.c_uint32]
    ids, count = (ctypes.c_uint32 * 16)(), ctypes.c_uint32()
    if cg.CGGetActiveDisplayList(16, ids, ctypes.byref(count)):
        return []
    return [(rect.x, rect.y, rect.w, rect.h) for rect in (cg.CGDisplayBounds(ids[index]) for index in range(count.value))]


def _floors():
    import device_watch_macos
    return device_watch_macos.iokit_count()


def open_where_the_floor_was(record, path=PREFS, floors=_floors, displays=attached_displays):
    """With a Floor on USB, HX Edit's prefs get the Floor's window place as the one it opens at. What was done."""
    def said(event, **more):
        try:
            record({'type': 'windowPlace', 'event': event, **more})
        except Exception:
            pass
        return event
    try:
        if not floors():
            return said('no-floor')
        path = Path(path)
        if not path.is_file():
            return said('no-prefs')
        try:
            prefs = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return said('unreadable')
        changed, why = opening_prefs(prefs, displays())
        if changed is None:
            return said(why)
        handle, temporary = tempfile.mkstemp(prefix='.place-', dir=str(path.parent))
        try:
            with os.fdopen(handle, 'w', encoding='utf-8') as out:
                json.dump(changed, out, indent=2)
            os.replace(temporary, path)
        except BaseException:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise
        return said('placed', place=[changed[name] for name in KEYS], was=[prefs.get(name) for name in KEYS])
    except Exception as error:
        return said('failed', error=str(error)[:120])
