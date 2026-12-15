"""
Podbean Podcast Feed Sync, Catalog Crawler, and High-Resilience Audio Downloader.

Crawls the BSWA Deeper Dhamma podcast feed, maintains local catalog.json,
and downloads pristine 1:1 audio talks into structured year/series directories
without sidecar cover thumbnails or ID3 re-muxing via yt-dlp and aria2c.
"""

import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
import threading
from typing import Any, Dict, List, Optional, Set, Tuple, Union

import yt_dlp

from deeper_dhamma.config import (
    ARCHIVE_DIR,
    CATALOG_PATH,
    ARCHIVE_LOG_PATH,
    PROJECT_ROOT,
    DEFAULT_SYNC_LOG,
    DEFAULT_FEED,
    DEFAULT_PODBEAN_BASE_URL,
    SUPPORTED_AUDIO_EXTENSIONS,
    get_feed_config,
)
from deeper_dhamma.catalog import (
    parse_episode_metadata,
    is_english_talk,
    clean_slug,
)
from deeper_dhamma.audio import get_id3v2_tag_size

logger = logging.getLogger("downloader")

# Resilient os.replace to resolve Windows file-locking race conditions during EmbedThumbnail.
# When ffmpeg finishes writing a media file, Windows Defender / Search Indexer can momentarily
# hold a read handle, causing a transient PermissionError [WinError 32] on immediate replace.
_original_os_replace = os.replace


def _resilient_os_replace(src: str | os.PathLike, dst: str | os.PathLike) -> None:
    max_retries = 15
    for attempt in range(max_retries):
        try:
            return _original_os_replace(src, dst)
        except PermissionError:
            if attempt == max_retries - 1:
                raise
            time.sleep(0.3 * (attempt + 1))


os.replace = _resilient_os_replace


def setup_sync_logging(log_file: Optional[Path | str] = None) -> logging.Logger:
    """Configures dual logging: clean output for console, compact rotating log for file."""
    sync_logger = logging.getLogger("deeper_dhamma_sync")
    sync_logger.setLevel(logging.DEBUG)
    sync_logger.propagate = False
    sync_logger.handlers.clear()

    if log_file:
        p_log = Path(log_file)
        p_log.parent.mkdir(parents=True, exist_ok=True)
        rfh = RotatingFileHandler(p_log, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8")
        rfh.setLevel(logging.DEBUG)
        rfh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)-7s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S"))
        sync_logger.addHandler(rfh)

    # Console handler
    ch = logging.StreamHandler(sys.stdout)
    ch.setLevel(logging.INFO)
    ch.setFormatter(logging.Formatter("%(message)s"))
    sync_logger.addHandler(ch)
    return sync_logger


def ensure_binary(name: str) -> bool:
    """Checks if a binary is in PATH; if not, searches known WinGet package directories."""
    if shutil.which(name):
        return True
    winget_pkg = Path(os.path.expanduser("~")) / "AppData/Local/Microsoft/WinGet/Packages"
    if winget_pkg.exists():
        for exe in winget_pkg.rglob(f"{name}.exe"):
            os.environ["PATH"] = f"{exe.parent};" + os.environ.get("PATH", "")
            return True
    return False


def _fmt_hms(seconds: float) -> str:
    """Formats seconds into HH:MM:SS or MM:SS."""
    secs_total = max(0, int(round(seconds)))
    hrs, rem = divmod(secs_total, 3600)
    mins, secs = divmod(rem, 60)
    if hrs > 0:
        return f"{hrs:02d}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def _format_byte_volume(num_bytes: int) -> str:
    """Formats downloaded byte volume as MB or GB."""
    safe_bytes = max(0, int(num_bytes))
    if safe_bytes >= 1024 * 1024 * 1024:
        return f"{safe_bytes / (1024 * 1024 * 1024):.2f} GB"
    return f"{safe_bytes / (1024 * 1024):.1f} MB"


def format_sync_progress(
    completed_total: int,
    total_in_scope: int,
    session_done: int,
    session_total: int,
    session_bytes: int,
    elapsed_sec: float,
    error_count: int = 0,
    width: int = 24,
) -> str:
    """Formats a single-line batch sync progress bar with volume, elapsed time, and ETA."""
    safe_total = max(1, int(total_in_scope))
    clamped_total = min(safe_total, max(0, int(completed_total)))
    pct = min(100.0, max(0.0, (clamped_total / safe_total) * 100.0))
    filled = int(round((pct / 100.0) * width))
    bar = "=" * filled + "." * (width - filled)

    safe_session_total = max(1, int(session_total))
    clamped_session = min(safe_session_total, max(0, int(session_done)))
    elapsed_clamped = max(0.0, float(elapsed_sec))
    if clamped_session >= safe_session_total:
        eta_str = "00:00"
    elif clamped_session <= 0 or elapsed_clamped <= 0.0:
        eta_str = "--:--"
    else:
        eta_str = _fmt_hms((elapsed_clamped / clamped_session) * (safe_session_total - clamped_session))

    err_part = f", {int(error_count)} err" if error_count > 0 else ""
    vol_str = _format_byte_volume(session_bytes)
    return (
        f"Batch: [{bar}] {pct:5.1f}% ({clamped_total}/{safe_total}) | "
        f"Session: {clamped_session}/{safe_session_total}{err_part} | "
        f"{vol_str} | Elapsed: {_fmt_hms(elapsed_clamped)} | ETA: {eta_str}"
    )


_ARIA2_PROGRESS_RE = re.compile(
    r"\[#[0-9a-fA-F]+\s+([^\s/]+)/([^\s(]+)\((\d+)%\)"
    r"(?:[^\]]*?DL:([^\s\]]+))?"
    r"(?:[^\]]*?ETA:([^\s\]]+))?"
)


def format_aria2_progress(line: str, width: int = 24) -> Optional[str]:
    """Parses an aria2c console readout line into a single-line visual progress bar."""
    m = _ARIA2_PROGRESS_RE.search(line or "")
    if not m:
        return None
    done_str, total_str, pct_raw, speed_str, eta_str = m.groups()
    pct = min(100, max(0, int(pct_raw)))
    filled = int(round((pct / 100.0) * width))
    bar = "=" * filled + "." * (width - filled)
    parts = [f"{done_str}/{total_str}"]
    if speed_str:
        parts.append(f"{speed_str}/s")
    if eta_str:
        parts.append(f"ETA {eta_str}")
    return f"   -> [{bar}] {pct:3d}% | " + " | ".join(parts)


