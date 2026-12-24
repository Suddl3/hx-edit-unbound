"""Launch the local Apple Silicon HX Edit Unbound build."""

from contextlib import contextmanager
from datetime import datetime
import argparse
import fcntl
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from threading import Event, Thread
from time import monotonic, sleep

from dsp_costs import NAM_ENGINES
import launch_core
from prepare_editor_macos import EDITOR_BINARY, prepare_editor, run
import user_data


ROOT = Path(__file__).resolve().parent
CONVERTER = ROOT / 'helix-lt-nam' / 'tools' / 'nam2ir.py'
TITLE = 'HX Edit Unbound'
INSTALLED = Path('/Applications/Line6/HX Edit.app')   # Line 6's own install, where a copy is made from
APP_SUPPORT = user_data.folder()          # ~/Library/Application Support/HX Edit Unbound (user_data.py)
# The library view (nam_view.js) and the import gate (nam_import.js) are shared with Windows; native_mac.js is this
# build's adapter for both (docs/MAC-PLAN.md, slice 5e). tone_macos.js reaches the view through toneNamFromView.
# (target_binding.js for its pure restore check only; its installTargetBinding is Windows' and never runs here: the
# Mac's binding is target_binding_macos.js. Slice 3-1)
# The Workbench script (focus_view.js, shared) with the Mac adapter (native_mac.js createFocusViewNativeMac) and the
# bridge to the layouts' panes (pane_macos.js), slice 3-5.
# The DSP meter (slice 3-7a): dsp_meter.js for its views and dspLoadsNow (its installDspMeter is Windows' and never runs
# here), then the Mac's dsp_meter_macos.js.
# The Workbench's setlists (slice 3-7b): setlists.js for its pure reading and device rules (its installSetlists is
# Windows' and never runs here), then the Mac's setlists_macos.js.
# tone_macos.js's place in VIEW_SCRIPTS carries Level's shared logic first (slice 4-4: level_view.js, its Mac adapter in
# tone_macos.js), as the Windows launcher loads level_view.js before tone_view.js.
TONE_SCRIPTS = ('level_view.js', 'tone_macos.js')
VIEW_SCRIPTS = ('native_mac.js', 'target_binding.js', 'target_binding_macos.js', 'nam_view.js', 'nam_import.js',
                'tone_macos.js', 'focus_view.js', 'pane_macos.js', 'dsp_meter.js', 'dsp_meter_macos.js',
                'setlists.js', 'setlists_macos.js', 'chain_macos.js')
IMPORT_INSTALL = 'installNamImport(createNamImportApiMac());'
# The slot check (the .pyw's navigation scripts): read before the view, connected after it with the Mac observer api and
# waker (slice 5e-2). Its host (floor_host_macos.py, slice 6-1) answers hostDeviceChange from IOKit's connection watch,
# prepares the export files and keeps Floor memory.
SLOT_CHECK_SCRIPTS = ('library_slot_state.js', 'automatic_slot_discovery.js', 'native_export_observer.js')
# What the view and the gate send that this launcher only records (structural fields, as the .pyw traces them).
TRACED = {'toneTrace', 'versionRound', 'presetUsage', 'favoritesRemoved', 'slotVerificationEvent', 'startupHold',
          'dspMeter'}
# The start-up hold (slice 5f-3): pane-host-macos.dylib keeps HX Edit's main thread in its initializer, before HX Edit's
# own initializers and main, until the script has installed its hooks (hx_hooks_ready), so the hooks see HX Edit build
# its library (the NAM list's createWidget swap). After this long HX Edit starts anyway and stderr says so.
HOLD_MS = 15000
# The script's last step whatever its install did: HX Edit is released, and the launcher's log says how long it waited.
RELEASE_HOLD = (
    "function releaseStartupHold() {\n"
    "  let held;\n"
    "  try {\n"
    "    held = Number(new NativeFunction(Process.getModuleByName('pane-host-macos.dylib')"
    ".getExportByName('hx_hooks_ready'), 'long', [])());\n"
    "  } catch (error) {\n"
    "    send({type: 'startupHold', stage: 'unavailable', error: String(error.message)});\n"
    "    return;\n"
    "  }\n"
    "  send({type: 'startupHold', stage: held >= 0 ? 'released' : held === -2 ? 'timed-out' : 'none', "
    "ms: held >= 0 ? held : null});\n"
    "}\n")

# The Floor's firmware profile for this launch (floor_firmware_macos.detect, set by main), when a launch learns it: None
# otherwise (an HX Stomp / HX Effects launch), and HX Edit's IR import works as before.
FLOOR_SEEN = None


def refuse_floor_store_import(floor, files):
    """A .nam through HX Edit's own IR import (dropped on its IR list or chosen in its import dialog: nam_import.js
    "convert") on a Floor whose store holds its Lite captures is refused before anything is converted, with what to do
    instead (floor_firmware.refuse_store_import, the same words as on Windows). floor None: nothing to refuse."""
    if floor is not None:
        import floor_firmware
        floor_firmware.refuse_store_import(floor, files)


def script_text(name):
    """One of VIEW_SCRIPTS as the script gets it: tone_macos.js with level_view.js before it (TONE_SCRIPTS)."""
    names = TONE_SCRIPTS if name == 'tone_macos.js' else (name,)
    return '\n'.join((ROOT / part).read_text(encoding='utf-8') for part in names)


