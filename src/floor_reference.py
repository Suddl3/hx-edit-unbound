"""Offline policy for the original Floor A2 Lite integration profile.

Selecting this profile does not detect or certify the installed firmware. It avoids
the separate startup WinUSB scan and refuses unsupported catalog settings.

The Floor's capture store (floor_capture_store.py) adds one short USB session to a launch, as the 0x4f ask already is:
after the Floor has told the launcher which firmware it runs, and before HX Edit's copy is prepared, and only when
  - the profile is this one (the Floor's own answer is what says the firmware has a store: `store` in its 0x4f table,
    never a remembered or hand-set profile), and
  - the library has something queued for the Floor (Send to Floor, Remove from Floor, Play on Floor).
An empty queue means no USB link is opened for the store at all. The session converts first, is bounded as a whole
(floor_capture_store.SESSION_WATCHDOG, 30 s), never blocks or fails the launch, and keeps what it could not do queued
for the next start. The store is read-only until the editor opens its write gate (op 0x48) for a write and locks it again
after it (floor_capture_store); a Floor that will not open it is tried once per launch and says so on the capture's row.
The launcher sends no debug operation (0x40 and up) and only the one gate operation of those.
"""

FLOOR_REFERENCE_OPTIONS = {'strictPreview': True, 'lastPermanentSlot': 127}


def store_session_wanted(*, floor_reference, firmware):
    """Whether this launch has anything to do with the Floor's capture store (the module text): the Floor-reference profile,
    and a firmware the Floor itself said has a store this editor writes, or one of another version (then the queued rows
    say which side must update, and no USB link is opened)."""
    return bool(floor_reference and (getattr(firmware, 'store', None) is not None
                                     or getattr(firmware, 'store_update', None) is not None))


def require_plain_catalog(*, layers, pedal):
    if layers or pedal:
        raise ValueError('The Floor reference profile supports ordinary NAM A2 Lite only. '
                         'The current layers/pedal catalog settings are incompatible; '
                         'no editor or device session was started.')


def startup_profiles(*, floor_reference, scan, converter_directory, hx_nam=None):
    """Never invoke a custom USB scanner for the Floor reference launch."""
    if floor_reference:
        if hx_nam:
            raise ValueError('Choose either the Floor reference or an HX Stomp/Effects profile.')
        return {}, False
    try:
        return scan(converter_directory, hx_nam), False
    except Exception:
        if hx_nam:
            raise
        return {}, True
