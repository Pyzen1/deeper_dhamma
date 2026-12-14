"""
Unit tests for modular Stage 2a suspect-span detection & selective refinement (`deeper_dhamma.span_refine`).
"""

from unittest.mock import MagicMock
import numpy as np
import pytest

from deeper_dhamma.lexicon import BuddhismLexiconDatabase
from deeper_dhamma.span_refine import (
    DEFAULT_SPAN_REFINEMENT_POLICY,
    SpanRefinementPolicy,
    _pass2_output_is_valid,
    build_dynamic_span_prompt,
    count_canonical_formulas,
    detect_suspect_spans,
    detect_suspect_word_windows,
    find_malformed_mega_tokens,
    refine_suspect_spans,
)


def test_span_refinement_policy_defaults_and_validation():
    policy = SpanRefinementPolicy()
    assert policy.enabled is False
    assert policy == DEFAULT_SPAN_REFINEMENT_POLICY

    with pytest.raises(ValueError):
        SpanRefinementPolicy(low_word_prob_threshold=0.0)
    with pytest.raises(ValueError):
        SpanRefinementPolicy(min_low_prob_words=0)
    with pytest.raises(ValueError):
        SpanRefinementPolicy(max_span_sec=0.5)


def test_detect_suspect_spans_signals_merging_and_clamping():
    segments = [
        {
            "start": 0.0,
            "end": 5.0,
            "text": "Good evening everyone.",
            "words": [
                {"word": " Good", "start": 0.0, "end": 1.0, "prob": 0.99},
                {"word": " evening", "start": 1.1, "end": 2.0, "prob": 0.98},
                {"word": " everyone.", "start": 2.1, "end": 4.8, "prob": 0.97},
            ],
        },
        {
            "start": 6.0,
            "end": 12.0,
            "text": "Here we examine kai-yanusati.",
            "words": [
                {"word": " Here", "start": 6.0, "end": 6.5, "prob": 0.95},
                {"word": " we", "start": 6.6, "end": 7.0, "prob": 0.95},
                {"word": " examine", "start": 7.1, "end": 8.0, "prob": 0.90},
                {"word": " kai-yanusati.", "start": 8.1, "end": 11.8, "prob": 0.42},
            ],
        },
        {
            "start": 12.8,
            "end": 18.0,
            "text": "Next into Tatargata state.",
            "words": [
                {"word": " Next", "start": 12.8, "end": 13.3, "prob": 0.94},
                {"word": " into", "start": 13.4, "end": 14.0, "prob": 0.92},
                {"word": " Tatargata", "start": 14.1, "end": 16.0, "prob": 0.42},
                {"word": " state.", "start": 16.1, "end": 17.8, "prob": 0.45},
            ],
        },
        {
            "start": 18.3,
            "end": 24.0,
            "text": "Now back to moderate confidence English speech.",
            "words": [
                {"word": " Now", "start": 18.3, "end": 18.8, "prob": 0.99},
                {"word": " back", "start": 18.9, "end": 19.3, "prob": 0.99},
                {"word": " to", "start": 19.4, "end": 19.7, "prob": 0.99},
                {"word": " moderate", "start": 19.8, "end": 20.5, "prob": 0.58},
                {"word": " confidence", "start": 20.6, "end": 21.5, "prob": 0.59},
                {"word": " English", "start": 21.6, "end": 22.5, "prob": 0.99},
                {"word": " speech.", "start": 22.6, "end": 23.8, "prob": 0.99},
            ],
        },
    ]

    policy = SpanRefinementPolicy(enabled=True, merge_gap_sec=2.0, pad_sec=0.4, max_span_sec=26.0)
    spans = detect_suspect_spans(segments, policy=policy, audio_duration_sec=25.0)
    assert len(spans) == 1
    sp = spans[0]
    assert sp["seg_indices"] == [1, 2]
    # Padded start clamped to [5.0, 18.3], i.e., 5.6 and 18.3 (not overlapping seg 3 at 18.3)
    assert sp["start"] == 5.6
    assert sp["end"] == 18.3
    assert any("distortion:" in r or "long_low_prob_oov" in r for r in sp["reasons"])


