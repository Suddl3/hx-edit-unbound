"""The Floor's end of the streams: takes and gives whole USB transfers, and is as strict as the Floor."""
from __future__ import annotations

import heapq
import itertools
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from hxhost import wire
from hxhost.errors import LinkLost
from hxhost.protocol import PORTS, Service
from hxhost.transport import Timing

MTU = 0x200
RECEIVE_BUFFER = 0x200
MOST_DATA = 256                 # the Floor's own largest frame
TOOL_PORT = 0x03F1              # HX Unbound's second editor port, on builds that have it
# For tests: short heartbeats, no purge, no long waits.
FAST = Timing(answer=1.0, finish=1.0, window=3.0, connect=0.5, tries=4, heartbeat=0.05, silence=2.0, purge=0.0, between=0.0, settle=0.0,
              read=0.02, close=0.2)


def settling(seconds: float) -> Timing:
    """FAST, but as with the Floor nothing of its storage is touched for so long after a load or a changed setting: what was looked at
    before a write is then of the past, and a test can press a foot in between."""
    return replace(FAST, settle=seconds)


@dataclass
class _Port:
    """The Floor's end of one stream."""
    host: int
    rx_seq: int
    host_edge: int
    tx_seq: int = 0
    consumed: int = 0
    told_edge: int = 0                                  # how far the host may send, as last told
    sent: int = 0
    selected: bool = False
    out: deque = field(default_factory=deque)           # (flags, data) waiting to go
    reader: wire.MessageReader = field(default_factory=wire.MessageReader)
    last_heard: float = field(default_factory=time.monotonic)
    last_sent: float = field(default_factory=time.monotonic)


