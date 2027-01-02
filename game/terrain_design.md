# Ancient India Multi-Biome Terrain & Ecology Design

Unified world-building specification for **The Awakened One: Path of the Buddha** (`deeper_dhamma/game`), driving all **65 Walk Path stops (45 unique places)** from `databases/buddha_map.db` through **8 physiographic terrain archetypes**, **8 CC0 Poly Haven PBR texture pairs**, **11 species-accurate tree species**, **10 procedural landform builders**, and **8 realistic living fauna types**.

---

## 1. Procedural Data Pipeline (`buddha_map.db` → 3D World)

```text
+-------------------------------+      +------------------------------------+
|   databases/buddha_map.db     |      | tools/export_walk_path_terrain.py  |
| - v_timeline_stops (65 stops) | ---> |   (run with explicit -r/--run)     |
| - places (45 unique stops)    |      | - loads terrain_archetypes.json    |
| - rivers (10 named courses)   |      | - nearest river distance & azimuth |
+-------------------------------+      +------------------------------------+
                                                       |
                                                       v
                                       +------------------------------------+
                                       |  src/data/walk_path_recipes.js     |
                                       | - TERRAIN_ARCHETYPES (8 biomes)    |
                                       | - WALK_PATH_LOCATIONS (45 unique)  |
                                       | - WALK_PATH_STOPS (65, slug-joined)|
                                       +------------------------------------+
                                                       |
                                                       v
+----------------------------------------------------------------------------+
|      The Awakened One 3D Terrain Engine (Zero-Build Three.js)              |
| - math_utils / world_bounds / mesh_chunk : shared engine primitives        |
| - terrain/           : 513x513 Float32 height grid, trails, shaders, disposal|
| - geology_builder.js : crags, ledges, domes, caves, ghats, springs, walls  |
| - architecture/      : 5th-c BCE gates, houses, monasteries, huts, props   |
| - flora/             : 11 trees (shared broadleaf builder), 6 archetypes     |
| - fauna/             : sculpted deer, egrets, cranes, peafowl, elephant, Zebu |
| - avatar/            : SkinnedMesh rig, single-source poses.json, drape      |
| - walker.js / ui/hud : decoupled locomotion physics & DOM HUD controller     |
| - minimap.js         : north-up 201x184 minimap + compass & pitch dials    |
| - renderer.js        : 2048px shadows, tonemapped sky/fog, 0.55-180 zoom   |
+----------------------------------------------------------------------------+
```

