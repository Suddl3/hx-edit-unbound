'use strict';
// A preset, an IR or a favourite dragged out of the window into a folder. A drag needs a real file when it starts and only the
// host can make one, so it is asked for when the pointer rests on the row's grip or presses it ("make") and handed to Windows when the grip
// is dragged ("go"). The files are those of the exports, under their names, in a folder of our own; a page names no path.
//   root           that folder
//   saveName       the export dialog's own name for a file (lib/choose.js)
//   chosen(value)  asks the host for the files ("chosen", CONTRACT.md 2); it answers `dragMade` with the id
//   icon(file)     a promise of the picture under the pointer
//   start(contents, item)  Electron's startDrag
//   say(page, text)
const fs = require('node:fs');
const path = require('node:path');

const AGAIN = 10000;                                        // ms for which the same files are not made anew
const NOT_READY = 'The file is not ready yet. Drag it again in a moment.';
const MOST = {preset: 128, ir: 128, fav: 128};
const PREFIX = 'out-';

function request(value) {
  const list = value && Object.hasOwn(MOST, value.what) && value.items;
  return Array.isArray(list) && list.length && list.length <= MOST[value.what] ? {what: value.what, items: list, name: String(value.name || '')} : null;
}

function dragOut({root, saveName, chosen, icon, start, say}) {
  let now = null, count = 0, taken = null;                  // now: {id, key, folder, at, item: null while the host makes it}
  const remove = folder => { try { fs.rmSync(folder, {recursive: true, force: true}); } catch (_) { /* in use: at the next start */ } };
  // (all but the one last dragged: Explorer may still be copying from it)
  const tidy = () => {
    let names = [];
    try { names = fs.readdirSync(root); } catch (_) { return; }
    for (const name of names) if (name.startsWith(PREFIX) && path.join(root, name) !== taken) remove(path.join(root, name));
  };

  function make(asked) {
    const key = JSON.stringify(asked);
    if (now && now.key === key && Date.now() - now.at < AGAIN) return;
    tidy();
    const id = `drag:${++count}`, folder = path.join(root, PREFIX + count), {what, items, name} = asked;
    fs.mkdirSync(folder, {recursive: true});
    // (one preset or favourite: the name its save dialog offers; else a folder, in which the export names each)
    const one = items.length === 1 && what !== 'ir';
    const target = one ? path.join(folder, what === 'preset' ? `${saveName(name, 'Preset')}.hlx` : `${saveName(name, 'Favourite')}.fav`) : folder;
    now = {id, key, folder, at: Date.now(), item: null};
    chosen({kind: {preset: 'dragPreset', ir: 'dragIr', fav: 'dragFav'}[what], id, paths: [target],
            [{preset: 'places', ir: 'slots', fav: 'picked'}[what]]: items});
  }

  return {
    // a page's {do: "make" | "go", what, items, name}
    take(page, contents, value) {
      const asked = request(value);
      if (!asked) return;
      if (value.do === 'make') make(asked);
      else if (value.do !== 'go') return;
      else if (now && now.key === JSON.stringify(asked) && now.item) {
        taken = now.folder;
        start(contents, now.item);
      } else {
        make(asked);
        say(page, NOT_READY);
      }
    },
    // the host's `dragMade`: what is in the folder by now is what it could make (nothing: it has said why)
    async made(id) {
      const mine = now;
      if (!mine || mine.id !== id || mine.item) return;
      let files = [];
      try { files = fs.readdirSync(mine.folder).filter(name => !name.endsWith('.part')).sort().map(name => path.join(mine.folder, name)); } catch (_) { /* gone */ }
      if (!files.length) { now = null; return; }
      const picture = await icon(files[0]);
      if (now === mine) mine.item = {file: files[0], files, icon: picture};
    },
    // what the files were made from is another by now
    forget() { now = null; },
    // a file of ours dropped back onto the window
    own(file) {
      const inside = path.relative(root, path.resolve(String(file)));
      return !!inside && !inside.startsWith('..') && !path.isAbsolute(inside);
    },
    clear() { now = null; taken = null; remove(root); },
  };
}

module.exports = {NOT_READY, dragOut};
