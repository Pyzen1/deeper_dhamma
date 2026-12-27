"""Hermetic tests for the portable universal offline app bundle and launchers."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import queue
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile

import pytest

from deeper_dhamma.config import OFFLINE_LAUNCHER_DIR
from deeper_dhamma.export_web import export_portal_site
from deeper_dhamma.offline_bundle import (
    build_offline_bundle,
    compile_go_launchers,
    deploy_offline_release,
)


def _make_synthetic_sites(root: Path) -> Path:
    sites = root / "dist_sites"
    shared_font = b"wOF2" + b"FONT" * 64
    shared_icon = b"<svg xmlns='http://www.w3.org/2000/svg'></svg>"
    shared_wasm = b"\x00asm\x01\x00\x00\x00" + b"\x00" * 64
    shared_js = b"console.log('sqlite3');\n"
    shared_pdf = b"%PDF-1.4\n%fake\n"

    html_tpl = (
        "<!DOCTYPE html>\n<html>\n<head>\n"
        '  <meta charset="UTF-8">\n'
        '  <link rel="preconnect" href="https://fonts.googleapis.com">\n'
        '  <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans&display=swap" rel="stylesheet">\n'
        "  <title>{title}</title>\n"
        "</head>\n<body><h1>{title}</h1></body></html>\n"
    )

    for site in ("portal", "dd", "bp", "map"):
        sdir = sites / site
        (sdir / "icons").mkdir(parents=True)
        (sdir / "fonts").mkdir(parents=True)
        (sdir / "index.html").write_text(html_tpl.format(title=f"Site {site}"), encoding="utf-8")
        if site == "portal":
            (sdir / "index.html").write_text(
                html_tpl.format(title=f"Site {site}").replace(
                    "</body>",
                    '  <section id="portal-offline-download"><a href="https://example.com">Download</a></section>\n</body>',
                ),
                encoding="utf-8",
            )
            (sdir / "download").mkdir(parents=True)
            (sdir / "download" / "index.html").write_text("<html>redirect</html>", encoding="utf-8")
        (sdir / "404.html").write_text("404", encoding="utf-8")
        (sdir / "CNAME").write_text(f"{site}.example.com\n", encoding="utf-8")
        (sdir / ".nojekyll").write_text("", encoding="utf-8")
        (sdir / "svc_worker.js").write_text("// sw\n", encoding="utf-8")
        (sdir / "icons" / "app_icon.svg").write_bytes(shared_icon)
        (sdir / "fonts" / "material_symbols_outlined.woff2").write_bytes(shared_font)
        if site != "portal":
            (sdir / "sqlite3.wasm").write_bytes(shared_wasm)
            (sdir / "sqlite3.js").write_bytes(shared_js)
        if site in ("dd", "bp"):
            (sdir / "sources").mkdir(parents=True)
            (sdir / "sources" / "sample.pdf").write_bytes(shared_pdf)
            (sdir / "db_manifest.json").write_text(
                json.dumps({"episodes": 10, "transcribed_episodes": 8, "terms": 50}),
                encoding="utf-8",
            )
            (sdir / "core.db.gz").write_bytes(b"\x1f\x8b" + b"core-" + site.encode())
            (sdir / "talks_1.db.gz").write_bytes(b"\x1f\x8b" + b"talks-" + site.encode())
            (sdir / "words_1.db.gz").write_bytes(b"\x1f\x8b" + b"words-" + site.encode())
        elif site == "map":
            (sdir / "db_manifest.json").write_text(
                json.dumps({"places_count": 210, "suttas_count": 1848}),
                encoding="utf-8",
            )
            (sdir / "buddha_map.db.gz").write_bytes(b"\x1f\x8bmap")
    return sites


def _wait_for_ports_from_proc(proc: subprocess.Popen, timeout: float = 10.0) -> dict:
    line_queue: queue.Queue[str | None] = queue.Queue()

    def _reader() -> None:
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                line_queue.put(line)
        finally:
            line_queue.put(None)

    t = threading.Thread(target=_reader, daemon=True)
    t.start()

    deadline = time.monotonic() + timeout
    lines = []
    portal_url = None
    while time.monotonic() < deadline:
        remaining = max(0.05, deadline - time.monotonic())
        try:
            line = line_queue.get(timeout=remaining)
        except queue.Empty:
            break
        if line is None:
            err = proc.stderr.read() if proc.stderr else ""
            raise AssertionError(f"Launcher exited early ({proc.poll()}): {''.join(lines)} {err}")
        lines.append(line)
        m = re.search(r"Portal:\s+(http://127\.0\.0\.1:\d+/)", line)
        if m:
            portal_url = m.group(1)
            break
    assert portal_url, f"Did not see Portal URL in launcher output: {''.join(lines)}"
    with urllib.request.urlopen(portal_url + "__health", timeout=5) as resp:
        assert resp.status == 200
        return json.loads(resp.read().decode("utf-8"))


def _verify_running_launcher(proc: subprocess.Popen, expected_sites: tuple[str, ...] = ("portal", "dd", "bp", "map")) -> None:
    health = _wait_for_ports_from_proc(proc)
    assert health["status"] == "ok"
    assert health["offlineLocal"] is True
    assert health["primary"] == "portal"
    ports = health["ports"]
    assert set(ports.keys()) == set(expected_sites)

    portal_base = f"http://127.0.0.1:{ports['portal']}"

    # Runtime JS contract (flat + structured dynamic site maps)
    with urllib.request.urlopen(f"{portal_base}/__offline_runtime.js", timeout=5) as resp:
        assert resp.status == 200
        assert "javascript" in resp.headers.get("Content-Type", "")
        body = resp.read().decode("utf-8")
    assert body.startswith("window.__OFFLINE_RUNTIME__ = ")
    rt = json.loads(body[len("window.__OFFLINE_RUNTIME__ = ") :].rstrip(";\n "))
    assert rt["offlineLocal"] is True
    assert rt["primary"] == "portal"
    for code in expected_sites:
        expected_url = f"http://127.0.0.1:{ports[code]}/"
        assert rt[f"{code}Url"] == expected_url
        assert rt["urls"][code] == expected_url
        assert rt["ports"][code] == ports[code]
        assert rt["sites"][code]["url"] == expected_url
    token = rt["shutdownToken"]
    assert len(token) == 32

    # All discovered site indexes reachable
    for code in expected_sites:
        base = f"http://127.0.0.1:{ports[code]}"
        with urllib.request.urlopen(f"{base}/", timeout=5) as resp:
            assert resp.status == 200
            html = resp.read().decode("utf-8")
        assert f"Site {code}" in html
        assert "./__offline_runtime.js" in html

    dd_base = f"http://127.0.0.1:{ports['dd']}"

    # Shared-asset fallback + MIME + HTTP 206 Range support
    req_wasm = urllib.request.Request(f"{dd_base}/sqlite3.wasm")
    with urllib.request.urlopen(req_wasm, timeout=5) as resp:
        assert resp.status == 200
        assert resp.headers.get("Content-Type", "").startswith("application/wasm")
        assert resp.read().startswith(b"\x00asm")

    req_range = urllib.request.Request(
        f"{dd_base}/fonts/material_symbols_outlined.woff2",
        headers={"Range": "bytes=0-7"},
    )
    with urllib.request.urlopen(req_range, timeout=5) as resp:
        assert resp.status == 206
        assert resp.headers.get("Content-Range", "").startswith("bytes 0-7/")
        assert resp.read() == b"wOF2FONT"

    # Tokenized shutdown rejects bad token (403)
    bad_req = urllib.request.Request(
        f"{portal_base}/__shutdown",
        data=b"{}",
        method="POST",
        headers={"Content-Type": "application/json", "X-Offline-Token": "wrong-token"},
    )
    with pytest.raises(urllib.error.HTTPError) as exc_info:
        urllib.request.urlopen(bad_req, timeout=5)
    assert exc_info.value.code == 403

    # Tokenized shutdown succeeds with valid token and stops process cleanly
    ok_req = urllib.request.Request(
        f"{portal_base}/__shutdown",
        data=json.dumps({"token": token}).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "X-Offline-Token": token},
    )
    with urllib.request.urlopen(ok_req, timeout=5) as resp:
        assert resp.status == 200
        assert json.loads(resp.read().decode("utf-8"))["status"] == "stopping"

    exit_code = proc.wait(timeout=8)
    assert exit_code == 0


@pytest.fixture(scope="module")
def compiled_launchers(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    out_dir = tmp_path_factory.mktemp("launcher_bins")
    return compile_go_launchers(launcher_dir=OFFLINE_LAUNCHER_DIR, out_bin_dir=out_dir, force=True)


def test_compile_go_launchers_and_universal_macho(compiled_launchers: dict[str, Path]):
    win_bin = compiled_launchers["windows"].read_bytes()
    lin_bin = compiled_launchers["linux"].read_bytes()
    mac_bin = compiled_launchers["macos"].read_bytes()

    assert win_bin[:2] == b"MZ"
    assert lin_bin[:4] == b"\x7fELF"

    # Validate big-endian Fat Mach-O universal binary header and 16384-byte alignment
    fat_magic, nfat_arch = struct.unpack_from(">II", mac_bin, 0)
    assert fat_magic == 0xCAFEBABE
    assert nfat_arch == 2

    cputypes = set()
    for i in range(nfat_arch):
        cputype, _cpusub, offset, size, align = struct.unpack_from(">IIIII", mac_bin, 8 + i * 20)
        cputypes.add(cputype)
        assert align == 14
        assert offset % (1 << 14) == 0
        assert mac_bin[offset : offset + 4] == b"\xcf\xfa\xed\xfe"
        assert offset + size <= len(mac_bin)

    assert 0x01000007 in cputypes  # CPU_TYPE_X86_64
    assert 0x0100000C in cputypes  # CPU_TYPE_ARM64


def test_build_offline_bundle_layout_dedup_and_permissions(
    tmp_path: Path,
    compiled_launchers: dict[str, Path],
):
    sites = _make_synthetic_sites(tmp_path)
    out_dir = tmp_path / "dist_offline"
    manifest = build_offline_bundle(
        dist_sites_dir=sites,
        output_dir=out_dir,
        build_date="2026-12-26",
        skip_site_build=True,
        launcher_binaries=compiled_launchers,
    )

    zip_path = out_dir / "deeper_dhamma_offline_v1.zip"
    sha_path = out_dir / "deeper_dhamma_offline_v1.zip.sha256"
    manifest_path = out_dir / "offline_manifest.json"
    assert zip_path.is_file()
    assert sha_path.is_file()
    assert manifest_path.is_file()

    expected_sha = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    assert manifest["release_version"] == 1
    assert manifest["release_tag"] == "offline-v1"
    assert manifest["download_url"] == (
        "https://github.com/Pyzen1/deeper_dhamma/releases/download/offline-v1/deeper_dhamma_offline_v1.zip"
    )
    assert manifest["sha256"] == expected_sha
    assert manifest["dedup_saved_bytes"] > 0
    assert sha_path.read_text(encoding="utf-8").strip() == f"{expected_sha}  {zip_path.name}"

    prefix = "deeper_dhamma_offline_v1/"
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        assert f"{prefix}start_deeper_dhamma_windows.exe" in names
        assert f"{prefix}start_deeper_dhamma_macos.app/Contents/Info.plist" in names
        assert f"{prefix}start_deeper_dhamma_macos.app/Contents/MacOS/start_deeper_dhamma_macos" in names
        assert f"{prefix}start_deeper_dhamma_linux" in names
        assert f"{prefix}start_deeper_dhamma.py" in names
        assert f"{prefix}readme_offline.txt" in names
        assert f"{prefix}app/sites.json" in names
        sites_meta = json.loads(zf.read(f"{prefix}app/sites.json").decode("utf-8"))
        assert sites_meta["primary"] == "portal"
        assert [s["code"] for s in sites_meta["sites"]] == ["portal", "dd", "bp", "map"]

        # Evergreen /download/ redirect page and online download card are online-portal-only
        assert f"{prefix}app/portal/download/index.html" not in names
        assert "portal-offline-download" not in zf.read(f"{prefix}app/portal/index.html").decode("utf-8")

        # Shared assets deduplicated into app/shared/
        assert f"{prefix}app/shared/sqlite3.wasm" in names
        assert f"{prefix}app/shared/sqlite3.js" in names
        assert f"{prefix}app/shared/fonts/material_symbols_outlined.woff2" in names
        assert f"{prefix}app/shared/icons/app_icon.svg" in names
        assert f"{prefix}app/shared/sources/sample.pdf" in names
        assert f"{prefix}app/dd/sqlite3.wasm" not in names
        assert f"{prefix}app/bp/sources/sample.pdf" not in names

        # Web-host-only files excluded
        for site in ("portal", "dd", "bp", "map"):
            assert f"{prefix}app/{site}/CNAME" not in names
            assert f"{prefix}app/{site}/.nojekyll" not in names
            assert f"{prefix}app/{site}/svc_worker.js" not in names
            assert f"{prefix}app/{site}/404.html" not in names
            html = zf.read(f"{prefix}app/{site}/index.html").decode("utf-8")
            assert '<script src="./__offline_runtime.js"></script>' in html
            assert "fonts.googleapis.com" not in html

        # POSIX executable bits preserved
        for exec_name in (
            f"{prefix}start_deeper_dhamma_linux",
            f"{prefix}start_deeper_dhamma.py",
            f"{prefix}start_deeper_dhamma_macos.app/Contents/MacOS/start_deeper_dhamma_macos",
        ):
            zi = zf.getinfo(exec_name)
            assert zi.create_system == 3
            assert (zi.external_attr >> 16) == 0o100755

        # Already-compressed assets stored without double compression
        assert zf.getinfo(f"{prefix}app/dd/core.db.gz").compress_type == zipfile.ZIP_STORED

    # Version state file is written with release_version=1 and content_sha256
    version_file = out_dir / "offline_version.json"
    assert version_file.is_file()
    v_state = json.loads(version_file.read_text(encoding="utf-8"))
    assert v_state["release_version"] == 1
    assert v_state["content_sha256"] == manifest["content_sha256"]

    # Unchanged rebuild (even if ephemeral ?v= / db_manifest version timestamps change) stays at v1
    dd_manifest_path = sites / "dd" / "db_manifest.json"
    dd_m = json.loads(dd_manifest_path.read_text(encoding="utf-8"))
    dd_m["version"] = 9999999999
    dd_manifest_path.write_text(json.dumps(dd_m), encoding="utf-8")
    manifest_same = build_offline_bundle(
        dist_sites_dir=sites,
        output_dir=out_dir,
        build_date="2026-12-27",
        skip_site_build=True,
        launcher_binaries=compiled_launchers,
    )
    assert manifest_same["release_version"] == 1
    assert manifest_same["release_tag"] == "offline-v1"
    assert manifest_same["sha256"] == expected_sha

    # Deleting local ZIP on a fresh machine with offline_version.json intact still rebuilds v1
    zip_path.unlink()
    manifest_rebuilt_v1 = build_offline_bundle(
        dist_sites_dir=sites,
        output_dir=out_dir,
        build_date="2026-12-27",
        skip_site_build=True,
        launcher_binaries=compiled_launchers,
    )
    assert manifest_rebuilt_v1["release_version"] == 1
    assert manifest_rebuilt_v1["filename"] == "deeper_dhamma_offline_v1.zip"
    assert (out_dir / "deeper_dhamma_offline_v1.zip").is_file()

    # Modifying actual packaged content increments cleanly to v2 and prunes v1 locally
    dd_idx = sites / "dd" / "index.html"
    dd_idx.write_text(dd_idx.read_text(encoding="utf-8").replace("Site dd", "Site dd updated"), encoding="utf-8")
    manifest_v2 = build_offline_bundle(
        dist_sites_dir=sites,
        output_dir=out_dir,
        build_date="2026-12-26",
        skip_site_build=True,
        launcher_binaries=compiled_launchers,
    )
    assert manifest_v2["release_version"] == 2
    assert manifest_v2["release_tag"] == "offline-v2"
    assert manifest_v2["filename"] == "deeper_dhamma_offline_v2.zip"
    assert json.loads(version_file.read_text(encoding="utf-8"))["release_version"] == 2
    assert (out_dir / "deeper_dhamma_offline_v2.zip").is_file()
    assert not (out_dir / "deeper_dhamma_offline_v1.zip").exists()
    assert not (out_dir / "deeper_dhamma_offline_v1.zip.sha256").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows executable end-to-end test")
def test_compiled_windows_launcher_end_to_end(
    tmp_path: Path,
    compiled_launchers: dict[str, Path],
):
    sites = _make_synthetic_sites(tmp_path)
    # Add an extra dynamic subsite ('all') to prove zero-recompilation extensibility
    extra = sites / "all"
    extra.mkdir()
    (extra / "index.html").write_text("<html><head></head><body><h1>Site all</h1></body></html>\n", encoding="utf-8")
    out_dir = tmp_path / "dist_offline"
    build_offline_bundle(
        dist_sites_dir=sites,
        output_dir=out_dir,
        build_date="2026-12-26",
        skip_site_build=True,
        launcher_binaries=compiled_launchers,
    )
    extract_dir = tmp_path / "extracted"
    with zipfile.ZipFile(out_dir / "deeper_dhamma_offline_v1.zip", "r") as zf:
        zf.extractall(extract_dir)
    bundle_dir = extract_dir / "deeper_dhamma_offline_v1"
    exe_path = bundle_dir / "start_deeper_dhamma_windows.exe"

    # Intentionally omit --no-tray to verify Win32 system tray icon initializes & cleans up cleanly
    proc = subprocess.Popen(
        [str(exe_path), "--no-browser", "--port", "0"],
        cwd=str(bundle_dir),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _verify_running_launcher(proc, expected_sites=("portal", "dd", "bp", "map", "all"))
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)


@pytest.mark.skipif(sys.platform != "win32", reason="Windows executable guard test")
def test_launcher_unextracted_zip_guard(
    tmp_path: Path,
    compiled_launchers: dict[str, Path],
):
    lonely_dir = tmp_path / "lonely"
    lonely_dir.mkdir()
    exe_copy = lonely_dir / "start_deeper_dhamma_windows.exe"
    exe_copy.write_bytes(compiled_launchers["windows"].read_bytes())

    proc = subprocess.run(
        [str(exe_copy), "--no-browser"],
        cwd=str(lonely_dir),
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert proc.returncode != 0
    combined = (proc.stdout + proc.stderr).lower()
    assert "extract" in combined and "unzip" in combined


def test_python_fallback_launcher_end_to_end(
    tmp_path: Path,
    compiled_launchers: dict[str, Path],
):
    sites = _make_synthetic_sites(tmp_path)
    extra = sites / "all"
    extra.mkdir()
    (extra / "index.html").write_text("<html><head></head><body><h1>Site all</h1></body></html>\n", encoding="utf-8")
    out_dir = tmp_path / "dist_offline"
    build_offline_bundle(
        dist_sites_dir=sites,
        output_dir=out_dir,
        build_date="2026-12-26",
        skip_site_build=True,
        launcher_binaries=compiled_launchers,
    )
    extract_dir = tmp_path / "extracted_py"
    with zipfile.ZipFile(out_dir / "deeper_dhamma_offline_v1.zip", "r") as zf:
        zf.extractall(extract_dir)
    bundle_dir = extract_dir / "deeper_dhamma_offline_v1"
    py_path = bundle_dir / "start_deeper_dhamma.py"

    proc = subprocess.Popen(
        [sys.executable, "-u", str(py_path), "--no-browser", "--no-tray", "--port", "0"],
        cwd=str(bundle_dir),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        _verify_running_launcher(proc, expected_sites=("portal", "dd", "bp", "map", "all"))
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)


def test_portal_export_offline_download_section(tmp_path: Path):
    manifest_file = tmp_path / "offline_manifest.json"
    fake_sha = "a" * 64
    dl_url = "https://github.com/Pyzen1/deeper_dhamma/releases/download/offline-v1/deeper_dhamma_offline_v1.zip"
    manifest_file.write_text(
        json.dumps(
            {
                "release_version": 1,
                "release_tag": "offline-v1",
                "filename": "deeper_dhamma_offline_v1.zip",
                "build_date": "2026-12-26",
                "download_url": dl_url,
                "size_bytes": 464 * 1024 * 1024,
                "sha256": fake_sha,
            }
        ),
        encoding="utf-8",
    )
    portal_out = tmp_path / "portal"
    export_portal_site(
        output_dir=portal_out,
        dd_dir=tmp_path / "dd",
        bp_dir=tmp_path / "bp",
        map_dir=tmp_path / "map",
        offline_manifest_path=manifest_file,
    )
    html = (portal_out / "index.html").read_text(encoding="utf-8")
    assert 'id="portal-offline-download"' in html
    assert 'id="portal-offline-download-btn"' in html
    assert 'id="portal-offline-local-bar"' in html
    assert "v1 • 464 MB ZIP • 2026-12-26" in html
    assert dl_url in html
    assert fake_sha in html
    assert "downloadSection.hidden = true" in html
    assert "btn-stop-offline-server" in html
    assert (portal_out / "fonts" / "plus_jakarta_sans_latin.woff2").is_file()
    assert (portal_out / "fonts" / "cinzel_latin.woff2").is_file()

    redirect_html = (portal_out / "download" / "index.html").read_text(encoding="utf-8")
    assert dl_url in redirect_html
    assert "deeper_dhamma_offline_v1.zip" in redirect_html
    assert fake_sha in redirect_html


def test_deploy_offline_release_create_and_clobber_update(tmp_path: Path, monkeypatch):
    from types import SimpleNamespace
    import deeper_dhamma.offline_bundle as ob

    out_dir = tmp_path / "dist_offline"
    out_dir.mkdir()
    zip_name = "deeper_dhamma_offline_v1.zip"
    zip_path = out_dir / zip_name
    sha_path = out_dir / f"{zip_name}.sha256"
    manifest_path = out_dir / "offline_manifest.json"
    dl_url = "https://github.com/Pyzen1/deeper_dhamma/releases/download/offline-v1/deeper_dhamma_offline_v1.zip"

    zip_path.write_bytes(b"PK\x05\x06" + b"\x00" * 18)
    sha_val = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    sha_path.write_text(f"{sha_val}  {zip_name}\n", encoding="utf-8")
    manifest_path.write_text(
        json.dumps(
            {
                "release_version": 1,
                "build_date": "2026-12-26",
                "filename": zip_name,
                "release_tag": "offline-v1",
                "download_url": dl_url,
                "size_bytes": 458 * 1024 * 1024,
                "sha256": sha_val,
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(ob.shutil, "which", lambda name: "/usr/bin/gh" if name == "gh" else None)

    # Case 1: release tag does not exist -> gh release create (exact versioned filename, no # suffix)
    calls_create = []

    def fake_run_create(cmd, capture_output=True, text=True):
        calls_create.append(cmd)
        if cmd[1:3] == ["release", "view"]:
            return SimpleNamespace(returncode=1, stdout="", stderr="release not found")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(ob.subprocess, "run", fake_run_create)
    res_create = deploy_offline_release(output_dir=out_dir)
    assert res_create["action"] == "created"
    assert res_create["release_tag"] == "offline-v1"
    assert res_create["download_url"] == dl_url
    assert len(calls_create) == 2
    assert calls_create[1][1:4] == ["release", "create", "offline-v1"]
    assert str(zip_path) in calls_create[1]
    assert not any(arg.endswith((".zip", ".sha256")) and "#" in arg for arg in calls_create[1])
    assert str(sha_path) in calls_create[1]
    assert calls_create[1][4:6] == [str(zip_path), str(sha_path)]
    assert "--latest" in calls_create[1]

    # Case 2: release tag already exists -> gh release upload --clobber + gh release edit
    calls_update = []

    def fake_run_update(cmd, capture_output=True, text=True):
        calls_update.append(cmd)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(ob.subprocess, "run", fake_run_update)
    res_update = deploy_offline_release(output_dir=out_dir)
    assert res_update["action"] == "updated"
    assert len(calls_update) == 3
    assert calls_update[1][1:4] == ["release", "upload", "offline-v1"]
    assert str(zip_path) in calls_update[1]
    assert "--clobber" in calls_update[1]
    assert calls_update[2][1:4] == ["release", "edit", "offline-v1"]
    assert "--latest" in calls_update[2]

    # Case 3: missing gh CLI raises RuntimeError
    monkeypatch.setattr(ob.shutil, "which", lambda name: None)
    with pytest.raises(RuntimeError, match="gh"):
        deploy_offline_release(output_dir=out_dir)

    # Case 4: missing manifest raises FileNotFoundError
    monkeypatch.setattr(ob.shutil, "which", lambda name: "/usr/bin/gh")
    with pytest.raises(FileNotFoundError, match="offline_manifest.json"):
        deploy_offline_release(output_dir=tmp_path / "empty_offline")
