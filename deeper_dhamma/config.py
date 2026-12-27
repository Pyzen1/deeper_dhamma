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

ARCHIVE_DIR = Path(os.environ.get("DEEPER_DHAMMA_ARCHIVE_DIR", r"C:\bswa\podcast\deeperdhamma"))
BSWA_PODCAST_ARCHIVE_DIR = Path(os.environ.get("BSWA_PODCAST_ARCHIVE_DIR", r"C:\bswa\podcast\bswa"))
SITE_DATA_ARCHIVE_DIR = Path(os.environ.get("DEEPER_DHAMMA_SITE_DATA_ARCHIVE_DIR", r"C:\bswa\site_data"))
SITE_DATA_SNAPSHOT_RETENTION = 5

# Canonical set of supported audio extensions across archiving, discovery, and ASR
SUPPORTED_AUDIO_EXTENSIONS = frozenset({".mp3", ".m4a", ".aac", ".mp4", ".m4b", ".opus", ".wav"})
DATABASES_DIR = PROJECT_ROOT / "databases"
DIST_DIR = PROJECT_ROOT / "dist"
DIST_SITES_DIR = PROJECT_ROOT / "dist_sites"
DIST_OFFLINE_DIR = PROJECT_ROOT / "dist_offline"
OFFLINE_LAUNCHER_DIR = PROJECT_ROOT / "launcher"
OFFLINE_VERSION_FILE = PACKAGE_ROOT / "offline_version.json"
OFFLINE_RELEASE_REPO = "Pyzen1/deeper_dhamma"
OFFLINE_RELEASE_LATEST_URL = f"https://github.com/{OFFLINE_RELEASE_REPO}/releases/latest"
OFFLINE_RELEASE_DOWNLOAD_URL = OFFLINE_RELEASE_LATEST_URL
LOGS_DIR = PROJECT_ROOT / "logs"
CATALOG_PATH = ARCHIVE_DIR / "catalog.json"
ARCHIVE_LOG_PATH = ARCHIVE_DIR / "archive.log"
DEFAULT_SYNC_LOG = ARCHIVE_DIR / "logs" / "sync.log"

DEFAULT_FEED = "deeperdhamma"
DEFAULT_PODBEAN_BASE_URL = "https://deeperdhamma.podbean.com"


def _build_feed_config(
    slug: str,
    url_code: str,
    name: str,
    base_url: str,
    archive_dir: Path,
    auto_index_db: bool,
) -> dict[str, object]:
    """Builds a uniform per-feed configuration rooted inside `archive_dir`."""
    return {
        "slug": slug,
        "url_code": url_code,
        "name": name,
        "base_url": base_url,
        "archive_dir": archive_dir,
        "catalog_path": archive_dir / "catalog.json",
        "archive_log_path": archive_dir / "archive.log",
        "sync_log_path": archive_dir / "logs" / "sync.log",
        "auto_index_db": auto_index_db,
    }


PODCAST_FEEDS: dict[str, dict[str, object]] = {
    "deeperdhamma": _build_feed_config(
        slug="deeperdhamma",
        url_code="dd",
        name="BSWA Deeper Dhamma",
        base_url=DEFAULT_PODBEAN_BASE_URL,
        archive_dir=ARCHIVE_DIR,
        auto_index_db=True,
    ),
    "bswa_podcast": _build_feed_config(
        slug="bswa_podcast",
        url_code="bp",
        name="BSWA Podcast",
        base_url="https://podcast.bswa.org",
        archive_dir=BSWA_PODCAST_ARCHIVE_DIR,
        auto_index_db=True,
    ),
}


def get_feed_config(feed: str = DEFAULT_FEED) -> dict[str, object]:
    """Returns a shallow copy of the configuration mapping for the given podcast feed slug."""
    key = str(feed or "").strip().lower()
    if key not in PODCAST_FEEDS:
        valid = ", ".join(sorted(PODCAST_FEEDS))
        raise ValueError(f"Unknown podcast feed '{feed}'. Valid choices: {valid}")
    return dict(PODCAST_FEEDS[key])


def get_feed_by_code(code: str) -> dict[str, object]:
    """Resolves a short archive URL code ('dd' or 'bp') to its podcast feed configuration."""
    clean = str(code or "").strip().lower()
    for cfg in PODCAST_FEEDS.values():
        if str(cfg.get("url_code") or "").lower() == clean:
            return dict(cfg)
    valid = ", ".join(sorted(str(cfg["url_code"]) for cfg in PODCAST_FEEDS.values()))
    raise ValueError(f"Unknown archive code '{code}'. Valid choices: {valid}")


