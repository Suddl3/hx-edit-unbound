"""HX Edit's backup file (.hxb): every setlist, the IRs, Global Settings and favourites of a Floor.

48 bytes: "L6FA" turned round, 1, the table's place, 0, the number of its rows, 0, device, version, build, 0, the time, 0, each a
u32. Then the parts, each a zlib stream of level 9 but for two, and the table: 36 bytes a row, the part's tag turned round, then
u64 place and length, u32 packed, u64 length unpacked, u32 0. The parts: HXDI the device, DESC a description (not always there),
GLOB settings, I000... an IR by its slot (three hex digits) as a WAV, F000... a favourite, UMDS the user's own model defaults
(only read as far as to say how many have values, and never written: userdefaults.py), SLNM the setlists' names, SL00... the
setlists. All nine backups looked at are written again byte for byte. This editor's own user defaults stand in the "meta" of the
first setlist's part under a name of our own.

GLOB names the settings. Their numbers come from the order of the names in HX Edit, the Floor's menu, and one backup beside the
Floor's own answers of the same day; NOT_SURE are those that this does not settle.
"""
from __future__ import annotations

import struct
import time
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from . import irfile
from .hxfiles import FLOOR, PRESETS, SETLIST, SETLISTS, VERSION, FileProblem, FileSetlist, head, json_of, text_of
from .userdefaults import checked

MAGIC, ROW = b'AF6L', struct.Struct('<4sQQIQI')
HEAD = struct.Struct('<4s11I')
BUILD = 0x07D01F5E                                          # 3.80.0
PLAIN = ('HXDI', 'DESC', 'SLNM')                                    # parts that are not packed
LARGEST = 64 << 20                                          # bytes of one part, unpacked
IR_SLOTS = 128
DEFAULTS = 'hxu_defaults'
FAVOURITE = 'L6ModelFavorite'

# {part of GLOB: {name: (the Floor's settings group, number)}}
_SYSTEM = {name: number for first, names in (
    (0, 'QtrInstLine XLRInstLine FX1InstLine FX2InstLine FX3InstLine FX4InstLine DigitalOut SampleRate Phantom MIDIBaseChannel MIDIThru '
        'MIDIOverUSB MIDIPCSendReceive MIDIClockRXSource TempoSelect TempoGlobal TempoPreset FSTouchSelect FSPresetMode FSStompMode '
        'FSUpDownMode FSViewMode DisplayMainBrightness DisplayScribbleSelect DisplayScribbleContrast LEDRingBrightness TapTempoLEDMode '
        'PresetNumbering LastActivePreset LastActiveSetlist GuitarInZ GuitarPad MicPreGain VariaxSetting VariaxGlobalModel '
        'VariaxGlobalVolume VariaxGlobalTone VariaxGlobalLockControls VariaxGlobalTuning VariaxGlobalString1 VariaxGlobalString2 '
        'VariaxGlobalString3 VariaxGlobalString4 VariaxGlobalString5 VariaxGlobalString6 VariaxPresetModel VariaxPresetVolume '
        'VariaxPresetTone VariaxPresetLockControls VariaxPresetTuning VariaxPresetString1 VariaxPresetString2 VariaxPresetString3 '
        'VariaxPresetString4 VariaxPresetString5 VariaxPresetString6 VariaxPresetModelOrMag Pedal1Min Pedal1Max Pedal2Min Pedal2Max '
        'Pedal3Min Pedal3Max Pedal1PWM'),
    (65, 'TempoTapPitch FSPedal1Position SnapshotMode Pedal1Polarity Pedal2Polarity Pedal3Polarity FSPedal2Position FSPedal3Position '
         'SnapshotEdits LastHomeView Exp2Mode MIDIClockTxDest MIDIPCSend ShurikenStatus MIDIDuplicatePCSend QtrInputLine BypassType '
         'Exp1Jack Exp2Jack SnapshotLock TunerOutput TunerRefFreq TunerOffsets TunerString1 TunerString2 TunerString3 TunerString4 TunerString5'),
    (94, 'P33OutputLevel P33ExpFsTip P33ExpFsRing P33FS3Function P33FS4Function P33FS5Function TunerInput TunerDisplayType '
         'PedalPositionDisplay SnapshotReselect JoystickEncoder VariaxGlobalStringLevel1 VariaxGlobalStringLevel2 VariaxGlobalStringLevel3 '
         'VariaxGlobalStringLevel4 VariaxGlobalStringLevel5 VariaxGlobalStringLevel6 VariaxPresetStringLevel1 VariaxPresetStringLevel2 '
         'VariaxPresetStringLevel3 VariaxPresetStringLevel4 VariaxPresetStringLevel5 VariaxPresetStringLevel6 FSSwapUpDown'),
    (123, 'FS7Function FS8Function TapFunction TempoBPMDisplay AutoImpedence Path2Spillover P36LastHomeView'),
    (133, 'TunerTrails PresetPad SnapshotCCSend LinkDualCabs')) for number, name in enumerate(names.split(), first)}
