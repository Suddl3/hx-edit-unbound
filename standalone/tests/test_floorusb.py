"""Tests for floorusb. Every USB object here is a stand-in: nothing reaches a real device or library."""

from __future__ import annotations

import array
import errno
import re
import sys
import threading
import types
from pathlib import Path

import pytest
import usb as pyusb
import usb.core
import usb.util

from hxhost import errors, floorusb
from hxhost.transport import StreamTransport


class USBError(IOError):
    def __init__(self, text="failed", code=None, number=None) -> None:
        super().__init__(number, text)
        self.backend_error_code = code


class USBTimeoutError(USBError):
    pass


class NoBackendError(ValueError):
    pass


class Endpoint:
    def __init__(self, address, attributes=2, size=512) -> None:
        self.bEndpointAddress, self.bmAttributes, self.wMaxPacketSize = address, attributes, size


class Device:
    """A Floor stand-in: records calls, and fails where a test puts an exception."""

    def __init__(self) -> None:
        self.endpoints = [Endpoint(0x81), Endpoint(0x01)]
        self.fail: dict[str, BaseException] = {}
        self.claimed: set[int] = set()
        self.open = False
        self.log: list[tuple] = []
        self.incoming = b""
        self.accept: int | None = None

    def _step(self, name, *details) -> None:
        self.log.append((name, *details))
        if name in self.fail:
            raise self.fail[name]

    def get_active_configuration(self):
        self.open = True
        self._step("configuration")
        interface = self.endpoints
        return {(0, 0): interface}

    def read(self, address, size, timeout):
        self._step("read", address, size, timeout)
        return array.array("B", self.incoming)

    def write(self, address, data, timeout):
        self._step("write", address, bytes(data), timeout)
        return len(data) if self.accept is None else self.accept


class Usb:
    """A stand-in for the pyusb package."""

    def __init__(self, device: Device | None = None, product: int = 0x4248) -> None:
        self.device, self.product = device, product
        self.searches: list[tuple] = []
        self.fail_find: BaseException | None = None
        self.core = types.SimpleNamespace(
            find=self._find, USBError=USBError, USBTimeoutError=USBTimeoutError, NoBackendError=NoBackendError
        )
        self.util = types.SimpleNamespace(
            claim_interface=self._claim, release_interface=self._release, dispose_resources=self._dispose
        )

    def _find(self, idVendor, idProduct, backend=None):
        self.searches.append((idVendor, idProduct, backend))
        if self.fail_find:
            raise self.fail_find
        return self.device if idProduct == self.product else None

    def _claim(self, device, number):
        device._step("claim", number)
        device.claimed.add(number)

    def _release(self, device, number):
        device._step("release", number)
        device.claimed.discard(number)

    def _dispose(self, device):
        device._step("dispose")
        device.claimed.clear()
        device.open = False


@pytest.fixture(autouse=True)
def no_real_usb(monkeypatch):
    """Should code ever import pyusb or libusb-package itself, it gets an empty stand-in."""
    fake = Usb()
    package = types.ModuleType("usb")
    package.core, package.util = fake.core, fake.util
    library = types.ModuleType("libusb_package")
    library.get_libusb1_backend = lambda: "bundled"
    for name, module in {"usb": package, "usb.core": fake.core, "usb.util": fake.util, "libusb_package": library}.items():
        monkeypatch.setitem(sys.modules, name, module)
    return fake


@pytest.fixture(autouse=True)
def on_windows(monkeypatch):
    """The tests are of Windows unless they name another system."""
    monkeypatch.setattr(floorusb, "SYSTEM", "win32")




def open_link(device: Device, **given) -> "floorusb.FloorUsb":
    return floorusb.FloorUsb(usb=Usb(device), backend=lambda: "lib", **given)


# Opening


def test_open_finds_the_floor_and_claims_interface_0():
    device = Device()
    usb = Usb(device)
    link = floorusb.FloorUsb(usb=usb, backend=lambda: "lib")
    assert usb.searches == [(0x0E41, 0x4248, "lib")]
    assert device.claimed == {0}
    assert link.mtu == 512


