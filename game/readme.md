# Pāṭipada: Footsteps in the Dhamma — Terrain Lab (`game/`)

Browser-native, zero-build Three.js (`r170`) 3D terrain and ecology sandbox for **Pāṭipada: Footsteps in the Dhamma**, depicting a cohesive, human-scale 5th-century BCE **Majjhimadesa** (Ancient India) landscape.

This workspace is currently focused on the **terrain, water, flora, fauna, and lighting foundation** before re-introducing scenarios, buildings, dialogue, or NPCs.

## Documents

- [terrain_design.md](terrain_design.md) — Human-scale metric standard, 6 canonical ecoregions, Pāli flora & fauna catalog, and `databases/buddha_map.db` → `TerrainRecipe` streaming bridge.
- [game_design.md](game_design.md) — Full game concept, Scenario 1 (*Dawn in Sāvatthī — The Alms Round & The Shadow of Andhavana*), mind-state mechanics, and canonical references.
- [ref_ants_of_empire/notes.md](ref_ants_of_empire/notes.md) — Archived reference notes from *Ants of Empire*.

## What Is Built

```text
game/
├── index.html                  # Self-contained ES module shell & dark-teak HUD
├── style.css                   # Translucent teak & antique-gold HUD styling
├── makefile                    # help, run, textures, inspect
├── terrain_design.md           # Ancient India terrain & ecology specification
├── game_design.md              # Initial game design document
├── readme.md                   # This overview
├── assets/textures/            # 4 CC0 Poly Haven 512x512 albedo + normal maps
├── vendor/three/               # Self-hosted Three.js r170 module
├── ref_ants_of_empire/         # Archived visual/shader reference
├── src/
│   ├── main.js                 # Boot, 1.75m reference walker, biome jumps, debug hook
│   └── engine/
│       ├── controller.js       # WASD/Arrows, click-to-walk, orbit, zoom, camera toggle
│       ├── renderer.js         # 2048x2048 texel-snapped shadows, sky dome, linear fog
│       ├── terrain.js          # 760x760 heightmap, 768x768 TrailField, PBR splat & water shaders
│       ├── flora_builder.js    # 5 hero tree species, 3 parity perimeter archetypes, understory
│       └── fauna_builder.js    # Chital deer, white egrets, Indian peafowl, butterflies, dragonflies
└── tools/
    ├── gen_textures.py         # Regenerates CC0 Poly Haven WebP texture pairs
    └── inspect_views.py        # Headless Chrome SwiftShader 6-view verifier
```

### Key Technical Highlights
- **Expanded Scale:** `760 × 760` continuous heightmap (`240` segments), `768 × 768` `TrailField` (roads, baked ground AO, biome moss mask), `X ∈ [-92, +74], Z ∈ [-74, +78]` walkable basin framed by rolling foothills and meandering Aciravatī river.
- **Equal Tree Bark & Leaf Detail Across All Species & Tiers:**
  - **5 Hero Species (~82 trees covering the walkable basin + boundary buffer):** `Nigrodha` (Banyan), `Sāla`, `Amba` (Mango), `Veḷu` (Bamboo), and `Tāla` (Palmyra fan palm) with fluted/ringed normal-mapped bark, buttress roots, aerial prop-roots, 3rd-order twigs, and dense multi-segment curved `veinUV` foliage.
  - **3 Hero-Grade Instanced Perimeter Archetypes:** `~320` Near (`d < 175m`, `castShadow = true`) and `~520` Far (`175–335m`, `castShadow = false`) using `flutedTrunk` / `ringedPalmTrunk`, buttress roots, curved `2`-seg `veinUV` leaves, world-space wind sway, and baked ground AO.
- **Living Fauna & Authentic Floor Details:** Spotted Chital deer herds, wading white river egrets, patrolling Indian peafowl, fluttering butterflies, shimmering teal dragonflies, mossy fallen *sāla* logs with shelf bracket fungi, fluted *vammika* termite mounds (`MN 23`), plumed *kusa* grass, marigolds, ivory *mallikā* jasmine, blue-violet wild indigo, raised-stem 20-petal sacred lotuses, `~4,500` turf grass micro-tufts, and `~2,200` fallen leaves.
- **Real CC0 Textures:** Uses four Poly Haven 512×512 albedo + OpenGL normal pairs (`ochre_earth`, `meadow_duff`, `bark_sal`, `mossy_rock`); see [assets/textures/license_cc0.txt](assets/textures/license_cc0.txt).

## Controls

| Action | Input |
| :--- | :--- |
| Walk | `WASD` / `Arrow Keys` or Left-Click ground |
| Faster glide | Hold `Shift` |
| Orbit camera | Right-drag or `Q` / `E` |
| Zoom | Mouse wheel |
| Toggle camera (`Iso` / `Follow`) | `C` or top-right button |
| Jump biome | `Jetavana`, `Sāvatthī`, `Riverbank`, `Andhavana` buttons |
| Scrub sun arc | Top-left **Time of Day** slider (`Dawn` → `Dusk`) |

## Commands

```powershell
cd C:\dev\deeper_dhamma\game
make run        # Serve terrain lab locally at http://127.0.0.1:34270/
make run PORT=8080
make textures   # Regenerate seamless 512x512 CC0 WebP albedo + normal maps
make inspect    # Capture & verify 6 standardized 1280x760 views via headless Chrome
```

Verification screenshots are written to `game/scratch/inspect/` (gitignored).
