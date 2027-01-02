"""What the editor expects of the Floor's capture store: the wire of command 0x13 (librarian service) and the Floor
firmware's numbers it is written against, in one place. The firmware side (hx-unbound-floor: the store command module
and the 0x4f identify reply) is built to the same table; a number that moves there moves here, and nowhere else.

floor_capture_store (the client) and floor_firmware (the 0x4f reader) take everything from this module.
"""

COMMAND = 0x13

# Operations (request key 1). 0..7 are the store's own; 0x48 ARM_WRITES is the write gate (the release unlock).
OP = dict(INFO=0, LIST=1, BEGIN=2, PUT=3, COMMIT=4, ABORT=5, DELETE=6, READ=7, SELECT=9,
          # the write gate: {12: ARM_MAGIC, 13: 1 arm / 0 lock} -> {14: the gate now, 1 open / 0 locked}. It stays in
          # the release firmware (the one debug-range operation that does). A test-firmware build answers it -32 (busy)
          # while a split COMMIT runs, a lock included: the client then counts the lock unconfirmed (never a failure)
          ARM_WRITES=0x48,
          # test firmware only (its NAM_STORE_DEBUG operations): the launcher never sends these
          STAGED_CRC=0x40, SELECT_STAGED=0x41, TORN=0x42, CRAFT=0x43, SLOW_COMMIT=0x44,
          PUSH_FLIPPED=0x49, COMMIT_MODE=0x4A)
DEBUG_OPS = frozenset(v for name, v in OP.items() if v >= 0x40 and name != 'ARM_WRITES')
ARM_MAGIC = 0x57524954                                  # ARM_WRITES key 12, on a lock as well as on an arm: "WRIT"
GATE_OPEN, GATE_LOCKED = 1, 0                           # ARM_WRITES key 13 (and the gate in key 14 of its reply)

# Request keys (P) and result keys (R). Numbers marked [inferred] are not fixed by the plans. A reply may use the names
# as text keys instead of the numbers; both are read.
P = dict(op=1, token=2, offset=3, data=4, kind=5, total=6, crc=7, name=8, cid=9, layout=10, idx=11, length=12,
         flag=13,
         magic=12,                                      # ARM_WRITES: ARM_MAGIC (the gate's flag is `flag`, key 13)
         start=2, count=3,                              # LIST: first entry and how many (at most PAGE)
         vmap=14)                                       # BEGIN's value-map id [inferred: the plans name only layout]
R = dict(fmt=1, n=2, file_max=3, put_max=4, mounted=5, free=6, staging=7, uptime_ok=8,     # INFO [inferred keys]
         layout=10, armed=14, vmap=15,                  # armed = the write gate (the ARM_WRITES reply's key 14)
         token=2, idx=11, next_offset=3, crc=7,         # BEGIN {token, idx, put_max}, PUT, COMMIT {idx, crc}, SELECT
         total=1, entries=2,                            # LIST {total, entries} [inferred: a non-empty map, even empty]
         kind=5, length=6, name=8, cid=9, state=16,     # one LIST entry [inferred keys]
         # INFO's run-time words on the test firmware (its reply map); None where a build lacks them
         sel=16, sel_staged=17, staged_len=18, flip_req=19, commit_mode=20, afb_state=21, afb_reason=22, cap=23,
         template_ok=24, have=25, push_us=26, pushes=27, push_fails=28, repairs_refused=29,
         phase=30, written=31, result=32, commit_idx=33, gen=34,     # phase: 0 idle, 1 running, 2 done, 3 failed
         idle_st=35)                                    # INFO: the idle mount's state (IDLE_*), in every store build
# INFO key 35's low byte: what the Floor's own (unarmed) mount of the store came to. An unarmed mount never formats:
# a store that was never formatted reads BLANK (mounted 0) until the first armed operation formats it. A card read
# error or a store of another format ends FOREIGN, then GIVEN_UP; never BLANK. Bits 8..15: how many tries said "not ours".
IDLE_PENDING, IDLE_MOUNTED, IDLE_BLANK, IDLE_FOREIGN, IDLE_GIVEN_UP, IDLE_HOST = 0, 1, 2, 3, 4, 5
IDLE_STATE_MASK = 0xFF
FLAG_REPLACE = 1                                        # COMMIT (and BEGIN) flag 13 = 1 re-sends to an occupied number
FLAG_DAMAGED = 1                                        # DELETE flag 13 = 1: a file listed damaged (it has no cid)
KIND_FULL = 1                                           # "raw values v1": the Full's table values

