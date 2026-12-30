'use strict';
// Invented models and presets for the stub host: no real model, name, range or picture of anybody's.
const picture = icon => [`https://captures.focus.example/${icon}.png`];
const knob = (id, more) => ({id, name: id, min: 0, max: 1, default: .5, display: 'ten', kind: 'knob', ...more});
const gear = (name, category, key, tint, icon, params, scene) =>
  ({name, category, key, tint, pictures: picture(icon), picture: null, scene, params, bypass: true});
const end = (name, category, key) => ({name, category, key, tint: [152, 152, 152], pictures: [], picture: null, scene: 'studio', params: [], bypass: false});

const models = {
  SYN_Drive: gear('Paper Drive', 'Distortion', 'distortion', [214, 160, 60], 'acoustic_guitar', [knob('Drive'), knob('Tone'), knob('Level')], 'studio'),
  SYN_Amp: gear('Tin Amp', 'Amp', 'amp', [200, 70, 70], 'bass_combo',
                [knob('Gain'), knob('Bass'), knob('Treble'), knob('Bright', {kind: 'switch', min: false, max: true, default: false, display: 'on_off'})], 'stage'),
  SYN_Hall: gear('Long Hall', 'Reverb', 'reverb', [90, 140, 220], 'bass_8x10', [knob('Decay'), knob('Mix')], 'studio'),
  SYN_Tape: gear('Slow Tape', 'Delay', 'delay', [70, 180, 120], 'bass_combo', [knob('Time'), knob('Mix')], 'studio'),
  SYN_Chorus: gear('Glass Chorus', 'Modulation', 'modulation', [90, 200, 220], 'acoustic_guitar', [knob('Rate'), knob('Depth')], 'studio'),
  SYN_In: end('In', 'Input', 'input'), SYN_Out: end('Out', 'Output', 'output'),
  SYN_Split: end('Even Split', 'Split', 'split'), SYN_Join: end('Mixer', 'Merge', 'merge'),
};
const scene = (id, name) => ({name, pictures: [`https://scenes.focus.example/${id}.png`], w: 800, h: 480, focus: [.5, .625], zoom: 1, gain: 1});
const catalog = {
  models,
  controls: {ten: {format: '%.1f', dspToDisplayScale: 10}, on_off: {format: ['Off', 'On'], isDiscrete: true}, sync_note: {format: ['1/4', '1/8'], isDiscrete: true}},
  scenes: {studio: scene('studio', 'Studio'), stage: scene('stage', 'Stage')},
  captures: {pictures: ['https://captures.focus.example/{icon}.png']}, nam: ['HD2_AmpNAMLite'],
  lists: ['SYN_Drive', 'SYN_Amp', 'SYN_Hall', 'SYN_Tape', 'SYN_Chorus'].map(symbol =>
    ({name: models[symbol].category, tint: models[symbol].tint, folders: [{name: '', models: [symbol]}]})),
  pictures: {}, nam_kinds: [{name: 'NAM Other', gears: []}],
  loads: {SYN_Drive: 4, SYN_Amp: 20, SYN_Hall: 6, SYN_Tape: 9, SYN_Chorus: 5},
  inputs: ['None', 'Guitar'], outputs: ['None', 'Main', 'Path 2'], ledColors: ['Auto', 'White', 'Red'], captureTabs: {},
};
const look = {assign: {default: 'studio', category: {amp: 'stage'}}, factory: {default: 'studio', category: {amp: 'stage'}},
              categories: [['amp', 'Amp'], ['reverb', 'Reverb']], presets: {}};

// all: every value of the block (the state gives the selected block's only)
const block = (dsp, n, model, position, path, all) => ({dsp, id: 'block' + n, model, position, path, enabled: true, all});
const ends = dsp => [
  {dsp, id: 'inputA', model: 'SYN_In', position: 0, path: 0, enabled: true, input: dsp ? 0 : 1, all: {}},
  {dsp, id: 'split', model: 'SYN_Split', position: 3, path: 0, enabled: true, values: {}, all: {}},
  {dsp, id: 'join', model: 'SYN_Join', position: 6, path: 0, enabled: true, values: {}, all: {}},
  {dsp, id: 'outputA', model: 'SYN_Out', position: 0, path: 0, enabled: true, output: 1, all: {}},
];
const presets = [
  {name: 'First Light', tempo: 96, topology: ['SABJ', 'A'], snapshots: ['Clean', 'Loud', 'Lead'], snapshot: 0, selected: {dsp: 0, id: 'block1'}, blocks: [
    ...ends(0), block(0, 0, 'SYN_Drive', 0, 0, {Drive: .3, Tone: .5, Level: .6}), block(0, 1, 'SYN_Amp', 1, 0, {Gain: .4, Bass: .5, Treble: .7, Bright: false}),
    block(0, 2, 'SYN_Hall', 6, 0, {Decay: .55, Mix: .2}), block(0, 3, 'SYN_Tape', 4, 1, {Time: .35, Mix: .25}), ...ends(1)]},
  {name: 'Second Wind', tempo: 120, topology: ['A', 'A'], snapshots: ['One', 'Two'], snapshot: 1, selected: {dsp: 0, id: 'block0'}, blocks: [
    ...ends(0), block(0, 0, 'SYN_Chorus', 2, 0, {Rate: .2, Depth: .8}), ...ends(1)]},
];

module.exports = {catalog, look, presets};
