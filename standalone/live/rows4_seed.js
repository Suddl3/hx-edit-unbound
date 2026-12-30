// The check's own library and files for rows4: made-up captures, IRs and favourites, nothing of anyone's. The captures are
// real networks of the converter's shape (an A2 Lite) with made-up numbers in them.
'use strict';
const fs = require('fs'), path = require('path'), crypto = require('crypto');

const KERNELS = [6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 6, 15, 15, 6, 6, 6, 6, 6, 6, 6];
const DILATIONS = [1, 3, 7, 17, 41, 101, 239, 1, 3, 7, 17, 41, 101, 239, 1, 13, 1, 3, 7, 17, 41, 101, 239];
const OFF = {active: false, shift: true, groups: 1};

// One A2 network as a .nam file has it: 3 channels a Lite, 8 a Full. The same seed gives the same one,
// a very quiet one, or as loud as a player's with `scale`.
function network(seed, channels = 3, scale = 0.02) {
  const all = value => KERNELS.map(() => value);
  const layer = {input_size: 1, condition_size: 1, head: {out_channels: 1, kernel_size: 16, bias: true}, channels,
                 kernel_sizes: KERNELS, dilations: DILATIONS, activation: all({type: 'LeakyReLU', negative_slope: 0.01}), bottleneck: channels,
                 head1x1: {active: false, out_channels: 1, groups: 1}, layer1x1: {active: true, groups: 1}, groups_input: 1, groups_input_mixin: 1,
                 gating_mode: all('none'), secondary_activation: all(null), slimmable: null};
  for (const film of ['conv_pre_film', 'conv_post_film', 'input_mixin_pre_film', 'input_mixin_post_film', 'activation_pre_film',
                      'activation_post_film', 'layer1x1_post_film', 'head1x1_post_film']) layer[film] = OFF;
  let x = seed * 7919 + 1;
  const count = KERNELS.reduce((sum, taps) => sum + channels * (taps * channels + channels + 3), 0) + 17 * channels + 2;
  const weights = Array.from({length: count}, () => { x = (x * 48271) % 2147483647; return +((x / 2147483647 - 0.5) / 10).toFixed(5); });
  weights[count - 1] = scale;                          // (the head's scale)
  return {version: '0.7.0', architecture: 'WaveNet', config: {layers: [layer], head: null, head_scale: scale}, weights, sample_rate: 48000};
}

// A .nam file's text: an A2 Lite, or with `full` a Lite and a Full in one, as TONE3000 gives them (the real converters take both).
function nam(seed, gear = 'amp', full = false) {
  const metadata = {gear_type: gear, name: 'Made ' + seed};
  if (!full) return JSON.stringify({...network(seed), metadata});
  const submodels = [{max_value: 0.5, model: network(seed, 3, 20)}, {max_value: 1, model: network(seed + 100, 8, 20)}];
  return JSON.stringify({version: '0.7.0', architecture: 'SlimmableContainer', config: {submodels}, weights: [], sample_rate: 48000, metadata});
}

// A mono 48 kHz 24-bit WAV of `frames` samples: a click that dies away.
function wav(seed, frames = 1024) {
  const body = Buffer.alloc(frames * 3);
  for (let n = 0; n < frames; n++) body.writeIntLE(Math.round(4e6 * Math.exp(-n / 40) * Math.cos(n * (0.1 + seed / 50))), n * 3, 3);
  const head = Buffer.alloc(44);
  head.write('RIFF', 0); head.writeUInt32LE(36 + body.length, 4); head.write('WAVEfmt ', 8); head.writeUInt32LE(16, 16);
  head.writeUInt16LE(1, 20); head.writeUInt16LE(1, 22); head.writeUInt32LE(48000, 24); head.writeUInt32LE(48000 * 3, 28);
  head.writeUInt16LE(3, 32); head.writeUInt16LE(24, 34); head.write('data', 36); head.writeUInt32LE(body.length, 40);
  return Buffer.concat([head, body]);
}

// Two seconds of a made-up guitar's playing, as "Record my guitar" keeps it (mono, 48 kHz, 24-bit).
function guitar(pitch) {
  const file = wav(1, 96000);
  for (let n = 0; n < 96000; n++) file.writeIntLE(Math.round(1.5e6 * Math.sin(n * pitch / 7639.4) * (0.7 + 0.3 * Math.cos(n / 6000))), 44 + n * 3, 3);
  return file;
}
const GUITARS = [['g1', 'Made Strat', 196], ['g2', 'Made Tele', 220]];

// The seeded captures of the library (name, kind of gear, whether it has a Full too) and the files left beside it for imports.
const CAPTURES = [['Made Clean', 'amp'], ['Made Crunch', 'amp'], ['Made Bass', 'amp'], ['Made Drive', 'pedal'], ['Made Twin', 'amp', true], ['Made Boost', 'pedal', true]];

function seed(out, data) {
  const library = path.join(out, 'library'), files = path.join(out, 'files');
  // (a copy the program took before, and its memory of what it took: each run begins with these four alone)
  for (const gone of [library, files, path.join(data, 'editor', 'HX Edit NAM'), path.join(data, 'ir-slots.json')])
    fs.rmSync(gone, {recursive: true, force: true});
  fs.mkdirSync(library, {recursive: true});
  fs.mkdirSync(path.join(files, 'folder'), {recursive: true});
  const catalog = {};
  CAPTURES.forEach(([name, gear, full], n) => {
    const data = Buffer.from(nam(n + 1, gear, full)), id = crypto.createHash('sha256').update(data).digest('hex');
    fs.writeFileSync(path.join(library, id + '.nam'), data);
    catalog[id] = {added: '2026-01-01', name, irName: name, gear, source: 'file'};
  });
  fs.writeFileSync(path.join(library, 'catalog.json'), JSON.stringify(catalog));
  // (beside the library, where the editor takes over the recorded guitars of HX Edit Unbound at its first start)
  fs.writeFileSync(path.join(out, 'level-guitars.json'), JSON.stringify({last: 'g1', guitars: GUITARS.map(([id, name, pitch]) => {
    const file = path.join(out, id + '.wav');
    fs.writeFileSync(file, guitar(pitch));
    return {id, name, peak: -15, when: '2026-01-01T12:00:00', file};
  })}));
  fs.writeFileSync(path.join(files, 'Made Import.nam'), nam(11));
  fs.writeFileSync(path.join(files, 'folder', 'Made Folder A.nam'), nam(12));
  fs.writeFileSync(path.join(files, 'folder', 'Made Folder B.nam'), nam(13, 'pedal'));
  fs.writeFileSync(path.join(files, 'Made Cab.wav'), wav(1));
}

module.exports = {seed, nam, wav, CAPTURES, GUITARS};
