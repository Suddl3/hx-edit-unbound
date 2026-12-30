'use strict';
// The window: the Workbench and Focus Mode, one shown at a time, between the pages and the host process (CONTRACT.md).
//   HXU_HOST        the host's command as a JSON list; without it the made-up host of stub/ (the packaged program has its
//                   own: lib/packaged.js)
//   HXU_OFFSCREEN   tests: the window is shown off the screen and never made active, and no dialog opens unless a test
//                   puts its own answers into app.dialogs
//   HXU_SCREEN      with it: 1024x768, the made-up screen that window has to fit (1920x1080)
// The host is given HXU_DATA, the folder where the standalone editor keeps its own files.
const {app, BaseWindow, WebContentsView, Menu, ipcMain, nativeImage, nativeTheme, screen, session, dialog, shell, clipboard, webContents: allContents} = require('electron');
const os = require('node:os');
const path = require('node:path');
const {startHost} = require('./lib/host.js');
const {packagedHost} = require('./lib/packaged.js');
const {DOMAIN, PAGE_FILES, read} = require('./lib/pictures.js');
const place = require('./lib/place.js');
const dropped = require('./lib/dropped.js');
const {supervise} = require('./lib/supervise.js');
const {ask, choose, saveName} = require('./lib/choose.js');
const {dragOut} = require('./lib/dragout.js');
const {shrinker} = require('./lib/picture.js');
const {panel} = require('./lib/panel.js');
const {fetching: makeFetching} = require('./lib/fetching.js');
const {keyAction, about, help} = require('./lib/keys.js');
const shortcuts = require('./lib/shortcuts.js');
const usbAccess = require('./lib/usbaccess.js');
const {STORE} = require('./lib/usbdriver.js');
const {SYSTEM, FOR_PRELOAD, FONT_CSS} = require('./lib/system.js');
const menus = require('./lib/menu.js');
const {sheet: makeSheet} = require('./lib/sheet.js');
const {prefs: makePrefs} = require('./lib/prefs.js');
const {first: makeFirst} = require('./lib/first.js');
const {toneSite, isTone} = require('./lib/tone.js');
const updates = require('./lib/updates.js');
const {say, sayAll} = require('./lib/words.js');
const titles = require('./lib/title.js');
const {logFile} = require('./lib/logfile.js');
const {closing: atClose} = require('./lib/closing.js');

const SRC = path.join(__dirname, '..', '..', 'src');
const PAGES = {workbench: 'workbench.html', focus: 'focus_view.html', command: 'command.html'};
const HOSTS = {command: 'pages'};                         // the folder of a page that is not one of src/
const LONGEST = 4096;                                     // a page's message, as under WebView2
const OFFSCREEN = !!process.env.HXU_OFFSCREEN;
const MAC = SYSTEM === 'darwin';                          // (its menu is the program's, not the window's; its keys are Command's)
const folders = new Map([['app', {folder: SRC, only: PAGE_FILES}], ['pages', path.join(__dirname, 'pages')], ['captures', path.join(SRC, 'nam_capture_icons')], ['scenes', path.join(SRC, 'focus_backgrounds', 'backgrounds')]]);
const address = page => `https://${HOSTS[page] || 'app'}${DOMAIN}/${PAGES[page]}`;
app.problems = [];                                        // what went wrong since the start, in the pages and the host (the tests read it)
const logFolder = () => app.getPath('userData'), logs = logFile(logFolder);
const log = (who, text) => { app.problems.push(`[${who}] ${text}`); process.stderr.write(`[${who}] ${text}\n`); logs.write(`[${who}] ${text}`); };
process.on('uncaughtExceptionMonitor', error => log('app', String(error && error.stack || error)));

// (a dialog would stand in a test's way for ever: there it must be answered by the test)
const noDialog = async () => { throw new Error('a dialog that no test answers'); };
app.dialogs = OFFSCREEN ? {showOpenDialog: noDialog, showSaveDialog: noDialog, showMessageBox: noDialog} : dialog;

if (OFFSCREEN) app.commandLine.appendSwitch('disable-features', 'CalculateNativeWinOcclusion');   // (else nothing is drawn there)

