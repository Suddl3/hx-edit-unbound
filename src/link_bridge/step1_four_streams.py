"""Step 1 of docs/LINK_SHARING.md: does the Floor serve a fourth stream, from a bridge address, next to HX Edit's three?

Read only, and no proxy: this opens the Floor's USB link itself, so HX Edit must be closed. It opens the three streams HX
Edit opens (editor, librarian and notify, from host addresses 0x1001..0x1003), then a fourth editor stream from 0x10F0.
For --seconds (60) it alternates 0x17 (current preset) on the first editor stream with 0x4f (the HX Unbound firmware's
identify) on the fourth, one request at a time, with heartbeats on all four and the notify stream read as it arrives.
Then it sends FIN on all four. Neither request changes anything on the Floor.

It stops at once on the first error or timeout (no reply within --timeout, a refused request, a FIN or a sequence gap
from the Floor) and still sends the FINs. A reply slower than --stall is logged as a stall and the run goes on.
Every packet, every reply and every stall goes to the log file, with the time since the start.

    python src/link_bridge/step1_four_streams.py --dry-run         prints the packets; no USB (a simulated Floor answers)
    python src/link_bridge/step1_four_streams.py --live            the real run: Floor on USB, HX Edit closed
    ... --bridge-port 0x03F1                                        the fourth stream to the bridge port of a Floor built
                                                                    with NAM_BRIDGE_PORT=1 (hx-unbound-floor), not 0x03ED
    python src/link_bridge/step1_four_streams.py --pipe --bridge-port 0x03F1
                                                                    step 2: HX Edit open in its test copy with the proxy
                                                                    WinUSB.dll; only the bridge stream, through the pipe

--pipe opens no USB. It talks to the proxy's pipe (hx-unbound-floor-link, or --pipe-name), one transport
frame per message each way, and opens only the bridge stream: HX Edit holds the other three. It needs the pipe to exist
(the proxy makes it once HX Edit has the Floor open) instead of needing HX Edit closed.

Exit code 0: both editor streams answered throughout (with --pipe: the bridge stream). 1: stopped on an error. 2: not
started (HX Edit open, or with --pipe no pipe; no Floor tools, no Floor). The Floor tools (hx_ctl, hx_dfu_reboot) come from an hx-unbound-floor checkout: --floor-tools,
HX_UNBOUND_FLOOR, or ../hx-unbound-floor next to this repository.
"""
import argparse
import os
from pathlib import Path
import struct
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
PID_FLOOR = 0x4248
PIPE = r'\\.\pipe\hx-unbound-floor-link'
BRIDGE_RANGE = range(0x10F0, 0x10F4)        # the host addresses the proxy routes to the pipe (winusb_proxy.c)

# (name, host address, device port, service): HX Edit's three, in the order it opens them, then the bridge's.
STREAMS = [
    ('editor', 0x1001, 0x03ED, 6),
    ('librarian', 0x1002, 0x03EF, 2),
    ('notify', 0x1003, 0x03F0, 4),
    ('bridge', 0x10F0, 0x03ED, 6),
]
CMD_CURRENT, CMD_IDENTIFY = 0x17, 0x4F


# ---- the log ---------------------------------------------------------------------------------------------------------

class Tee:
    """stdout to the console and the log file, each line with the seconds since the start."""

    def __init__(self, path, console):
        self.file = open(path, 'w', encoding='utf-8')
        self.console = console
        self.start = time.monotonic()
        self.fresh = True

    def write(self, text):
        for part in text.splitlines(keepends=True):
            if self.fresh:
                stamp = '%8.3f  ' % (time.monotonic() - self.start)
                self.file.write(stamp)
                self.console.write(stamp)
            self.file.write(part)
            self.console.write(part)
            self.fresh = part.endswith('\n')
        self.file.flush()
        return len(text)

    def flush(self):
        self.file.flush()
        self.console.flush()

    def close(self):
        self.file.close()


# ---- the Floor tools -------------------------------------------------------------------------------------------------

def floor_tools(given=None):
    """helix-floor/floor/auto of the hx-unbound-floor checkout, or None."""
    for candidate in (given, os.environ.get('HX_UNBOUND_FLOOR'), ROOT.parent / 'hx-unbound-floor'):
        if candidate:
            auto = Path(candidate) / 'helix-floor' / 'floor' / 'auto'
            if (auto / 'hx' / 'hx_ctl.py').is_file():
                return auto.resolve()
    return None


