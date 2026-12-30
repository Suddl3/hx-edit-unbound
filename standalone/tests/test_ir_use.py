"""Which stored presets use an IR slot: read from the Floor, told to the pages, and asked before a slot is emptied."""
import threading
import time
from types import SimpleNamespace

import editor_doubles  # noqa: F401  (first: it keeps the editor's modules away from the user's folder)
import preset_samples as samples
import pytest
from editor_doubles import no_local_captures, no_real_links, no_user_settings  # noqa: F401  (guards)
from fakefloor.floor import StoredPreset
from hxhost import irfile, iruse
from hxhost.preset import Preset
from hxhost.protocol import K, Lib, N, Service
from test_area_library import IR, Models, preset, rigs  # noqa: F401  (rigs: the fixture)

IRS = {n: (f'IR {n + 1}', bytes([n + 1]) + bytes(8191)) for n in range(6)}


def word(slot):
    """The hash of the IR in this slot, from 1."""
    return irfile.digest(IRS[slot - 1][1]).rstrip(b'\0').decode()


def by_hash(number, held):
    """A preset with an IR block of this number, whose list of hashes has `held` there."""
    parts = samples.sections()
    parts[0][22] = samples.chain({1: samples.block(IR, number, 0.5)})[22]
    parts[4] = [None] * 20
    parts[12] = [(held if n + 1 == number else '') + '\0' for n in range(128)]
    return samples.blob(parts)


def uses(message):
    return {(u['setlist'], u['preset']): u['slots'] for u in message['usage']}


def cleared(rig):
    return [p[K.IR_SLOT] + 1 for _, cmd, p in rig.fake.requests if cmd == Lib.IR_CLEAR]


def asks(rig):
    return [line for line in list(rig.lines) if line['type'] == 'ask']


def answer(rig, button):
    rig.ask('chosen', {'kind': 'answer', 'id': asks(rig)[-1]['id'], 'button': button})


def note(rig):
    return (rig.last('state') or {}).get('clearNote') or {'text': ''}


def reads(rig):
    return sum(cmd == Lib.READ_PRESET for _, cmd, _ in list(rig.fake.requests))


def test_every_setlist_is_read_and_told(rigs):
    rig = rigs(irs=IRS, presets={(0, 0): preset((10, 1)), (0, 5): preset((IR, 2)), (1, 7): preset((IR, 3), held=4), (2, 127): preset((10, 1), (IR, 2))})
    first = next(m for m in rig.posts('usage'))
    assert first['usage'] == [] and first['read']['state'] == 'off'
    told = rig.known()
    assert uses(told) == {(0, 5): [2], (1, 7): [3, 4], (2, 127): [2]}
    assert told['usage'][1] == {'setlist': 1, 'preset': 7, 'name': 'Preset 7', 'slots': [3, 4]}
    assert (told['read']['done'], told['read']['of'], told['read']['unread']) == (384, 384, [])
    # (a page that is loaded later has it too, and nothing claims more than was known)
    rig.pages.handle({'type': 'ready', 'page': 'workbench'})
    assert rig.posts('usage')[-1] == told
    assert all(m['read']['state'] != 'read' or uses(m) == uses(told) for m in rig.posts('usage'))


def test_an_ir_is_found_by_its_hash_too(rigs):
    moved, same = by_hash(2, word(5)), by_hash(3, word(3))
    rig = rigs(irs=IRS, presets={(0, 0): preset((10, 1)), (0, 1): moved, (0, 2): same})
    assert uses(rig.known()) == {(0, 1): [2, 5], (0, 2): [3]}


def test_both_irs_of_a_dual_block_count():
    class Dual(Models):
        def get(self, number):
            return SimpleNamespace(id=number, base='HD2_ImpulseResponse1024Dual', value_ids=('Index', 'Index_1')) if number == 708 else super().get(number)
    parts = samples.sections()
    parts[0][22] = samples.chain({1: samples.block(708, 4, 9)})[22]
    found = iruse.named(Preset.decode(samples.blob(parts)), Dual(), lambda model: 'ImpulseResponse' in model)
    assert {4, 9} <= found.numbers


def test_nothing_is_cleared_before_all_are_read(rigs):
    rig = rigs(irs=IRS)
    rig.fake.takes[Lib.READ_PRESET] = 0.01
    rig.listed()
    rig.until(lambda: (m := rig.posts('usage')) and m[-1]['read']['done'] > 3)
    for name in ('clear', 'irClear'):
        rig.ask(name, {'slots': [3]})
        rig.until(lambda: 'not known yet' in note(rig)['text'] and ' of 384 places' in note(rig)['text'])
    rig.until(lambda: any('not known yet' in text for text in rig.notices()))
    rig.fake.takes.clear()
    rig.known()
    assert cleared(rig) == [] and not asks(rig)
    rig.ask('clear', {'slots': [3]})
    rig.until(lambda: cleared(rig) == [3])


