"""The editor's own copy of HX Edit's files: only what is needed, and only used when it is whole."""
import json
from pathlib import Path

import pytest
from hx_doubles import EXE, NEWER, RES, install, known
from hxhost import folders
from hxhost.savedhx import NotEnough, SavedHxEdit


@pytest.fixture(autouse=True)
def versions(monkeypatch):
    known(monkeypatch)


def held(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob('*') if p.is_file()}


def test_only_the_needed_files_are_copied_and_noted(tmp_path):
    saved, theirs = SavedHxEdit(tmp_path / 'data'), install(tmp_path / 'HX Edit')
    assert saved.version() is None
    before = held(theirs)
    saved.keep_folder(theirs, (3, 82))
    files = held(saved.folder)
    record = json.loads(files.pop('record.json'))
    assert files == {'res/' + name: data for name, data in RES.items()}
    assert record['version'] == '3.82' and set(record['files']) == set(files) and all(len(h) == 64 for h in record['files'].values())
    assert saved.version() == (3, 82) and held(theirs) == before
    assert [p.name for p in (tmp_path / 'data').iterdir()] == [saved.folder.name]


@pytest.mark.parametrize('harm', [lambda f: (f / 'res/Helix.sym').write_bytes(b'other'), lambda f: (f / 'res/icons_models/A.png').unlink(),
                                  lambda f: (f / 'record.json').unlink(), lambda f: (f / 'record.json').write_text('{"version": "3.82", "files": {}}'),
                                  lambda f: (f / 'record.json').write_text('[1]'), lambda f: (f / 'record.json').write_bytes(b'\xff{'),
                                  lambda f: (f / 'record.json').write_text((f / 'record.json').read_text().replace('3.82', '3.81')),
                                  lambda f: (f / 'record.json').write_text('{"version": "3.82", "files": {"../../x": "0"}}')])
def test_a_copy_that_is_not_whole_or_not_known_is_none(tmp_path, harm):
    saved = SavedHxEdit(tmp_path / 'data')
    saved.keep_folder(install(tmp_path / 'HX Edit'), (3, 82))
    harm(saved.folder)
    assert saved.version() is None
    saved.keep_folder(tmp_path / 'HX Edit', (3, 82))
    assert saved.version() == (3, 82)


@pytest.mark.parametrize('gone', ['res/Helix.sym', 'res/HX_ModelCatalog.json', 'res/icons_category/C.png'])
def test_half_an_installation_is_not_kept_and_leaves_the_copy_there_is(tmp_path, gone):
    saved = SavedHxEdit(tmp_path / 'data')
    saved.keep_folder(install(tmp_path / 'HX Edit'), (3, 82))
    with pytest.raises(NotEnough):
        saved.keep_folder(install(tmp_path / 'half', NEWER, without=(gone,)), (3, 90))
    assert saved.version() == (3, 82)


def test_a_guide_is_no_must(tmp_path):
    saved = SavedHxEdit(tmp_path / 'data')
    saved.keep_folder(install(tmp_path / 'HX Edit', without=("res/HX Edit Pilot's Guide.pdf",)), (3, 82))
    assert saved.version() == (3, 82)


def test_an_installation_that_changes_meanwhile_is_not_kept(tmp_path):
    saved, theirs = SavedHxEdit(tmp_path / 'data'), install(tmp_path / 'HX Edit')
    with pytest.raises(NotEnough):
        saved.keep_folder(theirs, (3, 82), wait=lambda: (theirs / 'res/icons_models/new.png').write_bytes(b'n'))
    assert saved.version() is None


def test_a_copy_that_cannot_be_put_in_place_leaves_the_one_there_is(tmp_path, monkeypatch):
    saved, theirs, rename = SavedHxEdit(tmp_path / 'data'), install(tmp_path / 'HX Edit'), Path.rename
    saved.keep_folder(theirs, (3, 82))
    monkeypatch.setattr('hxhost.savedhx.time.sleep', lambda _s: None)

    def busy(self, to):
        if self.name.endswith('.new'):
            raise PermissionError('looked at')
        return rename(self, to)
    monkeypatch.setattr(Path, 'rename', busy)
    with pytest.raises(PermissionError):
        saved.keep_folder(install(tmp_path / 'newer', NEWER), (3, 90))
    assert saved.version() == (3, 82)


def test_the_version_is_that_of_the_program(tmp_path):
    assert folders.version_of(install(tmp_path / 'a')) == folders.version_of(tmp_path / 'a' / 'res') == (3, 82)
    assert folders.version_of(install(tmp_path / 'b', NEWER)) == (3, 90)
    with pytest.raises(folders.OtherVersion):
        folders.version_of(install(tmp_path / 'c', EXE + b'!'))
