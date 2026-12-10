"""
Unit tests for modular ASR post-processing (`deeper_dhamma/postprocess.py`).
"""

from deeper_dhamma.postprocess import (
    TranscriptPostProcessor,
    coalesce_subword_timings,
    deduplicate_stutters,
    phonetic_skeleton,
)


def test_phonetic_skeleton_pali_and_accent_equivalences():
    """Verifies that phonetic_skeleton normalizes aspirated stops, doubled consonants, and v/w/y/j."""
    assert phonetic_skeleton("dhamma") == phonetic_skeleton("dama")
    assert phonetic_skeleton("bhikkhu") == phonetic_skeleton("biku")
    assert phonetic_skeleton("jhana") == phonetic_skeleton("yana")
    assert phonetic_skeleton("samadhi") == phonetic_skeleton("samadi")
    assert phonetic_skeleton("vipassana") == phonetic_skeleton("wipasana")


def test_deduplicate_stutters_removes_seek_boundary_duplications_and_preserves_valid_reduplications():
    """
    Verifies that 30-second seek-boundary word duplications ('foot foot', 'beginning beginning')
    are collapsed while valid high-confidence English reduplications ('many many') are kept,
    and word timing arrays remain 1:1 synchronized.
    """
    text = "Watch the left foot foot from the beginning beginning and many many times."
    tokens = text.split()
    words = []
    t = 0.0
    for tok in tokens:
        prob = 0.95
        if tok in ("foot", "beginning"):
            prob = 0.55
        words.append({"word": f" {tok}", "start": t, "end": t + 0.25, "prob": prob})
        t += 0.30  # gap = 0.05s

    cleaned_text, cleaned_words, changes = deduplicate_stutters(text, words)
    assert cleaned_text == "Watch the left foot from the beginning and many many times."
    assert len(cleaned_words) == len(cleaned_text.split())
    assert len(changes) == 2
    assert any(c["original"] == "foot foot" and c["replacement"] == "foot" for c in changes)
    assert any(c["original"] == "beginning beginning" and c["replacement"] == "beginning" for c in changes)


def test_deduplicate_stutters_collapses_low_confidence_whitelisted_boundary_stutter():
    """
    Verifies that even a whitelisted word like 'well' or 'that' is deduplicated when it occurs
    as a zero-pause, low-confidence seek-boundary artifact ('as well well').
    """
    text = "Put in effort as well well being able to let go."
    tokens = text.split()
    words = []
    t = 10.0
    for idx, tok in enumerate(tokens):
        prob = 0.42 if (tok == "well" and idx == 5) else 0.92
        words.append({"word": f" {tok}", "start": t, "end": t + 0.20, "prob": prob})
        t += 0.22  # gap = 0.02s

    cleaned_text, cleaned_words, changes = deduplicate_stutters(text, words)
    assert cleaned_text == "Put in effort as well being able to let go."
    assert len(cleaned_words) == len(cleaned_text.split())
    assert len(changes) == 1


def test_collocation_and_homophone_anchor_corrections(postprocessor):
    """
    Verifies high-PMI spoken collocation rules fixed from benchmark errors:
    - 'sloth and twelver' / 'sloth and tulpa' -> 'sloth and torpor'
    - 'my ritual thinking' -> 'my wishful thinking'
    - 'bear from the waist' -> 'bare from the waist'
    - 'ajahn yanadam' -> 'Ajahn Jhanadhammo'
    """
    processor = postprocessor
    raw = (
        "On retreat sloth and twelver starts to disappear, or sloth and tulpa fades. "
        "However that's my ritual thinking. We were bear from the waist upwards, "
        "and ajahn yanadam told a story."
    )
    corrected, changes = processor.apply_collocations(raw)
    assert "sloth and torpor starts" in corrected
    assert "sloth and torpor fades" in corrected
    assert "my wishful thinking" in corrected
    assert "bare from the waist" in corrected
    assert "Ajahn Jhanadhammo" in corrected
    assert len(changes) >= 4


def test_confidence_gated_phonetic_lexicon_locks_high_confidence_and_fixes_low_confidence():
    """
    Verifies that confidence-gated phonetic matching never alters high-confidence words,
    but corrects low-confidence phonetic slips when context keywords are present.
    """
    processor = TranscriptPostProcessor(confidence_threshold=0.72)

    # 1. Low confidence 'samadi' (prob=0.45) with meditation stillness context -> corrected to 'samadhi'
    text_low = "When the mind settles into deep stillness and peace in samadi during meditation."
    toks_low = text_low.split()
    words_low = [
        {
            "word": f" {w}",
            "start": float(i),
            "end": float(i) + 0.4,
            "prob": 0.45 if "samadi" in w else 0.96,
        }
        for i, w in enumerate(toks_low)
    ]
    fixed_text, fixed_words, changes = processor.apply_phonetic_lexicon(text_low, words_low)
    assert "samadhi" in fixed_text
    assert len(fixed_words) == len(fixed_text.split())
    assert len(changes) == 1

    # 2. High confidence token (prob=0.95) -> locked and untouched
    words_high = [
        {
            "word": f" {w}",
            "start": float(i),
            "end": float(i) + 0.4,
            "prob": 0.95,
        }
        for i, w in enumerate(toks_low)
    ]
    locked_text, _, locked_changes = processor.apply_phonetic_lexicon(text_low, words_high)
    assert locked_text == text_low
    assert len(locked_changes) == 0


