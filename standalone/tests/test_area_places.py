"""Save As, and stored presets pasted and renamed: asked first, a copy kept, only the places named, read back."""
import re

import pytest
from fakefloor.floor import StoredPreset
from fakefloor.presets import PresetBlobs
from hxhost import area_places as A
from hxhost import edits
from hxhost.area_places import PlacesArea
from hxhost.area_save import SaveArea
from hxhost.floorjobs import FloorJobs
from hxhost.kept import Kept
from hxhost.pages import Pages
from hxhost.preset import Preset
from hxhost.protocol import Ed, Lib, Service
from test_area_edit import Desk


class Places(Desk):
    def __init__(self, folder):
        super().__init__()
        self.jobs = FloorJobs(self.session._client._transport)
        self.folder, self.places = folder, PlacesArea(Kept(folder), self.jobs)
        self.pages = Pages(self.area.shown, self.lines.append, [self.area, self.places])
        self.pages.attach(self.session)
        self.session._on_change, self.session._on_say = self.pages.changed, self.pages.say
        self.pages.handle({'type': 'ready', 'page': 'workbench'})
        self.fake.requests.clear()
        self.before = dict(self.fake.presets)

    def place(self, what, **value):
        if what in ('paste', 'insert'):                 # (as the page does)
            before = len(self.posts('places'))
            self.ask('places', {'what': 'copy', 'from': value.get('from')})
            if self.places._copying:
                self.until(lambda: self.posts('places')[before:])
        self.ask('places', {'what': what, **value})
        return self.last()

    def last(self):
        return [m for m in self.posts('places') if m['what'] != 'names'][-1]

    def go(self, asked=None):
        return self.place('go', ticket=(asked or self.last())['ticket'])

    def copies(self):
        return {f.name[16:]: f.read_bytes() for f in self.folder.glob('*')} if self.folder.exists() else {}

    def untouched(self):
        wrote = {Ed.STORE_BUFFER, Lib.WRITE_PRESET, Lib.RENAME_PRESET}
        return self.fake.presets == self.before and not self.copies() and not wrote & {c for _, c, _ in self.fake.requests}


@pytest.fixture
def desk(tmp_path):
    desk = Places(tmp_path / 'kept')
    yield desk
    desk.session.close()


def at(setlist, number):
    return {'setlist': setlist, 'number': number}


def change(desk):
    desk.ask('set', {'dsp': 0, 'id': 'block0', 'key': '@enabled', 'value': False, 'phase': 'single'})


def test_a_used_place_that_reads_as_empty_is_not_written(desk):
    change(desk)
    desk.fake.serve(Service.LIBRARIAN, Lib.READ_PRESET, lambda p: None)
    assert desk.place('saveAs', **at(1, 3), name='Mine')['what'] == 'ask'
    assert desk.go()['ok'] is False and desk.untouched()


def test_save_as_over_a_used_place(desk):
    change(desk)
    asked = desk.place('saveAs', **at(1, 3), name='Mine')
    assert asked['what'] == 'ask' and '003 in TWO' in asked['lines'][0] and 'Elsewhere' in asked['lines'][0]
    assert A.KEPT in asked['lines'] and A.FOR_GOOD not in asked['lines'] and desk.untouched()
    assert desk.go()['ok'] is True
    stored, view = desk.fake.presets[1, 3], desk.session.view
    assert stored.name == 'Mine' and Preset.decode(stored.blob).block(1).enabled is False
    assert desk.copies() == {'1_003 Elsewhere.bin': desk.before[1, 3].blob}
    assert {k: v for k, v in desk.fake.presets.items() if k != (1, 3)} == {k: v for k, v in desk.before.items() if k != (1, 3)}
    # the editor is on the new place, saved, with its undo
    assert (view.place.setlist, view.place.number, view.place.name) == (1, 3, 'Mine') and not view.changed
    assert view.undo.loads == 1 and view.undo.can_undo and view.undo.saved_key == '1:3' and view.names[3] == 'Mine'
    desk.ask('undo')
    assert desk.preset.block(1).enabled is True


def test_save_as_to_an_empty_place_says_that_it_stays_used(desk):
    asked = desk.place('saveAs', **at(0, 5), name='New')
    assert A.FOR_GOOD in asked['lines'] and 'empty' in asked['lines'][0] and A.KEPT not in asked['lines']
    assert desk.go()['ok'] and desk.fake.presets[0, 5].name == 'New' and desk.copies() == {}
    assert desk.session.view.place.number == 5 and desk.session.view.names[5] == 'New'


