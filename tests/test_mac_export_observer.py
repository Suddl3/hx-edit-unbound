"""Mac phase 1, slice 5e-2: the slot check's Mac parts. The export observer's api from the Mac code
(native_mac.js createNativeExportObserverApiMac, MAC_EXPORT_EVIDENCE), the export file rule per platform
(native.exportPath), the discovery waker handed through connectNativeExportLibrary, and the slot check in the Mac
launcher's composition (on since slice 6-1, floor_host_macos.py)."""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
MAC = (SRC / 'native_mac.js').read_text(encoding='utf-8')
WIN = (SRC / 'native_win.js').read_text(encoding='utf-8')
OBSERVER = (SRC / 'native_export_observer.js').read_text(encoding='utf-8')
FIXTURE = ROOT / 'tests' / 'fixtures' / 'hx-edit-3.82-macos-arm64.symbols'
HX_EDIT = Path('/Applications/Line6/HX Edit.app/Contents/MacOS/HX Edit')
PINNED = '92d22d28d89936795108ca9a20f73de2364d00f3eaf06953fbd0d7562eccb119'
NODE = shutil.which('node')


def symbols():
    table = {}
    for line in FIXTURE.read_text(encoding='utf-8').splitlines():
        if line and not line.startswith('#'):
            offset, name = line.split(None, 1)
            table[name] = int(offset, 16)
    return table


def evidence():
    start = 'const MAC_EXPORT_EVIDENCE = {'
    block = MAC[MAC.index(start):MAC.index('\n};\n', MAC.index(start))]
    groups = {}
    for name, sure, body in re.findall(r"^  (\w+): \{sure: '(\w+)', at: \[\n(.*?)\n  \]\},", block, re.M | re.S):
        groups[name] = (sure, re.findall(r"\['(__[^'+]+)(?:\+0x([0-9a-f]+))?', '([^']+)', '([0-9a-f]{8})'\]", body))
    return groups


def vtable_evidence():
    start = 'const MAC_EXPORT_VTABLE_EVIDENCE = ['
    block = MAC[MAC.index(start):MAC.index('\n];\n', MAC.index(start))]
    return re.findall(r"\['(__ZTV[^']+\+0x[0-9a-f]+)', '(__Z[^']+)'\]", block)


class Image:
    """The arm64 slice of the installed HX Edit, read by virtual address."""

    def __init__(self):
        data = HX_EDIT.read_bytes()
        if hashlib.sha256(data).hexdigest() != PINNED:
            raise unittest.SkipTest('the installed HX Edit is not the pinned 3.82 build')
        (count,) = struct.unpack('>I', data[4:8])
        slices = [struct.unpack('>5I', data[8 + 20 * i:28 + 20 * i]) for i in range(count)]
        self.image = data[next(offset for cpu, _, offset, _, _ in slices if cpu == 0x0100000c):]
        commands, = struct.unpack('<I', self.image[16:20])
        at, self.segments = 32, []
        for _ in range(commands):
            command, size = struct.unpack('<II', self.image[at:at + 8])
            if command == 0x19:                                      # LC_SEGMENT_64
                self.segments.append(struct.unpack('<QQQQ', self.image[at + 24:at + 56]))
            at += size

    def read(self, address, size):
        for vmaddr, vmsize, fileoff, _ in self.segments:
            if vmaddr <= address < vmaddr + vmsize:
                return self.image[fileoff + address - vmaddr:fileoff + address - vmaddr + size]
        raise AssertionError(hex(address))

    def word(self, address):
        return struct.unpack('<I', self.read(address, 4))[0]


BASE = 0x100000000


