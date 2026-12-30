'use strict';
// The first page (first.html): shown while the host has HX Edit's files from nowhere (CONTRACT.md 11). Only the host takes it away.
//   outside(url)    opens an address in the user's own browser
//   pick(kind)      the dialog for the installer
//   use(path)       the installer found among the downloads, which the player takes
//   places()        {downloads, drivers}: the folders that are looked into while it is open; '': not at all
//   system          process.platform
//   onClose()       it has closed
const {overlay, said} = require('./overlay.js');
const {finder} = require('./downloaded.js');
const {usbDriver} = require('./usbdriver.js');

const ADDRESSES = {download: 'https://line6.com/software/readeula.html?rid=12927',       // HX Edit 3.82 for Windows
                   software: 'https://line6.com/software/'};
const EVERY = 3000;                                        // ms between two looks

function first(WebContentsView, {outside, pick, use, places, system, onClose, onReady}) {
  let turn = 0, timer = null, view = null, installers = [], found = '', driver = '';
  const over = overlay(WebContentsView, 'first.html', {ready: onReady, closed: () => { turn++; clearTimeout(timer); onClose(); }});
  const show = () => over.show({what: 'view', ...view, found: !!found, windows: system === 'win32', driver});
  over.load();

  async function look(mine, find) {
    const {downloads, drivers} = places(), before = found + '|' + driver;
    const path = downloads && !view.busy ? await find(downloads, installers) : found;
    const seen = system !== 'win32' || driver === 'there' ? driver : drivers ? await usbDriver(drivers) : 'unknown';
    if (mine !== turn) return;                             // (closed meanwhile)
    [found, driver] = [path, seen];
    if (found + '|' + driver !== before) show();
    timer = setTimeout(look, EVERY, mine, find);
  }
  return {
    view: over.view, close: over.close,
    get open() { return over.open; },
    // true: it was not shown before
    tell({why, wrong, busy, installers: known}) {
      const before = over.open;
      view = {why: String(why || ''), wrong: String(wrong || ''), busy: busy === true};
      installers = Array.isArray(known) ? known.filter(each => each && typeof each.name === 'string' && Number.isInteger(each.size)) : [];
      if (!before) found = driver = '';
      show();
      if (!before) look(++turn, finder());
      return !before;
    },
    take(text) {
      const value = said(text);
      if (!over.open || !value) return;
      if (Object.hasOwn(ADDRESSES, value.what)) outside(ADDRESSES[value.what]);
      else if (value.what === 'choose') pick('hxInstaller');
      else if (value.what === 'use' && found && !view.busy) use(found);
    },
  };
}

module.exports = {first};
