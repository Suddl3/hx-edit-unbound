"""The player's captures, kept as files beside a small JSON catalog. For Windows, Linux and macOS."""
from __future__ import annotations

import datetime
import hashlib
import json
import logging
import os
import re
import threading
import time
import uuid
from collections.abc import Callable, Iterable
from pathlib import Path, PureWindowsPath

WINDOWS = os.name == "nt"
if WINDOWS:
    import msvcrt
else:
    import fcntl

GEAR_TYPES = frozenset({"", "amp", "amp-cab", "pedal", "preamp", "cab", "studio", "outboard", "experimental", "space",
                        "pedal-amp", "amp-pedal-cab"})
# Keys: the values of metadata.gear_type in the public .nam file specification.
NAM_GEAR = {"amp": "amp", "preamp": "amp", "amp_cab": "amp-cab", "amp_pedal_cab": "amp-cab", "pedal": "pedal",
            "pedal_amp": "pedal", "studio": "outboard"}
FORMATS = (".nam", ".wav")
FROM_FILE = "file"
NAME_LENGTH = 200
SLOT_NAME_LENGTH = 31
FILE_NAME_LENGTH = 150 if WINDOWS else 255  # in UTF-16 units on Windows, in bytes of UTF-8 elsewhere
PATH_LENGTH = 259  # the longest path that every Windows program can open
UNNAMED = "Capture"
FILE_WAIT = 1.0  # seconds to wait for a file that another program holds
LOCK_WAIT = 5.0  # seconds to wait for another thread or process that is changing the library

_IDENTITY = re.compile(r"[0-9a-f]{64}")
_NOT_IN_FILE_NAMES = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_log = logging.getLogger(__name__)
_folder_locks: dict[str, FolderLock] = {}
_folder_locks_guard = threading.Lock()


class CatalogError(ValueError):
    """The catalog could not be read or replaced, so the library was left as it was."""


def data_gear(data: bytes) -> str:
    """The library's type for the bytes of a .nam file; empty when the file does not tell or is not readable."""
    try:
        metadata = json.loads(data)["metadata"]
        return NAM_GEAR.get(metadata["gear_type"], "")
    except (ValueError, TypeError, LookupError, RecursionError):
        return ""


class FolderLock:
    """Lets one thread of one process at a time change a folder; its holder may take it again.

    Between processes it is a lock of the system on `catalog.lock`: on its first byte on Windows, on the open file elsewhere.
    The system drops it when a process ends, however that happens, so the file itself means nothing and is never deleted.
    """

    def __init__(self, folder: Path) -> None:
        self.path = folder / "catalog.lock"
        self._thread_lock = threading.RLock()
        self._depth = 0
        self._handle: int | None = None

    def acquire(self) -> None:
        deadline = time.monotonic() + LOCK_WAIT
        if not self._thread_lock.acquire(timeout=LOCK_WAIT):
            raise self._busy()
        try:
            if self._depth == 0:
                self._handle = self._lock_file(deadline)
            self._depth += 1
        except BaseException:
            self._thread_lock.release()
            raise

    def release(self) -> None:
        if self._depth == 1 and self._handle is not None:
            handle, self._handle = self._handle, None
            _unlock(handle)
        self._depth -= 1
        self._thread_lock.release()

    def __enter__(self) -> FolderLock:
        self.acquire()
        return self

    def __exit__(self, *_: object) -> None:
        self.release()

    def _lock_file(self, deadline: float) -> int:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle = _patiently(self._open_file)
        except OSError as error:
            raise CatalogError(f"{self.path} cannot be opened ({error}), so nothing was changed.") from error
        try:
            while True:
                try:
                    _lock(handle)
                except PermissionError as error:
                    if time.monotonic() >= deadline:
                        raise self._busy() from error
                    time.sleep(0.01)
                    continue
                if WINDOWS or _is_file_at(handle, self.path):
                    return handle
                # Somebody deleted the file meanwhile (Windows refuses that), and others lock the new one.
                os.close(handle)
                handle = -1
                handle = self._open_file()
        except BaseException:
            if handle >= 0:
                os.close(handle)
            raise

    def _open_file(self) -> int:
        return os.open(self.path, os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0), 0o666)

    def _busy(self) -> CatalogError:
        return CatalogError(f"Another program is still changing the library {self.path.parent}, so nothing was changed.")


