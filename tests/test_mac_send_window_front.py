"""The send window to the front on the Mac (asked 2026-12-12; the owner chose the Mac-only way). Windows puts a newly
started program's window in front by itself; macOS leaves the background Python's Tk window behind HX Edit. The window's
process id comes from floor_tools_macos' wrapper of floor_send.start_window (the shared floor_send_window.pyw is left
as it is); HX Edit, the active app, hands it activation (pane_host_macos.m hx_bring_forward) and quits once it has."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import unittest.mock
import os

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
NODE = shutil.which('node')
CLANG = Path('/usr/bin/clang')

import floor_tools_macos  # noqa: E402
import workbench_macos  # noqa: E402


class TheWrapper(unittest.TestCase):
    def tearDown(self):
        floor_tools_macos.bring_window_forward_with(None)

    def wrapped(self):
        process = types.SimpleNamespace(pid=4242)
        fake = types.SimpleNamespace(start_window=lambda *args, **options: process)
        ran = []
        floor_tools_macos.keep_awake_during_sends(fake, run=lambda command, **options: ran.append(command))
        return fake, ran

    def test_the_started_windows_pid_is_told_after_caffeinate(self):
        told = []
        floor_tools_macos.bring_window_forward_with(told.append)
        fake, ran = self.wrapped()
        self.assertEqual(fake.start_window('send').pid, 4242)
        self.assertEqual(ran, [[floor_tools_macos.CAFFEINATE, '-i', '-w', '4242']])
        self.assertEqual(told, [4242])

    def test_without_a_callback_or_with_a_failing_one_the_window_still_starts(self):
        fake, _ = self.wrapped()
        self.assertEqual(fake.start_window('apply').pid, 4242)
        floor_tools_macos.bring_window_forward_with(lambda pid: 1 / 0)
        self.assertEqual(fake.start_window('check').pid, 4242)

    def test_the_shared_window_is_not_changed_for_it(self):
        window = (SRC / 'floor_send_window.pyw').read_text(encoding='utf-8')
        for word in ('bring_window_forward', 'activateFromApplication', 'NSRunningApplication'):
            self.assertNotIn(word, window)


class FakeTimer:
    made = []

    def __init__(self, interval, function):
        self.interval, self.function, self.started, self.daemon = interval, function, False, False
        FakeTimer.made.append(self)

    def start(self):
        self.started = True


class FakeView:
    page_ready = True

    def set_on(self, on):
        pass

    def show_look(self, settings):
        pass

    def receive(self, payload):
        return False

    def show_floor(self, state):
        pass


class TheQuit(unittest.TestCase):
    def setUp(self):
        FakeTimer.made = []
        self.posted, self.traced = [], []
        self.layouts = workbench_macos.MacLayouts(lambda kind, payload: self.posted.append((kind, payload)),
                                                  FakeView(), FakeView(), trace=self.traced.append,
                                                  load_settings=dict, save_setting=lambda *_: None, timer=FakeTimer)
        layouts = self.layouts

        class Actions:
            def hand_over(self, kind):
                layouts.window_started(777)            # (the wrapper, while hand_over starts the window)
                return True
        self.actions = Actions()

    def quits(self):
        return [p for p in self.posted if p[0] == 'editorQuit']

    def test_hx_edit_is_asked_to_hand_over_activation_then_quits_once_it_has(self):
        self.layouts._hand_over(self.actions, 'send')
        self.assertEqual([p for p in self.posted if p[0] == 'bringForward'], [('bringForward', {'pid': 777})])
        quit = [timer for timer in FakeTimer.made if timer.interval == workbench_macos.QUIT_AFTER][0]
        waiting = threading.Thread(target=quit.function)
        waiting.start()
        waiting.join(0.2)
        self.assertTrue(waiting.is_alive())                   # (no answer yet: HX Edit stays)
        self.assertTrue(self.layouts.receive({'type': 'bringForward', 'pid': 1, 'how': 'activated'}))
        waiting.join(0.2)
        self.assertTrue(waiting.is_alive())                   # (another process's answer)
        self.layouts.receive({'type': 'bringForward', 'pid': 777, 'how': 'activated'})
        waiting.join(2)
        self.assertFalse(waiting.is_alive())
        self.assertEqual(self.quits(), [('editorQuit', {})])
        self.assertIn({'type': 'floorLook', 'event': 'window-forward', 'stage': 'activated'}, self.traced)

    def test_the_wait_is_capped(self):
        self.assertEqual(workbench_macos.FORWARD_WAIT, 5.5)
        self.assertGreater(workbench_macos.FORWARD_WAIT, workbench_macos.QUIT_AFTER + 2.6)   # (Tk's cold start here)

    def test_no_window_asked_for_quits_at_once(self):
        class Plain:
            def hand_over(self, kind):
                return True
        self.layouts._hand_over(Plain(), 'apply')
        quit = [timer for timer in FakeTimer.made if timer.interval == workbench_macos.QUIT_AFTER][0]
        quit.function()
        self.assertEqual(self.quits(), [('editorQuit', {})])

    def test_the_launcher_hands_the_wrapper_the_layouts(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn('floor_tools_macos.bring_window_forward_with(layouts.window_started)', text)


@unittest.skipUnless(NODE, 'Node is required')
class TheScript(unittest.TestCase):
    def test_the_pid_goes_to_the_host_on_the_main_thread_and_its_answer_comes_back(self):
        code = (SRC / 'pane_macos.js').read_text(encoding='utf-8') + r"""
