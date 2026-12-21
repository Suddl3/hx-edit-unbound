import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(ROOT))

NODE = shutil.which('node')
PREFIX = 'data:image/svg+xml,'
KINDS = ('amp', 'combo', 'cab', 'pedal', 'other')


def run_js(source, expression):
    script = source + f'\nprocess.stdout.write(JSON.stringify({expression}));'
    result = subprocess.run([NODE, '-e', script], capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


def generic_js():
    return (ROOT / 'generic_pictures.js').read_text(encoding='utf-8')


def workbench_capture_urls():
    """The Workbench page's own captureUrls (and namKind), with a catalog standing in for the page's."""
    page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
    urls = re.search(r'^const captureUrls = .*?;\n', page, re.S | re.M).group(0)
    kind = re.search(r'^function namKind\(taken\) \{.*?^\}\n', page, re.S | re.M).group(0)
    kinds = "const catalog = {captures: {pictures: ['/big/{icon}.png', '/small/{icon}.png']}, nam_kinds: [" \
            "{name: 'NAM Amp', gears: ['amp', 'preamp']}, {name: 'NAM Amp + cab', gears: ['amp-cab']}, {name: 'NAM Cab', gears: ['cab']}, " \
            "{name: 'NAM Pedal', gears: ['pedal']}, {name: 'NAM Other', gears: []}]};\nconst namKinds = () => catalog.nam_kinds;\n"
    return generic_js() + kinds + kind + urls


@unittest.skipUnless(NODE, 'node is not installed')
class GenericPictureTests(unittest.TestCase):
    def test_every_kind_has_its_own_drawing_that_is_ours(self):
        urls = run_js(generic_js(), json.dumps(list(KINDS)) + '.map(genericPictureUrl)')
        self.assertEqual(len(set(urls)), 5)
        for url in urls:
            self.assertTrue(url.startswith(PREFIX))
            svg = unquote(url[len(PREFIX):])
            self.assertIn('stroke-dasharray', svg)                           # the thin dashed frame: never a product photo
            self.assertNotIn('<image', svg)                                  # drawn from lines only, no picture inside
            self.assertEqual(re.findall(r'https?://[^"\s]+', svg), ['http://www.w3.org/2000/svg'])

    def test_each_kind_of_capture_is_drawn_as_its_gear(self):
        names = ['NAM Amp', 'NAM Amp + cab', 'NAM Cab', 'NAM Pedal', 'NAM Other', 'amp', 'preamp', 'amp-cab', 'amp-pedal-cab',
                 'Pedal + amp + cab', 'cab', 'Cab capture', 'pedal', 'pedal-amp', 'studio', 'outboard', 'experimental', 'space', '']
        kinds = run_js(generic_js(), json.dumps(names) + '.map(genericPictureKind)')
        self.assertEqual(kinds, ['amp', 'combo', 'cab', 'pedal', 'other', 'amp', 'amp', 'combo', 'combo',
                                 'combo', 'cab', 'cab', 'pedal', 'pedal', 'other', 'other', 'other', 'other', 'other'])

    def test_an_unknown_kind_gets_the_other_drawing(self):
        got = run_js(generic_js(), "[genericPictureUrl('NAM Mystery') === genericPictureUrl('NAM Other'), genericPictureUrl(undefined) === genericPictureUrl('other'), genericPictureUrl(null) === genericPictureUrl('other')]")
        self.assertEqual(got, [True, True, True])

    def test_a_capture_without_a_picture_gets_the_generic_of_its_kind(self):
        got = run_js(generic_js(), "[genericCapturePictures({name: 'x'}, [], 'NAM Amp + cab'), genericPictureUrl('amp-cab')]")
        self.assertEqual(got[0], [got[1]])

    def test_a_picture_it_has_stays_first_and_the_generic_only_last(self):
        got = run_js(generic_js(), "genericCapturePictures({name: 'x'}, ['/big/a.png', '/small/a.png'], 'NAM Pedal')")
        self.assertEqual(got[:2], ['/big/a.png', '/small/a.png'])
        self.assertEqual(len(got), 3)
        self.assertTrue(got[2].startswith(PREFIX))

    def test_no_capture_gets_no_generic_so_an_empty_full_keeps_its_stock_picture(self):
        self.assertEqual(run_js(generic_js(), "[genericCapturePictures(null, [], 'NAM Amp'), genericCapturePictures(null, ['/stock.png'], 'NAM Amp')]"),
                         [[], ['/stock.png']])

    def test_the_generic_drawing_stays_last_however_a_list_is_reversed(self):
        got = run_js(generic_js(), "(() => { const g = genericPictureUrl('amp'); return [genericPicturesLast([g, '/b.png', '/a.png']), genericPicturesLast(['/b.png', g]), genericPicturesLast(undefined)]; })()")
        self.assertEqual(got[0][:2], ['/b.png', '/a.png'])
        self.assertTrue(got[0][2].startswith(PREFIX))
        self.assertEqual(got[1][0], '/b.png')
        self.assertEqual(got[2], [])

    def test_the_workbench_gives_a_capture_with_no_picture_the_generic_of_its_kind(self):
        source = workbench_capture_urls()
        got = run_js(source, "[captureUrls({name: 'a', icon: '', gear: 'amp-cab'}), captureUrls({name: 'b', icon: '', gear: 'cab'}), "
                             "captureUrls({name: 'c', icon: 'tweed', gear: 'pedal'}), captureUrls({name: 'd', icon: ''}), "
                             "captureUrls({name: 'e', icon: '', gear: 'a-new-gear'}), captureUrls({}), captureUrls(null), "
                             "genericPictureUrl('combo'), genericPictureUrl('cab'), genericPictureUrl('pedal'), genericPictureUrl('other')]")
        combo, cab, pedal, other = got[7:]
        self.assertEqual(got[0], [combo])                                   # no picture: the generic of its kind
        self.assertEqual(got[1], [cab])
        self.assertEqual(got[2], ['/big/tweed.png', '/small/tweed.png', pedal])   # a picture it has comes first, kept
        self.assertEqual(got[3], [other])                                   # no gear: Other
        self.assertEqual(got[4], [other])                                   # a gear no kind lists: Other
        self.assertEqual(got[5], [])                                        # no capture at all: nothing (stock picture stays)
        self.assertEqual(got[6], [])

    def test_the_pages_load_the_helper_and_the_builds_ship_it(self):
        for page in ('workbench.html', 'focus_view.html'):
            self.assertIn('<script src="generic_pictures.js"></script>', (ROOT / page).read_text(encoding='utf-8'))
        self.assertIn('$genericPictures', (ROOT / 'library_card.html').read_text(encoding='utf-8'))
        for build in ('build-windows.py', 'build-macos.py'):
            self.assertIn("'generic_pictures.js'", (ROOT / build).read_text(encoding='utf-8'))

    def test_the_library_page_has_the_helper_inline(self):
        import nam_library
        html = nam_library.render_library({})
        self.assertIn('function genericPictureUrl', html)
        self.assertNotIn('$genericPictures', html)


if __name__ == '__main__':
    unittest.main()