def test_build_dynamic_span_prompt_includes_title_context_and_scoped_teacher():
    lex_db = BuddhismLexiconDatabase()
    prompt = build_dynamic_span_prompt(
        lexicon_db=lex_db,
        neighbor_text="mindfulness of the body and breathing formation in the second tetrad",
        teacher_slugs=["ajahn_brahm"],
        episode_title="1995 Rains Retreat (6/11) | The Anapanasati Sutta | Ajahn Brahm",
        max_terms=25,
    )
    terms = [t.strip() for t in prompt.split(",") if t.strip()]
    assert len(terms) <= 25
    low = prompt.lower()
    assert "anapanasati" in low
    assert "Ajahn Brahm" in prompt
    assert "kamma" in low
    assert "Ajahn Brahmali" not in prompt

    # Verify dpd:sutta_info spam is excluded even when query triggers obscure sutta titles
    prompt_mn47 = build_dynamic_span_prompt(
        lexicon_db=lex_db,
        neighbor_text="verse investigates further mixed states cognizable through the eye",
        teacher_slugs=["ajahn_vayama"],
        episode_title="MN47 Vimamsaka Sutta",
        max_terms=25,
    )
    assert "dutiyanoceassa" not in prompt_mn47.lower()
    assert "Ayya Vayama" in prompt_mn47


def test_refine_suspect_spans_splicing_offset_and_guardrail():
    lex_db = BuddhismLexiconDatabase()
    audio = np.zeros(20 * 16000, dtype=np.float32)
    pass1 = [
        {
            "start": 0.0,
            "end": 4.0,
            "text": "Good evening.",
            "words": [
                {"word": " Good", "start": 0.0, "end": 1.5, "prob": 0.98},
                {"word": " evening.", "start": 1.6, "end": 3.8, "prob": 0.98},
            ],
        },
        {
            "start": 5.0,
            "end": 11.0,
            "text": "Today kai-yanusati practice.",
            "words": [
                {"word": " Today", "start": 5.0, "end": 6.0, "prob": 0.96},
                {"word": " kai-yanusati", "start": 6.1, "end": 9.0, "prob": 0.40},
                {"word": " practice.", "start": 9.1, "end": 10.8, "prob": 0.95},
            ],
        },
        {
            "start": 12.0,
            "end": 18.0,
            "text": "Keep watching.",
            "words": [
                {"word": " Keep", "start": 12.0, "end": 14.0, "prob": 0.98},
                {"word": " watching.", "start": 14.1, "end": 17.8, "prob": 0.98},
            ],
        },
    ]

    # Disabled policy returns pass1 untouched
    unchanged, stats_off = refine_suspect_spans(
        audio, pass1, MagicMock(), lex_db, policy=SpanRefinementPolicy(enabled=False)
    )
    assert unchanged is pass1
    assert stats_off["enabled"] is False

    # Valid Pass 2 replacement offsets timestamps by span start (5.0 - 0.4 = 4.6)
    mock_tr = MagicMock()
    mock_tr.transcribe.return_value = [
        {
            "start": 0.4,
            "end": 6.0,
            "text": "Today kayanupassana practice.",
            "words": [
                {"word": " Today", "start": 0.4, "end": 1.4, "prob": 0.97},
                {"word": " kayanupassana", "start": 1.5, "end": 4.4, "prob": 0.91},
                {"word": " practice.", "start": 4.5, "end": 5.9, "prob": 0.98},
            ],
        }
    ]
    refined, stats = refine_suspect_spans(
        audio,
        pass1,
        mock_tr,
        lex_db,
        teacher_slugs=["ajahn_brahm"],
        episode_title="1995 Rains Retreat (6/11) | The Anapanasati Sutta",
        policy=SpanRefinementPolicy(enabled=True),
    )
    assert stats["flagged_spans"] == 1
    assert stats["spans_replaced"] == 1
    assert len(refined) == 3
    assert refined[1]["text"] == "Today kayanupassana practice."
    assert refined[1]["start"] == 5.0  # 4.6 + 0.4
    assert refined[1]["words"][1]["start"] == 6.1  # 4.6 + 1.5

    # Runaway/empty Pass 2 output must fall back to Pass 1 safely
    mock_tr.transcribe.return_value = []
    fallback_segs, stats_fb = refine_suspect_spans(
        audio, pass1, mock_tr, lex_db, policy=SpanRefinementPolicy(enabled=True)
    )
    assert stats_fb["spans_replaced"] == 0
    assert fallback_segs[1]["text"] == "Today kai-yanusati practice."