_DSP = {'MicLowCut': 150, 'AuxSense': 151, 'GuitarSense': 152, 'UsbIn12Trim': 153, 'MasterVolSelect': 156, 'MasterVolState': 157,
        'HeadphoneMonitor': 158, 'USBOutSelect': 159, 'USB6ReampSelect': 160, 'USB7ReampSelect': 161, 'XLRJackSelect': 162,
        'QtrInchJackSelect': 163, 'DigitalOutLevel': 164}
_EQ = {name: 190 + n for n, name in enumerate('LowFreq LowQ LowGain MidFreq MidQ MidGain HighFreq HighQ HighGain LowCut HighCut Level Apply Bypass'.split())}
_TUNER = {name: n for n, name in enumerate('Input Output Enable RefFreq OffsetEnable String1 String2 String3 String4 String5 String6'.split())}
_PLACES = ('0', '1', 'dual')
_LINK = {'PowercabRemote': 250, '@PowercabSelect': 251, '@PowercabMode': 288, '@PowercabVoicing': 289, 'DtRemote': 324, '@DtSelect': 325,
         **{f'@powercab_{name}:{place}': 290 + 12 * m + n for m, place in enumerate(_PLACES) for n, name in enumerate(
             'speaker mic distance userir lowcut hicut flatlevel speakerlevel irlevel color'.split())},
         **{f'@dt_{name}:{place}': 353 + 9 * m + n for m, place in enumerate(_PLACES) for n, name in enumerate(
             'channel topology poweramp tubeconfig reverb revmix 12ax7boost feedbackcap bplusvoltage'.split())}}
SETTINGS = {part: {name: (group, number) for name, number in names.items()} for part, group, names in (
    ('DSP', 0, _DSP), ('EQ', 1, _EQ), ('System', 2, _SYSTEM), ('Tuner', 3, _TUNER), ('L6Link', 4, _LINK))}
NOT_SURE = frozenset({'TunerOutput', 'TunerInput', 'TunerDisplayType', 'FS7Function', 'FS8Function', 'TapFunction', 'P36LastHomeView',
                      '@PowercabMode', '@PowercabVoicing', 'XLRJackSelect', 'QtrInchJackSelect', 'AuxSense', 'GuitarSense'})


@dataclass(frozen=True)
class Backup:
    """setlists: FileSetlist, eight of a Floor. irs: {slot from 0: (name, samples)}. settings: GLOB. favourites: L6ModelFavorite's data.
    defaults: the user defaults of this editor (userdefaults.py). others: how many of the Floor's own HX Edit put into it."""
    setlists: tuple
    irs: dict = field(default_factory=dict)
    settings: dict = field(default_factory=dict)
    favourites: tuple = ()
    made: float = 0.0
    defaults: dict = field(default_factory=dict)
    others: int = 0


# ------------------------------------------------------------------------------------------------- the container

def pack(parts: list, made: float) -> bytes:
    """parts: [(tag, bytes)]."""
    body, rows, at = [], [], HEAD.size
    for tag, data in parts:
        held = data if tag in PLAIN else zlib.compress(data, 9)
        rows.append(ROW.pack(tag.encode()[::-1], at if tag != 'HXDI' else HXDI_AT, len(held), int(tag not in PLAIN), len(data), 0))
        if tag != 'HXDI':                                   # (it stands in the head itself)
            body.append(held)
            at += len(held)
    return b''.join([HEAD.pack(MAGIC, 1, at, 0, len(rows), 0, FLOOR, VERSION, BUILD, 0, int(made), 0), *body, *rows])


HXDI_AT = 24


