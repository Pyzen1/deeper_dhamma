'use strict';

importScripts('sqlite3.js');

let sqlite3 = null;
let db = null;

const IDB_NAME = 'deeper_dhamma_map_cache';
const IDB_STORE = 'db_snapshots';
const CACHE_KEY = 'buddha_map_db';

function postProgress(label, detail, percent = null) {
  self.postMessage({ type: 'progress', data: { label, detail, percent } });
}

function openIdb() {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(IDB_NAME, 1);
    req.onupgradeneeded = (e) => {
      const d = e.target.result;
      if (!d.objectStoreNames.contains(IDB_STORE)) {
        d.createObjectStore(IDB_STORE, { keyPath: 'key' });
      }
    };
    req.onsuccess = (e) => resolve(e.target.result);
    req.onerror = (e) => reject(e.target.error);
  });
}

async function idbGet(key) {
  try {
    const idb = await openIdb();
    return await new Promise((resolve) => {
      const tx = idb.transaction(IDB_STORE, 'readonly');
      const req = tx.objectStore(IDB_STORE).get(key);
      req.onsuccess = () => resolve(req.result || null);
      req.onerror = () => resolve(null);
    });
  } catch (_) {
    return null;
  }
}

async function idbPut(key, version, sha256, buffer) {
  try {
    const idb = await openIdb();
    return await new Promise((resolve) => {
      const tx = idb.transaction(IDB_STORE, 'readwrite');
      tx.objectStore(IDB_STORE).put({ key, version, sha256, buffer, updatedAt: Date.now() });
      tx.oncomplete = () => resolve(true);
      tx.onerror = () => resolve(false);
    });
  } catch (_) {
    return false;
  }
}

function isGzipBuffer(u8) {
  return u8 && u8.length >= 2 && u8[0] === 0x1f && u8[1] === 0x8b;
}

async function gunzipBuffer(buffer) {
  const u8 = new Uint8Array(buffer);
  if (!isGzipBuffer(u8)) return buffer;
  if (typeof DecompressionStream === 'undefined') {
    throw new Error('Browser lacks DecompressionStream for .db.gz');
  }
  const ds = new DecompressionStream('gzip');
  const stream = new Blob([u8]).stream().pipeThrough(ds);
  return await new Response(stream).arrayBuffer();
}

function mountBuffer(rawBuffer) {
  const uint8 = new Uint8Array(rawBuffer);
  const header = String.fromCharCode(...uint8.slice(0, 15));
  if (header !== 'SQLite format 3') {
    throw new Error('Invalid SQLite file header');
  }
  const pBuf = sqlite3.wasm.allocFromTypedArray(uint8);
  const candidate = new sqlite3.oo1.DB();
  const rc = sqlite3.capi.sqlite3_deserialize(
    candidate.pointer,
    'main',
    pBuf,
    uint8.byteLength,
    uint8.byteLength,
    sqlite3.capi.SQLITE_DESERIALIZE_FREEONCLOSE | sqlite3.capi.SQLITE_DESERIALIZE_RESIZEABLE
  );
  if (rc !== 0) {
    try { candidate.close(); } catch (_) {}
    throw new Error(`sqlite3_deserialize failed (${rc})`);
  }
  candidate.exec({ sql: 'SELECT COUNT(*) FROM places;', rowMode: 'array' });
  if (db) {
    try { db.close(); } catch (_) {}
  }
  db = candidate;
}

function queryObjects(sql, bind = []) {
  const rows = [];
  db.exec({
    sql,
    bind,
    rowMode: 'object',
    callback: (row) => rows.push(row),
  });
  return rows;
}

async function bootDatabase() {
  postProgress('Starting SQLite WASM...', 'Loading WebAssembly database runtime');
  if (!sqlite3) {
    sqlite3 = await sqlite3InitModule({
      print: () => {},
      printErr: (e) => console.error('[Map SQLite]', e),
    });
  }

  let manifest = null;
  try {
    const mRes = await fetch('./db_manifest.json', { cache: 'no-store' });
    if (mRes.ok) manifest = await mRes.json();
  } catch (_) {}

  const cached = await idbGet(CACHE_KEY);
  const canUseCache = Boolean(
    cached && cached.buffer &&
    (!manifest || (cached.sha256 && cached.sha256 === manifest.content_sha256))
  );

  if (canUseCache) {
    postProgress('Mounting offline cache...', 'Opening local IndexedDB snapshot', 85);
    mountBuffer(cached.buffer);
    postProgress('Ready', 'Loaded from offline cache', 100);
    return { source: 'idb_cache', manifest };
  }

  const dbFile = (manifest && manifest.db_file) ? manifest.db_file : 'buddha_map.db.gz';
  postProgress('Downloading Ancient India atlas...', `Fetching ${dbFile}`, 35);
  const res = await fetch(`./${dbFile}`);
  if (!res.ok) {
    if (cached && cached.buffer) {
      mountBuffer(cached.buffer);
      return { source: 'idb_fallback', manifest };
    }
    throw new Error(`Failed to fetch ${dbFile} (HTTP ${res.status})`);
  }

  const gzBuf = await res.arrayBuffer();
  postProgress('Decompressing SQLite atlas...', 'Preparing offline spatial & sutta tables', 70);
  const rawBuf = await gunzipBuffer(gzBuf);
  mountBuffer(rawBuf);

  const sha = manifest ? manifest.content_sha256 : '';
  const ver = manifest ? manifest.db_version : 1;
  await idbPut(CACHE_KEY, ver, sha, rawBuf);
  postProgress('Ready', 'Atlas cached offline', 100);
  return { source: 'network', manifest };
}

