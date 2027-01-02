# Ancient India Towns, Cities & Monastic Architecture Design

Research-grounded architectural specification for **The Awakened One: Path of the Buddha** (`deeper_dhamma/game`), complementing [terrain_design.md](terrain_design.md) and [game_design.md](game_design.md). Covers all **45 unique Walk Path locations (65 stops)** from `databases/buddha_map.db` using authentic **5th-century BCE (Mahājanapada / NBPW Second Urbanization)** material culture.

---

## 1. Historical & Archaeological Grounding (5th Century BCE)

### A. Second Urbanization Archaeology (*Mahājanapadas* & NBPW Period)
The Buddha lived during the height of the **Second Urbanization** of the middle Gangetic plain, marked by iron tools, punch-marked silver coinage, *Northern Black Polished Ware* (NBPW), and massive fortified capitals (*rājadhānīs*):

- **Sāvatthī (Mahet, Kosala):** Crescent-shaped packed-earth rampart faced with fired brick, dense residential quarters organized around open courtyards, storage jars, baked-brick drains, and deep terracotta **ring-wells** (vertically stacked pottery rings for sanitation and water).
- **Rājagaha (Rajgir, Magadha):** Naturally fortified five-hill valley ringed by dry-stone **Cyclopean walls**, rock-shelter caves (*Sattapaṇṇi*, *Pipphali*), and early monastic layouts such as **Jīvakārāma** (long parallel oblong halls).
- **Kosambī (Vatsa):** Massive battered mud-brick and fired-brick ramparts rising ~30–35 ft with projecting square bastion towers, moats, baked-brick courtyard houses, ring-wells, and the **Ghositārāma** monastery complex.
- **Vesālī (Vajji *gaṇasaṅgha*):** Embankment and moat fortifications centered on republican assembly halls (*santhāgāra*) rather than a single autocratic palace, flanked by monastic parks such as **Kūṭāgārasālā**.

### B. Canonical Vinaya Terminology (*Cullavagga VI — Senāsanakkhandhaka*)
Early Buddhist monastic spaces evolved from temporary reed shelters into structured Timber-and-Brick compounds:

| Pāli Term | Architectural Role | In-Game Representation |
| :--- | :--- | :--- |
| ***Kuṭī*** | Individual monastic cell / meditation hut | `3.8 × 3.2 m` clay-plastered hut on low brick/earth plinth with veranda & deep reed-thatch roof |
| ***Vihāra / Pāsāda*** | Multi-room or storied dwelling | Scaled brick-plinth plaster halls & 2-story timber-framed dwellings |
| ***Upaṭṭhānasālā*** | Pillared assembly / Dhamma hall | `11.5 × 7.6 m` colonnaded hall with raised teaching dais & double-tier *śālā* vault roof |
| ***Caṅkama*** | Covered walking-meditation cloister | `11.0 × 2.8 m` swept-earth curbed track framed by teak posts & hipped thatch canopy |
| ***Pākāra*** | Perimeter brick/earth rampart wall | Battered red-brick defensive wall (`3.8 m` tall) with crenellated parapet & wall-walk |
| ***Dvārakoṭṭhaka*** | Twin-towered fortified city gatehouse | Paired bastion towers + overhead *śālā* gatehouse spanning a `4.8 m` clear walkable road |
| ***Toraṇa*** | Freestanding ceremonial gateway | Twin carved teak pillars with arched volute lintels & flanking *vedikā* wing rails |
| ***Vedikā*** | Post-and-crossbar sacred railing | Square vertical posts (`thabha`), 3 horizontal rails (`sūcī`), rounded coping (`uṣṇīṣa`) |