let window = null, host = null, front = 'workbench', status = null, fetching = null, choosing = false, closing = false;
let told = '';                                            // what the present host said is wrong
let unsaved = null, names = {preset: '', setlist: ''}; // from the latest state: the question at a close (lib/closing.js), and for an export's file
const NO_FILES = {running: false, stopped: false};
let away = true;                                           // the Floor was not there since tellStopped was last asked
let files = NO_FILES;                                      // a file job that runs, and a restore that was stopped (the host's `files`)
let work = null, ended = false;                           // what runs that must not be cut off (the host's `work`); the host has ended, the window may
let state = null, menuNow = null, menu = null, sheet = null, prefs = null, first = null;     // the latest state, what the menu bar was made from, our own windows
const views = new Map();                                  // page -> {view, ready}
let levels = null;                                        // the Workbench's last `levels` open, while that page is open
let guide = '';                                           // HX Edit's own guide on this PC, as the host found it
let tab = 'command';                                      // what the command page is to show
app.outside = url => shell.openExternal(url);             // (the tests put their own here)
app.openFolder = folder => shell.openPath(folder);        // (here too)
// A drag out of the window (lib/dragout.js). Off the screen none is started: it would wait for a mouse.
app.startDrag = OFFSCREEN ? () => {} : (contents, item) => contents.startDrag(item);
let dragged = null;                                        // (made at the start: it needs the data folder)
const PLAIN = () => nativeImage.createFromBitmap(Buffer.alloc(32 * 32 * 4, 0x90), {width: 32, height: 32});
const dragIcon = file => app.getFileIcon(file).then(found => (found.isEmpty() ? PLAIN() : found), PLAIN);
// The pages are told while it lasts, so that none offers to take in what is being taken out.
function startDrag(contents, item) {
  const all = [...views.values(), sheet].map(each => each.view.webContents);
  for (const each of all) each.send('dragging', true);
  try { app.startDrag(contents, item); } catch (error) { log('app', 'drag: ' + error.message); }
  for (const each of all) each.send('dragging', false);
}
// TONE3000's site over the Workbench. Closed from the site itself: the page and the host are told.
const tone = toneSite({WebContentsView, session, log: text => log('app', text),
                       add: view => { for (const each of [view, ...above()]) window.contentView.addChildView(each); },   // (the last is on top)
                       remove: view => { if (!window.isDestroyed()) window.contentView.removeChildView(view); },
                       scale: () => screen.getDisplayMatching(window.getBounds()).scaleFactor,
                       window: toneWindow, popped: on => post('workbench', {type: 'session', kind: 'presentation', data: {mode: on ? 'floating' : 'embedded'}}),
                       closed: siteClosed});
app.tone = tone;                                          // (the tests look at it)
function siteClosed(left) {
  if (!tone.view) return;
  tone.close();
  // (told of a site that ended within 2.5 s of asking for it, the page asks for it again: one who has just come and left would be on it again)
  if (left) views.get('workbench').view.webContents.executeJavaScript('toolAskedAt = 0; toolClosed()').catch(() => {});
  else post('workbench', {type: 'toolClosed'});
  host.send({type: 'action', page: 'workbench', name: 'toolClose', value: null});
}

// TONE3000 popped out. Closing it only docks the site again.
function toneWindow({close, resize}) {
  const at = place.inside(screen.getDisplayMatching(window.getBounds()).workArea, {width: 1100, height: 800});
  const own = new BaseWindow({...at, minWidth: 600, minHeight: 400, show: false, title: 'TONE3000', backgroundColor: '#000000',
                              ...(OFFSCREEN ? {x: -8000, y: 900, focusable: false, skipTaskbar: true} : {})});
  if (!MAC) own.setMenu(null);
  own.on('close', event => { event.preventDefault(); close(); });
  own.on('resize', resize);
  if (OFFSCREEN) own.showInactive();
  else own.show();
  return {
    add: view => own.contentView.addChildView(view), remove: view => own.contentView.removeChildView(view),
    size: () => { const {width, height} = own.getContentBounds(); return {width, height}; },
    // (restore only a minimized one: it would take a maximized window back to its size)
    focus: () => { if (own.isMinimized()) own.restore(); if (!OFFSCREEN) own.focus(); },
    destroy: () => own.destroy(),
  };
}

function post(page, message) {
  const at = views.get(page);
  if (at && at.ready) at.view.webContents.send('page', JSON.stringify(message));
}

const above = () => [sheet.view, prefs.view, first.view, fetching.view, status.view];   // what lies over the pages
const covered = () => sheet.open || prefs.open || first.open;
const STARTING = 'Starting\u2026', GONE = 'The editor lost its connection to the Floor. It connects again by itself.';

function layOut() {
  const {width, height} = window.contentView.getBounds();
  for (const {view} of [sheet, prefs, first]) view.setBounds({x: 0, y: 0, width, height});
  for (const {view} of views.values()) view.setBounds({x: 0, y: 0, width, height});
  fetching.layOut({width, height});
  status.layOut({width, height});
}

// What the window keeps of a state: whether closing should ask, and the names for an export.
function watch(now) {
  // (another preset, or a save: the files made for a drag may not be the Floor's any more)
  const loaded = one => one && one.preset ? `${one.preset.setlist}/${one.preset.number}/${one.preset.name}/${one.changed}` : '';
  if (loaded(state) !== loaded(now)) dragged.forget();
  if (now.preset && JSON.stringify(state && state.preset) !== JSON.stringify(now.preset)) sheet.loaded(now.preset);
  state = now;
  drawMenu();
  unsaved = atClose(state);
  const {preset, setlists} = state;
  names = {preset: preset ? preset.name : '', setlist: preset && setlists ? setlists.names[preset.setlist] : ''};
  if (preset && !told) status.say('');
  if (preset) tellStopped();
}

// Said once each time the Floor is there, at the start too: a restore that was stopped can go on. (A job that runs still may be that one.)
const STOPPED = 'A restore was stopped before its end, so the Floor has only a part of the backup. To go on: File > Continue the Stopped Restore.';
function tellStopped() {
  if (!away || files.running) return;
  away = false;
  if (files.stopped) for (const page of views.keys()) post(page, {type: 'notice', text: STOPPED});
}

function show(page) {
  front = page;
  if (!views.has(page)) open(page);
  for (const [name, {view}] of views) {
    view.setVisible(name === page);
    post(name, {type: 'shown', shown: name === page});
  }
  tone.shown(page === 'workbench');
  if (!OFFSCREEN) views.get(page).view.webContents.focus();
  drawMenu();
}

