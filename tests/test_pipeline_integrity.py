"""
Unit Tests for Transcription Pipeline Integrity, Voiceprint Scoring,
Speaker Turn Smoothing, Terminology Editing, and WebVTT Formatting.
"""

from deeper_dhamma.aligner import SpeakerAligner
from deeper_dhamma.benchmark import calculate_token_metrics
from deeper_dhamma.catalog import extract_recording_year, parse_episode_metadata
from deeper_dhamma.storage import format_timestamp_vtt
from deeper_dhamma.terminology import TerminologyEditor
from deeper_dhamma.voiceprints import VoiceprintDatabase


def test_extract_recording_year_backfilled_and_standard():
    """Verify recording year extraction handles trailing DD_MM_YYYY dates without altering parse_episode_metadata stems."""
    fname = "2020_07_10_ajahn_brahm_happiness_expectations_and_self_worth_14_12_2003.mp3"
    assert extract_recording_year(fname, fallback_year=2020) == 2003

    fname_1997 = "2006_09_28_ajahn_brahm_1997_9_day_retreat_day_1_part_1.mp3"
    assert extract_recording_year(fname_1997, fallback_year=2006) == 1997

    fname_normal = "2020_05_01_ajahn_brahm_playful_perceptions.mp3"
    assert extract_recording_year(fname_normal, fallback_year=2020) == 2020

    # Ensure parse_episode_metadata uses the extracted recording date
    year_str, _, stem = parse_episode_metadata(
        "Happiness, Expectations and Self Worth | Ajahn Brahm | 14-12-2003", "20200710"
    )
    assert year_str == "2003"
    assert stem.startswith("2003-12-14_")


def test_terminology_editor_non_destructive_replacements():
    """Ensure context words ('first', 'factors', 'the', 'retreat') are never deleted and word timings stay synced."""
    editor = TerminologyEditor()
    segments = [
        {
            "start": 0.0,
            "end": 10.0,
            "text": "Entering the first ghana in meditation and reviewing the ghana factors with the bright nimiter on a rains retreat.",
            "words": [
                {"word": w, "start": float(i), "end": float(i) + 0.5}
                for i, w in enumerate(
                    "Entering the first ghana in meditation and reviewing the ghana factors with the bright nimiter on a rains retreat.".split()
                )
            ],
        },
        {
            "start": 10.0,
            "end": 15.0,
            "text": "Recitation of the party mocker by a monk practicing anna panasati.",
            "words": [
                {"word": w, "start": 10.0 + float(i), "end": 10.5 + float(i)}
                for i, w in enumerate("Recitation of the party mocker by a monk practicing anna panasati.".split())
            ],
        },
    ]

    edited, changelog = editor.edit_segments(segments)
    text_0 = edited[0]["text"]
    assert "first jhana" in text_0
    assert "jhana factors" in text_0
    assert "bright nimitta" in text_0
    assert len(edited[0]["words"]) == len(text_0.split())

    text_1 = edited[1]["text"]
    assert "patimokkha" in text_1
    assert "anapanasati" in text_1
    # Multi-word misrecognitions ("party mocker" -> "patimokkha", "anna panasati" -> "anapanasati")
    # must synchronize the word timing array length with the token count
    assert len(edited[1]["words"]) == len(text_1.split())
    assert len(changelog) >= 4


def test_terminology_editor_yoniso_manasikara_and_noble_eightfold_path():
    """Verify Yonis Omanis Ikara -> yoniso manasikara and noble, aidful path -> noble eightfold path."""
    editor = TerminologyEditor()
    segments = [
        {
            "start": 0.0,
            "end": 20.0,
            "text": "And Samparjanya requires Yonis Omanis Ikara, otherwise it doesn't work. The real Visuddhimagga is the noble, aidful path. That is wise attention, not Ayonis Omanesikara.",
            "words": [
                {"word": w, "start": float(i), "end": float(i) + 0.5}
                for i, w in enumerate(
                    "And Samparjanya requires Yonis Omanis Ikara, otherwise it doesn't work. The real Visuddhimagga is the noble, aidful path. That is wise attention, not Ayonis Omanesikara.".split()
                )
            ],
        }
    ]

    edited, changelog = editor.edit_segments(segments)
    text = edited[0]["text"]
    assert "yoniso manasikara" in text
    assert "noble eightfold path" in text
    assert "ayoniso manasikara" in text
    assert "sampajanna" in text
    # Word timing count must remain 1:1 with token count
    assert len(edited[0]["words"]) == len(text.split())
    assert len(changelog) >= 4


