"""
Modular, Reversible Stage 2a Suspect-Span Refinement Engine.

Detects short suspect spans from a fast Pass 1 transcript (low acoustic word
probability, residual Pāḷi/chant distortion markers, or heavy post-processing
edit density), builds a dynamic span-local Pāḷi vocabulary prompt via
`BuddhismLexiconDatabase.search_context()`, and selectively re-decodes ONLY those
flagged audio spans with a higher-capacity Pass 2 model (e.g. `large-v3`).

Disabled by default (`SpanRefinementPolicy(enabled=False)`).
"""

from __future__ import annotations

from dataclasses import dataclass
import difflib
import logging
import re
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple

import numpy as np

from deeper_dhamma.formula_matcher import DEFAULT_PALI_FORMULAS, PaliFormulaMatcher
from deeper_dhamma.lexicon import strip_diacritics
from deeper_dhamma.postprocess import COMMON_ENGLISH_PROTECTED_WORDS, clean_word_token
from deeper_dhamma.prompt_policy import (
    PromptSteeringPolicy,
    _dedupe_preserve_order,
    extract_title_pali_terms,
)

logger = logging.getLogger("span_refine")

_FORMULA_MATCHER = PaliFormulaMatcher()
_CANONICAL_FORMULA_COMBINED_RE = re.compile(
    r"\b(?:"
    + "|".join(
        re.escape(spec.canonical)
        for spec in sorted(DEFAULT_PALI_FORMULAS, key=lambda s: len(s.canonical), reverse=True)
    )
    + r")\b",
    re.IGNORECASE,
)
_CHANTING_PROMPT_RE = re.compile(
    r"\b(?:namo\w*|bhagav\w*|alahat\w*|arahat\w*|sambuddh\w*|namassam\w*|namasam\w*|"
    r"saranam|gaccham\w*|veramani|sikkhapadam|sikapadang|itipi\s+so|yatha\s+vari|bhavatu)\b",
    re.IGNORECASE,
)
_CANONICAL_CHANTING_TERMS: Tuple[str, ...] = (
    "Namo tassa bhagavato arahato sammasambuddhassa",
    "Buddham Dhammam Sangham namassami",
    "Buddham saranam gacchami",
    "Dhammam saranam gacchami",
    "Sangham saranam gacchami",
    "Itipi so bhagava araham sammasambuddho",
    "Veramani sikkhapadam samadiyami",
)
_DOTTED_INITIALISM_RE = re.compile(r"(?:[A-Za-z]\.){6,}[A-Za-z]?")
_MALFORMED_FAST_RE = re.compile(r"[A-Za-z]{24,}|(?:[A-Za-z]\.){6,}")
_FORMULA_FAST_SUBSTRINGS = (
    "namo", "bhagav", "bagav", "sammasamb", "sambuddh", "sambut",
    "namas", "namam", "namat", "damat", "gacch", "gach", "gajam", "kacch", "gacam",
)


def count_canonical_formulas(text: str) -> int:
    """Counts non-overlapping canonical Pali chanting formulas after accent-folded normalization."""
    if not text or not text.strip():
        return 0
    low = text.lower() if text.isascii() else strip_diacritics(text.lower())
    if not any(sub in low for sub in _FORMULA_FAST_SUBSTRINGS):
        return 0
    corrected, _ = _FORMULA_MATCHER.correct_text(text)
    return len(_CANONICAL_FORMULA_COMBINED_RE.findall(strip_diacritics(corrected)))


def find_malformed_mega_tokens(text: str) -> List[str]:
    """
    Detects Whisper ASR decoding degeneration tokens:
    - dotted initialism glitches (>= 6 dotted letters like 'A.T.P.S.O.B...')
    - hyphenated phonetic globs (non-initialisms with >= 4 hyphens, or >= 3 hyphens
      with length >= 20 and max part >= 5, preserving 'out-of-the-body' / 'H-E-A-V-E-N')
    - glued alphabetic blobs >= 24 chars without hyphens.
    """
    if not text or (text.count("-") < 3 and not _MALFORMED_FAST_RE.search(text)):
        return []
    malformed: List[str] = []
    for raw_tok in text.split():
        clean = raw_tok.strip(".,!?;:\"'()[]")
        if not clean:
            continue
        if clean.count(".") >= 6 and _DOTTED_INITIALISM_RE.fullmatch(clean):
            malformed.append(clean)
            continue
        if "-" in clean:
            parts = [p for p in clean.split("-") if p]
            is_initialism = len(parts) >= 2 and all(len(p) == 1 for p in parts)
            if not is_initialism:
                hyphen_count = clean.count("-")
                max_part_len = max((len(p) for p in parts), default=0)
                if hyphen_count >= 4 or (hyphen_count >= 3 and len(clean) >= 20 and max_part_len >= 5):
                    malformed.append(clean)
            continue
        alpha_len = len(re.sub(r"[^A-Za-z]", "", clean))
        if alpha_len >= 24:
            malformed.append(clean)
    return malformed


def _is_resolved_chant_only_span(
    seg: Dict[str, Any],
    policy: SpanRefinementPolicy,
) -> bool:
    """Returns True when `seg` is canonically covered by PaliFormulaMatcher with no unresolved non-chant words."""
    raw = (seg.get("raw_text") or seg.get("text") or "").strip()
    if not raw:
        return False
    corrected, _ = _FORMULA_MATCHER.correct_text(raw)
    if count_canonical_formulas(corrected) == 0:
        return False

    remainder = _CANONICAL_FORMULA_COMBINED_RE.sub(" ", strip_diacritics(corrected))
    for _, pat in RESIDUAL_DISTORTION_PATTERNS:
        if pat.search(remainder):
            return False

    words = seg.get("words") or []
    low_prob_toks = {
        clean_word_token(str(w.get("word", "")))
        for w in words
        if float(w.get("prob", 1.0)) < policy.low_word_prob_threshold
    }
    for tok in remainder.split():
        ct = clean_word_token(tok)
        if len(ct) >= 4 and ct not in _CONTEXT_STOPWORDS and (not words or ct in low_prob_toks):
            return False
    return True

