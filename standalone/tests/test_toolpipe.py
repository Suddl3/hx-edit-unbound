"""The Floor tools' pipe: another program's stream on our link."""
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

import pytest
from fakefloor import FAST, FakeFloor
from hxhost import wire
from hxhost.client import FloorClient
from hxhost.errors import LinkLost
from hxhost.protocol import Ed, K, Port, Service
from hxhost import toolpipe
from hxhost.toolpipe import _Rest, HOSTS, TOOL_PORT, ToolPipe
from hxhost.transport import StreamTransport

WINDOWS = os.name == "nt"
POKE = 0x50


class PipeEnd:
    """A tool's end of the pipe, as a ByteLink."""
    mtu = 512

    def __init__(self, name):
        from multiprocessing.connection import Client
        self.pipe = Client(name, family="AF_PIPE" if WINDOWS else "AF_UNIX")

    def read(self, timeout):
        try:
            return self.pipe.recv_bytes() if self.pipe.poll(timeout) else b""
        except (OSError, EOFError) as error:
            raise LinkLost(str(error)) from error

    def write(self, data):
        try:
            self.pipe.send_bytes(data)
        except OSError as error:
            raise LinkLost(str(error)) from error

    def close(self):
        self.pipe.close()


class Rig:
    def __init__(self):
        self.folder = None if WINDOWS else tempfile.mkdtemp(prefix="hxu-test-")
        self.name = r"\\.\pipe\hxu-test-" + uuid.uuid4().hex if WINDOWS else os.path.join(self.folder, "floor")
        self.floor = FakeFloor()
        self.floor.tool_port = True
        self.poked = []
        self.floor.serve(Service.EDITOR, POKE, lambda p: self.poked.append(p[1]))
        self.transport = self.floor.transport(FAST)
        self.lost = []
        self.client = FloorClient(self.transport, lambda _: None, self.lost.append)
        self.client.connect()
        self.pipe = ToolPipe(self.transport, self.name)
        self.pipe.start()

    def tool(self):
        return StreamTransport(lambda: PipeEnd(self.name), FAST, [Port(HOSTS[0], TOOL_PORT, Service.EDITOR)])

    def wait(self, done):
        end = time.monotonic() + 3
        while not done():
            assert time.monotonic() < end
            time.sleep(0.005)


@pytest.fixture
def rig():
    rig = Rig()
    yield rig
    rig.pipe.stop()
    rig.client.close()
    if rig.folder:
        assert not os.path.exists(rig.name)             # (the tools see by it that the link is gone)
        shutil.rmtree(rig.folder)
    assert rig.floor.link.errors == [] and rig.lost == []


def test_two_programs_on_one_link(rig):
    tool = rig.tool()
    tool.connect()
    stop = threading.Event()

    def poke():
        n = 0
        while not stop.is_set():
            tool.request(Service.EDITOR, POKE, {1: n, 2: b"x" * 600})
            n += 1
    other = threading.Thread(target=poke)
    other.start()
    n, took = 0, []
    try:
        end = time.monotonic() + 30
        while n < 100 or len(rig.poked) <= 50 and time.monotonic() < end:      # (the tool gets on, too, at this machine's speed)
            began = time.monotonic()
            rig.client.set_value(5, 2, (n + 1) / 1024)
            took.append(time.monotonic() - began)
            n += 1
            time.sleep(1 / 120)
    finally:
        stop.set()
        other.join()
    assert [p[K.VALUE] for _, cmd, p in rig.floor.requests if cmd == Ed.SET_VALUE] == [(one + 1) / 1024 for one in range(n)]
    assert rig.poked == list(range(len(rig.poked))) and len(rig.poked) > 50
    assert sorted(took)[-6] < 0.25                      # (a machine may stand still for a moment, a few times)
    tool.close()


def test_one_tool_after_another(rig):
    for n in range(3):
        tool = rig.tool()
        tool.connect()
        tool.request(Service.EDITOR, POKE, {1: n})
        tool.close()
        rig.wait(lambda: not rig.pipe.serving)
    assert rig.poked == [0, 1, 2]


def test_a_tool_that_dies_leaves_no_stream(rig):
    tool = rig.tool()
    tool.connect()
    tool._connection._link.pipe.close()                 # as when its process is killed
    rig.wait(lambda: any(f.dst == TOOL_PORT and f.flags & wire.FIN for f in rig.floor.link.frames))
    rig.wait(lambda: not rig.pipe.serving)
    tool.close()
    again = rig.tool()
    again.connect()
    again.close()
    assert rig.client.current().name == "Made Up 0"


@pytest.mark.parametrize("src, dst", [(0x1080, TOOL_PORT), (HOSTS[0], 0x03ED), (HOSTS[0], 0x03EF)])
def test_only_a_tools_own_stream(rig, src, dst):
    before = len(rig.floor.link.frames)
    end = PipeEnd(rig.name)
    end.write(wire.pad4(wire.Frame(src, dst, wire.DATA, 9, 0x1000, b"zz").encode()))
    with pytest.raises(LinkLost):
        for _ in range(20):
            end.read(0.1)
    end.close()
    assert not any(f.data == b"zz" for f in rig.floor.link.frames[before:])


