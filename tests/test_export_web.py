"""
Unit tests for Static Web Application & Sharded SQLite WASM Compiler.
"""

from __future__ import annotations

import gzip
import http.server
import json
import os
import re
import sqlite3
import struct
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from deeper_dhamma.config import BUDDHISM_LEXICON_DB_PATH, PROJECT_ROOT
from deeper_dhamma.export_web import (
    StaticPreviewHandler,
    _assign_balanced_shards,
    _choose_shard_count,
    _is_dist_stale,
    _list_site_data_snapshots,
    compile_empty_sharded_database,
    compile_sharded_static_databases,
    deploy_to_github_pages,
    export_portal_site,
    export_static_site,
)
from deeper_dhamma.postprocess import pack_words_blob
from deeper_dhamma.storage import TranscriptDatabase

APP_FRONTEND_MODULES = (
    "speaker_palette.js",
    "bookmarks_view.js",
    "browse_view.js",
    "archive_export.js",
    "search_view.js",
    "lexicon_views.js",
    "audio_player.js",
    "app.js",
)

APP_FRONTEND_STYLES = (
    "style.css",
    "style_browse.css",
    "style_lexicon.css",
    "style_player.css",
    "style_transcript.css",
    "style_bookmarks_about.css",
)


def _seed_sample_transcripts_db(tmp_path: Path) -> Path:
    """Creates a small synthetic TranscriptDatabase with 4 episodes, segments, and VBR1 words."""
    db_path = tmp_path / "sample_transcripts.db"
    tdb = TranscriptDatabase(db_path=db_path, pipeline_db_path=tmp_path / "sample_pipe.db")

    episodes = [
        ("pb10001", "Mindfulness of Breathing | Ajahn Brahm", "20200101", "ajahn_brahm", "Ajahn Brahm",
         "Mindfulness of breathing leads to deep samadhi and stillness in meditation.", True),
        ("pb10002", "The Four Jhanas | Ajahn Brahmali", "20200201", "ajahn_brahmali", "Ajahn Brahmali",
         "When the mind settles in jhana, metta and panna grow naturally.", False),
        ("pb10003", "Sutta Study MN10 | Bhante Sujato", "20200301", "bhante_sujato", "Bhante Sujato",
         "Satipatthana meditation develops mindfulness of body and breath.", False),
        ("pb10004", "Guided Meditation | Ayya Karunika", "20200401", "ayya_karunika", "Ayya Karunika",
         "Peaceful awareness in meditation calms the breath and heart.", False),
    ]

    for ep_id, title, up_date, slug, disp, text, with_trailer in episodes:
        tdb.save_episode(
            episode_metadata={
                "id": ep_id,
                "title": title,
                "upload_date": up_date,
                "primary_teacher": slug,
                "primary_display": disp,
                "media_url": f"https://example.com/{ep_id}.mp3",
            },
            attributed_segments=[
                {
                    "start": 0.0,
                    "end": 5.0,
                    "speaker_slug": slug,
                    "speaker_display": disp,
                    "text": text,
                }
            ],
            duration_sec=120.0,
            year="2020",
            filename_stem=ep_id,
        )
        words = [
            {"word": f" {tok}", "start": i * 0.4, "end": i * 0.4 + 0.35}
            for i, tok in enumerate(text.split())
        ]
        trailer = b"VBR1" + b"\x00" * 116 + struct.pack("<II", 5000, 12345) if with_trailer else b""
        tdb.save_episode_words(ep_id, pack_words_blob(words, vbr_trailer=trailer))

    return db_path


def test_standalone_frontend_modules_architecture():
    """
    Verifies the standalone frontend module architecture:
    1. All 8 JS modules and 6 CSS modules exist in web/static/ with LF endings.
    2. index.html and svc_worker.js reference all JS and CSS modules in exact dependency/cascade order.
    """
    web_dir = PROJECT_ROOT / "deeper_dhamma" / "web"
    static_dir = web_dir / "static"
    index_html = (web_dir / "views" / "index.html").read_text(encoding="utf-8")
    svc_worker_js = (static_dir / "svc_worker.js").read_text(encoding="utf-8")

    html_positions = []
    sw_positions = []
    for mod_name in APP_FRONTEND_MODULES:
        mod_path = static_dir / mod_name
        assert mod_path.exists(), f"Missing standalone frontend module: {mod_name}"
        raw = mod_path.read_bytes()
        assert b"\r\n" not in raw, f"{mod_name} must use LF line endings"

        script_ref = f"/static/{mod_name}?v="
        assert script_ref in index_html, f"index.html must load {mod_name}"
        html_positions.append(index_html.index(script_ref))

        sw_ref = f"'./{mod_name}'"
        assert sw_ref in svc_worker_js, f"svc_worker.js must precache {mod_name}"
        sw_positions.append(svc_worker_js.index(sw_ref))

    assert html_positions == sorted(html_positions), "index.html script tags must preserve exact module load order"
    assert sw_positions == sorted(sw_positions), "svc_worker.js CORE_ASSETS must include all modules in order"

    css_html_positions = []
    css_sw_positions = []
    for css_name in APP_FRONTEND_STYLES:
        css_path = static_dir / css_name
        assert css_path.exists(), f"Missing standalone frontend stylesheet: {css_name}"
        raw = css_path.read_bytes()
        assert b"\r\n" not in raw, f"{css_name} must use LF line endings"

        link_ref = f"/static/{css_name}?v="
        assert link_ref in index_html, f"index.html must link {css_name}"
        css_html_positions.append(index_html.index(link_ref))

        sw_ref = f"'./{css_name}'"
        assert sw_ref in svc_worker_js, f"svc_worker.js must precache {css_name}"
        css_sw_positions.append(svc_worker_js.index(sw_ref))

    assert css_html_positions == sorted(css_html_positions), "index.html stylesheet links must preserve exact cascade order"
    assert css_sw_positions == sorted(css_sw_positions), "svc_worker.js CORE_ASSETS must include all stylesheets in order"


def test_service_worker_and_pwa_assets_contract():
    """Verifies PWA manifest icons, self-hosted Material Symbols font, SW template, and disclaimer."""
    web_dir = PROJECT_ROOT / "deeper_dhamma" / "web"
    static_dir = web_dir / "static"

    sw_file = static_dir / "svc_worker.js"
    assert sw_file.exists()
    assert not (static_dir / "svc-worker.js").exists()
    sw_code = sw_file.read_text(encoding="utf-8")
    assert "const CACHE_NAME = 'deeper_dhamma_shell_{{db_version}}';" in sw_code
    assert "'./fonts/material_symbols_outlined.woff2'" in sw_code
    assert "req.mode === 'navigate'" in sw_code
    assert "Range" in sw_code and "bytes=0-99" in sw_code

    font_woff2 = static_dir / "fonts" / "material_symbols_outlined.woff2"
    assert font_woff2.exists()
    assert font_woff2.stat().st_size > 100_000

    pwa_manifest = json.loads((static_dir / "manifest.json").read_text(encoding="utf-8"))
    assert pwa_manifest["name"] == "Deeper Dhamma"
    assert "Unofficial" in pwa_manifest["description"]
    sizes = {icon.get("sizes") for icon in pwa_manifest.get("icons", [])}
    assert {"192x192", "512x512"}.issubset(sizes)
    assert (static_dir / "icons" / "app_icon.svg").exists()
    assert (static_dir / "icons" / "pwa_icon_192.png").exists()
    assert (static_dir / "icons" / "pwa_icon_512.png").exists()
    assert (static_dir / "icons" / "ios_apple_touch_icon.png").exists()
    assert (static_dir / ".nojekyll").exists()

    index_html = (web_dir / "views" / "index.html").read_text(encoding="utf-8")
    assert '<h1 class="brand-title" id="site-title">Deeper Dhamma</h1>' in index_html
    assert '<span class="brand-subtitle">Unofficial BSWA Audio Archive</span>' in index_html
    assert 'id="about-disclaimer-section"' in index_html
    assert "https://bswa.org/teachings/" in index_html