@pytest.mark.parametrize('name', ['', 'x' * 17, 'ends ', ' starts', 'caf\u00e9', None, 5])
def test_a_name_the_floor_does_not_keep(desk, name):
    assert desk.place('saveAs', **at(0, 5), name=name) == {'type': 'places', 'what': 'no', 'text': A.BAD_NAME}
    assert desk.place('rename', **at(0, 1), name=name)['what'] == 'no' and desk.untouched()


def test_nothing_is_written_without_its_own_question(desk):
    asked = desk.place('saveAs', **at(1, 3), name='Mine')
    for ticket in (None, '', 'x', True):
        desk.place('go', ticket=ticket)
        assert desk.last()['ok'] is False
    assert desk.go(asked)['ok'] is False                # (a wrong ticket ends the question)
    first = desk.place('saveAs', **at(1, 3), name='Mine')
    desk.place('rename', **at(0, 1), name='Other')
    assert desk.go(first)['ok'] is False
    asked = desk.place('rename', **at(0, 1), name='Other')
    desk.place('cancel')
    assert desk.go(asked)['ok'] is False and desk.untouched()


def test_a_question_is_good_for_one_write(desk):
    asked = desk.place('rename', **at(0, 1), name='Other')
    assert desk.go(asked)['ok'] is True
    desk.fake.requests.clear()
    assert desk.go(asked)['ok'] is False and Lib.WRITE_PRESET not in {c for _, c, _ in desk.fake.requests}


def test_save_as_after_another_preset_was_loaded(desk):
    asked = desk.place('saveAs', **at(1, 3), name='Mine')
    desk.ask('preset', 1)
    desk.until(lambda: desk.session.view.place.number == 1)
    assert desk.go(asked)['ok'] is False and desk.fake.presets == desk.before


def test_save_as_asked_for_another_preset_than_the_one_loaded_now(desk):
    desk.ask('preset', 1)
    desk.until(lambda: desk.session.view.place.number == 1)
    assert desk.place('saveAs', **at(1, 3), name='Mine', seen=at(0, 0)) == {'type': 'places', 'what': 'no', 'text': A.OTHER_LOADED}
    assert desk.place('saveAs', **at(1, 3), name='Mine', seen=at(0, 1))['what'] == 'ask' and desk.untouched()


@pytest.mark.parametrize('name', ['Mine', 'First'])
def test_save_as_onto_the_loaded_place_ends_the_wait_of_a_typed_name(desk, name):
    save = SaveArea()
    desk.pages = Pages(desk.area.shown, desk.lines.append, [save, desk.places])
    desk.places._named = save.forget
    desk.pages.attach(desk.session)
    desk.session._on_change = desk.pages.changed
    desk.pages.handle({'type': 'ready', 'page': 'workbench'})
    waits = lambda: (desk.posts('state') or [{'state': {}}])[-1]['state'].get('pendingName')    # noqa: E731
    desk.ask('presetName', {'what': 'preset', **at(0, 0), 'name': 'Typed'})
    desk.until(lambda: waits() == 'Typed')
    assert desk.go(desk.place('saveAs', **at(0, 0), name=name))['ok']
    desk.until(lambda: waits() is None)
    desk.ask('save')
    desk.until(lambda: desk.session.view.undo.saves == 2)
    assert desk.fake.presets[0, 0].name == name


def test_a_paste_of_the_loaded_preset_says_that_a_typed_name_is_not_in_it(desk):
    desk.session.hooks.unsaved.append(lambda: True)
    asked = desk.place('paste', **{'from': [at(0, 0)], 'to': at(1, 3)})
    assert any('without the changes that are not saved' in line for line in asked['lines'])


def test_a_place_that_changed_since_the_question(desk):
    asked = desk.place('saveAs', **at(1, 3), name='Mine')
    desk.fake.presets[1, 3] = other = StoredPreset('Newer', desk.before[0, 0].blob)
    assert 'has changed since' in desk.go(asked)['text'] and desk.fake.presets[1, 3] == other and not desk.copies()


