"""Looks on their way to the Floor: what the guard lets through, what is brought over, and the tools' runs. The tools are stand-ins."""
import json
import threading
import time
from types import SimpleNamespace

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import floor_live_doubles as doubles
import floor_presets
import floor_send
import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from hxhost.artpacks import ArtPacks
from hxhost.bringlooks import bring_choices, bring_looks
from hxhost.choices import Choices
from hxhost.floorlooks import FloorLooks
from hxhost.looksguard import NOT_READ, LooksGuard
from hxhost.shelf import open_library
from nam_library import Library
from test_floor_store_queue import add


def scenes(card=None, blocks=None):
    return {'event': 'scenes', 'card': card, 'blocks': {'card': blocks}}


def test_only_known_looks_may_be_written_over(tmp_path):
    guard = LooksGuard(tmp_path)
    assert guard.compare({'event': 'error', 'message': 'no'}, {}, {}).startswith(NOT_READ)
    strange = guard.compare(scenes({'5': 'dusk'}), {}, {})
    assert strange.found == {('card', '5', 'dusk')}
    assert guard.compare(scenes({'5': 'dusk'}), {}, {}, strange.found) is None and not guard.sure
    assert guard.compare(scenes({'5': 'dusk', '6': 'dusk'}), {}, {}, strange.found).found == strange.found | {('card', '6', 'dusk')}
    assert guard.compare(scenes({'5': 'dusk'}), {}, {}).found == strange.found        # (a yes is not kept)
    assert guard.compare(scenes({'5': 'dusk'}), {'5': 'studio'}, {}) and not guard.sure
    assert guard.compare(scenes({'5': 'dusk'}), {'5': 'dusk'}, {}) is None and guard.sure
    guard.forget()
    assert not guard.sure
    again = LooksGuard(tmp_path)                        # (taken off here since: ours to clear, also after a restart)
    assert again.compare(scenes({'5': 'dusk'}), {}, {}) is None
    again.writing({'7': 'aurora'})
    assert LooksGuard(tmp_path).compare(scenes({'5': 'dusk', '7': 'aurora'}), {}, {}) is None
    assert LooksGuard(tmp_path).compare(scenes({'5': 'aurora'}), {}, {})
    assert again.compare(scenes(None), {}, {}) is None


def test_looks_of_blocks_too(tmp_path):
    guard = LooksGuard(tmp_path)
    card = {'5': {'AmpStereo': {'scene': 'dusk', 'picture': 3}, 'slot:4': {'scene': 'default'}}}
    ours = {'5': {'Amp': {'scene': 'dusk', 'picture': 'model:X'}, 'slot:4': {'default': True}}}
    assert guard.compare(scenes({}, card), {}, {'5': {'Amp': {'scene': 'dusk'}}})
    assert guard.compare(scenes({}, card), {}, ours) is None
    assert guard.compare(scenes({}, card), {}, {}) is None


def test_what_the_other_program_wrote_is_noticed(tmp_path):
    theirs = tmp_path / 'floor-look.json'
    theirs.write_text('1')
    guard = LooksGuard(tmp_path / 'own', theirs)
    assert guard.others_wrote()
    guard.in_step()
    assert not guard.others_wrote()
    theirs.write_text('2')
    assert guard.others_wrote()


def test_looks_are_brought_over_once(tmp_path):
    source = tmp_path / 'HX Edit NAM' / 'NAM Library'
    source.mkdir(parents=True)
    looks = {'0:5': {'name': 'A', 'scene': 'dusk'}}
    (source.parent / 'settings.json').write_text(json.dumps({'presetLooks': looks, 'floorLook': {'default': 'studio'}, 'linkBridge': True, 'pins': [1],
                                                             'floorTools': 'C:/theirs'}))
    (source / 'floor-look.json').write_text('{}')
    library, choices = SimpleNamespace(folder=tmp_path / 'own'), Choices(tmp_path / 'data')
    assert bring_looks(choices, library, source) and choices.settings['presetLooks'] == looks and 'pins' not in choices.settings
    assert (library.folder / 'floor-look.json').is_file() and choices.settings['linkBridge'] is True
    assert 'floorTools' not in choices.settings
    choices.save({'presetLooks': {}, 'floorLook': {}})
    assert not bring_looks(choices, library, source)
    mine = Choices(tmp_path / 'other')
    mine.save({'floorLook': {'default': 'dusk'}})
    assert not bring_looks(mine, library, source)


