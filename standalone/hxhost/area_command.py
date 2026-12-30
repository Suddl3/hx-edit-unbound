"""The command page's Command Center: the commands of the preset.

A command is changed in the edit buffer by the Floor's own commands, and what the preset then holds is read back: each
request is one step of undo, one for all 24 positions too. (The page's other half, the Global EQ, is area_geq.py's.)
"""
from __future__ import annotations

from typing import Any, Optional

from . import commands
from .area import Area
from .edits import Command, Edit
from .preset import Preset
from .view import SessionView

PAGE = "command"
READ_ONLY = "The editor cannot change this yet. Nothing was changed."
NOT_THIS = "That does not fit here. Nothing was changed."
NOTHING_COPIED = "Copy a command of the same kind of control first. Nothing was changed."
NO_COMMANDS = "This preset has no commands."
COPY_ALL_FIRST = "Copy all commands of a preset first. Nothing was changed."
THE_SAME = "This preset has these commands already."


class CommandArea(Area):
    def __init__(self) -> None:
        super().__init__()
        self.asks = {"command": self._command}
        self._shown_commands: Optional[dict] = None
        self._copied: Optional[dict] = None             # a source's entry as it was
        self._copied_all: Optional[list] = None         # every source's

    # -- to the page
    def first(self, page: str) -> list[dict]:
        if page != PAGE:
            return []
        return [self._message(self._shown_commands)] if self._shown_commands is not None else []

    def state(self, view: SessionView) -> dict:
        now = self._commands(view)
        if now != self._shown_commands:
            self._shown_commands = now
            self.post(self._message(now), PAGE)
        return {}

    def _commands(self, view: SessionView) -> dict:
        preset = view.preset if view.connected else None
        return {"connected": preset is not None, "preset": view.place.name if preset is not None and view.place is not None else "",
                "sources": self._listed(preset) if preset is not None else [],
                "types": {group: list(map(list, kinds.items())) for group, kinds in commands.TYPES.items()},
                "colors": self.shown.catalog().get("ledColors", []), "labelLongest": commands.LABEL_LONGEST,
                "copiedAll": self._copied_all is not None}

    @staticmethod
    def _message(data: dict) -> dict:
        return {"type": "command", "command": data}

    def _listed(self, preset: Preset) -> list[dict]:
        models = getattr(self.shown, "models", None)            # (HelixControls.json, where there is a catalog)
        return commands.listed(preset, getattr(models, "every_control", None))

    # -- the Command Center
    def _command(self, value: Any) -> None:
        whole = {"copyAll": self._copy_all, "pasteAll": self._paste_all, "clearAll": self._clear_all}
        if isinstance(value, dict) and value.get("what") in whole and self.session.view.preset is not None:
            whole[value["what"]](self._listed(self.session.view.preset))
            return
        source = value.get("source") if isinstance(value, dict) else None
        at = commands.source(source) if _whole(source) else None
        if at is None or self.session.view.preset is None:
            self.say(NOT_THIS)
            return
        entry = next(e for e in self._listed(self.session.view.preset) if e["source"] == at.number)
        what = value.get("what")
        if what == "copy":
            self._copied = entry
        elif what == "cut" and entry["type"]:
            self._copied = entry
            self._type(at, 0)
        elif what == "type":
            self._type(at, value.get("type"))
        elif what == "value":
            self._value(entry, value.get("number"), value.get("value"))
        elif what == "keys":
            self._keys(entry, value.get("key"), value.get("modifiers"))
        elif what == "paste":
            self._paste(at)
        elif what == "label" and at.label and entry["switch"] or what == "colour" and at.colour and entry["switch"]:
            self._look(at, what, value)
        else:
            self.say(NOT_THIS)

    def _type(self, at: commands.Source, kind: Any) -> None:
        if not (_whole(kind) and (kind == 0 or kind in commands.TYPES[at.group])):
            self.say(NOT_THIS)
            return
        self._change(_set_type(at.number, kind))

    def _value(self, entry: dict, number: Any, value: Any) -> None:
        held = next((v for v in entry["values"] if _whole(number) and v["number"] == number), None)
        if held is None:
            self.say(NOT_THIS)
        elif held["lo"] is None:
            self.say(READ_ONLY)
        elif not (_whole(value) and held["lo"] <= value <= held["hi"]):
            self.say(NOT_THIS)
        elif value != held["value"]:
            self._change(_set_value(entry["source"], entry["type"], number, value))

    def _keys(self, entry: dict, key: Any, modifiers: Any) -> None:
        """A hotkey as it was typed: the key and what was held with it, as one step."""
        asked = [*modifiers, 0, 0, 0][:3] + [key] if isinstance(modifiers, list) and len(modifiers) <= 3 else []
        held = entry["values"][:commands.KEY]
        if entry["type"] != commands.HOTKEY or not asked or not all(_whole(a) and v["lo"] <= a <= v["hi"] for a, v in zip(asked, held)) or not key:
            self.say(NOT_THIS)
            return
        changes = [_set_value(entry["source"], entry["type"], v["number"], a) for a, v in zip(asked, held) if a != v["value"]]
        if changes:
            self._change(*changes)

    def _paste(self, at: commands.Source) -> None:
        """The copied command, its type and values, as one step. Its switch's label and colour stay where they are."""
        copied = self._copied
        if copied is None or copied["group"] != at.group:
            self.say(NOTHING_COPIED)
            return
        kind = copied["type"]
        self._change(_set_type(at.number, kind),
                     *(_set_value(at.number, kind, v["number"], v["value"]) for v in copied["values"]))

    def _copy_all(self, now: list) -> None:
        count = sum(1 for entry in now if entry["type"])
        if not count:
            self.say(NO_COMMANDS)
            return
        self._copied_all = now
        self.state(self.session.view)
        self.say(f"{count} command{'' if count == 1 else 's'} copied. Paste All puts them in place of all commands of a preset.")

    def _paste_all(self, now: list) -> None:
        """Every position as it was copied, the empty ones too, with a switch's own label and colour."""
        if self._copied_all is None:
            self.say(COPY_ALL_FIRST)
            return
        asked = [command for held, copied in zip(now, self._copied_all) for command in _as_copied(held, copied)]
        if asked:
            self._change(*asked)
        else:
            self.say(THE_SAME)

    def _clear_all(self, now: list) -> None:
        asked = [_set_type(entry["source"], 0) for entry in now if entry["type"]]
        if asked:
            self._change(*asked)
        else:
            self.say(NO_COMMANDS)

    def _look(self, at: commands.Source, what: str, value: dict) -> None:
        switch = at.number - commands.FIRST_SWITCH
        if what == "label":
            text = value.get("text")
            if not (isinstance(text, str) and len(text) <= commands.LABEL_LONGEST and text.isascii() and text.isprintable()):
                self.say(NOT_THIS)
                return
            self._change(Command("set_switch_label", {"switch": switch, "label": text}))
        else:
            colour = value.get("colour")
            if not (_whole(colour) and 0 <= colour < commands.COLOURS):
                self.say(NOT_THIS)
                return
            self._change(Command("set_switch_colour", {"switch": switch, "colour": colour}))

    def _change(self, *asked: Command) -> None:
        """What the Floor makes of these is read back: nothing of it is guessed here."""
        self.session.chain([Edit("command", (), command) for command in asked])