def test_no_copy_no_write(desk):
    desk.folder.write_text('a file where the folder should be')
    desk.place('saveAs', **at(1, 3), name='Mine')
    assert 'could not be copied' in desk.go()['text'] and desk.fake.presets == desk.before
    desk.places._kept = None
    desk.place('paste', **{'from': [at(0, 0)], 'to': at(1, 3)})
    assert 'could not be copied' in desk.go()['text'] and desk.fake.presets == desk.before


def test_presets_pasted_in_a_row(desk):
    asked = desk.place('paste', **{'from': [at(0, 1), at(0, 0)], 'to': at(1, 3)})
    assert asked['title'] == 'Paste 2 presets?' and re.search('Second.*003.*TWO.*Elsewhere', asked['lines'][0])
    assert re.search('First.*004.*empty', asked['lines'][1]) and asked['lines'][2:] == [A.FOR_GOOD, A.KEPT] and desk.untouched()
    was = desk.session.view
    assert desk.go() == {'type': 'places', 'what': 'done', 'ok': True, 'text': ''}
    assert desk.fake.presets == {**desk.before, (1, 3): desk.before[0, 1], (1, 4): desk.before[0, 0]}
    assert desk.copies() == {'1_003 Elsewhere.bin': desk.before[1, 3].blob}
    view = desk.session.view
    assert (view.place, view.undo, view.changed) == (was.place, was.undo, was.changed) and view.preset is was.preset
    names = [m for m in desk.posts('places') if m['what'] == 'names'][-1]
    assert names['setlist'] == 1 and names['names'][3:5] == ['Second', 'First'] and not desk.fake.in_job


def test_a_paste_over_its_own_sources_takes_them_as_they_were(desk):
    desk.fake.presets[0, 2] = StoredPreset('Third', desk.before[1, 3].blob)
    before = dict(desk.fake.presets)
    desk.place('paste', **{'from': [at(0, 1), at(0, 2)], 'to': at(0, 2)})
    assert desk.go()['ok']
    assert desk.fake.presets == {**before, (0, 2): before[0, 1], (0, 3): before[0, 2]}
    assert desk.session.view.names[1:4] == ('Second', 'Second', 'Third')


def test_empty_places_in_a_copied_row_are_left_out(desk):
    asked = desk.place('paste', **{'from': [at(0, 1), at(0, 9), at(1, 3)], 'to': at(2, 0)})
    assert any(line.startswith('1 of the copied places is empty') for line in asked['lines'])
    assert desk.go()['ok'] and set(desk.fake.presets) == set(desk.before) | {(2, 0), (2, 2)}
    assert desk.place('paste', **{'from': [at(0, 9)], 'to': at(2, 0)})['what'] == 'no'


def test_what_cannot_be_pasted_or_renamed(desk):
    assert 'loaded' in desk.place('paste', **{'from': [at(1, 3)], 'to': at(0, 0)})['text']
    assert 'do not fit' in desk.place('paste', **{'from': [at(0, 0), at(0, 1)], 'to': at(0, 127)})['text']
    assert 'F2' in desk.place('rename', **at(0, 0), name='X')['text']
    assert 'empty' in desk.place('rename', **at(0, 9), name='X')['text']
    said = lambda: [m for m in desk.posts('places') if m['what'] != 'copied']
    before = said()
    for value in ({'from': [], 'to': at(0, 1)}, {'from': [at(0, 1), None], 'to': at(0, 1)}, {'from': 5, 'to': at(0, 1)},
                  {'from': [at(0, 1)], 'to': at(8, 1)}, {'from': [at(0, True)], 'to': at(0, 1)}, {}):
        desk.place('paste', **value)
    assert said() == before and desk.untouched()


def test_the_loaded_preset_is_pasted_as_stored_and_that_is_said(desk):
    change(desk)
    asked = desk.place('paste', **{'from': [at(0, 0)], 'to': at(0, 5)})
    assert any('not saved' in line for line in asked['lines'])
    assert desk.go()['ok'] and desk.fake.presets[0, 5] == desk.before[0, 0] and desk.session.view.changed


def test_a_foot_on_the_target_after_the_question(desk):
    desk.place('paste', **{'from': [at(0, 0)], 'to': at(0, 1)})
    desk.fake.foot_preset(0, 1)
    assert 'loaded' in desk.go()['text'] and desk.fake.presets == desk.before


