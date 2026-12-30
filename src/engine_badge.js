'use strict';
// The NAM block a capture's copy in the Floor's capture store plays in, as a small badge in front of its name: a short
// label on a chip of that block's own colour, the block's whole name in its tooltip. One look for the Workbench
// (workbench.html loads this file) and the library window (library_card.html has it inline): every list of store
// entries, captures or versions on a Floor whose store holds its Lite captures. Nothing on other Floors.
const ENGINE_BADGES = {full: ['Full', 'NAM A2 Full'], original: ['A2', 'NAM A2 Lite'], light16: ['L16', 'NAM Lite 16'],
                       light14: ['L14', 'NAM Lite 14'], pedal: ['Pedal', 'NAM Pedal']};
const ENGINE_BADGE_ORDER = ['original', 'light16', 'light14', 'pedal', 'full'];
const ENGINE_BADGE_CSS = '.eng { display: inline-block; margin-right: 5px; padding: 0 4px; border-radius: 4px; ' +
  'font: 700 9.5px/14px system-ui, sans-serif; font-style: normal; letter-spacing: .2px; text-align: center; ' +
  'vertical-align: 1px; color: #16131a; white-space: nowrap; } .eng + .eng { margin-left: -2px; } ' +
  '.eng-full { background: #e0a050; } .eng-original { background: #b98ae6; } .eng-light16 { background: #6fa8dc; } ' +
  '.eng-light14 { background: #7fd4c0; } .eng-pedal { background: #d9d47a; } ' +
  // (a version only on this PC: the same chip, outlined in its colour, dimmed)
  '.eng.eng-pc { background: transparent; box-shadow: inset 0 0 0 1px currentColor; opacity: .7; } ' +
  '.eng-pc.eng-full { color: #e0a050; } .eng-pc.eng-original { color: #b98ae6; } .eng-pc.eng-light16 { color: #6fa8dc; } ' +
  '.eng-pc.eng-light14 { color: #7fd4c0; } .eng-pc.eng-pedal { color: #d9d47a; }';
// A version's name on a Floor whose store holds its captures: the block that plays it (the original is the A2 Lite)
const ENGINE_STORE_NAMES = {full: 'Full', original: 'A2 Lite', light16: 'Lite 16', light14: 'Lite 14', pedal: 'Pedal'};

// {key, text, block, title} for a store variant (block: the block's name, as HX Edit and the Floor name it) ('full', 'original', 'light16', 'light14', 'pedal'), else null
function engineBadgeFacts(variant) {
  const badge = typeof variant === 'string' ? ENGINE_BADGES[variant] : null;
  return badge ? {key: variant, text: badge[0], block: badge[1], title: 'Plays in a ' + badge[1] + ' block'} : null;
}
// Badges in one order everywhere, whatever their store numbers: A2, L16, L14, Pedal, Full (ENGINE_BADGE_ORDER). models
// (row.floorModels) is not used for the order.
function engineBadgeOrder(keys, models) {
  return keys.filter(key => ENGINE_BADGES[key]).slice().sort((a, b) => ENGINE_BADGE_ORDER.indexOf(a) - ENGINE_BADGE_ORDER.indexOf(b));
}
// The variants a capture holds in the store, in that order
function engineBadgeKeys(models) {
  return engineBadgeOrder(ENGINE_BADGE_ORDER.filter(key => models && typeof models === 'object' && Number.isInteger(models[key])), models);
}
// The badge as an element (make: the page's element maker, (tag, class, text) => node), or null
function engineBadgeNode(variant, make, onlyHere = false) {
  const facts = engineBadgeFacts(variant);
  if (!facts) return null;
  const chip = make('i', 'eng eng-' + facts.key + (onlyHere ? ' eng-pc' : ''), facts.text);
  chip.title = facts.title + (onlyHere ? ' \u00b7 only on this PC' : '');
  if (typeof chip.setAttribute === 'function') chip.setAttribute('aria-label', chip.title);
  return chip;
}
// Every version a capture has, for its card: the original, each version kept on this PC (row.versions) and the Full
// where this Floor has the NAM A2 Full (full) and the capture can be one (row.fullCapable not false) or its Full is
// stored; [{key, onFloor}] in ENGINE_BADGE_ORDER (onFloor: that version is on the Floor: its own store file, or
// at the amp's number, row.floorNumbers).
function engineBadgeVersions(row, full) {
  const r = row && typeof row === 'object' ? row : {}, stored = r.floorNumbers || r.floorModels, models = stored && typeof stored === 'object' ? stored : {};
  const keys = ['original', ...(Array.isArray(r.versions) ? r.versions : []).map(v => v && v.key)];
  if ((full && r.fullCapable !== false) || Number.isInteger(models.full)) keys.push('full');
  return engineBadgeOrder([...new Set(keys)], models).map(key => ({key, onFloor: Number.isInteger(models[key])}));
}
// A version's badge, solid when it is on the Floor, outlined and dimmed when it is only on this PC
function engineBadgeNodeAt(variant, onFloor, make) { return engineBadgeNode(variant, make, !onFloor); }
// The badges' look, once per page
function engineBadgeStyle(doc) {
  if (!doc || doc.getElementById('engineBadgeStyle')) return;
  const style = doc.createElement('style');
  style.id = 'engineBadgeStyle'; style.textContent = ENGINE_BADGE_CSS;
  doc.head.append(style);
}

if (typeof module !== 'undefined' && module.exports) module.exports = {ENGINE_BADGES, ENGINE_STORE_NAMES, engineBadgeVersions, engineBadgeNodeAt, engineBadgeFacts, engineBadgeOrder, engineBadgeKeys, engineBadgeNode, engineBadgeStyle};
