"""Run one training or fitting program for one capture, report how it goes, and allow cancelling it."""

from __future__ import annotations

import atexit
import logging
import math
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

NO_WINDOW: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)
MISSING = "This needs a Python with torch, scipy and neural-amp-modeler, and none was found on this computer."
NO_PYTHON = "no_python"
"""The ``reason`` of the last report when no usable Python was found. Other reasons: cancelled, no_script, no_output, failed."""
PYTHON_VARIABLE = "HX_EDIT_NAM_TRAIN_PYTHON"
PROBE_SECONDS = 180

# Exit 0 only if torch and scipy load and `nam` is a package. It is looked up, not imported. The current folder is taken
# off the path first so that a folder that happens to be called "nam" there does not count.
_PROBE = (
    "import sys; sys.path = [p for p in sys.path if p]; import importlib.util, scipy, torch; "
    "spec = importlib.util.find_spec('nam'); sys.exit(0 if spec and spec.submodule_search_locations is not None else 1)"
)
_IMPORT = "import sys; sys.path = [p for p in sys.path if p]; import importlib; [importlib.import_module(n) for n in sys.argv[1:]]"
_NUMBER = r"([-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?)"
_log = logging.getLogger(__name__)


# --- a process together with everything it starts --------------------------------------------------------------------

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    class _BasicLimits(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64), ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t), ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD), ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimits), ("IoInfo", ctypes.c_uint64 * 6), ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _ntdll = ctypes.WinDLL("ntdll")
    _kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    _kernel.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    _kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    _kernel.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel.OpenProcess.restype = wintypes.HANDLE
    _kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    _ntdll.NtResumeProcess.argtypes = [wintypes.HANDLE]

    _SUSPENDED = 0x00000004
    _KILL_ON_CLOSE = 0x00002000
    _EXTENDED_LIMITS = 9
    _PROCESS_ACCESS = 0x0001 | 0x0100 | 0x0800  # terminate, set quota, suspend and resume


def _family(leader: int) -> set[int]:
    """POSIX: the processes in the group ``leader`` leads and everything started by them, whatever group it is in now.

    Read from ``ps``, which Linux and macOS both have. Empty if it cannot be asked: the group alone is stopped then.
    """
    try:
        listing = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid="], capture_output=True, text=True, timeout=10).stdout
        rows = [tuple(map(int, line.split())) for line in listing.splitlines() if line.strip()]
        found = {pid for pid, _, group in rows if group == leader}
        while more := {pid for pid, parent, _ in rows if parent in found} - found:
            found |= more
    except (OSError, ValueError, subprocess.SubprocessError):
        _log.warning("the processes could not be listed", exc_info=True)
        return set()
    return found - {0, 1, os.getpid()}


def _send(send: Callable[[int, int], None], target: int, number: int) -> bool:
    """``os.kill`` or ``os.killpg``; False if there is nothing left there to send to."""
    try:
        send(target, number)
    except (ProcessLookupError, PermissionError):
        return False
    return True


def _stop_posix(leader: int) -> None:
    """Kill the group of ``leader`` and its descendants. All are held still first, so none can start more meanwhile."""
    if not _send(os.killpg, leader, signal.SIGSTOP):
        return  # the group is empty; a process that left it can no longer be traced to it
    held: set[int] = set()
    try:
        while new := _family(leader) - held:
            for pid in new:
                _send(os.kill, pid, signal.SIGSTOP)
            held |= new
    finally:
        for pid in held:
            _send(os.kill, pid, signal.SIGKILL)
        _send(os.killpg, leader, signal.SIGKILL)


