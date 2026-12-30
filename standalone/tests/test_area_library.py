"""The library, the store and the IR slots, asked from the pages and answered by a FakeFloor with a store."""
import json
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import editor_doubles as e  # noqa: I001  (first: it keeps the editor's modules away from the user's folder)
import floor_amps
import floor_capture_store
import floor_lite_store
import floor_raw_converter
import floor_store_live
import focus_view
import nam_library
import preset_samples as samples
import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from fakefloor import FAST, FakeFloor, PresetBlobs
from fakefloor.floor import Refusal, StoredPreset
from test_words import left, say
from hxhost import area_library, irfile, iruse, pagestate
from hxhost.area_files import FilesArea
from hxhost.area_library import LibraryArea
from hxhost.captureput import CapturePut
from hxhost.choices import Choices
from hxhost.client import FloorClient
from hxhost.floorjobs import FloorJobs
from hxhost.pages import Pages
from hxhost.players import numbers_played
from hxhost.preset import Preset
from hxhost.protocol import K, Lib, Service
from hxhost.session import Pace, Session
from hxhost.shelf import open_library
from hxhost.toollink import IDENTIFY
from nam_library import Library
from test_floor_amps import convert, give, lite_file
from test_floor_store_queue import add, converter
from test_irfile import wav
from test_lite_store_library import payload
from test_pages import StandIn

FULL, IR = 383, 41
NAMES = {FULL: 'HD2_AmpNAMA2Full', IR: 'HD2_ImpulseResponse2048', 380: 'HD2_AmpNAMLite'}


class Models:
    """As HX Edit's own catalog: another model under the Full's number."""

    def get(self, number):
        if number == FULL:
            return SimpleNamespace(id=number, base='Another', value_ids=('pan', 'gain'))
        name = NAMES.get(number, f'M{number}')
        return SimpleNamespace(id=number, base=name, value_ids=('Index', 'Level') if number in NAMES else ('p0', 'p1'))


class Shown(StandIn):
    """StandIn, with the numbers of the blocks that have one."""

    def state(self, view):
        state = super().state(view)
        for block, there in zip(state['blocks'], view.preset.blocks() if view.preset else ()):
            block['model'] = NAMES.get(there.model, block['model'])
            if there.model in NAMES:
                block['slot'] = there.values[0]
        return state


def preset(*blocks, held=None):
    """blocks: (model, number). held: what the second snapshot has for the first one's number."""
    parts = samples.sections()
    parts[0][22] = samples.chain({1 + n: samples.block(model, number, 0.5) for n, (model, number) in enumerate(blocks)})[22]
    parts[3][8] = [None] * 13
    parts[4] = [None] * 20
    for snapshot in parts[10][10]:
        snapshot[2] = [[False, 64, None]] * 64
    if held is not None:
        parts[4][19] = [samples.control(0, 19, 1, 0)]
        parts[10][10][1][2] = [[False, 0, held]] + [[False, 64, None]] * 63
    return samples.blob(parts)


class Rig:
    """The pages, a session and the area over a FakeFloor. Capture n is Library's `add(library, n)`."""

    def __init__(self, folder, presets=None, irs=None, lite=False, source=None, amps=False, reads=False, store=True, desk=None):
        presets = presets or {(0, 0): preset((10, 1))}
        tools = PresetBlobs()
        self.fake = FakeFloor(tools, {at: StoredPreset(f'Preset {at[1]}', blob) for at, blob in presets.items()}, tools.blank(preset()))
        for slot, (name, data) in (irs or {}).items():
            self.fake.irs[slot], self.fake.ir_samples[slot] = (name, irfile.digest(data)), data
        self.store = e.with_store(self.fake, e.store_tests.FakeFloor(versions=True) if amps else None)
        s = e.store_tests.STORE
        table = {'fmt': s.fmt, 'n': s.n, 'lo': s.lo, 'hi': s.hi, 'layout': s.layout, 'vmap': s.vmap, 'put_max': s.put_max}
        self.fake.serve(Service.EDITOR, IDENTIFY, lambda _: {
            'fmt': 1, 'ver': 'test', 'feat': [],
            'blocks': [[380, 2800], [FULL, 100], [517, 7500], *([[768, 2800], [516, 2100], [572, 1900]] if amps else [])],
            **({'store': {**table, **({'kinds': [1, 2, 3], 'versions': 1} if amps else {'kinds': [1, 2]} if lite else {})}} if store else {})})
        self.lines, transport = [], self.fake.transport(FAST)
        self.jobs = FloorJobs(transport)
        self.library = open_library(folder / 'own', source)
        self.choices = Choices(folder / 'data')
        self.desk = desk(self.choices, self.jobs.work) if desk else None         # (a ToolDesk)
        self.area = LibraryArea(self.jobs, self.library, Models(), self.choices, folder / 'data', reads=reads, tools=self.desk)
        if desk:
            self.desk.changed.append(self.area.tools_came)
        self.pages = Pages(Shown(), self.lines.append, [self.area, *([self.desk] if desk else [])])
        self.session = Session(FloorClient(transport), self.pages.changed, self.pages.say, Pace(retry=0.02, settle=0.02, done=0.3, show=0.0))
        self.pages.attach(self.session)
        self.session.start()
        for page in ('workbench', 'focus'):
            self.pages.handle({'type': 'ready', 'page': page})

    def ask(self, name, value):
        self.pages.handle({'type': 'action', 'page': 'workbench', 'name': name, 'value': value})

    def posts(self, kind, page='workbench'):
        return [line['message'] for line in list(self.lines) if line['type'] == 'post' and line['page'] == page and line['message']['type'] == kind]

    def last(self, kind, page='workbench'):
        found = self.posts(kind, page)
        return found[-1].get(kind) if found else None

    def notices(self):
        return [m['text'] for m in self.posts('notice')]

    def row(self, identity):
        return next(row for row in self.last('library')['rows'] if row['id'] == identity)

    def until(self, true, seconds=60.0):
        end = time.monotonic() + seconds
        while not (found := true()):
            assert time.monotonic() < end, f'waited in vain; notices: {self.notices()}'
            time.sleep(0.005)
        return found

    def listed(self):
        """Waits until the store and the slots are read."""
        self.until(lambda: ((self.last('library') or {}).get('storeSlots') or {}).get('state') == 'read')
        self.until(lambda: (self.last('state') or {}).get('preset') and not self.area._slots.unread(self.session.view.irs))

    def known(self):
        """Waits until it is known what the IR slots hold and which stored presets use them."""
        self.listed()
        self.until(lambda: not self.area._slots.unread(self.session.view.irs), 20)
        return self.until(lambda: (now := self.posts('usage')) and now[-1]['read']['state'] == 'read' and now[-1], 20)

    @property
    def held(self):
        """{(number, place)} of the versions in the store; a Full, which its block plays at file n only, as place 5."""
        return set(self.store.region) | {(n, 5) for n, file in self.store.files.items() if file['kind'] == 1}

    def end(self):
        self.area.close()
        self.session.close()


@pytest.fixture
def rigs(tmp_path, monkeypatch):
    monkeypatch.setattr(floor_capture_store, '_default_convert', lambda path, timeout: converter()(path))
    monkeypatch.setattr(iruse, 'QUIET', 0.0)
    made = []

    def make(**more):
        made.append(Rig(tmp_path, **more))
        return made[-1]
    yield make
    for rig in made:
        rig.end()
    focus_view.set_store_captures(False)


def test_looks_that_wait_are_looked_for_when_a_floor_came_and_when_a_capture_did(rigs, monkeypatch):
    """No clock: a Floor whose store and slots are read, then each time other captures are on it."""
    from hxhost.floorlooks import FloorLooks
    calls = []
    monkeypatch.setattr(FloorLooks, 'waiting', lambda self: calls.append(1))
    rig = rigs(irs={4: ('Old One', CAPTURE)})
    identity = add(rig.library, 1)
    rig.listed()
    rig.until(lambda: calls)

    def quiet():
        time.sleep(0.2)
        return len(calls)
    before = quiet()
    rig.ask('library', {'do': 'view'})
    rig.library.set_floor_progress(identity, 'Sending')
    assert quiet() == before
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(lambda: rig.store.files and len(calls) > before)
    before = quiet()
    rig.ask('library', {'do': 'icon', 'id': identity, 'value': 'brit_gold_head'})
    rig.until(lambda: len(calls) > before)
    before = quiet()
    rig.fake.lose_link()
    rig.until(lambda: len(calls) > before)


# -- the store
def test_a_send_of_a_capture_whose_file_is_gone_is_refused_in_plain_words(rigs):
    rig = rigs()
    identity = add(rig.library, 1)
    rig.listed()
    rig.library.original_path(identity).unlink()
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(lambda: any('The capture file is gone' in text for text in rig.notices()))
    assert rig.store.files == {} and rig.library.floor_queue() == []


def test_the_library_is_shown_before_a_floor_answers(rigs):
    rig = rigs()
    identity = add(rig.library, 1)
    rig.until(lambda: rig.last('library') and any(r['id'] == identity for r in rig.last('library')['rows']))
    rig.until(lambda: any(r['id'] == identity for r in rig.last('store', 'focus')['rows']))


def test_send_and_remove(rigs):
    rig = rigs()
    identity = add(rig.library, 1)
    rig.listed()
    assert rig.last('library')['floorStore']['state'] == 'ready' and rig.last('library')['floorStore']['live']
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(lambda: rig.store.files and rig.row(identity)['floorModels'])
    [number] = rig.store.files
    assert rig.store.armed == 0
    rig.until(lambda: [s['idx'] for s in rig.last('store', 'focus')['storeSlots']['slots']] == [number])
    rig.ask('library', {'do': 'storeRemove', 'id': identity})
    rig.until(lambda: not rig.store.files and 'Removed from the Floor' in rig.notices())
    rig.until(lambda: not rig.row(identity)['floorModels'])


@pytest.mark.parametrize('presets, who', [
    ({(0, 0): preset((FULL, 1))}, 'loaded preset'),
    ({(0, 0): preset((10, 1)), (0, 7): preset((FULL, 1))}, '007 Preset 7'),
    ({(0, 0): preset((10, 1)), (2, 7): preset((FULL, 9), held=1)}, '(another setlist)'),
], ids=['loaded', 'stored', 'snapshot'])
def test_what_a_preset_plays_stays_on_the_floor(rigs, presets, who):
    rig = rigs(presets=presets)
    identity = add(rig.library, 1)
    rig.listed()
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(lambda: rig.store.files)
    assert list(rig.store.files) == [1]
    rig.until(lambda: rig.row(identity)['floorModels'])
    rig.ask('library', {'do': 'storeRemove', 'id': identity})
    rig.until(lambda: any(who in text for text in rig.notices()))
    assert list(rig.store.files) == [1] and 'DELETE' not in rig.store.ops()


@pytest.mark.parametrize('blank', [False, True])
def test_a_named_preset_that_reads_as_empty_or_blank_refuses_a_remove(rigs, blank):
    rig = rigs(presets={(0, 0): preset((10, 1)), (0, 7): preset((FULL, 1))})
    identity = add(rig.library, 1)
    rig.listed()
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(lambda: rig.store.files and rig.row(identity)['floorModels'])
    right = rig.fake._read_stored
    rig.fake.serve(Service.LIBRARIAN, Lib.READ_PRESET, lambda p: (samples.tiny(rig.fake.blank) if blank else None) if p[K.PRESET] == 7 else right(p))
    rig.ask('library', {'do': 'storeRemove', 'id': identity})
    rig.until(lambda: any('007 Preset 7' in text for text in rig.notices()) or not rig.store.files)
    assert list(rig.store.files) == [1]