### Key Runtime Guarantees
- **Deterministic Fixed Maps:** Every location stores a fixed integer seed (`place_id * 7919 + sequence_order * 131`) driving a single `mulberry32` PRNG across relief, rivers, geology, flora, fauna, and perimeter trees (zero runtime `Math.random()`). Shared `noiseTex` (`918273`) and distant tree archetypes (`1041`–`6421`) also use fixed seeds.
- **Wide Aerial Camera & Fixed North-Up Minimap:** Isometric zoom spans `0.55–180` (`0.55–48` follow) with vertical right-drag pitch (`-5°` low upward-looking angle to `85°` overhead, terrain-clearance floor `camGroundY + 0.28`), zoom-scaled fog boost, extended camera/shadow far planes (`860` / `320`), and a cached `201×184` proportional north-up minimap locked 1:1 to playable world edges (`X ∈ [-92, 74]`, `Z ∈ [-74, 78]`, `166×152 m`). Clicking/dragging pans instantaneously (no lerp lag); the square-cornered axis-aligned white view box and 3D camera share exact `world_bounds.js` clamp constants so both stop flush at the padded border (with zero drag slack when zoomed wider than the map). A slim toolbar above the minimap holds two matching `56×56` (`112×112` backing) dials: a clickable **`N/E/S/W` compass** and a **quarter-circle pitch dial** with degree readout; both smoothly ease back to default along constant-distance circular arcs on click and cancel immediately on manual input.
- **Tonemapped Sky & Instanced World Shading:** `skyDome` applies `#include <tonemapping_fragment>` and `#include <colorspace_fragment>` with a smoothed horizon ramp (`smoothstep(0.02, 0.85, pow(h, 0.72))`) so distant trees dissolve naturally into the horizon mist instead of appearing as stark white cutouts. Instanced perimeter meshes compute `vWorldPos` and `vWorldNormal` with `instanceMatrix` (`#ifdef USE_INSTANCING`) for accurate world-space dappled sunlight.
- **2D Collision System & Clear Starting Locations (`src/engine/collision.js`):** Spatial-hashed (`8 m` cells) `CollisionWorld` supporting circles, oriented bounding boxes (OBBs), and thick capsule segments with `AVATAR_RADIUS = 0.36 m`, multi-pass Gauss-Seidel resolution, incremental sub-stepped anti-tunneling movement (`<= 0.20 m` per step), and smooth tangent wall sliding in `walker.js` (with stalled click-to-walk cancellation after `0.35 s`). Canonical `zones[0]` coordinates across all 45 maps are placed on clear dry ground outside water tanks, trees, moats, and buildings, protected by keep-clear placement guards and a runtime `findNearestClearSpot` fallback (`world.startPosition`).
- **Depth-Aware Water & Moat Traversal:** `MAX_WADE_DEPTH = 0.65 m` in `src/engine/terrain/index.js` integrates with `CollisionWorld` (`setWaterConstraint`) so shallow fords, braided sandbars, and shoreline edges remain wadeable with progressive speed drag in `walker.js`, while deep river/tank channels (`> 0.65 m`) stop smoothly along the shoreline contour. Defensive moats in `src/engine/architecture/index.js` use split OBB colliders leaving crossing causeway bridge decks open.
- **Camera Occlusion Handling (`renderer.js`, `woodland_shaders.js`):** Follow mode uses a spring-arm raycast against terrain, solid architecture, and rock/cliff/earth meshes (fast pull-in, gentle pull-out, minimum distance `1.15 m`). In addition, `woodland_shaders.js` applies a 4×4 Bayer screen-door sightline dither (`bayer4`) to near-camera `foliage_card` and `bark` fragments inside the camera-to-avatar corridor (`avDist < 38 m`, leaving wide overviews untouched).
- **Procedural Web Audio Soundscape (`src/engine/audio.js`):** Zero-asset Web Audio API synthesizer with lazy autoplay unlock and persistent mute toggle (`M` key / HUD **Sound** button / `?mute=1`), layering biome-adapted wind/foliage rustle, proximity-based river/tank murmur (silent on dry nullahs), soft settlement murmur, time-of-day wildlife calls (songbirds, koel, dusk/arid crickets), stride-synced dry/wood/wading footsteps, and contemplative bronze singing-bowl cues on meditation/bow postures and location switches.
- **WebGL Sampler Safety:** Although 8 Poly Haven CC0 512×512 albedo+normal pairs are cached globally (`getSharedTerrainAssets()`), each built terrain binds only the active archetype's **3 ground pairs (`primary`, `secondary`, `cliff` = 6 samplers)** plus `trailMap` and `noiseForest`, staying well below WebGL's 16-sampler limit.
- **Clean Disposal Across Switches:** Switching Walk Path stops or biomes disposes all per-scene geometries, all child materials (including architecture, fauna & geology), and the `TrailField` `DataTexture` (verified zero geometry/texture delta by `make inspect`) while reusing immutable textures and the 6 distant perimeter tree archetypes.
- **Auto-Detecting Graphics Quality & Unified Species Foliage Card System (`src/engine/quality.js`, `src/engine/flora/foliage_cards.js`):** Automatically selects `low`, `medium`, or `high` from WebGL renderer strings, `hardwareConcurrency`, `deviceMemory`, and mobile UA (with persistent manual override in the top HUD bar or `?quality=` deep-link). **All 11 hero tree species AND all 6 near/far perimeter archetypes** use sculpted 3D trunks/buttresses/prop roots/culms paired with **9 species-accurate procedural `256×256` RGBA painted leaf-sprig cards** (`broadleaf`, `sala`, `pipal` heart-shaped Bodhi leaves, `mango` lance rosettes, `pinnate`, `bamboo`, `palmyra`, `palasa`, `campaka`), billowing crown card orientation, per-tree smooth spherical canopy normals (`MeshChunk` `withCustomNormals`), wind sway, and `MeshDepthMaterial` leafy shadow cutouts. Verified Sāvatthī WebGL2 render totals (shadow + main pass): **`818,178` tris / `120` draw calls (`High`, `-72.6%` vs `2.99M` baseline)** and **`630,214` tris / `118` draw calls (`Low`, `-78.9%`)**.
- **Follow Camera:** `DEFAULT_FOLLOW_PITCH = 0°` (level horizontal eye-level view behind the monastic avatar).
- **Architectural Integration:** See [settlement_design.md](settlement_design.md) for the 5th-century BCE settlement tiers across all 45 locations, continuous ramparts/moats/bastions, walled courtyard blocks, bunded *khetta* fields, instanced outer-city skyline (`city_horizon.js`, 3 draw calls), and 5 CC0 architectural PBR pairs.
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

