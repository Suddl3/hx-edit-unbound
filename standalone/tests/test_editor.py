"""hxhost/editor.py: a module in both folders is taken from parts/."""
import sys

from hxhost import editor


def test_parts_come_before_src_whatever_was_there(monkeypatch):
    src, parts = str(editor.SRC), str(editor.PARTS)
    for before in ([], [src], [parts], [src, parts], [parts, src], ["else", src]):
        monkeypatch.setattr(sys, "path", list(before))
        editor.on_path()
        assert sys.path.index(parts) < sys.path.index(src), before
        now = list(sys.path)
        editor.on_path()
        assert sys.path == now, before
