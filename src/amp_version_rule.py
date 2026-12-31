"""The Floor's version rule for a NAM amp block, for HX Edit (one amp, one number; hx-unbound-floor issue 76).

Decided by the owner (2026-12-20 to 2026-12-22), as the Floor's Version knob does it (hx-unbound-floor branch
feat/version-knob-two-knobs, helix-floor/floor/version_knob.py and test_version_knob_notice.py):

1. A block's Model may only be an amp that HAS the block's current version, on every snapshot.
2. A version change keeps every snapshot's amp. It is refused when any snapshot's amp of the block (all eight count,
   also snapshots the preset does not use) or the min / max amp of the Model on EXP 1, EXP 2 or a footswitch lacks the
   target version. The notice names every snapshot at once ("Snapshots 1, 3, 5-7 have no Lite 16"); with no snapshot to
   name, the first controller (EXP 1, EXP 2, then a footswitch). A number that holds no capture at all never blocks.
3. The snapshot being played counts with its live amp; with Global Settings > Snapshot Edits = Discard its saved amp
   counts too (a recall plays the saved one), with Recall it does not (the edit becomes the snapshot's).
4. An amp picked by name comes in as A2 Lite.

Pure functions: no UI, no device. The page has the same rule in amp_rule.js; tests/test_amp_version_rule.py runs both
on the same cases.

The table "which versions does number n hold" is {number: set of versions} (versions as floor_lite_store names them:
original, light16, light14, pedal, full). It is made by table_from() out of the store's last whole SUMMARY (the
version region's places, damaged places left out) and the last whole LIST (a v0.10.0 copy at file n counts for its own
kind only). A number missing from it, or with no version, holds nothing and never blocks. None (the Floor's numbers
not read) refuses every change and offers no amp: HX Edit never guesses.
"""

NAMES = {'original': 'A2 Lite', 'light16': 'Lite 16', 'light14': 'Lite 14', 'pedal': 'Pedal', 'full': 'Full'}
NAME_PICK = 'original'                  # an amp picked by name comes in as A2 Lite ("A2 by default for now")
SNAPSHOTS = 8                           # a Floor preset always has eight
SNAPSHOT_CONTROLLER = 19                # HX Edit's (and the Floor's) controller number for Snapshots
# The controllers whose min / max amps count (the Floor's: EXP 1, EXP 2, the footswitches 6..17), in the order the
# Floor names the first of them. HX Edit's numbers (workbench.html CONTROLLERS) are the Floor's.
CONTROLLER_NAMES = (('EXP 1', (1,)), ('EXP 2', (2,)), ('Footswitch', tuple(range(6, 18))))
SNAPSHOT_EDITS_ID = 73                  # Global Settings > Preferences > Snapshot Edits (0 Recall, 1 Discard)

NOT_READ = 'The Floor\u2019s numbers are not read yet, so the version could not be switched. Nothing was changed.'
CONTROLLER_NOT_READ = ('The {name} amps of this block\u2019s Model could not be read, so the version could not be switched. '
                       'Nothing was changed.')
SNAPS_NOT_READ = 'The amps of the snapshots are not read yet, so the version could not be switched. Nothing was changed.'


def name_of(variant):
    return NAMES.get(variant, str(variant))


def _number(value):
    """A Model number 1..128 as HX Edit keeps it (an int, or a float that is one), else None."""
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return value if isinstance(value, int) and 1 <= value <= 128 else None


def versions_from_summary(summary):
    """{number: frozenset(versions)} whole in the version region, from the store's last whole SUMMARY ({number: (mask,
    amp id)}, its `bad` the damaged places, left out); None when not read. The Full's place is left out: the Floor plays a
    Full from file n only (floor_store_contract), so only the LIST says a number has one (table_from)."""
    from floor_store_contract import VERSION_PLACES
    if not isinstance(summary, dict):
        return None
    bad = getattr(summary, 'bad', None) or {}
    return {number: frozenset(v for v, place in VERSION_PLACES.items() if v != 'full'
                              and mask & (1 << place) and not bad.get(number, 0) & (1 << place))
            for number, (mask, _amp) in summary.items()}


def listed_variants(listed):
    """[(number, variant)] of a LIST's whole entries (file n, a v0.10.0 copy), as focus_view.set_store_captures keeps it."""
    import floor_lite_store
    return [(e.idx, floor_lite_store.variant_of_entry(e.kind, e.layers)) for e in listed or ()
            if getattr(e, 'state', 'ok') == 'ok']


