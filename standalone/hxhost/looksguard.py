"""Whether the looks kept here may go to the Floor. Its tools write whole tables, so a look that is on its card and not known
here would be cleared: it was made by another program, or on another PC. Known are the looks kept here, and what the card
had, or was given from here, when it was last found all known."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Union

from .editor import module

FILE = "floor-looks-known.json"
NOT_READ = "The looks on your Floor could not be read, so nothing was changed there."
# what to do, by the why of floor_send.seen_from_status
WHY_NOT = {"busy": "Another program has the Floor. Close HX Edit or the other editor, then try again.",
           "not-connected": "The Floor did not answer: check that it is on and its cable is in.",
           "unsupported": "Its firmware cannot tell: install HX Unbound firmware on it."}
SLOW = "It took too long to answer: try again."
ELSE = "Turn the Floor off and on, then try again."


@dataclass(frozen=True)
class Strange:
    """Looks on the card that are not known here, as items: ("card", number, scene) and ("blocks", number, name, look)."""
    found: frozenset


def not_read(event: dict) -> str:
    """Why the looks on the Floor were not read, from the tool's last event, and what to do."""
    if event.get("timeout"):
        return f"{NOT_READ} {SLOW}"
    why = module("floor_send").seen_from_status(event)["why"]
    why = "busy" if why == "bridge-busy" else why
    return f"{NOT_READ} {WHY_NOT.get(why, ELSE)}"


class LooksGuard:
    """others: floor-look.json of HX Edit Unbound (only read), which changes with each look that program puts on the Floor."""

    def __init__(self, folder: Path, others: Optional[Path] = None):
        self._file, self._others = Path(folder) / FILE, others
        self._sure = False                              # the card was read since the Floor came, and all of it is known

    def forget(self) -> None:
        """The Floor went: another program can have it meanwhile."""
        self._sure = False

    @property
    def sure(self) -> bool:
        return self._sure

    def others(self) -> tuple:
        """What a yes to replace the other program's backgrounds is about: another item once it writes again."""
        return "others", self._digest()

    def others_wrote(self) -> bool:
        """The other program put a look on the Floor since ours was in step: the backgrounds of the kinds of blocks can be its."""
        return self._digest() != self._kept().get("others")

    def compare(self, event: dict, stored: dict, blocks: dict, agreed: frozenset = frozenset()) -> Union[None, str, Strange]:
        """event: the tool's `scenes`. stored, blocks: what would be written (floor_send.stored_scenes, stored_blocks).
        None: all of it may be written over, being known or among the agreed items; else the words why it was not read, or
        what is Strange. What was only agreed to is not kept as known."""
        if event.get("event") != "scenes":
            self._sure = False
            return not_read(event)
        kept = self._kept()
        card, table = event.get("card") or {}, (event.get("blocks") or {}).get("card") or {}
        strange = {("card", number, scene) for number, scene in card.items()
                   if scene not in (stored.get(number), *kept["card"].get(number, ()))}
        for number, row in table.items():
            ours = {_plain(name): _seen(look) for name, look in (blocks.get(number) or {}).items()}
            strange |= {("blocks", number, name, json.dumps(look, sort_keys=True)) for name, look in row.items()
                        if look not in kept["blocks"].get(number, {}).get(name, ()) and _seen(look) != ours.get(_plain(name))}
        if strange:
            self._sure = False
            return None if strange <= agreed else Strange(frozenset(strange))
        self._keep({"card": {number: [scene] for number, scene in card.items()},
                    "blocks": {number: {name: [look] for name, look in row.items()} for number, row in table.items()},
                    "others": kept["others"]})
        self._sure = True
        return None

    def writing(self, stored: dict) -> None:
        """Before each write: these are ours on the card from now on, also when the write is cut off."""
        kept = self._kept()
        before = json.dumps(kept, sort_keys=True)
        for number, scene in stored.items():
            if scene not in (seen := kept["card"].setdefault(number, [])):
                seen.append(scene)
        if json.dumps(kept, sort_keys=True) != before:
            self._keep(kept)

    def in_step(self) -> None:
        """A whole look of ours is on the Floor, or theirs was taken over: what they wrote before counts no more."""
        self._keep({**self._kept(), "others": self._digest()})

    def _digest(self) -> Optional[str]:
        try:
            return hashlib.sha256(self._others.read_bytes()).hexdigest() if self._others else None
        except OSError:
            return None

    def _kept(self) -> dict:
        try:
            found = json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            found = None
        found = found if isinstance(found, dict) else {}
        return {"card": dict(found.get("card") or {}), "blocks": dict(found.get("blocks") or {}), "others": found.get("others")}

    def _keep(self, known: dict) -> None:
        self._file.parent.mkdir(parents=True, exist_ok=True)
        part = self._file.with_suffix(".part")
        part.write_text(json.dumps(known), encoding="utf-8")
        os.replace(part, self._file)


def _plain(name: str) -> str:
    """The card names a block's mono and stereo kind, the looks kept here the block."""
    for kind in ("Mono", "Stereo"):
        if name.endswith(kind):
            return name[:-len(kind)]
    return name


def _seen(look: Any) -> tuple:
    """(background, has a picture): the card has a picture's number, the looks kept here its name."""
    return "default" if look.get("default") else look.get("scene"), look.get("picture") is not None
