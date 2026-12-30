'use strict';
// Windows: whether Line 6's USB driver is on this PC. The editor's link is the Floor's interface 0, for which their package l6winusb.inf is
// (l6helix.inf, with the service l6Helix, is only its sound). Windows keeps every installed package in a folder of its own that all may read.
const fs = require('node:fs/promises');
const path = require('node:path');

const STORE = path.join(process.env.SystemRoot || 'C:\\Windows', 'System32', 'DriverStore', 'FileRepository');

// 'there', 'missing', or 'unknown' where that folder cannot be read.
async function usbDriver(store, files = fs) {
  try {
    const names = await files.readdir(store);
    return names.some(name => /^l6winusb\.inf_/i.test(name)) ? 'there' : names.length ? 'missing' : 'unknown';
  } catch (_) { return 'unknown'; }
}

module.exports = {STORE, usbDriver};
