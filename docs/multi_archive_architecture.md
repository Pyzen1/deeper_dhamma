# Multi-Archive Symmetric Subdomain Architecture

## 1. Purpose & Motivation

Deeper Dhamma originally served a single podcast feed (`https://deeperdhamma.podbean.com`) as a serverless SQLite WASM progressive web application on GitHub Pages (`deeperdhamma.com`). Adding the main **BSWA Podcast** (`https://podcast.bswa.org`) doubles the corpus size and introduces a second independent feed with different speakers, upload schedules, and Podbean permalinks.

Rather than merging both archives into one monolithic bundle or forcing an in-app database switcher to tear down WASM memory, audio playback, IndexedDB/OPFS caches, and bookmarks on the fly, Deeper Dhamma uses a **symmetric subdomain architecture compiled from a single codebase**.

---

## 2. Measured Scale & Hosting Constraints

Measurements captured from the local archives and `databases/dhamma_transcripts.db` (`2026-12-14`):

| Metric | Deeper Dhamma (`dd`) | BSWA Podcast (`bp`) | Combined |
| :--- | ---: | ---: | ---: |
| Catalog Episodes | 3,323 (2,971 transcribed) | 4,296 (~4,134 audio files) | ~7,619 |
| Episode ID Overlap | — | 0 (`pb...` IDs disjoint; 1 shared `media_url`) | 0 collisions |
| Audio Footprint | 2,972 files (151.0 GB, ~3,353 hrs) | 4,134 files (234.9 GB, ~4,112 est. hrs) | ~7,465 hrs |
| `core.db.gz` | 4.5 MB gz (incl. lexicon) | ~5.0–6.0 MB gz (incl. lexicon) | — |
| `talks_*.db.gz` | 104.2 MB gz (4 shards, ~26 MB ea) | ~135–145 MB gz (6–7 shards) | ~245 MB gz |
| `words_*.db.gz` | 102.4 MB gz (4 shards, ~26 MB ea) | ~130–140 MB gz (6–7 shards) | ~238 MB gz |
| Total Gzipped Site | ~224 MB | ~275–295 MB (projected) | ~500–520 MB |
| Uncompressed SQLite | ~473 MB | ~580–640 MB (projected) | ~1.05–1.15 GB |

### Why Subdomains Beat a Single-Origin Multi-Archive SPA

1. **GitHub Pages Site Limit (1 GB per site):** Each subdomain lives in its own GitHub Pages repository (`gh-pages` branch), giving `dd` and `bp` **1 GB each** instead of sharing 1 GB.
2. **GitHub Pages Per-File Limits (50 MB warning / 100 MB hard limit) & Cloudflare Portability (25 MiB):** Sharding keeps each `.db.gz` file around 20–26 MB gz (targeting <= 24 MB gz in Phase 2 for Cloudflare compatibility as well).
3. **GitHub Pages Soft Bandwidth (100 GB/month per site):** Isolated per subdomain; visitors to `dd` never fetch `bp` shards.
4. **Browser Storage & WASM RAM Quotas:**
   - Each subdomain gets its own origin quota for OPFS (`OpfsSAHPoolVfs`), IndexedDB fallback, Service Worker cache, and `localStorage` (`deeper_dhamma_bookmarks`).
   - Non-OPFS mobile browsers never risk mounting ~650+ MB of combined `talks_*.db` shards simultaneously.
5. **Clean UX & Zero Teardown Bugs:** Opening `dd` or `bp` from the portal launches a dedicated browser tab with independent audio playback, clean back/forward history, and its own visual accent (Saffron Gold for `dd`, Sage for `bp`).
6. **Zero-Duplication Cross-Search Path (`all.deeperdhamma.com`):** GitHub Pages serves public sites with `Access-Control-Allow-Origin: *`, allowing a future third subdomain to query both `dd` and `bp` manifests and shards directly via CORS without duplicating database files.

---

## 3. Symmetric Subdomain Topology

