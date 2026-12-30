"""A capture of the library heard on the selected block before it is on the Floor, from the page's requests to the Floor; and the
TONE3000 panel beside it, which has the same one preview."""
import threading
import time

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import floor_firmware
import floor_lite_store
import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from hxhost import previewdesk
from hxhost.preview import Preview
from hxhost.floorjobs import JobBusy
from hxhost.irs import IrLibrary
from test_area_library import preset
from test_floor_store_queue import add
from test_lite_store_library import payload
from test_preview import MINE, NAM, floor
from test_tone_preview import one_block, rigs  # noqa: F401  (a fixture)

LITE16 = 516


@pytest.fixture(autouse=True)
def converted(monkeypatch):
    monkeypatch.setattr(floor_lite_store, 'payload_from_file', lambda path, variant: payload(seed=9))


def select(rig, grid):
    rig.session.ask(lambda: rig.session.select(grid))
    rig.until(lambda: rig.session.view.selected == grid)


def opened(rigs, fake=None, **more):  # noqa: F811
    """The library page, a capture in it and the block selected."""
    rig = rigs(fake or one_block(), **more)
    rig.capture = next(iter(rig.library.entries()), None) or add(rig.library, 1)
    rig.ask('levels', {'do': 'open', 'page': 'library'})
    select(rig, 1)
    return rig


def hear(rig):
    rig.until(lambda: rig.status['can_audition'])
    rig.ask('levels', {'do': 'pick', 'arg': rig.capture})
    heard(rig)


def heard(rig):
    rig.until(lambda: rig.status['trial'] == rig.capture and rig.numbers().count(128) == 1 and not rig.status['busy'])


def given_back(rig, held=None):
    rig.until(lambda: not rig.preview.note_there and rig.status['trial'] is None)
    assert 128 not in rig.numbers() and rig.fake.ir_samples.get(127) == held


def test_heard_on_the_selected_block_and_given_back(rigs):  # noqa: F811
    rig = opened(rigs)
    stored = rig.fake.presets[0, 0].blob
    hear(rig)
    assert rig.fake.ir_samples[127] == payload(seed=9) and rig.status['text'] == previewdesk.PLAYING and not rig.status['can_install']
    rig.until(lambda: rig.posts('state')[-1]['state']['previewing'])
    rig.ask('levels', {'do': 'end'})
    given_back(rig)
    rig.until(lambda: rig.status['text'] == previewdesk.ENDED and rig.status['can_install'] and rig.status['can_audition'])
    assert rig.numbers() == [5] and not rig.session.view.undo.can_undo and rig.fake.presets[0, 0].blob == stored


def test_the_players_ir_makes_room_when_he_says_so(rigs):  # noqa: F811
    rig = opened(rigs, one_block(True))
    rig.until(lambda: rig.status['can_audition'])
    rig.ask('levels', {'do': 'pick', 'arg': rig.capture})
    rig.until(lambda: rig.status.get('replace') == [[128, 'Mine']] and not rig.status['busy'])
    assert 'Press Replace it and preview' in rig.status['text'] and rig.fake.ir_samples[127] == MINE and rig.numbers() == [5]
    rig.ask('levels', {'do': 'replace', 'arg': 128})
    heard(rig)
    assert rig.status['replace'] == []
    rig.ask('levels', {'do': 'end'})
    given_back(rig, MINE)
    assert rig.numbers() == [5] and rig.fake.irs[127][0] == 'Mine'


def test_the_question_is_gone_with_the_page(rigs):  # noqa: F811
    rig = opened(rigs, one_block(True))
    rig.until(lambda: rig.status['can_audition'])
    rig.ask('levels', {'do': 'pick', 'arg': rig.capture})
    rig.until(lambda: rig.status.get('replace'))
    rig.ask('levels', {'do': 'close'})
    rig.ask('levels', {'do': 'open', 'page': 'library'})
    rig.until(lambda: rig.status['replace'] == [])
    rig.ask('levels', {'do': 'replace', 'arg': 128})
    rig.ask('levels', {'do': 'end'})
    rig.tone._desk.stop().result(5)
    assert rig.numbers() == [5] and rig.fake.ir_samples[127] == MINE


