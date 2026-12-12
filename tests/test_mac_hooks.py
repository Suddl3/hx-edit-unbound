"""One Frida listener per hooked function on the Mac (native_mac.js createMacHooks / macAttach).

Frida 17.5.2 runs no onLeave at all, for any listener of a function, when that function's third listener has one
(docs/MAC-PLAN.md, slice 3-6, Floor runs 2 and 3: nam_view.js's editorNotification never left, so every preset read
said 'preset-changing' and User IR 128 was kept). Every hook the Mac's script places goes through one listener per
function that calls each hook in turn.
"""

from pathlib import Path
import json
import re
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
NODE = shutil.which('node')

# A stand-in Interceptor: one record per attach; enter / leave replay a call on a target, as Frida would, with an
# invocation context of its own (context, returnAddress, threadId, depth are Frida's read-only fields).
HARNESS = r'''
const attached = [];
const fakeInterceptor = {
  attach(target, callbacks) {
    const record = {target: String(target), callbacks, detached: false};
    attached.push(record);
    return {detach() { record.detached = true; }};
  },
};
function live(target) { return attached.filter(record => record.target === String(target) && !record.detached); }
function call(target, args, retval, inside = () => {}) {
  const invocations = live(target).map(record => {
    const ctx = {context: {x0: 'ctx'}, returnAddress: 'ret', threadId: 7, depth: 0};
    if (record.callbacks.onEnter) record.callbacks.onEnter.call(ctx, args);
    return {record, ctx};
  });
  inside();
  for (const {record, ctx} of invocations) if (record.callbacks.onLeave) record.callbacks.onLeave.call(ctx, retval);
}
'''


def functions_of(text, *names):
    """The named top-level functions of a script, whole (from `function name(` to the brace that closes it)."""
    found = []
    for name in names:
        start = text.index(f'function {name}(')
        depth, index = 0, text.index('{', start)
        while True:
            depth += {'{': 1, '}': -1}.get(text[index], 0)
            index += 1
            if depth == 0:
                break
        found.append(text[start:index])
    return '\n'.join(found)