```text
                      https://deeperdhamma.com
            (Lightweight Portal — Zero SQLite WASM Loaded)
         +------------------------------------------------+
         |  [ Deeper Dhamma  -> ]   [ BSWA Podcast  -> ]  |
         |   (opens new tab)         (opens new tab)      |
         |                                                |
         |  Legacy deep links (#talk/..., #search?...,    |
         |  #browse?..., #lexicon?..., ?talk=...)         |
         |  automatically redirect -> dd.deeperdhamma.com |
         +-------------+--------------------+-------------+
                       |                    |
                       v                    v
        https://dd.deeperdhamma.com   https://bp.deeperdhamma.com
        +-------------------------+   +-------------------------+
        | Theme: Saffron (#f59e0b)|   | Theme: Sage (#10b981)   |
        | Podbean: deeperdhamma.  |   | Podbean: podcast.bswa.  |
        |          podbean.com    |   |          org            |
        | Repo: Pyzen1/           |   | Repo: Pyzen1/           |
        |       deeperdhamma_dd   |   |       deeperdhamma_bp   |
        | Own 1 GB Pages quota    |   | Own 1 GB Pages quota    |
        | Own 1 GB Pages quota    |   | Own 1 GB Pages quota    |
        | Own OPFS / IDB / SW     |   | Own OPFS / IDB / SW     |
        +------------+------------+   +------------+------------+
                     |                             |
                     +------- (Phase 3, CORS) -----+
                                    |
                                    v
                      https://all.deeperdhamma.com
                  (Cross-podcast search SPA reading dd &
                   bp manifests/shards directly via CORS)
```

---

## 4. Build Output Layout & Local Multi-Port Preview

Legacy `dist/` remains intact for backward compatibility (`python main.py web --build`), while multi-site builds write to `dist_sites/` (gitignored):

```text
dist_sites/
├── portal/                         # https://deeperdhamma.com (CNAME: deeperdhamma.com)
│   ├── index.html                  # Rendered from web/views/portal.html
│   ├── 404.html                    # Identical SPA/redirect fallback
│   ├── CNAME
│   ├── .nojekyll
│   └── icons/
├── dd/                             # https://dd.deeperdhamma.com (CNAME: dd.deeperdhamma.com)
│   ├── index.html, 404.html        # Rendered with window.__SITE_CONFIG__ (code="dd")
│   ├── manifest.json               # Title: "Deeper Dhamma"
│   ├── CNAME, .nojekyll, svc_worker.js
│   ├── db_manifest.json, core.db.gz, talks_*.db.gz, words_*.db.gz
│   └── static JS / CSS / WASM / fonts / icons / sources
└── bp/                             # https://bp.deeperdhamma.com (CNAME: bp.deeperdhamma.com)
    ├── index.html, 404.html        # Rendered with window.__SITE_CONFIG__ (code="bp", data-archive="bp")
    ├── manifest.json               # Title: "BSWA Podcast"
    ├── CNAME, .nojekyll, svc_worker.js
    ├── db_manifest.json, core.db.gz, talks_*.db.gz, words_*.db.gz
    └── static JS / CSS / WASM / fonts / icons / sources
```

### Local Multi-Port Preview

Running `python main.py web --site all --run` starts three local HTTP servers with `Range` support:

```text
http://127.0.0.1:34266/  -->  dist_sites/portal/  (buttons rewrite to :34267 & :34268 locally)
http://127.0.0.1:34267/  -->  dist_sites/dd/      (Deeper Dhamma SPA)
http://127.0.0.1:34268/  -->  dist_sites/bp/      (BSWA Podcast SPA)
```

---

## 5. Phased Implementation Plan