const calls = [], handlers = {}, sent = [];
const library = {getExportByName: name => name};
globalThis.Process = {getModuleByName: () => library};
globalThis.Memory = {allocUtf8String: text => ({text, readUtf8String: () => text})};
globalThis.NativeCallback = function (fn) { return {fn}; };
let onMain = 0;
globalThis.NativeFunction = function (name) {
  if (name === 'hx_nam_dispatch') return callback => { onMain += 1; callback.fn(); onMain -= 1; };
  if (name === 'hx_bring_forward') return (json, events) => {
    calls.push([JSON.parse(json.text), onMain]);
    events.fn({readUtf8String: () => JSON.stringify({pid: JSON.parse(json.text).pid, how: 'activated'})});
  };
  return () => ({toNumber: () => 0});
};
globalThis.recv = (type, fn) => { handlers[type] = fn; return {wait() {}}; };
globalThis.send = message => sent.push(message);
installPaneHostMac();
handlers.bringForward({payload: {pid: 4242}});
handlers.bringForward({payload: {pid: 'x'}});
handlers.bringForward({payload: {pid: -1}});
console.log(JSON.stringify({calls, sent: sent.filter(m => m.type === 'bringForward')}));"""
        result = subprocess.run([NODE, '-e', code], capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        found = json.loads(result.stdout)
        self.assertEqual(found['calls'], [[{'pid': 4242, 'ms': 5000}, 1]])
        self.assertEqual(found['sent'], [{'type': 'bringForward', 'pid': 4242, 'how': 'activated'}])


PROBE = r'''#import <Cocoa/Cocoa.h>
#include <dlfcn.h>
#include <unistd.h>
typedef void (*PaneMessage)(const char *);
static NSMutableArray *answers;
static void Answer(const char *json) { [answers addObject:@(json)]; }
int main(int argc, char **argv) {
    @autoreleasepool {
        answers = [NSMutableArray array];
        [NSApplication sharedApplication];
        NSApp.activationPolicy = NSApplicationActivationPolicyProhibited;
        void (*forward)(const char *, PaneMessage) = (void (*)(const char *, PaneMessage))dlsym(dlopen(argv[1], RTLD_NOW), "hx_bring_forward");
        if (!forward) { printf("{\"error\": \"dlsym\"}\n"); return 1; }
        NSString *own = [NSString stringWithFormat:@"{\"pid\": %d, \"ms\": 300}", getpid()];
        forward(own.UTF8String, Answer);                                      // (never itself)
        forward("not json", Answer);
        forward("{\"ms\": 300}", Answer);
        NSString *plain = [NSString stringWithFormat:@"{\"pid\": %s, \"ms\": 500}", argv[2]];   // (a process, never an app)
        NSDate *started = [NSDate date];
        forward(plain.UTF8String, Answer);
        while (answers.count < 1 && started.timeIntervalSinceNow > -5)
            [NSRunLoop.mainRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.05]];
        [NSRunLoop.mainRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:0.3]];
        NSDictionary *result = @{@"answers": answers, @"ms": @((int)(-started.timeIntervalSinceNow * 1000))};
        printf("%s\n", [[NSString alloc] initWithData:[NSJSONSerialization dataWithJSONObject:result options:0 error:nil]
                                             encoding:NSUTF8StringEncoding].UTF8String);
        return 0;
    }
}
'''


# An app (NSApplication, so macOS lists it as a running application) whose activation is prohibited.
HOLDER = r'''#import <Cocoa/Cocoa.h>
int main(void) {
    @autoreleasepool {
        [NSApplication sharedApplication];
        NSApp.activationPolicy = NSApplicationActivationPolicyProhibited;
        printf("ready\n");
        fflush(stdout);
        [NSRunLoop.mainRunLoop runUntilDate:[NSDate dateWithTimeIntervalSinceNow:20]];
    }
    return 0;
}
'''


@unittest.skipUnless(sys.platform == 'darwin' and CLANG.exists(), 'macOS compiler')
class TheHost(unittest.TestCase):
    def test_a_process_that_never_becomes_an_app_is_said_missing_once_after_its_limit(self):
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            dylib, probe, source = work / 'pane-host-macos.dylib', work / 'forward', work / 'forward.m'
            source.write_text(PROBE, encoding='utf-8')
            common = [str(CLANG), '-arch', 'arm64', '-mmacosx-version-min=11.0', '-fobjc-arc', '-Wall', '-Werror']
            subprocess.run([*common, '-framework', 'Cocoa', '-framework', 'WebKit', '-framework', 'QuartzCore',
                            '-dynamiclib', str(SRC / 'pane_host_macos.m'), str(SRC / 'window_host_macos.m'),
                            '-o', str(dylib)], check=True, capture_output=True)
            subprocess.run([*common, '-framework', 'Cocoa', str(source), '-o', str(probe)], check=True, capture_output=True)
            sleeper = subprocess.Popen(['/bin/sleep', '10'])
            try:
                run = subprocess.run([str(probe), str(dylib), str(sleeper.pid)], capture_output=True, text=True, timeout=30)
            finally:
                sleeper.kill()
                sleeper.wait()
        result = json.loads(run.stdout.strip().splitlines()[-1])
        self.assertEqual([json.loads(answer) for answer in result['answers']], [{'pid': sleeper.pid, 'how': 'missing'}])
        self.assertGreaterEqual(result['ms'], 450)

    def test_a_refusal_is_tried_again_until_the_limit_and_said_once(self):
        # (Floor run s87: asked as the Python process appeared, macOS refused at once and the host never asked again. A
        # process that is an app with activation prohibited, as Python is until Tk makes it a regular app, is refused
        # each time: one answer, after the limit)
        with tempfile.TemporaryDirectory() as work:
            work = Path(work)
            dylib, probe, source = work / 'pane-host-macos.dylib', work / 'forward', work / 'forward.m'
            holder, holder_source = work / 'holder', work / 'holder.m'
            source.write_text(PROBE, encoding='utf-8')
            holder_source.write_text(HOLDER, encoding='utf-8')
            common = [str(CLANG), '-arch', 'arm64', '-mmacosx-version-min=11.0', '-fobjc-arc', '-Wall', '-Werror']
            subprocess.run([*common, '-framework', 'Cocoa', '-framework', 'WebKit', '-framework', 'QuartzCore',
                            '-dynamiclib', str(SRC / 'pane_host_macos.m'), str(SRC / 'window_host_macos.m'),
                            '-o', str(dylib)], check=True, capture_output=True)
            subprocess.run([*common, '-framework', 'Cocoa', str(source), '-o', str(probe)], check=True, capture_output=True)
            subprocess.run([*common, '-framework', 'Cocoa', str(holder_source), '-o', str(holder)], check=True,
                           capture_output=True)
            held = subprocess.Popen([str(holder)], stdout=subprocess.PIPE, text=True)
            try:
                self.assertEqual(held.stdout.readline().strip(), 'ready')
                run = subprocess.run([str(probe), str(dylib), str(held.pid)], capture_output=True, text=True, timeout=30)
            finally:
                held.kill()
                held.wait()
        result = json.loads(run.stdout.strip().splitlines()[-1])
        self.assertEqual([json.loads(answer) for answer in result['answers']], [{'pid': held.pid, 'how': 'refused'}])
        self.assertGreaterEqual(result['ms'], 450)

    def test_it_hands_activation_as_the_active_app_and_uses_no_apple_events(self):
        host = (SRC / 'pane_host_macos.m').read_text(encoding='utf-8')
        body = host[host.index('void hx_bring_forward('):]
        body = body[:body.index('\n}\n')]
        self.assertIn('activateFromApplication:NSRunningApplication.currentApplication', body)
        self.assertIn('@available(macOS 14.0, *)', body)
        for word in ('NSAppleScript', 'AppleEvent', 'System Events', 'osascript'):
            self.assertNotIn(word, body)


class ThePlace(unittest.TestCase):
    """The send window on HX Edit's screen (the owner, after Floor run s84: it opened on the built-in display while HX
    Edit was on the DELL). The shared .pyw sizes its window without a place; the Mac starts it through
    floor_send_window_macos.py, which centres that size on HX Edit's window frame."""

    PYW = str(SRC / 'floor_send_window.pyw')

    def tearDown(self):
        floor_tools_macos.place_window_near(None)
        floor_tools_macos.bring_window_forward_with(None)

    def test_the_window_is_centred_on_hx_edits_frame(self):
        import floor_send_window_macos as boot
        self.assertEqual(boot.centred_place((1728, 30, 1920, 1013), 520, 250), (2428, 411))
        self.assertEqual(boot.centred_place((0, 33, 1728, 1013), 520, 250), (604, 414))
        self.assertIsNone(boot.centred_place(None, 520, 250))

    def test_the_largest_on_screen_window_of_the_pid_is_its_frame(self):
        rows = [{'pid': 7, 'layer': 0, 'x': 1728, 'y': 30, 'w': 1920, 'h': 1013},
                {'pid': 7, 'layer': 0, 'x': 1800, 'y': 60, 'w': 300, 'h': 30},
                {'pid': 7, 'layer': 25, 'x': 0, 'y': 0, 'w': 4000, 'h': 2000},          # (a menu, a panel: not layer 0)
                {'pid': 9, 'layer': 0, 'x': 0, 'y': 33, 'w': 1728, 'h': 1013}]
        self.assertEqual(floor_tools_macos.largest_frame(rows, 7), (1728, 30, 1920, 1013))
        self.assertIsNone(floor_tools_macos.largest_frame(rows, 8))
        self.assertIsNone(floor_tools_macos.largest_frame([], 7))

    BOOT = str(Path(floor_tools_macos.__file__).with_name('floor_send_window_macos.py'))

    def test_the_send_window_always_gets_the_bootstrap_and_a_place_with_a_frame(self):
        # (always: its picker and button fixes, tmuka's test of #63; --place only with HX Edit's frame)
        argv = ['/py', self.PYW, '--store', 's', '--check']
        self.assertEqual(floor_tools_macos.placed_command(argv, (1728, 30, 1920, 1013)),
                         ['/py', self.BOOT, '--place', '1728,30,1920,1013', self.PYW, '--store', 's', '--check'])
        self.assertEqual(floor_tools_macos.placed_command(argv, None), ['/py', self.BOOT, *argv[1:]])
        self.assertEqual(floor_tools_macos.placed_command(['/py', 'other.py'], (0, 0, 9, 9)), ['/py', 'other.py'])

    def wrapped(self, frame):
        seen = []

        def popen(argv, **options):
            seen.append(argv)
            return types.SimpleNamespace(pid=4242)
        fake_subprocess = types.SimpleNamespace(Popen=popen, DETACHED_PROCESS=0)
        fake = types.SimpleNamespace(subprocess=fake_subprocess)
        fake.start_window = lambda *args, **options: fake.subprocess.Popen(['/py', self.PYW, '--check'], close_fds=True)
        floor_tools_macos.keep_awake_during_sends(fake, run=lambda command, **options: None)
        floor_tools_macos.place_window_near(31)
        return fake, fake_subprocess, seen

    def test_the_wrapper_starts_the_window_placed_and_puts_subprocess_back(self):
        fake, original, seen = self.wrapped(None)
        frames = []
        with unittest.mock.patch.object(floor_tools_macos, 'window_frame',
                                        lambda pid: frames.append(pid) or (1728, 30, 1920, 1013)):
            self.assertEqual(fake.start_window('check').pid, 4242)
        self.assertEqual(frames, [31])
        self.assertEqual(seen[0][1:4], [str(Path(floor_tools_macos.__file__).with_name('floor_send_window_macos.py')),
                                         '--place', '1728,30,1920,1013'])
        self.assertIs(fake.subprocess, original)

    def test_no_pid_no_frame_or_a_failing_read_gives_the_bootstrap_without_a_place(self):
        fake, original, seen = self.wrapped(None)
        with unittest.mock.patch.object(floor_tools_macos, 'window_frame', lambda pid: None):
            fake.start_window('check')
        with unittest.mock.patch.object(floor_tools_macos, 'window_frame', lambda pid: 1 / 0):
            fake.start_window('check')
        floor_tools_macos.place_window_near(None)
        fake.start_window('check')
        self.assertEqual(seen, [['/py', self.BOOT, self.PYW, '--check']] * 3)
        self.assertIs(fake.subprocess, original)

    def wrapped_with_options(self, start=None):
        seen = []

        def popen(argv, **options):
            seen.append((argv, options))
            return types.SimpleNamespace(pid=4242)
        fake_subprocess = types.SimpleNamespace(Popen=popen, DETACHED_PROCESS=0)
        fake = types.SimpleNamespace(subprocess=fake_subprocess)
        fake.start_window = start(fake) if start else \
            (lambda *args, **options: fake.subprocess.Popen(['/py', self.PYW, '--check'], close_fds=True))
        floor_tools_macos.keep_awake_during_sends(fake, run=lambda command, **options: None)
        floor_tools_macos.place_window_near(31)
        return fake, fake_subprocess, seen

    def test_the_window_writes_no_bytecode_with_or_without_a_frame(self):
        # (s90: the window's Python wrote __pycache__ into the signed app; the launcher's own runs with -B)
        fake, original, seen = self.wrapped_with_options()
        for frame in ((1728, 30, 1920, 1013), None, lambda pid: 1 / 0):
            reader = frame if callable(frame) else (lambda pid, frame=frame: frame)
            with unittest.mock.patch.object(floor_tools_macos, 'window_frame', reader):
                fake.start_window('check')
        floor_tools_macos.place_window_near(None)
        fake.start_window('check')
        self.assertEqual(len(seen), 4)
        for argv, options in seen:
            self.assertEqual(options['env'].get('PYTHONDONTWRITEBYTECODE'), '1')
            self.assertEqual(options['env'].get('PATH'), os.environ.get('PATH'))     # (the rest kept)
            self.assertTrue(options['close_fds'])
        self.assertEqual([argv for argv, _ in seen[1:]], [['/py', self.BOOT, self.PYW, '--check']] * 3)
        self.assertIs(fake.subprocess, original)

    def test_an_env_given_is_kept_and_other_commands_are_left_alone(self):
        command = {'argv': ['/py', self.PYW], 'options': {'env': {'A': 'b'}}}
        fake, original, seen = self.wrapped_with_options(
            lambda fake: lambda *args, **options: fake.subprocess.Popen(list(command['argv']), **command['options']))
        with unittest.mock.patch.object(floor_tools_macos, 'window_frame', lambda pid: None):
            fake.start_window('send')
            self.assertEqual(seen[-1][1]['env'], {'A': 'b', 'PYTHONDONTWRITEBYTECODE': '1'})
            command.update(argv=['/py', 'other.py'], options={'close_fds': True})
            fake.start_window('send')
        self.assertEqual(seen[-1], (['/py', 'other.py'], {'close_fds': True}))
        self.assertIs(fake.subprocess, original)

    def test_a_fake_floor_send_without_subprocess_still_starts(self):
        process = types.SimpleNamespace(pid=5)
        fake = types.SimpleNamespace(start_window=lambda *args, **options: process)
        floor_tools_macos.keep_awake_during_sends(fake, run=lambda command, **options: None)
        floor_tools_macos.place_window_near(31)
        with unittest.mock.patch.object(floor_tools_macos, 'window_frame', lambda pid: (0, 0, 800, 600)):
            self.assertIs(fake.start_window('send'), process)

    def test_the_frame_reader_returns_none_or_a_frame_on_this_mac(self):
        frame = floor_tools_macos.window_frame(os.getpid())    # (a test process has no window)
        self.assertIsNone(frame)
        self.assertIsNone(floor_tools_macos.window_frame(-1))

    def run_bootstrap(self, argv):
        """The bootstrap under a fake tkinter: what the .pyw's geometry calls became, and the arguments it ran with."""
        import floor_send_window_macos as boot
        calls = []

        class Tk:
            def geometry(self, value=None):
                calls.append(value)
            wm_geometry = geometry
        fake_tk = types.SimpleNamespace(Tk=Tk)
        ran = []

        def run_path(path, run_name):
            ran.append((path, run_name, list(sys.argv)))
            window = fake_tk.Tk()
            window.geometry('520x250')
            window.geometry('600x300+5+6')
            window.geometry()
        boot.main(argv, tkinter=fake_tk, run_path=run_path)
        return calls, ran

    def test_the_bootstrap_places_a_size_given_without_a_place_and_runs_the_pyw(self):
        saved = list(sys.argv)
        try:
            calls, ran = self.run_bootstrap(['--place', '1728,30,1920,1013', self.PYW, '--store', 's', '--check'])
        finally:
            sys.argv = saved
        self.assertEqual(calls, ['520x250+2428+411', '600x300+5+6', None])
        self.assertEqual(ran, [(self.PYW, '__main__', [self.PYW, '--store', 's', '--check'])])

    def test_the_bootstrap_without_a_place_or_with_a_bad_one_changes_nothing(self):
        saved = list(sys.argv)
        try:
            for argv in ([self.PYW, '--check'], ['--place', 'nonsense', self.PYW, '--check']):
                calls, ran = self.run_bootstrap(argv)
                self.assertEqual(calls, ['520x250', '600x300+5+6', None])
                self.assertEqual(ran[0][2], [self.PYW, '--check'])
        finally:
            sys.argv = saved

    def test_the_launcher_gives_hx_edits_pid_and_the_build_ships_the_bootstrap(self):
        text = (SRC / 'start-hx-edit-nam-macos.py').read_text(encoding='utf-8')
        self.assertIn('floor_tools_macos.place_window_near(process.pid)', text)
        build = (SRC / 'build-macos.py').read_text(encoding='utf-8')
        self.assertIn("'floor_send_window_macos.py'", build)

    def test_the_shared_window_has_no_place_of_its_own(self):
        window = (SRC / 'floor_send_window.pyw').read_text(encoding='utf-8')
        self.assertIn("root.geometry('520x250')", window)
        self.assertNotIn('--place', window)

