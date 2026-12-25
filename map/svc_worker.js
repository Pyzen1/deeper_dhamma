'use strict';

const CACHE_NAME = 'deeper_dhamma_map_{{db_version}}';

const CORE_ASSETS = [
  './',
  './index.html',
  './404.html',
  './manifest.json',
  './style.css',
  './app.js',
  './map_db.js',
  './map_db_worker.js',
  './map_engine.js',
  './timeline_player.js',
  './detail_panel.js',
  './vendor/leaflet.js',
  './vendor/leaflet.css',
  './sqlite3.js',
  './sqlite3.wasm',
  './db_manifest.json',
  './buddha_map.db.gz',
  './icons/app_icon.svg',
  './icons/pwa_icon_192.png',
  './icons/pwa_icon_512.png',
  './icons/ios_apple_touch_icon.png',
  './fonts/material_symbols_outlined.woff2',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then(async (cache) => {
      for (const asset of CORE_ASSETS) {
        try {
          const res = await fetch(asset, { cache: 'reload' });
          if (res && res.status === 200) {
            await cache.put(asset, res.clone());
          }
        } catch (err) {
          console.warn('[Map SW] Precache skipped:', asset, err.message);
        }
      }
    }).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(
        keys.map((key) => (key.startsWith('deeper_dhamma_map_') && key !== CACHE_NAME) ? caches.delete(key) : null)
      ))
      .then(() => self.clients.claim())
  );
});

async function networkFirstWithTimeout(req, fallbackKey = null, timeoutMs = 1500) {
  const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;
  try {
    const fresh = await fetch(req, { cache: 'no-store', signal: controller ? controller.signal : undefined });
    if (timer) clearTimeout(timer);
    if (fresh && fresh.status === 200) {
      const cache = await caches.open(CACHE_NAME);
      await cache.put(fallbackKey || req, fresh.clone());
      return fresh;
    }
  } catch (_) {
    if (timer) clearTimeout(timer);
  }
  const cached = await caches.match(fallbackKey || req, { ignoreSearch: true });
  if (cached) return cached;
  return fetch(req);
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  if (req.mode === 'navigate') {
    event.respondWith(networkFirstWithTimeout(req, './index.html', 1500));
    return;
  }

  // Always prefer fresh code/manifests/DB when online; fall back to offline cache when disconnected
  const path = url.pathname.toLowerCase();
  const isMutableCodeOrData =
    path.endsWith('.html') ||
    path.endsWith('.js') ||
    path.endsWith('.css') ||
    path.endsWith('.json') ||
    path.endsWith('.db.gz');

  if (isMutableCodeOrData) {
    event.respondWith(networkFirstWithTimeout(req, null, path.endsWith('.db.gz') ? 10000 : 1500));
    return;
  }

  // Immutable assets (wasm, fonts, icons): cache-first
  event.respondWith(
    caches.match(req, { ignoreSearch: true }).then((cached) => {
      if (cached) return cached;
      return fetch(req).then((res) => {
        if (res && res.status === 200) {
          const copy = res.clone();
          caches.open(CACHE_NAME).then((c) => c.put(req, copy));
        }
        return res;
      });
    })
  );
});
