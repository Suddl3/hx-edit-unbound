"""What the session knows, as one unchanging value: the session makes it, the page state is made from it."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .blockids import BlockIds
from .preset import Preset


@dataclass(frozen=True)
class Place:
    """A preset's place; both numbers from 0."""
    setlist: int
    number: int
    name: str


@dataclass(frozen=True)
class Looking:
    """The setlist whose names a page asked for. state: reading, ok or failed."""
    setlist: int
    state: str
    names: tuple = ()


@dataclass(frozen=True)
class Rename:
    """A stored preset's new name. state: asked, ok or failed."""
    setlist: int
    number: int
    name: str
    state: str


@dataclass(frozen=True)
class Undo:
    """at counts the steps: one up for each edit and redo, one down for each undo; a load and a save leave it."""
    can_undo: bool = False
    can_redo: bool = False
    at: int = 0
    loads: int = 0
    saves: int = 0
    saved_key: Optional[str] = None
    saved_at: int = 0


@dataclass(frozen=True)
class SessionView:
    """connected False or preset None: there is nothing to show; problem says why, in words for the player."""
    connected: bool = False
    place: Optional[Place] = None
    preset: Optional[Preset] = None
    changed: bool = False                                # the Floor's word: also after an undo back to what is stored
    left_unsaved: bool = False                           # it held changes already when we came to it: no undo here takes them back
    unsaved: bool = False                                # the player's changes of it are not stored: a load would lose them
    written: int = 0                                     # whole buffers sent: the Floor counts each as a load
    selected: Optional[int] = None                       # grid position, as FloorClient counts blocks
    setlists: tuple = ()                                 # names
    names: Optional[tuple] = None                        # the loaded setlist's 128 names
    looking: Optional[Looking] = None
    irs: tuple = field(default_factory=tuple)            # client.ListEntry
    undo: Undo = field(default_factory=Undo)
    problem: str = ''
    rename: Optional[Rename] = None
    loads: tuple = ()                                    # each DSP's load in percent, as the Floor last said
    firmware: Any = None                                 # floor_firmware.FloorFirmware; None: stock, or not understood
    ids: Optional[BlockIds] = None                       # the pages' names of the blocks
