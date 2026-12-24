"""The launcher's test-only setting for the link bridge's proxy WinUSB.dll (src/link_proxy.py). Nothing here launches HX
Edit or opens USB."""
import hashlib
from pathlib import Path
import struct
import sys

import pytest

SRC = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(SRC))
import link_proxy  # noqa: E402


def pe(machine=0x014C, characteristics=0x2102):
    """A minimal PE header: MZ, e_lfanew 0x40, PE signature, machine, characteristics."""
    data = bytearray(0x200)
    data[:2] = b'MZ'
    struct.pack_into('<I', data, 0x3C, 0x40)
    data[0x40:0x44] = b'PE\0\0'
    struct.pack_into('<H', data, 0x44, machine)
    struct.pack_into('<H', data, 0x56, characteristics)
    return bytes(data)


# (link_proxy accepts a launch only beside the user's own Local AppData, the Windows shell's known folder: elsewhere
# it has none and refuses every launch as "for test launches only", so what these check is Windows')
WINDOWS = pytest.mark.skipif(sys.platform != 'win32', reason="needs Windows' own Local AppData (link_proxy)")


@pytest.fixture
def dll(tmp_path):
    path = tmp_path / 'built' / 'WinUSB.dll'
    path.parent.mkdir()
    path.write_bytes(pe())
    return path


def env(dll, tmp_path, **changes):
    base = {link_proxy.SETTING: str(dll), link_proxy.HASH_SETTING: hashlib.sha256(dll.read_bytes()).hexdigest(),
            link_proxy.COPY_SETTING: str(tmp_path / 'copy'), 'LOCALAPPDATA': str(tmp_path / 'test-appdata')}
    base.update(changes)
    return {k: v for k, v in base.items() if v is not None}


def test_nothing_without_the_setting():
    assert link_proxy.requested({}) is None
    assert link_proxy.requested({link_proxy.COPY_SETTING: 'x', link_proxy.HASH_SETTING: '0' * 64}) is None


@WINDOWS
def test_a_test_launch_gets_the_proxy(dll, tmp_path):
    path, digest = link_proxy.requested(env(dll, tmp_path))
    assert path == dll.resolve() and digest == hashlib.sha256(pe()).hexdigest()
    copy = tmp_path / 'copy' / 'HX Edit NAM'
    copy.mkdir(parents=True)
    placed = link_proxy.place(copy, (path, digest))
    assert placed == copy / 'WinUSB.dll' and placed.read_bytes() == pe()


@pytest.mark.parametrize('changes, why', [
    ({link_proxy.COPY_SETTING: None}, 'test launches only'),
    ({link_proxy.COPY_SETTING: '  '}, 'test launches only'),
    pytest.param({link_proxy.HASH_SETTING: None}, 'SHA-256', marks=WINDOWS),
    pytest.param({link_proxy.HASH_SETTING: 'abc'}, 'SHA-256', marks=WINDOWS),
    pytest.param({link_proxy.HASH_SETTING: '0' * 64}, 'not the expected', marks=WINDOWS),
])
def test_refused(dll, tmp_path, changes, why):
    with pytest.raises(link_proxy.ProxyRefused, match=why):
        link_proxy.requested(env(dll, tmp_path, **changes))


@pytest.mark.parametrize('variant', [lambda own: own, pytest.param(lambda own: own.upper(), marks=WINDOWS),
                                     lambda own: own + '\\', lambda own: own.replace('\\', '/')])
def test_refused_with_the_users_own_appdata(dll, tmp_path, variant):
    own = str(tmp_path / 'Users' / 'nick' / 'AppData' / 'Local')
    with pytest.raises(link_proxy.ProxyRefused, match='LOCALAPPDATA'):
        link_proxy.requested(env(dll, tmp_path, LOCALAPPDATA=variant(own)), own=own)
    with pytest.raises(link_proxy.ProxyRefused, match='LOCALAPPDATA'):
        link_proxy.requested(env(dll, tmp_path, LOCALAPPDATA=None), own=own)
    assert link_proxy.requested(env(dll, tmp_path), own=own)        # a test folder: accepted


@pytest.mark.skipif(sys.platform != 'win32', reason='the shell known folder is Windows only')
def test_the_users_own_appdata_is_found():
    own = link_proxy.own_local_appdata()
    assert own and Path(own).is_dir() and own.lower().endswith('local')


@WINDOWS
def test_refused_without_the_file(dll, tmp_path):
    with pytest.raises(link_proxy.ProxyRefused, match='no file'):
        link_proxy.requested(env(dll, tmp_path, **{link_proxy.SETTING: str(tmp_path / 'missing.dll')}))


