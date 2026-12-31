"""
Static Web Site & SQLite WASM Compiler for Deeper Dhamma.

Compiles an immutable, serverless static web application into dist/:
1. Shards dhamma_transcripts.db and buddhism_lexicon.db into gzipped SQLite shards (core.db.gz, talks_*.db.gz, words_*.db.gz).
2. Stamps PRAGMA user_version = <YYYYMMDD> in each SQLite 100-byte file header and db_manifest.json.
3. Bundles official SQLite WASM engine, FTS5 virtual tables, and Web Worker client.
4. Pre-renders index.html with relative asset links and version stamps.
"""

from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import gzip
import hashlib
import http.server
import json
import logging
import math
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from typing import Callable, Dict, Iterable, List, Optional, Tuple
import urllib.request
import uuid
from pathlib import Path

from deeper_dhamma.config import (
    BUDDHA_MAP_DB_PATH,
    BUDDHISM_LEXICON_DB_PATH,
    BUDDHISM_MAP_DIR,
    DEFAULT_WEB_HOST,
    DEFAULT_WEB_PORT,
    DIST_DIR,
    DIST_OFFLINE_DIR,
    DIST_SITES_DIR,
    MAP_UI_SRC_DIR,
    OFFLINE_RELEASE_DOWNLOAD_URL,
    PIPELINE_DB_PATH,
    PROJECT_ROOT,
    SITE_DATA_ARCHIVE_DIR,
    SITE_DATA_SNAPSHOT_RETENTION,
    SOUTH_ASIA_LANDMASS_PATH,
    TRANSCRIPTS_DB_PATH,
    WORLD_LANDMASS_PATH,
    get_feed_by_code,
    get_feed_config,
    get_site_config,
)
from deeper_dhamma.reconciliation import (
    compute_archive_reconciliation,
    render_about_archive_context,
    render_notes_catalog_section_html,
    render_notes_hero_chips_html,
)
from deeper_dhamma.status import make_progress_bar

logger = logging.getLogger("export_web")

_GITHUB_RECOMMENDED_MAX_BYTES = 50 * 1024 * 1024
_GITHUB_HARD_MAX_BYTES = 100 * 1024 * 1024

WEB_DIR = PROJECT_ROOT / "deeper_dhamma" / "web"
STATIC_SRC_DIR = WEB_DIR / "static"
VIEWS_SRC_DIR = WEB_DIR / "views"

SQLITE_WASM_URL = "https://cdn.jsdelivr.net/npm/@sqlite.org/sqlite-wasm@3.46.1-build1/sqlite-wasm/jswasm/sqlite3.wasm"
SQLITE_JS_URL = "https://cdn.jsdelivr.net/npm/@sqlite.org/sqlite-wasm@3.46.1-build1/sqlite-wasm/jswasm/sqlite3.js"


def ensure_wasm_assets(target_dir: Path) -> None:
    """Ensures official SQLite WASM binary and JS loader are present in target_dir."""
    target_dir.mkdir(parents=True, exist_ok=True)
    wasm_path = target_dir / "sqlite3.wasm"
    js_path = target_dir / "sqlite3.js"

    if not wasm_path.exists():
        logger.info(f"Downloading SQLite WASM engine from {SQLITE_WASM_URL} ...")
        urllib.request.urlretrieve(SQLITE_WASM_URL, wasm_path)
        logger.info(f"[✓] Downloaded sqlite3.wasm ({wasm_path.stat().st_size:,} bytes)")

    if not js_path.exists():
        logger.info(f"Downloading SQLite JS loader from {SQLITE_JS_URL} ...")
        urllib.request.urlretrieve(SQLITE_JS_URL, js_path)
        logger.info(f"[✓] Downloaded sqlite3.js ({js_path.stat().st_size:,} bytes)")


def _copy_lexicon_to_conn(conn: sqlite3.Connection) -> None:
    """Imports reference lexicon tables, views, and FTS5 index from BUDDHISM_LEXICON_DB_PATH."""
    lex_uri = BUDDHISM_LEXICON_DB_PATH.resolve().as_uri()
    logger.debug(f"Importing lexicon reference tables from {lex_uri} ...")
    lex_conn = sqlite3.connect(f"{lex_uri}?mode=ro", uri=True)
    try:
        lex_conn.execute("PRAGMA query_only = ON;")
        # Strip large compressed binary document blobs to keep web bundles light
        conn.execute("DROP TABLE IF EXISTS main.source_documents;")
        conn.execute("""
            CREATE TABLE main.source_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT UNIQUE NOT NULL,
                mirror_url TEXT NOT NULL,
                title TEXT NOT NULL,
                author TEXT NOT NULL,
                publisher TEXT NOT NULL,
                retrieved_date TEXT NOT NULL,
                content_format TEXT NOT NULL,
                uncompressed_bytes INTEGER NOT NULL,
                compressed_bytes INTEGER NOT NULL,
                sha256 TEXT NOT NULL,
                content_compressed BLOB,
                content_text TEXT
            );
        """)
        src_rows = lex_conn.execute(
            "SELECT id, url, mirror_url, title, author, publisher, retrieved_date, content_format, "
            "uncompressed_bytes, compressed_bytes, sha256, NULL, content_text FROM source_documents;"
        ).fetchall()
        conn.executemany("INSERT INTO main.source_documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);", src_rows)

        for tbl in ["terms", "phrase_rules"]:
            schema_row = lex_conn.execute(
                f"SELECT sql FROM sqlite_master WHERE type='table' AND name='{tbl}';"
            ).fetchone()
            if schema_row and schema_row[0]:
                conn.execute(f"DROP TABLE IF EXISTS main.{tbl};")
                conn.execute(schema_row[0])
                rows = lex_conn.execute(f"SELECT * FROM {tbl};").fetchall()
                if rows:
                    placeholders = ",".join(["?"] * len(rows[0]))
                    conn.executemany(f"INSERT INTO main.{tbl} VALUES ({placeholders});", rows)
    finally:
        lex_conn.close()

    conn.execute("DROP VIEW IF EXISTS main.v_terms;")
    conn.execute("""
        CREATE VIEW main.v_terms AS
        SELECT
            t.id,
            t.pali_plain,
            t.pali_diacritic,
            t.category,
            t.translation_bodhi,
            t.translation_sujato,
            t.translation_brahm,
            t.translation_brahmali,
            t.english_description,
            t.context_keywords,
            t.phonetic_variants,
            t.source,
            t.source_document_id,
            COALESCE(t.source_url, s.url) AS source_url,
            s.mirror_url AS source_mirror_url,
            s.title AS source_title,
            s.author AS source_author
        FROM main.terms t
        LEFT JOIN main.source_documents s ON t.source_document_id = s.id;
    """)

    conn.execute("DROP TABLE IF EXISTS main.fts_terms;")
    conn.execute("""
        CREATE VIRTUAL TABLE main.fts_terms USING fts5(
            pali_plain,
            pali_diacritic,
            english_description,
            context_keywords,
            translation_bodhi,
            translation_sujato,
            translation_brahm,
            translation_brahmali,
            content='terms',
            content_rowid='id'
        );
    """)
    conn.execute("INSERT INTO main.fts_terms(fts_terms) VALUES('rebuild');")


def _build_search_vocab_into_conn(
    conn: sqlite3.Connection,
    seg_rows: Iterable[Tuple[Optional[str]]],
    progress_cb: Optional[Callable[[int], None]] = None,
) -> None:
    """Populates search_vocab from transcript segment rows and imported lexicon terms."""
    conn.execute("DROP TABLE IF EXISTS main.search_vocab;")
    conn.execute("""
        CREATE TABLE search_vocab (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            word TEXT UNIQUE NOT NULL,
            count INTEGER NOT NULL
        );
    """)
    vocab_counter: Counter = Counter()
    word_re = re.compile(r"[a-zA-Z]{3,}")
    processed = 0
    for row in seg_rows:
        if row and row[0]:
            vocab_counter.update(word_re.findall(row[0].lower()))
        processed += 1
        if progress_cb and (processed % 2500 == 0):
            progress_cb(processed)
    if progress_cb:
        progress_cb(processed)
    term_rows = conn.execute("SELECT pali_plain, english_description FROM terms;").fetchall()
    for row in term_rows:
        if row[0]:
            vocab_counter.update(word_re.findall(row[0].lower()))
        if row[1]:
            vocab_counter.update(word_re.findall(row[1].lower()))

    conn.executemany(
        "INSERT OR IGNORE INTO search_vocab (word, count) VALUES (?, ?);",
        vocab_counter.most_common(),
    )


class _BuildProgress:
    """Renders single-line CLI build progress across SQLite compilation and gzip sharding."""

    def __init__(self, enabled: bool = True):
        self.enabled = enabled
        self.is_tty = bool(sys.stdout.isatty()) if enabled else False
        self.last_emit = 0.0
        self.last_stage = ""

    def update(self, pct: float, label: str, force: bool = False) -> None:
        if not self.enabled:
            return
        now = time.monotonic()
        clamped = max(0, min(100, int(round(pct))))
        if self.is_tty:
            if not force and label == self.last_stage and (now - self.last_emit) < 0.08:
                return
            bar = make_progress_bar(clamped, 100, width=20)
            line = f"[*] {bar} | {label}"
            sys.stdout.write(f"\r{line:<92}")
            sys.stdout.flush()
        else:
            if not force and label == self.last_stage:
                return
            bar = make_progress_bar(clamped, 100, width=20)
            print(f"[*] {bar} | {label}", flush=True)
        self.last_emit = now
        self.last_stage = label

    def finish(self) -> None:
        if not self.enabled:
            return
        if self.is_tty:
            sys.stdout.write("\r" + " " * 94 + "\r")
            sys.stdout.flush()


def _assign_balanced_shards(weighted_ids: List[Tuple[str, int]], num_shards: int) -> Dict[str, int]:
    """Deterministically assigns episodes across 1..num_shards by stable episode ID hash.

    Using a stable hash of episode_id (rather than greedy byte-weight packing) ensures
    episodes never migrate across shards when transcript text is refined or new talks
    are added, while remaining balanced within ~2-3% across thousands of episodes.
    """
    assignments: Dict[str, int] = {}
    for ep_id, _weight in weighted_ids:
        digest = hashlib.sha256(str(ep_id).encode("utf-8")).digest()
        shard_idx = int.from_bytes(digest[:8], "big") % num_shards
        assignments[ep_id] = shard_idx + 1
    return assignments


def _compress_db_gzip(raw_db_path: Path, gz_path: Path) -> Tuple[int, int, str]:
    """Computes SHA-256 of raw SQLite bytes and writes deterministic gzip level-6 output."""
    hasher = hashlib.sha256()
    raw_bytes = 0
    with open(raw_db_path, "rb") as src_f, open(gz_path, "wb") as dst_f:
        with gzip.GzipFile(filename="", mode="wb", compresslevel=6, fileobj=dst_f, mtime=0) as gz_f:
            while True:
                chunk = src_f.read(1024 * 1024)
                if not chunk:
                    break
                hasher.update(chunk)
                gz_f.write(chunk)
                raw_bytes += len(chunk)
    return raw_bytes, gz_path.stat().st_size, hasher.hexdigest()


def _hash_core_db(conn: sqlite3.Connection) -> str:
    """Computes a canonical SHA-256 digest of core.db domain tables independent of shard routing or PRAGMA user_version."""
    existing_tables = {
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
    }
    hasher = hashlib.sha256()

    def _feed_query(table_label: str, query: str) -> None:
        hasher.update(f"TABLE:{table_label}\n".encode("utf-8"))
        for row in conn.execute(query):
            line = json.dumps(list(row), ensure_ascii=False, separators=(",", ":")) + "\n"
            hasher.update(line.encode("utf-8"))

    if "episodes" in existing_tables:
        ep_cols = [
            r[1]
            for r in conn.execute("PRAGMA table_info(episodes);").fetchall()
            if r[1] not in ("talks_shard", "words_shard")
        ]
        if ep_cols:
            col_sql = ", ".join(ep_cols)
            _feed_query("episodes", f"SELECT {col_sql} FROM episodes ORDER BY id ASC;")

    if "teachers" in existing_tables:
        _feed_query(
            "teachers",
            "SELECT slug, display_name, default_role, color FROM teachers ORDER BY slug ASC;",
        )

    if "episode_teachers" in existing_tables and "teachers" in existing_tables:
        _feed_query(
            "episode_teachers",
            "SELECT et.episode_id, t.slug, et.detection_source, et.confidence, et.share "
            "FROM episode_teachers et "
            "JOIN teachers t ON t.id = et.teacher_id "
            "ORDER BY et.episode_id ASC, t.slug ASC, et.detection_source ASC;",
        )

    if "talk_series" in existing_tables:
        _feed_query(
            "talk_series",
            "SELECT slug, title, year, teacher_slug, expected_parts, is_retreat "
            "FROM talk_series ORDER BY slug ASC;",
        )

    if "series_episodes" in existing_tables and "talk_series" in existing_tables:
        _feed_query(
            "series_episodes",
            "SELECT ts.slug, se.episode_id, se.part_number, se.total_parts, se.talk_date "
            "FROM series_episodes se "
            "JOIN talk_series ts ON ts.id = se.series_id "
            "ORDER BY ts.slug ASC, se.episode_id ASC;",
        )

    if "terms" in existing_tables:
        _feed_query("terms", "SELECT * FROM terms ORDER BY id ASC;")

    if "phrase_rules" in existing_tables:
        _feed_query("phrase_rules", "SELECT * FROM phrase_rules ORDER BY id ASC;")

    return hasher.hexdigest()


def _hash_talks_per_episode(conn: sqlite3.Connection) -> Dict[str, str]:
    """Computes a canonical SHA-256 digest of speech_segments per episode_id."""
    ep_hashes: Dict[str, str] = {}
    cur = conn.execute(
        "SELECT episode_id, turn_index, start_sec, end_sec, speaker_slug, speaker_display, text "
        "FROM speech_segments ORDER BY episode_id ASC, turn_index ASC;"
    )
    current_ep: Optional[str] = None
    ep_hasher = None
    for ep_id, turn_index, start_sec, end_sec, speaker_slug, speaker_display, text in cur:
        if ep_id != current_ep:
            if current_ep is not None and ep_hasher is not None:
                ep_hashes[current_ep] = ep_hasher.hexdigest()
            current_ep = ep_id
            ep_hasher = hashlib.sha256()
        row_json = (
            json.dumps(
                [turn_index, start_sec, end_sec, speaker_slug, speaker_display, text],
                ensure_ascii=False,
                separators=(",", ":"),
            )
            + "\n"
        )
        ep_hasher.update(row_json.encode("utf-8"))
    if current_ep is not None and ep_hasher is not None:
        ep_hashes[current_ep] = ep_hasher.hexdigest()
    return ep_hashes


def _hash_words_per_episode(conn: sqlite3.Connection) -> Dict[str, str]:
    """Computes a canonical SHA-256 digest of episode_words blobs per episode_id."""
    ep_hashes: Dict[str, str] = {}
    cur = conn.execute("SELECT episode_id, words_blob FROM episode_words ORDER BY episode_id ASC;")
    for ep_id, words_blob in cur:
        raw_bytes = bytes(words_blob) if words_blob is not None else b""
        ep_hashes[ep_id] = hashlib.sha256(raw_bytes).hexdigest()
    return ep_hashes