### Phase 1: UI-First Subdomain Shell & Portal (Current)
- Add `DIST_SITES_DIR` and `SITE_CONFIGS` (`portal`, `dd`, `bp`) in `deeper_dhamma/config.py`.
- Create `deeper_dhamma/web/views/portal.html` with two new-tab archive buttons, live stats badges from each bundle's `db_manifest.json`, local-port rewriting for localhost preview, and immediate pre-paint redirect of legacy `deeperdhamma.com` deep links (`#talk/...`, `#search?...`, `#browse?...`, `#lexicon?...`, `#documents?...`, `?talk=...`, `/talk/...`) to `dd.deeperdhamma.com`.
- Parameterize the SPA shell (`index.html`, `style.css`, `speaker_palette.js`, `archive_export.js`, `app.js`) via `window.__SITE_CONFIG__` and `<body data-archive="dd|bp">`:
  - `dd` retains Saffron Gold (`#f59e0b`).
  - `bp` applies a Sage (`#10b981`) accent theme override.
  - `getPodbeanUrl()` and `TranscriptExporter` resolve `podbeanBaseUrl`, `domain`, and `exportPrefix` from `window.__SITE_CONFIG__`.
  - Empty-archive stats (`transcribed_episodes === 0`) render cleanly during Phase 1 preview.
- Extend `deeper_dhamma/export_web.py` and `deeper_dhamma/cli.py` with:
  - `compile_empty_sharded_database()` so `bp` exports a valid, working SQLite WASM bundle containing the full Pali lexicon and Documents view prior to BSWA transcription.
  - `export_static_site(..., site=...)`, `export_portal_site(...)`, and `run_multi_site_preview(...)`.
  - `python main.py web --site {dd,bp,portal,all} [--build|--build-static|--run|--deploy|--remote|--branch]`.
  - Explicit guard refusing `--site all --deploy` so deployments always target one explicit repository/site.

### Phase 2: Backend Multi-Feed Schema & BSWA Transcription Pipeline (Next)
- Migrate `databases/dhamma_transcripts.db` to support multiple feeds in one unified local database (keeping `teachers`, `voiceprints.db`, `buddhism_lexicon.db`, and `pipeline_state.db` shared across monastics who teach on both feeds):
  - Add `archives` lookup table (`id INTEGER PRIMARY KEY AUTOINCREMENT`, `code TEXT UNIQUE NOT NULL`, `slug TEXT UNIQUE NOT NULL`, `name TEXT NOT NULL`, `base_url TEXT NOT NULL`).
  - Add `archive_id INTEGER NOT NULL DEFAULT 1 REFERENCES archives(id)` to `episodes` and `talk_series` (scoping `talk_series` uniqueness to `(archive_id, slug)`), plus a `v_episodes` view joining `archives`.
- Propagate `--feed` (or archive code `dd` / `bp`) across `cli.py`, `storage.py`, `pipeline.py`, `status.py`, `audit.py`, `refine.py`, and `voiceprints.py` so `archive_dir` and `catalog_path` are always resolved from `get_feed_config()`.
- Verify `catalog.py` title/teacher/date/category parsing against `c:\bswa\podcast\bswa\catalog.json`.
- Update `compile_sharded_static_databases()` to filter by `archive_id`, dynamically size shard counts to stay <= 24 MB gz/shard, and store prior bundle snapshots in `C:\bswa\site_data\<code/>`.

### Phase 3: Cross-Podcast Search Subdomain (`all.deeperdhamma.com`, Future)
- Deploy a lightweight `all` site (`CNAME: all.deeperdhamma.com`) without duplicating DB files.
- Fetch `https://dd.deeperdhamma.com/db_manifest.json` and `https://bp.deeperdhamma.com/db_manifest.json` (plus shards on demand) over CORS, running merged FTS5 queries and linking results to `dd.deeperdhamma.com/#talk/<id>` or `bp.deeperdhamma.com/#talk/<id>`.

---

## 6. Manual DNS & GitHub Pages Deployment Runbook

Deployments and DNS changes are strictly manual user operations after local verification:

