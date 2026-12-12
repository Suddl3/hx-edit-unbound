"""What both launchers do the same way at start-up (start-hx-edit-nam.pyw on Windows, start-hx-edit-nam-macos.py on
macOS): trace.log in the editor's own folder (user_data.py), the one "startup" line, the firmware question.
The platform's own work (windows, dialogs, the single-launch lock, the HX Edit copy) stays in each launcher."""

from datetime import datetime
import json

import user_data


def trace_file():
    return user_data.folder() / 'trace.log'


def trace(payload, file=None):
    """Append editor diagnostics to trace.log (file: another log); they hold no capture or preset names."""
    file = trace_file() if file is None else file
    line = json.dumps({'time': datetime.now().isoformat(timespec='seconds'), **payload})
    print(line)
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        with file.open('a', encoding='utf-8') as log:
            log.write(line + '\n')
    except OSError:
        pass


def startup_line(firmware, library, primed, problem=None):
    """The one "startup" line of trace.log, so a launch that went wrong can be told apart afterwards: the Floor firmware
    for this launch (floor_firmware.detect) and where it came from (floor, remembered, configured or assumed), the
    library folder and how many captures it lists, the library index's result (floor_inventory.prime_library: indexed,
    how many refused, the first reason, timed out) and the library's trouble, if any (workbench.library_problem's kind).
    No capture names."""
    import floor_firmware
    line = {'type': 'startup', 'firmware': None, 'firmwareSource': None, 'library': None, 'entries': None,
            'primed': None, 'libraryProblem': None}
    if firmware is not None:
        line['firmware'] = firmware.describe()
        line['firmwareSource'] = floor_firmware.origin(firmware)
    try:
        if library is not None:                 # (None: a launch that has no library yet, the macOS build today)
            line['library'] = str(library.folder)
            line['entries'] = len(library.entries())
    except Exception as error:                  # (said, not raised: this line never stops a launch)
        line['libraryError'] = str(error)[:200]
    if isinstance(primed, dict):
        refused = [item for item in primed.get('unsupported') or () if isinstance(item, dict)]
        line['primed'] = {'indexed': primed.get('indexed'), 'unsupported': len(refused),
                          'firstReason': str(refused[0].get('reason'))[:200] if refused else None,
                          'timedOut': bool(primed.get('timedOut'))}
    if isinstance(problem, dict):
        line['libraryProblem'] = problem.get('kind')
    return line


def remembered_captures(memory):
    """How many of the Floor's slots floor-memory.json last saw holding a capture (its content known), or 0."""
    try:
        return sum(1 for _, _, content in memory.slots() if content)
    except Exception:
        return 0


def ask_firmware():
    """Ask which NAM firmware the unit runs (Enter: the last answer) and keep it in settings.json: it sets
    the NAM blocks of HX Edit's catalog and the import modes. Cancel keeps the last answer."""
    import nam_modes
    from nam_catalog import nam_layers, nam_pedal, save_setting
    current = 'pedal' if nam_pedal() else 'layers' if nam_layers() else 'plain'
    try:
        key = nam_modes.choose_firmware(current)
    except OSError as error:                      # no task dialog: keep the last answer
        print(f'Could not ask for the firmware: {error}')
        return current
    key = key or current
    save_setting('namPedal', key == 'pedal')
    save_setting('namLayers', key in ('pedal', 'layers'))
    return key
