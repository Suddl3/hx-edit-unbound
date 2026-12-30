"""Floor look's Art packs: what this PC has, what the Floor said it holds (src/floor_send.py), and the sends of pictures and
looks. A send runs on a thread of its own, for up to an hour or more; one at a time."""
from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

from .editor import module
from .errors import in_words
from .floorlooks import ARRIVED_TIME, READ_TIME, FloorLooks
from .toolfetch import FLOOR
from .words import said, said_at
from .work import JobBusy, Work

log = logging.getLogger(__name__)
WORDS = {"send": "Sending to your Floor. Keep it on and this program open.", "apply": "Putting the look on your Floor.",
         "check": "Reading your Floor."}
CLOSING = {"send": ("Pictures are being sent to your Floor.", "Stopped now, Update your Floor goes on from there the next time."),
           "apply": ("The look is being put on your Floor.", "It takes a moment and is finished first.")}      # what the app asks at a close
NEEDS = {"send": "Sending pictures and looks to your Floor", "apply": "Putting the look on your Floor", "check": "Reading the pictures on your Floor"}
STOPPING = "Stopping after this piece."
LINK_REST = 3.0                                         # s after the last change of the Floor's captures, until their pictures are linked
THEIRS = ("missing", "error", "headline.message", "art.error", "live_state.text")       # what floor_send and the tools say in the state
# (title, text, detail, button) of what is asked before a job goes on
OTHER_PICTURES = ("Update your Floor", "The pictures on your Floor were last sent by another program or another PC.",
                  "This editor sends its own first, and the look with them. Only what differs is sent: from a few minutes to about half an hour. "
                  "Keep the Floor on until it is done.", "Update your Floor")
DEVELOPER_FILE = ("Developer file", "The editor needs the small .live.json file that was made together with your firmware.",
                  "You get it where you got the firmware: the firmware builder calls it \"Developer file (.live.json)\". Without it no pictures "
                  "can be sent. One in your Downloads folder is found by itself; new firmware comes with a new one.", "Choose the file")
WRONG_FILE = ("Developer file", "The developer file in use, {name}, does not seem to belong to the firmware on your Floor.",
              "Choose the .live.json file that was made together with the firmware that is on your Floor now. The firmware builder calls it "
              "\"Developer file (.live.json)\".", "Choose the file")
NO_DEVELOPER_FILE = "That is not a developer file. Choose the .live.json file that came with your firmware."
# what a developer file holds: at least one of these, the addresses in the firmware the Floor tools use
ADDRESSES = ("settings", "fs_tab", "ir_cls", "mirror", "fm_ptr", "meter", "dm_imgs", "dm_cfg")


class _Work:
    """What floor_send takes for its send window while a job of ours runs."""

    def poll(self) -> None:
        return None