def test_pipeline_lazy_pass2_refinement_toggle(tmp_path):
    """Verifies TranscriptionPipeline lazily loads Pass 2 only when enabled and reuses large-v3."""
    import json
    from unittest.mock import patch
    import torch
    from deeper_dhamma.pipeline import TranscriptionPipeline

    db_path = tmp_path / "transcripts.db"
    cat_path = tmp_path / "catalog.json"
    cat_path.write_text("[]", encoding="utf-8")
    audio_file = tmp_path / "2020" / "2020-01-01_test_ajahn_brahm.mp3"
    audio_file.parent.mkdir(parents=True)
    audio_file.write_bytes(b"fake-mp3")

    sample_seg = {
        "start": 0.0,
        "end": 3.0,
        "text": "Today kai-yanusati practice.",
        "words": [
            {"word": " Today", "start": 0.0, "end": 0.8, "prob": 0.95},
            {"word": " kai-yanusati", "start": 0.9, "end": 2.0, "prob": 0.35},
            {"word": " practice.", "start": 2.1, "end": 2.9, "prob": 0.95},
        ],
    }

    with (
        patch("deeper_dhamma.pipeline.Transcriber") as mock_tr_cls,
        patch("deeper_dhamma.pipeline.SpeakerEncoder"),
        patch("deeper_dhamma.pipeline.SpeakerAligner") as mock_aligner,
        patch("deeper_dhamma.pipeline.SpeakerProfiler") as mock_profiler,
        patch("deeper_dhamma.pipeline.BuddhismLexiconDatabase") as mock_lex,
        patch("deeper_dhamma.pipeline.TerminologyEditor"),
        patch("deeper_dhamma.pipeline.TranscriptPostProcessor") as mock_pp,
        patch("deeper_dhamma.pipeline.StreamSeekCalibrator"),
        patch("deeper_dhamma.pipeline.get_audio_info", return_value={"duration": 10.0}),
        patch(
            "deeper_dhamma.pipeline.load_audio_segment",
            return_value=(torch.ones((1, 160000), dtype=torch.float32) * 0.05, 16000),
        ),
    ):
        mock_lex.return_value.get_prompt_steering_terms.return_value = "Ajahn Brahm"
        mock_profiler.return_value.profile_audio.return_value = {
            "is_multi_speaker": False,
            "ranked_speakers": [],
            "shares": {},
            "clusters_count": 1,
        }
        mock_aligner.return_value.align_segments.side_effect = lambda **kw: kw["asr_segments"]
        mock_pp.return_value.process_segments.side_effect = lambda segs: (segs, [])

        # 1. Default disabled: only 1 Transcriber constructed; refine_suspect_spans skipped
        mock_tr_cls.return_value.transcribe.return_value = [dict(sample_seg)]
        pipe_off = TranscriptionPipeline(
            transcripts_db_path=db_path,
            catalog_path=cat_path,
            device="cpu",
            model_size="turbo",
        )
        with patch("deeper_dhamma.pipeline.refine_suspect_spans") as mock_refine:
            pipe_off.process_file(audio_file, force=True, export_words_blob=False, show_progress=False)
            assert mock_tr_cls.call_count == 1
            mock_refine.assert_not_called()

        # 2. Enabled with turbo Pass 1 -> lazy Pass 2 large-v3 constructed once
        mock_tr_cls.reset_mock()
        p1_tr = MagicMock()
        p1_tr.transcribe.return_value = [dict(sample_seg)]
        p2_tr = MagicMock()
        p2_tr.transcribe.return_value = [
            {
                "start": 0.0,
                "end": 2.9,
                "text": "Today kayanupassana practice.",
                "words": [
                    {"word": " Today", "start": 0.0, "end": 0.8, "prob": 0.96},
                    {"word": " kayanupassana", "start": 0.9, "end": 2.0, "prob": 0.92},
                    {"word": " practice.", "start": 2.1, "end": 2.9, "prob": 0.96},
                ],
            }
        ]
        mock_tr_cls.side_effect = [p1_tr, p2_tr]
        pipe_on = TranscriptionPipeline(
            transcripts_db_path=db_path,
            catalog_path=cat_path,
            device="cpu",
            model_size="turbo",
            span_refinement_policy=SpanRefinementPolicy(enabled=True),
        )
        pipe_on.process_file(audio_file, force=True, export_words_blob=False, show_progress=False)
        assert mock_tr_cls.call_count == 2
        assert mock_tr_cls.call_args_list[1].kwargs["model_size"] == "large-v3"
        assert mock_aligner.return_value.align_segments.call_args.kwargs["asr_segments"][0]["text"] == (
            "Today kayanupassana practice."
        )

        # 3. Enabled when primary model is already large-v3 -> reuses primary Transcriber (1 load)
        mock_tr_cls.reset_mock()
        mock_tr_cls.side_effect = None
        mock_tr_cls.return_value = p1_tr
        pipe_large = TranscriptionPipeline(
            transcripts_db_path=db_path,
            catalog_path=cat_path,
            device="cpu",
            model_size="large-v3",
            span_refinement_policy=SpanRefinementPolicy(enabled=True),
        )
        assert pipe_large._get_pass2_transcriber() is pipe_large.transcriber
        assert mock_tr_cls.call_count == 1


