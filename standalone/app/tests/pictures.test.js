'use strict';
// Which addresses are served, and from where: only the folders given, never outside them.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {fileFor} = require('../lib/pictures.js');

const root = path.resolve('some', 'folder');
const folders = new Map([['app', root]]);

test('a file of a known folder is found, with spaces in its name', () => {
  assert.equal(fileFor('https://app.focus.example/workbench.html', folders), path.join(root, 'workbench.html'));
  assert.equal(fileFor('https://app.focus.example/a/b%20c.png?x=1', folders), path.join(root, 'a', 'b c.png'));
});

test('another address, another scheme and an unknown name are refused', () => {
  for (const url of ['https://example.com/a.png', 'https://models.focus.example/a.png', 'http://app.focus.example/a.png',
                     'https://app.focus.example.com/a.png', 'https://app.focus.example:8443/a.png', 'not an address']) {
    assert.equal(fileFor(url, folders), null, url);
  }
});

test('nothing outside the folder is reached', () => {
  for (const tail of ['..%2fsecret.txt', '%2e%2e/%2e%2e/secret.txt', '..%5csecret.txt', 'a/..%2f..%2fsecret.txt', '%2fetc%2fpasswd',
                      'C:%5csecret.txt', '%00', '%zz', '']) {
    const found = fileFor('https://app.focus.example/' + tail, folders);
    assert.ok(found === null || found.startsWith(root + path.sep), tail + ' -> ' + found);
  }
});

test('a link that leads out of the folder is not followed', async t => {
  const {read} = require('../lib/pictures.js');
  const base = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-pictures-'));
  t.after(() => fs.rmSync(base, {recursive: true, force: true}));
  fs.mkdirSync(path.join(base, 'in')); fs.mkdirSync(path.join(base, 'out'));
  fs.writeFileSync(path.join(base, 'in', 'a.png'), 'a'); fs.writeFileSync(path.join(base, 'out', 'b.png'), 'b');
  fs.symlinkSync(path.join(base, 'out'), path.join(base, 'in', 'link'), 'junction');
  const inside = new Map([['app', path.join(base, 'in')]]);
  assert.equal((await read('https://app.focus.example/a.png', inside)).type, 'image/png');
  assert.equal(await read('https://app.focus.example/link/b.png', inside), null);
  assert.equal(await read('https://app.focus.example/none.png', inside), null);
});

test('of a folder with a list, only the files on it are served', () => {
  const some = new Map([['app', {folder: root, only: ['workbench.html']}]]);
  assert.equal(fileFor('https://app.focus.example/workbench.html?x=1', some), path.join(root, 'workbench.html'));
  for (const tail of ['nam_view.js', 'floor_send.py', 'a/workbench.html', 'nam_view.js%2f..%2fnam_view.js', 'workbench.html.', '']) {
    assert.equal(fileFor('https://app.focus.example/' + tail, some), null, tail);
  }
});
