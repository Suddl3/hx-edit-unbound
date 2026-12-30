"""HX Edit's own export of the test presets, the measure for what the pages are shown: HXU_TEST_BUNDLE, a bundle (.hlb) of
the same Floor as HXU_TEST_PRESETS, whose files are <setlist>_<number, three digits>.bin. Tests skip without them."""

import base64
import functools
import json
import zlib

from hxhost.preset import Preset
import real_data


@functools.lru_cache(None)
def pairs():
    """((setlist, number), HX Edit's "tone", the preset read) of every preset in both."""
    folder, bundle = real_data.path_of('HXU_TEST_PRESETS'), real_data.path_of('HXU_TEST_BUNDLE')
    packed = json.loads(bundle.read_text(encoding='utf-8'))['encoded_data']
    out = []
    for setlist, content in enumerate(json.loads(zlib.decompress(base64.b64decode(packed)))['setlists']):
        for number, entry in enumerate(content['presets']):
            file = folder / f'{setlist}_{number:03d}.bin'
            if entry.get('tone') and file.exists():
                out.append(((setlist, number), entry['tone'], Preset.decode(file.read_bytes())))
    return tuple(out)
