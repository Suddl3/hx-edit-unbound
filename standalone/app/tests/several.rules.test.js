'use strict';
// src/workbench_layout.js: which blocks are chosen together, after a click, a key or a new reading.
const test = require('node:test');
const assert = require('node:assert');
const {workbenchSeveralClick: click, workbenchSeveralAll: all, workbenchSeveralKept: kept, workbenchPending, WORKBENCH_FULL_ENGINE} = require('../../../src/workbench_layout.js');

const b = (dsp, id, position, path = 0, model = 'M' + dsp + id) => ({dsp, id, position, path, model, enabled: true});
const BLOCKS = [{dsp: 0, id: 'inputA', model: 'In', position: 0, path: 0}, b(0, 'block0', 0), b(0, 'block1', 2), b(0, 'block2', 5), b(0, 'block3', 3, 1), b(1, 'block0', 1), b(1, 'block1', 4)];
const now = (selected, more = {}) => ({blocks: BLOCKS, selected, preset: {setlist: 0, number: 1}, loads: 3, ...more});
const at = word => { const [dsp, id] = word.split(':'); return {dsp: +dsp, id: /^\d$/.test(id) ? 'block' + id : id}; };
const find = (word, state) => state.blocks.find(x => x.dsp === at(word).dsp && x.id === at(word).id);
const words = set => set && set.blocks.map(x => x.dsp + ':' + x.id.replace('block', '')).sort().join(' ');
const pick = got => got.pick && got.pick.dsp + ':' + got.pick.id.replace('block', '');
const made = (state, ...clicks) => clicks.reduce((set, word) => click(set, find(word, state), false, state).set, null);

test('Ctrl+click adds a block, which is then the selected one, and takes one away again', () => {
  const state = now(at('0:0')), two = click(null, find('0:2', state), false, state);
  assert.deepEqual([words(two.set), pick(two)], ['0:0 0:2', '0:2']);
  const later = now(at('0:2')), three = click(two.set, find('1:1', later), false, later);
  assert.equal(words(three.set), '0:0 0:2 1:1');
  const last = now(at('1:1')), off = click(three.set, find('0:0', last), false, last);
  assert.deepEqual([words(off.set), pick(off)], ['0:2 1:1', null], 'the selected one stays');
  const own = click(three.set, find('1:1', last), false, last);
  assert.deepEqual([words(own.set), pick(own)], ['0:0 0:2', '0:2'], 'the selected one goes: another is selected');
  const one = click(off.set, find('1:1', last), false, last);
  assert.deepEqual([one.set, pick(one)], [null, '0:2'], 'one left is no longer several');
  assert.deepEqual(click(null, find('0:0', state), false, state), {set: null, pick: null}, 'the only one stays');
});

test('Shift+click takes the range on the same path, from the selected block', () => {
  const state = now(at('0:0')), range = word => click(null, find(word, state), true, state);
  assert.deepEqual([words(range('0:2').set), pick(range('0:2'))], ['0:0 0:1 0:2', null], 'lane A only');
  assert.equal(words(range('0:1').set), '0:0 0:1');
  assert.equal(words(range('0:3').set), '0:0 0:1 0:3', 'to lane B: both lanes as far as that place');
  assert.equal(words(click(range('0:2').set, find('0:1', state), true, state).set), '0:0 0:1', 'a shorter range takes its place');
  assert.equal(words(click(null, find('0:0', now(at('0:2'))), true, now(at('0:2'))).set), '0:0 0:1 0:2', 'backwards');
  assert.deepEqual([range('1:0').set, pick(range('1:0'))], [null, '1:0'], 'the other path: that block alone');
  assert.deepEqual([range('0:0').set, pick(range('0:0'))], [null, null]);
  const end = now(at('0:inputA')), first = click(null, find('0:1', end), true, end);
  assert.deepEqual([first.set, pick(first)], [null, '0:1'], 'no block selected before');
});

