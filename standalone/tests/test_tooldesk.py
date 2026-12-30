"""Asked, fetched, goes on: the tools of other projects are missing, the player is asked on a made-up Floor, a made-up GitHub gives them."""
import os
import threading
import time
from pathlib import Path

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import floor_amps
import floor_capture_store
import floor_inventory
import floor_lite_store
import floor_send
import focus_view
import nam_library
import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from hxhost import folders, toolfetch
from hxhost.area_library import NOT_MATCHED
from hxhost.area_preferences import PreferencesArea
from hxhost.artpacks import ArtPacks
from hxhost.captureput import CapturePut
from hxhost.choices import Choices
from hxhost.tooldesk import BUSY, CANCELLED, REFUSED, UNUSED, ToolDesk
from hxhost.toolfetch import CONVERTER, FLOOR, Fetched
from hxhost.versions import Versions
from hxhost.work import Work
from test_area_library import CAPTURE, Rig, dones, drawn
from test_floor_amps import convert, give
from test_floor_store_queue import add, converter

import made_tools
from test_folders import tools as own_tools_at


@pytest.fixture
def github(monkeypatch, tmp_path):
    """And a PC that has none of the tools: neither beside this checkout nor named by whoever runs the tests."""
    made = made_tools.GitHub()
    made_tools.use(monkeypatch.setattr, made)
    monkeypatch.setenv(folders.TOOLS_NAME, 'x')         # (so that it is as before afterwards)
    monkeypatch.delenv(folders.TOOLS_NAME)
    monkeypatch.setattr(floor_send, 'ROOT', tmp_path / 'program' / 'app')
    monkeypatch.setattr(floor_lite_store, 'CONVERTER', None)
    monkeypatch.setattr(floor_lite_store, '__file__', str(tmp_path / 'program' / 'app' / 'src' / 'floor_lite_store.py'))
    assert not floor_lite_store.converter_path().is_file()
    yield made
    made.close()


@pytest.fixture
def rigs(tmp_path, monkeypatch, github):
    made = []

    def make(**more):
        def desk(choices, work):
            fetched = Fetched(tmp_path / 'data')
            choices.followed = folders.ToolsFolder(fetched.folder)
            choices.followed(choices.settings)
            return ToolDesk(fetched, choices, work)
        rig = Rig(tmp_path, desk=desk, **more)
        made.append(rig)
        rig.asks = lambda: [line for line in list(rig.lines) if line['type'] == 'ask']
        rig.answer = lambda button, nth=-1: rig.ask('chosen', {'kind': 'answer', 'id': rig.asks()[nth]['id'], 'button': button})
        rig.far = lambda: [line['text'] for line in list(rig.lines) if line['type'] == 'fetching']
        return rig
    monkeypatch.setattr(floor_capture_store, '_default_convert', lambda path, timeout: converter()(path))
    monkeypatch.setattr(nam_library, 'full_capable', lambda path: True)
    monkeypatch.setattr(floor_amps, 'default_convert', lambda library, identity, variant, timeout=None: convert()(identity, variant))
    yield make
    for rig in made:
        rig.desk.close()
        rig.end()
    focus_view.set_store_captures(False)


def there(name):
    return toolfetch.TOOLS[name].commit[:12]


# -- what the player asked for
def test_nam_full_is_asked_about_fetched_and_goes_on_by_itself(rigs, github):
    rig = rigs()
    identity = add(rig.library, 1)
    drawn(rig, [identity])
    assert not rig.asks() and not github.asked           # (a start and a Floor that comes ask nothing)
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    [question] = rig.until(rig.asks)
    assert question['text'] == 'Sending this capture to your Floor needs the Floor tools from the HX Unbound project (GPL-3), about 1 MB from GitHub. Get them?'
    assert question['buttons'] == ['Download', 'Not now'] and question['cancel'] == 1 and not github.asked and not rig.store.files
    rig.answer(0)
    rig.until(lambda: rig.store.files)
    rig.until(lambda: (rig.row(identity)['floorStore'] or {}).get('state') == 'on-floor')
    assert len(rig.asks()) == len(github.asked) == 1 and 'Downloaded: the Floor tools.' in rig.notices()
    assert rig.far()[0].startswith('Downloading the Floor tools: 0 of about 1 MB') and rig.far()[-1] == ''
    other = add(rig.library, 2)                          # (they are there now)
    drawn(rig, [other])
    rig.ask('library', {'do': 'storeSend', 'id': other})
    rig.until(lambda: len(rig.store.files) == 2)
    assert len(rig.asks()) == 1


