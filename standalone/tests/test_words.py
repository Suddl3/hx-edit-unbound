"""No text a player can see speaks of HX Edit as the running program: every text of the pages and the host, put through
the program's table (app/lib/words.json) as app/lib/words.js does it, may name HX Edit only as ALLOWED says."""
import ast
import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

import editor_doubles  # noqa: F401, I001  (first: it finds the editor's modules)
import pytest
from hxhost import releases, words
from hxhost.pages import Pages
from hxhost.session import NO_FLOOR

STANDALONE = Path(__file__).parents[1]
SRC, PARTS = STANDALONE.parent / 'src', STANDALONE / 'parts'
APP = STANDALONE / 'app'
SHARED = 'https://app.focus.example/'    # where the program's own pages find the scripts of src/
NAME = 'HX Edit'
NOT_RUN = {'link_proxy',            # builds the library HX Edit loads; this program has its own link
           'tone_browser'}          # HX Edit Unbound's browser helper; here the site is app/lib/tone.js

# (what may stand, why)
ALLOWED = [
    ('that HX Edit Unbound downloaded', 'its training tools, used from there'),
    ('HX Edit NAM', 'the folder of the NAM library'),
    ('Line6\\HX Edit', 'the installed program\'s folder'),
    ('HX Edit.exe', 'the installed program\'s file'),
    ('HX Edit Uninstaller.exe', 'the installed program\'s file'),
    ('Line 6 HX Edit 3.82', 'the installed program, whose files are read'),
    ('HX Edit is not installed', 'the installed program, whose files are read'),
    ("HX Edit's files could not be read. Repair or reinstall HX Edit", 'the installed program, whose files are read'),
    ("HX Edit's files could not be ", 'the installed program or its installer, whose files are read'),
    ('install HX Edit 3.82: the editor then finds it', 'the installed program, whose files are read'),
    ('the installer of HX Edit', 'the installer of the other program, whose files are read'),
    ('the installer of another version of HX Edit', 'the installer of the other program, whose files are read'),
    ('the one called HX Edit on Line 6', 'the installer of the other program, whose files are read'),
    ("are in HX Edit 3.82, Line 6's own editor", 'the other program, whose files are read'),
    ('HX Edit itself does not run here and is not needed', 'the program from Line 6'),
    ('HX Edit does not have to be installed', 'the other program, whose files are read'),
    ('at HX Edit 3.82 for Windows', 'the installer of the other program, whose files are read'),
    ("Found HX Edit's installer in Downloads", 'the installer of the other program, whose files are read'),
    ("run HX Edit's installer yourself", 'the installer of the other program, which brings the USB driver'),
    ('does not match HX Edit 3.82', 'the installed program, whose files are read'),
    ('HX Edit symbol table', 'the installed program\'s files'),
    ('HX Edit sidebar layout', 'the installed program\'s files'),
    ('this HX Edit does not know', 'the models in the installed program\'s files'),
    ('backup of HX Edit', 'HX Edit\'s file format'),
    ('file of HX Edit', 'HX Edit\'s file format'),
    ('a preset of HX Edit', 'HX Edit\'s file format'),
    ('a setlist of HX Edit', 'HX Edit\'s file format'),
    ('a bundle of HX Edit', 'HX Edit\'s file format'),
    ('Close HX Edit or the other editor', 'another program that holds the Floor'),
    ('Close HX Edit Unbound and try again', 'another program that holds the Floor'),
    ('The HX Edit on this PC is not version 3.82', 'the installed program, whose files are read'),
    ('Install HX Edit 3.82 from Line 6', 'the installed program, whose files are read'),
    ('Used from HX Edit Unbound', 'the other program, whose setup saves the TONE3000 key'),
    ("Open HX Edit\\'s guide", 'the installed program\'s own guide, a PDF'),
    ("HX Edit\\'s &Guide", 'the installed program\'s own guide, a PDF'),
    ('The guide of HX Edit\\nIt describes HX Edit, whose functions', 'the installed program\'s own guide, a PDF'),
    ('HX Edit left out which capture', 'a preset file that HX Edit wrote'),
]
# (a module, its whole string, why: names that are no sentence)
NAMES = [
    ('floor_packs.js', ' when you close HX Edit', 'taken out of another text: a table entry says both sides, words.test.js'),
    ('words.js', 'HX Edit', 'the name the table looks for'),
    ('installer.py', 'HX Edit/', 'the folder in the installer'),
    ('folders.py', 'HX Edit v3.82 Installer.exe', 'the file from Line 6'),
    ('savedhx.py', 'HX Edit files', 'the folder of the copy'),
    ('hxfiles.py', 'HX Edit', 'HX Edit\'s file format'),
    ('namcatalog.py', ': this is not the expected version of HX Edit', 'the installed program, whose files are read'),
    ('floor_send.py', 'HX Edit', 'the installed program\'s folder, or its window'),
    ('floor_send.py', 'HX Edit Unbound', 'another program\'s window, looked for'),
    ('floor_send.py', 'HX Edit - ', 'another program\'s window, looked for'),
    ('floor_send.py', 'HX Edit Unbound - ', 'another program\'s window, looked for'),
    ('platforms.py', 'HX Edit', 'the installed program\'s folder'),
    ('installer.py', 'This is not the installer this editor knows, that of HX Edit 3.82 for Windows, so nothing was taken from it. Download it from '
     'Line 6\'s own page. (Who signed another one can be checked on Windows only.)', 'the program from Line 6'),
    ('nam_modes.py', 'HX Edit Unbound', 'the title of a window this program never opens'),
]


