"""Version slots (Nick, 2026-11-29): a capture's versions live on this PC, and the Floor holds the ones the player keeps
there. Put on block swaps a version into the slot of the one the block played when nothing else uses it, else uses a
new slot and says why; the library card says where each version lives, with Remove from Floor; the Floor slots view
marks the lighter versions no preset uses, with one Clear unused versions. No HX Edit, device or browser."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from nam_library import Library
from test_floor_lite16 import payload_wav
from tests_support_browser import Browser, make_preview
import tone_preview
import workbench

SRC = Path(__file__).resolve().parents[1] / 'src'
NODE = shutil.which('node')


def text(name):
    return (SRC / name).read_text(encoding='utf-8')


def top_function(source, name):
    return re.search(rf'^function {name}\(.*?^}}$', source, re.S | re.M).group(0)


def node(code):
    run = subprocess.run(['node', '-e', code], capture_output=True, text=True, encoding='utf-8', timeout=15)
    if run.returncode:
        raise AssertionError(run.stdout + run.stderr)
    return json.loads(run.stdout)


ME, OTHER = 'a' * 64, 'b' * 64
KNOWN = {'state': 'known', 'presets': [], 'favorites': 0, 'beside': 0}


@unittest.skipUnless(NODE, 'Node.js is not installed')
class SwapDecisionTests(unittest.TestCase):
    """tone_view versionSlotPlan: where Put on block puts a version that is not on the Floor yet."""

    def plan(self, **state):
        state = {'identity': ME, 'version': 'light16', 'from': 11, 'holder': {'id': ME, 'version': None, 'checked': True},
                 'users': KNOWN, **state}
        return node(top_function(text('tone_view.js'), 'versionSlotPlan') +
                    f'\nconsole.log(JSON.stringify(versionSlotPlan({json.dumps(state)})));')

    def test_same_capture_and_unused_goes_in_place(self):
        self.assertEqual(self.plan(), {'kind': 'swap', 'slot': 11})
        # and back: the original over the Light version in the same slot
        self.assertEqual(self.plan(version=None, holder={'id': ME, 'version': 'light16', 'checked': True}), {'kind': 'swap', 'slot': 11})
        self.assertEqual(self.plan(version='light14', holder={'id': ME, 'version': 'pedal', 'checked': True}), {'kind': 'swap', 'slot': 11})

    def test_used_elsewhere_goes_to_a_new_slot_with_the_reason(self):
        users = dict(KNOWN, presets=['012 Clean', '014 Lead'])
        self.assertEqual(self.plan(users=users), {'kind': 'new', 'keep': 11, 'why': 'used', 'users': ['012 Clean', '014 Lead']})
        self.assertEqual(self.plan(users=dict(KNOWN, favorites=1)), {'kind': 'new', 'keep': 11, 'why': 'favorite'})
        self.assertEqual(self.plan(users=dict(KNOWN, beside=1)), {'kind': 'new', 'keep': 11, 'why': 'here'})   # another block

    def test_unknown_usage_goes_to_a_new_slot(self):
        self.assertEqual(self.plan(users={'state': 'unknown', 'reason': 'preset-busy'}), {'kind': 'new', 'keep': 11, 'why': 'unknown', 'users': []})
        self.assertEqual(self.plan(users={'state': 'unknown', 'reason': 'unread-preset', 'preset': '007 Old'}),
                         {'kind': 'new', 'keep': 11, 'why': 'unknown', 'users': ['007 Old']})
        self.assertEqual(self.plan(users=None), {'kind': 'new', 'keep': 11, 'why': 'unknown', 'users': []})
        # still being checked (a slot remembered from an earlier read): never overwritten either
        self.assertEqual(self.plan(holder={'id': ME, 'version': None, 'checked': False}), {'kind': 'new', 'keep': 11, 'why': 'checking'})

    def test_another_capture_or_no_slot_is_a_plain_new_slot(self):
        for state in ({'holder': {'id': OTHER, 'version': None, 'checked': True}}, {'holder': None}, {'from': None},
                      {'from': 128}, {'from': 0}, {'holder': {'id': ME, 'version': 'light16', 'checked': True}}):   # (same version)
            self.assertEqual(self.plan(**state), {'kind': 'new'}, state)


@unittest.skipUnless(NODE, 'Node.js is not installed')
class SlotRefsBesideTests(unittest.TestCase):
    """nam_view slotRefsBeside: the loaded preset's other uses of the slot (another block, a snapshot value)."""
    CATALOG = {'HD2_AmpNAMLite': ['Index'], 'HD2_AmpNAMLite16': ['Index'], 'HD2_ImpulseResponse1024': ['Index'], 'HD2_Comp': []}

    def refs(self, tree, slot, dsp='dsp0', block='block1'):
        return node(top_function(text('nam_view.js'), 'slotRefsBeside') +
                    f'\nconsole.log(JSON.stringify(slotRefsBeside({json.dumps(tree)}, {json.dumps(self.CATALOG)}, {slot}, '
                    f'{json.dumps(dsp)}, {json.dumps(block)})));')

    def test_the_selected_block_alone_is_none(self):
        tree = {'dsp0': {'block1': {'@model': 'HD2_AmpNAMLite16', 'Index': 11}, 'block2': {'@model': 'HD2_Comp'}}, 'dsp1': {}, 'globalNodes': {}}
        self.assertEqual(self.refs(tree, 11), 0)
        self.assertEqual(self.refs(tree, 11, block=None), 1)            # (Remove from Floor: every use counts)

    def test_another_block_or_snapshot_counts(self):
        tree = {'dsp0': {'block1': {'@model': 'HD2_AmpNAMLite16', 'Index': 11}},
                'dsp1': {'block0': {'@model': 'HD2_AmpNAMLite', 'Index': 11}, 'block3': {'@model': 'HD2_ImpulseResponse1024Mono', 'Index': 4}},
                'globalNodes': {'snapshot2': {'controllers': {'dsp1': {'block3': {'Index': {'@value': 11}}}}}}}
        self.assertEqual(self.refs(tree, 11), 2)
        self.assertEqual(self.refs(tree, 4), 1)


