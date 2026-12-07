"""
Generalized Articulatory Phonetic Formula & Nikāya Title Matcher.

Replaces brittle per-variant chanting and Nikāya regexes with a declarative
catalog of canonical Pāḷi formulas and articulatory accent-folding keys tailored
to British/Australian and Thai-accented Pāḷi pronunciation (e.g. l/r shifts like
'alahato' -> 'arahato', Thai final -ng/-m shifts like 'buddhang damang sankhang'
-> 'Buddham Dhammam Sangham', voicing/aspiration shifts, and split/fused words).
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
import difflib
import re
from typing import Dict, FrozenSet, List, Optional, Pattern, Sequence, Tuple

from deeper_dhamma.lexicon import strip_diacritics

_NON_ALPHA_RE = re.compile(r"[^a-z]+")
_SENT_BREAK_RE = re.compile(r"[.?!]$")
_TRAILING_PUNCT_RE = re.compile(r"[.,;:!?]+$")
_CHANT_CONTEXT_RE = re.compile(r"\b(?:namo\w*|gacc?ham\w*)\b", re.IGNORECASE)

# Ordered articulatory equivalence replacements for British/Thai-accented Pāḷi.
# CRITICAL: ("ng", "n") must run BEFORE ("g", "k") so Thai final -ng folds to -n/-m.
_PHONETIC_REPLACEMENTS: Tuple[Tuple[str, str], ...] = (
    ("ng", "n"),
    ("m", "n"),
    ("bh", "b"),
    ("ph", "b"),
    ("p", "b"),
    ("dh", "d"),
    ("th", "d"),
    ("t", "d"),
    ("kh", "k"),
    ("gh", "k"),
    ("g", "k"),
    ("dj", "c"),
    ("jh", "c"),
    ("ch", "c"),
    ("j", "c"),
    ("sh", "s"),
    ("ts", "s"),
    ("z", "s"),
    ("l", "r"),
    ("v", "w"),
    ("y", "i"),
    ("h", ""),
)

# Strictly English function/connector words that must never start, end, or span
# inside a Pāḷi chanting formula (intentionally omits Pāḷi tokens like 'so'/'na').
FORMULA_ENGLISH_STOPWORDS: FrozenSet[str] = frozenset({
    "the", "and", "that", "this", "with", "from", "you", "your", "they", "them",
    "but", "just", "actually", "means", "times", "three", "twice", "then",
    "because", "like", "what", "was", "were", "before", "after", "if", "not",
    "or", "is", "are", "it", "its", "we", "he", "she", "his", "her", "their",
    "our", "for", "of", "to", "in", "on", "at", "by", "as", "an", "be", "have",
    "has", "had", "do", "does", "did", "will", "would", "can", "could", "should",
    "now", "here", "there", "when", "where", "which", "who", "how", "why",
    "all", "some", "one", "two", "first", "second", "third", "very", "really",
    "about", "into", "out", "up", "down", "over", "also", "too", "well", "okay",
    "started", "begin", "enough", "together", "morning", "referred", "initially",
})


def plain_alpha(text: str) -> str:
    """Strips diacritics and non-ASCII-letter characters in lowercase."""
    return _NON_ALPHA_RE.sub("", strip_diacritics(text.lower()))


def formula_phonetic_key(text: str) -> str:
    """
    Computes an articulatory accent-folded phonetic key for Pāḷi phrases.

    Folds dialectal and ASR variations such as:
    - liquid shifts ('alahato' == 'arahato')
    - Thai nasal endings ('buddhang' == 'buddham')
    - voicing & aspiration ('putthang' == 'buddham', 'madjima' == 'majjhima')
    - vowel length/quality and doubled consonants ('sammasambuddhasa' == 'sammasan buddhasa')
    """
    w = plain_alpha(text)
    if not w:
        return ""
    for src, dst in _PHONETIC_REPLACEMENTS:
        w = w.replace(src, dst)
    out: List[str] = []
    for ch in w:
        if ch in "aeiou":
            if not out or out[-1] != "a":
                out.append("a")
        else:
            if not out or out[-1] != ch:
                out.append(ch)
    return "".join(out)


@dataclass(frozen=True)
class PaliFormulaSpec:
    """Declarative specification for a canonical Pāḷi chanting formula."""

    canonical: str
    category: str
    explanation: str
    anchor_pattern: Pattern[str]
    head_tokens: Tuple[str, ...]
    tail_tokens: Tuple[str, ...]
    min_psim: float
    min_rsim: float
    ctx_psim: float
    ctx_rsim: float
    tail_min_sim: float


_NAMO_ANCHOR = re.compile(
    r"\b(?:namo\w*|bhagav\w*|bagav\w*|sam+a.?samb\w*|sambut\w*)\b",
    re.IGNORECASE,
)
_NAMASSAMI_ANCHOR = re.compile(r"\bnamas+am\w*\b|\bnamas+a\b", re.IGNORECASE)
_GACCHAMI_ANCHOR = re.compile(r"\bgacc?ham\w*\b", re.IGNORECASE)

DEFAULT_PALI_FORMULAS: Tuple[PaliFormulaSpec, ...] = (
    PaliFormulaSpec(
        canonical="Namo tassa bhagavato arahato sammasambuddhassa",
        category="pali_chanting",
        explanation="Canonical Pali opening homage (Namo tassa bhagavato arahato sammasambuddhassa)",
        anchor_pattern=_NAMO_ANCHOR,
        head_tokens=("namo",),
        tail_tokens=("buddhassa", "sammasambuddhassa"),
        min_psim=0.84,
        min_rsim=0.68,
        ctx_psim=0.82,
        ctx_rsim=0.64,
        tail_min_sim=0.80,
    ),
    PaliFormulaSpec(
        canonical="Buddham Dhammam Sangham namassami",
        category="pali_chanting",
        explanation="Canonical Triple Gem homage (Buddham Dhammam Sangham namassami)",
        anchor_pattern=_NAMASSAMI_ANCHOR,
        head_tokens=("buddham", "buddha"),
        tail_tokens=("namassami",),
        min_psim=0.85,
        min_rsim=0.60,
        ctx_psim=0.80,
        ctx_rsim=0.56,
        tail_min_sim=0.78,
    ),
    PaliFormulaSpec(
        canonical="Ratanattayam namassami",
        category="pali_chanting",
        explanation="Canonical Triple Gem homage (Ratanattayam namassami)",
        anchor_pattern=re.compile(r"\bnamas+am\w*\b", re.IGNORECASE),
        head_tokens=("ratanattayam", "ratana"),
        tail_tokens=("namassami",),
        min_psim=0.86,
        min_rsim=0.68,
        ctx_psim=0.82,
        ctx_rsim=0.62,
        tail_min_sim=0.78,
    ),
    PaliFormulaSpec(
        canonical="Dutiyampi Buddham saranam gacchami",
        category="pali_chanting",
        explanation="Canonical Triple Refuge chant (Dutiyampi Buddham saranam gacchami)",
        anchor_pattern=_GACCHAMI_ANCHOR,
        head_tokens=("dutiyampi", "duti"),
        tail_tokens=("gacchami",),
        min_psim=0.85,
        min_rsim=0.72,
        ctx_psim=0.80,
        ctx_rsim=0.66,
        tail_min_sim=0.78,
    ),
    PaliFormulaSpec(
        canonical="Dutiyampi Dhammam saranam gacchami",
        category="pali_chanting",
        explanation="Canonical Triple Refuge chant (Dutiyampi Dhammam saranam gacchami)",
        anchor_pattern=_GACCHAMI_ANCHOR,
        head_tokens=("dutiyampi", "duti"),
        tail_tokens=("gacchami",),
        min_psim=0.85,
        min_rsim=0.72,
        ctx_psim=0.80,
        ctx_rsim=0.66,
        tail_min_sim=0.78,
    ),
    PaliFormulaSpec(
        canonical="Dutiyampi Sangham saranam gacchami",
        category="pali_chanting",
        explanation="Canonical Triple Refuge chant (Dutiyampi Sangham saranam gacchami)",
        anchor_pattern=_GACCHAMI_ANCHOR,
        head_tokens=("dutiyampi", "duti"),
        tail_tokens=("gacchami",),
        min_psim=0.85,
        min_rsim=0.72,
        ctx_psim=0.80,
        ctx_rsim=0.66,
        tail_min_sim=0.78,
    ),
    PaliFormulaSpec(
        canonical="Tatiyampi Buddham saranam gacchami",
        category="pali_chanting",
        explanation="Canonical Triple Refuge chant (Tatiyampi Buddham saranam gacchami)",
        anchor_pattern=_GACCHAMI_ANCHOR,
        head_tokens=("tatiyampi", "tati"),
        tail_tokens=("gacchami",),
        min_psim=0.85,
        min_rsim=0.72,
        ctx_psim=0.80,
        ctx_rsim=0.66,
        tail_min_sim=0.78,
    ),
    PaliFormulaSpec(
        canonical="Tatiyampi Dhammam saranam gacchami",
        category="pali_chanting",
        explanation="Canonical Triple Refuge chant (Tatiyampi Dhammam saranam gacchami)",
        anchor_pattern=_GACCHAMI_ANCHOR,
        head_tokens=("tatiyampi", "tati"),
        tail_tokens=("gacchami",),
        min_psim=0.85,
        min_rsim=0.72,
        ctx_psim=0.80,
        ctx_rsim=0.66,
        tail_min_sim=0.78,
    ),
    PaliFormulaSpec(
        canonical="Tatiyampi Sangham saranam gacchami",
        category="pali_chanting",
        explanation="Canonical Triple Refuge chant (Tatiyampi Sangham saranam gacchami)",
        anchor_pattern=_GACCHAMI_ANCHOR,
        head_tokens=("tatiyampi", "tati"),
        tail_tokens=("gacchami",),
        min_psim=0.85,
        min_rsim=0.72,
        ctx_psim=0.80,
        ctx_rsim=0.66,
        tail_min_sim=0.78,
    ),
    PaliFormulaSpec(
        canonical="Buddham saranam gacchami",
        category="pali_chanting",
        explanation="Canonical Triple Refuge chant (Buddham saranam gacchami)",
        anchor_pattern=_GACCHAMI_ANCHOR,
        head_tokens=("buddham", "buddha"),
        tail_tokens=("gacchami",),
        min_psim=0.86,
        min_rsim=0.72,
        ctx_psim=0.80,
        ctx_rsim=0.66,
        tail_min_sim=0.78,
    ),
    PaliFormulaSpec(
        canonical="Dhammam saranam gacchami",
        category="pali_chanting",
        explanation="Canonical Triple Refuge chant (Dhammam saranam gacchami)",
        anchor_pattern=_GACCHAMI_ANCHOR,
        head_tokens=("dhammam", "dhamma"),
        tail_tokens=("gacchami",),
        min_psim=0.86,
        min_rsim=0.72,
        ctx_psim=0.80,
        ctx_rsim=0.66,
        tail_min_sim=0.78,
    ),
    PaliFormulaSpec(
        canonical="Sangham saranam gacchami",
        category="pali_chanting",
        explanation="Canonical Triple Refuge chant (Sangham saranam gacchami)",
        anchor_pattern=_GACCHAMI_ANCHOR,
        head_tokens=("sangham", "sangha"),
        tail_tokens=("gacchami",),
        min_psim=0.86,
        min_rsim=0.72,
        ctx_psim=0.80,
        ctx_rsim=0.66,
        tail_min_sim=0.78,
    ),
)


@dataclass(frozen=True)
class _CompiledFormula:
    spec: PaliFormulaSpec
    key: str
    plain: str
    word_count: int
    head_keys: Tuple[str, ...]
    tail_keys: Tuple[str, ...]


def _matches_head(tok_key: str, head_keys: Tuple[str, ...]) -> Tuple[bool, bool]:
    """
    Checks whether `tok_key` can start a formula span.
    Returns `(matched, used_clipped_initial_fallback)`.
    """
    if not tok_key:
        return False, False
    for ek in head_keys:
        if tok_key.startswith(ek) or (ek.startswith(tok_key) and len(tok_key) >= 3):
            return True, False
        if difflib.SequenceMatcher(None, tok_key[: len(ek) + 2], ek).ratio() >= 0.72:
            return True, False
    for ek in head_keys:
        if len(ek) >= 4 and tok_key.startswith(ek[1:]):
            return True, True
    return False, False


def _matches_tail(tok_key: str, tail_keys: Tuple[str, ...], min_sim: float) -> bool:
    """Checks whether `tok_key` plausibly terminates a formula span."""
    if not tok_key:
        return False
    for ek in tail_keys:
        if tok_key.endswith(ek) or (ek.endswith(tok_key) and len(tok_key) >= 4):
            return True
        if difflib.SequenceMatcher(None, tok_key[-len(ek) - 2 :], ek).ratio() >= min_sim:
            return True
    return False


class PaliFormulaMatcher:
    """
    Context-aware, accent-folding matcher for canonical Pāḷi chanting formulas.
    """

    def __init__(
        self,
        formulas: Optional[Sequence[PaliFormulaSpec]] = None,
        enabled: bool = True,
    ):
        self.enabled = enabled
        specs = tuple(formulas) if formulas is not None else DEFAULT_PALI_FORMULAS
        self._compiled: Tuple[_CompiledFormula, ...] = tuple(
            _CompiledFormula(
                spec=s,
                key=formula_phonetic_key(s.canonical),
                plain=plain_alpha(s.canonical),
                word_count=len(s.canonical.split()),
                head_keys=tuple(formula_phonetic_key(h) for h in s.head_tokens),
                tail_keys=tuple(formula_phonetic_key(t) for t in s.tail_tokens),
            )
            for s in specs
        )
        anchor_parts = [f"(?:{s.anchor_pattern.pattern})" for s in specs]
        self._master_fast_re: Optional[Pattern[str]] = (
            re.compile("|".join(anchor_parts), re.IGNORECASE) if anchor_parts else None
        )

    def correct_text(
        self,
        text: str,
        surrounding_context: str = "",
    ) -> Tuple[str, List[Dict]]:
        """Replaces accent-shifted or missegmented Pāḷi chanting formulas in `text`."""
        if not self.enabled or not text or self._master_fast_re is None:
            return text, []
        if not self._master_fast_re.search(text):
            return text, []

        tok_matches = list(re.finditer(r"\S+", text))
        n = len(tok_matches)
        if n < 2:
            return text, []

        tok_strs = [m.group(0) for m in tok_matches]
        tok_starts = [m.start() for m in tok_matches]
        tok_keys = [formula_phonetic_key(t) for t in tok_strs]
        tok_plains = [plain_alpha(t) for t in tok_strs]
        tok_is_en_stop = [p in FORMULA_ENGLISH_STOPWORDS for p in tok_plains]
        tok_has_sent_break = [bool(_SENT_BREAK_RE.search(t)) for t in tok_strs]

        ctx_window = f"{surrounding_context} {text}" if surrounding_context else text
        has_ctx = bool(_CHANT_CONTEXT_RE.search(ctx_window))

        candidates: List[Tuple[int, int, float, float, _CompiledFormula]] = []

        for comp in self._compiled:
            spec = comp.spec
            anchor_hits = list(spec.anchor_pattern.finditer(text))
            if not anchor_hits:
                continue

            fkey = comp.key
            fplain = comp.plain
            flen = len(fkey)
            min_len = int(flen * 0.75)
            max_len = int(flen * 1.28)
            psim_thresh = spec.ctx_psim if has_ctx else spec.min_psim
            rsim_thresh = spec.ctx_rsim if has_ctx else spec.min_rsim
            max_span_toks = comp.word_count + 4

            start_indices = set()
            for ah in anchor_hits:
                idx = bisect.bisect_right(tok_starts, ah.start()) - 1
                for s_i in range(max(0, idx - max_span_toks), min(n, idx + 2)):
                    start_indices.add(s_i)

            for i in sorted(start_indices):
                if tok_is_en_stop[i]:
                    continue
                head_ok, clipped_head = _matches_head(tok_keys[i], comp.head_keys)
                if not head_ok:
                    continue

                acc_key = ""
                acc_plain = ""
                best_for_i: Optional[Tuple[int, int, float, float, _CompiledFormula]] = None

                for j in range(i, min(n, i + max_span_toks)):
                    if tok_is_en_stop[j]:
                        break
                    if j > i and tok_has_sent_break[j - 1]:
                        break

                    tk_j = tok_keys[j]
                    if tk_j:
                        if acc_key and tk_j[0] == acc_key[-1]:
                            acc_key += tk_j[1:]
                        else:
                            acc_key += tk_j
                        acc_plain += tok_plains[j]

                    if len(acc_key) < min_len:
                        continue
                    if len(acc_key) > max_len:
                        break
                    if not _matches_tail(tk_j, comp.tail_keys, spec.tail_min_sim):
                        continue

                    psim = difflib.SequenceMatcher(None, acc_key, fkey).ratio()
                    if clipped_head and psim < 0.88:
                        continue

                    rsim = difflib.SequenceMatcher(None, acc_plain, fplain).ratio()
                    if (psim >= psim_thresh and rsim >= rsim_thresh) or (
                        psim >= 0.92 and rsim >= 0.48
                    ):
                        score = psim + 0.25 * rsim
                        if best_for_i is None or score > (best_for_i[2] + 0.25 * best_for_i[3]):
                            best_for_i = (i, j + 1, psim, rsim, comp)

                if best_for_i is not None:
                    candidates.append(best_for_i)

        if not candidates:
            return text, []

        candidates.sort(
            key=lambda c: (
                -(c[2] + 0.25 * c[3] + 0.04 * c[4].word_count),
                -(c[1] - c[0]),
                c[0],
            )
        )
        selected: List[Tuple[int, int, str, str, float, float, PaliFormulaSpec]] = []
        used = [False] * n

        for i, j, psim, rsim, comp in candidates:
            spec = comp.spec
            if any(used[i:j]):
                continue
            span_start = tok_matches[i].start()
            span_end = tok_matches[j - 1].end()
            orig_span = text[span_start:span_end]
            for k in range(i, j):
                used[k] = True

            trail_m = _TRAILING_PUNCT_RE.search(orig_span)
            trail = trail_m.group(0) if trail_m else ""
            core_orig = orig_span[: len(orig_span) - len(trail)] if trail else orig_span
            if core_orig.lower() == spec.canonical.lower():
                continue

            rep_span = f"{spec.canonical}{trail}"
            selected.append((span_start, span_end, orig_span, rep_span, psim, rsim, spec))

        if not selected:
            return text, []

        selected.sort(key=lambda item: item[0])
        out_parts: List[str] = []
        last_end = 0
        changes: Dict[str, Dict] = {}

        for span_start, span_end, orig_span, rep_span, psim, rsim, spec in selected:
            out_parts.append(text[last_end:span_start])
            out_parts.append(rep_span)
            last_end = span_end

            key = f"{orig_span} -> {rep_span}"
            if key not in changes:
                changes[key] = {
                    "original": orig_span,
                    "replacement": rep_span,
                    "category": spec.category,
                    "explanation": spec.explanation,
                    "rationale": f"Phonetic formula alignment (psim={psim:.2f}, rsim={rsim:.2f})",
                    "count": 0,
                }
            changes[key]["count"] += 1

        out_parts.append(text[last_end:])
        return "".join(out_parts), list(changes.values())


_NIKAYA_CTX_RE = re.compile(
    r"\b([A-Za-zāīūṭḍṇṅñḷṃṁ]{4,14})(?=\s+(Nik[aā]ya|\d+)\b)",
    re.IGNORECASE,
)

_SAFE_ENGLISH_BEFORE_NUM: FrozenSet[str] = frozenset({
    "digit", "digits", "march", "august", "decade", "minute", "minutes",
    "second", "seconds", "chapter", "number", "section", "sutta", "verse",
    "stanza", "factor", "stage", "level", "maybe", "major", "magic", "making",
    "managing", "media", "middle", "modern", "single", "simple", "similar",
    "sample", "sunday", "summer", "someone", "something", "another", "around",
    "about", "after", "again", "among", "angle", "anger", "animal", "decide",
    "degree", "deeper", "detail", "dialog", "dinner", "direct", "divide",
    "doing", "today", "together", "taking", "talking", "teaching", "getting",
    "giving", "going",
})


class NikayaTitleCorrector:
    """
    Generalized phonetic Nikāya collection name corrector anchored by a
    following `Nikāya` keyword or sutta number (e.g. `Majjama Nikaya`, `Madjima 41`,
    `Sangyuta Nikaya`, `Anguttra 4`, `Diga Nikaya`, `Kuduka Nikaya`).
    """

    _NIKAYAS: Tuple[Tuple[str, bool, int], ...] = (
        ("Majjhima", False, 5),
        ("Samyutta", False, 5),
        ("Anguttara", False, 5),
        ("Digha", False, 4),
        ("Khuddaka", True, 5),
    )

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self._specs: Tuple[Tuple[str, str, str, bool, int], ...] = tuple(
            (name, name.lower(), formula_phonetic_key(name), req_nik, min_len)
            for name, req_nik, min_len in self._NIKAYAS
        )
        self._canonical_plains: FrozenSet[str] = frozenset(s[1] for s in self._specs)

    def correct_text(self, text: str) -> Tuple[str, List[Dict]]:
        """Replaces misheard Nikāya collection names anchored by `Nikāya` or a number."""
        if not self.enabled or not text:
            return text, []

        lower_text = text.lower()
        if (
            "nikaya" not in lower_text
            and "nikāya" not in lower_text
            and not any(ch.isdigit() for ch in text)
        ):
            return text, []

        out_parts: List[str] = []
        last_end = 0
        changes: Dict[str, Dict] = {}

        for m in _NIKAYA_CTX_RE.finditer(text):
            tok = m.group(1)
            follow = m.group(2)
            tok_plain = plain_alpha(tok)
            if (
                not tok_plain
                or tok_plain in self._canonical_plains
                or tok_plain in _SAFE_ENGLISH_BEFORE_NUM
            ):
                continue

            tok_key = formula_phonetic_key(tok)
            is_nik = follow.lower().startswith("nik")
            best: Optional[Tuple[float, str, float, float]] = None

            for name, n_plain, n_key, req_nik, min_len in self._specs:
                if req_nik and not is_nik:
                    continue
                if len(tok_plain) < min_len:
                    continue

                psim = difflib.SequenceMatcher(None, tok_key, n_key).ratio()
                rsim = difflib.SequenceMatcher(None, tok_plain, n_plain).ratio()

                if is_nik:
                    ok = (psim >= 0.80 and rsim >= 0.65) or (
                        tok_key == n_key and rsim >= 0.55
                    )
                else:
                    ok = (
                        len(tok_plain) >= 5
                        and tok_plain[0] == n_plain[0]
                        and (
                            (psim >= 0.85 and rsim >= 0.72)
                            or (tok_key == n_key and rsim >= 0.65)
                        )
                    )

                if ok:
                    score = 0.5 * psim + 0.5 * rsim + (
                        0.05 if tok_plain[0] == n_plain[0] else 0.0
                    )
                    if best is None or score > best[0]:
                        best = (score, name, psim, rsim)

            if best is None:
                continue

            _, name, psim, rsim = best
            if tok == name:
                continue

            out_parts.append(text[last_end : m.start(1)])
            out_parts.append(name)
            last_end = m.end(1)

            key = f"{tok} -> {name}"
            if key not in changes:
                changes[key] = {
                    "original": tok,
                    "replacement": name,
                    "category": "sutta_canon",
                    "explanation": f"Canonical Pali Nikaya title ('{name}')",
                    "rationale": f"Phonetic Nikaya anchor before '{follow}' (psim={psim:.2f}, rsim={rsim:.2f})",
                    "count": 0,
                }
            changes[key]["count"] += 1

        if last_end == 0:
            return text, []

        out_parts.append(text[last_end:])
        return "".join(out_parts), list(changes.values())
