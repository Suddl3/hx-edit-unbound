"""Mac phase 1, slice 5f-3: the start-up hold. pane-host-macos.dylib keeps HX Edit's main thread in its initializer
(before HX Edit's own initializers and main) until the script has installed its hooks and calls hx_hooks_ready(), or
until the launcher's timeout passes; the gadget no longer holds (its "wait" let go at a client's attach). Floor test 2,
slice 5: HX Edit built its NAM list before the createWidget swap was in, so the list showed no slot numbers.

The native tests run the real library inserted into a throwaway program, with a stand-in for the gadget (a library
inserted before it whose thread plays the script: it "installs", then calls hx_hooks_ready). No HX Edit, no Frida."""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')
CLANG = Path('/usr/bin/clang')
FIXTURE = ROOT / 'tests' / 'fixtures' / 'hx-edit-3.82-macos-arm64.symbols'

# The program HX Edit stands for: its own initializer, then main. Prints one JSON line.
PROGRAM = r'''
#include <dlfcn.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
extern _Atomic int scriptInstalled;
static int ownInitMain = -1, installedAtOwnInit = -1;
__attribute__((constructor)) static void own(void) {
    ownInitMain = pthread_main_np();
    installedAtOwnInit = atomic_load(&scriptInstalled);
}
int main(void) {
    long (*ready)(void) = (long (*)(void))dlsym(RTLD_DEFAULT, "hx_hooks_ready");
    printf("{\"installedAtMain\": %d, \"installedAtOwnInit\": %d, \"ownInitOnMain\": %d, \"inherited\": %s, "
           "\"lateReady\": %ld}\n", atomic_load(&scriptInstalled), installedAtOwnInit, ownInitMain,
           getenv("HX_UNBOUND_HOLD_MS") ? "true" : "false", ready ? ready() : -99);
    return 0;
}
'''

# The gadget's stand-in: its initializer starts the "script" thread and returns (as on_load "resume" does).
# SCRIPT_MS: how long the install takes; SCRIPT_READY=0: the script never calls hx_hooks_ready.
SCRIPT = r'''
#include <dlfcn.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
_Atomic int scriptInstalled = 0;
static void *run(void *unused) {
    const char *delay = getenv("SCRIPT_MS"), *call = getenv("SCRIPT_READY");
    usleep((useconds_t)(delay ? atoi(delay) : 0) * 1000);
    atomic_store(&scriptInstalled, 1);
    if (call && atoi(call) == 0) return NULL;
    long (*ready)(void) = (long (*)(void))dlsym(RTLD_DEFAULT, "hx_hooks_ready");
    fprintf(stderr, "script: hx_hooks_ready answered %ld\n", ready ? ready() : -99);
    return NULL;
}
__attribute__((constructor)) static void start(void) {
    pthread_t thread;
    pthread_create(&thread, NULL, run, NULL);
    pthread_detach(thread);
}
'''