class FakeLink:
    """A ByteLink. on_message(service, body, port) handles the host's messages; the answers go out through send().

    port: the Floor's port number. tool_port: the Floor has HX Unbound's second editor port.

    errors lists what a real Floor would have dropped the stream for; a test should find it empty.
    """
    mtu = MTU

    def __init__(self, on_message: Callable[[int, bytes, int], None], ignore_syn_until: float = 0.0,
                 heartbeat: float = FAST.heartbeat, silence: float = FAST.silence,
                 lock: threading.RLock | None = None, tool_port: bool = False):
        self._on_message, self._ignore_syn_until = on_message, ignore_syn_until
        self._heartbeat, self._silence = heartbeat, silence
        self._services = {p.remote: p.service for p in PORTS} | ({TOOL_PORT: Service.EDITOR} if tool_port else {})
        self._changed = threading.Condition(lock or threading.RLock())     # (the Floor's own: a foot and a request at once)
        self._ports: dict[int, _Port] = {}              # by the Floor's port number
        self._later: list = []                          # heap of (due, order, port, body)
        self._order = itertools.count()
        self._broken: str | None = None
        self.silent = False
        self.closed = False
        self.errors: list[str] = []
        self.frames: list[wire.Frame] = []              # everything the host sent

    # -- the host's side
    def write(self, data: bytes) -> None:
        with self._changed:
            self._check()
            if self.silent:
                return
            for frame in wire.parse_frames(data):
                self.frames.append(frame)
                self._take(frame)
            self._changed.notify_all()

    def read(self, timeout: float) -> bytes:
        end = time.monotonic() + timeout
        with self._changed:
            while True:
                self._check()
                if not self.silent and (data := self._next()):
                    return data
                left = end - time.monotonic()
                if left <= 0:
                    return b""
                self._changed.wait(min(left, 0.005))    # short: heartbeats and late messages fall due meanwhile

    def close(self) -> None:
        with self._changed:
            self.closed = True
            self._changed.notify_all()

    def _check(self) -> None:
        if self.closed:
            raise LinkLost("the link is closed")
        if self._broken:
            raise LinkLost(self._broken)

    # -- the floor's side
    def send(self, service: int, body: bytes, delay: float = 0.0, port: int | None = None) -> None:
        port = port or next(p.remote for p in PORTS if p.service == service)
        with self._changed:
            heapq.heappush(self._later, (time.monotonic() + delay, next(self._order), port, body))
            self._changed.notify_all()

    def break_off(self, reason: str) -> None:
        """Both directions fail from now on, as when the cable is pulled."""
        with self._changed:
            self._broken = reason
            self._changed.notify_all()

    def skip_frame(self, service: int) -> None:
        """The next frame on this service's stream has a number too high, as if one was lost."""
        with self._changed:
            port = self._by_service(service)
            port.tx_seq = port.tx_seq + 1 & 0xFF

    def hang_up(self, service: int) -> None:
        with self._changed:
            self._by_service(service).out.append((wire.FIN, b""))

    def _by_service(self, service: int) -> _Port:
        return self._ports[next(p.remote for p in PORTS if p.service == service)]

    # -- frames in
    def _take(self, frame: wire.Frame) -> None:
        if frame.flags & wire.SYN:
            if time.monotonic() >= self._ignore_syn_until and frame.dst in self._services \
                    and frame.dst not in self._ports:
                port = self._ports[frame.dst] = _Port(frame.src, frame.seq, frame.window)
                port.out.append((wire.SYN, b""))
            return
        port = self._ports.get(frame.dst)
        if port is None:
            return
        if frame.seq != port.rx_seq + 1 & 0xFF:
            self.errors.append(f"gap: {frame.seq} after {port.rx_seq}")
            return
        port.rx_seq, port.last_heard = frame.seq, time.monotonic()
        port.host_edge = frame.window
        if frame.flags & wire.FIN:
            port.out.append((wire.FIN, b""))
        if frame.flags & wire.DATA:
            if len(frame.data) > MTU - wire.HEADERS:
                self.errors.append(f"frame of {len(frame.data)} bytes")
            port.consumed += len(frame.data)
            if port.consumed > port.told_edge:
                self.errors.append(f"{port.consumed - port.told_edge} bytes past the window")
            port.out.append((wire.WINDOW, b""))
            for message in port.reader.feed(frame.data):
                self._message(frame.dst, port, message)

    def _message(self, number: int, port: _Port, message: wire.Message) -> None:
        service = self._services[number]
        if message.first != 1 or message.second != service:
            self.errors.append(f"message header {message.first}, {message.second} on service {service}")
        if not port.selected:
            if message.body != bytes([service]):
                self.errors.append("no choice of service first")
            port.selected = True
            self.send(service, message.body, port=number)
        else:
            self._on_message(service, message.body, number)

    # -- frames out
    def _next(self) -> bytes | None:
        now = time.monotonic()
        while self._later and self._later[0][0] <= now:
            _, _, number, body = heapq.heappop(self._later)
            port, service = self._ports.get(number), self._services[number]
            if port is None:                            # its stream was closed meanwhile
                continue
            # The second number is what lay in the Floor's memory, not the service.
            data = wire.Message(0, 0x2810 if len(body) > MOST_DATA else service, body).encode()
            port.out.extend((wire.DATA, data[at:at + MOST_DATA]) for at in range(0, len(data), MOST_DATA))
        for number, port in list(self._ports.items()):
            if now - port.last_heard > self._silence:
                self.errors.append(f"no heartbeat on port 0x{number:04x}")
                port.last_heard = now
            if not port.out and now - port.last_sent >= self._heartbeat:
                port.out.append((wire.HEARTBEAT, b""))
            if port.out and port.sent + len(port.out[0][1]) <= port.host_edge:
                return self._frame(number, port, *port.out.popleft())
        return None

    def _frame(self, number: int, port: _Port, flags: int, data: bytes) -> bytes:
        port.tx_seq = port.tx_seq + 1 & 0xFF
        port.sent += len(data)
        port.last_sent = time.monotonic()
        port.told_edge = RECEIVE_BUFFER + port.consumed
        syn = {"type": wire.TYPE_SYN, "mtu": MTU} if flags & wire.SYN else {}
        frame = wire.Frame(number, port.host, flags, port.tx_seq, port.told_edge, data, **syn)
        if flags & wire.FIN:
            del self._ports[number]
        return wire.pad4(frame.encode(), b"\xa5")       # the Floor pads with whatever is there