def test_what_was_on_the_floor_already_does_not_wait_at_the_first_start(tmp_path):
    """The live look brought over sends nothing by itself; a capture with another picture does wait."""
    source = theirs_in(tmp_path, {'linkBridge': True, 'floorStoreSeen': True, 'floorLook': {'default': 'dusk'},
                                  'presetLooks': {'0:5': {'name': 'A', 'scene': 'dusk', 'floor': 5}}})
    theirs, settings = Library(source), json.loads((source.parent / 'settings.json').read_text())
    one = add(theirs, 1)
    with theirs.lock:
        entries = theirs._read(for_write=True)
        entries[one]['floorStore'] = {'state': 'on-floor', 'idx': 3}
        theirs._write(entries)
    (source / 'floor-sent.json').write_text(json.dumps({'captures': {'set': {'id': 's', 'version': 1, 'ids': ['x']}, 'pictures': {}}}))
    floor_send.mark_applied(floor_send.store_contents(theirs, None, settings), source)
    ours, choices = open_library(tmp_path / 'own', source), Choices(tmp_path / 'data')
    assert bring_looks(choices, ours, source)
    choices.save({'floorStoreSeen': True})              # (as this Floor says when it comes)
    looks = FloorLooks(None, doubles.Pipe(), ours, choices, LooksGuard(tmp_path / 'data'))
    try:
        assert looks.captures()[0] and not looks.live._pending()
        ours.set_icon(one, 'brit_gold_head')
        assert looks.live._pending()
        choices.save({'linkBridge': False})
        assert not looks.live._pending()
    finally:
        looks.close()


THEIRS = {'presetPins': ['0:5', '9:1', 'x', '1:127'], 'workbenchPrefs': {'levels': {'metric': 'peak', 'target': 'preset:3', 'custom': 'x'}},
          'workbenchLayout': 'stage', 'workbenchDrawerWidth': 400, 'workbenchScenePin': False,
          'focusArt': {'models': 'C:/Art/full', 'captures': 7, 'other': 'x'}, 'workbench': False, 'workbenchUnsaved': {'key': '0:1'}, 'sidebarWidth': 9}


def theirs_in(folder, settings):
    source = folder / 'HX Edit NAM' / 'NAM Library'
    source.mkdir(parents=True, exist_ok=True)
    (source.parent / 'settings.json').write_text(settings if isinstance(settings, str) else json.dumps(settings))
    return source


def test_the_choices_are_brought_over_once_also_after_the_looks(tmp_path):
    source, choices = theirs_in(tmp_path, THEIRS), Choices(tmp_path / 'data')
    before = (source.parent / 'settings.json').read_bytes()
    choices.save({'looksBroughtOver': True, 'presetLooks': {}})
    assert bring_choices(choices, source)
    assert choices.pins()['pins'] == ['0:5', '1:127']
    levels = choices.prefs()['prefs']['levels']
    assert (levels['metric'], levels['target'], levels['custom']) == ('peak', 'preset:3', None)
    options = choices.options()['options']
    assert (options['layout'], options['drawerWidth'], options['scenePin']) == ('stage', 400, False)
    assert choices.settings['focusArt'] == {'models': 'C:/Art/full'}
    assert not {'workbench', 'workbenchUnsaved', 'sidebarWidth'} & choices.settings.keys()
    assert (source.parent / 'settings.json').read_bytes() == before
    choices.keep('pin', {'setlist': 0, 'number': 5, 'on': False})
    again = Choices(tmp_path / 'data')
    assert not bring_choices(again, source) and again.pins()['pins'] == ['1:127']


def test_what_was_chosen_here_stays_and_what_is_no_choice_is_left(tmp_path):
    choices = Choices(tmp_path / 'data')
    choices.save({'presetPins': [], 'workbenchLayout': 'classicplus'})
    source = theirs_in(tmp_path, {**THEIRS, 'workbenchDrawerWidth': 'wide', 'workbenchScenePin': 1, 'focusArt': 'x', 'workbenchPrefs': None})
    assert bring_choices(choices, source)
    assert choices.pins()['pins'] == [] and choices.options()['options']['layout'] == 'classicplus'
    assert not {'workbenchDrawerWidth', 'workbenchScenePin', 'focusArt', 'workbenchPrefs'} & choices.settings.keys()