def test_compile_sharded_static_databases_and_search_vocab(tmp_path: Path, capsys):
    """
    Verifies sharded compilation on a synthetic DB produces core/talks/words .db.gz shards,
    stamps PRAGMA user_version, builds compliant search_vocab (integer PK 'id'), preserves
    VBR1 word trailers byte-for-byte, and removes stale monolithic dhamma_web.db.
    """
    if not BUDDHISM_LEXICON_DB_PATH.exists():
        pytest.skip("Lexicon database not present")

    src_db_path = _seed_sample_transcripts_db(tmp_path)
    out_dir = tmp_path / "dist_out"
    out_dir.mkdir()
    (out_dir / "dhamma_web.db").write_bytes(b"stale")

    target_version = 20261115
    res = compile_sharded_static_databases(
        out_dir,
        version_int=target_version,
        num_talks_shards=2,
        num_words_shards=2,
        transcripts_db_path=src_db_path,
        show_progress=True,
    )
    captured = capsys.readouterr().out
    assert "Building core.db & importing Pali lexicon" in captured
    assert "Indexing search_vocab" in captured
    assert "Sharded bundle ready" in captured
    assert not any(p.name.startswith(".build_stage") for p in out_dir.iterdir())

    manifest = res["manifest"]
    assert manifest["format"] == "sharded_v1"
    assert manifest["version"] == target_version
    assert not (out_dir / "dhamma_web.db").exists()
    assert (out_dir / "db_manifest.json").exists()
    assert len(manifest["talks"]) == 2
    assert len(manifest["words"]) == 2

    core_p = tmp_path / "verify_core.db"
    core_p.write_bytes(gzip.decompress((out_dir / manifest["core"]["file"]).read_bytes()))
    c_conn = sqlite3.connect(core_p)
    try:
        assert c_conn.execute("PRAGMA user_version;").fetchone()[0] == target_version

        vocab_info = c_conn.execute("PRAGMA table_info(search_vocab);").fetchall()
        pk_col = next(r[1] for r in vocab_info if r[5] == 1)
        assert pk_col == "id"
        vocab_sql = c_conn.execute("SELECT sql FROM sqlite_master WHERE name = 'search_vocab';").fetchone()[0].upper()
        assert "WORD TEXT UNIQUE NOT NULL" in vocab_sql
        assert "COUNT INTEGER NOT NULL" in vocab_sql

        for expected_word in ("meditation", "breath", "samadhi", "jhana"):
            row = c_conn.execute("SELECT count FROM search_vocab WHERE word = ?;", (expected_word,)).fetchone()
            assert row is not None and row[0] > 0, f"Expected '{expected_word}' in search_vocab"

        invalid_words = c_conn.execute(
            "SELECT COUNT(*) FROM search_vocab WHERE word IS NULL OR word = '' OR word != lower(word);"
        ).fetchone()[0]
        assert invalid_words == 0

        assert c_conn.execute("SELECT COUNT(*) FROM v_terms;").fetchone()[0] >= 1000
        assert c_conn.execute("SELECT * FROM fts_terms WHERE fts_terms MATCH 'jhana' LIMIT 1;").fetchone() is not None

        route = c_conn.execute("SELECT talks_shard, words_shard FROM episodes WHERE id = 'pb10001';").fetchone()
        assert route is not None and route[0] in (1, 2) and route[1] in (1, 2)
    finally:
        c_conn.close()

    talks_p = tmp_path / "verify_talks.db"
    talks_p.write_bytes(gzip.decompress((out_dir / f"talks_{route[0]}.db.gz").read_bytes()))
    words_p = tmp_path / "verify_words.db"
    words_p.write_bytes(gzip.decompress((out_dir / f"words_{route[1]}.db.gz").read_bytes()))

    src_tdb = TranscriptDatabase(db_path=src_db_path, pipeline_db_path=tmp_path / "sample_pipe.db")
    expected_blob = src_tdb.get_episode_words("pb10001")

    t_conn = sqlite3.connect(talks_p)
    w_conn = sqlite3.connect(words_p)
    try:
        assert t_conn.execute("SELECT COUNT(*) FROM speech_segments WHERE episode_id = 'pb10001';").fetchone()[0] == 1
        assert t_conn.execute("SELECT COUNT(*) FROM transcripts_fts WHERE transcripts_fts MATCH 'samadhi';").fetchone()[0] >= 1
        wb = w_conn.execute("SELECT words_blob FROM episode_words WHERE episode_id = 'pb10001';").fetchone()
        assert wb is not None and bytes(wb[0]) == expected_blob
    finally:
        t_conn.close()
        w_conn.close()