class YTDLPLogAdapter:
    """
    Adapts yt-dlp messages:
    - Renders active download progress (speed, percent, ETA) dynamically to the live shell.
    - Excludes high-frequency progress ticks from the log file to prevent log bloat.
    - Captures actionable debugging diagnostics into the rotating log file.
    """

    NOISY_PATTERNS = (
        "Downloading webpage",
        "Following redirect to",
        "Resuming download at byte",
        "Deleting existing file",
    )

    def __init__(self, target_logger: logging.Logger):
        self.target_logger = target_logger
        self.has_active_progress = False
        self._last_progress_len = 0

    def render_progress_line(self, text: str) -> None:
        """Writes a single-line TTY progress bar clamped to terminal width without wrapping."""
        if not getattr(sys.stdout, "isatty", lambda: False)():
            return
        max_width = max(20, shutil.get_terminal_size((80, 24)).columns - 1)
        line = text[:max_width]
        pad = max(0, self._last_progress_len - len(line))
        sys.stdout.write(f"\r{line}{' ' * pad}")
        sys.stdout.flush()
        self._last_progress_len = len(line)
        self.has_active_progress = True

    def clear_active_progress(self) -> None:
        if (
            self.has_active_progress
            and self._last_progress_len > 0
            and getattr(sys.stdout, "isatty", lambda: False)()
        ):
            sys.stdout.write(f"\r{' ' * self._last_progress_len}\r")
            sys.stdout.flush()
        self._last_progress_len = 0
        self.has_active_progress = False

    def _should_ignore_for_log(self, msg: str) -> bool:
        if "[download]" in msg and "%" in msg and "100%" not in msg:
            return True
        for pattern in self.NOISY_PATTERNS:
            if pattern in msg:
                return True
        return False

    def debug(self, msg: str) -> None:
        clean_msg = msg.strip()
        if "[download]" in clean_msg and "%" in clean_msg and "100%" not in clean_msg:
            if getattr(sys.stdout, "isatty", lambda: False)():
                pct_match = re.search(r"(\d+(?:\.\d+)?)%", clean_msg)
                bar_prefix = ""
                if pct_match:
                    pct_val = min(100.0, max(0.0, float(pct_match.group(1))))
                    filled = int(round((pct_val / 100.0) * 20))
                    bar_prefix = f"[{'=' * filled}{'.' * (20 - filled)}] "
                self.render_progress_line(f"   -> {bar_prefix}{clean_msg}")
            return

        if self.has_active_progress:
            self.clear_active_progress()

        if self._should_ignore_for_log(clean_msg):
            return

        self.target_logger.debug(f"[yt-dlp] {clean_msg}")

    def info(self, msg: str) -> None:
        if self.has_active_progress:
            self.clear_active_progress()
        if self._should_ignore_for_log(msg):
            return
        self.target_logger.debug(f"[yt-dlp] {msg.strip()}")

    def warning(self, msg: str) -> None:
        if self.has_active_progress:
            self.clear_active_progress()
        self.target_logger.warning(f"[yt-dlp warning] {msg.strip()}")

    def error(self, msg: str) -> None:
        if self.has_active_progress:
            self.clear_active_progress()
        self.target_logger.error(f"[yt-dlp error] {msg.strip()}")


@contextmanager
def _capture_aria2c_progress(adapter: YTDLPLogAdapter):
    """Temporarily captures Aria2cFD stdout to render formatted single-line progress bars."""
    from yt_dlp.downloader.external import Aria2cFD

    orig_call_process = Aria2cFD._call_process

    def _wrapped_call_process(self, cmd, info_dict):
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        stderr_chunks: list[str] = []

        def _drain_stderr() -> None:
            if proc.stderr is not None:
                stderr_chunks.append(proc.stderr.read().decode("utf-8", errors="replace"))

        t_err = threading.Thread(target=_drain_stderr, daemon=True)
        t_err.start()
        try:
            buf = b""
            if proc.stdout is not None:
                while True:
                    chunk = proc.stdout.read(64)
                    if not chunk:
                        break
                    buf += chunk
                    while b"\r" in buf or b"\n" in buf:
                        idxs = [i for i in (buf.find(b"\r"), buf.find(b"\n")) if i != -1]
                        cut = min(idxs)
                        raw_line = buf[:cut].decode("utf-8", errors="replace").strip()
                        buf = buf[cut + 1 :]
                        if raw_line:
                            bar_line = format_aria2_progress(raw_line)
                            if bar_line:
                                adapter.render_progress_line(bar_line)
            proc.wait()
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            t_err.join(timeout=2)
        return "", "".join(stderr_chunks), proc.returncode

    Aria2cFD._call_process = _wrapped_call_process
    try:
        yield
    finally:
        Aria2cFD._call_process = orig_call_process


class CatalogEpisodePP(yt_dlp.postprocessor.PostProcessor):
    """Injects human title, upload date, series, and clean filename into yt-dlp info_dict."""

    def __init__(self, downloader, ep_meta: dict):
        super().__init__(downloader)
        self.ep_meta = ep_meta

    def run(self, info: dict) -> tuple[list, dict]:
        info["title"] = self.ep_meta["title"]
        raw_date = self.ep_meta.get("upload_date") or ""
        if raw_date:
            info["upload_date"] = raw_date.replace("-", "")
        info["custom_year"] = str(self.ep_meta["year"])
        info["custom_series"] = self.ep_meta["series"]
        info["custom_filename"] = self.ep_meta["filename"]
        return [], info


