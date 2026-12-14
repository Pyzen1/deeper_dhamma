"""
Unit tests for generalized articulatory phonetic formula & Nikāya matching
(`deeper_dhamma.formula_matcher`) and its integration in `TranscriptPostProcessor`.
"""

import pytest

from deeper_dhamma.config import DPD_DB_PATH
from deeper_dhamma.formula_matcher import (
    MonasticNameCorrector,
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


def test_pb28931738_turn0_end_to_end_and_idempotence(postprocessor):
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

    pp = postprocessor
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


def test_pb29013149_turn0_regression(postprocessor):
    """Ensures pb29013149 turn 0 continues to normalize identically."""
    if not DPD_DB_PATH.exists():
        pytest.skip("Local dpd.db not downloaded")

    pp = postprocessor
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
def test_corpus_chanting_variants_and_punctuation_preservation(pali_formula_matcher, raw_input: str, expected: str):
    """Verifies challenging real-corpus chanting variants and trailing punctuation preservation."""
    cleaned, changes = pali_formula_matcher.correct_text(raw_input)
    assert cleaned == expected
    assert len(changes) == 1


@pytest.mark.parametrize(
    "safe_text",
    [
        "Namo Tasa three times and then we begin.",
        "Namo Budaya is a lovely greeting.",
        "Namo tatsa bhagavato arahato itipiso bhagava.",
        "namo tasa, bhagavato, if you like. But let us continue.",
        "The bhagavata dhammo teaching is profound.",
        "Sangha, nama, sami",
        "Sangha, Namassami",
    ],
)
def test_formula_matcher_false_positive_guards(pali_formula_matcher, safe_text: str):
    """Ensures partial mentions, non-matching chants, and English prose are never rewritten."""
    cleaned, changes = pali_formula_matcher.correct_text(safe_text)
    assert cleaned == safe_text
    assert changes == []


def test_rains_retreat_and_false_positive_guards(postprocessor):
    """Verifies Rains Retreat recovery while guarding physical/idiomatic 'range retreat' phrases."""
    pp = postprocessor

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


def test_pb28872214_turn1_achim_bhamadhi_end_to_end(postprocessor):
    """
    Verifies pb28872214 turn 1 (1:55):
    - 'Achim Bhamadhi,' (low-prob ASR words) -> 'Ajahn Brahmali,'
    - Preserves trailing punctuation and 1:1 word-timing parity
    - Idempotent under reset_from_raw=True and second apply_collocations pass
    """
    raw_text = "So anyhow, so people can leave. Achim Bhamadhi, you're by the door, aren't you? Are you already gone?"
    words = [
        {"word": " so", "start": 114.20, "end": 114.28, "prob": 0.845},
        {"word": " anyhow,", "start": 114.28, "end": 114.40, "prob": 0.950},
        {"word": " so", "start": 114.40, "end": 114.45, "prob": 0.950},
        {"word": " people", "start": 114.45, "end": 114.54, "prob": 0.994},
        {"word": " can", "start": 114.54, "end": 114.76, "prob": 0.995},
        {"word": " leave.", "start": 114.76, "end": 114.92, "prob": 0.945},
        {"word": " Achim", "start": 115.22, "end": 115.46, "prob": 0.709},
        {"word": " Bhamadhi,", "start": 115.46, "end": 115.82, "prob": 0.411},
        {"word": " you're", "start": 115.94, "end": 116.04, "prob": 0.992},
        {"word": " by", "start": 116.04, "end": 116.20, "prob": 0.998},
        {"word": " the", "start": 116.20, "end": 116.38, "prob": 0.997},
        {"word": " door,", "start": 116.38, "end": 116.62, "prob": 0.999},
        {"word": " aren't", "start": 116.74, "end": 116.88, "prob": 0.998},
        {"word": " you?", "start": 116.88, "end": 117.02, "prob": 1.000},
        {"word": " Are", "start": 118.66, "end": 119.18, "prob": 0.952},
        {"word": " you", "start": 119.18, "end": 119.32, "prob": 1.000},
        {"word": " already", "start": 119.32, "end": 119.60, "prob": 0.999},
        {"word": " gone?", "start": 119.60, "end": 119.90, "prob": 1.000},
    ]
    segs = [{"start": 110.50, "end": 119.90, "text": raw_text, "words": words}]

    pp = postprocessor
    processed, changes = pp.process_segments(segs)
    expected = "So anyhow, so people can leave. Ajahn Brahmali, you're by the door, aren't you? Are you already gone?"
    assert processed[0]["text"] == expected
    assert processed[0]["raw_text"] == raw_text
    assert len(processed[0]["words"]) == len(expected.split())
    assert any(
        c["category"] == "monastic_name"
        and c["original"] == "Achim Bhamadhi"
        and c["replacement"] == "Ajahn Brahmali"
        for c in changes
    )

    reprocessed, changes2 = pp.process_segments(processed, reset_from_raw=True)
    assert reprocessed[0]["text"] == expected
    assert len(changes2) == len(changes)

    no_op_text, no_op_changes = pp.apply_collocations(expected)
    assert no_op_text == expected
    assert no_op_changes == []


@pytest.mark.parametrize(
    ("raw_input", "expected"),
    [
        ("Achim Bhamadhi, you're by the door.", "Ajahn Brahmali, you're by the door."),
        ("I think Acha Bhamadhi records those classes.", "I think Ajahn Brahmali records those classes."),
        ("Ajahn Brahmari forgot something.", "Ajahn Brahmali forgot something."),
        ("If you think you're Ajahn Bhumali.", "If you think you're Ajahn Brahmali."),
        ("I don't always agree with Ajahn Ramali.", "I don't always agree with Ajahn Brahmali."),
        ("Being Ajahn Brahm, being Ajahn Brahmadi.", "Being Ajahn Brahm, being Ajahn Brahmali."),
        ("Thanks to Ajahn Brown's website.", "Thanks to Ajahn Brahm's website."),
        ("I have to talk to Arjun Brown about this.", "I have to talk to Ajahn Brahm about this."),
        ("Tomorrow Achim Brahm will be back.", "Tomorrow Ajahn Brahm will be back."),
        ("With Ajahn Sumaito in Scotland.", "With Ajahn Sumedho in Scotland."),
        ("Also Ajahn Sujata, my personal teacher.", "Also Ajahn Sujato, my personal teacher."),
        ("My name's Bhante Sajjato.", "My name's Bhante Sujato."),
        ("My name is Ajahn Santuti.", "My name is Ajahn Santutthi."),
        ("Our abbot Ajahn Hasapanya.", "Our abbot Ajahn Hasapanna."),
        ("Weekend retreat with Venerable Moodoo.", "Weekend retreat with Venerable Mudu."),
        ("Get Venerable Sunio to fire away.", "Get Venerable Sunyo to fire away."),
        ("As Venerable Sunya had it before.", "As Venerable Sunyo had it before."),
        ("The Venerable Mahamogalana rose from meditation.", "The Venerable Mahamoggallana rose from meditation."),
        ("The Venerable Rattapala seated at the root of a tree.", "The Venerable Ratthapala seated at the root of a tree."),
        ("Approached the Venerable Samidhi.", "Approached the Venerable Samiddhi."),
        ("When Ayya Kama walked past.", "When Ayya Khema walked past."),
        ("Former abbot Ajahn Chakaro.", "Former abbot Ajahn Jagaro."),
        ("Ajahn Liyam says that.", "Ajahn Liam says that."),
        ("Myself and Bhante Bodhidatsha will go.", "Myself and Bhante Bodhidhaja will go."),
    ],
)
def test_monastic_name_corrector_corpus_variants(monastic_name_corrector, raw_input: str, expected: str):
    """Verifies generalized articulatory matching across real corpus title+name garblings."""
    cleaned, changes = monastic_name_corrector.correct_text(raw_input)
    assert cleaned == expected
    assert len(changes) >= 1


@pytest.mark.parametrize(
    "safe_text",
    [
        "We always used to say Ajahn Mosquito.",
        "That is my name, Ajahn Donut.",
        "There is no Ajahn Api, there is no Ajahn Brahmali.",
        "He was an amazing monk, Ajahn Singh Thong.",
        "How many Ajahn Brahms does it take?",
        "Venerable Sir we went to the monastery.",
        "The Venerable One remained silent.",
        "In the Bhikkhuni Samyutta, this amazing bhikkhuni.",
        "And the Bhikkhu Sangyuta is the last one.",
        "And the Venerable Bharadvaja became one of the Arahants.",
        "The Venerable Kundadhana was seated.",
        "This is Venerable Chi Kwong, born in Perth.",
        "It was Ajahn Yana sending him off.",
        "So like Ajahn Ram said you know.",
        "Ajahn Mian, one of the forest monks.",
        "Venerable Pasama was helping.",
        "So Ajahn Chakko got the first try.",
        "Arjun went home today.",
        "Then the Blessed One told the venerable Ananda.",
        "It's like Ajahn Kama. He'll come along.",
        "As Bhante Sudhatta said earlier.",
        "If you invited the great Venerable Chandawisudi to a meal.",
    ],
)
def test_monastic_name_corrector_false_positive_guards(monastic_name_corrector, safe_text: str):
    """Ensures nicknames, distinct elders, canonical Pali sutta terms, and prose are never rewritten."""
    cleaned, changes = monastic_name_corrector.correct_text(safe_text)
    assert cleaned == safe_text
    assert changes == []


@pytest.mark.parametrize(
    "raw_chant,expected_chant",
    [
        (
            "buddhang, dhammang, sangkhang, namah, sami So today we look at this sutta.",
            "Buddham Dhammam Sangham namassami So today we look at this sutta.",
        ),
        (
            "Dhatiyampi Buddhang Sarnangajami",
            "Dutiyampi Buddham saranam gacchami",
        ),
        (
            "tatyampi buddhang saranam kachami",
            "Tatiyampi Buddham saranam gacchami",
        ),
        (
            "Sanghang Saradangacami",
            "Sangham saranam gacchami",
        ),
        (
            "Swagato bhagavata dhammo Dhammang Namastami",
            "Swagato bhagavata dhammo Dhammam namassami",
        ),
        (
            "Bhagavata Dhammo Dhammanga Namasami",
            "Bhagavata Dhammo Dhammam namassami",
        ),
        (
            "Ano bhagavato savakasangho sanghang namami",
            "Ano bhagavato savakasangho Sangham namami",
        ),
        (
            "Supatipano Bhagavato Sawakasanggo Sanghangnamami",
            "Supatipano Bhagavato Sawakasanggo Sangham namami",
        ),
    ],
)
def test_pali_formula_matcher_extended_chanting_and_homage(pali_formula_matcher, raw_chant: str, expected_chant: str):
    """Verifies split namah-sami, gajami/kachami refuge, and evening homage chanting forms."""
    cleaned, changes = pali_formula_matcher.correct_text(raw_chant)
    assert cleaned == expected_chant
    assert len(changes) >= 1


def test_pali_formula_matcher_does_not_rewrite_pali_grammar_discussion(pali_formula_matcher):
    """Ensures non-chanting English/Pali discussion with Dhammang is left untouched."""
    prose = "You need Dhammang or Dhammena or something like that. So it's very hard to find things."
    cleaned, changes = pali_formula_matcher.correct_text(prose)
    assert cleaned == prose
    assert changes == []


def test_pali_formula_matcher_consumes_split_tail_amin_without_swallowing_prose(pali_formula_matcher):
    """Verifies split 'namasa amin' / 'namatsa amin' tails are absorbed cleanly while complete 'namassami so ...' stays intact."""
    out1, ch1 = pali_formula_matcher.correct_text("Swagato bhagavata dhammo dhammang namatsa amin")
    assert out1 == "Swagato bhagavata dhammo Dhammam namassami"
    assert len(ch1) == 1

    out2, ch2 = pali_formula_matcher.correct_text("buddhantamang sangha namasa amin There is so much missing.")
    assert out2 == "Buddham Dhammam Sangham namassami There is so much missing."
    assert len(ch2) == 1

    safe = "Buddham Dhammam Sangham namassami so today we talk"
    out3, ch3 = pali_formula_matcher.correct_text(safe)
    assert out3 == safe
    assert ch3 == []
