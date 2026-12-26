"""The Floor's Unbound settings (docs/FLOOR-SETTINGS.md, "Unbound settings"): the settings our own firmware features add
to the Floor's Global Settings.

The firmware describes them itself: the 0x4f identify reply ends with "set", the settings table of the build on the
Floor (read_table). A build without settings and an older build send no "set" key at all (from_identity). The editor
holds no list of them: a setting the build has is shown, changed and backed up from what its table says.

A setting's value is a field of a pack word, one of the Floor's Global Settings (WORDS; value, insert): the word is
valid only with 0xA in bits 30..27, else every field in it reads as its default; a field holds its value XORed with its
default. A setting's vid (its virtual ID) is what names it, the same in every build that has it, so it is the key of
the settings file (export, read_file, plan): a file made on one build is put back on another, setting by setting.

Nothing here talks to the Floor. floor_settings_change.py reads and writes the words."""
import json
import struct
from dataclasses import dataclass

FORMAT = 1                          # the table's format this editor reads
# The Global Settings that may hold a pack word: the firmware's pack words (hx-unbound-floor settings.py, PACK_WORDS), so
# a build that uses more of them is read without a new format. Not 129, which HX Edit's own restore writes over (the
# firmware's NO_SETTINGS_IN), and none of the IDs older builds kept a plain value in.
WORDS = (58, 59, 62, 63, 120, 121, 123, 124, 125, 130, 131, 132)
MAGIC = 0xA                         # bits 30..27 of a valid pack word (bit 31 clear)
EMPTY_WORD = MAGIC << 27            # a valid word with every field at its default
DATA_BITS = 27
HEAD, ENTRY, PER_PAGE = 16, 16, 6
EMPTY_SLOT = 0x17E
NO_STRINGS = 0xFFFF                 # a table entry for a setting this build does not have
NUMBER, SHOWN = 0x01, 0x80          # an entry's flags: a number (not choices); on a page in this build
MAX_CHOICES = 64
LOOK_A = (0xCF, 0xD0)               # Look A's two switches: a build that has them on no Unbound page has them on Preferences 2
LOOK_A_CATEGORY, LOOK_A_PAGE = 'Preferences', '2'
CATEGORY = 'Unbound'
MODEL_NAMES = 0xE8                  # Global Settings > Unbound > Model Names: 0 Default (Line 6's), 1 Real; works at once
ROW_BASE = 0x10000                  # a row's ID on the page: ROW_BASE + vid (never one of the Floor's setting IDs)

FILE_KIND = 'hx-unbound-floor-settings'
FILE_FORMAT = 1
FILE_LIMIT = 65536                  # bytes of a settings file (a few dozen settings are far below)


class Unreadable(ValueError):
    """The Floor sent a settings table, but not in the shape this module reads."""


class Newer(Unreadable):
    """A table of a later format: the editor must be updated to read it."""


@dataclass(frozen=True)
class Setting:
    vid: int
    word: int                       # the pack word's setting ID, one of WORDS
    lsb: int
    width: int
    number: bool
    shown: bool                     # this build has it on a page
    minimum: int
    maximum: int
    default: int
    legacy: int                     # the plain setting ID older builds kept it in (0: none)
    name: str                       # the Floor's two label lines, as one
    choices: tuple = ()             # the words of minimum..maximum; () for a number

    @property
    def mask(self):
        return (1 << self.width) - 1


@dataclass(frozen=True)
class Table:
    settings: dict                  # vid -> Setting
    pages: tuple                    # ((title, (vid, ...)), ...): the Unbound pages, in the Floor's order and slots

    def words(self):
        """The pack words the shown settings are stored in."""
        return sorted({s.word for s in self.shown()})

    def shown(self):
        """The settings this build shows: its Unbound pages' in their order, then the ones on no Unbound page."""
        paged = [self.settings[v] for _, vids in self.pages for v in vids if self.settings[v].shown]
        seen = {s.vid for s in paged}
        return paged + [s for s in self.settings.values() if s.shown and s.vid not in seen]


# ---- the table ----------------------------------------------------------------------------------------------------

def _words(text):
    return ' '.join(''.join(c if c.isprintable() else ' ' for c in text.decode('utf-8', 'replace')).split())


def _strings(blob, at, end, count):
    out = []
    for _ in range(count):
        stop = blob.find(b'\0', at, end)
        if stop < 0:
            raise Unreadable('a string does not end')
        out.append(blob[at:stop])
        at = stop + 1
    return out


