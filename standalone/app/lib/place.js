'use strict';
// Where the window was: kept in a small file, and given back only where it can be seen and taken hold of.
const fs = require('node:fs');

const SIZE = {width: 1600, height: 900}, LEAST = {width: 900, height: 600};
const GRIP = {width: 120, height: 24};                    // this much of the title bar has to be on a screen

const whole = value => Number.isFinite(value) && Math.abs(value) < 1e6;
const between = (value, low, high) => Math.max(low, Math.min(high, value));

// {x, y, width, height, maximized} for a new window. kept: what was saved, or anything else; areas: each screen's work area
// ({x, y, width, height}), the main screen's first.
function placeFor(kept, areas) {
  const known = kept && ['x', 'y', 'width', 'height'].every(key => whole(kept[key]));
  const seen = known && areas.find(a => {
    const wide = Math.min(kept.x + kept.width, a.x + a.width) - Math.max(kept.x, a.x);
    return wide >= GRIP.width && kept.y >= a.y - 8 && kept.y + GRIP.height <= a.y + a.height;   // (a window may start a little above)
  });
  const area = seen || areas[0], fit = side => Math.round(between(known ? kept[side] : SIZE[side], LEAST[side], Math.max(LEAST[side], area[side])));
  const width = fit('width'), height = fit('height');
  const at = seen ? {x: Math.round(kept.x), y: Math.round(kept.y)}
                  : {x: Math.round(area.x + Math.max(0, area.width - width) / 2), y: Math.round(area.y + Math.max(0, area.height - height) / 2)};
  return {...at, width, height, maximized: !!(known && kept.maximized === true)};
}

// A window of its own beside the editor's (TONE3000 popped out): in the middle of the editor's screen, and no larger than it.
function inside(area, {width, height}) {
  const fit = {width: Math.min(width, area.width), height: Math.min(height, area.height)};
  return {x: Math.round(area.x + (area.width - fit.width) / 2), y: Math.round(area.y + (area.height - fit.height) / 2), ...fit};
}

function read(file) {
  try { return JSON.parse(fs.readFileSync(file, 'utf8')); } catch (_) { return null; }
}

function write(file, place) {
  try { fs.writeFileSync(file + '.part', JSON.stringify(place)); fs.renameSync(file + '.part', file); } catch (_) { /* the next close */ }
}

module.exports = {inside, placeFor, read, write, LEAST};
