"""The catalog's count of a DSP against the Floor's own figure, in a recording; and every block the picker offers."""
import pytest
import real_data
from hxhost import catalog, wire
from hxhost.dspload import counted
from hxhost.preset import Preset
from hxhost.protocol import K
from recorded import blobs, messages


@pytest.fixture(scope='module')
def models():
    return catalog.load(real_data.path_of('HX_EDIT_DIR'))


def test_the_floors_figure_after_a_load(models):
    path = real_data.path_of('HXU_TEST_RECORDING')
    preset = Preset.decode(next(blob for _, way, blob in blobs(path) if way == 'in'))
    said = None
    for _, way, body in messages(path):
        try:
            found = wire.unpack(body)
        except Exception:
            continue
        result = found.get(K.RESULT) if isinstance(found, dict) else None
        if way == 'in' and isinstance(result, dict) and K.LOADS in result:
            said = result[K.LOADS]
            break
    assert said and round(100 * counted(preset, models, 0)) == said[0] and said[1] == 0
    assert not any(b.dsp for b in preset.blocks())


def test_most_models_of_the_picker_can_be_made(models):
    offered = [s for l in models.lists for f in l['folders'] for s in f['models']]
    bad = []
    for symbol in offered:
        try:
            models.body(models.find(symbol).id)
        except KeyError:
            bad.append(symbol)
    print(len(offered), sorted(bad))
    assert offered and all(any(word in s for word in ('Looper', 'Send', 'Return', 'FXLoop')) for s in bad)
