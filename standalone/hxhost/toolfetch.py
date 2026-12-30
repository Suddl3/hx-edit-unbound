"""The tools of two other projects that this program runs but does not bring: fetched from their public address when the player agrees
(tooldesk.py). Each is one commit, as a zip of GitHub's. The zip's own bytes can change; what is in it may not: the files are checked against
a hash that is written here before one of them is on the disk.

<data>/tools/<name>/<the commit's first 12 digits>/ is a whole one: it is filled under another name beside it and renamed last."""
from __future__ import annotations

import errno
import hashlib
import io
import json
import logging
import os
import secrets
import shutil
import stat
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from http.client import HTTPException, IncompleteRead
from pathlib import Path, PurePosixPath
from typing import Any, Optional

from .errors import in_words
from .releases import UNREACHED, SamePlace
from .whole import patiently

log = logging.getLogger(__name__)
SERVER = "https://codeload.github.com"
AGENT = "Mozilla/5.0"                                   # (it tells nothing of this program)
LEFT_OUT = frozenset(("tests", "docs", "web", "floor-web", ".github"))      # folders of a project that nothing here needs
MARK = "FETCHED.json"                                   # written last into a folder: from where, which commit
PART, GONE = ".part-", ".gone-"                         # what is being filled, what is being deleted
WAIT, WHOLE = 15.0, 900.0                               # s for each part of the answer, and for all of it
WRONG = "What came from GitHub is not what this program knows, so nothing was kept. Try again later."
NO_ROOM = "The disk is full: {} MB are needed. Make room and try again."


class NotFetched(Exception):
    """Why, in words for the player."""


class Stopped(Exception):
    """The player said so, or the program ends."""


@dataclass(frozen=True)
class Tool:
    """words: what the player reads of it. whose: the project. digest, files, size: of what is kept (digest_of). load: about the bytes of the zip."""
    name: str
    words: str
    whose: str
    project: str
    commit: str
    digest: str
    files: int
    size: int
    load: int

    @property
    def page(self) -> str:
        return f"https://github.com/{self.project}"


FLOOR, CONVERTER = "hx-unbound-floor", "helix-lt-nam"
# (setup.ps1 names the same commits; PACK.md says how the rest is made for another one)
TOOLS = {
    FLOOR: Tool(FLOOR, "the Floor tools", "the HX Unbound project", "Suddl3/hx-unbound-floor", "83c44fd8aaee01d3dd557f4a5e81b4c13079922b",
                "fe9a9ec3c3631d256609800bb1ca558932ca61c83096efd3ae054684259a4df3", 628, 10_077_638, 5_800_000),
    CONVERTER: Tool(CONVERTER, "the NAM converter", "the helix-lt-nam project", "andreidevs/helix-lt-nam", "c94834768546393420692794fdbb27c9cc31d718",
                    "00dc45ee32ede09c164d6db2e72faa40b7b0d08ce1aec90198f13e017887a4f4", 76, 1_014_842, 950_000),
}


def megabytes(size: int) -> int:
    return max(1, round(size / 1e6))


def wanted(path: str) -> bool:
    """path: of a file, from the project's folder."""
    return not LEFT_OUT & set(PurePosixPath(path).parts)


def digest_of(files: dict[str, bytes]) -> str:
    """One hash for all: of each path and what is in the file."""
    lines = (f"{path}\0{hashlib.sha256(data).hexdigest()}\n" for path, data in sorted(files.items()))
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


class Fetched:
    """The tools in the data folder. A folder of another commit counts for nothing: this program was not made for it."""

    def __init__(self, data: Path):
        self._home = Path(data).resolve() / "tools"

    def place(self, name: str) -> Path:
        return self._home / name / TOOLS[name].commit[:12]

    def folder(self, name: str) -> Optional[Path]:
        """Where a whole one is, or None."""
        found = self.place(name)
        return found if (found / MARK).is_file() else None

    def older(self, name: str) -> bool:
        """Whether one is there that another version of this program fetched."""
        try:
            return self.folder(name) is None and any((each / MARK).is_file() for each in (self._home / name).iterdir())
        except OSError:
            return False

    def sweep(self) -> None:
        """What a fetch or a removal left behind that was cut off."""
        for name in TOOLS:
            for each in self._beside(name):
                if each.name.startswith((PART, GONE)):
                    shutil.rmtree(each, ignore_errors=True)

    def _beside(self, name: str) -> list[Path]:
        try:
            return list((self._home / name).iterdir())
        except OSError:
            return []

    def remove(self, name: str) -> None:
        """All of it that was fetched, by this version of the program or another. An OSError where a program still has it open: all is there then."""
        for each in self._beside(name):
            self._delete(each)

    @staticmethod
    def _delete(folder: Path) -> None:
        gone = folder.with_name(GONE + secrets.token_hex(4))
        patiently(lambda: os.rename(folder, gone))      # (whole, or not there: never a part of it under its name)
        shutil.rmtree(gone, ignore_errors=True)

    def fetch(self, name: str, stopped: Callable[[], bool] = lambda: False, far: Callable[[int], None] = lambda size: None) -> Path:
        """NotFetched or Stopped, and then nothing is left of it. far(bytes that have come)."""
        tool = TOOLS[name]
        files = unpacked(_download(tool, stopped, far), tool)
        try:
            return self._put(tool, files, stopped)
        except OSError as error:
            log.warning("%s was not put on the disk: %s", name, error)
            if error.errno == errno.ENOSPC or getattr(error, "winerror", None) in (39, 112):
                raise NotFetched(NO_ROOM.format(megabytes(tool.size))) from error
            raise NotFetched(f"It could not be kept on this PC: {in_words(error)}.") from error

    def _put(self, tool: Tool, files: dict[str, bytes], stopped: Callable[[], bool]) -> Path:
        place = self.place(tool.name)
        place.parent.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(place.parent).free < 2 * tool.size:
            raise NotFetched(NO_ROOM.format(megabytes(2 * tool.size)))
        part = place.with_name(PART + secrets.token_hex(4))
        try:
            for path, data in files.items():
                if stopped():
                    raise Stopped
                _write(part / path, data)
            _write(part / MARK, (json.dumps({"from": tool.page, "commit": tool.commit, "sha256": tool.digest, "leftOut": sorted(LEFT_OUT)}, indent=2)
                                 + "\n").encode("utf-8"))
            if self.folder(tool.name):                  # (put there meanwhile)
                return place
            if place.exists():                          # (without its mark it is no whole one)
                self._delete(place)
            patiently(lambda: os.rename(part, place))
        finally:
            shutil.rmtree(part, ignore_errors=True)
        for each in self._beside(tool.name):
            if each != place:
                try:
                    self._delete(each)
                except OSError as error:                # (it counts for nothing; the next fetch tries again)
                    log.info("an older %s stays: %s", tool.name, error)
        return place


