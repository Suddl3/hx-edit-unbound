"""Carries bytes between the program and a Helix Floor on USB; what they mean is handled elsewhere."""

from __future__ import annotations

import errno
import sys
import threading
from collections.abc import Callable, Iterable
from typing import Any

from .errors import FloorNotFound, LinkBusy, LinkLost
from .transport import StreamTransport, Timing

VENDOR = 0x0E41
PRODUCTS = (0x4248,)  # Helix Floor
INTERFACE = 0
SYSTEM = sys.platform

_BULK = 0x02
_IN = 0x80
# libusb 1.0 reports its own codes, libusb 0.1 negated errno values.
_BUSY_CODES = {-3, -6, -errno.EACCES, -errno.EBUSY}
_BUSY_ERRNOS = {errno.EACCES, errno.EBUSY}
_DENIED_CODES = {-3, -errno.EACCES}
_DENIED_ERRNOS = {errno.EACCES}
_GONE_CODES = {-4, -5, -errno.ENODEV}
_GONE_ERRNOS = {errno.ENODEV, errno.ENOENT}
_TIMEOUT_CODES = {-7, -116, -errno.ETIMEDOUT}
_TIMEOUT_ERRNOS = {errno.ETIMEDOUT, 116, 10060}  # C runtime, libusb0 on Windows, Windows sockets
_TIMEOUT_WORDS = ("timeout", "timed out")
WRITE_MS = 5000

NO_PERMISSION = (
    "This PC does not let the editor use the Floor yet. Choose Help > Access to the Floor, type the command shown there "
    "in a terminal, then unplug the Floor's USB cable and plug it in again."
)
NO_LIBRARY = (
    "The part of this program that talks to USB (libusb) is missing or does not start. Unpack the program again. "
    "If you run it from its source, install the packages of pack/requirements.txt."
)


class ForThePlayer(FloorNotFound):
    """The Floor cannot be used until the player does something, and the message says what."""


def _bundled_library() -> Any:
    """The libusb that comes with the program, as a pyusb backend; None if it brings none."""
    import libusb_package

    return libusb_package.get_libusb1_backend()


def _says(error: Exception, codes: set[int], errnos: set[int]) -> bool:
    """Whether a pyusb error carries one of these library codes or errno values."""
    return getattr(error, "backend_error_code", None) in codes or getattr(error, "errno", None) in errnos


