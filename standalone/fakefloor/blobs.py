"""How the FakeFloor changes a preset blob: the interface, and a version with an invented blob for simple tests."""
from __future__ import annotations

import copy
from typing import Protocol

import msgpack


class BlobTools(Protocol):
    """Pure functions on preset blobs. An entry is a block's {0x13: type, 0x14: body} map as it stands in a preset.

    A position that cannot be used raises KeyError or ValueError; the Floor then refuses the command.
    """

    def check(self, blob: bytes) -> None:
        """Raises ValueError if this is no preset."""

    def value(self, blob: bytes, block: int, sub: int, param: int) -> object: ...

    def set_value(self, blob: bytes, block: int, sub: int, param: int, value: object) -> bytes: ...

    def set_tempo(self, blob: bytes, bpm: float) -> bytes: ...

    def is_on(self, blob: bytes, block: int) -> bool: ...

    def set_bypass(self, blob: bytes, block: int, on: bool) -> bytes: ...

    def entry(self, blob: bytes, block: int) -> dict: ...

    def set_model(self, blob: bytes, block: int, model: int, cab: int) -> bytes: ...

    def add_block(self, blob: bytes, block: int, model: int, cab: int, kind: int, on: bool) -> bytes: ...

    def clear(self, blob: bytes, block: int) -> bytes: ...

    def move(self, blob: bytes, source: int, target: int) -> bytes: ...

    def select(self, blob: bytes, block: int, sub: int) -> bytes: ...

    def relabel(self, blob: bytes) -> bytes:
        """The automatic footswitch labels as the Floor itself names the gear."""

    def snapshot(self, blob: bytes) -> int:
        """The snapshot the preset is on."""

    def select_snapshot(self, blob: bytes, snapshot: int) -> bytes: ...

    def paste_snapshot(self, blob: bytes, source: bytes, snapshot: int) -> bytes:
        """The current snapshot becomes what `snapshot` is in the blob `source`."""

    def snapshot_blocks(self, blob: bytes) -> list[int]:
        """Blocks whose bypass the snapshots control."""

    def assignments(self, blob: bytes) -> list[tuple[int, int]]:
        """(block, source) of every switch or controller on a block."""

    def controllers(self, blob: bytes) -> list[dict]:
        """The full controller records, as notice 34 carries them."""


class SimpleBlobs:
    """A blob is a MessagePack map of our own:
    {blocks: {position: {model, cab, kind, on, values}}, snapshot, snapshots: [{position: on}], sources: [[block, source]]}
    """
    VALUES = 4                  # every model has four parameters, 0.5 when new

    def make(self, blocks: dict[int, int] | None = None, snapshot_blocks: list[int] = (), sources: list = ()) -> bytes:
        """A preset with models {position: model}. snapshot_blocks are off in snapshot 0 and on in the others."""
        made = {p: self._new(model, -1, 1, p not in snapshot_blocks) for p, model in (blocks or {}).items()}
        snapshots = [{p: n > 0 for p in snapshot_blocks} for n in range(8)]
        return self._pack({"blocks": made, "snapshot": 0, "snapshots": snapshots, "sources": [list(s) for s in sources]})

    def _new(self, model: int, cab: int, kind: int, on: bool) -> dict:
        return {"model": model, "cab": cab, "kind": kind, "on": on, "values": [0.5] * self.VALUES}

    @staticmethod
    def _pack(preset: dict) -> bytes:
        return msgpack.packb(preset, use_single_float=True)

    @staticmethod
    def read(blob: bytes) -> dict:
        return msgpack.unpackb(blob, strict_map_key=False)

    def check(self, blob: bytes) -> None:
        try:
            if "blocks" in self.read(blob):
                return
        except (ValueError, TypeError, msgpack.UnpackException):
            pass
        raise ValueError("not a preset")

    def value(self, blob, block, sub, param):
        return self.read(blob)["blocks"][block]["values"][param]

    def set_value(self, blob, block, sub, param, value):
        preset = self.read(blob)
        preset["blocks"][block]["values"][param] = value
        return self._pack(preset)

    def set_tempo(self, blob, bpm):
        return blob                                     # (these presets have none)

    def is_on(self, blob, block):
        return self.read(blob)["blocks"][block]["on"]

    def set_bypass(self, blob, block, on):
        preset = self.read(blob)
        preset["blocks"][block]["on"] = on
        now = preset["snapshots"][preset["snapshot"]]
        if block in now:
            now[block] = on
        return self._pack(preset)

    def entry(self, blob, block):
        b = self.read(blob)["blocks"][block]
        count = len(b["values"])
        return {0x13: 6, 0x14: {0x18: {0x17: b["cab"] != -1, 0x19: b["model"], 0x1A: b["cab"]}, 0x09: b["kind"],
                                0x0A: b["on"], 0x0B: {2: count, 3: count, 4: b["values"]}, 0x0C: {2: 0, 3: 0, 4: []}}}

    def set_model(self, blob, block, model, cab):
        preset = self.read(blob)
        old = preset["blocks"][block]
        preset["blocks"][block] = self._new(model, cab, old["kind"], old["on"])
        return self._pack(preset)

    def add_block(self, blob, block, model, cab, kind, on):
        preset = self.read(blob)
        if block in preset["blocks"]:
            raise ValueError("position in use")
        preset["blocks"][block] = self._new(model, cab, kind, on)
        return self._pack(preset)

    def clear(self, blob, block):
        preset = self.read(blob)
        del preset["blocks"][block]
        for snapshot in preset["snapshots"]:
            snapshot.pop(block, None)
        preset["sources"] = [s for s in preset["sources"] if s[0] != block]
        return self._pack(preset)

    def move(self, blob, source, target):
        preset = self.read(blob)
        if target in preset["blocks"]:
            raise ValueError("position in use")
        preset["blocks"][target] = preset["blocks"].pop(source)
        for snapshot in preset["snapshots"]:
            if source in snapshot:
                snapshot[target] = snapshot.pop(source)
        preset["sources"] = [[target if b == source else b, s] for b, s in preset["sources"]]
        return self._pack(preset)

    def select(self, blob, block, sub):
        return blob

    def relabel(self, blob):
        return blob

    def snapshot(self, blob):
        return self.read(blob)["snapshot"]

    def select_snapshot(self, blob, snapshot):
        preset = self.read(blob)
        for block, on in preset["snapshots"][snapshot].items():
            preset["blocks"][block]["on"] = on
        preset["snapshot"] = snapshot
        return self._pack(preset)

    def paste_snapshot(self, blob, source, snapshot):
        preset, now = self.read(blob), self.snapshot(blob)
        preset["snapshots"][now] = copy.deepcopy(self.read(source)["snapshots"][snapshot])
        return self.select_snapshot(self._pack(preset), now)

    def snapshot_blocks(self, blob):
        return sorted(self.read(blob)["snapshots"][0])

    def assignments(self, blob):
        return [tuple(s) for s in self.read(blob)["sources"]]

    def controllers(self, blob):
        return []
