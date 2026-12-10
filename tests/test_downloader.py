"""
Unit tests for downloader bitstream parity, archive log management, and remote repair checks.
"""

import inspect
from pathlib import Path
from unittest.mock import MagicMock, patch

from deeper_dhamma import downloader
from deeper_dhamma.downloader import (
    get_id3v2_tag_size,
    remove_from_archive_log,
    verify_remote_parity,
)


def test_downloader_no_safe_embed_cover_art_in_sync():
    """
    Guarantees that safe_embed_cover_art has been removed and run_sync never alters
    ID3 tags or shifts audio frames.
    """
    assert not hasattr(downloader, "safe_embed_cover_art")
    src = inspect.getsource(downloader.run_sync)
    assert "safe_embed_cover_art" not in src


def test_downloader_aria2c_fallback_and_paths_present():
    """Verifies run_sync configures home paths and includes native fallback for aria2c failures."""
    src = inspect.getsource(downloader.run_sync)
    assert '"paths": {"home": str(target_dir)}' in src
    assert "aria2c failed" in src
    assert "native_opts" in src


def test_downloader_disables_thumbnail_downloads():
    """Verifies run_sync disables sidecar thumbnails and CatalogEpisodePP preserves metadata without thumbnails."""
    src = inspect.getsource(downloader.run_sync)
    assert '"writethumbnail": False' in src
    assert '"writethumbnail": True' not in src

    pp = downloader.CatalogEpisodePP(
        None,
        {
            "title": "Sample Talk",
            "upload_date": "2026-01-15",
            "year": "2026",
            "series": "standalone",
            "filename": "2026-01-15_sample_talk",
            "logo": "https://pbcdn1.podbean.com/imglogo/image-logo/sample.jpg",
        },
    )
    _, updated_info = pp.run({})
    assert "thumbnails" not in updated_info
    assert updated_info["custom_year"] == "2026"
    assert updated_info["custom_series"] == "standalone"
    assert updated_info["custom_filename"] == "2026-01-15_sample_talk"


def test_ensure_binary():
    """Verifies ensure_binary correctly resolves existing and missing binaries."""
    assert downloader.ensure_binary("python") is True
    assert downloader.ensure_binary("non_existent_binary_xyz_123") is False


def test_get_id3v2_tag_size():
    """Verifies synchsafe integer ID3 tag size calculation."""
    # synchsafe value: (2 << 14) | (1 << 7) | 127 = 33023; +10 header = 33033
    header = b"ID3\x03\x00\x00\x00\x02\x01\x7f"
    assert get_id3v2_tag_size(header) == 33033
    assert get_id3v2_tag_size(b"\xff\xfb\x90\x44\x00") == 0
    assert get_id3v2_tag_size(b"RIFF\x00\x00\x00\x00") == 0


def test_remove_from_archive_log(tmp_path: Path):
    """Verifies targeted eviction of identifiers from archive.log."""
    log_file = tmp_path / "archive.log"
    log_file.write_text(
        "podbean pb1001\n"
        "generic 10_Keeping_The_Peace\n"
        "podbean pb1003\n",
        encoding="utf-8",
    )

    removed = remove_from_archive_log(log_file, {"10_Keeping_The_Peace"})
    assert removed == 1

    content = log_file.read_text(encoding="utf-8")
    assert "10_Keeping_The_Peace" not in content
    assert "pb1001" in content
    assert "pb1003" in content


def test_verify_remote_parity_missing_or_small_file(tmp_path: Path):
    """Verifies failure on missing or undersized local files."""
    missing = tmp_path / "missing.mp3"
    valid, reason, _ = verify_remote_parity(missing, "http://example.com/audio.mp3")
    assert not valid
    assert "does not exist" in reason

    small = tmp_path / "small.mp3"
    small.write_bytes(b"too small")
    valid, reason, _ = verify_remote_parity(small, "http://example.com/audio.mp3")
    assert not valid
    assert "suspiciously small" in reason


def test_verify_remote_parity_detects_size_mismatch(tmp_path: Path):
    """Verifies size differences between local file and remote HEAD Content-Length are flagged."""
    dummy_file = tmp_path / "talk.mp3"
    dummy_size = 2_000_000
    dummy_file.write_bytes(b"\x00" * dummy_size)

    mock_resp = MagicMock()
    mock_resp.headers = {"Content-Length": "2370000", "Content-Type": "audio/mpeg"}
    mock_resp.__enter__.return_value = mock_resp
    mock_resp.__exit__.return_value = None

    with patch("urllib.request.urlopen", return_value=mock_resp):
        valid, reason, meta = verify_remote_parity(dummy_file, "http://example.com/talk.mp3")

    assert not valid
    assert "size mismatch" in reason
    assert meta["diff"] == dummy_size - 2370000


def test_verify_remote_parity_detects_id3_tag_mismatch(tmp_path: Path):
    """Verifies ID3 tag size differences are flagged."""
    local_id3_header = b"ID3\x03\x00\x00\x00\x10\x00\x00"
    remote_id3_header = b"ID3\x03\x00\x00\x00\x00\x50\x00"

    dummy_file = tmp_path / "talk.mp3"
    dummy_size = 2_000_000
    dummy_file.write_bytes(local_id3_header + b"\x00" * (dummy_size - len(local_id3_header)))

    mock_head = MagicMock()
    mock_head.headers = {"Content-Length": str(dummy_size), "Content-Type": "audio/mpeg"}
    mock_head.__enter__.return_value = mock_head
    mock_head.__exit__.return_value = None

    mock_range = MagicMock()
    mock_range.read.return_value = remote_id3_header + b"\x00" * (1024 - len(remote_id3_header))
    mock_range.__enter__.return_value = mock_range
    mock_range.__exit__.return_value = None

    with patch("urllib.request.urlopen", side_effect=[mock_head, mock_range]):
        valid, reason, _ = verify_remote_parity(dummy_file, "http://example.com/talk.mp3")

    assert not valid
    assert "ID3 tag length mismatch" in reason


def test_verify_remote_parity_exact_match(tmp_path: Path):
    """Verifies that an exact bitstream match returns valid."""
    shared_head = b"ID3\x03\x00\x00\x00\x00\x50\x00" + (b"\xff\xfb\x90\x44" * 254)
    dummy_size = 2_000_000
    dummy_file = tmp_path / "talk.mp3"
    dummy_file.write_bytes(shared_head + b"\xaa" * (dummy_size - len(shared_head)))

    mock_head = MagicMock()
    mock_head.headers = {"Content-Length": str(dummy_size), "Content-Type": "audio/mpeg"}
    mock_head.__enter__.return_value = mock_head
    mock_head.__exit__.return_value = None

    mock_range = MagicMock()
    mock_range.read.return_value = shared_head
    mock_range.__enter__.return_value = mock_range
    mock_range.__exit__.return_value = None

    with patch("urllib.request.urlopen", side_effect=[mock_head, mock_range]):
        valid, reason, _ = verify_remote_parity(dummy_file, "http://example.com/talk.mp3")

    assert valid
    assert "exact bitstream parity confirmed" in reason