# --- NAM Lite captures in the store (one 1..128 number space shared with the Full) -------------------------------------
# The firmware's store design fixes the wire; what is still
# this editor's guess is marked [assumed]. Change it here and nowhere else.
KIND_LITE = 2                                           # an A2 Lite capture (the IR-slot image, 2,048 float32 words)
KIND_PEDAL = 3                                          # a NAM Pedal model (the same 2,048-word image, 627 words used)
KINDS = (KIND_FULL, KIND_LITE, KIND_PEDAL)
# The Lite kind's layer byte (the header's flags byte, mirrored from word 7): 0 the original (all 23 layers; word 7 = 0
# or 23/32), 16 Light, 14 Lighter. Kinds 1 and 3 carry none (COMMIT refuses one).
LAYERS_ORIGINAL, LAYERS_LIGHT, LAYERS_LIGHTER = 0, 16, 14
LAYERS_PEDAL = 0
# The variants of one capture, as the editor names them: variant -> (kind, layer byte). The Full has no layer byte.
VARIANTS = {'full': (KIND_FULL, None), 'original': (KIND_LITE, LAYERS_ORIGINAL), 'light16': (KIND_LITE, LAYERS_LIGHT),
            'light14': (KIND_LITE, LAYERS_LIGHTER), 'pedal': (KIND_PEDAL, LAYERS_PEDAL)}
LITE_VARIANTS = ('original', 'light16', 'light14', 'pedal')
LITE_PLEN = 8192                                        # a kind 2 / 3 store file's payload: the IR slot's data chunk
# The blocks that play from the store and what each can play, its own variant first (a Lite n block's kernel plays any
# capture of at most n layers). What a block plays on the connected Floor: floor_firmware.block_plays, never this table
# alone (a firmware may give a block its own variant only).
BLOCK_VARIANTS = {'HD2_AmpNAMA2Full': ('full',), 'HD2_AmpNAMLite': ('original', 'light16', 'light14'),
                  'HD2_AmpNAMLite16': ('light16', 'light14'), 'HD2_AmpNAMLite14': ('light14',),
                  'HD2_AmpNAMPedal': ('pedal',)}


def kind_word(kind, layers=None):
    """BEGIN's key 5 for a kind: the kind in its low byte, a Lite's layer byte in its second (0x1002 = Lite 16)."""
    return kind | ((layers or 0) << 8)


def split_kind(value):
    """(kind, layer byte) of a key-5 value. The layer byte is None for kind 1 (the Full has none). A LIST entry's key 5 is
    read the same way as BEGIN's [verified: the firmware's LIST
    answers the header's halfword, kind | layer byte << 8, with ldrh, pinned by test_store_lite's mutation "LIST: the
    layer byte not listed" (a firmware test); the store tool's `lite list` showed "kind 2 layer 16" /
    "layer 14" from the Floor]. A byte of 0 is the original's; floor_lite_store.holds still matches by store id and kind
    first, so a layer byte is only a cross-check."""
    kind, layers = value & 0xFF, (value >> 8) & 0xFF
    return kind, (None if kind == KIND_FULL else layers)


# BEGIN of a kind 2 / 3 capture carries no layout (10) and no value-map id (14) ("0 or absent": absent here; set these
# to 0 to send them).
LITE_LAYOUT, LITE_VMAP = None, None
# The payload goes in WAV order (sample 0 first): the IR slot's data chunk byte for byte. The Floor's feed
# reverses it for the DSP. floor_lite_store.store_payload is the one place that would turn it.
PAYLOAD_REVERSED = False
# The 0x4f `store` table's marker: STORE_KINDS = a list of the kind codes the store takes, e.g. [1, 2, 3] ([assumed] key
# name: the firmware design does not name one). A table without it (a store for the Full only) takes the Full only: the editor then sends Lite to User IR
# slots as it always did. A store that lists KIND_LITE takes BEGIN with an explicit number (key 11) for kinds 2 / 3
# and, [assumed], for kind 1 too (the migration moves a Full off a number a Lite needs).
STORE_KINDS = 'kinds'
PAGE = 16                                               # LIST entries per reply
STATES = {0: 'ok', 1: 'damaged', 2: 'foreign', 3: 'needs-resend', 4: 'needs-fix'}      # [inferred numbering]

