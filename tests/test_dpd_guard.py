"""
Unit tests for modular, reversible DPD post-processing guardrails (`deeper_dhamma.dpd_guard`)
and their integration in `deeper_dhamma.postprocess.TranscriptPostProcessor`.
"""

import pytest

from deeper_dhamma.config import DPD_DB_PATH
from deeper_dhamma.dpd_guard import (
    DpdPhoneticPolicy,
    DpdValidVocabularyGuard,
    filter_dpd_context_keywords,
    select_best_phonetic_candidate,
)
from deeper_dhamma.postprocess import TranscriptPostProcessor, deduplicate_stutters


def test_dpd_policy_reversibility_toggle(postprocessor):
    """Disabling `enable_dpd_phonetic` halts DPD phonetic rewrites while preserving curated lexicon rules."""
    if not DPD_DB_PATH.exists():
        pytest.skip("Local dpd.db not downloaded")

    text = "The monk overcame Tinnamida and saw the bright nimata."
    words = [
        {"word": " The", "start": 0.0, "end": 0.2, "prob": 0.95},
        {"word": " monk", "start": 0.2, "end": 0.5, "prob": 0.95},
        {"word": " overcame", "start": 0.5, "end": 0.9, "prob": 0.95},
        {"word": " Tinnamida", "start": 0.9, "end": 1.4, "prob": 0.50},
        {"word": " and", "start": 1.4, "end": 1.6, "prob": 0.95},
        {"word": " saw", "start": 1.6, "end": 1.8, "prob": 0.95},
        {"word": " the", "start": 1.8, "end": 2.0, "prob": 0.95},
        {"word": " bright", "start": 2.0, "end": 2.3, "prob": 0.95},
        {"word": " nimata.", "start": 2.3, "end": 2.8, "prob": 0.50},
    ]
    ctx = "sloth and torpor dullness drowsiness meditation sign mental image"

    cleaned_on, _, changes_on = postprocessor.apply_phonetic_lexicon(text, words, surrounding_context=ctx)
    assert "thinamiddha" in cleaned_on
    assert "nimitta." in cleaned_on
    assert len(changes_on) == 2

    pp_disabled = TranscriptPostProcessor(dpd_policy=DpdPhoneticPolicy(enable_dpd_phonetic=False))
    cleaned_off, _, changes_off = pp_disabled.apply_phonetic_lexicon(text, words, surrounding_context=ctx)
    assert "Tinnamida" in cleaned_off
    assert "nimitta." in cleaned_off
    assert len(changes_off) == 1


def test_dpd_valid_vocabulary_guard_graceful_skip_and_protection(tmp_path, dpd_guard):
    """Guard skips cleanly when dpd.db is missing and protects valid EBT Pali forms when present."""
    missing_guard = DpdValidVocabularyGuard(dpd_db_path=tmp_path / "missing_dpd.db")
    assert missing_guard.available is False
    assert missing_guard.is_valid_pali("bhante") is False

    if dpd_guard is None:
        pytest.skip("Local dpd.db not downloaded")

    live_guard = dpd_guard
    assert live_guard.available is True
    for valid_word in ("bhante", "santutthi", "manussa", "vicaya", "aghata", "parisa"):
        assert live_guard.is_valid_pali(valid_word) is True

    for misspelled_word in ("tinnamida", "samasankhapa"):
        assert live_guard.is_valid_pali(misspelled_word) is False