def test_terminology_editor_ebt_compounds_phonetic_rules():
    """
    Verifies that phonetic phrase rules for authoritative EBT compounds
    (citta-viveka, kaya-viveka, piti-sukha, citta-sankhara) are applied
    by the TerminologyEditor with surrounding context verification,
    maintaining 1:1 token-to-word timing synchronization.
    """
    editor = TerminologyEditor()
    segments = [
        {
            "start": 0.0,
            "end": 15.0,
            "text": "First you develop kaya viveka by going into solitude in the forest, which leads to citta viveka when the mind is still in samadhi.",
            "words": [
                {"word": w, "start": float(i), "end": float(i) + 0.5}
                for i, w in enumerate(
                    "First you develop kaya viveka by going into solitude in the forest, which leads to citta viveka when the mind is still in samadhi.".split()
                )
            ],
        },
        {
            "start": 15.0,
            "end": 30.0,
            "text": "In deep meditation you experience peeti sukha with great bliss, while calming the breath and the chitta sankara.",
            "words": [
                {"word": w, "start": 15.0 + float(i), "end": 15.5 + float(i)}
                for i, w in enumerate(
                    "In deep meditation you experience peeti sukha with great bliss, while calming the breath and the chitta sankara.".split()
                )
            ],
        },
    ]

    edited, changelog = editor.edit_segments(segments)
    text_0 = edited[0]["text"]
    assert "kayaviveka" in text_0
    assert "cittaviveka" in text_0
    assert len(edited[0]["words"]) == len(text_0.split())

    text_1 = edited[1]["text"]
    assert "pitisukha" in text_1
    assert "cittasankhara" in text_1
    assert len(edited[1]["words"]) == len(text_1.split())
    assert len(changelog) >= 4


def test_format_timestamp_vtt_millisecond_carry_over():
    """Verify VTT timestamps never emit .1000 when fractional seconds round up."""
    assert format_timestamp_vtt(10.9996) == "00:00:11.000"
    assert format_timestamp_vtt(59.9999) == "00:01:00.000"
    assert format_timestamp_vtt(3599.9999) == "01:00:00.000"
    assert format_timestamp_vtt(0.0) == "00:00:00.000"


def test_speaker_aligner_smooth_isolated_turns():
    """Verify isolated short speaker blips surrounded by the same speaker are smoothed while long turns remain."""
    segments = [
        {
            "start": 0.0,
            "end": 60.0,
            "speaker": "ajahn_brahm",
            "speaker_display": "Ajahn Brahm",
            "role": "monastic_primary",
            "text": "Opening talk segment.",
        },
        {
            "start": 60.2,
            "end": 62.5,
            "speaker": "unregistered_speaker",
            "speaker_display": "Unregistered Speaker",
            "role": "guest_or_qa",
            "text": "Short laugh blip.",
        },
        {
            "start": 62.8,
            "end": 120.0,
            "speaker": "ajahn_brahm",
            "speaker_display": "Ajahn Brahm",
            "role": "monastic_primary",
            "text": "Continuation of talk.",
        },
        {
            "start": 120.5,
            "end": 167.0,
            "speaker": "unregistered_speaker",
            "speaker_display": "Unregistered Speaker",
            "role": "guest_or_qa",
            "text": "Sustained 46.5s narrator introduction.",
        },
        {
            "start": 167.5,
            "end": 220.0,
            "speaker": "ajahn_brahm",
            "speaker_display": "Ajahn Brahm",
            "role": "monastic_primary",
            "text": "Main talk resumes.",
        },
    ]

    smoothed = SpeakerAligner._smooth_isolated_turns(segments, max_island_dur=4.0)
    # 2.3s island should be absorbed into ajahn_brahm
    assert smoothed[1]["speaker"] == "ajahn_brahm"
    # 46.5s narrator turn should remain unregistered_speaker
    assert smoothed[3]["speaker"] == "unregistered_speaker"