def test_not_now_sends_nothing_and_the_next_time_asks_again(rigs, github):
    rig = rigs()
    identity = add(rig.library, 1)
    drawn(rig, [identity])
    for n in (1, 2):
        rig.ask('library', {'do': 'storeSend', 'id': identity})
        rig.until(lambda: len(rig.asks()) == n)
        rig.answer(1)
        rig.until(lambda: rig.notices().count(REFUSED) == n)
    time.sleep(0.2)
    assert not github.asked and not rig.store.files and not rig.library.floor_queue()


def test_an_amp_that_needs_both_is_one_question(rigs, github):
    rig = rigs(amps=True)
    identity = add(rig.library, 1)
    give(rig.library, identity, 'light16', gear='amp')
    drawn(rig, [identity])
    send = {'do': 'ampSend', 'id': identity, 'value': {'num': 7, 'variants': ['full', 'original'], 'replace': False}}
    rig.ask('library', send)
    [question] = rig.until(rig.asks)
    assert 'the Floor tools from the HX Unbound project and the NAM converter from the helix-lt-nam project (GPL-3), about 1 MB' in question['text']
    rig.answer(1)
    [said] = rig.until(lambda: dones(rig, 'ampDone'))    # (the page's dialog does not wait for ever)
    assert not said['ok'] and 'was not downloaded' in said['words']
    rig.ask('library', send)
    rig.until(lambda: len(rig.asks()) == 2)
    rig.answer(0)
    [said] = rig.until(lambda: dones(rig, 'ampDone')[1:])
    assert said['ok'], said
    assert len(github.asked) == 2 and {n for n, _ in rig.held} == {7}


def test_art_packs_offers_the_tools_and_reads_the_floor_with_them(rigs, github, monkeypatch):
    ran = []
    monkeypatch.setattr(floor_send, 'run_tool', lambda action, *_, command=None, **__: ran.append(command) or {'event': 'status', 'why': 'not-connected'})
    monkeypatch.setattr(floor_send, 'hx_edit_res', lambda: Path('res'))      # (HX Edit's, here or not)
    rig = rigs(reads=True)
    rig.listed()
    rig.ask('floor', {'do': 'refresh'})
    rig.until(lambda: ((rig.last('floor') or {}).get('headline') or {}).get('key') == 'no-tools')
    assert rig.last('floor')['toolsGet'] is True and not rig.asks() and not ran
    rig.ask('floor', {'do': 'check'})
    rig.until(rig.asks)
    rig.answer(0)
    rig.until(lambda: ran)
    assert there(FLOOR) in ran[0][1]                     # (the fetched tool is what is run)
    rig.until(lambda: rig.last('floor')['headline']['key'] != 'no-tools' and rig.last('floor')['connection']['tools'])


@pytest.mark.parametrize('kind', ['send', 'apply'])
def test_a_send_or_a_look_asks_first(rigs, kind, monkeypatch):
    rig = rigs()
    rig.listed()
    done = []
    monkeypatch.setattr(ArtPacks, '_missing', lambda self, what: done.append(what) or 'Enough.')
    rig.ask('floor', {'do': kind})
    rig.until(rig.asks)
    assert not done
    rig.answer(0)
    rig.until(lambda: done == [kind])


