'use strict';
// The start menu and desktop links of the packaged program, written only when the user asks for them. On Linux: a desktop entry in the
// applications menu and on the desktop, which starts the program's own start file (pack/linux/hx-unbound).
const fs = require('node:fs');
const path = require('node:path');

const NAME = 'HX Unbound';
const CHOICES = [['Start menu and desktop', ['startMenu', 'desktop']], ['Start menu', ['startMenu']], ['Desktop', ['desktop']], ['Cancel', []]];
const ENDS = CHOICES.length - 1;

const MENU = {win32: 'Start menu', linux: 'Applications menu'}, START = 'hx-unbound', ENTRY = 'hx-unbound.desktop';
const ABOUT = 'Editor for the Helix Floor (unofficial)';

// The text of a desktop entry (freedesktop.org's Desktop Entry Specification: how a program's path is quoted in Exec).
function entry(folder) {
  const exec = path.posix.join(folder, START).replace(/["`$\\]/g, '\\$&').replace(/\\/g, '\\\\').replace(/%/g, '%%');
  const plain = at => at.replace(/\\/g, '\\\\');
  return ['[Desktop Entry]', 'Type=Application', `Name=${NAME}`, `Comment=${ABOUT}`, `Exec="${exec}"`, `Path=${plain(folder)}`,
          `Icon=${plain(path.posix.join(folder, 'hx-unbound.png'))}`, 'Terminal=false', 'Categories=AudioVideo;Audio;', ''].join('\n');
}

// Whether the link was made there.
function link(shell, folder, exe, platform) {
  if (platform === 'win32')
    return shell.writeShortcutLink(path.join(folder, NAME + '.lnk'), 'create', {
      target: exe, cwd: path.dirname(exe), icon: exe, iconIndex: 0, description: ABOUT,
    });
  try {
    fs.mkdirSync(folder, {recursive: true});
    const file = path.join(folder, ENTRY);
    fs.writeFileSync(file, entry(path.dirname(exe)));
    fs.chmodSync(file, 0o755);                              // (a desktop starts only one that may be run)
    return true;
  } catch (_) { return false; }
}

// {dialog, shell} as Electron's; places {startMenu, desktop}: the folders; packaged: run from the program folder.
// platform: as process.platform.
async function make({dialog, shell, places, packaged, exe, window, platform = process.platform}) {
  const say = message => dialog.showMessageBox(window, {type: 'info', title: 'Shortcuts', message, buttons: ['Close']});
  if (!packaged) return say('Shortcuts are made by the packaged program: this one is run from the sources.');
  const menu = MENU[platform] || MENU.win32, words = text => text.replace(MENU.win32, menu);
  const {response} = await dialog.showMessageBox(window, {
    type: 'question', title: 'Shortcuts', message: 'Where should a shortcut to HX Unbound be?', buttons: CHOICES.map(([button]) => words(button)),
    cancelId: ENDS, defaultId: 0, noLink: true,
    detail: 'The shortcut starts the program where it is now. After moving the program folder, make it again.',
  });
  const failed = (CHOICES[response] || CHOICES[ENDS])[1].filter(where => !link(shell, places[where], exe, platform));
  if (failed.length) await say(`The shortcut was not made in: ${failed.map(where => places[where]).join(', ')}`);
}

module.exports = {make, entry};
