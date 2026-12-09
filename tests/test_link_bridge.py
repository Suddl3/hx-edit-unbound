"""The link bridge's proxy WinUSB.dll (src/link_bridge, docs/LINK_SHARING.md), offline: no Floor, no HX Edit.

A stub WinUSB plays the Floor's side from stock HX Edit's captured traffic. A harness drives the proxy the way HX
Edit's libusb does and acts as the bridge's client on the pipe. The captures come from the sanitized fixture, or from
the raw USBPcap files when HXU_CAPTURE_DIR names their folder. The tests need MSVC's x86 tools and skip without them.
HXU_TEST_PROXY=<a WinUSB.dll> runs them against that file (for example the link-bridge CI artifact) instead of a fresh
build; the stub and the harness are still built here."""
import os
from pathlib import Path
import struct
import subprocess
import sys
import uuid

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src' / 'link_bridge'))
sys.path.insert(0, str(ROOT / 'src' / 'link_bridge' / 'test'))
import build  # noqa: E402
import captures  # noqa: E402

pytestmark = pytest.mark.skipif(os.name != 'nt', reason='the proxy is a Windows DLL')

READ_LEN = 512
BRIDGE = 0x10F0
EDITOR_PORT = 0x03ED
ABORTED = 995                   # ERROR_OPERATION_ABORTED


@pytest.fixture(scope='module')
def binaries(tmp_path_factory):
    try:
        made = build.build(tmp_path_factory.mktemp('link_bridge'), tests=True)
    except build.BuildToolsMissing as error:
        pytest.skip(str(error))
    if GIVEN:
        made['WinUSB.dll'] = Path(GIVEN)
    return made


GIVEN = os.environ.get('HXU_TEST_PROXY')


FIXTURE = captures.read_fixture()
RAW_DIR = os.environ.get('HXU_CAPTURE_DIR')


def ins(events):
    return [t for d, t in events if d == captures.IN]


def outs(events):
    return [t for d, t in events if d == captures.OUT]


BUSY = max(FIXTURE, key=lambda n: len(ins(FIXTURE[n])))      # the capture with the most IN transfers


# ---- frames -----------------------------------------------------------------------------------------------

def frame(src, dst, flags, seq, payload=b'', window=0x1000, syn=False):
    """One transport frame with a stream header, padded to 4 bytes as the Floor sends them."""
    body = (struct.pack('<I', 256 << 16) if syn else b'') + struct.pack('<II', flags << 24 | seq << 8, window) + payload
    raw = struct.pack('<II', (2 if syn else 1) << 28 | 2 << 26 | len(body), src | dst << 16) + body
    return raw + b'\0' * (-len(raw) % 4)


def from_floor(seq, size, dst=BRIDGE):
    return frame(EDITOR_PORT, dst, 0x04, seq & 0xFF, bytes((seq + i) & 0xFF for i in range(size)))


def client_syn(src=BRIDGE, seq=1):
    return frame(src, EDITOR_PORT, 0x21, seq, syn=True)


def mix(transfers):
    """The transfers with frames for the bridge range mixed in: appended, put in front, and on their own.
    Returns (scenario transfers, the bridge frames in the order the Floor sent them)."""
    out, ours, seq = [], [], 1
    first = from_floor(0, 33)           # (one of the captures has no IN transfers at all)
    out.append(first)
    ours.append(first)
    for i, t in enumerate(transfers):
        if i % 4 == 1:
            f = from_floor(seq, 1 + i % 97, dst=BRIDGE + (i % 3 == 0) * 3)
            seq += 1
            if len(t) + len(f) <= READ_LEN:
                out.append(t + f)
                ours.append(f)
                continue
        if i % 7 == 3:
            f = from_floor(seq, 40)
            seq += 1
            if len(t) + len(f) <= READ_LEN:
                out.append(f + t)
                ours.append(f)
                continue
        out.append(t)
        if i % 9 == 5:
            pair = [from_floor(seq, 20), from_floor(seq + 1, 0)]
            seq += 2
            out.append(b''.join(pair))
            ours.extend(pair)
    return out, ours


