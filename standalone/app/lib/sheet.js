'use strict';
// Save As and the preset list (sheet.html).
//   ask(value)    what it asks the host ("places", CONTRACT.md 7)
//   drag(value)   a preset's grip pointed at or dragged (lib/dragout.js)
//   pick(kind, name, more)  a file dialog; `more` goes to the host with what was picked
//   onClose()     it has closed
//   onUnseen(text)  a write failed after the page had gone
const {overlay, said} = require('./overlay.js');

function sheet(WebContentsView, {ask, drag, pick, onClose, onReady, onUnseen}) {
  let writing = false, failed = false;
  const over = overlay(WebContentsView, 'sheet.html', {ready: onReady, closed: () => {
    failed = false;                                       // (not `writing`: a page that crashed does not end the host's write)
    ask({what: 'cancel'});
    onClose();
  }});
  over.load();
  return {
    view: over.view, close: over.close,
    get open() { return over.open; },
    get failed() { return failed; },                      // why the last write was not made, or not whole, is to be read here
    get writing() { return writing; },                    // from "go" to its answer: the host writes stored presets
    gone() { writing = false; },                          // the host or the Floor is gone: nothing is written any more
    // kind: "saveAs" or "presets"; at: the loaded preset's {setlist, number, name}; numbering: "number" or "bank", as the pages have it
    show(kind, at, setlists, numbering) { over.show({what: 'open', kind, at, setlists, numbering}); },
    loaded(at) { over.send({what: 'loaded', at}); },      // another preset is loaded now: {setlist, number, name}
    tell(answer) {
      if (answer.what === 'done') {
        writing = false;
        failed = over.open && !answer.ok;
        if (!over.open && !answer.ok) onUnseen(answer.text);
      }
      over.send(answer);
    },
    // a message of the page's, as text
    take(text) {
      const value = said(text);
      if (!over.open || !value) return;
      if (value.what === 'close') { over.close(); return; }
      if (value.what === 'drag') { drag({...value, what: 'preset'}); return; }
      if (value.what === 'import') { pick('importPresets', null, {to: value.to}); return; }
      if (value.what === 'export') { pick(value.places.length === 1 ? 'exportStored' : 'exportSeveral', value.name, {places: value.places}); return; }
      if (value.what === 'go') writing = true;
      failed = false;
      ask(value);
    },
  };
}

module.exports = {sheet};