class ArtPacks:
    """say(words) and post(state) go to the pages, from any thread. followed(): the pages show other pictures or names now.
    choose(kind): the app opens that dialog. question(title, text, detail, button, then): the app asks, then() after a yes.
    care: a send is not cut off. need: ToolDesk's, for the Floor tools."""

    def __init__(self, looks: FloorLooks, post: Callable[[dict], None], say: Callable[[str], None],
                 followed: Callable[[], None] = lambda: None, choose: Callable[[str], None] = lambda kind: None,
                 care: Optional[Work] = None, question: Callable[..., None] = lambda *asked: None,
                 need: Callable[..., bool] = lambda *asked: True):
        self._looks, self._post, self._say, self._followed, self._choose = looks, post, say, followed, choose
        self._care, self._question, self._need = care or Work(), question, need
        self._said = {"text": "", "busy": False}
        self._of_download = ""                          # how the last download ended
        self._made: Any = None
        self._work: Optional[str] = None
        self._next: Optional[tuple] = None              # (kind, agreed): a yes that waits for the reading to end
        self._wanted: Optional[tuple] = None            # (kind, agreed): what waits for the developer file
        looks.ask = self._ask_replace
        self._stopping = False
        self._linking: Optional[threading.Timer] = None
        self._lock, self._showing = threading.Lock(), threading.Lock()

    def ask(self, do: str, choice: Optional[str]) -> None:
        """One of focus_view.checked_floor_ask's."""
        actions, choices = self._actions(), self._looks.choices
        if do in ("send", "apply", "check"):
            self._start(do)
        elif do == "stop":
            self._stop()
        elif do == "show":
            self._say(self._said["text"] or "Nothing is being sent.")
        elif do == "use" and actions.use(choice):
            choices.put({key: choices.settings[key] for key in ("showGearAs", "realNames")})
            choices.names_here = choices.settings["realNames"]      # (at once, as the pictures)
            self._followed()
        elif do == "artGet":
            actions.art_get(choice)
        elif do == "artStop":
            actions.art_stop()
        elif do == "restarted":
            actions.restarted()
        self.show()

    def arrived(self) -> None:
        """A Floor has come: it is asked what it holds. Nothing is said of it but on the page."""
        if module("floor_send").can_read(self._looks.choices.settings):
            self._start("check", quiet=True)
        else:
            self._looks.waiting()

    def captures_changed(self) -> None:
        """The Floor holds other captures now. Pictures it has already are linked to them a moment later, unasked; does not wait.
        What a look would replace unasked, or needs a send, stays for the page to offer."""
        with self._lock:
            if self._linking:
                self._linking.cancel()
            self._linking = threading.Timer(LINK_REST, self._link)
            self._linking.daemon = True
            self._linking.start()

    def _link(self) -> None:
        if self._care.closing:
            return
        if self._work is not None or self._care.busy:       # (a send of captures, most often: once it is over)
            self.captures_changed()
            return
        try:
            send, settings = module("floor_send"), self._looks.choices.settings
            if module("link_proxy").wanted(settings) or not self._looks.record.is_file() or not send.readiness(settings)[0]:
                return                                      # (the live look brings them itself)
            rows = self._actions().state(True).get("rows") or ()
            mine = next((row["mine"] for row in rows if row.get("mine")), {})
            if mine.get("links") and not mine.get("needs_send"):
                self._start("apply", quiet=True)
        except Exception:
            log.exception("the pictures of new captures")

    def show(self, fresh: bool = True) -> None:
        choices, send = self._looks.choices, module("floor_send")
        with self._showing:                             # (what was made first is sent first)
            if names := choices.floor_names():          # (its setting works at once: newer than what was read)
                send.note_names(names, self._looks.library.folder)
            # (bridge: the tools always share our link. toolsGet: `check` gets the Floor tools where there are none)
            state = {**said_at(self._actions().state(fresh), *THEIRS), "bridge": True, "namesSwitch": choices.names_switch(), "toolsGet": True}
            if self._work is not None:
                state["within"] = {"text": self._said["text"], "stop": self._work == "send" and not self._stopping}
            self._post({**module("focus_view").floor_view(state), "said": dict(self._said)})
            other = choices.follow(state.get("follow"))
        if other:
            self._followed()

    def _actions(self) -> Any:
        if self._made is None:
            looks = self._looks
            self._made = module("floor_send").FloorActions(looks.library, looks.memory, say=self._of_art, post=self._art,
                                                           settings=looks.choices.settings)
            self._made.live = looks.live
        return self._made

    def _status(self, words: str, busy: bool = False) -> None:
        self._said = {"text": str(words or ""), "busy": bool(busy)}

    def _of_art(self, words: str, busy: bool = False) -> None:
        """A download's words: they do not take the place of a job's. How it ended is there again after a reading nobody asked for."""
        words = said(str(words or ""))
        with self._lock:
            self._of_download = "" if busy else words
            if self._work is None:
                self._status(words, busy)

    def _art(self, art: dict) -> None:
        self._made.art_event(art)
        variant = self._made.art.get("variant")
        if art.get("count") and variant in module("floor_send").ART_FILES:
            self._keep_pack(variant)
        self.show(fresh=not art.get("running"))

    def _keep_pack(self, variant: str) -> None:
        """Our choices name the folder of the download; Show gear as stays what it is."""
        catalog, choices = module("nam_catalog"), self._looks.choices
        choices.put({catalog.GEAR_CHOICE_KEY: catalog.gear_choice(choices.settings),
                     catalog.REAL_GEAR_ART_KEY: {"folder": str(module("floor_send").ART_DIR), "variant": variant}})

    # -- the tools' jobs
    def _start(self, kind: str, quiet: bool = False, agreed: frozenset = frozenset()) -> None:
        """agreed: what the user said yes to for this start. It goes with it, or is gone."""
        if not quiet and not self._need((FLOOR,), NEEDS[kind], lambda: self._start(kind, agreed=agreed)):
            return
        if why := self._missing(kind):
            self._say(why)
            return
        if kind != "check" and self._wanted:
            self._wanted = kind, agreed
            self._question(*DEVELOPER_FILE, lambda: self._need_file(kind, agreed))
            return
        with self._lock:
            if self._work is not None:
                if agreed and self._work == "check":    # (a reading is soon done: the yes starts its job then)
                    self._next = kind, agreed
                elif not quiet:
                    self._say(self._said["text"])
                return
            self._work, self._stopping = kind, False
            if not quiet:
                self._of_download = ""
            self._status(WORDS["check"], True)
        threading.Thread(target=self._run, args=(kind, quiet, agreed), name="floor-" + kind, daemon=True).start()

    def _need_file(self, kind: str, agreed: frozenset) -> None:
        self._wanted = kind, agreed
        self._choose("liveJson")

    def _ask_replace(self, found: frozenset) -> None:
        """The live look found looks it does not replace unasked."""
        self._question(*self._looks.question(found), lambda: self._go("apply", found))

    def _missing(self, kind: str) -> Optional[str]:
        """Why this cannot be done. What only waits for the developer file is in _wanted then."""
        send, settings = module("floor_send"), self._looks.choices.settings
        if kind == "check":
            return None if send.can_read(settings) else "The Floor tools are not on this PC: File > Preferences gets them."
        self._wanted = None
        ready, missing = send.readiness(settings)
        if not ready and missing != [send.LIVE_MISSING]:
            return said("Missing: " + "; ".join(missing) + ".")
        if kind == "apply" and not self._looks.record.is_file():
            return "Nothing has been sent to the Floor from here yet: Update your Floor first."
        if kind == "send" and send.capture_art(settings) is None and self._actions().state().get("captures_ready") is not True:
            return send.NO_CAPTURE_ART
        self._wanted = None if ready else (kind, frozenset())
        return None

    def developer_file(self, path: Path) -> None:
        """The firmware's .live.json, chosen by the player: what waited for it goes on."""
        if not is_developer_file(path):
            self._say(NO_DEVELOPER_FILE)
            return
        self._looks.choices.put({"floorLiveJson": str(path)})
        if wanted := self._wanted:
            self._wanted = None
            self._start(wanted[0], agreed=wanted[1])
        self.show()

    def _stop(self) -> None:
        if self._work == "send" and not self._stopping:
            self._stopping = True
            self._looks.cancel()
            self._status(STOPPING, True)

    def _run(self, kind: str, quiet: bool, agreed: frozenset) -> None:
        send, work = module("floor_send"), _Work()
        words, question = "", None
        try:
            send.SHARED_WINDOW, send.SHARED_KIND, send.SHARED_STATE = work, "check", None
            self.show()
            if kind == "check":
                words = _said(self._looks.read(ARRIVED_TIME if quiet else READ_TIME))
                return
            why, found = self._looks.refusal(kind, agreed)
            if why:
                words = why
                return
            if found and quiet:
                words = "the user has to be asked first"
                return
            if found:
                question = (*self._looks.question(found), lambda: self._go(kind, agreed | found))
                return
            send.SHARED_KIND = kind                     # (from here on a stop reaches the write)
            if self._stopping:
                words = _said({"event": "cancelled"})
                return
            self._status(WORDS[kind], True)
            self.show()
            with self._care.doing(*CLOSING[kind], self._stop if kind == "send" else None):
                last = self._looks.write(kind, lambda event: self._progress(kind, event), agreed)
            if kind == "apply" and "not the ones last sent from here" in str(last.get("message")):
                question = (*OTHER_PICTURES, lambda: self._go("send", agreed | {("pictures",)}))
                return
            if last.get("event") == "error" and last.get("why") == "no-developer-file" and (used := send.live_json(self._looks.choices.settings)):
                title, text, detail, button = WRONG_FILE
                question = (title, text.format(name=used.name), detail, button, lambda: self._need_file(kind, agreed))
                return
            words = _said(last)
        except (send.SendError, OSError, ValueError) as error:
            words = said(f"Floor: {in_words(error)}.")
        except JobBusy as error:
            words = str(error)
        except Exception:
            log.exception("a job of the Floor tools")
            words = "Something went wrong. The editor's log says more."
        finally:
            if send.SHARED_WINDOW is work:
                send.SHARED_WINDOW = None
            if quiet and words:
                log.info("%s, unasked: %s", kind, words)
                words = ""
            with self._lock:
                self._work = None
                waiting, self._next = self._next, None
                self._status(words or self._of_download)
            if words:
                self._say(words)
            self.show()
            if question and not quiet:
                self._question(*question)
            if waiting:
                self._start(waiting[0], agreed=waiting[1])

    def _go(self, kind: str, agreed: frozenset) -> None:
        """The user said yes."""
        self._start(kind, agreed=agreed)

    def _progress(self, kind: str, event: dict) -> None:
        done, total = event.get("done") or 0, event.get("total") or 0
        if event.get("event") != "progress" or not total or self._stopping:
            return
        eta = event.get("eta")
        words = f"{WORDS[kind]} {int(100 * done / total)} %" + (f", about {max(1, round(eta / 60))} min left" if eta else "")
        if words != self._said["text"]:
            self._status(words, True)
            self.show(fresh=False)


def is_developer_file(path: Path) -> bool:
    try:
        found = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return False
    return isinstance(found, dict) and any(key in found for key in ADDRESSES)


def _said(last: dict) -> str:
    kind = last.get("event")
    if kind == "status":
        return ""
    if kind == "done":
        return "Everything is on your Floor. Turn it off and on once to see the new pictures."
    if kind == "look":
        if last.get("missing") is not None:
            return "The look is on your Floor, but some captures keep their old pictures. Update your Floor puts every picture there."
        return "The look is on your Floor." + (" Restart it to see the look." if "restart" in (last.get("ram"), last.get("icons_ram")) else "")
    if kind == "cancelled":
        return "The send stopped. Update your Floor goes on where it stopped."
    log.warning("the Floor tool: %s", {name: last.get(name) for name in ("event", "message", "why", "code") if name in last})
    return f"Not finished: {said(str(last.get('message') or last.get('why') or 'no answer'))}"
