"""The fetch of the tools: a made-up GitHub on this PC, made-up zips. Whatever goes wrong, nothing half is there."""
import errno
import os
import re
import shutil
import stat
import sys
import threading
import time
from pathlib import Path

import pytest
from hxhost import toolfetch
from hxhost.releases import UNREACHED
from hxhost.toolfetch import CONVERTER, FLOOR, MARK, Fetched, NotFetched, Stopped

import made_tools
from made_tools import FILES, zipped

ROOT = Path(__file__).resolve().parents[2]
PROJECT = toolfetch.TOOLS[FLOOR].project


@pytest.fixture
def github(monkeypatch):
    made = made_tools.GitHub()
    made_tools.use(monkeypatch.setattr, made)
    yield made
    made.close()


@pytest.fixture
def fetched(tmp_path):
    return Fetched(tmp_path / 'data')


def there(fetched, name=FLOOR):
    """Everything below the tools' folder, but the folders' own names."""
    home = fetched.place(name).parent
    return sorted(file.relative_to(home).as_posix() for file in home.rglob('*')) if home.exists() else []


def refused(fetched, words, name=FLOOR):
    with pytest.raises(NotFetched) as error:
        fetched.fetch(name)
    assert words in str(error.value), str(error.value)
    assert there(fetched, name) == [] and fetched.folder(name) is None


def test_what_is_wanted_is_there_with_its_licence_and_the_rest_is_not(github, fetched):
    assert fetched.folder(FLOOR) is None
    far = []
    folder = fetched.fetch(FLOOR, far=far.append)
    assert folder == fetched.folder(FLOOR) == fetched.place(FLOOR) and folder.name == 'a1' * 6
    found = {file.relative_to(folder).as_posix() for file in folder.rglob('*') if file.is_file()}
    assert found == {'LICENSE', 'NOTICE', 'helix-floor/floor/auto/floor_look.py', 'helix-floor/floor/store_input.py', MARK}
    assert (folder / 'helix-floor/floor/auto/floor_look.py').read_text() == FILES[FLOOR]['helix-floor/floor/auto/floor_look.py']
    assert [each.name for each in folder.parent.iterdir()] == [folder.name] and far[-1] == len(github.zips[PROJECT])


def test_the_request_names_the_commit_and_nothing_of_this_program(github, fetched):
    fetched.fetch(FLOOR)
    [(path, headers)] = github.asked
    assert path == f'/{PROJECT}/zip/{"a1" * 20}'
    assert headers.keys() <= {'User-Agent', 'Host', 'Accept-Encoding', 'Connection'} and headers['User-Agent'] == 'Mozilla/5.0'


def test_another_zip_of_the_same_files_is_as_good(github, fetched):
    github.zips[PROJECT] = zipped(dict(reversed(FILES[FLOOR].items())), top='another-name')
    assert fetched.fetch(FLOOR).is_dir()


@pytest.mark.parametrize('change', [
    {'LICENSE': 'GPL-4'},                               # as long as the right one
    {'LICENSE': 'longer than it was'},
    {'more.py': 'x'},
])
def test_other_content_is_refused(github, fetched, change):
    github.zips[PROJECT] = zipped({**FILES[FLOOR], **change})
    refused(fetched, 'not what this program knows')


@pytest.mark.parametrize('entry', [
    ('../outside.py', 'x', 0), ('made-up-1/../../outside.py', 'x', 0), ('/outside.py', 'x', 0), ('C:/outside.py', 'x', 0), ('made-up-1/docs/../x', 'x', 0),
    ('made-up-1\\..\\outside.py', 'x', 0), ('made-up-1//outside.py', 'x', 0), ('made-up-1/docs/con. ', 'x', 0), ('other/docs/x', 'x', 0),
    ('made-up-1/docs/link', '../../outside', stat.S_IFLNK | 0o777), ('made-up-1/docs/READ.md', 'x', 0),
])
def test_a_zip_with_one_path_that_is_not_right_is_refused_whole(github, fetched, tmp_path, entry):
    """Also in a folder that is left out: the hash does not see that one."""
    github.zips[PROJECT] = zipped(FILES[FLOOR], entries=[entry])
    refused(fetched, 'not what this program knows')
    assert not list(tmp_path.rglob('outside*'))


def test_what_is_no_zip_or_a_damaged_one_is_refused(github, fetched):
    whole = github.zips[PROJECT]
    at = whole.index(b'LICENSE') + len(b'LICENSE')      # (where the file's own bytes begin)
    for data in (b'', b'<html>Sign in to this network</html>', whole[:-30], whole[:at] + b'\xff\xff\xff' + whole[at + 3:]):
        github.zips[PROJECT] = data
        refused(fetched, 'not what this program knows')


def test_an_endless_answer_is_not_read_to_its_end(github, fetched):
    def endless(to):
        to.send_response(200)
        to.end_headers()
        try:
            for _ in range(1000):
                to.wfile.write(b'x' * (1 << 16))
            github.asked.append('all')
        except OSError:
            pass
    github.zips[PROJECT] = endless
    refused(fetched, 'not what this program knows')
    assert 'all' not in github.asked


@pytest.mark.parametrize('answer, words', [(404, 'does not have it there any more'), (500, 'refused it (500)'), (429, 'refused it (429)')])
def test_an_error_of_github_is_said(github, fetched, answer, words):
    github.zips[PROJECT] = answer
    refused(fetched, words)


def test_no_other_server_is_asked(github, fetched):
    def elsewhere(to):
        to.send_response(302)
        to.send_header('Location', f'http://localhost:{github.server.server_port}/x/y')
        to.end_headers()
    github.zips[PROJECT] = elsewhere
    refused(fetched, 'refused it (302)')
    assert len(github.asked) == 1