def test_postprocessor_process_segments_preserves_raw_text_and_is_idempotent(postprocessor):
    """
    Verifies that TranscriptPostProcessor.process_segments:
    1. Preserves pristine `raw_text` on every segment.
    2. Applies stutter deduplication, collocation anchors, and Pali terminology rules.
    3. Produces identical output when re-run with `reset_from_raw=True`.
    """
    processor = postprocessor
    raw_input = (
        "However that's my ritual thinking thinking on retreat when sloth and twelver "
        "arises before deep samadhi and kaya viveka in solitude in the forest."
    )
    tokens = raw_input.split()
    words = []
    t = 0.0
    for tok in tokens:
        prob = 0.50 if tok in ("thinking", "twelver", "kaya", "viveka") else 0.94
        words.append({"word": f" {tok}", "start": t, "end": t + 0.25, "prob": prob})
        t += 0.28

    segments = [
        {
            "start": 0.0,
            "end": t,
            "speaker": "ajahn_brahm",
            "speaker_display": "Ajahn Brahm",
            "text": raw_input,
            "words": words,
        }
    ]

    processed, changelog = processor.process_segments(segments)
    seg = processed[0]

    # raw_text must remain untouched
    assert seg["raw_text"] == raw_input
    assert "my wishful thinking on retreat" in seg["text"]
    assert "thinking thinking" not in seg["text"]
    assert "sloth and torpor" in seg["text"]
    assert "kayaviveka" in seg["text"]
    assert len(seg["words"]) == len(seg["text"].split())
    assert len(changelog) >= 3

    # Re-running with reset_from_raw=True must be idempotent
    first_pass_text = seg["text"]
    reprocessed, changelog2 = processor.process_segments(processed, reset_from_raw=True)
    assert reprocessed[0]["raw_text"] == raw_input
    assert reprocessed[0]["text"] == first_pass_text
    assert len(changelog2) == len(changelog)


def test_storage_non_destructive_raw_asr_and_reprocess_episodes(tmp_path):
    """
    Verifies Phase 2 non-destructive storage and offline re-processing:
    1. `save_episode` stores pristine `raw_text` and `raw_words` in `pipeline_state.db`.
    2. `reprocess_episodes(dry_run=True)` previews updates without modifying `dhamma_transcripts.db`.
    3. `reprocess_episodes(dry_run=False)` updates `speech_segments.text`, `terminology_changelog`,
       FTS5 search index, and `episode_words` binary BLOB while preserving any VBR1 seek trailer.
    """
    from deeper_dhamma.postprocess import extract_vbr_trailer, pack_words_blob
    from deeper_dhamma.storage import TranscriptDatabase

    db_path = tmp_path / "test_transcripts.db"
    db = TranscriptDatabase(db_path=db_path)

    raw_text = (
        "Watch the left foot foot when sloth and twelver arises, "
        "or that's my ritual thinking."
    )
    tokens = raw_text.split()
    words = [
        {"word": f" {tok}", "start": float(i) * 0.25, "end": float(i) * 0.25 + 0.20, "prob": 0.50}
        for i, tok in enumerate(tokens)
    ]

    # Simulate an episode saved before post-processing ran (or with older rules)
    meta = {
        "id": "pb_test_01",
        "title": "Test Retreat Q&A | Ajahn Brahm",
        "primary_teacher": "ajahn_brahm",
        "primary_display": "Ajahn Brahm",
        "media_url": "https://example.com/audio.mp3",
        "permalink": "https://example.com/post",
        "upload_date": "20061102",
        "is_multi_speaker": False,
        "speaker_shares": {"ajahn_brahm": 1.0},
    }
    segs = [
        {
            "start": 0.0,
            "end": 5.0,
            "speaker": "ajahn_brahm",
            "speaker_display": "Ajahn Brahm",
            "raw_text": raw_text,
            "text": raw_text,
            "raw_words": words,
            "words": words,
        }
    ]
    db.save_episode(
        episode_metadata=meta,
        attributed_segments=segs,
        duration_sec=300.0,
        year="2006",
        filename_stem="2006-11-02_test",
        terminology_changelog=[],
    )

    fake_vbr_trailer = b"VBR1\x01\x00\x00\x00\x10\x27\x00\x00"
    initial_blob = pack_words_blob(words, vbr_trailer=fake_vbr_trailer)
    db.save_episode_words("pb_test_01", initial_blob)

    # Verify pristine raw ASR was saved in pipeline_state.db
    stored_raw = db.pipeline_db.get_raw_asr("pb_test_01")
    assert stored_raw is not None
    assert stored_raw[0]["raw_text"] == raw_text
    assert len(stored_raw[0]["raw_words"]) == len(tokens)

    # Dry-run reprocess should detect modifications without mutating the DB
    dry_res = db.reprocess_episodes(episode_ids=["pb_test_01"], dry_run=True)
    assert dry_res["episodes_scanned"] == 1
    assert dry_res["episodes_updated"] == 1
    assert dry_res["segments_modified"] == 1
    ep_before = db.get_episode("pb_test_01")
    assert ep_before["segments"][0]["text"] == raw_text

    # Live reprocess should update text, FTS5, changelog, and words_blob (preserving VBR1 trailer)
    live_res = db.reprocess_episodes(episode_ids=["pb_test_01"], dry_run=False)
    assert live_res["episodes_updated"] == 1
    ep_after = db.get_episode("pb_test_01")
    updated_text = ep_after["segments"][0]["text"]
    assert "left foot when sloth and torpor arises" in updated_text
    assert "my wishful thinking" in updated_text
    assert len(ep_after["terminology_changelog"]) >= 3

    # FTS5 index must reflect the updated text ("torpor" and "wishful")
    fts_hits = db.search_fts("torpor wishful")
    assert len(fts_hits) == 1
    assert fts_hits[0]["episode_id"] == "pb_test_01"

    # VBR1 seek trailer must remain intact in re-packed words_blob
    updated_blob = db.get_episode_words("pb_test_01")
    assert extract_vbr_trailer(updated_blob) == fake_vbr_trailer

    # Second live reprocess with same rules should report 0 changes (idempotent)
    second_res = db.reprocess_episodes(episode_ids=["pb_test_01"], dry_run=False)
    assert second_res["episodes_updated"] == 0
    assert second_res["segments_modified"] == 0