def _combine_corpus_sha256(
    core_sha: str,
    talks_ep_hashes: Dict[str, str],
    words_ep_hashes: Dict[str, str],
) -> str:
    """Combines core, per-episode talks, and per-episode words digests into one shard-independent corpus hash."""
    talks_hasher = hashlib.sha256()
    for ep_id, digest in sorted(talks_ep_hashes.items()):
        talks_hasher.update(f"{ep_id}:{digest}\n".encode("utf-8"))

    words_hasher = hashlib.sha256()
    for ep_id, digest in sorted(words_ep_hashes.items()):
        words_hasher.update(f"{ep_id}:{digest}\n".encode("utf-8"))

    final_hasher = hashlib.sha256()
    final_hasher.update(
        f"core:{core_sha}\ntalks:{talks_hasher.hexdigest()}\nwords:{words_hasher.hexdigest()}\n".encode("utf-8")
    )
    return final_hasher.hexdigest()


def _decompress_gz_to_file(gz_path: Path, raw_path: Path) -> None:
    """Streams a .db.gz archive to a temporary SQLite file for inspection."""
    with gzip.open(gz_path, "rb") as src_f, open(raw_path, "wb") as dst_f:
        shutil.copyfileobj(src_f, dst_f, length=1024 * 1024)


def _compute_existing_bundle_corpus_sha256(bundle_dir: Path, manifest: dict) -> str:
    """Returns manifest['corpus_sha256'] or computes it by inspecting an existing sharded bundle."""
    existing_sha = str(manifest.get("corpus_sha256") or "").strip()
    if existing_sha:
        return existing_sha

    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        core_file = (manifest.get("core") or {}).get("file")
        if not core_file:
            raise ValueError("Manifest missing core file entry")
        core_raw = tmp_path / "core.db"
        _decompress_gz_to_file(bundle_dir / core_file, core_raw)
        core_conn = sqlite3.connect(core_raw)
        try:
            core_sha = _hash_core_db(core_conn)
        finally:
            core_conn.close()

        talks_ep_hashes: Dict[str, str] = {}
        for shard_meta in manifest.get("talks", []):
            fname = shard_meta.get("file")
            if not fname:
                continue
            t_raw = tmp_path / f"{shard_meta.get('id', fname)}.db"
            _decompress_gz_to_file(bundle_dir / fname, t_raw)
            t_conn = sqlite3.connect(t_raw)
            try:
                talks_ep_hashes.update(_hash_talks_per_episode(t_conn))
            finally:
                t_conn.close()

        words_ep_hashes: Dict[str, str] = {}
        for shard_meta in manifest.get("words", []):
            fname = shard_meta.get("file")
            if not fname:
                continue
            w_raw = tmp_path / f"{shard_meta.get('id', fname)}.db"
            _decompress_gz_to_file(bundle_dir / fname, w_raw)
            w_conn = sqlite3.connect(w_raw)
            try:
                words_ep_hashes.update(_hash_words_per_episode(w_conn))
            finally:
                w_conn.close()

        return _combine_corpus_sha256(core_sha, talks_ep_hashes, words_ep_hashes)


def _format_snapshot_dirname(version_int: int, corpus_sha256: str, existing_names: set[str]) -> str:
    """Formats a compliant yyyy-mm-dd_v<version> snapshot folder name with collision fallback."""
    if version_int >= 1_000_000_000:
        date_str = datetime.fromtimestamp(version_int).strftime("%Y-%m-%d")
    elif 19900101 <= version_int <= 29991231:
        try:
            date_str = datetime.strptime(str(version_int), "%Y%m%d").strftime("%Y-%m-%d")
        except ValueError:
            date_str = datetime.now().strftime("%Y-%m-%d")
    else:
        date_str = datetime.now().strftime("%Y-%m-%d")

    base_name = f"{date_str}_v{version_int}"
    if base_name not in existing_names:
        return base_name

    short_hash = corpus_sha256[:8] if corpus_sha256 else "dup"
    candidate = f"{base_name}_{short_hash}"
    if candidate not in existing_names:
        return candidate

    counter = 2
    while f"{candidate}_{counter}" in existing_names:
        counter += 1
    return f"{candidate}_{counter}"


