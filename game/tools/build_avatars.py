"""
Artist-topologized MakeHuman CC0 + Continuous Surface-Conformed Monastic Avatar Pipeline.

Downloads and caches official CC0 1.0 Universal MakeHuman core assets into
game/local_assets/mh_cc0_cache/ (with license_cc0.txt), invokes headless Blender 5.2.1 LTS
with the modular tools/avatar_pipeline/ package, and exports compact binary THREE.SkinnedMesh
assets into game/assets/models/.

Usage:
  python tools/build_avatars.py --run
  python tools/build_avatars.py --run --blender-exe "C:\\path\\to\\blender.exe"
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
GAME_DIR = TOOLS_DIR.parent
CACHE_DIR = GAME_DIR / "local_assets" / "mh_cc0_cache"
OUT_DIR = GAME_DIR / "assets" / "models"
DEFAULT_BLENDER_EXE = Path(
    os.environ.get("BLENDER_EXE", r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe")
)

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))


def run_host_cli() -> int:
    if "--blender-worker" in sys.argv:
        from avatar_pipeline.ao_export import run_blender_worker

        return run_blender_worker(CACHE_DIR, OUT_DIR)

    from avatar_pipeline.mh_loader import LICENSE_TEXT, ensure_makehuman_cc0_cache

    parser = argparse.ArgumentParser(
        description="Build MakeHuman CC0 + continuous cloth-draped SkinnedMesh avatars via Blender 5.2."
    )
    parser.add_argument(
        "-r",
        "--run",
        action="store_true",
        help="Download CC0 cache (if missing) and export game/assets/models/{avatars.json,bhikkhu.bin,bhikkhuni.bin}.",
    )
    parser.add_argument(
        "--blender-exe",
        type=Path,
        default=DEFAULT_BLENDER_EXE,
        help="Path to Blender executable (env: BLENDER_EXE).",
    )
    args = parser.parse_args()
    if not args.run:
        parser.print_help()
        return 0

    blender_exe = args.blender_exe
    if not blender_exe.exists():
        print(f"ERROR: Blender executable not found at {blender_exe}")
        return 2

    ensure_makehuman_cc0_cache(CACHE_DIR)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "license_cc0.txt").write_text(LICENSE_TEXT, encoding="utf-8")

    cmd = [
        str(blender_exe),
        "--background",
        "--factory-startup",
        "--python",
        str(Path(__file__).resolve()),
        "--",
        "--blender-worker",
    ]
    print(f"Running Blender 5.2 avatar pipeline -> {OUT_DIR}")
    res = subprocess.run(cmd, cwd=str(GAME_DIR))
    if res.returncode != 0:
        print(f"ERROR: Blender worker exited with code {res.returncode}")
    return res.returncode


if __name__ == "__main__":
    raise SystemExit(run_host_cli())
