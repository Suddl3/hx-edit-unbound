"""The editor's own copy of the files it needs of HX Edit, in its data folder: laid out as HX Edit's folder is, with a record of the
version and of each file's SHA-256. It is used only when all of it is as recorded."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Optional

from . import catalog, folders

log = logging.getLogger(__name__)

FILES = (*catalog.FILES, "HX_ModelCatalog.json")        # (the last, and icons_category: the Floor tools read them for the pictures they send)
PICTURES = ("icons_models", "icons_category")
_NEEDED = re.compile(rf"(?:{'|'.join(map(re.escape, FILES))}|(?:{'|'.join(PICTURES)})/(?!\.)[^/\\:<>|?*\x00-\x1f]+\.png|[^/\\:<>|?*\x00-\x1f]*Pilot's Guide[^/\\:<>|?*\x00-\x1f]*\.pdf)")
RECORD = "record.json"

Version = tuple[int, ...]


class NotEnough(ValueError):
    """Not all that is needed is there."""


def needed(name: str) -> bool:
    """name: of a file of HX Edit's folder, from there, with forward slashes. The guide is wanted and may be missing."""
    return name.startswith("res/") and _NEEDED.fullmatch(name[4:]) is not None


def check(names: Iterable[str]) -> None:
    """NotEnough where one of these names that has to be there is not."""
    names = set(names)
    missing = [name for name in FILES if f"res/{name}" not in names]
    missing += [folder for folder in PICTURES if not any(name.startswith(f"res/{folder}/") for name in names)]
    if missing:
        raise NotEnough("not there: " + ", ".join(missing))


def _listed(hx_edit: Path) -> dict[str, tuple[int, int]]:
    """{name: (size, time)} of the needed files of an HX Edit folder."""
    found = {}
    for folder in ("res", *(f"res/{name}" for name in PICTURES)):
        for file in sorted((hx_edit / folder).iterdir()) if (hx_edit / folder).is_dir() else ():
            if needed(name := f"{folder}/{file.name}") and file.is_file():
                found[name] = (file.stat().st_size, file.stat().st_mtime_ns)
    return found


class SavedHxEdit:
    def __init__(self, data: Path):
        self.folder = Path(data) / "HX Edit files"

    def version(self) -> Optional[Version]:
        """Its version, or None: there is none, it is damaged, or this program does not know that version."""
        try:
            record = json.loads((self.folder / RECORD).read_text(encoding="utf-8"))
            files, version = record["files"], record["version"]
            known = next((each for each in folders.known_versions().values() if _words(each) == version), None)
            check(files)
            if known and all(needed(name) and _hash((self.folder / name).read_bytes()) == kept for name, kept in files.items()):
                return known
            log.warning("the copy of HX Edit's files is damaged or of version %s", version)
        except FileNotFoundError as error:
            if self.folder.exists():
                log.warning("the copy of HX Edit's files is not whole: %s", error)
        except (OSError, ValueError, LookupError, TypeError, AttributeError) as error:
            log.warning("the copy of HX Edit's files cannot be used: %s", error)
        return None

    def keep(self, files: Iterable[tuple[str, bytes]], version: Version, still: Callable[[], bool] = lambda: True) -> None:
        """These files in place of the copy there is, once all of them are written. still: asked before that, whether they are
        what they were at the start. NotEnough or an OSError leaves the old copy."""
        new, old = (self.folder.with_name(f"{self.folder.name}.{word}") for word in ("new", "old"))
        for left in (new, old):
            shutil.rmtree(left, ignore_errors=True)
        try:
            hashes = {}
            for name, data in files:
                if not needed(name):
                    raise ValueError(f"not a file of the copy: {name}")
                (new / name).parent.mkdir(parents=True, exist_ok=True)
                (new / name).write_bytes(data)
                hashes[name] = _hash(data)
            check(hashes)
            if not still():
                raise NotEnough("the files changed while they were copied")
            (new / RECORD).write_text(json.dumps({"version": _words(version), "files": dict(sorted(hashes.items()))}, indent=1), encoding="utf-8")
            if self.folder.exists():
                _rename(self.folder, old)
            try:
                _rename(new, self.folder)
            except OSError:
                if old.exists():
                    _rename(old, self.folder)
                raise
        finally:
            for left in (new, old):
                shutil.rmtree(left, ignore_errors=True)

    def keep_folder(self, hx_edit: Path, version: Version, wait: Callable[[], object] = lambda: None) -> None:
        """The needed files of an installed HX Edit, which is only read. wait: a while in which nothing there may change (an
        installer may be at work)."""
        before = _listed(hx_edit)
        wait()

        def read() -> Iterator[tuple[str, bytes]]:
            for name in before:
                yield name, (hx_edit / name).read_bytes()
        self.keep(read(), version, lambda: _listed(hx_edit) == before)


def _rename(folder: Path, to: Path) -> None:
    """(Windows refuses it while a virus scanner still looks at a file just written)"""
    for pause in (0.1, 0.3, 1.0, 2.0):
        try:
            folder.rename(to)
            return
        except PermissionError:
            time.sleep(pause)
    folder.rename(to)


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _words(version: Version) -> str:
    return ".".join(map(str, version))
