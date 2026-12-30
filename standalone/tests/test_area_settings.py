"""The Floor settings page through the host."""
import json

import pytest
from editor_doubles import metronome_tests, no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
import floor_unbound  # (src/, on the path since editor_doubles)
from hxhost.protocol import Ed, K
from hxhost.toollink import IDENTIFY
from made_up import floor
from settings_rig import Unbound

BEATS = floor_unbound.ROW_BASE + 0xD6


@pytest.fixture
def host(tmp_path):
    host = Unbound(tmp_path)
    yield host
    host.end()


def stock_row(host):
    """A row of the Floor's own menu that may be changed, and another value for it."""
    row = next(r for r in host.rows().values() if r['id'] < 200 and len(r.get('choices') or ()) > 1)
    return row, next(value for value, _ in row['choices'] if value != row['at'])


def test_the_page_is_read_at_the_start_and_nothing_is_written(host):
    page = host.last('options')['floorSettings']
    assert page['state'] == 'read' and page['unbound'] == 'table' and page['files']['restore'] is True
    assert host.rows()[BEATS]['choices'] and 'putBack' not in page
    assert host.writes() == [] and (host.choices.folder / 'floor-settings.json').is_file()


def test_a_change_is_written_once_read_back_and_kept(host):
    row, to = stock_row(host)
    host.ask('floorSetting', {'id': row['id'], 'to': to, 'from': row['at']})
    host.until(lambda: host.rows()[row['id']].get('said', {}).get('state') == 'changed')
    assert [(s, int(v)) for s, v in host.writes()] == [(row['id'], to)] and host.rows()[row['id']]['at'] == to
    kept = json.loads((host.choices.folder / 'floor-settings.json').read_text(encoding='utf-8'))
    assert int(kept['values'][str(row['id'])]) == to


def test_an_unbound_setting_leaves_its_neighbours(host):
    before = host.settings.values[58]
    host.ask('floorSetting', {'id': BEATS, 'to': 5, 'from': host.rows()[BEATS]['at']})
    host.until(lambda: host.rows()[BEATS]['at'] == 5)
    table = metronome_tests.table().settings
    assert [w for w, _ in host.writes()] == [58]
    assert floor_unbound.value(table[0xD1], host.settings.values[58]) == floor_unbound.value(table[0xD1], before)


@pytest.mark.parametrize('wrong', [None, {}, {'id': 1}, {'id': 99999, 'to': 1, 'from': 0}, {'id': BEATS, 'to': 99, 'from': 2}])
def test_what_is_no_change_writes_nothing(host, wrong):
    host.ask('floorSetting', wrong)
    host.ask('floorSettingsBack', wrong)
    host.ask('snapshot', 0)
    host.until(lambda: any(c == Ed.SELECT_SNAPSHOT for _, c, _ in host.fake.requests))
    assert host.writes() == []


@pytest.mark.parametrize('answer, words', [
    (None, 'just switched on'),                                         # none at all
    ({'fmt': 99, 'ver': 'new'}, 'not understood'),
])
def test_a_floor_that_does_not_say_its_firmware_is_told_until_it_does(tmp_path, answer, words):
    fake = floor()
    if answer:
        fake.serve(6, IDENTIFY, lambda _: answer)
    else:
        fake.never_answer(IDENTIFY)
    host = Unbound(tmp_path, fake, ours=False)
    try:
        said = host.until(lambda: host.last('options')['firmwareNotice'])
        assert 'did not say which firmware' in said and words in said and '48% of a DSP' in said
        from settings_rig import unbound
        unbound(fake)
        fake.lose_link()
        host.until(lambda: host.last('options')['firmwareNotice'] is None and host.last('options')['floorSettings']['state'] == 'read')
    finally:
        host.end()


def test_a_stock_floor_answers_that_it_does_not_know_the_question(tmp_path):
    host = Unbound(tmp_path, ours=False)
    try:
        host.until(lambda: host.facts.reading is not None and host.state().get('preset'))
        assert host.last('options')['firmwareNotice'] is None
    finally:
        host.end()


