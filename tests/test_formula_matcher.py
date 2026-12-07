"""
Unit tests for generalized articulatory phonetic formula & Nikāya matching
(`deeper_dhamma.formula_matcher`) and its integration in `TranscriptPostProcessor`.
"""

import pytest

from deeper_dhamma.config import DPD_DB_PATH
from deeper_dhamma.formula_matcher import (
    NikayaTitleCorrector,
    PaliFormulaMatcher,
    formula_phonetic_key,
)
from deeper_dhamma.postprocess import TranscriptPostProcessor


def test_formula_phonetic_key_accent_equivalences():
    """Verifies British/Thai articulatory folding (l/r, -ng/-m, voicing, fused tokens)."""
    assert formula_phonetic_key("alahato") == formula_phonetic_key("arahato")
    assert formula_phonetic_key("buddhang") == formula_phonetic_key("buddham")
    assert formula_phonetic_key("Putthang") == formula_phonetic_key("Buddham")
    assert (
        formula_phonetic_key("sammasambuddhasa")
        == formula_phonetic_key("sammasan buddhasa")
        == formula_phonetic_key("sammasambuddhassa")
    )
    assert formula_phonetic_key("Madjima") == formula_phonetic_key("Majjhima")


def test_pb28931738_turn0_end_to_end_and_idempotence():
    """
    Verifies full cleanup of pb28931738 turn 0:
    - All 3 Namo tassa repetitions (including 'alahato', fused 'sammasambuddhasa', split 'sammasan buddhasa')
    - 'buddhang damang sankhang namasami' -> 'Buddham Dhammam Sangham namassami'
    - 'range retreat' -> 'Rains Retreat'
    - 1:1 word-timing parity and idempotence on reset_from_raw=True
    """
    raw_text = (
        "Namo tasa bhagavato alahato sammasambuddhasa "
        "Namo tasa bhagavato alahato sammasambuddhasa "
        "namo tasa bhagavato alahato sammasan buddhasa "
        "buddhang damang sankhang namasami Excellent. "
        "So just you all know this is my last Wednesday talk during the range retreat. "
        "The next Wednesday talk we're teaching"
    )
    words = [
        {"word": f" {tok}", "start": i * 0.3, "end": i * 0.3 + 0.25, "prob": 0.90}
        for i, tok in enumerate(raw_text.split())
    ]
    segs = [{"start": 0.0, "end": 47.0, "text": raw_text, "words": words}]

    pp = TranscriptPostProcessor()
    processed, changes = pp.process_segments(segs)
    expected = (
        "Namo tassa bhagavato arahato sammasambuddhassa "
        "Namo tassa bhagavato arahato sammasambuddhassa "
        "Namo tassa bhagavato arahato sammasambuddhassa "
        "Buddham Dhammam Sangham namassami Excellent. "
        "So just you all know this is my last Wednesday talk during the Rains Retreat. "
        "The next Wednesday talk we're teaching"
    )
    assert processed[0]["text"] == expected
    assert processed[0]["raw_text"] == raw_text
    assert len(processed[0]["words"]) == len(expected.split())
    assert any(c["category"] == "pali_chanting" for c in changes)
    assert any(c["replacement"] == "Rains Retreat" for c in changes)

    # Idempotence on re-run from raw and on already-processed text
    reprocessed, changes2 = pp.process_segments(processed, reset_from_raw=True)
    assert reprocessed[0]["text"] == expected
    assert len(changes2) == len(changes)

    no_op_text, no_op_changes = pp.apply_collocations(expected)
    assert no_op_text == expected
    assert no_op_changes == []


def test_pb29013149_turn0_regression():
    """Ensures pb29013149 turn 0 continues to normalize identically."""
    if not DPD_DB_PATH.exists():
        pytest.skip("Local dpd.db not downloaded")

    pp = TranscriptPostProcessor()
    raw = (
        "Namo Uttasa Bhagavato Arhato Sama Sambutasa "
        "Namo Uttasa Bhagavato Arhato Sama Sambutasa "
        "Namo Uttasa Bhagavato Arhato Sama Sambutasa "
        "So this is a really nice Sutta, it's Madjima 41 called Slekha Sutta, the Brahmins of Sala."
    )
    segs, _ = pp.process_segments([{"start": 0.0, "end": 12.0, "text": raw}])
    assert segs[0]["text"] == (
        "Namo tassa bhagavato arahato sammasambuddhassa "
        "Namo tassa bhagavato arahato sammasambuddhassa "
        "Namo tassa bhagavato arahato sammasambuddhassa "
        "So this is a really nice Sutta, it's Majjhima 41 called Saleyyaka Sutta, the Brahmins of Sala."
    )


