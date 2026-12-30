"""The tools this program does not bring (toolfetch.py): the player is asked when they are needed first, sees how far they are and can stop
that, and what was asked for goes on by itself. What works in the background only looks whether they are there.

Asked, shown and stopped as the training tools are (versions.py): Download or Not now, and Not now asks again the next time."""
from __future__ import annotations

import logging
import secrets
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, Optional

from . import toolfetch
from .area import Area
from .choices import Choices
from .editor import module
from .errors import in_words
from .toolfetch import CONVERTER, FLOOR, Fetched, NotFetched, Stopped, megabytes
from .work import Work

log = logging.getLogger(__name__)
DOWNLOAD, NOT_NOW, AGAIN = "Download", "Not now", "Try again"
KEPT = "It is kept with this program's own files, and what you asked for goes on by itself then. File > Preferences can remove it again."
REFUSED = "No download. You are asked again the next time."
CANCELLED = "Download cancelled."
BUSY = "Something is being done that may need it. Try again when that is finished."
CLOSING = "What has come is dropped: the download begins anew next time."
UNUSED = "The download is there, but this program cannot use it. The editor's log says more."
UNKNOWN = "Something went wrong with the download. The editor's log says more."


def nothing() -> None:
    return None


def _named(names: Iterable[str]) -> str:
    return " and ".join(toolfetch.TOOLS[name].words for name in names)


def is_there(name: str, settings: dict) -> bool:
    """Whether they can be used, wherever they are from."""
    if name == FLOOR:
        return module("floor_send").tools_current(settings)
    return module("floor_lite_store").converter_path().is_file()


class NoDesk:
    """For an area without a desk: nobody is asked, and what is missing is said where it is used."""

    def __init__(self, settings: dict):
        self._settings = settings

    def there(self, name: str) -> bool:
        return is_there(name, self._settings)

    def need(self, *asked: Any) -> bool:
        return True


@dataclass
class _Want:
    names: tuple[str, ...]
    what: str
    then: Callable[[], None]
    instead: Callable[[], None]


@dataclass(eq=False)
class _Job:
    names: tuple[str, ...]
    text: str = ""
    stop: threading.Event = field(default_factory=threading.Event)


