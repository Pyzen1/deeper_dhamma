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

from deeper_dhamma.config import BUDDHISM_LEXICON_DB_PATH, DPD_DB_PATH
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

# Rare DPD homographs that Whisper reliably emits for curated core Pāḷi terms
# (e.g. 'jañña' -> 'jhāna', 'kaṇḍa' -> 'khandha', 'saṅkāra' -> 'saṅkhāra').
CURATED_HOMOGRAPH_OVERRIDES: FrozenSet[str] = frozenset({
    "janna", "kanda", "sankara",
})


@dataclass(frozen=True)
class DpdPhoneticPolicy:
    """Policy thresholds governing curated vs. DPD phonetic recovery in post-processing."""

    enable_dpd_phonetic: bool = True
    enable_sutta_citation_correction: bool = True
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
    is_capitalized: bool = False,
) -> Optional[Tuple[Dict, str, float]]:
    """
    Selects the highest-similarity context-confirmed phonetic candidate for `clean_tok`.

    Returns `None` if `clean_tok` already matches a candidate exactly or if no candidate
    satisfies policy length, similarity, valid-Pāḷi guard (for both DPD and curated
    candidates outside `CURATED_HOMOGRAPH_OVERRIDES`), and word-boundary context
    keyword guardrails. When `is_capitalized` is True, proper-name candidates are
    preferred over common-noun candidates sharing the same phonetic skeleton.
    """
    is_valid_dpd_token: Optional[bool] = None
    passing: List[Tuple[Dict, str, float]] = []

    for cand in candidates:
        target = cand["pali_plain"]
        if clean_tok == target:
            return None

        is_dpd = bool(cand.get("is_dpd"))
        is_proper = bool(cand.get("is_proper_name"))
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
            min_sim = (
                min(policy.dpd_min_similarity, policy.curated_min_similarity)
                if (is_capitalized and is_proper)
                else policy.dpd_min_similarity
            )
        else:
            if len(target) < policy.curated_min_length:
                continue
            if dpd_guard is not None and clean_tok not in CURATED_HOMOGRAPH_OVERRIDES:
                if is_valid_dpd_token is None:
                    is_valid_dpd_token = dpd_guard.is_valid_pali(clean_tok)
                if is_valid_dpd_token:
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

    passing.sort(
        key=lambda item: (
            0 if (is_capitalized and item[0].get("is_proper_name")) else 1,
            -item[2],
            1 if item[0].get("is_dpd") else 0,
            item[0]["pali_plain"],
        )
    )
    return passing[0]


_CIT_NON_NAME_WORDS: FrozenSet[str] = frozenset({
    "beautiful", "famous", "short", "long", "great", "little", "small",
    "other", "first", "second", "third", "fourth", "fifth", "that", "this",
    "those", "these", "which", "what", "some", "whole", "entire", "nice",
    "good", "same", "next", "last", "main", "very", "particular", "following",
    "earlier", "previous", "opening", "closing", "favorite", "favourite",
    "well", "also", "then", "here", "there", "such", "many", "most",
})

_CIT_COLLECTION_MAP: Dict[str, str] = {
    "mn": "mn",
    "majjhima": "mn",
    "dn": "dn",
    "digha": "dn",
    "sn": "sn",
    "samyutta": "sn",
    "an": "an",
    "anguttara": "an",
}

_SUTTA_CITATION_RE = re.compile(
    r"\b(MN|DN|SN|AN|Majjhima|Digha|Samyutta|Anguttara)(?:\s+Nik[aā]ya)?\s+"
    r"(?:number\s+|no\.?\s+|sutta\s+)?(\d+(?:\.\d+)?)\b"
    r"([^.?!]{0,55}?)"
    r"\b((?:(?:Maha|Cula|Chula|Trula|Arya|Dveda|Vitakka|Bala|Utesa|Paha|Akiwachi)\s+)?"
    r"[A-Za-zāīūṭḍṇṅñḷṃṁ\-]{4,24})\s+Sutta\b",
    re.IGNORECASE,
)

