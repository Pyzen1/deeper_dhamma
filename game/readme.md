# The Awakened One: Path of the Buddha — Walk Path Terrain Explorer (`game/`)

Browser-native, zero-build Three.js (`r170`) 3D terrain and ecology explorer for **The Awakened One: Path of the Buddha**, generating distinct human-scale 5th-century BCE **Majjhimadesa** landscapes for **all 65 Walk Path stops (45 unique places)** from `databases/buddha_map.db`.

## Documents

- [terrain_design.md](terrain_design.md) — Procedural data pipeline, 8 physiographic terrain archetypes, 8 CC0 terrain PBR texture pairs, 10+ tree species, geology builders, and fauna catalog.
- [settlement_design.md](settlement_design.md) — 5th-century BCE Mahājanapada archaeology, Sāñcī/Bhārhut carpentry prototypes, settlement tiers for all 45 locations, modular architecture catalog, and 5 architectural PBR pairs.
- [game_design.md](game_design.md) — Full game concept, Scenario 1, mind-state mechanics, and canonical references.
- [local_assets/ref_ants_of_empire/notes.md](local_assets/ref_ants_of_empire/notes.md) — Archived reference notes from *Ants of Empire* (stored in gitignored `local_assets/`).

## Structure

```text
game/
├── index.html                        # Terrain View: location selector, minimap, HUD & Pose Studio link
├── pose_editor.html                  # Pose Studio: interactive 25-bone & alms-bowl editor
├── pose_editor.css                   # Pose Studio sidebar & joint control styles
├── style.css                         # Translucent teak & antique-gold HUD theme
├── makefile                          # help, run, textures, recipes, avatars, inspect
├── terrain_design.md                 # Multi-biome Ancient India terrain spec
├── settlement_design.md              # 5th-c BCE towns, cities & monastic architecture spec
├── local_assets/                     # Gitignored non-tracked reference & cache assets (mh_cc0_cache, refs)
├── assets/
│   ├── data/poses.json               # External definitions for all 9 canonical monastic postures
│   ├── models/                       # Exported MakeHuman CC0 SkinnedMesh binaries + avatars.json
│   └── textures/                     # 13 CC0 Poly Haven 512x512 albedo + normal pairs (8 terrain + 5 arch)
├── vendor/three/                     # Self-hosted Three.js r170 module
├── src/
│   ├── main.js                       # Terrain View boot, URL deep-links, minimap & debug hook
│   ├── pose_editor.js                # Pose Studio controller & poses.json load/save/export
│   ├── ui/hud.js                     # Terrain View DOM HUD (selector, chips, sliders, links)
│   ├── studio/                       # Pose Studio viewport (studio_scene.js) & controls (pose_controls.js)
│   ├── data/walk_path_recipes.js     # Generated 45 unique locations + 65 slug-joined stops
│   └── engine/
│       ├── math_utils.js             # Shared math, noise, fbm, mulberry32, mirrorXYZ helpers
│       ├── world_bounds.js           # Canonical playable bounds, terrain & field dimensions
│       ├── mesh_chunk.js             # Shared indexed geometry builder (flora, cards, geology, fauna)
│       ├── collision.js              # Spatial-hashed 2D CollisionWorld (circle/OBB/capsule, wall sliding, clear-start search)
│       ├── audio.js                  # Zero-asset Web Audio API procedural soundscape (wind, water, wildlife, footsteps, gong)
│       ├── walker.js                 # Locomotion physics, sliding, turning, slope/lying fit & preview pose state
│       ├── controller.js             # WASD/Arrows, click-to-walk, dbl-click run, orbit, M mute, blur reset, dispose
│       ├── minimap.js                # Fixed north-up 201x184 minimap (166x152m) + compass/pitch dials
│       ├── renderer.js               # Follow default (0 deg, 7.71m), shadows, occlusion pull-in, -22..85 pitch, dispose
│       ├── geology_builder.js        # Crags, ledges, domes, caves, ghats, hot springs
│       ├── architecture/             # 5th-c BCE cities, ramparts, moats, horizon, monasteries, carts
│       ├── fauna/                    # 8 sculpted species (deer, egrets, cranes, peafowl, elephant, Zebu)
│       ├── fauna_builder.js          # Compatibility re-export facade for ./fauna/index.js
│       ├── avatar/                   # SkinnedMesh rig, required poses.json, breath overlay, drape, rice bowl
│       ├── flora/                    # 11 hero trees + 6 perimeter LODs on 9 species leaf-sprig cards
│       ├── quality.js                # Auto-detecting WebGL quality tier (low/med/high) + manual override
│       └── terrain/                  # Pre-baked 513x513 height grid, trails, shaders & full GPU disposal
├── tests/
│   └── test_game_tools.py            # Pytest suite for CLI gates, dev_server, recipes & asset integrity
└── tools/
    ├── build_avatars.py              # CLI wrapper for avatar_pipeline/ (-r/--run, --blender-exe)
    ├── avatar_pipeline/              # Modular MakeHuman CC0 + Blender 5.2 builder (math/mh/rig/cloth/ao)
    ├── dev_server.py                 # Local dev server with POST /api/save_poses for Pose Studio (-r/--run)
    ├── gen_textures.py               # Downloads & encodes 13 CC0 Poly Haven WebP pairs (-r/--run)
    ├── terrain_archetypes.json       # Declarative 8-biome config & 45 place -> archetype/settlement maps
    ├── export_walk_path_terrain.py   # Exports buddha_map.db -> deduplicated walk_path_recipes.js (-r/--run)
    └── inspect_views.py              # Headless Chrome verifier (-r/--run, --chrome / CHROME_EXE)
```