def load_tools(auto, live):
    sys.path[:0] = [str(auto), str(auto / 'hx')]
    if live:
        import usb_backend  # noqa: F401  (libusb on Windows: libusb-package)
    import hx_ctl
    import hx_dfu_reboot
    return hx_ctl, hx_dfu_reboot


def hx_edit_names(names):
    """The process names that are an HX Edit: any whose name starts with "HX Edit" (HX Edit.exe, Nick's HX Edit NAM.exe,
    test builds), in any case."""
    return sorted({n for n in names if os.path.basename(n.strip()).lower().startswith('hx edit')})


def tasklist_names(csv_text):
    """Image names from `tasklist /FO CSV /NH` output."""
    import csv
    import io
    return [row[0] for row in csv.reader(io.StringIO(csv_text)) if row]


def running_hx_edits():
    """The running HX Edits' process names; None when the process list can't be read (then the live run refuses)."""
    try:
        if os.name == 'nt':
            done = subprocess.run(['tasklist', '/FO', 'CSV', '/NH'], capture_output=True, text=True)
            names = tasklist_names(done.stdout)
        else:
            done = subprocess.run(['ps', '-A', '-o', 'comm='], capture_output=True, text=True)
            names = done.stdout.splitlines()
    except OSError:
        return None
    if done.returncode or not names:
        return None
    return hx_edit_names(names)


# ---- the link bridge's pipe (--pipe) ----------------------------------------------------------------------------------

def pipe_exists(name):
    """Whether the named pipe exists, without connecting to it (the proxy's pipe takes one client)."""
    if os.name != 'nt':
        return False
    prefix = '\\\\.\\pipe\\'
    if not name.lower().startswith(prefix):
        return False
    try:
        return name[len(prefix):].lower() in {n.lower() for n in os.listdir(prefix)}
    except OSError:
        return False


class PipeLink:
    """The proxy's pipe with hx_dfu_reboot.UsbLink's write / read / purge / close: one transport frame per message each
    way. The proxy sends each frame on the Floor's USB link as one OUT transfer and hands back the frames addressed to
    the bridge range."""

    mtu = 512                           # the Floor's bulk packet size, as UsbLink reads it (the SYN carries it)

    def __init__(self, hxu, name=PIPE):
        from multiprocessing.connection import Client
        self.hxu, self.name = hxu, name
        self.conn = Client(name, family='AF_PIPE')      # (no authentication: the proxy's pipe is this user's only)
        print('pipe %s: connected' % name)

    def write(self, data, what):
        print('OUT pipe    %3d bytes  %-26s %s' % (len(data), what, self.hxu.hexs(data)))
        try:
            self.conn.send_bytes(data)
        except (OSError, EOFError) as error:
            raise self.hxu.ProtocolError('the bridge pipe closed while writing: %s' % (error or 'ended by the proxy'))

    def read(self, timeout_ms=100):
        try:
            if not self.conn.poll(timeout_ms / 1000):
                return b''
            b = self.conn.recv_bytes()
        except (OSError, EOFError) as error:
            raise self.hxu.ProtocolError('the bridge pipe closed: %s' % (error or 'ended by the proxy'))
        print('IN  pipe    %3d bytes  %-26s %s' % (len(b), '', self.hxu.hexs(b)))
        return b

    def purge(self, seconds=1.0):
        end = time.monotonic() + seconds
        n = 0
        while time.monotonic() < end:
            if self.conn.poll(0.05):
                n += len(self.conn.recv_bytes())
        if n:
            print('purged %d stale bytes from the pipe' % n)

    def close(self):
        self.conn.close()


# ---- a simulated Floor for --dry-run ---------------------------------------------------------------------------------