@WINDOWS
@pytest.mark.parametrize('data', [pe(machine=0x8664), pe(characteristics=0x0102), b'not a dll' * 20])
def test_refused_unless_a_32_bit_dll(tmp_path, data):
    path = tmp_path / 'WinUSB.dll'
    path.write_bytes(data)
    with pytest.raises(link_proxy.ProxyRefused, match='32-bit DLL'):
        link_proxy.requested(env(path, tmp_path))


@WINDOWS
def test_a_file_changed_after_the_check_is_not_left_in_the_copy(dll, tmp_path):
    proxy = link_proxy.requested(env(dll, tmp_path))
    dll.write_bytes(pe() + b'x')
    copy = tmp_path / 'copy'
    copy.mkdir()
    with pytest.raises(link_proxy.ProxyRefused, match='does not match'):
        link_proxy.place(copy, proxy)
    assert not (copy / 'WinUSB.dll').exists()


@pytest.mark.parametrize('name', ['WinUSB.dll', 'winusb.dll', 'WINUSB.DLL'])
def test_an_everyday_launch_refuses_a_copy_with_a_winusb(tmp_path, name):
    (tmp_path / name).write_bytes(b'x')
    with pytest.raises(link_proxy.ProxyRefused, match='neither HX_EDIT_WINUSB_PROXY nor settings.json "linkBridge" asked'):
        link_proxy.check_clean(tmp_path)


def test_an_everyday_copy_is_clean(tmp_path):
    (tmp_path / 'HX Edit NAM.exe').write_bytes(b'x')
    (tmp_path / 'libusbK.dll.txt').write_bytes(b'x')
    link_proxy.check_clean(tmp_path)


def test_the_trace_line_names_the_proxy_settings(tmp_path):
    line = link_proxy.describe(tmp_path / 'WinUSB.dll', 'ab' * 32,
                               {'HXU_BRIDGE_OFF': '1', 'HXU_PROXY_LOG': 'p.log', 'PATH': 'x'})
    assert line['event'] == 'winusb-proxy' and line['settings'] == {'HXU_BRIDGE_OFF': '1', 'HXU_PROXY_LOG': 'p.log'}


def test_the_launcher_checks_the_setting_before_it_talks_to_the_floor():
    """requested() runs before the Floor is asked anything and before the copy is made; the copy is checked right after
    prepare_copy, either way."""
    text = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
    main = text[text.index('\ndef main():'):]
    asked = main.index('link_proxy.requested()')
    assert asked < main.index('floor_firmware.detect(') and asked < main.index('prepare_copy(workspace')
    after = main[main.index('prepare_copy(workspace'):]
    assert after.index('link_proxy.place(') < after.index('run_editor(')
    assert after.index('link_proxy.check_clean(') < after.index('run_editor(')


# ------------------------------------------------------------------------------------------------- the proxy's log
ABORT = b'WinUsb_AbortPipe on the IN pipe: HX Edit\'s reads cancelled, the proxy\'s own go on'