### C. Visual Evidence from Sāñcī & Bhārhut Bas-Reliefs
Because 5th-century BCE superstructures were predominantly timber, bamboo, wattle-and-daub, thatch, and mud-brick, almost no standing urban roofs survive above foundation level. However, Early Historic stone reliefs at **Sāñcī** and **Bhārhut** (carved by timber- and ivory-worker guilds) faithfully preserve wooden carpentry prototypes in stone:
- **Barrel-vaulted *śālā* roofs** constructed over curved wooden ribs, crowned with terracotta *kalasa* ridge finials.
- **Horseshoe *gavakṣa* / *kūḍu* arched gable dormers** at the ends of barrel vaults, enclosing recessed wooden lattice screens (*jāla*) with **zero glass**.
- **Overhanging bracketed timber balconies** wrapped in miniature *vedikā* railings projecting above street-level doorways.
- **Two-architrave wooden *toraṇa* gateways** with mortise-and-tenon joints and scrolled volute beam ends.

### D. Strict Anti-Anachronism Guardrails
To keep the diorama unmistakably 5th-century BCE Ancient India:
- **NO** medieval Nagara / Dravida carved stone *śikharas* or tall temple towers.
- **NO** Islamic / Mughal onion domes, pointed arches, or minarets.
- **NO** glass window panes (use dark recessed openings with carved wooden *jāla* lattice grilles).
- **NO** European half-timbered gable cottages or Tudor diagonal wall bracing.
- **NO** bright neon or synthetic dyes (restrict textiles to natural earth dyes: ochre, madder red, indigo, unbleached saffron-cream).

---

## 2. Settlement Typology (All 45 Unique Walk Path Locations)

Every location in `tools/terrain_archetypes.json` (`PLACE_SETTLEMENTS`) receives a settlement `tier` plus an optional `arama` boolean flag indicating a major canonical monastery precinct:

```text
+---------------+-------+-----------------------------------------------------------------+
| Tier          | Count | Locations (place_slug) & Key Features                           |
+---------------+-------+-----------------------------------------------------------------+
| mahanagara    |   9   | savatthi*, rajagaha*, kosambi*, baranasi*, vesali*, campa*,     |
| (Fortified    |       | kapilavatthu*, mithila, kannakujja                              |
|  Great City)  |       | -> Dvarakotthaka gate, pakara rampart, 1-2 story sala houses,   |
|               |       |    market stalls, ring-well, bullock cart (+ arama if true)     |
+---------------+-------+-----------------------------------------------------------------+
| nigama        |  13   | alavi*, pava*, kusinara*, nalanda*, bhoganagara*, sankassa,     |
| (Market Town) |       | veranja*, kammasadhamma, soreyya, ukkacela, sumsumaragiri,      |
|               |       | kesaputta, gaya                                                 |
|               |       | -> Torana entrance, assembly hall, plaster houses, stalls, well |
+---------------+-------+-----------------------------------------------------------------+
| gama          |  12   | pataligama, beluva, bhandagama, hatthigamaka, kotigama, nadika, |
| (Rural        |       | ekanala, medalumpa, icchanangala, ambalatthika, anupiya*,       |
|  Village)     |       | calika                                                          |
|               |       | -> 3-4 thatched wattle/mud huts, ring-well, cart, prop clusters |
+---------------+-------+-----------------------------------------------------------------+
| sacred_grove  |   5   | lumbini, uruvela, latthivana, makutabandhana, kappasiya         |
| (Sacred Site) |       | -> Wooden vedika enclosure (Bodhi / Birth Sala), torana, kutis  |
+---------------+-------+-----------------------------------------------------------------+
| wilderness    |   6   | pandava_hill, mankulapabbata, palileyya, anoma_river_crossing,  |
| (Wild / Ford) |       | kakuttha_river, payagapatitthana                                |
|               |       | -> Pure nature (or 1 solitary hermitage kuti on hill/forest)    |
+---------------+-------+-----------------------------------------------------------------+
  * = arama: true (major canonical monastery / vihara precinct present)
```

### Flagship Sāvatthī – Jetavana – Andhavana Spatial Plan

