"""
Modular, Reversible DPD Post-Processing Policy & Vocabulary Guardrails.

Isolates all Digital Pāḷi Dictionary (DPD) phonetic matching thresholds,
generic context-keyword stopwords, similarity-ranked candidate selection,
and valid-Pāḷi vocabulary protection from `deeper_dhamma.postprocess`.

Disabling DPD phonetic recovery is a one-flag change (`enable_dpd_phonetic=False`)
without affecting `buddhism_lexicon.db`, curated rules, or the Web UI companion.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import difflib
import logging
from pathlib import Path
import re
import sqlite3
from typing import Dict, FrozenSet, Iterable, List, Optional, Tuple

from deeper_dhamma.config import DPD_DB_PATH
from deeper_dhamma.lexicon import strip_diacritics

logger = logging.getLogger("dpd_guard")

DEFAULT_GENERIC_DPD_CONTEXT_STOPWORDS: FrozenSet[str] = frozenset({
    "name", "good", "high", "time", "life", "part", "form", "back", "down",
    "made", "long", "great", "kind", "type", "sort", "place", "thing",
    "person", "people", "word", "called", "known", "used", "same",
    "different", "little", "large", "small", "many", "much", "every",
    "another", "being", "state", "group", "order", "number", "point",
    "level", "right", "left", "hand", "head", "house", "come", "goes",
    "went", "done", "said", "says", "also", "very", "just", "only",
    "more", "most", "some", "such", "than", "then", "into", "from",
    "with", "that", "this", "have", "been", "will",
})


@dataclass(frozen=True)
class DpdPhoneticPolicy:
    """Policy thresholds governing curated vs. DPD phonetic recovery in post-processing."""

    enable_dpd_phonetic: bool = True
    dpd_min_length: int = 8
    dpd_min_similarity: float = 0.80
    curated_min_length: int = 5
    curated_min_similarity: float = 0.75
    generic_dpd_context_stopwords: FrozenSet[str] = field(
        default_factory=lambda: DEFAULT_GENERIC_DPD_CONTEXT_STOPWORDS
    )


class DpdValidVocabularyGuard:
    """
    Lazy, read-only guard against overwriting valid EBT Pāḷi forms.

    Reads `dpd_headwords` (`ebt_count > 0`) from local `dpd.db` once on demand
    and skips gracefully when `dpd.db` is absent or `enabled=False`.
    """

    def __init__(self, dpd_db_path: Optional[Path | str] = None, enabled: bool = True):
        self.dpd_db_path = Path(dpd_db_path) if dpd_db_path is not None else DPD_DB_PATH
        self.enabled = enabled
        self._valid_forms: Optional[FrozenSet[str]] = None

    def _ensure_loaded(self) -> FrozenSet[str]:
        if self._valid_forms is not None:
            return self._valid_forms

        if not self.enabled or not self.dpd_db_path.exists():
            self._valid_forms = frozenset()
            return self._valid_forms

        forms = set()
        conn: Optional[sqlite3.Connection] = None
        try:
            conn = sqlite3.connect(f"file:{self.dpd_db_path.as_posix()}?mode=ro", uri=True)
            for lemma_1, lemma_2 in conn.execute(
                "SELECT lemma_1, lemma_2 FROM dpd_headwords WHERE ebt_count > 0;"
            ):
                for raw in (lemma_1, lemma_2):
                    if not raw:
                        continue
                    stem = re.sub(r"\s+\d+(?:\.\d+)?$", "", str(raw)).strip("-")
                    plain = strip_diacritics(stem)
                    if len(plain) >= 5 and plain.isalpha():
                        forms.add(plain)
        except Exception as exc:
            logger.debug("Could not load DPD valid vocabulary guard from %s: %s", self.dpd_db_path, exc)
            forms = set()
        finally:
            if conn is not None:
                conn.close()

        self._valid_forms = frozenset(forms)
        return self._valid_forms

    @property
    def available(self) -> bool:
        """Returns True if local DPD valid Pāḷi vocabulary loaded non-empty."""
        return bool(self._ensure_loaded())

    def is_valid_pali(self, plain_token: str) -> bool:
        """Returns True if `plain_token` is already an attested EBT Pāḷi lemma/nominative."""
        if not self.enabled or not plain_token:
            return False
        return plain_token.lower() in self._ensure_loaded()


def filter_dpd_context_keywords(
    keywords: Iterable[str],
    policy: DpdPhoneticPolicy,
) -> List[str]:
    """Removes generic non-domain stopwords from DPD context keywords."""
    stops = policy.generic_dpd_context_stopwords
    return sorted({kw.strip().lower() for kw in keywords if kw and kw.strip().lower() not in stops})


def select_best_phonetic_candidate(
    clean_tok: str,
    candidates: List[Dict],
    ctx_lower: str,
    policy: DpdPhoneticPolicy,
    dpd_guard: Optional[DpdValidVocabularyGuard] = None,
) -> Optional[Tuple[Dict, str, float]]:
    """
    Selects the highest-similarity context-confirmed phonetic candidate for `clean_tok`.

    Returns `None` if `clean_tok` already matches a candidate exactly or if no candidate
    satisfies policy length, similarity, valid-Pāḷi guard (for DPD candidates), and
    word-boundary context keyword guardrails.
    """
    is_valid_dpd_token: Optional[bool] = None
    passing: List[Tuple[Dict, str, float]] = []

    for cand in candidates:
        target = cand["pali_plain"]
        if clean_tok == target:
            return None

        is_dpd = bool(cand.get("is_dpd"))
        if is_dpd:
            if not policy.enable_dpd_phonetic:
                continue
            if len(target) < policy.dpd_min_length or len(clean_tok) < policy.dpd_min_length:
                continue
            if dpd_guard is not None:
                if is_valid_dpd_token is None:
                    is_valid_dpd_token = dpd_guard.is_valid_pali(clean_tok)
                if is_valid_dpd_token:
                    continue
            min_sim = policy.dpd_min_similarity
        else:
            if len(target) < policy.curated_min_length:
                continue
            min_sim = policy.curated_min_similarity

        ratio = difflib.SequenceMatcher(None, clean_tok, target).ratio()
        if ratio < min_sim:
            continue

        matched_kw = None
        for kw in cand.get("context_keywords") or ():
            if kw and re.search(r"\b" + re.escape(kw), ctx_lower):
                matched_kw = kw
                break
        if not matched_kw:
            continue

        passing.append((cand, matched_kw, ratio))

    if not passing:
        return None

    passing.sort(key=lambda item: (-item[2], 1 if item[0].get("is_dpd") else 0, item[0]["pali_plain"]))
    return passing[0]
