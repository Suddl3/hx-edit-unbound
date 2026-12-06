"""The map of what the scripts rely on inside HX Edit.exe (docs/hxedit-addresses.json, src/hxedit_map.py).

Three things are checked: the scripts use no address the map does not list (a new or mistyped address fails here,
with or without HX Edit on the PC); the map and the scripts' own byte guards hold in the installed HX Edit.exe
(skipped when it is not installed; HX_EDIT_EXE names another copy); and the checker itself refuses wrong entries,
on a small executable built in the test, so that part runs everywhere. HX Edit is only read, never started.
"""
import os
import struct

import pytest

import hxedit_map as M

MAPPING = M.load_map()
EXE = M.find_executable()
needs_hx_edit = pytest.mark.skipif(EXE is None, reason='HX Edit.exe is not installed (HX_EDIT_EXE names a copy to check)')
KINDS = {'routine', 'return-address', 'class-table', 'code', 'data'}
CODE_USES = {'hook', 'replace', 'call', 'return-check', 'class-check', 'ref', 'guard'}


@pytest.fixture(scope='module')
def executable():
    """The HX Edit to check. One found where the installer puts it but not the build the map was made for (another
    version, or the 64-bit one) skips these tests: the map is for that one build. HX_EDIT_EXE checks any copy anyway."""
    found = M.Executable(EXE)
    if not os.environ.get('HX_EDIT_EXE') and found.sha256() != MAPPING['target']['sha256']:
        pytest.skip(f"{EXE} is not {MAPPING['target']['name']} (SHA-256 differs), the HX Edit the map was made for; "
                    'HX_EDIT_EXE names a copy to check anyway')
    return found


def lines(problems):
    return '\n'.join(f'  {name}: {what if isinstance(what, str) else "; ".join(what)}' for name, what in problems.items())


# ---- without HX Edit: the map and the scripts agree

def test_the_map_is_well_formed():
    addresses = [M.rva(entry['rva']) for entry in MAPPING['addresses']]
    assert addresses == sorted(set(addresses)), 'entries are in address order, each address once'
    limit = M.rva(MAPPING['target']['image_size'])
    for entry in MAPPING['addresses']:
        assert entry['rva'] == f"0x{M.rva(entry['rva']):06x}"
        assert 0x1000 <= M.rva(entry['rva']) < limit
        assert entry['kind'] in KINDS and entry['confidence'] in M.CONFIDENCE
        assert entry['name'] and entry['what'] and entry['used_by'] and entry['check'], entry['rva']
        for uses in entry['used_by'].values():
            assert uses and set(uses) <= CODE_USES | {'comment'}, entry['rva']
    assert not set(addresses) & {M.rva(value) for value in MAPPING['not_addresses']}
    for structure in MAPPING['structures']:
        assert structure['name'] and structure['fields']
        for field in structure['fields']:
            assert field['offset'].startswith('0x') and field['meaning'] and field['used_in'], structure['name']


def test_the_scripts_use_only_addresses_the_map_lists():
    missing = M.unmapped(MAPPING)
    assert not missing, ('addresses in the scripts that docs/hxedit-addresses.json does not list (add them: '
                         '"python src/hxedit_map.py probe 0x..." prints the entry; or fix the typo):\n'
                         + '\n'.join(f"  0x{value:06x}  {', '.join(places)}" for value, places in sorted(missing.items())))


def test_the_map_names_no_use_the_scripts_no_longer_have():
    used = {}
    for use in M.scan_scripts():
        if use['use'] != 'comment':
            used.setdefault(use['rva'], set()).add(use['file'])
    stale = [f"{entry['rva']} {name}" for entry in MAPPING['addresses'] for name, uses in entry['used_by'].items()
             if name.endswith('.js') and set(uses) & CODE_USES and name not in used.get(M.rva(entry['rva']), ())]
    assert not stale, f'the map says these scripts use these addresses in code, and they do not: {stale}'


def test_the_document_is_made_from_the_map():
    assert M.DOC.read_text(encoding='utf-8') == M.render(MAPPING), 'run: python src/hxedit_map.py render'


