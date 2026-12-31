"""Hermetic unit and integration tests for Ancient India Map DB compilation,
static site export, CLI routing, and Portal card integration.
"""

from __future__ import annotations

from contextlib import closing
import gzip
import json
import sqlite3
from pathlib import Path
from unittest.mock import patch

import pytest

from deeper_dhamma.build_map import build_map_database
from deeper_dhamma.cli import main
from deeper_dhamma.config import get_site_config
from deeper_dhamma.export_web import (
    _is_dist_stale,
    export_map_site,
    export_portal_site,
)


def _create_minimal_map_source(src_dir: Path) -> Path:
    src_dir.mkdir(parents=True, exist_ok=True)
    (src_dir / "ancient_india_places.geojson").write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [82.0403, 27.5094]},
                "properties": {
                    "id": "savatthi",
                    "pali_name": "Sāvatthī",
                    "english_name": "Savatthi",
                    "modern_name": "Saheth-Maheth, UP, India",
                    "modern_state": "Uttar Pradesh",
                    "modern_country": "India",
                    "category": "capital_city",
                    "polity": "Kosala",
                    "coord_confidence": "high",
                    "coord_source": "verified",
                    "identification_notes": "Capital of Kosala",
                    "dppn_summary": "Chief residence of the Buddha.",
                    "vassas_spent": [14, 21],
                    "sutta_count": 1,
                },
            }
        ],
    }), encoding="utf-8")

    (src_dir / "mahajanapadas_and_polities.geojson").write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Polygon", "coordinates": [[[81.5, 27.0], [82.5, 27.0], [82.5, 28.0], [81.5, 28.0], [81.5, 27.0]]]},
                "properties": {
                    "id": "kosala",
                    "pali_name": "Kosala",
                    "layer": "Mahajanapadas",
                    "governance_type": "monarchy",
                    "capital": "Sāvatthī",
                    "capital_id": "savatthi",
                    "rulers_in_buddhas_time": "King Pasenadi",
                    "style": {"color": "#7c3592", "fillColor": "#7c3592"},
                    "dppn_summary": "Kingdom of Kosala.",
                },
            }
        ],
    }), encoding="utf-8")

    (src_dir / "buddha_timeline.json").write_text(json.dumps({
        "phases": [
            {
                "phase_id": "savatthi_years",
                "order": 5,
                "title": "The Settled Sāvatthī Years",
                "ages": "56–79",
                "years_of_ministry": "Vassas 21–44",
                "color": "#9b1c31",
                "route_certainty": "uncertain_dry_season_order",
                "summary": "24 rains retreats in Savatthi.",
            }
        ],
        "stops": [
            {
                "stop_id": "41_savatthi_vassas21_44",
                "sequence_order": 1,
                "phase_id": "savatthi_years",
                "place_id": "savatthi",
                "age": 55,
                "vassa": 21,
                "time_note": "Vassas 21–44",
                "source_stratum": "pali_commentary_and_canon",
                "sequence_certainty": "commentarial_vassa",
                "title": "Sāvatthī: Jetavana & Pubbārāma",
                "summary": "Anchored in Savatthi.",
                "people_met": ["Anāthapiṇḍika"],
                "suttas": [{"sutta_id": "mn26", "acronym": "MN 26", "title": "The Noble Quest", "root_title": "Pāsarāsisutta", "sc_url": "https://suttacentral.net/mn26/en/sujato"}],
            }
        ],
    }), encoding="utf-8")

    (src_dir / "vassa_retreats.json").write_text(json.dumps({
        "vassas": [
            {
                "vassa": 14,
                "buddha_age": 48,
                "place_id": "savatthi",
                "has_physical_location": True,
                "pali_location": "Jetavanamahāvihāre",
                "english_location": "Jetavana, Sāvatthī",
                "source_stratum": "pali_commentary",
                "notes": "14th Vassa",
                "text_refs": [],
            },
            {
                "vassa": 7,
                "buddha_age": 41,
                "place_id": None,
                "has_physical_location": False,
                "pali_location": "Tāvatiṁsabhavane",
                "english_location": "Tāvatiṁsa Heaven",
                "source_stratum": "pali_commentary_cosmological",
                "notes": "Cosmological realm",
                "text_refs": [],
            },
        ]
    }), encoding="utf-8")

    (src_dir / "canonical_routes.geojson").write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": [[82.0403, 27.5094], [83.0, 27.5]]},
                "properties": {
                    "route_id": "test_route",
                    "name": "Test Route",
                    "phase_id": "savatthi_years",
                    "is_buddha_journey": True,
                    "sequence_certainty": "high",
                    "color": "#f59e0b",
                    "total_straight_line_km": 95.0,
                    "waypoints": [{"order": 1, "place_id": "savatthi", "pali_name": "Sāvatthī"}],
                    "source_refs": ["MN 26"],
                    "description": "Test route description",
                },
            }
        ],
    }), encoding="utf-8")

    (src_dir / "sutta_locations.json").write_text(json.dumps({
        "records": [
            {
                "sutta_id": "mn26",
                "acronym": "MN 26",
                "collection": "mn",
                "title": "The Noble Quest",
                "root_title": "Pāsarāsisutta",
                "place_id": "savatthi",
                "opening_setting": "At one time the Buddha was staying near Sāvatthī in Jeta's Grove.",
                "sc_url": "https://suttacentral.net/mn26/en/sujato",
            }
        ]
    }), encoding="utf-8")

    (src_dir / "ancient_rivers.geojson").write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": [[81.8, 27.8], [82.1, 27.5]]},
                "properties": {"id": "aciravati", "pali_name": "Aciravatī", "english_name": "Rapti River", "notes": "Flows past Savatthi."},
            }
        ],
    }), encoding="utf-8")

    (src_dir / "ancient_india_physical.geojson").write_text(json.dumps({
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": {"type": "Polygon", "coordinates": [[[80.0, 27.0], [83.0, 27.0], [83.0, 28.5], [80.0, 28.5], [80.0, 27.0]]]},
                "properties": {"id": "elev_200", "layer": "elevation_band", "name": "Foothills (200m+)", "elevation_m": 200, "rank": 1},
            }
        ],
    }), encoding="utf-8")
    return src_dir


