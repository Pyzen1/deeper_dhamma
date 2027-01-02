"""
Exports all 65 Walk Path stops (45 unique places) from databases/buddha_map.db
into game/src/data/walk_path_recipes.js using 8 canonical physiographic
archetypes loaded from game/tools/terrain_archetypes.json.

Usage:
    python tools/export_walk_path_terrain.py --run
"""

from __future__ import annotations

import argparse
import json
import math
import sqlite3
from pathlib import Path
from typing import Any

TOOLS_DIR = Path(__file__).resolve().parent
GAME_DIR = TOOLS_DIR.parent
DEFAULT_DB = GAME_DIR.parent / "databases" / "buddha_map.db"
OUT_JS = GAME_DIR / "src" / "data" / "walk_path_recipes.js"
ARCHETYPES_JSON = TOOLS_DIR / "terrain_archetypes.json"

_ARCHETYPE_CONFIG = json.loads(ARCHETYPES_JSON.read_text(encoding="utf-8"))
TERRAIN_ARCHETYPES: dict[str, dict[str, Any]] = _ARCHETYPE_CONFIG["TERRAIN_ARCHETYPES"]
FLAGSHIP_BIOME_STOPS: dict[str, int] = _ARCHETYPE_CONFIG["FLAGSHIP_BIOME_STOPS"]
PLACE_ARCHETYPES: dict[str, str] = _ARCHETYPE_CONFIG["PLACE_ARCHETYPES"]
PLACE_SETTLEMENTS: dict[str, dict[str, Any]] = _ARCHETYPE_CONFIG["PLACE_SETTLEMENTS"]


