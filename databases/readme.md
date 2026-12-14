# Deeper Dhamma Centralized Databases (`databases/`)

This directory centralizes all SQLite databases utilized by the BSWA Deeper Dhamma AI Speech Transcription, Diarization, and Search Suite.

```text
databases/
├── sources/                            # Pristine local copies of upstream authority documents (mirrored to dist/sources/)
├── authoritative_ebt_compounds.db      # Authoritative EBT doctrinal compounds & phonetic rules (data tier, tracked in Git)
├── buddhism_lexicon.db                 # Master compiled Pali terminology, canonical phrases, translations & phonetic rules
├── dhamma_transcripts.db               # Canonical transcripts archive & FTS5 search index (pure domain data)
├── pipeline_state.db                   # Local ingestion state: archive filepaths & error tracking (excluded from web)
├── voiceprints.db                      # Reference speaker embeddings gallery (ECAPA-TDNN)
└── readme.md                           # Architecture, lifecycle & separation rationale
```

---

## Why Separate Database Files? (Architecture & Rationale)

While consolidating these files under a single `databases/` folder makes discovery, backup, and inspection intuitive, keeping them as **distinct SQLite database files** (five total, including the EBT compounds data store) is a deliberate architectural decision based on the following factors:

```text
+-------------------------------------------------------------------------------------------------------------+
|                                             LIFECYCLE SEPARATION                                            |
+-------------------------------------------------------------------------------------------------------------+
|                                                                                                             |
|  [buddhism_lexicon.db]       [voiceprints.db]           [dhamma_transcripts.db]     [pipeline_state.db]     |
|  - Role: Reference Asset     - Role: Gallery Cache      - Role: Domain Warehouse    - Role: Local Ops State |
|  - Mutability: Static/Read   - Mutability: Rebuilds     - Mutability: High Writes   - Mutability: Local Ops |
|  - Git: TRACKED IN GIT       - Git: IGNORED             - Git: IGNORED              - Git: IGNORED          |
|  - Web: Merged to dist/      - Web: EXCLUDED            - Web: Merged to dist/      - Web: EXCLUDED         |
|                                                                                                             |
+-------------------------------------------------------------------------------------------------------------+
```

### 1. Version Control & Distribution Boundary
* **`buddhism_lexicon.db`** represents verified doctrinal reference data (SuttaCentral Bodhi/Sujato translations and BSWA teaching terminology). It is **tracked directly in Git** (explicitly allowed in `.gitignore`) so that any clone of the repository immediately possesses the full Buddhist terminology engine without needing external setup.
* **`dhamma_transcripts.db`** and **`voiceprints.db`** are local generated runtime artifacts. Merging them into a single file would either bloat Git history with hundreds of megabytes of binary transcription churn or force the lexicon out of version control.

### 2. Acoustic Model Coupling
* **`voiceprints.db`** stores 192-dimensional floating-point embeddings produced by `speechbrain/spkrec-ecapa-voxceleb`.
* If the underlying embedding encoder is upgraded or swapped in the future, the gallery can be cleared and rebuilt (`python main.py voiceprints --rebuild`) without migrating or risking the transcribed text in `dhamma_transcripts.db`.

### 3. Write Contention & Lock Isolation
* SQLite uses database-level write locks (even in WAL mode, there is only one concurrent writer).
* During long-running batch transcription runs, `dhamma_transcripts.db` is continuously writing segments and synchronizing FTS5 index tables.
* Keeping `buddhism_lexicon.db` and `voiceprints.db` separate guarantees that term lookups, phonetic regex checks, and speaker verification queries never block or wait on transcription write transactions.

### 4. Blast Radius & Fault Tolerance
* A crash, WAL recovery event, or corrupt index rebuild on `dhamma_transcripts.db` leaves the reference lexicon and speaker gallery completely intact.
* Users can purge, reset, or export the transcript archive independently.

---

## Database Overview & Schemas

