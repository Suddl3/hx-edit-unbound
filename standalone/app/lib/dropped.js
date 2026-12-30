'use strict';
// Files dropped on a page: what they are asked for as (CONTRACT.md 1, "chosen"). The paths are Electron's own of the files dropped.
const fs = require('fs');
const path = require('path');

const MOST = 2000;                                         // (as many .nam files as the host takes at once)
// (.pgp, a POD Go's preset, is the host's to refuse in words)
const KINDS = {'.nam': 'nam', '.hlx': 'importPresets', '.pgp': 'importPresets', '.wav': 'irs', '.fav': 'importFavourites'};
const LEFT = 'It takes NAM captures (.nam, or folders of them), presets (.hlx), IRs (.wav) and favourites (.fav).';

// -> {chosen: [{kind, id, paths}], left: how many are nothing of these}
function sort(paths) {
  const files = Object.fromEntries(Object.values(KINDS).map(kind => [kind, []])), folders = [];
  let left = 0;
  for (const at of paths) {
    let found = null;
    try { found = path.isAbsolute(at) ? fs.statSync(at) : null; } catch (_) { /* gone, or not to be read */ }
    if (found && found.isDirectory()) folders.push(at);
    else if (found && found.isFile() && Object.hasOwn(KINDS, path.extname(at).toLowerCase())) files[KINDS[path.extname(at).toLowerCase()]].push(at);
    else left++;
  }
  return {chosen: [...Object.entries(files).filter(([, all]) => all.length).map(([kind, all]) => ({kind, id: null, paths: all})),
                   ...folders.map(at => ({kind: 'namFolder', id: null, paths: [at]}))], left};
}

const good = paths => Array.isArray(paths) && paths.length > 0 && paths.every(at => typeof at === 'string');
const tooMany = paths => paths.length > MOST ? `${paths.length} files were dropped, and nothing was taken: at most ${MOST} at once.` : '';

module.exports = {LEFT, MOST, good, sort, tooMany};
