"""
Unified Command-Line Interface for BSWA Deeper Dhamma Application.

Subcommands:
  sync        Sync podcast catalog and download audio files
  voiceprints Build or inspect reference speaker embeddings gallery
  transcribe  Transcribe audio with faster-whisper, diarization, and Pali editing
  postprocess Re-run non-destructive ASR post-processing across stored transcripts
  refine      Surgically refine suspect Pali/low-confidence spans in existing archive transcripts
  diarize     Detect coarse-diarization gaps and run finer speaker diarization
  diff        Compare site_data snapshots or live DB for transcription progress & regressions
  search      Instant full-text search across transcripts using SQLite FTS5
  export      Generate Markdown, WebVTT, or JSON on demand from database
  lexicon     Query and search the Buddhism Lexicon Database (buddhism_lexicon.db)
  curate      Curate and verify gold-standard reference transcripts
  benchmark   Evaluate transcription accuracy against gold-standard references
  test        Run end-to-end verification test on a 120s audio sample
  status      Inspect transcription progress and available archive audio catalog
  audit       Inspect, audit integrity, and clean/scrub archive audio files
  serve       Launch static web preview server (UI runs 100% in-browser via SQLite WASM)
  web         Compile static distribution (dist/) or run local preview server
  offline     Build or preview portable universal offline app bundle (dist_offline/)
"""

import argparse
import json
import logging
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Dict, Tuple

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("deeper_dhamma")

from deeper_dhamma.config import (
    ARCHIVE_DIR,
    DEFAULT_FEED,
    DEFAULT_WEB_HOST,
    DEFAULT_WEB_PORT,
    DIST_DIR,
    DIST_OFFLINE_DIR,
    DIST_SITES_DIR,
    PODCAST_FEEDS,
    SITE_DATA_ARCHIVE_DIR,
    TRANSCRIPTS_DB_PATH,
    get_feed_config,
    get_site_config,
)
from deeper_dhamma.audio import discover_audio_files
from deeper_dhamma.storage import TranscriptDatabase, format_export_filename


def cmd_sync(args):
    """Executes podcast sync & audio downloading."""
    has_action = any([
        getattr(args, "all", False),
        args.limit is not None,
        args.year is not None,
        bool(args.series),
        getattr(args, "dry_run", False),
        getattr(args, "catalog_only", False),
        getattr(args, "reorganize", False),
        getattr(args, "repair", False),
    ])
    if not has_action:
        args.subparser.print_help()
        sys.exit(0)

    from deeper_dhamma.downloader import run_sync
    run_sync(
        limit=args.limit,
        series=args.series,
        year=args.year,
        dry_run=args.dry_run,
        workers=args.workers,
        rate_limit_mb=getattr(args, "rate_limit_mb", 50),
        sleep_seconds=getattr(args, "sleep_seconds", 0),
        refresh_catalog=getattr(args, "refresh_catalog", False),
        catalog_only=getattr(args, "catalog_only", False),
        reorganize=getattr(args, "reorganize", False),
        allow_non_english=getattr(args, "allow_non_english", False),
        auto_index_db=(False if getattr(args, "no_index_db", False) else None),
        retry_errors=getattr(args, "retry_errors", False),
        repair=getattr(args, "repair", False),
        feed=getattr(args, "feed", DEFAULT_FEED),
    )


def cmd_voiceprints(args):
    """Builds, lists, or inspects reference speaker embeddings."""
    from datetime import datetime, timezone
    from deeper_dhamma.voiceprints import (
        VoiceprintDatabase,
        bootstrap_voiceprints,
        compute_known_teachers_signature,
        inspect_unknown_audio,
    )

    raw_feed = getattr(args, "feed", None)
    explicit_feed = raw_feed.strip() if isinstance(raw_feed, str) and raw_feed.strip() else None
    raw_arch_dir = getattr(args, "archive_dir", None)

    identify_slug = getattr(args, "identify", None)
    if identify_slug:
        new_name = getattr(args, "name", None)
        merge_target = getattr(args, "merge_into", None)
        explicit_new_slug = getattr(args, "new_slug", None)
        explicit_role = getattr(args, "role", None)
        if not new_name and not merge_target and not explicit_new_slug:
            print("[-] --identify requires --name, --new-slug, or --merge-into.")
            sys.exit(1)

        tdb = TranscriptDatabase()
        vp_db = VoiceprintDatabase()
        try:
            res = tdb.rename_speaker(
                old_slug=identify_slug,
                new_display_name=new_name,
                new_slug=explicit_new_slug,
                new_role=explicit_role,
                merge_into_slug=merge_target,
            )
        except ValueError as err:
            print(f"[-] {err}")
            sys.exit(1)

        vp_updated = vp_db.rename_speaker(
            old_slug=identify_slug,
            new_slug=res["new_slug"],
            new_display_name=res["new_display_name"],
            new_role=res["new_role"],
        )
        action = "Merged" if res.get("merged") else "Renamed"
        print(
            f"[✓] {action} speaker '{res['old_slug']}' -> '{res['new_slug']}' "
            f"('{res['new_display_name']}', role={res['new_role']}): "
            f"{res['segments_updated']} segment(s), {res['episodes_updated']} episode(s), "
            f"{vp_updated} voiceprint(s) updated."
        )
        print("[*] Run `python main.py web --build` when ready to refresh static site shards.")
        return

    if getattr(args, "auto_identify", False):
        run_flag = bool(getattr(args, "run", False))
        dry_run = bool(getattr(args, "dry_run", False))
        if not run_flag and not dry_run:
            print("[-] --auto-identify requires --dry-run (preview) or --run (apply changes).")
            if hasattr(args, "subparser"):
                args.subparser.print_help()
            return

        effective_dry_run = dry_run or not run_flag
        tdb = TranscriptDatabase()
        vp_db = VoiceprintDatabase()
        scan = tdb.get_unknown_speaker_self_identifications(read_only=effective_dry_run)
        by_slug = scan["by_slug"]
        known_teachers = scan["known_teachers"]
        episode_counts = scan.get("episode_counts") or {}
        existing_lay_slugs = set(tdb.get_lay_speaker_slugs(read_only=effective_dry_run))
        for g in vp_db.load_gallery(era=None):
            if g.get("role") != "unknown_speaker":
                known_teachers.setdefault(g["teacher_slug"], g["display_name"])
            if re.match(r"^lay_speaker_\d+$", str(g.get("teacher_slug") or "")):
                existing_lay_slugs.add(str(g["teacher_slug"]))

        applied = 0
        skipped_ambiguous = []
        skipped_low_conf = []
        skipped_hubs = []
        planned = []
        planned_lay_by_norm: Dict[str, Tuple[str, str]] = {}

        for u_slug in sorted(
            by_slug.keys(),
            key=lambda s: (0, int(s.split("_")[1])) if s.startswith("unknown_") and s.split("_")[1].isdigit() else (1, s),
        ):
            hits = by_slug[u_slug]
            strong = [h for h in hits if h["confidence"] >= 0.80]
            if not strong:
                skipped_low_conf.append((u_slug, hits[0]))
                continue
            distinct_targets = {h["target_slug"]: h for h in strong}
            if len(distinct_targets) > 1:
                skipped_ambiguous.append((u_slug, list(distinct_targets.values())))
                continue

            ep_count = int(episode_counts.get(u_slug, 1))
            strong_ep_ids = {h["episode_id"] for h in strong}
            if ep_count >= 15 and len(strong_ep_ids) <= 1:
                skipped_hubs.append((u_slug, strong[0], ep_count))
                continue

            best = strong[0]
            target_slug = best["target_slug"]
            is_known_teacher = target_slug in known_teachers
            if best["role"] == "lay_teacher" and not is_known_teacher:
                real_name = best["display_name"]
                real_norm = " ".join(real_name.lower().split())
                existing_lay = tdb.pipeline_db.get_lay_speaker_by_real_name(
                    real_name, read_only=effective_dry_run
                )
                if existing_lay is not None:
                    lay_slug = str(existing_lay["lay_slug"])
                    lay_disp = str(existing_lay["display_name"])
                    is_merge = True
                elif real_norm in planned_lay_by_norm:
                    lay_slug, lay_disp = planned_lay_by_norm[real_norm]
                    is_merge = True
                else:
                    lay_slug, lay_disp = tdb.pipeline_db.allocate_next_lay_speaker_slug(
                        extra_existing_slugs=existing_lay_slugs,
                        read_only=effective_dry_run,
                    )
                    existing_lay_slugs.add(lay_slug)
                    planned_lay_by_norm[real_norm] = (lay_slug, lay_disp)
                    is_merge = False
                planned.append({
                    "u_slug": u_slug,
                    "best": best,
                    "target_slug": lay_slug,
                    "target_display": lay_disp,
                    "target_role": "lay_questioner",
                    "private_real_name": real_name,
                    "is_merge": is_merge,
                    "is_private_lay": True,
                })
            else:
                planned.append({
                    "u_slug": u_slug,
                    "best": best,
                    "target_slug": target_slug,
                    "target_display": known_teachers.get(target_slug, best["display_name"]),
                    "target_role": best["role"],
                    "private_real_name": None,
                    "is_merge": is_known_teacher,
                    "is_private_lay": False,
                })

        mode_label = "DRY RUN (Read-Only Preview)" if effective_dry_run else "LIVE APPLY"
        print(f"\n[*] Auto-Identify Unknown Speakers from Transcript Self-IDs ({mode_label})")
        print(
            f"    Eligible unanimous matches: {len(planned)} | Ambiguous (skipped): {len(skipped_ambiguous)} | "
            f"Broad hubs (skipped): {len(skipped_hubs)} | Low-conf hints (skipped): {len(skipped_low_conf)}"
        )

        for item in planned:
            u_slug = item["u_slug"]
            best = item["best"]
            target_slug = item["target_slug"]
            target_disp = item["target_display"]
            target_role = item["target_role"]
            is_merge = item["is_merge"]
            priv_note = f", private: '{item['private_real_name']}'" if item["private_real_name"] else ""
            action = (
                f"MERGE -> {target_slug} ('{target_disp}'{priv_note})"
                if is_merge
                else f"RENAME -> {target_slug} ('{target_disp}', {target_role}{priv_note})"
            )
            print(f"  - {u_slug:<12} | {action} | conf={best['confidence']:.2f} | [{best['episode_id']}] \"{best['evidence']}\"")
            if not effective_dry_run:
                if is_merge:
                    res = tdb.rename_speaker(old_slug=u_slug, merge_into_slug=target_slug)
                else:
                    res = tdb.rename_speaker(
                        old_slug=u_slug,
                        new_display_name=target_disp,
                        new_slug=target_slug,
                        new_role=target_role,
                    )
                vp_db.rename_speaker(
                    old_slug=u_slug,
                    new_slug=res["new_slug"],
                    new_display_name=res["new_display_name"],
                    new_role=res["new_role"],
                )
                if item["is_private_lay"] and item["private_real_name"]:
                    tdb.pipeline_db.record_lay_speaker_identity(
                        lay_slug=res["new_slug"],
                        display_name=res["new_display_name"],
                        real_name=item["private_real_name"],
                        source_unknown_slug=u_slug,
                        episode_id=best["episode_id"],
                        evidence=best["evidence"],
                        confidence=best["confidence"],
                        kind=best["kind"],
                    )
                applied += 1

        if skipped_hubs:
            print("\n[!] Broad hub clusters (1 self-ID across >=15 episodes; review voiceprints manually):")
            for u_slug, cand, ep_cnt in skipped_hubs[:15]:
                print(f"  - {u_slug:<12}: '{cand['display_name']}' in [{cand['episode_id']}] across {ep_cnt} total episodes")
        if skipped_ambiguous:
            print("\n[!] Ambiguous (conflicting names across turns; review manually):")
            for u_slug, cands in skipped_ambiguous[:15]:
                desc = ", ".join(f"{c['display_name']} ({c['episode_id']})" for c in cands)
                print(f"  - {u_slug:<12}: {desc}")
        if not effective_dry_run:
            print(f"\n[✓] Applied {applied} speaker identification(s).")
        print()
        return

    if getattr(args, "list_unknowns", False):
        from deeper_dhamma.catalog import identify_primary_teacher, suggest_speaker_from_title

        tdb = TranscriptDatabase()
        vp_db = VoiceprintDatabase()
        raw_scan = tdb.get_unknown_speaker_self_identifications(read_only=True)
        self_id_scan = raw_scan if isinstance(raw_scan, dict) else {}
        self_ids_by_slug = self_id_scan.get("by_slug") or {}
        known_teachers_map = self_id_scan.get("known_teachers") or {}
        known_enrolled_slugs = {
            g["teacher_slug"]
            for g in vp_db.load_gallery(era=None)
            if g.get("role") != "unknown_speaker"
        }
        db_unks = {u["slug"]: u for u in tdb.list_unknown_speakers()}
        vp_unks = {u["slug"]: u for u in vp_db.list_unknown_speakers()}
        all_slugs = sorted(
            set(db_unks) | set(vp_unks),
            key=lambda s: (0, int(s.split("_")[1])) if s.startswith("unknown_") and s.split("_")[1].isdigit() else (1, s),
        )
        print(f"\n[*] Persistent unidentified speakers: {len(all_slugs)}")
        if not all_slugs:
            print("    (None enrolled yet.)\n")
            return
        stem_title_map = {}
        pipe_db = getattr(tdb, "pipeline_db", None)
        if pipe_db is not None and hasattr(pipe_db, "_get_connection"):
            try:
                with pipe_db._get_connection() as pconn:
                    for stem_val, title_val in pconn.execute(
                        """
                        SELECT af.filename_stem, es.title
                        FROM archive_files af
                        JOIN episode_states es ON es.archive_file_id = af.id
                        WHERE es.title IS NOT NULL AND es.title != '';
                        """
                    ).fetchall():
                        if stem_val and title_val:
                            stem_title_map[str(stem_val)] = str(title_val)
            except Exception:
                pass

        for slug in all_slugs:
            du = db_unks.get(slug, {})
            vu = vp_unks.get(slug, {})
            disp = du.get("display_name") or vu.get("display_name") or slug
            ep_cnt = du.get("episode_count", 0)
            seg_cnt = du.get("segment_count", 0)
            vp_cnt = vu.get("sample_count", 0)
            print(f"  - {slug:<14} ({disp}): {ep_cnt} episode(s), {seg_cnt} segment(s), {vp_cnt} voiceprint(s)")
            episodes = du.get("episodes", [])
            for ep in episodes[:3]:
                print(f"      * [{ep['id']}] {ep['title']}")

            candidate_titles = []
            for sf in vu.get("sample_files", []):
                sf_stem = Path(sf).stem
                candidate_titles.append(stem_title_map.get(sf_stem) or sf_stem.replace("_", " "))
            for ep in episodes:
                candidate_titles.append(ep.get("title", ""))

            suggestion = None
            for cand_title in candidate_titles:
                cand = suggest_speaker_from_title(cand_title)
                if not cand:
                    continue
                cand_slug, _ = identify_primary_teacher(cand)
                if cand_slug in known_enrolled_slugs:
                    continue
                suggestion = cand
                break
            if suggestion and suggestion.lower() != disp.lower() and suggestion != "Unknown Teacher":
                print(
                    f"      -> suggested: {suggestion}  "
                    f'(run: python main.py voiceprints --identify {slug} --name "{suggestion}")'
                )
            self_hits = self_ids_by_slug.get(slug) or []
            if self_hits:
                seen_hits = {}
                for h in self_hits:
                    seen_hits.setdefault(h["target_slug"], h)
                for h in seen_hits.values():
                    t_slug = h["target_slug"]
                    if t_slug in known_teachers_map or t_slug in known_enrolled_slugs:
                        cmd = f"python main.py voiceprints --identify {slug} --merge-into {t_slug}"
                        label = h["display_name"]
                    elif h["role"] == "lay_teacher":
                        cmd = "python main.py voiceprints --auto-identify --run"
                        label = f"private lay_speaker_N ({h['display_name']})"
                    else:
                        cmd = f'python main.py voiceprints --identify {slug} --name "{h["display_name"]}" --role {h["role"]}'
                        label = h["display_name"]
                    print(
                        f'      -> self-id ({h["confidence"]:.2f}, [{h["episode_id"]}]): '
                        f'"{h["evidence"]}" -> {label}  (run: {cmd})'
                    )
        print()
        return

    if getattr(args, "inspect_unknown", False):
        feed_slug = explicit_feed or DEFAULT_FEED
        feed_cfg = get_feed_config(feed_slug)
        archive_dir = Path(raw_arch_dir) if raw_arch_dir else Path(feed_cfg["archive_dir"])
        print("=" * 80)
        print(f"BSWA Deeper Dhamma: Voiceprint Speaker Identification on Unknown Audio ({feed_slug})")
        print("=" * 80)
        print(f"[*] Feed archive:         {feed_cfg['name']} ({archive_dir})")
        print(f"[*] Confidence threshold: {args.threshold:.2f}")
        print(f"[*] Acoustic scan window: up to {args.max_scan_duration:.0f}s (stride: {args.stride:.0f}s)")
        print(f"[*] Compute device:       {args.device}")
        if getattr(args, "dry_run", False):
            print("[*] Mode:                 DRY RUN (database will not be updated)")
        print("-" * 80)

        results = inspect_unknown_audio(
            archive_dir=archive_dir,
            threshold=args.threshold,
            stride_sec=args.stride,
            max_scan_sec=args.max_scan_duration,
            limit=args.limit,
            device=args.device,
            update_db=not getattr(args, "dry_run", False),
            feed=feed_slug,
        )

        if not getattr(args, "dry_run", False) and not getattr(args, "limit", None) and archive_dir.exists():
            vp_db = VoiceprintDatabase()
            if vp_db.count_voiceprints() > 0:
                vp_db.upsert_archive_state(
                    archive_slug=feed_slug,
                    archive_dir=archive_dir,
                    teachers_signature=compute_known_teachers_signature(),
                    audio_file_count=len(discover_audio_files(archive_dir)),
                    enrolled_teachers=vp_db.count_teachers(),
                    unknown_inspected_at=datetime.now(timezone.utc).isoformat(),
                )

        if not results:
            print("[✓] No unknown audio files to inspect.")
            return

        print(f"\nScanned {len(results)} unknown audio file(s):\n")
        print(f"{'Filename':<75} | {'Year':<4} | {'Detected Teacher':<20} | {'Confidence':<10} | {'Source':<16} | {'Status'}")
        print("-" * 140)
        resolved = 0
        for r in results:
            fname = r["filename"][:74]
            yr = str(r.get("year", ""))
            teacher = r["display_name"]
            conf = f"{r['confidence']:.4f}" if r["identified"] else "N/A"
            src = r.get("detection_source", "voiceprint")
            status = "RESOLVED" if r["identified"] else "Unidentified"
            if r["identified"]:
                resolved += 1
            print(f"{fname:<75} | {yr:<4} | {teacher:<20} | {conf:<10} | {src:<16} | {status}")

        print("=" * 140)
        print(f"[✓] Complete: {resolved} / {len(results)} audio files resolved.")
        if not getattr(args, "dry_run", False) and resolved > 0:
            print("[+] Associations and identified_teachers column successfully updated in dhamma_transcripts.db.")
        return

    if args.rebuild:
        vp_db = VoiceprintDatabase()
        teachers_sig = compute_known_teachers_signature()
        sample_duration_sec = float(getattr(args, "sample_duration", 12.0))
        vad_trim = not getattr(args, "no_vad_trim", False)
        min_clip_purity = float(getattr(args, "min_clip_purity", 0.40))
        if explicit_feed:
            feed_cfg = get_feed_config(explicit_feed)
            archive_dir = Path(raw_arch_dir) if raw_arch_dir else Path(feed_cfg["archive_dir"])
            print(f"[*] Appending voiceprints for '{explicit_feed}' from {archive_dir} (preserving existing gallery)...")
            count = bootstrap_voiceprints(
                archive_dir=archive_dir,
                samples_per_teacher_era=args.samples_per_cluster,
                sample_duration_sec=sample_duration_sec,
                device=args.device,
                clear_existing=False,
                vad_trim=vad_trim,
                min_clip_purity=min_clip_purity,
            )
            if archive_dir.exists():
                vp_db.upsert_archive_state(
                    archive_slug=explicit_feed,
                    archive_dir=archive_dir,
                    teachers_signature=teachers_sig,
                    audio_file_count=len(discover_audio_files(archive_dir)),
                    enrolled_teachers=vp_db.count_teachers(),
                )
            print(f"[✓] Added {count} net voiceprint embedding(s) for '{explicit_feed}'.")
            return

        if raw_arch_dir:
            print(f"[*] Rebuilding voiceprints gallery from {raw_arch_dir}...")
            count = bootstrap_voiceprints(
                archive_dir=raw_arch_dir,
                samples_per_teacher_era=args.samples_per_cluster,
                sample_duration_sec=sample_duration_sec,
                device=args.device,
                clear_existing=True,
                vad_trim=vad_trim,
                min_clip_purity=min_clip_purity,
            )
            print(f"[✓] Voiceprint gallery populated with {count} embeddings.")
            return

        print("[*] Rebuilding voiceprints gallery across all configured archives...")
        ordered_feeds = [DEFAULT_FEED] + [s for s in sorted(PODCAST_FEEDS) if s != DEFAULT_FEED]
        first_written = True
        total_count = 0
        for f_slug in ordered_feeds:
            f_dir = Path(PODCAST_FEEDS[f_slug]["archive_dir"])
            if not f_dir.exists():
                print(f"[-] Skipping '{f_slug}' (directory missing: {f_dir}).")
                continue
            print(f"  -> Scanning '{f_slug}' ({f_dir})...")
            added = bootstrap_voiceprints(
                archive_dir=f_dir,
                samples_per_teacher_era=args.samples_per_cluster,
                sample_duration_sec=sample_duration_sec,
                device=args.device,
                clear_existing=first_written,
                vad_trim=vad_trim,
                min_clip_purity=min_clip_purity,
            )
            first_written = False
            total_count += added
            vp_db.upsert_archive_state(
                archive_slug=f_slug,
                archive_dir=f_dir,
                teachers_signature=teachers_sig,
                audio_file_count=len(discover_audio_files(f_dir)),
                enrolled_teachers=vp_db.count_teachers(),
            )
        print(f"[✓] Voiceprint gallery populated with {total_count} net embeddings.")
        return

    # List mode
    db = VoiceprintDatabase()
    gallery = db.load_gallery(era=args.era)
    print(f"\n[*] Total voiceprints in database: {len(gallery)}")
    counts = {}
    for g in gallery:
        key = (g["display_name"], g["era"])
        counts[key] = counts.get(key, 0) + 1

    for (name, era), count in sorted(counts.items()):
        print(f"  - {name:<22} [{era}]: {count} voiceprint sample(s)")
    print()


