"""The pipe through which the Floor tools (floor_look.py, a process of their own) share our link.

They look for the pipe HX Edit's link bridge makes, or for the socket HXU_LINK_PIPE names, and send and take one frame a message on a stream of their own:
from host address 0x10F0..0x10F3 to 0x03F1, HX Unbound's second editor port. ToolPipe makes the same pipe, or away from
Windows a socket of its own, and passes the frames on, so the tools run as they are, with HX_LINK=pipe. One client at a time.

The tools would pause after each write, so that an editor's requests get their turn. Told not to (FULL_PACE), they send
without a rest; ToolPipe rests for them, as long as each request took, but only while our own editor asks the Floor.
"""
from __future__ import annotations

import ctypes
import logging
import os
import queue
import select
import shutil
import socket
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional

from . import wire
from .errors import LinkLost
from .transport import StreamTransport

log = logging.getLogger(__name__)

PIPE = r"\\.\pipe\hx-unbound-floor-link"
HOSTS = range(0x10F0, 0x10F4)
TOOL_PORT = 0x03F1
STEP = 0.1                      # s between looks at whether to stop
MOST_FRAME = 4096
FULL_PACE = {"HX_LINK_PACE": "1"}   # for the tools' environment
CHECK = "helix-floor/floor/auto/floor_check.py"     # tools with it have the Floor check each piece itself
CHECKED_RATE = 1.0e5                # bytes/s of a whole send with it: 73 MB in about 12 min
READ_BACK_RATE = 73.0e6 / 2361      # and without it, when each piece is read back
IN_USE = 2.0                    # s after a request of our own in which more may come: the tool's take half the time
LONGEST_REST = 0.5              # s
FIRST_INSTANCE, NO_REMOTE = 0x00080000, 0x00000008
SOCKET = "HXU_LINK_PIPE"            # the tools' own name for the pipe: a path in it is a Unix socket to them
MOST_PATH = 100                     # bytes of a socket's path that every system takes


@dataclass
class _Open:
    """A stream the client has open, as its last frame left it."""
    seq: int
    window: int


class _Rest:
    """How long the tool's next request waits: as long as the last one took, while the editor is in use."""

    def __init__(self) -> None:
        self._asked: float | None = None                # when the request began that has no answer yet
        self._until = 0.0

    def before(self, own: float) -> float:
        """Seconds to wait before a part of a request goes on. own: when a request of the editor's own was last under way."""
        now = time.monotonic()
        return max(0.0, self._until - now) if self._asked is None and now - own < IN_USE else 0.0

    def sent(self) -> None:
        self._asked = self._asked or time.monotonic()

    def answered(self) -> None:
        if self._asked is not None:
            now = time.monotonic()
            self._until, self._asked = now + min(now - self._asked, LONGEST_REST), None


class _WindowsPipe:
    """The named pipe. Raises OSError when it exists already: HX Edit Unbound runs with its link bridge."""

    def __init__(self, name: str):
        import _winapi
        from multiprocessing.connection import PipeConnection
        self.client = PipeConnection(_winapi.CreateNamedPipe(
            name, _winapi.PIPE_ACCESS_DUPLEX | _winapi.FILE_FLAG_OVERLAPPED | FIRST_INSTANCE,
            _winapi.PIPE_TYPE_MESSAGE | _winapi.PIPE_READMODE_MESSAGE | _winapi.PIPE_WAIT | NO_REMOTE,
            1, 1 << 16, 1 << 16, 0, _winapi.NULL))

    def wait_for_client(self, stop: threading.Event) -> bool:
        import _winapi
        while not stop.is_set():
            try:
                waiting = _winapi.ConnectNamedPipe(self.client.fileno(), overlapped=True)
            except OSError as error:
                if error.winerror != _winapi.ERROR_NO_DATA:     # a client that came and went at once
                    raise
                self.let_go()
                continue
            while _winapi.WaitForSingleObject(waiting.event, int(STEP * 1000)) != _winapi.WAIT_OBJECT_0:
                if stop.is_set():
                    waiting.cancel()
                    waiting.GetOverlappedResult(True)
                    return False
            waiting.GetOverlappedResult(True)
            return True
        return False

    def let_go(self) -> None:
        ctypes.windll.kernel32.DisconnectNamedPipe(ctypes.c_void_p(self.client.fileno()))

    def close(self) -> None:
        self.client.close()


