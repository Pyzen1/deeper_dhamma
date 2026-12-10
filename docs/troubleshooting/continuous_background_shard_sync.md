# Continuous Background Shard Sync, Foreground Preemption & OPFS/IDB Isolation

## 1. Issue: Shards Only Downloaded On-Demand When Clicking Talks

### 1.1 Symptom
- In environments without an active OPFS `OpfsSAHPool` VFS (for example, a second browser tab holding the exclusive OPFS directory lock, Safari/iOS/private browsing fallbacks, or non-secure LAN HTTP), `talks_1..4.db.gz` and `words_1..4.db.gz` only downloaded on demand when clicking individual talks or running full-text search.
- Even when OPFS was active, transient failures were skipped in a one-shot loop that still emitted `phase: 'complete'`, causing the sidebar to show `"Offline PWA ready"` prematurely.
- Clicking a talk while an unrelated background shard was streaming into OPFS could stall behind `withOpfsImportLock`, and clicking a talk whose shard was already mid-download in the background showed a static `"Waiting for shard..."` instead of live byte progress.

---

## 2. Root Causes

1. **Background Sync Disabled Without OPFS (`db_worker.js`)**:
   - `syncRemainingShardsInBackground` previously returned early on `if (!opfsPool || saveData)`, disabling background shard caching completely in IndexedDB fallback mode.
2. **One-Shot Loop & Premature Completion (`db_worker.js`, `app.js`)**:
   - A single `for` loop caught and logged errors without retrying, then unconditionally emitted `phase: 'complete'`. `app.js` checked `p.fullOfflineReady || p.phase === 'complete'`, falsely reporting `"Offline PWA ready"`.
3. **Lack of Preemption & In-Flight Promotion (`db_worker.js`, `app.js`)**:
   - Background `fetch` / `ReadableStream` transfers lacked `AbortController` preemption, so `withOpfsImportLock` stayed held until the background shard finished.
   - Joining an in-flight background transfer (`shardPromises`) emitted a static waiting message instead of promoting `isBackground -> false` and forwarding live chunk progress.
   - `emitLoadProgress` throttled rapid `cache -> downloading` phase changes within 80 ms, occasionally leaving the popup stuck on `"Opening ... from cache..."` during slow network transfers.
4. **Cross-Tab OPFS vs. IndexedDB Metadata Collision (`db_worker.js`)**:
   - `installShardFromBuffer` previously wrote `shard_meta_<id>` before `shard_<id>` and did not tag which storage backend held the shard. A second tab falling back to IndexedDB could read OPFS `shard_meta_<id>` rows and mistakenly skip downloading shards into IndexedDB.

---

## 3. Architectural Fix

```text
+-----------------------------------------------------------------------------------+
|                      CONTINUOUS BACKGROUND SHARD SYNC FLOW                        |
+-----------------------------------------------------------------------------------+
  [App Boot / Online Event]
           |
           v
  syncRemainingShardsInBackground(manifest)
   |-- Picks next uncached shard in [talks_1..4, words_1..4]
   |-- OPFS mode: streams directly to OpfsSAHPool (zero WASM RAM)
   |-- IDB mode:  downloads with cacheOnly:true -> writes shard_<id> then shard_meta_
   |-- Network failure: emits phase='retrying', waits exponential backoff (3s..30s)
   |                    (woken immediately by 'online' / 'resume_sync' or fg success)
   |-- IDB quota error: sets idbQuotaExceeded, emits phase='quota_limited'
   v
  [User Clicks Talk] ---> ensureShardReady(targetShard, { progressScope: 'transcript' })
           |
           +--> Already cached/mounted? ---> Opens transcript immediately (NO popup)
           |
           +--> Same shard in flight?  ---> Promotes shardInFlight entry to foreground,
           |                                forwards live MB/% progress to #app-loading-overlay
           |
           +--> Different shard?       ---> Aborts background download (preemption),
                                            shows #app-loading-overlay immediately,
                                            downloads target shard, then bg sync resumes
```

### Key Changes
- **`deeper_dhamma/web/static/db_worker.js`**:
  - Runs `syncRemainingShardsInBackground` continuously across both OPFS and IndexedDB fallback modes using `cacheOnly: !opfsPool` so IndexedDB background caching writes raw SQLite buffers without allocating WASM memory.
  - Adds `AbortController` preemption (`preemptBackgroundShardDownloads`, `makePreemptedError`) to `fetchAndDecodeDbPayload` and `streamFetchAndImportToOpfs`, unlinking partial OPFS files on abort.
  - Tracks `shardInFlight` entries with `scopeCounts` and `lastProgress` so foreground clicks promote matching background downloads with live byte progress and zero duplicate HTTP requests.
  - Separates active handle SHAs (`shardHandleShas`) from durable cache SHAs (`shardCachedShas`), tags `shard_meta_<id>` with `storage: 'opfs' | 'idb'`, writes `shard_<id>` before `shard_meta_<id>`, and prevents `emitLoadProgress` from throttling phase/scope/shard transitions.
  - Adds `waitWithWake`, `wakeBackgroundSync`, `online` listener, and `resume_sync` message handling.
- **`deeper_dhamma/web/static/db_client.js` & `deeper_dhamma/web/static/app.js`**:
  - Tracks `lastSyncProgress` and exposes `resumeSync()` on `WasmDatabaseClient`, wired to `window`'s `online` event.
  - Shows `#app-loading-overlay` immediately for `phase === 'downloading'` while keeping the 150 ms deferral for fast local cache mounts, and gates `"Offline PWA ready"` strictly on `p.fullOfflineReady`.

---

## 4. Verification

```powershell
# Rebuild static assets into dist/ (preserving compiled SQLite shards)
python main.py web --build-static

# Run contract and headless Chrome E2E tests
pytest tests/test_export_web.py -k "test_continuous_background_shard_sync_and_preemption_contract or test_headless_chrome_continuous_shard_sync_and_popup_behavior" -v
```
