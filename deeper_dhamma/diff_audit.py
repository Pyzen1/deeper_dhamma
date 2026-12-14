"""
Read-Only Corpus Diff & Regression Audit Engine (`main.py diff`).

Compares archived `C:\\bswa\\site_data\\` `sharded_v1` snapshots (or explicit sharded
bundle directories / SQLite `.db` files) against each other or the live
`databases/dhamma_transcripts.db` to quantify structural integrity, verified
progress (canonical Pali formulas gained, residual distortions fixed, lexicon
rescues, malformed tokens removed), and regressions (lost formulas, newly
introduced malformed mega-tokens, Pass 2 guardrail failures, wiped turns, or
`words_blob` / `VBR1` seek-table mismatches).
"""

from __future__ import annotations

from collections import Counter
import gzip
import json
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

from deeper_dhamma.config import (
    BUDDHISM_LEXICON_DB_PATH,
    SITE_DATA_ARCHIVE_DIR,
    TRANSCRIPTS_DB_PATH,
)
from deeper_dhamma.export_web import _list_site_data_snapshots
from deeper_dhamma.formula_matcher import FORMULA_ENGLISH_STOPWORDS
from deeper_dhamma.lexicon import strip_diacritics
from deeper_dhamma.postprocess import (
    COMMON_ENGLISH_PROTECTED_WORDS,
    count_words_in_blob,
    extract_vbr_trailer,
)
from deeper_dhamma.span_refine import (
    RESIDUAL_DISTORTION_PATTERNS,
    _NON_LATIN_SCRIPT_RE,
    _PASS2_HALLUCINATION_PATTERNS,
    _find_consecutive_ngram_repeat,
    count_canonical_formulas,
    find_malformed_mega_tokens,
)

_NON_ALPHA_RE = re.compile(r"[^a-z]+")
_ALPHA_WORD_RE = re.compile(r"[a-z]+")
_ALNUM_WORD_RE = re.compile(r"[a-z0-9']+")
_RESIDUAL_MASTER_RE = re.compile(
    "|".join(f"(?:{p.pattern})" for _, p in RESIDUAL_DISTORTION_PATTERNS),
    re.IGNORECASE,
)
_HALLUCINATION_MASTER_RE = re.compile(
    "|".join(f"(?:{p.pattern})" for p in _PASS2_HALLUCINATION_PATTERNS),
    re.IGNORECASE,
)


