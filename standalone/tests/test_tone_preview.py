"""A tone of TONE3000 heard on a block of a Floor without a store for Lites, from the panel's requests to the Floor; the site is a stand-in."""
import json
import queue
import time
from pathlib import Path

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import floor_firmware
import nam_library
import pytest
import tonesite
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from fakefloor import FAST
from hxhost import irfile, previewdesk
from hxhost.area_clip import ClipArea
from hxhost.area_edit import EditArea
from hxhost.area_levels import LevelsArea
from hxhost.area_library import LibraryArea
from hxhost.area_save import SaveArea
from hxhost.area_tone import ToneArea
from hxhost.captureput import CapturePut
from hxhost.choices import Choices
from hxhost.client import FloorClient
from hxhost.floorjobs import FloorJobs, JobBusy
from hxhost.pages import Pages
from hxhost.preset import Preset
from hxhost.preview import Preview
from hxhost.previewdesk import PreviewDesk
from hxhost.session import Pace, Session
from hxhost.shelf import open_library
from test_area_library import Models, Shown, preset
from test_lite_store_library import payload
from test_preview import MINE, NAM, floor

TONE = {'id': 7, 'title': 'Made Up', 'gear': 'amp', 'url': 'https://www.tone3000.com/tones/made-up'}
SITE = 'https://www.tone3000.com/x?redirect_uri=http%3A%2F%2F127.0.0.1%3A5%2Fcallback'


class Rig:
    def __init__(self, fake, folder, firmware):
        self.fake, self.lines, self.picks = fake, [], queue.Queue()
        transport = fake.transport(FAST)
        jobs, data, self.library = FloorJobs(transport), folder / 'data', open_library(folder / 'own')
        shelf = LibraryArea(jobs, self.library, Models(), Choices(data), data)
        self.preview = Preview(lambda: shelf.session, jobs, data, shelf.lite_in_slot, shelf.slots_in, shelf.list_irs)
        edit, desk = EditArea(), PreviewDesk(self.preview, shelf.slot_users)
        self.tone = ToneArea(self.library, shelf.floor, shelf.put, lambda: 't3k_pub_x', desk)
        self.levels = LevelsArea(self.library, lambda: shelf.floor()[0], put=CapturePut(shelf, edit.put_capture, desk))
        shelf.drawn.append(self.levels.looked)
        self.areas = [SaveArea(), ClipArea(edit), self.tone, self.levels, shelf]
        shown = Shown()
        shown.models = Models()
        self.pages = Pages(shown, self.lines.append, self.areas)
        self.session = Session(FloorClient(transport), self.pages.changed, self.pages.say, Pace(retry=0.02, settle=0.02, done=0.3, show=0.0),
                               lambda: firmware)
        self.pages.attach(self.session)
        self.session.start()
        self.pages.handle({'type': 'ready', 'page': 'workbench'})
        self.until(lambda: self.session.view.connected)

    def ask(self, name, value=None):
        self.pages.handle({'type': 'action', 'page': 'workbench', 'name': name, 'value': value})

    def posts(self, kind):
        return [line['message'] for line in list(self.lines) if line['type'] == 'post' and line['message']['type'] == kind]

    @property
    def data(self):
        found = [m['data'] for m in self.posts('session') if m['kind'] == 'tone']
        return found[-1] if found else {'tray': [], 'trial': None, 'said': ''}

    @property
    def status(self):
        """The library page's."""
        found = [m['data'] for m in self.posts('session') if m['kind'] == 'status']
        return found[-1] if found else {'trial': None, 'text': '', 'why': {}, 'can_audition': False}

    def notices(self):
        return [m['text'] for m in self.posts('notice')]

    def until(self, true, seconds=20):
        end = time.monotonic() + seconds
        while not true():
            assert time.monotonic() < end, (self.numbers(), self.notices(), self.data['said'], self.status['text'], self.status['why'])
            time.sleep(0.005)

    def numbers(self):
        return [b.values[0] for b in Preset.decode(self.fake.buffer).blocks() if b.model == NAM]

    def pick(self):
        self.ask('tool', {'name': 'tone'})
        self.picks.put((7, 'token'))

    def playing(self):
        self.until(lambda: self.data['trial'] and self.numbers().count(128) == 1)
        return self.data['trial']

    def back(self, held=MINE):
        self.until(lambda: not self.preview.note_there and self.data['trial'] is None)
        assert 128 not in self.numbers() and self.fake.ir_samples.get(127) == held

    def end(self):
        for area in self.areas:
            area.close()
        self.session.close()