def test_comments_are_told_from_code():
    assert M.split_comment("const a = base.add(0x3b7ae0);   // as 0x21a470 does", False) == (
        'const a = base.add(0x3b7ae0);   ', '// as 0x21a470 does', False)
    assert M.split_comment("send('http://x/0x123456'); /* 0x111111", False) == ("send('http://x/0x123456'); ", ' 0x111111', True)
    assert M.split_comment('still 0x222222 */ at(0x333333)', True) == (' at(0x333333)', 'still 0x222222 ', False)


def test_a_new_address_in_a_script_is_reported(tmp_path):
    (tmp_path / 'new.js').write_text("// seen at 0x3b7ae1\nconst guards = { '3b7ae2': '558bec' };\n"
                                     "Interceptor.attach(base.add(0x3b7ae3), {});\nconst find = base.add(0x3b7ae0);\n", encoding='utf-8')
    uses = M.scan_scripts(tmp_path)
    assert [(use['rva'], use['use']) for use in uses] == [(0x3b7ae1, 'comment'), (0x3b7ae2, 'guard'), (0x3b7ae3, 'code'), (0x3b7ae0, 'code')]
    assert M.unmapped(MAPPING, uses) == {0x3b7ae2: ['new.js:2'], 0x3b7ae3: ['new.js:3']}


# ---- without HX Edit: the checker refuses wrong entries (a small executable made here)

BASE, TEXT, RDATA = 0x400000, 0x1000, 0x2000


def small_executable(path):
    """A 32-bit executable with one class (Thing, one routine in its table), a second routine that calls the first,
    and a call through a register: enough for every kind of check."""
    text = bytearray(b'\xcc' * 0x200)
    text[0x00:0x06] = bytes.fromhex('558bec5dc3cc')                       # 0x1000: Thing::run
    text[0x20:0x23] = bytes.fromhex('558bec')                             # 0x1020: caller
    text[0x23:0x28] = b'\xe8' + struct.pack('<i', 0x1000 - 0x1028)        #   call 0x1000 -> returns to 0x1028
    text[0x28:0x2a] = bytes.fromhex('ffd0')                               #   call eax    -> returns to 0x102a
    text[0x2a:0x2c] = bytes.fromhex('5dc3')
    rdata = bytearray(0x200)
    struct.pack_into('<I', rdata, 0x00, BASE + RDATA + 0x40)              # the locator of the class table at 0x2004
    struct.pack_into('<I', rdata, 0x04, BASE + TEXT)                      # its slot 0: Thing::run
    struct.pack_into('<IIIII', rdata, 0x40, 0, 0, 0, BASE + RDATA + 0x80, 0)
    rdata[0x88:0x88 + 12] = b'.?AVThing@@\0'
    header = bytearray(0x400)
    header[:2] = b'MZ'
    struct.pack_into('<I', header, 0x3c, 0x80)
    header[0x80:0x84] = b'PE\0\0'
    struct.pack_into('<HH', header, 0x84, 0x14c, 2)                       # machine, sections
    struct.pack_into('<H', header, 0x94, 0xe0)                            # optional header size
    struct.pack_into('<H', header, 0x98, 0x10b)
    struct.pack_into('<I', header, 0x98 + 28, BASE)
    struct.pack_into('<I', header, 0x98 + 56, 0x3000)
    for index, (name, address, raw) in enumerate(((b'.text', TEXT, 0x400), (b'.rdata', RDATA, 0x600))):
        at = 0x98 + 0xe0 + index * 40
        header[at:at + len(name)] = name
        struct.pack_into('<IIII', header, at + 8, 0x200, address, 0x200, raw)
    path.write_bytes(bytes(header) + bytes(text) + bytes(rdata))
    return M.Executable(path)


def entry(address, kind, **check):
    return {'rva': f'0x{address:06x}', 'kind': kind, 'name': 'x', 'check': check}


