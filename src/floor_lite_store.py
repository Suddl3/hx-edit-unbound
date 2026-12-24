"""NAM Lite captures as files of the Floor's capture store (kinds 2 Lite and 3 Pedal: floor_store_contract).

Every Lite variant is the same 2,048-word image a User IR slot holds: the 8,192-byte data chunk of the converted WAV
(floor_capture). The store file is those bytes, unchanged (no HX Edit clamp or fade on this path), so a payload read
back from an IR slot is already a store file and needs no .nam (the migration, floor_lite_migration).

Its capture id is content-addressed (the firmware's store design): the first 16 bytes of the SHA-256 of the 8,192-byte
payload. So the Full of a .nam (cid = its .nam's SHA-256) and each Lite variant of it (different words 4 / 7) are
different captures on the Floor, and a file read back identifies itself. The library knows a payload by another id, its
contentId (floor_inventory.inspect_payload: the SHA-256 of the WAV format words and the samples): content_id.

Nothing here talks to the Floor.
"""

from hashlib import sha256
import math
import re
from pathlib import Path
import struct
import tempfile
import zlib

import floor_capture
from floor_store_contract import (KIND_FULL, KIND_LITE, KIND_PEDAL, LITE_PLEN, LITE_VARIANTS, PAYLOAD_REVERSED, VARIANTS)

FMT = struct.pack('<HHIIHH', 3, 1, 48000, 192000, 4, 32)      # the WAV format of every converted capture
SIGNATURE = floor_capture.SIGNATURE
A2_WORDS, PEDAL_WORDS = floor_capture.A2_WORDS, floor_capture.PEDAL_WORDS
FLOAT_BOUND = 1e4               # the firmware's COMMIT check of a kind 2 / 3 payload
NAME_LIMIT = 63                 # bytes of a store name (StoreClient cuts it there too)
CONVERT_TIMEOUT = 30.0

# The words of each variant, as the editor's pages say them
# (each named by the block that plays it, as the pages name them: engine_badge.js ENGINE_STORE_NAMES)
VARIANT_NAMES = {'full': 'Full', 'original': 'A2 Lite', 'light16': 'Lite 16', 'light14': 'Lite 14', 'pedal': 'Pedal'}
# The library's version key of each Lite variant (nam_library.VERSIONS); the original is the entry itself
VERSION_OF = {'original': None, 'light16': 'light16', 'light14': 'light14', 'pedal': 'pedal'}
# The block that plays a variant (floor_firmware's symbols): the picker shows a block the captures of its own kind
VARIANT_BLOCKS = {'full': 'HD2_AmpNAMA2Full', 'original': 'HD2_AmpNAMLite', 'light16': 'HD2_AmpNAMLite16',
                  'light14': 'HD2_AmpNAMLite14', 'pedal': 'HD2_AmpNAMPedal'}

# The launcher sets this to its helix-lt-nam tools/nam2ir.py (start-hx-edit-nam.pyw CONVERTER); converter_path() looks
# where the launcher looks when it is not set.
CONVERTER = None


class LiteStoreError(ValueError):
    """A capture that cannot be a store file of the variant asked for: the words say why (shown on its row)."""


class LiteConvertUnavailable(RuntimeError):
    """The conversion could not run now: helix-lt-nam's nam2ir is missing (missing True) or did not finish in time. Not the
    capture's fault, so not a LiteStoreError: a queued send keeps its place for the next start (as the Full's does when
    its converter is missing); a click is refused with the words (floor_capture_store._queue_lite_action)."""

    def __init__(self, words, missing=False):
        super().__init__(words)
        self.missing = missing


CONVERTER_MISSING = 'Needs the helix-lt-nam converter beside the editor (tools/nam2ir.py)'


def content_id(payload):
    """The library's contentId of a payload (floor_inventory.inspect_payload of its WAV): 64 hex digits."""
    return sha256(FMT + bytes(payload)).hexdigest()


def lite_cid(payload):
    """The Floor's capture id of a Lite / Pedal store file: the first 16 bytes of the payload's SHA-256."""
    return sha256(bytes(payload)).digest()[:16]


def wav_cid(path):
    """lite_cid of a converted capture WAV's payload, or None when the file is not one."""
    try:
        return lite_cid(payload_of_wav(Path(path).read_bytes(), Path(path).name))
    except (OSError, ValueError):
        return None


