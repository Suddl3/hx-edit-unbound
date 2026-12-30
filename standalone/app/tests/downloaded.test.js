'use strict';
// What the first page finds on a PC: the installer in a made-up Downloads folder, and Line 6's USB driver in a made-up driver store.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {finder, named} = require('../lib/downloaded.js');
const {usbDriver} = require('../lib/usbdriver.js');

const NAME = 'HX Edit v3.82 Installer.exe', KNOWN = [{name: NAME, size: 1000}];
let folder, look;
const at = name => path.join(folder, name);
const put = (name, size = 1000, when = 1000) => { fs.writeFileSync(at(name), Buffer.alloc(size)); fs.utimesSync(at(name), when, when); };
const twice = async () => { await look(folder, KNOWN); return look(folder, KNOWN); };

test.beforeEach(() => { folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-downloads-')); look = finder(); });
test.afterEach(() => fs.rmSync(folder, {recursive: true, force: true}));

test('the names a browser gives it', () => {
  for (const name of [NAME, 'HX Edit v3.82 Installer (1).exe', 'HX_Edit_v3.82_Installer.EXE', 'HX%20Edit%20v3.82%20Installer.exe'.replace(/%20/g, '+')]) assert.ok(named(name, NAME), name);
  for (const name of ['HX Edit v3.81 Installer.exe', 'HX Edit v3.82 Installer.exe.crdownload', 'HX Edit v3.82 Installer.dmg', 'My HX Edit v3.82 Installer.exe',
                      'HX Edit v3.82 Installer Helper.exe', 'Installer.exe']) assert.ok(!named(name, NAME), name);
});

test('it is found from the second look on, and the newest of two', async () => {
  put(NAME);
  assert.equal(await look(folder, KNOWN), '');
  assert.equal(await look(folder, KNOWN), at(NAME));
  put('HX Edit v3.82 Installer (1).exe', 1000, 2000);
  assert.equal(await twice(), at('HX Edit v3.82 Installer (1).exe'));
  fs.rmSync(at('HX Edit v3.82 Installer (1).exe'));
  assert.equal(await look(folder, KNOWN), at(NAME));
});

test('a file that grows, or is still written to at its full size, is not', async () => {
  for (const size of [200, 700]) { put(NAME, size, size); assert.equal(await twice(), '', String(size)); }
  for (const when of [3000, 3001, 3002]) { put(NAME, 1000, when); assert.equal(await look(folder, KNOWN), '', String(when)); }
  assert.equal(await look(folder, KNOWN), at(NAME));
});

test('nor one whose program still has a part of it beside it', async () => {
  for (const end of ['.part', '.crdownload', '.aria2']) {
    put(NAME);
    put(NAME + end, 10);
    assert.equal(await twice(), '', end);
    fs.rmSync(at(NAME + end));
    assert.equal(await twice(), at(NAME), end);
  }
});

test('another name or size, a folder of that name, one further down, and no folder at all are nothing', async () => {
  put('Something else.exe');
  put('HX Edit v3.82 Installer (2).exe', 999);
  fs.mkdirSync(at(NAME));
  put(path.join(NAME, NAME));
  assert.equal(await twice(), '');
  folder = path.join(folder, 'not there');
  assert.equal(await twice(), '');
});

test('the driver is that of the link, not that of the sound', async () => {
  fs.mkdirSync(at('l6helix.inf_amd64_5365e996d4c2f1b7'));
  assert.equal(await usbDriver(folder), 'missing');
  fs.mkdirSync(at('l6winusb.inf_amd64_5f9ebd6092141866'));
  assert.equal(await usbDriver(folder), 'there');
  assert.equal(await usbDriver(at('not there')), 'unknown');
});
