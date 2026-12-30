"""The Floor's favourites, setlist names and IR names, as they were recorded.

self.floor.favourites is [(name, entry)]: entry as BlobTools gives a block. The reading, writing and deleting want a job.
The notice of a save from a block, a delete and a rename is the Floor's; a write tells nothing (none was recorded).
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from hxhost import wire
from hxhost.protocol import Ed, K, Lib, N, Service, Status, Sub

if TYPE_CHECKING:
    from .floor import FakeFloor


def made_favourite(model: int, params: int = 3) -> dict:
    """A block entry of that model with made-up values."""
    return {K.TYPE: 6, K.BODY: {K.ENTRY: {K.HAS_CAB: False, K.MODEL: model, K.CAB: -1}, K.KIND: 17, K.ON: True,
                                K.VALUES_INFO: {2: params, 3: params, 4: [0.25] * params},
                                K.CAB_VALUES_INFO: {2: 0, 3: 0, 4: []}}}


class Favourites:
    def __init__(self, floor: FakeFloor):
        self._floor = floor
        for cmd, handler in {Lib.FAVOURITES: self._list, Lib.FAVOURITE_READ: self._read, Lib.FAVOURITE_WRITE: self._write,
                             Lib.FAVOURITE_DELETE: self._delete, Lib.FAVOURITE_RENAME: self._rename,
                             Lib.RENAME_SETLIST: self._setlist, Lib.IR_RENAME: self._ir}.items():
            floor.serve(Service.LIBRARIAN, cmd, handler)
        floor.serve(Service.EDITOR, Ed.USE_FAVOURITE, self._use)
        floor.serve(Service.EDITOR, Ed.SAVE_FAVOURITE, self._save)

    # -- as at the unit
    def foot_rename(self, number: int, name: str) -> None:
        self._floor.favourites[number] = (name, self._floor.favourites[number][1])
        self._tell(N.FAVOURITE_RENAMED, 29, {K.SETTING: number, K.NAME: wire.to_name(name)})

    def foot_delete(self, number: int) -> None:
        del self._floor.favourites[number]
        self._tell(N.FAVOURITE_DELETED, 28, {K.SETTING: number})

    # -- the commands
    def _list(self, _):
        return [{K.SETTING: n, K.FAVOURITE_MODEL: _model(entry), 0x69: 0xFFFF, K.NAME: wire.to_name(name)}
                for n, (name, entry) in enumerate(self._floor.favourites)]

    def _at(self, p: dict) -> int:
        number = p[K.SETTING]
        if not 0 <= number < len(self._floor.favourites):
            raise ValueError("no such favourite")
        return number

    def _job(self) -> None:
        if not self._floor.in_job:
            raise ValueError("no job")

    def _read(self, p):
        self._job()
        number = self._at(p)
        name, entry = self._floor.favourites[number]
        return {K.SETTING: number, K.GROUP: 0, K.NAME: wire.to_name(name),
                K.FAVOURITE_MODEL: {**entry, K.PARAM: 1}, 0x23: None, 0x20: None, 0x21: None}

    def _write(self, p):
        self._job()
        number, data = p[K.SETTING], p[K.FAVOURITE_DATA]
        entry = data[K.FAVOURITE_MODEL]
        if K.PARAM in entry or not 0 <= number <= len(self._floor.favourites) - (0 if p[K.INSERT] else 1):
            raise ValueError("no such place")
        held = (wire.from_name(p[K.NAME]), entry)
        self._floor.favourites[number:number + (0 if p[K.INSERT] else 1)] = [held]
        return 0

    def _delete(self, p):
        self._job()
        number = self._at(p)
        del self._floor.favourites[number]
        self._answer(Status.DONE)
        self._tell(N.FAVOURITE_DELETED, 28, {K.SETTING: number})

    def _rename(self, p):
        number = self._at(p)
        self._floor.favourites[number] = (wire.from_name(p[K.NAME]), self._floor.favourites[number][1])
        self._answer(Status.DONE)
        self._tell(N.FAVOURITE_RENAMED, 29, {K.SETTING: number, K.NAME: p[K.NAME]})

    def _use(self, p):
        block, entry = p[K.BLOCK], self._floor.favourites[self._at(p)][1]
        model = entry[K.BODY][K.ENTRY]
        self._floor._change(self._floor.blobs.set_model(self._floor.buffer, block, model[K.MODEL], model[K.CAB]))
        self._answer(Status.DONE)
        self._floor._tell_block(Sub.MODEL, {K.BLOCK: block})

    def _save(self, p):
        number, name = p[K.SETTING], wire.from_name(p[K.NAME])
        entry = self._floor.blobs.entry(self._floor.buffer, p[K.BLOCK])
        if not 0 <= number <= len(self._floor.favourites) - (0 if p[K.INSERT] else 1):
            raise ValueError("no such place")
        self._floor.favourites[number:number + (0 if p[K.INSERT] else 1)] = [(name, entry)]
        self._answer(Status.DONE)
        self._tell(N.FAVOURITE_SAVED, 25, {K.SETTING: number, K.FAVOURITE_MODEL: _model(entry), 0x69: 0xFFFF,
                                           K.NAME: p[K.NAME]})

    def _setlist(self, p):
        setlist, number = p[K.SETLIST], self._floor._reply[1]
        self._floor.setlists[setlist]
        self._answer(Status.ACCEPTED)
        self._floor.setlists[setlist] = wire.from_name(p[K.NAME])
        self._tell(N.SETLIST_NAMED, 2, {K.SETLIST: setlist, K.NAME: p[K.NAME]}, group=0)
        self._floor._tell(N.LIBRARIAN_FINISHED, {K.SEQ: number, K.STATUS: 0, K.RESULT: None})

    def _ir(self, p):
        slot, number = p[K.IR_SLOT], self._floor._reply[1]
        digest = self._floor.irs[slot][1]
        self._answer(Status.ACCEPTED)
        self._floor.irs[slot] = (wire.from_name(p[K.NAME]), digest)
        self._floor._tell(N.LIBRARIAN_FINISHED, {K.SEQ: number, K.STATUS: 0, K.RESULT: None})

    def _answer(self, status: Status, result: object = None) -> None:
        self._floor._answer(status, result)

    def _tell(self, kind: N, sub: int, fields: dict, group: int = 5) -> None:
        self._floor._tell(kind, {K.ORIGIN: 1, K.GROUP: group, K.SUBKIND: sub, K.DATA: fields})


def _model(entry: dict) -> int:
    return entry[K.BODY][K.ENTRY][K.MODEL]