class CaptureLibrary:
    """One folder of captures. Any number of these objects, threads and processes may use the same folder.

    Code built on top changes the catalog like this: take `lock`, `_read(for_write=True)`, change the result, `_write` it.
    `wav_identity` gives the identity of a .wav file's bytes; without it no .wav can be added or exported.
    """

    def __init__(self, folder: str | os.PathLike[str] | None = None, wav_identity: Callable[[bytes], str] | None = None) -> None:
        self.folder = Path(folder) if folder is not None else _default_folder()
        self.catalog = self.folder / "catalog.json"
        self._backup = self.folder / "catalog.json.bak"
        self.lock = _lock_for(self.folder)
        self._wav_identity = wav_identity
        self._subscribers: list[Callable[[], object]] = []

    def subscribe(self, callback: Callable[[], object]) -> Callable[[], None]:
        """Have `callback` called after each change made through this object; the result ends that."""
        self._subscribers.append(callback)
        return lambda: self._subscribers.remove(callback)

    def changed(self) -> None:
        """Call every subscriber. The change is already stored, so a failing subscriber is only logged."""
        for callback in tuple(self._subscribers):
            try:
                callback()
            except Exception:
                _log.exception("A subscriber of the capture library failed")

    def add(self, path: str | os.PathLike[str], name: str | None = None, gear: str | None = None,
            source: str | None = None) -> str:
        """Keep a copy of the file and return its identity."""
        path = Path(path)
        return self.add_data(_patiently(path.read_bytes), path.name, name=name, gear=gear, source=source)[0]

    def add_data(self, data: bytes, file_name: str, name: str | None = None, gear: str | None = None,
                 source: str | None = None, notify: bool = True) -> tuple[str, bool]:
        """Keep the bytes of a capture; returns its identity and whether it is new.

        With notify=False the caller calls `changed()` itself, once, after its last file.
        """
        if gear:
            _check_gear(gear)
        given = PureWindowsPath(file_name)
        suffix = ".wav" if given.suffix.lower() == ".wav" else ".nam"
        identity = self._identify(data, suffix)
        with self.lock:
            entries = self._read(for_write=True)
            if any(entry.get("original") == identity for entry in entries.values()):
                raise ValueError("This capture is already in the library, as the original of a converted capture.")
            new = identity not in entries
            if new:
                name = (name or "").strip() or given.stem.strip() or UNNAMED
                entry = {"name": name, "irName": _slot_name(name), "gear": gear or data_gear(data),
                         "added": datetime.date.today().isoformat()}
                if suffix != ".nam":
                    entry["format"] = suffix
                entries[identity] = entry
            entry = entries[identity]
            update_source = bool(source) and source != entry.get("source") and not (source == FROM_FILE and entry.get("source"))
            if update_source:
                entry["source"] = source
            created = self._keep_file(self._kept_file(identity, entry), identity, data)
            if new or update_source:
                try:
                    self._write(entries)
                except Exception:  # not an interrupt: that can come when the catalog already names the file
                    if new and created:
                        _delete(self._kept_file(identity, entry))
                    raise
        if notify and (new or update_source):
            self.changed()
        return identity, new

    def update(self, identity: str, gear: str | None = None, name: str | None = None) -> None:
        """Change the type, the shown name or both. None leaves a value alone; an empty type is a choice, an empty name is not."""
        if gear is not None:
            _check_gear(gear)
        name = (name or "").strip()[:NAME_LENGTH].rstrip()
        with self.lock:
            entries = self._read(for_write=True)
            entry = entries[identity]
            before = dict(entry)
            if name:
                entry["name"] = name
            if gear is not None:  # choosing the present type counts as well
                entry.setdefault("sourceGear", entry.get("gear", ""))
                entry["gear"] = entry["gearOverride"] = gear
            if entry == before:
                return
            self._write(entries)
        self.changed()

    def remove(self, identity: str) -> None:
        """Remove one capture; an unknown one is no error."""
        self.remove_many([identity])

    def remove_many(self, identities: Iterable[str]) -> int:
        """Remove captures with all their files; returns how many the library held.

        The files go last: a failure can then leave a spare file behind, but never an entry without its file.
        """
        with self.lock:
            entries = self._read(for_write=True)
            removed = {identity: entries.pop(identity) for identity in dict.fromkeys(identities) if identity in entries}
            if not removed:
                return 0
            self._write(entries)
            for path in self._files_of(removed, entries):
                _delete(path)
        self.changed()
        return len(removed)

    def export(self, identity: str, folder: str | os.PathLike[str], original: bool = False) -> Path:
        """Copy a capture into `folder` under its name; a different file of that name stays and the copy gets a number."""
        entry = self._read()[identity]
        name = str(entry.get("name") or entry.get("irName") or "")
        if {".", ".."} & {part.strip() for part in re.split(r"[/\\]", name)}:
            raise ValueError(f"The name {name!r} leads outside the folder.")
        kept, expected = self._kept_file(identity, entry), identity
        if original and kept.suffix != ".nam":
            expected = entry.get("original")
            if not _is_identity(expected):
                raise ValueError("This capture has no original .nam file.")
            kept = self.folder / f"{expected}.nam"
        data = _patiently(kept.read_bytes)
        if self._identify(data, kept.suffix) != expected:
            raise ValueError(f"The kept file {kept.name} is damaged: its content does not match its identity.")
        folder = Path(folder).absolute()
        folder.mkdir(parents=True, exist_ok=True)
        room = min(FILE_NAME_LENGTH, PATH_LENGTH - len(str(folder)) - 1) if WINDOWS else FILE_NAME_LENGTH
        room = max(room - len(kept.suffix) - len(" (999)"), SLOT_NAME_LENGTH)
        return _copy_beside_others(folder, _shortened(_file_stem(name), room), kept.suffix, data)

    def _read(self, for_write: bool = False) -> dict[str, dict]:
        """The entries by identity. An unusable catalog shows as empty, but raises CatalogError when meant for a change."""
        if not for_write:
            try:
                return self._load()[1]
            except CatalogError:
                return {}
        if self._backup.exists():
            # A program may put the new catalog in place in two steps; do not take the moment between for an empty library.
            deadline = time.monotonic() + FILE_WAIT
            while not self.catalog.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
        return self._load()[1]

    def _write(self, entries: dict[str, dict]) -> None:
        """Replace the catalog in one step; the old one becomes the backup. The caller holds `lock`."""
        if not _is_catalog(entries):
            raise TypeError("A catalog maps identities to entries.")
        # Plain ASCII with escapes is valid UTF-8 and can hold even broken text that a present catalog may contain.
        data = json.dumps(entries, indent=2).encode("ascii")
        old, _ = self._load()
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            prepared = _prepare(self.catalog, data)
            try:
                if old is not None:
                    _replace_file(self._backup, old)
                elif self._backup.exists():
                    self._set_backup_aside()
                _patiently(lambda: os.replace(prepared, self.catalog))
                _sync_folder(self.folder)
            finally:
                _delete(prepared)
        except OSError as error:
            raise self._catalog_error("could not be replaced", error) from error

    def _set_backup_aside(self) -> None:
        """A backup without a catalog may be all that is left of a library: copy it where no later backup replaces it."""
        data = _patiently(self._backup.read_bytes)
        aside = self.folder / f"catalog.json.{hashlib.sha256(data).hexdigest()[:12]}.bak"
        if not aside.exists():
            _replace_file(aside, data)

    def _load(self) -> tuple[bytes | None, dict[str, dict]]:
        """The catalog's bytes (None when there is no catalog) and its entries."""
        try:
            data = _patiently(self.catalog.read_bytes)
        except FileNotFoundError:
            return None, {}
        except OSError as error:
            raise self._catalog_error("could not be read", error) from error
        try:
            entries = json.loads(data.decode("utf-8-sig"))
        except (ValueError, RecursionError) as error:
            raise self._catalog_error("is damaged", error) from error
        if not _is_catalog(entries):
            raise self._catalog_error("is damaged", "it does not map identities to entries")
        return data, entries

    def _catalog_error(self, problem: str, reason: object) -> CatalogError:
        return CatalogError(f"The catalog {self.catalog} {problem} ({reason}), so nothing was changed. "
                            f"The backup from before the last change is {self._backup}.")

    def _kept_file(self, identity: str, entry: dict) -> Path:
        """Where the capture itself is. A catalog can hold anything, so nothing that is no plain identity becomes a path."""
        suffix = entry.get("format", ".nam")
        if not _is_identity(identity) or suffix not in FORMATS:
            raise ValueError(f"The catalog's entry {identity!r} does not name a file of the library.")
        return self.folder / f"{identity}{suffix}"

    def _identify(self, data: bytes, suffix: str) -> str:
        """The identity of a file's bytes; ValueError when it cannot be told."""
        if suffix == ".nam":
            return hashlib.sha256(data).hexdigest()
        if self._wav_identity is None:
            raise ValueError("A .wav capture cannot be checked here: the function that identifies its samples was not given.")
        try:
            identity = self._wav_identity(data)
        except Exception as error:
            raise ValueError(f"The .wav file is not a usable capture: {error}") from error
        if not _is_identity(identity):
            raise ValueError(f"The .wav file got no usable identity: {identity!r}")
        return identity

    def _is_sound(self, data: bytes, suffix: str, identity: str) -> bool:
        try:
            return self._identify(data, suffix) == identity
        except ValueError:
            return False

    def _keep_file(self, path: Path, identity: str, data: bytes) -> bool:
        """Store the capture unless a sound copy is there already; returns whether there was no file before."""
        try:
            missing = False
            if self._is_sound(_patiently(path.read_bytes), path.suffix, identity):
                return False
        except FileNotFoundError:
            missing = True
        _replace_file(path, data)
        return missing

    def _files_of(self, removed: dict[str, dict], remaining: dict[str, dict]) -> list[Path]:
        """Files of the removed entries, without those that a remaining entry is or has as its original."""
        needed = {*remaining, *(str(entry.get("original")) for entry in remaining.values())}
        own = {identity for identity in removed if _is_identity(identity)}
        originals = {f"{entry['original']}.nam" for entry in removed.values()
                     if _is_identity(entry.get("original")) and entry["original"] not in needed}
        files = []
        for path in self.folder.iterdir():
            identity = path.name.partition(".")[0]
            is_original_in_use = identity in needed and path.name == f"{identity}.nam"
            if path.name in originals or identity in own and path.suffix in FORMATS and not is_original_in_use:
                files.append(path)
        return files


