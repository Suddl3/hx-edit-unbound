'use strict';
// The Global EQ's arithmetic: the curve, the logarithmic sliders and the texts.
const test = require('node:test');
const assert = require('node:assert');
const eq = require('../pages/geq.js');

const FLAT = {190: 110, 191: 0.707, 192: 0, 193: 2000, 194: 0.707, 195: 0, 196: 8000, 197: 0.707, 198: 0, 199: 19.9, 200: 20100};
const near = (a, b, by = 0.05) => assert.ok(Math.abs(a - b) <= by, `${a} is not ${b}`);

test('with the defaults the curve is flat', () => {
  for (const f of [20, 110, 1000, 8000, 20000]) near(eq.response(FLAT, f), 0);
});

test('a peak has its gain at its centre', () => {
  near(eq.response({...FLAT, 195: 9}, 2000), 9);
  near(eq.response({...FLAT, 192: -12, 191: 3}, 110), -12);
  near(eq.response({...FLAT, 198: 6, 197: 5}, 100), 0);
});

test('the cuts are 3 dB down at their corner and fall on their own side', () => {
  near(eq.response({...FLAT, 199: 200}, 200), -3, 0.1);
  assert.ok(eq.response({...FLAT, 199: 200}, 50) < -20);
  near(eq.response({...FLAT, 200: 5000}, 5000), -3, 0.1);
  assert.ok(eq.response({...FLAT, 200: 5000}, 18000) < -20);
});

test('a logarithmic slider keeps to the range and its ends are exact', () => {
  for (const [lo, hi] of [[19.9, 1000], [1000, 20100], [20, 500], [500, 18000]]) {
    assert.equal(eq.atPlace(0, lo, hi), lo);
    assert.equal(eq.atPlace(1000, lo, hi), hi);
    for (let place = 1; place < 1000; place++) {
      const f = eq.atPlace(place, lo, hi);
      assert.ok(f >= lo && f <= hi, `${f} at ${place}`);
    }
    assert.equal(eq.placeOf(lo, lo, hi), 0);
    assert.equal(eq.placeOf(hi, lo, hi), 1000);
  }
});

test('the texts are HX Edit\'s units', () => {
  assert.deepEqual([eq.text.lowCut(19.899999618530273), eq.text.lowCut(20), eq.text.highCut(20000), eq.text.highCut(20100)],
                   ['Off', '20 Hz', '20.0 kHz', 'Off']);
  assert.deepEqual([eq.text.gain(0), eq.text.gain(-0.01), eq.text.gain(3), eq.text.gain(-60)], ['0.0 dB', '0.0 dB', '+3.0 dB', '-60.0 dB']);
});