class ProcessTree:
    """A child process without a window whose own children can be stopped with it. ``kill`` is safe from any thread.

    On Windows the child starts suspended, is put in a job object and only then runs, so nothing it starts can slip out.
    The job also takes the tree down if this program ends. Elsewhere the child leads a process group of its own, and
    trees still running when the program ends are stopped then; not so if the program itself is killed.
    """

    def __init__(self, argv: list[str], **options) -> None:
        self._lock = threading.Lock()
        self._job = None
        self._closed = False
        if os.name != "nt":
            self.process = subprocess.Popen(argv, start_new_session=True, **options)
            _running.add(self)
            return
        self.process = subprocess.Popen(argv, creationflags=NO_WINDOW | _SUSPENDED, **options)
        try:
            self._enclose()
        except BaseException:
            self.process.kill()
            self.process.wait()
            if self.process.stdout:
                self.process.stdout.close()
            self.close()
            raise

    def _enclose(self) -> None:
        """Windows: create the job, move the suspended child into it and let it run."""
        self._job = _kernel.CreateJobObjectW(None, None)
        if not self._job:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = _ExtendedLimits()
        limits.BasicLimitInformation.LimitFlags = _KILL_ON_CLOSE
        if not _kernel.SetInformationJobObject(self._job, _EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits)):
            raise ctypes.WinError(ctypes.get_last_error())
        handle = _kernel.OpenProcess(_PROCESS_ACCESS, False, self.process.pid)
        if not handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not _kernel.AssignProcessToJobObject(self._job, handle):
                raise ctypes.WinError(ctypes.get_last_error())
            if _ntdll.NtResumeProcess(handle) != 0:
                raise OSError("the new process could not be resumed")
        finally:
            _kernel.CloseHandle(handle)

    def kill(self) -> None:
        """Stop the child and everything it started. Also right when the child itself is already gone."""
        with self._lock:
            if self._closed:
                return
            if os.name == "nt":
                _kernel.TerminateJobObject(self._job, 1)
            else:
                _stop_posix(self.process.pid)

    def lines(self) -> Iterator[str]:
        """What the child prints, as it comes. It ends when the child does: processes it left behind are stopped then,
        as they would hold the pipe open. Afterwards ``process.returncode`` is set and nothing of the tree runs.
        """

        def sweep() -> None:
            self.process.wait()
            self.kill()

        sweeper = threading.Thread(target=sweep, name="process-sweeper", daemon=True)
        try:
            sweeper.start()
            with self.process.stdout as output:
                yield from output
        finally:
            self.kill()
            self.process.wait()
            if sweeper.ident:
                sweeper.join()
            self.close()

    def close(self) -> None:
        """Let go of the job; later ``kill`` calls do nothing."""
        with self._lock:
            if self._job:
                _kernel.CloseHandle(self._job)
                self._job = None
            self._closed = True
        _running.discard(self)


_running: set[ProcessTree] = set()  # POSIX only: what the end of this program has to stop


@atexit.register
def _stop_the_rest() -> None:
    for tree in list(_running):
        tree.kill()


# --- finding a Python ------------------------------------------------------------------------------------------------

def _downloaded_python() -> str | os.PathLike | None:
    """The Python of the program's own training tools, if that part is there."""
    try:
        import nam_tools

        return nam_tools.venv_python()
    except Exception:
        _log.debug("the training tools gave no Python", exc_info=True)
        return None


def python_candidates(script: str | os.PathLike) -> list[str]:
    """Pythons worth asking, best first; only files that exist, each once.

    The checkout of a script is its folder, or the one above when it lies in ``tools``. A packaged program is not a
    Python, so its own executable is left out: running it would start the program again.
    """
    folder = Path(script).absolute().parent
    checkout = folder.parent if folder.name == "tools" else folder
    own = None if getattr(sys, "frozen", False) else sys.executable
    venv = checkout / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    found: dict[str, str] = {}
    for candidate in (os.environ.get(PYTHON_VARIABLE), _downloaded_python(), venv, own):
        if candidate and os.path.isfile(candidate):
            path = os.fspath(candidate)
            found.setdefault(os.path.normcase(os.path.abspath(path)), path)
    return list(found.values())


