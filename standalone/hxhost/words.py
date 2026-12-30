"""The words of the modules this program shares (src/) and of the Floor tools that name what a player of this program does
not have: a setup script, a name of the environment, another log, buttons of HX Edit Unbound, or a network's own error.
Such a text is said anew where it comes in, and never a whole message: the player's own names
and paths stay as they are. (Texts that name HX Edit: app/lib/words.js.)"""
from __future__ import annotations

import re
from typing import Any

from .releases import UNREACHED

LOG = "Help > Open Log Folder"
# (theirs, ours), a longer one before a part of it
PHRASES = (
    ("the Floor tools (hx-unbound-floor next to this editor: run setup.ps1 again)", "the Floor tools (File > Preferences gets them)"),
    ("newer Floor tools (the hx-unbound-floor next to this editor is older than it: run setup.ps1 again)",
     "newer Floor tools (File > Preferences gets them)"),
    ("(setup.ps1 gets them)", "(File > Preferences gets them)"),
    ("The Floor tools are not there: run setup.ps1 again", "The Floor tools are not on this PC: File > Preferences gets them"),
    ("run setup.ps1 again", "unpack the program again"),
    ("Run setup.ps1 again", "Unpack the program again"),
    (" (HX_LIVE_JSON)", ""),
    ("HX_LIVE_JSON", "the .live.json file"),
    (" from its usual shortcut. If this message stays, the details are in trace.log.",
     f". If this message stays, {LOG} shows editor.log, which has the details."),
    ("trace.log", "editor.log"),
    (". Send to Floor first", ". Press Update your Floor (or Send everything again) in Art packs first"),
    ("Send to Floor first", "press Update your Floor (or Send everything again) in Art packs first"),
    (". Send to Floor again", ". Press Send everything again (or Update your Floor) in Art packs"),
    ("Send to Floor again", "press Send everything again (or Update your Floor) in Art packs"),
    ("The Send to Floor window", "The send window"),
)
# what Python says of a download without the internet, alone or in the shared module's sentence
NETWORK = re.compile(r"(?:No connection to GitHub|The download failed) \(.*\)\.|^(?:<urlopen error .*|\[WinError 100\d\d\].*|.*read operation timed out)$")
MARKS = ("setup.ps1", "HX_LIVE_JSON", "trace.log", "Send to Floor", "No connection to GitHub", "The download failed (", "urlopen error",
         "[WinError 100", "read operation timed out")


def said(text: str) -> str:
    if not any(mark in text for mark in MARKS):
        return text
    for theirs, ours in PHRASES:
        text = text.replace(theirs, ours)
    return NETWORK.sub(UNREACHED, text)


def said_at(message: dict, *fields: str) -> dict:
    """message with these texts of it said anew, each named by its path ("art.error"; a list: every text in it). All else in it can be
    the player's own: names, folders, files."""
    for field in fields:
        name, _, rest = field.partition(".")
        found: Any = message.get(name)
        if rest:
            anew = said_at(found, rest) if isinstance(found, dict) else found
        elif isinstance(found, list):
            anew = [said(each) if isinstance(each, str) else each for each in found]
        else:
            anew = said(found) if isinstance(found, str) else found
        if anew is not found:
            message = {**message, name: anew}
    return message
