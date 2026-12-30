"""The host: the Floor on one side, the app on the other, one JSON object per line on stdin and stdout (CONTRACT.md).

    python main.py [--hx-edit FOLDER] [--data FOLDER] [--fake FOLDER] [--library FOLDER]

--hx-edit: HX Edit's own folder (or HX_EDIT_DIR, or HX_EDIT_SOURCE_DIRECTORY), read until the data folder has a copy of its files
(firststart.py). --data: where that copy and the choices made in the pages are kept. --fake: no Floor and no USB, a made-up one
with the presets of that folder (0_000.bin ...). --library: the NAM library to copy new captures from, by default HX Edit
Unbound's (with --fake: none). What is to be logged goes to stderr.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any, Optional, TextIO

if __package__ in (None, ""):                           # started as a file
    sys.path[0] = str(Path(__file__).resolve().parents[1])
    __package__ = "hxhost"

from hxhost.area import Area
from hxhost.client import FloorClient
from hxhost.floorfacts import FloorFacts
from hxhost.floorjobs import FloorJobs
from hxhost.firststart import HxEditSource, begin
from hxhost.folders import HX_EDIT, ToolsFolder, guide_in, hx_edit_folder  # noqa: F401
from hxhost.platforms import certificates, data_home, venv_python
from hxhost.pages import Pages, Shown
from hxhost.session import Pace, Session
from hxhost.toolfetch import Fetched
from hxhost.transport import Timing, Transport
from hxhost.view import SessionView
from hxhost.work import Work

log = logging.getLogger("hxhost")
NO_USB = "The editor could not use USB on this PC. It tries again by itself; Help > Open Log Folder has the reason."


class Lines:
    """Writes the lines for the app. Nothing more is written once it does not listen."""

    def __init__(self, out: TextIO):
        self._out, self._lock, self._gone = out, threading.Lock(), False

    def send(self, line: dict) -> None:
        text = json.dumps(line, separators=(",", ":")) + "\n"
        with self._lock:
            if self._gone:
                return
            try:
                self._out.write(text)
                self._out.flush()
            except (OSError, ValueError):
                self._gone = True


def serve(transport: Transport, shown: Shown, lines: Iterable[str], out: TextIO, pace: Pace = Pace(),
          areas: Sequence[Area] = (), ask_firmware: Callable[[], Any] = lambda: None,
          work: Optional[Work] = None) -> None:
    """Runs until the lines end, and then until what must not be cut off has ended or stopped."""
    work, send = work or Work(), Lines(out).send
    work.send, pages = send, Pages(shown, send, areas)
    session = Session(FloorClient(transport), pages.changed, pages.say, pace, ask_firmware)
    pages.attach(session)
    session.start()
    try:
        for text in lines:
            try:
                line = json.loads(text)
            except ValueError:
                log.warning("not a line of the app's: %s", text[:80])
                continue
            if isinstance(line, dict):
                try:
                    pages.handle(line)
                except Exception:
                    log.exception("a request failed")
    finally:
        work.close()
        for area in areas:
            try:
                area.close()
            except Exception:
                log.exception("an area did not end")
        session.close()


class Files:
    """Shown, from the user's HX Edit folder, or the copy of it, and the choices kept in the data folder (kept: already read)."""

    def __init__(self, hx_edit: Path, data: Path, kept: Any = None):
        from hxhost import choices, pagestate
        self._hx_edit, self._pagestate = hx_edit, pagestate
        self.choices = kept or choices.Choices(data)
        self.keep = self.choices.keep
        self._made = self._make(None)

    def _make(self, firmware: Any) -> tuple:
        """((which firmware, real names, which pictures), the models, the page pack): the NAM blocks and their loads are the firmware's to say."""
        from hxhost import catalog, pagepack
        names = self.choices.names_now()
        resources = pagepack.prepare(self._hx_edit, self.choices.folder / "catalog", firmware, names)
        known = catalog.read(resources)
        return (repr(firmware), names, self.choices.pictures), known, pagepack.PagePack(resources, self.choices, firmware, known)

    def follow(self, firmware: Any) -> list[dict]:
        if (repr(firmware), self.choices.names_now(), self.choices.pictures) == self._made[0]:             # (== leaves out what is only learned from the Floor)
            return []
        self._made = self._make(firmware)
        return self._made[2].of_firmware()

    def catalog(self) -> dict:
        return self._made[2].catalog()

    def first(self, page: str, state: Optional[dict]) -> list[dict]:
        return self._made[2].first(page, state)

    @property
    def models(self) -> Any:
        """catalog.Catalog of the Floor's firmware, for the areas."""
        return self._made[1]

    def state(self, view: SessionView) -> dict:
        return self._pagestate.state(view, self.models)

    def target(self, view: SessionView, dsp: int, id: str) -> tuple[int, int]:
        return self._pagestate.grid_of(view, dsp, id), self._pagestate.half_of(view, dsp, id)

    def param(self, view: SessionView, dsp: int, id: str, key: str) -> int:
        return self._pagestate.param_of(view, self.models, dsp, id, key)

    def ends(self, view: SessionView, dsp: int, id: str, key: str) -> tuple[Any, Any]:
        param = self._pagestate.param_at(view, self.models, dsp, id, key)
        return param.min, param.max

    def end_meant(self, view: SessionView, dsp: int, id: str, key: str, share: Any) -> Any:
        return self._pagestate.end_meant(self._pagestate.param_at(view, self.models, dsp, id, key), share)

    def model(self, symbol: str) -> tuple[int, list]:
        model = self.models.find(symbol)
        return model.id, list(model.defaults)