### 1. `buddhism_lexicon.db` & `databases/sources/`
* **File:** `databases/buddhism_lexicon.db` (~4.0 MB with DPD enrichment; ~1.25 MB baseline)
* **Local Upstream Archive:** `databases/sources/` (mirrored into `dist/sources/` during `python main.py web --build`, excluding local-only `dpd.db*`)
* **Status:** Tracked in Git
* **Python Interface:** `deeper_dhamma.lexicon.BuddhismLexiconDatabase`, `deeper_dhamma.terminology.TerminologyEditor`, `deeper_dhamma.build_lexicon`
* **Key Tables:**
  * `terms`: 6,167 doctrinal, canonical text/sutta, & monastic Vinaya entries when local `databases/sources/dpd.db` is present (gracefully falls back to the 2,482 curated baseline if absent) with diacritics, plain Romanization, categories, foreign key `source_document_id`, per-item `source_url`, and teacher translation columns (`translation_bodhi`, `translation_sujato`, `translation_brahm`, `translation_brahmali`). Zero terms are hardcoded in Python; all entries are deterministically parsed from `databases/sources/` and `databases/authoritative_ebt_compounds.db` (enforcing strict architectural separation of code, source material, and data).
  * `phrase_rules`: Contextual phonetic correction rules that intercept Whisper ASR misrecognitions (loaded from `databases/authoritative_ebt_compounds.db`).
  * `source_documents`: 5 canonical offline authority reference documents when `dpd.db` is present (4 baseline otherwise) with local mirror path (`mirror_url`), raw content (`content_text`), zlib compression (`content_compressed`), and SHA-256 integrity hashes of the pristine source files:
    1. **Pali Glossary for Bhikkhus Bodhi and Sujato** (1,063 terms comparative concordance table; local source: `sources/suttacentral_bodhi_sujato_glossary.json`; canonical URL: `https://discourse.suttacentral.net/t/pali-glossary-for-bhikkhus-bodhi-and-sujato/12008`).
    2. **SuttaCentral Vinaya Piṭaka: Monastic Law of the Theravāda School** by Bhikkhu Brahmali (1,302 unique terms monastic law table; local source: `sources/suttacentral_brahmali_vinaya_glossary.html`; canonical URL: `https://suttacentral.net/edition/pli-tv-vi/en/brahmali/appendix-glossary`).
    3. **The Word of the Buddha: BSWA Glossary & Canonical Translations** by Ajahn Brahm (55 terms & canonical book titles parsed from `sources/bswa_word_of_the_buddha_2024.pdf`; canonical URL: `https://bswa.org/teaching/the-word-of-the-buddha-book/`).
    4. **SuttaCentral Tipiṭaka: Canonical Nikāyas & Discourses (DN & MN)** by Bhikkhu Sujato & Bhikkhu Bodhi (219 Piṭaka, Nikāya, and DN/MN sutta titles parsed from `sources/suttacentral_super_name_root.json`, `sources/suttacentral_super_name_en_sujato.json`, `sources/suttacentral_suttaplex_dn.json`, and `sources/suttacentral_suttaplex_mn.json`; canonical URL: `https://suttacentral.net/pitaka/sutta`).
    5. **Digital Pāḷi Dictionary (DPD) — EBT Headwords & Tipiṭaka Suttas** by Ven. Bodhirasa & DPD Contributors (`v0.4.20261124`, CC BY-NC-SA 4.0; `+2,356` SN/AN/KN Tipiṭaka suttas and `+1,329` EBT headwords/proper names parsed from local-only `databases/sources/dpd.db`, excluded from Git and `dist/sources/`, `mirror_url = ""`; canonical URL: `https://github.com/digitalpalidictionary/dpd-db`).
  * `v_terms`: SQL view joining `terms` with `source_documents` (`COALESCE(t.source_url, s.url) AS source_url`, `s.mirror_url AS source_mirror_url`) for zero-overhead client retrieval.
  * `fts_terms`: SQLite FTS5 virtual table for sub-millisecond full-text lexical search.