def test_a_capture_that_is_to_be_heard_or_put_into_a_slot_asks_for_the_converter(rigs, monkeypatch):
    rig = rigs(store=False)
    identity = add(rig.library, 1)
    rig.until(lambda: (rig.last('state') or {}).get('preset'))
    monkeypatch.setattr(CapturePut, 'why_not', lambda self: '')
    put, brought = CapturePut(rig.area, lambda value: None), []
    monkeypatch.setattr(put, '_bring', lambda *given: brought.append(given))
    monkeypatch.setattr(rig.area, 'in_turn', lambda key, run, *_: run())
    put.asks['load'](identity)
    assert 'Putting this capture on the Floor needs the NAM converter' in rig.until(rig.asks)[0]['text'] and not brought
    rig.answer(0)
    assert rig.until(lambda: brought)[0][0] == identity


def test_versions_of_a_capture_ask_for_the_converter_before_the_training_tools(rigs):
    rig = rigs()
    identity = add(rig.library, 1)
    said = []
    versions = Versions(rig.library, lambda: None, said.append, lambda do, *given: do(*given), need=rig.desk.need)
    versions.asks['optimize'](identity, 'light16')
    assert 'needs the NAM converter' in rig.until(rig.asks)[0]['text'] and not versions.view()['tools'].get('ask')
    rig.answer(0)
    rig.until(lambda: versions.view()['tools'].get('ask') or versions.busy)


# -- what works in the background
def test_the_slots_are_matched_quietly_once_the_converter_is_there(rigs, github, monkeypatch):
    primed = []
    monkeypatch.setattr(floor_inventory, 'prime_library', lambda library, script, *_, **__: primed.append(script))
    rig = rigs(irs={4: ('Old One', CAPTURE)})
    rig.listed()
    rig.until(lambda: rig.last('state').get('slotsNote') == NOT_MATCHED)
    assert not rig.asks() and not primed and not github.asked and rig.notices() == []
    rig.desk.get(CONVERTER)
    rig.until(lambda: primed and rig.last('state').get('slotsNote') is None)
    assert there(CONVERTER) in str(primed[0]) and len(primed) == 1


def test_a_floor_without_strange_captures_says_nothing_of_the_converter(rigs):
    rig = rigs()
    rig.listed()
    time.sleep(0.2)
    assert rig.last('state').get('slotsNote') is None


def test_the_live_look_starts_when_the_tools_have_come(rigs, monkeypatch):
    woken = []
    rig = rigs()
    rig.listed()
    rig.until(lambda: rig.area._settled)
    monkeypatch.setattr(rig.area._looks, 'waiting', lambda: woken.append(1))
    rig.desk.get(FLOOR)
    rig.until(lambda: woken)
    assert not rig.asks()


# -- how it goes
def test_a_download_is_stopped_and_nothing_of_it_stays(rigs, github, tmp_path):
    rig = rigs()
    identity = add(rig.library, 1)
    drawn(rig, [identity])
    github.slow = 0.05
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(rig.asks)
    rig.answer(0)
    rig.until(lambda: rig.far() and github.asked)
    assert rig.jobs.work.busy
    begun = time.monotonic()
    rig.desk.stop()
    assert time.monotonic() - begun < 1 and rig.far()[-1] == '' and CANCELLED in rig.notices()
    rig.until(lambda: not rig.jobs.work.busy)
    rig.until(lambda: not list((tmp_path / 'data').rglob('.part-*')))
    assert not rig.desk.there(FLOOR) and not rig.store.files
    github.slow = 0
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(lambda: len(rig.asks()) == 2)
    rig.answer(0)
    rig.until(lambda: rig.store.files)


def test_what_went_wrong_is_said_and_can_be_tried_again(rigs, github):
    rig = rigs()
    identity = add(rig.library, 1)
    drawn(rig, [identity])
    project, whole = toolfetch.TOOLS[FLOOR].project, github.zips[toolfetch.TOOLS[FLOOR].project]
    github.zips[project] = 500
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(rig.asks)
    rig.answer(0)
    rig.until(lambda: len(rig.asks()) == 2)
    assert rig.asks()[1]['text'] == 'GitHub refused it (500). Try again later.' and rig.asks()[1]['buttons'] == ['Try again', 'Not now']
    github.zips[project] = whole
    rig.answer(0, 0)                                    # (the first question is over)
    time.sleep(0.1)
    assert len(github.asked) == 1
    rig.answer(0)
    rig.until(lambda: rig.store.files)