// ---- the menu bar (lib/menu.js)
function drawMenu() {
  const now = {...menus.nowOf(state, front), guide: !!guide, ...files}, before = menuNow;
  if (before && JSON.stringify(before) === JSON.stringify(now)) return;
  menuNow = now;
  if (menus.refresh(menu, before, now, SYSTEM)) return;
  app.menu = menu = Menu.buildFromTemplate(menus.template(now, id => (MAC ? chosenOnMac(id) : chosen(id)), SYSTEM));     // (app.menu: the tests read it)
  if (MAC) Menu.setApplicationMenu(menu);
  else window.setMenu(menu);                              // (the content gets its new height a moment later)
}

// A Mac's menu has the keys a page leaves: where a text is being typed, copy and the like are the text's.
const TYPING = `(() => { let at = document.activeElement; while (at && at.shadowRoot && at.shadowRoot.activeElement) at = at.shadowRoot.activeElement;
  return !!at && (at.isContentEditable || at.tagName === 'TEXTAREA' || at.tagName === 'INPUT' && !['range', 'checkbox', 'radio', 'button', 'submit', 'color', 'file'].includes(at.type)); })()`;
app.typingIn = () => allContents.getFocusedWebContents();   // (the tests put their own here: off the screen nothing has the focus)
async function chosenOnMac(id) {
  const at = Object.hasOwn(menus.TEXT, id) && app.typingIn();
  if (at && await at.executeJavaScript(TYPING).catch(() => false)) at[menus.TEXT[id]]();
  else if (menus.possible(id, menuNow)) chosen(id);
}

const toHost = (name, value) => host.send({type: 'action', page: 'workbench', name, value});
const file = (kind, name) => () => pick('workbench', kind, null, name && names[name]);
const DONE = {
  importPresets: file('importPresets'), exportPreset: file('exportPreset', 'preset'), importSetlist: file('importSetlist'),
  exportSetlist: file('exportSetlist', 'setlist'), importBundle: file('importBundle'), exportBundle: file('exportBundle'), backup: file('backup'), extractBackup: file('extractBackup'), restoreBackup: file('restoreBackup'),
  restoreContinue: () => toHost('restoreContinue', null), filesStop: () => toHost('filesStop', null),
  save: () => toHost('save', null),
  saveAs: () => openSheet('saveAs'),
  presets: () => openSheet('presets'),
  renameSetlist: () => openSheet('renameSetlist'),
  // (the page's own name box, in the snapshot's button)
  renameSnapshot: () => { views.get('workbench').view.webContents.executeJavaScript("snapGroup = null; drawBar(); startRename('snapshot', state.snapshot)").catch(() => {}); },
  clear: () => { const {dsp, id} = menuNow.selected || {}; if (menuNow.block) toHost('remove', {dsp, id}); },
  // (no change of the preset: the page is not told of one)
  userDefault: () => { const {dsp, id} = menuNow.selected || {}; if (menuNow.block) toHost('userDefault', {dsp, id}); },
  factoryDefault: () => { const {dsp, id} = menuNow.selected || {}; if (menuNow.block) toHost('factoryDefault', {dsp, id}); },
  resetBlock: () => { const {dsp, id} = menuNow.selected || {}; if (menuNow.block) toHost('resetBlock', {dsp, id}); },
  tap: () => { views.get('workbench').view.webContents.executeJavaScript('tapTempo()').catch(() => {}); },
  focus: () => toHost('menu', 'focus'),
  workbench: () => toHost('exit', null),
  quit: () => windowDoes('close'), command: () => windowDoes('command'), geq: () => windowDoes('geq'), favourites: () => windowDoes('favourites'), guide: () => windowDoes('guide'), usb: () => floorAccess(), fullscreen: () => windowDoes('fullscreen'), about: () => windowDoes('about'), preferences: () => windowDoes('preferences'), help: () => windowDoes('help'), logs: () => windowDoes('logs'),
  // (the host asks GitHub; the version of this program is known only here)
  updates: () => toHost('updates', app.getVersion()), releaseNotes: () => toHost('releaseNotes', null),
  shortcuts: () => shortcuts.make({dialog: app.dialogs, shell, places: app.shortcutPlaces(), packaged: app.isPackaged, exe: process.execPath, window, platform: SYSTEM})
    .catch(error => log('app', 'shortcuts: ' + error.message)),
};

// A menu entry chosen, or its key. A key the page does itself is pressed for it: it knows of names being typed and drafts.
function chosen(id, byKey = false) {
  if (covered() && !['quit', 'fullscreen', 'about', 'help', 'guide', 'logs', 'usb', 'shortcuts', 'preferences', 'updates', 'releaseNotes', 'filesStop'].includes(id)) return;
  const key = byKey ? null : menus.pressed(id, front), snapshot = /^snapshot(\d)$/.exec(id);
  if (key) for (const type of ['keyDown', 'keyUp']) views.get(front).view.webContents.sendInputEvent({type, ...key});
  else if (Object.hasOwn(DONE, id)) DONE[id]();
  else if (snapshot) { if (Number(snapshot[1]) < menuNow.snapshots.length) toHost('snapshot', Number(snapshot[1])); }
  else if (/^paste(Before|After)?$/.test(id) && front === 'workbench') paste(id);
  else toHost('edit', {what: id});
}

