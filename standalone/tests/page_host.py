"""A host for test_real_pages.py: shows presets from files, one for each number a page asks for, by the real page state and
page pack. Arguments: HX Edit's folder, our own folder, a JSON list of [file, grid place to select]."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parents[1]))
from hxhost import catalog, pagestate                       # noqa: E402
from hxhost.choices import Choices                          # noqa: E402
from hxhost.editor import module                            # noqa: E402
from hxhost.pagepack import PagePack, prepare               # noqa: E402
from hxhost.preset import Preset                            # noqa: E402
from hxhost.view import Place, SessionView                  # noqa: E402


def firmware():
    return module('floor_firmware').FloorFirmware(pedal=True, lite16=True, lite14=True, full=True, engine=True)


def main(hx_edit, own, shown):
    say = lambda line: print(json.dumps(line), flush=True)
    folder = prepare(hx_edit, Path(own) / 'catalog', firmware())
    pack, models = PagePack(folder, Choices(own), firmware()), catalog.read(folder)
    number, ready = 0, []

    def state():
        file, grid = shown[number]
        return pagestate.state(SessionView(connected=True, place=Place(0, number, f'Preset {number}'), selected=grid,
                                           preset=Preset.decode(Path(file).read_bytes())), models)
    for line in sys.stdin:
        asked = json.loads(line)
        if asked['type'] == 'ready':
            ready.append(asked['page'])
            for message in pack.first(asked['page'], state()):
                say(message)
        elif asked.get('name') == 'preset':
            number = asked['value']['number']
            for page in ready:
                say({'type': 'post', 'page': page, 'message': {'type': 'state', 'state': state()}})
        elif asked.get('name') in ('menu', 'exit'):
            say({'type': 'show', 'page': 'focus' if asked['name'] == 'menu' else 'workbench'})


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main(sys.argv[1], sys.argv[2], json.loads(Path(sys.argv[3]).read_text(encoding='utf-8')))
