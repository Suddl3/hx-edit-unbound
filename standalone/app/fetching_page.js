'use strict';
// fetching.html: how far a download of tools is, and its Cancel (lib/fetching.js).
window.sheet.listen(text => { document.getElementById('text').textContent = text; });
document.getElementById('stop').onclick = () => window.sheet.send('stop');