### 1b. `authoritative_ebt_compounds.db`
* **File:** `databases/authoritative_ebt_compounds.db` (~56 KB)
* **Status:** Tracked in Git
* **Python Interface:** `deeper_dhamma.build_lexicon.load_authoritative_ebt_compounds`, `deeper_dhamma.build_lexicon.load_standard_phrase_rules`, `deeper_dhamma.config.AUTHORITATIVE_EBT_COMPOUNDS_DB_PATH`
* **Key Tables:**
  * `ebt_compounds`: 36 authoritative Early Buddhist Text doctrinal compounds (e.g., `cittaviveka`, `kayaviveka`, `upadhiviveka`, `pitisukha`, `cittasankhara`) with teacher translations, `context_keywords`, `phonetic_variants`, and canonical SuttaCentral `source_url` links.
  * `phrase_rules`: 30 contextual regex substitution rules (`pattern`, `canonical_pali`, `category`, `explanation`, `context_requirement`) compiled into `buddhism_lexicon.db` for ASR disambiguation.

### 2. `voiceprints.db`
* **File:** `databases/voiceprints.db` (~324 KB)
* **Status:** Ignored by Git (rebuildable via `python main.py voiceprints --rebuild`)
* **Python Interface:** `deeper_dhamma.voiceprints.VoiceprintDatabase`, `deeper_dhamma.profiler.AcousticProfiler`
* **Key Tables:**
  * `speaker_gallery`: 155 acoustic reference segments. Stores 192-d ECAPA-TDNN embedding vectors (`BLOB`), teacher slug, display name, era (`1997_2003`, `2004_2014`, `2015_2026`), role, and time offsets.
  * `voiceprints`: Consolidated speaker embeddings table.

### 3. `dhamma_transcripts.db`
* **File:** `databases/dhamma_transcripts.db`
* **Status:** Ignored by Git (pure domain warehouse)
* **Python Interface:** `deeper_dhamma.storage.TranscriptDatabase`
* **Key Tables:**
  * `episodes`: High-level talk metadata (`id`, `title`, `date`, `year`, `primary_teacher`, `primary_display`, `identified_teachers`, `media_url`, `permalink`, `duration_sec`, `is_transcribed`, `is_multi_speaker`, `speaker_shares`, `terminology_changelog`, `transcript_version`, `transcript_updated_at`, `content_sha256`). Version numbers increment automatically only when normalized segment content changes. Contains zero local filesystem paths or operational error logs.
  * `speech_segments`: Granular timestamped dialogue turns (`id`, `episode_id`, `start_sec`, `end_sec`, `speaker_slug`, `speaker_display`, `text`).
  * `transcripts_fts`: SQLite FTS5 external content table with synchronization triggers on `speech_segments` enabling sub-5ms full-text search.

### 4. `pipeline_state.db`
* **File:** `databases/pipeline_state.db` (~486 MB)
* **Status:** Ignored by Git (local operational state, never exported to `dist/`)
* **Python Interface:** `deeper_dhamma.storage.PipelineStateDatabase`
* **Normalized Relational Schema:** Uses integer surrogate primary keys (`id INTEGER PRIMARY KEY AUTOINCREMENT`) and foreign-key constraints across all five tables so archive root relocations require a single-row `archive_roots` update and duplicate Podbean re-uploads sharing an audio file reference a single `archive_files` row:

