#!/usr/bin/env python3
"""
Deeper Dhamma — Zero-Dependency Python Offline Local App Launcher

Fallback launcher for platforms without a prebuilt native binary (e.g., ARM Linux,
Raspberry Pi, or users who prefer to inspect and run source code directly).
Serves portal, dd, bp, and map on 4 isolated localhost ports with RFC 7233 Range
support, transparent app/shared/ fallback, and tokenized shutdown.
"""

from __future__ import annotations

import argparse
import hmac
import http.server
import json
import mimetypes
import os
import posixpath
import secrets
import signal
import socket
import sys
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

REQUIRED_SITE_INDEXES = (
    ("portal", "index.html"),
    ("dd", "index.html"),
    ("bp", "index.html"),
    ("map", "index.html"),
)

CONTENT_TYPES = {
    ".db.gz": "application/octet-stream",
    ".db": "application/octet-stream",
    ".gz": "application/octet-stream",
    ".wasm": "application/wasm",
    ".json": "application/json; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".pdf": "application/pdf",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".txt": "text/plain; charset=utf-8",
}


def has_all_site_indexes(app_dir: Path) -> bool:
    return all((app_dir / site / idx).is_file() for site, idx in REQUIRED_SITE_INDEXES)


def find_app_dir(override: str | None = None) -> Path | None:
    if override:
        p = Path(override).resolve()
        return p if has_all_site_indexes(p) else None

    script_dir = Path(__file__).resolve().parent
    for candidate in (script_dir / "app", Path.cwd() / "app"):
        if has_all_site_indexes(candidate):
            return candidate.resolve()
    return None


def is_shared_asset_path(rel: str) -> bool:
    if rel in ("sqlite3.js", "sqlite3.wasm"):
        return True
    return rel.startswith(("fonts/", "icons/", "sources/"))


def guess_content_type(file_path: Path) -> str:
    lower = file_path.name.lower()
    for suffix, ctype in CONTENT_TYPES.items():
        if lower.endswith(suffix):
            return ctype
    guessed, _ = mimetypes.guess_type(str(file_path))
    return guessed or "application/octet-stream"


def safe_resolve(root: Path, rel: str) -> Path | None:
    root_resolved = root.resolve()
    target = (root_resolved / rel).resolve()
    try:
        target.relative_to(root_resolved)
    except ValueError:
        return None
    return target


class RangeFile:
    """Reads a bounded byte slice for HTTP 206 Partial Content."""

    def __init__(self, f, length: int) -> None:
        self._f = f
        self._remaining = length

    def read(self, size: int = -1) -> bytes:
        if self._remaining <= 0:
            return b""
        to_read = self._remaining if size < 0 else min(size, self._remaining)
        data = self._f.read(to_read)
        self._remaining -= len(data)
        return data

    def close(self) -> None:
        self._f.close()