def _refused(asked):
    raise Refusal(-1)


def test_presets_that_cannot_be_read_refuse_a_remove(rigs):
    rig = rigs()
    identity = add(rig.library, 1)
    rig.listed()
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(lambda: rig.store.files and rig.row(identity)['floorModels'])
    rig.known()
    rig.fake.serve(Service.LIBRARIAN, Lib.READ_PRESET, _refused)
    rig.area._use.restart()                             # (as when presets were changed at the unit)
    rig.ask('library', {'do': 'storeRemove', 'id': identity})
    rig.until(lambda: any('Could not tell' in text for text in rig.notices()))
    assert rig.store.files


def test_a_number_the_library_does_not_know(rigs):
    rig = rigs()
    raw, meta = e.store_tests.capture(5)
    rig.store.files[4] = {'cid': meta['cid'], 'name': 'Elsewhere', 'crc': meta['crc32'], 'data': raw, 'state': 0}
    rig.until(lambda: rig.last('library'))
    rig.ask('library', {'do': 'storeList'})
    rig.until(lambda: rig.last('library')['storeSlots'] and rig.last('library')['storeSlots']['slots'])
    [slot] = rig.last('library')['storeSlots']['slots']
    rig.ask('library', {'do': 'storeRemoveNumber', 'value': {'idx': 4, 'cid': 'ab' * 16}})
    rig.until(lambda: any('another capture' in text for text in rig.notices()))
    assert 4 in rig.store.files
    rig.ask('library', {'do': 'storeRemoveNumber', 'value': {'idx': 4, 'cid': slot['cid']}})
    rig.until(lambda: 4 not in rig.store.files)


def test_an_amp_deleted_from_the_library_comes_off_by_its_number(rigs, amp_files):
    rig = rigs(amps=True)
    identity = add(rig.library, 1)
    drawn(rig, [identity])
    rig.ask('library', {'do': 'ampSend', 'id': identity, 'value': {'num': 1, 'variants': ['full'], 'replace': False}})
    assert rig.until(lambda: dones(rig, 'ampDone'))[0]['ok']
    [row] = rig.last('library')['rows']
    assert (row['onFloor'], row['floorNumbers'], row['floorWhere']) == (True, {'full': 1}, 'Number 1')
    rig.ask('library', {'do': 'remove', 'id': identity})
    [slot] = rig.until(lambda: not rig.last('library')['rows'] and rig.last('library')['storeSlots']['slots'])
    rig.ask('library', {'do': 'storeRemoveNumber', 'value': {'idx': 1, 'cid': slot['cid']}})
    rig.until(lambda: not rig.held and not rig.last('library')['storeSlots']['slots'])


def test_a_floor_lost_in_a_send_leaves_nothing_waiting(rigs):
    rig = rigs()
    identity = add(rig.library, 1)
    rig.listed()
    rig.fake.takes[0x13] = 0.01
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(lambda: 'PUT' in rig.store.ops())
    rig.fake.lose_link()
    rig.until(lambda: any(text.startswith('Not sent') for text in rig.notices()))
    assert not any(left(say(text)) for text in rig.notices() + words_of(rig.last('library')))     # (said in the window)
    assert rig.library.floor_queue() == [] and 'COMMIT' not in rig.store.ops()
    rig.fake.takes.clear()
    rig.until(lambda: rig.session.view.connected)
    rig.listed()
    rig.until(lambda: rig.area._store.there)
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(lambda: rig.store.files)


# -- many clicks
@pytest.fixture
def impatient(monkeypatch):
    """The store's own code waits a third of a second for another click's session, not most of a minute."""
    monkeypatch.setattr(floor_capture_store, 'LOCK_JOIN', 0.3 - floor_store_live.LIVE_WATCHDOG)


def clicked(rigs, count, **more):
    """That many captures put on a slow Floor, one click after another. The Floor's own order of what arrives is kept in rig.arrived."""
    rig = rigs(**more)
    ids = [add(rig.library, n) for n in range(1, count + 1)]
    drawn(rig, ids)
    rig.store.free = 10_000_000
    rig.fake.takes[0x13] = 0.02
    for identity in ids:
        rig.ask('library', {'do': 'storeSend', 'id': identity})
    return rig, ids


def drawn(rig, ids):
    """Waits until the page has these captures."""
    rig.listed()
    rig.until(lambda: set(ids) <= {row['id'] for row in rig.last('library')['rows']} and set(ids) <= set((rig.last('library').get('amps') or {'rows': ids})['rows']))


def rows(rig, ids):
    return [rig.row(identity)['floorStore'] or {} for identity in ids]


def test_many_captures_go_one_after_another_in_the_order_clicked(rigs, impatient):
    rig, ids = clicked(rigs, 8)
    rig.ask('library', {'do': 'storeSend', 'id': ids[4]})           # (twice: one send)
    waiting = rig.until(lambda: [r for r in rows(rig, ids[1:]) if r.get('queued') == 'send' and not r.get('live')][5:] and rows(rig, ids))
    assert all(rig.row(identity)['floorStoreText'].startswith('Waiting') for identity, r in zip(ids, waiting) if r.get('queued') and not r.get('live'))
    assert not any(left(say(text)) for text in words_of(rig.last('library')))
    rig.until(lambda: len(rig.store.files) == 8 and not rig.area._sends.busy, 60)
    numbers = [rig.library.entries()[identity]['floorStore']['idx'] for identity in ids]
    assert numbers == sorted(numbers) and not [text for text in rig.notices() if 'Not sent' in text]
    assert len([text for text in rig.notices() if text.startswith('Sent to the Floor')]) == 8 and rig.library.floor_queue() == []


def test_a_send_that_waits_is_taken_back_and_a_remove_waits_its_turn(rigs, impatient):
    rig, ids = clicked(rigs, 4)
    rig.until(lambda: rows(rig, ids)[3].get('queued') == 'send')
    rig.ask('library', {'do': 'storeRemove', 'id': ids[2]})         # (the row's Cancel)
    rig.ask('library', {'do': 'storeRemove', 'id': ids[0]})
    rig.until(lambda: 'Removed from the Floor' in rig.notices() and not rig.area._sends.busy, 60)
    rig.until(lambda: [r.get('state') for r in rows(rig, ids)] == [None, 'on-floor', None, 'on-floor'])
    assert len(rig.store.files) == 2 and len([text for text in rig.notices() if text.startswith('Sent')]) == 3
    assert rig.library.floor_queue() == [] and rig.library.floor_record(ids[2]) is None


def test_a_capture_that_waits_and_is_removed_from_the_library_is_not_sent(rigs, impatient):
    rig, ids = clicked(rigs, 5)
    rig.until(lambda: rows(rig, ids)[4].get('queued') == 'send')
    rig.ask('library', {'do': 'remove', 'id': ids[1]})
    rig.ask('library', {'do': 'removeMany', 'value': [ids[2], ids[3]]})
    rig.until(lambda: set(rig.library.entries()) == {ids[0], ids[4]})
    rig.until(lambda: len(rig.store.files) == 2 and not rig.area._sends.busy, 60)
    time.sleep(0.2)
    assert len(rig.notices()) == 2 and all(text.startswith('Sent to the Floor') for text in rig.notices()) and rig.library.floor_queue() == []


def test_what_waits_ends_with_the_link(rigs, monkeypatch):
    go, pulled, convert_ = threading.Event(), [], floor_capture_store._default_convert
    monkeypatch.setattr(floor_capture_store, '_default_convert', lambda path, timeout: (go.wait(60), convert_(path, timeout))[1])

    def fragile(**more):
        """A Floor whose cable is pulled at the first piece of the first capture."""
        rig = rigs(**more)
        real = rig.store.request

        def request(cmd, params):
            if e.store_tests.OPS[params[e.store_tests.P['op']]] == 'PUT' and not pulled:
                pulled.append(1)
                rig.fake.lose_link()
            return real(cmd, params)
        rig.store.request = request
        return rig
    rig, ids = clicked(fragile, 5)
    rig.until(lambda: rows(rig, ids)[4].get('queued') == 'send', 60)
    go.set()                                            # (the first one is in hand until all of them are there)
    rig.until(lambda: pulled, 60)
    rig.until(lambda: rig.library.floor_queue() == [] and not rig.area._sends.busy)
    rig.until(lambda: all(rig.row(identity)['floorStoreText'].startswith('Not sent') for identity in ids))
    assert [rig.row(identity)['floorStoreText'] for identity in ids[1:]] == ['Not sent: the Floor was disconnected. Click again when it is back.'] * 4
    rig.until(lambda: any(text.startswith('4 changes of the captures') for text in rig.notices()))
    rig.fake.takes.clear()
    rig.until(lambda: rig.session.view.connected and rig.area._store.there)
    rig.listed()
    time.sleep(0.3)
    assert not rig.store.files                          # (nothing goes later by itself)
    rig.ask('library', {'do': 'storeSend', 'id': ids[3]})
    rig.until(lambda: len(rig.store.files) == 1)


def test_closing_finishes_the_capture_in_hand_and_drops_those_that_wait(rigs):
    rig, ids = clicked(rigs, 4)
    asked = []
    rig.jobs.work.send = asked.append
    rig.until(lambda: rows(rig, ids)[3].get('queued') == 'send' and 'PUT' in rig.store.ops())
    assert rig.jobs.work._jobs and rig.jobs.work._jobs[0].text == 'The captures on your Floor are being changed.'
    rig.jobs.work.close()
    assert len(rig.store.files) == 1 and rig.library.floor_queue() == [] and asked[-1]['text'] == ''
    assert [nam_library.floor_store_text(rig.library.floor_record(i)) for i in ids[1:]] == ['Not sent: the editor was closed before its turn.'] * 3


def test_a_capture_that_is_refused_does_not_hold_up_the_others(rigs, monkeypatch):
    right = floor_capture_store._default_convert

    def convert_(path, timeout):
        if Path(path).stem == bad[0]:
            raise floor_raw_converter.NamRawError('no A2 Full')
        return right(path, timeout)
    bad = [None]
    monkeypatch.setattr(floor_capture_store, '_default_convert', convert_)
    rig = rigs()
    ids = [add(rig.library, n) for n in (1, 2, 3)]
    bad[0] = ids[1]
    rig.listed()
    rig.fake.takes[0x13] = 0.02
    for identity in ids:
        rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(lambda: len(rig.store.files) == 2 and not rig.area._sends.busy)
    rig.until(lambda: 'Not an A2 Full capture' in rig.row(ids[1])['floorStoreText'])
    assert rig.library.floor_queue() == []


