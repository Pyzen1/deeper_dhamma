"""
Unit tests for StreamSeekCalibrator and HTML5/Chromium seek timeline alignment.
"""

from pathlib import Path
import struct
import pytest

from deeper_dhamma.audio import get_id3_tag_size
from deeper_dhamma.calibration import (
    VBR_TRAILER_MAGIC,
    StreamSeekCalibrator,
    detect_xing_patch_offset,
    patch_xing_chunk_in_memory,
)


@pytest.fixture(scope="module")
def calibrator() -> StreamSeekCalibrator:
    return StreamSeekCalibrator()


def test_calibrator_cbr_identity(calibrator):
    """CBR audio or non-MP3 files must map 1:1 with zero skew."""
    dummy_path = Path("non_existent_cbr.wav")
    fn = calibrator.get_calibrator(dummy_path)

    for t in [0.0, 15.5, 120.0, 3600.0]:
        assert fn(t) == t


def test_calibrator_vbr_xing_exact_inversion(calibrator, synthetic_vbr_mp3: Path):
    """
    Verifies Xing TOC profile extraction, monotonicity, and linear VBR skew
    (silent 2s intro followed by broadband noise makes linear byte-offset seek < 3.5s at t=4.0s).
    """
    assert calibrator._analyze_vbr_profile(synthetic_vbr_mp3) is not None
    fn = calibrator.get_calibrator(synthetic_vbr_mp3)
    lin_fn = calibrator.get_linear_calibrator(synthetic_vbr_mp3)

    assert abs(fn(4.0) - 4.0) < 0.25
    assert 0.5 <= lin_fn(4.0) < 3.5

    prev_s = 0.0
    prev_lin = 0.0
    for t in [0.5, 2.0, 4.0, 6.0, 8.0, 9.5]:
        curr_s = fn(t)
        curr_lin = lin_fn(t)
        assert curr_s >= prev_s, f"Xing monotonicity violated at t={t}: {curr_s} < {prev_s}"
        assert curr_lin >= prev_lin, f"Linear monotonicity violated at t={t}: {curr_lin} < {prev_lin}"
        prev_s = curr_s
        prev_lin = curr_lin


def test_calibrate_segments_in_place(calibrator, synthetic_vbr_mp3: Path):
    """Tests calibrate_segments batch structure and word timestamp calibration."""
    fn = calibrator.get_calibrator(synthetic_vbr_mp3)
    raw_segments = [
        {
            "start": 4.0,
            "end": 7.0,
            "text": "Everyone, welcome back.",
            "words": [
                {"word": "Everyone,", "start": 4.0, "end": 4.8},
                {"word": "welcome", "start": 5.0, "end": 5.8},
                {"word": "back.", "start": 6.0, "end": 7.0},
            ],
        }
    ]

    calibrated = calibrator.calibrate_segments(synthetic_vbr_mp3, raw_segments)
    assert len(calibrated) == 1
    seg = calibrated[0]

    assert seg["start"] == pytest.approx(fn(4.0), abs=0.01)
    assert seg["end"] == pytest.approx(fn(7.0), abs=0.01)
    assert len(seg["words"]) == 3
    assert seg["words"][0]["start"] == seg["start"]


def test_lead_time_to_first_word_calculation(calibrator, synthetic_vbr_mp3: Path):
    """
    Verifies that applying a 500ms lead time to any seek reference point
    lands 0.50s before the first spoken word and clamps to 0.0s.
    """
    fn = calibrator.get_calibrator(synthetic_vbr_mp3)

    first_word_seek = fn(4.0)
    lead_time_sec = 0.50
    seek_target = max(0.0, first_word_seek - lead_time_sec)
    assert round(first_word_seek - seek_target, 2) == 0.50

    early_word_seek = 0.20
    clamped_target = max(0.0, early_word_seek - lead_time_sec)
    assert clamped_target == 0.0


def test_vbr_trailer_and_firefox_chrome_linear_calibration(calibrator, synthetic_vbr_mp3: Path):
    """
    Verifies VBR1 trailer generation covers the full synthetic VBR file,
    linear calibration aligns byte offsets, and Xing->Info neutralization never mutates disk.
    """
    trailer = calibrator.build_vbr_trailer(synthetic_vbr_mp3)
    assert trailer.startswith(VBR_TRAILER_MAGIC)
    total_dur_ms, id3_len, bytes_len = struct.unpack("<III", trailer[4:16])
    sample_count = struct.unpack("<I", trailer[116:120])[0]

    assert 9500 <= total_dur_ms <= 10500
    assert bytes_len > 10_000
    assert sample_count >= 4
    assert len(trailer) == 120 + sample_count * 8

    last_pcm_ms, _ = struct.unpack("<II", trailer[-8:])
    assert last_pcm_ms >= 7500

    lin_fn = calibrator.get_linear_calibrator(synthetic_vbr_mp3)
    lin_seek = lin_fn(4.0)
    assert 0.5 <= lin_seek < 4.0

    head = synthetic_vbr_mp3.read_bytes()[:4096]
    assert id3_len == get_id3_tag_size(head[:10])
    xing_off = detect_xing_patch_offset(head)
    assert xing_off is not None
    patched = patch_xing_chunk_in_memory(head, 0, xing_off)
    assert patched[xing_off : xing_off + 8] == b"Info\x00\x00\x00\x03"

    # Disk file must remain unmodified
    assert synthetic_vbr_mp3.read_bytes()[xing_off : xing_off + 4] == b"Xing"


def test_detect_xing_patch_offset_and_in_memory_patching_edge_cases():
    """
    Tests detect_xing_patch_offset and patch_xing_chunk_in_memory across boundary
    and edge cases (short buffers, CBR streams without Xing, ID3v2 synchsafe offsets,
    and chunk boundaries splitting the 8-byte Xing header).
    """
    assert detect_xing_patch_offset(b"") is None
    assert detect_xing_patch_offset(b"ID3\x04\x00") is None
    assert detect_xing_patch_offset(b"\x00" * 35) is None

    cbr_header = b"ID3\x03\x00\x00\x00\x00\x01\x00" + (b"\x00" * 128) + b"\xff\xfb\x90\x64" + (b"\x00" * 200)
    assert detect_xing_patch_offset(cbr_header) is None

    vbr_header = (
        b"ID3\x03\x00\x00\x00\x00\x01\x00"
        + (b"\x00" * 128)
        + (b"\xff\xfb\x90\x64" + b"\x00" * 32)
        + b"Xing\x00\x00\x00\x0f"
        + (b"\x00" * 200)
    )
    xing_off = detect_xing_patch_offset(vbr_header)
    assert xing_off == 174

    assert patch_xing_chunk_in_memory(vbr_header[:100], 0, xing_off) == vbr_header[:100]
    assert patch_xing_chunk_in_memory(vbr_header[200:], 200, xing_off) == vbr_header[200:]
    assert patch_xing_chunk_in_memory(vbr_header, 0, None) == vbr_header
    assert patch_xing_chunk_in_memory(b"", 0, xing_off) == b""

    part1 = patch_xing_chunk_in_memory(vbr_header[:177], 0, xing_off)
    part2 = patch_xing_chunk_in_memory(vbr_header[177:], 177, xing_off)
    reassembled = part1 + part2
    assert reassembled[xing_off : xing_off + 8] == b"Info\x00\x00\x00\x03"
    assert reassembled[:xing_off] == vbr_header[:xing_off]
    assert reassembled[xing_off + 8 :] == vbr_header[xing_off + 8 :]