def test_the_floor_goes_and_comes_back(rig):
    tool = rig.tool()
    tool.connect()
    rig.floor.lose_link()
    rig.wait(lambda: not tool.connected)
    tool.close()
    rig.wait(lambda: rig.lost)
    rig.lost.clear()
    rig.client.connect()
    again = rig.tool()
    again.connect()
    again.request(Service.EDITOR, POKE, {1: 7})
    again.close()
    assert rig.poked == [7]


def test_a_floor_without_the_port():
    rig = Rig()
    rig.client.close()
    rig.floor.tool_port = False
    rig.client.connect()
    with pytest.raises(LinkLost):
        rig.tool().connect()
    assert rig.client.current().preset == 0
    rig.pipe.stop()
    rig.client.close()


def test_the_pipe_is_there_only_once(rig):
    with pytest.raises(OSError):
        ToolPipe(rig.transport, rig.name).start()


def test_the_real_tools(rig, tmp_path):
    """hx_ctl.py of hx-unbound-floor, in a process of its own, with its own idea of the pipe and the stream."""
    root = os.environ.get("HX_UNBOUND_FLOOR")
    folder = Path(root or ".") / "helix-floor" / "floor" / "auto" / "hx"
    if not root or not (folder / "hx_ctl.py").is_file():
        pytest.skip("HX_UNBOUND_FLOOR names no checkout of the Floor tools")
    code = "import hx_ctl\nwith hx_ctl.HxCtl(link='pipe') as h: print(h.current()['name'], h.link_kind)"
    env = {**os.environ, "HX_LINK": "pipe", "HXU_LINK_PIPE": rig.name, "PYTHONPATH": str(folder)}
    ran = subprocess.run([sys.executable, "-c", code], env=env, cwd=tmp_path, capture_output=True, text=True, timeout=20)
    assert ran.stdout.split("\n")[0].strip() == "Made Up 0 bridge", ran.stderr[-800:]


def test_a_tool_does_not_go_on_over_a_new_connection(rig):
    """The Floor comes back before the pipe has looked: the tool's stream is not known there, so the tool is let go."""
    tool = rig.tool()
    tool.connect()
    rig.pipe._pipe.client, real = Slow(rig.pipe._pipe.client), rig.pipe._pipe.client
    slow = rig.pipe._pipe.client
    time.sleep(0.15)                                    # (the pipe waits in Slow.poll)
    rig.floor.lose_link()
    rig.wait(lambda: rig.lost)
    rig.lost.clear()
    rig.client.connect()
    link = rig.floor.link
    slow.go.set()
    rig.wait(lambda: not rig.pipe.serving)
    if WINDOWS:                                         # (one pipe for all clients; a socket has one for each)
        rig.pipe._pipe.client = real
    tool.close()
    assert not [f for f in link.frames if f.dst == TOOL_PORT and not f.flags & (wire.FIN | wire.SYN)]


class Slow:
    """The pipe, whose poll() comes back only when the test says so."""

    def __init__(self, pipe):
        self._real, self.go = pipe, threading.Event()

    def __getattr__(self, name):
        return getattr(self._real, name)

    def poll(self, seconds):
        self.go.wait(5)
        return self._real.poll(seconds)


def poked_for(rig, seconds, also=lambda: None):
    """How many requests a tool gets through that asks without a rest, each of which takes the Floor 10 ms."""
    rig.floor.serve(Service.EDITOR, POKE, lambda p: time.sleep(0.01))
    tool, count = rig.tool(), 0
    tool.connect()
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        also()
        tool.request(Service.EDITOR, POKE, {1: count, 2: b"x" * 900})      # (more than one frame)
        count += 1
    tool.close()
    return count


def test_a_tool_has_the_link_to_itself_while_the_editor_is_idle(rig, monkeypatch):
    rests, before = [], _Rest.before
    monkeypatch.setattr(_Rest, "before", lambda rest, own: rests.append(before(rest, own)) or rests[-1])
    rig.transport.asked_at = time.monotonic() - 60
    assert poked_for(rig, 0.5) > 5 and rests and not any(rests)


class Rests(_Rest):
    """What it does, as it does it: how a rest compares with its request holds on a busy machine too."""
    kept = []

    def __init__(self):
        super().__init__()
        self._due = 0.0
        self.whole, self.over = [], []                  # whether a rest is as long as its request took; s that one lasted too long
        self.kept.append(self)

    def before(self, own):
        wait = super().before(own)
        self._due = time.perf_counter() + wait if wait else 0.0
        return wait

    def sent(self):
        if self._due and self._asked is None:
            self.over.append(time.perf_counter() - self._due)
        super().sent()

    def answered(self):
        began, first = self._asked, time.monotonic()
        super().answered()
        if began is not None:
            self.whole.append(first <= (began + self._until) / 2 <= time.monotonic() or self._until - first >= toolpipe.LONGEST_REST)


