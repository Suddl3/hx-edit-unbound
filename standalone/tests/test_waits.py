"""The Floor's storage is left alone for a while after a load or a changed setting. Whoever goes on at the unit in that time finds nothing
written that was meant for the preset before, or for a place, slot or number that holds something else by now."""
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest
from fakefloor import FakeFloor
from fakefloor.floor import StoredPreset
from fakefloor.link import settling
from hxhost import area_places, irfile
from hxhost.area_favourites import CHANGED, NO_COPY, OTHER_BLOCK
from hxhost.area_save import SaveArea
from hxhost.client import FloorClient
from hxhost.errors import OtherPreset
from hxhost.floorjobs import FloorJobs
from hxhost.irs import IrError, IrLibrary
from hxhost.kept import Kept
from hxhost.preset import Preset
from hxhost.presetstore import Held, NotStored, PresetStore
from hxhost.protocol import Ed, K, Lib
from hxhost.restore import Restorer
from hxhost.session import NOT_SAVED, OTHER_NOW, STORED_NOW
from hxhost.toollink import preset_lists
from hxhost.view import Place
from hxhost.work import Work
from made_up import floor
from test_area_favourites import FavDesk, kept_block
from test_area_places import Places, at
from test_area_save import seen
from test_session import PACE, Rig

SETTLE = 0.5
SETTING = 14                                            # one of the Floor's own: changed at the unit, it begins the wait


def stir(fake, client):
    """A setting is changed at the unit: nothing is stored for SETTLE."""
    fake.foot_setting(SETTING, 1)
    end = time.monotonic() + 1
    while client._unsettled() < SETTLE / 2:
        assert time.monotonic() < end
        time.sleep(0.002)


def meanwhile(fake, client, ask, foot, *commands):
    """ask() just after a change at the unit, and foot() while it waits. commands: what must not have gone out by then."""
    stir(fake, client)
    ask()
    time.sleep(SETTLE / 4)
    assert not [c for _, c, _ in fake.requests if c in commands]
    foot()
    time.sleep(2 * SETTLE + 0.3)


@pytest.fixture
def rig():
    rig = Rig(floor(), timing=settling(SETTLE))
    yield rig
    rig.session.close()


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(Places, 'timing', settling(SETTLE))
    desk = Places(tmp_path / 'kept')
    yield desk
    desk.session.close()


@pytest.fixture
def favs(monkeypatch):
    monkeypatch.setattr(FavDesk, 'timing', settling(SETTLE))
    desk = FavDesk()
    desk.fake.favourites = [(name, kept_block('Two')) for name in 'ABC']
    desk.fav('read')
    desk.session.ask(lambda: desk.session.select(1))
    desk.rest()
    desk.fake.requests.clear()
    yield desk
    desk.session.close()


def fav(desk, **value):
    return lambda: desk.pages.handle({'type': 'action', 'page': 'command', 'name': 'fav', 'value': value})


# -- the loaded preset
@pytest.mark.parametrize('to', [None, Place(1, 3, 'Mine')], ids=['save', 'save as'])
def test_a_save_that_waits_while_the_foot_loads_another_stores_nothing(rig, to):
    before = dict(rig.fake.presets)
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    at_ = seen(rig)
    meanwhile(rig.fake, rig.client, lambda: rig.do('save', at_, to), lambda: rig.fake.foot_preset(0, 1), Ed.STORE_BUFFER)
    assert rig.fake.presets == before and not rig.sent(Ed.STORE_BUFFER) and rig.said == [NOT_SAVED]
    assert rig.view.place.number == 1 and rig.view.undo.saves == 0