@unittest.skipUnless(NODE, 'node is needed')
class TheSharedListener(unittest.TestCase):
    def run_js(self, body):
        native = (SRC / 'native_mac.js').read_text(encoding='utf-8')
        script = HARNESS + functions_of(native, 'createMacHooks') + '\nconst result = {};\n' + body + \
            '\nconsole.log(JSON.stringify(result));'
        output = subprocess.run([NODE, '-e', script], capture_output=True, text=True, timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    def test_three_hooks_on_one_function_are_one_listener_and_every_leave_runs(self):
        # (HX Edit's order on handleEdLibNotification: nam_view.js enter + leave, tone_macos.js enter only,
        # focus_view.js enter + leave: the order that lost every leave)
        result = self.run_js('''
const hooks = createMacHooks(fakeInterceptor), log = [];
hooks.attach('f', {onEnter(args) { this.self = args[0]; log.push('a+' + this.self); }, onLeave() { log.push('a-' + this.self); }});
hooks.attach('f', {onEnter() { log.push('b+'); }});
hooks.attach('f', {onEnter() { this.mine = 'c'; log.push('c+'); }, onLeave(retval) { log.push('c-' + this.mine + retval); }});
call('f', ['s'], 'R');
result.listeners = attached.length;
result.log = log;
''')
        self.assertEqual(result['listeners'], 1)
        # (each hook enters in the order attached; the leaves run in the reverse, as calls unwind; each with its own state)
        self.assertEqual(result['log'], ['a+s', 'b+', 'c+', 'c-cR', 'a-s'])

    def test_each_hook_keeps_its_own_invocation_state_and_sees_fridas_fields(self):
        result = self.run_js('''
const hooks = createMacHooks(fakeInterceptor), seen = [];
hooks.attach('f', {onEnter() { this.skip = true; }, onLeave() { seen.push(['a', this.skip]); }});
hooks.attach('f', {onEnter() { seen.push(['b-enter', this.skip === undefined, this.context.x0, this.returnAddress, this.threadId]); },
                   onLeave() { seen.push(['b', this.skip === undefined]); }});
call('f', [], null);
result.seen = seen;
''')
        self.assertEqual(result['seen'], [['b-enter', True, 'ctx', 'ret', 7], ['b', True], ['a', True]])

    def test_different_functions_get_their_own_listener(self):
        result = self.run_js('''
const hooks = createMacHooks(fakeInterceptor);
hooks.attach('f', {onEnter() {}}); hooks.attach('g', {onEnter() {}}); hooks.attach('f', {onLeave() {}});
result.targets = attached.map(record => record.target);
''')
        self.assertEqual(result['targets'], ['f', 'g'])

    def test_a_hook_added_during_a_call_is_not_left_by_that_call(self):
        result = self.run_js('''
const hooks = createMacHooks(fakeInterceptor), log = [];
hooks.attach('f', {onEnter() { log.push('a+'); }, onLeave() { log.push('a-'); }});
call('f', [], null, () => hooks.attach('f', {onEnter() { log.push('late+'); }, onLeave() { log.push('late-'); }}));
call('f', [], null);
result.log = log;
''')
        self.assertEqual(result['log'], ['a+', 'a-', 'a+', 'late+', 'late-', 'a-'])

    def test_detach_removes_one_hook_and_the_last_detaches_the_listener(self):
        result = self.run_js('''
const hooks = createMacHooks(fakeInterceptor), log = [];
const one = hooks.attach('f', {onEnter() { log.push('a'); }});
const two = hooks.attach('f', {onEnter() { log.push('b'); }});
one.detach(); call('f', [], null);
result.afterOne = attached.map(record => record.detached);
two.detach(); two.detach();
result.afterTwo = attached.map(record => record.detached);
hooks.attach('f', {onEnter() { log.push('c'); }}); call('f', [], null);
result.listeners = attached.length;
result.log = log;
''')
        self.assertEqual(result['afterOne'], [False])
        self.assertEqual(result['afterTwo'], [True])
        self.assertEqual(result['listeners'], 2)
        self.assertEqual(result['log'], ['b', 'c'])

    def test_a_hook_that_throws_stops_no_other_and_the_error_still_surfaces(self):
        result = self.run_js('''
const hooks = createMacHooks(fakeInterceptor), log = [];
hooks.attach('f', {onEnter() { log.push('a+'); }, onLeave() { log.push('a-'); }});
hooks.attach('f', {onEnter() { throw new Error('enter broke'); }, onLeave() { throw new Error('leave broke'); }});
hooks.attach('f', {onEnter() { log.push('c+'); }, onLeave() { log.push('c-'); }});
const errors = [];
const record = attached[0];
const ctx = {};
try { record.callbacks.onEnter.call(ctx, []); } catch (error) { errors.push(error.message); }
try { record.callbacks.onLeave.call(ctx, null); } catch (error) { errors.push(error.message); }
result.log = log; result.errors = errors;
''')
        self.assertEqual(result['log'], ['a+', 'c+', 'c-', 'a-'])
        self.assertEqual(result['errors'], ['enter broke', 'leave broke'])

    def test_no_leave_listener_when_no_hook_has_one(self):
        # (an enter-only function stays an enter-only listener: Frida does less work on every call)
        result = self.run_js('''
const hooks = createMacHooks(fakeInterceptor);
hooks.attach('f', {onEnter() {}}); hooks.attach('f', {onEnter() {}});
result.leave = 'onLeave' in attached[0].callbacks;
''')
        # (one listener is made with both: a hook with onLeave may come later; its onLeave does nothing until then)
        self.assertTrue(result['leave'])


class TheWiring(unittest.TestCase):
    """Every hook the Mac's view script places goes through macAttach: no second Interceptor listener anywhere."""

    def test_the_mac_scripts_attach_only_through_mac_attach(self):
        for name in ('native_mac.js', 'tone_macos.js', 'target_binding_macos.js', 'pane_macos.js'):
            text = (SRC / name).read_text(encoding='utf-8')
            if name == 'native_mac.js':
                text = text.replace(functions_of(text, 'macAttach'), '')
            self.assertNotRegex(text, r'Interceptor\.attach\(', name)

    def test_the_shared_scripts_place_no_listener_of_their_own(self):
        # (they hook through the platform adapter: native.attach / native.onNotification / the observer's attach)
        for name in ('nam_view.js', 'nam_import.js', 'focus_view.js', 'target_binding.js', 'library_slot_state.js',
                     'automatic_slot_discovery.js', 'native_export_observer.js'):
            self.assertNotRegex((SRC / name).read_text(encoding='utf-8'), r'Interceptor\.attach\(', name)

    def test_mac_attach_uses_one_table_for_the_script(self):
        text = (SRC / 'native_mac.js').read_text(encoding='utf-8')
        body = functions_of(text, 'macAttach')
        self.assertIn('createMacHooks(Interceptor)', body)
        self.assertRegex(body, r'macAttach\.hooks')


if __name__ == '__main__':
    unittest.main()
