"""Mac slice 4-15a: the 3D pictures in HX Edit's own signal chain (docs/MAC-PLAN.md, "Slice 4-15, scope", its evidence
steps and Floor run s78). The pictures are copied into the copy (nam_catalog.patch_chain_art, as on Windows) and HX Edit
registers them itself; chain_macos.js puts them on each model block after HX Edit's refresh, the Unbound menu's tick
turns them on and off (settings "chainModelArt")."""

import os
from pathlib import Path
import json
import re
import shutil
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
sys.path.insert(0, str(SRC))
sys.path.insert(0, str(ROOT / 'tests'))

from test_mac_launcher import mac_launcher  # noqa: E402
from test_mac_unbound_menu import Base  # noqa: E402

CHAIN = (SRC / 'chain_macos.js').read_text(encoding='utf-8')
NODE = shutil.which('node')


def pure():
    return CHAIN[:CHAIN.index('function installChainMac(')]


@unittest.skipUnless(NODE, 'node is not installed')
class ThePictureChoice(unittest.TestCase):
    def run_js(self, body):
        script = pure() + '\nconst result = {};\n' + body + '\nconsole.log(JSON.stringify(result));'
        output = subprocess.run([NODE, '-e', script], capture_output=True, text=True, timeout=30)
        self.assertEqual(output.returncode, 0, output.stderr)
        return json.loads(output.stdout)

    def test_a_model_shows_its_render_and_its_dimmed_one_when_bypassed(self):
        result = self.run_js(r'''
const files = new Set(['CHAIN_FX_HX_DIST_Minotaur.png', 'CHAIN_OFF_FX_HX_DIST_Minotaur.png', 'CHAIN_FX_HX_DYN_DeluxeComp.png']);
result.on = chainPictureMac({id: 'HD2_DistMinotaur', picture: 'FX_HX_DIST_Minotaur.png', bypassed: false}, files);
result.off = chainPictureMac({id: 'HD2_DistMinotaur', picture: 'FX_HX_DIST_Minotaur.png', bypassed: true}, files);
result.noOff = chainPictureMac({id: 'x', picture: 'FX_HX_DYN_DeluxeComp.png', bypassed: true}, files);
result.missing = chainPictureMac({id: 'x', picture: 'FX_HX_DELAY_Unknown.png', bypassed: false}, files);
result.odd = chainPictureMac({id: 'x', picture: '../evil.png', bypassed: false}, files);
''')
        self.assertEqual(result['on'], 'CHAIN_FX_HX_DIST_Minotaur.png')
        self.assertEqual(result['off'], 'CHAIN_OFF_FX_HX_DIST_Minotaur.png')
        self.assertIsNone(result['noOff'])            # (only a file this copy has: HX Edit's own otherwise)
        self.assertIsNone(result['missing'])
        self.assertIsNone(result['odd'])

    def test_a_nam_block_shows_its_captures_picture_never_its_stock_record(self):
        result = self.run_js(r'''
const files = new Set(['CHAIN_NAMCAP_tweed_combo.png', 'CHAIN_OFF_NAMCAP_tweed_combo.png', 'CHAIN_AMP_HX_GTR_Line6Clarity.png']);
const nam = {id: 'HD2_AmpNAMLite', picture: 'AMP_HX_GTR_Line6Clarity.png', bypassed: false};
result.capture = chainPictureMac({...nam, capture: {slot: 3, icon: 'tweed_combo'}}, files);
result.bypassed = chainPictureMac({...nam, bypassed: true, capture: {slot: 3, icon: 'tweed_combo'}}, files);
result.none = chainPictureMac({...nam, capture: null}, files);
result.badIcon = chainPictureMac({...nam, capture: {icon: 'Tweed Combo'}}, files);
result.pedal = chainPictureMac({...nam, id: 'HD2_AmpNAMPedal', capture: {icon: 'tweed_combo'}}, files);
''')
        self.assertEqual(result['capture'], 'CHAIN_NAMCAP_tweed_combo.png')
        self.assertEqual(result['bypassed'], 'CHAIN_OFF_NAMCAP_tweed_combo.png')
        self.assertIsNone(result['none'])             # (not the Clarity's render: HX Edit's own)
        self.assertIsNone(result['badIcon'])
        self.assertEqual(result['pedal'], 'CHAIN_NAMCAP_tweed_combo.png')

    def test_the_label_is_dimmed_while_bypassed_and_put_back_after(self):
        result = self.run_js(r'''
const first = chainLabelMac([245, 144, 30, 255], true, true, null);
// (a refresh writes the category's colour again: dimmed from it, not from the dimmed one)
const again = chainLabelMac([245, 144, 30, 255], true, true, first.seen);
const kept = chainLabelMac(first.write, true, true, first.seen);
const back = chainLabelMac(first.write, true, false, first.seen);
const off = chainLabelMac(first.write, false, true, first.seen);
const plain = chainLabelMac([245, 144, 30, 255], true, false, null);
result.all = {first, again, kept, back, off, plain};
''')['all']
        self.assertEqual(result['first']['write'], [135, 79, 17, 255])
        self.assertEqual(result['again']['write'], [135, 79, 17, 255])
        self.assertEqual(result['kept']['write'], [135, 79, 17, 255])
        self.assertEqual(result['back'], {'write': [245, 144, 30, 255], 'seen': None})
        self.assertEqual(result['off'], {'write': [245, 144, 30, 255], 'seen': None})
        self.assertEqual(result['plain'], {'write': None, 'seen': None})

    def test_a_nam_blocks_slot_is_a_read_slot_number(self):
        result = self.run_js(r'''
result.all = [3, 0, 129, 2.5, null, '3', 128].map(chainSlotMac);
''')
        self.assertEqual(result['all'], [3, None, None, None, None, None, 128])


    def test_large_pictures_with_or_without_the_glow(self):
        result = self.run_js(r'''
const files = new Set(['CHAINP_FX_A.png', 'CHAINL_FX_A.png', 'CHAINL_OFF_FX_A.png', 'CHAINL_FX_B.png']);
result.small = chainSizedMac('CHAIN_FX_A.png', false, false, files);
result.plain = chainSizedMac('CHAIN_FX_A.png', true, false, files);
result.glow = chainSizedMac('CHAIN_FX_A.png', true, true, files);
result.off = chainSizedMac('CHAIN_OFF_FX_A.png', true, false, files);
result.noPlain = chainSizedMac('CHAIN_FX_B.png', true, false, files);
result.nam = chainSizedMac('CHAIN_NAMCAP_tweed.png', true, true, files);
result.none = chainSizedMac(null, true, false, files);
result.missing = chainSizedMac('CHAIN_FX_C.png', true, false, files);
result.missingOff = chainSizedMac('CHAIN_OFF_FX_C.png', true, true, files);
''')
        self.assertEqual(result, {'small': 'CHAIN_FX_A.png', 'plain': 'CHAINP_FX_A.png', 'glow': 'CHAINL_FX_A.png',
                                  'off': 'CHAINL_OFF_FX_A.png', 'noPlain': 'CHAINL_FX_B.png',
                                  'nam': 'CHAIN_NAMCAP_tweed.png', 'none': None,
                                  'missing': 'CHAIN_FX_C.png', 'missingOff': 'CHAIN_OFF_FX_C.png'})   # (s81: the small one)

    def test_the_large_box_fits_the_block(self):
        result = self.run_js(r'''
result.all = [{w: 120, h: 60}, {w: 80, h: 60}, {w: 120, h: 28}, {w: 30, h: 60}, {w: 0, h: 0}, null].map(chainLargeSizeMac);
''')
        self.assertEqual(result['all'], [{'w': 68, 'h': 56}, {'w': 44, 'h': 36}, {'w': 34, 'h': 28}, None, None, None])

    def test_no_names_under_large_pictures_draws_the_label_clear(self):
        result = self.run_js(r'''
const first = chainLabelMac([245, 144, 30, 255], true, false, null, true);
const dim = chainLabelMac([245, 144, 30, 255], true, true, null, true);
const back = chainLabelMac(first.write, true, false, first.seen, false);
result.all = {first, dim, back};
''')['all']
        self.assertEqual(result['first']['write'], [245, 144, 30, 0])
        self.assertEqual(result['dim']['write'], [135, 79, 17, 0])
        self.assertEqual(result['back'], {'write': [245, 144, 30, 255], 'seen': None})


    def test_the_hover_buttons_go_beside_a_large_pictures_top_corners(self):
        # (MAC-PLAN "Slice 4-15c": HX Edit puts the bypass button's left at the rect's left - 1, the delete button's
        # right at its right + 1, both bottoms at its top - 1; the rect is widened and lowered so they sit beside it)
        result = self.run_js(r'''
const icon = {left: 100, top: 20, right: 168, bottom: 76}, bypass = {w: 16, h: 14}, remove = {w: 18, h: 15};
result.bypass = chainButtonRectMac(icon, bypass, remove, 'bypass');
result.remove = chainButtonRectMac(icon, bypass, remove, 'delete');
result.none = chainButtonRectMac(icon, bypass, remove, null);
const placed = result.bypass, gone = result.remove;
result.bypassAt = {left: placed.left - 1, top: placed.top - bypass.h - 1};
result.removeAt = {left: gone.right - remove.w + 1, top: gone.top - remove.h - 1};
result.sites = [0x84, 0x144, 0x88, 0].map(chainButtonSiteMac);
''')
        self.assertEqual(result['bypass'], {'left': 83, 'top': 35, 'right': 187, 'bottom': 76})
        self.assertEqual(result['remove'], {'left': 83, 'top': 36, 'right': 187, 'bottom': 76})
        self.assertIsNone(result['none'])
        self.assertEqual(result['bypassAt'], {'left': 82, 'top': 20})        # its right at 98: 2 left of the picture
        self.assertEqual(result['removeAt'], {'left': 170, 'top': 20})       # 2 right of the picture, tops level
        self.assertEqual(result['sites'], ['bypass', 'delete', None, None])

    def test_the_selected_large_outline_goes_round_the_picture_and_its_name(self):
        result = self.run_js(r'''
const picture = {left: 26, top: 0, right: 94, bottom: 56};
result.named = chainOutlineRectMac(picture, 64, true);
result.unnamed = chainOutlineRectMac(picture, 64, false);
''')
        self.assertEqual(result['named'], {'left': 27, 'top': 1, 'right': 93, 'bottom': 63})
        self.assertEqual(result['unnamed'], {'left': 27, 'top': 1, 'right': 93, 'bottom': 55})