@pytest.mark.parametrize(
    ("raw_input", "expected"),
    [
        (
            "Namothassa Bhagavatho Allahatho Sammasambuddhassa.",
            "Namo tassa bhagavato arahato sammasambuddhassa.",
        ),
        (
            "Namo tassa bhagavato ala-hatto samasambuddhasa",
            "Namo tassa bhagavato arahato sammasambuddhassa",
        ),
        (
            "Namo tassa bhagavato ala hatto samasambuddhasa",
            "Namo tassa bhagavato arahato sammasambuddhassa",
        ),
        (
            "Namo tassa bhagavato arahato samma-sambuddhassa",
            "Namo tassa bhagavato arahato sammasambuddhassa",
        ),
        (
            "Bodhankamang sangha namasami",
            "Buddham Dhammam Sangham namassami",
        ),
        (
            "Uddhantamang sangham namassami",
            "Buddham Dhammam Sangham namassami",
        ),
        (
            "bhutang tamang sankhang namasami",
            "Buddham Dhammam Sangham namassami",
        ),
        (
            "Buddha, Dhamma, Sangha, Namassami.",
            "Buddham Dhammam Sangham namassami.",
        ),
        (
            "ratanatayang namasami",
            "Ratanattayam namassami",
        ),
        (
            "Tati Ampi Sangham Saranam Gacchami",
            "Tatiyampi Sangham saranam gacchami",
        ),
        (
            "Dutiyampi Dhammang Sarnang Gacchami",
            "Dutiyampi Dhammam saranam gacchami",
        ),
    ],
)
def test_corpus_chanting_variants_and_punctuation_preservation(raw_input: str, expected: str):
    """Verifies challenging real-corpus chanting variants and trailing punctuation preservation."""
    matcher = PaliFormulaMatcher()
    cleaned, changes = matcher.correct_text(raw_input)
    assert cleaned == expected
    assert len(changes) == 1


@pytest.mark.parametrize(
    "safe_text",
    [
        "Namo Tasa three times and then we begin.",
        "Namo Budaya is a lovely greeting.",
        "Namo tatsa bhagavato arahato itipiso bhagava.",
        "namo tasa, bhagavato, if you like. But let us continue.",
        "Bhagavata Dhammo Dhammanga Namasami",
    ],
)
def test_formula_matcher_false_positive_guards(safe_text: str):
    """Ensures partial mentions, non-matching chants, and English prose are never rewritten."""
    matcher = PaliFormulaMatcher()
    cleaned, changes = matcher.correct_text(safe_text)
    assert cleaned == safe_text
    assert changes == []


def test_rains_retreat_and_false_positive_guards():
    """Verifies Rains Retreat recovery while guarding physical/idiomatic 'range retreat' phrases."""
    pp = TranscriptPostProcessor()

    cleaned, changes = pp.apply_collocations("During this reigns retreat and the next range retreat.")
    assert cleaned == "During this Rains Retreat and the next Rains Retreat."
    assert len(changes) >= 1

    safe = "We stayed at a mountain range retreat near the driving range retreat."
    safe_out, safe_changes = pp.apply_collocations(safe)
    assert safe_out == safe
    assert safe_changes == []


def test_nikaya_title_corrector_disambiguation_and_guards():
    """Verifies phonetic Nikāya ranking (including Angutta -> Anguttara) and English guards."""
    corrector = NikayaTitleCorrector()

    out, changes = corrector.correct_text(
        "Compare Angutta Nikaya, Majjama Nikaya, Anguttra 4, Diga Nikaya, and Kuduka Nikaya."
    )
    assert out == "Compare Anguttara Nikaya, Majjhima Nikaya, Anguttara 4, Digha Nikaya, and Khuddaka Nikaya."
    assert len(changes) == 5

    for safe in (
        "It is in sata nikaya somewhere.",
        "On March 19 we read chapter 41.",
    ):
        safe_out, safe_ch = corrector.correct_text(safe)
        assert safe_out == safe
        assert safe_ch == []