@unittest.skipUnless(HX_EDIT.exists(), 'HX Edit 3.82 for Mac is not installed')
class TheEvidenceIsInTheInstalledHxEdit(unittest.TestCase):
    def test_every_group_is_disassembly_and_every_word_matches(self):
        image, table, checked = Image(), symbols(), 0
        groups = evidence()
        self.assertEqual(set(groups), {'submission', 'job', 'worker', 'device', 'tags', 'notification', 'setting'})
        for name, (sure, rows) in groups.items():
            self.assertEqual(sure, 'disassembly', name)
            self.assertTrue(rows, name)
            for symbol, offset, instruction, word in rows:
                self.assertIn(symbol, table, symbol)
                address = BASE + table[symbol] + int(offset or '0', 16)
                self.assertEqual(f'{image.word(address):08x}', word, f'{name}: {symbol}+0x{offset} {instruction}')
                checked += 1
        self.assertEqual(checked, 48)

    def test_the_vtable_entries(self):
        image, table = Image(), symbols()
        entries = vtable_evidence()
        self.assertEqual(len(entries), 2)
        for entry, target in entries:
            name, offset = entry.split('+')
            pointer, = struct.unpack('<Q', image.read(BASE + table[name] + int(offset, 16), 8))
            self.assertEqual(pointer >> 63, 0, entry)                # a rebase, not a bind
            self.assertEqual((pointer & 0xfffffffff) - BASE, table[target], entry)

    def jump_targets(self, image, function, adrp_at, base_at, tags):
        # adrp x, page; add x, x, #lo; adr y, #16 (base); ldrb ...: the table of byte offsets (x4) from base
        start = BASE + symbols()[function]
        adrp, add = image.word(start + adrp_at), image.word(start + adrp_at + 4)
        self.assertEqual(adrp & 0x9f000000, 0x90000000)
        immediate = ((adrp >> 29) & 3) | (((adrp >> 5) & 0x7ffff) << 2)
        page = ((start + adrp_at) & ~0xfff) + (immediate << 12)
        self.assertEqual(add & 0xffc00000, 0x91000000)
        table = page + ((add >> 10) & 0xfff)
        offsets = image.read(table, tags)
        return [start + base_at + 4 * offset - start for offset in offsets]

    def test_the_conversions_tie_each_tag_to_its_read(self):
        image = Image()
        # operator int: tag 4 the signed word (+0x78), tag 5 the word clamped (+0x88), tags 8/9 nothing (0)
        int_ = self.jump_targets(image, '__ZNK9L6VariantcviEv', 0x20, 0x38, 12)
        self.assertEqual((int_[4], int_[5], int_[8], int_[9]), (0x78, 0x88, 0x4c, 0x4c))
        # operator bool: tag 11 the byte at +8 (+0x3c), tag 9 false (+0x78)
        bool_ = self.jump_targets(image, '__ZNK9L6VariantcvbEv', 0x24, 0x3c, 12)
        self.assertEqual((bool_[11], bool_[9]), (0x3c, 0x78))
        # operator unsigned: tag 5 the word as it is (+0x9c), tag 4 clamped at 0 (+0x88)
        unsigned = self.jump_targets(image, '__ZNK9L6VariantcvjEv', 0x20, 0x38, 12)
        self.assertEqual((unsigned[5], unsigned[4]), (0x9c, 0x88))