def test_compile_sharded_atomic_staging_preserves_prior_bundle_on_interrupt(tmp_path: Path, monkeypatch):
    """If web compilation is interrupted mid-build, existing dist/ artifacts must remain untouched."""
    if not BUDDHISM_LEXICON_DB_PATH.exists():
        pytest.skip("Lexicon database not present")

    src_db_path = tmp_path / "tiny_transcripts.db"
    tdb = TranscriptDatabase(db_path=src_db_path, pipeline_db_path=tmp_path / "tiny_pipe.db")
    tdb.save_episode(
        episode_metadata={"id": "pb1", "title": "Tiny Talk", "primary_teacher": "ajahn_brahm", "upload_date": "20200101", "media_url": "https://example.com/1.mp3"},
        attributed_segments=[{"start": 0.0, "end": 1.0, "speaker_slug": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Namo Buddhaya."}],
        duration_sec=10.0,
        year="2020",
        filename_stem="tiny",
    )

    out_dir = tmp_path / "dist"
    out_dir.mkdir()
    prior_manifest = out_dir / "db_manifest.json"
    prior_core = out_dir / "core.db.gz"
    prior_manifest.write_text('{"version": 1}', encoding="utf-8")
    prior_core.write_bytes(b"prior-core-gz")

    import deeper_dhamma.export_web as ew
    calls = {"n": 0}
    real_compress = ew._compress_db_gzip

    def _interrupt_on_second(raw_p, gz_p):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise KeyboardInterrupt("simulated Ctrl+C")
        return real_compress(raw_p, gz_p)

    monkeypatch.setattr(ew, "_compress_db_gzip", _interrupt_on_second)
    with pytest.raises(KeyboardInterrupt):
        compile_sharded_static_databases(out_dir, version_int=20261116, transcripts_db_path=src_db_path, show_progress=False)

    assert prior_manifest.read_text(encoding="utf-8") == '{"version": 1}'
    assert prior_core.read_bytes() == b"prior-core-gz"
    assert not any(p.name.startswith(".build_stage") for p in out_dir.iterdir())


def test_compile_sharded_stages_in_out_dir_and_overwrites_readonly(tmp_path: Path, monkeypatch):
    """
    Verifies compile_sharded_static_databases stages inside out_dir (never tempfile.mkdtemp),
    overwrites read-only prior shards, and leaves no leftover .build_stage_* dir.
    """
    if not BUDDHISM_LEXICON_DB_PATH.exists():
        pytest.skip("Lexicon database not present")

    src_db_path = tmp_path / "tiny_transcripts.db"
    tdb = TranscriptDatabase(db_path=src_db_path, pipeline_db_path=tmp_path / "tiny_pipe.db")
    tdb.save_episode(
        episode_metadata={"id": "pb1", "title": "Tiny Talk", "primary_teacher": "ajahn_brahm", "upload_date": "20200101", "media_url": "https://example.com/1.mp3"},
        attributed_segments=[{"start": 0.0, "end": 1.0, "speaker_slug": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Namo Buddhaya."}],
        duration_sec=10.0,
        year="2020",
        filename_stem="tiny",
    )

    out_dir = tmp_path / "dist"
    out_dir.mkdir()
    readonly_core = out_dir / "core.db.gz"
    readonly_core.write_bytes(b"old-readonly-core")
    os.chmod(readonly_core, 0o444)

    def _forbid_mkdtemp(*args, **kwargs):
        raise AssertionError("tempfile.mkdtemp must not be used for sharded build staging")

    monkeypatch.setattr(tempfile, "mkdtemp", _forbid_mkdtemp)

    res = compile_sharded_static_databases(
        out_dir,
        version_int=20261205,
        transcripts_db_path=src_db_path,
        show_progress=False,
    )

    assert res["manifest"]["version"] == 20261205
    assert not any(p.name.startswith(".build_stage") for p in out_dir.iterdir())
    assert (out_dir / "db_manifest.json").read_text(encoding="utf-8")
    assert len(readonly_core.read_bytes()) > len(b"old-readonly-core")
    for gz in out_dir.glob("*.db.gz"):
        assert len(gz.read_bytes()) > 0


def test_compile_sharded_excludes_zero_segment_transcribed_rows(tmp_path: Path):
    """Static sharded export must exclude any is_transcribed=1 episode that has zero speech segments."""
    if not BUDDHISM_LEXICON_DB_PATH.exists():
        pytest.skip("Lexicon database not present")

    src_db_path = tmp_path / "filter_transcripts.db"
    tdb = TranscriptDatabase(db_path=src_db_path, pipeline_db_path=tmp_path / "filter_pipe.db")
    tdb.save_episode(
        episode_metadata={"id": "pb_spoken", "title": "Spoken Talk", "primary_teacher": "ajahn_brahm", "upload_date": "20200101", "media_url": "https://example.com/1.mp3"},
        attributed_segments=[{"start": 0.0, "end": 1.0, "speaker_slug": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Namo Buddhaya."}],
        duration_sec=10.0,
        year="2020",
        filename_stem="spoken",
    )
    tdb.save_episode(
        episode_metadata={"id": "pb_empty", "title": "Group Chanting", "primary_teacher": "ajahn_brahm", "upload_date": "20200102", "media_url": "https://example.com/2.mp3"},
        attributed_segments=[],
        duration_sec=10.0,
        year="2020",
        filename_stem="empty",
    )

    out_dir = tmp_path / "dist"
    res = compile_sharded_static_databases(out_dir, version_int=20261116, transcripts_db_path=src_db_path, show_progress=False)
    manifest = res["manifest"]
    assert manifest["episodes"] == 1
    assert manifest["transcribed_episodes"] == 1


def test_web_transcript_versioning_in_core_db_ui_and_exporter(tmp_path: Path):
    """
    Verifies core.db preserves transcript_version/content_sha256/transcript_updated_at,
    index.html/app.js expose #drawer-version-tag, and archive_export.js stamps
    versioned filenames, headers, and ZIP manifest.json.
    """
    db_path = tmp_path / "transcripts.db"
    tdb = TranscriptDatabase(db_path=db_path, pipeline_db_path=tmp_path / "pipe.db")
    meta = {
        "id": "pb88888",
        "title": "Mindfulness of Breathing",
        "upload_date": "20261120",
        "primary_teacher": "ajahn_brahm",
        "primary_display": "Ajahn Brahm",
    }
    tdb.save_episode(
        meta,
        [{"start": 0.0, "end": 4.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Breathe in mindfully."}],
        duration_sec=120.0,
        year="2026",
        filename_stem="pb88888",
    )
    tdb.save_episode(
        meta,
        [{"start": 0.0, "end": 4.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Breathe in with awareness."}],
        duration_sec=120.0,
        year="2026",
        filename_stem="pb88888",
    )

    out_dir = tmp_path / "dist_out"
    res = compile_sharded_static_databases(
        output_dir=out_dir,
        version_int=123456,
        num_talks_shards=1,
        num_words_shards=1,
        transcripts_db_path=db_path,
        show_progress=False,
    )
    core_p = tmp_path / "core_check.db"
    core_p.write_bytes(gzip.decompress((out_dir / res["manifest"]["core"]["file"]).read_bytes()))
    c_conn = sqlite3.connect(core_p)
    try:
        row = c_conn.execute(
            "SELECT transcript_version, transcript_updated_at, content_sha256 FROM episodes WHERE id = 'pb88888';"
        ).fetchone()
        assert row is not None
        assert row[0] == 2
        assert row[1]
        assert len(row[2]) == 64
    finally:
        c_conn.close()

    web_dir = PROJECT_ROOT / "deeper_dhamma" / "web"
    html_text = (web_dir / "views" / "index.html").read_text(encoding="utf-8")
    app_js = (web_dir / "static" / "app.js").read_text(encoding="utf-8")
    worker_js = (web_dir / "static" / "db_worker.js").read_text(encoding="utf-8")
    export_js = (web_dir / "static" / "archive_export.js").read_text(encoding="utf-8")

    assert 'id="drawer-version-tag"' in html_text
    assert "drawerVersionTag" in app_js
    assert "transcript_version" in worker_js
    assert "_transcript_v${ver}.${ext}" in export_js
    assert "manifest.json" in export_js
    assert "- **Transcript Version**: ${this.getVersionLabel(ep)}" in export_js
    assert "NOTE Transcript-Version: ${this.getVersionLabel(ep)}" in export_js


def test_assign_balanced_shards_stable_and_balanced():
    """
    Verifies _assign_balanced_shards uses deterministic episode-ID hashing so
    episodes never migrate across shards when text weights change or new talks are added.
    """
    base_items = [(f"pb{10000000 + i}", 1000 + (i % 50) * 100) for i in range(1000)]
    shard_map_a = _assign_balanced_shards(base_items, 4)

    mutated_items = [(ep_id, w * 7 + 12345) for ep_id, w in base_items[100:]] + [
        (f"pb{99000000 + j}", 50000) for j in range(150)
    ]
    shard_map_b = _assign_balanced_shards(mutated_items, 4)

    for ep_id, _ in base_items[100:]:
        assert shard_map_a[ep_id] == shard_map_b[ep_id]
        assert shard_map_a[ep_id] in (1, 2, 3, 4)

    counts = {k: 0 for k in (1, 2, 3, 4)}
    for shard_k in shard_map_a.values():
        counts[shard_k] += 1
    assert all(180 <= c <= 320 for c in counts.values()), f"Imbalanced shard distribution: {counts}"


def test_export_static_site_static_only_preserves_db_and_updates_assets(tmp_path: Path, monkeypatch):
    """Verifies static_only=True skips DB compilation, preserves existing shards, and updates static assets."""
    dist_dir = tmp_path / "dist"
    dist_dir.mkdir()

    manifest = {
        "format": "sharded_v1",
        "version": 1700000000,
        "core": {"id": "core", "file": "core.db.gz"},
        "talks": [{"id": 1, "file": "talks_1.db.gz"}],
        "words": [{"id": 1, "file": "words_1.db.gz"}],
        "episodes": 4242,
    }
    manifest_bytes = (json.dumps(manifest, indent=2) + "\n").encode("utf-8")
    (dist_dir / "db_manifest.json").write_bytes(manifest_bytes)
    (dist_dir / "core.db.gz").write_bytes(b"core-shard-bytes")
    (dist_dir / "talks_1.db.gz").write_bytes(b"talks-shard-bytes")
    (dist_dir / "words_1.db.gz").write_bytes(b"words-shard-bytes")
    (dist_dir / "stale_old_asset.txt").write_text("remove me", encoding="utf-8")

    def fail_compile(*_args, **_kwargs):
        raise AssertionError("compile_sharded_static_databases must not be called when static_only=True")

    monkeypatch.setattr("deeper_dhamma.export_web.compile_sharded_static_databases", fail_compile)
    monkeypatch.setattr("deeper_dhamma.export_web.ensure_wasm_assets", lambda _p: None)

    result_path = export_static_site(output_dir=dist_dir, static_only=True)
    assert result_path == dist_dir.resolve()

    assert (dist_dir / "db_manifest.json").read_bytes() == manifest_bytes
    assert (dist_dir / "core.db.gz").read_bytes() == b"core-shard-bytes"
    assert (dist_dir / "talks_1.db.gz").read_bytes() == b"talks-shard-bytes"
    assert (dist_dir / "words_1.db.gz").read_bytes() == b"words-shard-bytes"

    assert not (dist_dir / "stale_old_asset.txt").exists()
    index_html = (dist_dir / "index.html").read_text(encoding="utf-8")
    assert "{{db_version}}" not in index_html
    assert "{{total_episodes}}" not in index_html
    assert "__DEEPER_DHAMMA_VERSION__" in index_html
    assert (dist_dir / "404.html").read_text(encoding="utf-8") == index_html
    sw_js = (dist_dir / "svc_worker.js").read_text(encoding="utf-8")
    assert "{{db_version}}" not in sw_js
    assert re.search(r"const CACHE_NAME = 'deeper_dhamma_shell_\d+';", sw_js)
    assert (dist_dir / "icons").is_dir()

    monkeypatch.setattr("deeper_dhamma.export_web.TRANSCRIPTS_DB_PATH", tmp_path / "missing_t.db")
    monkeypatch.setattr("deeper_dhamma.export_web.BUDDHISM_LEXICON_DB_PATH", tmp_path / "missing_l.db")
    assert _is_dist_stale(dist_dir) is False


def test_export_static_site_static_only_requires_existing_bundle(tmp_path: Path):
    """Verifies static_only=True fails clearly when db_manifest.json or shards are missing."""
    with pytest.raises(FileNotFoundError, match="web --build"):
        export_static_site(output_dir=tmp_path, static_only=True)


def test_export_static_site_copies_fonts_directory(tmp_path: Path, monkeypatch):
    """Verifies export_static_site bundles self-hosted fonts into the output directory."""
    dist_dir = tmp_path / "dist"
    src_font = PROJECT_ROOT / "deeper_dhamma" / "web" / "static" / "fonts" / "material_symbols_outlined.woff2"

    def fake_shards(out_dir, version_int, show_progress=True):
        out_path = Path(out_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        for name in ("core.db.gz", "talks_1.db.gz", "words_1.db.gz", "db_manifest.json"):
            (out_path / name).write_bytes(b"stub")
        manifest = {
            "version": version_int,
            "core": {"file": "core.db.gz", "gz_bytes": 4, "raw_bytes": 8},
            "talks": [{"file": "talks_1.db.gz", "gz_bytes": 4, "raw_bytes": 8, "episodes": 1}],
            "words": [{"file": "words_1.db.gz", "gz_bytes": 4, "raw_bytes": 8, "episodes": 1}],
        }
        return {
            "episodes": 1,
            "transcribed_episodes": 1,
            "segments": 10,
            "terms": 5,
            "size_bytes": 12,
            "raw_size_bytes": 24,
            "manifest": manifest,
        }

    monkeypatch.setattr("deeper_dhamma.export_web.compile_sharded_static_databases", fake_shards)
    export_static_site(dist_dir, show_progress=False)

    exported_font = dist_dir / "fonts" / "material_symbols_outlined.woff2"
    assert exported_font.exists()
    assert exported_font.stat().st_size == src_font.stat().st_size


def test_is_dist_stale_detects_missing_and_outdated_bundle(tmp_path: Path):
    """Verifies _is_dist_stale flags missing directories and stale index.html mtimes."""
    assert _is_dist_stale(tmp_path / "missing_dir") is True

    bundle = tmp_path / "bundle"
    bundle.mkdir()
    assert _is_dist_stale(bundle) is True

    idx = bundle / "index.html"
    idx.write_text("<html></html>", encoding="utf-8")
    os.utime(idx, (1000.0, 1000.0))
    assert _is_dist_stale(bundle) is True


def test_static_preview_handler_headers_and_range(tmp_path: Path):
    """
    Verifies StaticPreviewHandler serves svc_worker.js with Service-Worker-Allowed: /,
    handles HTTP Range probes cleanly, and serves .db.gz without transparent decompression.
    """
    serve_dir = tmp_path / "serve"
    serve_dir.mkdir()
    (serve_dir / "svc_worker.js").write_text("const CACHE_NAME = 'test';", encoding="utf-8")
    (serve_dir / "sqlite3.wasm").write_bytes(bytes(range(256)))
    (serve_dir / "db_manifest.json").write_text('{"format": "sharded_v1"}', encoding="utf-8")

    raw_sqlite = b"SQLite format 3\x00" + (b"\x00" * 512)
    gz_payload = gzip.compress(raw_sqlite)
    (serve_dir / "core.db.gz").write_bytes(gz_payload)

    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        lambda *args, **kwargs: StaticPreviewHandler(*args, directory=str(serve_dir), **kwargs),
    )
    port = server.server_port
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/svc_worker.js") as res:
            assert res.status == 200
            assert res.headers.get("Service-Worker-Allowed") == "/"

        req_wasm = urllib.request.Request(
            f"http://127.0.0.1:{port}/sqlite3.wasm",
            headers={"Range": "bytes=0-99"},
        )
        with urllib.request.urlopen(req_wasm) as res:
            assert res.status == 206
            assert res.headers.get("Content-Range") == "bytes 0-99/256"
            assert len(res.read()) == 100

        req_gz_probe = urllib.request.Request(
            f"http://127.0.0.1:{port}/core.db.gz",
            headers={"Range": "bytes=0-19"},
        )
        with urllib.request.urlopen(req_gz_probe) as res:
            assert res.status == 206
            assert res.headers.get("Content-Range") == f"bytes 0-19/{len(gz_payload)}"
            chunk = res.read()
            assert len(chunk) == 20 and chunk[:2] == b"\x1f\x8b"

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/core.db.gz") as res:
            assert res.status == 200
            assert res.headers.get("Content-Type") == "application/octet-stream"
            assert int(res.headers.get("Content-Length", 0)) == len(gz_payload)
            assert gzip.decompress(res.read()) == raw_sqlite

        with urllib.request.urlopen(f"http://127.0.0.1:{port}/db_manifest.json") as res:
            assert res.status == 200
            assert json.loads(res.read().decode("utf-8"))["format"] == "sharded_v1"
    finally:
        server.shutdown()
        server.server_close()


def test_deploy_to_github_pages_excludes_staging_raw_db_and_crlf_warnings(tmp_path: Path, monkeypatch, capfd):
    """
    Verifies export_static_site() prunes stale files and deploy_to_github_pages():
    1. Excludes .build_stage_* and raw *.db files even if manually present in dist/.
    2. Emits zero Git LF->CRLF warnings even when core.autocrlf=true on Windows.
    3. Validates required manifest shards are staged and aborts before pushing >= 100 MB files.
    """
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    subprocess.run(["git", "init", str(repo_dir)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.name", "Test"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "core.autocrlf", "true"], check=True)
    (repo_dir / ".gitignore").write_text("dist/\n*.db\n", encoding="utf-8", newline="\n")

    remote_bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(remote_bare)], check=True, stdout=subprocess.DEVNULL)

    dist_dir = repo_dir / "dist"
    dist_dir.mkdir()

    stale_dir = dist_dir / ".build_stage_8316"
    stale_dir.mkdir()
    (stale_dir / "talks_2.db").write_bytes(b"old-stage")
    stale_file = dist_dir / "obsolete_asset.txt"
    stale_file.write_text("stale", encoding="utf-8")

    monkeypatch.setattr(
        "deeper_dhamma.export_web.compile_sharded_static_databases",
        lambda out_d, version_int, show_progress=True: (
            (Path(out_d) / "core.db.gz").write_bytes(b"\x1f\x8bcore"),
            (Path(out_d) / "talks_1.db.gz").write_bytes(b"\x1f\x8bt1"),
            (Path(out_d) / "words_1.db.gz").write_bytes(b"\x1f\x8bw1"),
            (Path(out_d) / "db_manifest.json").write_text(
                json.dumps({
                    "format": "sharded_v1",
                    "version": version_int,
                    "core": {"file": "core.db.gz", "gz_bytes": 6, "raw_bytes": 10},
                    "talks": [{"file": "talks_1.db.gz", "gz_bytes": 4, "raw_bytes": 8, "episodes": 1}],
                    "words": [{"file": "words_1.db.gz", "gz_bytes": 4, "raw_bytes": 8, "episodes": 1}],
                }),
                encoding="utf-8",
            ),
            {
                "version": version_int,
                "size_bytes": 14,
                "raw_size_bytes": 26,
                "episodes": 1,
                "transcribed_episodes": 1,
                "segments": 1,
                "terms": 1,
                "words": 1,
                "manifest": {
                    "core": {"file": "core.db.gz", "gz_bytes": 6, "raw_bytes": 10},
                    "talks": [{"file": "talks_1.db.gz", "gz_bytes": 4, "raw_bytes": 8, "episodes": 1}],
                    "words": [{"file": "words_1.db.gz", "gz_bytes": 4, "raw_bytes": 8, "episodes": 1}],
                },
            },
        )[-1],
    )
    export_static_site(dist_dir, show_progress=False)
    assert not stale_dir.exists()
    assert not stale_file.exists()
    assert (dist_dir / "index.html").exists()

    future_ts = time.time() + 3600
    for p in dist_dir.iterdir():
        if p.is_file():
            os.utime(p, (future_ts, future_ts))
    stale_stage = dist_dir / ".build_stage_999999"
    stale_stage.mkdir()
    (stale_stage / "talks_2.db").write_bytes(b"raw-sqlite-leaked")
    (stale_stage / "talks_3.db-journal").write_bytes(b"journal")
    (dist_dir / "stray.db").write_bytes(b"raw-stray")

    monkeypatch.setattr("deeper_dhamma.export_web._is_dist_stale", lambda _p: False)
    capfd.readouterr()

    deploy_to_github_pages(
        dist_dir=dist_dir,
        remote=str(remote_bare),
        branch="gh-pages",
        repo_root=repo_dir,
    )

    captured = capfd.readouterr()
    assert "LF will be replaced by CRLF" not in captured.err
    assert "LF will be replaced by CRLF" not in captured.out

    tree_out = subprocess.check_output(
        ["git", "--git-dir", str(remote_bare), "ls-tree", "-r", "--name-only", "refs/heads/gh-pages"],
        text=True,
    )
    deployed_files = set(tree_out.splitlines())
    assert {"index.html", "core.db.gz", "talks_1.db.gz", "words_1.db.gz"}.issubset(deployed_files)
    assert not any(".build_stage_" in f for f in deployed_files)
    assert not any(f.endswith((".db", ".db-journal")) for f in deployed_files)

    app_blob = subprocess.check_output(
        ["git", "--git-dir", str(remote_bare), "show", "refs/heads/gh-pages:app.js"],
    )
    assert b"\r\n" not in app_blob

    monkeypatch.setattr("deeper_dhamma.export_web._GITHUB_HARD_MAX_BYTES", 1024)
    (dist_dir / "words_1.db.gz").write_bytes(b"x" * 2048)
    with pytest.raises(RuntimeError, match="Refusing to deploy"):
        deploy_to_github_pages(
            dist_dir=dist_dir,
            remote=str(remote_bare),
            branch="gh-pages",
            repo_root=repo_dir,
        )


def _update_sample_episode_text(db_path: Path, ep_id: str, new_text: str) -> None:
    """Updates one episode's speech segment text and word blob to produce a distinct corpus."""
    tdb = TranscriptDatabase(db_path=db_path, pipeline_db_path=db_path.with_name("sample_pipe.db"))
    tdb.save_episode(
        episode_metadata={
            "id": ep_id,
            "title": "Mindfulness of Breathing | Ajahn Brahm",
            "upload_date": "20200101",
            "primary_teacher": "ajahn_brahm",
            "primary_display": "Ajahn Brahm",
            "media_url": f"https://example.com/{ep_id}.mp3",
        },
        attributed_segments=[
            {
                "start": 0.0,
                "end": 5.0,
                "speaker_slug": "ajahn_brahm",
                "speaker_display": "Ajahn Brahm",
                "text": new_text,
            }
        ],
        duration_sec=120.0,
        year="2020",
        filename_stem=ep_id,
    )
    words = [
        {"word": f" {tok}", "start": i * 0.4, "end": i * 0.4 + 0.35}
        for i, tok in enumerate(new_text.split())
    ]
    tdb.save_episode_words(ep_id, pack_words_blob(words))


def test_site_data_snapshot_preserves_full_sharded_bundle(tmp_path: Path):
    """Rebuilding with changed corpus archives outgoing db_manifest + core/talks/words shards into site_data."""
    if not BUDDHISM_LEXICON_DB_PATH.exists():
        pytest.skip("Lexicon database not present")

    src_db_path = _seed_sample_transcripts_db(tmp_path)
    out_dir = tmp_path / "dist"
    archive_dir = tmp_path / "site_data"

    res1 = compile_sharded_static_databases(
        out_dir,
        version_int=1796800001,
        num_talks_shards=2,
        num_words_shards=2,
        transcripts_db_path=src_db_path,
        show_progress=False,
        snapshot_archive_dir=archive_dir,
    )
    assert res1["snapshot"]["archived"] is False
    assert res1["snapshot"]["reason"] == "no_prior_bundle"

    v1_bytes = {
        p.name: p.read_bytes()
        for p in out_dir.iterdir()
        if p.name == "db_manifest.json" or p.name.endswith(".db.gz")
    }

    _update_sample_episode_text(
        src_db_path,
        "pb10001",
        "Mindfulness of breathing leads to deep samadhi, piti, and sukha.",
    )
    res2 = compile_sharded_static_databases(
        out_dir,
        version_int=1796800002,
        num_talks_shards=2,
        num_words_shards=2,
        transcripts_db_path=src_db_path,
        show_progress=False,
        snapshot_archive_dir=archive_dir,
    )
    assert res2["snapshot"]["archived"] is True
    assert res2["snapshot"]["retained_count"] == 1
    assert res2["corpus_sha256"] != res1["corpus_sha256"]

    snap_dir = Path(res2["snapshot"]["path"])
    assert snap_dir.parent == archive_dir
    assert re.match(r"^\d{4}-\d{2}-\d{2}_v1796800001$", snap_dir.name)
    for fname, expected_bytes in v1_bytes.items():
        assert (snap_dir / fname).read_bytes() == expected_bytes

    meta = json.loads((snap_dir / "snapshot_meta.json").read_text(encoding="utf-8"))
    assert meta["version"] == 1796800001
    assert meta["corpus_sha256"] == res1["corpus_sha256"]
    assert set(meta["files"]) == set(v1_bytes)

    active_manifest = json.loads((out_dir / "db_manifest.json").read_text(encoding="utf-8"))
    assert active_manifest["version"] == 1796800002
    assert active_manifest["corpus_sha256"] == res2["corpus_sha256"]


def test_site_data_snapshot_skips_unchanged_and_historical_duplicates(tmp_path: Path):
    """Repeated no-op rebuilds and rollbacks to already-archived corpora do not create duplicate snapshots."""
    if not BUDDHISM_LEXICON_DB_PATH.exists():
        pytest.skip("Lexicon database not present")

    src_db_path = _seed_sample_transcripts_db(tmp_path)
    v1_backup_db = tmp_path / "sample_v1_backup.db"
    with sqlite3.connect(src_db_path) as src_c, sqlite3.connect(v1_backup_db) as dst_c:
        src_c.backup(dst_c)

    out_dir = tmp_path / "dist"
    archive_dir = tmp_path / "site_data"
    v2_text = "Mindfulness of breathing leads to deep jhana and stillness."
    v4_text = "Mindfulness of breathing leads to serene insight."

    res1 = compile_sharded_static_databases(
        out_dir, version_int=20261201, num_talks_shards=2, num_words_shards=2,
        transcripts_db_path=src_db_path, show_progress=False, snapshot_archive_dir=archive_dir,
    )
    # No-op rebuild with new version_int
    res_noop = compile_sharded_static_databases(
        out_dir, version_int=20261202, num_talks_shards=2, num_words_shards=2,
        transcripts_db_path=src_db_path, show_progress=False, snapshot_archive_dir=archive_dir,
    )
    assert res_noop["snapshot"]["archived"] is False
    assert res_noop["snapshot"]["reason"] == "unchanged_corpus"
    assert _list_site_data_snapshots(archive_dir) == []

    # Change to v2 -> archives v1
    _update_sample_episode_text(src_db_path, "pb10001", v2_text)
    res2 = compile_sharded_static_databases(
        out_dir, version_int=20261203, num_talks_shards=2, num_words_shards=2,
        transcripts_db_path=src_db_path, show_progress=False, snapshot_archive_dir=archive_dir,
    )
    assert res2["snapshot"]["archived"] is True

    # Rollback DB to exact v1 backup -> archives v2
    res3 = compile_sharded_static_databases(
        out_dir, version_int=20261204, num_talks_shards=2, num_words_shards=2,
        transcripts_db_path=v1_backup_db, show_progress=False, snapshot_archive_dir=archive_dir,
    )
    assert res3["snapshot"]["archived"] is True
    assert res3["corpus_sha256"] == res1["corpus_sha256"]

    # Advance to v4 -> outgoing v3 matches already-archived v1, so skip archiving
    _update_sample_episode_text(src_db_path, "pb10001", v4_text)
    res4 = compile_sharded_static_databases(
        out_dir, version_int=20261205, num_talks_shards=2, num_words_shards=2,
        transcripts_db_path=src_db_path, show_progress=False, snapshot_archive_dir=archive_dir,
    )
    assert res4["snapshot"]["archived"] is False
    assert res4["snapshot"]["reason"] == "already_archived"

    snaps = _list_site_data_snapshots(archive_dir)
    assert len(snaps) == 2
    hashes = [s["corpus_sha256"] for s in snaps]
    assert len(set(hashes)) == len(hashes)


def test_site_data_snapshot_prunes_to_five_and_preserves_unrelated_entries(tmp_path: Path):
    """Retains only the 5 most recent unique prior snapshots and leaves unrelated files/dirs intact."""
    if not BUDDHISM_LEXICON_DB_PATH.exists():
        pytest.skip("Lexicon database not present")

    src_db_path = _seed_sample_transcripts_db(tmp_path)
    out_dir = tmp_path / "dist"
    archive_dir = tmp_path / "site_data"
    archive_dir.mkdir(parents=True, exist_ok=True)
    unrelated_file = archive_dir / "notes.txt"
    unrelated_file.write_text("keep me", encoding="utf-8")
    unrelated_dir = archive_dir / "custom_dir"
    unrelated_dir.mkdir()
    (unrelated_dir / "keep.txt").write_text("keep me too", encoding="utf-8")

    for step in range(1, 8):
        _update_sample_episode_text(src_db_path, "pb10001", f"Unique transcript revision number {step}.")
        compile_sharded_static_databases(
            out_dir,
            version_int=20261200 + step,
            num_talks_shards=2,
            num_words_shards=2,
            transcripts_db_path=src_db_path,
            show_progress=False,
            snapshot_archive_dir=archive_dir,
            max_snapshots=5,
        )

    snaps = _list_site_data_snapshots(archive_dir)
    assert [s["version"] for s in snaps] == [20261202, 20261203, 20261204, 20261205, 20261206]
    assert not (archive_dir / "2026-12-01_v20261201").exists()
    assert unrelated_file.read_text(encoding="utf-8") == "keep me"
    assert (unrelated_dir / "keep.txt").read_text(encoding="utf-8") == "keep me too"


def test_site_data_snapshot_handles_legacy_bundle_without_corpus_sha256(tmp_path: Path):
    """Legacy dist/ bundles lacking corpus_sha256 are hashed from disk for dedup and archived cleanly."""
    if not BUDDHISM_LEXICON_DB_PATH.exists():
        pytest.skip("Lexicon database not present")

    src_db_path = _seed_sample_transcripts_db(tmp_path)
    out_dir = tmp_path / "dist"
    archive_dir = tmp_path / "site_data"

    res1 = compile_sharded_static_databases(
        out_dir,
        version_int=20261201,
        num_talks_shards=2,
        num_words_shards=2,
        transcripts_db_path=src_db_path,
        show_progress=False,
        snapshot_archive_dir=archive_dir,
    )
    manifest_path = out_dir / "db_manifest.json"
    legacy_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    legacy_manifest.pop("corpus_sha256", None)
    legacy_manifest_bytes = (json.dumps(legacy_manifest, indent=2) + "\n").encode("utf-8")
    manifest_path.write_bytes(legacy_manifest_bytes)

    # Unchanged rebuild should detect identical corpus from legacy shards and skip archiving
    res_unchanged = compile_sharded_static_databases(
        out_dir,
        version_int=20261202,
        num_talks_shards=2,
        num_words_shards=2,
        transcripts_db_path=src_db_path,
        show_progress=False,
        snapshot_archive_dir=archive_dir,
    )
    assert res_unchanged["snapshot"]["archived"] is False
    assert res_unchanged["snapshot"]["reason"] == "unchanged_corpus"

    # Strip corpus_sha256 again to test archiving a legacy bundle when corpus changes
    manifest_path.write_bytes(legacy_manifest_bytes)
    _update_sample_episode_text(src_db_path, "pb10001", "Legacy bundle followed by updated talk text.")
    res_changed = compile_sharded_static_databases(
        out_dir,
        version_int=20261203,
        num_talks_shards=2,
        num_words_shards=2,
        transcripts_db_path=src_db_path,
        show_progress=False,
        snapshot_archive_dir=archive_dir,
    )
    assert res_changed["snapshot"]["archived"] is True
    snap_dir = Path(res_changed["snapshot"]["path"])
    assert (snap_dir / "db_manifest.json").read_bytes() == legacy_manifest_bytes
    meta = json.loads((snap_dir / "snapshot_meta.json").read_text(encoding="utf-8"))
    assert meta["corpus_sha256"] == res1["corpus_sha256"]


def test_compile_sharded_non_dist_dir_does_not_write_default_site_data(tmp_path: Path, monkeypatch):
    """Compiling into a non-DIST_DIR output path must not touch SITE_DATA_ARCHIVE_DIR unless requested."""
    if not BUDDHISM_LEXICON_DB_PATH.exists():
        pytest.skip("Lexicon database not present")

    import deeper_dhamma.export_web as ew

    sentinel_archive = tmp_path / "unexpected_site_data"
    monkeypatch.setattr(ew, "SITE_DATA_ARCHIVE_DIR", sentinel_archive)

    src_db_path = _seed_sample_transcripts_db(tmp_path)
    out_dir = tmp_path / "custom_dist"

    compile_sharded_static_databases(
        out_dir,
        version_int=20261201,
        num_talks_shards=2,
        num_words_shards=2,
        transcripts_db_path=src_db_path,
        show_progress=False,
    )
    _update_sample_episode_text(src_db_path, "pb10001", "Updated text in custom output dir.")
    res2 = compile_sharded_static_databases(
        out_dir,
        version_int=20261202,
        num_talks_shards=2,
        num_words_shards=2,
        transcripts_db_path=src_db_path,
        show_progress=False,
    )
    assert res2["snapshot"]["archived"] is False
    assert res2["snapshot"]["reason"] == "no_archive_dir"
    assert not sentinel_archive.exists()


def test_portal_export_and_legacy_redirect_contract(tmp_path: Path):
    """Verifies export_portal_site produces portal HTML, 404 fallback, CNAME, badges, and legacy DD redirect."""
    dd_dir = tmp_path / "dd"
    bp_dir = tmp_path / "bp"
    dd_dir.mkdir()
    bp_dir.mkdir()
    (dd_dir / "db_manifest.json").write_text(
        json.dumps({"transcribed_episodes": 2971, "segments": 180581}),
        encoding="utf-8",
    )
    (bp_dir / "db_manifest.json").write_text(
        json.dumps({"transcribed_episodes": 0, "segments": 0}),
        encoding="utf-8",
    )

    portal_out = tmp_path / "portal"
    res_path = export_portal_site(
        output_dir=portal_out,
        dd_dir=dd_dir,
        bp_dir=bp_dir,
        local_ports={"dd": 34267, "bp": 34268},
    )
    assert res_path == portal_out.resolve()
    assert (portal_out / "CNAME").read_text(encoding="utf-8").strip() == "deeperdhamma.com"
    assert (portal_out / ".nojekyll").exists()
    assert (portal_out / "icons" / "app_icon.svg").exists()
    sw_text = (portal_out / "svc_worker.js").read_text(encoding="utf-8")
    assert "self.registration.unregister()" in sw_text

    html = (portal_out / "index.html").read_text(encoding="utf-8")
    assert (portal_out / "404.html").read_text(encoding="utf-8") == html
    assert 'id="portal-link-dd" href="https://dd.deeperdhamma.com/"' in html
    assert 'id="portal-link-bp" href="https://bp.deeperdhamma.com/"' in html
    assert 'id="portal-link-dd" href="https://dd.deeperdhamma.com/" target="_blank"' not in html
    assert 'id="portal-link-bp" href="https://bp.deeperdhamma.com/" target="_blank"' not in html
    assert "2,971 talks" in html
    assert "Transcription in progress" in html
    assert '"localDdPort": 34267' in html
    assert '"localBpPort": 34268' in html
    assert "loc.replace(cleanBase + relPath + search + hash)" in html


def test_export_static_site_subdomain_parameterization_dd_and_bp(tmp_path: Path, monkeypatch):
    """Verifies site='dd' and site='bp' parameterize theme, Podbean URL, manifest.json, CNAME, and empty bp DB."""
    monkeypatch.setattr("deeper_dhamma.export_web.ensure_wasm_assets", lambda _p: None)
    monkeypatch.setattr("deeper_dhamma.export_web.TRANSCRIPTS_DB_PATH", tmp_path / "missing_transcripts.db")

    # 1. bp builds an empty sharded SQLite bundle (with lexicon if available) and Sage theme
    bp_dir = tmp_path / "bp_site"
    export_static_site(output_dir=bp_dir, show_progress=False, site="bp", local_portal_port=34266)

    assert (bp_dir / "CNAME").read_text(encoding="utf-8").strip() == "bp.deeperdhamma.com"
    bp_manifest = json.loads((bp_dir / "db_manifest.json").read_text(encoding="utf-8"))
    assert bp_manifest["format"] == "sharded_v1"
    assert bp_manifest["episodes"] == 0
    assert bp_manifest["transcribed_episodes"] == 0

    bp_core_db = tmp_path / "bp_core.db"
    bp_core_db.write_bytes(gzip.decompress((bp_dir / "core.db.gz").read_bytes()))
    c_conn = sqlite3.connect(bp_core_db)
    try:
        assert c_conn.execute("SELECT COUNT(*) FROM episodes;").fetchone()[0] == 0
        assert c_conn.execute("SELECT COUNT(*) FROM v_talk_series_summary;").fetchone()[0] == 0
    finally:
        c_conn.close()

    bp_pwa = json.loads((bp_dir / "manifest.json").read_text(encoding="utf-8"))
    assert bp_pwa["name"] == "BSWA Podcast"
    bp_html = (bp_dir / "index.html").read_text(encoding="utf-8")
    assert 'data-archive="bp"' in bp_html
    assert '<h1 class="brand-title" id="site-title">BSWA Podcast</h1>' in bp_html
    assert '<link rel="canonical" href="https://bp.deeperdhamma.com/">' in bp_html
    assert '"podbeanBaseUrl": "https://podcast.bswa.org"' in bp_html
    assert '"exportPrefix": "bswa_podcast"' in bp_html
    assert '"localPortalPort": 34266' in bp_html

    bp_icon_files = [bp_dir / "icons" / "app_icon.svg", *(bp_dir / "icons").glob("view_*.svg")]
    assert len(bp_icon_files) == 9
    for icon_path in bp_icon_files:
        svg_text = icon_path.read_text(encoding="utf-8")
        assert "#10b981" in svg_text
        assert "#34d399" in svg_text
        assert "#f59e0b" not in svg_text.lower()
        assert "#fbbf24" not in svg_text.lower()
        assert "#ec4899" in svg_text

    # 2. dd preserves Saffron theme and deeperdhamma.podbean.com config
    dd_dir = tmp_path / "dd_site"
    dd_dir.mkdir()
    stub_manifest = {
        "format": "sharded_v1",
        "version": 1700000001,
        "core": {"id": "core", "file": "core.db.gz"},
        "talks": [{"id": "talks_1", "file": "talks_1.db.gz"}],
        "words": [{"id": "words_1", "file": "words_1.db.gz"}],
        "episodes": 10,
    }
    (dd_dir / "db_manifest.json").write_text(json.dumps(stub_manifest), encoding="utf-8")
    (dd_dir / "core.db.gz").write_bytes(b"stub")
    (dd_dir / "talks_1.db.gz").write_bytes(b"stub")
    (dd_dir / "words_1.db.gz").write_bytes(b"stub")
    export_static_site(output_dir=dd_dir, static_only=True, site="dd")

    assert (dd_dir / "CNAME").read_text(encoding="utf-8").strip() == "dd.deeperdhamma.com"
    dd_html = (dd_dir / "index.html").read_text(encoding="utf-8")
    assert 'data-archive="dd"' in dd_html
    assert '<h1 class="brand-title" id="site-title">Deeper Dhamma</h1>' in dd_html
    assert '<link rel="canonical" href="https://dd.deeperdhamma.com/">' in dd_html
    assert '"podbeanBaseUrl": "https://deeperdhamma.podbean.com"' in dd_html
    assert '"exportPrefix": "deeper_dhamma"' in dd_html
    assert (dd_dir / "style.css").read_text(encoding="utf-8").find('body[data-archive="bp"]') != -1
    assert "--accent-rgb: 16, 185, 129;" in (bp_dir / "style.css").read_text(encoding="utf-8")
    for css_name in ("style_lexicon.css", "style_transcript.css"):
        css_text = (bp_dir / css_name).read_text(encoding="utf-8")
        assert "245, 158, 11" not in css_text
        assert "var(--accent-rgb)" in css_text
    for dd_icon_name in ("app_icon.svg", "view_home.svg"):
        dd_svg = (dd_dir / "icons" / dd_icon_name).read_text(encoding="utf-8")
        assert "#f59e0b" in dd_svg
        assert "#fbbf24" in dd_svg


def test_compile_empty_sharded_database_valid_sqlite_headers(tmp_path: Path):
    """compile_empty_sharded_database writes valid gzipped SQLite files with user_version stamped."""
    out_dir = tmp_path / "empty_bundle"
    res = compile_empty_sharded_database(out_dir, version_int=20261214, show_progress=False)
    assert res["episodes"] == 0
    for fname in ("core.db.gz", "talks_1.db.gz", "words_1.db.gz"):
        raw = gzip.decompress((out_dir / fname).read_bytes())
        assert raw.startswith(b"SQLite format 3\x00")


def test_compile_sharded_static_databases_isolates_archives_and_scales_shards(tmp_path: Path):
    """Verifies archive='dd' vs archive='bp' strictly partition compiled core/talks/words bundles."""
    if not BUDDHISM_LEXICON_DB_PATH.exists():
        pytest.skip("Lexicon database not present")

    assert _choose_shard_count(0, 38 * 1024 * 1024, min_shards=4) == 1
    assert _choose_shard_count(100 * 1024 * 1024, 38 * 1024 * 1024, min_shards=4) == 4
    assert _choose_shard_count(170 * 1024 * 1024, 38 * 1024 * 1024, min_shards=4) == 5

    db_path = tmp_path / "multi_archive.db"
    tdb = TranscriptDatabase(db_path=db_path, pipeline_db_path=tmp_path / "pipe.db")
    tdb.save_episode(
        episode_metadata={"id": "pb_dd_1", "title": "DD Exclusive | Ajahn Brahm", "upload_date": "20260101", "primary_teacher": "ajahn_brahm", "primary_display": "Ajahn Brahm"},
        attributed_segments=[{"start": 0.0, "end": 2.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Deeper Dhamma unique phrase alpha."}],
        duration_sec=60.0,
        year="2026",
        filename_stem="pb_dd_1",
        archive="dd",
    )
    tdb.save_episode(
        episode_metadata={"id": "pb_bp_1", "title": "BP Exclusive | Ajahn Brahmali", "upload_date": "20260102", "primary_teacher": "ajahn_brahmali", "primary_display": "Ajahn Brahmali"},
        attributed_segments=[{"start": 0.0, "end": 2.0, "speaker": "ajahn_brahmali", "speaker_display": "Ajahn Brahmali", "text": "BSWA podcast unique phrase omega."}],
        duration_sec=60.0,
        year="2026",
        filename_stem="pb_bp_1",
        archive="bp",
    )
    tdb.save_episode_words("pb_dd_1", pack_words_blob([{"word": " alpha", "start": 0.0, "end": 0.5}]))
    tdb.save_episode_words("pb_bp_1", pack_words_blob([{"word": " omega", "start": 0.0, "end": 0.5}]))

    bp_out = tmp_path / "bp_out"
    res_bp = compile_sharded_static_databases(
        bp_out,
        version_int=20261215,
        num_talks_shards=1,
        num_words_shards=1,
        transcripts_db_path=db_path,
        show_progress=False,
        archive="bp",
    )
    assert res_bp["episodes"] == 1
    assert res_bp["transcribed_episodes"] == 1
    assert res_bp["words"] == 1

    bp_core = tmp_path / "bp_core.db"
    bp_core.write_bytes(gzip.decompress((bp_out / "core.db.gz").read_bytes()))
    c_conn = sqlite3.connect(bp_core)
    try:
        ep_ids = [r[0] for r in c_conn.execute("SELECT id FROM episodes;").fetchall()]
        assert ep_ids == ["pb_bp_1"]
    finally:
        c_conn.close()

    bp_talks = tmp_path / "bp_talks.db"
    bp_talks.write_bytes(gzip.decompress((bp_out / "talks_1.db.gz").read_bytes()))
    t_conn = sqlite3.connect(bp_talks)
    try:
        assert t_conn.execute("SELECT COUNT(*) FROM transcripts_fts WHERE transcripts_fts MATCH 'omega';").fetchone()[0] == 1
        assert t_conn.execute("SELECT COUNT(*) FROM transcripts_fts WHERE transcripts_fts MATCH 'alpha';").fetchone()[0] == 0
    finally:
        t_conn.close()


def test_export_static_site_bp_banner_and_preview_hint(tmp_path: Path, monkeypatch, capsys):
    """Verifies bp build output avoids 'BSWA BSWA Podcast' and recommends '--site bp --run'."""
    dist_dir = tmp_path / "bp"

    def fake_shards(out_dir, version_int, show_progress=True, **kwargs):
        out_path = Path(out_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        for name in ("core.db.gz", "talks_1.db.gz", "words_1.db.gz", "db_manifest.json"):
            (out_path / name).write_bytes(b"stub")
        manifest = {
            "version": version_int,
            "core": {"file": "core.db.gz", "gz_bytes": 4, "raw_bytes": 8},
            "talks": [{"file": "talks_1.db.gz", "gz_bytes": 4, "raw_bytes": 8, "episodes": 1}],
            "words": [{"file": "words_1.db.gz", "gz_bytes": 4, "raw_bytes": 8, "episodes": 1}],
        }
        return {
            "episodes": 1,
            "transcribed_episodes": 1,
            "segments": 10,
            "terms": 5,
            "size_bytes": 12,
            "raw_size_bytes": 24,
            "manifest": manifest,
        }

    monkeypatch.setattr("deeper_dhamma.export_web.compile_sharded_static_databases", fake_shards)
    monkeypatch.setattr("deeper_dhamma.export_web.ensure_wasm_assets", lambda _p: None)
    export_static_site(dist_dir, show_progress=False, site="bp")

    captured = capsys.readouterr().out
    assert "BSWA Podcast: Static Web & SQLite WASM Compiler" in captured
    assert "BSWA BSWA Podcast" not in captured
    assert "python main.py web --site bp --run" in captured


def test_compute_archive_reconciliation_complete_in_progress_and_fallback(tmp_path: Path):
    """Verifies per-archive reconciliation math for complete (dd), in-progress (bp), and DB-only fallback."""
    import xml.etree.ElementTree as ET
    from deeper_dhamma.config import get_site_config
    from deeper_dhamma.reconciliation import (
        compute_archive_reconciliation,
        render_notes_catalog_section_html,
        render_reconciliation_svg_desktop,
        render_reconciliation_svg_mobile,
    )
    from deeper_dhamma.storage import PipelineStateDatabase

    db_path = tmp_path / "transcripts.db"
    pipe_path = tmp_path / "pipeline.db"
    tdb = TranscriptDatabase(db_path=db_path, pipeline_db_path=pipe_path)
    pdb = PipelineStateDatabase(db_path=pipe_path)

    # Seed 2 transcribed DD episodes and 1 transcribed BP episode
    for ep_id, title, up_date, arch in (
        ("dd_1", "Mindfulness & Calm | Ajahn Brahm", "20200101", "dd"),
        ("dd_2", "Jhana Practice | Ajahn Brahmali", "20210101", "dd"),
        ("bp_1", "Friday Talk | Ajahn Jagaro", "19900601", "bp"),
    ):
        tdb.save_episode(
            episode_metadata={
                "id": ep_id,
                "title": title,
                "upload_date": up_date,
                "primary_teacher": "ajahn_brahm",
                "primary_display": "Ajahn Brahm",
                "media_url": f"https://example.com/{ep_id}.mp3",
            },
            attributed_segments=[
                {"start": 0.0, "end": 2.0, "speaker_slug": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Dhamma talk."}
            ],
            duration_sec=3600.0,
            year=up_date[:4],
            filename_stem=ep_id,
            archive=arch,
        )

    # Record pipeline download errors & no_transcribable_speech exclusion
    pdb.record_error("dd_404", "HTTP Error 404: Removed from CDN by host", operation="download", title="Lost DD Talk")
    pdb.record_error("bp_404", "HTTP Error 404: Removed from CDN by host", operation="download", title="Lost BP Talk & Notes")
    dd_exc_path = tmp_path / "dd_arch" / "2020" / "standalone" / "2020-02-02_chant.mp3"
    dd_exc_path.parent.mkdir(parents=True, exist_ok=True)
    dd_exc_path.write_bytes(b"mp3")
    pdb.mark_excluded("dd_chant", reason="no_transcribable_speech", title="Chanting Track", filepath=str(dd_exc_path), year=2020)

    # DD audio files on disk: 2 transcribed + 1 excluded = 3 files
    dd_arch = tmp_path / "dd_arch"
    (dd_arch / "2020" / "standalone" / "2020-01-01_dd_1.mp3").write_bytes(b"mp3")
    (dd_arch / "2021" / "standalone").mkdir(parents=True, exist_ok=True)
    (dd_arch / "2021" / "standalone" / "2021-01-01_dd_2.mp3").write_bytes(b"mp3")

    dd_catalog = tmp_path / "dd_catalog.json"
    dd_catalog.write_text(
        json.dumps([
            {"id": "dd_1", "title": "Mindfulness & Calm | Ajahn Brahm", "upload_date": "20200101", "media_url": "https://example.com/dd_1.mp3"},
            {"id": "dd_2", "title": "Jhana Practice | Ajahn Brahmali", "upload_date": "20210101", "media_url": "https://example.com/dd_2.mp3"},
            {"id": "dd_dup_url", "title": "Mindfulness & Calm Duplicate | Ajahn Brahm", "upload_date": "20200102", "media_url": "https://example.com/dd_1.mp3"},
            {"id": "dd_dup_rec", "title": "Jhana Practice | Ajahn Brahmali", "upload_date": "20210101", "media_url": "https://example.com/dd_2_copy.mp3"},
            {"id": "dd_chant", "title": "Chanting Track | Ajahn Brahm", "upload_date": "20200202", "media_url": "https://example.com/dd_chant.mp3"},
            {"id": "dd_404", "title": "Lost DD Talk", "upload_date": "20200303", "media_url": "https://example.com/dd_404.mp3"},
            {"id": "dd_th", "title": "Retreat in Thai Language | Ajahn", "upload_date": "20210404", "media_url": "https://example.com/dd_th.mp3"},
            {"id": "dd_si", "title": "Talk with Sinhalese translation | Ajahn", "upload_date": "20210505", "media_url": "https://example.com/dd_si.mp3"},
        ]),
        encoding="utf-8",
    )

    rec_dd = compute_archive_reconciliation(
        "dd",
        transcripts_db_path=db_path,
        pipeline_db_path=pipe_path,
        catalog_path=dd_catalog,
        archive_dir=dd_arch,
    )
    assert rec_dd["total_feed"] == 8
    assert rec_dd["non_english_total"] == 2
    assert rec_dd["non_english_by_lang"] == {"Sinhalese": 1, "Thai": 1}
    assert rec_dd["english_in_scope"] == 6
    assert rec_dd["unavailable_count"] == 1
    assert rec_dd["active_english"] == 5
    assert rec_dd["duplicate_url_count"] == 1
    assert rec_dd["duplicate_recording_count"] == 1
    assert rec_dd["excluded_speech_count"] == 1
    assert rec_dd["pending_transcription"] == 0
    assert rec_dd["transcribed"] == 2
    assert rec_dd["is_complete"] is True
    assert (
        rec_dd["non_english_total"]
        + rec_dd["unavailable_count"]
        + rec_dd["dedup_and_excluded_total"]
        + rec_dd["pending_transcription"]
        + rec_dd["transcribed"]
    ) == rec_dd["total_feed"]

    # Validate DD SVG XML & content
    dd_cfg = get_site_config("dd")
    ET.fromstring(render_reconciliation_svg_desktop(rec_dd, dd_cfg))
    ET.fromstring(render_reconciliation_svg_mobile(rec_dd, dd_cfg))

    # BP in-progress archive (Indonesian + Chinese, empty URL + 404, 2 pending files on disk)
    bp_arch = tmp_path / "bp_arch"
    (bp_arch / "1990" / "standalone").mkdir(parents=True)
    for fname in ("1990-06-01_bp_1.mp3", "2024-01-01_bp_2.mp3", "2024-01-02_bp_3.mp3"):
        (bp_arch / "1990" / "standalone" / fname).write_bytes(b"mp3")

    bp_catalog = tmp_path / "bp_catalog.json"
    bp_catalog.write_text(
        json.dumps([
            {"id": "bp_1", "title": "Friday Talk | Ajahn Jagaro", "upload_date": "19900601", "media_url": "https://example.com/bp_1.mp3"},
            {"id": "bp_2", "title": "Guided Meditation | Ajahn Brahm", "upload_date": "20240101", "media_url": "https://example.com/bp_2.mp3"},
            {"id": "bp_3", "title": "Q&A Session | Ajahn Brahmali", "upload_date": "20240102", "media_url": "https://example.com/bp_3.mp3"},
            {"id": "bp_dup", "title": "Q&A Session Re-post | Ajahn Brahmali", "upload_date": "20240103", "media_url": "https://example.com/bp_3.mp3"},
            {"id": "bp_empty", "title": "Dead Link | Ajahn", "upload_date": "20170101", "media_url": ""},
            {"id": "bp_404", "title": "Lost BP Talk & Notes", "upload_date": "20040305", "media_url": "https://example.com/bp_404.mp3"},
            {"id": "bp_id", "title": "Talk (in Indonesian Language) | Guest", "upload_date": "20241124", "media_url": "https://example.com/bp_id.mp3"},
            {"id": "bp_zh", "title": "Talk (talk with a Chinese translator) | Ajahn", "upload_date": "20190314", "media_url": "https://example.com/bp_zh.mp3"},
        ]),
        encoding="utf-8",
    )

    rec_bp = compute_archive_reconciliation(
        "bp",
        transcripts_db_path=db_path,
        pipeline_db_path=pipe_path,
        catalog_path=bp_catalog,
        archive_dir=bp_arch,
    )
    assert rec_bp["total_feed"] == 8
    assert rec_bp["non_english_total"] == 2
    assert rec_bp["non_english_by_lang"] == {"Chinese": 1, "Indonesian": 1}
    assert rec_bp["unavailable_count"] == 2
    assert rec_bp["active_english"] == 4
    assert rec_bp["duplicate_url_count"] == 1
    assert rec_bp["pending_transcription"] == 2
    assert rec_bp["transcribed"] == 1
    assert rec_bp["is_complete"] is False
    assert (
        rec_bp["non_english_total"]
        + rec_bp["unavailable_count"]
        + rec_bp["dedup_and_excluded_total"]
        + rec_bp["pending_transcription"]
        + rec_bp["transcribed"]
    ) == rec_bp["total_feed"]

    bp_cfg = get_site_config("bp")
    bp_desk_svg = render_reconciliation_svg_desktop(rec_bp, bp_cfg)
    bp_mob_svg = render_reconciliation_svg_mobile(rec_bp, bp_cfg)
    ET.fromstring(bp_desk_svg)
    ET.fromstring(bp_mob_svg)
    assert "1 removed (404) · 1 missing audio link" in bp_desk_svg
    assert "Duplicates &amp; Excluded Non-Speech" in bp_desk_svg
    assert "Pending Transcription" in bp_desk_svg
    assert "1 Chinese" in bp_desk_svg and "1 Indonesian" in bp_desk_svg
    sec_html = render_notes_catalog_section_html(rec_bp, bp_cfg)
    assert "Lost BP Talk &amp; Notes" in sec_html
    assert 'id="notes-tbl-transcribed"' in sec_html
    assert 'id="notes-svg-transcribed"' in sec_html

    # Missing catalog fallback
    rec_fallback = compute_archive_reconciliation(
        "bp",
        transcripts_db_path=db_path,
        pipeline_db_path=pipe_path,
        catalog_path=tmp_path / "missing_catalog.json",
        archive_dir=tmp_path / "missing_arch",
    )
    assert rec_fallback["has_catalog"] is False
    assert rec_fallback["transcribed"] == 1
    assert rec_fallback["total_feed"] == 1


def test_export_static_site_renders_per_archive_reconciliation_svg_and_table(tmp_path: Path, monkeypatch):
    """Verifies export_static_site injects per-archive reconciliation SVGs/tables with zero cross-archive leakage."""
    import xml.etree.ElementTree as ET
    from deeper_dhamma.config import get_feed_config

    db_path = tmp_path / "multi.db"
    pipe_path = tmp_path / "pipe.db"
    tdb = TranscriptDatabase(db_path=db_path, pipeline_db_path=pipe_path)
    tdb.save_episode(
        episode_metadata={"id": "dd1", "title": "DD Talk | Ajahn Brahm", "upload_date": "20200101", "primary_teacher": "ajahn_brahm", "primary_display": "Ajahn Brahm", "media_url": "https://example.com/dd1.mp3"},
        attributed_segments=[{"start": 0.0, "end": 1.0, "speaker_slug": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Saffron talk."}],
        duration_sec=1800.0, year="2020", filename_stem="dd1", archive="dd",
    )
    tdb.save_episode(
        episode_metadata={"id": "bp1", "title": "BP Talk | Ajahn Jagaro", "upload_date": "19910101", "primary_teacher": "ajahn_jagaro", "primary_display": "Ajahn Jagaro", "media_url": "https://example.com/bp1.mp3"},
        attributed_segments=[{"start": 0.0, "end": 1.0, "speaker_slug": "ajahn_jagaro", "speaker_display": "Ajahn Jagaro", "text": "Sage talk."}],
        duration_sec=900.0, year="1991", filename_stem="bp1", archive="bp",
    )

    dd_arch = tmp_path / "dd_arch"
    bp_arch = tmp_path / "bp_arch"
    (dd_arch / "2020" / "standalone").mkdir(parents=True)
    (dd_arch / "2020" / "standalone" / "2020-01-01_dd1.mp3").write_bytes(b"mp3")
    (bp_arch / "1991" / "standalone").mkdir(parents=True)
    (bp_arch / "1991" / "standalone" / "1991-01-01_bp1.mp3").write_bytes(b"mp3")
    (bp_arch / "1991" / "standalone" / "1991-01-02_bp2.mp3").write_bytes(b"mp3")

    dd_cat = dd_arch / "catalog.json"
    dd_cat.write_text(json.dumps([
        {"id": "dd1", "title": "DD Talk | Ajahn Brahm", "upload_date": "20200101", "media_url": "https://example.com/dd1.mp3"},
        {"id": "dd_th", "title": "Thai Retreat | Ajahn", "upload_date": "20210101", "media_url": "https://example.com/dd_th.mp3"},
    ]), encoding="utf-8")
    bp_cat = bp_arch / "catalog.json"
    bp_cat.write_text(json.dumps([
        {"id": "bp1", "title": "BP Talk | Ajahn Jagaro", "upload_date": "19910101", "media_url": "https://example.com/bp1.mp3"},
        {"id": "bp2", "title": "Pending Talk | Ajahn", "upload_date": "19910102", "media_url": "https://example.com/bp2.mp3"},
        {"id": "bp_id", "title": "Talk (in Indonesian Language)", "upload_date": "20240101", "media_url": "https://example.com/bp_id.mp3"},
    ]), encoding="utf-8")

    def fake_get_feed_by_code(code: str):
        base = get_feed_config("deeperdhamma" if code == "dd" else "bswa_podcast")
        if code == "dd":
            base["archive_dir"] = dd_arch
            base["catalog_path"] = dd_cat
        else:
            base["archive_dir"] = bp_arch
            base["catalog_path"] = bp_cat
        return base

    monkeypatch.setattr("deeper_dhamma.export_web.TRANSCRIPTS_DB_PATH", db_path)
    monkeypatch.setattr("deeper_dhamma.export_web.PIPELINE_DB_PATH", pipe_path)
    monkeypatch.setattr("deeper_dhamma.reconciliation.get_feed_by_code", fake_get_feed_by_code)
    monkeypatch.setattr("deeper_dhamma.export_web.get_feed_by_code", fake_get_feed_by_code)
    monkeypatch.setattr("deeper_dhamma.export_web.ensure_wasm_assets", lambda _p: None)

    dd_out = tmp_path / "dist_dd"
    bp_out = tmp_path / "dist_bp"
    export_static_site(dd_out, show_progress=False, site="dd")
    export_static_site(bp_out, show_progress=False, site="bp")

    dd_html = (dd_out / "index.html").read_text(encoding="utf-8")
    bp_html = (bp_out / "index.html").read_text(encoding="utf-8")

    assert "{{" not in dd_html and "{{" not in bp_html
    assert "3,323" not in dd_html and "3,323" not in bp_html
    assert "Sinhalese" not in bp_html and "Sinhalese" not in dd_html
    assert "1 Thai" in dd_html
    assert "1 Indonesian" in bp_html
    assert "Pending Transcription" in bp_html
    assert "Complete Transcribed Library" in dd_html

    for html_doc in (dd_html, bp_html):
        for cls in ("notes-diagram-svg--desktop", "notes-diagram-svg--mobile"):
            m = re.search(rf'<svg class="notes-diagram-svg {cls}".*?</svg>', html_doc, flags=re.DOTALL)
            assert m is not None, f"Missing {cls}"
            ET.fromstring(m.group(0))

    # Preserve LF line endings on edited web sources
    assert b"\r\n" not in (PROJECT_ROOT / "deeper_dhamma" / "web" / "views" / "index.html").read_bytes()
    assert b"\r\n" not in (PROJECT_ROOT / "deeper_dhamma" / "web" / "static" / "app.js").read_bytes()


def test_refresh_site_reconciliation_after_sync_updates_built_bundles_and_skips_temp_dirs(tmp_path: Path, monkeypatch):
    """Verifies post-sync refresh updates existing bundles for the feed and ignores temp dirs or unbuilt bundles."""
    from deeper_dhamma.export_web import refresh_site_reconciliation_after_sync

    bp_arch = tmp_path / "bp_archive"
    bp_arch.mkdir()
    bp_dist = tmp_path / "dist_bp"
    bp_dist.mkdir()
    (bp_dist / "db_manifest.json").write_text(
        json.dumps({
            "format": "sharded_v1",
            "version": 123,
            "core": {"file": "core.db.gz"},
            "talks": [{"file": "talks_1.db.gz"}],
            "words": [{"file": "words_1.db.gz"}],
            "episodes": 1,
            "transcribed_episodes": 1,
        }),
        encoding="utf-8",
    )
    (bp_dist / "core.db.gz").write_bytes(b"stub")
    (bp_dist / "talks_1.db.gz").write_bytes(b"stub")
    (bp_dist / "words_1.db.gz").write_bytes(b"stub")

    monkeypatch.setattr(
        "deeper_dhamma.export_web.get_feed_config",
        lambda _slug: {
            "slug": "bswa_podcast",
            "url_code": "bp",
            "archive_dir": bp_arch,
            "catalog_path": bp_arch / "catalog.json",
        },
    )
    monkeypatch.setattr(
        "deeper_dhamma.export_web.get_site_config",
        lambda _code: {
            "code": "bp",
            "title": "BSWA Podcast",
            "subtitle": "Unofficial BSWA Audio Archive",
            "domain": "bp.deeperdhamma.com",
            "canonical_url": "https://bp.deeperdhamma.com/",
            "portal_url": "https://deeperdhamma.com/",
            "podbean_base_url": "https://podcast.bswa.org",
            "accent": "sage",
            "theme_color": "#0b1120",
            "export_prefix": "bswa_podcast",
            "home_desc": "Explore BSWA Podcast talks.",
            "search_desc": "Search BSWA Podcast talks.",
            "dist_dir": bp_dist,
        },
    )
    calls = []
    monkeypatch.setattr(
        "deeper_dhamma.export_web.export_static_site",
        lambda target_dir, **kwargs: calls.append((Path(target_dir), kwargs)) or Path(target_dir),
    )

    # 1. Temp / non-matching archive_dir must be skipped
    assert refresh_site_reconciliation_after_sync("bswa_podcast", tmp_path / "other_dir") == []
    assert calls == []

    # 2. Matching archive_dir with built bundle triggers static-only refresh
    refreshed = refresh_site_reconciliation_after_sync("bswa_podcast", bp_arch)
    assert refreshed == [bp_dist.resolve()]
    assert len(calls) == 1
    assert calls[0][1]["static_only"] is True
    assert calls[0][1]["site"] == "bp"

    # 3. Missing db_manifest.json skips silently
    (bp_dist / "db_manifest.json").unlink()
    assert refresh_site_reconciliation_after_sync("bswa_podcast", bp_arch) == []


def test_run_sync_triggers_post_sync_web_refresh(tmp_path: Path, monkeypatch):
    """Verifies run_sync invokes refresh_site_reconciliation_after_sync on live exits but never on dry_run."""
    from deeper_dhamma.downloader import run_sync

    arch_dir = tmp_path / "bp"
    arch_dir.mkdir()
    cat_file = arch_dir / "catalog.json"
    cat_file.write_text(
        json.dumps([
            {"id": "pb1", "title": "Talk One | Ajahn Brahm", "upload_date": "20260101", "media_url": "https://example.com/1.mp3"}
        ]),
        encoding="utf-8",
    )
    alog_file = arch_dir / "archive.log"
    alog_file.write_text("generic 1\n", encoding="utf-8")

    monkeypatch.setattr("deeper_dhamma.downloader.ensure_binary", lambda _b: True)
    monkeypatch.setattr("deeper_dhamma.downloader.get_or_update_catalog", lambda *a, **k: json.loads(cat_file.read_text(encoding="utf-8")))
    monkeypatch.setattr("deeper_dhamma.downloader.reorganize_existing_files", lambda *a, **k: None)
    monkeypatch.setattr("deeper_dhamma.downloader.cleanup_corrupted_archive_files", lambda *a, **k: None)
    monkeypatch.setattr("deeper_dhamma.downloader.setup_sync_logging", lambda _p: __import__("logging").getLogger("test_sync"))

    refresh_calls = []
    monkeypatch.setattr(
        "deeper_dhamma.export_web.refresh_site_reconciliation_after_sync",
        lambda slug, adir, log=None: refresh_calls.append((slug, Path(adir))) or [],
    )

    # Dry run must not trigger refresh
    run_sync(target_dir=arch_dir, catalog_file=cat_file, archive_log_file=alog_file, log_file=tmp_path / "sync.log", dry_run=True, feed="bswa_podcast")
    assert refresh_calls == []

    # catalog_only triggers refresh
    run_sync(target_dir=arch_dir, catalog_file=cat_file, archive_log_file=alog_file, log_file=tmp_path / "sync.log", catalog_only=True, feed="bswa_podcast")
    assert len(refresh_calls) == 1

    # All episodes already synced triggers refresh
    run_sync(target_dir=arch_dir, catalog_file=cat_file, archive_log_file=alog_file, log_file=tmp_path / "sync.log", feed="bswa_podcast")
    assert len(refresh_calls) == 2
