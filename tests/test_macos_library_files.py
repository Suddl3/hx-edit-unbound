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
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(getattr(t, 'id', '') == 'APP_FILES' for t in node.targets):
            return set(ast.literal_eval(node.value))
    raise AssertionError(f'no APP_FILES in {build}')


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
        needed = launcher_files('start-hx-edit-nam.pyw') - DEVELOPER_ONLY
        for name in ('floor_lite_migration.py', 'lite_migration_ui.py', 'floor_send.py', 'nam_tools.py', 'workbench.html'):
            self.assertIn(name, needed)
        self.assertEqual(sorted(needed - app_files('build-windows.py')), [])

    def test_the_macos_build_ships_what_its_launcher_needs(self):
        needed = launcher_files('start-hx-edit-nam-macos.py')
        self.assertIn('nam_macos.js', needed | app_files('build-macos.py'))
        self.assertEqual(sorted(needed - app_files('build-macos.py')), [])


if __name__ == '__main__':
    unittest.main()