// An empty place, or one between two blocks, that the page shows picked is the page's own pick: the paste goes there. (A picker
// opened between two blocks ends with it: the place does not fill up by itself.)
const PICKED = `(() => {
  const at = document.querySelector('#board .slot.picking, #board .between.picking');
  if (!at) return null;
  const insert = at.classList.contains('between'), found = {dsp: +at.dataset.dsp, lane: +at.dataset.lane, place: +at.dataset.place};
  if (insert) closePicker();
  return insert ? {...found, insert} : found;
})()`;
async function paste(what) {
  const at = await views.get('workbench').view.webContents.executeJavaScript(PICKED).catch(() => null);
  toHost('edit', at ? {what, at} : {what});
}

function fromKeys(event, id) {
  const at = views.get(front);
  if (at && event.sender === at.view.webContents && event.senderFrame === event.sender.mainFrame && typeof id === 'string' &&
      menus.shortcuts(front).some(k => k.id === id)) chosen(id, id !== 'rename');
}

// Files dropped on a page, or on the preset list (to: the place there): as if chosen in a dialog; the rest is said.
function fromDrop(event, paths, to) {
  const page = event.sender === sheet.view.webContents ? sheet.open && 'workbench' : [...views.keys()].find(name => views.get(name).view.webContents === event.sender);
  if (!page || event.senderFrame !== event.sender.mainFrame || !dropped.good(paths) || choosing) return;
  const others = paths.filter(at => !dragged.own(at));     // (our own file, let go over the window, is no import)
  if (!others.length) return;
  const say = text => { post(page, {type: 'notice', text}); sheet.tell({what: 'said', text}); };
  if (dropped.tooMany(others)) { say(dropped.tooMany(others)); return; }
  const {chosen: found, left} = dropped.sort(others);
  for (const value of found) host.send({type: 'action', page, name: 'chosen', value: value.kind === 'importPresets' && to ? {...value, to} : value});
  if (!left) return;
  say(`${left} of the files dropped ${left === 1 ? 'was' : 'were'} left alone. ${dropped.LEFT}`);
}

function openSheet(kind) {
  if (!state || !state.preset || !state.setlists || covered()) return;
  if (sheet.writing) { inform('Presets are being written to the Floor.', 'Try again when that is done.'); return; }
  // (Save As offers the name that was typed for the next Save)
  sheet.show(kind, kind === 'saveAs' && state.pendingName ? {...state.preset, name: state.pendingName} : state.preset, state.setlists.names, state.numbering);
  if (!OFFSCREEN) sheet.view.webContents.focus();
}

// The Preferences window: the program's own choices, also without a Floor.
function openPrefs() {
  if (covered()) return;
  prefs.show();
  if (!OFFSCREEN) prefs.view.webContents.focus();
}

// What is kept elsewhere, on its own page of the Workbench.
const PLACES = {settings: "setView('open', 'settings')", look: "setView('open', 'look'); lookScope = 'packs'; shownLook = ''; drawLook()"};
function openPlace(where) {
  show('workbench');
  views.get('workbench').view.webContents.executeJavaScript(PLACES[where]).catch(error => log('app', error.message));
}

const openGuide = () => { if (guide) Promise.resolve(app.openFolder(guide)).then(why => { if (why) log('app', 'the guide: ' + why); }); };
function windowDoes(action) {
  if (action === 'fullscreen') window.setFullScreen(!window.isFullScreen());
  else if (action === 'close') window.close();
  else if (action === 'preferences') openPrefs();
  else if (action === 'logs') Promise.resolve(app.openFolder(logFolder())).then(why => { if (why) log('app', 'the log folder: ' + why); });
  else if (['command', 'geq', 'favourites'].includes(action)) { if (!covered()) openCommandPage(action); }
  else if (action === 'guide') openGuide();
  else if (action === 'help') app.dialogs.showMessageBox(window, help(!!guide)).then(({response}) => { if (guide && response === 1) openGuide(); }).catch(error => log('app', error.message));
  else app.dialogs.showMessageBox(window, about(app.getVersion(), SYSTEM)).catch(error => log('app', error.message));
}

// The keys of the window itself, on every page of it. learning: the command page waits for a hotkey, whatever it is.
let learning = false;
function windowKeys(contents) {
  contents.on('before-input-event', (event, input) => {
    const action = keyAction(input, SYSTEM);
    if (!action || learning && contents === views.get('command')?.view.webContents) return;
    event.preventDefault();
    windowDoes(action);
  });
}

// The Command Center ('command') or the Global EQ ('geq'): for the window's keys and a menu.
function openCommandPage(which) {
  tab = which;
  show('command');
  post('command', {type: 'tab', tab});
}
app.openCommandPage = openCommandPage;

