"""Deterministic compiler from C:\\buddhism\\map\\ datasets into databases/buddha_map.db."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Optional

from deeper_dhamma.config import (
    BUDDHA_MAP_DB_PATH,
    BUDDHISM_MAP_DIR,
    SOUTH_ASIA_LANDMASS_PATH,
    WORLD_LANDMASS_PATH,
)

TIER1_ANCHOR_SLUGS = frozenset({
    "lumbini", "kapilavatthu", "savatthi", "kosambi", "baranasi", "uruvela",
    "rajagaha", "vesali", "kusinara", "campa", "indapatta", "ujjeni",
    "patitthana", "takkasila",
})

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE map_metadata (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    key TEXT UNIQUE NOT NULL,
    value TEXT NOT NULL
);

CREATE TABLE phases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    sort_order INTEGER NOT NULL,
    title TEXT NOT NULL,
    ages TEXT,
    years_of_ministry TEXT,
    color TEXT NOT NULL,
    route_certainty TEXT NOT NULL,
    summary TEXT NOT NULL
);

CREATE TABLE places (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    pali_name TEXT NOT NULL,
    english_name TEXT NOT NULL,
    modern_name TEXT NOT NULL DEFAULT '',
    modern_state TEXT NOT NULL DEFAULT '',
    modern_country TEXT NOT NULL DEFAULT 'India',
    category TEXT NOT NULL,
    polity TEXT NOT NULL DEFAULT '',
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    coord_confidence TEXT NOT NULL DEFAULT 'medium',
    coord_source TEXT NOT NULL DEFAULT '',
    identification_notes TEXT NOT NULL DEFAULT '',
    dppn_summary TEXT NOT NULL DEFAULT '',
    vassas_json TEXT NOT NULL DEFAULT '[]',
    sutta_count INTEGER NOT NULL DEFAULT 0,
    display_tier INTEGER NOT NULL DEFAULT 3
);

CREATE TABLE timeline_stops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    sequence_order INTEGER NOT NULL,
    phase_id INTEGER NOT NULL REFERENCES phases(id),
    place_id INTEGER NOT NULL REFERENCES places(id),
    age INTEGER,
    vassa INTEGER,
    time_note TEXT NOT NULL DEFAULT '',
    source_stratum TEXT NOT NULL,
    sequence_certainty TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    people_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE vassa_retreats (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vassa INTEGER UNIQUE NOT NULL,
    buddha_age INTEGER NOT NULL,
    place_id INTEGER REFERENCES places(id),
    has_physical_location INTEGER NOT NULL DEFAULT 1,
    pali_location TEXT NOT NULL,
    english_location TEXT NOT NULL,
    source_stratum TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE polities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    pali_name TEXT NOT NULL,
    layer TEXT NOT NULL,
    governance_type TEXT NOT NULL,
    capital TEXT,
    capital_place_id INTEGER REFERENCES places(id),
    rulers TEXT,
    style_json TEXT NOT NULL DEFAULT '{}',
    geometry_json TEXT NOT NULL,
    dppn_summary TEXT NOT NULL DEFAULT ''
);

CREATE TABLE routes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    phase_id INTEGER REFERENCES phases(id),
    name TEXT NOT NULL,
    is_buddha_journey INTEGER NOT NULL DEFAULT 1,
    sequence_certainty TEXT NOT NULL,
    color TEXT NOT NULL,
    total_km REAL,
    geometry_json TEXT NOT NULL,
    waypoints_json TEXT NOT NULL DEFAULT '[]',
    source_refs_json TEXT NOT NULL DEFAULT '[]',
    description TEXT NOT NULL DEFAULT ''
);

CREATE TABLE rivers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    pali_name TEXT NOT NULL,
    english_name TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    geometry_json TEXT NOT NULL
);

CREATE TABLE landmass_geometries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    scope TEXT NOT NULL DEFAULT 'south_asia',
    name TEXT NOT NULL,
    geometry_json TEXT NOT NULL
);

CREATE TABLE physical_features (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    layer TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    props_json TEXT NOT NULL DEFAULT '{}',
    geometry_json TEXT NOT NULL
);
CREATE INDEX idx_physical_layer ON physical_features(layer);

CREATE TABLE sutta_locations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    place_id INTEGER NOT NULL REFERENCES places(id),
    sutta_id TEXT NOT NULL,
    acronym TEXT NOT NULL,
    collection TEXT NOT NULL,
    title TEXT NOT NULL,
    root_title TEXT NOT NULL DEFAULT '',
    opening_setting TEXT NOT NULL DEFAULT '',
    sc_url TEXT NOT NULL,
    setting_type TEXT NOT NULL DEFAULT 'setting',
    UNIQUE(place_id, sutta_id)
);

CREATE TABLE stop_suttas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stop_id INTEGER NOT NULL REFERENCES timeline_stops(id),
    sutta_id TEXT NOT NULL,
    acronym TEXT NOT NULL,
    title TEXT NOT NULL,
    root_title TEXT NOT NULL DEFAULT '',
    sc_url TEXT NOT NULL,
    UNIQUE(stop_id, sutta_id)
);

CREATE TABLE vassa_suttas (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    vassa_id INTEGER NOT NULL REFERENCES vassa_retreats(id),
    sutta_id TEXT NOT NULL,
    acronym TEXT NOT NULL,
    title TEXT NOT NULL,
    sc_url TEXT NOT NULL,
    UNIQUE(vassa_id, sutta_id)
);

CREATE INDEX idx_places_category ON places(category);
CREATE INDEX idx_places_sutta_count ON places(sutta_count DESC);
CREATE INDEX idx_stops_order ON timeline_stops(sequence_order);
CREATE INDEX idx_stops_phase ON timeline_stops(phase_id);
CREATE INDEX idx_stops_place ON timeline_stops(place_id);
CREATE INDEX idx_sutta_loc_place ON sutta_locations(place_id);
CREATE INDEX idx_sutta_loc_col ON sutta_locations(collection);

CREATE VIRTUAL TABLE fts_places USING fts5(
    slug UNINDEXED,
    pali_name,
    english_name,
    modern_name,
    polity,
    dppn_summary,
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE VIRTUAL TABLE fts_suttas USING fts5(
    sutta_id UNINDEXED,
    place_slug UNINDEXED,
    acronym,
    title,
    root_title,
    opening_setting,
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE VIEW v_timeline_stops AS
SELECT
    ts.id,
    ts.slug,
    ts.sequence_order,
    ph.slug AS phase_slug,
    ph.title AS phase_title,
    ph.color AS phase_color,
    pl.slug AS place_slug,
    pl.pali_name AS place_name,
    pl.modern_name,
    pl.lat,
    pl.lng,
    pl.coord_confidence,
    ts.age,
    ts.vassa,
    ts.time_note,
    ts.source_stratum,
    ts.sequence_certainty,
    ts.title,
    ts.summary,
    ts.people_json
FROM timeline_stops ts
JOIN phases ph ON ph.id = ts.phase_id
JOIN places pl ON pl.id = ts.place_id
ORDER BY ts.sequence_order;

CREATE VIEW v_vassa_retreats AS
SELECT
    vr.id,
    vr.vassa,
    vr.buddha_age,
    pl.slug AS place_slug,
    pl.pali_name AS place_name,
    pl.modern_name,
    pl.lat,
    pl.lng,
    pl.coord_confidence,
    vr.has_physical_location,
    vr.pali_location,
    vr.english_location,
    vr.source_stratum,
    vr.notes
FROM vassa_retreats vr
LEFT JOIN places pl ON pl.id = vr.place_id
ORDER BY vr.vassa;

CREATE VIEW v_sutta_locations AS
SELECT
    sl.id,
    pl.slug AS place_slug,
    pl.pali_name AS place_name,
    sl.sutta_id,
    sl.acronym,
    sl.collection,
    sl.title,
    sl.root_title,
    sl.opening_setting,
    sl.sc_url,
    sl.setting_type
FROM sutta_locations sl
JOIN places pl ON pl.id = sl.place_id;

CREATE VIEW v_polities AS
SELECT
    po.id,
    po.slug,
    po.pali_name,
    po.layer,
    po.governance_type,
    po.capital,
    pl.slug AS capital_place_slug,
    po.rulers,
    po.style_json,
    po.geometry_json,
    po.dppn_summary
FROM polities po
LEFT JOIN places pl ON pl.id = po.capital_place_id;

CREATE VIEW v_routes AS
SELECT
    rt.id,
    rt.slug,
    ph.slug AS phase_slug,
    rt.name,
    rt.is_buddha_journey,
    rt.sequence_certainty,
    rt.color,
    rt.total_km,
    rt.geometry_json,
    rt.waypoints_json,
    rt.source_refs_json,
    rt.description
FROM routes rt
LEFT JOIN phases ph ON ph.id = rt.phase_id;
"""