def test_the_names_follow_the_floors_setting(host):
    options, names = host.last('options'), floor_unbound.ROW_BASE + floor_unbound.MODEL_NAMES
    assert options['namesFromFloor'] is True and options['realNames'] is False and 'Model Names' in options['namesNote']
    said, _ = host.choices.keep('realNames', 'realNames')   # (the menu's own switch only says so)
    assert said == {'type': 'notice', 'text': options['namesNote']} and 'realNames' not in host.choices.settings
    host.ask('floorSetting', {'id': names, 'to': 1, 'from': host.rows()[names]['at']})
    host.until(lambda: host.last('options')['realNames'] is True)
    assert host.choices.real_names() is True


def test_a_value_changed_on_the_floor_shows(host):
    row, to = stock_row(host)
    to = type(host.settings.values[row['id']])(to)
    host.settings.values[row['id']] = to
    host.fake.foot_setting(row['id'], to)
    host.until(lambda: host.rows()[row['id']]['at'] == int(to))
    assert host.writes() == []


def test_the_page_stays_when_another_choice_is_kept(host):
    class_of = host.choices.keep('layout', 'stage')[0]['options']
    assert class_of['layout'] == 'stage' and class_of['floorSettings']['state'] == 'read'


def test_a_firmware_install_is_noticed_and_put_back(tmp_path):
    host = Unbound(tmp_path)
    changed = []
    for row in [r for r in host.rows().values() if r['id'] < 200 and len(r.get('choices') or ()) > 1][:4]:
        if row['changed']:
            continue
        to = next(value for value, _ in row['choices'] if value != row['at'])
        host.ask('floorSetting', {'id': row['id'], 'to': to, 'from': row['at']})
        host.until(lambda: host.rows()[row['id']].get('said', {}).get('state') == 'changed')
        changed.append((row['id'], row['at'], to))
    assert len(changed) > 2
    for sid, default, _ in changed:                         # (what an install does)
        host.settings.values[sid] = type(host.settings.values[sid])(default)
    written = len(host.writes())
    host.fake.lose_link()
    back = host.until(lambda: (host.last('options')['floorSettings'] or {}).get('putBack'))
    assert back['state'] == 'asking' and len(host.writes()) == written
    host.ask('floorSettingsBack', {'do': 'putBack', 'at': back['copyAt'], 'ids': [line['id'] for line in back['groups']['ticked']]})
    host.until(lambda: (host.last('options')['floorSettings'].get('putBack') or {}).get('state') == 'done')
    assert [int(host.settings.values[sid]) for sid, _, _ in changed] == [to for _, _, to in changed]
    host.end()


# -- a firmware install with the editor closed: the Floor comes back as another build, its settings at the defaults
NEXT = {'ver': 'next', 'more': ((0xE9, 62, 14, 1, 0x80, 0, 1, 0, 'Made Up', ('Off', 'On')),)}


def before_an_install(folder, count=4):
    """Settings changed on the page, the editor closed. -> {id: the value they were given}."""
    host, mine = Unbound(folder), {}
    for row in [r for r in host.rows().values() if r['id'] < 200 and len(r.get('choices') or ()) > 1 and not r['changed']][:count]:
        to = next(value for value, _ in row['choices'] if value != row['at'])
        host.ask('floorSetting', {'id': row['id'], 'to': to, 'from': row['at']})
        host.until(lambda: host.rows()[row['id']].get('said', {}).get('state') == 'changed')
        mine[row['id']] = host.settings.values[row['id']]
    host.end()
    assert len(mine) == count
    return mine


def put_back(host):
    return (host.last('options')['floorSettings'] or {}).get('putBack')


def answer(host, do):
    back = put_back(host)
    ids = {'ids': [line['id'] for line in back['groups']['ticked']]} if do == 'putBack' else {}
    host.ask('floorSettingsBack', {'do': do, 'at': back['copyAt'], **ids})


def test_an_install_while_the_editor_was_closed(tmp_path):
    mine = before_an_install(tmp_path)
    kept = (tmp_path / 'floor-settings.json')
    for again in (False, True):                                # (closed without an answer, it asks again)
        host = Unbound(tmp_path, build=NEXT)
        back = host.until(lambda: put_back(host))
        assert back['state'] == 'asking' and host.writes() == [] and {line['id'] for line in back['groups']['ticked']} == set(mine)
        assert {int(k): v for k, v in json.loads(kept.read_text(encoding='utf-8'))['values'].items()}.items() >= mine.items()
        if not again:
            host.end()
    assert floor_unbound.ROW_BASE + 0xE9 in host.rows()             # (the new build's own setting is on the page, and nothing to put back)
    host.ask('floorSettingsBack', {'do': 'putBack', 'at': '2020-01-01T00:00:00', 'ids': list(mine)})        # (of another question)
    answer(host, 'putBack')
    host.until(lambda: put_back(host)['state'] == 'done')
    assert sorted(host.writes()) == sorted(mine.items()) and put_back(host)['counts'] == {'ticked': 4, 'went': 4, 'same': 0, 'notWent': 0}
    host.end()
    host = Unbound(tmp_path, build=NEXT, values=mine)
    assert put_back(host) is None and host.writes() == []
    host.end()


