"""
Unit tests for PipelineStateDatabase and TranscriptDatabase Storage Engines.
"""

from pathlib import Path
import sqlite3
import pytest

from deeper_dhamma.storage import (
    PipelineStateDatabase,
    TranscriptDatabase,
    format_timestamp_hhmmss,
    format_timestamp_vtt,
)


def test_format_timestamp_utilities():
    """Verifies timestamp formatting for display and WebVTT outputs."""
    assert format_timestamp_hhmmss(65.0) == "01:05"
    assert format_timestamp_hhmmss(3665.0) == "01:01:05"
    assert format_timestamp_vtt(0.0) == "00:00:00.000"
    assert format_timestamp_vtt(125.456) == "00:02:05.456"
    assert format_timestamp_vtt(3600.0) == "01:00:00.000"


def test_pipeline_state_database_crud(tmp_path: Path):
    """Verifies state tracking, error recording, and filepath resolution in pipeline_state.db."""
    pipe_db_path = tmp_path / "test_pipeline.db"
    pdb = PipelineStateDatabase(pipe_db_path)

    # 1. Primary key compliance
    with pdb._get_connection() as conn:
        pk_info = conn.execute("PRAGMA table_info(episode_states)").fetchall()
        pk_col = next(r[1] for r in pk_info if r[5] == 1)
        assert pk_col == "id", "episode_states must use integer primary key 'id'"

    # 2. Upsert file state
    pdb.upsert_file_state(
        episode_uid="pb10001",
        title="Mindfulness of Breathing",
        filepath="/archive/2026/breathing.mp3",
        year=2026,
        is_transcribed=1,
    )
    assert pdb.get_filepath("pb10001") == "/archive/2026/breathing.mp3"
    assert pdb.get_filepath("breathing") == "/archive/2026/breathing.mp3"
    assert pdb.resolve_episode_uid("breathing") == "pb10001"

    fp_map = pdb.get_filepath_map()
    assert fp_map.get("pb10001") == "/archive/2026/breathing.mp3"
    assert fp_map.get("breathing") == "/archive/2026/breathing.mp3"

    # 3. Record and clear errors
    pdb.record_error(
        episode_id="pb10002",
        error_message="Acoustic corrupt frame",
        operation="transcribe",
        filepath="/archive/2026/corrupt.mp3",
        title="Corrupt Audio",
        year=2026,
    )
    err = pdb.get_error("pb10002")
    assert err is not None
    assert err["last_error"] == "Acoustic corrupt frame"
    assert err["last_error_op"] == "transcribe"

    err_list = pdb.list_errors(operation="transcribe")
    assert len(err_list) == 1
    assert err_list[0]["id"] == "pb10002"

    pdb.clear_error("pb10002")
    assert pdb.get_error("pb10002") is None


def test_transcript_database_lifecycle_and_fts5_search(tmp_path: Path):
    """Verifies episode insertion, segment storage, FTS5 synchronization, and formats export."""
    db_path = tmp_path / "test_transcripts.db"
    tdb = TranscriptDatabase(db_path=db_path)

    # 1. Primary key compliance across all relational tables
    with tdb._get_connection() as conn:
        for tbl in ["teachers", "episode_teachers", "speech_segments"]:
            pk_info = conn.execute(f"PRAGMA table_info({tbl})").fetchall()
            pk_col = next(r[1] for r in pk_info if r[5] == 1)
            assert pk_col == "id", f"Table '{tbl}' must use integer primary key 'id'"

    # 2. Save episode with segments
    meta = {
        "id": "pb99999",
        "title": "Stillness and Peace",
        "date": "2026-03-28",
        "primary_teacher": "ajahn_brahm",
        "primary_display": "Ajahn Brahm",
        "media_url": "https://mcdn.podbean.com/test.mp3",
        "permalink": "https://podbean.com/test",
    }
    segments = [
        {
            "turn_index": 0,
            "start": 0.0,
            "end": 10.5,
            "speaker": "ajahn_brahm",
            "speaker_display": "Ajahn Brahm",
            "text": "Welcome to the meditation session on stillness and jhana.",
        },
        {
            "turn_index": 1,
            "start": 11.0,
            "end": 20.0,
            "speaker": "ajahn_brahm",
            "speaker_display": "Ajahn Brahm",
            "text": "When the mind is peaceful, samadhi arises naturally.",
        },
    ]

    tdb.save_episode(
        episode_metadata=meta,
        attributed_segments=segments,
        duration_sec=20.0,
        year="2026",
        filename_stem="2026-03-28_stillness_and_peace",
    )

    # 3. Retrieve episode
    ep = tdb.get_episode("pb99999")
    assert ep is not None
    assert ep["title"] == "Stillness and Peace"
    assert ep["primary_teacher"] == "ajahn_brahm"
    assert ep["is_transcribed"] == 1
    assert len(ep["segments"]) == 2
    assert ep["segments"][0]["text"].startswith("Welcome")

    # 4. FTS5 Search
    search_results = tdb.search_fts("samadhi")
    assert len(search_results) >= 1
    assert any("samadhi" in r.get("snippet_text", "").lower() or "samadhi" in r.get("text", "").lower() for r in search_results)

    # 5. Export formats
    md = tdb.generate_markdown("pb99999")
    assert "# Stillness and Peace" in md
    assert "Ajahn Brahm" in md
    assert "[00:00]" in md

    vtt = tdb.generate_webvtt("pb99999")
    assert "WEBVTT" in vtt
    assert "00:00:00.000 --> 00:00:10.500" in vtt

    json_data = tdb.generate_json("pb99999")
    assert json_data["title"] == "Stillness and Peace"

    # 6. Delete episode cascading
    with tdb._get_connection() as conn:
        with conn:
            conn.execute("DELETE FROM episodes WHERE id = ?;", ("pb99999",))

    assert tdb.get_episode("pb99999") is None
    assert len(tdb.search_fts("samadhi")) == 0