def test_calculate_token_metrics_sequence_wer():
    """Verify sequence-aligned WER detects word order inversions that bag-of-words misses."""
    metrics_identical = calculate_token_metrics("one two three four", "one two three four")
    assert metrics_identical["wer"] == 0.0
    assert metrics_identical["f1"] == 1.0

    # Reversed word order has bag-of-words overlap = 1.0, but true sequence WER > 0
    metrics_reversed = calculate_token_metrics("one two three four", "four three two one")
    assert metrics_reversed["f1"] == 1.0
    assert metrics_reversed["wer"] > 0.5


def test_voiceprint_legacy_slug_resolution():
    """Ensure legacy 'ajahn_sujato' slug resolves to canonical 'bhante_sujato'."""
    vp_db = VoiceprintDatabase()
    embeddings = vp_db.load_gallery()
    slugs = {e["teacher_slug"] for e in embeddings}
    assert "ajahn_sujato" not in slugs
    assert "bhante_sujato" in slugs


def test_transcription_progress_bar_interrupted_reporting():
    """Verify TranscriptionProgressBar reports stopped/aborted rather than false 100% completion when cancelled."""
    import io
    from deeper_dhamma.asr import TranscriptionProgressBar

    buf = io.StringIO()
    pbar = TranscriptionProgressBar(total_sec=4000.0, file=buf)
    pbar.update(current_sec=30.0, text="Interrupted early snippet")
    pbar.close(completed=False)

    output = buf.getvalue()
    assert "aborted" in output or "stopped" in output
    assert "100.0%" not in output
    assert "[✓]" not in output

    # Clean completion test
    buf_clean = io.StringIO()
    pbar_clean = TranscriptionProgressBar(total_sec=100.0, file=buf_clean)
    pbar_clean.update(current_sec=100.0, text="Finished")
    pbar_clean.close(completed=True)
    out_clean = buf_clean.getvalue()
    assert "[✓]" in out_clean
    assert "100.0%" in out_clean


def test_pipeline_auto_resolves_agglomerative_error_and_preserves_playable_catalog_entry(tmp_path):
    """Pipeline must not let empty-URL catalog duplicates clobber playable entries and must auto-clear fixed AgglomerativeClustering errors."""
    import json
    from unittest.mock import patch
    import torch
    from deeper_dhamma.catalog import parse_episode_metadata
    from deeper_dhamma.pipeline import TranscriptionPipeline

    title = "Test Guided Sutta Talk"
    upload_date = "20160410"
    _, _, stem = parse_episode_metadata(title, upload_date)
    audio_dir = tmp_path / "2016"
    audio_dir.mkdir(parents=True)
    audio_file = audio_dir / f"{stem}.m4a"
    audio_file.write_bytes(b"fake-m4a-data")

    cat_path = tmp_path / "catalog.json"
    cat_path.write_text(
        json.dumps([
            {
                "id": "pb_good",
                "title": title,
                "upload_date": upload_date,
                "media_url": "https://cdn.example.com/talk.m4a",
                "permalink": "https://example.com/p/1",
            },
            {
                "id": "pb_empty",
                "title": title,
                "upload_date": upload_date,
                "media_url": "",
                "permalink": "",
            },
        ]),
        encoding="utf-8",
    )
    db_path = tmp_path / "transcripts.db"

    with patch("deeper_dhamma.pipeline.VoiceprintDatabase"), \
         patch("deeper_dhamma.pipeline.SpeakerEncoder"), \
         patch("deeper_dhamma.pipeline.Transcriber") as mock_transcriber, \
         patch("deeper_dhamma.pipeline.SpeakerAligner") as mock_aligner, \
         patch("deeper_dhamma.pipeline.SpeakerProfiler") as mock_profiler, \
         patch("deeper_dhamma.pipeline.BuddhismLexiconDatabase") as mock_lexicon, \
         patch("deeper_dhamma.pipeline.TerminologyEditor"), \
         patch("deeper_dhamma.pipeline.TranscriptPostProcessor") as mock_postproc, \
         patch("deeper_dhamma.pipeline.StreamSeekCalibrator"), \
         patch("deeper_dhamma.pipeline.get_audio_info", return_value={"duration": 2.0}), \
         patch(
             "deeper_dhamma.pipeline.load_audio_segment",
             return_value=(torch.ones((1, 32000), dtype=torch.float32) * 0.1, 16000),
         ):
        pipe = TranscriptionPipeline(
            transcripts_db_path=db_path,
            catalog_path=cat_path,
            device="cpu",
        )
        assert pipe.catalog_map[stem]["id"] == "pb_good"
        assert pipe.catalog_map[stem]["media_url"] == "https://cdn.example.com/talk.m4a"

        pipe.db.pipeline_db.record_error(
            episode_id="pb_good",
            error_message="ValueError: Found array with 1 sample(s) (shape=(1, 192)) while a minimum of 2 is required by AgglomerativeClustering.",
            operation="transcribe",
            filepath=str(audio_file),
        )
        assert pipe.db.get_error("pb_good") is not None

        mock_lexicon.return_value.get_prompt_steering_terms.return_value = "Namo Buddhaya"
        mock_profiler.return_value.profile_audio.return_value = {
            "is_multi_speaker": False,
            "ranked_speakers": [],
            "shares": {},
            "clusters_count": 1,
        }
        mock_transcriber.return_value.transcribe.return_value = [
            {"start": 0.0, "end": 2.0, "text": "Namo Buddhaya.", "words": []}
        ]
        mock_aligner.return_value.align_segments.return_value = [
            {
                "start": 0.0,
                "end": 2.0,
                "speaker_slug": "ajahn_brahm",
                "speaker_display": "Ajahn Brahm",
                "text": "Namo Buddhaya.",
                "words": [],
            }
        ]
        mock_postproc.return_value.process_segments.side_effect = lambda segs: (segs, [])

        result = pipe.process_file(
            audio_path=audio_file,
            retry_errors=False,
            export_words_blob=False,
            show_progress=False,
        )

    assert result["episode_id"] == "pb_good"
    assert pipe.db.has_episode("pb_good") is True
    assert pipe.db.get_error("pb_good") is None


