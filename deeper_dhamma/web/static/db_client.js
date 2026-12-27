/**
 * Deeper Dhamma — Static SQLite WASM Client
 * Runs in-browser SQLite queries via Web Worker off the main UI thread.
 * Absolutely zero external API or localhost dependencies.
 */

'use strict';

class WasmDatabaseClient {
  constructor() {
    this.worker = null;
    this.reqSeq = 0;
    this.pending = new Map();
    this.readyPromise = null;
    this.isSupported = true;
    this.errorMessage = null;
    this.onLoadProgress = null;
    this.lastLoadProgress = null;
    this.lastSyncProgress = null;
  }

  _emitLoadProgress(data) {
    if (!data) return;
    this.lastLoadProgress = data;
    if (typeof this.onLoadProgress === 'function') {
      try {
        this.onLoadProgress(data);
      } catch (_) {}
    }
  }

  _rejectAllPending(err) {
    if (!this.pending || this.pending.size === 0) return;
    const entries = Array.from(this.pending.values());
    this.pending.clear();
    entries.forEach(({ reject }) => {
      try {
        reject(err);
      } catch (_) {}
    });
  }

  _handleWorkerFailure(reason) {
    const msg = reason || 'Database engine was interrupted (memory or network limit). Tap Retry or Reset Cache.';
    console.error('[WASM Client] Worker failure:', msg);
    this.errorMessage = msg;
    this.isSupported = typeof window !== 'undefined' && Boolean(window.Worker);
    if (this.worker && typeof this.worker.terminate === 'function') {
      try {
        this.worker.terminate();
      } catch (_) {}
    }
    this.worker = null;
    this.readyPromise = null;
    this._emitLoadProgress({
      active: false,
      scope: 'all',
      phase: 'error',
      label: '',
      detail: '',
      percent: 0,
    });
    this._rejectAllPending(new Error(msg));
  }

  init() {
    if (this.readyPromise) return this.readyPromise;

    this.readyPromise = new Promise((resolve, reject) => {
      if (typeof window === 'undefined' || !window.Worker) {
        this.isSupported = false;
        this.errorMessage = 'Web Workers are not supported by this browser.';
        console.error('[WASM Client]', this.errorMessage);
        return reject(new Error(this.errorMessage));
      }

      try {
        const versionQuery = (typeof window !== 'undefined' && window.__DEEPER_DHAMMA_VERSION__)
          ? `?v=${encodeURIComponent(window.__DEEPER_DHAMMA_VERSION__)}`
          : '';
        this.worker = new Worker(`./db_worker.js${versionQuery}`);
        this._emitLoadProgress({
          active: true,
          scope: 'core',
          phase: 'boot',
          label: 'Starting database engine...',
          detail: '',
          loadedBytes: 0,
          totalBytes: 0,
          percent: null,
        });
        this.worker.onmessage = (e) => {
          const { id, success, data, error, type } = e.data || {};
          if (type === 'db_hot_swapped') {
            console.log('[WASM Client] Database hot-swapped seamlessly in background:', data);
            if (typeof this.onHotSwap === 'function') {
              this.onHotSwap(data);
            }
            return;
          }
          if (type === 'db_sync_progress') {
            this.lastSyncProgress = data;
            if (typeof this.onSyncProgress === 'function') {
              this.onSyncProgress(data);
            }
            return;
          }
          if (type === 'db_load_progress') {
            this._emitLoadProgress(data);
            return;
          }
          if (this.pending.has(id)) {
            const { resolve: res, reject: rej } = this.pending.get(id);
            this.pending.delete(id);
            if (success) res(data);
            else rej(new Error(error || 'Worker query failed'));
          }
        };

        this.worker.onerror = (err) => {
          console.error('[WASM Client] Web Worker error:', err);
          this._handleWorkerFailure('Database engine was interrupted (memory or network limit). Tap Retry or Reset Cache.');
        };

        this.worker.onmessageerror = (err) => {
          console.error('[WASM Client] Web Worker message error:', err);
          this._handleWorkerFailure('Database worker communication failed. Tap Retry or Reset Cache.');
        };

        const offlineLocal = Boolean(
          typeof window !== 'undefined' &&
          window.__OFFLINE_RUNTIME__ &&
          window.__OFFLINE_RUNTIME__.offlineLocal
        );
        this.send('init', { manifestUrl: './db_manifest.json', dbUrl: './dhamma_web.db', offlineLocal })
          .then((res) => {
            console.log('[WASM Client] SQLite WASM Worker initialized successfully:', res);
            resolve(true);
          })
          .catch((err) => {
            console.error('[WASM Client] Worker init failed:', err);
            this.isSupported = false;
            this.errorMessage = err.message || 'SQLite WASM database initialization failed.';
            reject(err);
          });
      } catch (err) {
        console.error('[WASM Client] Worker instantiation failed:', err);
        this.isSupported = false;
        this.errorMessage = err.message || 'Worker initialization failed.';
        reject(err);
      }
    });

    return this.readyPromise;
  }

  send(type, payload) {
    if (!this.worker) {
      return Promise.reject(new Error('Database worker is not running. Tap Retry to reconnect.'));
    }
    const id = ++this.reqSeq;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.worker.postMessage({ id, type, payload });
    });
  }

  async getStats() {
    await this.init();
    return this.send('get_stats');
  }

  async search(query, options = {}) {
    await this.init();
    return this.send('search', { query, ...options });
  }

  async getEpisodes(options = {}) {
    await this.init();
    return this.send('get_episodes', options);
  }

  async getEpisode(episodeId) {
    await this.init();
    return this.send('get_episode', { episodeId });
  }

  async getEpisodeWords(episodeId) {
    await this.init();
    return this.send('get_episode_words', { episodeId });
  }

  async getEpisodesByIds(ids) {
    if (!ids || ids.length === 0) return [];
    await this.init();
    try {
      return await this.send('get_episodes_by_ids', { ids });
    } catch (err) {
      if (err && err.message && err.message.includes('Unknown message type')) {
        console.warn('[WASM Client] Worker lacks get_episodes_by_ids; falling back to individual episode fetches:', err.message);
        const results = await Promise.all(ids.map((id) => this.getEpisode(id).catch(() => null)));
        return results.filter(Boolean);
      }
      throw err;
    }
  }

  async getAllTerms() {
    await this.init();
    return this.send('get_all_terms');
  }

  async searchLexicon(query, limit = 10) {
    await this.init();
    return this.send('search_lexicon', { query, limit });
  }

  async lookupLexicon(term) {
    await this.init();
    const data = await this.send('lookup_lexicon', { term });
    return { term, found: !!data, data };
  }

  async getLexiconPage(options = {}) {
    await this.init();
    return this.send('get_lexicon_page', options);
  }

  async getSourceDocuments() {
    await this.init();
    return this.send('get_source_documents');
  }

  async getSourceDocument(query) {
    await this.init();
    return this.send('get_source_document', { query });
  }

  resumeSync() {
    if (!this.worker) return Promise.resolve(false);
    return this.send('resume_sync').catch(() => false);
  }
}

window.DeeperDhammaDB = WasmDatabaseClient;
