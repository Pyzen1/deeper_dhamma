"""
Unit and integration tests for ASR provenance tracking and surgical archive refinement (`deeper_dhamma.refine`).
"""

from io import StringIO
import logging
from pathlib import Path
from unittest.mock import MagicMock, patch
import pytest
import torch

from deeper_dhamma.cli import _RefineProgressReporter, main
from deeper_dhamma.postprocess import extract_vbr_trailer, pack_words_blob
from deeper_dhamma.refine import SURGICAL_REFINE_VERSION, refine_archive_episodes
from deeper_dhamma.storage import PipelineStateDatabase, TranscriptDatabase


def test_pipeline_state_asr_provenance_roundtrip(tmp_path):
    """Verifies idempotent schema migration and provenance read/write in pipeline_state.db."""
    pdb = PipelineStateDatabase(db_path=tmp_path / "pipeline_state.db")
    assert pdb.get_asr_provenance("pb_missing") is None

    pdb.set_asr_provenance(
        "pb12345",
        "turbo|persistent+title|refine_v1",
        metadata={"model_size": "turbo", "flagged_spans": 2},
    )
    got = pdb.get_asr_provenance("pb12345")
    assert got is not None
    assert got["asr_pipeline_version"] == "turbo|persistent+title|refine_v1"
    assert got["asr_metadata"]["flagged_spans"] == 2


def test_surgical_refine_dry_run_live_vbr_preservation_and_idempotency(tmp_path):
    """
    Verifies:
    1. dry_run=True scans raw_asr without GPU load or DB mutations.
    2. Live refine splices Pass 2 words, preserves VBR1 trailer, bumps version, and stamps provenance.
    3. Re-running without --force skips already-refined episodes via provenance tracking.
    """
    t_db_path = tmp_path / "transcripts.db"
    p_db_path = tmp_path / "pipeline_state.db"
    arch_dir = tmp_path / "archive" / "2018"
    arch_dir.mkdir(parents=True)
    audio_file = arch_dir / "2018-11-23_mn47_vimamsaka_sutta_ajahn_vayama.mp3"
    audio_file.write_bytes(b"ID3" + b"\x00" * 512)

    tdb = TranscriptDatabase(db_path=t_db_path, pipeline_db_path=p_db_path)
    orig_words = [
        {"word": "Look", "start": 0.5, "end": 1.0, "prob": 0.98},
        {"word": " in", "start": 1.05, "end": 1.3, "prob": 0.97},
        {"word": " Tatargata", "start": 1.35, "end": 2.4, "prob": 0.35},
        {"word": " now.", "start": 2.45, "end": 3.0, "prob": 0.96},
    ]
    segs = [
        {
            "start": 0.5,
            "end": 3.0,
            "speaker": "ayya_vayama",
            "speaker_display": "Ayya Vayama",
            "raw_text": "Look in Tatargata now.",
            "text": "Look in Tatargata now.",
            "raw_words": orig_words,
            "words": [dict(w) for w in orig_words],
        }
    ]
    tdb.save_episode(
        episode_metadata={
            "id": "pb10484679",
            "title": "MN47 Vimamsaka Sutta | Ayya Vayama",
            "upload_date": "20181123",
            "primary_teacher": "ayya_vayama",
            "primary_display": "Ayya Vayama",
        },
        attributed_segments=segs,
        duration_sec=10.0,
        year="2018",
        filename_stem=audio_file.stem,
    )
    tdb.pipeline_db.upsert_file_state(
        episode_uid="pb10484679",
        title="MN47 Vimamsaka Sutta | Ayya Vayama",
        filepath=str(audio_file),
        year=2018,
        is_transcribed=1,
    )
    fake_trailer = b"VBR1" + b"\xab\xcd" * 16
    tdb.save_episode_words("pb10484679", pack_words_blob(orig_words, vbr_trailer=fake_trailer))

    # 1. Dry-run: must never instantiate Transcriber and must not alter transcript_version
    with patch("deeper_dhamma.refine.Transcriber") as mock_tr_cls:
        dry_summary = refine_archive_episodes(
            transcripts_db_path=t_db_path,
            pipeline_db_path=p_db_path,
            archive_dir=tmp_path / "archive",
            sutta_only=True,
            dry_run=True,
        )
        mock_tr_cls.assert_not_called()
        assert dry_summary["episodes_scanned"] == 1
        assert dry_summary["episodes_with_suspects"] == 1
        assert dry_summary["total_windows_flagged"] == 1
        assert tdb.get_episode("pb10484679")["transcript_version"] == 1

    # 2. Live refinement: splices "Tathagata", bumps v1 -> v2, keeps VBR1 trailer, sets provenance
    mock_tr = MagicMock()
    mock_tr.transcribe.return_value = [
        {
            "start": 0.4,
            "end": 2.9,
            "text": "Look in Tathagata now.",
            "words": [
                {"word": " Look", "start": 0.4, "end": 0.9, "prob": 0.98},
                {"word": " in", "start": 0.95, "end": 1.2, "prob": 0.98},
                {"word": " Tathagata", "start": 1.25, "end": 2.3, "prob": 0.94},
                {"word": " now.", "start": 2.35, "end": 2.9, "prob": 0.97},
            ],
        }
    ]
    with (
        patch("deeper_dhamma.refine.Transcriber", return_value=mock_tr) as mock_tr_cls,
        patch(
            "deeper_dhamma.refine.load_audio_segment",
            return_value=(torch.ones((1, 16000 * 4), dtype=torch.float32) * 0.05, 16000),
        ),
    ):
        live_summary = refine_archive_episodes(
            transcripts_db_path=t_db_path,
            pipeline_db_path=p_db_path,
            archive_dir=tmp_path / "archive",
            sutta_only=True,
            dry_run=False,
            device="cpu",
        )
        mock_tr_cls.assert_called_once()
        assert live_summary["episodes_updated"] == 1
        assert live_summary["total_windows_replaced"] == 1

    ep_after = tdb.get_episode("pb10484679")
    assert ep_after["transcript_version"] == 2
    assert "Tathagata" in ep_after["segments"][0]["text"]
    assert extract_vbr_trailer(tdb.get_episode_words("pb10484679")) == fake_trailer
    prov = tdb.pipeline_db.get_asr_provenance("pb10484679")
    assert prov is not None and prov["asr_pipeline_version"] == SURGICAL_REFINE_VERSION

    # 3. Idempotency: second run without --force skips already-refined episode
    with patch("deeper_dhamma.refine.Transcriber") as mock_tr_cls:
        second = refine_archive_episodes(
            transcripts_db_path=t_db_path,
            pipeline_db_path=p_db_path,
            archive_dir=tmp_path / "archive",
            dry_run=False,
        )
        mock_tr_cls.assert_not_called()
        assert second["episodes_scanned"] == 0


