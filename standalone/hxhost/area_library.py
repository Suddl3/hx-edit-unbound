"""The NAM library, the Floor's capture store and its IR slots in the pages: `library`, `store`, `floor`, the slots of the state,
and what the pages ask of them (CONTRACT.md 4). Long work runs beside the session, so a knob never waits for it."""
from __future__ import annotations

import logging
import secrets
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, nullcontext
from pathlib import Path
from typing import Any, ContextManager, Optional

from . import capturelist, irfile
from .area import Area
from .artpacks import ArtPacks
from .capturestore import CaptureStore, focus_store
from .choices import Choices
from .editor import module
from .errors import FloorError, LinkLost, ListUnread, in_words
from .floorjobs import FloorJobs, JobBusy
from .floorlooks import FloorLooks
from .irs import IrError, IrLibrary, converted
from .irslots import PREVIEW, IrSlots, hash_of
from .iruse import IrUse
from .looksguard import LooksGuard
from .notices import Finished, Notice, PresetNamed, PresetStored
from .pagestate import IR, NAM
from .placeword import place_word
from .platforms import WINDOWS, open_file
from .players import Players, nam_name, numbers_played
from .preferences import ir_channel
from .presetkeep import Known, PresetKeep
from .presetstore import damaged, spoken
from .protocol import K
from .sendqueue import STORING, STORING_STOPS, SendQueue, Turn
from .session import NO_FLOOR
from .tooldesk import NoDesk
from .toolfetch import CONVERTER, FLOOR
from .toolpipe import ToolPipe
from .view import SessionView

log = logging.getLogger(__name__)

NO_ANSWER = "The Floor's store is not read yet. Try again in a moment."
NOT_AN_IR_NAME = "An IR name has letters, digits and signs, and no space at its ends."
NOT_READ = "What slot {} holds is not read yet. Try again in a moment."
TAKEN = "\u201c{1}\u201d goes to number {0}, so nothing was sent. Pick another number."
KEPT_FREE = f"Slot {PREVIEW} is kept free: captures are tried there."
USED_NOW = "The loaded preset uses that IR. Load another preset first."
IR_CHANGED = "That slot holds something else now. Nothing was changed."
CHECKING = "Checking which presets play it"
NOT_ALL_READ = "Which presets use it is not known yet: {}. Try again in a moment."
ASK_AGAIN_LOAD = "The preset was not loaded: something was changed or loaded on the Floor since you were asked. Ask for it again."
ASK_AGAIN = "Nothing was changed: this was asked again since, or the editor or the Floor was started anew. Ask for it again."
OTHERS_NOW = "The Floor's presets have changed: which of them use it is being read again. Try again in a moment."
NAMED = 20                                              # presets a question names, before it only counts them
PRESETS = 1                                             # the group of the notices about stored presets
FRESH = 60                                              # s that the stored presets' numbers are good for a mere question
NOT_MATCHED = ("Some of these captures may be from your library. To tell which, this program needs the NAM converter: "
               "File > Preferences gets it.")
SENDING = "Sending this capture to your Floor"
NO_NUMBER = "Every number of the Floor's store is taken, so nothing was sent. Take a capture off the Floor first."
NOT_FETCHED = "Nothing was sent: what it needs was not downloaded."
WAITING = "Waiting. It goes to the Floor after the ones before it."
TOO_LONG = ", or its path is longer than Windows allows." if WINDOWS else "."
NOT_TAKEN = {"export": "The capture was not exported: the folder is not there any more" + TOO_LONG,
             "nam": "No NAM files were found to import.",
             "namFolder": "Nothing was imported: the folder is not there any more" + TOO_LONG}
LOST = "the Floor was disconnected. Click again when it is back."
CLOSED = "the editor was closed before its turn."
TAKEN_BACK = "it was taken back."
ON_ITS_WAY = "That capture is on its way to the Floor already. Take it off when it is there."
IRS = "The IRs on your Floor are being read or changed."
FAR = 2.0                                               # s between two words on how far an import of IRs is
IMPORT, IMPORT_STOPS = "Captures are being added to your library.", "The captures added so far stay in it, the others are not added."
MOST, MANY = 2000, 50                                   # .nam files of one import; a folder or more than MANY are a file job, with its stop
QUIET = 10.0                                            # s that another program can have the captures' list open before the pages say so
ASKING = "Asking the Floor which presets changed ..."
CLOSING = 1.5                                           # s for a send under way when the program ends


def _brings(before: Any, now: tuple) -> bool:
    """Whether a capture is where there was none, or another one: more than removed or named anew. (each: FloorLooks.captures)"""
    held = {number: row.get("contentId") for number, row in (before[0] if before else {}).items()}
    return any(held.get(number) != row.get("contentId") for number, row in now[0].items())


def _stored(notice: Notice) -> Optional[list[tuple]]:
    """The places of stored presets a notice says are others; []: something of them that is not known here; None: it is of something else."""
    if isinstance(notice, (PresetStored, PresetNamed)):
        return [(notice.setlist, notice.preset)]
    return [] if type(notice) is Notice and isinstance(notice.data, dict) and notice.data.get(K.GROUP) == PRESETS else None