# ---- running the harness ----------------------------------------------------------------------------------

def records(items):
    return b''.join(struct.pack('<I', len(x)) + x for x in items)


def scenario(steps):
    """steps: bytes (an IN transfer) or ('sleep', ms). Ends with 'the end'."""
    blob = bytearray(b'HXS1')
    for step in steps:
        if isinstance(step, tuple):
            blob += struct.pack('<BI', 2, step[1])
        else:
            blob += struct.pack('<BI', 1, len(step)) + step
    blob += struct.pack('<BI', 3, 0)
    return bytes(blob)


def run(binaries, tmp_path, steps, expect, client=(), hx=(), pid='4248', **options):
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / 'scenario.bin').write_bytes(scenario(steps))
    (tmp_path / 'client.bin').write_bytes(records(client))
    (tmp_path / 'hx.bin').write_bytes(records(hx))
    if 'reconnect' in options:
        (tmp_path / 'reconnect.bin').write_bytes(records(options.pop('reconnect')))
        options['reconnect'] = str(tmp_path / 'reconnect.bin')
    env = dict(os.environ, HXU_REAL_WINUSB=str(binaries['stub_winusb.dll']),
               HXU_STUB_SCENARIO=str(tmp_path / 'scenario.bin'), HXU_STUB_OUT=str(tmp_path / 'device_out.bin'),
               HXU_STUB_PID=pid, HXU_LINK_PIPE='\\\\.\\pipe\\hxu-test-' + uuid.uuid4().hex,
               HXU_PROXY_LOG=str(tmp_path / 'proxy.log'), HXU_PROXY_LOG_FRAMES=options.pop('log_frames', '1'))
    env.pop('HXU_BRIDGE_OFF', None)
    args = [str(binaries['bridge_harness.exe']), 'proxy=%s' % binaries['WinUSB.dll'], 'out=%s' % tmp_path,
            'expect=%d' % expect, 'readlen=%d' % READ_LEN, 'hx=%s' % (tmp_path / 'hx.bin')]
    if client or options.get('pipe'):
        args += ['pipe=1', 'client=%s' % (tmp_path / 'client.bin')]
    args += ['%s=%s' % (k, v) for k, v in options.items() if k != 'pipe']
    done = subprocess.run(args, env=env, capture_output=True, text=True, timeout=60)
    result = dict(line.split('=', 1) for line in (tmp_path / 'result.txt').read_text().splitlines() if '=' in line)
    hx_in, blob, off = [], (tmp_path / 'hx_in.bin').read_bytes(), 0
    while off < len(blob):
        err, n = struct.unpack_from('<II', blob, off)
        hx_in.append((err, blob[off + 8: off + 8 + n]))
        off += 8 + n
    pipe_in, dropped, blob, off = [], None, (tmp_path / 'pipe_in.bin').read_bytes(), 0
    while off < len(blob):
        (n,) = struct.unpack_from('<I', blob, off)
        if n == 0xFFFFFFFF:
            dropped = struct.unpack_from('<I', blob, off + 4)[0]
            break
        pipe_in.append(blob[off + 4: off + 4 + n])
        off += 4 + n
    device_out, blob, off = [], (tmp_path / 'device_out.bin').read_bytes(), 0
    while off < len(blob):
        (n,) = struct.unpack_from('<I', blob, off)
        device_out.append(blob[off + 4: off + 4 + n])
        off += 4 + n
    log = (tmp_path / 'proxy.log').read_text(errors='replace') if (tmp_path / 'proxy.log').exists() else ''
    return dict(code=done.returncode, result=result, hx_in=hx_in, pipe_in=pipe_in, dropped=dropped,
                device_out=device_out, log=log, stderr=done.stderr)