1. **Release `deeperdhamma.com` from `Pyzen1/deeper_dhamma` (if migrating):** In `Pyzen1/deeper_dhamma` **Settings -> Pages**, clear the custom domain / disable Pages so `Pyzen1/deeper_dhamma` remains code-only and `deeperdhamma.com` can be claimed by `Pyzen1/deeperdhamma_portal`.
2. **Create deploy-only GitHub repositories:** Create `Pyzen1/deeperdhamma_portal` (`portal`), `Pyzen1/deeperdhamma_dd` (`dd`), `Pyzen1/deeperdhamma_bp` (`bp`), and `Pyzen1/deeperdhamma_map` (`map`), and enable GitHub Pages on each repo's `gh-pages` branch with HTTPS enforced. *(Future: `Pyzen1/deeperdhamma_all` for `all`.)*
3. **Add Git remotes locally:**
   - `git remote add portal-pages git@github.com:Pyzen1/deeperdhamma_portal.git`
   - `git remote add dd-pages git@github.com:Pyzen1/deeperdhamma_dd.git`
   - `git remote add bp-pages git@github.com:Pyzen1/deeperdhamma_bp.git`
   - `git remote add map-pages git@github.com:Pyzen1/deeperdhamma_map.git`
4. **Configure DNS records at your registrar:**
   - Apex (`deeperdhamma.com`): standard GitHub Pages `A` / `AAAA` records (`185.199.108.153`, `185.199.109.153`, `185.199.110.153`, `185.199.111.153`).
   - `dd` (`dd.deeperdhamma.com`): `CNAME` -> `pyzen1.github.io.`
   - `bp` (`bp.deeperdhamma.com`): `CNAME` -> `pyzen1.github.io.`
   - `map` (`map.deeperdhamma.com`): `CNAME` -> `pyzen1.github.io.`
   - *(Future)* `all` (`all.deeperdhamma.com`): `CNAME` -> `pyzen1.github.io.`
5. **Build locally and inspect before deploying:**
   - `python main.py web --site all --build`
   - `python main.py web --site all --run`
6. **Deploy each site explicitly when satisfied:**
   - `python main.py web --site dd --deploy --remote dd-pages`
   - `python main.py web --site bp --deploy --remote bp-pages`
   - `python main.py web --site map --deploy --remote map-pages`
   - `python main.py web --site portal --deploy --remote portal-pages`

---

## 7. Portable Universal Offline App & GitHub Releases

To let users download the entire suite once and run it fully offline in their own browser (avoiding `file://` origin blocks on Web Workers, WASM, OPFS, and HTTP `Range`), Deeper Dhamma packages all four sites into a single portable ZIP distributed via **GitHub Releases** on `Pyzen1/deeper_dhamma` (2 GB/asset limit, CDN bandwidth, zero Git repo bloat).

```text
  [ User clicks "Download Offline App" or visits deeperdhamma.com/download/ ]
                                      |
                                      v
  +-------------------------------------------------------------------------+
  | GitHub Releases (Pyzen1/deeper_dhamma, tag: offline-v<N>)               |
  |   - deeper_dhamma_offline_v<N>.zip (~459 MB, unique versioned filename) |
  |   - deeper_dhamma_offline_v<N>.zip.sha256                               |
  +-------------------------------------------------------------------------+
                                      |
                                      | User unzips anywhere & runs launcher
                                      v
  +-------------------------------------------------------------------------+
  | deeper_dhamma_offline_v<N>/                                             |
  |   |-- start_deeper_dhamma_windows.exe  (Go amd64, -H=windowsgui tray icon, auto light/dark tint, unextracted-ZIP guard)|
  |   |-- start_deeper_dhamma_macos.app    (Go universal arm64 + amd64)                                                     |
  |   |-- start_deeper_dhamma_linux        (Go static amd64)                                                                |
  |   |-- start_deeper_dhamma.py           (Zero-dep Python 3 fallback)                                                     |
  |   +-- app/                                                                                                              |
  |       |-- sites.json (dynamic subsite manifest for launcher & tray menu)                                                |
  |       |-- shared/    (deduped fonts, icons, sources, sqlite3.js/.wasm)                                                  |
  |       |-- portal/    (offline status bar + Stop button; download hidden)                                                |
  |       |-- dd/        (core + talks_1..4 + words_1..4 + UI)                                                              |
  |       |-- bp/        (core + talks_1..4 + words_1..4 + UI)                                                              |
  |       +-- map/       (buddha_map.db.gz + Leaflet + UI)                                                                  |
  +-------------------------------------------------------------------------------------------------------------------------+
                                      |
                                      v
  [ Go Dynamic Multi-Port Loopback Server: 127.0.0.1:34266+ (fallback: free port) ]
    - Reads app/sites.json dynamically (+ directory auto-discovery fallback)
    - Preserves origin isolation (bookmarks/storage) across all subsites
    - Serves /__offline_runtime.js, /__health, tokenized POST /__shutdown
    - Serves HTTP 206 Range & falls back to app/shared/ transparently
```