# An arm64 heap for replays: little-endian bytes, 8-byte pointers, objects laid out as MAC_EXPORT_EVIDENCE reads them.
HEAP = r'''
const buffer = new ArrayBuffer(1 << 20), view = new DataView(buffer), bytes = new Uint8Array(buffer);
let top = 0x100;
class P {
  constructor(n) { this.n = n; }
  add(k) { return new P(this.n + Number(k)); } isNull() { return this.n === 0; } equals(o) { return !!o && o.n === this.n; }
  toString() { return '0x' + this.n.toString(16); }
  readU8() { return view.getUint8(this.n); } readU32() { return view.getUint32(this.n, true); }
  readS32() { return view.getInt32(this.n, true); } readPointer() { return new P(Number(view.getBigUint64(this.n, true))); }
  readUtf8String(length) { return new TextDecoder().decode(bytes.slice(this.n, this.n + length)); }
  writeU8(v) { view.setUint8(this.n, v); return this; } writeU32(v) { view.setUint32(this.n, v >>> 0, true); return this; }
  writeS32(v) { view.setInt32(this.n, v, true); return this; }
  writePointer(p) { view.setBigUint64(this.n, BigInt(p.n), true); return this; }
}
const NULL = new P(0);
const alloc = size => { const p = new P(top); top += (size + 15) & ~15; return p; };
// L6String {vtable, rep +8}; rep {length +4, text +0x10}
function lstring(text) {
  const encoded = new TextEncoder().encode(text), chars = alloc(encoded.length + 1), rep = alloc(0x18), object = alloc(0x10);
  bytes.set(encoded, chars.n); rep.add(4).writeU32(encoded.length); rep.add(0x10).writePointer(chars);
  object.add(8).writePointer(rep); return object;
}
// L6Variant {tag +0, value +8}, 16 bytes
const variant = (tag, write) => { const v = alloc(0x10); v.writeU32(tag); if (write) write(v.add(8)); return v; };
const copyInto = (target, source) => { bytes.copyWithin(target.n, source.n, source.n + 0x10); return target; };
const vInt = n => variant(4, p => p.writeS32(n));
const vUint = n => variant(5, p => p.writeU32(n));
const vBool = b => variant(11, p => p.writeU8(b ? 1 : 0));
const vString = text => variant(10, p => p.writePointer(lstring(text)));
// L6Array {vtable, growth +8, data +0x10, capacity +0x18, begin +0x1c, end +0x20}
function larray(elements, stride, write, begin = 0) {
  const data = alloc(stride * (elements.length + begin)), list = alloc(0x28);
  elements.forEach((element, i) => write(data.add((begin + i) * stride), element));
  list.add(0x10).writePointer(data); list.add(0x1c).writeU32(begin); list.add(0x20).writeU32(begin + elements.length);
  return list;
}
const vArray = items => variant(12, p => p.writePointer(larray(items, 0x10, (at, item) => copyInto(at, item))));
// a dictionary: rep +8 the tree's root; nodes {key variant +8, value variant +0x18, left +0x28, right +0x30}
function vDict(entries) {
  const rep = alloc(0x10), nodes = Object.entries(entries).map(([key, value]) => {
    const node = alloc(0x38); copyInto(node.add(8), vString(key)); copyInto(node.add(0x18), value); return node; });
  nodes.forEach((node, i) => {                    // a balanced-enough tree: children 2i+1, 2i+2
    if (nodes[2 * i + 1]) node.add(0x28).writePointer(nodes[2 * i + 1]);
    if (nodes[2 * i + 2]) node.add(0x30).writePointer(nodes[2 * i + 2]);
  });
  rep.add(8).writePointer(nodes[0] || NULL);
  return variant(13, p => p.writePointer(rep));
}
'''


def mac_decoder(body):
    loaded = MAC.replace('const macSymbols = createMacSymbols();', '')
    script = HEAP + OBSERVER + '\n' + loaded + '\nconst result = {};\n' + body + '\nconsole.log(JSON.stringify(result));'
    run = subprocess.run([NODE], input=script, capture_output=True, text=True, timeout=30)
    if run.returncode:
        raise AssertionError(run.stderr)
    return json.loads(run.stdout.strip().splitlines()[-1])