class StatusWordsTests(unittest.TestCase):
    """What the status line says after Put on block (tone_preview.version_status)."""

    def test_in_place(self):
        words = tone_preview.version_status('the Light version', 'NAM Lite 16', 11, {'loadedSlot': 11, 'swapped': {'slot': 11, 'from': 'original'}})
        self.assertEqual(words, 'The Light version plays in User IR 11 on a NAM Lite 16 block, in place of the original: '
                                'no other preset used that slot. Preset remains unsaved.')
        words = tone_preview.version_status('the original', 'NAM A2 Lite', 11, {'swapped': {'slot': 11, 'from': 'light16'}})
        self.assertIn('in place of the Light version', words)

    def test_a_new_slot_says_why(self):
        say = lambda kept: tone_preview.version_status('the Light version', 'NAM Lite 16', 34, {'loadedSlot': 34, 'kept': kept})
        self.assertEqual(say({'slot': 11, 'why': 'used', 'users': ['012 Clean']}),
                         'Slot 11 is still used by 012 Clean, so the Light version went into slot 34. It plays on a NAM Lite 16 block. '
                         'Preset remains unsaved.')
        self.assertTrue(say({'slot': 11, 'why': 'used', 'users': ['012 Clean', '014 Lead', '020 X']}).startswith(
            'Slot 11 is still used by 012 Clean and 2 more, so'))
        self.assertTrue(say({'slot': 11, 'why': 'unknown', 'users': []}).startswith('Could not tell which presets use slot 11, so'))
        self.assertTrue(say({'slot': 11, 'why': 'unknown', 'users': ['007 Old']}).startswith('Could not tell whether 007 Old uses slot 11'))
        self.assertTrue(say({'slot': 11, 'why': 'favorite'}).startswith('An HX Edit favorite plays slot 11, so'))
        self.assertTrue(say({'slot': 11, 'why': 'here'}).startswith('Another block of this preset uses slot 11, so'))
        self.assertTrue(say({'slot': 11, 'why': 'checking'}).startswith('Slot 11 is still being checked, so'))

    def test_otherwise_as_before(self):
        self.assertEqual(tone_preview.version_status('the Pedal version', 'NAM Pedal', 21, {'loadedSlot': 21}),
                         'The Pedal version plays in User IR 21 on a NAM Pedal block. Preset remains unsaved.')

    def test_removed(self):
        self.assertEqual(tone_preview.floor_removed_words('the Light version', [34]),
                         'The Light version is off the Floor: slot 34 is empty now. It stays on this PC.')
        self.assertIn('slots 11, 34 are empty now', tone_preview.floor_removed_words('the original', [34, 11]))