@pytest.mark.parametrize('settings', [None, 'no json', '[1]'])
def test_without_settings_to_read_it_is_tried_again_at_the_next_start(tmp_path, settings):
    source, choices = tmp_path / 'HX Edit NAM' / 'NAM Library', Choices(tmp_path / 'data')
    if settings:
        theirs_in(tmp_path, settings)
    assert not bring_choices(choices, source)
    theirs_in(tmp_path, THEIRS)
    assert bring_choices(choices, source) and choices.pins()['pins'] == ['0:5', '1:127']


@pytest.fixture
def rig(tmp_path, monkeypatch):
    runs, words, states = [], [], []
    rig = SimpleNamespace(runs=runs, words=words, states=states, card={}, last={'event': 'look', 'ram': 'live'}, hold=threading.Event())
    rig.hold.set()

    def run_tool(action, store, record, on_event=None, settings=None, timeout=None, command=None, link='usb', fresh=True):
        assert link == 'pipe' and rig.pipe.up
        runs.append(action)
        if action == 'scenes':
            assert '--input' not in command
            return scenes(rig.card)
        if action == 'status':
            return {'event': 'status', 'store': False}
        on_event({'event': 'progress', 'done': 1, 'total': 4, 'eta': 120})
        rig.hold.wait(3)
        return rig.last
    monkeypatch.setattr(floor_send, 'run_tool', run_tool)
    monkeypatch.setattr(floor_send, 'tool_command', lambda action, store, record, settings=None: ['tool', action, '--input', 's', '--record', 'r'])
    monkeypatch.setattr(floor_send, 'status_command', lambda record, settings=None: ['tool', 'status'])
    monkeypatch.setattr(floor_send, 'readiness', lambda settings=None: (True, []))
    monkeypatch.setattr(floor_send, 'can_read', lambda settings=None: True)
    monkeypatch.setattr(floor_send, 'capture_art', lambda settings=None: tmp_path)
    monkeypatch.setattr(floor_send, 'write_store', lambda *a, **k: (tmp_path / 's', {'backgrounds': {'assign': {'stored': {}}}}))
    monkeypatch.setattr(floor_send, 'mark_applied', lambda store, folder: runs.append('applied'))
    monkeypatch.setattr(floor_send, 'fresh_numbers', lambda *a, **k: {})
    monkeypatch.setattr(floor_send.FloorActions, 'state', lambda self, fresh=True: {'rows': [], 'work': floor_send.window_work()})
    rig.pipe, rig.choices = doubles.Pipe(), Choices(tmp_path / 'data')
    library = SimpleNamespace(folder=tmp_path)
    rig.looks = FloorLooks(None, rig.pipe, library, rig.choices, LooksGuard(tmp_path / 'data'))
    rig.questions = []
    rig.art = ArtPacks(rig.looks, states.append, words.append, question=lambda *asked: rig.questions.append(asked))
    rig.looks.record.write_text('{"scenes": ["dusk"]}')
    (tmp_path / 'floor-look.json').write_text('{"look": "x"}')
    rig.idle = lambda: doubles.until(lambda: rig.art._work is None and rig.states and not rig.states[-1]['said']['busy'])
    yield rig
    rig.hold.set()
    rig.looks.close()
    assert not rig.pipe.up and floor_send.SHARED_WINDOW is None


def test_apply(rig):
    rig.art.ask('apply', None)
    doubles.until(lambda: rig.words)
    rig.idle()
    assert rig.runs == ['scenes', 'look', 'applied'] and rig.words == ['The look is on your Floor.'] and not rig.pipe.up


def asked(rig, count=1):
    doubles.until(lambda: len(rig.questions) >= count)
    if rig.states:                                      # (the live look shows no state)
        rig.idle()
    return rig.questions[count - 1]


def test_strange_looks_are_asked_about_each_time_and_no_writes_nothing(rig):
    rig.card = {'5': 'dusk'}
    for n in (1, 2):
        rig.art.ask('send', None)
        title, text, detail, button, _ = asked(rig, n)
        assert button == 'Replace' and 'setlist 1 005' in text and 'gone from the Floor' in detail
    assert set(rig.runs) == {'scenes'} and rig.words == []


def test_a_yes_replaces_what_was_asked_about(rig):
    rig.card = {'5': 'dusk'}
    rig.art.ask('apply', None)
    asked(rig)[-1]()
    doubles.until(lambda: rig.words)
    rig.idle()
    assert rig.runs == ['scenes', 'scenes', 'scenes', 'look', 'applied'] and len(rig.questions) == 1