class TheScript(unittest.TestCase):
    def test_every_hx_edit_name_is_checked_before_it_is_used(self):
        names = set(re.findall(r"at\('(__Z[A-Za-z0-9_$.]+(?:\+0x[0-9a-f]+)?)'\)", CHAIN))
        checked = set(re.findall(r"'(__Z[A-Za-z0-9_$.]+(?:\+0x[0-9a-f]+)?)'", CHAIN[CHAIN.index('macSymbols.check(['):
                                                                                      CHAIN.index('const update =')]))
        self.assertTrue(names)
        self.assertLessEqual(names, checked)

    def test_it_hooks_after_the_refresh_and_before_the_look_through_the_one_listener(self):
        self.assertIn("macAttach(at('__ZN9HXSFVItem30updateTextColorAndImageOpacityEb'), "
                      "{onEnter(args) { if (!resizing) look(args[0]); }});", CHAIN)
        self.assertIn("onLeave() { if (!resizing && (on || sized.size)) look(this.item); }", CHAIN)
        self.assertNotIn('Interceptor.attach', CHAIN)
        # (4-15c: the one replacement, drawAmpFxBlock, HX Edit's own drawing kept for every other block)
        self.assertEqual(CHAIN.count('Interceptor.replace('), 1)
        self.assertIn("Interceptor.replace(at('__ZNK9HXSFVItem14drawAmpFxBlockEP13XGDrawContext')", CHAIN)
        self.assertIn('drawBlock(item, context)', CHAIN)

    def test_the_outline_and_buttons_follow_the_evidence(self):
        body = CHAIN[CHAIN.index('function installChainMac('):]
        for name in ('__ZNK9HXSFVItem14drawAmpFxBlockEP13XGDrawContext', '__ZNK9HXSFVItem11getIconRectEb',
                     '__ZN16HXSignalFlowView18showButtonsForItemEP9HXSFVItem'):
            self.assertIn(name, body[:body.index('const update =')])          # checked first
            self.assertIn(name, (ROOT / 'tests/fixtures/hx-edit-3.82-macos-arm64.symbols').read_text())
        for field in ('item.add(0xcc)', 'view.add(0x100)', 'view.add(0x108)', 'widget.add(0x98)',
                      'context.readPointer().add(0xe8)', 'this.context.x8'):
            self.assertIn(field, body)
        self.assertIn("macAttach(at('__ZNK9HXSFVItem11getIconRectEb')", body)
        self.assertIn("macAttach(at('__ZN16HXSignalFlowView18showButtonsForItemEP9HXSFVItem')", body)
        self.assertIn('0xff, 0xff, 0xff, 0x80', body)                       # white at 50 %, R G B A

    def test_the_fields_read_are_the_evidenced_ones(self):
        body = CHAIN[CHAIN.index('function installChainMac('):]
        for field in ('item.add(0xc0)', 'item.add(0xb8)', 'item.add(0xa8)', 'item.add(0xc8)', 'block.add(0x24)',
                      'block.add(0x30)', 'block.add(0x18)', 'block.add(8)', 'model.add(0x30)', 'model.add(0x40)',
                      'record.add(0x10)', 'r.add(4)', 'r.add(8)', 'r.add(12)'):
            self.assertIn(field, body)
        self.assertIsNone(re.search(r'\b0x[0-9a-f]{5,7}\b', CHAIN))

    def test_the_choice_is_drawn_again_on_hx_edits_thread_and_traced(self):
        self.assertIn("view.queueSidebarAction?.(() => setChainArt(choice))", CHAIN)
        self.assertIn("recv('chainArt'", CHAIN)
        self.assertIn("recv('chainOption'", CHAIN)
        self.assertIn("view.queueSidebarAction?.(() => setChainOption(name, choice))", CHAIN)
        self.assertIn("!entry.item.readPointer().equals(itemTable)", CHAIN)      # (an item no longer one is dropped)


