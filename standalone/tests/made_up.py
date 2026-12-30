"""A FakeFloor with made-up presets in the Floor's own format, and a made-up catalog."""
from types import SimpleNamespace

import preset_samples as samples
from fakefloor import FakeFloor, PresetBlobs
from fakefloor.floor import StoredPreset


def pair():
    """Two different presets."""
    other = samples.sections()
    other[0][22][1] = samples.block(13, 0.5, 0.5, 1)
    return samples.blob(), samples.blob(other)


def floor(tools=None):
    tools, (one, two) = tools or PresetBlobs(), pair()
    fake = FakeFloor(tools, {(0, 0): StoredPreset('First', one), (0, 1): StoredPreset('Second', two),
                             (1, 3): StoredPreset('Elsewhere', two)}, tools.blank(one))
    return fake


class MadeCatalog:
    """As much of catalog.Catalog as page requests need: every model has the values p0, p1, ..."""

    def __init__(self):
        self.ids = tuple(f'p{n}' for n in range(8))

    def get(self, number):
        return SimpleNamespace(id=number, base=f'M{number}', value_ids=self.ids, index_of=self.ids.index)

    __getitem__ = get

    def find(self, symbol, stereo=False):
        return self.get(symbol)