function open(page) {
  const view = new WebContentsView({webPreferences: {preload: path.join(__dirname, 'preload.js'), contextIsolation: true, nodeIntegration: false,
                                                     sandbox: true, backgroundThrottling: !OFFSCREEN,
                                                     additionalArguments: ['--hxu-keys=' + JSON.stringify(menus.shortcuts(page)), FOR_PRELOAD]}});
  const at = {view, ready: false}, contents = view.webContents;
  views.set(page, at);
  view.setBackgroundColor('#000000');
  // Only its own page: no other address, no new window.
  const stay = (event, url) => { if (url !== address(page)) event.preventDefault(); };
  contents.on('will-navigate', stay);
  contents.on('will-redirect', stay);
  contents.setWindowOpenHandler(() => ({action: 'deny'}));
  contents.on('did-start-navigation', details => { if (details.isMainFrame && !details.isSameDocument) at.ready = false; });
  contents.on('dom-ready', () => {
    if (FONT_CSS) contents.insertCSS(FONT_CSS).catch(() => {});
    at.ready = true;
    if (page === 'workbench') levels = null;
    post(page, {type: 'shown', shown: front === page});
    if (page === 'command') post(page, {type: 'tab', tab});
    host.send({type: 'ready', page});
  });
  windowKeys(contents);
  contents.on('console-message', details => { if (details.level === 'error') log(page, `${details.message} (${details.sourceId}:${details.lineNumber})`); });
  contents.on('preload-error', (_event, _file, error) => log(page, 'preload: ' + error.message));
  contents.on('did-fail-load', (_event, _code, text) => log(page, 'not loaded: ' + text));
  contents.on('render-process-gone', (_event, details) => {
    at.ready = false;
    log(page, 'gone: ' + details.reason);
    host.send({type: 'error', page, text: details.reason});
    if (page === 'workbench') siteClosed();                // (the page that comes back knows of no site over it)
    if (details.reason !== 'clean-exit') again(page, at);
  });
  window.contentView.addChildView(view);
  for (const each of above()) window.contentView.addChildView(each);        // (again: these stay on top)
  layOut();
  contents.loadURL(address(page)).catch(() => {});        // (did-fail-load says it)
}

// A page that crashed is loaded again (it then gets all it shows anew), but not for ever.
const CRASHES = 3, CRASH_TIME = 60000, CRASHED = 'A part of this window stopped working. Close the editor and open it again.';
function again(page, at) {
  const now = Date.now();
  at.crashes = (at.crashes || []).filter(when => now - when < CRASH_TIME).concat(now);
  if (closing || at.view.webContents.isDestroyed()) return;
  if (at.crashes.length <= CRASHES) { at.view.webContents.loadURL(address(page)).catch(() => {}); return; }
  told = CRASHED;
  status.say(told);
}

const APP_ONLY = ['chosen', 'edit', 'places', 'preferences', 'updates', 'releaseNotes', 'filesStop', 'restoreContinue'];            // what only the window itself may ask the host, "places:go" too
// A page's request: {name, value} as text. What Electron answers itself is not passed on.
function fromPage(event, text) {
  const page = [...views.keys()].find(name => views.get(name).view.webContents === event.sender);
  if (!page || event.senderFrame !== event.sender.mainFrame || typeof text !== 'string' || !text || text.length > LONGEST) return;
  let message;
  try { message = JSON.parse(text); } catch (_) { return; }
  if (!message || typeof message.name !== 'string' || APP_ONLY.includes(message.name.split(':')[0])) return;
  const value = message.value;
  if (message.name === 'choose') { pick(page, value && value.kind, value && value.id, favouriteName(value), given(value)); return; }
  if (message.name === 'export') {
    if (value === 'preset') pick(page, 'exportPreset', null, names.preset);
    else if (value === 'setlist') pick(page, 'exportSetlist', null, names.setlist);
    return;
  }
  if (message.name === 'dragOut') { if (page === 'command') dragged.take(page, event.sender, value); return; }
  if (message.name === 'menuEntry') { if (menus.shared(value)) chosen(value, true); return; }
  if (page === 'command' && message.name === 'learning') { learning = message.value === true; return; }
  if (page === 'workbench' && message.name === 'toolPop') {
    if (tone.view) tone.pop();
    else post(page, {type: 'notice', text: 'TONE3000 is not open yet: there is nothing to pop out.'});
    return;
  }
  if (page === 'workbench' && message.name === 'toolFront') tone.front();
  if (page === 'workbench' && message.name === 'toolDock') tone.dock();
  if (page === 'workbench' && ['tool', 'toolDock', 'toolPlace'].includes(message.name)) tone.place(value);
  if (page === 'workbench' && message.name === 'toolClose') tone.close();
  if (page === 'workbench' && message.name === 'levels' && value && ['open', 'close'].includes(value.do)) levels = value.do === 'open' ? value : null;
  host.send({type: 'action', page, name: message.name, value: message.value === undefined ? null : message.value});
}

// What a page may say beside the kind of a dialog.
const GIVEN = {irExport: ['slots'], irsInto: ['slot'], favExport: ['picked'], exportFavourite: ['picked']};
const given = value => Object.fromEntries((value && Object.hasOwn(GIVEN, value.kind) ? GIVEN[value.kind] : []).map(name => [name, value[name]]));

// The name for the file of the one favourite a page asks to export: {kind, picked: [[number, name]]}.
function favouriteName(value) {
  const first = value && value.kind === 'exportFavourite' && Array.isArray(value.picked) && value.picked[0];
  return Array.isArray(first) ? first[1] : null;
}

// One dialog at a time; what was picked goes to the host as "chosen", which no page can say.
// more: what else the host is to know of it, beside what was picked.
async function pick(page, kind, id, name, more = {}) {
  if (choosing || typeof kind !== 'string') return;
  choosing = true;
  try {
    const tools = {dialog: app.dialogs, window, shrink: shrinker(() => status.view.webContents, os.tmpdir())};
    const seen = state && state.preset ? {setlist: state.preset.setlist, number: state.preset.number} : null;   // (the dialog can stay open for long)
    const picked = await choose(tools, kind, typeof id === 'string' ? id : null, name);
    if (picked) host.send({type: 'action', page, name: 'chosen', value: {...more, ...picked, ...(['exportPreset', 'exportSetlist'].includes(kind) ? {seen} : {})}});
  } catch (error) {
    log('app', 'choose: ' + error.message);
    post(page, {type: 'notice', text: 'That file could not be read: ' + error.message});
  } finally { choosing = false; }
}

