"""
Unit tests for finer diarization gap detection, sliding-window ECAPA clustering,
and post-hoc `main.py diarize` refinement.
"""

from pathlib import Path
import json
from unittest.mock import MagicMock, patch
import numpy as np
import torch

from deeper_dhamma.aligner import SpeakerAligner, compute_aligned_speaker_shares
from deeper_dhamma.diarize_refine import (
    DIARIZE_REFINE_VERSION,
    detect_diarization_gaps,
    run_finer_diarization,
)
from deeper_dhamma.storage import TranscriptDatabase
from deeper_dhamma.voiceprints import VoiceprintDatabase


def test_aligner_finer_diarization_enrolls_short_unregistered_and_ignores_tiny_noise(tmp_path):
    vp_db = VoiceprintDatabase(tmp_path / "vp.db")
    v_brahm = np.zeros(192, dtype=np.float32)
    v_brahm[0] = 1.0
    v_guest_a = np.zeros(192, dtype=np.float32)
    v_guest_a[1] = 1.0
    v_noise = np.zeros(192, dtype=np.float32)
    v_noise[2] = 1.0

    vp_db.insert_voiceprint(
        "ajahn_brahm", "Ajahn Brahm", "2015_2026", "monastic_primary", "talk.mp3", 10.0, 22.0, v_brahm
    )

    # 30s synthetic non-silent waveform:
    # 0-10s: primary, 10-25s: guest_a (15s -> 5 x 3s windows -> enrolls unknown_1!), 25-27.5s: tiny 2.5s noise
    wave = torch.ones((1, 30 * 16000), dtype=torch.float32) * 0.1
    wave[:, 10 * 16000 : 25 * 16000] = 0.2
    wave[:, 25 * 16000 : 28 * 16000] = 0.4

    def _encode(wav_tensor):
        amp = float(torch.mean(torch.abs(wav_tensor)).item())
        if amp > 0.3:
            return v_noise
        if amp > 0.15:
            return v_guest_a
        return v_brahm

    fake_enc = MagicMock()
    fake_enc.encode_waveform.side_effect = _encode
    aligner = SpeakerAligner(voiceprint_db=vp_db, encoder=fake_enc)

    segs = [
        {"start": 0.0, "end": 10.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "role": "monastic_primary", "text": "Opening."},
        {"start": 10.0, "end": 25.0, "speaker": "unregistered_speaker", "speaker_display": "Unregistered Speaker", "role": "guest_or_qa", "text": "Audience question lasting fifteen seconds."},
        {"start": 25.0, "end": 27.5, "speaker": "unregistered_speaker", "speaker_display": "Unregistered Speaker", "role": "guest_or_qa", "text": "Short cough."},
    ]

    out, stats = aligner.diarize_unregistered_segments(
        audio_file="qa_talk.mp3",
        segments=segs,
        era="2015_2026",
        waveform_16k=wave,
        sample_rate=16000,
    )

    assert stats["detected"] is True
    assert stats["enrolled_unknowns"] == ["unknown_1"]
    assert stats["resolved_turns"] == 1
    assert out[1]["speaker"] == "unknown_1"
    assert out[1]["speaker_display"] == "Unknown 1"
    assert out[1]["role"] == "unknown_speaker"
    # Tiny 2.5s single-window snippet must stay unregistered_speaker (not pollute voiceprints.db)
    assert out[2]["speaker"] == "unregistered_speaker"
    assert [u["slug"] for u in vp_db.list_unknown_speakers()] == ["unknown_1"]


