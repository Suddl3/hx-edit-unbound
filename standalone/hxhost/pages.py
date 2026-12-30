"""Between the app and the session: what the pages ask, checked by the editor's own rules, and what they are shown."""
from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Sequence
from typing import Any, Optional, Protocol

from .area import Area
from .editor import module
from .session import Session
from .view import SessionView

log = logging.getLogger(__name__)

PAGES = ("workbench", "focus", "command")
PRESETS, STEPS = 128, {"next": 1, "previous": -1}
PACKED = ("workbench", "focus")               # the pages of src/, which get the catalog and the rest first
NOT_HERE = "Not here yet."
NOT_THAT = "The preset was not loaded: another one was loaded on the Floor meanwhile."
KEPT = ("pin", "prefs", "unsavedNote", "layout", "scenePin", "drawerWidth")
LATER = frozenset(("menuBar",))
UNASKED = frozenset(("toolDock", "toolPlace", "toolFront",        # a page sends them by itself: no word about it
                     "choose", "export", "toolPop", "menuEntry"))                                     # the app answers these itself (main.js)


class Shown(Protocol):
    """What the pages are shown, and how their words for the chain are read (pagestate.py, pagepack.py, choices.py)."""

    def state(self, view: SessionView) -> dict: ...

    def target(self, view: SessionView, dsp: int, id: str) -> tuple[int, int]:
        """(grid, half) of a page's block, input, output, split or join. KeyError without one."""

    def param(self, view: SessionView, dsp: int, id: str, key: str) -> int:
        """The place of a value among the block's. KeyError without one."""

    def ends(self, view: SessionView, dsp: int, id: str, key: str) -> tuple[Any, Any]:
        """The whole range of a value, in its own unit. KeyError without one."""

    def end_meant(self, view: SessionView, dsp: int, id: str, key: str, share: Any) -> Any:
        """An end of a controller's range as a page counts it -> in the value's own unit."""

    def model(self, symbol: str) -> tuple[int, list]:
        """A model's number and the values it starts with. KeyError without one."""

    def catalog(self) -> dict:
        """The pages' catalog, as the page has it."""

    def first(self, page: str, state: Optional[dict]) -> list[dict]:
        """The lines for the app when a page is ready."""

    def follow(self, firmware: Any) -> list[dict]:
        """The Floor there now has this firmware: the messages for both pages that have become others."""

    def keep(self, name: str, value: Any) -> Optional[list[dict]]:
        """A choice of the player's (KEPT), kept on this PC: the messages that answer it. None: refused."""


def _rules(catalog: Callable[[], dict], say: Callable[[str], None] = lambda text: None) -> Any:
    """The editor's own checks of a page's requests, without the pane they belong to there. say: why one was refused."""
    workbench = module("workbench")

    class Rules(workbench.WorkbenchView):
        def __init__(self) -> None:                     # (its own starts a thread and the pane's process)
            self.state: Optional[dict] = None

        def catalog(self) -> dict:
            return catalog()

        def notice(self, text: Any) -> None:
            say(str(text))

    return Rules()


class _Going:
    """The preset asked for: one of the list or none, and steps from there (or from the loaded one). Asked for on the app's thread,
    taken on the session's."""

    def __init__(self, value: Any):
        self._lock, self._taken = threading.Lock(), False
        self._value, self._steps = None, 0
        self._add(value)

    def _add(self, value: Any) -> None:
        if isinstance(value, str) and value in STEPS:
            self._steps += STEPS[value]
        else:
            self._value, self._steps = value, 0

    def also(self, value: Any) -> bool:
        """This one too; False: too late, it has been taken."""
        with self._lock:
            if not self._taken:
                self._add(value)
            return not self._taken

    def take(self) -> tuple[Any, int]:
        with self._lock:
            self._taken = True
            return self._value, self._steps