def test_other_products_are_tried_in_turn():
    usb = Usb(Device(), product=7)
    floorusb.FloorUsb(products=(5, 7), usb=usb, backend=lambda: None)
    assert [search[1] for search in usb.searches] == [5, 7]


def test_defaults_use_the_library_that_comes_with_the_program(no_real_usb):
    no_real_usb.device = Device()
    floorusb.FloorUsb()
    assert no_real_usb.searches[0][2] == "bundled"


@pytest.mark.parametrize("error", [ImportError("none"), OSError("bad dll")])
def test_without_the_bundled_library_one_of_the_pc_is_used(error):
    usb = Usb(Device())

    def backend():
        raise error

    floorusb.FloorUsb(usb=usb, backend=backend)
    assert usb.searches[0][2] is None


def test_pyusb_missing(monkeypatch):
    for name in ("usb", "usb.core", "usb.util"):
        monkeypatch.setitem(sys.modules, name, None)
    with pytest.raises(errors.FloorNotFound):
        floorusb.FloorUsb(backend=lambda: None)


def test_no_library_at_all():
    usb = Usb()
    usb.fail_find = NoBackendError("No backend available")
    with pytest.raises(errors.FloorNotFound):
        floorusb.FloorUsb(usb=usb, backend=lambda: None)


def test_no_device():
    with pytest.raises(errors.FloorNotFound):
        floorusb.FloorUsb(usb=Usb(None), backend=lambda: None)


@pytest.mark.parametrize(
    "endpoints",
    [
        [],
        [Endpoint(0x81)],
        [Endpoint(0x81, attributes=3), Endpoint(0x01, attributes=3)],
        [Endpoint(0x81), Endpoint(0x82), Endpoint(0x01)],
    ],
)
def test_another_kind_of_interface(endpoints):
    device = Device()
    device.endpoints = endpoints
    with pytest.raises(errors.FloorNotFound):
        open_link(device)
    assert not device.claimed and not device.open


@pytest.mark.parametrize(
    "step, error, expected",
    [
        ("claim", USBError("Resource busy", -6, errno.EBUSY), errors.LinkBusy),
        ("claim", USBError("unknown", -99), errors.LinkBusy),
        ("claim", USBError("gone", -4, errno.ENODEV), errors.FloorNotFound),
        ("configuration", USBError("Access denied", -3, errno.EACCES), errors.LinkBusy),
        ("configuration", USBError("busy", -16), errors.LinkBusy),
        ("configuration", USBError("I/O", -1, errno.EIO), errors.FloorNotFound),
        ("configuration", NotImplementedError("wrong driver"), errors.FloorNotFound),
    ],
)
def test_a_failed_opening_leaves_nothing_taken(step, error, expected):
    device = Device()
    device.fail[step] = error
    with pytest.raises(expected):
        open_link(device)
    assert not device.claimed and not device.open


def test_an_interrupted_opening_leaves_nothing_taken():
    device = Device()
    device.fail["claim"] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        open_link(device)
    assert not device.open


# Reading


def test_read_gives_up_to_one_packet_within_the_time():
    device = Device()
    device.incoming = b"abc"
    link = open_link(device)
    assert link.read(1.5) == b"abc"
    assert device.log[-1] == ("read", 0x81, 512, 1500)


@pytest.mark.parametrize("seconds", [0, 0.0001, -1])
def test_a_tiny_time_limit_never_means_wait_for_ever(seconds):
    device = Device()
    open_link(device).read(seconds)
    assert device.log[-1][-1] == 1


@pytest.mark.parametrize(
    "error",
    [
        USBTimeoutError("Operation timed out", -7, errno.ETIMEDOUT),
        USBError("Operation timed out", -7),
        USBError("unknown", -116),
        USBError("unknown", None, errno.ETIMEDOUT),
        USBError("unknown", None, 10060),
        USBError("libusb0-dll:err [_usb_reap_async] timeout error"),
    ],
)
def test_a_time_out_in_any_form_gives_no_bytes(error):
    device = Device()
    link = open_link(device)
    device.fail["read"] = error
    assert link.read(0.1) == b""