def test_word_level_clause_windowing_and_splicing():
    """Verifies pause-bounded word windowing inside long turns and 1:1 word splicing."""
    from deeper_dhamma.span_refine import detect_suspect_word_windows, splice_refined_words_into_turn

    # Construct a 45s merged turn with clean speech -> suspect clause -> clean speech
    words = [
        {"word": "So", "start": 0.0, "end": 0.4, "prob": 0.98},
        {"word": " let", "start": 0.45, "end": 0.8, "prob": 0.97},
        {"word": " us", "start": 0.85, "end": 1.1, "prob": 0.99},
        {"word": " practice.", "start": 1.15, "end": 2.0, "prob": 0.96},
        # 0.6s pause before suspect clause
        {"word": " Look", "start": 2.6, "end": 3.0, "prob": 0.95},
        {"word": " at", "start": 3.05, "end": 3.2, "prob": 0.96},
        {"word": " Tatargata", "start": 3.25, "end": 4.2, "prob": 0.41},
        {"word": " today.", "start": 4.25, "end": 4.8, "prob": 0.92},
        # 0.6s pause before clean tail
        {"word": " Peace", "start": 5.4, "end": 5.9, "prob": 0.99},
        {"word": " remains.", "start": 5.95, "end": 45.0, "prob": 0.99},
    ]
    turn = {
        "start": 0.0,
        "end": 45.0,
        "speaker": "ajahn_brahm",
        "speaker_display": "Ajahn Brahm",
        "raw_text": "So let us practice. Look at Tatargata today. Peace remains.",
        "text": "So let us practice. Look at Tatargata today. Peace remains.",
        "raw_words": words,
        "words": [dict(w) for w in words],
    }

    policy = SpanRefinementPolicy(enabled=True)
    windows = detect_suspect_word_windows(turn, policy=policy, audio_duration_sec=50.0)
    assert len(windows) == 1
    win = windows[0]
    assert win["word_start_idx"] == 4
    assert win["word_end_idx"] == 7
    assert win["start"] == 2.2  # max(2.0, 2.6 - 0.4)
    assert win["end"] == 5.2    # min(5.4, 4.8 + 0.4)

    rep_words = [
        {"word": " Look", "start": 2.6, "end": 3.0, "prob": 0.97},
        {"word": " at", "start": 3.05, "end": 3.2, "prob": 0.97},
        {"word": " Tathagata", "start": 3.25, "end": 4.2, "prob": 0.93},
        {"word": " today.", "start": 4.25, "end": 4.8, "prob": 0.96},
    ]
    updated_turn, count = splice_refined_words_into_turn(turn, windows, {0: rep_words})
    assert count == 1
    assert updated_turn["raw_text"] == "So let us practice. Look at Tathagata today. Peace remains."
    assert len(updated_turn["raw_words"]) == len(updated_turn["raw_text"].split())


def test_bounded_same_talk_rescued_term_propagation():
    """Verifies Pass 2 rescue on seg 0 propagates once to matching unflagged seg 1."""
    lex_db = BuddhismLexiconDatabase()
    audio = np.zeros(16 * 16000, dtype=np.float32)
    pass1 = [
        {
            "start": 0.5,
            "end": 4.0,
            "text": "Found in the Therigatha or not.",
            "words": [
                {"word": " Found", "start": 0.5, "end": 1.0, "prob": 0.96},
                {"word": " in", "start": 1.05, "end": 1.2, "prob": 0.96},
                {"word": " the", "start": 1.25, "end": 1.4, "prob": 0.97},
                {"word": " Therigatha", "start": 1.45, "end": 2.6, "prob": 0.38},
                {"word": " or", "start": 2.65, "end": 2.9, "prob": 0.95},
                {"word": " not.", "start": 2.95, "end": 3.8, "prob": 0.96},
            ],
        },
        {
            "start": 6.0,
            "end": 10.0,
            "text": "Nothing wrong in the Therigatha either.",
            "words": [
                {"word": " Nothing", "start": 6.0, "end": 6.6, "prob": 0.98},
                {"word": " wrong", "start": 6.65, "end": 7.1, "prob": 0.98},
                {"word": " in", "start": 7.15, "end": 7.3, "prob": 0.99},
                {"word": " the", "start": 7.35, "end": 7.5, "prob": 0.99},
                {"word": " Therigatha", "start": 7.55, "end": 8.7, "prob": 0.91},
                {"word": " either.", "start": 8.75, "end": 9.8, "prob": 0.97},
            ],
        },
    ]

    calls = []

    def fake_transcribe(slice_np, prompt=None, **kwargs):
        calls.append(prompt)
        if len(calls) == 1:
            return [{
                "start": 0.4,
                "end": 3.7,
                "text": "Found in the Tathagata or not.",
                "words": [
                    {"word": " Found", "start": 0.4, "end": 0.9, "prob": 0.98},
                    {"word": " in", "start": 0.95, "end": 1.1, "prob": 0.98},
                    {"word": " the", "start": 1.15, "end": 1.3, "prob": 0.98},
                    {"word": " Tathagata", "start": 1.35, "end": 2.5, "prob": 0.94},
                    {"word": " or", "start": 2.55, "end": 2.8, "prob": 0.97},
                    {"word": " not.", "start": 2.85, "end": 3.6, "prob": 0.98},
                ],
            }]
        return [{
            "start": 0.4,
            "end": 4.2,
            "text": "Nothing wrong in the Tathagata either.",
            "words": [
                {"word": " Nothing", "start": 0.4, "end": 1.0, "prob": 0.98},
                {"word": " wrong", "start": 1.05, "end": 1.5, "prob": 0.98},
                {"word": " in", "start": 1.55, "end": 1.7, "prob": 0.99},
                {"word": " the", "start": 1.75, "end": 1.9, "prob": 0.99},
                {"word": " Tathagata", "start": 1.95, "end": 3.1, "prob": 0.95},
                {"word": " either.", "start": 3.15, "end": 4.1, "prob": 0.98},
            ],
        }]

    mock_tr = MagicMock()
    mock_tr.transcribe.side_effect = fake_transcribe
    refined, stats = refine_suspect_spans(
        audio,
        pass1,
        mock_tr,
        lex_db,
        teacher_slugs=["ayya_vayama"],
        episode_title="MN47 Vimamsaka Sutta",
        policy=SpanRefinementPolicy(enabled=True),
    )
    assert len(calls) == 2
    assert calls[1].startswith("tathagata,")
    assert stats["spans_replaced"] == 2
    assert "Tathagata" in refined[0]["text"]
    assert "Tathagata" in refined[1]["text"]