def source_of(data: Path, hx_edit: Path) -> HxEditSource:
    """The choices are read once, however many HX Edit folders are tried: what is said of a damaged file is said by that reading."""
    from hxhost.choices import Choices
    kept = Choices(data)
    return HxEditSource(data, hx_edit, lambda folder: Files(folder, data, kept))


def make_areas(jobs: FloorJobs, facts: FloorFacts, files: Any, data: Path, library: Optional[Path] = None,
               reads: bool = False) -> list[Area]:
    """Every area of the pages' requests, each from its own file. files: Files, or what has its models and choices.
    library: HX Edit Unbound's, which is only read. reads: each Floor that comes is asked what pictures it holds."""
    from hxhost.area_assign import AssignArea
    from hxhost.area_clip import ClipArea
    from hxhost.area_command import CommandArea
    from hxhost.area_defaults import DefaultsArea
    from hxhost.area_device import DeviceArea
    from hxhost.area_edit import EditArea
    from hxhost.area_ends import EndsArea
    from hxhost.area_favourites import FavouritesArea
    from hxhost.area_files import FilesArea
    from hxhost.area_geq import GeqArea
    from hxhost.area_levels import LevelsArea, bring_guitars
    from hxhost.area_library import LibraryArea
    from hxhost.area_looks import LooksArea
    from hxhost.area_metronome import MetronomeArea
    from hxhost.area_places import PlacesArea
    from hxhost.captureput import CapturePut
    from hxhost.area_preferences import PreferencesArea
    from hxhost.area_save import SaveArea
    from hxhost.area_settings import SettingsArea
    from hxhost.area_drag import DragArea
    from hxhost.area_several import SeveralArea
    from hxhost.area_tempo import TempoArea
    from hxhost.area_tone import ToneArea
    from hxhost.area_updates import UpdatesArea
    from hxhost.bringlooks import bring_art, bring_choices, bring_looks
    from hxhost.editor import module
    from hxhost.floorlooks import FloorLooks
    from hxhost.kept import Kept
    from hxhost.looksguard import LooksGuard
    from hxhost.preview import Preview
    from hxhost.previewdesk import PreviewDesk
    from hxhost.releases import release_of
    from hxhost.shelf import open_library
    from hxhost.tonekey import ToneKey
    from hxhost.tooldesk import ToolDesk
    from hxhost.toolpipe import FULL_PACE, ToolPipe
    from hxhost.userdefaults import UserDefaults
    choices, captures = files.choices, open_library(_editor_folder(data) / "HX Edit NAM" / "NAM Library", library)
    guard = LooksGuard(data, library / "floor-look.json" if library else None)
    if library is not None and bring_looks(choices, captures, library):
        guard.in_step()
    if library is not None:
        bring_art(library.parent)
        bring_choices(choices, library)
        try:
            bring_guitars(library.parent, _editor_folder(data) / "HX Edit NAM")
        except OSError as error:
            logging.getLogger(__name__).warning("the recorded guitars were not copied: %s", error)
        _use_training_tools(library.parent)
    # (the training scripts, fetched when the player asks: never into the program's own folder)
    for name, value in FULL_PACE.items():
        os.environ.setdefault(name, value)
    module("floor_send").BRIDGE_PACE = 1.0              # (for the time it names before a send)
    os.environ.setdefault("HX_EDIT_NAM_FIT_DIR", str(_editor_folder(data) / "HX Edit NAM" / "helix-lt-nam-fit"))
    looks = FloorLooks(jobs.transport, ToolPipe(jobs.transport), captures, choices, guard)
    jobs.work.unfinished.append(looks.unfinished)
    models = _Models(files)
    desk = ToolDesk(Fetched(data), choices, jobs.work)
    shelf = LibraryArea(jobs, captures, models, choices, data, looks, reads, desk)
    desk.still = looks.still
    desk.changed.append(shelf.tools_came)
    preview = Preview(lambda: shelf.session, jobs, data, shelf.lite_in_slot, shelf.slots_in, shelf.list_irs)
    key = ToneKey(data, library.parent if library else None)
    previews = PreviewDesk(preview, shelf.slot_users)
    tone = ToneArea(captures, shelf.floor, shelf.put, key.read, previews, desk.need)
    shelf.drawn.append(tone.changed)                    # (the Floor came or went, or its store was read)
    edit, save, kept, defaults = EditArea(), SaveArea(jobs.work), Kept(data / "replaced presets"), UserDefaults(choices)
    device = DeviceArea(facts)
    clip = ClipArea(edit)
    preferences = PreferencesArea(choices, shelf.show_gear, shelf.tools_changed, key, desk)
    levels = LevelsArea(captures, lambda: shelf.floor()[0], versions={"settings": choices.settings, "need": desk.need}, work=jobs.work,
                        put=CapturePut(shelf, edit.put_capture, previews), damaged=shelf.damaged)
    shelf.drawn.append(levels.looked)
    backups = FilesArea(jobs, models, facts, data, kept, shelf.presets_written, defaults)
    shelf.file_job = backups.beside
    return [edit, preferences, save, clip, DragArea(edit, clip), SeveralArea(edit), DefaultsArea(edit, defaults), EndsArea(),
            PlacesArea(kept, jobs, save.forget), AssignArea(), CommandArea(), GeqArea(), FavouritesArea(jobs, models, clip, choices, Kept(data / "replaced favourites")), SettingsArea(facts, choices), device,
            UpdatesArea(device.firmware, lambda: release_of(facts.firmware)), MetronomeArea(facts), TempoArea(), tone,
            levels, LooksArea(choices, looks.changed),
            backups, shelf, desk]