@pytest.mark.parametrize("error", [USBError("No such device", -4, errno.ENODEV), USBError("Pipe error", -9, errno.EPIPE)])
def test_a_failed_read_loses_the_link(error):
    device = Device()
    link = open_link(device)
    device.fail["read"] = error
    with pytest.raises(errors.LinkLost):
        link.read(0.1)


# Writing


def test_write_sends_all_bytes_within_5_seconds():
    device = Device()
    open_link(device).write(bytearray(b"x" * 2000))
    assert device.log[-1] == ("write", 0x01, b"x" * 2000, 5000)


def test_a_short_write_loses_the_link():
    device = Device()
    device.accept = 3
    with pytest.raises(errors.LinkLost):
        open_link(device).write(b"abcdef")


@pytest.mark.parametrize("error", [USBTimeoutError("timed out", -7), USBError("No such device", -4, errno.ENODEV)])
def test_a_failed_write_loses_the_link(error):
    device = Device()
    link = open_link(device)
    device.fail["write"] = error
    with pytest.raises(errors.LinkLost):
        link.write(b"abc")


# Closing


def test_close_frees_the_device_and_may_be_repeated():
    device = Device()
    link = open_link(device)
    link.close()
    link.close()
    assert not device.claimed and not device.open
    assert [step[0] for step in device.log].count("dispose") == 1


@pytest.mark.parametrize("error", [USBError("No such device", -4, errno.ENODEV), ValueError("gone")])
def test_close_never_fails_when_unplugged(error):
    device = Device()
    link = open_link(device)
    device.fail["release"] = device.fail["dispose"] = error
    link.close()


def test_a_closed_link_does_not_take_the_device_again():
    device = Device()
    link = open_link(device)
    link.close()
    steps = len(device.log)
    with pytest.raises(errors.LinkLost):
        link.read(0.1)
    with pytest.raises(errors.LinkLost):
        link.write(b"abc")
    assert len(device.log) == steps


@pytest.mark.parametrize("call", [lambda link: link.read(1), lambda link: link.write(b"abc")], ids=["read", "write"])
def test_close_waits_for_a_transfer_in_progress(call):
    """pyusb reopens a disposed device on the next transfer, so the two must not overlap."""
    device = Device()
    link = open_link(device)
    started, finish = threading.Event(), threading.Event()

    def held(name, *details):
        device.log.append((name, *details))
        if name in ("read", "write"):
            started.set()
            assert finish.wait(5)

    device._step = held
    worker = threading.Thread(target=call, args=(link,))
    worker.start()
    assert started.wait(5)
    closer = threading.Thread(target=link.close)
    closer.start()
    closer.join(0.1)
    assert closer.is_alive() and "dispose" not in [step[0] for step in device.log]
    finish.set()
    worker.join(5)
    closer.join(5)
    assert device.log[-1][0] == "dispose"


# For the callers


def test_the_transport_opens_nothing_until_it_connects(no_real_usb):
    timing = object()
    made = floorusb.usb_transport(timing)
    assert isinstance(made, StreamTransport) and made._timing is timing
    assert made._open_link is floorusb.FloorUsb
    assert no_real_usb.searches == []


# Linux and macOS. These run the real pyusb over a made-up backend (the part that would talk to libusb).


def usb_error(code, number, text="failed"):
    return pyusb.core.USBError(text, code, number)


DENIED = usb_error(-3, errno.EACCES, "Access denied (insufficient permissions)")
BUSY = usb_error(-6, errno.EBUSY, "Resource busy")
GONE = usb_error(-4, errno.ENODEV, "No such device")
UNSUPPORTED = NotImplementedError("Operation not supported or unimplemented on this platform")


def described(**fields):
    return types.SimpleNamespace(**fields, extra_descriptors=[])


