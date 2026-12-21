"""Floor look's reads on the Mac (slice 4-8a, docs/MAC-PLAN.md): where the hx-unbound-floor tools are, the libusb they
load, and the readings the Windows launcher makes before HX Edit takes the Floor's USB link and after it lets it go
(start-hx-edit-nam.pyw apply_floor_look / read_floor). Slice 4-8b2: a waiting look applied at start and close as the
.pyw applies it, nothing at close once the send window has the link, the Mac's relaunch for the send window, and the
Mac kept awake while that window runs."""
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread
import time

ROOT = Path(__file__).resolve().parent
# The build's record of the checkout beside the repository (setup.sh clones it there, as setup.ps1 does): in the app
# floor_send.ROOT is Contents/Resources, so tools_root's own ROOT.parent / 'hx-unbound-floor' is not that folder.
RECORDED = 'floor-tools.txt'
# libusb_package.py of the Mac's own (libusb_macos/libusb_package.py): the tools' usb_backend loads HX Edit's libusb
SHIM = 'libusb_macos'
LIBUSB = 'HX_UNBOUND_LIBUSB'
START_CAP = 6        # the .pyw's FLOOR_READ_CAP: a slower start-up reading is left for next time
CLOSE_CAP = 20       # the .pyw's reading once HX Edit has closed
LET_GO = 1.5         # (the .pyw's wait: HX Edit's process lets the USB interface go as it ends)
APPLY_CAP = 60       # the .pyw's apply_look timeout at start and close
CAFFEINATE = '/usr/bin/caffeinate'


def mac_words(words):
    """floor_send's words with the Mac's setup script in place of Windows' (its own say "run setup.ps1 again")."""
    return str(words or '').replace('setup.ps1', './setup.sh')


def _tools(folder):
    return bool(folder) and (Path(folder) / 'helix-floor' / 'floor' / 'auto' / 'floor_look.py').is_file()


def recorded_checkout(resources=ROOT):
    try:
        text = (Path(resources) / RECORDED).read_text(encoding='utf-8').strip()
    except OSError:
        return None
    return Path(text) if text else None


def prepare(libusb, settings, environ=None, path=None, resources=ROOT):
    """Before any Floor reading: the build's checkout as HX_UNBOUND_FLOOR (one of floor_send.tools_root's own ways)
    unless one is chosen already (HX_UNBOUND_FLOOR, settings floorTools); HX Edit's libusb for the stand-in; the
    stand-in first on PYTHONPATH (the tool, run with this environment: floor_send.tool_env) and on sys.path
    (floor_send.readiness imports libusb_package here). The checkout's folder, or None."""
    environ = os.environ if environ is None else environ
    path = sys.path if path is None else path
    found = recorded_checkout(resources)
    if not _tools(environ.get('HX_UNBOUND_FLOOR')) and not _tools(settings.get('floorTools')) and _tools(found):
        environ['HX_UNBOUND_FLOOR'] = str(found)
    environ[LIBUSB] = str(libusb)
    shim = str(Path(resources) / SHIM)
    rest = [part for part in environ.get('PYTHONPATH', '').split(os.pathsep) if part and part != shim]
    environ['PYTHONPATH'] = os.pathsep.join([shim, *rest])
    if shim not in path:
        path.insert(0, shim)
    return environ.get('HX_UNBOUND_FLOOR')


def read(trace, cap):
    """What the Floor holds, for Art packs (floor_send.read_floor, kept in floor-seen.json), traced as the .pyw's
    read_floor traces it. Never raises: a launch goes on without it."""
    try:
        import floor_send
        seen = floor_send.read_floor(None, timeout=cap)
        trace({'type': 'floorLook', 'event': 'read', 'ok': None if seen is None else seen.get('ok'),
               'why': None if seen is None else seen.get('why')})
        return seen
    except Exception as error:
        trace({'type': 'floorLook', 'event': 'failed', 'error': str(error)[:300]})
        return None


def apply(trace, cap=APPLY_CAP):
    """A look change waiting for the Floor goes there now (floor_send.apply_look: only after a Send to Floor from here,
    only when the look changed), traced as the .pyw's apply_floor_look traces it. The tool's last event, or None. Never
    raises: a launch goes on without it."""
    try:
        import floor_send
        from floor_memory import FloorMemory
        from nam_library import Library
        library = Library()
        event = floor_send.apply_look(library, FloorMemory(library.folder), timeout=cap)
        if event is not None:
            trace({'type': 'floorLook', 'event': event.get('event'), 'ram': event.get('ram'),
                   'message': event.get('message')})
        return event
    except Exception as error:
        trace({'type': 'floorLook', 'event': 'failed', 'error': str(error)[:300]})
        return None


def _start(trace, before=None):
    if before is not None:
        try:
            before()
        except Exception as error:
            trace({'type': 'floorLook', 'event': 'failed', 'error': str(error)[:300]})
    read(trace, START_CAP)
    apply(trace)