class ToolDesk(Area):
    """work: what a close asks about, and what a removal does not disturb. changed: called when tools came or went. moved(): the view() is another
    one, also while a download comes in. Both from any thread. still(do): round a removal, once what runs with the Floor tools has ended."""

    def __init__(self, fetched: Fetched, choices: Choices, work: Work):
        super().__init__()
        self._fetched, self._choices, self._work = fetched, choices, work
        self.changed: list[Callable[[], None]] = []
        self.moved: Callable[[], None] = nothing
        self.still: Callable[[Callable[[], None]], None] = lambda do: do()
        self.own = {"answer:tools": lambda page, value: self._answered(value)}
        self._lock = threading.RLock()
        self._wants: list[_Want] = []
        self._question: Optional[tuple[str, tuple]] = None      # (id, names): the open one
        self._job: Optional[_Job] = None
        fetched.sweep()

    # -- for the areas
    def there(self, name: str) -> bool:
        return is_there(name, self._choices.settings)

    def need(self, names: Iterable[str], what: str, then: Callable[[], None], instead: Callable[[], None] = nothing) -> bool:
        """True: all are there. False: the player is asked, and then() is called when they are, or instead() when they will not be; both on
        any thread. what: "Sending pictures", as the question begins."""
        want = _Want(tuple(names), what, then, instead)
        if not self._missing(want):
            return True
        with self._lock:
            self._wants.append(want)
            if self._job is None and self._question is None:
                self._ask(want)
        return False

    def _missing(self, want: _Want) -> tuple[str, ...]:
        return tuple(name for name in want.names if not self.there(name))

    # -- for the Preferences window
    def view(self) -> list[dict]:
        """from: "fetched", "own" (a folder that was chosen, given at the start or lies beside the program) or ""."""
        with self._lock:
            job = self._job
        found = []
        for name, tool in toolfetch.TOOLS.items():
            place, there = self._fetched.folder(name), self.there(name)
            used = self._used(name) if there else None
            origin = "" if not there else "fetched" if place and used and place in (used, *used.parents) else "own"
            found.append({"name": name, "words": tool.words[4:], "whose": tool.whose, "page": tool.page, "commit": tool.commit[:12], "size": megabytes(tool.load),
                          "from": origin, "path": str(used) if used else None, "removable": bool(place) or self._fetched.older(name),
                          "older": not there and self._older(name), "getting": job.text if job and name in job.names else ""})
        return found

    def _used(self, name: str) -> Any:
        if name == FLOOR:
            return module("floor_send").tools_root(self._choices.settings)
        return module("floor_lite_store").converter_path().resolve()

    def _older(self, name: str) -> bool:
        return self._fetched.older(name) or name == FLOOR and self._used(name) is not None

    def get(self, name: Any) -> None:
        with self._lock:
            if isinstance(name, str) and name in toolfetch.TOOLS and not self.there(name) and self._job is None:
                self._question = None                   # (its button is the yes)
                self._get((name,))

    def remove(self, name: Any) -> str:
        """Why not, or "". May take a while."""
        if not isinstance(name, str) or name not in toolfetch.TOOLS:
            return ""
        with self._lock:
            if self._job or self._work.busy:
                return BUSY
        try:
            self.still(lambda: self._fetched.remove(name))
        except OSError as error:
            log.warning("%s was not removed: %s", name, error)
            return f"Not removed: {in_words(error)}."
        finally:
            self._others()
        return ""

    def stop(self) -> None:
        with self._lock:
            job, self._job = self._job, None
            if job is None:
                return
            job.stop.set()
        self._tell("")
        self._give_up(CANCELLED)
        self.moved()

    def close(self) -> None:
        self.stop()

    # -- the question
    def _ask(self, want: _Want) -> None:
        missing = self._missing(want)
        tools = [toolfetch.TOOLS[name] for name in missing]
        which = " and ".join(f"{tool.words} from {tool.whose}" for tool in tools)
        newer = "a newer version of " if any(self._older(name) for name in missing) else ""
        self._send_question(missing, f"{want.what} needs {newer}{which} (GPL-3), about {megabytes(sum(tool.load for tool in tools))} MB from GitHub. "
                                     f"{'Get it?' if missing == (CONVERTER,) else 'Get them?'}", KEPT, DOWNLOAD)

    def _send_question(self, names: tuple, text: str, detail: str, button: str) -> None:
        with self._lock:
            self._question = f"tools:{secrets.token_hex(8)}", names
            self.send({"type": "ask", "id": self._question[0], "title": "Tools of another project", "text": text, "detail": detail,
                       "buttons": [button, NOT_NOW], "cancel": 1})

    def _answered(self, value: dict) -> None:
        with self._lock:
            if self._question is None or value.get("id") != self._question[0]:
                return
            (_, names), self._question = self._question, None
            if value.get("button") == 0 and self._job is None:
                self._get(names)
                return
        self._give_up(REFUSED)

    def _give_up(self, words: str) -> None:
        with self._lock:
            wants, self._wants = self._wants, []
        self.say(words)
        self._each([want.instead for want in wants])

    # -- the fetch
    def _get(self, names: tuple) -> None:
        self._job = job = _Job(names)
        self._work.follow(lambda: self._job is job, f"The download of {_named(names)} is not finished.", CLOSING, self.stop)
        threading.Thread(target=self._run, args=(job,), name="tools", daemon=True).start()

    def _run(self, job: _Job) -> None:
        why = ""
        try:
            for name in job.names:
                self._far(job, name, 0)
                if not self.there(name):
                    self._fetched.fetch(name, job.stop.is_set, lambda size, name=name: self._far(job, name, size))
        except Stopped:
            return                                      # (stop() has said it)
        except NotFetched as error:
            why = str(error)
        except Exception:
            log.exception("the tools were not fetched")
            why = UNKNOWN
        with self._lock:
            if self._job is not job:
                return
            self._others(tell=False)
            self._job = None
        self._tell("")
        if not why and (unused := [name for name in job.names if not self.there(name)]):
            log.error("fetched, but not used: %s", unused)          # (asking again would not help)
            self._give_up(UNUSED)
        elif why:
            self._send_question(job.names, why, "Nothing was kept of it.", AGAIN)
        else:
            self.say(f"Downloaded: {_named(job.names)}.")
            self._go_on()
        self._each([*self.changed, self.moved])

    def _go_on(self) -> None:
        with self._lock:
            ready = [want for want in self._wants if not self._missing(want)]
            self._wants = [want for want in self._wants if want not in ready]
            if self._wants:
                self._ask(self._wants[0])
        if not self._work.closing:
            self._each([want.then for want in ready])

    def _far(self, job: _Job, name: str, size: int) -> None:
        tool = toolfetch.TOOLS[name]
        text = f"Downloading {tool.words}: {size / 1e6:.0f} of about {megabytes(tool.load)} MB"
        with self._lock:
            if self._job is not job or text == job.text:
                return
            job.text = text
            self._tell(text)
        self.moved()

    def _tell(self, text: str) -> None:
        self.send({"type": "fetching", "text": text})

    # --
    def _others(self, tell: bool = True) -> None:
        """Tools came or went: the folders in use follow."""
        self._choices.followed(self._choices.settings)
        if tell:
            self._each([*self.changed, self.moved])

    @staticmethod
    def _each(calls: Iterable[Callable[[], None]]) -> None:
        for call in list(calls):
            try:
                call()
            except Exception:
                log.exception("after the tools")
