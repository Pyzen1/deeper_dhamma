"""
Unified SQLite Canonical Storage & On-Demand Format Exporter.
"""

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import logging
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Set, Tuple, Union

from deeper_dhamma.config import (
    ARCHIVE_DIR,
    DEFAULT_FEED,
    PIPELINE_DB_PATH,
    PODCAST_FEEDS,
    TRANSCRIPTS_DB_PATH,
    get_feed_config,
)

logger = logging.getLogger("storage")

SEARCH_STOPWORDS = frozenset({
    "a", "about", "after", "all", "also", "am", "an", "and", "any", "are", "as", "at",
    "be", "been", "being", "but", "by",
    "can", "could",
    "did", "do", "does", "doing", "down",
    "for", "from",
    "had", "has", "have", "having", "he", "her", "here", "hers", "him", "his", "how",
    "if", "in", "into", "is", "it", "its",
    "just",
    "like",
    "me", "more", "most", "my",
    "no", "nor", "not", "now",
    "of", "on", "only", "or", "other", "our", "ours", "out", "over",
    "same", "she", "should", "so", "some", "such",
    "than", "that", "the", "their", "them", "then", "there", "these", "they", "this", "those", "through", "to", "too",
    "under", "up",
    "very",
    "was", "we", "were", "what", "when", "where", "which", "while", "who", "whom", "why", "will", "with", "would",
    "you", "your", "yours",
})


def _to_prefix_term(word: str) -> str:
    """Appends FTS5 prefix wildcard only to non-numeric tokens of length >= 3."""
    return f"{word}*" if len(word) >= 3 and not word.isdigit() else word


def format_timestamp_hhmmss(seconds: float) -> str:
    """Formats seconds into HH:MM:SS or MM:SS."""
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def format_timestamp_vtt(seconds: float) -> str:
    """Formats seconds into WebVTT timestamp: HH:MM:SS.mmm with exact carry-over."""
    total_ms = max(0, int(round(float(seconds) * 1000)))
    hrs, rem_ms = divmod(total_ms, 3_600_000)
    mins, rem_ms = divmod(rem_ms, 60_000)
    secs, ms = divmod(rem_ms, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d}.{ms:03d}"


