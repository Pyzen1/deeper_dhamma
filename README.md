# Deeper Dhamma AI Transcription, Diarization & Search Suite

Unofficial, independent community study tool and transcript archive for the Buddhist Society of Western Australia (BSWA) **Deeper Dhamma** podcast (30+ years of Theravada Buddhist teachings, retreats, and monastic Q&A sessions). Not officially affiliated with or endorsed by the BSWA — for the official teachings archive, visit [www.bswa.org/teachings](https://bswa.org/teachings/).

## Support &amp; Dāna (Donations)

In accordance with the monastic Vinaya and the living Buddhist tradition of generosity (*dāna*), the Dhamma teachings are priceless and freely accessible to everyone without paywalls, subscriptions, or advertisements.

- 🏛️ **Donate to BSWA.org**: Donate directly to the [Buddhist Society of Western Australia (BSWA)](https://bswa.org/support-us/) to support the monastic Sangha, Bodhinyana Monastery, Dhammasara Nuns Monastery, and retreat facilities.
- 📜 **Donate to SuttaCentral**: Support [SuttaCentral](https://suttacentral.net/donate-now?lang=en) in making early Buddhist texts and translations freely available worldwide.

## Architecture & Features

- **Centralized Database Storage (`databases/`)**: 
  - `databases/dhamma_transcripts.db`: Canonical transcripts warehouse & zero-copy FTS5 search index (pure domain data keyed by `pbXXXXXXX`, zero local filepaths).
  - `databases/pipeline_state.db`: Local operational ingestion state with normalized `archive_roots`/`archive_files`/`episode_states`/`episode_raw_asr`/`pipeline_error_history` FK tables and SQL views (excluded from web distribution).
  - `databases/voiceprints.db`: Era-tagged speaker embeddings gallery.
  - `databases/buddhism_lexicon.db`: Master Pali terminology, translation matrix, and phonetic rule definitions.
  - `databases/authoritative_ebt_compounds.db`: Authoritative EBT doctrinal compounds and ASR phonetic substitution rules (compiled into `buddhism_lexicon.db`).
  - `databases/buddha_map.db`: Compiled Ancient India Map SQLite database (`places`, `timeline_stops`, `vassa_retreats`, `polities`, `routes`, `rivers`, `landmass_geometries`, `physical_features`, `sutta_locations`, FTS5 indexes & views) loaded by SQLite WASM on [map.deeperdhamma.com](https://map.deeperdhamma.com/).
- **High-Accuracy Speech-to-Text (`faster-whisper-large-v3-turbo` by default)**:
  - Float16 on NVIDIA CUDA (RTX 5070 Ti, 16 GB GDDR7) running **single-worker sequential transcription (`model="turbo"`, `batch_size=1` by default)** with the full 32-layer `large-v3` Audio Encoder + 4-layer distilled Text Decoder (8x less GDDR7 decoder weight traffic per token, achieving **63x–99x real-time** speed and outperforming `large-v3` on gold-standard WER when paired with `TranscriptPostProcessor`; see [docs/design/asr_architecture_benchmarks_2026-11-13.md](docs/design/asr_architecture_benchmarks_2026-11-13.md) for the Parakeet-TDT ONNX CPU/GPU & hybrid cascade comparison).
  - **1-Slot Lookahead CPU Prefetch Pipeline & Ryzen 7 9800X3D Tuning (`cpu_threads=8`)**: Overlaps Talk $N+1$'s CPU-bound 16 kHz audio decoding, Silero VAD speech chunk detection, 128-bin log-Mel spectrogram STFT (`Transcriber.prepare_audio`), and VBR1 seek table scanning (`TranscriptionPipeline.prefetch_file`) in a background thread while the GPU is executing Talk $N$'s ASR pass, eliminating the ~7.7s inter-talk CPU stall with 100% bit-for-bit output parity.
  - In-memory waveform caching for zero-disk acoustic profiling and speaker attribution.
  - Teacher-specific persistent prompt steering with scoped monastic profiles and title-enriched Pāḷi lexicon conditioning (`--prompt-mode persistent` default, reversible via `--prompt-mode initial_only`), plus Stage 2a suspect-span `large-v3` Pass 2 refinement (`--refine-spans` and `python main.py refine --run`) protected by formula-aware triage, pause-safe clause boundaries, chant-aware dynamic prompting, and hardened Pass 2 validation guardrails (malformed mega-tokens, canonical formula-regression, low-prob OOV degradation, raw-comma prompt-leakage, YouTube hallucination, repetition-loop with 3× *Namo Tassa* homage exemption, non-Latin script, and token-truncation guards) with rejection-reason telemetry; see [docs/design/asr_pali_accuracy_roadmap_2026-12-07.md](docs/design/asr_pali_accuracy_roadmap_2026-12-07.md).
  - Live interactive CLI progress bar (`TranscriptionProgressBar`) reporting real-time factor (RTF), percentage, elapsed/total audio time, ETA, turn count, and recognized speech snippets.
- **Era-Tagged Voiceprint Gallery & Continuous Diarization (`speechbrain/spkrec-ecapa-voxceleb`)**:
  - 192-d ECAPA-TDNN embeddings cataloging monastics across eras (`1997_2003`, `2004_2014`, `2015_2026`) with historical recording year detection (`extract_recording_year`) to handle backfilled audio uploads.
  - **In-Memory Pre-Normalized Voiceprint Cache & Batched GPU Slice Encoding**: `VoiceprintDatabase` caches pre-normalized reference embeddings in RAM (auto-invalidating on insert or file modification, eliminating ~6,000 SQLite disk queries per talk), while `SpeakerEncoder.encode_waveforms_batch` and `SpeakerAligner` deduplicate and batch matching-length audio slices on GPU with single-pass CPU synchronization.
  - Outlier-resistant composite voiceprint scoring (`_compute_teacher_composite` / `score_speaker`) with gallery cluster pruning to eliminate single-sample acoustic spikes.
  - Candidate-aware hysteresis and isolated turn smoothing (`_smooth_isolated_turns`) to eliminate false third-party teacher flips on solo talks while preserving genuine secondary speakers (such as archival tape narrators and audience Q&A).
  - Word-level conversational pause change-point detection: splits multi-speaker exchanges grouped by ASR at natural speech pauses ($\ge 0.45\text{s}$) while preserving pristine Whisper text on un-split turns and adhering word punctuation tokens.
- **Buddhist Reference Terminology Editor & Canonical Authority Documents**:
  - 6,167 canonical Pali entries & multi-word phrases covering doctrinal concepts, Tipiṭaka text titles, and Vinaya monastic law across Theravada traditions (with local `dpd.db` enrichment; 2,482 curated baseline if built without `dpd.db`).
  - Non-destructive context-aware phrase disambiguation (using non-consuming lookaheads for multi-word misrecognitions like `vassa`, `jhana`, `nimitta`, `yoniso manasikara`, `noble eightfold path`, `patimokkha`, and `Rains Retreat`), generalized articulatory accent-folding Pāḷi formula & Nikāya title matching (`PaliFormulaMatcher` handling British/Australian and Thai-forest pronunciation shifts such as `l`/`r`, final `-ng`/`-m`, voicing/aspiration, and split/fused tokens including split-tail `namasa amin` -> `namassami` across *Namakkāra*, *Buddham Dhammam Sangham namassami*, *Ratanattayam namassami*, and Triple Refuge chants, plus `NikayaTitleCorrector` in [formula_matcher.py](deeper_dhamma/formula_matcher.py)), and sutta-number-anchored title correction (`DpdSuttaCitationCorrector`), backed by modular, reversible `DpdPhoneticPolicy` and `DpdValidVocabularyGuard` ([dpd_guard.py](deeper_dhamma/dpd_guard.py)) protecting valid Pāḷi forms and monastic names during post-processing, plus a live CLI progress bar with ETA on `python main.py postprocess --run`.
  - Automated word-timing array synchronization (`_sync_word_timings`) maintaining 1:1 parity with binary synchronization BLOBs (`words/<id>.bin`) when multi-word misrecognitions are merged into canonical tokens.
  - Deterministically compiled from pristine local upstream sources (`databases/sources/`) with authentic external links (`source_url`) and mirrored offline verification copies (`dist/sources/`, excluding local-only `dpd.db*`).
  - Five bitstream-verified offline authority reference texts stored with SHA-256 integrity hashes:
    1. *Bodhi & Sujato Glossary* (1,052 terms comparative concordance table)
    2. *Brahmali Vinaya Piṭaka* (1,309 terms monastic law table)
    3. *Ajahn Brahm Meditation & Dhamma Glossary* (55 terms extracted from *The Word of the Buddha*, BSWA 2024 PDF)
    4. *SuttaCentral Tipiṭaka Canon* (216 canonical basket/nikāya names and DN/MN sutta titles)
    5. *Digital Pāḷi Dictionary (DPD)* (`v0.4.20261124`, CC BY-NC-SA 4.0; `+2,356` SN/AN/KN Tipiṭaka suttas and `+1,329` canonical EBT headwords & proper names compiled locally when `databases/sources/dpd.db` is present, skipped gracefully otherwise)
  - Greedy multi-word phrase highlighting and phrase-level audio seeking (`Majjhima Nikāya`, `Sabbāsava Sutta`, `yoniso manasikara`, etc.) in the live Lexicon Companion.
  - Canonical dictionary normalization in standard Latin Pali (`jhana`, `samadhi`, `anatta`, `Bodhinyana`, `Rains Retreat`).
  - Inlines structured audit changelogs into episode metadata.
- **Dynamic Serverless Web Application (SQLite WASM & REST)**:
  - **Live Production Deployment**: Hosted at [https://deeperdhamma.com/](https://deeperdhamma.com/) (GitHub Pages on `gh-pages` branch) with automated HTTP/HTTPS forwarding from `deeperdhamma.net`.
  - **Home Landing View (`#home`)**: Opens on the Home overview tab with quick-navigation cards to Search, Archive, Bookmarks, and Pali Lexicon, while supporting direct shareable routes (`#search`, `#browse`, `#talk/<id>`) and global `Ctrl+K` / `/` search shortcuts that automatically switch to Search.
  - 100% dynamic, on-demand querying directly from SQLite (zero hardcoded HTML).
  - **Sharded PWA Bundle, Continuous Background Sync & Blocking Load Overlay**: Compiles the static database into `<50 MB` gzipped shards (`core.db.gz`, `talks_1..4.db.gz`, `words_1..4.db.gz`, `db_manifest.json`) with deterministic SHA-256 episode-ID shard routing (`_assign_balanced_shards`, preventing cross-deploy shard migration), continuous background downloading of all `talks_1..4` and `words_1..4` shards across both OPFS (`streamFetchAndImportToOpfs`) and IndexedDB fallback (`cacheOnly` zero-RAM IDB caching + `storage: 'opfs' | 'idb'` metadata isolation), exponential-backoff retries with `online`/`resume_sync` wakeups, foreground preemption & in-flight shard promotion (`shardInFlight`, `preemptBackgroundShardDownloads`), bounded LRU handle eviction, `cachedShardIds`-driven transcript auto-recovery + `Retry` UI for transcribed talks during shard updates, worker crash recovery, a full-screen blocking loading overlay (`#app-loading-overlay`) that displays immediately only when a clicked talk's shard is not yet cached (opening cached talks with zero popup), `fullOfflineReady`-gated `"Offline PWA ready"` status, and a non-blocking progress strip (`#global-load-bar`) for progressive word-timings enrichment.
  - **Stopword-Aware FTS5 Search, BM25 Ranking & 50-Result Pagination**: Preserves stopwords in Tier 1 exact-phrase queries (`"mindfulness of breathing"`), strips stopwords from Tiers 2–6 fallback expansions and sentence highlighting, ranks episodes by BM25 + hit density (`Best Match` default), and paginates search/filter views at 50 talks per page (`#search-pagination`) while keeping full multi-page Filtered Archive exports.
  - **`100dvh` CSS Grid App Shell & Mobile-Locked Chrome**: Separates `<aside class="app-sidebar">`, independently scrollable `<main class="app-main">`, and docked `<footer class="audio-player-bar">` into non-overlapping grid regions (`260px` desktop, `76px` tablet, stacked top/middle/bottom on `<= 600px` mobile; compact `.track-details` always stacked cleanly above player controls) so browser dynamic toolbars or viewport zoom never push navigation, Word Sync controls, or the audio player bar off screen.
  - **Material Symbols Playbar Controls & Offline Font Fallback**: Uses Google Material Symbols Outlined (`skip_previous`, `fast_rewind`, `play_arrow`/`pause`, `fast_forward`, `skip_next`) with a self-hosted `material_symbols_outlined.woff2` `@font-face` fallback pre-cached by `svc_worker.js` and exported to `dist/fonts/` for offline PWA resilience; Next/Previous Talk controls automatically synchronize the active transcript drawer when viewing a talk.
  - **Deterministic Word Sync, `O(1)` VBR MediaSource Seeking & `Xing -> Info` Fallback**: Synchronously parses attached `words_blob` timings on drawer open (`WordSync.prepareEpisodeSync`), drives `VBR1` episodes on MSE-capable browsers through $O(1)$ MPEG frame-aligned HTTP `Range` + `MediaSource` chunked streaming (`streamMode = 'mse_vbr'`, `seekOffset = 0.0`, `<1 MB` transferred per jump) with automatic downgrade to client-side `Xing` → `Info` progressive `Blob` neutralization (`'patched_blob'`) on Firefox/Safari or non-206 servers, and coordinates clicks, scrubber seeks, frame-accurate player clock ticks (`onClockTick` + pause sync), `wordIdx`-locked Lexicon Companion tracking, and unobstructed reading-zone scrolling through a unified monotonic `WordSync.beginSeek()` / `scrollToElement()` pipeline.
  - Diacritic-insensitive real-time search filtering across all lexicon terms and authority documents.
  - **Multi-Faceted Browse Filtering & Shareable Catalog Views**: Filter the transcribed archive in Browse Talks (`#browse`) by multiple monastics with `Any (OR)` or co-taught `All (AND)` matching (exact slug/token resolution avoiding `Ajahn Brahm` / `Ajahn Brahmali` substring collisions), groupable years with decade presets and custom spans, diacritic-insensitive title filtering (`MN`, `MN OR DN`, `-exclude`, `"phrase"`, and `Whole Word` boundary matching for codes like `AN` with live match highlighting), talk length presets and custom minute bounds, Sutta collection (`MN`, `DN`, `SN`, `AN`, `KN`) and talk format facets (`Retreat`, `Non-Retreat`, `Q&A`, `Meditation`, `Workshop`, `Co-taught`, `Bookmarked Only`), recorded-year sorting, removable filter chips, URL-hash persistence (`#browse?...`), and filtered ZIP archive exports.
  - Live audio companion highlighting Pali terms dynamically during playback (`280px` right sidebar on `> 1100px`, sticky bottom sheet on `<= 1100px` so main transcript width stays wider than the companion panel; clicking a companion card scrolls smoothly to the spoken occurrence and auto-minimizes the sheet on `<= 1100px`).
  - Full browser Back and Forward history support (`popstate` SPA history routing) without interrupting audio streaming.
  - Universal shareable URLs for text messages and email: supports hashes (`/#talk/pb28113880`), query parameters (`/?talk=pb28113880`), and clean server paths (`/talk/pb28113880`).
  - Precision timestamp links (`?t=125` or `?t=2m05s` or `?t=02:05`): automatically scrolls to the turn, highlights the speech segment, and starts playback at that exact second.
  - **Sticky Transcript Toolbar, Mobile Bottom Sheet & Triple-Option Word Sync (`Off | On | Track`)**:
    - Full-width glassmorphic sticky header (`#transcript-sticky-toolbar`) locks at `top: 0` inside `<main>` across all viewports (with secondary actions collapsed behind `#btn-toggle-toolbar-actions` by default), while `#transcript-lexicon-companion` stays sticky at `bottom: 0` via CSS Grid row spanning (`display: contents` on `.transcript-layout-container`) on `<= 1100px` so it expands upward cleanly even on short mobile screens.
    - Global in-memory state (`WordSync.mode`) with three dedicated operational modes:
      - **`Off`**: Completely disables word-level highlight tracking.
      - **`On`**: Highlights active words in real time with audio playback; preserves 100% manual scroll control.
      - **`Track`** (default): Seamless teleprompter auto-scrolling on `#main-content` that continuously interpolates vertical reading progression across each spoken line with sub-pixel damping, smoothly gliding upward without jarring line-break jumps. Temporarily yields to manual user touch/wheel interaction with automatic resumption.
  - Deterministic zero-loss sentence scanner (`splitSentences`) in WordSync: preserves internal decimals (`6.15`, `5.30`, `3.14`), spaced dots (`6 .15`), quotes, and abbreviations without regex backtracking or dropping DOM tokens, guaranteeing 100% word-highlight synchronization.
  - **Atomic Service Worker Versioning & Network-First Navigation**:
    - Pre-rendered Service Worker (`svc_worker.js`) stamped with dynamic Unix build version (`deeper_dhamma_shell_{timestamp}`), automatically rotating caches and purging obsolete assets across builds.
    - Online Network-First navigation with 1.2s timeout fallback ensures browser refreshes (`Ctrl+R` / `F5`) always serve the freshest application shell while guaranteeing 100% offline PWA resilience.
    - Defensive DOM null guards across all drawer elements and in-app 1-click OPFS cache recovery button (`window.resetDeeperDhammaCache()`).
  - **Atomic Background Database Hot-Swap & Zero-Disruption Sync**:
    - **Instant Startup**: Immediately deserializes and mounts cached IndexedDB snapshot so UI loads with 0ms latency.
    - **Background Probing & Size Verification**: Range probes compare both version header and total byte length (`Content-Range`), invalidating poisoned or stale caches automatically.
    - **Atomic Integrity Verification Gate**: Downloads candidate database in the background without affecting the running session; validates SQLite magic header and test-deserializes in an isolated instance before touching IndexedDB.
    - **In-Memory Hot-Swap**: Atomically replaces active SQLite connection (`db = candidateDb`) and dispatches `db_hot_swapped` event, allowing `app.js` to update talk counts, statistics, and search results seamlessly without a browser refresh.
    - **Fail-Safe Offline Retention**: If background downloads drop or fail, the active cached database remains 100% operational with zero user disruption.
  - **Local Bookmarks & Fluid Card Reordering Physics**:
    - Fast recall bookmarks stored locally with zero metadata bloat (persists only talk IDs in `localStorage`, querying SQLite on-demand with resilient fallback).
    - Dedicated Bookmarks tab (`#bookmarks-view`) with unread badge counter, dynamic reordering, and talk playback controls.
    - Sleek compact two-column card layout (<110px height, >50% space savings) with pinned left reorder rail, large finger-friendly touch targets (`min-height: 36px`), and immediate talk playback/download action strip.
    - Decoupled generic `CardPhysics` engine: ▲ / ▼ arrow buttons trigger simultaneous physical card exchange glide animations; pointer/touch drag-and-drop leaves an in-place ghost card while dragging a full-opacity elevated clone (with 240ms touch long-press support), guided by a glowing placement indicator line, and resolving with a multi-card FLIP drop animation that physically opens space and glides into position.
  - 1-click "Share Talk" and "Share Moment" (🔗) copy-to-clipboard buttons with toast feedback.
- **Offline-First Ancient India Interactive Map (`map/`, [map.deeperdhamma.com](https://map.deeperdhamma.com/))**:
  - **Self-Contained Spatial & Canonical SQLite WASM (`buddha_map.db.gz`)**: Deterministically compiled via `deeper_dhamma/build_map.py` (`schema_version=3`) from `C:\buddhism\map\` and bundled alongside self-hosted Leaflet (`map/vendor/`), Material Symbols font, Network-First Service Worker (`map/svc_worker.js`, fresh cache version on `static_only` rebuilds), IndexedDB snapshot caching, and automated versioned archiving in `C:\bswa\site_data\map\`.
  - **Chronological Path, 45 Vassas & Localized Suttas**: Traces Gotama Buddha's life across `6` phases (`65` stops, ages `0–80`) and all `45` rains retreats (*vassas*) with explicit `source_stratum` and `sequence_certainty` tagging (`Canon Only` / `All Sources`), `205` sites (`high`/`medium`/`low` confidence), `27` Mahājanapadas/republic polygons, `6` documented routes, `10` canonical river centerlines (including upper West Rapti / Aciravatī past Sāvatthī and Manasākaṭa), and `1,874` Sutta & Vinaya links (`1,863` opening settings + `11` tagged biographical mentions; `1,860` unique texts) cross-linked to Deeper Dhamma and SuttaCentral. Refined in December 2026 via Bhante Kimbila and the BSWA Articles and Transcriptions Team's canonical review (`81` corrections and `26` newly pinned settings).
  - **Docked Atlas Shell, Light/Dark Theme & Smooth Camera-Followed Walk**: Defaults to an illustrated **Light** (Manuscript) cartographic palette with a **Dark** toggle persisted locally, framed inside a non-overlaying grid shell (left explorer sidebar that expands to full viewport width on mobile with high-contrast burnt-amber active stop highlight and smooth `requestAnimationFrame` auto-scrolling, an **About & Acknowledgements** modal that expands full-screen on mobile, docked icon-only-on-mobile topbar combining layer toggles & view actions, unobstructed map stage with center-preserving resize on panel collapse/expand, docked collapsible right/bottom detail panel sitting directly above the timeline footer with persistent toggle state, full-body scrolling on mobile & responsive `Location Confidence:` / `Loc. Conf:` badges, and bottom timeline bar). Displays seamless horizontal world-wrapped (`[-720°, +720°]`) DEM elevation contours feathered into high-detail South Asia foothills, ocean bathymetry shelves (`-200m` / `-1,000m` / `-3,000m`), Himalayan glaciers, mountain ridges & peaks, `508` tributary rivers, direct river & region calligraphy, a Dharmacakra compass rose, optional online physical terrain relief, zoom-tiered site/city labels, batched per-pane `L.canvas()` (`padding: 0.65`, `pointer-events: none` on background layers) paired with `L.svg()` interactive primary rivers, dotted routes, and enlarged site hit targets plus interactive Tier-1 city labels (`clickTolerance: 8`), continuous fractional touch/wheel zoom (`zoomSnap: 0`) with 60 FPS wheel inertia that zooms centered on the active walking dot during playback, 10% vertical pan clamping past top/bottom map edges, single-source path geometry shared across timeline & route views using the same corridor-fanned curve algorithm with uniform trail styling across eras, isolated single-route inspection with active card highlighting, and `requestAnimationFrame` dot-by-dot path walking that centers and pans the camera smoothly along the curve.
- **Lossless On-Demand Format Generation & Content-Driven Transcript Versioning**:
  - Generates Markdown (`.md`), Plain Text (`.txt`), SubRip (`.srt`), WebVTT (`.vtt`), or JSON (`.json`) on the fly directly from SQLite.
  - Tracks per-episode `transcript_version` (`v1`, `v2`, …), `transcript_updated_at`, and `content_sha256` across normalized segment content—incrementing only when a talk's transcript text or timings actually change.
  - Stamps `Episode ID` and `Transcript Version` metadata into exported headers, writes version-tagged filenames (`<id>_v<N>.<ext>` via CLI; `<yyyy-mm-dd>_<slug>_transcript_v<N>.<ext>` via Web UI), displays a version badge (`#drawer-version-tag`) in the transcript viewer, and includes a `manifest.json` inventory inside bulk `.zip` archive downloads.
- **Portable Universal Offline App (`offline`, GitHub Releases)**:
  - **Single Portable ZIP (`deeper_dhamma_offline_v<N>.zip`, ~459 MB)**: Packages Portal, Deeper Dhamma (`dd`), BSWA Podcast (`bp`), Ancient India Map (`map`), and all `words_*.db.gz` shards with deduplicated `app/shared/` assets (`fonts/`, `icons/`, `sources/`, `sqlite3.js`/`.wasm`) so users unzip once and run completely offline in their own browser.
  - **Zero-Dependency Cross-Platform Go Launchers (`launcher/`)**: Cross-compiles `start_deeper_dhamma_windows.exe` (`amd64`, `-H=windowsgui` console-free launch with a native Win32 System Tray icon), universal Fat Mach-O `start_deeper_dhamma_macos.app` (`arm64` + `amd64`, 16384-byte aligned), and `start_deeper_dhamma_linux` (`amd64`) plus a stdlib Python fallback (`start_deeper_dhamma.py`). Reads `app/sites.json` dynamically (with directory auto-discovery fallback so adding future subsites requires zero launcher recompilation), serves isolated loopback ports (`127.0.0.1:34266+`) with RFC 7233 `Range` (`206`), transparent `app/shared/` fallback, unextracted-ZIP guard, `/__offline_runtime.js`, `/__health`, and tokenized `POST /__shutdown` (**Stop Offline Server** button). On Windows, the tray icon supports per-monitor HiDPI (16/20/24/28/32/64 px icons rasterized from `app_icon_black.svg`), left-click to open Portal, right-click for dynamic `Open <Site>` entries + **Quit Deeper Dhamma**, and automatic light/dark taskbar tinting via `SystemUsesLightTheme` with live `WM_SETTINGCHANGE` updates. `python main.py offline --run` caches `.extracted_sha256` to skip redundant re-extractions during preview restarts.
  - **Offline-Local UI & Self-Hosted Fonts**: When `window.__OFFLINE_RUNTIME__.offlineLocal === true`, hides the portal download card, skips Service Worker registration and redundant ~1.1 GB OPFS/IDB background mirroring, self-hosts `Plus Jakarta Sans` and `Cinzel` WOFF2 subsets alongside Material Symbols (stripping Google Fonts links from offline HTML), defaults online ArcGIS map terrain tiles off, and shows a friendly toast when audio streaming is attempted offline.
  - **Content-Driven Incrementing Versioning & Evergreen Download URL**: Tracks the canonical release version and normalized `content_sha256` in Git via `deeper_dhamma/offline_version.json` — versions (`v1`, `v2`, …) only increment when packaged site files, DB content, or launcher code actually change. Publishes each version to GitHub Releases (`offline-v<N>`) with its exact unique filename and exposes an evergreen redirect page at [deeperdhamma.com/download/](https://deeperdhamma.com/download/).

## Unified CLI Commands

The entire application runs through `python main.py` with standard subcommands:

```powershell
# 1. Full-Text Search across the archive (<5ms latency)
python main.py search "hindrances OR obstacles"

# 2. Transcribe Audio (single file, specific year, series, or full archive across MP3/M4A/etc.)
python main.py transcribe --file C:\bswa\podcast\deeperdhamma\2001\standalone\2001-08-15_the_five_hindrances_ajahn_brahm_15_august_2001.mp3
python main.py transcribe --year 2001 --limit 5
python main.py transcribe --all                 # Transcribe all pending archive talks (MP3 & M4A)
python main.py transcribe --id pb10484679 --refine-spans  # Stage 2a suspect-span large-v3 Pass 2 refinement
python main.py transcribe --id pb10484679 --prompt-mode initial_only  # Roll back to legacy window-0 prompt
python main.py transcribe --check-updates     # Explicitly check Hugging Face for model updates

# 2b. Surgically Refine Suspect Audio Windows In-Place (large-v3 Pass 2)
python main.py refine --run --dry-run          # Preview suspect windows & GPU ETA (CPU-only, read-only)
python main.py refine --run --residual-only    # Refine talks with known residual Pali distortion markers first
python main.py refine --run --sutta-only       # Refine sutta-titled talks (skips already-refined episodes)
python main.py refine --run --id pb5847689     # Surgical Pass 2 refinement on a single talk

# 2c. Re-Run Non-Destructive ASR Post-Processing on Stored Database Transcripts
python main.py postprocess --run --dry-run    # Preview stutter dedup, collocations, and lexicon updates
python main.py postprocess --run              # Apply non-destructive post-processing across stored talks
python main.py postprocess -r --year 2006     # Re-process talks for a specific year or --id pbXXXX

# 2d. Compare Transcript Snapshots & Audit Regressions (Read-Only)
python main.py diff --list                                           # List archived snapshots in C:\bswa\site_data\
python main.py diff --run --check-words                              # Diff latest snapshot vs. live DB (+ words_blob/VBR1 parity)
python main.py diff --run --base 2026-12-07_v1796671399 --target live --check-words  # Diff specific baseline vs. live
python main.py diff --run --id pb28872214 --json diff_report.json   # Inspect one talk and export JSON audit report

# 3. Export Transcripts on demand
python main.py export --list
python main.py export --id pb28113880 --format md
python main.py export --year 2001 --format vtt --output-dir exports/2001_vtt/
python main.py export --all --format md --output-dir exports/all_markdown/

# 4. Manage Voiceprints Gallery & Resolve Unknown Speakers
python main.py voiceprints --list            # Inspect current reference voiceprints
python main.py voiceprints --rebuild         # Rebuild gallery from audio archive
python main.py voiceprints --inspect-unknown # Inspect unknown audio and associate discovered teachers in SQLite DB

# 5. Dashboard Status & Coverage
python main.py status -a                     # Full dashboard (summary, year, teacher tables)
python main.py status -t                     # Monastic teacher coverage breakdown

# 5. Query & Search Canonical Buddhism Lexicon (SuttaCentral Bodhi/Sujato & BSWA Brahm/Brahmali)
python main.py lexicon --lookup jhana
python main.py lexicon --search "breathing mindfulness stillness"

# 6. Autonomous Self-Correction & Synthetic Reference Curation
python main.py curate --list            # List verified references and pending candidates
python main.py curate C:\bswa\podcast\deeperdhamma\1997\1997_9_day_retreat\1997-05-23_...mp3 --duration 300 --auto-approve
python main.py curate --approve 1997-05-23_1997_9_day_retreat_day_01_part_2_the_method_for_jhana_ajahn_brahmavamso

# 7. Evaluate Accuracy against Gold-Standard Transcripts
python main.py benchmark --run --duration 300
python main.py benchmark --run --duration 300 --refine-spans

# 8. Sanity Test
python main.py test --run

# 9. Sync Audio Catalog & Downloader
python main.py sync --year 2026

# 10. Transcription Progress & Archive Availability Status
python main.py status --all             # Full dashboard (summary, year breakdown, teacher breakdown)
python main.py status --summary         # High-level archive, catalog & transcription summary
python main.py status --years           # Year-by-year availability and transcription status table
python main.py status --teachers        # Monastic teacher breakdown
python main.py status --pending -y 2001 # List audio files in archive ready to be transcribed
python main.py status --completed       # List already transcribed talks in database

# 11. Static Web Application, Map & Multi-Site Pipeline (Zero-Backend Serverless)
python main.py web --build              # Compiles sharded core/talks/words SQLite WASM bundle & static site into dist/
python main.py web --build --site map   # Compiles buddha_map.db, buddha_map.db.gz & map/ static bundle into dist_sites/map/
python main.py web --build --site all   # Compiles Portal, DD, BP, Map & updates versioned offline ZIP + synced portal checksum
python main.py web --build-static --site all # Refreshes static assets across all 4 sites & updates offline ZIP if changed
python main.py web --run                # Preview static site with native HTTP Range support
python main.py web --run --site all     # Preview all 4 sites locally (portal :34266, dd :34267, bp :34268, map :34269)
python main.py web --build --run        # Compile and immediately preview
python main.py web --deploy             # Compiles & deploys dist/ directly to GitHub Pages (deeperdhamma.com)
python main.py web --deploy --site all  # Deploys dd, bp, map -> offline-v<N> GitHub Release -> portal last
python main.py web -r --port 8080       # Custom port or output directory

# 11b. Portable Universal Offline App (ZIP + Go Launchers)
python main.py offline --build          # Cross-compiles launchers & builds deeper_dhamma_offline_v<N>.zip into dist_offline/
python main.py offline --run            # Extracts latest built offline ZIP & launches it in your default browser
python main.py offline --deploy         # Publishes offline-v<N> ZIP + .sha256 to GitHub Releases via 'gh'

# 12. Local Static Preview Server (Stdlib HTTP with RFC 7233 Range Support)
python main.py serve --run              # Serve static bundle on http://127.0.0.1:34266
python main.py serve -r --port 34266    # Custom port (requires -r/--run to start)

# 13. Run Full Verification & Unit Test Suite (270 unit + 5 opt-in browser E2E tests)
python -m pytest                        # Execute all 270 default hermetic unit & integration tests
python -m pytest -m browser -v          # Execute the 5 consolidated Chrome/Firefox browser E2E tests
pytest --cov=deeper_dhamma              # Generate full code coverage report
```

## Directory Structure

```text
deeper_dhamma/
├── main.py                     # Unified CLI entry point
├── pyproject.toml              # Modern Python package configuration
├── databases/                  # Centralized SQLite databases directory
│   ├── readme.md               # Architecture & lifecycle documentation
│   ├── sources/                # Pristine upstream authority documents (JSON, HTML, PDF)
│   ├── authoritative_ebt_compounds.db # Authoritative EBT compounds & phrase rules
│   ├── buddhism_lexicon.db     # Master SQLite Lexicon (SuttaCentral & BSWA authorities)
│   ├── dhamma_transcripts.db   # Canonical SQLite domain warehouse & FTS5 search index
│   ├── pipeline_state.db       # Local operational state (normalized archive_roots/archive_files/episode_states FK schema)
│   └── voiceprints.db          # Reference speaker embeddings gallery
├── deeper_dhamma/              # Consolidated Python package
│   ├── config.py               # Model cache env vars, Windows CUDA DLLs & external archive path (C:\bswa\podcast\deeperdhamma, overridable via DEEPER_DHAMMA_ARCHIVE_DIR)
│   ├── cli.py                  # Subcommand router
│   ├── build_lexicon.py        # Deterministic lexicon compiler from databases/sources/
│   ├── build_map.py            # Deterministic Ancient India Map SQLite compiler from C:\buddhism\map\
│   ├── catalog.py              # Monastic catalog & era determination
│   ├── audio.py                # FFmpeg/soundfile decoding, resampling & multi-format discovery
│   ├── encoder.py              # SpeechBrain ECAPA-TDNN embeddings
│   ├── voiceprints.py          # SQLite voiceprints vector gallery
│   ├── profiler.py             # Acoustic clustering & multi-speaker profiling
│   ├── asr.py                  # faster-whisper turbo / large-v3 ASR
│   ├── prompt_policy.py        # Modular persistent per-window & title-enriched prompt policy
│   ├── span_refine.py          # Opt-in Stage 2a suspect-span large-v3 Pass 2 refiner
│   ├── refine.py               # Surgical in-place archive Pass 2 refiner (episode_raw_asr -> DB)
│   ├── diff_audit.py           # Read-only corpus progress & regression diff auditor (main.py diff)
│   ├── aligner.py              # Speaker assignment & monologue fast-path
│   ├── postprocess.py          # Modular ASR post-processor (stutter dedup, collocations, phonetic)
│   ├── formula_matcher.py      # Articulatory accent-folding Pali chant & Nikaya title matcher
│   ├── dpd_guard.py            # Modular, reversible DPD phonetic policy & valid-Pali guard
│   ├── lexicon.py              # BuddhismLexiconDatabase interface & FTS5 search
│   ├── terminology.py          # Context-aware Buddhist lexicon normalizer & audit tracking
│   ├── self_correction.py      # Dual-pass prompt steering & anti-drift guardrail engine
│   ├── calibration.py          # VBR stream seek calibration & in-memory Xing->Info neutralization
│   ├── storage.py              # Unified SQLite archive & on-demand generators
│   ├── pipeline.py             # End-to-end TranscriptionPipeline orchestrator
│   ├── downloader.py           # Podbean RSS feed sync
│   ├── curation.py             # Reference transcript curation & audit review
│   ├── benchmark.py            # Gold-standard accuracy benchmarks
│   ├── export_web.py           # Static site, Portal, Map & SQLite WASM bundle compiler
│   ├── offline_bundle.py       # Portable universal offline ZIP builder, Go cross-compiler & gh release publisher
│   ├── offline_version.json    # Git-tracked content-driven offline release version & content_sha256
│   └── web/                    # Frontend assets, views & Web Worker
│       ├── static/             # CSS, app.js, word_sync.js, db_client.js, db_worker.js, sqlite3.wasm
│       └── views/              # Static HTML templates (index.html, portal.html)
├── launcher/                   # Zero-dependency offline local micro-server launchers
│   ├── go.mod                  # Go stdlib module (no external dependencies)
│   ├── main.go                 # Dynamic multi-port loopback server (app/sites.json), Range/206, shared fallback & shutdown
│   ├── tray_windows.go         # Zero-CGO Win32 tray icon, HiDPI sizing, light/dark auto-tint & WM_SETTINGCHANGE refresh
│   ├── tray_other.go           # Non-Windows tray no-op stub
│   ├── tray_windows_test.go    # Go unit tests for dark/light PNG tinting, HICON loading & theme lookup
│   ├── tray_icon*.png          # Embedded 16/20/24/28/32/64 px tray icons rasterized from app_icon_black.svg
│   ├── platform_windows.go     # Windows browser launch & Win32 unextracted-ZIP MessageBox guard
│   ├── platform_other.go       # macOS/Linux browser launch & fatal alert helper
│   └── start_deeper_dhamma.py  # Zero-dependency Python 3 fallback launcher
├── map/                        # Offline-first Ancient India Interactive Map frontend (Leaflet + SQLite WASM)
│   ├── index.html              # Non-overlay docked Atlas shell (header, stage, detail aside & timeline footer)
│   ├── style.css               # Light/Dark CSS variables, docked grid layout & icon-compact mobile UI
│   ├── app.js                  # Atlas controller, layer toggles, Light/Dark UI sync, route selection state & deep-link routing
│   ├── map_engine.js           # Wrapped Canvas vector layers, 10% vertical pan limits, real-time SVG wheel zoom & dot-centered walk animation
│   ├── timeline_player.js      # Rhythmic Walk Path timeline player and speed controls
│   ├── detail_panel.js         # Persistent collapsible Stop, Vassa, Place, Polity & localized sutta inspector
│   ├── map_db.js / map_db_worker.js # SQLite WASM + IndexedDB spatial/FTS5 worker bridge
│   └── vendor/                 # Self-hosted Leaflet JS/CSS
├── tests/                      # Hermetic Unit Suite & Opt-In Browser E2E Suite (270 unit + 5 browser E2E tests)
│   ├── conftest.py             # Production dist/ mutation guard, session NLP fixtures & synthetic VBR MP3
│   ├── test_cli.py             # CLI parser, "One Obvious Way" flags, subcommands & main.py dispatch
│   ├── test_audit.py           # Ghost files, temp fragments, html error pages, archive cleanup
│   ├── test_benchmark.py       # Precision, recall, F1, and sequence-aligned WER evaluation
│   ├── test_catalog.py         # Era determination, teacher matching, clean slugging, dates
│   ├── test_status.py          # Duration formatting, progress bars, catalog & archive metrics
│   ├── test_storage.py         # PipelineStateDatabase & TranscriptDatabase FTS5/CRUD/exports
│   ├── test_profiler.py        # Fast acoustic pre-analysis, single & multi-speaker clustering
│   ├── test_postprocess.py     # Stutter dedup, Pali collocations, phonetic correction & raw ASR safety
│   ├── test_curation_and_self_correction.py # Curation slugs, false friends, anti-drift guardrails
│   ├── test_audio_utils.py     # get_audio_info, load_audio_segment, multi-format discovery, checks
│   ├── test_export_web.py      # Sharded SQLite WASM DB compilation, PRAGMA user_version, search_vocab
│   ├── test_pipeline_integrity.py # Voiceprint scoring, turn smoothing, Pali terminology
│   ├── test_transcription_progress.py # Progress bar, CPU prefetch lookahead, prepare_audio
│   ├── test_lexicon_view.py    # BuddhismLexiconDatabase, core/all pagination, FTS5
│   ├── test_dpd_guard.py       # Reversible DPD phonetic policy & valid-Pali vocabulary guard
│   ├── test_formula_matcher.py # Accent-folding Pali formula, Nikaya & Rains Retreat tests
│   ├── test_downloader.py      # Feed sync, ID3 preservation, parity audit & broken-header repair
│   ├── test_stream_seek_calibration.py # VBR1 seek trailer generation & in-memory Xing patching
│   ├── test_prompt_policy.py   # Stage 1b persistent hotwords, sutta regex & scoped teacher tests
│   ├── test_span_refine.py     # Stage 2a triage, context prompts, bounded propagation & splicing tests
│   ├── test_refine.py          # Surgical archive refine dry-run, in-place commit & provenance tests
│   ├── test_diff_audit.py      # Snapshot resolution, progress/regression scoring & CLI diff tests
│   ├── test_map_site.py        # Buddha map DB compiler, static export & portal integration tests
│   ├── test_offline_bundle.py  # Go cross-compile, universal Mach-O, dedup ZIP, launcher E2E & release tests
│   └── test_browser_e2e.py     # Consolidated Chrome & Firefox E2E tests (opt-in via `pytest -m browser`)
├── docs/
│   ├── design/                 # Pipeline architecture & ASR benchmark specifications
│   └── troubleshooting/        # Modular troubleshooting guides (VBR sync, SW caching, etc.)
└── benchmarks/
    └── reference_transcripts/  # Verified word-for-word human reference transcripts
```

