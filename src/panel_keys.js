'use strict';
// The Workbench by the keyboard, where its host has HX Edit's keys (state.canMenu; the tempo: state.canSetTempo). Loaded by
// workbench.html, whose top-level names it uses.
//   T          taps the tempo
//   P, I, F    the presets, the IRs, the favourites: shown, with the keys in their list
//   Tab        from one panel to the next: the chain, a drawer's list and the list of presets are one stop each. In the other
//              panels it goes from control to control
//   arrows     within such a stop; in the chain a block reached is selected
const PanelKeys = (() => {
  const STOPS = ['#board', '#drawer .caplist', '#drawer .prows', '#presetList'], ROW = 40;
  const shownAt = node => node.offsetParent !== null && getComputedStyle(node).visibility !== 'hidden';
  const buttons = stop => [...stop.querySelectorAll('button:enabled')].filter(shownAt);
  const stops = () => STOPS.flatMap(name => [...document.querySelectorAll(name)]);
  const start = all => all.find(b => b.matches('.on, .cur')) || all[0];
  const middle = node => { const r = node.getBoundingClientRect(); return {x: r.left + r.width / 2, y: r.top + r.height / 2}; };

  // The next one of the chain in a direction: along its lane, or the nearest of the next lane
  function beside(all, from, key) {
    const at = middle(from), across = key === 'ArrowLeft' || key === 'ArrowRight', sign = key === 'ArrowRight' || key === 'ArrowDown' ? 1 : -1;
    const away = all.filter(b => b !== from).map(b => ({b, x: (middle(b).x - at.x), y: (middle(b).y - at.y)}));
    if (across) return away.filter(o => Math.abs(o.y) < ROW && o.x * sign > 0).sort((a, b) => a.x * sign - b.x * sign).map(o => o.b)[0];
    const there = away.filter(o => o.y * sign >= ROW), next = Math.min(...there.map(o => o.y * sign));
    return there.filter(o => o.y * sign < next + ROW).sort((a, b) => Math.abs(a.x) - Math.abs(b.x)).map(o => o.b)[0];
  }
  function arrow(e) {
    const stop = stops().find(s => s.contains(e.target)) || (e.target === document.body ? $('board') : null);
    if (!stop) return false;
    const all = buttons(stop), from = all.includes(e.target) ? e.target : null, chain = stop.id === 'board', step = {ArrowUp: -1, ArrowDown: 1}[e.key];
    if (!all.length || !chain && !step) return false;
    const to = !from ? start(all) : chain ? beside(all, from, e.key) : all[all.indexOf(from) + step];
    if (to) {
      to.focus();
      const block = chain && to.dataset.id && state.blocks.find(b => b.dsp === Number(to.dataset.dsp) && b.id === to.dataset.id);
      if (block) pickBlock(block);
    }
    return true;
  }
  // The browser goes to the next stop by itself: for that moment only one button of each stop, or none of the one it leaves, can be reached
  function tab(e) {
    const passed = stops().flatMap(stop => { const all = buttons(stop), one = stop.contains(e.target) ? e.target : start(all); return all.filter(b => b !== one && b.tabIndex === 0); });
    for (const b of passed) b.tabIndex = -1;
    setTimeout(() => { for (const b of passed) b.tabIndex = 0; }, 0);
  }
  function drawer(name) {
    if (workbenchPlaces(layout, view).drawer !== name) setView('rail', name);
    const all = [...document.querySelectorAll('#drawer .caplist, #drawer .prows')].flatMap(buttons);
    if (all.length) start(all).focus(); else document.querySelector('#drawer input')?.focus();
  }
  const LETTERS = {p: () => drawer('presets'), i: () => drawer('irs'), f: () => ask('menuEntry', 'favourites')};

  // Whether the key was one of these
  function take(e) {
    if (!visible || !state || e.defaultPrevented || e.ctrlKey || e.altKey || e.metaKey || typingIn(e.target) || e.target.tagName === 'SELECT' || naming || document.querySelector('.modal')) return false;
    if (e.key === 'Tab') { if (state.canMenu) tab(e); return false; }
    const letter = String(e.key).toLowerCase();
    if (e.shiftKey) return false;
    if (letter === 't' && state.canSetTempo) { if (!e.repeat) tapTempo(); }
    else if (!state.canMenu) return false;
    else if (Object.hasOwn(LETTERS, letter)) { if (!e.repeat && state.preset) LETTERS[letter](); }
    else if (!/^Arrow/.test(e.key) || !arrow(e)) return false;
    e.preventDefault();
    return true;
  }
  // Around a redraw of a stop: the button that had the keys has them again. Use: const again = PanelKeys.keep(box); ...; again();
  const same = b => b.dataset.place !== undefined ? JSON.stringify([b.dataset.dsp, b.dataset.lane, b.dataset.place, b.classList.contains('between')]) : b.textContent;
  function keep(box) {
    const had = document.activeElement;
    if (!state || !state.canMenu || had.tagName !== 'BUTTON' || !box.contains(had)) return () => {};
    const which = same(had);
    return () => { if (!had.isConnected) [...box.querySelectorAll('button')].find(b => same(b) === which)?.focus({preventScroll: true}); };
  }
  return {take, keep};
})();