class PutOnBlockTests(unittest.TestCase):
    """The session's Put on block passes the native reply's swap or reason on to the status line."""
    identity = 'c' * 64

    def run_preview(self, actions, reply, entry=None):
        b, library = Browser(actions + ['cancel']), Mock()
        library.entries.return_value = {self.identity: entry or {'name': 'Plexi', 'irSlots': [11], 'slotState': 'verified',
                                                                 'versions': {'light16': {}}, 'versionSlots': {}}}
        library.payload_metadata.return_value = {}
        library.default_version.return_value = 'original'
        p = make_preview(b, library=library, lite16_block=True, lite16_load=27.5)
        p.navigation_state.update(bound=True, preview=False)
        p.payload_callback = Mock()
        p.command = Mock(return_value=reply)
        with tempfile.TemporaryDirectory() as folder:
            made = Path(folder, 'x.light16.nam')
            made.write_text('{}', encoding='utf-8')
            converted = Path(folder, 'Plexi L16.wav')
            converted.write_bytes(payload_wav(0.0))
            library.version_path.return_value = made
            library.export_version.return_value = Path(folder, 'Plexi L16.nam')
            library.export.return_value = 'source.nam'
            p.workspace = folder
            with patch('tone_preview.Thread'), patch('tone_preview.convert_batch', return_value=[str(converted)]):
                p.browse(b, 5, 't3k_pub_test')
        return b, library, p

    def texts(self, b):
        return [x.get('text', '') for x in b.sent]

    def test_light_swapped_in_place(self):
        b, library, p = self.run_preview([f'useVersion:{self.identity}:light16'], {'loadedSlot': 11, 'swapped': {'slot': 11, 'from': 'original'}})
        self.assertIn('The Light version plays in User IR 11 on a NAM Lite 16 block, in place of the original: no other preset used '
                      'that slot. Preset remains unsaved.', self.texts(b))
        library.register_version_payload.assert_called_once()   # the slot is known as the Light version once read back

    def test_light_in_a_new_slot_because_slot_11_is_used(self):
        b, _, _ = self.run_preview([f'useVersion:{self.identity}:light16'],
                                   {'loadedSlot': 34, 'kept': {'slot': 11, 'why': 'used', 'users': ['012 Clean']}})
        self.assertTrue(any(t.startswith('Slot 11 is still used by 012 Clean, so the Light version went into slot 34.') for t in self.texts(b)))

    def test_the_original_swapped_back_is_marked_pending(self):
        b, library, _ = self.run_preview([f'useVersion:{self.identity}:original'], {'loadedSlot': 11, 'swapped': {'slot': 11, 'from': 'light16'}})
        library.mark_pending.assert_called_once_with(self.identity, 11)
        self.assertTrue(any('in place of the Light version' in t for t in self.texts(b)))

    def test_remove_from_floor(self):
        entry = {'name': 'Plexi', 'irSlots': [11], 'slotState': 'verified', 'versions': {'light16': {}}, 'versionSlots': {'light16': [34]}}
        b, _, p = self.run_preview([f'floorRemove:{self.identity}:light16'], {'cleared': [34]}, entry)
        p.command.assert_called_once_with(5, 'floorRemove', identity=self.identity, version='light16', slots=[34])
        self.assertIn('The Light version is off the Floor: slot 34 is empty now. It stays on this PC.', self.texts(b))

    def test_remove_from_floor_says_why_not(self):
        entry = {'name': 'Plexi', 'irSlots': [11], 'slotState': 'verified', 'versions': {}, 'versionSlots': {}}
        b, _, p = self.run_preview([f'floorRemove:{self.identity}:original'], {'error': 'Slot 11 is used by 012 Clean. Nothing was cleared.'}, entry)
        p.command.assert_called_once_with(5, 'floorRemove', identity=self.identity, version='original', slots=[11])
        self.assertIn('Slot 11 is used by 012 Clean. Nothing was cleared.', self.texts(b))
        b, _, p = self.run_preview([f'floorRemove:{self.identity}:light16'], {}, entry)     # not on the Floor: nothing sent
        p.command.assert_not_called()
        self.assertIn('The Light version is not on the Floor.', self.texts(b))
        b, _, p = self.run_preview([f'floorRemove:{self.identity}:light20'], {}, entry)
        p.command.assert_not_called()
        self.assertIn('Unknown version.', self.texts(b))

    def test_the_status_carries_the_preset_usage(self):
        b, _, p = self.run_preview([f'floorRemove:{self.identity}:light20'], {})
        self.assertEqual(next(x for x in b.sent if x.get('text') == 'Unknown version.')['usage'], [])
        usage = [{'setlist': 0, 'preset': 11, 'name': 'Clean', 'slots': [11]}]
        b, library = Browser([f'floorRemove:{self.identity}:light20', 'cancel']), Mock()
        library.entries.return_value = {self.identity: {'name': 'Plexi', 'irSlots': [11]}}
        library.payload_metadata.return_value = {}
        p = make_preview(b, library=library, slot_usage=lambda: usage)
        with patch('tone_preview.Thread'):
            p.browse(b, 5, 't3k_pub_test')
        self.assertEqual(next(x for x in b.sent if x.get('text') == 'Unknown version.')['usage'], usage)

    def test_the_workbench_page_asks_for_it(self):
        entries = {self.identity: {}}
        self.assertEqual(workbench.checked_floor({'do': 'floorRemove', 'arg': self.identity, 'key': 'light16'}, entries),
                         f'floorRemove:{self.identity}:light16')
        self.assertEqual(workbench.checked_floor({'do': 'floorRemove', 'arg': self.identity, 'key': 'original'}, entries),
                         f'floorRemove:{self.identity}:original')
        for bad in ({'do': 'floorRemove', 'arg': self.identity, 'key': 'x'}, {'do': 'floorRemove', 'arg': 'd' * 64, 'key': 'pedal'}):
            self.assertIsNone(workbench.checked_floor(bad, entries))