class TheMacFixes(unittest.TestCase):
    """tmuka's test of Suddl3/hx-edit-unbound#63 (2026-12-16): the .live.json picker aborted Python (macOS Tk's open
    panel cannot take '*.live.json'), and the window's buttons were white on white (macOS Tk's buttons ignore bg).
    The bootstrap fixes both for the shared window, which stays as Windows runs it."""

    PYW = SRC / 'floor_send_window.pyw'

    def test_two_dot_patterns_become_their_last_extension_and_repeats_go(self):
        import floor_send_window_macos as boot
        self.assertEqual(boot.one_dot_filetypes([('.live.json file', '*.live.json'), ('JSON', '*.json')]),
                         [('.live.json file', '*.json')])
        self.assertEqual(boot.one_dot_filetypes([('Captures', ('*.nam', '*.a.wav')), ('All', '*')]),
                         [('Captures', ('*.nam', '*.wav')), ('All', '*')])
        self.assertEqual(boot.one_dot_filetypes([('Two', '*.tar.gz *.zip')]), [('Two', '*.gz *.zip')])
        self.assertEqual(boot.one_dot_filetypes([]), [])

    def test_the_windows_own_picker_gets_no_two_dot_pattern_on_the_mac(self):
        import ast
        import re
        import floor_send_window_macos as boot
        text = self.PYW.read_text(encoding='utf-8')
        found = re.findall(r'filetypes=(\[.*?\])\)', text)
        self.assertTrue(found)
        self.assertIn("'*.live.json'", found[0])                      # (Windows keeps its own filter)
        for literal in found:
            for _, patterns in boot.one_dot_filetypes(ast.literal_eval(literal)):
                for pattern in (patterns if isinstance(patterns, tuple) else patterns.split()):
                    self.assertLessEqual(pattern.count('.'), 1, pattern)

    def test_the_dialogs_are_given_one_dot_patterns_and_the_rest_as_it_was(self):
        import floor_send_window_macos as boot
        asked = []
        fake = types.SimpleNamespace(askopenfilename=lambda *a, **o: asked.append((a, o)) or '/x.live.json',
                                     asksaveasfilename=lambda *a, **o: asked.append((a, o)) or '')
        boot.one_dot_dialogs(fake)
        self.assertEqual(fake.askopenfilename(title='T', filetypes=[('.live.json file', '*.live.json')]),
                         '/x.live.json')
        fake.asksaveasfilename(initialfile='a.live.json')
        self.assertEqual(asked, [((), {'title': 'T', 'filetypes': [('.live.json file', '*.json')]}),
                                 ((), {'initialfile': 'a.live.json'})])

    def test_the_bootstrap_applies_both_fixes_with_or_without_a_place(self):
        import floor_send_window_macos as boot
        for argv in ([str(self.PYW)], ['--place', '0,0,800,600', str(self.PYW)]):
            class Label:
                pass

            class Tk:
                def geometry(self, value=None):
                    pass
                wm_geometry = geometry
            fake_tk = types.SimpleNamespace(Tk=Tk, Label=Label, Button=object)
            fake_dialog = types.SimpleNamespace(askopenfilename=lambda **o: o)
            saved = list(sys.argv)
            try:
                boot.main(argv, tkinter=fake_tk, run_path=lambda path, run_name: None, filedialog=fake_dialog)
            finally:
                sys.argv = saved
            self.assertTrue(issubclass(fake_tk.Button, Label))
            self.assertTrue(fake_tk.Button.mac_label_button)
            self.assertEqual(fake_dialog.askopenfilename(filetypes=[('J', '*.live.json')]),
                             {'filetypes': [('J', '*.json')]})

    APP = SRC / 'build' / 'HX Edit NAM.app' / 'Contents' / 'Resources'

    @unittest.skipUnless((APP / 'runtime' / 'bin' / 'python3.13').is_file(), 'the app is not built')
    def test_in_the_apps_tk_a_button_keeps_its_colours_and_its_command(self):
        script = f"""
import sys, types
sys.path.insert(0, {str(SRC)!r})
import tkinter
import floor_send_window_macos as boot
boot.readable_buttons(tkinter)
boot.readable_buttons(tkinter)                                  # (twice: once)
root = tkinter.Tk(); root.withdraw()
clicks = []
button = tkinter.Button(root, text='Send', command=lambda: clicks.append(1), bg='#e8692c', fg='#ffffff',
                        activebackground='#e8692c', relief='flat', padx=14, pady=4, font=('Segoe UI', 10))
button.pack()
out = [isinstance(button, tkinter.Label), button.cget('bg'), button.cget('fg'), callable(button.cget('command'))]
button.invoke()
button._release(types.SimpleNamespace(x=-5, y=-5))             # (let go outside: no click)
button.configure(state='disabled'); button.invoke()
button.config(state='normal', command=lambda: clicks.append(2)); button.invoke()
out.append(clicks)
root.destroy()
print(out)
"""
        run = subprocess.run([str(self.APP / 'runtime' / 'bin' / 'python3.13'), '-I', '-B', '-c', script],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.strip(), "[True, '#e8692c', '#ffffff', True, [1, 2]]")



