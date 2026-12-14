"""Step 2's client offline: step1_four_streams.py --pipe through the real proxy WinUSB.dll, with HX Edit's side played by
the harness and the Floor by a simulated one in this test (docs/LINK_SHARING.md, "Next: step 2").

    simulated Floor (here) <-pipe-> stub WinUSB <- proxy WinUSB.dll <- harness (HX Edit's libusb)
                                                       |
                                                       +-pipe-> step1_four_streams.py --pipe (its own process)

The simulated Floor answers the bridge's stream like the Floor's editor service (step 1's DryFloor) and keeps sending
frames for HX Edit's stream all the while, some in the same IN transfer as a bridge reply. Needs MSVC's x86 tools and the
Floor tools from an hx-unbound-floor checkout (HX_UNBOUND_FLOOR, or ../hx-unbound-floor); skips without either."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
import time
import uuid

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src' / 'link_bridge'))
import build  # noqa: E402
import step1_four_streams as step1  # noqa: E402

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='the proxy is a Windows DLL')

BRIDGE, BRIDGE_PORT = 0x10F0, 0x03F1
HX_HOSTS = [(0x1001, 0x03ED), (0x1002, 0x03EF), (0x1003, 0x03F0)]
READ_LEN = 512
SCRIPT = ROOT / 'src' / 'link_bridge' / 'step1_four_streams.py'
AUTO = step1.floor_tools()


@pytest.fixture(scope='module')
def binaries(tmp_path_factory):
    if AUTO is None:
        pytest.skip('no hx-unbound-floor checkout with the Floor tools (set HX_UNBOUND_FLOOR)')
    try:
        made = build.build(tmp_path_factory.mktemp('link_bridge_pipe'), tests=True)
    except build.BuildToolsMissing as error:
        pytest.skip(str(error))
    if os.environ.get('HXU_TEST_PROXY'):              # (as in test_link_bridge.py: a given WinUSB.dll, e.g. CI's)
        made['WinUSB.dll'] = Path(os.environ['HXU_TEST_PROXY'])
    return made


@pytest.fixture(scope='module')
def tools():
    hx_ctl, hxu = step1.load_tools(AUTO, live=False)
    import msgpack
    return hxu, msgpack


def frame(src, dst, flags, seq, payload=b'', syn=False):
    body = (struct.pack('<I', 512 << 16) if syn else b'') + struct.pack('<II', flags << 24 | seq << 8, 0x1000) + payload
    raw = struct.pack('<II', (2 if syn else 1) << 28 | 2 << 26 | len(body), src | dst << 16) + body
    return raw + b'\0' * (-len(raw) % 4)


def header(f):
    w0, w1 = struct.unpack_from('<II', f)
    at = 12 if w0 >> 28 == 2 else 8
    return dict(type=w0 >> 28, src=w1 & 0xFFFF, dst=w1 >> 16, flags=f[at + 3] if len(f) >= at + 4 else None)


class Floor:
    """The simulated Floor on the stub's device pipe: step 1's DryFloor answers frames from the bridge range; every
    10 ms a data frame for HX Edit's editor stream goes out, and a waiting bridge reply joins it in one IN transfer every
    other time. Records every OUT transfer."""

    def __init__(self, tools):
        from multiprocessing.connection import Listener
        hxu, msgpack = tools
        self.name = r'\\.\pipe\hxu-floor-' + uuid.uuid4().hex
        self.listener = Listener(self.name, family='AF_PIPE')
        self.dry = step1.DryFloor(hxu, msgpack)
        self.dry.queue = []
        self.out, self.hx_sent = [], []
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self):
        conn = self.listener.accept()
        seq, joined, next_tick = 0, 0, time.monotonic()
        try:
            while not self.stop.is_set():
                if conn.poll(0.002):
                    data = conn.recv_bytes()
                    with self.lock:
                        self.out.append(data)
                    if header(data)['src'] in step1.BRIDGE_RANGE:
                        self.dry.write(data, '(bridge)')
                now = time.monotonic()
                transfer = b''
                if now >= next_tick:
                    next_tick = now + 0.01
                    seq = (seq + 1) & 0xFF
                    theirs = frame(0x03ED, 0x1001, 0x04, seq, bytes([seq]) * (1 + seq % 40))
                    with self.lock:
                        self.hx_sent.append(theirs)
                    transfer = theirs
                    joined += 1
                    if joined % 2 and self.dry.queue and len(transfer) + len(self.dry.queue[0]) <= READ_LEN:
                        transfer += self.dry.queue.pop(0)
                elif self.dry.queue:
                    transfer = self.dry.queue.pop(0)
                if transfer:
                    conn.send_bytes(transfer)
        except (OSError, EOFError):
            pass
        finally:
            conn.close()

    def bridge_out(self):
        with self.lock:
            return [f for f in self.out if header(f)['src'] in step1.BRIDGE_RANGE]

    def close(self):
        self.stop.set()
        self.thread.join(5)
        self.listener.close()


class Setup:
    """The harness (as HX Edit) with the proxy, the stub on the simulated Floor, and the proxy's pipe for step 1."""

    def __init__(self, binaries, tools, tmp_path):
        self.tmp = tmp_path
        self.floor = Floor(tools)
        self.pipe = r'\\.\pipe\hxu-test-' + uuid.uuid4().hex
        self.until = tmp_path / 'stop'
        hx = b''.join(struct.pack('<I', len(f)) + f
                      for f in [frame(h, p, 0x21, 1, syn=True) for h, p in HX_HOSTS])
        (tmp_path / 'hx.bin').write_bytes(hx)
        env = dict(os.environ, HXU_REAL_WINUSB=str(binaries['stub_winusb.dll']), HXU_STUB_DEVICE=self.floor.name,
                   HXU_STUB_OUT=str(tmp_path / 'device_out.bin'), HXU_LINK_PIPE=self.pipe,
                   HXU_PROXY_LOG=str(tmp_path / 'proxy.log'), HXU_PROXY_LOG_FRAMES='1')
        env.pop('HXU_BRIDGE_OFF', None)
        self.harness = subprocess.Popen(
            [str(binaries['bridge_harness.exe']), 'proxy=%s' % binaries['WinUSB.dll'], 'out=%s' % tmp_path,
             'expect=0', 'readlen=%d' % READ_LEN, 'hx=%s' % (tmp_path / 'hx.bin'), 'until=%s' % self.until,
             'timeout=90000'], env=env)
        end = time.monotonic() + 10
        while not step1.pipe_exists(self.pipe):
            assert time.monotonic() < end, 'the proxy made no pipe'
            assert self.harness.poll() is None, 'the harness stopped'
            time.sleep(0.05)

    def step1(self, *extra, wait=True):
        argv = [sys.executable, str(SCRIPT), '--pipe', '--bridge-port', '0x%04X' % BRIDGE_PORT, '--floor-tools',
                str(AUTO.parents[2]), '--pipe-name', self.pipe, '--interval', '0.05', '--log',
                str(self.tmp / ('step1-%s.log' % uuid.uuid4().hex[:6])), *extra]
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1')
        if not wait:
            return subprocess.Popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        return subprocess.run(argv, env=env, capture_output=True, text=True, timeout=60)

    def finish(self):
        self.until.write_text('stop')
        code = self.harness.wait(30)
        self.floor.close()
        hx_in, blob, off = [], (self.tmp / 'hx_in.bin').read_bytes(), 0
        while off < len(blob):
            err, n = struct.unpack_from('<II', blob, off)
            hx_in.append((err, blob[off + 8: off + 8 + n]))
            off += 8 + n
        result = dict(line.split('=', 1) for line in (self.tmp / 'result.txt').read_text().splitlines() if '=' in line)
        log = (self.tmp / 'proxy.log').read_text(errors='replace')
        return code, hx_in, result, log


