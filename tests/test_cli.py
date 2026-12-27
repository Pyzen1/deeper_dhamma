"""
Unit tests for the Unified Command-Line Interface (cli.py).

Verifies:
1. "One Obvious Way" principle and deterministic help on incomplete input.
2. Argument parsing for all core subcommands (search, export, status, lexicon, audit, web, serve).
3. Explicit action trigger requirements (e.g. --run required for execution).
4. CLI command execution dispatching with non-destructive dry-run/read-only parameters.
"""

import json
import runpy
import sys
from io import StringIO
from pathlib import Path
from unittest.mock import patch
import pytest

from deeper_dhamma.cli import (
    cmd_audit,
    cmd_export,
    cmd_lexicon,
    cmd_search,
    cmd_status,
    cmd_web,
    main,
)


def test_cli_empty_argv_prints_top_level_help_and_exits():
    """Verifies running with no arguments prints top-level usage and exits cleanly with code 0."""
    with patch("sys.stdout", new_callable=StringIO) as mock_out:
        with pytest.raises(SystemExit) as exc_info:
            main([])
        assert exc_info.value.code == 0
        output = mock_out.getvalue()
        assert "BSWA Deeper Dhamma" in output
        assert "Available subcommands" in output


def test_cli_subcommand_without_args_prints_subparser_help_and_exits():
    """Verifies that invoking a subcommand alone prints that command's help and exits with code 0."""
    for subcmd in ["search", "export", "status", "lexicon", "audit", "serve", "web"]:
        with patch("sys.stdout", new_callable=StringIO) as mock_out:
            with pytest.raises(SystemExit) as exc_info:
                main([subcmd])
            assert exc_info.value.code == 0
            output = mock_out.getvalue()
            assert f"usage: " in output or "help" in output.lower()


def test_cli_search_subcommand_parsing():
    """Verifies search subcommand argument routing and parameter extraction."""
    with patch("deeper_dhamma.cli.cmd_search") as mock_cmd:
        main(["search", "mindfulness", "--limit", "10", "--exact"])
        mock_cmd.assert_called_once()
        args = mock_cmd.call_args[0][0]
        assert args.query == "mindfulness"
        assert args.limit == 10
        assert args.exact is True


def test_cli_status_subcommand_parsing():
    """Verifies status subcommand argument parsing across flags."""
    with patch("deeper_dhamma.cli.cmd_status") as mock_cmd:
        main(["status", "--summary", "--year", "2026", "--json"])
        mock_cmd.assert_called_once()
        args = mock_cmd.call_args[0][0]
        assert args.summary is True
        assert args.year == 2026
        assert args.json is True


def test_cli_export_subcommand_parsing():
    """Verifies export subcommand argument parsing."""
    with patch("deeper_dhamma.cli.cmd_export") as mock_cmd:
        main(["export", "--id", "pb28113880", "--format", "vtt", "--output-dir", "exports/"])
        mock_cmd.assert_called_once()
        args = mock_cmd.call_args[0][0]
        assert args.id == "pb28113880"
        assert args.format == "vtt"
        assert args.output_dir == "exports/"


def test_cli_lexicon_subcommand_parsing():
    """Verifies lexicon subcommand argument parsing."""
    with patch("deeper_dhamma.cli.cmd_lexicon") as mock_cmd:
        main(["lexicon", "--lookup", "jhana"])
        mock_cmd.assert_called_once()
        args = mock_cmd.call_args[0][0]
        assert args.lookup == "jhana"


def test_cli_audit_subcommand_parsing():
    """Verifies audit subcommand argument parsing with dry-run safety."""
    with patch("deeper_dhamma.cli.cmd_audit") as mock_cmd:
        main(["audit", "--scan", "--quick", "--dry-run", "--workers", "4"])
        mock_cmd.assert_called_once()
        args = mock_cmd.call_args[0][0]
        assert args.scan is True
        assert args.quick is True
        assert args.dry_run is True
        assert args.workers == 4


def test_cli_web_and_serve_explicit_run_flags():
    """
    Verifies that commands with side effects require explicit action flags (-r/--run)
    in compliance with the Interface Design Principle.
    """
    with patch("deeper_dhamma.cli.cmd_serve") as mock_serve:
        main(["serve", "--run", "--port", "34266"])
        mock_serve.assert_called_once()
        args = mock_serve.call_args[0][0]
        assert args.run is True
        assert args.port == 34266

    with patch("deeper_dhamma.cli.cmd_web") as mock_web:
        main(["web", "--build", "--run", "--port", "8080"])
        mock_web.assert_called_once()
        args = mock_web.call_args[0][0]
        assert args.build is True
        assert args.run is True
        assert args.port == 8080


def test_cli_lexicon_live_lookup_execution():
    """Executes a live read-only lexicon lookup through the CLI router and verifies formatted output."""
    with patch("sys.stdout", new_callable=StringIO) as mock_out:
        main(["lexicon", "--lookup", "anapanasati"])
        output = mock_out.getvalue()
        assert "anapanasati" in output.lower()
        assert "breath" in output.lower() or "mindfulness" in output.lower()


def test_cli_lexicon_compound_lookup_execution():
    """Verifies that hyphenated EBT compounds (citta-viveka, kaya-viveka) resolve via CLI with SuttaCentral URLs."""
    with patch("sys.stdout", new_callable=StringIO) as mock_out:
        main(["lexicon", "--lookup", "citta-viveka"])
        output = mock_out.getvalue()
        assert "cittaviveka" in output.lower()
        assert "seclusion" in output.lower()
        assert "https://suttacentral.net/mnd2" in output

    with patch("sys.stdout", new_callable=StringIO) as mock_out:
        main(["lexicon", "--lookup", "kaya-viveka"])
        output = mock_out.getvalue()
        assert "kayaviveka" in output.lower()
        assert "seclusion" in output.lower()
        assert "https://suttacentral.net/mnd2" in output


