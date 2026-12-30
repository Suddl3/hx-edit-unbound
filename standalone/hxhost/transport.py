"""Requests, answers and notices over a link of bytes."""
from __future__ import annotations

import logging
import queue
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from typing import Protocol

from . import wire
from .errors import AnswerTimeout, FloorError, LinkLost, NoTurn, NotConnected, Refused
from .protocol import PORTS, K, N, Port, Service, Status
from .stream import Stream

log = logging.getLogger(__name__)


class Transport(Protocol):
    """What the client needs of a connection to the Floor.

    on_notice gets each notice's decoded body (bytes if it does not decode), on_lost the reason, once per loss. Both
    run on a thread of their own, in order, and may make requests, connect or close.
    """
    on_notice: Callable[[object], None]
    on_lost: Callable[[LinkLost], None]
    # Round a request that opens a file of the Floor, for who has the transport only: it waits as the client's own do (client.py).
    between_loads: Callable[[], AbstractContextManager]

    @property
    def connected(self) -> bool: ...

    def connect(self) -> None:
        """Opens the connection; one that is open or lost is closed first."""

    def request(self, service: int, cmd: int, params: object = None, timeout: float | None = None,
                turn: float | None = None) -> object:
        """Sends one command and returns its result, when the Floor has finished it.

        Requests of one service go one at a time, in the order they were asked. turn: the most seconds to wait for
        that; then NoTurn, and nothing was sent.
        """

    def close(self) -> None: ...


class ByteLink(Protocol):
    """Whole USB transfers in and out."""
    mtu: int

    def read(self, timeout: float) -> bytes:
        """One transfer, or b'' after timeout seconds. Raises LinkLost."""

    def write(self, data: bytes) -> None: ...

    def close(self) -> None: ...


@dataclass(frozen=True)
class Timing:
    """All times in seconds. The Floor sends and expects a heartbeat a second and gives a silent stream up after four."""
    answer: float = 5.0         # request to answer
    finish: float = 10.0        # accepted to finished
    window: float = 3.0         # the Floor takes no more data
    connect: float = 3.0        # one try to open a port
    tries: int = 4              # the Floor ignores a new SYN while an unclosed stream times out
    heartbeat: float = 1.0
    silence: float = 4.0
    purge: float = 0.5          # throw away what an earlier program left
    read: float = 0.1
    close: float = 0.3
    settle: float = 5.0         # no file of the Floor is opened for this long after a load or a changed setting (client.py)
    between: float = 0.03       # rest after a stored preset is read: without it a load meanwhile gives wrong data, or hangs the Floor


_STOP = object()                # ends the telling thread; a notice's body can be None


def _ignore(_: object) -> None:
    pass


class _Numbers:
    """Request numbers, one row for all services: a FINISHED notice names only the number."""

    def __init__(self) -> None:
        self._last, self._lock = 999, threading.Lock()

    def next(self) -> int:
        with self._lock:
            self._last = self._last + 1 if self._last < 0xFFFF else 1
            return self._last


class _Turns:
    """A lock that is given in the order it was asked for, so a row of quick requests keeps nobody else waiting."""

    def __init__(self) -> None:
        self._changed, self._line = threading.Condition(), deque()

    def take(self, timeout: float | None = None) -> bool:
        me = object()
        with self._changed:
            self._line.append(me)
            got = False
            try:
                got = self._changed.wait_for(lambda: self._line[0] is me, timeout)
            finally:
                if not got:
                    self._line.remove(me)
                    self._changed.notify_all()
            return got

    def give_back(self) -> None:
        with self._changed:
            self._line.popleft()
            self._changed.notify_all()


class _Pending:
    """A request on its way."""

    def __init__(self) -> None:
        self.answer: dict | None = None
        self.accepted = False

    def take(self, answer: dict) -> None:
        if answer.get(K.STATUS) == Status.ACCEPTED:
            self.accepted = True
        else:
            self.answer = answer


