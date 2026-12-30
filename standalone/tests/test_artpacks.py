"""Every button and state of the Art packs page, and the pages' gear as the Floor has it: the page's asks through the host, the
state by the editor's own floor_send. The Floor tools and the downloads are stand-ins; no pipe is made."""
import json
import os
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import floor_live_doubles as doubles
import floor_send
import focus_view
import pytest
import real_data
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from hxhost import area_library, artpacks, main
from hxhost.artpacks import NO_DEVELOPER_FILE, ArtPacks, is_developer_file
from hxhost.bringlooks import bring_art
from hxhost.choices import Choices
from hxhost.floorlooks import AWAY, FloorLooks
from hxhost.looksguard import NOT_READ, LooksGuard
from hxhost.releases import UNREACHED
from settings_rig import Unbound
from test_area_library import Rig


REAL_OPEN_ASSET = floor_send._open_asset


def reading(pictures='3d', names='helix', **more):
    """The tool's `status` of a Floor that holds these gear pictures."""
    overlay = None if pictures == '3d' else {'id': 'real-gear', 'variant': pictures, 'count': 270}
    return {'event': 'status', 'via': 'identify', 'store': True, 'manifest_state': 'ok', 'verified': True, 'partial': False,
            'manifest': {'packs': {'gear': {'base': '3d', 'overlay': overlay}, 'captures': {'count': 0, 'slots': {}},
                                   'scenes': {'count': 0, 'ids': []}}},
            'firmware': {'artPacks': True, 'names': names, 'version': 1, 'feat': ['art']}, **more}


def pack(folder):
    folder.mkdir(parents=True)
    (folder / 'x.png').write_bytes(b'png')
    return folder


@pytest.fixture
def tools(tmp_path, monkeypatch):
    """The Floor tools' stand-in: what each action answers, what was run, and what is missing on this PC."""
    tools = SimpleNamespace(runs=[], missing=[], hold=threading.Event(), pipe=doubles.Pipe(), progress=[], art=tmp_path / 'art',
                            answers={'status': reading(), 'scenes': {'event': 'scenes', 'card': {}, 'blocks': {'card': None}},
                                     'send': {'event': 'done'}, 'look': {'event': 'look', 'ram': 'live'}})
    tools.hold.set()

    def run_tool(action, store, record, on_event=None, settings=None, timeout=None, command=None, link='usb', fresh=True):
        assert link == 'pipe' and tools.pipe.up
        tools.runs.append(action)
        for event in tools.progress if on_event else ():
            on_event(event)
        assert tools.hold.wait(4)
        if on_event and tools.progress:
            on_event(tools.progress[-1])                # (between two pieces it looks whether to stop)
        return tools.answers[action]
    for name, stand_in in {
            'run_tool': run_tool, 'readiness': lambda settings=None: (not tools.missing, list(tools.missing)),
            'tool_command': lambda action, store, record, settings=None: [action, '--input', 's'],
            'status_command': lambda record, settings=None: ['status'], 'tools_current': lambda settings=None: True,
            'tools_root': lambda settings=None: None, 'hx_edit_res': lambda: tmp_path, 'fresh_numbers': lambda *a, **k: {}, 'capture_art': lambda settings=None: tmp_path,
            'write_store': lambda *a, **k: (tmp_path / 's', {'backgrounds': {'assign': {'stored': {}}}}),
            'mark_applied': lambda store, folder: (Path(folder) / 'floor-look.json').write_text('{"look": "x"}'),
            'ART_DIR': tools.art, 'CAPTURE_DIR': tmp_path / 'captures', '_open_asset': None}.items():
        monkeypatch.setattr(floor_send, name, stand_in)         # (_open_asset: nothing is ever downloaded)
    monkeypatch.setattr(area_library, 'ToolPipe', lambda transport: tools.pipe)
    yield tools
    tools.hold.set()
    assert floor_send.SHARED_WINDOW is None


@pytest.fixture
def page(tmp_path, tools):
    """The page's asks and what it is shown, with a made-up Floor."""
    made = []

    def make(sent=True, **more):
        rig = Rig(tmp_path, **more)
        made.append(rig)
        rig.folder = rig.library.folder
        rig.folder.mkdir(parents=True, exist_ok=True)
        if sent:
            (rig.folder / 'floor-sent.json').write_text(json.dumps({'format': 1, 'scenes': ['dusk']}))
            (rig.folder / 'floor-look.json').write_text('{"look": "x"}')
        rig.floor = lambda do, **more: rig.ask('floor', {'do': do, **more})
        rig.head = lambda: ((rig.last('floor') or {}).get('headline') or {}).get('key')
        rig.idle = lambda: rig.until(lambda: rig.area._art._work is None and 'within' not in (rig.last('floor') or {'within': 1}))
        rig.row_of = lambda name: next(row for row in rig.last('floor')['rows'] if row['id'] == name)
        rig.listed()
        return rig
    yield make
    tools.hold.set()
    for rig in made:
        rig.end()
    focus_view.set_store_captures(False)


