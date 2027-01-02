"""HX Unbound's own Floor code (src/floor_store_live.py, floor_settings_change.py, floor_metronome.py) over our link.

That code calls exports(name, *args), which in HX Edit are the exports of two scripts that send through HX Edit's link.
ToolLink is the same callable over a Transport: the same names, arguments and answers, so the code runs as it is.

An answer is {rc: 0, result: hex} (MessagePack), {rc: 0, nil: True} (no result; from the store: the link closed),
{rc: n} (the Floor's error), {rc: n, local: words} (no usable answer; the request may have been done),
{lost: True, why} (settings: the link broke, it may have been done) or {refused, why} (nothing was sent).
"""
from __future__ import annotations

from collections.abc import Callable, Iterable

from . import wire
from .errors import AnswerTimeout, FloorError, LinkLost, NoTurn, Refused
from .protocol import Ed, K, Lib, Service
from .transport import Transport

STORE = 0x13                    # on the librarian service
IDENTIFY = 0x4F                 # on the editor service
READ, WRITE = Ed.READ_SETTING, Ed.WRITE_SETTING
TURN = 0.5                      # s to wait for the editor's own requests; then "busy", which the callers try again
ANSWER = 5.0                    # s for the Floor's answer; the callers give a call up after 8
MOST_PARAMS = 4096
MOST_VALUE = 0xFFFF             # of a stock setting, or the metronome's number
PACKS = frozenset({58, 59, 62, 63, 120, 121, 123, 124, 125, 130, 131, 132})     # settings that hold Unbound's words
PACK_MARK = 0xA                 # bits 27 to 31 of such a word
NO_ANSWER = {"rc": -28, "local": "no answer from the Floor in time"}
NO_CODE = {"rc": -1000, "local": "an error answer without a code"}
NOT_CONNECTED = {"refused": "not-ready", "why": "not-connected"}


