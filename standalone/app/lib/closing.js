'use strict';
// The question before the window closes with something of the loaded preset not saved, from the host's state (CONTRACT.md 1): [message, detail],
// or null. The Floor keeps what was changed in the preset, its metronome too; a typed name and a new look are on this PC only.
const FLOOR_KEEPS = 'until another preset is loaded or it is switched off.';

function closing({unsaved, presetUnsaved, metronomeUnsaved, pendingName, lookUnsaved}) {
  const lost = [pendingName && 'new name', lookUnsaved && 'new look'].filter(Boolean), [are, they, them] = lost.length > 1 ? ['are', 'They', 'them'] : ['is', 'It', 'it'];
  const floor = presetUnsaved === true || metronomeUnsaved === true || unsaved === true && !lost.length;
  if (!lost.length) return floor ? ['This preset has changes that are not saved.', 'Closing the editor does not lose them: the Floor keeps them ' + FLOOR_KEEPS] : null;
  if (!floor) return [`The ${lost.join(' and the ')} of this preset ${are} not saved.`, `${they} ${are} lost when the editor closes. Save the preset to keep ${them}.`];
  return ['This preset has changes that are not saved.',
    `Its ${lost.join(' and its ')} ${are} lost when the editor closes: save the preset to keep ${them}. The Floor keeps the other changes ${FLOOR_KEEPS}`];
}

module.exports = {closing};