def script_strings(text):
    """The string literals of a script: comments and expressions are passed over."""
    found, i, last = [], 0, '('
    while i < len(text):
        c = text[i]
        if text.startswith('//', i):
            i = text.find('\n', i) % (len(text) + 1)
        elif text.startswith('/*', i):
            i = text.index('*/', i) + 2
        elif c in '\'"`':
            end = i + 1
            while end < len(text) and text[end] != c and (c == '`' or text[end] != '\n'):
                end += 2 if text[end] == '\\' else 1
            found.append(text[i + 1:end])
            i, last = end + 1, 'a'
        elif c == '/' and last in '(,=:[!&|?{};+-*%<>~^':             # a pattern, which may hold a quote
            end, inside = i + 1, False
            while end < len(text) and text[end] != '\n' and (inside or text[end] != '/'):
                inside = text[end] == '[' or inside and text[end] != ']'
                end += 2 if text[end] == '\\' else 1
            i, last = end + 1, 'a'
        else:
            last = last if c.isspace() else c
            i += 1
    return found


def page_texts(page):
    """The texts of a page's source: of a .js file its literals; of a .html file its lines and its scripts' literals."""
    text = page.read_text(encoding='utf-8')
    if page.suffix != '.html':
        return script_strings(text)
    scripts = re.findall(r'<script[^>]*>(.*?)</script>', text, re.S)
    markup = re.sub(r'<(script|style)\b[^>]*>.*?</\1>|<!--.*?-->', '\n', text, flags=re.S)
    return markup.split('\n') + [literal for script in scripts for literal in script_strings(script)]


def pages():
    """The pages of the program and every script they load."""
    found = []
    for page in [SRC / 'workbench.html', SRC / 'focus_view.html', *APP.glob('*.html'), *APP.glob('pages/*.html')]:
        scripts = re.findall(r'<script\s+src="([^"]+)"', page.read_text(encoding='utf-8'))
        found += [page, *(SRC / name.removeprefix(SHARED) if name.startswith(SHARED) else page.parent / name for name in scripts)]
    return sorted({*found, APP / 'main.js', *APP.glob('lib/*.js')})


def module_file(name):
    """A module in both folders is taken from parts/."""
    own = PARTS / f'{name}.py'
    return own if own.is_file() else SRC / own.name


def modules():
    """The host's files and every module of parts/ and src/ that they load."""
    host = sorted((STANDALONE / 'hxhost').glob('*.py'))
    todo = [name for file in host for name in re.findall(r"module\(['\"](\w+)['\"]\)", file.read_text(encoding='utf-8'))]
    loaded = set()
    while todo:
        name = todo.pop()
        file = module_file(name)
        if name not in loaded and name not in NOT_RUN and file.is_file():
            loaded.add(name)
            todo += [a or b for a, b in re.findall(r'^\s*(?:import (\w+)|from (\w+) import)', file.read_text(encoding='utf-8'), re.M)]
    return host + [module_file(name) for name in sorted(loaded)]