@unittest.skipUnless(NODE, 'node is not installed')
class TheDecoderReadsArm64Variants(unittest.TestCase):
    def test_the_api_gives_what_the_shared_observer_asks(self):
        win = WIN[WIN.index('function createNativeExportObserverApiWin()'):]
        win = win[win.index('\n  return {'):win.index('\n  };\n')]
        wanted = set(re.findall(r'^    (\w+):', win, re.M)) | {'attach'}
        result = mac_decoder("result.keys = Object.keys({...createNativeExportDecoderMac(), attach: 1, emit: 1, now: 1,"
                             " identity: 1, setTimer: 1, clearTimer: 1});")
        self.assertEqual(wanted - set(result['keys']), set())

    def test_submission_job_result_and_worker(self):
        result = mac_decoder(r'''
const d = createNativeExportDecoderMac();
const indices = larray([126], 4, (p, v) => p.writeU32(v), 2);       // (a begin past 0, as HX Edit's arrays may have)
const paths = larray(['/Volumes/Work/IR 127.wav'], 0x10, (p, text) => copyInto(p, lstring(text)), 1);
result.submission = d.submission([indices, paths]);
const job = vDict({operation: vInt(0x19), indices: vArray([vUint(126)]), filePaths: vArray([vString('/Volumes/Work/IR 127.wav')]),
  silenceDialogs: vBool(false)});
result.job = d.job(job);
const out = vDict({operation: vInt(0x19), indices: vArray([vUint(126)]), filePaths: vArray([vString('/x.wav')]),
  result: vInt(-6), detailedResults: vArray([vDict({result: vInt(0)})])});
result.result = d.result(out);
const worker = alloc(0x100); worker.add(0x88).writeU32(0x210001); worker.add(0x80).writeU8(1);
result.worker = [d.device(worker), d.cancelled(worker)];
worker.add(0x80).writeU8(0); result.running = d.cancelled(worker);
''')
        self.assertEqual(result['submission'], {'indices': [126], 'paths': ['/Volumes/Work/IR 127.wav']})
        self.assertEqual(result['job'], {'indices': [126], 'paths': ['/Volumes/Work/IR 127.wav']})
        self.assertEqual(result['result'], {'result': -6, 'details': [0]})
        self.assertEqual(result['worker'], [0x210001, True])
        self.assertFalse(result['running'])

    def test_notifications_and_the_ui_lock(self):
        result = mac_decoder(r'''
const d = createNativeExportDecoderMac();
result.name = d.notification([lstring('Librarian_HelixIRChanged'), NULL]);
result.slot = d.changedSlot([NULL, vDict({onDevice: vBool(true), index: vUint(41)})]);
result.lock = d.setting([NULL, vDict({setting: vString('UILockout'), value: vBool(true), onDevice: vBool(false),
  isUndo: vBool(false)})]);                       // (no resetAll: HelixEditorLibrarian::setDeviceSetting never adds it)
result.other = d.setting([NULL, vDict({setting: vString('Owner name: Pat'), value: vString('private')})]);
result.empty = d.setting([NULL, vDict({setting: vString('UILockout'), value: vBool(false), onDevice: vBool(false),
  isUndo: vBool(false), resetAll: variant(9)})]).resetAll;
''')
        self.assertEqual(result['name'], 'Librarian_HelixIRChanged')
        self.assertEqual(result['slot'], 42)
        self.assertEqual(result['lock'], {'name': 'UILockout', 'value': True, 'onDevice': False, 'isUndo': False,
                                          'resetAll': False})
        self.assertEqual(result['other'], {'name': '(unclassified)'})   # (no private setting name or value kept)
        self.assertFalse(result['empty'])

    def test_refusals_are_coded_and_never_call_native_code(self):
        result = mac_decoder(r'''
const d = createNativeExportDecoderMac();
const code = fn => { try { fn(); return 'none'; } catch (error) { return error.code + ':' + error.steps.join('/'); } };
result.missing = code(() => d.changedSlot([NULL, vDict({onDevice: vBool(true)})]));
result.tag = code(() => d.changedSlot([NULL, vDict({index: vString('41')})]));
result.range = code(() => d.changedSlot([NULL, vDict({index: vUint(128)})]));
result.notDict = code(() => d.job(vArray([])));
const twice = vDict({a: vInt(1), b: vInt(2)}), rep = twice.add(8).readPointer(), root = rep.add(8).readPointer();
root.add(0x30).writePointer(root);              // a cycle
result.cycle = code(() => d.result(twice));
result.bool = code(() => d.setting([NULL, vDict({setting: vString('UILockout'), value: vInt(1), onDevice: vBool(false),
  isUndo: vBool(false)})]));
const bounds = larray([1, 2], 4, (p, v) => p.writeU32(v)); bounds.add(0x1c).writeU32(5);
result.bounds = code(() => d.submission([bounds, bounds]));
''')
        self.assertEqual(result['missing'], 'missing-dictionary-field:notification.index/field.index')
        self.assertEqual(result['tag'], 'unexpected-variant-tag:notification.index')
        self.assertEqual(result['range'], 'invalid-notification-index:notification.index')
        self.assertEqual(result['notDict'], 'unexpected-variant-tag:job.indices/field.indices')
        self.assertEqual(result['cycle'], 'dictionary-cycle:result.overall/field.result')
        self.assertEqual(result['bool'], 'unexpected-variant-tag:setting.value')
        self.assertEqual(result['bounds'], 'invalid-vector-bounds:submission.indices')

    def test_an_export_observed_end_to_end_through_the_shared_observer(self):
        # The shared observer over the Mac decoder and a recorded attach: an export of User IR 127 is submitted, the
        # worker runs and returns, the UI lock goes on and off, and the export completes with the Mac's device id.
        result = mac_decoder(r'''
const hooks = {}, events = [];
const api = {...createNativeExportDecoderMac(),
  attach: (name, handlers) => { hooks[name] = handlers; return {detach() {}}; },
  emit: event => events.push(event), now: () => 1000, identity: p => p.toString(), setTimer: () => 1, clearTimer() {}};
installNativeExportObserver({request: 'r', slot: 127, path: '/Volumes/Work/IR 127.wav'}, api);
const worker = alloc(0x100); worker.add(0x88).writeU32(0x210001);
const call = (name, self, args, leave) => { const context = {self}; hooks[name].onEnter.call(context, args);
  if (leave) hooks[name].onLeave.call(context, NULL); };
const indices = larray([126], 4, (p, v) => p.writeU32(v)), paths = larray(['/Volumes/Work/IR 127.wav'], 0x10, (p, t) => copyInto(p, lstring(t)));
call('submit', worker, [indices, paths]);
const job = vDict({indices: vArray([vUint(126)]), filePaths: vArray([vString('/Volumes/Work/IR 127.wav')])});
const lock = value => [lstring('Device_SettingChanged'), vDict({setting: vString('UILockout'), value: vBool(value),
  onDevice: vBool(false), isUndo: vBool(false)})];
const out = vDict({result: vInt(0), detailedResults: vArray([vDict({result: vInt(0)})])});
const context = {self: worker};
hooks.worker.onEnter.call(context, [NULL, job, out]);
call('inventory', NULL, lock(true));
hooks.worker.onLeave.call(context, NULL);
call('inventory', NULL, lock(false));
result.stages = events.map(event => event.stage);
result.done = events.find(event => event.stage === 'completed');
''')
        self.assertEqual(result['stages'], ['ready', 'submitted', 'awaiting-unlock', 'completed'])
        self.assertEqual((result['done']['slot'], result['done']['device'], result['done']['result'],
                          result['done']['details']), (127, 0x210001, 0, [0]))

    def test_attach_gives_self_and_the_arguments_after_it(self):
        result = mac_decoder(r'''
const at = name => ({name});
let recorded = null;
globalThis.Interceptor = {attach: (target, handlers) => { recorded = {target, handlers}; return {}; }};
const api = createNativeExportObserverApiMac({at});
let seen = null;
api.attach('worker', {onEnter(args) { seen = [this.self, ...args]; }});
recorded.handlers.onEnter.call({}, ['x0', 'x1', 'x2', 'x3']);
result.target = recorded.target.name; result.seen = seen;
''')
        self.assertEqual(result['target'], '__ZN22L6HelixLibrarianWorker11doExportIRsEiRK9L6VariantRS0_')
        self.assertEqual(result['seen'], ['x0', 'x1', 'x2', 'x3'])

    def test_the_hypotheses_are_listed_for_the_floor(self):
        block = MAC[MAC.index('const MAC_EXPORT_HYPOTHESES = ['):]
        block = block[:block.index('];')]
        self.assertEqual(len(re.findall(r"^  '", block, re.M)), 2)
        plan = (ROOT / 'docs' / 'MAC-PLAN.md').read_text(encoding='utf-8')
        self.assertIn('device id at worker +0x88', plan)