// The host asks the user (a message box): the answer is "chosen" too. It waits for a dialog that is open.
async function askUser(question) {
  while (choosing) await new Promise(done => setTimeout(done, 100));
  choosing = true;
  let answer = {id: question.id, button: question.cancel};
  try { answer = await ask({dialog: app.dialogs, window}, question); } catch (error) { log('app', 'ask: ' + error.message); } finally { choosing = false; }
  host.send({type: 'action', page: 'workbench', name: 'chosen', value: {kind: 'answer', ...answer}});
}

// What a check for updates found. A page is opened only when its button is pressed.
async function showUpdates(found) {
  while (choosing) await new Promise(done => setTimeout(done, 100));
  if (closing || window.isDestroyed()) return;
  choosing = true;
  const {options, urls} = updates.box(found);
  try {
    const {response} = await app.dialogs.showMessageBox(window, options);
    if (response < urls.length) openRelease(urls[response]);
  } catch (error) { log('app', 'updates: ' + error.message); } finally { choosing = false; }
}
const openRelease = url => { if (updates.isReleasePage(url)) Promise.resolve(app.outside(url)).catch(error => log('app', error.message)); };

let kept = '';                                              // the favourites and IRs as last told
function fromHost(line) {
  if (window.isDestroyed()) return;                       // (it still tells what it puts back while it ends)
  const message = sayAll(line);                           // (lib/words.js)
  if (message.type === 'work') { work = message.text ? message : null; return; }
  if (message.type === 'closing') { finishing(); return; }
  if (message.type === 'files') { files = {running: message.running === true, stopped: message.stopped === true}; if (!closing) { drawMenu(); if (state && state.preset) tellStopped(); } return; }
  if (closing) return;                                    // (nothing is asked or shown any more)
  if (message.type === 'post' && message.message && typeof message.message === 'object') {
    if (message.message.type === 'places') { sheet.tell(message.message); return; }
    if (message.message.type === 'notice') sheet.tell({what: 'said', text: message.message.text});     // (it lies over the page)
    if (message.message.type === 'state' && message.message.state) watch(message.message.state);
    if (message.message.type === 'favourites') {             // (the favourites or the IRs are others: as above)
      const now = JSON.stringify(message.message.favourites && [message.message.favourites.list, message.message.favourites.irs]);
      if (now !== kept) dragged.forget();
      kept = now;
    }
    post(message.page, message.message);
  } else if (message.type === 'problem' && typeof message.text === 'string') {
    told = message.text;
    status.say(told);
    if (told) away = true;
    if (told) work = null;                                // (nor does a job of its hold the window)
    if (told && !sheet.failed) { sheet.gone(); sheet.close(); }        // (the Floor is gone: what was not answered was not begun)
    wantsAccess();
  } else if (message.type === 'dragMade') dragged.made(message.id);
  else if (message.type === 'hxfiles') needFiles(message);
  else if (message.type === 'fetching') fetching.tell(message.text);
  else if (message.type === 'device') { if (!window.isDestroyed()) window.setTitle(titles.title(message)); }
  else if (message.type === 'preferences' && message.preferences) prefs.tell(message);
  else if (message.type === 'tone') {
    if (message.do === 'open') tone.open(message.url, message.callback);
    else if (message.do === 'close') tone.close();
    else if (message.do === 'outside' && isTone(message.url)) Promise.resolve(app.outside(message.url)).catch(error => log('app', error.message));
  } else if (message.type === 'updates') showUpdates(message);
  else if (message.type === 'releasePage') openRelease(message.url);
  else if (message.type === 'guide' && /\.pdf$/i.test(message.path)) { guide = message.path; drawMenu(); }
  else if (message.type === 'show' && Object.hasOwn(PAGES, message.page)) show(message.page);
  else if (message.type === 'ask' && Array.isArray(message.buttons)) askUser(message);
  else if (message.type === 'choose') pick('workbench', message.kind, null);
  else if (message.type === 'folders' && message.folders && typeof message.folders === 'object') {
    for (const [name, folder] of Object.entries(message.folders)) if (name !== 'app' && name !== 'pages' && typeof folder === 'string') folders.set(name, folder);
  } else log('host', 'unknown message: ' + String(message.type));
}

// HX Edit's files are nowhere, or there now: the first page comes and goes (CONTRACT.md 11).
function needFiles(message) {
  if (!message.needed) {
    if (!first.open) return;
    first.close();
    if (!told) status.say(STARTING);
    return;
  }
  if (!first.tell(message)) return;
  sheet.close();
  prefs.close();
  told = '';
  status.say('');
  if (!OFFSCREEN) first.view.webContents.focus();
}

function hostCommand() {
  const env = {...process.env, HXU_DATA: app.getPath('userData')};
  if (app.isPackaged) return packagedHost(process.resourcesPath, process.argv, env);
  if (process.env.HXU_HOST) return {command: JSON.parse(process.env.HXU_HOST), env};
  return {command: [process.execPath, path.join(__dirname, 'stub', 'host.js')], env: {...env, ELECTRON_RUN_AS_NODE: '1'}};
}