_CONTEXT_STOPWORDS: FrozenSet[str] = frozenset({
    "about", "actually", "after", "again", "against", "almost", "alone", "along",
    "already", "also", "although", "always", "another", "anything", "around",
    "because", "become", "before", "being", "between", "could", "doing", "during",
    "every", "everything", "first", "found", "going", "great", "having", "hence",
    "however", "instead", "itself", "little", "maybe", "might", "never", "nothing",
    "often", "other", "others", "otherwise", "people", "perhaps", "place", "please",
    "present", "probably", "quite", "rather", "really", "right", "saying", "seems",
    "should", "since", "something", "sometimes", "somewhere", "still", "stuff",
    "such", "taking", "telling", "their", "there", "these", "thing", "things",
    "think", "thinking", "those", "though", "through", "today", "together", "tonight",
    "trying", "under", "until", "using", "wanted", "wants", "where", "whether",
    "which", "while", "without", "would", "youre", "yours",
})

RESIDUAL_DISTORTION_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("anapanat_sati", re.compile(r"\banapanat\s+sati\b", re.IGNORECASE)),
    ("shitta", re.compile(r"\bshitta\b", re.IGNORECASE)),
    ("teri_gatar", re.compile(r"\bteri\s+gatar?\b", re.IGNORECASE)),
    ("kai_yanusati", re.compile(r"\bkai[-\s]?yanusati\b", re.IGNORECASE)),
    ("kaya_nusati", re.compile(r"\bkaya\s*nusati\b", re.IGNORECASE)),
    ("chitta_sankara", re.compile(r"\bchitta[-\s]?sankara\b", re.IGNORECASE)),
    ("tatargata", re.compile(r"\btatargata\b", re.IGNORECASE)),
    ("dhatargata", re.compile(r"\bdhatargata\b|\bdhatagata\b", re.IGNORECASE)),
    ("pota_prada", re.compile(r"\bpota\s+prada\b", re.IGNORECASE)),
    ("slekha", re.compile(r"\bslekha\b", re.IGNORECASE)),
    ("range_retreat", re.compile(r"\b(?:range|reigns?|reins)\s+retreats?\b", re.IGNORECASE)),
    ("satta_surya", re.compile(r"\bsatta\s+surya\b", re.IGNORECASE)),
    ("buddhang", re.compile(r"\bbuddhang\b", re.IGNORECASE)),
    ("dhammang", re.compile(r"\bdhammang\b", re.IGNORECASE)),
    ("sanghang", re.compile(r"\bsanghang\b", re.IGNORECASE)),
    ("piti_sukha_split", re.compile(r"\b(?:pew\s*ti|putty)\s*su[ck]{1,2}a\b", re.IGNORECASE)),
    ("five_entrances", re.compile(r"\bfive\s+entrances\b", re.IGNORECASE)),
    ("monastic_drift", re.compile(r"\bajahn\s+(?:brahmari|bhumali|ramali|brown|shah|sujata)\b", re.IGNORECASE)),
    ("nimiter", re.compile(r"\bnimiter\b", re.IGNORECASE)),
    ("majjama", re.compile(r"\bmajjama\b", re.IGNORECASE)),
    ("sangyuta", re.compile(r"\bsangyuta\b", re.IGNORECASE)),
    ("anguttra", re.compile(r"\banguttra\b", re.IGNORECASE)),
)


@dataclass(frozen=True)
class SpanRefinementPolicy:
    """Configuration governing Stage 2a suspect-span detection and Pass 2 re-decoding."""

    enabled: bool = False
    low_word_prob_threshold: float = 0.50
    min_low_prob_words: int = 3
    single_long_oov_len: int = 7
    merge_gap_sec: float = 2.0
    pad_sec: float = 0.4
    max_span_sec: float = 26.0
    max_prompt_terms: int = 30
    context_search_limit: int = 8

    def __post_init__(self) -> None:
        if not (0.0 < self.low_word_prob_threshold <= 1.0):
            raise ValueError("low_word_prob_threshold must be in (0, 1]")
        if self.min_low_prob_words < 1:
            raise ValueError("min_low_prob_words must be >= 1")
        if self.single_long_oov_len < 3:
            raise ValueError("single_long_oov_len must be >= 3")
        if self.merge_gap_sec < 0.0 or self.pad_sec < 0.0:
            raise ValueError("merge_gap_sec and pad_sec must be >= 0")
        if self.max_span_sec <= 1.0:
            raise ValueError("max_span_sec must be > 1.0")
        if self.max_prompt_terms < 1 or self.context_search_limit < 1:
            raise ValueError("max_prompt_terms and context_search_limit must be >= 1")


DEFAULT_SPAN_REFINEMENT_POLICY = SpanRefinementPolicy()


def _segment_flag_reasons(
    seg: Dict[str, Any],
    policy: SpanRefinementPolicy,
) -> List[str]:
    if _is_resolved_chant_only_span(seg, policy):
        return []

    reasons: List[str] = []
    text = (seg.get("text") or "").strip()
    raw_text = (seg.get("raw_text") or "").strip()
    words = seg.get("words") or []

    # Signal 1: Low-probability non-stopword tokens
    low_tokens: List[str] = []
    has_long_low_oov = False
    for w in words:
        prob = float(w.get("prob", 1.0))
        if prob >= policy.low_word_prob_threshold:
            continue
        tok = clean_word_token(str(w.get("word", "")))
        if len(tok) < 4 or tok in _CONTEXT_STOPWORDS:
            continue
        low_tokens.append(tok)
        if len(tok) >= policy.single_long_oov_len and tok not in COMMON_ENGLISH_PROTECTED_WORDS:
            has_long_low_oov = True

    if len(low_tokens) >= policy.min_low_prob_words:
        reasons.append(f"low_prob_cluster({len(low_tokens)})")
    elif has_long_low_oov:
        reasons.append("long_low_prob_oov")

    # Signal 2: Known residual ASR distortion patterns on text or raw_text
    probe_text = f"{raw_text} {text}".strip() if raw_text and raw_text != text else text
    for sig_name, pat in RESIDUAL_DISTORTION_PATTERNS:
        if pat.search(probe_text):
            reasons.append(f"distortion:{sig_name}")
            break

    # Signal 3: High post-processing rewrite density relative to raw_text
    # (Skip when canonical Pali formula normalization alone explains the diff.)
    if raw_text and text and raw_text != text:
        formula_only_text, _ = _FORMULA_MATCHER.correct_text(raw_text)
        if formula_only_text.strip() != text.strip():
            raw_toks = [clean_word_token(t) for t in raw_text.split()]
            cur_toks = [clean_word_token(t) for t in text.split()]
            diffs = sum(1 for a, b in zip(raw_toks, cur_toks) if a != b) + abs(len(raw_toks) - len(cur_toks))
            if diffs >= 2:
                reasons.append(f"pp_density({diffs})")

    return reasons


