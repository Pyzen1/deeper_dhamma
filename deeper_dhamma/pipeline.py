"""
TranscriptionPipeline Orchestrator.
"""

import html
import json
import logging
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Union

from deeper_dhamma.config import (
    CATALOG_PATH,
    DEFAULT_FEED,
    TRANSCRIPTS_DB_PATH,
    VOICEPRINTS_DB_PATH,
    get_feed_config,
)
from deeper_dhamma.catalog import (
    determine_era,
    extract_recording_year,
    identify_all_teachers,
    identify_primary_teacher,
    parse_episode_metadata,
)
from deeper_dhamma.audio import load_audio_segment, get_audio_info
from deeper_dhamma.voiceprints import VoiceprintDatabase, ensure_voiceprints_ready
from deeper_dhamma.encoder import SpeakerEncoder
from deeper_dhamma.asr import Transcriber
from deeper_dhamma.profiler import SpeakerProfiler
from deeper_dhamma.aligner import SpeakerAligner, compute_aligned_speaker_shares
from deeper_dhamma.terminology import TerminologyEditor
from deeper_dhamma.postprocess import TranscriptPostProcessor, pack_words_blob
from deeper_dhamma.lexicon import BuddhismLexiconDatabase
from deeper_dhamma.storage import TranscriptDatabase
from deeper_dhamma.calibration import StreamSeekCalibrator
from deeper_dhamma.prompt_policy import (
    DEFAULT_PROMPT_POLICY,
    PromptSteeringPolicy,
    build_talk_prompt,
)
from deeper_dhamma.span_refine import (
    DEFAULT_SPAN_REFINEMENT_POLICY,
    SpanRefinementPolicy,
    refine_suspect_spans,
)

logger = logging.getLogger("pipeline")


def build_asr_pipeline_version(
    model_size: str,
    prompt_policy: PromptSteeringPolicy,
    span_policy: SpanRefinementPolicy,
) -> str:
    """Builds a canonical ASR provenance tag for `pipeline_state.db`."""
    prompt_tag = prompt_policy.mode
    if prompt_policy.enrich_from_title:
        prompt_tag += "+title"
    if prompt_policy.frame_as_prose:
        prompt_tag += "+prose"
    refine_tag = "|refine_v1" if span_policy.enabled else ""
    return f"{model_size}|{prompt_tag}{refine_tag}"


