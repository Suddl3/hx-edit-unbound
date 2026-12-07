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
    ({link_proxy.HASH_SETTING: None}, 'SHA-256'),
    ({link_proxy.HASH_SETTING: 'abc'}, 'SHA-256'),
    ({link_proxy.HASH_SETTING: '0' * 64}, 'not the expected'),
])
def test_refused(dll, tmp_path, changes, why):
    with pytest.raises(link_proxy.ProxyRefused, match=why):
        link_proxy.requested(env(dll, tmp_path, **changes))


@pytest.mark.parametrize('variant', [lambda own: own, lambda own: own.upper(), lambda own: own + '\\',
                                     lambda own: own.replace('\\', '/')])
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


def test_refused_without_the_file(dll, tmp_path):
    with pytest.raises(link_proxy.ProxyRefused, match='no file'):
        link_proxy.requested(env(dll, tmp_path, **{link_proxy.SETTING: str(tmp_path / 'missing.dll')}))


@pytest.mark.parametrize('data', [pe(machine=0x8664), pe(characteristics=0x0102), b'not a dll' * 20])
def test_refused_unless_a_32_bit_dll(tmp_path, data):
    path = tmp_path / 'WinUSB.dll'
    path.write_bytes(data)
    with pytest.raises(link_proxy.ProxyRefused, match='32-bit DLL'):
        link_proxy.requested(env(path, tmp_path))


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
