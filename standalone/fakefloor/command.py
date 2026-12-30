"""The Command Center and the Global EQ's two settings on a FakeFloor, with presets in the Floor's own format.

The notices are in the recorded order. What a new command looks like in the preset (zeros, its switch's use and label) is
made up: the recording holds no buffer read after a change.
"""
from __future__ import annotations

from hxhost import commands
from hxhost.preset import Preset, node_of
from hxhost.protocol import Ed, K, N, Service
from hxhost.wire import from_name

from .floor import FakeFloor, Refusal

AUTO_COLOUR = 462860


def with_command_center(fake: FakeFloor) -> FakeFloor:
    handlers = _Center(fake)
    for cmd, handler in ((Ed.READ_COMMAND, handlers.read), (Ed.COMMAND_TYPE, handlers.type),
                         (Ed.COMMAND_VALUE, handlers.value), (Ed.SWITCH_LABEL, handlers.label),
                         (Ed.SWITCH_COLOUR, handlers.colour)):
        fake.serve(Service.EDITOR, cmd, handler)
    return fake


class _Center:
    def __init__(self, fake: FakeFloor):
        self.fake = fake

    def read(self, p):
        kind, row = self._at(p[K.COMMAND_SOURCE])
        return {K.COMMAND_SOURCE: p[K.COMMAND_SOURCE], K.COMMAND_TYPE: kind,
                K.COMMAND_VALUES: row[:1 + len(commands.FIELDS[kind])] if kind else []}

    def type(self, p):
        source, kind = p[K.COMMAND_SOURCE], p[K.COMMAND_TYPE]
        old, row = self._at(source)
        new = [0] * 7                           # (measured: after a change the row no longer starts with the type)
        switch = source - commands.FIRST_SWITCH
        if 0 <= switch < commands.SWITCHES:
            self._uses(switch, lambda uses: [u for u in uses if u[11][0] != commands.COMMAND_USE] + (
                [{10: 0, 11: {0: commands.COMMAND_USE, 5: f"Type {kind}\0", 6: AUTO_COLOUR, 7: False}, 12: True,
                  13: False, 14: "\0", 15: False, 16: 0}] if kind else []))
            self._tell(N.SWITCH, {K.SOURCE: switch})
        self._put(source, kind, new)
        for n in range(1, 7):
            if row[n] != new[n]:
                self._tell(N.COMMAND_VALUE, {K.BLOCK: source, K.PARAM: n, K.OLD_VALUE: row[n], K.NEW_VALUE: new[n]})
        self._tell(N.COMMAND_TYPE, {K.BLOCK: source, K.COMMAND_TYPE: kind})

    def value(self, p):
        source, kind, number = p[K.COMMAND_SOURCE], p[K.COMMAND_TYPE], p[K.PARAM]
        held, row = self._at(source)
        if held != kind or not 1 <= number <= len(commands.FIELDS[kind]):
            raise Refusal(1)
        new = row[:number] + [p[K.NEW_VALUE]] + row[number + 1:]
        self._put(source, kind, new)
        self._tell(N.COMMAND_VALUE, {K.BLOCK: source, K.PARAM: number, K.OLD_VALUE: row[number],
                                     K.NEW_VALUE: p[K.NEW_VALUE]})

    def label(self, p):
        text = from_name(p[K.NAME])
        self._on_switch(p[K.SWITCH], {13: True, 14: text[:17] + "\0"})       # (measured: empty stays its own)

    def colour(self, p):
        self._on_switch(p[K.SWITCH], {15: True, 16: p[K.COLOUR]})

    # -- the preset
    def _at(self, source: int) -> tuple[int, list]:
        preset = Preset.decode(self.fake.buffer)
        if not 0 <= source < len(preset.value((2, 0))):
            raise Refusal(1)
        return preset.value((2, 0, source)), preset.value((2, 1, source))

    def _put(self, source: int, kind: int, row: list) -> None:
        preset = Preset.decode(self.fake.buffer)
        preset = preset.replace((2, 0, source), node_of(kind)).replace((2, 1, source), node_of(row))
        self.fake.buffer, self.fake.edited = preset.encode(), True

    def _uses(self, switch: int, change) -> None:
        preset = Preset.decode(self.fake.buffer)
        switches = preset.value((3, 8))
        switches += [None] * (switch + 1 - len(switches))
        switches[switch] = change(switches[switch] or []) or None
        self.fake.buffer, self.fake.edited = preset.replace((3, 8), node_of(switches)).encode(), True

    def _on_switch(self, switch: int, fields: dict) -> None:
        self._uses(switch, lambda uses: [{**u, **fields} if u[11][0] == commands.COMMAND_USE else u for u in uses])
        self._tell(N.SWITCH, {K.SOURCE: switch})

    def _tell(self, kind: int, data: dict) -> None:
        self.fake.tell({K.NOTICE: int(kind), K.DATA: data})
