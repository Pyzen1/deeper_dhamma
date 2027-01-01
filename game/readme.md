# Pāṭipada: Footsteps in the Dhamma — Walk Path Terrain Explorer (`game/`)

Browser-native, zero-build Three.js (`r170`) 3D terrain and ecology explorer for **Pāṭipada: Footsteps in the Dhamma**, generating distinct human-scale 5th-century BCE **Majjhimadesa** landscapes for **all 65 Walk Path stops (45 unique places)** from `databases/buddha_map.db`.

## Documents

- [terrain_design.md](terrain_design.md) — Procedural data pipeline, 8 physiographic terrain archetypes, 8 CC0 PBR texture pairs, 10+ tree species, geology builders, and fauna catalog.
- [game_design.md](game_design.md) — Full game concept, Scenario 1, mind-state mechanics, and canonical references.
- [ref_ants_of_empire/notes.md](ref_ants_of_empire/notes.md) — Archived reference notes from *Ants of Empire*.

## Structure

```text
game/
├── index.html                        # Location selector, minimap, landmarks & camera HUD
├── style.css                         # Translucent teak & antique-gold HUD theme
├── makefile                          # help, run, textures, recipes, inspect
├── terrain_design.md                 # Multi-biome Ancient India terrain spec
├── assets/textures/                  # 8 CC0 Poly Haven 512x512 albedo + normal pairs
├── vendor/three/                     # Self-hosted Three.js r170 module
├── src/
│   ├── main.js                       # Boot, URL deep-links (?location=), walker, minimap
│   ├── data/walk_path_recipes.js     # Generated 45 unique locations (8 terrain archetypes)
│   └── engine/
│       ├── controller.js             # WASD/Arrows, click-to-walk, yaw+pitch orbit, zoom, C
│       ├── minimap.js                # Fixed north-up 201x184 minimap (166x152m) + compass/pitch dials
│       ├── renderer.js               # 2048px shadows, tonemapped sky/fog, 18-180 iso zoom, smooth reset
│       ├── terrain.js                # 760x760 seeded heightmap, real-world tree heights, shaders
│       ├── geology_builder.js        # Crags, ledges, domes, caves, ghats, hot springs
│       ├── flora_builder.js          # 11 varied tree species (4.5-38m), 6 perimeter archetypes
│       └── fauna_builder.js          # Deer, egrets, Sarus cranes, peafowl, elephant, vultures
└── tools/
    ├── gen_textures.py               # Downloads & encodes 8 CC0 Poly Haven WebP pairs
    ├── export_walk_path_terrain.py   # Exports buddha_map.db -> walk_path_recipes.js (-r/--run)
    └── inspect_views.py              # Headless Chrome 8-biome visual verifier
```

## Controls & Deep Links

| Action | Input |
| :--- | :--- |
| Walk | `WASD` / `Arrow Keys` or Left-Click ground |
| Faster glide | Hold `Shift` |
| Orbit & tilt camera | Right-drag (yaw left/right, pitch `10.2°–60°` up/down) or `Q` / `E` |
| Zoom | Mouse wheel (`18–180` iso, `8–48` follow) |
| Toggle camera (`Iso` / `Follow`) | `C` or top-right button |
| Switch location | Top-left **Location** dropdown (45 unique locations grouped by terrain region) |
| Jump local landmark | Right-panel dynamic landmark chips |
| Pan / scout camera | Click or click+drag on minimap (instant, clamped to world edges; double-click to re-center) |
| Reset heading / pitch | Click the `56×56` **compass** (smoothly rotates to North) or **pitch dial** above minimap |
| Scrub sun arc | Top-left **Time of Day** slider (`Dawn` → `Dusk`) |

> Note: Water collision is temporarily disabled in `src/engine/terrain.js` (`resolveCollision`) so the walker can wade freely through rivers and tanks while inspecting terrain.

URL deep-links are supported: `?location=uruvela`, `?location=rajagaha`, or `?location=kusinara`.

## Commands

```powershell
cd C:\dev\deeper_dhamma\game
make run        # Serve locally at http://127.0.0.1:34270/
make textures   # Regenerate 8 seamless 512x512 CC0 WebP albedo + normal pairs
make recipes    # Re-export 65 Walk Path recipes from databases/buddha_map.db
make inspect    # Capture & verify all 8 biome PNGs in scratch/inspect/
```
