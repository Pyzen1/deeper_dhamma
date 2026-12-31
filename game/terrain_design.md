# Ancient India Terrain & Ecological Design Plan

Cohesive world-building specification for **Pāṭipada: Footsteps in the Dhamma**, aligning ground surfaces, water, flora, fauna, lighting, and human scale into a unified 5th-century BCE **Majjhimadesa** landscape. This specification governs the current terrain lab in `game/` and is structured to sit directly on top of `databases/buddha_map.db` when world-region streaming is enabled.

---

## 1. Human-Scale & Cohesive Detail Standard

Earlier iterations borrowed ant-scale proportions (short `1.42×r` trunks, `1.8m` daisies, European red-spotted fly-agaric toadstools). That broke both cultural authenticity and cohesion once paired with real photographic ground textures. Every asset in the world now follows a strict metric scale anchored to a single monk/nun figure:

```text
Scale Standard (1 world unit ≈ 1.0 meter)
+------------------------+------------------+----------------------------------------------+
| Element                | Height / Span    | Procedural Detail Requirement                |
+------------------------+------------------+----------------------------------------------+
| Walker (Monk / Nun)    | 1.75 m           | Contact shadow, saffron robe silhouette      |
| Ground flowers & herbs | 0.15 – 0.52 m    | Curved stems, multi-petal 3D blooms, AO dab  |
| Pinnate ferns & bushes | 0.55 – 1.45 m    | Paired angled leaflets, midrib crease, sway  |
| Kusa / munja grass     | 0.80 – 1.40 m    | Arching blades + silvery upright plumes      |
| Vammika termite mounds | 0.50 – 0.90 m    | Fluted red-ochre clay spires + root AO       |
| Mossy fallen logs      | 2.80 – 5.20 m    | Normal-mapped bark, shelf fungi, fern collar |
| Chital deer / peafowl  | 0.90 – 1.15 m    | Multi-part articulated meshes, idle motion   |
| White river egrets     | 0.85 – 1.05 m    | S-curved neck, wading legs, foraging bob     |
| Amba (Mango) / Veḷu    | 7.5 – 11.0 m     | Multi-limb branching / segmented culms       |
| Sāla / Nigrodha / Tāla | 10.0 – 15.0 m    | Fluted roots, branching limbs, 200+ sprays   |
| Distant perimeter tree | 9.0 – 14.5 m     | 3 bark+crown archetypes (~110 leaves each)   |
+------------------------+------------------+----------------------------------------------+
```

### Cohesive Detail Pillars
1. **Shared Photographic PBR Language:** All bark, rock, soil, and forest-duff surfaces reuse the four CC0 Poly Haven 512×512 albedo + tangent-space normal maps (`ochre_earth`, `meadow_duff`, `bark_sal`, `mossy_rock`) with real UV tiling and world-space dappled sunlight (`woodlandSunlight(vec3 p)`).
2. **Zero Primitive Silhouettes:** No smooth sphere/icosahedron canopies, no untextured cylinder trunks, and no flat billboard grass. Both hero foreground trees and distant instanced treeline archetypes feature flared roots, branching bark limbs, and arched 3D foliage sprays with midrib `veinUV` translucency and wind `bend` sway.
3. **Ground-to-Asset Contact (Baked AO):** Every tree, buttress root, aerial prop-root, bamboo clump, fallen log, *vammika* mound, boulder, fern, grass tuft, and wildflower cluster dabs soft ambient occlusion into the `768 × 768` `TrailField` texture (`channel G`) before the heightmap mesh uploads.
4. **Authentic Cultural Palette:** European fly-agaric toadstools and giant garden daisies are retired in favor of 5th-century BCE Gangetic Plain ecology: golden marigolds, ivory *mallikā* jasmine, blue-violet wild indigo, sacred lotuses, *kusa* grass, *sāla*, banyan, mango, bamboo, and palmyra palms.

---

## 2. World Layout & Expanded Scale (Terrain Lab)

The terrain lab expands from `420 × 420` to **`760 × 760` world units** (`FIELD_SIZE = 380`, `FIELD_RES = 768`, `TERRAIN_SEGMENTS = 240`), with a **`180 × 160` walkable basin** (`X ∈ [-92, +74]`, `Z ∈ [-74, +78]`) framed by rolling hills, a meandering eastern river valley, and ~1,100 distant multi-part trees fading smoothly into linear distance haze (`THREE.Fog` `95 → 295`, tightening to `70 → 220` in deep forest).