def read_table(blob):
    """The Table of the reply's "set" bytes. Newer for a later format, Unreadable for anything that does not hold
    together. Bytes after the table are ignored."""
    if not isinstance(blob, (bytes, bytearray)) or len(blob) < HEAD:
        raise Unreadable('no settings table')
    blob = bytes(blob)
    if blob[0] > FORMAT:
        raise Newer(f'settings table format {blob[0]}')
    if blob[0] != FORMAT:
        raise Unreadable(f'settings table format {blob[0]}')
    _, count, _, page_count, _, address, strings, pages = struct.unpack_from('<BBBBIIHH', blob)
    titles = pages + 12 * page_count
    if not (HEAD + ENTRY * count <= strings <= len(blob) and strings <= pages and titles + 4 * page_count <= len(blob)):
        raise Unreadable('the settings table is cut off')
    settings = {}
    for k in range(count):
        vid, word, lsb, width, flags, offset, low, high, default, legacy, _ = struct.unpack_from(
            '<HBBBBHHHHBB', blob, HEAD + ENTRY * k)
        if offset == NO_STRINGS:
            continue                                        # (not in this build)
        number = bool(flags & NUMBER)
        if not (word in WORDS and 1 <= width and lsb + width <= DATA_BITS and low <= default <= high
                and high - low < 1 << width and vid != EMPTY_SLOT and vid not in settings):
            raise Unreadable(f'setting {vid:#x} does not hold together')
        choices = 0 if number else high - low + 1
        if choices > MAX_CHOICES:
            raise Unreadable(f'setting {vid:#x} has {choices} choices')
        label, *rest = _strings(blob, strings + offset, pages, 1 + choices)
        settings[vid] = Setting(vid, word, lsb, width, number, bool(flags & SHOWN), low, high, default, legacy,
                                _words(label), tuple(_words(c) for c in rest))
    out = []
    for p in range(page_count):
        vids = struct.unpack_from(f'<{PER_PAGE}H', blob, pages + 12 * p)
        title = struct.unpack_from('<I', blob, titles + 4 * p)[0] - address
        if not 0 <= title < len(blob):
            raise Unreadable('a page title is outside the table')
        out.append((_words(_strings(blob, title, len(blob), 1)[0]), tuple(v for v in vids if v in settings)))
    return Table(settings, tuple(out))


def from_identity(identity):
    """(Table or None, state) from the 0x4f reply (its keys as text, "set" as its bytes): 'table', 'none' (no "set"
    key: a build without settings, or an older one), 'newer' (a later format) or 'bad' (nil, which a build sends when it
    does not find its own table, or bytes that do not hold together). Never raises."""
    if not isinstance(identity, dict) or 'set' not in identity:
        return None, 'none'
    blob = identity['set']                  # (nil is refused by read_table, as any table that is not one)
    try:
        return read_table(blob), 'table'
    except Newer:
        return None, 'newer'
    except Exception:
        return None, 'bad'


# ---- the values ---------------------------------------------------------------------------------------------------

def _whole(value):
    return isinstance(value, int) and not isinstance(value, bool)


def valid(word):
    """Whether a pack word carries its magic (a signed number as the Floor sends it, or unsigned)."""
    return _whole(word) and (word & 0xFFFFFFFF) >> DATA_BITS == MAGIC


def value(setting, word):
    """The setting's value in this pack word, as the Floor reads it: the default from a bad word or a field above the
    range."""
    if not valid(word):
        return setting.default
    found = setting.minimum + ((word >> setting.lsb & setting.mask) ^ (setting.default - setting.minimum))
    return found if found <= setting.maximum else setting.default


def insert(setting, word, new):
    """The pack word with this setting at `new` and every other field as it was (a bad word: every other field at its
    default). ValueError outside the setting's range."""
    if not _whole(new) or not setting.minimum <= new <= setting.maximum:
        raise ValueError(f'setting {setting.vid:#x} does not take {new!r}')
    word = word & 0xFFFFFFFF if valid(word) else EMPTY_WORD
    field = (new - setting.minimum) ^ (setting.default - setting.minimum)
    return word & ~(setting.mask << setting.lsb) | field << setting.lsb


def current(setting, values):
    """The setting's value in {setting ID: value} of the Floor's Global Settings, or None without its word."""
    word = values.get(setting.word)
    return None if word is None else value(setting, word)


def text(setting, number):
    """The value in the Floor's words."""
    if setting.choices and setting.minimum <= number <= setting.maximum:
        return setting.choices[number - setting.minimum]
    return str(number)


def model_names(table, values):
    """The model names the Floor shows by its Model Names setting ("helix" or "real") in {setting ID: value} of its Global
    Settings; None for a build without the setting (its names come with the build) or without its word."""
    setting = table.settings.get(MODEL_NAMES) if table is not None else None
    now = None if setting is None or not setting.shown else current(setting, values or {})
    return None if now is None else 'real' if now == 1 else 'helix'


def names_switch(reading):
    """Whether the Floor's firmware can switch its model names (it has the Model Names setting), from this launch's
    floor_settings.Reading: True or False when the Floor said which settings it has, else None."""
    state = getattr(reading, 'table_state', None)
    if state == 'table':
        setting = reading.table.settings.get(MODEL_NAMES)
        return setting is not None and setting.shown
    # ('none' is also what a reading starts with: only one that came after the Floor's 0x4f answer says so)
    return False if state == 'none' and getattr(reading, 'state', 'not-asked') not in ('not-asked', 'not-floor') else None


def row_id(setting):
    return ROW_BASE + setting.vid


