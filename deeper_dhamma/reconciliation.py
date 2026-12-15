"""
Build-Time Per-Archive Catalog Reconciliation & SVG/HTML Renderers.

Computes exact reconciliation metrics from each archive's `catalog.json`,
`dhamma_transcripts.db`, `pipeline_state.db`, and local audio directory, and
renders the About/Notes summaries, desktop/mobile SVG reconciliation diagrams,
and breakdown tables at static build time.
"""

from __future__ import annotations

from collections import defaultdict
import html
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Dict, List, Optional, Tuple

from deeper_dhamma.catalog import is_english_talk, parse_episode_metadata
from deeper_dhamma.config import (
    PIPELINE_DB_PATH,
    SUPPORTED_AUDIO_EXTENSIONS,
    TRANSCRIPTS_DB_PATH,
    get_feed_by_code,
    get_site_config,
)

NON_ENGLISH_LANGUAGE_RULES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    (
        "Thai",
        re.compile(
            r"\b(?:in\s+)?thai(?!\s+(?:forest|tradition|monaster\w*|monk\w*|sangha|buddhis\w*))|[\u0e00-\u0e7f]",
            re.IGNORECASE,
        ),
    ),
    ("Sinhalese", re.compile(r"\bsinhalese\b|\bsinhala\b|[\u0d80-\u0dff]", re.IGNORECASE)),
    ("Indonesian", re.compile(r"\bindonesian\b", re.IGNORECASE)),
    ("Chinese", re.compile(r"\bchinese\b|\bmandarin\b|\bcantonese\b|[\u4e00-\u9fff]", re.IGNORECASE)),
    ("Vietnamese", re.compile(r"\bvietnamese\b", re.IGNORECASE)),
    ("Burmese", re.compile(r"\bburmese\b", re.IGNORECASE)),
)


def _detect_non_english_language(title: str) -> str:
    """Classifies a non-English episode title into a display language bucket."""
    for label, pattern in NON_ENGLISH_LANGUAGE_RULES:
        if pattern.search(title):
            return label
    return "Other"


def _truncate_text(text: str, max_len: int = 44) -> str:
    """Truncates text with an ellipsis for compact SVG labels."""
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1].rstrip() + "…"


def _format_feed_label(site_cfg: Dict[str, Any]) -> str:
    """Formats a non-redundant podcast feed display title (avoids 'BSWA BSWA Podcast')."""
    title = str(site_cfg.get("title") or "Deeper Dhamma").strip()
    if title.upper().startswith("BSWA "):
        return title
    return f"BSWA {title}"


def _resolve_transcript_archive_id(conn: sqlite3.Connection, site_code: str, feed_slug: str) -> Optional[int]:
    """Resolves the archive_id in dhamma_transcripts.db when multi-archive schema is present."""
    ep_cols = {r[1] for r in conn.execute("PRAGMA table_info(episodes);").fetchall()}
    has_archives = bool(
        conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='archives';").fetchone()
    )
    if "archive_id" not in ep_cols or not has_archives:
        return None
    row = conn.execute(
        "SELECT id FROM archives WHERE lower(code) = ? OR lower(slug) = ? LIMIT 1;",
        (site_code.lower(), feed_slug.lower()),
    ).fetchone()
    return int(row[0]) if row else None


def _read_transcript_stats(
    transcripts_db_path: Path,
    site_code: str,
    feed_slug: str,
    metrics: Optional[Dict[str, Any]],
) -> Dict[str, Any]:
    """Reads archive-scoped episode, segment, duration, and year stats from dhamma_transcripts.db."""
    stats: Dict[str, Any] = {
        "db_total_episodes": int((metrics or {}).get("episodes") or 0),
        "transcribed_ids": set(),
        "transcribed_count": int((metrics or {}).get("transcribed_episodes") or 0),
        "spoken_turns": int((metrics or {}).get("segments") or 0),
        "audio_hours": 0.0,
        "min_year": None,
        "max_year": None,
    }
    if not transcripts_db_path.exists():
        return stats

    db_uri = transcripts_db_path.resolve().as_uri()
    conn = sqlite3.connect(f"{db_uri}?mode=ro", uri=True)
    try:
        conn.execute("PRAGMA query_only = ON;")
        archive_id = _resolve_transcript_archive_id(conn, site_code, feed_slug)
        if archive_id is not None:
            where_ep = "WHERE archive_id = ?"
            ep_params: Tuple[Any, ...] = (archive_id,)
        else:
            ep_cols = {r[1] for r in conn.execute("PRAGMA table_info(episodes);").fetchall()}
            has_archives = bool(
                conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='archives';").fetchone()
            )
            if "archive_id" in ep_cols and has_archives:
                return stats
            where_ep = ""
            ep_params = ()

        stats["db_total_episodes"] = int(
            conn.execute(f"SELECT COUNT(*) FROM episodes {where_ep};", ep_params).fetchone()[0]
        )

        trans_filter = (
            "archive_id = ? AND is_transcribed = 1 "
            if archive_id is not None
            else "is_transcribed = 1 "
        )
        trans_rows = conn.execute(
            f"""
            SELECT id, duration_sec
            FROM episodes
            WHERE {trans_filter}
              AND EXISTS (SELECT 1 FROM speech_segments s WHERE s.episode_id = episodes.id);
            """,
            ep_params,
        ).fetchall()
        trans_ids = {str(r[0]) for r in trans_rows}
        total_sec = sum(float(r[1] or 0.0) for r in trans_rows)
        stats["transcribed_ids"] = trans_ids
        stats["transcribed_count"] = len(trans_ids)
        stats["audio_hours"] = round(total_sec / 3600.0, 1)

        if archive_id is not None:
            turns = conn.execute(
                "SELECT COUNT(*) FROM speech_segments s JOIN episodes e ON e.id = s.episode_id WHERE e.archive_id = ?;",
                (archive_id,),
            ).fetchone()[0]
        else:
            turns = conn.execute("SELECT COUNT(*) FROM speech_segments;").fetchone()[0]
        stats["spoken_turns"] = int(turns or 0)

        yr_row = conn.execute(
            f"SELECT MIN(year), MAX(year) FROM episodes {where_ep + (' AND ' if where_ep else 'WHERE ')}year IS NOT NULL AND year > 1900;",
            ep_params,
        ).fetchone()
        if yr_row and yr_row[0] is not None and yr_row[1] is not None:
            stats["min_year"] = int(yr_row[0])
            stats["max_year"] = int(yr_row[1])
    finally:
        conn.close()
    return stats