def test_pass2_output_is_valid_rejects_prompt_leak_hallucinations_truncation_and_loops():
    brahm_prompt = (
        "Ajahn Brahm, Bodhinyana, Dhammaloka, Dhammasara, Jhana Grove, "
        "Rains Retreat, Dhamma, Sangha, Buddha, kamma, sila, panna, "
        "Ajahn Chah, jhana, samadhi, anapanasati, nimitta, piti, kulupaka"
    )
    sujato_prompt = (
        "Ajahn Sujato, Bodhinyana, Dhammaloka, Dhammasara, Jhana Grove, "
        "Rains Retreat, Dhamma, Sangha, Buddha, kamma, sila, panna, suttas, "
        "SuttaCentral, pali, Theravada, ajinappaveni, uttarimanussadhamma"
    )

    # 1. Prompt-glossary leakage must be rejected
    ok, reason = _pass2_output_is_valid(
        [{"text": "hundreds of assemblies of the Brahmars and formerly I had sat with them there"}],
        [{"text": "of... Ajahn Brahm, Bodhinyana, Dhamma, Sangha, Dhamma, Samadhi, anapanasati, nimitta, piti, kulupaka"}],
        prompt=brahm_prompt,
    )
    assert not ok and reason == "prompt_leakage"

    ok, reason = _pass2_output_is_valid(
        [{"text": "what the gods and things are supposed to talk about in that context"}],
        [{"text": "way. SuttaCentral, pali, Theravada, ajinappaveni, uttarimanussadhamma"}],
        prompt=sujato_prompt,
    )
    assert not ok and reason == "prompt_leakage"

    # Non-comma high-density prompt dump must also be rejected
    ok, reason = _pass2_output_is_valid(
        [{"text": "he was explaining how the breath settles gently in meditation tonight"}],
        [{"text": "Bodhinyana Dhammasara Jhana Grove Rains Retreat anapanasati nimitta"}],
        prompt=brahm_prompt,
    )
    assert not ok and reason == "prompt_leakage"

    # Real comma-separated prompt leaks (including lead-in/lead-out fragments)
    for p1_real, p2_real in [
        (
            "Yadidang Chathari Puri Sayugani Atta Purissa Pugala Esa Bhagavato Sawaka Sangho",
            "Dhamma, samadhi, anapanasati, nimitta, samadhi, anapanasati, nimitta, samadhi Sangho",
        ),
        (
            "Yanaponika's translation. I thought it was Nyanamoli. Ah, so",
            "Yanaponika's translation. Dhamma, dhamma, samadhi, anapanasati, namah. Ah, so",
        ),
        (
            "arahato sammasambuddhassa Itipiso bhagava parahan samasambodo",
            "arahato sammasambuddhassa piti piso, bhagavata, samadhi, anapanasati, nimitta, samadhi",
        ),
    ]:
        ok, reason = _pass2_output_is_valid(
            [{"text": p1_real}],
            [{"text": p2_real}],
            prompt=brahm_prompt,
        )
        assert not ok and reason == "prompt_leakage", f"Expected prompt_leakage for {p2_real!r}, got {(ok, reason)}"

    # 2. Legitimate rescues and spoken triads must pass cleanly
    for valid_p1, valid_p2 in [
        ("Today kai-yanusati practice.", "Today kayanupassana practice."),
        ("The three refuges are here today.", "The Buddha, Dhamma, Sangha are here today."),
        ("Cultivate these three things daily.", "Cultivate sila, samadhi, panna daily."),
        ("We practice anapanat sati now.", "We practice ānāpānasati like the tathāgata taught."),
        ("Look at the kai yanusati sutta", "Look at kāyānupassanā"),
    ]:
        ok, reason = _pass2_output_is_valid(
            [{"text": valid_p1}],
            [{"text": valid_p2}],
            prompt=brahm_prompt,
        )
        assert ok, f"Expected valid rescue to pass ({valid_p2!r}), got {reason}"

    # 3. YouTube outro hallucinations rejected when newly introduced, allowed if pre-existing
    ok, reason = _pass2_output_is_valid(
        [{"text": "Wise and skillful, not proud and demanding in nature."}],
        [{"text": "Thank you for watching this video. Please subscribe to my channel."}],
        prompt=brahm_prompt,
    )
    assert not ok and reason == "whisper_hallucination"

    ok, reason = _pass2_output_is_valid(
        [{"text": "Thank you for watching this talk from Perth."}],
        [{"text": "Thank you for watching this talk from Dhammaloka."}],
        prompt=brahm_prompt,
    )
    assert ok and reason == "ok"

    # 4. Silent truncation (p1 >= 10 tokens dropping below 55%) rejected; short merges allowed
    ok, reason = _pass2_output_is_valid(
        [{"text": "implicitly at this stage even though I had trusted them from the very start"}],
        [{"text": "implicitly now"}],
        prompt=brahm_prompt,
    )
    assert not ok and reason.startswith("truncated_length(")

    # 5. Non-Latin script leaks rejected (while Pāḷi diacritics remain allowed)
    ok, reason = _pass2_output_is_valid(
        [{"text": "If you're having a disease, you're having a heart"}],
        [{"text": "불안장애를 you're having a heart"}],
        prompt=brahm_prompt,
    )
    assert not ok and reason == "non_latin_script_leak"

    ok, reason = _pass2_output_is_valid(
        [{"text": "gap between happiness and suffering"}],
        [{"text": "คือสิ่งที่เราเรียกว่าเป็นความสุข"}],
        prompt=brahm_prompt,
    )
    assert not ok and reason == "non_latin_script_leak"

    # 6. Repetition loops rejected, while natural 3x emphasis ("no, no, no") passes
    ok, reason = _pass2_output_is_valid(
        [{"text": "the meaning of the dhamma"}],
        [{"text": "Padma Padma Padma Padma Padma"}],
        prompt=brahm_prompt,
    )
    assert not ok and reason == "repetition_loop"

    ok, reason = _pass2_output_is_valid(
        [{"text": "thing this is the basic metta meditation we do"}],
        [{"text": "this is the basic metta this is the basic metta this is the basic metta this is the basic metta"}],
        prompt=brahm_prompt,
    )
    assert not ok and reason == "repetition_loop"

    ok, reason = _pass2_output_is_valid(
        [{"text": "she said know know know"}],
        [{"text": "she said no, no, no"}],
        prompt=brahm_prompt,
    )
    assert ok and reason == "ok"

    # Canonical 3x opening homage chant passes; 4x still rejected as repetition_loop
    homage_line = "Namo tassa bhagavato arahato sammasambuddhassa."
    ok, reason = _pass2_output_is_valid(
        [{"text": "Namo tassa bhagavato arahato sammasambuddhassa. Namo tassa bhagavato arahato sammasambuddhassa. Namo tassa bhaga..."}],
        [{"text": f"{homage_line} {homage_line} {homage_line}"}],
        prompt=brahm_prompt,
    )
    assert ok and reason == "ok"

    ok, reason = _pass2_output_is_valid(
        [{"text": f"{homage_line} {homage_line} {homage_line}"}],
        [{"text": f"{homage_line} {homage_line} {homage_line} {homage_line}"}],
        prompt=brahm_prompt,
    )
    assert not ok and reason == "repetition_loop"


