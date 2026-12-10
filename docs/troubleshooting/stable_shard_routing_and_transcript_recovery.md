# Stable Episode-ID Shard Routing & Transcript Recovery

## 1. Issue: Transcribed Talks Briefly Show `"scheduled for GPU transcription"` After Deploy

### 1.1 Symptom
- Immediately following a major archive refinement and deployment (for example, `pb28872214` on `deeperdhamma.com`), opening a known transcribed talk briefly displayed:
  > `"This talk is currently in the catalog and scheduled for GPU transcription."`
- Opening the exact same build locally (`localhost`) displayed all transcript turns normally.
- Refreshing a minute later once GitHub Pages finished publishing resolved the issue.

---

## 2. Root Causes

1. **Shard Migration Under Greedy Byte-Weight Packing (`deeper_dhamma/export_web.py`)**:
   - `_assign_balanced_shards()` previously sorted episodes by text byte weight and packed them greedily into `talks_1..4` and `words_1..4`.
   - Whenever a full-archive transcript refinement changed segment lengths, episodes migrated between shard numbers across builds.
2. **Stale Shard Fallback Across Manifest Versions (`deeper_dhamma/web/static/db_worker.js`)**:
   - When a returning browser hot-swapped `core.db.gz` during the GitHub Pages publish window while the newly deployed `talks_<N>.db.gz` was briefly unavailable, `ensureShardReady()` (`allowStaleOnNetworkError = true`) fell back to the previous deploy's mounted `talks_<N>.db` handle.
   - Because the episode had moved into `talks_<N>` only in the new build, querying the old `talks_<N>.db` returned `0` speech segments.
3. **Unchecked Empty-State Assumption & Missing Auto-Reload (`deeper_dhamma/web/static/app.js`)**:
   - `openTranscriptDrawer()` rendered `"This talk is currently in the catalog and scheduled for GPU transcription."` whenever `!ep.segments || ep.segments.length === 0`, without checking `ep.is_transcribed`.
   - `dbService.onSyncProgress` only updated the sidebar sync indicator, leaving an open transcript stuck on the empty state until the user manually navigated away or refreshed.

---

## 3. Architectural Fix

```text
+-----------------------------------------------------------------------------------+
|               STABLE SHARD ROUTING & TRANSCRIPT SYNC RECOVERY FLOW                |
+-----------------------------------------------------------------------------------+
  [export_web.py: _assign_balanced_shards()]
   |-- Routes each episode via sha256(episode_id) % num_shards + 1
   '-- Same episode always stays in the same talks_<N> / words_<N> shard across deploys

  [User Opens Talk] ---> handleGetEpisode(id) in db_worker.js
           |
           +--> segments.length > 0? ---> Renders transcript turns normally
           |
           +--> ep.is_transcribed == 1 && segments.length == 0?
                    |-- db_worker.js calls wakeBackgroundSync()
                    |-- app.js sets state._pendingTranscriptShard = { episodeId, shardId, targetOpts }
                    |-- Renders static "archive shard updates" message + [Retry] button (no infinite spinner)
                    v
  [Background Sync Finishes Shard] ---> emitSyncProgress({ cachedShardIds, ... })
           |
           +--> cachedShardIds includes pending.shardId (while on transcript-view)
                    '-- Clears _pendingTranscriptShard & calls openTranscriptDrawer(..., { skipHistory: true })
```

### Key Changes
- **`deeper_dhamma/export_web.py`**:
  - Replaced greedy weight-based bin-packing in `_assign_balanced_shards()` with deterministic `sha256(episode_id)` modulo sharding so episodes never migrate across shards when transcript text changes, while maintaining ~2–3% size balance across `talks_1..4` and `words_1..4`.
- **`deeper_dhamma/web/static/db_worker.js`**:
  - Added `cachedShardIds` to `db_sync_progress` payloads emitted by `emitSyncProgress()`.
  - Updated `handleGetEpisode()` to invoke `wakeBackgroundSync()` whenever a transcribed episode (`ep.is_transcribed`) resolves with `0` segments.
- **`deeper_dhamma/web/static/app.js`**:
  - Added `state._pendingTranscriptShard` tracking in `openTranscriptDrawer()`.
  - Differentiated `ep.is_transcribed` in the `0`-segment branch: untranscribed talks continue to display `"This talk is currently in the catalog and scheduled for GPU transcription."`, while transcribed talks display `"This transcript is temporarily unavailable while the archive shard updates."` with a `Retry` button.
  - Wired `dbService.onSyncProgress` to clear `_pendingTranscriptShard` and automatically reload the active transcript once `p.cachedShardIds` includes the target shard (or `p.textSearchReady` is true).

---

## 4. Verification

```powershell
# Rebuild static site distribution (dist/) with deterministic shard routing
python main.py web --build

# Run unit, contract, and headless Chrome shard sync tests
pytest tests/test_export_web.py -k "assign_balanced_shards or shard_mismatch_recovery or test_headless_chrome_continuous_shard_sync_and_popup_behavior" -v
```