def _succeeds(argv: list[str], seconds: float, stop: threading.Event) -> bool:
    """Run a silent question to its exit status, giving up after ``seconds`` or when ``stop`` is set."""
    quiet = subprocess.DEVNULL
    try:
        tree = ProcessTree(argv, stdin=quiet, stdout=quiet, stderr=quiet)
    except OSError:
        return False
    deadline = time.monotonic() + seconds
    try:
        while tree.process.poll() is None and time.monotonic() < deadline and not stop.wait(0.05):
            pass
        return tree.process.poll() == 0
    finally:
        tree.kill()
        tree.process.wait()
        tree.close()


def training_python(script: str | os.PathLike, *, stop: threading.Event | None = None) -> str | None:
    """The first candidate that has torch, scipy and nam, or None. Setting ``stop`` ends the search early with None."""
    stop = stop or threading.Event()
    for python in python_candidates(script):
        if stop.is_set():
            break
        if _succeeds([python, "-c", _PROBE], PROBE_SECONDS, stop):
            return python
    return None


_answers: dict[tuple[tuple[str, ...], tuple[str, ...]], str | None] = {}


def python_with(modules: Iterable[str], candidates: Iterable[str | os.PathLike], timeout: float = 60) -> str | None:
    """The first candidate that can import all of ``modules``, or None. The answer is remembered, a None too."""
    question = (tuple(modules), tuple(os.fspath(candidate) for candidate in candidates))
    if question not in _answers:
        names, pythons = question
        never = threading.Event()
        _answers[question] = next((p for p in pythons if _succeeds([p, "-c", _IMPORT, *names], timeout, never)), None)
    return _answers[question]


# --- jobs ------------------------------------------------------------------------------------------------------------

def _fraction(text: str, percent: bool = False) -> float | None:
    """A number from a printed line, or None when it is too large to be one."""
    value = float(text) / (100 if percent else 1)
    return value if math.isfinite(value) else None


def _without_folder(text: str, path: Path) -> str:
    """``text`` with the folder of ``path`` removed, however the slashes and the case were printed."""
    folders = {os.path.dirname(os.fspath(path)), os.path.dirname(os.path.abspath(path)), os.path.dirname(os.path.realpath(path))}
    for folder in sorted(folders, key=len, reverse=True):
        parts = [re.escape(part) for part in re.split(r"[\\/]+", folder)]
        if not any(parts) or folder == ".":
            continue
        # One or more slashes between the parts: a path shown with repr() has its backslashes doubled.
        pattern = r"[\\/]+".join(parts) + r"[\\/]+"
        text = re.sub(pattern, "", text, flags=re.IGNORECASE if os.name == "nt" else 0)
    return text