def payload_of_wav(raw, name='capture'):
    """The 8,192-byte payload of a converted capture WAV (bytes)."""
    start = floor_capture._capture_offset(bytes(raw), name)
    return bytes(raw[start:start + LITE_PLEN])


def _words(payload):
    return struct.unpack_from('<8I', payload)


def _layers(payload):
    return struct.unpack_from('<f', payload, 28)[0]


def variant_of(payload):
    """Which variant a payload is by its own header words: 'pedal' (word 4 = 627/1024), 'light16' / 'light14' (word 7
    = 16/32 / 14/32), 'original' (word 7 = 0 or 23/32), None for anything else."""
    if not isinstance(payload, (bytes, bytearray)) or len(payload) != LITE_PLEN:
        return None
    words = _words(payload)
    if words[:3] != SIGNATURE:
        return None
    if words[4] == PEDAL_WORDS:
        return 'pedal'
    if words[4] != A2_WORDS:
        return None
    return {0.0: 'original', 23 / 32: 'original', 16 / 32: 'light16', 14 / 32: 'light14'}.get(_layers(payload))


# Where each of the A2 Lite's 23 layers sits in a payload (IR word order; hx-unbound-floor tools/sharc/nam_lite.py
# stream and ir_samples): 8 header words, the rechannel (3), the head (bias + 48), its scale, then the layers, each
# 18 + 9 * kernel words (nam_pack.KERNEL), 1,871 weights in all; then the silence state.
KERNEL = (6,) * 14 + (15, 15) + (6,) * 7
LAYERS_AT = 8 + 3 + 49 + 1


def _layer_start(layer):
    return LAYERS_AT + sum(18 + 9 * k for k in KERNEL[:layer])


def trained_for(payload, variant):
    """Whether a Lite 16 / Lite 14 payload is a trained copy: every weight of its layers past 16 (or 14) is zero, as
    nam_refine --layers leaves them (floor_capture.mark_layers). An A2 Lite merely marked as Lite 16 keeps all 23 layers
    and plays on a Lite 16 block as another sound (the volume steps heard on the owner's Floor, 2026-12-21). True for
    every other variant."""
    layers = {'light16': 16, 'light14': 14}.get(variant)
    if layers is None:
        return True
    start, end = _layer_start(layers), _layer_start(len(KERNEL))
    return all(value == 0.0 for (value,) in struct.iter_unpack('<f', bytes(payload)[4 * start:4 * end]))


UNTRAINED = 'Not a trained {name}: its layers {first} to 23 are not empty (an A2 Lite marked as {name}?). Make the {name} again.'


def check_payload(payload, variant):
    """Raise LiteStoreError unless payload is a store file of this variant: the firmware's COMMIT check, made before
    anything is sent (signature, word 4 of its kind, its layer mark, the scale, every word finite and within
    FLOAT_BOUND, a Pedal's words 6 and 7 zero)."""
    if variant not in LITE_VARIANTS:
        raise LiteStoreError(f'Not a NAM Lite version: {variant}')
    if not isinstance(payload, (bytes, bytearray)) or len(payload) != LITE_PLEN:
        raise LiteStoreError('Not a NAM Lite capture (8,192 bytes needed)')
    words = _words(payload)
    if words[:3] != SIGNATURE:
        raise LiteStoreError('Not a NAM Lite capture')
    if not (0x3F800000 <= words[3] <= 0x42800000 and words[3] & 0x007FFFFF == 0):
        raise LiteStoreError('Not a NAM Lite capture: invalid scale')
    if variant == 'pedal':
        if words[4] != PEDAL_WORDS or words[6] or words[7]:
            raise LiteStoreError('Not a NAM Pedal model')
    elif words[4] != A2_WORDS:
        raise LiteStoreError('A NAM Pedal model is not a Lite capture' if words[4] == PEDAL_WORDS
                             else 'This NAM format needs firmware outside the Floor A2 Lite profile')
    elif variant_of(payload) != variant:
        raise LiteStoreError(f'Marked for another layer count than {VARIANT_NAMES[variant]}')
    elif not trained_for(payload, variant):
        raise LiteStoreError(UNTRAINED.format(name=VARIANT_NAMES[variant], first={'light16': 17, 'light14': 15}[variant]))
    for (value,) in struct.iter_unpack('<f', payload):
        if not math.isfinite(value) or abs(value) > FLOAT_BOUND:
            raise LiteStoreError('Not a NAM Lite capture: a value out of range')