class Backend:
    """A made-up libusb with one Floor. Interface 0 may be held by a kernel driver; a test makes any call fail."""

    intr_read = intr_write = iso_read = iso_write = None  # (pyusb names them all before it picks bulk)

    def __init__(self, driver: bool = False, configuration: int = 1) -> None:
        self.driver, self.configuration = driver, configuration
        self.fail: dict[str, BaseException] = {}
        self.calls: list[str] = []
        self.claimed: set[int] = set()
        self.open = 0

    def _call(self, name):
        self.calls.append(name)
        if name in self.fail:
            raise self.fail[name]

    def enumerate_devices(self):
        yield "floor"

    def get_device_descriptor(self, dev):
        return described(
            bLength=18, bDescriptorType=1, bcdUSB=0x200, bDeviceClass=0, bDeviceSubClass=0, bDeviceProtocol=0, bMaxPacketSize0=64,
            idVendor=0x0E41, idProduct=0x4248, bcdDevice=0, iManufacturer=0, iProduct=0, iSerialNumber=0, bNumConfigurations=1,
            address=1, bus=1, port_number=1, port_numbers=(1,), speed=3,
        )

    def get_configuration_descriptor(self, dev, config):
        return described(
            bLength=9, bDescriptorType=2, wTotalLength=32, bNumInterfaces=1, bConfigurationValue=1, iConfiguration=0,
            bmAttributes=0x80, bMaxPower=50,
        )

    def get_interface_descriptor(self, dev, intf, alt, config):
        if intf or alt:
            raise IndexError("no such interface")
        return described(
            bLength=9, bDescriptorType=4, bInterfaceNumber=0, bAlternateSetting=0, bNumEndpoints=2, bInterfaceClass=255,
            bInterfaceSubClass=0, bInterfaceProtocol=0, iInterface=0,
        )

    def get_endpoint_descriptor(self, dev, ep, intf, alt, config):
        return described(
            bLength=7, bDescriptorType=5, bEndpointAddress=(0x81, 0x01)[ep], bmAttributes=2, wMaxPacketSize=512, bInterval=0,
            bRefresh=0, bSynchAddress=0,
        )

    def open_device(self, dev):
        self._call("open")
        self.open += 1
        return "handle"

    def close_device(self, handle):
        self._call("close")
        self.open -= 1

    def get_configuration(self, handle):
        self._call("get_configuration")
        return self.configuration

    def set_configuration(self, handle, value):
        self._call("set_configuration")
        self.configuration = value

    def is_kernel_driver_active(self, handle, intf):
        self._call("driver_active")
        return self.driver

    def detach_kernel_driver(self, handle, intf):
        self._call("detach")
        assert intf == 0 and self.driver
        self.driver = False

    def attach_kernel_driver(self, handle, intf):
        self._call("attach")
        assert intf == 0 and not self.claimed, "the driver cannot take an interface that is still claimed"
        self.driver = True

    def claim_interface(self, handle, intf):
        self._call("claim")
        if self.driver:
            raise usb_error(-6, errno.EBUSY, "Resource busy")
        self.claimed.add(intf)

    def release_interface(self, handle, intf):
        self._call("release")
        self.claimed.discard(intf)

    def bulk_read(self, handle, address, intf, buffer, timeout):
        self._call("read")
        return 0

    def bulk_write(self, handle, address, intf, data, timeout):
        self._call("write")
        return len(data)

    def reset_device(self, handle):
        raise AssertionError("a reset would cut the Floor's sound")


def on(system, backend):
    return floorusb.FloorUsb(usb=pyusb, backend=lambda: backend, system=system)


def left_alone(backend, driver: bool) -> bool:
    return not backend.claimed and backend.open == 0 and backend.driver == driver


@pytest.mark.parametrize("system", ["linux", "darwin"])
@pytest.mark.parametrize("driver", [True, False])
def test_the_driver_is_borrowed_and_given_back(system, driver):
    backend = Backend(driver)
    link = on(system, backend)
    assert backend.claimed == {0} and not backend.driver
    link.write(b"abc")
    link.close()
    link.close()
    assert left_alone(backend, driver)
    assert backend.calls.count("detach") == backend.calls.count("attach") == int(driver)
    assert "set_configuration" not in backend.calls


@pytest.mark.parametrize("step", ["driver_active", "detach"])
@pytest.mark.parametrize("error", [UNSUPPORTED, DENIED])
def test_where_the_system_cannot_detach_it_goes_on(step, error):
    backend = Backend()  # no driver is really in the way of the claim
    backend.fail[step] = error
    if step == "detach":
        backend.is_kernel_driver_active = lambda handle, intf: True
    link = on("darwin", backend)
    assert backend.claimed == {0} and step in backend.calls
    link.close()
    assert "attach" not in backend.calls and backend.open == 0


