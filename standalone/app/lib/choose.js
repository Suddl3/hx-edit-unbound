'use strict';
// The pages' "choose" and "export": the dialogs, and what is picked in them. The paths come from here only (CONTRACT.md 1).
//   tools: {dialog, window, shrink(file) -> the path of a small PNG}
const TEXT = {nam: ['Import NAM files', 'NAM captures', 'nam'], settingsOpen: ['Restore Unbound settings from a file', 'Settings files', 'json'],
              liveJson: ['The .live.json file that came with your firmware', 'Developer files', 'live.json', 'json'],
              importPresets: ['Import presets', 'Preset files', 'hlx'], importSetlist: ['Import a setlist over the loaded one', 'Setlist files', 'hls'],
              importBundle: ['Import a bundle over all setlists', 'Bundle files', 'hlb'], irs: ['Import IRs', 'IR files', 'wav'], irsInto: ['Import IRs to the slot', 'IR files', 'wav'],
              hxInstaller: ['Choose the installer of HX Edit 3.82', 'Installers', 'exe'],
              prefFile: ['The .live.json file that came with your firmware', 'Developer files', 'live.json', 'json'],
              importFavourites: ['Add favourites from files or a backup', 'Favourites or backup files', 'fav', 'hxb', 'json'],
              restoreBackup: ['Restore from a backup', 'Backup files', 'hxb'], extractBackup: ['Extract the files of a backup', 'Backup files', 'hxb']};
const PICTURES = ['png', 'jpg', 'jpeg', 'webp', 'gif', 'bmp'];
const SAVES = {
  settingsSave: {title: 'Back up the Unbound settings', filter: ['Settings files', 'json'], name: () => 'HX Unbound settings'},
  exportPreset: {title: 'Export the preset', filter: ['Preset files', 'hlx'], name: given => saveName(given, 'Preset')},
  exportStored: {title: 'Export the preset', filter: ['Preset files', 'hlx'], name: given => saveName(given, 'Preset')},
  exportSetlist: {title: 'Export the setlist', filter: ['Setlist files', 'hls'], name: given => saveName(given, 'Setlist')},
  exportBundle: {title: 'Export all setlists', filter: ['Bundle files', 'hlb'], name: () => 'Helix setlists'},
  exportFavourite: {title: 'Export the favourite', filter: ['Favourite files', 'fav'], name: given => saveName(given, 'Favourite')},
  exportFavourites: {title: 'Export all favourites into one file', filter: ['Favourites files', 'json'], name: () => 'Helix favourites'},
  backup: {title: 'Back up the whole Floor', filter: ['Backup files', 'hxb'], name: () => `Helix Floor ${today()}`},
};
const OPENS = {
  nam: {properties: ['openFile', 'multiSelections']},
  irs: {properties: ['openFile', 'multiSelections']},
  irsInto: {properties: ['openFile', 'multiSelections']},
  irExport: {properties: ['openDirectory'], title: 'Export the IRs to this folder'},
  exportSeveral: {properties: ['openDirectory'], title: 'Export the presets to this folder'},
  settingsOpen: {properties: ['openFile']},
  prefFolder: {properties: ['openDirectory'], title: 'Choose the folder'},
  prefFile: {properties: ['openFile']},
  hxInstaller: {properties: ['openFile']},
  liveJson: {properties: ['openFile']},
  importPresets: {properties: ['openFile', 'multiSelections']},
  importSetlist: {properties: ['openFile']},
  importBundle: {properties: ['openFile']},
  restoreBackup: {properties: ['openFile']},
  importFavourites: {properties: ['openFile', 'multiSelections']},
  favExport: {properties: ['openDirectory'], title: 'Export the favourites to this folder'},
  extractBackup: {properties: ['openFile']},
  namFolder: {properties: ['openDirectory'], title: 'Import every .nam file in this folder and its subfolders'},
  export: {properties: ['openDirectory'], title: 'Export the capture to this folder'},
  picture: {properties: ['openFile'], title: 'Choose a picture', filters: [{name: 'Pictures', extensions: PICTURES}]},
};

// The day here, as 2026-01-31.
function today() {
  const now = new Date();
  return [now.getFullYear(), now.getMonth() + 1, now.getDate()].map(n => String(n).padStart(2, '0')).join('-');
}

// A name a file can have, or fallback.
function saveName(given, fallback) {
  const name = String(given || '').replace(/[<>:"/\\|?*\x00-\x1f]/g, '_').replace(/[. ]+$/, '_').trim();
  return name || fallback;
}

// {kind, id, paths}, or null: cancelled, or a kind there is not. name: for the file of an export.
async function choose(tools, kind, id, name) {
  const {dialog, window} = tools, save = Object.hasOwn(SAVES, kind) && SAVES[kind];
  if (save) {
    const [words, extension] = save.filter;
    const found = await dialog.showSaveDialog(window, {title: save.title, defaultPath: `${save.name(name)}.${extension}`,
                                                       filters: [{name: words, extensions: [extension]}]});
    return found.canceled || !found.filePath ? null : {kind, id: null, paths: [found.filePath]};
  }
  if (!Object.hasOwn(OPENS, kind)) return null;
  const options = {...OPENS[kind]};
  if (TEXT[kind]) {
    const [title, words, ...extensions] = TEXT[kind];
    Object.assign(options, {title, filters: [{name: words, extensions}]});
  }
  const found = await dialog.showOpenDialog(window, options);
  if (found.canceled || !found.filePaths.length) return null;
  const paths = kind === 'picture' ? [await tools.shrink(found.filePaths[0])] : found.filePaths;
  if (kind === 'extractBackup') {                         // (and where to: a new folder is made in this one)
    const folder = await dialog.showOpenDialog(window, {title: 'Extract into this folder', properties: ['openDirectory']});
    if (folder.canceled || !folder.filePaths.length) return null;
    paths.push(folder.filePaths[0]);
  }
  return {kind, id: id || null, paths};
}

// A question of the host's: {id, button}, the number of the button; its cancel button when the box is closed.
async function ask(tools, question) {
  const {id, title, text, detail, buttons, cancel} = question;
  const found = await tools.dialog.showMessageBox(tools.window, {
    type: 'question', title: String(title), message: String(text), detail: String(detail || ''), buttons: buttons.map(String),
    cancelId: cancel, defaultId: cancel, noLink: true});
  return {id, button: found.response};
}

module.exports = {ask, choose, saveName};
