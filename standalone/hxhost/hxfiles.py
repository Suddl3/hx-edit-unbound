"""HX Edit's files of presets: one (.hlx), a setlist (.hls), a bundle of all eight (.hlb). Reading and writing, on this PC only.

They are JSON. A setlist's and a bundle's content is packed: zlib, then Base64, with its length and CRC-32 beside it. HX Edit
writes 0.5 as 0.50 and six digits of a float; what it reads is not bound to that.
The metronome of a preset is in no file of HX Edit's: here it stands in the preset's "meta" under a name of our own. So do the
bytes of damaged presets in the "meta" of a backup's setlist, whose own list has their places empty.
The presets of an HX Stomp, HX Stomp XL and HX Effects are translated (otherdevices.py) and refused where a path of the Floor is too small for them.
"""
from __future__ import annotations

import base64
import json
import re
import time
import zlib
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from . import dspload, otherdevices
from .catalog import Catalog
from .preset import Preset
from .tone import ToneError, preset_of, tone_of

FLOOR, VERSION = 2162689, 0x03800000
FAMILY = {FLOOR: 'Helix Floor', 2162690: 'Helix Rack', 2162692: 'Helix LT', 2162944: 'Helix Native'}      # their presets fit the Floor
REFUSED = {2162945: 'HX Native'}
APPLICATION = {'application': 'HX Edit', 'appversion': 0x03820000}      # (whose format this is; not known to be checked)
PRESET, SETLIST, BUNDLE = 'L6Preset', 'L6Setlist', 'L6PresetBundle'
SETLISTS, PRESETS = 8, 128
METRONOME = 'hx_unbound_metronome'
DAMAGED = 'hxu_damaged'
LARGEST = 256 << 20                                         # bytes unpacked; a full bundle has 11 MB


class FileProblem(ValueError):
    """The file cannot be used. The text says why, for the player."""


@dataclass(frozen=True)
class FilePreset:
    """A preset as a file holds it."""
    name: str
    tone: dict = field(repr=False)
    build: str = ''
    metronome: Optional[bytes] = None
    device: int = FLOOR

    @classmethod
    def of(cls, name: str, blob: bytes, catalog: Catalog) -> 'FilePreset':
        """From the Floor's bytes. ToneError if they hold what a file cannot."""
        preset = Preset.decode(blob)
        return cls(name, tone_of(preset, catalog), str(preset.value((7, 37), '')).rstrip('\0'), preset.metronome)

    def preset(self, catalog: Catalog) -> tuple[Preset, list[str]]:
        """(the preset for the Floor, what the player should know). ToneError if the Floor cannot have it."""
        if type(self.device) is not int:
            raise ToneError('the file does not say of which device its preset is')
        if self.device in otherdevices.DEVICES:
            tone, note = otherdevices.translated(self.tone, self.device, catalog)
            made, notes = preset_of(tone, catalog, self.build, self.metronome)
            if why := dspload.too_full(made, catalog):
                raise ToneError(why)
            return made, [note, *notes]
        if self.device not in FAMILY:
            raise ToneError(f'it is a preset of the {REFUSED[self.device]}, not of a Helix Floor' if self.device in REFUSED else
                            f'it is a preset of a device this program does not know (number {self.device}), not of a Helix Floor')
        made, notes = preset_of(self.tone, catalog, self.build, self.metronome)
        return made, [note for note in (otherdevices.doubt(self.tone, self.device), *notes) if note]

    def entry(self, **more: Any) -> dict:
        meta = {'name': self.name, 'build_sha': self.build, **more}
        if self.metronome:
            meta[METRONOME] = self.metronome.hex()
        return {'device': FLOOR, 'device_version': VERSION, 'meta': meta, 'tone': self.tone}

    @classmethod
    def read(cls, entry: Any, device: Any = FLOOR) -> Optional['FilePreset']:
        """None for an empty place. device: whose it is where the entry does not say."""
        if not isinstance(entry, dict) or not entry.get('tone'):
            return None
        meta = entry.get('meta') or {}
        try:
            metronome = bytes.fromhex(meta[METRONOME]) if meta.get(METRONOME) else None
        except (TypeError, ValueError):
            metronome = None
        name = meta.get('name')                             # ('' is a name: a stored preset can have it)
        return cls('New Preset' if name is None else str(name), entry['tone'], str(meta.get('build_sha') or ''), metronome, entry.get('device', device))


@dataclass(frozen=True)
class FileSetlist:
    name: str
    presets: tuple                                          # 128 of FilePreset or None
    damaged: dict = field(default_factory=dict, repr=False)     # {place: (name, bytes)} of what is no whole preset; None among the presets

    def entry(self, damaged: bool = False) -> dict:
        """damaged: with the bytes of those too."""
        held = {str(place): {'name': name, 'data': blob.hex()} for place, (name, blob) in self.damaged.items()} if damaged else {}
        return {'meta': {'name': self.name, **({DAMAGED: held} if held else {})}, 'presets': [preset.entry() if preset else {} for preset in self.presets]}

    @classmethod
    def read(cls, entry: Any, device: Any = FLOOR) -> 'FileSetlist':
        if not isinstance(entry, dict) or not isinstance(entry.get('presets'), list) or len(entry['presets']) > PRESETS:
            raise FileProblem('The file holds no setlist.')
        found = tuple(FilePreset.read(preset, device) for preset in entry['presets'])
        meta = entry.get('meta') or {}
        return cls(str(meta.get('name') or ''), found + (None,) * (PRESETS - len(found)), _damaged(meta.get(DAMAGED)))