def check_clean_end(r):
    assert r['result'].get('forward_policy') == '1', 'a forwarded function lost its arguments'
    assert r['result'].get('forward_control') == '1', 'a forwarded function lost its arguments'
    assert r['result'].get('free_ok') == '1'
    assert r['result'].get('pipe_after_free') == 'gone'
    assert not any(v == 'STUCK' for k, v in r['result'].items() if k.startswith('left_read_'))


def is_subsequence(part, whole):
    it = iter(whole)
    return all(any(x == y for y in it) for x in part)


def fins(device_out, src):
    return [f for f in device_out if len(f) == 16 and struct.unpack_from('<I', f, 4)[0] & 0xFFFF == src
            and (struct.unpack_from('<I', f, 8)[0] >> 24) & 0x02]


# ---- the captures, unchanged ------------------------------------------------------------------------------

@pytest.mark.parametrize('name', sorted(FIXTURE))
def test_capture_replays_byte_for_byte(binaries, tmp_path, name):
    """No frames for the bridge: HX Edit gets back every IN transfer in its own grouping, and its OUT transfers reach
    the device unchanged."""
    events = FIXTURE[name]
    r = run(binaries, tmp_path, ins(events), len(ins(events)), hx=outs(events))
    assert r['code'] == 0, r
    assert [e for e, _ in r['hx_in']] == [0] * len(ins(events))
    assert [t for _, t in r['hx_in']] == ins(events)
    assert r['device_out'] == outs(events)
    assert r['result'].get('pipe_present') == '1'
    check_clean_end(r)


def test_one_read_at_a_time(binaries, tmp_path):
    events = FIXTURE[BUSY]
    r = run(binaries, tmp_path, ins(events), len(ins(events)), reads=1)
    assert r['code'] == 0, r
    assert [t for _, t in r['hx_in']] == ins(events)
    check_clean_end(r)


@pytest.mark.skipif(not RAW_DIR, reason='HXU_CAPTURE_DIR names no folder of raw captures')
def test_raw_captures_replay_byte_for_byte(binaries, tmp_path):
    for name, events in captures.read_folder(RAW_DIR).items():
        r = run(binaries, tmp_path / name, ins(events), len(ins(events)), hx=outs(events))
        assert r['code'] == 0, (name, r['result'])
        assert [t for _, t in r['hx_in']] == ins(events), name
        assert r['device_out'] == outs(events), name


# ---- the bridge -------------------------------------------------------------------------------------------

@pytest.mark.parametrize('name', sorted(FIXTURE))
def test_bridge_frames_reach_the_pipe_and_hx_edit_sees_none(binaries, tmp_path, name):
    events = FIXTURE[name]
    mixed, ours = mix(ins(events))
    assert ours
    syn = client_syn()
    r = run(binaries, tmp_path, [('sleep', 300)] + mixed, len(ins(events)), client=[syn], hx=outs(events),
            expect_pipe=len(ours))
    assert r['code'] == 0, r
    assert [t for _, t in r['hx_in']] == ins(events), 'HX Edit saw a change'
    assert r['pipe_in'] == ours
    assert is_subsequence(outs(events), r['device_out'])
    assert r['device_out'].count(syn) == 1
    # the client closed the pipe without a FIN: the proxy closes its stream
    fin = fins(r['device_out'], BRIDGE)
    assert len(fin) == 1 and (struct.unpack_from('<I', fin[0], 8)[0] >> 8) & 0xFF == 2
    assert r['device_out'].index(syn) < r['device_out'].index(fin[0])
    assert 'IN  -> bridge' in r['log']
    check_clean_end(r)


