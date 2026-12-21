"""The Floor's own number for each preset, so a preset's look reaches that preset (docs/LIVE_LOOK.md, "Preset numbers").

HX Edit names a preset by its place in the setlist: the header of the loaded preset, a load, a rename and the Presets
list's rows all use the place. The Floor keeps each stored preset under a number of its own, setlist * 128 + n, and
the firmware looks a preset's own look up by that number (hx-unbound-floor docs/PICTURE_STORE.md: the word at
0x281ee64c). The two are the same until presets are moved within a setlist: the number stays with the preset and the
place changes. (Nick's Floor, 2026-12-15: BFDRI at setlist 3, place 27, is number 412, not 3 * 128 + 27 = 411.)

The Floor's preset list (the librarian's command 0x01, "get preset list") gives both: one entry per place, in the
order HX Edit shows them, each a one-key map {number: name}. HX Edit gets the same list over its own link and keeps
only the places, and the link bridge carries only the editor service's reads and pokes, so the list is read here
only while the USB link is free: before HX Edit takes it (the start's look change), after it lets it go (the close's),
and in the send window before Send to Floor or Apply now (floor_send.run_tool). The last reading is kept in
floor-presets.json, next to the library, for the live look while HX Edit holds the link.

settings.json "presetLooks" stays keyed by place ("<setlist>:<place>", what HX Edit's header says), and each look also
keeps "floor": the Floor's number of the preset it was made for, once a reading has said it. Then:
  - a look goes to the Floor under its preset's number (number_for), never under a number worked out from the place;
  - at each reading, every look moves to the place its preset has now (rekey), so HX Edit shows it on that preset;
  - a look goes to the Floor only while the preset under that number still has the look's name, the same rule HX
    Edit's Change look panel follows ("A look was kept at this number for ...": not shown until "Use it for this
    preset");
  - when the number is not known (no reading of that setlist yet, or the name there is another), the look is left out
    of what goes to the Floor: it shows in HX Edit only, until a reading places it. Never a guessed number.
A look left out also takes away what a wrong number put on the Floor before: the Floor tools write the whole scene
table and block table from these maps, so a number no look names is cleared. That is why, while a look's setlist has
never been read (and the look keeps no number), no look change goes to the Floor at all (unknown): the tables on the
Floor stay as they are until a reading works, rather than losing every look whose number is not known.
A save or a rename the editor sees keeps the place's number under the new name (note_name).
"""
import json
import time
from pathlib import Path

FILE = 'floor-presets.json'
SETLISTS = range(8)                 # a Floor's setlists (HX Edit asks "get setlist names" for 0..7)
PER_SETLIST = 128
STORED_MAX = 1016                   # hx-unbound-floor store_input.STORED_MAX: the Floor's tables hold presets 0..1015
CMD_PRESET_LIST = 0x01              # the librarian's "get preset list" (hx_ctl CMD_LIB_PRESET_LIST)
K_SETLIST, K_NAME = 0x6B, 0x6D
READ_BUDGET = 4.0                   # s a reading may take; a slower one keeps the setlists it got
ASK_WAIT = 2.0                      # s for one setlist's answer


def clean_name(value):
    """A preset name as HX Edit's header gives it: up to the Floor's zero byte, trimmed, 32 characters at most."""
    if isinstance(value, dict) and '$bin' not in value:     # (HX Edit's own form of an entry: {0x6d: name, 0x7b: ..})
        value = value.get(K_NAME, value.get(str(K_NAME), ''))
    if isinstance(value, dict) and '$bin' in value:  # (hx_ctl.to_json's form of bytes, as in a saved list)
        try:
            value = bytes.fromhex(value['$bin'])
        except (TypeError, ValueError):
            return None
    if isinstance(value, (bytes, bytearray)):
        value = bytes(value).split(b'\0', 1)[0].decode('utf-8', 'replace')
    if not isinstance(value, str):
        return None
    return value.split('\0', 1)[0].strip()[:32]


def parse_list(setlist, answer):
    """The Floor's preset list for one setlist as [(number, name)], one per place in HX Edit's order, or None when the
    answer is not one (a number outside the setlist, one twice, a name that is not one): nothing is guessed from it."""
    if not isinstance(answer, list) or not 1 <= len(answer) <= PER_SETLIST:
        return None
    out, seen = [], set()
    for entry in answer:
        if not isinstance(entry, dict) or len(entry) != 1:
            return None
        (key, value), = entry.items()
        try:
            number = int(key)
        except (TypeError, ValueError):
            return None
        name = clean_name(value)
        if number // PER_SETLIST != setlist or number in seen or name is None:
            return None
        seen.add(number)
        out.append((number, name))
    return out


