"""A capture tried on a block and taken back: whatever happens in between, the Floor ends as it began."""
import struct
import time

import editor_doubles  # noqa: F401, I001  (first: it keeps the editor's modules away from the user's folder)
import pytest
from fakefloor import FAST, FakeFloor, PresetBlobs
from fakefloor.floor import StoredPreset
from hxhost import edits, irfile, notices
from hxhost.client import FloorClient
from hxhost.floorjobs import FloorJobs
from hxhost.players import numbers_played
from hxhost.preset import Preset
from hxhost.preview import Preview, PreviewRefused, SlotTaken
from hxhost.protocol import Ed, Lib, Service
from hxhost.session import Pace, Session
from test_area_library import Models, preset

NAM, IR = 380, 41
TONE, MINE, OTHER = (struct.pack('<2048f', *[level] * 2048) for level in (0.5, -0.25, 0.125))
WRITES = {(Service.LIBRARIAN, Lib.IR_CLEAR), (Service.LIBRARIAN, Lib.IR_WRITE), (Service.EDITOR, Ed.SET_VALUE)}


def floor(held=True, presets=None):
    presets = presets or {(0, 0): preset((NAM, 5), (NAM, 6)), (0, 1): preset((NAM, 7))}
    tools = PresetBlobs()
    fake = FakeFloor(tools, {at: StoredPreset(f'P{at[1]}', blob) for at, blob in presets.items()}, tools.blank(preset()))
    if held:
        fake.irs[127], fake.ir_samples[127] = ('Mine', irfile.digest(MINE)), MINE
    return fake


class Desk:
    def __init__(self, fake, folder):
        self.fake, transport = fake, fake.transport(FAST)
        self.said = []
        self.session = Session(FloorClient(transport), lambda view: None, self.said.append, Pace(retry=0.02, settle=0.02, done=0.3, show=0.0))
        self.preview = Preview(lambda: self.session, FloorJobs(transport), folder, NAM.__eq__, self.slots,
                               lambda: None)
        self.session.hooks.no_save.append(self.preview.no_save)
        self.session.start()
        self.until(lambda: self.session.view.connected)

    @staticmethod
    def slots(found):
        return numbers_played(found, Models(), lambda name: name in ('HD2_AmpNAMLite', 'HD2_ImpulseResponse2048'))

    def until(self, true, seconds=4):
        end = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < end, self.said
            time.sleep(0.005)

    def ask(self, do):
        done = []
        self.session.ask(lambda: done.append(do()))
        self.until(lambda: done)
        return done[0]

    def numbers(self):
        return [b.values[0] for b in Preset.decode(self.fake.buffer).blocks() if b.model in (NAM, IR)]


@pytest.fixture
def desks(tmp_path):
    made = []

    def make(fake):
        made.append(Desk(fake, tmp_path))
        return made[-1]
    yield make
    for desk in made:
        desk.session.close()


def whole(fake):
    return dict(fake.irs), dict(fake.ir_samples), {at: (p.name, p.blob) for at, p in fake.presets.items()}, Preset.decode(fake.buffer).blocks()


@pytest.mark.parametrize('held', [True, False])
def test_heard_and_taken_back(desks, tmp_path, held):
    fake = floor(held)
    before, desk = whole(fake), desks(fake)
    at = desk.session.view.undo.at
    desk.preview.begin(1, 'Loud – Tone', TONE, replace_held=held)
    assert desk.numbers() == [128, 6] and fake.ir_samples[127] == TONE and fake.irs[127][0].startswith('Loud - Tone ')
    assert desk.preview.note_there and desk.preview.on and 'Stop the preview' in desk.ask(desk.session.no_save)
    copies = list(tmp_path.glob('kept-irs/*.wav'))
    assert len(copies) == held and (not held or irfile.samples_of(copies[0].read_bytes()) == MINE)
    assert desk.preview.put_back() == '' and whole(fake) == before
    assert not desk.preview.note_there and desk.preview.on is None and desk.ask(desk.session.no_save) == ''
    assert desk.session.view.undo.at == at and not desk.session.view.undo.can_undo


def test_the_echo_of_one_taken_back_that_comes_when_the_next_one_plays(desks):
    """It is ours: the next one plays on, and there is no step of undo."""
    desk = desks(floor(False))
    session, hear, held = desk.session, desk.session.client.on_notice, []
    desk.preview.begin(1, 'One', TONE)
    desk.ask(lambda: None)
    session.client.on_notice = lambda n: held.append(n) if isinstance(n, notices.ValueChanged) else hear(n)
    desk.preview.put_back()
    desk.preview.begin(1, 'Two', OTHER)
    desk.until(lambda: len(held) == 2)
    session.client.on_notice, lent = hear, []
    session.hooks.notice.append(lambda n: lent.append(desk.preview.lent(session.view.preset)))
    for n in held:
        hear(n)
    desk.until(lambda: len(lent) == 2)
    desk.ask(lambda: None)
    assert lent == [[1], [1]] and desk.preview.lent(session.view.preset) == [1] and not session.view.undo.can_undo


def test_the_players_ir_is_asked_about_first(desks, tmp_path):
    fake = floor()
    before, desk = whole(fake), desks(fake)
    with pytest.raises(SlotTaken) as asked:
        desk.preview.begin(1, 'Tone', TONE)
    assert asked.value.name == 'Mine' and whole(fake) == before and not desk.preview.note_there


