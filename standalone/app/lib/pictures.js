'use strict';
// The addresses the pages load from: https://<name>.focus.example/<file>, each name a folder on this PC. The same names as
// focus_view.py HOSTS, so the pages and the catalog's picture addresses need no change.
const fs = require('node:fs/promises');
const path = require('node:path');
const {say} = require('./words.js');

const DOMAIN = '.focus.example';
const TYPES = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.json': 'application/json', '.css': 'text/css',
               '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp', '.svg': 'image/svg+xml'};

// What the pages load of src/: no other file of it has an address.
const PAGE_FILES = ['focus_view.html', 'workbench.html', 'amp_rule.js', 'amp_send.js', 'context_menu.js', 'engine_badge.js',
                   'floor_packs.js', 'floor_settings.js', 'generic_pictures.js', 'metronome.js', 'pane_controls.js', 'panel_keys.js',
                   'said_words.js', 'snapshot_amps.js', 'workbench_layout.js'];

const inside = (folder, file) => { const way = path.relative(folder, file); return !!way && !way.startsWith('..') && !path.isAbsolute(way); };

const folderOf = found => found && found.folder || found;

// The file an address stands for, or null: another host, or outside its folder. folders: Map name -> folder, or {folder, only: [the files
// right in it that are served]}.
function fileFor(address, folders) {
  let url, tail;
  try { url = new URL(address); tail = decodeURIComponent(url.pathname).replace(/^\/+/, ''); } catch (_) { return null; }
  if (url.protocol !== 'https:' || url.port || !url.hostname.endsWith(DOMAIN)) return null;
  const found = folders.get(url.hostname.slice(0, -DOMAIN.length)), folder = folderOf(found);
  if (!folder || !tail || /[\0:]/.test(tail)) return null;
  const file = path.resolve(folder, tail);
  if (found.only && !found.only.includes(tail)) return null;
  return inside(path.resolve(folder), file) ? file : null;
}

// {type, data} of an address, or null. A link in the folder that leads out of it is not followed.
async function read(address, folders) {
  const file = fileFor(address, folders);
  if (!file) return null;
  try {
    const folder = folderOf(folders.get(new URL(address).hostname.slice(0, -DOMAIN.length)));
    if (!inside(await fs.realpath(folder), await fs.realpath(file))) return null;
    const type = TYPES[path.extname(file).toLowerCase()] || 'application/octet-stream', data = await fs.readFile(file);
    return {type, data: type.startsWith('text/') ? Buffer.from(say(data.toString('utf8'))) : data};    // (the pages' words: words.js)
  } catch (_) { return null; }
}

module.exports = {DOMAIN, PAGE_FILES, fileFor, read};
