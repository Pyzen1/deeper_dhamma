'use strict';

class MapDatabaseClient {
  constructor() {
    this.worker = null;
    this.reqSeq = 0;
    this.pending = new Map();
    this.readyPromise = null;
    this.onProgress = null;
  }

  _emitProgress(payload) {
    if (typeof this.onProgress === 'function' && payload) {
      try { this.onProgress(payload); } catch (_) {}
    }
  }

  init() {
    if (this.readyPromise) return this.readyPromise;
    this.readyPromise = new Promise((resolve, reject) => {
      if (typeof window === 'undefined' || !window.Worker) {
        return reject(new Error('Web Workers are not supported by this browser.'));
      }
      const vq = window.__MAP_VERSION__ ? `?v=${encodeURIComponent(window.__MAP_VERSION__)}` : '';
      this.worker = new Worker(`./map_db_worker.js${vq}`);
      this.worker.onmessage = (e) => {
        const { id, success, data, error, type } = e.data || {};
        if (type === 'progress') {
          this._emitProgress(data);
          return;
        }
        if (this.pending.has(id)) {
          const { resolve: res, reject: rej } = this.pending.get(id);
          this.pending.delete(id);
          if (success) res(data);
          else rej(new Error(error || 'Map worker query failed'));
        }
      };
      this.worker.onerror = (err) => {
        const msg = err?.message || 'Failed to start map database worker.';
        for (const p of this.pending.values()) p.reject(new Error(msg));
        this.pending.clear();
        reject(new Error(msg));
      };
      this.call('boot').then(resolve, reject);
    });
    return this.readyPromise;
  }

  call(action, payload = {}) {
    return new Promise((resolve, reject) => {
      if (!this.worker) return reject(new Error('Map worker not initialized'));
      const id = ++this.reqSeq;
      this.pending.set(id, { resolve, reject });
      this.worker.postMessage({ id, action, payload });
    });
  }

  getBundle() { return this.call('getBundle'); }
  getPlaceSuttas(placeSlug, collection = 'all', query = '') {
    return this.call('getPlaceSuttas', { placeSlug, collection, query });
  }
  searchAll(query) { return this.call('searchAll', { query }); }
}

window.MapDatabaseClient = MapDatabaseClient;
