"""The live script itself, on FakeFloor: every step is tried, and everything is put back."""
import importlib.util
from pathlib import Path

import preset_samples as S
from hxhost.client import FloorClient
from hxhost.preset import Preset, node_of
from made_up import floor

PATH = Path(__file__).parents[1] / 'live' / 'assign1.py'
spec = importlib.util.spec_from_file_location('assign1', PATH)
assign1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(assign1)


def run(fake):
    said, client = [], FloorClient(fake.transport())
    client.connect()
    try:
        return assign1.main(client, said.append, settle=0.004), said, fake
    finally:
        client.close()


def without_lane_b():
    fake = floor()
    fake.relabel_after = 60                                           # (the names it makes up are not the presets')
    for place, stored in fake.presets.items():
        stored.blob = fake.blobs.clear(stored.blob, 33)
    fake.buffer = fake.presets[0, 0].blob
    return fake


def test_every_step_is_tried_and_all_is_put_back():
    fake = without_lane_b()
    stored = {place: (p.name, p.blob) for place, p in fake.presets.items()}
    failed, said, _ = run(fake)
    assert [line for line in said if line.startswith('FAIL')] == [] and failed == 0
    assert len([line for line in said if line.startswith('ok')]) > 50 and not [line for line in said if 'not tried' in line]
    assert {place: (p.name, p.blob) for place, p in fake.presets.items()} == stored
    assert fake.buffer == fake.presets[0, 0].blob and not fake.edited


def test_a_difference_is_said_with_its_path():
    fake = without_lane_b()
    fake.serve(6, 0x62, lambda p: None)                               # a colour the Floor does not take
    failed, said, _ = run(fake)
    at = said.index('FAIL snapshot: colour')
    assert failed == 1 and '(10, 10, 1, 12): ours 4 | Floor 0' in said[at + 1]


def test_an_edited_preset_is_left_alone():
    fake = floor()
    fake.edited = True
    failed, said, _ = run(fake)
    assert failed == 1 and len(said) == 1 and fake.edited


def test_uses_of_a_switch_in_another_order_are_accepted_and_said():
    ours = Preset.decode(S.blob())
    uses = ours.value((3, 8, 1))
    judge = assign1.Run.__new__(assign1.Run)
    judge.now = ours.replace((3, 8, 1), node_of(uses[::-1]))
    assert judge.compare(ours, True) == ([], ['uses in another order'])
    uses[0][15] = not uses[0][15]
    judge.now = ours.replace((3, 8, 1), node_of(uses[::-1]))
    left, _ = judge.compare(ours, True)
    assert [path[-1] for path, _, _ in left] == [15]


def test_controllers_of_a_source_in_another_order_are_accepted_and_said():
    ours = Preset.decode(S.blob())
    judge = assign1.Run.__new__(assign1.Run)
    judge.now = ours.replace((4, 1), node_of(ours.value((4, 1))[::-1]))
    assert judge.compare(ours, True) == ([], ['controllers in another order'])