test('all blocks are the chain\u2019s, without the engine of a NAM A2 Full', () => {
  const engine = {...b(1, 'block2', 6), model: WORKBENCH_FULL_ENGINE};
  const state = now(at('0:1'), {blocks: BLOCKS.concat([engine])});
  assert.deepEqual([words(all(state).set), pick(all(state))], ['0:0 0:1 0:2 0:3 1:0 1:1', null]);
  assert.equal(pick(all(now(at('0:inputA')))), '0:0');
  assert.deepEqual([all(now(null, {blocks: BLOCKS.slice(0, 2)})).set, all(now(null, {blocks: []}))], [null, {set: null, pick: null}]);
  assert.deepEqual([click(null, engine, false, state).set, pick(click(null, engine, false, state))], [null, '1:2']);
  const on = now(at('1:2'), {blocks: state.blocks});
  assert.equal(click(null, find('0:0', on), false, on).set, null, 'nor is it taken along');
});

test('the chosen ones after a reading: moved ones stay, gone or other ones do not', () => {
  const state = now(at('0:2')), set = made(state, '0:0', '1:1');       // (0:2, 0:0, 1:1)
  const left = (blocks, more) => words(kept(set, now(at('0:2'), {blocks, ...more})));
  const change = (word, more) => BLOCKS.map(x => x === find(word, state) ? {...x, ...more} : x);
  assert.equal(left(BLOCKS), '0:0 0:2 1:1');
  assert.equal(left(change('0:0', {position: 7, path: 1, enabled: false})), '0:0 0:2 1:1', 'moved on its path');
  assert.equal(left(change('0:0', {dsp: 1, id: 'block5'})), '0:2 1:1 1:5', 'moved to the other path');
  assert.equal(left(change('0:0', {model: 'Other'})), '0:2 1:1', 'another block has its name');
  assert.equal(left(BLOCKS.filter(x => x !== find('0:0', state))), '0:2 1:1');
  assert.equal(left(BLOCKS.filter(x => ![find('0:0', state), find('1:1', state)].includes(x))), null, 'one is not several');
  assert.equal(left(BLOCKS.concat([b(0, 'block7', 7)])), '0:0 0:2 1:1', 'a new block is not chosen');
  assert.equal(left(BLOCKS, {preset: {setlist: 0, number: 2}}), null);
  assert.equal(left(BLOCKS, {loads: 4}), null, 'the same preset loaded again');
  assert.equal(left(BLOCKS, {preset: null}), null);
  assert.equal(words(kept(set, now(at('0:0')))), '0:0 0:2 1:1', 'one of them selected at the unit');
  assert.equal(kept(set, now(at('0:1'))), null, 'another block selected at the unit');
  assert.equal(kept(set, now(at('0:inputA'))), null);
  assert.equal(words(kept(set, now(null))), '0:0 0:2 1:1');
  assert.equal(kept(null, state), null);
});

test('of two alike, one moved to the other path is not guessed', () => {
  const blocks = [b(0, 'block0', 0, 0, 'X'), b(0, 'block1', 1, 0, 'X'), b(0, 'block2', 2, 0, 'Y'), b(0, 'block3', 3, 0, 'Z')], state = now(at('0:2'), {blocks});
  const set = made(state, '0:0', '0:1', '0:3');
  const after = now(at('0:2'), {blocks: [blocks[2], blocks[3], b(1, 'block0', 0, 0, 'X')]});
  assert.equal(words(kept(set, after)), '0:2 0:3');
});

test('the blocks asked to go are not shown while the change is on its way', () => {
  const pending = {action: 'remove', what: 'several', blocks: [at('0:0'), at('1:1')]};
  const view = workbenchPending(BLOCKS, pending, 'N');
  assert.deepEqual([view.blocks.length, view.settled], [BLOCKS.length - 2, false]);
  const rest = BLOCKS.filter(x => ![find('0:0', now()), find('1:1', now())].includes(x));
  assert.deepEqual(workbenchPending(rest, pending, 'N'), {blocks: rest, settled: true});
});