class DryFloor:
    """Prints every OUT transfer, and answers like the Floor: SYN, service select, 0x17 and 0x4f. No USB."""

    mtu = 512

    def __init__(self, hxu, msgpack):
        self.hxu, self.msgpack = hxu, msgpack
        self.queue = []
        self.streams = {}
        print('[dry-run] no USB access; IN transfers below are simulated')

    def _send(self, st, flags, data=b'', syn=False):
        hxu = self.hxu
        st['seq'] = (st['seq'] + 1) & 0xFF
        sh = hxu.stream_hdr(flags, st['seq'], 0x2000 + st['consumed'])
        body = (struct.pack('<I', self.mtu << 16) if syn else b'') + sh + data
        self.queue.append(hxu.pad4(hxu.transport_hdr(2 if syn else 1, len(body), st['port'], st['host']) + body))

    def _reply(self, st, svc, payload):
        message = struct.pack('<HHI', 0, svc, len(payload)) + payload
        for i in range(0, len(message), self.mtu - 16):
            self._send(st, self.hxu.F_DATA, message[i:i + self.mtu - 16])

    def write(self, data, what):
        hxu = self.hxu
        print('OUT ep 0x01 %3d bytes  %-26s %s' % (len(data), what, hxu.hexs(data)))
        for m in hxu.parse_in_transfer(data):
            if m['flags'] is None:
                continue
            if m['flags'] & hxu.F_SYN:
                st = self.streams[m['src']] = dict(host=m['src'], port=m['dst'], seq=0, rx=b'', consumed=0)
                self._send(st, hxu.F_SYN, syn=True)
                continue
            st = self.streams.get(m['src'])
            if st is None:
                continue
            if m['flags'] & hxu.F_FIN:
                del self.streams[m['src']]
                continue
            if m['flags'] & hxu.F_DATA:
                st['rx'] += m['data']
            while len(st['rx']) >= 8:
                _a, svc, n = struct.unpack_from('<HHI', st['rx'])
                if len(st['rx']) < 8 + n:
                    break
                body, st['rx'] = st['rx'][8:8 + n], st['rx'][8 + n:]
                st['consumed'] += 8 + n
                if not st.get('selected'):
                    st['selected'] = True
                    self._send(st, hxu.F_DATA, struct.pack('<HHIB', 0, 0, 1, svc))
                    continue
                req = self.msgpack.unpackb(body, strict_map_key=False)
                cmd = req.get(0x64)
                if cmd == CMD_CURRENT:
                    result = {0x6B: 0, 0x6C: 3, 0x6D: b'Dry Run'}
                elif cmd == CMD_IDENTIFY:
                    result = {b'fmt': 1, b'ver': 1, b'feat': [b'dry'], b'mf': bytes(64)}
                else:
                    result = None
                self._reply(st, svc, self.msgpack.packb({0x66: req.get(0x66), 0x67: 0 if result else 255,
                                                         0x68: result or {0x6F: 1}}, use_bin_type=False))

    def read(self, timeout_ms=100):
        if not self.queue:
            time.sleep(min(timeout_ms, 10) / 1000)
            return b''
        b = self.queue.pop(0)
        print('IN  ep 0x81 %3d bytes  %-26s %s' % (len(b), '(simulated)', self.hxu.hexs(b)))
        return b

    def purge(self, seconds=1.0):
        print('[dry-run] would drain the IN endpoint for %.1f s' % seconds)

    def close(self):
        print('[dry-run] would release the USB interface')


# ---- the run ---------------------------------------------------------------------------------------------------------

class Stop(Exception):
    pass


def open_stream(hx_ctl, hxu, link, name, local, remote, svc, timeout):
    """One stream with the service-select handshake, as hx_ctl.Channel opens it but with no SYN retry: a fourth stream
    the Floor refuses must show up as a refusal, not be re-tried."""
    print('-- opening %s: host 0x%04x -> port 0x%04x, service %d' % (name, local, remote, svc))
    ch = hx_ctl.Channel.__new__(hx_ctl.Channel)
    # (everything Channel.__init__ sets, as it would: its reads rely on them. bridge, since hx-unbound-floor #56's stall
    # nudge: True for a stream through the proxy's pipe, as the tools' own bridge Channel; older tools never read it.
    # tests/test_link_bridge_step1_channel.py checks this list against the Floor tools' __init__)
    ch.link, ch.svc, ch.verbose, ch.timeout, ch.seq, ch.log = link, svc, True, timeout, 0, []
    ch.bridge = isinstance(link, PipeLink)
    ch.st = hxu.Stream(link, local, remote, heartbeat=True)
    ch.st.connect(timeout)
    hx_ctl._STREAMS.append(ch.st)
    ch._write(struct.pack('<HHIB', 1, svc, 1, svc))
    a, s, body = ch._read_msg(timeout)
    if body != bytes([svc]):
        raise Stop('%s: unexpected service-select reply %r' % (name, (a, s, body)))
    print('-- %s open' % name)
    return ch


