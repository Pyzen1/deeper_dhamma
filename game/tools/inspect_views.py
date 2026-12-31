"""
Permanent 1-command visual inspector for Pāṭipada's terrain lab.
Run via `make inspect` or `python tools/inspect_views.py`.

Captures 6 standardized 1280x760 PNG screenshots into game/scratch/inspect/:
  - 01_jetavana_grove_iso.png
  - 02_savatthi_crossroad_iso.png
  - 03_aciravati_banyan_iso.png
  - 04_andhavana_sala_iso.png
  - 05_valley_horizon_follow.png
  - 06_species_detail_parity_iso.png

Verifies 100% HTTP 200, zero console errors, and zero uncaught JS exceptions.
"""

from __future__ import annotations

import base64
import functools
import http.server
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = GAME_DIR / "scratch" / "inspect"
CHROME_PATH = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")

VIEWS = [
    ("01_jetavana_grove_iso.png", -49.0, -14.0, "isometric", 34, 0.62, 0.34, 1.35),
    ("02_savatthi_crossroad_iso.png", -4.0, -24.0, "isometric", 38, 0.46, 0.36, 1.8),
    ("03_aciravati_banyan_iso.png", 49.5, 13.5, "isometric", 38, 1.15, 0.38, 1.25),
    ("04_andhavana_sala_iso.png", -34.0, 44.0, "isometric", 36, 0.58, 0.44, 0.65),
    ("05_valley_horizon_follow.png", -4.0, -23.5, "third_person", 13.5, 5.09, 0.30, 1.95),
    ("06_species_detail_parity_iso.png", -54.0, -18.0, "isometric", 28, 0.72, 0.36, 1.4),
]


def _cdp_connect(ws_url: str) -> socket.socket:
    hp, path = ws_url.replace("ws://", "").split("/", 1)
    host, port_s = hp.split(":")
    sock = socket.create_connection((host, int(port_s)), timeout=20)
    key = base64.b64encode(os.urandom(16)).decode()
    sock.sendall(
        f"GET /{path} HTTP/1.1\r\n"
        f"Host: {hp}\r\n"
        f"Upgrade: websocket\r\n"
        f"Connection: Upgrade\r\n"
        f"Sec-WebSocket-Key: {key}\r\n"
        f"Sec-WebSocket-Version: 13\r\n\r\n".encode()
    )
    buf = b""
    while b"\r\n\r\n" not in buf:
        buf += sock.recv(4096)
    return sock


def _ws_send(sock: socket.socket, obj: dict) -> None:
    payload = json.dumps(obj).encode("utf-8")
    mask = os.urandom(4)
    header = bytearray([0x81])
    n = len(payload)
    if n < 126:
        header.append(0x80 | n)
    elif n < 65536:
        header.append(0x80 | 126)
        header.extend(struct.pack("!H", n))
    else:
        header.append(0x80 | 127)
        header.extend(struct.pack("!Q", n))
    sock.sendall(bytes(header) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))


def _ws_recv(sock: socket.socket) -> dict:
    def rx(k: int) -> bytes:
        out = b""
        while len(out) < k:
            chunk = sock.recv(k - len(out))
            if not chunk:
                raise EOFError("CDP socket closed")
            out += chunk
        return out

    _, b2 = rx(2)
    n = b2 & 0x7F
    if n == 126:
        n = struct.unpack("!H", rx(2))[0]
    elif n == 127:
        n = struct.unpack("!Q", rx(8))[0]
    return json.loads(rx(n).decode("utf-8"))