def compute_archetype_zones(archetype_id: str, place_slug: str, place_name: str, stop_order: int) -> list[dict[str, Any]]:
    """Returns 4 curated camera/landmark jump zones matching the terrain geometry."""
    if place_slug == "uruvela":
        return [
            {"id": "bodhimanda", "label": "Bodhimaṇḍa Sacred Pipal", "x": -6, "z": 0, "yaw": 0.62, "dist": 36},
            {"id": "neranjara_sand", "label": "Braided Nerañjarā Sandbars", "x": 18, "z": 6, "yaw": 0.92, "dist": 44},
            {"id": "senanigama_ford", "label": "Senānigama Sandbank Ford", "x": 4, "z": 36, "yaw": 0.45, "dist": 40},
            {"id": "uruvela_grove", "label": "Uruvelā Terrace Edge", "x": -46, "z": 24, "yaw": 0.72, "dist": 38},
        ]
    if place_slug == "gaya":
        return [
            {"id": "gayasisa_dome", "label": "Gayāsīsa Granite Dome", "x": -22, "z": -16, "yaw": 0.56, "dist": 42},
            {"id": "neranjara_sand", "label": "Phalgu Braided Sands", "x": 20, "z": 8, "yaw": 0.94, "dist": 44},
            {"id": "pipal_terrace", "label": "Sacred Fig Terrace", "x": -16, "z": 20, "yaw": 0.68, "dist": 36},
            {"id": "granite_ridge", "label": "South Gneiss Outcrop", "x": -44, "z": 28, "yaw": 0.42, "dist": 40},
        ]
    if place_slug == "kusinara":
        return [
            {"id": "twin_sala", "label": "Upavattana Twin Sāla", "x": -18, "z": -6, "yaw": 0.56, "dist": 36},
            {"id": "hirannavati_ford", "label": "Hiraññavatī Pebble Ford", "x": 26, "z": 2, "yaw": 1.05, "dist": 38},
            {"id": "mallian_glade", "label": "Sal Blossom Glade", "x": -36, "z": 28, "yaw": 0.48, "dist": 36},
            {"id": "ramabhar_marsh", "label": "Bhat Silt Wetland", "x": -46, "z": -24, "yaw": 0.72, "dist": 38},
        ]
    if place_slug == "payagapatitthana":
        return [
            {"id": "sangam_spit", "label": "Gaṅgā–Yamunā Sangam", "x": -8, "z": -4, "yaw": 0.68, "dist": 46},
            {"id": "yamuna_ghat", "label": "Stepped Bathing Ghat", "x": -24, "z": 18, "yaw": 0.88, "dist": 38},
            {"id": "kankar_bluff", "label": "Kankar Plateau Rim", "x": -44, "z": -16, "yaw": 0.52, "dist": 42},
            {"id": "sandspit_ford", "label": "Confluence Sandspit", "x": 22, "z": 8, "yaw": 1.12, "dist": 44},
        ]
    if place_slug == "palileyya":
        return [
            {"id": "bhaddasala", "label": "Bhaddasāla & Elephant", "x": -7, "z": -2, "yaw": 0.62, "dist": 34},
            {"id": "kankar_gully", "label": "Rakkhita Ravine Edge", "x": -40, "z": 24, "yaw": 0.48, "dist": 40},
            {"id": "river_bluff", "label": "Yamunā Bluff Overlook", "x": 18, "z": -10, "yaw": 0.96, "dist": 42},
            {"id": "simsapa_shade", "label": "Shaded Siṁsapā Grove", "x": -28, "z": -28, "yaw": 0.72, "dist": 36},
        ]
    if place_slug == "campa":
        return [
            {"id": "gaggara_lake", "label": "Gaggarā Lotus Lake", "x": -28, "z": -16, "yaw": 0.64, "dist": 40},
            {"id": "campaka_grove", "label": "Campaka Blossom Grove", "x": -48, "z": 18, "yaw": 0.52, "dist": 36},
            {"id": "ganga_diara", "label": "Gaṅgā Diara Levee", "x": 14, "z": -6, "yaw": 0.96, "dist": 48},
            {"id": "ferry_ghat", "label": "Riverbank Ferry Ghat", "x": 22, "z": 24, "yaw": 1.10, "dist": 42},
        ]
    if place_slug == "baranasi":
        return [
            {"id": "isipatana_park", "label": "Isipatana Deer Park", "x": -24, "z": -16, "yaw": 0.58, "dist": 40},
            {"id": "rajghat_bluff", "label": "Rajghat Kankar Bluff", "x": 14, "z": -4, "yaw": 0.94, "dist": 42},
            {"id": "sandstone_ledge", "label": "River Ghat Terrace", "x": 16, "z": 24, "yaw": 1.08, "dist": 38},
            {"id": "simsapa_glade", "label": "North Siṁsapā Glade", "x": -44, "z": 22, "yaw": 0.44, "dist": 38},
        ]

    if archetype_id == "terai_sal_foothills":
        z0_x, z0_z = (-16, -16) if place_slug == "kapilavatthu" else (-16, -6)
        return [
            {"id": "maya_tank", "label": f"{place_name} Tank & Ghat", "x": z0_x, "z": z0_z, "yaw": 0.62, "dist": 38},
            {"id": "sala_grove", "label": "Blossoming Sāla Grove", "x": -8, "z": 14, "yaw": 0.52, "dist": 36},
            {"id": "rohini_stream", "label": "Pebble Stream & Kans", "x": 28, "z": -8, "yaw": 1.02, "dist": 40},
            {"id": "terai_horizon", "label": "Himalayan Foothills View", "x": -4, "z": -28, "yaw": 0.14, "dist": 44},
        ]
    if archetype_id == "kosala_monastery_park":
        return [
            {"id": "jetavana", "label": "Jetavana Grove & Tank", "x": -49, "z": -14, "yaw": 0.62, "dist": 34},
            {"id": "savatthi", "label": "Sāvatthī Crossroad", "x": -4, "z": -24, "yaw": 0.46, "dist": 38},
            {"id": "riverbank", "label": "Aciravatī Banyan Ghat", "x": 49, "z": 13, "yaw": 1.15, "dist": 38},
            {"id": "andhavana", "label": "Andhavana Deep Sāla", "x": -34, "z": 44, "yaw": 0.58, "dist": 36},
        ]
    if archetype_id == "magadha_quartzite_hills":
        z0_x, z0_z = (-12, -16) if place_slug == "rajagaha" else (-14, -8)
        return [
            {"id": "vulture_crag", "label": "Quartzite Crag Path", "x": z0_x, "z": z0_z, "yaw": 0.62, "dist": 42},
            {"id": "hot_spring", "label": "Tapodā Hot Spring Gorge", "x": -42, "z": 14, "yaw": 0.72, "dist": 38},
            {"id": "veluvana", "label": "Bamboo & Palāsa Basin", "x": 22, "z": 12, "yaw": 0.94, "dist": 40},
            {"id": "cave_terrace", "label": "Rock-Shelter Cave Slope", "x": -8, "z": 36, "yaw": 0.44, "dist": 38},
        ]
    if archetype_id == "uruvela_braided_sandbank":
        return [
            {"id": "terrace", "label": f"{place_name} Terrace", "x": -18, "z": -6, "yaw": 0.62, "dist": 36},
            {"id": "sandbars", "label": "Braided Sandbars", "x": 18, "z": 6, "yaw": 0.92, "dist": 44},
            {"id": "inselberg", "label": "Granite-Gneiss Dome", "x": -38, "z": -20, "yaw": 0.48, "dist": 42},
            {"id": "river_ford", "label": "Shallow Sandbank Ford", "x": 8, "z": 34, "yaw": 0.55, "dist": 40},
        ]
    if archetype_id == "middle_ganga_kankar_bluff":
        z0_x, z0_z = (-14, -16) if place_slug == "kosambi" else (-12, -6)
        return [
            {"id": "bluff_rim", "label": f"{place_name} Bluff Rim", "x": z0_x, "z": z0_z, "yaw": 0.66, "dist": 40},
            {"id": "ravine_cut", "label": "Kankar Ravine & Ledges", "x": -38, "z": 20, "yaw": 0.48, "dist": 40},
            {"id": "river_ghat", "label": "Entrenched River Ghat", "x": 18, "z": 6, "yaw": 1.02, "dist": 44},
            {"id": "park_savanna", "label": "Deer-Park Savanna", "x": -34, "z": -28, "yaw": 0.54, "dist": 38},
        ]
    if archetype_id == "gangetic_diara_confluence":
        z0_z = -16 if PLACE_SETTLEMENTS.get(place_slug, {}).get("tier") == "mahanagara" else -6
        return [
            {"id": "orchard_park", "label": f"{place_name} Mango Orchard", "x": -36, "z": z0_z, "yaw": 0.58, "dist": 38},
            {"id": "chaur_lake", "label": "Chaur Oxbow Marsh", "x": -44, "z": 22, "yaw": 0.68, "dist": 40},
            {"id": "diara_levee", "label": "Diara Mega-River Levee", "x": 10, "z": -2, "yaw": 1.04, "dist": 48},
            {"id": "cetiya_ghat", "label": "Cetiya & Ferry Ghat", "x": 12, "z": 28, "yaw": 0.90, "dist": 40},
        ]
    if archetype_id == "western_doab_arid_scrub":
        z0_z = -16 if PLACE_SETTLEMENTS.get(place_slug, {}).get("tier") == "mahanagara" else -8
        return [
            {"id": "nimba_crossroad", "label": f"{place_name} Nimba Shade", "x": -10, "z": z0_z, "yaw": 0.56, "dist": 38},
            {"id": "bhur_ridge", "label": "Bhur Sand Ridge", "x": 28, "z": -16, "yaw": 0.88, "dist": 42},
            {"id": "khera_mound", "label": "Ancient Khera Mound", "x": -40, "z": 18, "yaw": 0.48, "dist": 40},
            {"id": "dry_nullah", "label": "Dry Pebble Nullah", "x": 16, "z": 28, "yaw": 1.02, "dist": 38},
        ]
    return [
        {"id": "sala_grove", "label": f"{place_name} Sāla Grove", "x": -18, "z": -6, "yaw": 0.56, "dist": 36},
        {"id": "pebble_ford", "label": "Clear Pebble Ford", "x": 24, "z": 2, "yaw": 1.04, "dist": 38},
        {"id": "cetiya_clearing", "label": "Sacred Shrine Terrace", "x": -38, "z": 24, "yaw": 0.48, "dist": 38},
        {"id": "lotus_marsh", "label": "Lotus & Cattail Marsh", "x": -44, "z": -24, "yaw": 0.72, "dist": 38},
    ]


