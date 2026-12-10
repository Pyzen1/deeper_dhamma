# Diagnostic & Verification Procedures

## 1. Running the Test Suites (Unit & Cross-Browser E2E)

`pyproject.toml` configures `addopts = "-m 'not browser'"` so default `pytest` runs all 270 fast, hermetic unit and integration tests without launching browsers or touching production `dist/`. Run the 5 consolidated Chrome/Firefox end-to-end tests explicitly with `-m browser`:

```powershell
python -m pytest                # 270 hermetic unit & integration tests
python -m pytest -m browser -v  # 5 consolidated Chrome/Firefox E2E tests
```

Specifically:
- `tests/test_browser_e2e.py` (`@pytest.mark.browser`):
  - Verifies JS worker / `WordSync` logic, `dist/` PWA search & browse workflows, responsive app-shell layout & continuous background shard synchronization (including OPFS/IDB preemption, promotion, and quota resilience), CBR mobile clock parity, `mse_vbr` O(1) Range streaming & `200 OK` -> `patched_blob` downgrade in headless Chrome with WebAudio PCM cross-correlation, and progressive `Xing -> Info` `patched_blob` seeking in headless Firefox.
- `tests/test_downloader.py`:
  - Verifies feed sync, ID3 preservation, Podbean CDN byte-parity checks (mocked HTTP), and broken-header repair logic.
- `tests/test_export_web.py`:
  - Verifies standalone JS/CSS module contracts, Service Worker version stamping, sharded `core` / `talks_*` / `words_*` SQLite WASM compilation, read-only file replacement, and atomic staging cleanup.

---

## 2. Rebuilding Static Web Assets & Resetting Browser Cache

Whenever `dhamma_transcripts.db`, `word_sync.js`, `app.js`, `style.css`, or `index.html` are updated, recompile the static `dist/` bundle:

```powershell
python main.py web --build
```

Each build emits gzipped database shards (`core.db.gz`, `talks_1..4.db.gz`, `words_1..4.db.gz`) plus `db_manifest.json` (`sharded_v1`) stamped with a fresh Unix timestamp in `PRAGMA user_version` and SHA-256 digests. Additionally, `python main.py web --run` automatically checks `_is_dist_stale(dist_path)` and rebuilds `dist/` whenever `word_sync.js`, `app.js`, `index.html`, or `dhamma_transcripts.db` is newer than `dist/index.html`, and serves static preview assets with `Cache-Control: no-store, no-cache, must-revalidate, max-age=0` headers.

If a browser tab has cached old OPFS or IndexedDB database state:
1. Perform a hard reload (`Ctrl+Shift+R` or `Ctrl+F5` in Firefox / Chrome), or
2. Run `window.resetDeeperDhammaCache()` in the browser developer console to purge the SQLite cache, delete the IndexedDB store, unregister active service workers, and reload cleanly.

---

## 3. Targeted Test Execution Commands

| Target Area | Test Command |
| :--- | :--- |
| **All Web Build & Export Unit Tests** | `python -m pytest tests/test_export_web.py -v` |
| **All Browser E2E Tests (Chrome & Firefox)** | `python -m pytest -m browser -v` |
| **App-Shell Layout & Continuous Shard Sync** | `python -m pytest -m browser -k "layout_streaming_and_shard_sync" -v` |
| **Headless Cross-Browser VBR & Word Sync** | `python -m pytest -m browser -k "vbr_mse or cbr_clock" -v` |
| **PWA Worker, Search & Browse Flows** | `python -m pytest -m browser -k "pwa_search_and_browse" -v` |
| **Service Worker & Atomic Shard Build** | `python -m pytest tests/test_export_web.py -k "service_worker or atomic" -v` |
| **Downloader & Parity Checks** | `python -m pytest tests/test_downloader.py -v` |

