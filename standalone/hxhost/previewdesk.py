"""Captures heard on a NAM block before they are kept, where NAM blocks play IR slots: play, stop, and which block. One plays at a time,
whichever page asked for it: the TONE3000 panel (area_tone.py), whose Load on Floor is here too, or the NAM library (captureput.py).
What it does to the Floor is preview.py's; here is when, in one line, and what the pages show of it."""
from __future__ import annotations

import logging
import time
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from threading import Event
from typing import Any, Optional

from .editor import module
from .errors import in_words
from .irslots import PREVIEW
from .players import nam_name
from .preview import Preview, PreviewRefused, SlotTaken
from .previewnote import write_through
from .view import SessionView

log = logging.getLogger(__name__)
CLOSING = 1.4                                           # s to put things back when the program ends; the next start does the rest
TRIES, AGAIN = 10, 3.0                                # what was cut off is tried this often, with these s between
PLAYING = "Previewing. Nothing is saved yet."
ENDED = "Preview ended. The block plays its own capture again."
LOST = "The connection to the Floor was lost. The block and IR slot 128 are put back when it is there again."
NO_BLOCK = "This preset has no NAM block: add one to hear a tone here."
SELECT = "Select a NAM A2 Lite block in the chain first: the preview plays on it."
WHICH = "Which block should play it? Click one."


@dataclass(frozen=True)
class Heard:
    """A capture that can be heard. samples: as an IR slot holds it."""
    name: str
    samples: bytes


@dataclass(frozen=True)
class Caught:
    """A capture that is ready but in no library yet. trial: its number in the panel. samples: as an IR slot holds it."""
    trial: int
    name: str
    gear: str
    source: str
    stem: str
    nam: bytes
    wav: bytes

    @property
    def samples(self) -> bytes:
        return module("floor_lite_store").payload_of_wav(self.wav, self.name)

    def keep(self, library: Any, folder: Path) -> str:
        """Into the library; its identity there. The same one twice is one entry."""
        made, capture = Path(folder) / (self.stem + ".wav"), Path(folder) / (self.stem + ".nam")
        write_through(made, self.wav)
        write_through(capture, self.nam)
        identity = library.add(capture, name=self.name, gear=self.gear, source=self.source)
        library.register_payload(identity, made)
        return identity


class Listener:
    """A page that asks for previews. caught: what it can ask for, by its own names (trials). button: what its own says that lets slot 128
    make room. tell(text, busy): it is to be drawn; None: with the line it has. chosen_only: it plays on the selected block, no other."""

    def __init__(self, desk: PreviewDesk, button: str, chosen_only: bool = False):
        self._desk, self.button, self.chosen_only = desk, button, chosen_only
        self.tell: Callable[[Optional[str], bool], None] = lambda text, busy: None
        self.caught: dict[Any, Any] = {}
        self.replace: list = []                         # [[128, name]]: asked whether it may go there
        self.waits: Any = None                          # the trial that waits for that answer, or for a block
        self.last: Any = None

    @property
    def playing(self) -> Any:
        """The trial of its that is heard now, or None."""
        return self._desk.playing if self._desk.heard_by is self else None

    def play(self, trial: Any, replace: bool = False) -> None:
        self._desk.later(self, self._desk.begin, self, trial, replace)

    def stop(self) -> Future:
        return self._desk.later(self, self._desk.end, ENDED, self)

    def agreed(self, slot: Any) -> None:
        """What slot 128 holds may make room."""
        if self.replace and slot == PREVIEW and self.waits is not None:
            self.play(self.waits, True)

    def leave(self) -> None:
        """The page is closed: what was caught there is gone."""
        self.caught.clear()
        self.replace, self.waits, self.last = [], None, None
        self.stop()