def _set_type(source: int, kind: int) -> Command:
    return Command("set_command_type", {"source": source, "kind": kind})


def _look_of(entry: dict) -> tuple[Optional[str], int]:
    """(label, colour) of its footswitch, where they are its own: an automatic label follows from the command."""
    switch = entry["switch"]
    return (switch["label"] if switch["ownLabel"] else None, switch["colour"] if entry["canColour"] else 0) if switch else (None, 0)


def _as_copied(held: dict, copied: dict) -> list[Command]:
    """What makes a position the copied one; nothing where it is that already."""
    def whole(entry: dict) -> tuple:
        return entry["type"], [v["value"] for v in entry["values"]], _look_of(entry)
    if whole(held) == whole(copied):
        return []
    source, kind, (label, colour) = held["source"], copied["type"], _look_of(copied)
    asked = [_set_type(source, 0)] if held["type"] and (not kind or _look_of(held) != (None, 0)) else []    # (its label and colour go with it)
    if kind:
        asked += [_set_type(source, kind), *(_set_value(source, kind, v["number"], v["value"]) for v in copied["values"])]
    if label is not None:
        asked.append(Command("set_switch_label", {"switch": source - commands.FIRST_SWITCH, "label": label}))
    if colour:
        asked.append(Command("set_switch_colour", {"switch": source - commands.FIRST_SWITCH, "colour": colour}))
    return asked


def _set_value(source: int, kind: int, number: int, value: Any) -> Command:
    return Command("set_command_value", {"source": source, "kind": kind, "number": number, "value": value})


def _whole(value: Any) -> bool:
    return type(value) is int