class Pages:
    """send gets each line for the app. changed() and say() are the session's callbacks; handle() takes the app's lines."""

    def __init__(self, shown: Shown, send: Callable[[dict], None], areas: Sequence[Area] = ()):
        self._shown, self._send, self._areas = shown, send, areas
        self._rules = _rules(shown.catalog, self.say)
        self._session: Optional[Session] = None
        self._made: tuple = (None, None, "")            # the last view, its state and that as text
        self._making = threading.Lock()
        self._sending = threading.Lock()                # guards what follows, and the order of the lines
        self._ready: dict[str, str] = {}                # page: the state it has, as text
        self._problem = ""
        self._going: Optional[_Going] = None            # the preset asked for last, if that may still wait
        self._asks = {"select": self._select, "set": self._set, "snapshot": self._snapshot, "preset": self._preset,
                      "setlist": self._look, "undo": lambda _: self._session.undo(), "redo": lambda _: self._session.redo()}
        self._own: dict[str, Callable[[str, Any], None]] = {}
        self._through: dict[str, Callable[[Callable[[], None]], None]] = {}
        self._chooses: dict[str, Callable[[dict], None]] = {}
        for area in areas:
            if taken := area.chooses.keys() & self._chooses.keys():
                raise ValueError(f"chosen twice: {taken}")
            self._chooses.update(area.chooses)
            if taken := area.asks.keys() & self._asks.keys() | area.own.keys() & self._own.keys():
                raise ValueError(f"asked for twice: {taken}")
            self._asks.update(area.asks)
            self._own.update(area.own)
            self._through.update(area.through)
            area.rules, area.shown, area.post, area.say, area.refresh = self._rules, shown, self._tell, self.say, self._refresh
            area.send = self._send_now
        self._own.setdefault("chosen", self._chosen)

    def _chosen(self, page: str, value: Any) -> None:
        value = value if isinstance(value, dict) else {}
        do, answer = self._chooses.get(value.get("kind")), f"{value.get('kind')}:{str(value.get('id')).partition(':')[0]}"
        if value.get("kind") == "answer" and answer in self._own:
            self._own[answer](page, value)
        elif value.get("kind") == "answer" and answer in self._asks:
            if value.get("button") == 0 or self._session.view.connected:        # (a no needs no Floor)
                self._session.ask(lambda: self._asked(answer, value))
        elif do:
            do(value)
        else:
            self._tell({"type": "notice", "text": NOT_HERE}, page)

    def attach(self, session: Session) -> None:
        self._session = session
        for area in self._areas:
            area.session = session
            area.attached()

    # -- to the pages
    def changed(self, view: SessionView) -> None:
        if not view.connected:
            self._going = None                          # (what still waited is not done any more)
        if view.connected and self._follow(view.firmware):
            self._forget()
        for area in self._areas:
            area.seen(view)
        _, text = self._state(view)
        with self._sending:
            for page in self._ready:
                self._post_state(page, text)
            if view.problem != self._problem:
                self._problem = view.problem
                self._send({"type": "problem", "text": view.problem})
                if view.problem:
                    self._notice(view.problem)

    def _follow(self, firmware: Any) -> bool:
        with self._sending:                             # (no page is sent the old catalog after the new one)
            messages = self._shown.follow(firmware)
            for message in messages:
                if message["type"] == "folders":        # (for the app, before the catalog that names them)
                    self._send(message)
                else:
                    for page in self._ready:
                        self._post(page, message)
        return bool(messages)

    def _forget(self) -> None:
        with self._making:
            self._made = (None, None, "")

    def _refresh(self) -> None:
        def again() -> None:
            self._forget()
            self.changed(self._session.view)
        if self._session.view.connected:
            self._session.ask(again)                    # (on the worker, as every other state)

    def say(self, text: str) -> None:
        with self._sending:
            self._notice(text)

    def _notice(self, text: str) -> None:
        for page in self._ready:
            self._post(page, {"type": "notice", "text": text[:200]})

    def _tell(self, message: dict, page: str = "") -> None:
        with self._sending:
            for name in self._ready:
                if page in ("", name):
                    self._post(name, message)

    def _post(self, page: str, message: dict) -> None:
        self._send({"type": "post", "page": page, "message": message})

    def _post_state(self, page: str, text: str) -> None:
        if self._ready[page] != text:
            self._ready[page] = text
            self._post(page, {"type": "state", "state": json.loads(text)})

    def _state(self, view: SessionView) -> tuple[dict, str]:
        with self._making:
            if self._made[0] is not view:
                state = self._shown.state(view)
                for area in self._areas:
                    state.update(area.state(view))
                self._made = (view, state, json.dumps(state))
            return self._made[1:]

    # -- from the app
    def handle(self, line: dict) -> None:
        kind, page = line.get("type"), line.get("page")
        if page not in PAGES:
            log.warning("a line that is not known: %s", kind)
        elif kind == "ready":
            self._page_ready(page)
        elif kind == "action":
            self._action(page, line.get("name"), line.get("value"))
        elif kind == "error":
            log.error("the page %s ended: %s", page, line.get("text"))
            with self._sending:
                self._ready.pop(page, None)

    def _page_ready(self, page: str) -> None:
        if self._session.view.connected:
            self._session.ask(self._session.end_drag)   # (a drag of the page that was here before)
        view = self._session.view
        state, text = self._state(view)
        with self._sending:
            for line in self._shown.first(page, state) if page in PACKED else ():
                self._send(line)
            for area in self._areas:
                for message in area.first(page):
                    self._post(page, message)
            self._ready[page] = text
            if view.problem:
                self._post(page, {"type": "notice", "text": view.problem})
        now = self._session.view                        # (it may have changed while the page was not listed)
        if now is not view:
            text = self._state(now)[1]
            with self._sending:
                self._post_state(page, text)

    def _action(self, page: str, name: Any, value: Any) -> None:
        if name == "preset" and not (isinstance(value, dict) and "loads" in value):
            self._go(value)
            return
        self._going = None                              # (what is asked between two loads keeps its place)
        if name == "preset":
            self._session.ask(lambda: self._go_from(value))
            return
        part = f"{name}:{value.get('what')}" if isinstance(value, dict) else ""     # (one name, two areas: "rename:preset")
        if part in self._asks:
            self._through.get(part, self._session.ask)(lambda: self._asked(part, value))
        elif name in self._asks:
            merge = None
            if name == "set" and isinstance(value, dict) and value.get("phase") == "move":
                merge = ("set", repr((value.get("dsp"), value.get("id"), value.get("key"))))
            elif name == "select":                          # (quick picks: only the last one is the Floor's to hear)
                merge = "select"
            self._session.ask(lambda: self._asked(name, value), merge)
        elif name in self._own:
            self._own[name](page, value)
        elif name == "exit":
            self._send_now({"type": "show", "page": "workbench"})
        elif name == "menu" and value == "focus":
            self._send_now({"type": "show", "page": "focus"})
        elif name == "menu" and f"menu:{value}" in self._own:
            self._own[f"menu:{value}"](page, value)
        elif name in KEPT or name == "menu" and value == "realNames":
            for message in self._shown.keep(name if name in KEPT else value, value) or []:
                with self._sending:
                    if "workbench" in self._ready:
                        self._post("workbench", message)
        elif name in LATER or name == "menu":
            with self._sending:
                if page in self._ready:
                    self._post(page, {"type": "notice", "text": NOT_HERE})
        elif name not in UNASKED:
            log.warning("a request that no page makes: %s", str(name)[:40])

    def _send_now(self, line: dict) -> None:
        with self._sending:
            self._send(line)

    # -- on the session's worker
    def _asked(self, name: str, value: Any) -> None:
        self._rules.state = self._state(self._session.view)[0]
        if isinstance(value, dict) and "loads" in value and name != "remove:several":     # (that one says so itself)
            if value["loads"] != self._rules.state.get("loads"):
                log.info("%s was asked for before another preset was loaded: not done", name)
                return
            value = {key: found for key, found in value.items() if key != "loads"}
        try:
            self._asks[name](value)
        except KeyError as error:
            log.warning("%s names nothing there is: %s", name, error)

    def _select(self, value: Any) -> None:
        if self._rules._block(value):
            self._session.select(self._target(value)[0])

    def _set(self, value: Any) -> None:
        asked = self._rules.checked_set(value)
        if asked is None:
            self._session.end_drag()
            return
        grid, half = self._target(asked)
        if asked["key"] == "@enabled":
            self._session.set_bypass(grid, asked["value"])
        elif asked["key"] in ("@input", "@output"):         # (the request of the pages' "Change input", once: at the end of a turn)
            if asked["phase"] in ("single", "end") and "endpoint" in self._asks:
                self._asks["endpoint"]({key: asked[key] for key in ("dsp", "id", "value")})
        else:
            param = self._shown.param(self._session.view, asked["dsp"], asked["id"], asked["key"])
            self._session.set_value(grid, param, asked["value"], asked["phase"], half)

    def _target(self, of: dict) -> tuple[int, int]:
        return self._shown.target(self._session.view, of["dsp"], of["id"])

    def _snapshot(self, value: Any) -> None:
        asked = self._rules.checked_snapshot(value)
        if asked:
            self._session.snapshot(asked["index"])

    def _go(self, value: Any) -> None:
        """Another preset. Quick requests, while the Floor still loads one: only where they lead to is loaded."""
        if self._going is None or not self._going.also(value):
            self._going = going = _Going(value)
            self._session.ask(lambda: self._asked("preset", going.take()))
            if not self._session.view.connected:        # (it was refused)
                self._going = None

    def _go_from(self, value: dict) -> None:
        """{to, loads}: the answer to a question about the preset that was loaded then. Of another one the player was asked nothing."""
        view = self._session.view
        if view.place is None or value["loads"] != view.undo.loads:
            self.say(NOT_THAT)
            return
        self._session.here()
        self._asked("preset", _Going(value.get("to")).take())

    def _preset(self, going: tuple[Any, int]) -> None:
        value, steps = going
        asked = self._rules.checked_preset(value) if value is not None else None
        if steps:
            asked = asked or self._rules.checked_preset("next") and {"number": self._session.view.place.number}
            asked = asked and {**asked, "number": (asked["number"] + steps) % PRESETS}
        place = self._session.view.place
        if asked and (value is not None or steps % PRESETS):
            to = asked.get("setlist", place.setlist), asked["number"]
            if not any(asks(*to) for asks in self._session.hooks.asks_load):
                self._session.load(*to)

    def _look(self, value: Any) -> None:
        asked = self._rules.checked_look(value)
        if asked:
            self._session.look(asked["setlist"])
