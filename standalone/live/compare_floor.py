"""Whether the Floor still holds what it held: after each run on a real one. Reads only, about 90 seconds.

    python compare_floor.py save FILE [--force]
    python compare_floor.py compare FILE            FILE: what "save" wrote, or a backup (.hxb)

Close HX Edit and the editor first, and leave the Floor alone meanwhile. Compared are every stored preset, the names of the setlists
and presets, the IRs (name and hash), the capture store's numbers and the settings. One line for each difference; the last line is
"all as before" (exit code 0), "N differences", or why nothing can be said (both 1). How far it is goes to stderr.

With a saved file presets are compared byte for byte. A backup holds them in HX Edit's form, so their content is compared, and it has
no capture store; what it does not say, or not for sure, is named and not compared. HX Edit's files are needed for it (--hx-edit).
Never compared: which preset is loaded, and the tempo and Variax settings that go with it when that is another one.

A guard under our own requests lets out only those of READS. The rest between two stored presets is client.py's.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
import time
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import msgpack

HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "parts"), str(HERE.parents[2] / "src")]
from hxhost import hxbackup, irfile                                                         # noqa: E402
from hxhost.client import FloorClient                                                       # noqa: E402
from hxhost.editor import module                                                            # noqa: E402
from hxhost.errors import FloorError, LinkLost                                              # noqa: E402
from hxhost.floorbackup import write_file                                                   # noqa: E402
from hxhost.folders import hx_edit_folder                                                   # noqa: E402
from hxhost.hxfiles import FilePreset, FileProblem                                          # noqa: E402
from hxhost.irslots import hash_of                                                          # noqa: E402
from hxhost.preset import PresetError                                                       # noqa: E402
from hxhost.presetstore import _plain, damaged, spoken                                      # noqa: E402
from hxhost.protocol import PRESETS_PER_SETLIST, Ed, Lib, Service                           # noqa: E402
from hxhost.toollink import IDENTIFY, STORE, ToolLink, read_floor                           # noqa: E402

READS = {(Service.EDITOR, IDENTIFY), (Service.EDITOR, Ed.ALL_SETTINGS), (Service.EDITOR, Ed.CURRENT), (Service.LIBRARIAN, Lib.SETLISTS),
         (Service.LIBRARIAN, Lib.PRESET_NAMES), (Service.LIBRARIAN, Lib.READ_PRESET), (Service.LIBRARIAN, Lib.IRS), (Service.LIBRARIAN, STORE)}
OP, STORE_READS = 1, {0, 1}     # the store request's key for what to do; INFO, LIST
MARK = b"HXU-FLOOR 1\n"         # begins a saved file
SAME, NOT_READ = "all as before", "NOTHING CAN BE SAID: "
PLACES = {place: name for part in hxbackup.SETTINGS.values() for name, place in part.items()}
LAST = {hxbackup.SETTINGS["System"][name] for name in ("LastActivePreset", "LastActiveSetlist")}
OF_PRESET = {place for name, place in hxbackup.SETTINGS["System"].items() if name == "TempoPreset" or name.startswith("VariaxPreset")}


class NotARead(FloorError):
    pass


def only_reads(transport: Any) -> None:
    """From now on this transport sends reads and refuses the rest."""
    send = transport.request

    def request(service, cmd, params=None, *more, **named):
        if (service, cmd) not in READS or cmd == STORE and (not isinstance(params, dict) or params.get(OP) not in STORE_READS):
            raise NotARead(f"service {service} command {cmd} is not a read")
        return send(service, cmd, params, *more, **named)
    transport.request = request


# ------------------------------------------------------------------------------------------------- the Floor

def read_all(transport: Any, told: Callable[[str], None] = lambda text: None) -> tuple[dict, Any]:
    """(what the Floor holds, its firmware). An error for whatever could not be read, but a single preset: its place is in "unread"."""
    only_reads(transport)
    client, unsaid = FloorClient(transport), []
    firmware = read_floor(transport, unsaid=unsaid.append)
    if unsaid:
        raise FloorError(f"the Floor did not say what firmware it has ({unsaid[0]})")
    now = client.current()
    setlists = [entry.name for entry in client.setlists()]
    settings = [[group, number, value] for group, held in client.all_settings().items() for number, value in held.items()]
    irs = [[entry.index, entry.name, hash_of(entry)] for entry in client.irs()]
    if not setlists or not settings:
        raise FloorError("the Floor gave no setlists or no settings")
    store, presets, unread = read_store(transport, firmware), [], []
    for setlist, name in enumerate(setlists):
        told(f"{name} ({setlist + 1} of {len(setlists)}) ...")
        names = [entry.name for entry in client.preset_names(setlist)]
        if len(names) != PRESETS_PER_SETLIST:
            raise FloorError(f"{name} lists {len(names)} presets")
        for number, listed in enumerate(names):
            blob = None
            try:
                blob = client.read_stored_preset(setlist, number, listed)
            except LinkLost:
                raise
            except FloorError as error:
                unread.append([setlist, number, str(error)])
            presets.append([setlist, number, listed, blob])
    return {"loaded": [now.setlist, now.preset], "setlists": setlists, "settings": settings, "irs": irs, "store": store, "presets": presets,
            "unread": unread}, firmware


def read_store(transport: Any, firmware: Any) -> Any:
    """[[number, what is there]]; None where the firmware has no store."""
    if getattr(firmware, "store", None) is None:
        return None
    live = module("floor_store_live").LiveStore(ToolLink(transport))
    live.note({"type": "floorStoreLive", "event": "ready"})
    listed, why = live.run_job(firmware, lambda client: client.list(), writes=False)
    if not listed or not listed.ok:
        raise FloorError(f"the capture store was not read: {why or getattr(listed, 'status', 'no answer')}")
    return [[[e.idx, e.place, e.amp], [e.name, e.kind, e.layers, e.length, e.crc, e.state, bytes(e.cid or b'')]] for e in listed.data]


# ------------------------------------------------------------------------------------------------- the file

def packed(held: dict) -> bytes:
    return MARK + zlib.compress(msgpack.packb(held, unicode_errors="surrogatepass"))


def unpacked(data: bytes) -> dict:
    try:
        held = msgpack.unpackb(zlib.decompress(data[len(MARK):]), unicode_errors="surrogatepass", strict_map_key=False)
        if not data.startswith(MARK) or not {"loaded", "setlists", "settings", "irs", "store", "presets"} <= held.keys() or held["unread"]:
            raise ValueError
    except (ValueError, TypeError, AttributeError, KeyError, zlib.error, msgpack.UnpackException) as error:
        raise FileProblem("the file is no whole one of this script's, and no backup") from error
    return held


# ------------------------------------------------------------------------------------------------- compared

def differences(before: dict, now: dict) -> list[str]:
    """A saved one with the present one, both as unpacked() gives them."""
    out = _names(before["setlists"], now["setlists"])
    was, there = ({(s, n): (name, blob) for s, n, name, blob in held["presets"]} for held in (before, now))
    for spot in sorted(was.keys() | there.keys()):
        (old_name, old), (name, blob) = was.get(spot, ("", None)), there.get(spot, ("", None))
        words = [f"named {name!r}, was {old_name!r}"] * (name != old_name) + ([_bytes(old, blob)] if blob != old else [])
        out += [f"{spoken([spot], now['setlists'])}: {', '.join(words)}"] if words else []
    out += _table("IR slot", {slot + 1: row for slot, *row in before["irs"]}, {slot + 1: row for slot, *row in now["irs"]})
    if (before["store"] is None) != (now["store"] is None):
        out.append("the capture store: " + ("there is none now" if now["store"] is None else "there was none"))
    else:
        out += _table("capture", *({_store_place(*key): row for key, row in held["store"] or ()} for held in (before, now)))
    left = LAST | (OF_PRESET if before["loaded"] != now["loaded"] else set())
    old, new = ({(group, number): value for group, number, value in held["settings"] if (group, number) not in left} for held in (before, now))
    return out + _settings(old, new)


def _names(before: list, now: list) -> list[str]:
    before, now = (list(names) + [None] * (max(len(before), len(now)) - len(names)) for names in (before, now))
    return [f"setlist {n}: named {new!r}, was {old!r}" for n, (old, new) in enumerate(zip(before, now), 1) if old != new]


def _bytes(old: Any, new: Any) -> str:
    if old is None or new is None:
        return "empty now" if new is None else f"was empty, holds {_size(new)}"
    at = next((n for n, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))
    return f"holds {_size(new)}, was {_size(old)}, others from byte {at} on"


def _size(blob: bytes) -> str:
    return f"{len(blob)} bytes" + (" (damaged)" if damaged(blob) else "")


def _store_place(number: int, place: int, amp: int) -> str:
    return str(number) + (f", version {place} of amp {amp}" if place else "")


def _table(what: str, before: dict, now: dict) -> list[str]:
    return [f"{what} {key}: " + (f"gone, was {before[key][0]!r}" if key not in now else f"new, {now[key][0]!r}" if key not in before else
                                 f"{now[key][0]!r}, was {before[key][0]!r}" if now[key][0] != before[key][0] else f"{now[key][0]!r} is not the same one")
            for key in sorted(before.keys() | now.keys(), key=lambda key: (len(str(key).partition(",")[0]), str(key))) if before.get(key) != now.get(key)]


def _settings(before: dict, now: dict) -> list[str]:
    missing = object()
    return [f"setting {PLACES.get(place, f'{place[1]} of group {place[0]}')}: {'gone' if new is missing else repr(new)}, "
            f"was {'not there' if old is missing else repr(old)}"
            for place in sorted(before.keys() | now.keys())
            if (old := before.get(place, missing)) != (new := now.get(place, missing))]


def from_backup(backup: hxbackup.Backup, now: dict, catalog: Any) -> tuple[list[str], list[str]]:
    """(the differences from a .hxb, what was not compared)."""
    out, notes = _names([setlist.name for setlist in backup.setlists], now["setlists"]), ["the capture store: a backup does not hold it"]
    metronomes = 0
    for setlist, number, name, blob in now["presets"]:
        there = backup.setlists[setlist] if setlist < len(backup.setlists) else None
        kept, bad = (there.presets[number], there.damaged.get(number)) if there else (None, None)
        where = spoken([(setlist, number)], now["setlists"])
        if bad:
            if blob != bad[1] or name != bad[0]:
                out.append(f"{where}: {_bytes(bad[1], blob)}")
            continue
        if kept is None or blob is None:
            if blob is not None:
                out.append(f"{where}: holds {_size(blob)}, the backup has nothing there")
            elif kept is not None:
                out.append(f"{where}: empty now, was {kept.name!r}")
            continue
        words = [f"named {name!r}, was {kept.name!r}"] * (name != kept.name)
        try:
            found = FilePreset.of(name, blob, catalog)
            words += _content(found, kept, catalog)
            metronomes += found.metronome is not None and kept.metronome is None
        except PresetError as error:
            words.append(f"holds {_size(blob)}: {error}")
        out += [f"{where}: {', '.join(words)}"] if words else []
    if metronomes:
        notes.append(f"the metronome of {metronomes} presets: the backup does not say it")
    out += _table("IR slot", {slot + 1: [name, irfile.digest(samples).rstrip(b"\0").decode()] for slot, (name, samples) in backup.irs.items()},
                  {slot + 1: row for slot, *row in now["irs"]})
    values = {(group, number): value for group, number, value in now["settings"]}
    held = hxbackup.settings_file(lambda group, number: values.get((group, number)))
    old, new = ({place: (settings.get(part) or {})[name] for part, names in hxbackup.SETTINGS.items() for name, place in names.items()
                 if name in (settings.get(part) or {}) and name not in hxbackup.NOT_SURE and place not in LAST | OF_PRESET}
                for settings in (backup.settings, held))
    notes.append(f"settings: the {len(values.keys() - old.keys())} the backup does not hold, or not for sure")
    return out + _settings(old, {place: value for place, value in new.items() if place in old}), notes


def _content(found: FilePreset, kept: FilePreset, catalog: Any) -> list[str]:
    if kept.metronome is not None and found.metronome != kept.metronome:
        return ["another metronome"]
    if _plain(found.tone) == _plain(kept.tone):
        return []
    made, notes = kept.preset(catalog)                      # (HX Edit's files may say the same otherwise)
    if notes:
        return [f"cannot be compared: {notes[0]}"]
    return [] if _plain(FilePreset.of(kept.name, made.encode(), catalog).tone) == _plain(found.tone) else ["another content"]


# ------------------------------------------------------------------------------------------------- the run

def models(firmware: Any, hx_edit: Path, folder: Path) -> Any:
    from hxhost.main import Files
    files = Files(hx_edit, folder)
    files.follow(firmware)
    return files.models


def run(transport: Any, do: str, path: Path, say: Callable[[str], None], told: Callable[[str], None] = lambda text: None,
        catalog: Callable[[Any], Any] = lambda firmware: None, force: bool = False) -> int:
    """The exit code. transport: not connected yet. catalog(firmware): the models, for a backup."""
    try:
        if do == "save" and path.exists() and not force:
            raise FileProblem("that file is there already (--force writes over it)")
        data = path.read_bytes() if do == "compare" else b""        # (a wrong file is told before the Floor is read)
        backup = hxbackup.read(data) if data.startswith(hxbackup.MAGIC) else None
        before = unpacked(data) if do == "compare" and backup is None else {}
        lost: list = []
        transport.on_lost = lost.append
        transport.connect()
        try:
            now, firmware = read_all(transport, told)
            if lost:
                raise LinkLost(str(lost[0]))
        finally:
            transport.close()
        unread = [f"{spoken([(s, n)], now['setlists'])}: could not be read ({why})" for s, n, why in now["unread"]]
        for line in unread:
            say(line)
        if do == "save":
            if unread:
                raise FloorError("not saved, since not all could be read")
            write_file(path, packed(now))
            if unpacked(path.read_bytes()) != now:
                raise FileProblem("the file does not hold what was read")
            for line in _damaged(now):
                say(line)
            say(f"saved: {sum(blob is not None for *_, blob in now['presets'])} presets, {len(now['irs'])} IRs")
            return 0
        skip = {(s, n) for s, n, _ in now["unread"]}        # (told already, once)
        now["presets"] = [row for row in now["presets"] if tuple(row[:2]) not in skip]
        notes: list = []
        if backup:
            found, notes = from_backup(backup, now, catalog(firmware))
        else:
            before["presets"] = [row for row in before["presets"] if tuple(row[:2]) not in skip]
            found = differences(before, now)
        for line in [*found, *(f"(not compared: {note})" for note in notes), *_damaged(now)]:
            say(line)
        count = len(found) + len(unread)
        say(SAME if not count else f"{count} difference{'s' * (count != 1)}")
        return 1 if count else 0
    except KeyboardInterrupt:
        say(NOT_READ + "stopped")
    except Exception as error:                              # (whatever it was: never the word for a pass)
        say(NOT_READ + (str(error) or type(error).__name__))
    return 1


def _damaged(now: dict) -> list[str]:
    return [f"({spoken([(s, n)], now['setlists'])} is damaged)" for s, n, _, blob in now["presets"] if damaged(blob)]


def main() -> int:
    asked = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    asked.add_argument("do", choices=("save", "compare"))
    asked.add_argument("file", type=Path)
    asked.add_argument("--force", action="store_true")
    asked.add_argument("--hx-edit", type=Path, default=hx_edit_folder())
    given = asked.parse_args()
    if os.environ.get("HXU_NO_USB"):
        print(NOT_READ + "USB is switched off by HXU_NO_USB")
        return 1
    from hxhost.floorusb import usb_transport
    sys.stdout.reconfigure(errors="replace")
    began = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="hxu-compare-", ignore_cleanup_errors=True) as folder:
        os.environ["LOCALAPPDATA"] = folder                 # (before any of the editor's modules is loaded)
        code = run(usb_transport(), given.do, given.file, lambda line: print(line, flush=True),
                   lambda line: print(f"{time.monotonic() - began:4.0f} s  {line}", file=sys.stderr, flush=True),
                   lambda firmware: models(firmware, given.hx_edit, Path(folder)), given.force)
    return code


if __name__ == "__main__":
    sys.exit(main())