def test_many_amps_go_one_after_another_too(rigs, amp_files, impatient):
    rig = rigs(amps=True)
    ids = [add(rig.library, n) for n in range(1, 6)]
    drawn(rig, ids)
    rig.fake.takes[0x13] = 0.02
    for n, identity in enumerate(ids, 5):
        rig.ask('library', {'do': 'ampSend', 'id': identity, 'value': {'num': n, 'variants': ['full'], 'replace': False}})
    amp = lambda n: rig.last('library')['amps']['rows'][ids[n]]                 # noqa: E731
    rig.until(lambda: amp(4)['live'] == 'Waiting' and amp(4)['versions']['full'] == {'state': 'going', 'words': 'Waiting'})
    assert rig.last('library')['amps']['numbers']['9']['id'] == ids[4]          # (taken: the next one is offered another)
    rig.ask('library', {'do': 'ampMove', 'id': ids[0], 'value': {'num': 20, 'replace': False}})
    rig.until(lambda: len(dones(rig, 'ampDone')) == 6, 60)
    assert all(said['ok'] for said in dones(rig, 'ampDone')), dones(rig, 'ampDone')
    assert [said['id'] for said in dones(rig, 'ampDone')] == [*ids, ids[0]] and {n for n, _ in rig.held} == {20, 6, 7, 8, 9}


def test_an_amp_that_waits_and_is_removed_from_the_library_is_not_sent(rigs, amp_files, impatient):
    rig = rigs(amps=True)
    ids = [add(rig.library, n) for n in (1, 2, 3)]
    drawn(rig, ids)
    rig.fake.takes[0x13] = 0.02
    for n, identity in enumerate(ids, 5):
        rig.ask('library', {'do': 'ampSend', 'id': identity, 'value': {'num': n, 'variants': ['full'], 'replace': False}})
    rig.until(lambda: rig.last('library')['amps']['rows'][ids[2]]['live'] == 'Waiting')
    rig.ask('library', {'do': 'remove', 'id': ids[1]})
    rig.until(lambda: len(dones(rig, 'ampDone')) == 2 and not rig.area._sends.busy, 60)
    time.sleep(0.2)
    assert [said['id'] for said in dones(rig, 'ampDone')] == [ids[0], ids[2]] and {n for n, _ in rig.held} == {5, 7}
    assert len(rig.notices()) == 2 and not floor_amps.amp_queue(rig.library)
    assert not rig.library.progress_of(floor_amps.step_id(ids[1], 'live'))


def held_presets(rig, monkeypatch):
    """The reading of the presets, which the first send waits for, goes on until the event is set, or the Floor or the test is gone."""
    go, real = threading.Event(), rig.area._players.read

    def read(client, gone, *more):
        while not go.wait(0.02) and not gone.is_set():
            pass
        real(client, gone, *more)
    monkeypatch.setattr(rig.area._players, 'read', read)
    return go


def sent_as_offered(rig, ids):
    """Each amp sent to the number the page offers at that moment; the page is given it as taken before the next click. The numbers."""
    numbers = []
    for identity in ids:
        numbers.append(rig.last('library')['amps']['nextFree'])
        rig.ask('library', {'do': 'ampSend', 'id': identity, 'value': {'num': numbers[-1], 'variants': ['full'], 'replace': False}})
        rig.until(lambda: rig.last('library')['amps']['nextFree'] != numbers[-1])
    return numbers


def test_a_drawing_reads_the_library_as_often_for_many_sends_as_for_one(rigs, amp_files, monkeypatch):
    """Each reading looks at every capture's file: with one for each send that waits, a long row of sends held up everything else."""
    rig = rigs(amps=True)
    ids = [add(rig.library, n) for n in range(1, 13)]
    drawn(rig, ids)
    here, real, reads = threading.get_ident(), rig.library.entries, []
    monkeypatch.setattr(rig.library, 'entries', lambda: (threading.get_ident() == here and reads.append(1), real())[1])

    def drawing(count):
        reads.clear()
        view = rig.area._store.view(None, [(identity, n, n > 1) for n, identity in enumerate(ids[:count], 1)])['amps']
        assert [view['numbers'][str(n)]['id'] for n in range(1, count + 1)] == ids[:count] and view['nextFree'] == count + 1
        assert [view['rows'][identity].get('takeBack') for identity in ids[:count]] == [None, *range(2, count + 1)]
        return len(reads)
    assert drawing(12) == drawing(1)


@pytest.mark.parametrize('count', [2, 20])
def test_amps_sent_while_the_presets_are_read_get_a_number_each(rigs, amp_files, impatient, monkeypatch, count):
    rig = rigs(amps=True)
    ids = [add(rig.library, n) for n in range(1, count + 1)]
    drawn(rig, ids)
    go = held_presets(rig, monkeypatch)
    numbers = sent_as_offered(rig, ids)
    assert numbers == list(range(1, count + 1)) and not dones(rig, 'ampDone')
    page = rig.until(lambda: (rows := rig.last('library')['amps']['rows'])[ids[-1]].get('takeBack') == count and rows)
    assert page[ids[0]]['num'] == 1 and page[ids[0]]['versions']['full']['state'] == 'going'
    assert 'takeBack' not in page[ids[0]]                                       # (it is in hand)
    go.set()
    rig.until(lambda: len(dones(rig, 'ampDone')) == count, 240)
    assert all(said['ok'] for said in dones(rig, 'ampDone')), dones(rig, 'ampDone')
    assert {n for n, _ in rig.held} == set(numbers)


def test_a_number_a_send_goes_to_is_refused_to_another_until_that_is_taken_back(rigs, amp_files, impatient, monkeypatch):
    rig = rigs(amps=True)
    ids = [add(rig.library, n) for n in range(1, 5)]
    drawn(rig, ids)
    go = held_presets(rig, monkeypatch)
    sent_as_offered(rig, ids[:2])
    send = lambda n, number, replace=False: rig.ask('library', {'do': 'ampSend', 'id': ids[n], 'value': {'num': number, 'variants': ['full'], 'replace': replace}})  # noqa: E731
    row = lambda n: rig.last('library')['amps']['rows'][ids[n]]                 # noqa: E731
    for number, replace in ((1, False), (2, True)):
        send(2, number, replace)
        said = rig.until(lambda: len(dones(rig, 'ampDone')) == number and dones(rig, 'ampDone')[-1])
        assert not said['ok'] and f'goes to number {number}, so nothing was sent' in said['words']
        assert row(2)['num'] is None and rig.last('library')['amps']['nextFree'] == 3
    rig.ask('library', {'do': 'ampCancel', 'id': ids[0]})                       # (in hand: it goes on)
    rig.until(lambda: area_library.ON_ITS_WAY in rig.notices())
    rig.ask('library', {'do': 'ampCancel', 'id': ids[1]})
    rig.until(lambda: rig.last('library')['amps']['nextFree'] == 2)
    assert row(1)['num'] is None and row(1)['versions']['full']['state'] == 'pc' and not row(1)['live']
    send(3, 2)
    go.set()
    rig.until(lambda: len(dones(rig, 'ampDone')) == 5)
    assert {said['id']: said['ok'] for said in dones(rig, 'ampDone')} == {ids[0]: True, ids[1]: False, ids[2]: False, ids[3]: True}
    assert {n for n, _ in rig.held} == {1, 2} and len(rig.held) == 2


def test_a_send_that_fails_leaves_its_number_free(rigs, amp_files, monkeypatch):
    rig = rigs(amps=True)
    ids = [add(rig.library, n) for n in (1, 2)]
    drawn(rig, ids)
    right = floor_amps.default_convert

    def bad(library, identity, variant, timeout=None):
        if identity == ids[0]:
            raise ValueError('It cannot be read')
        return right(library, identity, variant)
    monkeypatch.setattr(floor_amps, 'default_convert', bad)
    rig.ask('library', {'do': 'ampSend', 'id': ids[0], 'value': {'num': 1, 'variants': ['full'], 'replace': False}})
    assert not rig.until(lambda: dones(rig, 'ampDone'))[0]['ok']
    amps = rig.last('library')['amps']
    assert amps['nextFree'] == 1 and amps['rows'][ids[0]]['num'] is None and amps['rows'][ids[0]]['versions']['full']['state'] == 'bad'
    # what somebody else put at a number since the store was read: the next one is offered, not that one again
    rig.store.put_version(1, 'full', bytes([9]) * 16, 77)
    rig.ask('library', {'do': 'ampSend', 'id': ids[1], 'value': {'num': 1, 'variants': ['full'], 'replace': False}})
    said = rig.until(lambda: len(dones(rig, 'ampDone')) == 2 and dones(rig, 'ampDone')[1])
    assert not said['ok'] and 'another amp' in said['words']
    amps = rig.last('library')['amps']
    assert amps['nextFree'] == 2 and amps['rows'][ids[1]]['num'] is None


def test_closing_frees_the_numbers_of_what_waited(rigs, amp_files, monkeypatch):
    rig = rigs(amps=True)
    ids = [add(rig.library, n) for n in (1, 2, 3)]
    drawn(rig, ids)
    go = held_presets(rig, monkeypatch)
    sent_as_offered(rig, ids)
    threading.Timer(0.2, go.set).start()
    rig.jobs.work.close()
    assert [floor_amps.number_of(rig.library.entries()[identity]) for identity in ids] == [None] * 3 and not rig.held


def test_amps_that_wait_end_with_the_link(rigs, amp_files):
    rig = rigs(amps=True)
    ids = [add(rig.library, n) for n in range(1, 4)]
    drawn(rig, ids)
    rig.fake.takes[0x13] = 0.03
    for n, identity in enumerate(ids, 5):
        rig.ask('library', {'do': 'ampSend', 'id': identity, 'value': {'num': n, 'variants': ['full'], 'replace': False}})
    rig.until(lambda: rig.last('library')['amps']['rows'][ids[2]]['live'] == 'Waiting' and 'PUT' in rig.store.ops())
    rig.fake.lose_link()
    rig.until(lambda: len(dones(rig, 'ampDone')) == 3)
    said = {each['id']: each for each in dones(rig, 'ampDone')}
    assert not said[ids[2]]['ok'] and said[ids[2]]['words'] == 'Nothing was sent: the Floor was disconnected. Click again when it is back.'
    assert not floor_amps.amp_queue(rig.library)
    row = rig.until(lambda: (row := (rig.last('library')['amps'] or {}).get('rows', {}).get(ids[2])) and not row['live'] and row, 60)
    assert row['versions']['full']['state'] == 'bad' and 'the Floor was disconnected' in row['versions']['full']['why'] and row['num'] is None


def test_an_amp_send_cut_off_does_not_wait_for_the_next_start(tmp_path, amp_files):
    library = Library(tmp_path / 'own')
    identity = add(library, 1)
    assert floor_amps.queue_send(library, identity, 5, ['full'])[0]
    assert floor_amps.amp_queue(library) and not floor_amps.amp_queue(open_library(tmp_path / 'own'))


def test_stock_firmware_has_no_store(rigs):
    rig = rigs()
    rig.until(lambda: rig.session.view.connected and rig.area._store.there)
    rig.fake.serve(Service.EDITOR, IDENTIFY, lambda _: None)
    rig.fake.lose_link()
    rig.until(lambda: not rig.area._store.there and rig.area._store.live)
    before = len(rig.store.log)
    rig.ask('library', {'do': 'storeList'})
    rig.until(rig.notices)
    assert len(rig.store.log) == before