@pytest.fixture
def rigs(tmp_path, monkeypatch):
    made = []

    def select(client, stopped, *, open_browser):
        open_browser(SITE)
        while not stopped.is_set():
            try:
                return made[-1].picks.get(timeout=0.02)
            except queue.Empty:
                continue

    def prepare(model, token, workspace, converter, mode='original'):
        body = payload()
        wav = irfile.wav_from_ir(body, 'x')
        made_wav = Path(workspace, 'Clean 11.wav')
        made_wav.write_bytes(wav)
        (Path(workspace) / 'captures').mkdir()
        (Path(workspace) / 'captures' / 'Clean 11.nam').write_text(json.dumps({'architecture': 'WaveNet', 'weights': [1.0], 'config': {}}))
        return made_wav
    monkeypatch.setattr(tonesite, 'select_tone', select)
    monkeypatch.setattr(tonesite, 'get_tone', lambda id, token: (TONE, [{'id': 11, 'name': 'Clean'}]))
    monkeypatch.setattr(tonesite, 'prepare_model', prepare)
    monkeypatch.setattr(tonesite, 'remember_link', lambda *a: None)
    monkeypatch.setattr(nam_library.Library, 'register_payload', lambda self, identity, path: None)
    monkeypatch.setattr('floor_lite_store.payload_of_wav', lambda raw, name='': irfile.samples_of(raw))
    firmware = floor_firmware.from_identity({'fmt': 1, 'ver': 'test', 'feat': [], 'blocks': [[NAM, 2800]]})
    assert firmware is not None and not floor_firmware.lite_store(firmware)

    def make(fake, says=firmware):
        made.append(Rig(fake, tmp_path, says))
        return made[-1]
    yield make
    for rig in made:
        rig.end()


def one_block(held=False):
    return floor(held, {(0, 0): preset((NAM, 5)), (0, 1): preset((NAM, 7))})


def test_heard_first_and_kept_only_when_asked(rigs):
    rig = rigs(one_block())
    rig.pick()
    trial = rig.playing()
    data = rig.data
    assert data['preview'] and not data['storeBuild'] and not rig.library.entries() and data['free_slots'][0] == 2 and 'lite' not in data['full']
    assert data['target']['own'] == 5 and [c['id'] for c in data['choices']] == ['block0'] and data['tray'][0]['state'] == 'ready'
    rig.until(lambda: rig.posts('state')[-1]['state']['previewing'] and rig.posts('previews')[-1]['previews'][0]['onBlock'])
    rig.ask('tray', {'do': 'keep', 'trial': trial})
    rig.until(lambda: rig.data['tray'][0]['kept'])
    assert len(rig.library.entries()) == 1 and rig.numbers() == [128]
    rig.ask('tray', {'do': 'end', 'trial': trial})
    rig.back(None)
    rig.until(lambda: not rig.posts('state')[-1]['state']['previewing'] and rig.posts('previews')[-1]['previews'] == [])
    rig.until(lambda: 'Preview ended' in rig.data['said'])
    assert rig.numbers() == [5] and not rig.session.view.undo.can_undo
    rig.ask('tray', {'do': 'preview'})
    rig.playing()


def test_the_players_ir_makes_room_when_he_says_so(rigs):
    rig = rigs(one_block(True))
    rig.pick()
    rig.until(lambda: rig.data.get('replace') == [[128, 'Mine']])
    assert 'Press Replace' in rig.data['said'] and rig.fake.ir_samples[127] == MINE and not rig.data['trial']
    rig.ask('tray', {'do': 'replace', 'slot': 128})
    rig.playing()
    rig.ask('toolClose')
    rig.until(lambda: not rig.preview.note_there)
    assert rig.numbers() == [5] and rig.fake.ir_samples[127] == MINE and rig.fake.irs[127][0] == 'Mine'


def test_two_blocks_ask_which_and_the_preview_moves(rigs):
    rig = rigs(floor(False))
    with rig.fake._lock:                                # (the input is selected at the unit)
        rig.fake.selected = 0
        rig.fake._tell_selected()
    rig.until(lambda: rig.session.view.selected == 0)
    rig.pick()
    rig.until(lambda: rig.data.get('ask') and 'Which block' in rig.data['said'])
    rig.ask('tray', {'do': 'target', 'dsp': 0, 'id': 'block1'})
    rig.until(lambda: rig.numbers() == [5, 128] and rig.data['trial'])
    rig.ask('tray', {'do': 'target', 'dsp': 0, 'id': 'block0'})
    rig.until(lambda: rig.numbers() == [128, 6] and rig.data['trial'])