def test_select_best_phonetic_candidate_ranking_and_length_filter():
    """Verifies similarity ranking, curated tie-breaking, generic stopword filtering, and DPD min length."""
    policy = DpdPhoneticPolicy()
    assert filter_dpd_context_keywords(["name", "good", "buddha", "drowsiness"], policy) == ["buddha", "drowsiness"]

    # 1. Similarity ranking: anurudha -> anuruddha beats anuradha
    cands_anuruddha = [
        {"pali_plain": "anuradha", "context_keywords": ["buddha", "monk"], "is_dpd": True},
        {"pali_plain": "anuruddha", "context_keywords": ["buddha", "monk"], "is_dpd": True},
    ]
    best = select_best_phonetic_candidate("anurudha", cands_anuruddha, "the monk spoke to the buddha", policy)
    assert best is not None
    assert best[0]["pali_plain"] == "anuruddha"

    # 2. Short 5-7 char DPD candidates are rejected by dpd_min_length=8
    for tok, target in [("dhanha", "dhana"), ("bhante", "bhanta"), ("wanna", "vanna"), ("chiana", "channa")]:
        short_cands = [{"pali_plain": target, "context_keywords": ["craving", "speech", "grove"], "is_dpd": True}]
        assert select_best_phonetic_candidate(tok, short_cands, "craving speech grove", policy) is None

    # 3. Longer high-similarity DPD candidates pass
    for tok, target, kw in [
        ("tinnamida", "thinamiddha", "dullness"),
        ("samasankhapa", "sammasankappa", "motivation"),
        ("mahamogalana", "mahamoggallana", "disciple"),
    ]:
        long_cands = [{"pali_plain": target, "context_keywords": [kw], "is_dpd": True}]
        res = select_best_phonetic_candidate(tok, long_cands, f"discussing {kw} in meditation", policy)
        assert res is not None, f"Expected '{tok}' -> '{target}' to pass"
        assert res[0]["pali_plain"] == target

    # 4. Curated candidates win over DPD candidates on a similarity tie
    tie_cands = [
        {"pali_plain": "sammasankappo", "context_keywords": ["motivation"], "is_dpd": True},
        {"pali_plain": "sammasankappa", "context_keywords": ["motivation"], "is_dpd": False},
    ]
    tie_best = select_best_phonetic_candidate("sammasankap", tie_cands, "right motivation", policy)
    assert tie_best is not None
    assert tie_best[0]["pali_plain"] == "sammasankappa"
    assert tie_best[0]["is_dpd"] is False


def test_postprocess_protects_colloquial_titles_and_sadhu_reduplication(postprocessor):
    """Verifies sadhu reduplication is kept and protected words/titles are never rewritten."""
    # 1. 'sadhu sadhu' preserved by stutter deduplication
    dedup_text, _, dedup_changes = deduplicate_stutters(
        "sadhu sadhu sadhu",
        [
            {"word": " sadhu", "start": 0.0, "end": 0.3, "prob": 0.88},
            {"word": " sadhu", "start": 0.35, "end": 0.65, "prob": 0.88},
            {"word": " sadhu", "start": 0.70, "end": 1.0, "prob": 0.88},
        ],
    )
    assert dedup_text == "sadhu sadhu sadhu"
    assert dedup_changes == []

    # 2. Protected colloquial words, titles, and valid Pali terms are not rewritten
    pp = postprocessor
    text = "I wanna visit Diana Grove with Bhante and feel santutthi."
    words = [
        {"word": " I", "start": 0.0, "end": 0.2, "prob": 0.95},
        {"word": " wanna", "start": 0.2, "end": 0.5, "prob": 0.45},
        {"word": " visit", "start": 0.5, "end": 0.8, "prob": 0.95},
        {"word": " Diana", "start": 0.8, "end": 1.1, "prob": 0.45},
        {"word": " Grove", "start": 1.1, "end": 1.4, "prob": 0.95},
        {"word": " with", "start": 1.4, "end": 1.6, "prob": 0.95},
        {"word": " Bhante", "start": 1.6, "end": 1.9, "prob": 0.45},
        {"word": " and", "start": 1.9, "end": 2.1, "prob": 0.95},
        {"word": " feel", "start": 2.1, "end": 2.4, "prob": 0.95},
        {"word": " santutthi.", "start": 2.4, "end": 2.9, "prob": 0.45},
    ]
    cleaned, _, changes = pp.apply_phonetic_lexicon(
        text,
        words,
        surrounding_context="buddha monk color wealth happy glad meditation",
    )
    assert cleaned == text
    assert changes == []


