'use strict';
// The Preferences window (prefs.html).
//   ask(value)      what it asks the host ("preferences", CONTRACT.md 10)
//   pick(kind, id)  a dialog for a folder or a file
//   go(where)       to a page of the Workbench where the rest is kept: "settings", "look"
//   onClose()       it has closed
const {overlay, said} = require('./overlay.js');

const ASKS = ['set', 'defaults', 'tools'], PLACES = ['settings', 'look'];

function prefs(WebContentsView, {ask, pick, go, onClose, onReady}) {
  const over = overlay(WebContentsView, 'prefs.html', {ready: onReady, closed: () => { ask({what: 'close'}); onClose(); }});
  over.load();
  const read = () => ask({what: 'read'});
  return {
    view: over.view, close: over.close, read,
    get open() { return over.open; },
    show() { over.show({what: 'open'}); read(); },
    tell({preferences, note}) { over.send({what: 'view', view: preferences, note}); },
    take(text) {
      const value = said(text);
      if (!over.open || !value) return;
      if (value.what === 'close') over.close();
      else if (value.what === 'pick') pick(value.kind, value.id);
      else if (value.what === 'go' && PLACES.includes(value.where)) { over.close(); go(value.where); }
      else if (ASKS.includes(value.what)) ask(value);
    },
  };
}

module.exports = {prefs};