def detect_suspect_spans(
    segments: Sequence[Dict[str, Any]],
    lexicon_db: Optional[Any] = None,
    policy: SpanRefinementPolicy = DEFAULT_SPAN_REFINEMENT_POLICY,
    audio_duration_sec: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """
    Identifies suspect segments and groups contiguous/nearby flagged segments into
    safe non-overlapping audio spans capped at `policy.max_span_sec`.
    """
    if not segments:
        return []

    flagged: List[Tuple[int, List[str]]] = []
    for idx, seg in enumerate(segments):
        reasons = _segment_flag_reasons(seg, policy)
        if reasons:
            flagged.append((idx, reasons))

    if not flagged:
        return []

    # Group contiguous or close flagged segments while honoring max_span_sec
    groups: List[Dict[str, Any]] = []
    for idx, reasons in flagged:
        seg = segments[idx]
        s_start = float(seg.get("start", 0.0))
        s_end = max(s_start, float(seg.get("end", s_start)))

        if not groups:
            groups.append({
                "seg_indices": [idx],
                "raw_start": s_start,
                "raw_end": s_end,
                "reasons": list(reasons),
            })
            continue

        cur = groups[-1]
        prev_idx = cur["seg_indices"][-1]
        gap = s_start - cur["raw_end"]
        proposed_dur = s_end - cur["raw_start"]
        if (
            idx == prev_idx + 1
            and gap <= policy.merge_gap_sec
            and proposed_dur <= policy.max_span_sec
        ):
            cur["seg_indices"].append(idx)
            cur["raw_end"] = max(cur["raw_end"], s_end)
            for r in reasons:
                if r not in cur["reasons"]:
                    cur["reasons"].append(r)
        else:
            groups.append({
                "seg_indices": [idx],
                "raw_start": s_start,
                "raw_end": s_end,
                "reasons": list(reasons),
            })

    # Apply safe boundary padding clamped to unflagged neighbor segments
    spans: List[Dict[str, Any]] = []
    n_segs = len(segments)
    for g in groups:
        first_idx = g["seg_indices"][0]
        last_idx = g["seg_indices"][-1]

        min_bound = float(segments[first_idx - 1]["end"]) if first_idx > 0 else 0.0
        if last_idx + 1 < n_segs:
            max_bound = float(segments[last_idx + 1]["start"])
        elif audio_duration_sec is not None:
            max_bound = float(audio_duration_sec)
        else:
            max_bound = g["raw_end"] + policy.pad_sec

        padded_start = max(min_bound, g["raw_start"] - policy.pad_sec)
        padded_end = min(max_bound, g["raw_end"] + policy.pad_sec)
        if padded_end <= padded_start:
            padded_start = g["raw_start"]
            padded_end = max(padded_start + 0.1, g["raw_end"])

        spans.append({
            "seg_indices": g["seg_indices"],
            "start": round(padded_start, 3),
            "end": round(padded_end, 3),
            "reasons": g["reasons"],
        })

    return spans


def build_dynamic_span_prompt(
    lexicon_db: Any,
    neighbor_text: str,
    teacher_slugs: Optional[List[str] | str] = None,
    episode_title: Optional[str] = None,
    max_terms: int = 30,
    context_search_limit: int = 8,
) -> str:
    """
    Constructs a span-local Whisper prompt combining:
    1. Canonical Pāḷi/sutta terms from `episode_title`
    2. Scoped teacher baseline vocabulary (preserved before context expansion)
    3. Dynamic `BuddhismLexiconDatabase.search_context()` doctrinal matches
       (excluding `sutta_canon` / `dpd:sutta_info` title noise)
    """
    collected: List[str] = []

    is_chant = bool(
        neighbor_text and _CHANTING_PROMPT_RE.search(strip_diacritics(neighbor_text.lower()))
    )
    if is_chant:
        collected.extend(_CANONICAL_CHANTING_TERMS)
        if lexicon_db is not None:
            base_str = lexicon_db.get_prompt_steering_terms(
                teacher_slugs=teacher_slugs,
                limit=min(4, max_terms),
            )
            for t in base_str.split(","):
                ts = t.strip()
                if ts and any(
                    k in ts.lower()
                    for k in ("ajahn", "bhante", "ayya", "venerable", "luang", "sayadaw")
                ):
                    collected.append(ts)
        merged = _dedupe_preserve_order(collected, limit=max_terms)
        return ", ".join(merged)

    if episode_title:
        collected.extend(
            extract_title_pali_terms(lexicon_db, episode_title, limit=min(6, max_terms))
        )

    if lexicon_db is not None:
        base_str = lexicon_db.get_prompt_steering_terms(
            teacher_slugs=teacher_slugs,
            limit=min(18, max_terms),
        )
        collected.extend(t.strip() for t in base_str.split(",") if t.strip())

    if lexicon_db is not None and neighbor_text:
        plain = strip_diacritics(neighbor_text.lower())
        keywords = [
            tok
            for tok in re.findall(r"[a-z]{4,}", plain)
            if tok not in _CONTEXT_STOPWORDS
        ]
        # Keep unique keywords preserving order so FTS5 queries stay focused
        unique_kw = _dedupe_preserve_order(keywords, limit=10)
        if unique_kw:
            try:
                matches = lexicon_db.search_context(" ".join(unique_kw), limit=context_search_limit * 2)
                ctx_added = 0
                for row in matches:
                    cat = (row.get("category") or "").lower()
                    src = (row.get("source") or "").lower()
                    if cat == "sutta_canon" or src.startswith("dpd:sutta_info"):
                        continue
                    p = (row.get("pali_plain") or "").strip()
                    if len(p) >= 4:
                        collected.append(p)
                        ctx_added += 1
                        if ctx_added >= context_search_limit:
                            break
            except Exception as exc:
                logger.debug("Dynamic span context search skipped: %s", exc)

    merged = _dedupe_preserve_order(collected, limit=max_terms)
    return ", ".join(merged)


def _offset_segment_timestamps(seg: Dict[str, Any], offset_sec: float) -> Dict[str, Any]:
    out = dict(seg)
    out["start"] = round(float(seg.get("start", 0.0)) + offset_sec, 3)
    out["end"] = round(float(seg.get("end", 0.0)) + offset_sec, 3)
    if seg.get("words"):
        new_words = []
        for w in seg["words"]:
            nw = dict(w)
            nw["start"] = round(float(w.get("start", 0.0)) + offset_sec, 3)
            nw["end"] = round(float(w.get("end", 0.0)) + offset_sec, 3)
            new_words.append(nw)
        out["words"] = new_words
    return out


_PASS2_HALLUCINATION_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"\bthanks?\s+(?:you\s+)?for\s+watching\b", re.IGNORECASE),
    re.compile(r"\bwatching\s+this\s+video\b", re.IGNORECASE),
    re.compile(r"\bplease\s+(?:like|share|subscribe)\b", re.IGNORECASE),
    re.compile(r"\b(?:like|share),?\s+(?:and\s+)?subscribe\b", re.IGNORECASE),
    re.compile(r"\bsubscribe\s+to\s+(?:my|our|the)\s+channel\b", re.IGNORECASE),
    re.compile(r"\bcomment\s+section\b", re.IGNORECASE),
    re.compile(r"\bsee\s+you\s+(?:in\s+the\s+)?next\s+video\b", re.IGNORECASE),
    re.compile(r"\bpress\s+the\s+bell\s+icon\b", re.IGNORECASE),
    re.compile(r"\breceive\s+notifications\b", re.IGNORECASE),
    re.compile(r"\b(?:subtitles|captions|transcribed)\s+by\b", re.IGNORECASE),
    re.compile(r"\bamara\.org\b", re.IGNORECASE),
    re.compile(r"\bsatsang\s+with\s+mooji\b", re.IGNORECASE),
)

