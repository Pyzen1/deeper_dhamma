"""
Unit tests for Transcription Progress & Audio Catalog Availability Reporter.
"""

import json
from pathlib import Path
import pytest

from deeper_dhamma.status import (
    collect_status,
    format_duration_hhmmss,
    make_progress_bar,
)


def test_format_duration_hhmmss():
    """Verifies human-readable formatting of audio durations."""
    assert format_duration_hhmmss(45.0) == "45s"
    assert format_duration_hhmmss(135.0) == "2m 15s"
    assert format_duration_hhmmss(3600.0) == "1h 00m 00s"
    assert format_duration_hhmmss(3665.0) == "1h 01m 05s"
    assert format_duration_hhmmss(0.0) == "0s"


def test_make_progress_bar():
    """Verifies ASCII progress bar rendering across percentages."""
    bar_0 = make_progress_bar(0, 100, width=10)
    assert "[..........]   0.0%" in bar_0

    bar_50 = make_progress_bar(50, 100, width=10)
    assert "[=====.....]  50.0%" in bar_50

    bar_100 = make_progress_bar(100, 100, width=10)
    assert "[==========] 100.0%" in bar_100

    # Edge cases
    bar_zero_total = make_progress_bar(0, 0, width=10)
    assert "0.0%" in bar_zero_total


def test_collect_status_empty_environment(tmp_path: Path):
    """Verifies collect_status handles empty directories without errors."""
    archive_dir = tmp_path / "archive"
    archive_dir.mkdir()
    db_path = tmp_path / "empty_transcripts.db"
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text("[]", encoding="utf-8")
    archive_log = tmp_path / "archive.log"
    archive_log.write_text("", encoding="utf-8")

    status = collect_status(
        archive_dir=archive_dir,
        db_path=db_path,
        catalog_path=catalog_path,
        archive_log_path=archive_log,
    )

    assert "catalog" in status
    assert "archive_disk" in status
    assert "transcripts" in status
    assert status["catalog"]["total_raw"] == 0
    assert status["archive_disk"]["total_files"] == 0
    assert status["transcripts"]["records_count"] == 0


def test_collect_status_tracks_excluded_untranscribable_tracks(tmp_path: Path):
    """Excluded non-speech files on disk must not count as pending transcription."""
    from deeper_dhamma.storage import TranscriptDatabase

    archive_dir = tmp_path / "archive" / "2012" / "standalone"
    archive_dir.mkdir(parents=True)
    stem = "2012-09-06_group_chanting"
    mp3 = archive_dir / f"{stem}.mp3"
    mp3.write_bytes(b"mp3data")

    db_path = tmp_path / "transcripts.db"
    tdb = TranscriptDatabase(db_path=db_path)
    tdb.exclude_episode(
        episode_id="pb_excl_1",
        reason="no_transcribable_speech",
        title="Group Chanting",
        filepath=str(mp3),
        year=2012,
    )

    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text("[]", encoding="utf-8")
    archive_log = tmp_path / "archive.log"
    archive_log.write_text("", encoding="utf-8")

    st = collect_status(
        archive_dir=tmp_path / "archive",
        db_path=db_path,
        catalog_path=catalog_path,
        archive_log_path=archive_log,
    )
    assert st["archive_disk"]["total_files"] == 1
    assert st["archive_disk"]["excluded_on_disk"] == 1
    assert st["archive_disk"]["pending_transcription_on_disk"] == 0
    assert st["excluded"]["count"] == 1


def test_collect_status_feed_scopes_db_and_errors(tmp_path: Path):
    """collect_status(feed='bswa_podcast') must isolate DB episodes, segments, and errors from deeperdhamma."""
    from deeper_dhamma.storage import TranscriptDatabase

    db_path = tmp_path / "transcripts.db"
    pipe_path = tmp_path / "pipe.db"
    tdb = TranscriptDatabase(db_path=db_path, pipeline_db_path=pipe_path)

    dd_dir = tmp_path / "dd"
    bp_dir = tmp_path / "bp"
    dd_dir.mkdir()
    bp_dir.mkdir()
    tdb.pipeline_db.register_archive_root("deeperdhamma", dd_dir)
    tdb.pipeline_db.register_archive_root("bswa_podcast", bp_dir)

    tdb.save_episode(
        episode_metadata={"id": "pb_dd_only", "title": "DD Talk | Ajahn Brahm", "upload_date": "20250101", "primary_teacher": "ajahn_brahm", "primary_display": "Ajahn Brahm"},
        attributed_segments=[{"start": 0.0, "end": 5.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Hello DD."}],
        duration_sec=300.0,
        year="2025",
        filename_stem="pb_dd_only",
        archive="dd",
    )
    tdb.pipeline_db.record_error(
        episode_id="pb_dd_err",
        error_message="DD failure",
        operation="transcribe",
        filepath=str(dd_dir / "2025" / "standalone" / "err.mp3"),
    )

    bp_mp3 = bp_dir / "2025" / "standalone" / "2025-02-02_bp_talk.mp3"
    bp_mp3.parent.mkdir(parents=True)
    bp_mp3.write_bytes(b"mp3")
    bp_cat = bp_dir / "catalog.json"
    bp_cat.write_text("[]", encoding="utf-8")
    bp_log = bp_dir / "archive.log"
    bp_log.write_text("", encoding="utf-8")

    st_bp = collect_status(
        archive_dir=bp_dir,
        db_path=db_path,
        catalog_path=bp_cat,
        archive_log_path=bp_log,
        feed="bswa_podcast",
    )
    assert st_bp["feed"] == "bswa_podcast"
    assert st_bp["transcripts"]["records_count"] == 0
    assert st_bp["transcripts"]["total_segments"] == 0
    assert st_bp["errors_count"] == 0
    assert st_bp["archive_disk"]["pending_transcription_on_disk"] == 1