def stamp(ms):
    return b'%02d:%02d:%02d.%03d' % (ms // 3600000 % 24, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def soak_log(aborts=17272):
    """A log shaped like the 2026-12-14 soak's after 35 minutes: the useful lines, then an abort every 100 ms."""
    start = 10 * 3600000 + 9 * 60000
    lines = [stamp(start) + b' [4120] proxy 6F2A0000 loaded in process 9000; real WinUSB C:\\Windows\\SysWOW64\\winusb.dll: '
             b'loaded; pinned',
             stamp(start + 900) + b' [4120] WinUsb_Initialize: device 0e41:4248',
             stamp(start + 950) + b' [4120] bridge started on interface 00A1B2C3',
             stamp(start + 960) + b' [5132] pipe \\\\.\\pipe\\hx-unbound-floor-link: open (error 0)',
             stamp(start + 70000) + b' [5132] client connected']
    lines += [stamp(start + 71000 + 100 * k) + b' [4120] ' + ABORT for k in range(aborts)]
    end = start + 71000 + 100 * aborts
    lines += [stamp(end + 5) + b' [5132] client gone',
              stamp(end + 9) + b' [4120] bridge stopped: 90000 IN transfers, 88000 to HX Edit, 2000 frames to the client, '
              b'0 dropped']
    return b''.join(line + b'\r\n' for line in lines), lines


def test_a_run_of_the_same_line_keeps_its_first_and_a_count_and_every_other_line_stays():
    data, lines = soak_log()
    assert len(data) > 1_500_000                                   # (the soak's 1.78 MB, near enough)
    text = link_proxy.compacted(data)
    kept = text.splitlines()
    assert len(text) < 2000
    for line in lines:
        if ABORT not in line:
            assert line in kept
    assert sum(ABORT in line for line in kept) == 1
    count = [line for line in kept if b'[launcher]' in line]
    assert count == [lines[5 + 17272 - 1][:12] + b' [launcher] the line above 17271 more times, until here']
    assert kept.index(count[0]) == kept.index(lines[5]) + 1        # (right after the first abort line, in time order)


def test_two_alike_lines_stay_as_they_are_and_other_lines_break_a_run():
    lines = [b'10:00:00.000 [1] a', b'10:00:00.100 [1] a', b'10:00:00.200 [1] b', b'10:00:00.300 [2] a',
             b'10:00:00.400 [1] a', b'10:00:00.500 [1] a', b'not a proxy line', b'not a proxy line']
    text = link_proxy.compacted(b'\r\n'.join(lines) + b'\r\n')
    assert text.splitlines() == lines[:3] + [lines[3], b'10:00:00.500 [launcher] the line above 2 more times, until '
                                                       b'here'] + lines[6:]


def test_the_newest_lines_are_kept_up_to_the_cap_from_a_line_start():
    lines = [b'10:00:%02d.%03d [1] line %d %s' % (n // 1000 % 60, n % 1000, n, b'x' * 60) for n in range(5000)]
    text = link_proxy.compacted(b'\r\n'.join(lines) + b'\r\n', keep=20_000)
    kept = text.splitlines()
    assert kept[0] == b"(older lines removed by HX Edit Unbound's launcher)"
    assert kept[-1] == lines[-1] and kept[1] in lines
    assert len(text) <= 20_000 + len(kept[0]) + 2


def test_tidy_log_rewrites_the_log_once_and_says_so(tmp_path):
    log = tmp_path / link_proxy.LOG_NAME
    data, _ = soak_log()
    log.write_bytes(data)
    line = link_proxy.tidy_log(log)
    assert line['event'] == 'winusb-proxy-log' and line['tidied'] is True
    assert line['bytes'] == len(data) and line['kept'] == log.stat().st_size < 2000
    assert link_proxy.tidy_log(log) is None                        # (nothing more to do: no trace line)
    assert not list(tmp_path.glob('*.tidying'))


@pytest.mark.skipif(sys.platform != 'win32', reason='Windows sharing rules')
def test_a_log_a_proxy_still_has_open_is_left_as_it_is(tmp_path):
    """The proxy opens it with _wfsopen(..., _SH_DENYNO): reading and writing shared, deleting not. Python's open shares
    the same way, so it stands in for the proxy here."""
    log = tmp_path / link_proxy.LOG_NAME
    data, _ = soak_log(aborts=50)
    log.write_bytes(data)
    with open(log, 'ab') as proxy:
        line = link_proxy.tidy_log(log)
        proxy.write(b'10:40:00.000 [4120] still writing\r\n')
    assert line['tidied'] is False
    assert log.read_bytes() == data + b'10:40:00.000 [4120] still writing\r\n'
    assert not list(tmp_path.glob('*.tidying'))


def test_a_log_path_set_by_hand_is_not_tidied(tmp_path):
    assert link_proxy.log_path({'HXU_PROXY_LOG': str(tmp_path / 'diag.log')}) is None
    (tmp_path / 'diag.log').write_bytes(soak_log(aborts=50)[0])
    assert link_proxy.tidy_log(environ={'HXU_PROXY_LOG': str(tmp_path / 'diag.log')}) is None
    assert link_proxy.tidy_log(environ={'HXU_PROXY_LOG': str(tmp_path / 'diag.log')}, path=None) is None
    assert (tmp_path / 'diag.log').read_bytes() == soak_log(aborts=50)[0]


def test_the_default_log_is_the_proxys_default():
    path = link_proxy.log_path({})
    assert path.name == 'hx-unbound-winusb-proxy.log' and path.parent.is_dir()


def test_the_launcher_tidies_the_log_with_no_hx_edit_running_and_after_it_closes():
    text = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
    main = text[text.index('\ndef main():'):]
    first = main.index('link_proxy.tidy_log()')
    assert main.index("Close the open HX Edit window") < first < main.index('prepare_copy(workspace')
    second = main.index('link_proxy.tidy_log()', first + 1)
    assert main.index('run_editor(') < second
