'use strict';
// first.html: what the host says of HX Edit's files (CONTRACT.md 11), what the window found on this PC, and the page's buttons.
const $ = id => document.getElementById(id);
const send = message => window.sheet.send(JSON.stringify(message));

for (const button of document.querySelectorAll('button[data-what]')) button.onclick = () => send({what: button.dataset.what});
window.sheet.listen(text => {
  const message = JSON.parse(text);
  if (message.what !== 'view') return;
  $('why').textContent = message.why;
  $('note').textContent = message.busy ? 'The installer is being read\u2026' : message.wrong;
  $('note').className = message.busy ? 'busy' : '';
  $('choose').disabled = $('use').disabled = message.busy;
  $('found').hidden = !message.found;
  $('driver').hidden = message.driver !== 'missing';
  $('maybe').hidden = message.driver !== 'unknown';
  $('elsewhere').hidden = message.windows;
});
