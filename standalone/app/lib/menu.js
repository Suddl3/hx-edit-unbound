'use strict';
// The menu bar: HX Edit's own names and keys for what works here. A new entry is one line in ENTRIES.
//   key     Electron's accelerator. The menu only shows it: the pages take the keys (preload.js), so none is taken from a text field
//   pages   the pages that do this key themselves; the menu then presses it for them
//   window  the window does this key itself (lib/keys.js)
//   on      (of nowOf's fields, and of main.js: guide, and running and stopped, a file job and a restore, as the host tells)
//           whether it can be chosen now; without it: while a preset is there
//   systems the systems (process.platform) that have it; without it: all
const preset = now => now.preset, always = () => true;
// (on the command page the chain is not seen: nothing of it is changed there)
const chain = now => now.preset && now.front !== 'command', block = now => chain(now) && now.block;
const any = now => chain(now) && !!now.selected;               // (also an input, an output, the split or the mixer)
const workbench = now => now.preset && now.front === 'workbench';
const ENTRIES = [
  ['&File', [
    {id: 'save', label: '&Save Preset', key: 'Ctrl+S', pages: ['workbench', 'command']},
    {id: 'saveAs', label: 'S&ave Preset As...', key: 'Ctrl+Shift+S'},
    null,
    {id: 'importPresets', label: '&Import Presets...', key: 'Ctrl+I'},
    {id: 'exportPreset', label: '&Export Preset...', key: 'Ctrl+E'},
    {id: 'importSetlist', label: 'I&mport Setlist...', key: 'Ctrl+Alt+I'},
    {id: 'exportSetlist', label: 'E&xport Setlist...', key: 'Ctrl+Alt+E'},
    {id: 'importBundle', label: 'Import Bun&dle...', key: 'Ctrl+Shift+I'},
    {id: 'exportBundle', label: 'Export B&undle...', key: 'Ctrl+Shift+E'},
    null,
    {id: 'backup', label: '&Create Backup...'},
    {id: 'extractBackup', label: 'Ex&tract Files From Backup...', on: always},
    {id: 'restoreBackup', label: '&Restore From Backup...'},
    {id: 'restoreContinue', label: 'Co&ntinue the Stopped Restore...', on: now => now.preset && now.stopped && !now.running},
    {id: 'filesStop', label: 'St&op the Running File Job', on: now => now.running},
    null,
    {id: 'preferences', label: '&Preferences...', key: 'Alt+Enter', window: true, on: always},
    {id: 'shortcuts', label: 'Create S&hortcuts...', window: true, on: always, systems: ['win32', 'linux']},
    {id: 'quit', label: '&Quit', key: 'Ctrl+Q', window: true, on: always},
  ]],
  ['&Edit', [
    {id: 'undo', label: '&Undo', key: 'Ctrl+Z', pages: ['workbench', 'focus', 'command'], on: now => now.preset && now.undo},
    {id: 'redo', label: '&Redo', key: 'Ctrl+Shift+Z', pages: ['workbench', 'focus', 'command'], on: now => now.preset && now.redo},
    null,
    {id: 'cut', label: 'Cu&t Block', key: 'Ctrl+X', on: block},
    {id: 'copy', label: '&Copy Block', key: 'Ctrl+C', on: any},
    {id: 'paste', label: '&Paste Block', key: 'Ctrl+V', on: chain},
    {id: 'pasteBefore', label: 'Paste &Before', on: chain},
    {id: 'pasteAfter', label: 'Paste &After', on: chain},
    {id: 'selectAll', label: '&Select All', key: 'Ctrl+A', pages: ['workbench'], on: workbench},
    {id: 'clear', label: 'C&lear Block', key: 'Delete', pages: ['workbench'], on: block},
    {id: 'resetBlock', label: 'Reset Block &Values', on: block},
    {id: 'userDefault', label: 'Set User &Default', on: block},
    {id: 'factoryDefault', label: 'Restore &Factory Default', on: block},
    {id: 'clearAll', label: 'Cl&ear All Blocks', on: chain},
    {id: 'clearAssignments', label: 'Clear All Ass&ignments', on: chain},
    null,
    {id: 'rename', label: 'Re&name Preset', key: 'F2', pages: ['workbench'], on: workbench},
  ]],
  ['&Snapshots', [
    {id: 'copySnapshot', label: '&Copy Snapshot', key: 'Ctrl+Shift+C'},
    {id: 'pasteSnapshot', label: '&Paste Snapshot', key: 'Ctrl+Shift+V'},
    {id: 'renameSnapshot', label: '&Rename Snapshot', key: 'Ctrl+Shift+R', on: workbench},
    null,
  ]],
  ['&Window', [
    {id: 'presets', label: 'Preset &List...', key: 'Ctrl+Shift+L'},
    {id: 'renameSetlist', label: 'Rename &Setlist...'},
    {id: 'favourites', label: 'F&avourites and IR Names', key: 'Ctrl+Shift+F', window: true},
    null,
    {id: 'workbench', label: '&Workbench', on: now => now.front !== 'workbench'},
    {id: 'focus', label: '&Focus Mode', on: workbench},
    {id: 'command', label: '&Command Center', key: 'Ctrl+Shift+M', window: true},
    {id: 'geq', label: 'Global &EQ', key: 'Ctrl+Shift+G', window: true},
    null,
    {id: 'fullscreen', label: 'F&ull Screen', key: 'F11', window: true, on: always},
  ]],
  ['&Help', [{id: 'help', label: '&Help...', key: 'F1', window: true, on: always}, {id: 'guide', label: 'HX Edit\'s &Guide', window: true, on: now => now.guide}, {id: 'logs', label: 'Open &Log Folder', window: true, on: always},
             {id: 'usb', label: 'Access to the &Floor...', window: true, on: always, systems: ['linux']},
             null, {id: 'updates', label: 'Check for &Updates...', window: true, on: always}, {id: 'releaseNotes', label: '&Release Notes', window: true, on: always},
             {id: 'about', label: '&About HX Unbound...', window: true, on: always}]],
];
const SNAPSHOTS = 8;
const snapshotId = n => 'snapshot' + n;
const snapshotKey = n => 'Ctrl+' + (n + 1);
const all = ENTRIES.flatMap(([, entries]) => entries.filter(Boolean));

