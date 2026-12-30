"""The looks on their way to the Floor: the live look, and the Floor tools' runs for Art packs. All of them go through the one
pipe to our link, one after another. None writes before LooksGuard has found every look on the Floor known here, or the user
has said yes to replacing those that are not."""
from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

from .choices import Choices
from .editor import module
from .livelook import LiveLooks
from .looksguard import LooksGuard, not_read
from .placeword import place_word
from .toollink import preset_lists
from .words import said

log = logging.getLogger(__name__)
READ_TIME, LOOK_TIME = 90, 180                          # s
ARRIVED_TIME = 20                                       # s for the reading when a Floor has come
TAKEN = "Another program is using the Floor tools' link. Close HX Edit Unbound and try again."
AWAY = "The Floor is not connected."
# (title, text, detail, button) of the question before a look not known here is replaced
OTHER_LOOK = ("Replace the look on your Floor?", "Which backgrounds your Floor shows for each kind of block is not known here.",
              "They may have been chosen in another program or on another PC. The ones of this editor go there instead.", "Replace")
STRANGE = "Your Floor has looks this editor does not know, on {where}."
STRANGE_DETAIL = ("They were made in another program or on another PC. Replace puts the looks of this editor there instead: "
                  "those are then gone from the Floor.")
KINDS_TOO = " The backgrounds it shows for each kind of block are replaced too."
CHANGED = "The looks on your Floor changed meanwhile, so nothing was changed there. Try again."
NAMED = 3                                               # presets a question names
LIVE_GAVE_UP = "The live look stopped after several tries. Restart the program to try again."
LIVE_NO_FILE = ("The live look cannot save on your Floor: the developer file does not belong to its firmware. "
                "Choose the right one in Preferences.")
LIVE_TOLD = "The live look: {why}"                    # (the tool's words: it may go on, on the screen only)
LIVE_FAILED = "The live look did not work. The editor's log says more."
MOST = 200                                              # characters of a notice