class LibraryArea(Area):
    """library: a nam_library.Library of our own (shelf.py). catalog: catalog.Catalog. data: our folder. reads: each Floor that comes is
    asked what pictures it holds. tools: a ToolDesk."""

    def __init__(self, jobs: FloorJobs, library: Any, catalog: Any, choices: Choices, data: Path,
                 looks: Optional[FloorLooks] = None, reads: bool = False, tools: Any = None):
        super().__init__()
        self._tools = tools or NoDesk(choices.settings)
        self.asks = {"clear": self._clear, "irRename": self._rename_ir, "irMove": self._ask_move, "irClear": self._clear_aloud,
                     "irCopy": self._ask_copy, "answer:clear": self._answered, "answer:irs": self._answered, "answer:load": self._load_answered}
        self.own = {"library": self._later(self._library), "floor": self._later(self._floor), "answer:floor": self._later(self._answered),
                    "menu:checkSlots": self._later(self._read_anew)}
        picked = self._later(self._chosen)
        self.chooses = {kind: lambda value: picked("", value)
                        for kind in ("nam", "namFolder", "picture", "export", "irs", "irsInto", "irExport", "dragIr", "liveJson")}
        self.library = self._shelf = library
        self._jobs, self._catalog, self._data = jobs, catalog, Path(data)
        self._store = CaptureStore(jobs, library, choices.settings)
        self._players = Players(lambda: self.session.view, lambda: self._store.firmware, catalog, lambda client, stop: self._use.every(client, stop),
                                lambda: self._use.changes)
        jobs.users = self._players.users
        self._use = IrUse(jobs, catalog, self._plays_slot, lambda: self.session.view.irs, self._send_use, self._sums,
                          PresetKeep(self._data / "floor-presets.bin"))
        self._questions: dict[str, Callable[[], None]] = {}             # the open ones: {id: what is done after a yes}
        self._load: Optional[tuple] = None              # (id, setlist, number, what is loaded now) of the damaged preset the player is asked about
        self._told_of: set = set()                      # (place, bytes) of the damaged presets the player was told of
        self._there = False                             # the Workbench has loaded: it shows what is said
        self._shown_use: Any = None
        self._use_order = threading.Lock()              # what is known last is sent last
        self._last_seen = SessionView()
        self._played: tuple = (None, None, [])          # (preset, firmware, the slots it plays)
        self._looks = looks or FloorLooks(jobs.transport, ToolPipe(jobs.transport), library, choices, LooksGuard(self._data))
        self._looks.say = lambda text: self.say(text)
        self._looks.setlist_names = lambda: self.session.view.setlists
        self._looks.first = jobs.asked
        self._slots = IrSlots(self._data / "ir-slots.json", library, jobs, self._looks.slots_hold)
        self._choices = choices
        self._art = ArtPacks(self._looks, self._post_floor, lambda text: self.say(text), self._followed,
                             lambda kind: self.send({"type": "choose", "kind": kind}), jobs.work,
                             lambda title, text, detail, button, then: self._ask("floor", title, text, detail, button, then, "Cancel"),
                             lambda names, what, then: self._tools.need(names, what, lambda: self._start(self._desk, then)))
        self._reads, self._names = reads, choices.floor_names()
        choices.follow(module("floor_send").gear_shown(choices.settings, library.folder))       # (as last read)
        self._desk = ThreadPoolExecutor(1, "library")   # the files on this PC, and what the pages are shown
        self._bench = ThreadPoolExecutor(1, "library-floor")        # what the user asked of the Floor
        self._sends = SendQueue(jobs.work, lambda: self._moving is not None and self._moving.state == "moving", CLOSED)
        self._amp_over: list = []                       # the key of the amp in hand once that is done: its number is not held any more
        self._imports = ThreadPoolExecutor(1, "library-import")     # captures from files: sends and edits go on beside it
        self._held_since: Optional[float] = None        # another program has the captures' list open since then
        self._scan = ThreadPoolExecutor(1, "library-slots")         # a new Floor's store and slots, read in the background
        self._connected = False
        self._gone = threading.Event()                  # set when the Floor goes
        self._lock = threading.Lock()
        self._drawing = False
        self._settled = False                           # this Floor's store and slots were read
        self._captures: Any = None                      # as FloorLooks.captures, at the last drawing
        self._moving: Any = None                        # this connection's lite_migration_ui.LiteMigration
        self._messages: dict[str, dict] = {}            # the last of each type
        self._metadata: dict = {}
        self._clearing: Optional[list] = None
        self._aloud = False                             # its outcome is said, not only noted
        self._note: Optional[dict] = None
        self._primed = False                            # the library was converted to be compared with the slots
        self._slots_note: Optional[str] = None          # why it was not, for the slots' page
        self._far_at = 0.0                              # when it was said last how far an import of IRs is
        self.file_job: Callable[[], ContextManager[Callable[[], bool]]] = lambda: nullcontext(lambda: False)    # FilesArea.beside
        self.drawn: list[Callable[[], None]] = []       # called after each drawing, on a thread of this area
        library.subscribe(self._draw)
        self._draw()

    def attached(self) -> None:
        self._jobs.dragging = lambda: self.session.dragging
        self.session.hooks.stored.append(self._use.stored)
        self.session.hooks.heard.append(self._heard_first)
        self.session.hooks.notice.append(self._heard)
        self.session.hooks.asks_load.append(self._ask_load)

    def _heard_first(self, notice: Notice) -> None:
        """On the client's thread: a backup does not wait for the session's worker, which may be busy."""
        if (spots := _stored(notice)) is not None:
            self._use.told(*spots)

    def _heard(self, notice: Notice) -> None:
        """What the Floor tells: a stored preset is another one, or somebody plays with a knob."""
        if spots := _stored(notice):
            self._use.stored(*spots[0])
        elif spots is not None:
            self._use.restart()
        if not isinstance(notice, Finished):
            self._use.stir()

    # -- to the pages
    def first(self, page: str) -> list[dict]:
        if page != "workbench":
            return self._kept(page)
        self._there = True
        notices = [{"type": "notice", "text": text} for text in self._damage()]
        return [self._use.message(), *self._kept(page), *notices]

    def _kept(self, page: str) -> list[dict]:
        kinds = ("library", "floor") if page == "workbench" else ("store", "floor")
        return [self._messages[kind] for kind in kinds if kind in self._messages]

    def seen(self, view: SessionView) -> None:
        if not view.connected and view.problem == NO_FLOOR and module("floor_send").floor_restarted(self.library.folder):
            self._start(self._desk, self._art.show)     # (switched off: the restart a send asks for)
        before, self._last_seen = self._last_seen, view
        if before.preset is not view.preset or before.selected != view.selected:
            self._use.stir()
        if before.connected != view.connected:
            self._use.leave()                           # (state() starts it for a new connection)
            with self._lock:                            # (what was asked of slots is of the Floor that was there)
                self._questions = {id: then for id, then in self._questions.items() if id.startswith("floor:")}
        if before.connected != view.connected or before.irs is not view.irs:
            self._send_use()

    def _send_use(self) -> None:
        with self._use_order:
            message = self._use.message()
            if message != self._shown_use and hasattr(self, "post"):
                self._shown_use = message
                self.post(message, "workbench")
        if message["read"]["state"] == "read" and self._there:
            for text in self._damage():
                self.say(text)

    # -- damaged presets
    def damaged(self, setlist: int, number: int) -> bool:
        """Whether what is stored there is no whole preset. A place that was not looked at yet is read; one that cannot be read now
        counts as whole."""
        spot = setlist, number
        if not self._use.unknown(spot):
            return spot in self._use.damaged()
        try:
            with self._jobs.turn(wait=0.5):
                return damaged(self.session.client.read_stored_preset(*spot))
        except LinkLost:
            raise
        except (FloorError, JobBusy) as error:
            log.warning("preset %d:%d was not looked at: %s", *spot, error)
            return False

    def _damage(self) -> list[str]:
        """What the player is told of damaged presets, once, when all are read."""
        if not self._use.complete:
            return []
        with self._lock:
            new = self._use.damaged().items() - self._told_of
            self._told_of |= new
        if not new:
            return []
        where = spoken([spot for spot, _ in new], self.session.view.setlists)
        return [f"The preset at {where} is damaged. You can replace it with another one." if len(new) == 1 else
                f"{len(new)} presets are damaged: {where}. You can replace them with others."]

    def _ask_load(self, setlist: int, number: int) -> bool:
        """Session.hooks.asks_load."""
        self._load = None
        if not self.damaged(setlist, number):
            return False
        self._load = f"load:{secrets.token_hex(8)}", setlist, number, (self.session.view.undo.loads, self.session.moves)
        self.send({"type": "ask", "id": self._load[0], "title": "Load preset", "buttons": ["Load", "Cancel"], "cancel": 1,
                   "text": f"The preset at {spoken([(setlist, number)], self.session.view.setlists)} is damaged. Load it all the same?",
                   "detail": "What the Floor does with it is not known. You can replace it with another preset instead."})
        return True

    def _load_answered(self, value: dict) -> None:
        if self._load is None or value.get("id") != self._load[0]:
            if value.get("button") == 0:
                self.say(ASK_AGAIN)
            return
        (_, setlist, number, on), self._load = self._load, None
        if value.get("button") != 0:
            return
        if on != (self.session.view.undo.loads, self.session.moves):    # (what was done since would be lost unasked)
            self.say(ASK_AGAIN_LOAD)
            return
        self.session.load(setlist, number)

    def state(self, view: SessionView) -> dict:
        with self._lock:
            if self._names != (names := self._choices.floor_names()):
                self._names = names                     # (Art packs says them too)
                self._start(self._desk, self._art.show)
            if view.connected != self._connected:
                self._connected = view.connected
                self._gone.set()
                self._looks.gone()
                self._settled = False
                if waited := self._sends.take():
                    self._start(self._desk, self._lost, waited)
                if view.connected:
                    self._gone = threading.Event()
                    self._start(self._scan, self._arrive, view, self._gone)
                else:
                    self._store.leave()
                    self._players.forget()
                    self._draw()
        if not view.connected or view.preset is None:
            return {}
        shown = self._slots.shown(view.irs, self._metadata)
        taken = {held["slot"] for held in shown["captures"] + shown["otherCaptures"]} | {PREVIEW}
        irs = sorted((e.index + 1, str(e.name)[:64]) for e in view.irs if e.index + 1 not in taken)
        return {**shown, "irs": [{"slot": slot, "name": name or f"IR {slot}"} for slot, name in irs],
                "clearing": self._clearing, "clearNote": self._note, "slotsPlayed": self._slots_played(view),
                "slotsNote": self._slots_note}

    def _slots_played(self, view: SessionView) -> list[int]:
        """The slots the loaded preset plays as it is now, in any snapshot and under any controller."""
        if self._played[0] is not view.preset or self._played[1] is not self._store.firmware:
            slots = self.slots_in(view.preset)
            self._played = view.preset, self._store.firmware, sorted(slots)
        return self._played[2]

    def close(self) -> None:
        self._gone.set()
        self._use.leave()
        self._looks.cancel()
        self._sends.close()
        end = time.monotonic() + CLOSING
        while self._jobs.lock.locked() and time.monotonic() < end:
            time.sleep(0.02)
        self._store.leave()
        self._desk.shutdown(wait=False, cancel_futures=True)
        self._bench.shutdown(wait=False, cancel_futures=True)
        self._imports.shutdown(wait=False, cancel_futures=True)
        self._scan.shutdown(wait=False, cancel_futures=True)
        self._looks.close()

    def _draw(self) -> None:
        """The pages get the library as it is now; many calls at once make one drawing."""
        if not self._drawing:
            self._drawing = True
            self._start(self._desk, self._draw_now)

    def _draw_now(self) -> None:
        self._drawing = False
        if self._list_is_held():
            return
        moving = self._moving
        view = self._store.view(moving.view() if moving and self._store.live else None, self._amp_sends())
        self._metadata = self._shelf.payload_metadata()
        if hasattr(self, "rules"):
            self.rules.library = view                   # (checked_clear, checked_capture)
        self._send({"type": "library", "library": view}, "workbench")
        self._send({"type": "store", "store": focus_store(view)}, "focus")
        if hasattr(self, "session"):                    # (the library can be read before that is there: the first connection draws again)
            self.session.refresh()
            for hook in self.drawn:
                hook()
        if (captures := self._looks.captures()) != self._captures:
            before, self._captures = self._captures, captures
            if self._settled:
                self._looks.waiting()
                self._art.captures_changed(_brings(before, captures))

    def _list_is_held(self) -> bool:
        """Whether the pages keep the library they have, as its list cannot be read for the moment. It is drawn again until it can."""
        problem = capturelist.unread(self._shelf.folder)
        if not capturelist.held(problem):
            self._held_since = None
        elif self._held_since is None:
            self._held_since = time.monotonic()
        if problem:
            again = threading.Timer(1.0, self._draw)
            again.daemon = True
            again.start()
        else:
            self._nothing_left_over()
        return self._held_since is not None and time.monotonic() - self._held_since < QUIET

    def _nothing_left_over(self) -> None:
        """What the list says is to go to the Floor, though nothing of it is in hand or waits: its send ended while the list could not
        be written."""
        if self._sends.busy or self._moving is not None and self._moving.state == "moving":
            return
        try:
            for identity, record in self._shelf.amp_records().items():
                if record.get("todo"):
                    self._let_go(identity)
            for item in self._shelf.floor_queue():
                self._shelf.record_floor_result(item["id"], "drop")
        except (OSError, ValueError, KeyError) as error:
            log.warning("what was left over of a send: %s", error)

    def presets_written(self) -> None:
        """Stored presets were replaced: which of them play a capture is to be read anew."""
        self._players.forget()

    def _followed(self) -> None:
        """The pages show other pictures or names now."""
        if hasattr(self, "post"):
            self.post(self._choices.options(), "workbench")
            self.refresh()

    def _post_floor(self, state: dict) -> None:
        self._send({"type": "floor", "floor": state}, "")

    def _send(self, message: dict, page: str) -> None:
        self._messages[message["type"]] = message
        if hasattr(self, "post"):
            self.post(message, page)

    # -- threads
    def _later(self, do: Callable[[Any], None]) -> Callable[[str, Any], None]:
        return lambda page, value: self._start(self._desk, do, value)

    def _start(self, pool: ThreadPoolExecutor, do: Callable, *given: Any) -> None:
        try:
            pool.submit(self._safely, do, *given)
        except RuntimeError:                            # the program ends
            pass

    def _safely(self, do: Callable, *given: Any) -> None:
        try:
            do(*given)
        except (JobBusy, FloorError) as error:
            log.warning("%s", error)
            self.say(str(error) if isinstance(error, JobBusy) else f"The Floor did not do this: {error}")
        except ListUnread as error:                     # (looked for before anything is begun)
            self.say(_not_begun(error))
        except (OSError, ValueError, KeyError) as error:
            log.warning("the library: %s", error, exc_info=True)
            self.say(f"Library: {in_words(error)}.")
        except Exception:
            log.exception("the library")
            self.say("Something went wrong in the library. The editor's log says more.")

    # -- what changes the store: one after another, in the order asked
    def in_turn(self, key: Any, run: Callable[[], None], waits: Callable[[], None], ends: Callable[[str], None],
                taken: Callable[[], None] = lambda: None) -> None:
        """sendqueue.Turn. From any thread."""
        try:
            self._sends.add(Turn(key, lambda: self._safely(run), waits, ends, taken))
        except KeyError:
            self.say("That capture is not in the library.")
        except (ValueError, OSError) as error:
            self.say(f"{_capital(in_words(error))}.")

    def _lost(self, waited: list) -> None:
        self._sends.end(waited, LOST)
        self.say(f"{len(waited)} change{'s' * (len(waited) != 1)} of the captures on the Floor {'was' if len(waited) == 1 else 'were'} not begun: {LOST}")

    # -- a Floor has come
    def _arrive(self, view: SessionView, gone: threading.Event) -> None:
        self._players.forget()
        started = False
        try:
            self._store.arrive(getattr(view, "firmware", None))
            if gone.is_set():
                self._store.leave()
                return
            facts, store = module("floor_firmware"), self._store.live       # (the looks' pictures go by the store's numbers)
            if self._store.said:
                self._choices.save({facts.STORE_SEEN: facts.store_reported(self._store.firmware)})
            module("floor_store").set_store_list(lambda: store.listing()[0])
            self._moving = self._migration(store, self._moving)
            self._draw()
            self._store.read(done=self._draw)
            started = True                              # (before the slots: a send waits for the presets, and the slots for the send)
            self._ask_presets(gone)
            self._read_slots(view.irs, gone)
            if not gone.is_set():
                self._settled = True
                (self._art.arrived if self._reads else self._looks.waiting)()
        except FloorError as error:                     # (the session tells it, and tries again)
            log.info("the store and the IR slots were not read: %s", error)
        finally:
            if not started and not gone.is_set():
                self._ask_presets(gone)

    def _ask_presets(self, gone: threading.Event) -> None:
        if self._says_sums():
            self._looks.sums_come()
        self._use.arrive(self.session.client, gone)

    def _says_sums(self) -> bool:
        """Only HX Unbound's firmware can say them, and only with tools that ask."""
        return self._reads and self._store.firmware is not None and self._looks.says_sums()

    def _sums(self, client: Any, gone: threading.Event) -> Optional[tuple]:
        """IrUse's sums."""
        if not self._says_sums():
            return None
        while (left := client.rest()) > 0:
            if gone.wait(left):
                return None
        try:
            return self._looks.preset_sums(gone)
        finally:
            if self._settled:                           # (it ended the live look's tool; before that _arrive has a look yet to come)
                self._looks.waiting()

    def presets_known(self, stop: threading.Event, told: Callable[[str], None]) -> Optional[Known]:
        """FilesArea's known."""
        if not self._says_sums():
            return None
        told(ASKING)
        return self._use.known(self.session.client, stop)

    def _read_slots(self, irs: tuple, gone: threading.Event) -> None:
        self._slots.tell(irs)
        self._slots.read(self.session.client, irs, gone)
        self._draw()
        self._match(irs)

    def _match(self, irs: tuple) -> None:
        """Which captures of the library the slots hold. Nobody is asked for the converter here: the slots' page says that it is missing."""
        strange, there = self._slots.strangers(irs, self._shelf.payload_metadata()), self._tools.there(CONVERTER)
        if strange and there and not self._primed:
            self._primed = True                         # (converts each capture of the library once: only when it can help)
            threading.Thread(target=self._prime, name="library-index", daemon=True).start()
        note, self._slots_note = self._slots_note, NOT_MATCHED if strange and not there and not self._primed else None
        if note != self._slots_note:
            self.refresh()

    def _read_anew(self, value: Any) -> None:
        """Every IR slot read again, whatever was known of it."""
        if self._connected:
            self._slots.forget()
            self._use.restart()
            self._start(self._scan, self.list_irs)     # (what is in them can have changed unsaid)
            self.say("The Floor's IR slots are being read again.")
        else:
            self.say("The Floor is not connected.")

    def _prime(self) -> None:
        converter = module("floor_lite_store").converter_path()
        with tempfile.TemporaryDirectory(prefix="hxu-index-", ignore_cleanup_errors=True) as folder:
            module("floor_inventory").prime_library(self._shelf, converter, Path(folder), timeout=120)

    def floor(self) -> tuple:
        """(what the Floor said of itself, its LiveStore), None for what is not known."""
        return self._store.firmware, self._store.live

    def put(self, identity: str, version: str) -> None:
        """A capture of the library to the Floor's store, as its own Put on Floor does. From any thread."""
        if module("floor_firmware").version_store(self._store.firmware):
            self._start(self._desk, self._put_version, identity, version)
        else:
            self._start(self._desk, self._store_job, "storeSend", identity, version)

    def _put_version(self, identity: str, version: str) -> None:
        """To the number of its amp; an amp without one gets the next free."""
        number = module("floor_amps").number_of(self._shelf.entries().get(identity) or {})
        if number is None:
            live = self._store.live
            if live is None or live.listing()[0] is None or not isinstance(live.summary, dict):
                self.say(NO_ANSWER)
                return
            number = self._store.view(sends=self._amp_sends())["amps"]["nextFree"]
            if number is None:
                self.say(NO_NUMBER)
                return
        self._amp("ampSend", identity, {"num": number, "variants": [version], "replace": False})

    def capture_number(self, identity: str, version: str) -> Optional[int]:
        """What a NAM block's first value must be to play this version of a capture: its number in the store, or its IR slot. None: it
        is not on the Floor, or not known to be."""
        if module("floor_firmware").store_variant(self._store.firmware, version):
            amp = (self._shelf.entries().get(identity) or {}).get("floorAmp") or {}
            if version != "full" and module("floor_firmware").version_store(self._store.firmware) and \
                    ((amp.get("versions") or {}).get(version) or {}).get("state") == "on-floor":
                return amp.get("num")
            record = self._shelf.floor_record(module("nam_library").store_key(identity, version)) or {}
            return record.get("idx") if record.get("state") == "on-floor" else None
        shown = self._slots.shown(self.session.view.irs, self._metadata)
        held = shown["captures"] if version == "original" else [c for c in shown["versionCaptures"] if c["version"] == version]
        return next((c["slot"] for c in held if c["id"] == identity), None)

    def put_in_slot(self, identity: str, payload: bytes) -> int:
        """STORAGE: a converted capture into the lowest free IR slot; its number, from 1."""
        name = irfile.printable(self._shelf.entries()[identity].get("name") or "Capture")[:irfile.NAME_LIMIT].rstrip()
        try:
            with self._jobs.work.doing("An IR is being put on your Floor."), self._jobs.asked(), self._jobs.irs():
                irs = IrLibrary(self.session.client)
                irs.write(slot := _free_slot(irs.entries()), name, payload)
        finally:
            self.list_irs()
        with tempfile.TemporaryDirectory(prefix="hxu-put-", ignore_cleanup_errors=True) as folder:
            made = Path(folder) / "capture.wav"
            made.write_bytes(irfile.wav_from_ir(payload, name))
            self._shelf.register_payload(identity, made)
        return slot + 1

    # -- `library`
    def _library(self, value: Any) -> None:
        do = value.get("do") if isinstance(value, dict) else None
        pages, live = module("workbench"), self._store.live
        if do not in ("view", None, "liteMigration", "storeList", "ampUsers"):
            try:
                capturelist.wait(self._shelf.folder)
            except ListUnread as error:
                if do not in pages.AMP_EDITS or do == "ampCancel" or not isinstance(value.get("id"), str):
                    raise
                self._amp_done(value["id"], {"ok": False, "words": _not_begun(error), "queued": False, "touched": False})
                return                                  # (the send window has its answer)
        if do in ("view", None):
            self._draw()
        elif do == "liteMigration":
            if (asked := module("lite_migration_ui").checked(value)) and self._moving:
                moving = self._moving
                moving.act(asked)
                if asked == "move" and moving.state == "moving":
                    self._jobs.work.follow(lambda: moving.state == "moving", STORING, STORING_STOPS, lambda: moving.act("stop"))
        elif do == "storeList":
            if self._ready():
                threading.Thread(target=self._store.read, args=(self._draw,), name="library-list", daemon=True).start()
        elif do == "storeRemoveNumber":
            if (asked := pages.checked_store_remove(value)) and self._ready():
                def remove() -> None:
                    self._read_presets()
                    live.remove_number(self._shelf, *asked, self._store.firmware, self._told, done=self._draw).join()
                self.in_turn(("number", *asked), remove, lambda: None, lambda why: None)
        elif do in pages.AMP_EDITS:
            if asked := pages.checked_amp(value, self._shelf.entries()):
                self._amp(*asked)
        elif edit := pages.checked_library(value, self._shelf.entries()):
            if edit[0] in ("storeSend", "storeRemove"):
                self._store_job(*edit)
            else:
                self._edit(*edit)

    def _migration(self, live: Any, before: Any) -> Any:
        """STORAGE, only by its `move`: Lite captures out of IR slots into the store. The slots are emptied by `clear`."""
        def check() -> None:
            irs, gone = self.session.view.irs, self._gone
            count[0] = len(self._slots.captures(irs))
            self._start(self._bench, self._check_slots, made, irs, gone)
        count = [0]
        made = module("lite_migration_ui").LiteMigration(
            self._shelf, live, self._store.firmware, payloads=self._slots.wavs, changed=self._draw, check_slots=check,
            names=lambda: self._slots.captures(self.session.view.irs), slot_total=lambda: count[0])
        made.dismissed = bool(before and before.dismissed)
        return made

    def _check_slots(self, moving: Any, irs: tuple, gone: threading.Event) -> None:
        moving.slot_status({"state": "checking", "checked": 0})
        try:
            self._slots.read_captures(self.session.client, irs, gone, lambda n: moving.slot_status({"state": "checking", "checked": n}))
        except (FloorError, JobBusy) as error:
            log.warning("the IR slots were not read: %s", error)
            moving.slot_status({"state": "disconnected" if gone.is_set() else "preparation-failed"})
        else:
            moving.slot_status({"state": "complete"})

    def _edit(self, do: str, identity: Optional[str], choice: Any) -> None:
        """A change of our own library on this PC."""
        shelf = self._shelf
        {"gear": lambda: shelf.update(identity, gear=choice), "instrument": lambda: shelf.set_instrument(identity, choice or None),
         "icon": lambda: shelf.set_icon(identity, choice), "iconDelete": lambda: shelf.remove_picture(choice),
         "remove": lambda: self._remove([identity]), "removeMany": lambda: self._remove(choice),
         "openSource": lambda: open_file(choice)}[do]()

    def _remove(self, gone: Any) -> None:
        """What still waits to be done with these captures on the Floor is not done, and nothing is said of it."""
        waited = self._sends.take(lambda key: (key[1] if key[0] in ("amp", "slot") else str(key[0]).partition(":")[0]) in gone)
        try:
            self._shelf.remove_many(gone)
        except Exception:                               # (they may be there still)
            self._sends.end(waited, "the library could not be changed.")
            raise
        for identity in {turn.key[1] for turn in waited if turn.key[0] == "amp"}:
            self._shelf.set_floor_progress(module("floor_amps").step_id(identity, "live"), None)

    def needs(self, identity: str, versions: Iterable[str], what: str, then: Callable[[], None], instead: Callable[[], None] = lambda: None) -> bool:
        """ToolDesk.need for what converts these versions of a capture of the library to the Floor's own form. then() is on the desk's thread."""
        return self._tools.need(self._converters(identity, versions), what, lambda: self._start(self._desk, then), instead)

    def _converters(self, identity: str, versions: Iterable[str]) -> list[str]:
        store, found = module("floor_lite_store"), set()
        for version in versions:
            try:
                if version == "full":
                    found.add(FLOOR)
                elif store.source_path(self._shelf, identity, version).suffix.lower() == ".nam":        # (another is in the Floor's form already)
                    found.add(CONVERTER)
            except (OSError, ValueError):               # (the send itself says what is wrong with it)
                pass
        return sorted(found, reverse=True)

    def _store_job(self, do: str, identity: str, version: Optional[str]) -> None:
        if not self._ready():
            return
        if do == "storeSend" and not self.needs(identity, [version or "full"], SENDING, lambda: self._store_job(do, identity, version)):
            return
        key, action = module("nam_library").store_key(identity, version or "full"), "send" if do == "storeSend" else "remove"
        if action == "remove" and self._sends.take((key, "send").__eq__):
            self._shelf.record_floor_result(key, "drop")
            if not self._on_floor(key):                 # (the row's Cancel)
                return
        self.in_turn((key, action), lambda: self._store_now(key, action), lambda: self._store_waits(key, action),
                     lambda why: self._store_ends(key, action, why))

    def _on_floor(self, key: str) -> bool:
        return (self._shelf.floor_record(key) or {}).get("state") in module("floor_store_live").ON_FLOOR_STATES

    def _store_waits(self, key: str, action: str) -> None:
        if action == "send" or self._on_floor(key):     # (else its send is in hand)
            self._shelf.queue_floor_action(key, action)
            self._shelf.record_floor_result(key, "keep", message=WAITING)

    def _store_ends(self, key: str, action: str, why: str) -> None:
        self._shelf.record_floor_result(key, "drop", message=f"Not sent: {why}" if action == "send" else "")

    def _store_now(self, key: str, action: str) -> None:
        live, firmware, said = self._store.live, self._store.firmware, [""]
        if not self._store.there:
            self._store_ends(key, action, LOST)
            return

        def told(words: Any) -> None:
            said.append(words)
            self._told(words)
        try:
            if action == "send":
                self._shelf.set_floor_progress(key, module("floor_store_live").SENDING)
            else:
                self._read_presets(key)
            live.click(self._shelf, key, action, firmware, told).join()
        finally:
            if self._shelf.progress_of(key):
                self._shelf.set_floor_progress(key, None)
            if any((item["id"], item["action"]) == (key, action) for item in self._shelf.floor_queue()):     # (it was refused)
                self._shelf.record_floor_result(key, "drop", message=said[-1] if action == "send" else "")

    def _amp(self, do: str, identity: Optional[str], request: dict) -> None:
        firmware = self._store.firmware
        if do == "ampCancel":
            if waited := self._sends.take(lambda key: key[:2] == ("amp", identity)):
                self._sends.end(waited, TAKEN_BACK)
            elif any(key[:2] == ("amp", identity) for key in self._sends.keys()[0]):
                self.say(ON_ITS_WAY)
            else:
                self._let_go(identity)
            return
        if not self._ready() or not module("floor_firmware").version_store(firmware):
            return
        if do == "ampUsers":
            sender = module("floor_store_live").AmpSender(self._store.live)

            def users() -> None:
                self._read_presets(fresh=FRESH)
                self._session("ampUsers", {"num": request["num"], "all": True, **sender.users(request["num"], firmware)})
            self._start(self._bench, users)
            return
        asked = {**request, "do": {"ampSend": "send", "ampOff": "off", "ampMove": "move"}[do]}
        number = request.get("num")
        if do == "ampSend" and not self.needs(identity, self._goes_with(identity, request), SENDING, lambda: self._amp(do, identity, request), lambda: self._amp_done(
                identity, {"ok": False, "words": NOT_FETCHED, "queued": False, "touched": False})):
            return
        if other := next((other for other, there, _ in self._amp_sends() if other != identity and there == number), None):
            words = TAKEN.format(number, self._shelf.entries().get(other, {}).get("name") or "Another capture")
            self.say(words)
            self._amp_done(identity, {"ok": False, "words": words, "queued": False, "touched": False})
            return
        key = "amp", identity, asked["do"], number, tuple(sorted(request.get("variants") or ())), bool(request.get("replace"))
        self.in_turn(key, lambda: self._amp_now(identity, asked), lambda: self._amp_waits(identity), lambda why: self._amp_ends(identity, asked, why),
                     lambda: self._amp_taken(identity, asked))

    def _amp_sends(self) -> list[tuple[str, int, bool]]:
        """CaptureStore.view's sends: those in hand or waiting that have a number to go to."""
        running, waiting = self._sends.keys()
        return [(key[1], key[3], waits and key[2] == "send") for keys, waits in ((running, False), (waiting, True))
                for key in keys if key[0] == "amp" and key[3] and not any(key is over for over in self._amp_over)]

    def _amp_queues(self, identity: str, asked: dict) -> bool:
        """Whether the record can say already what is to be sent: nothing comes off a number for it."""
        own = module("floor_amps").number_of(self._shelf.entries().get(identity) or {})
        return asked["do"] == "send" and not asked.get("replace") and own in (None, asked["num"]) and not self._full_moves(identity, asked)

    def _full_moves(self, identity: str, asked: dict) -> bool:
        """Whether the Full asked for takes something from a number, unless a preset plays it (AmpSender._full_stays): itself from
        another one, or its amp's older Lite 16 or Lite 14 from where it goes."""
        amps, entry = module("floor_amps"), self._shelf.entries().get(identity) or {}
        return asked["do"] == "send" and "full" in asked["variants"] and \
            (amps.full_elsewhere(entry, asked["num"]) is not None or bool(amps.full_silences(entry, asked["num"], self._store.firmware)))

    def _goes_with(self, identity: str, request: dict) -> list[str]:
        """The versions a send converts: an older copy that is where the Full goes gets a place of its own first."""
        there = module("floor_amps").in_the_way(self._shelf.entries().get(identity) or {}, request["num"]) if "full" in request["variants"] else None
        return [*request["variants"], *([there] if there and there not in request["variants"] else [])]

    def _amp_turns(self, identity: str) -> tuple[int, int]:
        """(in hand and not over, waiting) of this amp."""
        running, waiting = self._sends.keys()
        return (sum(key[:2] == ("amp", identity) and not any(key is over for over in self._amp_over) for key in running),
                sum(key[:2] == ("amp", identity) for key in waiting))

    def _amp_taken(self, identity: str, asked: dict) -> None:
        """The record says at the click what is to be sent, but for a further send of the same amp: the one before would send its
        versions too, and lose its own when it is taken back."""
        if sum(self._amp_turns(identity)) == 1 and self._amp_queues(identity, asked):
            ok, words = module("floor_amps").queue_send(self._shelf, identity, asked["num"], asked["variants"])
            if not ok:
                self._amp_done(identity, {"ok": False, "words": words, "queued": False, "touched": False})
                raise ValueError(words)

    def _amp_waits(self, identity: str) -> None:
        self._shelf.set_floor_progress(module("floor_amps").step_id(identity, "live"), "Waiting")

    def _let_go(self, identity: str) -> None:
        """Nothing is to go there any more: a number that holds nothing of the amp is free again."""
        if any(self._amp_turns(identity)):
            return                                      # (another send of it is in hand or waits)
        amps, entry = module("floor_amps"), self._shelf.entries().get(identity) or {}
        old = amps.old_copies(entry, amps.number_of(entry))

        def change(record: Optional[dict]) -> Optional[dict]:
            if record is None:
                return None
            record["todo"] = {}
            if not old and not any((held or {}).get("state") in amps.HELD for held in (record.get("versions") or {}).values()):
                record["num"] = None
            return amps._clean(record)
        self._shelf.change_amp(identity, change)

    def _amp_ends(self, identity: str, asked: dict, why: str) -> None:
        amps = module("floor_amps")
        try:
            if why != TAKEN_BACK and not self._amp_turns(identity)[0] and self._amp_queues(identity, asked):
                amps.queue_send(self._shelf, identity, asked["num"], asked["variants"])     # (a further send's are not in it yet)
                for item in amps.amp_queue(self._shelf):
                    if item["identity"] == identity:
                        self._shelf.change_amp(identity, amps._note_failed(identity, item["num"], f"Did not arrive: {why}", step=item["step"],
                                                                           requeue=False, variant=item["variant"]))
            self._let_go(identity)
        except (OSError, ValueError, KeyError) as error:            # (_nothing_left_over, once the list can be written)
            log.warning("a send that has ended: %s", error)
        self._shelf.set_floor_progress(amps.step_id(identity, "live"), None)
        self._amp_done(identity, {"ok": False, "words": f"{'Nothing was sent' if asked['do'] == 'send' else 'Nothing was changed'}: {why}",
                                  "queued": False, "touched": False})

    def _amp_now(self, identity: str, asked: dict) -> None:
        amps, live = module("floor_amps"), self._store.live
        if not self._store.there:
            self._amp_over = self._sends.keys()[0]
            self._amp_ends(identity, asked, LOST)
            return
        said: list[dict] = []
        try:
            code, own = module("floor_store_live"), amps.number_of(self._shelf.entries().get(identity) or {})
            if code.moves(asked["do"], own, asked.get("num")) or self._full_moves(identity, asked):     # (only what leaves a number asks who plays it)
                self._read_presets(amps.step_id(identity, "live"))
            else:
                with self._jobs.transport.between_loads():  # (a preset just loaded is settled first)
                    pass
            code.AmpSender(live).click(self._shelf, identity, asked, self._store.firmware, self._told, outcome=said.append).join()
            self._amp_over = self._sends.keys()[0]
            self._let_go(identity)
        except (OSError, ValueError, KeyError) as error:            # (the send window waits for an answer all the same)
            log.warning("a send: %s", error)
            self._amp_over = self._sends.keys()[0]
            said = said or [{"ok": False, "words": f"{_capital(in_words(error))}.", "queued": False, "touched": True}]
        for outcome in said:
            self._amp_done(identity, outcome if outcome.get("ok") else {**outcome, "words": self._well_said(outcome.get("words"))})

    def _amp_done(self, identity: str, said: dict) -> None:
        self._done_after_drawing({"id": identity, **said, "words": said.get("words")})

    def _read_presets(self, key: Optional[str] = None, fresh: float = 0.0) -> None:
        """Which numbers the stored presets play. Not read, the store code refuses to take anything off. key: the row that says so."""
        if key:
            self._shelf.set_floor_progress(key, CHECKING)
        try:
            with self._jobs.asked():
                self._players.read(self.session.client, self._gone, fresh)
        except FloorError as error:
            log.warning("the stored presets were not read: %s", error)
        finally:
            if key:
                self._shelf.set_floor_progress(key, None)

    def _on_irs(self, do: Callable, *given: Any) -> None:
        with self._jobs.work.doing(IRS, "The IR in hand is finished first.", lambda: None):     # (each asks work.check())
            do(*given)

    def _ready(self) -> bool:
        if self._store.there:
            return True
        self.say(self._store.status()[1] or NO_ANSWER)
        return False

    def _told(self, words: Any) -> None:
        if words:
            self.say(self._well_said(words))

    def _well_said(self, words: Any) -> Any:
        """Of a list that cannot be read the store's own code says that a capture is not in it."""
        problem = capturelist.unread(self._shelf.folder) if "not in the library" in str(words) else None
        return f"{_capital(in_words(problem))}." if problem else words

    def _done_after_drawing(self, data: dict) -> None:
        """The page judges a send by the library it has: that is sent first, on the same thread."""
        self._draw()
        self._start(self._desk, self._session, "ampDone", data)

    def _session(self, kind: str, data: dict) -> None:
        self.post({"type": "session", "kind": kind, "data": data}, "workbench")

    # -- `floor`
    def _floor(self, value: Any) -> None:
        if asked := module("focus_view").checked_floor_ask(value):
            self._art.ask(*asked)

    def show_gear(self, choice: str, then: Callable[[], None]) -> None:
        """Gear shows as that from now on (nam_catalog.GEAR_CHOICES); then() after it."""
        self._start(self._desk, lambda: (self._art.ask("use", choice), then()))

    def tools_changed(self) -> None:
        """The Floor tools or the developer file are others now: Art packs says so."""
        self._start(self._desk, self._art.show)

    def tools_came(self) -> None:
        """Fetched, or removed: what works in the background begins, or says that it is off."""
        self.tools_changed()
        if self._settled:
            self._start(self._scan, self._match, self.session.view.irs)
            (self._art.arrived if self._reads else self._looks.waiting)()

    # -- files and folders the app's dialog chose
    def _chosen(self, value: Any) -> None:
        """kinds nam, namFolder, picture, export: as the pages ask for them. irs (WAV files or folders, to free slots) and irExport
        (slots, one folder), irsInto (WAV files, the slot they go to and those behind it): the command page's."""
        kind = value.get("kind") if isinstance(value, dict) else None
        if kind == "dragIr":                            # {id, paths: [a folder of ours], slots}: `dragMade` when it is over
            paths = [Path(p) for p in value.get("paths") or () if isinstance(p, str) and p]
            slots = [s for s in value.get("slots") or () if type(s) is int and 1 <= s < PREVIEW]
            if paths and slots:
                self._start(self._bench, self._on_irs, self._drag_irs, slots, paths[0], value.get("id"))
            return
        if kind in ("irs", "irExport"):
            paths = [Path(p) for p in value.get("paths") or () if isinstance(p, str) and p]
            slots = [s for s in value.get("slots") or () if type(s) is int and 1 <= s < PREVIEW]
            if paths and (kind == "irs" or slots):
                self._start(self._bench, self._on_irs, *((self._import_irs, paths) if kind == "irs" else (self._export_irs, slots, paths[0])))
            return
        if kind == "irsInto":
            paths, slot = [Path(p) for p in value.get("paths") or () if isinstance(p, str) and p], value.get("slot")
            if paths and type(slot) is int:
                self._start(self._bench, self._on_irs, self._import_into, sorted(paths), slot)
            return
        if kind == "liveJson":                          # (Art packs asked for it)
            self._art.developer_file(Path(value["paths"][0]))
            return
        pages, shelf = module("workbench"), self._shelf
        capturelist.wait(shelf.folder)
        found = pages.checked_chosen(value, shelf.entries(), tempfile.gettempdir())
        if found is None:
            self.say(NOT_TAKEN.get(str(kind), "That could not be used."))
            return
        kind, identity, paths = found
        if kind in ("nam", "namFolder"):
            self._start(self._imports, self._import_captures, paths)
        elif kind == "picture":
            shelf.set_icon(identity, shelf.add_picture(paths[0].read_bytes()))
            paths[0].unlink(missing_ok=True)
        else:
            self.say(f"Exported to {shelf.export(identity, paths[0])}")

    def _import_captures(self, paths: list) -> None:
        """Files and folders into the library, beside what else is asked of it."""
        shelf, stop, told = self._shelf, threading.Event(), time.monotonic()
        with ExitStack() as job:
            job.enter_context(self._jobs.work.doing(IMPORT, IMPORT_STOPS, stop.set))
            asked = job.enter_context(self.file_job()) if len(paths) > MANY or any(path.is_dir() for path in paths) else lambda: False

            def stopped() -> bool:
                return stop.is_set() or asked()

            def step(done: int, total: int) -> bool:
                nonlocal told
                if time.monotonic() - told >= FAR:
                    told = time.monotonic()
                    self.say(f"{done} of {total} .nam files\u2026")
                capturelist.wait_open(shelf.folder)
                return stopped()
            lost: list[OSError] = []
            files = capturelist.nam_files(paths, stopped, MOST, lost.append)
            if stopped():
                self.say("Stopped: nothing was added to your library.")
                return
            stats = module("workbench").import_files(shelf, files, MOST, step)
            if stats["why"]:
                stats["why"] = in_words(stats["why"])
            unread = f"{len(lost)} folder{'s' * (len(lost) != 1)} could not be read: {in_words(lost[0])}." if lost else ""
            self.say(" ".join(filter(None, (module("capture_facts").import_summary(stats) if files or not lost else "", unread))))

    # -- IR slots
    def _import_irs(self, paths: Iterable[Path]) -> None:
        """STORAGE: the files go to the lowest free slots, but not to the one captures are tried in."""
        files = [file for path in paths for file in (sorted(path.glob("*.wav")) if path.is_dir() else [path])]
        if not files:
            self.say("No WAV files were found.")
            return
        done, there, why = 0, [], ""
        with self.file_job() as stopped:
            self._far_at = time.monotonic()
            new, bad = self._converted(files)
            try:
                for name, samples in new:
                    self._jobs.work.check()
                    if stopped():
                        why = f" Stopped: the other {len(new) - done - len(there)} were not begun."
                        break
                    self._jobs.give_way(self._gone)
                    with self._jobs.asked(), self._jobs.irs():
                        irs = IrLibrary(self.session.client)
                        entries = irs.entries()
                        self._say_how_far(done + len(there), len(new), entries)
                        if known := next((entry for slot, entry in entries.items() if slot != PREVIEW - 1 and entry.raw.get(K.HASH) == irfile.digest(samples)), None):
                            there.append(f"{known.name} (slot {known.index + 1})")      # (a second one is made by irsInto and irCopy)
                            continue
                        slot = _free_slot(entries)
                        try:
                            irs.write(slot, name, samples)
                        except LinkLost:
                            raise
                        except FloorError as error:
                            why = f" Slot {slot + 1} ({name}): {in_words(error)}."
                            break
                    done += 1
            except (FloorError, JobBusy) as error:
                why = f" {_capital(in_words(error))}."
            finally:
                self.list_irs()
        count = _irs(done) if done == len(files) else f"{done} of {_irs(len(files))}"
        self.say(f"{count} put on the Floor.{why}{f' Left out: {_first(bad)}.' if bad else ''}{f' There already: {_first(there)}.' if there else ''}")

    def _say_how_far(self, done: int, total: int, entries: dict) -> None:
        """Now and then in an import of IRs: how many are done, and the pages list what has arrived."""
        if time.monotonic() - self._far_at >= FAR:
            self._far_at = time.monotonic()
            self.session.irs_are(tuple(entries.values()))
            self.say(f"{done} of {_irs(total)}\u2026")

    def _converted(self, paths: Iterable[Path]) -> tuple[list, list[str]]:
        """([(name, samples)] of the files that are IRs, the others and why)."""
        channel, new, bad = ir_channel(self._choices.settings), [], []
        for path in paths:
            self._jobs.work.check()
            try:
                new.append(converted(path, channel))
            except IrError as error:
                bad.append(f"{path.name} ({in_words(error.__cause__ or error)})")
        return new, bad

    def _import_into(self, paths: list, first: int) -> None:
        """STORAGE, after a question where something is replaced: the files go to this slot, from 1, and those behind it."""
        new, bad = self._converted(paths)
        if bad:                                         # (without it the others would go to other slots than were meant)
            self.say(f"Nothing was put on the Floor. Not to be used: {_first(bad)}.")
            return
        self._ask_or_fill(first, new)

    def _ask_copy(self, value: Any) -> None:
        self._start(self._bench, self._on_irs, self._copy_irs, value if isinstance(value, dict) else {})

    def _copy_irs(self, value: dict) -> None:
        """STORAGE, as _import_into: {from: [[slot from 1, name], ...] as the player saw them, to: the first slot}."""
        sources, first = value.get("from"), value.get("to")
        if type(first) is not int or not isinstance(sources, list) or not all(isinstance(s, list) and len(s) == 2 and type(s[0]) is int for s in sources):
            return
        held = []
        try:
            for slot, name in sources:
                self._jobs.work.check()
                with self._jobs.asked(), self._jobs.irs():
                    entry = IrLibrary(self.session.client).entries().get(slot - 1)
                    if entry is None or entry.name != name or slot == PREVIEW or slot in self._capture_slots():
                        self.say(IR_CHANGED)
                        return
                    held.append((name, self.session.client.read_ir(slot - 1)))
        except JobBusy as busy:
            self.say(str(busy))
            return
        self._ask_or_fill(first, held)

    def _ask_or_fill(self, first: int, new: list) -> None:
        """new: [(name, samples)] for the slots from `first`, from 1. What is there is named to the player first, with the presets that use it."""
        slots = range(first, first + len(new))
        if not new or not 1 <= first < PREVIEW or slots[-1] >= PREVIEW:
            self.say(f"{_irs(len(new))} from slot {first} on: that is more than there is room for. {KEPT_FREE}")
            return
        try:
            with self._jobs.asked(), self._jobs.irs():
                entries = {n + 1: entry for n, entry in IrLibrary(self.session.client).entries().items() if n + 1 in slots}
        except JobBusy as busy:
            self.say(str(busy))
            return
        shown, used, use = {slot: hash_of(entries[slot]) if slot in entries else None for slot in slots}, set(entries), self._use.message()
        if why := self._not_to_replace(used, use):
            self.say(f"Nothing was changed. {why}")
            return
        users = self._use.users(sorted(used), use)
        def fill() -> None:
            self._start(self._bench, self._on_irs, self._fill, dict(zip(slots, new)), shown, {_spot(row) for row in users})
        if not used:
            fill()
            return
        lines = [f"{slot}: \u201c{entries[slot].name}\u201d, and \u201c{name}\u201d comes there" for slot, (name, _) in zip(slots, new) if slot in entries]
        lines += [f"and {len(lines) - NAMED} more"] if len(lines) > NAMED else []
        self._ask("irs", "Replace IRs", f"Replace the {'IR' if len(used) == 1 else 'IRs'} in {_slots(sorted(used))}? {_used_by(users, len(used))}",
                  "\n".join([*lines[:NAMED], *lines[NAMED:][-1:], *(["", self._users_named(users, sorted(used), False)] if users else []), "", "What is replaced is kept as a file on this PC."]),
                  "Replace", fill)

    def _not_to_replace(self, slots: set, use: dict) -> str:
        """Why what these slots hold cannot make room now; "" when it can."""
        if captures := slots & self._capture_slots():
            return f"Slot {min(captures)} holds a NAM capture, not an IR."
        if unread := slots & self._slots.unread(self.session.view.irs):
            return NOT_READ.format(min(unread))
        if slots & self.slots_in(self.session.view.preset):
            return USED_NOW
        if slots and use["read"]["state"] != "read":
            self._use.hurry()
            return NOT_ALL_READ.format(self._use.progress())
        return ""

    def _fill(self, new: dict, shown: dict, agreed: set) -> None:
        """new: {slot from 1: (name, samples)}. shown: {slot: the hash of what was there, or None}. agreed: as _clear_slots."""
        slot, done, folder = 0, 0, self._kept_folder()
        with self.file_job() as stopped:
            self._far_at = time.monotonic()
            try:
                if any(shown.values()):
                    self._look_again()
                for slot, (name, samples) in new.items():
                    self._jobs.work.check()
                    if stopped():
                        kept = f" What was there is kept in {folder}." if folder.exists() else ""
                        self.say(f"{done} of {_irs(len(new))} put on the Floor. Stopped: from slot {slot} on nothing was changed.{kept}")
                        return
                    with self._jobs.asked(), self._jobs.irs():
                        irs = IrLibrary(self.session.client)
                        entries = irs.entries()
                        self._say_how_far(done, len(new), entries)
                        entry = entries.get(slot - 1)
                        if (hash_of(entry) if entry else None) != shown[slot]:
                            raise JobBusy("it holds something else now.")
                        if entry:
                            self._still_free(slot, agreed)
                        irs.replace(slot - 1, name, samples, folder)
                    done += 1
                self.say(f"{_irs(len(new))} put into {_slots(list(new))}." + (f" What was there is kept in {folder}." if any(shown.values()) else ""))
            except (FloorError, JobBusy) as error:
                lost = f" What was in slot {slot} is kept in {folder}." if isinstance(error, LinkLost) and folder.exists() else ""
                self.say(f"{done} of {_irs(len(new))} put on the Floor. {_of_slot(slot, error)}.{lost}")
            finally:
                self.list_irs()

    def _kept_folder(self) -> Path:
        return self._data / "kept-irs" / f"{time.strftime('%Y%m%d-%H%M%S')} {secrets.token_hex(2)}"

    def _write_irs(self, slots: list, folder: Path) -> None:
        for done, slot in enumerate(slots):
            try:
                self._jobs.work.check()
                with self._jobs.asked(), self._jobs.irs():
                    IrLibrary(self.session.client).export(slot - 1, folder)
            except (FloorError, JobBusy, OSError) as error:
                log.warning("the export of IRs: %s", error)
                raise JobBusy(f"{done} of {_irs(len(slots))} exported to {folder.name}. {_of_slot(slot, error)}.") from error

    def _drag_irs(self, slots: list, folder: Path, identity: Any) -> None:
        try:
            self._write_irs(slots, folder)
        finally:
            self.send({"type": "dragMade", "id": identity})

    def _export_irs(self, slots: list, folder: Path) -> None:
        self._write_irs(slots, folder)
        self.say(f"{len(slots)} IR{'s' * (len(slots) != 1)} exported to {folder}")

    def _rename_ir(self, value: Any) -> None:
        """STORAGE: {slot from 1, name: as the player saw it, new}. Read back."""
        slot, new = value.get("slot"), value.get("new")
        if (type(slot) is not int or not isinstance(new, str) or not 0 < len(new) <= irfile.NAME_LIMIT or new != new.strip()
                or not all(" " <= c <= "~" for c in new)):
            self.say(NOT_AN_IR_NAME)
            return
        try:
            with self._jobs.asked(), self._jobs.irs():
                def still() -> None:
                    entry = IrLibrary(self.session.client).entries().get(slot - 1)
                    if slot == PREVIEW or slot in self._capture_slots() or entry is None or entry.name != value.get("name"):
                        raise JobBusy(IR_CHANGED)
                self.session.client.rename_ir(slot - 1, new, still)
                if IrLibrary(self.session.client).entries()[slot - 1].name != new:
                    self.say("The Floor did not take this name.")
        except JobBusy as busy:
            self.say(str(busy))
        finally:
            self.list_irs()

    def _ask_move(self, value: Any) -> None:
        self._start(self._bench, self._on_irs, self._move_ir, value if isinstance(value, dict) else {})

    def _move_ir(self, value: dict) -> None:
        """STORAGE: {slot from 1, name, to, over: the name of the IR in the way, or null}, as the player saw them. Presets
        name an IR by what it holds, not by its slot."""
        slot, to = value.get("slot"), value.get("to")
        if any(type(n) is not int or not 1 <= n < PREVIEW for n in (slot, to)) or slot == to:
            self.say(f"An IR slot is a number from 1 to {PREVIEW - 1}.")
            return
        try:
            with self._jobs.asked(), self._jobs.irs():
                irs = IrLibrary(self.session.client)
                entries = irs.entries()
                name, over = (entry.name if (entry := entries.get(n - 1)) else None for n in (slot, to))
                if name is None or name != value.get("name") or over != value.get("over") or {slot, to} & self._capture_slots():
                    self.say(IR_CHANGED)
                    return
                if unread := {slot, to} & self._slots.unread(self.session.view.irs):
                    self.say(NOT_READ.format(min(unread)))      # (a capture is played by its slot's number)
                    return
                if {slot, to} & self.slots_in(self.session.view.preset):
                    self.say(USED_NOW)
                    return
                irs.move(slot - 1, to - 1, self._kept_folder())
            self.say(f"\u201c{name}\u201d is in slot {to}" + (f", \u201c{over}\u201d in slot {slot}." if over else "."))
        except (FloorError, JobBusy) as error:
            self.say(str(error))
        finally:
            self.list_irs()

    def _capture_slots(self) -> set:
        """The slots that hold captures, from 1: their names are not changed here."""
        shown = self._slots.shown(self.session.view.irs, self._metadata)
        return {held["slot"] for held in shown["captures"] + shown["otherCaptures"]}

    def _clear_aloud(self, value: Any) -> None:
        """The clear of a page that does not show the Workbench's note: the outcome is said."""
        self._aloud = not self._clearing
        self._clear(value)

    def _clear(self, value: Any) -> None:
        """On the session's worker: the check. STORAGE: the slots are emptied by the bench."""
        view, asked = self.session.view, self.rules.checked_clear(value)
        if self._clearing:
            return
        if asked is None:
            why = "They hold nothing, a block of this preset uses one, or one holds a capture that is not in the Floor's store."
        elif unread := set(asked["slots"]) & self._slots.unread(view.irs):
            why = NOT_READ.format(min(unread))
        elif used := set(asked["slots"]) & self.slots_in(view.preset):
            why = f"This preset uses slot {min(used)} in one of its snapshots."
        elif (use := self._use.message())["read"]["state"] != "read":
            self._use.hurry()
            why = NOT_ALL_READ.format(self._use.progress())
        else:
            self._ask_or_clear(asked["slots"], value.get("usage"), use)
            return
        self._not_cleared(why)

    def _ask_or_clear(self, slots: list, version: Any, use: dict) -> None:
        """version: of the `usage` the player saw when he agreed; use: the present one. The presets that use a slot, or may, are
        named to him before."""
        users, now = self._use.users(slots, use), use["read"]["version"]
        if users and version != now:
            aloud, self._aloud = self._aloud, False

            def again() -> None:                        # (what has changed since is asked again)
                self._aloud = aloud and not self._clearing
                self._clear({"slots": slots, "usage": now})
            self._ask("clear", "Clear IR slots", f"Clear {_slots(slots)}? {_used_by(users, len(slots))}", self._users_named(users, slots), "Clear", again)
            return
        hashes = {entry.index + 1: hash_of(entry) for entry in self.session.view.irs}
        self._clearing = slots
        self.session.refresh()
        self._start(self._bench, self._on_irs, self._clear_slots, {slot: hashes.get(slot) for slot in slots}, {_spot(row) for row in users})

    def _ask(self, kind: str, title: str, text: str, detail: str, button: str, then: Callable[[], None], no: str = "Keep") -> None:
        """The app's message box; then() after a yes: on the session's worker, for the kind "floor" on the desk. Every question stays
        open until it is answered, but of the kind "clear" the last one only."""
        id = f"{kind}:{secrets.token_hex(8)}"
        with self._lock:
            if kind == "clear":
                self._questions = {other: does for other, does in self._questions.items() if not other.startswith("clear:")}
            self._questions[id] = then
        self.send({"type": "ask", "id": id, "title": title, "buttons": [button, no], "cancel": 1, "text": text, "detail": detail})

    def _users_named(self, users: list, slots: list, cleared: bool = True) -> str:
        names, lines = self.session.view.setlists, []
        for row in users[:NAMED]:
            setlist = names[row["setlist"]] if row["setlist"] < len(names) else row["setlist"] + 1
            used = f"{'is damaged' if row.get('damaged') else 'could not be read'}: it may use one" if row.get("unread") else _slots([s for s in row["slots"] if s in slots])
            lines.append(f"{setlist} {place_word(row['preset'])} {row['name']}: {used}")
        if len(users) > NAMED:
            lines.append(f"and {len(users) - NAMED} more")
        return "\n".join([*lines, "", "They play nothing through that block until the slot is filled again. Undo does not bring a cleared slot back."
                           if cleared else "They look for the IR they were made with: they play nothing through that block until it is there again."])

    def _answered(self, value: dict) -> None:
        """The answer to a question of _ask."""
        with self._lock:
            then = self._questions.pop(str(value.get("id")), lambda: self.say(ASK_AGAIN))
        if value.get("button") == 0:
            then()

    def slots_in(self, preset: Any) -> set:
        """Every IR slot a preset plays, in any snapshot and under any controller."""
        return numbers_played(preset, self._catalog, self._plays_slot) if preset is not None else set()

    def slot_users(self, slot: int) -> str:
        """For a question about a slot: how many stored presets play it, in words."""
        use = self._use.message()
        users = self._use.users([slot], use)
        if use["read"]["state"] != "read":
            return "Which presets use it is not known yet."
        return f"{_count(users)} {'uses' if len(users) == 1 else 'use'} it." if users else "No stored preset uses it."

    def lite_in_slot(self, number: int) -> bool:
        """Whether a block with this model number is a NAM block that plays an IR slot, on the Floor that is there."""
        name = nam_name(number)
        return bool(name) and name not in module("floor_firmware").store_models(self.session.view.firmware or self._store.firmware)

    def _plays_slot(self, model: str) -> bool:
        stores = module("floor_firmware").store_models(self._store.firmware)
        return bool(IR.fullmatch(model)) or model in NAM and model not in stores

    def _clear_slots(self, wanted: dict, agreed: set) -> None:
        """wanted: {slot: the hash the page was shown there}. agreed: the places of the presets the player was told of."""
        slot, done = 0, 0
        try:
            self._look_again()
            for slot, shown in wanted.items():
                self._jobs.work.check()
                with self._jobs.asked(), self._jobs.irs():
                    irs = IrLibrary(self.session.client)
                    entry = irs.entries().get(slot - 1)
                    if entry is None or hash_of(entry) != shown:
                        raise JobBusy("it holds something else now.")
                    self._still_free(slot, agreed)
                    irs.clear(slot - 1, entry.raw.get(K.HASH))
                done += 1
        except (FloorError, JobBusy) as error:
            self._note = _note(f"{done} of {len(wanted)} slots were cleared. {_of_slot(slot, error)}." if slot else f"Nothing was cleared. {error}")
        finally:
            self._clearing = None
            if self._aloud:
                self._aloud = False
                self.say(f"{done} IR{'s' * (done != 1)} cleared." if done == len(wanted) else self._note["text"])
            self.list_irs()

    def _look_again(self) -> None:
        """Which presets use a slot is known as of now, or JobBusy."""
        with self._jobs.asked(), self._jobs.turn():
            if not self._use.look_again(self.session.client):
                self._use.hurry()
                raise JobBusy(OTHERS_NOW)

    def _still_free(self, slot: int, agreed: set) -> None:
        """The last look before a slot is emptied: JobBusy when a preset uses it that the player was not told of."""
        if slot in self.slots_in(self.session.view.preset):
            raise JobBusy("the loaded preset uses it now.")
        use = self._use.message()
        if use["read"]["state"] != "read" or {_spot(row) for row in self._use.users([slot], use)} - agreed:
            raise JobBusy("the presets have changed meanwhile. Ask for it again to see which of them use it.")

    def _not_cleared(self, why: str) -> None:
        self._note = _note(f"Nothing was cleared. {why}")
        if self._aloud:
            self._aloud = False
            self.say(self._note["text"])
        self.session.refresh()

    def list_irs(self) -> None:
        """After a change, from any thread: the list as the Floor has it, whatever came of the job."""
        try:
            irs = tuple(self.session.client.irs())
        except FloorError as error:                     # (a new connection reads it)
            log.warning("the IR list was not read: %s", error)
            self.session.refresh()
            return
        self.session.irs_are(irs)
        self._start(self._scan, self._read_slots, irs, self._gone)
        self.session.refresh()


