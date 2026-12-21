"""The Workbench's Larger gear pictures (a menu switch, on by default: the same switch as Classic's Large pictures): each block's gear picture fills its block, cut to
the gear's own outline. The gear picture files are square with the gear in the middle (a rack unit fills its width and a
fifth of its height), so fitting the whole file leaves the gear small; the blocks keep their size either way."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from PIL import Image

import focus_view
import workbench

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'


def picture(path, size, box=None, mode='RGBA'):
    image = Image.new(mode, size, (0, 0, 0, 0) if mode == 'RGBA' else (0, 0, 0))
    if box:
        image.paste((200, 30, 30, 255) if mode == 'RGBA' else (200, 30, 30), box)
    image.save(path)
    return path


class TheSetting(unittest.TestCase):
    def test_classics_large_pictures_on_unless_turned_off(self):
        self.assertEqual(workbench.FILL_PICTURES, 'chainLarge')
        for settings in ({}, None, {'chainLarge': True}, {'chainLarge': 'no'}, {'workbenchFillPictures': False}):
            self.assertIs(workbench.fill_pictures_of(settings), True)
        self.assertIs(workbench.fill_pictures_of({'chainLarge': False}), False)
        self.assertIs(workbench.checked_fill_pictures(True), True)
        self.assertIs(workbench.checked_fill_pictures(False), False)
        for refused in (None, 1, 'on', {}):
            self.assertIsNone(workbench.checked_fill_pictures(refused))

    def test_both_launchers_keep_it_and_tell_the_page(self):
        if (SRC / 'workbench_macos.py').is_file():                     # (the Mac's launcher: on the Mac branch only)
            mac = (SRC / 'workbench_macos.py').read_text(encoding='utf-8')
            self.assertIn("'fillPictures': workbench.fill_pictures_of(settings)", mac)
            self.assertIn("self._chain_option(workbench.FILL_PICTURES, choice)", mac)
        windows = (SRC / 'start-hx-edit-nam.pyw').read_text(encoding='utf-8')
        self.assertIn("'fillPictures': fill_pictures_kept()", windows)
        # (Windows: the Workbench's switch flips Classic's chainLarge as the HX Unbound menu does, and that menu's
        # Large pictures tells the Workbench)
        self.assertIn("if choice is not None and choice != chain_options['chainLarge']:\n                        unbound_choice('chainLarge')", windows)
        self.assertIn("if name == 'chainLarge' and workbench is not None:\n                        workbench.show_options(menu_options())", windows)
        view = (SRC / 'workbench.py').read_text(encoding='utf-8')
        self.assertIn("if isinstance(options, dict) and options.get('fillPictures') is True:\n            self.measure_pictures()", view)


class TheOutlines(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, True)

    def test_a_pictures_opaque_part_as_fractions(self):
        rack = picture(self.folder / 'rack.png', (100, 100), (5, 40, 95, 60))
        self.assertEqual(focus_view.picture_box(rack), [0.05, 0.4, 0.9, 0.2, 1.0])
        wide = picture(self.folder / 'wide.png', (200, 100), (0, 0, 100, 100))
        self.assertEqual(focus_view.picture_box(wide), [0.0, 0.0, 0.5, 1.0, 2.0])
        self.assertIsNone(focus_view.picture_box(picture(self.folder / 'empty.png', (10, 10))))
        self.assertIsNone(focus_view.picture_box(picture(self.folder / 'flat.png', (10, 10), (0, 0, 5, 5), mode='RGB')))
        (self.folder / 'bad.png').write_bytes(b'not a png')
        self.assertIsNone(focus_view.picture_box(self.folder / 'bad.png'))

    def test_every_gear_folder_measured_once_and_kept(self):
        real, models = self.folder / 'real', self.folder / 'models'
        real.mkdir(); models.mkdir()
        picture(real / 'trinity.png', (100, 100), (5, 40, 95, 60))
        picture(models / 'Chorus Trinity.png', (100, 100), (25, 5, 75, 95))
        folders = {'realgear': real, 'models': models, 'scenes': self.folder}     # (scenes: not a gear folder)
        picture(self.folder / 'scene.png', (10, 10), (0, 0, 10, 10))
        cache, measured = self.folder / 'cache' / 'boxes.json', []

        def measure(path):
            measured.append(Path(path).name)
            return focus_view.picture_box(path)
        boxes = focus_view.picture_boxes(folders, cache, measure)
        self.assertEqual(boxes, {'https://realgear.focus.example/trinity.png': [0.05, 0.4, 0.9, 0.2, 1.0],
                                 'https://models.focus.example/Chorus%20Trinity.png': [0.25, 0.05, 0.5, 0.9, 1.0]})
        self.assertEqual(sorted(measured), ['Chorus Trinity.png', 'trinity.png'])
        self.assertTrue(cache.is_file())
        # (again: from the cache, nothing measured; a picture changed is measured again)
        measured.clear()
        self.assertEqual(focus_view.picture_boxes(folders, cache, measure), boxes)
        self.assertEqual(measured, [])
        picture(real / 'trinity.png', (100, 50), (0, 0, 100, 50))
        self.assertEqual(focus_view.picture_boxes(folders, cache, measure)['https://realgear.focus.example/trinity.png'], [0.0, 0.0, 1.0, 1.0, 2.0])
        self.assertEqual(measured, ['trinity.png'])
        self.assertIsInstance(json.loads(cache.read_text(encoding='utf-8')), dict)


class ThePage(unittest.TestCase):
    def test_the_switch_and_the_cut(self):
        page = (SRC / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("item('Larger gear pictures',", page)
        self.assertIn("ask('fillPictures', options.fillPictures)", page)
        # (the chain's tiles and the card take the cut picture; Rig on stage keeps its own)
        self.assertIn("image(stagePictures(block), 'pic', false, true) : gearPicture(smallPictures(block))", page)
        self.assertIn("else box.append(gearPicture(pictures(block)));", page)
        self.assertIn("if (options.fillPictures !== true) return image(urls, 'pic');", page)   # off: exactly as designed
        self.assertIn("else if (message.type === 'boxes') {", page)
        self.assertIn("container-type: size", page)
        self.assertIn("body.fillpics .tile:not(.gear) .pic.crop", page)

    def test_the_on_light_moves_off_the_picture(self):
        # (with the switch on, the light goes left of the block's kind, as the card's own line has it; off: as designed)
        page = (SRC / 'workbench.html').read_text(encoding='utf-8')
        self.assertIn("const lit = options.fillPictures === true && layout !== 'stage';\n    if (lit) kind.prepend(led);", page)
        self.assertIn("button.append(...(lit ? [] : [led]),", page)
        self.assertIn(".tile .strip small .led { position: static;", page)

    def test_the_view_sends_the_outlines_once_measured(self):
        view = (SRC / 'focus_view.py').read_text(encoding='utf-8')
        self.assertIn("self._write('P', {'type': 'boxes', 'boxes': self.boxes})", view)
        self.assertIn("picture_boxes(art_folders(self.resources, self.settings, self.shown), user_data.folder() / BOXES_FILE)", view)


if __name__ == '__main__':
    unittest.main()
