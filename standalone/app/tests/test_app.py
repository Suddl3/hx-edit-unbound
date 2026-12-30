"""The Electron app's own tests (node, playwright), and the contract against the code it describes."""
from pathlib import Path
import re
import shutil
import subprocess

import pytest

APP = Path(__file__).resolve().parents[1]
SRC = APP.parents[1] / 'src'
CONTRACT = (APP.parent / 'CONTRACT.md').read_text(encoding='utf-8')
NODE = shutil.which('node')


def read(name):
    return (SRC / name).read_text(encoding='utf-8')


def documented(name):
    return re.search(r'`[^`\n]*\b' + re.escape(name) + r'\b[^`\n]*`', CONTRACT) is not None


@pytest.mark.skipif(not NODE or not (APP / 'node_modules' / 'electron' / 'dist').is_dir(), reason='npm install not done in standalone/app')
def test_the_window():
    result = subprocess.run([NODE, '--test', '--test-concurrency=1', *(str(p) for p in sorted((APP / 'tests').glob('*.test.js')))],
                            cwd=APP, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=300)
    assert result.returncode == 0, result.stdout[-6000:] + result.stderr[-2000:]


def test_every_message_of_the_pages_is_in_the_contract():
    names = set()
    for page in ('workbench.html', 'focus_view.html', 'pane_controls.js', 'amp_send.js', 'snapshot_amps.js'):
        names |= set(re.findall(r"\b(?:ask|chainAsk|askUndo)\('([A-Za-z]+)'", read(page)))
    names |= set(re.findall(r"\bsend\('([A-Za-z]+)'", read('metronome.js')))
    assert len(names) > 40
    assert sorted(n for n in names if not documented(n)) == []


def test_every_type_the_pages_take_is_in_the_contract():
    types = set(re.findall(r"message\.type === '([A-Za-z]+)'", read('workbench.html') + read('focus_view.html')))
    assert len(types) > 15
    assert sorted(t for t in types if f'| `{t}`' not in CONTRACT) == []


def test_every_field_of_the_state_is_in_the_contract():
    fields = set(re.findall(r'\bstate\.([A-Za-z0-9]+) = ', read('focus_view.js')))
    read_by_pages = set(re.findall(r'\bstate\.([A-Za-z0-9]+)\b', read('workbench.html') + read('focus_view.html')))
    assert len(fields) > 30
    state = CONTRACT[CONTRACT.index('## 5. `state`'):CONTRACT.index('## 6.')]
    assert sorted(f for f in fields | read_by_pages if f'`{f}`' not in state) == []
