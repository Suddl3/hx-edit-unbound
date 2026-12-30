"""A path's two places for IRs and mic'd cabs, whatever its load: measured on a Floor (add refused with error -306)."""
from types import SimpleNamespace as Thing

import pytest

from hxhost.dspload import DspLoad, ir_places

IR, LONG, DUAL, CAB, PAN, AMP, OLD = range(1, 8)
MODELS = {number: Thing(symbol=symbol, base=symbol, load=2.5) for number, symbol in {
    IR: 'HD2_ImpulseResponse1024Mono', LONG: 'HD2_ImpulseResponse2048Mono', DUAL: 'HD2_ImpulseResponse1024DualStereo',
    CAB: 'HD2_CabMicIr_2x12SilverBell', PAN: 'HD2_CabMicIr_2x12SilverBellWithPan', AMP: 'HD2_AmpEssexA30', OLD: 'HD2_Cab1x12BlueBell'}.items()}


def preset(*blocks):
    """blocks: (dsp, model) or (dsp, model, cab)."""
    made = [Thing(dsp=b[0], model=b[1], cab=b[2] if len(b) > 2 else -1) for b in blocks]
    return Thing(blocks=lambda: made)


@pytest.mark.parametrize('model, places', [(IR, 1), (LONG, 2), (DUAL, 2), (CAB, 1), (PAN, 1), (AMP, 0), (OLD, 0)])
def test_what_a_model_takes(model, places):
    assert ir_places(MODELS[model].symbol) == places


@pytest.mark.parametrize('there, new, fits', [
    ([(0, IR)], (0, IR), True), ([(0, IR), (0, IR)], (0, IR), False), ([(0, CAB)], (0, IR), True),
    ([(0, PAN, PAN)], (0, IR), False), ([(0, IR)], (0, LONG), False), ([(0, LONG)], (0, CAB), False),
    ([(0, AMP, CAB), (0, IR)], (0, IR), False), ([(0, AMP, CAB)], (0, IR), True), ([(0, AMP, OLD), (0, IR)], (0, IR), True),
    ([(0, IR), (0, IR)], (1, IR), True), ([(0, IR), (0, IR)], (0, AMP), True)])
def test_a_path_holds_two(there, new, fits):
    said = DspLoad().refusal(preset(*there), preset(*there, new), MODELS)
    assert bool(said) is not fits
    if said:
        assert 'Path 1' in said and 'two' in said


def test_a_path_that_has_too_many_already_may_still_be_changed():
    three = [(0, IR)] * 3
    assert DspLoad().refusal(preset(*three), preset(*three[:2], (0, CAB)), MODELS) == ''
