"""A made-up catalog of real Model objects, and Shown for it: every name and number here is invented but the NAM blocks' and the IR's."""
from fakefloor.presets import PresetBlobs
from hxhost import pagestate
from hxhost.catalog import Catalog, Model

KNOBS = ('Index', 'Drive', 'Bass')


def model(number, symbol, load=5.0, base=None, stereo=None, kind=1, ids=('p0', 'p1', 'p2'), defaults=(0.5, 0.5, 3), cab=None, **more):
    return Model(number, symbol, base or symbol, symbol, 'Made', load, stereo, kind, ids, defaults, (), cab, **more)


def models():
    nam = [model(300 + n, s, load, kind=17, ids=KNOBS, defaults=(1, 0.5, 0.5)) for n, (s, load) in enumerate(
        (('HD2_AmpNAMLite', 32.5), ('HD2_AmpNAMLite16', 32.5), ('HD2_AmpNAMA2Full', 1.0), ('HD2_AmpNAMEngine', 75.0)))]
    rest = [model(10, 'One'), model(11, 'Two'), model(12, 'Three'), model(13, 'Four'), model(20, 'Delay', kind=8),
            model(41, 'Amp', 20.0, kind=17, cab=60, legacy_cab=61), model(60, 'Cab', 2.5, kind=31), model(61, 'OldCab', 1.5, kind=15), model(70, 'EchoMono', base='Echo', stereo=False),
            model(71, 'EchoStereo', base='Echo', stereo=True), model(72, 'Odd', kind=None), model(73, 'Huge', 80.0),
            model(152, 'HD2_LooperMono', base='HD2_Looper', stereo=False, kind=22, ids=('p0', 'p1', 'p2', 'p3'), defaults=(0.0, 0.0, 20.0, 20000.0)),
            model(504, 'HD2_LooperOneMono', base='HD2_LooperOne', stereo=False, kind=22, seen=False),
            model(257, 'SplitY'), model(151, 'Join'),
            model(320, 'HD2_ImpulseResponse1024', kind=19, ids=('Index', 'Level'), defaults=(1, 0.0))]
    return Catalog({m.id: m for m in nam + rest}, [], {})


class Shown:
    """The real page state over the made-up models."""

    def __init__(self):
        self.models = models()
        names = sorted({m.base for m in self.models.models.values()} - {'HD2_AmpNAMEngine', 'SplitY', 'Join'})
        self._catalog = {'forms': self.models.forms, 'models': {m.base: {'params': [], 'bypass': True} for m in self.models.models.values()}, 'controls': {},
                         'lists': [{'name': 'All', 'folders': [{'name': 'x', 'models': names}]},
                                   {'name': 'Amp+Cab', 'cab': True, 'folders': [{'name': 'x', 'models': ['Amp']}]}]}

    def catalog(self):
        return self._catalog

    def state(self, view):
        return pagestate.state(view, self.models, captures=[{'slot': 7, 'name': 'Mine', 'icon': None, 'gear': 'amp'}])

    def target(self, view, dsp, id):
        return pagestate.grid_of(view, dsp, id), pagestate.half_of(view, dsp, id)

    def param(self, view, dsp, id, key):
        return pagestate.param_of(view, self.models, dsp, id, key)

    def first(self, page, state):
        return [{'type': 'post', 'page': page, 'message': {'type': 'state', 'state': state}}] if state else []

    def follow(self, firmware):
        return []

    def keep(self, name, value):
        return None


def blobs(catalog=None):
    """A Floor that knows these models. Its first value of a new block is not the catalog's default."""
    catalog = catalog or models()

    def element(number, cab, kind, on):
        body = catalog.body(number, cab if cab != -1 else None)
        body[20][10] = on
        values = body[20][7 if body[19] == 7 else 11][4]
        if isinstance(values[0], float):
            values[0] = 0.125
        return body
    return PresetBlobs(element)
