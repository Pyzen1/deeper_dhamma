# Ants of Empire — Preserved Reference Notes

Archived from `https://ants-of-empire.vercel.app/` on `2026-12-31`.
Saved files in this folder:
- `index.html` (`1,260` bytes)
- `assets/index.js` (`72,635` bytes — original `index-Cm8bdb08.js`)
- `assets/index.css` (`34,834` bytes — original `index-DhBCVCUz.css`)
- `assets/game.js` (`129,697` bytes — original `game-DLOMsln0.js`)
- `assets/game.css` (`3,547` bytes — original `game-CGEu8UjL.css`)

*(The 3D world in `game.js` is 100% real procedural Three.js WebGL — NOT 2.5D sprites. Only UI icons, portraits, and the radar minimap use `/art/*.webp`.)*

## Architecture Pipeline

```text
+-----------------------------------+     +-----------------------------------+
| 4 Tileable Albedo + Normal Pairs  |     | Paint & AO DataTexture (eo)       |
| - forest_ground_04 (+ _n)         |     | - R: spline-carved worn paths     |
| - forest_leaves_02 (+ _n)         |     | - G: soft baked ground AO dabs    |
| - bark_brown_02 (+ _n)            |     +-----------------------------------+
| - mossy_rock (+ _n)               |                       |
+-----------------------------------+                       v
                 |                        +-----------------------------------+
                 +----------------------> | Custom onBeforeCompile GLSL       |
                                          | - Per-pixel albedo+normal splat   |
+-----------------------------------+     | - sunlight(vec3 p) canopy beams   |
| 4-Octave RGBA Noise DataTexture   | --> | - Direct/indirect contrast push   |
| (noiseForest, 256x256)            |     | - Shoal-to-deep pond/water shader |
+-----------------------------------+     +-----------------------------------+
```

## 6 Key Rendering Techniques Extracted from `assets/game.js`

1. **Per-Pixel Normal-Mapped Terrain Splatting (`ao` & `no` snippets inside `ro()`)**
   - Uses only 4 tileable PBR textures + tangent-space normal maps (`_n`).
   - Samples dirt (`map`, `normalMap`) and moss/leaf litter (`duffMap`, `duffNormal`) at different noise-warped world UVs (`earthUV`, `mossUV`).
   - Blends both albedo and tangent-space normals per pixel (`normal = normalize(tbn * mapN)`) using a 4-octave RGBA noise texture (`noiseForest`) and a painted trail/occlusion field (`trailMap`).
   - Desaturates the warm cast of leaf litter before tinting with biome `turf` color so moss stays crisp and cohesive.

2. **World-Space Dappled Canopy Sunlight (`sunlight(vec3 p)` inside `oo`)**
   - Injected into `#include <opaque_fragment>` across floor, water, flora, and rock materials:
     - Computes drifting beam UV from `(p.xz - p.y * vec2(.696, .478)) * .020`.
     - Gently sways with `sin(tForest * .47 + ...)` and `cos(tForest * .34 - ...)`.
     - Mixes cool blue-teal canopy shade (`vec3(.36, .49, .59)`) against warm golden sunbeams (`vec3(1.24, 1.14, .99)`) plus bright dancing flecks (`fleck * vec3(.39, .31, .16)`).
   - Boosts light contrast in `#include <lights_fragment_end>`: `directDiffuse *= 1.24; indirectDiffuse *= .68;`.

3. **Painted Trail & Baked Ground AO Field (`class eo`)**
   - `DataTexture` covering the playable world:
     - `R` channel stores spline-carved worn paths and sunlit clearings (`dab(x, z, r, 0, strength)`).
     - `G` channel stores soft radial ground AO dabs under every tree trunk, obstacle, pond rim, and flora cluster (`dab(x, z, r, 1, strength)`), multiplying ground soil by `1.0 - 0.72 * paintField.g`.

4. **Camera-Following Texel-Snapped Shadow Camera (`mo()`)**
   - `2048x2048` directional shadow map whose orthographic frustum tightly hugs the camera target (`N = 26 / 38 / 61` depending on zoom), snapping `target` to whole shadow texels (`round(u / X) * X - u`) to prevent edge shimmering while staying ultra-sharp.

5. **Chunk-Merged Sculpted 3D Flora (`function fo()`)**
   - Merges curved multi-segment 3D grass blades, ferns, flower petals, mushrooms, and fallen leaves into `16x16` spatial chunks (minimal draw calls for thousands of plants).
   - Uses a `bend` vertex attribute for smooth GPU wind sway and `veinUV` for subtle petal edges / leaf midribs in the fragment shader.

6. **Shoal-to-Deep Water Shader (`kind === "water"`)**
   - Blends bright sandy translucent shoal rims into rich deep emerald-teal pond centers with animated ripples, keeping shorelines soft and natural.

## Extra Note on Object Material (`Os()`)
- Shared `MeshPhongMaterial` / `onBeforeCompile` adds world-local procedural grain (`grainMap`), triplanar-style fibrous bark (`barkMap`), baked vertex AO/finish attributes, instanced radial contact shadows beneath units/props, and additive glowing lamp halos.
