"""The Workbench page drawn by Microsoft Edge headless, fed made-up data (as test_version_switch's FitTests do): what a
test measures comes back as JSON (facts), and the same page can be saved as a picture (picture). No HX Edit, no Floor.

feed: JS run on the page's load event after the common catalog, options and state (see COMMON), with `done(facts)` to
call once the page is drawn; facts are any JSON."""
import html
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1] / 'src'
EDGE = next((path for path in (Path(r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'),
                               Path(r'C:\Program Files\Microsoft\Edge\Application\msedge.exe')) if path.is_file()), None)

COMMON = r"""
window.__errors = [];
addEventListener('error', e => window.__errors.push(String(e.message)));
function done(facts) {
  const pre = document.createElement('pre'); pre.id = 'facts'; pre.style.display = 'none';
  pre.textContent = JSON.stringify({errors: window.__errors, ...facts}); document.body.append(pre);
}
const knob = (id, name, value) => ({id, name, display: 'knob', value, min: 0, max: 10});
const params = ['Drive', 'Bass', 'Mid', 'Treble', 'Presence', 'ChVol'].map(k => knob(k, k, 5));
const m = (name, category) => ({name, category, key: category, tint: [127, 102, 255], pictures: [], params, bypass: true});
function feedCatalog(extra) {
  receive({type: 'catalog', catalog: Object.assign({nam: ['HD2_AmpNAMLite', 'HD2_AmpNAMPedal', 'HD2_AmpNAMLite16', 'HD2_AmpNAMLite14'],
    models: {HD2_AmpNAMLite: m('NAM A2 Lite', 'NAM'), HD2_AmpNAMLite16: m('NAM Lite 16', 'NAM'), HD2_AmpNAMLite14: m('NAM Lite 14', 'NAM'),
      HD2_AmpNAMPedal: m('NAM Pedal', 'NAM'), HD2_AmpNAMA2Full: m('NAM A2 Full', 'NAM Full'),
      HD2_DelaySimple: {name: 'Simple Delay', category: 'Delay', key: 'Delay', tint: [109, 185, 144], pictures: [], params: [knob('Time', 'Time', 4)], bypass: true}},
    categories: [], ledColors: [], loads: {HD2_AmpNAMLite: 36, HD2_AmpNAMLite16: 28, HD2_AmpNAMLite14: 25.75, HD2_AmpNAMPedal: 7.5, HD2_AmpNAMA2Full: 1, HD2_DelaySimple: 3},
    inputs: [], outputs: [], captureTabs: {}, lists: [], controls: {knob: {format: '%.1f'}}, captures: {pictures: []},
    nam_kinds: [{name: 'NAM Amp', gears: ['amp']}, {name: 'NAM Other', gears: []}], scenes: {}, pictures: {}}, extra || {})});
}
function feedState(blocks, extra) {
  receive({type: 'dsp', dsp: [{used: 40, budget: 75}, {used: 0, budget: 75}]});
  receive({type: 'state', state: Object.assign({blocks, selected: blocks.length ? {dsp: blocks[0].dsp, id: blocks[0].id} : null, values: {},
    captures: [], preset: {setlist: 0, number: 4, name: 'Demo'}, presets: null, snapshots: ['A', 'B'], snapshotColors: [1, 2], snapshot: 0,
    undo: null, tempo: 120, topology: ['A', 'A']}, extra || {})});
}
const nb = (dsp, id, model, position, extra) => ({dsp, id, model, enabled: true, path: 0, position, ...extra});
const box = e => { if (!e) return null; const r = e.getBoundingClientRect(); return [r.left, r.top, r.right, r.bottom]; };
const overflows = e => !!e && e.scrollWidth > e.clientWidth + 1;
addEventListener('load', () => {
  try {
    const lay = (location.hash.slice(1).split('/')[0]) || 'workbench';
    receive({type: 'options', options: {layout: lay}});
    __feed();
  } catch (e) { window.__errors.push(String(e && e.stack || e)); done({}); }
});
"""


class Page:
    """One copy of the page with a feed (function __feed() { ... }), drawn as often as asked."""

    def __init__(self, feed, spy=False):
        """spy: the page's asks to HX Edit kept in window.__asks ({name, value}), through a stand-in for the pane's
        webview put before the page's own scripts (the page is then drawn as shown: visible)."""
        self._folder = tempfile.TemporaryDirectory()
        here = Path(self._folder.name)
        for name in ROOT.glob('*.js'):
            shutil.copy(name, here / name.name)
        (here / 'feed.js').write_text(COMMON + '\nfunction __feed() {\n' + feed + '\n}\n', encoding='utf-8')
        page = (ROOT / 'workbench.html').read_text(encoding='utf-8')
        page = page.replace('</body>', '<script src="feed.js"></script>\n</body>', 1)
        if spy:
            stand_in = ('<script>window.__asks = []; window.chrome = {webview: {postMessage: m => window.__asks.push(JSON.parse(m)), '
                        'addEventListener() {}}};</script>\n')
            page = page.replace('<script', stand_in + '<script', 1)
            (here / 'feed.js').write_text(COMMON + '\nfunction __feed() {\nvisible = true;\n' + feed + '\n}\n', encoding='utf-8')
        (here / 'workbench.html').write_text(page, encoding='utf-8')
        self.here = here

    def close(self):
        self._folder.cleanup()

    def _run(self, part, size, extra):
        width, height = size
        run = [str(EDGE), '--headless=new', '--disable-gpu', '--hide-scrollbars', f'--user-data-dir={self.here / "profile"}',
               f'--window-size={width + 24},{height + 92}', '--virtual-time-budget=4000', '--force-device-scale-factor=1',
               *extra, (self.here / 'workbench.html').as_uri() + '#' + part]
        return subprocess.run(run, capture_output=True, timeout=120, text=True, encoding='utf-8', errors='replace')

    def facts(self, part='workbench', size=(1366, 768)):
        dom = self._run(part, size, ['--dump-dom']).stdout
        found = re.search(r'<pre id="facts"[^>]*>(.*?)</pre>', dom, re.S)
        if not found:
            raise AssertionError('Edge did not draw the page')
        return json.loads(html.unescape(found.group(1)))

    def picture(self, path, part='workbench', size=(1366, 768)):
        """Saved as a PNG at path (its folder made). Edge's window keeps 24 x 92 of its own: the picture is cropped by
        nothing here, it is the window's whole viewport."""
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._run(part, size, [f'--screenshot={path}'])
        return Path(path).is_file()


PICTURES = Path(r'E:\Dev\HelixNam\firmware-tests\next-firmware\workflow-pictures')