class FloorUsb:
    """An open link to the Floor. Making one opens it; a failed opening leaves nothing taken."""

    def __init__(
        self,
        products: Iterable[int] | None = None,
        usb: Any = None,
        backend: Callable[[], Any] | None = None,
        system: str | None = None,
    ) -> None:
        self._system = system or SYSTEM
        self._borrowed = False  # whether a kernel driver was taken off the interface and has to go back
        if usb is None:
            # Imported only now, so that a PC without pyusb gets the program's own error.
            try:
                import usb.core
                import usb.util
            except ImportError as error:
                raise self._no_library(f"the USB library is missing: {error}") from error
        self._usb = usb
        # A transfer on a freed device would make pyusb take it again, so closing waits for both directions.
        self._reading, self._writing = threading.Lock(), threading.Lock()
        self._closed = False
        self._device = self._find(PRODUCTS if products is None else products, backend or _bundled_library)
        try:
            self._take()
        except BaseException:
            self._give_back()
            raise

    def _find(self, products: Iterable[int], backend: Callable[[], Any]) -> Any:
        try:
            library = backend()
        except Exception:  # whatever is wrong with our own copy, the PC's may still work
            library = None
        try:
            for product in products:
                device = self._usb.core.find(idVendor=VENDOR, idProduct=product, backend=library)
                if device is not None:
                    return device
        except self._usb.core.NoBackendError as error:
            raise self._no_library("no libusb library is available") from error
        except self._usb.core.USBError as error:
            raise self._opening_error(error) from error
        raise FloorNotFound("no Helix Floor is connected")

    def _take(self) -> None:
        """Check that interface 0 is the expected kind and claim it."""
        usb = self._usb
        try:
            interface = self._configuration()[(INTERFACE, 0)]
            bulk = [end for end in interface if end.bmAttributes & 0x03 == _BULK]
            inward = [end for end in bulk if end.bEndpointAddress & _IN]
            outward = [end for end in bulk if not end.bEndpointAddress & _IN]
            if len(inward) != 1 or len(outward) != 1:
                raise FloorNotFound("the device has another kind of interface")
        except usb.core.USBError as error:
            raise self._opening_error(error) from error
        except (LookupError, ValueError, NotImplementedError, OSError) as error:
            raise FloorNotFound(f"the device cannot be used: {error}") from error

        if self._system != "win32":
            self._borrow()
        try:
            usb.util.claim_interface(self._device, INTERFACE)
        except usb.core.USBError as error:
            if _says(error, _GONE_CODES, _GONE_ERRNOS):
                raise FloorNotFound(f"the Floor went away: {error}") from error
            if self._lacks_permission(error):
                raise ForThePlayer(NO_PERMISSION) from error
            raise LinkBusy(f"another program has the Floor: {error}") from error
        except NotImplementedError as error:
            raise FloorNotFound(f"the device cannot be used: {error}") from error

        self._in, self._out = inward[0].bEndpointAddress, outward[0].bEndpointAddress
        # Bits above the low eleven are not part of the size.
        self._in_size = inward[0].wMaxPacketSize & 0x7FF
        self.mtu = min(self._in_size, outward[0].wMaxPacketSize & 0x7FF)

    def _configuration(self) -> Any:
        """The configuration the device has. It is never changed: the system's audio driver uses the other interfaces.

        Only a device that has none gets one, and not on Windows. Nothing here resets the device either.
        """
        try:
            return self._device.get_active_configuration()
        except self._usb.core.USBError as error:
            # pyusb's own "Configuration not set" has neither a library code nor an errno.
            unset = getattr(error, "backend_error_code", None) is None and error.errno is None
            if self._system == "win32" or not unset:
                raise
        self._device.set_configuration()
        return self._device.get_active_configuration()

    def _borrow(self) -> None:
        """Take a kernel driver off interface 0, where there is one and the system can."""
        try:
            if self._device.is_kernel_driver_active(INTERFACE):
                self._device.detach_kernel_driver(INTERFACE)
                self._borrowed = True
        except (self._usb.core.USBError, NotImplementedError):
            pass  # macOS often cannot say or do it; claiming shows whether that matters

    def read(self, timeout: float) -> bytes:
        """Up to one packet; empty when nothing came within `timeout` seconds."""
        milliseconds = max(1, round(timeout * 1000))  # libusb reads 0 as "for ever"
        with self._reading:
            self._check_open()
            try:
                return bytes(self._device.read(self._in, self._in_size, milliseconds))
            except self._usb.core.USBError as error:
                if self._is_timeout(error):
                    return b""
                raise LinkLost(f"reading from the Floor failed: {error}") from error

    def write(self, data: bytes) -> None:
        """Send all of `data` within 5 seconds, or raise LinkLost."""
        with self._writing:
            self._check_open()
            try:
                sent = self._device.write(self._out, data, WRITE_MS)
            except self._usb.core.USBError as error:
                raise LinkLost(f"writing to the Floor failed: {error}") from error
        if sent != len(data):
            raise LinkLost(f"only {sent} of {len(data)} bytes reached the Floor")

    def close(self) -> None:
        """Free the device; safe to repeat and when it is already unplugged."""
        if self._closed:
            return
        self._closed = True  # set before waiting, so that a busy reader cannot start another transfer
        with self._reading, self._writing:
            self._give_back()

    def _check_open(self) -> None:
        if self._closed:
            raise LinkLost("the link to the Floor is closed")

    def _is_timeout(self, error: Exception) -> bool:
        if isinstance(error, self._usb.core.USBTimeoutError) or _says(error, _TIMEOUT_CODES, _TIMEOUT_ERRNOS):
            return True
        text = str(error).lower()
        return any(word in text for word in _TIMEOUT_WORDS)

    def _lacks_permission(self, error: Exception) -> bool:
        """Only Linux: elsewhere access is denied because another program has the device."""
        return self._system.startswith("linux") and _says(error, _DENIED_CODES, _DENIED_ERRNOS)

    def _no_library(self, windows_words: str) -> FloorNotFound:
        return FloorNotFound(windows_words) if self._system == "win32" else ForThePlayer(NO_LIBRARY)

    def _opening_error(self, error: Exception) -> Exception:
        if self._lacks_permission(error):
            return ForThePlayer(NO_PERMISSION)
        if _says(error, _BUSY_CODES, _BUSY_ERRNOS):
            return LinkBusy(f"another program has the Floor: {error}")
        return FloorNotFound(f"the Floor cannot be opened: {error}")

    def _give_back(self) -> None:
        """Free the device and return a borrowed driver. Errors are ignored: it may already be unplugged."""
        steps = [lambda: self._usb.util.release_interface(self._device, INTERFACE)]
        if self._borrowed:  # after the release, while the device is still open
            steps.append(lambda: self._device.attach_kernel_driver(INTERFACE))
        steps.append(lambda: self._usb.util.dispose_resources(self._device))
        for free in steps:
            try:
                free()
            except Exception:
                pass


def usb_transport(timing: Timing = Timing()) -> StreamTransport:
    """A transport over USB; the link is opened only when the transport connects."""
    return StreamTransport(FloorUsb, timing)
