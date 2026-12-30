"""The tempo, and where it is kept: with each snapshot, with the preset, or one for every preset (the Floor's Tempo Select).

The preset's tempo is a change of the edit buffer and a step of undo. Tempo Select is a setting of the Floor, for every
preset: it is written after the player's yes, read back, and no step of undo. While one tempo stands for every preset, that
one is shown and not changed here: which command sets it is not known.
"""
from __future__ import annotations

import logging
from typing import Any

from .area import Area
from .errors import FloorError, LinkLost
from .view import SessionView

log = logging.getLogger(__name__)

TEMPO_SELECT, GLOBAL_BPM = 14, 15                               # settings of the Floor
WORDS = ("Per Snapshot", "Per Preset", "Global")                # by the value of Tempo Select
GLOBAL = 2
MEANS = ("Each snapshot keeps a tempo of its own.", "Each preset keeps one tempo for all its snapshots.", "One tempo is used for every preset.")
NOT_HERE = "Tempo Select is Global: the Floor's one tempo is changed on the Floor."
NOT_TAKEN = "The Floor did not take this Tempo Select."


class TempoArea(Area):
    def __init__(self) -> None:
        super().__init__()
        self.asks = {"tempo": self._tempo, "tempoSelect": self._question, "answer:tempoSelect": self._answered}
        self._said: dict[int, Any] = {}                         # {setting: the Floor's value; None: it did not say}

    def attached(self) -> None:
        self.session.watch_settings(self._told)

    def seen(self, view: SessionView) -> None:
        if not view.connected:
            self._said = {}
        elif not self._said:
            self.session.ask(self._read, merge="tempo read")

    def state(self, view: SessionView) -> dict:
        found, one = self._select, self._said.get(GLOBAL_BPM)
        return {"canSetTempo": found != GLOBAL, "tempoSelect": found,
                **({"tempo": one} if found == GLOBAL and view.preset is not None and isinstance(one, float) else {})}

    @property
    def _select(self) -> Any:
        """0 to 2, or None: the Floor did not say."""
        now = self._said.get(TEMPO_SELECT)
        return now if type(now) is int and 0 <= now < len(WORDS) else None

    def _read(self) -> None:
        said = {}
        for number in (TEMPO_SELECT, GLOBAL_BPM):
            try:
                said[number] = self.session.setting(number)
            except LinkLost:
                raise
            except FloorError as error:
                log.warning("setting %d was not read: %s", number, error)
                said[number] = None
        if said != self._said:
            self._said = said
            self.refresh()

    def _told(self, number: int) -> None:
        if number in (TEMPO_SELECT, GLOBAL_BPM):
            self.session.ask(self._read, merge="tempo read")

    def _tempo(self, value: Any) -> None:
        if self._select == GLOBAL:
            self.say(NOT_HERE)
        else:
            self.session.set_tempo(value)

    def _question(self, to: Any) -> None:
        if type(to) is int and 0 <= to < len(WORDS) and self._select not in (None, to):
            self.send({"type": "ask", "id": f"tempoSelect:{to}", "title": "Tempo Select", "buttons": ["Change", "Keep"], "cancel": 1,
                       "text": f"Set the Floor's Tempo Select to {WORDS[to]}?",
                       "detail": f"{MEANS[to]} This is a setting of the Floor, for every preset. Undo does not take it back."})

    def _answered(self, value: dict) -> None:
        """WRITES STORAGE, after the yes."""
        to = str(value.get("id")).partition(":")[2]
        if value.get("button") != 0 or to not in ("0", "1", "2"):
            return
        try:
            if self.session.write_setting(TEMPO_SELECT, int(to)) != int(to):
                self.say(NOT_TAKEN)
        finally:
            self._told(TEMPO_SELECT)