# -- check
def test_check_reads_the_floor_and_the_page_shows_it(page, tools):
    rig = page()
    rig.floor('check')
    rig.until(lambda: (rig.last('floor') or {}).get('follow', {}).get('follows', {}).get('pictures'))
    rig.idle()
    state = rig.last('floor')
    assert tools.runs == ['status'] and state['floor']['source'] == 'read' and state['connection']['last']['why'] is None
    assert rig.row_of('3d')['floor']['showing'] and rig.last('floor', 'focus') == state and rig.notices() == []
    assert any(m['floor'].get('within') == {'text': 'Reading your Floor.', 'stop': False} for m in rig.posts('floor'))


@pytest.mark.parametrize('answer, head', [
    ({'event': 'error', 'why': 'bridge-gone', 'message': 'the link went'}, 'never-read'),
    ({'event': 'error', 'timeout': True, 'message': 'The Floor took longer than 90 s.'}, 'never-read'),
    ({'event': 'status', 'firmware': {'artPacks': False}, 'message': 'no identify'}, 'unsupported')])
def test_a_check_that_fails_says_why_and_keeps_the_gear_last_seen(page, tools, answer, head):
    rig = page(sent=False)
    pack(tools.art / 'named')
    floor_send.keep_reading(reading('named', 'real'), rig.folder)
    (rig.folder / 'floor-sent.json').unlink(missing_ok=True)
    tools.answers['status'] = answer
    rig.floor('check')
    rig.until(lambda: tools.runs)
    rig.idle()
    state = rig.last('floor')
    if answer.get('timeout'):                           # (as if it had not been asked)
        assert state['floor']['source'] == 'read' and 'took longer' in rig.notices()[-1]
    else:
        assert state['headline']['key'] == head and state['connection']['last']['why'] in ('bridge-gone', 'unsupported')
    kept = head != 'unsupported'                        # (that firmware shows no gear pictures that could be followed)
    assert state['follow']['follows'] == {'names': kept, 'pictures': kept}
    assert rig.area._choices.pictures == ('named' if kept else '3d')


def test_without_a_floor_nothing_is_run(page, tools):
    rig = page()
    rig.fake.lose_link(away=30)
    rig.until(lambda: not rig.session.view.connected)
    rig.floor('check')
    rig.until(lambda: rig.head() == 'not-connected')
    rig.idle()
    rig.floor('apply')
    rig.until(lambda: any(AWAY in text and text.startswith('Floor:') for text in rig.notices()))
    assert tools.runs == [] and tools.pipe.starts == 0


def test_a_pipe_that_another_program_has(page, tools):
    rig = page()
    tools.pipe.taken = True
    rig.floor('check')
    rig.until(lambda: any('Another program is using' in text for text in rig.notices()))
    rig.idle()
    assert tools.runs == []


def test_a_floor_that_comes_is_read_unasked_and_unsaid(page, tools):
    tools.answers['status'] = reading(names='real')
    rig = page(reads=True)
    rig.until(lambda: tools.runs == ['status'])
    rig.idle()
    assert rig.last('floor')['floor']['source'] == 'read' and rig.last('options')['realNames'] is True
    tools.answers['status'] = {'event': 'error', 'why': 'error', 'message': 'no'}
    rig.fake.lose_link()
    rig.until(lambda: tools.runs == ['status'] * 2)
    rig.idle()
    assert not any('Not finished' in text for text in rig.notices())


def test_no_tools_no_reading_when_a_floor_comes(page, tools):
    tools.missing = ['the Floor tools (none)']
    rig = page(reads=True)
    rig.floor('check')
    rig.until(lambda: any('tools are not on this PC' in text for text in rig.notices()))
    assert tools.runs == []


# -- send, apply, stop, restarted
def test_a_send_says_how_far_it_is_and_asks_for_a_restart(page, tools):
    rig = page()
    tools.progress = [{'event': 'progress', 'done': 1, 'total': 4, 'eta': 120}]
    tools.hold.clear()
    rig.floor('send')
    tools.hold.set()
    rig.until(lambda: rig.last('floor') and rig.last('floor').get('restart'))
    rig.idle()
    assert tools.runs == ['scenes', 'send']
    shown = [m['floor'] for m in rig.posts('floor')]
    assert any(s.get('within') and '25 %, about 2 min left' in s['within']['text'] and s['within']['stop'] for s in shown)
    assert any(s['headline'] == {**s['headline'], 'key': 'sending', 'work': 'send'} for s in shown)
    assert any('Everything is on your Floor' in text for text in rig.notices())
    rig.floor('restarted')
    rig.until(lambda: not rig.last('floor')['restart'])


