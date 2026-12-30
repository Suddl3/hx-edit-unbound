"""The metronome tile: the loaded preset's own beats and accent, by the editor's own rules (src/floor_metronome.py). They
stand in the edit buffer and are kept with the preset by a Save."""
from __future__ import annotations

from typing import Any, Optional

from .area import Area
from .editor import module
from .floorfacts import FloorFacts
from .view import SessionView


class MetronomeArea(Area):
    def __init__(self, facts: FloorFacts):
        super().__init__()
        self._facts = facts
        self._metronome: Any = None                     # floor_metronome.Metronome; None: this Floor keeps none in its presets
        self._page = "workbench"                        # the one shown
        self._unsaved = False
        self.own = {"metronome": self._change, "metronomeView": self._look}
        facts.learned.append(self._learned)
        facts.changed.append(self._show)

    def attached(self) -> None:
        self.session.hooks.loaded.append(self._stored)
        self.session.hooks.unsaved.append(lambda: self._unsaved)
        self.session.hooks.saved.append(lambda before, after: self._stored())

    def first(self, page: str) -> list[dict]:
        return [self._message(self._metronome.view() if self._metronome else None)]

    def state(self, view: SessionView) -> dict:
        unsaved = self._unsaved and view.preset is not None
        return {"metronomeUnsaved": True, "changed": True, "unsaved": True} if unsaved else {}

    def seen(self, view: SessionView) -> None:
        if self._metronome is None or not view.connected or view.place is None:
            return
        undo = view.undo
        self._metronome.note({"type": "focusState", "state": {
            "preset": {"setlist": view.place.setlist, "number": view.place.number},
            "undoAt": undo.at, "undo": undo.can_undo, "loads": undo.loads + view.written}})

    # -- from the Floor
    def _learned(self) -> None:
        if self._metronome is not None:
            self._metronome.closed = True
        facts, rules, made = self._facts, module("floor_metronome"), None
        if facts.changes is not None and rules.supported(facts.reading):
            made = rules.Metronome(facts.changes, on_mark=self._marked, on_show=lambda view: made is self._metronome and self._post(view))
        self._metronome = made
        self._post(None)
        if made is not None:
            made.pane(self._page)
            made.start()

    def _marked(self, key: str) -> None:
        """A change reached the Floor. It is in the edit buffer, so what is known here of the buffer is old: a whole buffer
        written from it would take the change back."""
        def on_worker() -> None:
            place = self.session.view.place
            if place is not None and key == f"{place.setlist}:{place.number}":
                self._unsaved = True
                self.session.read_again()
        if self.session.view.connected:
            self.session.ask(on_worker)
            self.refresh()

    def _stored(self) -> None:
        if self._unsaved:
            self._unsaved = False
            self.refresh()

    # -- the pages
    def _change(self, page: str, value: Any) -> None:
        if self._metronome is not None:
            self._shown_on(page)
            self._metronome.ask(value)

    def _look(self, page: str, value: Any) -> None:
        if self._metronome is not None:
            self._shown_on(page)
            self._metronome.look(value)

    def _shown_on(self, page: str) -> None:
        """Only the page that is shown asks."""
        self._page = page
        self._metronome.pane(page)

    def _show(self) -> None:
        if self._metronome is not None:
            self._metronome.show()

    def _post(self, view: Optional[dict]) -> None:
        self.post(self._message(view), "")

    @staticmethod
    def _message(view: Optional[dict]) -> dict:
        return {"type": "metronome", "metronome": view}