def compute_stop_overrides(place_slug: str, stop_order: int, archetype_id: str) -> dict[str, Any]:
    """Stop-specific canonical landmarks and ecological tweaks."""
    ov: dict[str, Any] = {}
    if place_slug == "lumbini":
        ov["birthSalaAndTank"] = True
        ov["blossomColors"] = ["#f6ecc0", "#eee0a8", "#faf4d8"]
    elif place_slug == "uruvela":
        ov["bodhiTree"] = True
        ov["vajrasanaSeat"] = True
    elif place_slug == "gaya":
        ov["graniteInselberg"] = True
    elif place_slug in ("rajagaha", "pandava_hill"):
        ov["vulturePeakPath"] = True
        ov["speciesBoost"] = {"bamboo": 0.28, "palasa": 0.20}
    elif place_slug == "latthivana":
        ov["speciesBoost"] = {"palmyra": 0.48, "palasa": 0.14}
    elif place_slug == "baranasi":
        ov["isipatanaDeerPark"] = True
        ov["faunaBoost"] = {"chital": 12}
    elif place_slug == "sumsumaragiri":
        ov["vindhyanScarp"] = True
        ov["geologyBoost"] = {"sandstone_ledges": 18, "kankar_spurs": 6}
    elif place_slug == "kosambi":
        ov["yamunaRavines"] = True
        ov["geologyBoost"] = {"kankar_spurs": 16, "sandstone_ledges": 8}
    elif place_slug == "palileyya":
        ov["parileyyakaElephant"] = True
        ov["bhaddasalaTree"] = True
        ov["faunaBoost"] = {"solitary_elephant": 1, "chital": 5}
    elif place_slug == "payagapatitthana":
        ov["sangamConfluence"] = True
        ov["waterOverride"] = {
            "mode": "confluence_sangam",
            "shoalCol": "#89c0c2",
            "deepCol": "#14495e",
            "secondaryDeepCol": "#8a987c",
        }
    elif place_slug == "alavi":
        ov["speciesBoost"] = {"simsapa": 0.36, "sala": 0.24}
    elif place_slug == "veranja":
        ov["naleruNimba"] = True
        ov["speciesBoost"] = {"nimba": 0.34, "acacia": 0.38}
    elif place_slug == "campa":
        ov["gaggaraCampakaLake"] = True
        ov["speciesBoost"] = {"campaka": 0.36, "mango": 0.18}
    elif place_slug in ("vesali", "nalanda"):
        ov["speciesBoost"] = {"mango": 0.42, "palmyra": 0.16}
    elif place_slug == "kusinara":
        ov["twinSala"] = True
        ov["blossomColors"] = ["#f6ebc2", "#eedca0", "#fbf4dc"]
    elif place_slug == "makutabandhana":
        ov["cremationMound"] = True
    elif place_slug in ("anupiya", "pava"):
        ov["speciesBoost"] = {"mango": 0.42, "sala": 0.22}
    return ov