def _list_site_data_snapshots(archive_dir: Path) -> List[Dict]:
    """Lists archived site_data snapshots in chronological oldest-first order."""
    if not archive_dir.exists():
        return []

    snapshots: List[Dict] = []
    for entry in archive_dir.iterdir():
        if not entry.is_dir() or entry.name.startswith("."):
            continue
        meta_path = entry / "snapshot_meta.json"
        manifest_path = entry / "db_manifest.json"
        if not meta_path.exists() and not manifest_path.exists():
            continue

        meta: dict = {}
        manifest: dict = {}
        if meta_path.exists():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta = loaded
            except (OSError, json.JSONDecodeError):
                pass
        if manifest_path.exists():
            try:
                loaded = json.loads(manifest_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    manifest = loaded
            except (OSError, json.JSONDecodeError):
                pass

        try:
            version = int(meta.get("version") or manifest.get("version") or 0)
        except (TypeError, ValueError):
            version = 0

        corpus_sha256 = str(meta.get("corpus_sha256") or manifest.get("corpus_sha256") or "").strip()
        archived_at = str(meta.get("archived_at") or "").strip()
        if not archived_at:
            archived_at = datetime.fromtimestamp(
                entry.stat().st_mtime, tz=timezone.utc
            ).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

        snapshots.append({
            "path": entry,
            "name": entry.name,
            "version": version,
            "corpus_sha256": corpus_sha256,
            "archived_at": archived_at,
            "manifest": manifest,
        })

    snapshots.sort(key=lambda item: (item["archived_at"], item["version"], item["name"]))
    return snapshots


def _archive_previous_site_data_snapshot(
    out_dir: Path,
    archive_dir: Path,
    new_corpus_sha256: str,
    max_snapshots: int = SITE_DATA_SNAPSHOT_RETENTION,
) -> Dict:
    """
    Copies the outgoing sharded DB bundle from out_dir into archive_dir before promotion,
    deduplicating by corpus_sha256 and retaining at most max_snapshots unique prior versions.
    """
    if max_snapshots <= 0:
        return {"archived": False, "reason": "disabled"}

    manifest_path = out_dir / "db_manifest.json"
    if not manifest_path.exists():
        return {"archived": False, "reason": "no_prior_bundle"}

    try:
        old_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"archived": False, "reason": "no_prior_bundle"}
    if not isinstance(old_manifest, dict):
        return {"archived": False, "reason": "no_prior_bundle"}

    core_file = (old_manifest.get("core") or {}).get("file")
    if not core_file:
        return {"archived": False, "reason": "no_prior_bundle"}

    shard_files = [
        core_file,
        *[s["file"] for s in old_manifest.get("talks", []) if isinstance(s, dict) and s.get("file")],
        *[s["file"] for s in old_manifest.get("words", []) if isinstance(s, dict) and s.get("file")],
    ]
    if any(not (out_dir / fname).exists() for fname in shard_files):
        return {"archived": False, "reason": "no_prior_bundle"}

    old_corpus_sha = _compute_existing_bundle_corpus_sha256(out_dir, old_manifest)
    if old_corpus_sha == new_corpus_sha256:
        return {
            "archived": False,
            "reason": "unchanged_corpus",
            "corpus_sha256": old_corpus_sha,
        }

    archive_dir.mkdir(parents=True, exist_ok=True)
    existing_snapshots = _list_site_data_snapshots(archive_dir)
    for snap in existing_snapshots:
        snap_sha = snap["corpus_sha256"]
        if not snap_sha and snap["manifest"]:
            try:
                snap_sha = _compute_existing_bundle_corpus_sha256(snap["path"], snap["manifest"])
            except Exception:
                snap_sha = ""
        if snap_sha and snap_sha == old_corpus_sha:
            return {
                "archived": False,
                "reason": "already_archived",
                "corpus_sha256": old_corpus_sha,
                "existing_path": str(snap["path"]),
            }

    try:
        old_version = int(old_manifest.get("version") or 0)
    except (TypeError, ValueError):
        old_version = 0

    existing_names = {p.name for p in archive_dir.iterdir()}
    snap_name = _format_snapshot_dirname(old_version, old_corpus_sha, existing_names)
    target_dir = archive_dir / snap_name
    stage_snap_dir = archive_dir / f".snapshot_stage_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    stage_snap_dir.mkdir(parents=True, exist_ok=True)

    try:
        files_to_copy = ["db_manifest.json", *shard_files]
        for fname in files_to_copy:
            shutil.copy2(out_dir / fname, stage_snap_dir / fname)

        snapshot_meta = {
            "version": old_version,
            "archived_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "corpus_sha256": old_corpus_sha,
            "episodes": old_manifest.get("episodes"),
            "transcribed_episodes": old_manifest.get("transcribed_episodes"),
            "segments": old_manifest.get("segments"),
            "terms": old_manifest.get("terms"),
            "words_count": old_manifest.get("words_count"),
            "total_gz_bytes": old_manifest.get("total_gz_bytes"),
            "files": files_to_copy,
        }
        (stage_snap_dir / "snapshot_meta.json").write_text(
            json.dumps(snapshot_meta, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        stage_snap_dir.replace(target_dir)
    except Exception:
        shutil.rmtree(stage_snap_dir, ignore_errors=True)
        raise

    snapshots_after = _list_site_data_snapshots(archive_dir)
    pruned_names: List[str] = []
    while len(snapshots_after) > max_snapshots:
        oldest = snapshots_after.pop(0)
        shutil.rmtree(oldest["path"])
        pruned_names.append(oldest["name"])

    return {
        "archived": True,
        "path": str(target_dir),
        "version": old_version,
        "corpus_sha256": old_corpus_sha,
        "retained_count": len(snapshots_after),
        "max_snapshots": max_snapshots,
        "pruned": pruned_names,
    }


def _choose_shard_count(total_bytes: int, target_bytes_per_shard: int, min_shards: int = 4) -> int:
    """Computes balanced shard count to keep each gzipped SQLite shard well under host file-size limits."""
    if total_bytes <= 0:
        return 1
    if target_bytes_per_shard <= 0:
        return max(1, min_shards)
    return max(min_shards, int(math.ceil(total_bytes / target_bytes_per_shard)))


def _estimate_archive_shard_counts(
    transcripts_db_path: Path | str,
    archive: str,
    target_talks_raw_bytes: int = 38 * 1024 * 1024,
    target_words_raw_bytes: int = 42 * 1024 * 1024,
    min_shards: int = 4,
) -> Tuple[int, int]:
    """Estimates optimal (num_talks_shards, num_words_shards) for the selected archive."""
    db_p = Path(transcripts_db_path)
    if not db_p.exists():
        return min_shards, min_shards
    try:
        conn = sqlite3.connect(f"{db_p.resolve().as_uri()}?mode=ro", uri=True)
        try:
            ep_cols = {r[1] for r in conn.execute("PRAGMA table_info(episodes);").fetchall()}
            if "archive_id" not in ep_cols:
                return min_shards, min_shards
            key = str(archive).strip().lower()
            row_a = conn.execute(
                "SELECT id FROM archives WHERE lower(code) = ? OR lower(slug) = ? LIMIT 1;",
                (key, key),
            ).fetchone()
            if not row_a:
                return min_shards, min_shards
            aid = int(row_a[0])
            ep_cnt = conn.execute(
                "SELECT COUNT(*) FROM episodes WHERE archive_id = ? AND is_transcribed = 1;",
                (aid,),
            ).fetchone()[0]
            if ep_cnt == 0:
                return 1, 1
            talks_bytes = conn.execute(
                "SELECT COALESCE(SUM(LENGTH(CAST(s.text AS BLOB))), 0) "
                "FROM speech_segments s JOIN episodes e ON e.id = s.episode_id "
                "WHERE e.archive_id = ?;",
                (aid,),
            ).fetchone()[0] or 0
            words_bytes = conn.execute(
                "SELECT COALESCE(SUM(LENGTH(w.words_blob)), 0) "
                "FROM episode_words w JOIN episodes e ON e.id = w.episode_id "
                "WHERE e.archive_id = ?;",
                (aid,),
            ).fetchone()[0] or 0
            return (
                _choose_shard_count(int(talks_bytes), target_talks_raw_bytes, min_shards=min_shards),
                _choose_shard_count(int(words_bytes), target_words_raw_bytes, min_shards=min_shards),
            )
        finally:
            conn.close()
    except sqlite3.Error:
        return min_shards, min_shards


def compile_sharded_static_databases(
    output_dir: Path | str,
    version_int: int,
    num_talks_shards: int = 4,
    num_words_shards: int = 4,
    transcripts_db_path: Path | str = TRANSCRIPTS_DB_PATH,
    show_progress: bool = True,
    snapshot_archive_dir: Optional[Path | str] = None,
    max_snapshots: int = SITE_DATA_SNAPSHOT_RETENTION,
    archive: Optional[str] = None,
) -> dict:
    """
    Compiles a PWA-ready sharded & gzipped database bundle atomically via an isolated temp stage:
    - core.db.gz: episodes (with talks_shard / words_shard routing), teachers, lexicon, search_vocab
    - talks_1..N.db.gz: speech_segments + FTS5 transcripts_fts shards
    - words_1..M.db.gz: episode_words (binary word timings + VBR1 seek trailers) shards
    - db_manifest.json: per-shard byte sizes and SHA-256 digests for incremental updates
    """
    if num_talks_shards < 1 or num_words_shards < 1:
        raise ValueError("num_talks_shards and num_words_shards must both be >= 1")

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    progress = _BuildProgress(enabled=show_progress)
    src_uri = Path(transcripts_db_path).resolve().as_uri()
    src_conn = sqlite3.connect(f"{src_uri}?mode=ro", uri=True)
    src_conn.execute("PRAGMA query_only = ON;")
    # Stage inside out_dir via mkdir() (not tempfile.mkdtemp 0o700 in %TEMP%) so promoted files
    # inherit out_dir's NTFS ACLs and stay on the same filesystem for atomic os.replace().
    stage_dir = out_dir / f".build_stage_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    stage_dir.mkdir(parents=True, exist_ok=True)

    try:
        progress.update(2, "Scanning catalog & computing shard balance", force=True)
        ep_cols = [desc[0] for desc in src_conn.execute("SELECT * FROM episodes LIMIT 0;").description]
        has_archives_table = bool(
            src_conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='archives';").fetchone()
        )
        target_archive_id: Optional[int] = None
        if archive is not None and "archive_id" in ep_cols and has_archives_table:
            key = str(archive).strip().lower()
            a_row = src_conn.execute(
                "SELECT id FROM archives WHERE lower(code) = ? OR lower(slug) = ? LIMIT 1;",
                (key, key),
            ).fetchone()
            if a_row is None:
                raise ValueError(f"Unknown archive '{archive}' in {transcripts_db_path}")
            target_archive_id = int(a_row[0])

        if target_archive_id is not None:
            valid_ep_rows = src_conn.execute(
                """
                SELECT * FROM episodes
                WHERE archive_id = ?
                  AND (
                    (is_transcribed = 1 AND EXISTS (SELECT 1 FROM speech_segments s WHERE s.episode_id = episodes.id))
                    OR (is_transcribed = 0 AND media_url IS NOT NULL AND media_url != '')
                  );
                """,
                (target_archive_id,),
            ).fetchall()
        else:
            valid_ep_rows = src_conn.execute(
                """
                SELECT * FROM episodes
                WHERE (
                    is_transcribed = 1
                    AND EXISTS (SELECT 1 FROM speech_segments s WHERE s.episode_id = episodes.id)
                )
                   OR (is_transcribed = 0 AND media_url IS NOT NULL AND media_url != '');
                """
            ).fetchall()

        if target_archive_id is not None and len(valid_ep_rows) == 0:
            progress.finish()
            return compile_empty_sharded_database(
                out_dir,
                version_int=version_int,
                show_progress=show_progress,
            )

        ep_id_idx = ep_cols.index("id")
        valid_ep_ids = {r[ep_id_idx] for r in valid_ep_rows}

        seg_weights = [
            (ep_id, weight)
            for ep_id, weight in src_conn.execute(
                "SELECT episode_id, COALESCE(SUM(LENGTH(CAST(text AS BLOB))), 0) FROM speech_segments GROUP BY episode_id;"
            ).fetchall()
            if ep_id in valid_ep_ids
        ]
        talks_shard_map = _assign_balanced_shards(seg_weights, num_talks_shards)
        total_seg_rows_est = (
            src_conn.execute(
                "SELECT COUNT(*) FROM speech_segments s JOIN episodes e ON e.id = s.episode_id WHERE e.archive_id = ?;",
                (target_archive_id,),
            ).fetchone()[0]
            if target_archive_id is not None
            else src_conn.execute("SELECT COUNT(*) FROM speech_segments;").fetchone()[0]
        ) or 1

        word_weights = [
            (ep_id, weight)
            for ep_id, weight in src_conn.execute(
                "SELECT episode_id, LENGTH(words_blob) FROM episode_words;"
            ).fetchall()
            if ep_id in valid_ep_ids
        ]
        words_shard_map = _assign_balanced_shards(word_weights, num_words_shards)
        total_words_est = len(word_weights) or 1

        # 1. Build core.db -> core.db.gz in staging directory
        progress.update(6, "Building core.db & importing Pali lexicon", force=True)
        core_raw_path = stage_dir / "core.db"
        core_gz_path = stage_dir / "core.db.gz"
        core_conn = sqlite3.connect(core_raw_path)
        try:
            core_conn.execute("PRAGMA foreign_keys = OFF;")
            for tbl in ("archives", "episodes", "teachers", "episode_teachers", "talk_series", "series_episodes"):
                ddl = src_conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type='table' AND name=?;", (tbl,)
                ).fetchone()
                if ddl and ddl[0]:
                    core_conn.execute(ddl[0])

            if has_archives_table:
                arch_rows = src_conn.execute("SELECT * FROM archives;").fetchall()
                if arch_rows:
                    a_ph = ",".join(["?"] * len(arch_rows[0]))
                    core_conn.executemany(f"INSERT INTO archives VALUES ({a_ph});", arch_rows)

            core_conn.execute("ALTER TABLE episodes ADD COLUMN talks_shard INTEGER;")
            core_conn.execute("ALTER TABLE episodes ADD COLUMN words_shard INTEGER;")

            idx_rows = src_conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='index' "
                "AND tbl_name IN ('archives', 'episodes', 'teachers', 'episode_teachers', 'talk_series', 'series_episodes') AND sql IS NOT NULL;"
            ).fetchall()
            for (idx_sql,) in idx_rows:
                core_conn.execute(idx_sql)
            core_conn.execute("CREATE INDEX IF NOT EXISTS idx_episodes_talks_shard ON episodes(talks_shard);")
            core_conn.execute("CREATE INDEX IF NOT EXISTS idx_episodes_words_shard ON episodes(words_shard);")

            all_core_ep_cols = ep_cols + ["talks_shard", "words_shard"]
            ep_placeholders = ",".join(["?"] * len(all_core_ep_cols))
            ep_col_sql = ",".join(all_core_ep_cols)
            core_ep_rows = [
                tuple(r) + (talks_shard_map.get(r[ep_id_idx]), words_shard_map.get(r[ep_id_idx]))
                for r in valid_ep_rows
            ]
            core_conn.executemany(
                f"INSERT INTO episodes ({ep_col_sql}) VALUES ({ep_placeholders});",
                core_ep_rows,
            )

            teacher_rows = src_conn.execute("SELECT * FROM teachers;").fetchall()
            if teacher_rows:
                t_ph = ",".join(["?"] * len(teacher_rows[0]))
                core_conn.executemany(f"INSERT INTO teachers VALUES ({t_ph});", teacher_rows)

            et_rows = [
                r for r in src_conn.execute("SELECT * FROM episode_teachers;").fetchall()
                if r[1] in valid_ep_ids
            ]
            if et_rows:
                et_ph = ",".join(["?"] * len(et_rows[0]))
                core_conn.executemany(f"INSERT INTO episode_teachers VALUES ({et_ph});", et_rows)

            for view_name in ("v_episode_teachers", "v_talk_series_summary"):
                view_row = src_conn.execute(
                    "SELECT sql FROM sqlite_master WHERE type='view' AND name=?;", (view_name,)
                ).fetchone()
                if view_row and view_row[0]:
                    core_conn.execute(view_row[0])

            has_talk_series = bool(
                src_conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='talk_series';"
                ).fetchone()
            )
            if has_talk_series:
                se_rows = [
                    r for r in src_conn.execute("SELECT * FROM series_episodes;").fetchall()
                    if r[2] in valid_ep_ids
                ]
                valid_series_ids = {r[1] for r in se_rows}
                ts_rows = [
                    r for r in src_conn.execute("SELECT * FROM talk_series;").fetchall()
                    if r[0] in valid_series_ids
                ]
                if ts_rows:
                    ts_ph = ",".join(["?"] * len(ts_rows[0]))
                    core_conn.executemany(f"INSERT INTO talk_series VALUES ({ts_ph});", ts_rows)
                if se_rows:
                    se_ph = ",".join(["?"] * len(se_rows[0]))
                    core_conn.executemany(f"INSERT INTO series_episodes VALUES ({se_ph});", se_rows)

            _copy_lexicon_to_conn(core_conn)

            progress.update(10, "Indexing search_vocab from segments", force=True)
            if target_archive_id is not None:
                seg_vocab_cursor = src_conn.execute(
                    """
                    SELECT s.text FROM speech_segments s
                    JOIN episodes e ON s.episode_id = e.id
                    WHERE e.archive_id = ?
                      AND (e.is_transcribed = 1 OR (e.media_url IS NOT NULL AND e.media_url != ''));
                    """,
                    (target_archive_id,),
                )
            else:
                seg_vocab_cursor = src_conn.execute(
                    """
                    SELECT s.text FROM speech_segments s
                    JOIN episodes e ON s.episode_id = e.id
                    WHERE e.is_transcribed = 1 OR (e.media_url IS NOT NULL AND e.media_url != '');
                    """
                )
            _build_search_vocab_into_conn(
                core_conn,
                seg_vocab_cursor,
                progress_cb=lambda n: progress.update(
                    10.0 + 18.0 * min(1.0, n / total_seg_rows_est),
                    "Indexing search_vocab",
                ),
            )
            core_conn.commit()

            progress.update(28, "VACUUM & compressing core.db.gz", force=True)
            core_conn.isolation_level = None
            core_conn.execute("PRAGMA journal_mode = DELETE;")
            core_conn.execute(f"PRAGMA user_version = {version_int};")
            core_conn.execute("VACUUM;")

            episodes_count = core_conn.execute("SELECT COUNT(*) FROM episodes;").fetchone()[0]
            transcribed_count = core_conn.execute("SELECT COUNT(*) FROM episodes WHERE is_transcribed = 1;").fetchone()[0]
            terms_count = core_conn.execute("SELECT COUNT(*) FROM terms;").fetchone()[0]
            core_content_sha = _hash_core_db(core_conn)
        finally:
            core_conn.close()

        core_raw_bytes, core_gz_bytes, core_sha = _compress_db_gzip(core_raw_path, core_gz_path)
        core_raw_path.unlink(missing_ok=True)

        # 2. Build talks_1..N.db -> .db.gz in one sequential scan
        talks_conns: Dict[int, sqlite3.Connection] = {}
        talks_paths: Dict[int, Tuple[Path, Path]] = {}
        talks_batches: Dict[int, List[Tuple]] = {k: [] for k in range(1, num_talks_shards + 1)}
        talks_ep_counts: Dict[int, set] = {k: set() for k in range(1, num_talks_shards + 1)}
        segments_count = 0

        for k in range(1, num_talks_shards + 1):
            t_raw = stage_dir / f"talks_{k}.db"
            t_gz = stage_dir / f"talks_{k}.db.gz"
            t_conn = sqlite3.connect(t_raw)
            t_conn.execute("""
                CREATE TABLE speech_segments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    episode_id TEXT NOT NULL,
                    turn_index INTEGER NOT NULL,
                    start_sec REAL NOT NULL,
                    end_sec REAL NOT NULL,
                    speaker_slug TEXT NOT NULL,
                    speaker_display TEXT NOT NULL,
                    text TEXT NOT NULL
                );
            """)
            talks_conns[k] = t_conn
            talks_paths[k] = (t_raw, t_gz)

        progress.update(32, f"Distributing speech segments across {num_talks_shards} shards", force=True)
        seg_cur = src_conn.execute(
            "SELECT episode_id, turn_index, start_sec, end_sec, speaker_slug, speaker_display, text "
            "FROM speech_segments ORDER BY id;"
        )
        scanned_segs = 0
        try:
            for row in seg_cur:
                scanned_segs += 1
                shard_k = talks_shard_map.get(row[0])
                if not shard_k:
                    continue
                talks_batches[shard_k].append(row)
                talks_ep_counts[shard_k].add(row[0])
                segments_count += 1
                if len(talks_batches[shard_k]) >= 5000:
                    talks_conns[shard_k].executemany(
                        "INSERT INTO speech_segments (episode_id, turn_index, start_sec, end_sec, speaker_slug, speaker_display, text) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?);",
                        talks_batches[shard_k],
                    )
                    talks_batches[shard_k].clear()
                if scanned_segs % 4000 == 0:
                    progress.update(
                        32.0 + 14.0 * min(1.0, scanned_segs / total_seg_rows_est),
                        "Distributing speech segments",
                    )

            talks_meta = []
            talks_ep_hashes: Dict[str, str] = {}
            for k in range(1, num_talks_shards + 1):
                t_conn = talks_conns[k]
                t_raw, t_gz = talks_paths[k]
                base_pct = 46.0 + (k - 1) * (30.0 / num_talks_shards)
                progress.update(base_pct, f"Building FTS5 index for talks_{k}.db", force=True)
                if talks_batches[k]:
                    t_conn.executemany(
                        "INSERT INTO speech_segments (episode_id, turn_index, start_sec, end_sec, speaker_slug, speaker_display, text) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?);",
                        talks_batches[k],
                    )
                    talks_batches[k].clear()
                t_conn.execute("CREATE INDEX idx_segments_ep_turn ON speech_segments(episode_id, turn_index);")
                t_conn.execute("""
                    CREATE VIRTUAL TABLE transcripts_fts USING fts5(
                        speaker_display,
                        text,
                        content='speech_segments',
                        content_rowid='id'
                    );
                """)
                t_conn.execute("INSERT INTO transcripts_fts(transcripts_fts) VALUES('rebuild');")
                t_conn.execute("INSERT INTO transcripts_fts(transcripts_fts) VALUES('optimize');")
                t_conn.commit()
                t_conn.isolation_level = None
                t_conn.execute("PRAGMA journal_mode = DELETE;")
                t_conn.execute(f"PRAGMA user_version = {version_int};")
                t_conn.execute("VACUUM;")
                talks_ep_hashes.update(_hash_talks_per_episode(t_conn))
                t_conn.close()
                talks_conns.pop(k, None)

                progress.update(
                    base_pct + (18.0 / num_talks_shards),
                    f"Compressing talks_{k}.db.gz",
                    force=True,
                )
                raw_b, gz_b, sha = _compress_db_gzip(t_raw, t_gz)
                t_raw.unlink(missing_ok=True)
                talks_meta.append({
                    "id": f"talks_{k}",
                    "shard": k,
                    "file": t_gz.name,
                    "raw_file": t_raw.name,
                    "raw_bytes": raw_b,
                    "gz_bytes": gz_b,
                    "sha256": sha,
                    "episodes": len(talks_ep_counts[k]),
                })
        finally:
            for c_rem in talks_conns.values():
                try:
                    c_rem.close()
                except Exception:
                    pass

        # 3. Build words_1..M.db -> .db.gz in one sequential scan
        words_conns: Dict[int, sqlite3.Connection] = {}
        words_paths: Dict[int, Tuple[Path, Path]] = {}
        words_ep_counts: Dict[int, int] = {k: 0 for k in range(1, num_words_shards + 1)}
        words_count = 0

        for k in range(1, num_words_shards + 1):
            w_raw = stage_dir / f"words_{k}.db"
            w_gz = stage_dir / f"words_{k}.db.gz"
            w_conn = sqlite3.connect(w_raw)
            w_conn.execute("""
                CREATE TABLE episode_words (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    episode_id TEXT UNIQUE NOT NULL,
                    words_blob BLOB NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
            """)
            words_conns[k] = w_conn
            words_paths[k] = (w_raw, w_gz)

        progress.update(76, f"Distributing word timings across {num_words_shards} shards", force=True)
        w_cur = src_conn.execute("SELECT episode_id, words_blob, created_at FROM episode_words ORDER BY id;")
        words_batches: Dict[int, List[Tuple]] = {k: [] for k in range(1, num_words_shards + 1)}
        try:
            for row in w_cur:
                shard_k = words_shard_map.get(row[0])
                if not shard_k:
                    continue
                words_batches[shard_k].append(row)
                words_ep_counts[shard_k] += 1
                words_count += 1
                if len(words_batches[shard_k]) >= 100:
                    words_conns[shard_k].executemany(
                        "INSERT INTO episode_words (episode_id, words_blob, created_at) VALUES (?, ?, ?);",
                        words_batches[shard_k],
                    )
                    words_batches[shard_k].clear()
                if words_count % 250 == 0:
                    progress.update(
                        76.0 + 6.0 * min(1.0, words_count / total_words_est),
                        "Distributing word timings",
                    )

            words_meta = []
            words_ep_hashes: Dict[str, str] = {}
            for k in range(1, num_words_shards + 1):
                w_conn = words_conns[k]
                w_raw, w_gz = words_paths[k]
                base_pct = 82.0 + (k - 1) * (16.0 / num_words_shards)
                progress.update(base_pct, f"Compressing words_{k}.db.gz", force=True)
                if words_batches[k]:
                    w_conn.executemany(
                        "INSERT INTO episode_words (episode_id, words_blob, created_at) VALUES (?, ?, ?);",
                        words_batches[k],
                    )
                    words_batches[k].clear()
                w_conn.execute("CREATE INDEX idx_episode_words_episode_id ON episode_words(episode_id);")
                w_conn.commit()
                w_conn.isolation_level = None
                w_conn.execute("PRAGMA journal_mode = DELETE;")
                w_conn.execute(f"PRAGMA user_version = {version_int};")
                w_conn.execute("VACUUM;")
                words_ep_hashes.update(_hash_words_per_episode(w_conn))
                w_conn.close()
                words_conns.pop(k, None)

                raw_b, gz_b, sha = _compress_db_gzip(w_raw, w_gz)
                w_raw.unlink(missing_ok=True)
                words_meta.append({
                    "id": f"words_{k}",
                    "shard": k,
                    "file": w_gz.name,
                    "raw_file": w_raw.name,
                    "raw_bytes": raw_b,
                    "gz_bytes": gz_b,
                    "sha256": sha,
                    "episodes": words_ep_counts[k],
                })
        finally:
            for c_rem in words_conns.values():
                try:
                    c_rem.close()
                except Exception:
                    pass

        progress.update(98, "Publishing manifest & sharded bundle", force=True)
        total_raw_bytes = core_raw_bytes + sum(s["raw_bytes"] for s in talks_meta) + sum(s["raw_bytes"] for s in words_meta)
        total_gz_bytes = core_gz_bytes + sum(s["gz_bytes"] for s in talks_meta) + sum(s["gz_bytes"] for s in words_meta)
        corpus_sha256 = _combine_corpus_sha256(core_content_sha, talks_ep_hashes, words_ep_hashes)

        manifest = {
            "format": "sharded_v1",
            "version": version_int,
            "corpus_sha256": corpus_sha256,
            "core": {
                "id": "core",
                "file": core_gz_path.name,
                "raw_file": core_raw_path.name,
                "raw_bytes": core_raw_bytes,
                "gz_bytes": core_gz_bytes,
                "sha256": core_sha,
            },
            "talks": talks_meta,
            "words": words_meta,
            "episodes": episodes_count,
            "transcribed_episodes": transcribed_count,
            "segments": segments_count,
            "terms": terms_count,
            "words_count": words_count,
            "total_raw_bytes": total_raw_bytes,
            "total_gz_bytes": total_gz_bytes,
        }
        (stage_dir / "db_manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        for shard_meta in [manifest["core"], *talks_meta, *words_meta]:
            if shard_meta["gz_bytes"] >= _GITHUB_RECOMMENDED_MAX_BYTES:
                logger.warning(
                    f"Shard '{shard_meta['file']}' is {shard_meta['gz_bytes'] / (1024 * 1024):.2f} MB gzipped "
                    f"(>= 50 MB GitHub large-file warning threshold); consider increasing shard count."
                )

        if snapshot_archive_dir is not None:
            resolved_archive_dir: Optional[Path] = Path(snapshot_archive_dir)
        elif out_dir.resolve() == DIST_DIR.resolve():
            resolved_archive_dir = SITE_DATA_ARCHIVE_DIR
        else:
            resolved_archive_dir = None

        if resolved_archive_dir is not None:
            snapshot_info = _archive_previous_site_data_snapshot(
                out_dir=out_dir,
                archive_dir=resolved_archive_dir,
                new_corpus_sha256=corpus_sha256,
                max_snapshots=max_snapshots,
            )
        else:
            snapshot_info = {"archived": False, "reason": "no_archive_dir"}

        # Promote staged artifacts atomically so an interrupted or blocked build never wipes prior dist/ DBs
        promoted_names = set()
        for staged_file in stage_dir.iterdir():
            dst_file = out_dir / staged_file.name
            try:
                staged_file.replace(dst_file)
            except PermissionError as perm_err:
                if dst_file.exists():
                    try:
                        os.chmod(dst_file, 0o666)
                        staged_file.replace(dst_file)
                    except PermissionError:
                        raise PermissionError(
                            f"Cannot overwrite '{dst_file}' (Access denied). "
                            f"It may be locked by a running server/process or carry restricted "
                            f"Administrator-only ACLs from an earlier elevated build. "
                            f"Close any preview server or remove '{out_dir}' from an elevated "
                            f"PowerShell (`Remove-Item -Recurse -Force \"{out_dir}\"`), then re-run "
                            f"`python main.py web --build`."
                        ) from perm_err
                else:
                    raise
            except OSError:
                shutil.move(str(staged_file), str(dst_file))
            promoted_names.add(staged_file.name)

        for pattern in ("dhamma_web.db*", "core.db*", "talks_*.db*", "words_*.db*", "db_manifest.json"):
            for old_p in out_dir.glob(pattern):
                if old_p.name not in promoted_names:
                    try:
                        old_p.unlink()
                    except OSError:
                        pass

        progress.update(100, "Sharded bundle ready", force=True)
        progress.finish()
    finally:
        src_conn.close()
        shutil.rmtree(stage_dir, ignore_errors=True)

    return {
        "version": version_int,
        "corpus_sha256": corpus_sha256,
        "size_bytes": total_gz_bytes,
        "raw_size_bytes": total_raw_bytes,
        "episodes": episodes_count,
        "transcribed_episodes": transcribed_count,
        "segments": segments_count,
        "terms": terms_count,
        "words": words_count,
        "manifest": manifest,
        "snapshot": snapshot_info,
    }


def _transcripts_db_has_archive_column(db_path: Path | str) -> bool:
    """Returns True if transcripts_db_path exists and its episodes table has an archive_id column."""
    p = Path(db_path)
    if not p.exists():
        return False
    try:
        conn = sqlite3.connect(f"{p.resolve().as_uri()}?mode=ro", uri=True)
        try:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(episodes);").fetchall()}
            return "archive_id" in cols
        finally:
            conn.close()
    except sqlite3.Error:
        return False


def _create_empty_lexicon_schema(conn: sqlite3.Connection) -> None:
    """Creates an empty lexicon schema fallback when buddhism_lexicon.db is absent."""
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS main.source_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            url TEXT UNIQUE NOT NULL,
            mirror_url TEXT NOT NULL,
            title TEXT NOT NULL,
            author TEXT NOT NULL,
            publisher TEXT NOT NULL,
            retrieved_date TEXT NOT NULL,
            content_format TEXT NOT NULL,
            uncompressed_bytes INTEGER NOT NULL,
            compressed_bytes INTEGER NOT NULL,
            sha256 TEXT NOT NULL,
            content_compressed BLOB,
            content_text TEXT
        );
        CREATE TABLE IF NOT EXISTS main.terms (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pali_plain TEXT NOT NULL,
            pali_diacritic TEXT,
            category TEXT,
            translation_bodhi TEXT,
            translation_sujato TEXT,
            translation_brahm TEXT,
            translation_brahmali TEXT,
            english_description TEXT,
            context_keywords TEXT,
            phonetic_variants TEXT,
            source TEXT,
            source_document_id INTEGER,
            source_url TEXT
        );
        CREATE TABLE IF NOT EXISTS main.phrase_rules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pattern TEXT NOT NULL,
            replacement TEXT NOT NULL
        );
        CREATE VIEW IF NOT EXISTS main.v_terms AS
        SELECT
            t.id,
            t.pali_plain,
            t.pali_diacritic,
            t.category,
            t.translation_bodhi,
            t.translation_sujato,
            t.translation_brahm,
            t.translation_brahmali,
            t.english_description,
            t.context_keywords,
            t.phonetic_variants,
            t.source,
            t.source_document_id,
            COALESCE(t.source_url, s.url) AS source_url,
            s.mirror_url AS source_mirror_url,
            s.title AS source_title,
            s.author AS source_author
        FROM main.terms t
        LEFT JOIN main.source_documents s ON t.source_document_id = s.id;
        CREATE VIRTUAL TABLE IF NOT EXISTS main.fts_terms USING fts5(
            pali_plain,
            pali_diacritic,
            english_description,
            context_keywords,
            translation_bodhi,
            translation_sujato,
            translation_brahm,
            translation_brahmali,
            content='terms',
            content_rowid='id'
        );
    """)


def compile_empty_sharded_database(
    output_dir: Path | str,
    version_int: int,
    show_progress: bool = True,
) -> dict:
    """
    Compiles a valid empty sharded SQLite WASM bundle (core + talks_1 + words_1)
    populated with the Pali lexicon so a new archive subdomain (e.g. bp) can
    boot cleanly before its episodes are transcribed.
    """
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    progress = _BuildProgress(enabled=show_progress)
    stage_dir = out_dir / f".build_stage_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    stage_dir.mkdir(parents=True, exist_ok=True)

    try:
        progress.update(10, "Building empty core.db & importing Pali lexicon", force=True)
        core_raw_path = stage_dir / "core.db"
        core_gz_path = stage_dir / "core.db.gz"
        core_conn = sqlite3.connect(core_raw_path)
        try:
            core_conn.executescript("""
                CREATE TABLE episodes (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    date TEXT,
                    year INTEGER,
                    primary_teacher TEXT,
                    primary_display TEXT,
                    media_url TEXT,
                    permalink TEXT,
                    duration_sec REAL NOT NULL,
                    is_multi_speaker INTEGER DEFAULT 0,
                    speaker_shares TEXT,
                    terminology_changelog TEXT,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    identified_teachers TEXT,
                    is_transcribed INTEGER DEFAULT 0,
                    transcript_version INTEGER NOT NULL DEFAULT 1,
                    transcript_updated_at TEXT,
                    content_sha256 TEXT,
                    talks_shard INTEGER,
                    words_shard INTEGER
                );
                CREATE TABLE teachers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    slug TEXT UNIQUE NOT NULL,
                    display_name TEXT NOT NULL,
                    default_role TEXT DEFAULT 'monastic_primary',
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    color TEXT DEFAULT '#f59e0b'
                );
                CREATE TABLE episode_teachers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    episode_id TEXT NOT NULL,
                    teacher_id INTEGER NOT NULL,
                    detection_source TEXT NOT NULL,
                    confidence REAL DEFAULT 1.0,
                    share REAL DEFAULT 0.0,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(episode_id, teacher_id, detection_source)
                );
                CREATE TABLE talk_series (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    slug TEXT UNIQUE NOT NULL,
                    title TEXT NOT NULL,
                    year INTEGER,
                    teacher_slug TEXT,
                    expected_parts INTEGER,
                    is_retreat INTEGER DEFAULT 0,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE series_episodes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    series_id INTEGER NOT NULL,
                    episode_id TEXT NOT NULL,
                    part_number INTEGER,
                    total_parts INTEGER,
                    talk_date TEXT,
                    UNIQUE(series_id, episode_id)
                );
                CREATE INDEX idx_episodes_talks_shard ON episodes(talks_shard);
                CREATE INDEX idx_episodes_words_shard ON episodes(words_shard);
                CREATE VIEW v_episode_teachers AS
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
                CREATE VIEW v_talk_series_summary AS
                SELECT
                    ts.id,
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
                LEFT JOIN series_episodes se ON se.series_id = ts.id
                LEFT JOIN episodes e ON e.id = se.episode_id
                GROUP BY ts.id;
            """)
            if BUDDHISM_LEXICON_DB_PATH.exists():
                _copy_lexicon_to_conn(core_conn)
            else:
                _create_empty_lexicon_schema(core_conn)
            _build_search_vocab_into_conn(core_conn, [])
            core_conn.commit()
            core_conn.isolation_level = None
            core_conn.execute("PRAGMA journal_mode = DELETE;")
            core_conn.execute(f"PRAGMA user_version = {version_int};")
            core_conn.execute("VACUUM;")
            terms_count = core_conn.execute("SELECT COUNT(*) FROM terms;").fetchone()[0]
            core_content_sha = _hash_core_db(core_conn)
        finally:
            core_conn.close()

        core_raw_bytes, core_gz_bytes, core_sha = _compress_db_gzip(core_raw_path, core_gz_path)
        core_raw_path.unlink(missing_ok=True)

        progress.update(55, "Building empty talks_1.db & words_1.db shards", force=True)
        t_raw = stage_dir / "talks_1.db"
        t_gz = stage_dir / "talks_1.db.gz"
        t_conn = sqlite3.connect(t_raw)
        try:
            t_conn.executescript("""
                CREATE TABLE speech_segments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    episode_id TEXT NOT NULL,
                    turn_index INTEGER NOT NULL,
                    start_sec REAL NOT NULL,
                    end_sec REAL NOT NULL,
                    speaker_slug TEXT NOT NULL,
                    speaker_display TEXT NOT NULL,
                    text TEXT NOT NULL
                );
                CREATE INDEX idx_segments_ep_turn ON speech_segments(episode_id, turn_index);
                CREATE VIRTUAL TABLE transcripts_fts USING fts5(
                    speaker_display,
                    text,
                    content='speech_segments',
                    content_rowid='id'
                );
            """)
            t_conn.commit()
            t_conn.isolation_level = None
            t_conn.execute("PRAGMA journal_mode = DELETE;")
            t_conn.execute(f"PRAGMA user_version = {version_int};")
            t_conn.execute("VACUUM;")
        finally:
            t_conn.close()
        t_raw_b, t_gz_b, t_sha = _compress_db_gzip(t_raw, t_gz)
        t_raw.unlink(missing_ok=True)

        w_raw = stage_dir / "words_1.db"
        w_gz = stage_dir / "words_1.db.gz"
        w_conn = sqlite3.connect(w_raw)
        try:
            w_conn.executescript("""
                CREATE TABLE episode_words (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    episode_id TEXT UNIQUE NOT NULL,
                    words_blob BLOB NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX idx_episode_words_episode_id ON episode_words(episode_id);
            """)
            w_conn.commit()
            w_conn.isolation_level = None
            w_conn.execute("PRAGMA journal_mode = DELETE;")
            w_conn.execute(f"PRAGMA user_version = {version_int};")
            w_conn.execute("VACUUM;")
        finally:
            w_conn.close()
        w_raw_b, w_gz_b, w_sha = _compress_db_gzip(w_raw, w_gz)
        w_raw.unlink(missing_ok=True)

        corpus_sha256 = _combine_corpus_sha256(core_content_sha, {}, {})
        talks_meta = [{
            "id": "talks_1",
            "shard": 1,
            "file": "talks_1.db.gz",
            "raw_file": "talks_1.db",
            "raw_bytes": t_raw_b,
            "gz_bytes": t_gz_b,
            "sha256": t_sha,
            "episodes": 0,
        }]
        words_meta = [{
            "id": "words_1",
            "shard": 1,
            "file": "words_1.db.gz",
            "raw_file": "words_1.db",
            "raw_bytes": w_raw_b,
            "gz_bytes": w_gz_b,
            "sha256": w_sha,
            "episodes": 0,
        }]
        total_raw_bytes = core_raw_bytes + t_raw_b + w_raw_b
        total_gz_bytes = core_gz_bytes + t_gz_b + w_gz_b
        manifest = {
            "format": "sharded_v1",
            "version": version_int,
            "corpus_sha256": corpus_sha256,
            "core": {
                "id": "core",
                "file": core_gz_path.name,
                "raw_file": core_raw_path.name,
                "raw_bytes": core_raw_bytes,
                "gz_bytes": core_gz_bytes,
                "sha256": core_sha,
            },
            "talks": talks_meta,
            "words": words_meta,
            "episodes": 0,
            "transcribed_episodes": 0,
            "segments": 0,
            "terms": terms_count,
            "words_count": 0,
            "total_raw_bytes": total_raw_bytes,
            "total_gz_bytes": total_gz_bytes,
        }
        (stage_dir / "db_manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )

        promoted_names = set()
        for staged_file in stage_dir.iterdir():
            dst_file = out_dir / staged_file.name
            staged_file.replace(dst_file)
            promoted_names.add(staged_file.name)

        for pattern in ("dhamma_web.db*", "core.db*", "talks_*.db*", "words_*.db*", "db_manifest.json"):
            for old_p in out_dir.glob(pattern):
                if old_p.name not in promoted_names:
                    old_p.unlink(missing_ok=True)

        progress.update(100, "Empty archive bundle ready", force=True)
        progress.finish()
    finally:
        shutil.rmtree(stage_dir, ignore_errors=True)

    return {
        "version": version_int,
        "corpus_sha256": corpus_sha256,
        "size_bytes": total_gz_bytes,
        "raw_size_bytes": total_raw_bytes,
        "episodes": 0,
        "transcribed_episodes": 0,
        "segments": 0,
        "terms": terms_count,
        "words": 0,
        "manifest": manifest,
        "snapshot": {"archived": False, "reason": "empty_archive"},
    }


def _resolve_repo_path(path_or_str: Path | str) -> Path:
    """Resolves relative paths against PROJECT_ROOT so nothing leaks into parent CWD."""
    p = Path(path_or_str)
    if not p.is_absolute():
        return (PROJECT_ROOT / p).resolve()
    return p.resolve()


def _load_existing_bundle_manifest(out_path: Path) -> dict:
    """Loads and validates an existing db_manifest.json and its DB shards for static-only builds."""
    manifest_path = out_path / "db_manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(
            f"Cannot run static-only build in '{out_path}': missing '{manifest_path.name}'. "
            "Run 'python main.py web --build' first."
        )

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError(
            f"Cannot run static-only build in '{out_path}': invalid '{manifest_path.name}': {exc}"
        ) from exc

    core_file = (manifest.get("core") or {}).get("file")
    required_db_files = [f for f in [core_file] if f]
    for shard_group in ("talks", "words"):
        for shard_meta in manifest.get(shard_group, []):
            if shard_meta.get("file"):
                required_db_files.append(shard_meta["file"])

    if not core_file:
        raise RuntimeError(
            f"Cannot run static-only build in '{out_path}': '{manifest_path.name}' is missing core database metadata. "
            "Run 'python main.py web --build' first."
        )

    missing_files = [name for name in required_db_files if not (out_path / name).exists()]
    if missing_files:
        raise FileNotFoundError(
            f"Cannot run static-only build in '{out_path}': missing database shard(s): {', '.join(missing_files)}. "
            "Run 'python main.py web --build' first."
        )

    return manifest


def _apply_sage_icon_theme(icons_dir: Path) -> None:
    """Recolors saffron SVG view icons and app_icon to the Sage palette for bp exports."""
    if not icons_dir.exists():
        return
    for svg_path in icons_dir.iterdir():
        if not svg_path.is_file() or svg_path.suffix.lower() != ".svg":
            continue
        if svg_path.name != "app_icon.svg" and not svg_path.name.startswith("view_"):
            continue
        svg_text = svg_path.read_text(encoding="utf-8")
        recolored = (
            svg_text
            .replace("#f59e0b", "#10b981")
            .replace("#F59E0B", "#10b981")
            .replace("#fbbf24", "#34d399")
            .replace("#FBBF24", "#34d399")
        )
        if recolored != svg_text:
            svg_path.write_text(recolored, encoding="utf-8", newline="\n")


def export_static_site(
    output_dir: Path | str = DIST_DIR,
    show_progress: bool = True,
    static_only: bool = False,
    snapshot_archive_dir: Optional[Path | str] = None,
    max_snapshots: int = SITE_DATA_SNAPSHOT_RETENTION,
    site: Optional[str] = None,
    local_portal_port: Optional[int] = None,
) -> Path:
    """
    Builds the self-contained static site and SQLite WASM bundle.
    When static_only=True, skips SQLite database compilation and reuses the existing db_manifest.json and shards.
    When site ('dd' or 'bp') is specified, parameterizes branding, Podbean host, theme accent, and CNAME.
    """
    if site is not None and str(site).strip().lower() == "portal":
        return export_portal_site(output_dir=output_dir)

    site_cfg = get_site_config(site) if site is not None else get_site_config("dd")
    site_code = str(site_cfg["code"])
    cname_domain = str(site_cfg["domain"]) if site is not None else "deeperdhamma.com"

    out_path = _resolve_repo_path(output_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    today = datetime.now()
    version_int = int(time.time())
    date_str = today.strftime("%Y-%m-%d")

    banner_title = (
        site_cfg["title"]
        if site_cfg["title"].upper().startswith("BSWA ")
        else f"BSWA {site_cfg['title']}"
    )
    print("\n" + "=" * 80)
    if static_only:
        print(f"{banner_title}: Static Assets Only Compiler")
    else:
        print(f"{banner_title}: Static Web & SQLite WASM Compiler")
    print("=" * 80)
    print(f"[*] Target Directory:    {out_path}")
    if site is not None:
        print(f"[*] Target Subdomain:    {site_code} ({cname_domain})")
    if static_only:
        print(f"[*] Asset Version:       {version_int} (preserving existing DB bundle)")
    else:
        print(f"[*] Database Version:    {version_int} (stamped in SQLite header)")
    print(f"[*] Build Date:          {date_str}")
    print("-" * 80)

    if static_only:
        manifest = _load_existing_bundle_manifest(out_path)
        episodes_count = int(manifest.get("episodes", 0))
        metrics = {
            "episodes": episodes_count,
            "manifest": manifest,
        }
        print(
            f"[i] Skipping SQLite DB compilation; reusing existing bundle "
            f"(DB v{manifest.get('version', 'unknown')}, {episodes_count:,} episodes)"
        )
    elif site_code == "bp" and not _transcripts_db_has_archive_column(TRANSCRIPTS_DB_PATH):
        metrics = compile_empty_sharded_database(
            out_path,
            version_int=version_int,
            show_progress=show_progress,
        )
        manifest = metrics["manifest"]
        print(
            f"[✓] Compiled empty BSWA Podcast bundle: {metrics['size_bytes'] / (1024 * 1024):.2f} MB gzipped "
            f"({metrics['terms']:,} Pali terms ready; episodes pending Phase 2 transcription)"
        )
    else:
        # 1. Compile sharded & gzipped SQLite PWA bundle
        compile_kwargs: dict = {
            "version_int": version_int,
            "show_progress": show_progress,
        }
        if snapshot_archive_dir is not None:
            compile_kwargs["snapshot_archive_dir"] = snapshot_archive_dir
        if max_snapshots != SITE_DATA_SNAPSHOT_RETENTION:
            compile_kwargs["max_snapshots"] = max_snapshots
        if site is not None and _transcripts_db_has_archive_column(TRANSCRIPTS_DB_PATH):
            compile_kwargs["archive"] = site_code
            n_talks, n_words = _estimate_archive_shard_counts(TRANSCRIPTS_DB_PATH, site_code)
            compile_kwargs["num_talks_shards"] = n_talks
            compile_kwargs["num_words_shards"] = n_words
            if snapshot_archive_dir is None and out_path == Path(site_cfg["dist_dir"]).resolve():
                compile_kwargs["snapshot_archive_dir"] = SITE_DATA_ARCHIVE_DIR / site_code
        metrics = compile_sharded_static_databases(out_path, **compile_kwargs)
        manifest = metrics["manifest"]
        print(
            f"[✓] Compiled sharded PWA bundle: {metrics['size_bytes'] / (1024 * 1024):.2f} MB gzipped "
            f"({metrics['raw_size_bytes'] / (1024 * 1024):.2f} MB raw)"
        )
        print(f"    - core.db.gz:            {manifest['core']['gz_bytes'] / (1024 * 1024):.2f} MB gz ({manifest['core']['raw_bytes'] / (1024 * 1024):.2f} MB raw)")
        for s in manifest["talks"]:
            print(f"    - {s['file']:22s} {s['gz_bytes'] / (1024 * 1024):.2f} MB gz ({s['raw_bytes'] / (1024 * 1024):.2f} MB raw, {s['episodes']:,} talks)")
        for s in manifest["words"]:
            print(f"    - {s['file']:22s} {s['gz_bytes'] / (1024 * 1024):.2f} MB gz ({s['raw_bytes'] / (1024 * 1024):.2f} MB raw, {s['episodes']:,} talks)")
        print(f"    - Episodes indexed:      {metrics['episodes']:,} ({metrics['transcribed_episodes']:,} transcribed)")
        print(f"    - Speech segments:       {metrics['segments']:,}")
        print(f"    - Buddhist Pali terms:   {metrics['terms']:,}")
        print(f"    - Word-synced talks:     {metrics.get('words', 0):,}")
        snap = metrics.get("snapshot") or {}
        if snap.get("archived"):
            pruned = snap.get("pruned") or []
            pruned_note = f", pruned {len(pruned)} oldest" if pruned else ""
            print(
                f"[✓] Archived prior site bundle to {snap['path']} "
                f"({snap['retained_count']}/{snap['max_snapshots']} retained{pruned_note})"
            )
        elif snap.get("reason") in ("unchanged_corpus", "already_archived"):
            print(f"[i] Skipped site_data snapshot ({snap['reason']})")

    # 2. Ensure SQLite WASM engine assets exist
    ensure_wasm_assets(STATIC_SRC_DIR)

    expected_entries = {
        "db_manifest.json",
        manifest["core"]["file"],
        *(s["file"] for s in manifest["talks"]),
        *(s["file"] for s in manifest["words"]),
        "index.html",
        "404.html",
        "svc_worker.js",
        ".nojekyll",
        "CNAME",
    }

    # 3. Copy static frontend assets (skips directories like adapters/)
    copied_files = 0
    for src_file in STATIC_SRC_DIR.iterdir():
        if src_file.is_file():
            dst_file = out_path / src_file.name
            shutil.copy2(src_file, dst_file)
            expected_entries.add(src_file.name)
            copied_files += 1

    # Copy static asset subdirectories (icons/, fonts/) if present
    for subdir_name in ("icons", "fonts"):
        sub_src = STATIC_SRC_DIR / subdir_name
        if sub_src.exists() and sub_src.is_dir():
            sub_dst = out_path / subdir_name
            if sub_dst.exists():
                shutil.rmtree(sub_dst)
            shutil.copytree(sub_src, sub_dst)
            expected_entries.add(subdir_name)
            copied_files += len([f for f in sub_src.iterdir() if f.is_file()])

    if str(site_cfg.get("accent") or "").strip().lower() == "sage":
        _apply_sage_icon_theme(out_path / "icons")


    # Mirror pristine local document sources into dist/sources/ for user verification
    sources_src = PROJECT_ROOT / "databases" / "sources"
    if sources_src.exists() and sources_src.is_dir():
        sources_dst = out_path / "sources"
        if sources_dst.exists():
            shutil.rmtree(sources_dst)
        shutil.copytree(
            sources_src,
            sources_dst,
            ignore=shutil.ignore_patterns("dpd.db", "dpd.db-*", "dpd.db.*"),
        )
        expected_entries.add("sources")
        copied_files += len([f for f in sources_dst.iterdir() if f.is_file()])

    print(f"[✓] Copied {copied_files} frontend/WASM assets into {out_path.name}/")

    if site is not None:
        (out_path / "CNAME").write_text(f"{cname_domain}\n", encoding="utf-8", newline="\n")
        manifest_json_path = out_path / "manifest.json"
        if manifest_json_path.exists():
            try:
                pwa_data = json.loads(manifest_json_path.read_text(encoding="utf-8"))
                pwa_data["name"] = str(site_cfg["title"])
                pwa_data["short_name"] = str(site_cfg["short_name"])
                pwa_data["theme_color"] = str(site_cfg["theme_color"])
                if site_code == "bp":
                    pwa_data["description"] = (
                        "Unofficial BSWA Podcast audio archive and independent study tool "
                        "(not officially affiliated with or endorsed by the BSWA). "
                        "Transcript search, synchronized audio reader, and comparative Pali lexicon."
                    )
                manifest_json_path.write_text(
                    json.dumps(pwa_data, indent=2) + "\n",
                    encoding="utf-8",
                    newline="\n",
                )
            except (OSError, json.JSONDecodeError):
                pass

    # 4. Pre-render index.html with relative paths and version stamps
    index_template = VIEWS_SRC_DIR / "index.html"
    if not index_template.exists():
        raise FileNotFoundError(f"Template not found: {index_template}")

    with open(index_template, "r", encoding="utf-8") as f:
        html_src = f.read()

    # Normalize script and stylesheet links to relative paths for zero-config hosting
    html_src = html_src.replace('href="/static/', 'href="./')
    html_src = html_src.replace('src="/static/', 'src="./')

    site_config_payload: Dict[str, object] = {
        "archiveCode": site_code,
        "title": site_cfg["title"],
        "subtitle": site_cfg["subtitle"],
        "domain": cname_domain,
        "canonicalUrl": f"https://{cname_domain}/",
        "portalUrl": site_cfg.get("portal_url", "https://deeperdhamma.com/"),
        "podbeanBaseUrl": site_cfg.get("podbean_base_url", "https://deeperdhamma.podbean.com"),
        "exportPrefix": site_cfg.get("export_prefix", "deeper_dhamma"),
    }
    if local_portal_port is not None:
        site_config_payload["localPortalPort"] = int(local_portal_port)
    site_config_json = json.dumps(site_config_payload, ensure_ascii=False).replace("</", "<\\/")

    reconciliation = compute_archive_reconciliation(
        site_code,
        transcripts_db_path=TRANSCRIPTS_DB_PATH,
        pipeline_db_path=PIPELINE_DB_PATH,
        metrics=metrics,
    )
    about_ctx = render_about_archive_context(reconciliation, site_cfg)

    # Standard template variable interpolation
    rendered_html = (
        html_src
        .replace("{{db_version}}", str(version_int))
        .replace("{{build_date}}", str(date_str))
        .replace("{{total_episodes}}", str(metrics["episodes"]))
        .replace("{{site_config_json}}", site_config_json)
    )
    for ctx_key, ctx_val in about_ctx.items():
        rendered_html = rendered_html.replace(f"{{{{{ctx_key}}}}}", ctx_val)

    if site is not None:
        canonical_url = f"https://{cname_domain}/"
        rendered_html = (
            rendered_html
            .replace('<link rel="canonical" href="https://deeperdhamma.com/">', f'<link rel="canonical" href="{canonical_url}">')
            .replace('<meta property="og:url" content="https://deeperdhamma.com/">', f'<meta property="og:url" content="{canonical_url}">')
        )

    if site_code != "dd":
        site_title = str(site_cfg["title"])
        rendered_html = (
            rendered_html
            .replace('data-archive="dd"', f'data-archive="{site_code}"')
            .replace('<h1 class="brand-title" id="site-title">Deeper Dhamma</h1>', f'<h1 class="brand-title" id="site-title">{site_title}</h1>')
            .replace('<span class="app-loading-title">Deeper Dhamma</span>', f'<span class="app-loading-title">{site_title}</span>')
            .replace('aria-label="Loading Deeper Dhamma"', f'aria-label="Loading {site_title}"')
            .replace(
                '<title>Deeper Dhamma — Unofficial BSWA Audio Archive, Study Tool & Pali Lexicon</title>',
                f'<title>{site_title} — Unofficial BSWA Audio Archive, Study Tool & Pali Lexicon</title>',
            )
            .replace(
                'content="Deeper Dhamma — Unofficial BSWA Audio Archive',
                f'content="{site_title} — Unofficial BSWA Audio Archive',
            )
            .replace(
                'Explore 30+ years of BSWA Deeper Dhamma podcast talks with word-synced transcripts and canonical Pali references.',
                str(site_cfg["home_desc"]),
            )
            .replace(
                'Search teachings, suttas, and transcripts across this unofficial study archive of the BSWA Deeper Dhamma podcast.',
                str(site_cfg["search_desc"]),
            )
        )

    out_index = out_path / "index.html"
    with open(out_index, "w", encoding="utf-8", newline="\n") as f:
        f.write(rendered_html)

    # 4.1 Pre-render 404.html for seamless GitHub Pages SPA routing fallback
    out_404 = out_path / "404.html"
    with open(out_404, "w", encoding="utf-8", newline="\n") as f:
        f.write(rendered_html)

    # 5. Pre-render svc_worker.js with version stamp for atomic cache invalidation
    sw_dist = out_path / "svc_worker.js"
    if sw_dist.exists():
        sw_content = sw_dist.read_text(encoding="utf-8")
        sw_content = sw_content.replace("{{db_version}}", str(version_int))
        sw_dist.write_text(sw_content, encoding="utf-8", newline="\n")
        print(f"[✓] Pre-rendered svc_worker.js with cache version 'deeper_dhamma_shell_{version_int}'")

    # 5.1 Ensure .nojekyll is present to bypass Jekyll build on GitHub Pages
    nojekyll_dist = out_path / ".nojekyll"
    if not nojekyll_dist.exists():
        nojekyll_dist.touch()

    # 6. Prune any leftover files/directories from prior builds after new bundle is ready
    for entry in list(out_path.iterdir()):
        if entry.name in expected_entries:
            continue
        if entry.is_dir():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            try:
                entry.unlink()
            except OSError:
                pass

    preview_cmd = f"python main.py web --site {site_code} --run" if site is not None else "python main.py web --run"
    print(f"[✓] Pre-rendered index.html with relative asset links")
    print("-" * 80)
    print("[✓] Static Site Build Complete!")
    print(f"    To preview locally: {preview_cmd}")
    print(f"    To deploy: Upload the contents of '{out_path}' to GitHub Pages, Cloudflare Pages, or S3.")
    print("=" * 80 + "\n")

    return out_path


def _format_portal_stats_badge(manifest_dir: Path) -> str:
    """Formats a concise stats badge from an archive's db_manifest.json."""
    manifest_path = manifest_dir / "db_manifest.json"
    if not manifest_path.exists():
        return "Transcription in progress"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        transcribed = int(manifest.get("transcribed_episodes") or 0)
        segments = int(manifest.get("segments") or 0)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return "Transcription in progress"
    if transcribed <= 0:
        return "Transcription in progress"
    if segments > 0:
        return f"{transcribed:,} talks · {segments:,} turns"
    return f"{transcribed:,} talks"


def _format_map_stats_badge(manifest_dir: Path) -> str:
    """Formats a concise stats badge from the Ancient India Map db_manifest.json."""
    manifest_path = manifest_dir / "db_manifest.json"
    if not manifest_path.exists():
        return "210 sites · 65 stops · 45 vassas"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        places = int(manifest.get("places_count") or 0)
        stops = int(manifest.get("stops_count") or 0)
        suttas = int(manifest.get("suttas_count") or 0)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return "210 sites · 65 stops · 45 vassas"
    if places <= 0:
        return "Offline Ancient India Atlas"
    return f"{places:,} sites · {stops:,} stops · {suttas:,} suttas"


def _archive_previous_map_snapshot(
    out_dir: Path,
    archive_dir: Path,
    new_content_sha256: str,
    max_snapshots: int = SITE_DATA_SNAPSHOT_RETENTION,
) -> Dict:
    """
    Copies the outgoing Ancient India Map bundle (db_manifest.json + buddha_map.db.gz)
    from out_dir into archive_dir before overwriting, deduplicating by content_sha256
    and retaining at most max_snapshots unique prior versions.
    """
    if max_snapshots <= 0:
        return {"archived": False, "reason": "disabled"}

    manifest_path = out_dir / "db_manifest.json"
    if not manifest_path.exists():
        return {"archived": False, "reason": "no_prior_bundle"}

    try:
        old_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"archived": False, "reason": "no_prior_bundle"}
    if not isinstance(old_manifest, dict):
        return {"archived": False, "reason": "no_prior_bundle"}

    db_file = str(old_manifest.get("db_file") or "buddha_map.db.gz")
    if not (out_dir / db_file).exists():
        return {"archived": False, "reason": "no_prior_bundle"}

    old_sha = str(old_manifest.get("content_sha256") or "").strip()
    if old_sha and old_sha == new_content_sha256:
        return {"archived": False, "reason": "unchanged_corpus", "corpus_sha256": old_sha}

    archive_dir.mkdir(parents=True, exist_ok=True)
    for snap in _list_site_data_snapshots(archive_dir):
        if old_sha and snap["corpus_sha256"] == old_sha:
            return {
                "archived": False,
                "reason": "already_archived",
                "corpus_sha256": old_sha,
                "existing_path": str(snap["path"]),
            }

    try:
        old_version = int(old_manifest.get("version") or 0)
    except (TypeError, ValueError):
        old_version = 0

    existing_names = {p.name for p in archive_dir.iterdir()}
    snap_name = _format_snapshot_dirname(old_version, old_sha or "map", existing_names)
    target_dir = archive_dir / snap_name
    stage_snap_dir = archive_dir / f".snapshot_stage_{os.getpid()}_{uuid.uuid4().hex[:8]}"
    stage_snap_dir.mkdir(parents=True, exist_ok=True)

    try:
        files_to_copy = ["db_manifest.json", db_file]
        for fname in files_to_copy:
            shutil.copy2(out_dir / fname, stage_snap_dir / fname)

        snapshot_meta = {
            "version": old_version,
            "archived_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            "corpus_sha256": old_sha,
            "db_version": old_manifest.get("db_version"),
            "places_count": old_manifest.get("places_count"),
            "stops_count": old_manifest.get("stops_count"),
            "vassas_count": old_manifest.get("vassas_count"),
            "suttas_count": old_manifest.get("suttas_count"),
            "sutta_settings_count": old_manifest.get("sutta_settings_count"),
            "unique_suttas_count": old_manifest.get("unique_suttas_count"),
            "gz_bytes": old_manifest.get("gz_bytes"),
            "files": files_to_copy,
        }
        (stage_snap_dir / "snapshot_meta.json").write_text(
            json.dumps(snapshot_meta, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        stage_snap_dir.replace(target_dir)
    except Exception:
        shutil.rmtree(stage_snap_dir, ignore_errors=True)
        raise

    snapshots_after = _list_site_data_snapshots(archive_dir)
    pruned_names: List[str] = []
    while len(snapshots_after) > max_snapshots:
        oldest = snapshots_after.pop(0)
        shutil.rmtree(oldest["path"])
        pruned_names.append(oldest["name"])

    return {
        "archived": True,
        "path": str(target_dir),
        "version": old_version,
        "corpus_sha256": old_sha,
        "retained_count": len(snapshots_after),
        "max_snapshots": max_snapshots,
        "pruned": pruned_names,
    }


def export_map_site(
    output_dir: Path | str | None = None,
    static_only: bool = False,
    local_portal_port: Optional[int] = None,
    local_dd_port: Optional[int] = None,
    snapshot_archive_dir: Optional[Path | str] = None,
    max_snapshots: int = SITE_DATA_SNAPSHOT_RETENTION,
) -> Path:
    """
    Compiles the offline-first Ancient India Map (map.deeperdhamma.com) static
    distribution backed by consolidated SQLite WASM (buddha_map.db.gz).
    """
    map_cfg = get_site_config("map")
    dd_cfg = get_site_config("dd")
    out_path = _resolve_repo_path(output_dir or map_cfg["dist_dir"])
    out_path.mkdir(parents=True, exist_ok=True)

    if not MAP_UI_SRC_DIR.exists():
        raise FileNotFoundError(f"Map UI source directory not found: {MAP_UI_SRC_DIR}")

    if not static_only:
        if BUDDHISM_MAP_DIR.exists() and (BUDDHISM_MAP_DIR / "buddha_timeline.json").exists():
            from deeper_dhamma.build_map import build_map_database
            build_map_database(
                source_dir=BUDDHISM_MAP_DIR,
                output_db=BUDDHA_MAP_DB_PATH,
                landmass_path=SOUTH_ASIA_LANDMASS_PATH,
                world_landmass_path=WORLD_LANDMASS_PATH,
            )
        elif not BUDDHA_MAP_DB_PATH.exists():
            raise FileNotFoundError(
                f"Neither {BUDDHA_MAP_DB_PATH} nor {BUDDHISM_MAP_DIR} exists to build map site."
            )

    if not BUDDHA_MAP_DB_PATH.exists():
        raise FileNotFoundError(f"Compiled map database not found: {BUDDHA_MAP_DB_PATH}")

    version_int = int(time.time())
    gz_out = out_path / "buddha_map.db.gz"
    manifest_out = out_path / "db_manifest.json"
    if not static_only or not gz_out.exists() or not manifest_out.exists():
        with closing(sqlite3.connect(str(BUDDHA_MAP_DB_PATH))) as conn:
            meta = dict(conn.execute("SELECT key, value FROM map_metadata").fetchall())

        if snapshot_archive_dir is not None:
            resolved_map_archive_dir: Optional[Path] = Path(snapshot_archive_dir)
        elif out_path.resolve() == _resolve_repo_path(map_cfg["dist_dir"]).resolve():
            resolved_map_archive_dir = SITE_DATA_ARCHIVE_DIR / "map"
        else:
            resolved_map_archive_dir = None

        if resolved_map_archive_dir is not None and manifest_out.exists() and gz_out.exists():
            snap = _archive_previous_map_snapshot(
                out_dir=out_path,
                archive_dir=resolved_map_archive_dir,
                new_content_sha256=str(meta.get("content_sha256") or ""),
                max_snapshots=max_snapshots,
            )
            if snap.get("archived"):
                print(f"[i] Archived previous map snapshot to {snap['path']}")

        raw_bytes, gz_bytes, raw_sha256 = _compress_db_gzip(BUDDHA_MAP_DB_PATH, gz_out)
        manifest_payload = {
            "version": version_int,
            "db_version": int(meta.get("schema_version") or 1),
            "db_file": "buddha_map.db.gz",
            "content_sha256": meta.get("content_sha256") or raw_sha256,
            "raw_sha256": raw_sha256,
            "raw_bytes": raw_bytes,
            "gz_bytes": gz_bytes,
            "places_count": int(meta.get("places_count") or 0),
            "stops_count": int(meta.get("stops_count") or 0),
            "vassas_count": int(meta.get("vassas_count") or 0),
            "suttas_count": int(meta.get("suttas_count") or 0),
            "sutta_settings_count": int(meta.get("sutta_settings_count") or meta.get("suttas_count") or 0),
            "unique_suttas_count": int(meta.get("unique_suttas_count") or 0),
            "built_at": int(time.time()),
        }
        manifest_out.write_text(json.dumps(manifest_payload, indent=2), encoding="utf-8", newline="\n")
    else:
        # Keep db_manifest.json intact on static_only rebuilds, but use a fresh
        # timestamp for shell asset query params and svc_worker.js CACHE_NAME so
        # browsers pick up HTML/CSS/JS updates immediately (matching dd/bp).
        pass

    # Copy SQLite WASM assets (reuse static_src_dir if available, else ensure_wasm_assets)
    for wasm_name in ("sqlite3.js", "sqlite3.wasm"):
        src_wasm = STATIC_SRC_DIR / wasm_name
        dst_wasm = out_path / wasm_name
        if src_wasm.exists():
            shutil.copy2(src_wasm, dst_wasm)
    if not (out_path / "sqlite3.js").exists() or not (out_path / "sqlite3.wasm").exists():
        ensure_wasm_assets(out_path)

    # Copy shared self-hosted icons and fonts
    for sub in ("icons", "fonts"):
        src_sub = STATIC_SRC_DIR / sub
        dst_sub = out_path / sub
        if src_sub.exists() and src_sub.is_dir():
            if dst_sub.exists():
                shutil.rmtree(dst_sub)
            shutil.copytree(src_sub, dst_sub)

    # Copy map frontend assets
    for entry in MAP_UI_SRC_DIR.iterdir():
        if entry.name in ("index.html", "svc_worker.js"):
            continue
        dst_entry = out_path / entry.name
        if entry.is_dir():
            if dst_entry.exists():
                shutil.rmtree(dst_entry)
            shutil.copytree(entry, dst_entry)
        elif entry.is_file():
            shutil.copy2(entry, dst_entry)

    site_cfg_payload: Dict[str, object] = {
        "code": "map",
        "title": str(map_cfg["title"]),
        "canonicalUrl": str(map_cfg["canonical_url"]),
        "portalUrl": str(map_cfg["portal_url"]),
        "ddUrl": str(dd_cfg["canonical_url"]),
    }
    if local_portal_port is not None:
        site_cfg_payload["localPortalPort"] = int(local_portal_port)
    if local_dd_port is not None:
        site_cfg_payload["localDdPort"] = int(local_dd_port)
    site_cfg_json = json.dumps(site_cfg_payload, ensure_ascii=False).replace("</", "<\\/")

    html_raw = (MAP_UI_SRC_DIR / "index.html").read_text(encoding="utf-8")
    html_rendered = (
        html_raw
        .replace("{{db_version}}", str(version_int))
        .replace("{{site_config_json}}", site_cfg_json)
    )
    (out_path / "index.html").write_text(html_rendered, encoding="utf-8", newline="\n")
    (out_path / "404.html").write_text(html_rendered, encoding="utf-8", newline="\n")

    sw_raw = (MAP_UI_SRC_DIR / "svc_worker.js").read_text(encoding="utf-8")
    sw_rendered = sw_raw.replace("{{db_version}}", str(version_int))
    (out_path / "svc_worker.js").write_text(sw_rendered, encoding="utf-8", newline="\n")

    (out_path / "CNAME").write_text(f"{map_cfg['domain']}\n", encoding="utf-8", newline="\n")
    nojekyll_path = out_path / ".nojekyll"
    if not nojekyll_path.exists():
        nojekyll_path.touch()

    print(f"[✓] Ancient India Map built at {out_path} ({map_cfg['domain']})")
    return out_path


def _load_offline_manifest_metadata(manifest_path: Optional[Path | str] = None) -> Dict[str, str]:
    """Loads offline release metadata from offline_manifest.json with safe defaults."""
    defaults = {
        "download_url": OFFLINE_RELEASE_DOWNLOAD_URL,
        "size_badge": "~465 MB ZIP",
        "build_date": "",
        "filename": "deeper_dhamma_offline.zip",
        "sha256": "Verified on GitHub Releases",
    }
    path = Path(manifest_path) if manifest_path is not None else (DIST_OFFLINE_DIR / "offline_manifest.json")
    if not path.exists():
        return defaults
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return defaults
        size_bytes = int(data.get("size_bytes") or 0)
        size_text = f"{size_bytes / (1024 * 1024):.0f} MB ZIP" if size_bytes > 0 else defaults["size_badge"]
        raw_ver = data.get("release_version")
        if raw_ver is not None:
            defaults["size_badge"] = f"v{int(raw_ver)} • {size_text}"
        elif size_bytes > 0:
            defaults["size_badge"] = size_text
        build_date = str(data.get("build_date") or "").strip()
        if build_date:
            defaults["build_date"] = f" • {build_date}"
        filename = str(data.get("filename") or "").strip()
        if filename:
            defaults["filename"] = filename
        dl_url = str(data.get("download_url") or "").strip()
        if dl_url:
            defaults["download_url"] = dl_url
        sha256 = str(data.get("sha256") or "").strip()
        if sha256:
            defaults["sha256"] = sha256
    except Exception as exc:
        logger.warning("Could not read offline manifest %s: %s", path, exc)
    return defaults


def _render_evergreen_download_redirect_html(offline_meta: Dict[str, str]) -> str:
    """Renders a lightweight static HTML redirect page for https://deeperdhamma.com/download/."""
    import html as _html

    safe_url_attr = _html.escape(offline_meta["download_url"], quote=True)
    safe_url_js = json.dumps(offline_meta["download_url"]).replace("</", "<\\/")
    safe_filename = _html.escape(offline_meta["filename"])
    safe_sha = _html.escape(offline_meta["sha256"])
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="UTF-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        "  <title>Downloading Deeper Dhamma Offline App...</title>\n"
        f'  <meta http-equiv="refresh" content="0; url={safe_url_attr}">\n'
        '  <meta name="robots" content="noindex">\n'
        "  <style>\n"
        "    body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #090d16; color: #f8fafc; display: flex; align-items: center; justify-content: center; min-height: 100vh; margin: 0; padding: 1.5rem; text-align: center; }\n"
        "    .card { max-width: 520px; padding: 2rem; border-radius: 16px; background: #141d30; border: 1px solid rgba(255,255,255,0.14); }\n"
        "    h1 { font-size: 1.25rem; margin: 0 0 0.75rem; }\n"
        "    p { color: #94a3b8; font-size: 0.92rem; line-height: 1.5; margin: 0.5rem 0; }\n"
        "    a.btn { display: inline-block; margin-top: 1rem; padding: 0.6rem 1.2rem; border-radius: 8px; background: #f59e0b; color: #090d16; font-weight: 700; text-decoration: none; }\n"
        "    .sha { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 0.75rem; word-break: break-all; color: #64748b; margin-top: 1rem; }\n"
        "  </style>\n"
        f"  <script>window.location.replace({safe_url_js});</script>\n"
        "</head>\n"
        "<body>\n"
        '  <main class="card">\n'
        "    <h1>Downloading Deeper Dhamma Offline App</h1>\n"
        f"    <p>Redirecting to <strong>{safe_filename}</strong>&hellip;</p>\n"
        f'    <a class="btn" href="{safe_url_attr}">Start Download</a>\n'
        f'    <p class="sha">SHA-256: {safe_sha}</p>\n'
        '    <p><a href="../" style="color:#94a3b8;">&larr; Back to Portal</a></p>\n'
        "  </main>\n"
        "</body>\n"
        "</html>\n"
    )


def export_portal_site(
    output_dir: Path | str | None = None,
    dd_dir: Optional[Path | str] = None,
    bp_dir: Optional[Path | str] = None,
    map_dir: Optional[Path | str] = None,
    local_ports: Optional[Dict[str, int]] = None,
    offline_manifest_path: Optional[Path | str] = None,
) -> Path:
    """
    Compiles the lightweight apex portal (deeperdhamma.com) with links opening
    dd.deeperdhamma.com, bp.deeperdhamma.com, and map.deeperdhamma.com in
    dedicated tabs and automatic legacy deep-link forwarding to dd.deeperdhamma.com.
    """
    portal_cfg = get_site_config("portal")
    dd_cfg = get_site_config("dd")
    bp_cfg = get_site_config("bp")
    map_cfg = get_site_config("map")

    out_path = _resolve_repo_path(output_dir or portal_cfg["dist_dir"])
    out_path.mkdir(parents=True, exist_ok=True)

    dd_manifest_dir = _resolve_repo_path(dd_dir or dd_cfg["dist_dir"])
    if not (dd_manifest_dir / "db_manifest.json").exists() and (DIST_DIR / "db_manifest.json").exists():
        dd_manifest_dir = DIST_DIR
    bp_manifest_dir = _resolve_repo_path(bp_dir or bp_cfg["dist_dir"])
    map_manifest_dir = _resolve_repo_path(map_dir or map_cfg["dist_dir"])

    portal_template = VIEWS_SRC_DIR / "portal.html"
    if not portal_template.exists():
        raise FileNotFoundError(f"Template not found: {portal_template}")

    offline_meta = _load_offline_manifest_metadata(offline_manifest_path)

    version_int = int(time.time())
    portal_config_payload: Dict[str, object] = {
        "ddUrl": str(dd_cfg["canonical_url"]),
        "bpUrl": str(bp_cfg["canonical_url"]),
        "mapUrl": str(map_cfg["canonical_url"]),
        "offlineDownloadUrl": offline_meta["download_url"],
    }
    if local_ports:
        if "dd" in local_ports:
            portal_config_payload["localDdPort"] = int(local_ports["dd"])
        if "bp" in local_ports:
            portal_config_payload["localBpPort"] = int(local_ports["bp"])
        if "map" in local_ports:
            portal_config_payload["localMapPort"] = int(local_ports["map"])
    portal_config_json = json.dumps(portal_config_payload, ensure_ascii=False).replace("</", "<\\/")

    rendered = (
        portal_template.read_text(encoding="utf-8")
        .replace("{{db_version}}", str(version_int))
        .replace("{{dd_stats_badge}}", _format_portal_stats_badge(dd_manifest_dir))
        .replace("{{bp_stats_badge}}", _format_portal_stats_badge(bp_manifest_dir))
        .replace("{{map_stats_badge}}", _format_map_stats_badge(map_manifest_dir))
        .replace("{{offline_download_url}}", offline_meta["download_url"])
        .replace("{{offline_size_badge}}", offline_meta["size_badge"])
        .replace("{{offline_build_date}}", offline_meta["build_date"])
        .replace("{{offline_sha256}}", offline_meta["sha256"])
        .replace("{{portal_config_json}}", portal_config_json)
    )

    expected_entries = {"index.html", "404.html", "CNAME", ".nojekyll", "icons", "fonts", "download", "svc_worker.js"}
    (out_path / "index.html").write_text(rendered, encoding="utf-8", newline="\n")
    (out_path / "404.html").write_text(rendered, encoding="utf-8", newline="\n")
    (out_path / "CNAME").write_text(f"{portal_cfg['domain']}\n", encoding="utf-8", newline="\n")
    download_dir = out_path / "download"
    download_dir.mkdir(parents=True, exist_ok=True)
    (download_dir / "index.html").write_text(
        _render_evergreen_download_redirect_html(offline_meta),
        encoding="utf-8",
        newline="\n",
    )
    cleanup_sw = (
        "// Self-unregistering cleanup worker for legacy deeperdhamma.com PWA visitors\n"
        "self.addEventListener('install', function () { self.skipWaiting(); });\n"
        "self.addEventListener('activate', function (event) {\n"
        "  event.waitUntil(\n"
        "    caches.keys()\n"
        "      .then(function (keys) { return Promise.all(keys.map(function (k) { return caches.delete(k); })); })\n"
        "      .then(function () { return self.registration.unregister(); })\n"
        "      .then(function () { return self.clients.matchAll({ type: 'window' }); })\n"
        "      .then(function (clients) {\n"
        "        clients.forEach(function (client) { client.navigate(client.url); });\n"
        "      })\n"
        "  );\n"
        "});\n"
    )
    (out_path / "svc_worker.js").write_text(cleanup_sw, encoding="utf-8", newline="\n")
    nojekyll_path = out_path / ".nojekyll"
    if not nojekyll_path.exists():
        nojekyll_path.touch()

    icons_src = STATIC_SRC_DIR / "icons"
    if icons_src.exists() and icons_src.is_dir():
        icons_dst = out_path / "icons"
        if icons_dst.exists():
            shutil.rmtree(icons_dst)
        shutil.copytree(icons_src, icons_dst)

    fonts_src = STATIC_SRC_DIR / "fonts"
    if fonts_src.exists() and fonts_src.is_dir():
        fonts_dst = out_path / "fonts"
        if fonts_dst.exists():
            shutil.rmtree(fonts_dst)
        fonts_dst.mkdir(parents=True, exist_ok=True)
        for font_name in ("plus_jakarta_sans_latin.woff2", "cinzel_latin.woff2"):
            src_font = fonts_src / font_name
            if src_font.is_file():
                shutil.copy2(src_font, fonts_dst / font_name)

    for entry in list(out_path.iterdir()):
        if entry.name in expected_entries:
            continue
        if entry.is_dir():
            shutil.rmtree(entry, ignore_errors=True)
        else:
            try:
                entry.unlink()
            except OSError:
                pass

    print(f"[✓] Portal site built at {out_path} ({portal_cfg['domain']})")
    return out_path


def refresh_site_reconciliation_after_sync(
    feed_slug: str,
    archive_dir: Path | str,
    log: Optional[logging.Logger] = None,
) -> List[Path]:
    """
    Re-renders built static site HTML/assets (`static_only=True`) for `feed_slug`
    after `sync` so the About/Notes reconciliation graph and counts stay current.

    Skips automatically when `archive_dir` does not match the configured feed
    archive directory (e.g. isolated test temp dirs) or when no built bundle exists.
    """
    try:
        feed_cfg = get_feed_config(feed_slug)
        configured_archive = Path(feed_cfg["archive_dir"]).resolve()
        if Path(archive_dir).resolve() != configured_archive:
            return []

        site_code = str(feed_cfg["url_code"])
        targets: List[Tuple[Path, Optional[str]]] = [
            (Path(get_site_config(site_code)["dist_dir"]).resolve(), site_code),
        ]
        if site_code == "dd":
            targets.append((Path(DIST_DIR).resolve(), None))

        refreshed: List[Path] = []
        import contextlib
        import io

        for target_dir, target_site in targets:
            if not (target_dir / "db_manifest.json").exists():
                continue
            with contextlib.redirect_stdout(io.StringIO()):
                export_static_site(
                    target_dir,
                    show_progress=False,
                    static_only=True,
                    site=target_site,
                )
            refreshed.append(target_dir)
            msg = f"[+] Refreshed static site reconciliation graph: {target_dir}"
            if log is not None:
                log.info(msg)
            else:
                print(msg)
        return refreshed
    except Exception as exc:
        warn_msg = f"[!] Post-sync static site refresh notice: {exc}"
        if log is not None:
            log.warning(warn_msg)
        else:
            logger.warning(warn_msg)
        return []


def _is_dist_stale(dist_path: Path, site: Optional[str] = None) -> bool:
    """Checks whether any source asset or database is newer than its corresponding dist/ output."""
    index_out = dist_path / "index.html"
    if not index_out.exists():
        return True
    index_mtime = index_out.stat().st_mtime

    if site == "portal":
        portal_src = VIEWS_SRC_DIR / "portal.html"
        return bool(portal_src.exists() and portal_src.stat().st_mtime > index_mtime)

    if site == "map":
        manifest_out = dist_path / "db_manifest.json"
        if not manifest_out.exists():
            return True
        if BUDDHA_MAP_DB_PATH.exists() and BUDDHA_MAP_DB_PATH.stat().st_mtime > manifest_out.stat().st_mtime:
            return True
        if MAP_UI_SRC_DIR.exists():
            for p in MAP_UI_SRC_DIR.rglob("*"):
                if p.is_file() and p.stat().st_mtime > index_mtime:
                    return True
        for subdir_name in ("icons", "fonts"):
            sub_dir = STATIC_SRC_DIR / subdir_name
            if sub_dir.exists():
                for p in sub_dir.iterdir():
                    if p.is_file() and p.stat().st_mtime > index_mtime:
                        return True
        return False

    manifest_out = dist_path / "db_manifest.json"
    if not manifest_out.exists():
        return True
    manifest_mtime = manifest_out.stat().st_mtime

    db_candidates = [
        TRANSCRIPTS_DB_PATH,
        BUDDHISM_LEXICON_DB_PATH,
    ]
    for db_src in db_candidates:
        if db_src.exists() and db_src.stat().st_mtime > manifest_mtime:
            return True

    static_candidates = [
        VIEWS_SRC_DIR / "index.html",
        PROJECT_ROOT / "deeper_dhamma" / "reconciliation.py",
        PIPELINE_DB_PATH,
    ]
    try:
        feed_cfg = get_feed_by_code(site or "dd")
        static_candidates.append(Path(feed_cfg["catalog_path"]))
    except ValueError:
        pass
    if STATIC_SRC_DIR.exists():
        for src_p in STATIC_SRC_DIR.iterdir():
            if src_p.is_file():
                static_candidates.append(src_p)
        for subdir_name in ("icons", "fonts"):
            sub_dir = STATIC_SRC_DIR / subdir_name
            if sub_dir.exists():
                static_candidates.extend(p for p in sub_dir.iterdir() if p.is_file())
    sources_dir = PROJECT_ROOT / "databases" / "sources"
    if sources_dir.exists():
        static_candidates.extend(
            p for p in sources_dir.iterdir() if p.is_file() and not p.name.startswith("dpd.db")
        )
    for src in static_candidates:
        if src.exists() and src.stat().st_mtime > index_mtime:
            return True
    return False


class RangeFile:
    """Wrapper that reads a slice of an underlying binary file for HTTP 206 Partial Content."""
    def __init__(self, f, length: int):
        self.f = f
        self.length = length
        self.read_so_far = 0

    def read(self, size: int = -1) -> bytes:
        if self.read_so_far >= self.length:
            return b""
        rem = self.length - self.read_so_far
        to_read = min(size, rem) if size > 0 else rem
        chunk = self.f.read(to_read)
        self.read_so_far += len(chunk)
        return chunk

    def close(self):
        self.f.close()


class StaticPreviewHandler(http.server.SimpleHTTPRequestHandler):
    """
    Standard library static file request handler with native HTTP Range support,
    CORS, service worker header propagation, and /static/ alias stripping.
    """
    def __init__(self, *args, directory: str = "", **kwargs):
        super().__init__(*args, directory=directory, **kwargs)

    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        if self.path.endswith("svc_worker.js") or "/svc_worker.js" in self.path:
            self.send_header("Service-Worker-Allowed", "/")
        super().end_headers()

    def translate_path(self, path: str) -> str:
        clean_path = path
        if clean_path.startswith("/static/"):
            clean_path = "/" + clean_path[8:]
        return super().translate_path(clean_path)

    def guess_type(self, path: str) -> str:
        lower = path.lower().split("?", 1)[0]
        if lower.endswith(".db") or lower.endswith(".db.gz"):
            return "application/octet-stream"
        if lower.endswith(".wasm"):
            return "application/wasm"
        if lower.endswith(".json"):
            return "application/json"
        return super().guess_type(path)

    def send_head(self):
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            index = os.path.join(path, "index.html")
            if os.path.exists(index):
                path = index
        ctype = self.guess_type(path)
        try:
            f = open(path, "rb")
        except OSError:
            self.send_error(404, "File not found")
            return None
        total_length = os.fstat(f.fileno()).st_size
        range_header = self.headers.get("Range")
        if range_header and range_header.startswith("bytes="):
            try:
                parts = range_header[6:].split("-")
                start = int(parts[0]) if parts[0] else 0
                end = int(parts[1]) if parts[1] else total_length - 1
                end = min(end, total_length - 1)
                length = end - start + 1
                f.seek(start)
                self.send_response(206)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Range", f"bytes {start}-{end}/{total_length}")
                self.send_header("Content-Length", str(length))
                self.send_header("Accept-Ranges", "bytes")
                self.end_headers()
                return RangeFile(f, length)
            except Exception:
                f.seek(0)

        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(total_length))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        return f

    def log_message(self, format, *args):
        # Concise quiet logging
        sys.stderr.write("%s - - [%s] %s\n" % (self.address_string(), self.log_date_time_string(), format % args))


