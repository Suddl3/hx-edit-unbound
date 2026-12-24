"""presetIrSlots from nam_view.js on synthetic preset trees; needs Node.js, no device."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import unittest

SOURCE = (Path(__file__).resolve().parents[1] / 'src' / 'nam_view.js').read_text(encoding='utf-8')
FUNCTION = re.search(r'^function presetIrSlots.*?^}$', SOURCE, re.S | re.M).group(0)
CATALOG = {'HD2_ImpulseResponse1024': ['Index'], 'HD2_AmpNAMLite': ['Index'], 'HD2_Comp': []}


def run(tree):
    script = (f'{FUNCTION}\nconst r = presetIrSlots({json.dumps(tree)}, {json.dumps(CATALOG)});'
              'console.log(JSON.stringify(r.slots ? {slots: [...r.slots].sort((a, b) => a - b)} : r));')
    return json.loads(subprocess.run(['node', '-e', script], capture_output=True, text=True, check=True).stdout)


def preset(**blocks):
    return {'global': {'@topology0': 'A'}, 'dsp0': blocks, 'dsp1': {},
            'globalNodes': {'snapshot0': {'@name': 'A', 'blocks': {'dsp0': {'b0': True}}}, 'global': {}}}


@unittest.skipUnless(shutil.which('node'), 'Node.js is not installed')
class ClearProtectionTests(unittest.TestCase):
    def test_collects_slots_from_ir_and_nam_blocks(self):
        tree = preset(b0={'@model': 'HD2_ImpulseResponse1024Mono', 'Index': 5},
                      b1={'@model': 'HD2_AmpNAMLite', 'Index': 12}, b2={'@model': 'HD2_Comp', 'Level': 0.5})
        self.assertEqual(run(tree), {'slots': [5, 12]})

    def test_unknown_models_and_snapshot_values_fail_closed(self):
        self.assertEqual(run(preset(b0={'@model': 'HD2_Mystery'}))['reason'], 'unknown-model')
        self.assertEqual(run(preset(b0={'@model': 'HelixPlugin_AppDSPFlow1Input'}))['reason'], 'unknown-block')
        tree = preset(b0={'@model': 'HD2_Comp'})
        tree['globalNodes']['snapshot0']['controllers'] = {'dsp0': {'b9': {'Level': 0.4}}}   # no such block
        self.assertEqual(run(tree)['reason'], 'unsupported-snapshot-values')
        tree['globalNodes']['snapshot0']['controllers'] = {'dsp0': {'b0': {'Level': 0.4}}, 'dsp9': {}}
        self.assertEqual(run(tree)['reason'], 'unsupported-snapshot-values')
        tree['globalNodes']['snapshot0']['controllers'] = {'dsp0': {'b0': {'Level': 0.4}}}
        tree['globalNodes']['snapshot0']['mystery'] = 1
        self.assertEqual(run(tree)['reason'], 'unsupported-snapshot-values (mystery)')
        self.assertEqual(run(preset())['reason'], 'empty-signal-flow')

    def test_snapshot_controlled_knobs_pass_and_snapshot_slots_count(self):
        tree = preset(b0={'@model': 'HD2_AmpNAMLite', 'Index': 85, 'Bass': 0.5})
        tree['globalNodes']['snapshot0']['controllers'] = {'dsp0': {'b0': {
            'Bass': {'@fs_enabled': False, '@value': 0.7}, 'Index': {'@fs_enabled': False, '@value': 126}}}}
        self.assertEqual(run(tree), {'slots': [85, 126]})
        tree['globalNodes']['snapshot0']['controllers']['dsp0']['b0']['Index']['@value'] = 0.5
        self.assertEqual(run(tree)['reason'], 'invalid-slot-value')

    # Slice 7a-2: the global nodes a Floor preset has (01A "AC30 WT IR", Floor check 2026-12-07): irUuidTable, controller
    # and footswitch, shaped as in .hlx files (166 on the owner's Mac surveyed).
    def floor_preset(self, **blocks):
        tree = preset(**(blocks or {'b0': {'@model': 'HD2_ImpulseResponse1024Mono', 'Index': 30},
                                    'b1': {'@model': 'HD2_Comp', 'Level': 0.5}}))
        tree['globalNodes'].update({
            'irUuidTable': {f'{slot:03d}': ('5eec7ca5c49e48b29e45c68ca48f2450' if slot < 12 else '') for slot in range(128)},
            'controller': {'dsp0': {'b1': {'Level': {'@controller': 9, '@min': 0, '@max': 1, '@cc': 0,
                                                     '@snapshot_disable': False}}}},
            'footswitch': {'dsp0': {'b1': {'@fs_index': 5, '@fs_label': 'Comp', '@fs_enabled': True,
                                           '@fs_ledcolor': 16711683, '@fs_momentary': False}}}})
        return tree

    def test_a_floor_presets_global_nodes_are_read(self):
        # (the table lists the IR library, every slot: it adds no slot the preset plays)
        self.assertEqual(run(self.floor_preset()), {'slots': [30]})
        tree = self.floor_preset()
        tree['globalNodes']['irUuidTable'] = {}
        tree['globalNodes']['controller'] = {}
        tree['globalNodes']['footswitch'] = {'dsp0': {}, 'dsp1': {}}
        self.assertEqual(run(tree), {'slots': [30]})

    def test_a_controller_on_an_ir_parameter_counts_its_range(self):
        tree = self.floor_preset()
        tree['globalNodes']['controller']['dsp0']['b0'] = {'Index': {'@controller': 2, '@min': 40, '@max': 43}}
        self.assertEqual(run(tree), {'slots': [30, 40, 41, 42, 43]})
        tree['globalNodes']['controller']['dsp0']['b0']['Index'].update({'@min': 43, '@max': 41})   # a reversed sweep
        self.assertEqual(run(tree), {'slots': [30, 41, 42, 43]})
        for bad in ({'@min': 0}, {'@max': 129}, {'@min': 40.5}, {'@max': None}):
            tree = self.floor_preset()
            tree['globalNodes']['controller']['dsp0']['b0'] = {'Index': {'@controller': 2, '@min': 40, '@max': 43, **bad}}
            self.assertEqual(run(tree)['reason'], 'invalid-slot-value', bad)

    def test_other_global_node_shapes_fail_closed(self):
        def refused(change):
            tree = self.floor_preset()
            change(tree['globalNodes'])
            return run(tree)['reason']
        self.assertEqual(refused(lambda g: g['irUuidTable'].update({'128': ''})), 'unsupported-global-node (irUuidTable)')
        self.assertEqual(refused(lambda g: g['irUuidTable'].update({'abc': ''})), 'unsupported-global-node (irUuidTable)')
        self.assertEqual(refused(lambda g: g['irUuidTable'].update({'005': 5})), 'unsupported-global-node (irUuidTable)')
        self.assertEqual(refused(lambda g: g['controller'].update({'dsp9': {}})), 'unsupported-global-node (controller)')
        self.assertEqual(refused(lambda g: g['controller']['dsp0'].update({'b9': {'Level': {'@min': 0}}})),
                         'unsupported-global-node (controller)')              # no such block
        self.assertEqual(refused(lambda g: g['controller']['dsp0']['b1'].update({'Level': 0.5})),
                         'unsupported-global-node (controller)')
        self.assertEqual(refused(lambda g: g['controller']['dsp0']['b1']['Level'].update({'@curve': [1]})),
                         'unsupported-global-node (controller)')
        self.assertEqual(refused(lambda g: g['footswitch'].update({'dsp9': {}})), 'unsupported-global-node (footswitch)')
        self.assertEqual(refused(lambda g: g['footswitch']['dsp0']['b1'].update({'@fs_x': {'unread': 7}})),
                         'unsupported-global-node (footswitch)')
        self.assertEqual(refused(lambda g: g['footswitch']['dsp0'].update({'b9': {'@fs_index': 1}})),
                         'unsupported-global-node (footswitch)')             # no such block
        self.assertEqual(refused(lambda g: g.update({'mystery': {'a': 1}})), 'unsupported-global-node (mystery)')
        self.assertEqual(refused(lambda g: g.update({'variax': {'a': {'b': 1}}})), 'unsupported-global-node (variax)')
        self.assertEqual(refused(lambda g: g.update({'dt0': 3})), 'unsupported-global-node (dt0)')


if __name__ == '__main__':
    unittest.main()