def test_formula_aware_triage_skips_resolved_chant_and_keeps_real_defects():
    """Resolved canonical Pali chanting spans must not trigger Pass 2 even at low raw prob."""
    policy = SpanRefinementPolicy(enabled=True)
    resolved_chant = {
        "start": 0.0,
        "end": 22.0,
        "raw_text": (
            "Namo tasa bhagavato alahato sama sambuddhasa "
            "Namo tasa bhagavato alahato sama sambuddhasa "
            "Namo tasa bhagavato alahato sama sambuddhasa "
            "Buddham Dhammam Sangham namassami"
        ),
        "text": (
            "Namo tassa bhagavato arahato sammasambuddhassa "
            "Namo tassa bhagavato arahato sammasambuddhassa "
            "Namo tassa bhagavato arahato sammasambuddhassa "
            "Buddham Dhammam Sangham namassami"
        ),
        "words": [
            {"word": " Namo", "start": 0.0, "end": 1.0, "prob": 0.42},
            {"word": " tasa", "start": 1.0, "end": 2.0, "prob": 0.41},
            {"word": " bhagavato", "start": 2.0, "end": 3.4, "prob": 0.90},
            {"word": " alahato", "start": 3.4, "end": 5.0, "prob": 0.40},
            {"word": " sama", "start": 5.0, "end": 5.6, "prob": 0.44},
            {"word": " sambuddhasa", "start": 5.6, "end": 7.0, "prob": 0.39},
        ],
    }
    assert detect_suspect_spans([resolved_chant], policy=policy) == []

    # Mixed chant + unresolved low-prob speech outside the chant still flags cleanly
    mixed_seg = dict(resolved_chant)
    mixed_seg["raw_text"] = resolved_chant["raw_text"] + " Look at Tatargata"
    mixed_seg["text"] = resolved_chant["text"] + " Look at Tatargata"
    mixed_seg["words"] = list(resolved_chant["words"]) + [
        {"word": " Look", "start": 22.1, "end": 22.4, "prob": 0.95},
        {"word": " at", "start": 22.4, "end": 22.6, "prob": 0.95},
        {"word": " Tatargata", "start": 22.6, "end": 23.5, "prob": 0.38},
    ]
    spans = detect_suspect_spans([mixed_seg], policy=policy)
    assert len(spans) == 1


