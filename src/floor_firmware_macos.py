"""The Floor's firmware asked at launch on macOS (docs/MAC-PLAN.md, slice 4-1).

The Windows launcher asks the Floor which NAM blocks it has before HX Edit takes the USB link (floor_firmware.detect:
editor command 0x4f through helix-lt-nam's hx_ctl over the WinUSB link its profile scan uses), keeps the answer in
settings.json, and gives TonePreview the blocks and their loads. The Mac asks the same question with the same shared
code, through the libusb link its own profile scan uses (nam_inventory_macos: HX Edit's libusb-1.0.0.dylib, pyusb, the
editor interface 0). pyusb is imported only when asked, so a Python without it gets "no answer", never a failed launch.
"""

from contextlib import contextmanager

import floor_firmware

VENDOR = 0x0E41


def find_floor(libusb):
    """The one Helix Floor or LT on USB (nam_inventory.PRODUCT_IDS), or None: none, more than one, or no libusb."""
    import usb.backend.libusb1
    import usb.core
    from nam_inventory import PRODUCT_IDS
    backend = usb.backend.libusb1.get_backend(find_library=lambda _: str(libusb))
    if backend is None:
        return None
    devices = [device for device in usb.core.find(find_all=True, idVendor=VENDOR, backend=backend)
               if device.idProduct in PRODUCT_IDS]
    return devices[0] if len(devices) == 1 else None


@contextmanager
def open_link(device):
    """The editor interface as hx_ctl's Channel reads it (nam_inventory_macos.UsbLink), claimed for the question and
    always let go after it, so HX Edit finds it free."""
    import usb.util
    from nam_inventory_macos import UsbLink
    try:
        link = UsbLink(device)
        usb.util.claim_interface(device, 0)
        yield link
    finally:
        usb.util.dispose_resources(device)


def ask(firmware_tools, libusb, *, ask_floor=None, then=None):
    """The Floor's own answer (a FloorFirmware, source 'floor') or None: the shared question on the Mac's link. then:
    ask_floor's, on the same channel right after a 0x4f answer (the Floor settings' reading, slice 8-2)."""
    extra = {'then': then} if then is not None else {}
    return (ask_floor or floor_firmware.ask_floor)(firmware_tools, find=lambda: find_floor(libusb), opener=open_link,
                                                   **extra)


def detect(firmware_tools, libusb, *, settings=None, then=None):
    """floor_firmware.detect with the Mac's question: the Floor's answer (remembered), else a profile set by hand, else
    its last answer, else the basic firmware. Never raises. then: as ask's, only when asking."""
    def asked(tools):
        try:
            return ask(tools, libusb, then=then) if then is not None else ask(tools, libusb)
        except Exception as error:               # (ask_floor says "not known" for its own failures; this is the rest)
            print(f'Could not ask the Floor which firmware it runs: {error}')
            return None
    try:
        return floor_firmware.detect(firmware_tools, ask=asked, settings=settings)
    except Exception as error:                   # (settings unreadable: the launch goes on with the basic firmware)
        print(f'Could not work out the Floor firmware: {error}')
        return floor_firmware.FloorFirmware(source='assumed')


BLOCKS = (('pedal', floor_firmware.PEDAL_SYMBOL), ('lite16', floor_firmware.LITE16_SYMBOL),
          ('lite14', floor_firmware.LITE14_SYMBOL))


def preview_options(firmware, resources, model_loads=None):
    """TonePreview's firmware keywords, as the .pyw gives them: the Floor's loads, and a version block only when the
    Floor has it and this copy's catalog (its Resources) has its model too."""
    if model_loads is None:
        from nam_catalog import model_loads
    have = model_loads(resources)
    options = {'nam_load': firmware.nam_load}
    for name, symbol in BLOCKS:
        options[f'{name}_block'] = bool(getattr(firmware, name)) and symbol in have
        options[f'{name}_load'] = getattr(firmware, f'{name}_load')
    return options


# Where a profile came from (FloorFirmware.source) when the copy's catalog may follow it (slice 4-1b): the Floor's own
# answer, its last answer, a profile set by hand. Not an assumed one: an LT that never answers 0x4f keeps the catalog
# the firmware question gives it.
KNOWN = ('floor', 'remembered', 'environment', 'settings')


def catalog_profile(firmware):
    """The profile the copy's NAM blocks follow (slice 4-1b, as the .pyw's prepare_copy(floor=...)), or None: then
    the copy is made as before."""
    return firmware if firmware is not None and firmware.source in KNOWN else None


def copy_matches(firmware, resources, model_loads=None):
    """Whether a copy's NAM blocks (its Resources' HelixModelDefs.bin) are exactly the ones the profile declares, at
    its loads. False when they cannot be read."""
    if model_loads is None:
        from nam_catalog import model_loads
    have = {symbol: load for symbol, load in model_loads(resources).items() if symbol.startswith('HD2_AmpNAM')}
    want = dict(firmware.declared)
    if getattr(firmware, 'full', False) and getattr(firmware, 'engine', False):
        from nam_catalog import NAM_ENGINE_MODEL, NAM_FULL_MODEL      # (the Full and its engine, as floor_catalog_loads)
        want[NAM_FULL_MODEL[0]] = firmware.full_cost / 100
        want[NAM_ENGINE_MODEL[0]] = firmware.engine_cost / 100
    return bool(have) and have.keys() == want.keys() and all(abs(have[k] - want[k]) < 1e-3 for k in want)


def trace_line(firmware, seconds):
    """trace.log's line for the question: where the profile came from, its blocks, how long the launch waited."""
    return {'type': 'floorFirmware', 'source': firmware.source, 'firmware': firmware.describe(),
            'pedal': firmware.pedal, 'lite16': firmware.lite16, 'lite14': firmware.lite14,
            'seconds': round(float(seconds), 2)}