@unittest.skipUnless(sys.platform == 'darwin' and CLANG.exists(), 'macOS compiler')
class TheHoldInAProgram(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.work = tempfile.TemporaryDirectory()
        work = Path(cls.work.name)
        cls.host, cls.script, cls.program = work / 'pane-host-macos.dylib', work / 'script.dylib', work / 'program'
        common = [str(CLANG), '-arch', 'arm64', '-mmacosx-version-min=11.0', '-Wall', '-Werror']
        subprocess.run([*common, '-fobjc-arc', '-framework', 'Cocoa', '-framework', 'WebKit', '-framework',
                        'QuartzCore', '-dynamiclib', str(SRC / 'pane_host_macos.m'), str(SRC / 'window_host_macos.m'),
                        '-o', str(cls.host)], check=True, capture_output=True)
        (work / 'script.c').write_text(SCRIPT, encoding='utf-8')
        (work / 'program.c').write_text(PROGRAM, encoding='utf-8')
        subprocess.run([*common, '-dynamiclib', str(work / 'script.c'), '-o', str(cls.script)], check=True,
                       capture_output=True)
        # (the program reads the stand-in's flag: linked against it, so the flag is one variable)
        subprocess.run([*common, str(work / 'program.c'), str(cls.script), '-o', str(cls.program)], check=True,
                       capture_output=True)

    @classmethod
    def tearDownClass(cls):
        cls.work.cleanup()

    def launch(self, first='script', hold='4000', script_ms='300', ready='1'):
        libraries = [str(self.script), str(self.host)]
        if first == 'host':
            libraries.reverse()
        env = {**os.environ, 'DYLD_INSERT_LIBRARIES': ':'.join(libraries), 'SCRIPT_MS': script_ms,
               'SCRIPT_READY': ready}
        env.pop('HX_UNBOUND_HOLD_MS', None)
        if hold is not None:
            env['HX_UNBOUND_HOLD_MS'] = hold
        run = subprocess.run([str(self.program)], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout.strip().splitlines()[-1]), run.stderr

    def test_main_waits_until_the_hooks_say_they_are_in(self):
        result, log = self.launch()
        self.assertEqual(result['installedAtOwnInit'], 1)       # (before HX Edit's own initializers, too)
        self.assertEqual(result['installedAtMain'], 1)
        self.assertEqual(result['ownInitOnMain'], 1)
        self.assertIn('start-up hold: HX Edit waits for the hooks (up to 4000 ms)', log)
        self.assertRegex(log, r'start-up hold released by the hooks after \d+ ms')
        held = int(log.split('hx_hooks_ready answered ')[1].split()[0])
        self.assertGreaterEqual(held, 250)
        self.assertLess(held, 4000)
        self.assertNotIn('timed out', log)
        # (released once: a second call is told nothing is held; the variable is not passed on)
        self.assertEqual(result['lateReady'], -1)
        self.assertFalse(result['inherited'])

    def test_without_the_hold_main_runs_before_the_install_ends(self):
        # The control: what the Floor saw (the hooks race HX Edit's start-up).
        result, log = self.launch(hold=None)
        self.assertEqual(result['installedAtMain'], 0)
        self.assertNotIn('start-up hold', log)
        self.assertEqual(result['lateReady'], -1)

    def test_a_timeout_lets_hx_edit_start_and_says_so(self):
        result, log = self.launch(hold='400', script_ms='0', ready='0')
        self.assertEqual(result['installedAtMain'], 1)
        self.assertRegex(log, r'start-up hold timed out after \d+ ms: HX Edit starts before the hooks are in')
        self.assertNotIn('released by the hooks', log)
        self.assertEqual(result['lateReady'], -2)                # (the script's late call: "timed out")

    def test_a_slow_install_is_told_the_hold_timed_out(self):
        result, log = self.launch(hold='300', script_ms='1200')
        self.assertEqual(result['installedAtMain'], 0)
        self.assertIn('timed out', log)
        # (main has printed already: the script's answer comes at exit or not at all; it never releases twice)
        self.assertNotIn('released by the hooks', log)

    def test_the_gadget_must_be_inserted_first(self):
        # dyld runs inserted libraries' initializers in their order: with the pane host first, the "gadget" starts only
        # once the hold has timed out (measured with Frida 17.5.2's gadget too; docs/MAC-PLAN.md, slice 5f-3).
        result, log = self.launch(first='host', hold='500', script_ms='100')
        self.assertIn('timed out', log)
        self.assertEqual(result['installedAtOwnInit'], 0)

    def test_nothing_is_held_without_the_variable_or_with_a_bad_one(self):
        for hold in (None, '0', '-5', 'x'):
            result, log = self.launch(hold=hold, script_ms='0')
            self.assertNotIn('start-up hold', log, hold)
            self.assertFalse(result['inherited'], hold)


def mac_launcher():
    spec = importlib.util.spec_from_file_location('mac_launcher_5f3', SRC / 'start-hx-edit-nam-macos.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(NODE, 'node is not installed')
@unittest.skipIf(os.name == 'nt', 'fcntl')
class TheScriptReleasesTheHold(unittest.TestCase):
    """The composed script under Frida stand-ins: hx_hooks_ready is called once, after every hook is in."""

    def run_composed(self, answer='42', export=True, tone_patch=None, slot_check=False):
        from test_mac_view_launcher import STAND_INS
        launcher = mac_launcher()
        scripts = [(SRC / name).read_text(encoding='utf-8') for name in launcher.VIEW_SCRIPTS]
        if tone_patch:
            tone = launcher.VIEW_SCRIPTS.index('tone_macos.js')
            head = 'function installToneMac(nam, options = {}, binding = null) {'
            scripts[tone] = scripts[tone].replace(head, head + tone_patch)
        check = None
        if slot_check:
            check = ([(SRC / name).read_text(encoding='utf-8') for name in launcher.SLOT_CHECK_SCRIPTS],
                     {'request': 'r', 'repeat': True, 'automatic': True, 'requireHostMonitor': True})
        script = launcher.compose_script(scripts, {'3': 'Clean'}, 300, {}, {}, check)
        names = [line.split(None, 1)[1] for line in FIXTURE.read_text(encoding='utf-8').splitlines()
                 if line and not line.startswith('#')]
        hold = r'''
const hostLibrary = {name: 'pane-host-macos.dylib', getExportByName(name) {
  if (name !== 'hx_hooks_ready') return mk(72);
  if (!EXPORT) throw new Error('no hx_hooks_ready');
  return mk(999);
}};
const realProcessModule = Process.getModuleByName;
Process.getModuleByName = name => name === 'pane-host-macos.dylib' ? hostLibrary : realProcessModule(name);
const realNativeFunction = NativeFunction;
globalThis.NativeFunction = function (address, ...rest) {
  if (address && address.__n === 999) return () => { log.push('hx_hooks_ready'); return mk(ANSWER); };
  return realNativeFunction(address, ...rest);
};
process.on('exit', () => console.log(JSON.stringify(log)));
'''.replace('EXPORT', 'true' if export else 'false').replace('ANSWER', answer)
        stand_ins = STAND_INS.replace('NAMES', json.dumps(names)) + hold
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'composed.js'
            # (the slot check keeps timers: the replay ends once the script's top level has run)
            path.write_text(stand_ins + script + '\nprocess.exit(0);\n', encoding='utf-8')
            result = subprocess.run([NODE, str(path)], capture_output=True, text=True, timeout=60)
        log = json.loads(result.stdout.strip().splitlines()[-1])
        return result, log

    def test_the_hold_is_released_after_every_hook_and_before_ready(self):
        result, log = self.run_composed()
        self.assertEqual(result.returncode, 0, result.stderr)
        released = log.index('hx_hooks_ready')
        hooks = [i for i, entry in enumerate(log) if entry in ('attach', 'replace')]
        self.assertGreater(len(hooks), 20)
        self.assertGreater(released, max(hooks))
        self.assertEqual(log.count('hx_hooks_ready'), 1)
        self.assertEqual(log[released + 1:], [{'type': 'startupHold', 'stage': 'released', 'ms': 42},
                                              {'type': 'ready'}])

    def test_with_the_slot_check_its_hooks_are_in_first(self):
        result, log = self.run_composed(slot_check=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        released = log.index('hx_hooks_ready')
        self.assertGreater(released, max(i for i, entry in enumerate(log) if entry in ('attach', 'replace')))
        self.assertEqual(log[-1], {'type': 'ready'})

    def test_a_failed_install_still_releases_hx_edit(self):
        result, log = self.run_composed(tone_patch="throw new Error('install failed');")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('install failed', result.stderr)            # (Frida reports it; the launcher closes HX Edit)
        self.assertEqual(log.count('hx_hooks_ready'), 1)
        self.assertIn({'type': 'startupHold', 'stage': 'released', 'ms': 42}, log)
        self.assertNotIn({'type': 'ready'}, log)

    def test_a_timed_out_or_missing_hold_is_recorded(self):
        _, log = self.run_composed(answer='-2')
        self.assertIn({'type': 'startupHold', 'stage': 'timed-out', 'ms': None}, log)
        self.assertEqual(log[-1], {'type': 'ready'})
        _, log = self.run_composed(answer='-1')
        self.assertIn({'type': 'startupHold', 'stage': 'none', 'ms': None}, log)
        # (a pane host without the export: recorded, and the hooks go on)
        result, log = self.run_composed(export=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn({'type': 'startupHold', 'stage': 'unavailable', 'error': 'no hx_hooks_ready'}, log)
        self.assertEqual(log[-1], {'type': 'ready'})


@unittest.skipIf(os.name == 'nt', 'fcntl')
class TheLauncherStartsHxEditHeld(unittest.TestCase):
    def run_editor(self, firmware=None, catalog=None):
        launcher = mac_launcher()
        launched, configs, calls = {}, [], []
        self.preview_options = {}

        class Process:
            pid = 4321

            def __init__(self, args, cwd=None, env=None):
                launched.update(args=args, env=env)

            def poll(self):
                return None

            def wait(self, *_):
                return 0

            def terminate(self):
                pass

        script = MagicMock()
        handlers = {}
        script.on.side_effect = lambda kind, handler: handlers.setdefault(kind, handler)
        script.load.side_effect = lambda: (calls.append('load'),
                                           handlers['message']({'type': 'send', 'payload': {'type': 'ready'}}, None))
        session = MagicMock()
        session.create_script.side_effect = lambda text: (calls.append('create'), script)[1]
        device = MagicMock()
        device.attach.return_value = session
        device.resume.side_effect = lambda pid: calls.append('resume')
        frida = types.ModuleType('frida')
        frida.get_device_manager = lambda: MagicMock(add_remote_device=lambda *a, **k: device)
        frida.ServerNotRunningError = frida.TransportError = type('E', (Exception,), {})
        stubs = {'frida': frida,
                 'nam_convert': types.SimpleNamespace(convert_batch=None, stage_tone_import=None, validate_import=None),
                 'tone_browser_macos': types.SimpleNamespace(MacToneBrowser=None),
                 'tone_preview': types.SimpleNamespace(
                     TonePreview=lambda *a, **k: (self.preview_options.update(k), MagicMock(thread=None))[1]),
                 'nam_catalog': types.SimpleNamespace(ir_parameters=lambda _: {}, sidebar_width=lambda: 0,
                                                      model_loads=lambda _: dict(catalog or {}),
                                                      load_settings=dict, chain_art_files=lambda resources: [])}   # (slice 4-13: the view's irDots)
        with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, stubs), \
                patch.object(launcher.shutil, 'copyfile'), patch.object(launcher.subprocess, 'Popen', Process):
            workspace = Path(folder)
            editor = workspace / 'HX Edit.app' / 'Contents' / 'MacOS' / 'HX Edit'
            launcher.run_editor(editor, workspace, {}, False, firmware=firmware)
            configs.append(json.loads((workspace / 'gadget.config').read_text(encoding='utf-8')))
        return launcher, launched, configs[0], calls

    def test_the_gadget_goes_first_and_the_pane_host_holds(self):
        launcher, launched, config, calls = self.run_editor()
        libraries = launched['env']['DYLD_INSERT_LIBRARIES'].split(':')
        self.assertEqual([Path(path).name for path in libraries], ['gadget.dylib', 'pane-host-macos.dylib'])
        self.assertEqual(launched['env']['HX_UNBOUND_HOLD_MS'], str(launcher.HOLD_MS))
        self.assertEqual(config['interaction']['on_load'], 'resume')
        # (nothing left for the launcher to resume: HX Edit is released by the script itself)
        self.assertEqual(calls, ['create', 'load'])

    def test_tonepreview_gets_the_floors_blocks_that_this_copy_has(self):
        # (slice 4-1: as the .pyw gives running.nam_load and a block only when the copy's catalog has it too)
        from floor_firmware import FloorFirmware, NAM_SYMBOL, PEDAL_SYMBOL
        answer = FloorFirmware(nam_cost=3250, pedal=True, lite16=True, source='floor')
        self.run_editor(answer, {NAM_SYMBOL: 32.5, PEDAL_SYMBOL: 7.5})
        got = self.preview_options
        self.assertEqual((got['nam_load'], got['pedal_block'], got['pedal_load'], got['lite16_block']),
                         (32.5, True, 7.5, False))

    def test_without_an_answer_tonepreview_keeps_its_defaults(self):
        self.run_editor()
        self.assertNotIn('pedal_block', self.preview_options)

    def test_the_hold_outlasts_a_slow_attach_and_load(self):
        # The launcher gives attach 10 s and the hooks 5 s more; HX Edit starts by itself only after both.
        self.assertGreaterEqual(mac_launcher().HOLD_MS, 15000)

    def test_the_hold_record_keeps_structure_only(self):
        launcher, lines = mac_launcher(), []
        self.assertTrue(launcher.view_message({'type': 'startupHold', 'stage': 'released', 'ms': 812}, lines.append))
        self.assertEqual(lines, [{'type': 'startupHold', 'stage': 'released', 'ms': 812}])


class TheViewSaysWhichListItGot(unittest.TestCase):
    """Whether the NAM list is the one the createWidget swap built (numbered) or HX Edit's plain list (no numbers):
    recorded at the first NAM-tab switch, so a Floor log shows a hold that came too late. No fallback is attempted:
    the list is HX Edit's own widget, built once."""

    def test_the_swap_and_the_adoption_are_traced(self):
        text = (SRC / 'nam_view.js').read_text(encoding='utf-8')
        swap = text[text.index("native.attach('createWidget', {"):]
        swap = swap[:swap.index('\n  });')]
        # Kept as a copy: Frida's return value reads 0 after the callback (the Floor check's first run said 'plain'
        # for a list that was the swap's HXLibrarianListBox, mode 1, read from memory).
        self.assertIn("namListBuilt = ptr(result.toString());", swap)
        self.assertNotIn("namListBuilt = result;", swap)
        self.assertIn("send({type: 'toneTrace', reason: 'nam-list', stage: 'built-as-ir-list'});", swap)
        adopt = text[text.index('namList = findWidget(this.library, namListId, 1);'):]
        adopt = adopt[:adopt.index('renderProfiles();')]
        self.assertIn("stage: namList.equals(namListBuilt) ? 'numbered' : 'plain'", adopt)


if __name__ == '__main__':
    unittest.main()