@unittest.skipUnless(NODE, 'node is not installed')
class TheExportFileRule(unittest.TestCase):
    PATHS = ['/Volumes/Work/Library/Caches/IR 5.wav', '/tmp/a.WAV', 'C:\\Work\\me\\IR 5.wav', 'E:\\private\\fresh.wav',
             '/a/../b.wav', 'relative/a.wav', '/a.nam', '/a\u0000b.wav', 42]

    def rule(self, source, start):
        body = source[source.index(start):]
        line = body[body.index('exportPath: '):]
        return line[:line.index('\n')].rstrip(',')

    def run_rule(self, rule):
        script = f'const o = {{{rule}}}; console.log(JSON.stringify({json.dumps(self.PATHS)}.map(o.exportPath)));'
        run = subprocess.run([NODE, '-e', script], capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_mac_takes_absolute_posix_wav_paths_only(self):
        self.assertEqual(self.run_rule(self.rule(MAC, 'function createNamViewNativeMac(')),
                         [True, True, False, False, False, False, False, False, False])

    def test_windows_keeps_its_rule(self):
        rule = self.rule(WIN, 'function createNamViewNativeWin(')
        self.assertIn(r"/^[A-Za-z]:\\[^\0]+\.wav$/i.test(path)", rule)
        self.assertEqual(self.run_rule(rule), [False, False, True, True, False, False, False, False, False])
        # (the Windows replay's hand-made adapter carries the same rule)
        replay = (ROOT / 'tests' / 'test_floor_inventory_js.py').read_text(encoding='utf-8')
        self.assertIn(r"exportPath:path=>typeof path==='string' && /^[A-Za-z]:\\[^\0]+\.wav$/i.test(path),", replay)

    def test_the_view_asks_the_platform(self):
        view = (SRC / 'nam_view.js').read_text(encoding='utf-8')
        body = view[view.index('function exportDiscoverySlot('):view.index('const call = native.exportArguments(')]
        self.assertIn('!native.exportPath(request.path)', body)
        self.assertNotIn('A-Za-z', body)


def mac_launcher():
    spec = importlib.util.spec_from_file_location('mac_launcher_5e2', SRC / 'start-hx-edit-nam-macos.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipIf(os.name == 'nt', 'fcntl')
class TheSlotCheckInTheMacComposition(unittest.TestCase):
    def compose(self, launcher):
        scripts = [(SRC / name).read_text(encoding='utf-8') for name in launcher.VIEW_SCRIPTS]
        texts = [(SRC / name).read_text(encoding='utf-8') for name in launcher.SLOT_CHECK_SCRIPTS]
        config = {'request': 'r', 'repeat': True, 'automatic': True, 'requireHostMonitor': True}
        # (the options floor_host_macos.MacFloorHost gives the view since slice 6-1: the slot check on, memory read)
        options = {'nativeDiscovery': True, 'payloadMetadata': {}, 'rememberedSlots': [[9, 'Clean', 'a' * 64]],
                   'presetUsage': [[2, 1, '01B', [3]]], 'favoriteSlots': {'Clean': 9}}
        return launcher.compose_script(scripts, {}, 0, {}, options, (texts, config))

    def test_it_connects_with_the_mac_api_and_waker_and_only_when_given(self):
        launcher = mac_launcher()
        script = self.compose(launcher)
        self.assertIn('connectNativeExportLibrary({"request": "r", "repeat": true, "automatic": true, '
                      '"requireHostMonitor": true}, namView, createNativeExportObserverApiMac(), '
                      '{waker: createSlotDiscoveryWakerMac()});', script)
        self.assertLess(script.index('function connectNativeExportLibrary('), script.index('namView = installNamView('))
        self.assertLess(script.index('namView = installNamView('), script.index('connectNativeExportLibrary({'))
        self.assertNotIn('connectNativeExportLibrary({', launcher.compose_script(
            [(SRC / name).read_text(encoding='utf-8') for name in launcher.VIEW_SCRIPTS], {}, 0, {}, {}))
        library = (SRC / 'library_slot_state.js').read_text(encoding='utf-8')
        self.assertIn('automatic=installAutomaticSlotDiscovery(namView,observer,discovery);', library)

    @unittest.skipUnless(NODE, 'node is not installed')
    def test_it_installs_under_stand_ins(self):
        from test_mac_view_launcher import STAND_INS
        names = [line.split(None, 1)[1] for line in FIXTURE.read_text(encoding='utf-8').splitlines()
                 if line and not line.startswith('#')]
        script = STAND_INS.replace('NAMES', json.dumps(names)) + self.compose(mac_launcher())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'composed.js'
            # (the discovery keeps timers: print, then end the run)
            path.write_text(script + '\nconsole.log(JSON.stringify(log));\nprocess.exit(0);\n', encoding='utf-8')
            run = subprocess.run([NODE, str(path)], capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        log = json.loads(run.stdout.strip().splitlines()[-1])
        self.assertEqual(log[-1], {'type': 'ready'})
        stages = [entry.get('stage') for entry in log if isinstance(entry, dict) and entry.get('type') == 'irExportObservation']
        self.assertEqual(stages, ['ready'])                       # (the observer installed its three hooks)

    def test_the_build_ships_the_slot_check(self):
        spec = importlib.util.spec_from_file_location('build_macos_5e2', SRC / 'build-macos.py')
        build = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(build)
        for name in mac_launcher().SLOT_CHECK_SCRIPTS:
            self.assertIn(name, build.DATA_FILES)


if __name__ == '__main__':
    unittest.main()