def test_what_was_fetched_and_cannot_be_used_is_said_and_not_asked_about_again_and_again(tmp_path, github):
    choices, said, lines, done = Choices(tmp_path), [], [], []
    desk = ToolDesk(Fetched(tmp_path / 'data'), choices, Work())        # (nothing leads the program to the fetched folder)
    desk.say, desk.send = said.append, lines.append
    desk.need([CONVERTER], 'Sending', lambda: done.append('then'), lambda: done.append('instead'))
    asks = [line for line in lines if line['type'] == 'ask']
    desk.own['answer:tools']('workbench', {'id': asks[0]['id'], 'button': 0})
    end = time.monotonic() + 4
    while not done and time.monotonic() < end:
        time.sleep(0.005)
    assert done == ['instead'] and said == [UNUSED] and len([line for line in lines if line['type'] == 'ask']) == 1


def test_things_asked_for_meanwhile_wait_for_the_same_download(tmp_path, github):
    choices, lines, done = Choices(tmp_path / 'data'), [], []
    fetched = Fetched(tmp_path / 'data')
    choices.followed = folders.ToolsFolder(fetched.folder)
    desk = ToolDesk(fetched, choices, Work())
    desk.send, desk.say = lines.append, lambda text: None
    asks = lambda: [line for line in list(lines) if line['type'] == 'ask']      # noqa: E731

    def until(true):
        end = time.monotonic() + 4
        while not true():
            assert time.monotonic() < end, lines
            time.sleep(0.005)
    assert not desk.need([FLOOR], 'One', lambda: done.append(1))
    assert not desk.need([FLOOR], 'Two', lambda: done.append(2))
    assert not desk.need([FLOOR, CONVERTER], 'Three', lambda: done.append(3))
    assert len(asks()) == 1
    desk.own['answer:tools']('', {'id': asks()[0]['id'], 'button': 0})
    until(lambda: len(asks()) == 2)                     # (what the third lacks still)
    until(lambda: done == [1, 2])
    assert asks()[1]['text'].startswith('Three needs the NAM converter from the helix-lt-nam project (GPL-3), about 1 MB from GitHub. Get it?')
    desk.own['answer:tools']('', {'id': asks()[1]['id'], 'button': 0})
    until(lambda: done == [1, 2, 3])
    assert desk.need([FLOOR, CONVERTER], 'Four', lambda: done.append(4)) and done == [1, 2, 3]


def test_the_end_of_the_program_stops_a_download(rigs, github):
    rig = rigs()
    github.slow = 0.05
    rig.desk.get(FLOOR)
    rig.until(lambda: github.asked)
    begun = time.monotonic()
    rig.jobs.work.close()
    assert time.monotonic() - begun < 2 and not rig.desk.there(FLOOR)


# -- the Preferences window
@pytest.fixture
def window(rigs):
    rig = rigs()
    area = PreferencesArea(rig.choices, lambda choice, then: then(), desk=rig.desk)
    area.send, area.post, area.say, area.refresh = rig.lines.append, lambda *_: None, lambda text: None, lambda: None
    rig.prefs = lambda what, **more: area.own['preferences']('workbench', {'what': what, **more})
    rig.shown = lambda: [line for line in list(rig.lines) if line['type'] == 'preferences']
    rig.tool = lambda name=FLOOR: next(t for t in rig.shown()[-1]['preferences']['fetched'] if t['name'] == name)
    rig.listed()
    rig.prefs('read')
    return rig


