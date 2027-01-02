"""One method per command of the Floor. Keeps nothing of the Floor's state; every method may raise a FloorError."""
from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Optional

from . import irfile
from .errors import FloorError, LinkLost, OtherPreset, Refused
from .notices import Notice, PresetLoaded, PresetLoads, SettingChanged, parse_notice
from .placeword import place_word
from .preset import with_name
from .protocol import BLOCK_TYPE, BYPASS_CONTROLLER, LOOPER_KIND, LOOPER_TYPE, NO_CC, TEMPO_SETTING, Ed, K, Lib, Service, Source
from .transport import Transport
from .wire import from_name, to_name, unpack

LIST_KIND = 2                   # HX Edit's parameter 0x65 of the list requests
NO_CAB = -1
SHORTEST = 3000                 # bytes: no preset is shorter, a blank one has more than 6000
ASKED_AGAIN = 5
EMPTY_NAME = "New Preset"       # what the lists call every empty place, and many a blank preset
LOAD_TAKES = 1.5                # s: the most to wait for the notice that ends a load (0.6 was seen)
SAMPLES_PART = 2                # HX Edit's parameter 0x65 of the request for an IR's samples

Check = Optional[Callable[[], None]]    # the last look before a write: it raises when the write is not to be made

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Current:
    """The preset in the edit buffer. raw: the whole answer."""
    setlist: int
    preset: int
    name: str
    edited: bool
    snapshot: int
    raw: dict

    @property
    def loads(self) -> tuple:
        """Each DSP's load in percent; 15 of it is the Floor's own. 0 for a DSP that is not in use."""
        return tuple(n / 100 for n in self.raw.get(K.LOADS) or ())


@dataclass(frozen=True)
class ListEntry:
    """A setlist, preset, IR or favourite: its place and name. raw: everything the Floor says of it. own: a preset's own
    number, which goes along with it when the setlist is put in another order."""
    index: int
    name: str
    raw: dict
    own: Optional[int] = None


@dataclass(frozen=True)
class GlobalEq:
    on: bool
    values: tuple


@dataclass(frozen=True)
class SwitchInfo:
    """A footswitch, by its number from 0. label, colour: its own, or None. raw[K.USES] tells of each use: the label and
    the lamp's RGB the Floor chose, and whether it is lit."""
    switch: int
    momentary: bool
    label: str | None
    colour: int | None
    raw: dict


def _another(name: str) -> str:
    """A name that is not this one, and tells whose it is should it stay: at most 16 characters."""
    short = name[:15]
    return short + ("-" if name == short + "." else ".")


