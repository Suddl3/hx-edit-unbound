"""The Floor settings page: Global Settings and Unbound's own, read at each connection, changed one at a time and read back,
kept in our data folder to put back after a firmware install, backed up to a file and restored from one."""
from __future__ import annotations

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Optional

from .area import Area
from .choices import Choices
from .editor import module
from .floorfacts import FloorFacts
from .notices import Notice, SettingChanged

KEPT = "floor-settings.json"
UNSAID = {"silent": "If it was just switched on, close the editor and open it again in a minute.",
          "strange": "Its answer was not understood: it may need a newer version of this editor."}


def _in_background(work: Callable[[], None]) -> None:
    threading.Thread(target=work, name="floor-settings-file", daemon=True).start()


class SettingsArea(Area):
    """run: for what waits for the Floor."""

    def __init__(self, facts: FloorFacts, choices: Choices, run: Callable[[Callable[[], None]], None] = _in_background):
        super().__init__()
        self.chooses = {"settingsSave": lambda picked: self.back_up(Path(picked["paths"][0])),
                        "settingsOpen": lambda picked: self.restore(Path(picked["paths"][0]))}
        self._facts, self._choices, self._run = facts, choices, run
        self._keep: Any = None                          # floor_settings_keep.Keep
        self._files: Any = None                         # floor_unbound_files.Files
        self.own = {"floorSetting": self._change, "floorSettingsBack": self._answer}
        choices.floor_settings, choices.floor_names, choices.firmware_notice = self.page, self.names, self.firmware_notice
        choices.names_switch = lambda: module("floor_unbound").names_switch(facts.reading)
        facts.learned.append(self._learned)
        facts.changed.append(self._show)

    def attached(self) -> None:
        self.session.hooks.notice.append(self._notice)

    # -- what the page shows
    def page(self) -> Optional[dict]:
        """options.floorSettings; None until a Floor was asked."""
        facts = self._facts
        if facts.reading is None:
            return None
        view = module("floor_settings").page_view(facts.reading, change=facts.changes)
        module("focus_view").set_snapshot_edits(view)
        if isinstance(view, dict) and view.get("state") == "read":
            if self._files is not None:
                view["files"] = {"restore": self._files.restoring, "notice": self._files.notice}
            back = self._keep.view() if self._keep is not None else None
            if back is not None:
                view["putBack"] = back
        return view

    def names(self) -> Optional[str]:
        """The names the Floor's Model Names setting says it shows ("helix" or "real"); None where it has none, or none was read."""
        changes = self._facts.changes
        return None if changes is None else module("floor_unbound").model_names(self._facts.reading.table, changes.values)

    def firmware_notice(self) -> Optional[str]:
        """options.firmwareNotice: the Floor did not say its firmware, so its NAM blocks and their loads are the basic ones."""
        why = UNSAID.get(self._facts.unsaid)
        if why is None:
            return None
        firmware = module("floor_firmware")
        return ("The Floor did not say which firmware it runs, so the editor uses basic firmware settings (NAM blocks at "
                f"{firmware.share(firmware.FloorFirmware().nam_load)}% of a DSP, no NAM Pedal). {why}")

    def _show(self) -> None:
        self.post(self._choices.options(), "workbench")
        self.refresh()                                  # (the catalog may go by other names now)

    # -- from the Floor
    def _learned(self) -> None:
        facts = self._facts
        self._keep = self._files = None
        if facts.changes is not None:
            self._keep = module("floor_settings_keep").Keep(facts.reading, self._choices.folder / KEPT, trace=facts.trace)
            self._keep.at_start()
            self._keep.attach(facts.changes)
            if facts.reading.table is not None:
                self._files = module("floor_unbound_files").Files(facts.reading, facts.changes, trace=facts.trace, on_change=self._show)
        self._show()

    def _notice(self, notice: Notice) -> None:
        if isinstance(notice, SettingChanged):
            self._facts.heard(notice.setting, notice.value)

    # -- from the page
    def _change(self, page: str, value: Any) -> None:
        if self._facts.changes is not None:
            self._facts.changes.ask(value)

    def _answer(self, page: str, value: Any) -> None:
        if self._files is not None and self._files.answer(value):
            return
        if self._keep is not None:
            self._keep.message(value)

    # -- a file the player chose (choose: settingsSave, settingsOpen)
    def back_up(self, path: Path) -> None:
        self._with_file("save", path)

    def restore(self, path: Path) -> None:
        """Asks on the page before anything is written."""
        self._with_file("load", path)

    def _with_file(self, do: str, path: Path) -> None:
        files = self._files
        if files is None:
            self.say("The Floor's Unbound settings have not been read.")
        else:
            self._run(lambda: getattr(files, do)(path))
