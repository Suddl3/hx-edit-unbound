"""HX Edit shows gear the way the Floor has it (look sync, stage 1: firmware-tests/LOOK-SYNC-DESIGN.md).

The library's "Show gear as" (settings.json "showGearAs", nam_catalog.gear_choice) is what the player wants. What HX
Edit shows follows the Floor wherever the Floor's side is known and can be trusted: its names from its firmware (the
identify reply's "real" feature: the names it shows as it answers), its pictures from a manifest checked against its
picture store. Names and pictures follow separately (a Floor can have real names with 3D pictures). The library's choice
is never overwritten: where it differs from the Floor it waits, for a picture update (pictures), or for the names to be
changed on the Floor (Global Settings > Unbound > Model Names, at once; older firmware: another build).

One pure function, follow(); floor_send.floor_gear reads the Floor's side, the launcher and the panes act on the answer."""

CHOICES = ('helix-3d', 'real-3d', 'real-named', 'real-plain')
NAMES = ('helix', 'real')
PICTURES = ('3d', 'named', 'plain')
VARIANTS = ('named', 'plain')       # (the real-gear packs: with logos, plain)


def names_note(switch):
    """What the "Real gear names" switch says while the names follow the Floor. switch: whether the Floor's firmware can
    switch its names (floor_unbound.names_switch: True, False, or None when that is not known)."""
    if switch is False:
        return 'Names follow your Floor. They come with its firmware.'
    return ('Names follow your Floor. Change them on the Floor: Global Settings > Unbound > Model Names'
            + ('.' if switch else ', if its firmware has that page.'))


def wanted(choice):
    """The library's choice as (names, pictures): "helix-3d" -> ("helix", "3d"), "real-named" -> ("real", "named")."""
    choice = choice if choice in CHOICES else CHOICES[0]
    return ('helix' if choice == 'helix-3d' else 'real'), (choice.split('-', 1)[1] if choice in ('real-named', 'real-plain') else '3d')


def follow(choice, floor, packs_here):
    """What HX Edit shows, and what waits.

    choice: the library's Show gear as (CHOICES; anything else counts as "helix-3d").
    floor: the Floor's side, or None when no Floor is known: {"names": "helix" | "real" | None, "pictures": "3d" |
        "named" | "plain" | None}. None in a field: not known, or not to be trusted (an old firmware that does not say
        its names; a manifest not checked against the store, a send stopped part way): that part does not follow.
    packs_here: the real-gear packs on this PC ({"named": bool, "plain": bool}, or any collection of variants).

    Returns {"names", "pictures": what HX Edit shows; "follows": {"names": bool, "pictures": bool} (taken from the
    Floor); "waiting": [{"what": "pictures" | "names", "want": the library's, "floor": the Floor's, "why": "send" (a
    picture update) | "firmware"}]; "missing": the Floor's real-gear variant this PC has no pack for (HX Edit shows 3D
    renders in its place), else None; "needs_pack": the library's real-gear variant this PC has no pack for, else None}.
    """
    here = {v for v in VARIANTS if (packs_here.get(v) if isinstance(packs_here, dict) else v in (packs_here or ()))}
    want_names, want_pictures = wanted(choice)
    floor = floor if isinstance(floor, dict) else {}
    floor_names = floor.get('names') if floor.get('names') in NAMES else None
    floor_pictures = floor.get('pictures') if floor.get('pictures') in PICTURES else None
    out = {'follows': {'names': floor_names is not None, 'pictures': floor_pictures is not None}, 'waiting': [],
           'missing': None, 'needs_pack': want_pictures if want_pictures != '3d' and want_pictures not in here else None}

    out['names'] = floor_names or want_names
    if floor_names is not None and floor_names != want_names:
        out['waiting'].append({'what': 'names', 'want': want_names, 'floor': floor_names, 'why': 'firmware'})

    if floor_pictures is None:
        # (the library's own: a real-gear choice whose pack is not here shows the 3D renders, as it always did)
        out['pictures'] = want_pictures if want_pictures == '3d' or want_pictures in here else '3d'
    else:
        if floor_pictures == '3d' or floor_pictures in here:
            out['pictures'] = floor_pictures
        else:                                       # (the Floor has real gear this PC has no pack for: 3D, and said so)
            out['pictures'], out['missing'] = '3d', floor_pictures
        if floor_pictures != want_pictures:
            out['waiting'].append({'what': 'pictures', 'want': want_pictures, 'floor': floor_pictures, 'why': 'send'})
    return out


def differs(shown, copy):
    """The parts ("names", "pictures") where what HX Edit should show differs from what its copy was prepared with."""
    if not isinstance(shown, dict) or not isinstance(copy, dict):
        return []
    return [part for part in ('names', 'pictures') if shown.get(part) != copy.get(part)]