def marked(payload, variant):
    """The payload with a Light / Lighter variant's layer mark (word 7 = layers/32) when the converter left word 7 at 0,
    as floor_capture.mark_layers does to a file; any other variant and a payload already marked come back unchanged.
    An untrained payload (its layers past the mark not empty: trained_for) is never marked: LiteStoreError."""
    payload = bytes(payload)
    layers = VARIANTS[variant][1] if variant in ('light16', 'light14') else None
    if layers is None or struct.unpack_from('<I', payload, 28)[0] != 0:
        return payload
    if not trained_for(payload, variant):
        raise LiteStoreError(UNTRAINED.format(name=VARIANT_NAMES[variant], first=layers + 1))
    return payload[:28] + struct.pack('<f', layers / 32) + payload[32:]


def store_payload(payload):
    """The bytes that go on the wire for a payload in the IR slot's word order (floor_store_contract.PAYLOAD_REVERSED)."""
    if not PAYLOAD_REVERSED:
        return bytes(payload)
    return b''.join(reversed([payload[i:i + 4] for i in range(0, len(payload), 4)]))


def ir_payload(stored):
    """store_payload undone: a stored file's bytes in the IR slot's word order."""
    return store_payload(stored)                # (a word reversal is its own inverse)


def store_name(name):
    """A store name: the capture's name, at most NAME_LIMIT bytes of whole letters."""
    data = str(name or '').encode('utf-8', 'replace')[:NAME_LIMIT]
    return data.decode('utf-8', 'ignore')


def store_file(payload, variant, name):
    """(raw, meta) for StoreClient.upload: raw = the wire bytes, meta = {cid, name, crc32, kind, layers, variant,
    content}. The payload is checked first (check_payload)."""
    check_payload(payload, variant)
    raw = store_payload(payload)
    kind, layers = VARIANTS[variant]
    return raw, {'cid': lite_cid(payload), 'name': store_name(name), 'crc32': zlib.crc32(raw) & 0xFFFFFFFF,
                 'kind': kind, 'layers': layers, 'variant': variant, 'content': content_id(payload)}


def converter_path():
    """helix-lt-nam's tools/nam2ir.py: CONVERTER when the launcher set it, else where the launchers look: beside this
    file (the Mac app bundles helix-lt-nam in its Resources, with the modules), then a folder up and two (Windows)."""
    if CONVERTER is not None:
        return Path(CONVERTER)
    root = Path(__file__).resolve().parent
    for base in (root, root.parent, root.parent.parent):
        candidate = base / 'helix-lt-nam' / 'tools' / 'nam2ir.py'
        if candidate.is_file():
            return candidate
    return root.parent.parent / 'helix-lt-nam' / 'tools' / 'nam2ir.py'


def source_path(library, identity, variant):
    """The file a variant is made from: the original's own file (.nam, or a kept WAV), a Light / Lighter version's .nam,
    the Pedal's kept .wav. LiteStoreError when the library has none."""
    if variant not in LITE_VARIANTS:
        raise LiteStoreError(f'Not a NAM Lite version: {variant}')
    entry = library._read().get(identity)
    if not isinstance(entry, dict):
        raise LiteStoreError('That capture is not in the library')
    key = VERSION_OF[variant]
    if key is None:
        path = library._source(identity, entry)[0]
    else:
        versions = entry.get('versions') if isinstance(entry.get('versions'), dict) else {}
        if key not in versions:
            raise LiteStoreError(f'This capture has no {VARIANT_NAMES[variant]} version yet')
        path = library.version_path(identity, key)
    if not path.is_file():
        raise LiteStoreError('The capture file is gone')
    return path