def test_detect_and_run_finer_diarization_end_to_end(tmp_path):
    t_path = tmp_path / "transcripts.db"
    p_path = tmp_path / "pipeline.db"
    v_path = tmp_path / "voiceprints.db"
    arch_dir = tmp_path / "archive"
    talk_dir = arch_dir / "2019" / "standalone"
    talk_dir.mkdir(parents=True)
    audio_file = talk_dir / "2019-06-21_qa_talk.mp3"
    audio_file.write_bytes(b"fake-mp3")

    tdb = TranscriptDatabase(db_path=t_path, pipeline_db_path=p_path)
    vp_db = VoiceprintDatabase(db_path=v_path)

    v_nitho = np.zeros(192, dtype=np.float32)
    v_nitho[0] = 1.0
    v_qa = np.zeros(192, dtype=np.float32)
    v_qa[5] = 1.0
    vp_db.insert_voiceprint(
        "venerable_nitho", "Venerable Nitho", "2015_2026", "monastic_primary", audio_file.name, 1.0, 10.0, v_nitho
    )

    tdb.save_episode(
        episode_metadata={
            "id": "pb_qa1",
            "title": "Sevenfold Path Q&A | Venerable Nitho",
            "primary_teacher": "venerable_nitho",
            "primary_display": "Venerable Nitho",
            "upload_date": "20190621",
            "is_multi_speaker": True,
            "speaker_shares": {"venerable_nitho": 0.7, "unregistered_speaker_15": 0.3},
            "filepath": str(audio_file),
        },
        attributed_segments=[
            {"start": 0.0, "end": 20.0, "speaker": "venerable_nitho", "speaker_display": "Venerable Nitho", "text": "Welcome."},
            {"start": 20.0, "end": 35.0, "speaker": "unregistered_speaker", "speaker_display": "Unregistered Speaker", "text": "Long audience question about meditation at work."},
            {"start": 35.0, "end": 45.0, "speaker": "venerable_nitho", "speaker_display": "Venerable Nitho", "text": "Thank you."},
        ],
        duration_sec=45.0,
        year="2019",
        filename_stem=audio_file.stem,
    )

    # Dry run must detect the gap without mutating DBs
    dry = run_finer_diarization(
        transcripts_db_path=t_path,
        pipeline_db_path=p_path,
        voiceprints_db_path=v_path,
        archive_dir=arch_dir,
        dry_run=True,
    )
    assert dry["episodes_flagged"] == 1
    assert dry["candidates"][0]["id"] == "pb_qa1"
    assert dry["candidates"][0]["unreg_sec"] == 15.0
    assert vp_db.list_unknown_speakers() == []

    # Live run with mocked audio loader + encoder
    wave = torch.ones((1, 45 * 16000), dtype=torch.float32) * 0.1
    wave[:, 20 * 16000 : 35 * 16000] = 0.25

    fake_enc = MagicMock()
    fake_enc.encode_waveform.side_effect = (
        lambda w: v_qa if float(torch.mean(torch.abs(w)).item()) > 0.18 else v_nitho
    )

    with patch("deeper_dhamma.diarize_refine.load_audio_segment", return_value=(wave, 16000)):
        res = run_finer_diarization(
            transcripts_db_path=t_path,
            pipeline_db_path=p_path,
            voiceprints_db_path=v_path,
            archive_dir=arch_dir,
            dry_run=False,
            encoder=fake_enc,
            voiceprint_db=vp_db,
        )

    assert res["episodes_updated"] == 1
    assert res["turns_resolved"] == 1
    assert res["enrolled_unknowns"] == ["unknown_1"]

    ep = tdb.get_episode("pb_qa1")
    assert ep is not None
    assert ep["transcript_version"] == 2
    assert ep["segments"][1]["speaker_slug"] == "unknown_1"
    assert ep["segments"][1]["speaker_display"] == "Unknown 1"
    assert "unknown_1" in ep["speaker_shares"]
    assert "unregistered_speaker_15" not in ep["speaker_shares"]

    # Provenance stamp prevents re-scanning unless force=True
    rescan = detect_diarization_gaps(transcripts_db_path=t_path, pipeline_db_path=p_path)
    assert rescan["episodes"] == []
    rescan_forced = detect_diarization_gaps(transcripts_db_path=t_path, pipeline_db_path=p_path, force=True)
    assert len(rescan_forced["episodes"]) == 0  # resolved -> no longer has unregistered_speaker turns

    shares = compute_aligned_speaker_shares(ep["segments"])
    assert abs(sum(shares.values()) - 1.0) < 0.02


def test_cli_diarize_requires_action_flag(capsys):
    from deeper_dhamma.cli import main
    import pytest
    import sys

    with patch.object(sys, "argv", ["main.py", "diarize"]):
        with pytest.raises(SystemExit) as exc:
            main()
        assert exc.value.code == 0
    captured = capsys.readouterr()
    assert "--run" in captured.out
    assert "--dry-run" in captured.out

    with patch.object(sys, "argv", ["main.py", "diarize", "--year", "2019"]):
        main()
    captured2 = capsys.readouterr()
    assert "--run" in captured2.out
    assert "--dry-run" in captured2.out


def test_diarize_progress_reporter_tty_and_non_tty():
    import io
    from deeper_dhamma.cli import _DiarizeProgressReporter

    buf = io.StringIO()
    rep = _DiarizeProgressReporter(file=buf)
    rep({"stage": "init", "episodes_total": 2})
    rep({"stage": "episode_start", "episodes_done": 0, "episodes_total": 2, "episodes_updated": 0, "turns_resolved": 0, "enrolled_count": 0, "episode_id": "pb1"})
    rep({"stage": "episode_done", "episodes_done": 1, "episodes_total": 2, "episodes_updated": 1, "turns_resolved": 3, "enrolled_count": 1, "episode_id": "pb1"})
    rep({"stage": "episode_done", "episodes_done": 2, "episodes_total": 2, "episodes_updated": 2, "turns_resolved": 5, "enrolled_count": 2, "episode_id": "pb2"})

    out = buf.getvalue()
    assert "Queued episodes: 2" in out
    assert "50.0%" in out
    assert "100.0%" in out
    assert "+unk:2" in out or "+unk: 2" in out