def start_read(trace, before=None):
    """The start-up reading, then a waiting look, on their own thread while HX Edit's copy is made (the .pyw's
    floor_start_work): joined before anything else uses the USB link. before: what goes first on the same thread, one
    link at a time (the capture store's session, the .pyw's run_launch_store_session; slice 8-4)."""
    work = Thread(target=_start, args=(trace, before), daemon=True)
    work.start()
    return work


def read_after_close(trace, sleep=time.sleep):
    """Once HX Edit has closed: a waiting look, then the reading the next start shows first. Nothing when Send to
    Floor, Apply now or Check the Floor again handed the link to the send window (floor_send.HANDED_OVER)."""
    try:
        import floor_send
        handed_over = floor_send.HANDED_OVER
    except Exception:
        handed_over = False
    if handed_over:
        trace({'type': 'floorLook', 'event': 'handed-over-skip'})
        return None
    sleep(LET_GO)
    apply(trace)
    return read(trace, CLOSE_CAP)


def relaunch_command(resources=ROOT):
    """What the send window runs to open HX Edit Unbound again (floor_send.FloorActions' relaunch): the app, as a new
    instance, with the firmware's last answer (the launcher's --lt-nam). floor_send.relaunch_command would start this
    launcher's script outside the app. Outside an app, nothing: []."""
    resources = Path(resources)
    app = resources.parent.parent
    if resources.name != 'Resources' or resources.parent.name != 'Contents' or app.suffix != '.app':
        return []
    return ['/usr/bin/open', '-n', str(app), '--args', '--lt-nam']


# What is told the send window's process id once it has started (bring_window_forward_with), or None.
_window_started = [None]


def bring_window_forward_with(callback):
    """The send window to the front (asked 2026-12-12; the owner chose this Mac-only way, floor_send_window.pyw unchanged):
    Windows puts a newly started program's window in front by itself; macOS leaves a background Python's Tk window behind
    HX Edit. callback(pid) is called with the window's process id each time keep_awake_during_sends' wrapper starts one
    (the launcher asks HX Edit, the active app, to hand it activation: MacLayouts.window_started). None: nothing."""
    _window_started[0] = callback


# HX Edit's process id, for the send window's place (place_window_near), or None.
_place_near = [None]
CORE_GRAPHICS = '/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics'
CORE_FOUNDATION = '/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation'
BOOTSTRAP = Path(__file__).with_name('floor_send_window_macos.py')
WINDOW_SCRIPT = 'floor_send_window.pyw'


def place_window_near(pid):
    """The send window on HX Edit's screen (the owner, 2026-12-12, after Floor run s84: it opened on the built-in
    display while HX Edit was on the DELL). pid: HX Edit's process (the launcher's); the wrapper centres the window on
    that process's window. None: the window opens where Tk puts it."""
    _place_near[0] = pid


def largest_frame(rows, pid):
    """(x, y, w, h) of pid's largest layer-0 window among rows ({pid, layer, x, y, w, h}), or None."""
    mine = [row for row in rows if row.get('pid') == pid and row.get('layer') == 0 and row.get('w', 0) > 0
            and row.get('h', 0) > 0]
    if not mine:
        return None
    row = max(mine, key=lambda row: row['w'] * row['h'])
    return tuple(int(round(row[key])) for key in ('x', 'y', 'w', 'h'))


def _on_screen_windows():
    """The on-screen windows from CGWindowListCopyWindowInfo: [{pid, layer, x, y, w, h}] (global top-left points).
    Owner, layer and bounds need no Screen Recording permission (window names would)."""
    import ctypes

    class Rect(ctypes.Structure):
        _fields_ = [('x', ctypes.c_double), ('y', ctypes.c_double), ('w', ctypes.c_double), ('h', ctypes.c_double)]
    cg, cf = ctypes.CDLL(CORE_GRAPHICS), ctypes.CDLL(CORE_FOUNDATION)
    cg.CGWindowListCopyWindowInfo.restype = ctypes.c_void_p
    cg.CGWindowListCopyWindowInfo.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
    cg.CGRectMakeWithDictionaryRepresentation.restype = ctypes.c_bool
    cg.CGRectMakeWithDictionaryRepresentation.argtypes = [ctypes.c_void_p, ctypes.POINTER(Rect)]
    cf.CFArrayGetCount.restype = ctypes.c_long
    cf.CFArrayGetCount.argtypes = [ctypes.c_void_p]
    cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
    cf.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
    cf.CFDictionaryGetValue.restype = ctypes.c_void_p
    cf.CFDictionaryGetValue.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    cf.CFNumberGetValue.restype = ctypes.c_bool
    cf.CFNumberGetValue.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
    cf.CFRelease.argtypes = [ctypes.c_void_p]
    keys = {name: ctypes.c_void_p.in_dll(cg, name).value for name in ('kCGWindowOwnerPID', 'kCGWindowLayer',
                                                                       'kCGWindowBounds')}

    def number(entry, key):
        value, out = cf.CFDictionaryGetValue(entry, keys[key]), ctypes.c_int64()
        return out.value if value and cf.CFNumberGetValue(value, 4, ctypes.byref(out)) else None   # (kCFNumberSInt64Type)
    windows = cg.CGWindowListCopyWindowInfo(1 | 16, 0)   # (kCGWindowListOptionOnScreenOnly | ExcludeDesktopElements)
    if not windows:
        return []
    try:
        rows = []
        for index in range(cf.CFArrayGetCount(windows)):
            entry = cf.CFArrayGetValueAtIndex(windows, index)
            bounds, rect = cf.CFDictionaryGetValue(entry, keys['kCGWindowBounds']), Rect()
            if not bounds or not cg.CGRectMakeWithDictionaryRepresentation(bounds, ctypes.byref(rect)):
                continue
            rows.append({'pid': number(entry, 'kCGWindowOwnerPID'), 'layer': number(entry, 'kCGWindowLayer'),
                         'x': rect.x, 'y': rect.y, 'w': rect.w, 'h': rect.h})
        return rows
    finally:
        cf.CFRelease(windows)


