"""The packaged builds' file lists (src/build-windows.py APP_FILES and ASSET_FOLDERS, src/build-macos.py APP_FILES) carry
every src file the app loads at run time, so a new module can't be left out of a package unnoticed (v0.9.0 review: the
Windows list had no floor_send.py, floor_send_window.pyw, floor_live.py, gear_follow.py, link_proxy.py or nam_tools.py,
and a packaged build stopped at start on `import link_proxy`).

What counts as loaded, read from the source without running it:
  - a Python import of a src module, at any depth (most are inside the function that needs them);
  - a string in Python code (not a docstring) naming a src file or folder: (ROOT / 'nam_import.js').read_text(),
    HERE / 'floor_send_window.pyw', ROOT / 'helix_model_icons' / ...;
  - an HTML page's src= or href= naming a src file.
Followed from the entry the package starts."""
import ast
from pathlib import Path
import re
import unittest

SRC = Path(__file__).resolve().parents[1] / 'src'
WORD = re.compile(r'[\w.\-]+')
LINK = re.compile(r'''(?:src|href)\s*=\s*["']([\w.\-]+)["']''')

# In src, named by the app's code, and deliberately not in the Windows package's lists (with why).
WINDOWS_NOT_LISTED = {
    'NamLibrary.exe': 'the sidebar: build-windows.py builds it with prepare_sidebar() and copies it with its .sha256',
    'tone_browser.cs': 'built into build/tone-browser-*/ToneBrowser.exe when the package is made (prepare_browser); '
                       'the app uses that build and needs no source',
    'build': 'the work folder each launch makes (the TONE3000 window\'s build is copied into it)',
    'audio_macos.py': 'macOS only: nam_ab.default_output imports it when sys.platform is darwin',
    'dev_sim_store.py': 'developer only, never shipped: a test copy\'s simulated Floor store (the launcher runs without it)',
}


class build_module:
    """A build script's top-level tuples (APP_FILES, ASSET_FOLDERS), read without running it (build-macos.py needs
    Python 3.11+ and a Mac)."""

    def __init__(self, name):
        tree = ast.parse((SRC / name).read_text(encoding='utf-8'))
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                try:
                    setattr(self, node.targets[0].id, ast.literal_eval(node.value))
                except ValueError:
                    pass


def docstrings(tree):
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                found.add(id(first.value))
    return found


