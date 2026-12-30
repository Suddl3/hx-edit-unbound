'use strict';
// A small box over whatever is open while tools are downloaded (the host's "fetching", CONTRACT.md 2): how far they are, and Cancel.
//   stop()  the player pressed Cancel
const path = require('node:path');

const WIDTH = 460, HEIGHT = 52, UP = 84;                 // (above the strip of lib/panel.js)

function fetching(WebContentsView, stop) {
  const view = new WebContentsView({webPreferences: {preload: path.join(__dirname, '..', 'sheet_preload.js'), contextIsolation: true, nodeIntegration: false, sandbox: true}});
  let text = '', loaded = false;
  const draw = () => {
    view.setVisible(!!text);
    if (loaded) view.webContents.send('sheet', text);
  };
  view.webContents.on('did-finish-load', () => { loaded = true; draw(); });
  view.webContents.loadFile(path.join(__dirname, '..', 'fetching.html')).catch(() => {});
  draw();
  return {
    view,
    tell(words) { text = typeof words === 'string' ? words : ''; draw(); },
    take(said) { if (text && said === 'stop') stop(); },
    layOut({width, height}) { view.setBounds({x: Math.max(0, Math.round((width - WIDTH) / 2)), y: height - UP - HEIGHT, width: Math.min(width, WIDTH), height: HEIGHT}); },
  };
}

module.exports = {fetching};
