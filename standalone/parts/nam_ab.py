"""Optimize A/B on this PC: hear a capture's pedal version against the original before the Floor can play it.

"Listen: Original / Pedal" in the version panel renders a few seconds of the player's own guitar (the take
Level presets kept with "Record my guitar"; else the guitar part of NAM's v3 input file at a typical
guitar's level) through the original capture and through the pedal version, level-matched, and plays either
on the computer's default output (not the Floor). The render runs nam_ab_render.py in the training Python and is
kept, so the next listen of the same guitar and the same version plays at once (RENDERS, KEEP pairs).

This module runs in the editor's own Python: no numpy here, only the child process has it.
"""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import nam_level

SYSTEM = sys.platform                  # (a test names another)
RENDERER = nam_level.SRC / 'nam_ab_render.py'
RENDERS = nam_level.GUITAR_FILE.parent / 'ab-renders'
KEEP = 24                    # pairs kept; the oldest go first
REVISION = 1                 # bump when a render would come out different: older ones are not reused
NAM_SECONDS = 6.0            # of NAM's file (from nam_level.NAM_START, its guitar part)
WHICH = ('original', 'pedal')
HASHED = 8 << 20             # files up to this size are known by their bytes; larger (NAM's file) by size and time


def pick_source(guitars=None, nam_file=None, extra=()):
    """What to play through both: the player's last saved guitar, else NAM's input file at a typical
    guitar's peak, else None. guitars: nam_level.load_guitars(); nam_file: nam_level.nam_input(extra)."""
    guitars = guitars if guitars is not None else nam_level.load_guitars()
    chosen = next((g for g in guitars.get('guitars') or [] if g['id'] == guitars.get('last')), None)
    if chosen:
        return {'kind': 'guitar', 'path': str(chosen['file']), 'name': chosen.get('name') or 'My guitar',
                'start': 0.0, 'seconds': None, 'peak': None}
    if nam_file is None:
        nam_file = nam_level.nam_input(extra)
    if nam_file:
        return {'kind': 'nam', 'path': str(nam_file), 'name': 'NAM test guitar', 'start': nam_level.NAM_START,
                'seconds': NAM_SECONDS, 'peak': nam_level.DEFAULT_PEAK}
    return None


def fingerprint(path):
    """A file's content id: its bytes' hash, or for a big file its name, size and modification time."""
    path = Path(path)
    status = path.stat()
    if status.st_size <= HASHED:
        return sha256(path.read_bytes()).hexdigest()
    return f'{path.resolve()}|{status.st_size}|{status.st_mtime_ns}'


def cache_key(source, capture, version):
    """The pair's id: the guitar (file and part), the original capture and the version, and REVISION.
    Re-recording the guitar or optimizing again makes a new pair; the old one ages out."""
    parts = [REVISION, fingerprint(source['path']), source.get('start'), source.get('seconds'), source.get('peak'),
             fingerprint(capture), fingerprint(version)]
    return sha256(json.dumps(parts).encode('utf-8')).hexdigest()[:32]