class TheMenu(Base):
    def test_the_tick_flips_the_setting_and_tells_the_script(self):
        self.layouts.menu('chainArt')
        self.assertIs(self.settings['chainModelArt'], True)              # (off unless turned on: now on)
        self.assertEqual(self.sent('chainArt'), [{'on': True}])
        self.assertEqual(self.sent('unboundMenu')[-1]['ticked']['chainArt'], True)
        self.layouts.menu('chainArt')
        self.assertIs(self.settings['chainModelArt'], False)
        self.assertEqual(self.sent('chainArt'), [{'on': True}, {'on': False}])
        self.assertIn({'type': 'workbench', 'event': 'chain-art', 'on': False}, self.traced)


class TheSizeMenu(Base):
    def test_the_three_ticks_start_as_windows_first_launch_and_flip(self):
        self.layouts.menu('classic')
        self.assertEqual({key: self.sent('unboundMenu')[-1]['ticked'][key] for key in ('chainLarge', 'chainNames', 'chainGlow')},
                         {'chainLarge': True, 'chainNames': True, 'chainGlow': False})
        for name, now in (('chainLarge', False), ('chainNames', False), ('chainGlow', True)):
            self.layouts.menu(name)
            self.assertIs(self.settings[name], now)
            self.assertEqual(self.sent('chainOption')[-1], {'name': name, 'on': now})
            self.assertIs(self.sent('unboundMenu')[-1]['ticked'][name], now)
            self.assertIn({'type': 'workbench', 'event': 'chain-option', 'option': name, 'on': now}, self.traced)