def test_with_the_floor_off_the_library_is_the_last_floors(rigs):
    """Unbound's store_shown: what the last Floor said holds until a Floor says otherwise."""
    def stock(_):
        raise Refusal(1)
    rig = rigs()
    shown = lambda: rig.last('library')['floorStore']['shown']                  # noqa: E731
    rig.listed()
    identity = add(rig.library, 1)
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(lambda: rig.store.files and rig.row(identity)['floorModels'] and not rig.jobs.lock.locked())
    rig.fake.lose_link(away=1.0)
    rig.until(lambda: rig.last('library')['floorStore']['state'] == 'unknown')
    assert shown() is True and rig.row(identity)['floorModels'] and 'storeUnused' not in rig.row(identity)
    rig.fake.serve(Service.EDITOR, IDENTIFY, stock)
    rig.until(lambda: rig.area._store.live and not shown())
    rig.fake.lose_link(away=60)
    rig.until(lambda: not rig.session.view.connected and not rig.area._store.live)
    rig.ask('library', {'do': 'view'})
    time.sleep(0.1)
    assert not shown() and rig.choices.settings['floorStoreSeen'] is False


def test_every_nam_block_counts_as_a_player():
    models = {380: 'HD2_AmpNAMLite', 768: 'HD2_AmpNAMPedal', 516: 'HD2_AmpNAMLite16', 572: 'HD2_AmpNAMLite14', FULL: 'HD2_AmpNAMA2Full'}
    for model, name in models.items():
        found = Preset.decode(preset((model, 7), held=9))
        assert numbers_played(found, SimpleNamespace(get=lambda number: None), name.__eq__) == {7, 9}


def words_of(value):
    """Every text in a message."""
    if isinstance(value, dict):
        return [text for part in value.values() for text in words_of(part)]
    if isinstance(value, list):
        return [text for part in value for text in words_of(part)]
    return [value] if isinstance(value, str) else []


def test_a_lite_goes_to_a_store_that_takes_it(rigs, monkeypatch):
    monkeypatch.setattr(floor_lite_store, 'from_library', lambda library, identity, variant, **_: lite_file(identity, variant))
    rig = rigs(lite=True)
    identity = add(rig.library, 1)
    give(rig.library, identity, 'original')
    rig.listed()
    assert rig.last('library')['floorStore']['variants']['original']['state'] == 'ready'
    rig.ask('library', {'do': 'storeSend', 'id': identity, 'value': 'original'})
    rig.until(lambda: rig.store.files and 'original' in rig.library.entries()[identity].get('floorLite', {}))
    [number] = rig.store.files
    assert rig.store.files[number]['kind'] == 2
    rig.ask('library', {'do': 'storeRemove', 'id': identity, 'value': 'original'})
    rig.until(lambda: not rig.store.files)


@pytest.fixture
def amp_files(monkeypatch):
    monkeypatch.setattr(nam_library, 'full_capable', lambda path: True)
    monkeypatch.setattr(floor_amps, 'default_convert', lambda library, identity, variant, timeout=None: convert()(identity, variant))


def dones(rig, kind):
    return [m['data'] for m in rig.posts('session') if m['kind'] == kind]


def test_an_amp_with_its_versions(rigs, amp_files):
    rig = rigs(amps=True)
    identity = add(rig.library, 1)
    give(rig.library, identity, 'light16', gear='amp')
    rig.listed()
    assert identity in rig.last('library')['amps']['rows']
    rig.ask('library', {'do': 'ampSend', 'id': identity, 'value': {'num': 5, 'variants': ['full', 'light16'], 'replace': False}})
    rig.until(lambda: dones(rig, 'ampDone'))
    assert dones(rig, 'ampDone')[0]['ok'], dones(rig, 'ampDone')
    assert {number for number, _ in rig.held} == {5} and len(rig.held) == 2
    rig.until(lambda: rig.last('library')['amps']['rows'][identity]['num'] == 5)
    rig.ask('library', {'do': 'ampMove', 'id': identity, 'value': {'num': 9, 'replace': False}})
    rig.until(lambda: len(dones(rig, 'ampDone')) == 2)
    assert {number for number, _ in rig.held} == {9}, dones(rig, 'ampDone')
    rig.ask('library', {'do': 'ampOff', 'id': identity})
    rig.until(lambda: len(dones(rig, 'ampDone')) == 3)
    assert not rig.held, dones(rig, 'ampDone')
    assert not [text for text in words_of(rig.last('library')) + rig.notices() if 'HX Edit' in text]


def test_put_on_floor_keeps_the_versions_of_an_amp_on_one_number(rigs, amp_files):
    """TONE3000's Put on Floor: a new amp gets the lowest free number, its next version the same; a Full where its block plays it."""
    rig = rigs(amps=True)
    first, second = add(rig.library, 1), add(rig.library, 2)
    give(rig.library, second, 'light16', gear='amp')
    rig.listed()
    rig.ask('library', {'do': 'ampSend', 'id': first, 'value': {'num': 1, 'variants': ['full'], 'replace': False}})
    rig.until(lambda: len(dones(rig, 'ampDone')) == 1)
    rig.area.put(second, 'light16')
    rig.area.put(second, 'full')                        # (at once: the first is still on its way)
    rig.until(lambda: len(dones(rig, 'ampDone')) == 3)
    assert all(done['ok'] for done in dones(rig, 'ampDone')), dones(rig, 'ampDone')
    assert sorted(rig.store.files) == [1, 2] and sorted(rig.store.region) == [(2, 2)]
    assert rig.area.capture_number(second, 'light16') == rig.area.capture_number(second, 'full') == 2
    assert rig.area.capture_number(second, 'original') is None


def test_the_library_is_sent_before_its_send_is_done(rigs, amp_files):
    rig = rigs(amps=True)
    identity = add(rig.library, 1)
    rig.listed()
    draw = rig.area._draw_now
    rig.area._draw_now = lambda: (time.sleep(0.3), draw())          # (a library slow to draw)
    rig.ask('library', {'do': 'ampSend', 'id': identity, 'value': {'num': 5, 'variants': ['full'], 'replace': False}})
    rig.until(lambda: dones(rig, 'ampDone'))
    before = []                                                     # the page has at "done" what it was sent before it
    for line in list(rig.lines):
        if line['type'] != 'post' or line['page'] != 'workbench':
            continue
        if line['message'].get('kind') == 'ampDone':
            break
        if line['message']['type'] == 'library':
            before.append(line['message']['library'])
    assert before[-1]['amps']['rows'][identity]['versions']['full']['state'] == 'floor'


def test_an_amp_that_is_played_stays(rigs, amp_files):
    rig = rigs(amps=True, presets={(0, 0): preset((10, 1)), (0, 7): preset((FULL, 5))})
    identity = add(rig.library, 1)
    rig.listed()
    rig.ask('library', {'do': 'ampSend', 'id': identity, 'value': {'num': 5, 'variants': ['full'], 'replace': False}})
    rig.until(lambda: dones(rig, 'ampDone'))
    rig.ask('library', {'do': 'ampUsers', 'value': {'num': 5}})
    assert rig.until(lambda: dones(rig, 'ampUsers')) == [{'num': 5, 'state': 'known', 'presets': ['007 Preset 7']}]
    rig.ask('library', {'do': 'ampOff', 'id': identity})
    rig.until(lambda: len(dones(rig, 'ampDone')) == 2)
    assert not dones(rig, 'ampDone')[1]['ok'] and '007 Preset 7' in dones(rig, 'ampDone')[1]['words'] and rig.held


def test_what_is_asked_goes_before_the_first_reading_of_the_slots(rigs):
    rig = rigs(irs={n: (f'IR {n}', bytes([n]) + bytes(8191)) for n in range(1, 41)})
    rig.fake.takes[Lib.IR_SAMPLES] = 0.1                # (4 s for all)
    identity = add(rig.library, 1)
    rig.until(lambda: ((rig.last('library') or {}).get('storeSlots') or {}).get('state') == 'read')
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(lambda: rig.store.files and rig.row(identity)['floorModels'], 2)
    rig.ask('library', {'do': 'storeRemove', 'id': identity})
    rig.until(lambda: not rig.store.files, 2)
    assert rig.area._slots.unread(rig.session.view.irs)


# -- the library on this PC
def test_edits_of_the_library(rigs):
    rig = rigs()
    one, two = add(rig.library, 1), add(rig.library, 2)
    rig.ask('library', {'do': 'gear', 'id': one, 'value': 'pedal'})
    rig.ask('library', {'do': 'instrument', 'id': one, 'value': 'bass'})
    rig.ask('library', {'do': 'remove', 'id': two})
    rig.until(lambda: rig.last('library') and [(r['id'], r['gear']) for r in rig.last('library')['rows']] == [(one, 'pedal')])
    rig.ask('library', {'do': 'gear', 'id': 'nobody', 'value': 'pedal'})
    rig.ask('library', 'nonsense')


def test_files_of_the_dialog(rigs, tmp_path):
    rig = rigs()
    nam = tmp_path / 'New One.nam'
    nam.write_text(json.dumps({'architecture': 'WaveNet', 'weights': [3.0], 'config': {}}))
    rig.ask('chosen', {'kind': 'nam', 'paths': [str(nam)]})
    rig.until(lambda: any(text.startswith('Added 1 capture') for text in rig.notices()))
    [identity] = rig.library.entries()
    (tmp_path / 'out').mkdir()
    rig.ask('chosen', {'kind': 'export', 'id': identity, 'paths': [str(tmp_path / 'out')]})
    rig.until(lambda: any(text.startswith('Exported') for text in rig.notices()))
    assert [f.read_bytes() for f in (tmp_path / 'out').iterdir()] == [nam.read_bytes()]


def tree(folder):
    return {str(f.relative_to(folder)): f.read_bytes() for f in folder.rglob('*') if f.is_file()}


def test_unbounds_library_is_only_read(rigs, tmp_path):
    theirs = Library(tmp_path / 'theirs')
    one, two = add(theirs, 1), add(theirs, 2)
    with theirs.lock:
        entries = theirs._read()
        entries[one]['floorStore'] = {'state': 'pending', 'queued': 'send', 'queuedAt': 1}
        entries[two]['floorStore'] = {'state': 'on-floor', 'idx': 3, 'queued': 'remove', 'queuedAt': 1}
        theirs._write(entries)
    before = tree(theirs.folder)
    rig = rigs(source=theirs.folder)
    assert set(rig.library.entries()) == {one, two} and rig.library.floor_queue() == []
    rig.listed()
    rig.ask('library', {'do': 'storeSend', 'id': one})
    rig.until(lambda: rig.store.files)
    rig.ask('library', {'do': 'gear', 'id': one, 'value': 'pedal'})
    rig.ask('library', {'do': 'remove', 'id': two})
    rig.until(lambda: set(rig.library.entries()) == {one} and rig.library.entries()[one]['gear'] == 'pedal')
    assert tree(theirs.folder) == before
    three = add(theirs, 3)                              # the next start: only what is new comes
    again = open_library(rig.library.folder, theirs.folder).entries()
    assert set(again) == {one, three} and again[one]['gear'] == 'pedal'


def test_what_was_cut_off_does_not_wait_for_the_next_start(tmp_path):
    ours = Library(tmp_path / 'own')
    one = add(ours, 1)
    ours.queue_floor_action(one, 'send')
    assert ours.floor_queue()
    again = open_library(ours.folder)
    assert again.floor_queue() == [] and 'floorStore' not in again.entries()[one]