def _default_folder() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    return (Path(local) if local else Path.home() / "AppData" / "Local") / "HX Edit NAM" / "NAM Library"


def _lock_for(folder: Path) -> FolderLock:
    """The one lock object this process has for a folder, however the folder's path is written."""
    key = os.path.normcase(os.path.realpath(folder))
    with _folder_locks_guard:
        return _folder_locks.setdefault(key, FolderLock(folder.absolute()))


def _lock(handle: int) -> None:
    """Lock the open file without waiting; PermissionError while somebody else has it."""
    if WINDOWS:
        msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
        return
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as error:
        raise PermissionError(*error.args) from error


def _is_file_at(handle: int, path: Path) -> bool:
    try:
        return os.path.samestat(os.fstat(handle), os.stat(path))
    except FileNotFoundError:
        return False


def _unlock(handle: int) -> None:
    try:
        if WINDOWS:
            os.lseek(handle, 0, os.SEEK_SET)
            msvcrt.locking(handle, msvcrt.LK_UNLCK, 1)
        else:
            fcntl.flock(handle, fcntl.LOCK_UN)
    finally:
        os.close(handle)


def _check_gear(gear: str) -> None:
    if gear not in GEAR_TYPES:
        raise ValueError(f"Unknown type of gear: {gear!r}")


