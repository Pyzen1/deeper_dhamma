"""
Unit and CLI tests for `deeper_dhamma.diff_audit` (`python main.py diff`).
"""

from __future__ import annotations

import gzip
from io import StringIO
import json
from pathlib import Path
import sqlite3
from unittest.mock import patch
import pytest

from deeper_dhamma.cli import main
from deeper_dhamma.diff_audit import (
    compare_corpora,
    format_diff_report,
    list_archived_snapshots,
    resolve_corpus_source,
)
from deeper_dhamma.postprocess import pack_words_blob


def _make_words_for_text(text: str, start_sec: float = 0.0) -> list[dict]:
    words = []
    t = start_sec
    for idx, tok in enumerate(text.split()):
        words.append({
            "word": (" " + tok if idx else tok),
            "start": round(t, 3),
            "end": round(t + 0.4, 3),
            "prob": 0.95,
        })
        t += 0.45
    return words


def _build_sqlite_corpus(
    db_path: Path,
    episodes_data: list[dict],
) -> None:
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE episodes (
            id TEXT PRIMARY KEY,
            title TEXT,
            year INTEGER,
            primary_teacher TEXT,
            is_transcribed INTEGER DEFAULT 1
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE speech_segments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            episode_id TEXT NOT NULL,
            turn_index INTEGER NOT NULL,
            start_sec REAL NOT NULL,
            end_sec REAL NOT NULL,
            speaker_slug TEXT,
            speaker_display TEXT,
            text TEXT NOT NULL
        );
        """
    )
    conn.execute(
        """
        CREATE TABLE episode_words (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            episode_id TEXT UNIQUE NOT NULL,
            words_blob BLOB NOT NULL
        );
        """
    )
    for ep in episodes_data:
        conn.execute(
            "INSERT INTO episodes (id, title, year, primary_teacher, is_transcribed) VALUES (?, ?, ?, ?, 1);",
            (ep["id"], ep["title"], ep.get("year", 2026), ep.get("teacher", "ajahn_brahm")),
        )
        all_words = []
        for idx, (st, en, txt) in enumerate(ep["segments"]):
            conn.execute(
                "INSERT INTO speech_segments (episode_id, turn_index, start_sec, end_sec, speaker_slug, speaker_display, text) "
                "VALUES (?, ?, ?, ?, ?, ?, ?);",
                (ep["id"], idx, st, en, "ajahn_brahm", "Ajahn Brahm", txt),
            )
            all_words.extend(_make_words_for_text(txt, start_sec=st))
        blob = pack_words_blob(all_words, vbr_trailer=ep.get("vbr_trailer", b""))
        if ep.get("corrupt_blob"):
            blob = pack_words_blob(all_words[:-1], vbr_trailer=ep.get("vbr_trailer", b""))
        conn.execute(
            "INSERT INTO episode_words (episode_id, words_blob) VALUES (?, ?);",
            (ep["id"], blob),
        )
    conn.commit()
    conn.close()


def _build_sharded_snapshot(
    snap_dir: Path,
    *,
    version: int,
    archived_at: str,
    corpus_sha: str,
    episodes_data: list[dict],
) -> Path:
    snap_dir.mkdir(parents=True, exist_ok=True)

    core_db = snap_dir / "_core_tmp.db"
    talks_db = snap_dir / "_talks_tmp.db"
    words_db = snap_dir / "_words_tmp.db"

    cc = sqlite3.connect(core_db)
    cc.execute(
        "CREATE TABLE episodes (id TEXT PRIMARY KEY, title TEXT, year INTEGER, primary_teacher TEXT, is_transcribed INTEGER);"
    )
    tc = sqlite3.connect(talks_db)
    tc.execute(
        "CREATE TABLE speech_segments (id INTEGER PRIMARY KEY AUTOINCREMENT, episode_id TEXT, turn_index INTEGER, start_sec REAL, end_sec REAL, text TEXT);"
    )
    wc = sqlite3.connect(words_db)
    wc.execute(
        "CREATE TABLE episode_words (id INTEGER PRIMARY KEY AUTOINCREMENT, episode_id TEXT UNIQUE, words_blob BLOB);"
    )

    seg_count = 0
    for ep in episodes_data:
        cc.execute(
            "INSERT INTO episodes (id, title, year, primary_teacher, is_transcribed) VALUES (?, ?, ?, ?, 1);",
            (ep["id"], ep["title"], ep.get("year", 2026), ep.get("teacher", "ajahn_brahm")),
        )
        all_words = []
        for idx, (st, en, txt) in enumerate(ep["segments"]):
            tc.execute(
                "INSERT INTO speech_segments (episode_id, turn_index, start_sec, end_sec, text) VALUES (?, ?, ?, ?, ?);",
                (ep["id"], idx, st, en, txt),
            )
            all_words.extend(_make_words_for_text(txt, start_sec=st))
            seg_count += 1
        blob = pack_words_blob(all_words, vbr_trailer=ep.get("vbr_trailer", b""))
        wc.execute("INSERT INTO episode_words (episode_id, words_blob) VALUES (?, ?);", (ep["id"], blob))

    cc.commit()
    tc.commit()
    wc.commit()
    cc.close()
    tc.close()
    wc.close()

    for src_db, gz_name in [
        (core_db, "core.db.gz"),
        (talks_db, "talks_1.db.gz"),
        (words_db, "words_1.db.gz"),
    ]:
        (snap_dir / gz_name).write_bytes(gzip.compress(src_db.read_bytes()))
        src_db.unlink()

    manifest = {
        "format": "sharded_v1",
        "version": version,
        "corpus_sha256": corpus_sha,
        "core": {"id": "core", "file": "core.db.gz"},
        "talks": [{"id": "talks_1", "shard": 1, "file": "talks_1.db.gz", "episodes": len(episodes_data)}],
        "words": [{"id": "words_1", "shard": 1, "file": "words_1.db.gz", "episodes": len(episodes_data)}],
        "episodes": len(episodes_data),
        "transcribed_episodes": len(episodes_data),
        "segments": seg_count,
    }
    meta = {
        "version": version,
        "archived_at": archived_at,
        "corpus_sha256": corpus_sha,
        "episodes": len(episodes_data),
        "transcribed_episodes": len(episodes_data),
        "segments": seg_count,
    }
    (snap_dir / "db_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    (snap_dir / "snapshot_meta.json").write_text(json.dumps(meta), encoding="utf-8")
    return snap_dir


def test_diff_audit_detects_progress_regressions_and_clean_state(tmp_path):
    site_data = tmp_path / "site_data"
    vbr_bytes = b"VBR1" + b"\x12\x34" * 8

    base_eps = [
        {
            "id": "ep_progress",
            "title": "MN47 Vimamsaka Sutta",
            "segments": [(0.0, 5.0, "Look at Tatargata teaching and bhagavato sammasambuddhassa.")],
            "vbr_trailer": vbr_bytes,
        },
        {
            "id": "ep_regress",
            "title": "2026 Rains Retreat",
            "segments": [(
                0.0,
                22.0,
                "Namo tassa bhagavato arahato sammasambuddhassa "
                "Namo tassa bhagavato arahato sammasambuddhassa "
                "Buddham Dhammam Sangham namassami",
            )],
            "vbr_trailer": vbr_bytes,
        },
    ]
    _build_sharded_snapshot(
        site_data / "2026-12-07_v1796671399",
        version=1796671399,
        archived_at="2026-12-07T19:23:19.000000Z",
        corpus_sha="aaa111",
        episodes_data=base_eps,
    )

    # Second clean snapshot: only progress, zero regressions
    clean_eps = [
        {
            "id": "ep_progress",
            "title": "MN47 Vimamsaka Sutta",
            "segments": [(
                0.0,
                5.0,
                "Look at Tathagata teaching and Namo tassa bhagavato arahato sammasambuddhassa.",
            )],
            "vbr_trailer": vbr_bytes,
        },
        base_eps[1],
    ]
    _build_sharded_snapshot(
        site_data / "2026-12-09_v1796800000",
        version=1796800000,
        archived_at="2026-12-09T12:00:00.000000Z",
        corpus_sha="bbb222",
        episodes_data=clean_eps,
    )

    # Live DB with both clean progress AND a pb28872214-style regression + lost VBR1
    live_db = tmp_path / "dhamma_transcripts.db"
    _build_sqlite_corpus(
        live_db,
        [
            clean_eps[0],
            {
                "id": "ep_regress",
                "title": "2026 Rains Retreat",
                "segments": [(
                    0.0,
                    22.0,
                    "Namo tassa bhagavato arahato sammasambuddhassa "
                    "Namo tasa bhagavato alahato sama "
                    "maha-sambuddha-sabuddhan-dhamman-sangha-namassa-ami",
                )],
                "vbr_trailer": b"",  # lost VBR1
            },
        ],
    )

    snaps = list_archived_snapshots(site_data)
    assert [s["name"] for s in snaps] == ["2026-12-07_v1796671399", "2026-12-09_v1796800000"]
    assert resolve_corpus_source("previous", site_data_dir=site_data, live_db_path=live_db)["label"] == "2026-12-07_v1796671399"
    assert resolve_corpus_source("latest", site_data_dir=site_data, live_db_path=live_db)["label"] == "2026-12-09_v1796800000"

    # 1. Clean diff: previous -> latest
    clean_rep = compare_corpora(
        "previous",
        "latest",
        site_data_dir=site_data,
        live_db_path=live_db,
        check_words=True,
    )
    assert clean_rep["summary"]["verdict"] == "CLEAN"
    assert clean_rep["progress"]["canonical_formulas_gained"] >= 1
    assert clean_rep["progress"]["residual_distortions_fixed"] >= 1
    assert clean_rep["structural"]["vbr_trailers_lost"] == 0
    assert clean_rep["structural"]["words_token_mismatches"] == 0

    # 2. Regression diff: previous -> live
    reg_rep = compare_corpora(
        "2026-12-07_v1796671399",
        "live",
        site_data_dir=site_data,
        live_db_path=live_db,
        check_words=True,
    )
    assert reg_rep["summary"]["verdict"] == "REGRESSIONS_DETECTED"
    assert reg_rep["regressions"]["canonical_formulas_lost"] >= 2
    assert reg_rep["regressions"]["malformed_tokens_introduced"] == 1
    assert reg_rep["structural"]["vbr_trailers_lost"] == 1
    rendered = format_diff_report(reg_rep, max_examples=5)
    assert "REGRESSIONS_DETECTED" in rendered
    assert "maha-sambuddha-sabuddhan-dhamman-sangha-namassa-ami" in rendered

    # 3. Numbered enumerations (stage 1..4) must NOT trigger false repetition_loop
    num_base = tmp_path / "num_base.db"
    num_live = tmp_path / "num_live.db"
    _build_sqlite_corpus(num_base, [{"id": "ep_num", "title": "Stages", "segments": [(0.0, 4.0, "I dislike stage one, stage two, stage three, stage four.")]}])
    _build_sqlite_corpus(num_live, [{"id": "ep_num", "title": "Stages", "segments": [(0.0, 4.0, "I dislike stage 1, stage 2, stage 3, stage 4.")]}])
    num_rep = compare_corpora(str(num_base), str(num_live), check_words=True)
    assert num_rep["regressions"]["pass2_guard_failures"] == 0
    assert num_rep["summary"]["verdict"] == "CLEAN"


def test_cli_diff_explicit_run_list_and_json_output(tmp_path):
    site_data = tmp_path / "site_data"
    live_db = tmp_path / "dhamma_transcripts.db"

    ep_v1 = [{"id": "ep1", "title": "Sutta", "segments": [(0.0, 2.0, "Look at Tatargata.")]}]
    ep_v2 = [{"id": "ep1", "title": "Sutta", "segments": [(0.0, 2.0, "Look at Tathagata.")]}]
    _build_sharded_snapshot(
        site_data / "2026-12-07_v1796671399",
        version=1796671399,
        archived_at="2026-12-07T19:23:19.000000Z",
        corpus_sha="sha1",
        episodes_data=ep_v1,
    )
    _build_sqlite_corpus(live_db, ep_v2)

    # `main(["diff"])` -> prints help & exits 0
    with patch("sys.stdout", new_callable=StringIO) as mock_out:
        with pytest.raises(SystemExit) as exc:
            main(["diff"])
        assert exc.value.code == 0
        assert "diff" in mock_out.getvalue().lower()

    # Missing `--run` / `--list` must print help, not run compare_corpora
    with patch("deeper_dhamma.diff_audit.compare_corpora") as mock_cmp, \
         patch("sys.stdout", new_callable=StringIO) as mock_out:
        main(["diff", "--base", "latest"])
        mock_cmp.assert_not_called()
        assert "--run" in mock_out.getvalue()

    # `--list`
    with patch("sys.stdout", new_callable=StringIO) as mock_out:
        main(["diff", "--list", "--site-data-dir", str(site_data)])
        assert "2026-12-07_v1796671399" in mock_out.getvalue()

    # `--run` with `--json`
    json_out = tmp_path / "diff_report.json"
    with patch("sys.stdout", new_callable=StringIO) as mock_out:
        main([
            "diff",
            "--run",
            "--base", "latest",
            "--target", "live",
            "--site-data-dir", str(site_data),
            "--db", str(live_db),
            "--check-words",
            "--json", str(json_out),
        ])
        out = mock_out.getvalue()
        assert "CLEAN" in out
        assert json_out.exists()
        parsed = json.loads(json_out.read_text(encoding="utf-8"))
        assert parsed["summary"]["verdict"] == "CLEAN"
        assert parsed["progress"]["residual_distortions_fixed"] == 1
