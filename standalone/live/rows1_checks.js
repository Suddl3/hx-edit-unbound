// The rows rows1.js checks: [id, title, check(run, part)]. One file for each part of the window.
'use strict';
const {open} = require('./rows1_rig.js');

const {seed} = require('./rows4_seed.js');

const ROWS = [...require('./rows1_view.js'), ...require('./rows1_edit.js'), ...require('./rows1_settings.js'),
              ...require('./rows4_library.js'), ...require('./rows4_floor.js'),
              ...require('./rows4_files.js'), ...require('./rows4_rest.js'), ...require('./rows5_caps.js')];

// (seed: the scratch library and files of the check's own, made anew at every run)
const {sweep} = require('./rows4_floor.js');     // (what a row left on the Floor)

module.exports = {open, ROWS, seed, sweep};