class FloorClient:
    """The Floor's commands over a transport. Blocks are numbered by grid position.

    on_notice gets every Notice in order; on_lost the reason when the link goes. Both run on the transport's own thread
    and may call these methods. A notice can arrive after the answer of the command that caused it.
    A write waits until no file may be opened (_unsettled), and meanwhile the player goes on at the unit: what was looked at before
    is of the past. check() is that look, made after the wait and just before the command; when it raises, nothing is written. It may ask
    the Floor, but for a job (read_ir, read_favourite). It is made again when a load has begun meanwhile.
    on_stored(setlist, preset) is called just before and just after each write of a stored preset here; it must not wait.
    """

    def __init__(self, transport: Transport, on_notice: Callable[[Notice], None] = lambda notice: None,
                 on_lost: Callable[[LinkLost], None] = lambda error: None):
        self._transport = transport
        self._ir_job = threading.Lock()        # (a stored preset's too) one job at a time: an end would close another's
        self._whole = threading.RLock()        # one command at a time that loads, reads or writes a whole preset; no load during a write
        self._read_at = 0.0                    # when a stored preset was last read
        self._calm = threading.Event()         # no preset is being loaded, here or at the unit
        self._calm.set()
        self._load_at = 0.0                    # when a load last began
        self._loads = 0                        # another number after each word of a load
        self._stirred_at = -math.inf           # when a load or a changed setting was last asked for or told: _still()
        self.on_notice, self.on_lost = on_notice, on_lost
        self.on_stored: Callable[[int, int], None] = lambda setlist, preset: None
        transport.on_notice = lambda content: self._heard(parse_notice(content))
        transport.on_lost = lambda error: self.on_lost(error)
        transport.between_loads = self._between_loads

    # -- the link
    @property
    def connected(self) -> bool:
        return self._transport.connected

    def connect(self) -> None:
        """Opens the link. After a loss, the same call connects again."""
        self._calm.set()                        # (what the last connection did not end is over)
        self._transport.connect()

    def close(self) -> None:
        self._transport.close()

    def _heard(self, notice: Notice) -> None:
        if isinstance(notice, PresetLoads):
            self._loads += 1
            self._load_at = self._stirred_at = time.monotonic()
            self._calm.clear()
        elif isinstance(notice, PresetLoaded):
            self._loads += 1
            self._stirred_at = time.monotonic()
            self._calm.set()
        elif isinstance(notice, SettingChanged):
            self._stirred_at = time.monotonic()
        self.on_notice(notice)

    def _unsettled(self) -> float:
        """Seconds until the Floor has surely saved its settings. It does so by itself up to 3 s after a load (the loaded preset's
        number is one of them), a whole edit buffer written, a tempo or a changed setting; not after a snapshot or a small edit. When that falls into the opening of another file, the Floor takes the settings
        file's header for that file's and writes a part of setlist 0's first preset over it."""
        return self._stirred_at + self._transport.settle - time.monotonic()

    def _still(self) -> bool:
        """Nothing of the Floor's own is under way that a file must not be opened beside."""
        return self._calm.is_set() and self._unsettled() <= 0

    def rest(self) -> float:
        """Seconds until a list or a file could be asked for at once; before that its call waits, and holds up who calls."""
        loading = 0.0 if self._calm.is_set() else self._load_at + LOAD_TAKES - time.monotonic()
        return max(0.0, loading, self._unsettled())

    def _wait_for_load(self) -> None:
        """Until no preset is being loaded."""
        while not self._calm.wait(max(0.0, left := self._load_at + LOAD_TAKES - time.monotonic())):
            if left <= 0:
                self._calm.set()                # (its end was not told)

    def _wait_for_calm(self) -> None:
        while not self._still():
            self._wait_for_load()
            time.sleep(max(0.0, self._unsettled()))

    @contextmanager
    def _between_loads(self, check: Check = None) -> Iterator[None]:
        """Holds _whole, taken while no preset is being loaded: none is asked for here until it is given back."""
        while True:
            self._wait_for_calm()                   # (outside the lock: who hears of the load's end may need it)
            with self._whole:
                if not self._still():               # (a load has begun meanwhile)
                    continue
                if check:
                    check()
                    if not self._still():
                        continue
                yield
                return

    def _editor(self, cmd: Ed, params: object = None) -> object:
        return self._transport.request(Service.EDITOR, cmd, params)

    def _librarian(self, cmd: Lib, params: object = None) -> object:
        return self._transport.request(Service.LIBRARIAN, cmd, params)

    # -- lists
    def _whole_list(self, cmd: Lib, params: object = None) -> list:
        """A list, not asked for while a preset is known to be loading. An empty one, or one with a load meanwhile, counts when it
        comes twice: a slot, place or number would else be taken for free."""
        doubted: list | None = None
        for _ in range(1 + ASKED_AGAIN):
            with self._between_loads():
                loads = self._loads
                answer = self._librarian(cmd, params)
            if answer is not None:                  # (no answer is not even an empty list)
                found = _list(answer)
                if found and loads == self._loads or found == doubted:
                    return found
                doubted = found
            time.sleep(self._transport.between)
        raise FloorError(f"the list {cmd.name} did not come twice alike")

    def hello_librarian(self) -> None:
        """HX Edit's first librarian command; meaning unknown, no result."""
        self._librarian(Lib.HELLO, {})

    def setlists(self) -> list[ListEntry]:
        return [ListEntry(index, from_name(name), entry)
                for entry in _list(self._librarian(Lib.SETLISTS)) for index, name in entry.items()]

    def preset_names(self, setlist: int) -> list[ListEntry]:
        """The setlist's presets in the order of its places; index is the place. (The number the Floor gives with each name is its
        own of the preset: after a reorder it is not the place.)"""
        answer = self._whole_list(Lib.PRESET_NAMES, {K.SETLIST: setlist, K.PARAMS: LIST_KIND})
        return [ListEntry(place, from_name(info.get(K.NAME)), info, own)
                for place, (own, info) in enumerate(pair for entry in answer for pair in entry.items())]

    def irs(self) -> list[ListEntry]:
        """The IRs there are; index is the slot, raw[K.HASH] the hash presets name them by."""
        return [ListEntry(e[K.IR_SLOT], from_name(e.get(K.NAME)), e)
                for e in self._whole_list(Lib.IRS, {K.PARAMS: LIST_KIND})]

    # -- IR slots, from 0; each call is one job
    def read_ir_header(self, slot: int) -> dict:
        with self._job():
            return _map(self._librarian(Lib.IR_HEADER, {K.IR_SLOT: slot}))

    def read_ir(self, slot: int) -> bytes:
        """The slot's 2048 float32 samples."""
        with self._job():
            samples = _bytes(self._librarian(Lib.IR_SAMPLES, {K.IR_SLOT: slot, K.PARAMS: SAMPLES_PART}))
        if len(samples) != irfile.BYTES:
            raise FloorError(f"unexpected answer: an IR of {len(samples)} bytes")
        return samples

    def write_ir(self, slot: int, name: str, samples: bytes, check: Check = None) -> None:
        """WRITES STORAGE: puts an IR into a slot. Returns when the Floor has finished."""
        if len(samples) != irfile.BYTES:
            raise ValueError(f"an IR has {irfile.BYTES} bytes, not {len(samples)}")
        with self._writing(check):
            self._librarian(Lib.IR_WRITE, {
                K.IR_SLOT: slot, K.CHECKSUM: irfile.checksum(samples), K.NAME: to_name(name), K.IR_72: 1, K.IR_73: 3,
                K.ENTRY_7B: False, K.ENTRY_7C: False, K.ENTRY_7D: 0, K.BLOB: samples})

    def clear_ir(self, slot: int, check: Check = None) -> None:
        """WRITES STORAGE: empties a slot."""
        with self._writing(check):
            self._librarian(Lib.IR_CLEAR, {K.IR_SLOT: slot})

    @contextmanager
    def _storing(self, setlist: int, preset: int) -> Iterator[None]:
        self.on_stored(setlist, preset)
        try:
            yield
        finally:
            self.on_stored(setlist, preset)

    @contextmanager
    def _job(self) -> Iterator[None]:
        """A job that only reads: it does not begin during a load."""
        with self._ir_job:
            with self._between_loads():
                self._librarian(Lib.JOB_BEGIN, {})
            with self._ended():
                yield

    @contextmanager
    def _writing(self, check: Check = None) -> Iterator[None]:
        """A job that writes storage: no preset is loaded from its begin to its end."""
        with self._ir_job, self._between_loads(check):
            self._librarian(Lib.JOB_BEGIN, {})
            with self._ended():
                yield

    @contextmanager
    def _ended(self) -> Iterator[None]:
        try:
            yield
        except BaseException:
            try:
                self._librarian(Lib.JOB_END, {})
            except FloorError as error:         # the first error is the one to tell
                log.warning("the job did not end: %s", error)
            raise
        self._librarian(Lib.JOB_END, {})

    def favourites(self) -> list[ListEntry]:
        """raw[K.FAVOURITE_MODEL] is the model number."""
        return [ListEntry(e[K.SETTING], from_name(e.get(K.NAME)), e)
                for e in self._whole_list(Lib.FAVOURITES)]

    def read_favourite(self, number: int) -> dict:
        """All of a favourite, its values too: what write_favourite takes."""
        with self._job():
            return _map(self._librarian(Lib.FAVOURITE_READ, {K.SETTING: number}))

    def write_favourite(self, number: int, name: str, favourite: dict, insert: bool, check: Check = None) -> None:
        """WRITES STORAGE: before that number (the count: at the end), or in its place. favourite: as read_favourite gave it."""
        data = dict(favourite)
        data[K.FAVOURITE_MODEL] = {key: value for key, value in data[K.FAVOURITE_MODEL].items() if key != K.PARAM}
        with self._writing(check):
            self._librarian(Lib.FAVOURITE_WRITE, {K.SETTING: number, K.FAVOURITE_DATA: data, K.INSERT: insert,
                                                  K.NAME: to_name(name)})

    def delete_favourite(self, number: int, check: Check = None) -> None:
        """WRITES STORAGE: the ones after it move up."""
        with self._writing(check):
            self._librarian(Lib.FAVOURITE_DELETE, {K.SETTING: number})

    def rename_favourite(self, number: int, name: str, check: Check = None) -> None:
        """WRITES STORAGE."""
        with self._between_loads(check):
            self._librarian(Lib.FAVOURITE_RENAME, {K.SETTING: number, K.NAME: to_name(name)})

    def save_favourite(self, block: int, number: int, name: str, insert: bool, check: Check = None) -> None:
        """WRITES STORAGE: the block of the edit buffer as a favourite."""
        with self._between_loads(check):
            self._editor(Ed.SAVE_FAVOURITE, {K.BLOCK: block, K.SETTING: number, K.INSERT: insert, K.NAME: to_name(name)})

    def use_favourite(self, block: int, number: int, check: Check = None) -> None:
        """The block becomes the favourite; only the edit buffer changes. (Whether the Floor opens a file for it is not known.)"""
        with self._between_loads(check):
            self._editor(Ed.USE_FAVOURITE, {K.BLOCK: block, K.SETTING: number})

    def rename_setlist(self, setlist: int, name: str) -> None:
        """WRITES STORAGE. Returns when the Floor has finished."""
        with self._between_loads():
            self._librarian(Lib.RENAME_SETLIST, {K.SETLIST: setlist, K.NAME: to_name(name)})

    def rename_ir(self, slot: int, name: str, check: Check = None) -> None:
        """WRITES STORAGE. Returns when the Floor has finished."""
        with self._between_loads(check):
            self._librarian(Lib.IR_RENAME, {K.IR_SLOT: slot, K.NAME: to_name(name)})

    def read_stored_preset(self, setlist: int, preset: int, name: str = "") -> bytes | None:
        """A preset in storage; None for an empty place. Never while a preset is known to be loading, nor two without a rest,
        whoever asks: a load meanwhile gives wrong data, or the Floor hangs. name: the place's in the list, where it is known:
        FloorError when the place then reads as empty, or as the tiny blank preset, all the same."""
        where = {K.SETLIST: setlist, K.PRESET: preset}
        what = f"the preset at {place_word(preset)} in setlist {setlist + 1}"
        blob = self._believed(lambda: self._read_stored(where), what)
        if name not in ("", EMPTY_NAME) and (blob is None or len(blob) < SHORTEST):
            raise FloorError(f"{what} reads as empty, but is listed as {name}")
        return blob

    def _believed(self, read: Callable[[], object], what: str) -> bytes | None:
        """What read() gives. While a preset is being loaded the Floor now and then answers None, or a preset of a few hundred
        bytes without any block, for one that is there: a backup without it, or a place taken for free, would follow. Such an
        answer counts when it comes twice running with no load meanwhile; FloorError when it never does."""
        doubted = None                          # (such an answer, the loads told before it)
        for _ in range(1 + ASKED_AGAIN):
            if doubted:
                time.sleep(self._transport.between)
                self._wait_for_calm()
            loads = self._loads
            blob = read()
            if blob is not None and len(_blob(blob)) >= SHORTEST:
                if doubted:
                    log.warning("%s was read as empty or blank and is not", what)
                return blob
            if doubted == (blob, self._loads) and self._calm.is_set():
                return blob
            doubted = blob, loads
        raise FloorError(f"{what}: the Floor answers now this, now that")

    def _read_stored(self, where: dict) -> object:
        while True:
            self._wait_for_calm()
            time.sleep(max(0.0, self._read_at + self._transport.between - time.monotonic()))        # (a load may go first)
            with self._whole:
                if time.monotonic() < self._read_at + self._transport.between or not self._still():
                    continue                        # (another has read, or a load has begun meanwhile)
                try:
                    return self._librarian(Lib.READ_PRESET, where)
                finally:
                    self._read_at = time.monotonic()

    def write_stored_preset(self, setlist: int, preset: int, name: str, blob: bytes, check: Check = None) -> None:
        """WRITES STORAGE: replaces the preset at that place, not the one in the edit buffer. Returns when the Floor has finished.
        The Floor writes the preset in a form of its own: it does not read back byte for byte."""
        with self._storing(setlist, preset), self._writing(check):
            self._librarian(Lib.WRITE_PRESET, {
                K.SETLIST: setlist, K.PRESET: preset, K.NAME: to_name(name), K.ENTRY_7B: False, K.ENTRY_7C: False, K.ENTRY_7D: 0,
                K.BLOB: blob})

    def rename_preset(self, setlist: int, preset: int, name: str, check: Check = None) -> None:
        """WRITES STORAGE: another name for a stored preset. Returns when the Floor has finished."""
        with self._storing(setlist, preset), self._between_loads(check):
            self._librarian(Lib.RENAME_PRESET, {K.SETLIST: setlist, K.PRESET: preset, K.NAME: to_name(name)})

    def names_taken(self, setlist: int, wanted: dict[int, tuple[str, str]], check: Check = None) -> list[ListEntry]:
        """WRITES STORAGE where it has to. The setlist's list after its places were written or renamed; wanted: {place: (the name it had,
        the one it was given)}. A preset saved under another name in its own place does not get the name back it had before: the Floor
        leaves the name as it is and tells nothing. It takes a third name, and then that one."""
        names = self.preset_names(setlist)
        left = [(number, name) for number, (was, name) in wanted.items() if names[number].name == was != name]
        for number, name in left:
            log.info("%d:%d kept its name: named by way of another", setlist, number)
            self.rename_preset(setlist, number, _another(name), check)
            self.rename_preset(setlist, number, name, check)
        return self.preset_names(setlist) if left else names

    # -- the edit buffer as a whole
    def current(self) -> Current:
        a = _map(self._editor(Ed.CURRENT))
        return Current(a[K.SETLIST], a[K.PRESET], from_name(a.get(K.NAME)), bool(a.get(K.EDITED)),
                       a.get(K.SNAPSHOT, 0), a)

    def still_on(self, setlist: int, preset: int) -> None:
        """OtherPreset when that one is not loaded."""
        now = self.current()
        if (now.setlist, now.preset) != (setlist, preset):
            raise OtherPreset(f"setlist {now.setlist} place {now.preset} is loaded, not setlist {setlist} place {preset}")

    def read_edit_buffer(self) -> bytes:
        with self._whole:
            blob = self._believed(lambda: self._editor(Ed.READ_BUFFER), "the loaded preset")
        return with_name(_blob(blob))

    def write_edit_buffer(self, blob: bytes, check: Check = None) -> None:
        """Returns when the Floor has finished loading it. Storage is not touched. It waits for whoever has the Floor to himself."""
        with self._whole:
            if check:
                self._wait_for_load()
                check()
            try:
                self._editor(Ed.WRITE_BUFFER, {K.BLOB: blob})
            finally:
                self._stirred_at = time.monotonic()

    def load_preset(self, setlist: int, preset: int) -> None:
        """Changes to a stored preset; edits not stored are lost."""
        with self._whole:
            self._load_at = self._stirred_at = time.monotonic()
            self._calm.clear()                      # (before it is asked: the notice of its end sets it again)
            try:
                self._editor(Ed.LOAD_PRESET, {K.SETLIST: setlist, K.PRESET: preset})
            except Refused:
                self._calm.set()
                raise

    def store_edit_buffer(self, setlist: int, preset: int, name: str, check: Check = None) -> None:
        """WRITES STORAGE: replaces the preset at that place with the edit buffer."""
        with self._storing(setlist, preset), self._between_loads(check):
            self._editor(Ed.STORE_BUFFER, {K.SETLIST: setlist, K.PRESET: preset, K.NAME: to_name(name)})

    # -- blocks
    def select_block(self, block: int, sub: int = 0) -> None:
        self._editor(Ed.SELECT_BLOCK, {K.BLOCK: block, K.SUB: sub})

    def set_value(self, block: int, param: int, value: float | int | bool, sub: int = 0) -> object:
        """Sets a parameter by its place in the model's list; returns the value the Floor took. Also inputs, outputs."""
        answer = _map(self._editor(Ed.SET_VALUE, {K.BLOCK: block, K.FLAG_1D: True, K.SUB: sub, K.PARAM: param,
                                                  K.VALUE: value}))
        return answer.get(K.VALUE, value)

    def set_bypass(self, block: int, on: bool) -> None:
        """on True: the block is heard."""
        self._editor(Ed.SET_BYPASS, {K.BLOCK: block, K.BYPASS_ON: on})

    def set_model(self, block: int, model: int, cab: int = NO_CAB) -> dict:
        """Another model for a block; returns the block's new entry as it stands in a preset."""
        return _entry(self._editor(Ed.SET_MODEL, {K.BLOCK: block, K.NEW_MODEL: _model(model, cab)}))

    def add_block(self, block: int, model: int, kind: int, cab: int = NO_CAB, on: bool = True) -> dict:
        """A new block at an empty position; kind is the model's block kind. Returns the block's entry."""
        looper = kind == LOOPER_KIND
        body = {**({K.LOOPER_MODEL: model} if looper else {K.ENTRY: _model(model, cab)}), K.KIND: kind, K.ON: on}
        return _entry(self._editor(Ed.ADD_BLOCK, {K.BLOCK: block, K.NEW_BLOCK: {K.TYPE: LOOPER_TYPE if looper else BLOCK_TYPE,
                                                                                K.BODY: body}}))

    def clear_block(self, block: int) -> None:
        self._editor(Ed.CLEAR_BLOCK, {K.BLOCK: block})

    def move_block(self, source: int, target: int) -> None:
        self._editor(Ed.MOVE_BLOCK, {K.MOVE_FROM: source, K.MOVE_TO: target})

    # -- footswitches, numbered from 0 (the unit's 1 is 0)
    def switch(self, switch: int) -> SwitchInfo:
        a = _map(self._editor(Ed.READ_SWITCH, {K.SWITCH: switch + 1}))           # (this command alone counts from 1)
        label = a.get(K.NAME)
        return SwitchInfo(a[K.SWITCH], bool(a[K.MOMENTARY]), None if label is None else from_name(label), a[K.COLOUR], a)

    def assign_switch(self, block: int, switch: int) -> None:
        """The switch turns the block on and off."""
        self._editor(Ed.ASSIGN_SWITCH, {K.BLOCK: block, K.SWITCH: switch})

    def set_switch_label(self, switch: int, label: str) -> None:
        self._editor(Ed.SWITCH_LABEL, {K.SWITCH: switch, K.NAME: to_name(label)})

    def set_switch_colour(self, switch: int, colour: int) -> None:
        """colour: 0-11."""
        self._editor(Ed.SWITCH_COLOUR, {K.SWITCH: switch, K.COLOUR: colour})

    def set_switch_momentary(self, switch: int, momentary: bool) -> None:
        self._editor(Ed.SWITCH_MOMENTARY, {K.SWITCH: switch, K.MOMENTARY: momentary})

    # -- controllers of a value; a record is as it stands in a preset
    def controller(self, block: int, param: int, sub: int = 0) -> dict | None:
        """The record of the value's controller, or None."""
        return self._editor(Ed.READ_CONTROLLER, _value_at(block, param, sub))

    def set_controller(self, block: int, param: int, source: int, number: int = NO_CC, sub: int = 0) -> dict:
        """source: protocol.Source; number: the CC of Source.MIDI. Returns the new record: the Floor chooses its range."""
        return _map(self._controller(block, param, sub, source, number))

    def remove_controller(self, block: int, param: int, sub: int = 0) -> None:
        self._controller(block, param, sub, Source.NONE, 0)

    def _controller(self, block: int, param: int, sub: int, source: int, number: int) -> object:
        return self._editor(Ed.SET_CONTROLLER, {**_value_at(block, param, sub), K.CONTROLLER_SOURCE: source,
                                                K.CONTROLLER_NUMBER: number, K.FLAG_81: False})

    def set_controller_low(self, block: int, param: int, value: float | int | bool, sub: int = 0) -> None:
        self._editor(Ed.CONTROLLER_LOW, {**_value_at(block, param, sub), K.VALUE: value})

    def set_controller_high(self, block: int, param: int, value: float | int | bool, sub: int = 0) -> None:
        self._editor(Ed.CONTROLLER_HIGH, {**_value_at(block, param, sub), K.VALUE: value})

    def set_controller_cc(self, block: int, param: int, number: int, sub: int = 0) -> None:
        """Another CC for a value that MIDI moves."""
        self._editor(Ed.CONTROLLER_CC, {**_value_at(block, param, sub), K.CONTROLLER_NUMBER: number})

    def set_bypass_cc(self, block: int, number: int) -> dict:
        """The MIDI CC that turns a block on and off. Returns the record."""
        return _map(self._editor(Ed.SET_CONTROLLER, {K.BLOCK: block, K.BYPASS_OF: block, K.BYPASS_KIND: BYPASS_CONTROLLER,
                                                     K.CONTROLLER_SOURCE: 0, K.CONTROLLER_NUMBER: number}))

    # -- routing
    def place_split(self, block: int) -> None:
        """The split stands before this position of lane A. The split's own position: lane B gets its own input."""
        self._editor(Ed.PLACE_SPLIT, {K.BLOCK: block})

    def place_join(self, block: int) -> None:
        """The join stands before this position (the output: the end). The join's own position: lane B gets its own
        output; any other gives lane B back to the join."""
        self._editor(Ed.PLACE_JOIN, {K.BLOCK: block})

    def set_input(self, block: int, source: int) -> None:
        self._editor(Ed.SET_ENDPOINT, {K.BLOCK: block, K.INPUT_SOURCE: source})

    def set_output(self, block: int, target: int) -> None:
        self._editor(Ed.SET_ENDPOINT, {K.BLOCK: block, K.OUTPUT_TARGET: target})

    # -- snapshots
    def name_snapshot(self, snapshot: int, name: str) -> None:
        self._editor(Ed.NAME_SNAPSHOT, {K.SNAPSHOT: snapshot, K.NAME: to_name(name)})

    def set_snapshot_colour(self, snapshot: int, colour: int) -> None:
        """colour: 0-11."""
        self._editor(Ed.SNAPSHOT_COLOUR, {K.SNAPSHOT: snapshot, K.COLOUR: colour})

    def select_snapshot(self, snapshot: int) -> None:
        """HX Edit reads current() and the edit buffer again after SnapshotDone."""
        self._editor(Ed.SELECT_SNAPSHOT, {K.SNAPSHOT: snapshot})

    def copy_snapshot(self) -> None:
        """Copies the current snapshot, inside the Floor."""
        self._editor(Ed.COPY_SNAPSHOT, {})

    def paste_snapshot(self) -> None:
        """Pastes the copied snapshot over the current one."""
        self._editor(Ed.PASTE_SNAPSHOT, {})

    def set_tempo(self, bpm: float, check: Check = None) -> None:
        """The loaded preset's tempo: it goes by a setting's number, but stands in the edit buffer. check: only made after a wait."""
        self._set(TEMPO_SETTING, float(bpm), check)

    # -- settings, read only: writing one changes storage
    def setting(self, setting: int) -> object:
        return _map(self._editor(Ed.READ_SETTING, {K.SETTING: setting})).get(K.VALUE)

    def all_settings(self) -> dict[int, dict[int, object]]:
        """{group: {number: value}}; a group the Floor leaves out is empty. A number can stand in two groups with different meanings."""
        groups = unpack(_bytes(self._editor(Ed.ALL_SETTINGS)))
        return {group: {number: value for entry in entries or () for number, value in entry.items()}
                for group, entries in _map(groups).items()}

    def global_eq(self) -> GlobalEq:
        answer = _map(self._editor(Ed.GLOBAL_EQ, {}))
        return GlobalEq(bool(answer[K.EQ_ON]), tuple(answer[K.EQ_VALUES]))

    def write_setting(self, setting: int, value: object) -> None:
        """WRITES STORAGE: a setting of the Floor."""
        self._set(setting, value)

    def _set(self, setting: int, value: object, check: Check = None) -> None:
        waited = not self._whole.acquire(blocking=False)
        if waited:                              # (not while a file is open)
            self._whole.acquire()
        try:
            if waited and check:
                self._wait_for_load()
                check()
            self._stirred_at = time.monotonic()
            self._editor(Ed.WRITE_SETTING, {K.SETTING: setting, K.VALUE: value})
        finally:
            self._whole.release()

    # -- the Command Center: the edit buffer only
    def read_command(self, source: int) -> dict:
        return _map(self._editor(Ed.READ_COMMAND, {K.COMMAND_SOURCE: source}))

    def set_command_type(self, source: int, kind: int) -> None:
        self._editor(Ed.COMMAND_TYPE, {K.COMMAND_SOURCE: source, K.COMMAND_TYPE: kind})

    def set_command_value(self, source: int, kind: int, number: int, value: int) -> None:
        self._editor(Ed.COMMAND_VALUE, {K.COMMAND_SOURCE: source, K.COMMAND_TYPE: kind, K.PARAM: number,
                                        K.NEW_VALUE: value})

    def read_63(self) -> dict:
        """Something HX Edit reads at start; meaning unknown."""
        return _map(self._editor(Ed.READ_63, {}))


def _value_at(block: int, param: int, sub: int) -> dict:
    return {K.BLOCK: block, K.FLAG_1D: True, K.SUB: sub, K.PARAM: param}


def _model(model: int, cab: int) -> dict:
    return {K.HAS_CAB: cab != NO_CAB, K.MODEL: model, K.CAB: cab}


def _expect(kind: type, answer: object):
    if not isinstance(answer, kind):
        raise FloorError(f"unexpected answer: {type(answer).__name__} in place of {kind.__name__}")
    return answer


def _map(answer: object) -> dict:
    return _expect(dict, answer)


def _list(answer: object) -> list:
    return _expect(list, answer)


def _bytes(answer: object) -> bytes:
    return _expect(bytes, answer)


_blob = _bytes


def _entry(answer: object) -> dict:
    return _map(_map(answer).get(K.ENTRY))
