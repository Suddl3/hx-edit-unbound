'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const {inside, placeFor, read, write} = require('../lib/place.js');

const main = {x: 0, y: 0, width: 1920, height: 1040}, left = {x: -2560, y: -200, width: 2560, height: 1400};

test('without a kept place: the usual size in the middle of the main screen', () => {
  for (const kept of [null, undefined, 'x', {}, {x: 1, y: 2, width: 'wide', height: 600}, {x: 0, y: 0, width: Infinity, height: 600}]) {
    assert.deepEqual(placeFor(kept, [main, left]), {x: 160, y: 70, width: 1600, height: 900, maximized: false});
  }
});
test('a kept place comes back, on any screen', () => {
  for (const kept of [{x: 100, y: 50, width: 1000, height: 700, maximized: false}, {x: -2000, y: -150, width: 1400, height: 800, maximized: true}]) {
    assert.deepEqual(placeFor(kept, [main, left]), kept);
  }
});
test('a place that is on no screen now goes to the main one and keeps its size', () => {
  const kept = {x: -2000, y: -150, width: 1400, height: 800, maximized: false};
  assert.deepEqual(placeFor(kept, [main]), {x: 260, y: 120, width: 1400, height: 800, maximized: false});
  for (const off of [{x: 1880, y: 50}, {x: 100, y: 1035}, {x: 100, y: -500}]) {
    const at = placeFor({...kept, ...off}, [main]);
    assert.deepEqual([at.x, at.y], [260, 120], JSON.stringify(off));
  }
});
test('it is never larger than its screen, nor smaller than the pages need', () => {
  const at = placeFor({x: 10, y: 10, width: 5000, height: 4000}, [main]);
  assert.deepEqual([at.width, at.height], [1920, 1040]);
  const small = placeFor({x: 10, y: 10, width: 50, height: 40}, [main]);
  assert.deepEqual([small.width, small.height], [900, 600]);
  assert.deepEqual(placeFor(null, [{x: 0, y: 0, width: 800, height: 500}]), {x: 0, y: 0, width: 900, height: 600, maximized: false});
});
test('the file: what was written comes back, a broken one is as none', () => {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'hxu-place-')), file = path.join(folder, 'window.json');
  assert.equal(read(file), null);
  write(file, {x: 1, y: 2, width: 3, height: 4});
  assert.deepEqual(read(file), {x: 1, y: 2, width: 3, height: 4});
  fs.writeFileSync(file, '{"x"');
  assert.equal(read(file), null);
  fs.rmSync(folder, {recursive: true, force: true});
});
test('a second window stands in the middle of the editor\'s screen and never is larger than it', () => {
  assert.deepEqual(inside(main, {width: 1100, height: 800}), {x: 410, y: 120, width: 1100, height: 800});
  assert.deepEqual(inside(left, {width: 1100, height: 800}), {x: -1830, y: 100, width: 1100, height: 800});
  // (1920 x 1080 at 150 %)
  assert.deepEqual(inside({x: 0, y: 0, width: 1280, height: 672}, {width: 1100, height: 800}), {x: 90, y: 0, width: 1100, height: 672});
});