```text
+----------------------+       +------------------------------+
|    archive_roots     | 1   * |        archive_files         |
+----------------------+------>+------------------------------+
| id (PK)              |       | id (PK)                      |
| slug (UNIQUE)        |       | archive_root_id (FK)         |
| root_path (UNIQUE)   |       | relative_path (NOT NULL)     |
+----------------------+       | filename_stem                |
                               | UNIQUE(archive_root_id,      |
                               |        relative_path)        |
                               +--------------+---------------+
                                              | 1
                                              |
                                              v *
                               +------------------------------+
                               |        episode_states        |
                               +------------------------------+
                               | id (PK)                      |
                               | episode_uid (UNIQUE)         |
                               | archive_file_id (FK)         |
                               | title, year, is_transcribed, |
                               | is_excluded, last_error, ... |
                               +--------------+---------------+
                                              | 1
                         +--------------------+--------------------+
                         | *                                       | 1
                         v                                         v
          +------------------------------+          +------------------------------+
          |    pipeline_error_history    |          |       episode_raw_asr        |
          +------------------------------+          +------------------------------+
          | id (PK)                      |          | id (PK)                      |
          | episode_state_id (FK)        |          | episode_state_id (FK UNIQUE) |
          | operation, error_code, ...   |          | raw_segments_zlib            |
          +------------------------------+          +------------------------------+
```

* **Key Tables:**
  * `archive_roots`: Canonical archive base directories keyed by `slug` (`'deeperdhamma'` -> `C:\bswa\podcast\deeperdhamma`, `'bswa_podcast'` -> `C:\bswa\podcast\bswa`). Relocating an archive root via `register_archive_root(slug, root_path)` updates every derived path in one row.
  * `archive_files`: Deduplicated relative file paths (`archive_root_id`, `relative_path`, `filename_stem`) with `UNIQUE(archive_root_id, relative_path)`.
  * `episode_states`: Per-episode operational state (`episode_uid`, `archive_file_id` FK -> `archive_files(id)`, `is_transcribed`, `is_excluded`, `exclusion_reason`, `last_error*`, `asr_pipeline_version`, `asr_metadata_json`). Decoupling local operational state from `dhamma_transcripts.db` ensures the domain database contains only genuinely transcribed talks and is always ready for static web publication without post-hoc scrubbing.
  * `episode_raw_asr`: Zlib-compressed pristine pre-postprocessing ASR segments and word probabilities (`episode_state_id` FK UNIQUE -> `episode_states(id) ON DELETE CASCADE`).
  * `pipeline_error_history`: Chronological active and cleared download/audit/transcription error audit trail (`episode_state_id` FK -> `episode_states(id) ON DELETE CASCADE`).
* **Convenience SQL Views:** `v_archive_files`, `v_episode_states`, `v_episode_raw_asr`, and `v_pipeline_error_history` reconstruct full `filepath` strings (`root_path` + `relative_path`) and join `episode_uid`/`title`/`year` automatically without duplicating string storage.

---

## Cross-Database Querying via SQLite `ATTACH`

If relational joins across the separated databases are required (e.g., cross-referencing transcribed speech turns with speaker gallery profiles or lexicon terms), SQLite natively attaches multiple databases to a single session:

```sql
-- Open connection to dhamma_transcripts.db, then attach companion databases:
ATTACH DATABASE 'databases/voiceprints.db' AS vp;
ATTACH DATABASE 'databases/buddhism_lexicon.db' AS lex;

-- Query speaker turn counts with profile display names across databases:
SELECT 
    s.speaker_slug,
    g.display_name,
    COUNT(s.id) AS turn_count
FROM speech_segments s
LEFT JOIN vp.speaker_gallery g ON s.speaker_slug = g.speaker_name
GROUP BY s.speaker_slug, g.display_name
ORDER BY turn_count DESC;
```

---

## Static Web Distribution Compilation (Sharded `dist/` Bundle)

While `buddhism_lexicon.db`, `voiceprints.db`, `pipeline_state.db`, and `dhamma_transcripts.db` remain strictly separated during ingestion, training, and transcription on the developer system, the web application runs 100% serverless via in-browser **SQLite WASM** using gzipped database shards:

