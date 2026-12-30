"""Names for the numbers of the Floor's protocol: ports, services, commands, map keys, notice kinds."""
from __future__ import annotations

from enum import IntEnum
from typing import NamedTuple


class Service(IntEnum):
    LIBRARIAN = 2
    NOTICES = 4
    EDITOR = 6


class Port(NamedTuple):
    """One stream: our address, the Floor's, and the service selected on it."""
    local: int
    remote: int
    service: int


# In the order they are opened. The addresses are the ones HX Edit uses.
PORTS = (
    Port(0x1080, 0x03ED, Service.EDITOR),
    Port(0x1002, 0x03F0, Service.NOTICES),
    Port(0x1001, 0x03EF, Service.LIBRARIAN),
)


class Lib(IntEnum):
    """Librarian commands."""
    SETLISTS = 0x00
    PRESET_NAMES = 0x01
    RENAME_SETLIST = 0x03   # STORAGE
    READ_PRESET = 0x04
    RENAME_PRESET = 0x06    # STORAGE
    WRITE_PRESET = 0x08     # STORAGE; within a job; a FINISHED notice is its only answer
    IR_WRITE = 0x09         # STORAGE
    IR_RENAME = 0x0A        # STORAGE
    IR_SAMPLES = 0x0B
    IR_HEADER = 0x0C
    IRS = 0x0D
    IR_CLEAR = 0x0F         # STORAGE
    FAVOURITES = 0x70
    FAVOURITE_READ = 0x71   # within a job, as are write and delete
    FAVOURITE_WRITE = 0x72  # STORAGE
    FAVOURITE_DELETE = 0x74 # STORAGE
    FAVOURITE_RENAME = 0x75 # STORAGE
    HELLO = 0xFE            # also ends a job
    JOB_END = 0xFE
    JOB_BEGIN = 0xFF


class Ed(IntEnum):
    """Editor commands."""
    LOAD_PRESET = 0x14
    WRITE_BUFFER = 0x15
    READ_BUFFER = 0x16
    CURRENT = 0x17
    READ_SETTING = 0x18
    WRITE_SETTING = 0x19    # STORAGE, but for the tempo
    CLEAR_BLOCK = 0x1C
    SET_VALUE = 0x1E
    READ_SWITCH = 0x21
    READ_CONTROLLER = 0x24
    SET_CONTROLLER = 0x25
    ADD_BLOCK = 0x27
    SET_MODEL = 0x28
    SET_BYPASS = 0x29
    SET_ENDPOINT = 0x2A     # an input's source or an output's target
    MOVE_BLOCK = 0x2B
    READ_COMMAND = 0x30
    PLACE_SPLIT = 0x2E
    PLACE_JOIN = 0x2F
    ASSIGN_SWITCH = 0x38
    SWITCH_MOMENTARY = 0x3A
    SWITCH_LABEL = 0x3B
    SWITCH_COLOUR = 0x3D
    CONTROLLER_CC = 0x40
    CONTROLLER_LOW = 0x41
    CONTROLLER_HIGH = 0x42
    COMMAND_TYPE = 0x43
    COMMAND_VALUE = 0x44
    STORE_BUFFER = 0x47
    GLOBAL_EQ = 0x4C
    SELECT_BLOCK = 0x4E
    ALL_SETTINGS = 0x55
    SELECT_SNAPSHOT = 0x58
    NAME_SNAPSHOT = 0x59
    COPY_SNAPSHOT = 0x5A
    PASTE_SNAPSHOT = 0x5B
    SNAPSHOT_COLOUR = 0x62
    READ_63 = 0x63          # HX Edit asks it at start; meaning unknown
    USE_FAVOURITE = 0x76
    SAVE_FAVOURITE = 0x77   # STORAGE