@pytest.fixture
def setup(binaries, tools, tmp_path):
    s = Setup(binaries, tools, tmp_path)
    yield s
    if s.harness.poll() is None:
        s.until.write_text('stop')
        s.harness.wait(30)
    s.floor.close()


def check_hx_edit_untouched(s, hx_in):
    """HX Edit got the Floor's frames for it, in order, each transfer whole, and none of the bridge's."""
    got = [t for err, t in hx_in if err == 0]
    assert len(got) > 50
    assert got == s.floor.hx_sent[:len(got)], 'HX Edit saw a change'
    assert not any(header(t)['dst'] in step1.BRIDGE_RANGE for t in got)
    with s.floor.lock:
        theirs = [f for f in s.floor.out if header(f)['src'] not in step1.BRIDGE_RANGE]
    assert theirs == [frame(h, p, 0x21, 1, syn=True) for h, p in HX_HOSTS], "HX Edit's own frames changed"


def fins(frames, src):
    return [f for f in frames if header(f)['src'] == src and header(f)['flags'] is not None
            and header(f)['flags'] & 0x02]


def test_the_pipe_run_passes_and_hx_edit_sees_nothing_of_it(setup):
    done = setup.step1('--seconds', '3')
    assert done.returncode == 0, done.stdout + done.stderr
    assert 'PASS' in done.stdout and 'PIPE' in done.stdout
    bridge = setup.floor.bridge_out()
    assert all(header(f)['src'] == BRIDGE and header(f)['dst'] == BRIDGE_PORT & 0x3FF for f in bridge)
    assert header(bridge[0])['type'] == 2, 'the first frame is the SYN'
    assert len(fins(bridge, BRIDGE)) == 1 and fins(bridge, BRIDGE)[0] == bridge[-1]
    assert done.stdout.count('-- reply bridge 0x17') > 5 and done.stdout.count('-- reply bridge 0x4f') > 5
    code, hx_in, result, log = setup.finish()
    assert code == 0, result
    check_hx_edit_untouched(setup, hx_in)
    assert result.get('free_ok') == '1' and result.get('pipe_after_free') == 'gone'
    assert 'refused' not in log and 'bridge closed' not in log