def _ro_connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{db_path.resolve().as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _plain_alpha_tokens(text: str) -> List[str]:
    if not text:
        return []
    low = text.lower() if text.isascii() else strip_diacritics(text.lower())
    return _ALPHA_WORD_RE.findall(low)


_NUMBER_COMMA_RE = re.compile(r"(?<=\d),(?=\d)")


def _alnum_tokens(text: str) -> List[str]:
    if not text:
        return []
    low = text.lower() if text.isascii() else strip_diacritics(text.lower())
    low = _NUMBER_COMMA_RE.sub("", low)
    return _ALNUM_WORD_RE.findall(low)


def _count_residual_distortions(text: str) -> List[str]:
    if not text or not _RESIDUAL_MASTER_RE.search(text):
        return []
    hits: List[str] = []
    for name, pat in RESIDUAL_DISTORTION_PATTERNS:
        matches = pat.findall(text)
        if matches:
            hits.extend([name] * len(matches))
    return hits


def _snippet(text: str, limit: int = 160) -> str:
    compact = " ".join((text or "").split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3] + "..."


def list_archived_snapshots(
    site_data_dir: Path | str = SITE_DATA_ARCHIVE_DIR,
) -> List[Dict[str, Any]]:
    """Lists archived `sharded_v1` snapshots in chronological oldest-first order."""
    archive_dir = Path(site_data_dir)
    raw_snaps = _list_site_data_snapshots(archive_dir)
    out: List[Dict[str, Any]] = []
    for s in raw_snaps:
        manifest = s.get("manifest") or {}
        meta_path = Path(s["path"]) / "snapshot_meta.json"
        meta: Dict[str, Any] = {}
        if meta_path.exists():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta = loaded
            except (OSError, json.JSONDecodeError):
                pass
        out.append({
            "name": s["name"],
            "path": str(s["path"]),
            "version": s["version"],
            "archived_at": s["archived_at"],
            "corpus_sha256": s["corpus_sha256"],
            "episodes": meta.get("episodes") or manifest.get("episodes"),
            "transcribed_episodes": meta.get("transcribed_episodes") or manifest.get("transcribed_episodes"),
            "segments": meta.get("segments") or manifest.get("segments"),
            "total_gz_bytes": meta.get("total_gz_bytes") or manifest.get("total_gz_bytes"),
        })
    return out


def resolve_corpus_source(
    spec: str,
    site_data_dir: Path | str = SITE_DATA_ARCHIVE_DIR,
    live_db_path: Path | str = TRANSCRIPTS_DB_PATH,
) -> Dict[str, Any]:
    """
    Resolves a corpus selector (`live`, `latest`, `previous`, snapshot folder name,
    sharded bundle directory path, or SQLite `.db` path) into a normalized source dict.
    """
    raw_spec = str(spec or "").strip()
    if not raw_spec:
        raise ValueError("Empty corpus source specification.")

    low = raw_spec.lower()
    archive_dir = Path(site_data_dir)
    live_path = Path(live_db_path)

    if low == "live":
        if not live_path.exists():
            raise FileNotFoundError(f"Live transcripts database not found: {live_path}")
        return {
            "spec": "live",
            "label": f"live ({live_path.name})",
            "kind": "sqlite",
            "path": live_path,
        }

    if low in ("latest", "previous"):
        snaps = _list_site_data_snapshots(archive_dir)
        if not snaps:
            raise FileNotFoundError(f"No archived snapshots found in {archive_dir}")
        if low == "previous":
            if len(snaps) < 2:
                raise FileNotFoundError(
                    f"Requested 'previous' snapshot, but only {len(snaps)} snapshot(s) exist in {archive_dir}"
                )
            chosen = snaps[-2]
        else:
            chosen = snaps[-1]
        return {
            "spec": raw_spec,
            "label": chosen["name"],
            "kind": "sharded",
            "path": Path(chosen["path"]),
            "version": chosen.get("version"),
            "corpus_sha256": chosen.get("corpus_sha256", ""),
        }

    # Check if `spec` names a snapshot folder inside `site_data_dir`
    snap_candidate = archive_dir / raw_spec
    if snap_candidate.is_dir() and (
        (snap_candidate / "db_manifest.json").exists()
        or (snap_candidate / "core.db.gz").exists()
        or any(snap_candidate.glob("talks_*.db.gz"))
    ):
        return {
            "spec": raw_spec,
            "label": snap_candidate.name,
            "kind": "sharded",
            "path": snap_candidate,
        }

    # Explicit filesystem path
    p = Path(raw_spec)
    if p.is_dir():
        if (p / "db_manifest.json").exists() or (p / "core.db.gz").exists() or any(p.glob("talks_*.db.gz")):
            return {
                "spec": raw_spec,
                "label": p.name or str(p),
                "kind": "sharded",
                "path": p,
            }
        raise ValueError(f"Directory does not appear to be a sharded_v1 bundle: {p}")

    if p.is_file():
        return {
            "spec": raw_spec,
            "label": p.name,
            "kind": "sqlite",
            "path": p,
        }

    raise FileNotFoundError(
        f"Corpus source '{raw_spec}' not found (checked 'live', 'latest', 'previous', "
        f"{snap_candidate}, and literal path)."
    )


def load_corpus_snapshot(
    source: Dict[str, Any],
    episode_ids: Optional[Sequence[str]] = None,
    load_words: bool = False,
) -> Dict[str, Any]:
    """
    Loads transcribed episodes, ordered speech segments, and optionally `words_blob`
    records from a resolved `sqlite` or `sharded` source in read-only mode.
    """
    filter_ids: Optional[List[str]] = (
        [str(eid).strip() for eid in episode_ids if str(eid).strip()]
        if episode_ids
        else None
    )
    filter_set: Optional[Set[str]] = set(filter_ids) if filter_ids else None

    episodes: Dict[str, Dict[str, Any]] = {}
    segments: Dict[str, List[Tuple[int, float, float, str]]] = {}
    words: Dict[str, bytes] = {}

    kind = source["kind"]
    src_path = Path(source["path"])

    if kind == "sqlite":
        conn = _ro_connect(src_path)
        try:
            if filter_ids:
                ph = ", ".join(["?"] * len(filter_ids))
                ep_rows = conn.execute(
                    f"SELECT id, title, year, primary_teacher, is_transcribed "
                    f"FROM episodes WHERE is_transcribed = 1 AND id IN ({ph});",
                    filter_ids,
                ).fetchall()
                seg_rows = conn.execute(
                    f"SELECT episode_id, turn_index, start_sec, end_sec, text "
                    f"FROM speech_segments WHERE episode_id IN ({ph}) "
                    f"ORDER BY episode_id ASC, turn_index ASC;",
                    filter_ids,
                ).fetchall()
            else:
                ep_rows = conn.execute(
                    "SELECT id, title, year, primary_teacher, is_transcribed "
                    "FROM episodes WHERE is_transcribed = 1;"
                ).fetchall()
                seg_rows = conn.execute(
                    "SELECT episode_id, turn_index, start_sec, end_sec, text "
                    "FROM speech_segments ORDER BY episode_id ASC, turn_index ASC;"
                ).fetchall()

            for r in ep_rows:
                episodes[r["id"]] = dict(r)
            for ep_id, t_idx, st, en, txt in seg_rows:
                if filter_set is not None and ep_id not in filter_set:
                    continue
                segments.setdefault(ep_id, []).append(
                    (int(t_idx), float(st or 0.0), float(en or 0.0), txt or "")
                )

            if load_words:
                if filter_ids:
                    ph = ", ".join(["?"] * len(filter_ids))
                    w_rows = conn.execute(
                        f"SELECT episode_id, words_blob FROM episode_words WHERE episode_id IN ({ph});",
                        filter_ids,
                    ).fetchall()
                else:
                    w_rows = conn.execute("SELECT episode_id, words_blob FROM episode_words;").fetchall()
                for ep_id, blob in w_rows:
                    if blob:
                        words[ep_id] = bytes(blob)
        finally:
            conn.close()
        return {"source": source, "episodes": episodes, "segments": segments, "words": words}

    if kind == "sharded":
        manifest: Dict[str, Any] = {}
        manifest_path = src_path / "db_manifest.json"
        if manifest_path.exists():
            try:
                loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    manifest = loaded
            except (OSError, json.JSONDecodeError):
                manifest = {}

        core_name = (manifest.get("core") or {}).get("file") or "core.db.gz"
        core_gz = src_path / core_name
        if core_gz.exists():
            c_conn = sqlite3.connect(":memory:")
            c_conn.row_factory = sqlite3.Row
            try:
                c_conn.deserialize(gzip.decompress(core_gz.read_bytes()))
                if filter_ids:
                    ph = ", ".join(["?"] * len(filter_ids))
                    ep_rows = c_conn.execute(
                        f"SELECT id, title, year, primary_teacher, is_transcribed "
                        f"FROM episodes WHERE is_transcribed = 1 AND id IN ({ph});",
                        filter_ids,
                    ).fetchall()
                else:
                    ep_rows = c_conn.execute(
                        "SELECT id, title, year, primary_teacher, is_transcribed "
                        "FROM episodes WHERE is_transcribed = 1;"
                    ).fetchall()
                for r in ep_rows:
                    episodes[r["id"]] = dict(r)
            finally:
                c_conn.close()

        talk_files = [
            src_path / s["file"]
            for s in (manifest.get("talks") or [])
            if isinstance(s, dict) and s.get("file")
        ]
        if not talk_files:
            talk_files = sorted(src_path.glob("talks_*.db.gz"))

        for t_gz in talk_files:
            if not t_gz.exists():
                continue
            t_conn = sqlite3.connect(":memory:")
            try:
                t_conn.deserialize(gzip.decompress(t_gz.read_bytes()))
                if filter_ids:
                    ph = ", ".join(["?"] * len(filter_ids))
                    seg_rows = t_conn.execute(
                        f"SELECT episode_id, turn_index, start_sec, end_sec, text "
                        f"FROM speech_segments WHERE episode_id IN ({ph}) "
                        f"ORDER BY episode_id ASC, turn_index ASC;",
                        filter_ids,
                    ).fetchall()
                else:
                    seg_rows = t_conn.execute(
                        "SELECT episode_id, turn_index, start_sec, end_sec, text "
                        "FROM speech_segments ORDER BY episode_id ASC, turn_index ASC;"
                    ).fetchall()
                for ep_id, t_idx, st, en, txt in seg_rows:
                    segments.setdefault(ep_id, []).append(
                        (int(t_idx), float(st or 0.0), float(en or 0.0), txt or "")
                    )
            finally:
                t_conn.close()

        if load_words:
            word_files = [
                src_path / s["file"]
                for s in (manifest.get("words") or [])
                if isinstance(s, dict) and s.get("file")
            ]
            if not word_files:
                word_files = sorted(src_path.glob("words_*.db.gz"))

            for w_gz in word_files:
                if not w_gz.exists():
                    continue
                w_conn = sqlite3.connect(":memory:")
                try:
                    w_conn.deserialize(gzip.decompress(w_gz.read_bytes()))
                    if filter_ids:
                        ph = ", ".join(["?"] * len(filter_ids))
                        w_rows = w_conn.execute(
                            f"SELECT episode_id, words_blob FROM episode_words WHERE episode_id IN ({ph});",
                            filter_ids,
                        ).fetchall()
                    else:
                        w_rows = w_conn.execute("SELECT episode_id, words_blob FROM episode_words;").fetchall()
                    for ep_id, blob in w_rows:
                        if blob:
                            words[ep_id] = bytes(blob)
                finally:
                    w_conn.close()

        return {"source": source, "episodes": episodes, "segments": segments, "words": words}

    raise ValueError(f"Unsupported corpus source kind: {kind!r}")


def _load_pali_lexicon_terms(lexicon_db_path: Optional[Path | str]) -> FrozenSet[str]:
    """Loads canonical lowercase plain Pāḷi terms (len >= 5) read-only; fails open if missing."""
    db_path = Path(lexicon_db_path) if lexicon_db_path is not None else BUDDHISM_LEXICON_DB_PATH
    if not db_path.exists():
        return frozenset()
    terms: Set[str] = set()
    try:
        conn = _ro_connect(db_path)
        try:
            for (raw_pali,) in conn.execute(
                "SELECT DISTINCT pali_plain FROM v_terms WHERE LENGTH(pali_plain) >= 5;"
            ):
                cleaned = _NON_ALPHA_RE.sub("", strip_diacritics(str(raw_pali or "").lower()))
                if (
                    len(cleaned) >= 5
                    and cleaned not in COMMON_ENGLISH_PROTECTED_WORDS
                    and cleaned not in FORMULA_ENGLISH_STOPWORDS
                ):
                    terms.add(cleaned)
        finally:
            conn.close()
    except Exception:
        return frozenset()
    return frozenset(terms)


def _has_timestamp_inversion(segs: Sequence[Tuple[int, float, float, str]]) -> bool:
    prev_st = -1.0
    for _, st, en, _ in segs:
        if en < st - 0.01:
            return True
        if st < prev_st - 0.01:
            return True
        prev_st = st
    return False


def compare_corpora(
    base_spec: str = "latest",
    target_spec: str = "live",
    *,
    site_data_dir: Path | str = SITE_DATA_ARCHIVE_DIR,
    live_db_path: Path | str = TRANSCRIPTS_DB_PATH,
    episode_ids: Optional[Sequence[str]] = None,
    check_words: bool = False,
    max_examples: int = 15,
    lexicon_db_path: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """
    Compares `base_spec` against `target_spec` across structural integrity, verified
    progress, and verified regressions without modifying any database or snapshot.
    """
    t0 = time.time()
    base_src = resolve_corpus_source(base_spec, site_data_dir=site_data_dir, live_db_path=live_db_path)
    target_src = resolve_corpus_source(target_spec, site_data_dir=site_data_dir, live_db_path=live_db_path)

    base_data = load_corpus_snapshot(base_src, episode_ids=episode_ids, load_words=check_words)
    target_data = load_corpus_snapshot(target_src, episode_ids=episode_ids, load_words=check_words)
    pali_terms = _load_pali_lexicon_terms(lexicon_db_path)

    base_eps = set(base_data["episodes"].keys()) | set(base_data["segments"].keys())
    target_eps = set(target_data["episodes"].keys()) | set(target_data["segments"].keys())
    added_eps = sorted(target_eps - base_eps)
    removed_eps = sorted(base_eps - target_eps)
    common_eps = sorted(base_eps & target_eps)

    # Counters
    episodes_changed = 0
    segments_changed = 0
    segment_count_mismatches = 0
    wiped_to_empty_turns = 0
    timestamp_inversions = 0
    words_token_mismatches = 0
    vbr_trailers_lost = 0

    canonical_formulas_gained = 0
    residual_distortions_fixed = 0
    malformed_tokens_removed = 0
    lexicon_pali_rescues = 0

    canonical_formulas_lost = 0
    malformed_tokens_introduced = 0
    residual_distortions_introduced = 0
    pass2_guard_failures = 0
    pass2_guard_breakdown: Counter[str] = Counter()

    progress_examples: Dict[str, List[Dict[str, Any]]] = {
        "canonical_formulas_gained": [],
        "residual_distortions_fixed": [],
        "malformed_tokens_removed": [],
        "lexicon_pali_rescues": [],
    }
    regression_examples: Dict[str, List[Dict[str, Any]]] = {
        "canonical_formulas_lost": [],
        "malformed_tokens_introduced": [],
        "residual_distortions_introduced": [],
        "pass2_guard_failures": [],
        "structural_errors": [],
    }

    def _add_example(bucket: Dict[str, List[Dict[str, Any]]], key: str, item: Dict[str, Any]) -> None:
        if len(bucket[key]) < max_examples:
            bucket[key].append(item)

    for ep_id in common_eps:
        b_segs = base_data["segments"].get(ep_id, [])
        t_segs = target_data["segments"].get(ep_id, [])

        if _has_timestamp_inversion(t_segs) and not _has_timestamp_inversion(b_segs):
            timestamp_inversions += 1
            _add_example(regression_examples, "structural_errors", {
                "episode_id": ep_id,
                "turn_index": None,
                "detail": "timestamp_inversion",
                "pre_snippet": "",
                "post_snippet": "",
            })

        ep_had_change = False

        if len(b_segs) != len(t_segs):
            segment_count_mismatches += 1
            ep_had_change = True
            _add_example(regression_examples, "structural_errors", {
                "episode_id": ep_id,
                "turn_index": None,
                "detail": f"segment_count_mismatch ({len(b_segs)} -> {len(t_segs)})",
                "pre_snippet": "",
                "post_snippet": "",
            })
            # Compare shared turn_index pairs if any
            b_by_idx = {s[0]: s for s in b_segs}
            t_by_idx = {s[0]: s for s in t_segs}
            seg_pairs = [(b_by_idx[k], t_by_idx[k]) for k in sorted(set(b_by_idx) & set(t_by_idx))]
        else:
            seg_pairs = list(zip(b_segs, t_segs))

        for b_seg, t_seg in seg_pairs:
            t_idx = t_seg[0]
            pre_txt = b_seg[3]
            post_txt = t_seg[3]
            if pre_txt == post_txt:
                continue

            ep_had_change = True
            segments_changed += 1

            if pre_txt.strip() and not post_txt.strip():
                wiped_to_empty_turns += 1
                _add_example(regression_examples, "structural_errors", {
                    "episode_id": ep_id,
                    "turn_index": t_idx,
                    "detail": "wiped_to_empty_turn",
                    "pre_snippet": _snippet(pre_txt),
                    "post_snippet": "",
                })
                continue

            # Trim identical prefix/suffix whitespace tokens with a 10-word margin
            pre_raw = pre_txt.split()
            post_raw = post_txt.split()
            pre_n = len(pre_raw)
            post_n = len(post_raw)
            lo = 0
            min_raw = min(pre_n, post_n)
            while lo < min_raw and pre_raw[lo] == post_raw[lo]:
                lo += 1
            hi_pre = pre_n
            hi_post = post_n
            while hi_pre > lo and hi_post > lo and pre_raw[hi_pre - 1] == post_raw[hi_post - 1]:
                hi_pre -= 1
                hi_post -= 1
            win_lo = max(0, lo - 10)
            pre_win = " ".join(pre_raw[win_lo : min(pre_n, hi_pre + 10)])
            post_win = " ".join(post_raw[win_lo : min(post_n, hi_post + 10)])

            # 1. Canonical Pali formulas
            pre_f = count_canonical_formulas(pre_win)
            post_f = count_canonical_formulas(post_win)
            if post_f > pre_f:
                diff_f = post_f - pre_f
                canonical_formulas_gained += diff_f
                _add_example(progress_examples, "canonical_formulas_gained", {
                    "episode_id": ep_id,
                    "turn_index": t_idx,
                    "detail": f"+{diff_f} formula(s) ({pre_f}->{post_f})",
                    "pre_snippet": _snippet(pre_win),
                    "post_snippet": _snippet(post_win),
                })
            elif post_f < pre_f:
                diff_f = pre_f - post_f
                canonical_formulas_lost += diff_f
                _add_example(regression_examples, "canonical_formulas_lost", {
                    "episode_id": ep_id,
                    "turn_index": t_idx,
                    "detail": f"-{diff_f} formula(s) ({pre_f}->{post_f})",
                    "pre_snippet": _snippet(pre_win),
                    "post_snippet": _snippet(post_win),
                })

            # 2. Malformed mega-tokens
            pre_mal = find_malformed_mega_tokens(pre_win)
            post_mal = find_malformed_mega_tokens(post_win)
            if len(post_mal) < len(pre_mal):
                removed = len(pre_mal) - len(post_mal)
                malformed_tokens_removed += removed
                _add_example(progress_examples, "malformed_tokens_removed", {
                    "episode_id": ep_id,
                    "turn_index": t_idx,
                    "detail": f"removed: {', '.join(pre_mal[:3])}",
                    "pre_snippet": _snippet(pre_win),
                    "post_snippet": _snippet(post_win),
                })
            elif len(post_mal) > len(pre_mal):
                added = len(post_mal) - len(pre_mal)
                malformed_tokens_introduced += added
                pre_mal_set = set(pre_mal)
                novel_mal = [m for m in post_mal if m not in pre_mal_set] or post_mal
                _add_example(regression_examples, "malformed_tokens_introduced", {
                    "episode_id": ep_id,
                    "turn_index": t_idx,
                    "detail": f"introduced: {', '.join(novel_mal[:3])}",
                    "pre_snippet": _snippet(pre_win),
                    "post_snippet": _snippet(post_win),
                })

            # 3. Residual distortion patterns
            pre_dist = Counter(_count_residual_distortions(pre_win))
            post_dist = Counter(_count_residual_distortions(post_win))
            fixed_map = pre_dist - post_dist
            intro_map = post_dist - pre_dist
            if fixed_map:
                fixed_cnt = sum(fixed_map.values())
                residual_distortions_fixed += fixed_cnt
                _add_example(progress_examples, "residual_distortions_fixed", {
                    "episode_id": ep_id,
                    "turn_index": t_idx,
                    "detail": f"fixed: {', '.join(sorted(fixed_map.keys()))}",
                    "pre_snippet": _snippet(pre_win),
                    "post_snippet": _snippet(post_win),
                })
            if intro_map:
                intro_cnt = sum(intro_map.values())
                residual_distortions_introduced += intro_cnt
                _add_example(regression_examples, "residual_distortions_introduced", {
                    "episode_id": ep_id,
                    "turn_index": t_idx,
                    "detail": f"introduced: {', '.join(sorted(intro_map.keys()))}",
                    "pre_snippet": _snippet(pre_win),
                    "post_snippet": _snippet(post_win),
                })

            # 4. Fast-pathed Pass 2 guardrail check (excluding buckets already counted above)
            pre_toks = _plain_alpha_tokens(pre_win)
            post_toks = _plain_alpha_tokens(post_win)

            guard_reason: Optional[str] = None
            if post_n > max(12, int(max(1, pre_n) * 2.5)):
                guard_reason = f"runaway_length({post_n}>{pre_n})"
            elif pre_n >= 10 and post_n < max(4, int(pre_n * 0.55)):
                guard_reason = f"truncated_length({post_n}<{pre_n})"
            elif _HALLUCINATION_MASTER_RE.search(post_win) and not _HALLUCINATION_MASTER_RE.search(pre_win):
                guard_reason = "whisper_hallucination"
            elif _NON_LATIN_SCRIPT_RE.search(post_win) and not _NON_LATIN_SCRIPT_RE.search(pre_win):
                guard_reason = "non_latin_script_leak"
            elif len(post_win) >= 4:
                post_alnum = _alnum_tokens(post_win)
                if len(post_alnum) >= 4:
                    rep = _find_consecutive_ngram_repeat(post_alnum)
                    if rep is not None and _find_consecutive_ngram_repeat(_alnum_tokens(pre_win)) != rep:
                        guard_reason = "repetition_loop"

            if guard_reason is not None:
                rkey = guard_reason.split("(")[0]
                pass2_guard_failures += 1
                pass2_guard_breakdown[rkey] += 1
                _add_example(regression_examples, "pass2_guard_failures", {
                    "episode_id": ep_id,
                    "turn_index": t_idx,
                    "detail": guard_reason,
                    "pre_snippet": _snippet(pre_win),
                    "post_snippet": _snippet(post_win),
                })

            # 5. Canonical Pali lexicon rescues (O(N) Counter diff on changed window)
            if pali_terms and post_toks:
                post_pali = [t for t in post_toks if t in pali_terms]
                if post_pali:
                    pre_counts = Counter(t for t in pre_toks if t in pali_terms)
                    post_counts = Counter(post_pali)
                    rescued_in_seg = sorted(t for t, c in post_counts.items() if c > pre_counts[t])
                    if rescued_in_seg:
                        lexicon_pali_rescues += len(rescued_in_seg)
                        _add_example(progress_examples, "lexicon_pali_rescues", {
                            "episode_id": ep_id,
                            "turn_index": t_idx,
                            "detail": f"rescued: {', '.join(rescued_in_seg[:4])}",
                            "pre_snippet": _snippet(pre_win),
                            "post_snippet": _snippet(post_win),
                        })

        if ep_had_change:
            episodes_changed += 1
            if check_words:
                b_blob = base_data["words"].get(ep_id)
                t_blob = target_data["words"].get(ep_id)
                expected_toks = sum(len(s[3].split()) for s in t_segs)
                if t_blob is None or count_words_in_blob(t_blob) != expected_toks:
                    words_token_mismatches += 1
                    _add_example(regression_examples, "structural_errors", {
                        "episode_id": ep_id,
                        "turn_index": None,
                        "detail": f"words_blob_mismatch (blob={count_words_in_blob(t_blob)} vs segs={expected_toks})",
                        "pre_snippet": "",
                        "post_snippet": "",
                    })
                if b_blob and extract_vbr_trailer(b_blob) and not extract_vbr_trailer(t_blob):
                    vbr_trailers_lost += 1
                    _add_example(regression_examples, "structural_errors", {
                        "episode_id": ep_id,
                        "turn_index": None,
                        "detail": "vbr_trailer_lost",
                        "pre_snippet": "",
                        "post_snippet": "",
                    })

    total_progress = (
        canonical_formulas_gained
        + residual_distortions_fixed
        + malformed_tokens_removed
        + lexicon_pali_rescues
    )
    total_regressions = (
        canonical_formulas_lost
        + malformed_tokens_introduced
        + residual_distortions_introduced
        + pass2_guard_failures
        + wiped_to_empty_turns
        + timestamp_inversions
        + words_token_mismatches
        + vbr_trailers_lost
    )

    elapsed = round(time.time() - t0, 2)
    return {
        "base": {
            "spec": base_src["spec"],
            "label": base_src["label"],
            "kind": base_src["kind"],
            "path": str(base_src["path"]),
        },
        "target": {
            "spec": target_src["spec"],
            "label": target_src["label"],
            "kind": target_src["kind"],
            "path": str(target_src["path"]),
        },
        "check_words": bool(check_words),
        "structural": {
            "base_episodes": len(base_eps),
            "target_episodes": len(target_eps),
            "added_episodes": len(added_eps),
            "removed_episodes": len(removed_eps),
            "added_episode_ids": added_eps[:20],
            "removed_episode_ids": removed_eps[:20],
            "common_episodes": len(common_eps),
            "episodes_changed": episodes_changed,
            "segments_changed": segments_changed,
            "segment_count_mismatches": segment_count_mismatches,
            "wiped_to_empty_turns": wiped_to_empty_turns,
            "timestamp_inversions": timestamp_inversions,
            "words_token_mismatches": words_token_mismatches if check_words else None,
            "vbr_trailers_lost": vbr_trailers_lost if check_words else None,
        },
        "progress": {
            "canonical_formulas_gained": canonical_formulas_gained,
            "residual_distortions_fixed": residual_distortions_fixed,
            "malformed_tokens_removed": malformed_tokens_removed,
            "lexicon_pali_rescues": lexicon_pali_rescues,
            "examples": progress_examples,
        },
        "regressions": {
            "canonical_formulas_lost": canonical_formulas_lost,
            "malformed_tokens_introduced": malformed_tokens_introduced,
            "residual_distortions_introduced": residual_distortions_introduced,
            "pass2_guard_failures": pass2_guard_failures,
            "pass2_guard_breakdown": dict(pass2_guard_breakdown),
            "examples": regression_examples,
        },
        "summary": {
            "total_progress_events": total_progress,
            "total_regression_events": total_regressions,
            "net_delta": total_progress - total_regressions,
            "verdict": "CLEAN" if total_regressions == 0 else "REGRESSIONS_DETECTED",
            "elapsed_sec": elapsed,
        },
    }


def format_diff_report(report: Dict[str, Any], max_examples: int = 10) -> str:
    """Formats a human-readable ASCII summary scorecard for `compare_corpora()`."""
    st = report["structural"]
    pr = report["progress"]
    rg = report["regressions"]
    sm = report["summary"]

    lines: List[str] = [
        "=" * 78,
        "BSWA Deeper Dhamma — Corpus Progress & Regression Diff",
        "=" * 78,
        f"Base   : {report['base']['label']} ({report['base']['kind']})",
        f"Target : {report['target']['label']} ({report['target']['kind']})",
        f"Elapsed: {sm['elapsed_sec']:.2f}s | Verdict: {sm['verdict']}",
        "-" * 78,
        "[Structural Integrity]",
        f"  Episodes (base -> target) : {st['base_episodes']:,} -> {st['target_episodes']:,} "
        f"(+{st['added_episodes']} added, -{st['removed_episodes']} removed, {st['common_episodes']:,} common)",
        f"  Changed talks / segments  : {st['episodes_changed']:,} episode(s) / {st['segments_changed']:,} segment(s)",
        f"  Segment count mismatches  : {st['segment_count_mismatches']}",
        f"  Wiped-to-empty turns      : {st['wiped_to_empty_turns']}",
        f"  Timestamp inversions      : {st['timestamp_inversions']}",
    ]
    if report.get("check_words"):
        lines.append(f"  words_blob token mismatch : {st['words_token_mismatches']}")
        lines.append(f"  VBR1 trailers lost        : {st['vbr_trailers_lost']}")

    lines.extend([
        "-" * 78,
        "[Verified Progress (+)]",
        f"  Canonical formulas gained : +{pr['canonical_formulas_gained']:,}",
        f"  Residual distortions fixed: +{pr['residual_distortions_fixed']:,}",
        f"  Malformed tokens removed  : +{pr['malformed_tokens_removed']:,}",
        f"  Lexicon Pali rescues      : +{pr['lexicon_pali_rescues']:,}",
        "-" * 78,
        "[Verified Regressions (-)]",
        f"  Canonical formulas lost   : -{rg['canonical_formulas_lost']:,}",
        f"  Malformed tokens added    : -{rg['malformed_tokens_introduced']:,}",
        f"  Residual distortions added: -{rg['residual_distortions_introduced']:,}",
        f"  Pass 2 guard failures     : -{rg['pass2_guard_failures']:,}"
        + (
            f" ({', '.join(f'{k}={v}' for k, v in sorted(rg['pass2_guard_breakdown'].items()))})"
            if rg["pass2_guard_breakdown"]
            else ""
        ),
        "-" * 78,
        f"NET SCORECARD: +{sm['total_progress_events']:,} progress | "
        f"-{sm['total_regression_events']:,} regressions | net={sm['net_delta']:+,} | {sm['verdict']}",
    ])

    if max_examples > 0:
        for section_title, bucket in [
            ("Top Regression Examples", rg["examples"]),
            ("Top Progress Examples", pr["examples"]),
        ]:
            shown = 0
            section_lines: List[str] = []
            for cat, items in bucket.items():
                for it in items:
                    if shown >= max_examples:
                        break
                    turn_lbl = f"t{it['turn_index']}" if it["turn_index"] is not None else "ep"
                    section_lines.append(f"  [{cat}] {it['episode_id']} ({turn_lbl}) — {it['detail']}")
                    if it.get("pre_snippet"):
                        section_lines.append(f"    PRE : {it['pre_snippet']}")
                    if it.get("post_snippet"):
                        section_lines.append(f"    POST: {it['post_snippet']}")
                    shown += 1
                if shown >= max_examples:
                    break
            if section_lines:
                lines.append("-" * 78)
                lines.append(f"[{section_title}]")
                lines.extend(section_lines)

    lines.append("=" * 78)
    return "\n".join(lines)
