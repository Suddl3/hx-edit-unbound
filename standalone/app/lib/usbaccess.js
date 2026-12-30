'use strict';
// Linux: a program of the user may open the Floor only where a rule of the system (udev) says so. The file and the one command that puts
// it in its place are in pack/linux; the package has them beside the program.
const fs = require('node:fs');
const path = require('node:path');

const RULE = '70-hx-unbound.rules', SCRIPT = 'allow-floor.sh';
const FOLDERS = ['/etc/udev/rules.d', '/run/udev/rules.d', '/usr/local/lib/udev/rules.d', '/usr/lib/udev/rules.d', '/lib/udev/rules.d'];

const installed = (there = fs.existsSync) => FOLDERS.some(folder => there(path.posix.join(folder, RULE)));
const quoted = word => `'${word.replace(/'/g, `'\\''`)}'`;
const command = folder => `sudo sh ${quoted(path.posix.join(folder, SCRIPT))}`;

// Whether this is the host's word that it may not use the Floor (NO_PERMISSION in hxhost/floorusb.py; tests/test_floorusb.py holds them together).
const DENIED = 'This PC does not let the editor use the Floor yet.';
const denied = text => text.startsWith(DENIED);

// The message box: {options, text}, text: what its first button copies. refused: the host may not use the Floor now. Else nobody knows
// here: another rule than ours may let it.
function box(folder, refused, there) {
  const text = command(folder), done = installed(there);
  return {text, options: {
    type: 'info', title: 'Access to the Floor', buttons: ['Copy the command', 'Close'], defaultId: 0, cancelId: 1, noLink: true,
    message: refused ? DENIED : done ? 'This PC lets the editor use the Floor.' : 'Does the editor find your Floor? Then nothing has to be done here.',
    detail: (done ? 'The rule for it is installed. ' + (refused ? 'Unplug the Floor\'s USB cable and plug it in again. If that does not help, install it again' : 'To install it again')
      : refused ? 'Linux wants a rule for that, once. To install it' : 'If it does not, Linux may want a rule for that, once. To install it') +
      `, type this in a terminal:\n\n${text}\n\nIt asks for your password. Then unplug the Floor's USB cable and plug it in again.`,
  }};
}

module.exports = {RULE, SCRIPT, installed, denied, command, box};