def _read_pipeline_state(
    pipeline_db_path: Path,
    feed_slug: str,
    archive_dir: Optional[Path] = None,
) -> Tuple[Dict[str, Tuple[str, str]], List[Dict[str, str]]]:
    """Reads download errors and excluded-speech rows scoped to `feed_slug`."""
    download_errors: Dict[str, Tuple[str, str]] = {}
    excluded_rows: List[Dict[str, str]] = []
    if not pipeline_db_path.exists():
        return download_errors, excluded_rows

    p_uri = pipeline_db_path.resolve().as_uri()
    conn = sqlite3.connect(f"{p_uri}?mode=ro", uri=True)
    try:
        conn.execute("PRAGMA query_only = ON;")
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
        }
        if "episode_states" not in tables:
            return download_errors, excluded_rows

        matched_ar_ids: List[int] = []
        if "archive_roots" in tables:
            norm_arch = str(archive_dir.resolve()).replace("/", "\\").rstrip("\\").lower() if archive_dir else ""
            for ar_id_val, r_slug, r_root in conn.execute(
                "SELECT id, slug, root_path FROM archive_roots;"
            ).fetchall():
                slug_match = str(r_slug or "").strip().lower() == feed_slug.lower()
                root_norm = str(r_root or "").replace("/", "\\").rstrip("\\").lower()
                root_match = bool(
                    norm_arch
                    and root_norm
                    and (root_norm == norm_arch or root_norm.startswith(norm_arch + "\\"))
                )
                if slug_match or root_match:
                    matched_ar_ids.append(int(ar_id_val))

        if matched_ar_ids and "archive_files" in tables:
            placeholders = ",".join("?" for _ in matched_ar_ids)
            rows = conn.execute(
                f"""
                SELECT es.episode_uid, es.title, es.is_excluded, es.exclusion_reason,
                       es.last_error_op, es.last_error
                FROM episode_states es
                LEFT JOIN archive_files af ON af.id = es.archive_file_id
                WHERE (af.archive_root_id IN ({placeholders}) OR es.archive_file_id IS NULL)
                  AND (es.is_excluded = 1 OR (es.last_error_op = 'download' AND es.last_error IS NOT NULL));
                """,
                tuple(matched_ar_ids),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT episode_uid, title, is_excluded, exclusion_reason, last_error_op, last_error
                FROM episode_states
                WHERE is_excluded = 1 OR (last_error_op = 'download' AND last_error IS NOT NULL);
                """
            ).fetchall()

        for uid, title, is_exc, exc_reason, err_op, err_msg in rows:
            uid_str = str(uid or "").strip()
            if not uid_str:
                continue
            if err_op == "download" and err_msg:
                download_errors[uid_str] = (str(title or ""), str(err_msg))
            if int(is_exc or 0) == 1:
                excluded_rows.append(
                    {
                        "id": uid_str,
                        "title": str(title or ""),
                        "reason": str(exc_reason or "no_transcribable_speech"),
                    }
                )
    finally:
        conn.close()
    return download_errors, excluded_rows


def _count_disk_audio_files(archive_dir: Path) -> Optional[int]:
    """Counts supported audio files under `archive_dir`, or returns None if unavailable."""
    if not archive_dir.exists() or not archive_dir.is_dir():
        return None
    count = 0
    for path in archive_dir.rglob("*"):
        if path.is_file() and path.suffix.lower() in SUPPORTED_AUDIO_EXTENSIONS:
            count += 1
    return count


def compute_archive_reconciliation(
    site_code: str,
    *,
    transcripts_db_path: Path | str = TRANSCRIPTS_DB_PATH,
    pipeline_db_path: Path | str = PIPELINE_DB_PATH,
    catalog_path: Optional[Path | str] = None,
    archive_dir: Optional[Path | str] = None,
    metrics: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Computes an exact, additive reconciliation breakdown for a single archive site."""
    clean_code = str(site_code or "dd").strip().lower()
    site_cfg = get_site_config(clean_code)
    feed_cfg = get_feed_by_code(clean_code)
    feed_slug = str(feed_cfg["slug"])

    resolved_catalog = Path(catalog_path) if catalog_path is not None else Path(feed_cfg["catalog_path"])
    resolved_archive_dir = Path(archive_dir) if archive_dir is not None else Path(feed_cfg["archive_dir"])

    t_stats = _read_transcript_stats(Path(transcripts_db_path), clean_code, feed_slug, metrics)
    transcribed_ids: set[str] = t_stats["transcribed_ids"]
    transcribed_count: int = int(t_stats["transcribed_count"])
    spoken_turns: int = int(t_stats["spoken_turns"])
    audio_hours: float = float(t_stats["audio_hours"])
    min_year: Optional[int] = t_stats["min_year"]
    max_year: Optional[int] = t_stats["max_year"]
    db_total_episodes: int = int(t_stats["db_total_episodes"])

    download_errors, raw_excluded_rows = _read_pipeline_state(
        Path(pipeline_db_path), feed_slug, archive_dir=resolved_archive_dir
    )

    has_catalog = False
    non_english_by_lang: Dict[str, int] = {}
    unavailable_items: List[Dict[str, str]] = []
    excluded_speech_items: List[Dict[str, str]] = []
    duplicate_url_count = 0
    duplicate_recording_count = 0
    unarchived_other_count = 0
    pending_transcription = 0

    if resolved_catalog.exists():
        raw_cat = json.loads(resolved_catalog.read_text(encoding="utf-8"))
        episodes = raw_cat.get("episodes", raw_cat) if isinstance(raw_cat, dict) else raw_cat
        if isinstance(episodes, list):
            has_catalog = True
            total_feed = len(episodes)

            lang_counts: Dict[str, int] = defaultdict(int)
            english_eps: List[Dict[str, Any]] = []
            catalog_years: List[int] = []

            for ep in episodes:
                if not isinstance(ep, dict):
                    continue
                title = str(ep.get("title") or "")
                if not is_english_talk(title):
                    lang_counts[_detect_non_english_language(title)] += 1
                    continue
                english_eps.append(ep)
                y_str, _series, _fname = parse_episode_metadata(title, str(ep.get("upload_date") or ""))
                if str(y_str).isdigit():
                    y_int = int(y_str)
                    if y_int > 1900:
                        catalog_years.append(y_int)

            if min_year is None and catalog_years:
                min_year = min(catalog_years)
            if max_year is None and catalog_years:
                max_year = max(catalog_years)

            non_english_by_lang = dict(
                sorted(lang_counts.items(), key=lambda kv: (-kv[1], kv[0]))
            )
            non_english_total = sum(non_english_by_lang.values())
            english_in_scope = total_feed - non_english_total

            active_eps: List[Dict[str, Any]] = []
            for ep in english_eps:
                uid = str(ep.get("id") or "").strip()
                url = str(ep.get("media_url") or "").strip()
                err_info = download_errors.get(uid)
                if uid not in transcribed_ids and (not url or err_info is not None):
                    err_msg = err_info[1] if err_info else ""
                    if "404" in err_msg:
                        reason = "removed_404"
                    elif not url:
                        reason = "missing_media_url"
                    else:
                        reason = "download_error"
                    unavailable_items.append(
                        {
                            "id": uid,
                            "title": str(ep.get("title") or uid),
                            "reason": reason,
                        }
                    )
                else:
                    active_eps.append(ep)

            unavailable_count = len(unavailable_items)
            active_english = english_in_scope - unavailable_count
            active_ids = {str(ep.get("id") or "").strip() for ep in active_eps}

            # Group by media_url to count exact CDN link duplicates
            by_url: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            for ep in active_eps:
                url = str(ep.get("media_url") or "").strip()
                key = url if url else f"__id__:{ep.get('id')}"
                by_url[key].append(ep)

            unique_url_reps: List[Dict[str, Any]] = []
            for grp in by_url.values():
                trans_in_grp = [e for e in grp if str(e.get("id") or "").strip() in transcribed_ids]
                if trans_in_grp:
                    unique_url_reps.extend(trans_in_grp)
                    duplicate_url_count += len(grp) - len(trans_in_grp)
                else:
                    unique_url_reps.append(grp[0])
                    duplicate_url_count += len(grp) - 1

            # Group unique URL representatives by canonical destination path
            by_dest: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
            for ep in unique_url_reps:
                y_str, s_slug, fname = parse_episode_metadata(
                    str(ep.get("title") or ""), str(ep.get("upload_date") or "")
                )
                by_dest[f"{y_str}/{s_slug}/{fname}"].append(ep)

            for grp in by_dest.values():
                trans_in_grp = [e for e in grp if str(e.get("id") or "").strip() in transcribed_ids]
                if trans_in_grp:
                    duplicate_recording_count += len(grp) - len(trans_in_grp)
                else:
                    duplicate_recording_count += len(grp) - 1

            excluded_speech_items = [
                row
                for row in raw_excluded_rows
                if row["id"] not in transcribed_ids and row["id"] in active_ids
            ]

            disk_audio_count = _count_disk_audio_files(resolved_archive_dir)
            if disk_audio_count is not None:
                transcribable_on_disk = max(transcribed_count, disk_audio_count - len(excluded_speech_items))
                pending_transcription = min(
                    max(0, transcribable_on_disk - transcribed_count),
                    max(0, active_english - transcribed_count),
                )
            else:
                unique_est = max(
                    transcribed_count,
                    active_english
                    - duplicate_url_count
                    - duplicate_recording_count
                    - len(excluded_speech_items),
                )
                pending_transcription = max(0, unique_est - transcribed_count)

            # Defensive clamp so all additive stages remain non-negative
            transcribed_capped = min(transcribed_count, active_english)
            pending_transcription = min(pending_transcription, max(0, active_english - transcribed_capped))
            dedup_and_excluded_total = max(0, active_english - transcribed_capped - pending_transcription)

            dup_url_final = min(duplicate_url_count, dedup_and_excluded_total)
            exc_speech_final = min(len(excluded_speech_items), dedup_and_excluded_total - dup_url_final)
            dup_rec_final = min(
                duplicate_recording_count,
                dedup_and_excluded_total - dup_url_final - exc_speech_final,
            )
            unarchived_other_count = (
                dedup_and_excluded_total - dup_url_final - exc_speech_final - dup_rec_final
            )
            duplicate_url_count = dup_url_final
            duplicate_recording_count = dup_rec_final
            excluded_speech_items = excluded_speech_items[:exc_speech_final]

    if not has_catalog:
        total_feed = max(db_total_episodes, transcribed_count)
        non_english_total = 0
        english_in_scope = total_feed
        unavailable_count = 0
        active_english = total_feed
        dedup_and_excluded_total = 0
        pending_transcription = max(0, total_feed - transcribed_count)

    transcribable_total = transcribed_count + pending_transcription
    is_complete = bool(transcribable_total > 0 and pending_transcription == 0)
    coverage_pct = (100.0 * transcribed_count / transcribable_total) if transcribable_total > 0 else 0.0

    if min_year is not None and max_year is not None:
        year_range_str = f"{min_year}–{max_year}" if min_year != max_year else str(min_year)
    else:
        year_range_str = ""

    return {
        "site_code": clean_code,
        "feed_slug": feed_slug,
        "feed_label": _format_feed_label(site_cfg),
        "has_catalog": has_catalog,
        "total_feed": total_feed,
        "non_english_total": non_english_total,
        "non_english_by_lang": non_english_by_lang,
        "english_in_scope": english_in_scope,
        "unavailable_count": unavailable_count,
        "unavailable_items": unavailable_items,
        "active_english": active_english,
        "dedup_and_excluded_total": dedup_and_excluded_total,
        "duplicate_url_count": duplicate_url_count,
        "duplicate_recording_count": duplicate_recording_count,
        "excluded_speech_count": len(excluded_speech_items),
        "excluded_speech_items": excluded_speech_items,
        "unarchived_other_count": unarchived_other_count,
        "pending_transcription": pending_transcription,
        "transcribed": transcribed_count,
        "transcribable_total": transcribable_total,
        "is_complete": is_complete,
        "coverage_pct": coverage_pct,
        "spoken_turns": spoken_turns,
        "audio_hours": audio_hours,
        "min_year": min_year,
        "max_year": max_year,
        "year_range_str": year_range_str,
    }


def _format_non_english_summary(non_english_by_lang: Dict[str, int]) -> str:
    """Formats a concise per-language summary such as '13 Thai · 59 Sinhalese'."""
    if not non_english_by_lang:
        return "Non-English or translated recordings"
    return " · ".join(f"{cnt:,} {lang}" for lang, cnt in non_english_by_lang.items() if cnt > 0)


def _format_unavailable_summary(unavailable_items: List[Dict[str, str]], max_len: int = 44) -> str:
    """Formats a concise subtitle for host-unavailable episodes."""
    if not unavailable_items:
        return "Unavailable on podcast host"
    if len(unavailable_items) == 1:
        item = unavailable_items[0]
        title = _truncate_text(item.get("title") or item.get("id") or "Unavailable episode", max_len=max_len - 14)
        tag = "HTTP 404" if item.get("reason") == "removed_404" else "no audio link"
        return f"{title} ({tag})"
    removed = sum(1 for i in unavailable_items if i.get("reason") == "removed_404")
    missing = sum(1 for i in unavailable_items if i.get("reason") == "missing_media_url")
    other = len(unavailable_items) - removed - missing
    parts: List[str] = []
    if removed:
        parts.append(f"{removed:,} removed (404)")
    if missing:
        parts.append(f"{missing:,} missing audio link")
    if other:
        parts.append(f"{other:,} download error")
    return " · ".join(parts)


def _build_dedup_bullets(rec: Dict[str, Any], short: bool = False) -> List[str]:
    """Builds concise bullet lines explaining the Duplicates & Excluded Non-Speech bucket."""
    bullets: List[str] = []
    dup_url = int(rec.get("duplicate_url_count") or 0)
    dup_rec = int(rec.get("duplicate_recording_count") or 0)
    exc_speech = int(rec.get("excluded_speech_count") or 0)
    unarch = int(rec.get("unarchived_other_count") or 0)

    if dup_url > 0:
        bullets.append(
            f"• {dup_url:,} duplicate link{'s' if dup_url != 1 else ''} to the same audio"
            if short
            else f"• {dup_url:,} duplicate link{'s' if dup_url != 1 else ''} to the exact same audio"
        )
    if dup_rec > 0:
        bullets.append(
            f"• {dup_rec:,} re-uploaded {'copy' if dup_rec == 1 else 'copies'} of talks"
            if short
            else f"• {dup_rec:,} re-uploaded {'copy' if dup_rec == 1 else 'copies'} of existing recordings"
        )
    if exc_speech > 0:
        bullets.append(
            f"• {exc_speech:,} non-speech / group chanting"
            if short
            else f"• {exc_speech:,} non-speech recording{'s' if exc_speech != 1 else ''} (no spoken words)"
        )
    if unarch > 0:
        bullets.append(
            f"• {unarch:,} not in local audio archive"
            if short
            else f"• {unarch:,} feed {'entry' if unarch == 1 else 'entries'} not in local audio archive"
        )
    return bullets


def _theme_palette(site_cfg: Dict[str, Any]) -> Dict[str, str]:
    """Returns SVG stroke/fill hex colors matching the site's Saffron ('dd') or Sage ('bp') accent."""
    accent = str(site_cfg.get("accent") or "saffron").strip().lower()
    if accent == "sage":
        return {
            "primary": "#10b981",
            "primary_light": "#34d399",
            "pill_bg": "rgba(16,185,129,0.14)",
            "pill_stroke": "rgba(16,185,129,0.45)",
            "final_grad_start": "#102b24",
            "final_grad_end": "#0d1f1e",
        }
    return {
        "primary": "#f59e0b",
        "primary_light": "#fbbf24",
        "pill_bg": "rgba(245,158,11,0.14)",
        "pill_stroke": "rgba(245,158,11,0.45)",
        "final_grad_start": "#112826",
        "final_grad_end": "#0f1c29",
    }


def render_notes_hero_chips_html(rec: Dict[str, Any]) -> str:
    """Renders the 5 summary chips at the top of the Notes view."""
    total_feed = int(rec["total_feed"])
    transcribed = int(rec["transcribed"])
    hours = float(rec["audio_hours"])
    turns = int(rec["spoken_turns"])
    transcribable = int(rec["transcribable_total"])
    pct = float(rec["coverage_pct"])

    if rec["is_complete"]:
        coverage_label = "100% of Transcribable Talks Indexed"
    elif int(rec["pending_transcription"]) > 0 and transcribable > 0:
        coverage_label = f"{transcribed:,} of {transcribable:,} Transcribed ({pct:.1f}%)"
    else:
        coverage_label = "Transcription In Progress"

    feed_label = "Podcast Feed Entries" if rec["has_catalog"] else "Indexed Catalog Episodes"
    chips = [
        f'<span class="about-chip"><span class="chip-icon">📡</span> {total_feed:,} {html.escape(feed_label)}</span>',
        f'<span class="about-chip" id="notes-chip-transcribed"><span class="chip-icon">✓</span> {transcribed:,} Unique Transcribed Talks</span>',
        f'<span class="about-chip" id="notes-chip-hours"><span class="chip-icon">⏱️</span> {hours:,.1f} Audio Hours</span>',
        f'<span class="about-chip" id="notes-chip-segments"><span class="chip-icon">💬</span> {turns:,} Spoken Turns</span>',
        f'<span class="about-chip"><span class="chip-icon">💾</span> {html.escape(coverage_label)}</span>',
    ]
    return "\n              ".join(chips)


def render_reconciliation_svg_desktop(rec: Dict[str, Any], site_cfg: Dict[str, Any]) -> str:
    """Generates the wide-format desktop SVG catalog reconciliation flowchart."""
    pal = _theme_palette(site_cfg)
    font_family = "Plus Jakarta Sans, system-ui, sans-serif"
    feed_title = html.escape(f"{rec['feed_label']} Feed")
    total_feed = int(rec["total_feed"])
    transcribed = int(rec["transcribed"])
    aria_label = html.escape(
        f"Catalog reconciliation diagram from {total_feed:,} feed entries to {transcribed:,} transcribed talks"
    )

    stages: List[Dict[str, Any]] = [
        {
            "title": feed_title,
            "subtitle": "All published episodes on the feed" if rec["has_catalog"] else "Indexed catalog episodes",
            "count": total_feed,
        }
    ]
    branches: List[Optional[Dict[str, Any]]] = []

    if int(rec["non_english_total"]) > 0:
        branches.append(
            {
                "delta": f"-{int(rec['non_english_total']):,}",
                "title": "Non-English Talks Excluded",
                "subtitle": _format_non_english_summary(rec["non_english_by_lang"]),
                "bullets": [],
                "stroke": "rgba(244,63,94,0.34)",
                "pill_bg": "rgba(244,63,94,0.15)",
                "pill_stroke": "rgba(244,63,94,0.4)",
                "pill_text": "#fda4af",
            }
        )
        stages.append(
            {
                "title": "English Talks in Scope",
                "subtitle": "Focused on English-language teachings",
                "count": int(rec["english_in_scope"]),
            }
        )

    if int(rec["unavailable_count"]) > 0:
        branches.append(
            {
                "delta": f"-{int(rec['unavailable_count']):,}",
                "title": "Unavailable on Podcast Host",
                "subtitle": _format_unavailable_summary(rec["unavailable_items"], max_len=48),
                "bullets": [],
                "stroke": "rgba(244,63,94,0.34)",
                "pill_bg": "rgba(244,63,94,0.15)",
                "pill_stroke": "rgba(244,63,94,0.4)",
                "pill_text": "#fda4af",
            }
        )
        stages.append(
            {
                "title": "Active English Feed Entries",
                "subtitle": "Playable listings on the podcast catalog",
                "count": int(rec["active_english"]),
            }
        )

    if int(rec["dedup_and_excluded_total"]) > 0:
        bullets = _build_dedup_bullets(rec, short=False)
        branches.append(
            {
                "delta": f"-{int(rec['dedup_and_excluded_total']):,}",
                "title": "Duplicates &amp; Excluded Non-Speech",
                "subtitle": "",
                "bullets": bullets,
                "stroke": "rgba(245,158,11,0.34)",
                "pill_bg": "rgba(245,158,11,0.16)",
                "pill_stroke": "rgba(245,158,11,0.42)",
                "pill_text": "#fbbf24",
            }
        )

    if int(rec["pending_transcription"]) > 0:
        if int(rec["dedup_and_excluded_total"]) > 0:
            stages.append(
                {
                    "title": "Unique Transcribable Talks",
                    "subtitle": "Distinct English audio queued or transcribed",
                    "count": int(rec["transcribable_total"]),
                }
            )
        branches.append(
            {
                "delta": f"-{int(rec['pending_transcription']):,}",
                "title": "Pending Transcription",
                "subtitle": "Audio synced on disk, queued for Whisper ASR",
                "bullets": [],
                "stroke": "rgba(56,189,248,0.36)",
                "pill_bg": "rgba(56,189,248,0.15)",
                "pill_stroke": "rgba(56,189,248,0.42)",
                "pill_text": "#7dd3fc",
            }
        )

    parts: List[str] = [
        f'<defs>',
        '  <linearGradient id="notesStageGrad" x1="0" y1="0" x2="1" y2="1">',
        '    <stop offset="0%" stop-color="#172238" />',
        '    <stop offset="100%" stop-color="#11192b" />',
        '  </linearGradient>',
        '  <linearGradient id="notesFinalGrad" x1="0" y1="0" x2="1" y2="1">',
        f'    <stop offset="0%" stop-color="{pal["final_grad_start"]}" />',
        f'    <stop offset="100%" stop-color="{pal["final_grad_end"]}" />',
        '  </linearGradient>',
        '  <linearGradient id="notesBranchGrad" x1="0" y1="0" x2="1" y2="1">',
        '    <stop offset="0%" stop-color="#161f33" />',
        '    <stop offset="100%" stop-color="#111827" />',
        '  </linearGradient>',
        '</defs>',
    ]

    y = 18
    stage_h = 72
    gap_base = 60

    for idx, stage in enumerate(stages):
        parts.append(
            f'<rect x="20" y="{y}" width="452" height="{stage_h}" rx="12" fill="url(#notesStageGrad)" '
            f'stroke="rgba(148,163,184,0.28)" stroke-width="1.2" />'
        )
        parts.append(
            f'<text x="40" y="{y + 26}" fill="#f8fafc" font-size="14.5" font-weight="700" '
            f'font-family="{font_family}">{stage["title"]}</text>'
        )
        parts.append(
            f'<text x="40" y="{y + 48}" fill="#94a3b8" font-size="12" '
            f'font-family="{font_family}">{html.escape(stage["subtitle"])}</text>'
        )
        parts.append(
            f'<rect x="374" y="{y + 19}" width="82" height="34" rx="17" fill="{pal["pill_bg"]}" '
            f'stroke="{pal["pill_stroke"]}" stroke-width="1.2" />'
        )
        parts.append(
            f'<text x="415" y="{y + 36}" text-anchor="middle" dominant-baseline="central" fill="{pal["primary_light"]}" '
            f'font-size="14.5" font-weight="800" font-family="{font_family}" '
            f'style="font-variant-numeric: tabular-nums;">{stage["count"]:,}</text>'
        )

        # Connector to next stage (or final stage)
        branch = branches[idx] if idx < len(branches) else None
        is_last_stage = idx == len(stages) - 1
        bullets = branch["bullets"] if branch else []
        extra_gap = max(0, (len(bullets) - 1) * 16) if bullets else 0
        # If multiple bullets exist, ensure enough room before final box
        step_gap = gap_base + (28 if bullets else 0) + extra_gap
        conn_top = y + stage_h
        next_y = conn_top + step_gap
        arrow_tip = next_y - 1
        arrow_base = arrow_tip - 8

        parts.append(
            f'<line x1="246" y1="{conn_top}" x2="246" y2="{arrow_base}" stroke="{pal["primary"]}" stroke-width="2" />'
        )
        parts.append(
            f'<polygon points="240,{arrow_base - 1} 252,{arrow_base - 1} 246,{arrow_tip}" fill="{pal["primary"]}" />'
        )

        if branch is not None:
            cy = conn_top + step_gap // 2
            parts.append(
                f'<line x1="246" y1="{cy}" x2="516" y2="{cy}" stroke="rgba(148,163,184,0.55)" '
                f'stroke-width="1.5" stroke-dasharray="4 3" />'
            )
            parts.append(f'<polygon points="514,{cy - 4.5} 523,{cy} 514,{cy + 4.5}" fill="#94a3b8" />')
            parts.append(f'<circle cx="246" cy="{cy}" r="3.5" fill="{pal["primary"]}" />')

            if bullets:
                box_h = 54 + len(bullets) * 20
                box_y = max(18, cy - box_h // 2)
                if is_last_stage:
                    # Align nicely across final transition without clipping bottom
                    box_y = max(conn_top - 24, cy - box_h // 2)
                delta_w = max(46, 16 + len(branch["delta"]) * 8)
                title_x = 538 + delta_w + 10
                parts.append(
                    f'<rect x="524" y="{box_y}" width="356" height="{box_h}" rx="10" fill="url(#notesBranchGrad)" '
                    f'stroke="{branch["stroke"]}" stroke-width="1.1" />'
                )
                parts.append(
                    f'<rect x="538" y="{box_y + 12}" width="{delta_w}" height="26" rx="6" fill="{branch["pill_bg"]}" '
                    f'stroke="{branch["pill_stroke"]}" stroke-width="1" />'
                )
                parts.append(
                    f'<text x="{538 + delta_w / 2:.1f}" y="{box_y + 25}" text-anchor="middle" dominant-baseline="central" '
                    f'fill="{branch["pill_text"]}" font-size="12" font-weight="700" font-family="{font_family}" '
                    f'style="font-variant-numeric: tabular-nums;">{branch["delta"]}</text>'
                )
                parts.append(
                    f'<text x="{title_x}" y="{box_y + 25}" dominant-baseline="central" fill="#f8fafc" '
                    f'font-size="12.5" font-weight="600" font-family="{font_family}">{branch["title"]}</text>'
                )
                for b_idx, bullet in enumerate(bullets):
                    parts.append(
                        f'<text x="540" y="{box_y + 56 + b_idx * 20}" fill="#cbd5e1" font-size="11.5" '
                        f'font-family="{font_family}">{html.escape(bullet)}</text>'
                    )
            else:
                box_h = 56
                box_y = cy - box_h // 2
                delta_w = max(46, 16 + len(branch["delta"]) * 8)
                title_x = 538 + delta_w + 12
                parts.append(
                    f'<rect x="524" y="{box_y}" width="356" height="{box_h}" rx="10" fill="url(#notesBranchGrad)" '
                    f'stroke="{branch["stroke"]}" stroke-width="1.1" />'
                )
                parts.append(
                    f'<rect x="538" y="{box_y + 15}" width="{delta_w}" height="26" rx="6" fill="{branch["pill_bg"]}" '
                    f'stroke="{branch["pill_stroke"]}" stroke-width="1" />'
                )
                parts.append(
                    f'<text x="{538 + delta_w / 2:.1f}" y="{box_y + 28}" text-anchor="middle" dominant-baseline="central" '
                    f'fill="{branch["pill_text"]}" font-size="12" font-weight="700" font-family="{font_family}" '
                    f'style="font-variant-numeric: tabular-nums;">{branch["delta"]}</text>'
                )
                parts.append(
                    f'<text x="{title_x}" y="{box_y + 22}" fill="#f8fafc" font-size="12.5" font-weight="600" '
                    f'font-family="{font_family}">{branch["title"]}</text>'
                )
                parts.append(
                    f'<text x="{title_x}" y="{box_y + 41}" fill="#94a3b8" font-size="11.2" '
                    f'font-family="{font_family}">{html.escape(branch["subtitle"])}</text>'
                )

        y = next_y

    # Final stage box
    final_h = 106
    yr_part = f" ({rec['year_range_str']})" if rec["year_range_str"] else ""
    if rec["is_complete"]:
        final_title = "Complete Transcribed Library"
        final_sub = f"100% of transcribable talks indexed{yr_part}"
        final_stroke = "#10b981"
        final_text = "#34d399"
        final_pill_bg = "rgba(16,185,129,0.2)"
        final_strip_bg = "rgba(16,185,129,0.1)"
        final_strip_stroke = "rgba(16,185,129,0.3)"
    else:
        final_title = "Transcribed Library (In Progress)"
        final_sub = (
            f"{transcribed:,} of {int(rec['transcribable_total']):,} transcribable "
            f"({float(rec['coverage_pct']):.1f}%){yr_part}"
        )
        final_stroke = pal["primary"]
        final_text = pal["primary_light"]
        final_pill_bg = pal["pill_bg"]
        final_strip_bg = "rgba(16,185,129,0.1)" if pal["primary"] == "#10b981" else "rgba(245,158,11,0.1)"
        final_strip_stroke = "rgba(16,185,129,0.3)" if pal["primary"] == "#10b981" else "rgba(245,158,11,0.3)"

    parts.append(
        f'<rect x="20" y="{y}" width="452" height="{final_h}" rx="14" fill="url(#notesFinalGrad)" '
        f'stroke="{final_stroke}" stroke-width="1.6" />'
    )
    parts.append(
        f'<text x="40" y="{y + 27}" fill="#f8fafc" font-size="15" font-weight="700" '
        f'font-family="{font_family}">{html.escape(final_title)}</text>'
    )
    parts.append(
        f'<text x="40" y="{y + 48}" fill="#cbd5e1" font-size="12" '
        f'font-family="{font_family}">{html.escape(final_sub)}</text>'
    )
    parts.append(
        f'<rect x="374" y="{y + 15}" width="82" height="34" rx="17" fill="{final_pill_bg}" '
        f'stroke="{final_stroke}" stroke-width="1.3" />'
    )
    parts.append(
        f'<text id="notes-svg-transcribed" class="notes-svg-transcribed-val" x="415" y="{y + 32}" '
        f'text-anchor="middle" dominant-baseline="central" fill="{final_text}" font-size="15" font-weight="800" '
        f'font-family="{font_family}" style="font-variant-numeric: tabular-nums;">{transcribed:,}</text>'
    )
    parts.append(
        f'<rect x="40" y="{y + 63}" width="416" height="29" rx="8" fill="{final_strip_bg}" '
        f'stroke="{final_strip_stroke}" stroke-width="1" />'
    )
    strip_text = (
        f"{int(rec['spoken_turns']):,} Spoken Turns · Word-Synced Playback · {float(rec['audio_hours']):,.1f} hrs"
    )
    parts.append(
        f'<text x="248" y="{y + 77.5}" text-anchor="middle" dominant-baseline="central" fill="{final_text}" '
        f'font-size="12" font-weight="700" font-family="{font_family}">{html.escape(strip_text)}</text>'
    )

    total_height = y + final_h + 18
    body = "\n                  ".join(parts)
    return (
        f'<svg class="notes-diagram-svg notes-diagram-svg--desktop" viewBox="0 0 900 {total_height}" '
        f'role="img" aria-label="{aria_label}" xmlns="http://www.w3.org/2000/svg">\n'
        f'                  {body}\n'
        f'                </svg>'
    )


def render_reconciliation_svg_mobile(rec: Dict[str, Any], site_cfg: Dict[str, Any]) -> str:
    """Generates the vertical mobile SVG catalog reconciliation flowchart."""
    pal = _theme_palette(site_cfg)
    font_family = "Plus Jakarta Sans, system-ui, sans-serif"
    feed_title = html.escape(f"{rec['feed_label']} Feed")
    total_feed = int(rec["total_feed"])
    transcribed = int(rec["transcribed"])
    aria_label = html.escape(
        f"Catalog reconciliation diagram from {total_feed:,} feed entries to {transcribed:,} transcribed talks"
    )

    stages: List[Dict[str, Any]] = [
        {
            "title": feed_title,
            "subtitle": "All published episodes on the feed" if rec["has_catalog"] else "Indexed catalog episodes",
            "count": total_feed,
        }
    ]
    branches: List[Optional[Dict[str, Any]]] = []

    if int(rec["non_english_total"]) > 0:
        branches.append(
            {
                "delta": f"-{int(rec['non_english_total']):,}",
                "title": "Non-English Talks Excluded",
                "subtitle": _truncate_text(_format_non_english_summary(rec["non_english_by_lang"]), max_len=36),
                "bullets": [],
                "stroke": "rgba(244,63,94,0.34)",
                "pill_bg": "rgba(244,63,94,0.15)",
                "pill_stroke": "rgba(244,63,94,0.4)",
                "pill_text": "#fda4af",
            }
        )
        stages.append(
            {
                "title": "English Talks in Scope",
                "subtitle": "Focused on English-language teachings",
                "count": int(rec["english_in_scope"]),
            }
        )

    if int(rec["unavailable_count"]) > 0:
        branches.append(
            {
                "delta": f"-{int(rec['unavailable_count']):,}",
                "title": "Unavailable on Podcast Host",
                "subtitle": _format_unavailable_summary(rec["unavailable_items"], max_len=36),
                "bullets": [],
                "stroke": "rgba(244,63,94,0.34)",
                "pill_bg": "rgba(244,63,94,0.15)",
                "pill_stroke": "rgba(244,63,94,0.4)",
                "pill_text": "#fda4af",
            }
        )
        stages.append(
            {
                "title": "Active English Feed Entries",
                "subtitle": "Playable listings on the podcast catalog",
                "count": int(rec["active_english"]),
            }
        )

    if int(rec["dedup_and_excluded_total"]) > 0:
        bullets = _build_dedup_bullets(rec, short=True)
        branches.append(
            {
                "delta": f"-{int(rec['dedup_and_excluded_total']):,}",
                "title": "Duplicates &amp; Excluded Non-Speech",
                "subtitle": "",
                "bullets": bullets,
                "stroke": "rgba(245,158,11,0.34)",
                "pill_bg": "rgba(245,158,11,0.16)",
                "pill_stroke": "rgba(245,158,11,0.42)",
                "pill_text": "#fbbf24",
            }
        )

    if int(rec["pending_transcription"]) > 0:
        if int(rec["dedup_and_excluded_total"]) > 0:
            stages.append(
                {
                    "title": "Unique Transcribable Talks",
                    "subtitle": "Distinct English audio queued or transcribed",
                    "count": int(rec["transcribable_total"]),
                }
            )
        branches.append(
            {
                "delta": f"-{int(rec['pending_transcription']):,}",
                "title": "Pending Transcription",
                "subtitle": "Synced on disk, queued for Whisper ASR",
                "bullets": [],
                "stroke": "rgba(56,189,248,0.36)",
                "pill_bg": "rgba(56,189,248,0.15)",
                "pill_stroke": "rgba(56,189,248,0.42)",
                "pill_text": "#7dd3fc",
            }
        )

    parts: List[str] = [
        '<defs>',
        '  <linearGradient id="notesStageGradMobile" x1="0" y1="0" x2="1" y2="1">',
        '    <stop offset="0%" stop-color="#172238" />',
        '    <stop offset="100%" stop-color="#11192b" />',
        '  </linearGradient>',
        '  <linearGradient id="notesFinalGradMobile" x1="0" y1="0" x2="1" y2="1">',
        f'    <stop offset="0%" stop-color="{pal["final_grad_start"]}" />',
        f'    <stop offset="100%" stop-color="{pal["final_grad_end"]}" />',
        '  </linearGradient>',
        '  <linearGradient id="notesBranchGradMobile" x1="0" y1="0" x2="1" y2="1">',
        '    <stop offset="0%" stop-color="#161f33" />',
        '    <stop offset="100%" stop-color="#111827" />',
        '  </linearGradient>',
        '</defs>',
    ]

    y = 12
    stage_h = 68

    for idx, stage in enumerate(stages):
        parts.append(
            f'<rect x="8" y="{y}" width="344" height="{stage_h}" rx="12" fill="url(#notesStageGradMobile)" '
            f'stroke="rgba(148,163,184,0.28)" stroke-width="1.2" />'
        )
        parts.append(
            f'<text x="22" y="{y + 25}" fill="#f8fafc" font-size="14" font-weight="700" '
            f'font-family="{font_family}">{stage["title"]}</text>'
        )
        parts.append(
            f'<text x="22" y="{y + 46}" fill="#94a3b8" font-size="11.5" '
            f'font-family="{font_family}">{html.escape(stage["subtitle"])}</text>'
        )
        parts.append(
            f'<rect x="268" y="{y + 17}" width="72" height="30" rx="15" fill="{pal["pill_bg"]}" '
            f'stroke="{pal["pill_stroke"]}" stroke-width="1.2" />'
        )
        parts.append(
            f'<text x="304" y="{y + 32}" text-anchor="middle" dominant-baseline="central" fill="{pal["primary_light"]}" '
            f'font-size="14" font-weight="800" font-family="{font_family}" '
            f'style="font-variant-numeric: tabular-nums;">{stage["count"]:,}</text>'
        )

        y += stage_h
        branch = branches[idx] if idx < len(branches) else None
        if branch is not None:
            parts.append(
                f'<line x1="180" y1="{y}" x2="180" y2="{y + 19}" stroke="{pal["primary"]}" stroke-width="2" />'
            )
            parts.append(
                f'<polygon points="175,{y + 17} 185,{y + 17} 180,{y + 25}" fill="{pal["primary"]}" />'
            )
            box_y = y + 26
            bullets = branch["bullets"]
            delta_w = max(42, 14 + len(branch["delta"]) * 7)
            title_x = 32 + delta_w + 10
            if bullets:
                box_h = 56 + len(bullets) * 20
                parts.append(
                    f'<rect x="20" y="{box_y}" width="320" height="{box_h}" rx="10" fill="url(#notesBranchGradMobile)" '
                    f'stroke="{branch["stroke"]}" stroke-width="1.1" />'
                )
                parts.append(
                    f'<rect x="32" y="{box_y + 12}" width="{delta_w}" height="24" rx="6" fill="{branch["pill_bg"]}" '
                    f'stroke="{branch["pill_stroke"]}" stroke-width="1" />'
                )
                parts.append(
                    f'<text x="{32 + delta_w / 2:.1f}" y="{box_y + 24}" text-anchor="middle" dominant-baseline="central" '
                    f'fill="{branch["pill_text"]}" font-size="12" font-weight="700" font-family="{font_family}" '
                    f'style="font-variant-numeric: tabular-nums;">{branch["delta"]}</text>'
                )
                parts.append(
                    f'<text x="{title_x}" y="{box_y + 24}" dominant-baseline="central" fill="#f8fafc" '
                    f'font-size="12" font-weight="600" font-family="{font_family}">{branch["title"]}</text>'
                )
                for b_idx, bullet in enumerate(bullets):
                    parts.append(
                        f'<text x="32" y="{box_y + 56 + b_idx * 20}" fill="#cbd5e1" font-size="11.2" '
                        f'font-family="{font_family}">{html.escape(bullet)}</text>'
                    )
            else:
                box_h = 58
                parts.append(
                    f'<rect x="20" y="{box_y}" width="320" height="{box_h}" rx="10" fill="url(#notesBranchGradMobile)" '
                    f'stroke="{branch["stroke"]}" stroke-width="1.1" />'
                )
                parts.append(
                    f'<rect x="32" y="{box_y + 16}" width="{delta_w}" height="24" rx="6" fill="{branch["pill_bg"]}" '
                    f'stroke="{branch["pill_stroke"]}" stroke-width="1" />'
                )
                parts.append(
                    f'<text x="{32 + delta_w / 2:.1f}" y="{box_y + 28}" text-anchor="middle" dominant-baseline="central" '
                    f'fill="{branch["pill_text"]}" font-size="12" font-weight="700" font-family="{font_family}" '
                    f'style="font-variant-numeric: tabular-nums;">{branch["delta"]}</text>'
                )
                parts.append(
                    f'<text x="{title_x}" y="{box_y + 23}" fill="#f8fafc" font-size="12" font-weight="600" '
                    f'font-family="{font_family}">{branch["title"]}</text>'
                )
                parts.append(
                    f'<text x="{title_x}" y="{box_y + 42}" fill="#94a3b8" font-size="11" '
                    f'font-family="{font_family}">{html.escape(branch["subtitle"])}</text>'
                )
            y = box_y + box_h

        parts.append(
            f'<line x1="180" y1="{y}" x2="180" y2="{y + 19}" stroke="{pal["primary"]}" stroke-width="2" />'
        )
        parts.append(
            f'<polygon points="175,{y + 17} 185,{y + 17} 180,{y + 25}" fill="{pal["primary"]}" />'
        )
        y += 26

    final_h = 148
    yr_part = f" ({rec['year_range_str']})" if rec["year_range_str"] else ""
    if rec["is_complete"]:
        final_title = "Complete Transcribed Library"
        final_sub = f"100% of transcribable talks{yr_part}"
        final_stroke = "#10b981"
        final_text = "#34d399"
        final_pill_bg = "rgba(16,185,129,0.2)"
        final_strip_bg = "rgba(16,185,129,0.1)"
        final_strip_stroke = "rgba(16,185,129,0.3)"
    else:
        final_title = "Transcribed Library (In Progress)"
        final_sub = f"{transcribed:,} of {int(rec['transcribable_total']):,} ({float(rec['coverage_pct']):.1f}%){yr_part}"
        final_stroke = pal["primary"]
        final_text = pal["primary_light"]
        final_pill_bg = pal["pill_bg"]
        final_strip_bg = "rgba(16,185,129,0.1)" if pal["primary"] == "#10b981" else "rgba(245,158,11,0.1)"
        final_strip_stroke = "rgba(16,185,129,0.3)" if pal["primary"] == "#10b981" else "rgba(245,158,11,0.3)"

    parts.append(
        f'<rect x="8" y="{y}" width="344" height="{final_h}" rx="14" fill="url(#notesFinalGradMobile)" '
        f'stroke="{final_stroke}" stroke-width="1.6" />'
    )
    parts.append(
        f'<text x="22" y="{y + 27}" fill="#f8fafc" font-size="14" font-weight="700" '
        f'font-family="{font_family}">{html.escape(final_title)}</text>'
    )
    parts.append(
        f'<text x="22" y="{y + 48}" fill="#cbd5e1" font-size="11.5" '
        f'font-family="{font_family}">{html.escape(final_sub)}</text>'
    )
    parts.append(
        f'<rect x="268" y="{y + 14}" width="72" height="30" rx="15" fill="{final_pill_bg}" '
        f'stroke="{final_stroke}" stroke-width="1.3" />'
    )
    parts.append(
        f'<text class="notes-svg-transcribed-val" x="304" y="{y + 29}" text-anchor="middle" '
        f'dominant-baseline="central" fill="{final_text}" font-size="14.5" font-weight="800" '
        f'font-family="{font_family}" style="font-variant-numeric: tabular-nums;">{transcribed:,}</text>'
    )
    parts.append(
        f'<rect x="20" y="{y + 66}" width="320" height="66" rx="8" fill="{final_strip_bg}" '
        f'stroke="{final_strip_stroke}" stroke-width="1" />'
    )
    parts.append(
        f'<text x="180" y="{y + 88}" text-anchor="middle" dominant-baseline="central" fill="{final_text}" '
        f'font-size="12" font-weight="700" font-family="{font_family}">{int(rec["spoken_turns"]):,} Spoken Turns</text>'
    )
    parts.append(
        f'<text x="180" y="{y + 112}" text-anchor="middle" dominant-baseline="central" fill="{final_text}" '
        f'font-size="12" font-weight="700" font-family="{font_family}">Word-Synced Playback · {float(rec["audio_hours"]):,.1f} hrs</text>'
    )

    total_height = y + final_h + 14
    body = "\n                  ".join(parts)
    return (
        f'<svg class="notes-diagram-svg notes-diagram-svg--mobile" viewBox="0 0 360 {total_height}" '
        f'role="img" aria-label="{aria_label}" xmlns="http://www.w3.org/2000/svg">\n'
        f'                  {body}\n'
        f'                </svg>'
    )


def render_notes_catalog_section_html(rec: Dict[str, Any], site_cfg: Dict[str, Any]) -> str:
    """Renders the complete Notes Catalog Reconciliation section (heading, prose, SVGs, table)."""
    total_feed = int(rec["total_feed"])
    transcribed = int(rec["transcribed"])
    transcribable = int(rec["transcribable_total"])
    pending = int(rec["pending_transcription"])
    feed_label = html.escape(str(rec["feed_label"]))
    yr_span = f", spanning {html.escape(rec['year_range_str'])}" if rec["year_range_str"] else ""

    if rec["has_catalog"]:
        heading = f"Why There Are {transcribed:,} Transcribed Talks Out of {total_feed:,} Podcast Entries"
        subtitle = "How the full podcast history reconciles down to every unique transcribable English talk"
    else:
        heading = f"Catalog Overview ({transcribed:,} Transcribed Talks)"
        subtitle = "Summary of indexed and transcribed episodes in this archive"

    if rec["is_complete"]:
        lead_prose = (
            f"Every transcribable English talk preserved in the local audio archive "
            f"(<strong>{transcribed:,} out of {transcribable:,} talks</strong>{yr_span}) has been transcribed. "
            f"The difference between the <strong>{total_feed:,}</strong> total entries on the {feed_label} feed "
            f"and the <strong>{transcribed:,}</strong> searchable talks comes from non-English recordings, "
            f"unavailable host entries, duplicate podcast posts, and excluded non-speech tracks:"
        )
    elif pending > 0:
        lead_prose = (
            f"So far, <strong>{transcribed:,}</strong> out of <strong>{transcribable:,}</strong> "
            f"transcribable English talks in the local archive{yr_span} have been transcribed "
            f"(<strong>{float(rec['coverage_pct']):.1f}%</strong> complete, with <strong>{pending:,}</strong> queued). "
            f"Here is how the <strong>{total_feed:,}</strong> total entries on the {feed_label} feed reconcile:"
        )
    else:
        lead_prose = (
            f"This archive indexes <strong>{total_feed:,}</strong> podcast entries{yr_span}. "
            f"Transcription is currently in progress (<strong>{transcribed:,}</strong> transcribed so far):"
        )

    desktop_svg = render_reconciliation_svg_desktop(rec, site_cfg)
    mobile_svg = render_reconciliation_svg_mobile(rec, site_cfg)

    rows: List[Tuple[str, str, str, Optional[str]]] = [
        (
            "Transcribed Talks",
            f"{transcribed:,}",
            "Every unique transcribable English audio recording transcribed in the library—each with indexed spoken turns and word-by-word playback highlighting.",
            'id="notes-tbl-transcribed"',
        )
    ]
    if pending > 0:
        rows.append(
            (
                "Pending Transcription",
                f"{pending:,}",
                "Unique English talks synced to the local audio archive and queued for Whisper ASR transcription and speaker diarization.",
                None,
            )
        )
    dup_url = int(rec["duplicate_url_count"])
    if dup_url > 0:
        rows.append(
            (
                "Duplicate Podcast Links",
                f"{dup_url:,}",
                "Talks re-posted on Podbean pointing to the exact same audio URL as another feed listing. Each unique recording is transcribed once.",
                None,
            )
        )
    dup_rec = int(rec["duplicate_recording_count"])
    if dup_rec > 0:
        rows.append(
            (
                "Re-Uploaded / Duplicate Recordings",
                f"{dup_rec:,}",
                "Identical talks uploaded more than once as separate catalog entries mapping to the same recording.",
                None,
            )
        )
    exc_items = rec["excluded_speech_items"]
    if exc_items:
        titles_preview = ", ".join(
            f"<em>{html.escape(_truncate_text(item['title'], 56))}</em>" for item in exc_items[:3]
        )
        suffix = f" (and {len(exc_items) - 3:,} more)" if len(exc_items) > 3 else ""
        rows.append(
            (
                "Excluded Non-Speech Tracks",
                f"{len(exc_items):,}",
                f"Recordings where automated speech detection found no spoken segments (such as unison chanting): {titles_preview}{suffix}.",
                None,
            )
        )
    unarch = int(rec["unarchived_other_count"])
    if unarch > 0:
        rows.append(
            (
                "Other Unarchived Feed Entries",
                f"{unarch:,}",
                "Feed listings not present as separate files in the local audio archive (such as historical missing tracks or already-synced alternate links).",
                None,
            )
        )
    unavail = rec["unavailable_items"]
    if unavail:
        titles_preview = ", ".join(
            f"<em>{html.escape(_truncate_text(item['title'], 56))}</em>" for item in unavail[:3]
        )
        suffix = f" (and {len(unavail) - 3:,} more)" if len(unavail) > 3 else ""
        rows.append(
            (
                "Unavailable on Podcast Host",
                f"{len(unavail):,}",
                f"Episodes with no valid CDN audio stream (HTTP 404 removed from host or missing audio URL): {titles_preview}{suffix}.",
                None,
            )
        )
    non_eng_total = int(rec["non_english_total"])
    if non_eng_total > 0:
        lang_desc = html.escape(_format_non_english_summary(rec["non_english_by_lang"]))
        rows.append(
            (
                "Non-English Recordings",
                f"{non_eng_total:,}",
                f"Excluded from the English archive ({lang_desc}) so full-text search and Pali definitions stay focused and accurate.",
                None,
            )
        )

    tr_lines: List[str] = []
    for label, count_str, desc_html, count_id_attr in rows:
        id_part = f" {count_id_attr}" if count_id_attr else ""
        tr_lines.append(
            "                    <tr>\n"
            f"                      <td><strong>{html.escape(label)}</strong></td>\n"
            f"                      <td class=\"notes-count-cell\"{id_part}>{count_str}</td>\n"
            f"                      <td>{desc_html}</td>\n"
            "                    </tr>"
        )
    tbody_html = "\n".join(tr_lines)

    return (
        f'<div class="about-section-header">\n'
        f'              <span class="about-section-icon">🗂️</span>\n'
        f'              <div>\n'
        f'                <h3 class="about-section-title">{html.escape(heading)}</h3>\n'
        f'                <p class="about-section-subtitle">{html.escape(subtitle)}</p>\n'
        f'              </div>\n'
        f'            </div>\n'
        f'            <div class="about-card about-prose-card">\n'
        f'              <p>\n'
        f'                {lead_prose}\n'
        f'              </p>\n'
        f'              <div class="notes-diagram-card">\n'
        f'                {desktop_svg}\n'
        f'                {mobile_svg}\n'
        f'              </div>\n'
        f'              <div class="notes-table-wrap">\n'
        f'                <table class="notes-table">\n'
        f'                  <thead>\n'
        f'                    <tr>\n'
        f'                      <th>Category</th>\n'
        f'                      <th>Count</th>\n'
        f'                      <th>Details</th>\n'
        f'                    </tr>\n'
        f'                  </thead>\n'
        f'                  <tbody>\n'
        f'{tbody_html}\n'
        f'                  </tbody>\n'
        f'                </table>\n'
        f'              </div>\n'
        f'            </div>'
    )


def render_about_archive_context(rec: Dict[str, Any], site_cfg: Dict[str, Any]) -> Dict[str, str]:
    """Produces per-archive text and HTML snippets for index.html placeholders."""
    title = str(site_cfg.get("title") or "Deeper Dhamma")
    domain = str(site_cfg.get("domain") or "deeperdhamma.com")
    podbean_url = str(site_cfg.get("podbean_base_url") or "https://deeperdhamma.podbean.com").rstrip("/") + "/"
    feed_label = str(rec["feed_label"])
    transcribed = int(rec["transcribed"])
    pending = int(rec["pending_transcription"])
    total_feed = int(rec["total_feed"])
    min_year = rec.get("min_year")
    era_start = str(min_year) if min_year else "1994"
    yr_span = f" ({html.escape(rec['year_range_str'])})" if rec["year_range_str"] else ""

    if transcribed > 0 and pending > 0:
        about_talks_chip = f"{transcribed:,} Transcribed Talks ({pending:,} Pending)"
    elif transcribed > 0:
        about_talks_chip = f"{transcribed:,} English Monastic Talks"
    elif total_feed > 0:
        about_talks_chip = f"{total_feed:,} Cataloged Talks (Transcription Pending)"
    else:
        about_talks_chip = f"{title} Audio Archive"

    if transcribed > 0:
        search_empty_heading = f"Search {transcribed:,} English Theravada Teachings"
    else:
        search_empty_heading = f"{title} — Transcription In Progress"

    if rec["site_code"] == "bp":
        heritage_feed_name = "BSWA Podcast"
        feed_card_title = "BSWA Podcast"
        feed_card_desc = "Official Podbean audio host for Friday night talks, meditations &amp; Q&amp;As"
        og_description = (
            f"Independent community study tool and unofficial BSWA Podcast archive "
            f"(not affiliated with or endorsed by the BSWA). Search transcripts with sub-second word "
            f"synchronization across {transcribed:,} transcribed talks and compare 2,482 canonical Pali terms."
        )
    else:
        heritage_feed_name = "Deeper Dhamma"
        feed_card_title = "BSWA Deeper Dhamma Podcast"
        feed_card_desc = "Official Podbean audio host for BSWA historical retreats and talks"
        og_description = (
            f"Independent community study tool and unofficial BSWA audio archive "
            f"(not affiliated with or endorsed by the BSWA). Search transcripts with sub-second word "
            f"synchronization, stream {transcribed:,} English monastic talks from Podbean, and compare 2,482 canonical Pali terms."
        )

    if rec["is_complete"]:
        curated_prose = (
            f"<strong>Curated English Archive:</strong> The {html.escape(title)} library indexes and transcribes "
            f"<strong>{transcribed:,} unique English-language monastic talks</strong>{yr_span}. "
            f"Non-English translations, untranscribable non-speech recordings, duplicate Podbean feed re-uploads, "
            f"and defunct CDN links have been excluded so search indexes, transcripts, and word alignments stay "
            f"focused on unique transcribable English oral Dhamma teachings."
        )
    else:
        curated_prose = (
            f"<strong>Curated English Archive:</strong> The {html.escape(title)} library indexes "
            f"<strong>{int(rec['transcribable_total']):,} transcribable English-language talks</strong>{yr_span} "
            f"(out of {total_feed:,} feed entries), with <strong>{transcribed:,}</strong> transcribed so far and "
            f"<strong>{pending:,}</strong> queued. Non-English recordings, duplicate Podbean links, and defunct CDN "
            f"entries are reconciled automatically."
        )

    about_feed_card = (
        f'<a href="{html.escape(podbean_url, quote=True)}" target="_blank" rel="noopener noreferrer" class="dana-link-card">\n'
        f'                    <span class="dana-link-icon">🎙️</span>\n'
        f'                    <div>\n'
        f'                      <strong>{html.escape(feed_card_title)}</strong>\n'
        f'                      <span>{feed_card_desc} &rarr;</span>\n'
        f'                    </div>\n'
        f'                  </a>'
    )

    notes_desc = (
        f"A plain-language guide to how this unofficial study archive of the {feed_label} "
        f"collection is organized, deduplicated, transcribed, and prepared for study."
    )

    return {
        "og_description_text": html.escape(og_description, quote=True),
        "search_empty_heading_text": html.escape(search_empty_heading),
        "about_talks_pending_flag": "1" if pending > 0 else "0",
        "about_talks_chip_text": html.escape(about_talks_chip),
        "about_era_chip_text": html.escape(f"{era_start} – Present Audio Heritage"),
        "about_disclaimer_brand_html": f"<strong>{html.escape(title)}</strong> (<code>{html.escape(domain)}</code>)",
        "about_heritage_feed_name": html.escape(heritage_feed_name),
        "about_curated_prose_html": curated_prose,
        "about_feed_card_html": about_feed_card,
        "notes_section_desc": html.escape(notes_desc),
        "notes_hero_chips_html": render_notes_hero_chips_html(rec),
        "notes_catalog_section_html": render_notes_catalog_section_html(rec, site_cfg),
    }
