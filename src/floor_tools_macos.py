"""Floor look's reads on the Mac (slice 4-8a, docs/MAC-PLAN.md): where the hx-unbound-floor tools are, the libusb they
load, and the readings the Windows launcher makes before HX Edit takes the Floor's USB link and after it lets it go
(start-hx-edit-nam.pyw apply_floor_look / read_floor; no look is applied here: that writes the Floor, slice 4-8b)."""
import os
from pathlib import Path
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


def start_read(trace):
    """The start-up reading on its own thread while HX Edit's copy is made (the .pyw's floor_start_work): joined before
    anything else uses the USB link."""
    work = Thread(target=read, args=(trace, START_CAP), daemon=True)
    work.start()
    return work


def read_after_close(trace, sleep=time.sleep):
    """The reading once HX Edit has closed: what the next start shows first."""
    sleep(LET_GO)
    return read(trace, CLOSE_CAP)