def row(setting):
    """The setting as a row floor_settings_change.Changes changes: `pack` says where it lives; `words` its choices, or
    `range` for a number."""
    out = {'id': row_id(setting), 'type': 'int', 'name': setting.name, 'ours': True, 'pack': setting}
    if setting.number:
        out['range'] = [setting.minimum, setting.maximum]
    else:
        out['words'] = [[setting.minimum + k, word] for k, word in enumerate(setting.choices)]
    return out


# ---- the page -----------------------------------------------------------------------------------------------------

def _line(setting, values, change):
    now = current(setting, values)
    line = {'id': row_id(setting), 'name': setting.name, 'value': None if now is None else text(setting, now),
            'default': text(setting, setting.default), 'changed': now is not None and now != setting.default,
            'unknown': False, 'missing': now is None, 'ours': True}
    if setting.number:
        line['limits'] = [setting.minimum, setting.maximum]
    if change is not None:
        line.update(change.line(row(setting), now))
    return line


def merge(categories, table, values, change=None):
    """The page's categories (floor_settings.rows_view, without the list's own rows) with the table's settings added:
    as the last category, Unbound, in the Floor's pages and their titles. Look A's two are on its Unbound page in builds
    that have one; in older builds they are on no Unbound page, and go on Preferences page 2, where those have them."""
    out = [dict(c, pages=[dict(p, rows=list(p['rows'])) for p in c['pages']]) for c in categories]
    shown = table.shown()
    paged = {v for _, vids in table.pages for v in vids}
    look = [s for s in shown if s.vid in LOOK_A and s.vid not in paged]
    if look:
        category = next((c for c in out if c['name'] == LOOK_A_CATEGORY), None)
        if category is None:
            category = {'name': LOOK_A_CATEGORY, 'ours': False, 'pages': []}
            out.append(category)
        page = next((p for p in category['pages'] if p['name'] == LOOK_A_PAGE), None)
        if page is None:
            page = {'name': LOOK_A_PAGE, 'rows': []}
            category['pages'].append(page)
        page['rows'] += [_line(s, values, change) for s in sorted(look, key=lambda s: s.vid)]
    pages = []
    for title, vids in table.pages:
        rows = [_line(table.settings[v], values, change) for v in vids if table.settings[v].shown]
        if rows:
            pages.append({'name': title, 'rows': rows})
    rest = [_line(s, values, change) for s in shown if s.vid not in paged and s.vid not in LOOK_A]
    if rest:
        pages.append({'name': CATEGORY, 'rows': rest})
    if pages:
        out.append({'name': CATEGORY, 'ours': True, 'pages': pages})
    return out


# ---- the settings file --------------------------------------------------------------------------------------------

def key(vid):
    return f'0x{vid:02X}'


def export(table, values):
    """The settings file's contents: every setting the build shows whose word is known, by its key, with its name, its
    page and the plain ID older builds kept it in beside it (for a person reading the file)."""
    titles = {v: title for title, vids in table.pages for v in vids}
    out = {}
    for setting in table.shown():
        now = current(setting, values)
        if now is None:
            continue
        entry = {'value': now, 'name': setting.name,
                 'page': titles.get(setting.vid) or (LOOK_A_CATEGORY if setting.vid in LOOK_A else CATEGORY)}
        if setting.legacy:
            entry['legacy'] = setting.legacy
        out[key(setting.vid)] = entry
    return {'kind': FILE_KIND, 'format': FILE_FORMAT, 'settings': out}


def read_file(data):
    """[(key, value, name)] of a settings file's bytes. ValueError with words for the player."""
    if len(data) > FILE_LIMIT:
        raise ValueError('it is not a settings file (too large)')
    try:
        found = json.loads(data.decode('utf-8-sig'))
    except (ValueError, RecursionError):
        raise ValueError('it is not a settings file') from None
    if not isinstance(found, dict) or found.get('kind') != FILE_KIND or not _whole(found.get('format')) \
            or not isinstance(found.get('settings'), dict):
        raise ValueError('it is not a settings file')
    if found['format'] > FILE_FORMAT:
        raise ValueError('it was made by a newer HX Edit Unbound')
    entries = []
    for name_key, entry in found['settings'].items():
        entry = entry if isinstance(entry, dict) else {}
        name = entry.get('name')
        entries.append((name_key, entry.get('value'), name[:40] if isinstance(name, str) and name else name_key[:40]))
    return entries


def plan(table, entries):
    """({vid: value}, [names this build does not have], [names without a usable value]) for putting a file's entries on
    this build: only settings the build shows, and only whole numbers inside the setting's range."""
    have = {key(s.vid): s for s in table.shown()}
    targets, skipped, bad = {}, [], []
    for name_key, found, name in entries:
        setting = have.get(name_key)
        if setting is None:
            skipped.append(name)
            continue
        if _whole(found) and setting.minimum <= found <= setting.maximum:
            targets[setting.vid] = found
        else:
            bad.append(name)
    return targets, skipped, bad
