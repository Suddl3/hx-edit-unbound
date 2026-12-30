"""The captures' list (catalog.json) open in another program or damaged, and imports of many files."""
import ctypes
import json
import os
import shutil
import sys
import threading
import time
from contextlib import contextmanager

import pytest
from hxhost import area_library, capturelist
from hxhost.area_files import FilesArea
from hxhost.errors import in_words
from test_area_library import (add, amp_files, dones, no_local_captures, no_real_links, no_user_settings, rigs)  # noqa: F401

WINDOWS = pytest.mark.skipif(sys.platform != 'win32', reason='Windows\' limit of a path')
SEND = {'num': 5, 'variants': ['full'], 'replace': False}


@contextmanager
def held(rig):
    """As another program has it that lets nobody read meanwhile."""
    if sys.platform != 'win32':
        pytest.skip('only Windows keeps the others from reading an open file')
    api = ctypes.WinDLL('kernel32')
    api.CreateFileW.restype, api.CloseHandle.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
    end, none = time.monotonic() + 4, ctypes.c_void_p(-1).value
    while (handle := api.CreateFileW(str(rig.library.folder / 'catalog.json'), 0x80000000, 0, None, 3, 0, None)) == none:
        assert time.monotonic() < end                   # (the library reads or writes it just now)
        time.sleep(0.005)
    try:
        yield
    finally:
        api.CloseHandle(handle)


