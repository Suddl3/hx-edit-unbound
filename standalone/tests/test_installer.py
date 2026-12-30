"""The installer the player chose: checked before anything is unpacked, never run. The real one: HXU_TEST_INSTALLER."""
import contextlib
import sys

import pytest
import real_data
from hx_doubles import EXE, RES, as_installer, known
from hxhost import installer
from hxhost.installer import YAMAHA, NotSigned, WrongFile, read_installer
from hxhost.savedhx import SavedHxEdit
from made_installer import made


@pytest.fixture
def chosen(tmp_path, monkeypatch):
    """The words a file is refused with, or its version and files. by: who signed it, or why nobody."""
    known(monkeypatch)

    def choose(data, by=YAMAHA):
        def signer_of(_file, _path):
            if isinstance(by, Exception):
                raise by
            return by
        monkeypatch.setattr(installer, 'signer_of', signer_of)
        monkeypatch.setattr(installer, 'held', lambda path: contextlib.closing(open(path, 'rb')))
        file = tmp_path / 'chosen.exe'
        file.write_bytes(data)
        try:
            version, files = read_installer(file)
            return version, dict(files)
        except WrongFile as error:
            return str(error)
    return choose


def test_the_needed_files_come_out_of_it(chosen):
    assert chosen(made(as_installer())) == ((3, 82), {'res/' + name: data for name, data in RES.items()})


def test_what_is_not_line_6s_is_refused_before_it_is_read(chosen, monkeypatch):
    monkeypatch.setattr(installer, 'Nsis', lambda _data: pytest.fail('it was read'))
    refused = 'not signed by Line 6' if sys.platform == 'win32' else 'not the installer this editor knows'
    assert refused in chosen(made(as_installer()), 'Somebody Else, Inc.')
    assert refused in chosen(made(as_installer()), NotSigned('no', False))
    assert 'damaged' in chosen(made(as_installer()), NotSigned('bad digest', True))


def test_another_installer_of_line_6_is_refused(chosen):
    assert 'not the installer of HX Edit' in chosen(b'MZ no installer')
    assert 'not the installer of HX Edit' in chosen(made({'Updater/Updater.exe': EXE}))
    assert '3.82' in (said := chosen(made(as_installer(EXE + b'!')))) and 'another version' in said
    assert 'could not be read' in chosen(made(as_installer(without=('res/Helix.sym',))))


def test_a_name_that_leads_elsewhere_is_left_alone(chosen):
    files = {**as_installer(), 'HX Edit/res/icons_models/..': b'x', 'HX Edit/res/icons_models/a:b.png': b'x', 'HX Edit/res/icons_models/deep/x.png': b'x'}
    assert set(chosen(made(files))[1]) == {'res/' + name for name in RES}


def test_the_real_installer_makes_the_copy_an_installation_makes(tmp_path):
    installed = real_data.path_of('HX_EDIT_DIR')
    version, files = read_installer(real_data.path_of('HXU_TEST_INSTALLER'))
    out, other = SavedHxEdit(tmp_path / 'a'), SavedHxEdit(tmp_path / 'b')
    out.keep(files, version)
    other.keep_folder(installed, version)
    assert (out.folder / 'record.json').read_bytes() == (other.folder / 'record.json').read_bytes() and out.version() == version