def load_rivers(con: sqlite3.Connection) -> list[dict[str, Any]]:
    rivers = []
    for row in con.execute("SELECT slug, pali_name, english_name, geometry_json FROM rivers"):
        geom = json.loads(row["geometry_json"])
        lines: list[list[list[float]]] = []
        if geom.get("type") == "LineString":
            lines.append(geom["coordinates"])
        elif geom.get("type") == "MultiLineString":
            lines.extend(geom["coordinates"])
        rivers.append(
            {
                "slug": row["slug"],
                "pali_name": row["pali_name"],
                "english_name": row["english_name"],
                "lines": lines,
            }
        )
    return rivers


def nearest_river_info(lat: float, lng: float, rivers: list[dict[str, Any]]) -> dict[str, Any] | None:
    best = None
    cos_lat = math.cos(math.radians(lat))
    for rv in rivers:
        for line in rv["lines"]:
            for i in range(len(line)):
                rlng, rlat = line[i]
                dx = (rlng - lng) * 111.0 * cos_lat
                dz = -(rlat - lat) * 111.0
                d = math.hypot(dx, dz)
                if d > 28.0:
                    continue
                if best is None or d < best["distanceKm"]:
                    i0 = max(0, i - 1)
                    i1 = min(len(line) - 1, i + 1)
                    tx = (line[i1][0] - line[i0][0]) * cos_lat
                    tz = -(line[i1][1] - lat + (lat - line[i0][1]))
                    az = math.atan2(tx, tz) if (tx != 0 or tz != 0) else 0.0
                    sx = 1 if dx >= 0 else -1
                    best = {
                        "slug": rv["slug"],
                        "paliName": rv["pali_name"],
                        "englishName": rv["english_name"],
                        "distanceKm": round(d, 1),
                        "riverSideX": sx,
                        "riverAzimuthRad": round(az, 3),
                    }
    return best