def test_a_preset_renamed(desk):
    asked = desk.place('rename', **at(1, 3), name='Better')
    assert 'Elsewhere' in asked['title'] and 'Better' in asked['title']
    assert desk.go()['ok'] and desk.fake.presets == {**desk.before, (1, 3): StoredPreset('Better', desk.before[1, 3].blob)}
    assert Lib.RENAME_PRESET not in {c for _, c, _ in desk.fake.requests}


def test_a_refused_write_is_told_and_the_rest_not_tried(desk):
    desk.place('paste', **{'from': [at(0, 0), at(0, 1)], 'to': at(2, 0)})
    desk.fake.refuse(Lib.WRITE_PRESET)
    done = desk.go()
    assert not done['ok'] and 'did not confirm 000 in THREE' in done['text'] and '0 of 2' in done['text']
    assert desk.fake.presets == desk.before and not desk.fake.in_job


def test_a_write_that_is_not_what_was_sent(desk):
    real = desk.fake._write_stored

    def wrong(p):
        real({**p, 0x6E: desk.before[0, 1].blob})
    desk.fake.serve(2, Lib.WRITE_PRESET, wrong)
    desk.place('paste', **{'from': [at(0, 0)], 'to': at(1, 3)})
    assert 'not what was sent' in desk.go()['text'] and '1_003 Elsewhere.bin' in desk.copies()


def test_two_copies_in_one_second(tmp_path):
    kept = Kept(tmp_path, lambda: (2020, 1, 2, 3, 4, 5, 0, 1, 0))
    paths = [kept.keep(0, 1, 'A/B: "c"?', bytes([n])) for n in range(3)]
    assert [p.name for p in paths] == [f'20200102-030405 0_001 A_B_ _c__{m}.bin' for m in ('', ' (2)', ' (3)')]
    assert [p.read_bytes() for p in paths] == [b'\0', b'\1', b'\2']


def test_a_setlist_renamed_after_its_question(desk):
    asked = desk.place('renameSetlist', setlist=1, name='TWOZ')
    assert 'TWO' in asked['title'] and desk.fake.setlists[1] == 'TWO'
    assert desk.go()['ok'] and desk.fake.setlists[1] == 'TWOZ' and desk.session.view.setlists[1] == 'TWOZ'
    assert desk.fake.presets == desk.before


def test_a_setlist_renamed_meanwhile_is_left(desk):
    desk.place('renameSetlist', setlist=1, name='TWOZ')
    desk.fake.setlists[1] = 'UNIT'
    assert not desk.go()['ok'] and desk.fake.setlists[1] == 'UNIT'


# -- Paste Before / Paste After: the presets behind move along

def row(desk, *names, length=128):
    """The third setlist: these from 000 on (None: an empty place), then blank "New Preset" places up to length."""
    blob = desk.before[1, 3].blob
    blank = PresetBlobs().blank(blob)
    for number, name in enumerate(names):
        if name is not None:
            desk.fake.presets[2, number] = StoredPreset(name, blob)
    for number in range(len(names), length):
        desk.fake.presets[2, number] = StoredPreset('New Preset', blank)
    desk.before = dict(desk.fake.presets)


def names(desk, count=5):
    return [desk.fake.presets[2, n].name if (2, n) in desk.fake.presets else None for n in range(count)]


def insert(desk, number, after=False, sources=((0, 1),)):
    return desk.place('insert', **{'from': [at(*source) for source in sources], 'at': at(2, number), 'after': after})


@pytest.mark.parametrize('after, number', [(False, 1), (True, 0)])
def test_a_paste_before_or_after_moves_the_presets_behind_along(desk, after, number):
    row(desk, 'X', 'Y')
    asked = insert(desk, number, after)
    said = ' '.join(asked['lines'])
    assert asked['what'] == 'ask' and 'Y' in said and '001' in said and '002' in said and '127' in said and desk.untouched()
    assert desk.go()['ok']
    assert names(desk, 4) == ['X', 'Second', 'Y', 'New Preset'] and len(desk.fake.presets) == len(desk.before)
    assert desk.fake.presets[2, 1].blob == desk.before[0, 1].blob and desk.fake.presets[2, 2] == desk.before[2, 1]
    written = [p for _, c, p in desk.fake.requests if c == Lib.WRITE_PRESET]
    assert len(written) == 2                                # (the blank places that stay as they are: not written)
    assert desk.copies() == {'2_001 Y.bin': desk.before[2, 1].blob, '2_002 New Preset.bin': desk.before[2, 2].blob}