```text
             NORTH (Z < 0)
  +--------------------------------------------------------------------+
  |   [JETAVANA ARAMA]                [SAVATTHI MARKET LANE]           |
  |    Kuti   Upatthanasala  Kuti     2F Sala House   2F Sala House    |
  |           (Dhamma Hall)             [Stall]          [Stall]       |
  |    Kuti   [Cankama]      [Torana]====[Dvarakotthaka]===(Road)==>   |
  |           [Lotus Tank]    Gate       City Gate      Ring-Well      |
  |           (Clear Sightline)       1F House  [Stall]  2F House      |
  |                                             [Bullock Cart]         |
  |                                                                    |
  |   [ANDHAVANA FOREST]              [ACIRAVATI RIVERBANK]            |
  |    Untouched deep Sala canopy      Banyan ghat, meandering river   |
  +--------------------------------------------------------------------+
```

---

## 3. Modular Asset Catalog (Metric Scale: `1 unit = 1 meter`, Avatar `= 1.75 m`)

All architecture compiles into **7 static material-batched `MeshChunk`s per world** (`brick`, `plaster`, `thatch`, `tile`, `timber`, `fabric`, `dark`), preserving low draw calls and zero GPU memory leaks on location switch.

| Asset | Module | Nominal Footprint (`W × D × H`) | Key Architectural Details |
| :--- | :--- | :--- | :--- |
| `addMonasticKuti` | `monastery_buildings.js` | `3.8 × 3.2 × 3.9 m` | Brick/earth plinth, veranda posts, clay-plaster walls, *jāla* window, deep overhanging reed-thatch roof |
| `addUpatthanasalaHall` | `monastery_buildings.js` | `11.5 × 7.6 × 8.2 m` | Stepped brick plinth, perimeter bracketed teak colonnade, *vedikā* rail, teaching dais, double-tier *śālā* vault roof |
| `addCankamaWalkway` | `monastery_buildings.js` | `11.0 × 2.8 × 3.6 m` | Brick-curbed swept earth walking track, twin teak post rows, airy hipped thatch canopy |
| `addToranaGate` | `monastery_buildings.js` | `4.8 × 1.2 × 5.4 m` | Twin teak pillars on stepped bases, double arched volute cross-lintels, vertical struts, *vedikā* wings |
| `addVedikaEnclosure` | `monastery_buildings.js` | `r = 5.2–6.2 m × 1.35 m` | Octagonal/square wooden post-and-3-rail fence with open walkable entrance gap |
| `addDvarakotthakaCityGate` | `civic_buildings.js` | `(4.8 + 2×tower + 2×wing) × 3.8 × 9.6 m` | Non-overlapping 3-tier brick bastion towers (OBB colliders), lofted *pākāra* wings, *śālā* gatehouse over `4.8 m` clear road |
| `addCourtyardMerchantHouse` | `civic_buildings.js` | `7.6 × 5.8 × (5.2–8.4 m)` | Brick plinth, timber-framed plaster walls, recessed `2.15 m` alms doorway, *jāla* windows, 2F balcony + *śālā* roof |
| `addVillageHut` | `civic_buildings.js` | `4.6 × 3.6 × 4.0 m` | Low earth plinth, corner teak posts, wattle/clay walls, overhanging reed thatch, doorway & side grain jar |
| `addMarketStall` | `civic_buildings.js` | `3.4 × 2.2 × 2.7 m` | Timber poles, angled natural-dye cotton awning, counter, woven spice baskets & stacked terracotta pots |
| `addRingWell` | `civic_buildings.js` | `r = 1.1 m` | NBPW stacked brick rim, dark water plane, stepped paving apron, teak A-frame pulley & clay *ghaṭa* jars |
| `addBullockCart` | `civic_buildings.js` | `4.4 × 1.8 × 2.2 m` | Twin 8-spoke wooden wheels (`r = 0.68 m`), plank bed, side rails, arched bamboo canopy, yoke poles |
| `addStreetPropsCluster` | `civic_buildings.js` | `3.0 × 2.4 m` | Terracotta *ghaṭa* jars, plastered grain silo, stone oil-lamp pillar (*dīpastambha*), wooden bench, bamboo fence |
| `addRampartWallRun` | `civic_buildings.js` | continuous segments | 3 stacked non-overlapping lofted wall tiers (`addLoftedWallBand`), inset merlons, continuous capsule collider |
| `addBastionTower` | `civic_buildings.js` | `4.2 × 4.2 × 9.6 m` | Non-overlapping 3-tier *aṭṭālaka* brick watchtower with timber *vedikā* gallery, *śālā* cap & OBB collider |
| `addMoatCauseway` | `civic_buildings.js` | `7.4 × 4.6 m` | Timber-and-brick bridge crossing a terrain-conforming dark-teal exterior *parikhā* moat (parapet capsule colliders) |
| `addCompoundWall` | `civic_buildings.js` | continuous (`1.45–1.85 m`) | 3-tier non-overlapping lofted mud-brick enclosure wall (`kudya`) with terracotta coping & continuous capsule collider |
| `addCivicSanthagara` | `civic_buildings.js` | `9.2 × 6.2 × 6.2 m` | Pillared crossroads civic assembly hall with raised dais & *śālā* barrel-vault roof |
| `addArtisanWorkshop` | `civic_buildings.js` | `5.4 × 4.2 m` | Potter's domed brick kiln + drying jars **or** open weaver's timber loom shed with dyed cloth bolts |
| `addBundedFields` | `civic_buildings.js` | `4 × 2` grid (`~30 × 11 m`) | Rectangular Magadhan bunded *khetta* plots with shared non-overlapping horizontal/trimmed vertical bund ridges |
| `mountCityHorizon` | `city_horizon.js` | outer ring (135–185 inst) | Ultra-light instanced *śālā* rooftops, courtyard mansions & watchtowers (**3 draw calls**, `castShadow = false`) |