// What the menu needs of a page's state. front: the page shown.
function nowOf(state, front) {
  const {preset: there, selected, snapshots, snapshot, undo, redo} = state || {};
  return {front, preset: !!there, block: !!selected && /^block\d+$/.test(selected.id), selected: selected || null, undo: undo !== false, redo: redo !== false,
          snapshots: there && Array.isArray(snapshots) ? snapshots.slice(0, SNAPSHOTS).map(name => String(name || '')) : [], snapshot};
}

// On a Mac the menu itself takes the keys the pages leave, so it has only those with Command; the rest the pages and the window do.
const MAC_KEYS = {preferences: 'Cmd+,', fullscreen: 'Ctrl+Cmd+F'};
const keyFor = (id, key, platform) => platform !== 'darwin' ? key : MAC_KEYS[id] || (/^Ctrl\+/.test(key || '') ? key.replace('Ctrl', 'Cmd') : undefined);
// ... and these also belong to a text being typed (main.js), whatever is selected on the page
const TEXT = {undo: 'undo', redo: 'redo', cut: 'cut', copy: 'copy', paste: 'paste', selectAll: 'selectAll'};
const can = (entry, now) => !!(entry.on || preset)(now);
const canChoose = (entry, now, platform) => can(entry, now) || platform === 'darwin' && Object.hasOwn(TEXT, entry.id);
const has = platform => entry => entry === null || !entry.systems || entry.systems.includes(platform);
const IN_MAC_MENU = ['about', 'preferences', 'quit'];       // in the program's own menu there, not in ours