def _fmt_hms(seconds: float) -> str:
    """Formats seconds into HH:MM:SS or MM:SS."""
    secs_total = max(0, int(round(seconds)))
    hrs, rem = divmod(secs_total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _format_batch_progress(done: int, total: int, elapsed_sec: float, width: int = 24) -> str:
    """Formats a single-line batch progress bar with count, elapsed time, and ETA."""
    safe_total = max(1, int(total))
    clamped_done = min(safe_total, max(0, int(done)))
    pct = min(100.0, max(0.0, (clamped_done / safe_total) * 100.0))
    filled = int(round((pct / 100.0) * width))
    bar = "=" * filled + "." * (width - filled)
    elapsed_clamped = max(0.0, float(elapsed_sec))
    if clamped_done >= safe_total:
        eta_str = "00:00"
    elif clamped_done <= 0 or elapsed_clamped <= 0.0:
        eta_str = "--:--"
    else:
        eta_str = _fmt_hms((elapsed_clamped / clamped_done) * (safe_total - clamped_done))
    return f"Batch: [{bar}] {pct:5.1f}% ({clamped_done}/{safe_total}) | Elapsed: {_fmt_hms(elapsed_clamped)} | ETA: {eta_str}"


def cmd_transcribe(args):
    """Transcribes audio talks and indexes them into SQLite."""
    from deeper_dhamma.pipeline import TranscriptionPipeline
    from deeper_dhamma.storage import TranscriptDatabase, format_export_filename

    raw_feed = getattr(args, "feed", DEFAULT_FEED)
    feed_slug = raw_feed if isinstance(raw_feed, str) and raw_feed.strip() else DEFAULT_FEED
    feed_cfg = get_feed_config(feed_slug)
    raw_arch_dir = getattr(args, "archive_dir", None)
    archive_dir = Path(raw_arch_dir) if raw_arch_dir else Path(feed_cfg["archive_dir"])
    catalog_path = Path(feed_cfg["catalog_path"])
    tdb = TranscriptDatabase()
    target_id_flag = getattr(args, "id", None)
    is_explicit_id = bool(target_id_flag)
    force_run = getattr(args, "force", False) or is_explicit_id

    # Collect target files
    files = []
    if is_explicit_id:
        target_ids = []
        raw_list = target_id_flag if isinstance(target_id_flag, list) else [target_id_flag]
        for item in raw_list:
            for piece in str(item).replace(",", " ").split():
                if piece.strip():
                    target_ids.append(piece.strip())

        for tid in target_ids:
            if feed_slug != DEFAULT_FEED:
                audio_path, err = tdb.resolve_audio_path(tid, archive_dir=archive_dir, catalog_path=catalog_path)
            else:
                audio_path, err = tdb.resolve_audio_path(tid, archive_dir=archive_dir)
            if err:
                print(f"[-] {err}")
                sys.exit(1)
            files.append(audio_path)
    elif args.file:
        p = Path(args.file)
        if not p.exists():
            print(f"[-] File not found: {args.file}")
            sys.exit(1)
        files = [p]
    elif args.year:
        year_dir = archive_dir / str(args.year)
        if not year_dir.exists():
            print(f"[-] Year directory not found: {year_dir}")
            sys.exit(1)
        files = discover_audio_files(year_dir)
    elif args.series:
        files = [
            p for p in discover_audio_files(archive_dir)
            if args.series.lower() in str(p).lower()
        ]
    elif args.all:
        files = discover_audio_files(archive_dir)

    if not files:
        print("[-] No audio files matched the filter.")
        return

    # Filter already transcribed or excluded files unless force_run
    to_process = []
    skipped_transcribed = 0
    skipped_excluded = 0
    for f in files:
        if not force_run:
            has_ep = tdb.has_episode(f.stem, archive=feed_slug) if feed_slug != DEFAULT_FEED else tdb.has_episode(f.stem)
            if has_ep:
                skipped_transcribed += 1
                continue
            excl_reason = tdb.is_excluded(f.stem, archive=feed_slug) if feed_slug != DEFAULT_FEED else tdb.is_excluded(f.stem)
            if excl_reason is True or (isinstance(excl_reason, str) and bool(excl_reason)):
                skipped_excluded += 1
                continue
        to_process.append(f)

    total_pending = len(to_process)
    if args.limit:
        to_process = to_process[: args.limit]

    print("=" * 75)
    print(f"{feed_cfg['name']} Transcription Pipeline")
    print("=" * 75)
    print(f"[*] Total files matched: {len(files)}")
    if is_explicit_id:
        print(f"[*] Targeted episode mode: Re-transcribing {len(to_process)} specified episode(s)")
    else:
        skip_parts = []
        if skipped_transcribed:
            skip_parts.append(f"{skipped_transcribed} transcribed")
        if skipped_excluded:
            skip_parts.append(f"{skipped_excluded} excluded")
        skip_detail = ", ".join(skip_parts) if skip_parts else "0 existing"
        pending_detail = (
            f"{len(to_process)} of {total_pending}"
            if (args.limit and total_pending > len(to_process))
            else f"{len(to_process)}"
        )
        print(f"[*] Pending processing: {pending_detail} (skipping {skip_detail})")
    if args.max_duration:
        print(f"[*] Testing mode active: duration capped at {args.max_duration:.1f}s per file.")
    print("-" * 75)

    if not to_process:
        print("[✓] All target episodes have already been transcribed. Nothing to do.")
        return

    from deeper_dhamma.prompt_policy import PromptSteeringPolicy
    from deeper_dhamma.span_refine import SpanRefinementPolicy

    raw_prompt_mode = getattr(args, "prompt_mode", "persistent")
    prompt_mode = raw_prompt_mode if isinstance(raw_prompt_mode, str) else "persistent"
    prompt_policy = PromptSteeringPolicy(
        mode=prompt_mode,
        enrich_from_title=(prompt_mode == "persistent"),
    )
    span_refinement_policy = SpanRefinementPolicy(
        enabled=(getattr(args, "refine_spans", False) is True),
    )
    pipeline_kwargs: Dict[str, Any] = {
        "device": args.device,
        "model_size": getattr(args, "model_size", "turbo"),
        "batch_size": getattr(args, "batch_size", 1),
        "check_updates": getattr(args, "check_updates", False),
        "prompt_policy": prompt_policy,
        "span_refinement_policy": span_refinement_policy,
    }
    if feed_slug != DEFAULT_FEED:
        pipeline_kwargs["feed"] = feed_slug
        pipeline_kwargs["catalog_path"] = catalog_path
    pipeline = TranscriptionPipeline(**pipeline_kwargs)

    if hasattr(pipeline, "prepare_voiceprints"):
        prep = pipeline.prepare_voiceprints(archive_dir=archive_dir, feed=feed_slug)
        if isinstance(prep, dict):
            if prep.get("ran_bootstrap") or prep.get("ran_inspect_unknown"):
                print(
                    f"[✓] Pre-transcription speaker prep ({feed_slug}): "
                    f"+{prep.get('voiceprints_added', 0)} voiceprint(s), "
                    f"{prep.get('unknowns_resolved', 0)}/{prep.get('unknowns_inspected', 0)} unknown track(s) resolved."
                )
            elif prep.get("already_ready"):
                print(f"[✓] Pre-transcription speaker voiceprints already up to date for '{feed_slug}'.")

    completed = 0
    excluded = 0
    failed = 0
    show_progress = not getattr(args, "no_progress", False)

    from concurrent.futures import ThreadPoolExecutor

    prefetch_executor = ThreadPoolExecutor(max_workers=1) if len(to_process) > 1 else None
    next_prefetch_future = None

    batch_start = time.time()
    try:
        for idx, f in enumerate(to_process, 1):
            print(f"\n[{idx}/{len(to_process)}] Processing: {f.name}")
            current_prefetched = None
            if next_prefetch_future is not None:
                try:
                    current_prefetched = next_prefetch_future.result()
                except Exception as pre_err:
                    logger.debug(f"CPU prefetch fallback for {f.name}: {pre_err}")
                next_prefetch_future = None

            next_file = to_process[idx] if idx < len(to_process) else None

            def _trigger_next_prefetch(nf=next_file):
                nonlocal next_prefetch_future
                if (
                    prefetch_executor is not None
                    and nf is not None
                    and next_prefetch_future is None
                    and hasattr(pipeline, "prefetch_file")
                ):
                    next_prefetch_future = prefetch_executor.submit(
                        pipeline.prefetch_file,
                        nf,
                        args.max_duration,
                    )

            try:
                effective_retry_errors = getattr(args, "retry_errors", False) or force_run
                if len(to_process) > 1:
                    result = pipeline.process_file(
                        audio_path=f,
                        max_duration_sec=args.max_duration,
                        retry_errors=effective_retry_errors,
                        force=force_run,
                        show_progress=show_progress,
                        prefetched=current_prefetched,
                        on_gpu_asr_start=_trigger_next_prefetch,
                    )
                else:
                    result = pipeline.process_file(
                        audio_path=f,
                        max_duration_sec=args.max_duration,
                        retry_errors=effective_retry_errors,
                        force=force_run,
                        show_progress=show_progress,
                    )
                if result.get("status") == "skipped":
                    print(f"    [-] Skipped by pre-flight check: {result.get('reason')}")
                    _trigger_next_prefetch()
                elif result.get("status") == "excluded":
                    excluded += 1
                    print(f"    [-] Excluded from transcripts DB ({result.get('reason')}): {result['episode_id']}")
                    _trigger_next_prefetch()
                else:
                    completed += 1
                    print(f"    [✓] Finished in {result['elapsed_sec']}s: {result['episode_id']} ({result['turns_count']} turns)")
            except KeyboardInterrupt:
                print("\n\n[!] Transcription cancelled by user (Ctrl+C). Pipeline stopped safely.")
                print("[i] No partial data was committed. Re-running will cleanly resume or re-transcribe.")
                sys.exit(130)
            except Exception as e:
                failed += 1
                logger.error(f"    [!] Error transcribing {f.name}: {e}")
                _trigger_next_prefetch()

            if show_progress and len(to_process) > 1:
                print(f"    {_format_batch_progress(idx, len(to_process), time.time() - batch_start)}")
    finally:
        if prefetch_executor is not None:
            prefetch_executor.shutdown(wait=False, cancel_futures=True)

    print("\n" + "=" * 75)
    print(f"[✓] Batch transcription complete: {completed} successful, {excluded} excluded, {failed} failed.")
    print("=" * 75)

    if completed > 0 or excluded > 0:
        try:
            from deeper_dhamma.export_web import export_static_site
            print("\n[*] Updating static distribution...")
            if feed_slug == DEFAULT_FEED:
                export_static_site(DIST_DIR)
            else:
                site_code = str(feed_cfg["url_code"])
                site_cfg = get_site_config(site_code)
                export_static_site(output_dir=site_cfg["dist_dir"], site=site_code)
            print("[✓] Static web distribution updated.")
        except Exception as e:
            logger.debug(f"Could not auto-update static distribution: {e}")


def cmd_search(args):
    """Runs instant full-text search across transcripts with tiered query expansion."""
    db = TranscriptDatabase(args.db)
    exact = getattr(args, "exact", False)
    raw_feed = getattr(args, "feed", None)
    feed_filter = raw_feed if isinstance(raw_feed, str) and raw_feed.strip() else None
    if feed_filter:
        results, meta = db.search_fts(args.query, limit=args.limit, return_meta=True, exact=exact, archive=feed_filter)
    else:
        results, meta = db.search_fts(args.query, limit=args.limit, return_meta=True, exact=exact)
    if not results:
        print(f"\n[*] Searching transcripts for: \"{args.query}\" ...\n")
        print("[-] No matching speech segments found.")
        if exact:
            print(f"    (Strict exact mode enabled: No literal occurrences of \"{args.query}\" exist in transcribed talks)\n")
        else:
            suggestions = db.suggest_terms(args.query)
            if suggestions:
                print(f"    Did you mean: {', '.join(suggestions)}?\n")
        return

    tier = meta.get("tier", "exact")
    if meta.get("corrected"):
        print(f"\n[*] Searching transcripts for: \"{args.query}\" ...")
        print(f"[!] Typo detected: Showing matches for \"{meta['effective_query']}\" (auto-corrected)")
        print(f"    (To search strictly for \"{args.query}\", use: python main.py search \"{args.query}\" --exact)\n")
    elif tier == "proximity":
        print(f"\n[*] Searching transcripts for: \"{args.query}\" ...")
        print(f"[+] Proximity match: Found segments with words in close proximity\n")
    elif tier == "prefix":
        print(f"\n[*] Searching transcripts for: \"{args.query}\" ...")
        print(f"[+] Prefix match: Found segments with matching word stems\n")
    else:
        print(f"\n[*] Searching transcripts for: \"{args.query}\" ...\n")

    print(f"[+] Found {len(results)} matching speech segments:\n")
    for i, r in enumerate(results, start=1):
        start_m = int(r['start_sec'] // 60)
        start_s = int(r['start_sec'] % 60)
        print(f"[{i}] {r['title']} ({r['date']}) - {r['teacher']} @ {start_m:02d}:{start_s:02d}")
        print(f"    ... {r['snippet_text']} ...")
        print()


def cmd_export(args):
    """Exports transcripts to Markdown, WebVTT, or JSON on demand."""
    db = TranscriptDatabase(args.db)

    # List mode
    if args.list:
        episodes = db.list_episodes(year=args.year)
        print(f"\n[*] Total episodes in database: {len(episodes)}")
        for ep in episodes:
            mins = int(ep['duration_sec'] // 60)
            ver = max(1, int(ep.get('transcript_version') or 1))
            print(f"  [{ep['date']}] {ep['id']} (v{ver}, {mins}m) - {ep['primary_display']}")
        return

    # Single episode export
    if args.id:
        ep = db.get_episode(args.id)
        if not ep:
            print(f"[!] Episode '{args.id}' not found in database.")
            sys.exit(1)

        if args.format == "md":
            content = db.generate_markdown(args.id)
            ext = ".md"
        elif args.format == "vtt":
            content = db.generate_webvtt(args.id)
            ext = ".vtt"
        elif args.format == "json":
            content = json.dumps(db.generate_json(args.id), indent=2, ensure_ascii=False)
            ext = ".json"

        if args.output_dir:
            out_dir = Path(args.output_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            out_file = out_dir / format_export_filename(ep["id"], ep.get("transcript_version"), ext)
            out_file.write_text(content, encoding="utf-8")
            print(f"[✓] Exported {ep['id']} -> {out_file}")
        else:
            print(content)
        return

    # Batch export
    if args.all or args.year:
        if not args.output_dir:
            print("[!] Please specify --output-dir when batch exporting.")
            sys.exit(1)

        out_dir = Path(args.output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        episodes = db.list_episodes(year=args.year)
        print(f"[*] Exporting {len(episodes)} episode(s) to '{out_dir}' as {args.format.upper()}...")

        for ep in episodes:
            ep_id = ep["id"]
            if args.format == "md":
                content = db.generate_markdown(ep_id)
                ext = ".md"
            elif args.format == "vtt":
                content = db.generate_webvtt(ep_id)
                ext = ".vtt"
            elif args.format == "json":
                content = json.dumps(db.generate_json(ep_id), indent=2, ensure_ascii=False)
                ext = ".json"

            out_file = out_dir / format_export_filename(ep_id, ep.get("transcript_version"), ext)
            out_file.write_text(content, encoding="utf-8")

        print(f"[✓] Batch export complete: {len(episodes)} files written to {out_dir}")
        return

    print("[-] Please specify --id, --year, --all, or --list.\n")
    if hasattr(args, "subparser"):
        args.subparser.print_help()


def cmd_curate(args):
    """Curate, inspect, and approve gold-standard reference transcripts."""
    from deeper_dhamma.curation import curate_audio_talk, approve_curated_candidate, list_curated_references

    if args.list:
        refs = list_curated_references()
        print("\n" + "=" * 75)
        print("BSWA Deeper Dhamma: Gold Standard References Gallery")
        print("=" * 75)
        print(f"\n[✓] Verified Gold Standards ({len(refs['verified'])}):")
        for v in refs["verified"]:
            rev_flag = "[Review Available]" if v["has_review"] else ""
            print(f"  - {v['file']:<55} ({v['size_bytes']:,} bytes) {rev_flag}")

        print(f"\n[?] Pending Candidates Awaiting Review ({len(refs['candidates'])}):")
        if not refs["candidates"]:
            print("  - None (All reference transcripts verified)")
        else:
            for c in refs["candidates"]:
                print(f"  - {c['file']:<55} ({c['size_bytes']:,} bytes)")
                print(f"    -> Approve with: python main.py curate --approve {c['slug']}")
        print()
        return

    if args.approve:
        approve_curated_candidate(args.approve)
        return

    if args.file:
        target = Path(args.file)
        if not target.exists():
            print(f"[-] Target audio file not found: {args.file}")
            sys.exit(1)
        curate_audio_talk(
            audio_path=target,
            max_duration_sec=args.duration,
            device=args.device,
            self_correct=not args.no_self_correct,
            auto_approve=args.auto_approve,
        )
        return

    print("[-] Please specify an audio file, --approve <slug>, or --list.\n")
    if hasattr(args, "subparser"):
        args.subparser.print_help()


def cmd_lexicon(args):
    """Inspect or search terms in the Buddhism Lexicon Database."""
    from deeper_dhamma.lexicon import BuddhismLexiconDatabase
    db = BuddhismLexiconDatabase()

    if args.sources:
        docs = db.list_source_documents()
        print("\n" + "=" * 80)
        print("Buddhism Lexicon: Embedded Offline Source Documents")
        print("=" * 80)
        for doc in docs:
            ratio = (1.0 - (doc['compressed_bytes'] / doc['uncompressed_bytes'])) * 100 if doc['uncompressed_bytes'] else 0
            print(f"\n[+] Title:      {doc['title']}")
            print(f"    Author:     {doc['author']} ({doc['publisher']})")
            print(f"    Source URL: {doc['url']}")
            print(f"    Retrieved:  {doc['retrieved_date']} (Format: {doc['content_format']})")
            print(f"    Storage:    {doc['compressed_bytes']:,} bytes compressed (raw: {doc['uncompressed_bytes']:,} bytes, {ratio:.1f}% space saved)")
            print(f"    SHA-256:    {doc['sha256']}")
        print("\n[i] View full decompressed text with: python main.py lexicon --source-content <url_or_title>\n")
        return

    if args.source_content:
        doc = db.get_source_document(args.source_content)
        if not doc:
            print(f"[-] No source document found matching '{args.source_content}'.")
            return
        print("\n" + "=" * 80)
        print(f"Source Document: {doc['title']} ({doc['author']})")
        print(f"URL: {doc['url']}")
        print("=" * 80)
        print(doc["content"][:3000])
        if len(doc["content"]) > 3000:
            print(f"\n... [truncated {len(doc['content']) - 3000} characters] ...")
        print()
        return

    if args.lookup:
        term = db.lookup_term(args.lookup)
        if not term:
            print(f"[-] Term '{args.lookup}' not found in lexicon.")
            return
        print(f"\n[*] Lexicon Entry: {term['pali_plain']} ({term['pali_diacritic']})")
        print(f"    Category:     {term['category']}")
        print(f"    Bodhi:        {term['translation_bodhi']}")
        print(f"    Sujato:       {term['translation_sujato']}")
        print(f"    Brahm:        {term['translation_brahm']}")
        print(f"    Brahmali:     {term['translation_brahmali']}")
        print(f"    Description:  {term['english_description']}")
        print(f"    Keywords:     {term['context_keywords']}")
        print(f"    Source URL:   {term['source_url']}")
        print(f"    Source Ref:   {term['source']}\n")
    elif args.search:
        results = db.search_context(args.search, limit=args.limit)
        print(f"\n[*] Context search for \"{args.search}\" ({len(results)} matches):\n")
        for r in results:
            gloss = r.get("translation_brahm") or r.get("translation_sujato") or r.get("translation_bodhi") or r.get("translation_brahmali") or r.get("english_description") or ""
            print(f"  - {r['pali_plain']:<20} ({r['pali_diacritic']}): {gloss[:80]}")
        print()
    else:
        print("[-] Please specify --lookup <term>, --search <query>, --sources, or --source-content <query>.\n")
        if hasattr(args, "subparser"):
            args.subparser.print_help()




def cmd_benchmark(args):
    """Runs gold-standard benchmark evaluations."""
    from deeper_dhamma.benchmark import run_benchmarks
    from deeper_dhamma.prompt_policy import PromptSteeringPolicy
    from deeper_dhamma.span_refine import SpanRefinementPolicy

    raw_prompt_mode = getattr(args, "prompt_mode", "persistent")
    prompt_mode = raw_prompt_mode if isinstance(raw_prompt_mode, str) else "persistent"
    prompt_policy = PromptSteeringPolicy(
        mode=prompt_mode,
        enrich_from_title=(prompt_mode == "persistent"),
    )
    span_refinement_policy = SpanRefinementPolicy(
        enabled=(getattr(args, "refine_spans", False) is True),
    )
    run_benchmarks(
        duration_sec=args.duration,
        device=args.device,
        model_size=getattr(args, "model_size", "turbo"),
        batch_size=getattr(args, "batch_size", 1),
        prompt_policy=prompt_policy,
        span_refinement_policy=span_refinement_policy,
    )


def cmd_test(args):
    """Runs end-to-end sanity verification test."""
    from deeper_dhamma.pipeline import TranscriptionPipeline

    print("=" * 75)
    print("BSWA Deeper Dhamma: End-to-End Test")
    print("=" * 75)

    sample_file = Path(args.file) if args.file else None
    if not sample_file or not sample_file.exists():
        available = discover_audio_files(ARCHIVE_DIR)
        if not available:
            print(f"[-] No audio files found in {ARCHIVE_DIR}.")
            sys.exit(1)
        sample_file = available[0]

    print(f"[*] Target audio file: {sample_file.name}")
    from deeper_dhamma.prompt_policy import PromptSteeringPolicy
    from deeper_dhamma.span_refine import SpanRefinementPolicy

    raw_prompt_mode = getattr(args, "prompt_mode", "persistent")
    prompt_mode = raw_prompt_mode if isinstance(raw_prompt_mode, str) else "persistent"
    prompt_policy = PromptSteeringPolicy(
        mode=prompt_mode,
        enrich_from_title=(prompt_mode == "persistent"),
    )
    span_refinement_policy = SpanRefinementPolicy(
        enabled=(getattr(args, "refine_spans", False) is True),
    )
    pipeline_kwargs: Dict[str, Any] = {
        "device": args.device,
        "model_size": getattr(args, "model_size", "turbo"),
        "batch_size": getattr(args, "batch_size", 1),
        "check_updates": getattr(args, "check_updates", False),
        "prompt_policy": prompt_policy,
        "span_refinement_policy": span_refinement_policy,
    }
    if feed_slug != DEFAULT_FEED:
        pipeline_kwargs["feed"] = feed_slug
        pipeline_kwargs["catalog_path"] = catalog_path
    pipeline = TranscriptionPipeline(**pipeline_kwargs)

    if hasattr(pipeline, "prepare_voiceprints"):
        prep = pipeline.prepare_voiceprints(archive_dir=archive_dir, feed=feed_slug)
        if isinstance(prep, dict):
            if prep.get("ran_bootstrap") or prep.get("ran_inspect_unknown"):
                print(
                    f"[✓] Pre-transcription speaker prep ({feed_slug}): "
                    f"+{prep.get('voiceprints_added', 0)} voiceprint(s), "
                    f"{prep.get('unknowns_resolved', 0)}/{prep.get('unknowns_inspected', 0)} unknown track(s) resolved."
                )
            elif prep.get("already_ready"):
                print(f"[✓] Pre-transcription speaker voiceprints already up to date for '{feed_slug}'.")

    result = pipeline.process_file(
        audio_path=sample_file,
        max_duration_sec=args.duration,
    )

    print("\n" + "=" * 75)
    print("Pipeline Execution Summary:")
    print("=" * 75)
    print(f" - Duration Processed: {result['duration_sec']}s in {result['elapsed_sec']}s")
    print(f" - Primary Teacher:    {result['primary_teacher']} (Era: {result['era']})")
    print(f" - Speaker Turns:      {result['turns_count']}")
    print(f" - Canonical Database: {result['db_path']}")

    db = pipeline.db
    md = db.generate_markdown(result["episode_id"])
    vtt = db.generate_webvtt(result["episode_id"])
    json_data = db.generate_json(result["episode_id"])

    print(f"[✓] Markdown Generated: {len(md)} characters")
    print(f"[✓] WebVTT Generated:   {len(vtt)} characters")
    print(f"[✓] JSON Generated:     {len(json_data['segments'])} segments")
    print("\n[✓] End-to-end test passed successfully!")


def cmd_status(args):
    """Displays transcription progress and available archive audio statistics."""
    from deeper_dhamma.status import (
        collect_status,
        print_summary,
        print_year_breakdown,
        print_teacher_breakdown,
        print_pending_files,
        print_completed_episodes,
        print_errors,
    )

    raw_feed = getattr(args, "feed", None)
    feed_slug = raw_feed if isinstance(raw_feed, str) and raw_feed.strip() else None
    data = collect_status(year_filter=args.year, feed=feed_slug) if feed_slug else collect_status(year_filter=args.year)

    if args.json:
        def json_default(obj):
            if isinstance(obj, Path):
                return str(obj)
            if isinstance(obj, set):
                return list(obj)
            return str(obj)
        print(json.dumps(data, indent=2, default=json_default, ensure_ascii=False))
        return

    lim = args.limit or 25

    # Specific sub-reports requested
    if getattr(args, "errors", False):
        print_errors(data, limit=lim)
        return

    if args.pending:
        print_pending_files(data, limit=lim)
        return

    if args.completed:
        print_completed_episodes(data, limit=lim)
        return

    if args.years:
        print_year_breakdown(data)
        return

    if args.teachers:
        print_teacher_breakdown(data, limit=args.limit)
        return

    if args.summary:
        print_summary(data)
        return

    # Default view for --all or if a filter (--year) was provided
    print_summary(data)
    print_year_breakdown(data)
    print_teacher_breakdown(data, limit=args.limit)


def cmd_audit(args):
    """Executes audio archive inspection, scrubbing, and reporting."""
    import time
    from deeper_dhamma.audit import (
        _is_archive_metadata_file,
        audit_database_transcripts,
        clean_archive,
        print_audit_report,
        scan_archive,
        sync_audit_results_to_db,
    )
    from deeper_dhamma.config import ARCHIVE_DIR

    raw_feed = getattr(args, "feed", DEFAULT_FEED)
    feed_slug = raw_feed if isinstance(raw_feed, str) and raw_feed.strip() else DEFAULT_FEED
    t0 = time.time()
    archive_dir = Path(args.target_dir) if getattr(args, "target_dir", None) else Path(get_feed_config(feed_slug)["archive_dir"])

    all_files = [
        f for f in archive_dir.rglob("*") if not _is_archive_metadata_file(f, archive_dir)
    ]
    all_files_count = len(all_files)
    issues = scan_archive(
        archive_dir=archive_dir,
        workers=args.workers,
        deep_probe=not args.quick,
        progress=True,
        verify_decode=getattr(args, "verify_decode", False),
    )
    checked_identifiers: List[str] = [
        f.stem for f in all_files if f.is_file() and f.suffix.lower() in (".mp3", ".m4a")
    ]
    checked_db_ids: List[str] = []
    if getattr(args, "check_db", False):
        db_issues, db_checked = audit_database_transcripts(archive_dir=archive_dir)
        issues.extend(db_issues)
        checked_db_ids.extend(db_checked)

    elapsed = time.time() - t0

    print_audit_report(issues, total_scanned=all_files_count, elapsed_sec=elapsed)

    if getattr(args, "sync_db", False):
        checked_decode_ids = checked_identifiers if getattr(args, "verify_decode", False) else []
        sync_stats = sync_audit_results_to_db(
            issues,
            checked_identifiers=checked_identifiers,
            checked_decode_ids=checked_decode_ids,
            checked_db_ids=checked_db_ids,
        )
        print(
            f"[*] Pipeline Error DB synced: {sync_stats['recorded']} recorded, "
            f"{sync_stats['cleared']} cleared."
        )

    # Save JSON report if requested or default
    report_path = Path(args.report) if getattr(args, "report", None) else (archive_dir / "logs" / "archive_audit_report.json")
    try:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        with open(report_path, "w", encoding="utf-8") as f:
            json.dump(issues, f, indent=2)
        print(f"\n[+] Audit JSON report saved to: {report_path}")
    except Exception as e:
        logger.debug(f"Could not save JSON audit report: {e}")

    # Perform cleaning if requested
    if args.clean or args.fix_extensions:
        dry_run = args.dry_run
        mode_str = "DRY-RUN (Simulating)" if dry_run else "EXECUTING"
        print(f"\n[*] {mode_str} Archive Scrubbing / Cleaning...")
        counts = clean_archive(
            issues=issues,
            dry_run=dry_run,
            delete_ghosts=args.clean,
            fix_extensions=args.fix_extensions,
            log=logger,
        )
        print(f"[✓] Scrubbing finished: {counts['deleted_ghosts']} ghost(s) deleted, {counts['deleted_fragments']} fragment(s) deleted, {counts['renamed_extensions']} extension(s) fixed.")
        if dry_run and (counts['deleted_ghosts'] + counts['deleted_fragments'] + counts['renamed_extensions'] > 0):
            print("[i] To apply changes permanently, run again without --dry-run: python main.py audit --clean")


def cmd_postprocess(args):
    """Re-runs non-destructive ASR post-processing across stored database transcripts."""
    if not getattr(args, "run", False):
        if hasattr(args, "subparser"):
            args.subparser.print_help()
        return

    import sys
    import time
    from deeper_dhamma.postprocess import TranscriptPostProcessor
    from deeper_dhamma.status import make_progress_bar

    db = TranscriptDatabase(db_path=getattr(args, "db", TRANSCRIPTS_DB_PATH))
    processor = TranscriptPostProcessor()
    dry_run = getattr(args, "dry_run", False)
    ep_ids = getattr(args, "id", None)
    year = getattr(args, "year", None)

    mode_str = "DRY RUN (Preview only)" if dry_run else "LIVE UPDATE"
    print("=" * 75)
    print(f"BSWA Deeper Dhamma: Non-Destructive ASR Post-Processing ({mode_str})")
    print("=" * 75)

    t0 = time.perf_counter()
    is_tty = bool(sys.stdout.isatty())
    progress_state = {"last_emit": 0.0, "last_bucket": -1}

    def _format_eta(seconds: float) -> str:
        secs = max(0, int(round(seconds)))
        mins, rem = divmod(secs, 60)
        return f"{mins}m {rem:02d}s" if mins > 0 else f"{rem}s"

    def _on_progress(scanned: int, total: int, ep_id: str, updated: int) -> None:
        if total <= 0:
            return
        now = time.monotonic()
        elapsed_so_far = time.perf_counter() - t0
        if scanned > 0 and elapsed_so_far > 0.2 and scanned < total:
            rate = scanned / elapsed_so_far
            eta_str = _format_eta((total - scanned) / rate) if rate > 0 else "--"
        elif scanned >= total:
            eta_str = "0s"
        else:
            eta_str = "--"

        bar = make_progress_bar(scanned, total, width=20)
        line = f"[*] {bar} | {scanned:,}/{total:,} | updated: {updated:,} | ETA: {eta_str} | {ep_id}"

        if is_tty:
            if scanned != 1 and scanned < total and (now - progress_state["last_emit"]) < 0.08:
                return
            progress_state["last_emit"] = now
            sys.stdout.write(f"\r{line:<96}")
            if scanned >= total:
                sys.stdout.write("\n")
            sys.stdout.flush()
        else:
            bucket = int((scanned * 10) // total)
            if scanned >= total or bucket > progress_state["last_bucket"]:
                progress_state["last_bucket"] = bucket
                print(line, flush=True)

    summary = db.reprocess_episodes(
        postprocessor=processor,
        episode_ids=ep_ids,
        year=year,
        dry_run=dry_run,
        progress_callback=_on_progress,
    )
    elapsed = time.perf_counter() - t0

    print(f"[*] Episodes scanned:         {summary['episodes_scanned']:,}")
    print(f"[*] Episodes updated:         {summary['episodes_updated']:,}")
    print(f"[*] Segments modified:        {summary['segments_modified']:,}")
    print(f"[*] Total rule applications:  {summary['total_rule_applications']:,}")
    print(f"[*] Elapsed CPU time:         {elapsed:.2f}s")

    for item in summary["details"][:20]:
        print(f"\n  - {item['episode_id']}: {item['title']} ({item['segments_modified']} turn(s) updated)")
        for ch in item["changelog"][:8]:
            print(f"      [{ch.get('category', 'rule')}] '{ch['original']}' -> '{ch['replacement']}' ({ch.get('count', 1)}x)")

    if len(summary["details"]) > 20:
        print(f"\n  ... and {len(summary['details']) - 20} more updated episode(s).")
    print("=" * 75)


class _BaseBatchProgressReporter:
    """Shared TTY/non-TTY live progress bar emitter for batch CLI passes."""

    def __init__(self, file=None):
        self.file = file or sys.stdout
        self.is_tty = bool(hasattr(self.file, "isatty") and self.file.isatty())
        self.work_start = None
        self.last_emit = 0.0
        self.last_bucket = -1
        self.active_tty_line = False

    def interrupt(self):
        if self.active_tty_line:
            self.file.write("\n")
            self.file.flush()
            self.active_tty_line = False

    def _emit_line(self, line: str, cols: int, stage: str, episodes_done: int, total: int):
        now_mono = time.monotonic()
        is_complete = (stage == "episode_done" and episodes_done >= total)
        if self.is_tty:
            is_first = (episodes_done == 1 and stage == "episode_done") or (stage == "episode_start" and episodes_done == 0)
            if not is_complete and not is_first and (now_mono - self.last_emit) < 0.08:
                return
            self.last_emit = now_mono
            rendered = line[: max(20, cols - 1)].ljust(max(20, cols - 1))
            self.file.write(f"\r{rendered}")
            self.active_tty_line = True
            if is_complete:
                self.file.write("\n")
                self.active_tty_line = False
            self.file.flush()
        else:
            if stage != "episode_done":
                return
            bucket = episodes_done if total <= 20 else int((episodes_done * 10) // total)
            if is_complete or bucket > self.last_bucket:
                self.last_bucket = bucket
                self.file.write(line + "\n")
                self.file.flush()


class _RefineProgressReporter(_BaseBatchProgressReporter):
    """Renders live TTY and non-TTY progress updates for `main.py refine --run`."""

    def __call__(self, event):
        stage = event.get("stage")
        total = int(event.get("episodes_total") or 0)
        if stage == "init":
            if total == 0:
                self.file.write(
                    "[i] No pending episodes to refine (all matching talks already stamped; use --force to re-run).\n"
                )
            else:
                self.file.write(
                    f"[*] Queued episodes: {total:,} (already-refined episodes skipped automatically)\n"
                )
            self.file.flush()
            return

        if total <= 0:
            return

        now = time.perf_counter()
        if self.work_start is None:
            self.work_start = now

        episodes_done = int(event.get("episodes_done") or 0)
        ep_win_done = int(event.get("ep_win_done") or 0)
        ep_win_total = int(event.get("ep_win_total") or 0)
        ep_id = event.get("episode_id") or ""
        dry_run = bool(event.get("dry_run", False))

        frac_ep = float(episodes_done)
        if stage != "episode_done" and ep_win_total > 0:
            frac_ep += min(1.0, max(0.0, ep_win_done / ep_win_total))
        frac_ep = min(float(total), max(0.0, frac_ep))
        pct = (frac_ep / total) * 100.0
        elapsed = max(0.0, now - self.work_start)

        if episodes_done >= total and stage == "episode_done":
            eta_str = "00:00"
        elif frac_ep <= 0.05 or elapsed < 0.5:
            eta_str = "--:--"
        else:
            eta_str = _fmt_hms((elapsed / frac_ep) * max(0.0, total - frac_ep))

        cols = shutil.get_terminal_size((100, 24)).columns
        bar_w = 20 if cols >= 105 else 12
        filled = int(round((pct / 100.0) * bar_w))
        bar = "=" * filled + "." * (bar_w - filled)

        if dry_run:
            win_flagged = int(event.get("total_windows_flagged") or 0)
            line = (
                f"[*] [{bar}] {pct:5.1f}% | Ep {episodes_done:,}/{total:,} | "
                f"flagged: {win_flagged:,} win | ETA: {eta_str} | {ep_id}"
            )
        else:
            ep_cur = episodes_done if stage == "episode_done" else min(total, episodes_done + 1)
            upd = int(event.get("episodes_updated") or 0)
            repl = int(event.get("total_windows_replaced") or 0)
            if cols >= 105:
                line = (
                    f"[*] [{bar}] {pct:5.1f}% | Ep {ep_cur:,}/{total:,} (w {ep_win_done}/{ep_win_total}) | "
                    f"upd: {upd:,} | repl: {repl:,} | ETA: {eta_str} | {ep_id}"
                )
            else:
                line = f"[*] [{bar}] {pct:4.1f}% | {ep_cur}/{total} ({ep_win_done}/{ep_win_total}) | ETA {eta_str} | {ep_id}"

        self._emit_line(line, cols, stage, episodes_done, total)


class _DiarizeProgressReporter(_BaseBatchProgressReporter):
    """Renders live TTY and non-TTY progress updates for `main.py diarize --run`."""

    def __call__(self, event):
        stage = event.get("stage")
        total = int(event.get("episodes_total") or 0)
        if stage == "init":
            if total == 0:
                self.file.write(
                    "[i] No pending diarization gaps found (already-checked episodes skipped automatically).\n"
                )
            else:
                self.file.write(
                    f"[*] Queued episodes: {total:,} (already-diarized episodes skipped automatically)\n"
                )
            self.file.flush()
            return

        if total <= 0:
            return

        now = time.perf_counter()
        if self.work_start is None:
            self.work_start = now

        episodes_done = int(event.get("episodes_done") or 0)
        ep_id = event.get("episode_id") or ""
        pct = min(100.0, max(0.0, (episodes_done / total) * 100.0))
        elapsed = max(0.0, now - self.work_start)
        if episodes_done >= total and stage == "episode_done":
            eta_str = "00:00"
        elif episodes_done == 0 or elapsed < 0.5:
            eta_str = "--:--"
        else:
            eta_str = _fmt_hms((elapsed / episodes_done) * max(0.0, total - episodes_done))

        cols = shutil.get_terminal_size((100, 24)).columns
        bar_w = 20 if cols >= 105 else 12
        filled = int(round((pct / 100.0) * bar_w))
        bar = "=" * filled + "." * (bar_w - filled)
        ep_cur = episodes_done if stage == "episode_done" else min(total, episodes_done + 1)
        upd = int(event.get("episodes_updated") or 0)
        turns = int(event.get("turns_resolved") or 0)
        unk = int(event.get("enrolled_count") or 0)

        if cols >= 105:
            line = (
                f"[*] [{bar}] {pct:5.1f}% | Ep {ep_cur:,}/{total:,} | "
                f"upd: {upd:,} | turns: {turns:,} | +unk: {unk:,} | ETA: {eta_str} | {ep_id}"
            )
        else:
            line = f"[*] [{bar}] {pct:4.1f}% | {ep_cur}/{total} | +unk:{unk} | ETA {eta_str} | {ep_id}"

        self._emit_line(line, cols, stage, episodes_done, total)


def cmd_refine(args):
    """Surgically refines suspect Pāḷi/low-confidence spans in existing archive transcripts."""
    if not getattr(args, "run", False):
        if hasattr(args, "subparser"):
            args.subparser.print_help()
        return

    from deeper_dhamma.refine import refine_archive_episodes

    dry_run = getattr(args, "dry_run", False)
    mode_str = "DRY RUN (CPU Scan Only)" if dry_run else "LIVE GPU REFINEMENT"
    print("=" * 75)
    print(f"BSWA Deeper Dhamma: Surgical Suspect-Span Refinement ({mode_str})")
    print("=" * 75)

    reporter = _RefineProgressReporter()
    try:
        summary = refine_archive_episodes(
            transcripts_db_path=getattr(args, "db", TRANSCRIPTS_DB_PATH),
            archive_dir=getattr(args, "archive_dir", ARCHIVE_DIR),
            episode_ids=getattr(args, "id", None),
            year=getattr(args, "year", None),
            sutta_only=bool(getattr(args, "sutta_only", False)),
            residual_only=bool(getattr(args, "residual_only", False)),
            limit=getattr(args, "limit", None),
            dry_run=dry_run,
            force=bool(getattr(args, "force", False)),
            model_size=getattr(args, "model_size", "large-v3"),
            device=getattr(args, "device", "cuda:0"),
            event_callback=reporter,
        )
    except KeyboardInterrupt:
        reporter.interrupt()
        print("\n[!] Refinement cancelled by user (Ctrl+C). Stopped safely.")
        print("[i] Completed episodes are already saved and stamped; re-running the same command will resume automatically.")
        sys.exit(130)

    print(f"[*] Provenance tag:           {summary['target_version']}")
    print(f"[*] Episodes scanned:         {summary['episodes_scanned']:,}")
    print(f"[*] Episodes with suspects:   {summary['episodes_with_suspects']:,}")
    if not dry_run:
        print(f"[*] Episodes updated:         {summary['episodes_updated']:,}")
        print(f"[*] Missing audio skipped:    {summary['episodes_skipped_missing_audio']:,}")
    print(f"[*] Flagged windows:          {summary['total_windows_flagged']:,}")
    if not dry_run:
        print(f"[*] Windows replaced:         {summary['total_windows_replaced']:,}")
        rejected_n = summary.get("total_windows_rejected", 0)
        rej_map = summary.get("rejection_reasons") or {}
        if rejected_n > 0:
            breakdown = ", ".join(f"{k}: {v:,}" for k, v in sorted(rej_map.items(), key=lambda kv: (-kv[1], kv[0])))
            print(f"[*] Windows rejected:         {rejected_n:,} ({breakdown})")
        else:
            print(f"[*] Windows rejected:         {rejected_n:,}")
    print(
        f"[*] Flagged audio:            {summary['total_flagged_sec'] / 3600.0:.2f}h / "
        f"{summary['total_audio_sec'] / 3600.0:.2f}h ({summary['flagged_pct']:.2f}%)"
    )
    print(f"[*] Est. Pass 2 GPU time:     ~{summary['estimated_gpu_minutes']:.1f} min")
    print(f"[*] Elapsed wall time:        {summary['elapsed_sec']:.2f}s")

    for item in summary["details"][:15]:
        if dry_run:
            print(
                f"  - {item['episode_id']}: {item['flagged_windows']} window(s), "
                f"{item['flagged_sec']:.1f}s flagged | {item['title'][:65]}"
            )
        else:
            print(
                f"  - {item['episode_id']}: {item['windows_replaced']}/{item['flagged_windows']} window(s) "
                f"-> v{item['transcript_version']} | {item['title'][:65]}"
            )
    if len(summary["details"]) > 15:
        print(f"  ... and {len(summary['details']) - 15} more episode(s).")
    print("=" * 75)


def cmd_diarize(args):
    """Detects coarse-diarization gaps and runs finer speaker diarization."""
    run_flag = bool(getattr(args, "run", False))
    dry_run = bool(getattr(args, "dry_run", False))
    if not run_flag and not dry_run:
        if hasattr(args, "subparser"):
            args.subparser.print_help()
        return

    from deeper_dhamma.diarize_refine import run_finer_diarization

    effective_dry_run = dry_run or not run_flag
    mode_str = "DRY RUN (Read-Only Gap Scan)" if effective_dry_run else "LIVE FINER DIARIZATION"
    print("=" * 75)
    print(f"BSWA Deeper Dhamma: Finer Diarization Gap Detector ({mode_str})")
    print("=" * 75)

    reporter = None if effective_dry_run else _DiarizeProgressReporter()
    try:
        summary = run_finer_diarization(
            transcripts_db_path=getattr(args, "db", TRANSCRIPTS_DB_PATH),
            archive_dir=getattr(args, "archive_dir", ARCHIVE_DIR),
            episode_ids=getattr(args, "id", None),
            year=getattr(args, "year", None),
            limit=getattr(args, "limit", None),
            min_unregistered_sec=float(getattr(args, "min_unregistered_sec", 9.0)),
            stride_sec=float(getattr(args, "stride", 3.0)),
            device=getattr(args, "device", "cuda:0"),
            force=bool(getattr(args, "force", False)),
            dry_run=effective_dry_run,
            event_callback=reporter,
        )
    except KeyboardInterrupt:
        if reporter is not None:
            reporter.interrupt()
        print("\n[!] Diarization cancelled by user (Ctrl+C). Stopped safely.")
        print("[i] Completed episodes are already saved and stamped; re-running will resume automatically.")
        sys.exit(130)

    print(f"[*] Episodes scanned:         {summary['episodes_scanned']:,}")
    print(f"[*] Diarization gaps found:   {summary['episodes_flagged']:,}")
    print(f"[*] Stale-shares-only eps:    {summary['shares_mismatch_only']:,}")
    if not effective_dry_run:
        print(f"[*] Episodes updated:         {summary['episodes_updated']:,}")
        print(f"[*] Turns resolved:           {summary['turns_resolved']:,}")
        print(f"[*] New unknown_<N> enrolled: {len(summary['enrolled_unknowns'])} {summary['enrolled_unknowns'][:10]}")
        print(f"[*] Matched existing:         {len(summary['matched_speakers'])} {summary['matched_speakers'][:10]}")
        if summary["missing_audio"]:
            print(f"[*] Missing audio skipped:    {len(summary['missing_audio'])}")
    elif summary["candidates"]:
        print("\nTop flagged episodes:")
        for ep in summary["candidates"][:15]:
            print(
                f"  - {ep['id']} | {ep['date']} | unreg={ep['unreg_turns']} turn(s), "
                f"{ep['unreg_sec']:.1f}s | {ep['title'][:55]}"
            )
    print(f"[*] Elapsed:                  {summary['elapsed_sec']:.2f}s")
    print("=" * 75)


def cmd_diff(args):
    """Compares site_data snapshots or live transcripts for progress and regressions."""
    has_list = getattr(args, "list", False) is True
    has_run = getattr(args, "run", False) is True
    if not has_list and not has_run:
        if hasattr(args, "subparser"):
            args.subparser.print_help()
        return

    from deeper_dhamma.diff_audit import (
        compare_corpora,
        format_diff_report,
        list_archived_snapshots,
    )

    site_data_dir = Path(getattr(args, "site_data_dir", SITE_DATA_ARCHIVE_DIR))

    if has_list:
        snaps = list_archived_snapshots(site_data_dir)
        print("=" * 78)
        print(f"Archived site_data Snapshots ({site_data_dir})")
        print("=" * 78)
        if not snaps:
            print("  (No archived snapshots found)")
        else:
            for idx, s in enumerate(snaps, 1):
                sha = (s.get("corpus_sha256") or "")[:12] or "-"
                ep_n = s.get("transcribed_episodes") or s.get("episodes") or "?"
                seg_n = s.get("segments") or "?"
                print(
                    f"  [{idx}] {s['name']:28s} | v{s['version']} | {s['archived_at'][:19]}Z | "
                    f"{ep_n} talks / {seg_n} segs | sha={sha}"
                )
        print("=" * 78)
        if not has_run:
            return

    target_ids = None
    raw_ids = getattr(args, "id", None)
    if raw_ids:
        target_ids = []
        id_list = raw_ids if isinstance(raw_ids, list) else [raw_ids]
        for item in id_list:
            for piece in str(item).replace(",", " ").split():
                if piece.strip():
                    target_ids.append(piece.strip())

    report = compare_corpora(
        base_spec=getattr(args, "base", "latest"),
        target_spec=getattr(args, "target", "live"),
        site_data_dir=site_data_dir,
        live_db_path=Path(getattr(args, "db", TRANSCRIPTS_DB_PATH)),
        episode_ids=target_ids,
        check_words=bool(getattr(args, "check_words", False)),
        max_examples=int(getattr(args, "max_examples", 10)),
    )
    print(format_diff_report(report, max_examples=int(getattr(args, "max_examples", 10))))

    json_out = getattr(args, "json", None)
    if json_out:
        out_path = Path(json_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"[+] Wrote JSON diff report to {out_path}")


def cmd_serve(args):
    """Launches the in-browser static web application (redirects to web preview)."""
    if not getattr(args, "run", False):
        if hasattr(args, "subparser"):
            args.subparser.print_help()
        return
    print("\n[i] Deeper Dhamma UI is 100% web-only and runs fully in the browser via SQLite WASM.")
    print("[i] Python is used solely for localized transcription and website buildout.")
    print("[i] Launching static preview server...\n")
    from deeper_dhamma.export_web import run_web_preview
    run_web_preview(host=args.host, port=args.port, dist_dir=DIST_DIR)


def cmd_offline(args):
    """Builds, publishes, or locally runs the portable universal offline app bundle."""
    has_build = getattr(args, "build", False)
    has_deploy = getattr(args, "deploy", False)
    has_run = getattr(args, "run", False)

    if not any([has_build, has_deploy, has_run]):
        if hasattr(args, "subparser"):
            args.subparser.print_help()
        else:
            print("Specify an action: --build (-b), --deploy, or --run (-r).")
        return

    from deeper_dhamma.offline_bundle import (
        build_offline_bundle,
        deploy_offline_release,
        run_offline_bundle,
    )

    output_dir = Path(args.output_dir) if getattr(args, "output_dir", None) else DIST_OFFLINE_DIR
    dist_sites_dir = Path(args.dist_sites_dir) if getattr(args, "dist_sites_dir", None) else DIST_SITES_DIR

    if has_build:
        build_offline_bundle(
            dist_sites_dir=dist_sites_dir,
            output_dir=output_dir,
            skip_site_build=bool(getattr(args, "skip_site_build", False)),
        )

    if has_deploy:
        if not has_build and not (output_dir / "offline_manifest.json").is_file():
            build_offline_bundle(
                dist_sites_dir=dist_sites_dir,
                output_dir=output_dir,
                skip_site_build=bool(getattr(args, "skip_site_build", False)),
            )
        deploy_offline_release(output_dir=output_dir)

    if has_run:
        run_offline_bundle(
            output_dir=output_dir,
            port=int(getattr(args, "port", DEFAULT_WEB_PORT)),
            no_browser=bool(getattr(args, "no_browser", False)),
        )


def cmd_web(args):
    """Manages the static web application: compilation, bundling, local preview, and deployment."""
    has_build = getattr(args, "build", False)
    has_build_static = getattr(args, "build_static", False)
    has_run = getattr(args, "run", False)
    has_deploy = getattr(args, "deploy", False)
    site = getattr(args, "site", None)

    if not has_build and not has_build_static and not has_run and not has_deploy:
        if hasattr(args, "subparser"):
            args.subparser.print_help()
        return

    if site is None:
        out_dir = getattr(args, "output_dir", None) or DIST_DIR

        if has_build:
            from deeper_dhamma.export_web import export_static_site
            export_static_site(output_dir=out_dir)
        elif has_build_static:
            from deeper_dhamma.export_web import export_static_site
            export_static_site(output_dir=out_dir, static_only=True)
        elif has_deploy:
            from deeper_dhamma.export_web import export_static_site
            export_static_site(output_dir=out_dir)

        if has_deploy:
            from deeper_dhamma.export_web import deploy_to_github_pages
            deploy_to_github_pages(dist_dir=out_dir)

        if has_run:
            from deeper_dhamma.export_web import run_web_preview
            run_web_preview(
                host=args.host,
                port=args.port,
                dist_dir=out_dir,
                check_stale=not (has_build_static and not has_build),
            )
        return

    if site == "all":
        if has_deploy and getattr(args, "remote", None):
            print(
                "[-] Refusing '--site all --deploy --remote ...': each site uses a distinct "
                "configured remote (dd-pages, bp-pages, map-pages, portal-pages). Omit --remote or deploy individually."
            )
            sys.exit(2)

        root_dir = Path(args.output_dir) if getattr(args, "output_dir", None) else DIST_SITES_DIR
        offline_dir = (root_dir / "_offline") if getattr(args, "output_dir", None) else DIST_OFFLINE_DIR
        from deeper_dhamma.export_web import (
            deploy_to_github_pages,
            export_map_site,
            export_portal_site,
            export_static_site,
            run_multi_site_preview,
        )
        from deeper_dhamma.offline_bundle import build_offline_bundle, deploy_offline_release

        if has_build or (has_deploy and not has_build_static):
            export_static_site(output_dir=root_dir / "dd", site="dd")
            export_static_site(output_dir=root_dir / "bp", site="bp")
            export_map_site(output_dir=root_dir / "map")
            export_portal_site(
                output_dir=root_dir / "portal",
                dd_dir=root_dir / "dd",
                bp_dir=root_dir / "bp",
                map_dir=root_dir / "map",
            )
            build_offline_bundle(
                dist_sites_dir=root_dir,
                output_dir=offline_dir,
                skip_site_build=True,
            )
            export_portal_site(
                output_dir=root_dir / "portal",
                dd_dir=root_dir / "dd",
                bp_dir=root_dir / "bp",
                map_dir=root_dir / "map",
                offline_manifest_path=offline_dir / "offline_manifest.json",
            )
        elif has_build_static:
            export_static_site(output_dir=root_dir / "dd", static_only=True, site="dd")
            export_static_site(output_dir=root_dir / "bp", static_only=True, site="bp")
            export_map_site(output_dir=root_dir / "map", static_only=True)
            export_portal_site(
                output_dir=root_dir / "portal",
                dd_dir=root_dir / "dd",
                bp_dir=root_dir / "bp",
                map_dir=root_dir / "map",
            )
            build_offline_bundle(
                dist_sites_dir=root_dir,
                output_dir=offline_dir,
                skip_site_build=True,
            )
            export_portal_site(
                output_dir=root_dir / "portal",
                dd_dir=root_dir / "dd",
                bp_dir=root_dir / "bp",
                map_dir=root_dir / "map",
                offline_manifest_path=offline_dir / "offline_manifest.json",
            )

        if has_deploy:
            for sub_site in ("dd", "bp", "map"):
                sub_cfg = get_site_config(sub_site)
                sub_remote = str(sub_cfg.get("default_remote", "origin"))
                sub_branch = getattr(args, "branch", None) or str(sub_cfg.get("default_branch", "gh-pages"))
                deploy_to_github_pages(
                    dist_dir=root_dir / sub_site,
                    remote=sub_remote,
                    branch=sub_branch,
                    site=sub_site,
                )
            deploy_offline_release(output_dir=offline_dir)
            portal_cfg = get_site_config("portal")
            portal_remote = str(portal_cfg.get("default_remote", "origin"))
            portal_branch = getattr(args, "branch", None) or str(portal_cfg.get("default_branch", "gh-pages"))
            deploy_to_github_pages(
                dist_dir=root_dir / "portal",
                remote=portal_remote,
                branch=portal_branch,
                site="portal",
            )

        if has_run:
            run_multi_site_preview(
                host=args.host,
                port=args.port,
                dist_root=root_dir,
                check_stale=not (has_build_static and not has_build),
            )
        return

    site_cfg = get_site_config(site)
    out_dir = getattr(args, "output_dir", None) or site_cfg["dist_dir"]
    remote = getattr(args, "remote", None) or str(site_cfg.get("default_remote", "origin"))
    branch = getattr(args, "branch", None) or str(site_cfg.get("default_branch", "gh-pages"))

    if site == "portal":
        from deeper_dhamma.export_web import deploy_to_github_pages, export_portal_site, run_web_preview
        if has_build or has_build_static or has_deploy:
            export_portal_site(output_dir=out_dir)
        if has_deploy:
            deploy_to_github_pages(dist_dir=out_dir, remote=remote, branch=branch, site="portal")
        if has_run:
            run_web_preview(
                host=args.host,
                port=args.port,
                dist_dir=out_dir,
                check_stale=not (has_build_static and not has_build),
                site="portal",
            )
        return

    if site == "map":
        from deeper_dhamma.export_web import deploy_to_github_pages, export_map_site, run_web_preview
        if has_build or has_deploy:
            export_map_site(output_dir=out_dir)
        elif has_build_static:
            export_map_site(output_dir=out_dir, static_only=True)
        if has_deploy:
            deploy_to_github_pages(dist_dir=out_dir, remote=remote, branch=branch, site="map")
        if has_run:
            run_web_preview(
                host=args.host,
                port=args.port,
                dist_dir=out_dir,
                check_stale=not (has_build_static and not has_build),
                site="map",
            )
        return

    from deeper_dhamma.export_web import deploy_to_github_pages, export_static_site, run_web_preview
    if has_build:
        export_static_site(output_dir=out_dir, site=site)
    elif has_build_static:
        export_static_site(output_dir=out_dir, static_only=True, site=site)
    elif has_deploy:
        export_static_site(output_dir=out_dir, site=site)

    if has_deploy:
        deploy_to_github_pages(dist_dir=out_dir, remote=remote, branch=branch, site=site)

    if has_run:
        run_web_preview(
            host=args.host,
            port=args.port,
            dist_dir=out_dir,
            check_stale=not (has_build_static and not has_build),
            site=site,
        )


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]

    parser = argparse.ArgumentParser(
        description="BSWA Deeper Dhamma: Unified AI Audio Archiving, Transcription & Search Suite",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(dest="subcommand", help="Available subcommands")

    # 1. Sync
    p_sync = subparsers.add_parser("sync", help="Sync podcast feed and download talks")
    p_sync.add_argument(
        "--feed",
        choices=sorted(PODCAST_FEEDS.keys()),
        default=DEFAULT_FEED,
        help=f"Podcast feed to sync (default: {DEFAULT_FEED})",
    )
    p_sync.add_argument("--all", "-a", action="store_true", help="Sync entire audio archive")
    p_sync.add_argument("--limit", "-n", type=int, help="Limit number of talks to download")
    p_sync.add_argument("--year", "-y", type=int, help="Filter downloads by year")
    p_sync.add_argument("--series", "-s", type=str, help="Filter downloads by series name")
    p_sync.add_argument("--dry-run", action="store_true", help="Preview downloads without fetching")
    p_sync.add_argument("--workers", "-w", type=int, default=8, help="Concurrent download connections per file (default: 8)")
    p_sync.add_argument("--rate-limit-mb", "-r", type=int, default=50, help="Download speed limit in MB/s (default: 50)")
    p_sync.add_argument("--sleep-seconds", type=int, default=0, help="Delay between downloading episodes in seconds (default: 0)")
    p_sync.add_argument("--refresh-catalog", action="store_true", help="Force re-crawling all Podbean pages")
    p_sync.add_argument("--catalog-only", action="store_true", help="Only generate/update catalog.json without downloading")
    p_sync.add_argument("--reorganize", action="store_true", help="Reorganize existing audio files into their true date/year folders")
    p_sync.add_argument("--allow-non-english", action="store_true", help="Include non-English talks in sync")
    p_sync.add_argument("--no-index-db", action="store_true", help="Skip indexing downloaded files into dhamma_transcripts.db")
    p_sync.add_argument("--retry-errors", action="store_true", help="Retry downloading episodes with previous recorded errors")
    p_sync.add_argument("--repair", action="store_true", help="Audit local archive against remote CDN bitstream; re-download only corrupted or byte-altered files")
    p_sync.set_defaults(func=cmd_sync, subparser=p_sync)

    # 2. Voiceprints
    p_vp = subparsers.add_parser("voiceprints", help="Manage reference speaker voiceprints")
    p_vp.add_argument("--inspect-unknown", "-u", action="store_true", help="Inspect archive audio with unknown teacher using voiceprint gallery")
    p_vp.add_argument("--rebuild", action="store_true", help="Rebuild voiceprint gallery from archive")
    p_vp.add_argument("--list", "-l", action="store_true", help="List reference voiceprints in gallery")
    p_vp.add_argument("--list-unknowns", action="store_true", help="List persistent unknown_N speakers across transcripts and voiceprints")
    p_vp.add_argument("--auto-identify", action="store_true", help="Detect unanimous speaker self-identifications in unknown_N transcripts (pair with --dry-run or --run)")
    p_vp.add_argument("--run", "-r", action="store_true", help="Execute --auto-identify renames/merges")
    p_vp.add_argument("--identify", type=str, help="Rename or merge a persistent unknown speaker slug (e.g. unknown_1)")
    p_vp.add_argument("--name", type=str, help="Display name when identifying an unknown speaker (e.g. 'Ajahn Example')")
    p_vp.add_argument("--new-slug", type=str, help="Explicit slug override when identifying an unknown speaker")
    p_vp.add_argument("--role", choices=["monastic_primary", "lay_teacher"], default=None, help="Role override when identifying an unknown speaker")
    p_vp.add_argument("--merge-into", type=str, help="Merge --identify slug into an existing teacher slug")
    p_vp.add_argument("--threshold", type=float, default=0.40, help="Confidence threshold for speaker identification (default: 0.40)")
    p_vp.add_argument("--max-scan-duration", type=float, default=300.0, help="Max duration in seconds to scan per file (default: 300.0)")
    p_vp.add_argument("--stride", type=float, default=20.0, help="Stride interval in seconds between acoustic samples (default: 20.0)")
    p_vp.add_argument("--limit", "-n", type=int, help="Limit number of unknown files to inspect")
    p_vp.add_argument("--dry-run", action="store_true", help="Preview identification without updating database")
    p_vp.add_argument("--samples-per-cluster", type=int, default=6, help="Samples per teacher/era cluster")
    p_vp.add_argument("--sample-duration", type=float, default=12.0, help="Target active-speech duration in seconds per voiceprint slice (default: 12.0)")
    p_vp.add_argument("--no-vad-trim", action="store_true", help="Disable Silero VAD silence trimming during --rebuild (reverts to raw fixed-length slices)")
    p_vp.add_argument("--min-clip-purity", type=float, default=0.40, help="Minimum intra-clip sub-window cosine similarity to reject multi-speaker clips (default: 0.40; 0 to disable)")
    p_vp.add_argument("--era", type=str, help="Filter listing by era (1997_2003, 2004_2014, 2015_2026)")
    p_vp.add_argument(
        "--feed",
        choices=sorted(PODCAST_FEEDS.keys()),
        default=None,
        help="Podcast feed to operate on (for --rebuild: appends feed without clearing others; omit to rebuild across all feeds)",
    )
    p_vp.add_argument("--archive-dir", default=None, help="Audio archive directory (defaults to feed's archive_dir)")
    p_vp.add_argument("--device", default="cuda:0", help="Compute device (default: cuda:0)")
    p_vp.set_defaults(func=cmd_voiceprints, subparser=p_vp)

    # 3. Transcribe
    p_trans = subparsers.add_parser("transcribe", help="Transcribe audio talks and index in SQLite")
    g_target = p_trans.add_mutually_exclusive_group(required=True)
    g_target.add_argument("--id", "-i", nargs="+", help="Podbean episode ID(s) to transcribe (e.g. pbXXXX)")
    g_target.add_argument("--file", "-f", type=str, help="Single audio file to transcribe (MP3, M4A, etc.)")
    g_target.add_argument("--year", "-y", type=int, help="Transcribe all talks for a given year")
    g_target.add_argument("--series", "-s", type=str, help="Transcribe all talks in a series")
    g_target.add_argument("--all", action="store_true", help="Transcribe entire audio archive")

    p_trans.add_argument("--max-duration", "-d", type=float, help="Cap processing duration in seconds")
    p_trans.add_argument("--limit", "-n", type=int, help="Limit number of files to process")
    p_trans.add_argument("--force", action="store_true", help="Re-transcribe files even if already in DB")
    p_trans.add_argument("--batch-size", "-b", type=int, default=1, help="Batch size for inference (default: 1 for maximum quality)")
    p_trans.add_argument("--model-size", "-m", type=str, default="turbo", help="Whisper model size (default: turbo)")
    p_trans.add_argument(
        "--feed",
        choices=sorted(PODCAST_FEEDS.keys()),
        default=DEFAULT_FEED,
        help=f"Podcast feed to transcribe (default: {DEFAULT_FEED})",
    )
    p_trans.add_argument("--archive-dir", default=None, help="Audio archive directory (defaults to feed's archive_dir)")
    p_trans.add_argument("--device", default="cuda:0", help="Compute device (default: cuda:0)")
    p_trans.add_argument("--retry-errors", action="store_true", help="Retry transcribing episodes with previous recorded errors")
    p_trans.add_argument("--no-progress", action="store_true", help="Disable the live updating transcription progress bar")
    p_trans.add_argument("--check-updates", action="store_true", help="Check Hugging Face Hub for newer model snapshots/checkpoints before running")
    p_trans.add_argument(
        "--prompt-mode",
        choices=["persistent", "initial_only"],
        default="persistent",
        help="Whisper steering mode across 30s windows: 'persistent' (every window + title enrichment, default) or 'initial_only' (legacy window-0 rollback)",
    )
    p_trans.add_argument(
        "--refine-spans",
        action="store_true",
        default=False,
        help="Enable Stage 2a suspect-span Pass 2 refinement with large-v3 and dynamic lexicon context",
    )
    p_trans.set_defaults(func=cmd_transcribe, subparser=p_trans)

    # 3b. Postprocess
    p_post = subparsers.add_parser(
        "postprocess",
        help="Re-run non-destructive ASR post-processing across stored transcripts",
    )
    p_post.add_argument(
        "--run", "-r",
        action="store_true",
        help="Execute ASR post-processing pass across database transcripts",
    )
    p_post.add_argument(
        "--id", "-i",
        nargs="+",
        help="Specific episode ID(s) to re-process (e.g. pbXXXX)",
    )
    p_post.add_argument(
        "--year", "-y",
        type=int,
        help="Filter episodes to re-process by year",
    )
    p_post.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview corrections without modifying the database",
    )
    p_post.add_argument(
        "--db",
        default=TRANSCRIPTS_DB_PATH,
        help="Path to SQLite transcripts database",
    )
    p_post.set_defaults(func=cmd_postprocess, subparser=p_post)

    # 3c. Refine (Surgical In-Place Span Refinement)
    p_refine = subparsers.add_parser(
        "refine",
        help="Surgically refine suspect Pali/low-confidence spans in existing archive transcripts",
    )
    p_refine.add_argument(
        "--run", "-r",
        action="store_true",
        help="Execute surgical span refinement pass (required)",
    )
    p_refine.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan episode_raw_asr on CPU and report flagged windows/hours without GPU or DB writes",
    )
    p_refine.add_argument("--id", "-i", nargs="+", help="Specific episode ID(s) to refine (e.g. pbXXXX)")
    p_refine.add_argument("--year", "-y", type=int, help="Filter episodes to refine by year")
    p_refine.add_argument("--sutta-only", action="store_true", help="Restrict to Sutta / Vinaya / Nikaya talks")
    p_refine.add_argument("--residual-only", action="store_true", help="Restrict to talks with residual distortion markers")
    p_refine.add_argument("--limit", "-n", type=int, help="Limit number of episodes to scan/refine")
    p_refine.add_argument("--force", action="store_true", help="Re-refine episodes even if provenance already matches")
    p_refine.add_argument("--model-size", "-m", type=str, default="large-v3", help="Pass 2 Whisper model size (default: large-v3)")
    p_refine.add_argument("--device", default="cuda:0", help="Compute device (default: cuda:0)")
    p_refine.add_argument("--archive-dir", default=ARCHIVE_DIR, help="Audio archive directory")
    p_refine.add_argument("--db", default=TRANSCRIPTS_DB_PATH, help="Path to SQLite transcripts database")
    p_refine.set_defaults(func=cmd_refine, subparser=p_refine)

    # 3c-2. Diarize (Gap Detection & Finer Speaker Diarization)
    p_diarize = subparsers.add_parser(
        "diarize",
        help="Detect coarse-diarization gaps and run finer speaker diarization over unresolved turns",
    )
    p_diarize.add_argument(
        "--run", "-r",
        action="store_true",
        help="Execute finer diarization pass and update database",
    )
    p_diarize.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan database read-only and report unresolved unregistered_speaker gaps without modifying anything",
    )
    p_diarize.add_argument("--id", "-i", nargs="+", help="Specific episode ID(s) to check/diarize")
    p_diarize.add_argument("--year", "-y", type=int, help="Filter episodes by year")
    p_diarize.add_argument("--limit", "-n", type=int, help="Limit number of flagged episodes")
    p_diarize.add_argument("--min-unregistered-sec", type=float, default=9.0, help="Minimum unregistered audio duration in seconds to flag (default: 9.0)")
    p_diarize.add_argument("--stride", type=float, default=3.0, help="Sliding-window stride in seconds for finer diarization (default: 3.0)")
    p_diarize.add_argument("--force", action="store_true", help="Re-check episodes already stamped with finer diarization provenance")
    p_diarize.add_argument("--device", default="cuda:0", help="Compute device (default: cuda:0)")
    p_diarize.add_argument("--archive-dir", default=ARCHIVE_DIR, help="Audio archive directory")
    p_diarize.add_argument("--db", default=TRANSCRIPTS_DB_PATH, help="Path to SQLite transcripts database")
    p_diarize.set_defaults(func=cmd_diarize, subparser=p_diarize)

    # 3d. Diff (Corpus Progress & Regression Audit)
    p_diff = subparsers.add_parser(
        "diff",
        help="Compare site_data snapshots or live DB for transcription progress & regressions",
    )
    p_diff.add_argument(
        "--list",
        action="store_true",
        help="List archived snapshots in C:\\bswa\\site_data",
    )
    p_diff.add_argument(
        "--run", "-r",
        action="store_true",
        help="Execute corpus progress & regression diff",
    )
    p_diff.add_argument(
        "--base",
        type=str,
        default="latest",
        help="Baseline source ('latest', 'previous', snapshot name, bundle dir, or .db path)",
    )
    p_diff.add_argument(
        "--target",
        type=str,
        default="live",
        help="Target source ('live', 'latest', snapshot name, bundle dir, or .db path)",
    )
    p_diff.add_argument("--id", "-i", nargs="+", help="Restrict diff to specific episode ID(s)")
    p_diff.add_argument(
        "--check-words",
        action="store_true",
        help="Also verify words_blob 1:1 token parity and VBR1 seek trailers on changed talks",
    )
    p_diff.add_argument(
        "--max-examples",
        type=int,
        default=10,
        help="Maximum sample examples per progress/regression category (default: 10)",
    )
    p_diff.add_argument("--json", type=str, help="Optional file path to write JSON diff report")
    p_diff.add_argument("--site-data-dir", default=SITE_DATA_ARCHIVE_DIR, help="Archived site_data snapshot directory")
    p_diff.add_argument("--db", default=TRANSCRIPTS_DB_PATH, help="Path to live SQLite transcripts database")
    p_diff.set_defaults(func=cmd_diff, subparser=p_diff)

    # 4. Search
    p_search = subparsers.add_parser("search", help="Full-text search across transcripts")
    p_search.add_argument("query", type=str, help="Search query (supports boolean operators like AND, OR, NOT)")
    p_search.add_argument("--limit", "-n", type=int, default=20, help="Max results (default: 20)")
    p_search.add_argument("--exact", "-x", action="store_true", help="Strict literal match only (disables auto-correction and proximity expansion)")
    p_search.add_argument("--db", default=TRANSCRIPTS_DB_PATH, help="Path to SQLite transcripts database")
    p_search.add_argument(
        "--feed",
        choices=sorted(PODCAST_FEEDS.keys()),
        default=None,
        help="Restrict search to a specific podcast feed",
    )
    p_search.set_defaults(func=cmd_search, subparser=p_search)

    # 5. Export
    p_export = subparsers.add_parser("export", help="Export transcripts to Markdown, WebVTT, or JSON")
    p_export.add_argument("--id", type=str, help="Episode ID to export")
    p_export.add_argument("--year", "-y", type=int, help="Export all talks from a specific year")
    p_export.add_argument("--all", action="store_true", help="Export all talks in the archive")
    p_export.add_argument("--list", action="store_true", help="List all indexed episodes")
    p_export.add_argument("--format", choices=["md", "vtt", "json"], default="md", help="Export format (default: md)")
    p_export.add_argument("--output-dir", "-o", type=str, help="Destination directory for exported files")
    p_export.add_argument("--db", default=TRANSCRIPTS_DB_PATH, help="Path to SQLite transcripts database")
    p_export.set_defaults(func=cmd_export, subparser=p_export)

    # 6. Curate
    p_curate = subparsers.add_parser("curate", help="Curate and verify gold-standard reference transcripts")
    p_curate.add_argument("file", nargs="?", type=str, help="Audio file to curate (MP3, M4A, etc.)")
    p_curate.add_argument("--duration", "-d", type=float, help="Duration limit in seconds (default: full talk)")
    p_curate.add_argument("--approve", type=str, help="Candidate slug to approve as verified gold standard")
    p_curate.add_argument("--list", action="store_true", help="List active and pending reference transcripts")
    p_curate.add_argument("--auto-approve", action="store_true", help="Directly save high-confidence synthetic reference as gold standard")
    p_curate.add_argument("--no-self-correct", action="store_true", help="Disable dual-pass self-correction loop")
    p_curate.add_argument("--device", default="cuda:0", help="Compute device (default: cuda:0)")
    p_curate.set_defaults(func=cmd_curate, subparser=p_curate)

    # 7. Lexicon
    p_lex = subparsers.add_parser("lexicon", help="Query or search the Buddhism Lexicon Database")
    p_lex.add_argument("--lookup", "-l", type=str, help="Look up a specific Pali term")
    p_lex.add_argument("--search", "-s", type=str, help="Contextual FTS5 search across English descriptions and keywords")
    p_lex.add_argument("--sources", action="store_true", help="List all embedded offline source documents and compression metrics")
    p_lex.add_argument("--source-content", type=str, help="Decompress and display embedded source document text by URL or title")
    p_lex.add_argument("--limit", "-n", type=int, default=10, help="Max results for search (default: 10)")
    p_lex.set_defaults(func=cmd_lexicon, subparser=p_lex)

    # 8. Benchmark
    p_bench = subparsers.add_parser("benchmark", help="Evaluate accuracy against gold-standard references")
    p_bench.add_argument("--run", action="store_true", help="Execute benchmark evaluations")
    p_bench.add_argument("--duration", "-d", type=float, default=300.0, help="Benchmark duration in seconds (default: 300)")
    p_bench.add_argument("--batch-size", "-b", type=int, default=1, help="Batch size for inference (default: 1)")
    p_bench.add_argument("--model-size", "-m", type=str, default="turbo", help="Whisper model size (default: turbo)")
    p_bench.add_argument("--device", default="cuda:0", help="Compute device (default: cuda:0)")
    p_bench.add_argument(
        "--prompt-mode",
        choices=["persistent", "initial_only"],
        default="persistent",
        help="Whisper steering mode across 30s windows: 'persistent' (every window + title enrichment, default) or 'initial_only' (legacy window-0 rollback)",
    )
    p_bench.add_argument(
        "--refine-spans",
        action="store_true",
        default=False,
        help="Enable Stage 2a suspect-span Pass 2 refinement with large-v3 and dynamic lexicon context",
    )
    p_bench.set_defaults(func=cmd_benchmark, subparser=p_bench)

    # 9. Test
    p_test = subparsers.add_parser("test", help="Run end-to-end sanity verification test")
    p_test.add_argument("--run", action="store_true", help="Execute end-to-end test")
    p_test.add_argument("--file", "-f", type=str, help="Specific audio file to test")
    p_test.add_argument("--duration", "-d", type=float, default=120.0, help="Test duration in seconds (default: 120)")
    p_test.add_argument("--batch-size", "-b", type=int, default=1, help="Batch size for inference (default: 1)")
    p_test.add_argument("--model-size", "-m", type=str, default="turbo", help="Whisper model size (default: turbo)")
    p_test.add_argument("--device", default="cuda:0", help="Compute device (default: cuda:0)")
    p_test.add_argument("--check-updates", action="store_true", help="Check Hugging Face Hub for newer model snapshots/checkpoints before running")
    p_test.set_defaults(func=cmd_test, subparser=p_test)

    # 10. Status
    p_status = subparsers.add_parser(
        "status",
        help="Inspect transcription progress and available archive audio catalog",
    )
    p_status.add_argument("--all", "-a", action="store_true", help="Display full dashboard (summary, year, teacher tables)")
    p_status.add_argument("--summary", "-s", action="store_true", help="Display high-level executive summary")
    p_status.add_argument("--years", "-y", action="store_true", help="Display year-by-year transcription and archive table")
    p_status.add_argument("--teachers", "-t", action="store_true", help="Display breakdown by monastic teacher")
    p_status.add_argument("--pending", "-p", action="store_true", help="List audio files awaiting transcription")
    p_status.add_argument("--completed", "-c", action="store_true", help="List already transcribed episodes")
    p_status.add_argument("--year", type=int, help="Filter statistics or listings by specific year")
    p_status.add_argument("--limit", "-n", type=int, help="Limit number of items to show in listings (e.g. --pending, --completed, --teachers)")
    p_status.add_argument("--errors", "-e", action="store_true", help="List archive files with active recorded errors")
    p_status.add_argument("--json", action="store_true", help="Output raw metrics as JSON")
    p_status.add_argument(
        "--feed",
        choices=sorted(PODCAST_FEEDS.keys()),
        default=None,
        help=f"Podcast feed to inspect (default: {DEFAULT_FEED})",
    )
    p_status.set_defaults(func=cmd_status, subparser=p_status)

    # 11. Audit & Scrubbing
    p_audit = subparsers.add_parser(
        "audit",
        help="Inspect, audit integrity, and clean/scrub archive audio files",
    )
    p_audit.add_argument("--scan", "-s", action="store_true", help="Scan archive and report health issues")
    p_audit.add_argument("--verify-decode", action="store_true", help="Run full FFmpeg null decode pass across archive audio files")
    p_audit.add_argument("--check-db", action="store_true", help="Verify transcript DB word-sync parity and decoded audio duration completeness")
    p_audit.add_argument("--sync-db", action="store_true", help="Record detected issues and clear resolved audit errors in pipeline_state.db")
    p_audit.add_argument("--clean", "-c", action="store_true", help="Purge 0-byte ghost files, transient fragments, and corrupt files")
    p_audit.add_argument("--quick", "-q", action="store_true", help="Skip deep ffprobe decode checks (fast file scan only)")
    p_audit.add_argument("--fix-extensions", action="store_true", help="Auto-fix container/codec mismatches (e.g. AAC in .mp3 -> .m4a)")
    p_audit.add_argument("--dry-run", action="store_true", help="Simulate cleaning actions without modifying files")
    p_audit.add_argument("--workers", "-w", type=int, default=8, help="Concurrent audit worker threads (default: 8)")
    p_audit.add_argument("--target-dir", "-t", type=str, help="Custom archive directory path to inspect")
    p_audit.add_argument(
        "--feed",
        choices=sorted(PODCAST_FEEDS.keys()),
        default=DEFAULT_FEED,
        help=f"Podcast feed archive to audit (default: {DEFAULT_FEED})",
    )
    p_audit.add_argument("--report", "-r", type=str, help="Custom JSON report output file path")
    p_audit.set_defaults(func=cmd_audit, subparser=p_audit)

    # 12. Web UI Static Server (Runs in-browser SQLite WASM)
    p_serve = subparsers.add_parser(
        "serve",
        help="Start local preview server for the in-browser SQLite WASM web application",
    )
    p_serve.add_argument(
        "--run", "-r",
        action="store_true",
        help="Start the web server (required to launch server)",
    )
    p_serve.add_argument(
        "--host",
        default=DEFAULT_WEB_HOST,
        help=f"Host address to bind (default: {DEFAULT_WEB_HOST})",
    )
    p_serve.add_argument(
        "--port",
        "-p",
        type=int,
        default=DEFAULT_WEB_PORT,
        help=f"Port to listen on (default: {DEFAULT_WEB_PORT})",
    )
    p_serve.set_defaults(func=cmd_serve, subparser=p_serve)

    # 13. Static Web Application & SQLite WASM Compiler
    p_web = subparsers.add_parser(
        "web",
        help="Build static distribution (dist/) or run local preview server",
    )
    p_web.add_argument(
        "--build", "-b",
        action="store_true",
        help="Compile static site and consolidated SQLite database into dist/",
    )
    p_web.add_argument(
        "--build-static",
        action="store_true",
        help="Rebuild only static frontend assets (HTML, CSS, JS, icons, sources) into dist/ without recompiling SQLite databases",
    )
    p_web.add_argument(
        "--deploy",
        action="store_true",
        help="Deploy compiled dist/ bundle directly to GitHub Pages (gh-pages branch)",
    )
    p_web.add_argument(
        "--run", "-r",
        action="store_true",
        help="Start local preview web server",
    )
    p_web.add_argument(
        "--port", "-p",
        type=int,
        default=DEFAULT_WEB_PORT,
        help=f"Port to listen on (default: {DEFAULT_WEB_PORT})",
    )
    p_web.add_argument(
        "--host",
        default=DEFAULT_WEB_HOST,
        help=f"Host address to bind (default: {DEFAULT_WEB_HOST})",
    )
    p_web.add_argument(
        "--site",
        choices=["dd", "bp", "map", "portal", "all"],
        default=None,
        help="Target subdomain site ('dd', 'bp', 'map', 'portal', or 'all' for local multi-site build/preview)",
    )
    p_web.add_argument(
        "--remote",
        default=None,
        help="Git remote name for --deploy (defaults to site config remote)",
    )
    p_web.add_argument(
        "--branch",
        default=None,
        help="Git branch name for --deploy (defaults to 'gh-pages')",
    )
    p_web.add_argument(
        "--output-dir", "-o",
        default=None,
        help=f"Target distribution directory for build (default: {DIST_DIR}, or {DIST_SITES_DIR}/<site> with --site)",
    )
    p_web.set_defaults(func=cmd_web, subparser=p_web)

    # 16. Portable Offline Bundle
    p_offline = subparsers.add_parser(
        "offline",
        help="Build or preview the portable universal offline app bundle (ZIP + Go launchers)",
    )
    p_offline.add_argument(
        "--build", "-b",
        action="store_true",
        help="Compile cross-platform launchers and package universal offline ZIP into dist_offline/",
    )
    p_offline.add_argument(
        "--deploy",
        action="store_true",
        help="Publish built offline ZIP and checksum to GitHub Releases via 'gh'",
    )
    p_offline.add_argument(
        "--run", "-r",
        action="store_true",
        help="Extract and launch the latest built offline bundle locally",
    )
    p_offline.add_argument(
        "--output-dir", "-o",
        default=None,
        help=f"Target directory for offline bundle artifacts (default: {DIST_OFFLINE_DIR})",
    )
    p_offline.add_argument(
        "--dist-sites-dir",
        default=None,
        help=f"Source directory containing built portal/dd/bp/map sites (default: {DIST_SITES_DIR})",
    )
    p_offline.add_argument(
        "--port", "-p",
        type=int,
        default=DEFAULT_WEB_PORT,
        help=f"Preferred base port for Portal during --run (default: {DEFAULT_WEB_PORT})",
    )
    p_offline.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not automatically open the default browser during --run",
    )
    p_offline.add_argument(
        "--skip-site-build",
        action="store_true",
        help="Package existing dist_sites/ as-is without rebuilding missing sites",
    )
    p_offline.set_defaults(func=cmd_offline, subparser=p_offline)

    # If no arguments provided to CLI at all, print top-level help
    if not argv:
        parser.print_help()
        sys.exit(0)

    # If a subcommand was specified without any arguments/options, print subparser help
    if len(argv) == 1 and argv[0] in subparsers.choices:
        subparsers.choices[argv[0]].print_help()
        sys.exit(0)

    try:
        args = parser.parse_args(argv)
        if hasattr(args, "func"):
            args.func(args)
        else:
            parser.print_help()
    except KeyboardInterrupt:
        print("\n\n[!] Operation cancelled by user (Ctrl+C).")
        sys.exit(130)


if __name__ == "__main__":
    main()