def test_cli_status_live_summary_execution(tmp_path):
    """Executes status summary through the CLI router against an isolated empty environment."""
    from deeper_dhamma.status import collect_status

    arch = tmp_path / "archive"
    arch.mkdir()
    cat = tmp_path / "catalog.json"
    cat.write_text("[]", encoding="utf-8")
    log_p = tmp_path / "archive.log"
    log_p.write_text("", encoding="utf-8")
    status_data = collect_status(
        archive_dir=arch,
        db_path=tmp_path / "transcripts.db",
        catalog_path=cat,
        archive_log_path=log_p,
    )

    with patch("deeper_dhamma.status.collect_status", return_value=status_data), \
         patch("sys.stdout", new_callable=StringIO) as mock_out:
        main(["status", "--summary"])
        output = mock_out.getvalue()
        assert "Deeper Dhamma" in output or "Catalog" in output or "Archive" in output


def test_main_py_entrypoint_help(monkeypatch):
    """Verifies top-level main.py launcher routes cleanly to cli.main."""
    from deeper_dhamma.config import PROJECT_ROOT

    monkeypatch.setattr(sys, "argv", [str(PROJECT_ROOT / "main.py"), "--help"])
    with patch("sys.stdout", new_callable=StringIO) as mock_out:
        with pytest.raises(SystemExit) as exc_info:
            runpy.run_path(str(PROJECT_ROOT / "main.py"), run_name="__main__")
        assert exc_info.value.code == 0
        out = mock_out.getvalue()
        for subcmd in ("sync", "transcribe", "search", "export", "lexicon", "status", "audit", "web", "serve"):
            assert subcmd in out


def test_cli_transcribe_subcommand_parsing_single_id():
    """Verifies transcribe subcommand argument routing with --id."""
    with patch("deeper_dhamma.cli.cmd_transcribe") as mock_cmd:
        main(["transcribe", "--id", "pb27940021", "--max-duration", "60", "--batch-size", "1"])
        mock_cmd.assert_called_once()
        args = mock_cmd.call_args[0][0]
        assert args.id == ["pb27940021"]
        assert args.max_duration == 60.0
        assert args.batch_size == 1


def test_cli_transcribe_subcommand_parsing_short_flag():
    """Verifies transcribe subcommand argument routing with short flag -i."""
    with patch("deeper_dhamma.cli.cmd_transcribe") as mock_cmd:
        main(["transcribe", "-i", "pb27940021"])
        mock_cmd.assert_called_once()
        args = mock_cmd.call_args[0][0]
        assert args.id == ["pb27940021"]


def test_cli_transcribe_subcommand_parsing_multiple_ids():
    """Verifies transcribe subcommand parsing with multiple Podbean IDs."""
    with patch("deeper_dhamma.cli.cmd_transcribe") as mock_cmd:
        main(["transcribe", "--id", "pb27940021", "pb28113880"])
        mock_cmd.assert_called_once()
        args = mock_cmd.call_args[0][0]
        assert args.id == ["pb27940021", "pb28113880"]


def test_resolve_audio_path_valid_podbean_id(tmp_path, monkeypatch):
    """Verifies that resolve_audio_path resolves valid Podbean IDs with or without 'pb' prefix."""
    from deeper_dhamma.catalog import parse_episode_metadata
    from deeper_dhamma.storage import TranscriptDatabase

    title = "April 9 Day Retreat (2/19) | Ajahn Brahm"
    upload_date = "20260422"
    yr, series, stem = parse_episode_metadata(title, upload_date)
    audio_file = tmp_path / "archive" / yr / series / f"{stem}.mp3"
    audio_file.parent.mkdir(parents=True)
    audio_file.write_bytes(b"mp3")

    cat_path = tmp_path / "catalog.json"
    cat_path.write_text(
        json.dumps([{"id": "pb27940021", "title": title, "upload_date": upload_date}]),
        encoding="utf-8",
    )
    monkeypatch.setattr("deeper_dhamma.config.CATALOG_PATH", cat_path)

    tdb = TranscriptDatabase(db_path=tmp_path / "t.db", pipeline_db_path=tmp_path / "p.db")
    path_pb, err1 = tdb.resolve_audio_path("pb27940021", archive_dir=tmp_path / "archive")
    assert err1 is None
    assert path_pb == audio_file

    path_num, err2 = tdb.resolve_audio_path("27940021", archive_dir=tmp_path / "archive")
    assert err2 is None
    assert path_num == path_pb


def test_resolve_audio_path_missing_and_undownloaded(tmp_path, monkeypatch):
    """Verifies helpful error reporting for undownloaded catalog talks and non-existent IDs."""
    from deeper_dhamma.storage import TranscriptDatabase

    arch_dir = tmp_path / "archive"
    arch_dir.mkdir()
    cat_path = tmp_path / "catalog.json"
    cat_path.write_text(
        json.dumps([{"id": "pb28002457", "title": "Undownloaded Talk", "upload_date": "20260501"}]),
        encoding="utf-8",
    )
    monkeypatch.setattr("deeper_dhamma.config.CATALOG_PATH", cat_path)

    tdb = TranscriptDatabase(db_path=tmp_path / "t.db", pipeline_db_path=tmp_path / "p.db")
    path_undownloaded, err_undownloaded = tdb.resolve_audio_path("pb28002457", archive_dir=arch_dir)
    assert path_undownloaded is None
    assert "not found in local archive" in err_undownloaded
    assert "sync" in err_undownloaded

    path_none, err_none = tdb.resolve_audio_path("pb99999999", archive_dir=arch_dir)
    assert path_none is None
    assert "not found in catalog or archive" in err_none


