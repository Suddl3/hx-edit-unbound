'use strict';

// Imports into HX Edit's User IR list, on both platforms: the gate every import batch passes before HX Edit starts a
// transfer (the NAM tab's Import, the TONE3000 import, IR imports and drops that carry captures), the file dialog's
// captures, and drops of captures. What is the same everywhere is here; how each build reaches it is its import api:
// createNamImportApiWin() (native_win.js) or createNamImportApiMac() (native_mac.js), handed to installNamImport.
//
// The api, shared by both platforms:
//   irRow(list, index), irList(controller), rowUsed(row)    the IR list's rows (the view reads them through getIrRow)
//   onImportBatch(gate)      gate(controller, batch, first, run) runs instead of HX Edit's import entry;
//                            run(first, files) starts HX Edit's own import (files: as given, or converted in place)
//   batchFiles(batch)        the batch's file paths ([] when empty); throws when it cannot be read
//   convertsInBatch          whether run() can hand HX Edit other files than the batch's (macOS: its L6Strings are
//                            rewritten; Windows: captures are converted before the batch, in the dialog or the drop)
//   onImportDone(done)       done(controller) as HX Edit's import ends; it returns what to run after
//   onFileDialog(dialog)     HX Edit's import dialog: dialog.plan(), dialog.chosen(...) and dialog.cancelled(...)
//                            below (cancelled: where the platform learns a cancel apart from chosen, macOS)
//   onDrop(drop)             drags into the IR list: drop.convert(files) gives the converted files, or null
//   alert(text, title)       an error notice

// The NAM tab's import in progress (the IR controller it runs on), and the TONE3000 import (nam_view importPreview).
let namImportController = NULL;
let toneImport = null;
// TONE3000 auditions always use the last User IR; NAM imports and saves stay in 1–127.
const AUDITION_SLOT = 128;
// HX Edit's IR list rows by index, and whether a row holds an IR; set by installNamImport (nam_view and tone_view
// read rows through getIrRow too).
let getIrRow = () => NULL;
let irRowUsed = () => true;

const isCapture = file => /\.nam$/i.test(file);

// The first of count consecutive free slots in 1–127 (zero-based), or -1.
function firstFreeSlot(list, count) {
  if (list.isNull()) return -1;
  let available = 0;
  for (let slot = 0; slot < AUDITION_SLOT - 1; slot++) {
    const row = getIrRow(list, slot);
    available = !row.isNull() && !irRowUsed(row) ? available + 1 : 0;
    if (available === count) return slot - count + 1;
  }
  return -1;
}

function checkToneImport(files, transfer) {
  const supplied = transfer.supplied === true;
  const exact = files.length === 1 && typeof files[0] === 'string' && typeof transfer.file === 'string' &&
    files[0].toLowerCase() === transfer.file.toLowerCase();
  const reason = files.length !== 1 ? 'file-count' : !supplied ? 'dialog-not-supplied' :
    !exact ? 'file-path-mismatch' : 'accepted';
  // Structural diagnostics only: no filenames, paths, URLs, or capture content.
  send({type: 'toneTrace', phase: 'import-batch-check', reason,
    fileCount: files.length, dialogSupplied: supplied, pathMatches: exact});
  if (reason !== 'accepted') throw new Error('HX Edit returned a different file for the TONE3000 import.');
}

function requestImport(payload) {
  let reply;
  send(payload);
  recv('converted', message => { reply = message.payload; }).wait();
  if (reply.error) throw new Error(reply.error);
  return reply;
}

