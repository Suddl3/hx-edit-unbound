"""A backup put back onto the Floor, in parts. WRITES STORAGE.

First the Floor's own backup of now is made (floorbackup.py) and kept. Then each thing that differs is written alone and read back,
and only while the Floor still holds what that own backup says. So a restore can stop anywhere: the note of it (Journal) names the
two files and the parts, and what is done already is seen from the Floor itself.

The user defaults of models are this PC's (userdefaults.py): theirs go into its settings, not onto the Floor.
The favourites are a list, not places: the Floor's becomes the backup's, each number written alone, and those past its end are deleted.
Never written: a place, an IR slot or a setting the backup has nothing for (what is there stays), the favourites when it has none,
IR slot 128 (the editor's preview), the Floor's own user defaults, and every setting that neither the settings page nor the Global EQ's may change.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from . import favfile, hxbackup
from .client import FloorClient
from .errors import FloorError, LinkLost
from .floorbackup import write_file
from .floorjobs import FloorJobs
from .hxfiles import FileProblem
from .irs import IrLibrary
from .irslots import PREVIEW
from .preset import PresetError
from .presetstore import WAIT, Held, NotStored, PresetStore

GOOD_NAME = re.compile(r"[\x20-\x7e]{0,15}[\x21-\x7e]")     # of a setlist
EQ = frozenset(hxbackup.SETTINGS["EQ"].values())            # (floats, which a file may write as whole numbers)
# Numbers of the stock settings in which HX Unbound keeps its own: a backup's value for them means something else.
UNBOUND = frozenset({57, 58, 59, 60, 61, 62, 74})


@dataclass(frozen=True)
class Parts:
    """setlists: their numbers from 0; their names go with them."""
    setlists: tuple = ()
    irs: bool = False
    settings: bool = False
    favourites: bool = False
    defaults: bool = False


@dataclass
class Plan:
    """What differs. presets: {spot: Held}; irs: {slot from 0: (name, samples)}; settings: {number: value}; names: {setlist: name};
    favourites: {number: (name, favourite), or None: the Floor's there goes};
    defaults: {name: user default}, of this PC. same: how many things are as the backup has them
    already. The rest is what is not written, and why."""
    presets: dict = field(default_factory=dict)
    irs: dict = field(default_factory=dict)
    settings: dict = field(default_factory=dict)
    names: dict = field(default_factory=dict)
    favourites: dict = field(default_factory=dict)
    defaults: dict = field(default_factory=dict)
    gone: list = field(default_factory=list)                # names of the Floor's favourites that are not in the backup
    same: int = 0
    refused: dict = field(default_factory=dict)             # {spot: why}: the Floor cannot have the backup's preset
    by_hand: list = field(default_factory=list)             # names of settings that differ and are only set on the Floor
    others: int = 0                                         # user defaults of the Floor's own, in HX Edit's backup
    left_out: list = field(default_factory=list)            # (name, why) of favourites the Floor cannot have

    def __len__(self) -> int:
        return sum(map(len, (self.presets, self.irs, self.settings, self.names, self.favourites, self.defaults)))


@dataclass
class Result:
    done: int = 0
    failed: list = field(default_factory=list)              # (what, why)


def plan(wanted: hxbackup.Backup, now: hxbackup.Backup, parts: Parts, catalog: Any, store: PresetStore,
         may_set: Callable[[int, Any], bool]) -> Plan:
    """What of `wanted` differs from `now`. may_set(number, value): whether this setting may be written."""
    out = Plan()
    for setlist in parts.setlists:
        for number, preset in enumerate(wanted.setlists[setlist].presets):
            spot = (setlist, number)
            if number in wanted.setlists[setlist].damaged:
                out.refused[spot] = "damaged in the backup"
            if preset is None:
                continue
            try:
                made, notes = preset.preset(catalog)
            except PresetError as error:
                out.refused[spot] = str(error)
                continue
            if notes:                                       # (HX Edit's own file does not say what its NAM blocks play)
                out.refused[spot] = notes[0]
                continue
            _sort(out, out.presets, spot, Held(preset.name, made.encode()), held_in(now, spot, catalog), store.same)
    if parts.irs:
        for slot, ir in wanted.irs.items():
            if slot != PREVIEW - 1:
                _sort(out, out.irs, slot, ir, now.irs.get(slot), lambda a, b: a == b)
    if parts.settings:
        _settings(out, wanted, now, may_set)
    for setlist in parts.setlists:
        name = wanted.setlists[setlist].name
        if GOOD_NAME.fullmatch(name):
            _sort(out, out.names, setlist, name, now.setlists[setlist].name, lambda a, b: a == b)
    if parts.favourites:
        _favourites(out, favfile.read_all(wanted, catalog), favourites_in(now, catalog))
    if parts.defaults:
        out.others = wanted.others
        for name, record in wanted.defaults.items():
            _sort(out, out.defaults, name, record, now.defaults.get(name), lambda a, b: a == b)
    return out


def favourites_in(backup: hxbackup.Backup, catalog: Any) -> list[tuple]:
    """(name, favourite) of a backup of our own."""
    return [(one.name, one.favourite) for one in favfile.read_all(backup, catalog)]


def _favourites(out: Plan, wanted: list, now: list) -> None:
    """Of an entry the Floor cannot have, one of its name that is there stays: it is most likely that one, as with NAM blocks in HX
    Edit's own backup."""
    new, there = [], list(now)
    for one in wanted:
        if one.favourite:
            new.append((one.name, one.favourite))
            continue
        out.left_out.append((one.name, one.why))
        if stays := next((held for held in there if held[0] == one.name), None):
            there.remove(stays)
            new.append(stays)
    if not new:                                             # (nothing of it can be written: the Floor's stay)
        return
    out.left_out += [(name, f"a Floor holds {favfile.MOST}") for name, _ in new[favfile.MOST:]]
    del new[favfile.MOST:]
    for number, held in enumerate(new):
        _sort(out, out.favourites, number, held, now[number] if number < len(now) else None, same_favourite)
    out.favourites.update(dict.fromkeys(range(len(new), len(now))))
    out.gone = [held[0] for held in now if not any(same_favourite(held, one) for one in new)]


def same_favourite(one: tuple, other: tuple) -> bool:
    return one[0] == other[0] and favfile.same(one[1], other[1])


def _sort(out: Plan, into: dict, key: Any, new: Any, old: Any, same: Callable[[Any, Any], bool]) -> None:
    if old is not None and same(new, old):
        out.same += 1
    else:
        into[key] = new


def _settings(out: Plan, wanted: hxbackup.Backup, now: hxbackup.Backup, may_set: Callable[[int, Any], bool]) -> None:
    sure, held = hxbackup.settings_numbers(wanted.settings), hxbackup.settings_numbers(now.settings)
    for part, names in hxbackup.SETTINGS.items():
        for name, place in names.items():
            value, old = (wanted.settings.get(part) or {}).get(name), (now.settings.get(part) or {}).get(name)
            if value is None or old is None or name in ("LastActivePreset", "LastActiveSetlist"):
                continue
            if value == old and (type(value) is type(old) or place in EQ):
                out.same += 1
            elif place in sure and place in held and place[0] != 3 and place[1] not in UNBOUND and may_set(place[1], value):
                out.settings[place[1]] = value              # (group 3 counts from 0 again)
            else:
                out.by_hand.append(name)


def held_in(backup: hxbackup.Backup, spot: tuple, catalog: Any) -> Optional[Held]:
    """What a backup of our own says of a place."""
    if bad := backup.setlists[spot[0]].damaged.get(spot[1]):
        return Held(*bad)
    preset = backup.setlists[spot[0]].presets[spot[1]]
    return None if preset is None else Held(preset.name, preset.preset(catalog)[0].encode())


class Restorer:
    """set_setting(number, value, was), set_default(name, record, was): "" or why it was not done. name_setlist(number, name). check(): raises to stop, between two things."""

    def __init__(self, client: Callable[[], FloorClient], jobs: FloorJobs, catalog: Any, store: PresetStore,
                 set_setting: Callable[[int, Any, Any], str], name_setlist: Callable[[int, str], None],
                 check: Callable[[], None] = lambda: None, told: Callable[[int], None] = lambda done: None,
                 set_default: Callable[[str, dict, Optional[dict]], str] = lambda name, record, was: "there is no place for it"):
        self._name_setlist = name_setlist
        self._client, self._jobs, self._catalog, self._store = client, jobs, catalog, store
        self._set_setting, self._check, self._told, self._set_default = set_setting, check, told, set_default

    def run(self, plan: Plan, now: hxbackup.Backup, result: Result) -> None:
        """WRITES STORAGE. now: the own backup: what may be replaced. A lost link and a stop end it; result says how far it came."""
        for slot, ir in sorted(plan.irs.items()):
            self._one(result, f"IR {slot + 1}", lambda: self._ir(slot, ir, now.irs.get(slot)))
        for spot, new in sorted(plan.presets.items()):
            self._one(result, spot, lambda: self._store.write(spot, new, held_in(now, spot, self._catalog)))
        held = {number: value for (group, number), value in hxbackup.settings_numbers(now.settings).items() if group != 3}
        for number, value in sorted(plan.settings.items()):
            self._one(result, f"setting {number}", lambda: self._wanted(self._set_setting(number, value, held[number])))
        for setlist, name in sorted(plan.names.items()):
            self._one(result, f"the name of setlist {setlist + 1}", lambda: self.setlist(setlist, name, now.setlists[setlist].name))
        if plan.favourites:
            there = favourites_in(now, self._catalog)
            # (those that go are the last ones, from the last on: no number moves before its turn)
            for number, new in sorted(plan.favourites.items(), key=lambda pair: (pair[1] is None, pair[0] if pair[1] else -pair[0])):
                self._one(result, f"favourite {number + 1}", lambda: self._favourite(number, new, there[number] if number < len(there) else None))
        for name, record in sorted(plan.defaults.items()):
            self._one(result, f"the user default of {record['model']}", lambda: self._wanted(self._set_default(name, record, now.defaults.get(name))))

    def _one(self, result: Result, what: Any, do: Callable[[], None]) -> None:
        self._check()
        try:
            do()
        except LinkLost:
            raise
        except (FloorError, PresetError) as error:
            result.failed.append((what, str(error)))
        else:
            result.done += 1
        self._told(result.done + len(result.failed))

    @staticmethod
    def _wanted(why: str) -> None:
        if why:
            raise NotStored(why)

    def setlist(self, setlist: int, name: str, was: str) -> None:
        """WRITES STORAGE: another name for a setlist that still has the name `was`."""
        with self._jobs.turn(WAIT):
            there = self._client().setlists()[setlist].name
            if there == name:
                return
            if there != was:
                raise NotStored("it was changed in the meantime")
            self._name_setlist(setlist, name)
            if self._client().setlists()[setlist].name != name:
                raise NotStored("the Floor did not take it")

    def _favourite(self, number: int, new: Optional[tuple], was: Optional[tuple]) -> None:
        """new: None for one that goes. was: None for one that is added at the end."""
        with self._jobs.turn(WAIT):
            client = self._client()
            names = [entry.name for entry in client.favourites()]
            there = (names[number], client.read_favourite(number)) if number < len(names) else None
            if there is None and new is None or there and new and same_favourite(there, new):
                return                                      # (done before a stop)
            if there and not (was and same_favourite(there, was)) or was and not there:
                raise NotStored("it was changed in the meantime")

            def still() -> None:
                if [entry.name for entry in client.favourites()] != names:
                    raise NotStored("it was changed in the meantime")
            if new is None:
                client.delete_favourite(number, still)
                if len(client.favourites()) != len(names) - 1:
                    raise NotStored("the Floor did not delete it")
                return
            at = number if there else len(names)
            client.write_favourite(at, *new, insert=there is None, check=still)
            entries = client.favourites()
            if at >= len(entries) or not same_favourite((entries[at].name, client.read_favourite(at)), new):
                raise NotStored("the Floor did not take it")

    def _ir(self, slot: int, new: tuple, was: Optional[tuple]) -> None:
        with self._jobs.irs(WAIT):
            client = self._client()
            library = IrLibrary(client)
            entry = library.entries().get(slot)
            now = (entry.name, client.read_ir(slot)) if entry else None
            if now == new:
                return
            if now is not None:                             # (None: a stop after the clearing, or free all along)
                if now != was:
                    raise NotStored("it was changed in the meantime")
            library.replace(slot, *new, back=was)


@dataclass(frozen=True)
class Journal:
    """The note of a restore that has not come to its end."""
    source: str                                             # the backup's path
    digest: str                                             # and its content's
    own: str                                                # the backup made before it
    parts: Parts

    def save(self, path: Path) -> None:
        write_file(path, json.dumps({"version": 1, "source": self.source, "digest": self.digest, "own": self.own, "setlists": self.parts.setlists,
                                     "irs": self.parts.irs, "settings": self.parts.settings, "favourites": self.parts.favourites,
                                     "defaults": self.parts.defaults}, indent=1).encode())

    @classmethod
    def load(cls, path: Path) -> Optional["Journal"]:
        try:
            found = json.loads(path.read_text(encoding="utf-8"))
            if found["version"] != 1:
                return None
            setlists = tuple(n for n in found["setlists"] if type(n) is int and 0 <= n < 8)
            return cls(str(found["source"]), str(found["digest"]), str(found["own"]), Parts(setlists, found["irs"] is True, found["settings"] is True, found.get("favourites") is True,
                                                                                                    found.get("defaults") is True))
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def files(self) -> tuple[hxbackup.Backup, hxbackup.Backup]:
        """(the backup, the own one). FileProblem if they are not what they were."""
        try:
            own = Path(self.own).read_bytes()
        except OSError as error:
            raise FileProblem("The restore cannot be continued: the backup made before it is no longer there.") from error
        try:
            data = Path(self.source).read_bytes()
        except OSError as error:
            raise FileProblem("The backup of the restore that was stopped is no longer there. If it was moved, choose it with File > Restore From Backup.") from error
        if digest(data) != self.digest:
            raise FileProblem("The backup of the restore that was stopped has been changed since.")
        return hxbackup.read(data), hxbackup.read(own)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def numbers(spots: Iterable[tuple], setlist: int) -> list[int]:
    return [number for at, number in spots if at == setlist]
