"""The other versions of a capture: made on this PC (NAM Pedal, Lite 16, Lite 14), heard there beside the original, and which one
drags use. The work is done by parts/versionmaker.py and pairjob.py, in processes of their own; nam_tools gets what they need."""
from __future__ import annotations

import logging
import os
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Optional

from . import platforms
from .editor import module
from .errors import in_words
from .toolfetch import CONVERTER
from .words import said_at
from .work import Work

log = logging.getLogger(__name__)
FIT_STEPS = 400                                         # nam_pedal.py's
QUALITY = {"same": ": it sounds the same as the original.", "different": ", but it may sound different from the original. Hear both before using it."}

MAKING = ("Another version of a capture is being made.", "It is dropped: make it again later.")                 # (asked about at a close)
GETTING = ("The training tools are being downloaded.", "What has come is dropped: the download begins anew next time.")

GIT = ("Git is missing on this PC: the training tools are fetched with it. Install " + ("Git for Windows (git-scm.com)" if platforms.WINDOWS else "git")
       + ", then close this program, start it again and try again.")
TOO_NEW = "The training tools do not fit the Python this program brings. They need another version of the program; all else works without them."
BROKEN = ("The training tools on this PC do not start. Choose Remove the training tools where a version is made, then try again: they are "
          "downloaded anew.")
THEIRS = ("The training tools that HX Edit Unbound downloaded do not start, so they are not used any more. Try again: this "
          "program downloads its own.")
TRAIN_PYTHON = "HX_EDIT_NAM_TRAIN_PYTHON"
borrowed: Optional[str] = None                          # HX Edit Unbound's training Python, where the start took it (main.py)


def _drop_borrowed() -> bool:
    """Whether the training Python that did not start is the borrowed one. It counts no more then."""
    tools = module("nam_tools")
    if not borrowed or os.environ.get(TRAIN_PYTHON) not in (borrowed, None) or tools.whole(tools.venv()):
        return False
    os.environ.pop(TRAIN_PYTHON, None)
    return True


def plain(state: dict) -> dict:
    """What a job tells, its error in words for a PC that has only this program: a missing Python is told by its `reason`."""
    error = str(state.get("error") or "")
    said = (GIT if error.startswith("Git was not found") else TOO_NEW if error.startswith("PyTorch has no package") else
            (THEIRS if _drop_borrowed() else BROKEN) if state.get("reason") == module("versionjob").NO_PYTHON else "")
    return {**state, "error": said, **({"text": said} if "text" in state else {})} if said else said_at(state, "error", "text")