function installNamImport(api = createNamImportApiWin()) {
  getIrRow = api.irRow;
  irRowUsed = api.rowUsed;

  api.onImportDone(controller => {
    const nam = controller.equals(namImportController);
    return () => {
      if (!nam) return;
      namImportController = NULL;
      namView.refreshProfiles(controller);
    };
  });

  // Import button and file drop converge here with the complete batch and its actual zero-based destination. Reject
  // before HX Edit starts any transfers.
  api.onImportBatch((controller, batch, first, run) => {
    let files;
    try {
      files = api.batchFiles(batch);
      if (!files.length) return;
      const list = api.irList(controller);
      if (list.isNull()) throw new Error('Could not read the import batch.');
      const namOnly = controller.equals(namImportController);
      if (namOnly) {
        first = toneImport ? toneImport.slot - 1 : firstFreeSlot(list, files.length);
        if (first < 0) throw new Error('There are not enough consecutive free User IR slots for this batch.');
      }
      if (first < 0 || files.length > 128 || first + files.length > 128) {
        throw new Error('Select enough consecutive slots within User IR 1–128.');
      }
      const occupied = [];
      for (let i = 0; i < files.length; i++) {
        const row = getIrRow(list, first + i);
        if (row.isNull()) throw new Error('Could not read the file or destination slot.');
        if (irRowUsed(row)) occupied.push(first + i + 1);
      }
      const captures = files.filter(isCapture).length;
      send({ type: 'toneTrace', reason: 'import-batch', namOnly, tone: !!toneImport, files: files.length, captures });
      if (captures && !(namOnly && toneImport)) {
        if (!api.convertsInBatch) {
          throw new Error('HX Edit received the original .nam files instead of the converted ones. ' +
            'Import fewer files at once or use the NAM tab Import.');
        }
        const converted = requestImport({ type: 'convert', files }).files;
        if (!Array.isArray(converted) || converted.length !== files.length) {
          throw new Error('The converted captures do not match the files HX Edit was given.');
        }
        files = converted;
      }
      if (namOnly && toneImport) checkToneImport(files, toneImport);
      const { profiles } = requestImport({ type: 'validateImport', files, firstSlot: first + 1, occupied, namOnly });
      if (namOnly && toneImport) {
        toneImport.name = profiles[first + 1];
      } else {
        namView.trackImport(first + 1, files.length, profiles);
      }
    } catch (error) {
      if (controller.equals(namImportController) && toneImport) {
        toneImport.error = String(error.message);
        return;
      }
      // HX Edit never starts this import, so its completion hook will not reset the NAM tab.
      if (controller.equals(namImportController)) namImportController = NULL;
      namView.refreshProfiles(controller);
      api.alert(String(error.message), 'HX Edit Unbound Import');
      return;
    }
    run(first, files);
    namView.refreshProfiles(controller);
  });

  api.onFileDialog({
    // Which dialog this is: the NAM tab's (nam), and the TONE3000 import to supply in place of showing it, if any.
    plan() {
      const nam = !namImportController.isNull();
      return { nam, tone: nam && toneImport && !toneImport.supplied ? toneImport : null };
    },
    // What the user chose: the files to give HX Edit in its place (captures converted; the Python side may show the
    // mode chooser first, centred on owner), or null when the user cancelled there.
    chosen(selected, { nam, multiple, owner }) {
      send({ type: 'toneTrace', reason: 'import-dialog', nam, multiple, files: selected.length,
        captures: selected.filter(isCapture).length });
      if (!selected.some(isCapture)) return selected;
      const reply = requestImport({ type: 'convert', files: selected, ask: true, owner });
      return reply.cancelled ? null : reply.files;
    },
    // The dialog was closed with no file picked (macOS: HX Edit's dialog ends later, apart from the import; Windows
    // learns it from the dialog's own answer and never calls this). Frees the NAM tab, or ends the TONE3000 import
    // through its error (tone_macos releases it).
    cancelled(controller) {
      const nam = !namImportController.isNull() && controller.equals(namImportController);
      send({ type: 'toneTrace', reason: 'import-dialog-cancelled', nam, tone: nam && !!toneImport });
      if (!nam) return;
      if (toneImport) {
        toneImport.error = 'No file was picked for the TONE3000 import.';
        return;
      }
      namImportController = NULL;
      namView.refreshProfiles(controller);
    },
  });

  const convertedDrags = new Map(); // dragged paths -> converted paths, for this session
  api.onDrop({
    convert(files) {
      if (!files.some(isCapture)) return null;
      const key = files.join('\n');
      if (!convertedDrags.has(key)) convertedDrags.set(key, requestImport({ type: 'convert', files }).files);
      return convertedDrags.get(key);
    },
  });
  return api;
}
