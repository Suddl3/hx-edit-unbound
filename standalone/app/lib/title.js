'use strict';
// The window's title: which Floor is connected and its firmware, as the host said last (CONTRACT.md 1, `device`).
const NONE = {name: 'Helix Floor', connected: false, firmware: ''};
const title = ({name, connected, firmware}) => 'HX Unbound - ' + (connected ? `${name} connected, ${firmware ? 'firmware: ' + firmware : 'firmware not known'}` : `no ${name} connected`);
module.exports = {NONE, title};
