# Ancient India Multi-Biome Terrain & Ecology Design

Unified world-building specification for **Pāṭipada: Footsteps in the Dhamma** (`deeper_dhamma/game`), driving all **65 Walk Path stops (45 unique places)** from `databases/buddha_map.db` through **8 physiographic terrain archetypes**, **8 CC0 Poly Haven PBR texture pairs**, **10+ botanical species**, **10 procedural landform builders**, and **7 living fauna types**.

---

## 1. Procedural Data Pipeline (`buddha_map.db` → 3D World)

```text
+-------------------------------+      +------------------------------------+
|   databases/buddha_map.db     |      | tools/export_walk_path_terrain.py  |
| - v_timeline_stops (65 stops) | ---> |   (run with explicit -r/--run)     |
| - places (45 unique stops)    |      | - nearest river distance & azimuth |
| - rivers (10 named courses)   |      | - assigns 1 of 8 terrain archetypes|
+-------------------------------+      +------------------------------------+
                                                       |
                                                       v
                                       +------------------------------------+
                                       |  src/data/walk_path_recipes.js     |
                                       | - TERRAIN_ARCHETYPES (8 biomes)    |
                                       | - WALK_PATH_LOCATIONS (45 unique)  |
                                       | - WALK_PATH_STOPS (all 65 stops)   |
                                       +------------------------------------+
                                                       |
                                                       v
+----------------------------------------------------------------------------+
|               Pāṭipada 3D Terrain Engine (Zero-Build Three.js)             |
| - terrain.js         : 760x760 seeded heightmap, 3-pair PBR splat, water   |
| - geology_builder.js : crags, ledges, domes, caves, ghats, springs, walls  |
| - flora_builder.js   : 10+ hero tree species, 6 perimeter archetypes       |
| - fauna_builder.js   : deer, egrets, cranes, peafowl, elephant, vultures   |
| - minimap.js         : hillshaded 184x184 interactive topographic minimap  |
| - renderer.js        : 2048px shadows, dynamic sky/fog, 18-180 iso zoom    |
+----------------------------------------------------------------------------+
```

### Key Runtime Guarantees
- **Deterministic Fixed Maps:** Every location stores a fixed integer seed (`place_id * 7919 + sequence_order * 131`) driving a single `mulberry32` PRNG across relief, rivers, geology, flora, fauna, and perimeter trees (zero runtime `Math.random()`). Shared `noiseTex` (`918273`) and distant tree archetypes (`1041`–`6421`) also use fixed seeds.
- **Wide Aerial Camera & Minimap:** Isometric zoom spans `18–180` (`8–48` follow) with zoom-scaled fog boost, extended camera/shadow far planes (`860` / `320`), and a cached `184×184` click-to-jump topographic minimap with camera wedge and heading chevron.
- **WebGL Sampler Safety:** Although 8 Poly Haven CC0 512×512 albedo+normal pairs are cached globally (`getSharedTerrainAssets()`), each built terrain binds only the active archetype's **3 ground pairs (`primary`, `secondary`, `cliff` = 6 samplers)** plus `trailMap` and `noiseForest`, staying well below WebGL's 16-sampler limit.
- **Clean Disposal Across Switches:** Switching Walk Path stops or biomes disposes per-scene geometries, custom shader materials, and `TrailField` `DataTexture` while reusing immutable textures and the 6 distant perimeter tree archetypes.
- **World-Space Slope Rock Blending:** Floor shader passes `varying vec3 vWorldNormal;` so steep folded quartzite ridges, Vindhyan ledges, granite domes, and kankar ravine walls blend cleanly into normal-mapped cliff texture without UV stretching.

---

## 2. The 8 Physiographic Terrain Archetypes (All 65 Walk Path Stops)

```text
+---------------------------+----------------------------------------+---------------------------------------+
| Archetype ID              | Representative Stops (buddha_map.db)   | Landform, Soil & Signature Ecology    |
+---------------------------+----------------------------------------+---------------------------------------+
| 1. terai_sal_foothills    | #01 Lumbinī, Kapilavatthu,             | Siwalik foothills & snow Himavā haze, |
|    (7 stops)              | Icchānaṅgala, Medāḷupa                 | stepped brick tank, Sāla, Kans, cranes|
+---------------------------+----------------------------------------+---------------------------------------+
| 2. kosala_monastery_park  | #41 Sāvatthī (Jetavana / Andhavana),   | Bangar-Khadar loam, Aciravatī river,  |
|    (5 stops)              | Āḷavī (Siṁsapā grove)                  | lotus tank, Sāla/Banyan/Vammika logs  |
+---------------------------+----------------------------------------+---------------------------------------+
| 3. magadha_quartzite_hills| #49 Rājagaha / Gijjhakūṭa, Paṇḍava,    | Folded quartzite crags, rock caves,   |
|    (11 stops)             | Laṭṭhivana, Ekanāḷā, Ambalaṭṭhikā      | Cyclopean walls, hot spring, Palāsa   |
+---------------------------+----------------------------------------+---------------------------------------+
| 4. uruvela_braided_sandbank| #10 Uruvelā (Bodhimaṇḍa), Gayāsīsa,   | Braided golden Nerañjarā sandbars,    |
|    (6 stops)              | Kappāsiyavanasaṇḍa                     | Sacred Pipal + Vajrāsana, gneiss dome |
+---------------------------+----------------------------------------+---------------------------------------+
| 5. middle_ganga_kankar_bluff| #26 Kosambī, Bārāṇasī, Suṁsumāragiri, | Kankar ravines & Vindhyan ledges,     |
|    (7 stops)              | #27 Pālileyya, #33 Payāga Sangam       | dual-tone Sangam, elephant, Siṁsapā   |
+---------------------------+----------------------------------------+---------------------------------------+
| 6. gangetic_diara_confluence| #52 Pāṭaligāma, Vesālī, Nāḷandā,      | Wide Gaṅgā diara islands, chaur lakes,|
|    (15 stops)             | #46 Campā (Gaggarā), Mithilā, Beluva   | Mango orchards, Campaka, cattails     |
+---------------------------+----------------------------------------+---------------------------------------+
| 7. western_doab_arid_scrub| #29 Verañjā, Saṅkassa, Soreyya,        | Sun-cracked clay, Bhur sand ridges,   |
|    (6 stops)              | Kaṇṇakujja, Kammāsadhamma (Kuru)       | khera mound, Nimba & flat-top Acacia  |
+---------------------------+----------------------------------------+---------------------------------------+
| 8. malla_sal_river_ford   | #64 Kusinārā, Anomā, Anupiyā, Pāvā,    | Pale Bhat silt, walkable pebble ford, |
|    (8 stops)              | Kakutthā, Makuṭabandhana, Bhoganagara  | Twin Sāla blossom carpet, lotus marsh |
+---------------------------+----------------------------------------+---------------------------------------+
```

