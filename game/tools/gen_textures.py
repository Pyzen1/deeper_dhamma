"""
Downloads 4 verified official Poly Haven CC0 1K albedo + OpenGL normal map pairs
and saves crisp Lanczos-resized 512x512 WebP textures into game/assets/textures/:

  - ochre_earth.webp / ochre_earth_n.webp   <- forest_ground_04 (CC0)
  - meadow_duff.webp / meadow_duff_n.webp   <- forest_leaves_02 (CC0)
  - bark_sal.webp / bark_sal_n.webp         <- bark_brown_02 (CC0)
  - mossy_rock.webp / mossy_rock_n.webp     <- mossy_rock (CC0)
"""

from io import BytesIO
from pathlib import Path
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
    ),
    (
        "meadow_duff",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/forest_leaves_02/forest_leaves_02_diffuse_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/forest_leaves_02/forest_leaves_02_nor_gl_1k.jpg",
    ),
    (
        "bark_sal",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/bark_brown_02/bark_brown_02_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/bark_brown_02/bark_brown_02_nor_gl_1k.jpg",
    ),
    (
        "mossy_rock",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/mossy_rock/mossy_rock_diff_1k.jpg",
        "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/mossy_rock/mossy_rock_nor_gl_1k.jpg",
    ),
]


def fetch_and_save(url: str, dest: Path, quality: int) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    raw = urllib.request.urlopen(req, timeout=30).read()
    img = Image.open(BytesIO(raw)).convert("RGB")
    if img.size != (SIZE, SIZE):
        img = img.resize((SIZE, SIZE), Image.Resampling.LANCZOS)
    img.save(dest, format="WEBP", quality=quality, method=6)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, diff_url, nor_url in ASSETS:
        a_path = OUT_DIR / f"{name}.webp"
        n_path = OUT_DIR / f"{name}_n.webp"
        fetch_and_save(diff_url, a_path, quality=86)
        fetch_and_save(nor_url, n_path, quality=88)
        print(f"SAVED {a_path.name} ({a_path.stat().st_size:,} B)  +  {n_path.name} ({n_path.stat().st_size:,} B)")

    license_path = OUT_DIR / "license_cc0.txt"
    license_path.write_text(
        "All PBR textures in this directory are derived from Poly Haven CC0 1.0 (Public Domain) assets:\n"
        "- ochre_earth(.webp/_n.webp): forest_ground_04 (https://polyhaven.com/a/forest_ground_04)\n"
        "- meadow_duff(.webp/_n.webp): forest_leaves_02 (https://polyhaven.com/a/forest_leaves_02)\n"
        "- bark_sal(.webp/_n.webp): bark_brown_02 (https://polyhaven.com/a/bark_brown_02)\n"
        "- mossy_rock(.webp/_n.webp): mossy_rock (https://polyhaven.com/a/mossy_rock)\n",
        encoding="utf-8",
    )
    print(f"Done. Wrote 8 CC0 Poly Haven WebP textures + {license_path.name}")


if __name__ == "__main__":
    main()