## Controls & Deep Links

| Action | Input |
| :--- | :--- |
| Walk | `WASD` / `Arrow Keys` or Left-Click ground |
| Run | Hold `Shift` or Double-Click ground |
| Change posture | `P` or top-right **Posture** selector (`Stand`, `Alms Bowl` + **Fill/Empty Bowl** rice toggle, `Añjali Bow`, `Sit (Seat)`, `Meditate`, `Sit (Rest)`, `Prostrate`, `Lie (Back)`, `Lie (Lion)`) |
| Switch Monk / Nun | `R` or top-right **Monk** / **Nun** button |
| Orbit & tilt camera | Right-drag (yaw left/right, pitch `-22°–85°` up/down, centered on avatar) or `Q` / `E` |
| Pan camera | Middle-drag on viewport or click/drag minimap (double-click minimap to re-center) |
| Zoom | Mouse wheel (`0.55–180` iso, `0.55–48` follow; face close-up without clipping) |
| Toggle camera (`Follow` / `Iso`) | `C` or top-right button (defaults to `Follow` at `0°` pitch, `7.71 m` zoom) |
| Toggle soundscape | `M` or top-right **Sound** / **Muted** button (persisted in `localStorage`) |
| Graphics quality | Top-right **Quality** dropdown (`Auto`, `High`, `Med`, `Low` — persisted in `localStorage`) |
| Switch location | Top-left **Location** dropdown (45 unique locations grouped by terrain region) |
| Jump local landmark | Right-panel dynamic landmark chips |
| Pan / scout camera | Click or click+drag on minimap (instant, clamped to world edges; double-click to re-center) |
| Reset heading / pitch | Click the `56×56` **compass** (smoothly rotates to North) or **pitch dial** above minimap |
| Scrub sun arc | Top-left **Time of Day** slider (`Dawn` → `Dusk`) |

> Note: Water and moat traversal are depth-aware — shallow fords, sandbars, and shoreline edges (`<= 0.65 m`) are wadeable with subtle water drag, while deep river/tank channels (`> 0.65 m`) and off-bridge defensive moats are smoothly blocked.

URL deep-links are supported: `?location=uruvela`, `?location=rajagaha`, `?location=kusinara`, `?role=nun`, `?posture=sit_meditate`, `?quality=low`, or `?mute=1`.

## Pose Studio (`pose_editor.html`)

Use the top-bar **Pose Studio** / **Terrain View** links to switch between the explorer and the interactive rig editor (preserving active `role` and `posture`).

- Loads and edits [assets/data/poses.json](assets/data/poses.json) directly against the live `THREE.SkinnedMesh` robes and alms bowl on a flat `y = 0.000` studio floor.
- Supports all **25 bones** (`rx`/`ry`/`rz` radians + degrees), **Mirror L↔R** (`(rx, -ry, -rz)`), **Pelvis / Ground Offset**, and **Alms Bowl** (`X`, `Y`, `Yn` for Nun, `Z`).
- **Saving**: Run `make run` (or `python tools/dev_server.py --run`) so clicking **Save** writes directly to `assets/data/poses.json` via `POST /api/save_poses`. On a plain static `http.server`, **Save** falls back to the browser Save picker / downloading `poses.json`.

## Commands

```powershell
cd C:\dev\deeper_dhamma\game
python tools/dev_server.py --run  # Serve at http://127.0.0.1:34270/ with direct Pose Studio saving
make run                          # Serve at http://127.0.0.1:34270/ via dev_server.py (with Pose Studio save)
make avatars                      # Rebuild MakeHuman CC0 SkinnedMesh binaries via Blender 5.2
make textures                     # Regenerate 13 seamless 512x512 CC0 WebP albedo + normal pairs
make recipes                      # Re-export 65 Walk Path recipes from databases/buddha_map.db
make inspect                      # Run 45-map start audit, collision checks, captures & leak checks
make test                         # Run pytest suite for game/tools and asset integrity
```