def test_a_yes_does_not_count_for_looks_that_came_after_the_question(rig):
    rig.card = {'5': 'dusk'}
    rig.art.ask('apply', None)
    yes = asked(rig)[-1]
    rig.card = {'5': 'dusk', '130': 'aurora'}
    yes()
    assert 'setlist 2 002' in asked(rig, 2)[1] and 'look' not in rig.runs


def test_looks_that_come_between_the_question_and_the_write_are_left(rig, monkeypatch):
    rig.card = {'5': 'dusk'}
    rig.art.ask('apply', None)
    yes = asked(rig)[-1]
    refusal = rig.looks.refusal

    def then(*args):
        answer = refusal(*args)
        rig.card = {'5': 'dusk', '7': 'aurora'}
        return answer
    monkeypatch.setattr(rig.looks, 'refusal', then)
    yes()
    doubles.until(lambda: rig.words)
    assert 'changed meanwhile' in rig.words[0] and 'look' not in rig.runs


def test_the_presets_of_a_question_are_named(rig):
    floor_presets.save({0: [(0, 'Clean'), (5, 'Crunch'), (1, 'Lead')]}, rig.looks.library.folder)
    rig.looks.setlist_names = lambda: ('FACTORY 1',)
    found = frozenset(('card', number, 'dusk') for number in ('5', '1', '130', '131', '132'))
    assert 'FACTORY 1 002 Lead, FACTORY 1 001 Crunch, setlist 2 002 and 2 more' in rig.looks.question(found)[1]


@pytest.mark.parametrize('answer, words', [
    ({'event': 'error', 'why': 'busy', 'message': 'x'}, 'Close HX Edit'),
    ({'event': 'error', 'message': 'no Helix found'}, 'its cable'),
    ({'event': 'error', 'why': 'unsupported', 'message': 'x'}, 'firmware'),
    ({'event': 'error', 'timeout': True, 'message': 'x'}, 'took too long'),
    ({'event': 'error', 'why': 'error', 'message': 'x'}, 'off and on')])
def test_looks_that_were_not_read_say_why_and_what_to_do(tmp_path, answer, words):
    said = LooksGuard(tmp_path).compare(answer, {}, {})
    assert said.startswith(NOT_READ) and words in said and len(said) <= 200


@pytest.mark.parametrize('why, text, words', [
    ('no-developer-file', 'Saving the look needs the developer file (HX_LIVE_JSON).', 'Preferences'),
    ('gave-up', '', 'Restart the program'),
    ('save-failed', 'Saving the look on the Floor failed (7). Apply now saves it.', 'Saving the look on the Floor failed'),
    ('error', 'long ' * 60, "editor's log")])
def test_why_the_live_look_stopped_is_said_once(rig, monkeypatch, why, text, words):
    rig.looks.say = rig.words.append
    monkeypatch.setattr(rig.looks.live, 'view', lambda: {'phase': 'error', 'why': why, 'text': text})
    rig.looks._live_changed()
    rig.looks._live_changed()
    assert len(rig.words) == 1 and words in rig.words[0] and len(rig.words[0]) <= 200


def test_an_end_asked_for_is_not_told_as_a_stop(rig, monkeypatch):
    rig.looks.say = rig.words.append
    monkeypatch.setattr(rig.looks.live, 'view', lambda: {'phase': 'error', 'why': 'gave-up', 'text': ''})
    monkeypatch.setattr(rig.looks.live, '_before', (2, None, False))    # (let_go has ended it)
    rig.looks._live_changed()
    assert rig.words == []
    rig.looks.live._before = None
    rig.looks._live_changed()
    assert len(rig.words) == 1


def test_the_live_look_tells_its_looks(rig):
    assert rig.looks.live._look.on_change == rig.looks._live_changed


def test_unknown_backgrounds_are_asked_about_first(rig):
    (rig.looks.library.folder / 'floor-look.json').unlink()
    rig.looks.record.write_text('{"from_floor": true}')
    rig.art.ask('apply', None)
    doubles.until(lambda: rig.questions)
    rig.idle()
    assert 'not known here' in rig.questions[0][1] and rig.words == [] and 'look' not in rig.runs
    rig.questions[0][-1]()                              # (yes)
    doubles.until(lambda: rig.words)
    assert 'look' in rig.runs and len(rig.questions) == 1


