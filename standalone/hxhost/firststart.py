"""Where HX Edit's files come from at a start (CONTRACT.md 11): the editor's own copy, else an installed HX Edit, whose files are
then copied, else the installer the player downloaded and chooses on the window's first page."""
from __future__ import annotations

import json
import logging
import queue
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any, Optional

from . import folders
from .installer import WrongFile, read_installer
from .savedhx import SavedHxEdit

log = logging.getLogger(__name__)

NOT_INSTALLED = "HX Edit is not installed on this PC."
UNREADABLE = "HX Edit's files could not be read. Repair or reinstall HX Edit; the editor goes on by itself."
NOT_OPENED = "This file could not be opened. Is it still where you chose it?"
NOT_SAVED = "HX Edit's files could not be saved on this PC. Is the disk full?"
CHOSEN = "hxInstaller"                                  # the kind of the app's dialog
LOOK_EVERY = 5.0                                        # seconds, for an HX Edit that is installed meanwhile
QUIET = 10.0                                            # seconds an installed HX Edit has to stay as it is before it is copied


class NoFiles(Exception):
    """HX Edit's files are nowhere: why, in words for the player (no paths: the log has them)."""


class HxEditSource:
    """make(folder): what the program makes of an HX Edit folder; whatever it raises means the next place."""

    def __init__(self, data: Path, installed: Path, make: Callable[[Path], Any]):
        self._saved, self._installed, self._make = SavedHxEdit(data), folders.top_of(installed), make
        self.folder: Path = self._installed             # the one in use, once open() came back
        self._version: tuple = ()

    def open(self) -> Any:
        saved, installed, why = self._saved.version(), None, NOT_INSTALLED
        try:
            installed = folders.version_of(self._installed)
        except folders.OtherVersion as error:
            why = str(error)
        except OSError as error:
            if self._installed.is_dir():
                why = UNREADABLE
                log.warning("HX Edit cannot be read: %s", error)
        places = [(self._saved.folder, saved), (self._installed, installed)]
        if saved and installed and installed > saved:
            places.reverse()
        for folder, version in places:
            if version is None:
                continue
            try:
                folders.use_hx_edit(folder)
                made = self._make(folder)
            except Exception as error:
                log.error("HX Edit's files in %s cannot be used: %r", folder, error)
                why = UNREADABLE
                continue
            self.folder, self._version = folder, version
            return made
        raise NoFiles(why)

    def keep_later(self, quiet: float = QUIET) -> Optional[threading.Thread]:
        """An installed HX Edit in use is copied in the background, once nothing changed in it for a while."""
        if self.folder == self._saved.folder:
            return None

        def copy() -> None:
            try:
                self._saved.keep_folder(self.folder, self._version, lambda: time.sleep(quiet))
                log.info("HX Edit's files are copied: it is not needed any more")
            except (OSError, ValueError) as error:
                log.warning("HX Edit's files are not copied: %s", error)
        thread = threading.Thread(target=copy, name="hx edit copy", daemon=True)
        thread.start()
        return thread

    def take(self, installer: Path) -> str:
        """The needed files out of this installer, into the copy. '', or in words why not."""
        try:
            version, files = read_installer(installer)
        except WrongFile as error:
            return str(error)
        except OSError as error:
            log.warning("the installer cannot be opened: %s", error)
            return NOT_OPENED
        try:
            self._saved.keep(files, version)
        except OSError as error:
            log.warning("HX Edit's files cannot be saved: %s", error)
            return NOT_SAVED
        return ""


def begin(source: HxEditSource, lines: Iterable[str], send: Callable[[dict], None],
          every: float = LOOK_EVERY) -> Optional[tuple[Any, Iterable[str]]]:
    """What source.open() makes, and the app's lines from there on. Where HX Edit's files are nowhere the first page is shown until
    they are. None: the window was closed before that."""
    try:
        return source.open(), lines
    except NoFiles as error:
        why = str(error)
    return _FirstPage(source, lines, send, every).run(why)


class _FirstPage:
    def __init__(self, source: HxEditSource, lines: Iterable[str], send: Callable[[dict], None], every: float):
        self._source, self._send, self._every = source, send, every
        self._coming: queue.Queue = queue.Queue()       # the app's lines, None at their end
        self._kept: list[str] = []                      # the pages that are ready: for the start that follows
        self._told: dict = {}
        threading.Thread(target=self._pump, args=(lines,), name="first page", daemon=True).start()

    def _pump(self, lines: Iterable[str]) -> None:
        try:
            for text in lines:
                self._coming.put(text)
        finally:
            self._coming.put(None)

    def run(self, why: str) -> Optional[tuple[Any, Iterable[str]]]:
        wrong = ""
        while True:
            self._tell(why, wrong)
            try:
                text = self._coming.get(timeout=self._every)
            except queue.Empty:
                text = ""
            if text is None:
                return None
            if text and not (chosen := self._read(text)):
                continue
            if text:
                self._tell(why, "", busy=True)
                wrong = self._source.take(chosen)
                if wrong:
                    continue
            try:
                made = self._source.open()
            except NoFiles as error:
                why = str(error)
                continue
            self._send({"type": "hxfiles", "needed": False})
            return made, self._rest()

    def _tell(self, why: str, wrong: str, busy: bool = False) -> None:
        now = {"type": "hxfiles", "needed": True, "why": why, "wrong": wrong, "busy": busy, "installers": folders.installer_files()}
        if now != self._told:
            self._told = now
            self._send(now)

    def _read(self, text: str) -> Optional[Path]:
        """The installer this line of the app's names."""
        try:
            line = json.loads(text)
        except ValueError:
            return None
        value = line.get("value") if isinstance(line, dict) else None
        if isinstance(line, dict) and line.get("type") == "ready":
            self._kept.append(text)
        elif isinstance(value, dict) and line.get("name") == "chosen" and value.get("kind") == CHOSEN and value.get("paths"):
            return Path(str(value["paths"][0]))
        return None

    def _rest(self) -> Iterator[str]:
        yield from self._kept
        while (text := self._coming.get()) is not None:
            yield text