def named(name, top_level_imports_only=False):
    """The src files and folders `name` loads: {name: how}."""
    entries = {p.name for p in SRC.iterdir()}
    modules = {p.stem: p.name for p in SRC.iterdir() if p.suffix in ('.py', '.pyw')}
    path = SRC / name
    found = {}
    if path.suffix in ('.py', '.pyw'):
        tree = ast.parse(path.read_text(encoding='utf-8'))
        nodes = tree.body if top_level_imports_only else ast.walk(tree)
        skip = docstrings(tree)
        for node in nodes:
            roots = []
            if isinstance(node, ast.Import):
                roots = [alias.name.split('.')[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                roots = [node.module.split('.')[0]]
            elif (not top_level_imports_only and isinstance(node, ast.Constant) and isinstance(node.value, str)
                    and id(node) not in skip):
                for word in WORD.findall(node.value):
                    if word in entries and word != name:
                        found.setdefault(word, 'named')
            for root in roots:
                if root in modules:
                    found[modules[root]] = 'imported'
    elif path.suffix == '.html':
        for word in LINK.findall(path.read_text(encoding='utf-8')):
            if word in entries:
                found.setdefault(word, 'linked')
    return found


def loaded(start, top_level_imports_only=False):
    """Everything `start` loads, followed through what those load: {name: (by, how)}."""
    seen, todo = {start: (None, 'entry')}, [start]
    while todo:
        name = todo.pop()
        if (SRC / name).is_dir():
            continue
        for other, how in named(name, top_level_imports_only).items():
            if other not in seen:
                seen[other] = (name, how)
                todo.append(other)
    return seen


class WindowsPackageTests(unittest.TestCase):
    def test_every_file_the_app_loads_is_in_the_package(self):
        build = build_module('build-windows.py')
        listed = set(build.APP_FILES) | set(build.ASSET_FOLDERS)
        missing = {name: by for name, by in loaded('start-hx-edit-nam.pyw').items()
                   if name not in listed and name not in WINDOWS_NOT_LISTED}
        self.assertEqual(missing, {}, 'src files the app loads but build-windows.py leaves out: add them to APP_FILES '
                                      '(files) or ASSET_FOLDERS (folders), or to WINDOWS_NOT_LISTED with the reason')

    def test_the_listed_files_are_there(self):
        build = build_module('build-windows.py')
        for name in build.APP_FILES:
            self.assertTrue((SRC / name).is_file(), name)
        for name in build.ASSET_FOLDERS:
            self.assertTrue((SRC / name).is_dir(), name)
        for name in WINDOWS_NOT_LISTED:
            self.assertNotIn(name, build.APP_FILES)

    def test_what_gitignore_keeps_out_of_the_asset_folders_stays_out_of_the_package(self):
        build = build_module('build-windows.py')
        ignored = {}
        for line in (SRC.parent / '.gitignore').read_text(encoding='utf-8').splitlines():
            parts = line.strip().strip('/').split('/')
            if len(parts) >= 3 and parts[0] == 'src' and parts[1] in build.ASSET_FOLDERS:
                ignored.setdefault(parts[1], set()).add(parts[2])
        self.assertTrue(ignored)
        self.assertEqual({k: set(v) for k, v in build.LOCAL_ONLY.items()}, ignored)

    def test_the_v0_9_0_modules_are_listed(self):
        build = build_module('build-windows.py')
        for name in ('floor_send.py', 'floor_send_window.pyw', 'floor_live.py', 'gear_follow.py', 'link_proxy.py',
                     'nam_tools.py', 'floor_packs.js'):
            self.assertIn(name, build.APP_FILES)

    def test_the_scan_sees_each_kind_of_load(self):
        found = loaded('start-hx-edit-nam.pyw')
        self.assertEqual(found['link_proxy.py'][1], 'imported')               # (inside main())
        self.assertEqual(found['floor_send_window.pyw'], ('floor_send.py', 'named'))
        self.assertEqual(found['workbench_layout.js'], ('workbench.html', 'linked'))
        self.assertEqual(found['helix_model_icons'][1], 'named')
        self.assertNotIn('prepare-hx-edit.ps1', found)                        # (named only in a docstring)


class MacPackageTests(unittest.TestCase):
    """Only what macOS loads as a module loads (a module-level import, followed from what the app imports): the Mac
    app leaves out the Floor and the Windows windows, and which of their lazy imports a Mac reaches is not checked
    here."""

    # (the Mac branch: build-macos.py lists no modules but finds them, local_imports from its ENTRY_MODULES, so what
    # it bundles is that finder's answer)
    # (read, not run, as build_module does: the same walk as build-macos.py's local_imports, any import at any depth)
    def bundled(self):
        build = build_module('build-macos.py')
        local = {path.stem for path in SRC.glob('*.py')}
        found, pending = set(), [Path(name).stem for name in build.ENTRY_MODULES]
        while pending:
            name = pending.pop()
            if name in found:
                continue
            found.add(name)
            for node in ast.walk(ast.parse((SRC / f'{name}.py').read_text(encoding='utf-8'))):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    modules = [node.module]
                else:
                    continue
                pending += [module.split('.')[0] for module in modules if module.split('.')[0] in local]
        return {f'{name}.py' for name in found} | set(build.DATA_FILES)

    def test_every_module_level_import_of_a_listed_module_is_listed(self):
        listed = self.bundled()
        missing = {}
        for name in listed:
            if name.endswith('.py'):
                for other, by in loaded(name, top_level_imports_only=True).items():
                    if other not in listed:
                        missing[other] = by
        self.assertEqual(missing, {}, 'modules a bundled module imports as it loads, not bundled by build-macos.py')

    def test_nam_light_is_listed(self):
        self.assertIn('nam_light.py', self.bundled())   # (tone_preview imports it, 2026-11-20)