@pytest.fixture
def rests(monkeypatch):
    monkeypatch.setattr(Rests, "kept", [])
    monkeypatch.setattr(toolpipe, "_Rest", Rests)
    return Rests.kept


class MadeUpTime:
    """The clock and the sleep of toolpipe.py: only what sleeps or works makes it later."""

    def __init__(self):
        self.now, self.slept = 1000.0, []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


def test_a_short_rest_is_short(rig, monkeypatch):
    """A tool's small requests take the Floor 1 or 2 ms: rests of 15 ms would make a send crawl. Each rest goes to time.sleep as long as
    its request took; an Event's wait would last 15 ms at the least on Windows."""
    clock = MadeUpTime()
    monkeypatch.setattr(toolpipe, "time", clock)
    rig.floor.serve(Service.EDITOR, POKE, lambda p: setattr(clock, "now", clock.now + 0.002))
    tool = rig.tool()
    tool.connect()
    began = clock.now
    for n in range(50):
        rig.transport.asked_at = clock.now
        tool.request(Service.EDITOR, POKE, {1: n})
    took = clock.now - began
    tool.close()
    assert [rest for rest in clock.slept if rest] == pytest.approx([0.002] * 49) and took == pytest.approx(50 * 0.002 + 49 * 0.002)


def test_a_tool_rests_as_long_as_it_asked_while_the_editor_is_in_use(rig, rests):
    count = poked_for(rig, 1.0, lambda: setattr(rig.transport, "asked_at", time.monotonic()))
    whole, over = ([one for rest in rests for one in getattr(rest, name)] for name in ("whole", "over"))
    assert count > 2 and len(whole) >= count and all(whole)
    assert len(over) >= count // 3 and min(over) > -0.002       # (none ends early)


def test_a_request_of_the_editor_is_noted(rig):
    before = time.monotonic()
    rig.client.set_value(5, 2, 0.5)
    assert before <= rig.transport.asked_at <= time.monotonic()


@pytest.mark.skipif(not os.environ.get("HX_EDIT_DIR"), reason="HX_EDIT_DIR is not set")
def test_the_time_named_before_a_send_is_that_of_the_tools_here(tmp_path, monkeypatch):
    """For all 73 MB 12 min were measured with tools that have the Floor check each piece, 40 with tools that read it back; the editor's own
    use of the link costs little."""
    from hxhost import folders
    from hxhost.editor import module
    from hxhost.floorjobs import FloorJobs
    from hxhost.floorfacts import FloorFacts
    from hxhost.main import Files, make_areas
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("HX_UNBOUND_FLOOR", "")
    monkeypatch.setattr(folders, "are_current", lambda folder: True)
    send, jobs = module("floor_send"), FloorJobs(None)
    monkeypatch.setattr(send, "SEND_RATE", send.SEND_RATE)
    monkeypatch.setattr(send, "BRIDGE_PACE", send.BRIDGE_PACE)
    files = Files(Path(os.environ["HX_EDIT_DIR"]), tmp_path)
    make_areas(jobs, FloorFacts(None, jobs.tools, jobs.lock), files, tmp_path)
    for name, minutes in (("reads back", 40), ("checks", 15)):
        auto = tmp_path / name / "helix-floor" / "floor" / "auto"
        auto.mkdir(parents=True)
        for file in ("floor_look.py",) + ("floor_check.py",) * (name == "checks"):
            (auto / file).write_text("")
        folders.ToolsFolder()({"floorTools": str(tmp_path / name)})
        assert send.send_minutes(73.0e6) == send.send_minutes(73.0e6, send.BRIDGE_PACE) == minutes


@pytest.mark.skipif(WINDOWS, reason="a Unix socket")
def test_a_socket_of_its_own_that_the_tools_are_told_of(rig, monkeypatch):
    monkeypatch.delenv(toolpipe.SOCKET, raising=False)
    own = ToolPipe(rig.transport)
    own.start()
    path = os.environ[toolpipe.SOCKET]
    folder = os.path.dirname(path)
    assert os.stat(folder).st_mode & 0o777 == 0o700 and len(os.fsencode(path)) <= toolpipe.MOST_PATH
    other = ToolPipe(rig.transport)                     # (another program of the same kind is not in its way)
    other.start()
    assert os.environ[toolpipe.SOCKET] != path
    other.stop()
    own.stop()
    assert toolpipe.SOCKET not in os.environ and not os.path.exists(folder)


@pytest.mark.skipif(WINDOWS, reason="a Unix socket")
def test_a_long_temporary_folder_does_not_make_too_long_a_path(rig, monkeypatch, tmp_path):
    long = tmp_path / ("x" * 90)
    long.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(long))
    monkeypatch.delenv(toolpipe.SOCKET, raising=False)
    own = ToolPipe(rig.transport)
    own.start()
    assert len(os.fsencode(os.environ[toolpipe.SOCKET])) <= toolpipe.MOST_PATH
    own.stop()