def run_web_preview(
    host: str = DEFAULT_WEB_HOST,
    port: str | int = DEFAULT_WEB_PORT,
    dist_dir: Path | str = DIST_DIR,
    check_stale: bool = True,
    site: Optional[str] = None,
) -> None:
    """
    Serves the static distribution folder using pure Python standard library HTTP server
    with native HTTP Range request support for SQLite WASM.
    """
    dist_path = _resolve_repo_path(dist_dir)
    is_stale = _is_dist_stale(dist_path, site=site) if site is not None else _is_dist_stale(dist_path)
    if check_stale and is_stale:
        print(f"[*] Rebuilding static bundle in '{dist_path}' to ensure latest assets...")
        if site == "portal":
            export_portal_site(output_dir=dist_path)
        elif site == "map":
            export_map_site(output_dir=dist_path)
        elif site is not None:
            export_static_site(dist_path, site=site)
        else:
            export_static_site(dist_path)

    print("\n" + "=" * 80)
    print("BSWA Deeper Dhamma: Static Web Preview Server (Serverless PWA)")
    print("=" * 80)
    print(f"[*] Serving static bundle:  {dist_path}")
    print(f"[*] Local URL:              http://{host}:{port}/")
    print(f"[*] HTTP Range Support:     Enabled (for SQLite WASM)")
    print("=" * 80)
    print("Press Ctrl+C to stop.\n")

    server = http.server.ThreadingHTTPServer(
        (host, int(port)),
        lambda *args, **kwargs: StaticPreviewHandler(*args, directory=str(dist_path), **kwargs),
    )
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping preview server...")
    finally:
        server.server_close()