### 11 Hero Tree Species (`src/engine/flora/`) & Real-World Height Ranges
All hero trees use a skewed multi-aged distribution (`25%` saplings, `55%` mature canopy, `20%` towering emergents) grounded in botanical height ranges (`SPECIES_HEIGHT_RANGES` in `src/engine/flora/species_catalog.js`: *Shorea robusta* `7–38 m`, *Ficus benghalensis* `6.5–28 m`, *Ficus religiosa* `6.5–32 m`, *Mangifera indica* `5–26 m`, *D. strictus*/*Bambusa bambos* `6–26 m`, *Borassus flabellifer* `7–30 m`, *Butea monosperma* `4.5–17.5 m`, *Azadirachta indica* `5.5–24 m`, *V. nilotica*/*S. catechu* `4.5–17 m`, *Magnolia champaca* `6.5–36 m`, *Dalbergia sissoo* `6–26 m`) with independent `girth`, `foliage`, and `spread` traits and sublinear allometric trunk/crown scaling (`alloR`, `alloSpan`).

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

### 8 Realistic Living Fauna Types (`src/engine/fauna/`)
Built from merged anatomical `MeshChunk` lofted geometries (`1–2` draw calls per animal group instead of dozens of raw primitives) and 5 shared cached `256×256` Canvas2D coat/plumage textures (`fauna_textures.js`):
- Spotted Chital deer (`Cittalā Migā`, *Axis axis* — dappled chestnut/cream coat texture, bent knees/hocks, cloven hooves, 3-tine lyre-shaped stag antlers)
- White river egrets (`Balākā` — S-curved lofted neck, folded wings, backward-bent ankle joints, splayed toes, golden dagger bill)
- Sarus cranes (`Sārasa`, *Antigone antigone* — tall `1.52 m` pearl-grey cranes with tertial wing-bustle plumes, bare crimson head/neck, pale ash-grey crown cap, rose-pink wading legs)
- Indian peafowl (`Mora`, *Pavo cristatus* — cobalt neck, white facial patch, 5-shaft *kalgi* crest, barred folded wings, arched alpha-cutout ocelli train fan)
- Solitary forest elephant (`Pārileyyaka Nāga`, *Elephas maximus* — stop #27, arched dome back, twin-domed forehead, smaller rimmed ears, curved ivory tusks, seamless columnar legs with pale toenails)
- Humped Indian Zebu cattle (`Go / Balivadda`, *Bos indicus* — peaceful settlement cattle near `mahanagara` / `nigama` / `gama` sites with prominent shoulder hump, dewlap, and lyre-curved horns)
- Soaring vultures / kites (`Gijjha` — cambered dihedral wings with 4 slotted fingered primary wingtips)
- Instanced fluttering butterflies (Indian species tints: Plain Tiger, Common Grass Yellow, Common Mormon) & teal dragonflies

---

## 4. Verification (`make inspect`)

`python tools/inspect_views.py --run` verifies `LOCATIONS=45` and `BIOMES=8`, runs an automated `START_AUDIT` across all 45 locations (`clear`, zero hits, dry, outside moats, unshifted `zones[0]`), runs 14 functional checks (rampart blocking, gate/causeway passage, causeway rail blocking, rotated house OBB corner, diagonal wall sliding, Kosambī clear start, Uruvelā solid vedika & Torana gap passage, moat blocking, deep tank/river shoreline blocking, Kusinārā shallow ford wading, Follow camera occlusion pull-in, and audio mute toggle), captures standardized PNG views in `game/scratch/inspect/`, checks WebGL geometry/texture memory delta across location and quality switches, tests live switching across `baranasi`, `palileyya`, `payagapatitthana`, and `campa`, loads `pose_editor.html`, and enforces 100% HTTP `200`, `0` console errors, and `0` uncaught JS exceptions (including synchronous `Runtime.evaluate` exceptions).