class StreamTransport:
    """The Transport over a ByteLink. open_link makes a new link for every connect()."""

    def __init__(self, open_link: Callable[[], ByteLink], timing: Timing = Timing(), ports: Sequence[Port] = PORTS):
        self._open_link, self._timing, self._ports = open_link, timing, ports
        self.between_loads = nullcontext                # (until a client has it)
        self._numbers = _Numbers()
        self._lock = threading.RLock()
        self._connection: _Connection | None = None
        self.asked_at = float("-inf")          # when a request of our own last began or ended (time.monotonic)
        self.on_notice: Callable[[object], None] = _ignore
        self.on_lost: Callable[[LinkLost], None] = _ignore
        self.on_frame: Callable[[wire.Frame], None] = _ignore   # one for no stream of ours; must not wait

    @property
    def connected(self) -> bool:
        connection = self._connection
        return connection is not None and connection.error is None

    @property
    def between(self) -> float:
        return self._timing.between

    @property
    def settle(self) -> float:
        return self._timing.settle

    @property
    def life(self) -> object:
        """Another one for each connection: a stream of an earlier one is not known to the Floor any more."""
        return self._connection

    def connect(self) -> None:
        with self._lock:
            self.close()
            connection = _Connection(self._open_link(), self._timing, self._ports, self._numbers,
                                     lambda notice: self.on_notice(notice), lambda error: self.on_lost(error),
                                     lambda frame: self.on_frame(frame))
            try:
                connection.open()
            except BaseException:
                connection.close()
                raise
            self._connection = connection

    def request(self, service: int, cmd: int, params: object = None, timeout: float | None = None,
                turn: float | None = None) -> object:
        self.asked_at = time.monotonic()
        try:
            return self._live().request(service, cmd, params, timeout, turn)
        finally:
            self.asked_at = time.monotonic()

    def send_frame(self, frame: wire.Frame) -> None:
        """Puts a frame of another program's stream on the link (toolpipe.py)."""
        self._live().send_frame(frame)

    def _live(self) -> _Connection:
        connection = self._connection
        if connection is None:
            raise NotConnected("not connected to the Floor")
        return connection

    def close(self) -> None:
        with self._lock:
            connection, self._connection = self._connection, None
            if connection is not None:
                connection.close()


