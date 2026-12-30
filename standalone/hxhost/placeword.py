"""The place of a preset in its setlist, in words: 001, or 01B, as the player has the presets numbered (preferences.py). Every text of
the host names a place by this. Names of files keep their three digits: they are in order then, whatever is chosen."""
from __future__ import annotations

import re

KEY = "presetNumbering"
_by_bank = False
# A place in the words of the shared Levels flow (src/nam_level_flow.py), which counts from 000.
_TOLD = re.compile(r"((?:[Pp]reset|Measuring|output level of|Applying to|Undoing) )(\d{3})(?!\d)")
_FOUND = re.compile(r'(\(preset )(\d{3})(?=(?: ".*")? now\))')       # (the one that is there instead, behind it)


def follow(settings: dict) -> None:
    """The choice, as the settings have it now: for the whole program."""
    global _by_bank
    _by_bank = settings.get(KEY) == "bank"


def place_word(number: int) -> str:
    """As the pages do (presetNumber in pane_controls.js)."""
    return f"{number // 4 + 1:02d}{'ABCD'[number % 4]}" if _by_bank else f"{number:03d}"


def renumbered(text: str) -> str:
    """A line of the shared Levels flow. The place it is about stands before any name; a name stays as it is."""
    def word(found: re.Match) -> str:
        return found[1] + place_word(int(found[2]))
    return _FOUND.sub(word, _TOLD.sub(word, text, count=1))
