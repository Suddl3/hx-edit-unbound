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


def _start(trace):
    read(trace, START_CAP)
    apply(trace)


def start_read(trace):
    """The start-up reading, then a waiting look, on their own thread while HX Edit's copy is made (the .pyw's
    floor_start_work): joined before anything else uses the USB link."""
    work = Thread(target=_start, args=(trace,), daemon=True)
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


def keep_awake_during_sends(floor_send=None, run=subprocess.Popen):
    """The Mac does not sleep while the send window runs (floor_send_window.pyw keeps Windows awake itself; off Windows
    its call does nothing): the window's process gets caffeinate -i -w <its pid>, which ends with it. FloorActions.
    hand_over starts the window through floor_send.start_window, so that function is wrapped, in this process only.
    The same wrapper tells bring_window_forward_with's callback, so the window comes to the front."""
    if floor_send is None:
        import floor_send
    start = floor_send.start_window
    if getattr(start, 'keeps_mac_awake', False):
        return

    def start_window(*args, **options):
        process = start(*args, **options)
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