class _Connection:
    """One life of the link. One thread reads and keeps the heartbeats; one hands out notices."""

    def __init__(self, link: ByteLink, timing: Timing, ports: Sequence[Port], numbers: _Numbers,
                 on_notice: Callable[[object], None], on_lost: Callable[[LinkLost], None],
                 on_frame: Callable[[wire.Frame], None]):
        self._link, self._timing, self._ports, self._numbers = link, timing, ports, numbers
        self._on_notice, self._on_lost, self._on_frame = on_notice, on_lost, on_frame
        self._changed = threading.Condition()           # guards everything below, and the order of frames sent
        self._streams: dict[int, Stream] = {}           # by service
        self._selected: set[int] = set()
        self._pending: dict[int, _Pending] = {}
        self._one_at_a_time = {port.service: _Turns() for port in ports}
        self._ready = self._closing = self._stop = False
        self._looked = time.monotonic()                 # when the reading thread last looked for data
        self._empty = 0                                 # how many of its looks found nothing
        self.error: LinkLost | None = None
        self._events: queue.SimpleQueue = queue.SimpleQueue()
        self._reader = threading.Thread(target=self._read_loop, name="floor-read", daemon=True)
        self._teller = threading.Thread(target=self._tell_loop, name="floor-notices", daemon=True)

    # -- opening and closing
    def open(self) -> None:
        end = time.monotonic() + self._timing.purge
        while (left := end - time.monotonic()) > 0:
            self._link.read(min(left, self._timing.read))
        self._reader.start()
        self._teller.start()
        for port in self._ports:
            self._open_port(port)
        with self._changed:
            self._check()
            self._ready = True

    def _open_port(self, port: Port) -> None:
        with self._changed:
            for _ in range(self._timing.tries):
                stream = Stream(port, self._link.mtu, self._link.write, time.monotonic)
                self._streams[port.service] = stream
                stream.send_syn()
                if self._wait(lambda: stream.open, self._timing.connect):
                    break
            else:
                raise LinkLost(f"the Floor does not answer on port 0x{port.remote:04x}")
        self._send(port.service, bytes([port.service]))
        with self._changed:
            if not self._wait(lambda: port.service in self._selected, self._timing.connect):
                raise LinkLost(f"the Floor does not answer the choice of service {port.service}")

    def close(self) -> None:
        with self._changed:
            self._closing = True
            if self.error is None and self._reader.is_alive():
                streams = [s for s in self._streams.values() if s.open]
                try:
                    for stream in streams:
                        stream.send_fin()
                    self._changed.wait_for(lambda: self.error or all(s.peer_closed for s in streams),
                                           self._timing.close)
                except LinkLost:
                    pass
            self.error = self.error or NotConnected("the connection was closed")
            self._stop = True
            self._changed.notify_all()
        self._events.put(_STOP)
        for thread in (self._reader, self._teller):
            if thread.is_alive() and thread is not threading.current_thread():
                thread.join(5)
        self._link.close()

    # -- requests
    def request(self, service: int, cmd: int, params: object, timeout: float | None, turn: float | None) -> object:
        timing, turns = self._timing, self._one_at_a_time[service]
        if not turns.take(turn):
            raise NoTurn(f"command 0x{cmd:02x} was not sent: service {service} is busy")
        try:
            number, pending = self._numbers.next(), _Pending()
            body = wire.pack({int(K.SEQ): number, int(K.CMD): int(cmd), int(K.PARAMS): params})
            with self._changed:
                self._check()
                self._pending[number] = pending         # before sending: the answer can come at once
            try:
                self._send(service, body)
                with self._changed:
                    if not self._wait(lambda: pending.answer or pending.accepted, timeout or timing.answer):
                        raise AnswerTimeout(f"no answer to command 0x{cmd:02x}")
                    if not self._wait(lambda: pending.answer, timeout or timing.finish):
                        raise AnswerTimeout(f"command 0x{cmd:02x} was accepted but not finished")
            finally:
                with self._changed:
                    del self._pending[number]
        finally:
            turns.give_back()
        status, result = pending.answer.get(K.STATUS), pending.answer.get(K.RESULT)
        if status != Status.DONE:
            raise Refused(cmd, status, result.get(K.ERROR) if isinstance(result, dict) else result)
        return result

    def send_frame(self, frame: wire.Frame) -> None:
        with self._changed:
            self._check()
            try:
                self._link.write(wire.pad4(frame.encode()))
            except LinkLost as error:
                self._lose(error)
                raise

    def _send(self, service: int, body: bytes) -> None:
        data = wire.Message(1, service, body).encode()
        with self._changed:
            stream = self._streams[service]
            for at in range(0, len(data), stream.max_data):
                part = data[at:at + stream.max_data]
                try:
                    if not self._wait(lambda: stream.has_room(len(part)), self._timing.window):
                        raise LinkLost("the Floor takes no more data")
                    stream.send_data(part)
                except LinkLost as error:               # half a message is out: the stream is of no more use
                    self._lose(error)
                    raise

    def _check(self) -> None:
        if self.error is not None:
            raise type(self.error)(str(self.error))     # a new one for each caller
        if self._closing:
            raise NotConnected("the connection is closing")

    def _wait(self, done: Callable[[], object], timeout: float) -> bool:
        """Waits for done(); False when the time is over. Raises LinkLost if the link goes meanwhile."""
        def over() -> object:
            return done() or self.error or self._closing
        if not self._changed.wait_for(over, timeout):   # (this PC may have been too busy to read what came in time: that first)
            enough = self._empty + 2
            self._changed.wait_for(lambda: over() or self._empty >= enough, timeout)
        if done():
            return True
        self._check()
        return False

    # -- the reading thread
    def _read_loop(self) -> None:
        try:
            wait = min(self._timing.read, self._timing.heartbeat / 2)
            while not self._stop:
                data = self._link.read(wait)
                with self._changed:
                    for frame in wire.parse_frames(data):
                        self._handle(frame)
                    self._empty += not data
                    self._keep_alive(heard=bool(data))
                    self._changed.notify_all()
        except (FloorError, wire.WireError) as error:
            self._lose(error if isinstance(error, LinkLost) else LinkLost(str(error)))
        except Exception as error:
            log.exception("the reading thread failed")
            self._lose(LinkLost(f"internal error: {error!r}"))

    def _handle(self, frame: wire.Frame) -> None:
        stream = next((s for s in self._streams.values() if s.matches(frame)), None)
        if stream is None or frame.flags is None:
            log.debug("a frame for no stream of ours: %04x -> %04x", frame.src, frame.dst)
            self._on_frame(frame)
            return
        for message in stream.handle(frame):
            self._message(stream.port.service, message.body)
        stream.open_window()
        if stream.peer_closed and not self._closing:
            raise LinkLost(f"the Floor closed port 0x{stream.port.remote:04x}")

    def _message(self, service: int, body: bytes) -> None:
        if service not in self._selected:
            if body != bytes([service]):
                raise LinkLost(f"unexpected answer to the choice of service {service}")
            self._selected.add(service)
            return
        try:
            content = wire.unpack(body)
        except wire.WireError as error:
            log.warning("service %d: %s; %d bytes: %s", service, error, len(body), body[:32].hex(" "))
            content = body
        if service != Service.NOTICES:
            self._answer(content)
            return
        if isinstance(content, dict) and content.get(K.NOTICE) in (N.FINISHED, N.LIBRARIAN_FINISHED):
            self._answer(content.get(K.DATA))
        self._events.put(content)

    def _answer(self, answer: object) -> None:
        pending = self._pending.get(answer.get(K.SEQ)) if isinstance(answer, dict) else None
        if pending is None:
            log.info("an answer nobody waits for")
        else:
            pending.take(answer)

    def _keep_alive(self, heard: bool) -> None:
        now = time.monotonic()
        away, self._looked = now - self._looked, now
        for stream in self._streams.values():
            if not stream.open or stream.peer_closed:
                continue
            if away > self._timing.silence / 2:         # (this PC did not listen meanwhile: it was too busy, or asleep)
                stream.last_heard = min(now, stream.last_heard + away)
            if not heard and now - stream.last_heard > self._timing.silence:
                raise LinkLost(f"port 0x{stream.port.remote:04x} is silent")
            if not self._closing and now - stream.last_sent >= self._timing.heartbeat:
                stream.send_heartbeat()

    def _lose(self, error: LinkLost) -> None:
        with self._changed:
            if self.error is None:
                self.error = error
                if self._ready and not self._closing:   # else connect() or close() itself tells it
                    self._events.put(error)
            self._changed.notify_all()

    # -- the telling thread
    def _tell_loop(self) -> None:
        while (event := self._events.get()) is not _STOP:
            try:
                (self._on_lost if isinstance(event, LinkLost) else self._on_notice)(event)
            except Exception:
                log.exception("a callback failed")
