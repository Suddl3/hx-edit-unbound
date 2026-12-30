"""Save and the loaded preset's name: the two requests that write the Floor's storage, only at the place that is loaded. A name that
is typed waits here for the next Save; another preset loaded, or this one anew, drops it as any other unsaved change, and so does another
name given to it in the storage."""
from __future__ import annotations

from typing import Any, Optional

from .area import Area
from .view import Place, SessionView
from .work import Work

SAVING = "The preset is being saved."


class SaveArea(Area):
    def __init__(self, work: Optional[Work] = None) -> None:
        super().__init__()
        self._work = work or Work()
        self._seen: Optional[tuple] = None              # the preset the pages were last shown
        self._named: Optional[tuple] = None             # (what _seen was, the name that waits, the stored one it is to replace)
        self.own = {"save": self._save}
        self.asks = {"rename:preset": self._rename, "presetName": self._name}

    def attached(self) -> None:
        self.session.hooks.unsaved.append(lambda: self._waiting(self._now(self.session.view)) is not None)
        self.session.hooks.saved.append(self._stored)

    @staticmethod
    def _now(view: SessionView) -> Optional[tuple]:
        return SaveArea._was(view) if view.connected and view.preset is not None else None

    @staticmethod
    def _was(view: SessionView) -> Optional[tuple]:
        """The same, also while the Floor is not there."""
        return (view.place.setlist, view.place.number, view.undo.loads) if view.place is not None else None

    def _waiting(self, seen: Optional[tuple]) -> Optional[str]:
        named = self._named
        return named[1] if named and named[0] == seen else None

    def state(self, view: SessionView) -> dict:
        self._seen = self._now(view)
        if not self._seen:                              # (the Floor is away: the name is here still, and lost at a close)
            return {"pendingName": self._waiting(self._was(view))}
        r, name = view.rename, self._waiting(self._seen)
        return {"presetRenameReady": True, "pendingName": name, **({"changed": True, "unsaved": True} if name else {}),
                "presetRename": {"setlist": r.setlist, "number": r.number, "name": r.name, "state": r.state} if r else None}

    def forget(self) -> None:
        """The loaded preset was stored under a name of the player's: none waits."""
        if self._named:
            self._named = None
            self.refresh()

    def _stored(self, before: Place, after: Place) -> None:
        """Stored under another name at the unit, or by a Save the Floor did not answer: that one is newer than what waits."""
        if self._named and self._named[0][:2] == (after.setlist, after.number) and after.name.rstrip() != self._named[2]:
            self.forget()

    def _save(self, page: str, value: Any) -> None:
        """Bound at once to the preset on the page: the request may wait while the Floor loads another. {loads}: the load the page
        shows, which may be an older one."""
        seen = self._seen
        if seen and isinstance(value, dict) and "loads" in value:
            seen = (*seen[:2], value["loads"])

        def save() -> None:
            named, name = self._named, self._waiting(seen)
            if self.session.save(seen, *([Place(seen[0], seen[1], name)] if name else [])) and self._named is named:
                self._named = None
                self.refresh()
        self._work.ask(self.session, save, SAVING)

    def _name(self, value: Any) -> None:
        """{setlist, number, name}: the loaded preset's name from the next Save on; the stored one again, or none: it keeps its name."""
        asked, seen = self.rules.checked_rename(value), self._now(self.session.view)
        if seen and isinstance(value, dict) and (value.get("setlist"), value.get("number")) == seen[:2]:
            stored = self.session.view.place.name.rstrip()
            self._named = (seen, asked["name"], stored) if asked and asked["name"] != stored else None
            self.refresh()

    def _rename(self, value: Any) -> None:
        asked = self.rules.checked_rename(value)
        if asked:
            self.session.rename(asked["setlist"], asked["number"], asked["name"])