def run_multi_site_preview(
    host: str = DEFAULT_WEB_HOST,
    port: str | int = DEFAULT_WEB_PORT,
    dist_root: Path | str = DIST_SITES_DIR,
    check_stale: bool = True,
) -> None:
    """
    Serves portal, dd, bp, and map sites concurrently on consecutive ports:
      - portal: port
      - dd:     port + 1
      - bp:     port + 2
      - map:    port + 3
    """
    base_port = int(port)
    root_path = _resolve_repo_path(dist_root)
    portal_dir = root_path / "portal"
    dd_dir = root_path / "dd"
    bp_dir = root_path / "bp"
    map_dir = root_path / "map"

    for code, target_dir in (("dd", dd_dir), ("bp", bp_dir)):
        has_manifest = (target_dir / "db_manifest.json").exists()
        if not has_manifest:
            export_static_site(target_dir, site=code, local_portal_port=base_port)
        elif check_stale and _is_dist_stale(target_dir, site=code):
            export_static_site(target_dir, static_only=True, site=code, local_portal_port=base_port)
        else:
            export_static_site(target_dir, static_only=True, site=code, local_portal_port=base_port)

    export_map_site(
        output_dir=map_dir,
        static_only=bool((map_dir / "db_manifest.json").exists() and not _is_dist_stale(map_dir, site="map")),
        local_portal_port=base_port,
        local_dd_port=base_port + 1,
    )

    export_portal_site(
        output_dir=portal_dir,
        dd_dir=dd_dir,
        bp_dir=bp_dir,
        map_dir=map_dir,
        local_ports={"dd": base_port + 1, "bp": base_port + 2, "map": base_port + 3},
    )

    servers: List[Tuple[str, int, http.server.ThreadingHTTPServer]] = []
    threads: List[threading.Thread] = []
    try:
        for label, p_num, s_dir in (
            ("portal", base_port, portal_dir),
            ("dd", base_port + 1, dd_dir),
            ("bp", base_port + 2, bp_dir),
            ("map", base_port + 3, map_dir),
        ):
            srv = http.server.ThreadingHTTPServer(
                (host, p_num),
                lambda *args, d=str(s_dir), **kwargs: StaticPreviewHandler(*args, directory=d, **kwargs),
            )
            servers.append((label, p_num, srv))
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            threads.append(t)

        print("\n" + "=" * 80)
        print("BSWA Deeper Dhamma: Multi-Site Local Preview")
        print("=" * 80)
        print(f"[*] Portal (Apex):     http://{host}:{base_port}/        -> {portal_dir}")
        print(f"[*] Deeper Dhamma:     http://{host}:{base_port + 1}/        -> {dd_dir}")
        print(f"[*] BSWA Podcast:      http://{host}:{base_port + 2}/        -> {bp_dir}")
        print(f"[*] Ancient India Map: http://{host}:{base_port + 3}/        -> {map_dir}")
        print("=" * 80)
        print("Press Ctrl+C to stop all servers.\n")

        stop_event = threading.Event()
        while not stop_event.is_set():
            stop_event.wait(0.5)
    except KeyboardInterrupt:
        print("\nStopping multi-site preview servers...")
    finally:
        for _label, _p_num, srv in servers:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass


