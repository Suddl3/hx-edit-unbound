'use strict';
// The default picture of a NAM capture that has none of its own: a plain line drawing of its kind of gear (an amp head,
// a combo, a cab, a pedal, a waveform for anything else) inside a thin dashed frame, so it never passes for a photo of
// real gear. Our own artwork, drawn here: no picture from Line 6 or anyone else. One helper for every view (the
// Workbench's chain, Captures drawer, library cards and list, block panel and Focus Mode load this file; the library
// window, library_card.html, has it inline): a picture the capture has, or the user chose, always comes before it.
const GENERIC_PICTURE_KINDS = ['amp', 'combo', 'cab', 'pedal', 'other'];
const GENERIC_PICTURE_DRAWINGS = {
  // an amp head: handle on top, a row of knobs, the panel below
  amp: '<rect x="14" y="42" width="100" height="50" rx="6"/><path d="M42 42v-7q0-5 5-5h34q5 0 5 5v7"/>' +
       '<circle cx="34" cy="58" r="5"/><circle cx="52" cy="58" r="5"/><circle cx="70" cy="58" r="5"/><circle cx="88" cy="58" r="5"/>' +
       '<path d="M26 76h76M26 84h76"/>',
  // a combo: a control strip over the speaker
  combo: '<rect x="22" y="22" width="84" height="84" rx="6"/><path d="M22 44h84"/>' +
         '<circle cx="40" cy="33" r="4"/><circle cx="56" cy="33" r="4"/><circle cx="72" cy="33" r="4"/><circle cx="88" cy="33" r="4"/>' +
         '<circle cx="64" cy="76" r="20"/><circle cx="64" cy="76" r="6"/>',
  // a cab: four speakers in a box
  cab: '<rect x="22" y="22" width="84" height="84" rx="5"/><circle cx="44" cy="44" r="14"/><circle cx="84" cy="44" r="14"/>' +
       '<circle cx="44" cy="84" r="14"/><circle cx="84" cy="84" r="14"/><circle cx="44" cy="44" r="3"/><circle cx="84" cy="44" r="3"/>' +
       '<circle cx="44" cy="84" r="3"/><circle cx="84" cy="84" r="3"/>',
  // a pedal: two knobs, a light, the footswitch
  pedal: '<rect x="36" y="14" width="56" height="100" rx="8"/><circle cx="52" cy="34" r="7"/><circle cx="76" cy="34" r="7"/>' +
         '<circle cx="64" cy="56" r="3"/><circle cx="64" cy="88" r="13"/>',
  // anything else: a waveform
  other: '<path d="M24 64h0M32 56v16M40 46v36M48 58v12M56 34v60M64 50v28M72 40v48M80 56v16M88 48v32M96 58v12M104 64h0"/>',
};
const GENERIC_PICTURE_PREFIX = 'data:image/svg+xml,';
const GENERIC_PICTURE_STYLE = 'fill="none" stroke="#a79fc9" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"';

// The kind of drawing for a kind of capture: the picker's name ("NAM Amp + cab"), a library gear ("amp-pedal-cab", "Cab
// capture") or a block's kind; anything unknown (or nothing) is 'other'.
function genericPictureKind(kind) {
  const words = String(kind == null ? '' : kind).toLowerCase();
  const amp = /amp|combo/.test(words), cab = /cab|combo|\bir\b/.test(words);
  if (amp && cab) return 'combo';
  if (cab) return 'cab';
  if (/pedal|drive/.test(words)) return 'pedal';
  if (amp) return 'amp';
  return 'other';
}
const genericPictureCache = {};
// The drawing as a data: URI (an <img> src), for a kind of capture (genericPictureKind)
function genericPictureUrl(kind) {
  const key = genericPictureKind(kind);
  if (!genericPictureCache[key]) {
    const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 128 128"><rect x="5" y="5" width="118" height="118" rx="14" ' +
      'fill="none" stroke="#6f6a8c" stroke-width="1.5" stroke-dasharray="4 5"/><g ' + GENERIC_PICTURE_STYLE + '>' +
      GENERIC_PICTURE_DRAWINGS[key] + '</g></svg>';
    genericPictureCache[key] = GENERIC_PICTURE_PREFIX + encodeURIComponent(svg);
  }
  return genericPictureCache[key];
}
const isGenericPicture = url => typeof url === 'string' && url.startsWith(GENERIC_PICTURE_PREFIX);
// A capture's pictures, best first: the ones it has (urls) and, last, the generic one of its kind. null (no capture, as
// an empty NAM A2 Full: it keeps its stock block picture) gets none.
function genericCapturePictures(taken, urls, kind) {
  const list = (Array.isArray(urls) ? urls : []).filter(url => !isGenericPicture(url));
  return taken ? list.concat(genericPictureUrl(kind)) : list;
}
// A list of pictures with the generic ones last, whatever order the list was built or reversed in
function genericPicturesLast(urls) {
  const list = Array.isArray(urls) ? urls : [];
  return list.filter(url => !isGenericPicture(url)).concat(list.filter(isGenericPicture));
}