def test_loaded_on_the_floor_for_good(rigs):
    rig = rigs(one_block(True))
    rig.pick()
    rig.until(lambda: rig.data.get('replace'))
    rig.ask('tray', {'do': 'replace', 'slot': 128})
    trial = rig.playing()
    rig.ask('tray', {'do': 'save', 'trial': trial, 'slot': 2})
    rig.until(lambda: rig.numbers() == [2] and rig.data['tray'][0]['state'] == 'floor')
    rig.back()
    assert rig.fake.ir_samples[1] == payload() and rig.fake.irs[1][0] == 'Clean 11' and len(rig.library.entries()) == 1
    rig.until(lambda: rig.session.view.undo.can_undo)
    rig.ask('undo')
    rig.until(lambda: rig.numbers() == [5])


def test_a_load_a_lost_link_and_the_end_of_the_program(rigs):
    rig = rigs(one_block())
    rig.pick()
    rig.playing()
    rig.fake.foot_preset(0, 1)
    rig.back(None)
    assert rig.numbers() == [7]
    rig.ask('tray', {'do': 'preview'})
    rig.playing()
    rig.fake.lose_link(away=0.3)
    rig.until(lambda: 'connection to the Floor was lost' in rig.data['said'])
    rig.back(None)
    assert rig.numbers() == [7]
    rig.ask('tray', {'do': 'preview'})
    rig.playing()
    rig.end()
    assert rig.numbers() == [7] and 127 not in rig.fake.irs and not rig.preview.note_there


def test_after_a_crash_the_next_start_puts_it_right(rigs):
    rig = rigs(one_block())
    rig.pick()
    rig.playing()
    rig.tone._desk.close = lambda: None                 # (the program is gone at once)
    rig.end()
    assert rig.numbers() == [128]
    again = rigs(rig.fake)
    again.until(lambda: not again.preview.note_there)
    again.until(lambda: any('cut off' in text for text in again.notices()))
    assert again.numbers() == [5] and 127 not in rig.fake.irs


def crashed(rigs):
    rig = rigs(one_block())
    rig.pick()
    rig.playing()
    rig.tone._desk.close = lambda: None
    rig.end()
    assert rig.numbers() == [128] and rig.preview.note_there
    return rig.fake


def test_the_next_start_puts_it_right_also_when_the_floor_does_not_say_its_firmware(rigs):
    again = rigs(crashed(rigs), None)
    again.until(lambda: not again.preview.note_there)
    assert again.numbers() == [5] and 127 not in again.fake.irs


def test_a_next_start_that_finds_the_floor_busy_tries_again(rigs, monkeypatch):
    monkeypatch.setattr(previewdesk, 'AGAIN', 0.05)
    fake, tries, real = crashed(rigs), [], Preview._put_back

    def busy(self, note):
        tries.append(note)
        if len(tries) < 3:
            raise JobBusy('Another job is running.')
        return real(self, note)
    monkeypatch.setattr(Preview, '_put_back', busy)
    again = rigs(fake)
    again.until(lambda: not again.preview.note_there)
    assert again.numbers() == [5] and len(tries) == 3


def test_without_a_floor_it_says_so(rigs):
    rig = rigs(one_block())
    rig.pick()
    trial = rig.playing()
    rig.ask('tray', {'do': 'end', 'trial': trial})
    rig.back(None)
    rig.fake.lose_link(away=60)
    rig.until(lambda: not rig.session.view.connected and 'No Helix Floor' in rig.session.view.problem)
    rig.ask('tray', {'do': 'preview'})
    rig.until(lambda: 'No Helix Floor' in rig.data['said'] or 'not connected' in rig.data['said'])


def test_nothing_of_a_preview_is_saved_or_copied(rigs):
    rig = rigs(one_block())
    stored = rig.fake.presets[0, 0].blob
    rig.pick()
    rig.playing()
    rig.ask('select', {'dsp': 0, 'id': 'block0'})
    rig.ask('edit', {'what': 'copy'})
    rig.until(lambda: any('Stop the preview' in text for text in rig.notices()))
    rig.ask('save')
    rig.until(lambda: sum('Stop the preview' in text for text in rig.notices()) >= 2)
    assert rig.fake.presets[0, 0].blob == stored and rig.numbers() == [128]