class LibraryRecognitionTests(unittest.TestCase):
    """After a swap in place the slot is read back as the new version, not the old one (by its content)."""

    def test_the_slot_follows_its_content(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            capture = folder / 'Plexi.nam'
            capture.write_text('{"version": "0.5.4"}', encoding='utf-8')
            library = Library(folder / 'library')
            identity = library.add(capture, name='Plexi', gear='amp')
            made = folder / 'made.nam'
            made.write_text('{"version": "0.5.4", "light": 16}', encoding='utf-8')
            library.add_version(identity, 'light16', made, error=0.004)
            original, light = folder / 'Plexi.wav', folder / 'Plexi L16.wav'
            original.write_bytes(payload_wav(0.0))
            light.write_bytes(payload_wav(16 / 32))
            first = library.register_payload(identity, original)
            second = library.register_version_payload(identity, 'light16', light)
            library.set_slot_inventory({'epoch': 1, 'state': 'verified', 'entries': [[11, first]]})
            entry = library.entries()[identity]
            self.assertEqual((entry['irSlots'], entry['versionSlots']), ([11], {'light16': []}))
            library.set_slot_inventory({'epoch': 2, 'state': 'verified', 'entries': [[11, second]]})   # the Light version in place
            entry = library.entries()[identity]
            self.assertEqual((entry['irSlots'], entry['versionSlots']), ([], {'light16': [11]}))
            self.assertEqual(library.payload_metadata()[second]['version'], 'light16')
            library.set_slot_inventory({'epoch': 3, 'state': 'verified', 'entries': [[11, first]]})    # and back
            entry = library.entries()[identity]
            self.assertEqual((entry['irSlots'], entry['versionSlots']), ([11], {'light16': []}))


@unittest.skipUnless(NODE, 'Node.js is not installed')
class VersionPlaceTests(unittest.TestCase):
    """The Versions list's "On the Floor: slot 11 · 3 presets" / "Only on this PC" and when Remove from Floor shows."""
    USAGE = [{'setlist': 2, 'preset': 12, 'name': 'Clean', 'slots': [11, 4]}, {'setlist': 2, 'preset': 14, 'name': 'Lead', 'slots': [11]},
             {'setlist': 3, 'preset': 1, 'name': 'Other', 'slots': [11, 34]}, {'setlist': 2, 'preset': 31, 'name': 'Loaded', 'slots': [11]}]

    def place(self, slots, here=()):
        layout = (SRC / 'workbench_layout.js').as_posix()
        return node(f'const L = require({json.dumps(layout)});'
                    f'console.log(JSON.stringify(L.workbenchVersionPlace({json.dumps(slots)}, {json.dumps(self.USAGE)}, '
                    f'{{setlist: 2, number: 31}}, {json.dumps(list(here))})));')

    def test_the_workbench_lines(self):
        self.assertEqual(self.place([11]), {'slots': [11], 'presets': 3, 'removable': False, 'text': 'On the Floor: slot 11 · 3 presets'})
        self.assertEqual(self.place([11], here=[11])['text'], 'On the Floor: slot 11 · 4 presets')   # the loaded preset's blocks
        self.assertEqual(self.place([34])['text'], 'On the Floor: slot 34 · 1 preset')
        self.assertEqual(self.place([60]), {'slots': [60], 'presets': 0, 'removable': True, 'text': 'On the Floor: slot 60 · no presets'})
        self.assertEqual(self.place([60], here=[60])['removable'], False)
        self.assertEqual(self.place([34, 11])['text'], 'On the Floor: slots 11, 34 · 3 presets')
        for nothing in ([], None, [128]):
            self.assertEqual(self.place(nothing), {'slots': [], 'presets': 0, 'removable': False, 'text': 'Only on this PC'})

    def test_the_library_card_lines(self):
        page = text('library_card.html')
        start = page.index('  let slotUsage = [], floorConnected = false;')
        snippet = page[start:page.index('  function cell(', start)]
        capture = {'irSlots': [11], 'versionSlots': {'light16': [34], 'light14': []}}
        result = node(snippet + f'\nslotUsage = {json.dumps(self.USAGE)};\nconst c = {json.dumps(capture)};\n'
                      'console.log(JSON.stringify(["original", "light16", "light14", "pedal"].map(k => versionPlace(c, k).text)));')
        self.assertEqual(result, ['On the Floor: slot 11 · 4 presets', 'On the Floor: slot 34 · 1 preset', 'Only on this PC', 'Only on this PC'])
        self.assertIn("if (place.slots.length && !place.presets && onBlock !== key && floorConnected) {", page)
        self.assertIn("host?.postMessage('floorRemove:' + id + ':' + key);", page)
        self.assertIn("slotUsage = Array.isArray(data.usage) ? data.usage : [];", page)

    def test_the_workbench_page_uses_them(self):
        page = text('workbench.html')
        self.assertIn("const place = workbenchVersionPlace(v.key === 'original' ? row.irSlots : (row.versionSlots || {})[v.key], usage, loadedPreset, blockSlots);", page)
        self.assertIn("if (connected && place.removable) {", page)
        self.assertIn("ask2('floorRemove', v.key)", page)


@unittest.skipUnless(NODE, 'Node.js is not installed')
class UnusedVersionsTests(unittest.TestCase):
    """The Floor slots view's leftovers and its one Clear unused versions."""

    def test_which_slots_are_leftovers(self):
        layout = (SRC / 'workbench_layout.js').as_posix()
        rows = [{'slot': 3, 'version': 'light16', 'here': False, 'users': []},
                {'slot': 4, 'version': 'light14', 'here': True, 'users': []},
                {'slot': 5, 'version': 'pedal', 'here': False, 'users': [{'setlist': 0, 'preset': 1}]},
                {'slot': 6, 'version': 'original', 'here': False, 'users': []},
                {'slot': 7, 'version': None, 'here': False, 'users': []},
                {'slot': 8, 'version': 'pedal', 'here': False, 'users': []}]
        found = node(f'const L = require({json.dumps(layout)});'
                     f'console.log(JSON.stringify(L.workbenchUnusedVersions({json.dumps(rows)}).map(r => r.slot)));')
        self.assertEqual(found, [3, 8])

    def test_the_view_marks_them_and_clears_them_with_one_question(self):
        page = text('workbench.html')
        self.assertIn("if (workbenchUnusedVersions([row]).length) return ['Unused version', 'spare'];", page)
        self.assertIn("row.version = version ? String(version.version) : row.libRow ? 'original' : null;", page)
        self.assertIn("b.append('Clear unused versions (' + spare.length + ')…');", page)
        self.assertIn("b.onclick = () => askClearUnused(spare);", page)
        start = page.index('function askClearUnused(rows) {')
        asker = page[start:page.index('\nfunction preview128()', start)]
        self.assertIn("el('b', '', 'Slot ' + r.slot)", asker)                       # the question lists the slots
        self.assertIn("ask('clear', {slots: rows.map(r => r.slot)})", asker)          # only its answer clears


class NativeSideTests(unittest.TestCase):
    def test_put_on_block_plans_and_swaps(self):
        tone = text('tone_view.js')
        start = tone.index('  function installPermanent(request) {')
        body = tone[start:tone.index('\n  function run(request)', start)]
        self.assertIn('if (request.model && request.fromSlot === undefined) request.fromSlot = boundSlot();', body)
        self.assertLess(body.index('request.fromSlot = boundSlot();'), body.index('return switchModel('))   # before the switch
        self.assertLess(body.index('verifiedCaptureSlot('), body.index('versionSlotPlan('))              # a kept copy first
        self.assertIn("if (plan.kind === 'swap') swapInPlace(request, plan.slot, holder);", body)
        # (live check 2026-11-30: the slot still being read back, then the preset header unreadable just after the model
        # switch, sent the version to a new slot: what is momentary is waited for, a few seconds)
        self.assertIn("const passing = plan.why === 'checking' || (plan.why === 'unknown' && ['no-header', 'preset-changing', 'preset-busy']", body)
        self.assertIn('if (passing && !expired) return null;', body)
        self.assertIn('}, 10000);', body)
        # (the slot check reads back only while no load runs: let it during the wait, busy again before any write)
        self.assertLess(body.index('namView.setWorkflowBusy(false);'), body.index('poll(request, expired => {'))
        self.assertIn('const settle = () => { if (namView.inventoryBusy()) return false; namView.setWorkflowBusy(true); return true; };', body)
        self.assertLess(body.index('if (!settle())', body.index('const passing')), body.index("if (plan.kind === 'swap')"))
        # (the chosen version shown in a slot only remembered: read back and used, never put on the Floor twice)
        self.assertIn('applyPermanent(request, kept, null); return {};', body)
        self.assertIn('if (!expired && (namView.shownCaptureSlots?.(request.identity, request.version) || []).length) return null;', body)
        self.assertLess(body.index('const kept = namView.verifiedCaptureSlot('), body.index('const plan = versionSlotPlan('))
        # (the read back asked for once: each request restarts the slot check's settling; live check 2026-11-30 00:42)
        self.assertIn('const ask = !request.asked;', body)
        self.assertIn('namView.verifiedCaptureSlot(request.identity, undefined, request.version, ask)', body)
        self.assertIn('namView.slotHolder(from, ask)', body)
        view = text('nam_view.js')
        self.assertIn('if (recalled.length && ask) discoveryControls?.requestVerification(', view)
        self.assertIn('if (!checked && ask && slotLedger.isRecalled(slot)) discoveryControls', view)
        self.assertIn("return {...(transfer ? {loadedSlot:slot} : {usedSlot:slot}), ...(request.slotNote || {})};", tone)
        start = tone.index('  function swapInPlace(request, slot, holder) {')
        swap = tone[start:tone.index('\n  function floorRemove(', start)]
        self.assertLess(swap.index('namView.clearSlot(slot)'), swap.index('namView.importPreview(request.file, slot, false)'))
        self.assertIn('if (!namView.slotEmpty(slot)) {', swap)

    def test_remove_from_floor_checks_again(self):
        tone = text('tone_view.js')
        start = tone.index('  function floorRemove(request) {')
        body = tone[start:tone.index('\n  function installPermanent(', start)]
        self.assertIn('slot >= 1 && slot <= 127', body)                              # never 128
        for check in ("users.state !== 'known'", 'users.beside', 'users.presets.length', 'users.favorites', '!holder.checked',
                      'namView.clearSlotsChecked(slots)'):
            self.assertIn(check, body)
        self.assertIn("if (request.action === 'floorRemove') {", tone)

    def test_usage_is_unknown_when_a_preset_was_not_read(self):
        view = text('nam_view.js')
        start = view.index('    slotUsers(slot, place = null) {')
        body = view[start:view.index('\n    },', start)]
        self.assertIn("if (!header) return {state: 'unknown', reason: 'no-header'};", body)
        self.assertIn('else header = lastPresetHeader;', body)                     # the last good header stands in
        self.assertIn('presets: presetsUsing([slot], true, header)', body)
        self.assertIn("!Array.isArray(entry.slots)) return {state: 'unknown', reason: 'unread-preset'", body)
        self.assertIn("if (!raw?.tree) return {state: 'unknown'", body)


if __name__ == '__main__':
    unittest.main()
