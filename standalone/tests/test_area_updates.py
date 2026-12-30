"""Check for Updates: what the player is told, and which page the app may open."""
import time

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import floor_firmware
import pytest
from hxhost import area_updates, releases
from hxhost.area_device import HX_UNBOUND, LINE_6
from hxhost.area_updates import UpdatesArea
from hxhost.releases import FIRMWARE, NoRelease, Release

OWN = 'https://github.com/made/up/releases'
FOUND = Release('v0.3.0', 'New screens', '5 December 2026', False, FIRMWARE + '/tag/v0.3.0')


def check(floor=HX_UNBOUND, release='', found=FOUND, own=None, version='0.1.0'):
    """(the line for the app, what was asked)"""
    asked, lines, said = [], [], []

    def newest(address):
        asked.append(address)
        answer = own if address == OWN else found
        if isinstance(answer, Exception):
            raise answer
        return answer
    area = UpdatesArea(lambda: floor, lambda: release, newest, OWN if own else '')
    area.send, area.say = lines.append, said.append
    area.own['updates']('workbench', version)
    end = time.monotonic() + 3
    while not lines:
        assert time.monotonic() < end
        time.sleep(0.005)
    assert said == [area_updates.ASKING] and len(lines) == 1 and lines[0]['type'] == 'updates'
    return lines[0], asked


@pytest.mark.parametrize('floor, release, text, detail', [
    (HX_UNBOUND, 'v0.3.0', 'Your Floor has the newest firmware.', 'New screens'),
    (HX_UNBOUND, 'v0.2.0', 'There is newer firmware for your Floor.', 'Your Floor has v0.2.0'),
    (HX_UNBOUND, 'v0.4.0', "Your Floor's firmware is newer than the newest release.", 'Your Floor has v0.4.0'),
    (HX_UNBOUND, '', 'The newest release is “New screens”, of 5 December 2026.', 'is not known'),
    ('', '', 'The newest release is “New screens”, of 5 December 2026.', 'is not known'),
    (LINE_6, '', 'The newest release is “New screens”, of 5 December 2026.', "Line 6's own firmware"),
    (None, '', 'The newest release is “New screens”, of 5 December 2026.', 'No Floor is connected')])
def test_what_is_there_beside_what_the_floor_has(floor, release, text, detail):
    line, asked = check(floor, release)
    assert line['text'] == text and detail in line['detail'] and '5 December 2026' in line['text'] + line['detail']
    assert line['pages'] == [{'label': 'Open Release Page', 'url': FOUND.page}] and asked == [FIRMWARE]


def test_a_preview_of_a_release_is_called_so():
    line, _ = check(found=Release('v1', 'N', '1 May 2026', True, FIRMWARE))
    assert '“N”, of 1 May 2026 (marked as a preview there).' in line['text']


@pytest.mark.parametrize('page', [True, False])
def test_without_an_answer_the_reason_is_said(page):
    line, _ = check(found=NoRelease('GitHub could not be reached.', page))
    assert line['text'] == 'The newest firmware is not known.' and line['detail'].startswith('GitHub could not be reached.')
    assert [each['url'] for each in line['pages']] == ([FIRMWARE] if page else [])


def test_the_program_says_its_version_and_asks_nothing_of_itself():
    assert releases.PROGRAM == ''
    line, asked = check()
    assert line['detail'].endswith('\n\nThis editor is version 0.1.0.') and asked == [FIRMWARE]


@pytest.mark.parametrize('own, words, pages', [
    (Release('v0.2.0', 'Better', '1 May 2027', False, OWN + '/tag/v0.2.0'), 'There is a newer one: “Better”, of 1 May 2027.', 2),
    (Release('v0.1.0', 'This', '1 May 2027', False, OWN), 'That is the newest.', 1), (Release('v0.0.9', 'Old', '1 May 2026', False, OWN), 'That is the newest.', 1),
    (Release('spring', 'Odd', '1 May 2027', False, OWN), 'The newest release is “Odd”', 1), (NoRelease('There is no release yet.'), 'not known. There is no release yet.', 1)])
def test_once_the_program_has_a_place_of_its_own(own, words, pages):
    line, asked = check(own=own)
    assert words in line['detail'] and asked == [FIRMWARE, OWN] and len(line['pages']) == pages
    assert pages == 1 or line['pages'][1]['url'] == own.page


def test_one_question_at_a_time_and_nothing_by_itself():
    asked, lines = [], []

    def newest(address):
        asked.append(address)
        time.sleep(0.1)
        return FOUND
    area = UpdatesArea(lambda: None, lambda: '', newest)
    area.send, area.say = lines.append, lambda text: None
    time.sleep(0.05)
    assert not asked
    for _ in range(3):
        area.own['updates']('workbench', '1')
    time.sleep(0.3)
    assert len(asked) == len(lines) == 1
    area.own['updates']('workbench', {'not': 'a version'})
    time.sleep(0.2)
    assert len(asked) == 2 and 'version' not in lines[-1]['detail']


def test_release_notes_ask_nobody():
    lines = []
    area = UpdatesArea(lambda: None, lambda: '', None)
    area.send = lines.append
    area.own['releaseNotes']('workbench', None)
    assert lines == [{'type': 'releasePage', 'url': FIRMWARE}]


def test_no_floor_says_its_release():
    """What a Floor tells of itself has no release: `ver` goes up only when something that every build relies on changes."""
    firmware = floor_firmware.from_identity({'fmt': 1, 'ver': 1, 'feat': ['store'], 'blocks': [[380, 3600]]})
    assert firmware is not None and releases.release_of(firmware) == releases.release_of(None) == ''