class OfflineHTTPServer(http.server.ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def bind_port(host: str, preferred_port: int) -> int:
    if preferred_port > 0:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((host, preferred_port))
                return preferred_port
            except OSError:
                pass
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind((host, 0))
        return int(s.getsockname()[1])


def make_handler(
    site_name: str,
    site_dir: Path,
    shared_dir: Path,
    runtime_js: bytes,
    ports: dict[str, int],
    shutdown_token: str,
    allow_shutdown: bool,
    shutdown_event: threading.Event,
):
    class OfflineHandler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _send_bytes(self, status: int, body: bytes, content_type: str, head_only: bool = False) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            if not head_only:
                self.wfile.write(body)

        def _extract_token(self, parsed_url: urllib.parse.SplitResult) -> str:
            hdr = (self.headers.get("X-Offline-Token") or "").strip()
            if hdr:
                return hdr
            qs = urllib.parse.parse_qs(parsed_url.query)
            if qs.get("token"):
                return qs["token"][0].strip()
            length = int(self.headers.get("Content-Length") or "0")
            if 0 < length <= 4096:
                raw = self.rfile.read(length)
                try:
                    data = json.loads(raw.decode("utf-8"))
                    if isinstance(data, dict) and data.get("token"):
                        return str(data["token"]).strip()
                except Exception:
                    pass
            return ""

        def _handle_static(self, head_only: bool) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            url_path = urllib.parse.unquote(parsed.path)

            if url_path == "/__offline_runtime.js":
                self._send_bytes(200, runtime_js, "application/javascript; charset=utf-8", head_only)
                return

            if url_path == "/__health":
                payload = json.dumps(
                    {
                        "status": "ok",
                        "site": site_name,
                        "offlineLocal": True,
                        "ports": ports,
                    }
                ).encode("utf-8")
                self._send_bytes(200, payload, "application/json; charset=utf-8", head_only)
                return

            clean = posixpath.normpath("/" + url_path)
            if clean.startswith("/static/"):
                clean = "/" + clean[len("/static/") :]
            rel = clean.lstrip("/")
            if not rel:
                rel = "index.html"

            target = safe_resolve(site_dir, rel)
            if target is None:
                self._send_bytes(403, b"Forbidden", "text/plain; charset=utf-8", head_only)
                return

            if target.is_dir():
                idx = target / "index.html"
                target = idx if idx.is_file() else Path("/nonexistent")

            if not target.is_file() and is_shared_asset_path(rel):
                shared_target = safe_resolve(shared_dir, rel)
                if shared_target is not None and shared_target.is_file():
                    target = shared_target

            if not target.is_file():
                self._send_bytes(404, b"Not found", "text/plain; charset=utf-8", head_only)
                return

            ctype = guess_content_type(target)
            total_len = target.stat().st_size
            range_hdr = self.headers.get("Range")

            f = open(target, "rb")
            try:
                if range_hdr and range_hdr.startswith("bytes="):
                    try:
                        spec = range_hdr[6:].split(",", 1)[0].strip()
                        start_s, end_s = spec.split("-", 1)
                        if start_s == "" and end_s:
                            suffix = int(end_s)
                            start = max(0, total_len - suffix)
                            end = total_len - 1
                        else:
                            start = int(start_s) if start_s else 0
                            end = int(end_s) if end_s else total_len - 1
                        if start >= total_len or start > end or start < 0:
                            f.close()
                            self.send_response(416)
                            self.send_header("Content-Range", f"bytes */{total_len}")
                            self.send_header("Content-Length", "0")
                            self.end_headers()
                            return
                        end = min(end, total_len - 1)
                        length = end - start + 1
                        f.seek(start)
                        self.send_response(206)
                        self.send_header("Content-Type", ctype)
                        self.send_header("Content-Range", f"bytes {start}-{end}/{total_len}")
                        self.send_header("Content-Length", str(length))
                        self.send_header("Accept-Ranges", "bytes")
                        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
                        self.send_header("Access-Control-Allow-Origin", "*")
                        self.end_headers()
                        if not head_only:
                            rf = RangeFile(f, length)
                            while True:
                                chunk = rf.read(65536)
                                if not chunk:
                                    break
                                self.wfile.write(chunk)
                        return
                    except Exception:
                        f.seek(0)

                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(total_len))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                if not head_only:
                    while True:
                        chunk = f.read(65536)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
            finally:
                f.close()

        def do_GET(self) -> None:
            self._handle_static(head_only=False)

        def do_HEAD(self) -> None:
            self._handle_static(head_only=True)

        def do_POST(self) -> None:
            parsed = urllib.parse.urlsplit(self.path)
            if allow_shutdown and parsed.path == "/__shutdown":
                provided = self._extract_token(parsed)
                if not provided or not hmac.compare_digest(provided, shutdown_token):
                    payload = b'{"error":"invalid shutdown token"}'
                    self.send_response(403)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                payload = b'{"status":"stopping"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                threading.Timer(0.15, shutdown_event.set).start()
                return
            self._send_bytes(405, b"Method not allowed", "text/plain; charset=utf-8")

        def log_message(self, fmt: str, *args) -> None:
            return

    return OfflineHandler