def test_a_floor_switched_off_after_a_send_has_restarted(page, tools):
    rig = page()
    floor_send.note_restart(rig.folder)
    rig.floor('refresh')
    rig.until(lambda: (rig.last('floor') or {}).get('restart'))
    link = rig.fake.link
    rig.fake.lose_link()                                # (the link only: the Floor stayed on)
    rig.until(lambda: rig.fake.link is not link and rig.session.view.connected)
    assert floor_send.restart_due(rig.folder)
    rig.fake.lose_link(away=0.3)
    rig.until(lambda: rig.last('floor')['restart'] is False)


def test_a_send_is_stopped_from_the_page(page, tools):
    rig = page()
    tools.progress = [{'event': 'progress', 'done': 1, 'total': 4}]
    tools.answers['send'] = {'event': 'cancelled'}
    tools.hold.clear()
    rig.floor('stop')                                   # (nothing runs: nothing is stopped)
    rig.floor('send')
    tools.hold.set()
    rig.until(lambda: tools.runs == ['scenes', 'send'] or None)
    rig.idle()
    tools.hold.clear()
    rig.floor('send')
    rig.until(lambda: tools.runs[2:] == ['scenes'])
    rig.floor('stop')                                   # (while the Floor's looks are still read: nothing is written)
    rig.until(lambda: 'Stopping' in (rig.last('floor').get('within') or {}).get('text', ''))
    assert rig.last('floor')['within']['stop'] is False
    tools.hold.set()
    rig.idle()
    assert tools.runs.count('send') == 1 and rig.notices()[-1] == 'The send stopped. Update your Floor goes on where it stopped.'
    cancel = rig.folder / 'floor-sent.json.cancel'
    tools.answers['scenes'] = {'event': 'scenes', 'card': {}, 'blocks': {'card': None}}
    seen, run = [], floor_send.run_tool

    def forgets(action, *given, **more):                # (the tool takes an old cancel away as it starts)
        if action == 'send':
            rig.floor('stop')
            rig.until(cancel.is_file)
            cancel.unlink()
            more['on_event'](tools.progress[0])
            seen.append(cancel.is_file())
        return run(action, *given, **more)
    floor_send.run_tool = forgets                       # (put back by the fixture)
    rig.floor('send')
    rig.until(lambda: seen)
    rig.idle()
    assert seen == [True]


def test_a_second_job_waits_for_no_one_and_starts_nothing(page, tools):
    rig = page()
    tools.hold.clear()
    rig.floor('apply')
    rig.until(lambda: tools.runs == ['scenes'])
    for do in ('send', 'check', 'show'):
        rig.floor(do)
    rig.until(lambda: len(rig.notices()) >= 3)
    tools.hold.set()
    rig.until(lambda: 'The look is on your Floor.' in rig.notices())
    rig.idle()
    assert tools.runs == ['scenes', 'look']
    rig.floor('show')
    rig.until(lambda: rig.notices()[-1] in ('Nothing is being sent.', 'The look is on your Floor.'))


def test_a_send_that_was_cut_off_goes_on(page, tools):
    rig = page()
    partial = rig.folder / 'floor-sent.json.partial'
    partial.write_text('{}')
    rig.floor('refresh')
    rig.until(lambda: rig.head() == 'partial')
    rig.floor('send')                                   # (the page's Resume)
    rig.until(lambda: 'send' in tools.runs)
    partial.unlink()
    rig.idle()
    rig.floor('refresh')
    rig.until(lambda: rig.head() != 'partial')


def asked(rig, nth=0):
    """The app's question, the nth of them."""
    found = lambda: [line for line in rig.lines if line.get('type') == 'ask' and str(line.get('id')).startswith('floor:')]  # noqa: E731
    rig.until(lambda: len(found()) > nth)
    return found()[nth]


@pytest.mark.parametrize('store, asks', [(None, True), (True, True), (False, False)])
def test_a_look_nobody_kept_is_asked_about_unless_the_floor_has_none(page, tools, store, asks):
    rig = page()
    (rig.folder / 'floor-look.json').unlink()
    if store is not None:
        floor_send.save_seen({'at': 1, 'ok': True, 'store': store}, rig.folder)
    rig.floor('apply')
    if asks:
        question = asked(rig)
        rig.idle()
        assert 'not known here' in question['text'] and 'look' not in tools.runs
        rig.ask('chosen', {'kind': 'answer', 'id': question['id'], 'button': 1})
        rig.idle()
        assert 'look' not in tools.runs
        rig.ask('chosen', {'kind': 'answer', 'id': question['id'], 'button': 0})        # (answered already)
        rig.floor('apply')
        rig.ask('chosen', {'kind': 'answer', 'id': asked(rig, 1)['id'], 'button': 0})
    rig.until(lambda: 'look' in tools.runs)