def test_dpd_guard_does_not_block_curated_core_recoveries(postprocessor):
    """
    With DpdValidVocabularyGuard active, curated core recoveries (Janna -> jhana,
    kanda -> khandha) must still fire while valid Pali forms remain protected against DPD candidates.
    """
    if not DPD_DB_PATH.exists():
        pytest.skip("Local dpd.db not downloaded")

    pp = postprocessor

    # 1. Curated core recoveries must NOT be blocked by rare DPD homographs (janna, kanda)
    text_curated = "Entering deep Janna and contemplating the fifth kanda."
    words_curated = [
        {"word": " Entering", "start": 0.0, "end": 0.4, "prob": 0.95},
        {"word": " deep", "start": 0.4, "end": 0.7, "prob": 0.95},
        {"word": " Janna", "start": 0.7, "end": 1.1, "prob": 0.50},
        {"word": " and", "start": 1.1, "end": 1.3, "prob": 0.95},
        {"word": " contemplating", "start": 1.3, "end": 1.8, "prob": 0.95},
        {"word": " the", "start": 1.8, "end": 2.0, "prob": 0.95},
        {"word": " fifth", "start": 2.0, "end": 2.3, "prob": 0.95},
        {"word": " kanda.", "start": 2.3, "end": 2.8, "prob": 0.50},
    ]
    cleaned_curated, _, changes_curated = pp.apply_phonetic_lexicon(
        text_curated,
        words_curated,
        surrounding_context="meditation stillness aggregates form feeling consciousness",
    )
    assert "jhana" in cleaned_curated
    assert "khandha." in cleaned_curated
    assert len(changes_curated) == 2

    # 2. Valid Pali words (santutthi, manussa) remain protected against DPD-sourced candidates
    text_valid = "The manussa cultivated santutthi."
    words_valid = [
        {"word": " The", "start": 0.0, "end": 0.2, "prob": 0.95},
        {"word": " manussa", "start": 0.2, "end": 0.7, "prob": 0.45},
        {"word": " cultivated", "start": 0.7, "end": 1.2, "prob": 0.95},
        {"word": " santutthi.", "start": 1.2, "end": 1.7, "prob": 0.45},
    ]
    cleaned_valid, _, changes_valid = pp.apply_phonetic_lexicon(
        text_valid,
        words_valid,
        surrounding_context="human being happy contented mind monk",
    )
    assert cleaned_valid == text_valid
    assert changes_valid == []


def test_homage_nikaya_and_sutta_citation_corrections(postprocessor):
    """
    Verifies deterministic Namakkara homage correction, dj->j phonetic skeleton folding,
    Nikaya collection anchors, and sutta-number-anchored title correction on pb29013149 turn 0
    while preserving non-name English phrases and negations.
    """
    from deeper_dhamma.dpd_guard import DpdSuttaCitationCorrector
    from deeper_dhamma.postprocess import phonetic_skeleton

    assert phonetic_skeleton("Madjima") == phonetic_skeleton("Majjhima")

    pp = postprocessor
    pb29013149_turn0 = (
        "Namo Uttasa Bhagavato Arhato Sama Sambutasa "
        "Namo Uttasa Bhagavato Arhato Sama Sambutasa "
        "Namo Uttasa Bhagavato Arhato Sama Sambutasa "
        "So this is a really nice Sutta, it's Madjima 41 called Slekha Sutta, the Brahmins of Sala."
    )
    segs, changes = pp.process_segments([{"start": 0.0, "end": 12.0, "text": pb29013149_turn0}])
    assert segs[0]["text"] == (
        "Namo tassa bhagavato arahato sammasambuddhassa "
        "Namo tassa bhagavato arahato sammasambuddhassa "
        "Namo tassa bhagavato arahato sammasambuddhassa "
        "So this is a really nice Sutta, it's Majjhima 41 called Saleyyaka Sutta, the Brahmins of Sala."
    )
    assert any(c["category"] == "pali_chanting" and c["count"] == 3 for c in changes)

    # Nikaya anchors
    nik_text, nik_changes = pp.apply_collocations("From Sangyuta Nikaya and Majima 19.")
    assert nik_text == "From Samyutta Nikaya and Majjhima 19."
    assert len(nik_changes) == 2

    # Sutta citation false-positive guards & reversibility toggle
    if not DPD_DB_PATH.exists():
        pytest.skip("Local dpd.db not downloaded")

    for safe_text in (
        "Majjhima Nikaya 21, the beautiful sutta.",
        "SN 22 33 is actually what that sutta is.",
        "MN 129 so is it probably not this is actually from cetana Karaniya Sutta.",
    ):
        out_txt, out_ch = pp.sutta_corrector.correct_text(safe_text)
        assert out_txt == safe_text
        assert out_ch == []

    off_corrector = DpdSuttaCitationCorrector(enabled=False)
    off_txt, off_ch = off_corrector.correct_text("Majjhima 41 called Slekha Sutta.")
    assert off_txt == "Majjhima 41 called Slekha Sutta."
    assert off_ch == []


