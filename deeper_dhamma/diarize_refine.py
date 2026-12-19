"""
Diarization Gap Detector & Finer Post-Hoc Speaker Diarizer (`main.py diarize`).

Scans already-transcribed episodes in `dhamma_transcripts.db` (strictly read-only
for `--dry-run`) to detect episodes where coarse `30s`-stride pre-profiling missed
shorter or sporadic guest/Q&A speakers and left unresolved `unregistered_speaker`
segments.

When executed with `--run`, decodes ONLY flagged episodes, splits long unresolved
turns at conversational pauses when needed, runs finer sliding-window ECAPA
diarization (`stride_sec=3.0`, `window_sec=3.0`) over the unresolved turns,
enrolls/matches persistent `unknown_<N>` identities in `voiceprints.db`, updates
`speech_segments` (with FTS5 sync), `episode_teachers`, `speaker_shares`,
`transcript_version`, and `content_sha256`, and records provenance in
`pipeline_state.db`.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import re
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional, Union

from deeper_dhamma.aligner import SpeakerAligner, compute_aligned_speaker_shares
from deeper_dhamma.audio import load_audio_segment
from deeper_dhamma.catalog import determine_era
from deeper_dhamma.config import ARCHIVE_DIR, PIPELINE_DB_PATH, TRANSCRIPTS_DB_PATH, VOICEPRINTS_DB_PATH
from deeper_dhamma.encoder import SpeakerEncoder
from deeper_dhamma.postprocess import unpack_words_blob_to_segments
from deeper_dhamma.storage import TranscriptDatabase, compute_transcript_sha256
from deeper_dhamma.voiceprints import VoiceprintDatabase

logger = logging.getLogger("diarize_refine")

DIARIZE_REFINE_VERSION = "finer_diarize_v1"


def _read_only_connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"file:{db_path.resolve().as_posix()}?mode=ro", uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only = ON;")
    return conn


def _has_stale_unregistered_shares(speaker_shares_raw: Optional[str]) -> bool:
    if not speaker_shares_raw:
        return False
    try:
        shares = json.loads(speaker_shares_raw)
    except Exception:
        return False
    if not isinstance(shares, dict):
        return False
    return any(re.match(r"^unregistered_speaker_\d+$", str(k)) for k in shares)


def detect_diarization_gaps(
    transcripts_db_path: Union[Path, str] = TRANSCRIPTS_DB_PATH,
    pipeline_db_path: Union[Path, str] = PIPELINE_DB_PATH,
    episode_ids: Optional[List[str]] = None,
    year: Optional[int] = None,
    limit: Optional[int] = None,
    min_unregistered_sec: float = 9.0,
    force: bool = False,
    target_version: str = DIARIZE_REFINE_VERSION,
) -> Dict[str, Any]:
    """
    Detects transcribed episodes with unresolved `unregistered_speaker` gaps
    using strictly read-only SQLite connections.
    """
    t_path = Path(transcripts_db_path)
    p_path = Path(pipeline_db_path)
    if not t_path.exists():
        return {"episodes": [], "total_scanned": 0, "shares_mismatch_only": 0}

    where_clauses = ["e.is_transcribed = 1"]
    params: List[Any] = []
    if year is not None:
        where_clauses.append("e.year = ?")
        params.append(int(year))
    if episode_ids:
        placeholders = ", ".join(["?"] * len(episode_ids))
        where_clauses.append(f"e.id IN ({placeholders})")
        params.extend(episode_ids)

    tconn = _read_only_connect(t_path)
    pconn = _read_only_connect(p_path) if p_path.exists() else None
    try:
        rows = tconn.execute(
            f"""
            SELECT e.id, e.title, e.date, e.year, e.primary_teacher, e.primary_display,
                   e.duration_sec, e.is_multi_speaker, e.speaker_shares,
                   e.transcript_version, e.transcript_updated_at, e.content_sha256,
                   SUM(CASE WHEN s.speaker_slug LIKE 'unregistered%' THEN 1 ELSE 0 END) AS unreg_turns,
                   COALESCE(SUM(CASE WHEN s.speaker_slug LIKE 'unregistered%'
                                     THEN MAX(0.0, s.end_sec - s.start_sec) ELSE 0.0 END), 0.0) AS unreg_sec,
                   COUNT(s.id) AS total_turns
            FROM episodes e
            LEFT JOIN speech_segments s ON s.episode_id = e.id
            WHERE {' AND '.join(where_clauses)}
            GROUP BY e.id
            ORDER BY unreg_sec DESC, e.date DESC;
            """,
            tuple(params),
        ).fetchall()

        already_refined: set[str] = set()
        filepath_by_uid: Dict[str, str] = {}
        if pconn is not None:
            for pr in pconn.execute(
                """
                SELECT es.episode_uid, es.asr_metadata_json, ar.root_path, af.relative_path
                FROM episode_states es
                LEFT JOIN archive_files af ON af.id = es.archive_file_id
                LEFT JOIN archive_roots ar ON ar.id = af.archive_root_id;
                """
            ).fetchall():
                uid = pr["episode_uid"]
                if pr["root_path"] and pr["relative_path"]:
                    filepath_by_uid[uid] = str(Path(pr["root_path"]) / pr["relative_path"])
                if not force and pr["asr_metadata_json"]:
                    try:
                        meta_j = json.loads(pr["asr_metadata_json"])
                        if isinstance(meta_j, dict) and meta_j.get("diarize_refine") == target_version:
                            already_refined.add(uid)
                    except Exception:
                        pass

        flagged: List[Dict[str, Any]] = []
        shares_mismatch_only = 0
        for row in rows:
            eid = str(row["id"])
            if eid in already_refined:
                continue
            unreg_turns = int(row["unreg_turns"] or 0)
            unreg_sec = float(row["unreg_sec"] or 0.0)
            has_unreg_gap = unreg_turns > 0 and (unreg_sec >= min_unregistered_sec or unreg_turns >= 2)
            has_stale_shares = _has_stale_unregistered_shares(row["speaker_shares"])

            if not has_unreg_gap:
                if has_stale_shares:
                    shares_mismatch_only += 1
                continue

            reasons = ["unregistered_turns"]
            if unreg_sec >= min_unregistered_sec:
                reasons.append("sufficient_audio_for_enrollment")
            if has_stale_shares:
                reasons.append("stale_cluster_shares")

            flagged.append({
                "id": eid,
                "title": row["title"],
                "date": row["date"],
                "year": int(row["year"] or 0),
                "primary_teacher": row["primary_teacher"],
                "primary_display": row["primary_display"],
                "duration_sec": float(row["duration_sec"] or 0.0),
                "is_multi_speaker": bool(row["is_multi_speaker"]),
                "speaker_shares": row["speaker_shares"],
                "transcript_version": int(row["transcript_version"] or 1),
                "transcript_updated_at": row["transcript_updated_at"],
                "content_sha256": row["content_sha256"],
                "total_turns": int(row["total_turns"] or 0),
                "unreg_turns": unreg_turns,
                "unreg_sec": round(unreg_sec, 2),
                "reasons": reasons,
                "filepath": filepath_by_uid.get(eid),
            })

        if limit is not None and limit > 0:
            flagged = flagged[:limit]

        return {
            "episodes": flagged,
            "total_scanned": len(rows),
            "shares_mismatch_only": shares_mismatch_only,
        }
    finally:
        tconn.close()
        if pconn is not None:
            pconn.close()


def run_finer_diarization(
    transcripts_db_path: Union[Path, str] = TRANSCRIPTS_DB_PATH,
    pipeline_db_path: Union[Path, str] = PIPELINE_DB_PATH,
    voiceprints_db_path: Union[Path, str] = VOICEPRINTS_DB_PATH,
    archive_dir: Union[Path, str] = ARCHIVE_DIR,
    episode_ids: Optional[List[str]] = None,
    year: Optional[int] = None,
    limit: Optional[int] = None,
    min_unregistered_sec: float = 9.0,
    stride_sec: float = 3.0,
    window_sec: float = 3.0,
    device: str = "cuda:0",
    force: bool = False,
    dry_run: bool = False,
    encoder: Optional[SpeakerEncoder] = None,
    voiceprint_db: Optional[VoiceprintDatabase] = None,
    aligner: Optional[SpeakerAligner] = None,
    event_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
) -> Dict[str, Any]:
    """
    Runs gap detection and (unless `dry_run=True`) applies finer sliding-window
    ECAPA diarization over unresolved `unregistered_speaker` segments.
    """
    t0 = time.time()
    scan = detect_diarization_gaps(
        transcripts_db_path=transcripts_db_path,
        pipeline_db_path=pipeline_db_path,
        episode_ids=episode_ids,
        year=year,
        limit=limit,
        min_unregistered_sec=min_unregistered_sec,
        force=force,
    )
    candidates = scan["episodes"]

    summary: Dict[str, Any] = {
        "dry_run": dry_run,
        "episodes_scanned": scan["total_scanned"],
        "episodes_flagged": len(candidates),
        "shares_mismatch_only": scan["shares_mismatch_only"],
        "episodes_updated": 0,
        "turns_resolved": 0,
        "enrolled_unknowns": [],
        "matched_speakers": [],
        "missing_audio": [],
        "candidates": candidates,
        "elapsed_sec": 0.0,
    }

    if dry_run or not candidates:
        if not dry_run and event_callback is not None:
            event_callback({"stage": "init", "episodes_total": 0})
        summary["elapsed_sec"] = round(time.time() - t0, 2)
        return summary

    if event_callback is not None:
        event_callback({"stage": "init", "episodes_total": len(candidates)})

    tdb = TranscriptDatabase(db_path=transcripts_db_path, pipeline_db_path=pipeline_db_path)
    vp_db = voiceprint_db or VoiceprintDatabase(db_path=voiceprints_db_path)
    enc = encoder or SpeakerEncoder(device=device)
    spk_aligner = aligner or SpeakerAligner(voiceprint_db=vp_db, encoder=enc)

    existing_unknowns = set(tdb.get_unknown_speaker_slugs())
    existing_unknowns.update(u["slug"] for u in vp_db.list_unknown_speakers())

    enrolled_all: List[str] = []
    matched_all: List[str] = []
    total_candidates = len(candidates)

    for idx_ep, ep in enumerate(candidates, 1):
        ep_id = ep["id"]
        if event_callback is not None:
            event_callback({
                "stage": "episode_start",
                "episodes_done": idx_ep - 1,
                "episodes_total": total_candidates,
                "episodes_updated": summary["episodes_updated"],
                "turns_resolved": summary["turns_resolved"],
                "enrolled_count": len(dict.fromkeys(enrolled_all)),
                "episode_id": ep_id,
            })
        audio_path_str = ep.get("filepath") or tdb.resolve_audio_path(ep_id, archive_dir=archive_dir)
        audio_path = Path(audio_path_str) if audio_path_str else None
        if audio_path is None or not audio_path.exists():
            logger.warning(f"[-] Missing audio for {ep_id} ({ep['title']}); skipping finer diarization.")
            summary["missing_audio"].append(ep_id)
            if event_callback is not None:
                event_callback({
                    "stage": "episode_done",
                    "episodes_done": idx_ep,
                    "episodes_total": total_candidates,
                    "episodes_updated": summary["episodes_updated"],
                    "turns_resolved": summary["turns_resolved"],
                    "enrolled_count": len(dict.fromkeys(enrolled_all)),
                    "episode_id": ep_id,
                })
            continue

        with tdb._get_connection() as conn:
            db_segs = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT id, turn_index, start_sec, end_sec, speaker_slug, speaker_display, text
                    FROM speech_segments
                    WHERE episode_id = ?
                    ORDER BY turn_index ASC;
                    """,
                    (ep_id,),
                ).fetchall()
            ]
            blob_row = conn.execute(
                "SELECT words_blob FROM episode_words WHERE episode_id = ?;",
                (ep_id,),
            ).fetchone()

        if not db_segs:
            if event_callback is not None:
                event_callback({
                    "stage": "episode_done",
                    "episodes_done": idx_ep,
                    "episodes_total": total_candidates,
                    "episodes_updated": summary["episodes_updated"],
                    "turns_resolved": summary["turns_resolved"],
                    "enrolled_count": len(dict.fromkeys(enrolled_all)),
                    "episode_id": ep_id,
                })
            continue

        working_segs: List[Dict[str, Any]] = []
        for s in db_segs:
            slug = str(s["speaker_slug"])
            working_segs.append({
                "start": float(s["start_sec"]),
                "end": float(s["end_sec"]),
                "speaker": slug,
                "speaker_display": str(s["speaker_display"]),
                "role": "guest_or_qa" if slug.startswith("unregistered") else (
                    "unknown_speaker" if slug.startswith("unknown_") else "monastic_primary"
                ),
                "text": str(s["text"]),
            })

        if blob_row and blob_row["words_blob"]:
            try:
                unpack_words_blob_to_segments(bytes(blob_row["words_blob"]), working_segs)
            except Exception as err:
                logger.debug(f"Could not unpack words_blob for {ep_id}: {err}")

        waveform_16k, sr = load_audio_segment(audio_path)
        era = determine_era(int(ep["year"])) if ep["year"] else "2015_2026"

        # Split any long merged unregistered_speaker turns at pauses before finer clustering
        split_input: List[Dict[str, Any]] = []
        for seg in working_segs:
            dur = float(seg["end"]) - float(seg["start"])
            if seg["speaker"].startswith("unregistered") and dur >= 12.0 and seg.get("words"):
                parts = spk_aligner.refine_turns_by_word_boundaries(
                    audio_file=audio_path,
                    asr_segments=[seg],
                    era=era,
                    waveform_16k=waveform_16k,
                    sample_rate=sr,
                )
                for p in parts:
                    p.setdefault("speaker", seg["speaker"])
                    p.setdefault("speaker_display", seg["speaker_display"])
                    p.setdefault("role", seg["role"])
                split_input.extend(parts)
            else:
                split_input.append(seg)

        diarized_segs, stats = spk_aligner.diarize_unregistered_segments(
            audio_file=audio_path,
            segments=split_input,
            era=era,
            waveform_16k=waveform_16k,
            sample_rate=sr,
            stride_sec=stride_sec,
            window_sec=window_sec,
            min_unregistered_sec=min_unregistered_sec,
            existing_unknown_slugs=existing_unknowns,
        )

        if stats.get("enrolled_unknowns"):
            existing_unknowns.update(stats["enrolled_unknowns"])
            enrolled_all.extend(stats["enrolled_unknowns"])
        if stats.get("matched_speakers"):
            matched_all.extend(stats["matched_speakers"])

        resolved_turns = int(stats.get("resolved_turns", 0))
        if resolved_turns > 0:
            merged_segs = spk_aligner._merge_consecutive_turns(diarized_segs, max_gap=2.0)
            new_shares = compute_aligned_speaker_shares(merged_segs)
            prim_slug = str(ep["primary_teacher"] or "")
            non_prim_share = sum(sh for sl, sh in new_shares.items() if sl != prim_slug)
            is_multi = 1 if (len(new_shares) > 1 and non_prim_share >= 0.06) or ep["is_multi_speaker"] else 0

            old_hash = ep.get("content_sha256") or compute_transcript_sha256(db_segs)
            new_hash = compute_transcript_sha256(merged_segs)
            content_changed = new_hash != old_hash
            next_ver = ep["transcript_version"] + 1 if content_changed else ep["transcript_version"]
            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            next_updated_at = now_iso if content_changed else (ep.get("transcript_updated_at") or now_iso)

            extra_unknown_slugs: set[str] = set()
            with tdb._get_connection() as conn:
                with conn:
                    conn.execute("DELETE FROM speech_segments WHERE episode_id = ?;", (ep_id,))
                    seg_speaker_cache: Dict[str, Optional[int]] = {}
                    rows_to_insert = []
                    for idx, seg in enumerate(merged_segs):
                        s_slug = str(seg.get("speaker") or "unknown").strip()
                        s_disp = str(seg.get("speaker_display") or s_slug).strip()
                        if s_slug not in seg_speaker_cache:
                            seg_speaker_cache[s_slug] = tdb._ensure_speaker_id(
                                conn, s_slug, s_disp, default_role=seg.get("role")
                            )
                        if re.match(r"^unknown_\d+$", s_slug) and s_slug != prim_slug:
                            extra_unknown_slugs.add(s_slug)
                        rows_to_insert.append((
                            ep_id,
                            idx,
                            round(float(seg["start"]), 3),
                            round(float(seg["end"]), 3),
                            s_slug,
                            seg_speaker_cache[s_slug],
                            s_disp,
                            str(seg.get("text") or "").strip(),
                        ))
                    conn.executemany(
                        """
                        INSERT INTO speech_segments (
                            episode_id, turn_index, start_sec, end_sec,
                            speaker_slug, speaker_id, speaker_display, text
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        rows_to_insert,
                    )
                    conn.execute(
                        """
                        UPDATE episodes
                        SET speaker_shares = ?,
                            is_multi_speaker = ?,
                            transcript_version = ?,
                            transcript_updated_at = ?,
                            content_sha256 = ?
                        WHERE id = ?;
                        """,
                        (
                            json.dumps(new_shares, ensure_ascii=False),
                            is_multi,
                            next_ver,
                            next_updated_at,
                            new_hash,
                            ep_id,
                        ),
                    )

            for u_slug in sorted(extra_unknown_slugs):
                tdb.associate_teacher(
                    episode_id=ep_id,
                    teacher_slug=u_slug,
                    detection_source="pipeline",
                    confidence=0.8,
                    share=float(new_shares.get(u_slug, 0.0)),
                )

            summary["episodes_updated"] += 1
            summary["turns_resolved"] += resolved_turns

        # Stamp provenance while preserving original asr_pipeline_version
        existing_prov = tdb.pipeline_db.get_asr_provenance(ep_id) or {}
        prov_version = str(existing_prov.get("asr_pipeline_version") or DIARIZE_REFINE_VERSION)
        prev_meta = existing_prov.get("metadata")
        meta_dict = dict(prev_meta) if isinstance(prev_meta, dict) else {}
        meta_dict["diarize_refine"] = DIARIZE_REFINE_VERSION
        meta_dict["diarize_resolved_turns"] = resolved_turns
        meta_dict["diarize_enrolled_unknowns"] = stats.get("enrolled_unknowns", [])
        tdb.pipeline_db.set_asr_provenance(ep_id, prov_version, metadata=meta_dict)
        if event_callback is not None:
            event_callback({
                "stage": "episode_done",
                "episodes_done": idx_ep,
                "episodes_total": total_candidates,
                "episodes_updated": summary["episodes_updated"],
                "turns_resolved": summary["turns_resolved"],
                "enrolled_count": len(dict.fromkeys(enrolled_all)),
                "episode_id": ep_id,
            })

    summary["enrolled_unknowns"] = list(dict.fromkeys(enrolled_all))
    summary["matched_speakers"] = list(dict.fromkeys(matched_all))
    summary["elapsed_sec"] = round(time.time() - t0, 2)
    return summary