class _Socket:
    """A Unix socket, one message a frame as multiprocessing sends it. Without a name it is in a new folder only the user can enter, and
    the environment has its path, for the tools started from now on."""

    def __init__(self, name: Optional[str]):
        self.client: Any = None
        self._folder = None if name else _private_folder()
        self._path = name or os.path.join(self._folder or "", "floor")
        self._listener = socket.socket(socket.AF_UNIX)
        try:
            self._listener.bind(self._path)
            self._listener.listen(1)
        except OSError:
            self._listener.close()
            self._remove_folder()
            raise
        if self._folder:
            os.environ[SOCKET] = self._path

    def wait_for_client(self, stop: threading.Event) -> bool:
        from multiprocessing.connection import Connection
        while not stop.is_set():
            if select.select([self._listener], [], [], STEP)[0]:
                came, _address = self._listener.accept()
                came.setblocking(True)
                self.client = Connection(came.detach())
                return True
        return False

    def let_go(self) -> None:
        self.client.close()

    def close(self) -> None:
        self._listener.close()
        if self._folder and os.environ.get(SOCKET) == self._path:
            del os.environ[SOCKET]
        try:
            os.unlink(self._path)                       # (the tools see by it that the link is gone)
        except OSError:
            pass
        self._remove_folder()

    def _remove_folder(self) -> None:
        if self._folder:
            shutil.rmtree(self._folder, ignore_errors=True)


def _private_folder() -> str:
    """tempfile's own is for the user alone. In /tmp where the usual place makes too long a path for a socket."""
    usual = tempfile.gettempdir()
    return tempfile.mkdtemp(prefix="hxu-", dir=usual if len(os.fsencode(usual)) < MOST_PATH - 20 else "/tmp")


class ToolPipe:
    """Serves the pipe from start() to stop(), over the transport's connection of the moment."""

    def __init__(self, transport: StreamTransport, name: Optional[str] = PIPE if sys.platform == "win32" else None):
        self._transport, self._name = transport, name
        self._to_client: queue.SimpleQueue = queue.SimpleQueue()
        self._open: dict[int, _Open] = {}               # by host address
        self._rest = _Rest()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.serving = False                            # a client is there

    def start(self) -> None:
        """Raises OSError when the pipe exists already: HX Edit Unbound runs with its link bridge."""
        self._pipe: Any = _WindowsPipe(self._name or PIPE) if sys.platform == "win32" else _Socket(self._name)
        self._stop.clear()
        self._transport.on_frame = self._from_floor
        self._thread = threading.Thread(target=self._run, name="floor-tool-pipe", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Lets the client go, closes its streams on the Floor and takes the pipe away."""
        if self._thread is not None:
            self._stop.set()
            self._thread.join(5)
            self._thread = None

    def _from_floor(self, frame: wire.Frame) -> None:
        if self.serving and frame.dst in HOSTS:
            if frame.data:
                self._rest.answered()
            self._to_client.put(wire.pad4(frame.encode()))

    # -- the pipe's thread
    def _run(self) -> None:
        try:
            while self._pipe.wait_for_client(self._stop):
                try:
                    self._serve()
                except (OSError, EOFError, LinkLost, wire.WireError) as error:
                    log.info("the tool's link ended: %s", error)
                finally:
                    self.serving = False
                    self._pipe.let_go()
                    self._close_streams()
        except Exception:
            log.exception("the tools' pipe failed")
        finally:
            self._pipe.close()

    def _serve(self) -> None:
        while not self._to_client.empty():
            self._to_client.get()
        life, self.serving, self._rest = self._transport.life, True, _Rest()
        sender = threading.Thread(target=self._send_loop, name="floor-tool-pipe-out", daemon=True)
        sender.start()
        try:
            while not self._stop.is_set() and self._transport.connected:
                came = self._pipe.client.poll(STEP)
                if self._transport.life is not life:
                    raise LinkLost("the Floor has connected anew")
                if came:
                    self._to_floor(self._pipe.client.recv_bytes(MOST_FRAME))
        finally:
            self.serving = False
            self._to_client.put(None)
            sender.join(5)

    def _send_loop(self) -> None:
        try:
            while (data := self._to_client.get()) is not None:
                self._pipe.client.send_bytes(data)
        except (OSError, EOFError):
            pass                                        # the reading side sees it too

    def _to_floor(self, data: bytes) -> None:
        frames = wire.parse_frames(data)
        if len(frames) != 1 or frames[0].flags is None or frames[0].src not in HOSTS or frames[0].dst != TOOL_PORT:
            raise wire.WireError("not a frame of a tool's own stream")
        frame = frames[0]
        if frame.data:
            time.sleep(self._rest.before(self._transport.asked_at))     # (an Event's wait lasts 15 ms at the least on Windows)
            self._rest.sent()
        if frame.flags & wire.FIN:
            self._open.pop(frame.src, None)
        elif frame.flags & wire.SYN or frame.src in self._open:
            self._open[frame.src] = _Open(frame.seq, frame.window)
        self._transport.send_frame(frame)

    def _close_streams(self) -> None:
        """A FIN for each stream the client left open: the Floor would keep it for four seconds more."""
        streams, self._open = self._open, {}
        for host, last in streams.items():
            try:
                self._transport.send_frame(wire.Frame(host, TOOL_PORT, wire.FIN, last.seq + 1 & 0xFF, last.window))
            except LinkLost:
                return