# Error codes: stock -3 / -32 / -46, new -60..-68 (never HX Edit's own -19, -25, -28, -1000, -2000).
# -68 LOCKED: COMMIT and DELETE while the write gate is locked (BEGIN and PUT are not gated). The firmware locks the gate
# itself after a COMMIT or DELETE (done or failed), on ABORT, on a timeout and when the stream closes: the editor arms
# before each write and tolerates a gate already locked.
BAD_PARAMS, BUSY, BAD_INDEX = -3, -32, -46
NOT_MOUNTED, STORE_FULL, OUT_OF_STEP, CRC_MISMATCH, REFUSED, WRITE_FAILED, READBACK, OCCUPIED, LOCKED = (
    -60, -61, -62, -63, -64, -65, -66, -67, -68)
ERROR_TEXT = {BAD_PARAMS: 'bad request', BUSY: 'Floor busy', BAD_INDEX: 'number out of range',
              NOT_MOUNTED: 'store not mounted', STORE_FULL: 'store full', OUT_OF_STEP: 'transfer out of step',
              CRC_MISMATCH: 'CRC mismatch', REFUSED: 'content refused', WRITE_FAILED: 'write failed',
              READBACK: 'read-back mismatch', OCCUPIED: 'number occupied or capture already stored',
              LOCKED: 'store locked'}

PUT_MAX_LIMIT = 960            # a 0x13 PUT on the librarian service carries at most 960 B (a 1 KB piece less its framing)

# What the Floor's 0x4f identify reply must say for this editor to write to its store (hx-unbound-floor unbound_info.py
# and nam_store.py, the build with the store for the Full). The two numbers are different things; the reply's top-level
# `ver` is not one of them (a store is told by its `store` table, never by a release number):
IDENTIFY_FMT = 1               # the reply's own top-level `fmt`: the identify format (unchanged; another one is not read)
STORE_FMT = 2                  # the `store` table's `fmt` = the store's file format (1: the first store format, user numbers 8..71)
SLOT_LO, SLOT_HI = 1, 128      # the user numbers of the store: Model N plays the capture stored at number N
SLOT_N = SLOT_HI - SLOT_LO + 1

# --- One amp, one number: the version region ----------------------------------------------------------------------------
# Settled: as the Floor builds it (hx-unbound-floor main db94457, pull request 89: nam_store.py, m4/nam_store_cmd.s,
# m4/nam_store_emmc.s). Nothing here is sent unless the Floor's 0x4f `store` table carries STORE_VERSIONS = VERSIONS_FMT
# (floor_firmware.version_store); without it the editor is exactly the v0.10.0 one. A number that changes on the Floor
# side changes here and nowhere else.
#
# An amp is one library row; its versions (A2 Lite, Lite 16, Lite 14, Pedal, Full) each have a slot of their own under the
# amp's number n, in a region apart from the store's files (file n, kept for v0.10.0 captures). Every version file carries
# the amp id; the Floor refuses a version of another amp at a number at BEGIN (AMP_OTHER).
STORE_VERSIONS = 'versions'     # the 0x4f `store` table's key: the version region's format (nam_store.STORE_VERSIONS). The
                                # Floor's Full-only builds say it too (no kinds marker); this editor uses the region only
                                # beside the kinds marker (floor_firmware._store_from)
VERSIONS_FMT = 1                # the one format this editor writes; any other value: no version region
OP_SUMMARY = 0x0A               # SUMMARY: per used number, which places are filled and the amp id there (no keys needed)
OP['SUMMARY'] = OP_SUMMARY      # (a store operation, not a debug one: the live sender lets it through on a version Floor only)
# The Floor parses request keys 0..23 (PR_KEYS 24); its v0.10.0 firmware ignored 16 and up, where a DELETE with a place
# would delete file n. So keys 15, 16 and 17 never leave the editor unless the Floor's 0x4f says versions 1 (StoreClient
# refuses them, LiveTransport too: tests/test_amp_request_keys.py).
P.update(amp=15,                # BEGIN: the amp id (32 bits, never 0; 0 is -3). With it the file goes to the version region
                                # at number idx (key 11, 1..128; -1 is -3), the slot chosen by the Floor from the kind word
                                # (VERSION_PLACES); without it the file goes to file n as on v0.10.0
         places=16,             # LIST: 1 = the version region too (each entry with its place and amp id), and with idx
                                # (key 11, 1..128 else -46) only the files at that number; 0 or absent = file n only
                                # (any other value -3)
         place=17)              # DELETE: the place of the file (1..5, else -3), a version slot; absent = file n
