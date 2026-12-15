"""
Unit tests for modular, reversible Whisper prompt steering (`deeper_dhamma.prompt_policy`).
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import numpy as np
import pytest

from deeper_dhamma.asr import Transcriber
from deeper_dhamma.cli import main
from deeper_dhamma.lexicon import BuddhismLexiconDatabase
from deeper_dhamma.prompt_policy import (
    DEFAULT_PROMPT_POLICY,
    PromptSteeringPolicy,
    build_talk_prompt,
    extract_title_pali_terms,
    format_steering_prompt,
    resolve_whisper_prompt_kwargs,
)


def test_prompt_steering_policy_defaults_and_validation():
    """Verifies promoted Stage 1b + prose-framing defaults and strict validation."""
    policy = PromptSteeringPolicy()
    assert policy.mode == "persistent"
    assert policy.enrich_from_title is True
    assert policy.frame_as_prose is True
    assert policy.max_terms == 30
    assert DEFAULT_PROMPT_POLICY == policy

    with pytest.raises(ValueError):
        PromptSteeringPolicy(mode="invalid_mode")
    with pytest.raises(ValueError):
        PromptSteeringPolicy(max_terms=0)


def test_format_and_resolve_whisper_prompt_kwargs():
    """Verifies routing across persistent prose-framed default, unframed option, initial_only rollback, and overrides."""
    prompt = "Ajahn Brahm, jhana, samadhi"
    framed = "Dhamma talk discussing Ajahn Brahm, jhana, samadhi."

    # Promoted default persistent routes via hotwords with initial_prompt=None and prose framing
    assert format_steering_prompt(prompt, PromptSteeringPolicy()) == framed
    assert resolve_whisper_prompt_kwargs(prompt, None, PromptSteeringPolicy()) == (None, framed)

    # Explicit unframed persistent rollback
    p_unframed = PromptSteeringPolicy(mode="persistent", frame_as_prose=False)
    assert format_steering_prompt(prompt, p_unframed) == prompt
    assert resolve_whisper_prompt_kwargs(prompt, None, p_unframed) == (None, prompt)

    # Explicit rollback to initial_only preserves legacy window-0 behavior
    p_initial = PromptSteeringPolicy(mode="initial_only", enrich_from_title=False)
    assert resolve_whisper_prompt_kwargs(prompt, None, p_initial) == (prompt, None)

    # Explicit hotwords override is always respected
    assert resolve_whisper_prompt_kwargs(prompt, "explicit term", PromptSteeringPolicy()) == (prompt, "explicit term")
    assert resolve_whisper_prompt_kwargs(prompt, "explicit term", p_initial) == (prompt, "explicit term")

    # Empty or None prompt resolves cleanly
    assert resolve_whisper_prompt_kwargs(None, None, PromptSteeringPolicy()) == (None, None)
    assert resolve_whisper_prompt_kwargs("   ", None, PromptSteeringPolicy()) == (None, None)


def test_build_talk_prompt_parity_and_title_enrichment():
    """Verifies exact baseline parity by default and title Pāḷi enrichment when enabled."""
    lex_db = BuddhismLexiconDatabase()

    baseline = lex_db.get_prompt_steering_terms(teacher_slugs=["ajahn_sujato"], limit=30)
    assert build_talk_prompt(
        lex_db,
        teacher_slugs=["ajahn_sujato"],
        episode_title="AN7.66 Sattasuriya Sutta - The Seven Suns",
        policy=PromptSteeringPolicy(mode="initial_only", enrich_from_title=False),
    ) == baseline

    enriched_sutta = build_talk_prompt(
        lex_db,
        teacher_slugs=["ajahn_sujato"],
        episode_title="AN7.66 Sattasuriya Sutta - The Seven Suns",
        policy=PromptSteeringPolicy(mode="persistent", enrich_from_title=True, max_terms=30),
    )
    terms_sutta = [t.strip() for t in enriched_sutta.split(",") if t.strip()]
    assert len(terms_sutta) <= 30
    assert any("sattasuriya" in t.lower() for t in terms_sutta[:6])
    assert any("anguttara nikaya" in t.lower() for t in terms_sutta[:6])

    title_terms_ana = extract_title_pali_terms(
        lex_db,
        "1995 Rains Retreat (6/11) | The Anapanasati Sutta | Ajahn Brahm",
        limit=8,
    )
    assert any("anapanasati" in t.lower() for t in title_terms_ana)


def test_transcriber_prompt_policy_routing():
    """Verifies Transcriber.transcribe routes prompt kwargs across standard and prepared paths."""
    mock_model = MagicMock()
    mock_model.transcribe.return_value = ([], MagicMock())
    dummy_audio = np.zeros(16000, dtype=np.float32)

    with patch("deeper_dhamma.asr.WhisperModel", return_value=mock_model):
        tr_default = Transcriber(model_size="tiny", device="cpu", compute_type="float32")
        tr_default.transcribe(dummy_audio, prompt="jhana, samadhi", show_progress=False)
        assert mock_model.transcribe.call_args.kwargs["initial_prompt"] is None
        assert mock_model.transcribe.call_args.kwargs["hotwords"] == "Dhamma talk discussing jhana, samadhi."

        tr_unframed = Transcriber(
            model_size="tiny",
            device="cpu",
            compute_type="float32",
            prompt_policy=PromptSteeringPolicy(mode="persistent", frame_as_prose=False),
        )
        tr_unframed.transcribe(dummy_audio, prompt="jhana, samadhi", show_progress=False)
        assert mock_model.transcribe.call_args.kwargs["initial_prompt"] is None
        assert mock_model.transcribe.call_args.kwargs["hotwords"] == "jhana, samadhi"

        tr_rollback = Transcriber(
            model_size="tiny",
            device="cpu",
            compute_type="float32",
            prompt_policy=PromptSteeringPolicy(mode="initial_only", enrich_from_title=False),
        )
        tr_rollback.transcribe(dummy_audio, prompt="jhana, samadhi", show_progress=False)
        assert mock_model.transcribe.call_args.kwargs["initial_prompt"] == "jhana, samadhi"
        assert mock_model.transcribe.call_args.kwargs["hotwords"] is None

    # Verify _transcribe_from_prepared branch receives resolved kwargs when model is WhisperModel
    with patch("deeper_dhamma.asr.WhisperModel", return_value=mock_model):
        tr = Transcriber(
            model_size="tiny",
            device="cpu",
            compute_type="float32",
            prompt_policy=PromptSteeringPolicy(mode="persistent"),
        )
    tr.model = SimpleNamespace()  # bypass type check via patch below

    class FakeWhisperModel:
        pass

    tr.model = FakeWhisperModel()
    with (
        patch("deeper_dhamma.asr.type", side_effect=lambda obj: SimpleNamespace(__name__="WhisperModel") if obj is tr.model else type(obj)),
        patch.object(tr, "_transcribe_from_prepared", return_value=[]) as mock_prep,
    ):
        tr.transcribe(
            dummy_audio,
            prompt="jhana, samadhi",
            show_progress=False,
            prepared_asr={"vad_filter": True},
        )
        mock_prep.assert_called_once()
        assert mock_prep.call_args.kwargs["active_prompt"] is None
        assert mock_prep.call_args.kwargs["hotwords"] == "Dhamma talk discussing jhana, samadhi."


def test_cli_prompt_mode_flag_parsing():
    """Verifies --prompt-mode and --refine-spans parsing on transcribe and benchmark subcommands."""
    with patch("deeper_dhamma.cli.cmd_transcribe") as mock_trans:
        main(["transcribe", "--id", "pb27940021"])
        assert mock_trans.call_args[0][0].prompt_mode == "persistent"
        assert mock_trans.call_args[0][0].refine_spans is False

        main(["transcribe", "--id", "pb27940021", "--prompt-mode", "initial_only", "--refine-spans"])
        assert mock_trans.call_args[0][0].prompt_mode == "initial_only"
        assert mock_trans.call_args[0][0].refine_spans is True

    with patch("deeper_dhamma.cli.cmd_benchmark") as mock_bench:
        main(["benchmark", "--run"])
        assert mock_bench.call_args[0][0].prompt_mode == "persistent"
        assert mock_bench.call_args[0][0].refine_spans is False

        main(["benchmark", "--run", "--prompt-mode", "initial_only", "--refine-spans"])
        assert mock_bench.call_args[0][0].prompt_mode == "initial_only"
        assert mock_bench.call_args[0][0].refine_spans is True


def test_scoped_teacher_steering_excludes_other_monastics():
    """Verifies solo talks only include their own monastic name, avoiding cross-teacher drift."""
    lex_db = BuddhismLexiconDatabase()

    p_brahm = lex_db.get_prompt_steering_terms(teacher_slugs=["ajahn_brahm"], limit=35)
    assert "Ajahn Brahm" in p_brahm
    assert "Ajahn Brahmali" not in p_brahm
    assert "Ajahn Sujato" not in p_brahm
    assert "Ayya Vayama" not in p_brahm

    p_brahmali = lex_db.get_prompt_steering_terms(teacher_slugs=["ajahn_brahmali"], limit=35)
    assert "Ajahn Brahmali" in p_brahmali
    assert "Ajahn Brahm," not in p_brahmali

    p_sujato = lex_db.get_prompt_steering_terms(teacher_slugs=["ajahn_sujato"], limit=35)
    assert "Ajahn Sujato" in p_sujato
    assert "Therigatha" in p_sujato
    assert "Sariputta" in p_sujato
    assert "Moggallana" in p_sujato
    assert "Ajahn Brahm" not in p_sujato

    p_cotaught = lex_db.get_prompt_steering_terms(
        teacher_slugs=["ajahn_brahm", "ajahn_brahmali"],
        limit=35,
    )
    assert "Ajahn Brahm" in p_cotaught
    assert "Ajahn Brahmali" in p_cotaught

    p_generic = lex_db.get_prompt_steering_terms(teacher_slugs=None, limit=35)
    assert "Ajahn Brahm" in p_generic
    assert "Ajahn Brahmali" in p_generic

    # Expanded profiles: Venerable Sunyo, Ajahn Appicchato, Ajahn Khemavaro, Bhante Sujato, Ayya Karunika
    p_sunyo = lex_db.get_prompt_steering_terms(teacher_slugs=["venerable_sunyo"], limit=35)
    assert "Venerable Sunyo" in p_sunyo
    assert "khandha" in p_sunyo and "paticcasamuppada" in p_sunyo
    assert "Ajahn Brahm" not in p_sunyo

    p_app = lex_db.get_prompt_steering_terms(teacher_slugs=["ajahn_appicchato"], limit=35)
    assert "Ajahn Appicchato" in p_app and "sakkaya" in p_app
    assert "Ajahn Brahm" not in p_app

    p_khem = lex_db.get_prompt_steering_terms(teacher_slugs=["ajahn_khemavaro"], limit=35)
    assert "Ajahn Khemavaro" in p_khem and "Ajahn Chah" in p_khem
    assert "Ajahn Brahm," not in p_khem

    p_bhante = lex_db.get_prompt_steering_terms(teacher_slugs=["bhante_sujato"], limit=35)
    assert "Bhante Sujato" in p_bhante

    p_kar = lex_db.get_prompt_steering_terms(teacher_slugs=["ayya_karunika"], limit=35)
    assert "Ayya Karunika" in p_kar and "Ayya Vayama" not in p_kar


def test_exact_sutta_code_boundary_and_topic_companions():
    """Verifies MN 10 does not collide with MN 101/106 and landmark companions are extracted."""
    lex_db = BuddhismLexiconDatabase()

    mn10_terms = extract_title_pali_terms(
        lex_db,
        "MN 10 Satipatthana Sutta | Ajahn Brahm",
        limit=10,
    )
    joined_mn10 = " ".join(mn10_terms).lower()
    assert "satipatthana" in joined_mn10
    assert "kayanupassana" in joined_mn10
    assert "devadaha" not in joined_mn10
    assert "anenjasappaya" not in joined_mn10

    mn47_terms = extract_title_pali_terms(lex_db, "MN47 Vimamsaka Sutta - The Inquirer", limit=10)
    assert "Tathagata" in mn47_terms

    dn9_terms = extract_title_pali_terms(lex_db, "DN9 Potthapada Sutta - States of Consciousness", limit=10)
    dn9_low = [t.lower() for t in dn9_terms]
    assert "potthapada" in dn9_low and "hatthisariputta" in dn9_low