def held_view(summary, listed):
    """The table for the page (floor_amps.amps_view's `held`): {"n": [versions]}, None when SUMMARY is not read."""
    table = table_from(versions_from_summary(summary), listed_variants(listed))
    return None if table is None else {str(n): sorted(v, key=list(NAMES).index) for n, v in sorted(table.items()) if v}


def table_from(versions, listed=None):
    """The table {number: frozenset(versions)}: versions from focus_view.set_version_captures (the SUMMARY's whole
    places), listed [(number, variant)] from the last LIST's file n (a v0.10.0 copy). None when versions is None (not a
    version Floor, or SUMMARY not read)."""
    if versions is None:
        return None
    table = {n: frozenset(v) for n, v in versions.items() if _number(n) is not None}
    for number, variant in listed or ():
        if _number(number) is not None and variant in NAMES:
            table[number] = table.get(number, frozenset()) | {variant}
    return table


def holds(table, number):
    """What a number holds: a frozenset of versions; empty when it holds nothing (or is no number)."""
    n = _number(number)
    return frozenset((table or {}).get(n, ())) if n is not None else frozenset()


def lacks(table, number, variant):
    """Whether a number holds something, but not this version: the only thing that blocks. An empty number never does."""
    held = holds(table, number)
    return bool(held) and variant not in held


def offered(table, variant):
    """(a) The amps a block of this version may be given: every number holding that version, lowest first. [] when the
    table is not read."""
    return sorted(n for n, held in (table or {}).items() if variant in held and _number(n) is not None)


def may_use(table, number, variant):
    """Whether a block of this version may be given this amp (in any snapshot): the number holds the version."""
    return table is not None and variant in holds(table, number)


def name_pick(versions=None):
    """The version an amp picked by name comes in as: A2 Lite, the owner's default for now."""
    return NAME_PICK


def snapshot_edits_of(view):
    """'Recall', 'Discard' or None (not read) from the Floor settings page's view (floor_settings.page_view), as the
    page's ampSpillover reads Preset Spillover."""
    for category in (view or {}).get('categories') or () if isinstance(view, dict) else ():
        for page in category.get('pages') or ():
            for row in page.get('rows') or ():
                if isinstance(row, dict) and row.get('id') == SNAPSHOT_EDITS_ID and not row.get('missing') and not row.get('unknown'):
                    value = row.get('value')
                    return value if value in ('Recall', 'Discard') else None
    return None


END_EXACT = 1e-6        # (a fraction this near a whole step lands on it: 11 / 127 of 1..128 is 12)


def end_amps(value, low, high):
    """The amps a controller's range end may stand for. HX Edit keeps the Model's @min / @max as amp numbers, on its
    catalog range low..high (a Floor, 2026-12-23: 1 and 128 as soon as EXP 1 was put on it), not as the 0..1 of a knob.
    A whole number: that amp; between two: both (which one the Floor rounds to is not known, so both are judged). None
    when it cannot be told (outside the range, no range): the caller fails closed."""
    import math
    whole = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and float(v).is_integer()
    if (isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value)
            or not whole(low) or not whole(high) or high <= low or not low <= value <= high):
        return None
    near = math.floor(value + 0.5)
    if abs(value - near) <= END_EXACT:
        return [int(near)]
    return [int(math.floor(value)), int(math.floor(value)) + 1]


def controllers_of(control, low, high):
    """The Model's controller as version_check takes it, from HX Edit's reading of its control ({controller, min, max},
    the ends as amp numbers) and the Model's catalog range: [] when nothing (or Snapshots) moves it; one entry with the
    amps of its ends (each a list: one amp, or the two it lies between), or `unread` when they cannot be told."""
    code = (control or {}).get('controller')
    if code in (None, 0, SNAPSHOT_CONTROLLER) or isinstance(code, bool):
        return []
    ends = {end: end_amps((control or {}).get(end), low, high) for end in ('min', 'max')}
    if None in ends.values():
        return [{'controller': code, 'unread': True}]
    return [{'controller': code, **ends}]


def _ranges(numbers):
    """1-based snapshot numbers as the Floor writes them: runs of three or more as "5-7", the rest one by one."""
    out, run = [], []
    for n in sorted(numbers) + [None]:
        if run and (n is None or n != run[-1] + 1):
            out.extend([f'{run[0]}-{run[-1]}'] if len(run) >= 3 else [str(x) for x in run])
            run = []
        if n is not None:
            run.append(n)
    return ', '.join(out)