```text
+-----------------------------------------------------------------------------+
|                    NORTHERN FOOTHILLS (z < -130, Himalaya haze)             |
|                                                                             |
|         [Sāvatthī Crossroad & Northern Alluvial Plain]                      |
|         X: -30..+42, Z: -68..-6   (wide Uttarāpatha ochre road)             |
|                                                             \               |
|    [Jetavana Grove &         \                               |  Aciravatī   |
|     Lotus Tank]               +---> ochre pilgrim paths      |  River       |
|    X: -84..-34, Z: -36..+16   |                              |  (centerX    |
|    Tank: (-58, -6), 10.5×8.2  |        Grand Banyan Ghat     |   ~66..76,   |
|                               |        (46, 18)              |   width ~27) |
|                               |                              |              |
|    [Andhavana Deep Sāla Forest]                              |              |
|    X: -84..+28, Z: +20..+76   (dense canopy, glade (-34,44)) /              |
|                                                                             |
|                    SOUTHERN & WESTERN HORIZON TREELINE                      |
+-----------------------------------------------------------------------------+
```

Four distinct inspection zones:
- **Jetavana Grove & Lotus Tank (West):** Quiet monastery park character with sacred lotus tank, mango and bamboo clusters, chital deer grazing in morning sun, wading egrets, and peafowl.
- **Sāvatthī Crossroad & Northern Alluvial Plain (Center/North):** Sun-warmed ochre *Uttarāpatha* trading road, palmyra palms flanking open meadow, wild indigo and marigolds, distant northern hills echoing the Terai/Himalayan backdrop.
- **Aciravatī River Valley & Grand Banyan Ghat (East):** Wide meandering shoal-to-deep river (`WATER_LEVEL = -0.38`, bed down to `-2.03`), sandy shoreline, river boulders, lotus coves, wading white egrets, and a monumental riverbank *Nigrodha* banyan at `(46, 18)` with cascading prop-roots.
- **Andhavana Deep Sāla Forest (South/SW):** Dense towering *Sāla* cathedral canopy, cooler dappled haze, mossy fallen logs with shelf fungi, pinnate fern banks, fluted *vammika* termite mounds (`MN 23`), and a quiet forest clearing at `(-34, 44)`.

---

## 3. Six Canonical Ecoregions of Majjhimadesa

Mapping the real geography of `databases/buddha_map.db` into reusable terrain biomes:

```text
+-----------------------------------+-----------------------------------+-----------------------------------+
| Ecoregion (Pāli / Geographic)     | Representative Map Places         | Soil, Relief & Dominant Species   |
+-----------------------------------+-----------------------------------+-----------------------------------+
| 1. Kosala / Terai Alluvial Plain  | Sāvatthī, Lumbinī, Kapilavatthu   | Soft ochre loam, gentle swells,   |
|    (Northern foothills border)    | Rohiṇī & Hiraññavatī rivers       | Sāla, Mango, Bamboo, Kusa grass   |
+-----------------------------------+-----------------------------------+-----------------------------------+
| 2. Central Gangetic Floodplain    | Vesālī, Pāṭaliputta, Campā,       | Silty flats, broad meandering     |
|    (Wide shoal-rich river basins) | Gaṅgā, Yamunā, Sarabhū, Aciravatī | rivers, Palmyra, Banyan, Lotuses  |
+-----------------------------------+-----------------------------------+-----------------------------------+
| 3. Magadha & Rājagaha Hills       | Rājagaha, Gijjhakūṭa, Laṭṭhivana, | Stratified sandstone ridges,      |
|    (Rocky escarpments & caves)    | Jīvakambavana                     | boulders, Bamboo, Mango, Scrub    |
+-----------------------------------+-----------------------------------+-----------------------------------+
| 4. Deep Monsoon Forest            | Andhavana, Mahāvana,              | Thick dark humus & leaf duff,     |
|    (Arañña / Mahāvana)            | Gosiṅgasālavanadāya               | tall Sāla, fallen logs, Vammika   |
+-----------------------------------+-----------------------------------+-----------------------------------+
| 5. Monastery Grove & Village Park | Jetavana, Ambapālivana,           | Swept ochre paths, lotus tanks,   |
|    (Ārāma / Gāma)                 | Añjanavana, Macchikāsaṇḍa         | Mango, Pipal/Banyan, Marigolds    |
+-----------------------------------+-----------------------------------+-----------------------------------+
| 6. Semi-Arid Western / Deccan     | Kosambī outskirts, Verañjā,       | Dry warm sand-ochre earth, sparse |
|    Scrub & Dry Plains             | Godhāvarī corridor                | grass tufts, Palmyra, thorn scrub |
+-----------------------------------+-----------------------------------+-----------------------------------+
```

---

## 4. Canonical Flora & Fauna Catalog

### Trees (5 Hero Human-Scale Builders + 3 Distant Instanced Archetypes)