@contextmanager
def damaged(rig):
    file = rig.library.folder / 'catalog.json'
    whole = file.read_bytes()
    file.write_bytes(whole[:len(whole) // 2])
    yield
    file.write_bytes(whole)


def nams(folder, count, first=0):
    folder.mkdir(exist_ok=True)
    made = [folder / f'Made {first + n:04d}.nam' for n in range(count)]
    for n, file in enumerate(made):
        file.write_text(json.dumps({'architecture': 'WaveNet', 'config': {}, 'weights': [100 + first + n]}))
    return [str(file) for file in made]


@pytest.fixture
def rig(rigs, amp_files):  # noqa: F811
    rig = rigs(amps=True)
    rig.one = add(rig.library, 1)
    rig.listed()
    rig.until(lambda: rig.last('library')['rows'])
    return rig


@pytest.mark.parametrize('state, why', [(held, 'another program has it open'), (damaged, 'the file is damaged')])
def test_what_is_asked_of_an_unreadable_list_is_answered_in_words(rig, tmp_path, monkeypatch, state, why):
    monkeypatch.setattr(capturelist, 'PATIENCE', 0.2)
    monkeypatch.setattr(capturelist.wait, '__defaults__', (0.2,))
    asks = [('library', {'do': 'gear', 'id': rig.one, 'value': 'pedal'}), ('library', {'do': 'remove', 'id': rig.one}),
            ('chosen', {'kind': 'nam', 'paths': nams(tmp_path / 'in', 2)})]
    with state(rig):
        for n, ask in enumerate(asks, 1):
            rig.ask(*ask)
            rig.until(lambda n=n: len([text for text in rig.notices() if why in text and 'Nothing was changed' in text]) == n, 60)
        rig.ask('library', {'do': 'ampSend', 'id': rig.one, 'value': SEND})
        [said] = rig.until(lambda: dones(rig, 'ampDone'), 60)
        assert not said['ok'] and why in said['words'] and said['id'] == rig.one
    assert not [text for text in [*rig.notices(), said['words']] if str(rig.library.folder) in text or 'Errno' in text or 'char ' in text]
    assert list(rig.library.entries()) == [rig.one] and not rig.held


def test_a_list_that_is_free_again_soon_is_waited_for(rig):
    with held(rig):
        rig.ask('library', {'do': 'ampSend', 'id': rig.one, 'value': SEND})
        rig.ask('library', {'do': 'gear', 'id': rig.one, 'value': 'pedal'})
        time.sleep(1.5)
        assert rig.last('library')['rows'] and not rig.last('library').get('problem')       # (what the pages have stays)
    assert rig.until(lambda: dones(rig, 'ampDone'), 60)[0]['ok']
    rig.until(lambda: rig.row(rig.one)['gear'] == 'pedal', 60)
    assert rig.notices() == [text for text in rig.notices() if 'list' not in text]


def test_a_damaged_list_is_told_without_a_path_and_read_again_when_it_is_put_right(rig):
    with damaged(rig):
        rig.area._draw()
        problem = rig.until(lambda: rig.last('library')['problem'])
        assert 'damaged' in problem['text'] and str(rig.library.folder) not in problem['text'] and 'char ' not in problem['text']
    rig.until(lambda: rig.last('library')['rows'] and not rig.last('library')['problem'])


def test_a_send_cut_off_by_a_damaged_list_does_not_wait_for_ever(rig):
    """The list that is put right says still that the capture is to go."""
    began, on = threading.Event(), threading.Event()
    put = rig.area._read_presets
    rig.area._read_presets = lambda *given, **more: (began.set(), on.wait(8), put(*given, **more))
    rig.ask('library', {'do': 'ampSend', 'id': rig.one, 'value': SEND})
    assert began.wait(5)
    assert rig.library.amp_records()[rig.one]['todo']
    with damaged(rig):
        on.set()
        rig.until(lambda: not rig.area._sends.busy, 60)
        rig.until(lambda: dones(rig, 'ampDone'), 60)
    rig.until(lambda: not rig.library.amp_records().get(rig.one, {}).get('todo'), 60)
    rig.until(lambda: rig.last('library')['rows'] and rig.last('library')['amps']['rows'][rig.one]['versions']['full']['state'] == 'pc', 60)
    assert rig.last('library')['amps']['nextFree'] == 1
    assert not [text for text in rig.notices() if 'not in the library' in text or str(rig.library.folder) in text]


@pytest.fixture
def importing(rig, tmp_path, monkeypatch):
    """rig whose imports are file jobs and take a while; stop() is the File menu's."""
    monkeypatch.setattr(area_library, 'FAR', 0.1)
    files = FilesArea(rig.jobs, None, None, tmp_path / 'data', None)
    files.send = files.say = lambda told: None
    rig.area.file_job, add_data = files.beside, rig.library.add_data
    rig.library.add_data = lambda *given, **more: (time.sleep(0.02), add_data(*given, **more))[1]
    rig.stop, rig.work = lambda: files.own['filesStop']('workbench', None), []
    rig.jobs.work.send = lambda line: rig.work.append(line)
    return rig


def test_a_big_import_says_how_far_it_is_holds_up_nothing_and_stops(importing, tmp_path):
    rig = importing
    nams(tmp_path / 'in', 300)
    rig.ask('chosen', {'kind': 'namFolder', 'paths': [str(tmp_path / 'in')]})
    rig.until(lambda: [text for text in rig.notices() if text.endswith(' of 300 .nam files\u2026')][1:])
    assert rig.work[-1]['text'] == area_library.IMPORT and rig.work[-1]['stops']
    rig.ask('library', {'do': 'ampSend', 'id': rig.one, 'value': SEND})
    assert rig.until(lambda: dones(rig, 'ampDone'))[0]['ok']
    assert not [text for text in rig.notices() if text.startswith('Added')]
    rig.stop()
    said = rig.until(lambda: next((text for text in rig.notices() if 'Stopped' in text), None))
    added = len(rig.library.entries()) - 1
    assert 0 < added < 300 and said.startswith(f'Added {added} ') and f'{300 - added} files were not looked at. What was added stays.' in said
    rig.until(lambda: len(rig.last('library')['rows']) == added + 1)
    rig.until(lambda: not rig.work[-1]['text'])


def test_the_end_of_the_program_stops_an_import_between_two_files(importing, tmp_path):
    rig = importing
    rig.ask('chosen', {'kind': 'nam', 'paths': nams(tmp_path / 'in', 300)})
    rig.until(lambda: len(rig.library.entries()) > 3)
    rig.jobs.work.close()
    assert 3 < len(rig.library.entries()) < 300


def test_more_than_five_hundred_files_are_taken(rig, tmp_path):
    rig.ask('chosen', {'kind': 'nam', 'paths': nams(tmp_path / 'in', 520)})
    rig.until(lambda: any(text.startswith('Added 520 ') for text in rig.notices()), 40)


def test_folders_and_files_that_are_not_there_are_said(rig, tmp_path):
    rig.ask('chosen', {'kind': 'export', 'id': rig.one, 'paths': [str(tmp_path / 'gone')]})
    rig.until(lambda: any(text.startswith('The capture was not exported: the folder is not there') for text in rig.notices()))
    rig.ask('chosen', {'kind': 'namFolder', 'paths': [str(tmp_path / 'gone')]})
    rig.until(lambda: any(text.startswith('Nothing was imported: the folder') for text in rig.notices()))
    rig.ask('chosen', {'kind': 'nam', 'paths': [str(tmp_path / ('L' * 200) / ('M' * 60 + '.nam'))]})
    rig.until(lambda: any('its path is too long' in text for text in rig.notices()))


@WINDOWS
def test_a_folder_below_that_cannot_be_reached_is_said(rig, tmp_path):
    far = '\\\\?\\' + str(tmp_path / 'in' / ('L' * 120) / ('M' * 120))
    os.makedirs(far)
    try:
        os.listdir(far[4:])                             # (a Windows that is set to allow long paths)
        said = 'No NAM files were found'
    except OSError:
        said = '1 folder could not be read: the path is longer than Windows allows'
    rig.ask('chosen', {'kind': 'namFolder', 'paths': [str(tmp_path / 'in')]})
    try:
        rig.until(lambda: any(text.startswith(said) for text in rig.notices()))
    finally:
        shutil.rmtree('\\\\?\\' + str(tmp_path / 'in'))


@WINDOWS
def test_a_path_too_long_for_windows_is_said_so():
    error = FileNotFoundError(2, 'No such file or directory', 'C:\\' + 'L' * 260)
    assert 'longer than Windows allows' in in_words(error)