_NON_LATIN_SCRIPT_RE = re.compile(
    r"[\u0400-\u04FF\u0600-\u06FF\u0900-\u0DFF\u0E00-\u0E7F\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]{2,}"
)

_SPOKEN_BUDDHIST_TRIADS: FrozenSet[FrozenSet[str]] = frozenset({
    frozenset({"buddha", "dhamma", "sangha"}),
    frozenset({"sila", "samadhi", "panna"}),
    frozenset({"anicca", "dukkha", "anatta"}),
    frozenset({"metta", "karuna", "mudita"}),
})

_CANONICAL_HOMAGE_TOKENS: FrozenSet[str] = frozenset({
    "namo", "tassa", "bhagavato", "arahato", "sammasambuddhassa",
})


def _find_consecutive_ngram_repeat(words: Sequence[str]) -> Optional[Tuple[str, ...]]:
    """
    Linear-time scan for consecutive repeated n-grams over normalized lowercase words.
    Detects 1-grams repeated >= 4 times and 2..8-grams repeated >= 3 times
    (allowing up to 3x repetitions of the canonical opening homage chant).
    """
    n_words = len(words)
    if n_words < 4:
        return None

    for i in range(n_words - 3):
        w = words[i]
        if words[i + 1] == w and words[i + 2] == w and words[i + 3] == w:
            return (w,)

    for n in range(2, 9):
        span = n * 3
        if n_words < span:
            break
        for i in range(n_words - span + 1):
            gram = tuple(words[i : i + n])
            if (
                tuple(words[i + n : i + 2 * n]) == gram
                and tuple(words[i + 2 * n : i + span]) == gram
            ):
                if set(gram).issubset(_CANONICAL_HOMAGE_TOKENS):
                    has_fourth = (
                        i + 4 * n <= n_words
                        and tuple(words[i + span : i + 4 * n]) == gram
                    )
                    if not has_fourth:
                        continue
                return gram

    return None


def _has_prompt_leakage(
    p1_text: str,
    p2_text: str,
    prompt: Optional[str],
) -> bool:
    """
    Detects when Whisper regurgitates comma-separated prompt vocabulary instead of
    transcribing spoken audio, while allowing legitimate spoken Buddhist triads and rescues.
    Splits raw `p2_text` on `[,;]` before `strip_diacritics()` strips punctuation.
    """
    if not prompt or not p2_text:
        return False

    p1_plain = strip_diacritics(p1_text.lower())
    p2_plain = strip_diacritics(p2_text.lower())
    if not p2_plain:
        return False

    term_to_idx: Dict[str, int] = {}
    for raw_t in prompt.split(","):
        cleaned_t = strip_diacritics(raw_t.strip().lower()).strip()
        if len(cleaned_t) >= 3 and cleaned_t not in term_to_idx:
            term_to_idx[cleaned_t] = len(term_to_idx)

    if not term_to_idx:
        return False

    p1_present = {
        t for t in term_to_idx if re.search(rf"\b{re.escape(t)}\b", p1_plain)
    }
    terms_by_len = sorted(term_to_idx.keys(), key=len, reverse=True)

    def _run_is_leak(run_terms: List[str]) -> bool:
        if len(run_terms) < 3:
            return False
        distinct_run = set(run_terms)
        novel_run = distinct_run - p1_present
        if len(run_terms) >= 4 and len(novel_run) >= 2:
            return True
        if len(distinct_run) >= 3 and len(novel_run) >= 2:
            if frozenset(distinct_run) not in _SPOKEN_BUDDHIST_TRIADS:
                idxs = [term_to_idx[t] for t in run_terms]
                if all(idxs[i] <= idxs[i + 1] for i in range(len(idxs) - 1)) and idxs[-1] > idxs[0]:
                    return True
        return False

    current_run: List[str] = []
    for raw_item in re.split(r"[,;]", p2_text):
        cleaned = strip_diacritics(raw_item.strip().lower()).strip()
        if not cleaned:
            if _run_is_leak(current_run):
                return True
            current_run = []
            continue

        if cleaned in term_to_idx:
            current_run.append(cleaned)
            continue

        lead_in_term = next((t for t in terms_by_len if cleaned.endswith(f" {t}")), None)
        if lead_in_term is not None:
            if _run_is_leak(current_run):
                return True
            current_run = [lead_in_term]
            continue

        lead_out_term = next((t for t in terms_by_len if cleaned.startswith(f"{t} ")), None)
        if lead_out_term is not None and current_run:
            current_run.append(lead_out_term)
            if _run_is_leak(current_run):
                return True
            current_run = []
            continue

        if _run_is_leak(current_run):
            return True
        current_run = []

    if _run_is_leak(current_run):
        return True

    # Fallback: high novel prompt-term density without comma delimiters
    p2_present = {
        t for t in term_to_idx if re.search(rf"\b{re.escape(t)}\b", p2_plain)
    }
    novel_terms = p2_present - p1_present
    if len(novel_terms) >= 4:
        p2_word_count = max(1, len(p2_plain.split()))
        novel_word_count = sum(len(t.split()) for t in novel_terms)
        if (novel_word_count / p2_word_count) >= 0.45:
            return True

    return False