def module_texts(file):
    """A module's strings, but those for developers: docstrings, the log, and the command line's help."""
    tree = ast.parse(file.read_text(encoding='utf-8'))
    unseen = set()
    for node in ast.walk(tree):
        hidden = []
        if isinstance(node, ast.Expr):
            hidden = [node.value] if isinstance(node.value, ast.Constant) else []
        elif isinstance(node, ast.Call):
            owner = getattr(node.func, 'value', None)
            if getattr(owner, 'id', None) in ('log', 'logging'):
                hidden = [node]
            hidden += [word.value for word in node.keywords if word.arg in ('help', 'description')]
        unseen.update(id(inner) for outer in hidden for inner in ast.walk(outer))
    found = [node.value for node in ast.walk(tree) if isinstance(node, ast.Constant) and id(node) not in unseen]
    return [text.decode('utf-8', 'replace') if isinstance(text, bytes) else text for text in found if isinstance(text, (str, bytes))]


def table():
    file = APP / 'lib' / 'words.json'
    pairs = json.loads(file.read_text(encoding='utf-8')) if file.is_file() else []
    return sorted(pairs, key=lambda pair: -len(pair[0]))


TABLE = table()
WORDS = dict(TABLE)
PATTERN = re.compile('|'.join(re.escape(old) for old, _new in TABLE) or '(?!)')


def say(text):
    return PATTERN.sub(lambda m: WORDS[m.group()], text)


def left(text):
    """Whether HX Edit is still named once what is allowed is taken out."""
    for phrase, _why in ALLOWED:
        text = text.replace(phrase, '')
    return NAME in text


def every_text():
    for file in pages():
        for text in page_texts(file):
            yield file.name, text
    for file in modules():
        for text in module_texts(file):
            yield file.name, text


def test_no_text_speaks_of_hx_edit_as_the_running_program():
    wrong = sorted({f'{name}: {said}' for name, text in every_text() if (name, text) not in {entry[:2] for entry in NAMES} and NAME in (said := say(text)) and left(said)})
    assert not wrong, f'{len(wrong)} texts:\n' + '\n'.join(wrong)


def test_the_table_is_of_whole_phrases_and_every_one_is_in_use():
    texts = [text for _name, text in every_text()]
    raw = [file.read_text(encoding='utf-8') for file in pages() + modules()]
    assert TABLE, 'no table'
    assert [old for old, _new in TABLE if old.strip() in (NAME, NAME + ' Unbound', NAME + "'s", NAME + '’s')] == []
    assert [new for _old, new in TABLE if NAME in new and left(new)] == []
    assert [old for old, _new in TABLE if not any(old in text for text in texts + raw)] == []


def test_the_scan_reads_what_it_should():
    names = {file.name for file in pages()} | {file.name for file in modules()}
    assert {'workbench.html', 'floor_settings.js', 'floor_packs.js', 'command.html', 'geq.js', 'floor_store_live.py'} <= names
    assert 'focus_view.js' not in names                 # (HX Edit's own injection, no page of this program)
    assert script_strings("a = /['\"]/g; // 'no'\nb('yes \\' here');") == ["yes \\' here"]


def test_what_is_allowed_is_left_as_it_is():
    assert [phrase for phrase, _why in ALLOWED if say(f'x {phrase} y') != f'x {phrase} y'] == []


def test_no_phrase_is_cut_out_of_a_possessive():
    """A table entry that ends where a text goes on with 's leaves half a word behind."""
    cut = [f'{name}: {m.group()} + {text[m.end():m.end() + 12]}' for name, text in every_text()
           for m in PATTERN.finditer(text) if re.match("['’]s", text[m.end():])]
    assert cut == []


MISSING = ('setup.ps1', 'HX_LIVE_JSON', 'trace.log', 'Send to Floor')       # what a player of this program does not have


def test_no_text_the_host_sends_names_what_this_program_does_not_have():
    """A page's text is served through the table only; all the host tells goes through hxhost/words.py too. A text without a
    space is a name, not words."""
    of_pages = [(file.name, say(text)) for file in pages() for text in page_texts(file)]
    of_host = [(file.name, words.said(say(text))) for file in modules() if file.name != 'words.py' for text in module_texts(file)]
    wrong = sorted({f'{name}: {said}' for name, said in of_pages + of_host
                    if ' ' in said.strip() and any(mark in said for mark in MISSING)})
    assert not wrong, f'{len(wrong)} texts:\n' + '\n'.join(wrong)


