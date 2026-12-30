"""standalone/pack/contents.py names the files of src/ that go into the package: all that the program loads, and no more. A module
that standalone/parts/ has too is taken from there, so the one of src/ stays out.
What it loads is read from the sources: imports, also inside functions, modules and files named in a text, and a page's scripts."""
import ast
from pathlib import Path
import re
import subprocess
import sys

STANDALONE = Path(__file__).resolve().parents[1]
ROOT, SRC, PARTS, APP = STANDALONE.parent, STANDALONE.parent / "src", STANDALONE / "parts", STANDALONE / "app"
sys.path.insert(0, str(STANDALONE / "pack"))

import contents                                          # noqa: E402

# Scripts, pages and modules that only hook into HX Edit, or that nothing here asks for
DROPPED = ("nam_view.js", "tone_view.js", "nam_import.js", "nav_banner.js", "tone_browser.py", "tone_preview.py", "nam_modes.py",
           "nam_sidebar.py", "nam_light.py", "tone3000.py", "library_card.html", "tone_card.html", "tone_side.html")
# (a packed file, what it names that is not packed): why that is never reached
NOT_REACHED = {
    ("focus_view.py", "focus_pane.py"): "builds the pane inside HX Edit",
}


def tracked() -> set[str]:
    listed = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "src"], capture_output=True, check=True).stdout
    return {path for path in listed.decode("utf-8").split("\0") if path}


TRACKED = tracked()
TOP = {path.split("/")[1] for path in TRACKED}            # the files and folders right in src/
OWN = {file.name for file in PARTS.glob("*.py")}
MODULES = {Path(name).stem: name for name in TOP | OWN if name.endswith((".py", ".pyw"))}


def source(name: str) -> Path:
    """Where the program takes a module, page or script from."""
    return PARTS / name if name in OWN else SRC / name


def named(file: Path, modules_by_name: bool = False) -> set[str]:
    """The files and folders of src/ that a Python file names. modules_by_name: a text that is a module's name counts too."""
    tree, found = ast.parse(file.read_text(encoding="utf-8")), set()
    described = {id(node.body[0].value) for node in ast.walk(tree)
                 if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) and node.body and isinstance(node.body[0], ast.Expr)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found |= {MODULES.get(each.name.split(".")[0]) for each in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            found.add(MODULES.get(node.module.split(".")[0]))
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in described:
            found |= TOP & set(re.findall(r"[\w.-]+", node.value))
            if modules_by_name:
                found.add(MODULES.get(node.value))
    return found - {None, file.name}


def scripts(page: Path) -> set[str]:
    """The files of src/ a page loads, by either address."""
    here = SRC if page.parent == SRC else None
    found = set()
    for name in re.findall(r"""<(?:script|link|img)\b[^>]*?\b(?:src|href)=["']([^"'$]+)["']""", page.read_text(encoding="utf-8")):
        for start in ("https://app.focus.example/", "../../src/"):
            if name.startswith(start):
                found.add(name.removeprefix(start))
        if here and ":" not in name:
            found.add(name)
    return found


OWN_PAGES = [*APP.glob("*.html"), *APP.glob("pages/*.html")]
SHOWN = ("workbench.html", "focus_view.html")


def loaded() -> dict[str, set[str]]:
    """{a file or folder of src/ the program loads: the files that name it}"""
    found: dict[str, set[str]] = {}
    todo = [(name, file.name) for file in (STANDALONE / "hxhost").glob("*.py") for name in named(file, True)]
    todo += [(name, page.name) for page in OWN_PAGES for name in scripts(page)] + [(name, "main.js") for name in SHOWN]
    while todo:
        name, by = todo.pop()
        if (by, name) in NOT_REACHED:
            continue
        if name not in found and name.endswith((".py", ".pyw")):
            todo += [(each, name) for each in named(source(name))]
        elif name not in found and name.endswith(".html"):
            todo += [(each, name) for each in scripts(SRC / name)]
        found.setdefault(name, set()).add(by)
    return found


def test_all_that_is_loaded_goes_in_and_nothing_else():
    needs = {name: by for name, by in loaded().items() if name not in OWN}
    packed = {path.split("/")[1] for path in TRACKED if contents.wanted_source(path)}
    assert {name: sorted(by) for name, by in needs.items() if name not in packed} == {}
    assert packed - set(needs) == set()


def test_a_module_is_packed_once_and_each_of_our_own_is_loaded():
    assert OWN & contents.SOURCES == set()
    assert OWN - set(loaded()) == set()


def test_what_is_dropped_stays_out():
    for name in DROPPED:
        assert f"src/{name}" in TRACKED and not contents.wanted_source(f"src/{name}"), name


def test_a_new_file_is_out_until_it_is_named():
    for path in ("src/new.py", "src/new.js", "src/nam_capture_icons/new.py", "src/nam_capture_icons/README.md", "src/new/a.png"):
        assert not contents.wanted_source(path), path
    assert contents.wanted_source("src/nam_capture_icons/new.png")


def test_every_name_on_the_list_is_a_file():
    assert set(contents.SOURCES) | set(contents.SOURCE_FOLDERS) <= TOP


def test_the_exceptions_are_still_there():
    for by, name in NOT_REACHED:
        assert name in named(source(by)), (by, name)
        assert not any(contents.wanted_source(path) for path in TRACKED if path.split("/")[1] == name), name


def test_the_window_serves_what_the_pages_load_and_no_more():
    text = (APP / "lib" / "pictures.js").read_text(encoding="utf-8")
    served = set(re.findall(r"'([^']+)'", re.search(r"const PAGE_FILES = \[(.*?)\]", text, re.S)[1]))
    shared = {name for page in (APP / "pages").glob("*.html") for name in scripts(page)}
    assert served == set(SHOWN) | shared | {name for page in SHOWN for name in scripts(SRC / page)}
    assert "['app', {folder: SRC, only: PAGE_FILES}]" in (APP / "main.js").read_text(encoding="utf-8")