class FloorLooks:
    """pipe: a ToolPipe. say(words) goes to the pages, from any thread."""

    def __init__(self, transport: Any, pipe: Any, library: Any, choices: Choices, guard: LooksGuard):
        self.library, self.choices, self.guard = library, choices, guard
        self.say: Callable[[str], None] = lambda words: None
        self.ask: Callable[[frozenset], None] = lambda found: self.say(self.question(found)[1])  # before a look is replaced
        self.setlist_names: Callable[[], tuple] = lambda: ()
        self._asked: Optional[frozenset] = None         # what the live look asked about, once
        self._live_said: set = set()                    # why the live look stopped, each said once
        self._transport, self._pipe = transport, pipe
        self._turn, self._told, self._stop = threading.Lock(), None, False
        self._memory = module("floor_memory").FloorMemory(library.folder)
        self.live = LiveLooks(pipe, choices, library, self.memory, allowed=self._live_allowed, turn=self._turn,
                              on_change=self._live_changed)

    def memory(self) -> Any:
        """The Floor's IR slots as last known, by which the captures' pictures go on a Floor without a store."""
        return self._memory

    def slots_hold(self, slots: list) -> None:
        """IrSlots' told. A slot that is not among them is not known: it keeps the picture it has on the Floor."""
        for slot in {slot for slot, _, _ in self._memory.slots()} - {slot for slot, _, _ in slots}:
            self._memory.receive({"type": "slotMemory", "slot": slot, "forget": True})
        for slot, name, content in slots:
            self._memory.receive({"type": "slotMemory", "slot": slot, "name": name, "contentId": content})

    @property
    def record(self) -> Path:
        return Path(module("floor_send").paths(self.library.folder)[1])

    def changed(self) -> None:
        """A look is another one now (LooksArea's changed). Does not wait."""
        self.live.changed()

    def waiting(self) -> None:
        """A Floor was read, or its captures or their pictures are others: with the live look on, a look it lacks goes. Does not wait."""
        if self._there():
            self.live.waiting()

    def captures(self) -> tuple:
        """What the captures' pictures on the Floor go by now: another one than before can mean another look."""
        store = module("floor_store")
        return store.capture_slots(self.library, self._memory, store.has_store(self.choices.settings))

    def gone(self) -> None:
        """The Floor went, or came."""
        self.guard.forget()
        self._told = None

    def close(self) -> None:
        self.cancel()
        self.live.close(self._there())

    def unfinished(self) -> bool:
        """The end needs a moment for a look."""
        return self._there() and self.live.unfinished()

    def cancel(self) -> None:
        """A send stops after the piece it is on; the next one goes on there."""
        if module("floor_send").window_work() == "send":
            self._stop = True
            self._tell_stop()

    def _tell_stop(self) -> None:
        Path(str(self.record) + ".cancel").write_text("cancel", encoding="utf-8")

    # -- the tools' runs
    def read(self, seconds: float = READ_TIME) -> dict:
        """The Floor says what it holds. An answer that says why it could not is kept too; none in time keeps the last one."""
        if not self._there():
            event = {"event": "error", "why": "not-connected", "message": AWAY}
            module("floor_send").keep_reading(event, self.library.folder)
            return event
        try:
            return self._alone(lambda: self._status(seconds))
        finally:
            self.waiting()                              # (only now: a reading ends the live look's tool)

    def _there(self) -> bool:
        return self._transport is None or self._transport.connected

    def refusal(self, kind: str, agreed: frozenset = frozenset()) -> tuple:
        """Before a send ("send") or a look ("apply"), as (why, found). why: the words why it cannot be done, else None.
        found: what the user has to say yes to first (question() words it), empty when all of it is agreed."""
        self._stop = False

        def ask() -> tuple:
            if kind == "send" and not self.record.is_file():
                if (event := self._status()).get("event") != "status":   # (its answer brings the record of what is there)
                    return not_read(event), frozenset()
            strange = self._strangers(agreed)
            if isinstance(strange, str):
                return strange, frozenset()
            found = set(strange.found if strange else ())
            send = module("floor_send")
            _, sent, look = send.paths(self.library.folder)
            seen = send.load_seen(self.library.folder) or {}
            if send.first_look(sent, look) or (seen.get("store") is not False and not look.is_file()):
                found.add(("fresh",))
            if self.guard.others_wrote():
                found.add(self.guard.others())
            return None, frozenset() if found <= agreed else frozenset(found)
        return self._alone(ask)

    def question(self, found: frozenset) -> tuple:
        """(title, text, detail, button) of the question before the found looks are replaced."""
        numbers = {int(item[1]) for item in found if item[0] in ("card", "blocks")}
        if not numbers:
            return OTHER_LOOK
        kinds = any(item[0] in ("fresh", "others") for item in found)
        return (OTHER_LOOK[0], STRANGE.format(where=self._named(numbers)), STRANGE_DETAIL + (KINDS_TOO if kinds else ""), OTHER_LOOK[3])

    def _named(self, numbers: set) -> str:
        """The presets with these numbers of the Floor's, by setlist, place and name as far as they are known."""
        presets = module("floor_presets")
        lists = presets.load(self.library.folder)
        if self._transport is not None:
            lists.update(preset_lists(self._transport)(sorted({n // presets.PER_SETLIST for n in numbers})))
        names, words = self.setlist_names(), []
        for number in sorted(numbers):
            setlist, place = divmod(number, presets.PER_SETLIST)
            where = names[setlist] if setlist < len(names) else f"setlist {setlist + 1}"
            words.append(next((f"{where} {place_word(at)} {name}" for at, (there, name) in enumerate(lists.get(setlist, ())) if there == number),
                              f"{where} {place_word(place)}"))
        return ", ".join(words[:NAMED]) + (f" and {len(words) - NAMED} more" if len(words) > NAMED else "")

    def write(self, kind: str, on_event: Callable[[dict], None], agreed: frozenset = frozenset()) -> dict:
        """STORAGE of the Floor. kind: "send" (all pictures and the look) or "apply" (the look). agreed: what the user said
        yes to, of refusal's found. The tool's last event."""
        send, settings, folder = module("floor_send"), self.choices.settings, self.library.folder

        def heard(event: dict) -> None:
            if self._stop:                              # (the tool forgets, as it starts, what it was told before)
                self._tell_stop()
            on_event(event)

        def run() -> dict:
            if (agreed or not self.guard.sure) and (strange := self._strangers(agreed)):
                return {"event": "error", "message": strange if isinstance(strange, str) else CHANGED}
            path, store = send.write_store(self.library, self.memory(), settings, with_models=kind == "send")
            if self._stop:
                return {"event": "cancelled"}
            self.guard.writing(store["backgrounds"]["assign"].get("stored") or {})
            last = send.run_tool("look" if kind == "apply" else "send", path, self.record, on_event=heard, settings=settings,
                                 timeout=LOOK_TIME if kind == "apply" else None, link="pipe")
            if last.get("event") == "done":
                send.note_send(last, folder)
            elif kind == "apply":
                if (missing := send.missing_slots(last, store)) is not None:
                    send.note_missing(store, folder, last)
                    last = {**last, "missing": missing}
                send.note_look(last, folder)
            if last.get("event") in ("done", "look"):
                if last.get("missing") is None:
                    send.mark_applied(store, folder)
                send.note_draft(folder, None)
                self.guard.in_step()
            return last
        return self._alone(run)

    def still(self, do: Callable[[], None]) -> None:
        """do() while none of the tools' programs runs."""
        with self._turn:
            self.live.let_go()
            do()

    def _alone(self, do: Callable[[], Any]) -> Any:
        if not self._there():
            raise module("floor_send").SendError(AWAY)
        with self._turn:
            self.live.let_go()
            try:
                self._pipe.start()
            except OSError as error:
                raise module("floor_send").SendError(TAKEN) from error
            try:
                return do()
            finally:
                self._pipe.stop()

    def _status(self, seconds: float = READ_TIME) -> dict:
        send, settings = module("floor_send"), self.choices.settings
        event = send.run_tool("status", None, self.record, settings=settings, timeout=seconds, link="pipe",
                              command=send.status_command(self.record, settings))
        if not event.get("timeout"):
            send.keep_reading(event, self.library.folder)
        return event

    # -- the guard; the pipe is up
    def _live_allowed(self, end: Callable[[], Any]) -> bool:
        """The live look never replaces what is not known here: it asks, once for what it found."""
        if not self._there():                           # (it waits for one: waiting())
            return False
        if not self.guard.sure:
            end()
        self._numbers()
        send, settings = module("floor_send"), self.choices.settings
        strange = None if self.guard.sure else self._strangers()
        if isinstance(strange, str):
            if strange != self._told:
                self._told = strange
                self.say(strange)
            return False
        found = set(strange.found if strange else ())
        if self.guard.others_wrote():
            found.add(self.guard.others())
        if found:
            if found != self._asked:
                self._asked = frozenset(found)
                self.ask(self._asked)
            return False
        self._asked = None
        self.guard.writing(send.stored_scenes(settings, numbers=send.preset_numbers(self.library.folder)))
        return True

    def _live_changed(self) -> None:
        """The live look tells of itself: why it stopped is said, once for each reason."""
        view = self.live.view()
        why = view.get("why")
        if why == "gave-up" and self.live.ending():      # (an end asked for here, counted as a failure; forgiven)
            return
        if view.get("phase") != "error" or why in self._live_said:
            return
        self._live_said.add(why)
        words = {"gave-up": LIVE_GAVE_UP, "no-developer-file": LIVE_NO_FILE}.get(why)
        if words is None:
            words = LIVE_TOLD.format(why=said(str(view.get("text") or "")))
            if not view.get("text") or len(words) > MOST:
                words = LIVE_FAILED
        self.say(words)

    def _strangers(self, agreed: frozenset = frozenset()) -> Optional[Any]:
        """Compares the looks on the Floor's card with those kept here: LooksGuard.compare's answer."""
        send, settings, numbers = module("floor_send"), self.choices.settings, self._numbers()
        return self.guard.compare(self._scenes(), send.stored_scenes(settings, numbers=numbers),
                                  send.stored_blocks(settings, numbers=numbers), agreed)

    def scenes(self) -> dict:
        """The presets' looks on the Floor's card and on its screen, by the tool's `scenes`, which writes nothing."""
        return self._alone(self._scenes)

    def _scenes(self) -> dict:
        send, settings = module("floor_send"), self.choices.settings
        command = [*send.tool_command("scenes", self.record, self.record, settings)]
        at = command.index("--input")
        del command[at:at + 2]
        event = send.run_tool("scenes", None, self.record, settings=settings, timeout=READ_TIME, command=command, link="pipe")
        if event.get("event") != "scenes":
            log.warning("the looks on the Floor were not read: %s", event.get("message"))
        return event

    def _numbers(self) -> dict:
        """The numbers the Floor gives its presets now; each look goes with its preset."""
        key, settings = module("focus_view").LOOKS_KEY, self.choices.settings
        before = settings.get(key)
        numbers = module("floor_send").fresh_numbers(settings, self.library.folder, read=preset_lists(self._transport), keep=lambda _: None)
        if settings.get(key) != before:
            self.choices.save({key: settings[key]})
        return numbers