def test_process_file_excludes_zero_speech_episode_and_respects_force(tmp_path):
    """Episodes yielding 0 speech segments must be excluded during processing and marked in pipeline_state.db."""
    import json
    from unittest.mock import patch
    import torch
    from deeper_dhamma.pipeline import TranscriptionPipeline

    db_path = tmp_path / "chant_transcripts.db"
    cat_path = tmp_path / "catalog.json"
    ep_year, _, stem = parse_episode_metadata("2012 April | 9 Day Retreat - 20 | Ajahn Brahm", "20120906")
    cat_path.write_text(
        json.dumps([
            {
                "id": "pb_chant0",
                "title": "2012 April | 9 Day Retreat - 20 | Ajahn Brahm",
                "media_url": "https://cdn.example.com/20_chant.mp3",
                "upload_date": "20120906",
            }
        ]),
        encoding="utf-8",
    )
    audio_dir = tmp_path / "archive" / ep_year
    audio_dir.mkdir(parents=True)
    audio_file = audio_dir / f"{stem}.mp3"
    audio_file.write_bytes(b"fake-mp3")

    with patch("deeper_dhamma.pipeline.VoiceprintDatabase"), \
         patch("deeper_dhamma.pipeline.SpeakerEncoder"), \
         patch("deeper_dhamma.pipeline.Transcriber") as mock_transcriber, \
         patch("deeper_dhamma.pipeline.SpeakerAligner") as mock_aligner, \
         patch("deeper_dhamma.pipeline.SpeakerProfiler") as mock_profiler, \
         patch("deeper_dhamma.pipeline.BuddhismLexiconDatabase") as mock_lexicon, \
         patch("deeper_dhamma.pipeline.TerminologyEditor"), \
         patch("deeper_dhamma.pipeline.TranscriptPostProcessor"), \
         patch("deeper_dhamma.pipeline.StreamSeekCalibrator"), \
         patch("deeper_dhamma.pipeline.get_audio_info", return_value={"duration": 10.0}), \
         patch(
             "deeper_dhamma.pipeline.load_audio_segment",
             return_value=(torch.ones((1, 160000), dtype=torch.float32) * 0.05, 16000),
         ):
        pipe = TranscriptionPipeline(
            transcripts_db_path=db_path,
            catalog_path=cat_path,
            device="cpu",
        )
        # Seed a stale DB record to verify exclusion cleans it up dynamically
        pipe.db.save_episode(
            episode_metadata={"id": "pb_chant0", "title": "2012 April | 9 Day Retreat - 20 | Ajahn Brahm"},
            attributed_segments=[],
            duration_sec=10.0,
            year="2012",
            filename_stem=stem,
        )
        assert pipe.db.get_episode("pb_chant0") is not None

        mock_lexicon.return_value.get_prompt_steering_terms.return_value = "Namo"
        mock_profiler.return_value.profile_audio.return_value = {
            "is_multi_speaker": False,
            "ranked_speakers": [],
            "shares": {},
            "clusters_count": 1,
        }
        mock_transcriber.return_value.transcribe.return_value = []

        res = pipe.process_file(audio_path=audio_file, export_words_blob=False, show_progress=False)
        assert res["status"] == "excluded"
        assert res["reason"] == "no_transcribable_speech"
        assert res["turns_count"] == 0
        mock_aligner.return_value.align_segments.assert_not_called()
        assert pipe.db.get_episode("pb_chant0") is None
        assert pipe.db.is_excluded("pb_chant0") == "no_transcribable_speech"

        # Non-forced call skips already-excluded file without re-running ASR
        mock_transcriber.return_value.transcribe.reset_mock()
        res_skip = pipe.process_file(audio_path=audio_file, export_words_blob=False, show_progress=False)
        assert res_skip["status"] == "skipped"
        assert "excluded" in res_skip["reason"]
        mock_transcriber.return_value.transcribe.assert_not_called()

        # Forced call re-runs ASR
        res_force = pipe.process_file(audio_path=audio_file, force=True, export_words_blob=False, show_progress=False)
        assert res_force["status"] == "excluded"
        mock_transcriber.return_value.transcribe.assert_called_once()