def test_cli_refine_explicit_run_and_dispatch():
    """Verifies One Obvious Way on `refine`: help without --run, clean dispatch with --run."""
    with patch("sys.stdout", new_callable=StringIO) as mock_out:
        with pytest.raises(SystemExit) as exc:
            main(["refine"])
        assert exc.value.code == 0
        assert "refine" in mock_out.getvalue().lower()

    with patch("deeper_dhamma.refine.refine_archive_episodes") as mock_ref, \
         patch("sys.stdout", new_callable=StringIO) as mock_out:
        main(["refine", "--dry-run"])  # missing --run must print help, not execute
        mock_ref.assert_not_called()
        assert "--run" in mock_out.getvalue()

    with patch("deeper_dhamma.refine.refine_archive_episodes", return_value={
        "target_version": SURGICAL_REFINE_VERSION,
        "episodes_scanned": 2,
        "episodes_with_suspects": 1,
        "episodes_updated": 0,
        "episodes_skipped_missing_audio": 0,
        "total_windows_flagged": 3,
        "total_windows_replaced": 0,
        "total_flagged_sec": 30.0,
        "total_audio_sec": 3600.0,
        "flagged_pct": 0.83,
        "estimated_gpu_minutes": 0.0,
        "elapsed_sec": 0.1,
        "details": [],
    }) as mock_ref:
        main(["refine", "--run", "--dry-run", "--sutta-only", "--limit", "5"])
        mock_ref.assert_called_once()
        kw = mock_ref.call_args.kwargs
        assert kw["dry_run"] is True
        assert kw["sutta_only"] is True
        assert kw["limit"] == 5