def test_a_strange_entry_of_our_library_stops_nothing(tmp_path):
    ours = Library(tmp_path / 'own')
    ours.queue_floor_action(add(ours, 1), 'send')
    catalog = ours.folder / 'catalog.json'
    catalog.write_text(json.dumps({**json.loads(catalog.read_text(encoding='utf-8')), 'note': 'text'}), encoding='utf-8')
    assert open_library(ours.folder).floor_queue() == []


def test_a_damaged_library_of_unbound_changes_nothing(tmp_path):
    (tmp_path / 'theirs').mkdir()
    (tmp_path / 'theirs' / 'catalog.json').write_text('{')
    assert open_library(tmp_path / 'own', tmp_path / 'theirs').entries() == {}


# -- IR slots
CAPTURE = payload(seed=1)


def test_captures_in_ir_slots_are_told_from_irs(rigs):
    rig = rigs(irs={4: ('Old One', CAPTURE), 127: ('Tried', payload(seed=2))})
    rig.listed()
    state = rig.until(lambda: (s := rig.last('state')) and s['otherCaptures'] and s)
    assert state['otherCaptures'] == [{'slot': 5, 'name': 'Old One'}] and state['irs'] == [{'slot': 1, 'name': 'Room'}]
    reads = [params for _, cmd, params in rig.fake.requests if cmd == Lib.IR_SAMPLES]
    rig.fake.lose_link(away=60)                                # known by their hashes: not read again
    rig.until(lambda: not rig.session.view.connected)
    rig.fake.come_back()
    rig.until(lambda: rig.session.view.connected)
    rig.listed()
    assert [params for _, cmd, params in rig.fake.requests if cmd == Lib.IR_SAMPLES] == reads and len(reads) == 2


def test_clear(rigs):
    rig = rigs(presets={(0, 0): preset((IR, 3), held=4)}, irs={n: (f'IR {n}', bytes([n]) + bytes(8191)) for n in (1, 2, 3)})
    rig.known()
    for slot, why in ((3, 'Nothing was cleared'), (4, 'slot 4 in one of its snapshots'), (9, 'Nothing was cleared')):
        before = rig.last('state')['clearNote']
        rig.ask('clear', {'slots': [slot]})
        assert why in rig.until(lambda: (note := rig.last('state')['clearNote']) != before and note)['text']
    assert sorted(rig.fake.irs) == [0, 1, 2, 3]
    rig.ask('clear', {'slots': [1, 2]})
    rig.until(lambda: [i['slot'] for i in rig.last('state')['irs']] == [3, 4] and rig.last('state')['clearing'] is None)
    assert sorted(rig.fake.irs) == [2, 3]
    assert any(m['state'].get('clearing') == [1, 2] for m in rig.posts('state'))


def test_a_slot_that_changed_meanwhile_is_not_cleared(rigs):
    rig = rigs(irs={1: ('Mine', bytes(8192))})
    rig.known()
    rig.fake.irs[1] = ('Another', irfile.digest(b'\1' * 8192))
    rig.ask('clear', {'slots': [2]})
    assert 'something else' in rig.until(lambda: (rig.last('state') or {}).get('clearNote'))['text']
    assert 1 in rig.fake.irs


def test_an_old_capture_is_cleared_only_when_the_store_has_it(rigs):
    rig = rigs(irs={4: ('Old One', CAPTURE)}, lite=True)
    rig.listed()
    rig.until(lambda: rig.last('state')['otherCaptures'])
    rig.ask('clear', {'slots': [5]})
    rig.until(lambda: rig.last('state')['clearNote'])
    assert 4 in rig.fake.irs


def test_a_stereo_file_goes_in_by_the_channel_chosen(rigs, tmp_path):
    rig = rigs()
    rig.listed()
    file, data = tmp_path / 'Wide.wav', wav([(1000, -4), (2000, 8)], channels=2)
    file.write_bytes(data)
    rig.choices.save({'irChannel': 'right'})
    rig.ask('chosen', {'kind': 'irs', 'paths': [str(file)]})
    rig.until(lambda: [i['name'] for i in rig.last('state')['irs']] == ['Room', 'Wide'])
    assert irfile.ir_from_wav(data, 'right') in rig.fake.ir_samples.values()


def test_irs_in_and_out(rigs, tmp_path):
    rig = rigs()
    rig.listed()
    files = [tmp_path / 'in' / f'{name}.wav' for name in ('One', 'Two')]
    files[0].parent.mkdir()
    for n, file in enumerate(files):
        file.write_bytes(wav([1000 + n, 5]))
    rig.ask('chosen', {'kind': 'irs', 'paths': [str(files[0].parent)]})
    rig.until(lambda: [i['name'] for i in rig.last('state')['irs']] == ['Room', 'One', 'Two'])
    (tmp_path / 'out').mkdir()
    rig.ask('chosen', {'kind': 'irExport', 'slots': [2, 3], 'paths': [str(tmp_path / 'out')]})
    rig.until(lambda: any('exported' in text for text in rig.notices()))
    assert sorted(f.name for f in (tmp_path / 'out').iterdir()) == ['One.wav', 'Two.wav']
    (tmp_path / 'bad.wav').write_bytes(b'no')
    rig.ask('chosen', {'kind': 'irs', 'paths': [str(tmp_path / 'bad.wav')]})
    rig.until(lambda: any(text.startswith('0 of 1') for text in rig.notices()))


def test_an_ir_is_renamed_only_under_the_name_that_was_seen(rigs):
    rig = rigs()
    rig.listed()
    rig.ask('irRename', {'slot': 1, 'name': 'Other', 'new': 'RoomZ'})
    rig.ask('irRename', {'slot': 1, 'name': 'Room', 'new': 'x' * 32})
    rig.until(lambda: len(rig.notices()) >= 2)
    assert rig.fake.irs[0][0] == 'Room'
    rig.ask('irRename', {'slot': 1, 'name': 'Room', 'new': 'Room Z'})
    rig.until(lambda: [i['name'] for i in rig.last('state')['irs']] == ['Room Z'])


def test_store_and_ir_jobs_never_mix(rigs, tmp_path):
    rig = rigs()
    identity = add(rig.library, 1)
    rig.listed()
    start = len(rig.fake.requests)
    rig.ask('chosen', {'kind': 'irs', 'paths': wavs(tmp_path, 'One', 'Two', 'Three')})
    rig.ask('library', {'do': 'storeSend', 'id': identity})
    rig.until(lambda: rig.store.files and rig.row(identity)['floorModels'])
    rig.ask('library', {'do': 'storeRemove', 'id': identity})
    rig.until(lambda: not rig.store.files and len(rig.fake.irs) == 4)
    rig.until(lambda: not rig.area._slots.unread(rig.session.view.irs))
    job = False
    for _, cmd, _ in rig.fake.requests[start:]:
        job = cmd == Lib.JOB_BEGIN or job and cmd != Lib.JOB_END
        assert not (job and cmd in (0x13, Lib.READ_PRESET))


# -- Art packs
def test_art_packs_say_what_a_send_misses(rigs, monkeypatch):
    import floor_send
    monkeypatch.setattr(floor_send, 'readiness', lambda settings=None: (False, ['the Floor tools']))
    rig = rigs()
    rig.ask('floor', {'do': 'refresh'})
    state = rig.until(lambda: rig.last('floor'))
    assert 'rows' in state and state['said'] == {'text': '', 'busy': False} and rig.last('floor', 'focus') == state
    rig.ask('floor', {'do': 'send'})
    rig.until(lambda: any('Missing: the Floor tools' in text for text in rig.notices()))
    rig.ask('floor', {'do': 'use', 'choice': 'helix-3d'})
    rig.until(lambda: Choices(rig.area._data).settings.get('showGearAs') == 'helix-3d')


PLAYED = {(0, 0): preset((10, 1)), (0, 7): preset((FULL, 1)), (1, 9): preset((FULL, 2), held=4)}     # 1, 2 and 4


@pytest.mark.parametrize('broken, kinds, presets, number', [
    (False, {}, None, 1), (True, {}, None, 1), (False, {'amps': True}, None, 1),
    (False, {'amps': True}, PLAYED, 3), (True, {'amps': True}, PLAYED, 3), (False, {'lite': True}, PLAYED, 3),
    (False, {}, PLAYED, None)])                         # (None: this store takes no number, so nothing is sent)
def test_the_live_script_puts_everything_back(tmp_path, monkeypatch, capsys, broken, kinds, presets, number):
    monkeypatch.setattr(floor_capture_store, '_default_convert', lambda path, timeout: converter()(path))
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / 'live'))
    import library as live
    monkeypatch.setattr(live.time, 'sleep', lambda s, real=time.sleep: real(min(s, 0.3)))
    (tmp_path / 'New.nam').write_text(json.dumps({'architecture': 'WaveNet', 'weights': [3.0], 'config': {}}))
    (tmp_path / 'One.wav').write_bytes(wav([1000, 5]))
    (tmp_path / 'out').mkdir()
    rig = Rig(tmp_path, irs={4: ('Old One', CAPTURE)}, presets=presets, **kinds)
    rig.end()
    rig.fake.irs[9], rig.fake.ir_samples[9] = ('Plain', irfile.digest(bytes(8192))), bytes(8192)
    before = dict(rig.fake.irs)
    transport = rig.fake.transport(FAST)
    library = open_library(tmp_path / 'live')
    area = LibraryArea(FloorJobs(transport), library, Models(), Choices(tmp_path / 'l'), tmp_path / 'l')
    if broken:                                          # it stops with the capture and the IR on the Floor
        real = live.Run.ask
        seen = []

        def ask(self, name, value):
            if name == 'clear' or value.get('do') == 'storeRemove':
                seen.append(name)
                if seen.count(name) == 1:
                    return
            real(self, name, value)
        monkeypatch.setattr(live.Run, 'ask', ask)
    landed = []
    monkeypatch.setattr(live, '_landed', lambda pages, before, real=live._landed: landed.append(real(pages, before)) or landed[-1])
    good = live.run(transport, Shown(), area, library, tmp_path / 'New.nam', [tmp_path / 'One.wav'], tmp_path / 'out', 4.0)
    focus_view.set_store_captures(False)
    said = capsys.readouterr().out
    assert good is (not broken and number is not None), said
    assert ('COMMIT' in rig.store.ops()) is (number is not None) and landed == ([{number}] if number else []), said
    assert rig.store.files == {} and not getattr(rig.store, 'region', None) and rig.fake.irs == before
    assert not any(name in said for name in ('Old One', 'Plain', 'New'))


def test_the_slots_number_is_the_blocks_number():
    assert pagestate.PREVIEW_SLOT == 128


