"""Tests for multi-feed voiceprints, readiness tracking, and unknown-speaker identification."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np
import torch


def test_voiceprint_archive_state_and_signature(tmp_path):
    from deeper_dhamma.voiceprints import VoiceprintDatabase, compute_known_teachers_signature

    sig1 = compute_known_teachers_signature()
    sig2 = compute_known_teachers_signature()
    assert len(sig1) == 64
    assert sig1 == sig2

    vdb = VoiceprintDatabase(tmp_path / "vp.db")
    vdb.upsert_archive_state(
        archive_slug="bswa_podcast",
        archive_dir=tmp_path / "bswa",
        teachers_signature=sig1,
        audio_file_count=10,
        enrolled_teachers=2,
        unknown_inspected_at="2026-12-15T00:00:00+00:00",
    )
    # Subsequent upsert with unknown_inspected_at=None preserves existing timestamp
    vdb.upsert_archive_state(
        archive_slug="bswa_podcast",
        archive_dir=tmp_path / "bswa",
        teachers_signature=sig1,
        audio_file_count=11,
        enrolled_teachers=3,
        unknown_inspected_at=None,
    )
    state = vdb.get_archive_state("bswa_podcast")
    assert state is not None
    assert state["audio_file_count"] == 11
    assert state["enrolled_teachers"] == 3
    assert state["unknown_inspected_at"] == "2026-12-15T00:00:00+00:00"


def test_bootstrap_voiceprints_incremental_diacritics_and_lay_role(tmp_path):
    from deeper_dhamma.voiceprints import VoiceprintDatabase, bootstrap_voiceprints

    dd_dir = tmp_path / "dd" / "2024" / "standalone"
    bp_dir = tmp_path / "bp" / "2025" / "standalone"
    dd_dir.mkdir(parents=True)
    bp_dir.mkdir(parents=True)

    (dd_dir / "2024-01-01_calm_ajahn_brahm.mp3").write_bytes(b"a")
    (bp_dir / "2025-05-01_trust_denis_sheppard.mp3").write_bytes(b"b")
    (bp_dir / "2025-06-01_clarity_venerable_jhāyako.mp3").write_bytes(b"c")
    (bp_dir / "2025-07-01_duet_ajahn_brahm_and_ajahn_brahmali.mp3").write_bytes(b"d")

    vp_path = tmp_path / "vp.db"
    fake_encoder = MagicMock()
    vec_idx = {"n": 0}

    def _encode(_wave):
        vec_idx["n"] += 1
        arr = np.zeros(4, dtype=np.float32)
        arr[vec_idx["n"] % 4] = 1.0
        return arr

    fake_encoder.encode_waveform.side_effect = _encode
    fake_wave = torch.ones((1, 16000), dtype=torch.float32) * 0.1

    with patch("deeper_dhamma.voiceprints.get_audio_info", return_value={"duration": 600.0}), \
         patch("deeper_dhamma.voiceprints.load_audio_segment", return_value=(fake_wave, 16000)):
        added_dd = bootstrap_voiceprints(
            archive_dir=dd_dir.parent.parent,
            db_path=vp_path,
            clear_existing=True,
            encoder=fake_encoder,
            min_samples_rare_teacher=1,
        )
        added_bp = bootstrap_voiceprints(
            archive_dir=bp_dir.parent.parent,
            db_path=vp_path,
            clear_existing=False,
            encoder=fake_encoder,
            min_samples_rare_teacher=1,
        )
        # Incremental re-run must skip already-enrolled source_file entries
        added_bp_again = bootstrap_voiceprints(
            archive_dir=bp_dir.parent.parent,
            db_path=vp_path,
            clear_existing=False,
            encoder=fake_encoder,
            min_samples_rare_teacher=1,
        )

    assert added_dd == 1
    assert added_bp == 2
    assert added_bp_again == 0

    vdb = VoiceprintDatabase(vp_path)
    gallery = vdb.load_gallery()
    by_slug = {g["teacher_slug"]: g for g in gallery}
    assert set(by_slug.keys()) == {"ajahn_brahm", "dennis_sheppard", "venerable_jhayako"}
    assert by_slug["dennis_sheppard"]["role"] == "lay_teacher"
    assert by_slug["venerable_jhayako"]["role"] == "monastic_primary"


def test_inspect_unknown_audio_scoped_to_feed(tmp_path):
    from deeper_dhamma.storage import TranscriptDatabase
    from deeper_dhamma.voiceprints import VoiceprintDatabase, inspect_unknown_audio

    dd_dir = tmp_path / "dd" / "2024" / "standalone"
    bp_dir = tmp_path / "bp" / "2025" / "standalone"
    dd_dir.mkdir(parents=True)
    bp_dir.mkdir(parents=True)

    dd_file = dd_dir / "2024-02-02_mystery_talk.mp3"
    bp_file = bp_dir / "2025-03-03_mystery_bswa_talk.mp3"
    dd_file.write_bytes(b"dd")
    bp_file.write_bytes(b"bp")

    tdb = TranscriptDatabase(tmp_path / "tr.db", tmp_path / "pipe.db")
    tdb.pipeline_db.register_archive_root("deeperdhamma", dd_dir.parent.parent)
    tdb.pipeline_db.register_archive_root("bswa_podcast", bp_dir.parent.parent)
    tdb.save_episode(
        {
            "id": "2024-02-02_mystery_talk",
            "title": "Mystery DD Talk",
            "primary_teacher": "unknown_teacher",
            "primary_display": "Unknown Teacher",
            "filepath": str(dd_file),
        },
        [{"start": 0.0, "end": 5.0, "speaker": "unknown_teacher", "speaker_display": "Unknown Teacher", "text": "Hi."}],
        duration_sec=100.0,
        year="2024",
        filename_stem="2024-02-02_mystery_talk",
        archive="deeperdhamma",
    )
    tdb.pipeline_db.upsert_file_state(
        episode_uid="2025-03-03_mystery_bswa_talk",
        title="Mystery BSWA Talk",
        filepath=str(bp_file),
        year=2025,
        is_transcribed=0,
    )
    bp_aid = tdb.get_archive_id("bswa_podcast")
    with tdb._get_connection() as conn:
        with conn:
            conn.execute(
                """
                INSERT INTO episodes (id, archive_id, title, year, primary_teacher, primary_display, identified_teachers, media_url, duration_sec, is_transcribed)
                VALUES ('2025-03-03_mystery_bswa_talk', ?, 'Mystery BSWA Talk', 2025, 'unknown_teacher', 'Unknown Teacher', 'Unknown Teacher', 'https://podcast.bswa.org/mystery.mp3', 120.0, 0);
                """,
                (bp_aid,),
            )

    vdb = VoiceprintDatabase(tmp_path / "vp.db")
    fake_encoder = MagicMock()
    fake_profiler = MagicMock()
    fake_profiler.profile_audio.return_value = {
        "is_multi_speaker": False,
        "ranked_speakers": [{"slug": "ajahn_brahm", "display_name": "Ajahn Brahm", "confidence": 0.72, "share": 1.0}],
    }

    with patch("deeper_dhamma.storage.get_feed_config") as mock_cfg:
        dd_cat = tmp_path / "dd_cat.json"
        bp_cat = tmp_path / "bp_cat.json"
        dd_cat.write_text("[]", encoding="utf-8")
        bp_cat.write_text("[]", encoding="utf-8")
        mock_cfg.side_effect = lambda feed: {
            "slug": feed,
            "catalog_path": bp_cat if feed == "bswa_podcast" else dd_cat,
        }
        results = inspect_unknown_audio(
            archive_dir=bp_dir.parent.parent,
            feed="bswa_podcast",
            trans_db=tdb,
            vp_db=vdb,
            encoder=fake_encoder,
            profiler=fake_profiler,
            update_db=True,
        )

    assert len(results) == 1
    assert results[0]["episode_id"] == "2025-03-03_mystery_bswa_talk"
    assert results[0]["teacher_slug"] == "ajahn_brahm"
    fake_profiler.profile_audio.assert_called_once()

    with tdb._get_connection() as conn:
        dd_row = conn.execute("SELECT primary_teacher FROM episodes WHERE id = '2024-02-02_mystery_talk';").fetchone()
        bp_row = conn.execute("SELECT primary_teacher, identified_teachers FROM episodes WHERE id = '2025-03-03_mystery_bswa_talk';").fetchone()
    assert dd_row["primary_teacher"] == "unknown_teacher"
    assert bp_row["primary_teacher"] == "ajahn_brahm"
    assert bp_row["identified_teachers"].startswith("Ajahn Brahm")


def test_ensure_voiceprints_ready_idempotent_fast_path(tmp_path):
    from deeper_dhamma.storage import TranscriptDatabase
    from deeper_dhamma.voiceprints import VoiceprintDatabase, ensure_voiceprints_ready

    bp_dir = tmp_path / "bp" / "2025" / "standalone"
    bp_dir.mkdir(parents=True)
    known_f = bp_dir / "2025-01-01_wisdom_ajahn_brahm.mp3"
    unk_f = bp_dir / "2025-01-02_mystery_talk.mp3"
    known_f.write_bytes(b"k")
    unk_f.write_bytes(b"u")

    bp_cat = tmp_path / "bp_cat.json"
    bp_cat.write_text(
        json.dumps([
            {
                "id": "pb_bp_mystery",
                "title": "Mystery Talk",
                "upload_date": "20250102",
                "media_url": "https://podcast.bswa.org/mystery.mp3",
            }
        ]),
        encoding="utf-8",
    )

    tdb = TranscriptDatabase(tmp_path / "tr.db", tmp_path / "pipe.db")
    tdb.pipeline_db.register_archive_root("bswa_podcast", bp_dir.parent.parent)
    vdb = VoiceprintDatabase(tmp_path / "vp.db")

    fake_encoder = MagicMock()
    fake_encoder.encode_waveform.return_value = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    fake_profiler = MagicMock()
    fake_profiler.profile_audio.return_value = {
        "is_multi_speaker": False,
        "ranked_speakers": [{"slug": "ajahn_brahm", "display_name": "Ajahn Brahm", "confidence": 0.68, "share": 1.0}],
    }
    fake_wave = torch.ones((1, 16000), dtype=torch.float32) * 0.1

    with patch("deeper_dhamma.storage.get_feed_config", return_value={"slug": "bswa_podcast", "catalog_path": bp_cat}), \
         patch("deeper_dhamma.voiceprints.get_audio_info", return_value={"duration": 600.0}), \
         patch("deeper_dhamma.voiceprints.load_audio_segment", return_value=(fake_wave, 16000)):
        r1 = ensure_voiceprints_ready(
            archive_dir=bp_dir.parent.parent,
            feed="bswa_podcast",
            voiceprint_db=vdb,
            trans_db=tdb,
            encoder=fake_encoder,
            profiler=fake_profiler,
            min_samples_rare_teacher=1,
        )
        assert r1["already_ready"] is False
        assert r1["ran_bootstrap"] is True
        assert r1["ran_inspect_unknown"] is True
        assert r1["voiceprints_added"] == 1
        assert r1["unknowns_resolved"] == 1

        # Second call sees matching state -> fast-path skip
        fake_encoder.encode_waveform.reset_mock()
        fake_profiler.profile_audio.reset_mock()
        r2 = ensure_voiceprints_ready(
            archive_dir=bp_dir.parent.parent,
            feed="bswa_podcast",
            voiceprint_db=vdb,
            trans_db=tdb,
            encoder=fake_encoder,
            profiler=fake_profiler,
            min_samples_rare_teacher=1,
        )
        assert r2["already_ready"] is True
        assert r2["ran_bootstrap"] is False
        assert r2["ran_inspect_unknown"] is False
        fake_encoder.encode_waveform.assert_not_called()
        fake_profiler.profile_audio.assert_not_called()

        # New audio file triggers automatic re-prep (distinct voice vector for new teacher)
        fake_encoder.encode_waveform.return_value = np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32)
        (bp_dir / "2025-01-03_new_talk_ajahn_nyanadhammo.mp3").write_bytes(b"n")
        r3 = ensure_voiceprints_ready(
            archive_dir=bp_dir.parent.parent,
            feed="bswa_podcast",
            voiceprint_db=vdb,
            trans_db=tdb,
            encoder=fake_encoder,
            profiler=fake_profiler,
            min_samples_rare_teacher=1,
        )
        assert r3["already_ready"] is False
        assert r3["ran_bootstrap"] is True
        assert r3["voiceprints_added"] == 1


def test_extract_active_speech_clip_vad_and_fallback(tmp_path):
    from deeper_dhamma.voiceprints import _extract_active_speech_clip

    audio_f = tmp_path / "talk.mp3"
    audio_f.write_bytes(b"mp3")
    # 30s buffer: 15s silence (zeros) followed by 15s speech (0.2)
    wave_30s = torch.zeros((1, 30 * 16000), dtype=torch.float32)
    wave_30s[:, 15 * 16000 :] = 0.2

    with patch("deeper_dhamma.voiceprints.load_audio_segment", return_value=(wave_30s, 16000)), \
         patch("faster_whisper.vad.get_speech_timestamps", return_value=[{"start": 15 * 16000, "end": 30 * 16000}]), \
         patch("faster_whisper.vad.collect_chunks", return_value=([wave_30s.squeeze(0).numpy()[15 * 16000 :]], None)):
        clip, sec, mean_e, max_e = _extract_active_speech_clip(
            audio_f,
            dur=3600.0,
            cand_t=180.0,
            target_duration_sec=12.0,
            vad_trim=True,
        )
        assert clip is not None
        assert sec == 12.0
        assert abs(mean_e - 0.2) < 1e-4
        assert max_e >= 0.19

    # Legacy mode (vad_trim=False) takes raw slice starting at cand_t (first 12s are silence here)
    with patch("deeper_dhamma.voiceprints.load_audio_segment", return_value=(wave_30s[:, : 12 * 16000], 16000)):
        clip_raw, sec_raw, mean_raw, _ = _extract_active_speech_clip(
            audio_f,
            dur=3600.0,
            cand_t=180.0,
            target_duration_sec=12.0,
            vad_trim=False,
        )
        assert clip_raw is not None
        assert sec_raw == 12.0
        assert mean_raw == 0.0

    # Empty VAD fallback returns raw slice without crashing
    with patch("deeper_dhamma.voiceprints.load_audio_segment", return_value=(wave_30s, 16000)), \
         patch("faster_whisper.vad.get_speech_timestamps", return_value=[]):
        clip_fb, sec_fb, _, _ = _extract_active_speech_clip(
            audio_f,
            dur=3600.0,
            cand_t=180.0,
            target_duration_sec=12.0,
            vad_trim=True,
        )
        assert clip_fb is not None
        assert sec_fb == 12.0


def test_bootstrap_voiceprints_rare_teacher_multi_offset_and_exclude_files(tmp_path):
    from deeper_dhamma.voiceprints import VoiceprintDatabase, bootstrap_voiceprints

    arch_dir = tmp_path / "dd" / "2018" / "standalone"
    arch_dir.mkdir(parents=True)
    kept_file = arch_dir / "2018-01-01_sutta_bhante_sujato.mp3"
    held_out = arch_dir / "2018-03-26_sutta_held_out_bhante_sujato.m4a"
    kept_file.write_bytes(b"kept")
    held_out.write_bytes(b"held")

    vp_path = tmp_path / "vp_rare.db"
    fake_encoder = MagicMock()
    fake_encoder.encode_waveform.return_value = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    fake_wave = torch.ones((1, 12 * 16000), dtype=torch.float32) * 0.1

    with patch("deeper_dhamma.voiceprints.get_audio_info", return_value={"duration": 2400.0}), \
         patch("deeper_dhamma.voiceprints.load_audio_segment", return_value=(fake_wave, 16000)), \
         patch("faster_whisper.vad.get_speech_timestamps", return_value=[]):
        added = bootstrap_voiceprints(
            archive_dir=arch_dir.parent.parent,
            db_path=vp_path,
            samples_per_teacher_era=6,
            sample_duration_sec=12.0,
            clear_existing=True,
            encoder=fake_encoder,
            vad_trim=True,
            min_samples_rare_teacher=3,
            exclude_files={held_out.name},
        )

    assert added == 3
    vdb = VoiceprintDatabase(vp_path)
    with vdb.connection() as conn:
        rows = conn.execute(
            "SELECT source_file, start_sec, end_sec FROM voiceprints WHERE teacher_slug = 'bhante_sujato' ORDER BY start_sec;"
        ).fetchall()
    assert len(rows) == 3
    assert all(r["source_file"] == kept_file.name for r in rows)
    starts = [r["start_sec"] for r in rows]
    assert len(set(starts)) == 3
    assert starts[1] - starts[0] >= 60.0
    assert starts[2] - starts[1] >= 60.0


def test_score_clip_purity_detects_speaker_switch_and_short_clips():
    from deeper_dhamma.voiceprints import _score_clip_purity

    # Consistent single-speaker 12s clip -> sub-window similarity ~ 1.0
    wave_12s = torch.zeros((1, 12 * 16000), dtype=torch.float32)
    wave_12s[:, : 8 * 16000] = 0.2
    wave_12s[:, 8 * 16000 :] = 0.4

    consistent_enc = MagicMock()
    consistent_enc.encode_waveform.return_value = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    assert abs(_score_clip_purity(wave_12s, consistent_enc) - 1.0) < 1e-5

    # Speaker switch on the 3rd 4s sub-window (value 0.4 vs 0.2) -> min pairwise sim ~ 0.0
    switching_enc = MagicMock()
    switching_enc.encode_waveform.side_effect = (
        lambda sw: np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32)
        if float(torch.mean(torch.abs(sw)).item()) > 0.3
        else np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    )
    assert _score_clip_purity(wave_12s, switching_enc) < 0.05

    # Short < 6s synthetic clip gracefully returns 1.0
    short_wave = torch.ones((1, 4 * 16000), dtype=torch.float32) * 0.2
    assert _score_clip_purity(short_wave, switching_enc) == 1.0


def test_bootstrap_voiceprints_rejects_impure_offset_and_prioritizes_monologues(tmp_path):
    from deeper_dhamma.voiceprints import VoiceprintDatabase, bootstrap_voiceprints

    arch_dir = tmp_path / "dd" / "2024" / "standalone"
    arch_dir.mkdir(parents=True)

    # Mix of files for one teacher to check priority (monologue < guided_meditation < interview/panel/q_a)
    mono_f = arch_dir / "2024-05-01_sutta_talk_ajahn_brahm.mp3"
    guided_f = arch_dir / "2024-05-02_guided_meditation_ajahn_brahm.mp3"
    interview_f = arch_dir / "2024-05-03_interview_with_host_ajahn_brahm.mp3"
    qa_f = arch_dir / "2024-05-04_q_a_ajahn_brahm.mp3"
    all_impure_f = arch_dir / "2024-05-05_all_impure_panel_ajahn_brahm.mp3"
    for fp in (mono_f, guided_f, interview_f, qa_f, all_impure_f):
        fp.write_bytes(b"audio")

    # Sentinel amplitudes:
    # - mono_f @ 180s -> amplitude 0.2 in first half, 0.4 in last 4s (impure!), while @ 240s -> 0.2 throughout (pure!)
    # - all_impure_f -> always 0.4 in last 4s and 0.2 in first 8s (always impure -> completely skipped!)
    impure_wave = torch.zeros((1, 12 * 16000), dtype=torch.float32)
    impure_wave[:, : 8 * 16000] = 0.2
    impure_wave[:, 8 * 16000 :] = 0.4
    pure_wave = torch.ones((1, 12 * 16000), dtype=torch.float32) * 0.2

    def _fake_load(audio_f, start_sec=0.0, end_sec=12.0):
        name = Path(audio_f).name
        if name == all_impure_f.name:
            return impure_wave, 16000
        if name == mono_f.name and abs(float(start_sec) - 180.0) < 1.0:
            return impure_wave, 16000
        return pure_wave, 16000

    fake_enc = MagicMock()
    fake_enc.encode_waveform.side_effect = (
        lambda sw: np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32)
        if float(torch.mean(torch.abs(sw)).item()) > 0.3
        else np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    )

    vp_path = tmp_path / "vp_purity.db"
    with patch("deeper_dhamma.voiceprints.get_audio_info", return_value={"duration": 1200.0}), \
         patch("deeper_dhamma.voiceprints.load_audio_segment", side_effect=_fake_load), \
         patch("faster_whisper.vad.get_speech_timestamps", return_value=[]):
        added = bootstrap_voiceprints(
            archive_dir=arch_dir.parent.parent,
            db_path=vp_path,
            samples_per_teacher_era=2,
            sample_duration_sec=12.0,
            clear_existing=True,
            encoder=fake_enc,
            vad_trim=True,
            min_samples_rare_teacher=1,
            min_clip_purity=0.40,
        )

    assert added == 2
    vdb = VoiceprintDatabase(vp_path)
    with vdb.connection() as conn:
        rows = conn.execute("SELECT source_file, start_sec FROM voiceprints ORDER BY id ASC;").fetchall()
    # First slot took mono_f (and skipped 180s impure -> accepted 240s pure); second slot took guided_f ahead of interview/q_a
    assert [(r["source_file"], r["start_sec"]) for r in rows] == [
        (mono_f.name, 240.0),
        (guided_f.name, 180.0),
    ]


def test_cross_talk_unknown_speaker_enrollment_matching_and_rename(tmp_path):
    from deeper_dhamma.voiceprints import VoiceprintDatabase

    vdb = VoiceprintDatabase(tmp_path / "vp_unk.db")
    v_brahm = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    v_unk1 = np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32)
    v_unk2 = np.array([0.0, 0.0, 1.0, 0.0], dtype=np.float32)

    vdb.insert_voiceprint("ajahn_brahm", "Ajahn Brahm", "2015_2026", "monastic_primary", "b.mp3", 10.0, 22.0, v_brahm)

    # Brief (< 3 windows) and incoherent clusters are rejected cleanly
    assert vdb.enroll_or_match_unknown_speaker([v_unk1, v_unk1], era="2015_2026", source_file="t1.mp3") is None
    assert vdb.enroll_or_match_unknown_speaker([v_unk1, v_unk2, -v_unk1], era="2015_2026", source_file="t1.mp3") is None

    # Substantial coherent voice -> mints unknown_1
    r1 = vdb.enroll_or_match_unknown_speaker([v_unk1, v_unk1, v_unk1], era="2015_2026", source_file="talk_a.mp3")
    assert r1 is not None
    assert r1["teacher_slug"] == "unknown_1"
    assert r1["display_name"] == "Unknown 1"
    assert r1["role"] == "unknown_speaker"
    assert r1["created"] is True

    # Same voice in a second talk matches unknown_1 without creating unknown_2
    r1b = vdb.enroll_or_match_unknown_speaker([v_unk1, v_unk1, v_unk1], era="2015_2026", source_file="talk_b.mp3")
    assert r1b is not None
    assert r1b["teacher_slug"] == "unknown_1"
    assert r1b["created"] is False

    # Known teacher always beats unknown_N even with unknown entries in DB
    known_match = vdb.identify_speaker(v_brahm, era="2015_2026", threshold=0.40, include_unknowns=True)
    assert known_match["identified"] is True
    assert known_match["teacher_slug"] == "ajahn_brahm"

    # Distinct second unidentified voice -> mints unknown_2
    r2 = vdb.enroll_or_match_unknown_speaker([v_unk2, v_unk2, v_unk2], era="2015_2026", source_file="talk_c.mp3")
    assert r2 is not None
    assert r2["teacher_slug"] == "unknown_2"
    assert r2["created"] is True

    unks = vdb.list_unknown_speakers()
    assert [u["slug"] for u in unks] == ["unknown_1", "unknown_2"]

    # Rename unknown_1 -> single call updates all exemplars in voiceprints.db
    updated = vdb.rename_speaker("unknown_1", "ajahn_newcomer", "Ajahn Newcomer", "monastic_primary")
    assert updated == 2
    assert [u["slug"] for u in vdb.list_unknown_speakers()] == ["unknown_2"]
    named_match = vdb.identify_speaker(v_unk1, era="2015_2026", threshold=0.40)
    assert named_match["teacher_slug"] == "ajahn_newcomer"
    assert named_match["role"] == "monastic_primary"


def test_identify_speaker_prefers_strong_unknown_over_weak_known(tmp_path):
    """
    Verifies a strong unknown_N match beats a weak borderline known-teacher match
    (> threshold + known_preference_margin), while a competitive known match
    within known_preference_margin still wins.
    """
    import numpy as np
    from deeper_dhamma.voiceprints import VoiceprintDatabase

    vdb = VoiceprintDatabase(db_path=tmp_path / "vp_margin.db")
    dim = 192

    e0 = np.zeros(dim, dtype=np.float32)
    e0[0] = 1.0
    e1 = np.zeros(dim, dtype=np.float32)
    e1[1] = 1.0

    vdb.insert_voiceprint("ajahn_brahmali", "Ajahn Brahmali", "1997_2003", "monastic_primary", "b.mp3", 10.0, 22.0, e0)
    vdb.insert_voiceprint("unknown_5", "Unknown 5", "1997_2003", "unknown_speaker", "u.mp3", 30.0, 42.0, e1)

    # Query vector: cosine ~0.43 with known (e0) and ~0.90 with unknown_5 (e1) -> unknown_5 must win
    q_strong_unk = 0.43 * e0 + 0.90 * e1
    q_strong_unk /= np.linalg.norm(q_strong_unk)
    res_unk = vdb.identify_speaker(q_strong_unk, era="1997_2003", threshold=0.40, unknown_threshold=0.52)
    assert res_unk["identified"] is True
    assert res_unk["teacher_slug"] == "unknown_5"
    assert res_unk["role"] == "unknown_speaker"

    # Query vector: cosine ~0.745 with known (e0) and ~0.667 with unknown_5 (e1) -> known wins clearly
    # Also test exact tie-breaker band: known ~0.70, unknown ~0.714 (margin < 0.05) -> known wins
    q_close = 0.70 * e0 + 0.714 * e1
    q_close /= np.linalg.norm(q_close)
    res_known = vdb.identify_speaker(q_close, era="1997_2003", threshold=0.40, unknown_threshold=0.52, known_preference_margin=0.05)
    assert res_known["identified"] is True
    assert res_known["teacher_slug"] == "ajahn_brahmali"
    assert res_known["role"] == "monastic_primary"


def test_extract_self_identification_monastic_lay_and_quote_filters():
    from deeper_dhamma.catalog import extract_self_identification

    r1 = extract_self_identification("Hello, my name is Venerabem Natika. I'm originally from Indonesia.")
    assert r1 is not None
    assert r1["display_name"] == "Venerable Natika"
    assert r1["slug"] == "venerable_natika"
    assert r1["role"] == "monastic_primary"
    assert r1["confidence"] >= 0.85

    r2 = extract_self_identification("i'm venerable santichari i was born in adelaide")
    assert r2 is not None
    assert r2["display_name"] == "Venerable Santichari"
    assert r2["role"] == "monastic_primary"

    r_venable = extract_self_identification("My name is Venable Ajita.")
    assert r_venable is not None
    assert r_venable["display_name"] == "Venerable Ajita"
    assert r_venable["role"] == "monastic_primary"

    r3 = extract_self_identification("My name is Sven Oestring and I'm the multi-faith officer here.")
    assert r3 is not None
    assert r3["display_name"] == "Sven Oestring"
    assert r3["role"] == "lay_teacher"
    assert r3["confidence"] >= 0.80

    r_hellow = extract_self_identification("hellow, my name is john smith and i have a question")
    assert r_hellow is not None
    assert r_hellow["display_name"] == "John Smith"
    assert r_hellow["role"] == "lay_teacher"
    assert r_hellow["confidence"] >= 0.80

    r_greet = extract_self_identification("Hi, I'm Sarah Connor from Perth.")
    assert r_greet is not None
    assert r_greet["display_name"] == "Sarah Connor"
    assert r_greet["confidence"] >= 0.80

    r_this_is = extract_self_identification("Good evening, this is Peter Jackson speaking.")
    assert r_this_is is not None
    assert r_this_is["display_name"] == "Peter Jackson"
    assert r_this_is["confidence"] >= 0.80

    r_dr = extract_self_identification("My full name is Dr. Brian Walker.")
    assert r_dr is not None
    assert r_dr["display_name"] == "Dr. Brian Walker"
    assert r_dr["confidence"] >= 0.80

    r_part = extract_self_identification("My name is Ruwan de Silva.")
    assert r_part is not None
    assert r_part["display_name"] == "Ruwan de Silva"
    assert r_part["confidence"] >= 0.80

    # Single-word lay name is flagged as low-confidence hint only
    r_single = extract_self_identification("My name is Sue.")
    assert r_single is not None
    assert r_single["confidence"] < 0.70

    # False positives & narrative quotes must be rejected
    assert extract_self_identification("I'm a very introvert person.") is None
    assert extract_self_identification("Hello, I'm very glad to be here.") is None
    assert extract_self_identification("Hello, I'm Just Asking a question.") is None
    assert extract_self_identification("Hello BSWA and Ajahn Brahm.") is None
    assert extract_self_identification("And the monk said, 'My name is Venerable Bob.'") is None
    assert extract_self_identification("If your name is Ajahn Sujato, please stand.") is None


def test_auto_identify_unknowns_from_transcript_self_ids(tmp_path):
    from deeper_dhamma.storage import TranscriptDatabase
    from deeper_dhamma.voiceprints import VoiceprintDatabase

    tdb = TranscriptDatabase(tmp_path / "tr.db", tmp_path / "pipe.db")
    vdb = VoiceprintDatabase(tmp_path / "vp.db")

    v1 = np.zeros(192, dtype=np.float32)
    v1[1] = 1.0
    v2 = np.zeros(192, dtype=np.float32)
    v2[2] = 1.0
    v3 = np.zeros(192, dtype=np.float32)
    v3[3] = 1.0

    vdb.insert_voiceprint("unknown_1", "Unknown 1", "2015_2026", "unknown_speaker", "a.mp3", 10.0, 20.0, v1)
    vdb.insert_voiceprint("unknown_2", "Unknown 2", "2015_2026", "unknown_speaker", "b.mp3", 10.0, 20.0, v2)
    vdb.insert_voiceprint("unknown_3", "Unknown 3", "2015_2026", "unknown_speaker", "c.mp3", 10.0, 20.0, v3)

    tdb.save_episode(
        {"id": "pb1", "title": "Retreat Q&A", "primary_teacher": "ajahn_brahm", "primary_display": "Ajahn Brahm", "upload_date": "20250401"},
        [
            {"start": 0.0, "end": 10.0, "speaker": "unknown_1", "speaker_display": "Unknown 1", "role": "unknown_speaker", "text": "Hello, my name is Venerable Anupama."},
            {"start": 10.0, "end": 20.0, "speaker": "unknown_2", "speaker_display": "Unknown 2", "role": "unknown_speaker", "text": "My name is Venerable Jotika."},
            {"start": 20.0, "end": 30.0, "speaker": "unknown_2", "speaker_display": "Unknown 2", "role": "unknown_speaker", "text": "My name is Venerable Drolka."},
            {"start": 30.0, "end": 40.0, "speaker": "unknown_3", "speaker_display": "Unknown 3", "role": "unknown_speaker", "text": "My name is Sue."},
        ],
        duration_sec=40.0,
        year="2025",
        filename_stem="pb1",
    )

    scan = tdb.get_unknown_speaker_self_identifications(read_only=True)
    assert "unknown_1" in scan["by_slug"]
    assert scan["by_slug"]["unknown_1"][0]["display_name"] == "Venerable Anupama"
    # unknown_2 has 2 conflicting names -> ambiguous
    assert len({h["target_slug"] for h in scan["by_slug"]["unknown_2"]}) == 2
    # unknown_3 is single-word low-confidence hint
    assert scan["by_slug"]["unknown_3"][0]["confidence"] < 0.70


def test_cli_auto_identify_masks_lay_speakers_and_stores_real_name_privately(tmp_path, capsys):
    from deeper_dhamma.cli import main
    from deeper_dhamma.storage import TranscriptDatabase
    from deeper_dhamma.voiceprints import VoiceprintDatabase

    tdb = TranscriptDatabase(tmp_path / "tr.db", tmp_path / "pipe.db")
    vdb = VoiceprintDatabase(tmp_path / "vp.db")

    for idx in (1, 2, 3):
        vec = np.zeros(192, dtype=np.float32)
        vec[idx] = 1.0
        vdb.insert_voiceprint(
            f"unknown_{idx}", f"Unknown {idx}", "2015_2026", "unknown_speaker", f"t{idx}.mp3", 1.0, 10.0, vec
        )

    tdb.save_episode(
        {"id": "pb_priv", "title": "Retreat Q&A", "primary_teacher": "ajahn_brahm", "primary_display": "Ajahn Brahm", "upload_date": "20250401"},
        [
            {"start": 0.0, "end": 10.0, "speaker": "unknown_1", "speaker_display": "Unknown 1", "role": "unknown_speaker", "text": "Hello, my name is Venerable Anupama."},
            {"start": 10.0, "end": 20.0, "speaker": "unknown_2", "speaker_display": "Unknown 2", "role": "unknown_speaker", "text": "Hellow, my name is Sven Oestring."},
            {"start": 20.0, "end": 30.0, "speaker": "unknown_3", "speaker_display": "Unknown 3", "role": "unknown_speaker", "text": "My name is Sven Oestring again."},
        ],
        duration_sec=30.0,
        year="2025",
        filename_stem="pb_priv",
    )

    with patch("deeper_dhamma.cli.TranscriptDatabase", return_value=tdb), \
         patch("deeper_dhamma.voiceprints.VoiceprintDatabase", return_value=vdb):
        main(["voiceprints", "--auto-identify", "--dry-run"])
        dry_out = capsys.readouterr().out
        assert "venerable_anupama" in dry_out
        assert "lay_speaker_1" in dry_out
        assert "private: 'Sven Oestring'" in dry_out
        # Dry run must not mutate DBs
        assert tdb.pipeline_db.list_identified_lay_speakers() == []

        main(["voiceprints", "--auto-identify", "--run"])
        run_out = capsys.readouterr().out
        assert "Applied 3 speaker identification(s)" in run_out

    ep = tdb.get_episode("pb_priv")
    assert ep is not None
    # Monastic speaker uses real public name; lay speaker uses privacy-masked Lay Speaker 1 (merged unknown_2 + unknown_3)
    assert ep["segments"][0]["speaker_slug"] == "venerable_anupama"
    assert ep["segments"][0]["speaker_display"] == "Venerable Anupama"
    assert ep["segments"][1]["speaker_slug"] == "lay_speaker_1"
    assert ep["segments"][1]["speaker_display"] == "Lay Speaker 1"
    assert ep["segments"][2]["speaker_slug"] == "lay_speaker_1"
    assert ep["segments"][2]["speaker_display"] == "Lay Speaker 1"

    # Public dhamma_transcripts.db teachers table must NOT contain the lay person's real name
    with tdb._get_connection() as conn:
        t_names = [r[0] for r in conn.execute("SELECT display_name FROM teachers;").fetchall()]
        assert "Sven Oestring" not in t_names
        lay_row = conn.execute("SELECT default_role, color FROM teachers WHERE slug = 'lay_speaker_1';").fetchone()
        assert lay_row["default_role"] == "lay_questioner"
        assert lay_row["color"] == "#94a3b8"

    # Private real name is preserved in pipeline_state.db
    priv_rows = tdb.pipeline_db.list_identified_lay_speakers()
    assert len(priv_rows) == 1
    assert priv_rows[0]["lay_slug"] == "lay_speaker_1"
    assert priv_rows[0]["real_name"] == "Sven Oestring"
    assert priv_rows[0]["source_unknown_slug"] == "unknown_2"

    # Voiceprints gallery updated cleanly without leaving unknown_1..3
    assert vdb.list_unknown_speakers() == []
    vp_slugs = {g["teacher_slug"]: g for g in vdb.load_gallery()}
    assert "venerable_anupama" in vp_slugs
    assert "lay_speaker_1" in vp_slugs
    assert vp_slugs["lay_speaker_1"]["display_name"] == "Lay Speaker 1"


def test_cli_auto_identify_skips_broad_hub_clusters(tmp_path, capsys):
    from deeper_dhamma.cli import main
    from deeper_dhamma.storage import TranscriptDatabase
    from deeper_dhamma.voiceprints import VoiceprintDatabase

    tdb = TranscriptDatabase(tmp_path / "tr.db", tmp_path / "pipe.db")
    vdb = VoiceprintDatabase(tmp_path / "vp.db")
    vec = np.ones(192, dtype=np.float32)
    vec /= np.linalg.norm(vec)
    vdb.insert_voiceprint("unknown_20", "Unknown 20", "2015_2026", "unknown_speaker", "hub.mp3", 1.0, 10.0, vec)

    for i in range(16):
        txt = "My name is Daijaku Kinst." if i == 0 else "Unrelated talk segment."
        tdb.save_episode(
            {"id": f"pb_hub_{i}", "title": f"Talk {i}", "primary_teacher": "ajahn_brahm", "primary_display": "Ajahn Brahm", "upload_date": "20200101"},
            [{"start": 0.0, "end": 5.0, "speaker": "unknown_20", "speaker_display": "Unknown 20", "role": "unknown_speaker", "text": txt}],
            duration_sec=5.0,
            year="2020",
            filename_stem=f"pb_hub_{i}",
        )

    with patch("deeper_dhamma.cli.TranscriptDatabase", return_value=tdb), \
         patch("deeper_dhamma.voiceprints.VoiceprintDatabase", return_value=vdb):
        main(["voiceprints", "--auto-identify", "--run"])
        out = capsys.readouterr().out
        assert "Broad hubs (skipped): 1" in out
        assert "Applied 0 speaker identification(s)" in out
        assert len(vdb.list_unknown_speakers()) == 1


def test_bootstrap_voiceprints_rejects_intro_speech_and_cross_teacher_collision(tmp_path):
    from deeper_dhamma.voiceprints import VoiceprintDatabase, bootstrap_voiceprints

    arch_dir = tmp_path / "dd" / "2024" / "standalone"
    arch_dir.mkdir(parents=True)
    host_f1 = arch_dir / "2024-01-01_talk_1_dennis_sheppard.mp3"
    host_f2 = arch_dir / "2024-01-02_talk_2_dennis_sheppard.mp3"
    guest_f = arch_dir / "2024-02-01_guest_talk_kathryn_yew.mp3"
    for fp in (host_f1, host_f2, guest_f):
        fp.write_bytes(b"audio")

    # 180s on guest_f has MC Dennis Sheppard (amp 0.2), while >=240s & mid-talk 600s has Kathryn Yew (amp 0.4)
    host_wave = torch.ones((1, 12 * 16000), dtype=torch.float32) * 0.2
    guest_wave = torch.ones((1, 12 * 16000), dtype=torch.float32) * 0.4

    def _fake_load(audio_f, start_sec=0.0, end_sec=12.0):
        name = Path(audio_f).name
        if name == guest_f.name and abs(float(start_sec) - 180.0) < 1.0:
            return host_wave, 16000
        if name == guest_f.name:
            return guest_wave, 16000
        return host_wave, 16000

    v_host = np.zeros(192, dtype=np.float32)
    v_host[0] = 1.0
    v_guest = np.zeros(192, dtype=np.float32)
    v_guest[1] = 1.0

    fake_enc = MagicMock()
    fake_enc.encode_waveform.side_effect = (
        lambda w: v_guest if float(torch.mean(torch.abs(w)).item()) > 0.3 else v_host
    )

    vp_path = tmp_path / "vp_guard.db"
    with patch("deeper_dhamma.voiceprints.get_audio_info", return_value={"duration": 1200.0}), \
         patch("deeper_dhamma.voiceprints.load_audio_segment", side_effect=_fake_load), \
         patch("faster_whisper.vad.get_speech_timestamps", return_value=[]):
        added = bootstrap_voiceprints(
            archive_dir=arch_dir.parent.parent,
            db_path=vp_path,
            samples_per_teacher_era=2,
            sample_duration_sec=12.0,
            clear_existing=True,
            encoder=fake_enc,
            vad_trim=True,
            min_samples_rare_teacher=1,
            min_clip_purity=0.40,
            cross_teacher_threshold=0.60,
        )

    assert added == 3
    vdb = VoiceprintDatabase(vp_path)
    with vdb.connection() as conn:
        ky_rows = conn.execute(
            "SELECT start_sec FROM voiceprints WHERE teacher_slug = 'kathryn_yew';"
        ).fetchall()
    # Intro clip @180s (host Dennis Sheppard) was rejected; @240s (Kathryn Yew) was selected instead
    assert [float(r["start_sec"]) for r in ky_rows] == [240.0]


def test_select_best_clip_rejects_low_energy_room_hum(tmp_path):
    from deeper_dhamma.voiceprints import VoiceprintDatabase, bootstrap_voiceprints

    arch_dir = tmp_path / "dd" / "2024" / "standalone"
    arch_dir.mkdir(parents=True)
    quiet_f = arch_dir / "2024-01-01_quiet_ajahn_brahm.mp3"
    quiet_f.write_bytes(b"quiet")

    hum = torch.randn((1, 16000 * 15), dtype=torch.float32) * 0.004
    fake_enc = MagicMock()
    fake_enc.encode_waveform.return_value = np.ones(192, dtype=np.float32)

    with patch("deeper_dhamma.voiceprints.get_audio_info", return_value={"duration": 1000.0}), \
         patch("deeper_dhamma.voiceprints.load_audio_segment", return_value=(hum, 16000)), \
         patch("faster_whisper.vad.get_speech_timestamps", return_value=[]):
        added = bootstrap_voiceprints(
            archive_dir=arch_dir.parent.parent,
            db_path=tmp_path / "vp_hum.db",
            clear_existing=True,
            encoder=fake_enc,
            vad_trim=True,
        )
    assert added == 0