def test_cli_postprocess_help_and_execution(tmp_path):
    """
    Verifies CLI design compliance for `postprocess` subcommand:
    1. Running `postprocess` without `--run` prints deterministic help without executing.
    2. Running `postprocess --run --dry-run` previews changes without altering DB.
    3. Running `postprocess --run --id pb_cli_01` applies post-processing via CLI.
    """
    from io import StringIO
    from unittest.mock import patch
    from deeper_dhamma.cli import main
    from deeper_dhamma.storage import TranscriptDatabase

    db_path = tmp_path / "cli_postprocess.db"
    db = TranscriptDatabase(db_path=db_path)

    raw_text = "On retreat sloth and tulpa fades away."
    db.save_episode(
        episode_metadata={
            "id": "pb_cli_01",
            "title": "CLI Postprocess Talk | Ajahn Brahm",
            "primary_teacher": "ajahn_brahm",
            "primary_display": "Ajahn Brahm",
            "upload_date": "20100501",
        },
        attributed_segments=[
            {
                "start": 0.0,
                "end": 4.0,
                "speaker": "ajahn_brahm",
                "speaker_display": "Ajahn Brahm",
                "raw_text": raw_text,
                "text": raw_text,
            }
        ],
        duration_sec=120.0,
        year="2010",
        filename_stem="2010-05-01_cli_postprocess",
        terminology_changelog=[],
    )

    # 1. Incomplete input (no --run) -> prints help, does not mutate DB
    with patch("sys.stdout", new_callable=StringIO) as mock_out:
        main(["postprocess", "--db", str(db_path)])
        help_out = mock_out.getvalue()
        assert "--run" in help_out
    assert db.get_episode("pb_cli_01")["segments"][0]["text"] == raw_text

    # 2. Dry run (--run --dry-run) -> previews update, does not mutate DB
    with patch("sys.stdout", new_callable=StringIO) as mock_out:
        main(["postprocess", "--run", "--dry-run", "--db", str(db_path)])
        dry_out = mock_out.getvalue()
        assert "DRY RUN" in dry_out
        assert "sloth and torpor" in dry_out
    assert db.get_episode("pb_cli_01")["segments"][0]["text"] == raw_text

    # 3. Live run (--run --id pb_cli_01) -> applies update
    with patch("sys.stdout", new_callable=StringIO) as mock_out:
        main(["postprocess", "--run", "--id", "pb_cli_01", "--db", str(db_path)])
        live_out = mock_out.getvalue()
        assert "LIVE UPDATE" in live_out
    assert "sloth and torpor" in db.get_episode("pb_cli_01")["segments"][0]["text"]


