'use strict';
// A page of our own laid over the others while it is open: sheet.html, prefs.html, first.html. Its owner loads it at the start: a page without an address
// keeps a test tool that starts the program waiting for ever.
//   ready(contents)   its page's web contents are there (the window's keys)
//   closed()          it has closed
const path = require('node:path');
const {FOR_PRELOAD, FONT_CSS} = require('./system.js');

function overlay(WebContentsView, file, {ready, closed}) {
  const view = new WebContentsView({webPreferences: {preload: path.join(__dirname, '..', 'sheet_preload.js'), contextIsolation: true, nodeIntegration: false,
                                                     sandbox: true, backgroundThrottling: false, additionalArguments: [FOR_PRELOAD]}});
  let open = false, loaded = false, asked = false, waiting = [];
  const contents = view.webContents;
  const send = message => { if (loaded) contents.send('sheet', JSON.stringify(message)); else waiting.push(message); };
  const load = () => { asked = true; contents.loadFile(path.join(__dirname, '..', file)).catch(() => {}); };
  const close = () => {
    if (!open) return;
    open = false;
    view.setVisible(false);
    send({what: 'closed'});
    closed();
  };
  view.setBackgroundColor('#00000000');
  view.setVisible(false);
  contents.on('will-navigate', event => event.preventDefault());
  contents.setWindowOpenHandler(() => ({action: 'deny'}));
  contents.on('dom-ready', () => { if (FONT_CSS) contents.insertCSS(FONT_CSS).catch(() => {}); loaded = true; for (const message of waiting.splice(0)) send(message); });
  // A page that crashed would lie over the others for ever: it is closed, and loaded again when it is wanted.
  contents.on('render-process-gone', (_event, details) => {
    if (details.reason === 'clean-exit') return;
    loaded = asked = false;
    close();
    waiting = [];
  });
  ready(contents);
  return {
    view, close, load,
    get open() { return open; },
    send: message => { if (open) send(message); },
    show(message) {
      open = true;
      if (!asked) load();
      send(message);
      view.setVisible(true);
    },
  };
}

// A message of such a page's, as text: the object with its `what`, or null.
function said(text) {
  let value;
  try { value = JSON.parse(text); } catch (_) { return null; }
  return value && typeof value.what === 'string' ? value : null;
}

module.exports = {overlay, said};