def test_map_site_config_and_cli_parsing():
    cfg = get_site_config("map")
    assert cfg["domain"] == "map.deeperdhamma.com"
    assert cfg["default_remote"] == "map-pages"

    with patch("deeper_dhamma.cli.cmd_web") as mock_cmd:
        main(["web", "--build", "--site", "map"])
        mock_cmd.assert_called_once()
        assert mock_cmd.call_args[0][0].site == "map"


def test_build_map_database_and_export_map_site(tmp_path: Path, monkeypatch):
    src_dir = _create_minimal_map_source(tmp_path / "map_src")
    db_path = tmp_path / "buddha_map.db"
    out_dir = tmp_path / "dist_map"

    built_db = build_map_database(source_dir=src_dir, output_db=db_path, landmass_path=None, world_landmass_path=None)
    assert built_db.exists()

    with closing(sqlite3.connect(str(built_db))) as conn:
        assert conn.execute("SELECT COUNT(*) FROM places").fetchone()[0] == 1
        assert conn.execute("SELECT display_tier FROM places WHERE slug='savatthi'").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM timeline_stops").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM vassa_retreats").fetchone()[0] == 2
        assert conn.execute("SELECT COUNT(*) FROM v_vassa_retreats WHERE has_physical_location = 0").fetchone()[0] == 1
        assert conn.execute("SELECT slug FROM fts_places WHERE fts_places MATCH 'savatthi'").fetchone()[0] == "savatthi"
        assert conn.execute("SELECT COUNT(*) FROM physical_features WHERE layer='elevation_band'").fetchone()[0] == 1

    monkeypatch.setattr("deeper_dhamma.export_web.BUDDHISM_MAP_DIR", src_dir)
    monkeypatch.setattr("deeper_dhamma.export_web.BUDDHA_MAP_DB_PATH", db_path)

    exported = export_map_site(output_dir=out_dir)
    assert (exported / "index.html").exists()
    assert (exported / "404.html").exists()
    assert (exported / "svc_worker.js").exists()
    assert (exported / "buddha_map.db.gz").exists()
    assert (exported / "db_manifest.json").exists()
    assert (exported / "vendor" / "leaflet.js").exists()
    assert (exported / "fonts" / "material_symbols_outlined.woff2").exists()
    assert (exported / "CNAME").read_text(encoding="utf-8").strip() == "map.deeperdhamma.com"

    # Verify gzipped payload is a valid SQLite DB
    raw_bytes = gzip.decompress((exported / "buddha_map.db.gz").read_bytes())
    assert raw_bytes[:15] == b"SQLite format 3"

    # Verify static-only rebuild and staleness check
    assert not _is_dist_stale(exported, site="map")
    export_map_site(output_dir=out_dir, static_only=True)
    assert (exported / "db_manifest.json").exists()

    # Verify site_data snapshot archiving on content change
    archive_dir = tmp_path / "site_data_map"
    places_path = src_dir / "ancient_india_places.geojson"
    places_doc = json.loads(places_path.read_text(encoding="utf-8"))
    places_doc["features"][0]["properties"]["identification_notes"] = "Updated note"
    places_path.write_text(json.dumps(places_doc), encoding="utf-8")
    export_map_site(output_dir=out_dir, snapshot_archive_dir=archive_dir, max_snapshots=5)
    snaps = [p for p in archive_dir.iterdir() if p.is_dir()]
    assert len(snaps) == 1
    assert (snaps[0] / "buddha_map.db.gz").exists()
    assert (snaps[0] / "db_manifest.json").exists()
    assert (snaps[0] / "snapshot_meta.json").exists()


def test_export_portal_site_includes_map_card_and_local_port(tmp_path: Path):
    dd_dir = tmp_path / "dd"
    bp_dir = tmp_path / "bp"
    map_dir = tmp_path / "map"
    portal_dir = tmp_path / "portal"
    for d in (dd_dir, bp_dir, map_dir):
        d.mkdir(parents=True)

    (map_dir / "db_manifest.json").write_text(json.dumps({
        "places_count": 210,
        "stops_count": 65,
        "suttas_count": 1848,
    }), encoding="utf-8")

    out = export_portal_site(
        output_dir=portal_dir,
        dd_dir=dd_dir,
        bp_dir=bp_dir,
        map_dir=map_dir,
        local_ports={"dd": 34267, "bp": 34268, "map": 34269},
    )
    html = (out / "index.html").read_text(encoding="utf-8")
    assert "map.deeperdhamma.com" in html
    assert "210 sites · 65 stops · 1,848 suttas" in html
    assert '"localMapPort": 34269' in html