def tools_hx(settings=None):
    """The Floor tools' hx_ctl folder (hx-unbound-floor helix-floor/floor/auto/hx), or None."""
    import floor_send
    root = floor_send.tools_root(settings)
    folder = root / 'helix-floor' / 'floor' / 'auto' / 'hx' if root else None
    return folder if folder and (folder / 'hx_ctl.py').is_file() else None


def read_lists(setlists=SETLISTS, settings=None, *, find=None, opener=None, hx=None, timeout=ASK_WAIT, budget=READ_BUDGET,
               clock=time.monotonic):
    """{setlist: [(number, name)]} read from the Floor over USB, on the librarian service, as the start-up reading of the
    NAM slots does (nam_inventory). Only while nothing else holds the link (HX Edit closed). A setlist that does not
    answer, or answers with something else, is left out; {} when the Floor can't be read. Never raises."""
    import sys
    try:
        import nam_inventory
        find = find or nam_inventory.device_path
        opener = opener or nam_inventory.open_link
        hx = hx or tools_hx(settings)
        if hx is None:
            return {}
        path = find()
        if not path:
            return {}
        sys.path.insert(0, str(hx))
        try:
            from hx_ctl import Channel, LIBRARIAN, HxError
        finally:
            sys.path.pop(0)
        out = {}
        end = clock() + budget
        with opener(path) as link:
            channel = Channel(link, timeout=timeout, **LIBRARIAN)
            try:
                for setlist in setlists:
                    if clock() > end:
                        break
                    try:
                        answer = channel.request(CMD_PRESET_LIST, {K_SETLIST: setlist})
                    except HxError:
                        continue
                    listed = parse_list(setlist, answer)
                    if listed is not None:
                        out[setlist] = listed
            finally:
                channel.close()
        return out
    except Exception:                           # (a reading: any failure means "not known", never a failed look)
        return {}


# ---- the last reading, next to the library ------------------------------------------------------------------------

def _path(folder=None):
    if folder is None:
        from nam_library import FOLDER
        folder = FOLDER
    return Path(folder) / FILE