def test_the_checker_reads_what_is_at_an_address(tmp_path):
    small = small_executable(tmp_path / 'small.exe')
    assert small.class_name(0x2004) == 'Thing'
    assert small.probe(0x1000) == {'kind': 'routine', 'check': {'entry': ['called', 'table'], 'bytes': '558bec5dc3cccccc'}}
    assert small.probe(0x1028) == {'kind': 'return-address', 'check': {'after_call_to': '0x001000'}}
    assert small.probe(0x102a) == {'kind': 'return-address', 'check': {'after_indirect_call': 'ffd0'}}
    assert small.probe(0x2004) == {'kind': 'class-table', 'check': {'class': 'Thing'}}
    assert small.probe(0x1001)['kind'] == 'code'


def test_the_checker_accepts_right_entries_and_refuses_wrong_ones(tmp_path):
    small = small_executable(tmp_path / 'small.exe')
    slot = {'table': '0x002004', 'class': 'Thing', 'offset': '0x0'}
    right = [entry(0x1000, 'routine', entry=['called', 'table'], bytes='558bec5d', slot=slot),
             entry(0x1028, 'return-address', after_call_to='0x001000'),
             entry(0x102a, 'return-address', after_indirect_call='ffd0'),
             entry(0x2004, 'class-table', **{'class': 'Thing'}),
             entry(0x1023, 'code', bytes='e8??ffffff')]
    assert [small.verify(one) for one in right] == [[], [], [], [], []]
    wrong = [entry(0x1001, 'routine', entry=['called'], bytes='8bec5dc3'),          # one byte off: not a call's target
             entry(0x1000, 'routine', entry=['called'], bytes='558bec83'),          # another version's bytes
             entry(0x1020, 'routine', entry=['table'], bytes='558bec', slot=slot),  # not in the class's table
             entry(0x1029, 'return-address', after_call_to='0x001000'),
             entry(0x1028, 'return-address', after_call_to='0x001020'),             # follows a call to another routine
             entry(0x2008, 'class-table', **{'class': 'Thing'}),
             entry(0x2004, 'class-table', **{'class': 'Other'}),
             entry(0x2004, 'routine', entry=['called'], bytes='00104000'),          # data, not code
             entry(0x9000, 'routine', entry=['called'], bytes='55')]
    for one in wrong:
        assert small.verify(one), one


def test_the_scripts_guard_patterns_allow_any_byte_where_they_say_so():
    assert M.matches(bytes.fromhex('558bec6aff68a1b2c3d4'), '558bec6aff68????????')
    assert not M.matches(bytes.fromhex('558bec6afe68a1b2c3d4'), '558bec6aff68????????')
    assert not M.matches(bytes.fromhex('558bec'), '558bec6a')


# ---- with HX Edit installed: the map against the real executable

@needs_hx_edit
def test_every_address_holds_in_the_installed_hx_edit(executable):
    failed = M.check_map(executable, MAPPING)
    version = '' if executable.sha256() == MAPPING['target']['sha256'] else (
        f"\n{EXE} is not {MAPPING['target']['name']}, the HX Edit the map was made for: every address has to be found again.")
    assert not failed, f'{len(failed)} of {len(MAPPING["addresses"])} addresses do not hold in {EXE}:\n{lines(failed)}{version}'


@needs_hx_edit
def test_the_scripts_own_byte_guards_hold_in_the_installed_hx_edit(executable):
    failed = M.check_guards(executable)
    assert not failed, f'byte guards in the scripts that {EXE} would fail:\n{lines(failed)}'


@needs_hx_edit
def test_event_codes_widget_ids_and_key_strings_are_still_in_hx_edit(executable):
    failed = M.check_inventory(executable, MAPPING)
    assert not failed, f'values the scripts use that {EXE.parent} no longer holds:\n{lines(failed)}'


@needs_hx_edit
def test_a_mistyped_address_is_caught(executable):
    # One digit off in a routine, a return address and a class table: each must fail its check.
    for kind in ('routine', 'return-address', 'class-table'):
        real = next(one for one in MAPPING['addresses'] if one['kind'] == kind and one['confidence'] == 'high')
        assert executable.verify(real) == []
        assert executable.verify({**real, 'rva': f"0x{M.rva(real['rva']) + 0x10:06x}"}), real['rva']