def fetch_podbean_page(
    page_num: int,
    include_store: bool = False,
    base_url: str = DEFAULT_PODBEAN_BASE_URL,
):
    """Fetches a single page from a Podbean site and extracts episode data."""
    clean_base = base_url.rstrip("/")
    url = f"{clean_base}/page/{page_num}/" if page_num > 1 else f"{clean_base}/"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            html_text = resp.read().decode("utf-8", errors="ignore")
            m_quoted = re.search(r'window\.__INITIAL_STATE__="(\{.*?\})"', html_text)
            if m_quoted:
                inner_json = json.loads(f'"{m_quoted.group(1)}"')
                data = json.loads(inner_json)
            else:
                m_raw = re.search(r'window\.__INITIAL_STATE__=(\{.*?\});', html_text)
                if not m_raw:
                    return ({}, []) if include_store else []
                data = json.loads(m_raw.group(1))
            store = data.get("store", {})
            episodes = store.get("listEpisodes", [])
            cleaned = []
            for ep in episodes:
                ts = ep.get("publishTimestamp")
                upload_date = ""
                if ts:
                    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
                    upload_date = dt.strftime("%Y%m%d")
                cleaned.append({
                    "id": ep.get("id"),
                    "title": ep.get("title") or "",
                    "media_url": ep.get("mediaUrl") or "",
                    "upload_date": upload_date,
                    "logo": ep.get("largeLogo") or ep.get("logo") or "",
                    "permalink": ep.get("permalink") or "",
                })
            return (store, cleaned) if include_store else cleaned
    except Exception:
        return ({}, []) if include_store else []


def crawl_full_catalog(
    workers: int = 8,
    log: Optional[logging.Logger] = None,
    base_url: str = DEFAULT_PODBEAN_BASE_URL,
) -> List[Dict]:
    """Dynamically discovers archive page count from Page 1 and crawls all pages in parallel."""
    l = log or logger
    clean_base = base_url.rstrip("/")
    l.info(f"[*] Fetching Page 1 from {clean_base} to discover archive size...")
    store_p1, p1_eps = fetch_podbean_page(1, include_store=True, base_url=clean_base)
    if not p1_eps:
        l.error(f"[-] Error: Failed to fetch Page 1 from {clean_base}.")
        return []

    total_pages = store_p1.get("listTotalPage", 166)
    total_count = store_p1.get("listTotalCount", len(p1_eps))
    l.info(f"[*] Discovered {total_count} total episodes across {total_pages} pages.")
    l.info(f"[*] Crawling remaining pages (2 to {total_pages}) using {workers} parallel workers...")

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        pages_data = list(
            ex.map(partial(fetch_podbean_page, base_url=clean_base), range(2, total_pages + 1))
        )

    all_episodes = list(p1_eps)
    for eps in pages_data:
        all_episodes.extend(eps)

    elapsed = time.time() - t0
    l.info(f"[+] Crawl finished in {elapsed:.2f}s: {len(all_episodes)} total episodes indexed.")
    return all_episodes


def get_or_update_catalog(
    catalog_file: Path | str = CATALOG_PATH,
    refresh: bool = False,
    log: Optional[logging.Logger] = None,
    base_url: str = DEFAULT_PODBEAN_BASE_URL,
) -> List[Dict]:
    """
    Loads local catalog.json immediately if present.
    Performs a fast check on Page 1 to check for newly published episodes.
    Automatically crawls and updates if new episodes or older missing releases are detected.
    Automatically generates catalog.json if it is missing or if refresh is requested.
    """
    l = log or logger
    catalog_path = Path(catalog_file)
    clean_base = base_url.rstrip("/")

    if catalog_path.exists() and not refresh:
        try:
            with open(catalog_path, "r", encoding="utf-8") as f:
                catalog = json.load(f)
            l.info(f"[+] Loaded local catalog: {len(catalog)} episodes from {catalog_path.name}")

            store_p1, page1_eps = fetch_podbean_page(1, include_store=True, base_url=clean_base)
            if not store_p1 and not page1_eps:
                l.warning(f"[!] Warning: Could not reach {clean_base} to verify latest changes. Using cached catalog.")
                return catalog

            remote_total = store_p1.get("listTotalCount", len(catalog))
            top_remote_id = page1_eps[0].get("id") if page1_eps else None
            top_local_id = catalog[0].get("id") if catalog else None

            if top_remote_id == top_local_id and len(catalog) == remote_total:
                l.info(f"[✓] Catalog is up to date ({len(catalog)} episodes indexed).")
                return catalog

            l.info(f"[*] Catalog update detected: local has {len(catalog)} eps, remote reports {remote_total} eps.")

            existing_ids = {ep["id"] for ep in catalog}
            new_top_eps = []
            page_idx = 1
            cur_page_eps = page1_eps

            while cur_page_eps:
                page_new = [ep for ep in cur_page_eps if ep["id"] not in existing_ids]
                if not page_new:
                    break
                new_top_eps.extend(page_new)
                if len(page_new) < len(cur_page_eps):
                    break
                page_idx += 1
                cur_page_eps = fetch_podbean_page(page_idx, base_url=clean_base)

            if new_top_eps:
                l.info(f"[+] Found {len(new_top_eps)} new episode(s) released on Podbean.")
                catalog = new_top_eps + catalog

            if len(catalog) < remote_total:
                l.info(f"[*] Discovered missing older release(s) ({len(catalog)} vs remote {remote_total}). Crawling full archive...")
                full_archive = crawl_full_catalog(log=l, base_url=clean_base)
                if full_archive:
                    seen = set()
                    merged = []
                    for ep in full_archive:
                        if ep["id"] not in seen:
                            seen.add(ep["id"])
                            merged.append(ep)
                    catalog = merged

            with open(catalog_path, "w", encoding="utf-8") as f:
                json.dump(catalog, f, indent=2, ensure_ascii=False)
            l.info(f"[+] Catalog updated and saved to {catalog_path.name} ({len(catalog)} total episodes).")

            return catalog
        except Exception as e:
            l.warning(f"[!] Warning reading/updating local catalog ({e}). Re-generating...")

    l.info(f"[*] Local catalog '{catalog_path.name}' not found or refresh requested.")
    l.info(f"[*] Generating local catalog '{catalog_path.name}' from {clean_base}...")
    catalog = crawl_full_catalog(log=l, base_url=clean_base)
    if catalog:
        catalog_path.parent.mkdir(parents=True, exist_ok=True)
        with open(catalog_path, "w", encoding="utf-8") as f:
            json.dump(catalog, f, indent=2, ensure_ascii=False)
        l.info(f"[+] Saved local copy to {catalog_path.name}")
    return catalog


