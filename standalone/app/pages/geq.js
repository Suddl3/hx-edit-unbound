'use strict';
// The Global EQ of the command page: the settings' sliders and the response curve. The curve is this editor's own
// arithmetic for three peaks and two second-order cuts: the Floor's slopes are not known.
const EqView = (() => {
  const PACE = 120;                     // ms between the values of one slider on their way
  const RATE = 48000, TOP = 15, LOW = 20, HIGH = 20000, WIDE = 800, TALL = 220;
  const APPLY = 202, ON = 203;
  const BANDS = [
    {name: 'Low Cut', controls: [[199, 'Frequency', 'lowCut']]},
    {name: 'Low Peak', controls: [[190, 'Frequency', 'frequency'], [191, 'Q', 'q'], [192, 'Gain', 'gain']]},
    {name: 'Mid Peak', controls: [[193, 'Frequency', 'frequency'], [194, 'Q', 'q'], [195, 'Gain', 'gain']]},
    {name: 'High Peak', controls: [[196, 'Frequency', 'frequency'], [197, 'Q', 'q'], [198, 'Gain', 'gain']]},
    {name: 'High Cut', controls: [[200, 'Frequency', 'highCut']]},
    {name: 'Output', controls: [[201, 'Level', 'gain']]},
  ];
  const LOGARITHMIC = ['frequency', 'lowCut', 'highCut'];
  const lowOff = f => f < 20, highOff = f => f > 20000.1;       // HX Edit's own thresholds

  const hertz = f => f < 1000 ? f.toFixed(0) + ' Hz' : (f / 1000).toFixed(1) + ' kHz';
  const text = {
    frequency: hertz,
    lowCut: f => lowOff(f) ? 'Off' : hertz(f),
    highCut: f => highOff(f) ? 'Off' : hertz(f),
    q: q => q.toFixed(1),
    gain: g => (g > 0.05 ? '+' : '') + (Math.abs(g) < 0.05 ? 0 : g).toFixed(1) + ' dB',
  };

  // A logarithmic slider's place, 0..1000, and back; the ends are the range's own numbers.
  const placeOf = (f, lo, hi) => Math.round(1000 * Math.log(f / lo) / Math.log(hi / lo));
  function atPlace(place, lo, hi) {
    if (place <= 0) return lo;
    if (place >= 1000) return hi;
    const f = lo * Math.pow(hi / lo, place / 1000);
    const round = f < 1000 ? Math.round(f) : Math.round(f / 100) * 100;
    return highOff(round) ? hi : lowOff(round) ? lo : Math.min(hi, Math.max(lo, round));
  }

  // The gain in dB of one second-order section at f.
  function section(b, a, f) {
    const w = 2 * Math.PI * f / RATE;
    const size = c => Math.hypot(c[0] + c[1] * Math.cos(w) + c[2] * Math.cos(2 * w), c[1] * Math.sin(w) + c[2] * Math.sin(2 * w));
    return 20 * Math.log10(Math.max(size(b), 1e-12) / size(a));
  }
  function peak(f, centre, q, gain) {
    const w = 2 * Math.PI * centre / RATE, alpha = Math.sin(w) / (2 * q), amount = Math.pow(10, gain / 40), c = -2 * Math.cos(w);
    return section([1 + alpha * amount, c, 1 - alpha * amount], [1 + alpha / amount, c, 1 - alpha / amount], f);
  }
  function cut(f, corner, high) {
    const w = 2 * Math.PI * corner / RATE, alpha = Math.sin(w) / Math.SQRT2, cos = Math.cos(w);
    const b = high ? [(1 + cos) / 2, -(1 + cos), (1 + cos) / 2] : [(1 - cos) / 2, 1 - cos, (1 - cos) / 2];
    return section(b, [1 + alpha, -2 * cos, 1 - alpha], f);
  }
  // values: {setting: value}. The response at f in dB, without the Level.
  function response(values, f) {
    let db = 0;
    for (const first of [190, 193, 196]) db += peak(f, values[first], values[first + 1], values[first + 2]);
    if (!lowOff(values[199])) db += cut(f, values[199], true);
    if (!highOff(values[200])) db += cut(f, values[200], false);
    return db;
  }

  // send({what, id, value}) asks the host; el is the page's element maker.
  function make(send, el) {
    let held = null;                    // the host's last word
    const shown = {};                   // the values as they are drawn: the host's, or those being dragged
    const sliders = new Map(), flights = new Map();
    let dragged = null;

    function post(id, value) { send({what: 'set', id, value}); }
    // The first value at once, then at most one each PACE, and the last one always.
    function ask(id, value) {
      let flight = flights.get(id);
      if (!flight) {
        flight = {sent: value, next: value};
        flights.set(id, flight);
        post(id, value);
        flight.timer = setInterval(() => {
          if (flight.next !== flight.sent) { flight.sent = flight.next; post(id, flight.sent); return; }
          clearInterval(flight.timer);
          flights.delete(id);
          render(id);
        }, PACE);
      } else flight.next = value;
    }
    function release(id) {
      const flight = flights.get(id);
      if (flight && flight.next !== flight.sent) { flight.sent = flight.next; post(id, flight.sent); }
      if (dragged === id) dragged = null;
      if (!flights.has(id)) render(id);
    }

    function slider(id, name, kind) {
      const log = LOGARITHMIC.includes(kind);
      const input = el('input', {type: 'range', min: 0, max: 1000, step: log ? 1 : 0.1});
      input.dataset.setting = id;
      const number = el('output', {});
      input.oninput = () => {
        const [lo, hi] = held.ranges[id];
        const value = log ? atPlace(Number(input.value), lo, hi) : Math.min(hi, Math.max(lo, Math.round(Number(input.value) * 10) / 10));
        dragged = id;
        shown[id] = value;
        number.textContent = text[kind](value);
        draw();
        ask(id, value);
      };
      input.onchange = input.onpointerup = input.onblur = () => release(id);
      sliders.set(id, {input, number, kind, log});
      return el('label', {className: 'eqControl'}, el('span', {}, name), input, number);
    }

    function render(id) {
      const made = sliders.get(id);
      if (!made || !held || dragged === id || flights.has(id)) return;
      const [lo, hi] = held.ranges[id], value = held.values[id];
      if (!made.log) Object.assign(made.input, {min: lo, max: hi});
      made.input.value = made.log ? placeOf(value, lo, hi) : value;
      made.number.textContent = text[made.kind](value);
      shown[id] = value;
      draw();
    }

    const NS = 'http://www.w3.org/2000/svg';
    const shape = (name, attributes) => {
      const made = document.createElementNS(NS, name);
      for (const [key, value] of Object.entries(attributes)) made.setAttribute(key, value);
      return made;
    };
    const across = f => WIDE * Math.log(f / LOW) / Math.log(HIGH / LOW);
    const down = db => TALL / 2 - db * (TALL / 2) / TOP;
    const plot = shape('svg', {viewBox: `0 0 ${WIDE} ${TALL}`, preserveAspectRatio: 'none', id: 'eqPlot'});
    for (const f of [50, 100, 200, 500, 1000, 2000, 5000, 10000]) plot.append(shape('path', {class: 'grid', d: `M${across(f)} 0V${TALL}`}));
    for (const db of [-12, -6, 0, 6, 12]) plot.append(shape('path', {class: db ? 'grid' : 'grid zero', d: `M0 ${down(db)}H${WIDE}`}));
    const curve = shape('path', {class: 'curve', id: 'eqCurve'});
    plot.append(curve);
    function draw() {
      if (Object.keys(shown).length < 11) return;
      const points = [];
      for (let x = 0; x <= WIDE; x += 4) {
        const db = response(shown, LOW * Math.pow(HIGH / LOW, x / WIDE));
        points.push(`${x} ${down(Math.max(-TOP - 3, Math.min(TOP + 3, db))).toFixed(1)}`);
      }
      curve.setAttribute('d', 'M' + points.join('L'));
    }

    const apply = el('select', {id: 'eqApply'}, ...['1/4"', 'XLR', '1/4"+XLR'].map((name, n) => el('option', {value: n + 1}, name)));
    apply.onchange = () => post(APPLY, Number(apply.value));
    const on = el('button', {id: 'eqOn'});
    on.onclick = () => post(ON, !held.values[ON]);
    const reset = el('button', {id: 'eqReset'}, 'Reset');
    reset.onclick = () => send({what: 'reset'});
    const bands = BANDS.map(band => el('section', {}, el('h2', {}, band.name), ...band.controls.map(([id, name, kind]) => slider(id, name, kind))));
    const element = el('div', {id: 'eq'},
      el('p', {className: 'note'}, 'Stored on the Floor at once: there is no Undo. The curve is an approximation.'),
      el('div', {className: 'eqTop'}, el('label', {}, el('span', {}, 'Apply EQ'), apply), on, reset),
      plot, el('div', {className: 'eqBands'}, ...bands));

    function update(geq) {
      held = geq;
      apply.value = geq.values[APPLY];
      on.textContent = geq.values[ON] ? 'On' : 'Off';
      plot.classList.toggle('off', !geq.values[ON]);
      for (const id of sliders.keys()) render(id);
    }
    return {element, update};
  }

  return {make, response, atPlace, placeOf, text, PACE};
})();
if (typeof module !== 'undefined') module.exports = EqView;
