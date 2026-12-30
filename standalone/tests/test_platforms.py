"""What each system has a place of its own for, on a made-up one; and HX Edit's installer where Windows cannot say who signed it."""
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import real_data
from hxhost import folders, knowninstaller, platforms

PACK = Path(__file__).resolve().parents[1] / "pack" / "linux"
HOME = Path("/home/x")


def test_the_data_folder():
    assert platforms.data_home("win32", {"LOCALAPPDATA": "L"}, HOME) == Path("L")
    assert platforms.data_home("win32", {}, HOME) == HOME
    assert platforms.data_home("darwin", {"XDG_DATA_HOME": "/no"}, HOME) == HOME / "Library" / "Application Support"
    assert platforms.data_home("linux", {}, HOME) == platforms.data_home("linux", {"XDG_DATA_HOME": "not/absolute"}, HOME) == HOME / ".local" / "share"
    assert platforms.data_home("linux", {"XDG_DATA_HOME": "/data"}, HOME) == Path("/data")


def test_a_venvs_python_and_wines_hx_edit():
    assert platforms.venv_python(Path("v"), "win32") == Path("v/Scripts/python.exe")
    assert platforms.venv_python(Path("v"), "linux") == platforms.venv_python(Path("v"), "darwin") == Path("v/bin/python")
    assert platforms.wine_hx_edit({}, HOME) == HOME / ".wine" / "drive_c" / "Program Files (x86)" / "Line6" / "HX Edit"
    assert platforms.wine_hx_edit({"WINEPREFIX": "/w"}, HOME).parts[1] == "w"


def test_https_finds_this_systems_certificates(tmp_path):
    there = tmp_path / "ca.crt"
    there.write_text("x")
    for system, given, found in (("linux", {}, {"SSL_CERT_FILE": str(there)}), ("darwin", {}, {"SSL_CERT_FILE": str(there)}), ("win32", {}, {}),
                                 ("linux", {"SSL_CERT_FILE": "own"}, {"SSL_CERT_FILE": "own"}), ("linux", {"SSL_CERT_DIR": "own"}, {"SSL_CERT_DIR": "own"})):
        platforms.certificates(system, given, [str(tmp_path / "none"), str(there)])
        assert given == found
    platforms.certificates("linux", nothing := {}, [str(tmp_path / "none")])
    assert nothing == {}


def test_a_file_is_opened_with_the_users_program(monkeypatch):
    started = []
    monkeypatch.setattr(subprocess, "Popen", lambda command, **_: started.append(command))
    platforms.open_file("/a b.txt", "linux")
    platforms.open_file("/a b.txt", "darwin")
    assert started == [["xdg-open", "/a b.txt"], ["open", "/a b.txt"]]
    monkeypatch.setattr(os, "startfile", started.append, raising=False)
    platforms.open_file("C:\\x", "win32")
    assert started[2] == "C:\\x"


def test_only_a_known_installer_is_taken_and_every_byte_counts(tmp_path, monkeypatch):
    file = tmp_path / "an installer.exe"
    file.write_bytes(b"MZ the one that is known")
    known = hashlib.sha256(file.read_bytes()).hexdigest()
    monkeypatch.setattr(folders, "known_installers", lambda: {known: (3, 82)})
    with knowninstaller.held(file) as held:
        file.write_bytes(b"MZ another, written meanwhile")
        assert knowninstaller.signer_of(held, file) == knowninstaller.YAMAHA
        assert held.read() == b"MZ the one that is known"               # (what was checked is what is read)
    with knowninstaller.held(file) as held, pytest.raises(knowninstaller.NotSigned) as error:
        knowninstaller.signer_of(held, file)
    assert error.value.damaged is False


def test_the_known_installer_is_line_6s():
    data = real_data.path_of("HXU_TEST_INSTALLER").read_bytes()
    assert hashlib.sha256(data).hexdigest() in folders.known_installers()
    assert len(data) in [each["size"] for each in folders.installer_files()]


