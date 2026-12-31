"""
Exports all 65 Walk Path stops (45 unique places) from databases/buddha_map.db
into game/src/data/walk_path_recipes.js using 8 canonical physiographic
archetypes derived from Gangetic geomorphology and historical ecology.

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

GAME_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB = GAME_DIR.parent / "databases" / "buddha_map.db"
OUT_JS = GAME_DIR / "src" / "data" / "walk_path_recipes.js"

# 8 Canonical Physiographic Terrain Archetypes for Majjhimadesa
TERRAIN_ARCHETYPES: dict[str, dict[str, Any]] = {
    "terai_sal_foothills": {
        "id": "terai_sal_foothills",
        "label": "Terai Sāla Foothills",
        "subtitle": "Sub-Himalayan Bhabar–Terai Alluvial Plain & Moist Sāla Groves",
        "geologyNote": (
            "Young Himalayan silt-clay plain framed by Bhabar cobble fans, steep Siwalik/Churia "
            "foothills (+20–52 m), and distant snow-tinted Himavā peaks; gregarious Sāla groves, "
            "brick bathing tanks, pebble streams, and Kans reed marshes."
        ),
        "textures": {
            "primary": "ochre_earth",
            "secondary": "meadow_duff",
            "cliff": "cliff_quartzite",
        },
        "palette": {
            "soilTintA": "#c8a97e",
            "soilTintB": "#527d3c",
            "cliffTint": "#8a857c",
            "shoreTint": "#d2c2a2",
            "bedTint": "#3b483d",
            "slopeRockStart": 0.28,
            "aridity": 0.14,
            "calcareous": 0.22,
        },
        "atmosphere": {
            "horizonDawn": "#e9d4be",
            "horizonNoon": "#dde8ec",
            "horizonDusk": "#d6a484",
            "zenithNoon": "#5f8eb6",
            "forestTint": "#42634f",
            "fogNear": 105,
            "fogFar": 340,
            "dappleContrast": 0.86,
        },
        "relief": {
            "mode": "terai_piedmont",
            "baseAmplitude": 1.4,
            "microAmplitude": 0.22,
            "ridgeHeight": 46.0,
            "bluffHeight": 0.0,
            "northHimalaya": True,
        },
        "water": {
            "mode": "shallow_ford_stream",
            "level": -0.38,
            "halfWidth": 10.5,
            "shoalCol": "#7ec2c2",
            "deepCol": "#1f5a66",
            "secondaryDeepCol": "#1f5a66",
            "hasTank": True,
            "tankStyle": "stepped_brick",
        },
        "speciesWeights": {
            "sala": 0.44,
            "banyan": 0.12,
            "pipal": 0.08,
            "mango": 0.12,
            "bamboo": 0.10,
            "palmyra": 0.04,
            "palasa": 0.02,
            "nimba": 0.02,
            "acacia": 0.01,
            "campaka": 0.03,
            "simsapa": 0.02,
        },
        "understory": {
            "turf": 3800,
            "kusa": 110,
            "kans_reeds": 140,
            "cattails": 65,
            "ferns": 300,
            "wildflowers": 360,
            "dry_scrub": 25,
            "fallen_logs": 14,
            "vammika": 5,
            "blossom_carpet": 1,
        },
        "geology": {
            "quartzite_crags": 0,
            "sandstone_ledges": 0,
            "granite_domes": 0,
            "rock_caves": 0,
            "scree_fields": 4,
            "kankar_spurs": 0,
            "cetiya_mounds": 1,
            "stepped_ghat": 1,
            "hot_spring": 0,
            "cyclopean_walls": 0,
        },
        "fauna": {
            "chital": 7,
            "egrets": 6,
            "peafowl": 3,
            "sarus_cranes": 4,
            "vultures": 0,
            "solitary_elephant": 0,
            "butterflies": 20,
            "dragonflies": 10,
        },
    },
    "kosala_monastery_park": {
        "id": "kosala_monastery_park",
        "label": "Kosala Floodplain & Grove",
        "subtitle": "Bangar–Khadar Loam Terrace, Monastery Park & Deep Sāla Arañña",
        "geologyNote": (
            "Slightly elevated Bangar ochre-loam terrace stepping down to the meandering Aciravatī "
            "Khadar floodplain, swept pilgrim roads, sacred lotus tanks, mixed park groves, "
            "and dense dark Andhavana monsoon Sāla canopy."
        ),
        "textures": {
            "primary": "ochre_earth",
            "secondary": "meadow_duff",
            "cliff": "mossy_rock",
        },
        "palette": {
            "soilTintA": "#d8aa72",
            "soilTintB": "#5a8634",
            "cliffTint": "#7c7864",
            "shoreTint": "#d7c39d",
            "bedTint": "#2b3528",
            "slopeRockStart": 0.34,
            "aridity": 0.22,
            "calcareous": 0.14,
        },
        "atmosphere": {
            "horizonDawn": "#e8c89e",
            "horizonNoon": "#e4e1cc",
            "horizonDusk": "#d59268",
            "zenithNoon": "#6e9ab8",
            "forestTint": "#3e5947",
            "fogNear": 95,
            "fogFar": 295,
            "dappleContrast": 0.92,
        },
        "relief": {
            "mode": "bangar_floodplain",
            "baseAmplitude": 2.1,
            "microAmplitude": 0.24,
            "ridgeHeight": 30.0,
            "bluffHeight": 1.2,
            "northHimalaya": True,
        },
        "water": {
            "mode": "meandering_river",
            "level": -0.38,
            "halfWidth": 13.5,
            "shoalCol": "#79bdb5",
            "deepCol": "#113e42",
            "secondaryDeepCol": "#113e42",
            "hasTank": True,
            "tankStyle": "natural_lotus",
        },
        "speciesWeights": {
            "sala": 0.30,
            "banyan": 0.16,
            "pipal": 0.08,
            "mango": 0.16,
            "bamboo": 0.12,
            "palmyra": 0.10,
            "palasa": 0.02,
            "nimba": 0.02,
            "acacia": 0.01,
            "campaka": 0.01,
            "simsapa": 0.02,
        },
        "understory": {
            "turf": 4200,
            "kusa": 140,
            "kans_reeds": 50,
            "cattails": 30,
            "ferns": 360,
            "wildflowers": 400,
            "dry_scrub": 20,
            "fallen_logs": 16,
            "vammika": 8,
            "blossom_carpet": 0,
        },
        "geology": {
            "quartzite_crags": 0,
            "sandstone_ledges": 0,
            "granite_domes": 0,
            "rock_caves": 0,
            "scree_fields": 0,
            "kankar_spurs": 0,
            "cetiya_mounds": 0,
            "stepped_ghat": 1,
            "hot_spring": 0,
            "cyclopean_walls": 0,
        },
        "fauna": {
            "chital": 7,
            "egrets": 8,
            "peafowl": 3,
            "sarus_cranes": 0,
            "vultures": 0,
            "solitary_elephant": 0,
            "butterflies": 18,
            "dragonflies": 10,
        },
    },
    "magadha_quartzite_hills": {
        "id": "magadha_quartzite_hills",
        "label": "Magadha Quartzite Crags",
        "subtitle": "Folded Precambrian Quartzite Ridges, Caves, Hot Springs & Bamboo Valleys",
        "geologyNote": (
            "Steeply folded NE–SW Precambrian quartzite hogback ridges rising abruptly out of "
            "phyllite valleys (Rajgir–Jethian belt), featuring angular cliff crags, rock caves, "
            "Cyclopean dry-stone walls, steaming Tapodā mineral springs, Palāsa flame trees, and bamboo."
        ),
        "textures": {
            "primary": "ochre_earth",
            "secondary": "meadow_duff",
            "cliff": "cliff_quartzite",
        },
        "palette": {
            "soilTintA": "#b98a63",
            "soilTintB": "#60733b",
            "cliffTint": "#a39184",
            "shoreTint": "#bfb098",
            "bedTint": "#2b3838",
            "slopeRockStart": 0.16,
            "aridity": 0.44,
            "calcareous": 0.18,
        },
        "atmosphere": {
            "horizonDawn": "#e7b98f",
            "horizonNoon": "#e6dcc8",
            "horizonDusk": "#d1825a",
            "zenithNoon": "#658fb2",
            "forestTint": "#4c5b48",
            "fogNear": 88,
            "fogFar": 285,
            "dappleContrast": 0.88,
        },
        "relief": {
            "mode": "synclinal_valley",
            "baseAmplitude": 3.4,
            "microAmplitude": 0.34,
            "ridgeHeight": 56.0,
            "bluffHeight": 8.5,
            "northHimalaya": False,
        },
        "water": {
            "mode": "dry_nullah_or_tanks",
            "level": -0.35,
            "halfWidth": 8.0,
            "shoalCol": "#5db3ad",
            "deepCol": "#175458",
            "secondaryDeepCol": "#175458",
            "hasTank": True,
            "tankStyle": "hot_spring",
        },
        "speciesWeights": {
            "sala": 0.16,
            "banyan": 0.08,
            "pipal": 0.06,
            "mango": 0.10,
            "bamboo": 0.24,
            "palmyra": 0.12,
            "palasa": 0.16,
            "nimba": 0.03,
            "acacia": 0.03,
            "campaka": 0.00,
            "simsapa": 0.02,
        },
        "understory": {
            "turf": 2200,
            "kusa": 130,
            "kans_reeds": 20,
            "cattails": 15,
            "ferns": 220,
            "wildflowers": 260,
            "dry_scrub": 150,
            "fallen_logs": 10,
            "vammika": 4,
            "blossom_carpet": 1,
        },
        "geology": {
            "quartzite_crags": 18,
            "sandstone_ledges": 4,
            "granite_domes": 3,
            "rock_caves": 3,
            "scree_fields": 10,
            "kankar_spurs": 0,
            "cetiya_mounds": 1,
            "stepped_ghat": 1,
            "hot_spring": 1,
            "cyclopean_walls": 2,
        },
        "fauna": {
            "chital": 3,
            "egrets": 2,
            "peafowl": 4,
            "sarus_cranes": 0,
            "vultures": 9,
            "solitary_elephant": 0,
            "butterflies": 16,
            "dragonflies": 6,
        },
    },
    "uruvela_braided_sandbank": {
        "id": "uruvela_braided_sandbank",
        "label": "Braided Sandbed & Inselberg",
        "subtitle": "Wide Golden Quartz-Sand River (Nerañjarā) & Granite-Gneiss Domes",
        "geologyNote": (
            "Broad flat braided quartz-sand riverbed carrying shallow azure dry-season threads "
            "between golden sandbars and Kans islands, bordered by flat terrace ground (Sacred Pipal) "
            "and dark Chotanagpur granite-gneiss inselberg rock domes."
        ),
        "textures": {
            "primary": "river_sand",
            "secondary": "ochre_earth",
            "cliff": "cliff_quartzite",
        },
        "palette": {
            "soilTintA": "#dfbe87",
            "soilTintB": "#6b8041",
            "cliffTint": "#6e6864",
            "shoreTint": "#ead09f",
            "bedTint": "#756a52",
            "slopeRockStart": 0.20,
            "aridity": 0.56,
            "calcareous": 0.20,
        },
        "atmosphere": {
            "horizonDawn": "#f0c994",
            "horizonNoon": "#ede4d0",
            "horizonDusk": "#dc8c5a",
            "zenithNoon": "#6094ba",
            "forestTint": "#586150",
            "fogNear": 100,
            "fogFar": 320,
            "dappleContrast": 0.78,
        },
        "relief": {
            "mode": "braided_sandbed",
            "baseAmplitude": 1.3,
            "microAmplitude": 0.18,
            "ridgeHeight": 34.0,
            "bluffHeight": 3.0,
            "northHimalaya": False,
        },
        "water": {
            "mode": "braided_channels",
            "level": -0.34,
            "halfWidth": 31.0,
            "shoalCol": "#89cfcc",
            "deepCol": "#1e6e7c",
            "secondaryDeepCol": "#1e6e7c",
            "hasTank": False,
            "tankStyle": "none",
        },
        "speciesWeights": {
            "sala": 0.08,
            "banyan": 0.14,
            "pipal": 0.28,
            "mango": 0.08,
            "bamboo": 0.05,
            "palmyra": 0.14,
            "palasa": 0.08,
            "nimba": 0.06,
            "acacia": 0.08,
            "campaka": 0.00,
            "simsapa": 0.01,
        },
        "understory": {
            "turf": 1800,
            "kusa": 130,
            "kans_reeds": 185,
            "cattails": 25,
            "ferns": 85,
            "wildflowers": 210,
            "dry_scrub": 105,
            "fallen_logs": 6,
            "vammika": 2,
            "blossom_carpet": 0,
        },
        "geology": {
            "quartzite_crags": 0,
            "sandstone_ledges": 0,
            "granite_domes": 10,
            "rock_caves": 1,
            "scree_fields": 8,
            "kankar_spurs": 0,
            "cetiya_mounds": 1,
            "stepped_ghat": 1,
            "hot_spring": 0,
            "cyclopean_walls": 0,
        },
        "fauna": {
            "chital": 3,
            "egrets": 9,
            "peafowl": 2,
            "sarus_cranes": 0,
            "vultures": 4,
            "solitary_elephant": 0,
            "butterflies": 14,
            "dragonflies": 10,
        },
    },
    "middle_ganga_kankar_bluff": {
        "id": "middle_ganga_kankar_bluff",
        "label": "Kankar Bluffs & Sandstone Scarp",
        "subtitle": "Incised Alluvial Bluffs, Yamunā Ravines, Sangam & Vindhyan Ledges",
        "geologyNote": (
            "Elevated calcretized Kankar plateau incised by eroded ravine gullies and Vindhyan "
            "Kaimur buff-pink sandstone ledges dropping toward deep entrenched rivers or the "
            "two-tone Gaṅgā–Yamunā confluence sandspit."
        ),
        "textures": {
            "primary": "ochre_earth",
            "secondary": "ganges_pebbles",
            "cliff": "cliff_quartzite",
        },
        "palette": {
            "soilTintA": "#d2a473",
            "soilTintB": "#758246",
            "cliffTint": "#c49674",
            "shoreTint": "#dfcaa4",
            "bedTint": "#26373c",
            "slopeRockStart": 0.19,
            "aridity": 0.42,
            "calcareous": 0.50,
        },
        "atmosphere": {
            "horizonDawn": "#ebd0a6",
            "horizonNoon": "#e8e0cf",
            "horizonDusk": "#d68c5c",
            "zenithNoon": "#6693b8",
            "forestTint": "#4d5e50",
            "fogNear": 98,
            "fogFar": 325,
            "dappleContrast": 0.80,
        },
        "relief": {
            "mode": "incised_kankar_bluff",
            "baseAmplitude": 2.4,
            "microAmplitude": 0.28,
            "ridgeHeight": 24.0,
            "bluffHeight": 5.2,
            "northHimalaya": False,
        },
        "water": {
            "mode": "meandering_river",
            "level": -0.75,
            "halfWidth": 20.5,
            "shoalCol": "#84bbb8",
            "deepCol": "#124250",
            "secondaryDeepCol": "#6b8882",
            "hasTank": False,
            "tankStyle": "none",
        },
        "speciesWeights": {
            "sala": 0.10,
            "banyan": 0.12,
            "pipal": 0.12,
            "mango": 0.10,
            "bamboo": 0.06,
            "palmyra": 0.08,
            "palasa": 0.12,
            "nimba": 0.08,
            "acacia": 0.12,
            "campaka": 0.00,
            "simsapa": 0.10,
        },
        "understory": {
            "turf": 2600,
            "kusa": 140,
            "kans_reeds": 80,
            "cattails": 40,
            "ferns": 140,
            "wildflowers": 280,
            "dry_scrub": 120,
            "fallen_logs": 9,
            "vammika": 4,
            "blossom_carpet": 0,
        },
        "geology": {
            "quartzite_crags": 0,
            "sandstone_ledges": 12,
            "granite_domes": 0,
            "rock_caves": 1,
            "scree_fields": 7,
            "kankar_spurs": 12,
            "cetiya_mounds": 1,
            "stepped_ghat": 1,
            "hot_spring": 0,
            "cyclopean_walls": 0,
        },
        "fauna": {
            "chital": 8,
            "egrets": 7,
            "peafowl": 3,
            "sarus_cranes": 0,
            "vultures": 5,
            "solitary_elephant": 0,
            "butterflies": 16,
            "dragonflies": 8,
        },
    },
    "gangetic_diara_confluence": {
        "id": "gangetic_diara_confluence",
        "label": "Mega-River Diara & Chaurs",
        "subtitle": "Gaṅgā–Gaṇḍakī Floodplain, Sandbar Islands, Oxbow Lakes & Orchards",
        "geologyNote": (
            "Low-relief silty megafan plains with flood levees overlooking a vast horizon-wide "
            "mega-river dotted with emergent Diara sandbar islands, OR broad crescentic Chaur oxbow "
            "lakes lined with Mango orchards, Campaka groves, and cattail marshes."
        ),
        "textures": {
            "primary": "river_sand",
            "secondary": "meadow_duff",
            "cliff": "ochre_earth",
        },
        "palette": {
            "soilTintA": "#cdb389",
            "soilTintB": "#527e3d",
            "cliffTint": "#8e7b5e",
            "shoreTint": "#d8c6a0",
            "bedTint": "#2c3d38",
            "slopeRockStart": 0.42,
            "aridity": 0.18,
            "calcareous": 0.25,
        },
        "atmosphere": {
            "horizonDawn": "#e7d0b4",
            "horizonNoon": "#dde6e6",
            "horizonDusk": "#d49c74",
            "zenithNoon": "#6899b8",
            "forestTint": "#435c50",
            "fogNear": 100,
            "fogFar": 350,
            "dappleContrast": 0.80,
        },
        "relief": {
            "mode": "mega_diara_plain",
            "baseAmplitude": 0.85,
            "microAmplitude": 0.15,
            "ridgeHeight": 6.0,
            "bluffHeight": 1.6,
            "northHimalaya": False,
        },
        "water": {
            "mode": "mega_river_diara",
            "level": -0.40,
            "halfWidth": 62.0,
            "shoalCol": "#8ec0bc",
            "deepCol": "#1e515c",
            "secondaryDeepCol": "#3f6a6b",
            "hasTank": True,
            "tankStyle": "chaur_lake",
        },
        "speciesWeights": {
            "sala": 0.05,
            "banyan": 0.12,
            "pipal": 0.12,
            "mango": 0.30,
            "bamboo": 0.10,
            "palmyra": 0.14,
            "palasa": 0.00,
            "nimba": 0.03,
            "acacia": 0.00,
            "campaka": 0.12,
            "simsapa": 0.02,
        },
        "understory": {
            "turf": 3400,
            "kusa": 120,
            "kans_reeds": 170,
            "cattails": 140,
            "ferns": 180,
            "wildflowers": 320,
            "dry_scrub": 20,
            "fallen_logs": 8,
            "vammika": 3,
            "blossom_carpet": 0,
        },
        "geology": {
            "quartzite_crags": 0,
            "sandstone_ledges": 0,
            "granite_domes": 0,
            "rock_caves": 0,
            "scree_fields": 2,
            "kankar_spurs": 0,
            "cetiya_mounds": 2,
            "stepped_ghat": 2,
            "hot_spring": 0,
            "cyclopean_walls": 0,
        },
        "fauna": {
            "chital": 4,
            "egrets": 10,
            "peafowl": 3,
            "sarus_cranes": 4,
            "vultures": 0,
            "solitary_elephant": 0,
            "butterflies": 20,
            "dragonflies": 12,
        },
    },
    "western_doab_arid_scrub": {
        "id": "western_doab_arid_scrub",
        "label": "Arid Doab & Kuru Steppe",
        "subtitle": "Sun-Cracked Clay, Bhur Sand Ridges, Neem & Flat-Topped Acacia Savanna",
        "geologyNote": (
            "Semi-arid Upper Ganga–Yamuna Doab and Kuru plain: sun-cracked pale-ochre Bangar clay, "
            "wind-drifted Bhur sand ridges, dry seasonal pebble nullahs, ancient khera mounds, "
            "golden tussock grasses, Nimba shade trees, and flat-topped Acacia savanna."
        ),
        "textures": {
            "primary": "cracked_arid_earth",
            "secondary": "river_sand",
            "cliff": "ganges_pebbles",
        },
        "palette": {
            "soilTintA": "#d49a68",
            "soilTintB": "#c9a86c",
            "cliffTint": "#b89062",
            "shoreTint": "#d8be8e",
            "bedTint": "#7c6548",
            "slopeRockStart": 0.30,
            "aridity": 0.88,
            "calcareous": 0.45,
        },
        "atmosphere": {
            "horizonDawn": "#edc290",
            "horizonNoon": "#e9d5b0",
            "horizonDusk": "#d9884e",
            "zenithNoon": "#7298b6",
            "forestTint": "#7c6848",
            "fogNear": 86,
            "fogFar": 275,
            "dappleContrast": 0.68,
        },
        "relief": {
            "mode": "arid_doab_steppe",
            "baseAmplitude": 1.6,
            "microAmplitude": 0.20,
            "ridgeHeight": 10.0,
            "bluffHeight": 1.8,
            "northHimalaya": False,
        },
        "water": {
            "mode": "dry_nullah_or_tanks",
            "level": -1.35,
            "halfWidth": 9.0,
            "shoalCol": "#a3b59e",
            "deepCol": "#455d52",
            "secondaryDeepCol": "#455d52",
            "hasTank": False,
            "tankStyle": "none",
        },
        "speciesWeights": {
            "sala": 0.00,
            "banyan": 0.06,
            "pipal": 0.10,
            "mango": 0.05,
            "bamboo": 0.00,
            "palmyra": 0.08,
            "palasa": 0.08,
            "nimba": 0.24,
            "acacia": 0.36,
            "campaka": 0.00,
            "simsapa": 0.03,
        },
        "understory": {
            "turf": 1200,
            "kusa": 90,
            "kans_reeds": 25,
            "cattails": 0,
            "ferns": 20,
            "wildflowers": 95,
            "dry_scrub": 260,
            "fallen_logs": 6,
            "vammika": 6,
            "blossom_carpet": 0,
        },
        "geology": {
            "quartzite_crags": 0,
            "sandstone_ledges": 0,
            "granite_domes": 0,
            "rock_caves": 0,
            "scree_fields": 8,
            "kankar_spurs": 8,
            "cetiya_mounds": 2,
            "stepped_ghat": 0,
            "hot_spring": 0,
            "cyclopean_walls": 0,
        },
        "fauna": {
            "chital": 5,
            "egrets": 0,
            "peafowl": 4,
            "sarus_cranes": 0,
            "vultures": 5,
            "solitary_elephant": 0,
            "butterflies": 10,
            "dragonflies": 0,
        },
    },
    "malla_sal_river_ford": {
        "id": "malla_sal_river_ford",
        "label": "Mallian Bhat Plain & Sāla Ford",
        "subtitle": "Calcareous Pale-Silt Plain, Clear Pebble Fords & Twin Sāla Groves",
        "geologyNote": (
            "Pale silver-buff calcareous Bhat silt plain of the Mallas crossed by sparkling shallow "
            "walkable pebble river fords (Kakutthā, Hiraññavatī, Anomā), leading into Upavattana "
            "twin Sāla blossom groves, mango parks, and earthen shrine mounds beside lotus marshes."
        ),
        "textures": {
            "primary": "ganges_pebbles",
            "secondary": "meadow_duff",
            "cliff": "ochre_earth",
        },
        "palette": {
            "soilTintA": "#dcd4c0",
            "soilTintB": "#5b833c",
            "cliffTint": "#b8b09a",
            "shoreTint": "#e5dec8",
            "bedTint": "#4c5c52",
            "slopeRockStart": 0.36,
            "aridity": 0.24,
            "calcareous": 0.80,
        },
        "atmosphere": {
            "horizonDawn": "#ebd9be",
            "horizonNoon": "#e6ebe6",
            "horizonDusk": "#d9a07c",
            "zenithNoon": "#6d98bc",
            "forestTint": "#4a5f53",
            "fogNear": 98,
            "fogFar": 320,
            "dappleContrast": 0.84,
        },
        "relief": {
            "mode": "bhat_ford_groves",
            "baseAmplitude": 1.15,
            "microAmplitude": 0.18,
            "ridgeHeight": 12.0,
            "bluffHeight": 0.8,
            "northHimalaya": False,
        },
        "water": {
            "mode": "shallow_ford_stream",
            "level": -0.34,
            "halfWidth": 13.0,
            "shoalCol": "#90d0cc",
            "deepCol": "#246672",
            "secondaryDeepCol": "#246672",
            "hasTank": True,
            "tankStyle": "chaur_lake",
        },
        "speciesWeights": {
            "sala": 0.46,
            "banyan": 0.08,
            "pipal": 0.06,
            "mango": 0.18,
            "bamboo": 0.08,
            "palmyra": 0.06,
            "palasa": 0.02,
            "nimba": 0.02,
            "acacia": 0.00,
            "campaka": 0.02,
            "simsapa": 0.02,
        },
        "understory": {
            "turf": 3800,
            "kusa": 130,
            "kans_reeds": 115,
            "cattails": 85,
            "ferns": 240,
            "wildflowers": 340,
            "dry_scrub": 25,
            "fallen_logs": 12,
            "vammika": 4,
            "blossom_carpet": 2,
        },
        "geology": {
            "quartzite_crags": 0,
            "sandstone_ledges": 0,
            "granite_domes": 0,
            "rock_caves": 0,
            "scree_fields": 8,
            "kankar_spurs": 0,
            "cetiya_mounds": 2,
            "stepped_ghat": 1,
            "hot_spring": 0,
            "cyclopean_walls": 0,
        },
        "fauna": {
            "chital": 6,
            "egrets": 7,
            "peafowl": 3,
            "sarus_cranes": 4,
            "vultures": 0,
            "solitary_elephant": 0,
            "butterflies": 22,
            "dragonflies": 12,
        },
    },
}

# Flagship stop order showcasing each of the 8 distinct terrain archetypes
FLAGSHIP_BIOME_STOPS: dict[str, int] = {
    "terai_sal_foothills": 1,      # Lumbinī
    "kosala_monastery_park": 41,   # Sāvatthī
    "magadha_quartzite_hills": 49, # Rājagaha / Vulture's Peak
    "uruvela_braided_sandbank": 10,# Uruvelā / Bodhimaṇḍa
    "middle_ganga_kankar_bluff": 26,# Kosambī / Yamunā Ravines
    "gangetic_diara_confluence": 52,# Pāṭaligāma / Gaṅgā Diara
    "western_doab_arid_scrub": 29, # Verañjā / Upper Doab
    "malla_sal_river_ford": 64,    # Kusinārā / Twin Sāla Ford
}

# Explicit place_slug -> archetype mapping covering all 45 unique Walk Path places
PLACE_ARCHETYPES: dict[str, str] = {
    # 1. Terai Sāla Foothills
    "lumbini": "terai_sal_foothills",
    "kapilavatthu": "terai_sal_foothills",
    "icchanangala": "terai_sal_foothills",
    "medalumpa": "terai_sal_foothills",
    # 2. Kosala Monastery Park & Deep Sāla Forest
    "savatthi": "kosala_monastery_park",
    "alavi": "kosala_monastery_park",
    # 3. Magadha Quartzite Hills & Palm Valleys
    "pandava_hill": "magadha_quartzite_hills",
    "rajagaha": "magadha_quartzite_hills",
    "latthivana": "magadha_quartzite_hills",
    "mankulapabbata": "magadha_quartzite_hills",
    "ekanala": "magadha_quartzite_hills",
    "ambalatthika": "magadha_quartzite_hills",
    # 4. Uruvelā Braided Sandbank & Granite Inselbergs
    "uruvela": "uruvela_braided_sandbank",
    "gaya": "uruvela_braided_sandbank",
    "kappasiya": "uruvela_braided_sandbank",
    # 5. Middle Gaṅgā Kankar Bluffs & Vindhyan Sandstone Scarp
    "baranasi": "middle_ganga_kankar_bluff",
    "sumsumaragiri": "middle_ganga_kankar_bluff",
    "kosambi": "middle_ganga_kankar_bluff",
    "palileyya": "middle_ganga_kankar_bluff",
    "payagapatitthana": "middle_ganga_kankar_bluff",
    "calika": "middle_ganga_kankar_bluff",
    # 6. Gangetic Diara Confluence, Oxbow Lakes & Mango Orchards
    "vesali": "gangetic_diara_confluence",
    "kesaputta": "gangetic_diara_confluence",
    "mithila": "gangetic_diara_confluence",
    "campa": "gangetic_diara_confluence",
    "nalanda": "gangetic_diara_confluence",
    "pataligama": "gangetic_diara_confluence",
    "kotigama": "gangetic_diara_confluence",
    "nadika": "gangetic_diara_confluence",
    "beluva": "gangetic_diara_confluence",
    "ukkacela": "gangetic_diara_confluence",
    "bhandagama": "gangetic_diara_confluence",
    "hatthigamaka": "gangetic_diara_confluence",
    # 7. Western Doab Arid Scrub & Kuru Steppe
    "sankassa": "western_doab_arid_scrub",
    "veranja": "western_doab_arid_scrub",
    "soreyya": "western_doab_arid_scrub",
    "kannakujja": "western_doab_arid_scrub",
    "kammasadhamma": "western_doab_arid_scrub",
    # 8. Mallian Calcareous Bhat Plain, Clear Pebble Fords & Twin Sāla Groves
    "anoma_river_crossing": "malla_sal_river_ford",
    "anupiya": "malla_sal_river_ford",
    "bhoganagara": "malla_sal_river_ford",
    "pava": "malla_sal_river_ford",
    "kakuttha_river": "malla_sal_river_ford",
    "kusinara": "malla_sal_river_ford",
    "makutabandhana": "malla_sal_river_ford",
}


def compute_archetype_zones(archetype_id: str, place_slug: str, place_name: str, stop_order: int) -> list[dict[str, Any]]:
    """Returns 4 curated camera/landmark jump zones matching the terrain geometry."""
    if place_slug == "uruvela":
        return [
            {"id": "bodhimanda", "label": "Bodhimaṇḍa Sacred Pipal", "x": -18, "z": -6, "yaw": 0.62, "dist": 36},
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
            {"id": "bhaddasala", "label": "Bhaddasāla & Elephant", "x": -12, "z": -4, "yaw": 0.62, "dist": 34},
            {"id": "kankar_gully", "label": "Rakkhita Ravine Edge", "x": -40, "z": 24, "yaw": 0.48, "dist": 40},
            {"id": "river_bluff", "label": "Yamunā Bluff Overlook", "x": 18, "z": -10, "yaw": 0.96, "dist": 42},
            {"id": "simsapa_shade", "label": "Shaded Siṁsapā Grove", "x": -28, "z": -28, "yaw": 0.72, "dist": 36},
        ]
    if place_slug == "campa":
        return [
            {"id": "gaggara_lake", "label": "Gaggarā Lotus Lake", "x": -28, "z": -4, "yaw": 0.64, "dist": 40},
            {"id": "campaka_grove", "label": "Campaka Blossom Grove", "x": -48, "z": 18, "yaw": 0.52, "dist": 36},
            {"id": "ganga_diara", "label": "Gaṅgā Diara Levee", "x": 14, "z": -6, "yaw": 0.96, "dist": 48},
            {"id": "ferry_ghat", "label": "Riverbank Ferry Ghat", "x": 22, "z": 24, "yaw": 1.10, "dist": 42},
        ]
    if place_slug == "baranasi":
        return [
            {"id": "isipatana_park", "label": "Isipatana Deer Park", "x": -24, "z": -8, "yaw": 0.58, "dist": 40},
            {"id": "rajghat_bluff", "label": "Rajghat Kankar Bluff", "x": 14, "z": -4, "yaw": 0.94, "dist": 42},
            {"id": "sandstone_ledge", "label": "River Ghat Terrace", "x": 16, "z": 24, "yaw": 1.08, "dist": 38},
            {"id": "simsapa_glade", "label": "North Siṁsapā Glade", "x": -44, "z": 22, "yaw": 0.44, "dist": 38},
        ]

    if archetype_id == "terai_sal_foothills":
        return [
            {"id": "maya_tank", "label": f"{place_name} Tank & Ghat", "x": -34, "z": -6, "yaw": 0.62, "dist": 38},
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
        return [
            {"id": "vulture_crag", "label": "Quartzite Crag Path", "x": -14, "z": -8, "yaw": 0.62, "dist": 42},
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
        return [
            {"id": "bluff_rim", "label": f"{place_name} Bluff Rim", "x": -12, "z": -6, "yaw": 0.66, "dist": 40},
            {"id": "ravine_cut", "label": "Kankar Ravine & Ledges", "x": -38, "z": 20, "yaw": 0.48, "dist": 40},
            {"id": "river_ghat", "label": "Entrenched River Ghat", "x": 18, "z": 6, "yaw": 1.02, "dist": 44},
            {"id": "park_savanna", "label": "Deer-Park Savanna", "x": -34, "z": -28, "yaw": 0.54, "dist": 38},
        ]
    if archetype_id == "gangetic_diara_confluence":
        return [
            {"id": "orchard_park", "label": f"{place_name} Mango Orchard", "x": -36, "z": -6, "yaw": 0.58, "dist": 38},
            {"id": "chaur_lake", "label": "Chaur Oxbow Marsh", "x": -44, "z": 22, "yaw": 0.68, "dist": 40},
            {"id": "diara_levee", "label": "Diara Mega-River Levee", "x": 10, "z": -2, "yaw": 1.04, "dist": 48},
            {"id": "cetiya_ghat", "label": "Cetiya & Ferry Ghat", "x": 12, "z": 28, "yaw": 0.90, "dist": 40},
        ]
    if archetype_id == "western_doab_arid_scrub":
        return [
            {"id": "nimba_crossroad", "label": f"{place_name} Nimba Shade", "x": -10, "z": -8, "yaw": 0.56, "dist": 38},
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
    elif place_slug == "rajagaha" or place_slug == "pandava_hill":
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
    elif place_slug == "vesali" or place_slug == "nalanda":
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
                dz = -(rlat - lat) * 111.0  # north is -Z in Three.js
                d = math.hypot(dx, dz)
                if d > 28.0:
                    continue
                if best is None or d < best["distanceKm"]:
                    i0 = max(0, i - 1)
                    i1 = min(len(line) - 1, i + 1)
                    tx = (line[i1][0] - line[i0][0]) * cos_lat
                    tz = -(line[i1][1] - lat + (lat - line[i0][1]))
                    az = math.atan2(tx, tz) if (tx != 0 or tz != 0) else 0.0
                    # Clamp side offset to avoid centering water directly on spawn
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

    stops_out: list[dict[str, Any]] = []
    unique_places: set[str] = set()
    archetype_counts: dict[str, int] = {k: 0 for k in TERRAIN_ARCHETYPES}

    for r in rows:
        pslug = r["place_slug"]
        unique_places.add(pslug)
        arch_id = PLACE_ARCHETYPES.get(pslug, "kosala_monastery_park")
        archetype_counts[arch_id] += 1
        rv = nearest_river_info(float(r["lat"]), float(r["lng"]), rivers)
        zones = compute_archetype_zones(arch_id, pslug, r["place_name"], int(r["sequence_order"]))
        overrides = compute_stop_overrides(pslug, int(r["sequence_order"]), arch_id)

        stops_out.append(
            {
                "order": int(r["sequence_order"]),
                "stopSlug": r["stop_slug"],
                "phaseSlug": r["phase_slug"],
                "phaseTitle": r["phase_title"],
                "phaseColor": r["phase_color"],
                "placeId": int(r["place_id"]),
                "placeSlug": pslug,
                "placeName": r["place_name"],
                "modernName": r["modern_name"] or "",
                "category": r["category"] or "",
                "polity": r["polity"] or "",
                "lat": round(float(r["lat"]), 4),
                "lng": round(float(r["lng"]), 4),
                "suttaCount": int(r["sutta_count"] or 0),
                "age": r["age"],
                "vassa": r["vassa"],
                "title": r["title"],
                "summary": r["summary"],
                "archetypeId": arch_id,
                "seed": int(r["place_id"]) * 7919 + int(r["sequence_order"]) * 131,
                "river": rv,
                "zones": zones,
                "overrides": overrides,
            }
        )

    # Deduplicate to unique actual locations (sorted alphabetically by placeName)
    locations_by_slug: dict[str, dict[str, Any]] = {}
    for s in stops_out:
        ps = s["placeSlug"]
        if ps not in locations_by_slug:
            locations_by_slug[ps] = dict(s)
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
        + f"export const WALK_PATH_STOPS = {json.dumps(stops_out, ensure_ascii=False, indent=2)};\n\n"
        + """function mergeRecipe(stop) {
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

    print(
        f"EXPORTED {len(locations_out)} unique locations ({len(stops_out)} stops) "
        f"into {out_js.relative_to(GAME_DIR)} ({out_js.stat().st_size:,} B)"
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