def test_episode_words_storage_lifecycle_and_cascade(tmp_path: Path):
    """Verifies binary word timings storage, retrieval, update, and cascading delete in SQLite."""
    db_path = tmp_path / "test_words_storage.db"
    tdb = TranscriptDatabase(db_path=db_path)

    # 1. Primary key compliance for episode_words
    with tdb._get_connection() as conn:
        pk_info = conn.execute("PRAGMA table_info(episode_words)").fetchall()
        pk_col = next(r[1] for r in pk_info if r[5] == 1)
        assert pk_col == "id", "episode_words must use integer primary key 'id'"

    # 2. Insert parent episode
    meta = {
        "id": "pb12345",
        "title": "Ajahn Brahmali Sutta Study",
        "date": "2026-04-01",
        "primary_teacher": "ajahn_brahmali",
        "primary_display": "Ajahn Brahmali",
        "media_url": "https://mcdn.podbean.com/test12345.mp3",
    }
    tdb.save_episode(
        episode_metadata=meta,
        attributed_segments=[],
        duration_sec=100.0,
        year="2026",
        filename_stem="2026-04-01_ajahn_brahmali_sutta_study",
    )

    # 3. Initially no words BLOB
    assert tdb.get_episode_words("pb12345") is None
    assert tdb.get_episode_words("nonexistent_id") is None
    ep = tdb.get_episode("pb12345")
    assert ep["words_blob"] is None

    # 4. Save words binary BLOB
    sample_blob = b"\x01\x00\x00\x00\x20\x00\x00\x00\x50\x00"  # 1 word, 32ms start, 80ms duration
    tdb.save_episode_words("pb12345", sample_blob)

    retrieved = tdb.get_episode_words("pb12345")
    assert retrieved == sample_blob, "Stored and retrieved words BLOB must be identical"

    ep_with_words = tdb.get_episode("pb12345")
    assert ep_with_words["words_blob"] == sample_blob

    # 5. Upsert / update existing episode words
    updated_blob = b"\x02\x00\x00\x00\x20\x00\x00\x00\x50\x00\x70\x00\x00\x00\x30\x00"
    tdb.save_episode_words("pb12345", updated_blob)
    assert tdb.get_episode_words("pb12345") == updated_blob

    # 6. Cascading delete on parent episode deletion
    with tdb._get_connection() as conn:
        with conn:
            conn.execute("DELETE FROM episodes WHERE id = ?;", ("pb12345",))

    assert tdb.get_episode_words("pb12345") is None
    with tdb._get_connection() as conn:
        count = conn.execute("SELECT COUNT(*) FROM episode_words WHERE episode_id = ?;", ("pb12345",)).fetchone()[0]
        assert count == 0, "Deleting episode must cascade delete associated episode_words row"