class TheWindowSaysWhyItStopped(unittest.TestCase):
    """Floor run s91's findings (MAC-PLAN.md "The send window says why it stopped"): an exception in the window's work
    thread left it on its last line for good, and the words named Windows' setup.ps1. The .pyw stays as Windows runs it."""

    BOOT = str(SRC / 'floor_send_window_macos.py')

    class Window:
        """The .pyw's Window as the hook sees it: events, and a work thread that raises."""
        def __init__(self, error):
            import queue
            self.events, self.error = queue.Queue(), error

        def work(self):
            self.deeper()

        def deeper(self):
            raise self.error

    def after(self, error, run=None):
        """What a thread that ends on error leaves in the window's events, and what the former hook was given."""
        import floor_send_window_macos as boot
        former = []
        fake = types.SimpleNamespace(excepthook=former.append)
        boot.say_why_it_stopped(fake)
        window = self.Window(error)
        with unittest.mock.patch.object(threading, 'excepthook', fake.excepthook):
            thread = threading.Thread(target=run or window.work)
            thread.start()
            thread.join(5)
        return [window.events.get_nowait() for _ in range(window.events.qsize())], former

    def test_a_send_error_is_the_end_screens_message_in_the_macs_words(self):
        import floor_send
        events, former = self.after(floor_send.SendError('The Floor tools are not there: run setup.ps1 again.'))
        self.assertEqual(events, [{'event': 'finished', 'last': {
            'event': 'error', 'message': 'The Floor tools are not there: run ./setup.sh again.'}}])
        self.assertEqual(len(former), 1)                              # (the traceback still goes where it went)

    def test_any_other_error_is_named(self):
        for error, words in ((KeyError('nam'), "KeyError: 'nam'"), (ValueError(), 'ValueError'),
                             (FileNotFoundError(2, 'No such file or directory', '/x'),
                              "[Errno 2] No such file or directory: '/x'")):
            events, _ = self.after(error)
            self.assertTrue(events[0]['last']['message'].endswith(words), events)

    def test_another_threads_error_ends_nothing(self):
        events, former = self.after(None, run=lambda: 1 / 0)
        self.assertEqual((events, len(former)), ([], 1))

    def test_a_former_hook_that_fails_keeps_nothing_from_the_window(self):
        import floor_send_window_macos as boot
        fake = types.SimpleNamespace(excepthook=lambda args: 1 / 0)   # (no stderr to write to)
        boot.say_why_it_stopped(fake)
        window = self.Window(OSError('gone'))
        try:
            window.work()
        except OSError as error:
            fake.excepthook(types.SimpleNamespace(exc_type=type(error), exc_value=error, exc_traceback=error.__traceback__,
                                                  thread=None))
        self.assertEqual(window.events.get_nowait()['last']['message'], 'gone')

    def test_the_shared_window_still_works_as_the_hook_expects(self):
        window = (SRC / 'floor_send_window.pyw').read_text(encoding='utf-8')
        self.assertIn('threading.Thread(target=self.work, daemon=True).start()', window)
        self.assertIn('self.events = queue.Queue()', window)
        self.assertIn("self.finish(event['last'])", window)

    def test_every_setup_script_floor_send_names_is_the_macs(self):
        text = (SRC / 'floor_send.py').read_text(encoding='utf-8')
        self.assertIn('run setup.ps1 again', text)
        self.assertNotIn('setup.ps1', floor_tools_macos.mac_words(text))
        self.assertEqual(floor_tools_macos.mac_words('Missing: the USB packages (pyusb: run setup.ps1 again).'),
                         'Missing: the USB packages (pyusb: run ./setup.sh again).')
        self.assertEqual(floor_tools_macos.mac_words(None), '')

    def tk(self):
        try:
            import tkinter
            root = tkinter.Tk()
            root.destroy()
        except Exception as error:
            self.skipTest(f'no Tk window here: {error}')

    @unittest.skipUnless(sys.platform == 'darwin', "the bootstrap's buttons use a cursor only macOS Tk has")
    def test_the_real_window_without_the_floor_tools_ends_on_not_finished(self):
        # the real .pyw through the bootstrap, a reading (--check) with no Floor tools to run: nothing reaches a Floor
        self.tk()
        script = f"""
import json, runpy, sys
sys.path.insert(0, {str(SRC)!r})
import tkinter, floor_send
floor_send._settings = lambda: {{}}
floor_send.tools_root = lambda settings=None: None
def mainloop(root, n=0):
    import gc, time
    root.withdraw()
    window = next(o for o in gc.get_objects() if type(o).__name__ == 'Window' and getattr(o, 'root', None) is root)
    until = time.time() + 5
    while window.running and time.time() < until:
        root.update(); time.sleep(0.02)
    print(json.dumps([window.running, window.title.cget('text'), window.line.cget('text'),
                      [b.cget('text') for b in window.buttons.winfo_children()]]))
    root.destroy()
tkinter.Tk.mainloop = mainloop
sys.argv = [{self.BOOT!r}, {str(SRC / 'floor_send_window.pyw')!r}, '--store', 'none.json', '--record', 'none-sent.json', '--check']
runpy.run_path({self.BOOT!r}, run_name='__main__')           # (as the app starts it)
"""
        with tempfile.TemporaryDirectory() as folder:
            run = subprocess.run([sys.executable, '-B', '-c', script], capture_output=True, text=True, timeout=30, cwd=folder)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout.strip().splitlines()[-1]),
                         [False, 'Not finished', 'The Floor tools are not there: run ./setup.sh again.',
                          ['Resume', 'Open HX Edit Unbound']])
        self.assertIn('SendError', run.stderr)


if __name__ == '__main__':
    unittest.main()