```text
=========================== DEVELOPMENT / INGESTION (Source) ===========================
  [buddhism_lexicon.db]    [voiceprints.db]    [pipeline_state.db]    [dhamma_transcripts.db]
  - Tracked in Git         - Ignored by Git    - Ignored by Git       - Ignored by Git
  - Doctrinal reference    - 192-d ECAPA       - Local filepaths &    - Pure domain records
                             vectors             error logs             (keyed by pbXXXXXXX)
           |                      |                   |                         |
           | (Doctrinal terms)    x (EXCLUDED)        x (EXCLUDED)              | (Episodes, FTS5,
           +----------------------+-------------------+-------------------------+  utterances, words)
                                              |
                                              v  python main.py web --build
=========================== STATIC WEB DISTRIBUTION (dist/) ============================
   [db_manifest.json (sharded_v1)]  ->  Version metadata (PRAGMA user_version + SHA-256)
   [core.db.gz]                     ->  episodes metadata, transcripts_fts (FTS5), lexicon
   [talks_1..4.db.gz]               ->  Sharded utterances/dialogue turns per episode
   [words_1..4.db.gz]               ->  Sharded word timings & binary VBR1 seek trailers
                                              |
                                              v
                                     Shipped to Browser
```

* **Why Shard & Compress for Web?** The browser is 100% read-only (zero write lock contention) and does not perform acoustic inference or local filesystem operations (`voiceprints.db` and `pipeline_state.db` are excluded). Splitting `dhamma_transcripts.db` + `buddhism_lexicon.db` into a compact `core.db.gz` (~3.14 MB gzipped) plus sharded `talks_1..4.db.gz` and `words_1..4.db.gz` allows fast initial boot (loading core search & metadata immediately) while hydrating dialogue turns and word-sync shards in OPFS/IndexedDB.
* **Cache Validation**: Each build stamps a Unix timestamp into `PRAGMA user_version` and emits `db_manifest.json` (`sharded_v1`) with per-shard `sha256` checksums and versions so `db_worker.js` can detect updates and atomically hot-swap changed shards (retaining a `Range: bytes=0-99` probe on `./dhamma_web.db` only as a legacy fallback).
* **Site-Data Version Archiving**: Before overwriting production `dist/`, `compile_sharded_static_databases()` automatically archives the outgoing shard bundle (`db_manifest.json`, `core.db.gz`, `talks_*.db.gz`, `words_*.db.gz`) into `C:\bswa\site_data\<yyyy-mm-dd>_v<version>\` (override via `DEEPER_DHAMMA_SITE_DATA_ARCHIVE_DIR`), deduplicated by `corpus_sha256` and retaining the 5 most recent unique prior builds.

## Serverless Web Architecture: Pure SQLite WASM & Service Worker

The web application is 100% serverless and self-contained. Both the local preview server (`python main.py web --run` / `python main.py serve --run`) and static production deployments (`dist/` hosted on GitHub Pages, Cloudflare Pages, or S3) run entirely client-side using official SQLite WASM and an offline-resilient Service Worker.

Data access is executed directly in-browser without any REST API or backend server:

```text
+---------------------------------------------------------------------------------+
|                         Unified Frontend (100% Client-Side)                     |
|  views/index.html + static/style.css + static/app.js + static/word_sync.js      |
+---------------------------------------------------------------------------------+
                                         |
                       loads <script src="db_client.js">
                                         |
                                         v
                         [ static/db_client.js ]
                                         |
                     Communicates via Web Worker postMessage
                                         |
                                         v
                          [ Web Worker: db_worker.js ]
                                         |
             +---------------------------+---------------------------+
             |                                                       |
             v                                                       v
   [ Official SQLite WASM ]                              [ OPFS Pool & IndexedDB ]
   - Queries core.db FTS5 & lexicon                      - Persists core/talks/words
   - Opens attached talks_N & words_N shards             - Fast cold starts & offline
   - Zero backend server or REST API required            - Synced via db_manifest.json
```