def test_an_empty_place_takes_up_the_move(desk):
    row(desk, 'X', 'Y', None, 'Z', length=5)
    asked = insert(desk, 0)
    assert any('002' in line and 'nothing is pushed off' in line for line in asked['lines'])
    assert desk.go()['ok'] and names(desk) == ['Second', 'X', 'Y', 'Z', 'New Preset']


def test_two_presets_pasted_before_move_the_rest_by_two(desk):
    row(desk, 'X', 'Y')
    insert(desk, 1, sources=((0, 1), (0, 0)))
    assert desk.go()['ok'] and names(desk) == ['X', 'Second', 'First', 'Y', 'New Preset']


def test_a_preset_at_the_end_is_never_pushed_off(desk):
    row(desk, *['X'] * 127, 'Last')
    said = insert(desk, 100)
    assert said['what'] == 'no' and 'Last' in said['text'] and '127' in said['text'] and desk.untouched()
    assert 'do not fit' in insert(desk, 127, after=True)['text'] and desk.untouched()


def test_the_loaded_preset_is_not_moved(desk):
    said = desk.place('insert', **{'from': [at(0, 1)], 'at': at(0, 0), 'after': False})
    assert said['what'] == 'no' and 'loaded' in said['text'] and desk.untouched()


def test_a_paste_that_stops_half_way_loses_nothing_and_says_where_it_is(desk):
    row(desk, 'X', 'Y', 'Z')
    insert(desk, 0)
    client, real, count = desk.session.client, desk.session.client.write_stored_preset, []

    def write(*args):
        count.append(args)
        if len(count) == 3:
            desk.fake.refuse(Lib.WRITE_PRESET)
        real(*args)
    client.write_stored_preset = write
    done = desk.go()
    assert not done['ok'] and '001' in done['text'] and '2 of 4' in done['text'] and 'twice' in done['text']
    assert names(desk) == ['X', 'Y', 'Y', 'Z', 'New Preset']         # (every one is still there)


def test_neighbours_that_only_sound_alike_both_stay(desk):
    row(desk, 'Twin', 'Twin')
    other = Preset.decode(desk.fake.presets[2, 1].blob)
    other = edits.set_tempo(other, 99.0).do(other).encode()
    desk.fake.presets[2, 1] = StoredPreset('Twin', other)
    desk.before = dict(desk.fake.presets)
    insert(desk, 0)
    assert desk.go()['ok'] and names(desk, 3) == ['Second', 'Twin', 'Twin']
    assert [desk.fake.presets[2, n].blob for n in (1, 2)] == [desk.before[2, 0].blob, other]


# -- Move: presets dragged to another spot of their setlist

def move(desk, numbers, number, after=False):
    return desk.place('move', **{'from': [at(2, n) for n in numbers], 'at': at(2, number), 'after': after})


@pytest.mark.parametrize('numbers, number, after, wanted', [
    ([0], 3, False, 'BCADE'), ([0], 4, True, 'BCDEA'), ([3], 0, False, 'DABCE'), ([4], 1, True, 'ABECD'),
    ([0, 3], 2, False, 'BADCE'), ([4, 0], 2, True, 'BCAED'), ([1, 2], 4, True, 'ADEBC'), ([1, 2], 2, False, None), ([1], 1, True, None)])
def test_a_move_changes_the_order_and_nothing_else(desk, numbers, number, after, wanted):
    row(desk, *'ABCDE')
    for n in range(5):                                      # (each its own content)
        blob = edits.set_tempo(p := Preset.decode(desk.fake.presets[2, n].blob), 60.0 + n).do(p).encode()
        desk.fake.presets[2, n] = StoredPreset('ABCDE'[n], blob)
    desk.before = dict(desk.fake.presets)
    asked = move(desk, numbers, number, after)
    if wanted is None:
        assert asked['what'] == 'no' and desk.untouched()
        return
    assert asked['what'] == 'ask' and asked['button'] == 'Move' and desk.untouched()
    assert desk.go()['ok'] and ''.join(names(desk)) == wanted
    by_name = {desk.before[2, n].name: desk.before[2, n] for n in range(5)}
    assert [desk.fake.presets[2, n] for n in range(5)] == [by_name[name] for name in wanted]
    assert {k: v for k, v in desk.fake.presets.items() if k[0] != 2 or k[1] > 4} == {k: v for k, v in desk.before.items() if k[0] != 2 or k[1] > 4}