_CIT_NEGATION_RE = re.compile(r"\b(?:not|rather|instead|actually\s+from)\b", re.IGNORECASE)
_CIT_NAMING_BRIDGE_RE = re.compile(r"\b(?:called|known\s+as|titled|named)\b", re.IGNORECASE)


def _consonant_skeleton(plain_text: str) -> str:
    """Strips vowels and collapses doubled consonants for consonant-similarity comparison."""
    w = re.sub(r"[^a-z]", "", plain_text.lower())
    if not w:
        return ""
    w = w.replace("ph", "p").replace("bh", "b").replace("dh", "d").replace("th", "t")
    w = w.replace("kh", "k").replace("gh", "g").replace("jh", "j").replace("ch", "c")
    w = w.replace("sh", "s").replace("ck", "k").replace("qu", "k").replace("v", "w").replace("y", "j")
    cons = [ch for ch in w if ch not in "aeiouh"]
    out: List[str] = []
    for ch in cons:
        if not out or out[-1] != ch:
            out.append(ch)
    return "".join(out)


def _format_canonical_sutta_title(raw_title: str) -> str:
    """Normalizes a DPD/SuttaCentral title into clean ASCII Title Case `<Name> Sutta`."""
    plain = strip_diacritics(raw_title)
    plain = re.sub(r"\s+", " ", plain).strip()
    if plain.endswith("sutta") and not plain.endswith(" sutta") and len(plain) > 6:
        plain = f"{plain[:-5]} sutta"
    return " ".join(part.capitalize() for part in plain.split())