def compute_transcript_sha256(segments: List[Dict]) -> str:
    """Computes a deterministic SHA-256 digest over transcript segment content."""
    normalized = [
        [
            round(float(seg.get("start_sec", seg.get("start", 0.0))), 3),
            round(float(seg.get("end_sec", seg.get("end", 0.0))), 3),
            str(seg.get("speaker_slug", seg.get("speaker", "unknown"))).strip(),
            str(seg.get("speaker_display", seg.get("speaker", "Unknown"))).strip(),
            str(seg.get("text", "")).strip(),
        ]
        for seg in (segments or [])
    ]
    payload = json.dumps(normalized, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def format_transcript_version_label(data: Dict) -> str:
    """Formats a human-readable transcript version string with date and short hash."""
    ver = max(1, int(data.get("transcript_version") or 1))
    updated_raw = str(data.get("transcript_updated_at") or data.get("created_at") or "").strip()
    updated_date = updated_raw[:10] if len(updated_raw) >= 10 else ""
    short_hash = str(data.get("content_sha256") or "").strip()[:8]
    parts = []
    if updated_date:
        parts.append(f"updated {updated_date}")
    if short_hash:
        parts.append(f"sha256:{short_hash}")
    return f"v{ver} ({', '.join(parts)})" if parts else f"v{ver}"


def format_export_filename(episode_id: str, transcript_version: Optional[int], ext: str) -> str:
    """Builds a version-tagged export filename such as '<id>_v1.md'."""
    ver = max(1, int(transcript_version or 1))
    clean_ext = ext if ext.startswith(".") else f".{ext}"
    return f"{episode_id}_v{ver}{clean_ext}"


class PipelineStateDatabase:
    """
    Manages local operational state, normalized archive root/file records, transcription
    progress tracking, raw ASR baselines, and pipeline error history in
    `databases/pipeline_state.db` so `dhamma_transcripts.db` remains pure domain data.
    """

    def __init__(self, db_path: Union[Path, str] = PIPELINE_DB_PATH):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _get_connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        try:
            yield conn
        finally:
            conn.close()

    connection = _get_connection

    @staticmethod
    def _normalize_root_path(root_path: Union[Path, str]) -> str:
        raw = str(root_path or "").strip()
        if raw in ("", "/", "\\"):
            return raw
        if len(raw) == 3 and raw[1:] in (":/", ":\\"):
            return raw[:2] + "\\"
        return raw.rstrip("\\/")

    @staticmethod
    def _split_unregistered_filepath(raw_fp: str) -> Tuple[str, str]:
        last_sep = max(raw_fp.rfind("/"), raw_fp.rfind("\\"))
        if last_sep == -1:
            return "", raw_fp
        if last_sep == 0:
            return raw_fp[0], raw_fp[1:]
        if last_sep == 2 and len(raw_fp) > 2 and raw_fp[1] == ":":
            return raw_fp[:3], raw_fp[3:]
        return raw_fp[:last_sep], raw_fp[last_sep + 1 :]

    def _seed_default_archive_roots(self, conn: sqlite3.Connection) -> None:
        for slug, cfg in PODCAST_FEEDS.items():
            default_root = self._normalize_root_path(cfg["archive_dir"])
            if default_root:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO archive_roots (slug, root_path)
                    VALUES (?, ?);
                    """,
                    (slug, default_root),
                )

    def _create_indexes_and_views(self, conn: sqlite3.Connection) -> None:
        conn.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_archive_files_stem
                ON archive_files(filename_stem);
            CREATE INDEX IF NOT EXISTS idx_archive_files_root
                ON archive_files(archive_root_id);

            CREATE INDEX IF NOT EXISTS idx_episode_states_file
                ON episode_states(archive_file_id);
            CREATE INDEX IF NOT EXISTS idx_episode_states_transcribed
                ON episode_states(is_transcribed);
            CREATE INDEX IF NOT EXISTS idx_episode_states_excluded
                ON episode_states(is_excluded);
            CREATE INDEX IF NOT EXISTS idx_episode_states_asr_ver
                ON episode_states(asr_pipeline_version);

            CREATE INDEX IF NOT EXISTS idx_peh_state_op_status
                ON pipeline_error_history(episode_state_id, operation, status);
            CREATE INDEX IF NOT EXISTS idx_peh_status
                ON pipeline_error_history(status);

            DROP VIEW IF EXISTS v_pipeline_error_history;
            DROP VIEW IF EXISTS v_episode_raw_asr;
            DROP VIEW IF EXISTS v_episode_states;
            DROP VIEW IF EXISTS v_archive_files;

            CREATE VIEW v_archive_files AS
            SELECT
                af.id,
                af.archive_root_id,
                ar.slug AS archive_root_slug,
                ar.root_path,
                af.relative_path,
                af.filename_stem,
                CASE
                    WHEN ar.root_path = '' THEN af.relative_path
                    WHEN substr(ar.root_path, -1) IN ('/', '\\') THEN ar.root_path || af.relative_path
                    WHEN instr(ar.root_path, '\\') > 0 THEN ar.root_path || '\\' || af.relative_path
                    ELSE ar.root_path || '/' || af.relative_path
                END AS filepath,
                af.created_at
            FROM archive_files af
            JOIN archive_roots ar ON ar.id = af.archive_root_id;

            CREATE VIEW v_episode_states AS
            SELECT
                es.id,
                es.episode_uid,
                es.title,
                es.archive_file_id,
                vaf.archive_root_id,
                vaf.archive_root_slug,
                vaf.root_path,
                vaf.relative_path,
                vaf.filepath,
                vaf.filename_stem,
                es.year,
                es.is_transcribed,
                es.is_excluded,
                es.exclusion_reason,
                es.last_error,
                es.last_error_at,
                es.last_error_op,
                es.asr_pipeline_version,
                es.asr_metadata_json,
                es.updated_at
            FROM episode_states es
            LEFT JOIN v_archive_files vaf ON vaf.id = es.archive_file_id;

            CREATE VIEW v_episode_raw_asr AS
            SELECT
                r.id,
                r.episode_state_id,
                es.episode_uid,
                r.raw_segments_zlib,
                r.updated_at
            FROM episode_raw_asr r
            JOIN episode_states es ON es.id = r.episode_state_id;

            CREATE VIEW v_pipeline_error_history AS
            SELECT
                h.id,
                h.episode_state_id,
                ves.episode_uid,
                ves.title,
                ves.year,
                ves.filepath,
                ves.filename_stem,
                h.operation,
                h.error_code,
                h.error_message,
                h.status,
                h.resolution,
                h.detected_at,
                h.resolved_at
            FROM pipeline_error_history h
            JOIN v_episode_states ves ON ves.id = h.episode_state_id;
            """
        )

    def _get_or_create_archive_file(
        self,
        conn: sqlite3.Connection,
        filepath: Optional[str],
    ) -> Optional[int]:
        raw_fp = str(filepath or "").strip()
        if not raw_fp:
            return None

        roots = conn.execute(
            "SELECT id, root_path FROM archive_roots ORDER BY LENGTH(root_path) DESC, id ASC;"
        ).fetchall()

        raw_norm = raw_fp.replace("/", "\\")
        cmp_raw = raw_norm.lower() if sys.platform == "win32" else raw_norm

        matched_root_id: Optional[int] = None
        rel_path: Optional[str] = None

        for r in roots:
            r_root = r["root_path"]
            if r_root == "":
                if "/" not in raw_fp and "\\" not in raw_fp:
                    matched_root_id = int(r["id"])
                    rel_path = raw_fp
                    break
                continue

            if r_root == "/" and raw_fp.startswith("/"):
                matched_root_id = int(r["id"])
                rel_path = raw_fp[1:]
                break

            root_norm = r_root.replace("/", "\\").rstrip("\\")
            if not root_norm:
                continue
            cmp_root = root_norm.lower() if sys.platform == "win32" else root_norm

            if cmp_raw == cmp_root or cmp_raw.startswith(cmp_root + "\\"):
                matched_root_id = int(r["id"])
                rel_raw = raw_fp[len(root_norm) :].lstrip("\\/")
                if "\\" in r_root:
                    rel_path = rel_raw.replace("/", "\\")
                else:
                    rel_path = rel_raw.replace("\\", "/")
                break

        if matched_root_id is None or rel_path is None:
            parent_root, rel_part = self._split_unregistered_filepath(raw_fp)
            slug = (
                "local_relative"
                if parent_root == ""
                else f"ext_{hashlib.sha1(parent_root.encode('utf-8')).hexdigest()[:10]}"
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO archive_roots (slug, root_path)
                VALUES (?, ?);
                """,
                (slug, parent_root),
            )
            row_r = conn.execute(
                "SELECT id FROM archive_roots WHERE root_path = ? LIMIT 1;",
                (parent_root,),
            ).fetchone()
            matched_root_id = int(row_r["id"])
            rel_path = rel_part

        stem = Path(raw_fp).stem
        conn.execute(
            """
            INSERT OR IGNORE INTO archive_files (archive_root_id, relative_path, filename_stem)
            VALUES (?, ?, ?);
            """,
            (matched_root_id, rel_path, stem),
        )
        row_f = conn.execute(
            """
            SELECT id FROM archive_files
            WHERE archive_root_id = ? AND relative_path = ?
            LIMIT 1;
            """,
            (matched_root_id, rel_path),
        ).fetchone()
        return int(row_f["id"])

    def _ensure_episode_state_id(self, conn: sqlite3.Connection, episode_uid: str) -> int:
        row = conn.execute(
            "SELECT id FROM episode_states WHERE episode_uid = ? LIMIT 1;",
            (episode_uid,),
        ).fetchone()
        if row:
            return int(row["id"])
        cur = conn.execute(
            "INSERT INTO episode_states (episode_uid) VALUES (?);",
            (episode_uid,),
        )
        return int(cur.lastrowid)

    def register_archive_root(self, slug: str, root_path: Union[Path, str]) -> int:
        """
        Registers or relocates a canonical archive root directory by unique slug.
        Relocating an existing slug automatically updates all paths exposed by
        `v_archive_files`, `v_episode_states`, and `v_pipeline_error_history`.
        """
        clean_slug = str(slug or "").strip()
        if not clean_slug:
            raise ValueError("Archive root slug cannot be empty.")
        norm_root = self._normalize_root_path(root_path)
        with self._get_connection() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO archive_roots (slug, root_path)
                    VALUES (?, ?)
                    ON CONFLICT(slug) DO UPDATE SET
                        root_path = excluded.root_path;
                    """,
                    (clean_slug, norm_root),
                )
                row = conn.execute(
                    "SELECT id FROM archive_roots WHERE slug = ? LIMIT 1;",
                    (clean_slug,),
                ).fetchone()
                return int(row["id"])

    def list_archive_roots(self) -> List[Dict[str, Any]]:
        """Returns all registered archive root directories."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT id, slug, root_path, created_at FROM archive_roots ORDER BY id ASC;"
            ).fetchall()
            return [dict(r) for r in rows]

    def _migrate_legacy_schema(self, conn: sqlite3.Connection) -> None:
        """
        Idempotently migrates legacy denormalized `pipeline_state.db` tables
        (`episode_states.filepath`, `episode_raw_asr.episode_uid`,
        `pipeline_error_history.episode_uid/filepath`) into the normalized FK schema.
        """
        existing_tables = {
            r[0]
            for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table';"
            ).fetchall()
        }
        es_cols = (
            {r[1] for r in conn.execute("PRAGMA table_info(episode_states);").fetchall()}
            if "episode_states" in existing_tables
            else set()
        )
        raw_cols = (
            {r[1] for r in conn.execute("PRAGMA table_info(episode_raw_asr);").fetchall()}
            if "episode_raw_asr" in existing_tables
            else set()
        )
        peh_cols = (
            {r[1] for r in conn.execute("PRAGMA table_info(pipeline_error_history);").fetchall()}
            if "pipeline_error_history" in existing_tables
            else set()
        )

        conn.commit()
        conn.execute("PRAGMA foreign_keys = OFF;")
        try:
            with conn:
                conn.executescript(
                    """
                    DROP VIEW IF EXISTS v_pipeline_error_history;
                    DROP VIEW IF EXISTS v_episode_raw_asr;
                    DROP VIEW IF EXISTS v_episode_states;
                    DROP VIEW IF EXISTS v_archive_files;

                    CREATE TABLE IF NOT EXISTS archive_roots (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        slug TEXT UNIQUE NOT NULL,
                        root_path TEXT UNIQUE NOT NULL,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP
                    );

                    CREATE TABLE IF NOT EXISTS archive_files (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        archive_root_id INTEGER NOT NULL REFERENCES archive_roots(id) ON DELETE RESTRICT,
                        relative_path TEXT NOT NULL,
                        filename_stem TEXT NOT NULL,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(archive_root_id, relative_path)
                    );
                    """
                )
                self._seed_default_archive_roots(conn)

                conn.executescript(
                    """
                    DROP TABLE IF EXISTS pipeline_error_history_new;
                    DROP TABLE IF EXISTS episode_raw_asr_new;
                    DROP TABLE IF EXISTS episode_states_new;

                    CREATE TABLE episode_states_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        episode_uid TEXT UNIQUE NOT NULL,
                        title TEXT,
                        archive_file_id INTEGER REFERENCES archive_files(id) ON DELETE SET NULL,
                        year INTEGER,
                        is_transcribed INTEGER DEFAULT 0,
                        is_excluded INTEGER DEFAULT 0,
                        exclusion_reason TEXT,
                        last_error TEXT,
                        last_error_at TEXT,
                        last_error_op TEXT,
                        asr_pipeline_version TEXT,
                        asr_metadata_json TEXT,
                        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                    );

                    CREATE TABLE episode_raw_asr_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        episode_state_id INTEGER UNIQUE NOT NULL REFERENCES episode_states(id) ON DELETE CASCADE,
                        raw_segments_zlib BLOB NOT NULL,
                        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                    );

                    CREATE TABLE pipeline_error_history_new (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        episode_state_id INTEGER NOT NULL REFERENCES episode_states(id) ON DELETE CASCADE,
                        operation TEXT NOT NULL,
                        error_code TEXT,
                        error_message TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'active',
                        resolution TEXT,
                        detected_at TEXT NOT NULL,
                        resolved_at TEXT
                    );
                    """
                )

                # 1. Migrate episode_states rows
                uid_to_state_id: Dict[str, int] = {}
                uid_has_file: Dict[str, bool] = {}
                if "episode_states" in existing_tables:
                    has_fp = "filepath" in es_cols
                    has_af_id = "archive_file_id" in es_cols
                    fp_expr = "filepath" if has_fp else "NULL AS filepath"
                    af_expr = "archive_file_id" if has_af_id else "NULL AS archive_file_id"
                    excl_expr = "COALESCE(is_excluded, 0)" if "is_excluded" in es_cols else "0"
                    excl_reason_expr = "exclusion_reason" if "exclusion_reason" in es_cols else "NULL"
                    asr_ver_expr = "asr_pipeline_version" if "asr_pipeline_version" in es_cols else "NULL"
                    asr_meta_expr = "asr_metadata_json" if "asr_metadata_json" in es_cols else "NULL"

                    old_states = conn.execute(
                        f"""
                        SELECT id, episode_uid, title, {fp_expr}, {af_expr}, year,
                               COALESCE(is_transcribed, 0) AS is_transcribed,
                               {excl_expr} AS is_excluded,
                               {excl_reason_expr} AS exclusion_reason,
                               last_error, last_error_at, last_error_op,
                               {asr_ver_expr} AS asr_pipeline_version,
                               {asr_meta_expr} AS asr_metadata_json,
                               updated_at
                        FROM episode_states
                        ORDER BY id ASC;
                        """
                    ).fetchall()
                    for r in old_states:
                        af_id = r["archive_file_id"]
                        if af_id is None and r["filepath"]:
                            af_id = self._get_or_create_archive_file(conn, r["filepath"])
                        conn.execute(
                            """
                            INSERT INTO episode_states_new (
                                id, episode_uid, title, archive_file_id, year,
                                is_transcribed, is_excluded, exclusion_reason,
                                last_error, last_error_at, last_error_op,
                                asr_pipeline_version, asr_metadata_json, updated_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                            """,
                            (
                                r["id"],
                                r["episode_uid"],
                                r["title"],
                                af_id,
                                r["year"],
                                r["is_transcribed"],
                                r["is_excluded"],
                                r["exclusion_reason"],
                                r["last_error"],
                                r["last_error_at"],
                                r["last_error_op"],
                                r["asr_pipeline_version"],
                                r["asr_metadata_json"],
                                r["updated_at"],
                            ),
                        )
                        uid_to_state_id[r["episode_uid"]] = int(r["id"])
                        uid_has_file[r["episode_uid"]] = af_id is not None

                # 2. Ensure orphaned episode_raw_asr rows have an episode_states row
                if "episode_raw_asr" in existing_tables:
                    if "episode_uid" in raw_cols:
                        raw_rows = conn.execute(
                            "SELECT id, episode_uid, raw_segments_zlib, updated_at FROM episode_raw_asr ORDER BY id ASC;"
                        ).fetchall()
                    else:
                        raw_rows = conn.execute(
                            """
                            SELECT r.id, es.episode_uid, r.raw_segments_zlib, r.updated_at
                            FROM episode_raw_asr r
                            JOIN episode_states es ON es.id = r.episode_state_id
                            ORDER BY r.id ASC;
                            """
                        ).fetchall()

                    for r in raw_rows:
                        uid = r["episode_uid"]
                        if uid not in uid_to_state_id:
                            cur = conn.execute(
                                "INSERT INTO episode_states_new (episode_uid) VALUES (?);",
                                (uid,),
                            )
                            uid_to_state_id[uid] = int(cur.lastrowid)
                            uid_has_file[uid] = False
                        conn.execute(
                            """
                            INSERT INTO episode_raw_asr_new (
                                id, episode_state_id, raw_segments_zlib, updated_at
                            ) VALUES (?, ?, ?, ?);
                            """,
                            (r["id"], uid_to_state_id[uid], r["raw_segments_zlib"], r["updated_at"]),
                        )

                # 3. Migrate pipeline_error_history rows (and backfill any missing file links)
                if "pipeline_error_history" in existing_tables:
                    if "episode_uid" in peh_cols:
                        peh_fp_expr = "filepath" if "filepath" in peh_cols else "NULL AS filepath"
                        peh_rows = conn.execute(
                            f"""
                            SELECT id, episode_uid, {peh_fp_expr}, operation, error_code,
                                   error_message, status, resolution, detected_at, resolved_at
                            FROM pipeline_error_history
                            ORDER BY id ASC;
                            """
                        ).fetchall()
                    else:
                        peh_rows = conn.execute(
                            """
                            SELECT h.id, es.episode_uid, NULL AS filepath, h.operation, h.error_code,
                                   h.error_message, h.status, h.resolution, h.detected_at, h.resolved_at
                            FROM pipeline_error_history h
                            JOIN episode_states es ON es.id = h.episode_state_id
                            ORDER BY h.id ASC;
                            """
                        ).fetchall()

                    for r in peh_rows:
                        uid = r["episode_uid"]
                        af_id = (
                            self._get_or_create_archive_file(conn, r["filepath"])
                            if r["filepath"]
                            else None
                        )
                        if uid not in uid_to_state_id:
                            cur = conn.execute(
                                "INSERT INTO episode_states_new (episode_uid, archive_file_id) VALUES (?, ?);",
                                (uid, af_id),
                            )
                            uid_to_state_id[uid] = int(cur.lastrowid)
                            uid_has_file[uid] = af_id is not None
                        elif not uid_has_file.get(uid) and af_id is not None:
                            conn.execute(
                                "UPDATE episode_states_new SET archive_file_id = ? WHERE id = ?;",
                                (af_id, uid_to_state_id[uid]),
                            )
                            uid_has_file[uid] = True

                        conn.execute(
                            """
                            INSERT INTO pipeline_error_history_new (
                                id, episode_state_id, operation, error_code,
                                error_message, status, resolution, detected_at, resolved_at
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                            """,
                            (
                                r["id"],
                                uid_to_state_id[uid],
                                r["operation"],
                                r["error_code"],
                                r["error_message"],
                                r["status"],
                                r["resolution"],
                                r["detected_at"],
                                r["resolved_at"],
                            ),
                        )

                # Backfill any active last_error on episode_states_new missing from history
                conn.execute(
                    """
                    INSERT INTO pipeline_error_history_new (
                        episode_state_id, operation, error_code, error_message, status, detected_at
                    )
                    SELECT es.id, COALESCE(es.last_error_op, 'unknown'), NULL,
                           es.last_error, 'active', COALESCE(es.last_error_at, CURRENT_TIMESTAMP)
                    FROM episode_states_new es
                    WHERE es.last_error IS NOT NULL AND es.last_error != ''
                      AND NOT EXISTS (
                          SELECT 1 FROM pipeline_error_history_new h
                          WHERE h.episode_state_id = es.id AND h.status = 'active'
                            AND h.error_message = es.last_error
                      );
                    """
                )

                # 4. Swap tables cleanly
                conn.executescript(
                    """
                    DROP TABLE IF EXISTS pipeline_error_history;
                    DROP TABLE IF EXISTS episode_raw_asr;
                    DROP TABLE IF EXISTS episode_states;

                    ALTER TABLE episode_states_new RENAME TO episode_states;
                    ALTER TABLE episode_raw_asr_new RENAME TO episode_raw_asr;
                    ALTER TABLE pipeline_error_history_new RENAME TO pipeline_error_history;
                    """
                )
                self._create_indexes_and_views(conn)
        finally:
            conn.execute("PRAGMA foreign_keys = ON;")

        fk_violations = conn.execute("PRAGMA foreign_key_check;").fetchall()
        if fk_violations:
            raise RuntimeError(
                f"Foreign key violations detected after pipeline_state.db migration: {len(fk_violations)}"
            )

    def _init_schema(self) -> None:
        with self._get_connection() as conn:
            existing_tables = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table';"
                ).fetchall()
            }
            if "episode_states" in existing_tables:
                es_cols = {
                    r[1] for r in conn.execute("PRAGMA table_info(episode_states);").fetchall()
                }
                raw_cols = (
                    {r[1] for r in conn.execute("PRAGMA table_info(episode_raw_asr);").fetchall()}
                    if "episode_raw_asr" in existing_tables
                    else set()
                )
                peh_cols = (
                    {r[1] for r in conn.execute("PRAGMA table_info(pipeline_error_history);").fetchall()}
                    if "pipeline_error_history" in existing_tables
                    else set()
                )
                if "filepath" in es_cols or "episode_uid" in raw_cols or "episode_uid" in peh_cols:
                    self._migrate_legacy_schema(conn)
                    return

            with conn:
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS archive_roots (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        slug TEXT UNIQUE NOT NULL,
                        root_path TEXT UNIQUE NOT NULL,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP
                    );

                    CREATE TABLE IF NOT EXISTS archive_files (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        archive_root_id INTEGER NOT NULL REFERENCES archive_roots(id) ON DELETE RESTRICT,
                        relative_path TEXT NOT NULL,
                        filename_stem TEXT NOT NULL,
                        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        UNIQUE(archive_root_id, relative_path)
                    );

                    CREATE TABLE IF NOT EXISTS episode_states (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        episode_uid TEXT UNIQUE NOT NULL,
                        title TEXT,
                        archive_file_id INTEGER REFERENCES archive_files(id) ON DELETE SET NULL,
                        year INTEGER,
                        is_transcribed INTEGER DEFAULT 0,
                        is_excluded INTEGER DEFAULT 0,
                        exclusion_reason TEXT,
                        last_error TEXT,
                        last_error_at TEXT,
                        last_error_op TEXT,
                        asr_pipeline_version TEXT,
                        asr_metadata_json TEXT,
                        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                    );

                    CREATE TABLE IF NOT EXISTS episode_raw_asr (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        episode_state_id INTEGER UNIQUE NOT NULL REFERENCES episode_states(id) ON DELETE CASCADE,
                        raw_segments_zlib BLOB NOT NULL,
                        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                    );

                    CREATE TABLE IF NOT EXISTS pipeline_error_history (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        episode_state_id INTEGER NOT NULL REFERENCES episode_states(id) ON DELETE CASCADE,
                        operation TEXT NOT NULL,
                        error_code TEXT,
                        error_message TEXT NOT NULL,
                        status TEXT NOT NULL DEFAULT 'active',
                        resolution TEXT,
                        detected_at TEXT NOT NULL,
                        resolved_at TEXT
                    );

                    CREATE TABLE IF NOT EXISTS identified_lay_speakers (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        lay_slug TEXT UNIQUE NOT NULL,
                        display_name TEXT NOT NULL,
                        real_name TEXT NOT NULL,
                        real_name_normalized TEXT NOT NULL,
                        source_unknown_slug TEXT,
                        episode_id TEXT,
                        evidence TEXT,
                        confidence REAL DEFAULT 0.0,
                        kind TEXT,
                        identified_at TEXT DEFAULT CURRENT_TIMESTAMP
                    );

                    CREATE INDEX IF NOT EXISTS idx_identified_lay_real_norm
                    ON identified_lay_speakers(real_name_normalized);
                    """
                )
                self._seed_default_archive_roots(conn)
                self._create_indexes_and_views(conn)

    @staticmethod
    def _normalize_lay_name(name: str) -> str:
        return " ".join(str(name or "").strip().lower().split())

    def _ro_connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            f"file:{self.db_path.resolve().as_posix()}?mode=ro",
            uri=True,
            timeout=5.0,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only = ON;")
        return conn

    def get_lay_speaker_by_real_name(
        self,
        real_name: str,
        read_only: bool = False,
    ) -> Optional[Dict[str, Any]]:
        norm = self._normalize_lay_name(real_name)
        if not norm:
            return None
        sql = """
            SELECT id, lay_slug, display_name, real_name, source_unknown_slug, episode_id, evidence, confidence, kind, identified_at
            FROM identified_lay_speakers
            WHERE real_name_normalized = ?
            LIMIT 1;
        """
        if read_only and self.db_path.exists():
            conn = self._ro_connect()
            try:
                has_tbl = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='identified_lay_speakers';"
                ).fetchone()
                if not has_tbl:
                    return None
                row = conn.execute(sql, (norm,)).fetchone()
                return dict(row) if row else None
            finally:
                conn.close()
        with self._get_connection() as conn:
            row = conn.execute(sql, (norm,)).fetchone()
            return dict(row) if row else None

    def allocate_next_lay_speaker_slug(
        self,
        extra_existing_slugs: Optional[Set[str]] = None,
        read_only: bool = False,
    ) -> Tuple[str, str]:
        """Allocates the next sequential `lay_speaker_N` slug and `Lay Speaker N` display name."""
        slugs: Set[str] = set(extra_existing_slugs or ())
        if read_only and self.db_path.exists():
            conn = self._ro_connect()
            try:
                has_tbl = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='identified_lay_speakers';"
                ).fetchone()
                if has_tbl:
                    for r in conn.execute("SELECT lay_slug FROM identified_lay_speakers;").fetchall():
                        if r and r[0]:
                            slugs.add(str(r[0]))
            finally:
                conn.close()
        else:
            with self._get_connection() as conn:
                for r in conn.execute("SELECT lay_slug FROM identified_lay_speakers;").fetchall():
                    if r and r[0]:
                        slugs.add(str(r[0]))

        max_n = 0
        for s in slugs:
            m = re.match(r"^lay_speaker_(\d+)$", str(s))
            if m:
                max_n = max(max_n, int(m.group(1)))
        next_n = max_n + 1
        return f"lay_speaker_{next_n}", f"Lay Speaker {next_n}"

    def record_lay_speaker_identity(
        self,
        lay_slug: str,
        display_name: str,
        real_name: str,
        source_unknown_slug: Optional[str] = None,
        episode_id: Optional[str] = None,
        evidence: Optional[str] = None,
        confidence: float = 0.0,
        kind: Optional[str] = None,
    ) -> None:
        """Persists private real-name mapping for a masked `lay_speaker_N` in `pipeline_state.db`."""
        norm = self._normalize_lay_name(real_name)
        with self._get_connection() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO identified_lay_speakers (
                        lay_slug, display_name, real_name, real_name_normalized,
                        source_unknown_slug, episode_id, evidence, confidence, kind, identified_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(lay_slug) DO UPDATE SET
                        display_name = excluded.display_name,
                        real_name = COALESCE(NULLIF(excluded.real_name, ''), identified_lay_speakers.real_name),
                        real_name_normalized = COALESCE(NULLIF(excluded.real_name_normalized, ''), identified_lay_speakers.real_name_normalized),
                        source_unknown_slug = COALESCE(identified_lay_speakers.source_unknown_slug, excluded.source_unknown_slug),
                        episode_id = COALESCE(identified_lay_speakers.episode_id, excluded.episode_id),
                        evidence = COALESCE(identified_lay_speakers.evidence, excluded.evidence),
                        confidence = MAX(identified_lay_speakers.confidence, excluded.confidence),
                        kind = COALESCE(identified_lay_speakers.kind, excluded.kind);
                    """,
                    (
                        lay_slug,
                        display_name,
                        real_name,
                        norm,
                        source_unknown_slug,
                        episode_id,
                        evidence,
                        float(confidence),
                        kind,
                    ),
                )

    def list_identified_lay_speakers(self, read_only: bool = False) -> List[Dict[str, Any]]:
        sql = """
            SELECT lay_slug, display_name, real_name, source_unknown_slug, episode_id, evidence, confidence, kind, identified_at
            FROM identified_lay_speakers
            ORDER BY id ASC;
        """
        if read_only and self.db_path.exists():
            conn = self._ro_connect()
            try:
                has_tbl = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='identified_lay_speakers';"
                ).fetchone()
                if not has_tbl:
                    return []
                return [dict(r) for r in conn.execute(sql).fetchall()]
            finally:
                conn.close()
        with self._get_connection() as conn:
            return [dict(r) for r in conn.execute(sql).fetchall()]

    def save_raw_asr(self, episode_uid: str, segments: List[Dict]) -> None:
        """
        Stores the pristine, pre-postprocessing ASR segments (including `raw_text` and
        per-word timing + probability `raw_words` / `words`) compressed with zlib in
        `pipeline_state.db` so post-processing can be re-run offline without bloating
        `dhamma_transcripts.db`.
        """
        import zlib

        if not segments:
            return

        payload = []
        for seg in segments:
            raw_txt = seg.get("raw_text") if seg.get("raw_text") is not None else seg.get("text", "")
            raw_w = seg.get("raw_words") if seg.get("raw_words") is not None else seg.get("words")
            item: Dict[str, Any] = {
                "start": round(float(seg.get("start", seg.get("start_sec", 0.0))), 3),
                "end": round(float(seg.get("end", seg.get("end_sec", 0.0))), 3),
                "speaker": seg.get("speaker", seg.get("speaker_slug", "unknown")),
                "speaker_display": seg.get("speaker_display", seg.get("speaker", "Unknown")),
                "raw_text": raw_txt,
                "text": raw_txt,
            }
            if raw_w:
                item["raw_words"] = [
                    {
                        "word": w.get("word", ""),
                        "start": round(float(w.get("start", 0.0)), 3),
                        "end": round(float(w.get("end", 0.0)), 3),
                        "prob": round(float(w.get("prob", 1.0)), 3),
                    }
                    for w in raw_w
                ]
                item["words"] = [dict(w) for w in item["raw_words"]]
            payload.append(item)

        compressed = zlib.compress(json.dumps(payload, ensure_ascii=False).encode("utf-8"), level=6)
        with self._get_connection() as conn:
            with conn:
                state_id = self._ensure_episode_state_id(conn, episode_uid)
                conn.execute(
                    """
                    INSERT INTO episode_raw_asr (episode_state_id, raw_segments_zlib, updated_at)
                    VALUES (?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(episode_state_id) DO UPDATE SET
                        raw_segments_zlib = excluded.raw_segments_zlib,
                        updated_at = CURRENT_TIMESTAMP;
                    """,
                    (state_id, sqlite3.Binary(compressed)),
                )

    def get_raw_asr(self, episode_uid: str) -> Optional[List[Dict]]:
        """Retrieves and decompresses the pristine raw ASR segments for an episode if stored."""
        import zlib

        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT raw_segments_zlib FROM v_episode_raw_asr WHERE episode_uid = ? LIMIT 1;",
                (episode_uid,),
            ).fetchone()
            if not row or not row["raw_segments_zlib"]:
                return None
            raw_json = zlib.decompress(bytes(row["raw_segments_zlib"])).decode("utf-8")
            return json.loads(raw_json)

    def set_asr_provenance(
        self,
        episode_uid: str,
        pipeline_version: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Records the ASR pipeline version and configuration metadata for an episode."""
        meta_json = json.dumps(metadata or {}, ensure_ascii=False, sort_keys=True)
        with self._get_connection() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO episode_states (
                        episode_uid, asr_pipeline_version, asr_metadata_json, updated_at
                    )
                    VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(episode_uid) DO UPDATE SET
                        asr_pipeline_version = excluded.asr_pipeline_version,
                        asr_metadata_json = excluded.asr_metadata_json,
                        updated_at = CURRENT_TIMESTAMP;
                    """,
                    (episode_uid, pipeline_version, meta_json),
                )

    def get_asr_provenance(self, episode_uid: str) -> Optional[Dict[str, Any]]:
        """Retrieves recorded ASR provenance metadata for an episode, or None if unset."""
        with self._get_connection() as conn:
            row = conn.execute(
                """
                SELECT asr_pipeline_version, asr_metadata_json
                FROM episode_states
                WHERE episode_uid = ?
                LIMIT 1;
                """,
                (episode_uid,),
            ).fetchone()
            if not row or not row["asr_pipeline_version"]:
                return None
            try:
                meta = json.loads(row["asr_metadata_json"] or "{}")
            except Exception:
                meta = {}
            return {
                "asr_pipeline_version": row["asr_pipeline_version"],
                "asr_metadata": meta,
            }

    def upsert_file_state(
        self,
        episode_uid: str,
        title: Optional[str] = None,
        filepath: Optional[str] = None,
        year: Optional[int] = None,
        is_transcribed: Optional[int] = None,
        clear_error: bool = False,
    ) -> None:
        trans_val = 1 if is_transcribed else 0
        clear_sql = (
            ", last_error = NULL, last_error_at = NULL, last_error_op = NULL"
            if clear_error
            else ""
        )
        with self._get_connection() as conn:
            with conn:
                archive_file_id = self._get_or_create_archive_file(conn, filepath)
                conn.execute(
                    f"""
                    INSERT INTO episode_states (
                        episode_uid, title, archive_file_id, year, is_transcribed,
                        is_excluded, exclusion_reason, updated_at
                    ) VALUES (?, ?, ?, ?, ?, 0, NULL, CURRENT_TIMESTAMP)
                    ON CONFLICT(episode_uid) DO UPDATE SET
                        title = COALESCE(NULLIF(excluded.title, ''), episode_states.title),
                        archive_file_id = COALESCE(excluded.archive_file_id, episode_states.archive_file_id),
                        year = COALESCE(NULLIF(excluded.year, 0), episode_states.year),
                        is_transcribed = CASE WHEN excluded.is_transcribed = 1 THEN 1 ELSE episode_states.is_transcribed END,
                        is_excluded = CASE WHEN excluded.is_transcribed = 1 THEN 0 ELSE episode_states.is_excluded END,
                        exclusion_reason = CASE WHEN excluded.is_transcribed = 1 THEN NULL ELSE episode_states.exclusion_reason END
                        {clear_sql},
                        updated_at = CURRENT_TIMESTAMP;
                    """,
                    (episode_uid, title, archive_file_id, year, trans_val),
                )
                if clear_error:
                    self._mark_history_cleared(
                        conn,
                        episode_id=episode_uid,
                        resolution="episode_saved",
                        operation=None,
                    )

    def mark_excluded(
        self,
        episode_uid: str,
        reason: str = "no_transcribable_speech",
        title: Optional[str] = None,
        filepath: Optional[str] = None,
        year: Optional[int] = None,
    ) -> None:
        """Marks an episode as excluded from transcription (e.g. non-speech chanting audio)."""
        clean_reason = (reason or "excluded").strip()
        with self._get_connection() as conn:
            with conn:
                archive_file_id = self._get_or_create_archive_file(conn, filepath)
                conn.execute(
                    """
                    INSERT INTO episode_states (
                        episode_uid, title, archive_file_id, year,
                        is_transcribed, is_excluded, exclusion_reason,
                        last_error, last_error_at, last_error_op, updated_at
                    ) VALUES (?, ?, ?, ?, 0, 1, ?, NULL, NULL, NULL, CURRENT_TIMESTAMP)
                    ON CONFLICT(episode_uid) DO UPDATE SET
                        title = COALESCE(NULLIF(excluded.title, ''), episode_states.title),
                        archive_file_id = COALESCE(excluded.archive_file_id, episode_states.archive_file_id),
                        year = COALESCE(NULLIF(excluded.year, 0), episode_states.year),
                        is_transcribed = 0,
                        is_excluded = 1,
                        exclusion_reason = excluded.exclusion_reason,
                        last_error = NULL,
                        last_error_at = NULL,
                        last_error_op = NULL,
                        updated_at = CURRENT_TIMESTAMP;
                    """,
                    (episode_uid, title, archive_file_id, year, clean_reason),
                )
                row_id = conn.execute(
                    "SELECT id FROM episode_states WHERE episode_uid = ? LIMIT 1;",
                    (episode_uid,),
                ).fetchone()
                if row_id:
                    conn.execute(
                        "DELETE FROM episode_raw_asr WHERE episode_state_id = ?;",
                        (int(row_id["id"]),),
                    )
                self._mark_history_cleared(
                    conn,
                    episode_id=episode_uid,
                    resolution=f"excluded:{clean_reason}",
                    operation=None,
                )

    def get_exclusion_reason(
        self,
        identifier: str,
        archive_root_slug: Optional[str] = None,
    ) -> Optional[str]:
        """Returns the exclusion reason if identifier (UID or filename stem) is marked excluded, else None."""
        raw = str(identifier or "").strip()
        if not raw:
            return None
        with self._get_connection() as conn:
            if archive_root_slug:
                row = conn.execute(
                    """
                    SELECT exclusion_reason
                    FROM v_episode_states
                    WHERE (episode_uid = ? OR (filename_stem = ? AND archive_root_slug = ?))
                      AND COALESCE(is_excluded, 0) = 1
                    ORDER BY CASE WHEN episode_uid = ? THEN 0 ELSE 1 END ASC, updated_at DESC, id ASC
                    LIMIT 1;
                    """,
                    (raw, raw, archive_root_slug, raw),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT exclusion_reason
                    FROM v_episode_states
                    WHERE (episode_uid = ? OR filename_stem = ?)
                      AND COALESCE(is_excluded, 0) = 1
                    ORDER BY CASE WHEN episode_uid = ? THEN 0 ELSE 1 END ASC, updated_at DESC, id ASC
                    LIMIT 1;
                    """,
                    (raw, raw, raw),
                ).fetchone()
            if not row:
                return None
            return row["exclusion_reason"] or "excluded"

    def get_excluded_episodes(
        self, archive_root_slug: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Returns all episodes marked excluded in episode_states (optionally scoped by archive root)."""
        with self._get_connection() as conn:
            if archive_root_slug:
                rows = conn.execute(
                    """
                    SELECT id AS state_id, episode_uid AS id, title, filepath, filename_stem,
                           archive_root_slug, year, exclusion_reason, updated_at
                    FROM v_episode_states
                    WHERE COALESCE(is_excluded, 0) = 1
                      AND archive_root_slug = ?
                    ORDER BY updated_at DESC, id ASC;
                    """,
                    (archive_root_slug,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id AS state_id, episode_uid AS id, title, filepath, filename_stem,
                           archive_root_slug, year, exclusion_reason, updated_at
                    FROM v_episode_states
                    WHERE COALESCE(is_excluded, 0) = 1
                    ORDER BY updated_at DESC, id ASC;
                    """
                ).fetchall()
            return [dict(r) for r in rows]

    def get_excluded_identifiers(
        self, archive_root_slug: Optional[str] = None
    ) -> Tuple[set[str], set[str]]:
        """Returns (excluded_uids, excluded_stems) for fast filtering across catalog/disk scans."""
        with self._get_connection() as conn:
            if archive_root_slug:
                rows = conn.execute(
                    """
                    SELECT episode_uid, filename_stem
                    FROM v_episode_states
                    WHERE COALESCE(is_excluded, 0) = 1
                      AND (archive_root_slug = ? OR archive_root_slug IS NULL);
                    """,
                    (archive_root_slug,),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT episode_uid, filename_stem
                    FROM v_episode_states
                    WHERE COALESCE(is_excluded, 0) = 1;
                    """
                ).fetchall()
            uids = {r["episode_uid"] for r in rows if r["episode_uid"]}
            stems = {r["filename_stem"] for r in rows if r["filename_stem"]}
            return uids, stems

    def get_filepath(
        self,
        identifier: str,
        archive_root_slug: Optional[str] = None,
    ) -> Optional[str]:
        raw = str(identifier).strip()
        candidates = [raw]
        if not raw.startswith("pb"):
            candidates.append(f"pb{raw}")
        elif raw.startswith("pb") and raw[2:].isdigit():
            candidates.append(raw[2:])

        placeholders = ", ".join(["?"] * len(candidates))
        with self._get_connection() as conn:
            if archive_root_slug:
                row = conn.execute(
                    f"""
                    SELECT filepath FROM v_episode_states
                    WHERE (episode_uid IN ({placeholders}) OR filename_stem IN ({placeholders}))
                      AND (archive_root_slug = ? OR archive_root_slug IS NULL)
                    LIMIT 1;
                    """,
                    candidates + candidates + [archive_root_slug],
                ).fetchone()
            else:
                row = conn.execute(
                    f"""
                    SELECT filepath FROM v_episode_states
                    WHERE episode_uid IN ({placeholders}) OR filename_stem IN ({placeholders})
                    LIMIT 1;
                    """,
                    candidates + candidates,
                ).fetchone()
            return row["filepath"] if row and row["filepath"] else None

    def get_filepath_map(self) -> Dict[str, str]:
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT episode_uid, filename_stem, filepath FROM v_episode_states WHERE filepath IS NOT NULL AND filepath != '';"
            ).fetchall()
            mapping: Dict[str, str] = {}
            for r in rows:
                mapping[r["episode_uid"]] = r["filepath"]
                if r["filename_stem"]:
                    mapping[r["filename_stem"]] = r["filepath"]
            return mapping

    def resolve_episode_uid(self, identifier: str) -> Optional[str]:
        """Resolves an episode UID, filename stem, or filepath substring deterministically."""
        with self._get_connection() as conn:
            row = conn.execute(
                """
                SELECT episode_uid FROM v_episode_states
                WHERE episode_uid = ? OR filename_stem = ? OR filepath LIKE ?
                ORDER BY
                    CASE
                        WHEN episode_uid = ? THEN 0
                        WHEN filename_stem = ? THEN 1
                        ELSE 2
                    END ASC,
                    is_transcribed DESC,
                    CASE WHEN last_error IS NULL OR last_error = '' THEN 0 ELSE 1 END ASC,
                    updated_at DESC,
                    id ASC
                LIMIT 1;
                """,
                (identifier, identifier, f"%{identifier}%", identifier, identifier),
            ).fetchone()
            return row["episode_uid"] if row else None

    def _resolve_candidate_uids(
        self,
        conn: sqlite3.Connection,
        identifier: str,
        include_filepath_like: bool = False,
        archive_root_slug: Optional[str] = None,
    ) -> List[str]:
        if archive_root_slug:
            rows = conn.execute(
                """
                SELECT episode_uid FROM v_episode_states
                WHERE episode_uid = ?
                   OR (filename_stem = ? AND (archive_root_slug = ? OR archive_root_slug IS NULL))
                ORDER BY
                    CASE WHEN episode_uid = ? THEN 0 ELSE 1 END ASC,
                    is_transcribed DESC,
                    CASE WHEN last_error IS NULL OR last_error = '' THEN 0 ELSE 1 END ASC,
                    updated_at DESC,
                    id ASC;
                """,
                (identifier, identifier, archive_root_slug, identifier),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT episode_uid FROM v_episode_states
                WHERE episode_uid = ? OR filename_stem = ?
                ORDER BY
                    CASE WHEN episode_uid = ? THEN 0 ELSE 1 END ASC,
                    is_transcribed DESC,
                    CASE WHEN last_error IS NULL OR last_error = '' THEN 0 ELSE 1 END ASC,
                    updated_at DESC,
                    id ASC;
                """,
                (identifier, identifier, identifier),
            ).fetchall()
        uids = [r["episode_uid"] for r in rows]
        if not uids and include_filepath_like:
            if archive_root_slug:
                like_rows = conn.execute(
                    """
                    SELECT episode_uid FROM v_episode_states
                    WHERE filepath LIKE ?
                      AND (archive_root_slug = ? OR archive_root_slug IS NULL)
                    ORDER BY
                        is_transcribed DESC,
                        CASE WHEN last_error IS NULL OR last_error = '' THEN 0 ELSE 1 END ASC,
                        updated_at DESC,
                        id ASC;
                    """,
                    (f"%{identifier}%", archive_root_slug),
                ).fetchall()
            else:
                like_rows = conn.execute(
                    """
                    SELECT episode_uid FROM v_episode_states
                    WHERE filepath LIKE ?
                    ORDER BY
                        is_transcribed DESC,
                        CASE WHEN last_error IS NULL OR last_error = '' THEN 0 ELSE 1 END ASC,
                        updated_at DESC,
                        id ASC;
                    """,
                    (f"%{identifier}%",),
                ).fetchall()
            for r in like_rows:
                if r["episode_uid"] not in uids:
                    uids.append(r["episode_uid"])
        if identifier not in uids:
            uids.append(identifier)
        return uids

    def resolve_candidate_uids(
        self,
        identifier: str,
        include_filepath_like: bool = True,
        archive_root_slug: Optional[str] = None,
    ) -> List[str]:
        """Returns all candidate episode UIDs matching an identifier in priority order."""
        with self._get_connection() as conn:
            return self._resolve_candidate_uids(
                conn,
                identifier,
                include_filepath_like=include_filepath_like,
                archive_root_slug=archive_root_slug,
            )

    def _mark_history_cleared(
        self,
        conn: sqlite3.Connection,
        episode_id: str,
        resolution: Optional[str] = None,
        operation: Optional[str] = None,
    ) -> int:
        now_iso = datetime.now(timezone.utc).isoformat()
        res_text = (resolution or "resolved").strip()
        uids = self._resolve_candidate_uids(conn, episode_id)
        placeholders = ", ".join(["?"] * len(uids))
        state_rows = conn.execute(
            f"SELECT id FROM episode_states WHERE episode_uid IN ({placeholders});",
            uids,
        ).fetchall()
        state_ids = [int(r["id"]) for r in state_rows]
        if not state_ids:
            return 0
        id_ph = ", ".join(["?"] * len(state_ids))
        sql = (
            f"UPDATE pipeline_error_history SET status = 'cleared', "
            f"resolution = ?, resolved_at = ? "
            f"WHERE episode_state_id IN ({id_ph}) AND status = 'active'"
        )
        params: List[Any] = [res_text, now_iso, *state_ids]
        if operation:
            sql += " AND operation = ?"
            params.append(operation)
        cur = conn.execute(sql, params)
        return cur.rowcount

    def record_error(
        self,
        episode_id: str,
        error_message: str,
        operation: Optional[str] = None,
        filepath: Optional[str] = None,
        title: Optional[str] = None,
        year: Optional[int] = None,
        error_code: Optional[str] = None,
    ) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        clean_err = str(error_message).strip()
        op_name = (operation or "unknown").strip()
        if not year and filepath:
            for part in Path(filepath).parts:
                if part.isdigit() and len(part) == 4:
                    year = int(part)
                    break

        with self._get_connection() as conn:
            with conn:
                archive_file_id = self._get_or_create_archive_file(conn, filepath)
                row_existing = conn.execute(
                    """
                    SELECT id, episode_uid
                    FROM v_episode_states
                    WHERE episode_uid = ? OR filename_stem = ?
                    ORDER BY CASE WHEN episode_uid = ? THEN 0 ELSE 1 END ASC,
                             is_transcribed DESC, id ASC
                    LIMIT 1;
                    """,
                    (episode_id, episode_id, episode_id),
                ).fetchone()
                canonical_uid = row_existing["episode_uid"] if row_existing else episode_id

                conn.execute(
                    """
                    INSERT INTO episode_states (
                        episode_uid, title, archive_file_id, year, is_transcribed,
                        last_error, last_error_at, last_error_op, updated_at
                    ) VALUES (?, ?, ?, ?, 0, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(episode_uid) DO UPDATE SET
                        title = COALESCE(NULLIF(excluded.title, ''), episode_states.title),
                        archive_file_id = COALESCE(excluded.archive_file_id, episode_states.archive_file_id),
                        year = COALESCE(NULLIF(excluded.year, 0), episode_states.year),
                        last_error = excluded.last_error,
                        last_error_at = excluded.last_error_at,
                        last_error_op = excluded.last_error_op,
                        updated_at = CURRENT_TIMESTAMP;
                    """,
                    (canonical_uid, title or canonical_uid, archive_file_id, year, clean_err, now_iso, operation),
                )
                state_id = int(
                    conn.execute(
                        "SELECT id FROM episode_states WHERE episode_uid = ? LIMIT 1;",
                        (canonical_uid,),
                    ).fetchone()["id"]
                )

                existing = conn.execute(
                    """
                    SELECT id FROM pipeline_error_history
                    WHERE episode_state_id = ? AND operation = ? AND COALESCE(error_code, '') = ?
                      AND error_message = ? AND status = 'active'
                    LIMIT 1;
                    """,
                    (state_id, op_name, error_code or "", clean_err),
                ).fetchone()
                if existing:
                    conn.execute(
                        """
                        UPDATE pipeline_error_history
                        SET detected_at = ?
                        WHERE id = ?;
                        """,
                        (now_iso, existing["id"]),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO pipeline_error_history (
                            episode_state_id, operation, error_code, error_message,
                            status, detected_at
                        ) VALUES (?, ?, ?, ?, 'active', ?);
                        """,
                        (state_id, op_name, error_code, clean_err, now_iso),
                    )

    def get_error(self, episode_id: str) -> Optional[Dict[str, Any]]:
        with self._get_connection() as conn:
            row = conn.execute(
                """
                SELECT id AS state_id, episode_uid AS id, title, filepath, year,
                       last_error, last_error_at, last_error_op
                FROM v_episode_states
                WHERE (episode_uid = ? OR filename_stem = ?)
                  AND last_error IS NOT NULL AND last_error != ''
                ORDER BY CASE WHEN episode_uid = ? THEN 0 ELSE 1 END ASC, id ASC
                LIMIT 1;
                """,
                (episode_id, episode_id, episode_id),
            ).fetchone()
            return dict(row) if row else None

    def clear_error(
        self,
        episode_id: str,
        resolution: Optional[str] = None,
        operation: Optional[str] = None,
    ) -> None:
        with self._get_connection() as conn:
            with conn:
                matching = conn.execute(
                    "SELECT id FROM v_episode_states WHERE episode_uid = ? OR filename_stem = ?;",
                    (episode_id, episode_id),
                ).fetchall()
                state_ids = [int(r["id"]) for r in matching]
                if state_ids:
                    id_ph = ", ".join(["?"] * len(state_ids))
                    if operation:
                        conn.execute(
                            f"""
                            UPDATE episode_states
                            SET last_error = NULL,
                                last_error_at = NULL,
                                last_error_op = NULL,
                                updated_at = CURRENT_TIMESTAMP
                            WHERE id IN ({id_ph})
                              AND last_error_op = ?;
                            """,
                            [*state_ids, operation],
                        )
                    else:
                        conn.execute(
                            f"""
                            UPDATE episode_states
                            SET last_error = NULL,
                                last_error_at = NULL,
                                last_error_op = NULL,
                                updated_at = CURRENT_TIMESTAMP
                            WHERE id IN ({id_ph});
                            """,
                            state_ids,
                        )
                self._mark_history_cleared(
                    conn,
                    episode_id=episode_id,
                    resolution=resolution,
                    operation=operation,
                )

    def check_preflight(
        self,
        episode_id: str,
        operation: str,
        retry_errors: bool = False,
        auto_resolver: Optional[Any] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        Pre-flight check before performing an operation on an episode/file.
        Checks for previous errors. Returns (should_proceed, message_or_reason).

        If an active error exists:
        - If retry_errors is True: clears error and permits operation.
        - If auto_resolver callable is supplied: attempts to resolve the error. If resolved,
          clears the error and permits operation.
        - Otherwise: blocks operation and returns (False, reason).
        """
        err_info = self.get_error(episode_id)
        if not err_info:
            return True, None

        last_op = err_info.get("last_error_op") or "unknown"
        last_msg = err_info.get("last_error") or ""
        last_at = err_info.get("last_error_at") or ""

        # 1. User requested retry
        if retry_errors:
            self.clear_error(episode_id)
            return True, f"cleared_for_retry (was {last_op}: {last_msg})"

        # 2. Automated resolution check (e.g. ghost file was deleted, file repaired)
        if auto_resolver and callable(auto_resolver):
            try:
                resolved = auto_resolver(err_info)
                if resolved:
                    self.clear_error(episode_id)
                    return True, f"resolved_automatically ({resolved})"
            except Exception as e:
                logger.debug(f"Resolver failed for {episode_id}: {e}")

        # 3. Known permanent dead links (e.g. 404 removed from CDN)
        if "404" in last_msg or "removed from cdn" in last_msg.lower():
            return False, f"Permanent 404 (removed from CDN on {last_at[:10]}): {last_msg}"

        return False, f"Active error recorded ({last_op} on {last_at[:10]}): {last_msg}"

    def list_errors(self, operation: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._get_connection() as conn:
            if operation:
                cur = conn.execute(
                    """
                    SELECT id AS state_id, episode_uid AS id, title, filepath, year,
                           last_error, last_error_at, last_error_op
                    FROM v_episode_states
                    WHERE last_error IS NOT NULL AND last_error != '' AND last_error_op = ?
                    ORDER BY last_error_at DESC;
                    """,
                    (operation,),
                )
            else:
                cur = conn.execute(
                    """
                    SELECT id AS state_id, episode_uid AS id, title, filepath, year,
                           last_error, last_error_at, last_error_op
                    FROM v_episode_states
                    WHERE last_error IS NOT NULL AND last_error != ''
                    ORDER BY last_error_at DESC;
                    """
                )
            return [dict(r) for r in cur.fetchall()]

    def list_error_history(
        self,
        status: Optional[str] = None,
        operation: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Lists chronological active and cleared error audit entries from pipeline_error_history."""
        clauses: List[str] = []
        params: List[Any] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if operation:
            clauses.append("operation = ?")
            params.append(operation)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        limit_sql = f"LIMIT {int(limit)}" if limit is not None else ""
        with self._get_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT id, episode_state_id, episode_uid, filepath, operation, error_code,
                       error_message, status, resolution, detected_at, resolved_at,
                       title, year
                FROM v_pipeline_error_history
                {where_sql}
                ORDER BY COALESCE(resolved_at, detected_at) DESC, id DESC
                {limit_sql};
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_error_history_counts(self) -> Dict[str, int]:
        """Returns aggregate counts of active and cleared error entries in pipeline_error_history."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS cnt FROM pipeline_error_history GROUP BY status;"
            ).fetchall()
            counts = {"active": 0, "cleared": 0}
            for r in rows:
                counts[r["status"]] = int(r["cnt"])
            return counts


class TranscriptDatabase:
    """Manages the canonical SQLite transcripts and FTS5 search database."""

    def __init__(
        self,
        db_path: Union[Path, str] = TRANSCRIPTS_DB_PATH,
        pipeline_db_path: Optional[Union[Path, str]] = None,
    ):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        if pipeline_db_path is not None:
            resolved_pipe_path = Path(pipeline_db_path)
        elif self.db_path.resolve() == TRANSCRIPTS_DB_PATH.resolve():
            resolved_pipe_path = PIPELINE_DB_PATH
        else:
            resolved_pipe_path = self.db_path.with_name(f"{self.db_path.stem}_pipeline.db")
        self.pipeline_db = PipelineStateDatabase(resolved_pipe_path)
        self._init_schema()

    @contextmanager
    def _get_connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA cache_size = -64000;")
        conn.execute("PRAGMA mmap_size = 268435456;")
        conn.execute("PRAGMA temp_store = MEMORY;")
        try:
            yield conn
        finally:
            conn.close()

    connection = _get_connection

    def _seed_archives(self, conn: sqlite3.Connection) -> None:
        """Idempotently seeds canonical podcast archives (default feed first so id=1 is 'dd')."""
        ordered_slugs = [DEFAULT_FEED] + [
            slug for slug in sorted(PODCAST_FEEDS) if slug != DEFAULT_FEED
        ]
        for slug in ordered_slugs:
            cfg = PODCAST_FEEDS.get(slug)
            if not cfg:
                continue
            conn.execute(
                """
                INSERT INTO archives (code, slug, name, base_url)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(slug) DO UPDATE SET
                    code = excluded.code,
                    name = excluded.name,
                    base_url = excluded.base_url;
                """,
                (
                    str(cfg["url_code"]),
                    str(cfg["slug"]),
                    str(cfg["name"]),
                    str(cfg["base_url"]),
                ),
            )

    def _init_schema(self) -> None:
        """Initializes tables, triggers, FTS5 virtual table, and multi-archive migrations."""
        with self._get_connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS archives (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT UNIQUE NOT NULL,
                    slug TEXT UNIQUE NOT NULL,
                    name TEXT NOT NULL,
                    base_url TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            with conn:
                self._seed_archives(conn)

            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS episodes (
                    id TEXT PRIMARY KEY,
                    archive_id INTEGER NOT NULL DEFAULT 1 REFERENCES archives(id),
                    title TEXT NOT NULL,
                    date TEXT,
                    year INTEGER,
                    primary_teacher TEXT,
                    primary_teacher_id INTEGER REFERENCES teachers(id),
                    primary_display TEXT,
                    identified_teachers TEXT,
                    is_transcribed INTEGER DEFAULT 0,
                    media_url TEXT,
                    permalink TEXT,
                    duration_sec REAL NOT NULL,
                    is_multi_speaker INTEGER DEFAULT 0,
                    speaker_shares TEXT,
                    terminology_changelog TEXT,
                    transcript_version INTEGER NOT NULL DEFAULT 1,
                    transcript_updated_at TEXT,
                    content_sha256 TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS teachers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    slug TEXT UNIQUE NOT NULL,
                    display_name TEXT NOT NULL,
                    default_role TEXT DEFAULT 'monastic_primary',
                    color TEXT DEFAULT '#f59e0b',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS episode_teachers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    episode_id TEXT NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
                    teacher_id INTEGER NOT NULL REFERENCES teachers(id) ON DELETE CASCADE,
                    detection_source TEXT NOT NULL,
                    confidence REAL DEFAULT 1.0,
                    share REAL DEFAULT 0.0,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(episode_id, teacher_id, detection_source)
                );

                CREATE VIEW IF NOT EXISTS v_episode_teachers AS
                SELECT
                    et.id AS association_id,
                    e.id AS episode_id,
                    e.title AS episode_title,
                    t.id AS teacher_id,
                    t.slug AS teacher_slug,
                    t.display_name AS teacher_name,
                    et.detection_source,
                    et.confidence,
                    et.share,
                    e.identified_teachers
                FROM episode_teachers et
                JOIN episodes e ON et.episode_id = e.id
                JOIN teachers t ON et.teacher_id = t.id;

                CREATE TABLE IF NOT EXISTS speech_segments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    episode_id TEXT NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
                    turn_index INTEGER NOT NULL,
                    start_sec REAL NOT NULL,
                    end_sec REAL NOT NULL,
                    speaker_slug TEXT NOT NULL,
                    speaker_id INTEGER REFERENCES teachers(id),
                    speaker_display TEXT NOT NULL,
                    text TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_segments_ep_turn ON speech_segments(episode_id, turn_index);

                CREATE TABLE IF NOT EXISTS episode_words (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    episode_id TEXT UNIQUE NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
                    words_blob BLOB NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );

                CREATE INDEX IF NOT EXISTS idx_episode_words_episode_id ON episode_words(episode_id);

                -- FTS5 External Content Virtual Table (zero data duplication)
                CREATE VIRTUAL TABLE IF NOT EXISTS transcripts_fts USING fts5(
                    speaker_display,
                    text,
                    content='speech_segments',
                    content_rowid='id'
                );

                -- FTS5 synchronization triggers
                CREATE TRIGGER IF NOT EXISTS segments_ai AFTER INSERT ON speech_segments BEGIN
                    INSERT INTO transcripts_fts(rowid, speaker_display, text)
                    VALUES (new.id, new.speaker_display, new.text);
                END;

                CREATE TRIGGER IF NOT EXISTS segments_ad AFTER DELETE ON speech_segments BEGIN
                    INSERT INTO transcripts_fts(transcripts_fts, rowid, speaker_display, text)
                    VALUES('delete', old.id, old.speaker_display, old.text);
                END;

                DROP TRIGGER IF EXISTS segments_au;
                CREATE TRIGGER segments_au AFTER UPDATE OF speaker_display, text ON speech_segments BEGIN
                    INSERT INTO transcripts_fts(transcripts_fts, rowid, speaker_display, text)
                    VALUES('delete', old.id, old.speaker_display, old.text);
                    INSERT INTO transcripts_fts(rowid, speaker_display, text)
                    VALUES (new.id, new.speaker_display, new.text);
                END;

                CREATE TABLE IF NOT EXISTS talk_series (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    archive_id INTEGER NOT NULL DEFAULT 1 REFERENCES archives(id),
                    slug TEXT NOT NULL,
                    title TEXT NOT NULL,
                    year INTEGER,
                    teacher_slug TEXT,
                    expected_parts INTEGER,
                    is_retreat INTEGER DEFAULT 0,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(archive_id, slug)
                );

                CREATE TABLE IF NOT EXISTS series_episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    series_id INTEGER NOT NULL REFERENCES talk_series(id) ON DELETE CASCADE,
                    episode_id TEXT NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
                    part_number INTEGER,
                    total_parts INTEGER,
                    talk_date TEXT,
                    UNIQUE(series_id, episode_id)
                );

                CREATE INDEX IF NOT EXISTS idx_series_episodes_series
                    ON series_episodes(series_id, part_number);
                CREATE INDEX IF NOT EXISTS idx_series_episodes_ep
                    ON series_episodes(episode_id);
                """
            )

        with self._get_connection() as conn:
            ts_cols = {
                r[1] for r in conn.execute("PRAGMA table_info(talk_series);").fetchall()
            }
            if "archive_id" not in ts_cols:
                conn.commit()
                conn.execute("PRAGMA foreign_keys = OFF;")
                conn.execute("PRAGMA legacy_alter_table = ON;")
                try:
                    with conn:
                        conn.execute("DROP VIEW IF EXISTS v_talk_series_summary;")
                        conn.execute("DROP TABLE IF EXISTS talk_series_new;")
                        conn.execute(
                            """
                            CREATE TABLE talk_series_new (
                                id INTEGER PRIMARY KEY AUTOINCREMENT,
                                archive_id INTEGER NOT NULL DEFAULT 1 REFERENCES archives(id),
                                slug TEXT NOT NULL,
                                title TEXT NOT NULL,
                                year INTEGER,
                                teacher_slug TEXT,
                                expected_parts INTEGER,
                                is_retreat INTEGER DEFAULT 0,
                                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                                updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                                UNIQUE(archive_id, slug)
                            );
                            """
                        )
                        conn.execute(
                            """
                            INSERT INTO talk_series_new (
                                id, archive_id, slug, title, year, teacher_slug,
                                expected_parts, is_retreat, created_at, updated_at
                            )
                            SELECT
                                id, 1, slug, title, year, teacher_slug,
                                expected_parts, is_retreat, created_at, updated_at
                            FROM talk_series;
                            """
                        )
                        conn.execute("DROP TABLE talk_series;")
                        conn.execute("ALTER TABLE talk_series_new RENAME TO talk_series;")
                finally:
                    conn.execute("PRAGMA legacy_alter_table = OFF;")
                    conn.execute("PRAGMA foreign_keys = ON;")

            with conn:
                existing_cols = {
                    r[1] for r in conn.execute("PRAGMA table_info(episodes);").fetchall()
                }
                if "archive_id" not in existing_cols:
                    conn.execute(
                        "ALTER TABLE episodes ADD COLUMN archive_id INTEGER REFERENCES archives(id);"
                    )
                    conn.execute(
                        "UPDATE episodes SET archive_id = 1 WHERE archive_id IS NULL;"
                    )
                if "transcript_version" not in existing_cols:
                    conn.execute(
                        "ALTER TABLE episodes ADD COLUMN transcript_version INTEGER NOT NULL DEFAULT 1;"
                    )
                if "transcript_updated_at" not in existing_cols:
                    conn.execute(
                        "ALTER TABLE episodes ADD COLUMN transcript_updated_at TEXT;"
                    )
                if "content_sha256" not in existing_cols:
                    conn.execute(
                        "ALTER TABLE episodes ADD COLUMN content_sha256 TEXT;"
                    )
                if "primary_teacher_id" not in existing_cols:
                    conn.execute(
                        "ALTER TABLE episodes ADD COLUMN primary_teacher_id INTEGER REFERENCES teachers(id);"
                    )
                seg_cols = {
                    r[1] for r in conn.execute("PRAGMA table_info(speech_segments);").fetchall()
                }
                if "speaker_id" not in seg_cols:
                    conn.execute(
                        "ALTER TABLE speech_segments ADD COLUMN speaker_id INTEGER REFERENCES teachers(id);"
                    )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_episodes_archive_id ON episodes(archive_id);"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_episodes_primary_teacher_id ON episodes(primary_teacher_id);"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_segments_speaker_id ON speech_segments(speaker_id);"
                )
                conn.execute(
                    "CREATE INDEX IF NOT EXISTS idx_talk_series_archive ON talk_series(archive_id);"
                )
                conn.execute("DROP TRIGGER IF EXISTS teachers_au_propagate;")
                conn.execute(
                    """
                    CREATE TRIGGER teachers_au_propagate
                    AFTER UPDATE OF slug, display_name ON teachers
                    WHEN old.slug != new.slug OR old.display_name != new.display_name
                    BEGIN
                        UPDATE speech_segments
                        SET speaker_slug = new.slug,
                            speaker_display = new.display_name
                        WHERE speaker_id = new.id;

                        UPDATE episodes
                        SET primary_teacher = new.slug,
                            primary_display = new.display_name
                        WHERE primary_teacher_id = new.id;
                    END;
                    """
                )
                conn.execute("DROP VIEW IF EXISTS v_episodes;")
                conn.execute(
                    """
                    CREATE VIEW v_episodes AS
                    SELECT
                        e.*,
                        a.code AS archive_code,
                        a.slug AS archive_slug,
                        a.name AS archive_name,
                        a.base_url AS archive_base_url
                    FROM episodes e
                    JOIN archives a ON e.archive_id = a.id;
                    """
                )
                conn.execute("DROP VIEW IF EXISTS v_talk_series_summary;")
                conn.execute(
                    """
                    CREATE VIEW v_talk_series_summary AS
                    SELECT
                        ts.id,
                        ts.archive_id,
                        a.code AS archive_code,
                        ts.slug,
                        ts.title,
                        ts.year,
                        ts.teacher_slug,
                        ts.expected_parts,
                        ts.is_retreat,
                        COUNT(se.episode_id) AS available_parts,
                        SUM(CASE WHEN e.is_transcribed = 1 THEN 1 ELSE 0 END) AS transcribed_parts,
                        MIN(se.talk_date) AS first_talk_date,
                        MAX(se.talk_date) AS last_talk_date,
                        CASE
                            WHEN ts.expected_parts IS NOT NULL AND COUNT(se.episode_id) >= ts.expected_parts THEN 1
                            ELSE 0
                        END AS is_complete
                    FROM talk_series ts
                    JOIN archives a ON ts.archive_id = a.id
                    LEFT JOIN series_episodes se ON se.series_id = ts.id
                    LEFT JOIN episodes e ON e.id = se.episode_id
                    GROUP BY ts.id;
                    """
                )
                self._backfill_transcript_versions(conn)

        self.seed_teachers()
        with self._get_connection() as conn:
            with conn:
                self._backfill_speaker_links(conn)

    @staticmethod
    def _infer_speaker_role(slug: str, explicit_role: Optional[str] = None) -> str:
        if explicit_role:
            return explicit_role
        if re.match(r"^unknown_\d+$", slug):
            return "unknown_speaker"
        if re.match(r"^lay_speaker_\d+$", slug):
            return "lay_questioner"
        if slug.startswith("unregistered") or slug in {"unknown", "unknown_teacher"}:
            return "unregistered"
        if slug == "questioner":
            return "lay_questioner"
        return "monastic_primary"

    def _ensure_speaker_id(
        self,
        conn: sqlite3.Connection,
        slug: str,
        display_name: Optional[str] = None,
        default_role: Optional[str] = None,
    ) -> Optional[int]:
        clean_slug_val = str(slug or "").strip()
        if not clean_slug_val:
            return None
        row = conn.execute(
            "SELECT id FROM teachers WHERE slug = ? LIMIT 1;",
            (clean_slug_val,),
        ).fetchone()
        if row is not None:
            return int(row["id"])

        role_val = self._infer_speaker_role(clean_slug_val, explicit_role=default_role)
        disp_val = (display_name or clean_slug_val.replace("_", " ").title()).strip()
        color_val = "#94a3b8" if role_val in {"unknown_speaker", "unregistered", "lay_questioner"} else "#f59e0b"
        cur = conn.execute(
            """
            INSERT INTO teachers (slug, display_name, default_role, color)
            VALUES (?, ?, ?, ?);
            """,
            (clean_slug_val, disp_val, role_val, color_val),
        )
        return int(cur.lastrowid)

    def _backfill_speaker_links(self, conn: sqlite3.Connection) -> None:
        has_ep = (
            conn.execute(
                "SELECT 1 FROM episodes WHERE primary_teacher_id IS NULL AND primary_teacher IS NOT NULL AND primary_teacher != '' LIMIT 1;"
            ).fetchone()
            is not None
        )
        has_seg = (
            conn.execute(
                "SELECT 1 FROM speech_segments WHERE speaker_id IS NULL AND speaker_slug IS NOT NULL AND speaker_slug != '' LIMIT 1;"
            ).fetchone()
            is not None
        )
        if not has_ep and not has_seg:
            return

        if has_ep:
            missing_ep = conn.execute(
                """
                SELECT DISTINCT primary_teacher, primary_display
                FROM episodes
                WHERE primary_teacher_id IS NULL
                  AND primary_teacher IS NOT NULL
                  AND primary_teacher != ''
                  AND primary_teacher NOT IN (SELECT slug FROM teachers);
                """
            ).fetchall()
            for r in missing_ep:
                self._ensure_speaker_id(conn, r["primary_teacher"], r["primary_display"])
            conn.execute(
                """
                UPDATE episodes
                SET primary_teacher_id = (SELECT id FROM teachers WHERE slug = episodes.primary_teacher)
                WHERE primary_teacher_id IS NULL
                  AND primary_teacher IS NOT NULL
                  AND primary_teacher != '';
                """
            )

        if has_seg:
            missing_seg = conn.execute(
                """
                SELECT DISTINCT speaker_slug, speaker_display
                FROM speech_segments
                WHERE speaker_id IS NULL
                  AND speaker_slug IS NOT NULL
                  AND speaker_slug != ''
                  AND speaker_slug NOT IN (SELECT slug FROM teachers);
                """
            ).fetchall()
            for r in missing_seg:
                self._ensure_speaker_id(conn, r["speaker_slug"], r["speaker_display"])
            conn.execute(
                """
                UPDATE speech_segments
                SET speaker_id = (SELECT id FROM teachers WHERE slug = speech_segments.speaker_slug)
                WHERE speaker_id IS NULL
                  AND speaker_slug IS NOT NULL
                  AND speaker_slug != '';
                """
            )

    def _resolve_archive_row(
        self,
        conn: sqlite3.Connection,
        archive: Optional[Union[str, int]] = None,
    ) -> sqlite3.Row:
        """Resolves archive id, code ('dd'/'bp'), or feed slug ('deeperdhamma'/'bswa_podcast') to an archives row."""
        if archive is None or str(archive).strip() == "":
            row = conn.execute(
                "SELECT * FROM archives WHERE slug = ? LIMIT 1;",
                (DEFAULT_FEED,),
            ).fetchone()
            if row is None:
                row = conn.execute("SELECT * FROM archives ORDER BY id ASC LIMIT 1;").fetchone()
            if row is None:
                raise ValueError("No archives registered in database.")
            return row

        if isinstance(archive, int) or (isinstance(archive, str) and archive.strip().isdigit()):
            row = conn.execute(
                "SELECT * FROM archives WHERE id = ? LIMIT 1;",
                (int(archive),),
            ).fetchone()
            if row is None:
                raise ValueError(f"Unknown archive id: {archive}")
            return row

        key = str(archive).strip().lower()
        row = conn.execute(
            "SELECT * FROM archives WHERE lower(code) = ? OR lower(slug) = ? LIMIT 1;",
            (key, key),
        ).fetchone()
        if row is None:
            raise ValueError(f"Unknown archive '{archive}'.")
        return row

    def _resolve_archive_id(
        self,
        conn: sqlite3.Connection,
        archive: Optional[Union[str, int]] = None,
    ) -> int:
        return int(self._resolve_archive_row(conn, archive)["id"])

    def get_archive_id(self, archive: Optional[Union[str, int]] = None) -> int:
        """Returns the integer primary key for an archive code, feed slug, or id."""
        with self._get_connection() as conn:
            return self._resolve_archive_id(conn, archive)

    def _archive_slug_for_arg(
        self,
        conn: sqlite3.Connection,
        archive: Optional[Union[str, int]],
    ) -> Optional[str]:
        if archive is None or str(archive).strip() == "":
            return None
        return str(self._resolve_archive_row(conn, archive)["slug"])

    def list_archives(self) -> List[Dict[str, Any]]:
        """Returns all registered archives ordered by id."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT id, code, slug, name, base_url, created_at FROM archives ORDER BY id ASC;"
            ).fetchall()
            return [dict(r) for r in rows]

    def _backfill_transcript_versions(self, conn: sqlite3.Connection) -> None:
        """Backfills content SHA-256 and version metadata for existing transcribed episodes."""
        pending = conn.execute(
            """
            SELECT id, transcript_version, transcript_updated_at, created_at
            FROM episodes
            WHERE is_transcribed = 1
              AND (content_sha256 IS NULL OR content_sha256 = '');
            """
        ).fetchall()
        if not pending:
            return

        updates = []
        for row in pending:
            ep_id = row["id"]
            segs = conn.execute(
                """
                SELECT start_sec, end_sec, speaker_slug, speaker_display, text
                FROM speech_segments
                WHERE episode_id = ?
                ORDER BY turn_index ASC;
                """,
                (ep_id,),
            ).fetchall()
            sha = compute_transcript_sha256([dict(s) for s in segs])
            ver = max(1, int(row["transcript_version"] or 1))
            updated_at = (
                row["transcript_updated_at"]
                or row["created_at"]
                or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            )
            updates.append((ver, updated_at, sha, ep_id))

        if updates:
            conn.executemany(
                """
                UPDATE episodes
                SET transcript_version = ?,
                    transcript_updated_at = ?,
                    content_sha256 = ?
                WHERE id = ?;
                """,
                updates,
            )

    def save_episode(
        self,
        episode_metadata: Dict,
        attributed_segments: List[Dict],
        duration_sec: float,
        year: str,
        filename_stem: str,
        terminology_changelog: Optional[List[Dict]] = None,
        archive: Optional[Union[str, int]] = None,
    ) -> None:
        ep_id = episode_metadata.get("id", filename_stem)
        title = episode_metadata.get("title", filename_stem)
        media_url = episode_metadata.get("media_url", "")
        permalink = episode_metadata.get("permalink", "")
        primary_slug = episode_metadata.get("primary_teacher", "")
        primary_display = episode_metadata.get("primary_display", primary_slug)
        upload_date = episode_metadata.get("upload_date", "")
        archive_ref = (
            archive
            if archive is not None
            else episode_metadata.get("archive_id", episode_metadata.get("archive"))
        )

        date_display = (
            f"{upload_date[:4]}-{upload_date[4:6]}-{upload_date[6:8]}"
            if len(upload_date) == 8
            else str(year)
        )
        year_int = int(year) if str(year).isdigit() else 0

        shares_json = json.dumps(episode_metadata.get("speaker_shares", {}), ensure_ascii=False)
        changelog_json = json.dumps(terminology_changelog or [], ensure_ascii=False)
        is_multi = 1 if episode_metadata.get("is_multi_speaker", False) else 0

        filepath = episode_metadata.get("filepath", "")
        new_hash = compute_transcript_sha256(attributed_segments)
        now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        with self._get_connection() as conn:
            with conn:
                archive_id = self._resolve_archive_id(conn, archive_ref)
                existing = conn.execute(
                    """
                    SELECT is_transcribed, transcript_version, transcript_updated_at, content_sha256
                    FROM episodes
                    WHERE id = ?;
                    """,
                    (ep_id,),
                ).fetchone()

                if not existing or not existing["is_transcribed"]:
                    next_ver = 1
                    next_updated_at = now_iso
                else:
                    old_ver = max(1, int(existing["transcript_version"] or 1))
                    old_hash = existing["content_sha256"]
                    if not old_hash:
                        old_segs = conn.execute(
                            """
                            SELECT start_sec, end_sec, speaker_slug, speaker_display, text
                            FROM speech_segments
                            WHERE episode_id = ?
                            ORDER BY turn_index ASC;
                            """,
                            (ep_id,),
                        ).fetchall()
                        old_hash = compute_transcript_sha256([dict(s) for s in old_segs])
                    if new_hash != old_hash:
                        next_ver = old_ver + 1
                        next_updated_at = now_iso
                    else:
                        next_ver = old_ver
                        next_updated_at = existing["transcript_updated_at"] or now_iso

                primary_teacher_id = self._ensure_speaker_id(conn, primary_slug, primary_display)
                extra_unknown_slugs: Set[str] = set()

                conn.execute(
                    """
                    INSERT INTO episodes (
                        id, archive_id, title, date, year, primary_teacher, primary_teacher_id, primary_display,
                        identified_teachers, is_transcribed,
                        media_url, permalink, duration_sec, is_multi_speaker,
                        speaker_shares, terminology_changelog,
                        transcript_version, transcript_updated_at, content_sha256
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        archive_id = excluded.archive_id,
                        title = excluded.title,
                        date = excluded.date,
                        year = excluded.year,
                        primary_teacher = excluded.primary_teacher,
                        primary_teacher_id = excluded.primary_teacher_id,
                        primary_display = excluded.primary_display,
                        identified_teachers = COALESCE(episodes.identified_teachers, excluded.identified_teachers),
                        is_transcribed = 1,
                        media_url = excluded.media_url,
                        permalink = excluded.permalink,
                        duration_sec = excluded.duration_sec,
                        is_multi_speaker = excluded.is_multi_speaker,
                        speaker_shares = excluded.speaker_shares,
                        terminology_changelog = excluded.terminology_changelog,
                        transcript_version = excluded.transcript_version,
                        transcript_updated_at = excluded.transcript_updated_at,
                        content_sha256 = excluded.content_sha256;
                    """,
                    (
                        ep_id, archive_id, title, date_display, year_int, primary_slug, primary_teacher_id, primary_display,
                        primary_display,
                        media_url, permalink, duration_sec, is_multi,
                        shares_json, changelog_json,
                        next_ver, next_updated_at, new_hash,
                    ),
                )

                conn.execute("DELETE FROM speech_segments WHERE episode_id = ?;", (ep_id,))

                seg_speaker_cache: Dict[str, Optional[int]] = {}
                segment_rows = []
                for idx, seg in enumerate(attributed_segments):
                    seg_slug = str(seg.get("speaker", seg.get("speaker_slug", "unknown"))).strip()
                    seg_disp = str(seg.get("speaker_display", seg_slug)).strip()
                    if seg_slug not in seg_speaker_cache:
                        seg_speaker_cache[seg_slug] = self._ensure_speaker_id(
                            conn, seg_slug, seg_disp, default_role=seg.get("role")
                        )
                    if re.match(r"^unknown_\d+$", seg_slug) and seg_slug != primary_slug:
                        extra_unknown_slugs.add(seg_slug)
                    segment_rows.append(
                        (
                            ep_id,
                            idx,
                            round(float(seg["start"]), 3),
                            round(float(seg["end"]), 3),
                            seg_slug,
                            seg_speaker_cache[seg_slug],
                            seg_disp,
                            seg.get("text", "").strip(),
                        )
                    )
                conn.executemany(
                    """
                    INSERT INTO speech_segments (
                        episode_id, turn_index, start_sec, end_sec,
                        speaker_slug, speaker_id, speaker_display, text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    segment_rows,
                )

        self.pipeline_db.upsert_file_state(
            episode_uid=ep_id,
            title=title,
            filepath=filepath or None,
            year=year_int,
            is_transcribed=1,
            clear_error=True,
        )

        # Persist pristine pre-postprocessing ASR baseline in pipeline_state.db
        if attributed_segments and (
            any("raw_text" in s or "words" in s for s in attributed_segments)
            or self.pipeline_db.get_raw_asr(ep_id) is None
        ):
            self.pipeline_db.save_raw_asr(ep_id, attributed_segments)

        if primary_slug and primary_slug != "unknown_teacher":
            self.associate_teacher(
                episode_id=ep_id,
                teacher_slug=primary_slug,
                detection_source="pipeline",
                confidence=1.0,
                share=1.0,
            )
        for u_slug in sorted(extra_unknown_slugs):
            self.associate_teacher(
                episode_id=ep_id,
                teacher_slug=u_slug,
                detection_source="pipeline",
                confidence=0.8,
                share=0.0,
            )

        logger.info(f"[✓] Saved '{title}' to database ({len(segment_rows)} turns indexed).")

    def exclude_episode(
        self,
        episode_id: str,
        reason: str = "no_transcribable_speech",
        title: Optional[str] = None,
        filepath: Optional[str] = None,
        year: Optional[int] = None,
    ) -> int:
        """
        Excludes an untranscribable episode from `dhamma_transcripts.db` and records its
        excluded status in `pipeline_state.db`. Returns number of removed episode rows.
        """
        self.pipeline_db.mark_excluded(
            episode_uid=episode_id,
            reason=reason,
            title=title,
            filepath=filepath,
            year=year,
        )
        target_ids = [episode_id]
        stem = Path(filepath).stem if filepath else None
        if stem and stem not in target_ids:
            target_ids.append(stem)

        removed = 0
        with self._get_connection() as conn:
            with conn:
                for tid in target_ids:
                    if tid != episode_id:
                        row = conn.execute(
                            "SELECT is_transcribed FROM episodes WHERE id = ? LIMIT 1;",
                            (tid,),
                        ).fetchone()
                        if row and row["is_transcribed"]:
                            continue
                    # Delete child speech segments explicitly first so FTS5 delete triggers run cleanly.
                    conn.execute("DELETE FROM speech_segments WHERE episode_id = ?;", (tid,))
                    conn.execute("DELETE FROM episode_words WHERE episode_id = ?;", (tid,))
                    conn.execute("DELETE FROM episode_teachers WHERE episode_id = ?;", (tid,))
                    cur = conn.execute("DELETE FROM episodes WHERE id = ?;", (tid,))
                    removed += cur.rowcount
        return removed

    def is_excluded(
        self,
        identifier: str,
        archive: Optional[Union[str, int]] = None,
    ) -> Optional[str]:
        """Returns the exclusion reason if `identifier` (UID or filename stem) is excluded, else None."""
        archive_root_slug = None
        if archive is not None:
            with self._get_connection() as conn:
                archive_root_slug = self._archive_slug_for_arg(conn, archive)
        return self.pipeline_db.get_exclusion_reason(
            identifier, archive_root_slug=archive_root_slug
        )

    def reprocess_episodes(
        self,
        postprocessor: Optional[Any] = None,
        episode_ids: Optional[List[str]] = None,
        year: Optional[int] = None,
        dry_run: bool = False,
        progress_callback: Optional[Callable[[int, int, str, int], None]] = None,
    ) -> Dict[str, Any]:
        """
        Re-runs multi-stage ASR post-processing across already-transcribed episodes in the
        database without re-running GPU Whisper transcription.

        - Uses the pristine raw ASR baseline (`raw_text` + per-word `prob` in `pipeline_state.db`)
          when available so re-processing is 100% non-destructive and idempotent.
        - Falls back to `speech_segments` for legacy episodes (and seeds their raw baseline).
        - Automatically updates `speech_segments`, `episodes.terminology_changelog`, `transcripts_fts`,
          and `episode_words` binary timing BLOBs (preserving any VBR1 seek trailer).
        """
        from deeper_dhamma.postprocess import (
            TranscriptPostProcessor,
            extract_vbr_trailer,
            pack_words_blob,
            unpack_words_blob_to_segments,
        )

        if postprocessor is None:
            postprocessor = TranscriptPostProcessor()

        where_clauses = ["is_transcribed = 1"]
        params: List[Any] = []
        if episode_ids:
            resolved_ids = []
            for eid in episode_ids:
                r_uid = self.pipeline_db.resolve_episode_uid(eid) or eid
                resolved_ids.extend([eid, r_uid])
            unique_ids = list(dict.fromkeys(resolved_ids))
            placeholders = ", ".join(["?"] * len(unique_ids))
            where_clauses.append(f"id IN ({placeholders})")
            params.extend(unique_ids)
        if year is not None:
            where_clauses.append("year = ?")
            params.append(int(year))

        where_sql = " AND ".join(where_clauses)
        with self._get_connection() as conn:
            ep_rows = conn.execute(
                f"SELECT id, title, year, terminology_changelog, transcript_version, "
                f"transcript_updated_at, content_sha256 "
                f"FROM episodes WHERE {where_sql} ORDER BY date ASC, id ASC;",
                params,
            ).fetchall()

        total_episodes = len(ep_rows)
        episodes_scanned = 0
        episodes_updated = 0
        segments_modified = 0
        total_rule_applications = 0
        details: List[Dict[str, Any]] = []

        for ep_row in ep_rows:
            ep_id = ep_row["id"]
            ep_title = ep_row["title"]
            episodes_scanned += 1

            with self._get_connection() as conn:
                db_segs = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT id, turn_index, start_sec, end_sec, speaker_slug, speaker_display, text "
                        "FROM speech_segments WHERE episode_id = ? ORDER BY turn_index ASC;",
                        (ep_id,),
                    ).fetchall()
                ]
            if not db_segs:
                if progress_callback is not None:
                    progress_callback(episodes_scanned, total_episodes, ep_id, episodes_updated)
                continue

            old_blob = self.get_episode_words(ep_id)
            raw_baseline = self.pipeline_db.get_raw_asr(ep_id)
            if raw_baseline and len(raw_baseline) == len(db_segs):
                working_segs = [dict(s) for s in raw_baseline]
                if not any(s.get("words") for s in working_segs):
                    unpack_words_blob_to_segments(old_blob, working_segs)
            else:
                working_segs = [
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
                unpack_words_blob_to_segments(old_blob, working_segs)
                if not dry_run and raw_baseline is None:
                    self.pipeline_db.save_raw_asr(ep_id, working_segs)

            processed_segs, changelog = postprocessor.process_segments(working_segs, reset_from_raw=True)
            ep_rule_count = sum(c.get("count", 1) for c in changelog)
            total_rule_applications += ep_rule_count

            ep_seg_mods = 0
            updates_to_apply = []
            updated_segs = []
            for db_s, proc_s in zip(db_segs, processed_segs):
                new_txt = (proc_s.get("text") or "").strip()
                old_txt = (db_s.get("text") or "").strip()
                new_st = round(float(proc_s.get("start", db_s["start_sec"])), 3)
                old_st = round(float(db_s["start_sec"]), 3)
                if new_txt != old_txt or new_st != old_st:
                    ep_seg_mods += 1
                    updates_to_apply.append((new_txt, new_st, db_s["id"]))
                updated_segs.append(
                    {
                        "start_sec": new_st,
                        "end_sec": db_s["end_sec"],
                        "speaker_slug": db_s["speaker_slug"],
                        "speaker_display": db_s["speaker_display"],
                        "text": new_txt,
                    }
                )

            all_words = [w for seg in processed_segs for w in (seg.get("words") or [])]
            new_blob = None
            blob_changed = False
            if all_words:
                vbr_trailer = extract_vbr_trailer(old_blob)
                new_blob = pack_words_blob(all_words, vbr_trailer=vbr_trailer)
                blob_changed = new_blob != old_blob

            old_changelog_str = ep_row["terminology_changelog"] or "[]"
            new_changelog_str = json.dumps(changelog, ensure_ascii=False)
            changelog_changed = new_changelog_str != old_changelog_str

            old_hash = ep_row["content_sha256"] or compute_transcript_sha256(db_segs)
            new_hash = compute_transcript_sha256(updated_segs)
            old_ver = max(1, int(ep_row["transcript_version"] or 1))
            content_changed = new_hash != old_hash
            next_ver = old_ver + 1 if content_changed else old_ver
            now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            next_updated_at = now_iso if content_changed else (ep_row["transcript_updated_at"] or now_iso)

            if ep_seg_mods > 0 or changelog_changed or blob_changed:
                episodes_updated += 1
                segments_modified += ep_seg_mods
                details.append({
                    "episode_id": ep_id,
                    "title": ep_title,
                    "segments_modified": ep_seg_mods,
                    "changelog": changelog,
                    "transcript_version": next_ver,
                    "version_bumped": content_changed,
                })

                if not dry_run:
                    with self._get_connection() as conn:
                        with conn:
                            if updates_to_apply:
                                conn.executemany(
                                    "UPDATE speech_segments SET text = ?, start_sec = ? WHERE id = ?;",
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
                                (new_changelog_str, next_ver, next_updated_at, new_hash, ep_id),
                            )

                    if new_blob is not None:
                        self.save_episode_words(ep_id, new_blob)
                        self.clear_error(ep_id, resolution="reprocessed_postprocess", operation="word_sync")
                        self.clear_error(ep_id, resolution="reprocessed_postprocess", operation="audit")

            if progress_callback is not None:
                progress_callback(episodes_scanned, total_episodes, ep_id, episodes_updated)

        return {
            "episodes_scanned": episodes_scanned,
            "episodes_updated": episodes_updated,
            "segments_modified": segments_modified,
            "total_rule_applications": total_rule_applications,
            "dry_run": dry_run,
            "details": details,
        }

    def seed_teachers(self, teachers: Optional[List[Dict]] = None) -> int:
        """Seeds the teachers table with known monastics, roles, and color palettes."""
        if teachers is None:
            try:
                from deeper_dhamma.catalog import KNOWN_TEACHERS
                teachers = KNOWN_TEACHERS
            except ImportError:
                teachers = []

        added = 0
        with self._get_connection() as conn:
            with conn:
                for t in teachers:
                    cur = conn.execute(
                        """
                        INSERT INTO teachers (slug, display_name, default_role, color)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(slug) DO UPDATE SET
                            display_name = excluded.display_name,
                            default_role = excluded.default_role,
                            color = excluded.color;
                        """,
                        (t["slug"], t["display_name"], t.get("default_role", "monastic_primary"), t.get("color", "#f59e0b")),
                    )
                    if cur.rowcount > 0:
                        added += 1

                # Special non-monastic dialogue roles
                special_roles = [
                    ("questioner", "Questioner", "lay_questioner", "#94a3b8"),
                    ("unregistered_speaker", "Unregistered Speaker", "unregistered", "#64748b"),
                    ("unknown_teacher", "Unknown Teacher", "unregistered", "#64748b"),
                ]
                for s_slug, s_name, s_role, s_color in special_roles:
                    conn.execute(
                        """
                        INSERT INTO teachers (slug, display_name, default_role, color)
                        VALUES (?, ?, ?, ?)
                        ON CONFLICT(slug) DO UPDATE SET
                            display_name = excluded.display_name,
                            default_role = excluded.default_role,
                            color = excluded.color;
                        """,
                        (s_slug, s_name, s_role, s_color),
                    )
        return added

    def _refresh_episode_identified_teachers(self, conn: sqlite3.Connection, episode_id: str) -> None:
        """Recomputes the denormalized `episodes.identified_teachers` column from `episode_teachers`."""
        assoc_rows = conn.execute(
            """
            SELECT t.display_name, et.detection_source, et.confidence
            FROM episode_teachers et
            JOIN teachers t ON et.teacher_id = t.id
            WHERE et.episode_id = ?
            ORDER BY et.confidence DESC, et.id ASC;
            """,
            (episode_id,),
        ).fetchall()

        if not assoc_rows:
            return

        non_voiceprint_names = {
            a["display_name"].strip().lower()
            for a in assoc_rows
            if a["detection_source"] != "voiceprint"
        }

        items = []
        seen_names = set()
        for a in assoc_rows:
            if a["display_name"] == "Unknown Teacher" and len(assoc_rows) > 1:
                continue
            name_key = a["display_name"].strip().lower()
            if name_key in seen_names:
                continue
            if a["detection_source"] == "voiceprint" and name_key in non_voiceprint_names:
                continue
            if a["detection_source"] == "voiceprint":
                items.append(f"{a['display_name']} (voiceprint {a['confidence']:.2f})")
            else:
                items.append(a["display_name"])
            seen_names.add(name_key)

        if items:
            conn.execute(
                "UPDATE episodes SET identified_teachers = ? WHERE id = ?;",
                (", ".join(items), episode_id),
            )

    def associate_teacher(
        self,
        episode_id: str,
        teacher_slug: str,
        detection_source: str = "filename",
        confidence: float = 1.0,
        share: float = 0.0,
    ) -> None:
        """
        Associates a teacher with an episode in `episode_teachers` and updates
        the denormalized `identified_teachers` summary column on `episodes`.
        """
        with self._get_connection() as conn:
            with conn:
                teacher_id = self._ensure_speaker_id(conn, teacher_slug)
                if teacher_id is None:
                    return

                conn.execute(
                    """
                    INSERT INTO episode_teachers (
                        episode_id, teacher_id, detection_source, confidence, share
                    ) VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(episode_id, teacher_id, detection_source) DO UPDATE SET
                        confidence = excluded.confidence,
                        share = excluded.share;
                    """,
                    (episode_id, teacher_id, detection_source, confidence, share),
                )
                self._refresh_episode_identified_teachers(conn, episode_id)

    def get_unknown_speaker_slugs(self) -> Set[str]:
        """Returns all persistent `unknown_N` slugs registered in `teachers`."""
        with self._get_connection() as conn:
            rows = conn.execute(
                "SELECT slug FROM teachers WHERE default_role = 'unknown_speaker' OR slug GLOB 'unknown_[0-9]*';"
            ).fetchall()
            return {str(r["slug"]) for r in rows if re.match(r"^unknown_\d+$", str(r["slug"]))}

    def get_lay_speaker_slugs(self, read_only: bool = False) -> Set[str]:
        """Returns all masked `lay_speaker_N` slugs registered in `teachers`."""
        sql = "SELECT slug FROM teachers WHERE slug GLOB 'lay_speaker_[0-9]*';"
        if read_only and self.db_path.exists():
            conn = sqlite3.connect(
                f"file:{self.db_path.resolve().as_posix()}?mode=ro",
                uri=True,
                timeout=5.0,
            )
            conn.execute("PRAGMA query_only = ON;")
            try:
                rows = conn.execute(sql).fetchall()
                return {str(r[0]) for r in rows if re.match(r"^lay_speaker_\d+$", str(r[0]))}
            finally:
                conn.close()
        with self._get_connection() as conn:
            rows = conn.execute(sql).fetchall()
            return {str(r["slug"]) for r in rows if re.match(r"^lay_speaker_\d+$", str(r["slug"]))}

    def list_unknown_speakers(self) -> List[Dict[str, Any]]:
        """Lists persistent `unknown_N` speakers with segment/episode counts and sample talks."""
        with self._get_connection() as conn:
            t_rows = conn.execute(
                """
                SELECT id, slug, display_name
                FROM teachers
                WHERE default_role = 'unknown_speaker'
                ORDER BY
                    CASE WHEN slug GLOB 'unknown_[0-9]*'
                         THEN CAST(substr(slug, 9) AS INTEGER)
                         ELSE 999999 END ASC,
                    slug ASC;
                """
            ).fetchall()
            out = []
            for tr in t_rows:
                tid = int(tr["id"])
                seg_cnt = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM speech_segments WHERE speaker_id = ?;",
                        (tid,),
                    ).fetchone()[0]
                )
                ep_rows = conn.execute(
                    """
                    SELECT DISTINCT e.id, e.title
                    FROM episodes e
                    LEFT JOIN speech_segments s ON s.episode_id = e.id
                    WHERE e.primary_teacher_id = ? OR s.speaker_id = ?
                    ORDER BY e.date DESC, e.id DESC;
                    """,
                    (tid, tid),
                ).fetchall()
                out.append({
                    "id": tid,
                    "slug": tr["slug"],
                    "display_name": tr["display_name"],
                    "segment_count": seg_cnt,
                    "episode_count": len(ep_rows),
                    "episodes": [{"id": er["id"], "title": er["title"]} for er in ep_rows[:5]],
                })
            return out

    def get_unknown_speaker_self_identifications(
        self,
        read_only: bool = False,
    ) -> Dict[str, Any]:
        """
        Scans `unknown_<N>` turns for explicit speaker self-identifications
        (e.g. 'My name is Venerable Anupama') and returns grouped suggestions
        along with existing known teacher slugs for merge vs rename decisions.
        """
        from deeper_dhamma.catalog import extract_self_identification

        if read_only and self.db_path.exists():
            conn = sqlite3.connect(
                f"file:{self.db_path.resolve().as_posix()}?mode=ro",
                uri=True,
                timeout=5.0,
            )
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA query_only = ON;")
            close_conn = True
        else:
            conn = None
            close_conn = False

        def _query(c: sqlite3.Connection) -> Dict[str, Any]:
            known_rows = c.execute(
                """
                SELECT slug, display_name
                FROM teachers
                WHERE default_role NOT IN ('unknown_speaker', 'unregistered')
                  AND slug NOT LIKE 'unknown_%'
                  AND slug != 'unregistered_speaker';
                """
            ).fetchall()
            known_teachers = {str(r["slug"]): str(r["display_name"]) for r in known_rows}

            seg_rows = c.execute(
                """
                SELECT speaker_slug, episode_id, turn_index, start_sec, text
                FROM speech_segments
                WHERE speaker_slug GLOB 'unknown_[0-9]*'
                  AND (
                    LOWER(text) LIKE '%my name is%'
                    OR LOWER(text) LIKE '%my name''s%'
                    OR LOWER(text) LIKE '%my full name%'
                    OR LOWER(text) LIKE '%i am %'
                    OR LOWER(text) LIKE '%i''m %'
                    OR LOWER(text) LIKE '%this is %'
                  )
                ORDER BY episode_id ASC, turn_index ASC;
                """
            ).fetchall()

            by_slug: Dict[str, List[Dict[str, Any]]] = {}
            for r in seg_rows:
                parsed = extract_self_identification(r["text"])
                if not parsed:
                    continue
                u_slug = str(r["speaker_slug"])
                by_slug.setdefault(u_slug, []).append({
                    "episode_id": str(r["episode_id"]),
                    "turn_index": int(r["turn_index"]),
                    "start_sec": float(r["start_sec"]),
                    "display_name": parsed["display_name"],
                    "target_slug": parsed["slug"],
                    "role": parsed["role"],
                    "confidence": float(parsed["confidence"]),
                    "kind": parsed["kind"],
                    "evidence": parsed["evidence"],
                })
            episode_counts: Dict[str, int] = {}
            if by_slug:
                placeholders = ", ".join(["?"] * len(by_slug))
                for er in c.execute(
                    f"""
                    SELECT speaker_slug, COUNT(DISTINCT episode_id) AS ep_cnt
                    FROM speech_segments
                    WHERE speaker_slug IN ({placeholders})
                    GROUP BY speaker_slug;
                    """,
                    tuple(by_slug.keys()),
                ).fetchall():
                    episode_counts[str(er["speaker_slug"])] = int(er["ep_cnt"] or 0)
            return {
                "by_slug": by_slug,
                "known_teachers": known_teachers,
                "episode_counts": episode_counts,
            }

        if close_conn and conn is not None:
            try:
                return _query(conn)
            finally:
                conn.close()
        with self._get_connection() as rw_conn:
            return _query(rw_conn)

    def rename_speaker(
        self,
        old_slug: str,
        new_display_name: Optional[str] = None,
        new_slug: Optional[str] = None,
        new_role: Optional[str] = None,
        merge_into_slug: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Renames or merges a speaker (`unknown_1` -> named teacher) across `teachers`,
        `speech_segments`, `transcripts_fts`, `episodes`, `episode_teachers`, and `speaker_shares`.
        """
        from deeper_dhamma.catalog import clean_slug

        with self._get_connection() as conn:
            with conn:
                src = conn.execute(
                    "SELECT id, slug, display_name, default_role FROM teachers WHERE slug = ? LIMIT 1;",
                    (old_slug,),
                ).fetchone()
                if src is None:
                    raise ValueError(f"Speaker slug '{old_slug}' not found in database.")
                src_id = int(src["id"])

                affected_ep_ids = {
                    r[0]
                    for r in conn.execute(
                        """
                        SELECT id FROM episodes WHERE primary_teacher_id = ?
                        UNION
                        SELECT DISTINCT episode_id FROM speech_segments WHERE speaker_id = ?
                        UNION
                        SELECT DISTINCT episode_id FROM episode_teachers WHERE teacher_id = ?;
                        """,
                        (src_id, src_id, src_id),
                    ).fetchall()
                }
                seg_count = int(
                    conn.execute(
                        "SELECT COUNT(*) FROM speech_segments WHERE speaker_id = ?;",
                        (src_id,),
                    ).fetchone()[0]
                )
                ep_count = len(affected_ep_ids)

                def _rewrite_shares(src_slug_val: str, dst_slug_val: str) -> None:
                    for ep_id_val in affected_ep_ids:
                        row = conn.execute(
                            "SELECT speaker_shares FROM episodes WHERE id = ?;",
                            (ep_id_val,),
                        ).fetchone()
                        if not row or not row["speaker_shares"]:
                            continue
                        try:
                            shares_dict = json.loads(row["speaker_shares"])
                        except Exception:
                            continue
                        if isinstance(shares_dict, dict) and src_slug_val in shares_dict:
                            val = float(shares_dict.pop(src_slug_val))
                            shares_dict[dst_slug_val] = round(float(shares_dict.get(dst_slug_val, 0.0)) + val, 4)
                            conn.execute(
                                "UPDATE episodes SET speaker_shares = ? WHERE id = ?;",
                                (json.dumps(shares_dict, ensure_ascii=False), ep_id_val),
                            )

                if merge_into_slug:
                    target_slug = merge_into_slug.strip()
                else:
                    if not new_display_name and not new_slug:
                        raise ValueError("Provide new_display_name, new_slug, or merge_into_slug.")
                    target_slug = (new_slug or clean_slug(str(new_display_name))).strip()
                    existing_target = conn.execute(
                        "SELECT id FROM teachers WHERE slug = ? AND id != ? LIMIT 1;",
                        (target_slug, src_id),
                    ).fetchone()
                    if existing_target is not None:
                        merge_into_slug = target_slug

                if merge_into_slug:
                    dst = conn.execute(
                        "SELECT id, slug, display_name, default_role FROM teachers WHERE slug = ? LIMIT 1;",
                        (merge_into_slug,),
                    ).fetchone()
                    if dst is None:
                        raise ValueError(f"Target teacher slug '{merge_into_slug}' not found for merge.")
                    dst_id = int(dst["id"])
                    dst_slug = str(dst["slug"])
                    dst_name = str(dst["display_name"])
                    dst_role = str(dst["default_role"] or "monastic_primary")

                    conn.execute(
                        """
                        UPDATE speech_segments
                        SET speaker_id = ?, speaker_slug = ?, speaker_display = ?
                        WHERE speaker_id = ?;
                        """,
                        (dst_id, dst_slug, dst_name, src_id),
                    )
                    conn.execute(
                        """
                        UPDATE episodes
                        SET primary_teacher_id = ?, primary_teacher = ?, primary_display = ?
                        WHERE primary_teacher_id = ?;
                        """,
                        (dst_id, dst_slug, dst_name, src_id),
                    )
                    src_assocs = conn.execute(
                        "SELECT id, episode_id, detection_source, confidence, share FROM episode_teachers WHERE teacher_id = ?;",
                        (src_id,),
                    ).fetchall()
                    for sa in src_assocs:
                        exists = conn.execute(
                            "SELECT id FROM episode_teachers WHERE episode_id = ? AND teacher_id = ? AND detection_source = ?;",
                            (sa["episode_id"], dst_id, sa["detection_source"]),
                        ).fetchone()
                        if exists is None:
                            conn.execute(
                                "UPDATE episode_teachers SET teacher_id = ? WHERE id = ?;",
                                (dst_id, sa["id"]),
                            )
                        else:
                            conn.execute("DELETE FROM episode_teachers WHERE id = ?;", (sa["id"],))
                    conn.execute("DELETE FROM teachers WHERE id = ?;", (src_id,))
                    _rewrite_shares(old_slug, dst_slug)
                    src_name_str = str(src["display_name"] or "").strip()
                    for ep_id_val in affected_ep_ids:
                        ep_meta = conn.execute(
                            "SELECT primary_display, speaker_shares, primary_teacher FROM episodes WHERE id = ?;",
                            (ep_id_val,),
                        ).fetchone()
                        if ep_meta:
                            p_disp = str(ep_meta["primary_display"] or "")
                            parts = [p.strip() for p in p_disp.split(" & ") if p.strip()]
                            updated_parts = []
                            for part in parts:
                                mapped = dst_name if part.lower() == src_name_str.lower() else part
                                if mapped not in updated_parts:
                                    updated_parts.append(mapped)
                            new_p_disp = " & ".join(updated_parts) if updated_parts else dst_name
                            new_multi = None
                            try:
                                sh = json.loads(ep_meta["speaker_shares"] or "{}")
                                if isinstance(sh, dict):
                                    prim_sl = str(ep_meta["primary_teacher"] or dst_slug)
                                    non_prim = sum(float(v) for k, v in sh.items() if k != prim_sl)
                                    new_multi = 1 if (len(sh) > 1 and non_prim >= 0.06) else 0
                            except Exception:
                                pass
                            if new_p_disp != p_disp or new_multi is not None:
                                if new_multi is not None:
                                    conn.execute(
                                        "UPDATE episodes SET primary_display = ?, is_multi_speaker = ? WHERE id = ?;",
                                        (new_p_disp, new_multi, ep_id_val),
                                    )
                                else:
                                    conn.execute(
                                        "UPDATE episodes SET primary_display = ? WHERE id = ?;",
                                        (new_p_disp, ep_id_val),
                                    )
                        self._refresh_episode_identified_teachers(conn, ep_id_val)
                    return {
                        "old_slug": old_slug,
                        "new_slug": dst_slug,
                        "new_display_name": dst_name,
                        "new_role": dst_role,
                        "segments_updated": seg_count,
                        "episodes_updated": ep_count,
                        "merged": True,
                    }

                # Rename single `teachers` row in place; trigger propagates to segments, FTS5, and episodes
                final_name = (new_display_name or src["display_name"]).strip()
                inferred_role = (
                    "monastic_primary"
                    if re.match(r"^(?:ajahn|venerable|ven\.?|bhante|ayya|bhikkhuni|sayalay)\b", final_name, re.IGNORECASE)
                    else "lay_teacher"
                )
                final_role = new_role or inferred_role
                conn.execute(
                    """
                    UPDATE teachers
                    SET slug = ?, display_name = ?, default_role = ?,
                        color = CASE
                            WHEN ? IN ('unknown_speaker', 'unregistered', 'lay_questioner') THEN '#94a3b8'
                            WHEN color = '#94a3b8' THEN '#f59e0b'
                            ELSE color
                        END
                    WHERE id = ?;
                    """,
                    (target_slug, final_name, final_role, final_role, src_id),
                )
                _rewrite_shares(old_slug, target_slug)
                for ep_id_val in affected_ep_ids:
                    self._refresh_episode_identified_teachers(conn, ep_id_val)
                return {
                    "old_slug": old_slug,
                    "new_slug": target_slug,
                    "new_display_name": final_name,
                    "new_role": final_role,
                    "segments_updated": seg_count,
                    "episodes_updated": ep_count,
                    "merged": False,
                }

    def index_archive_audio_files(
        self,
        archive_dir: Path | str = ARCHIVE_DIR,
        catalog_path: Optional[Union[Path, str]] = None,
        feed: Optional[str] = None,
    ) -> Dict[str, int]:
        """
        Indexes all audio files on disk into `episodes` and creates initial teacher
        associations in `episode_teachers` and `identified_teachers` from filenames.
        """
        from deeper_dhamma.catalog import (
            extract_year_and_date,
            identify_all_teachers,
            identify_primary_teacher,
            is_english_talk,
            parse_episode_metadata,
        )
        from deeper_dhamma.config import CATALOG_PATH
        import html

        feed_cfg = get_feed_config(feed) if feed else None
        if feed_cfg is not None:
            archive_dir = Path(feed_cfg["archive_dir"]) if Path(archive_dir) == ARCHIVE_DIR else Path(archive_dir)
            effective_catalog = Path(catalog_path) if catalog_path is not None else Path(feed_cfg["catalog_path"])
        else:
            archive_dir = Path(archive_dir)
            local_cat = archive_dir / "catalog.json"
            if catalog_path is not None:
                effective_catalog = Path(catalog_path)
            elif local_cat.exists():
                effective_catalog = local_cat
            else:
                effective_catalog = CATALOG_PATH

        total_files = 0
        added_episodes = 0
        associated_teachers = 0

        catalog_map = {}
        catalog_by_id = {}
        if effective_catalog and Path(effective_catalog).exists():
            try:
                with open(effective_catalog, "r", encoding="utf-8") as f:
                    cat_list = json.load(f)
                for ep in cat_list:
                    ep_id_val = ep.get("id")
                    if ep_id_val:
                        catalog_by_id[ep_id_val] = ep
                    _, _, fname = parse_episode_metadata(ep.get("title", ""), ep.get("upload_date", ""))
                    if fname not in catalog_map or ep.get("media_url"):
                        catalog_map[fname] = ep
            except Exception as e:
                logger.warning(f"Could not load catalog in scan_archive_directory: {e}")

        with self._get_connection() as conn:
            archive_row = self._resolve_archive_row(conn, feed_cfg["slug"] if feed_cfg else None)
            archive_id = int(archive_row["id"])
            archive_root_slug = str(archive_row["slug"]) if feed_cfg else None

            permanently_broken_ids = {
                r["id"]
                for r in self.pipeline_db.list_errors()
                if ("404" in (r.get("last_error") or "") or "removed from cdn" in (r.get("last_error") or "").lower())
                and (not archive_root_slug or not r.get("archive_root_slug") or r.get("archive_root_slug") == archive_root_slug)
            }
            excluded_uids, excluded_stems = self.pipeline_db.get_excluded_identifiers(
                archive_root_slug=archive_root_slug
            )

            with conn:
                teacher_id_map = {
                    r["slug"]: (r["id"], r["display_name"])
                    for r in conn.execute("SELECT id, slug, display_name FROM teachers;").fetchall()
                }

                for p in archive_dir.rglob("*"):
                    if not p.is_file():
                        continue
                    if p.name.endswith(".temp.mp3") or p.name.endswith(".temp.m4a"):
                        continue
                    if p.suffix.lower() not in (".mp3", ".m4a"):
                        continue

                    total_files += 1
                    stem = p.stem
                    year_str, _, _ = parse_episode_metadata(p.name, "")
                    year_val = int(year_str) if str(year_str).isdigit() else 0
                    teacher_slug, teacher_display = identify_primary_teacher(p.name)

                    cat_ep = catalog_map.get(stem)
                    if cat_ep:
                        ep_id = cat_ep.get("id") or stem
                        clean_title = html.unescape(cat_ep.get("title", stem))
                        media_url = cat_ep.get("media_url")
                        permalink = cat_ep.get("permalink")
                        upload_date = cat_ep.get("upload_date", "")
                        yr_s, date_display = extract_year_and_date(clean_title, upload_date)
                        if str(yr_s).isdigit():
                            year_val = int(yr_s)
                        t_slug, t_disp = identify_primary_teacher(clean_title)
                        if t_slug != "unknown_teacher":
                            teacher_slug, teacher_display = t_slug, t_disp
                    else:
                        ep_id = stem
                        clean_title = stem.replace("_", " ").title()
                        media_url = None
                        permalink = None
                        date_display = str(year_val) if year_val else ""

                    # Check if canonical episode exists
                    cur = conn.execute(
                        "SELECT id, is_transcribed, primary_teacher, primary_display, identified_teachers FROM episodes WHERE id = ?;",
                        (ep_id,),
                    )
                    row = cur.fetchone()
                    is_trans_val = 1 if (row and row["is_transcribed"]) else 0

                    # Record local filepath and transcription state in pipeline_state.db
                    self.pipeline_db.upsert_file_state(
                        episode_uid=ep_id,
                        title=clean_title,
                        filepath=str(p),
                        year=year_val,
                        is_transcribed=is_trans_val,
                    )

                    if (ep_id in permanently_broken_ids or ep_id in excluded_uids or stem in excluded_stems) and not is_trans_val:
                        continue

                    if not row:
                        if media_url or is_trans_val:
                            conn.execute(
                                """
                                INSERT INTO episodes (
                                    id, archive_id, title, date, year, primary_teacher, primary_display,
                                    duration_sec, is_transcribed, identified_teachers,
                                    media_url, permalink
                                ) VALUES (?, ?, ?, ?, ?, ?, ?, 0.0, 0, ?, ?, ?);
                                """,
                                (
                                    ep_id,
                                    archive_id,
                                    clean_title,
                                    date_display,
                                    year_val,
                                    teacher_slug,
                                    teacher_display,
                                    teacher_display,
                                    media_url,
                                    permalink,
                                ),
                            )
                            added_episodes += 1
                    else:
                        conn.execute(
                            """
                            UPDATE episodes SET
                                archive_id = ?,
                                date = COALESCE(NULLIF(date, ''), ?),
                                year = COALESCE(NULLIF(year, 0), ?),
                                primary_teacher = CASE WHEN primary_teacher IS NULL OR primary_teacher = '' OR primary_teacher = 'unknown_teacher' THEN ? ELSE primary_teacher END,
                                primary_display = CASE WHEN primary_display IS NULL OR primary_display = '' OR primary_display = 'Unknown Teacher' THEN ? ELSE primary_display END,
                                identified_teachers = COALESCE(NULLIF(identified_teachers, ''), ?),
                                media_url = COALESCE(NULLIF(media_url, ''), ?),
                                permalink = COALESCE(NULLIF(permalink, ''), ?),
                                title = CASE WHEN title LIKE '%.mp3' OR title LIKE '%.m4a' OR title = id THEN ? ELSE title END
                            WHERE id = ?;
                            """,
                            (
                                archive_id,
                                date_display,
                                year_val,
                                teacher_slug,
                                teacher_display,
                                teacher_display,
                                media_url,
                                permalink,
                                clean_title,
                                ep_id,
                            ),
                        )

                    # Associate initial teacher from filename/title if episode exists in episodes
                    if row or media_url:
                        t_info = teacher_id_map.get(teacher_slug)
                        if t_info:
                            t_id = t_info[0]
                            cur_assoc = conn.execute(
                                """
                                INSERT INTO episode_teachers (
                                    episode_id, teacher_id, detection_source, confidence, share
                                ) VALUES (?, ?, 'filename', 1.0, 1.0)
                                ON CONFLICT(episode_id, teacher_id, detection_source) DO NOTHING;
                                """,
                                (ep_id, t_id),
                            )
                            if cur_assoc.rowcount > 0:
                                associated_teachers += 1

                # Reconcile any remaining catalog episodes in database
                for ep_id, cat_ep in catalog_by_id.items():
                    if ep_id in permanently_broken_ids or ep_id in excluded_uids:
                        continue
                    raw_title = cat_ep.get("title", "")
                    clean_title = html.unescape(raw_title)
                    if not is_english_talk(clean_title):
                        continue
                    media_url = cat_ep.get("media_url") or None
                    permalink = cat_ep.get("permalink") or None
                    upload_date = cat_ep.get("upload_date", "")
                    yr_s, date_display = extract_year_and_date(clean_title, upload_date)
                    year_val = int(yr_s) if str(yr_s).isdigit() else 0
                    t_slug, t_disp = identify_primary_teacher(clean_title)
                    all_t = identify_all_teachers(clean_title)
                    id_teachers_str = ", ".join(d for _, d in all_t) if all_t else t_disp

                    existing = conn.execute(
                        "SELECT id, date, year, primary_teacher, primary_display, identified_teachers, media_url FROM episodes WHERE id = ?;",
                        (ep_id,),
                    ).fetchone()
                    if existing:
                        conn.execute(
                            """
                            UPDATE episodes SET
                                archive_id = ?,
                                title = COALESCE(NULLIF(title, ''), ?),
                                date = COALESCE(NULLIF(date, ''), ?),
                                year = COALESCE(NULLIF(year, 0), ?),
                                primary_teacher = CASE WHEN primary_teacher IS NULL OR primary_teacher = '' OR primary_teacher = 'unknown_teacher' THEN ? ELSE primary_teacher END,
                                primary_display = CASE WHEN primary_display IS NULL OR primary_display = '' OR primary_display = 'Unknown Teacher' THEN ? ELSE primary_display END,
                                identified_teachers = COALESCE(NULLIF(identified_teachers, ''), ?),
                                media_url = COALESCE(NULLIF(media_url, ''), ?),
                                permalink = COALESCE(NULLIF(permalink, ''), ?)
                            WHERE id = ?;
                            """,
                            (
                                archive_id,
                                clean_title,
                                date_display,
                                year_val,
                                t_slug,
                                t_disp,
                                id_teachers_str,
                                media_url,
                                permalink,
                                ep_id,
                            ),
                        )
                    elif media_url:
                        conn.execute(
                            """
                            INSERT INTO episodes (
                                id, archive_id, title, date, year, primary_teacher, primary_display,
                                duration_sec, is_transcribed, identified_teachers,
                                media_url, permalink
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, 0.0, 0, ?, ?, ?);
                            """,
                            (
                                ep_id,
                                archive_id,
                                clean_title,
                                date_display,
                                year_val,
                                t_slug,
                                t_disp,
                                id_teachers_str,
                                media_url,
                                permalink,
                            ),
                        )
                        added_episodes += 1

                    if not existing and not media_url:
                        continue

                    # Ensure all teachers identified in title are linked in episode_teachers
                    for slug_item, _ in (all_t or [(t_slug, t_disp)]):
                        t_info = teacher_id_map.get(slug_item)
                        if t_info:
                            conn.execute(
                                """
                                INSERT INTO episode_teachers (
                                    episode_id, teacher_id, detection_source, confidence, share
                                ) VALUES (?, ?, 'filename', 1.0, 1.0)
                                ON CONFLICT(episode_id, teacher_id, detection_source) DO NOTHING;
                                """,
                                (ep_id, t_info[0]),
                            )

                # Recompute identified_teachers where episode_teachers has voiceprint or catalog_scan entries
                ep_rows = conn.execute(
                    """
                    SELECT DISTINCT episode_id FROM episode_teachers
                    WHERE detection_source IN ('voiceprint', 'catalog_scan', 'pipeline');
                    """
                ).fetchall()
                for er in ep_rows:
                    eid = er["episode_id"]
                    assoc_rows = conn.execute(
                        """
                        SELECT t.slug, t.display_name, et.detection_source, et.confidence
                        FROM episode_teachers et
                        JOIN teachers t ON et.teacher_id = t.id
                        WHERE et.episode_id = ?
                        ORDER BY
                            CASE et.detection_source
                                WHEN 'pipeline' THEN 1
                                WHEN 'catalog_scan' THEN 2
                                WHEN 'voiceprint' THEN 3
                                ELSE 4
                            END ASC,
                            et.confidence DESC,
                            et.id ASC;
                        """,
                        (eid,),
                    ).fetchall()
                    if assoc_rows:
                        items = []
                        primary_cand = None
                        for a in assoc_rows:
                            if a["display_name"] == "Unknown Teacher" and len(assoc_rows) > 1:
                                continue
                            if primary_cand is None and a["slug"] != "unknown_teacher":
                                primary_cand = (a["slug"], a["display_name"])
                            if a["detection_source"] == "voiceprint":
                                items.append(f"{a['display_name']} (voiceprint {a['confidence']:.2f})")
                            else:
                                items.append(a["display_name"])
                        unique_items = list(dict.fromkeys(items))
                        if unique_items:
                            conn.execute(
                                "UPDATE episodes SET identified_teachers = ? WHERE id = ?;",
                                (", ".join(unique_items), eid),
                            )
                        if primary_cand:
                            conn.execute(
                                """
                                UPDATE episodes
                                SET primary_teacher = CASE WHEN primary_teacher IS NULL OR primary_teacher = '' OR primary_teacher = 'unknown_teacher' THEN ? ELSE primary_teacher END,
                                    primary_display = CASE WHEN primary_display IS NULL OR primary_display = '' OR primary_display = 'Unknown Teacher' THEN ? ELSE primary_display END
                                WHERE id = ?;
                                """,
                                (primary_cand[0], primary_cand[1], eid),
                            )

                # Clean up any leftover non-pb rows for this archive that match catalog_map and empty unplayable drafts
                leftover_stems = conn.execute(
                    "SELECT id, primary_teacher, primary_display, identified_teachers FROM episodes WHERE id NOT LIKE 'pb%' AND is_transcribed = 0 AND archive_id = ?;",
                    (archive_id,),
                ).fetchall()
                for lr in leftover_stems:
                    l_stem = lr["id"]
                    c_ep = catalog_map.get(l_stem)
                    if c_ep and c_ep.get("id") and c_ep.get("id") != l_stem:
                        target_pb = c_ep["id"]
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO episode_teachers (
                                episode_id, teacher_id, detection_source, confidence, share
                            )
                            SELECT ?, teacher_id, detection_source, confidence, share
                            FROM episode_teachers WHERE episode_id = ?;
                            """,
                            (target_pb, l_stem),
                        )
                        conn.execute("DELETE FROM episode_teachers WHERE episode_id = ?;", (l_stem,))
                        conn.execute("DELETE FROM episodes WHERE id = ? AND is_transcribed = 0;", (l_stem,))

                if permanently_broken_ids:
                    placeholders = ", ".join("?" for _ in permanently_broken_ids)
                    conn.execute(
                        f"DELETE FROM episodes WHERE is_transcribed = 0 AND archive_id = ? AND id IN ({placeholders});",
                        (archive_id, *permanently_broken_ids),
                    )
                if excluded_uids:
                    placeholders = ", ".join("?" for _ in excluded_uids)
                    scoped_ex_rows = conn.execute(
                        f"SELECT id FROM episodes WHERE archive_id = ? AND id IN ({placeholders});",
                        (archive_id, *excluded_uids),
                    ).fetchall()
                    scoped_ex_ids = [r["id"] for r in scoped_ex_rows]
                    if scoped_ex_ids:
                        ex_ph = ", ".join("?" for _ in scoped_ex_ids)
                        conn.execute(
                            f"DELETE FROM speech_segments WHERE episode_id IN ({ex_ph});",
                            tuple(scoped_ex_ids),
                        )
                        conn.execute(
                            f"DELETE FROM episode_words WHERE episode_id IN ({ex_ph});",
                            tuple(scoped_ex_ids),
                        )
                        conn.execute(
                            f"DELETE FROM episode_teachers WHERE episode_id IN ({ex_ph});",
                            tuple(scoped_ex_ids),
                        )
                        conn.execute(
                            f"DELETE FROM episodes WHERE archive_id = ? AND id IN ({ex_ph});",
                            (archive_id, *scoped_ex_ids),
                        )
                conn.execute(
                    """
                    DELETE FROM episodes
                    WHERE is_transcribed = 0
                      AND archive_id = ?
                      AND (media_url IS NULL OR media_url = '');
                    """,
                    (archive_id,),
                )
                conn.execute("DELETE FROM episode_teachers WHERE episode_id NOT IN (SELECT id FROM episodes);")

        series_stats = self.sync_talk_series()
        return {
            "total_audio_files": total_files,
            "new_episodes_indexed": added_episodes,
            "filename_associations": associated_teachers,
            "talk_series_synced": series_stats.get("series_count", 0),
            "series_episodes_linked": series_stats.get("linked_episodes", 0),
        }

    @staticmethod
    def _cluster_bounds(cl: Dict[str, Any]) -> Tuple[set, Optional[int], Optional[int], Optional[Any], Optional[Any]]:
        """Returns (part_numbers_set, min_part, max_part, min_date, max_date) for a cluster."""
        parts = {ep["part_number"] for ep in cl["episodes"] if ep.get("part_number") is not None}
        dates = [ep["date_obj"] for ep in cl["episodes"] if ep.get("date_obj") is not None]
        return (
            parts,
            min(parts) if parts else None,
            max(parts) if parts else None,
            min(dates) if dates else None,
            max(dates) if dates else None,
        )

    @classmethod
    def _consolidate_retreat_clusters(cls, clusters: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Merges incomplete retreat fragments sharing (archive_id, year, expected_parts >= 4) and prefix."""
        by_bucket: Dict[Tuple[int, Any, int], List[int]] = {}
        for idx, cl in enumerate(clusters):
            exp = cl.get("expected_parts")
            parts, _, _, _, _ = cls._cluster_bounds(cl)
            if exp and exp >= 4 and 0 < len(parts) < exp:
                by_bucket.setdefault((cl["archive_id"], cl.get("year"), exp), []).append(idx)

        consumed: set = set()
        merged_out: List[Dict[str, Any]] = []
        for (_arch, _yr, exp), idxs in by_bucket.items():
            if len(idxs) < 2:
                continue
            # Longest base_slug first so e.g. '2016_june_sutta_retreat' absorbs '2016_june'
            ordered = sorted(idxs, key=lambda i: (-len(clusters[i]["base_slug"]), clusters[i]["base_slug"]))
            groups: List[Dict[str, Any]] = []
            for idx in ordered:
                cl = clusters[idx]
                c_parts, _, _, _, _ = cls._cluster_bounds(cl)
                placed = False
                for g in groups:
                    g_parts, _, _, _, _ = cls._cluster_bounds(g)
                    same_root = (
                        g["base_slug"].startswith(cl["base_slug"])
                        or cl["base_slug"].startswith(g["base_slug"])
                        or sorted(g["base_slug"].split("_")) == sorted(cl["base_slug"].split("_"))
                    )
                    if same_root and g_parts.isdisjoint(c_parts) and len(g_parts | c_parts) <= exp:
                        g["episodes"].extend(cl["episodes"])
                        if cl.get("title") and ("retreat" in cl["title"].lower() and "retreat" not in g["title"].lower()):
                            g["title"] = cl["title"]
                            g["base_slug"] = cl["base_slug"]
                        placed = True
                        break
                if not placed:
                    groups.append({**cl, "episodes": list(cl["episodes"])})
                consumed.add(idx)
            merged_out.extend(groups)

        for idx, cl in enumerate(clusters):
            if idx not in consumed:
                merged_out.append(cl)
        return merged_out

    @classmethod
    def _consolidate_topic_clusters(cls, clusters: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Consolidates topic series split by per-part subtitles ('Series - Subtitle (X/Y)'),
        sequential workshops ('Title Workshop I..N - Part M'), spelling typos ('Pottapada'/'Potthapada'),
        or distinct per-part titles sharing (archive_id, teacher_slug, expected_parts >= 2).
        """
        from datetime import date as dt_date
        from difflib import SequenceMatcher
        import re
        from deeper_dhamma.catalog import clean_slug

        def _structural_prefix(title: str) -> Optional[Tuple[str, str]]:
            m_ws = re.match(r"^(.+?\bWorkshop)\s+(?:[IVXLCDM]+|\d+)\b\s*$", title, re.IGNORECASE)
            if m_ws:
                p_title = m_ws.group(1).strip()
                p_slug = clean_slug(p_title)
                if p_slug:
                    return p_title, p_slug
            parts_dash = re.split(r"\s+[-–—]\s+", title, maxsplit=1)
            if len(parts_dash) == 2:
                head = parts_dash[0].strip()
                p_slug = clean_slug(head)
                if p_slug and (len(p_slug.split("_")) >= 2 or re.match(r"^(?:mn|dn|sn|an|kn)\d+\b", head, re.IGNORECASE)):
                    return head, p_slug
            return None

        # Pass A: Structural prefix grouping ('Celebrating the Ordinary - ...', 'Satipatthana Workshop 1..8', 'DN1: Brahmajala Sutta ...')
        prefix_groups: Dict[Tuple[int, str, str], List[int]] = {}
        prefix_titles: Dict[Tuple[int, str, str], str] = {}
        for idx, cl in enumerate(clusters):
            pref = _structural_prefix(cl["title"])
            if pref:
                p_title, p_slug = pref
                key = (cl["archive_id"], cl["teacher_slug"], p_slug)
                prefix_groups.setdefault(key, []).append(idx)
                prefix_titles.setdefault(key, p_title)
        for idx, cl in enumerate(clusters):
            if _structural_prefix(cl["title"]) is None:
                key = (cl["archive_id"], cl["teacher_slug"], cl["base_slug"])
                if key in prefix_groups and idx not in prefix_groups[key]:
                    prefix_groups[key].append(idx)

        consumed_a: set = set()
        after_a: List[Dict[str, Any]] = []
        for key, idxs in prefix_groups.items():
            distinct_slugs = {clusters[i]["base_slug"] for i in idxs}
            if len(idxs) < 2 or len(distinct_slugs) < 2:
                continue
            (_arch, _teacher, p_slug) = key
            p_title = prefix_titles[key]
            idxs.sort(key=lambda i: (
                cls._cluster_bounds(clusters[i])[3] or dt_date(1900, 1, 1),
                cls._cluster_bounds(clusters[i])[1] or 0,
            ))
            chains: List[List[int]] = []
            cur_chain: List[int] = []
            for idx in idxs:
                if not cur_chain:
                    cur_chain = [idx]
                    continue
                prev_cl = clusters[cur_chain[-1]]
                cur_cl = clusters[idx]
                p_parts, _, _, p_min_d, p_max_d = cls._cluster_bounds(prev_cl)
                c_parts, _, _, c_min_d, _ = cls._cluster_bounds(cur_cl)
                prev_complete = bool(prev_cl["expected_parts"] and len(p_parts) >= prev_cl["expected_parts"])
                cur_complete = bool(cur_cl["expected_parts"] and len(c_parts) >= cur_cl["expected_parts"])
                gap_ok = True
                if p_max_d and c_min_d and abs((c_min_d - p_max_d).days) > 730:
                    gap_ok = False
                part1_restart = bool(1 in p_parts and 1 in c_parts and p_min_d and c_min_d and abs((c_min_d - p_min_d).days) > 180)
                if gap_ok and not (prev_complete and cur_complete) and not part1_restart:
                    cur_chain.append(idx)
                else:
                    chains.append(cur_chain)
                    cur_chain = [idx]
            if cur_chain:
                chains.append(cur_chain)

            for ch in chains:
                ch_slugs = {clusters[i]["base_slug"] for i in ch}
                if len(ch) < 2 or len(ch_slugs) < 2:
                    continue
                all_eps: List[Dict[str, Any]] = []
                exp_vals: List[int] = []
                years: List[int] = []
                for i in ch:
                    consumed_a.add(i)
                    all_eps.extend(clusters[i]["episodes"])
                    if clusters[i].get("expected_parts"):
                        exp_vals.append(clusters[i]["expected_parts"])
                    if clusters[i].get("year"):
                        years.append(clusters[i]["year"])
                after_a.append({
                    "archive_id": _arch,
                    "base_slug": p_slug,
                    "title": p_title,
                    "year": min(years) if years else None,
                    "teacher_slug": _teacher,
                    "expected_parts": max(exp_vals) if exp_vals else None,
                    "is_retreat": 0,
                    "episodes": all_eps,
                })

        for idx, cl in enumerate(clusters):
            if idx not in consumed_a:
                after_a.append(cl)

        # Pass B: Fuzzy spelling match for typos across incomplete bounded fragments ('Pottapada' vs 'Potthapada')
        incomplete_buckets: Dict[Tuple[int, str, int], List[int]] = {}
        for idx, cl in enumerate(after_a):
            exp = cl.get("expected_parts")
            parts, _, _, _, _ = cls._cluster_bounds(cl)
            if exp and exp >= 2 and 0 < len(parts) < exp:
                incomplete_buckets.setdefault((cl["archive_id"], cl["teacher_slug"], exp), []).append(idx)

        consumed_b: set = set()
        after_b: List[Dict[str, Any]] = []
        for (_arch, _teacher, exp), idxs in incomplete_buckets.items():
            if len(idxs) < 2:
                continue
            idxs.sort(key=lambda i: (
                cls._cluster_bounds(after_a[i])[3] or dt_date(1900, 1, 1),
                cls._cluster_bounds(after_a[i])[1] or 0,
            ))
            used_local: set = set()
            for pos, i in enumerate(idxs):
                if i in used_local:
                    continue
                acc = {**after_a[i], "episodes": list(after_a[i]["episodes"])}
                for j in idxs[pos + 1:]:
                    if j in used_local:
                        continue
                    cand = after_a[j]
                    a_parts, _, _, a_min_d, a_max_d = cls._cluster_bounds(acc)
                    c_parts, _, _, c_min_d, c_max_d = cls._cluster_bounds(cand)
                    if not a_parts.isdisjoint(c_parts) or len(a_parts | c_parts) > exp:
                        continue
                    if a_max_d and c_min_d and abs((c_min_d - a_max_d).days) > 180:
                        continue
                    if SequenceMatcher(None, acc["base_slug"], cand["base_slug"]).ratio() >= 0.88:
                        acc["episodes"].extend(cand["episodes"])
                        if len(cand["title"]) >= len(acc["title"]):
                            acc["title"] = cand["title"]
                            acc["base_slug"] = cand["base_slug"]
                        used_local.add(j)
                if len(acc["episodes"]) > len(after_a[i]["episodes"]):
                    consumed_b.add(i)
                    consumed_b.update(used_local)
                    after_b.append(acc)

        for idx, cl in enumerate(after_a):
            if idx not in consumed_b:
                after_b.append(cl)

        # Pass C: Distinct per-part topic series with matching (archive_id, teacher_slug, expected_parts >= 2) & tight dates
        buckets_c: Dict[Tuple[int, str, int], List[int]] = {}
        for idx, cl in enumerate(after_b):
            exp = cl.get("expected_parts")
            parts, _, _, _, _ = cls._cluster_bounds(cl)
            if exp and exp >= 2 and 0 < len(parts) < exp:
                buckets_c.setdefault((cl["archive_id"], cl["teacher_slug"], exp), []).append(idx)

        consumed_c: set = set()
        final_topics: List[Dict[str, Any]] = []
        for (arch, teacher, exp), idxs in buckets_c.items():
            if len(idxs) < 2:
                continue
            idxs.sort(key=lambda i: (
                cls._cluster_bounds(after_b[i])[3] or dt_date(1900, 1, 1),
                cls._cluster_bounds(after_b[i])[1] or 0,
                after_b[i]["title"],
            ))
            chains: List[List[int]] = []
            cur: List[int] = []
            for idx in idxs:
                if not cur:
                    cur = [idx]
                    continue
                nxt = after_b[idx]
                n_parts, n_min_p, _, n_min_d, _ = cls._cluster_bounds(nxt)
                cur_eps = [ep for i in cur for ep in after_b[i]["episodes"]]
                c_parts = {ep["part_number"] for ep in cur_eps if ep.get("part_number") is not None}
                c_dates = [ep["date_obj"] for ep in cur_eps if ep.get("date_obj") is not None]
                c_max_d = max(c_dates) if c_dates else None
                c_max_p = max(c_parts) if c_parts else 0
                dates_ok = bool(c_max_d and n_min_d and 0 <= (n_min_d - c_max_d).days <= 45)
                order_ok = bool((n_min_p is not None and n_min_p > c_max_p) or (c_max_d and n_min_d and (n_min_d - c_max_d).days <= 7))
                if c_parts.isdisjoint(n_parts) and len(c_parts | n_parts) <= exp and dates_ok and order_ok:
                    cur.append(idx)
                else:
                    chains.append(cur)
                    cur = [idx]
            if cur:
                chains.append(cur)

            for ch in chains:
                if len(ch) < 2:
                    continue
                ordered = sorted(
                    (after_b[i] for i in ch),
                    key=lambda c: (cls._cluster_bounds(c)[1] or 0, cls._cluster_bounds(c)[3] or dt_date(1900, 1, 1)),
                )
                word_lists = [c["title"].split() for c in ordered]
                common_words: List[str] = []
                for pos_w in range(min(len(w) for w in word_lists)):
                    w0 = word_lists[0][pos_w]
                    if all(wl[pos_w].lower() == w0.lower() for wl in word_lists[1:]):
                        common_words.append(w0)
                    else:
                        break
                if len(common_words) >= 2:
                    merged_title = " ".join(common_words).rstrip(" -–—:")
                else:
                    merged_title = f"{ordered[0]['title']} – {ordered[-1]['title']}"
                merged_slug = clean_slug(merged_title) or ordered[0]["base_slug"]
                merged_eps = [ep for c in ordered for ep in c["episodes"]]
                years = [c["year"] for c in ordered if c.get("year")]
                consumed_c.update(ch)
                final_topics.append({
                    "archive_id": arch,
                    "base_slug": merged_slug,
                    "title": merged_title,
                    "year": min(years) if years else None,
                    "teacher_slug": teacher,
                    "expected_parts": exp,
                    "is_retreat": 0,
                    "episodes": merged_eps,
                })

        for idx, cl in enumerate(after_b):
            if idx not in consumed_c:
                final_topics.append(cl)
        return final_topics

    def sync_talk_series(self) -> Dict[str, int]:
        """
        Groups multi-part episodes into named `talk_series` collections using
        multi-factor high-confidence matching:
          - Parsed series title & normalized slug (without part/teacher suffixes)
          - True talk date (prioritizing explicit dates in the title over upload_date)
          - Teacher identity (retreat/event series allow multiple teachers;
            sutta/topic series are anchored by primary_teacher)
          - Chronological continuity & part-1 restart detection so different
            years/versions of the same talk title remain distinct collections.
        Idempotent: safe to run after every `sync` or catalog update.
        """
        from datetime import date as dt_date
        import re
        from deeper_dhamma.catalog import identify_primary_teacher, parse_series_info

        def _to_date_obj(d_str: str, fallback_yr: Optional[int]) -> Optional[dt_date]:
            if d_str:
                m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", str(d_str))
                if m:
                    try:
                        return dt_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
                    except ValueError:
                        pass
                m_yr = re.match(r"^(\d{4})$", str(d_str))
                if m_yr:
                    return dt_date(int(m_yr.group(1)), 1, 1)
            if fallback_yr and fallback_yr > 0:
                return dt_date(int(fallback_yr), 1, 1)
            return None

        with self._get_connection() as conn:
            ep_rows = conn.execute(
                """
                SELECT id, archive_id, title, date, year, primary_teacher
                FROM episodes
                ORDER BY id;
                """
            ).fetchall()

        # Group parsed candidates by anchor key before chronological splitting
        retreat_buckets: Dict[Tuple[int, str, int], List[Dict[str, Any]]] = {}
        topic_buckets: Dict[Tuple[int, str, str], List[Dict[str, Any]]] = {}

        for row in ep_rows:
            ep_id = row["id"]
            ep_archive_id = int(row["archive_id"] or 1)
            title = row["title"] or ""
            db_date = row["date"] or ""
            db_year = int(row["year"]) if row["year"] else 0
            upload_compact = db_date.replace("-", "") if db_date else (str(db_year) if db_year else "")

            info = parse_series_info(title, upload_compact)
            if not info:
                continue

            teacher_slug = row["primary_teacher"] or ""
            if not teacher_slug or teacher_slug == "unknown_teacher":
                t_slug, _ = identify_primary_teacher(title)
                teacher_slug = t_slug or "unknown_teacher"

            talk_year = info["talk_year"] or (db_year if db_year > 0 else 0)
            talk_date = info["talk_date"] if info["date_source"] != "unknown" else (db_date or str(talk_year or ""))
            date_obj = _to_date_obj(talk_date, talk_year)

            item = {
                "episode_id": ep_id,
                "archive_id": ep_archive_id,
                "series_title": info["series_title"],
                "base_slug": info["base_slug"],
                "part_number": info["part_number"],
                "expected_parts": info["expected_parts"],
                "talk_year": talk_year,
                "talk_date": talk_date,
                "date_source": info["date_source"],
                "date_obj": date_obj,
                "teacher_slug": teacher_slug,
                "is_retreat": info["is_retreat"],
            }

            if info["is_retreat"]:
                # Check if series_title already embeds a year (e.g. "2026 Rains Retreat")
                m_yr_in_title = re.search(r"\b(19\d\d|20\d\d)\b", info["series_title"])
                anchor_year = int(m_yr_in_title.group(1)) if m_yr_in_title else talk_year
                retreat_buckets.setdefault((ep_archive_id, info["base_slug"], anchor_year), []).append(item)
            else:
                topic_buckets.setdefault((ep_archive_id, info["base_slug"], teacher_slug), []).append(item)

        retreat_clusters: List[Dict[str, Any]] = []
        topic_clusters: List[Dict[str, Any]] = []

        # 1. Retreat / Event buckets (already year- and archive-scoped; multi-teacher allowed)
        for (ep_archive_id, base_slug, anchor_year), items in retreat_buckets.items():
            items.sort(key=lambda x: (x["part_number"] or 0, x["talk_date"] or "", x["episode_id"]))
            teachers_in_series = {x["teacher_slug"] for x in items if x["teacher_slug"] != "unknown_teacher"}
            teacher_col = next(iter(teachers_in_series)) if len(teachers_in_series) == 1 else "multiple"
            exp_vals = [x["expected_parts"] for x in items if x["expected_parts"] is not None]
            retreat_clusters.append({
                "archive_id": ep_archive_id,
                "base_slug": base_slug,
                "title": items[0]["series_title"],
                "year": anchor_year or (items[0]["talk_year"] or None),
                "teacher_slug": teacher_col,
                "expected_parts": max(exp_vals) if exp_vals else None,
                "is_retreat": 1,
                "episodes": items,
            })

        # 2. Teacher-anchored Sutta / Topic buckets (split by chronological version, archive-scoped)
        for (ep_archive_id, base_slug, teacher_slug), items in topic_buckets.items():
            items.sort(key=lambda x: (
                x["date_obj"] or dt_date(1900, 1, 1),
                x["part_number"] or 0,
                x["episode_id"],
            ))
            versions: List[List[Dict[str, Any]]] = []
            current_ver: List[Dict[str, Any]] = []
            prev_date: Optional[dt_date] = None
            seen_part1_dates: List[dt_date] = []

            for it in items:
                d_obj = it["date_obj"]
                split_new = False
                if current_ver and d_obj and prev_date:
                    gap_days = (d_obj - prev_date).days
                    if gap_days > 730:
                        split_new = True
                    elif it["part_number"] == 1 and seen_part1_dates:
                        # A fresh Part 1 > 180 days after an earlier Part 1 with a different talk date
                        if all(abs((d_obj - p1_d).days) > 180 for p1_d in seen_part1_dates):
                            split_new = True

                if split_new:
                    versions.append(current_ver)
                    current_ver = []
                    seen_part1_dates = []

                current_ver.append(it)
                if d_obj:
                    prev_date = d_obj
                    if it["part_number"] == 1:
                        seen_part1_dates.append(d_obj)

            if current_ver:
                versions.append(current_ver)

            for ver_items in versions:
                ver_items.sort(key=lambda x: (x["part_number"] or 0, x["talk_date"] or "", x["episode_id"]))
                years_present = [x["talk_year"] for x in ver_items if x["talk_year"]]
                ver_year = min(years_present) if years_present else None
                exp_vals = [x["expected_parts"] for x in ver_items if x["expected_parts"] is not None]
                topic_clusters.append({
                    "archive_id": ep_archive_id,
                    "base_slug": base_slug,
                    "title": ver_items[0]["series_title"],
                    "year": ver_year,
                    "teacher_slug": teacher_slug,
                    "expected_parts": max(exp_vals) if exp_vals else None,
                    "is_retreat": 0,
                    "episodes": ver_items,
                })

        retreat_clusters = self._consolidate_retreat_clusters(retreat_clusters)
        topic_clusters = self._consolidate_topic_clusters(topic_clusters)

        final_clusters: List[Dict[str, Any]] = []
        used_retreat_slugs: set = set()
        for cl in retreat_clusters:
            cl["episodes"].sort(key=lambda x: (x["part_number"] or 0, x["talk_date"] or "", x["episode_id"]))
            teachers_in_series = {x["teacher_slug"] for x in cl["episodes"] if x["teacher_slug"] != "unknown_teacher"}
            cl["teacher_slug"] = next(iter(teachers_in_series)) if len(teachers_in_series) == 1 else "multiple"
            yr_val = cl["year"]
            base_slug = cl["base_slug"]
            starts_with_yr = bool(re.match(r"^(19\d\d|20\d\d)_", base_slug))
            base_out_slug = base_slug if starts_with_yr or not yr_val else f"{yr_val}_{base_slug}"
            slug = base_out_slug
            occ = 1
            while (cl["archive_id"], slug) in used_retreat_slugs:
                occ += 1
                slug = f"{base_out_slug}_v{occ}"
            used_retreat_slugs.add((cl["archive_id"], slug))
            cl["slug"] = slug
            final_clusters.append(cl)

        used_topic_slugs: Dict[Tuple[int, str], int] = {}
        topic_clusters.sort(key=lambda c: (c["archive_id"], c["year"] or 9999, c["teacher_slug"], c["base_slug"], c["title"]))
        for cl in topic_clusters:
            cl["episodes"].sort(key=lambda x: (x["part_number"] or 0, x["talk_date"] or "", x["episode_id"]))
            years_present = [x["talk_year"] for x in cl["episodes"] if x["talk_year"]]
            ver_year = min(years_present) if years_present else cl["year"]
            cl["year"] = ver_year
            yr_prefix = str(ver_year) if ver_year else "unknown"
            base_ver_slug = f"{yr_prefix}_{cl['teacher_slug']}_{cl['base_slug']}"
            occ_key = (cl["archive_id"], base_ver_slug)
            occ = used_topic_slugs.get(occ_key, 0) + 1
            used_topic_slugs[occ_key] = occ
            cl["slug"] = base_ver_slug if occ == 1 else f"{base_ver_slug}_v{occ}"
            final_clusters.append(cl)

        linked_count = 0
        with self._get_connection() as conn:
            with conn:
                conn.execute("DELETE FROM series_episodes;")
                conn.execute("DELETE FROM talk_series;")

                for cl in final_clusters:
                    cur = conn.execute(
                        """
                        INSERT INTO talk_series (
                            archive_id, slug, title, year, teacher_slug, expected_parts, is_retreat, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                        ON CONFLICT(archive_id, slug) DO UPDATE SET
                            title = excluded.title,
                            year = excluded.year,
                            teacher_slug = excluded.teacher_slug,
                            expected_parts = MAX(COALESCE(talk_series.expected_parts, 0), COALESCE(excluded.expected_parts, 0)),
                            is_retreat = excluded.is_retreat,
                            updated_at = CURRENT_TIMESTAMP;
                        """,
                        (
                            cl["archive_id"],
                            cl["slug"],
                            cl["title"],
                            cl["year"],
                            cl["teacher_slug"],
                            cl["expected_parts"],
                            cl["is_retreat"],
                        ),
                    )
                    series_id = cur.lastrowid
                    if not series_id:
                        row_id = conn.execute(
                            "SELECT id FROM talk_series WHERE archive_id = ? AND slug = ?;",
                            (cl["archive_id"], cl["slug"]),
                        ).fetchone()
                        series_id = row_id["id"]

                    ep_tuples = [
                        (series_id, ep["episode_id"], ep["part_number"], ep["expected_parts"], ep["talk_date"])
                        for ep in cl["episodes"]
                    ]
                    conn.executemany(
                        """
                        INSERT INTO series_episodes (
                            series_id, episode_id, part_number, total_parts, talk_date
                        ) VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT(series_id, episode_id) DO UPDATE SET
                            part_number = excluded.part_number,
                            total_parts = excluded.total_parts,
                            talk_date = excluded.talk_date;
                        """,
                        ep_tuples,
                    )
                    linked_count += len(ep_tuples)

        return {
            "series_count": len(final_clusters),
            "linked_episodes": linked_count,
        }

    def has_episode(
        self,
        episode_id: str,
        archive: Optional[Union[str, int]] = None,
    ) -> bool:
        with self._get_connection() as conn:
            archive_id = self._resolve_archive_id(conn, archive) if archive is not None else None
            archive_root_slug = self._archive_slug_for_arg(conn, archive) if archive is not None else None
            candidate_ids = self.pipeline_db.resolve_candidate_uids(
                episode_id,
                include_filepath_like=False,
                archive_root_slug=archive_root_slug,
            )
            placeholders = ", ".join(["?"] * len(candidate_ids))
            if archive_id is not None:
                cur = conn.execute(
                    f"SELECT 1 FROM episodes WHERE id IN ({placeholders}) AND archive_id = ? AND is_transcribed = 1 LIMIT 1;",
                    (*candidate_ids, archive_id),
                )
            else:
                cur = conn.execute(
                    f"SELECT 1 FROM episodes WHERE id IN ({placeholders}) AND is_transcribed = 1 LIMIT 1;",
                    tuple(candidate_ids),
                )
            return cur.fetchone() is not None

    def resolve_audio_path(
        self,
        identifier: str,
        archive_dir: Optional[Union[Path, str]] = None,
        catalog_path: Optional[Union[Path, str]] = None,
    ) -> Tuple[Optional[Path], Optional[str]]:
        """
        Resolves an episode identifier (Podbean ID like 'pbXXXX', filename stem, or raw path)
        to a verified local audio Path in the archive.

        Returns (path, None) on success, or (None, error_message) on failure.
        """
        from deeper_dhamma.catalog import parse_episode_metadata
        from deeper_dhamma.config import CATALOG_PATH

        raw = str(identifier).strip()
        if not raw:
            return None, "Episode identifier cannot be empty."

        p_direct = Path(raw)
        if p_direct.is_file() and p_direct.exists():
            return p_direct, None

        candidates = [raw]
        if not raw.startswith("pb"):
            candidates.append(f"pb{raw}")
        elif raw.startswith("pb") and raw[2:].isdigit():
            candidates.append(raw[2:])

        arch_dir = Path(archive_dir) if archive_dir else ARCHIVE_DIR
        archive_root_slug = None
        for slug, cfg in PODCAST_FEEDS.items():
            try:
                if Path(cfg["archive_dir"]).resolve() == arch_dir.resolve():
                    archive_root_slug = slug
                    break
            except Exception:
                pass
        if catalog_path is not None:
            effective_catalog = Path(catalog_path)
        elif archive_dir is not None and (arch_dir / "catalog.json").exists():
            effective_catalog = arch_dir / "catalog.json"
        else:
            effective_catalog = CATALOG_PATH

        expected_path: Optional[Path] = None

        # 1. Check pipeline_db episode_states
        for cid in candidates:
            fp = self.pipeline_db.get_filepath(cid, archive_root_slug=archive_root_slug)
            if fp:
                p = Path(fp)
                if p.is_file() and p.exists():
                    return p, None
                expected_path = p

        # 2. Check catalog.json
        cat_entry = None
        if effective_catalog and Path(effective_catalog).exists():
            try:
                with open(effective_catalog, "r", encoding="utf-8") as f:
                    for entry in json.load(f):
                        if entry.get("id") in candidates:
                            cat_entry = entry
                            break
            except Exception as e:
                logger.debug(f"Could not read catalog in resolve_audio_path: {e}")

        if cat_entry:
            ep_year, ep_series, filename = parse_episode_metadata(
                cat_entry.get("title", ""), cat_entry.get("upload_date", "")
            )
            for ext in (".mp3", ".m4a"):
                p1 = arch_dir / ep_year / ep_series / f"{filename}{ext}"
                if p1.is_file() and p1.exists():
                    return p1, None
                p2 = arch_dir / ep_year / "standalone" / f"{filename}{ext}"
                if p2.is_file() and p2.exists():
                    return p2, None

            # Check if anywhere in arch_dir matches filename
            for ext in (".mp3", ".m4a", ".wav", ".aac"):
                matches = list(arch_dir.rglob(f"{filename}{ext}"))
                if matches and matches[0].is_file() and matches[0].exists():
                    return matches[0], None

            expected_file = arch_dir / ep_year / ep_series / f"{filename}.mp3"
            return None, f"Audio file for episode '{raw}' not found in local archive ({expected_file}). Run 'python main.py sync' to download it."

        # 3. Check archive for candidate substring
        for cid in candidates:
            matches = list(arch_dir.rglob(f"*{cid}*"))
            for m in matches:
                if m.is_file() and m.exists() and m.suffix.lower() in [".mp3", ".m4a", ".wav", ".aac"]:
                    return m, None

        if expected_path:
            return None, f"Audio file for episode '{raw}' not found in local archive ({expected_path}). Run 'python main.py sync' to download it."

        return None, f"Episode '{raw}' not found in catalog or archive."

    def get_episode(self, episode_id: str) -> Optional[Dict]:
        candidate_ids = self.pipeline_db.resolve_candidate_uids(
            episode_id, include_filepath_like=True
        )
        placeholders = ", ".join(["?"] * len(candidate_ids))
        with self._get_connection() as conn:
            ep = conn.execute(
                f"SELECT * FROM episodes WHERE id IN ({placeholders}) ORDER BY is_transcribed DESC LIMIT 1;",
                tuple(candidate_ids),
            ).fetchone()
            if not ep:
                return None
            ep_dict = dict(ep)
            resolved_id = ep_dict["id"]
            ep_dict["filepath"] = self.pipeline_db.get_filepath(resolved_id) or ""
            try:
                ep_dict["speaker_shares"] = json.loads(ep_dict.get("speaker_shares") or "{}")
            except Exception:
                ep_dict["speaker_shares"] = {}
            try:
                ep_dict["terminology_changelog"] = json.loads(ep_dict.get("terminology_changelog") or "[]")
            except Exception:
                ep_dict["terminology_changelog"] = []

            segs = conn.execute(
                "SELECT * FROM speech_segments WHERE episode_id = ? ORDER BY turn_index ASC;",
                (resolved_id,),
            ).fetchall()
            ep_dict["segments"] = [dict(s) for s in segs]
            words_row = conn.execute(
                "SELECT words_blob FROM episode_words WHERE episode_id = ?;",
                (resolved_id,),
            ).fetchone()
            ep_dict["words_blob"] = bytes(words_row["words_blob"]) if words_row and words_row["words_blob"] else None
            return ep_dict

    def save_episode_words(self, episode_id: str, words_blob: bytes) -> None:
        """Saves compact word timing binary BLOB for an episode."""
        with self._get_connection() as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO episode_words (episode_id, words_blob)
                    VALUES (?, ?)
                    ON CONFLICT(episode_id) DO UPDATE SET
                        words_blob = excluded.words_blob,
                        created_at = CURRENT_TIMESTAMP;
                    """,
                    (episode_id, sqlite3.Binary(words_blob)),
                )

    def get_episode_words(self, episode_id: str) -> Optional[bytes]:
        """Retrieves compact word timing binary BLOB for an episode."""
        with self._get_connection() as conn:
            row = conn.execute(
                "SELECT words_blob FROM episode_words WHERE episode_id = ?;",
                (episode_id,),
            ).fetchone()
            return bytes(row["words_blob"]) if row and row["words_blob"] else None

    def list_episodes(
        self,
        year: Optional[int] = None,
        archive: Optional[Union[str, int]] = None,
    ) -> List[Dict]:
        with self._get_connection() as conn:
            clauses: List[str] = []
            params: List[Any] = []
            if year is not None:
                clauses.append("year = ?")
                params.append(year)
            if archive is not None:
                clauses.append("archive_id = ?")
                params.append(self._resolve_archive_id(conn, archive))
            where_sql = f" WHERE {' AND '.join(clauses)}" if clauses else ""
            rows = conn.execute(
                f"SELECT * FROM episodes{where_sql} ORDER BY date ASC;",
                tuple(params),
            ).fetchall()
            return [dict(r) for r in rows]

    def search_fts(
        self,
        query: str,
        limit: int = 25,
        return_meta: bool = False,
        exact: bool = False,
        archive: Optional[Union[str, int]] = None,
    ) -> Union[List[Dict], Tuple[List[Dict], Dict]]:
        """
        Executes full-text search with automatic tiered query expansion:
          Tier 1: Explicit syntax (if AND, OR, NOT, NEAR used) or Exact phrase
          Tier 2: Content-word proximity match (NEAR - within 15 words)
          Tier 3: Content-word prefix / stem matching (word*)
          Tier 4: Typo auto-correction (difflib against transcript vocabulary)
          Tier 5: Quorum / BM25 ranked 'any content word' match (excludes stopwords)

        If `exact=True`, bypasses Tiers 2-5 and performs strict literal matching only.
        """
        import difflib
        import itertools
        import re

        clean_query = query.replace('\\"', '"').strip()
        words = re.findall(r"[^\W_]+", clean_query.lower())
        if not words:
            return ([], {"tier": "none", "effective_query": query, "corrected": False}) if return_meta else []

        filtered_content = [w for w in words if w not in SEARCH_STOPWORDS]
        has_content_words = bool(filtered_content)
        content_words = filtered_content if has_content_words else words

        with self._get_connection() as conn:
            archive_id = self._resolve_archive_id(conn, archive) if archive is not None else None
            archive_clause = " AND e.archive_id = ?" if archive_id is not None else ""
            sql = f"""
                SELECT
                    e.id as episode_id,
                    e.archive_id,
                    e.title,
                    e.date,
                    e.duration_sec,
                    e.primary_teacher as teacher_slug,
                    e.primary_display as teacher,
                    e.identified_teachers,
                    e.media_url,
                    e.permalink,
                    s.turn_index,
                    s.speaker_slug,
                    s.speaker_display,
                    s.start_sec,
                    s.end_sec,
                    s.text,
                    snippet(transcripts_fts, 1, '<b>', '</b>', '...', 15) as snippet_text
                FROM transcripts_fts
                JOIN speech_segments s ON transcripts_fts.rowid = s.id
                JOIN episodes e ON s.episode_id = e.id
                WHERE transcripts_fts MATCH ?{archive_clause}
                ORDER BY rank
                LIMIT ?;
            """

            def _try_query(q_str: str) -> List[Dict]:
                try:
                    params = (q_str, archive_id, limit) if archive_id is not None else (q_str, limit)
                    res = conn.execute(sql, params).fetchall()
                    return [dict(r) for r in res]
                except sqlite3.OperationalError:
                    return []

            meta = {
                "tier": "exact",
                "original_query": query,
                "effective_query": query,
                "corrected": False,
            }

            # 0. Check for explicit boolean/operator syntax
            has_explicit_syntax = any(op in clean_query for op in [" AND ", " OR ", " NOT ", "NEAR("]) or (
                clean_query.startswith('"') and clean_query.endswith('"') and len(clean_query) > 2
            )
            if has_explicit_syntax:
                rows = _try_query(clean_query)
                if not rows:
                    escaped = '"' + clean_query.replace('"', '""') + '"'
                    rows = _try_query(escaped)
                meta["tier"] = "explicit"
                if return_meta:
                    return rows, meta
                return rows

            # Tier 1: Exact phrase (preserves stopwords) or exact word
            t1_q = f'"{" ".join(words)}"' if len(words) > 1 else words[0]
            rows = _try_query(t1_q)
            if rows or exact:
                meta["tier"] = "exact_phrase" if len(words) > 1 else "exact_word"
                meta["effective_query"] = t1_q
                return (rows, meta) if return_meta else rows

            # Tier 2: Content-only proximity match (NEAR) or exact single content word
            if len(words) > 1:
                if len(content_words) > 1:
                    t2_q = f"NEAR({' '.join(content_words)}, 15)"
                    rows = _try_query(t2_q)
                    if rows:
                        meta["tier"] = "proximity"
                        meta["effective_query"] = t2_q
                        return (rows, meta) if return_meta else rows
                elif has_content_words:
                    rows = _try_query(content_words[0])
                    if rows:
                        meta["tier"] = "exact_word"
                        meta["effective_query"] = content_words[0]
                        return (rows, meta) if return_meta else rows

            # Tier 3: Prefix / Stem matching on content words only
            t3_q = " AND ".join(_to_prefix_term(w) for w in content_words)
            rows = _try_query(t3_q)
            if rows:
                meta["tier"] = "prefix"
                meta["effective_query"] = t3_q
                return (rows, meta) if return_meta else rows

            # Tier 4: Typo auto-correction (against transcript vocabulary, content words only)
            vocab_rows = conn.execute("SELECT text FROM speech_segments LIMIT 1000;").fetchall()
            vocab = set(re.findall(r"[a-zA-Z]{3,}", " ".join(r[0] for r in vocab_rows).lower()))
            corrected_content = []
            for w in content_words:
                if w not in vocab and len(w) >= 4 and w not in SEARCH_STOPWORDS:
                    matches = difflib.get_close_matches(w, vocab, n=1, cutoff=0.72)
                    corrected_content.append(matches[0] if matches else w)
                else:
                    corrected_content.append(w)

            is_corrected = corrected_content != content_words
            if is_corrected:
                c_iter = iter(corrected_content)
                corrected_all = [
                    w if (has_content_words and w in SEARCH_STOPWORDS) else next(c_iter, w)
                    for w in words
                ]
                corr_phrase = " ".join(corrected_all)
                t4_exact = f'"{corr_phrase}"' if len(corrected_all) > 1 else corrected_all[0]
                rows = _try_query(t4_exact)
                if not rows and len(corrected_content) > 1:
                    rows = _try_query(f"NEAR({' '.join(corrected_content)}, 15)")
                if not rows:
                    rows = _try_query(" AND ".join(_to_prefix_term(w) for w in corrected_content))
                if rows:
                    meta["tier"] = "auto_corrected"
                    meta["effective_query"] = corr_phrase
                    meta["corrected"] = True
                    return (rows, meta) if return_meta else rows

            # Tier 5: Quorum (>=3 content words) then BM25 ranked 'any content word' match
            active_content = corrected_content if is_corrected else content_words
            if len(active_content) >= 3:
                k = len(active_content) - 1 if len(active_content) <= 4 else max(2, int(len(active_content) * 0.75))
                combos = list(itertools.combinations(active_content, k))[:10]
                if combos:
                    quorum_q = " OR ".join("(" + " AND ".join(_to_prefix_term(w) for w in c) + ")" for c in combos)
                    rows = _try_query(quorum_q)
                    if rows:
                        meta["tier"] = "quorum"
                        meta["effective_query"] = f"{k} of {len(active_content)} key terms"
                        if is_corrected:
                            meta["corrected"] = True
                        return (rows, meta) if return_meta else rows

            if len(active_content) > 1:
                t5_q = " OR ".join(_to_prefix_term(w) for w in active_content)
                rows = _try_query(t5_q)
                if rows:
                    meta["tier"] = "any_word"
                    meta["effective_query"] = t5_q
                    if is_corrected:
                        meta["corrected"] = True
                    return (rows, meta) if return_meta else rows

            meta["tier"] = "none"
            return ([], meta) if return_meta else []

    def suggest_terms(self, query: str, n: int = 3) -> List[str]:
        """Suggests closest matching terms from the transcript vocabulary for typos."""
        import difflib
        import re
        clean_words = re.findall(r"[a-zA-Z]{3,}", query.lower())
        if not clean_words:
            return []
        target = clean_words[0]
        with self._get_connection() as conn:
            rows = conn.execute("SELECT text FROM speech_segments LIMIT 1000;").fetchall()
            if not rows:
                return []
            vocab = set(re.findall(r"[a-zA-Z]{3,}", " ".join(r[0] for r in rows).lower()))
            return difflib.get_close_matches(target, vocab, n=n, cutoff=0.70)

    def record_error(
        self,
        episode_id: str,
        error_message: str,
        operation: Optional[str] = None,
        filepath: Optional[str] = None,
        title: Optional[str] = None,
        error_code: Optional[str] = None,
    ) -> None:
        """
        Records or updates the most recent error associated with an episode/archive file
        in the operational pipeline state database (`pipeline_state.db`).
        """
        self.pipeline_db.record_error(
            episode_id=episode_id,
            error_message=error_message,
            operation=operation,
            filepath=filepath,
            title=title,
            error_code=error_code,
        )

    def get_error(self, episode_id: str) -> Optional[Dict[str, Any]]:
        """Returns error metadata for an episode if an active error is recorded, else None."""
        return self.pipeline_db.get_error(episode_id)

    def check_preflight(
        self,
        episode_id: str,
        operation: str,
        retry_errors: bool = False,
        auto_resolver: Optional[Any] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        Pre-flight check before performing an operation on an episode/file.
        Delegates to `PipelineStateDatabase.check_preflight`.
        """
        return self.pipeline_db.check_preflight(
            episode_id=episode_id,
            operation=operation,
            retry_errors=retry_errors,
            auto_resolver=auto_resolver,
        )

    def clear_error(
        self,
        episode_id: str,
        resolution: Optional[str] = None,
        operation: Optional[str] = None,
    ) -> None:
        """Clears active error tracking fields and marks matching audit history entries cleared."""
        self.pipeline_db.clear_error(
            episode_id,
            resolution=resolution,
            operation=operation,
        )

    def list_errors(self, operation: Optional[str] = None) -> List[Dict[str, Any]]:
        """Returns all episodes that currently have recorded errors in pipeline_state.db."""
        return self.pipeline_db.list_errors(operation=operation)

    def list_error_history(
        self,
        status: Optional[str] = None,
        operation: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Lists chronological active and cleared error audit entries from pipeline_state.db."""
        return self.pipeline_db.list_error_history(
            status=status,
            operation=operation,
            limit=limit,
        )

    def get_error_history_counts(self) -> Dict[str, int]:
        """Returns aggregate active/cleared counts from pipeline_error_history."""
        return self.pipeline_db.get_error_history_counts()

    def generate_markdown(self, episode_id: str) -> str:
        data = self.get_episode(episode_id)
        if not data:
            raise ValueError(f"Episode '{episode_id}' not found in database.")

        stream_link = f"[Stream on Podbean]({data['media_url']})" if data.get("media_url") else "N/A"
        duration_fmt = format_timestamp_hhmmss(data["duration_sec"])

        version_label = format_transcript_version_label(data)
        lines = [
            f"# {data['title']}",
            f"- **Episode ID**: {data['id']}",
            f"- **Transcript Version**: {version_label}",
            f"- **Date**: {data['date']}",
            f"- **Primary Teacher**: {data['primary_display']}",
            f"- **Audio Stream**: {stream_link}",
            f"- **Duration**: {duration_fmt} ({data['duration_sec']:.1f}s)",
        ]

        changelog = data.get("terminology_changelog") or []
        if changelog:
            lines.append(f"- **Terminology Standardizations**: {len(changelog)} term(s) normalized")
            lines.append("")
            lines.append("> [!NOTE]")
            lines.append(f"> **Buddhist Terminology Corrections Applied ({len(changelog)})**:")
            for c in changelog:
                lines.append(f"> - `{c['original']}` -> `{c['replacement']}` ({c.get('count', 1)}x) [{c.get('category', 'general')}]")

        lines.extend(["", "---", ""])

        for seg in data["segments"]:
            ts = format_timestamp_hhmmss(seg["start_sec"])
            lines.append(f"### [{ts}] {seg['speaker_display']}")
            lines.append(seg["text"])
            lines.append("")

        return "\n".join(lines)

    def generate_webvtt(self, episode_id: str) -> str:
        data = self.get_episode(episode_id)
        if not data:
            raise ValueError(f"Episode '{episode_id}' not found in database.")

        version_label = format_transcript_version_label(data)
        vtt_lines = [
            "WEBVTT",
            f"NOTE Title: {data['title']}",
            f"NOTE Episode-ID: {data['id']}",
            f"NOTE Transcript-Version: {version_label}",
            f"NOTE Speaker: {data['primary_display']}",
            f"NOTE Date: {data['date']}",
            "",
        ]

        for seg in data["segments"]:
            start_str = format_timestamp_vtt(seg["start_sec"])
            end_str = format_timestamp_vtt(seg["end_sec"])
            safe_speaker = str(seg.get("speaker_display") or data["primary_display"]).replace(">", "").strip()
            safe_text = (
                str(seg.get("text") or "")
                .replace("&", "&amp;")
                .replace("<", "&lt;")
                .replace(">", "&gt;")
            )
            vtt_lines.append(f"{start_str} --> {end_str}")
            vtt_lines.append(f"<v {safe_speaker}>{safe_text}")
            vtt_lines.append("")

        return "\n".join(vtt_lines)

    def generate_json(self, episode_id: str) -> Dict:
        data = self.get_episode(episode_id)
        if not data:
            raise ValueError(f"Episode '{episode_id}' not found in database.")
        data.pop("words_blob", None)
        return data