def _validate_staged_pages_index(dist_path: Path, env: dict, is_portal: bool = False, site: Optional[str] = None) -> None:
    """Verifies staged gh-pages blobs exclude staging/raw DB artifacts and fit GitHub limits."""
    staged_raw = subprocess.check_output(
        ["git", "ls-files", "--stage"],
        cwd=str(dist_path),
        env=env,
        text=True,
    )
    staged_entries: List[Tuple[str, str]] = []
    for line in staged_raw.splitlines():
        if "\t" not in line:
            continue
        meta, rel_path = line.split("\t", 1)
        parts = meta.split()
        if len(parts) < 2:
            continue
        oid = parts[1]
        norm_rel = rel_path.replace("\\", "/")
        if any(seg.startswith(".build_stage_") for seg in norm_rel.split("/")):
            raise RuntimeError(f"Refusing to deploy build staging artifact: {rel_path}")
        if norm_rel.endswith((".db", ".db-journal", ".db-wal", ".db-shm")):
            raise RuntimeError(f"Refusing to deploy uncompressed SQLite artifact: {rel_path}")
        staged_entries.append((oid, norm_rel))

    staged_paths = {rel_path for _, rel_path in staged_entries}
    if is_portal:
        required_paths = {"index.html", "404.html", "CNAME", ".nojekyll"}
    elif site == "map":
        required_paths = {"index.html", "404.html", "svc_worker.js", "db_manifest.json", "buddha_map.db.gz", "CNAME", ".nojekyll"}
    else:
        required_paths = {"index.html", "404.html", "svc_worker.js", "db_manifest.json", "core.db.gz", "CNAME", ".nojekyll"}
        manifest_path = dist_path / "db_manifest.json"
        if manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            core_file = (manifest.get("core") or {}).get("file")
            if core_file:
                required_paths.add(core_file)
            for shard_group in ("talks", "words"):
                for shard_meta in manifest.get(shard_group, []):
                    if shard_meta.get("file"):
                        required_paths.add(shard_meta["file"])
    missing = sorted(required_paths - staged_paths)
    if missing:
        raise RuntimeError(f"Refusing to deploy incomplete dist/ bundle; missing staged files: {', '.join(missing)}")

    if not staged_entries:
        raise RuntimeError("No files staged for GitHub Pages deployment.")

    oid_input = "\n".join(oid for oid, _ in staged_entries) + "\n"
    sizes_out = subprocess.check_output(
        ["git", "cat-file", "--batch-check"],
        input=oid_input,
        cwd=str(dist_path),
        env=env,
        text=True,
    )
    oversized_warn: List[Tuple[str, int]] = []
    for (_, rel_path), size_line in zip(staged_entries, sizes_out.splitlines()):
        tokens = size_line.split()
        if len(tokens) >= 3 and tokens[1] == "blob":
            blob_size = int(tokens[2])
            if blob_size >= _GITHUB_HARD_MAX_BYTES:
                raise RuntimeError(
                    f"Refusing to deploy '{rel_path}' ({blob_size / (1024 * 1024):.2f} MB >= 100 MB GitHub limit)"
                )
            if blob_size >= _GITHUB_RECOMMENDED_MAX_BYTES:
                oversized_warn.append((rel_path, blob_size))

    for rel_path, blob_size in oversized_warn:
        print(
            f"[!] Warning: '{rel_path}' is {blob_size / (1024 * 1024):.2f} MB "
            f"(>= 50 MB GitHub large-file threshold).",
            flush=True,
        )


