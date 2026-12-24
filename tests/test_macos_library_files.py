"""Each build ships what its launcher needs: the modules the launcher imports (at the top and inside functions, followed
through) and the pages and scripts they name beside themselves; and both ship everything the NAM library needs. Read
from the sources and the two build scripts; nothing is built. (A .cs source is left out: a shipped one newer than its
built exe would be compiled again at run time.)"""
import ast
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1] / 'src'


def app_files(build):
    tree = ast.parse((ROOT / build).read_text(encoding='utf-8'))
    lists = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                lists[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    if 'APP_FILES' in lists:
        return set(lists['APP_FILES'])
    if 'ENTRY_MODULES' in lists:
        # (the Mac branch: build-macos.py lists no modules but finds them, local_imports from its ENTRY_MODULES, and
        # lists its data files in DATA_FILES; the same walk, read, not run, as tests/test_package_files.py's bundled)
        local = {path.stem for path in ROOT.glob('*.py')}
        found, pending = set(), [Path(name).stem for name in lists['ENTRY_MODULES']]
        while pending:
            name = pending.pop()
            if name in found:
                continue
            found.add(name)
            for node in ast.walk(ast.parse((ROOT / f'{name}.py').read_text(encoding='utf-8'))):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                    modules = [node.module]
                else:
                    continue
                pending += [module.split('.')[0] for module in modules if module.split('.')[0] in local]
        return {f'{name}.py' for name in found} | set(lists.get('DATA_FILES', ()))
    raise AssertionError(f'no APP_FILES or ENTRY_MODULES in {build}')


def library_files():
    """nam_library's own modules (every import that is a file here, followed through) and the files it reads beside it."""
    seen, todo = set(), ['nam_library']
    while todo:
        name = todo.pop()
        if name in seen or not (ROOT / f'{name}.py').exists():
            continue
        seen.add(name)
        for node in ast.walk(ast.parse((ROOT / f'{name}.py').read_text(encoding='utf-8'))):
            if isinstance(node, ast.Import):
                todo += [alias.name.split('.')[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                todo.append(node.module.split('.')[0])
    files = {f'{name}.py' for name in seen}
    beside = re.findall(r"Path\(__file__\)\.with_name\('([^']+\.(?:html|js))'\)", (ROOT / 'nam_library.py').read_text(encoding='utf-8'))
    return files | set(beside)


class LibraryFilesTests(unittest.TestCase):
    def test_the_list_is_what_the_library_needs(self):
        needed = library_files()
        for name in ('nam_library.py', 'floor_store_contract.py', 'floor_lite_store.py', 'library_card.html', 'floor_packs.js',
                     'engine_badge.js', 'generic_pictures.js'):
            self.assertIn(name, needed)

    def test_both_builds_ship_them(self):
        needed = library_files()
        self.assertEqual(sorted(needed - app_files('build-windows.py')), [])
        self.assertEqual(sorted(needed - app_files('build-macos.py')), [])


DATA = ('.html', '.js', '.csv', '.json', '.wav')


def launcher_files(launcher):
    """The launcher and every module here it imports, followed through, with the data files they name (a string that is
    the name of a file beside them)."""
    seen, todo = set(), [launcher]
    while todo:
        name = todo.pop()
        path = ROOT / name if name.endswith(('.py', '.pyw')) else ROOT / f'{name}.py'
        if path.name in seen or not path.is_file():
            continue
        seen.add(path.name)
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, ast.Import):
                todo += [alias.name.split('.')[0] for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                todo.append(node.module.split('.')[0])
            elif (isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.endswith(DATA)
                  and '/' not in node.value and '\\' not in node.value and (ROOT / node.value).is_file()):
                seen.add(node.value)
    return seen


# Developer-only modules the launcher imports only where they exist (never shipped: test_dev_sim_store)
DEVELOPER_ONLY = {'dev_sim_store.py'}


class LauncherFilesTests(unittest.TestCase):
    def test_the_windows_build_ships_what_its_launcher_needs(self):
        # (audio_macos.py: macOS only, nam_ab.default_output imports it when sys.platform is darwin; the Mac branch's
        # tests/test_package_files.py WINDOWS_NOT_LISTED)
        needed = launcher_files('start-hx-edit-nam.pyw') - {'audio_macos.py'} - DEVELOPER_ONLY
        for name in ('floor_lite_migration.py', 'lite_migration_ui.py', 'floor_send.py', 'nam_tools.py', 'workbench.html'):
            self.assertIn(name, needed)
        self.assertEqual(sorted(needed - app_files('build-windows.py')), [])

    def test_the_macos_build_ships_what_its_launcher_needs(self):
        needed = launcher_files('start-hx-edit-nam-macos.py')
        # (the Mac branch: nam_import.js with native_mac.js's import api in place of nam_macos.js, docs/MAC-PLAN.md slice 5e)
        self.assertIn('nam_import.js', needed | app_files('build-macos.py'))
        self.assertEqual(sorted(needed - app_files('build-macos.py')), [])


if __name__ == '__main__':
    unittest.main()