function getBundle() {
  const metadata = Object.fromEntries(
    queryObjects('SELECT key, value FROM map_metadata').map((r) => [r.key, r.value])
  );
  const phases = queryObjects('SELECT * FROM phases ORDER BY sort_order');
  const places = queryObjects('SELECT * FROM places ORDER BY sutta_count DESC, pali_name ASC');
  const stops = queryObjects('SELECT * FROM v_timeline_stops ORDER BY sequence_order');
  const stopSuttas = queryObjects(
    'SELECT ts.slug AS stop_slug, ss.sutta_id, ss.acronym, ss.title, ss.root_title, ss.sc_url FROM stop_suttas ss JOIN timeline_stops ts ON ts.id = ss.stop_id'
  );
  const vassas = queryObjects('SELECT * FROM v_vassa_retreats ORDER BY vassa');
  const vassaSuttas = queryObjects(
    'SELECT vr.vassa, vs.sutta_id, vs.acronym, vs.title, vs.sc_url FROM vassa_suttas vs JOIN vassa_retreats vr ON vr.id = vs.vassa_id'
  );
  const polities = queryObjects('SELECT * FROM v_polities');
  const routes = queryObjects('SELECT * FROM v_routes');
  const rivers = queryObjects('SELECT * FROM rivers');
  const landmasses = queryObjects('SELECT slug, scope, name, geometry_json FROM landmass_geometries');
  let physicalFeatures = [];
  try {
    physicalFeatures = queryObjects('SELECT slug, layer, name, props_json, geometry_json FROM physical_features');
  } catch (_) {}

  const stopSuttaMap = {};
  for (const r of stopSuttas) {
    (stopSuttaMap[r.stop_slug] ||= []).push(r);
  }
  for (const s of stops) {
    s.people_met = JSON.parse(s.people_json || '[]');
    s.suttas = stopSuttaMap[s.slug] || [];
  }

  const vassaSuttaMap = {};
  for (const r of vassaSuttas) {
    (vassaSuttaMap[r.vassa] ||= []).push(r);
  }
  for (const v of vassas) {
    v.text_refs = vassaSuttaMap[v.vassa] || [];
  }

  for (const p of places) {
    p.vassas_spent = JSON.parse(p.vassas_json || '[]');
  }

  return { metadata, phases, places, stops, vassas, polities, routes, rivers, landmasses, physicalFeatures };
}

function getPlaceSuttas({ placeSlug, collection = 'all', query = '' }) {
  const params = [placeSlug];
  let sql = `SELECT sutta_id, acronym, collection, title, root_title, opening_setting, sc_url, setting_type
             FROM v_sutta_locations WHERE place_slug = ?`;
  if (collection && collection !== 'all') {
    sql += ' AND collection = ?';
    params.push(collection);
  }
  if (query && query.trim()) {
    const q = `%${query.trim()}%`;
    sql += ' AND (acronym LIKE ? OR title LIKE ? OR root_title LIKE ? OR opening_setting LIKE ?)';
    params.push(q, q, q, q);
  }
  sql += ` ORDER BY CASE collection
      WHEN 'dn' THEN 1 WHEN 'mn' THEN 2 WHEN 'pli-tv-vi' THEN 3 WHEN 'ud' THEN 4
      WHEN 'snp' THEN 5 WHEN 'sn' THEN 6 WHEN 'an' THEN 7 ELSE 8 END, sutta_id LIMIT 200`;
  const rows = queryObjects(sql, params);

  const counts = queryObjects(
    'SELECT collection, COUNT(*) AS cnt FROM v_sutta_locations WHERE place_slug = ? GROUP BY collection',
    [placeSlug]
  );
  return { rows, counts };
}

function sanitizeFtsQuery(raw) {
  const tokens = String(raw || '').trim().split(/\s+/).filter(Boolean)
    .map((t) => t.replace(/["'*:^()]/g, ''))
    .filter(Boolean);
  if (!tokens.length) return '';
  return tokens.map((t) => `"${t}"*`).join(' ');
}

function searchAll({ query }) {
  const ftsQ = sanitizeFtsQuery(query);
  if (!ftsQ) return { placeSlugs: [], suttaHits: [] };

  let placeSlugs = [];
  let suttaHits = [];
  try {
    placeSlugs = queryObjects(
      'SELECT slug FROM fts_places WHERE fts_places MATCH ? LIMIT 80',
      [ftsQ]
    ).map((r) => r.slug);
  } catch (_) {}

  try {
    suttaHits = queryObjects(
      'SELECT sutta_id, place_slug, acronym, title FROM fts_suttas WHERE fts_suttas MATCH ? LIMIT 60',
      [ftsQ]
    );
  } catch (_) {}

  return { placeSlugs, suttaHits };
}

self.onmessage = async (e) => {
  const { id, action, payload } = e.data || {};
  try {
    let data = null;
    if (action === 'boot') data = await bootDatabase();
    else if (action === 'getBundle') data = getBundle();
    else if (action === 'getPlaceSuttas') data = getPlaceSuttas(payload || {});
    else if (action === 'searchAll') data = searchAll(payload || {});
    else throw new Error(`Unknown worker action: ${action}`);
    self.postMessage({ id, success: true, data });
  } catch (err) {
    self.postMessage({ id, success: false, error: err?.message || String(err) });
  }
};