class Versions:
    """All of it runs on one thread, the one later() leads to. say(text): the status line; the page then gets view(). firmware():
    the Floor's floor_firmware.FloorFirmware, or None. show(): the page gets view(), the line stays. settings: ours. work: what a close asks
    about. need: ToolDesk's, for the converter that the making and the rendering use. jobs and player: stand-ins for tests, by name.
    records: whether a guitar can be recorded on the Levels page."""

    def __init__(self, library: Any, firmware: Callable[[], Any], say: Callable[[str], None], later: Callable[..., None],
                 jobs: Optional[dict] = None, player: Any = None, settings: Optional[dict] = None,
                 work: Optional[Work] = None, show: Callable[[], None] = lambda: None, need: Callable[..., bool] = lambda *asked: True,
                 records: bool = True):
        self._library, self._firmware, self._say, self._later = library, firmware, say, later
        self._made_by, self._player, self._settings = jobs or {}, player, settings or {}
        self._work, self._need, self._records = work or Work(), need, records
        self._maker = module("versionmaker").VersionMaker(library, SimpleNamespace(
            converter=self._converter, plan=self._plan, for_gear=module("nam_optimize").version_for, label=self._name,
            quality=lambda error: QUALITY.get(module("nam_library").version_quality(error), ".")), later, say, show, explain=plain)
        self._heard: Optional[dict] = None              # the pair played last
        self._tools: Optional[dict] = None              # an offer to download the training tools, or the download
        self._then: Optional[tuple] = None              # what was asked for when they were missing
        self._offers = 0
        self._render: Any = None
        self._download: Any = None
        self._asked_about: set = set()                  # the jobs whose end has not been dealt with
        self.asks = {"versionDefault": self._default, "versionRemove": self._remove, "optimize": self._optimize, "listen": self._listen}
        self.orders = {"optimizeCancel": self._maker.cancel, "listenStop": self._stop, "toolsDownload": self._get_tools,
                       "toolsCancel": lambda: self._download and self._download.cancel(), "toolsDismiss": self._dismiss,
                       "toolsRemove": self._remove_tools}

    @property
    def busy(self) -> bool:
        return any((self._maker.busy, self._render, self._download))

    def view(self) -> dict:
        facts, firmware = module("floor_firmware"), self._firmware()
        loads = {name: getattr(firmware, name) for name in ("nam_load", "pedal_load", "lite16_load", "lite14_load")} if firmware else {}
        blocks = {name: facts.lite_store_status(firmware, version)[0] == "ready" for name, version in
                  (("pedal_block", "pedal"), ("lite16_block", "light16"), ("lite14_block", "light14"))}
        return {"optimize": self._maker.state(), "listen": self._heard, "listen_source": (self._source() or {}).get("name", ""), "light": None,
                "can_train": False, "can_optimize": True, "tools": {**self._tools_there(), **(self._tools or {})},
                **blocks, **loads, **module("capture_facts").full_loads(firmware)}

    def close(self) -> None:
        for job in (self._maker, self._render, self._download):
            if job:
                job.cancel()
        if self._player:
            self._player.stop()

    def _follow(self, job: Any, words: tuple) -> None:
        """A close asks about the job, stops it, and waits until its end has been dealt with here."""
        self._asked_about.add(job)

        def runs() -> bool:
            there = job in self._asked_about
            if there and self._work.closing:            # (again and again: a stop between two of its processes misses the next)
                job.cancel()
            return there
        self._work.follow(runs, *words, job.cancel)

    # -- which one, and away with one
    def _default(self, identity: str, version: str) -> None:
        facts, firmware = module("floor_firmware"), self._firmware()
        self._library.set_default(identity, version)
        plays = version == "original" or facts.lite_store_status(firmware, version)[0] == "ready"
        self._say(module("capture_facts").default_version_words(version, facts.lite_store(firmware), plays, facts.store_shown(firmware, self._settings)))

    def _remove(self, identity: str, version: str) -> None:
        if self._heard and self._heard["id"] == identity and not self._render:
            self._stop()
            self._heard = None
        if self._library.remove_version(identity, version):
            self._say("Removed the version. The original capture is kept.")

    # -- made on this PC
    def _optimize(self, identity: str, version: str) -> None:
        maker, entry = self._maker, self._library.entries()[identity]
        fits = entry.get("canTrain", True) and (version != "pedal" or module("nam_optimize").version_for(entry.get("gear", "")))
        if maker.busy or fits and not self._ready_for("optimize", identity, version):        # (what does not fit, the maker says)
            return
        if maker.start(identity, version):
            def runs() -> bool:
                if maker.busy and self._work.closing:
                    self._later(maker.cancel)           # (behind a result that is being kept)
                return maker.busy
            self._work.follow(runs, *MAKING, lambda: self._later(maker.cancel))

    def _plan(self, version: str, converter: Path) -> SimpleNamespace:
        make, jobs = module("nam_optimize"), module("versionjob")
        layers, steps = (make.LAYER_VERSIONS[version][0], make.LIGHT_STEPS) if version != "pedal" else (0, FIT_STEPS)
        script = make.light_trainer(converter) if layers else make.fitter_path(converter)
        return SimpleNamespace(job=self._made_by.get("make") or (jobs.LightJob if layers else jobs.OptimizeJob), script=script, layers=layers,
                               steps=steps, suffix=".nam" if layers else ".wav", mark=make.converter_id(script))

    # -- heard on this PC
    def _listen(self, identity: str, which: str) -> None:
        library, pair = module("nam_library"), module("nam_ab")
        entry = self._library.entries()[identity]
        kept = [key for key in library.VERSIONS if key in (entry.get("versions") or {})]
        last = self._heard["key"] if self._heard and self._heard["id"] == identity and self._heard["key"] in kept else None
        version = which if which in kept else (last or (kept[0] if kept else None)) if which == "original" else None
        if version is None or not entry.get("canTrain"):
            self._say("This capture has no other version to compare yet. Make one first.")
            return
        file = "original" if which == "original" else "pedal"           # (the pair's two files)
        if self._render:
            if self._heard["id"] == identity and self._heard["key"] == version:
                self._heard["which"] = file
            return
        if not self._ready_for("listen", identity, which):
            return
        source = self._source()
        if source is None:
            self._say("Listen needs a guitar to play through both: " + "record yours on the Levels page, or " * self._records
                      + "put NAM's v3 input file in Downloads.")
            return
        capture, made = self._library.original_path(identity), self._library.version_path(identity, version)
        renders, key = pair.Renders(pair.RENDERS), pair.cache_key(source, capture, made)
        self._heard = {"id": identity, "key": version, "label": self._name(version) + " version", "which": file, "running": False,
                       "match": renders.lookup(key), "source": source["name"], "error": None, "playing": None}
        if self._heard["match"]:
            self._play()
            return
        self._heard["running"] = True
        fitter = module("nam_optimize").fitter_path(self._converter())
        spec = {"fitter": str(fitter), "capture": str(capture), "version": str(made), "source": source["path"],
                **{part: source[part] for part in ("start", "seconds", "peak")}}
        self._render = (self._made_by.get("render") or module("pairjob").PairJob)(
            renders.folder, key, spec, lambda state: self._later(self._rendered, state), renders.lookup, module("versionjob").training_python,
            pair.RENDERER)
        self._say(f"Rendering {source['name']} through both (about 10 seconds)…")

    def _rendered(self, state: dict) -> None:
        state = plain(state)
        self._render, self._heard["running"] = None, False
        if "error" in state:
            self._heard["error"] = None if state.get("cancelled") else state["error"]
            self._say("Cancelled." if state.get("cancelled") else f"Listen failed: {state['error']}")
        else:
            pair = module("nam_ab")
            pair.Renders(pair.RENDERS).prune()
            self._heard["match"] = state["match"]
            self._play()

    def _play(self) -> None:
        heard, pair = self._heard, module("nam_ab")
        try:
            self._player = self._player or pair.Player()
            self._player.play(pair.Renders(pair.RENDERS).path(heard["match"]["key"], heard["which"]))
            heard["playing"] = heard["which"]
            self._say(f"Playing the {'original' if heard['which'] == 'original' else heard['label']} on this PC ({heard['source']}).")
        except (OSError, RuntimeError, ImportError) as error:
            heard["playing"] = None
            self._say(f"Could not play on this PC: {in_words(error)}.")

    def _stop(self) -> None:
        if self._render:
            self._render.cancel()
        if self._player:
            self._player.stop()
        if self._heard:
            self._heard["playing"] = None
        self._say("Stopped.")

    # -- the training tools: downloaded only when the user says so
    def _ready_for(self, *asked: str) -> bool:
        if not self._need((CONVERTER,), "Making and hearing other versions of a capture", lambda: self._later(self.asks[asked[0]], *asked[1:])):
            return False
        if self._tools_there()["ready"]:
            return True
        self._then = asked
        if self._download is None:
            self._offers += 1
            self._tools = {"ask": {"do": asked[0], "id": asked[1], "key": asked[2], "n": self._offers}}
        self._say("Making other versions and hearing them needs a one-time download of the training tools.")
        return False

    def _tools_there(self) -> dict:
        try:
            return module("nam_tools").view(self._converter())
        except OSError:
            return {"ready": False, "scripts": False, "python": "missing", "removable": False}

    def _get_tools(self) -> None:
        if self._download is None:
            self._tools = {"running": True, "text": "Starting the download"}
            job = self._made_by.get("tools") or module("nam_tools").ToolsJob
            self._download = job(self._converter(), lambda state: self._later(self._got_tools, state))
            self._follow(self._download, GETTING)
            self._say("Downloading the training tools (a few minutes)…")

    def _got_tools(self, state: dict) -> None:
        state = plain(state)
        self._tools = dict(state)
        if state.get("running"):
            self._say(state.get("text") or "")
            return
        self._asked_about.discard(self._download)
        self._download, then, self._then = None, self._then, None
        if "error" in state:
            self._say(state["error"])
            return
        self._tools = None
        self._say("The training tools are ready.")
        if then and not self._work.closing and then[1] in self._library.entries():
            self.asks[then[0]](*then[1:])

    def _dismiss(self) -> None:
        if self._download is None:
            self._tools = self._then = None
            self._say("No download. Making a version asks again next time.")

    def _remove_tools(self) -> None:
        if not self.busy:
            module("nam_tools").remove()
            self._say("Removed the training tools. Making a version downloads them again.")

    # --
    def _name(self, version: str) -> str:
        library = module("nam_library")
        return library.STORE_NAMES[version] if module("floor_firmware").lite_store(self._firmware()) else library.VERSIONS[version][0]

    @staticmethod
    def _source() -> Optional[dict]:
        return module("nam_ab").pick_source()

    @staticmethod
    def _converter() -> Path:
        return module("floor_lite_store").converter_path()
