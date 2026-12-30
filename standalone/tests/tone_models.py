"""Models for the made-up preset of preset_samples.py, so that it can be written as a tone; the ends of the chain have their real names."""

from hxhost.catalog import Catalog, Model
import preset_samples as S

ENDS = {147: ('HD2_AppDSPFlow1Input', ('noiseGate', 'threshold', 'decay'), (False, -48.0, 0.5)),
        148: ('HD2_AppDSPFlow2Input', ('noiseGate', 'threshold', 'decay'), (False, -48.0, 0.5)),
        181: ('HD2_AppDSPFlowOutput', ('pan', 'gain'), (0.5, 0.0)),
        257: ('HD2_AppDSPFlowSplitY', ('BalanceA', 'BalanceB', 'bypass'), (0.5, 0.5, False)),
        151: ('HD2_AppDSPFlowJoin', ('A Level', 'A Pan', 'B Level', 'B Pan', 'B Polarity', 'Level'), (0.0, 0.5, 0.0, 0.5, False, 0.0))}


def model(number, symbol, ids, defaults, kind=1, base=None, stereo=None, others=(), seen=True):
    return Model(number, symbol, base or symbol, symbol, '', 1.0, stereo, kind, ids, defaults, (), others=others, seen=seen)


def catalog():
    found = [model(number, *row, kind=None) for number, row in ENDS.items()] + [
        model(10, 'SYN_ToneMono', ('Drive', 'Tone', 'Mode'), (0.5, 0.5, 1), base='SYN_Tone', stereo=False, others=(('Spread', 0.75),)),
        model(9, 'SYN_ToneStereo', ('Drive', 'Tone', 'Mode', 'Spread'), (0.5, 0.5, 1, 0.75), base='SYN_Tone', stereo=True),
        model(11, 'SYN_Two', ('Gain', 'Steps'), (0.5, 1)), model(12, 'SYN_One', ('Gain',), (0.5,)),
        model(20, 'SYN_Echo', ('Time', 'Mix', 'Sync', '@trails'), (0.5, 0.5, False, False), kind=8),
        model(41, 'SYN_Amp', ('Drive', 'Bass'), (0.5, 0.5), kind=17), model(60, 'SYN_Cab', ('Row', '@mic'), (1, 0.5), kind=15),
        model(380, 'HD2_AmpNAMLite', ('Index', 'Drive'), (1, 0.5), kind=17),
        model(504, 'SYN_LoopMono', ('Play', 'Cut'), (0.0, 20.0), kind=22, base='SYN_Loop', stereo=False, seen=False),
        model(505, 'SYN_LoopStereo', ('Play', 'Cut'), (0.0, 20.0), kind=22, base='SYN_Loop', stereo=True, seen=False),
        model(145, 'SYN_FXLoop', ('Send', 'Mix', '@trails'), (0.0, 1.0, False), kind=13, seen=False), model(232, 'SYN_Return', ('Mix',), (0.5,), kind=2, seen=False),
        model(708, 'SYN_TwoIRs', ('Index', 'Index_1'), (1, 1), kind=21, seen=False),
        model(72, 'SYN_Odd', ('Gain',), (0.5,), kind=None)]
    return Catalog({m.id: m for m in found}, [], {})


def sections():
    """preset_samples.py's, with its one command also in the snapshots, as the Floor keeps it."""
    parts = S.sections()
    for shot in parts[10][10]:
        shot[1] = shot[1] + [[23, False, [0, 0, 0, 0, 3, 1, 0]]]
    return parts
