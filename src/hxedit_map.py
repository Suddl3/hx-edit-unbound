"""The map of what this project relies on inside HX Edit.exe, and its check against the executable.

The scripts injected into HX Edit (nam_view.js, tone_view.js, target_binding.js, ...) hook and call routines of
HX Edit 3.82 at fixed addresses. docs/hxedit-addresses.json lists every one of them with what it is; this module
checks that list against an HX Edit.exe on disk, and checks the scripts against the list, so a new HX Edit version
or a mistyped address is caught by tests/test_hxedit_addresses.py and not by a crash inside HX Edit.

Nothing here runs HX Edit or changes it: the executable is only read.

    python src/hxedit_map.py check            every entry of the map against the installed HX Edit.exe
    python src/hxedit_map.py unmapped         addresses the scripts use that the map does not list
    python src/hxedit_map.py probe 0x3b7ae0   what the executable holds at an address, as a map entry to fill in
    python src/hxedit_map.py render           write docs/HXEDIT-ADDRESSES.md from the JSON

All addresses are RVAs (offsets from the start of the loaded HX Edit.exe), as the scripts write them.
"""
from array import array
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
MAP = ROOT / 'docs' / 'hxedit-addresses.json'
DOC = ROOT / 'docs' / 'HXEDIT-ADDRESSES.md'
SOURCES = ROOT / 'src'
# Scripts for the macOS build of HX Edit: other addresses, another executable (listed in the map, not checked).
MACOS_SCRIPTS = ('nam_macos.js', 'tone_macos.js', 'native_mac.js')
SIGNATURE_BYTES = 8


def find_executable():
    """HX Edit.exe to check against: HX_EDIT_EXE, else where Line 6's installer puts it. None when absent."""
    named = os.environ.get('HX_EDIT_EXE')
    places = [Path(named)] if named else []
    for variable in ('ProgramFiles(x86)', 'ProgramFiles'):
        if os.environ.get(variable):
            places.append(Path(os.environ[variable]) / 'Line6' / 'HX Edit' / 'HX Edit.exe')
    return next((place for place in places if place.is_file()), None)


def load_map(path=MAP):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def rva(text):
    return int(text, 16)