def _whole(value: object, most: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= most


def _may_send(command: int, number: int, value: object) -> bool:
    """The last check before a setting goes out: nothing but what the two callers have a use for."""
    if command == READ:
        return value is None
    pack = number in PACKS and _whole(value, 0xFFFFFFFF) and value >> 27 == PACK_MARK
    return isinstance(value, bool) or _whole(value, MOST_VALUE) or pack


class ToolLink:
    """The exports. Any thread may call; requests take turns with the editor's own.

    busy() tells that a job of many librarian requests is under way (an IR import): the store waits then.
    pause(on, seconds) asks such jobs not to start while a store session runs.
    users(number, variant) tells which blocks play a store number, as namView.storeUsers does.
    closing() tells that the program ends: the store session under way goes on, no other begins.
    """

    def __init__(self, transport: Transport, *, busy: Callable[[], bool] = lambda: False,
                 pause: Callable[[bool, float], None] = lambda on, seconds: None,
                 users: Callable[[int, str], dict] = lambda number, variant: {"state": "unknown", "reason": "no-view"},
                 closing: Callable[[], bool] = lambda: False):
        self._transport, self._busy, self._pause, self._closing = transport, busy, pause, closing
        self._sent = 0
        self._exports = {
            "floor_store_status": self._store_status, "floor_store_request": self._store_request,
            "floor_store_pause": self._store_pause, "floor_store_users": users,
            "floor_setting_status": self._status, "floor_setting_request": self._setting_request,
        }

    def __call__(self, name: str, *args: object) -> object:
        return self._exports[name](*args)

    def _status(self) -> dict:
        return {"ready": True} if self._transport.connected else {"ready": False, "why": "not-connected"}

    # -- the capture store
    def _store_status(self) -> dict:
        if self._closing():
            return {"ready": False, "why": "detached", "sending": False, "sent": self._sent}
        said = {"ready": False, "why": "busy"} if self._transport.connected and self._busy() else self._status()
        return {**said, "sending": False, "sent": self._sent}

    def _store_pause(self, on: bool, seconds: float) -> bool:
        self._pause(on, seconds)
        return True

    def _store_request(self, packed: str) -> dict:
        try:
            body = bytes.fromhex(packed)
            params = wire.unpack(body)
        except (ValueError, TypeError, wire.WireError):
            params = None
        if not isinstance(params, dict) or len(body) > MOST_PARAMS:
            return {"refused": "bad", "why": "params"}
        if self._busy():
            return {"refused": "busy", "why": "unbound"}
        self._sent += 1
        return self._send(Service.LIBRARIAN, STORE, params, closed={"rc": 0, "nil": True})

    # -- settings, and the metronome's number
    def _setting_request(self, command: int, number: int, value: object = None) -> dict:
        if command not in (READ, WRITE) or not _whole(number, MOST_VALUE) or not _may_send(command, number, value):
            return {"refused": "bad", "why": "params"}
        params = {int(K.SETTING): number} | ({int(K.VALUE): value} if command == WRITE else {})
        return self._send(Service.EDITOR, command, params, closed={"lost": True, "why": "link"})

    def _send(self, service: int, cmd: int, params: dict, closed: dict) -> dict:
        if not self._transport.connected:
            return dict(NOT_CONNECTED)
        try:
            result = self._transport.request(service, cmd, params, timeout=ANSWER, turn=TURN)
        except NoTurn:
            return {"refused": "busy", "why": "editor"}
        except Refused as error:
            known = isinstance(error.error, int) and not isinstance(error.error, bool) and error.error != 0
            return {"rc": error.error} if known else dict(NO_CODE)
        except AnswerTimeout:
            return dict(NO_ANSWER)
        except LinkLost:                                # perhaps after it was sent
            return dict(closed)
        return {"rc": 0, "nil": True} if result is None else {"rc": 0, "result": wire.pack(result).hex()}


class ToolChannel:
    """One service in the form of hx_ctl.Channel, for code that is given an open channel (floor_settings.Reading)."""

    def __init__(self, transport: Transport, service: int):
        self._transport, self._service = transport, service

    def request(self, cmd: int, params: object = None, timeout: float | None = None, pending_wait: float = 0) -> object:
        return self._transport.request(self._service, cmd, params, timeout)


def read_floor(transport: Transport, reading: object = None, unsaid: Callable[[str], None] = lambda why: None) -> object | None:
    """What the Floor's firmware says of itself (a floor_firmware.FloorFirmware), or None: stock, or not understood.

    reading: a floor_settings.Reading, which then takes the settings too, as at the start of HX Edit Unbound.
    unsaid: called where the Floor did not say it: "silent", or "strange" for an answer that is not understood. A stock one refuses.
    """
    import floor_firmware
    import floor_settings
    channel = ToolChannel(transport, Service.EDITOR)
    try:
        reply = channel.request(IDENTIFY, None)
    except Refused:
        return None
    except AnswerTimeout:
        unsaid("silent")
        return None
    identity = floor_firmware._identity(reply)
    firmware = floor_firmware.from_identity(identity)
    if firmware is None:
        unsaid("strange")
    if firmware is not None and reading is not None:
        reading.take(channel, floor_settings.FLOOR_PRODUCT, identity)
    return firmware


def preset_lists(transport: Transport) -> Callable[..., dict]:
    """floor_presets.read_lists over our link: the `read` of floor_send.fresh_numbers."""
    def read(setlists: Iterable[int], settings: object = None) -> dict:
        import floor_presets
        found = {}
        for setlist in setlists:
            try:
                with transport.between_loads():
                    answer = transport.request(Service.LIBRARIAN, Lib.PRESET_NAMES, {int(K.SETLIST): setlist})
            except LinkLost:
                break
            except FloorError:
                continue
            listed = floor_presets.parse_list(setlist, answer)
            if listed is not None:
                found[setlist] = listed
        return found
    return read
