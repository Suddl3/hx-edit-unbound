"""step1_four_streams.open_stream builds its hx_ctl.Channel without __init__ (it opens with no SYN retry), so it must set
everything __init__ does, or the Channel's own reads fail on the first attribute it lacks (2026-12-09: `bridge`, which
hx-unbound-floor #56's stall nudge reads in _take). Checked against the Floor tools' source: HX_UNBOUND_FLOOR, or
../hx-unbound-floor; skips without either."""
import ast
import inspect
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src' / 'link_bridge'))

import step1_four_streams as step1  # noqa: E402

AUTO = step1.floor_tools()


def stored(fn_src, name):
    """The attributes `name.X = ...` stores in the source."""
    out = set()
    for node in ast.walk(ast.parse(fn_src)):
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store) and \
                isinstance(node.value, ast.Name) and node.value.id == name:
            out.add(node.attr)
    return out


@pytest.mark.skipif(AUTO is None, reason='no hx-unbound-floor checkout with the Floor tools (set HX_UNBOUND_FLOOR)')
def test_open_stream_sets_what_channel_init_sets():
    src = (Path(AUTO) / 'hx' / 'hx_ctl.py').read_text(encoding='utf-8')
    channel = next(n for n in ast.parse(src).body if isinstance(n, ast.ClassDef) and n.name == 'Channel')
    init = next(f for f in channel.body if isinstance(f, ast.FunctionDef) and f.name == '__init__')
    wanted = stored(ast.unparse(init), 'self')
    have = stored(inspect.getsource(step1.open_stream), 'ch')
    assert wanted <= have, 'open_stream lacks %s' % sorted(wanted - have)


def test_the_bridge_flag_is_true_only_through_the_pipe():
    class Channel:                                  # (an hx_ctl.Channel from tools before #56: no bridge attribute)
        def _write(self, data):
            pass

        def _read_msg(self, timeout):
            return 1, 6, bytes([6])

    class Stream:
        def __init__(self, *a, **k):
            pass

        def connect(self, timeout):
            pass

    class Tools:
        _STREAMS = []

    Tools.Channel = Channel
    hxu = type('hxu', (), {'Stream': Stream})
    pipe = step1.PipeLink.__new__(step1.PipeLink)
    usb = object()
    assert step1.open_stream(Tools, hxu, pipe, 'bridge', 0x10F0, 0x03F1, 6, 1.0).bridge is True
    assert step1.open_stream(Tools, hxu, usb, 'bridge', 0x10F0, 0x03ED, 6, 1.0).bridge is False