def test_a_look_over_another_programs_pictures_offers_the_send(page, tools):
    rig = page()
    tools.answers['look'] = {'event': 'error', 'code': 4,
                             'message': 'The pictures on the Floor are not the ones last sent from here: Send to Floor again.'}
    rig.floor('apply')
    question = asked(rig)
    rig.idle()
    assert 'another program or another PC' in question['text'] and 'send' not in tools.runs
    rig.ask('chosen', {'kind': 'answer', 'id': question['id'], 'button': 0})
    rig.until(lambda: 'send' in tools.runs)


@pytest.mark.parametrize('mine, runs', [
    ({'links': ['6', '8']}, ['look']), ({'links': []}, []), ({'links': ['6'], 'needs_send': ['8']}, [])],
    ids=['linked', 'nothing to link', 'a send is needed'])
def test_the_pictures_of_new_captures_are_linked_unasked(page, tools, monkeypatch, mine, runs):
    monkeypatch.setattr(artpacks, 'LINK_REST', 0.05)
    rig = page()
    rig.until(lambda: rig.area._art._work is None)
    monkeypatch.setattr(floor_send.FloorActions, 'state', lambda self, fresh=True: {'rows': [{'id': '3d'}, {'id': 'capture-set', 'mine': mine}]})
    tools.runs.clear()
    care = rig.area._art._care
    with care.doing('A capture is being sent.'):
        rig.area._art.captures_changed()
        rig.area._art.captures_changed()
        time.sleep(0.2)
        assert 'look' not in tools.runs                             # (not before the captures' own send is over)
    end = time.monotonic() + (2 if runs else 0.4)
    while time.monotonic() < end and 'look' not in tools.runs:
        time.sleep(0.02)
    rig.until(lambda: rig.area._art._work is None)
    assert [run for run in tools.runs if run == 'look'] == runs and not rig.notices()


def test_a_look_not_known_here_is_not_replaced_unasked(page, tools, monkeypatch):
    monkeypatch.setattr(artpacks, 'LINK_REST', 0.05)
    rig = page()
    rig.until(lambda: rig.area._art._work is None)
    monkeypatch.setattr(floor_send.FloorActions, 'state', lambda self, fresh=True: {'rows': [{'mine': {'links': ['6']}}]})
    monkeypatch.setattr(rig.area._looks, 'refusal', lambda kind, agreed=frozenset(): (None, frozenset({('fresh',)})))
    tools.runs.clear()
    rig.area._art.captures_changed()
    time.sleep(0.4)
    rig.until(lambda: rig.area._art._work is None)
    assert 'look' not in tools.runs and not rig.notices() and rig.area._questions == {}


def test_a_look_that_lacks_pictures_on_the_floor_says_so(page, tools, monkeypatch):
    noted = []
    monkeypatch.setattr(floor_send, 'missing_slots', lambda event, store=None: ['4'])
    monkeypatch.setattr(floor_send, 'note_missing', lambda store, folder, event: noted.append(event))
    rig = page()
    rig.floor('apply')
    rig.until(lambda: any('some captures keep their old pictures' in text for text in rig.notices()))
    assert len(noted) == 1


@pytest.mark.parametrize('answer, words', [
    ({'event': 'look', 'ram': 'restart'}, 'Restart it to see the look'), ({'event': 'error', 'message': 'no room'}, 'Not finished: no room'),
    ({'event': 'error', 'code': 3, 'message': 'Not on the Floor yet: volcanic. Send to Floor first.'},
     'Not on the Floor yet: volcanic. Press Update your Floor')])
def test_what_became_of_a_look_is_said(page, tools, answer, words):
    rig = page()
    tools.answers['look'] = answer
    rig.floor('apply')
    rig.until(lambda: any(words in text for text in rig.notices()))


def test_nothing_is_sent_to_a_floor_that_could_not_be_read_first(page, tools):
    rig = page(sent=False)
    tools.answers['status'] = {'event': 'error', 'message': 'no'}
    rig.floor('send')
    rig.until(lambda: any(text.startswith(NOT_READ) for text in rig.notices()))
    assert 'send' not in tools.runs
    rig.floor('apply')
    rig.until(lambda: any('Nothing has been sent' in text for text in rig.notices()))


def test_a_send_waits_for_the_capture_pictures_only_where_there_are_captures(page, tools, monkeypatch):
    monkeypatch.setattr(floor_send, 'capture_art', lambda settings=None: None)
    rig = page()
    rig.floor('send')
    rig.until(lambda: 'send' in tools.runs)
    rig.idle()
    monkeypatch.setattr(floor_send.FloorActions, 'state', lambda self, fresh=True: {'rows': [], 'captures_ready': False})
    rig.floor('send')
    rig.until(lambda: any('Gear art for captures' in text for text in rig.notices()))
    assert tools.runs.count('send') == 1


