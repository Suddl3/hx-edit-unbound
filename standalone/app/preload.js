'use strict';
// Gives the pages window.chrome.webview, as WebView2 does: postMessage(text) and a "message" event whose data is an object of
// the page's own. Only text crosses between the page and this script.
const {contextBridge, ipcRenderer, webUtils} = require('electron');

contextBridge.executeInMainWorld({
  func: (post, listen) => {
    const events = new EventTarget();
    listen(text => events.dispatchEvent(new MessageEvent('message', {data: JSON.parse(text)})));
    const webview = Object.freeze({
      postMessage: message => { if (typeof message === 'string') post(message); },
      addEventListener: (...a) => events.addEventListener(...a),
      removeEventListener: (...a) => events.removeEventListener(...a),
    });
    if (!window.chrome) window.chrome = {};
    Object.defineProperty(window.chrome, 'webview', {value: webview});
  },
  args: [
    text => ipcRenderer.send('page', text),
    take => { ipcRenderer.on('page', (_event, text) => take(text)); },
  ],
});

// On a Mac the Command key is what Ctrl is elsewhere: the pages see a click with it as one with Ctrl. (Keys: below, and the menu.)
const MAC = process.argv.includes('--hxu-system=darwin');
if (MAC) contextBridge.executeInMainWorld({func: () => {
  window.hxuMac = true;                                    // (for pages/command.js, which does its own keys)
  const own = Object.getOwnPropertyDescriptor(MouseEvent.prototype, 'ctrlKey').get;
  Object.defineProperty(MouseEvent.prototype, 'ctrlKey', {configurable: true, enumerable: true, get() { return own.call(this) || this.metaKey; }});
}});

// The menu's keys that no page does itself (lib/menu.js shortcuts). Never while a text field has the key or a page's own box is
// open, and not when the page has used it: this listener is the last one, put there after the page's own.
const KEYS = JSON.parse((process.argv.find(a => a.startsWith('--hxu-keys=')) || '--hxu-keys=[]').slice('--hxu-keys='.length));
const NOT_TEXT = ['range', 'checkbox', 'radio', 'button', 'submit', 'color', 'file'];
const typing = at => !!at && (at.isContentEditable || at.tagName === 'TEXTAREA' || (at.tagName === 'INPUT' && !NOT_TEXT.includes(at.type)));
// Ctrl+Alt counts only as Ctrl with the left Alt held: AltGr, which writes signs on many keyboards, is a made Ctrl with the right
// one. Such a keyboard gives its sign for Ctrl and the left Alt too, and then says neither: the key itself is taken by its place.
const held = new Set();
window.addEventListener('keydown', event => { if (/^(Alt|Control)/.test(event.code)) held.add(event.code); }, true);
window.addEventListener('keyup', event => held.delete(event.code), true);
window.addEventListener('blur', () => held.clear());
const ctrlAlt = () => held.has('AltLeft') && !held.has('AltRight') && (held.has('ControlLeft') || held.has('ControlRight'));
window.addEventListener('DOMContentLoaded', () => window.addEventListener('keydown', event => {
  const alt = event.altKey || event.getModifierState('AltGraph');
  if (event.defaultPrevented || (MAC ? event.ctrlKey || !event.metaKey : event.metaKey || !(alt ? ctrlAlt() : event.ctrlKey))) return;
  const digit = /^Digit(\d)$/.exec(event.code), place = alt && !/^[a-z]$/i.test(event.key) && /^Key([A-Z])$/.exec(event.code);
  const key = digit ? digit[1] : (place ? place[1] : event.key).toLowerCase();
  const found = KEYS.find(k => k.key === key && k.shift === event.shiftKey && k.alt === alt);
  if (!found || typing(event.composedPath()[0]) || typing(document.activeElement) || document.querySelector('.modal')) return;
  event.preventDefault();
  if (!event.repeat) ipcRenderer.send('menu', found.id);
}));

// Files dropped on the page: only their paths go on (lib/dropped.js sorts them). The page's own dragging carries no files.
const carriesFiles = event => !!event.dataTransfer && [...event.dataTransfer.types].includes('Files');
let goingOut = false;                                      // our own files are being dragged out (main.js): none is taken in
ipcRenderer.on('dragging', (_event, on) => { goingOut = on; });
let dropMark = null;
function showDrop(on) {
  if (!on) { if (dropMark) dropMark.remove(); dropMark = null; return; }
  if (dropMark || !document.body) return;
  dropMark = document.createElement('div');
  dropMark.id = 'hxuDrop';
  dropMark.textContent = 'Drop NAM captures (.nam, or folders of them), presets (.hlx), IRs (.wav) or favourites (.fav). Captures go to your library on this PC, IRs to free slots of the Floor, favourites to the end of its list; for presets you are asked where they go.';
  dropMark.style.cssText = 'position:fixed;inset:8px;z-index:9999;display:grid;place-items:center;text-align:center;padding:40px;pointer-events:none;' +
    'border:2px dashed #b070e0;border-radius:14px;background:rgb(16 18 24 / .82);color:#fff;font:600 17px system-ui';
  document.body.append(dropMark);
}
window.addEventListener('dragover', event => {
  if (!carriesFiles(event)) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = goingOut ? 'none' : 'copy';
  showDrop(!goingOut);
});
window.addEventListener('dragleave', event => { if (!event.relatedTarget) showDrop(false); });
window.addEventListener('drop', event => {
  if (!carriesFiles(event)) return;
  event.preventDefault();
  showDrop(false);
  if (event.isTrusted) ipcRenderer.send('dropped', [...event.dataTransfer.files].map(file => webUtils.getPathForFile(file)));
});