def _use_training_tools(folder: Path) -> None:
    """HX Edit Unbound's training Python, if it has a whole one that starts and ours is not there: it is used, not changed.
    (Else ours is offered.)"""
    from hxhost import versions
    from hxhost.editor import module
    tools = module("nam_tools")
    if tools.whole(folder / "train-venv") and not tools.whole(tools.venv()) and versions.TRAIN_PYTHON not in os.environ:
        versions.borrowed = os.environ[versions.TRAIN_PYTHON] = str(venv_python(folder / "train-venv"))


class _Models:
    """The catalog's models as they are now: another firmware brings other ones."""

    def __init__(self, files: Any):
        self._files = files

    def get(self, number: int) -> Any:
        return self._files.models.get(number)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._files.models, name)


def _editor_folder(data: Path) -> Path:
    """What the editor's own modules take for the user's Local AppData folder: they never write into HX Edit Unbound's."""
    return data / "editor"


def _transport(fake: Optional[Path]) -> Transport:
    if fake is None:
        if os.environ.get("HXU_NO_USB"):                 # (checks of the program: never a real Floor)
            raise OSError("USB is switched off by HXU_NO_USB")
        from hxhost.floorusb import usb_transport
        return usb_transport()
    from fakefloor.folder import read_folder
    return read_folder(fake).transport(Timing(purge=0.0, between=0.0, settle=0.0))


def main(arguments: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(description="The host of the standalone editor.")
    parser.add_argument("--hx-edit", type=Path, default=hx_edit_folder())
    parser.add_argument("--data", type=Path, default=data_home() / "HX Unbound Standalone")
    parser.add_argument("--fake", type=Path)
    parser.add_argument("--library", type=Path)
    asked = parser.parse_args(arguments)
    library = asked.library
    if library is None and asked.fake is None:
        library = data_home() / "HX Edit NAM" / "NAM Library"
    os.environ["LOCALAPPDATA"] = str(_editor_folder(asked.data).resolve())      # (before any of them is loaded)
    certificates()
    lines, out = _pipes()
    logging.basicConfig(stream=sys.stderr, level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    source = source_of(asked.data, asked.hx_edit)
    if (begun := begin(source, lines, Lines(out).send)) is None:
        return 2
    shown, lines = begun
    try:
        shown.choices.followed = tools = ToolsFolder(Fetched(asked.data).folder)
        tools(shown.choices.settings)
        transport = _transport(asked.fake)
    except (OSError, ValueError) as error:
        log.error("the editor cannot start: %s", error)
        Lines(out).send({"type": "problem", "text": NO_USB})
        return 2
    source.keep_later()
    if guide := guide_in(source.folder):
        Lines(out).send({"type": "guide", "path": guide})
    jobs = FloorJobs(transport)
    facts = FloorFacts(transport, jobs.tools, jobs.lock)
    serve(transport, shown, lines, out, areas=make_areas(jobs, facts, shown, asked.data, library, asked.fake is None), ask_firmware=facts.learn,
          work=jobs.work)
    return 0


def _pipes() -> tuple[TextIO, TextIO]:
    """The app's two pipes, as UTF-8. A print anywhere goes to the log, never between the lines. The programs the host starts
    get an empty input: on Windows one that has the app's pipe hangs at its start while the host waits for a line."""
    lines = open(os.dup(sys.stdin.fileno()), encoding="utf-8", errors="replace")
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, sys.stdin.fileno())
    os.close(nothing)
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    out = open(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", newline="\n")
    os.dup2(sys.stderr.fileno(), sys.stdout.fileno())
    sys.stdout = sys.stderr
    return lines, out


if __name__ == "__main__":
    code = main()
    sys.stderr.flush()
    os._exit(code)                                      # (a worker that still waits for a Floor does not hold it)