@pytest.mark.parametrize('stop', [1, 2, 3, 4])
def test_a_move_that_stops_is_put_back(desk, stop):
    row(desk, *'ABCDE')
    move(desk, [0], 3, True)
    client, real, count = desk.session.client, desk.session.client.write_stored_preset, []

    def write(*args):
        count.append(args)
        if len(count) == stop:
            args[-1]()                                  # (the last look: from there on it may have been written)
            raise A.Stopped('No.')
        real(*args)
    client.write_stored_preset = write
    done = desk.go()
    assert not done['ok'] and 'put back' in done['text'] and desk.fake.presets == desk.before


def test_a_move_that_cannot_be_put_back_says_what_is_missing_and_where_its_copy_is(desk):
    row(desk, *'ABCDE')
    move(desk, [0], 3, True)
    client, real, count = desk.session.client, desk.session.client.write_stored_preset, []

    def write(*args):
        count.append(args)
        if len(count) > 2:
            raise A.Stopped('No.')
        real(*args)
    client.write_stored_preset = write
    done = desk.go()
    assert not done['ok'] and '\u201cA\u201d' in done['text'] and str(desk.folder) in done['text']
    assert desk.before[2, 0].blob in desk.copies().values()


def test_a_move_leaves_the_loaded_preset_and_empty_places_alone(desk):
    said = desk.place('move', **{'from': [at(0, 1)], 'at': at(0, 0), 'after': False})
    assert said['what'] == 'no' and 'loaded' in said['text'] and desk.untouched()
    row(desk, 'A', None, 'C', length=5)
    said = move(desk, [0], 2, True)
    assert said['what'] == 'no' and '001' in said['text'] and 'empty' in said['text'] and desk.untouched()
    asked = len(desk.posts('places'))
    for value in ({'from': [], 'at': at(2, 0)}, {'from': [at(1, 0)], 'at': at(2, 0)}, {'from': [at(2, 0), at(2, 0)], 'at': at(2, 3)}, {'from': 3, 'at': None}):
        desk.ask('places', {'what': 'move', 'after': False, **value})
    assert len(desk.posts('places')) == asked and desk.untouched()


def test_a_move_that_meets_a_place_changed_meanwhile_puts_the_others_back(desk):
    """B is on its new place when the place of C turns out to be another preset's by now: that one stays, B goes back."""
    row(desk, *'ABCDE')
    move(desk, [0], 3, True)
    desk.fake.presets[2, 1] = other = StoredPreset('Newer', desk.before[0, 0].blob)
    done = desk.go()
    assert not done['ok'] and desk.fake.presets == {**desk.before, (2, 1): other}


def test_a_move_stopped_by_a_wrong_write_is_put_back(desk):
    row(desk, *'ABCDE')
    move(desk, [0], 3, True)
    real, count = desk.fake._write_stored, []

    def wrong(p):
        count.append(p)
        real({**p, 0x6E: desk.before[0, 0].blob} if len(count) == 2 else p)
    desk.fake.serve(2, Lib.WRITE_PRESET, wrong)
    done = desk.go()
    assert not done['ok'] and desk.fake.presets == desk.before


def test_no_write_comes_into_a_store_session_nor_a_store_request_into_a_write(desk):
    real, busy = desk.fake._write_stored, []

    def write(p):
        busy.append(desk.jobs.tools('floor_store_request', '80'))
        real(p)
    desk.fake.serve(2, Lib.WRITE_PRESET, write)
    desk.place('paste', **{'from': [at(0, 1)], 'to': at(1, 3)})
    with desk.jobs.turn():                                  # (a capture is being sent)
        assert 'busy' in desk.go()['text'] and desk.untouched()
    desk.place('paste', **{'from': [at(0, 1)], 'to': at(1, 3)})
    assert desk.go()['ok'] and busy == [{'refused': 'busy', 'why': 'unbound'}]


def test_the_end_of_a_write_is_told_while_the_workbench_is_loaded_again(desk):
    desk.pages.handle({'type': 'error', 'page': 'workbench', 'text': 'crashed'})
    before = len(desk.lines)
    desk.places._answer('done', ok=False, text='Look at 003.')
    assert desk.lines[before:] == [{'type': 'post', 'page': 'workbench', 'message': {'type': 'places', 'what': 'done', 'ok': False, 'text': 'Look at 003.'}}]