def unpack(data: bytes) -> tuple[list, int]:
    """([(tag, bytes)], the time it was made). FileProblem for anything else than a whole backup."""
    try:
        magic, version, table, _, count, _, device, _, _, _, made, _ = HEAD.unpack_from(data)
        if magic != MAGIC or version != 1:
            raise FileProblem('The file is no backup of HX Edit.')
        if device != FLOOR:
            raise FileProblem('The backup is of another device, not of a Helix Floor.')
        parts = []
        for n in range(count):
            tag, at, size, packed, plain, _ = ROW.unpack_from(data, table + n * ROW.size)
            held = data[at:at + size]
            if len(held) != size or plain > LARGEST:
                raise FileProblem('The backup is damaged.')
            if packed:
                held = zlib.decompressobj().decompress(held, plain + 1)
            if len(held) != plain:
                raise FileProblem('The backup is damaged.')
            parts.append((tag[::-1].decode('ascii'), held))
    except (struct.error, zlib.error, UnicodeDecodeError) as error:
        raise FileProblem('The backup is damaged, or no backup of HX Edit.') from error
    return parts, made


# ------------------------------------------------------------------------------------------------- its content

def write(backup: Backup) -> bytes:
    made = backup.made or time.time()
    names = b''.join(setlist.name.encode('utf-8', 'surrogateescape') + b'\0' for setlist in backup.setlists)
    parts = [('HXDI', HEAD.pack(MAGIC, 1, 0, 0, 0, 0, FLOOR, VERSION, BUILD, 0, int(made), 0)[HXDI_AT:]), ('GLOB', text_of(backup.settings))]
    parts += [(f'I{slot:03X}', irfile.wav_from_ir(samples, name)) for slot, (name, samples) in sorted(backup.irs.items())]
    parts += [(f'F{n:03X}', text_of({'data': data, 'schema': FAVOURITE, 'version': 1})) for n, data in enumerate(backup.favourites)]
    parts.append(('SLNM', names))
    parts += [(f'SL{n:02d}', text_of({'data': setlist.entry(damaged=True), 'meta': {**head(setlist.name, made), **_defaults(backup, n)}, 'schema': SETLIST, 'version': 2}))
              for n, setlist in enumerate(backup.setlists)]
    return pack(parts, made)


def _defaults(backup: Backup, setlist: int) -> dict:
    return {DEFAULTS: backup.defaults} if backup.defaults and setlist == 0 else {}


def read(data: bytes) -> Backup:
    parts, made = unpack(data)
    found = dict(parts)
    setlists, defaults = [], {}
    there = [n for n in range(SETLISTS) if f'SL{n:02d}' in found]
    if missing := set(range(len(there))) - set(there):
        raise FileProblem(f'The backup is damaged: setlist {min(missing) + 1} is missing.')
    for n in there:
        part = found[f'SL{n:02d}']
        whole = json_of(part)
        content = whole.get('data')
        if n == 0 and isinstance(whole.get('meta'), dict):
            defaults = checked(whole['meta'].get(DEFAULTS))
        setlists.append(FileSetlist.read(content) if content else FileSetlist('', (None,) * PRESETS))
    irs, favourites = {}, []
    for tag, held in parts:
        if tag[0] == 'I' and tag != 'IDXH':
            slot = int(tag[1:], 16)
            if slot < IR_SLOTS:
                irs[slot] = _ir(held)
        elif tag[0] == 'F':
            favourites.append(json_of(held).get('data') or {})
    return Backup(tuple(setlists), irs, json_of(found['GLOB']) if 'GLOB' in found else {}, tuple(favourites), made, defaults,
                  _others(found['UMDS']) if 'UMDS' in found else 0)


def _others(part: bytes) -> int:
    """The entries that hold more than a model's name."""
    data = json_of(part).get('data')
    entries = data.get('umds') if isinstance(data, dict) else None
    return sum(isinstance(entry, dict) and 'slot0' in entry for entry in entries) if isinstance(entries, list) else 0


def _ir(wav: bytes) -> tuple[str, bytes]:
    chunks = dict(irfile._chunks(wav))
    samples, info = chunks.get(b'data', b''), chunks.get(b'LIST', b'')
    if len(samples) != irfile.BYTES:
        raise FileProblem('An IR in the backup is damaged.')
    return irfile.name_of(info) or '', samples


def settings_file(value: Callable[[int, int], Any]) -> dict:
    """GLOB from the Floor's settings: value(group, number), None for one it does not have (left out)."""
    out: dict = {}
    for part, names in SETTINGS.items():
        for name, (group, number) in names.items():
            found = value(group, number)
            if found is not None:
                out.setdefault(part, {})[name] = float(f'{found:.6g}') if isinstance(found, float) else found
    return out


def settings_numbers(settings: dict) -> dict[tuple[int, int], Any]:
    """{(group, number): value} of GLOB's settings, only those whose number is sure."""
    return {place: (settings.get(part) or {})[name] for part, names in SETTINGS.items() for name, place in names.items()
            if name in (settings.get(part) or {}) and name not in NOT_SURE}