def _free_slot(used: Any) -> int:
    """The lowest, from 0, but not the one captures are tried in."""
    free = next((slot for slot in range(PREVIEW - 1) if slot not in used), None)
    if free is None:
        raise JobBusy("There is no free IR slot left.")
    return free


def _note(text: str) -> dict:
    return {"text": text, "at": int(time.time() * 1000)}


def _spot(row: dict) -> tuple:
    return row["setlist"], row["preset"]


def _of_slot(slot: int, error: Exception) -> str:
    """Why, with the slot, from 1, named once. slot: 0 where none was begun."""
    why = in_words(error)
    return _capital(why) if not slot or why.startswith(f"slot {slot}") else f"Slot {slot}: {why}"


def _not_begun(error: ListUnread) -> str:
    return f"{_capital(in_words(error))}. Nothing was changed.{' Try again in a moment.' * capturelist.held(error)}"


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _first(names: list, most: int = 4) -> str:
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")


def _slots(slots: list) -> str:
    return f"slot {slots[0]}" if len(slots) == 1 else f"slots {', '.join(map(str, slots))}"


def _irs(count: int) -> str:
    return f"{count} IR{'s' * (count != 1)}"


def _used_by(users: list, slots: int) -> str:
    if not users:
        return "No stored preset uses it." if slots == 1 else "No stored preset uses them."
    return f"{_count(users)} {'uses' if len(users) == 1 else 'use'} {'it' if slots == 1 else 'them'}."


def _count(users: list) -> str:
    unread = sum(1 for row in users if row.get("unread"))
    words = f"{len(users)} preset{'s' * (len(users) != 1)}"
    return words if not unread else f"{words} ({unread} could not be read)"