class K(IntEnum):
    """Map keys. Some numbers mean one thing in a message and another inside a block."""
    INSERT = 0x1F           # in a favourite's write: True before that number, False in its place
    FAVOURITE_DATA = 0x22   # what FAVOURITE_READ answered
    LOOPER_MODEL = 0x08     # in a looper's body, where a block has ENTRY
    KIND = 0x09             # in a block body
    ON = 0x0A               # in a block body
    VALUES_INFO = 0x0B      # in a block body: {2: count, 3: count, 4: [values]}
    CAB_VALUES_INFO = 0x0C  # in a block body, the same for the cab
    POSITION = 0x0D
    TYPE = 0x13
    BODY = 0x14
    HAS_CAB = 0x17
    ENTRY = 0x18            # in an answer: the block entry; in a block body: the model
    MODEL = 0x19
    CAB = 0x1A              # in a model; elsewhere SUB
    SUB = 0x1A              # beside a block number; 0 in every recording
    PARAM = 0x1C
    FLAG_1D = 0x1D          # True in every recording
    INPUT_SOURCE = 0x33
    OUTPUT_TARGET = 0x34
    SPLIT_PLACE = 0x35
    JOIN_PLACE = 0x36
    DSP = 0x38
    BYPASS_ON = 0x3B        # True = the block is on; in a controller's notice: a command has just made it
    EQ_ON = 0x3F
    EQ_VALUES = 0x37
    FAVOURITE_MODEL = 0x40
    MOMENTARY = 0x41
    COLOUR = 0x42           # an index 0-11; in a switch's uses the lamp's RGB
    USES = 0x43
    GROUP = 0x44
    SOURCE = 0x46
    CONTROLLER_NUMBER = 0x47
    CONTROLLER_SOURCE = 0x4A
    MOVE_FROM = 0x4B
    MOVE_TO = 0x4C
    ORIGIN = 0x52
    LOADS = 0x53            # each DSP's load, in hundredths of a percent
    SNAPSHOT = 0x5C
    SNAPSHOT_2 = 0x5D
    BYPASS_OF = 0x5F        # beside BLOCK, the block again: its bypass and no parameter
    BYPASS_KIND = 0x60
    BLOCK = 0x62
    NEW_BLOCK = 0x63
    CMD = 0x64              # in a request; in 0x28's parameters NEW_MODEL
    NEW_MODEL = 0x64
    PARAMS = 0x65           # in a request; 2 in the list requests
    SEQ = 0x66
    SWITCH = 0x66           # in the switch commands' parameters
    STATUS = 0x67
    RESULT = 0x68           # in an answer; in the IR list HASH
    HASH = 0x68
    NOTICE = 0x69
    DATA = 0x6A
    SETLIST = 0x6B
    PRESET = 0x6C
    NAME = 0x6D
    BLOB = 0x6E
    ERROR = 0x6F
    IR_SLOT = 0x70
    CHECKSUM = 0x71         # of an IR's samples
    IR_72 = 0x72            # 1 in every recording; meaning unknown
    IR_73 = 0x73            # 3 in every recording; meaning unknown
    EDITED = 0x75
    SETTING = 0x76
    VALUE = 0x77
    SUBKIND = 0x79
    TOPOLOGY = 0x79         # in the fields of a ROUTE notice
    FLAG_81 = 0x81          # False in every recording
    ENTRY_7B = 0x7B         # False, False, 0 in an IR's header and list entry; meaning unknown
    ENTRY_7C = 0x7C
    ENTRY_7D = 0x7D
    # the Command Center's and a footswitch's
    COMMAND_SOURCE = 0x18
    COMMAND_TYPE = 0x4D
    COMMAND_VALUES = 0x4E
    OLD_VALUE = 0x50
    NEW_VALUE = 0x51


class Status(IntEnum):
    DONE = 0
    ACCEPTED = 1            # finished later by a FINISHED notice with the same number


class N(IntEnum):
    """Notice kinds."""
    LIBRARIAN_FINISHED = 1  # FINISHED of a librarian command
    SETLIST_NAMED = 2
    PRESET_LOADED = 4       # that place's preset is in the edit buffer now: the end of a load, whoever asked for it
    PRESET_STORED = 5
    PRESET_NAMED = 6
    PRESET_LOADS = 8        # that place's preset is being loaded; 4 and 8 follow a Save As too
    FINISHED = 20
    BUFFER_LOADED = 21
    SETTING = 22
    AFTER_SNAPSHOT = 23
    ROUTE = 26
    ENDPOINT = 27
    VALUE = 30
    COMMAND_TYPE = 35
    COMMAND_VALUE = 36
    SWITCH = 37
    ASSIGNED = 31
    UNASSIGNED = 33
    CONTROLLER = 34
    SELECTED = 39
    SNAPSHOT_BEGINS = 42
    SNAPSHOT_NAMED = 43
    SNAPSHOT_PASTED = 44
    SNAPSHOT_DONE = 46
    SNAPSHOT_COLOURED = 48
    BLOCK = 49
    FAVOURITE_SAVED = 56    # from a block; 57, 58, 61 (not recorded) are taken for the favourites' too
    FAVOURITE_DELETED = 59
    FAVOURITE_RENAMED = 60


class Sub(IntEnum):
    """Second kind (SUBKIND) of BLOCK notices."""
    MODEL = 10
    SPLIT = 11
    MOVED = 13
    CLEARED = 14
    BYPASS = 17
    CHANGING = 47


class Source(IntEnum):
    """What moves a controller. A footswitch is its number (from 0) + FIRST_SWITCH; 5 and 11 have none."""
    NONE = 0
    EXP1 = 1
    EXP2 = 2
    EXP3 = 3
    FIRST_SWITCH = 6
    MIDI = 18
    SNAPSHOTS = 19


PLACES_PER_DSP = 20
SPLIT_POSITION, JOIN_POSITION = 10, 19      # in each DSP
JOIN_VALUE = 22                             # SUBKIND of a VALUE notice that names a join by its DSP
NO_CC = 4                                   # a controller's number where its source is not MIDI
BYPASS_CONTROLLER = 300                     # BYPASS_KIND of a block's bypass
PRESETS_PER_SETLIST = 128
BLOCK_TYPE, LOOPER_TYPE = 6, 7
LOOPER_KIND = 22
TEMPO_SETTING = 16
ENGINE_MODEL = 517                    # plays for a NAM Full; the Floor sets its value 0 by itself when a snapshot changes