def test_protected_common_english_words_and_turbo_default():
    """
    Verifies that:
    1. Common English words (e.g. 'there') are never over-corrected to Pali terms ('thera')
       even when token confidence is low and monastic context is present.
    2. Transcriber, TranscriptionPipeline, and run_benchmarks default to model_size='turbo'.
    """
    import inspect
    from deeper_dhamma.asr import Transcriber
    from deeper_dhamma.benchmark import run_benchmarks
    from deeper_dhamma.pipeline import TranscriptionPipeline

    assert inspect.signature(Transcriber.__init__).parameters["model_size"].default == "turbo"
    assert inspect.signature(TranscriptionPipeline.__init__).parameters["model_size"].default == "turbo"
    assert inspect.signature(run_benchmarks).parameters["model_size"].default == "turbo"

    processor = TranscriptPostProcessor(confidence_threshold=0.72)
    words = [
        {"word": "The", "start": 0.0, "end": 0.2, "prob": 0.99},
        {"word": " senior", "start": 0.2, "end": 0.5, "prob": 0.99},
        {"word": " monk", "start": 0.5, "end": 0.8, "prob": 0.99},
        {"word": " was", "start": 0.8, "end": 1.0, "prob": 0.99},
        {"word": " there", "start": 1.0, "end": 1.3, "prob": 0.42},
        {"word": " in", "start": 1.3, "end": 1.5, "prob": 0.99},
        {"word": " Thailand.", "start": 1.5, "end": 2.0, "prob": 0.99},
    ]
    text_out, words_out, changes = processor.apply_phonetic_lexicon(
        "The senior monk was there in Thailand.",
        words,
    )
    assert "there" in text_out
    assert "thera" not in text_out
    assert len(changes) == 0


def test_sync_word_timings_handles_collocation_delete_and_insert_opcodes():
    """
    Regression test for pb9433171: SequenceMatcher delete/insert opcodes alongside
    collocation merges must still keep 1:1 token-to-word-timing parity.
    """
    from deeper_dhamma.terminology import TerminologyEditor

    editor = TerminologyEditor()
    orig_text = "feeling the kaya sankara here sankara in breathing"
    words = [
        {"word": " feeling", "start": 0.0, "end": 0.4, "prob": 0.99},
        {"word": " the", "start": 0.4, "end": 0.6, "prob": 0.99},
        {"word": " kaya", "start": 0.6, "end": 0.9, "prob": 0.85},
        {"word": " sankara", "start": 0.9, "end": 1.4, "prob": 0.85},
        {"word": " here", "start": 1.4, "end": 1.7, "prob": 0.99},
        {"word": " sankara", "start": 1.7, "end": 2.1, "prob": 0.80},
        {"word": " in", "start": 2.1, "end": 2.3, "prob": 0.99},
        {"word": " breathing", "start": 2.3, "end": 2.9, "prob": 0.99},
    ]
    cleaned_text = "feeling the kayasankhara here in breathing"
    synced = editor._sync_word_timings(words, cleaned_text, orig_text)
    assert synced is not None
    assert len(synced) == len(cleaned_text.split()) == 6

    # Expansion (insert / m_len < k_len) also maintains 1:1 parity
    expanded_text = "feeling the kaya and sankhara here in mindful breathing"
    synced_exp = editor._sync_word_timings(words, expanded_text, orig_text)
    assert synced_exp is not None
    assert len(synced_exp) == len(expanded_text.split()) == 9


def test_sync_word_timings_coalesces_hyphenated_subword_entries():
    """Sub-word continuation entries (e.g. '-viveka,') coalesce cleanly even with zero lexical changes."""
    from deeper_dhamma.terminology import TerminologyEditor

    synthetic_words = [
        {"word": " citta", "start": 60.92, "end": 64.51, "prob": 0.9},
        {"word": "-viveka,", "start": 64.51, "end": 64.97, "prob": 0.95},
        {"word": " citta", "start": 65.29, "end": 65.89, "prob": 0.9},
        {"word": "-bhavana.", "start": 65.89, "end": 66.29, "prob": 0.92},
        {"word": " is", "start": 68.09, "end": 68.31, "prob": 0.99},
    ]
    coalesced = TerminologyEditor._sync_word_timings(
        synthetic_words,
        "citta-viveka, citta-bhavana. is",
        orig_text="citta-viveka, citta-bhavana. is",
    )
    assert len(coalesced) == 3
    assert coalesced[0]["word"] == " citta-viveka,"
    assert coalesced[0]["start"] == 60.92 and coalesced[0]["end"] == 64.97
    assert coalesced[1]["word"] == " citta-bhavana."
    assert coalesced[1]["start"] == 65.29 and coalesced[1]["end"] == 66.29
    assert coalesced[2]["word"] == " is"



