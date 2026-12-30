"""Who signed a file, asked of Windows: the files are HX Edit's own on this PC (HX_EDIT_DIR) and changed copies of it."""
import sys

import pytest
import real_data

if sys.platform != 'win32':
    pytest.skip('Windows only', allow_module_level=True)
from hxhost.signature import YAMAHA, NotSigned, held, signer_of  # noqa: E402


def signer(path):
    with held(path) as file:
        return signer_of(file, path)


def test_line_6s_own_program_is_signed_by_yamaha():
    assert signer(real_data.path_of('HX_EDIT_DIR') / 'HX Edit.exe') == YAMAHA


def test_a_changed_copy_and_an_unsigned_file_are_refused(tmp_path):
    data = bytearray((real_data.path_of('HX_EDIT_DIR') / 'HX Edit.exe').read_bytes())
    data[len(data) // 2] ^= 1
    changed, plain = tmp_path / 'changed.exe', tmp_path / 'plain.exe'
    changed.write_bytes(data)
    plain.write_bytes(b'MZ made up')
    for path, damaged in ((changed, True), (plain, False)):
        with pytest.raises(NotSigned) as error:
            signer(path)
        assert error.value.damaged is damaged


def test_nobody_writes_into_a_file_while_it_is_held(tmp_path):
    path = tmp_path / 'a file.exe'
    path.write_bytes(b'one')
    with held(path) as file:
        with pytest.raises(OSError):
            path.open('r+b')
        assert file.read() == b'one'
    path.write_bytes(b'two')


def test_a_file_that_is_not_there_is_an_oserror(tmp_path):
    with pytest.raises(OSError), held(tmp_path / 'none.exe'):
        pass