class _Job:
    """One program run in its own thread. All reports come from that thread, and exactly one of them is the last.

    ``cancel`` only marks the job and stops the processes; the thread notices and says so. A cancel that arrives before
    the outcome is settled wins, even if the program had just finished; one that arrives later does nothing.
    """

    def __init__(self, script: str | os.PathLike, capture: str | os.PathLike, output: str | os.PathLike, layers: int,
                 steps: int, on_event: Callable[[dict], None], *,
                 find_python: Callable[[Path], str | None] | None = None) -> None:
        self._script, self._capture, self._output = Path(script), Path(capture), Path(output)
        self._layers = layers
        self._listener = on_event
        self._find_python = find_python
        self._known: dict = {"layers": layers, "step": 0, "steps": steps}
        self._lock = threading.Lock()
        self._cancelled = threading.Event()
        self._settled = False
        self._tree: ProcessTree | None = None
        self._thread = threading.Thread(target=self._work, name="version-job", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        """Stop the job. Any thread, any time, any number of times."""
        with self._lock:
            if self._settled:
                return
            self._cancelled.set()
            if self._tree:
                self._tree.kill()

    def _arguments(self) -> list[str]:
        """What follows the script on the command line."""
        raise NotImplementedError

    def _read(self, line: str) -> dict:
        """The state values one printed line carries; empty when it says nothing of interest."""
        raise NotImplementedError

    def _work(self) -> None:
        try:
            problem = self._run()
        except Exception as error:
            _log.exception("the job broke down")
            problem = ("failed", f"The program could not be run: {_without_folder(str(error), self._capture)}")
        with self._lock:
            self._settled = True
            cancelled = self._cancelled.is_set()
        state = {key: value for key, value in self._known.items() if key != "best"}
        if cancelled:
            problem = ("cancelled", "Cancelled.")
        if problem:
            state.update(reason=problem[0], error=problem[1], cancelled=cancelled)
        else:
            state["done"] = True
        self._report(state)

    def _report(self, state: dict) -> None:
        try:
            self._listener(state)
        except Exception:
            _log.exception("the listener of a job failed")

    def _run(self) -> tuple[str, str] | None:
        """Do the work. Returns None on success, else reason and text (ignored when cancelled)."""
        cancelled = ("cancelled", "")
        if self._cancelled.is_set():
            return cancelled
        if not self._script.is_file():
            return "no_script", f"The script needed for this was not found: {self._script.name}"
        if self._find_python:
            python = self._find_python(self._script)
        else:
            python = training_python(self._script, stop=self._cancelled)
        if self._cancelled.is_set():
            return cancelled
        if not python:
            return NO_PYTHON, MISSING
        status, words = self._execute([os.fspath(python), "-u", os.fspath(self._script), *self._arguments()])
        if status is None:
            return cancelled
        words = _without_folder(words, self._capture)
        if status != 0:
            return "failed", f"The program stopped: {words}" if words else f"The program stopped with status {status} and said nothing."
        if not self._output.is_file():
            said = f" Its last words: {words}" if words else ""
            return "no_output", f"The program ended without writing its file.{said}"
        return None

    def _execute(self, argv: list[str]) -> tuple[int | None, str]:
        """Run the program and report what it prints. Returns exit status (None if never started) and its last words."""
        environment = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
        with self._lock:  # a cancel waits here until there is something to kill
            if self._cancelled.is_set():
                return None, ""
            tree = self._tree = ProcessTree(
                argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                env=environment, encoding="utf-8", errors="replace",
            )

        words = ""
        lines = tree.lines()
        try:
            for line in lines:
                words = line.strip() or words
                news = self._read(line.strip())
                if news and not self._cancelled.is_set():
                    self._known.update(news)
                    self._report(dict(self._known))
        finally:
            lines.close()
        return tree.process.returncode, words


class LightJob(_Job):
    """A version with fewer layers, trained by nam_refine."""

    def _arguments(self) -> list[str]:
        return [os.fspath(self._capture), "-o", os.fspath(self._output), "--layers", str(self._layers),
                "--steps", str(self._known["steps"])]

    def _read(self, line: str) -> dict:
        if match := re.search(rf"step (\d+)/(\d+): held-out ESR {_NUMBER} \(best {_NUMBER}\)", line):
            news = {"step": int(match[1]), "steps": int(match[2])}
            if (best := _fraction(match[4])) is not None:
                news["best"] = best
            return news
        if match := re.search(rf"the full Lite: held-out ESR {_NUMBER}", line):
            before = _fraction(match[1])
            return {} if before is None else {"before": before}
        if line.startswith("[+] ") and (match := re.search(rf"error against the teacher (?:{_NUMBER}% -> )?{_NUMBER}%", line)):
            values = {"before": match[1], "after": match[2]}
            return {key: value for key, text in values.items() if text and (value := _fraction(text, percent=True)) is not None}
        return {}


class OptimizeJob(_Job):
    """A version of a pedal capture, fitted by nam_pedal and checked afterwards."""

    def _arguments(self) -> list[str]:
        return [os.fspath(self._capture), "-o", os.fspath(self._output), "--check", "-v"]

    def _read(self, line: str) -> dict:
        if match := re.search(rf"step (\d+)/(\d+): weighted error {_NUMBER}", line):
            news = {"step": int(match[1]), "steps": int(match[2])}
            if (error := _fraction(match[3])) is not None:
                news["best"] = min(error, self._known.get("best", error))
            return news
        if match := re.search(rf"held-out ESR {_NUMBER}%, pre-emphasis", line):
            esr = _fraction(match[1], percent=True)
            return {} if esr is None else {"esr": esr}
        return {}