def test_frame_log_level_2_has_the_window_and_the_bytes(binaries, tmp_path):
    """HXU_PROXY_LOG_FRAMES=2 (diagnostics, session A's step 5): each frame's line also has its stream window edge and
    its first 64 bytes in hex, and nothing else changes."""
    events = FIXTURE[sorted(FIXTURE)[0]]
    mixed, ours = mix(ins(events))
    r = run(binaries, tmp_path, [('sleep', 300)] + mixed, len(ins(events)), client=[client_syn()], hx=outs(events),
            expect_pipe=len(ours), log_frames='2')
    assert r['code'] == 0, r
    assert [t for _, t in r['hx_in']] == ins(events)
    assert r['pipe_in'] == ours
    lines = [line for line in r['log'].splitlines() if 'IN  -> bridge' in line]
    assert len(lines) == len(ours)
    for line, f in zip(lines, ours):
        at = 12 if f[3] >> 4 == 2 else 8                 # (a SYN, type 2, has 4 more bytes before its stream header)
        win = struct.unpack_from('<I', f, at + 4)[0]
        assert ' win %08x ' % win in line, line
        assert line.endswith(' ' + f[:64].hex() + ('..' if len(f) > 64 else '')), line


def test_a_transfer_bigger_than_hx_edits_read_goes_in_whole_frames(binaries, tmp_path):
    """HX Edit's reads come in two sizes; the proxy reads with the bigger one. A transfer that doesn't fit the smaller
    read arrives split at a frame boundary, bytes unchanged."""
    x = from_floor(0, 20, dst=0x1003)
    a = from_floor(1, 300, dst=0x1003)
    b = from_floor(2, 150, dst=0x1003)
    r = run(binaries, tmp_path, [('sleep', 300), x, a + b], 3, reads=1, readlen_small=400)
    assert r['code'] == 0, r
    assert [t for _, t in r['hx_in']] == [x, a, b]


# ---- failing closed ---------------------------------------------------------------------------------------

def test_abort_mid_read_cancels_only_hx_edits_reads(binaries, tmp_path):
    t = ins(FIXTURE[BUSY])
    steps = [('sleep', 300), t[0], ('sleep', 800), t[1], t[2]]
    r = run(binaries, tmp_path, steps, 3, reads=1, abort_at=650)
    assert r['code'] == 0, r
    assert r['result'].get('abort_ok') == '1'
    assert r['hx_in'] == [(0, t[0]), (ABORTED, b''), (0, t[1]), (0, t[2])], 'data lost or reordered'
    check_clean_end(r)


def test_abort_with_two_reads_pending(binaries, tmp_path):
    t = ins(FIXTURE[BUSY])
    r = run(binaries, tmp_path, [('sleep', 600), t[0], t[1]], 2, reads=2, abort_at=300)
    assert r['code'] == 0, r
    assert r['hx_in'] == [(ABORTED, b''), (ABORTED, b''), (0, t[0]), (0, t[1])]


def test_a_garbled_in_transfer_fails_closed(binaries, tmp_path):
    t = ins(FIXTURE[BUSY])
    ours = from_floor(0, 12)
    garbled = b'\x13\x37' * 10
    later = from_floor(1, 8)
    steps = [('sleep', 300), t[0] + ours, ('sleep', 200), garbled, t[1] + later, t[2]]
    r = run(binaries, tmp_path, steps, 4, client=[client_syn()], expect_disconnect=1,
            reconnect=[client_syn(BRIDGE + 1)])
    assert r['code'] == 0, r
    assert [x for _, x in r['hx_in']] == [t[0], garbled, t[1], t[2]], 'HX Edit must get the garbled transfer as it came'
    assert r['pipe_in'] == [ours]
    assert r['dropped'] is not None
    assert len(fins(r['device_out'], BRIDGE)) == 1
    assert r['result'].get('reconnected') == '0', 'the pipe must stay closed'
    assert 'bridge closed' in r['log']
    check_clean_end(r)