def snapshots_text(blocking, variant):
    """"Snapshot 3 has no Lite 16", "Snapshots 1, 3, 5-7 have no Lite 16" (blocking: 0-based snapshot indexes)."""
    shown = sorted({s + 1 for s in blocking})
    if len(shown) == 1:
        return f'Snapshot {shown[0]} has no {name_of(variant)}'
    return f'Snapshots {_ranges(shown)} have no {name_of(variant)}'


def controller_name(code):
    for name, codes in CONTROLLER_NAMES:
        if code in codes:
            return name
    return None


def version_check(variant, *, amps, table, per_snapshot=True, playing=None, live=None, snapshot_edits=None,
                  controllers=()):
    """(b), (c), (d): may a block switch to `variant`?

    amps: the eight snapshots' amps as saved (their records; None where not read). per_snapshot: the Model is moved by
    Snapshots; when it is not, every snapshot plays the block's own amp (live). playing: the snapshot being played
    (0-based) and live its amp now. snapshot_edits: 'Recall', 'Discard', or None (not read: judged as Discard, the
    stricter). controllers: [{controller, min, max}] of the Model (any controller; only EXP 1, EXP 2 and the
    footswitches count).

    {ok, text ('' when ok), blocking [0-based snapshots], controllers [names lacking it, in the Floor's order], amp
    (the block's own amp lacks it, with no snapshot to name), unread}."""
    out = {'ok': False, 'text': '', 'blocking': [], 'controllers': [], 'amp': False, 'unread': False}
    if table is None:
        out.update(text=NOT_READ, unread=True)
        return out
    live = _number(live)
    if per_snapshot:
        records = [_number(a) for a in list(amps or ())[:SNAPSHOTS]] + [None] * max(0, SNAPSHOTS - len(list(amps or ())))
        # (the snapshot being played not read: its live amp has no snapshot to be judged in, so nothing is let through)
        blocking = []
        unread = isinstance(playing, bool) or not isinstance(playing, int) or not 0 <= playing < SNAPSHOTS
        for s, saved in enumerate(records):
            if s == playing:
                counted = [live] if snapshot_edits == 'Recall' else [live, saved]
            else:
                counted = [saved]
            unread = unread or None in counted         # (an amp HX Edit has not read is never let through)
            if any(n is not None and lacks(table, n, variant) for n in counted):
                blocking.append(s)
        out['unread'] = unread
        if unread and not blocking:
            out['text'] = SNAPS_NOT_READ
            return out
        out['blocking'] = blocking
    named, unknown = [], []
    for name, codes in CONTROLLER_NAMES:
        for c in controllers or ():
            if not isinstance(c, dict) or c.get('controller') not in codes:
                continue
            if c.get('unread'):
                unknown.append(name)            # (its amps not told: never let through, controllers_of)
            elif any(lacks(table, _number(n), variant) for end in ('min', 'max')
                     for n in (c.get(end) if isinstance(c.get(end), (list, tuple)) else [c.get(end)])) and name not in named:
                named.append(name)
    out['controllers'] = named
    if unknown and not out['blocking'] and not named:
        out.update(text=CONTROLLER_NOT_READ.format(name=unknown[0]), unread=True)
        return out
    out['unread'] = out['unread'] or bool(unknown)
    if not per_snapshot and live is not None and lacks(table, live, variant):
        out['amp'] = True
    if out['blocking']:
        out['text'] = snapshots_text(out['blocking'], variant)
    elif named:
        out['text'] = f'{named[0]} amp has no {name_of(variant)}'
    elif out['amp']:
        out['text'] = f'Number {live} has no {name_of(variant)}'
    out['ok'] = not (out['blocking'] or named or out['amp'] or out['unread'])
    return out


def put_current_plan(variant, check, *, table, amp):
    """The one action offered with a refusal: put `amp` (the snapshot being edited's) on every blocking snapshot, after
    which the change goes through. [{snapshot, values: {Index: amp}}], or None when it cannot make the change go
    through: the amp lacks the version, nothing blocks on snapshots, or a controller or the block's own amp blocks too."""
    amp = _number(amp)
    if (not check or check.get('ok') or check.get('unread') or not check.get('blocking') or check.get('controllers')
            or check.get('amp') or amp is None or not may_use(table, amp, variant)):
        return None
    return [{'snapshot': s, 'values': {'Index': amp}} for s in check['blocking']]
