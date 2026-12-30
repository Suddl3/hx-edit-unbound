'use strict';
// A picture the user chose, made a PNG of at most 256 px in the temp folder (the library keeps only those). A page's own
// decoder reads it, so every kind the dialog offers works.
const fs = require('node:fs/promises');
const path = require('node:path');
const crypto = require('node:crypto');

const MOST = 256, LARGEST = 40e6;

const SHRINK = `(async (text, most) => {
  const bytes = Uint8Array.from(atob(text), c => c.charCodeAt(0));
  const image = await createImageBitmap(new Blob([bytes]));
  const scale = Math.min(1, most / Math.max(image.width, image.height));
  const canvas = new OffscreenCanvas(Math.max(1, Math.round(image.width * scale)), Math.max(1, Math.round(image.height * scale)));
  const to = canvas.getContext('2d');
  to.imageSmoothingQuality = 'high';
  to.drawImage(image, 0, 0, canvas.width, canvas.height);
  const made = new Uint8Array(await (await canvas.convertToBlob({type: 'image/png'})).arrayBuffer());
  let out = '';
  for (let at = 0; at < made.length; at += 32768) out += String.fromCharCode(...made.subarray(at, at + 32768));
  return btoa(out);
})`;

// contents: any page's; temp: the folder the host checks the picture is in (its own temp folder).
function shrinker(contents, temp) {
  return async file => {
    if ((await fs.stat(file)).size > LARGEST) throw new Error('the file is too large for a picture');
    const text = (await fs.readFile(file)).toString('base64');
    let made;
    try { made = await contents().executeJavaScript(`${SHRINK}(${JSON.stringify(text)}, ${MOST})`); }
    catch (_) { throw new Error('it is not a picture'); }
    const to = path.join(temp, 'workbench-picture-' + crypto.randomUUID().replaceAll('-', '') + '.png');
    await fs.writeFile(to, Buffer.from(made, 'base64'));
    return to;
  };
}

module.exports = {shrinker};