@pytest.mark.parametrize('after', [False, True])
@pytest.mark.parametrize('nth', range(1, 7))
def test_a_crash_at_any_write_is_put_right_at_the_next_start(desks, tmp_path, nth, after):
    """nth of: clear, write, set the block; set it back, clear, write."""
    fake = floor()
    before, real, count = whole(fake), fake._request, []

    def request(service, body, port):
        from hxhost import wire
        from hxhost.protocol import K
        if (service, wire.unpack(body)[K.CMD]) in WRITES:
            count.append(1)
            if len(count) == nth:
                if after:
                    real(service, body, port)
                fake.lose_link(away=60)
                return
        real(service, body, port)
    fake._request = request
    desk = desks(fake)
    with pytest.raises(PreviewRefused):
        desk.preview.begin(1, 'Tone', TONE, replace_held=True)
        desk.preview.put_back()
    assert len(count) == nth and desk.preview.note_there
    desk.session.close()
    fake._request, fake._away_until = real, 0
    again = desks(fake)
    assert again.preview.put_back() == '' and whole(fake) == before and not again.preview.note_there
    assert again.preview.put_back() == ''


def test_another_preset_loaded_meanwhile_keeps_its_blocks(desks):
    fake = floor()
    desk = desks(fake)
    desk.preview.begin(1, 'Tone', TONE, replace_held=True)
    fake.foot_preset(0, 1)
    assert desk.preview.put_back() == '' and desk.numbers() == [7] and fake.ir_samples[127] == MINE


def test_a_preset_loaded_while_the_put_back_waits_keeps_its_own_128(desks):
    fake = floor(presets={(0, 0): preset((NAM, 5)), (0, 1): preset((NAM, 128))})
    desk = desks(fake)
    desk.preview.begin(1, 'Tone', TONE, replace_held=True)
    client = desk.session.client
    real = client.read_edit_buffer

    def late():                                         # (the reading waits for another job, and the foot is quicker)
        client.read_edit_buffer = real
        fake.foot_preset(0, 1)
        return real()

    def armed(note, put=desk.preview._take_back):
        client.read_edit_buffer = late
        return put(note)
    desk.preview._take_back = armed
    desk.preview.put_back()
    assert desk.numbers() == [128] and not fake.edited and fake.ir_samples[127] == MINE


def test_what_came_into_the_slot_meanwhile_stays(desks):
    fake = floor()
    desk = desks(fake)
    desk.preview.begin(1, 'Tone', TONE, replace_held=True)
    fake.irs[127], fake.ir_samples[127] = ('Other', irfile.digest(OTHER)), OTHER
    assert 'Other' in desk.preview.put_back() and fake.ir_samples[127] == OTHER and not desk.preview.note_there


def test_a_preset_saved_at_the_unit_meanwhile_is_told(desks):
    fake = floor()
    desk = desks(fake)
    desk.preview.begin(1, 'Tone', TONE, replace_held=True)
    fake.presets[0, 0] = StoredPreset('P0', fake.buffer)
    assert 'saved while the preview played' in desk.preview.put_back() and desk.numbers() == [5, 6]


def test_presets_that_play_the_slot_or_choose_it_by_snapshot_are_left_alone(desks):
    for blob, words in ((preset((NAM, 5), (IR, 128)), 'plays IR slot 128'), (preset((NAM, 5), held=9), 'Snapshots or a pedal')):
        fake = floor(presets={(0, 0): blob})
        before, desk = whole(fake), desks(fake)
        with pytest.raises(PreviewRefused, match=words):
            desk.preview.begin(1, 'Tone', TONE, replace_held=True)
        assert whole(fake) == before


def test_no_copy_no_preview(desks, tmp_path):
    fake = floor()
    before, desk = whole(fake), desks(fake)
    (tmp_path / 'kept-irs').write_text('a file where the folder should be')
    with pytest.raises(PreviewRefused):
        desk.preview.begin(1, 'Tone', TONE, replace_held=True)
    assert whole(fake) == before and not desk.preview.note_there


def test_undo_never_leads_back_to_the_preview(desks):
    fake = floor()
    desk = desks(fake)
    desk.ask(lambda: desk.session.set_value(1, 1, 0.25))
    desk.preview.begin(1, 'Tone', TONE, replace_held=True)
    desk.ask(lambda: desk.session.set_value(1, 1, 0.75))
    desk.ask(lambda: desk.session.chain([edits.set_bypass(desk.session.view.preset, 1, False)]))
    desk.preview.put_back()
    for number in (0.75, 0.25, 0.5):
        desk.ask(lambda: desk.session.undo())
        time.sleep(0.1)
        assert desk.numbers() == [5, 6] and Preset.decode(fake.buffer).blocks()[0].values[1] == number


def test_a_number_chosen_or_a_block_cleared_during_the_preview(desks):
    for change in (lambda p: edits.set_value(p, 1, 0, 9), lambda p: edits.clear(p, 1)):
        fake = floor()
        desk = desks(fake)
        desk.preview.begin(1, 'Tone', TONE, replace_held=True)
        desk.ask(lambda: desk.session.edit(change(desk.session.view.preset)))
        left = desk.numbers()
        desk.preview.put_back()
        assert desk.numbers() == left and fake.ir_samples[127] == MINE
        desk.ask(lambda: desk.session.undo())
        time.sleep(0.1)
        assert 128 not in desk.numbers()


def test_a_damaged_note_is_kept_and_told(desks, tmp_path):
    desk = desks(floor())
    (tmp_path / 'preview.json').write_text('{"version": 1}')
    with pytest.raises(PreviewRefused, match='cannot be read'):
        desk.preview.put_back()
    assert list(tmp_path.glob('*.unread')) and desk.preview.put_back() == ''


def test_a_preview_that_cannot_start_is_taken_back(desks):
    fake = floor()
    before, desk = whole(fake), desks(fake)
    fake.refuse(Ed.SET_VALUE)
    with pytest.raises(PreviewRefused, match='did not start'):
        desk.preview.begin(1, 'Tone', TONE, replace_held=True)
    assert whole(fake) == before and not desk.preview.note_there