def test_transcript_database_additional_operations(tmp_path: Path):
    """Verifies extended operations: JSON generation, error tracking, preflight checks, and listing."""
    db_path = tmp_path / "test_dhamma.db"
    tdb = TranscriptDatabase(db_path)

    meta = {
        "id": "pb77777",
        "title": "Mindful Breathing Talk",
        "date": "2026-04-01",
        "primary_teacher": "ajahn_brahm",
        "primary_display": "Ajahn Brahm",
    }
    segments = [
        {"turn_index": 0, "start": 0.0, "end": 5.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Take a deep breath and relax."},
        {"turn_index": 1, "start": 5.5, "end": 10.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Notice the sensation of peace."},
    ]
    tdb.save_episode(meta, segments, duration_sec=10.0, year="2026", filename_stem="2026-04-01_mindful_breathing")

    # 1. has_episode
    assert tdb.has_episode("pb77777") is True
    assert tdb.has_episode("pb00000") is False

    # 2. list_episodes
    all_eps = tdb.list_episodes()
    assert len(all_eps) == 1
    assert all_eps[0]["id"] == "pb77777"

    year_eps = tdb.list_episodes(year=2026)
    assert len(year_eps) == 1
    empty_year = tdb.list_episodes(year=1990)
    assert len(empty_year) == 0

    # 3. generate_json
    json_data = tdb.generate_json("pb77777")
    assert json_data["id"] == "pb77777"
    assert json_data["title"] == "Mindful Breathing Talk"
    assert len(json_data["segments"]) == 2

    # 4. Error management
    tdb.record_error("pb77777", error_message="Simulated pipeline failure", operation="transcribe")
    err = tdb.get_error("pb77777")
    assert err is not None
    assert "Simulated pipeline failure" in err["last_error"]
    assert err["last_error_op"] == "transcribe"

    err_list = tdb.list_errors()
    assert len(err_list) >= 1

    tdb.clear_error("pb77777")
    assert tdb.get_error("pb77777") is None

    # 5. check_preflight
    proceed, reason = tdb.check_preflight("pb77777", operation="transcribe")
    assert proceed is True
    assert reason is None

    # Record error and check preflight blocks
    tdb.record_error("pb77777", error_message="Acoustic decode error", operation="transcribe")
    blocked, block_reason = tdb.check_preflight("pb77777", operation="transcribe")
    assert blocked is False
    assert "error" in block_reason.lower()

    # Retry flag unblocks
    retry_ok, retry_msg = tdb.check_preflight("pb77777", operation="transcribe", retry_errors=True)
    assert retry_ok is True
    assert "cleared" in retry_msg.lower()


def test_pipeline_error_history_scoped_clearing_and_audit_trail(tmp_path: Path):
    """Verifies pipeline_error_history PK compliance, scoped clear_error, and audit transitions."""
    pdb = PipelineStateDatabase(tmp_path / "history_pipe.db")
    with pdb._get_connection() as conn:
        pk_info = conn.execute("PRAGMA table_info(pipeline_error_history)").fetchall()
        pk_col = next(r[1] for r in pk_info if r[5] == 1)
        assert pk_col == "id"

    # Active download 404 must survive an unrelated audit clear_error
    pdb.record_error(
        episode_id="pb8320643",
        error_message="HTTP Error 404: Removed from CDN by host",
        operation="download",
        title="Unavailable Talk",
        error_code="http_404",
    )
    pdb.clear_error("pb8320643", resolution="audit_verified_clean", operation="audit")
    still_active = pdb.get_error("pb8320643")
    assert still_active is not None
    assert still_active["last_error_op"] == "download"

    # Audit error transitions cleanly to cleared with resolution note
    pdb.record_error(
        episode_id="pb22141219",
        error_message="Transcript duration (145.8s) truncated vs decoded PCM (3617.9s)",
        operation="audit",
        filepath="/archive/2012/retreat_07_10.mp3",
        error_code="duration_truncation",
    )
    counts = pdb.get_error_history_counts()
    assert counts["active"] == 2
    assert counts["cleared"] == 0

    pdb.clear_error("pb22141219", resolution="retranscribed_via_ffmpeg", operation="audit")
    assert pdb.get_error("pb22141219") is None
    counts_after = pdb.get_error_history_counts()
    assert counts_after["active"] == 1
    assert counts_after["cleared"] == 1
    cleared_rows = pdb.list_error_history(status="cleared")
    assert len(cleared_rows) == 1
    assert cleared_rows[0]["episode_uid"] == "pb22141219"
    assert cleared_rows[0]["resolution"] == "retranscribed_via_ffmpeg"


def test_duplicate_filename_stem_resolves_transcribed_uid_deterministically(tmp_path):
    """Colliding filename_stem entries should deterministically prefer transcribed rows in has_episode/get_episode."""
    from deeper_dhamma.storage import TranscriptDatabase

    db_path = tmp_path / "dup_stem_transcripts.db"
    pipe_path = tmp_path / "dup_stem_pipeline.db"
    tdb = TranscriptDatabase(db_path=db_path, pipeline_db_path=pipe_path)
    pdb = tdb.pipeline_db

    shared_stem = "2016-04-10_sn12_12_moliyaphagguna_sutta_ajahn_ekaggata_10_april_2016"
    m4a_path = tmp_path / f"{shared_stem}.m4a"
    m4a_path.write_bytes(b"fake-m4a")

    pdb.upsert_file_state(
        episode_uid="pb_dup_untranscribed",
        title="Moliyaphagguna Sutta (Duplicate)",
        filepath=str(m4a_path),
        year=2016,
        is_transcribed=0,
    )
    tdb.save_episode(
        episode_metadata={
            "id": "pb_dup_transcribed",
            "title": "Moliyaphagguna Sutta",
            "filepath": str(m4a_path),
            "primary_teacher": "ajahn_ekaggata",
            "primary_display": "Ajahn Ekaggata",
            "upload_date": "20160410",
            "media_url": "https://example.com/moliyaphagguna.m4a",
            "permalink": "https://example.com/moliyaphagguna",
        },
        attributed_segments=[
            {
                "start": 0.0,
                "end": 5.0,
                "speaker_slug": "ajahn_ekaggata",
                "speaker_display": "Ajahn Ekaggata",
                "text": "Today we examine the Moliyaphagguna Sutta.",
                "confidence": 0.95,
            }
        ],
        duration_sec=120.0,
        year="2016",
        filename_stem=shared_stem,
    )

    assert pdb.resolve_episode_uid("pb_dup_untranscribed") == "pb_dup_untranscribed"
    assert pdb.resolve_episode_uid(shared_stem) == "pb_dup_transcribed"
    assert tdb.has_episode(shared_stem) is True
    # Substring stems must not falsely match another episode via filepath LIKE
    assert tdb.has_episode("moliyaphagguna_sutta") is False
    ep = tdb.get_episode(shared_stem)
    assert ep is not None
    assert ep["id"] == "pb_dup_transcribed"


def test_search_fts_stopword_filtering_prevents_of_explosion(tmp_path: Path):
    """Stopwords like 'of' must not cause irrelevant matches in fallback tiers while exact phrases still work."""
    db_path = tmp_path / "test_stopword_search.db"
    tdb = TranscriptDatabase(db_path=db_path, pipeline_db_path=tmp_path / "pipe.db")

    episodes = [
        (
            "pb_exact",
            "Anapanasati Exact",
            "Today we practice mindfulness of breathing in stillness.",
        ),
        (
            "pb_near",
            "Anapanasati Near",
            "Develop mindfulness while resting attention on the breathing process.",
        ),
        (
            "pb_noise_of",
            "Unrelated Talk Full of Of",
            "A cup of tea of great quality is made of water and lots of leaves of various kinds.",
        ),
    ]
    for idx, (ep_id, title, text) in enumerate(episodes, start=1):
        tdb.save_episode(
            episode_metadata={
                "id": ep_id,
                "title": title,
                "date": f"2026-01-0{idx}",
                "primary_teacher": "ajahn_brahm",
                "primary_display": "Ajahn Brahm",
            },
            attributed_segments=[
                {
                    "turn_index": 0,
                    "start": 0.0,
                    "end": 10.0,
                    "speaker": "ajahn_brahm",
                    "speaker_display": "Ajahn Brahm",
                    "text": text,
                }
            ],
            duration_sec=10.0,
            year="2026",
            filename_stem=ep_id,
        )

    # 1. Exact phrase preserves 'of' and matches only pb_exact
    exact_rows, exact_meta = tdb.search_fts("mindfulness of breathing", limit=20, return_meta=True)
    assert exact_meta["tier"] == "exact_phrase"
    assert [r["episode_id"] for r in exact_rows] == ["pb_exact"]

    # 2. Query whose exact phrase fails must fall back via content words only, never matching pb_noise_of on 'of'
    near_rows, near_meta = tdb.search_fts("mindfulness on breathing", limit=20, return_meta=True)
    assert near_meta["tier"] == "proximity"
    assert set(r["episode_id"] for r in near_rows) == {"pb_exact", "pb_near"}

    # 3. Any-word fallback with stopwords must NEVER return pb_noise_of
    any_rows, any_meta = tdb.search_fts("stillness of enlightenment", limit=20, return_meta=True)
    assert any_meta["tier"] == "any_word"
    assert [r["episode_id"] for r in any_rows] == ["pb_exact"]
    assert "of" not in any_meta["effective_query"].lower().split()


def test_exclude_episode_removes_from_transcripts_db_and_persists_in_pipeline_state(tmp_path: Path):
    """Excluding an untranscribable episode purges dhamma_transcripts.db and survives re-indexing."""
    db_path = tmp_path / "excl_transcripts.db"
    pipe_path = tmp_path / "excl_pipeline.db"
    arch_dir = tmp_path / "archive" / "2012" / "standalone"
    arch_dir.mkdir(parents=True)
    stem = "2012-09-06_group_chanting_track"
    mp3_path = arch_dir / f"{stem}.mp3"
    mp3_path.write_bytes(b"\xff\xfb\x90\x64" * 100)

    tdb = TranscriptDatabase(db_path=db_path, pipeline_db_path=pipe_path)
    tdb.save_episode(
        episode_metadata={
            "id": "pb_chant",
            "title": "Group Chanting",
            "upload_date": "20120906",
            "primary_teacher": "ajahn_brahm",
            "primary_display": "Ajahn Brahm",
            "filepath": str(mp3_path),
            "media_url": "https://example.com/chant.mp3",
        },
        attributed_segments=[],
        duration_sec=713.6,
        year="2012",
        filename_stem=stem,
    )
    assert tdb.get_episode("pb_chant") is not None

    removed = tdb.exclude_episode(
        episode_id="pb_chant",
        reason="no_transcribable_speech",
        title="Group Chanting",
        filepath=str(mp3_path),
        year=2012,
    )
    assert removed == 1
    assert tdb.get_episode("pb_chant") is None
    assert tdb.has_episode("pb_chant") is False
    assert tdb.has_episode(stem) is False
    assert tdb.is_excluded("pb_chant") == "no_transcribable_speech"
    assert tdb.is_excluded(stem) == "no_transcribable_speech"
    assert len(tdb.pipeline_db.get_excluded_episodes()) == 1

    # Re-indexing local audio must not erase exclusion or re-insert into episodes
    tdb.index_archive_audio_files(archive_dir=tmp_path / "archive")
    assert tdb.is_excluded("pb_chant") == "no_transcribable_speech"
    assert tdb.get_episode("pb_chant") is None

    # If later saved with valid speech segments, exclusion clears cleanly
    tdb.save_episode(
        episode_metadata={
            "id": "pb_chant",
            "title": "Group Chanting",
            "upload_date": "20120906",
            "primary_teacher": "ajahn_brahm",
            "primary_display": "Ajahn Brahm",
            "filepath": str(mp3_path),
        },
        attributed_segments=[
            {"start": 0.0, "end": 5.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Namo Buddhaya."}
        ],
        duration_sec=713.6,
        year="2012",
        filename_stem=stem,
    )
    assert tdb.is_excluded("pb_chant") is None
    assert tdb.has_episode("pb_chant") is True


def test_sync_talk_series_multi_factor_and_incremental(tmp_path: Path):
    """
    Verifies sync_talk_series:
      1. Separates same-title series in different years/versions even when uploaded in the same year.
      2. Separates same-title series by different teachers.
      3. Groups multi-teacher retreats into one collection.
      4. Merges re-uploaded talks sharing the same true talk date in the title.
      5. Updates existing collections incrementally when a new part drops.
    """
    tdb = TranscriptDatabase(db_path=tmp_path / "series.db", pipeline_db_path=tmp_path / "series_pipe.db")

    def _add_ep(ep_id: str, title: str, upload_date: str, teacher_slug: str, teacher_name: str):
        tdb.save_episode(
            episode_metadata={
                "id": ep_id,
                "title": title,
                "upload_date": upload_date,
                "primary_teacher": teacher_slug,
                "primary_display": teacher_name,
            },
            attributed_segments=[
                {"start": 0.0, "end": 4.0, "speaker": teacher_slug, "speaker_display": teacher_name, "text": "Dhamma talk."}
            ],
            duration_sec=1800.0,
            year=upload_date[:4],
            filename_stem=ep_id,
        )

    # Same title, same teacher, different years (2011 vs 2019), both uploaded in 2019
    _add_ep("pb_mn10_2011_p1", "MN10 Satipatthana Sutta - Part 1/2 | Ajahn Brahmali | 13-11-2011", "20191220", "ajahn_brahmali", "Ajahn Brahmali")
    _add_ep("pb_mn10_2011_p2", "MN10 Satipatthana Sutta - Part 2/2 | Ajahn Brahmali | 27-11-2011", "20191220", "ajahn_brahmali", "Ajahn Brahmali")
    # Re-upload of 2011 part 1 in 2018 -> must stay in the 2011 series, not create a 2018 series
    _add_ep("pb_mn10_2011_p1_reup", "MN10 Satipatthana Sutta - Part 1/2 | Ajahn Brahmali | 13-11-2011", "20180424", "ajahn_brahmali", "Ajahn Brahmali")
    # Fresh 2019 rendition of MN10 by the same teacher
    _add_ep("pb_mn10_2019_p1", "MN10 Satipatthana Sutta - Part 1/2 | Ajahn Brahmali | 10-11-2019", "20191112", "ajahn_brahmali", "Ajahn Brahmali")
    # Same title by a different teacher -> separate series
    _add_ep("pb_mn10_other", "MN10 Satipatthana Sutta - Part 1/2 | Ajahn Brahm | 10-11-2019", "20191112", "ajahn_brahm", "Ajahn Brahm")
    # Multi-teacher retreat -> single collection
    _add_ep("pb_rains_1", "2026 Rains Retreat (1/12) | Intro | Ajahn Brahm", "20260909", "ajahn_brahm", "Ajahn Brahm")

    stats1 = tdb.sync_talk_series()
    assert stats1["series_count"] == 4  # 2011 Brahmali MN10, 2019 Brahmali MN10, 2019 Brahm MN10, 2026 Rains Retreat

    with tdb._get_connection() as conn:
        rows = conn.execute(
            "SELECT slug, year, teacher_slug, available_parts, expected_parts FROM v_talk_series_summary ORDER BY slug;"
        ).fetchall()
        by_slug = {r["slug"]: dict(r) for r in rows}

    assert by_slug["2011_ajahn_brahmali_mn10_satipatthana_sutta"]["available_parts"] == 3
    assert by_slug["2019_ajahn_brahmali_mn10_satipatthana_sutta"]["available_parts"] == 1
    assert by_slug["2019_ajahn_brahm_mn10_satipatthana_sutta"]["available_parts"] == 1
    assert by_slug["2026_rains_retreat"]["available_parts"] == 1
    assert by_slug["2026_rains_retreat"]["expected_parts"] == 12

    # Incremental drop: 2/12 by a second teacher joins the same 2026 Rains Retreat collection
    _add_ep("pb_rains_2", "2026 Rains Retreat (2/12) | Peace | Venerable Nibbuto", "20260916", "venerable_nibbuto", "Venerable Nibbuto")
    stats2 = tdb.sync_talk_series()
    assert stats2["series_count"] == 4
    with tdb._get_connection() as conn:
        rains = conn.execute(
            "SELECT teacher_slug, available_parts, expected_parts FROM v_talk_series_summary WHERE slug = '2026_rains_retreat';"
        ).fetchone()
    assert rains["teacher_slug"] == "multiple"
    assert rains["available_parts"] == 2
    assert rains["expected_parts"] == 12


def test_transcript_versioning_lifecycle_and_exports(tmp_path: Path):
    """
    Verifies content-driven transcript_version, content_sha256, transcript_updated_at,
    idempotent re-save/reprocess, legacy schema migration + backfill, and export headers.
    """
    import sqlite3

    # 1. Legacy database without version columns gets migrated & backfilled on init
    legacy_db = tmp_path / "legacy_transcripts.db"
    conn = sqlite3.connect(legacy_db)
    conn.executescript(
        """
        CREATE TABLE episodes (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            date TEXT,
            year INTEGER,
            primary_teacher TEXT,
            primary_display TEXT,
            identified_teachers TEXT,
            is_transcribed INTEGER DEFAULT 0,
            media_url TEXT,
            permalink TEXT,
            duration_sec REAL NOT NULL,
            is_multi_speaker INTEGER DEFAULT 0,
            speaker_shares TEXT,
            terminology_changelog TEXT,
            created_at TEXT DEFAULT '2026-01-15 10:00:00'
        );
        CREATE TABLE speech_segments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            episode_id TEXT NOT NULL,
            turn_index INTEGER NOT NULL,
            start_sec REAL NOT NULL,
            end_sec REAL NOT NULL,
            speaker_slug TEXT NOT NULL,
            speaker_display TEXT NOT NULL,
            text TEXT NOT NULL
        );
        INSERT INTO episodes (id, title, date, year, primary_teacher, primary_display, is_transcribed, duration_sec)
        VALUES ('pb_legacy', 'Legacy Talk', '2026-01-15', 2026, 'ajahn_brahm', 'Ajahn Brahm', 1, 60.0);
        INSERT INTO speech_segments (episode_id, turn_index, start_sec, end_sec, speaker_slug, speaker_display, text)
        VALUES ('pb_legacy', 0, 0.0, 5.0, 'ajahn_brahm', 'Ajahn Brahm', 'Welcome everyone.');
        """
    )
    conn.commit()
    conn.close()

    tdb = TranscriptDatabase(db_path=legacy_db, pipeline_db_path=tmp_path / "pipe.db")
    legacy_ep = tdb.get_episode("pb_legacy")
    assert legacy_ep["transcript_version"] == 1
    assert len(legacy_ep["content_sha256"]) == 64
    assert legacy_ep["transcript_updated_at"] == "2026-01-15 10:00:00"

    # 2. Fresh save starts at v1; identical re-save keeps v1; content change bumps to v2
    meta = {
        "id": "pb_ver_01",
        "title": "The Four Jhanas",
        "upload_date": "20261201",
        "primary_teacher": "ajahn_brahm",
        "primary_display": "Ajahn Brahm",
    }
    segs_v1 = [
        {"start": 0.0, "end": 4.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Let go into janna."}
    ]
    tdb.save_episode(meta, segs_v1, duration_sec=60.0, year="2026", filename_stem="pb_ver_01")
    ep1 = tdb.get_episode("pb_ver_01")
    assert ep1["transcript_version"] == 1
    hash1 = ep1["content_sha256"]
    assert len(hash1) == 64

    # Re-saving identical transcript content must NOT bump version
    tdb.save_episode(meta, segs_v1, duration_sec=60.0, year="2026", filename_stem="pb_ver_01")
    ep1_repeat = tdb.get_episode("pb_ver_01")
    assert ep1_repeat["transcript_version"] == 1
    assert ep1_repeat["content_sha256"] == hash1

    # Saving modified content bumps version to v2
    segs_v2 = [
        {"start": 0.0, "end": 4.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Let go into jhana."}
    ]
    tdb.save_episode(meta, segs_v2, duration_sec=60.0, year="2026", filename_stem="pb_ver_01")
    ep2 = tdb.get_episode("pb_ver_01")
    assert ep2["transcript_version"] == 2
    assert ep2["content_sha256"] != hash1

    # 3. reprocess_episodes bumps version only when post-processing changes text
    segs_reproc = [
        {"start": 0.0, "end": 4.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Overcoming sloth and twelver in meditation."}
    ]
    tdb.save_episode(
        {**meta, "id": "pb_ver_02"},
        segs_reproc,
        duration_sec=60.0,
        year="2026",
        filename_stem="pb_ver_02",
    )
    reproc1 = tdb.reprocess_episodes(episode_ids=["pb_ver_02"], dry_run=False)
    assert reproc1["episodes_updated"] == 1
    assert reproc1["details"][0]["transcript_version"] == 2
    assert reproc1["details"][0]["version_bumped"] is True
    assert tdb.get_episode("pb_ver_02")["transcript_version"] == 2

    # Second reprocess run is idempotent -> version remains v2
    reproc2 = tdb.reprocess_episodes(episode_ids=["pb_ver_02"], dry_run=False)
    assert reproc2["episodes_updated"] == 0
    assert tdb.get_episode("pb_ver_02")["transcript_version"] == 2

    # 4. Markdown, WebVTT, and JSON include version metadata (and JSON omits binary words_blob)
    tdb.save_episode_words("pb_ver_01", b"WORDS_BLOB")
    md = tdb.generate_markdown("pb_ver_01")
    assert "- **Episode ID**: pb_ver_01" in md
    assert f"- **Transcript Version**: v2 (updated {ep2['transcript_updated_at'][:10]}, sha256:{ep2['content_sha256'][:8]})" in md

    vtt = tdb.generate_webvtt("pb_ver_01")
    assert "NOTE Episode-ID: pb_ver_01" in vtt
    assert f"NOTE Transcript-Version: v2 (updated {ep2['transcript_updated_at'][:10]}, sha256:{ep2['content_sha256'][:8]})" in vtt

    js = tdb.generate_json("pb_ver_01")
    assert js["transcript_version"] == 2
    assert "words_blob" not in js


def test_pipeline_state_normalized_schema_and_root_relocation(tmp_path: Path):
    """
    Verifies the normalized FK schema (`archive_roots` -> `archive_files` -> `episode_states`
    -> `episode_raw_asr` / `pipeline_error_history`), file deduplication, and 1-row archive
    root relocation.
    """
    pdb = PipelineStateDatabase(tmp_path / "normalized_pipe.db")
    old_root = tmp_path / "old_archive"
    new_root = tmp_path / "bswa_archive" / "bswa_podcast"

    pdb.register_archive_root("bswa_podcast", old_root)
    shared_path = str(old_root / "2026" / "2026-01-01_shared_talk.mp3")

    pdb.upsert_file_state(
        episode_uid="pb_dup_1",
        title="Shared Talk A",
        filepath=shared_path,
        year=2026,
        is_transcribed=1,
    )
    pdb.upsert_file_state(
        episode_uid="pb_dup_2",
        title="Shared Talk B",
        filepath=shared_path,
        year=2026,
        is_transcribed=0,
    )
    pdb.save_raw_asr("pb_dup_1", [{"start": 0.0, "end": 1.0, "speaker": "ajahn_brahm", "text": "Hello."}])
    pdb.record_error(
        episode_id="pb_dup_2",
        error_message="Decode glitch",
        operation="audit",
        filepath=shared_path,
        year=2026,
    )

    with pdb._get_connection() as conn:
        assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
        for tbl in (
            "archive_roots",
            "archive_files",
            "episode_states",
            "episode_raw_asr",
            "pipeline_error_history",
        ):
            cols_info = conn.execute(f"PRAGMA table_info({tbl});").fetchall()
            pk_col = next(r[1] for r in cols_info if r[5] == 1)
            assert pk_col == "id"

        es_cols = {r[1] for r in conn.execute("PRAGMA table_info(episode_states);").fetchall()}
        raw_cols = {r[1] for r in conn.execute("PRAGMA table_info(episode_raw_asr);").fetchall()}
        peh_cols = {r[1] for r in conn.execute("PRAGMA table_info(pipeline_error_history);").fetchall()}
        assert "filepath" not in es_cols and "filename_stem" not in es_cols
        assert "episode_uid" not in raw_cols and "episode_state_id" in raw_cols
        assert "episode_uid" not in peh_cols and "filepath" not in peh_cols

        af_count = conn.execute("SELECT COUNT(*) FROM archive_files;").fetchone()[0]
        assert af_count == 1, "Shared filepath must deduplicate to a single archive_files row"

        af_ids = [
            r[0]
            for r in conn.execute(
                "SELECT archive_file_id FROM episode_states WHERE episode_uid IN ('pb_dup_1', 'pb_dup_2');"
            ).fetchall()
        ]
        assert len(set(af_ids)) == 1

    # Relocate the archive root via a single-row update
    pdb.register_archive_root("bswa_podcast", new_root)
    expected_new_path = str(new_root / "2026" / "2026-01-01_shared_talk.mp3")

    assert pdb.get_filepath("pb_dup_1") == expected_new_path
    assert pdb.get_filepath("pb_dup_2") == expected_new_path
    assert pdb.get_filepath_map()["pb_dup_1"] == expected_new_path
    history = pdb.list_error_history(status="active")
    assert len(history) == 1
    assert history[0]["filepath"] == expected_new_path


def test_pipeline_state_legacy_schema_migration(tmp_path: Path):
    """
    Verifies automatic, idempotent in-place migration of a legacy denormalized
    `pipeline_state.db` into the normalized FK schema with zero data loss.
    """
    import zlib, json

    legacy_db = tmp_path / "legacy_pipe.db"
    conn = sqlite3.connect(str(legacy_db))
    with conn:
        conn.executescript(
            """
            CREATE TABLE episode_states (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                episode_uid TEXT UNIQUE NOT NULL,
                title TEXT,
                filepath TEXT,
                filename_stem TEXT,
                year INTEGER,
                is_transcribed INTEGER DEFAULT 0,
                is_excluded INTEGER DEFAULT 0,
                exclusion_reason TEXT,
                last_error TEXT,
                last_error_at TEXT,
                last_error_op TEXT,
                asr_pipeline_version TEXT,
                asr_metadata_json TEXT,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE episode_raw_asr (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                episode_uid TEXT UNIQUE NOT NULL,
                raw_segments_zlib BLOB NOT NULL,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE pipeline_error_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                episode_uid TEXT NOT NULL,
                filepath TEXT,
                operation TEXT NOT NULL,
                error_code TEXT,
                error_message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                resolution TEXT,
                detected_at TEXT NOT NULL,
                resolved_at TEXT
            );
            """
        )
        shared_fp = r"C:\bswa\podcast\deeperdhamma\2012\standalone\2012-01-01_talk.mp3"
        conn.execute(
            """
            INSERT INTO episode_states (
                id, episode_uid, title, filepath, filename_stem, year, is_transcribed,
                asr_pipeline_version, asr_metadata_json
            ) VALUES (10, 'pb100', 'Talk A', ?, '2012-01-01_talk', 2012, 1, 'v1', '{"m":"turbo"}');
            """,
            (shared_fp,),
        )
        conn.execute(
            """
            INSERT INTO episode_states (
                id, episode_uid, title, filepath, filename_stem, year, is_transcribed,
                last_error, last_error_at, last_error_op
            ) VALUES (11, 'pb101', 'Talk A Dup', ?, '2012-01-01_talk', 2012, 0,
                      'Decode failed', '2026-01-02T00:00:00Z', 'transcribe');
            """,
            (shared_fp,),
        )
        blob = zlib.compress(json.dumps([{"start": 0.0, "end": 1.0, "text": "Namo"}]).encode("utf-8"))
        conn.execute(
            "INSERT INTO episode_raw_asr (episode_uid, raw_segments_zlib) VALUES ('pb100', ?);",
            (sqlite3.Binary(blob),),
        )
        conn.execute(
            """
            INSERT INTO pipeline_error_history (
                episode_uid, filepath, operation, error_message, status, detected_at
            ) VALUES ('pb101', ?, 'transcribe', 'Decode failed', 'active', '2026-01-02T00:00:00Z');
            """,
            (shared_fp,),
        )
        conn.execute(
            """
            INSERT INTO pipeline_error_history (
                episode_uid, filepath, operation, error_message, status, resolution, detected_at, resolved_at
            ) VALUES ('pb100', ?, 'audit', 'Old glitch', 'cleared', 'fixed', '2026-01-01T00:00:00Z', '2026-01-01T01:00:00Z');
            """,
            (shared_fp,),
        )
    conn.close()

    # Open with PipelineStateDatabase -> triggers automatic migration
    pdb = PipelineStateDatabase(legacy_db)
    # Second open must be a clean no-op
    pdb2 = PipelineStateDatabase(legacy_db)

    assert pdb2.get_filepath("pb100") == shared_fp
    assert pdb2.get_filepath("pb101") == shared_fp
    assert pdb2.get_raw_asr("pb100")[0]["text"] == "Namo"
    assert pdb2.get_asr_provenance("pb100")["asr_pipeline_version"] == "v1"
    assert pdb2.get_error("pb101")["last_error"] == "Decode failed"
    assert pdb2.get_error_history_counts() == {"active": 1, "cleared": 1}

    with pdb2._get_connection() as c2:
        assert c2.execute("PRAGMA foreign_key_check;").fetchall() == []
        assert c2.execute("SELECT COUNT(*) FROM archive_files;").fetchone()[0] == 1
        assert c2.execute("SELECT COUNT(*) FROM episode_states;").fetchone()[0] == 2


def test_pipeline_state_seeds_all_feed_roots_and_check_preflight(tmp_path: Path):
    """Verifies default seeding of deeperdhamma & bswa_podcast roots and direct check_preflight."""
    pdb = PipelineStateDatabase(tmp_path / "seeded_pipe.db")
    roots = {r["slug"]: r["root_path"] for r in pdb.list_archive_roots()}
    assert "deeperdhamma" in roots
    assert "bswa_podcast" in roots

    can_run, reason = pdb.check_preflight("pb_clean", operation="download")
    assert can_run is True
    assert reason is None

    pdb.record_error(
        episode_id="pb_404",
        error_message="HTTP Error 404: Removed from CDN by host",
        operation="download",
        filepath=r"C:\bswa\podcast\bswa\2026\standalone\2026-01-01_test.mp3",
        title="Removed Talk",
    )
    can_run_err, err_reason = pdb.check_preflight("pb_404", operation="download")
    assert can_run_err is False
    assert "404" in (err_reason or "")

    can_retry, retry_reason = pdb.check_preflight("pb_404", operation="download", retry_errors=True)
    assert can_retry is True
    assert "cleared_for_retry" in (retry_reason or "")
    assert pdb.get_error("pb_404") is None