@pytest.mark.parametrize('name', ['clear', 'irClear'])
def test_the_host_names_the_presets_and_asks(rigs, name):
    rig = rigs(irs=IRS, presets={(0, 0): preset((10, 1)), (1, 7): preset((IR, 3), held=4)})
    rig.known()
    rig.ask(name, {'slots': [2, 4]})
    question = rig.until(lambda: asks(rig))[-1]
    assert '1 preset uses them' in question['text'] and 'TWO 007 Preset 7: slot 4' in question['detail'] and question['buttons'][question['cancel']] == 'Keep'
    answer(rig, 1)
    answer(rig, 0)                                      # (once is all)
    rig.ask(name, {'slots': [2, 4], 'usage': 0})        # (seen before this was known)
    rig.until(lambda: len(asks(rig)) == 2)
    assert cleared(rig) == []
    answer(rig, 0)
    rig.until(lambda: rig.last('state')['clearing'] is None and cleared(rig) == [2, 4])


def test_a_page_that_showed_the_presets_is_not_asked_twice(rigs):
    rig = rigs(irs=IRS, presets={(0, 0): preset((10, 1)), (1, 7): preset((IR, 3))})
    seen = rig.known()['read']['version']
    rig.ask('clear', {'slots': [3], 'usage': seen})
    rig.until(lambda: cleared(rig) == [3])
    assert not asks(rig)


def test_a_preset_stored_here_or_at_the_unit_is_read_again(rigs):
    rig = rigs(irs=IRS, presets={(0, 0): preset((IR, 1)), (1, 7): preset((IR, 3))})
    assert uses(rig.known()) == {(0, 0): [1], (1, 7): [3]}
    before = reads(rig)
    rig.session.ask(lambda: rig.session.client.write_stored_preset(0, 9, 'Mine', preset((IR, 6))))
    rig.until(lambda: uses(rig.posts('usage')[-1]) == {(0, 0): [1], (0, 9): [6], (1, 7): [3]})
    rig.until(lambda: next(u for u in rig.known()['usage'] if u['preset'] == 9)['name'] == 'Mine')
    rig.fake.presets[1, 7] = StoredPreset('Foot', preset((IR, 5)))
    rig.fake._tell(N.PRESET_STORED, {K.ORIGIN: 1, K.GROUP: 1, K.SUBKIND: 3, K.DATA: {K.SETLIST: 1, K.PRESET: 7, 0x74: 0}})
    rig.until(lambda: uses(rig.posts('usage')[-1]).get((1, 7)) == [5])
    rig.known()
    assert reads(rig) - before < 20                     # (only these)


def test_a_place_written_while_it_is_read_is_read_again(rigs):
    rig = rigs(irs=IRS)
    rig.known()
    client, real = rig.session.client, rig.session.client.read_stored_preset

    def slow(setlist, number, *name):
        blob = real(setlist, number)
        if (setlist, number) == (0, 3) and not rig.fake.presets.get((0, 3)):
            client.write_stored_preset(0, 3, 'Late', preset((IR, 4)))
        return blob
    client.read_stored_preset = slow
    rig.area._use.stored(0, 3)
    rig.until(lambda: uses(rig.posts('usage')[-1]).get((0, 3)) == [4])


def test_a_change_the_floor_did_not_tell_is_seen_before_a_clear(rigs):
    rig = rigs(irs=IRS, presets={(0, 0): preset((10, 1)), (0, 4): preset((10, 1))})
    rig.known()
    rig.fake.presets[0, 4] = StoredPreset('Other', preset((IR, 3)))
    rig.ask('clear', {'slots': [3]})
    rig.until(lambda: 'have changed' in note(rig)['text'])
    assert uses(rig.known()) == {(0, 4): [3]} and cleared(rig) == []


def test_a_preset_that_cannot_be_read_is_named(rigs):
    rig = rigs(irs=IRS, presets={(0, 0): preset((10, 1)), (0, 4): preset((10, 1))})
    rig.fake.presets[0, 4] = StoredPreset('Broken', b'no preset')
    told = rig.known()
    assert told['read']['unread'] == [{'setlist': 0, 'preset': 4, 'name': 'Broken'}]
    rig.ask('clear', {'slots': [3]})
    assert '004 Broken: could not be read' in rig.until(lambda: asks(rig))[-1]['detail'] and cleared(rig) == []


def test_a_lost_link_ends_it_and_the_next_begins_anew(rigs):
    rig = rigs(irs=IRS, presets={(0, 0): preset((10, 1)), (1, 7): preset((IR, 3))})
    rig.known()
    rig.fake.lose_link(away=0.2)
    rig.until(lambda: rig.posts('usage')[-1]['read']['state'] == 'off' and rig.posts('usage')[-1]['usage'] == [])
    before = reads(rig)
    rig.fake.presets[1, 7] = StoredPreset('Foot', preset((IR, 5)))
    rig.until(lambda: uses(rig.posts('usage')[-1]) == {(1, 7): [5]}, 20)
    rig.known()
    assert reads(rig) - before >= 384