def export_recipes(db_path: Path, out_js: Path) -> None:
    if not db_path.exists():
        raise FileNotFoundError(f"Database not found: {db_path}")

    con = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        rivers = load_rivers(con)
        rows = con.execute(
            """
            SELECT
                ts.sequence_order,
                ts.slug AS stop_slug,
                ts.phase_slug,
                ts.phase_title,
                ts.phase_color,
                ts.place_slug,
                ts.place_name,
                ts.modern_name,
                ts.lat,
                ts.lng,
                ts.vassa,
                ts.age,
                ts.title,
                ts.summary,
                p.id AS place_id,
                p.category,
                p.polity,
                p.sutta_count
            FROM v_timeline_stops ts
            JOIN places p ON p.slug = ts.place_slug
            ORDER BY ts.sequence_order
            """
        ).fetchall()
    finally:
        con.close()

    stops_raw: list[dict[str, Any]] = []
    locations_by_slug: dict[str, dict[str, Any]] = {}
    archetype_counts: dict[str, int] = {k: 0 for k in TERRAIN_ARCHETYPES}

    for r in rows:
        pslug = r["place_slug"]
        arch_id = PLACE_ARCHETYPES.get(pslug, "kosala_monastery_park")
        archetype_counts[arch_id] += 1
        seq = int(r["sequence_order"])
        seed = int(r["place_id"]) * 7919 + seq * 131

        stop_fields = {
            "order": seq,
            "stopSlug": r["stop_slug"],
            "phaseSlug": r["phase_slug"],
            "phaseTitle": r["phase_title"],
            "phaseColor": r["phase_color"],
            "placeSlug": pslug,
            "age": r["age"],
            "vassa": r["vassa"],
            "title": r["title"],
            "summary": r["summary"],
            "seed": seed,
        }
        stops_raw.append(stop_fields)

        if pslug not in locations_by_slug:
            rv = nearest_river_info(float(r["lat"]), float(r["lng"]), rivers)
            zones = compute_archetype_zones(arch_id, pslug, r["place_name"], seq)
            overrides = compute_stop_overrides(pslug, seq, arch_id)
            locations_by_slug[pslug] = {
                **stop_fields,
                "placeId": int(r["place_id"]),
                "placeName": r["place_name"],
                "modernName": r["modern_name"] or "",
                "category": r["category"] or "",
                "polity": r["polity"] or "",
                "lat": round(float(r["lat"]), 4),
                "lng": round(float(r["lng"]), 4),
                "suttaCount": int(r["sutta_count"] or 0),
                "archetypeId": arch_id,
                "settlement": PLACE_SETTLEMENTS.get(pslug, {"tier": "gama", "arama": False}),
                "river": rv,
                "zones": zones,
                "overrides": overrides,
            }

    locations_out = sorted(locations_by_slug.values(), key=lambda x: x["placeName"].lower())

    out_js.parent.mkdir(parents=True, exist_ok=True)
    header = (
        "// Auto-generated by tools/export_walk_path_terrain.py --run from databases/buddha_map.db\n"
        "// Do not edit manually; regenerate with `make recipes`.\n\n"
    )
    js_body = (
        header
        + f"export const TERRAIN_ARCHETYPES = {json.dumps(TERRAIN_ARCHETYPES, ensure_ascii=False, indent=2)};\n\n"
        + f"export const FLAGSHIP_BIOME_STOPS = {json.dumps(FLAGSHIP_BIOME_STOPS, ensure_ascii=False, indent=2)};\n\n"
        + f"export const WALK_PATH_LOCATIONS = {json.dumps(locations_out, ensure_ascii=False, indent=2)};\n\n"
        + f"const _RAW_STOPS = {json.dumps(stops_raw, ensure_ascii=False, indent=2)};\n\n"
        + """const _LOC_BY_SLUG = Object.fromEntries(WALK_PATH_LOCATIONS.map((l) => [l.placeSlug, l]));
export const WALK_PATH_STOPS = _RAW_STOPS.map((s) => ({ ..._LOC_BY_SLUG[s.placeSlug], ...s }));

function mergeRecipe(stop) {
  const base = TERRAIN_ARCHETYPES[stop.archetypeId] || TERRAIN_ARCHETYPES.kosala_monastery_park;
  const ov = stop.overrides || {};
  const speciesWeights = { ...base.speciesWeights, ...(ov.speciesBoost || {}) };
  const fauna = { ...base.fauna, ...(ov.faunaBoost || {}) };
  const geology = { ...base.geology, ...(ov.geologyBoost || {}) };
  const water = { ...base.water, ...(ov.waterOverride || {}) };
  return {
    ...stop,
    archetype: base,
    textures: { ...base.textures },
    palette: { ...base.palette },
    atmosphere: { ...base.atmosphere },
    relief: { ...base.relief },
    water,
    speciesWeights,
    understory: { ...base.understory },
    geology,
    fauna,
  };
}

/**
 * Resolves a merged TerrainRecipe for a unique location placeSlug (or fallback stop number).
 * @param {string|number} slugOrKey
 */
export function getLocationRecipe(slugOrKey) {
  const k = String(slugOrKey || "").toLowerCase();
  const loc =
    WALK_PATH_LOCATIONS.find((l) => l.placeSlug.toLowerCase() === k) ||
    WALK_PATH_LOCATIONS.find((l) => l.placeName.toLowerCase() === k);
  if (loc) return mergeRecipe(loc);
  return getStopRecipe(slugOrKey);
}

/**
 * Resolves a merged TerrainRecipe for a Walk Path stop number (1..65), stopSlug,
 * or placeSlug (returning the first matching stop for a placeSlug).
 * @param {number|string} key
 */
export function getStopRecipe(key) {
  let stop = null;
  if (typeof key === "number" || /^\\d+$/.test(String(key))) {
    const ord = Number(key);
    stop = WALK_PATH_STOPS.find((s) => s.order === ord);
  } else {
    const k = String(key).toLowerCase();
    stop =
      WALK_PATH_STOPS.find((s) => s.stopSlug.toLowerCase() === k) ||
      WALK_PATH_STOPS.find((s) => s.placeSlug.toLowerCase() === k);
  }
  if (!stop) stop = WALK_PATH_STOPS.find((s) => s.placeSlug === "savatthi") || WALK_PATH_STOPS[0];
  return mergeRecipe(stop);
}
"""
    )
    out_js.write_text(js_body, encoding="utf-8")

    try:
        disp_path = out_js.relative_to(GAME_DIR)
    except ValueError:
        disp_path = out_js
    print(
        f"EXPORTED {len(locations_out)} unique locations ({len(stops_raw)} stops) "
        f"into {disp_path} ({out_js.stat().st_size:,} B)"
    )
    print("ARCHETYPE_DISTRIBUTION:", json.dumps(archetype_counts, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Export all 65 Walk Path stops from buddha_map.db into game/src/data/walk_path_recipes.js"
    )
    p.add_argument(
        "-r",
        "--run",
        action="store_true",
        help="Execute the export and write game/src/data/walk_path_recipes.js",
    )
    p.add_argument(
        "--db",
        type=Path,
        default=DEFAULT_DB,
        help="Path to buddha_map.db SQLite database (default: ../../databases/buddha_map.db)",
    )
    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if not args.run:
        parser.print_help()
        return 0
    export_recipes(args.db, OUT_JS)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