def _pass2_output_is_valid(
    pass1_slice_segs: Sequence[Dict[str, Any]],
    pass2_segs: Sequence[Dict[str, Any]],
    prompt: Optional[str] = None,
) -> Tuple[bool, str]:
    if not pass2_segs:
        return False, "empty_pass2"

    p2_tokens = sum(len((s.get("text") or "").split()) for s in pass2_segs)
    if p2_tokens == 0:
        return False, "empty_tokens"

    p1_tokens = max(1, sum(len((s.get("text") or "").split()) for s in pass1_slice_segs))
    if p2_tokens > max(12, int(p1_tokens * 2.5)):
        return False, f"runaway_length({p2_tokens}>{p1_tokens})"

    for s in pass2_segs:
        toks = (s.get("text") or "").split()
        words = s.get("words") or []
        if toks and words and len(words) != len(toks):
            return False, "word_token_mismatch"

    p1_text = " ".join((s.get("text") or "").strip() for s in pass1_slice_segs)
    p2_text = " ".join((s.get("text") or "").strip() for s in pass2_segs)

    for pat in _PASS2_HALLUCINATION_PATTERNS:
        if pat.search(p2_text) and not pat.search(p1_text):
            return False, "whisper_hallucination"

    if _NON_LATIN_SCRIPT_RE.search(p2_text) and not _NON_LATIN_SCRIPT_RE.search(p1_text):
        return False, "non_latin_script_leak"

    p1_plain = strip_diacritics(p1_text.lower())
    p2_plain = strip_diacritics(p2_text.lower())
    p1_words = re.findall(r"[a-z0-9']+", p1_plain)
    p2_words = re.findall(r"[a-z0-9']+", p2_plain)
    rep = _find_consecutive_ngram_repeat(p2_words)
    if rep is not None and _find_consecutive_ngram_repeat(p1_words) != rep:
        return False, "repetition_loop"

    if _has_prompt_leakage(p1_text, p2_text, prompt):
        return False, "prompt_leakage"

    if p1_tokens >= 10 and p2_tokens < max(4, int(p1_tokens * 0.55)):
        return False, f"truncated_length({p2_tokens}<{p1_tokens})"

    if len(find_malformed_mega_tokens(p2_text)) > len(find_malformed_mega_tokens(p1_text)):
        return False, "malformed_mega_token"

    if count_canonical_formulas(p2_text) < count_canonical_formulas(p1_text):
        return False, "formula_regression"

    def _severe_low_prob_oovs(segs: Sequence[Dict[str, Any]]) -> List[str]:
        found: List[str] = []
        for s in segs:
            for w in (s.get("words") or []):
                if float(w.get("prob", 1.0)) >= 0.15:
                    continue
                plain_w = re.sub(r"[^a-z]", "", strip_diacritics(str(w.get("word", "")).lower()))
                if len(plain_w) >= 12 and plain_w not in COMMON_ENGLISH_PROTECTED_WORDS:
                    found.append(plain_w)
        return found

    p1_has_words = any(bool(s.get("words")) for s in pass1_slice_segs)
    p2_severe = _severe_low_prob_oovs(pass2_segs)
    if p2_severe:
        p1_severe = _severe_low_prob_oovs(pass1_slice_segs)
        p1_alpha_text = re.sub(r"[^a-z]+", "", p1_plain)
        novel_severe = [t for t in p2_severe if t not in p1_alpha_text]
        if novel_severe and (
            (p1_has_words and len(p2_severe) > len(p1_severe))
            or any(len(t) >= 18 for t in novel_severe)
        ):
            return False, "low_prob_degradation"

    return True, "ok"