def test_the_reading_makes_room_for_the_player(rigs, monkeypatch):
    monkeypatch.setattr(iruse, 'QUIET', 1.0)
    monkeypatch.setattr(iruse, 'BUSY', 0.2)
    rig = rigs(irs=IRS, presets={(0, 0): preset((10, 1))})
    rig.listed()
    rig.until(lambda: reads(rig) > 1)
    before, end = reads(rig), time.monotonic() + 1.0
    while time.monotonic() < end:
        rig.fake.foot_value(1, 1, time.monotonic() % 1)
        time.sleep(0.05)
    assert reads(rig) - before <= 14                    # (an empty place takes two)
    rig.fake.foot_value(1, 1, 0.5)
    assert rig.known()


def test_the_loaded_presets_other_snapshots_are_told(rigs):
    rig = rigs(irs=IRS, presets={(0, 0): preset((IR, 3), held=4)})
    rig.listed()
    assert rig.last('state')['slotsPlayed'] == [3, 4]


def test_a_question_that_was_replaced_is_void_and_the_new_one_stands(rigs):
    rig = rigs(irs=IRS, presets={(0, 0): preset((10, 1)), (1, 7): preset((IR, 3), held=4)})
    rig.known()
    rig.ask('clear', {'slots': [3]})
    first = rig.until(lambda: asks(rig))[0]
    rig.ask('clear', {'slots': [4]})
    rig.until(lambda: len(asks(rig)) == 2)
    rig.ask('chosen', {'kind': 'answer', 'id': first['id'], 'button': 0})
    answer(rig, 0)
    rig.until(lambda: cleared(rig) == [4])


def test_what_changed_while_the_question_stood_is_asked_again(rigs):
    rig = rigs(irs=IRS, presets={(0, 0): preset((10, 1)), (1, 7): preset((IR, 3))})
    rig.known()
    rig.ask('clear', {'slots': [3]})
    rig.until(lambda: asks(rig))
    rig.session.client.write_stored_preset(0, 9, 'Mine', preset((IR, 3)))
    rig.until(lambda: (0, 9) in uses(rig.posts('usage')[-1]))
    rig.known()
    answer(rig, 0)
    assert '2 presets use it' in rig.until(lambda: len(asks(rig)) == 2 and asks(rig)[1])['text'] and cleared(rig) == []


@pytest.mark.parametrize("blank", [False, True])
def test_a_named_preset_that_reads_as_empty_or_blank_is_not_taken_for_an_unused_place(rigs, blank):
    rig = rigs(irs=IRS, presets={(0, 0): preset((10, 1)), (0, 5): preset((IR, 2))})
    rig.known()
    rig.fake.serve(Service.LIBRARIAN, Lib.READ_PRESET, lambda p: samples.tiny(rig.fake.blank) if blank else None)
    rig.area._use.stored(0, 5)
    told = rig.until(lambda: rig.posts('usage')[-1]['read']['unread'] and rig.known())
    assert told['read']['unread'] == [{'setlist': 0, 'preset': 5, 'name': 'Preset 5'}]
    rig.ask('clear', {'slots': [2]})
    assert 'could not be read' in rig.until(lambda: asks(rig))[-1]['detail'] and cleared(rig) == []


def test_another_part_gets_all_presets_from_the_same_reading(rigs):
    rig = rigs(irs=IRS, presets={(0, 0): preset((10, 1)), (0, 5): preset((IR, 2)), (1, 7): preset((IR, 3))})
    use, client = rig.area._use, rig.session.client
    rig.until(lambda: rig.session.view.connected)
    with rig.area._jobs.asked():               # (what the user asked for waits for the reading: neither stands still)
        begun = time.monotonic()
        found = use.every(client, threading.Event())
        assert time.monotonic() - begun < 5
    assert [(r.setlist, r.number, r.name) for r in found] == [(0, 0, 'Preset 0'), (0, 5, 'Preset 5'), (1, 7, 'Preset 7')]
    assert all(r.blob == rig.fake.presets[r.setlist, r.number].blob for r in found)
    before = reads(rig)
    assert use.every(client, threading.Event()) == found and reads(rig) == before
    rig.fake.presets[0, 5] = StoredPreset('Another', preset((IR, 4)))       # (at the unit, and not told)
    assert next(r for r in use.every(client, threading.Event()) if r.number == 5).name == 'Another'
    assert reads(rig) - before == 1


def test_nobody_waits_for_ever_for_a_reading_that_stands_still(rigs, monkeypatch):
    monkeypatch.setattr(iruse, 'STUCK', 0.3)
    rig = rigs(irs=IRS, presets={(0, 0): preset((10, 1))})
    rig.known()
    monkeypatch.setattr(iruse.IrUse, 'complete', property(lambda self: False))
    rig.area._use._total += 1                    # (one place more than will ever be read)
    rig.area._use._reading = (9, 9)
    assert rig.area._use.every(rig.session.client, threading.Event()) is None