def _seed_single_suspect_episode(tmp_path):
    t_db_path = tmp_path / "transcripts.db"
    p_db_path = tmp_path / "pipeline_state.db"
    arch_dir = tmp_path / "archive" / "2018"
    arch_dir.mkdir(parents=True, exist_ok=True)
    audio_file = arch_dir / "2018-11-23_mn47_vimamsaka_sutta_ajahn_vayama.mp3"
    audio_file.write_bytes(b"ID3" + b"\x00" * 512)

    tdb = TranscriptDatabase(db_path=t_db_path, pipeline_db_path=p_db_path)
    orig_words = [
        {"word": "Look", "start": 0.5, "end": 1.0, "prob": 0.98},
        {"word": " in", "start": 1.05, "end": 1.3, "prob": 0.97},
        {"word": " Tatargata", "start": 1.35, "end": 2.4, "prob": 0.35},
        {"word": " now.", "start": 2.45, "end": 3.0, "prob": 0.96},
    ]
    segs = [
        {
            "start": 0.5,
            "end": 3.0,
            "speaker": "ayya_vayama",
            "speaker_display": "Ayya Vayama",
            "raw_text": "Look in Tatargata now.",
            "text": "Look in Tatargata now.",
            "raw_words": orig_words,
            "words": [dict(w) for w in orig_words],
        }
    ]
    tdb.save_episode(
        episode_metadata={
            "id": "pb10484679",
            "title": "MN47 Vimamsaka Sutta | Ayya Vayama",
            "upload_date": "20181123",
            "primary_teacher": "ayya_vayama",
            "primary_display": "Ayya Vayama",
        },
        attributed_segments=segs,
        duration_sec=120.0,
        year="2018",
        filename_stem=audio_file.stem,
    )
    tdb.pipeline_db.upsert_file_state(
        episode_uid="pb10484679",
        title="MN47 Vimamsaka Sutta | Ayya Vayama",
        filepath=str(audio_file),
        year=2018,
        is_transcribed=1,
    )
    return t_db_path, p_db_path, tmp_path / "archive"


def test_refine_events_audio_info_and_faster_whisper_log_suppression(tmp_path):
    """
    Verifies event_callback emits init/episode_start/window/episode_done,
    passes cached info={"duration": ...} to load_audio_segment,
    and suppresses + restores faster_whisper logger level even on KeyboardInterrupt.
    """
    t_db_path, p_db_path, arch_dir = _seed_single_suspect_episode(tmp_path)
    fw_logger = logging.getLogger("faster_whisper")
    prev_level = fw_logger.level
    fw_logger.setLevel(logging.INFO)

    seen_levels_during_decode = []
    seen_infos = []
    events = []

    mock_tr = MagicMock()

    def _fake_transcribe(*args, **kwargs):
        seen_levels_during_decode.append(fw_logger.level)
        return [
            {
                "start": 0.4,
                "end": 2.9,
                "text": "Look in Tathagata now.",
                "words": [
                    {"word": " Look", "start": 0.4, "end": 0.9, "prob": 0.98},
                    {"word": " in", "start": 0.95, "end": 1.2, "prob": 0.98},
                    {"word": " Tathagata", "start": 1.25, "end": 2.3, "prob": 0.95},
                    {"word": " now.", "start": 2.35, "end": 2.9, "prob": 0.97},
                ],
            }
        ]

    mock_tr.transcribe.side_effect = _fake_transcribe

    def _fake_load(*args, **kwargs):
        seen_infos.append(kwargs.get("info"))
        return torch.ones((1, 16000 * 4), dtype=torch.float32) * 0.05, 16000

    try:
        with (
            patch("deeper_dhamma.refine.Transcriber", return_value=mock_tr),
            patch("deeper_dhamma.refine.load_audio_segment", side_effect=_fake_load),
        ):
            refine_archive_episodes(
                transcripts_db_path=t_db_path,
                pipeline_db_path=p_db_path,
                archive_dir=arch_dir,
                dry_run=False,
                device="cpu",
                event_callback=events.append,
            )

        stages = [e["stage"] for e in events]
        assert stages == ["init", "episode_start", "window", "episode_done"]
        assert events[-1]["episodes_done"] == 1
        assert events[-1]["episodes_total"] == 1
        assert seen_levels_during_decode == [logging.WARNING]
        assert fw_logger.level == logging.INFO
        assert seen_infos == [{"duration": 120.0}]

        # Verify restoration even on KeyboardInterrupt during decode (fresh unrefined episode)
        t_db_2, p_db_2, arch_2 = _seed_single_suspect_episode(tmp_path / "kb_interrupt")
        mock_tr.transcribe.side_effect = KeyboardInterrupt()
        with (
            patch("deeper_dhamma.refine.Transcriber", return_value=mock_tr),
            patch("deeper_dhamma.refine.load_audio_segment", side_effect=_fake_load),
        ):
            with pytest.raises(KeyboardInterrupt):
                refine_archive_episodes(
                    transcripts_db_path=t_db_2,
                    pipeline_db_path=p_db_2,
                    archive_dir=arch_2,
                    dry_run=False,
                    device="cpu",
                )
        assert fw_logger.level == logging.INFO
    finally:
        fw_logger.setLevel(prev_level)


