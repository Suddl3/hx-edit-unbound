"""The state of one stream: sequence numbers and windows. Does no waiting and no locking; its owner does."""
from __future__ import annotations

from collections.abc import Callable

from . import wire
from .errors import LinkLost
from .protocol import Port

RECEIVE_WINDOW = 0x1000


class Stream:
    """Our end of the stream on `port`. send takes the padded bytes of one frame."""

    def __init__(self, port: Port, mtu: int, send: Callable[[bytes], None], clock: Callable[[], float]):
        self.port, self._mtu, self._send, self._clock = port, mtu, send, clock
        self._tx_seq, self._rx_seq = 1, 0
        self._sent = self._consumed = self._announced = 0
        self._peer_edge = self._peer_mtu = 0
        self._reader = wire.MessageReader()
        self.open = self.peer_closed = False
        self.last_sent = self.last_heard = clock()

    def matches(self, frame: wire.Frame) -> bool:
        return frame.dst == self.port.local and frame.src & 0xFF == self.port.remote & 0xFF

    @property
    def max_data(self) -> int:
        """The most data one frame to the Floor may hold."""
        return (self._peer_mtu or self._mtu) - wire.HEADERS

    def has_room(self, size: int) -> bool:
        return self._sent + size <= self._peer_edge

    def send_syn(self) -> None:
        self._write(wire.SYN | wire.WANT_HEARTBEAT, type=wire.TYPE_SYN, mtu=self._mtu)

    def send_data(self, data: bytes) -> None:
        self._write(wire.DATA, data)
        self._sent += len(data)

    def send_heartbeat(self) -> None:
        self._write(wire.HEARTBEAT)

    def send_fin(self) -> None:
        self._write(wire.FIN)

    def open_window(self) -> None:
        """Tells the Floor about the room the data read since the last frame has made."""
        if self._consumed != self._announced:
            self._write(wire.WINDOW)

    def _write(self, flags: int, data: bytes = b"", **syn: int) -> None:
        frame = wire.Frame(self.port.local, self.port.remote, flags, self._tx_seq, RECEIVE_WINDOW + self._consumed,
                           data, **syn)
        self._send(wire.pad4(frame.encode()))
        self._announced = self._consumed
        self._tx_seq = self._tx_seq + 1 & 0xFF
        self.last_sent = self._clock()

    def handle(self, frame: wire.Frame) -> list[wire.Message]:
        """Takes one frame of the Floor; returns the messages it completes."""
        if not self.open and not frame.flags & wire.SYN:
            return []                                   # left over from an earlier connection
        self.last_heard = self._clock()
        if frame.flags & wire.SYN:
            if self.open:
                raise LinkLost(f"port 0x{self.port.remote:04x} started again")
            self.open, self._rx_seq = True, frame.seq
            self._peer_mtu, self._peer_edge = frame.mtu, frame.window
            return []
        if frame.seq != self._rx_seq + 1 & 0xFF:
            raise LinkLost(f"gap on port 0x{self.port.remote:04x}: frame {frame.seq} after {self._rx_seq}")
        self._rx_seq = frame.seq
        if frame.flags & (wire.DATA | wire.WINDOW):
            self._peer_edge = frame.window
        if frame.flags & wire.FIN:
            self.peer_closed = True
        if not frame.flags & wire.DATA:
            return []
        self._consumed += len(frame.data)
        return self._reader.feed(frame.data)
