"""The reader of HX Edit's installer: on a made-up one, and on the real one where HXU_TEST_INSTALLER names it."""
import pytest
import real_data
from hxhost.nsis import MOST, Nsis, NotReadable
from made_installer import EXTRACT, made

FILES = {'HX Edit/HX Edit.exe': b'program' * 99, 'HX Edit/res/Helix.sym': b'[]', 'HX Edit/res/icons_models/A.png': b'\x89PNG', 'Tools/x.dll': b''}


def test_every_file_is_read_under_its_folder():
    read = Nsis(made(FILES))
    assert {name: read.read(name) for name in read.names} == FILES


@pytest.mark.parametrize('data', [b'', b'MZ' * 5000, made(FILES)[:-20], made(FILES)[:1100], made(FILES).replace(b'NullsoftInst', b'NullsoftInsu')])
def test_what_is_no_such_installer_or_not_whole_is_refused(data):
    with pytest.raises(NotReadable):
        Nsis(data)


def test_every_byte_changed_is_read_or_refused_and_nothing_else():
    whole = made(FILES)
    for at in range(1024, len(whole)):
        data = bytearray(whole)
        data[at] ^= 0xff
        try:
            read = Nsis(bytes(data))
            for name in read.names:
                read.read(name)
        except NotReadable:
            pass


def test_a_place_outside_the_file_is_refused():
    read = Nsis(made(FILES, more=[(EXTRACT, 0, 0, 1 << 30, 0, 0, 0)]))
    with pytest.raises(NotReadable):
        read.read('')


def test_a_file_that_unpacks_to_more_than_any_of_hx_edits_is_refused():
    read = Nsis(made({'HX Edit/big': bytes(MOST + 1)}))
    with pytest.raises(NotReadable):
        read.read('HX Edit/big')


def test_two_files_of_one_name_are_refused_when_read():
    twice = Nsis(made({'HX Edit/a': b'one'}, more=[(EXTRACT, 0, 0, 0, 0, 0, 0), (EXTRACT, 0, 0, 7, 0, 0, 0)]))
    with pytest.raises(NotReadable):
        twice.read('')


def test_the_real_installer_holds_what_it_installs():
    installer, installed = real_data.path_of('HXU_TEST_INSTALLER'), real_data.path_of('HX_EDIT_DIR')
    read = Nsis(installer.read_bytes())
    files = [p for p in installed.rglob('*') if p.is_file()]
    assert len(files) > 500
    assert [str(p) for p in files if read.read('HX Edit/' + p.relative_to(installed).as_posix()) != p.read_bytes()] == []
