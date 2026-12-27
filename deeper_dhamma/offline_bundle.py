"""
Portable Universal Offline App Bundle Builder for Deeper Dhamma.

Packages the full multi-site suite (portal, dd, bp, map — including all
words_*.db.gz shards) with deduplicated shared assets and zero-dependency
cross-platform Go micro-server launchers (plus a Python fallback) into a
single portable ZIP archive suitable for GitHub Releases distribution.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import time
from typing import Dict, Optional, Tuple
import zipfile

from deeper_dhamma.config import (
    DEFAULT_WEB_PORT,
    DIST_OFFLINE_DIR,
    DIST_SITES_DIR,
    OFFLINE_LAUNCHER_DIR,
    OFFLINE_RELEASE_DOWNLOAD_URL,
    OFFLINE_RELEASE_REPO,
    OFFLINE_VERSION_FILE,
)

SITES = ("portal", "dd", "bp", "map")

EXCLUDED_PORTAL_PREFIXES = ("download/",)

_VERSION_TAG_RE = re.compile(r"^offline-v(\d+)$", re.IGNORECASE)
_VERSION_ZIP_RE = re.compile(r"^deeper_dhamma_offline_v(\d+)\.zip$", re.IGNORECASE)

EXCLUDED_WEB_HOST_FILES = frozenset({
    "CNAME",
    ".nojekyll",
    "_headers",
    "_redirects",
    "svc_worker.js",
    "404.html",
})

SHARED_ROOT_FILES = frozenset({
    "sqlite3.js",
    "sqlite3.wasm",
})

SHARED_SUBDIRS = ("fonts", "icons", "sources")

STORED_EXTENSIONS = frozenset({
    ".gz",
    ".woff2",
    ".png",
    ".pdf",
    ".jpg",
    ".jpeg",
    ".webp",
    ".zip",
})

_MACHO_MAGIC_64_LE = b"\xcf\xfa\xed\xfe"
_FAT_MAGIC_BE = 0xCAFEBABE
_MACHO_ALIGN_EXP = 14  # 2^14 = 16384-byte alignment required for arm64 slices
_MACHO_ALIGN_BYTES = 1 << _MACHO_ALIGN_EXP

_GOOGLE_FONTS_LINK_RE = re.compile(
    r'<link\b[^>]*href=["\']https://fonts\.(?:googleapis|gstatic)\.com[^"\']*["\'][^>]*/?>\s*',
    re.IGNORECASE,
)

_MACOS_INFO_PLIST = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleName</key>
  <string>Deeper Dhamma Offline</string>
  <key>CFBundleDisplayName</key>
  <string>Deeper Dhamma Offline</string>
  <key>CFBundleIdentifier</key>
  <string>com.deeperdhamma.offline</string>
  <key>CFBundleVersion</key>
  <string>1.0</string>
  <key>CFBundleShortVersionString</key>
  <string>1.0</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleExecutable</key>
  <string>start_deeper_dhamma_macos</string>
  <key>LSMinimumSystemVersion</key>
  <string>11.0</string>
  <key>NSHighResolutionCapable</key>
  <true/>
</dict>
</plist>
"""


