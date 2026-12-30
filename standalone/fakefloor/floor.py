"""The Floor's memory and its answers and notices, in the order the recordings show.

Not recorded, so assumed here: IR commands are refused outside a job, as are a write to a used slot and a read of an
empty one; clearing an empty slot does nothing; loading a preset answers and tells like a written edit buffer; moving a block sends no
notice; a change by foot sends the notices of the same change by command; a damaged preset is loaded as it is, with no word of what it holds.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from hxhost import irfile, wire
from hxhost.protocol import (LOOPER_TYPE, PRESETS_PER_SETLIST, TEMPO_SETTING, Ed, K, Lib, N, Service, Status, Sub)
from hxhost.transport import StreamTransport, Timing

from .assign import Assignments
from .favourites import Favourites, made_favourite
from .blobs import BlobTools, SimpleBlobs
from .link import FAST, FakeLink

EMPTY_NAME = "New Preset"
REFUSED = 0xFF
BAD_REQUEST = -1


@dataclass
class StoredPreset:
    name: str
    blob: bytes


class Refusal(Exception):
    """Raised by a handler with the Floor's error number."""


class Silence(Exception):
    """Raised by a handler: the Floor does not answer."""


class FakeFloor:
    """Blocks 0 and 9 of the made-up presets are the input and the output.

    setlists: names; presets: {(setlist, preset): StoredPreset}; settings: {number: value}; irs: {slot: (name, hash)}.

    Change these before connecting, or through the foot_ methods. requests lists every (service, command, params) taken.
    """

    def __init__(self, blobs: BlobTools | None = None, presets: dict[tuple[int, int], StoredPreset] | None = None,
                 blank: bytes | None = None):
        self.blobs = blobs or SimpleBlobs()
        if blobs is not None and (presets is None or blank is None):
            raise ValueError("BlobTools of your own need presets and a blank blob of the same kind")
        if presets is None:
            presets = {(0, n): StoredPreset(f"Made Up {n}", self.blobs.make(
                {0: 1, 1: 100 + n, 3: 200 + n, 5: 300 + n, 9: 2}, snapshot_blocks=[3], sources=[(1, 12), (3, 7)])) for n in range(3)}
        self.presets = presets
        self.blank = blank if blank is not None else self.blobs.make({0: 1, 9: 2})
        self.setlists = ["ONE", "TWO", "THREE"]
        self.irs = {0: ("Room", irfile.digest(bytes(irfile.BYTES)))}
        self.ir_samples: dict[int, bytes] = {0: bytes(irfile.BYTES)}
        self.in_job = False
        self.stores: Callable[[bytes], bytes] = lambda blob: blob       # what a stored preset becomes: the Floor rewrites it
        self.favourites = [("Fav", made_favourite(380))]     # (name, block entry)
        self.settings: dict[int, object] = {14: 1, 15: 120.0, 27: False, 33: True, 73: 0, 78: False, 128: 0, 136: 0,
                                           250: 0, 251: 2, 324: 0, 325: 2}
        self.tempo = 120.0
        self.loads = [0, 0]                             # what it says of its DSPs
        self.settings.update(enumerate([110.0, 0.7, 0.0, 2000.0, 0.7, 0.0, 8000.0, 0.7, 0.0, 19.9, 20100.0, 0.0, 3], 190))
        self.settings[203] = False                      # (the Global EQ: 190..203)
        self.setlist, self.preset = next(iter(presets), (0, 0))
        stored = presets.get((self.setlist, self.preset))
        self._lock = threading.RLock()
        self._unseen: list[tuple] = []                  # (when, change): of the edit buffer, without a notice
        self.name, self.buffer = (stored.name, stored.blob) if stored else (EMPTY_NAME, self.blank)
        self.edited = False
        self.selected: int | None = None
        self.requests: list[tuple[int, int, object]] = []
        self.load_takes = 0.0                           # seconds from the notice that a preset is being loaded to the one that it is (0.6 was seen)
        self.snapshot_takes = 0.0                       # seconds from the notice that a snapshot begins to the one that it is done (0.14 was seen)
        self.loaded_after = 0.0                         # seconds from an answered load or write to its notice (0.7 was seen)
        self.relabel_after = 0.1                        # seconds from a written buffer to the Floor's own labels in it
        self.finish_late = False                        # FINISHED after the assignment notices; the recordings show both
        self.link: FakeLink | None = None
        self._copied: tuple[bytes, int] | None = None
        self._refuse: dict[int, int] = {}
        self._delay: dict[int, float] = {}
        self._mute: set[int] = set()
        self.takes: dict[int, float] = {}               # command: seconds the Floor works on it, and on nothing else
        self.tool_port = False                          # a build with HX Unbound's second editor port
        self._away_until = self._stale_until = 0.0
        self._editor = {
            Ed.CURRENT: self._current, Ed.READ_BUFFER: lambda p: self.buffer, Ed.WRITE_BUFFER: self._write_buffer,
            Ed.LOAD_PRESET: self._load, Ed.STORE_BUFFER: self._store, Ed.READ_SETTING: self._read_setting,
            Ed.WRITE_SETTING: self._write_setting,
            Ed.ALL_SETTINGS: self._all_settings, Ed.GLOBAL_EQ: self._read_eq, Ed.READ_63: lambda p: {0x3F: False},
            Ed.SELECT_BLOCK: self._select, Ed.SET_VALUE: self._set_value, Ed.SET_BYPASS: self._set_bypass,
            Ed.SET_MODEL: self._set_model, Ed.ADD_BLOCK: self._add_block, Ed.CLEAR_BLOCK: self._clear_block,
            Ed.MOVE_BLOCK: self._move_block, Ed.SELECT_SNAPSHOT: self._select_snapshot,
            Ed.COPY_SNAPSHOT: self._copy_snapshot, Ed.PASTE_SNAPSHOT: self._paste_snapshot,
        }
        self._librarian = {
            Lib.JOB_END: self._end_job, Lib.JOB_BEGIN: self._begin_job, Lib.IR_WRITE: self._write_ir,
            Lib.IR_HEADER: self._ir_header, Lib.IR_SAMPLES: self._read_ir, Lib.IR_CLEAR: self._clear_ir,
            Lib.SETLISTS: self._setlists, Lib.PRESET_NAMES: self._names,
            Lib.READ_PRESET: self._read_stored, Lib.RENAME_PRESET: self._rename,
            Lib.WRITE_PRESET: self._write_stored, Lib.IRS: self._irs,
        }
        Assignments(self)
        self.favourite_commands = Favourites(self)

    # -- connecting
    def transport(self, timing: Timing = FAST) -> StreamTransport:
        """A transport to this Floor; it goes through real frames and streams."""
        return StreamTransport(self.open_link, timing)

    def open_link(self) -> FakeLink:
        """The link factory for a StreamTransport."""
        from hxhost.errors import FloorNotFound
        if time.monotonic() < self._away_until:
            raise FloorNotFound("no Floor (it is away)")
        self.link = FakeLink(self._request, self._stale_until, lock=self._lock, tool_port=self.tool_port)
        return self.link

    def serve(self, service: int, cmd: int, handler: Callable[[dict], object]) -> None:
        """A command of another part of the Floor: handler(params) gives the result, or raises Refusal or Silence."""
        (self._editor if service == Service.EDITOR else self._librarian)[cmd] = handler

    # -- trouble on demand
    def lose_link(self, away: float = 0.0, stale: float = 0.0) -> None:
        """Pulls the cable. away: seconds until it can be found again; stale: seconds it then ignores new streams."""
        self._away_until, self._stale_until = time.monotonic() + away, time.monotonic() + stale
        self.link.break_off("the cable was pulled")

    def come_back(self) -> None:
        """The cable is in again, whatever `away` said."""
        self._away_until = 0.0

    def change_unseen(self, seconds: float, change: Callable[[bytes], bytes]) -> None:
        """The Floor makes this of its edit buffer in so many seconds and tells nobody, as with its own labels after a write. By the clock,
        not by a thread of ours, which a busy machine may run later than the look the editor takes for it."""
        with self._lock:
            self._unseen = sorted([*self._unseen, (time.monotonic() + seconds, change)], key=lambda one: one[0])

    def go_silent(self) -> None:
        """The Floor hangs: takes everything and says nothing."""
        self.link.silent = True

    def refuse(self, cmd: int, error: int = BAD_REQUEST) -> None:
        """The next such command is refused and changes nothing."""
        self._refuse[cmd] = error

    def answer_late(self, cmd: int, seconds: float) -> None:
        """The next such command is done at once, but its answer comes later; its notices do not wait."""
        self._delay[cmd] = seconds

    def never_answer(self, cmd: int) -> None:
        """The next such command gets no answer."""
        self._mute.add(cmd)

    # -- by foot, at the unit
    def foot_bypass(self, block: int, on: bool) -> None:
        with self._lock:
            self._bypass(block, on)

    def foot_value(self, block: int, param: int, value: object, sub: int = 0) -> None:
        with self._lock:
            self._value({K.BLOCK: block, K.FLAG_1D: True, K.SUB: sub, K.PARAM: param, K.VALUE: value})

    def foot_snapshot(self, snapshot: int) -> None:
        with self._lock:
            self._change_snapshot(snapshot)

    def foot_preset(self, setlist: int, preset: int) -> None:
        with self._lock:
            self._load_stored(setlist, preset, None)

    def foot_setting(self, setting: int, value: object) -> None:
        with self._lock:
            self._put_setting(setting, value)

    def tell(self, content: object) -> None:
        """Sends any body on the notice stream."""
        self._tell_raw(wire.pack(content))

    # -- requests
    def _request(self, service: int, body: bytes, port: int) -> None:
        with self._lock:
            request = wire.unpack(body)
            number, cmd, params = request[K.SEQ], request[K.CMD], request[K.PARAMS]
            self.requests.append((service, cmd, params))
            handler = (self._editor if service == Service.EDITOR else self._librarian).get(cmd)
            self._reply = (service, number, cmd, port)
            time.sleep(self.takes.get(cmd, 0.0))
            before = (self.buffer, self.edited)
            try:
                if handler is None or cmd in self._refuse:
                    raise Refusal(self._refuse.pop(cmd, BAD_REQUEST))
                result = handler(params)
            except Silence:
                self._reply = None
            except Refusal as refusal:
                self._answer(REFUSED, {K.ERROR: refusal.args[0]})
            except (KeyError, IndexError, ValueError, TypeError):
                self.buffer, self.edited = before
                self._answer(REFUSED, {K.ERROR: BAD_REQUEST})
            else:
                self._answer(Status.DONE, result)

    def _answer(self, status: int, result: object = None) -> None:
        """Answers the request in hand, once; handlers call it before the notices they cause."""
        if self._reply is None:
            return
        (service, number, cmd, port), self._reply = self._reply, None
        if cmd in self._mute:
            self._mute.remove(cmd)
            return
        self.link.send(service, wire.pack({int(K.SEQ): number, int(K.STATUS): int(status), int(K.RESULT): result}),
                       self._delay.pop(cmd, 0.0), port)

    def _tell(self, kind: int, data: object) -> None:
        self._tell_raw(wire.pack({int(K.NOTICE): int(kind), int(K.DATA): data}))

    def _tell_raw(self, body: bytes) -> None:
        if self.link is not None:
            self.link.send(Service.NOTICES, body)

    def _tell_block(self, sub: int, fields: object) -> None:
        self._tell(N.BLOCK, _nested(0, 5, sub, fields))

    # -- lists
    def _setlists(self, _):
        return [{n: name.encode()} for n, name in enumerate(self.setlists)]

    def _names(self, p):
        setlist = p[K.SETLIST]
        self.setlists[setlist]
        # (as on a Floor whose setlist was reordered: the number of an entry is not its place)
        return [{setlist * PRESETS_PER_SETLIST + (n + 5) % PRESETS_PER_SETLIST: {
            K.NAME: wire.to_name(self.presets[setlist, n].name if (setlist, n) in self.presets else EMPTY_NAME),
            0x7B: False, 0x7C: False, 0x7D: 0}} for n in range(PRESETS_PER_SETLIST)]

    def _irs(self, _):
        return [{K.IR_SLOT: slot, K.NAME: wire.to_name(name), 0x7B: False, 0x7C: False, 0x7D: 0, K.HASH: digest}
                for slot, (name, digest) in sorted(self.irs.items())]

    # -- IR jobs
    def _begin_job(self, _):
        self.in_job = True

    def _end_job(self, _):
        self.in_job = False

    def _slot(self, p: dict, used: bool | None = None) -> int:
        slot = p[K.IR_SLOT]
        if not self.in_job or not 0 <= slot < 128 or used is not None and (slot in self.irs) != used:
            raise ValueError("no job, no such slot, or the slot is not as it must be")
        return slot

    def _write_ir(self, p):
        slot, samples = self._slot(p, used=False), p[K.BLOB]
        if len(samples) != irfile.BYTES or irfile.checksum(samples) != p[K.CHECKSUM]:
            raise ValueError("wrong length or checksum")
        number = self._reply[1]
        self._answer(Status.ACCEPTED)
        self.irs[slot] = (wire.from_name(p[K.NAME]), irfile.digest(samples))
        self.ir_samples[slot] = samples
        self._tell(N.LIBRARIAN_FINISHED, {K.SEQ: number, K.STATUS: 0, K.RESULT: None})

    def _ir_header(self, p):
        slot = self._slot(p, used=True)
        return {K.IR_SLOT: slot, K.CHECKSUM: irfile.checksum(self.ir_samples[slot]),
                K.NAME: wire.to_name(self.irs[slot][0]), K.IR_72: 1, K.IR_73: 3, K.ENTRY_7B: False,
                K.ENTRY_7C: False, K.ENTRY_7D: 0}

    def _read_ir(self, p):
        return self.ir_samples[self._slot(p, used=True)]

    def _clear_ir(self, p):
        slot = self._slot(p)
        self.irs.pop(slot, None)
        self.ir_samples.pop(slot, None)

    def _read_stored(self, p):
        stored = self.presets.get((p[K.SETLIST], p[K.PRESET]))
        return stored.blob if stored else None

    def _rename(self, p):
        place, number = (p[K.SETLIST], p[K.PRESET]), self._reply[1]
        stored = self.presets[place]
        self._answer(Status.ACCEPTED)
        self.presets[place] = StoredPreset(wire.from_name(p[K.NAME]), stored.blob)
        if place == (self.setlist, self.preset):
            self.name = self.presets[place].name
        self._tell(N.LIBRARIAN_FINISHED, {K.SEQ: number, K.STATUS: 0, K.RESULT: None})
        self._tell(N.PRESET_NAMED, _nested(1, 1, 8, {K.SETLIST: place[0], K.PRESET: place[1], K.NAME: p[K.NAME]}))

    def _write_stored(self, p):
        place, number = (p[K.SETLIST], p[K.PRESET]), self._reply[1]
        if not self.in_job or not 0 <= place[1] < PRESETS_PER_SETLIST:
            raise ValueError("no job, or no such place")
        self.setlists[place[0]]
        self.blobs.check(p[K.BLOB])
        self._reply = None                              # (no answer but the notice)
        self.presets[place] = StoredPreset(wire.from_name(p[K.NAME]), self.stores(p[K.BLOB]))
        self._tell(N.PRESET_NAMED, _nested(1, 1, 8, {K.SETLIST: place[0], K.PRESET: place[1], K.NAME: p[K.NAME]}))
        self._tell(N.LIBRARIAN_FINISHED, {K.SEQ: number, K.STATUS: 0, K.RESULT: None})

    # -- settings
    def _read_setting(self, p):
        return {K.SETTING: p[K.SETTING], K.VALUE: self.settings[p[K.SETTING]]}

    def _write_setting(self, p):
        self._put_setting(p[K.SETTING], p[K.VALUE])

    def _put_setting(self, setting: int, value: object) -> None:
        """The tempo stands in the edit buffer, not among the settings."""
        if setting == TEMPO_SETTING:
            self.tempo = value
            self._change(self.blobs.set_tempo(self.buffer, value))
        else:
            self.settings[setting] = value
        self._tell(N.SETTING, _nested(0, 9, 25, {K.SETTING: setting, K.VALUE: value}))

    def _all_settings(self, _):
        return wire.pack({2: [{n: value} for n, value in sorted(self.settings.items())]})

    def _read_eq(self, _):
        return {K.EQ_ON: self.settings[203], K.EQ_VALUES: [self.settings[n] for n in range(190, 203)]}

    # -- the edit buffer
    def _current(self, _):
        return {K.SETLIST: self.setlist, K.PRESET: self.preset, K.NAME: wire.to_name(self.name), K.EDITED: self.edited,
                K.LOADS: self.loads, K.SNAPSHOT: self.blobs.snapshot(self.buffer) if self._whole() else 0, 0x7B: 0}

    def _whole(self) -> bool:
        try:
            self.blobs.snapshot(self.buffer)
        except ValueError:
            return False
        return True

    def _write_buffer(self, p):
        self.blobs.check(p[K.BLOB])
        number = self._reply[1]
        self._answer(Status.ACCEPTED)
        self.buffer, self.edited = p[K.BLOB], True
        self.change_unseen(self.relabel_after, self.blobs.relabel)
        self._tell_loaded(number)

    @property
    def buffer(self) -> bytes:
        """The edit buffer, with the changes of change_unseen() that are due."""
        with self._lock:
            while self._unseen and self._unseen[0][0] <= time.monotonic():
                self._buffer = self._unseen.pop(0)[1](self._buffer)
            return self._buffer

    @buffer.setter
    def buffer(self, blob: bytes) -> None:
        with self._lock:
            self._buffer = blob

    def _load(self, p):
        self.setlists[p[K.SETLIST]]
        if not 0 <= p[K.PRESET] < PRESETS_PER_SETLIST:
            raise ValueError("no such place")
        number = self._reply[1]
        self._answer(Status.ACCEPTED)
        self._load_stored(p[K.SETLIST], p[K.PRESET], number)

    def _load_stored(self, setlist: int, preset: int, number: int | None) -> None:
        """As recorded: a load has no BUFFER_LOADED, but a notice when it begins and one when it is done."""
        place = {K.SETLIST: setlist, K.PRESET: preset}
        self._tell(N.PRESET_LOADS, _nested(1, 1, 5, place))
        self._take_stored(setlist, preset)
        self._tell_buffer(number)
        self._tell(N.SETTING, _nested(0, 9, 25, {K.SETTING: 28, K.VALUE: preset}))
        self._tell_after(self.load_takes, N.PRESET_LOADED, _nested(1, 1, 6, place))

    def _take_stored(self, setlist: int, preset: int) -> None:
        stored = self.presets.get((setlist, preset)) or StoredPreset(EMPTY_NAME, self.blank)
        self.setlist, self.preset, self.name, self.buffer = setlist, preset, stored.name, stored.blob
        self.edited = False

    def _tell_loaded(self, number: int | None) -> None:
        self._tell_buffer(number)
        self._tell_after(self.loaded_after, N.BUFFER_LOADED, None)

    def _tell_buffer(self, number: int | None) -> None:
        def finished():
            if number is not None:
                self._tell(N.FINISHED, {K.SEQ: number, K.STATUS: 0, K.RESULT: None})
        if not self._whole():
            finished()
            return
        for record in self.blobs.controllers(self.buffer):
            self._tell(N.CONTROLLER, record)
        self._tell(N.SETTING, _nested(0, 9, 25, {K.SETTING: TEMPO_SETTING, K.VALUE: self.tempo}))
        if not self.finish_late:
            finished()
            if self.selected is not None:
                self._tell_selected()
        for block, source in self.blobs.assignments(self.buffer):
            self._tell(N.ASSIGNED, {K.BLOCK: block, K.SOURCE: source, 0x4F: True})
        if self.finish_late:
            finished()

    def _tell_after(self, seconds: float, *notice) -> None:
        if seconds:
            later = threading.Timer(seconds, self._tell, notice)
            later.daemon = True
            later.start()
        else:
            self._tell(*notice)

    def _store(self, p):
        setlist, preset, name = p[K.SETLIST], p[K.PRESET], wire.from_name(p[K.NAME])
        self.setlists[setlist]
        moved = (setlist, preset) != (self.setlist, self.preset)
        self.presets[setlist, preset] = StoredPreset(name, self.buffer)
        self.setlist, self.preset, self.name, self.edited = setlist, preset, name, False
        self._answer(Status.DONE)
        self._tell(N.PRESET_STORED, _nested(1, 1, 3, {K.SETLIST: setlist, K.PRESET: preset, 0x74: 0}))
        self._tell(N.PRESET_NAMED, _nested(1, 1, 8, {K.SETLIST: setlist, K.PRESET: preset, K.NAME: p[K.NAME]}))
        if moved:                                       # (Save As: the Floor is on the new place now)
            self._tell(N.SETTING, _nested(0, 9, 25, {K.SETTING: TEMPO_SETTING, K.VALUE: self.tempo}))
            self._tell(N.SETTING, _nested(0, 9, 25, {K.SETTING: 28, K.VALUE: preset}))
            self._tell(N.PRESET_LOADS, _nested(1, 1, 5, {K.SETLIST: setlist, K.PRESET: preset}))
            self._tell(N.PRESET_LOADED, _nested(1, 1, 6, {K.SETLIST: setlist, K.PRESET: preset}))

    def _change(self, blob: bytes) -> None:
        self.buffer, self.edited = blob, True

    # -- blocks
    def _select(self, p):
        self.buffer = self.blobs.select(self.buffer, p[K.BLOCK], p[K.SUB])
        self.selected = p[K.BLOCK]
        self._answer(Status.DONE)
        self._tell_selected()

    def _tell_selected(self) -> None:
        self._tell(N.SELECTED, _nested(1, 3, 19, {K.BLOCK: self.selected, K.SUB: 0}))

    def _set_value(self, p):
        before = self.blobs.value(self.buffer, p[K.BLOCK], p[K.SUB], p[K.PARAM])
        self._answer(Status.DONE, p)
        self._value(p, before)

    def _value(self, p: dict, before: object = None) -> None:
        self._change(self.blobs.set_value(self.buffer, p[K.BLOCK], p[K.SUB], p[K.PARAM], p[K.VALUE]))
        if p[K.VALUE] != before:                        # the same value again is not told
            self._tell(N.VALUE, _nested(0, 6, 20, dict(p)))

    def _set_bypass(self, p):
        self.blobs.is_on(self.buffer, p[K.BLOCK])
        self._answer(Status.DONE)
        self._bypass(p[K.BLOCK], p[K.BYPASS_ON])

    def _bypass(self, block: int, on: bool) -> None:
        self._change(self.blobs.set_bypass(self.buffer, block, on))
        self._tell_block(Sub.BYPASS, {K.BLOCK: block, K.BYPASS_ON: on})

    def _entry(self, block: int) -> dict:
        return {K.POSITION: block, K.ENTRY: self.blobs.entry(self.buffer, block)}

    def _set_model(self, p):
        block, model = p[K.BLOCK], p[K.NEW_MODEL]
        self._change(self.blobs.set_model(self.buffer, block, model[K.MODEL], model[K.CAB]))
        self._answer(Status.DONE, self._entry(block))
        self._tell_block(Sub.CHANGING, None)
        self._tell_block(Sub.MODEL, {K.BLOCK: block})

    def _add_block(self, p):
        block, body = p[K.BLOCK], p[K.NEW_BLOCK][K.BODY]
        looper = p[K.NEW_BLOCK][K.TYPE] == LOOPER_TYPE
        model = {K.MODEL: body[K.LOOPER_MODEL], K.CAB: -1} if looper else body[K.ENTRY]
        self._change(self.blobs.add_block(self.buffer, block, model[K.MODEL], model[K.CAB], body[K.KIND], body[K.ON]))
        self._answer(Status.DONE, self._entry(block))
        self._tell_block(Sub.MODEL, {K.BLOCK: block})
        for _ in range(2):
            self._tell(N.SETTING, _nested(0, 10, 27, None))

    def _clear_block(self, p):
        block = p[K.BLOCK]
        gone = [source for b, source in self.blobs.assignments(self.buffer) if b == block]
        self._change(self.blobs.clear(self.buffer, block))
        self._answer(Status.DONE)
        for source in gone:
            self._tell(N.UNASSIGNED, {K.BLOCK: block, K.SOURCE: source})
        self._tell_block(Sub.CLEARED, {K.BLOCK: block})

    def _move_block(self, p):
        self._change(self.blobs.move(self.buffer, p[K.MOVE_FROM], p[K.MOVE_TO]))

    # -- snapshots
    def _select_snapshot(self, p):
        self.blobs.select_snapshot(self.buffer, p[K.SNAPSHOT])
        self._answer(Status.DONE)
        self._change_snapshot(p[K.SNAPSHOT])

    def _change_snapshot(self, snapshot: int) -> None:
        self._change(self.blobs.select_snapshot(self.buffer, snapshot))
        self._tell_snapshot(snapshot)
        for block, number in getattr(self.blobs, "engines", lambda blob: {})(self.buffer).items():      # (by itself, as a Floor does)
            self._value({K.BLOCK: block, K.FLAG_1D: True, K.SUB: 0, K.PARAM: 0, K.VALUE: 7 - number})

    def _tell_snapshot(self, snapshot: int) -> None:
        self._tell(N.SNAPSHOT_BEGINS, {K.SNAPSHOT: snapshot})
        for block in self.blobs.snapshot_blocks(self.buffer):
            self._tell_block(Sub.BYPASS, {K.BLOCK: block, K.BYPASS_ON: self.blobs.is_on(self.buffer, block)})
        self._tell_after(self.snapshot_takes, N.AFTER_SNAPSHOT, {0x17: 0})
        self._tell_after(self.snapshot_takes, N.SNAPSHOT_DONE, {K.SNAPSHOT: snapshot})

    def _copy_snapshot(self, _):
        now = self.blobs.snapshot(self.buffer)
        self._copied = (self.buffer, now)
        self._answer(Status.DONE)
        self._tell(N.SNAPSHOT_PASTED, {K.SNAPSHOT: now, K.SNAPSHOT_2: now})

    def _paste_snapshot(self, _):
        if self._copied is None:
            raise ValueError("nothing copied")
        self._change(self.blobs.paste_snapshot(self.buffer, *self._copied))
        now = self.blobs.snapshot(self.buffer)
        self._answer(Status.DONE)
        self._tell(N.SNAPSHOT_PASTED, {K.SNAPSHOT: now, K.SNAPSHOT_2: now})
        self._tell_snapshot(now)


def _nested(origin: int, group: int, sub: int, fields: object) -> dict:
    return {K.ORIGIN: origin, K.GROUP: group, K.SUBKIND: int(sub), K.DATA: fields}