CHAIN_OPTIONS = ('chainArt', 'chainArtFiles', 'chainLarge', 'chainNames', 'chainGlow')   # what installChainMac reads


def view_options(options, settings, resources=None):
    """What installNamView reads at launch: the Floor's (floor_host_macos view_options) and, as the .pyw's, "irDots"
    (Mark NAM slots, on unless settings "irNamDots" is false; slice 4-13). And what installChainMac reads (slice 4-15a):
    "chainArt" (settings "chainModelArt", off unless turned on) and the CHAIN pictures the copy has (resources: the
    copy's Contents/Resources; nam_catalog.chain_art_files)."""
    from nam_catalog import chain_art_files
    from workbench_macos import chain_choices
    return {**options, 'irDots': settings.get('irNamDots') is not False,
            'chainArt': settings.get('chainModelArt') is True, **chain_choices(settings),
            'chainArtFiles': chain_art_files(resources) if resources is not None else []}


def binding_options(resources, options=None):
    """What installTargetBindingMac reads (the .pyw's binding_options): every NAM engine the firmware may have, and
    fullBlock when this copy's model definitions have the NAM A2 Full (its rules for the routes that change a block in
    HX Edit itself: target_binding_macos.js fullRefusal, slice 8-3). options: the view's; its liteStore, else its
    pedalStore: a NAM block's Model, else the NAM Pedal block's only, may be store number 128 too (slice 9-2)."""
    import focus_view
    found = {'supportedEngines': list(NAM_ENGINES)}
    if focus_view.FULL_MODEL in focus_view.model_loads(resources):
        found['fullBlock'] = True
    for key in ('liteStore', 'pedalStore'):
        if (options or {}).get(key):
            found[key] = True
            break
    return found


def compose_script(scripts, profiles, sidebar, ir_parameters, options, slot_check=None, tone_options=None,
                   focus_options=None, floor_link=None, binding_options=None):
    """The script injected into HX Edit, in the .pyw's order: adapter, the typed binding, view, import gate and its api,
    TONE3000.

    slot_check: None, or (the SLOT_CHECK_SCRIPTS' texts, the observer's config) to connect the slot check.
    tone_options: what installToneMac reads (slice 2-2: ownPreviews, from Floor memory).
    focus_options: what installFocusView reads (focus_view.FocusView.frida_options), or None to leave it out.
    floor_link: None, or {texts, install}: the Floor link through HX Edit (floor_settings_macos.script_link, slice
    8-2), its scripts after the others and its install once the view and the Workbench are in.
    binding_options: what installTargetBindingMac reads (binding_options above); None: the NAM engines only."""
    (symbols, shared_binding, binding, view, imports, tone, focus, panes, shared_meter, meter, shared_setlists, setlists,
     chain) = scripts
    before, after = '', ''
    link_texts = ''.join(text + '\n' for text in floor_link['texts']) if floor_link else ''
    link_install = floor_link['install'] if floor_link else ''
    if slot_check is not None:
        texts, config = slot_check
        before = '\n'.join(texts) + '\n'
        after = (f"connectNativeExportLibrary({json.dumps(config)}, namView, createNativeExportObserverApiMac(), "
                 "{waker: createSlotDiscoveryWakerMac()});\n")
    # The installs run inside try / finally: HX Edit is released from the start-up hold once they are done, or once
    # one has thrown (the launcher then reports the error and closes HX Edit). The script's files only declare.
    return ("new NativeFunction(Module.getGlobalExportByName('unsetenv'), 'int', ['pointer'])"
            "(Memory.allocUtf8String('DYLD_INSERT_LIBRARIES'));\n"
            f"{RELEASE_HOLD}{before}{symbols}\n{shared_binding}\n{binding}\n{view}\n{imports}\n{tone}\n{focus}\n{panes}\n"
            f"{shared_meter}\n{meter}\n{shared_setlists}\n{setlists}\n{chain}\n{link_texts}"
            "let namView, targetBinding = null, toneView = null, setlists = null;\n"
            "try {\n"
            f"{IMPORT_INSTALL}\n"
            f"namView = installNamView({json.dumps(profiles)}, {int(sidebar)}, {json.dumps(ir_parameters)}, "
            f"{json.dumps(options)}, createNamViewNativeMac());\n"
            # The Workbench menu's Check Floor slots (slice 4-12): optional, a throw leaves the rest running.
            "try { listenCheckSlotsMac(namView); } catch (error) { "
            "send({type: 'toneTrace', reason: 'slot-check', stage: 'unavailable', error: String(error.message)}); }\n"
            # The Unbound menu's Mark NAM slots (slice 4-13): optional, as the line above.
            "try { listenIrDotsMac(namView); } catch (error) { "
            "send({type: 'toneTrace', reason: 'ir-dots', stage: 'unavailable', error: String(error.message)}); }\n"
            # The layouts' panes and the Unbound menu (slice 3-5): optional, a throw leaves HX Edit as it was.
            "try { installPaneHostMac(); } catch (error) { "
            "send({type: 'toneTrace', reason: 'pane-host', stage: 'unavailable', error: String(error.message)}); }\n"
            # The typed binding is optional, as on Windows: a throw leaves it out and the rest runs (slice 3-1).
            "try { targetBinding = installTargetBindingMac("
            f"{json.dumps(binding_options or {'supportedEngines': list(NAM_ENGINES)})}); }} catch (error) {{ "
            "send({type: 'toneTrace', reason: 'target-binding', stage: 'unavailable', error: String(error.message)}); }\n"
            f"toneView = installToneMac(toneNamFromView(namView), {json.dumps(tone_options or {})}, targetBinding);\n"
            # The signal-chain pictures (slice 4-15a): optional, a throw leaves HX Edit's own. A NAM block's slot from
            # the typed binding (the preset tree carries no Index: Floor run s79).
            "try { installChainMac(namView, "
            f"{json.dumps({key: options[key] for key in CHAIN_OPTIONS if key in options})}, "
            "(dsp, name) => targetBinding ? targetBinding.peekSlot(toneView.editor(), dsp, name) : null); } "
            "catch (error) { send({type: 'toneTrace', reason: 'chain-art', stage: 'unavailable', "
            "error: String(error.message)}); }\n"
            # The DSP meter (slice 3-7a): optional, as on Windows; the editor from the model controller.
            "try { installDspMeterMac({}, () => toneView.editor()); } catch (error) { "
            "send({type: 'dspMeter', event: 'unavailable', error: String(error.message)}); }\n"
            # The meter's place in Classic (slice 4-17): optional; the controller from its constructor, so installed
            # before HX Edit builds its window (the start-up hold).
            "try { installDspMeterPlaceMac(); } catch (error) { "
            "send({type: 'dspMeter', event: 'place-unavailable', error: String(error.message)}); }\n"
            # The Workbench's setlists (slice 3-7b): optional, as on Windows; the controller from its constructor, so
            # installed before HX Edit builds its window (the start-up hold).
            "try { setlists = installSetlistsMac(); } catch (error) { "
            "send({type: 'toneTrace', reason: 'setlists', stage: 'unavailable', error: String(error.message)}); }\n"
            # The Workbench script (slice 3-5), as the .pyw installs it: optional, and only with the typed binding.
            + (f"if (targetBinding) try {{ installFocusView({json.dumps(focus_options)}, "
               "{targetBinding, namView: focusNamViewMac(namView), toneView, setlists}, createFocusViewNativeMac()); }"
               " catch (error) { send({type: 'toneTrace', reason: 'focus-view', stage: 'unavailable', "
               "error: String(error.message)}); }\n"
               "else send({type: 'toneTrace', reason: 'focus-view', stage: 'unavailable', error: 'no typed binding'});\n"
               if focus_options is not None else '') +
            f"{after}{link_install}"
            "} finally {\n"
            "releaseStartupHold();\n"
            "}\n"
            "send({type: 'ready'});")