def _is_identity(value: object) -> bool:
    return isinstance(value, str) and _IDENTITY.fullmatch(value) is not None


def _is_catalog(value: object) -> bool:
    return isinstance(value, dict) and all(isinstance(entry, dict) for entry in value.values())


def _slot_name(name: str) -> str:
    """The name cut and cleaned so that it fits a slot and is a valid Windows file name."""
    return _file_stem(_file_stem(name)[:SLOT_NAME_LENGTH])


def _file_stem(name: str) -> str:
    """The name, whole, with whatever Windows does not allow in a file name replaced: files travel between systems."""
    stem = _NOT_IN_FILE_NAMES.sub("_", name.strip()).rstrip(". ") or UNNAMED
    if PureWindowsPath(stem).is_reserved():  # names of devices, such as CON, also with a dot and more behind them
        device, dot, rest = stem.partition(".")
        stem = f"{device.rstrip()}_{dot}{rest}"
    return stem


def _shortened(name: str, room: int) -> str:
    """Cut the middle out of a name that is too long: captures of one rig often differ only at the end."""
    if not WINDOWS:
        name = re.sub("[\ud800-\udfff]", "_", name)  # broken text, which only Windows takes in a file name
    result, kept = name, min(len(name), room)
    while _name_length(result) > room:
        tail = (kept - 3) // 2
        result = f"{name[:kept - 3 - tail]}...{name[-tail:]}"
        kept -= 1
    return result