def test_pause_safe_clause_splitting_avoids_mid_chant_18s_cut():
    """Continuous 22s chant without a 0.35s pause must not be chopped mid-word at 18.0s."""
    # Simulate pb28872214 Turn 0 timing (0..22s zero-gap chant, then pause before English)
    chant_tokens = [
        ("Namo", 0.0, 0.98, 0.73), ("tasa", 0.98, 2.0, 0.63), ("bhagavato", 2.0, 3.46, 0.92),
        ("alahato", 3.46, 5.02, 0.82), ("sama", 5.02, 5.68, 0.66), ("sambuddhasa", 5.68, 7.04, 0.73),
        ("Namo", 7.04, 7.56, 0.67), ("tasa", 7.56, 8.40, 0.99), ("bhagavato", 8.40, 9.90, 0.99),
        ("alahato", 9.90, 10.98, 0.99), ("sama", 10.98, 11.54, 0.83), ("sambuddhasa", 11.54, 13.02, 0.99),
        ("Namo", 13.02, 14.04, 0.51), ("tasa", 14.04, 14.94, 0.99), ("bhagavato", 14.94, 16.08, 0.99),
        ("alahato", 16.08, 17.56, 0.99), ("sama", 17.56, 18.22, 0.97), ("sambuddhasa", 18.22, 19.56, 0.31),
        ("buddham", 19.56, 20.10, 0.30), ("dhammam", 20.10, 20.52, 0.30), ("sangham", 20.52, 21.00, 0.32),
        ("namassami", 21.00, 21.98, 0.29),
    ]
    words = [
        {"word": (" " + t if i else t), "start": st, "end": en, "prob": pr}
        for i, (t, st, en, pr) in enumerate(chant_tokens)
    ]
    turn = {
        "start": 0.0,
        "end": 21.98,
        "raw_text": " ".join(t for t, _, _, _ in chant_tokens),
        "text": " ".join(t for t, _, _, _ in chant_tokens),
        "raw_words": words,
        "words": [dict(w) for w in words],
    }
    # Resolved chant is skipped entirely
    assert detect_suspect_word_windows(turn, policy=SpanRefinementPolicy(enabled=True)) == []

    # Even if an unresolvable distortion is placed at 19.56s inside the continuous chant,
    # the window must NOT start at 18.22s mid-formula; it keeps the whole continuous chant intact.
    words[18] = {"word": " Tatargata", "start": 19.56, "end": 20.10, "prob": 0.30}
    turn["raw_text"] = " ".join(w["word"].strip() for w in words)
    turn["text"] = turn["raw_text"]
    wins = detect_suspect_word_windows(turn, policy=SpanRefinementPolicy(enabled=True))
    assert len(wins) == 1
    assert wins[0]["word_start_idx"] == 0
    assert wins[0]["start"] == 0.0