def test_the_looks_script_reads_first_and_takes_its_look_back(tmp_path, monkeypatch, capsys):
    """The live look and the tool's `scenes` are stand-ins."""
    import floor_live_doubles as doubles
    import floor_send
    from hxhost.area_looks import LooksArea
    from hxhost.floorlooks import FloorLooks
    from hxhost.looksguard import LooksGuard
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / 'live'))
    import looks1
    rig = Rig(tmp_path)
    rig.end()
    transport = rig.fake.transport(FAST)
    library, choices = open_library(tmp_path / 'live'), Choices(tmp_path / 'l')
    library.folder.mkdir(parents=True, exist_ok=True)
    looks = FloorLooks(transport, doubles.Pipe(), library, choices, LooksGuard(tmp_path / 'l'))
    looks.record.write_text('{"scenes": ["studio", "dusk"]}')
    view = {'phase': 'ready', 'saving': False, 'draft': False}

    def changed():
        draft = choices.settings.get('presetLookDraft')
        view['draft'] = bool(draft)
        floor_send.note_draft(library.folder, 'a-b' if draft else None)

    def scenes():
        shown = {'0': 'studio'} if view['draft'] else {}
        return {'event': 'scenes', 'card': {}, 'ram': shown, 'differ': list(shown), 'blocks': {'card': None}}
    monkeypatch.setattr(looks, '_scenes', scenes)
    monkeypatch.setattr(looks.live, 'view', lambda: dict(view))
    monkeypatch.setattr(looks.live, 'changed', changed)
    area = LibraryArea(FloorJobs(transport), library, Models(), choices, tmp_path / 'l', looks)
    shown = Shown()
    shown._catalog = {**shown._catalog, 'scenes': {'studio': {}, 'dusk': {}}, 'pictures': {}}
    good = looks1.run(transport, shown, area, LooksArea(choices, changed), True, wait=3)
    said = capsys.readouterr().out
    assert good and 'the screen has it' in said and not view['draft'], said


# -- Lite captures from IR slots into the store
def test_lites_move_from_ir_slots_into_the_store(rigs):
    rig = rigs(irs={4: ('Old One', CAPTURE), 6: ('Room Two', b'\1' * 8192), 8: ('Old Two', payload(seed=2))}, lite=True)
    rig.known()

    def moving(state):
        return rig.until(lambda: (m := (rig.last('library') or {}).get('liteMigration')) and m['state'] == state and m)

    def ask(what):
        rig.ask('library', {'do': 'liteMigration', 'value': what})
    assert sorted(rig.until(lambda: rig.last('library')['liteMigration']['pending'])) == [5, 9]
    rig.area._slots._read.clear()                       # (as after a restart: known by their hashes only)
    ask('move')                                         # not before a Review
    ask('review')
    assert [u['slot'] for u in moving('review')['unread']] == [5, 9] and not rig.store.files
    ask('check')
    rig.until(lambda: rig.last('library')['liteMigration']['sends'] == 2)
    assert not rig.store.files
    ask('move')
    done = moving('done')
    assert done['clear'] == [5, 9] and sorted(rig.store.files) == [5, 9] and rig.store.armed == 0
    assert sorted(rig.fake.irs) == [0, 4, 6, 8]         # the slots are emptied by `clear` only
    rig.ask('clear', {'slots': [5, 9]})
    rig.until(lambda: sorted(rig.fake.irs) == [0, 6])


def test_a_slot_check_that_fails_plans_nothing(rigs):
    rig = rigs(irs={4: ('Old One', CAPTURE)}, lite=True)
    rig.listed()
    rig.until(lambda: rig.last('library')['liteMigration']['pending'])
    rig.area._slots._read.clear()
    rig.fake.irs[4], rig.fake.ir_samples[4] = ('Other', irfile.digest(b'\2' * 8192)), b'\2' * 8192
    rig.ask('library', {'do': 'liteMigration', 'value': 'check'})
    found = rig.until(lambda: (m := rig.last('library')['liteMigration'])['error'] and m)
    assert found['state'] == 'review' and not found['sends'] and not rig.store.files


def test_the_menu_reads_every_slot_again(rigs):
    rig = rigs(irs={4: ('Old One', CAPTURE), 6: ('Room Two', b'\1' * 8192)})
    rig.listed()

    def reads():
        return len([1 for _, cmd, _ in rig.fake.requests if cmd == Lib.IR_SAMPLES])
    before = reads()
    rig.ask('menu', 'checkSlots')
    rig.until(lambda: reads() == 2 * before)
    rig.until(lambda: not rig.area._slots.unread(rig.session.view.irs))


def test_without_a_store_the_looks_go_by_what_the_slots_hold(rigs):
    """A capture's picture goes to its IR slot, a plain IR's slot loses one, and a slot that is not read keeps its own."""
    import floor_send
    rig = rigs(irs={4: ('Old One', CAPTURE), 6: ('Room Two', b'\1' * 8192), 127: ('Tried', payload(seed=2))}, store=False)
    content, looks = floor_lite_store.content_id(CAPTURE), rig.area._looks
    known = [[1, 'Room', None], [5, 'Old One', content], [7, 'Room Two', None]]
    rig.until(lambda: looks.memory().slots() == known)
    rig.library.payload_metadata = lambda: {content: {'id': 'x', 'name': 'Old One', 'icon': 'brit_gold_head', 'gear': 'amp'}}
    slots = floor_send.store_contents(rig.library, looks.memory(), rig.choices.settings)['nam']['slots']
    assert slots.keys() == {'1', '5', '7'} and slots['1'] is slots['7'] is None and 'brit_gold_head' in slots['5']['picture']
    rig.fake.lose_link(away=60)                         # (the look of a Floor that is off stays the same)
    rig.until(lambda: not rig.session.view.connected)
    assert looks.memory().slots() == known
    rig.fake.irs[6] = ('Room Two', b'\7' * 16)          # (it cannot be read as what the list says)
    rig.fake._away_until = 0
    rig.until(lambda: rig.session.view.connected and looks.memory().slots() == known[:2])


def test_the_menu_finds_what_came_into_a_slot_unsaid(rigs):
    """Every slot is read, not only those the editor knew of."""
    rig = rigs(irs={4: ('Room One', b'\2' * 8192), 6: ('Room Two', b'\1' * 8192)})
    rig.listed()
    rig.until(lambda: not rig.area._slots.unread(rig.session.view.irs))
    new = b'\3' * 8192
    del rig.fake.irs[6]
    rig.fake.irs[9], rig.fake.ir_samples[9] = ('Room Three', irfile.digest(new)), new
    rig.ask('menu', 'checkSlots')
    rig.until(lambda: [ir.index for ir in rig.session.view.irs] == [0, 4, 9])
    rig.until(lambda: not rig.area._slots.unread(rig.session.view.irs))


# -- a capture of the library on the selected block (captureput.py)


def putter(rig):
    said, asked = [], []
    put = CapturePut(rig.area, asked.append)
    put.say = said.append
    rig.until(lambda: rig.area.floor()[0] is not None)
    return put, said, asked


def select(rig, grid):
    rig.session.ask(lambda: rig.session.select(grid))
    rig.until(lambda: rig.session.view.selected == grid)


def test_a_capture_goes_into_a_free_ir_slot_and_onto_the_selected_block(rigs, monkeypatch):
    monkeypatch.setattr(floor_lite_store, 'payload_from_file', lambda path, variant: payload(seed=9))
    rig = rigs(presets={(0, 0): preset((10, 1), (380, 3))}, irs={0: ('Room', b'\1' * 8192)}, store=False)
    identity = add(rig.library, 1)
    rig.until(lambda: (rig.last('state') or {}).get('preset') and not rig.area._slots.unread(rig.session.view.irs))
    put, said, asked = putter(rig)
    select(rig, 1)
    assert put.status()['can_install'] is False and put.status()['why']['install'].startswith('Select a NAM A2 Lite')
    put.asks['load'](identity)
    assert said[-1].startswith('Select a NAM') and 1 not in rig.fake.irs
    select(rig, 2)
    assert put.status()['can_install'] is True
    put.asks['load'](identity)
    rig.until(lambda: asked)
    assert rig.fake.ir_samples[1] == payload(seed=9) and (asked[0]['slot'], asked[0]['engine']) == (2, 'HD2_AmpNAMLite')
    put.asks['load'](identity)                          # (it is there: only the block is changed)
    rig.until(lambda: len(asked) == 2)
    assert len(rig.fake.irs) == 2 and asked[1] == asked[0]
    put.asks['useVersion'](identity, 'light16')
    assert 'does not hold it yet' in said[-1] and len(asked) == 2


def test_captures_for_ir_slots_wait_for_the_sends_and_go_on_the_block_that_was_meant(rigs, monkeypatch):
    monkeypatch.setattr(floor_lite_store, 'payload_from_file', lambda path, variant: payload(seed=int(Path(path).stem[:2], 16)))
    rig = rigs(presets={(0, 0): preset((380, 3), (380, 4))})
    ids = [add(rig.library, n) for n in range(1, 5)]
    drawn(rig, ids)
    there = len(rig.fake.irs)
    put, said, asked = putter(rig)
    select(rig, 1)
    rig.fake.takes[0x13] = 0.05
    rig.ask('library', {'do': 'storeSend', 'id': ids[0]})
    rig.until(lambda: rig.area._sends.busy)
    put.asks['load'](ids[1])
    assert said[-1].startswith('Waiting') and len(rig.fake.irs) == there
    rig.until(lambda: asked, 60)
    assert rig.store.files and len(rig.fake.irs) == there + 1
    rig.ask('library', {'do': 'storeSend', 'id': ids[2]})
    rig.until(lambda: rig.area._sends.busy)
    put.asks['load'](ids[3])
    select(rig, 2)
    rig.until(lambda: 'Another block is selected now' in said[-1], 60)
    assert len(rig.fake.irs) == there + 2 and len(asked) == 1


def test_a_version_in_the_store_is_put_on_the_block_by_its_number(rigs):
    rig = rigs(presets={(0, 0): preset((380, 1))}, lite=True)
    rig.listed()
    put, said, asked = putter(rig)
    select(rig, 1)
    rig.library.floor_record = lambda key: {'state': 'on-floor', 'idx': 7} if key.startswith('one') else {'state': 'pending'}
    put.asks['useVersion']('one', 'original')
    rig.until(lambda: asked)
    assert (asked[0]['slot'], asked[0]['engine']) == (7, 'HD2_AmpNAMLite')
    put.asks['load']('one')
    assert 'keeps captures in its store' in said[-1]
    put.asks['use']('two')
    assert 'does not hold it yet' in said[-1] and len(asked) == 1


# -- IRs moved to another slot


def three_irs(rigs):
    rig = rigs(irs={n: (name, irfile.ir_from_wav(wav([1000 + n, 5]))) for n, name in enumerate(('Room', 'Hall', 'Box'))})
    rig.listed()
    return rig, {n: (rig.fake.irs[n], rig.fake.ir_samples[n]) for n in range(3)}


def held(rig):
    return {n: (rig.fake.irs[n], rig.fake.ir_samples[n]) for n in rig.fake.irs}


def test_an_ir_is_moved_to_a_free_slot_or_changes_places(rigs):
    rig, was = three_irs(rigs)
    rig.ask('irMove', {'slot': 1, 'name': 'Room', 'to': 50, 'over': None})
    rig.until(lambda: any('is in slot 50' in text for text in rig.notices()))
    assert held(rig) == {49: was[0], 1: was[1], 2: was[2]}
    rig.ask('irMove', {'slot': 2, 'name': 'Hall', 'to': 3, 'over': 'Box'})
    rig.until(lambda: any('is in slot 3' in text for text in rig.notices()))
    assert held(rig) == {49: was[0], 1: was[2], 2: was[1]}
    rig.until(lambda: {i['slot']: i['name'] for i in rig.last('state')['irs']} == {50: 'Room', 2: 'Box', 3: 'Hall'})


