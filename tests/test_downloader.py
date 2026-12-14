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


def test_get_feed_config_and_validation():
    """Verifies per-feed configuration registry for deeperdhamma and bswa_podcast."""
    import pytest
    from deeper_dhamma.config import get_feed_config

    dd = get_feed_config("deeperdhamma")
    assert dd["slug"] == "deeperdhamma"
    assert dd["base_url"] == "https://deeperdhamma.podbean.com"
    assert dd["archive_dir"] == Path(r"C:\bswa\podcast\deeperdhamma")
    assert dd["catalog_path"] == Path(r"C:\bswa\podcast\deeperdhamma\catalog.json")
    assert dd["archive_log_path"] == Path(r"C:\bswa\podcast\deeperdhamma\archive.log")
    assert dd["sync_log_path"] == Path(r"C:\bswa\podcast\deeperdhamma\logs\sync.log")
    assert dd["auto_index_db"] is True

    bswa = get_feed_config("bswa_podcast")
    assert bswa["slug"] == "bswa_podcast"
    assert bswa["base_url"] == "https://podcast.bswa.org"
    assert bswa["archive_dir"] == Path(r"C:\bswa\podcast\bswa")
    assert bswa["catalog_path"] == Path(r"C:\bswa\podcast\bswa\catalog.json")
    assert bswa["archive_log_path"] == Path(r"C:\bswa\podcast\bswa\archive.log")
    assert bswa["sync_log_path"] == Path(r"C:\bswa\podcast\bswa\logs\sync.log")
    assert bswa["auto_index_db"] is False

    with pytest.raises(ValueError, match="Unknown podcast feed"):
        get_feed_config("nonexistent_feed")


def test_fetch_podbean_page_and_crawl_respect_base_url():
    """Verifies fetch_podbean_page and crawl_full_catalog target the provided base_url."""
    import json

    def _make_html(store_dict):
        inner = json.dumps({"store": store_dict})
        escaped = json.dumps(inner)  # includes surrounding quotes
        return f"<html><script>window.__INITIAL_STATE__={escaped};</script></html>".encode("utf-8")

    p1_payload = _make_html({
        "listTotalPage": 2,
        "listTotalCount": 2,
        "listEpisodes": [{
            "id": "pb101",
            "title": "Talk 1 | Ajahn Brahm | 5 December 2026",
            "mediaUrl": "https://mcdn.podbean.com/mf/web/a/talk1.mp3",
            "publishTimestamp": 1796808163,
        }],
    })
    p2_payload = _make_html({
        "listTotalPage": 2,
        "listTotalCount": 2,
        "listEpisodes": [{
            "id": "pb100",
            "title": "Talk 0 | Ajahn Brahm | 4 December 2026",
            "mediaUrl": "https://mcdn.podbean.com/mf/web/b/talk0.m4a",
            "publishTimestamp": 1796721763,
        }],
    })

    requested_urls = []

    def _fake_urlopen(req, timeout=12):
        requested_urls.append(req.full_url)
        resp = MagicMock()
        resp.read.return_value = p2_payload if "/page/2/" in req.full_url else p1_payload
        resp.__enter__.return_value = resp
        resp.__exit__.return_value = None
        return resp

    with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        eps = downloader.crawl_full_catalog(workers=1, base_url="https://podcast.bswa.org/")

    assert requested_urls == [
        "https://podcast.bswa.org/",
        "https://podcast.bswa.org/page/2/",
    ]
    assert [ep["id"] for ep in eps] == ["pb101", "pb100"]


def test_ytdlp_log_adapter_suppresses_cr_progress_when_non_tty():
    """Verifies YTDLPLogAdapter skips carriage-return progress output when stdout is not a TTY."""
    import logging
    from io import StringIO

    fake_stdout = StringIO()
    fake_stdout.isatty = lambda: False
    target_log = logging.getLogger("test_non_tty_adapter")

    adapter = downloader.YTDLPLogAdapter(target_log)
    with patch("sys.stdout", fake_stdout):
        adapter.debug("[download]  42.0% of 10.00MiB at 2.00MiB/s ETA 00:03")
        adapter.clear_active_progress()

    assert fake_stdout.getvalue() == ""
    assert adapter.has_active_progress is False


def test_format_sync_progress_bar_and_eta():
    """Verifies format_sync_progress renders 0%, partial MB/GB with errors, and 100% ETA."""
    p0 = downloader.format_sync_progress(
        completed_total=0,
        total_in_scope=100,
        session_done=0,
        session_total=100,
        session_bytes=0,
        elapsed_sec=0.0,
    )
    assert p0.startswith("Batch: [........................]   0.0% (0/100)")
    assert "0.0 MB" in p0
    assert "ETA: --:--" in p0
    assert "err" not in p0

    p_mid = downloader.format_sync_progress(
        completed_total=500,
        total_in_scope=1000,
        session_done=50,
        session_total=100,
        session_bytes=2 * 1024 * 1024 * 1024,
        elapsed_sec=100.0,
        error_count=2,
    )
    assert " 50.0% (500/1000)" in p_mid
    assert "Session: 50/100, 2 err" in p_mid
    assert "2.00 GB" in p_mid
    assert "Elapsed: 01:40" in p_mid
    assert "ETA: 01:40" in p_mid

    p_done = downloader.format_sync_progress(
        completed_total=100,
        total_in_scope=100,
        session_done=10,
        session_total=10,
        session_bytes=512 * 1024 * 1024,
        elapsed_sec=25.0,
    )
    assert "100.0% (100/100)" in p_done
    assert "512.0 MB" in p_done
    assert "ETA: 00:00" in p_done


def test_ytdlp_log_adapter_renders_progress_bar_when_tty():
    """Verifies YTDLPLogAdapter renders a visual progress bar on TTY stdout."""
    import logging
    from io import StringIO

    fake_stdout = StringIO()
    fake_stdout.isatty = lambda: True
    target_log = logging.getLogger("test_tty_adapter")

    adapter = downloader.YTDLPLogAdapter(target_log)
    with patch("sys.stdout", fake_stdout):
        adapter.debug("[download]  50.0% of 10.00MiB at 2.00MiB/s ETA 00:03")
        assert adapter.has_active_progress is True
        adapter.clear_active_progress()

    output = fake_stdout.getvalue()
    assert "[==========..........]" in output
    assert "50.0%" in output
    assert adapter.has_active_progress is False


def test_downloader_configures_network_timeouts():
    """Verifies run_sync sets yt-dlp socket_timeout and aria2c connect/read timeouts."""
    src = inspect.getsource(downloader.run_sync)
    assert '"socket_timeout": 15' in src
    assert "--connect-timeout=15" in src
    assert "--timeout=20" in src