| Pāli Name | Botanical / Common | Height | Key Visual Signature & Procedural Spec |
| :--- | :--- | :--- | :--- |
| `Nigrodha` / `Assattha` | Banyan / Sacred Fig | 10–14 m | `14`-seg `flutedTrunk` + 8 buttress roots, bark burls, climbing `pippalī` vine, 7 limbs → 21 secondary → 42 fine 3rd-order twigs, 10–14 fluted aerial prop-roots with soil rootlets, ~850 `3`-seg curved `veinUV` leaves. |
| `Sāla` | *Shorea robusta* | 11–15 m | Straight `14`-seg `flutedTrunk` bole + 7 buttress roots, climbing vine + shelf fungi, 6 limbs → 18 secondary → 36 fine 3rd-order twigs, dense `3`-seg `veinUV` sprays + multi-bud cream-gold blossom panicles. |
| `Amba` | Mango (*Mangifera indica*) | 7.5–10 m | `13`-seg `flutedTrunk` bole + 6 buttress roots, 6 limbs → 18 secondary → 36 fine twigs, slender lance-oval `3`-seg mango leaves, hanging golden mangoes on fruiting stalks. |
| `Veḷu` | Giant Clumping Bamboo | 7.5–11 m | 12–15 arching `8`-seg culms with pale-ochre nodal rings, dark-tan basal culm sheaths, forked upper side-branchlets, and feathery `3`-seg lance leaves in nodal fans. |
| `Tāla` | Palmyra Fan Palm | 10–13 m | Curved `14`-seg `ringedPalmTrunk` (`24` leaf-scar ridges, flared fibrous root bulb, 8 short rootlets), 10 crownshaft petiole boots, 3 fruit clusters, 19 arched petioles × 11 slender `3`-seg pleated fan leaflets (~209 blades). |

Hero-grade instanced perimeter archetypes (`~320` Near `d < 175m` with `castShadow = true` + `~520` Far `175m ≤ d ≤ 335m` with `castShadow = false`, leaving an 82-hero-tree walkable boundary buffer `X ∈ [-105, +87], Z ∈ [-87, +91]` and baking AO dabs into `TrailField`):
1. **Sāla Archetype:** `12`-seg `flutedTrunk` + 6 buttress roots + 5 limbs + 12 twigs + `~190` `2`-seg curved `veinUV` leaves (multi-tone inner/outer vertex colors).
2. **Banyan / Mango Archetype:** `12`-seg `flutedTrunk` + 6 buttress roots + 5 limbs + 12 twigs + 4 aerial prop-roots + `~200` `2`-seg curved `veinUV` leaves.
3. **Palmyra Archetype:** `12`-seg `ringedPalmTrunk` (`18` leaf-scar rings + root bulb + crownshaft boots) + 16 arched petioles × 9 slender `2`-seg pleated fan leaflets (`144` curved blades).

### Ground, Understory & Water Flora

| Pāli / Common | Height / Span | Biome Placement & Detail |
| :--- | :--- | :--- |
| `Paduma` / `Puṇḍarīka` (Lotus) | 0.5–0.9 m pad | Raised stem, notched lily pads, 20-petal pink/ivory lotus blossoms with gold seed pods in tank & river coves. |
| `Kusa` / `Munja` Grass | 0.8–1.4 m | Arching curved blades topped with upright silvery-cream seed plumes along banks, fields & roadsides. |
| Short Turf Grass | 0.18–0.45 m | ~4,500 fine multi-blade micro-tufts blended across clearings and meadow slopes. |
| Pinnate Ferns | 0.55–1.1 m | ~380 7-frond curved ferns with paired angled leaflets clustered in forest shade, boulders, and logs. |
| Indian Wildflowers | 0.22–0.52 m | ~420 clusters of golden marigolds (*Tagetes*), 5-petal ivory *mallikā* jasmine, and blue-violet wild indigo. |
| Mossy Fallen Logs | 2.8–5.2 m | ~18 horizontal normal-mapped bark trunks with hollow ends, layered shelf bracket fungi, and fern collars. |
| `Vammika` Termite Mounds (`MN 23`) | 0.5–0.9 m | Multi-spire fluted clay mounds with dark basal vent hollows in Andhavana forest shadows. |
| Sandstone Boulders | 0.3–1.8 m | ~28 multi-harmonic weathered rock domes with moss-tinted companion pebbles and AO skirts. |
| Fallen Dry Leaves | 0.16–0.32 m | ~2,200 curled ochre, russet, and amber 3D leaf litter shapes scattered along trails and groves. |

### Living Fauna (Animated 3D Instanced / Articulated Meshes)