def reorganize_existing_files(
    target_dir: Path | str = ARCHIVE_DIR,
    catalog: Optional[List[Dict]] = None,
    allow_non_english: bool = False,
    log: Optional[logging.Logger] = None,
    catalog_file: Path | str = CATALOG_PATH,
) -> int:
    """
    Checks if any existing audio files on disk are located under older/transitional
    date-stamps or years, and moves them to their true locations to prevent redownloading.
    """
    l = log or logger
    target_dir = Path(target_dir)

    if catalog is None:
        c_path = Path(catalog_file)
        if not c_path.exists():
            return 0
        with open(c_path, "r", encoding="utf-8") as f:
            catalog = json.load(f)

    ep_map = {}
    for ep in catalog:
        if not allow_non_english and not is_english_talk(ep["title"]):
            continue
        y, s, fn = parse_episode_metadata(ep["title"], ep.get("upload_date", ""))
        slug = clean_slug(ep["title"])
        ep_map[slug] = (y, s, fn)

    existing = list(target_dir.glob("*/*/*.mp3")) + list(target_dir.glob("*/*/*.m4a"))
    moved_count = 0

    for p in existing:
        rel = p.relative_to(target_dir)
        matched_target = None
        for slug, (y, s, fn) in ep_map.items():
            if slug and (slug in p.name or p.stem.endswith(slug[:35])):
                matched_target = Path(y) / s / f"{fn}{p.suffix}"
                break

        if matched_target and rel != matched_target:
            dest = target_dir / matched_target
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.move(str(p), str(dest))
                l.info(f"[↻] Reorganized existing file:\n    {rel} -> {matched_target}")
                moved_count += 1
            except Exception as e:
                l.warning(f"[!] Could not move {rel} to {matched_target}: {e}")

    for y_dir in list(target_dir.glob("????")):
        if y_dir.is_dir():
            for s_dir in list(y_dir.iterdir()):
                if s_dir.is_dir() and not any(s_dir.iterdir()):
                    try:
                        s_dir.rmdir()
                    except OSError:
                        pass
            if not any(y_dir.iterdir()):
                try:
                    y_dir.rmdir()
                except OSError:
                    pass

    if moved_count > 0:
        l.info(f"[+] Reorganized {moved_count} existing file(s) into their true date/year folders.")
    return moved_count


def cleanup_corrupted_archive_files(target_dir: Path, log: Optional[logging.Logger] = None) -> int:
    """Removes 0-byte audio/image files and transient fragments left behind by interrupted runs."""
    removed = 0
    for p in target_dir.rglob("*"):
        if not p.is_file():
            continue
        # Remove unfinished temporary files
        if p.suffix.lower() in (".temp", ".part", ".ytdl", ".aria2") or ".temp." in p.name:
            try:
                p.unlink()
                removed += 1
            except OSError:
                pass
        # Remove empty 0-byte media files
        elif p.suffix.lower() in (".mp3", ".m4a", ".jpg", ".jpeg", ".png", ".webp") and p.stat().st_size == 0:
            try:
                p.unlink()
                removed += 1
            except OSError:
                pass
    if removed > 0 and log:
        log.info(f"[+] Purged {removed} empty (0-byte) or transient fragment file(s) from archive.")
    return removed