---

## 3. Expanded Asset Inventory

### 8 CC0 Poly Haven PBR Texture Pairs (`assets/textures/`, 512×512 WebP)
- `ochre_earth` (`forest_ground_04`) — Kosala & Terai loam paths
- `meadow_duff` (`forest_leaves_02`) — forest floor leaf litter & turf base
- `bark_sal` (`bark_brown_02`) — shared fluted/ringed tree bark
- `mossy_rock` (`mossy_rock`) — boulders, granite domes & forest stone
- `river_sand` (`aerial_sand`) — Uruvelā braided sandbars & Diara shores
- `ganges_pebbles` (`ganges_river_pebbles`) — river fords, kankar shingle & Bhat silt
- `cracked_arid_earth` (`cracked_red_ground`) — semi-arid Doab & Kuru steppe
- `cliff_quartzite` (`cliff_side`) — Rajgir quartzite crags & Vindhyan ledges

### 10+ Hero Tree Species (`src/engine/flora_builder.js`)
1. `Sāla` (*Shorea robusta*) — straight fluted bole, cream-gold blossom panicles
2. `Nigrodha` (Banyan) — wide spreading crown, cascading fluted aerial prop-roots
3. `Assattha` / `Pipal` (*Ficus religiosa*) — pale silver-ash bole, zero prop-roots, fluttering heart leaves
4. `Amba` (Mango) — dense lance-oval canopy with hanging golden fruit
5. `Veḷu` (Giant Clumping Bamboo) — segmented culms, sheaths, nodal leaf fans
6. `Tāla` (Palmyra Fan Palm) — ringed trunk, root bulb, pleated fan blades
7. `Palāsa` (Flame of the Forest) — gnarled bole, vermilion-orange blooms & petal carpet
8. `Nimba` (Neem) — drought-hardy fissured bole, olive pinnate sprays
9. `Khadira` / `Acacia` — forked trunk fanning into flat-topped savanna umbrella
10. `Campaka` (*Magnolia champaca*) & `Siṁsapā` (*Dalbergia sissoo*) — golden star blossoms / airy rosewood

6 hero-grade instanced perimeter archetypes: `sala`, `banyan`, `palmyra`, `pipal`, `acacia`, `palasa`.

### Regional Understory & Landforms
- **Understory:** Plumed *kusa* grass, tall silvery-white *kans* reeds, wetland *Typha* cattails, thorny *badara* scrub & golden tussocks, pinnate ferns, Indian wildflowers (marigold, *mallikā* jasmine, wild indigo), raised-stem 20-petal sacred lotuses, mossy fallen logs, *vammika* termite mounds, and fallen Sāla/Palāsa blossom carpets.
- **Geology & Cultural Landforms (`src/engine/geology_builder.js`):** Folded quartzite crags, Vindhyan/Chunar sandstone escarpments, Chotanagpur granite-gneiss domes, rock-shelter caves, talus scree & river cobble bars, kankar ravine spurs, terraced earthen *cetiya*/*khera* mounds & *vajrāsana* stone seat, stepped bathing/ferry ghats, steaming turquoise *Tapodā* hot spring, and dry-laid Cyclopean stone walls.

### 7 Living Fauna Types (`src/engine/fauna_builder.js`)
- Spotted Chital deer (`Cittalā Migā`)
- White river egrets (`Balākā`)
- Sarus cranes (`Sārasa` — Terai, Diara, Mallian wetlands)
- Indian peafowl (`Mora`)
- Solitary forest elephant (`Pārileyyaka Nāga` — stop #27)
- Soaring vultures / kites (`Gijjha` — Magadha, Gayāsīsa, Vindhyan, Doab)
- Instanced fluttering butterflies & teal dragonflies

---

## 4. Verification (`make inspect`)

`python tools/inspect_views.py` verifies `LOCATIONS=45` and `BIOMES=8`, captures 8 standardized `1280 × 760` views in `game/scratch/inspect/` (one flagship location per terrain archetype), tests live switching across `baranasi`, `palileyya`, `payagapatitthana`, and `campa`, and enforces 100% HTTP `200`, `0` console errors, and `0` uncaught JS exceptions.