| Pāli Name | Species | Count | Placement & Motion |
| :--- | :--- | :--- | :--- |
| `Cittalā Migā` | Spotted Chital Deer | 7 (2 herds) | Jetavana meadow & Andhavana edge; dappled warm fawn coats with cream spots, grazing dip & watchful head-lift cycles. |
| `Balākā` / `Koñca` | White River Egrets | 8 | Aciravatī river shoals & Jetavana Lotus Tank shallows; slender wading legs, S-curve neck, foraging bill-dip. |
| `Mora` | Indian Peafowl | 3 | Jetavana & Andhavana glade; iridescent blue neck, triple crest, elongated eye-spotted tail train, slow curved walk arc. |
| Butterflies & Dragonflies | Mixed insects | 28 | Instanced fluttering warm saffron/cream butterflies over wildflowers & shimmering teal-blue dragonflies skimming water. |

---

## 5. `buddha_map.db` → 3D `TerrainRecipe` Integration Bridge

When transitioning from this standalone terrain lab to the navigable Ancient India map, `terrain.js` will accept a declarative `TerrainRecipe` generated from SQLite records in `databases/buddha_map.db` (without changing any shader or flora builder code):

```text
+-----------------------------------+       +--------------------------------------+
|     databases/buddha_map.db       |       |        TerrainRecipe (JSON)          |
|  - places (lat, lng, category)    |       |  - origin: { lat, lng }              |
|    210 sites: towns, monasteries, | ----> |  - ecoregion: "kosala_alluvial"      |
|    groves, capitals, stupas       |       |  - relief: { hillMask, ridgeHeight } |
|  - rivers (10 named watercourses) |       |  - water:  [ riverSpline[], tanks[] ]|
|    Gaṅgā, Aciravatī, Nerañjarā... |       |  - roads:  [ uttarapathaSpline[] ]   |
|  - canonical groves & parks       |       |  - speciesWeights: { sala, banyan,   |
|    Jetavana, Andhavana, Lumbinī.. |       |      mango, bamboo, palmyra }        |
+-----------------------------------+       +--------------------------------------+
                                                               |
                                                               v
                                            +--------------------------------------+
                                            |   Pāṭipada Terrain Engine (game/)    |
                                            |  - terrain.js (heightmap, TrailField,|
                                            |    PBR splat shader, water shader)   |
                                            |  - flora_builder.js (5 hero trees,   |
                                            |    3 instanced archetypes, understory|
                                            |  - fauna_builder.js (regional fauna) |
                                            +--------------------------------------+
```

### Coordinate Projection & Biome Rules
- **Local Projection:** Project a target site's `(lat, lng)` window into a `760 × 760` local tangent-plane chunk centered on the active monastery, town, or forest glade, preserving north-up alignment with the map database.
- **Deterministic Seeding:** Seed `mulberry32` from the place's canonical integer `id` so returning to `Jetavana`, `Andhavana`, or `Jīvakambavana` always reproduces the exact same groves, boulders, fallen logs, and river curves.
- **Species Weight Injection:** Place tags override default flora weights:
  - `Ambapālivana` / `Jīvakambavana` → elevate `mango` (`0.55`).
  - `Laṭṭhivana` → elevate `palmyra` (`0.60`).
  - `Veḷuvana` → elevate `bamboo` (`0.65`).
  - `Gosiṅgasālavanadāya` / `Andhavana` → elevate `sala` (`0.70`), tighten forest fog & canopy dapple contrast.
- **Hydrology Continuity:** River splines (`Gaṅgā`, `Yamunā`, `Aciravatī`, `Nerañjarā`, `Sarabhū`, `Gaṇḍakī`, `Soṇa`, `Godhāvarī`, `Rohiṇī`, `Hiraññavatī`) drive both heightmap carving (`getRiverSignedDistance`) and bank flora/egret placement automatically.

---

## 6. Verification & Performance Targets

- **Automated Visual Gate:** `make inspect` captures 6 standardized `1280 × 760` views in `game/scratch/inspect/`:
  1. `01_jetavana_grove_iso.png`
  2. `02_savatthi_crossroad_iso.png`
  3. `03_aciravati_banyan_iso.png`
  4. `04_andhavana_sala_iso.png`
  5. `05_valley_horizon_follow.png`
  6. `06_species_detail_parity_iso.png`
- **Runtime Hygiene:** 100% HTTP `200`, `0` console errors, `0` uncaught JS exceptions, and SwiftShader headless capture finishing comfortably under `35s`.
- **Visual Acceptance:** Ground textures, bark/branches, human-scale flowers, fallen logs, *vammika* mounds, lotuses, living fauna, distant instanced trees, and atmospheric fog must read as one cohesive 5th-century BCE Indian landscape.