class PreviewDesk:
    """users(slot): how many presets use it, in words. stored(trial, slot): that one of the panel's is in an IR slot for good."""

    def __init__(self, preview: Preview, users: Callable[[int], str]):
        self.preview, self._users = preview, users
        self._line, self._over = ThreadPoolExecutor(1, "previews"), Event()
        self.tone, self.library = Listener(self, "Replace"), Listener(self, "Replace it and preview", chosen_only=True)
        self.caught, self.play, self.stop, self.agreed = self.tone.caught, self.tone.play, self.tone.stop, self.tone.agreed
        self.playing: Any = None                        # the trial that is heard now
        self.heard_by: Optional[Listener] = None        # whose it is, or was last
        self._picked: Optional[tuple] = None            # (which load of a preset, the place) the player chose
        self._ended: Optional[dict] = None
        self._connected = self._stopping = False
        self._shown: Any = None

    def attach(self, session: Any, tell: Callable[[str, bool], None], stored: Callable[[int, int], None], say: Callable[[str], None],
               post: Callable[[dict], None]) -> None:
        self._session, self.tone.tell, self._stored, self._say, self._post = session, tell, stored, say, post
        session.hooks.no_save.append(self.preview.no_save)

    @staticmethod
    def fits(firmware: Any) -> bool:
        """Whether a NAM A2 Lite block of this Floor plays an IR slot: known only from what the Floor said of itself."""
        return firmware is not None and not module("floor_firmware").lite_store(firmware)

    # -- the blocks
    def _blocks(self) -> list[dict]:
        view, found = self._session.view, []
        if not view.connected or view.preset is None or view.ids is None:
            return []
        facts, own = module("floor_firmware"), self.preview.on
        for block in view.preset.blocks():
            name = nam_name(block.model)
            if name and block.values:
                slot = block.values[0]
                found.append({"grid": block.grid, "dsp": block.dsp, "id": view.ids.name_at(block.grid), "name": facts.BLOCK_NAMES.get(name, "NAM"),
                              "slot": slot, "own": own.original if own and slot == PREVIEW else slot, "lane": block.lane,
                              "enabled": block.enabled, "pedal": name != facts.NAM_SYMBOL})
        return found

    def _target(self, blocks: list, listener: Listener) -> Optional[dict]:
        """The block chosen here, else the one selected, else the only one."""
        view, good = self._session.view, [b for b in blocks if not b["pedal"]]
        if listener.playing is not None:
            return next((b for b in good if b["slot"] == PREVIEW), None)
        if listener.chosen_only:
            return next((b for b in good if b["grid"] == view.selected), None)
        for grid in (self._picked[1] if self._picked and self._picked[0] == view.undo.loads else None, view.selected):
            if found := next((b for b in good if b["grid"] == grid), None):
                return found
        return good[0] if len(good) == 1 else None

    def _named(self, dsp: Any, id: Any) -> Optional[dict]:
        return next((b for b in self._blocks() if (b["dsp"], b["id"]) == (dsp, id) and not b["pedal"]), None)

    # -- what the panel asks
    def leave(self) -> None:
        self._picked = None
        self.tone.leave()

    def again(self) -> None:
        if self.tone.last is not None and self.tone.playing is None:
            self.play(self.tone.last)

    def aim(self, dsp: Any, id: Any) -> None:
        """This block is to play it; a preview that plays goes there."""
        if block := self._named(dsp, id):
            moving = self.tone.playing
            self._picked = self._session.view.undo.loads, block["grid"]
            if moving is not None:
                self.stop()
            trial = moving if moving is not None else self.tone.waits
            if trial is not None:
                self.play(trial)
            else:
                self.tone.tell("", False)

    def load(self, trial: int, slot: Any, keep: Callable[[int], None]) -> None:
        if trial == self.tone.playing and type(slot) is int:
            self.later(self.tone, self._load, trial, slot, keep)

    # -- in one line, one after another
    def later(self, listener: Listener, do: Callable, *given: Any) -> Future:
        def run() -> None:
            try:
                do(*given)
            except PreviewRefused as error:
                log.warning("preview: %s", error)
                listener.tell(str(error), False)
                self._say(str(error))
            except Exception as error:
                log.exception("preview")
                listener.tell(f"This did not work: {in_words(error)}.", False)
        try:
            return self._line.submit(run)
        except RuntimeError:                            # the program ends
            return Future()

    def begin(self, listener: Listener, trial: Any, replace: bool) -> None:
        caught = listener.caught.get(trial)
        if caught is None:
            return
        listener.last, listener.waits, listener.replace = trial, None, []
        if self.playing is not None:
            self.end("")
        if not self._session.view.connected:
            listener.tell(self._session.view.problem or "The Floor is not connected.", False)
            return
        blocks = self._blocks()
        target = self._target(blocks, listener)
        if target is None and listener.chosen_only:
            listener.tell(SELECT, False)
            return
        if target is None:
            listener.waits = trial if blocks else None
            listener.tell(WHICH if any(not b["pedal"] for b in blocks) else NO_BLOCK, False)
            return
        listener.tell("Putting it on the block…", True)
        try:
            self.preview.begin(target["grid"], caught.name, caught.samples, replace)
        except SlotTaken as taken:
            if trial not in listener.caught:            # (the page was closed meanwhile)
                return
            listener.waits, listener.replace = trial, [[PREVIEW, taken.name]]
            listener.tell(f"{taken} Press {listener.button} to hear the tone there. “{taken.name}” is kept as a file first and put back when the "
                          f"preview ends. {self._users(PREVIEW)}", False)
            return
        self.playing, self.heard_by = trial, listener
        self._post_names()
        listener.tell(PLAYING, False)

    def end(self, said: str, listener: Optional[Listener] = None) -> None:
        """listener: only if what plays is its."""
        if listener and self.playing is not None and listener.playing is None:
            return
        try:
            if self.playing is None and not self.preview.note_there:
                return
            self._stopping = True                       # (what is seen from here on is our own taking back)
            words = self.preview.put_back()
            undo = self._session.view.undo
            self._ended = {"from": undo.at, "to": undo.at, "at": int(time.time() * 1000)}
            self.playing = None
            self._post_names()
            self._teller.tell(words or said, False)
            if words:
                self._say(words)
        finally:
            self._stopping = False

    @property
    def _teller(self) -> Listener:
        return self.heard_by or self.tone

    def _load(self, trial: int, slot: int, keep: Callable[[int], None]) -> None:
        caught, target = self.caught[trial], self._target(self._blocks(), self.tone)
        if self.tone.playing != trial or target is None:
            return
        self.tone.tell(f"Putting it into IR slot {slot}…", True)
        keep(trial)
        self.end("")
        words = self.preview.install(target["grid"], slot, caught.stem, caught.samples)
        self._stored(trial, slot)
        self.tone.tell(words, False)

    # -- what happens to the Floor
    def seen(self, view: SessionView) -> None:
        """Each new view, on the session's worker."""
        if view.connected != self._connected:
            self._connected = view.connected
            if view.connected and self.preview.note_there:
                self.later(self._teller, self._recover)
            elif not view.connected and self.playing is not None:
                self.playing = None
                self.preview.forget()
                self._teller.tell(LOST, False)
        elif view.connected and self.playing is not None and not self._stopping and self.preview.on:
            if view.undo.loads != self.preview.loads or view.preset is None or not self.preview.lent(view.preset):
                self._stopping = True
                self.later(self._teller, self._end_of, self.preview.on)
        blocks = self._blocks()
        target = self._target(blocks, self.tone)
        if target and self.tone.waits is not None and not self.tone.replace:     # (it was asked which block)
            waits, self.tone.waits = self.tone.waits, None
            self.play(waits)
        if (now := (blocks, target)) != self._shown:
            self._shown = now
            self.tone.tell(None, False)

    def _end_of(self, note: Any) -> None:
        """What it was played on is gone; the next one may play by now."""
        if self.preview.on is note:
            self.end("Preview ended: the preset or the block is another one now.")
        else:
            self._stopping = False

    def _recover(self) -> None:
        """Until it is done, the link is lost (then at the next connection) or the program ends."""
        for left in reversed(range(TRIES)):
            if not self.preview.note_there or self.playing is not None or not self._connected:
                return
            try:
                words = self.preview.put_back()
            except PreviewRefused as error:
                if not left or not self.preview.note_there:
                    raise
                log.warning("what was cut off: %s", error)
                if self._over.wait(AGAIN):
                    return
                continue
            self._post_names()
            self._say(f"A preview that was cut off is ended: the block and IR slot 128 are as before. {words}".strip())
            self._teller.tell(words, False)
            return

    def close(self) -> None:
        """While the link is there. What it does not reach is done at the next start."""
        self._over.set()
        done = self.later(self._teller, self.end, ENDED)
        self._line.shutdown(wait=False)
        end = time.monotonic() + CLOSING
        while not done.done() and time.monotonic() < end:
            time.sleep(0.01)

    # -- to the page
    def state(self) -> dict:
        return {"previewing": self.playing is not None, "previewEnded": self._ended}

    def names(self) -> dict:
        """The pages' `previews`: slot 128 holds one of ours."""
        on = self.preview.on
        return {"type": "previews", "previews": [{"name": on.name, "when": date.today().isoformat(), "onBlock": True}] if on else []}

    def _post_names(self) -> None:
        self._post(self.names())
        self._session.refresh()

    def data(self) -> dict:
        """Of the panel's data what is this Floor's."""
        blocks, view = self._blocks(), self._session.view
        target = self._target(blocks, self.tone)
        used = {entry.index + 1 for entry in view.irs} if view.connected else set(range(1, PREVIEW))
        good = any(not b["pedal"] for b in blocks)
        return {"trial": self.tone.playing, "preview": self.tone.playing is not None, "storeBuild": False, "bound": target is not None,
                "choices": blocks, "target": target, "ask": good and target is None, "none": not good and view.connected and view.preset is not None,
                "replace": self.tone.replace, "free_slots": [slot for slot in range(1, PREVIEW) if slot not in used]}
