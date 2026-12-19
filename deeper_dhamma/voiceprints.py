"""
Voiceprint Database & Reference Gallery Bootstrapper.
"""

import deeper_dhamma.config  # Configure model cache paths and CUDA DLLs
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import logging
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Set, Tuple
import numpy as np
import torch

from deeper_dhamma.config import ARCHIVE_DIR, DEFAULT_FEED, VOICEPRINTS_DB_PATH
from deeper_dhamma.catalog import (
    CATALOG_DISCOVERY_VERSION,
    KNOWN_TEACHERS,
    determine_era,
    extract_recording_year,
    identify_all_teachers,
    identify_primary_teacher,
)
from deeper_dhamma.audio import discover_audio_files, load_audio_segment, get_audio_info
from deeper_dhamma.encoder import SpeakerEncoder

logger = logging.getLogger("voiceprints")

LEGACY_SLUG_MAP: Dict[str, Tuple[str, str]] = {
    "ajahn_sujato": ("bhante_sujato", "Bhante Sujato"),
}


def compute_known_teachers_signature() -> str:
    """Returns a deterministic SHA-256 digest of the canonical KNOWN_TEACHERS registry and discovery rules."""
    payload = {
        "discovery_version": CATALOG_DISCOVERY_VERSION,
        "known_teachers": [
            [
                t["slug"],
                t["display_name"],
                t.get("default_role", "monastic_primary"),
                list(t.get("patterns", ())),
            ]
            for t in KNOWN_TEACHERS
        ],
    }
    encoded = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class VoiceprintDatabase:
    """SQLite-backed vector storage for monastic speaker embeddings."""

    def __init__(self, db_path: Path | str = VOICEPRINTS_DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._gallery_cache: Optional[List[Dict]] = None
        self._cache_mtime_ns: Optional[int] = None
        self._init_db()

    def invalidate_cache(self) -> None:
        """Clears the in-memory voiceprint gallery cache."""
        self._gallery_cache = None
        self._cache_mtime_ns = None

    @contextmanager
    def _get_connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    connection = _get_connection

    def _init_db(self) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS voiceprints (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    teacher_slug TEXT NOT NULL,
                    display_name TEXT NOT NULL,
                    era TEXT NOT NULL,
                    role TEXT NOT NULL,
                    source_file TEXT NOT NULL,
                    start_sec REAL NOT NULL,
                    end_sec REAL NOT NULL,
                    embedding BLOB NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_teacher_era ON voiceprints(teacher_slug, era);")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS voiceprint_archive_state (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    archive_slug TEXT UNIQUE NOT NULL,
                    archive_dir TEXT NOT NULL,
                    teachers_signature TEXT NOT NULL,
                    audio_file_count INTEGER NOT NULL DEFAULT 0,
                    enrolled_teachers INTEGER NOT NULL DEFAULT 0,
                    unknown_inspected_at TEXT,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            conn.commit()

    def count_voiceprints(self) -> int:
        with self._get_connection() as conn:
            row = conn.execute("SELECT COUNT(*) FROM voiceprints;").fetchone()
            return int(row[0]) if row else 0

    def count_teachers(self) -> int:
        with self._get_connection() as conn:
            row = conn.execute("SELECT COUNT(DISTINCT teacher_slug) FROM voiceprints;").fetchone()
            return int(row[0]) if row else 0

    def get_archive_state(self, archive_slug: str) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT * FROM voiceprint_archive_state WHERE archive_slug = ?;",
                (archive_slug,),
            ).fetchone()
            return dict(row) if row else None

    def upsert_archive_state(
        self,
        archive_slug: str,
        archive_dir: Path | str,
        teachers_signature: str,
        audio_file_count: int,
        enrolled_teachers: int,
        unknown_inspected_at: Optional[str] = None,
    ) -> None:
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO voiceprint_archive_state (
                    archive_slug, archive_dir, teachers_signature, audio_file_count,
                    enrolled_teachers, unknown_inspected_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(archive_slug) DO UPDATE SET
                    archive_dir = excluded.archive_dir,
                    teachers_signature = excluded.teachers_signature,
                    audio_file_count = excluded.audio_file_count,
                    enrolled_teachers = excluded.enrolled_teachers,
                    unknown_inspected_at = COALESCE(
                        excluded.unknown_inspected_at,
                        voiceprint_archive_state.unknown_inspected_at
                    ),
                    updated_at = CURRENT_TIMESTAMP;
                """,
                (
                    archive_slug,
                    str(archive_dir),
                    teachers_signature,
                    int(audio_file_count),
                    int(enrolled_teachers),
                    unknown_inspected_at,
                ),
            )
            conn.commit()

    def clear_archive_states(self) -> None:
        with self._get_connection() as conn:
            conn.execute("DELETE FROM voiceprint_archive_state;")
            conn.commit()

    def insert_voiceprint(
        self,
        teacher_slug: str,
        display_name: str,
        era: str,
        role: str,
        source_file: str,
        start_sec: float,
        end_sec: float,
        embedding: np.ndarray,
    ) -> int:
        blob = embedding.astype(np.float32).tobytes()
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                INSERT INTO voiceprints (
                    teacher_slug, display_name, era, role, source_file,
                    start_sec, end_sec, embedding
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (teacher_slug, display_name, era, role, source_file, start_sec, end_sec, blob),
            )
            conn.commit()
            row_id = cursor.lastrowid
        self.invalidate_cache()
        return row_id

    def _ensure_gallery_cache(self) -> List[Dict]:
        mtime_ns = self.db_path.stat().st_mtime_ns if self.db_path.exists() else None
        if self._gallery_cache is not None and self._cache_mtime_ns == mtime_ns:
            return self._gallery_cache

        with self._get_connection() as conn:
            cursor = conn.execute("SELECT * FROM voiceprints;")
            rows = cursor.fetchall()

        gallery = []
        for r in rows:
            vec = np.frombuffer(r["embedding"], dtype=np.float32)
            v_norm = float(np.linalg.norm(vec))
            vec_normed = (vec / v_norm) if v_norm > 0 else vec
            slug = r["teacher_slug"]
            display = r["display_name"]
            if slug in LEGACY_SLUG_MAP:
                slug, display = LEGACY_SLUG_MAP[slug]
            gallery.append({
                "id": r["id"],
                "teacher_slug": slug,
                "display_name": display,
                "era": r["era"],
                "role": r["role"],
                "source_file": r["source_file"],
                "embedding": vec,
                "embedding_normed": vec_normed,
            })
        self._gallery_cache = gallery
        self._cache_mtime_ns = mtime_ns
        return gallery

    def load_gallery(self, era: Optional[str] = None) -> List[Dict]:
        all_entries = self._ensure_gallery_cache()
        if era:
            return [g for g in all_entries if g["era"] == era]
        return list(all_entries)

    @staticmethod
    def _compute_teacher_composite(sims: List[float], top_k: int = 3) -> Tuple[float, float]:
        """
        Computes an outlier-resistant composite similarity score for a teacher's
        reference voiceprints. Dampens isolated single-sample spikes when n >= 3.
        """
        s_list = sorted(sims, reverse=True)
        max_s = s_list[0]
        eff_max = max_s
        if len(s_list) >= 3 and (s_list[0] - s_list[1]) > 0.20:
            eff_max = 0.50 * s_list[0] + 0.50 * s_list[1]
        k_eff = min(len(s_list), top_k)
        avg_top_k = float(np.mean(s_list[:k_eff]))
        composite = 0.55 * eff_max + 0.45 * avg_top_k
        return composite, max_s

    def score_speaker(
        self,
        query_embedding: np.ndarray,
        teacher_slug: str,
        era: Optional[str] = None,
        top_k: int = 3,
    ) -> float:
        """
        Returns the composite cosine similarity of `query_embedding` against a
        specific `teacher_slug` (falling back across eras if not present in `era`).
        """
        if teacher_slug in LEGACY_SLUG_MAP:
            teacher_slug = LEGACY_SLUG_MAP[teacher_slug][0]

        gallery = [g for g in self.load_gallery(era=era) if g["teacher_slug"] == teacher_slug]
        if not gallery:
            gallery = [g for g in self.load_gallery(era=None) if g["teacher_slug"] == teacher_slug]
        if not gallery:
            return 0.0

        q_norm = float(np.linalg.norm(query_embedding))
        q_vec = query_embedding / q_norm if q_norm > 0 else query_embedding
        sims = []
        for entry in gallery:
            v_normed = entry.get("embedding_normed")
            if v_normed is None:
                vec = entry["embedding"]
                v_norm = float(np.linalg.norm(vec))
                v_normed = vec / v_norm if v_norm > 0 else vec
            sims.append(float(np.dot(q_vec, v_normed)))

        comp, _ = self._compute_teacher_composite(sims, top_k=top_k)
        return round(comp, 4)

    def identify_speaker(
        self,
        query_embedding: np.ndarray,
        era: Optional[str] = None,
        top_k: int = 3,
        threshold: float = 0.40,
        include_unknowns: bool = True,
        unknown_threshold: float = 0.52,
        known_preference_margin: float = 0.05,
    ) -> Dict:
        all_entries = self.load_gallery(era=None)
        if not all_entries:
            return {
                "identified": False,
                "teacher_slug": "unregistered_speaker",
                "display_name": "Unregistered Speaker",
                "confidence": 0.0,
                "role": "guest_or_qa",
            }

        era_entries = [g for g in all_entries if g["era"] == era] if era else list(all_entries)
        known_entries = [g for g in era_entries if g.get("role") != "unknown_speaker"]
        if not known_entries and era:
            known_entries = [g for g in all_entries if g.get("role") != "unknown_speaker"]

        unknown_entries = [g for g in era_entries if g.get("role") == "unknown_speaker"]
        if not unknown_entries and era:
            unknown_entries = [g for g in all_entries if g.get("role") == "unknown_speaker"]

        q_norm = float(np.linalg.norm(query_embedding))
        q_vec = query_embedding / q_norm if q_norm > 0 else query_embedding

        def _score_pool(entries: List[Dict]) -> Optional[Tuple[float, float, Dict]]:
            if not entries:
                return None
            grouped: Dict[str, Dict] = {}
            for entry in entries:
                v_normed = entry.get("embedding_normed")
                if v_normed is None:
                    vec = entry["embedding"]
                    v_norm = float(np.linalg.norm(vec))
                    v_normed = vec / v_norm if v_norm > 0 else vec
                sim = float(np.dot(q_vec, v_normed))
                slug = entry["teacher_slug"]
                if slug not in grouped:
                    grouped[slug] = {
                        "slug": slug,
                        "display_name": entry["display_name"],
                        "role": entry["role"],
                        "era": entry["era"],
                        "sims": [],
                    }
                grouped[slug]["sims"].append(sim)

            ranked = []
            for _slug, tinfo in grouped.items():
                comp, max_s = self._compute_teacher_composite(tinfo["sims"], top_k=top_k)
                ranked.append((comp, max_s, tinfo))
            ranked.sort(key=lambda x: x[0], reverse=True)
            return ranked[0] if ranked else None

        best_known_score = 0.0
        known_best = _score_pool(known_entries)
        if known_best is not None:
            best_known_score = known_best[0]

        best_unk_score = 0.0
        unk_best = _score_pool(unknown_entries) if (include_unknowns and unknown_entries) else None
        if unk_best is not None:
            best_unk_score = unk_best[0]

        known_qualifies = known_best is not None and best_known_score >= threshold
        unk_qualifies = unk_best is not None and best_unk_score >= unknown_threshold

        if unk_qualifies and (not known_qualifies or best_unk_score > best_known_score + known_preference_margin):
            _u_comp, _u_max, best_unk_info = unk_best
            return {
                "identified": True,
                "teacher_slug": best_unk_info["slug"],
                "display_name": best_unk_info["display_name"],
                "confidence": round(best_unk_score, 4),
                "role": "unknown_speaker",
                "era": best_unk_info["era"],
            }

        if known_qualifies:
            _k_comp, _k_max, best_tinfo = known_best
            return {
                "identified": True,
                "teacher_slug": best_tinfo["slug"],
                "display_name": best_tinfo["display_name"],
                "confidence": round(best_known_score, 4),
                "role": best_tinfo["role"],
                "era": best_tinfo["era"],
            }

        return {
            "identified": False,
            "teacher_slug": "unregistered_speaker",
            "display_name": "Unregistered Speaker",
            "confidence": round(max(best_known_score, best_unk_score), 4),
            "role": "guest_or_qa",
        }

    def allocate_next_unknown_slug(
        self,
        extra_existing_slugs: Optional[Set[str]] = None,
    ) -> Tuple[str, str]:
        """Allocates the next sequential `unknown_N` slug across voiceprints and extra DB slugs."""
        max_n = 0
        with self._get_connection() as conn:
            rows = conn.execute("SELECT DISTINCT teacher_slug FROM voiceprints;").fetchall()
            slugs = {str(r[0]) for r in rows if r and r[0]}
        if extra_existing_slugs:
            slugs.update(str(s) for s in extra_existing_slugs if s)
        for s in slugs:
            m = re.match(r"^unknown_(\d+)$", s)
            if m:
                max_n = max(max_n, int(m.group(1)))
        next_n = max_n + 1
        return f"unknown_{next_n}", f"Unknown {next_n}"

    def enroll_or_match_unknown_speaker(
        self,
        cluster_embeddings: List[np.ndarray],
        era: str,
        source_file: str,
        start_sec: float = 0.0,
        end_sec: float = 0.0,
        min_windows: int = 3,
        min_coherence: float = 0.55,
        match_threshold: float = 0.52,
        max_samples_per_era: int = 6,
        existing_slugs: Optional[Set[str]] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Matches a substantial (>= `min_windows`) coherent speech cluster against existing
        known or `unknown_N` speakers, or mints a new persistent `unknown_N` voiceprint.
        """
        if not cluster_embeddings or len(cluster_embeddings) < min_windows:
            return None

        normed_vecs: List[np.ndarray] = []
        for vec in cluster_embeddings:
            arr = np.asarray(vec, dtype=np.float32).reshape(-1)
            norm = float(np.linalg.norm(arr))
            if norm <= 0.0:
                continue
            normed_vecs.append(arr / norm)

        if len(normed_vecs) < min_windows:
            return None

        mat = np.array(normed_vecs, dtype=np.float32)
        sim_mat = mat @ mat.T
        tri_u = sim_mat[np.triu_indices(len(normed_vecs), k=1)]
        coherence = float(np.mean(tri_u)) if len(tri_u) > 0 else 1.0
        if coherence < min_coherence:
            return None

        centroid = np.mean(mat, axis=0)
        c_norm = float(np.linalg.norm(centroid))
        if c_norm <= 0.0:
            return None
        centroid = centroid / c_norm

        id_res = self.identify_speaker(
            centroid,
            era=era,
            threshold=0.40,
            include_unknowns=True,
            unknown_threshold=match_threshold,
        )
        if id_res["identified"]:
            matched_slug = id_res["teacher_slug"]
            matched_display = id_res["display_name"]
            matched_role = id_res["role"]
            if matched_role == "unknown_speaker":
                with self._get_connection() as conn:
                    era_count = int(
                        conn.execute(
                            "SELECT COUNT(*) FROM voiceprints WHERE teacher_slug = ? AND era = ?;",
                            (matched_slug, era),
                        ).fetchone()[0]
                    )
                    src_exists = (
                        conn.execute(
                            "SELECT 1 FROM voiceprints WHERE teacher_slug = ? AND source_file = ? LIMIT 1;",
                            (matched_slug, source_file),
                        ).fetchone()
                        is not None
                    )
                if era_count < max_samples_per_era and not src_exists:
                    self.insert_voiceprint(
                        teacher_slug=matched_slug,
                        display_name=matched_display,
                        era=era,
                        role="unknown_speaker",
                        source_file=source_file,
                        start_sec=start_sec,
                        end_sec=end_sec,
                        embedding=centroid,
                    )
            return {
                "teacher_slug": matched_slug,
                "display_name": matched_display,
                "role": matched_role,
                "confidence": float(id_res["confidence"]),
                "coherence": round(coherence, 4),
                "created": False,
            }

        new_slug, new_display = self.allocate_next_unknown_slug(extra_existing_slugs=existing_slugs)
        self.insert_voiceprint(
            teacher_slug=new_slug,
            display_name=new_display,
            era=era,
            role="unknown_speaker",
            source_file=source_file,
            start_sec=start_sec,
            end_sec=end_sec,
            embedding=centroid,
        )
        return {
            "teacher_slug": new_slug,
            "display_name": new_display,
            "role": "unknown_speaker",
            "confidence": round(coherence, 4),
            "coherence": round(coherence, 4),
            "created": True,
        }

    def rename_speaker(
        self,
        old_slug: str,
        new_slug: str,
        new_display_name: str,
        new_role: str = "monastic_primary",
    ) -> int:
        """Renames/promotes a speaker slug across all stored voiceprint embeddings."""
        with self._get_connection() as conn:
            cur = conn.execute(
                """
                UPDATE voiceprints
                SET teacher_slug = ?, display_name = ?, role = ?
                WHERE teacher_slug = ?;
                """,
                (new_slug, new_display_name, new_role, old_slug),
            )
            conn.commit()
            updated = int(cur.rowcount or 0)
        if updated > 0:
            self.invalidate_cache()
        return updated

    def list_unknown_speakers(self) -> List[Dict[str, Any]]:
        """Lists persistent `unknown_N` speakers enrolled in the voiceprint gallery."""
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    teacher_slug,
                    display_name,
                    COUNT(*) AS sample_count,
                    GROUP_CONCAT(DISTINCT era) AS eras,
                    GROUP_CONCAT(source_file, ' | ') AS sample_files
                FROM voiceprints
                WHERE role = 'unknown_speaker'
                GROUP BY teacher_slug, display_name
                ORDER BY
                    CASE WHEN teacher_slug GLOB 'unknown_[0-9]*'
                         THEN CAST(substr(teacher_slug, 9) AS INTEGER)
                         ELSE 999999 END ASC,
                    teacher_slug ASC;
                """
            ).fetchall()
        out = []
        for r in rows:
            files_list = [f.strip() for f in (r["sample_files"] or "").split("|") if f.strip()]
            eras_list = [e.strip() for e in (r["eras"] or "").split(",") if e.strip()]
            out.append({
                "slug": r["teacher_slug"],
                "display_name": r["display_name"],
                "sample_count": int(r["sample_count"]),
                "eras": eras_list,
                "sample_files": list(dict.fromkeys(files_list)),
            })
        return out


def _extract_active_speech_clip(
    audio_f: Path,
    dur: float,
    cand_t: float,
    target_duration_sec: float = 12.0,
    vad_trim: bool = True,
) -> Tuple[Optional[torch.Tensor], float, float, float]:
    """
    Loads a speech clip starting at `cand_t`. When `vad_trim=True`, scans a wider lookahead
    window, removes pauses via Silero VAD, and returns up to `target_duration_sec` of dense speech.
    Falls back to the raw slice if VAD finds < 3s of speech or is unavailable.
    """
    max_avail = dur - 5.0 - cand_t
    if max_avail <= min(target_duration_sec, 6.0):
        return None, 0.0, 0.0, 0.0

    search_span = (
        min(max_avail, max(target_duration_sec * 2.5, 30.0))
        if vad_trim
        else min(max_avail, target_duration_sec)
    )
    seg_wave, _ = load_audio_segment(
        audio_f,
        start_sec=cand_t,
        end_sec=cand_t + search_span,
    )
    if seg_wave.dim() == 1:
        seg_wave = seg_wave.unsqueeze(0)
    if seg_wave.shape[-1] == 0:
        return None, 0.0, 0.0, 0.0

    target_samples = max(1, int(round(target_duration_sec * 16000)))
    clip_wave = seg_wave[:, :target_samples]

    if vad_trim:
        try:
            from faster_whisper.vad import VadOptions, collect_chunks, get_speech_timestamps

            audio_np = seg_wave.squeeze(0).detach().cpu().numpy().astype(np.float32)
            vad_opts = VadOptions(
                threshold=0.45,
                min_speech_duration_ms=250,
                min_silence_duration_ms=400,
                speech_pad_ms=100,
            )
            speech_ts = get_speech_timestamps(audio_np, vad_opts, sampling_rate=16000)
            if speech_ts:
                chunks, _ = collect_chunks(audio_np, speech_ts, sampling_rate=16000)
                if chunks:
                    voiced_np = np.concatenate(chunks, axis=0).astype(np.float32)
                    if len(voiced_np) >= int(3.0 * 16000):
                        trimmed_np = voiced_np[:target_samples]
                        clip_wave = torch.from_numpy(trimmed_np).unsqueeze(0)
        except Exception as vad_err:
            logger.debug(f"VAD trim fallback on {audio_f.name}@{cand_t:.0f}s: {vad_err}")

    if clip_wave.shape[-1] == 0:
        return None, 0.0, 0.0, 0.0

    actual_speech_sec = round(float(clip_wave.shape[-1]) / 16000.0, 3)
    mean_energy = float(torch.mean(torch.abs(clip_wave)).item())
    max_energy = float(torch.max(torch.abs(clip_wave)).item())
    return clip_wave, actual_speech_sec, mean_energy, max_energy


def _score_clip_purity(
    clip_wave: torch.Tensor,
    encoder: SpeakerEncoder,
    sample_rate: int = 16000,
    sub_window_sec: float = 4.0,
) -> float:
    """
    Verifies intra-clip speaker homogeneity by splitting `clip_wave` into non-overlapping
    sub-windows and returning the minimum pairwise cosine similarity among their embeddings.
    """
    if clip_wave.dim() == 1:
        clip_wave = clip_wave.unsqueeze(0)
    n_samples = int(clip_wave.shape[-1])
    chunk_len = int(round(sub_window_sec * sample_rate))

    if n_samples >= 3 * chunk_len:
        sub_waves = [clip_wave[:, i * chunk_len : (i + 1) * chunk_len] for i in range(3)]
    elif n_samples >= 2 * int(3.0 * sample_rate):
        half = n_samples // 2
        sub_waves = [clip_wave[:, :half], clip_wave[:, half : 2 * half]]
    else:
        return 1.0

    use_batch = type(encoder).__name__ == "SpeakerEncoder" and hasattr(encoder, "encode_waveforms_batch")
    if use_batch:
        embs = encoder.encode_waveforms_batch(sub_waves)
    else:
        embs = [encoder.encode_waveform(sw) for sw in sub_waves]

    normed: List[np.ndarray] = []
    for vec in embs:
        arr = np.asarray(vec, dtype=np.float32).reshape(-1)
        norm = float(np.linalg.norm(arr))
        normed.append(arr / norm if norm > 0.0 else arr)

    min_sim = 1.0
    for i in range(len(normed)):
        for j in range(i + 1, len(normed)):
            sim = float(np.dot(normed[i], normed[j]))
            if sim < min_sim:
                min_sim = sim
    return min_sim


def bootstrap_voiceprints(
    archive_dir: Path | str = ARCHIVE_DIR,
    db_path: Path | str = VOICEPRINTS_DB_PATH,
    samples_per_teacher_era: int = 6,
    sample_duration_sec: float = 12.0,
    device: str = "cuda:0",
    clear_existing: bool = True,
    encoder: Optional[SpeakerEncoder] = None,
    vad_trim: bool = True,
    min_samples_rare_teacher: int = 3,
    exclude_files: Optional[Set[str]] = None,
    min_clip_purity: float = 0.40,
    cross_teacher_threshold: float = 0.60,
    intro_guard_sec: float = 480.0,
) -> int:
    """Populates the reference gallery from standalone audio talks."""
    archive_p = Path(archive_dir)
    db = VoiceprintDatabase(db_path)
    excluded_names = set(exclude_files) if exclude_files else set()

    if clear_existing:
        with db.connection() as conn:
            conn.execute("DELETE FROM voiceprints;")
            conn.execute("DROP TABLE IF EXISTS speaker_gallery;")
            conn.commit()
        db.clear_archive_states()
        db.invalidate_cache()
        logger.info("Cleared previous voiceprints before bootstrapping clean gallery.")

    active_encoder = encoder if encoder is not None else SpeakerEncoder(device=device)

    # Load existing counts, filenames, offsets, and gallery vectors for collision checks
    counts: Dict[Tuple[str, str], int] = {}
    existing_sources: Set[Tuple[str, str]] = set()
    enrolled_offsets: Dict[Tuple[str, str], List[float]] = {}
    gallery_vecs_by_teacher: Dict[str, List[np.ndarray]] = {}
    if not clear_existing:
        with db.connection() as conn:
            cur = conn.execute("SELECT teacher_slug, era, COUNT(*) FROM voiceprints GROUP BY teacher_slug, era;")
            counts = {(row[0], row[1]): row[2] for row in cur.fetchall()}
            src_cur = conn.execute("SELECT teacher_slug, source_file, start_sec, embedding FROM voiceprints;")
            for row in src_cur.fetchall():
                key = (row[0], row[1])
                existing_sources.add(key)
                enrolled_offsets.setdefault(key, []).append(float(row[2]))
                if row[3]:
                    vec = np.frombuffer(row[3], dtype=np.float32).copy()
                    vnorm = float(np.linalg.norm(vec))
                    if vnorm > 0.0:
                        gallery_vecs_by_teacher.setdefault(str(row[0]), []).append(vec / vnorm)

    role_map = {t["slug"]: t.get("default_role", "monastic_primary") for t in KNOWN_TEACHERS}

    all_files = discover_audio_files(archive_p)
    total_added = 0

    # Group files by single-speaker teacher so that monastics with few talks are prioritized
    teacher_files: Dict[str, List] = {}
    for f in all_files:
        if f.name in excluded_names:
            continue
        matched_teachers = identify_all_teachers(f.name)
        if len(matched_teachers) != 1:
            continue
        tslug, tdisplay = matched_teachers[0]
        teacher_files.setdefault(tslug, []).append((f, tdisplay))

    logger.info(f"Scanning {len(all_files)} audio files across archive ({len(teacher_files)} known teachers represented)...")

    mid_anchor_cache: Dict[Path, Optional[np.ndarray]] = {}

    def _get_mid_anchor_vec(audio_f: Path, dur: float) -> Optional[np.ndarray]:
        if audio_f in mid_anchor_cache:
            return mid_anchor_cache[audio_f]
        mid_t = max(480.0, min(dur - sample_duration_sec - 5.0, round(dur * 0.50, 1)))
        if mid_t <= intro_guard_sec:
            mid_anchor_cache[audio_f] = None
            return None
        try:
            m_wave, _m_sp, m_energy, _ = _extract_active_speech_clip(
                audio_f,
                dur=dur,
                cand_t=mid_t,
                target_duration_sec=sample_duration_sec,
                vad_trim=vad_trim,
            )
            if m_wave is None or m_energy < 0.003:
                mid_anchor_cache[audio_f] = None
                return None
            m_emb = np.asarray(active_encoder.encode_waveform(m_wave), dtype=np.float32).reshape(-1)
            m_norm = float(np.linalg.norm(m_emb))
            anchor_vec = (m_emb / m_norm) if m_norm > 0.0 else None
            mid_anchor_cache[audio_f] = anchor_vec
            return anchor_vec
        except Exception:
            mid_anchor_cache[audio_f] = None
            return None

    def _collides_with_other_teacher(tslug: str, emb_normed: np.ndarray) -> Optional[Tuple[str, float]]:
        if cross_teacher_threshold <= 0.0:
            return None
        best_other = None
        best_sim = -1.0
        for other_slug, vecs in gallery_vecs_by_teacher.items():
            if other_slug == tslug or other_slug.startswith("unknown_") or other_slug.startswith("lay_speaker_"):
                continue
            for ov in vecs:
                sim = float(np.dot(emb_normed, ov))
                if sim > best_sim:
                    best_sim = sim
                    best_other = other_slug
        if best_other is not None and best_sim >= cross_teacher_threshold:
            return best_other, best_sim
        return None

    def _select_best_clip(
        audio_f: Path,
        dur: float,
        candidate_times: List[float],
        teacher_slug: str,
    ) -> Tuple[Optional[torch.Tensor], float, float, Optional[np.ndarray]]:
        best_waveform: Optional[torch.Tensor] = None
        best_emb: Optional[np.ndarray] = None
        best_energy = -1.0
        best_start_t = candidate_times[0] if candidate_times else 180.0
        best_speech_sec = 0.0
        min_fast_accept_sec = min(sample_duration_sec * 0.75, 8.0)

        for cand_t in candidate_times:
            clip_wave, speech_sec, mean_energy, max_energy = _extract_active_speech_clip(
                audio_f,
                dur=dur,
                cand_t=cand_t,
                target_duration_sec=sample_duration_sec,
                vad_trim=vad_trim,
            )
            if clip_wave is None or mean_energy < 0.008 or max_energy < 0.04:
                continue

            if min_clip_purity > 0.0:
                purity = _score_clip_purity(clip_wave, active_encoder)
                if purity < min_clip_purity:
                    logger.debug(
                        f"Rejected impure clip {audio_f.name}@{cand_t:.0f}s "
                        f"(min sub-window sim {purity:.3f} < {min_clip_purity:.2f})."
                    )
                    continue

            emb = np.asarray(active_encoder.encode_waveform(clip_wave), dtype=np.float32).reshape(-1)
            emb_norm = float(np.linalg.norm(emb))
            if emb_norm <= 0.0:
                continue
            emb_u = emb / emb_norm

            # Guard against MC/host intro speech on early offsets
            if intro_guard_sec > 0.0 and cand_t < intro_guard_sec and dur >= 720.0:
                anchor = _get_mid_anchor_vec(audio_f, dur)
                if anchor is not None and float(np.dot(emb_u, anchor)) < 0.45:
                    logger.debug(
                        f"Rejected intro-speech clip {audio_f.name}@{cand_t:.0f}s "
                        f"(diverges from mid-talk anchor)."
                    )
                    continue

            # Guard against host/co-speaker voice collision with another enrolled teacher
            collision = _collides_with_other_teacher(teacher_slug, emb_u)
            if collision is not None:
                logger.warning(
                    f"Rejected colliding clip {audio_f.name}@{cand_t:.0f}s for '{teacher_slug}' "
                    f"(sim={collision[1]:.3f} >= {cross_teacher_threshold:.2f} with '{collision[0]}')."
                )
                continue

            enough_speech = (speech_sec >= min_fast_accept_sec) if vad_trim else True
            if enough_speech and mean_energy >= 0.012 and max_energy >= 0.06:
                return clip_wave, cand_t, speech_sec, emb

            if mean_energy > best_energy:
                best_energy = mean_energy
                best_waveform = clip_wave
                best_emb = emb
                best_start_t = cand_t
                best_speech_sec = speech_sec

        if best_waveform is None or best_energy < 0.008:
            return None, 0.0, 0.0, None
        return best_waveform, best_start_t, best_speech_sec, best_emb

    era_files: Dict[Tuple[str, str], List[Tuple[Path, str]]] = {}
    dur_cache: Dict[Path, float] = {}

    def _talk_priority(fname: str) -> int:
        lname = fname.lower()
        if re.search(r"(?:^|_)(?:q_a|qa|interview|panel|discussion|conversation|and|with)(?:_|\.|$)", lname):
            return 2
        if "guided_meditation" in lname:
            return 1
        return 0

    # Enroll teachers with the most solo talks first so MCs/hosts populate the collision gallery early
    sorted_teacher_items = sorted(
        teacher_files.items(),
        key=lambda kv: (-len(kv[1]), kv[0]),
    )

    # Pass 1: Cross-file diversity (at most 1 clip per audio file)
    for tslug, files in sorted_teacher_items:
        files_sorted = sorted(
            files,
            key=lambda item: (_talk_priority(item[0].name), item[0].name),
        )
        for audio_f, display_name in files_sorted:
            year_val = None
            for part in audio_f.parts:
                if part.isdigit() and len(part) == 4:
                    year_val = int(part)
                    break
            if not year_val:
                year_val = 2010

            rec_year = extract_recording_year(audio_f.name, fallback_year=year_val)
            era = determine_era(rec_year)
            cluster_key = (tslug, era)
            era_files.setdefault(cluster_key, []).append((audio_f, display_name))

            current_count = counts.get(cluster_key, 0)
            if current_count >= samples_per_teacher_era:
                continue
            if (tslug, audio_f.name) in existing_sources:
                continue

            try:
                info = get_audio_info(audio_f)
                dur = float(info["duration"])
                dur_cache[audio_f] = dur
                if dur < 30.0:
                    continue

                if _talk_priority(audio_f.name) >= 2 and dur >= 900.0:
                    candidate_times = [600.0, 900.0, 1200.0, 480.0, 300.0, 240.0, 180.0]
                else:
                    candidate_times = [180.0, 240.0, 300.0, 420.0, 600.0, 120.0, 60.0]
                best_waveform, best_start_t, best_speech_sec, emb = _select_best_clip(
                    audio_f, dur, candidate_times, teacher_slug=tslug
                )
                if best_waveform is None or emb is None:
                    continue

                end_t = best_start_t + (best_speech_sec if best_speech_sec > 0 else sample_duration_sec)

                db.insert_voiceprint(
                    teacher_slug=tslug,
                    display_name=display_name,
                    era=era,
                    role=role_map.get(tslug, "monastic_primary"),
                    source_file=audio_f.name,
                    start_sec=best_start_t,
                    end_sec=end_t,
                    embedding=emb,
                )

                emb_n = float(np.linalg.norm(emb))
                if emb_n > 0.0:
                    gallery_vecs_by_teacher.setdefault(tslug, []).append(emb / emb_n)
                counts[cluster_key] = current_count + 1
                existing_sources.add((tslug, audio_f.name))
                enrolled_offsets.setdefault((tslug, audio_f.name), []).append(best_start_t)
                total_added += 1
            except Exception as e:
                logger.debug(f"Error processing {audio_f.name}: {e}")

    # Pass 2: Multi-offset stabilization for rare (teacher, era) clusters with < min_samples_rare_teacher
    rare_target = min(max(1, int(min_samples_rare_teacher)), int(samples_per_teacher_era))
    if rare_target > 1:
        extra_offsets = [480.0, 900.0, 1320.0, 1800.0, 720.0, 1080.0, 1500.0]
        for cluster_key, cluster_list in era_files.items():
            tslug, era = cluster_key
            while counts.get(cluster_key, 0) < rare_target:
                added_in_round = False
                for audio_f, display_name in cluster_list:
                    if counts.get(cluster_key, 0) >= rare_target:
                        break
                    try:
                        dur = dur_cache.get(audio_f)
                        if dur is None:
                            dur = float(get_audio_info(audio_f)["duration"])
                            dur_cache[audio_f] = dur
                        if dur < 120.0:
                            continue

                        prior_offs = enrolled_offsets.get((tslug, audio_f.name), [])
                        valid_offs = [
                            t for t in extra_offsets
                            if t + min(sample_duration_sec, 6.0) < dur - 5.0
                            and all(abs(t - p) >= 60.0 for p in prior_offs)
                        ]
                        if not valid_offs:
                            continue

                        best_waveform, best_start_t, best_speech_sec, emb = _select_best_clip(
                            audio_f, dur, valid_offs, teacher_slug=tslug
                        )
                        if best_waveform is None or emb is None:
                            continue

                        end_t = best_start_t + (best_speech_sec if best_speech_sec > 0 else sample_duration_sec)

                        db.insert_voiceprint(
                            teacher_slug=tslug,
                            display_name=display_name,
                            era=era,
                            role=role_map.get(tslug, "monastic_primary"),
                            source_file=audio_f.name,
                            start_sec=best_start_t,
                            end_sec=end_t,
                            embedding=emb,
                        )
                        emb_n = float(np.linalg.norm(emb))
                        if emb_n > 0.0:
                            gallery_vecs_by_teacher.setdefault(tslug, []).append(emb / emb_n)
                        counts[cluster_key] = counts.get(cluster_key, 0) + 1
                        enrolled_offsets.setdefault((tslug, audio_f.name), []).append(best_start_t)
                        total_added += 1
                        added_in_round = True
                    except Exception as e:
                        logger.debug(f"Error extracting multi-offset clip for {audio_f.name}: {e}")
                if not added_in_round:
                    break

    pruned = sanitize_and_prune_voiceprints(db_path=db_path)
    logger.info(f"[✓] Voiceprint bootstrap complete: {total_added} added, {pruned} outliers/duplicates pruned.")
    return total_added - pruned


def sanitize_and_prune_voiceprints(
    db_path: Path | str = VOICEPRINTS_DB_PATH,
    min_peer_similarity: float = 0.32,
) -> int:
    """
    Sanitizes `voiceprints.db` in place:
    1. Normalizes legacy teacher slugs (e.g. `ajahn_sujato` -> `bhante_sujato`).
    2. Corrects `era` tags on backfilled recordings using `extract_recording_year(source_file)`.
    3. Removes exact duplicate `(teacher_slug, source_file, start_sec)` rows.
    4. Removes contaminated/outlier voiceprints in clusters (n >= 3) whose mean cosine
       similarity to their teacher peers falls below `min_peer_similarity` while the
       cluster medoid is well-formed (>= 0.45).
    Returns the number of pruned/deduplicated rows.
    """
    db_p = Path(db_path)
    if not db_p.exists():
        return 0

    removed_ids = set()
    db = VoiceprintDatabase(db_p)
    with db.connection() as conn:
        rows = conn.execute("SELECT * FROM voiceprints ORDER BY id ASC;").fetchall()

        # 1. Normalize slugs, fix eras from source_file recording year, and find exact duplicates
        seen_keys = set()
        for r in rows:
            rid = r["id"]
            slug = r["teacher_slug"]
            display = r["display_name"]
            if slug in LEGACY_SLUG_MAP:
                slug, display = LEGACY_SLUG_MAP[slug]
                conn.execute(
                    "UPDATE voiceprints SET teacher_slug = ?, display_name = ? WHERE id = ?;",
                    (slug, display, rid),
                )

            src = r["source_file"]
            rec_year = extract_recording_year(src, fallback_year=0)
            if rec_year >= 1990:
                true_era = determine_era(rec_year)
                if true_era != r["era"]:
                    conn.execute("UPDATE voiceprints SET era = ? WHERE id = ?;", (true_era, rid))

            dedup_key = (slug, src, round(float(r["start_sec"]), 1))
            if dedup_key in seen_keys:
                removed_ids.add(rid)
            else:
                seen_keys.add(dedup_key)

        if removed_ids:
            conn.executemany("DELETE FROM voiceprints WHERE id = ?;", [(i,) for i in removed_ids])

        # 2. Intra-teacher medoid outlier pruning
        rows = conn.execute("SELECT * FROM voiceprints ORDER BY id ASC;").fetchall()
        by_teacher: Dict[str, List[Tuple[int, np.ndarray]]] = {}
        for r in rows:
            vec = np.frombuffer(r["embedding"], dtype=np.float32)
            norm = np.linalg.norm(vec)
            v_normed = vec / norm if norm > 0 else vec
            by_teacher.setdefault(r["teacher_slug"], []).append((r["id"], v_normed))

        outlier_ids = []
        for slug, items in by_teacher.items():
            if len(items) < 3:
                continue
            vecs = np.array([x[1] for x in items])
            sim_mat = vecs @ vecs.T
            n = len(items)
            peer_means = [
                float(np.mean([sim_mat[i, j] for j in range(n) if i != j]))
                for i in range(n)
            ]
            max_peer_mean = max(peer_means)
            # Only prune if the teacher has a coherent core (best sample >= 0.35 peer sim)
            if max_peer_mean < 0.30:
                continue
            for i, (rid, _) in enumerate(items):
                if peer_means[i] < min_peer_similarity and (max_peer_mean - peer_means[i]) >= 0.14:
                    outlier_ids.append(rid)

        if outlier_ids:
            conn.executemany("DELETE FROM voiceprints WHERE id = ?;", [(i,) for i in outlier_ids])
        conn.commit()

    return len(removed_ids) + len(outlier_ids)


def inspect_unknown_audio(
    archive_dir: Path | str = ARCHIVE_DIR,
    threshold: float = 0.40,
    stride_sec: float = 20.0,
    max_scan_sec: float = 300.0,
    limit: Optional[int] = None,
    device: str = "cuda:0",
    update_db: bool = True,
    feed: str = DEFAULT_FEED,
    trans_db=None,
    vp_db: Optional[VoiceprintDatabase] = None,
    encoder: Optional[SpeakerEncoder] = None,
    profiler=None,
) -> List[Dict]:
    """
    Scans archive audio files where the teacher is unknown, extracts speaker embeddings
    using ECAPA-TDNN, compares against the reference voiceprint gallery, and associates
    identified teachers in dhamma_transcripts.db scoped to `feed`.
    """
    from deeper_dhamma.storage import TranscriptDatabase
    from deeper_dhamma.profiler import SpeakerProfiler

    active_trans_db = trans_db if trans_db is not None else TranscriptDatabase()
    active_trans_db.index_archive_audio_files(archive_dir, feed=feed)
    archive_id = active_trans_db.get_archive_id(feed)

    with active_trans_db._get_connection() as conn:
        rows = conn.execute(
            """
            SELECT id, title, year
            FROM episodes
            WHERE archive_id = ?
              AND (
                    primary_teacher = 'unknown_teacher'
                 OR identified_teachers = 'Unknown Teacher'
                 OR identified_teachers IS NULL
              )
            ORDER BY year ASC, title ASC;
            """,
            (archive_id,),
        ).fetchall()
        unknown_candidates = [dict(r) for r in rows]

    if not unknown_candidates:
        logger.info("[✓] No unknown audio files found in database.")
        return []

    if limit:
        unknown_candidates = unknown_candidates[:limit]

    logger.info(f"[*] Initializing SpeakerEncoder on {device}...")
    active_vp_db = vp_db if vp_db is not None else VoiceprintDatabase()
    active_encoder = encoder if encoder is not None else SpeakerEncoder(device=device)
    active_profiler = profiler if profiler is not None else SpeakerProfiler(active_vp_db, active_encoder)
    existing_unk_slugs = (
        active_trans_db.get_unknown_speaker_slugs()
        if hasattr(active_trans_db, "get_unknown_speaker_slugs")
        else set()
    )

    results = []
    for ep in unknown_candidates:
        ep_id = ep["id"]
        filepath_str = active_trans_db.pipeline_db.get_filepath(ep_id, archive_root_slug=feed)
        file_path = Path(filepath_str) if filepath_str else None

        if not file_path or not file_path.exists():
            matches = list(Path(archive_dir).rglob(f"{ep_id}.*"))
            if matches:
                file_path = matches[0]

        if not file_path or not file_path.exists():
            continue

        era = determine_era(ep.get("year", 2010) or 2010)
        try:
            profile = active_profiler.profile_audio(
                file_path,
                stride_sec=stride_sec,
                window_sec=3.0,
                era=era,
                max_scan_duration_sec=max_scan_sec,
                auto_enroll_unknowns=bool(update_db),
                existing_unknown_slugs=existing_unk_slugs,
            )
        except Exception as e:
            logger.warning(f"Error profiling {file_path.name}: {e}")
            continue

        ranked = profile.get("ranked_speakers", [])
        identified_speaker = None
        confidence = 0.0
        share = 0.0

        for spk in ranked:
            slug = spk.get("slug", "")
            if slug and not slug.startswith("unregistered_speaker"):
                if spk.get("confidence", 0.0) >= threshold:
                    identified_speaker = spk
                    confidence = float(spk["confidence"])
                    share = float(spk["share"])
                    break

        detection_source = "voiceprint"
        if not identified_speaker:
            fn_slug, fn_display = identify_primary_teacher(file_path.name)
            if fn_slug != "unknown_teacher":
                identified_speaker = {
                    "slug": fn_slug,
                    "display_name": fn_display,
                    "confidence": 1.0,
                    "share": 1.0,
                }
                confidence = 1.0
                share = 1.0
                detection_source = "filename_pattern"

        item_result = {
            "episode_id": ep_id,
            "filename": file_path.name,
            "year": ep.get("year"),
            "identified": identified_speaker is not None,
            "teacher_slug": identified_speaker["slug"] if identified_speaker else "unknown_teacher",
            "display_name": identified_speaker["display_name"] if identified_speaker else "Unknown Teacher",
            "confidence": confidence,
            "share": share,
            "is_multi_speaker": profile.get("is_multi_speaker", False),
            "all_speakers": ranked,
            "detection_source": detection_source,
        }
        results.append(item_result)

        if identified_speaker and update_db:
            active_trans_db.associate_teacher(
                episode_id=ep_id,
                teacher_slug=identified_speaker["slug"],
                detection_source=detection_source,
                confidence=confidence,
                share=share,
            )
            with active_trans_db._get_connection() as conn:
                with conn:
                    speaker_id = active_trans_db._ensure_speaker_id(
                        conn,
                        identified_speaker["slug"],
                        identified_speaker["display_name"],
                        default_role=identified_speaker.get("role"),
                    )
                    conn.execute(
                        """
                        UPDATE episodes
                        SET primary_teacher = ?,
                            primary_teacher_id = ?,
                            primary_display = ?,
                            identified_teachers = CASE
                                WHEN identified_teachers IS NULL
                                  OR identified_teachers = ''
                                  OR identified_teachers = 'Unknown Teacher'
                                THEN ?
                                ELSE identified_teachers
                            END
                        WHERE id = ?;
                        """,
                        (
                            identified_speaker["slug"],
                            speaker_id,
                            identified_speaker["display_name"],
                            identified_speaker["display_name"],
                            ep_id,
                        ),
                    )

    return results


def ensure_voiceprints_ready(
    archive_dir: Path | str = ARCHIVE_DIR,
    feed: str = DEFAULT_FEED,
    voiceprint_db: Optional[VoiceprintDatabase] = None,
    trans_db=None,
    encoder: Optional[SpeakerEncoder] = None,
    profiler=None,
    samples_per_teacher_era: int = 6,
    sample_duration_sec: float = 12.0,
    vad_trim: bool = True,
    min_samples_rare_teacher: int = 3,
    min_clip_purity: float = 0.40,
    threshold: float = 0.40,
    stride_sec: float = 20.0,
    max_scan_sec: float = 300.0,
    device: str = "cuda:0",
) -> Dict[str, Any]:
    """
    Ensures reference voiceprints and unknown-speaker DB identification have run for `feed`
    whenever the gallery is empty, new audio files arrived, or `KNOWN_TEACHERS` changed.
    """
    archive_p = Path(archive_dir)
    if not archive_p.exists():
        return {
            "skipped": True,
            "reason": "archive_dir_missing",
            "already_ready": False,
            "ran_bootstrap": False,
            "ran_inspect_unknown": False,
            "voiceprints_added": 0,
            "unknowns_inspected": 0,
            "unknowns_resolved": 0,
        }

    archive_files = discover_audio_files(archive_p)
    if not archive_files:
        return {
            "skipped": True,
            "reason": "no_audio_files",
            "already_ready": False,
            "ran_bootstrap": False,
            "ran_inspect_unknown": False,
            "voiceprints_added": 0,
            "unknowns_inspected": 0,
            "unknowns_resolved": 0,
        }

    active_vp_db = voiceprint_db if voiceprint_db is not None else VoiceprintDatabase()
    teachers_sig = compute_known_teachers_signature()
    total_vps = active_vp_db.count_voiceprints()
    state = active_vp_db.get_archive_state(feed)

    if (
        total_vps > 0
        and state is not None
        and state.get("teachers_signature") == teachers_sig
        and int(state.get("audio_file_count", -1)) == len(archive_files)
        and state.get("unknown_inspected_at")
    ):
        return {
            "skipped": False,
            "already_ready": True,
            "ran_bootstrap": False,
            "ran_inspect_unknown": False,
            "voiceprints_added": 0,
            "unknowns_inspected": 0,
            "unknowns_resolved": 0,
        }

    active_encoder = encoder if encoder is not None else SpeakerEncoder(device=device)

    logger.info(f"[*] Preparing voiceprint gallery for '{feed}' ({len(archive_files)} audio files)...")
    added = bootstrap_voiceprints(
        archive_dir=archive_p,
        db_path=active_vp_db.db_path,
        samples_per_teacher_era=samples_per_teacher_era,
        sample_duration_sec=sample_duration_sec,
        device=device,
        clear_existing=False,
        encoder=active_encoder,
        vad_trim=vad_trim,
        min_samples_rare_teacher=min_samples_rare_teacher,
        min_clip_purity=min_clip_purity,
    )
    active_vp_db.invalidate_cache()

    inspect_results = inspect_unknown_audio(
        archive_dir=archive_p,
        threshold=threshold,
        stride_sec=stride_sec,
        max_scan_sec=max_scan_sec,
        device=device,
        update_db=True,
        feed=feed,
        trans_db=trans_db,
        vp_db=active_vp_db,
        encoder=active_encoder,
        profiler=profiler,
    )
    resolved_count = sum(1 for r in inspect_results if r.get("identified"))
    now_iso = datetime.now(timezone.utc).isoformat()
    active_vp_db.upsert_archive_state(
        archive_slug=feed,
        archive_dir=archive_p,
        teachers_signature=teachers_sig,
        audio_file_count=len(archive_files),
        enrolled_teachers=active_vp_db.count_teachers(),
        unknown_inspected_at=now_iso,
    )

    return {
        "skipped": False,
        "already_ready": False,
        "ran_bootstrap": True,
        "ran_inspect_unknown": True,
        "voiceprints_added": int(added),
        "unknowns_inspected": len(inspect_results),
        "unknowns_resolved": resolved_count,
    }