@pytest.mark.parametrize('value', [
    {'slot': 1, 'name': 'Other', 'to': 50, 'over': None}, {'slot': 1, 'name': 'Room', 'to': 2, 'over': None}, {'slot': 1, 'name': 'Room', 'to': 2, 'over': 'Box'},
    {'slot': 1, 'name': 'Room', 'to': 60, 'over': 'Hall'}, {'slot': 1, 'name': 'Room', 'to': 128, 'over': None}, {'slot': 1, 'name': 'Room', 'to': 0, 'over': None},
    {'slot': 1, 'name': 'Room', 'to': 1, 'over': 'Room'}, {'slot': 9, 'name': 'Room', 'to': 10, 'over': None}, {'slot': True, 'name': 'Room', 'to': '2', 'over': None}, 3])
def test_a_move_of_an_ir_that_is_not_what_was_seen_changes_nothing(rigs, value):
    rig, was = three_irs(rigs)
    rig.ask('irMove', value)
    rig.until(lambda: rig.notices())
    assert held(rig) == was


@pytest.mark.parametrize('command, nth', [(Lib.IR_CLEAR, 1), (Lib.IR_WRITE, 1), (Lib.IR_CLEAR, 2), (Lib.IR_WRITE, 2)])
def test_two_irs_that_could_not_change_places_are_put_back(rigs, command, nth):
    rig, was = three_irs(rigs)
    client, name = rig.session.client, {Lib.IR_CLEAR: 'clear_ir', Lib.IR_WRITE: 'write_ir'}[command]
    real, count = getattr(client, name), []

    def once(*args):
        count.append(args)
        if len(count) == nth:
            rig.fake.refuse(command)
        real(*args)
    setattr(client, name, once)
    rig.ask('irMove', {'slot': 1, 'name': 'Room', 'to': 2, 'over': 'Hall'})
    rig.until(lambda: any('as they were' in text for text in rig.notices()))
    assert held(rig) == was and len(list((rig.area._data / 'kept-irs').glob('*/*.wav'))) == 2


def answer(rig, button, count=1):
    asks = rig.until(lambda: len(found := [line for line in list(rig.lines) if line['type'] == 'ask']) >= count and found)
    rig.ask('chosen', {'kind': 'answer', 'id': asks[-1]['id'], 'button': button})
    return asks[-1]


def wavs(folder, *names):
    for n, name in enumerate(names):
        (folder / f'{name}.wav').write_bytes(wav([500 + n, 7]))
    return [str(folder / f'{name}.wav') for name in names]


def test_a_library_that_cannot_be_read_is_told_in_this_programs_words(rigs):
    rig = rigs()
    rig.listed()
    rig.library.folder.mkdir(parents=True, exist_ok=True)
    (rig.library.folder / 'catalog.json').write_text('{bad')
    rig.area._draw()
    problem = rig.until(lambda: rig.last('library')['problem'])
    assert problem['folder'] == str(rig.library.folder) and 'trace.log' not in problem['text'] and 'Help > Open Log Folder' in problem['text']


def test_a_question_of_the_live_look_leaves_an_open_one_open(rigs, tmp_path):
    rig, _ = three_irs(rigs)
    rig.known()
    asks = lambda: [line for line in list(rig.lines) if line['type'] == 'ask']      # noqa: E731
    rig.ask('chosen', {'kind': 'irsInto', 'paths': wavs(tmp_path, 'New'), 'slot': 3})
    rig.until(asks)
    rig.area._looks.ask(frozenset({('fresh',)}))
    rig.until(lambda: len(asks()) == 2)
    rig.ask('chosen', {'kind': 'answer', 'id': asks()[0]['id'], 'button': 0})
    rig.until(lambda: any('1 IR put into slot 3' in text for text in rig.notices()))
    begun, rig.area._art._go = [], lambda *what: begun.append(what)
    for _ in range(2):                                  # (it counts once)
        rig.ask('chosen', {'kind': 'answer', 'id': asks()[1]['id'], 'button': 0})
    rig.until(lambda: rig.notices()[-1] == area_library.ASK_AGAIN)
    assert begun == [('apply', frozenset({('fresh',)}))] and not rig.area._questions


def test_a_yes_about_slots_seen_before_the_link_was_lost_does_nothing_and_says_so(rigs, tmp_path):
    rig, was = three_irs(rigs)
    rig.known()
    rig.ask('chosen', {'kind': 'irsInto', 'paths': wavs(tmp_path, 'New'), 'slot': 3})
    question = rig.until(lambda: [line for line in list(rig.lines) if line['type'] == 'ask'])[0]
    rig.fake.lose_link(away=60)
    rig.until(lambda: not rig.session.view.connected)
    rig.fake.come_back()
    rig.until(lambda: rig.session.view.connected)
    before = len(rig.notices())
    rig.ask('chosen', {'kind': 'answer', 'id': question['id'], 'button': 0})
    rig.until(lambda: area_library.ASK_AGAIN in rig.notices()[before:])
    assert held(rig) == was and not rig.area._questions
    before = len(rig.notices())
    rig.ask('chosen', {'kind': 'answer', 'id': 'irs:of-another-start', 'button': 1})       # (a no is one all the same)
    time.sleep(0.1)
    assert rig.notices()[before:] == []


def test_irs_are_imported_to_the_slot_that_is_picked(rigs, tmp_path):
    rig, was = three_irs(rigs)
    rig.known()
    paths = wavs(tmp_path, 'New A', 'New B')
    rig.ask('chosen', {'kind': 'irsInto', 'paths': paths, 'slot': 3})
    asked = answer(rig, 1)                              # (Keep)
    assert asked['buttons'] == ['Replace', 'Keep'] and '3: \u201cBox\u201d, and \u201cNew A\u201d comes there' in asked['detail'] and 'Hall' not in asked['detail']
    assert 'No stored preset uses it.' in asked['text'] and held(rig) == was
    rig.ask('chosen', {'kind': 'irsInto', 'paths': paths, 'slot': 3})
    answer(rig, 0, 2)
    rig.until(lambda: any('2 IRs put into slots 3, 4' in text for text in rig.notices()))
    now = held(rig)
    assert (now[0], now[1], now[2][0][0], now[3][0][0]) == (was[0], was[1], 'New A', 'New B') and now[2][1] == irfile.ir_from_wav(Path(paths[0]).read_bytes())
    assert [path.name for path in (rig.area._data / 'kept-irs').glob('*/*.wav')] == ['Box.wav']
    rig.ask('chosen', {'kind': 'irsInto', 'paths': paths[:1], 'slot': 9})      # (an empty one: no question)
    rig.until(lambda: any('1 IR put into slot 9' in text for text in rig.notices()))
    for slot in (127, 128, 0):
        before = len(rig.notices())
        rig.ask('chosen', {'kind': 'irsInto', 'paths': paths, 'slot': slot})
        rig.until(lambda: any('Slot 128 is kept free' in text for text in rig.notices()[before:]))


def test_irs_are_copied_to_other_slots(rigs):
    rig, was = three_irs(rigs)
    rig.known()
    rig.ask('irCopy', {'from': [[1, 'Room'], [2, 'Hall']], 'to': 50})
    rig.until(lambda: any('2 IRs put into slots 50, 51' in text for text in rig.notices()))
    assert held(rig) == {**was, 49: was[0], 50: was[1]}
    rig.ask('irCopy', {'from': [[1, 'Room']], 'to': 3})
    answer(rig, 0)
    rig.until(lambda: any('1 IR put into slot 3' in text for text in rig.notices()))
    assert held(rig)[2] == was[0]
    before = held(rig)
    rig.ask('irCopy', {'from': [[1, 'Other']], 'to': 60})
    rig.until(lambda: any('something else now' in text for text in rig.notices()))
    assert held(rig) == before


def test_an_ir_is_not_replaced_when_it_changed_behind_the_question_and_is_put_back_when_the_floor_refuses(rigs, tmp_path):
    rig, was = three_irs(rigs)
    rig.known()
    path = wavs(tmp_path, 'New')
    rig.ask('chosen', {'kind': 'irsInto', 'paths': path, 'slot': 3})
    rig.until(lambda: [line for line in list(rig.lines) if line['type'] == 'ask'])
    rig.fake.irs[2], rig.fake.ir_samples[2] = rig.fake.irs[1], rig.fake.ir_samples[1]
    answer(rig, 0)
    rig.until(lambda: any('it holds something else now' in text for text in rig.notices()))
    assert held(rig)[2] == was[1]
    real, count = rig.session.client.write_ir, []

    def once(*args):
        count.append(args)
        if len(count) == 1:
            rig.fake.refuse(Lib.IR_WRITE)
        real(*args)
    rig.session.client.write_ir = once
    rig.listed()
    rig.ask('chosen', {'kind': 'irsInto', 'paths': path, 'slot': 2})
    answer(rig, 0, 2)
    rig.until(lambda: any('the old one is there again' in text for text in rig.notices()))
    assert held(rig)[1] == was[1]


def test_an_ir_the_loaded_preset_plays_is_not_replaced_and_the_users_of_another_are_named(rigs, tmp_path):
    room, hall = (irfile.ir_from_wav(wav([n, 5])) for n in (1000, 1001))
    rig = rigs(presets={(0, 0): preset((IR, 1)), (0, 1): preset((IR, 2))}, irs={0: ('Room', room), 1: ('Hall', hall)})
    rig.known()
    path = wavs(tmp_path, 'New')
    rig.ask('chosen', {'kind': 'irsInto', 'paths': path, 'slot': 1})
    rig.until(lambda: any('The loaded preset uses that IR' in text for text in rig.notices()))
    rig.ask('chosen', {'kind': 'irsInto', 'paths': path, 'slot': 2})
    asked = answer(rig, 1)
    assert '1 preset uses it.' in asked['text'] and '001 Preset 1: slot 2' in asked['detail']


def test_several_irs_are_cleared_and_the_answer_is_said_when_asked_for(rigs):
    rig, was = three_irs(rigs)
    rig.known()
    rig.ask('irClear', {'slots': [1, 3]})
    rig.until(lambda: any('2 IRs' in text for text in rig.notices()))
    assert held(rig) == {1: was[1]}
    rig.ask('irClear', {'slots': [77]})
    rig.until(lambda: any(text.startswith('Nothing was cleared') for text in rig.notices()))


def test_a_slot_that_is_not_read_yet_is_not_moved(rigs):
    """It can hold a capture, which presets play by the slot's number."""
    rig, was = three_irs(rigs)
    rig.area._slots.forget()
    rig.ask('irMove', {'slot': 1, 'name': 'Room', 'to': 50, 'over': None})
    rig.until(lambda: any('not read yet' in text for text in rig.notices()))
    assert held(rig) == was


# -- IR files that are ours, bad, or on the Floor already