def _name_length(name: str) -> int:
    """The length as the system counts it for the limit of a file name."""
    return len(name.encode("utf-16-le", "surrogatepass")) // 2 if WINDOWS else len(name.encode())


def _patiently[T](action: Callable[[], T]) -> T:
    """Run a file action again for about a second while it is refused: on Windows another program may hold the file."""
    deadline = time.monotonic() + FILE_WAIT
    while True:
        try:
            return action()
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
        time.sleep(0.02)


def _prepare(path: Path, data: bytes) -> Path:
    """Write the data safely to disk under a passing name beside `path`."""
    passing = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with passing.open("xb") as file:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
    except BaseException:
        _delete(passing)
        raise
    return passing


def _replace_file(path: Path, data: bytes) -> None:
    prepared = _prepare(path, data)
    try:
        _patiently(lambda: os.replace(prepared, path))
    except BaseException:
        _delete(prepared)
        raise
    _sync_folder(path.parent)


def _sync_folder(folder: Path) -> None:
    """Outside Windows a new name is safely on disk only when its folder is, too. Not every kind of disk can do that."""
    if WINDOWS:
        return
    try:
        handle = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)
    except OSError as error:
        _log.debug("%s could not be synced: %s", folder, error)


def _delete(path: Path) -> None:
    """Delete a file nobody needs any more; one that cannot be deleted does no harm and stays."""
    try:
        _patiently(lambda: path.unlink(missing_ok=True))
    except OSError as error:
        _log.warning("%s could not be deleted: %s", path, error)


def _place_new(prepared: Path, target: Path, data: bytes) -> None:
    """Give the prepared file its name; FileExistsError, never a replacement, when the name is taken at that very moment."""
    if WINDOWS:
        _patiently(lambda: os.rename(prepared, target))  # refuses a present name; elsewhere it would replace that file
        return
    try:
        os.link(prepared, target)
    except FileExistsError:
        raise
    except OSError:  # no hard links here, as on most USB sticks: write the file again, under a name that must be new
        with target.open("xb") as file:
            try:
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            except BaseException:
                _delete(target)
                raise
    _sync_folder(target.parent)


def _copy_beside_others(folder: Path, stem: str, suffix: str, data: bytes) -> Path:
    prepared = _prepare(folder / "export", data)
    try:
        number = 1
        while True:
            target = folder / (f"{stem}{suffix}" if number == 1 else f"{stem} ({number}){suffix}")
            try:
                _place_new(prepared, target, data)
                return target
            except FileExistsError:
                if target.is_file() and _patiently(target.read_bytes) == data:
                    return target
                number += 1
    finally:
        _delete(prepared)
