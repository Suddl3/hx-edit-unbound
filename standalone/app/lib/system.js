'use strict';
// Which system this is, as process.platform says it. HXU_SYSTEM: tests off the screen say another one, for its keys and its menu.
const SYSTEM = process.env.HXU_OFFSCREEN && process.env.HXU_SYSTEM || process.platform;

// The pages are laid out for Windows' own font. Others are wider at the same size, and words would be cut off: they are drawn
// so that small letters are 0.46 of the size high (that font's: 0.5). With this Ubuntu's and Noto Sans' text fits at every width; a Mac's DIN has no narrow cut either.
const FONT_CSS = SYSTEM === 'win32' ? '' : '* { font-size-adjust: 0.46 !important; }';

module.exports = {SYSTEM, FONT_CSS, FOR_PRELOAD: '--hxu-system=' + SYSTEM};