def test_cmd_transcribe_execution_with_id_retranscribes(tmp_path):
    """Verifies that cmd_transcribe processes and retranscribes a targeted Podbean ID."""
    from unittest.mock import MagicMock
    from deeper_dhamma.cli import cmd_transcribe

    audio_file = tmp_path / "2026-04-22_2026_april_9_day_retreat_02_19_ajahn_brahm.mp3"
    audio_file.write_bytes(b"mp3")

    mock_tdb = MagicMock()
    mock_tdb.resolve_audio_path.return_value = (audio_file, None)

    mock_args = MagicMock()
    mock_args.id = ["pb27940021"]
    mock_args.file = None
    mock_args.year = None
    mock_args.series = None
    mock_args.all = False
    mock_args.archive_dir = str(tmp_path)
    mock_args.device = "cpu"
    mock_args.model_size = "large-v3"
    mock_args.batch_size = 1
    mock_args.force = False
    mock_args.limit = None
    mock_args.max_duration = 30.0
    mock_args.retry_errors = False
    mock_args.no_progress = True

    mock_pipeline = MagicMock()
    mock_pipeline.process_file.return_value = {
        "status": "success",
        "episode_id": "pb27940021",
        "elapsed_sec": 1.2,
        "turns_count": 5,
    }

    with patch("deeper_dhamma.storage.TranscriptDatabase", return_value=mock_tdb), \
         patch("deeper_dhamma.pipeline.TranscriptionPipeline", return_value=mock_pipeline), \
         patch("deeper_dhamma.export_web.export_static_site"):
        cmd_transcribe(mock_args)
        mock_pipeline.process_file.assert_called_once()
        call_args = mock_pipeline.process_file.call_args[1]
        assert call_args["audio_path"] == audio_file


def test_cmd_transcribe_invalid_id_exits_with_error(tmp_path):
    """Verifies that cmd_transcribe prints error and exits with code 1 when given a non-existent ID."""
    from unittest.mock import MagicMock
    from deeper_dhamma.cli import cmd_transcribe

    mock_tdb = MagicMock()
    mock_tdb.resolve_audio_path.return_value = (None, "Episode 'pb99999999' not found in catalog or archive.")

    mock_args = MagicMock()
    mock_args.id = ["pb99999999"]
    mock_args.file = None
    mock_args.year = None
    mock_args.series = None
    mock_args.all = False
    mock_args.archive_dir = str(tmp_path)

    with patch("deeper_dhamma.storage.TranscriptDatabase", return_value=mock_tdb), \
         patch("sys.stdout", new_callable=StringIO) as mock_out:
        with pytest.raises(SystemExit) as exc_info:
            cmd_transcribe(mock_args)
        assert exc_info.value.code == 1
        output = mock_out.getvalue()
        assert "not found in catalog or archive" in output


def test_cmd_transcribe_keyboard_interrupt_exits_130(tmp_path):
    """Verifies that Ctrl+C (KeyboardInterrupt) exits cleanly with code 130 and helpful notice."""
    from unittest.mock import MagicMock
    from deeper_dhamma.cli import cmd_transcribe

    audio_file = tmp_path / "talk.mp3"
    audio_file.write_bytes(b"mp3")

    mock_tdb = MagicMock()
    mock_tdb.resolve_audio_path.return_value = (audio_file, None)

    mock_args = MagicMock()
    mock_args.id = ["pb27940021"]
    mock_args.file = None
    mock_args.year = None
    mock_args.series = None
    mock_args.all = False
    mock_args.archive_dir = str(tmp_path)
    mock_args.device = "cpu"
    mock_args.model_size = "large-v3"
    mock_args.batch_size = 1
    mock_args.force = False
    mock_args.limit = None
    mock_args.max_duration = None
    mock_args.retry_errors = False
    mock_args.no_progress = True

    mock_pipeline = MagicMock()
    mock_pipeline.process_file.side_effect = KeyboardInterrupt()

    with patch("deeper_dhamma.storage.TranscriptDatabase", return_value=mock_tdb), \
         patch("deeper_dhamma.pipeline.TranscriptionPipeline", return_value=mock_pipeline), \
         patch("sys.stdout", new_callable=StringIO) as mock_out:
        with pytest.raises(SystemExit) as exc_info:
            cmd_transcribe(mock_args)
        assert exc_info.value.code == 130
        output = mock_out.getvalue()
        assert "Transcription cancelled by user (Ctrl+C)" in output
        assert "No partial data was committed" in output




