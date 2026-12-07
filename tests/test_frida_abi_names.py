"""Every NativeFunction / NativeCallback in the injected scripts names an ABI Frida knows.

Frida rejects an unknown ABI name only when the script runs ("invalid abi specified"), and a hook
that builds its NativeFunctions up front then skips itself whole. 32-bit Windows cdecl is
'mscdecl' in Frida; plain 'cdecl' is not a name it takes.
"""

import pathlib
import re
import unittest

SRC = pathlib.Path(__file__).resolve().parent.parent / 'src'

# Frida's names (gum's NativeFunction / NativeCallback ABI table).
KNOWN = {'default', 'sysv', 'stdcall', 'thiscall', 'fastcall', 'mscdecl', 'win64', 'unix64', 'vfp'}

START = re.compile(r'new\s+Native(?:Function|Callback)\s*\(')
STRING = re.compile(r"""'([^'\\]*)'|"([^"\\]*)\"""")


def calls(text):
    """The argument text of each NativeFunction / NativeCallback call, brackets matched."""
    for match in START.finditer(text):
        depth, i = 1, match.end()
        while i < len(text) and depth:
            depth += {'(': 1, '[': 1, '{': 1, ')': -1, ']': -1, '}': -1}.get(text[i], 0)
            i += 1
        yield match.start(), text[match.end():i - 1]


def top_level(args):
    """The call's arguments with anything inside brackets blanked, so a callback body or a type list
    does not count as an argument of its own."""
    out, depth = [], 0
    for ch in args:
        if ch in '([{':
            depth += 1
        if depth == 0:
            out.append(ch)
        if ch in ')]}':
            depth -= 1
    return ''.join(out)


class FridaAbiNames(unittest.TestCase):
    def test_every_abi_name_is_one_frida_knows(self):
        seen, bad = 0, []
        for path in sorted(SRC.rglob('*')):
            if path.suffix not in {'.js', '.py', '.html'}:
                continue
            text = path.read_text(encoding='utf-8', errors='replace')
            for start, args in calls(text):
                outer = top_level(args)
                parts = [part.strip() for part in outer.split(',')]
                # (target/body, return type, [arg types], abi): the abi is a fourth argument.
                if len(parts) < 4:
                    continue
                literal = STRING.fullmatch(parts[3])
                abi = literal and (literal.group(1) if literal.group(1) is not None else literal.group(2))
                if abi is None:
                    continue
                seen += 1
                if abi not in KNOWN:
                    line = text.count('\n', 0, start) + 1
                    bad.append(f'{path.name}:{line}: {abi!r}')
            for match in re.finditer(r'\babi\s*:\s*[\'"](\w+)[\'"]', text):
                seen += 1
                if match.group(1) not in KNOWN:
                    line = text.count('\n', 0, match.start()) + 1
                    bad.append(f'{path.name}:{line}: {match.group(1)!r}')
        self.assertGreater(seen, 50, 'the check found too few ABI names to be reading the scripts')
        self.assertEqual(bad, [], 'ABI names Frida does not know')


if __name__ == '__main__':
    unittest.main()