def payload_from_file(path, variant, *, converter=None, workspace=None, timeout=CONVERT_TIMEOUT):
    """The variant's payload from its source file: a converted WAV as it is, a .nam through helix-lt-nam's nam2ir (the
    same child process the IR import uses, nam_convert.convert_batch, given `timeout` seconds), then the Light / Lighter
    layer mark."""
    path = Path(path)
    if path.suffix.lower() == '.wav':
        payload = payload_of_wav(path.read_bytes(), path.name)
    elif path.suffix.lower() == '.nam':
        import nam_convert
        converter = Path(converter) if converter is not None else converter_path()
        if not converter.is_file():
            raise LiteConvertUnavailable(CONVERTER_MISSING, missing=True)
        with tempfile.TemporaryDirectory(prefix='lite-store-', dir=workspace) as folder:
            try:
                wav = Path(nam_convert.convert_batch([path], folder, converter, timeout=timeout)[0])
            except nam_convert.ConversionTimeout as error:         # (slow now, not refused: tried again later)
                raise LiteConvertUnavailable(str(error).split('\n\n')[-1]) from None
            except FileNotFoundError:
                if not path.is_file():
                    raise LiteStoreError('The capture file is gone') from None
                raise LiteConvertUnavailable(CONVERTER_MISSING, missing=True) from None
            except ValueError as error:                             # nam2ir's own refusal: this capture, for good
                raise LiteStoreError(str(error).split('\n\n')[-1] or 'Unsupported capture') from None
            payload = payload_of_wav(wav.read_bytes(), path.name)
    else:
        raise LiteStoreError(f'Not a capture file: {path.name}')
    return marked(payload, variant)


def from_library(library, identity, variant, *, converter=None, workspace=None, timeout=CONVERT_TIMEOUT):
    """(raw, meta) of one capture's variant, from the library: its source file converted (payload_from_file, in at most
    `timeout` seconds), checked and named after the capture."""
    path = source_path(library, identity, variant)
    payload = payload_from_file(path, variant, converter=converter, workspace=workspace, timeout=timeout)
    name = (library._read().get(identity) or {}).get('name') or path.stem
    return store_file(payload, variant, name)


def kind_name(kind, layers=None):
    """The words for a LIST entry's kind (and layer byte): Full, A2 Lite, Lite 16, Lite 14, Pedal, or 'Kind N'."""
    if kind == KIND_LITE:
        return {16: 'Lite 16', 14: 'Lite 14'}.get(layers, 'A2 Lite')       # (0: the original)
    if kind == KIND_PEDAL:
        return 'Pedal'
    return 'Full' if kind in (None, 1) else f'Kind {kind}'


def holds(listed, number, cid, variant):
    """Whether a store LIST ([StoreEntry]) shows this capture at this number: the file there has its store id (cid: 16
    bytes or 32 hex digits) and the kind of its variant, and is sound. What a block is set to only after this (Put on
    block, the Workbench's Clear of an old IR slot). The store id is the payload's own hash, word 7 (the layer count)
    included, so it fixes the variant; the layer byte (floor_store_contract.split_kind) only refuses when it names
    another variant (0, or none: not used against it)."""
    if isinstance(cid, str):
        cid = bytes.fromhex(cid) if re.fullmatch('[0-9a-fA-F]{32}', cid) else None
    if not isinstance(cid, (bytes, bytearray)) or len(cid) != 16 or variant not in VARIANTS:
        return False
    entry = next((e for e in listed or () if getattr(e, 'idx', None) == number), None)
    if entry is None or bytes(getattr(entry, 'cid', b'')) != bytes(cid) or getattr(entry, 'state', 'ok') != 'ok':
        return False
    kind = getattr(entry, 'kind', None)
    if (kind if kind is not None else KIND_FULL) != VARIANTS[variant][0]:
        return False
    named = variant_of_entry(kind, getattr(entry, 'layers', None))
    return named == variant or (kind == KIND_LITE and getattr(entry, 'layers', None) in (0, None))


def variant_of_entry(kind, layers):
    """The variant a LIST entry's kind and layer byte name ('full', 'original', 'light16', 'light14', 'pedal'), or None: a
    kind, or a Lite layer byte, the firmware does not take (byte 0 is the original's; none at all names nothing)."""
    if kind in (None, 1):
        return 'full'
    if kind == KIND_PEDAL:
        return 'pedal'
    if kind == KIND_LITE:
        return {0: 'original', 16: 'light16', 14: 'light14'}.get(layers)
    return None