def test_refine_progress_reporter_tty_non_tty_and_interrupt():
    """Verifies TTY carriage-return rendering, non-TTY milestone lines, and Ctrl+C exit 130."""
    class _FakeTTY(StringIO):
        def isatty(self):
            return True

    tty_buf = _FakeTTY()
    tty_rep = _RefineProgressReporter(file=tty_buf)
    tty_rep({"stage": "init", "episodes_total": 10, "dry_run": False})
    tty_rep({
        "stage": "episode_start",
        "dry_run": False,
        "episodes_done": 0,
        "episodes_total": 10,
        "episode_id": "pb100",
        "ep_win_done": 0,
        "ep_win_total": 5,
        "episodes_updated": 0,
        "total_windows_replaced": 0,
    })
    tty_rep({
        "stage": "episode_done",
        "dry_run": False,
        "episodes_done": 10,
        "episodes_total": 10,
        "episode_id": "pb109",
        "ep_win_done": 5,
        "ep_win_total": 5,
        "episodes_updated": 8,
        "total_windows_replaced": 42,
    })
    tty_out = tty_buf.getvalue()
    assert "Queued episodes: 10" in tty_out
    assert "\r" in tty_out
    assert "100.0%" in tty_out

    log_buf = StringIO()
    log_rep = _RefineProgressReporter(file=log_buf)
    log_rep({"stage": "init", "episodes_total": 0, "dry_run": True})
    assert "No pending episodes" in log_buf.getvalue()

    log_buf2 = StringIO()
    log_rep2 = _RefineProgressReporter(file=log_buf2)
    log_rep2({"stage": "init", "episodes_total": 2, "dry_run": False})
    log_rep2({"stage": "window", "dry_run": False, "episodes_done": 0, "episodes_total": 2, "episode_id": "pb1", "ep_win_done": 1, "ep_win_total": 3, "episodes_updated": 0, "total_windows_replaced": 0})
    log_rep2({"stage": "episode_done", "dry_run": False, "episodes_done": 1, "episodes_total": 2, "episode_id": "pb1", "ep_win_done": 3, "ep_win_total": 3, "episodes_updated": 1, "total_windows_replaced": 2})
    assert "\r" not in log_buf2.getvalue()
    assert "pb1" in log_buf2.getvalue()

    with patch("deeper_dhamma.refine.refine_archive_episodes", side_effect=KeyboardInterrupt()), \
         patch("sys.stdout", new_callable=StringIO) as mock_out:
        with pytest.raises(SystemExit) as exc:
            main(["refine", "--run", "--residual-only"])
        assert exc.value.code == 130
        out_txt = mock_out.getvalue()
        assert "cancelled by user" in out_txt.lower()
        assert "resume automatically" in out_txt.lower()