def test_chant_aware_dynamic_prompt_prioritizes_formulas_without_meditation_bleed():
    lex_db = BuddhismLexiconDatabase()
    chant_prompt = build_dynamic_span_prompt(
        lexicon_db=lex_db,
        neighbor_text="Namo tasa bhagavato alahato sama sambuddhasa",
        teacher_slugs=["ajahn_brahm"],
        episode_title="2026 Rains Retreat (11/12) | Bamboozled Bliss | Ajahn Brahm",
        max_terms=20,
    )
    assert "Namo tassa bhagavato arahato sammasambuddhassa" in chant_prompt
    assert "Buddham Dhammam Sangham namassami" in chant_prompt
    assert "Ajahn Brahm" in chant_prompt
    assert "anapanasati" not in chant_prompt.lower()
    assert "nimitta" not in chant_prompt.lower()


def test_pass2_output_is_valid_rejects_mega_tokens_formula_regression_and_low_prob_degradation():
    brahm_prompt = "Ajahn Brahm, Dhamma, Sangha, samadhi, anapanasati, nimitta"

    # 1. Hyphenated phonetic glob (pb28872214 Turn 0) rejected; normal English hyphenations allowed
    assert find_malformed_mega_tokens("out-of-the-body H-E-A-V-E-N stay-in-your-seat") == []
    assert find_malformed_mega_tokens("maha-sambuddha-sabuddhan-dhamman-sangha-namassa-ami") == [
        "maha-sambuddha-sabuddhan-dhamman-sangha-namassa-ami"
    ]
    assert find_malformed_mega_tokens("samasambuddhasabuddhamdhammamsangam") == [
        "samasambuddhasabuddhamdhammamsangam"
    ]
    assert find_malformed_mega_tokens("A.T.P.S.O.B.H.R.Y.A.W.A.R.H.A.N.S.A.M.A.S.A.M.B.U.T.O") == [
        "A.T.P.S.O.B.H.R.Y.A.W.A.R.H.A.N.S.A.M.A.S.A.M.B.U.T.O"
    ]

    for bad_p2 in [
        "Namo tasa bhagavato alahato sama maha-sambuddha-sabuddhan-dhamman-sangha-namassa-ami",
        "Namo tasa bhagavato alahato samasambuddhasabuddhamdhammamsangam namasami",
        "Namo tasa bhagavato alahato A.T.P.S.O.B.H.R.Y.A.W.A.R.H.A.N.S.A.M.A.S.A.M.B.U.T.O",
    ]:
        ok, reason = _pass2_output_is_valid(
            [{"text": "Namo tasa bhagavato alahato sama sambuddhasa Buddham Dhammam Sangham namassami"}],
            [{"text": bad_p2}],
            prompt=brahm_prompt,
        )
        assert not ok and reason == "malformed_mega_token"

    # 2. Formula regression (pb21017723: Namo Tassa lost to 'samadhi, anapanasati')
    assert count_canonical_formulas("Namo tassa bhagavato arahato sammasambuddhassa") == 1
    ok, reason = _pass2_output_is_valid(
        [{"text": "Namo tasa bhagavato alahato sama sambuddhasa Namo tasa bhagavato alahato sama sambuddhasa"}],
        [{"text": "Namo tassa bhagavato arahato sammasambuddhassa Namo tasa bhagavato ala-hatu dhamma"}],
        prompt=brahm_prompt,
    )
    assert not ok and reason == "formula_regression"

    # 3. Severe low-confidence OOV degradation rejected when Pass 2 introduces <0.15 prob long OOV
    ok, reason = _pass2_output_is_valid(
        [{
            "text": "sotapanna sakadagami anagami arahat",
            "words": [
                {"word": "sotapanna", "start": 0.0, "end": 0.5, "prob": 0.45},
                {"word": " sakadagami", "start": 0.5, "end": 1.0, "prob": 0.45},
                {"word": " anagami", "start": 1.0, "end": 1.5, "prob": 0.45},
                {"word": " arahat", "start": 1.5, "end": 2.0, "prob": 0.45},
            ],
        }],
        [{
            "text": "sotapanna sakadagaminoanagami arahat",
            "words": [
                {"word": "sotapanna", "start": 0.0, "end": 0.5, "prob": 0.90},
                {"word": " sakadagaminoanagami", "start": 0.5, "end": 1.5, "prob": 0.08},
                {"word": " arahat", "start": 1.5, "end": 2.0, "prob": 0.90},
            ],
        }],
        prompt=brahm_prompt,
    )
    assert not ok and reason == "low_prob_degradation"