def test_hx_edit_using_a_bridge_address_closes_the_bridge(binaries, tmp_path):
    t = ins(FIXTURE[BUSY])
    theirs = client_syn(BRIDGE + 1)
    r = run(binaries, tmp_path, [('sleep', 300), t[0], ('sleep', 300), t[1]], 2, pipe=1, hx=[theirs],
            expect_disconnect=1)
    assert r['code'] == 0, r
    assert theirs in r['device_out'], "HX Edit's own frame still goes out"
    assert r['dropped'] is not None
    assert 'HX Edit sent from a bridge address' in r['log']


def test_a_bad_client_frame_drops_the_client_but_not_the_bridge(binaries, tmp_path):
    t = ins(FIXTURE[BUSY])
    bad = frame(0x1001, EDITOR_PORT, 0x04, 5, b'not ours')
    good = client_syn(BRIDGE + 1)
    r = run(binaries, tmp_path, [('sleep', 300), t[0]], 1, client=[bad], expect_disconnect=1, reconnect=[good])
    assert r['code'] == 0, r
    assert bad not in r['device_out']
    assert r['result'].get('reconnected') == '1'
    assert good in r['device_out']
    assert len(fins(r['device_out'], BRIDGE + 1)) == 1, 'the second client left its stream open: the proxy closes it'


def test_another_device_is_only_forwarded(binaries, tmp_path):
    events = FIXTURE[BUSY]
    mixed, ours = mix(ins(events))
    r = run(binaries, tmp_path, mixed, len(mixed), pid='1234')
    assert r['code'] == 0, r
    assert [t for _, t in r['hx_in']] == mixed, 'nothing may be taken out for another device'
    assert r['result'].get('pipe_present') == '0'
    check_clean_end(r)


@pytest.mark.skipif(bool(GIVEN), reason='HXU_TEST_PROXY: a DLL built elsewhere, maybe by another MSVC version')
def test_the_build_is_reproducible(binaries, tmp_path):
    again = build.build(tmp_path)
    assert again['WinUSB.dll'].read_bytes() == binaries['WinUSB.dll'].read_bytes()


# ---- libusb loading WinUSB again ------------------------------------------------------------------------------------

def test_a_second_libusb_session_after_freelibrary_still_gets_the_proxy(binaries, tmp_path):
    """Live step 2 (2026-12-07): HX Edit's libusb loaded WinUSB, probed the Floor, freed the DLL, then loaded
    "WinUSB" again. The real winusb.dll, which the proxy had loaded and never freed, was still in the process under the
    same module name, so the second load got it and the bridge was gone. Here the real one is named winusb.dll too,
    the proxy is loaded by bare name from the program's folder, and the session after the probe must still be the
    proxy's, bridge included."""
    import shutil
    app, real = tmp_path / 'app', tmp_path / 'real'
    app.mkdir()
    real.mkdir()
    shutil.copy(binaries['bridge_harness.exe'], app / 'bridge_harness.exe')
    shutil.copy(binaries['WinUSB.dll'], app / 'WinUSB.dll')
    shutil.copy(binaries['stub_winusb.dll'], real / 'winusb.dll')
    events = FIXTURE[BUSY]
    mixed, ours = mix(ins(events))
    loaded = {'bridge_harness.exe': app / 'bridge_harness.exe', 'WinUSB.dll': 'WinUSB',
              'stub_winusb.dll': real / 'winusb.dll'}
    r = run(loaded, tmp_path / 'run', [('sleep', 300)] + mixed, len(ins(events)), client=[client_syn()],
            hx=outs(events), expect_pipe=len(ours), reload=1)
    assert r['result'].get('probe_freelibrary') == '1'
    assert Path(r['result'].get('module', '')).resolve() == (app / 'WinUSB.dll').resolve(), \
        'the session after the probe got %s, not the proxy' % r['result'].get('module')
    assert r['code'] == 0, r['result']
    assert [t for _, t in r['hx_in']] == ins(events)
    assert r['pipe_in'] == ours
    assert r['log'].count('bridge started') == 2
    assert '; pinned' in r['log']
    check_clean_end(r)
