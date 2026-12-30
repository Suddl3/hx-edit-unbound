"""WAV files to IRs and back, on made-up files; on HX Edit's own files and bytes with HXU_TEST_IRS."""
import os
import struct
from array import array
from pathlib import Path

import pytest
from hxhost import irfile
from real_recording import sent_irs

FOLDER = os.environ.get("HXU_TEST_IRS")


def wav(values, bits=24, rate=48000, channels=1, tag=1, extensible=False):
    """values: per frame, a number or a tuple per channel; integers for PCM."""
    frames = [v if isinstance(v, tuple) else (v,) * channels for v in values]
    if tag == 3:
        body = b"".join(struct.pack("<f" if bits == 32 else "<d", v) for f in frames for v in f)
    else:
        body = b"".join(v.to_bytes(bits // 8, "little", signed=True) for f in frames for v in f)
    width = channels * bits // 8
    head = struct.pack("<HHIIHH", 0xFFFE if extensible else tag, channels, rate, rate * width, width, bits)
    if extensible:
        head += struct.pack("<HHIH", 22, bits, 0, tag) + bytes(14)
    chunks = b"JUNK" + struct.pack("<I", 1) + b"x\0"                     # an odd chunk before the ones needed
    chunks += b"fmt " + struct.pack("<I", len(head)) + head + b"data" + struct.pack("<I", len(body)) + body
    return b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WAVE" + chunks


def floats(samples):
    return list(array("f", samples))


@pytest.mark.parametrize("bits", [16, 24, 32])
def test_integers_sit_half_a_step_up(bits):
    top = 2 ** (bits - 1)
    got = floats(irfile.ir_from_wav(wav([top - 1, -top, 0], bits)))
    assert got[:3] == floats(array("f", [1.0, -1.0, 0.5 / (top - 0.5)]).tobytes())
    assert len(got) == 2048 and not any(got[3:])


def test_only_the_left_channel_is_used():
    both = irfile.ir_from_wav(wav([(1000, -5), (2000, 7)], channels=2))
    assert both == irfile.ir_from_wav(wav([1000, 2000]))


def test_the_right_channel_or_both_where_that_is_chosen():
    stereo, mono = wav([(1000, -4), (2000, 8)], channels=2), wav([1000, 2000])
    assert irfile.ir_from_wav(stereo, "right") == irfile.ir_from_wav(wav([-4, 8]))
    half = floats(irfile.ir_from_wav(stereo, "both"))
    left, right = floats(irfile.ir_from_wav(stereo)), floats(irfile.ir_from_wav(stereo, "right"))
    assert half[:2] == pytest.approx([(a + b) / 2 for a, b in zip(left[:2], right[:2])], abs=1e-7)
    assert irfile.ir_from_wav(mono, "right") == irfile.ir_from_wav(mono, "both") == irfile.ir_from_wav(mono)


@pytest.mark.parametrize("bits, extensible", [(32, False), (64, False), (32, True)])
def test_float_files_are_taken_as_they_are(bits, extensible):
    data = wav([0.25, -0.5], bits, tag=3, extensible=extensible)
    assert floats(irfile.ir_from_wav(data))[:3] == [0.25, -0.5, 0.0]


def test_the_end_is_faded_and_the_rest_cut():
    got = floats(irfile.ir_from_wav(wav([0.5] * 3000, 32, tag=3)))
    assert got[1927] == 0.5 and 0.4999 < got[1928] < 0.5 and got[2047] == 0 and 0 < got[2046] < 0.001
    assert got[1927:] == sorted(got[1927:], reverse=True)


@pytest.mark.parametrize("rate", [96000, 44100])
def test_another_rate_keeps_the_level_of_the_signal(rate):
    got = floats(irfile.ir_from_wav(wav([0.5] * 4000, 32, rate, tag=3)))
    assert all(abs(v - 0.5) < 0.001 for v in got[700:1000])


def test_one_sample_at_another_rate_keeps_no_level():
    got = floats(irfile.ir_from_wav(wav([0.0] * 200 + [0.8] + [0.0] * 100, 32, 96000, tag=3)))
    assert max(got) == pytest.approx(0.36, abs=0.001) and got.index(max(got)) == 100
    assert not any(got[151:])                                           # cut at the file's length in time


@pytest.mark.parametrize("data", [b"", b"RIFF\0\0\0\0WAVE", b"not a wav file at all",
                                  wav([1, 2], 8), wav([], 16), wav([float("nan")], 32, tag=3)])
def test_what_cannot_be_read_is_refused(data):
    with pytest.raises(ValueError):
        irfile.ir_from_wav(data)


@pytest.mark.parametrize("rate, used", [(48000, 2048), (96000, 4673), (44100, 2459)])
def test_a_long_file_gives_the_bytes_of_its_head(rate, used):
    values = [(n * 37) % 2001 - 1000 for n in range(used + 3000)]
    assert irfile.ir_from_wav(wav(values, 16, rate)) == irfile.ir_from_wav(wav(values[:used], 16, rate))


def test_names_checksum_and_hash():
    assert irfile.ir_name(Path("x") / "Klon – Bright.wav") == "Klon - Bright"
    assert irfile.ir_name("a" * 40 + ".wav") == "a" * 31
    samples = struct.pack("<2048I", *[0xFFFFFFFF] * 2, *[1] * 2046)
    assert irfile.checksum(samples) == 2044
    assert len(irfile.digest(samples)) == 33 and irfile.digest(samples).endswith(b"\0")


def test_export_is_a_float_wav_with_the_name():
    samples = irfile.ir_from_wav(wav([100, -100, 50]))
    data = irfile.wav_from_ir(samples, "Room")
    assert data[:4] == b"RIFF" and struct.unpack_from("<I", data, 4)[0] == len(data) - 8
    assert data.endswith(b"INFOINAM\x05\0\0\0Room\0")
    assert irfile.name_in(data) == "Room"
    with pytest.raises(ValueError):
        irfile.wav_from_ir(b"\0" * 4, "short")


def test_an_exported_ir_comes_back_as_it_was():
    """Presets name an IR by the hash of its bytes: the end is not faded again."""
    samples = irfile.ir_from_wav(wav([0.5] * 3000, 32, tag=3))
    data = irfile.wav_from_ir(samples, "Room")
    assert all(irfile.ir_from_wav(data, channel) == samples for channel in irfile.CHANNELS)
    raw = struct.pack("<2048f", *[0.5] * 2048)
    assert irfile.ir_from_wav(irfile.wav_from_ir(raw, "Loud to its end")) == raw


def test_another_file_of_that_length_is_faded():
    values = [0.5] * 2048
    faded = irfile.ir_from_wav(wav(values, 32, tag=3))
    assert floats(faded)[-1] == 0.0 and irfile.name_in(wav(values, 32, tag=3)) is None
    named = irfile.wav_from_ir(struct.pack("<2048f", *values), "x")
    for at, form, other in ((22, "<H", 2), (24, "<I", 44100)):     # (two channels, another rate)
        changed = bytearray(named)
        struct.pack_into(form, changed, at, other)
        if at == 22:
            struct.pack_into("<H", changed, 32, 8)
        assert irfile.name_in(bytes(changed)) is None and floats(irfile.ir_from_wav(bytes(changed)))[-1] == 0.0


# -- HX Edit's own
@pytest.fixture(scope="module")
def sent():
    """{name: the write HX Edit sent}."""
    if not FOLDER:
        pytest.skip("HXU_TEST_IRS is not set")
    return sent_irs(Path(FOLDER) / "s3_ir.bin")


@pytest.mark.parametrize("name", ["zz_test_ir", "zz_stereo", "zz_short", "zz_long"])
def test_the_bytes_hx_edit_sent(sent, name):
    ours = irfile.ir_from_wav((Path(FOLDER) / f"{name}.wav").read_bytes())
    write = sent[name]
    assert ours == write["samples"]
    assert irfile.checksum(ours) == write["checksum"]


@pytest.mark.parametrize("name, error", [("zz_96k", 4e-5), ("zz_44k", 2e-5)])
def test_resampled_files_come_close_to_hx_edit(sent, name, error):
    ours = irfile.ir_from_wav((Path(FOLDER) / f"{name}.wav").read_bytes())
    assert max(abs(a - b) for a, b in zip(floats(ours), floats(sent[name]["samples"]))) < error


def test_export_as_hx_edit_does(sent):
    theirs = (Path(FOLDER) / "zz_out.wav").read_bytes()
    assert irfile.wav_from_ir(sent["zz_test_ir"]["samples"], "zz_test_ir") == theirs