function lockDown(where) {
  where.protocol.handle('https', async request => {
    const found = request.method === 'GET' ? await read(request.url, folders) : null;
    if (!found) { log('app', 'not served: ' + request.url); return new Response(null, {status: 404}); }
    // (Focus Mode reads the pictures' pixels)
    return new Response(found.data, {headers: {'content-type': found.type, 'access-control-allow-origin': 'https://app' + DOMAIN}});
  });
  where.webRequest.onBeforeRequest({urls: ['http://*/*', 'ws://*/*', 'wss://*/*']}, (_details, answer) => answer({cancel: true}));
  where.setPermissionRequestHandler((_contents, _permission, answer) => answer(false));
  where.on('will-download', event => event.preventDefault());
}

// A second start: the window there is comes to the front.
function raise() {
  app.raised = (app.raised || 0) + 1;                     // (the tests read it)
  if (!window || window.isDestroyed() || OFFSCREEN) return;
  if (window.isMinimized()) window.restore();
  window.show();
  window.focus();
}

// What the first page looks into (lib/first.js). Off the screen only what a test puts here: never the user's own downloads.
app.firstPlaces = () => OFFSCREEN ? {downloads: '', drivers: ''} : {downloads: app.getPath('downloads'), drivers: STORE};

// (a check puts folders of its own here)
app.shortcutPlaces = () => ({desktop: app.getPath('desktop'), startMenu: SYSTEM === 'win32'
  ? path.join(app.getPath('appData'), 'Microsoft', 'Windows', 'Start Menu', 'Programs')
  : path.join(process.env.XDG_DATA_HOME || path.join(os.homedir(), '.local', 'share'), 'applications')});

// Linux: how the editor is let at the Floor (lib/usbaccess.js). Said once when the host may not use it, and by the Help menu.
app.linuxFiles = app.isPackaged ? path.dirname(process.execPath) : path.join(__dirname, '..', 'pack', 'linux');
async function floorAccess() {
  const {text, options} = usbAccess.box(app.linuxFiles, usbAccess.denied(told));
  const {response} = await app.dialogs.showMessageBox(window, options);
  if (response === 0) clipboard.writeText(text);
}
let accessSaid = false;
async function wantsAccess() {
  if (SYSTEM !== 'linux' || accessSaid || !usbAccess.denied(told)) return;
  accessSaid = true;
  while (choosing) await new Promise(done => setTimeout(done, 100));
  if (closing || window.isDestroyed()) return;
  if (!usbAccess.denied(told)) { accessSaid = false; return; }        // (the Floor was let go or pulled out meanwhile)
  choosing = true;
  try { await floorAccess(); } catch (error) { log('app', error.message); } finally { choosing = false; }
}
const placeFile = () => path.join(app.getPath('userData'), 'window.json');
const keepPlace = () => place.write(placeFile(), {...window.getNormalBounds(), maximized: window.isMaximized()});

function inform(message, detail) {
  app.dialogs.showMessageBox(window, {type: 'info', title: 'HX Unbound', message, detail, buttons: ['OK']}).catch(error => log('app', error.message));
}

// ---- closing. A job that must not be cut off and changes that are not saved are asked about first.
// (Presets the window itself asked to be written: known here before the host says it.)
const WRITING = {text: 'Presets are being written to the Floor.', detail: 'They are all written first.', stops: false};
const FINISHING = 'Finishing\u2026 The window closes by itself.', HIDE_MS = 150;
let hiding = null;

// The number of the button pressed; null: there is no way to ask.
async function askToClose(message, detail, buttons, stay) {
  choosing = true;
  try {
    return (await app.dialogs.showMessageBox(window, {type: 'question', title: 'HX Unbound', message, detail, buttons, defaultId: stay, cancelId: stay})).response;
  } catch (error) { log('app', error.message); return null; } finally { choosing = false; }
}

// What is about to end (a preset just saved is read once more) is not asked about.
const SOON = 1500;
async function almostDone() {
  choosing = true;
  for (const until = Date.now() + SOON; work && Date.now() < until;) await new Promise(done => setTimeout(done, 40));
  choosing = false;
}

async function askThenClose(event) {
  if (ended) return;
  event.preventDefault();
  if (closing || choosing) return;
  if (work) await almostDone();
  const now = work || (sheet.writing ? WRITING : null);
  if (now && await askToClose(now.text, now.detail, ['Keep it open', now.stops ? 'Stop it and close' : 'Finish it and close'], 0) === 0) return;
  if (unsaved && await askToClose(...unsaved, ['Close', 'Stay here'], 1) === 1) return;
  end();
}

// The window goes once the host has ended; at once for the eye, unless the host has something to finish.
function end() {
  if (closing) return;
  closing = true;
  keepPlace();
  tone.close();
  hiding = setTimeout(() => window.hide(), HIDE_MS);
  host.close().then(() => {
    dragged.clear();
    clearTimeout(hiding);
    ended = true;
    if (!window.isDestroyed()) window.close();
  });
}

function finishing() {
  if (!closing) return;
  clearTimeout(hiding);
  told = FINISHING;
  status.say(told);
  if (!window.isVisible()) window.showInactive();
}