class DpdSuttaCitationCorrector:
    """
    Corrects heavily mangled `<Name> Sutta` mentions when immediately anchored by an
    explicit Nikāya + sutta number (e.g. `Majjhima 41 called Slekha Sutta` -> `Saleyyaka Sutta`).
    """

    def __init__(
        self,
        dpd_db_path: Optional[Path | str] = None,
        lexicon_db_path: Optional[Path | str] = None,
        enabled: bool = True,
    ):
        self.dpd_db_path = Path(dpd_db_path) if dpd_db_path is not None else DPD_DB_PATH
        self.lexicon_db_path = Path(lexicon_db_path) if lexicon_db_path is not None else BUDDHISM_LEXICON_DB_PATH
        self.enabled = enabled
        self._canon_by_code: Optional[Dict[str, str]] = None
        self._non_name_words: Optional[FrozenSet[str]] = None

    def _ensure_loaded(self) -> Tuple[Dict[str, str], FrozenSet[str]]:
        if self._canon_by_code is not None and self._non_name_words is not None:
            return self._canon_by_code, self._non_name_words

        canon: Dict[str, str] = {}
        non_names = set(_CIT_NON_NAME_WORDS)

        if self.enabled and self.dpd_db_path.exists():
            conn: Optional[sqlite3.Connection] = None
            try:
                conn = sqlite3.connect(f"file:{self.dpd_db_path.as_posix()}?mode=ro", uri=True)
                for sc_code, sc_sutta, dpd_sutta in conn.execute(
                    """
                    SELECT sc_code, sc_sutta, dpd_sutta
                    FROM sutta_info
                    WHERE dpd_code NOT LIKE '%-%' AND sc_code != '';
                    """
                ):
                    code = str(sc_code).strip().lower()
                    raw_t = (sc_sutta or dpd_sutta or "").strip()
                    if not code or not raw_t:
                        continue
                    formatted = _format_canonical_sutta_title(raw_t)
                    if formatted.lower().endswith(" sutta") and code not in canon:
                        canon[code] = formatted

                for (lk,) in conn.execute(
                    "SELECT lookup_key FROM lookup WHERE epd != '' AND epd IS NOT NULL;"
                ):
                    if lk and re.fullmatch(r"[a-z]{4,}", lk):
                        non_names.add(lk)
            except Exception as exc:
                logger.debug("Could not load DPD sutta citations from %s: %s", self.dpd_db_path, exc)
            finally:
                if conn is not None:
                    conn.close()

        # Fallback / supplement from buddhism_lexicon.db suttacentral.net/<uid> URLs
        if self.enabled and self.lexicon_db_path.exists():
            lconn: Optional[sqlite3.Connection] = None
            try:
                lconn = sqlite3.connect(f"file:{self.lexicon_db_path.as_posix()}?mode=ro", uri=True)
                for plain, source_url in lconn.execute(
                    "SELECT pali_plain, source_url FROM v_terms WHERE category = 'sutta_canon' AND source_url LIKE 'https://suttacentral.net/%';"
                ):
                    uid = str(source_url).rstrip("/").rsplit("/", 1)[-1].lower()
                    if re.fullmatch(r"(?:dn|mn|sn|an)\d+(?:\.\d+)?", uid) and uid not in canon:
                        formatted = _format_canonical_sutta_title(plain)
                        if formatted.lower().endswith(" sutta"):
                            canon[uid] = formatted
            except Exception as exc:
                logger.debug("Could not supplement sutta citations from %s: %s", self.lexicon_db_path, exc)
            finally:
                if lconn is not None:
                    lconn.close()

        self._canon_by_code = canon
        self._non_name_words = frozenset(non_names)
        return self._canon_by_code, self._non_name_words

    def correct_text(self, text: str) -> Tuple[str, List[Dict]]:
        """Replaces misheard `<Name> Sutta` spans anchored by explicit Nikāya citations."""
        if not self.enabled or not text or "sutta" not in text.lower():
            return text, []

        canon_by_code, non_names = self._ensure_loaded()
        if not canon_by_code:
            return text, []

        changes: Dict[str, Dict] = {}
        out_parts: List[str] = []
        last_end = 0

        for m in _SUTTA_CITATION_RE.finditer(text):
            coll_raw = m.group(1).lower()
            num = m.group(2)
            bridge = m.group(3)
            spoken_name = m.group(4)

            code_prefix = _CIT_COLLECTION_MAP.get(coll_raw)
            if not code_prefix:
                continue
            code = f"{code_prefix}{num}"
            canon_title = canon_by_code.get(code)
            if not canon_title:
                continue

            if _CIT_NEGATION_RE.search(bridge):
                continue

            title_words = [re.sub(r"[^a-z]", "", w) for w in strip_diacritics(spoken_name).split()]
            title_words = [w for w in title_words if w]
            if not title_words or all(w in non_names for w in title_words):
                continue

            spoken_plain = "".join(title_words)
            canon_stem = re.sub(r"\s+sutta$", "", canon_title.lower())
            canon_plain = re.sub(r"[^a-z]", "", canon_stem)
            if not spoken_plain or not canon_plain or spoken_plain == canon_plain:
                continue

            raw_sim = difflib.SequenceMatcher(None, spoken_plain, canon_plain).ratio()
            cons_sim = difflib.SequenceMatcher(
                None,
                _consonant_skeleton(spoken_plain),
                _consonant_skeleton(canon_plain),
            ).ratio()
            has_naming_bridge = bool(_CIT_NAMING_BRIDGE_RE.search(bridge))

            accepted = (raw_sim >= 0.62) or (
                has_naming_bridge
                and len(spoken_plain) >= 5
                and raw_sim >= 0.48
                and cons_sim >= 0.65
            )
            if not accepted:
                continue

            # Replace only the `<spoken_name> Sutta` portion starting at m.start(4)
            sutta_start = m.start(4)
            sutta_end = m.end(0)
            orig_span = text[sutta_start:sutta_end]
            if orig_span.lower() == canon_title.lower():
                continue

            out_parts.append(text[last_end:sutta_start])
            out_parts.append(canon_title)
            last_end = sutta_end

            key = f"{orig_span} -> {canon_title}"
            if key not in changes:
                changes[key] = {
                    "original": orig_span,
                    "replacement": canon_title,
                    "category": "sutta_canon",
                    "explanation": f"Sutta citation anchor ({code.upper()} -> {canon_title})",
                    "rationale": f"Citation '{code.upper()}' + sim={raw_sim:.2f}, cons_sim={cons_sim:.2f}",
                    "count": 0,
                }
            changes[key]["count"] += 1

        if last_end == 0:
            return text, []

        out_parts.append(text[last_end:])
        return "".join(out_parts), list(changes.values())
