'use strict';
// What is different on Linux and on a Mac, with a made-up system: the host's start, the menu, the keys, the shortcuts, the Floor's rule.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {packagedHost} = require('../lib/packaged.js');
const menus = require('../lib/menu.js');
const {keyAction, about} = require('../lib/keys.js');
const shortcuts = require('../lib/shortcuts.js');
const usb = require('../lib/usbaccess.js');

const NOW = {front: 'workbench', preset: true, block: false, selected: null, undo: true, redo: true, snapshots: ['One', 'Two'], snapshot: 0};
const items = template => template.flatMap(top => top.submenu).filter(item => item.id);
const item = (platform, id) => items(menus.template(NOW, () => {}, platform)).find(each => each.id === id);

test('the host is the Python in the program folder', () => {
  for (const system of ['linux', 'darwin'])
    assert.equal(packagedHost('R', [], {}, system).command[0], path.join('R', 'python', 'bin', 'python3'));
  assert.equal(packagedHost('R', [], {}, 'win32').command[0], path.join('R', 'python', 'python.exe'));
});

test('each system has its own entries, and Windows none of the others\'', () => {
  assert.ok(item('linux', 'usb') && item('linux', 'shortcuts'));
  assert.ok(!item('win32', 'usb') && item('win32', 'shortcuts'));
  assert.ok(!item('darwin', 'usb') && !item('darwin', 'shortcuts'));
  assert.deepEqual(menus.template(NOW, () => {}, 'win32').map(top => top.label), ['&File', '&Edit', '&Snapshots', '&Window', '&Help']);
});

test('a Mac has the program\'s own menu first, Command keys, and no key without Command', () => {
  const made = menus.template(NOW, () => {}, 'darwin');
  assert.equal(made[0].label, 'HX Unbound');
  assert.deepEqual(made[0].submenu.map(each => each.id || each.role || '-').filter(each => each !== '-'), ['about', 'preferences', 'hide', 'hideOthers', 'unhide', 'quit']);
  const ids = items(made).map(each => each.id);
  assert.equal(new Set(ids).size, ids.length, 'each entry once');
  assert.equal(made.find(each => each.label === '&Window').submenu.at(-1).role, 'minimize');
  assert.equal(item('darwin', 'save').accelerator, 'Cmd+S');
  assert.equal(item('darwin', 'importSetlist').accelerator, 'Cmd+Alt+I');
  assert.equal(item('darwin', 'preferences').accelerator, 'Cmd+,');
  assert.ok(items(made).every(each => !each.accelerator || each.accelerator.includes('Cmd+')));
  assert.equal(item('win32', 'clear').accelerator, 'Delete');
});

test('on a Mac copy and paste are never grey: a text may want them; the page is asked only where it can', () => {
  for (const id of Object.keys(menus.TEXT)) assert.ok(item('darwin', id).enabled, id);
  assert.ok(!item('win32', 'cut').enabled && !item('linux', 'cut').enabled);
  assert.ok(!menus.possible('cut', NOW) && menus.possible('cut', {...NOW, block: true}) && menus.possible('snapshot1', NOW));
});

test('the menu is brought up to date on each system', () => {
  for (const system of ['win32', 'linux', 'darwin']) {
    const there = new Map(items(menus.template(NOW, () => {}, system)).map(each => [each.id, each]));
    assert.ok(menus.refresh({getMenuItemById: id => there.get(id)}, NOW, {...NOW, block: true, selected: {dsp: 0, id: 'block1'}}, system), system);
    assert.ok(there.get('cut').enabled && there.get('resetBlock').enabled, system);
  }
});

test('the window\'s keys with Command', () => {
  const down = (key, more) => ({type: 'keyDown', key, control: false, meta: false, shift: false, alt: false, isAutoRepeat: false, ...more});
  assert.equal(keyAction(down('q', {meta: true}), 'darwin'), 'close');
  assert.equal(keyAction(down(',', {meta: true}), 'darwin'), 'preferences');
  assert.equal(keyAction(down('M', {meta: true, shift: true}), 'darwin'), 'command');
  assert.equal(keyAction(down('q', {control: true}), 'darwin'), null);
  for (const system of ['win32', 'linux']) {
    assert.equal(keyAction(down('q', {meta: true}), system), null);
    assert.equal(keyAction(down(',', {control: true}), system), null);
  }
});

test('the list of keys names a Mac\'s', () => {
  const said = about('1', 'darwin').detail;
  assert.match(said, /Cmd\+S: save/);
  assert.match(said, /Cmd\+Option\+I, Cmd\+Option\+E: import, export the setlist \(Option\)/);
  assert.match(said, /Cmd\+,: preferences/);
  assert.match(said, /Ctrl\+Cmd\+F: full screen/);
  assert.doesNotMatch(said, /Ctrl(?!\+Cmd\+F)|F11/);
  assert.equal(about('1', 'linux').detail, about('1', 'win32').detail);
});

test('Linux: a desktop entry that starts the start file, wherever the program is', async () => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-links-'));
  try {
    const places = {startMenu: path.join(folder, 'not there yet', 'applications'), desktop: folder};
    const dialog = {showMessageBox: async (_window, options) => { assert.match(options.buttons[0], /^Applications menu and desktop$/); return {response: 0}; }};
    await shortcuts.make({dialog, shell: null, places, packaged: true, exe: path.join(folder, 'hx-unbound-window'), window: null, platform: 'linux'});
    for (const place of Object.values(places)) {
      const text = fs.readFileSync(path.join(place, 'hx-unbound.desktop'), 'utf8');
      assert.match(text, /^\[Desktop Entry\]\nType=Application\nName=HX Unbound\n/);
      if (process.platform !== 'win32') assert.ok(fs.statSync(path.join(place, 'hx-unbound.desktop')).mode & 0o100);
    }
  } finally { fs.rmSync(folder, {recursive: true, force: true}); }
  // (the specification's own rules: a sign that means something in quotes gets a backslash, and each backslash is then written twice)
  assert.match(shortcuts.entry('/home/x/My $5 100% "app"'), /\nExec="\/home\/x\/My \\\\\$5 100%% \\\\"app\\\\"\/hx-unbound"\n/);
  assert.match(shortcuts.entry('/opt/HX Unbound'), /\nPath=\/opt\/HX Unbound\nIcon=\/opt\/HX Unbound\/hx-unbound\.png\n/);
});

test('Linux: the rule is looked for, and the one command to install it is shown and copied', () => {
  const none = () => false, there = at => at === '/usr/lib/udev/rules.d/70-hx-unbound.rules';
  assert.ok(!usb.installed(none) && usb.installed(there));
  const {text, options} = usb.box('/home/x/it\'s here', true, none);
  assert.equal(text, `sudo sh '/home/x/it'\\''s here/allow-floor.sh'`);
  assert.ok(options.detail.includes(text) && /not let/.test(options.message));
  assert.match(usb.box('/x', false, there).options.message, /lets/);
  assert.match(usb.box('/x', true, there).options.message, /not let/, 'installed, but the Floor was there before');
  // (a rule of the player's own may do it: nobody says then that the PC does not let the editor)
  assert.doesNotMatch(usb.box('/x', false, none).options.message, /not let/);
  const folder = path.join(__dirname, '..', '..', 'pack', 'linux');
  for (const name of [usb.RULE, usb.SCRIPT]) assert.ok(fs.existsSync(path.join(folder, name)), name);
});
