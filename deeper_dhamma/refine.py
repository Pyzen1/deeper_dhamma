"""
Surgical In-Place Archive Refinement Engine (`main.py refine --run`).

Scans already-transcribed episodes in `episode_raw_asr` (stored in `pipeline_state.db`
with `raw_text`, `raw_words`, and per-word `prob`) to detect short suspect word windows
(`<= 26s`), seeks and re-decodes ONLY those flagged audio slices with `large-v3` and
dynamic `search_context()` + scoped/title prompting, splices refined words back into the
pristine baseline, re-runs `TranscriptPostProcessor`, preserves any existing `VBR1` seek
trailer, and stamps ASR provenance in `pipeline_state.db`.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional, Tuple, Union
import zlib

from deeper_dhamma.asr import Transcriber
from deeper_dhamma.audio import load_audio_segment
from deeper_dhamma.config import ARCHIVE_DIR, PIPELINE_DB_PATH, TRANSCRIPTS_DB_PATH
from deeper_dhamma.lexicon import BuddhismLexiconDatabase
from deeper_dhamma.postprocess import (
    TranscriptPostProcessor,
    clean_word_token,
    extract_vbr_trailer,
    pack_words_blob,
    unpack_words_blob_to_segments,
)
from deeper_dhamma.prompt_policy import PromptSteeringPolicy
from deeper_dhamma.span_refine import (
    SpanRefinementPolicy,
    _offset_segment_timestamps,
    _pass2_output_is_valid,
    build_dynamic_span_prompt,
    detect_suspect_word_windows,
    extract_rescued_term_pairs,
    splice_refined_words_into_turn,
)
from deeper_dhamma.storage import TranscriptDatabase, compute_transcript_sha256

logger = logging.getLogger("refine")

SURGICAL_REFINE_VERSION = "surgical_refine|large-v3|v1"

_RESIDUAL_SQL_TERMS: Tuple[str, ...] = (
    "anapanat",
    "shitta",
    "teri gatar",
    "kai-yanusati",
    "kai yanusati",
    "tatargata",
    "dhatargata",
    "dhatagata",
    "pota prada",
    "slekha",
    "satta surya",
    "buddhang",
    "dhammang",
    "sanghang",
    "range retreat",
    "reigns retreat",
    "reins retreat",
)


def _read_only_connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{db_path.resolve().as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def query_target_episodes(
    transcripts_db_path: Union[Path, str] = TRANSCRIPTS_DB_PATH,
    pipeline_db_path: Union[Path, str] = PIPELINE_DB_PATH,
    episode_ids: Optional[List[str]] = None,
    year: Optional[int] = None,
    sutta_only: bool = False,
    residual_only: bool = False,
    limit: Optional[int] = None,
    force: bool = False,
    target_version: str = SURGICAL_REFINE_VERSION,
) -> List[Dict[str, Any]]:
    """
    Queries transcribed episodes matching filters and excludes episodes already stamped
    with `target_version` in `pipeline_state.db` unless `force=True`.
    Strictly read-only so `--dry-run` never mutates SQLite schemas or rows.
    """
    t_path = Path(transcripts_db_path)
    p_path = Path(pipeline_db_path)
    if not t_path.exists():
        return []

    where_clauses = ["is_transcribed = 1"]
    params: List[Any] = []

    if episode_ids:
        placeholders = ", ".join(["?"] * len(episode_ids))
        where_clauses.append(f"id IN ({placeholders})")
        params.extend(episode_ids)
    if year is not None:
        where_clauses.append("year = ?")
        params.append(int(year))
    if sutta_only:
        where_clauses.append(
            "("
            "LOWER(title) LIKE '%sutta%' OR LOWER(title) LIKE '%nikaya%' OR LOWER(title) LIKE '%vinaya%' "
            "OR title GLOB '*[MDSAK][N][0-9]*' OR title GLOB '*[MDSAK][N] [0-9]*'"
            ")"
        )
    if residual_only:
        sub_likes = " OR ".join("LOWER(s.text) LIKE ?" for _ in _RESIDUAL_SQL_TERMS)
        where_clauses.append(
            f"id IN (SELECT DISTINCT s.episode_id FROM speech_segments s WHERE {sub_likes})"
        )
        params.extend(f"%{term}%" for term in _RESIDUAL_SQL_TERMS)

    where_sql = " AND ".join(where_clauses)
    t_conn = _read_only_connect(t_path)
    try:
        rows = [
            dict(r)
            for r in t_conn.execute(
                f"""
                SELECT id, title, date, year, primary_teacher, primary_display,
                       duration_sec, terminology_changelog, transcript_version,
                       transcript_updated_at, content_sha256
                FROM episodes
                WHERE {where_sql}
                ORDER BY date ASC, id ASC;
                """,
                params,
            ).fetchall()
        ]
    finally:
        t_conn.close()

    if not force and p_path.exists() and rows:
        p_conn = _read_only_connect(p_path)
        try:
            cols = {r[1] for r in p_conn.execute("PRAGMA table_info(episode_states);").fetchall()}
            if "asr_pipeline_version" in cols:
                done_uids = {
                    r[0]
                    for r in p_conn.execute(
                        "SELECT episode_uid FROM episode_states WHERE asr_pipeline_version = ?;",
                        (target_version,),
                    ).fetchall()
                }
                rows = [r for r in rows if r["id"] not in done_uids]
        finally:
            p_conn.close()

    if limit is not None and limit > 0:
        rows = rows[: int(limit)]
    return rows


def _load_raw_asr_ro(pipeline_db_path: Path, episode_uid: str) -> Optional[List[Dict[str, Any]]]:
    if not pipeline_db_path.exists():
        return None
    conn = _read_only_connect(pipeline_db_path)
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(episode_raw_asr);").fetchall()}
        if "episode_state_id" in cols:
            row = conn.execute(
                """
                SELECT r.raw_segments_zlib
                FROM episode_raw_asr r
                JOIN episode_states es ON es.id = r.episode_state_id
                WHERE es.episode_uid = ?
                LIMIT 1;
                """,
                (episode_uid,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT raw_segments_zlib FROM episode_raw_asr WHERE episode_uid = ? LIMIT 1;",
                (episode_uid,),
            ).fetchone()
        if not row or not row["raw_segments_zlib"]:
            return None
        return json.loads(zlib.decompress(bytes(row["raw_segments_zlib"])).decode("utf-8"))
    finally:
        conn.close()


def _load_db_segments_ro(transcripts_db_path: Path, episode_id: str) -> List[Dict[str, Any]]:
    conn = _read_only_connect(transcripts_db_path)
    try:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT id, turn_index, start_sec, end_sec, speaker_slug, speaker_display, text "
                "FROM speech_segments WHERE episode_id = ? ORDER BY turn_index ASC;",
                (episode_id,),
            ).fetchall()
        ]
    finally:
        conn.close()


def _load_words_blob_ro(transcripts_db_path: Path, episode_id: str) -> Optional[bytes]:
    conn = _read_only_connect(transcripts_db_path)
    try:
        row = conn.execute(
            "SELECT words_blob FROM episode_words WHERE episode_id = ? LIMIT 1;",
            (episode_id,),
        ).fetchone()
        return bytes(row["words_blob"]) if row and row["words_blob"] else None
    finally:
        conn.close()


def _collect_episode_teachers(transcripts_db_path: Path, episode_id: str, primary_teacher: Optional[str]) -> List[str]:
    slugs: List[str] = []
    if primary_teacher and primary_teacher != "unknown_teacher":
        slugs.append(primary_teacher)
    if transcripts_db_path.exists():
        conn = _read_only_connect(transcripts_db_path)
        try:
            for r in conn.execute(
                "SELECT DISTINCT speaker_slug FROM speech_segments WHERE episode_id = ?;",
                (episode_id,),
            ).fetchall():
                sl = (r["speaker_slug"] or "").strip()
                if sl and sl not in slugs and sl not in ("questioner", "unregistered_speaker", "unknown_teacher"):
                    slugs.append(sl)
        finally:
            conn.close()
    return slugs or ([primary_teacher] if primary_teacher else [])


def _transcribe_window(
    audio_path: Path,
    st_sec: float,
    en_sec: float,
    transcriber: Transcriber,
    prompt: str,
    prompt_policy: PromptSteeringPolicy,
    audio_info: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    waveform_16k, _ = load_audio_segment(
        audio_path,
        start_sec=st_sec,
        end_sec=en_sec,
        target_sr=16000,
        info=audio_info,
    )
    slice_np = waveform_16k.squeeze(0).numpy()
    if len(slice_np) == 0:
        return []
    raw_p2 = transcriber.transcribe(
        slice_np,
        prompt=prompt,
        hotwords=None,
        vad_filter=False,
        word_timestamps=True,
        show_progress=False,
        prompt_policy=prompt_policy,
    )
    return [_offset_segment_timestamps(s, st_sec) for s in raw_p2]


def refine_archive_episodes(
    transcripts_db_path: Union[Path, str] = TRANSCRIPTS_DB_PATH,
    pipeline_db_path: Optional[Union[Path, str]] = None,
    archive_dir: Union[Path, str] = ARCHIVE_DIR,
    episode_ids: Optional[List[str]] = None,
    year: Optional[int] = None,
    sutta_only: bool = False,
    residual_only: bool = False,
    limit: Optional[int] = None,
    dry_run: bool = False,
    force: bool = False,
    model_size: str = "large-v3",
    device: str = "cuda:0",
    policy: Optional[SpanRefinementPolicy] = None,
    progress_callback: Optional[Callable[[int, int, str, int], None]] = None,
    event_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """
    Performs surgical in-place suspect-span refinement across stored archive episodes.
    In `dry_run=True` mode, never loads GPU models and never writes to any SQLite database.
    """
    t_db_path = Path(transcripts_db_path)
    p_db_path = Path(pipeline_db_path) if pipeline_db_path is not None else PIPELINE_DB_PATH
    arch_dir = Path(archive_dir)
    active_policy = policy or SpanRefinementPolicy(enabled=True)
    target_version = f"surgical_refine|{model_size}|v1"

    episodes = query_target_episodes(
        transcripts_db_path=t_db_path,
        pipeline_db_path=p_db_path,
        episode_ids=episode_ids,
        year=year,
        sutta_only=sutta_only,
        residual_only=residual_only,
        limit=limit,
        force=force,
        target_version=target_version,
    )

    lex_db = BuddhismLexiconDatabase()
    postprocessor = TranscriptPostProcessor(lexicon_db_path=lex_db.db_path)

    episodes_scanned = 0
    episodes_with_suspects = 0
    episodes_updated = 0
    episodes_skipped_missing_audio = 0
    total_windows_flagged = 0
    total_windows_replaced = 0
    rejection_reasons: Counter[str] = Counter()
    total_flagged_sec = 0.0
    total_audio_sec = 0.0
    details: List[Dict[str, Any]] = []

    tdb: Optional[TranscriptDatabase] = None
    transcriber: Optional[Transcriber] = None
    persistent_prompt_policy = PromptSteeringPolicy(mode="persistent", enrich_from_title=True)

    t0_all = time.time()
    n_total = len(episodes)

    def _emit_event(
        stage: str,
        *,
        episodes_done: int,
        episode_id: str = "",
        title: str = "",
        ep_win_done: int = 0,
        ep_win_total: int = 0,
        ep_replaced_so_far: int = 0,
    ) -> None:
        if event_callback is None:
            return
        event_callback({
            "stage": stage,
            "dry_run": dry_run,
            "target_version": target_version,
            "episodes_done": episodes_done,
            "episodes_total": n_total,
            "episode_id": episode_id,
            "title": title,
            "ep_win_done": ep_win_done,
            "ep_win_total": ep_win_total,
            "episodes_updated": episodes_updated,
            "total_windows_flagged": total_windows_flagged,
            "total_windows_replaced": total_windows_replaced + ep_replaced_so_far,
        })

    _emit_event("init", episodes_done=0)

    fw_logger = logging.getLogger("faster_whisper")
    prev_fw_level = fw_logger.level
    if not dry_run:
        # Suppress per-window faster-whisper 'Processing audio with duration ...' INFO spam
        fw_logger.setLevel(logging.WARNING)

    try:
        for ep in episodes:
            ep_id = ep["id"]
            ep_title = ep.get("title") or ep_id
            ep_dur = float(ep.get("duration_sec") or 0.0)
            episodes_scanned += 1
            total_audio_sec += ep_dur

            raw_turns = _load_raw_asr_ro(p_db_path, ep_id)
            db_segs = _load_db_segments_ro(t_db_path, ep_id)
            old_blob = _load_words_blob_ro(t_db_path, ep_id)

            if raw_turns and len(raw_turns) == len(db_segs):
                working_turns = [dict(t) for t in raw_turns]
                if not any(t.get("words") or t.get("raw_words") for t in working_turns):
                    unpack_words_blob_to_segments(old_blob, working_turns)
            else:
                working_turns = [
                    {
                        "start": s["start_sec"],
                        "end": s["end_sec"],
                        "speaker": s["speaker_slug"],
                        "speaker_display": s["speaker_display"],
                        "raw_text": s["text"],
                        "text": s["text"],
                    }
                    for s in db_segs
                ]
                unpack_words_blob_to_segments(old_blob, working_turns)

            turn_windows: List[Tuple[int, List[Dict[str, Any]]]] = []
            ep_win_count = 0
            ep_win_sec = 0.0
            for t_idx, turn in enumerate(working_turns):
                wins = detect_suspect_word_windows(
                    turn,
                    policy=active_policy,
                    audio_duration_sec=ep_dur or None,
                )
                if wins:
                    turn_windows.append((t_idx, wins))
                    ep_win_count += len(wins)
                    ep_win_sec += sum(max(0.0, float(w["end"]) - float(w["start"])) for w in wins)

            total_windows_flagged += ep_win_count
            total_flagged_sec += ep_win_sec
            if ep_win_count > 0:
                episodes_with_suspects += 1

            if dry_run:
                if ep_win_count > 0:
                    details.append({
                        "episode_id": ep_id,
                        "title": ep_title,
                        "duration_sec": round(ep_dur, 1),
                        "flagged_windows": ep_win_count,
                        "flagged_sec": round(ep_win_sec, 2),
                    })
                _emit_event(
                    "episode_done",
                    episodes_done=episodes_scanned,
                    episode_id=ep_id,
                    title=ep_title,
                    ep_win_done=ep_win_count,
                    ep_win_total=ep_win_count,
                )
                if progress_callback is not None:
                    progress_callback(episodes_scanned, n_total, ep_id, episodes_updated)
                continue

            # Live execution path
            if tdb is None:
                tdb = TranscriptDatabase(db_path=t_db_path, pipeline_db_path=p_db_path)

            if ep_win_count == 0:
                tdb.pipeline_db.set_asr_provenance(
                    ep_id,
                    target_version,
                    metadata={"flagged_windows": 0, "windows_replaced": 0, "flagged_sec": 0.0},
                )
                _emit_event(
                    "episode_done",
                    episodes_done=episodes_scanned,
                    episode_id=ep_id,
                    title=ep_title,
                    ep_win_done=0,
                    ep_win_total=0,
                )
                if progress_callback is not None:
                    progress_callback(episodes_scanned, n_total, ep_id, episodes_updated)
                continue

            audio_path, err = tdb.resolve_audio_path(ep_id, archive_dir=arch_dir)
            if not audio_path or not audio_path.exists():
                logger.warning(f"[-] Skipping {ep_id}: audio file unavailable ({err})")
                episodes_skipped_missing_audio += 1
                _emit_event(
                    "episode_done",
                    episodes_done=episodes_scanned,
                    episode_id=ep_id,
                    title=ep_title,
                    ep_win_done=0,
                    ep_win_total=ep_win_count,
                )
                if progress_callback is not None:
                    progress_callback(episodes_scanned, n_total, ep_id, episodes_updated)
                continue

            if transcriber is None:
                ct_device = "cuda" if "cuda" in str(device).lower() else "cpu"
                ct_type = "float16" if ct_device == "cuda" else "float32"
                transcriber = Transcriber(
                    model_size=model_size,
                    device=ct_device,
                    compute_type=ct_type,
                    batch_size=1,
                    cpu_threads=8,
                    local_files_only=True,
                    prompt_policy=persistent_prompt_policy,
                )

            # Reuse known episode duration to avoid spawning ffprobe on every suspect window
            audio_info = {"duration": ep_dur} if (ep_dur > 0 and audio_path.suffix.lower() != ".wav") else None
            teacher_slugs = _collect_episode_teachers(t_db_path, ep_id, ep.get("primary_teacher"))
            ep_replaced = 0
            ep_rejection_reasons: Counter[str] = Counter()
            ep_win_done = 0
            ep_win_total_live = ep_win_count
            rescued_pairs: List[Tuple[str, str]] = []
            updated_turn_indices = set()

            _emit_event(
                "episode_start",
                episodes_done=episodes_scanned - 1,
                episode_id=ep_id,
                title=ep_title,
                ep_win_done=0,
                ep_win_total=ep_win_total_live,
            )

            for t_idx, wins in turn_windows:
                turn = working_turns[t_idx]
                replacements_for_turn: Dict[int, List[Dict[str, Any]]] = {}
                for w_idx, win in enumerate(wins):
                    span_prompt = build_dynamic_span_prompt(
                        lexicon_db=lex_db,
                        neighbor_text=win.get("neighbor_text") or win.get("clause_text") or "",
                        teacher_slugs=teacher_slugs,
                        episode_title=ep_title,
                        max_terms=active_policy.max_prompt_terms,
                        context_search_limit=active_policy.context_search_limit,
                    )
                    offset_p2 = _transcribe_window(
                        audio_path=audio_path,
                        st_sec=float(win["start"]),
                        en_sec=float(win["end"]),
                        transcriber=transcriber,
                        prompt=span_prompt,
                        prompt_policy=persistent_prompt_policy,
                        audio_info=audio_info,
                    )
                    ok, reason = _pass2_output_is_valid(
                        [{"text": win.get("clause_text", ""), "words": win.get("clause_words") or []}],
                        offset_p2,
                        prompt=span_prompt,
                    )
                    if ok:
                        p2_words = [w for s in offset_p2 for w in (s.get("words") or [])]
                        if p2_words:
                            replacements_for_turn[w_idx] = p2_words
                            p2_txt = " ".join((s.get("text") or "").strip() for s in offset_p2)
                            rescued_pairs.extend(
                                extract_rescued_term_pairs(win.get("clause_text", ""), p2_txt, episode_title=ep_title)
                            )
                    else:
                        rkey = reason.split("(")[0] if reason else "unknown"
                        ep_rejection_reasons[rkey] += 1
                        rejection_reasons[rkey] += 1
                    ep_win_done += 1
                    _emit_event(
                        "window",
                        episodes_done=episodes_scanned - 1,
                        episode_id=ep_id,
                        title=ep_title,
                        ep_win_done=ep_win_done,
                        ep_win_total=ep_win_total_live,
                        ep_replaced_so_far=ep_replaced,
                    )

                if replacements_for_turn:
                    new_turn, cnt = splice_refined_words_into_turn(turn, wins, replacements_for_turn)
                    working_turns[t_idx] = new_turn
                    ep_replaced += cnt
                    updated_turn_indices.add(t_idx)

            # Bounded same-talk rescued-term propagation across turns not yet replaced
            if rescued_pairs:
                prop_map = {orig: new for orig, new in rescued_pairs}
                prop_re = re.compile(
                    r"\b(" + "|".join(re.escape(o) for o in prop_map) + r")\b",
                    re.IGNORECASE,
                )
                for t_idx, turn in enumerate(working_turns):
                    if t_idx in updated_turn_indices:
                        continue
                    turn_txt = turn.get("raw_text") or turn.get("text") or ""
                    m_prop = prop_re.search(turn_txt)
                    if not m_prop:
                        continue
                    matched_orig = clean_word_token(m_prop.group(1))
                    rescued_tok = prop_map.get(matched_orig, "")
                    # Use pause-bounded clause detection around the matching token
                    prop_policy = SpanRefinementPolicy(
                        enabled=True,
                        low_word_prob_threshold=0.99,
                        min_low_prob_words=1,
                        single_long_oov_len=6,
                        merge_gap_sec=active_policy.merge_gap_sec,
                        pad_sec=active_policy.pad_sec,
                        max_span_sec=active_policy.max_span_sec,
                    )
                    prop_wins = [
                        w
                        for w in detect_suspect_word_windows(turn, policy=prop_policy, audio_duration_sec=ep_dur or None)
                        if prop_re.search(w.get("clause_text", ""))
                    ]
                    if not prop_wins:
                        continue
                    ep_win_total_live += len(prop_wins)
                    prop_reps: Dict[int, List[Dict[str, Any]]] = {}
                    for w_idx, win in enumerate(prop_wins):
                        base_prompt = build_dynamic_span_prompt(
                            lexicon_db=lex_db,
                            neighbor_text=win.get("neighbor_text") or win.get("clause_text") or "",
                            teacher_slugs=teacher_slugs,
                            episode_title=ep_title,
                            max_terms=max(1, active_policy.max_prompt_terms - 1),
                            context_search_limit=active_policy.context_search_limit,
                        )
                        prop_prompt = f"{rescued_tok}, {base_prompt}" if rescued_tok else base_prompt
                        offset_p2 = _transcribe_window(
                            audio_path=audio_path,
                            st_sec=float(win["start"]),
                            en_sec=float(win["end"]),
                            transcriber=transcriber,
                            prompt=prop_prompt,
                            prompt_policy=persistent_prompt_policy,
                            audio_info=audio_info,
                        )
                        ok, reason = _pass2_output_is_valid(
                            [{"text": win.get("clause_text", ""), "words": win.get("clause_words") or []}],
                            offset_p2,
                            prompt=prop_prompt,
                        )
                        if ok:
                            p2_words = [w for s in offset_p2 for w in (s.get("words") or [])]
                            if p2_words:
                                prop_reps[w_idx] = p2_words
                                win_dur = max(0.0, float(win["end"]) - float(win["start"]))
                                ep_win_count += 1
                                ep_win_sec += win_dur
                                total_windows_flagged += 1
                                total_flagged_sec += win_dur
                        else:
                            rkey = reason.split("(")[0] if reason else "unknown"
                            ep_rejection_reasons[rkey] += 1
                            rejection_reasons[rkey] += 1
                        ep_win_done += 1
                        _emit_event(
                            "window",
                            episodes_done=episodes_scanned - 1,
                            episode_id=ep_id,
                            title=ep_title,
                            ep_win_done=ep_win_done,
                            ep_win_total=ep_win_total_live,
                            ep_replaced_so_far=ep_replaced,
                        )
                    if prop_reps:
                        new_turn, cnt = splice_refined_words_into_turn(turn, prop_wins, prop_reps)
                        working_turns[t_idx] = new_turn
                        ep_replaced += cnt

            total_windows_replaced += ep_replaced

            if ep_replaced > 0:
                # Persist updated raw ASR baseline, then re-run deterministic post-processing
                tdb.pipeline_db.save_raw_asr(ep_id, working_turns)
                processed_turns, changelog = postprocessor.process_segments(working_turns, reset_from_raw=True)

                updates_to_apply = []
                updated_segs_for_hash = []
                for db_s, proc_s in zip(db_segs, processed_turns):
                    new_txt = (proc_s.get("text") or "").strip()
                    new_st = round(float(proc_s.get("start", db_s["start_sec"])), 3)
                    new_en = round(float(proc_s.get("end", db_s["end_sec"])), 3)
                    if (
                        new_txt != (db_s.get("text") or "").strip()
                        or new_st != round(float(db_s["start_sec"]), 3)
                        or new_en != round(float(db_s["end_sec"]), 3)
                    ):
                        updates_to_apply.append((new_txt, new_st, new_en, db_s["id"]))
                    updated_segs_for_hash.append({
                        "start_sec": new_st,
                        "end_sec": new_en,
                        "speaker_slug": db_s["speaker_slug"],
                        "speaker_display": db_s["speaker_display"],
                        "text": new_txt,
                    })

                all_words = [w for seg in processed_turns for w in (seg.get("words") or [])]
                vbr_trailer = extract_vbr_trailer(old_blob)
                new_blob = pack_words_blob(all_words, vbr_trailer=vbr_trailer) if all_words else None

                new_cl_str = json.dumps(changelog, ensure_ascii=False)
                old_hash = ep.get("content_sha256") or compute_transcript_sha256(db_segs)
                new_hash = compute_transcript_sha256(updated_segs_for_hash)
                old_ver = max(1, int(ep.get("transcript_version") or 1))
                content_changed = new_hash != old_hash
                next_ver = old_ver + 1 if content_changed else old_ver
                now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                next_updated_at = now_iso if content_changed else (ep.get("transcript_updated_at") or now_iso)

                with tdb._get_connection() as conn:
                    with conn:
                        if updates_to_apply:
                            conn.executemany(
                                "UPDATE speech_segments SET text = ?, start_sec = ?, end_sec = ? WHERE id = ?;",
                                updates_to_apply,
                            )
                        conn.execute(
                            """
                            UPDATE episodes
                            SET terminology_changelog = ?,
                                transcript_version = ?,
                                transcript_updated_at = ?,
                                content_sha256 = ?
                            WHERE id = ?;
                            """,
                            (new_cl_str, next_ver, next_updated_at, new_hash, ep_id),
                        )
                if new_blob is not None:
                    tdb.save_episode_words(ep_id, new_blob)

                if updates_to_apply or content_changed:
                    episodes_updated += 1
                details.append({
                    "episode_id": ep_id,
                    "title": ep_title,
                    "flagged_windows": ep_win_count,
                    "windows_replaced": ep_replaced,
                    "segments_modified": len(updates_to_apply),
                    "transcript_version": next_ver,
                    "version_bumped": content_changed,
                })

            ep_prov_meta: Dict[str, Any] = {
                "flagged_windows": ep_win_count,
                "windows_replaced": ep_replaced,
                "windows_rejected": sum(ep_rejection_reasons.values()),
                "flagged_sec": round(ep_win_sec, 2),
            }
            if ep_rejection_reasons:
                ep_prov_meta["rejection_reasons"] = dict(ep_rejection_reasons)

            tdb.pipeline_db.set_asr_provenance(
                ep_id,
                target_version,
                metadata=ep_prov_meta,
            )
            _emit_event(
                "episode_done",
                episodes_done=episodes_scanned,
                episode_id=ep_id,
                title=ep_title,
                ep_win_done=ep_win_count,
                ep_win_total=ep_win_count,
            )
            if progress_callback is not None:
                progress_callback(episodes_scanned, n_total, ep_id, episodes_updated)
    finally:
        if not dry_run:
            fw_logger.setLevel(prev_fw_level)

    elapsed = time.time() - t0_all
    flagged_pct = (total_flagged_sec / total_audio_sec * 100.0) if total_audio_sec > 0 else 0.0
    return {
        "dry_run": dry_run,
        "target_version": target_version,
        "episodes_scanned": episodes_scanned,
        "episodes_with_suspects": episodes_with_suspects,
        "episodes_updated": episodes_updated,
        "episodes_skipped_missing_audio": episodes_skipped_missing_audio,
        "total_windows_flagged": total_windows_flagged,
        "total_windows_replaced": total_windows_replaced,
        "total_windows_rejected": sum(rejection_reasons.values()),
        "rejection_reasons": dict(rejection_reasons),
        "total_flagged_sec": round(total_flagged_sec, 2),
        "total_audio_sec": round(total_audio_sec, 2),
        "flagged_pct": round(flagged_pct, 2),
        "estimated_gpu_minutes": round((total_flagged_sec / 12.0) / 60.0, 1),
        "elapsed_sec": round(elapsed, 2),
        "details": details,
    }
