"""Where HX Edit's files come from at a start: the editor's own copy, an installed HX Edit, the installer the player chose."""
import json
import os
import queue
import threading

import pytest
from hx_doubles import EXE, NEWER, as_installer, install, known
from hxhost import firststart, folders, installer
from hxhost.firststart import HxEditSource, NoFiles, begin
from hxhost.installer import YAMAHA
from made_installer import made


@pytest.fixture(autouse=True)
def around(monkeypatch):
    known(monkeypatch)
    monkeypatch.setattr(installer, 'signer_of', lambda _file, _path: YAMAHA)
    monkeypatch.setenv(folders.HX_EDIT_NAMES[1], 'before')


class Place:
    """A data folder, a place for an installed HX Edit, and what the program made of the folder it was given."""

    def __init__(self, tmp_path):
        self.data, self.installed, self.used = tmp_path / 'data', tmp_path / 'HX Edit', []

    def source(self):
        def make(folder):
            (folder / 'res/Helix.sym').read_bytes()
            self.used.append(folder)
            return 'made'
        return HxEditSource(self.data, self.installed, make)

    def start(self):
        source = self.source()
        assert source.open() == 'made'
        assert os.environ[folders.HX_EDIT_NAMES[1]] == str(self.used[-1].resolve())
        if kept := source.keep_later(0):
            kept.join()
        return self.used[-1]


@pytest.fixture
def place(tmp_path):
    return Place(tmp_path)


def test_an_installed_one_is_needed_only_once(place):
    install(place.installed)
    assert place.start() == place.installed
    copy = place.start()
    assert copy.parent == place.data
    os.rename(place.installed, place.installed.with_name('gone'))
    assert place.start() == copy


def test_a_damaged_copy_is_made_again_from_the_installed_one(place):
    install(place.installed)
    place.start()
    copy = place.start()
    (copy / 'res/Helix.sym').write_bytes(b'broken')
    assert place.start() == place.installed
    assert place.start() == copy and (copy / 'res/Helix.sym').read_bytes() == b'Helix.sym'


def test_a_newer_installed_one_replaces_the_copy_and_an_older_or_unknown_one_does_not(place):
    install(place.installed)
    place.start()
    copy = place.start()
    install(place.installed, EXE + b'!')
    assert place.start() == copy
    install(place.installed, NEWER)
    assert [place.start(), place.start()] == [place.installed, copy]
    assert json.loads((copy / 'record.json').read_text())['version'] == '3.90'
    install(place.installed, EXE)
    assert place.start() == copy


@pytest.mark.parametrize('there, words', [(None, 'not installed'), ({'exe': EXE + b'!'}, 'not version 3.82'),
                                          ({'without': ('res/Helix.sym',)}, 'could not be read'), ({'without': ('HX Edit.exe',)}, 'could not be read')])
def test_none_of_them_is_said_without_a_path(place, there, words):
    if there is not None:
        install(place.installed, **there)
    with pytest.raises(NoFiles) as said:
        place.source().open()
    assert words in str(said.value) and str(place.data.parent) not in str(said.value)


def test_a_copy_that_cannot_be_written_does_no_harm(place):
    install(place.installed)
    place.data.write_bytes(b'a file where the folder should be')
    assert place.start() == place.installed


class App:
    """The app's side of the pipes."""

    def __init__(self, source, every=0.02):
        self.lines, self.said, self.result = queue.Queue(), queue.Queue(), []
        self.thread = threading.Thread(target=lambda: self.result.append(begin(source, iter(self.lines.get, None), self.said.put, every)), daemon=True)
        self.thread.start()

    def tell(self, **line):
        self.lines.put(json.dumps(line) + '\n')

    def choose(self, path):
        self.tell(type='action', page='workbench', name='chosen', value={'kind': 'hxInstaller', 'id': None, 'paths': [str(path)]})

    def until(self, true):
        while not true(line := self.said.get(timeout=5)):
            pass
        return line

    def end(self):
        self.thread.join(5)
        return self.result[0]


def test_where_there_is_a_copy_nothing_is_asked_and_no_line_is_taken(place):
    install(place.installed)
    lines, said = iter(['a']), []
    assert begin(place.source(), lines, said.append) == ('made', lines) and said == []


def test_the_first_page_takes_the_installer_and_the_start_goes_on(place, tmp_path):
    app, file = App(place.source()), tmp_path / 'HX Edit Installer.exe'
    first = app.until(lambda line: True)
    assert (first['type'], first['needed'], first['busy'], first['wrong']) == ('hxfiles', True, False, '') and 'not installed' in first['why']
    assert first['installers'] == [{'name': 'HX Edit v3.82 Installer.exe', 'size': 38046952}]       # (what the window looks for)
    app.tell(type='ready', page='workbench')
    app.tell(type='action', page='workbench', name='preferences', value={'what': 'read'})
    app.lines.put('no line\n')
    file.write_bytes(b'MZ something else')
    app.choose(file)
    assert app.until(lambda line: line['busy'])['wrong'] == ''
    assert 'not the installer' in app.until(lambda line: line['wrong'])['wrong']
    app.choose(tmp_path / 'gone.exe')
    app.until(lambda line: line['busy'])
    assert 'could not be opened' in app.until(lambda line: line['wrong'])['wrong']
    file.write_bytes(made(as_installer()))
    app.choose(file)
    assert app.until(lambda line: not line['needed']) == {'type': 'hxfiles', 'needed': False}
    shown, lines = app.end()
    app.tell(type='later')
    app.lines.put(None)
    assert shown == 'made' and [json.loads(line) for line in lines] == [{'type': 'ready', 'page': 'workbench'}, {'type': 'later'}]
    assert place.start().parent == place.data


def test_an_hx_edit_installed_meanwhile_is_found(place):
    app = App(place.source())
    app.until(lambda line: line['needed'])
    install(place.installed)
    app.until(lambda line: not line['needed'])
    assert app.end()[0] == 'made'


def test_the_window_closed_ends_it(place):
    app = App(place.source(), every=60)
    app.until(lambda line: line['needed'])
    app.lines.put(None)
    assert app.end() is None


def test_a_copy_that_cannot_be_saved_is_said(place, tmp_path, monkeypatch):
    app, file = App(place.source()), tmp_path / 'i.exe'
    app.until(lambda line: line['needed'])

    def full(*_):
        raise OSError('no room')
    monkeypatch.setattr(firststart.SavedHxEdit, 'keep', full)
    file.write_bytes(made(as_installer()))
    app.choose(file)
    assert 'could not be saved' in app.until(lambda line: line['wrong'])['wrong']
    app.lines.put(None)
    app.end()