class Renders:
    """Kept pairs: <folder>/<key>/original.wav, pedal.wav, match.json."""

    def __init__(self, folder=RENDERS, keep=KEEP):
        self.folder, self.keep = Path(folder), keep

    def path(self, key, which):
        if which not in WHICH:
            raise ValueError(f'Unknown render: {which}')
        return self.folder / key / f'{which}.wav'

    def lookup(self, key):
        """The pair's match (with 'key') when both renders are kept, else None."""
        try:
            match = json.loads((self.folder / key / 'match.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None
        if not isinstance(match, dict) or not all(self.path(key, w).is_file() for w in WHICH):
            return None
        try:
            os.utime(self.folder / key)                 # recently heard: kept longest
        except OSError:
            pass
        return dict(match, key=key)

    def prune(self):
        try:
            pairs = sorted((p for p in self.folder.iterdir() if p.is_dir()), key=lambda p: p.stat().st_mtime,
                           reverse=True)
        except OSError:
            return
        for old in pairs[self.keep:]:
            shutil.rmtree(old, ignore_errors=True)


def match_text(match, label='Pedal version'):
    """What the panel says about the level match (label: the version heard against the original)."""
    if not match:
        return ''
    difference = match.get('difference')
    if not isinstance(difference, (int, float)):
        return 'Level-matched.'
    louder = ('the same level as' if abs(difference) < 0.5 else
              f'{abs(difference):.1f} dB {"louder" if difference > 0 else "quieter"} than')
    return f'Level-matched at {match.get("lufs", -18):.0f} LUFS (the {label} came out {louder} the original).'


FLOOR_OUTPUT = ('helix', 'line 6')   # a default output with one of these names is the Floor's USB audio


def _asked(command):
    """What a program of this system prints, or '' when it cannot be asked."""
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', errors='replace',
                              timeout=10).stdout or ''
    except (OSError, subprocess.SubprocessError):
        return ''


def _mac_output():
    try:
        sound = json.loads(_asked(['system_profiler', 'SPAudioDataType', '-json']))
        devices = [device for group in sound['SPAudioDataType'] for device in group.get('_items') or []]
        return next((str(device['_name']) for device in devices
                     if device.get('coreaudio_default_audio_output_device') == 'spaudio_yes'), None)
    except (ValueError, LookupError, TypeError, AttributeError):
        return None


def default_output():
    """The name of the system's default playback device, or None when it cannot be read. Windows: the preferred one, which
    winsound plays on (at most 31 characters, e.g. "Speakers (Realtek(R) Audio)"). macOS: as system_profiler tells it.
    Linux: the default sink of PulseAudio or PipeWire."""
    if SYSTEM == 'darwin':
        return _mac_output()
    if SYSTEM != 'win32':                  # (a sink's name has "_" for each space: Line_6_Helix)
        return _asked(['pactl', 'get-default-sink']).strip().replace('_', ' ') or None
    import ctypes
    from ctypes import wintypes

    class Caps(ctypes.Structure):
        _fields_ = [('wMid', wintypes.WORD), ('wPid', wintypes.WORD), ('vDriverVersion', wintypes.UINT),
                    ('szPname', wintypes.WCHAR * 32), ('dwFormats', wintypes.DWORD), ('wChannels', wintypes.WORD),
                    ('wReserved1', wintypes.WORD), ('dwSupport', wintypes.DWORD)]
    try:
        winmm = ctypes.WinDLL('winmm')
        device, flags = wintypes.DWORD(), wintypes.DWORD()
        # DRVM_MAPPER_PREFERRED_GET on WAVE_MAPPER: the device the mapper plays on
        if winmm.waveOutMessage(wintypes.HANDLE(0xFFFFFFFF), 0x2015, ctypes.byref(device), ctypes.byref(flags)):
            return None
        caps = Caps()
        if winmm.waveOutGetDevCapsW(ctypes.c_size_t(device.value), ctypes.byref(caps), ctypes.sizeof(caps)):
            return None
        return caps.szPname or None
    except (OSError, AttributeError):
        return None


LINUX_PLAYERS = ('paplay', 'pw-play', 'aplay')   # PulseAudio's (PipeWire answers to it too), PipeWire's own, ALSA's


class Player:
    """Plays one WAV on the computer's default output, the previous one stopped. Windows: winsound (in the
    embeddable Python); macOS: afplay; Linux: the first of LINUX_PLAYERS that is there. Refuses when the default
    output is the Floor itself: A/B is for the computer's speakers or headphones (output_name: default_output,
    replaced in tests)."""

    def __init__(self, output_name=default_output, which=shutil.which, popen=subprocess.Popen):
        self.process = None
        self.output_name = output_name
        self.which, self.popen = which, popen

    def play(self, path):
        self.stop()
        name = self.output_name()
        if name and any(word in name.lower() for word in FLOOR_OUTPUT):
            system, its = ('Windows', 'PC') if SYSTEM == 'win32' else ('The computer', 'computer')
            where = 'Windows' if SYSTEM == 'win32' else "the system's sound settings"
            raise OSError(f'{system} plays sound on "{name}", the Floor. Choose your {its}\'s speakers or '
                          f'headphones as the default output in {where}, then listen again.')
        if SYSTEM == 'win32':
            import winsound
            winsound.PlaySound(str(path), winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
            return
        player = 'afplay' if SYSTEM == 'darwin' else next((found for each in LINUX_PLAYERS if (found := self.which(each))), None)
        if player is None:
            raise OSError('No program to play sound with was found (paplay, pw-play or aplay).')
        quiet = subprocess.DEVNULL             # (ours are the line to the app: nothing of a player belongs on it)
        self.process = self.popen([player, str(path)], stdin=quiet, stdout=quiet, stderr=quiet)

    def stop(self):
        if SYSTEM == 'win32':
            try:
                import winsound
                winsound.PlaySound(None, 0)
            except (ImportError, RuntimeError):
                pass
        if self.process is not None and self.process.poll() is None:
            self.process.kill()
        self.process = None