def main() -> int:
    parser = argparse.ArgumentParser(description="Deeper Dhamma Offline Local App Launcher (Python fallback)")
    parser.add_argument("--app-dir", default=None, help="Optional path to the offline app/ directory")
    parser.add_argument("--host", default="127.0.0.1", help="Loopback host to bind (default 127.0.0.1)")
    parser.add_argument("--port", type=int, default=34266, help="Preferred base port for Portal (0 for ephemeral)")
    parser.add_argument("--no-browser", action="store_true", help="Do not automatically open the default browser")
    args = parser.parse_args()

    app_dir = find_app_dir(args.app_dir)
    if app_dir is None:
        sys.stderr.write(
            "\n[ERROR] Deeper Dhamma Offline\n"
            "Could not find the 'app' folder next to this launcher.\n\n"
            "Please extract (unzip) the entire ZIP archive to a normal folder first,\n"
            "then run Deeper Dhamma from the extracted folder.\n\n"
        )
        return 1

    host = args.host.strip() or "127.0.0.1"
    site_order = ("portal", "dd", "bp", "map")
    used_ports: set[int] = set()
    ports: dict[str, int] = {}
    for idx, name in enumerate(site_order):
        pref = (args.port + idx) if args.port > 0 else 0
        p = bind_port(host, pref)
        while p in used_ports:
            p = bind_port(host, 0)
        used_ports.add(p)
        ports[name] = p

    shutdown_token = secrets.token_hex(16)
    rt_cfg = {
        "offlineLocal": True,
        "portalPort": ports["portal"],
        "ddPort": ports["dd"],
        "bpPort": ports["bp"],
        "mapPort": ports["map"],
        "portalUrl": f"http://{host}:{ports['portal']}/",
        "ddUrl": f"http://{host}:{ports['dd']}/",
        "bpUrl": f"http://{host}:{ports['bp']}/",
        "mapUrl": f"http://{host}:{ports['map']}/",
        "shutdownUrl": f"http://{host}:{ports['portal']}/__shutdown",
        "shutdownToken": shutdown_token,
    }
    runtime_js = f"window.__OFFLINE_RUNTIME__ = {json.dumps(rt_cfg)};\n".encode("utf-8")
    shared_dir = app_dir / "shared"
    shutdown_event = threading.Event()

    servers: list[OfflineHTTPServer] = []
    threads: list[threading.Thread] = []
    for name in site_order:
        handler_cls = make_handler(
            site_name=name,
            site_dir=app_dir / name,
            shared_dir=shared_dir,
            runtime_js=runtime_js,
            ports=ports,
            shutdown_token=shutdown_token,
            allow_shutdown=(name == "portal"),
            shutdown_event=shutdown_event,
        )
        srv = OfflineHTTPServer((host, ports[name]), handler_cls)
        servers.append(srv)
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        threads.append(t)

    def _on_signal(_sig, _frame):
        shutdown_event.set()

    signal.signal(signal.SIGINT, _on_signal)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _on_signal)

    print("================================================================")
    print("  Deeper Dhamma — Offline Local App (Python Fallback)")
    print("================================================================")
    print(f"  Portal:        {rt_cfg['portalUrl']}")
    print(f"  Deeper Dhamma: {rt_cfg['ddUrl']}")
    print(f"  BSWA Podcast:  {rt_cfg['bpUrl']}")
    print(f"  Ancient India: {rt_cfg['mapUrl']}")
    print("----------------------------------------------------------------")
    print('  Close this window or click "Stop Offline Server" on the')
    print("  Portal page to stop.")
    print("================================================================", flush=True)

    if not args.no_browser:
        try:
            webbrowser.open(rt_cfg["portalUrl"])
        except Exception as exc:
            sys.stderr.write(f"[!] Could not auto-open browser: {exc}\n")

    try:
        while not shutdown_event.is_set():
            time.sleep(0.1)
    except KeyboardInterrupt:
        shutdown_event.set()
    finally:
        for srv in servers:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass
    print("\nDeeper Dhamma offline server stopped.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
