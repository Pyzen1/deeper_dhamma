"""Shared pytest fixtures and production-mutation safety guards."""

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from deeper_dhamma.config import DIST_DIR, DPD_DB_PATH
from deeper_dhamma.dpd_guard import DpdValidVocabularyGuard
from deeper_dhamma.formula_matcher import MonasticNameCorrector, PaliFormulaMatcher
from deeper_dhamma.lexicon import BuddhismLexiconDatabase
from deeper_dhamma.postprocess import TranscriptPostProcessor


@pytest.fixture(autouse=True)
def forbid_production_dist_mutation(request, monkeypatch):
    """Fail fast if a non-browser unit test tries to overwrite production `dist/`."""
    if request.node.get_closest_marker("browser") is not None:
        return

    import deeper_dhamma.export_web as ew

    prod_dist = DIST_DIR.resolve()
    real_export = ew.export_static_site
    real_compile = ew.compile_sharded_static_databases

    def _is_prod_dist(target) -> bool:
        if target is None:
            return True
        try:
            return Path(target).resolve() == prod_dist
        except Exception:
            return False

    def _guarded_export(output_dir=ew.DIST_DIR, *args, **kwargs):
        if _is_prod_dist(output_dir):
            raise AssertionError(
                "Unit tests must never write to production dist/; pass tmp_path or mock export_static_site."
            )
        return real_export(output_dir, *args, **kwargs)

    def _guarded_compile(output_dir, *args, **kwargs):
        if _is_prod_dist(output_dir):
            raise AssertionError(
                "Unit tests must never compile shards into production dist/; pass tmp_path."
            )
        return real_compile(output_dir, *args, **kwargs)

    monkeypatch.setattr(ew, "export_static_site", _guarded_export)
    monkeypatch.setattr(ew, "compile_sharded_static_databases", _guarded_compile)


@pytest.fixture(scope="session")
def lexicon_db() -> BuddhismLexiconDatabase:
    return BuddhismLexiconDatabase()


@pytest.fixture(scope="session")
def postprocessor() -> TranscriptPostProcessor:
    return TranscriptPostProcessor()


@pytest.fixture(scope="session")
def monastic_name_corrector() -> MonasticNameCorrector:
    return MonasticNameCorrector()


@pytest.fixture(scope="session")
def pali_formula_matcher() -> PaliFormulaMatcher:
    return PaliFormulaMatcher()


@pytest.fixture(scope="session")
def dpd_guard() -> DpdValidVocabularyGuard | None:
    if not DPD_DB_PATH.exists():
        return None
    return DpdValidVocabularyGuard(dpd_db_path=DPD_DB_PATH)


@pytest.fixture(scope="session")
def synthetic_vbr_mp3(tmp_path_factory) -> Path:
    """Generates a deterministic 10s stereo VBR MP3 with a real LAME Xing TOC."""
    work_dir = tmp_path_factory.mktemp("vbr_audio")
    wav_path = work_dir / "synthetic_vbr.wav"
    mp3_path = work_dir / "synthetic_vbr.mp3"

    sr = 44100
    rng = np.random.default_rng(42)
    silence = np.zeros((2 * sr, 2), dtype=np.float32)
    noise = rng.normal(0.0, 0.25, size=(8 * sr, 2)).astype(np.float32)
    samples = np.concatenate([silence, np.clip(noise, -0.95, 0.95)], axis=0)
    sf.write(str(wav_path), samples, sr)

    proc = subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(wav_path),
            "-c:a",
            "libmp3lame",
            "-q:a",
            "2",
            str(mp3_path),
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0 or not mp3_path.exists():
        pytest.skip(f"ffmpeg libmp3lame encoder unavailable: {proc.stderr.strip()}")

    header = mp3_path.read_bytes()[:4096]
    if b"Xing" not in header:
        pytest.skip("Generated MP3 did not contain Xing VBR header")

    return mp3_path