@pytest.mark.parametrize('leave', [{'do': 'close'}, {'do': 'open', 'page': 'level'}])
def test_leaving_the_library_ends_it(rigs, leave):  # noqa: F811
    rig = opened(rigs)
    hear(rig)
    rig.ask('levels', leave)
    rig.until(lambda: not rig.preview.note_there)
    assert rig.numbers() == [5] and 127 not in rig.fake.irs


def test_a_load_and_a_lost_link(rigs):  # noqa: F811
    rig = opened(rigs)
    hear(rig)
    rig.fake.foot_preset(0, 1)
    given_back(rig)
    assert rig.numbers() == [7] and 'another one now' in rig.status['text']
    select(rig, 1)
    hear(rig)
    rig.fake.lose_link(away=0.3)
    rig.until(lambda: rig.status['trial'] is None and any('connection to the Floor was lost' in m['data']['text'] for m in rig.posts('session')
                                                          if m['kind'] == 'status'))
    given_back(rig)
    assert rig.numbers() == [7]


def test_the_end_of_the_program_and_a_crash(rigs, monkeypatch):  # noqa: F811
    rig = opened(rigs)
    hear(rig)
    rig.end()
    assert rig.numbers() == [5] and 127 not in rig.fake.irs and not rig.preview.note_there
    rig = opened(rigs, rig.fake)
    hear(rig)
    rig.tone._desk.close = lambda: None                 # (the program is gone at once)
    rig.end()
    assert rig.numbers() == [128] and rig.preview.note_there
    monkeypatch.setattr(previewdesk, 'AGAIN', 0.05)
    tries, real = [], Preview._put_back

    def busy(self, note):
        tries.append(note)
        if len(tries) < 3:
            raise JobBusy('Another job is running.')
        return real(self, note)
    monkeypatch.setattr(Preview, '_put_back', busy)
    again = rigs(rig.fake)
    again.until(lambda: any('cut off' in text for text in again.notices()))
    assert again.numbers() == [5] and 127 not in again.fake.irs


def test_nothing_of_it_is_saved(rigs):  # noqa: F811
    rig = opened(rigs)
    stored = rig.fake.presets[0, 0].blob
    hear(rig)
    rig.ask('save')
    rig.until(lambda: any('Stop the preview' in text for text in rig.notices()))
    assert rig.fake.presets[0, 0].blob == stored and rig.numbers() == [128]


def test_only_on_a_block_that_can_play_it(rigs):  # noqa: F811
    fake = floor(False, {(0, 0): preset((10, 1), (LITE16, 3), (NAM, 5))})
    firmware = floor_firmware.from_identity({'fmt': 1, 'ver': 'test', 'feat': [], 'blocks': [[NAM, 2800], [LITE16, 2100]]})
    rig = opened(rigs, fake, says=firmware)
    rig.until(lambda: rig.status['why'].get('install', '').startswith('Select a NAM') and rig.status['why']['audition'] == '')
    assert not rig.status['can_audition']
    select(rig, 2)
    rig.until(lambda: rig.status['can_install'] and rig.status['why']['audition'] == previewdesk.SELECT)
    rig.ask('levels', {'do': 'pick', 'arg': rig.capture})
    rig.until(lambda: rig.status['text'] == previewdesk.SELECT)
    assert not rig.status['can_audition'] and 127 not in rig.fake.irs
    select(rig, 3)
    hear(rig)


def test_a_capture_that_cannot_be_made_ready(rigs, monkeypatch):  # noqa: F811
    def fails(path, variant):
        raise floor_lite_store.LiteStoreError('Unsupported capture')
    monkeypatch.setattr(floor_lite_store, 'payload_from_file', fails)
    rig = opened(rigs)
    rig.until(lambda: rig.status['can_audition'])
    rig.ask('levels', {'do': 'pick', 'arg': rig.capture})
    rig.until(lambda: rig.status['text'] == 'It cannot be heard: Unsupported capture.')
    assert not rig.status['busy'] and rig.numbers() == [5] and 127 not in rig.fake.irs