def test_a_send_that_lacks_only_the_developer_file_asks_for_it(page, tools, tmp_path):
    tools.missing = [floor_send.LIVE_MISSING]
    rig = page()
    rig.floor('send')
    question = asked(rig)
    assert 'Downloads' in question['detail'] and {'type': 'choose', 'kind': 'liveJson'} not in rig.lines
    rig.ask('chosen', {'kind': 'answer', 'id': question['id'], 'button': 0})
    rig.until(lambda: {'type': 'choose', 'kind': 'liveJson'} in rig.lines)
    assert tools.runs == [] and rig.notices() == []
    wrong, right = tmp_path / 'x.json', tmp_path / 'a.live.json'
    wrong.write_text('[1]')
    right.write_text(json.dumps(DEVELOPER))
    rig.ask('chosen', {'kind': 'liveJson', 'id': None, 'paths': [str(wrong)]})
    rig.until(lambda: NO_DEVELOPER_FILE in rig.notices())
    tools.missing = []
    rig.ask('chosen', {'kind': 'liveJson', 'id': None, 'paths': [str(right)]})
    rig.until(lambda: 'send' in tools.runs)
    rig.idle()
    assert Choices(rig.area._data).settings['floorLiveJson'] == str(right)


DEVELOPER = {'hxf_md5': 'made up', 'mirror': '0x1', 'settings': '0x2', 'fs_tab': '0x3'}


def test_only_a_developer_file_is_taken_for_one(tmp_path):
    file = tmp_path / 'x.live.json'
    for holds, taken in (({}, False), ({'hxf_md5': 'x', 'VARIANT': 'FN6c', 'MIRROR': 1}, False), (DEVELOPER, True),
                         ({'fm_ptr': '0x1', 'hxf_md5': 'x', 'mirror': '0x2'}, True)):
        file.write_text(json.dumps(holds))
        assert is_developer_file(file) is taken, holds


def test_a_developer_file_of_other_firmware_is_asked_for_anew(page, tools, tmp_path):
    old, new = tmp_path / 'old.live.json', tmp_path / 'new.live.json'
    old.write_text(json.dumps(DEVELOPER)), new.write_text(json.dumps(DEVELOPER))
    rig = page()
    rig.area._choices.put({'floorLiveJson': str(old)})
    tools.answers['send'] = {'event': 'error', 'why': 'no-developer-file', 'message': 'The Floor did not take the fast transfer.'}
    rig.floor('send')
    question = asked(rig)
    assert 'old.live.json' in question['text'] and question['buttons'] == ['Choose the file', 'Cancel']
    assert 'Downloads' not in question['detail']
    rig.ask('chosen', {'kind': 'answer', 'id': question['id'], 'button': 0})
    rig.until(lambda: {'type': 'choose', 'kind': 'liveJson'} in rig.lines)
    rig.floor('check')                                  # (a reading meanwhile does not lose what waits)
    rig.until(lambda: 'status' in tools.runs)
    rig.idle()
    tools.answers['send'] = {'event': 'done'}
    rig.ask('chosen', {'kind': 'liveJson', 'id': None, 'paths': [str(new)]})
    rig.until(lambda: tools.runs.count('send') == 2)
    rig.idle()


def test_a_yes_that_meets_a_reading_starts_its_job_after_it_and_is_then_gone(page, tools):
    rig = page()
    (rig.folder / 'floor-look.json').unlink()
    (rig.folder / 'floor-sent.json').write_text('{"from_floor": true}')
    rig.floor('apply')
    question = asked(rig)
    tools.hold.clear()
    rig.floor('check')                                  # (the Floor is read by itself meanwhile)
    rig.until(lambda: 'status' in tools.runs)
    rig.ask('chosen', {'kind': 'answer', 'id': question['id'], 'button': 0})
    rig.until(lambda: rig.area._art._next)
    tools.hold.set()
    rig.until(lambda: 'look' in tools.runs)
    rig.idle()
    assert tools.runs == ['scenes', 'status', 'scenes', 'scenes', 'look'] and rig.area._art._next is None
    (rig.folder / 'floor-look.json').unlink()           # (not known again)
    (rig.folder / 'floor-sent.json').write_text('{"from_floor": true}')
    rig.floor('apply')
    asked(rig, 1)
    rig.idle()
    assert tools.runs.count('look') == 1


def test_a_yes_that_meets_a_send_is_dropped():
    art = ArtPacks(SimpleNamespace(), lambda state: None, lambda words: None)
    art._work, art._said = 'send', {'text': 'Sending', 'busy': True}
    art._missing = lambda kind: None
    art._go('apply', frozenset({('fresh',)}))
    assert art._next is None