def test_bswa_doubtful_fixes_name_protection_and_casing(postprocessor):
    """
    Regression tests for BSWA December 2026 doubtful-fixes feedback:
    1. Proper/monastic names (Chunda, Arana Wehari, Potipada) are not corrupted into common Pali nouns.
    2. DPD proper names (Potapada -> Potthapada, Gatikara -> Ghatikara, Posehnadi -> Pasenadi) keep Title Case.
    3. Valid Pali headwords (sabba, bhikkhuni) stay intact and 'Sammita ... Vipassana' resolves to 'Samatha'.
    """
    pp = postprocessor

    # 1. Protected names & collocation anchors
    segs = [
        {
            "start": 0.0,
            "end": 10.0,
            "text": (
                "Chunda met Arana Wehari and discussed Potipada in DN 9, "
                "noting sabba sankara samatha and a great bhikkhuni arahat."
            ),
            "words": [
                {"word": f" {w}", "start": i * 0.4, "end": (i + 1) * 0.4, "prob": 0.45}
                for i, w in enumerate(
                    "Chunda met Arana Wehari and discussed Potipada in DN 9, "
                    "noting sabba sankara samatha and a great bhikkhuni arahat.".split()
                )
            ],
        },
        {
            "start": 10.0,
            "end": 18.0,
            "text": "In Sammita meditation and Vipassana meditation, Cunda and Bhante Aranavihari practiced.",
            "words": [
                {"word": f" {w}", "start": 10.0 + i * 0.4, "end": 10.0 + (i + 1) * 0.4, "prob": 0.45}
                for i, w in enumerate(
                    "In Sammita meditation and Vipassana meditation, Cunda and Bhante Aranavihari practiced.".split()
                )
            ],
        },
    ]
    out, _ = pp.process_segments(segs)
    assert "Chunda met Aranavihari" in out[0]["text"]
    assert "Potthapada in DN 9" in out[0]["text"]
    assert "sabba sankara samatha" in out[0]["text"]
    assert "bhikkhuni arahat" in out[0]["text"]
    assert "In Samatha meditation and Vipassana meditation" in out[1]["text"]

    # 2. Capitalized DPD proper-name recoveries keep Title Case
    if not DPD_DB_PATH.exists():
        pytest.skip("Local dpd.db not downloaded")

    prop_segs = [
        {
            "start": 0.0,
            "end": 5.0,
            "text": "The Buddha spoke with Potapada, Gatikara, and King Posehnadi.",
            "words": [
                {"word": f" {w}", "start": i * 0.4, "end": (i + 1) * 0.4, "prob": 0.45}
                for i, w in enumerate("The Buddha spoke with Potapada, Gatikara, and King Posehnadi.".split())
            ],
        },
        {
            "start": 5.0,
            "end": 10.0,
            "text": "The wandering ascetic and the potter and the king of Kosala listened.",
            "words": [
                {"word": f" {w}", "start": 5.0 + i * 0.4, "end": 5.0 + (i + 1) * 0.4, "prob": 0.95}
                for i, w in enumerate("The wandering ascetic and the potter and the king of Kosala listened.".split())
            ],
        },
    ]
    prop_out, _ = pp.process_segments(prop_segs)
    assert prop_out[0]["text"] == "The Buddha spoke with Potthapada, Ghatikara, and King Pasenadi."


def test_bswa_pali_fixes_and_brahm_glosses(postprocessor):
    """Verifies BSWA Whisper fix rules, English context guards, and Ajahn Brahm lexicon glosses."""
    pp = postprocessor
    raw = (
        "In meditation, when sannyā and sannyas fade, jitta settles, vinyana clears, "
        "akusala damas drop away, vinnia guides maga and pala, "
        "and Jnana Ponica taught weightfulness."
    )
    out, _ = pp.process_segments([{"start": 0.0, "end": 8.0, "text": raw}])
    txt = out[0]["text"]
    for expected in ("sanna and sanna", "citta settles", "vinnana clears", "akusala dhamma", "vinaya guides magga and phala", "Nyanaponika taught wakefulness"):
        assert expected in txt

    # Context guard prevents false positives on political acronyms
    safe, _ = pp.process_segments([{"start": 0.0, "end": 2.0, "text": "He attended a MAGA rally."}])
    assert safe[0]["text"] == "He attended a MAGA rally."

    # Ajahn Brahm glosses from pali-terms.tsv
    assert pp.lexicon_db.lookup_term("avijja")["translation_brahm"] == "delusion"
    assert pp.lexicon_db.lookup_term("anatta")["translation_brahm"] == "non-self"
    assert pp.lexicon_db.lookup_term("upekkha")["translation_brahm"] == "equanimity"
    assert pp.lexicon_db.lookup_term("parimukham")["translation_brahm"] == "give priority (to establishing mindfulness)"