def test_transcribe_discovers_m4a_across_all_year_series_and_skips_temp_part(tmp_path):
    """cmd_transcribe --all/--year/--series must include .m4a files and skip temp/part files."""
    from argparse import Namespace
    from unittest.mock import MagicMock, patch
    from deeper_dhamma.cli import cmd_transcribe

    y2016 = tmp_path / "2016"
    y2020 = tmp_path / "2020" / "sutta_retreat"
    y2016.mkdir(parents=True)
    y2020.mkdir(parents=True)

    f_mp3 = y2016 / "2016-01-01_talk_a.mp3"
    f_m4a = y2016 / "2016-04-10_talk_b.m4a"
    f_m4a_upper = y2020 / "2020-03-30_retreat_talk.M4A"
    (y2016 / "2016-04-10_talk_b.temp.m4a").write_bytes(b"temp")
    (y2016 / "2016-04-10_talk_b.m4a.part").write_bytes(b"part")
    for f in (f_mp3, f_m4a, f_m4a_upper):
        f.write_bytes(b"audio")

    def _run_mode(**overrides):
        seen_paths = []
        mock_tdb = MagicMock()
        mock_tdb.has_episode.return_value = False
        mock_pipeline = MagicMock()

        def _fake_process(audio_path, **kwargs):
            seen_paths.append(audio_path)
            return {"status": "ok", "elapsed_sec": 0.1, "episode_id": audio_path.stem, "turns_count": 1}

        mock_pipeline.process_file.side_effect = _fake_process
        args = Namespace(
            id=None,
            file=None,
            year=overrides.get("year"),
            series=overrides.get("series"),
            all=overrides.get("all", False),
            limit=None,
            force=False,
            retry_errors=False,
            max_duration=None,
            device="cpu",
            model_size="turbo",
            batch_size=1,
            archive_dir=str(tmp_path),
            check_updates=False,
            no_progress=True,
        )
        with patch("deeper_dhamma.storage.TranscriptDatabase", return_value=mock_tdb), \
             patch("deeper_dhamma.pipeline.TranscriptionPipeline", return_value=mock_pipeline), \
             patch("deeper_dhamma.export_web.export_static_site"):
            cmd_transcribe(args)
        return seen_paths

    assert set(_run_mode(all=True)) == {f_mp3, f_m4a, f_m4a_upper}
    assert set(_run_mode(year=2016)) == {f_mp3, f_m4a}
    assert _run_mode(series="sutta_retreat") == [f_m4a_upper]


def test_transcribe_force_and_explicit_id_enable_retry_errors(tmp_path):
    """--force and --id should propagate retry_errors=True to pipeline.process_file."""
    from argparse import Namespace
    from unittest.mock import MagicMock, patch
    from deeper_dhamma.cli import cmd_transcribe

    audio = tmp_path / "2020-03-30_meditation.mp3"
    audio.write_bytes(b"mp3")

    for mode_kwargs in (
        {"all": True, "force": True, "id": None},
        {"all": False, "force": False, "id": ["pb16727929"]},
    ):
        mock_tdb = MagicMock()
        mock_tdb.has_episode.return_value = False
        mock_tdb.resolve_audio_path.return_value = (audio, None)
        mock_pipeline = MagicMock()
        mock_pipeline.process_file.return_value = {
            "status": "ok",
            "elapsed_sec": 0.1,
            "episode_id": "pb16727929",
            "turns_count": 1,
        }
        args = Namespace(
            file=None,
            year=None,
            series=None,
            limit=None,
            retry_errors=False,
            max_duration=None,
            device="cpu",
            model_size="turbo",
            batch_size=1,
            archive_dir=str(tmp_path),
            check_updates=False,
            no_progress=True,
            **mode_kwargs,
        )
        with patch("deeper_dhamma.storage.TranscriptDatabase", return_value=mock_tdb), \
             patch("deeper_dhamma.pipeline.TranscriptionPipeline", return_value=mock_pipeline), \
             patch("deeper_dhamma.export_web.export_static_site"):
            cmd_transcribe(args)

        assert mock_pipeline.process_file.call_args.kwargs["retry_errors"] is True


def test_cmd_transcribe_skips_excluded_and_reports_newly_excluded(tmp_path):
    """cmd_transcribe --all skips excluded tracks; explicit processing reporting 'excluded' updates web export."""
    from argparse import Namespace
    from unittest.mock import MagicMock, patch
    from deeper_dhamma.cli import cmd_transcribe

    audio_excl = tmp_path / "2012" / "already_excl.mp3"
    audio_new = tmp_path / "2012" / "new_chant.mp3"
    audio_excl.parent.mkdir(parents=True)
    audio_excl.write_bytes(b"mp3")
    audio_new.write_bytes(b"mp3")

    mock_tdb = MagicMock()
    mock_tdb.has_episode.return_value = False
    mock_tdb.is_excluded.side_effect = lambda stem: "no_transcribable_speech" if stem == "already_excl" else None

    mock_pipeline = MagicMock()
    mock_pipeline.process_file.return_value = {
        "status": "excluded",
        "reason": "no_transcribable_speech",
        "episode_id": "pb_new_chant",
        "elapsed_sec": 0.5,
        "turns_count": 0,
    }
    args = Namespace(
        id=None,
        file=None,
        year=None,
        series=None,
        all=True,
        limit=None,
        force=False,
        retry_errors=False,
        max_duration=None,
        device="cpu",
        model_size="turbo",
        batch_size=1,
        archive_dir=str(tmp_path),
        check_updates=False,
        no_progress=True,
    )
    with patch("deeper_dhamma.storage.TranscriptDatabase", return_value=mock_tdb), \
         patch("deeper_dhamma.pipeline.TranscriptionPipeline", return_value=mock_pipeline), \
         patch("deeper_dhamma.export_web.export_static_site") as mock_export, \
         patch("sys.stdout", new_callable=StringIO) as mock_out:
        cmd_transcribe(args)

    mock_pipeline.process_file.assert_called_once()
    assert "new_chant.mp3" in str(mock_pipeline.process_file.call_args.kwargs["audio_path"])
    assert "0 successful, 1 excluded, 0 failed" in mock_out.getvalue()
    mock_export.assert_called_once()


