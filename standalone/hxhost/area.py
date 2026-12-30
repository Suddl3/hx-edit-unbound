"""One part of what the pages can ask for, beyond the preset's view and knobs: Save, assignments, the library ... Each in its own file."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .session import Session
from .view import SessionView


class Area:
    """asks: {name: do(value)}, done in order on the session's worker, with rules (the editor's own checks) up to date. "name:what"
    is a request with that value["what"] only; "answer:name" the player's answer to a question (CONTRACT.md 2, ask) whose id
    starts with "name:"; its yes is button 0.
    own: {name: do(page, value)}, done at once on the app's thread: must not wait. "answer:name" here: an answer that needs no Floor.
    through: {name of asks: put(job)} for one that goes to the session in another way than session.ask.
    chooses: {kind: do(value)} for the app's "chosen" (what the user picked in a dialog), as own: value is {kind, id, paths}."""

    def __init__(self) -> None:
        self.asks: dict[str, Callable[[Any], None]] = {}
        self.own: dict[str, Callable[[str, Any], None]] = {}
        self.through: dict[str, Callable[[Callable[[], None]], None]] = {}
        self.chooses: dict[str, Callable[[dict], None]] = {}
        self.session: Session
        self.rules: Any
        self.shown: Any
        self.post: Callable[[dict, str], None]          # (message, page or "" for both): to a page that is ready
        self.say: Callable[[str], None]                 # a notice
        self.send: Callable[[dict], None]               # a line for the app itself (CONTRACT.md 2)
        self.refresh: Callable[[], None]                # state() has changed though the view has not; from any thread

    def attached(self) -> None:
        """session is there and does not run yet: the place to add to its hooks."""

    def first(self, page: str) -> list[dict]:
        """Messages for a page that has loaded, after the pack's own. Only returns them: post() and say() would wait for ever."""
        return []

    def seen(self, view: SessionView) -> None:
        """Each new view, on the worker, before the state is made of it. Quick; it may post."""

    def state(self, view: SessionView) -> dict:
        """Fields it puts into the pages' state. Called for each new view: quick, no asking the Floor, no posting."""
        return {}

    def close(self) -> None:
        """The program ends: called while the link is still there. Under two seconds."""