SITE_CONFIGS: dict[str, dict[str, object]] = {
    "dd": {
        "code": "dd",
        "feed_slug": "deeperdhamma",
        "title": "Deeper Dhamma",
        "short_name": "Deeper Dhamma",
        "subtitle": "Unofficial BSWA Audio Archive",
        "domain": "dd.deeperdhamma.com",
        "canonical_url": "https://dd.deeperdhamma.com/",
        "portal_url": "https://deeperdhamma.com/",
        "podbean_base_url": DEFAULT_PODBEAN_BASE_URL,
        "accent": "saffron",
        "theme_color": "#0b1120",
        "export_prefix": "deeper_dhamma",
        "home_desc": "Explore 30+ years of BSWA Deeper Dhamma podcast talks with word-synced transcripts and canonical Pali references.",
        "search_desc": "Search teachings, suttas, and transcripts across this unofficial study archive of the BSWA Deeper Dhamma podcast.",
        "card_desc": "Retreats, sutta courses, and deep monastic teachings from the BSWA Deeper Dhamma podcast.",
        "dist_dir": DIST_SITES_DIR / "dd",
        "default_remote": "dd-pages",
        "default_branch": "gh-pages",
    },
    "bp": {
        "code": "bp",
        "feed_slug": "bswa_podcast",
        "title": "BSWA Podcast",
        "short_name": "BSWA Podcast",
        "subtitle": "Unofficial BSWA Audio Archive",
        "domain": "bp.deeperdhamma.com",
        "canonical_url": "https://bp.deeperdhamma.com/",
        "portal_url": "https://deeperdhamma.com/",
        "podbean_base_url": "https://podcast.bswa.org",
        "accent": "sage",
        "theme_color": "#0b1120",
        "export_prefix": "bswa_podcast",
        "home_desc": "Explore BSWA Podcast talks, guided meditations, and Q&A sessions with word-synced transcripts and canonical Pali references.",
        "search_desc": "Search teachings, guided meditations, and Q&As across this unofficial study archive of the BSWA Podcast.",
        "card_desc": "Friday night Dhamma talks, guided meditations, and Q&As from the main BSWA Podcast.",
        "dist_dir": DIST_SITES_DIR / "bp",
        "default_remote": "bp-pages",
        "default_branch": "gh-pages",
    },
    "map": {
        "code": "map",
        "title": "Ancient India Map",
        "short_name": "Buddha's Path",
        "subtitle": "Interactive Timeline & Geography of the Buddha",
        "domain": "map.deeperdhamma.com",
        "canonical_url": "https://map.deeperdhamma.com/",
        "portal_url": "https://deeperdhamma.com/",
        "accent": "indigo",
        "theme_color": "#0b1120",
        "dist_dir": DIST_SITES_DIR / "map",
        "default_remote": "map-pages",
        "default_branch": "gh-pages",
    },
    "portal": {
        "code": "portal",
        "title": "Deeper Dhamma",
        "short_name": "Deeper Dhamma",
        "subtitle": "Unofficial BSWA Audio Archives",
        "domain": "deeperdhamma.com",
        "canonical_url": "https://deeperdhamma.com/",
        "dist_dir": DIST_SITES_DIR / "portal",
        "default_remote": "portal-pages",
        "default_branch": "gh-pages",
    },
}


def get_site_config(site: str = "dd") -> dict[str, object]:
    """Returns a shallow copy of the static site configuration for 'dd', 'bp', 'map', or 'portal'."""
    key = str(site or "").strip().lower()
    if key not in SITE_CONFIGS:
        valid = ", ".join(sorted(SITE_CONFIGS))
        raise ValueError(f"Unknown static site '{site}'. Valid choices: {valid}")
    return dict(SITE_CONFIGS[key])

BUDDHA_MAP_DB_PATH = DATABASES_DIR / "buddha_map.db"
MAP_UI_SRC_DIR = PROJECT_ROOT / "map"
BUDDHISM_MAP_DIR = Path(os.environ.get("DEEPER_DHAMMA_MAP_SOURCE_DIR", r"C:\buddhism\map"))
SOUTH_ASIA_LANDMASS_PATH = Path(
    os.environ.get("DEEPER_DHAMMA_LANDMASS_PATH", r"C:\buddhism\sources\south_asia_landmass.geojson")
)
WORLD_LANDMASS_PATH = Path(
    os.environ.get("DEEPER_DHAMMA_WORLD_LANDMASS_PATH", r"C:\buddhism\sources\world_landmass_110m.geojson")
)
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