def test_strange_looks_are_asked_about_in_the_apps_box(page, tools):
    tools.answers['scenes'] = {'event': 'scenes', 'card': {'5': 'dusk'}, 'blocks': {'card': None}}
    rig = page()
    rig.floor('send')
    question = asked(rig)
    assert question['buttons'] == ['Replace', 'Cancel']
    assert 'ONE 000 Preset 0' in question['text']           # (number 5 of the Floor's is its first place here)
    rig.ask('chosen', {'kind': 'answer', 'id': question['id'], 'button': 1})
    rig.floor('send')
    question = asked(rig, 1)
    assert 'send' not in tools.runs and not any('went wrong' in text for text in rig.notices())
    rig.ask('chosen', {'kind': 'answer', 'id': question['id'], 'button': 0})
    rig.until(lambda: 'send' in tools.runs)
    rig.idle()


def test_a_download_without_the_internet_is_said_in_words(page, tools, monkeypatch):
    def none(*asked, **more):
        raise urllib.error.URLError(OSError(11001, 'getaddrinfo failed'))
    monkeypatch.setattr(urllib.request, 'urlopen', none)
    monkeypatch.setattr(floor_send, '_open_asset', REAL_OPEN_ASSET)
    rig = page()
    rig.floor('artGet', variant='named')
    rig.until(lambda: (rig.last('floor') or {}).get('said', {}).get('text') == UNREACHED)
    assert not any('urlopen' in text or 'Errno' in text for text in rig.notices())


def test_a_download_that_fails_at_once_is_not_said_to_go_on(page, tools, monkeypatch):
    def broken(*asked):
        raise OSError('no way')

    def ended_first(thread):                            # (the download is over before its start returns)
        start(thread)
        if 'art_get' in getattr(getattr(thread, '_target', None), '__qualname__', ''):
            thread.join(5)
    monkeypatch.setattr(floor_send, 'download_pack', broken)
    rig, start = page(), threading.Thread.start
    monkeypatch.setattr(threading.Thread, 'start', ended_first)
    rig.floor('artGet', variant='named')
    rig.until(lambda: (rig.area._art._actions().art or {}).get('error'))
    rig.idle()
    assert rig.area._art._said == rig.last('floor')['said'] == {'text': 'no way', 'busy': False}


def test_how_a_download_ended_is_there_after_the_reading_that_ran_beside_it(page, tools, monkeypatch):
    def none(*asked, **more):
        raise urllib.error.URLError(OSError(11001, 'getaddrinfo failed'))
    monkeypatch.setattr(urllib.request, 'urlopen', none)
    monkeypatch.setattr(floor_send, '_open_asset', REAL_OPEN_ASSET)
    rig = page()
    rig.until(lambda: rig.session.view.connected)
    art, reads, go = rig.area._art, threading.Event(), threading.Event()
    rig.until(lambda: art._work is None)
    real = art._looks.read
    monkeypatch.setattr(art._looks, 'read', lambda *asked: (reads.set(), go.wait(20), real(*asked))[2])
    art.arrived()
    assert reads.wait(20)
    rig.floor('artGet', variant='named')
    rig.until(lambda: (art._actions().art or {}).get('error'))
    go.set()
    rig.idle()
    rig.until(lambda: rig.last('floor')['said'] == {'text': UNREACHED, 'busy': False})


# -- downloads
def test_a_download_shows_its_way_and_its_pictures_are_used(page, tools, monkeypatch):
    go = threading.Event()

    def download(variant, progress, stop):
        progress(100_000_000, 246_000_000)
        assert go.wait(4)
        return pack(tools.art / variant), 1
    monkeypatch.setattr(floor_send, 'download_pack', download)
    rig = page()
    rig.floor('use', choice='real-plain')
    rig.until(lambda: rig.head() == 'need-download')
    assert rig.last('options')['realNames'] is True and rig.area._choices.pictures == '3d'
    rig.floor('artGet', variant='plain')
    rig.until(lambda: rig.row_of('real-plain')['pc'] == {'state': 'downloading', 'done': 100_000_000, 'total': 246_000_000})
    before = len(rig.posts('floor'))
    rig.floor('artGet', variant='named')                # (one at a time)
    rig.until(lambda: len(rig.posts('floor')) > before)
    go.set()
    rig.until(lambda: rig.row_of('real-plain')['pc']['state'] == 'installed')
    assert rig.row_of('real-named')['pc']['state'] == 'not-downloaded'
    kept = Choices(rig.area._data).settings
    assert kept['realGearArt'] == {'folder': str(tools.art), 'variant': 'plain'} and kept['showGearAs'] == 'real-plain'
    assert rig.area._choices.pictures == 'plain' and floor_send.gear_folder(kept) == tools.art / 'plain'


def test_a_download_changes_no_choice(page, tools, monkeypatch):
    monkeypatch.setattr(floor_send, 'download_pack', lambda variant, progress, stop: (pack(tools.art / variant), 1))
    rig = page()
    rig.area._choices.put({'realNames': True})          # (real names, 3D pictures, chosen in the menu)
    rig.floor('artGet', variant='named')
    rig.until(lambda: rig.last('floor') and rig.row_of('real-named')['pc']['state'] == 'installed')
    assert rig.last('floor')['choice'] == 'real-3d' and rig.area._choices.pictures == '3d'