def _read_json(path: Path) -> Any:
    """Reads and parses a UTF-8 JSON/GeoJSON file."""
    return json.loads(path.read_text(encoding="utf-8"))


def build_map_database(
    source_dir: Path | str = BUDDHISM_MAP_DIR,
    output_db: Path | str = BUDDHA_MAP_DB_PATH,
    landmass_path: Optional[Path | str] = SOUTH_ASIA_LANDMASS_PATH,
    world_landmass_path: Optional[Path | str] = WORLD_LANDMASS_PATH,
) -> Path:
    """Compiles the map datasets into a self-contained SQLite database for SQLite WASM."""
    src = Path(source_dir)
    out = Path(output_db)
    out.parent.mkdir(parents=True, exist_ok=True)

    required_files = [
        "ancient_india_places.geojson",
        "mahajanapadas_and_polities.geojson",
        "buddha_timeline.json",
        "vassa_retreats.json",
        "canonical_routes.geojson",
        "sutta_locations.json",
        "ancient_rivers.geojson",
    ]
    hasher = hashlib.sha256()
    for fname in required_files:
        fpath = src / fname
        if not fpath.exists():
            raise FileNotFoundError(f"Required map dataset missing: {fpath}")
        hasher.update(fname.encode("utf-8"))
        hasher.update(fpath.read_bytes())

    lm_path = Path(landmass_path) if landmass_path else None
    if lm_path and lm_path.exists():
        hasher.update(lm_path.name.encode("utf-8"))
        hasher.update(lm_path.read_bytes())

    wlm_path = Path(world_landmass_path) if world_landmass_path else None
    if wlm_path and wlm_path.exists():
        hasher.update(wlm_path.name.encode("utf-8"))
        hasher.update(wlm_path.read_bytes())

    phys_path = src / "ancient_india_physical.geojson"
    if phys_path.exists():
        hasher.update(phys_path.name.encode("utf-8"))
        hasher.update(phys_path.read_bytes())

    content_sha256 = hasher.hexdigest()

    places_gj = _read_json(src / "ancient_india_places.geojson")
    polities_gj = _read_json(src / "mahajanapadas_and_polities.geojson")
    timeline = _read_json(src / "buddha_timeline.json")
    vassas = _read_json(src / "vassa_retreats.json")
    routes_gj = _read_json(src / "canonical_routes.geojson")
    suttas_doc = _read_json(src / "sutta_locations.json")
    rivers_gj = _read_json(src / "ancient_rivers.geojson")
    phys_gj = _read_json(phys_path) if phys_path.exists() else {"features": []}

    with tempfile.NamedTemporaryFile(
        dir=str(out.parent), prefix=".buddha_map_", suffix=".db", delete=False
    ) as tmp:
        tmp_path = Path(tmp.name)

    conn: Optional[sqlite3.Connection] = None
    try:
        conn = sqlite3.connect(str(tmp_path))
        conn.executescript(SCHEMA_SQL)

        phase_id_by_slug: Dict[str, int] = {}
        for ph in timeline["phases"]:
            cur = conn.execute(
                """INSERT INTO phases (slug, sort_order, title, ages, years_of_ministry, color, route_certainty, summary)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    ph["phase_id"],
                    int(ph["order"]),
                    ph["title"],
                    ph.get("ages"),
                    ph.get("years_of_ministry"),
                    ph["color"],
                    ph["route_certainty"],
                    ph["summary"],
                ),
            )
            phase_id_by_slug[ph["phase_id"]] = int(cur.lastrowid)

        stop_place_slugs = {st["place_id"] for st in timeline["stops"] if st.get("place_id")}
        vassa_place_slugs = {vr["place_id"] for vr in vassas["vassas"] if vr.get("place_id")}

        place_id_by_slug: Dict[str, int] = {}
        for feat in places_gj["features"]:
            pr = feat["properties"]
            slug = pr["id"]
            sutta_cnt = int(pr.get("sutta_count") or 0)
            cat_name = pr.get("category") or "town_village"
            if slug in TIER1_ANCHOR_SLUGS:
                tier = 1
            elif (
                cat_name == "capital_city"
                or slug in stop_place_slugs
                or slug in vassa_place_slugs
                or sutta_cnt >= 3
            ):
                tier = 2
            else:
                tier = 3

            lng, lat = feat["geometry"]["coordinates"][:2]
            cur = conn.execute(
                """INSERT INTO places (
                       slug, pali_name, english_name, modern_name, modern_state, modern_country,
                       category, polity, lat, lng, coord_confidence, coord_source,
                       identification_notes, dppn_summary, vassas_json, sutta_count, display_tier
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    slug,
                    pr["pali_name"],
                    pr.get("english_name") or pr["pali_name"],
                    pr.get("modern_name") or "",
                    pr.get("modern_state") or "",
                    pr.get("modern_country") or "India",
                    cat_name,
                    pr.get("polity") or "",
                    float(lat),
                    float(lng),
                    pr.get("coord_confidence") or "medium",
                    pr.get("coord_source") or "",
                    pr.get("identification_notes") or "",
                    pr.get("dppn_summary") or "",
                    json.dumps(pr.get("vassas_spent") or [], ensure_ascii=False),
                    sutta_cnt,
                    tier,
                ),
            )
            place_id_by_slug[pr["id"]] = int(cur.lastrowid)
            conn.execute(
                """INSERT INTO fts_places (slug, pali_name, english_name, modern_name, polity, dppn_summary)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    pr["id"],
                    pr["pali_name"],
                    pr.get("english_name") or pr["pali_name"],
                    pr.get("modern_name") or "",
                    pr.get("polity") or "",
                    pr.get("dppn_summary") or "",
                ),
            )

        for st in timeline["stops"]:
            cur = conn.execute(
                """INSERT INTO timeline_stops (
                       slug, sequence_order, phase_id, place_id, age, vassa, time_note,
                       source_stratum, sequence_certainty, title, summary, people_json
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    st["stop_id"],
                    int(st["sequence_order"]),
                    phase_id_by_slug[st["phase_id"]],
                    place_id_by_slug[st["place_id"]],
                    st.get("age"),
                    st.get("vassa"),
                    st.get("time_note") or "",
                    st["source_stratum"],
                    st["sequence_certainty"],
                    st["title"],
                    st["summary"],
                    json.dumps(st.get("people_met") or [], ensure_ascii=False),
                ),
            )
            stop_pk = int(cur.lastrowid)
            for sr in st.get("suttas") or []:
                conn.execute(
                    """INSERT OR IGNORE INTO stop_suttas (stop_id, sutta_id, acronym, title, root_title, sc_url)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        stop_pk,
                        sr["sutta_id"],
                        sr.get("acronym") or sr["sutta_id"].upper(),
                        sr.get("title") or sr["sutta_id"],
                        sr.get("root_title") or "",
                        sr.get("sc_url") or "",
                    ),
                )

        for vr in vassas["vassas"]:
            pl_fk = place_id_by_slug.get(vr["place_id"]) if vr.get("place_id") else None
            cur = conn.execute(
                """INSERT INTO vassa_retreats (
                       vassa, buddha_age, place_id, has_physical_location,
                       pali_location, english_location, source_stratum, notes
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    int(vr["vassa"]),
                    int(vr["buddha_age"]),
                    pl_fk,
                    1 if vr.get("has_physical_location", True) else 0,
                    vr["pali_location"],
                    vr["english_location"],
                    vr["source_stratum"],
                    vr.get("notes") or "",
                ),
            )
            vr_pk = int(cur.lastrowid)
            for sr in vr.get("text_refs") or []:
                conn.execute(
                    """INSERT OR IGNORE INTO vassa_suttas (vassa_id, sutta_id, acronym, title, sc_url)
                       VALUES (?, ?, ?, ?, ?)""",
                    (
                        vr_pk,
                        sr["sutta_id"],
                        sr.get("acronym") or sr["sutta_id"].upper(),
                        sr.get("title") or sr["sutta_id"],
                        sr.get("sc_url") or "",
                    ),
                )

        for feat in polities_gj["features"]:
            pr = feat["properties"]
            cap_fk = place_id_by_slug.get(pr.get("capital_id")) if pr.get("capital_id") else None
            conn.execute(
                """INSERT INTO polities (
                       slug, pali_name, layer, governance_type, capital, capital_place_id,
                       rulers, style_json, geometry_json, dppn_summary
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    pr["id"],
                    pr["pali_name"],
                    pr["layer"],
                    pr["governance_type"],
                    pr.get("capital"),
                    cap_fk,
                    pr.get("rulers_in_buddhas_time"),
                    json.dumps(pr.get("style") or {}, ensure_ascii=False),
                    json.dumps(feat["geometry"], ensure_ascii=False),
                    pr.get("dppn_summary") or "",
                ),
            )

        for feat in routes_gj["features"]:
            pr = feat["properties"]
            ph_fk = phase_id_by_slug.get(pr.get("phase_id")) if pr.get("phase_id") else None
            wp_payload = pr.get("waypoints") if "waypoints" in pr else pr.get("recipients", [])
            conn.execute(
                """INSERT INTO routes (
                       slug, phase_id, name, is_buddha_journey, sequence_certainty,
                       color, total_km, geometry_json, waypoints_json, source_refs_json, description
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    pr["route_id"],
                    ph_fk,
                    pr["name"],
                    1 if pr.get("is_buddha_journey", True) else 0,
                    pr["sequence_certainty"],
                    pr["color"],
                    pr.get("total_straight_line_km"),
                    json.dumps(feat["geometry"], ensure_ascii=False),
                    json.dumps(wp_payload, ensure_ascii=False),
                    json.dumps(pr.get("source_refs") or [], ensure_ascii=False),
                    pr.get("description") or "",
                ),
            )

        for feat in rivers_gj["features"]:
            pr = feat["properties"]
            conn.execute(
                """INSERT INTO rivers (slug, pali_name, english_name, notes, geometry_json)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    pr["id"],
                    pr["pali_name"],
                    pr["english_name"],
                    pr.get("notes") or "",
                    json.dumps(feat["geometry"], ensure_ascii=False),
                ),
            )

        if wlm_path and wlm_path.exists():
            wlm_gj = _read_json(wlm_path)
            for idx, feat in enumerate(wlm_gj.get("features") or [], start=1):
                conn.execute(
                    """INSERT INTO landmass_geometries (slug, scope, name, geometry_json)
                       VALUES (?, 'world', ?, ?)""",
                    (
                        f"world_{idx}",
                        str((feat.get("properties") or {}).get("featurecla") or f"world_{idx}"),
                        json.dumps(feat["geometry"], ensure_ascii=False),
                    ),
                )

        if lm_path and lm_path.exists():
            lm_gj = _read_json(lm_path)
            for idx, feat in enumerate(lm_gj.get("features") or [], start=1):
                conn.execute(
                    """INSERT INTO landmass_geometries (slug, scope, name, geometry_json)
                       VALUES (?, 'south_asia', ?, ?)""",
                    (
                        f"landmass_{idx}",
                        str((feat.get("properties") or {}).get("featurecla") or f"landmass_{idx}"),
                        json.dumps(feat["geometry"], ensure_ascii=False),
                    ),
                )

        for rec in suttas_doc["records"]:
            pl_fk = place_id_by_slug.get(rec["place_id"])
            if not pl_fk:
                continue
            conn.execute(
                """INSERT OR IGNORE INTO sutta_locations (
                       place_id, sutta_id, acronym, collection, title, root_title, opening_setting, sc_url, setting_type
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    pl_fk,
                    rec["sutta_id"],
                    rec["acronym"],
                    rec["collection"],
                    rec["title"],
                    rec.get("root_title") or "",
                    rec.get("opening_setting") or "",
                    rec["sc_url"],
                    rec.get("setting_type") or "setting",
                ),
            )
            conn.execute(
                """INSERT INTO fts_suttas (sutta_id, place_slug, acronym, title, root_title, opening_setting)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    rec["sutta_id"],
                    rec["place_id"],
                    rec["acronym"],
                    rec["title"],
                    rec.get("root_title") or "",
                    rec.get("opening_setting") or "",
                ),
            )

        for idx, feat in enumerate(phys_gj.get("features") or [], start=1):
            pr = dict(feat.get("properties") or {})
            lyr = str(pr.pop("layer", "") or "other")
            slug = str(pr.pop("id", "") or f"phys_{lyr}_{idx}")
            nm = str(pr.pop("name", "") or "")
            conn.execute(
                """INSERT INTO physical_features (slug, layer, name, props_json, geometry_json)
                   VALUES (?, ?, ?, ?, ?)""",
                (
                    slug,
                    lyr,
                    nm,
                    json.dumps(pr, ensure_ascii=False),
                    json.dumps(feat["geometry"], ensure_ascii=False),
                ),
            )

        sutta_records = suttas_doc["records"]
        unique_sutta_ids = {r["sutta_id"] for r in sutta_records}
        setting_records = [r for r in sutta_records if (r.get("setting_type") or "setting") == "setting"]
        mention_records = [r for r in sutta_records if r.get("setting_type") == "mention"]
        vinaya_ids = {r["sutta_id"] for r in sutta_records if r.get("collection") == "pli-tv-vi"}
        nikaya_ids = unique_sutta_ids - vinaya_ids

        meta_pairs = {
            "schema_version": "3",
            "content_sha256": content_sha256,
            "built_at": str(int(time.time())),
            "places_count": str(len(place_id_by_slug)),
            "stops_count": str(len(timeline["stops"])),
            "vassas_count": str(len(vassas["vassas"])),
            "suttas_count": str(len(sutta_records)),
            "sutta_settings_count": str(len(setting_records)),
            "sutta_mentions_count": str(len(mention_records)),
            "unique_suttas_count": str(len(unique_sutta_ids)),
            "nikaya_texts_count": str(len(nikaya_ids)),
            "vinaya_texts_count": str(len(vinaya_ids)),
            "polities_count": str(len(polities_gj["features"])),
            "routes_count": str(len(routes_gj["features"])),
            "rivers_count": str(len(rivers_gj["features"])),
            "physical_features_count": str(len(phys_gj.get("features") or [])),
        }
        for k, v in meta_pairs.items():
            conn.execute("INSERT INTO map_metadata (key, value) VALUES (?, ?)", (k, v))

        conn.commit()
        conn.execute("PRAGMA journal_mode = DELETE;")
        conn.execute("VACUUM;")
        conn.close()
        conn = None
        tmp_path.replace(out)
    except Exception:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        tmp_path.unlink(missing_ok=True)
        raise

    print(f"[+] Built {out} ({out.stat().st_size:,} bytes, sha256={content_sha256[:12]})")
    return out