def test_speaker_aligner_paragraph_splits_and_brahmavamso_cleanup():
    """
    Verifies _merge_consecutive_turns splits long continuous same-speaker turns at
    sentence boundaries (>= 90s), pause-assisted boundaries (>= 60s + gap >= 0.9s),
    and the 150s hard ceiling without dropping any words or timings, plus
    postprocessor normalization of 'Ajahn Brahm of Amso'.
    """
    from deeper_dhamma.postprocess import TranscriptPostProcessor

    aligner = SpeakerAligner.__new__(SpeakerAligner)

    # 1. >= 90s sentence boundary split
    segs_90 = [
        {"start": 0.0, "end": 50.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "First half without stop", "words": [{"word": "First", "start": 0.0, "end": 0.5}]},
        {"start": 50.2, "end": 95.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "finishes sentence.", "words": [{"word": "finishes", "start": 50.2, "end": 50.7}]},
        {"start": 95.2, "end": 120.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Second paragraph begins.", "words": [{"word": "Second", "start": 95.2, "end": 95.7}]},
    ]
    merged_90 = aligner._merge_consecutive_turns(segs_90, max_gap=2.0)
    assert len(merged_90) == 2
    assert sum(len(t["words"]) for t in merged_90) == 3
    assert merged_90[0]["text"].endswith("finishes sentence.")
    assert merged_90[1]["text"] == "Second paragraph begins."

    # 2. >= 60s with >= 0.9s gap sentence split
    segs_60 = [
        {"start": 0.0, "end": 65.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Sentence done.", "words": [{"word": "Sentence", "start": 0.0, "end": 0.5}]},
        {"start": 66.0, "end": 80.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Next thought.", "words": [{"word": "Next", "start": 66.0, "end": 66.5}]},
    ]
    merged_60 = aligner._merge_consecutive_turns(segs_60, max_gap=2.0)
    assert len(merged_60) == 2

    # 3. Hard ceiling >= 150s unpunctuated split
    segs_150 = [
        {"start": 0.0, "end": 155.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Long unpunctuated stream", "words": [{"word": "Long", "start": 0.0, "end": 0.5}]},
        {"start": 155.1, "end": 170.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "still continuing", "words": [{"word": "still", "start": 155.1, "end": 155.5}]},
    ]
    merged_150 = aligner._merge_consecutive_turns(segs_150, max_gap=2.0)
    assert len(merged_150) == 2
    assert sum(len(t["words"]) for t in merged_150) == 2

    # 4. Phonetic collocation rule
    proc = TranscriptPostProcessor()
    cleaned, _ = proc.process_segments([
        {"start": 0.0, "end": 5.0, "speaker": "unknown_47", "speaker_display": "Unknown 47", "text": "On making a mistake, Ajahn Brahm of Amso is the abbot."}
    ])
    assert "Ajahn Brahmavamso" in cleaned[0]["text"]
    assert "of Amso" not in cleaned[0]["text"]