def test_cli_web_build_static_routing_and_execution(tmp_path):
    """Verifies --build-static routes to static_only=True and skips stale check on --run."""
    with patch("deeper_dhamma.cli.cmd_web") as mock_web:
        main(["web", "--build-static", "--output-dir", str(tmp_path)])
        mock_web.assert_called_once()
        args = mock_web.call_args[0][0]
        assert args.build_static is True
        assert args.build is False

    with patch("deeper_dhamma.export_web.export_static_site") as mock_export, \
         patch("deeper_dhamma.export_web.run_web_preview") as mock_preview:
        main(["web", "--build-static", "--output-dir", str(tmp_path)])
        mock_export.assert_called_once_with(output_dir=str(tmp_path), static_only=True)
        mock_preview.assert_not_called()

    with patch("deeper_dhamma.export_web.export_static_site") as mock_export, \
         patch("deeper_dhamma.export_web.run_web_preview") as mock_preview:
        main(["web", "--build-static", "--run", "--output-dir", str(tmp_path), "--port", "8123"])
        mock_export.assert_called_once_with(output_dir=str(tmp_path), static_only=True)
        mock_preview.assert_called_once_with(
            host="127.0.0.1",
            port=8123,
            dist_dir=str(tmp_path),
            check_stale=False,
        )

    with patch("deeper_dhamma.export_web.export_static_site") as mock_export:
        main(["web", "--build", "--build-static", "--output-dir", str(tmp_path)])
        mock_export.assert_called_once_with(output_dir=str(tmp_path))