def view_message(payload, trace=launch_core.trace, save_setting=None, say=None):
    """The view's own messages: records and settings. True when handled here."""
    kind = payload.get('type')
    if kind in TRACED:
        trace({key: value for key, value in payload.items() if key not in ('text', 'name', 'path', 'file', 'files')})
        if kind == 'versionRound' and payload.get('stage') == 'done' and isinstance(payload.get('text'), str) \
                and payload['text']:
            # (version slots at save time: what a save or a discard cleared, or kept and why; Windows says it on the
            # Workbench, the Mac beside HX Edit. Slice 6-3)
            try:
                (say or version_notice)(payload['text'])
            except Exception as error:   # (never raised into Frida's message thread)
                print(f'Could not show the version round: {error}', file=sys.stderr, flush=True)
        return True
    if kind == 'sidebarWidth':
        if save_setting is None:
            from nam_catalog import save_setting
        try:
            save_setting('sidebarWidth', int(payload['width']))
        except (OSError, TypeError, ValueError, KeyError) as error:
            print(f'Could not save the sidebar width: {error}', file=sys.stderr, flush=True)
        return True
    # (Floor memory and the slot check's messages go to floor_host_macos.MacFloorHost, slice 6-1)
    return False


def notice(text):
    """A start-up notice that never stops the launch: shown beside HX Edit, logged in trace.log."""
    launch_core.trace({'type': 'startup', 'event': 'notice', 'text': str(text)[:300]})
    Thread(target=dialog, args=(text,), daemon=True).start()


def version_notice(text):
    """What a save or a discard did with a version's slots (nam_view.js versionRoundWords): an informational alert
    beside HX Edit, off Frida's message thread."""
    Thread(target=dialog, args=(text,), kwargs={'note': True}, daemon=True).start()