def test_preferences_shows_gets_and_removes_them(window):
    rig = window
    assert (rig.tool()['from'], rig.tool()['removable'], rig.tool(CONVERTER)['words']) == ('', False, 'NAM converter')
    rig.prefs('tools', do='get', name=FLOOR)
    rig.until(lambda: rig.tool()['from'] == 'fetched' and not rig.jobs.work.busy)
    assert there(FLOOR) in rig.tool()['path'] and rig.tool()['removable'] and not rig.tool()['getting'] and not rig.asks()
    assert os.environ[folders.TOOLS_NAME] == rig.tool()['path']
    rig.prefs('tools', do='remove', name=FLOOR)
    rig.until(lambda: rig.tool()['from'] == '')
    assert not rig.tool()['removable'] and folders.TOOLS_NAME not in os.environ
    for bad in (None, ['x'], 'x'):
        rig.prefs('tools', do='get', name=bad), rig.prefs('tools', do='remove', name=bad)


def test_preferences_shows_how_far_it_is_and_stops_it(window, github):
    rig = window
    github.slow = 0.05
    rig.prefs('tools', do='get', name=CONVERTER)
    rig.until(lambda: rig.tool(CONVERTER)['getting'].startswith('Downloading the NAM converter'))
    assert not rig.tool()['getting']
    rig.prefs('tools', do='stop')
    rig.until(lambda: not rig.tool(CONVERTER)['getting'])
    assert rig.tool(CONVERTER)['from'] == ''


def test_nothing_is_removed_while_something_runs(window):
    rig = window
    rig.prefs('tools', do='get', name=FLOOR)
    rig.until(lambda: rig.tool()['from'] == 'fetched' and not rig.jobs.work.busy)
    end = threading.Event()
    rig.jobs.work.follow(lambda: not end.is_set(), 'A send.')
    rig.prefs('tools', do='remove', name=FLOOR)
    rig.until(lambda: rig.shown()[-1]['note'] == BUSY)
    assert rig.tool()['from'] == 'fetched'
    end.set()


# -- which folder counts
def test_folders_of_ones_own_go_before_the_fetched_one(tmp_path, github, monkeypatch):
    fetched = Fetched(tmp_path / 'data')
    got = fetched.fetch(FLOOR)
    used = lambda settings: floor_send.tools_root(settings)                     # noqa: E731
    follow = folders.ToolsFolder(fetched.folder)
    follow({})
    assert used({}) == got
    beside = own_tools_at(tmp_path / 'program' / 'hx-unbound-floor')
    follow({})
    assert used({}) == beside and folders.TOOLS_NAME not in os.environ
    given, chosen = own_tools_at(tmp_path / 'given'), {folders.TOOLS: str(own_tools_at(tmp_path / 'chosen'))}
    monkeypatch.setenv(folders.TOOLS_NAME, str(given))
    follow = folders.ToolsFolder(fetched.folder)
    follow({})
    assert used({}) == given
    follow(chosen)
    assert used(chosen) == tmp_path / 'chosen'


def test_a_folder_of_ones_own_that_is_too_old_gives_way_to_the_fetched_one(tmp_path, github, monkeypatch):
    fetched, old = Fetched(tmp_path / 'data'), own_tools_at(tmp_path / 'old', contract=1)
    monkeypatch.setenv(folders.TOOLS_NAME, str(old))
    follow = folders.ToolsFolder(fetched.folder)
    follow({})
    assert floor_send.tools_root({}) == old             # (nothing better is there: the player is asked for a newer one)
    got = fetched.fetch(FLOOR)
    follow({})
    assert floor_send.tools_root({}) == got


def test_a_converter_of_ones_own_goes_before_the_fetched_one(tmp_path, github, monkeypatch):
    fetched = Fetched(tmp_path / 'data')
    got = fetched.fetch(CONVERTER) / 'tools' / 'nam2ir.py'
    folders.ToolsFolder(fetched.folder)({})
    assert floor_lite_store.converter_path() == got
    own = tmp_path / 'mine.py'
    own.write_text('')
    monkeypatch.setattr(floor_lite_store, 'CONVERTER', own)
    folders.ToolsFolder(fetched.folder)({})
    assert floor_lite_store.converter_path() == own