### Dynamic Subsite Discovery & Windows System Tray
- **Dynamic Subsite Manifest (`app/sites.json`):** `offline_bundle.py` discovers built sites dynamically and emits `app/sites.json` (with subdirectory auto-discovery fallback in both `launcher/main.go` and `launcher/start_deeper_dhamma.py`). Adding future subsites (e.g., `all`) requires zero launcher code changes or recompilation, and `portal.html` dynamically rewrites `a[id^="portal-link-"]` URLs in offline-local mode.
- **Native Windows System Tray Icon (Zero-CGO):** `start_deeper_dhamma_windows.exe` builds with `-H=windowsgui` for console-free execution and registers a pure Win32 `Shell_NotifyIconW` tray icon (`launcher/tray_windows.go`). Left-click opens the Portal; right-click opens a dynamic `Open <Site>` menu plus **Quit Deeper Dhamma**. It enables Per-Monitor DPI v2 before selecting embedded 16/20/24/28/32/64 px monochrome icons rasterized from `deeper_dhamma/web/static/icons/app_icon_black.svg`, and reads `SystemUsesLightTheme` (with live `WM_SETTINGCHANGE` refresh) to tint the icon white on dark taskbars and keep it black on light taskbars.
- **Cached Preview Extraction:** `python main.py offline --run` records `.extracted_sha256` inside `_preview_extracted/` to skip redundant ~459 MB re-extractions on repeat launches and reports a clear message if an older tray process holds a file lock.

### Content-Driven Versioning & Evergreen Links
- **Git-Tracked Version State (`deeper_dhamma/offline_version.json`):** Stores `release_version`, `release_tag`, normalized `content_sha256`, and `build_date` in Git while keeping `dist_offline/` gitignored.
- **No Spurious Bumps:** `_compute_offline_content_sha256()` normalizes ephemeral build timestamps (`?v=<ts>`, `window.__DEEPER_DHAMMA_VERSION__`, `window.__MAP_VERSION__`, `id="about-app-version"`, `db_manifest.json` `version`/`built_at`) and strips online-only `#portal-offline-download` / `offlineDownloadUrl` from the offline portal copy. Unchanged rebuilds reuse `deeper_dhamma_offline_v<N>.zip` immediately; missing local ZIPs rebuild the same `v<N>`. Only real file, database, or launcher code changes increment `v<N>` -> `v<N+1>` (and prune superseded local ZIPs).
- **Unique Filenames + Evergreen URL:** Each release uploads `deeper_dhamma_offline_v<N>.zip` directly so users downloading multiple versions never overwrite prior archives. `export_portal_site()` updates both the Portal button and a static redirect page at `https://deeperdhamma.com/download/` (`portal/download/index.html`).

### Unified Build & Deploy Commands
```powershell
python main.py web --site all --build         # Builds dd, bp, map, portal + offline ZIP + synced portal checksum
python main.py web --site all --build-static  # Same flow using static_only=True for dd/bp/map
python main.py offline --run                  # Extracts & launches latest local offline ZIP for preview
python main.py web --site all --deploy        # Deploys dd, bp, map -> offline-v<N> release -> portal LAST
python main.py offline --deploy               # Publishes/updates only the offline-v<N> GitHub Release
```