def test_surgical_refine_per_window_cached_audio_info_and_accounting(tmp_path):
    """Verifies per-window seeking passes cached info={"duration": ...} and preserves flagged >= replaced."""
    t_db_path = tmp_path / "transcripts.db"
    p_db_path = tmp_path / "pipeline_state.db"
    arch_dir = tmp_path / "archive" / "2018"
    arch_dir.mkdir(parents=True, exist_ok=True)
    audio_file = arch_dir / "2018-11-23_mn47_vimamsaka_sutta_ajahn_vayama.mp3"
    audio_file.write_bytes(b"ID3" + b"\x00" * 512)

    tdb = TranscriptDatabase(db_path=t_db_path, pipeline_db_path=p_db_path)
    w0 = [
        {"word": "Look", "start": 0.5, "end": 1.0, "prob": 0.98},
        {"word": " Tatargata", "start": 1.1, "end": 2.1, "prob": 0.35},
        {"word": " now.", "start": 2.2, "end": 2.8, "prob": 0.97},
    ]
    w1 = [
        {"word": "And", "start": 5.0, "end": 5.3, "prob": 0.98},
        {"word": " dhatargata", "start": 5.4, "end": 6.4, "prob": 0.32},
        {"word": " spoke.", "start": 6.5, "end": 7.2, "prob": 0.97},
    ]
    segs = [
        {
            "start": 0.5,
            "end": 2.8,
            "speaker": "ayya_vayama",
            "speaker_display": "Ayya Vayama",
            "raw_text": "Look Tatargata now.",
            "text": "Look Tatargata now.",
            "raw_words": w0,
            "words": [dict(w) for w in w0],
        },
        {
            "start": 5.0,
            "end": 7.2,
            "speaker": "ayya_vayama",
            "speaker_display": "Ayya Vayama",
            "raw_text": "And dhatargata spoke.",
            "text": "And dhatargata spoke.",
            "raw_words": w1,
            "words": [dict(w) for w in w1],
        },
    ]
    tdb.save_episode(
        episode_metadata={
            "id": "pb999001",
            "title": "MN47 Vimamsaka Sutta | Ayya Vayama",
            "upload_date": "20181123",
            "primary_teacher": "ayya_vayama",
            "primary_display": "Ayya Vayama",
        },
        attributed_segments=segs,
        duration_sec=10.0,
        year="2018",
        filename_stem=audio_file.stem,
    )
    tdb.pipeline_db.upsert_file_state(
        episode_uid="pb999001",
        title="MN47 Vimamsaka Sutta | Ayya Vayama",
        filepath=str(audio_file),
        year=2018,
        is_transcribed=1,
    )

    mock_tr = MagicMock()
    mock_tr.transcribe.side_effect = [
        [
            {
                "start": 0.4,
                "end": 2.7,
                "text": "Look Tathagata now.",
                "words": [
                    {"word": " Look", "start": 0.4, "end": 0.9, "prob": 0.98},
                    {"word": " Tathagata", "start": 1.0, "end": 2.0, "prob": 0.95},
                    {"word": " now.", "start": 2.1, "end": 2.7, "prob": 0.97},
                ],
            }
        ],
        [
            {
                "start": 0.0,
                "end": 2.2,
                "text": "And Tathagata spoke.",
                "words": [
                    {"word": " And", "start": 0.0, "end": 0.3, "prob": 0.98},
                    {"word": " Tathagata", "start": 0.4, "end": 1.4, "prob": 0.95},
                    {"word": " spoke.", "start": 1.5, "end": 2.2, "prob": 0.97},
                ],
            }
        ],
    ]

    with (
        patch("deeper_dhamma.refine.Transcriber", return_value=mock_tr),
        patch(
            "deeper_dhamma.refine.load_audio_segment",
            return_value=(torch.ones((1, 16000 * 4), dtype=torch.float32) * 0.05, 16000),
        ) as mock_load,
    ):
        summary = refine_archive_episodes(
            transcripts_db_path=t_db_path,
            pipeline_db_path=p_db_path,
            archive_dir=tmp_path / "archive",
            dry_run=False,
            device="cpu",
        )

    assert mock_load.call_count == 2
    assert all(c.kwargs.get("info") == {"duration": 10.0} for c in mock_load.call_args_list)
    assert all(c.kwargs.get("end_sec") is not None for c in mock_load.call_args_list)
    assert mock_tr.transcribe.call_count == 2
    assert summary["episodes_updated"] == 1
    assert summary["total_windows_replaced"] == 2
    assert summary["total_windows_replaced"] <= summary["total_windows_flagged"]