def refine_suspect_spans(
    audio_16k_mono: np.ndarray,
    pass1_segments: List[Dict[str, Any]],
    pass2_transcriber: Any,
    lexicon_db: Any,
    teacher_slugs: Optional[List[str] | str] = None,
    episode_title: Optional[str] = None,
    policy: SpanRefinementPolicy = DEFAULT_SPAN_REFINEMENT_POLICY,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """
    Re-decodes only suspect spans from `pass1_segments` using `pass2_transcriber`
    and dynamic `search_context()` prompting, returning spliced segments and telemetry.
    """
    import time

    audio_dur = float(len(audio_16k_mono)) / 16000.0 if len(audio_16k_mono) > 0 else 0.0
    if not policy.enabled or not pass1_segments or len(audio_16k_mono) == 0:
        return pass1_segments, {
            "enabled": bool(policy.enabled),
            "flagged_spans": 0,
            "spans_replaced": 0,
            "flagged_audio_sec": 0.0,
            "flagged_pct": 0.0,
            "pass2_elapsed_sec": 0.0,
            "span_logs": [],
        }

    spans = detect_suspect_spans(
        pass1_segments,
        lexicon_db=lexicon_db,
        policy=policy,
        audio_duration_sec=audio_dur,
    )
    if not spans:
        return pass1_segments, {
            "enabled": True,
            "flagged_spans": 0,
            "spans_replaced": 0,
            "flagged_audio_sec": 0.0,
            "flagged_pct": 0.0,
            "pass2_elapsed_sec": 0.0,
            "span_logs": [],
        }

    t0 = time.time()
    persistent_policy = PromptSteeringPolicy(mode="persistent")
    replacements: Dict[int, Tuple[int, List[Dict[str, Any]]]] = {}
    span_logs: List[Dict[str, Any]] = []
    flagged_audio_sec = 0.0
    spans_replaced = 0
    n_p1 = len(pass1_segments)

    for sp in spans:
        min_idx = sp["seg_indices"][0]
        max_idx = sp["seg_indices"][-1]
        st_sec = float(sp["start"])
        en_sec = float(sp["end"])
        flagged_audio_sec += max(0.0, en_sec - st_sec)

        st_samp = max(0, int(round(st_sec * 16000)))
        en_samp = min(len(audio_16k_mono), int(round(en_sec * 16000)))
        if en_samp <= st_samp:
            continue

        ctx_lo = max(0, min_idx - 1)
        ctx_hi = min(n_p1, max_idx + 2)
        neighbor_text = " ".join(
            (pass1_segments[k].get("text") or "").strip()
            for k in range(ctx_lo, ctx_hi)
        )
        span_prompt = build_dynamic_span_prompt(
            lexicon_db=lexicon_db,
            neighbor_text=neighbor_text,
            teacher_slugs=teacher_slugs,
            episode_title=episode_title,
            max_terms=policy.max_prompt_terms,
            context_search_limit=policy.context_search_limit,
        )

        slice_np = audio_16k_mono[st_samp:en_samp]
        raw_p2 = pass2_transcriber.transcribe(
            slice_np,
            prompt=span_prompt,
            hotwords=None,
            vad_filter=False,
            word_timestamps=True,
            show_progress=False,
            prompt_policy=persistent_policy,
        )
        offset_p2 = [_offset_segment_timestamps(s, st_sec) for s in raw_p2]

        p1_slice = pass1_segments[min_idx : max_idx + 1]
        ok, status_reason = _pass2_output_is_valid(p1_slice, offset_p2, prompt=span_prompt)
        if ok:
            replacements[min_idx] = (max_idx, offset_p2)
            spans_replaced += 1

        span_logs.append({
            "seg_indices": sp["seg_indices"],
            "start": st_sec,
            "end": en_sec,
            "reasons": sp["reasons"],
            "replaced": ok,
            "status": status_reason,
            "prompt_preview": span_prompt[:140],
        })

    spliced: List[Dict[str, Any]] = []
    rescued_pairs: List[Tuple[str, str]] = []
    idx = 0
    while idx < n_p1:
        if idx in replacements:
            max_idx, new_segs = replacements[idx]
            p1_txt = " ".join((pass1_segments[k].get("text") or "") for k in range(idx, max_idx + 1))
            p2_txt = " ".join((ns.get("text") or "") for ns in new_segs)
            rescued_pairs.extend(
                extract_rescued_term_pairs(p1_txt, p2_txt, episode_title=episode_title)
            )
            spliced.extend(new_segs)
            idx = max_idx + 1
        else:
            spliced.append(pass1_segments[idx])
            idx += 1

    # Bounded single propagation pass across unflagged segments for rescued Pāḷi terms
    if rescued_pairs:
        prop_map = {orig: new for orig, new in rescued_pairs}
        prop_re = re.compile(
            r"\b(" + "|".join(re.escape(o) for o in prop_map) + r")\b",
            re.IGNORECASE,
        )
        new_spliced: List[Dict[str, Any]] = []
        for s_idx, seg in enumerate(spliced):
            seg_txt = (seg.get("text") or "").strip()
            m_prop = prop_re.search(seg_txt)
            # Only propagate to segments that were NOT already replaced in Pass 2
            already_replaced = any(
                abs(float(seg.get("start", -1.0)) - float(ns.get("start", -2.0))) < 0.01
                and seg_txt == (ns.get("text") or "").strip()
                for _, new_segs in replacements.values()
                for ns in new_segs
            )
            if m_prop and not already_replaced:
                matched_orig = clean_word_token(m_prop.group(1))
                rescued_tok = prop_map.get(matched_orig, "")
                prev_b = float(spliced[s_idx - 1]["end"]) if s_idx > 0 else 0.0
                next_b = float(spliced[s_idx + 1]["start"]) if s_idx + 1 < len(spliced) else audio_dur
                st_sec = max(prev_b, float(seg.get("start", 0.0)) - policy.pad_sec)
                en_sec = min(next_b, float(seg.get("end", st_sec)) + policy.pad_sec)
                if en_sec - st_sec <= policy.max_span_sec and en_sec > st_sec:
                    st_samp = max(0, int(round(st_sec * 16000)))
                    en_samp = min(len(audio_16k_mono), int(round(en_sec * 16000)))
                    if en_samp > st_samp:
                        flagged_audio_sec += (en_sec - st_sec)
                        base_prompt = build_dynamic_span_prompt(
                            lexicon_db=lexicon_db,
                            neighbor_text=seg_txt,
                            teacher_slugs=teacher_slugs,
                            episode_title=episode_title,
                            max_terms=max(1, policy.max_prompt_terms - 1),
                            context_search_limit=policy.context_search_limit,
                        )
                        prop_prompt = f"{rescued_tok}, {base_prompt}" if rescued_tok else base_prompt
                        raw_prop = pass2_transcriber.transcribe(
                            audio_16k_mono[st_samp:en_samp],
                            prompt=prop_prompt,
                            hotwords=None,
                            vad_filter=False,
                            word_timestamps=True,
                            show_progress=False,
                            prompt_policy=persistent_policy,
                        )
                        offset_prop = [_offset_segment_timestamps(s, st_sec) for s in raw_prop]
                        ok_prop, prop_status = _pass2_output_is_valid([seg], offset_prop, prompt=prop_prompt)
                        span_logs.append({
                            "seg_indices": [s_idx],
                            "start": round(st_sec, 3),
                            "end": round(en_sec, 3),
                            "reasons": [f"propagate:{matched_orig}->{rescued_tok}"],
                            "replaced": ok_prop,
                            "status": prop_status,
                            "prompt_preview": prop_prompt[:140],
                        })
                        if ok_prop:
                            spans_replaced += 1
                            new_spliced.extend(offset_prop)
                            continue
            new_spliced.append(seg)
        spliced = new_spliced

    elapsed = time.time() - t0
    flagged_pct = (flagged_audio_sec / audio_dur * 100.0) if audio_dur > 0 else 0.0
    return spliced, {
        "enabled": True,
        "flagged_spans": len(span_logs),
        "spans_replaced": spans_replaced,
        "flagged_audio_sec": round(flagged_audio_sec, 2),
        "flagged_pct": round(flagged_pct, 2),
        "pass2_elapsed_sec": round(elapsed, 3),
        "span_logs": span_logs,
    }


def extract_rescued_term_pairs(
    pass1_text: str,
    pass2_text: str,
    episode_title: Optional[str] = None,
) -> List[Tuple[str, str]]:
    """
    Identifies 1:1 non-common-English token upgrades made by Pass 2 (e.g. 'therigatha' -> 'tathagata')
    suitable for bounded same-talk propagation.
    """
    p1_toks = [clean_word_token(t) for t in (pass1_text or "").split()]
    p2_toks = [clean_word_token(t) for t in (pass2_text or "").split()]
    if not p1_toks or not p2_toks:
        return []

    title_plain = strip_diacritics((episode_title or "").lower())
    matcher = difflib.SequenceMatcher(None, p1_toks, p2_toks)
    pairs: List[Tuple[str, str]] = []
    seen = set()
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "replace" and (i2 - i1) == 1 and (j2 - j1) == 1:
            orig_t = p1_toks[i1]
            new_t = p2_toks[j1]
            if (
                len(orig_t) >= 6
                and len(new_t) >= 6
                and orig_t != new_t
                and orig_t not in COMMON_ENGLISH_PROTECTED_WORDS
                and orig_t not in _CONTEXT_STOPWORDS
                and orig_t not in title_plain
                and orig_t not in seen
            ):
                seen.add(orig_t)
                pairs.append((orig_t, new_t))
    return pairs


def _reconstruct_words_text(words: Sequence[Dict[str, Any]]) -> str:
    """Reconstructs clean whitespace-delimited text matching `words` 1:1."""
    return " ".join(
        " ".join(str(w.get("word", "")).split())
        for w in words
        if str(w.get("word", "")).strip()
    )


def detect_suspect_word_windows(
    turn: Dict[str, Any],
    policy: SpanRefinementPolicy = DEFAULT_SPAN_REFINEMENT_POLICY,
    audio_duration_sec: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """
    Breaks a potentially long merged monologue `turn` (e.g. 60s–566s in `episode_raw_asr`)
    into natural pause/sentence clauses (`<= 18s`) and returns merged suspect word windows
    (`<= policy.max_span_sec`) clamped strictly against unflagged neighboring words.
    """
    words = turn.get("raw_words") or turn.get("words") or []
    if not words:
        t_st = float(turn.get("start", 0.0))
        t_en = max(t_st, float(turn.get("end", t_st)))
        if (t_en - t_st) <= policy.max_span_sec and _segment_flag_reasons(turn, policy):
            return [{
                "word_start_idx": 0,
                "word_end_idx": -1,
                "start": round(t_st, 3),
                "end": round(t_en, 3),
                "reasons": _segment_flag_reasons(turn, policy),
                "clause_text": (turn.get("raw_text") or turn.get("text") or "").strip(),
                "neighbor_text": (turn.get("raw_text") or turn.get("text") or "").strip(),
            }]
        return []

    # 1. Segment words into natural clauses (preferring real pauses over mid-chant cuts)
    clauses: List[Dict[str, Any]] = []
    c_start_idx = 0
    idx = 0
    n_words = len(words)
    while idx < n_words:
        w = words[idx]
        w_txt = str(w.get("word", "")).strip()
        cl_dur = float(w.get("end", 0.0)) - float(words[c_start_idx].get("start", 0.0))
        is_last = idx == n_words - 1
        pause_next = (
            float(words[idx + 1].get("start", 0.0)) - float(w.get("end", 0.0))
            if not is_last
            else 0.0
        )
        sent_end = bool(w_txt and w_txt[-1] in ".?!")
        split_here = False
        split_idx = idx

        if is_last or pause_next >= 0.35 or (sent_end and cl_dur >= 3.0):
            split_here = True
        elif cl_dur >= 18.0:
            if pause_next >= 0.05:
                split_here = True
            elif cl_dur >= policy.max_span_sec:
                best_k: Optional[int] = None
                best_pause = 0.05
                cur_end = float(w.get("end", 0.0))
                for k in range(idx - 1, c_start_idx - 1, -1):
                    if (cur_end - float(words[k].get("end", 0.0))) > 6.0:
                        break
                    k_pause = float(words[k + 1].get("start", 0.0)) - float(words[k].get("end", 0.0))
                    if k_pause >= best_pause:
                        best_pause = k_pause
                        best_k = k
                split_idx = best_k if best_k is not None else idx
                split_here = True

        if split_here:
            cl_words = words[c_start_idx : split_idx + 1]
            cl_txt = _reconstruct_words_text(cl_words)
            cl_st = float(cl_words[0].get("start", 0.0))
            cl_en = max(cl_st, float(cl_words[-1].get("end", cl_st)))
            clauses.append({
                "idx": len(clauses),
                "w_start": c_start_idx,
                "w_end": split_idx,
                "start": cl_st,
                "end": cl_en,
                "text": cl_txt,
                "words": cl_words,
            })
            c_start_idx = split_idx + 1
            idx = split_idx + 1
        else:
            idx += 1

    # 2. Flag suspect clauses
    flagged_clauses: List[Tuple[int, List[str]]] = []
    for cl in clauses:
        reasons = _segment_flag_reasons({"text": cl["text"], "words": cl["words"]}, policy)
        if reasons:
            flagged_clauses.append((cl["idx"], reasons))

    if not flagged_clauses:
        return []

    # 3. Merge adjacent flagged clauses up to policy.max_span_sec
    groups: List[Dict[str, Any]] = []
    for cl_idx, reasons in flagged_clauses:
        cl = clauses[cl_idx]
        if not groups:
            groups.append({
                "cl_indices": [cl_idx],
                "w_start": cl["w_start"],
                "w_end": cl["w_end"],
                "raw_start": cl["start"],
                "raw_end": cl["end"],
                "reasons": list(reasons),
            })
            continue

        cur = groups[-1]
        prev_cl_idx = cur["cl_indices"][-1]
        gap = cl["start"] - cur["raw_end"]
        proposed_dur = cl["end"] - cur["raw_start"]
        if (
            cl_idx == prev_cl_idx + 1
            and gap <= policy.merge_gap_sec
            and proposed_dur <= policy.max_span_sec
        ):
            cur["cl_indices"].append(cl_idx)
            cur["w_end"] = cl["w_end"]
            cur["raw_end"] = max(cur["raw_end"], cl["end"])
            for r in reasons:
                if r not in cur["reasons"]:
                    cur["reasons"].append(r)
        else:
            groups.append({
                "cl_indices": [cl_idx],
                "w_start": cl["w_start"],
                "w_end": cl["w_end"],
                "raw_start": cl["start"],
                "raw_end": cl["end"],
                "reasons": list(reasons),
            })

    # 4. Clamp padding strictly to neighboring unflagged words
    windows: List[Dict[str, Any]] = []
    for g in groups:
        ws = g["w_start"]
        we = g["w_end"]
        min_bound = float(words[ws - 1].get("end", 0.0)) if ws > 0 else max(0.0, g["raw_start"] - policy.pad_sec)
        if we + 1 < n_words:
            max_bound = float(words[we + 1].get("start", g["raw_end"] + policy.pad_sec))
        elif audio_duration_sec is not None:
            max_bound = float(audio_duration_sec)
        else:
            max_bound = g["raw_end"] + policy.pad_sec

        st = max(min_bound, g["raw_start"] - policy.pad_sec)
        en = min(max_bound, g["raw_end"] + policy.pad_sec)
        if en <= st:
            st = g["raw_start"]
            en = max(st + 0.1, g["raw_end"])

        cl_lo = max(0, g["cl_indices"][0] - 1)
        cl_hi = min(len(clauses), g["cl_indices"][-1] + 2)
        neighbor_text = " ".join(clauses[k]["text"] for k in range(cl_lo, cl_hi))
        clause_text = " ".join(clauses[k]["text"] for k in g["cl_indices"])
        clause_words = [w for k in g["cl_indices"] for w in clauses[k]["words"]]
        windows.append({
            "word_start_idx": ws,
            "word_end_idx": we,
            "start": round(st, 3),
            "end": round(en, 3),
            "reasons": g["reasons"],
            "clause_text": clause_text,
            "clause_words": clause_words,
            "neighbor_text": neighbor_text,
        })

    return windows


def splice_refined_words_into_turn(
    turn: Dict[str, Any],
    windows: Sequence[Dict[str, Any]],
    window_replacements: Dict[int, List[Dict[str, Any]]],
) -> Tuple[Dict[str, Any], int]:
    """
    Splices refined Pass 2 word lists back into `turn` at word-window boundaries,
    preserving speaker identity and 1:1 `words` <-> whitespace-token parity.
    """
    if not window_replacements:
        return dict(turn), 0

    orig_words = turn.get("raw_words") or turn.get("words") or []
    if not orig_words:
        # Whole-turn fallback
        if 0 in window_replacements and window_replacements[0]:
            rep_words = [dict(w) for w in window_replacements[0]]
            rep_txt = _reconstruct_words_text(rep_words)
            out = dict(turn)
            out["raw_words"] = rep_words
            out["words"] = [dict(w) for w in rep_words]
            out["raw_text"] = rep_txt
            out["text"] = rep_txt
            out["start"] = round(float(rep_words[0]["start"]), 3)
            out["end"] = round(float(rep_words[-1]["end"]), 3)
            return out, 1
        return dict(turn), 0

    by_word_start = {
        windows[w_idx]["word_start_idx"]: (windows[w_idx]["word_end_idx"], rep_words)
        for w_idx, rep_words in window_replacements.items()
        if w_idx < len(windows) and rep_words
    }
    if not by_word_start:
        return dict(turn), 0

    new_words: List[Dict[str, Any]] = []
    replaced_count = 0
    idx = 0
    n_w = len(orig_words)
    while idx < n_w:
        if idx in by_word_start:
            end_idx, rep_words = by_word_start[idx]
            for rw in rep_words:
                clean_tok = " ".join(str(rw.get("word", "")).split())
                if not clean_tok:
                    continue
                new_words.append({
                    "word": f" {clean_tok}" if new_words else clean_tok,
                    "start": round(float(rw.get("start", 0.0)), 3),
                    "end": round(float(rw.get("end", 0.0)), 3),
                    "prob": round(float(rw.get("prob", 1.0)), 3),
                })
            replaced_count += 1
            idx = end_idx + 1
        else:
            ow = orig_words[idx]
            clean_tok = " ".join(str(ow.get("word", "")).split())
            if clean_tok:
                new_words.append({
                    "word": f" {clean_tok}" if new_words else clean_tok,
                    "start": round(float(ow.get("start", 0.0)), 3),
                    "end": round(float(ow.get("end", 0.0)), 3),
                    "prob": round(float(ow.get("prob", 1.0)), 3),
                })
            idx += 1

    new_text = _reconstruct_words_text(new_words)
    out = dict(turn)
    out["raw_words"] = new_words
    out["words"] = [dict(w) for w in new_words]
    out["raw_text"] = new_text
    out["text"] = new_text
    if new_words:
        out["start"] = round(min(float(turn.get("start", new_words[0]["start"])), float(new_words[0]["start"])), 3)
        out["end"] = round(max(float(turn.get("end", new_words[-1]["end"])), float(new_words[-1]["end"])), 3)
    return out, replaced_count