function start() {
  logs.write(`HX Unbound ${app.getVersion()} starts`);
  Menu.setApplicationMenu(null);                          // (and with it the browser's own keys; the window has its own menu)
  nativeTheme.themeSource = 'dark';
  lockDown(session.defaultSession);
  dragged = dragOut({root: path.join(app.getPath('userData'), 'drag-out'), saveName, icon: dragIcon, start: startDrag,
                     chosen: value => toHost('chosen', value),
                     say: (page, text) => { post(page, {type: 'notice', text}); sheet.tell({what: 'said', text}); }});
  dragged.clear();                                          // (what an earlier run left)
  const {command, env} = hostCommand();
  status = panel(WebContentsView);
  fetching = makeFetching(WebContentsView, () => toHost('preferences', {what: 'tools', do: 'stop'}));
  status.say(STARTING);
  host = supervise({
    start: onGone => startHost(command, {env, cwd: __dirname, onLine: fromHost, onLog: text => log('host', text), onGone}),
    later: (fn, ms) => { const timer = setTimeout(fn, ms); return () => clearTimeout(timer); },
    onGone: why => {
      log('host', why);
      if (tone.view) { tone.close(); post('workbench', {type: 'toolClosed'}); }
      if (!window.isDestroyed()) window.setTitle(titles.title(titles.NONE));
      unsaved = null;
      work = null;
      files = NO_FILES;
      fetching.tell('');
      away = true;
      state = null;
      drawMenu();
      sheet.gone();
      sheet.close();
      prefs.close();
      first.close();
      status.say(told || GONE);
      if (!told) for (const page of views.keys()) post(page, {type: 'notice', text: GONE});
    },
    // (the new one has to be told of the pages that are there, and that Levels is open: it puts back what a scan left behind)
    onAgain: () => {
      told = '';
      for (const [page, at] of views) if (at.ready) host.send({type: 'ready', page});
      if (levels) toHost('levels', levels);
      if (prefs.open) prefs.read();
    },
  });
  ipcMain.on('page', fromPage);
  ipcMain.on('menu', fromKeys);
  ipcMain.on('dropped', fromDrop);
  ipcMain.on('sheet', (event, text) => {
    const from = [sheet, prefs, first, fetching].find(each => event.sender === each.view.webContents);
    if (from && typeof text === 'string' && text.length <= 2 * LONGEST) from.take(text);
  });
  const main = screen.getPrimaryDisplay(), others = screen.getAllDisplays().filter(d => d.id !== main.id);
  // (off the screen no screen counts: the tests' window has the size it asks for on every machine, or fits the made-up screen of HXU_SCREEN)
  const [wide, high] = (/^\d+x\d+$/.test(process.env.HXU_SCREEN || '') ? process.env.HXU_SCREEN : '1920x1080').split('x').map(Number);
  const areas = OFFSCREEN ? [{x: 0, y: 0, width: wide, height: high}] : [main, ...others].map(d => d.workArea);
  const {maximized, ...bounds} = place.placeFor(place.read(placeFile()), areas);
  window = new BaseWindow({...bounds, minWidth: place.LEAST.width, minHeight: place.LEAST.height, show: false, title: titles.title(titles.NONE), backgroundColor: '#000000',
                           ...(process.platform === 'linux' && app.isPackaged ? {icon: path.join(app.linuxFiles, 'hx-unbound.png')} : {}),
                           ...(OFFSCREEN ? {x: -8000, y: 0, focusable: false, skipTaskbar: true, enableLargerThanScreen: true} : {})});
  if (OFFSCREEN) window.setBounds({...bounds, x: -8000, y: 0});       // (a Mac makes it no larger than its screen, and only then heeds enableLargerThanScreen)
  const onClose = () => { if (!OFFSCREEN && !window.isDestroyed()) views.get(front).view.webContents.focus(); };
  sheet = makeSheet(WebContentsView, {ask: value => { if (value.what === 'go') dragged.forget(); toHost('places', value); },
                                       drag: value => dragged.take('workbench', sheet.view.webContents, value), pick: (kind, name, more) => pick('workbench', kind, null, name, more), onReady: windowKeys, onClose,
                                       onUnseen: text => inform('The presets were not all written to the Floor.', text)});
  prefs = makePrefs(WebContentsView, {ask: value => toHost('preferences', value), pick: (kind, id) => pick('workbench', kind, id), go: openPlace,
                                      onReady: windowKeys, onClose});
  first = makeFirst(WebContentsView, {outside: url => Promise.resolve(app.outside(url)).catch(error => log('app', error.message)), pick: kind => pick('workbench', kind, null),
                                      use: file => host.send({type: 'action', page: 'workbench', name: 'chosen', value: {kind: 'hxInstaller', id: null, paths: [file]}}),
                                      places: () => app.firstPlaces(), system: SYSTEM,
                                      onReady: windowKeys, onClose});
  window.contentView.addChildView(fetching.view);
  window.contentView.addChildView(status.view);
  window.on('close', askThenClose);
  window.contentView.on('bounds-changed', layOut);
  window.on('closed', () => {
    tone.close();
    for (const {view} of views.values()) view.webContents.close();
    status.view.webContents.close();
    fetching.view.webContents.close();
    for (const {view} of [sheet, prefs, first]) view.webContents.close();
    views.clear();
    host.close().then(() => app.quit());                  // (it has ended, but where the window went without askThenClose)
  });
  show('workbench');
  if (OFFSCREEN) window.showInactive();
  else if (maximized) window.maximize();
  else window.show();
}

if (app.requestSingleInstanceLock()) {
  app.on('second-instance', raise);
  app.whenReady().then(start);
} else app.quit();                                        // (before any host: the Floor has one editor at a time)
app.on('window-all-closed', () => {});                    // (it ends once the host has: the window's "closed")