---

## 4. PBR Texture Set (CC0 Poly Haven, 512×512 WebP)

Five architectural albedo + OpenGL normal pairs added to `tools/gen_textures.py` alongside the 8 terrain pairs (cached once globally inside `getSharedTerrainAssets()`):

- `clay_plaster` (`clay_plaster`) — limewashed ochre/cream mud-brick wall plaster
- `ancient_brick` (`castle_brick_02_red`) — weathered red fired-brick ramparts, plinths & ring-wells
- `thatch_reed` (`reed_roof_04`) — layered reed thatch for *kuṭīs*, village huts & *caṅkama* roofs
- `terracotta_tile` (`clay_roof_tiles_02`) — fired terracotta roof tiles for *śālā* vaults & merchant houses
- `teak_timber` (`rough_wood`) — dark seasoned teak posts, lintels, *vedikā* rails, *toraṇas* & carts

---

## 5. Verification & Visual Iteration

Architecture quality is verified via `python tools/inspect_views.py --run` into `game/scratch/inspect/architecture/`:
- `01_savatthi_city_gate.png` — Sāvatthī *Dvārakoṭṭhaka* gatehouse & *pākāra* rampart with monk scale reference
- `02_savatthi_market_lane.png` — Sāvatthī alms-round lane (2F *śālā* houses, balconies, stalls, ring-well, cart)
- `03_jetavana_monastery.png` — Jetavana *Upaṭṭhānasālā*, *Toraṇa*, *Kuṭī* huts & *Caṅkama* near lotus tank
- `04_kosambi_city.png` — Kosambī procedural `mahanagara` on Kankar bluff
- `05_pataligama_village.png` — Pāṭaligāma procedural `gama` huts & village commons
- `06_uruvela_vedika.png` — Uruvelā `sacred_grove` *Vedikā* enclosure & *Toraṇa* around Bodhi tree
- `07_savatthi_city_overview.png` — aerial overview of walled Jetavana → *parikhā* moat & continuous rampart → multi-block Sāvatthī → instanced outer-city skyline
