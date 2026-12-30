'use strict';
// The keys of the system the window runs on, or is said to run on (HXU_SYSTEM, lib/system.js), as Playwright names them.
const SYSTEM = process.env.HXU_SYSTEM || process.platform, MAC = SYSTEM === 'darwin';

module.exports = {
  SYSTEM, MAC,
  MAIN: MAC ? 'Meta' : 'Control',                          // (a Mac's Ctrl+click is its right click)
  DELETE: MAC ? 'Backspace' : 'Delete',                    // (what a Mac's keyboard calls delete)
  ALL_TEXT: 'ControlOrMeta+a',                             // marks a field's text: the browser's own key, of the real system
  shown: key => MAC ? key.replace('Ctrl', 'Cmd') : key,    // a menu key as the menu has it
};