def dialog(text, confirm=False, note=False):
    buttons = ('buttons {"Cancel", "Continue"} default button "Continue" cancel button "Cancel"' if confirm
               else 'as informational' if note else 'as critical')
    result = subprocess.run(
        ['/usr/bin/osascript', '-e', 'on run argv', '-e', 'activate',   # (to the front: the launcher is a background helper)
         '-e', f'display alert "{TITLE}" message (item 1 of argv) {buttons}', '-e', 'end run',
         '--', str(text)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return result.returncode == 0


@contextmanager
def single_instance():
    APP_SUPPORT.mkdir(parents=True, exist_ok=True)
    with (APP_SUPPORT / 'editor.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Close HX Edit Unbound before starting it again.') from None
        if subprocess.run(['/usr/bin/pgrep', '-xq', 'HX Edit']).returncode == 0:
            raise RuntimeError('Close the open HX Edit window, then start HX Edit Unbound again.')
        yield


def editor_libusb(source):
    """The libusb HX Edit ships, for asking the Floor before the copy is made (slice 4-1b): the source app's when one
    is given, else the bundled copy's, else the installed HX Edit's."""
    apps = [Path(source)] if source is not None and Path(source).suffix == '.app' else []
    if (ROOT / 'HX Edit.app' / EDITOR_BINARY).is_file():
        apps.append(ROOT / 'HX Edit.app')
    apps.append(INSTALLED)
    return apps[0] / 'Contents' / 'MacOS' / 'libusb-1.0.0.dylib'


def floor_names(with_floor):
    """HX Edit's names as the Floor has them (look sync, the .pyw's gear_now): True for the real gear names when the last
    reading of the Floor for this library says its firmware shows them, False for Helix names; None (the Real gear names
    setting decides, as before) when no reading says, without a Floor, or when it can't be worked out."""
    if not with_floor:
        return None
    try:
        import floor_send
        from nam_catalog import load_settings
        shown = floor_send.gear_shown(load_settings(), floor=True)
        return shown['names'] == 'real' if isinstance(shown, dict) and shown.get('names') in ('helix', 'real') else None
    except Exception as error:                  # (a convenience: never a failed launch)
        launch_core.trace({'type': 'gear', 'event': 'follow-failed', 'error': str(error)[:200]})
        return None


def working_editor(source, workspace, hx_nam=None, *, floor=None):
    """floor: the Floor's profile the copy's NAM blocks follow (floor_firmware_macos.catalog_profile, slice 4-1b), or
    None. The bundled copy is used while its NAM blocks match it; otherwise a copy is made from the installed HX Edit
    with the Floor's blocks and costs, as the .pyw's prepare_copy(floor=...) does."""
    from nam_catalog import model_names, patch_hx_catalog, rename_stock_models

    names = model_names(APP_SUPPORT / 'custom-names.csv', real=floor_names(floor is not None))
    bundled = ROOT / 'HX Edit.app'
    destination = workspace / 'HX Edit.app'
    fitting = True
    if floor is not None and source is None and (bundled / EDITOR_BINARY).is_file():
        from floor_firmware_macos import copy_matches
        fitting = copy_matches(floor, bundled / 'Contents' / 'Resources')
    if source is None:
        if fitting and (bundled / EDITOR_BINARY).is_file():
            if not names and not hx_nam:
                return bundled / EDITOR_BINARY
            run('/usr/bin/ditto', bundled, destination)
            resources = destination / 'Contents' / 'Resources'
            if hx_nam:
                patch_hx_catalog(resources, hx_nam)
            if names:
                rename_stock_models(resources, names)
            run('/usr/bin/codesign', '--force', '--sign', '-', destination)
            return destination / EDITOR_BINARY
        installed = INSTALLED
        installer = Path.home() / 'Downloads' / 'HXEdit.dmg'
        if installed.is_dir():
            source = installed
        elif installer.is_file():
            source = installer
        else:
            raise FileNotFoundError('Install Line 6 HX Edit 3.82 in /Applications/Line6 or put the official '
                                    'HXEdit.dmg in Downloads. To use another path, pass --hx-edit-source.')
    with tempfile.TemporaryDirectory(prefix='source-', dir=workspace) as work:
        return prepare_editor(source.expanduser().resolve(), destination, Path(work), model_names=names, hx_nam=hx_nam,
                              floor=floor)


def floor_host(workspace, record):
    """The slot check's host and Floor memory (slice 6-1), or None: then HX Edit runs without the slot check, as
    before, and the start-up notice says so."""
    try:
        from floor_host_macos import MacFloorHost
        return MacFloorHost(workspace, record=record)
    except Exception as error:
        record({'type': 'startup', 'event': 'floor-host-unavailable', 'error': str(error)[:200]})
        notice(f'HX Edit Unbound cannot check the Floor\'s slots this time: {error}')
        return None


def training_options(library, converter):
    """TonePreview's Versions and Hear (slice 4-3), as the .pyw gives them: on with the Floor host's library unless
    HX_EDIT_NO_OPTIMIZE=1; the training tools come on first use (nam_tools). level_di: NAM's reamp file in the shipped
    helper scripts (Hear's test guitar when no take of the player's own is kept)."""
    import nam_tools
    reamp = nam_tools.fit_folder(converter) / 'tools' / 'nam_v3_input.wav'
    optimize = bool(library and os.environ.get('HX_EDIT_NO_OPTIMIZE') != '1')
    return {'optimize': optimize, 'level_di': reamp if optimize and reamp.is_file() else None}


def level_options(library, resources):
    """TonePreview's Level presets (slice 4-5a), as the .pyw turns them on: with the Floor host's library unless
    HX_EDIT_NO_LEVEL=1. LevelFlow measures with the Mac's measurer (nam_level_measure_macos.py in resources: the Floor
    as Core Audio's HELIX Audio) and loads presets over CoreMIDI (midi_macos, slice 4-2)."""
    if not library or os.environ.get('HX_EDIT_NO_LEVEL') == '1':
        return {'level': False}
    import midi_macos
    import nam_level
    measurer = Path(resources) / 'nam_level_measure_macos.py'
    return {'level': True, 'level_files': {'meter_factory': lambda di: nam_level.Meter(di, measurer=measurer),
                                           'load_preset': midi_macos.load_preset}}


def index_library(floor, workspace, record):
    """The library's index for this launch, as the .pyw's prime_library before HX Edit starts: each capture converted
    offline, so a User IR slot read back from the Floor is known as that capture again after a restart (without it every
    capture showed "On this PC" at each launch). Here the library exists only once HX Edit runs, so it is built in the
    background and the slot check is given the new metadata when it is done."""
    def run():
        from floor_inventory import prime_library
        try:
            result = prime_library(floor.library, CONVERTER, Path(workspace) / 'library-index', timeout=120)
            record({'type': 'startup', 'event': 'library-index', 'indexed': result['indexed'],
                    'unsupported': len(result['unsupported']), 'timedOut': result['timedOut']})
        except Exception as error:     # (the launch goes on: captures then show only on this PC, as before)
            record({'type': 'startup', 'event': 'library-index-failed', 'error': str(error)[:200]})
        floor.payloads_changed()
    Thread(target=run, daemon=True, name='library-index').start()


def bring_editor_forward(editor, process, record):
    """HX Edit to the front once its hooks are in. The launcher starts it directly (DYLD_INSERT_LIBRARIES), not through
    Launch Services, and the launcher itself is a background app, so macOS left HX Edit behind the Terminal or Finder
    window it was started from. Opening its .app again goes through Launch Services, which brings the running copy
    forward. Only while it runs: once it has quit, the same call would start a plain HX Edit without the hooks."""
    if process.poll() is not None:
        return
    app = Path(editor).parents[2]
    try:
        subprocess.run(['/usr/bin/open', str(app)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        record({'type': 'startup', 'event': 'editor-forward'})
    except Exception as error:    # (whatever it was, the launch goes on: HX Edit stays where it is)
        record({'type': 'startup', 'event': 'editor-forward-failed', 'error': str(error)[:200]})


def run_editor(editor, workspace, profiles, scan_failed, *, firmware=None, floor_settings_now=None, store_now=None):
    """firmware: the Floor's profile for this launch (floor_firmware_macos.detect, slice 4-1), or None (an HX Stomp /
    HX Effects launch, or a test): TonePreview then keeps its defaults. floor_settings_now: this launch's Floor settings
    (floor_settings_macos.FloorSettingsMac, slice 8-2), or None. store_now: this launch's capture store
    (floor_store_macos.FloorStoreMac, slice 8-4), or None."""
    import frida
    from nam_convert import convert_batch, stage_tone_import, validate_import
    from tone_browser_macos import MacToneBrowser
    from tone_preview import TonePreview

    with socket.socket() as server:
        server.bind(('127.0.0.1', 0))
        address, port = server.getsockname()
    token = secrets.token_hex(32)
    gadget = workspace / 'gadget.dylib'
    shutil.copyfile(ROOT / 'gadget.dylib', gadget)
    # The gadget does not hold HX Edit (on_load "resume"): its own "wait" let go at a client's attach, before any
    # script loaded (Floor session, slice 5). The pane host holds it instead (HOLD_MS), and is inserted after the gadget:
    # dyld runs inserted libraries' initializers in their order, so the gadget listens before the pane host waits.
    gadget.with_suffix('.config').write_text(json.dumps({'interaction': {
        'type': 'listen', 'address': address, 'port': port, 'token': token, 'on_load': 'resume',
    }}), encoding='utf-8')
    manager = frida.get_device_manager()
    endpoint = f'{address}:{port}'
    browser = ROOT / 'pane-host-macos.dylib'
    # (after Floor run s88: HX Edit opens where it was with the Floor, not ~5 s on the built-in display first)
    import hx_window_place_macos
    hx_window_place_macos.open_where_the_floor_was(launch_core.trace)
    process = subprocess.Popen([str(editor)], cwd=editor.parent,
                               env={**os.environ, 'DYLD_INSERT_LIBRARIES': f'{gadget}:{browser}',
                                    'HX_UNBOUND_HOLD_MS': str(HOLD_MS)})
    device = floor = layouts = meter = None
    try:
        device = manager.add_remote_device(endpoint, token=token)
        deadline = monotonic() + 10
        while True:
            try:
                session = device.attach(process.pid)
                break
            except (frida.ServerNotRunningError, frida.TransportError) as error:
                if process.poll() is not None or monotonic() >= deadline:
                    raise RuntimeError('Could not initialize HX Edit Unbound.') from error
                sleep(0.1)

        ready, detached = Event(), Event()
        session.on('detached', lambda *_: detached.set())
        errors = []
        from nam_catalog import ir_parameters, sidebar_width
        scripts = [script_text(name) for name in VIEW_SCRIPTS]
        # (the Mac copy's own model definitions: which parameters of each model hold an IR slot, for Clear's check)
        resources = editor.parents[1] / 'Resources'
        # HX_UNBOUND_MAC_TRACE=1: what the view records (tab switches, imports, slot checks) goes to stderr as well,
        # from the first instant: an outside trace attaches only after HX Edit is running.
        echo = os.environ.get('HX_UNBOUND_MAC_TRACE') == '1'

        def record(line):
            launch_core.trace(line)
            if echo:
                print(f"{datetime.now():%H:%M:%S.%f}"[:-3], json.dumps(line), file=sys.stderr, flush=True)
        floor = floor_host(workspace, record)
        # The Workbench and Focus Mode (slice 3-5): the shared drivers on this copy's Resources, their panes in HX
        # Edit's window through the script. Without them HX Edit runs as before and the trace says why.
        posting = {}

        def post(kind, payload):
            if posting.get('script') is not None and not detached.is_set() and process.poll() is None:
                posting['script'].post({'type': kind, 'payload': payload})
        layouts = focus_options = None
        try:
            import workbench_macos
            layouts = workbench_macos.mac_layouts(resources, post, record, firmware=firmware)
            focus_options = workbench_macos.frida_options(layouts)
        except Exception as error:
            record({'type': 'focusView', 'event': 'unavailable', 'error': str(error)[:300]})
        # The DSP meter in Classic (slice 4-17): pane_host_macos.m's meter pane on HX Edit's redo row, hidden while the
        # Workbench or Focus Mode covers Classic (their own meters show).
        from classic_meter_macos import ClassicMeter
        meter = ClassicMeter(lambda command: post('paneCommand', command), record)
        if layouts is not None:
            # (slice 8-2: the Floor settings page in the Workbench's options, its two messages to the settings)
            layouts.floor_settings = floor_settings_now
            # (slice 8-4: the capture store's state on the library page, its Send / Remove and the Floor view's actions)
            layouts.store = store_now
            if floor_settings_now is not None:
                layouts.workbench.show_options(layouts.options())
            layouts.on_classic = meter.set_classic
            meter.set_classic(layouts.classic_shown())
            # (the send window to the front, asked 2026-12-12: its process id from floor_tools_macos' wrapper)
            import floor_tools_macos
            floor_tools_macos.bring_window_forward_with(layouts.window_started)
            floor_tools_macos.place_window_near(process.pid)    # (the window on HX Edit's screen, after s84)
        options, slot_check, tone_options = {}, None, {}
        if floor is not None:
            options = floor.view_options()
            tone_options = floor.tone_options()
            slot_check = ([(ROOT / name).read_text(encoding='utf-8') for name in SLOT_CHECK_SCRIPTS],
                          floor.slot_check_config())
        from nam_catalog import load_settings
        options = view_options(options, load_settings(), resources)
        if store_now is not None:
            options.update(store_now.view_options())     # (the store's words and models, as the .pyw's; slice 8-4)
            # (slice 9-2: whose blocks' Model is a store number, for the library's and TONE3000's block)
            tone_options.update({key: options[key] for key in ('liteStore', 'pedalStore') if key in options})
        # The Floor link through HX Edit (floor_link_macos.js): once, for the capture store's sender and, when changing,
        # the settings' (slices 8-2, 8-4)
        import floor_store_macos
        floor_link = None
        try:
            floor_link = floor_store_macos.link_script(ROOT, store_now, floor_settings_now)
        except OSError as error:
            record({'type': 'floorLink', 'event': 'unavailable', 'error': str(error)[:200]})
        script = session.create_script(compose_script(scripts, profiles, sidebar_width(), ir_parameters(resources),
                                                      options, slot_check, tone_options=tone_options,
                                                      focus_options=focus_options, floor_link=floor_link,
                                                      binding_options=binding_options(resources, options)))
        posting['script'] = script
        if floor_settings_now is not None and floor_link is not None:
            # A Floor setting changed from the page, through HX Edit's own link (floor_settings_change on
            # floor_link_macos.js); the page drawn again as a change goes
            floor_settings_now.attach(lambda name, *args: getattr(script.exports_sync, name)(*args), detached,
                                      on_change=layouts.floor_settings_changed if layouts is not None else None)
        if floor_settings_now is not None and layouts is not None:
            # (Back up and Restore of the Unbound settings, slice 9-6: after the changes, which a restore goes through)
            if floor_settings_now.attach_files(layouts.floor_settings_changed) is not None:
                layouts.workbench.show_options(layouts.options())
        if store_now is not None and floor_link is not None:
            # Send / Remove capture to Floor at once through HX Edit's own link (floor_store_live.LiveStore over
            # floor_link_macos.js), as the .pyw's live_store
            store_now.attach(lambda name, *args: getattr(script.exports_sync, name)(*args), detached,
                             library=floor.library if floor is not None else None,
                             notice=layouts.workbench.notice if layouts is not None else None)
        if floor is not None:
            floor.attach(script, detached)
        key = os.environ.get('T3K_PUBLISHABLE_KEY', '').strip()
        if not key:
            try:
                key = (APP_SUPPORT / 'tone3000-publishable-key').read_text(encoding='utf-8').strip()
            except OSError:
                pass

        def make_browser(window, bounds, disconnected):
            # (slice 4-14: the Floor look page's Send / Apply / Check go the Mac's way, MacLayouts.look_hand_over)
            return MacToneBrowser(script, preview.session, window, bounds, disconnected,
                                  hand_over=layouts.look_hand_over if layouts is not None else None)

        # The library page (slice 6-2) runs on the Floor host's library and memory, as in the .pyw's navigation mode;
        # without a host there is no library and TONE3000 runs as before.
        # The Floor's NAM blocks and loads, as the .pyw gives them (slice 4-1): a version block only when the Floor and
        # this copy's catalog both have it.
        blocks = {}
        if firmware is not None:
            from floor_firmware_macos import preview_options
            blocks = preview_options(firmware, resources)
        preview = TonePreview(script, workspace, CONVERTER, detached, lambda text, _: dialog(text),
                              browser_factory=make_browser, client_id=key,
                              library=floor.library if floor is not None else None,
                              payload_callback=floor.payloads_changed if floor is not None else None,
                              slot_usage=floor.slot_usage if floor is not None else None, **blocks,
                              # (what TONE3000's Put on Floor may do: this launch's Floor answer, as the .pyw's floor=;
                              # slice 8-5)
                              floor=firmware if floor is not None else None,
                              **training_options(floor is not None, CONVERTER),
                              **level_options(floor is not None, ROOT))
        if store_now is not None:
            store_now.attach_preview(preview)      # (TONE3000's Put on Floor through HX Edit's link, slice 8-5)
        if layouts is not None:
            # (slice 3-6: TONE3000 over the Workbench's lower panel, its tray and the Plays on row)
            layouts.attach_preview(preview)
            if floor is not None:
                # (the Lite migration, as the .pyw's lite_migration: before the library view, which draws its part)
                layouts.attach_migration(store_now, floor, floor.library)
                layouts.attach_library(floor.library)    # (slice 4-7: the Workbench's NAM library view)

        def receive(event, _data):
            if event['type'] == 'error':
                detail = event.get('stack', event.get('description', 'HX Edit Unbound hook failed.'))
                errors.append(detail)
                print(detail, file=sys.stderr, flush=True)
                ready.set()
                return
            payload = event.get('payload', {})
            kind = payload.get('type')
            if floor_settings_now is not None:
                floor_settings_now.note(payload)     # (the settings' sender's own word on its install, slice 8-2)
            if store_now is not None:
                store_now.note(payload)              # (the store's sender's own word on its install, slice 8-4)
            if meter.receive(payload):
                return
            floor_handled = floor is not None and floor.receive(payload)
            if layouts is not None:
                layouts.migration_note(payload)      # (after the host's floorInventory, as the .pyw's lite_migration)
            if floor_handled and kind not in TRACED:
                return
            if layouts is not None and layouts.receive(payload):
                return
            if view_message(payload, record):
                return
            if kind == 'ready':
                ready.set()
            elif kind == 'trace':
                print(f"{datetime.now():%H:%M:%S.%f}"[:-3], payload.get('text'), file=sys.stderr, flush=True)
            elif kind in {'toneStart', 'toneBounds', 'toneReply', 'toneFocus', 'toneTarget'}:
                preview.receive(payload)
            elif kind == 'toneBrowserEvent':
                if preview.browser:
                    preview.browser.receive(payload['event'])
            elif kind in {'importError', 'toneError'}:
                Thread(target=dialog, args=(payload['message'],), daemon=True).start()
            elif kind in {'convert', 'validateImport', 'stageTone'}:
                try:
                    if kind == 'convert':
                        # No mode chooser on macOS: the lighter versions need the training tools, phase 4.
                        refuse_floor_store_import(FLOOR_SEEN, payload['files'])
                        result = {'files': convert_batch(payload['files'], workspace, CONVERTER)}
                    elif kind == 'stageTone':
                        staged = stage_tone_import(payload['file'], workspace, audition=payload['audition'])
                        result = {'file': str(staged)}
                    else:
                        result = {'profiles': validate_import(payload['files'], payload['firstSlot'],
                                                               set(payload['occupied']), payload['namOnly'])}
                except Exception as error:
                    result = {'error': str(error)}
                if process.poll() is None:
                    script.post({'type': 'converted', 'payload': result})

        script.on('message', receive)
        script.load()
        if not ready.wait(5) or errors:
            raise RuntimeError(errors[0] if errors else 'HX Edit Unbound did not initialize its hooks.')
        if layouts is not None and layouts.start():
            # (slice 3-7c: the Workbench kept for this launch; HX Edit's window is covered until its page is up)
            record({'type': 'workbench', 'event': 'start', 'layout': 'workbench'})
        bring_editor_forward(editor, process, record)
        if floor is not None and not floor.start():
            record({'type': 'startup', 'event': 'floor-watch-unavailable'})
        if floor is not None:
            index_library(floor, workspace, record)
        code = process.wait()
        detached.set()
        if preview.thread:
            preview.thread.join(timeout=2)
        if code:
            raise RuntimeError(errors[0] if errors else f'HX Edit closed with exit status {code}.')
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(3)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        if floor is not None:
            floor.close()
        if meter is not None:
            meter.close()
        if layouts is not None:
            layouts.close()
        if device is not None:
            manager.remove_remote_device(endpoint)


def last_firmware():
    from nam_catalog import nam_layers, nam_pedal
    return 'pedal' if nam_pedal() else 'layers' if nam_layers() else 'plain'


def main():
    from nam_inventory import HX_NAM_DEVICES

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--lt-nam', action='store_true', help='Skip the firmware question and use the last answer.')
    parser.add_argument('--hx-nam', choices=HX_NAM_DEVICES, help='Confirm the device runs NAM A2 Lite on preset ID 555.')
    parser.add_argument('--hx-edit-source', type=Path, help='Local HX Edit 3.82 app, PKG or DMG')
    args = parser.parse_args()
    from nam_inventory_macos import scan_profiles

    with single_instance(), tempfile.TemporaryDirectory(prefix='hx-edit-nam-') as work:
        # Which NAM firmware the unit runs (Cancel: the last answer), as on Windows, but asked only after the Floor (below)
        # and only when it gives no known profile: with one, the copy and TONE3000 follow it and the answer changes
        # nothing (tmuka's test of #63: the LT's firmwares offered on a Floor). --lt-nam: the last answer, unasked.
        firmware = 'plain' if args.hx_nam else last_firmware() if args.lt_nam else None
        workspace = Path(work)
        # (look sync, the .pyw's: a preset's look left unsaved goes before the Floor is read or a waiting look sent)
        from workbench_macos import drop_look_draft
        drop_look_draft('start', launch_core.trace)
        # Which NAM blocks the Floor has (editor command 0x4f, slice 4-1), asked as the .pyw asks it: before HX Edit
        # takes the USB link and before its copy is made (4-1b), through the libusb HX Edit ships. Never stops a launch.
        floor = reading = floor_settings_now = store_now = None
        if not args.hx_nam:
            from floor_firmware_macos import catalog_profile, detect, trace_line
            from floor_tools_macos import (keep_awake_during_sends, prepare as prepare_floor_tools, read_after_close,
                                           start_read)
            from nam_catalog import load_settings
            # (slice 4-8a: the Floor tools, and the libusb HX Edit ships for them as for the question below)
            prepare_floor_tools(editor_libusb(args.hx_edit_source), load_settings())
            # (slice 4-8b2: the Mac stays awake while Send to Floor's window runs)
            keep_awake_during_sends()
            # (slice 8-2: the Floor settings page's reading, on the question's channel right after its answer, as the .pyw)
            from floor_settings_macos import FloorSettingsMac
            floor_settings_now = FloorSettingsMac(trace=launch_core.trace)
            started = monotonic()
            floor = detect(CONVERTER.parent, editor_libusb(args.hx_edit_source), then=floor_settings_now.then)
            launch_core.trace(trace_line(floor, monotonic() - started))
            floor_settings_now.after_question()
            # (slice 8-4: the capture store's sessions on the question's libusb link, sharing the settings' Floor job)
            from floor_store_macos import FloorStoreMac
            store_now = FloorStoreMac(floor, libusb=editor_libusb(args.hx_edit_source), firmware_tools=CONVERTER.parent,
                                      trace=launch_core.trace, job=floor_settings_now.job)
            store_now.tell_panes()
            print(f'Floor firmware: {floor.describe()} ({floor.source})', file=sys.stderr, flush=True)
        asked = firmware is None
        if asked:
            if catalog_profile(floor) is not None:
                firmware, asked = last_firmware(), False
            else:
                firmware = launch_core.ask_firmware()
        if floor is not None:
            # What the Floor holds, for Floor look's Art packs (slice 4-8a, the .pyw's floor_start_work), then a waiting
            # look (4-8b2): while the copy is made, after the question above and before the profile scan (each uses the
            # USB link in turn)
            reading = start_read(launch_core.trace, before=store_now.launch_session)
        # (the copy's NAM blocks follow the Floor's known profile, as on Windows' Floor launch; slice 4-1b)
        editor = working_editor(args.hx_edit_source, workspace, args.hx_nam,
                                floor=catalog_profile(floor) if floor is not None else None)
        if reading is not None:
            reading.join()                       # (the reading is capped: floor_tools_macos.START_CAP)
        try:
            profiles = scan_profiles(CONVERTER.parent, editor.with_name('libusb-1.0.0.dylib'), args.hx_nam)
            scan_failed = False
        except Exception as error:
            if args.hx_nam:
                raise
            print(f'Could not scan Helix NAM profiles: {error}', file=sys.stderr, flush=True)
            profiles, scan_failed = {}, True
            notice('HX Edit Unbound could not read the NAM captures on the Helix, so their names are not shown. '
                   'If the Floor was just switched on, close HX Edit and start HX Edit Unbound again.')
        line = launch_core.startup_line(floor, None, None)
        line.update(platform='macos', firmwareAnswer=firmware, firmwareAsked=asked, profiles=len(profiles),
                    scanFailed=scan_failed)
        launch_core.trace(line)
        global FLOOR_SEEN
        FLOOR_SEEN = floor                       # (HX Edit's own .nam import is refused on a Lite-store Floor, as on Windows)
        run_editor(editor, workspace, profiles, scan_failed, firmware=floor, floor_settings_now=floor_settings_now,
                   store_now=store_now)
        drop_look_draft('close', launch_core.trace)      # (HX Edit let the preset go unsaved: so does its look)
        # (slice 8-4: the capture store's queue once more after HX Edit let the link go, before the look and the
        # reading; a session cut off by its watchdog may still hold the link: they wait for the next start, as the .pyw)
        closed = store_now.close() if store_now is not None else None
        if floor is not None and not (closed is not None and closed.worker_alive):
            # (once HX Edit has let the link go: a waiting look, then what the next start shows first; nothing when the
            # send window has the link, 4-8b2)
            read_after_close(launch_core.trace)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(error, file=sys.stderr)
        launch_core.trace({'type': 'startup', 'event': 'failed', 'error': str(error)[:300]})
        dialog(error)
        sys.exit(1)