def test_windows_never_asks_about_drivers():
    backend = Backend()
    on("win32", backend).close()
    assert not {"driver_active", "detach", "attach", "set_configuration"} & set(backend.calls)


@pytest.mark.parametrize("system", ["linux", "darwin"])
def test_a_floor_with_no_active_configuration_gets_one(system):
    backend = Backend(configuration=0)
    on(system, backend).close()
    assert backend.calls.count("set_configuration") == 1 and left_alone(backend, False)


def test_windows_sets_no_configuration():
    backend = Backend(configuration=0)
    with pytest.raises(errors.FloorNotFound):
        on("win32", backend)
    assert "set_configuration" not in backend.calls and backend.open == 0


@pytest.mark.parametrize("step", ["open", "claim"])
def test_linux_without_permission_says_what_to_do(step):
    backend = Backend(driver=True)
    backend.fail[step] = DENIED
    with pytest.raises(floorusb.ForThePlayer) as raised:
        on("linux", backend)
    assert isinstance(raised.value, errors.FloorNotFound)
    assert "Help > Access to the Floor" in str(raised.value)
    assert left_alone(backend, True)


def test_the_window_knows_that_message_and_shows_the_command_for_no_other():
    script = (Path(__file__).parents[1] / "app" / "lib" / "usbaccess.js").read_text(encoding="utf-8")
    known = re.search(r"DENIED = '([^']+)'", script)[1]
    assert floorusb.NO_PERMISSION.startswith(known) and known not in floorusb.NO_LIBRARY


@pytest.mark.parametrize("system", ["win32", "darwin"])
@pytest.mark.parametrize("step", ["open", "claim"])
def test_elsewhere_access_denied_means_in_use(system, step):
    backend = Backend()
    backend.fail[step] = DENIED
    with pytest.raises(errors.LinkBusy):
        on(system, backend)
    assert left_alone(backend, False)


@pytest.mark.parametrize("system", ["linux", "darwin"])
@pytest.mark.parametrize("step", ["open", "claim"])
def test_busy_is_in_use_and_the_driver_comes_back(system, step):
    backend = Backend(driver=True)
    backend.fail[step] = BUSY
    with pytest.raises(errors.LinkBusy):
        on(system, backend)
    assert left_alone(backend, True)


def test_an_interrupted_opening_gives_the_driver_back():
    backend = Backend(driver=True)
    backend.fail["claim"] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        on("linux", backend)
    assert left_alone(backend, True)


@pytest.mark.parametrize("step", ["read", "write"])
def test_the_driver_comes_back_after_a_failed_transfer(step):
    backend = Backend(driver=True)
    link = on("linux", backend)
    backend.fail[step] = usb_error(-1, errno.EIO, "Input/output error")
    with pytest.raises(errors.LinkLost):
        link.read(0.1) if step == "read" else link.write(b"abc")
    link.close()
    assert left_alone(backend, True)


def test_unplugged_closing_does_not_fail():
    backend = Backend(driver=True)
    link = on("linux", backend)
    backend.fail.update(read=GONE, release=GONE, attach=GONE)
    with pytest.raises(errors.LinkLost):
        link.read(0.1)
    link.close()
    assert backend.open == 0


@pytest.mark.parametrize("system", ["linux", "darwin"])
def test_without_libusb_the_player_is_told_what_to_do(system, monkeypatch):
    fake = Usb()
    fake.fail_find = NoBackendError("No backend available")
    with pytest.raises(floorusb.ForThePlayer, match="libusb"):
        floorusb.FloorUsb(usb=fake, backend=lambda: None, system=system)
    for name in ("usb", "usb.core", "usb.util"):
        monkeypatch.setitem(sys.modules, name, None)
    with pytest.raises(floorusb.ForThePlayer, match="Unpack the program again"):
        floorusb.FloorUsb(backend=lambda: None, system=system)


def test_windows_keeps_its_words_without_libusb():
    fake = Usb()
    fake.fail_find = NoBackendError("No backend available")
    with pytest.raises(errors.FloorNotFound, match="^no libusb library is available$"):
        floorusb.FloorUsb(usb=fake, backend=lambda: None)