class TranscriptionPipeline:
    """End-to-end pipeline runner."""

    def __init__(
        self,
        voiceprints_db_path: Path | str = VOICEPRINTS_DB_PATH,
        transcripts_db_path: Path | str = TRANSCRIPTS_DB_PATH,
        catalog_path: Optional[Path | str] = CATALOG_PATH,
        device: str = "cuda:0",
        model_size: str = "turbo",
        batch_size: int = 1,
        cpu_threads: int = 8,
        check_updates: bool = False,
        prompt_policy: Optional[PromptSteeringPolicy] = None,
        span_refinement_policy: Optional[SpanRefinementPolicy] = None,
        pass2_model_size: str = "large-v3",
        feed: str = DEFAULT_FEED,
    ):
        self.feed = feed or DEFAULT_FEED
        if (catalog_path == CATALOG_PATH or catalog_path is None) and self.feed != DEFAULT_FEED:
            catalog_path = get_feed_config(self.feed)["catalog_path"]
        self.catalog_path = catalog_path
        self.device = device
        self.prompt_policy = prompt_policy or DEFAULT_PROMPT_POLICY
        self.span_refinement_policy = span_refinement_policy or DEFAULT_SPAN_REFINEMENT_POLICY
        self.model_size = model_size
        self.cpu_threads = cpu_threads
        self.check_updates = check_updates
        self.pass2_model_size = pass2_model_size
        self._pass2_transcriber: Optional[Transcriber] = None
        logger.info(
            f"[*] Initializing TranscriptionPipeline components "
            f"(model={model_size}, batch_size={batch_size}, cpu_threads={cpu_threads}, "
            f"prompt_mode={self.prompt_policy.mode}, "
            f"refine_spans={self.span_refinement_policy.enabled})..."
        )
        self.voiceprints_db = VoiceprintDatabase(voiceprints_db_path)
        self.encoder = SpeakerEncoder(device=device, check_updates=check_updates)
        self.transcriber = Transcriber(
            model_size=model_size,
            device="cuda",
            compute_type="float16",
            batch_size=batch_size,
            cpu_threads=cpu_threads,
            local_files_only=not check_updates,
            prompt_policy=self.prompt_policy,
        )
        self.aligner = SpeakerAligner(voiceprint_db=self.voiceprints_db, encoder=self.encoder)
        self.profiler = SpeakerProfiler(voiceprint_db=self.voiceprints_db, encoder=self.encoder)
        self.lexicon_db = BuddhismLexiconDatabase()
        self.terminology_editor = TerminologyEditor(self.lexicon_db.db_path)
        self.postprocessor = TranscriptPostProcessor(terminology_editor=self.terminology_editor)
        self.calibrator = StreamSeekCalibrator()
        self.db = TranscriptDatabase(db_path=transcripts_db_path)

        # Build fast lookup map from catalog.json if available
        self.catalog_map: Dict[str, Dict] = {}
        if catalog_path and Path(catalog_path).exists():
            try:
                with open(catalog_path, "r", encoding="utf-8") as f:
                    cat_list = json.load(f)
                for ep in cat_list:
                    _, _, fname = parse_episode_metadata(ep.get("title", ""), ep.get("upload_date", ""))
                    if fname:
                        existing = self.catalog_map.get(fname)
                        # Never let an empty-URL duplicate catalog entry clobber a playable entry.
                        if existing is None or (not existing.get("media_url") and ep.get("media_url")):
                            self.catalog_map[fname] = ep
                    if ep.get("id"):
                        self.catalog_map[ep["id"]] = ep
                logger.info(f"[+] Loaded {len(self.catalog_map)} catalog metadata entries for automated stream linking.")
            except Exception as e:
                logger.warning(f"Could not parse catalog file: {e}")

        logger.info("[✓] All pipeline components loaded and ready on GPU.")

    def prepare_voiceprints(
        self,
        archive_dir: Optional[Union[Path, str]] = None,
        feed: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Automatically ensures voiceprints & unknown-speaker IDs are ready for this feed."""
        target_feed = feed or self.feed
        target_archive = (
            Path(archive_dir)
            if archive_dir is not None
            else Path(get_feed_config(target_feed)["archive_dir"])
        )
        return ensure_voiceprints_ready(
            archive_dir=target_archive,
            feed=target_feed,
            voiceprint_db=self.voiceprints_db,
            trans_db=self.db,
            encoder=self.encoder,
            profiler=self.profiler,
            device=self.device,
        )

    def _get_pass2_transcriber(self) -> Transcriber:
        """Lazily loads (or reuses) the Stage 2a Pass 2 Whisper model."""
        if self.model_size == self.pass2_model_size:
            return self.transcriber
        if self._pass2_transcriber is None:
            self._pass2_transcriber = Transcriber(
                model_size=self.pass2_model_size,
                device="cuda",
                compute_type="float16",
                batch_size=1,
                cpu_threads=self.cpu_threads,
                local_files_only=not self.check_updates,
                prompt_policy=PromptSteeringPolicy(
                    mode="persistent",
                    enrich_from_title=True,
                ),
            )
        return self._pass2_transcriber

    def prefetch_file(
        self,
        audio_path: Path | str,
        max_duration_sec: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Pre-decodes 16kHz mono audio, pre-computes Silero VAD speech chunks + 128-bin
        log-Mel spectrogram features, and scans the VBR1 seek table on CPU so the next
        talk is ready in RAM before the GPU finishes the current talk.
        """
        audio_path = Path(audio_path)
        t_pre0 = time.time()
        info = get_audio_info(audio_path)
        total_dur = info["duration"]
        process_dur = min(total_dur, max_duration_sec) if max_duration_sec else total_dur

        waveform_16k, _ = load_audio_segment(
            audio_path,
            start_sec=0.0,
            end_sec=max_duration_sec,
            target_sr=16000,
            info=info,
        )
        audio_np = waveform_16k.squeeze(0).numpy()
        if len(audio_np) == 0:
            raise RuntimeError(f"Decoded 0 audio samples from {audio_path.name}")
        actual_decoded_dur = round(float(len(audio_np)) / 16000.0, 3)
        if not max_duration_sec:
            total_dur = actual_decoded_dur
            process_dur = actual_decoded_dur
        else:
            process_dur = min(actual_decoded_dur, max_duration_sec)

        prepared_asr = None
        if self.transcriber.batch_size == 1:
            prepared_asr = self.transcriber.prepare_audio(audio_np, vad_filter=True)

        vbr_trailer = self.calibrator.build_vbr_trailer(audio_path)
        return {
            "audio_path": str(audio_path.resolve()),
            "max_duration_sec": max_duration_sec,
            "info": info,
            "total_dur": total_dur,
            "process_dur": process_dur,
            "waveform_16k": waveform_16k,
            "audio_np": audio_np,
            "prepared_asr": prepared_asr,
            "vbr_trailer": vbr_trailer,
            "prefetch_elapsed_sec": round(time.time() - t_pre0, 2),
        }

    def process_file(
        self,
        audio_path: Path | str,
        catalog_entry: Optional[Dict] = None,
        max_duration_sec: Optional[float] = None,
        retry_errors: bool = False,
        force: bool = False,
        export_words_blob: bool = True,
        show_progress: bool = True,
        progress_callback: Optional[Callable[[float, float, str], None]] = None,
        prefetched: Optional[Dict[str, Any]] = None,
        on_gpu_asr_start: Optional[Callable[[], None]] = None,
    ) -> Dict:
        audio_path = Path(audio_path)
        t0 = time.time()
        logger.info(f"[*] Processing audio: {audio_path.name}")

        year_val = None
        for part in audio_path.parts:
            if part.isdigit() and len(part) == 4:
                year_val = int(part)
                break
        if not year_val:
            year_val = 2010

        recording_year = extract_recording_year(audio_path.name, fallback_year=year_val)
        era = determine_era(recording_year)
        meta_teacher_slug, meta_teacher_display = identify_primary_teacher(audio_path.name)
        primary_slug = meta_teacher_slug
        primary_display = meta_teacher_display

        if not catalog_entry:
            resolved_uid = self.db.pipeline_db.resolve_episode_uid(audio_path.stem)
            if resolved_uid:
                catalog_entry = self.catalog_map.get(resolved_uid)
            if not catalog_entry:
                catalog_entry = self.catalog_map.get(audio_path.stem)

        if catalog_entry:
            ep_title = html.unescape(catalog_entry.get("title", audio_path.stem))
            ep_id = catalog_entry.get("id", audio_path.stem)
            media_url = catalog_entry.get("media_url", "")
            permalink = catalog_entry.get("permalink", "")
            upload_date = catalog_entry.get("upload_date", "")
        else:
            ep_title = audio_path.stem.replace("_", " ").title()
            ep_id = audio_path.stem
            media_url = ""
            permalink = ""
            upload_date = f"{year_val}0101"

        # Pre-flight error check: inspect previous error for this episode, resolve or skip
        def _transcribe_auto_resolver(err_info: dict) -> Union[bool, str]:
            err_msg = (err_info.get("last_error") or "").lower()
            err_op = (err_info.get("last_error_op") or "").lower()
            if "not found" in err_msg or "0-byte" in err_msg or "corrupt" in err_msg:
                if audio_path.exists() and audio_path.stat().st_size > 1024 * 1024:
                    return "valid audio file present on disk"
            if (
                err_op == "transcribe"
                and ("agglomerativeclustering" in err_msg or "minimum of 2" in err_msg)
                and audio_path.exists()
            ):
                return "single-sample profiler clustering fixed"
            return False

        if not force:
            excl_reason = self.db.is_excluded(ep_id) or self.db.is_excluded(audio_path.stem)
            if excl_reason:
                logger.info(
                    f"[-] Skipping excluded episode '{ep_id}' ({excl_reason}). Pass --force to re-evaluate."
                )
                return {
                    "status": "skipped",
                    "reason": f"excluded ({excl_reason})",
                    "episode_id": ep_id,
                    "audio_file": str(audio_path),
                }

        can_proceed, reason = self.db.check_preflight(
            episode_id=ep_id,
            operation="transcribe",
            retry_errors=retry_errors,
            auto_resolver=_transcribe_auto_resolver,
        )
        if not can_proceed:
            logger.warning(f"[-] Pre-flight skip: '{ep_id}' ({reason}). Pass --retry-errors to force retry.")
            return {
                "status": "skipped",
                "reason": reason,
                "episode_id": ep_id,
                "audio_file": str(audio_path),
            }

        try:
            use_prefetched = (
                prefetched is not None
                and prefetched.get("audio_path") == str(audio_path.resolve())
                and prefetched.get("max_duration_sec") == max_duration_sec
            )
            if use_prefetched:
                total_dur = prefetched["total_dur"]
                process_dur = prefetched["process_dur"]
                waveform_16k = prefetched["waveform_16k"]
                audio_np = prefetched["audio_np"]
                prepared_asr = prefetched.get("prepared_asr")
                prefetched_vbr_trailer = prefetched.get("vbr_trailer")
                logger.info(
                    f"    Total duration: {total_dur:.1f}s | Processing: {process_dur:.1f}s "
                    f"(CPU audio+VAD+Mel prefetched in {prefetched.get('prefetch_elapsed_sec', 0.0):.2f}s)"
                )
            else:
                info = get_audio_info(audio_path)
                total_dur = info["duration"]
                process_dur = min(total_dur, max_duration_sec) if max_duration_sec else total_dur
                logger.info(f"    Total duration: {total_dur:.1f}s | Processing: {process_dur:.1f}s")

                # 1. Single In-Memory Audio Loading & Resample (zero repeated disk I/O)
                logger.info(f"    Loading {process_dur:.1f}s audio at 16kHz mono into RAM...")
                waveform_16k, _ = load_audio_segment(
                    audio_path,
                    start_sec=0.0,
                    end_sec=max_duration_sec,
                    target_sr=16000,
                    info=info,
                )
                audio_np = waveform_16k.squeeze(0).numpy()
                if len(audio_np) == 0:
                    raise RuntimeError(f"Decoded 0 audio samples from {audio_path.name}")
                actual_decoded_dur = round(float(len(audio_np)) / 16000.0, 3)
                if not max_duration_sec:
                    total_dur = actual_decoded_dur
                    process_dur = actual_decoded_dur
                else:
                    process_dur = min(actual_decoded_dur, max_duration_sec)
                prepared_asr = None
                prefetched_vbr_trailer = None

            # 2. Fast Acoustic Pre-Profiling (in-memory slice evaluation)
            logger.info(f"    Running fast acoustic pre-profiling across {process_dur:.1f}s...")
            existing_unk_slugs = (
                self.db.get_unknown_speaker_slugs()
                if hasattr(self.db, "get_unknown_speaker_slugs")
                else set()
            )
            profile = self.profiler.profile_audio(
                audio_path,
                stride_sec=30.0,
                window_sec=3.0,
                era=era,
                waveform_16k=waveform_16k,
                auto_enroll_unknowns=True,
                existing_unknown_slugs=existing_unk_slugs,
            )
            # Collect all active teacher slugs for tailored vocabulary steering and turn candidate roster
            all_meta_teachers = identify_all_teachers(ep_title or audio_path.name)
            if len(all_meta_teachers) > 1:
                primary_display = " & ".join(t[1] for t in all_meta_teachers[:2])
                primary_slug = all_meta_teachers[0][0]
            elif profile["is_multi_speaker"] and profile.get("ranked_speakers"):
                raw_names = [s["display_name"] for s in profile["ranked_speakers"] if s["share"] >= 0.08 and s.get("confidence", 0) >= 0.40]
                if primary_display not in raw_names and meta_teacher_slug != "unknown_teacher":
                    raw_names.insert(0, primary_display)
                names = list(dict.fromkeys(raw_names))
                if len(names) > 1:
                    primary_display = " & ".join(names[:2])
                elif names:
                    primary_display = names[0]
                if meta_teacher_slug == "unknown_teacher":
                    for candidate in profile["ranked_speakers"]:
                        c_slug = candidate.get("slug", "")
                        if c_slug.startswith("unregistered") or c_slug == "unknown_teacher":
                            continue
                        c_conf = candidate.get("confidence", 0)
                        if (c_slug.startswith("unknown_") and c_conf >= 0.40) or c_conf >= 0.42:
                            primary_slug = c_slug
                            break
            elif meta_teacher_slug == "unknown_teacher" and profile.get("ranked_speakers"):
                top = profile["ranked_speakers"][0]
                top_slug = top.get("slug", "")
                if (
                    top_slug.startswith("unknown_")
                    and top_slug != "unknown_teacher"
                    and top.get("confidence", 0) >= 0.40
                ) or top.get("confidence", 0) >= 0.42:
                    primary_slug = top_slug
                    primary_display = top["display_name"]

            active_slugs = [primary_slug]
            for t_slug, _ in all_meta_teachers:
                if t_slug not in active_slugs:
                    active_slugs.append(t_slug)

            if profile.get("is_multi_speaker") and profile.get("ranked_speakers"):
                for s in profile["ranked_speakers"]:
                    if s.get("share", 0) >= 0.08 and s["slug"] not in active_slugs and not s["slug"].startswith("unregistered"):
                        active_slugs.append(s["slug"])

            prompt_slugs = [
                s for s in active_slugs
                if not s.startswith("unknown_") and not s.startswith("unregistered")
            ] or ["unknown_teacher"]

            meta = {
                "id": ep_id,
                "title": ep_title,
                "primary_teacher": primary_slug,
                "primary_display": primary_display,
                "media_url": media_url,
                "permalink": permalink,
                "upload_date": upload_date,
                "is_multi_speaker": profile.get("is_multi_speaker", False),
                "speaker_shares": profile.get("shares", {}),
                "filepath": str(audio_path.resolve()),
            }

            # 3. Speech-to-Text with Teacher-Specific Prompt Steering
            talk_prompt = build_talk_prompt(
                self.lexicon_db,
                teacher_slugs=prompt_slugs,
                episode_title=ep_title,
                policy=self.prompt_policy,
            )
            logger.info(
                f"    Transcribing with faster-whisper (sequential, float16, Silero VAD, "
                f"{len(active_slugs)} teacher profile(s), prompt_mode={self.prompt_policy.mode})..."
            )
            if on_gpu_asr_start is not None:
                try:
                    on_gpu_asr_start()
                except Exception as cb_err:
                    logger.debug(f"Prefetch callback skipped: {cb_err}")
            t_asr0 = time.time()
            asr_segments = self.transcriber.transcribe(
                audio_np,
                prompt=talk_prompt,
                hotwords=None,
                show_progress=show_progress,
                progress_callback=progress_callback,
                prepared_asr=prepared_asr,
            )
            logger.info(f"    ASR complete in {time.time() - t_asr0:.2f}s ({len(asr_segments)} segments).")

            if self.span_refinement_policy.enabled and asr_segments:
                pass2_tr = self._get_pass2_transcriber()
                asr_segments, span_stats = refine_suspect_spans(
                    audio_16k_mono=audio_np,
                    pass1_segments=asr_segments,
                    pass2_transcriber=pass2_tr,
                    lexicon_db=self.lexicon_db,
                    teacher_slugs=prompt_slugs,
                    episode_title=ep_title,
                    policy=self.span_refinement_policy,
                )
                if span_stats.get("flagged_spans"):
                    logger.info(
                        f"    Stage 2a span refinement: {span_stats['spans_replaced']}/"
                        f"{span_stats['flagged_spans']} suspect span(s) refined "
                        f"({span_stats['flagged_pct']:.1f}% audio in {span_stats['pass2_elapsed_sec']:.2f}s)."
                    )
            else:
                span_stats = {"enabled": False, "flagged_spans": 0, "spans_replaced": 0, "flagged_pct": 0.0}

            attributed: List[Dict] = []
            term_changelog: List[Dict] = []
            if asr_segments:
                # 4. Speaker Alignment & Identification (in-memory slice attribution)
                logger.info("    Aligning speakers with voiceprints & pre-analyzed profile...")
                t_spk0 = time.time()
                attributed = self.aligner.align_segments(
                    audio_file=audio_path,
                    asr_segments=asr_segments,
                    primary_slug=primary_slug,
                    primary_display=primary_display,
                    era=era,
                    profile=profile,
                    waveform_16k=waveform_16k,
                    candidate_monastics=active_slugs,
                )
                logger.info(f"    Speaker alignment complete in {time.time() - t_spk0:.2f}s ({len(attributed)} turns).")

                # 5. Multi-Stage ASR Post-Processing & Buddhist Terminology Normalization
                logger.info("    Applying ASR post-processing & Buddhist reference terminology normalization...")
                attributed, term_changelog = self.postprocessor.process_segments(attributed)
                if term_changelog:
                    logger.info(f"    [+] Post-processor applied {len(term_changelog)} standardization/cleanup rule(s).")

            if not any(bool((seg.get("text") or "").strip()) for seg in attributed):
                logger.info(
                    f"[-] Excluding '{ep_id}' ({ep_title}) from transcripts database: "
                    "no transcribable speech detected."
                )
                self.db.exclude_episode(
                    episode_id=ep_id,
                    reason="no_transcribable_speech",
                    title=ep_title,
                    filepath=str(audio_path.resolve()),
                    year=year_val,
                )
                elapsed = time.time() - t0
                return {
                    "status": "excluded",
                    "reason": "no_transcribable_speech",
                    "audio_file": str(audio_path),
                    "episode_id": ep_id,
                    "duration_sec": process_dur,
                    "elapsed_sec": round(elapsed, 2),
                    "primary_teacher": primary_slug,
                    "primary_display": primary_display,
                    "era": era,
                    "turns_count": 0,
                    "db_path": str(self.db.db_path),
                }

            # Reconcile episode primary teacher metadata from aligned turns when filename metadata had none
            if meta_teacher_slug == "unknown_teacher" and attributed:
                named_dur: Dict[str, float] = {}
                display_by_slug: Dict[str, str] = {}
                unreg_dur = 0.0
                for seg in attributed:
                    seg_slug = str(seg.get("speaker", "")).strip()
                    seg_dur = max(0.0, float(seg["end"]) - float(seg["start"]))
                    if not seg_slug or seg_slug == "unknown_teacher" or seg_slug.startswith("unregistered"):
                        unreg_dur += seg_dur
                    else:
                        named_dur[seg_slug] = named_dur.get(seg_slug, 0.0) + seg_dur
                        if seg_slug not in display_by_slug:
                            display_by_slug[seg_slug] = str(seg.get("speaker_display") or seg_slug).strip()

                if named_dur:
                    total_named = sum(named_dur.values())
                    total_all = total_named + unreg_dur
                    ranked = sorted(named_dur.items(), key=lambda x: x[1], reverse=True)
                    top_slug, _top_dur = ranked[0]
                    primary_slug = top_slug
                    meta["primary_teacher"] = top_slug

                    significant = [
                        (s, d) for s, d in ranked
                        if d >= 15.0 and (total_named > 0 and (d / total_named) >= 0.05)
                    ]
                    if len(significant) >= 2:
                        primary_display = " & ".join(display_by_slug[s] for s, _ in significant[:2])
                        meta["primary_display"] = primary_display
                        meta["is_multi_speaker"] = True
                    else:
                        primary_display = display_by_slug[top_slug]
                        meta["primary_display"] = primary_display
                        meta["is_multi_speaker"] = bool(total_all > 0 and (unreg_dur / total_all) >= 0.06)

            if attributed:
                aligned_shares = compute_aligned_speaker_shares(attributed)
                if aligned_shares:
                    meta["speaker_shares"] = aligned_shares
                    non_prim_share = sum(
                        sh for sl, sh in aligned_shares.items() if sl != meta["primary_teacher"]
                    )
                    if len(aligned_shares) > 1 and non_prim_share >= 0.06:
                        meta["is_multi_speaker"] = True

            # 6. Preserve exact physical PCM timestamps in SQLite and export VBR seek trailer in .bin
            # (Prevents intra-turn VBR bitrate drift and ensures cross-browser Firefox/Chrome parity)

            # 7. Commit to Unified SQLite Database
            logger.info("    Committing to unified SQLite database & updating FTS5 index...")
            self.db.save_episode(
                episode_metadata=meta,
                attributed_segments=attributed,
                duration_sec=process_dur,
                year=str(year_val),
                filename_stem=audio_path.stem,
                terminology_changelog=term_changelog,
                archive=self.feed,
            )

            # 7b. Record ASR provenance metadata in pipeline_state.db
            prov_version = build_asr_pipeline_version(
                self.model_size,
                self.prompt_policy,
                self.span_refinement_policy,
            )
            self.db.pipeline_db.set_asr_provenance(
                meta["id"],
                prov_version,
                metadata={
                    "model_size": self.model_size,
                    "prompt_mode": self.prompt_policy.mode,
                    "enrich_from_title": self.prompt_policy.enrich_from_title,
                    "refine_spans": self.span_refinement_policy.enabled,
                    "pass2_model_size": self.pass2_model_size if self.span_refinement_policy.enabled else None,
                    "flagged_spans": span_stats.get("flagged_spans", 0),
                    "spans_replaced": span_stats.get("spans_replaced", 0),
                    "flagged_pct": span_stats.get("flagged_pct", 0.0),
                },
            )

            # 8. Export Compact Word Synchronization Binary BLOB (.bin) with VBR1 seek trailer
            words = [w for seg in attributed for w in seg.get("words", [])]
            if words and export_words_blob:
                self._save_words_blob(
                    words,
                    ep_id=meta["id"],
                    filename_stem=audio_path.stem,
                    audio_path=audio_path,
                    vbr_trailer=prefetched_vbr_trailer,
                )

            elapsed = time.time() - t0
            logger.info(f"[✓] Episode committed in {elapsed:.2f}s: {meta['id']}")

            return {
                "audio_file": str(audio_path),
                "episode_id": meta["id"],
                "duration_sec": process_dur,
                "elapsed_sec": round(elapsed, 2),
                "primary_teacher": primary_slug,
                "primary_display": primary_display,
                "is_multi_speaker": profile.get("is_multi_speaker", False),
                "speaker_shares": profile.get("shares", {}),
                "era": era,
                "turns_count": len(attributed),
                "db_path": str(self.db.db_path),
                "turns_sample": attributed[:3],
            }
        except Exception as e:
            self.db.record_error(
                episode_id=ep_id,
                error_message=str(e),
                operation="transcribe",
                filepath=str(audio_path),
                title=ep_title,
            )
            raise

    def _save_words_blob(
        self,
        words: List[Dict],
        ep_id: str,
        filename_stem: str,
        audio_path: Optional[Path] = None,
        vbr_trailer: Optional[bytes] = None,
    ) -> None:
        """Serializes physical word timestamps and optional VBR1 seek trailer into compact binary BLOB."""
        resolved_trailer = vbr_trailer
        if resolved_trailer is None and audio_path is not None:
            resolved_trailer = self.calibrator.build_vbr_trailer(audio_path)

        blob_bytes = pack_words_blob(words, vbr_trailer=resolved_trailer)

        # Commit directly into SQLite database (100% self-referential)
        self.db.save_episode_words(ep_id, blob_bytes)
        logger.info(f"    [✓] Saved {len(words):,} word timings ({len(blob_bytes)/1024:.1f} KB BLOB) to database for {ep_id}")