def _damaged(held: Any) -> dict:
    try:
        return {int(place): (str(one['name']), bytes.fromhex(one['data'])) for place, one in (held or {}).items() if 0 <= int(place) < PRESETS}
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise FileProblem('The file is damaged.') from error


def file_name(name: str, fallback: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f\ud800-\udfff]', '_', name).strip(' .') or fallback


def unused(folder: Path, name: str, suffix: str = '') -> Path:
    """This name in the folder, or with a number behind it if there is one."""
    found, number = folder / f'{name}{suffix}', 1
    while found.exists():
        number += 1
        found = folder / f'{name} {number}{suffix}'
    return found


def text_of(data: Any) -> bytes:
    """JSON in HX Edit's layout. Bytes of a name that are no UTF-8 (wire.from_name) stand in it as \\udcxx."""
    text = json.dumps(data, indent=1, separators=(',', ' : '), sort_keys=True, ensure_ascii=False, allow_nan=False) + '\n'
    return re.sub('[\ud800-\udfff]', lambda found: f'\\u{ord(found[0]):04x}', text).encode('utf-8')


def json_of(data: bytes) -> dict:
    try:
        found = json.loads(data.decode('utf-8-sig', 'replace'))
    except (ValueError, RecursionError) as error:
        raise FileProblem('The file is damaged, or no file of HX Edit.') from error
    if not isinstance(found, dict):
        raise FileProblem('The file is no file of HX Edit.')
    return found


def head(name: str, when: Optional[float] = None) -> dict:
    """The "meta" of a whole file."""
    return {**APPLICATION, 'device': FLOOR, 'device_version': VERSION, 'modifieddate': int(time.time() if when is None else when), 'name': name}


# ------------------------------------------------------------------------------------------------- writing

def write_preset(preset: FilePreset, when: Optional[float] = None) -> bytes:
    stamp = {key: value for key, value in head('', when).items() if key in ('application', 'appversion', 'modifieddate')}
    return text_of({'data': preset.entry(**stamp), 'meta': {'original': 0, 'pbn': 0, 'premium': 0}, 'schema': PRESET, 'version': 6})


def _packed(content: dict, schema: str, version: int, name: str, when: Optional[float]) -> bytes:
    raw = text_of(content)
    return text_of({'compression': {'crc32': zlib.crc32(raw), 'decompressed_size': len(raw), 'type': 'zlib'}, 'encoding': 'Base64',
                    'encoded_data': base64.b64encode(zlib.compress(raw, 9)).decode(), 'meta': head(name, when), 'schema': schema, 'version': version})


def write_setlist(setlist: FileSetlist, when: Optional[float] = None) -> bytes:
    return _packed(setlist.entry(), SETLIST, 2, setlist.name, when)


def write_bundle(name: str, setlists: Sequence[FileSetlist], when: Optional[float] = None) -> bytes:
    return _packed({'setlists': [setlist.entry() for setlist in setlists]}, BUNDLE, 1, name, when)


# ------------------------------------------------------------------------------------------------- reading

def _content(found: dict) -> dict:
    """A file's "data", unpacked where it is packed."""
    if 'encoded_data' not in found:
        content = found.get('data')
    else:
        try:
            packed, told = base64.b64decode(found['encoded_data']), found.get('compression') or {}
            unpacker = zlib.decompressobj()
            raw = unpacker.decompress(packed, LARGEST)
        except (TypeError, ValueError, zlib.error) as error:
            raise FileProblem('The file is damaged.') from error
        if not unpacker.eof or zlib.crc32(raw) != told.get('crc32', zlib.crc32(raw)):
            raise FileProblem('The file is damaged: its content does not match its checksum.')
        content = json_of(raw)
    if not isinstance(content, dict):
        raise FileProblem('The file is empty.')
    return content


def _of(data: bytes, schema: str, wanted: str) -> tuple[dict, Any]:
    """(a file's content, the device its head names)"""
    found = json_of(data)
    if found.get('schema') != schema:
        raise FileProblem(f'The file is not {wanted}.')
    about = found.get('meta')
    return _content(found), about.get('device', FLOOR) if isinstance(about, dict) else FLOOR


def read_preset(data: bytes) -> FilePreset:
    found = FilePreset.read(*_of(data, PRESET, 'a preset of HX Edit'))
    if found is None:
        raise FileProblem('The file holds no preset.')
    return found


def read_setlist(data: bytes) -> FileSetlist:
    return FileSetlist.read(*_of(data, SETLIST, 'a setlist of HX Edit'))


def read_bundle(data: bytes) -> list[FileSetlist]:
    content, device = _of(data, BUNDLE, 'a bundle of HX Edit')
    setlists = content.get('setlists')
    if not isinstance(setlists, list) or not 0 < len(setlists) <= SETLISTS:
        raise FileProblem('The file holds no setlists.')
    return [FileSetlist.read(entry, device) for entry in setlists]