def main() -> int:
    if not CHROME_PATH.exists():
        print(f"ERROR: Chrome not found at {CHROME_PATH}")
        return 2

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    requests_log: list[tuple[str, int]] = []

    class Handler(http.server.SimpleHTTPRequestHandler):
        extensions_map = {
            **http.server.SimpleHTTPRequestHandler.extensions_map,
            ".js": "application/javascript",
            ".json": "application/json",
            ".css": "text/css",
            ".html": "text/html",
            ".webp": "image/webp",
        }

        def send_response(self, code: int, message: str | None = None) -> None:
            requests_log.append((self.path, int(code)))
            super().send_response(code, message)

        def log_message(self, format: str, *args) -> None:
            pass

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Handler, directory=str(GAME_DIR)))
    port = httpd.server_address[1]
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        cdp_port = s.getsockname()[1]

    proc = subprocess.Popen(
        [
            str(CHROME_PATH),
            "--headless=new",
            "--enable-unsafe-swiftshader",
            "--use-gl=angle",
            "--use-angle=swiftshader-webgl",
            "--ignore-gpu-blocklist",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={tempfile.mkdtemp(prefix='patipada_inspect_')}",
            "--window-size=1280,760",
            "--no-first-run",
            "--no-default-browser-check",
            f"http://127.0.0.1:{port}/index.html",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    console_errors: list = []
    exceptions: list = []
    msg_id = 0

    def call(sock: socket.socket, method: str, params: dict | None = None) -> dict:
        nonlocal msg_id
        msg_id += 1
        cid = msg_id
        _ws_send(sock, {"id": cid, "method": method, "params": params or {}})
        while True:
            msg = _ws_recv(sock)
            if msg.get("method") == "Runtime.consoleAPICalled" and msg["params"].get("type") == "error":
                console_errors.append(msg["params"].get("args"))
            elif msg.get("method") == "Runtime.exceptionThrown":
                exceptions.append(msg["params"].get("exceptionDetails"))
            if msg.get("id") == cid:
                return msg

    def wait_frames(sock: socket.socket, count: int = 4) -> None:
        call(
            sock,
            "Runtime.evaluate",
            {
                "expression": f"""
                    const start = window.__TERRAIN_DEBUG__.getState().frameCount;
                    new Promise(res => {{
                        const tick = () => {{
                            if (window.__TERRAIN_DEBUG__.getState().frameCount >= start + {count}) res(true);
                            else setTimeout(tick, 90);
                        }};
                        tick();
                    }});
                """,
                "awaitPromise": True,
            },
        )

    try:
        targets = None
        for _ in range(45):
            try:
                targets = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json", timeout=2).read())
                if targets:
                    break
            except Exception:
                time.sleep(0.25)
        if not targets:
            print("ERROR: Could not connect to headless Chrome CDP target.")
            return 1

        page = next(t for t in targets if t.get("type") == "page")
        sock = _cdp_connect(page["webSocketDebuggerUrl"])
        call(sock, "Runtime.enable")

        # Wait for boot + textures loading
        for _ in range(40):
            r = call(
                sock,
                "Runtime.evaluate",
                {"expression": "window.__TERRAIN_DEBUG__ ? window.__TERRAIN_DEBUG__.getState() : null", "returnByValue": True},
            )
            st = r.get("result", {}).get("result", {}).get("value")
            if st and st.get("ready") and st.get("frameCount", 0) >= 5:
                break
            time.sleep(0.3)

        # Brief settle so async .webp textures finish decoding & uploading
        time.sleep(1.2)

        for filename, x, z, cam_mode, dist, cam_yaw, tod, facing in VIEWS:
            call(
                sock,
                "Runtime.evaluate",
                {
                    "expression": (
                        f"window.__TERRAIN_DEBUG__.jumpTo({x}, {z}, {{"
                        f"cameraMode: '{cam_mode}', distance: {dist}, "
                        f"cameraYaw: {cam_yaw}, timeOfDay: {tod}, facingYaw: {facing}"
                        f"}});"
                    )
                },
            )
            wait_frames(sock, 4)
            shot = call(sock, "Page.captureScreenshot", {"format": "png"})
            out_path = OUT_DIR / filename
            out_path.write_bytes(base64.b64decode(shot["result"]["data"]))
            st = call(
                sock,
                "Runtime.evaluate",
                {"expression": "window.__TERRAIN_DEBUG__.getState()", "returnByValue": True},
            )["result"]["result"]["value"]
            print(f"CAPTURED {filename}  zone={st['zone']}  pos=({st['x']}, {st['y']}, {st['z']})  groundY={st['groundY']}")

        non_200 = [x for x in requests_log if x[1] != 200]
        print(f"HTTP_TOTAL={len(requests_log)}  NON_200={non_200}")
        print(f"CONSOLE_ERRORS={len(console_errors)}  EXCEPTIONS={len(exceptions)}")
        if console_errors:
            print("CONSOLE_ERROR_DETAIL:", console_errors[:3])
        if exceptions:
            print("EXCEPTION_DETAIL:", exceptions[:3])
        sock.close()

        ok = not non_200 and not console_errors and not exceptions
        return 0 if ok else 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        httpd.shutdown()


if __name__ == "__main__":
    sys.exit(main())
