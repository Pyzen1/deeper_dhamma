"""
Downloads 13 verified official Poly Haven CC0 1K albedo + OpenGL normal map pairs
and saves crisp Lanczos-resized 512x512 WebP textures into game/assets/textures/:

  Terrain (8):
    - ochre_earth(.webp/_n.webp)        <- forest_ground_04 (CC0)
    - meadow_duff(.webp/_n.webp)        <- forest_leaves_02 (CC0)
    - bark_sal(.webp/_n.webp)           <- bark_brown_02 (CC0)
    - mossy_rock(.webp/_n.webp)         <- mossy_rock (CC0)
    - river_sand(.webp/_n.webp)         <- aerial_sand (CC0)
    - ganges_pebbles(.webp/_n.webp)     <- ganges_river_pebbles (CC0)
    - cracked_arid_earth(.webp/_n.webp) <- cracked_red_ground (CC0)
    - cliff_quartzite(.webp/_n.webp)    <- cliff_side (CC0)

  Architecture (5):
    - clay_plaster(.webp/_n.webp)       <- clay_plaster (CC0)
    - ancient_brick(.webp/_n.webp)      <- castle_brick_02_red (CC0)
    - thatch_reed(.webp/_n.webp)        <- reed_roof_04 (CC0)
    - terracotta_tile(.webp/_n.webp)    <- clay_roof_tiles_02 (CC0)
    - teak_timber(.webp/_n.webp)        <- rough_wood (CC0)
"""

from io import BytesIO
from pathlib import Path
import argparse
import urllib.request
from PIL import Image

OUT_DIR = Path(__file__).resolve().parent.parent / "assets" / "textures"
SIZE = 512
USER_AGENT = "deeper-dhamma-game/1.0"

ASSETS = [
    (
        "ochre_earth",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/forest_ground_04/forest_ground_04_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/forest_ground_04/forest_ground_04_nor_gl_1k.jpg",
        "forest_ground_04",
    ),
    (
        "meadow_duff",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/forest_leaves_02/forest_leaves_02_diffuse_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/forest_leaves_02/forest_leaves_02_nor_gl_1k.jpg",
        "forest_leaves_02",
    ),
    (
        "bark_sal",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/bark_brown_02/bark_brown_02_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/bark_brown_02/bark_brown_02_nor_gl_1k.jpg",
        "bark_brown_02",
    ),
    (
        "mossy_rock",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/mossy_rock/mossy_rock_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/mossy_rock/mossy_rock_nor_gl_1k.jpg",
        "mossy_rock",
    ),
    (
        "river_sand",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/aerial_sand/aerial_sand_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/aerial_sand/aerial_sand_nor_gl_1k.jpg",
        "aerial_sand",
    ),
    (
        "ganges_pebbles",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/ganges_river_pebbles/ganges_river_pebbles_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/ganges_river_pebbles/ganges_river_pebbles_nor_gl_1k.jpg",
        "ganges_river_pebbles",
    ),
    (
        "cracked_arid_earth",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/cracked_red_ground/cracked_red_ground_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/cracked_red_ground/cracked_red_ground_nor_gl_1k.jpg",
        "cracked_red_ground",
    ),
    (
        "cliff_quartzite",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/cliff_side/cliff_side_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/cliff_side/cliff_side_nor_gl_1k.jpg",
        "cliff_side",
    ),
    (
        "clay_plaster",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/clay_plaster/clay_plaster_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/clay_plaster/clay_plaster_nor_gl_1k.jpg",
        "clay_plaster",
    ),
    (
        "ancient_brick",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/castle_brick_02_red/castle_brick_02_red_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/castle_brick_02_red/castle_brick_02_red_nor_gl_1k.jpg",
        "castle_brick_02_red",
    ),
    (
        "thatch_reed",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/reed_roof_04/reed_roof_04_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/reed_roof_04/reed_roof_04_nor_gl_1k.jpg",
        "reed_roof_04",
    ),
    (
        "terracotta_tile",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/clay_roof_tiles_02/clay_roof_tiles_02_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/clay_roof_tiles_02/clay_roof_tiles_02_nor_gl_1k.jpg",
        "clay_roof_tiles_02",
    ),
    (
        "teak_timber",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/rough_wood/rough_wood_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/rough_wood/rough_wood_nor_gl_1k.jpg",
        "rough_wood",
    ),
]


def fetch_and_save(url: str, dest: Path, quality: int) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    raw = urllib.request.urlopen(req, timeout=30).read()
    img = Image.open(BytesIO(raw)).convert("RGB")
    if img.size != (SIZE, SIZE):
        img = img.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    img.save(dest, format="WEBP", quality=quality, method=6)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Download and encode 13 CC0 Poly Haven WebP albedo + normal texture pairs."
    )
    parser.add_argument(
        "-r", "--run",
        action="store_true",
        help="Download and write 512x512 WebP textures into assets/textures/.",
    )
    args = parser.parse_args()
    if not args.run:
        parser.print_help()
        return 0

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    license_lines = [
        "All PBR textures in this directory are derived from Poly Haven CC0 1.0 (Public Domain) assets:",
    ]
    for name, diff_url, nor_url, ph_slug in ASSETS:
        a_path = OUT_DIR / f"{name}.webp"
        n_path = OUT_DIR / f"{name}_n.webp"
        fetch_and_save(diff_url, a_path, quality=86)
        fetch_and_save(nor_url, n_path, quality=88)
        print(f"SAVED {a_path.name} ({a_path.stat().st_size:,} B)  +  {n_path.name} ({n_path.stat().st_size:,} B)")
        license_lines.append(f"- {name}(.webp/_n.webp): {ph_slug} (https://polyhaven.com/a/{ph_slug})")

    license_path = OUT_DIR / "license_cc0.txt"
    license_path.write_text("\n".join(license_lines) + "\n", encoding="utf-8")
    print(f"Done. Wrote {len(ASSETS) * 2} CC0 Poly Haven WebP textures + {license_path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
