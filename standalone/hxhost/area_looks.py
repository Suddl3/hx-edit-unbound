"""Change look: the backgrounds and pictures of blocks, by the editor's own rules (src/focus_view.py), kept in our choices.

A preset's own look is a draft until the preset is saved, there or at the unit; another preset loaded drops it. Each change
of it is a step of the preset's undo history. The defaults are kept at once and are no step."""
from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Optional

from .area import Area
from .choices import Choices
from .editor import module
from .journal import OwnStep
from .notices import Notice, PresetNamed
from .view import Place, SessionView

log = logging.getLogger(__name__)


def _key(place: Place) -> str:
    return f"{place.setlist}:{place.number}"


class LooksArea(Area):
    """changed: called after each look that is another one now, for the live look on the Floor. It must not wait."""

    def __init__(self, choices: Choices, changed: Callable[[], None] = lambda: None):
        super().__init__()
        self._choices, self._changed = choices, changed
        self._rules = module("focus_view")
        self.asks = {"look": self._change}
        if self._draft() is not None:                   # (left by a program that ended with it unsaved)
            choices.save({self._rules.DRAFT_KEY: None})

    def attached(self) -> None:
        self.session.hooks.loaded.append(lambda: self._draft() is not None and self._keep({self._rules.DRAFT_KEY: None}))
        self.session.hooks.saved.append(self._saved)
        self.session.hooks.unsaved.append(lambda: self._draft() is not None)
        self.session.hooks.notice.append(self._named)
        self.session.hooks.moved.append(self._moved)

    def state(self, view: SessionView) -> dict:
        draft = self._draft()
        if not draft or view.place is None or draft[0] != _key(view.place):
            return {}
        return {"changed": True, "unsaved": True, "lookUnsaved": "too" if view.unsaved else "only"}

    def close(self) -> None:
        """A draft ends with the program: the live look, which ends after this, puts the saved look back on the Floor's screen."""
        if self._draft() is not None:
            self._keep({self._rules.DRAFT_KEY: None})

    # -- from the page
    def _change(self, value: Any) -> None:
        place = self.session.view.place
        if place is None:
            return
        key, before = _key(place), self._shown(_key(place))
        changed = self.rules.changed_look(value, self._choices.settings)
        if not changed:
            return
        self._keep(changed)
        after = self._shown(key)
        if value.get("scope") != "default" and after != before:
            self.session.add_step(OwnStep(lambda: self._put(before), lambda: self._put(after)))

    # -- the draft
    def _draft(self) -> Optional[tuple]:
        return self._rules.look_draft(self._choices.settings)

    def _shown(self, key: str) -> Optional[dict]:
        return self._rules.shown_looks(self._choices.settings).get(key)

    def _put(self, look: Optional[dict]) -> None:
        """This look is the loaded preset's again (None: none of its own): a draft, unless it is the saved one. A save may have
        put the preset at another place or under another name since."""
        place = self.session.view.place
        key = _key(place)
        saved = self._rules.preset_looks(self._choices.settings).get(key)
        if look is not None:
            number = {"floor": saved["floor"]} if saved and "floor" in saved else {}
            look = {**{k: v for k, v in look.items() if k != "floor"}, "name": place.name.strip()[:32], **number}
        self._keep({self._rules.DRAFT_KEY: None if look == saved else {"key": key, "look": look}})

    def _saved(self, before: Place, after: Place) -> None:
        kept, _ = self._rules.draft_round(self._choices.settings, {
            "kind": "save", "key": _key(after), "from": _key(before), "name": after.name}, _key(before))
        if kept:
            self._keep(kept)

    def _named(self, notice: Notice) -> None:
        """The loaded preset has another name: its look is known by that name too."""
        place = self.session.view.place
        if not isinstance(notice, PresetNamed) or place is None or (notice.setlist, notice.preset) != (place.setlist, place.number):
            return
        looks = self._rules.preset_looks(self._choices.settings)
        look = looks.get(_key(place))
        if look and look["name"].strip() == place.name.strip() != notice.name.strip():
            self._keep({self._rules.LOOKS_KEY: {**looks, _key(place): {**look, "name": notice.name.strip()[:32]}}})

    def _moved(self, moves: list) -> None:
        """Each look goes with its preset. The number the Floor has for it there comes with the next reading of its list."""
        to = {_key(before): (before.name.strip()[:32], after) for before, after in moves}
        stay, gone = {}, {}
        for key, look in self._rules.preset_looks(self._choices.settings).items():
            name, after = to.get(key, (None, None))
            if name != look["name"].strip():            # (one kept there for a preset that has gone stays)
                stay[key] = look
            else:
                gone[_key(after)] = {**{k: v for k, v in look.items() if k != "floor"}, "name": after.name.strip()[:32]}
        if gone:
            self._keep({self._rules.LOOKS_KEY: {**stay, **gone}})

    def _keep(self, changed: dict) -> None:
        self._choices.save(changed)
        self.post({"type": "look", "look": self._rules.look_view(self._choices.settings)}, "")
        self.refresh()
        self._changed()