class TheLauncher(unittest.TestCase):
    @unittest.skipIf(os.name == 'nt', 'fcntl')
    def test_the_options_carry_the_choice_and_the_copys_pictures(self):
        launcher = mac_launcher()
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            models = Path(folder) / 'icons_models'
            models.mkdir()
            for name in ('CHAIN_A.png', 'CHAIN_OFF_A.png', 'A.png'):
                (models / name).write_bytes(b'')
            options = launcher.view_options({}, {'chainModelArt': True}, Path(folder))
        self.assertIs(options['chainArt'], True)
        self.assertEqual(options['chainArtFiles'], ['CHAIN_A.png', 'CHAIN_OFF_A.png'])
        self.assertIs(launcher.view_options({}, {})['chainArt'], False)
        self.assertEqual({key: launcher.view_options({}, {'chainLarge': False, 'chainGlow': True})[key]
                          for key in ('chainLarge', 'chainNames', 'chainGlow')},
                         {'chainLarge': False, 'chainNames': True, 'chainGlow': True})

    @unittest.skipIf(os.name == 'nt', 'fcntl')
    def test_the_script_installs_it_optionally_after_the_view(self):
        launcher = mac_launcher()
        scripts = [(SRC / name).read_text(encoding='utf-8') for name in launcher.VIEW_SCRIPTS]
        script = launcher.compose_script(scripts, {}, 0, {}, {'chainArt': True, 'chainArtFiles': ['CHAIN_A.png'],
                                                              'chainLarge': True, 'irDots': True})
        view = script.index('namView = installNamView(')
        install = script.index('installChainMac(namView, {"chainArt": true, "chainArtFiles": ["CHAIN_A.png"], "chainLarge": true}, '
                               '(dsp, name) => targetBinding ? targetBinding.peekSlot(toneView.editor(), dsp, name) : null)')
        self.assertLess(view, install)
        self.assertLess(script.index('toneView = installToneMac('), install)    # (s79: the slot from the binding)
        line = script[script.rindex('\n', 0, install) + 1:script.index('\n', install)]
        self.assertTrue(line.startswith('try {'), line)
        self.assertEqual(launcher.VIEW_SCRIPTS[-1], 'chain_macos.js')

    def test_the_copy_gets_the_pictures_and_the_build_carries_them(self):
        prepare = (SRC / 'prepare_editor_macos.py').read_text(encoding='utf-8')
        self.assertLess(prepare.index('patch_chain_art(resources)'), prepare.rindex("run('/usr/bin/codesign'"))
        build = (SRC / 'build-macos.py').read_text(encoding='utf-8')
        for name in ("'chain_macos.js'", "'helix_model_icons/chain'", "'helix_model_icons/chain_off'",
                     "'helix_model_icons/chain_large'", "'helix_model_icons/chain_large_off'",
                     "'helix_model_icons/chain_large_plain'"):
            self.assertIn(name, build)

    def test_no_shared_file_is_changed_for_it(self):
        self.assertNotIn('installChainMac', (SRC / 'tone_view.js').read_text(encoding='utf-8'))
        self.assertNotIn('chain_macos', (SRC / 'nam_catalog.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