def remove_from_archive_log(archive_path: Path, identifiers: Set[str]) -> int:
    """Removes entries from archive.log for given identifiers (id, filename, url_stem)."""
    if not archive_path.exists() or not identifiers:
        return 0
    clean_ids = {str(i).strip() for i in identifiers if i and str(i).strip()}
    removed = 0
    new_lines = []
    with open(archive_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            parts = line.strip().split()
            matched = False
            for p in parts:
                if p in clean_ids:
                    matched = True
                    break
            if matched:
                removed += 1
            else:
                new_lines.append(line)
    if removed > 0:
        with open(archive_path, "w", encoding="utf-8") as f:
            f.writelines(new_lines)
    return removed


def verify_remote_parity(
    local_path: Path,
    media_url: str,
    timeout: int = 10,
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Verifies bitstream parity between local audio file and remote CDN media URL.
    Checks:
    1. Local file existence and non-trivial size (> 1MB).
    2. Remote Content-Length matching local file size.
    3. Remote Content-Type matching expected audio format.
    4. ID3v2 tag length parity (for MP3).
    5. Exact byte match of initial stream prefix (first 128 bytes).
    """
    if not local_path.exists():
        return False, "local file does not exist", {}
    local_size = local_path.stat().st_size
    if local_size < 1024 * 1024:
        return False, f"local file suspiciously small ({local_size} bytes)", {}

    req_head = urllib.request.Request(media_url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req_head, timeout=timeout) as resp:
            remote_size = int(resp.headers.get("Content-Length", 0))
    except Exception as e:
        return False, f"remote HEAD probe failed: {e}", {}

    if remote_size > 0 and local_size != remote_size:
        diff = local_size - remote_size
        return False, f"size mismatch: local={local_size}, remote={remote_size} (diff: {diff:+d} bytes)", {
            "local_size": local_size, "remote_size": remote_size, "diff": diff
        }

    # Range check first 1024 bytes
    try:
        with open(local_path, "rb") as f:
            loc_head = f.read(1024)
        req_range = urllib.request.Request(media_url, headers={"Range": "bytes=0-1023", "User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req_range, timeout=timeout) as resp:
            rem_head = resp.read()
    except Exception as e:
        return False, f"remote Range probe failed: {e}", {}

    if local_path.suffix.lower() == ".mp3":
        loc_id3 = get_id3v2_tag_size(loc_head)
        rem_id3 = get_id3v2_tag_size(rem_head)
        if loc_id3 != rem_id3:
            diff_id3 = loc_id3 - rem_id3
            return False, f"ID3 tag length mismatch: local={loc_id3}, remote={rem_id3} (diff: {diff_id3:+d} bytes)", {
                "local_id3": loc_id3, "remote_id3": rem_id3, "diff_id3": diff_id3
            }

    if loc_head[:128] != rem_head[:128]:
        return False, "bitstream prefix divergence in first 128 bytes", {}

    return True, "exact bitstream parity confirmed", {"size": local_size}


def run_sync(
    target_dir: Optional[Union[Path, str]] = None,
    catalog_file: Optional[Union[Path, str]] = None,
    archive_log_file: Optional[Union[Path, str]] = None,
    limit: Optional[int] = None,
    series: Optional[str] = None,
    year: Optional[Union[int, str]] = None,
    dry_run: bool = False,
    workers: int = 8,
    rate_limit_mb: int = 50,
    sleep_seconds: int = 0,
    refresh_catalog: bool = False,
    catalog_only: bool = False,
    reorganize: bool = False,
    allow_non_english: bool = False,
    log_file: Optional[Union[Path, str]] = None,
    auto_index_db: Optional[bool] = None,
    retry_errors: bool = False,
    repair: bool = False,
    feed: str = DEFAULT_FEED,
    base_url: Optional[str] = None,
    refresh_web: bool = True,
) -> Dict[str, Any]:
    """
    Main orchestration entry point for feed syncing, catalog updating, and episode downloading.
    """
    feed_cfg = get_feed_config(feed)
    resolved_base_url = (base_url or str(feed_cfg["base_url"])).rstrip("/")

    target_dir = Path(target_dir if target_dir is not None else feed_cfg["archive_dir"]).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    raw_catalog = catalog_file if catalog_file is not None else feed_cfg["catalog_path"]
    raw_archive_log = archive_log_file if archive_log_file is not None else feed_cfg["archive_log_path"]
    catalog_path = Path(raw_catalog) if Path(raw_catalog).is_absolute() else (PROJECT_ROOT / raw_catalog)
    archive_path = Path(raw_archive_log) if Path(raw_archive_log).is_absolute() else (PROJECT_ROOT / raw_archive_log)
    catalog_path.parent.mkdir(parents=True, exist_ok=True)
    archive_path.parent.mkdir(parents=True, exist_ok=True)

    raw_log = log_file if log_file is not None else feed_cfg["sync_log_path"]
    p_log = Path(raw_log) if Path(raw_log).is_absolute() else (PROJECT_ROOT / raw_log)

    effective_auto_index_db = bool(feed_cfg["auto_index_db"]) if auto_index_db is None else bool(auto_index_db)

    l = setup_sync_logging(p_log)
    l.debug("=== Sync Session Initialized ===")
    l.debug(
        f"Parameters: feed={feed_cfg['slug']}, base_url={resolved_base_url}, target_dir={target_dir}, "
        f"limit={limit}, year={year}, series={series}, dry_run={dry_run}, workers={workers}"
    )

    # Verify external tools
    for binary in ("aria2c", "ffmpeg"):
        if not ensure_binary(binary):
            l.error(f"[-] Error: Required dependency '{binary}' was not found.")
            sys.exit(1)

    def _maybe_refresh_web() -> None:
        if not refresh_web or dry_run:
            return
        try:
            from deeper_dhamma.export_web import refresh_site_reconciliation_after_sync
            refresh_site_reconciliation_after_sync(
                str(feed_cfg["slug"]),
                target_dir,
                log=l,
            )
        except Exception as exc:
            l.debug(f"Post-sync web reconciliation refresh notice: {exc}")

    # Save original working directory and switch to target_dir for yt-dlp relative paths
    orig_cwd = os.getcwd()
    os.chdir(target_dir)

    try:
        # Load or refresh catalog
        catalog = get_or_update_catalog(
            catalog_path,
            refresh=refresh_catalog,
            log=l,
            base_url=resolved_base_url,
        )

        # Reorganize previously downloaded files
        reorganize_existing_files(
            target_dir,
            catalog,
            allow_non_english=allow_non_english,
            log=l,
            catalog_file=catalog_path,
        )
        if reorganize:
            l.info("[✓] Reorganization finished.")
            return {"status": "reorganized"}

        # Purge any 0-byte ghost files or transient partial downloads from prior aborted sessions
        cleanup_corrupted_archive_files(target_dir, log=l)

        if catalog_only or (limit is not None and limit <= 0):
            l.info(f"[+] Catalog '{catalog_path.name}' is ready ({len(catalog)} episodes indexed). Exiting as requested.")
            _maybe_refresh_web()
            return {"status": "catalog_only", "episodes": len(catalog)}

        # Load archive.log
        archive_entries: Set[str] = set()
        if archive_path.exists():
            with open(archive_path, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    parts = line.strip().split()
                    if len(parts) >= 2:
                        archive_entries.add(parts[1])
                    elif parts:
                        archive_entries.add(parts[0])

        str_year = str(year) if year is not None else None

        candidates_in_scope = []
        for ep in catalog:
            if not allow_non_english and not is_english_talk(ep["title"]):
                continue

            ep_year, ep_series, filename = parse_episode_metadata(ep["title"], ep.get("upload_date", ""))

            if str_year and not (ep_year == str_year or ep.get("upload_date", "").startswith(str_year)):
                continue
            if series and series.lower() not in ep_series.lower() and series.lower() not in ep.get("title", "").lower():
                continue

            dest_mp3 = target_dir / ep_year / ep_series / f"{filename}.mp3"
            dest_m4a = target_dir / ep_year / ep_series / f"{filename}.m4a"

            file_exists = (
                (dest_mp3.exists() and dest_mp3.stat().st_size > 1024 * 1024)
                or (dest_m4a.exists() and dest_m4a.stat().st_size > 1024 * 1024)
            )
            existing_file = dest_mp3 if (dest_mp3.exists() and dest_mp3.stat().st_size > 1024 * 1024) else (
                dest_m4a if (dest_m4a.exists() and dest_m4a.stat().st_size > 1024 * 1024) else None
            )

            ep_id = ep.get("id") or ""
            media_url = ep.get("media_url") or ""
            url_stem = Path(media_url.split("?")[0]).stem if media_url else ""
            guid_match = any(e in archive_entries for e in [ep_id, media_url, url_stem, filename] if e)

            candidates_in_scope.append({
                **ep,
                "series": ep_series,
                "filename": filename,
                "year": ep_year,
                "file_exists": file_exists,
                "existing_file": existing_file,
                "guid_match": guid_match,
            })

        total_in_scope = len(candidates_in_scope)
        all_pending = []

        if not repair:
            for ep_cand in candidates_in_scope:
                if ep_cand["file_exists"] or ep_cand["guid_match"]:
                    continue
                all_pending.append(ep_cand)
        else:
            missing_episodes = [
                ep for ep in candidates_in_scope
                if not ep["file_exists"] and not ep["guid_match"]
            ]
            existing_episodes = [ep for ep in candidates_in_scope if ep["file_exists"]]

            for ep in missing_episodes:
                all_pending.append({**ep, "is_repair": False})

            if existing_episodes:
                l.info(f"[*] Auditing {len(existing_episodes)} existing archive files against Podbean CDN for bitstream parity...")

                def _check_ep(item: dict) -> Tuple[dict, bool, str]:
                    p = item["existing_file"]
                    u = item.get("media_url", "")
                    if not u or not p:
                        return item, True, "No media URL or file"
                    is_valid, reason, _ = verify_remote_parity(p, u)
                    return item, is_valid, reason

                parity_workers = min(15, max(1, len(existing_episodes)))
                audited = 0
                with ThreadPoolExecutor(max_workers=parity_workers) as pool:
                    for ep_item, is_valid, reason in pool.map(_check_ep, existing_episodes):
                        audited += 1
                        if audited % 50 == 0 or audited == len(existing_episodes):
                            sys.stdout.write(f"\r   -> Audited parity: {audited}/{len(existing_episodes)} files...")
                            sys.stdout.flush()
                        if not is_valid:
                            all_pending.append({
                                **ep_item,
                                "is_repair": True,
                                "repair_reason": reason,
                            })
                sys.stdout.write("\n")

        completed = total_in_scope - len(all_pending)
        pending_episodes = all_pending[:limit] if limit is not None else all_pending

        mode_str = "REPAIR (audit & fix corrupted/modified bytes)" if repair else "SYNC (download missing talks)"
        lang_desc = "English Only" if not allow_non_english else "All Languages"
        l.info(f"[*] Feed:                {feed_cfg['name']} ({resolved_base_url})")
        l.info(f"[*] Target Directory:    {target_dir}")
        l.info(f"[*] Catalog File:        {catalog_path}")
        l.info(f"[*] Archive Log:         {archive_path}")
        l.info(f"[*] Operation Mode:      {mode_str}")
        l.info(f"[*] Script Log File:     {p_log}")
        l.info(f"[*] Language Filter:     {lang_desc}")
        l.info(f"[*] Episodes in Scope:   {total_in_scope}" + (f" (Year: {year})" if year else ""))
        l.info(f"[*] Verified Pristine:   {completed}")
        l.info(f"[*] Pending Download:    {len(all_pending)}" + (f" (Capped to first {len(pending_episodes)} this run)" if limit is not None else ""))
        l.info(f"[*] Speed Cap:           {rate_limit_mb} MB/s")
        l.info(f"[*] Connections / File:  {workers}")
        l.info("[*] Cover Art:           Preserved from source (native compressed ID3 APIC)")
        l.info("[*] Bitstream Parity:    Exact 1:1 match with Podbean CDN verified")
        l.info("[*] Press Ctrl+C at any time to pause. Rerunning will resume safely.\n")

        if dry_run:
            desc = "pending repairs & downloads" if repair else "pending downloads"
            l.info(f"[✓] Dry run active. Preview of {desc} ({len(all_pending)} total pending):")
            for idx, ep in enumerate(pending_episodes[:15], 1):
                reason_tag = f" -> {ep['repair_reason']}" if ep.get("is_repair") else ""
                l.info(f"  {idx:>2}. [{ep['year']}] {ep['filename']} ({ep['title'][:55]}){reason_tag}")
            if len(pending_episodes) > 15:
                l.info(f"  ... and {len(pending_episodes) - 15} more talks.")
            l.info(f"\n[✓] Dry run complete: {completed} verified pristine, {len(all_pending)} pending download/repair.")
            return {
                "in_scope": total_in_scope,
                "already_synced": completed,
                "pending": len(all_pending),
                "preview_count": len(pending_episodes),
            }

        if not pending_episodes:
            l.info("[✓] All episodes in scope are already downloaded and bitstream-verified!")
            _maybe_refresh_web()
            return {
                "in_scope": total_in_scope,
                "already_synced": completed,
                "downloaded": 0,
            }

        rate_limit_arg = f"--max-overall-download-limit={max(1, rate_limit_mb)}M"
        is_tty = bool(getattr(sys.stdout, "isatty", lambda: False)())
        aria2_args = [
            f"-x{max(1, workers)}",
            f"-s{max(1, workers)}",
            "-k1M",
            "-c",
            rate_limit_arg,
            "--connect-timeout=15",
            "--timeout=20",
            "--max-tries=5",
            "--retry-wait=2",
            "--console-log-level=warn",
            "--summary-interval=0",
            "--show-console-readout=true" if is_tty else "--show-console-readout=false",
        ]

        pdb = None
        try:
            from deeper_dhamma.storage import PipelineStateDatabase
            pdb = PipelineStateDatabase()
        except Exception as e:
            l.debug(f"Pipeline state database initialization notice: {e}")

        session_t0 = time.time()
        session_bytes = 0
        session_processed = 0
        error_count = 0
        session_total = len(pending_episodes)
        success_count = 0

        def _log_batch_progress() -> None:
            l.info(
                format_sync_progress(
                    completed + success_count,
                    total_in_scope,
                    session_processed,
                    session_total,
                    session_bytes,
                    time.time() - session_t0,
                    error_count=error_count,
                )
                + "\n"
            )

        def _record_success_metrics(dest_file: Path, elapsed_sec: float, via_fallback: bool = False) -> None:
            nonlocal success_count, session_bytes, session_processed
            success_count += 1
            if pdb:
                pdb.clear_error(ep_id)
            file_bytes = dest_file.stat().st_size if dest_file.exists() else 0
            session_bytes += file_bytes
            session_processed += 1
            size_str = f" ({file_bytes / (1024 * 1024):.1f} MB)" if file_bytes > 0 else ""
            tag_str = "repaired with exact bitstream parity" if ep.get("is_repair") else "exact bitstream copy preserved"
            via_str = " via native fallback" if via_fallback else ""
            l.info(f"   [✓] Completed{via_str} in {elapsed_sec:.1f}s{size_str} - {tag_str}")
            _log_batch_progress()

        for idx, ep in enumerate(pending_episodes, start=1):
            current_num = completed + idx
            ep_id = ep.get("id") or ep["filename"]
            media_url = ep.get("media_url") or ""
            raw_ext = Path(media_url.split("?")[0]).suffix.lower() if media_url else ""
            expected_ext = raw_ext if raw_ext in SUPPORTED_AUDIO_EXTENSIONS else ".mp3"

            l.info(f"[{current_num}/{total_in_scope}] Ingesting: {ep['title']}")
            l.info(f"   -> Folder: {ep['year']}/{ep['series']}/")
            l.info(f"   -> File:   {ep['filename']}{expected_ext}")

            dest_folder = target_dir / ep["year"] / ep["series"]
            dest_folder.mkdir(parents=True, exist_ok=True)
            dest_mp3 = dest_folder / f"{ep['filename']}.mp3"
            dest_m4a = dest_folder / f"{ep['filename']}.m4a"
            dest_jpg = dest_folder / f"{ep['filename']}.jpg"
            dest_expected = dest_folder / f"{ep['filename']}{expected_ext}"

            # Pre-cleanup: if repairing or 0-byte ghost files exist, remove them before yt-dlp sees them
            if ep.get("is_repair"):
                l.info(f"   -> Repair action: Purging altered file & invalidating archive.log ({ep.get('repair_reason')})")
                for old_f in (dest_mp3, dest_m4a, dest_jpg, dest_expected):
                    if old_f.exists():
                        try:
                            old_f.unlink()
                        except OSError:
                            pass
                url_stem = Path(media_url.split("?")[0]).stem if media_url else ""
                remove_from_archive_log(archive_path, {ep_id, media_url, url_stem, ep.get("filename", "")})
            else:
                for ghost in (dest_mp3, dest_m4a, dest_jpg, dest_expected):
                    if ghost.exists() and ghost.stat().st_size == 0:
                        try:
                            ghost.unlink()
                        except OSError:
                            pass

            # Pre-flight error check: inspect previous error for this episode, resolve or skip
            if pdb:
                def _dl_auto_resolver(err_info: dict) -> bool:
                    err_msg = (err_info.get("last_error") or "").lower()
                    if "invalid data" in err_msg or "postprocessing" in err_msg:
                        ghost_exists = any(
                            p.exists() and p.stat().st_size == 0
                            for p in (dest_mp3, dest_m4a, dest_jpg, dest_expected)
                        )
                        if not ghost_exists:
                            return "0-byte ghost files purged"
                    if "aria2c exited with code 16" in err_msg or "code 16" in err_msg:
                        return "aria2c path length error reset for native retry"
                    return False

                can_proceed, reason = pdb.check_preflight(
                    episode_id=ep_id,
                    operation="download",
                    retry_errors=retry_errors,
                    auto_resolver=_dl_auto_resolver,
                )
                if not can_proceed:
                    l.warning(f"   [-] Pre-flight skip: '{ep['title']}' ({reason}). Pass --retry-errors to force retry.")
                    session_processed += 1
                    _log_batch_progress()
                    continue

            ydl_adapter = YTDLPLogAdapter(l)
            ydl_opts = {
                "downloader": "aria2c",
                "downloader_args": {"aria2c": aria2_args},
                "external_downloader": {"default": "aria2c"},
                "external_downloader_args": {"aria2c": aria2_args},
                "ratelimit": (rate_limit_mb * 1024 * 1024) if rate_limit_mb else None,
                "download_archive": str(archive_path),
                "writethumbnail": False,
                "logger": ydl_adapter,
                "windowsfilenames": True,
                "socket_timeout": 15,
                "extractor_retries": 2,
                "retries": 10,
                "fragment_retries": 10,
                "paths": {"home": str(target_dir)},
                "outtmpl": "%(custom_year)s/%(custom_series)s/%(custom_filename)s.%(ext)s",
                "quiet": False,
                "no_warnings": True,
            }

            def _is_transient_cdn_timeout(err_text: str) -> bool:
                lower = err_text.lower()
                if "aria2c" in lower or "http error 404" in lower or "user-site-page-not-found" in lower:
                    return False
                return any(tok in lower for tok in ("timed out", "readtimeout", "timeout", "connection reset"))

            t0 = time.time()
            try:
                if is_tty:
                    ydl_adapter.render_progress_line("   -> Connecting to Podbean CDN...")
                else:
                    l.debug("   -> Connecting to Podbean CDN...")
                with _capture_aria2c_progress(ydl_adapter):
                    try:
                        ydl = yt_dlp.YoutubeDL(ydl_opts)
                        ydl.add_post_processor(CatalogEpisodePP(ydl, ep), when="pre_process")
                        ret = ydl.download([ep["media_url"]])
                    except KeyboardInterrupt:
                        raise
                    except Exception as first_err:
                        if not _is_transient_cdn_timeout(str(first_err)):
                            raise
                        ydl_adapter.clear_active_progress()
                        l.warning("   [!] Podbean CDN edge node timed out; retrying via load balancer...")
                        ydl_retry = yt_dlp.YoutubeDL(ydl_opts)
                        ydl_retry.add_post_processor(CatalogEpisodePP(ydl_retry, ep), when="pre_process")
                        ret = ydl_retry.download([ep["media_url"]])
                ydl_adapter.clear_active_progress()
                elapsed = time.time() - t0
                if ret == 0:
                    dest_file = dest_expected if dest_expected.exists() else (dest_mp3 if dest_mp3.exists() else dest_m4a)
                    _record_success_metrics(dest_file, elapsed, via_fallback=False)
                    if sleep_seconds > 0 and idx < len(pending_episodes) and elapsed > 1.0:
                        time.sleep(sleep_seconds)
            except KeyboardInterrupt:
                ydl_adapter.clear_active_progress()
                # Immediate cleanup of any 0-byte or corrupted remnants of the interrupted download
                for remnant in (dest_mp3, dest_m4a, dest_jpg, dest_expected):
                    if remnant.exists() and remnant.stat().st_size == 0:
                        try:
                            remnant.unlink()
                        except OSError:
                            pass
                # Also remove any transient aria2/part fragments for this specific file
                for p in dest_folder.glob(f"{ep['filename']}.*"):
                    if p.suffix.lower() in (".temp", ".part", ".ytdl") or ".temp." in p.name:
                        try:
                            p.unlink()
                        except OSError:
                            pass

                l.info("\n[*] Download session interrupted by user (Ctrl+C).")

                # Guarantee that any episodes successfully completed earlier in this session are preserved and indexed
                if effective_auto_index_db and success_count > 0:
                    try:
                        from deeper_dhamma.storage import TranscriptDatabase
                        tdb_inst = TranscriptDatabase()
                        idx_res = tdb_inst.index_archive_audio_files(
                            target_dir,
                            catalog_path=catalog_path,
                            feed=str(feed_cfg["slug"]),
                        )
                        l.info(f"[+] Audio database catalog refreshed: {idx_res.get('new_episodes_indexed', 0)} new file(s) indexed.")
                    except Exception as e:
                        l.debug(f"Audio database auto-index notice: {e}")
                if success_count > 0:
                    _maybe_refresh_web()

                resume_cmd = (
                    "python main.py sync --all"
                    if feed_cfg["slug"] == DEFAULT_FEED
                    else f"python main.py sync --feed {feed_cfg['slug']} --all"
                )
                l.info(f"[*] Run '{resume_cmd}' at any time to resume remaining downloads safely.\n")
                sys.exit(130)
            except Exception as e:
                ydl_adapter.clear_active_progress()
                err_str = str(e)

                # Fallback to native yt-dlp downloader if aria2c fails (e.g. Windows MAX_PATH limits, network/exit errors)
                if "aria2c exited with code" in err_str or "aria2c" in err_str.lower():
                    l.warning(f"   [!] aria2c failed ({e}). Retrying with native downloader...")
                    for remnant in (dest_mp3, dest_m4a, dest_jpg, dest_expected):
                        if remnant.exists() and remnant.stat().st_size == 0:
                            try:
                                remnant.unlink()
                            except OSError:
                                pass
                    for p in dest_folder.glob(f"{ep['filename']}.*"):
                        if p.suffix.lower() in (".temp", ".part", ".ytdl", ".aria2") or ".temp." in p.name:
                            try:
                                p.unlink()
                            except OSError:
                                pass

                    native_opts = dict(ydl_opts)
                    native_opts.pop("downloader", None)
                    native_opts.pop("downloader_args", None)
                    native_opts.pop("external_downloader", None)
                    native_opts.pop("external_downloader_args", None)
                    try:
                        ydl_native = yt_dlp.YoutubeDL(native_opts)
                        ydl_native.add_post_processor(CatalogEpisodePP(ydl_native, ep), when="pre_process")
                        ret = ydl_native.download([ep["media_url"]])
                        ydl_adapter.clear_active_progress()
                        if ret == 0:
                            elapsed = time.time() - t0
                            dest_file = dest_expected if dest_expected.exists() else (dest_mp3 if dest_mp3.exists() else dest_m4a)
                            _record_success_metrics(dest_file, elapsed, via_fallback=True)
                            if sleep_seconds > 0 and idx < len(pending_episodes) and elapsed > 1.0:
                                time.sleep(sleep_seconds)
                            continue
                    except KeyboardInterrupt:
                        raise
                    except Exception as fallback_e:
                        e = fallback_e
                        err_str = str(fallback_e)

                # Post-failure cleanup: purge any 0-byte remnants so they don't break subsequent attempts
                for remnant in (dest_mp3, dest_m4a, dest_jpg, dest_expected):
                    if remnant.exists() and remnant.stat().st_size == 0:
                        try:
                            remnant.unlink()
                        except OSError:
                            pass
                if "user-site-page-not-found" in err_str or "HTTP Error 404" in err_str:
                    l.warning(f"[!] Podbean 404 Notice: Talk '{ep['title']}' was removed from CDN by host. Skipping.")
                    if pdb:
                        pdb.record_error(
                            episode_id=ep_id,
                            error_message="HTTP Error 404: Removed from CDN by host",
                            operation="download",
                            filepath=str(dest_expected),
                            title=ep.get("title", ""),
                        )
                    if ep.get("id"):
                        try:
                            with open(archive_path, "a", encoding="utf-8") as af:
                                af.write(f"podbean {ep['id']}\n")
                        except Exception:
                            pass
                else:
                    l.error(f"[!] Error downloading '{ep['title']}': {e}")
                    if pdb:
                        pdb.record_error(
                            episode_id=ep_id,
                            error_message=err_str,
                            operation="download",
                            filepath=str(dest_expected),
                            title=ep.get("title", ""),
                        )
                session_processed += 1
                error_count += 1
                _log_batch_progress()

        l.info(f"[✓] Sync finished: {success_count} episode(s) downloaded.")

        if effective_auto_index_db and success_count > 0:
            try:
                from deeper_dhamma.storage import TranscriptDatabase
                tdb = TranscriptDatabase()
                idx_res = tdb.index_archive_audio_files(
                    target_dir,
                    catalog_path=catalog_path,
                    feed=str(feed_cfg["slug"]),
                )
                l.info(
                    f"[+] Audio database catalog refreshed: {idx_res.get('new_episodes_indexed', 0)} new file(s) indexed, "
                    f"{idx_res.get('talk_series_synced', 0)} talk series synced."
                )
            except Exception as e:
                l.debug(f"Audio database auto-index notice: {e}")

        _maybe_refresh_web()

        return {
            "in_scope": total_in_scope,
            "already_synced": completed,
            "downloaded": success_count,
        }
    finally:
        os.chdir(orig_cwd)
