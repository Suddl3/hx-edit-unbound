"""The Mac's stand-in for libusb-package (slice 4-8a, docs/MAC-PLAN.md): the hx-unbound-floor tools' usb_backend
imports libusb_package and gives pyusb its find_library. On Windows that package ships a libusb; a Mac has none of its
own, so this one names the libusb HX Edit ships (floor_tools_macos.prepare puts its path in HX_UNBOUND_LIBUSB, as the
launcher asks the Floor through it, slice 4-1b). With no such file, None: pyusb then looks for libusb as it always does."""
import os
from pathlib import Path


def find_library(*_args, **_kwargs):
    found = os.environ.get('HX_UNBOUND_LIBUSB')
    return found if found and Path(found).is_file() else None