def test_no_network_is_said(github, fetched, monkeypatch):
    monkeypatch.setattr(toolfetch, 'SERVER', 'http://127.0.0.1:9')
    refused(fetched, UNREACHED)


def test_a_connection_that_breaks_off_is_said_and_the_next_try_is_whole(github, fetched):
    whole = github.zips[PROJECT]

    def half(to):
        to.send_response(200)
        to.send_header('Content-Length', str(len(whole)))
        to.end_headers()
        to.wfile.write(whole[:len(whole) // 2])
    github.zips[PROJECT] = half
    refused(fetched, 'broke off')
    github.zips[PROJECT] = whole
    assert fetched.fetch(FLOOR).is_dir()


def test_no_room_is_said_before_anything_is_written(github, fetched, monkeypatch):
    monkeypatch.setattr(shutil, 'disk_usage', lambda folder: shutil._ntuple_diskusage(10, 9, 1))
    refused(fetched, 'The disk is full: 1 MB')


@pytest.mark.parametrize('error, words', [(OSError(errno.ENOSPC, 'x'), 'The disk is full'), (PermissionError(13, 'x'), 'could not be kept on this PC')])
@pytest.mark.parametrize('at', [0, 2, 4])
def test_a_disk_that_fails_in_the_middle_leaves_nothing(github, fetched, monkeypatch, error, words, at):
    write, count = toolfetch._write, []

    def fails(file, data):
        count.append(file)
        if len(count) > at:
            raise error
        write(file, data)
    monkeypatch.setattr(toolfetch, '_write', fails)
    refused(fetched, words)


def test_stopped_while_it_comes_or_is_written(github, fetched):
    github.slow = 0.01
    end = threading.Event()
    with pytest.raises(Stopped):
        fetched.fetch(FLOOR, end.is_set, lambda size: size > 300 and end.set())
    assert there(fetched) == []
    github.slow, asked = 0, []
    pieces = len(github.zips[PROJECT]) // (1 << 16) + 2     # (the questions before the first file)
    with pytest.raises(Stopped):
        fetched.fetch(FLOOR, lambda: asked.append(1) or len(asked) > pieces + 1)
    assert there(fetched) == [] and fetched.folder(FLOOR) is None


def test_a_newer_commit_takes_the_older_ones_place(github, fetched, monkeypatch):
    old = fetched.fetch(FLOOR)
    files = {**FILES[FLOOR], 'new.py': 'new'}
    monkeypatch.setitem(toolfetch.TOOLS, FLOOR, made_tools.tool(FLOOR, files, 'c3' * 20))
    assert fetched.folder(FLOOR) is None and fetched.older(FLOOR)       # (it is not used by a program that needs the newer one)
    github.zips[PROJECT] = 500
    with pytest.raises(NotFetched):
        fetched.fetch(FLOOR)
    assert old.is_dir()
    github.zips[PROJECT] = zipped(files)
    new = fetched.fetch(FLOOR)
    assert (new / 'new.py').read_text() == 'new' and [each.name for each in new.parent.iterdir()] == ['c3' * 6] and not fetched.older(FLOOR)


def test_a_folder_without_its_mark_counts_for_nothing_and_is_replaced(github, fetched):
    (fetched.place(FLOOR) / 'helix-floor').mkdir(parents=True)
    assert fetched.folder(FLOOR) is None
    assert (fetched.fetch(FLOOR) / 'NOTICE').is_file()


def test_what_was_cut_off_is_swept_and_the_rest_stays(github, fetched):
    folder = fetched.fetch(FLOOR)
    for name in ('.part-1', '.gone-2'):
        (folder.with_name(name) / 'x').mkdir(parents=True)
    fetched.sweep()
    assert [each.name for each in folder.parent.iterdir()] == [folder.name]


def test_removed(github, fetched):
    fetched.fetch(FLOOR), fetched.fetch(CONVERTER)
    fetched.remove(FLOOR)
    fetched.remove(FLOOR)
    assert there(fetched) == [] and fetched.folder(FLOOR) is None and fetched.folder(CONVERTER)


@pytest.mark.skipif(sys.platform != 'win32', reason='an open file holds its folder on Windows only')
def test_what_is_open_is_not_removed_by_half(github, fetched, monkeypatch):
    monkeypatch.setattr('hxhost.whole.PATIENCE', 0.1)
    folder = fetched.fetch(FLOOR)
    before = there(fetched)
    with (folder / 'helix-floor/floor/store_input.py').open('rb'):
        with pytest.raises(OSError):
            fetched.remove(FLOOR)
    assert there(fetched) == before and fetched.folder(FLOOR)


def test_the_real_ones_are_https_and_the_commits_of_the_setup():
    """setup.ps1 is not in the package, so each has its own place for them."""
    setup = (ROOT / 'setup.ps1').read_text(encoding='utf-8')
    for name, word in ((FLOOR, 'FloorTools'), (CONVERTER, 'Converter')):
        tool = toolfetch.TOOLS[name]
        assert re.search(rf"^\${word}Commit\s*=\s*'([0-9a-f]{{40}})'", setup, re.M)[1] == tool.commit
        assert re.search(rf"^\${word}Repo\s*=\s*'(https://[^']+?)(?:\.git)?'", setup, re.M)[1] == tool.page
        assert re.fullmatch('[0-9a-f]{64}', tool.digest) and tool.name == name
    assert toolfetch.SERVER == 'https://codeload.github.com'
