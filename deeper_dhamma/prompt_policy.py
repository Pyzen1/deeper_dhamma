"""
Modular, Reversible ASR Prompt Steering Policy.

Isolates Whisper prompt-persistence routing (`initial_only` vs. `persistent`),
optional episode-title Pāḷi enrichment, and prose framing from `deeper_dhamma.asr`
and `deeper_dhamma.pipeline`.

In `faster-whisper`, `initial_prompt` is prepended to `all_tokens` at `seek=0`, and
when `condition_on_previous_text=False` (used to prevent multi-turn looping/drift),
`prompt_reset_since = len(all_tokens)` discards `initial_prompt` after the first
30-second window. Routing the formatted prompt string through `hotwords` (with
`initial_prompt=None` and `prefix=None`) causes `WhisperModel.get_prompt()` to emit
`<|startofprev|> <steering_tokens> <|startoftranscript|>` identically on every
30-second decode window without enabling `condition_on_previous_text`.

Stage 1b (`mode="persistent"`, `enrich_from_title=True`) is the production default.
Rolling back to legacy window-0-only behavior is a single policy flag
(`mode="initial_only"`, `enrich_from_title=False`, or CLI `--prompt-mode initial_only`).
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import re
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from deeper_dhamma.lexicon import strip_diacritics

logger = logging.getLogger("prompt_policy")

VALID_PROMPT_MODES: Tuple[str, ...] = ("initial_only", "persistent")

_SUTTA_CODE_RE = re.compile(r"\b(dn|mn|sn|an|kn)\s*(\d+(?:\.\d+)?)\b", re.IGNORECASE)
_SUTTA_PHRASE_RE = re.compile(r"\b([a-z]{4,}\s+sutta)\b", re.IGNORECASE)
_NIKAYA_MAP = {
    "dn": "Digha Nikaya",
    "mn": "Majjhima Nikaya",
    "sn": "Samyutta Nikaya",
    "an": "Anguttara Nikaya",
    "kn": "Khuddaka Nikaya",
}

SUTTA_TOPIC_COMPANIONS: Dict[str, Tuple[str, ...]] = {
    "anapanasati": (
        "kayanupassana", "vedananupassana", "cittanupassana", "dhammanupassana",
        "cittasankhara", "kayasankhara", "pitisukha", "sammasamadhi",
    ),
    "mn118": (
        "kayanupassana", "vedananupassana", "cittanupassana", "dhammanupassana",
        "cittasankhara", "kayasankhara", "pitisukha", "sammasamadhi",
    ),
    "satipatthana": (
        "kayanupassana", "vedananupassana", "cittanupassana", "dhammanupassana",
        "satipatthana", "samadhi",
    ),
    "mn10": (
        "kayanupassana", "vedananupassana", "cittanupassana", "dhammanupassana",
        "satipatthana", "samadhi",
    ),
    "dn22": (
        "kayanupassana", "vedananupassana", "cittanupassana", "dhammanupassana",
        "satipatthana", "samadhi",
    ),
    "vimamsaka": ("Tathagata", "vimamsaka"),
    "mn47": ("Tathagata", "vimamsaka"),
    "potthapada": ("Potthapada", "Citta", "Hatthisariputta", "Sariputta", "sanna", "jhana"),
    "dn9": ("Potthapada", "Citta", "Hatthisariputta", "Sariputta", "sanna", "jhana"),
    "dependent origination": (
        "paticcasamuppada", "avijja", "sankhara", "vinnana", "namarupa",
        "salayatana", "phassa", "vedana", "tanha", "upadana",
    ),
    "paticcasamuppada": (
        "paticcasamuppada", "avijja", "sankhara", "vinnana", "namarupa",
        "salayatana", "phassa", "vedana", "tanha", "upadana",
    ),
    "mahaparinibbana": ("Mahaparinibbana", "Tathagata", "Ananda", "Vesali", "Kusinara", "parinibbana"),
    "dn16": ("Mahaparinibbana", "Tathagata", "Ananda", "Vesali", "Kusinara", "parinibbana"),
    "sattasuriya": ("Sattasuriya Sutta", "Vesali", "Ambapali", "Therigatha", "Sariputta", "Moggallana", "Anuruddha"),
    "an7.66": ("Sattasuriya Sutta", "Vesali", "Ambapali", "Therigatha", "Sariputta", "Moggallana", "Anuruddha"),
}

_TITLE_STOPWORDS: FrozenSet[str] = frozenset({
    "about", "after", "again", "ajahn", "april", "august", "before", "being",
    "bhante", "bodhinyana", "buddha", "buddhism", "buddhist", "class", "day",
    "december", "dhamma", "dhammaloka", "dhammasara", "discourse", "eight",
    "evening", "february", "first", "five", "foundations", "four", "friday",
    "further", "guided", "happy", "heart", "january", "july", "june", "march",
    "meditation", "mindfulness", "monday", "month", "morning", "night",
    "nine", "noble", "november", "october", "opening", "other", "part",
    "peace", "question", "questions", "rains", "retreat", "saturday", "second",
    "september", "series", "session", "seven", "silence", "six", "special",
    "spirit", "stillness", "story", "sunday", "sutta", "suttas", "talk",
    "talks", "teaching", "teachings", "ten", "there", "these", "third",
    "those", "three", "thursday", "today", "tuesday", "understand",
    "understanding", "ven", "venerable", "video", "wednesday", "weekend",
    "which", "wisdom", "workshop", "world", "years",
})


@dataclass(frozen=True)
class PromptSteeringPolicy:
    """Policy governing how Whisper receives Pāḷi vocabulary steering across 30s windows."""

    mode: str = "persistent"
    enrich_from_title: bool = True
    frame_as_prose: bool = False
    max_terms: int = 30

    def __post_init__(self) -> None:
        if self.mode not in VALID_PROMPT_MODES:
            raise ValueError(
                f"Invalid prompt steering mode {self.mode!r}; expected one of {VALID_PROMPT_MODES}"
            )
        if self.max_terms < 1:
            raise ValueError(f"max_terms must be >= 1, got {self.max_terms}")


DEFAULT_PROMPT_POLICY = PromptSteeringPolicy()


def format_steering_prompt(
    prompt_text: Optional[str],
    policy: PromptSteeringPolicy,
) -> Optional[str]:
    """Normalizes and optionally wraps a comma-separated term list as short prose."""
    if not prompt_text:
        return None
    cleaned = " ".join(str(prompt_text).split()).strip()
    if not cleaned:
        return None
    if policy.frame_as_prose:
        low = cleaned.lower()
        if not low.startswith("dhamma talk") and not cleaned.endswith("."):
            return f"Dhamma talk discussing {cleaned}."
    return cleaned


def resolve_whisper_prompt_kwargs(
    prompt: Optional[str],
    hotwords: Optional[str],
    policy: PromptSteeringPolicy = DEFAULT_PROMPT_POLICY,
) -> Tuple[Optional[str], Optional[str]]:
    """
    Maps a logical steering prompt and explicit `hotwords` into Whisper kwargs
    `(initial_prompt, hotwords)` according to `policy.mode`.
    """
    if hotwords is not None and str(hotwords).strip():
        return prompt, str(hotwords).strip()

    if policy.mode == "initial_only":
        cleaned = prompt.strip() if isinstance(prompt, str) and prompt.strip() else prompt
        return cleaned, None

    # policy.mode == "persistent": route via `hotwords` with `initial_prompt=None`
    # so `WhisperModel.get_prompt()` injects the terms on every 30s seek window
    # without duplicating them on window 0.
    formatted = format_steering_prompt(prompt, policy)
    if not formatted:
        return None, None
    return None, formatted


def _dedupe_preserve_order(terms: List[str], limit: int) -> List[str]:
    seen = set()
    out: List[str] = []
    for raw in terms:
        t = str(raw).strip()
        if not t:
            continue
        key = strip_diacritics(t.lower())
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(t)
        if len(out) >= limit:
            break
    return out


def extract_title_pali_terms(
    lexicon_db: Any,
    episode_title: Optional[str],
    limit: int = 8,
) -> List[str]:
    """
    Extracts canonical Pāḷi terms and Sutta titles referenced by `episode_title`
    from `buddhism_lexicon.db` (`v_terms`). Fails open with `[]` on missing DB/title.
    """
    if not episode_title or lexicon_db is None or limit <= 0:
        return []

    plain_title = strip_diacritics(str(episode_title).lower())
    if not plain_title:
        return []

    found: List[str] = []

    # 1. Explicit Sutta phrase matches in the title (e.g., "Anapanasati Sutta")
    for m in _SUTTA_PHRASE_RE.finditer(plain_title):
        phrase = m.group(1).strip()
        head = phrase.split()[0]
        if head not in _TITLE_STOPWORDS:
            found.append(phrase.title())
            found.append(head)

    # 2. Sutta citation codes (e.g., "AN7.66", "MN 10", "DN 22")
    code_hits: List[Tuple[str, str, str, str]] = []
    for m in _SUTTA_CODE_RE.finditer(plain_title):
        nikaya = m.group(1).lower()
        num = m.group(2)
        if nikaya in _NIKAYA_MAP:
            found.append(_NIKAYA_MAP[nikaya])
        code_hits.append((nikaya, num, f"{nikaya}{num}", f"{nikaya} {num}"))

    # 2b. Landmark sutta / doctrinal companion terms
    for trigger, companions in SUTTA_TOPIC_COMPANIONS.items():
        if trigger in plain_title or any(c[2] == trigger for c in code_hits):
            found.extend(companions)

    # 3. Direct lexicon lookup against `v_terms`
    raw_tokens = [
        tok
        for tok in re.findall(r"[a-z]{5,}", plain_title)
        if tok not in _TITLE_STOPWORDS
    ]

    conn_ctx = getattr(lexicon_db, "connection", None) or getattr(lexicon_db, "_get_connection", None)
    if callable(conn_ctx):
        try:
            with conn_ctx() as conn:
                matched_descriptions: List[str] = []
                # Match sutta citations against `context_keywords` / `english_description`
                # with strict boundary verification so `MN 10` never matches `MN 101` / `MN 106`.
                for nikaya, num, compact_code, spaced_code in code_hits:
                    exact_code_re = re.compile(
                        rf"\b{re.escape(nikaya)}\s*{re.escape(num)}\b(?!\.\d|\d)",
                        re.IGNORECASE,
                    )
                    rows = conn.execute(
                        """
                        SELECT pali_plain, context_keywords, english_description FROM v_terms
                        WHERE category = 'sutta_canon'
                          AND (
                              LOWER(context_keywords) LIKE ?
                              OR LOWER(context_keywords) LIKE ?
                              OR LOWER(english_description) LIKE ?
                              OR LOWER(english_description) LIKE ?
                          )
                        LIMIT 12;
                        """,
                        (
                            f"%{compact_code}%",
                            f"%{spaced_code}%",
                            f"{compact_code}%",
                            f"{spaced_code}%",
                        ),
                    ).fetchall()
                    for r in rows:
                        haystack = f"{r['context_keywords'] or ''} {r['english_description'] or ''}"
                        if not exact_code_re.search(haystack):
                            continue
                        p = (r["pali_plain"] or "").strip()
                        if p:
                            found.append(p.title() if p.endswith(" sutta") else p)
                        if r["english_description"]:
                            matched_descriptions.append(str(r["english_description"]))
                        break

                # Match content tokens against canonical single-word Pāḷi entries
                if raw_tokens:
                    placeholders = ", ".join(["?"] * len(raw_tokens))
                    rows = conn.execute(
                        f"""
                        SELECT DISTINCT pali_plain, context_keywords, english_description
                        FROM v_terms
                        WHERE pali_plain IN ({placeholders});
                        """,
                        raw_tokens,
                    ).fetchall()
                    matched_plains = []
                    for r in rows:
                        p = (r["pali_plain"] or "").strip()
                        if p:
                            matched_plains.append(p)
                            found.append(p)
                        if r["english_description"]:
                            matched_descriptions.append(str(r["english_description"]))

                    # Pull closely linked sutta-step compounds (e.g., anapanasati -> cittasankhara, kayasankhara)
                    for mp in matched_plains[:2]:
                        rel_rows = conn.execute(
                            """
                            SELECT pali_plain FROM v_terms
                            WHERE category IN ('meditation', 'doctrinal', 'sutta_canon')
                              AND pali_plain != ?
                              AND pali_plain NOT LIKE '% %'
                              AND LOWER(context_keywords) LIKE ?
                            LIMIT 3;
                            """,
                            (mp, f"%{mp}%"),
                        ).fetchall()
                        for rr in rel_rows:
                            rp = (rr["pali_plain"] or "").strip()
                            if rp:
                                found.append(rp)

                # Extract canonical non-sutta Pāḷi headwords mentioned in matched sutta descriptions
                if matched_descriptions:
                    desc_plain = strip_diacritics(" ".join(matched_descriptions).lower())
                    desc_tokens = [
                        tok
                        for tok in re.findall(r"[a-z]{5,}", desc_plain)
                        if tok not in _TITLE_STOPWORDS
                    ]
                    desc_unique = _dedupe_preserve_order(desc_tokens, limit=25)
                    if desc_unique:
                        ph = ", ".join(["?"] * len(desc_unique))
                        d_rows = conn.execute(
                            f"""
                            SELECT pali_plain FROM v_terms
                            WHERE category != 'sutta_canon'
                              AND pali_plain IN ({ph})
                            LIMIT 3;
                            """,
                            desc_unique,
                        ).fetchall()
                        for dr in d_rows:
                            dp = (dr["pali_plain"] or "").strip()
                            if dp:
                                found.append(dp)
        except Exception as exc:
            logger.debug("Title Pāḷi term lookup skipped: %s", exc)

    return _dedupe_preserve_order(found, limit=limit)


def build_talk_prompt(
    lexicon_db: Any,
    teacher_slugs: Optional[List[str] | str] = None,
    episode_title: Optional[str] = None,
    policy: PromptSteeringPolicy = DEFAULT_PROMPT_POLICY,
) -> str:
    """
    Builds the talk-level Whisper steering string, optionally prepending canonical
    Pāḷi/sutta terms matched from `episode_title` when `policy.enrich_from_title=True`.
    """
    base_str = lexicon_db.get_prompt_steering_terms(
        teacher_slugs=teacher_slugs,
        limit=policy.max_terms,
    )
    if not policy.enrich_from_title or not episode_title:
        return base_str

    title_terms = extract_title_pali_terms(
        lexicon_db,
        episode_title,
        limit=min(10, policy.max_terms),
    )
    if not title_terms:
        return base_str

    base_terms = [t.strip() for t in base_str.split(",") if t.strip()]
    merged = _dedupe_preserve_order(title_terms + base_terms, limit=policy.max_terms)
    return ", ".join(merged)