def test_surgical_refine_rejects_prompt_leak_and_hallucination(tmp_path):
    """Verifies hardened Pass 2 validation rejects prompt leakage and YouTube hallucinations in refine_archive_episodes."""
    t_db_path = tmp_path / "transcripts.db"
    p_db_path = tmp_path / "pipeline_state.db"
    arch_dir = tmp_path / "archive" / "2018"
    arch_dir.mkdir(parents=True, exist_ok=True)
    audio_file = arch_dir / "2018-11-23_mn47_vimamsaka_sutta_ajahn_vayama.mp3"
    audio_file.write_bytes(b"ID3" + b"\x00" * 512)

    tdb = TranscriptDatabase(db_path=t_db_path, pipeline_db_path=p_db_path)
    w0 = [
        {"word": "Look", "start": 0.5, "end": 1.0, "prob": 0.98},
        {"word": " in", "start": 1.05, "end": 1.3, "prob": 0.97},
        {"word": " Tatargata", "start": 1.35, "end": 2.4, "prob": 0.35},
        {"word": " now.", "start": 2.45, "end": 3.0, "prob": 0.96},
    ]
    w1 = [
        {"word": "And", "start": 5.0, "end": 5.3, "prob": 0.98},
        {"word": " dhatargata", "start": 5.35, "end": 6.4, "prob": 0.32},
        {"word": " spoke.", "start": 6.45, "end": 7.0, "prob": 0.96},
    ]
    segs = [
        {
            "start": 0.5,
            "end": 3.0,
            "speaker": "ayya_vayama",
            "speaker_display": "Ayya Vayama",
            "raw_text": "Look in Tatargata now.",
            "text": "Look in Tatargata now.",
            "raw_words": w0,
            "words": [dict(w) for w in w0],
        },
        {
            "start": 5.0,
            "end": 7.0,
            "speaker": "ayya_vayama",
            "speaker_display": "Ayya Vayama",
            "raw_text": "And dhatargata spoke.",
            "text": "And dhatargata spoke.",
            "raw_words": w1,
            "words": [dict(w) for w in w1],
        },
    ]
    tdb.save_episode(
        episode_metadata={
            "id": "pb999002",
            "title": "MN47 Vimamsaka Sutta | Ayya Vayama",
            "upload_date": "20181123",
            "primary_teacher": "ayya_vayama",
            "primary_display": "Ayya Vayama",
        },
        attributed_segments=segs,
        duration_sec=10.0,
        year="2018",
        filename_stem=audio_file.stem,
    )
    tdb.pipeline_db.upsert_file_state(
        episode_uid="pb999002",
        title="MN47 Vimamsaka Sutta | Ayya Vayama",
        filepath=str(audio_file),
        year=2018,
        is_transcribed=1,
    )

    mock_tr = MagicMock()

    def _bad_pass2(slice_np, prompt=None, **kwargs):
        if len(mock_tr.transcribe.call_args_list) == 1:
            # First window: prompt-glossary dump using terms from `prompt`
            leaked_terms = [t.strip() for t in (prompt or "").split(",") if t.strip()][:6]
            text = ", ".join(leaked_terms)
            words = [
                {"word": (f" {t}" if i > 0 else t), "start": 0.4 + i * 0.3, "end": 0.65 + i * 0.3, "prob": 0.9}
                for i, t in enumerate(text.split())
            ]
            return [{"start": 0.4, "end": 2.6, "text": text, "words": words}]
        # Second window: YouTube outro hallucination
        txt = "Thank you for watching this video."
        words = [
            {"word": (f" {t}" if i > 0 else t), "start": 0.1 + i * 0.3, "end": 0.35 + i * 0.3, "prob": 0.9}
            for i, t in enumerate(txt.split())
        ]
        return [{"start": 0.1, "end": 2.0, "text": txt, "words": words}]

    mock_tr.transcribe.side_effect = _bad_pass2

    with (
        patch("deeper_dhamma.refine.Transcriber", return_value=mock_tr),
        patch(
            "deeper_dhamma.refine.load_audio_segment",
            return_value=(torch.ones((1, 16000 * 4), dtype=torch.float32) * 0.05, 16000),
        ),
    ):
        summary = refine_archive_episodes(
            transcripts_db_path=t_db_path,
            pipeline_db_path=p_db_path,
            archive_dir=tmp_path / "archive",
            dry_run=False,
            device="cpu",
        )

    assert summary["episodes_updated"] == 0
    assert summary["total_windows_replaced"] == 0
    assert summary["total_windows_rejected"] == 2
    assert summary["rejection_reasons"] == {"prompt_leakage": 1, "whisper_hallucination": 1}
    prov = tdb.pipeline_db.get_asr_provenance("pb999002")
    assert prov is not None
    assert prov["asr_metadata"]["windows_rejected"] == 2
    assert prov["asr_metadata"]["rejection_reasons"] == {
        "prompt_leakage": 1,
        "whisper_hallucination": 1,
    }
    ep_after = tdb.get_episode("pb999002")
    assert ep_after["transcript_version"] == 1
    assert ep_after["segments"][0]["text"] == "Look in Tatargata now."
    assert ep_after["segments"][1]["text"] == "And dhatargata spoke."