def _align_up(value: int, alignment: int) -> int:
    return ((value + alignment - 1) // alignment) * alignment


def build_macho_universal_binary(arm64_bytes: bytes, amd64_bytes: bytes) -> bytes:
    """
    Combines arm64 and amd64 64-bit Mach-O binaries into a valid big-endian
    Universal Fat Mach-O binary with 16384-byte slice alignment (Apple Silicon safe).
    """
    for label, blob in (("arm64", arm64_bytes), ("amd64", amd64_bytes)):
        if len(blob) < 16 or blob[:4] != _MACHO_MAGIC_64_LE:
            raise ValueError(f"Expected 64-bit little-endian Mach-O binary for {label}")

    arm_cputype, arm_cpusubtype = struct.unpack_from("<II", arm64_bytes, 4)
    x64_cputype, x64_cpusubtype = struct.unpack_from("<II", amd64_bytes, 4)

    header_size = 8 + 2 * 20  # fat_header (8) + 2 * fat_arch (20 each)
    arm_offset = _align_up(header_size, _MACHO_ALIGN_BYTES)
    x64_offset = _align_up(arm_offset + len(arm64_bytes), _MACHO_ALIGN_BYTES)
    total_size = x64_offset + len(amd64_bytes)

    out = bytearray(total_size)
    struct.pack_into(">II", out, 0, _FAT_MAGIC_BE, 2)
    struct.pack_into(">IIIII", out, 8, x64_cputype, x64_cpusubtype, x64_offset, len(amd64_bytes), _MACHO_ALIGN_EXP)
    struct.pack_into(">IIIII", out, 28, arm_cputype, arm_cpusubtype, arm_offset, len(arm64_bytes), _MACHO_ALIGN_EXP)

    out[arm_offset : arm_offset + len(arm64_bytes)] = arm64_bytes
    out[x64_offset : x64_offset + len(amd64_bytes)] = amd64_bytes
    return bytes(out)


def _latest_source_mtime(launcher_dir: Path) -> float:
    latest = 0.0
    for p in launcher_dir.iterdir():
        if p.is_file() and (p.suffix in (".go", ".png") or p.name == "go.mod"):
            latest = max(latest, p.stat().st_mtime)
    return latest


def compile_go_launchers(
    launcher_dir: Path | str = OFFLINE_LAUNCHER_DIR,
    out_bin_dir: Optional[Path | str] = None,
    force: bool = False,
) -> Dict[str, Path]:
    """
    Cross-compiles zero-dependency Go stdlib micro-server launchers for Windows
    (amd64), macOS (universal arm64 + amd64), and Linux (amd64).
    """
    go_exe = shutil.which("go")
    if not go_exe:
        raise RuntimeError("Go compiler ('go') was not found on PATH; cannot compile offline launchers.")

    src_dir = Path(launcher_dir).resolve()
    if not (src_dir / "go.mod").is_file() or not (src_dir / "main.go").is_file():
        raise FileNotFoundError(f"Go launcher source files not found in {src_dir}")

    bin_dir = Path(out_bin_dir).resolve() if out_bin_dir is not None else (src_dir / "bin")
    bin_dir.mkdir(parents=True, exist_ok=True)

    outputs = {
        "windows": bin_dir / "start_deeper_dhamma_windows.exe",
        "macos": bin_dir / "start_deeper_dhamma_macos",
        "linux": bin_dir / "start_deeper_dhamma_linux",
    }
    src_mtime = _latest_source_mtime(src_dir)
    if not force and all(p.is_file() and p.stat().st_mtime >= src_mtime for p in outputs.values()):
        return outputs

    targets = [
        ("windows", "amd64", outputs["windows"]),
        ("linux", "amd64", outputs["linux"]),
        ("darwin", "arm64", bin_dir / "launcher_darwin_arm64"),
        ("darwin", "amd64", bin_dir / "launcher_darwin_amd64"),
    ]

    for goos, goarch, dest in targets:
        env = os.environ.copy()
        env["GOOS"] = goos
        env["GOARCH"] = goarch
        env["CGO_ENABLED"] = "0"
        ldflags = "-s -w -H=windowsgui" if goos == "windows" else "-s -w"
        cmd = [go_exe, "build", "-trimpath", f"-ldflags={ldflags}", "-o", str(dest), "."]
        proc = subprocess.run(cmd, cwd=str(src_dir), env=env, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(
                f"Go build failed for {goos}/{goarch}:\n{proc.stdout}\n{proc.stderr}".strip()
            )

    arm_path = bin_dir / "launcher_darwin_arm64"
    x64_path = bin_dir / "launcher_darwin_amd64"
    universal_bytes = build_macho_universal_binary(arm_path.read_bytes(), x64_path.read_bytes())
    outputs["macos"].write_bytes(universal_bytes)
    try:
        arm_path.unlink()
        x64_path.unlink()
    except OSError:
        pass

    return outputs


def _is_shared_rel_path(rel_posix: str) -> bool:
    if rel_posix in SHARED_ROOT_FILES:
        return True
    return any(rel_posix.startswith(f"{sub}/") for sub in SHARED_SUBDIRS)


def _transform_offline_html(html_text: str, is_portal: bool = False) -> str:
    """
    Prepares a site's index.html for offline local execution:
      1. Strips external Google Fonts <link> tags so zero outbound font requests occur.
      2. For the portal, strips the online-only #portal-offline-download section and
         offlineDownloadUrl config key (eliminating dead markup and circular version hashes).
      3. Injects <script src="./__offline_runtime.js"></script> right after <head>
         (before inline portal redirect/boot scripts execute).
    """
    cleaned = _GOOGLE_FONTS_LINK_RE.sub("", html_text)
    if is_portal:
        cleaned = re.sub(
            r'\s*<section\b[^>]*\bid=["\']portal-offline-download["\'][^>]*>.*?</section>',
            "",
            cleaned,
            count=1,
            flags=re.IGNORECASE | re.DOTALL,
        )
        cleaned = re.sub(
            r',\s*"offlineDownloadUrl"\s*:\s*"[^"]*"',
            "",
            cleaned,
        )
        cleaned = re.sub(
            r'"offlineDownloadUrl"\s*:\s*"[^"]*"\s*,\s*',
            "",
            cleaned,
        )
    runtime_tag = '<script src="./__offline_runtime.js"></script>'
    if runtime_tag in cleaned:
        return cleaned
    head_match = re.search(r"<head\b[^>]*>", cleaned, re.IGNORECASE)
    if head_match:
        insert_at = head_match.end()
        return cleaned[:insert_at] + "\n  " + runtime_tag + cleaned[insert_at:]
    return runtime_tag + "\n" + cleaned


def _normalize_html_for_hash(html_text: str) -> str:
    """Strips ephemeral per-build Unix timestamps so unchanged rebuilds hash identically."""
    normalized = re.sub(r"\?v=\d+", "?v=0", html_text)
    normalized = re.sub(
        r'(window\.__DEEPER_DHAMMA_VERSION__\s*=\s*")\d+(")',
        r'\g<1>0\g<2>',
        normalized,
    )
    normalized = re.sub(
        r'(window\.__MAP_VERSION__\s*=\s*")\d+(")',
        r'\g<1>0\g<2>',
        normalized,
    )
    normalized = re.sub(
        r'(id="about-app-version">v)\d+(<)',
        r'\g<1>0\g<2>',
        normalized,
    )
    return normalized


def _normalize_manifest_json_for_hash(raw_text: str) -> bytes:
    """Removes ephemeral timestamp keys from db_manifest.json before hashing."""
    try:
        data = json.loads(raw_text)
        if isinstance(data, dict):
            data.pop("version", None)
            data.pop("built_at", None)
            return json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    except Exception:
        pass
    return raw_text.encode("utf-8")


def _discover_package_sites(sites_root: Path) -> list[str]:
    """Discovers built site directories dynamically (portal first, core order, then any extra subsites)."""
    preferred = list(SITES)
    found: list[str] = [s for s in preferred if (sites_root / s / "index.html").is_file()]
    extras = sorted(
        p.name
        for p in sites_root.iterdir()
        if p.is_dir()
        and p.name not in found
        and not p.name.startswith((".", "_"))
        and (p / "index.html").is_file()
    )
    return found + extras


def _build_sites_manifest_bytes(sites_root: Path, site_codes: list[str]) -> bytes:
    """Builds the deterministic app/sites.json manifest read by the Go and Python launchers."""
    from deeper_dhamma.config import SITE_CONFIGS

    entries = []
    for code in site_codes:
        cfg = SITE_CONFIGS.get(code)
        if code == "portal":
            label = "Portal"
        elif cfg and cfg.get("title"):
            label = str(cfg["title"])
        else:
            label = code.replace("_", " ").replace("-", " ").title()
        entries.append({"code": code, "label": label})
    primary = "portal" if "portal" in site_codes else (site_codes[0] if site_codes else "portal")
    payload = {
        "primary": primary,
        "shared_dir": "shared",
        "sites": entries,
    }
    return (json.dumps(payload, indent=2) + "\n").encode("utf-8")


def _compute_offline_content_sha256(sites_root: Path, launcher_dir: Path) -> str:
    """
    Computes a deterministic SHA-256 fingerprint over all packaged site files
    (with ephemeral build timestamps normalized away), app/sites.json, and launcher sources.
    """
    h = hashlib.sha256()

    # 1. Launcher sources, embedded PNG icon + macOS bundle plist
    h.update(b"SECTION:launcher\n")
    launcher_files = []
    if (launcher_dir / "go.mod").is_file():
        launcher_files.append(launcher_dir / "go.mod")
    launcher_files.extend(sorted(p for p in launcher_dir.glob("*.go") if p.is_file()))
    launcher_files.extend(sorted(p for p in launcher_dir.glob("*.png") if p.is_file()))
    if (launcher_dir / "start_deeper_dhamma.py").is_file():
        launcher_files.append(launcher_dir / "start_deeper_dhamma.py")
    for lp in launcher_files:
        h.update(f"L:{lp.name}\n".encode("utf-8"))
        h.update(_sha256_file(lp).encode("ascii"))
        h.update(b"\n")
    h.update(b"L:Info.plist\n")
    h.update(hashlib.sha256(_MACOS_INFO_PLIST.encode("utf-8")).hexdigest().encode("ascii"))
    h.update(b"\n")

    # 2. Dynamic app/sites.json manifest
    package_sites = _discover_package_sites(sites_root)
    sites_manifest_bytes = _build_sites_manifest_bytes(sites_root, package_sites)
    h.update(b"SECTION:sites_json\n")
    h.update(hashlib.sha256(sites_manifest_bytes).hexdigest().encode("ascii"))
    h.update(b"\n")

    # 3. Packaged site files (deduplicated identically to the ZIP layout)
    file_hash_cache: Dict[Path, str] = {}
    for site in package_sites:
        site_dir = sites_root / site
        h.update(f"SECTION:site:{site}\n".encode("utf-8"))
        if not site_dir.is_dir():
            continue
        for src_path in sorted(p for p in site_dir.rglob("*") if p.is_file()):
            rel_posix = src_path.relative_to(site_dir).as_posix()
            if rel_posix in EXCLUDED_WEB_HOST_FILES:
                continue
            if site == "portal" and any(rel_posix.startswith(pfx) for pfx in EXCLUDED_PORTAL_PREFIXES):
                continue

            if rel_posix == "index.html":
                raw_html = src_path.read_text(encoding="utf-8")
                norm_html = _normalize_html_for_hash(
                    _transform_offline_html(raw_html, is_portal=(site == "portal"))
                )
                digest = hashlib.sha256(norm_html.encode("utf-8")).hexdigest()
            elif rel_posix == "db_manifest.json":
                norm_manifest = _normalize_manifest_json_for_hash(src_path.read_text(encoding="utf-8"))
                digest = hashlib.sha256(norm_manifest).hexdigest()
            else:
                resolved = src_path.resolve()
                digest = file_hash_cache.get(resolved)
                if digest is None:
                    digest = _sha256_file(resolved)
                    file_hash_cache[resolved] = digest

            h.update(f"F:{rel_posix}:{digest}\n".encode("utf-8"))

    return h.hexdigest()


def _resolve_version_file(out_root: Path, version_file: Optional[Path | str] = None) -> Path:
    if version_file is not None:
        return Path(version_file).resolve()
    if out_root == DIST_OFFLINE_DIR.resolve():
        return OFFLINE_VERSION_FILE.resolve()
    return out_root / "offline_version.json"


def _load_version_state(version_file_path: Path) -> Dict[str, object]:
    if not version_file_path.is_file():
        return {}
    try:
        data = json.loads(version_file_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_version_state(
    version_file_path: Path,
    version: int,
    release_tag: str,
    content_sha256: str,
    build_date: str,
) -> None:
    version_file_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "release_version": int(version),
        "release_tag": release_tag,
        "content_sha256": content_sha256,
        "build_date": build_date,
    }
    version_file_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")


def _resolve_offline_version(
    out_root: Path,
    version_file_path: Path,
    content_sha256: str,
    explicit_version: Optional[int] = None,
    check_remote: bool = False,
    repo: str = OFFLINE_RELEASE_REPO,
) -> Tuple[int, bool]:
    """
    Determines the offline release version and whether packaged content changed.
    Returns (version, content_changed). Never increments when content_sha256 matches
    the tracked version state.
    """
    if explicit_version is not None:
        ver = int(explicit_version)
        if ver < 1:
            raise ValueError(f"Offline version must be >= 1, got {explicit_version!r}")
        return ver, True

    state = _load_version_state(version_file_path)
    tracked_ver = 0
    if state.get("release_version") is not None:
        try:
            tracked_ver = int(state["release_version"])
        except (TypeError, ValueError):
            tracked_ver = 0
    elif state.get("release_tag"):
        m = _VERSION_TAG_RE.match(str(state.get("release_tag")).strip())
        if m:
            tracked_ver = int(m.group(1))
    tracked_sha = str(state.get("content_sha256") or "").strip()

    if tracked_ver >= 1 and tracked_sha and tracked_sha == content_sha256:
        return tracked_ver, False

    max_local_ver = 0
    manifest_path = out_root / "offline_manifest.json"
    if manifest_path.is_file():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                raw_ver = data.get("release_version")
                if raw_ver is not None:
                    max_local_ver = max(max_local_ver, int(raw_ver))
                else:
                    m = _VERSION_TAG_RE.match(str(data.get("release_tag") or "").strip())
                    if m:
                        max_local_ver = max(max_local_ver, int(m.group(1)))
        except Exception:
            pass
    if out_root.is_dir():
        for p in out_root.glob("deeper_dhamma_offline_v*.zip"):
            m = _VERSION_ZIP_RE.match(p.name)
            if m:
                max_local_ver = max(max_local_ver, int(m.group(1)))

    if tracked_ver == 0 and max_local_ver == 0 and check_remote:
        gh_exe = shutil.which("gh")
        if gh_exe:
            try:
                proc = subprocess.run(
                    [gh_exe, "release", "list", "--repo", repo, "--limit", "50", "--json", "tagName"],
                    capture_output=True,
                    text=True,
                    timeout=8,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    releases = json.loads(proc.stdout)
                    if isinstance(releases, list):
                        for rel in releases:
                            tag = str((rel or {}).get("tagName") or "").strip()
                            m = _VERSION_TAG_RE.match(tag)
                            if m:
                                max_local_ver = max(max_local_ver, int(m.group(1)))
            except Exception:
                pass

    return max(tracked_ver, max_local_ver) + 1, True


def _zip_compress_type(rel_path: str) -> int:
    suffix = Path(rel_path).suffix.lower()
    if suffix in STORED_EXTENSIONS:
        return zipfile.ZIP_STORED
    return zipfile.ZIP_DEFLATED


def _write_zip_bytes(
    zf: zipfile.ZipFile,
    arcname: str,
    data: bytes,
    executable: bool = False,
    compress_type: Optional[int] = None,
) -> None:
    zi = zipfile.ZipInfo(arcname)
    now = time.localtime()
    zi.date_time = (now.tm_year, now.tm_mon, now.tm_mday, now.tm_hour, now.tm_min, now.tm_sec)
    zi.create_system = 3  # Unix attributes preserved on macOS/Linux extractors
    mode = 0o100755 if executable else 0o100644
    zi.external_attr = mode << 16
    zi.compress_type = _zip_compress_type(arcname) if compress_type is None else compress_type
    zf.writestr(zi, data)


def _write_zip_file(
    zf: zipfile.ZipFile,
    src_path: Path,
    arcname: str,
    executable: bool = False,
) -> None:
    ctype = _zip_compress_type(arcname)
    zi = zipfile.ZipInfo.from_file(src_path, arcname)
    zi.create_system = 3
    mode = 0o100755 if executable else 0o100644
    zi.external_attr = mode << 16
    zi.compress_type = ctype
    with src_path.open("rb") as src, zf.open(zi, "w", force_zip64=True) as dst:
        while True:
            chunk = src.read(1024 * 1024)
            if not chunk:
                break
            dst.write(chunk)


def _resolve_next_offline_version(
    out_root: Path,
    explicit_version: Optional[int] = None,
    check_remote: bool = False,
    repo: str = OFFLINE_RELEASE_REPO,
) -> int:
    """Returns the next monotonically incrementing offline release version (1, 2, 3, ...)."""
    if explicit_version is not None:
        ver = int(explicit_version)
        if ver < 1:
            raise ValueError(f"Offline version must be >= 1, got {explicit_version!r}")
        return ver

    max_ver = 0
    manifest_path = out_root / "offline_manifest.json"
    if manifest_path.is_file():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                raw_ver = data.get("release_version")
                if raw_ver is not None:
                    max_ver = max(max_ver, int(raw_ver))
                else:
                    m = _VERSION_TAG_RE.match(str(data.get("release_tag") or "").strip())
                    if m:
                        max_ver = max(max_ver, int(m.group(1)))
        except Exception:
            pass

    if out_root.is_dir():
        for p in out_root.glob("deeper_dhamma_offline_v*.zip"):
            m = _VERSION_ZIP_RE.match(p.name)
            if m:
                max_ver = max(max_ver, int(m.group(1)))

    if max_ver == 0 and check_remote:
        gh_exe = shutil.which("gh")
        if gh_exe:
            try:
                proc = subprocess.run(
                    [gh_exe, "release", "list", "--repo", repo, "--limit", "50", "--json", "tagName"],
                    capture_output=True,
                    text=True,
                    timeout=8,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    releases = json.loads(proc.stdout)
                    if isinstance(releases, list):
                        for rel in releases:
                            tag = str((rel or {}).get("tagName") or "").strip()
                            m = _VERSION_TAG_RE.match(tag)
                            if m:
                                max_ver = max(max_ver, int(m.group(1)))
            except Exception:
                pass

    return max_ver + 1


def _prune_old_offline_artifacts(out_root: Path, keep_zip_filename: str) -> None:
    """Removes superseded local ZIP and .sha256 files while leaving offline_manifest.json intact."""
    keep_sha = f"{keep_zip_filename}.sha256"
    for p in out_root.glob("deeper_dhamma_offline_*.zip"):
        if p.name != keep_zip_filename:
            try:
                p.unlink()
            except OSError:
                pass
    for p in out_root.glob("deeper_dhamma_offline_*.zip.sha256"):
        if p.name != keep_sha:
            try:
                p.unlink()
            except OSError:
                pass


def _build_readme_text(version: int, build_date: str) -> str:
    return (
        "Deeper Dhamma — Portable Offline Local App\n"
        f"Version:    v{version}\n"
        f"Build Date: {build_date}\n"
        "============================================================\n\n"
        "HOW TO RUN\n"
        "----------\n"
        "1. IMPORTANT: Extract (unzip) this ENTIRE archive to a normal folder\n"
        "   or USB drive first. Do not run the launcher from inside the ZIP preview.\n\n"
        "2. Start the launcher for your operating system:\n"
        "   - Windows:  Double-click start_deeper_dhamma_windows.exe\n"
        "   - macOS:    Open start_deeper_dhamma_macos.app\n"
        "   - Linux:    Run ./start_deeper_dhamma_linux (chmod +x if needed)\n"
        "   - Fallback: python3 start_deeper_dhamma.py (ARM Linux / Raspberry Pi)\n\n"
        "3. Your default web browser will open the Deeper Dhamma Portal automatically.\n"
        "   Choose Deeper Dhamma, BSWA Podcast, or Ancient India Map.\n\n"
        "4. To stop the local server:\n"
        "   - Click 'Stop Offline Server' on the Portal page, OR\n"
        "   - Windows: Right-click the lotus icon in the system tray -> 'Quit Deeper Dhamma'\n"
        "     (left-click the tray icon anytime to re-open the Portal).\n"
        "   - macOS/Linux: Close the launcher window (Ctrl+C in terminal).\n\n"
        "FIRST-RUN SECURITY NOTES (UNSIGNED LAUNCHERS)\n"
        "---------------------------------------------\n"
        "- Windows SmartScreen: Click 'More info' -> 'Run anyway'.\n"
        "- macOS Gatekeeper:    Right-click the app -> 'Open' -> 'Open'.\n\n"
        "WHAT WORKS OFFLINE\n"
        "------------------\n"
        "- Full Deeper Dhamma & BSWA Podcast transcripts, 6-tier FTS5 search,\n"
        "  multi-faceted Archive browsing, bookmarks, exports, Pali Lexicon,\n"
        "  reference authority documents, and the Ancient India Map.\n"
        "- Audio streaming from Podbean requires an internet connection.\n\n"
        "Deeper Dhamma is an unofficial community study project.\n"
        "Official BSWA Teachings Archive: https://bswa.org/teachings/\n"
    )


def _ensure_sites_present(dist_sites_dir: Path, skip_site_build: bool) -> None:
    missing = [s for s in SITES if not (dist_sites_dir / s / "index.html").is_file()]
    if not missing:
        return
    if skip_site_build:
        raise FileNotFoundError(
            f"Missing built site(s) in {dist_sites_dir}: {', '.join(missing)}. "
            "Run without --skip-site-build or build sites first with `python main.py web --site all --build`."
        )
    from deeper_dhamma.export_web import export_map_site, export_portal_site, export_static_site

    for site in missing:
        out_dir = dist_sites_dir / site
        if site in ("dd", "bp"):
            export_static_site(out_dir, site=site)
        elif site == "map":
            export_map_site(output_dir=out_dir)
        elif site == "portal":
            export_portal_site(
                output_dir=out_dir,
                dd_dir=dist_sites_dir / "dd",
                bp_dir=dist_sites_dir / "bp",
                map_dir=dist_sites_dir / "map",
            )


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _load_site_stats(dist_sites_dir: Path) -> Dict[str, dict]:
    stats: Dict[str, dict] = {}
    for site in ("dd", "bp", "map"):
        manifest_path = dist_sites_dir / site / "db_manifest.json"
        if not manifest_path.is_file():
            continue
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if site == "map":
                stats[site] = {
                    "places": int(data.get("places_count") or 0),
                    "suttas": int(data.get("suttas_count") or 0),
                }
            else:
                stats[site] = {
                    "episodes": int(data.get("episodes") or 0),
                    "transcribed_episodes": int(data.get("transcribed_episodes") or 0),
                    "terms": int(data.get("terms") or 0),
                }
        except Exception:
            pass
    return stats


def build_offline_bundle(
    dist_sites_dir: Path | str = DIST_SITES_DIR,
    output_dir: Path | str = DIST_OFFLINE_DIR,
    version: Optional[int] = None,
    build_date: Optional[str] = None,
    skip_site_build: bool = False,
    launcher_binaries: Optional[Dict[str, Path]] = None,
    launcher_dir: Path | str = OFFLINE_LAUNCHER_DIR,
    version_file: Optional[Path | str] = None,
) -> Dict[str, object]:
    """
    Packages portal, dd, bp, and map (including word-sync shards) plus cross-platform
    launchers into one uniquely versioned portable universal ZIP (v1, v2, ...),
    .sha256 checksum, and offline_manifest.json.

    Versions only increment when packaged site files, DB content, or launcher
    source code change relative to the Git-tracked offline_version.json file.
    """
    sites_root = Path(dist_sites_dir).resolve()
    out_root = Path(output_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    launcher_root = Path(launcher_dir).resolve()

    _ensure_sites_present(sites_root, skip_site_build=skip_site_build)

    date_str = (build_date or datetime.now().strftime("%Y-%m-%d")).strip()
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
        raise ValueError(f"build_date must use yyyy-mm-dd format, got '{date_str}'")

    version_file_path = _resolve_version_file(out_root, version_file)
    content_sha256 = _compute_offline_content_sha256(sites_root, launcher_root)
    ver, content_changed = _resolve_offline_version(
        out_root,
        version_file_path,
        content_sha256,
        explicit_version=version,
        check_remote=(out_root == DIST_OFFLINE_DIR.resolve()),
    )

    release_tag = f"offline-v{ver}"
    root_folder = f"deeper_dhamma_offline_v{ver}"
    zip_filename = f"{root_folder}.zip"
    zip_path = out_root / zip_filename
    tmp_zip_path = out_root / f"{zip_filename}.tmp"
    sha_path = out_root / f"{zip_filename}.sha256"
    manifest_path = out_root / "offline_manifest.json"
    download_url = f"https://github.com/{OFFLINE_RELEASE_REPO}/releases/download/{release_tag}/{zip_filename}"

    if not content_changed and zip_path.is_file() and sha_path.is_file() and manifest_path.is_file():
        try:
            existing_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            if (
                isinstance(existing_manifest, dict)
                and existing_manifest.get("release_version") == ver
                and existing_manifest.get("content_sha256") == content_sha256
                and existing_manifest.get("filename") == zip_filename
                and existing_manifest.get("sha256") == _sha256_file(zip_path)
            ):
                print(
                    f"[=] Offline bundle v{ver} is already up to date "
                    f"(no file/code changes); reusing {zip_path}"
                )
                return existing_manifest
        except Exception:
            pass

    bins = launcher_binaries if launcher_binaries is not None else compile_go_launchers(launcher_dir=launcher_root)
    py_fallback = launcher_root / "start_deeper_dhamma.py"
    if not py_fallback.is_file():
        raise FileNotFoundError(f"Python fallback launcher missing: {py_fallback}")

    shared_written: Dict[str, str] = {}
    dedup_saved_bytes = 0
    file_count = 0

    try:
        with zipfile.ZipFile(tmp_zip_path, mode="w", allowZip64=True) as zf:
            # 1. Root launchers and readme
            _write_zip_file(zf, Path(bins["windows"]), f"{root_folder}/start_deeper_dhamma_windows.exe", executable=True)
            _write_zip_bytes(
                zf,
                f"{root_folder}/start_deeper_dhamma_macos.app/Contents/Info.plist",
                _MACOS_INFO_PLIST.encode("utf-8"),
                executable=False,
                compress_type=zipfile.ZIP_DEFLATED,
            )
            _write_zip_file(
                zf,
                Path(bins["macos"]),
                f"{root_folder}/start_deeper_dhamma_macos.app/Contents/MacOS/start_deeper_dhamma_macos",
                executable=True,
            )
            _write_zip_file(zf, Path(bins["linux"]), f"{root_folder}/start_deeper_dhamma_linux", executable=True)
            _write_zip_file(zf, py_fallback, f"{root_folder}/start_deeper_dhamma.py", executable=True)
            _write_zip_bytes(
                zf,
                f"{root_folder}/readme_offline.txt",
                _build_readme_text(ver, date_str).encode("utf-8"),
                executable=False,
                compress_type=zipfile.ZIP_DEFLATED,
            )
            file_count += 6

            # 2. Dynamic app/sites.json manifest
            package_sites = _discover_package_sites(sites_root)
            _write_zip_bytes(
                zf,
                f"{root_folder}/app/sites.json",
                _build_sites_manifest_bytes(sites_root, package_sites),
                executable=False,
                compress_type=zipfile.ZIP_DEFLATED,
            )
            file_count += 1

            # 3. Sites & deduplicated shared assets
            for site in package_sites:
                site_dir = sites_root / site
                for src_path in sorted(p for p in site_dir.rglob("*") if p.is_file()):
                    rel_posix = src_path.relative_to(site_dir).as_posix()
                    if rel_posix in EXCLUDED_WEB_HOST_FILES:
                        continue
                    if site == "portal" and any(rel_posix.startswith(pfx) for pfx in EXCLUDED_PORTAL_PREFIXES):
                        continue

                    if _is_shared_rel_path(rel_posix):
                        file_sha = _sha256_file(src_path)
                        if rel_posix in shared_written:
                            if shared_written[rel_posix] == file_sha:
                                dedup_saved_bytes += src_path.stat().st_size
                                continue
                            # Rare differing asset: keep site-specific override
                            _write_zip_file(zf, src_path, f"{root_folder}/app/{site}/{rel_posix}")
                            file_count += 1
                            continue
                        shared_written[rel_posix] = file_sha
                        _write_zip_file(zf, src_path, f"{root_folder}/app/shared/{rel_posix}")
                        file_count += 1
                        continue

                    if rel_posix == "index.html":
                        raw_html = src_path.read_text(encoding="utf-8")
                        transformed = _transform_offline_html(raw_html, is_portal=(site == "portal")).encode("utf-8")
                        _write_zip_bytes(
                            zf,
                            f"{root_folder}/app/{site}/index.html",
                            transformed,
                            executable=False,
                            compress_type=zipfile.ZIP_DEFLATED,
                        )
                        file_count += 1
                        continue

                    _write_zip_file(zf, src_path, f"{root_folder}/app/{site}/{rel_posix}")
                    file_count += 1

        os.replace(tmp_zip_path, zip_path)
    except Exception:
        if tmp_zip_path.exists():
            try:
                tmp_zip_path.unlink()
            except OSError:
                pass
        raise

    zip_size = zip_path.stat().st_size
    zip_sha = _sha256_file(zip_path)
    sha_path.write_text(f"{zip_sha}  {zip_filename}\n", encoding="utf-8", newline="\n")

    manifest = {
        "format": "offline_portable_v1",
        "version": int(time.time()),
        "release_version": ver,
        "build_date": date_str,
        "filename": zip_filename,
        "release_repo": OFFLINE_RELEASE_REPO,
        "release_tag": release_tag,
        "download_url": download_url,
        "size_bytes": zip_size,
        "dedup_saved_bytes": dedup_saved_bytes,
        "file_count": file_count,
        "content_sha256": content_sha256,
        "sha256": zip_sha,
        "sites": _load_site_stats(sites_root),
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    _save_version_state(version_file_path, ver, release_tag, content_sha256, date_str)
    _prune_old_offline_artifacts(out_root, keep_zip_filename=zip_filename)

    size_mb = zip_size / (1024 * 1024)
    saved_mb = dedup_saved_bytes / (1024 * 1024)
    print("\n" + "=" * 72)
    print(f"Deeper Dhamma — Offline Universal Bundle Built (v{ver})")
    print("=" * 72)
    print(f"[*] Archive:      {zip_path} ({size_mb:.1f} MB, {file_count} files)")
    print(f"[*] Release Tag:  {release_tag}")
    print(f"[*] Download URL: {download_url}")
    print(f"[*] Content SHA:  {content_sha256}")
    print(f"[*] Version File: {version_file_path}")
    print(f"[*] Dedup saved:  {saved_mb:.1f} MB (shared fonts, icons, sources, SQLite WASM)")
    print(f"[*] SHA-256:      {zip_sha}")
    print(f"[*] Checksum:     {sha_path}")
    print(f"[*] Manifest:     {manifest_path}")
    print("-" * 72)
    print("Manual publish commands (after local verification):")
    print("  Offline release only:       python main.py offline --deploy")
    print("  All sites + offline bundle: python main.py web --site all --deploy")
    print("=" * 72 + "\n")
    return manifest


def deploy_offline_release(
    output_dir: Path | str = DIST_OFFLINE_DIR,
    repo: str = OFFLINE_RELEASE_REPO,
) -> Dict[str, object]:
    """
    Publishes or updates the built versioned offline universal ZIP and .sha256
    checksum on GitHub Releases using the 'gh' CLI. Assets are uploaded with
    their exact versioned filename (no renaming/label syntax).
    """
    gh_exe = shutil.which("gh")
    if not gh_exe:
        raise RuntimeError(
            "GitHub CLI ('gh') was not found on PATH; cannot publish offline release."
        )

    out_root = Path(output_dir).resolve()
    manifest_path = out_root / "offline_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(
            f"Offline manifest not found at {manifest_path}. Run `python main.py offline --build` first."
        )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    zip_filename = str(manifest["filename"])
    zip_path = out_root / zip_filename
    sha_path = out_root / f"{zip_filename}.sha256"
    if not zip_path.is_file():
        raise FileNotFoundError(f"Offline archive not found at {zip_path}.")
    if not sha_path.is_file():
        raise FileNotFoundError(f"Offline checksum not found at {sha_path}.")

    build_date = str(manifest.get("build_date") or "").strip()
    raw_ver = manifest.get("release_version")
    ver_label = f"v{int(raw_ver)}" if raw_ver is not None else ""
    release_tag = str(manifest.get("release_tag") or (f"offline-{ver_label}" if ver_label else f"offline-{build_date}")).strip()
    sha256 = str(manifest.get("sha256") or "").strip()
    size_bytes = int(manifest.get("size_bytes") or zip_path.stat().st_size)
    size_mb = size_bytes / (1024 * 1024)
    download_url = f"https://github.com/{repo}/releases/download/{release_tag}/{zip_filename}"

    if ver_label and build_date:
        title = f"Deeper Dhamma Offline App {ver_label} ({build_date})"
    elif ver_label:
        title = f"Deeper Dhamma Offline App {ver_label}"
    elif build_date:
        title = f"Deeper Dhamma Offline App ({build_date})"
    else:
        title = "Deeper Dhamma Offline App"

    notes = (
        f"Full portable offline suite (Portal, Deeper Dhamma, BSWA Podcast, Ancient India Map).\n\n"
        f"- **Version:** {ver_label or release_tag}\n"
        f"- **Build date:** {build_date or 'latest'}\n"
        f"- **File:** `{zip_filename}` ({size_mb:.1f} MB)\n"
        f"- **SHA-256:** `{sha256}`\n\n"
        f"### Quick start\n"
        f"1. Extract (unzip) the entire archive to a normal folder or USB drive.\n"
        f"2. Open the launcher for your OS (`start_deeper_dhamma_windows.exe`, "
        f"`start_deeper_dhamma_macos.app`, `start_deeper_dhamma_linux`, or `start_deeper_dhamma.py`).\n"
        f"3. Your default browser opens the Portal automatically."
    )

    view_proc = subprocess.run(
        [gh_exe, "release", "view", release_tag, "--repo", repo],
        capture_output=True,
        text=True,
    )
    if view_proc.returncode == 0:
        action = "updated"
        cmds = [
            [gh_exe, "release", "upload", release_tag, str(zip_path), str(sha_path), "--repo", repo, "--clobber"],
            [gh_exe, "release", "edit", release_tag, "--repo", repo, "--latest", "--title", title, "--notes", notes],
        ]
    else:
        action = "created"
        cmds = [
            [
                gh_exe, "release", "create", release_tag, str(zip_path), str(sha_path),
                "--repo", repo, "--latest", "--title", title, "--notes", notes,
            ],
        ]

    for cmd in cmds:
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            details = "\n".join(part.strip() for part in (proc.stdout, proc.stderr) if part and part.strip())
            raise RuntimeError(f"GitHub release command failed ({' '.join(cmd[:3])}):\n{details}")

    print("\n" + "=" * 72)
    print(f"Deeper Dhamma — Offline GitHub Release {action.title()}")
    print("=" * 72)
    print(f"[*] Repository:   {repo}")
    print(f"[*] Release Tag:  {release_tag}")
    print(f"[*] Asset:        {zip_filename} ({size_mb:.1f} MB)")
    print(f"[*] SHA-256:      {sha256}")
    print(f"[*] Download URL: {download_url}")
    print("=" * 72 + "\n")

    return {
        "action": action,
        "release_tag": release_tag,
        "repo": repo,
        "filename": zip_filename,
        "download_url": download_url,
        "sha256": sha256,
    }


def _find_latest_offline_zip(output_dir: Path) -> Path:
    manifest_path = output_dir / "offline_manifest.json"
    if manifest_path.is_file():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            fname = str((data or {}).get("filename") or "").strip()
            if fname and (output_dir / fname).is_file():
                return output_dir / fname
        except Exception:
            pass

    versioned = []
    for p in output_dir.glob("deeper_dhamma_offline_v*.zip"):
        m = _VERSION_ZIP_RE.match(p.name)
        if m:
            versioned.append((int(m.group(1)), p))
    if versioned:
        versioned.sort(key=lambda pair: pair[0], reverse=True)
        return versioned[0][1]

    candidates = sorted(
        output_dir.glob("deeper_dhamma_offline_*.zip"),
        key=lambda p: (p.name, p.stat().st_mtime),
        reverse=True,
    )
    if not candidates:
        raise FileNotFoundError(
            f"No offline bundle ZIP found in {output_dir}. Run `python main.py offline --build` first."
        )
    return candidates[0]


def _resolve_zip_sha256(out_root: Path, zip_path: Path) -> str:
    manifest_path = out_root / "offline_manifest.json"
    if manifest_path.is_file():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("filename") == zip_path.name and data.get("sha256"):
                return str(data["sha256"]).strip()
        except Exception:
            pass
    return _sha256_file(zip_path)


def run_offline_bundle(
    output_dir: Path | str = DIST_OFFLINE_DIR,
    port: int = DEFAULT_WEB_PORT,
    no_browser: bool = False,
) -> None:
    """
    Extracts the newest built offline ZIP into <output_dir>/_preview_extracted
    (reusing an already-extracted copy when its SHA-256 matches) and starts the
    native launcher for the current OS (or Python fallback).
    """
    out_root = Path(output_dir).resolve()
    zip_path = _find_latest_offline_zip(out_root)
    extract_root = out_root / "_preview_extracted"
    stamp_path = extract_root / ".extracted_sha256"
    zip_sha = _resolve_zip_sha256(out_root, zip_path)

    existing_dirs = [p for p in extract_root.iterdir() if p.is_dir()] if extract_root.is_dir() else []
    cached_sha = stamp_path.read_text(encoding="utf-8").strip() if stamp_path.is_file() else ""

    if cached_sha and cached_sha == zip_sha and existing_dirs:
        bundle_dir = existing_dirs[0]
        print(f"[*] Reusing extracted preview in {extract_root}", flush=True)
    else:
        if extract_root.exists():
            try:
                shutil.rmtree(extract_root)
            except (PermissionError, OSError) as exc:
                raise RuntimeError(
                    "A previous offline preview launcher is still running in the system tray. "
                    "Right-click its tray icon -> 'Quit Deeper Dhamma', then re-run."
                ) from exc
        extract_root.mkdir(parents=True, exist_ok=True)

        print(f"[*] Extracting {zip_path.name} -> {extract_root} ...", flush=True)
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_root)

        bundle_dirs = [p for p in extract_root.iterdir() if p.is_dir()]
        if not bundle_dirs:
            raise RuntimeError(f"Extracted archive {zip_path} is empty.")
        bundle_dir = bundle_dirs[0]
        stamp_path.write_text(f"{zip_sha}\n", encoding="utf-8", newline="\n")
        print(f"[✓] Extracted -> {bundle_dir}", flush=True)

    if sys.platform == "win32":
        launcher_cmd = [str(bundle_dir / "start_deeper_dhamma_windows.exe")]
    elif sys.platform == "darwin":
        mac_bin = bundle_dir / "start_deeper_dhamma_macos.app" / "Contents" / "MacOS" / "start_deeper_dhamma_macos"
        mac_bin.chmod(0o755)
        launcher_cmd = [str(mac_bin)]
    elif sys.platform.startswith("linux"):
        lin_bin = bundle_dir / "start_deeper_dhamma_linux"
        lin_bin.chmod(0o755)
        launcher_cmd = [str(lin_bin)]
    else:
        launcher_cmd = [sys.executable, str(bundle_dir / "start_deeper_dhamma.py")]

    launcher_cmd += ["--port", str(int(port))]
    if no_browser:
        launcher_cmd.append("--no-browser")

    launcher_name = Path(launcher_cmd[0]).name
    print(f"[*] Launching {launcher_name} (running in system tray / browser)...", flush=True)
    print(
        "[*] Stop via tray icon -> 'Quit Deeper Dhamma', Portal -> 'Stop Offline Server', or Ctrl+C.",
        flush=True,
    )
    try:
        subprocess.run(launcher_cmd, cwd=str(bundle_dir), check=False)
    except KeyboardInterrupt:
        print("\nStopped offline bundle preview.", flush=True)
