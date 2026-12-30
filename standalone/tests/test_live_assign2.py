"""The live script itself, on FakeFloor: every step is tried, and everything is put back."""
import sys
from pathlib import Path

from hxhost.client import FloorClient

sys.path.insert(0, str(Path(__file__).parents[1] / 'live'))
import assign2
from test_live_assign1 import without_lane_b


def test_every_step_is_tried_and_all_is_put_back():
    fake, said = without_lane_b(), []
    stored = {place: (p.name, p.blob) for place, p in fake.presets.items()}
    client = FloorClient(fake.transport())
    client.connect()
    try:
        failed = assign2.main(client, said.append, settle=0.004)
    finally:
        client.close()
    assert [line for line in said if line.startswith('FAIL')] == [] and failed == 0
    assert len([line for line in said if line.startswith('ok   snapshot ') and ': snapshot 2 ' in line]) == 5
    assert [line.split(':')[0].split()[-2:] for line in said if 'not tried' in line] == [['path', '1']]     # (its one free block is an amp: no paste)
    assert {place: (p.name, p.blob) for place, p in fake.presets.items()} == stored and fake.buffer == fake.presets[0, 0].blob