@pytest.mark.parametrize('theirs, ours', [
    ('The Floor did not take the fast transfer (x). Is HX Unbound firmware with the screen mirror on it, and is the developer '
     'file (HX_LIVE_JSON) the one for that build?', 'The Floor did not take the fast transfer (x). Is HX Unbound firmware with the '
     'screen mirror on it, and is the developer file the one for that build?'),
    ('Missing: newer Floor tools (the hx-unbound-floor next to this editor is older than it: run setup.ps1 again).',
     'Missing: newer Floor tools (File > Preferences gets them).'),
    ('Missing: the Floor tools (hx-unbound-floor next to this editor: run setup.ps1 again); the USB packages (pyusb, '
     'libusb-package: run setup.ps1 again).', 'Missing: the Floor tools (File > Preferences gets them); the USB packages (pyusb, '
     'libusb-package: unpack the program again).'),
    ('No connection to GitHub (<urlopen error [Errno 11001] getaddrinfo failed>).', releases.UNREACHED),
    ('The download failed ([WinError 10054] An existing connection was forcibly closed).', releases.UNREACHED),
    ('[WinError 10054] An existing connection was forcibly closed by the remote host', releases.UNREACHED),
    ('Close the editor and start it again from its usual shortcut. If this message stays, the details are in trace.log.',
     'Close the editor and start it again. If this message stays, Help > Open Log Folder shows editor.log, which has the details.'),
    ('Not on the Floor yet: volcanic. Send to Floor first.',
     'Not on the Floor yet: volcanic. Press Update your Floor (or Send everything again) in Art packs first.'),
])
def test_what_the_tools_say_is_said_anew(theirs, ours):
    assert words.said(theirs) == ours


def test_a_pc_without_the_usb_driver_is_told_where_it_comes_from():
    assert ('the installer of HX Edit' in NO_FLOOR and 'USB driver' in NO_FLOOR) == (sys.platform == 'win32') and len(NO_FLOOR) <= 200


def test_the_players_own_names_and_paths_go_to_the_app_as_they_are():
    sent = []
    pages_ = Pages(SimpleNamespace(catalog=dict), sent.append)
    line = {'type': 'post', 'message': {'names': ['Send to Floor', 'trace.log'], 'title': 'Save this preset as \u201cSend to Floor\u201d?',
                                        'folder': 'C:/Send to Floor/setup.ps1'}}
    pages_._send_now(line)
    pages_._ready['workbench'] = ''
    pages_.say('Exported to C:/Send to Floor/HX_LIVE_JSON')
    assert sent == [line, {'type': 'post', 'page': 'workbench', 'message': {'type': 'notice', 'text': 'Exported to C:/Send to Floor/HX_LIVE_JSON'}}]


def test_only_the_named_texts_of_a_message_are_said_anew():
    theirs = {'missing': ['run setup.ps1 again', 5], 'art': {'error': 'run setup.ps1 again', 'folder': 'setup.ps1'}, 'error': None, 'folder': 'run setup.ps1 again'}
    before = json.dumps(theirs)
    assert words.said_at(theirs, 'missing', 'art.error', 'error', 'headline.message') == {
        'missing': ['unpack the program again', 5], 'art': {'error': 'unpack the program again', 'folder': 'setup.ps1'}, 'error': None, 'folder': 'run setup.ps1 again'}
    assert json.dumps(theirs) == before


def test_a_name_in_a_sentence_of_the_tools_stays():
    assert words.said('Not on the Floor yet: Send to Floor. Send to Floor first.').startswith('Not on the Floor yet: Send to Floor. Press ')


@pytest.mark.parametrize('theirs, ours', [
    ('It can come off only through HX Edit’s link to the Floor.', 'It can come off only through the editor’s link to the Floor.'),
    ('Sending to the Floor in its own window, through HX Edit’s link. HX Edit stays open.', 'Sending to the Floor. The editor stays open.'),
    ('Reading your Floor through HX Edit’s link.', 'Reading your Floor.'),
    ('The last read through HX Edit could not be used (', 'The last read could not be used ('),
])
def test_sentences_stay_english(theirs, ours):
    assert say(theirs) == ours