def test_one_preview_over_both_pages(rigs):  # noqa: F811
    rig = opened(rigs)
    hear(rig)
    rig.pick()                                          # a tone: the library's ends, this one begins
    trial = rig.playing()
    assert rig.status['trial'] is None and rig.fake.ir_samples[127] == payload() and rig.data['target']['own'] == 5
    rig.ask('levels', {'do': 'end'})                    # (not its own)
    rig.ask('levels', {'do': 'pick', 'arg': rig.capture})
    heard(rig)
    rig.until(lambda: rig.data['trial'] is None and not rig.data['preview'])
    assert rig.fake.ir_samples[127] == payload(seed=9)
    rig.ask('tray', {'do': 'end', 'trial': trial})      # (nor this)
    rig.ask('toolClose')
    rig.tone._desk.later(rig.tone._desk.tone, lambda: None).result(5)
    assert rig.numbers() == [128] and rig.status['trial'] == rig.capture
    rig.ask('levels', {'do': 'end'})
    given_back(rig)
    assert rig.numbers() == [5]


def test_the_next_preview_goes_on_however_long_the_last_ones_slot_takes(rigs, monkeypatch):  # noqa: F811
    """The block has its own capture back long before the slot: that is no other preset or block."""
    rig = opened(rigs)
    desk, clear, end, ended = rig.tone._desk, IrLibrary.clear, rig.tone._desk.end, []

    def slowly(*args):
        rig.until(lambda: not desk.preview.lent(rig.session.view.preset))
        time.sleep(0.1)
        return clear(*args)
    monkeypatch.setattr(IrLibrary, 'clear', slowly)
    monkeypatch.setattr(desk, 'end', lambda said, listener=None: (ended.append(said), end(said, listener))[1])
    hear(rig)
    rig.pick()
    rig.playing()
    desk.later(desk.tone, lambda: None).result(5)
    desk.later(desk.tone, lambda: None).result(5)       # (what was seen meanwhile would be in line by now)
    assert ended == [''] and rig.numbers() == [128] and rig.fake.ir_samples[127] == payload()


@pytest.mark.parametrize('kind, area', [('status', 'levels'), ('tone', 'tone')])
def test_a_page_never_keeps_an_older_line_than_the_last(rigs, kind, area):  # noqa: F811
    """The session tells of the block's new number while the preview tells that it plays: whichever thread is held up, that line stays."""
    rig, held = opened(rigs), threading.Event()
    page, preview = getattr(rig, area), rig.preview
    post, begin = page.post, preview.begin

    def late(message, where):
        if not threading.current_thread().name.startswith('previews') and not held.is_set() \
                and rig.numbers() == [128] and message['data'].get('text', message['data'].get('said')) != previewdesk.PLAYING:
            held.set()
            rig.until(lambda: rig.tone._desk.playing is not None)
            time.sleep(0.2)
        post(message, where)
    page.post = late
    preview.begin = lambda *asked: (begin(*asked), held.wait(5))        # (it plays: the other thread is on its way by then)
    if kind == 'status':
        hear(rig)
    else:
        rig.pick()
        rig.playing()
    time.sleep(0.4)
    assert held.is_set() and (rig.status['text'] if kind == 'status' else rig.data['said']) == previewdesk.PLAYING
    assert not rig.status['busy']


def test_closing_the_library_leaves_a_tones_preview(rigs):  # noqa: F811
    rig = opened(rigs)
    rig.pick()
    trial = rig.playing()
    rig.ask('levels', {'do': 'close'})
    rig.ask('levels', {'do': 'open', 'page': 'library'})
    rig.until(lambda: rig.status['trial'] is None)
    rig.tone._desk.later(rig.tone._desk.tone, lambda: None).result(5)
    assert rig.numbers() == [128] and rig.data['trial'] == trial


def test_a_floor_that_plays_its_lites_from_the_store_has_none(rigs):  # noqa: F811
    firmware = floor_firmware.from_identity({'fmt': 1, 'ver': 'test', 'feat': [], 'blocks': [[NAM, 2800]]})
    rig = opened(rigs, says=firmware)
    desk = rig.tone._desk
    desk.fits = lambda firmware: False
    rig.levels.looked()
    rig.until(lambda: 'no preview' in rig.status['why'].get('audition', ''))
    rig.ask('levels', {'do': 'pick', 'arg': rig.capture})
    rig.until(lambda: 'no preview' in rig.status['text'])
    assert 127 not in rig.fake.irs and rig.numbers() == [5]


def test_a_block_whose_number_came_as_a_fraction(rigs):  # noqa: F811
    """A NAM block added here has its number so, until the preset is read back from storage."""
    rig = opened(rigs, floor(False, {(0, 0): preset((NAM, 5.0))}))
    hear(rig)
    rig.ask('levels', {'do': 'end'})
    given_back(rig)
    assert rig.numbers() == [5]
