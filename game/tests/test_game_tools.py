"""Unit and integration tests for game/tools/, data assets, and avatar_pipeline."""

from __future__ import annotations

import functools
import hashlib
import http.server
import json
import subprocess
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pytest

GAME_DIR = Path(__file__).resolve().parent.parent
TOOLS_DIR = GAME_DIR / "tools"
DB_PATH = GAME_DIR.parent / "databases" / "buddha_map.db"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import dev_server
import export_walk_path_terrain as exporter
from avatar_pipeline.math_helpers import pack_top4, rot_x, rot_y, rot_z
from avatar_pipeline.mh_loader import BONE_IDX, BONE_SPEC, map_mh_bone


@pytest.mark.parametrize(
    "script",
    [
        "dev_server.py",
        "gen_textures.py",
        "build_avatars.py",
        "export_walk_path_terrain.py",
        "inspect_views.py",
    ],
)
def test_cli_prints_help_without_run_flag(script: str) -> None:
    res = subprocess.run(
        [sys.executable, str(TOOLS_DIR / script)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0
    assert "usage:" in (res.stdout + res.stderr).lower()


def test_dev_server_get_and_save_poses(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = tmp_path / "poses.json"
    monkeypatch.setattr(dev_server, "POSES_PATH", target)

    handler = functools.partial(dev_server.GameDevHandler, directory=str(GAME_DIR))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        # GET static file returns 200 with Cache-Control: no-store
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/index.html", timeout=5) as resp:
            assert resp.status == 200
            assert resp.headers.get("Cache-Control") == "no-store"

        # Unknown POST -> 404
        req_404 = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/unknown",
            data=b"{}",
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as exc_404:
            urllib.request.urlopen(req_404, timeout=5)
        assert exc_404.value.code == 404

        # Invalid JSON -> 400
        req_bad = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/save_poses",
            data=b"{not-json",
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as exc_bad:
            urllib.request.urlopen(req_bad, timeout=5)
        assert exc_bad.value.code == 400

        # Missing 'poses' key -> 400
        req_missing = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/save_poses",
            data=json.dumps({"version": 1}).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with pytest.raises(urllib.error.HTTPError) as exc_missing:
            urllib.request.urlopen(req_missing, timeout=5)
        assert exc_missing.value.code == 400

        # Valid payload -> 200 and written to disk
        payload = {"version": 1, "poses": {"stand": {"label": "Stand", "bones": {}}}}
        req_ok = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/save_poses",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req_ok, timeout=5) as resp:
            assert resp.status == 200
            body = json.loads(resp.read().decode("utf-8"))
            assert body["ok"] is True
        assert json.loads(target.read_text(encoding="utf-8")) == payload
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_terrain_archetypes_config_integrity() -> None:
    required_keys = {
        "id",
        "label",
        "textures",
        "palette",
        "atmosphere",
        "relief",
        "water",
        "speciesWeights",
        "understory",
        "geology",
        "fauna",
    }
    assert len(exporter.TERRAIN_ARCHETYPES) == 8
    for arch_id, arch in exporter.TERRAIN_ARCHETYPES.items():
        assert arch["id"] == arch_id
        assert required_keys.issubset(arch.keys())

    assert set(exporter.FLAGSHIP_BIOME_STOPS.keys()) == set(exporter.TERRAIN_ARCHETYPES.keys())
    assert len(exporter.PLACE_ARCHETYPES) == 45
    for slug, arch_id in exporter.PLACE_ARCHETYPES.items():
        assert slug
        assert arch_id in exporter.TERRAIN_ARCHETYPES

    valid_tiers = {"mahanagara", "nigama", "gama", "sacred_grove", "wilderness"}
    assert set(exporter.PLACE_SETTLEMENTS.keys()) == set(exporter.PLACE_ARCHETYPES.keys())
    for slug, info in exporter.PLACE_SETTLEMENTS.items():
        assert info["tier"] in valid_tiers, f"{slug} has invalid tier {info['tier']}"
        assert isinstance(info["arama"], bool), f"{slug} arama must be bool"


def test_all_cc0_texture_pairs_present() -> None:
    tex_dir = GAME_DIR / "assets" / "textures"
    expected_names = [
        "ochre_earth",
        "meadow_duff",
        "bark_sal",
        "mossy_rock",
        "river_sand",
        "ganges_pebbles",
        "cracked_arid_earth",
        "cliff_quartzite",
        "clay_plaster",
        "ancient_brick",
        "thatch_reed",
        "terracotta_tile",
        "teak_timber",
    ]
    for name in expected_names:
        assert (tex_dir / f"{name}.webp").exists(), f"missing {name}.webp"
        assert (tex_dir / f"{name}_n.webp").exists(), f"missing {name}_n.webp"


@pytest.mark.skipif(not DB_PATH.exists(), reason="databases/buddha_map.db not present")
def test_export_walk_path_terrain_to_tmp(tmp_path: Path) -> None:
    out_js = tmp_path / "walk_path_recipes.js"
    exporter.export_recipes(DB_PATH, out_js)
    text = out_js.read_text(encoding="utf-8")
    assert "export const TERRAIN_ARCHETYPES" in text
    assert "export const WALK_PATH_LOCATIONS" in text
    assert "const _RAW_STOPS" in text
    assert "export const WALK_PATH_STOPS" in text


def test_poses_json_schema() -> None:
    poses_path = GAME_DIR / "assets" / "data" / "poses.json"
    doc = json.loads(poses_path.read_text(encoding="utf-8"))
    expected = {
        "stand",
        "alms",
        "anjali",
        "sit_chair",
        "sit_meditate",
        "sit_rest",
        "kneel_bow",
        "lie_back",
        "lie_side",
    }
    assert set(doc["poses"].keys()) == expected
    for pid, pdata in doc["poses"].items():
        for bname, rot in pdata.get("bones", {}).items():
            assert bname in BONE_IDX, f"{pid} references unknown bone {bname}"
            assert isinstance(rot, list) and len(rot) == 3
    assert doc["poses"]["alms"]["bowl"]["visible"] is True


def test_avatars_manifest_matches_binaries() -> None:
    models_dir = GAME_DIR / "assets" / "models"
    manifest = json.loads((models_dir / "avatars.json").read_text(encoding="utf-8"))
    assert set(manifest["roles"].keys()) == {"bhikkhu", "bhikkhuni"}
    for role, meta in manifest["roles"].items():
        assert len(meta["bones"]) == 25, f"{role} expected 25 bones"
        bin_bytes = (models_dir / meta["bin"]).read_bytes()
        assert len(bin_bytes) == meta["byteLength"]
        assert hashlib.sha256(bin_bytes).hexdigest()[:12] == meta["sha256"]


def test_avatar_pipeline_pure_helpers() -> None:
    names = [n for n, _ in BONE_SPEC]
    assert len(names) == 25
    assert len(set(names)) == 25
    for name, parent in BONE_SPEC:
        assert parent is None or parent in BONE_IDX, f"{name} has invalid parent {parent}"

    assert map_mh_bone("root") == "pelvis"
    assert map_mh_bone("spine03") == "spine"
    assert map_mh_bone("upperarm01.L") == "upper_arm_L"
    assert map_mh_bone("lowerleg02.R") == "shin_R"
    assert map_mh_bone("finger3-1.L") == "hand_L"

    for fn in (rot_x, rot_y, rot_z):
        R = fn(0.73)
        assert np.allclose(R.T @ R, np.eye(3), atol=1e-6)
        assert np.isclose(np.linalg.det(R), 1.0, atol=1e-6)

    W = np.array([[0.5, 0.3, 0.2, 0.1, 0.05], [0.0, 0.0, 0.0, 0.0, 0.0]], dtype=np.float32)
    si, sw = pack_top4(W)
    assert si.shape == (2, 4)
    assert sw.shape == (2, 4)
    assert np.allclose(sw.sum(axis=1), 1.0, atol=1e-6)
    assert si[1, 0] == 0 and sw[1, 0] == 1.0