def describe(cmd, rep):
    if not isinstance(rep, dict):
        return repr(rep)[:120]
    if cmd == CMD_CURRENT:
        name = rep.get(0x6D)
        name = name.decode('ascii', 'replace').rstrip('\0') if isinstance(name, bytes) else name
        return 'setlist %s preset %s %r' % (rep.get(0x6B), rep.get(0x6C), name)
    keys = {(k.decode() if isinstance(k, bytes) else k): v for k, v in rep.items()}
    mf = keys.get('mf')
    return 'keys %s ver %s feat %s mf %s' % (sorted(keys), keys.get('ver'), keys.get('feat'),
                                     '%d bytes' % len(mf) if isinstance(mf, bytes) else mf)


def read_notify(ch):
    """The notify messages that have fully arrived, without waiting."""
    while len(ch.st.rxbuf) >= 8:
        _a, _s, n = struct.unpack_from('<HHI', ch.st.rxbuf)
        if len(ch.st.rxbuf) < 8 + n:
            break
        _a, _s, body = ch._read_msg(ch.timeout)
        print('-- notify: %d bytes %s' % (len(body), body[:48].hex()))


OURS = 0xF000                           # request ids (0x66) for the second request of a pipelined pair: far from HX Edit's


def plan(names):
    """The two requests that alternate: [(stream, command)]."""
    if 'editor' in names and 'bridge' in names:
        return [('editor', CMD_CURRENT), ('bridge', CMD_IDENTIFY)]
    only = 'bridge' if 'bridge' in names else 'editor'
    return [(only, CMD_CURRENT), (only, CMD_IDENTIFY)]


def send_request(ch, cmd, rid, msgpack):
    req = msgpack.packb({0x66: rid, 0x64: cmd, 0x65: None}, use_bin_type=False)
    ch._write(struct.pack('<HHI', 1, ch.svc, len(req)) + req)


def read_reply(ch, timeout, msgpack):
    _a, _s, body = ch._read_msg(timeout)
    rep = msgpack.unpackb(body, raw=True, strict_map_key=False)
    if not isinstance(rep, dict):
        raise Stop('stream from 0x%04x: a reply that is not a map: %r' % (ch.st.local, rep))
    return rep


def pipelined(channels, pair, n, args, msgpack):
    """Both requests of a pair sent before either reply is read; the second gets id OURS + n. Returns {cmd: seconds}."""
    sent = []
    t0 = time.monotonic()
    for i, (name, cmd) in enumerate(pair):
        ch = channels[name]
        if i == 0:
            ch.seq = (ch.seq + 1) & 0x7FFF
            rid = ch.seq
        else:
            rid = OURS + (n & 0xFFF)
        send_request(ch, cmd, rid, msgpack)
        sent.append((name, cmd, rid))
    print('-- sent %s before reading a reply' % ', '.join('%s 0x%02x id 0x%04x' % s for s in sent))
    took, order = {}, []
    want = {rid: (name, cmd) for name, cmd, rid in sent}
    for name in dict.fromkeys(name for name, _cmd, _rid in sent):     # each stream once, in sending order
        for _ in range(sum(1 for s in sent if s[0] == name)):
            try:
                rep = read_reply(channels[name], args.timeout, msgpack)
            except Exception as error:
                raise Stop('%s: waiting for a pipelined reply after %.0f ms: %s'
                           % (name, (time.monotonic() - t0) * 1000, error))
            rid = rep.get(0x66)
            if rid not in want or want[rid][0] != name:
                raise Stop('%s: a reply with id %r, which this stream did not send (sent %s)' % (name, rid, sent))
            got_name, cmd = want.pop(rid)
            if rep.get(0x67) != 0:
                raise Stop('%s 0x%02x id 0x%04x refused: status %r' % (got_name, cmd, rid, rep.get(0x67)))
            took[cmd] = time.monotonic() - t0
            order.append('0x%04x' % rid)
            print('-- reply %s 0x%02x id 0x%04x in %.0f ms: %s'
                  % (got_name, cmd, rid, took[cmd] * 1000, describe(cmd, rep.get(0x68))))
    print('-- replies came in the order %s' % ', '.join(order))
    return took


