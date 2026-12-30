'use strict';
// Between sheet.html and the window: only text crosses, and the paths of files dropped on the preset list, with the place they fell on.
const {contextBridge, ipcRenderer, webUtils} = require('electron');

contextBridge.exposeInMainWorld('sheet', {
  send: text => { if (typeof text === 'string') ipcRenderer.send('sheet', text); },
  mac: process.argv.includes('--hxu-system=darwin'),
  listen: take => { ipcRenderer.on('sheet', (_event, text) => take(text)); },
});

// On a Mac the Command key is what Ctrl is elsewhere: the page sees it as Ctrl.
if (process.argv.includes('--hxu-system=darwin')) contextBridge.executeInMainWorld({func: () => {
  for (const kind of [MouseEvent, KeyboardEvent]) {
    const own = Object.getOwnPropertyDescriptor(kind.prototype, 'ctrlKey').get;
    Object.defineProperty(kind.prototype, 'ctrlKey', {configurable: true, enumerable: true, get() { return own.call(this) || this.metaKey; }});
  }
}});

const carriesFiles = event => !!event.dataTransfer && [...event.dataTransfer.types].includes('Files');
let goingOut = false;                                      // our own files are being dragged out (main.js): none is taken in
ipcRenderer.on('dragging', (_event, on) => { goingOut = on; });
const rowOf = event => !goingOut && event.target instanceof Element ? event.target.closest('#grid [data-place]') : null;
const mark = row => { for (const at of document.querySelectorAll('#grid .into')) at.classList.remove('into'); if (row) row.classList.add('into'); };
window.addEventListener('dragover', event => {
  if (!carriesFiles(event)) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = rowOf(event) ? 'copy' : 'none';
  mark(rowOf(event));
});
window.addEventListener('dragleave', event => { if (!event.relatedTarget) mark(null); });
window.addEventListener('drop', event => {
  if (!carriesFiles(event)) return;
  event.preventDefault();
  mark(null);
  const row = rowOf(event), to = row && {setlist: Number(document.getElementById('setlist').value), number: Number(row.dataset.place)};
  if (event.isTrusted && row) ipcRenderer.send('dropped', [...event.dataTransfer.files].map(file => webUtils.getPathForFile(file)), to);
});