def test_pipelined_requests_pass(setup):
    done = setup.step1('--seconds', '2', '--pipeline')
    assert done.returncode == 0, done.stdout + done.stderr
    assert 'pipelined' in done.stdout and 'PASS' in done.stdout
    code, hx_in, result, _log = setup.finish()
    assert code == 0, result
    check_hx_edit_untouched(setup, hx_in)


def test_a_killed_client_gets_its_stream_closed_and_a_rerun_works(setup):
    """The client dies without a FIN (worse than Ctrl+C, which sends one): the proxy sends it. Then a new run opens the
    bridge stream again."""
    client = setup.step1('--seconds', '60', wait=False)
    end = time.monotonic() + 20
    while sum(1 for f in setup.floor.bridge_out() if len(f) > 16) < 6:      # the select and a few requests
        assert time.monotonic() < end and client.poll() is None, 'the client did not get going'
        time.sleep(0.05)
    client.kill()
    client.communicate(timeout=10)
    end = time.monotonic() + 10
    while not fins(setup.floor.bridge_out(), BRIDGE):
        assert time.monotonic() < end, 'nobody closed the killed client\'s stream'
        time.sleep(0.05)
    assert len(fins(setup.floor.bridge_out(), BRIDGE)) == 1
    again = setup.step1('--seconds', '1')
    assert again.returncode == 0, again.stdout + again.stderr
    assert 'PASS' in again.stdout
    code, hx_in, result, log = setup.finish()
    assert code == 0, result
    check_hx_edit_untouched(setup, hx_in)
    assert len(fins(setup.floor.bridge_out(), BRIDGE)) == 2


def test_ctrl_c_still_closes_the_stream_through_the_pipe(setup, tmp_path, capsys):
    """Live step 4: Ctrl+C during a run. The run stops as "interrupted" and sends its own FIN through the pipe."""
    import _thread
    timer = threading.Timer(1.5, _thread.interrupt_main)
    timer.start()
    try:
        code = step1.main(['--pipe', '--bridge-port', '0x%04X' % BRIDGE_PORT, '--floor-tools', str(AUTO.parents[2]),
                           '--pipe-name', setup.pipe, '--interval', '0.05', '--seconds', '30',
                           '--log', str(tmp_path / 'step1-ctrl-c.log')])
    finally:
        timer.cancel()
    printed = capsys.readouterr().out
    assert code == 1 and 'STOP: interrupted' in printed
    assert '-- FIN bridge (host 0x10f0)' in printed
    end = time.monotonic() + 5
    while not fins(setup.floor.bridge_out(), BRIDGE):
        assert time.monotonic() < end, 'no FIN reached the Floor'
        time.sleep(0.05)
    code, hx_in, result, log = setup.finish()
    assert code == 0, result
    assert len(fins(setup.floor.bridge_out(), BRIDGE)) == 1
    check_hx_edit_untouched(setup, hx_in)