def test_cli_export_writes_versioned_filenames_and_headers(tmp_path):
    """Verifies `cmd_export` writes `<id>_v<N>.<ext>` files with version metadata."""
    import json
    from deeper_dhamma.storage import TranscriptDatabase

    db_path = tmp_path / "transcripts.db"
    pipe_path = tmp_path / "pipeline.db"
    tdb = TranscriptDatabase(db_path=db_path, pipeline_db_path=pipe_path)
    meta = {
        "id": "pb55555",
        "title": "Breath Meditation",
        "upload_date": "20261205",
        "primary_teacher": "ajahn_brahm",
        "primary_display": "Ajahn Brahm",
    }
    segs_v1 = [{"start": 0.0, "end": 3.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Be peaceful."}]
    tdb.save_episode(meta, segs_v1, duration_sec=30.0, year="2026", filename_stem="pb55555")
    tdb.save_episode_words("pb55555", b"BLOB")

    out_dir = tmp_path / "exports"
    for fmt in ("md", "vtt", "json"):
        main(["export", "--id", "pb55555", "--format", fmt, "--output-dir", str(out_dir), "--db", str(db_path)])

    md_file = out_dir / "pb55555_v1.md"
    vtt_file = out_dir / "pb55555_v1.vtt"
    json_file = out_dir / "pb55555_v1.json"
    assert md_file.exists()
    assert vtt_file.exists()
    assert json_file.exists()
    assert "- **Transcript Version**: v1" in md_file.read_text(encoding="utf-8")
    assert "NOTE Transcript-Version: v1" in vtt_file.read_text(encoding="utf-8")
    exported_json = json.loads(json_file.read_text(encoding="utf-8"))
    assert exported_json["transcript_version"] == 1

    # Updating transcript content bumps to v2 and batch export writes pb55555_v2.md
    segs_v2 = [{"start": 0.0, "end": 3.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Be very peaceful."}]
    tdb.save_episode(meta, segs_v2, duration_sec=30.0, year="2026", filename_stem="pb55555")

    batch_dir = tmp_path / "batch_exports"
    main(["export", "--all", "--format", "md", "--output-dir", str(batch_dir), "--db", str(db_path)])
    assert (batch_dir / "pb55555_v2.md").exists()
    assert "- **Transcript Version**: v2" in (batch_dir / "pb55555_v2.md").read_text(encoding="utf-8")


def test_postprocess_progress_callback_and_cli_bar(tmp_path, capsys, monkeypatch):
    """Verifies reprocess_episodes progress_callback and cmd_postprocess live progress bar output."""
    from deeper_dhamma.storage import TranscriptDatabase

    db_path = tmp_path / "transcripts.db"
    pipe_path = tmp_path / "pipeline.db"
    monkeypatch.setattr("deeper_dhamma.storage.PIPELINE_DB_PATH", pipe_path)

    tdb = TranscriptDatabase(db_path=db_path, pipeline_db_path=pipe_path)
    for idx, eid in enumerate(("pb_prog_1", "pb_prog_2"), start=1):
        meta = {
            "id": eid,
            "title": f"Retreat Talk {idx}",
            "upload_date": f"2026120{idx}",
            "primary_teacher": "ajahn_brahm",
            "primary_display": "Ajahn Brahm",
        }
        segs = [{"start": 0.0, "end": 3.0, "speaker": "ajahn_brahm", "speaker_display": "Ajahn Brahm", "text": "Sloth and topper."}]
        tdb.save_episode(meta, segs, duration_sec=30.0, year="2026", filename_stem=eid)

    calls = []
    tdb.reprocess_episodes(
        dry_run=True,
        progress_callback=lambda scanned, total, eid, updated: calls.append((scanned, total, eid, updated)),
    )
    assert [(c[0], c[1], c[2]) for c in calls] == [
        (1, 2, "pb_prog_1"),
        (2, 2, "pb_prog_2"),
    ]
    assert calls[-1][3] == 2

    capsys.readouterr()
    main(["postprocess", "--run", "--dry-run", "--db", str(db_path)])
    out = capsys.readouterr().out
    assert "100.0%" in out
    assert "2/2" in out
    assert "ETA:" in out


def test_cli_sync_requires_explicit_action_and_forwards_feed():
    """Verifies sync requires an action flag and routes --feed and --no-index-db to run_sync."""
    with patch("deeper_dhamma.downloader.run_sync") as mock_sync:
        with patch("sys.stdout", new_callable=StringIO) as mock_out:
            with pytest.raises(SystemExit) as exc_info:
                main(["sync", "--feed", "bswa_podcast"])
            assert exc_info.value.code == 0
            assert "usage:" in mock_out.getvalue().lower()
        mock_sync.assert_not_called()

    with patch("deeper_dhamma.downloader.run_sync") as mock_sync:
        main(["sync", "--feed", "bswa_podcast", "--dry-run", "--limit", "5"])
        mock_sync.assert_called_once()
        kwargs = mock_sync.call_args.kwargs
        assert kwargs["feed"] == "bswa_podcast"
        assert kwargs["dry_run"] is True
        assert kwargs["limit"] == 5
        assert kwargs["auto_index_db"] is None

    with patch("deeper_dhamma.downloader.run_sync") as mock_sync:
        main(["sync", "--all", "--no-index-db"])
        mock_sync.assert_called_once()
        kwargs = mock_sync.call_args.kwargs
        assert kwargs["feed"] == "deeperdhamma"
        assert kwargs["auto_index_db"] is False


def test_cli_web_site_routing_and_deploy_guard(tmp_path):
    """Verifies --site dd|bp|map|portal|all routing and refuses --site all --deploy --remote."""
    with patch("deeper_dhamma.export_web.export_static_site") as mock_export, \
         patch("deeper_dhamma.export_web.export_map_site") as mock_map, \
         patch("deeper_dhamma.export_web.export_portal_site") as mock_portal, \
         patch("deeper_dhamma.offline_bundle.build_offline_bundle") as mock_offline_build:
        main(["web", "--site", "all", "--build", "--output-dir", str(tmp_path)])
        assert mock_export.call_count == 2
        mock_export.assert_any_call(output_dir=tmp_path / "dd", site="dd")
        mock_export.assert_any_call(output_dir=tmp_path / "bp", site="bp")
        mock_map.assert_called_once_with(output_dir=tmp_path / "map")
        assert mock_portal.call_count == 2
        mock_portal.assert_any_call(
            output_dir=tmp_path / "portal",
            dd_dir=tmp_path / "dd",
            bp_dir=tmp_path / "bp",
            map_dir=tmp_path / "map",
        )
        mock_offline_build.assert_called_once_with(
            dist_sites_dir=tmp_path,
            output_dir=tmp_path / "_offline",
            skip_site_build=True,
        )
        mock_portal.assert_called_with(
            output_dir=tmp_path / "portal",
            dd_dir=tmp_path / "dd",
            bp_dir=tmp_path / "bp",
            map_dir=tmp_path / "map",
            offline_manifest_path=tmp_path / "_offline" / "offline_manifest.json",
        )

    with patch("deeper_dhamma.export_web.run_multi_site_preview") as mock_multi:
        main(["web", "--site", "all", "--run", "--port", "35000", "--output-dir", str(tmp_path)])
        mock_multi.assert_called_once_with(
            host="127.0.0.1",
            port=35000,
            dist_root=tmp_path,
            check_stale=True,
        )

    with patch("deeper_dhamma.export_web.export_portal_site") as mock_portal, \
         patch("deeper_dhamma.export_web.deploy_to_github_pages") as mock_deploy:
        main(["web", "--site", "portal", "--deploy", "--output-dir", str(tmp_path / "portal")])
        mock_portal.assert_called_once_with(output_dir=str(tmp_path / "portal"))
        mock_deploy.assert_called_once_with(
            dist_dir=str(tmp_path / "portal"),
            remote="portal-pages",
            branch="gh-pages",
            site="portal",
        )

    deploy_order = []
    with patch("deeper_dhamma.export_web.export_static_site") as mock_export, \
         patch("deeper_dhamma.export_web.export_map_site") as mock_map, \
         patch("deeper_dhamma.export_web.export_portal_site") as mock_portal, \
         patch("deeper_dhamma.offline_bundle.build_offline_bundle") as mock_offline_build, \
         patch(
             "deeper_dhamma.offline_bundle.deploy_offline_release",
             side_effect=lambda **kw: deploy_order.append(("offline", kw["output_dir"])),
         ) as mock_offline_deploy, \
         patch(
             "deeper_dhamma.export_web.deploy_to_github_pages",
             side_effect=lambda **kw: deploy_order.append((kw["site"], kw["dist_dir"])),
         ) as mock_deploy:
        main(["web", "--site", "all", "--deploy", "--output-dir", str(tmp_path)])
        assert mock_export.call_count == 2
        mock_export.assert_any_call(output_dir=tmp_path / "dd", site="dd")
        mock_export.assert_any_call(output_dir=tmp_path / "bp", site="bp")
        mock_map.assert_called_once_with(output_dir=tmp_path / "map")
        assert mock_portal.call_count == 2
        mock_offline_build.assert_called_once_with(
            dist_sites_dir=tmp_path,
            output_dir=tmp_path / "_offline",
            skip_site_build=True,
        )
        mock_offline_deploy.assert_called_once_with(output_dir=tmp_path / "_offline")
        assert mock_deploy.call_count == 4
        assert deploy_order == [
            ("dd", tmp_path / "dd"),
            ("bp", tmp_path / "bp"),
            ("map", tmp_path / "map"),
            ("offline", tmp_path / "_offline"),
            ("portal", tmp_path / "portal"),
        ]
        mock_deploy.assert_any_call(
            dist_dir=tmp_path / "dd",
            remote="dd-pages",
            branch="gh-pages",
            site="dd",
        )
        mock_deploy.assert_any_call(
            dist_dir=tmp_path / "bp",
            remote="bp-pages",
            branch="gh-pages",
            site="bp",
        )
        mock_deploy.assert_any_call(
            dist_dir=tmp_path / "map",
            remote="map-pages",
            branch="gh-pages",
            site="map",
        )
        mock_deploy.assert_any_call(
            dist_dir=tmp_path / "portal",
            remote="portal-pages",
            branch="gh-pages",
            site="portal",
        )

    with patch("deeper_dhamma.export_web.deploy_to_github_pages") as mock_deploy:
        with pytest.raises(SystemExit) as exc_info:
            main(["web", "--site", "all", "--deploy", "--remote", "origin"])
        assert exc_info.value.code == 2
        mock_deploy.assert_not_called()


def test_cli_feed_flag_parsing_across_subcommands():
    """Verifies --feed bswa_podcast routes across transcribe, status, audit, and search."""
    with patch("deeper_dhamma.cli.cmd_transcribe") as mock_tr:
        main(["transcribe", "--feed", "bswa_podcast", "--id", "pb29172813"])
        mock_tr.assert_called_once()
        assert mock_tr.call_args[0][0].feed == "bswa_podcast"

    with patch("deeper_dhamma.status.collect_status") as mock_st, \
         patch("deeper_dhamma.status.print_summary"):
        mock_st.return_value = {}
        main(["status", "--feed", "bswa_podcast", "--summary"])
        mock_st.assert_called_once_with(year_filter=None, feed="bswa_podcast")

    with patch("deeper_dhamma.cli.cmd_audit") as mock_au:
        main(["audit", "--feed", "bswa_podcast", "--scan", "--quick"])
        mock_au.assert_called_once()
        assert mock_au.call_args[0][0].feed == "bswa_podcast"

    with patch("deeper_dhamma.cli.TranscriptDatabase") as mock_tdb_cls:
        mock_tdb = mock_tdb_cls.return_value
        mock_tdb.search_fts.return_value = ([], {"tier": "none"})
        main(["search", "jhana", "--feed", "bswa_podcast"])
        mock_tdb.search_fts.assert_called_once_with(
            "jhana",
            limit=20,
            return_meta=True,
            exact=False,
            archive="bswa_podcast",
        )


def test_cli_voiceprints_multi_feed_and_transcribe_auto_prep(tmp_path):
    """Verifies voiceprints --feed incremental rebuild/inspect and automatic pre-transcription call."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock, patch
    from deeper_dhamma.cli import cmd_transcribe, main

    bp_dir = tmp_path / "bp_audio"
    bp_dir.mkdir()
    bp_cat = tmp_path / "bp_catalog.json"
    bp_cat.write_text("[]", encoding="utf-8")
    (bp_dir / "2025-01-01_test_talk_ajahn_brahm.mp3").write_bytes(b"mp3")

    fake_cfg = {
        "slug": "bswa_podcast",
        "name": "BSWA Podcast",
        "archive_dir": bp_dir,
        "catalog_path": bp_cat,
    }

    with patch("deeper_dhamma.cli.get_feed_config", return_value=fake_cfg), \
         patch("deeper_dhamma.voiceprints.bootstrap_voiceprints", return_value=4) as mock_boot, \
         patch("deeper_dhamma.voiceprints.VoiceprintDatabase") as mock_vp_cls:
        mock_vp = mock_vp_cls.return_value
        mock_vp.count_teachers.return_value = 3
        main(["voiceprints", "--feed", "bswa_podcast", "--rebuild", "--device", "cpu"])
        assert mock_boot.call_args.kwargs["clear_existing"] is False
        assert Path(mock_boot.call_args.kwargs["archive_dir"]) == bp_dir
        mock_vp.upsert_archive_state.assert_called_once()

    with patch("deeper_dhamma.cli.get_feed_config", return_value=fake_cfg), \
         patch("deeper_dhamma.voiceprints.inspect_unknown_audio", return_value=[]) as mock_insp:
        main(["voiceprints", "--feed", "bswa_podcast", "--inspect-unknown", "--dry-run", "--device", "cpu"])
        assert mock_insp.call_args.kwargs["feed"] == "bswa_podcast"
        assert Path(mock_insp.call_args.kwargs["archive_dir"]) == bp_dir
        assert mock_insp.call_args.kwargs["update_db"] is False

    # cmd_transcribe invokes pipeline.prepare_voiceprints(archive_dir=..., feed=...)
    with patch("deeper_dhamma.cli.get_feed_config", return_value=fake_cfg), \
         patch("deeper_dhamma.cli.TranscriptDatabase") as mock_tdb_cls, \
         patch("deeper_dhamma.pipeline.TranscriptionPipeline") as mock_pipe_cls:
        mock_tdb = mock_tdb_cls.return_value
        mock_tdb.has_episode.return_value = False
        mock_tdb.is_excluded.return_value = False
        mock_pipe = mock_pipe_cls.return_value
        mock_pipe.prepare_voiceprints.return_value = {
            "already_ready": False,
            "ran_bootstrap": True,
            "ran_inspect_unknown": True,
            "voiceprints_added": 2,
            "unknowns_inspected": 1,
            "unknowns_resolved": 1,
        }
        mock_pipe.process_file.return_value = {"status": "completed"}

        args = SimpleNamespace(
            feed="bswa_podcast",
            archive_dir=None,
            id=None,
            file=None,
            year=None,
            series=None,
            all=True,
            limit=1,
            force=False,
            device="cpu",
            model_size="turbo",
            batch_size=1,
            check_updates=False,
            prompt_mode="persistent",
            refine_spans=False,
            max_duration=None,
            no_progress=True,
            retry_errors=False,
            retranscribe_mode=False,
            min_audio_duration=None,
        )
        cmd_transcribe(args)
        mock_pipe.prepare_voiceprints.assert_called_once_with(archive_dir=bp_dir, feed="bswa_podcast")
        mock_pipe.process_file.assert_called_once()


def test_cli_voiceprints_list_unknowns_and_identify(capsys):
    """Verifies voiceprints --list-unknowns and --identify rename/merge CLI routing."""
    from unittest.mock import patch
    from deeper_dhamma.cli import main

    with patch("deeper_dhamma.cli.TranscriptDatabase") as mock_tdb_cls, \
         patch("deeper_dhamma.voiceprints.VoiceprintDatabase") as mock_vp_cls:
        mock_tdb = mock_tdb_cls.return_value
        mock_tdb.pipeline_db = None
        mock_vp = mock_vp_cls.return_value
        mock_vp.load_gallery.return_value = [
            {"teacher_slug": "ajahn_brahm", "role": "monastic_primary"}
        ]
        mock_tdb.list_unknown_speakers.return_value = [
            {
                "slug": "unknown_1",
                "display_name": "Unknown 1",
                "episode_count": 2,
                "segment_count": 15,
                "episodes": [{"id": "pb1", "title": "Dharma in Daily Life | Glenda Lee"}],
            },
            {
                "slug": "unknown_2",
                "display_name": "Unknown 2",
                "episode_count": 1,
                "segment_count": 1,
                "episodes": [{"id": "pb2", "title": "On Making A Mistake | Ajahn Brahm | 1990"}],
            },
        ]
        mock_vp.list_unknown_speakers.return_value = [
            {"slug": "unknown_1", "display_name": "Unknown 1", "sample_count": 3, "eras": ["2015_2026"], "sample_files": ["a.mp3"]},
            {"slug": "unknown_2", "display_name": "Unknown 2", "sample_count": 1, "eras": ["1997_2003"], "sample_files": ["b.mp3"]},
        ]

        main(["voiceprints", "--list-unknowns"])
        out = capsys.readouterr().out
        assert "unknown_1" in out
        assert "Dharma in Daily Life | Glenda Lee" in out
        assert 'suggested: Glenda Lee' in out
        assert '--identify unknown_1 --name "Glenda Lee"' in out
        # Already-enrolled known speaker (Ajahn Brahm) must not be falsely suggested for unknown_2
        assert "suggested: Ajahn Brahm" not in out

        mock_tdb.rename_speaker.return_value = {
            "old_slug": "unknown_1",
            "new_slug": "ajahn_example",
            "new_display_name": "Ajahn Example",
            "new_role": "monastic_primary",
            "segments_updated": 15,
            "episodes_updated": 2,
            "merged": False,
        }
        mock_vp.rename_speaker.return_value = 3

        main(["voiceprints", "--identify", "unknown_1", "--name", "Ajahn Example"])
        mock_tdb.rename_speaker.assert_called_once_with(
            old_slug="unknown_1",
            new_display_name="Ajahn Example",
            new_slug=None,
            new_role=None,
            merge_into_slug=None,
        )
        mock_vp.rename_speaker.assert_called_once_with(
            old_slug="unknown_1",
            new_slug="ajahn_example",
            new_display_name="Ajahn Example",
            new_role="monastic_primary",
        )
        out2 = capsys.readouterr().out
        assert "Renamed speaker 'unknown_1' -> 'ajahn_example'" in out2


def test_cli_offline_help_and_dispatch(tmp_path, capsys):
    """Verifies offline subcommand prints targeted help without flags and dispatches --build/--run."""
    from deeper_dhamma.cli import main

    with pytest.raises(SystemExit) as exc_info:
        main(["offline"])
    assert exc_info.value.code == 0
    help_out = capsys.readouterr().out
    assert "--build" in help_out
    assert "--deploy" in help_out
    assert "--run" in help_out

    off_dir = tmp_path / "off"
    with patch("deeper_dhamma.offline_bundle.build_offline_bundle") as mock_build, \
         patch("deeper_dhamma.offline_bundle.deploy_offline_release") as mock_deploy, \
         patch("deeper_dhamma.offline_bundle.run_offline_bundle") as mock_run:
        main([
            "offline",
            "--build",
            "--skip-site-build",
            "--dist-sites-dir", str(tmp_path / "sites"),
            "--output-dir", str(off_dir),
        ])
        mock_build.assert_called_once_with(
            dist_sites_dir=tmp_path / "sites",
            output_dir=off_dir,
            skip_site_build=True,
        )
        mock_deploy.assert_not_called()
        mock_run.assert_not_called()

        # --deploy builds first when manifest is missing
        main([
            "offline",
            "--deploy",
            "--skip-site-build",
            "--dist-sites-dir", str(tmp_path / "sites"),
            "--output-dir", str(off_dir),
        ])
        assert mock_build.call_count == 2
        mock_deploy.assert_called_once_with(output_dir=off_dir)

        # --deploy skips build when manifest already exists
        off_dir.mkdir(parents=True, exist_ok=True)
        (off_dir / "offline_manifest.json").write_text("{}", encoding="utf-8")
        main([
            "offline",
            "--deploy",
            "--output-dir", str(off_dir),
        ])
        assert mock_build.call_count == 2
        assert mock_deploy.call_count == 2

        main([
            "offline",
            "--run",
            "--no-browser",
            "--port", "35000",
            "--output-dir", str(off_dir),
        ])
        mock_run.assert_called_once_with(
            output_dir=off_dir,
            port=35000,
            no_browser=True,
        )