def test_a_save_that_waits_is_made_when_the_preset_stays(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    at_ = seen(rig)
    meanwhile(rig.fake, rig.client, lambda: rig.do('save', at_), lambda: None, Ed.STORE_BUFFER)
    assert Preset.decode(rig.fake.presets[0, 0].blob).block(1).values[1] == 0.75 and rig.view.undo.saves == 1 and not rig.said


@pytest.mark.parametrize('to', [None, Place(1, 3, 'Mine')], ids=['save', 'save as'])
def test_a_knob_turned_at_the_unit_while_a_save_waits_is_saved_and_can_be_undone(rig, to):
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    at_ = seen(rig)
    meanwhile(rig.fake, rig.client, lambda: rig.do('save', at_, to), lambda: rig.fake.foot_value(1, 1, 0.25), Ed.STORE_BUFFER)
    place = (0, 0) if to is None else (1, 3)
    assert not rig.said and Preset.decode(rig.fake.presets[place].blob).block(1).values[1] == 0.25
    undo = rig.view.undo
    assert (undo.saves, undo.saved_at, undo.at) == (1, 2, 2) and not rig.view.changed and rig.value(1, 1) == 0.25
    for ask, value in (('undo', 0.75), ('undo', None), ('redo', 0.75), ('redo', 0.25)):
        rig.do(ask)
        rig.rest()
        assert value is None or rig.value(1, 1) == value
    assert rig.view.undo.at == 2 and not rig.view.undo.can_redo


def test_a_pedal_moved_while_a_save_waits_is_no_step(rig):
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    at_ = seen(rig)
    meanwhile(rig.fake, rig.client, lambda: rig.do('save', at_), lambda: rig.fake.foot_value(1, 0, 0.8), Ed.STORE_BUFFER)
    assert not rig.said and (rig.view.undo.saves, rig.view.undo.at) == (1, 1) and rig.value(1, 0) == pytest.approx(0.8)


def test_a_rename_that_waits_while_the_foot_loads_another(rig):
    meanwhile(rig.fake, rig.client, lambda: rig.do('rename', 0, 0, 'Other'), lambda: rig.fake.foot_preset(0, 1), Lib.RENAME_PRESET)
    assert rig.fake.presets[0, 0].name == 'First' and rig.view.rename.state == 'failed'


@pytest.mark.parametrize('ask', [lambda rig: rig.do('set_value', 5, 1, 0.25, 'single', 1), lambda rig: rig.do('set_tempo', 99.0)],
                         ids=['whole buffer', 'tempo'])
def test_an_edit_that_waits_for_another_job_does_not_land_in_the_next_preset(rig, ask):
    begun, go = threading.Event(), threading.Event()

    def job():                                          # (as the write of an IR or of a stored preset)
        with rig.client._writing():
            begun.set()
            go.wait(3)
    other = threading.Thread(target=job)
    other.start()
    assert begun.wait(3)
    ask(rig)
    time.sleep(0.1)
    rig.fake.foot_preset(0, 1)
    go.set()
    other.join(3)
    rig.until(lambda v: v.place.number == 1)
    rig.rest()
    assert rig.fake.buffer == rig.fake.presets[0, 1].blob and not rig.fake.edited and not rig.sent(Ed.WRITE_BUFFER, Ed.WRITE_SETTING)
    assert not rig.view.changed and not rig.view.undo.can_undo and rig.said == [OTHER_NOW]
    ask(rig)                                            # (and the next one is made as ever)
    rig.rest()
    assert rig.view.changed and rig.view.undo.can_undo and len(rig.said) == 1


def test_an_undo_of_a_whole_buffer_stays_when_the_foot_was_quicker(rig):
    rig.do('set_value', 5, 1, 0.25, 'single', 1)
    rig.rest()
    writes = len(rig.sent(Ed.WRITE_BUFFER))

    def job():                                          # (the notice is behind this job in the queue)
        rig.fake.foot_preset(0, 1)
        rig.session.undo()
    rig.session.ask(job)
    rig.until(lambda v: v.place.number == 1)
    rig.rest()
    assert len(rig.sent(Ed.WRITE_BUFFER)) == writes and rig.fake.buffer == rig.fake.presets[0, 1].blob and rig.said == [OTHER_NOW]


# -- closing
def test_a_save_asked_just_before_the_window_closes_is_made():
    rig = Rig(floor(), replace(PACE, end=0.05), settling(SETTLE))
    work = Work()
    area = SaveArea(work)
    area.session = rig.session
    rig.do('set_value', 1, 1, 0.75)
    rig.rest()
    area.state(rig.view)
    stir(rig.fake, rig.client)
    area.own['save']('workbench', None)
    work.close()
    rig.session.close()
    assert Preset.decode(rig.fake.presets[0, 0].blob).block(1).values[1] == 0.75


@pytest.mark.parametrize('waits', [True, False], ids=['in the queue', 'asked without a Floor'])
def test_closing_ends_though_the_floor_is_gone_before_the_save(rig, waits):
    work, gate = Work(), threading.Event()
    area = SaveArea(work)
    area.session = rig.session
    area.state(rig.view)
    if waits:
        rig.session.ask(lambda: gate.wait(3))
        area.own['save']('workbench', None)
    rig.fake.lose_link(away=5)
    gate.set()
    rig.until(lambda v: not v.connected)
    if not waits:
        area.own['save']('workbench', None)
    begun = time.monotonic()
    work.close()
    assert time.monotonic() - begun < 2 and not rig.sent(Ed.STORE_BUFFER)


def test_a_write_agreed_to_just_before_the_window_closes_is_made(desk):
    asked = desk.place('saveAs', **at(1, 3), name='Mine')
    gate = threading.Event()
    desk.session.ask(lambda: gate.wait(3))
    desk.pages.handle({'type': 'action', 'page': 'workbench', 'name': 'places', 'value': {'what': 'go', 'ticket': asked['ticket']}})
    threading.Timer(0.2, gate.set).start()
    desk.jobs.work.close()
    assert desk.fake.presets[1, 3].name == 'Mine'


# -- stored presets
def test_a_paste_onto_a_place_the_foot_loads_meanwhile_is_in_the_edit_buffer_too(desk):
    desk.place('paste', **{'from': [at(0, 0)], 'to': at(1, 3)})
    asked = desk.last()
    go = {'type': 'action', 'page': 'workbench', 'name': 'places', 'value': {'what': 'go', 'ticket': asked['ticket']}}
    desk.fake.requests.clear()
    meanwhile(desk.fake, desk.session.client, lambda: desk.pages.handle(go), lambda: desk.fake.foot_preset(1, 3), Lib.WRITE_PRESET)
    assert desk.last()['ok'] and desk.fake.presets[1, 3] == desk.before[0, 0] and desk.fake.buffer == desk.before[0, 0].blob
    assert list(desk.copies().values()) == [desk.before[1, 3].blob]


def test_changes_not_saved_of_the_preset_pasted_over_stay_and_it_is_said(desk):
    desk.place('paste', **{'from': [at(0, 0)], 'to': at(1, 3)})
    asked = desk.last()
    go = {'type': 'action', 'page': 'workbench', 'name': 'places', 'value': {'what': 'go', 'ticket': asked['ticket']}}

    def foot():
        desk.fake.foot_preset(1, 3)
        desk.fake.foot_value(1, 1, 0.875)
    meanwhile(desk.fake, desk.session.client, lambda: desk.pages.handle(go), foot)
    assert desk.fake.presets[1, 3] == desk.before[0, 0] and desk.said() == [STORED_NOW]
    assert Preset.decode(desk.fake.buffer).block(1).values[1] == 0.875


def test_a_place_that_is_stored_at_the_unit_while_the_paste_waits_is_left(desk):
    desk.place('paste', **{'from': [at(0, 0)], 'to': at(1, 3)})
    client, real, theirs = desk.session.client, desk.session.client.write_stored_preset, StoredPreset('Theirs', desk.before[0, 0].blob)

    def late(*args):                                    # (after every look made before the wait)
        desk.fake.presets[1, 3] = theirs
        real(*args)
    client.write_stored_preset = late
    assert desk.go()['ok'] is False and desk.fake.presets[1, 3] is theirs


def test_what_was_copied_is_pasted_wherever_it_is_by_now(desk):
    blob = desk.fake.presets[0, 1].blob
    for n, name in ((4, 'Four'), (5, 'Lead'), (6, 'Six'), (20, 'Solo')):
        desk.fake.presets[1, n] = StoredPreset(name, blob)

    def ask(what, **value):
        desk.ask('places', {'what': what, **value})
        return desk.last()
    copied = {'from': [at(1, 5)]}
    assert ask('copy', **copied) == {'type': 'places', 'what': 'copied', **copied}
    assert ask('insert', **copied, at=at(1, 4), after=False)['what'] == 'ask' and desk.go()['ok']
    assert [desk.fake.presets[1, n].name for n in (4, 5, 6, 7)] == ['Lead', 'Four', 'Lead', 'Six']
    ask('paste', **copied, to=at(1, 20))
    assert desk.go()['ok'] and desk.fake.presets[1, 20].name == 'Lead'
    desk.fake.presets[1, 5] = StoredPreset('Stored at the unit', desk.fake.presets[0, 0].blob)
    ask('move', **{'from': [at(1, 6)], 'at': at(1, 4), 'after': False})
    assert desk.go()['ok']
    ask('paste', **copied, to=at(1, 21))
    assert desk.go()['ok'] and desk.fake.presets[1, 21] == StoredPreset('Lead', blob)


def copy(desk, *places):
    """Asked for, and not waited for."""
    value = {'what': 'copy', 'from': list(places)}
    desk.pages.handle({'type': 'action', 'page': 'workbench', 'name': 'places', 'value': value})
    return value['from']


def slowly(desk, monkeypatch, seconds=0.02):
    """Each stored preset takes this long to read; what was read is noted."""
    client, read = desk.session.client, []
    real = client.read_stored_preset

    def slow(setlist, number, *more):
        time.sleep(seconds)
        read.append((setlist, number))
        return real(setlist, number, *more)
    monkeypatch.setattr(client, 'read_stored_preset', slow)
    return read


def test_an_edit_does_not_wait_for_a_long_copy(desk, monkeypatch):
    read = slowly(desk, monkeypatch)
    asked = copy(desk, *(at(0, n) for n in range(60)))
    desk.until(lambda: len(read) > 2)
    desk.pages.handle({'type': 'action', 'page': 'workbench', 'name': 'set', 'value': {'dsp': 0, 'id': 'block0', 'key': '@enabled', 'value': False, 'phase': 'single'}})
    desk.until(lambda: not Preset.decode(desk.fake.buffer).block(1).enabled)
    assert len(read) < 30
    desk.until(lambda: len(read) == 60)
    desk.until(lambda: desk.posts('places') and desk.last() == {'type': 'places', 'what': 'copied', 'from': asked})
    assert read == [(0, n) for n in range(60)]


def test_a_newer_copy_takes_an_older_ones_place(desk, monkeypatch):
    read = slowly(desk, monkeypatch)
    copy(desk, *(at(0, n) for n in range(40)))
    desk.until(lambda: len(read) > 2)
    asked = copy(desk, at(1, 3), at(0, 1))
    desk.until(lambda: desk.posts('places') and desk.last()['what'] == 'copied')
    time.sleep(0.2)
    assert [m['from'] for m in desk.posts('places') if m['what'] == 'copied'] == [asked] and len(read) < 20
    desk.ask('places', {'what': 'paste', 'from': asked, 'to': at(2, 0)})
    assert desk.go()['ok'] and [desk.fake.presets[2, n] for n in (0, 1)] == [desk.before[1, 3], desk.before[0, 1]]


@pytest.mark.parametrize('ask', [{'what': 'cancel'}, {'what': 'rename', **at(1, 3), 'name': 'Better'}], ids=['escape', 'something else asked'])
def test_a_copy_ends_with_the_next_thing_asked(desk, monkeypatch, ask):
    read = slowly(desk, monkeypatch)
    copy(desk, *(at(0, n) for n in range(40)))
    desk.until(lambda: len(read) > 2)
    desk.ask('places', ask)
    time.sleep(0.2)
    assert len(read) < 20 and not [m for m in desk.posts('places') if m['what'] in ('copied', 'no')]


def test_a_link_lost_during_a_copy_ends_it_with_a_word(desk, monkeypatch):
    read = slowly(desk, monkeypatch)
    copy(desk, *(at(0, n) for n in range(40)))
    desk.until(lambda: len(read) > 2)
    desk.fake.lose_link(away=60)
    desk.until(lambda: not desk.session.view.connected)
    desk.fake.come_back()
    desk.until(lambda: desk.session.view.connected)
    time.sleep(0.2)
    assert [m['what'] for m in desk.posts('places') if m['what'] != 'names'] == ['no'] and len(read) < 20


@pytest.mark.parametrize('there', [lambda desk: desk.session.client.write_stored_preset(0, 30, 'Moved', desk.before[0, 0].blob, lambda: None),
                                   lambda desk: desk.fake.presets.update({(0, 30): StoredPreset('Stored', desk.before[0, 0].blob)})],
                         ids=['written here', 'stored at the unit'])
def test_a_place_that_becomes_another_during_a_copy_is_not_pasted_for_it(desk, monkeypatch, there):
    read = slowly(desk, monkeypatch)
    copy(desk, *(at(0, n) for n in range(40)))
    desk.until(lambda: len(read) > 2)
    there(desk)
    desk.until(lambda: desk.posts('places') and desk.posts('places')[-1]['what'] in ('no', 'copied'))
    assert desk.last() == {'type': 'places', 'what': 'no', 'text': area_places.COPY_CHANGED, 'again': True} and not desk.places._copied


def test_a_paste_of_what_the_host_did_not_copy_asks_for_a_new_copy(desk):
    for what, where in (('paste', {'to': at(1, 3)}), ('insert', {'at': at(1, 3), 'after': False})):
        desk.ask('places', {'what': what, 'from': [at(0, 0)], **where})
        assert desk.last() == {'type': 'places', 'what': 'no', 'text': area_places.COPY_AGAIN, 'again': True}
    desk.ask('places', {'what': 'copy', 'from': [at(0, 0)]})
    desk.fake.lose_link(away=60)
    desk.until(lambda: not desk.session.view.connected)
    desk.fake.come_back()
    desk.until(lambda: desk.session.view.connected)
    desk.ask('places', {'what': 'paste', 'from': [at(0, 0)], 'to': at(1, 3)})
    assert desk.last()['text'] == area_places.COPY_AGAIN


def test_a_place_changed_while_an_import_waits_for_another_job_is_left(rig):
    fake, jobs = rig.fake, FloorJobs(rig.client._transport)
    store = PresetStore(lambda: rig.client, jobs, None)
    store.same = lambda one, other: one == other
    was, theirs, failed = Held('Elsewhere', fake.presets[1, 3].blob), StoredPreset('Theirs', fake.presets[0, 0].blob), []
    real = jobs.irs

    def busy(wait):                                     # (another job has the Floor first)
        fake.presets[1, 3] = theirs
        return real(wait)
    jobs.irs = busy

    def write():
        try:
            store.write((1, 3), Held('New', fake.presets[0, 0].blob), was)
        except NotStored as error:
            failed.append(str(error))
    write()
    assert failed == ['it was changed in the meantime'] and fake.presets[1, 3] is theirs
    jobs.irs = real
    store.write((1, 3), Held('New', fake.presets[0, 0].blob), Held('Theirs', theirs.blob))
    assert fake.presets[1, 3].name == 'New'
    fake.requests.clear()
    store.write((1, 3), Held('New', fake.presets[0, 0].blob), was)
    assert not rig.sent(Lib.WRITE_PRESET)               # (it is there already)


# -- the lists of presets
def test_the_lists_for_the_looks_wait_as_every_other(rig):
    read = preset_lists(rig.client._transport)
    rig.client.load_preset(0, 1)
    begun = time.monotonic()
    assert sorted(read([0, 1])) == [0, 1] and time.monotonic() - begun > 0.9 * SETTLE


# -- the setlists' names
def test_a_setlist_renamed_by_a_job_beside_the_session_is_noted_on_the_worker(rig):
    know, threads = rig.session._know, set()

    def noted(**changes):
        if 'setlists' in changes:
            threads.add(threading.current_thread())
        know(**changes)
    rig.session._know = noted
    rig.session.rename_setlist(1, 'Mine')
    rig.until(lambda v: v.setlists[1] == 'Mine')
    assert threads == {rig.session._worker}


# -- favourites
def test_a_block_of_another_preset_is_not_saved_as_the_favourite(favs):
    before = list(favs.fake.favourites)
    block = favs.shown()['block']
    meanwhile(favs.fake, favs.session.client, fav(favs, what='save', new='Mine', number=1, over='B', replace=True, block=block),
              lambda: favs.fake.foot_preset(0, 1), Ed.SAVE_FAVOURITE)
    assert favs.fake.favourites == before and not favs.sent(Ed.SAVE_FAVOURITE) and favs.said() == [OTHER_BLOCK]


def test_a_favourite_is_not_used_on_a_block_of_another_preset(favs):
    meanwhile(favs.fake, favs.session.client, fav(favs, what='use', number=0, name='A'), lambda: favs.fake.foot_preset(0, 1), Ed.USE_FAVOURITE)
    assert not favs.sent(Ed.USE_FAVOURITE) and favs.said() == [OTHER_NOW]
    assert not favs.session.view.changed and not favs.session.view.undo.can_undo


def test_a_favourite_is_not_put_into_another_preset(favs):
    meanwhile(favs.fake, favs.session.client, fav(favs, what='add', number=0, name='A', at={'dsp': 0, 'lane': 0, 'place': 6}),
              lambda: favs.fake.foot_preset(0, 1), Ed.ADD_BLOCK)
    assert favs.fake.buffer == favs.fake.presets[0, 1].blob and favs.said() == [OTHER_NOW]


@pytest.mark.parametrize('name, value, command', [
    ('delete_favourite', {'what': 'delete', 'number': 1, 'name': 'B'}, Lib.FAVOURITE_DELETE),
    ('delete_favourite', {'what': 'delete', 'several': [[1, 'B']]}, Lib.FAVOURITE_DELETE),
    ('rename_favourite', {'what': 'rename', 'number': 1, 'name': 'B', 'new': 'Z'}, Lib.FAVOURITE_RENAME),
    ('save_favourite', {'what': 'save', 'number': 1, 'over': 'B', 'replace': True, 'new': 'Z'}, Ed.SAVE_FAVOURITE),
    ('use_favourite', {'what': 'use', 'number': 1, 'name': 'B'}, Ed.USE_FAVOURITE),
    ('write_favourite', {'what': 'move', 'number': 1, 'name': 'B', 'by': 1}, Lib.FAVOURITE_WRITE)],
    ids=['delete', 'several', 'rename', 'save over', 'use', 'move'])
def test_a_list_changed_at_the_unit_while_a_write_waits_ends_it(favs, name, value, command):
    client = favs.session.client
    real = getattr(client, name)

    def late(*args, **more):                            # (after every look made before the wait)
        favs.fake.favourite_commands.foot_delete(0)
        real(*args, **more)
    setattr(client, name, late)
    favs.ask('fav', value)
    assert favs.names() == ['B', 'C'] and not favs.sent(command) and favs.said() == [CHANGED]


def test_a_favourite_that_is_replaced_is_kept_or_nothing_is_written(favs, tmp_path):
    favs.fav('save', new='Mine', number=1, over='B', replace=True)
    favs.fav('copy', number=0, name='A')
    favs.fav('paste', number=2, over='C', replace=True)
    assert favs.names() == ['A', 'Mine', 'A'] and [copy[:2] for copy in favs.kept.copies] == [(1, 'B'), (2, 'C')]
    path = Kept(tmp_path / 'replaced').keep_favourite(*favs.kept.copies[0])
    favs.choose('importFavourites', path)
    assert favs.names() == ['A', 'Mine', 'A', 'B'] and favs.fake.favourites[3][1][K.BODY][11] == kept_block('Two')[K.BODY][11]

    def full(*_):
        raise OSError('full')
    favs.kept.keep_favourite = full
    favs.fav('save', new='Other', number=0, over='A', replace=True)
    assert favs.names() == ['A', 'Mine', 'A', 'B'] and favs.said()[-1] == NO_COPY


def test_a_restore_does_not_delete_a_favourite_that_moved_up_meanwhile(favs):
    client = favs.session.client
    restorer = Restorer(lambda: client, FloorJobs(None), None, None, None, None)
    held, real = client.read_favourite(1), client.delete_favourite

    def late(*args):
        favs.fake.favourite_commands.foot_delete(0)
        real(*args)
    client.delete_favourite = late
    with pytest.raises(NotStored):
        restorer._favourite(1, None, ('B', held))
    assert favs.names() == ['B', 'C']


# -- IR slots
@pytest.fixture
def irs():
    fake = FakeFloor()
    client = FloorClient(fake.transport(settling(SETTLE)))
    client.connect()
    yield SimpleNamespace(fake=fake, client=client, library=IrLibrary(client))
    client.close()


def test_a_slot_that_is_filled_or_changed_while_a_job_waits_is_left(irs):
    fake, theirs = irs.fake, ('Theirs', irfile.digest(b'\1' * irfile.BYTES))
    word = fake.irs[0][1]
    for slot, name, ask in ((4, 'write_ir', lambda: irs.library.write(4, 'Mine', bytes(irfile.BYTES))), (0, 'clear_ir', lambda: irs.library.clear(0, word))):
        real = getattr(irs.client, name)

        def late(*args):
            fake.irs[slot], fake.ir_samples[slot] = theirs, b'\1' * irfile.BYTES
            real(*args)
        setattr(irs.client, name, late)
        with pytest.raises(IrError):
            ask()
        assert fake.irs[slot] == theirs and not fake.in_job


def test_the_look_before_a_write_is_made_again_after_a_load_in_it(irs):
    looks = []

    def look():
        looks.append(irs.client.current().preset)
        if len(looks) == 1:
            irs.fake.foot_preset(0, 1)
            time.sleep(0.1)
        irs.client.still_on(0, 0)
    with pytest.raises(OtherPreset):
        irs.client.store_edit_buffer(0, 0, 'x', look)
    assert Ed.STORE_BUFFER not in [c for _, c, _ in irs.fake.requests]