@pytest.mark.skipif(sys.platform != "linux", reason="shell scripts of Linux")
class TestLinuxFiles:
    @pytest.fixture
    def program(self, tmp_path):
        folder = tmp_path / "it's a program"
        folder.mkdir()
        for file in PACK.iterdir():
            (folder / file.name).write_bytes(file.read_bytes())
        (folder / "chrome-sandbox").write_bytes(b"")
        (folder / "hx-unbound-window").write_text('#!/bin/sh\necho "started with $*"\n')
        (folder / "hx-unbound-window").chmod(0o755)
        return folder

    @staticmethod
    def proc(tmp_path, **values):
        for name, value in values.items():
            file = tmp_path / "proc" / "sys" / name.replace("__", "/")
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(f"{value}\n")
        return {"PATH": os.environ["PATH"], "PROC": str(tmp_path / "proc"), "ROOT": str(tmp_path / "root")}

    @staticmethod
    def run(env, *command):
        return subprocess.run(["sh", *map(str, command)], env=env, capture_output=True, text=True)

    def test_it_starts_where_a_sandbox_can_be_made(self, program, tmp_path):
        ran = self.run(self.proc(tmp_path, user__max_user_namespaces=100), program / "hx-unbound", "--fake=a b")
        assert (ran.returncode, ran.stdout) == (0, "started with --fake=a b\n")

    @pytest.mark.parametrize("values", [{"kernel__apparmor_restrict_unprivileged_userns": 1}, {"kernel__unprivileged_userns_clone": 0},
                                        {"user__max_user_namespaces": 0}])
    def test_else_it_says_the_command(self, program, tmp_path, values):
        ran = self.run(self.proc(tmp_path, **values), program / "hx-unbound")
        assert ran.returncode == 1 and "allow-floor.sh'" in ran.stderr and "started" not in ran.stdout

    def test_the_command_installs_the_rule_and_takes_it_away(self, program, tmp_path):
        env = self.proc(tmp_path, user__max_user_namespaces=100)
        rule = tmp_path / "root" / "etc" / "udev" / "rules.d" / "70-hx-unbound.rules"
        assert self.run(env, program / "allow-floor.sh").returncode == 0
        assert rule.read_bytes() == (PACK / rule.name).read_bytes() and not (program / "chrome-sandbox").stat().st_mode & 0o4000
        assert self.run(env, program / "allow-floor.sh", "--remove").returncode == 0 and not rule.exists()

    def test_the_command_lets_the_helper_work_only_where_it_is_needed(self, program, tmp_path):
        env = self.proc(tmp_path, kernel__apparmor_restrict_unprivileged_userns=1)
        assert self.run(env, program / "allow-floor.sh").returncode == 0
        assert (program / "chrome-sandbox").stat().st_mode & 0o7777 == 0o4755
        ran = self.run(env, program / "allow-floor.sh", "--remove")
        assert ran.returncode == 0 and (program / "chrome-sandbox").stat().st_mode & 0o7777 == 0o755 and "may then not start" in ran.stdout
        assert "may then not start" not in self.run(env, program / "allow-floor.sh", "--remove").stdout       # (nothing to take away)

    def tools(self, tmp_path, **scripts):
        """A PATH with only what the start file needs, and these scripts."""
        folder = tmp_path / "bin"
        folder.mkdir()
        for name in ("sh", "cat", "dirname", "readlink", "stat", "sed", "sort"):
            (folder / name).symlink_to(shutil.which(name))
        for name, script in scripts.items():
            (folder / name).write_text(f"#!/bin/sh\n{script}\n")
            (folder / name).chmod(0o755)
        return {**self.proc(tmp_path, user__max_user_namespaces=100), "PATH": str(folder), "DISPLAY": ":9"}

    FOUND = "libc.so.6 => /lib/x86_64-linux-gnu/libc.so.6 (0x00007f0000000000)"

    @pytest.mark.parametrize("missing, packages, others", [
        (["libnss3.so", "libnssutil3.so", "libnspr4.so"], ["libnss3\n", "libnspr4\n"], ["libasound"]),
        (["libasound.so.2"], ["libasound2t64", "libasound2 "], ["libnss3", "libnspr4"]),
        (["libgbm.so.1"], [], ["Debian", "libnss3"])])
    def test_a_missing_library_is_named_in_a_window(self, program, tmp_path, missing, packages, others):
        lines = "".join(f"\t{line}\n" for line in [*(f"{name} => not found" for name in missing), self.FOUND])
        env = self.tools(tmp_path, ldd=f"cat <<'END'\n{lines}END", zenity=f"""printf %s "$*" > '{tmp_path}/shown'""")
        ran = self.run(env, program / "hx-unbound")
        shown = (tmp_path / "shown").read_text()
        assert ran.returncode == 1 and "started" not in ran.stdout
        for text in (ran.stderr, shown):
            assert all(name in text for name in missing + packages) and not any(name in text for name in [*others, "libc.so"])

    @pytest.mark.parametrize("ldd", [None, "echo '\tnot a dynamic executable'; exit 1", f"printf '\\t{FOUND}\\n'"])
    def test_it_starts_where_ldd_finds_nothing_wrong_or_is_not_there(self, program, tmp_path, ldd):
        ran = self.run(self.tools(tmp_path, **({"ldd": ldd} if ldd else {})), program / "hx-unbound")
        assert (ran.returncode, ran.stdout) == (0, "started with \n")
