'use strict';
// The keys the window itself takes (the pages do the rest: the browser's own are off), and the About words.
// On a Mac the Command key (meta) is what Ctrl is elsewhere.
function keyAction(given, platform = process.platform) {
  const mac = platform === 'darwin', input = mac ? {...given, control: given.meta, meta: given.control} : given;
  if (input.type !== 'keyDown' || input.isAutoRepeat || input.meta) return null;
  if (mac && input.control && !input.alt && !input.shift && input.key === ',') return 'preferences';
  if (input.alt) return !input.control && !input.shift && input.key === 'Enter' ? 'preferences' : null;
  if (!input.control && !input.shift && input.key === 'F1') return 'help';
  if (!input.control && !input.shift && input.key === 'F11') return 'fullscreen';
  const letter = String(input.key).toLowerCase();
  if (input.control && !input.shift && letter === 'q') return 'close';
  if (input.control && input.shift && letter === 'm') return 'command';
  if (input.control && input.shift && letter === 'g') return 'geq';
  if (input.control && input.shift && letter === 'f') return 'favourites';
  return null;
}

const KEYS = [['F1', 'help'], ['F11', 'full screen'], ['Ctrl+Q', 'close the editor'], ['Alt+Enter', 'preferences'], ['Ctrl+S', 'save the preset'],
              ['Ctrl+Z', 'undo'], ['Ctrl+Y, Ctrl+Shift+Z', 'redo'],
              ['Ctrl+Shift+S', 'save as'], ['Ctrl+X, Ctrl+C, Ctrl+V', 'cut, copy, paste the block'], ['Ctrl+Shift+C, Ctrl+Shift+V', 'copy, paste the snapshot'],
              ['Ctrl+1 to Ctrl+8', 'a snapshot'], ['Ctrl+Shift+L', 'preset list'], ['Ctrl+I', 'import presets'], ['Ctrl+E', 'export the preset'],
              ['Ctrl+Shift+E', 'export a bundle'], ['F2, Ctrl+R', 'rename the preset'], ['Delete', 'remove the selected block, or all those chosen'],
              ['Ctrl+A', 'choose all blocks (Ctrl+click: one more or less, Shift+click: a range, Escape: back to one)'],
              ['Ctrl+Alt+I, Ctrl+Alt+E', 'import, export the setlist (the left Alt)'], ['Ctrl+Shift+I', 'import a bundle'], ['Ctrl+Shift+R', 'rename the snapshot'],
              ['Ctrl+Shift+M', 'Command Center'], ['Ctrl+Shift+G', 'Global EQ'], ['Ctrl+Shift+F', 'favourites and IR names'], ['T', 'tap the tempo'],
              ['P, I, F', 'the presets, the IRs, the favourites'], ['Tab', 'the next panel; the arrow keys go within the chain or a list'],
              ['Enter', 'replace with what is lined up'], ['Escape', 'close a list, leave Focus Mode']];

// The same words with a Mac's names of the keys.
const named = (text, platform) => platform === 'darwin' ? text.replace(/the left Alt/g, 'Option').replace(/Ctrl\+Alt\+/g, 'Cmd+Option+').replace(/Ctrl/g, 'Cmd').replace(/^Alt\+Enter/, 'Cmd+,').replace(/^F11/, 'Ctrl+Cmd+F') : text;

const about = (version, platform = process.platform) => ({
  type: 'info', title: 'About HX Unbound', message: `HX Unbound, standalone editor ${version}`,
  detail: 'An unofficial editor for the Helix Floor. Not made or endorsed by Line 6.\nThird-party licences: the licenses folder of the program.\n\n' + KEYS.map(([key, what]) => `${named(key, platform)}: ${named(what, platform)}`).join('\n'),
  buttons: ['Close'],
});

const HELP = [
  ['No Floor found', 'Connect it by USB, switch it on, and close every other editor or program that uses it. The editor connects by itself.'],
  ['Changes and saving', 'A change is on the Floor at once. It is stored only when you save (File > Save Preset); until another preset is loaded, Edit > Undo takes it back.'],
  ['Your own defaults of a model', 'Edit > Reset Block Values puts the values of the selected block back to the factory\'s; its bypass, its assignments and the capture or IR it plays stay. Edit > Set User Default keeps the settings of the block, with its bypass and its cab, for every new block of that model you add or change to in this editor; assignments are not part of it. Edit > Restore Factory Default removes that and resets the block. These defaults are kept on this PC and in its backups. The ones of the Floor itself, set in the block\'s ACTION menu, are separate: this editor does not show or change them.'],
  ['Captures', 'Import .nam files in the NAM library, put one on the Floor, then drag it onto the chain.'],
  ['Before larger changes', 'File > Create Backup keeps every preset, IR, setting and favourite in one file, but not the captures in the Floor\'s store. File > Restore From Backup brings presets, IRs, settings, favourites and the user defaults of this editor back, all or a part.'],
  ['Firmware', 'It is installed with Line 6 Updater. If that resets the Floor\'s settings, the settings page offers to put yours back. Check for Updates, in the Help menu, says which release is the newest and opens its page; nothing is asked of the internet until you choose it.'],
  ['Your own choices', 'File > Preferences has the layout, the names and pictures of the gear, how presets are numbered, how IR files go in, and more.'],
  ['When something went wrong', 'What the editor noted is in the file editor.log: Help > Open Log Folder. It is made anew when it is full; the one before is editor.old.log.'],
  ['Keys', 'The Help menu has them under About HX Unbound.'],
];
// guide: HX Edit's own is on this PC: the second button opens it
const help = guide => ({
  type: 'info', title: 'Help', message: 'How the editor works', detail: HELP.map(([what, words]) => `${what}\n${words}`).join('\n\n') + (guide ? '\n\nThe guide of HX Edit\nIt describes HX Edit, whose functions this editor has; some are in other places here.' : ''),
  buttons: guide ? ['Close', 'Open HX Edit\'s guide'] : ['Close'], defaultId: 0, cancelId: 0,
});

module.exports = {keyAction, about, help};