def load(folder=None):
    """The last reading: {setlist: [(number, name)]}; {} without one. A setlist kept in another shape is left out."""
    try:
        found = json.loads(_path(folder).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out = {}
    for key, rows in ((found or {}).get('setlists') or {}).items() if isinstance(found, dict) else ():
        try:
            setlist = int(key)
            listed = parse_list(setlist, [{str(number): name} for number, name in rows])
        except (TypeError, ValueError):
            continue
        if listed is not None:
            out[setlist] = listed
    return out


def save(lists, folder=None, when=None):
    """Keep a reading: the setlists read now replace the ones kept; the others stay as they were last read."""
    kept = load(folder)
    kept.update(lists)
    data = {'read': when or time.strftime('%Y-%m-%dT%H:%M:%S'),
            'setlists': {str(setlist): [[number, name] for number, name in rows] for setlist, rows in sorted(kept.items())}}
    path = _path(folder)
    try:
        partial = path.with_name(path.name + '.partial')
        partial.write_text(json.dumps(data) + '\n', encoding='utf-8')
        partial.replace(path)
    except OSError:
        pass
    return kept


def note_name(setlist, place, name, shown, folder=None):
    """A save or a rename the editor saw at a place (HX Edit's Save or Save As, the Workbench's rename): the kept reading
    takes the new name at that place and keeps its number, as the Floor does (a save or a rename keeps the number: on
    Nick's Floor setlist 3 place 27 was 412 both as "tew Preset", 2026-12-08, and as "BFDRI", 2026-12-15). So the look
    saved with that preset goes to the Floor at once, not only after the next reading.
    shown: HX Edit's own Presets list for that setlist now (the pane state's "presets", one name per place). The kept
    reading is only trusted while it is HX Edit's list everywhere but that place: a preset moved (or renamed) since the
    reading shows there, and then nothing is noted (the look waits for the next reading). Never on a name that only
    differs: that can be a move. -> the name the place had in the kept reading, or None when nothing was noted."""
    name = clean_name(name)
    listed = load(folder).get(setlist)
    if not name or listed is None or type(place) is not int or not 0 <= place < len(listed) or listed[place][1] == name:
        return None
    if not isinstance(shown, list) or len(shown) != len(listed):
        return None
    names = [clean_name(there) for there in shown]
    if any(names[at] != there for at, (_, there) in enumerate(listed) if at != place):
        return None
    old = listed[place][1]
    listed = list(listed)
    listed[place] = (listed[place][0], name)
    save({setlist: listed}, folder)
    return old


# ---- a look and its preset's number --------------------------------------------------------------------------------

def wanted(looks, kept):
    """The setlists a reading asks for: the ones with a preset's look (looks: {"<setlist>:<place>": look}), and the ones
    never read here (kept: the last reading), so a look made later with HX Edit open has numbers to go by."""
    with_looks = {_place(key)[0] for key in looks}
    return sorted((with_looks | set(SETLISTS)) - (set(kept) - with_looks))


def _place(key):
    setlist, place = (int(x) for x in key.split(':'))
    return setlist, place


def kept_number(entry):
    """The Floor's number a look keeps ("floor"), or None."""
    number = entry.get('floor') if isinstance(entry, dict) else None
    return number if type(number) is int and 0 <= number < STORED_MAX else None


def number_for(key, entry, lists):
    """The Floor's number a preset's look goes to the Floor under, or None (left out: shown in HX Edit only).
    key: "<setlist>:<place>" as settings.json keeps it; entry: the look ({name, floor?, ...}); lists: a reading."""
    setlist, place = _place(key)
    number = kept_number(entry)
    listed = lists.get(setlist)
    name = str(entry.get('name') or '').strip()[:32]
    if listed is None:
        # (that setlist never read here: only a number a reading gave this look earlier, never one from its place)
        return number if number is not None and number // PER_SETLIST == setlist else None
    if number is not None:
        return number if dict(listed).get(number) == name else None
    if place < len(listed) and listed[place][1] == name and listed[place][0] < STORED_MAX:
        return listed[place][0]
    return None                     # (also a preset past the Floor's tables: setlist 7's numbers 1016 and up)


def unknown(looks, lists):
    """The setlists whose preset looks have no number at all: never read here, and no number kept by the look. While
    there is one, nothing may write the Floor's preset tables (the Floor tools write them whole, so a look left out
    would be cleared from the Floor, not kept): the look change is held back until a reading works. A setlist that was
    read is never in it (a look left out there is another preset's, and clearing it is right)."""
    out = set()
    for key, entry in looks.items():
        setlist = _place(key)[0]
        if not isinstance(entry, dict) or not (entry.get('scene') or entry.get('blocks')):
            continue
        if setlist not in lists and number_for(key, entry, lists) is None:
            out.add(setlist)
    return sorted(out)


def rekey(looks, lists):
    """The looks after a reading: each one at the place its preset has now, with that preset's number ("floor").
    -> (looks, notes: [(what, key, to)] for the trace). Setlists not read stay as they are.
      - A look with a number moves to where that number is now (it keeps its number, even under another name there:
        HX Edit then offers it as "kept at this number for ...", and it is not sent).
      - A look without one (made before this, or while that setlist was not read) gets the number at its place when
        the name there is the look's; else the only place with the look's name, when there is one; else it stays where
        it is, without a number (not sent).
      - Two looks for one place: the one HX Edit shows there wins, a look without a number at the place of the preset it
        names. It is the newer one: a reading numbers every look it finds a preset for, so this one was made after the
        last reading, on a preset moved since. Then the one that had a number already, then one that stays where it
        was. The other is dropped (noted)."""
    moves = []
    for key, entry in looks.items():
        to, after = _rekey_one(key, entry, lists)
        had = kept_number(entry) is not None
        rank = 0 if to == key and not had and kept_number(after) is not None else 1 if had else 2 if to == key else 3
        moves.append((rank, key, to, after))
    placed, notes = {}, []
    for _, key, to, entry in sorted(moves, key=lambda move: move[0]):
        if to in placed:
            notes.append(('dropped', key, to))
            continue
        if to != key:
            notes.append(('moved', key, to))
        elif kept_number(entry) != kept_number(looks[key]):
            notes.append(('numbered', key, to))
        placed[to] = entry
    return placed, notes


def _rekey_one(key, entry, lists):
    """(the place, the look) of one look after a reading: rekey."""
    setlist, place = _place(key)
    listed = lists.get(setlist)
    if listed is None:
        return key, entry
    number = kept_number(entry)
    name = str(entry.get('name') or '').strip()[:32]
    numbers = [n for n, _ in listed]
    if number is not None and number in numbers:
        return f'{setlist}:{numbers.index(number)}', entry
    if number is not None:                                  # (not this setlist's number: forgotten, found again below)
        entry = {k: v for k, v in entry.items() if k != 'floor'}
    if place < len(listed) and listed[place][1] == name:
        return key, _numbered(entry, listed[place][0])
    same = [at for at, (_, there) in enumerate(listed) if there == name]
    if len(same) == 1:
        return f'{setlist}:{same[0]}', _numbered(entry, listed[same[0]][0])
    return key, entry


def _numbered(entry, number):
    """The look with its preset's number (none past the Floor's tables: setlist 7's 1016 and up can't hold a look)."""
    return dict(entry, floor=number) if number < STORED_MAX else entry