def test_a_send_tells_how_far_it_is_and_can_be_stopped(rig):
    rig.last = {'event': 'cancelled'}
    rig.hold.clear()
    rig.art.ask('send', None)
    doubles.until(lambda: any('25 %, about 2 min' in s['said']['text'] for s in rig.states))
    assert any(s.get('work') == 'send' for s in rig.states)
    rig.art.ask('send', None)
    assert rig.runs.count('send') == 1
    rig.looks.cancel()
    assert (rig.looks.library.folder / 'floor-sent.json.cancel').is_file()
    rig.hold.set()
    doubles.until(lambda: any('goes on where it stopped' in w for w in rig.words))
    rig.idle()
    assert 'applied' not in rig.runs


def live_look(rig, monkeypatch):
    """The live look's tool as a stand-in: the changes it was given. One waits until then."""
    import floor_live
    changes = []
    monkeypatch.setattr(floor_live, 'wanted', lambda library, settings=None: True)
    monkeypatch.setattr(rig.looks.live._look, 'pending', lambda: not changes)
    monkeypatch.setattr(rig.looks.live._look, 'running', lambda: bool(changes))
    monkeypatch.setattr(rig.looks.live._look, 'change', lambda: changes.append(1))
    return changes


def test_a_look_that_waited_goes_when_a_floor_has_come_and_was_read(rig, monkeypatch):
    changes = live_look(rig, monkeypatch)
    rig.art.arrived()
    rig.idle()
    time.sleep(0.05)
    assert rig.runs == ['status'] and not changes       # (turned off: nothing goes unasked)
    rig.choices.save({'linkBridge': True})
    for _ in range(2):
        rig.runs.clear()
        rig.art.arrived()
        doubles.until(lambda: 'status' in rig.runs and changes)
        rig.idle()
        time.sleep(0.05)
    assert rig.runs == ['status'] and len(changes) == 1     # (the second time nothing waits)


def test_looks_of_others_are_not_written_over_by_one_that_waited(rig, monkeypatch):
    changes, rig.card = live_look(rig, monkeypatch), {'5': 'dusk'}
    rig.choices.save({'linkBridge': True})
    for _ in range(2):
        rig.runs.clear()
        rig.looks.waiting()
        doubles.until(lambda: rig.runs)
    asked(rig)
    assert not changes and len(rig.questions) == 1 and 'does not know' in rig.questions[0][1]


def test_the_live_look_asks_once_for_each_change_and_writes_after_a_yes(rig, monkeypatch, tmp_path):
    theirs = tmp_path / 'theirs.json'
    theirs.write_text('1')
    rig.looks.guard._others = theirs
    changes = live_look(rig, monkeypatch)
    rig.choices.save({'linkBridge': True})
    rig.looks.changed()
    asked(rig)
    rig.looks.changed()
    rig.looks.waiting()
    time.sleep(0.05)
    assert not changes and len(rig.questions) == 1 and rig.words == [] and 'look' not in rig.runs
    theirs.write_text('2')                              # (another change: asked again)
    rig.looks.changed()
    yes = asked(rig, 2)[-1]
    yes()
    doubles.until(lambda: 'applied' in rig.runs)
    rig.idle()


def test_without_a_floor_a_change_waits_and_nothing_is_said(rig, monkeypatch):
    changes, there = live_look(rig, monkeypatch), []
    rig.looks.say = rig.words.append
    rig.choices.save({'linkBridge': True})
    monkeypatch.setattr(rig.looks, '_there', lambda: bool(there))
    rig.looks.changed()
    rig.looks.waiting()
    time.sleep(0.1)
    assert not rig.runs and not changes and not rig.words
    there.append(1)
    rig.looks.waiting()
    doubles.until(lambda: changes)


def test_the_live_look_asks_the_guard(rig, monkeypatch):
    changes = live_look(rig, monkeypatch)
    rig.card = {'5': 'dusk'}
    rig.choices.save({'linkBridge': True})
    for _ in range(2):
        rig.looks.changed()
        doubles.until(lambda: rig.runs)
        rig.runs.clear()
    asked(rig)
    assert not changes and len(rig.questions) == 1
    rig.card = {}
    rig.looks.changed()
    doubles.until(lambda: changes)
    rig.runs.clear()
    rig.looks.changed()
    doubles.until(lambda: len(changes) == 2)
    assert not rig.runs