@pytest.mark.parametrize('variant, row, name', [('captures', 'capture-set', 'download_captures'), ('named', 'real-named', 'download_pack')])
def test_a_download_is_stopped_and_can_be_tried_again(page, tools, monkeypatch, variant, row, name):
    def download(*given):
        progress, stop = given[-2:]
        progress(1, 10)
        assert stop.wait(4)
        raise floor_send.SendError('Download stopped.')
    monkeypatch.setattr(floor_send, name, download)
    monkeypatch.setattr(floor_send, 'capture_art', lambda settings=None: None)
    rig = page()
    rig.floor('artGet', variant=variant)
    rig.until(lambda: rig.last('floor') and rig.row_of(row)['pc']['state'] == 'downloading')
    rig.floor('artStop')
    rig.until(lambda: rig.row_of(row)['pc'].get('error') == 'Download stopped.')


def test_the_packs_of_the_other_program_are_used_and_left_alone(tmp_path, monkeypatch):
    theirs, ours = tmp_path / 'theirs', tmp_path / 'ours'
    named = pack(theirs / 'art' / 'real-gear' / 'named')
    pack(ours / 'art' / 'real-gear' / 'plain')
    (pack(theirs / 'art' / 'real-gear' / 'plain') / 'y.png').write_bytes(b'')
    for name, folder in (('DATA', ''), ('ART_DIR', 'art/real-gear'), ('CAPTURE_DIR', 'art/nam-gear-art/full')):
        monkeypatch.setattr(floor_send, name, ours / folder)
    bring_art(theirs)
    assert floor_send.pack_state() == {'named': True, 'plain': True} and not floor_send.CAPTURE_DIR.exists()
    assert os.path.samefile(floor_send.ART_DIR / 'named' / 'x.png', named / 'x.png')
    assert not (floor_send.ART_DIR / 'plain' / 'y.png').exists()                # (what is here already stays)
    monkeypatch.setattr(floor_send, 'ART_DIR', ours / 'again')
    monkeypatch.setattr(floor_send, 'DATA', ours)
    monkeypatch.setattr(os, 'link', lambda *a: (_ for _ in ()).throw(OSError('another disk')))
    (theirs / 'again').mkdir()
    pack(theirs / 'again' / 'named')
    bring_art(theirs)
    assert list((ours / 'again').iterdir()) == [] and [p.name for p in named.iterdir()] == ['x.png']


# -- gear as the Floor has it
def test_the_pages_pictures_and_names_follow_each_reading(tmp_path, tools):
    """With HX Edit's own catalog: `folders` and `catalog` are made anew when, and only when, the Floor's gear is another."""
    files, symbol = main.Files(real_data.path_of('HX_EDIT_DIR'), tmp_path / 'data'), 'HD2_AmpA30FawnBrt'
    named, words, followed, posts = pack(tools.art / 'named'), [], [], []
    looks = FloorLooks(None, tools.pipe, SimpleNamespace(folder=tmp_path, payload_metadata=dict), files.choices, LooksGuard(tmp_path / 'data'))
    art = ArtPacks(looks, posts.append, words.append, lambda: followed.append(1))
    art._actions().state = lambda fresh=True: {'follow': floor_send.gear_shown(files.choices.settings, tmp_path)}
    name = lambda: files.catalog()['models'][symbol]['name']                    # noqa: E731

    def read(answer):
        tools.answers['status'] = answer
        posts.clear()
        art.ask('check', None)
        doubles.until(lambda: posts and 'within' not in posts[-1] and not art._showing.locked())   # (the last showing comes after the work)
        messages = files.follow(None)
        return [m['type'] for m in messages], messages and messages[0]['folders'].get('realgear')
    helix = name()
    assert read(reading('named', 'real')) == (['folders', 'catalog', 'store', 'dspCosts'], str(named)) and name() != helix
    assert read(reading('named', 'real')) == ([], [])
    assert read({'event': 'error', 'why': 'error', 'message': 'no'}) == ([], [])                # (not read: as last seen)
    assert read(reading('plain', 'real'))[1] is None                            # (a pack this PC does not have: 3D)
    assert read(reading('named', 'helix'))[1] == str(named) and name() == helix
    assert read(reading('named', 'helix', partial=True))[1] is None             # (a send stopped part way is not followed)
    assert read(reading('named', 'real'))[1] == str(named)
    assert read({'event': 'status', 'firmware': {'artPacks': False}})[1] is None and name() == helix
    files.choices.settings.update(showGearAs='helix-3d', realNames=False)
    art.ask('use', 'real-named')                        # (nothing is known of the Floor: what is chosen here, at once)
    assert files.follow(None)[0]['folders']['realgear'] == str(named) and name() != helix
    assert Choices(tmp_path / 'data').settings['showGearAs'] == 'real-named'
    looks.close()