@pytest.fixture
def file_jobs(rigs, tmp_path, monkeypatch):
    """A rig whose IR imports are file jobs, on a Floor that takes a while for each; stop() is the File menu's, menu() what it was told."""
    monkeypatch.setattr(area_library, 'FAR', 0.1)
    rig = rigs(irs={0: ('Room', bytes(8192))})
    files = FilesArea(rig.jobs, None, None, tmp_path / 'data', None)
    told = []
    files.send, files.say = told.append, rig.pages.say
    rig.area.file_job, write = files.beside, rig.session.client.write_ir
    monkeypatch.setattr(rig.session.client, 'write_ir', lambda *given: (time.sleep(0.08), write(*given)))
    rig.known()
    rig.stop, rig.menu = lambda: files.own['filesStop']('workbench', None), lambda: [line['running'] for line in told]
    return rig


@pytest.mark.parametrize('chosen, first, words', [
    ({'kind': 'irs'}, 1, ' of 12 IRs put on the Floor. Stopped: the other {} were not begun.'),
    ({'kind': 'irsInto', 'slot': 5}, 4, ' of 12 IRs put on the Floor. Stopped: from slot {} on nothing was changed.')])
def test_an_import_of_irs_says_how_far_it_is_lists_what_arrived_and_stops_between_two(file_jobs, tmp_path, chosen, first, words):
    rig = file_jobs
    rig.ask('chosen', {**chosen, 'paths': wavs(tmp_path, *(f'New {n:02d}' for n in range(12)))})
    rig.until(lambda: [text for text in rig.notices() if text.endswith(' of 12 IRs\u2026')][1:])
    rig.until(lambda: any(ir['name'] == 'New 00' for ir in rig.last('state')['irs']))
    assert rig.menu() == [True]
    rig.stop()
    said = rig.until(lambda: next((text for text in rig.notices() if 'Stopped' in text), None))
    done = len(rig.fake.irs) - 1
    assert 0 < done < 12 and said == f"{done}{words.format(12 - done if 'other' in words else 5 + done)}"
    assert sorted(rig.fake.irs) == [0, *range(first, first + done)]
    rig.until(lambda: rig.menu() == [True, False] and len(rig.last('state')['irs']) == done + 1)
    rig.ask('chosen', {'kind': 'irs', 'paths': wavs(tmp_path, 'After')})        # (the stop was for that one only)
    rig.until(lambda: rig.notices()[-1].endswith(f'There already: New 00 (slot {first + 1}).'))


LOUD = irfile.ir_from_wav(wav([0.5] * 3000, 32, tag=3))    # (it does not end in silence of its own)


def test_an_exported_ir_goes_in_again_with_its_hash_and_name(rigs, tmp_path):
    rig = rigs(irs={0: ('A/B', LOUD), 1: ('Hall', bytes(8192))})
    rig.known()
    rig.ask('chosen', {'kind': 'irExport', 'slots': [1], 'paths': [str(tmp_path)]})
    rig.until(lambda: any('exported' in text for text in rig.notices()))
    was = rig.fake.irs.pop(0)
    rig.area.list_irs()
    rig.ask('chosen', {'kind': 'irs', 'paths': [str(tmp_path / 'A_B.wav')]})
    rig.until(lambda: rig.fake.irs.get(0) == was)
    rig.ask('chosen', {'kind': 'irsInto', 'paths': [str(tmp_path / 'A_B.wav')], 'slot': 9})
    rig.until(lambda: rig.fake.irs.get(8) == was)


def test_a_replaced_ir_comes_back_from_its_kept_file(rigs, tmp_path):
    rig = rigs(irs={0: ('Room', bytes(8192)), 1: ('Hall', LOUD)})
    rig.known()
    was = held(rig)
    rig.ask('chosen', {'kind': 'irsInto', 'paths': wavs(tmp_path, 'New'), 'slot': 2})
    answer(rig, 0)
    rig.until(lambda: any('put into slot 2' in text for text in rig.notices()))
    [kept] = (rig.area._data / 'kept-irs').glob('*/*.wav')
    rig.known()
    rig.ask('chosen', {'kind': 'irsInto', 'paths': [str(kept)], 'slot': 2})
    answer(rig, 0, 2)
    rig.until(lambda: held(rig) == was)


def test_a_bad_file_is_left_out_and_an_ir_that_is_there_is_not_put_twice(rigs, tmp_path):
    rig = rigs()
    rig.listed()
    paths = wavs(tmp_path, 'A', 'C')
    (tmp_path / 'B.wav').write_bytes(b'no wav')
    paths.insert(1, str(tmp_path / 'B.wav'))
    rig.ask('chosen', {'kind': 'irs', 'paths': paths})
    assert rig.until(rig.notices) == ['2 of 3 IRs put on the Floor. Left out: B.wav (not a WAV file).']
    assert [name for name, _ in rig.fake.irs.values()] == ['Room', 'A', 'C']
    paths += wavs(tmp_path / '.', 'A', 'C', 'D')[2:]
    rig.ask('chosen', {'kind': 'irs', 'paths': paths})
    said = rig.until(lambda: rig.notices()[1:])
    assert said == ['1 of 4 IRs put on the Floor. Left out: B.wav (not a WAV file). There already: A (slot 2), C (slot 3).']
    assert [name for name, _ in rig.fake.irs.values()] == ['Room', 'A', 'C', 'D']
    rig.known()
    rig.ask('chosen', {'kind': 'irsInto', 'paths': paths[:1], 'slot': 9})      # (asked for: a second slot)
    rig.until(lambda: rig.fake.irs.get(8) == rig.fake.irs[1])


def test_an_import_that_the_floor_ends_names_the_slot_as_the_page_does(rigs, tmp_path):
    rig = rigs()
    rig.known()
    rig.fake.refuse(Lib.IR_WRITE)
    rig.ask('chosen', {'kind': 'irs', 'paths': wavs(tmp_path, 'A', 'B')})
    assert rig.until(rig.notices)[0].startswith('0 of 2 IRs put on the Floor. Slot 2 (A): ')


def test_a_bad_file_for_a_slot_is_no_fault_of_the_floor(rigs, tmp_path):
    rig = rigs()
    rig.known()
    good = wavs(tmp_path, 'A')
    (tmp_path / 'B.wav').write_bytes(b'')
    rig.ask('chosen', {'kind': 'irsInto', 'paths': [*good, str(tmp_path / 'B.wav')], 'slot': 9})
    assert rig.until(rig.notices) == ['Nothing was put on the Floor. Not to be used: B.wav (not a WAV file).'] and sorted(rig.fake.irs) == [0]


def test_a_slot_is_named_once_when_it_was_filled_meanwhile(rigs, tmp_path):
    rig, _ = three_irs(rigs)
    rig.known()
    real = rig.session.client.write_ir

    def filled(slot, name, samples, check):
        rig.fake.irs[slot], rig.fake.ir_samples[slot] = ('Theirs', irfile.digest(LOUD)), LOUD
        real(slot, name, samples, check)
    rig.session.client.write_ir = filled
    rig.ask('chosen', {'kind': 'irsInto', 'paths': wavs(tmp_path, 'A'), 'slot': 9})
    assert rig.until(rig.notices) == ['0 of 1 IR put on the Floor. Slot 9 is used.']


@pytest.mark.parametrize('kind', ['irExport', 'dragIr'])
def test_an_export_of_irs_that_is_cut_off_says_how_many_files_there_are(rigs, tmp_path, kind):
    rig, _ = three_irs(rigs)
    rig.fake.irs[1] = ('Hall', b'0' * 33)
    rig.ask('chosen', {'kind': kind, 'id': 'drag:1', 'slots': [1, 2, 3], 'paths': [str(tmp_path)]})
    [said] = rig.until(rig.notices)
    assert said.startswith(f'1 of 3 IRs exported to {tmp_path.name}. Slot 2: the samples') and len(list(tmp_path.glob('*.wav'))) == 1

@pytest.mark.parametrize('first, move, early', [(['original', 'full'], None, False), (['original', 'full'], 9, False),
                                                (['original', 'full'], None, True), (['full'], None, True)])
def test_a_further_send_taken_back_leaves_the_one_in_hand(rigs, amp_files, impatient, monkeypatch, first, move, early):
    rig = rigs(amps=True)
    identity = add(rig.library, 1)
    give(rig.library, identity, 'light16', gear='amp')
    drawn(rig, [identity])
    number, before = move or 5, 0
    if move:
        rig.ask('library', {'do': 'ampSend', 'id': identity, 'value': {'num': 5, 'variants': first, 'replace': False}})
        rig.until(lambda: len(dones(rig, 'ampDone')) == 1)
        before = 1
    puts = rig.store.ops().count('PUT')
    go = held_presets(rig, monkeypatch) if early else None
    rig.fake.takes[0x13] = 0.05
    ask = {'do': 'ampMove', 'value': {'num': 9, 'replace': False}} if move else \
        {'do': 'ampSend', 'value': {'num': 5, 'variants': first, 'replace': False}}
    rig.ask('library', {**ask, 'id': identity})
    if go is None:
        rig.until(lambda: rig.store.ops().count('PUT') > puts)
    else:
        rig.until(lambda: rig.last('library')['amps']['rows'][identity]['num'] == 5)
    rig.ask('library', {'do': 'ampSend', 'id': identity, 'value': {'num': number, 'variants': ['light16'], 'replace': False}})
    rig.until(lambda: rig.last('library')['amps']['rows'][identity].get('takeBack') == number)
    if go is not None:                                  # (its presets were still read when the further one was asked for)
        go.set()
        rig.until(lambda: rig.store.ops().count('PUT') > puts)
    rig.ask('library', {'do': 'ampCancel', 'id': identity})
    rig.until(lambda: len(dones(rig, 'ampDone')) == before + 2, 60)
    assert [d['ok'] for d in dones(rig, 'ampDone')[before:]] == [False, True], dones(rig, 'ampDone')
    record = rig.library.amp_record(identity)
    assert {n for n, _ in rig.held} == {number} and len(rig.held) == len(first)
    there = {v for v, held in record['versions'].items() if held['state'] == 'on-floor'}
    assert there | set(floor_amps.old_copies(rig.library.entries()[identity], number)) == set(first) and record['num'] == number
    assert not record['todo']


def test_a_further_send_goes_when_its_turn_comes(rigs, amp_files):
    rig = rigs(amps=True)
    identity = add(rig.library, 1)
    give(rig.library, identity, 'light16', gear='amp')
    drawn(rig, [identity])
    rig.fake.takes[0x13] = 0.05
    for versions in (['original', 'full'], ['light16']):
        rig.ask('library', {'do': 'ampSend', 'id': identity, 'value': {'num': 5, 'variants': versions, 'replace': False}})
    rig.until(lambda: len(dones(rig, 'ampDone')) == 2, 60)
    assert all(d['ok'] for d in dones(rig, 'ampDone')), dones(rig, 'ampDone')
    assert {n for n, _ in rig.held} == {5} and len(rig.held) == 3


def test_a_library_read_before_the_session_is_there_tells_nobody_else_yet(tmp_path):
    area = LibraryArea(FloorJobs(None), open_library(tmp_path / 'early'), Models(), Choices(tmp_path / 'e'), tmp_path / 'e')
    area._send, told = lambda *line: None, []
    area._desk.submit(lambda: None).result()            # (its own first drawing is over)
    area.drawn.append(lambda: told.append(area.session))
    area._draw_now()
    assert told == []
    area.session = type('Session', (), {'refresh': lambda self: None})()
    area._draw_now()
    assert told == [area.session]
