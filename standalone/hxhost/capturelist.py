"""The list of the captures on this PC (catalog.json) while it cannot be read: another program has it open (a backup, a virus scanner),
or it is damaged. The library takes an unreadable list for an empty one, so it is looked at before anything is asked of it."""
from __future__ import annotations

import json
import os
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Optional

from .errors import ListUnread, in_words

PATIENCE = 3.0                                          # s for another program to be done with it
STEP = 0.05
KEPT = "Your captures are not lost"


def unread(folder: Path) -> Optional[ListUnread]:
    """Why the list in this folder cannot be read now; None: it can, or there is none yet."""
    try:
        whole = isinstance(json.loads((Path(folder) / "catalog.json").read_text(encoding="utf-8-sig")), dict)
        cause: Optional[Exception] = None if whole else ValueError("no list")
    except FileNotFoundError:
        return None
    except (OSError, ValueError, RecursionError) as error:
        cause = error
    if cause is None:
        return None
    found = ListUnread("the list of captures cannot be read")
    found.__cause__ = cause
    return found


def held(problem: Optional[ListUnread]) -> bool:
    """Another program has it, which passes; a damaged list stays so."""
    return problem is not None and isinstance(problem.__cause__, OSError)


def wait(folder: Path, seconds: float = PATIENCE) -> None:
    """Until the list can be read. ListUnread: it is damaged, or was not free in time."""
    end = time.monotonic() + seconds
    while problem := unread(folder):
        if not held(problem) or time.monotonic() > end:
            raise problem
        time.sleep(STEP)


def wait_open(folder: Path, seconds: float = PATIENCE) -> None:
    """The same between the files of an import, without reading it all: returns in any case."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        try:
            with (Path(folder) / "catalog.json").open("rb"):
                return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(STEP)


def problem_words(problem: dict, folder: Path, after: str) -> dict:
    """workbench.library_problem's, of a list that cannot be read, without a path or a parser's text."""
    if problem.get("kind") != "unreadable" or not (why := unread(folder)):
        return problem
    return {**problem, "text": f"Your NAM library could not be read: {in_words(why)}. {KEPT}: {after}"}


def nam_files(paths: Iterable[Path], stopped: Callable[[], bool], most: int, lost: Callable[[OSError], None]) -> list[Path]:
    """The .nam files of an import, those of a folder with all below it, in order: at most `most`, and one more to tell that there are.
    lost(error): a folder that could not be read."""
    found: list[Path] = []
    for path in paths:
        for file in _below(path, stopped, lost) if path.is_dir() else (path,):
            if len(found) > most or stopped():
                return found
            found.append(file)
    return found


def _below(folder: Path, stopped: Callable[[], bool], lost: Callable[[OSError], None]) -> Iterator[Path]:
    for here, folders, names in os.walk(folder, onerror=lost):
        if stopped():
            return
        folders.sort()
        yield from (Path(here) / name for name in sorted(names) if name.lower().endswith(".nam"))