def test_a_reading_sends_the_pages_the_new_catalog(page, tools):
    pack(tools.art / 'named')
    tools.answers['status'] = reading('named', 'real')
    rig = page()
    choices, made = rig.area._choices, []

    def follow(firmware):                               # (as main.Files: the messages, when something is another one)
        now = choices.pictures, choices.names_now()
        if made and made[-1] == now:
            return []
        made.append(now)
        return [{'type': 'catalog', 'catalog': {'gear': list(now)}}]
    rig.pages._shown.follow = follow
    rig.floor('check')
    for name in ('workbench', 'focus'):
        rig.until(lambda name=name: (rig.last('catalog', name) or {}).get('gear') == ['named', True])
    assert rig.last('options')['realNames'] is True


class WithLibrary(Unbound):
    """The settings' host with the library's area beside it."""

    def more_areas(self, transport):
        from hxhost.floorjobs import FloorJobs
        from hxhost.shelf import open_library
        from test_area_library import Models
        self.library = open_library(self.choices.folder / 'own')
        floor_send.keep_reading(reading('3d', 'helix'), self.library.folder)
        self.area = area_library.LibraryArea(FloorJobs(transport), self.library, Models(), self.choices, self.choices.folder)
        return [self.area]


def test_art_packs_says_the_names_of_the_floors_setting_as_it_changes(tmp_path, tools):
    import floor_unbound
    host = WithLibrary(tmp_path)
    try:
        names = floor_unbound.ROW_BASE + floor_unbound.MODEL_NAMES
        host.until(lambda: host.last('floor') and host.last('floor')['namesSwitch'] is True)
        assert host.last('floor')['follow']['names'] == 'helix' and host.last('floor')['choice'] == 'helix-3d'
        host.ask('floorSetting', {'id': names, 'to': 1, 'from': host.rows()[names]['at']})
        host.until(lambda: host.last('floor')['follow']['names'] == 'real' and host.last('floor')['floor']['names'] == 'real')
        assert host.last('floor')['headline']['key'] == 'names' or 'names' in host.last('floor')['notes']
        assert host.last('options')['realNames'] is True and tools.runs == []
    finally:
        host.end()


def test_a_firmware_without_the_names_setting_is_followed_too(tmp_path):
    choices = Choices(tmp_path)
    choices.names_switch = lambda: False
    choices.follow({'names': 'real', 'pictures': '3d', 'follows': {'names': True, 'pictures': True}})
    options = choices.options()['options']
    assert options['realNames'] is options['namesFromFloor'] is True and options['namesNote'].endswith('They come with its firmware.')
    assert choices.keep('realNames', 'realNames')[0]['type'] == 'notice' and 'realNames' not in choices.settings


def test_what_the_shared_modules_say_is_in_this_programs_words_and_folders_stay(page, tools, monkeypatch):
    rig = page()
    theirs = 'the Floor tools (hx-unbound-floor next to this editor: run setup.ps1 again)'
    tools.missing[:] = [theirs]
    rig.floor('send')
    rig.until(lambda: 'Missing: the Floor tools (File > Preferences gets them).' in rig.notices())
    rig.until(lambda: (rig.last('floor') or {}).get('missing') == ['the Floor tools (File > Preferences gets them)'])
    art = rig.area._art
    art._actions().art = {'variant': 'named', 'running': False, 'error': 'Send to Floor first.', 'folder': 'C:/Send to Floor first.'}
    monkeypatch.setattr(art._looks.live, 'view', lambda: {'phase': 'error', 'text': 'needs it (HX_LIVE_JSON).'})
    art.show()
    state = rig.last('floor')
    assert state['art']['error'].startswith('press Update your Floor') and state['art']['folder'] == 'C:/Send to Floor first.'
    assert state['live_state']['text'] == 'needs it.'

    def broken(*_, **__):
        raise floor_send.SendError('The Floor tools are not there: run setup.ps1 again.')
    monkeypatch.setattr(floor_send, 'packs_state', broken)
    art.show()
    state = rig.last('floor')
    assert state['error'] == state['headline']['message'] == 'The Floor tools are not on this PC: File > Preferences gets them.'


def test_a_question_about_the_developer_file_needs_no_floor(page, tools):
    rig = page()
    tools.missing[:] = [floor_send.LIVE_MISSING]
    rig.floor('send')
    question = asked(rig)
    rig.fake.lose_link(away=60)
    rig.until(lambda: any(text.startswith('No Helix Floor') for text in rig.notices()))
    before = len(rig.notices())
    rig.pages.handle({'type': 'action', 'page': 'workbench', 'name': 'chosen', 'value': {'kind': 'answer', 'id': question['id'], 'button': 0}})
    rig.until(lambda: {'type': 'choose', 'kind': 'liveJson'} in list(rig.lines))
    assert rig.notices()[before:] == []