R.update(place=42,              # LIST entry (places 1): 0 file n, 1..5 a version slot (VERSION_PLACES)
         amp=43,                # LIST version entry / SUMMARY entry: the amp id (absent in file n's LIST entry; SUMMARY 0: none)
         mask=38,               # SUMMARY entry: bit 0 file n, bit k version slot k is filled (any state)
         vmounted=39,           # INFO: the version region's mount (VREGION_*)
         vfree=40,              # INFO: free version slots (VERSION_SLOTS when blank; 0 while a split COMMIT runs)
         bad=41)                # SUMMARY entry: bit k version slot k is damaged or not ours (always a subset of mask)
# INFO key 39: 0 neither mounted nor blank (a region that is not ours, or a card error: every version write is -60);
# 1 mounted; 2 blank (its descriptor file is empty: the first armed version operation formats it; VERSION_SLOTS free).
VREGION_NONE, VREGION_MOUNTED, VREGION_BLANK = 0, 1, 2
AMP_OTHER = -69                 # BEGIN with an amp id: a readable version of another amp (state ok or needs-resend) is at
                                # this number. The Floor checks at BEGIN only; COMMIT does not check again
ERROR_TEXT[AMP_OTHER] = 'another amp is at this number'
PLACE_FILE_N = 0
# The slot of each version under a number (nam_store.VPLACE_KIND: the Floor picks it from the kind word; LIST names it)
VERSION_PLACES = {'original': 1, 'light16': 2, 'light14': 3, 'pedal': 4, 'full': 5}
VERSION_ORDER = ('original', 'light16', 'light14', 'pedal', 'full')     # the order a send goes in (A2 Lite first)
VERSION_REGION = (0x3C8100, 0x3F0200)   # sectors of the region (nam_store.VBASE_SEC..VEND_SEC; v0.10.0 does not see it)
VERSION_SLOT_SECTORS = 0x100            # one slot: two safety copies of 65,524 bytes (nam_store.SPF)
VERSION_FILES = 641                     # file 0 the region's descriptor ("NAMV"), then the slots (nam_store.VNF)
VERSION_SLOTS = 640                     # the usable slots, for room counts: 128 numbers x 5 places
# A version slot that is damaged (G/G) or not ours (FOREIGN):
# - LIST (places 1): {idx, place, state} only, never a header (no amp id, store id, name or kind). Such an entry, and only
#   such an entry, is read without them (its kind is its place's). A needs-fix or needs-resend slot lists whole.
# - SUMMARY: `bad` marks it; amp = the id of the first other filled slot (0 when none). An entry may lack the amp id only
#   when every filled version slot is in `bad`; an entry that cannot be read still fails the reply.
# - DELETE by idx + place: with a store id (key 9) a slot whose header holds that id (a damaged one is -3, another id or
#   an empty slot -46); without one only a damaged slot. A slot not ours cannot be deleted (-3): only a BEGIN with
#   REPLACE at its place writes over it.
# - BEGIN: a damaged, not-ours or needs-fix slot is not another amp. The place itself: empty, or anything with REPLACE;
#   without REPLACE needs-fix is -62 and anything else -67.
BARE_STATES = (1, 2)                    # STATES damaged, foreign: the version entries LIST gives without a header
# SUMMARY and LIST never answer NOT_MOUNTED for the region: they list what is mounted (file n without the store, the slots
# without the region). The editor asks INFO before it takes a number without versions as empty. A version BEGIN with the
# region not mounted starts its session; its COMMIT answers NOT_MOUNTED.
AMP_ID_HEADER = (0x1C, 0x20)            # the amp id's bytes in a version file's header (inside its CRC; nam_store.H['AMP'])
SUMMARY_MAX = SLOT_N                    # entries in one SUMMARY reply (one per used number)
LIST_START_MAX = SLOT_N                 # the Floor clamps LIST's start to this (op_list: `cmp r8, #NCAP`), the expanded list
                                        # (places 1, every number: up to 768 entries) included: past it, every page is the
                                        # one at 128 again. The editor lists one number at a time; StoreClient._paged stops
                                        # at a page with nothing new and says what is missing
REGION_REQUEST_KEYS = (P['amp'], P['places'], P['place'])     # sent only to a Floor with versions 1
# Not played by the Floor (db94457, and its main on 2026-12-30): a Full in place 5 is stored and listed, but AFB reads file
# n only (store_read_version refuses place 5). So the editor sends a Full to file n at its amp's number, beside the amp's
# other versions in their places (floor_amps._send_full); the Lite feed skips a Full at file n and plays the places.
# Editors up to v0.12.0-test.5 sent it to place 5, where it is silent: never counted as played (amp_version_rule).