def window_frame(pid):
    """pid's largest on-screen window as (x, y, w, h), or None (no such window, not a Mac, any fault)."""
    if not isinstance(pid, int) or pid <= 0:
        return None
    try:
        return largest_frame(_on_screen_windows(), pid)
    except Exception:
        return None


def placed_command(argv, frame):
    """floor_send.start_window's command with the bootstrap in front of the send window's script, always (its Mac
    fixes: the file picker, readable buttons), and --place with a frame, so the window opens centred on it; any other
    command as it was."""
    if not is_window_command(argv):
        return list(argv)
    place = ['--place', ','.join(str(int(part)) for part in frame)] if frame else []
    return [argv[0], str(BOOTSTRAP), *place, *argv[1:]]


def is_window_command(argv):
    """Whether argv starts floor_send's send window (its script right after the interpreter)."""
    return len(argv) >= 2 and Path(str(argv[1])).name == WINDOW_SCRIPT


def without_bytecode(options):
    """Popen options whose environment (the one given, else this process's, other keys kept) has
    PYTHONDONTWRITEBYTECODE=1: the window runs the app's own Python, whose stdlib is inside the signed bundle, and its
    imports wrote __pycache__ there (Floor run s90, MAC-PLAN.md). The launcher's own Python runs with -B."""
    env = dict(options.get('env') if options.get('env') is not None else os.environ)
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    return {**options, 'env': env}


class _WindowSubprocess:
    """floor_send's subprocess for one start_window call: Popen starts the send window through the bootstrap (placed,
    with a frame) and without writing bytecode; any other command, and everything else, is subprocess as it is."""

    def __init__(self, original, frame):
        self._original, self._frame = original, frame

    def __getattr__(self, name):
        return getattr(self._original, name)

    def Popen(self, argv, *args, **options):
        if not is_window_command(argv):
            return self._original.Popen(argv, *args, **options)
        return self._original.Popen(placed_command(argv, self._frame), *args, **without_bytecode(options))


def keep_awake_during_sends(floor_send=None, run=subprocess.Popen):
    """The Mac does not sleep while the send window runs (floor_send_window.pyw keeps Windows awake itself; off Windows
    its call does nothing): the window's process gets caffeinate -i -w <its pid>, which ends with it. FloorActions.
    hand_over starts the window through floor_send.start_window, so that function is wrapped, in this process only.
    The same wrapper tells bring_window_forward_with's callback, so the window comes to the front, and starts the window
    through floor_send_window_macos.py (centred on HX Edit's window, place_window_near), and without writing bytecode
    into the app (without_bytecode), for that call only."""
    if floor_send is None:
        import floor_send
    start = floor_send.start_window
    if getattr(start, 'keeps_mac_awake', False):
        return

    def start_window(*args, **options):
        original = getattr(floor_send, 'subprocess', None)
        frame = None
        if original is not None and _place_near[0] is not None:
            try:
                frame = window_frame(_place_near[0])
            except Exception:
                frame = None                     # (the window opens where Tk puts it)
        if original is not None:
            floor_send.subprocess = _WindowSubprocess(original, frame)
        try:
            process = start(*args, **options)
        finally:
            if original is not None:
                floor_send.subprocess = original
        try:
            run([CAFFEINATE, '-i', '-w', str(process.pid)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, close_fds=True)
        except OSError:
            pass                                 # (a send goes on without it)
        forward = _window_started[0]
        if forward is not None:
            try:
                forward(process.pid)
            except Exception:
                pass                             # (the window still runs, behind HX Edit)
        return process
    start_window.keeps_mac_awake = True
    floor_send.start_window = start_window
