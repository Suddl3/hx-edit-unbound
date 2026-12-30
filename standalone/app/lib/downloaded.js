'use strict';
// HX Edit's installer among the user's downloads, for the first page: found by its name and size alone, only at the top of that one folder.
// Whether it is the real one the host says once the player takes it.
const fs = require('node:fs/promises');
const path = require('node:path');

const UNFINISHED = ['.crdownload', '.part', '.partial', '.download', '.aria2', '.!ut'];      // what programs put after a name they still write to
const letters = name => name.toLowerCase().replace(/[^a-z0-9]/g, '');

// Whether this is the name of a known installer, or of its second download: "... (1).exe", with other signs for the spaces.
function named(name, known) {
  if (path.extname(name).toLowerCase() !== '.exe') return false;
  const stem = letters(name.slice(0, -4)), wanted = letters(known.slice(0, -4));
  return stem.startsWith(wanted) && /^\d*$/.test(stem.slice(wanted.length));
}

// look(folder, installers): the whole path of the newest one that is all there, or ''. installers: [{name, size}]. A file counts from the
// second look on at which nothing about it has changed.
function finder(files = fs) {
  let before = new Map();
  return async function look(folder, installers) {
    let names;
    try { names = (await files.readdir(folder, {withFileTypes: true})).filter(each => each.isFile()).map(each => each.name); } catch (_) { names = []; }
    const all = new Set(names.map(name => name.toLowerCase())), now = new Map(), found = [];
    for (const name of names) {
      const known = installers.filter(each => named(name, each.name));
      if (!known.length || UNFINISHED.some(end => all.has(name.toLowerCase() + end))) continue;
      let about;
      try { about = await files.stat(path.join(folder, name)); } catch (_) { continue; }      // (gone meanwhile)
      if (!known.some(each => each.size === about.size)) continue;
      const mark = about.size + ' ' + about.mtimeMs;
      now.set(name, mark);
      if (before.get(name) === mark) found.push([about.mtimeMs, path.join(folder, name)]);
    }
    before = now;
    return found.sort((a, b) => b[0] - a[0]).map(each => each[1])[0] || '';
  };
}

module.exports = {finder, named};