def _write(file: Path, data: bytes) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())                          # (whole before the folder has its name, after a power cut too)


def _download(tool: Tool, stopped: Callable[[], bool], far: Callable[[int], None]) -> bytes:
    request = urllib.request.Request(f"{SERVER}/{tool.project}/zip/{tool.commit}", headers={"User-Agent": AGENT})
    end, parts, size, most = time.monotonic() + WHOLE, [], 0, 3 * tool.load
    try:
        with urllib.request.build_opener(SamePlace).open(request, timeout=WAIT) as answer:
            while part := answer.read1(1 << 16):
                size += len(part)
                if stopped():
                    raise Stopped
                if size > most:
                    log.warning("%s: more than %d bytes", tool.name, most)
                    raise NotFetched(WRONG)
                if time.monotonic() > end:
                    raise TimeoutError("too slow an answer")
                parts.append(part)
                far(size)
            if answer.length:                           # (read1 does not say so itself)
                raise IncompleteRead(b"", answer.length)
    except urllib.error.HTTPError as error:
        log.warning("%s: GitHub answered %s", tool.name, error.code)
        raise NotFetched("GitHub does not have it there any more. A newer version of this program may know where it is." if error.code in (404, 410)
                         else f"GitHub refused it ({error.code}). Try again later.") from error
    except (OSError, HTTPException) as error:
        log.warning("%s was not fetched: %s", tool.name, error)
        raise NotFetched("The download broke off. Try again." if size else UNREACHED) from error
    if stopped():
        raise Stopped
    return b"".join(parts)


def unpacked(data: bytes, tool: Tool) -> dict[str, bytes]:
    """{path: what is in it} of the files that are wanted. NotFetched where one thing of the zip is not as it should be."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = _checked(archive.infolist(), tool)
            files = {path: archive.read(entry) for path, entry in entries.items()}
        if (found := digest_of(files)) != tool.digest:
            raise ValueError(f"its files are {found}")
        return files
    except (zipfile.BadZipFile, zlib.error, EOFError, ValueError, NotImplementedError, RuntimeError) as error:
        log.warning("%s is not what is known of it: %s", tool.name, error)
        raise NotFetched(WRONG) from error


def _checked(entries: Iterable[zipfile.ZipInfo], tool: Tool) -> dict[str, zipfile.ZipInfo]:
    """{path without the zip's one top folder: entry} of the wanted files. A ValueError for a path that leads elsewhere, wanted or not."""
    found, tops, seen, size = {}, set(), set(), 0
    for entry in entries:
        # (orig_filename: ZipInfo has cut and turned what is in filename)
        name, parts = entry.orig_filename, entry.orig_filename.rstrip("/").split("/")
        if any(c in name for c in "\\:\0") or any(part in ("", ".", "..") or part != part.rstrip(". ") for part in parts):
            raise ValueError(f"the path {name!r}")
        kind = stat.S_IFMT(entry.external_attr >> 16)
        if kind not in (0, stat.S_IFREG, stat.S_IFDIR):
            raise ValueError(f"{name!r} is no file")
        tops.add(parts[0])
        if entry.is_dir():
            continue
        path = "/".join(parts[1:])
        if not path or path.lower() in seen:
            raise ValueError(f"{name!r} is there twice, or beside the folder")
        seen.add(path.lower())
        if wanted(path):
            found[path], size = entry, size + entry.file_size
    if len(tops) != 1 or len(found) != tool.files or size != tool.size:
        raise ValueError(f"{len(found)} files, {size} bytes, in {len(tops)} folders")
    return found


def known(name: str, project: str, commit: str, data: bytes) -> dict[str, Any]:
    """What TOOLS has to say of a commit, from its zip (PACK.md)."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        files = {path: archive.read(entry) for entry in archive.infolist() if not entry.is_dir()
                 and wanted(path := entry.filename.partition("/")[2])}
    return {"name": name, "project": project, "commit": commit, "digest": digest_of(files), "files": len(files),
            "size": sum(map(len, files.values())), "load": len(data)}