// For Menu.buildFromTemplate. click(id) is called for a chosen entry. platform: as process.platform.
function template(now, click, platform = process.platform) {
  const mac = platform === 'darwin';
  const item = entry => entry === null ? {type: 'separator'} :
    {id: entry.id, label: entry.label, accelerator: keyFor(entry.id, entry.key, platform), registerAccelerator: false, enabled: canChoose(entry, now, platform), click: () => click(entry.id)};
  const own = id => item(all.find(entry => entry.id === id));
  const bar = ENTRIES.map(([label, entries]) => ({label, submenu: [...entries.filter(has(platform)).filter(entry => !(mac && entry && IN_MAC_MENU.includes(entry.id))).map(item), ...(label === '&Snapshots' ? now.snapshots.map((name, n) => (
    {id: snapshotId(n), label: `&${n + 1}: ${name.replace(/&/g, '&&')}`, type: 'checkbox', checked: n === now.snapshot,
     accelerator: keyFor(snapshotId(n), snapshotKey(n), platform), registerAccelerator: false, click: () => click(snapshotId(n))})) : [])]}));
  const line = {type: 'separator'};
  if (mac) bar.find(each => each.label === '&Window').submenu.push(line, {role: 'minimize'});
  return mac ? [{label: 'HX Unbound', submenu: [own('about'), line, own('preferences'), line, {role: 'hide'}, {role: 'hideOthers'}, {role: 'unhide'}, line, own('quit')]}, ...bar] : bar;
}

// Whether an entry can be chosen for the page now: on a Mac those of TEXT are never grey.
const possible = (id, now) => { const entry = all.find(e => e.id === id); return !entry || can(entry, now); };

// Puts a new state into a menu that is there; false: its words are others now, it has to be made again.
function refresh(menu, before, now, platform = process.platform) {
  if (!menu || JSON.stringify(before.snapshots) !== JSON.stringify(now.snapshots)) return false;
  for (const entry of all.filter(has(platform))) menu.getMenuItemById(entry.id).enabled = canChoose(entry, now, platform);
  now.snapshots.forEach((_, n) => { menu.getMenuItemById(snapshotId(n)).checked = n === now.snapshot; });
  return true;
}

// The keys preload.js takes on a page: [{id, key, shift, alt}], each with Ctrl. Not those the page or the window does itself.
// On a Mac each with Command. (Its delete key is the backspace: the page clears with both.)
function shortcuts(page) {
  const own = all.filter(entry => entry.key && !entry.window && !(entry.pages || []).includes(page) && !(page === 'command' && [block, chain, any].includes(entry.on)) &&
    !(page !== 'workbench' && entry.on === workbench) && /^Ctrl\+/.test(entry.key));
  const extra = page === 'workbench' ? [{id: 'rename', key: 'Ctrl+R'}] : [];
  return [...own, ...extra, ...Array.from({length: SNAPSHOTS}, (_, n) => ({id: snapshotId(n), key: snapshotKey(n)}))]
    .map(({id, key}) => ({id, key: key.split('+').pop().toLowerCase(), shift: key.includes('Shift+'), alt: key.includes('Alt+')}));
}

// The key a menu entry presses for the page, as webContents.sendInputEvent takes it; null: the entry is done here.
function pressed(id, page) {
  const entry = all.find(e => e.id === id);
  if (!entry || !entry.pages || !entry.pages.includes(page)) return null;
  const parts = entry.key.split('+');
  return {keyCode: parts.pop(), modifiers: parts.map(part => part === 'Ctrl' ? 'control' : 'shift')};
}

// Whether a page's own menu (src/context_menu.js) may ask for this entry of the menu bar.
const SHARED = ['cut', 'copy', 'paste', 'pasteBefore', 'pasteAfter', 'resetBlock', 'clearAll', 'copySnapshot', 'pasteSnapshot', 'presets', 'favourites', 'saveAs', 'importPresets', 'exportPreset', 'tap'];
const shared = id => SHARED.includes(id);

module.exports = {TEXT, possible, shared, ENTRIES, nowOf, template, refresh, shortcuts, pressed};