class Executable:
    """A 32-bit Windows executable on disk, read by RVA, with the few indexes the checks need."""

    def __init__(self, path):
        self.path = Path(path)
        self.data = data = self.path.read_bytes()
        if data[:2] != b'MZ':
            raise ValueError(f'{path} is not a Windows executable')
        pe = struct.unpack_from('<I', data, 0x3c)[0]
        if data[pe:pe + 4] != b'PE\0\0' or struct.unpack_from('<H', data, pe + 24)[0] != 0x10b:
            raise ValueError(f'{path} is not a 32-bit Windows executable')
        count, optional = struct.unpack_from('<H', data, pe + 6)[0], struct.unpack_from('<H', data, pe + 20)[0]
        self.image_base = struct.unpack_from('<I', data, pe + 24 + 28)[0]
        self.image_size = struct.unpack_from('<I', data, pe + 24 + 56)[0]
        self.sections = []
        for index in range(count):
            at = pe + 24 + optional + index * 40
            name = data[at:at + 8].rstrip(b'\0').decode('latin1')
            virtual_size, address, raw_size, raw = struct.unpack_from('<IIII', data, at + 8)
            self.sections.append((name, address, virtual_size, raw, raw_size))
        self._calls = self._pointers = None

    def sha256(self):
        return hashlib.sha256(self.data).hexdigest()

    def section(self, address):
        for name, start, virtual_size, raw, raw_size in self.sections:
            if start <= address < start + max(virtual_size, raw_size):
                return name
        return None

    def read(self, address, length):
        for name, start, virtual_size, raw, raw_size in self.sections:
            if start <= address < start + raw_size:
                return self.data[raw + address - start:raw + address - start + min(length, start + raw_size - address)]
        return b''

    def u32(self, address):
        chunk = self.read(address, 4)
        return struct.unpack('<I', chunk)[0] if len(chunk) == 4 else None

    def _bounds(self, name):
        return next(((start, raw, raw_size) for section, start, _, raw, raw_size in self.sections if section == name), None)

    @property
    def calls(self):
        """{routine: number of direct calls to it}: every `call rel32` in .text whose target is in .text."""
        if self._calls is None:
            start, raw, size = self._bounds('.text')
            text, found, at = self.data[raw:raw + size], {}, -1
            while True:
                at = text.find(b'\xe8', at + 1)
                if at < 0 or at + 5 > size:
                    break
                target = (start + at + 5 + struct.unpack_from('<i', text, at + 1)[0]) & 0xffffffff
                if start <= target < start + size:
                    found[target] = found.get(target, 0) + 1
            self._calls = found
        return self._calls

    @property
    def pointers(self):
        """The addresses in .text that a pointer in .rdata or .data points at (class tables, callback tables)."""
        if self._pointers is None:
            start, _, size = self._bounds('.text')
            low, high, found = self.image_base + start, self.image_base + start + size, set()
            for name in ('.rdata', '.data'):
                bounds = self._bounds(name)
                if bounds:
                    words = array('I')
                    words.frombytes(self.data[bounds[1]:bounds[1] + bounds[2] // 4 * 4])
                    found.update(word - self.image_base for word in words if low <= word < high)
            self._pointers = found
        return self._pointers

    def class_name(self, table):
        """The C++ class a class table (vtable) belongs to, from the run-time type record in front of it. '' if none."""
        locator = self.u32(table - 4)
        if locator is None or self.section(locator - self.image_base) != '.rdata':
            return ''
        record = self.read(locator - self.image_base, 20)
        if len(record) < 20 or struct.unpack_from('<I', record)[0] != 0:
            return ''
        descriptor = struct.unpack_from('<I', record, 12)[0] - self.image_base
        name = self.read(descriptor + 8, 200).split(b'\0')[0].decode('latin1')
        if not name.startswith('.?A'):
            return ''
        if '?$' in name:                      # a template: its decorated name as it is
            return name[4:]
        return '::'.join(part for part in reversed(name[4:].split('@')) if part)

    def referenced(self, address):
        """True when code holds this address as a plain value (a callback handed to another routine)."""
        start, raw, size = self._bounds('.text')
        return self.data.find(struct.pack('<I', self.image_base + address), raw, raw + size) >= 0

    def call_before(self, address):
        """What a return address follows: ('direct', routine) for `call rel32`, ('indirect', hex bytes) for a call
        through a register or memory, else None."""
        head = self.read(address - 5, 5)
        if len(head) == 5 and head[0] == 0xe8:
            target = (address + struct.unpack_from('<i', head, 1)[0]) & 0xffffffff
            if self.section(target) == '.text':
                return 'direct', target
        for length in (2, 3, 6, 7):
            code = self.read(address - length, length)
            if len(code) == length and code[0] == 0xff and (code[1] >> 3) & 7 == 2 and _call_length(code) == length:
                return 'indirect', code.hex()
        return None

    def probe(self, address):
        """A map entry's kind and check for an address, from what the executable holds there."""
        section = self.section(address)
        if section is None:
            return {'kind': 'outside', 'check': {}}
        signature = self.read(address, SIGNATURE_BYTES).hex()
        if section != '.text':
            name = self.class_name(address)
            if name:
                return {'kind': 'class-table', 'check': {'class': name}}
            return {'kind': 'data', 'check': {'section': section, 'bytes': signature}}
        entry = [what for what, there in (('called', address in self.calls), ('table', address in self.pointers)) if there]
        before = self.call_before(address)
        if entry:
            return {'kind': 'routine', 'check': {'entry': entry, 'bytes': signature}}
        if self.read(address - 1, 1) in (b'\xcc', b'\xc3') and self.referenced(address):
            return {'kind': 'routine', 'check': {'entry': ['referenced'], 'bytes': signature}}
        if before:
            check = {'after_call_to': f'0x{before[1]:06x}'} if before[0] == 'direct' else {'after_indirect_call': before[1]}
            return {'kind': 'return-address', 'check': check}
        if self.read(address - 1, 1) in (b'\xcc', b'\xc3') and self.read(address, 1) in (b'\x55', b'\x53', b'\x56', b'\x8b', b'\x6a'):
            return {'kind': 'routine', 'check': {'entry': ['padding'], 'bytes': signature}}
        return {'kind': 'code', 'check': {'bytes': signature}}

    def verify(self, entry):
        """The problems with one map entry against this executable ([] when it holds)."""
        address, kind, check, problems = rva(entry['rva']), entry['kind'], entry.get('check', {}), []
        section = self.section(address)
        if section is None:
            return ['is outside the executable']
        if 'bytes' in check and not matches(self.read(address, len(check['bytes']) // 2), check['bytes']):
            problems.append(f"bytes are {self.read(address, len(check['bytes']) // 2).hex()}, expected {check['bytes']}")
        if kind in ('routine', 'return-address', 'code') and section != '.text':
            problems.append(f'is in {section}, not in code')
        if kind == 'routine':
            for what in check.get('entry', []):
                if what == 'called' and address not in self.calls:
                    problems.append('no direct call reaches it any more')
                if what == 'table' and address not in self.pointers:
                    problems.append('no table points at it any more')
                if what == 'referenced' and not self.referenced(address):
                    problems.append('no code hands it on as a callback any more')
                if what == 'padding' and self.read(address - 1, 1) not in (b'\xcc', b'\xc3'):
                    problems.append('does not follow the end of another routine')
            slot = check.get('slot')
            if slot:
                held = self.u32(rva(slot['table']) + rva(slot['offset']))
                if held is None or held - self.image_base != address:
                    problems.append(f"is not at {slot['table']} +{slot['offset']} ({slot['class']})")
                elif self.class_name(rva(slot['table'])) != slot['class']:
                    problems.append(f"{slot['table']} is not the class table of {slot['class']}")
        elif kind == 'return-address':
            before = self.call_before(address)
            if 'after_call_to' in check and before != ('direct', rva(check['after_call_to'])):
                problems.append(f"does not follow a call to {check['after_call_to']}")
            if 'after_indirect_call' in check and before != ('indirect', check['after_indirect_call']):
                problems.append(f"does not follow the call {check['after_indirect_call']}")
        elif kind == 'class-table':
            name = self.class_name(address)
            if name != check.get('class'):
                problems.append(f"is the class table of {name or 'nothing'}, expected {check.get('class')}")
        elif kind == 'data' and section != check.get('section', section):
            problems.append(f"is in {section}, expected {check['section']}")
        return problems


def _call_length(code):
    """Length of an `FF /2` indirect call from its ModRM byte (32-bit addressing)."""
    mode, base = code[1] >> 6, code[1] & 7
    length = 2 + (1 if mode != 3 and base == 4 else 0)
    if mode == 1:
        length += 1
    elif mode == 2 or (mode == 0 and base == 5):
        length += 4
    return length


def matches(actual, pattern):
    """Bytes against a hex pattern in which ?? stands for any byte (as the scripts' own guards write it)."""
    return len(actual) * 2 == len(pattern) and all(
        pattern[2 * index:2 * index + 2] == '??' or pattern[2 * index:2 * index + 2].lower() == f'{byte:02x}'
        for index, byte in enumerate(actual))


# ---- the scripts

LITERAL = re.compile(r'\b0x([0-9a-fA-F]{6})\b')
GUARD = re.compile(r"'([0-9a-f]{5,6})'\s*:\s*'((?:[0-9a-f]{2}|\?\?)+)'")
GUARD_READ = re.compile(r"read\(0x([0-9a-f]{5,6}),\s*\d+\)\s*===\s*'((?:[0-9a-f]{2})+)'")


def split_comment(line, in_block):
    """(code, comment, still in a block comment) for one line of JavaScript: quotes are honoured, regular
    expression literals are not (none of the scripts puts // in one)."""
    code, comment, quote, index = [], [], None, 0
    while index < len(line):
        pair = line[index:index + 2]
        if in_block:
            end = line.find('*/', index)
            if end < 0:
                comment.append(line[index:])
                break
            comment.append(line[index:end])
            index, in_block = end + 2, False
        elif quote:
            code.append(line[index])
            if line[index] == '\\':
                code.append(line[index + 1:index + 2])
                index += 1
            elif line[index] == quote:
                quote = None
            index += 1
        elif pair == '//':
            comment.append(line[index:])
            break
        elif pair == '/*':
            in_block, index = True, index + 2
        else:
            if line[index] in '\'"`':
                quote = line[index]
            code.append(line[index])
            index += 1
    return ''.join(code), ''.join(comment), in_block


def scan_scripts(folder=SOURCES, names=None):
    """Every use of an HX Edit address in the scripts: a list of dicts {file, line, rva, use, guard}.

    use is "code" (a 0x…… literal outside comments), "guard" (a row of a script's own byte-check table, guard = its
    hex pattern) or "comment". The macOS scripts are left out: they are for another executable."""
    found = []
    for path in sorted(Path(folder).glob('*.js')):
        if path.name in MACOS_SCRIPTS or (names is not None and path.name not in names):
            continue
        in_block = False
        for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
            code, comment, in_block = split_comment(line, in_block)
            for pattern in (GUARD, GUARD_READ):
                for match in pattern.finditer(code):
                    found.append({'file': path.name, 'line': number, 'rva': int(match.group(1), 16), 'use': 'guard',
                                  'guard': match.group(2)})
            for text, use in ((code, 'code'), (comment, 'comment')):
                for match in LITERAL.finditer(text):
                    found.append({'file': path.name, 'line': number, 'rva': int(match.group(1), 16), 'use': use})
    return found


def unmapped(mapping, uses=None, image_size=None):
    """Addresses the scripts' code uses that the map neither lists nor names as not-an-address."""
    known = {rva(entry['rva']) for entry in mapping['addresses']} | {rva(value) for value in mapping['not_addresses']}
    limit = image_size or rva(mapping['target']['image_size'])
    missing = {}
    for use in scan_scripts() if uses is None else uses:
        if use['use'] != 'comment' and 0x1000 <= use['rva'] < limit and use['rva'] not in known:
            missing.setdefault(use['rva'], []).append(f"{use['file']}:{use['line']}")
    return missing


def check_map(executable, mapping):
    """{rva text: [problems]} for every entry of the map that does not hold in this executable."""
    failed = {}
    for entry in mapping['addresses']:
        problems = executable.verify(entry)
        if problems:
            failed[f"{entry['rva']} {entry['name']}"] = problems
    return failed


def check_guards(executable, uses=None):
    """The scripts' own byte checks that this executable would fail: {"file:line 0xrva": what is there}."""
    failed = {}
    for use in scan_scripts() if uses is None else uses:
        if use['use'] == 'guard':
            actual = executable.read(use['rva'], len(use['guard']) // 2)
            if not matches(actual, use['guard']):
                failed[f"{use['file']}:{use['line']} 0x{use['rva']:06x}"] = f"{actual.hex()} is there, the script expects {use['guard']}"
    return failed


def check_inventory(executable, mapping):
    """Event codes, widget ids and key strings the map says HX Edit holds, and that this copy does not."""
    failed = {}
    start, raw, size = executable._bounds('.text')
    resources = executable.path.parent / 'res'
    for event in mapping.get('events', []):
        if event.get('in_hx_edit') == 'exe' and executable.data.find(struct.pack('<I', rva(event['code'])), raw, raw + size) < 0:
            failed[f"event {event['code']} {event['fourcc']}"] = 'the executable no longer uses this value'
    for widget in mapping.get('widget_ids', []):
        for name in [name for name in widget.get('in_hx_edit', '').split(', ') if name.endswith('.xml')] if resources.is_dir() else []:
            file = resources / name
            if not file.is_file() or f"id=\"{widget['fourcc']}\"" not in file.read_text(encoding='utf-8', errors='replace'):
                failed[f"widget id {widget['fourcc']}"] = f'res/{name} no longer has a widget with this id'
    for string in mapping.get('strings', []):
        if string.get('in_hx_edit') == 'exe' and executable.data.find(string['text'].encode('latin1', 'replace') + b'\0') < 0:
            failed[f"string {string['text']!r}"] = 'the executable no longer holds this text'
    return failed


# ---- the document

CONFIDENCE = {
    'high': 'the executable confirms what kind of thing it is, and the scripts\' code uses it',
    'medium': 'the executable confirms what kind of thing it is but only comments name it; or it is a place inside '
              'a routine that code uses, known by its bytes',
    'low': 'named in a comment only, and only its bytes are recorded',
}


def describe_check(entry):
    check, kind = entry.get('check', {}), entry['kind']
    parts = []
    if kind == 'class-table':
        parts.append(f"class name `{check.get('class')}`")
    if 'slot' in check:
        parts.append(f"slot +{check['slot']['offset']} of `{check['slot']['class']}`")
    if 'called' in check.get('entry', []):
        parts.append('called directly')
    if 'table' in check.get('entry', []) and 'slot' not in check:
        parts.append('in a table')
    if 'referenced' in check.get('entry', []):
        parts.append('handed on as a callback')
    if check.get('entry') == ['padding']:
        parts.append('starts after another routine')
    if 'after_call_to' in check:
        parts.append(f"follows a call to `{check['after_call_to']}`")
    if 'after_indirect_call' in check:
        parts.append('follows an indirect call')
    if 'bytes' in check:
        parts.append(f"bytes `{check['bytes']}`")
    return '; '.join(parts)


def render(mapping):
    target, lines = mapping['target'], []
    add = lines.append
    add('# What HX Edit Unbound relies on inside HX Edit.exe')
    add('')
    add('Generated from `docs/hxedit-addresses.json` by `python src/hxedit_map.py render`. Edit the JSON, not this file.')
    add('')
    add(f"Target: {target['name']}, SHA-256 `{target['sha256']}`, image base `{target['image_base']}`. Every address")
    add('is an RVA: an offset from where HX Edit.exe is loaded, as the scripts write it (`base.add(0x3b7ae0)`).')
    add('')
    add('`tests/test_hxedit_addresses.py` checks every row against the installed HX Edit.exe (it is skipped when HX')
    add('Edit is not installed; `HX_EDIT_EXE` names another copy), checks the byte guards the scripts carry, and fails')
    add('when a script uses an address that is not listed here. To add one: `python src/hxedit_map.py probe 0x……`')
    add('prints the entry to fill in.')
    add('')
    add('How sure:')
    add('')
    for level, meaning in CONFIDENCE.items():
        add(f'- **{level}**: {meaning}.')
    add('')
    add('"Checked by" is what the test proves from the executable. It proves the kind of thing at the address (a')
    add('routine\'s start, the place a named call returns to, a class\'s table by its class name), not what the')
    add('routine does: that comes from the code that uses it and the notes in `what`.')
    add('')
    kinds = (('routine', 'Routines (hooked or called)'), ('return-address', 'Return addresses (how a hook tells one caller from another)'),
             ('class-table', 'Class tables (how an object is recognised)'), ('code', 'Places inside routines'), ('data', 'Data'))
    for kind, title in kinds:
        rows = [entry for entry in mapping['addresses'] if entry['kind'] == kind]
        if not rows:
            continue
        add(f'## {title}')
        add('')
        add('| Address | Name | What it is | Used by | How sure | Checked by |')
        add('|---|---|---|---|---|---|')
        for entry in rows:
            used = ', '.join(f"{name} ({'/'.join(roles)})" for name, roles in sorted(entry['used_by'].items()))
            add(f"| `{entry['rva']}` | {entry['name']} | {entry['what']} | {used} | {entry['confidence']} | {describe_check(entry)} |")
        add('')
    add('## Numbers that look like addresses and are not')
    add('')
    for value, meaning in mapping['not_addresses'].items():
        add(f'- `{value}`: {meaning}')
    add('')
    for key, title, columns in (
            ('structures', 'Object layouts (field offsets)', None),
            ('vtable_slots', 'Methods reached through an object\'s class table', ('class_or_vtable', 'slot_offset', 'expected_function', 'meaning', 'used_in')),
            ('events', 'Event codes', ('code', 'fourcc', 'in_hx_edit', 'meaning', 'used_in')),
            ('widget_ids', 'Widget ids', ('id', 'fourcc', 'stock_or_ours', 'in_hx_edit', 'meaning', 'used_in')),
            ('commands', 'Command, operation and device numbers', ('number', 'space', 'meaning', 'used_in')),
            ('strings', 'Key strings', ('text', 'in_hx_edit', 'meaning', 'used_in'))):
        rows = mapping.get(key) or []
        if not rows:
            continue
        add(f'## {title}')
        add('')
        if key == 'structures' and mapping.get('inventory_note'):
            add(mapping['inventory_note'])
            add('')
        if key == 'structures':
            for structure in rows:
                add(f"### {structure['name']}")
                add('')
                add('| Offset | Meaning | Access | In code | Known from | Used in |')
                add('|---|---|---|---|---|---|')
                for field in structure['fields']:
                    add(f"| `+{field['offset']}` | {cell(field.get('meaning'))} | {field.get('access', '')} | "
                        f"{'yes' if field.get('in_code', True) else 'comment'} | {cell(field.get('evidence'))} | {cell(field.get('used_in'))} |")
                add('')
        else:
            add('| ' + ' | '.join(columns) + ' |')
            add('|' + '---|' * len(columns))
            for row in rows:
                add('| ' + ' | '.join(cell(row.get(column)) for column in columns) + ' |')
            add('')
    if mapping.get('inventory_notes'):
        add('## Things the readers of the scripts noticed')
        add('')
        for note in mapping['inventory_notes']:
            add(f'- {note}')
        add('')
    if mapping.get('macos'):
        add('## macOS scripts (not checked)')
        add('')
        add('`nam_macos.js` and `tone_macos.js` are for the macOS build of HX Edit, another executable that is not on')
        add('this PC. Their addresses are listed as written; nothing checks them.')
        add('')
        add('| Address | File | Line of code |')
        add('|---|---|---|')
        for row in mapping['macos']:
            add(f"| `{row['address']}` | {row['file']}:{row['line']} | `{cell(row['text'])}` |")
        add('')
    return '\n'.join(lines) + '\n'


def cell(value):
    if isinstance(value, list):
        value = ', '.join(str(item) for item in value)
    return str(value if value is not None else '').replace('|', '\\|').replace('\n', ' ')


def main(arguments):
    command = arguments[0] if arguments else 'check'
    mapping = load_map()
    if command == 'render':
        DOC.write_text(render(mapping), encoding='utf-8', newline='\n')
        print(f'wrote {DOC}')
        return 0
    if command == 'unmapped':
        missing = unmapped(mapping)
        for value, places in sorted(missing.items()):
            print(f"0x{value:06x}  {', '.join(places)}")
        print(f'{len(missing)} address(es) used by the scripts and not in the map')
        return 1 if missing else 0
    path = Path(arguments[2]) if command == 'probe' and len(arguments) > 2 else Path(arguments[1]) if command == 'check' and len(arguments) > 1 else find_executable()
    if path is None:
        print('HX Edit.exe was not found: install HX Edit or set HX_EDIT_EXE.')
        return 2
    executable = Executable(path)
    if command == 'probe':
        address = rva(arguments[1])
        found = executable.probe(address)
        print(json.dumps({'rva': f'0x{address:06x}', 'kind': found['kind'], 'name': '', 'what': '', 'confidence': '',
                          'used_by': {}, 'check': found['check']}, indent=2))
        return 0
    same = executable.sha256() == mapping['target']['sha256']
    print(f"{path}: {'the HX Edit the map was made for' if same else 'NOT the HX Edit the map was made for (' + mapping['target']['name'] + ')'}")
    failed = {**check_map(executable, mapping), **check_guards(executable), **check_inventory(executable, mapping)}
    for name, problems in failed.items():
        print(f"  {name}: {problems if isinstance(problems, str) else '; '.join(problems)}")
    print(f"{len(mapping['addresses'])} addresses, the scripts' byte guards, {len(mapping.get('events', []))} event codes, "
          f"{len(mapping.get('widget_ids', []))} widget ids, {len(mapping.get('strings', []))} strings: {len(failed)} problem(s)")
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