def run(args, hx_ctl, hxu, link):
    import msgpack
    chosen = [s for s in STREAMS if s[0] in args.streams]
    chosen = [(n, args.bridge_host if n == 'bridge' else local, args.bridge_port if n == 'bridge' else remote, svc)
              for n, local, remote, svc in chosen]
    pair = plan(args.streams)
    channels = {}
    pending = None
    stats = {CMD_CURRENT: [], CMD_IDENTIFY: []}
    stalls = 0
    outcome = 0
    try:
        link.purge(0.5)
        for name, local, remote, svc in chosen:
            pending = (name, local, remote)
            channels[name] = open_stream(hx_ctl, hxu, link, name, local, remote, svc, args.timeout)
            pending = None
        print('-- %s open; %s 0x%02x and %s 0x%02x%s for %d s'
              % (', '.join('%s 0x%04x' % (n, l) for n, l, _r, _s in chosen), pair[0][0], pair[0][1], pair[1][0],
                 pair[1][1], ', pipelined' if args.pipeline else ', alternating', args.seconds))
        end = time.monotonic() + args.seconds
        turn = 0
        while time.monotonic() < end:
            if args.pipeline:
                took = pipelined(channels, pair, turn, args, msgpack)
            else:
                name, cmd = pair[turn % 2]
                t0 = time.monotonic()
                try:
                    rep = channels[name].request(cmd, timeout=args.timeout, pending_wait=0)
                except (hx_ctl.HxError, hxu.ProtocolError) as error:
                    raise Stop('%s 0x%02x after %.0f ms: %s' % (name, cmd, (time.monotonic() - t0) * 1000, error))
                if rep is hx_ctl.PENDING:
                    raise Stop('%s 0x%02x: the Floor answered "pending", not a result' % (name, cmd))
                took = {cmd: time.monotonic() - t0}
                print('-- reply %s 0x%02x #%d in %.0f ms: %s'
                      % (name, cmd, len(stats[cmd]) + 1, took[cmd] * 1000, describe(cmd, rep)))
            for cmd, seconds in took.items():
                stats[cmd].append(seconds)
                if seconds > args.stall:
                    stalls += 1
                    print('-- STALL: 0x%02x took %.0f ms (over %.0f ms)' % (cmd, seconds * 1000, args.stall * 1000))
            for ch in channels.values():
                if getattr(ch.st, 'error', None):
                    raise Stop('stream from 0x%04x: %s' % (ch.st.local, ch.st.error))
            if 'notify' in channels:
                read_notify(channels['notify'])
            next(iter(channels.values())).st.sleep(args.interval)     # polls the link: heartbeats for every stream
            if 'notify' in channels:
                read_notify(channels['notify'])
            turn += 1
    except KeyboardInterrupt:
        print('-- STOP: interrupted')
        outcome = 1
    except (Stop, hx_ctl.HxError, hxu.ProtocolError) as error:
        where = ' (while opening %s from 0x%04x to port 0x%04x)' % pending if pending else ''
        print('-- STOP%s: %s' % (where, error))
        outcome = 1
    finally:
        if pending:                     # its SYN went unanswered: close it anyway, so nothing half-open is left behind
            name, local, remote = pending
            print('-- FIN %s (host 0x%04x, never answered)' % (name, local))
            try:
                stream = hxu.Stream(link, local, remote, heartbeat=False)
                stream.tx_seq = 2
                stream._send(hxu.F_FIN, what='FIN')
            except Exception as error:
                print('   (could not send it: %s)' % error)
        for name in reversed(list(channels)):
            print('-- FIN %s (host 0x%04x)' % (name, channels[name].st.local))
            channels[name].close()
        link.close()
    for cmd, times in stats.items():
        if times:
            print('-- 0x%02x: %d replies, %.0f ms average, %.0f ms slowest'
                  % (cmd, len(times), 1000 * sum(times) / len(times), 1000 * max(times)))
        else:
            print('-- 0x%02x: no replies' % cmd)
    print('-- %d stall(s); %s' % (stalls, 'PASS: every stream opened and answered throughout' if outcome == 0
                                  else 'STOPPED: see the line marked STOP'))
    return outcome


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--dry-run', action='store_true', help='print the packets; no USB')
    mode.add_argument('--live', action='store_true', help='the real run (Floor on USB, HX Edit closed)')
    mode.add_argument('--pipe', action='store_true',
                      help='step 2: through the proxy\'s pipe while HX Edit (test copy, proxy WinUSB.dll) has the Floor; '
                           'the bridge stream only')
    parser.add_argument('--seconds', type=float, default=60)
    parser.add_argument('--interval', type=float, default=0.5, help='pause between requests, s')
    parser.add_argument('--timeout', type=float, default=5.0, help='stop when a reply takes longer, s')
    parser.add_argument('--stall', type=float, default=1.0, help='log a stall when a reply takes longer, s')
    parser.add_argument('--log', help='log file (default: link-step1-<time>.log in the current folder)')
    parser.add_argument('--floor-tools', help='the hx-unbound-floor checkout')
    parser.add_argument('--streams', default=None,
                        help='which streams to open, in this order of: editor (0x1001), librarian (0x1002), notify (0x1003),'
                             ' bridge (--bridge-host) [all four; with --pipe only bridge]')
    parser.add_argument('--pipe-name', default=os.environ.get('HXU_LINK_PIPE') or PIPE,
                        help='with --pipe: the proxy\'s pipe [HXU_LINK_PIPE, else %(default)s]')
    parser.add_argument('--bridge-host', type=lambda v: int(v, 0), default=0x10F0,
                        help='host address of the extra editor stream [0x10F0]')
    parser.add_argument('--bridge-port', type=lambda v: int(v, 0), default=0x03ED,
                        help='device port of the extra stream [0x03ED, the editor port]. 0x03F1 on a Floor built with'
                             ' hx-unbound-floor NAM_BRIDGE_PORT=1, which serves the editor a second time there')
    parser.add_argument('--pipeline', action='store_true',
                        help='send both requests of each pair before reading either reply; the second with id 0xF000+n')
    args = parser.parse_args(argv)
    if args.streams is None:
        args.streams = 'bridge' if args.pipe else 'editor,librarian,notify,bridge'
    args.streams = [n.strip() for n in args.streams.split(',') if n.strip()]
    if not args.streams or set(args.streams) - {s[0] for s in STREAMS}:
        parser.error('--streams takes editor, librarian, notify and bridge')
    if not {'editor', 'bridge'} & set(args.streams):
        parser.error('--streams needs editor or bridge: the requests go there')
    if args.pipe and args.streams != ['bridge']:
        parser.error('--pipe opens the bridge stream only: HX Edit holds the editor, librarian and notify streams')
    if args.pipe and args.bridge_host not in BRIDGE_RANGE:
        parser.error('--pipe needs --bridge-host in 0x10F0..0x10F3: the proxy sends nothing else to the pipe')

    if args.live:
        running = running_hx_edits()
        if running is None:
            print('error: cannot read the process list to check that HX Edit is closed', file=sys.stderr)
            return 2
        if running:
            print('error: HX Edit is running (%s). Close it first: this run opens the Floor\'s USB link itself.'
                  % ', '.join(running), file=sys.stderr)
            return 2
    if args.pipe and not pipe_exists(args.pipe_name):
        print('error: no link bridge pipe (%s). Start HX Edit from its test copy with the proxy WinUSB.dll, wait until it '
              'has connected to the Floor, then run this again.' % args.pipe_name, file=sys.stderr)
        return 2
    auto = floor_tools(args.floor_tools)
    if auto is None:
        print('error: no hx-unbound-floor checkout (give --floor-tools or set HX_UNBOUND_FLOOR)', file=sys.stderr)
        return 2
    log = Path(args.log or 'link-step1-%s%s.log' % (time.strftime('%Y%m%d-%H%M%S'),
                                                   '-dry' if args.dry_run else '-pipe' if args.pipe else ''))
    tee = Tee(log, sys.stdout)
    sys.stdout = tee
    try:
        print('link bridge step 1 (%s): %s' % ('dry run' if args.dry_run else 'PIPE' if args.pipe else 'LIVE',
                                               ' '.join(sys.argv)))
        print('floor tools: %s' % auto)
        hx_ctl, hxu = load_tools(auto, args.live)
        if args.dry_run:
            import msgpack
            link = DryFloor(hxu, msgpack)
        elif args.pipe:
            try:
                link = PipeLink(hxu, args.pipe_name)
            except OSError as error:                # gone since the check, or another client has it
                print('error: cannot connect to %s: %s' % (args.pipe_name, error))
                return 2
        else:
            try:
                link = hxu.UsbLink(PID_FLOOR, int(args.timeout * 1000), True)
            except SystemExit as error:             # UsbLink exits with a message when there is no Floor to claim
                print(error)
                return 2
        return run(args, hx_ctl, hxu, link)
    finally:
        print('log: %s' % log.resolve())
        sys.stdout = tee.console
        tee.close()


if __name__ == '__main__':
    sys.exit(main())
