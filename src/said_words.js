'use strict';
// Words that come and go in one box of a page (its toast, its line of notices), where several can be said close together. New ones stand
// under those shown for less than two seconds; the same words stand there once, and what is only on its way ("3 of 40...") goes for
// whatever is said next. The oldest go when there are more than four, or when the box would come nearer than `below` px to the window's
// lower edge (the standalone editor's strip of what is wrong lies there). Returns how long they are to be read, in ms. The box itself holds
// it all: emptied or hidden, nothing old comes back.
function sayWords(box, words, below = 80) {
  const text = String(words || ''), now = Date.now();
  const young = line => now - line.dataset.at < 2000 && !/(\.\.\.|\u2026)$/.test(line.textContent) && line.textContent !== text;
  const kept = box.hidden || !text ? [] : [...box.children].filter(young).slice(-3);
  box.hidden = !text;
  if (!text) { box.replaceChildren(); return 0; }
  const line = document.createElement('div');
  line.textContent = text; line.dataset.at = now;
  box.replaceChildren(...kept, line);
  while (box.children.length > 1 && box.getBoundingClientRect().bottom > innerHeight - below) box.children[0].remove();
  return 4000 + 2000 * box.children.length;
}
