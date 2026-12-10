"""
Global Configuration & Environment Setup for Deeper Dhamma.

Configures model cache environment variables, canonical project paths, and
Windows dynamic DLL loading for NVIDIA CUDA 12, cuBLAS, and cuDNN.
"""

import os
import sys
from pathlib import Path

# 0. Windows Console UTF-8 Reconfiguration (prevents charmap UnicodeEncodeError)
if sys.platform == "win32":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# 1. AI Model Cache Environment Configuration
if sys.platform == "win32" and Path(r"C:\ai-models").exists():
    os.environ.setdefault("HF_HOME", r"C:\ai-models\cache\huggingface")
    os.environ.setdefault("OLLAMA_MODELS", r"C:\ai-models\cache\ollama")
    os.environ.setdefault("TORCH_HOME", r"C:\ai-models\cache\torch")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

# 2. Configure Windows DLL search paths for CTranslate2 / faster-whisper (CUDA 12 cuBLAS & cuDNN)
if sys.platform == "win32":
    py_lib = Path(sys.prefix) / "Lib" / "site-packages"
    for sub in [
        py_lib / "nvidia" / "cublas" / "bin",
        py_lib / "nvidia" / "cuda_nvrtc" / "bin",
        py_lib / "torch" / "lib",
    ]:
        if sub.exists():
            try:
                os.add_dll_directory(str(sub))
            except Exception:
                pass
            os.environ["PATH"] = str(sub) + ";" + os.environ.get("PATH", "")

# 3. Canonical Project Paths
PACKAGE_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = PACKAGE_ROOT.parent

ARCHIVE_DIR = Path(os.environ.get("DEEPER_DHAMMA_ARCHIVE_DIR", r"C:\bswa\archive\deeperdhamma"))

# Canonical set of supported audio extensions across archiving, discovery, and ASR
SUPPORTED_AUDIO_EXTENSIONS = frozenset({".mp3", ".m4a", ".aac", ".mp4", ".m4b", ".opus", ".wav"})
DATABASES_DIR = PROJECT_ROOT / "databases"
DIST_DIR = PROJECT_ROOT / "dist"
LOGS_DIR = PROJECT_ROOT / "logs"
CATALOG_PATH = PROJECT_ROOT / "catalog.json"
ARCHIVE_LOG_PATH = PROJECT_ROOT / "archive.log"
DEFAULT_SYNC_LOG = LOGS_DIR / "sync.log"

BUDDHISM_LEXICON_DB_PATH = DATABASES_DIR / "buddhism_lexicon.db"
LEXICON_DB_PATH = BUDDHISM_LEXICON_DB_PATH
DPD_DB_PATH = DATABASES_DIR / "sources" / "dpd.db"
AUTHORITATIVE_EBT_COMPOUNDS_DB_PATH = DATABASES_DIR / "authoritative_ebt_compounds.db"
VOICEPRINTS_DB_PATH = DATABASES_DIR / "voiceprints.db"
TRANSCRIPTS_DB_PATH = DATABASES_DIR / "dhamma_transcripts.db"
PIPELINE_DB_PATH = DATABASES_DIR / "pipeline_state.db"

# 4. Web UI & Server Configuration
# Port 34266 spells 'DHAMM' on phone keypads and is an unassigned, low-collision port in the IANA registered range.
DEFAULT_WEB_HOST = os.environ.get("DEEPER_DHAMMA_HOST", "127.0.0.1")
DEFAULT_WEB_PORT = int(os.environ.get("DEEPER_DHAMMA_PORT", "34266"))