def test_after_an_install_the_defaults_can_be_kept(tmp_path):
    before_an_install(tmp_path)
    host = Unbound(tmp_path, build=NEXT)
    host.until(lambda: put_back(host))
    answer(host, 'leave')
    host.until(lambda: put_back(host) is None)
    host.end()
    host = Unbound(tmp_path, build=NEXT)
    assert put_back(host) is None and host.writes() == []
    host.end()


def test_a_cable_pulled_while_settings_are_put_back(tmp_path):
    mine = before_an_install(tmp_path)
    host = Unbound(tmp_path, build=NEXT)
    host.until(lambda: put_back(host))
    write = host.fake._editor[Ed.WRITE_SETTING]

    def pulled(params):
        result = write(params)
        if len(host.writes()) == 2:
            host.fake.serve(6, Ed.WRITE_SETTING, write)
            host.fake.lose_link(away=0.1)
        return result
    host.fake.serve(6, Ed.WRITE_SETTING, pulled)
    first = put_back(host)
    answer(host, 'putBack')
    # The question is there again for what is missing, whatever the first one's end was, and nothing goes on by itself.
    back = host.until(lambda: (b := put_back(host)) and b is not first and b['state'] == 'asking' and len(b['groups']['ticked']) == 2 and b, 12)
    assert len(host.writes()) == 2 and back['copyAt'] == first['copyAt']
    answer(host, 'putBack')
    host.until(lambda: put_back(host)['state'] == 'done')
    assert {sid: host.settings.values[sid] for sid in mine} == mine and len(host.writes()) == 4
    host.end()


def test_a_stock_firmware_in_between_keeps_what_was_kept(tmp_path):
    mine = before_an_install(tmp_path)
    host = Unbound(tmp_path, ours=False)
    host.end()
    host = Unbound(tmp_path, build=NEXT)
    assert {line['id'] for line in host.until(lambda: put_back(host))['groups']['ticked']} == set(mine)
    host.end()


def test_a_file_is_written_and_restored_only_after_the_answer(host, tmp_path):
    area, file = host.areas[0], tmp_path / 'mine.json'
    area.back_up(file)
    host.until(lambda: (host.last('options')['floorSettings']['files']['notice'] or {}).get('state') == 'saved')
    host.ask('floorSetting', {'id': BEATS, 'to': 7, 'from': host.rows()[BEATS]['at']})
    host.until(lambda: host.rows()[BEATS]['at'] == 7 and not area._facts.changes.busy)      # (a restore beside a change is refused)
    before = len(host.writes())
    area.restore(file)
    asked = host.until(lambda: (n := host.last('options')['floorSettings']['files']['notice'])['state'] == 'confirm' and n)
    assert len(host.writes()) == before
    host.ask('floorSettingsBack', {'do': 'restore', 'seq': asked['seq']})
    host.until(lambda: host.last('options')['floorSettings']['files']['notice']['state'] == 'done')
    assert host.rows()[BEATS]['at'] == 2 and len(host.writes()) == before + 1


def test_a_stock_floor(tmp_path):
    host = Unbound(tmp_path, ours=False)
    try:
        assert host.last('options')['floorSettings'] == {'state': 'no-answer'} and host.last('options')['namesFromFloor'] is False and host.last('metronome') is None
        for name in ('floorSetting', 'floorSettingsBack', 'metronome', 'metronomeView'):
            host.ask(name, {'id': 1, 'to': 1, 'from': 0, 'do': 'open'})
        host.ask('select', {'dsp': 0, 'id': 'block1'})
        host.until(lambda: host.state()['selected'] == 3)
        assert host.writes() == [] and host.notices() == []
    finally:
        host.end()


def test_what_the_floor_says_of_itself_reaches_the_view(host):
    firmware = host.areas[0].session.view.firmware
    assert firmware.source == 'floor' and firmware.store.n == 128
    assert K.SETTING not in host.choices.settings