def deploy_to_github_pages(
    dist_dir: Path | str = DIST_DIR,
    remote: str = "origin",
    branch: str = "gh-pages",
    repo_root: Path | str = PROJECT_ROOT,
    site: Optional[str] = None,
) -> None:
    """
    Deploys the static site distribution directly to GitHub Pages (gh-pages branch)
    using git plumbing without checking build artifacts into the main branch.
    """
    site_cfg = get_site_config(site) if site is not None else get_site_config("dd")
    domain = str(site_cfg["domain"]) if site is not None else "deeperdhamma.com"
    is_portal = site == "portal"

    dist_path = _resolve_repo_path(dist_dir)
    is_stale = _is_dist_stale(dist_path, site=site) if site is not None else _is_dist_stale(dist_path)
    if not dist_path.exists() or is_stale:
        print(f"[*] Rebuilding static distribution in '{dist_path}' before deployment...")
        if is_portal:
            export_portal_site(output_dir=dist_path)
        elif site == "map":
            export_map_site(output_dir=dist_path)
        elif site is not None:
            export_static_site(dist_path, site=site)
        else:
            export_static_site(dist_path)

    # Ensure CNAME and .nojekyll are present
    cname_path = dist_path / "CNAME"
    if not cname_path.exists():
        cname_path.write_text(f"{domain}\n", encoding="utf-8", newline="\n")

    nojekyll_path = dist_path / ".nojekyll"
    if not nojekyll_path.exists():
        nojekyll_path.touch()

    repo_root_path = Path(repo_root).resolve()
    git_dir_raw = subprocess.check_output(
        ["git", "-C", str(repo_root_path), "rev-parse", "--git-dir"],
        text=True,
    ).strip()
    git_dir_path = Path(git_dir_raw)
    if not git_dir_path.is_absolute():
        git_dir_path = (repo_root_path / git_dir_path).resolve()

    manifest_version = None
    manifest_file = dist_path / "db_manifest.json"
    if manifest_file.exists():
        try:
            manifest_version = json.loads(manifest_file.read_text(encoding="utf-8")).get("version")
        except Exception:
            manifest_version = None

    print("\n" + "=" * 80)
    print(f"BSWA {site_cfg['title']}: Deploy to GitHub Pages ({domain})")
    print("=" * 80)
    print(f"[*] Distribution Directory: {dist_path}")
    print(f"[*] Remote Repository:      {remote}")
    print(f"[*] Target Branch:          {branch}")
    print(f"[*] Custom Domain (CNAME):  {cname_path.read_text(encoding='utf-8').strip()}")
    print("-" * 80)

    with tempfile.TemporaryDirectory(prefix="dd_pages_index_") as tmp_idx_dir:
        temp_index = Path(tmp_idx_dir) / "index"
        env = os.environ.copy()
        env["GIT_DIR"] = str(git_dir_path)
        env["GIT_WORK_TREE"] = str(dist_path.resolve())
        env["GIT_INDEX_FILE"] = str(temp_index.resolve())

        # 1. Stage all static files from dist_path (disabling CRLF conversion and excluding build/raw DB artifacts)
        subprocess.run(
            [
                "git",
                "-c",
                "core.autocrlf=false",
                "add",
                "-A",
                "--",
                ".",
                ":!.build_stage_*",
                ":!*/.build_stage_*",
                ":!*.db",
                ":!*.db-journal",
                ":!*.db-wal",
                ":!*.db-shm",
            ],
            cwd=str(dist_path.resolve()),
            env=env,
            check=True,
        )

        # 2. Verify staged files exclude staging/raw DB artifacts and stay within GitHub limits
        _validate_staged_pages_index(dist_path, env, is_portal=is_portal, site=site)

        # 3. Write tree object
        tree_sha = subprocess.check_output(
            ["git", "write-tree"], cwd=str(dist_path.resolve()), env=env, text=True
        ).strip()

        # 4. Create commit object
        today_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        deploy_ver = manifest_version if manifest_version is not None else int(time.time())
        commit_msg = f"Deploy {site_cfg['title']} v{deploy_ver} to {domain} ({today_str})"
        commit_sha = subprocess.check_output(
            ["git", "commit-tree", tree_sha, "-m", commit_msg],
            cwd=str(dist_path.resolve()),
            env=env,
            text=True,
        ).strip()

        # 5. Push commit to remote branch
        print(f"[*] Pushing commit {commit_sha[:8]} to {remote}/{branch}...")
        subprocess.run(
            ["git", "push", remote, f"{commit_sha}:refs/heads/{branch}", "--force"],
            cwd=str(repo_root_path),
            check=True,
        )

        print("-" * 80)
        print("[✓] Successfully deployed to GitHub Pages!")
        print(f"    Live URL:  https://{domain}/")
        print(f"    Branch:    {branch}")
        print("=" * 80 + "\n")

