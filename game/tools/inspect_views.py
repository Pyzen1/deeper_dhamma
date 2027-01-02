"""
Multi-biome visual inspector for The Awakened One: Path of the Buddha's Walk Path terrain explorer.
Run via `make inspect` or `python tools/inspect_views.py --run`.

Verifies all 45 unique Walk Path stops & 8 physiographic terrain archetypes are registered,
captures 8 standardized 1280x760 biome PNGs into game/scratch/inspect/,
captures 18 avatar turnaround, run, & posture close-up PNGs (520x560) into game/scratch/inspect/avatars/,
tests switching across 4 extra iconic stops (baranasi, palileyya, payagapatitthana, campa),
checks WebGL geometry/texture memory leak delta on a Savatthi round-trip,
loads pose_editor.html, and confirms 100% HTTP 200, zero console errors, and zero uncaught JS exceptions.
"""

from __future__ import annotations

import argparse
import base64
import functools
import http.server
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from io import BytesIO
from pathlib import Path
from PIL import Image

GAME_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = GAME_DIR / "scratch" / "inspect"
AVATAR_OUT_DIR = OUT_DIR / "avatars"
ARCH_OUT_DIR = OUT_DIR / "architecture"
FAUNA_OUT_DIR = OUT_DIR / "fauna"


def find_chrome_path(override: Path | None = None) -> Path | None:
    """Resolves Chrome/Chromium/Edge binary from --chrome, CHROME_EXE env, standard paths, or PATH."""
    if override is not None:
        return override if override.exists() else None
    env_chrome = os.environ.get("CHROME_EXE")
    if env_chrome:
        p = Path(env_chrome)
        if p.exists():
            return p
    for candidate in (
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ):
        if candidate.exists():
            return candidate
    for cmd in ("chrome", "google-chrome", "chromium", "msedge"):
        found = shutil.which(cmd)
        if found:
            return Path(found)
    return None

# (filename, place_slug, x, z, cam_mode, dist, cam_yaw, tod)
BIOME_VIEWS = [
    ("01_lumbini_terai_sal_foothills.png", "lumbini", -14.0, 4.0, "isometric", 44, 0.42, 0.34),
    ("02_rajagaha_quartzite_crags.png", "rajagaha", -14.0, -8.0, "isometric", 46, 0.62, 0.38),
    ("03_uruvela_neranjara_bodhi.png", "uruvela", -4.0, 2.0, "isometric", 48, 0.72, 0.34),
    ("04_kosambi_vindhyan_kankar_bluff.png", "kosambi", 2.0, 4.0, "isometric", 46, 0.88, 0.36),
    ("05_savatthi_kosala_park_forest.png", "savatthi", -49.0, -14.0, "isometric", 36, 0.62, 0.34),
    ("06_veranja_arid_doab_scrub.png", "veranja", -8.0, -4.0, "isometric", 42, 0.58, 0.42),
    ("07_pataligama_diara_confluence.png", "pataligama", 8.0, 2.0, "isometric", 48, 0.98, 0.36),
    ("08_kusinara_twin_sala_ford.png", "kusinara", -12.0, -4.0, "isometric", 42, 0.62, 0.34),
]

# (filename, place_slug, x, z, dist, cam_yaw, cam_pitch, tod)
ARCH_VIEWS = [
    ("01_savatthi_city_gate.png", "savatthi", -24.5, -22.5, 27.0, -0.96, 0.36, 0.38),
    ("02_savatthi_market_lane.png", "savatthi", 2.0, -22.5, 21.5, 1.48, 0.35, 0.40),
    ("03_jetavana_monastery.png", "savatthi", -52.5, -26.5, 31.0, 0.38, 0.46, 0.34),
    ("04_kosambi_city.png", "kosambi", -14.0, -16.0, 34.0, 0.54, 0.48, 0.38),
    ("05_pataligama_village.png", "pataligama", -34.0, -8.0, 29.0, 0.52, 0.48, 0.36),
    ("06_uruvela_vedika.png", "uruvela", -15.5, -5.0, 21.0, 0.88, 0.42, 0.34),
    ("07_savatthi_city_overview.png", "savatthi", -6.0, -34.0, 96.0, 0.36, 0.46, 0.38),
]

# (filename, role, rel_yaw, dist, cam_pitch, pose_opts)
AVATAR_VIEWS = [
    ("01_monk_stand_front_right.png", "bhikkhu", 0.72, 4.2, 0.21, {"posture": "stand", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("02_monk_stand_front_left.png", "bhikkhu", -0.78, 4.2, 0.21, {"posture": "stand", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("03_monk_stand_back_left.png", "bhikkhu", -2.25, 4.2, 0.21, {"posture": "stand", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("04_monk_walk_stride.png", "bhikkhu", 1.38, 4.4, 0.21, {"posture": "stand", "gaitPhase": 0.85, "moveBlend": 1.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("05_monk_run_stride.png", "bhikkhu", 1.42, 4.6, 0.20, {"posture": "stand", "gaitPhase": 0.78, "moveBlend": 1.0, "hurryBlend": 1.0, "runBlend": 1.0}),
    ("06_monk_alms_bowl.png", "bhikkhu", 0.65, 4.1, 0.22, {"posture": "alms", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("07_monk_sit_chair.png", "bhikkhu", 0.78, 4.2, 0.24, {"posture": "sit_chair", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("08_monk_sit_meditate.png", "bhikkhu", 0.42, 4.6, 0.30, {"posture": "sit_meditate", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("09_monk_sit_rest.png", "bhikkhu", -0.52, 4.6, 0.30, {"posture": "sit_rest", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("10_monk_lie_back.png", "bhikkhu", 1.12, 4.8, 0.34, {"posture": "lie_back", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("11_monk_lie_side_lion.png", "bhikkhu", -1.25, 4.7, 0.34, {"posture": "lie_side", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("12_nun_stand_front_right.png", "bhikkhuni", 0.72, 4.1, 0.21, {"posture": "stand", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("13_nun_stand_back_left.png", "bhikkhuni", -2.25, 4.1, 0.21, {"posture": "stand", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("14_nun_run_stride.png", "bhikkhuni", 1.42, 4.5, 0.20, {"posture": "stand", "gaitPhase": 0.78, "moveBlend": 1.0, "hurryBlend": 1.0, "runBlend": 1.0}),
    ("15_nun_anjali_bow.png", "bhikkhuni", 0.68, 4.1, 0.22, {"posture": "anjali", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("16_nun_sit_meditate.png", "bhikkhuni", 0.42, 4.6, 0.30, {"posture": "sit_meditate", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("17_nun_kneel_prostrate.png", "bhikkhuni", 1.15, 4.4, 0.30, {"posture": "kneel_bow", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
    ("18_nun_lie_back.png", "bhikkhuni", 1.12, 4.7, 0.34, {"posture": "lie_back", "gaitPhase": 0.0, "moveBlend": 0.0, "hurryBlend": 0.0, "runBlend": 0.0}),
]

EXTRA_SWITCH_CHECKS = ["baranasi", "palileyya", "payagapatitthana", "campa"]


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
    parser = argparse.ArgumentParser(
        description="Headless Chrome visual, leak, and Pose Studio inspector for game/."
    )
    parser.add_argument(
        "-r", "--run",
        action="store_true",
        help="Run headless Chrome inspection and capture biome/avatar screenshots.",
    )
    parser.add_argument(
        "--chrome",
        type=Path,
        default=None,
        help="Path to Chrome/Chromium executable (env: CHROME_EXE).",
    )
    args = parser.parse_args()
    if not args.run:
        parser.print_help()
        return 0

    chrome_path = find_chrome_path(args.chrome)
    if chrome_path is None:
        print("ERROR: Chrome/Chromium not found. Pass --chrome or set CHROME_EXE.")
        return 2

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    AVATAR_OUT_DIR.mkdir(parents=True, exist_ok=True)
    ARCH_OUT_DIR.mkdir(parents=True, exist_ok=True)
    FAUNA_OUT_DIR.mkdir(parents=True, exist_ok=True)
    requests_log: list[tuple[str, int]] = []

    class Handler(http.server.SimpleHTTPRequestHandler):
        extensions_map = {
            **http.server.SimpleHTTPRequestHandler.extensions_map,
            ".js": "application/javascript",
            ".json": "application/json",
            ".css": "text/css",
            ".html": "text/html",
            ".webp": "image/webp",
            ".bin": "application/octet-stream",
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

    profile_dir = Path(tempfile.mkdtemp(prefix="patipada_inspect_"))

    proc = subprocess.Popen(
        [
            str(chrome_path),
            "--headless=new",
            "--enable-unsafe-swiftshader",
            "--use-gl=angle",
            "--use-angle=swiftshader-webgl",
            "--ignore-gpu-blocklist",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={profile_dir}",
            "--window-size=1280,760",
            "--no-first-run",
            "--no-default-browser-check",
            f"http://127.0.0.1:{port}/index.html?quality=high",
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
                res_exc = (msg.get("result") or {}).get("exceptionDetails")
                if res_exc:
                    exceptions.append(res_exc)
                return msg

    def wait_frames(sock: socket.socket, count: int = 3) -> None:
        call(
            sock,
            "Runtime.evaluate",
            {
                "expression": f"""
                    (() => {{
                        const start = window.__TERRAIN_DEBUG__.getState().frameCount;
                        return new Promise(res => {{
                            const tick = () => {{
                                if (window.__TERRAIN_DEBUG__.getState().frameCount >= start + {count}) res(true);
                                else setTimeout(tick, 90);
                            }};
                            tick();
                        }});
                    }})()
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

        for _ in range(50):
            r = call(
                sock,
                "Runtime.evaluate",
                {"expression": "window.__TERRAIN_DEBUG__ ? window.__TERRAIN_DEBUG__.getState() : null", "returnByValue": True},
            )
            st = r.get("result", {}).get("result", {}).get("value")
            if st and st.get("ready") and st.get("frameCount", 0) >= 4:
                break
            time.sleep(0.3)

        time.sleep(1.4)

        counts = call(
            sock,
            "Runtime.evaluate",
            {
                "expression": "({locations: window.__TERRAIN_DEBUG__.listLocations().length, biomes: window.__TERRAIN_DEBUG__.listBiomes().length})",
                "returnByValue": True,
            },
        )["result"]["result"]["value"]
        print(f"LOCATIONS={counts['locations']}  BIOMES={counts['biomes']}")

        # All-45-maps starting-location audit
        all_slugs = call(
            sock,
            "Runtime.evaluate",
            {"expression": "window.__TERRAIN_DEBUG__.listLocations().map(l => l.placeSlug)", "returnByValue": True},
        )["result"]["result"]["value"]
        start_failures: list[str] = []
        for slug in all_slugs:
            call(sock, "Runtime.evaluate", {"expression": f"window.__TERRAIN_DEBUG__.loadLocation('{slug}');"})
            wait_frames(sock, 1)
            chk = call(
                sock,
                "Runtime.evaluate",
                {"expression": "window.__TERRAIN_DEBUG__.checkStart()", "returnByValue": True},
            )["result"]["result"]["value"]
            bad = (
                not chk["clear"]
                or len(chk["hits"]) > 0
                or chk["waterDepth"] > 0
                or chk["inMoat"]
                or chk["startPosition"]["shifted"]
            )
            if bad:
                start_failures.append(
                    f"{slug}: z0=({chk['z0']['x']},{chk['z0']['z']}) "
                    f"start=({chk['startPosition']['x']:.2f},{chk['startPosition']['z']:.2f}) "
                    f"shifted={chk['startPosition']['shifted']} clear={chk['clear']} "
                    f"hits={chk['hits']} water={chk['waterDepth']} moat={chk['inMoat']}"
                )
        print(f"START_AUDIT checked={len(all_slugs)}  failures={len(start_failures)}")
        for line in start_failures:
            print("  START_FAIL:", line)

        # Functional collision checks on savatthi, kosambi, and uruvela
        collision_failures: list[str] = []

        def check_move(label: str, expr: str, cond_expr: str) -> None:
            res = call(
                sock,
                "Runtime.evaluate",
                {"expression": f"(() => {{ const r = {expr}; return {{ r, ok: Boolean({cond_expr}) }}; }})()", "returnByValue": True},
            )["result"]["result"]["value"]
            print(f"COLLISION_CHECK {label}: ok={res['ok']}  res={res['r']}")
            if not res["ok"]:
                collision_failures.append(f"{label}: {res['r']}")

        call(sock, "Runtime.evaluate", {"expression": "window.__TERRAIN_DEBUG__.loadLocation('savatthi');"})
        wait_frames(sock, 2)
        check_move(
            "savatthi_rampart_solid",
            "window.__TERRAIN_DEBUG__.testMove(-21.5, -40.0, -16.5, -40.0)",
            "r.collided && r.x < -19.5",
        )
        check_move(
            "savatthi_gate_and_causeway_passable",
            "window.__TERRAIN_DEBUG__.testMove(-29.0, -22.5, -12.0, -22.5)",
            "!r.collided && Math.abs(r.x - (-12.0)) < 0.05",
        )
        check_move(
            "savatthi_causeway_rail_blocks",
            "window.__TERRAIN_DEBUG__.testMove(-24.5, -22.5, -24.5, -18.0)",
            "r.collided && r.z < -20.2",
        )
        check_move(
            "savatthi_house_obb_corner",
            "window.__TERRAIN_DEBUG__.testMove(-14.5, -35.5, -10.0, -31.8)",
            "r.collided && (r.x < -13.0 || r.z < -34.0)",
        )
        check_move(
            "savatthi_rampart_diagonal_slide",
            "window.__TERRAIN_DEBUG__.testMove(-21.0, -40.0, -17.0, -36.0)",
            "r.collided && r.x < -19.5 && r.z > -37.0",
        )

        call(sock, "Runtime.evaluate", {"expression": "window.__TERRAIN_DEBUG__.loadLocation('kosambi');"})
        wait_frames(sock, 2)
        check_move(
            "kosambi_start_clear",
            "window.__TERRAIN_DEBUG__.checkStart()",
            "r.clear && r.hits.length === 0 && r.waterDepth === 0 && !r.inMoat",
        )

        call(sock, "Runtime.evaluate", {"expression": "window.__TERRAIN_DEBUG__.loadLocation('uruvela');"})
        wait_frames(sock, 2)
        check_move(
            "uruvela_vedika_solid_west",
            "window.__TERRAIN_DEBUG__.testMove(-25.5, -6.0, -19.0, -6.0)",
            "r.collided && r.x < -23.0",
        )
        check_move(
            "uruvela_vedika_gap_approach",
            "window.__TERRAIN_DEBUG__.testMove(-8.5, -2.06, -13.5, -4.13)",
            "!r.collided && Math.hypot(r.x - (-13.5), r.z - (-4.13)) < 0.05",
        )

        # Depth-aware water & moat traversal + camera occlusion + audio checks
        call(sock, "Runtime.evaluate", {"expression": "window.__TERRAIN_DEBUG__.loadLocation('savatthi');"})
        wait_frames(sock, 2)
        check_move(
            "savatthi_moat_blocks",
            "window.__TERRAIN_DEBUG__.testMove(-29.0, -35.0, -21.0, -35.0)",
            "r.collided && r.x < -27.2",
        )
        check_move(
            "savatthi_deep_tank_blocks",
            "(() => { const m = window.__TERRAIN_DEBUG__.testMove(-49.0, -14.0, -58.0, -6.0); return { ...m, depth: window.__TERRAIN_DEBUG__.getWaterDepthAt(m.x, m.z) }; })()",
            "r.collided && r.depth <= 0.68",
        )
        check_move(
            "savatthi_deep_river_blocks",
            "(() => { const m = window.__TERRAIN_DEBUG__.testMove(52.0, 10.0, 73.0, 10.0); return { ...m, depth: window.__TERRAIN_DEBUG__.getWaterDepthAt(m.x, m.z) }; })()",
            "r.collided && r.depth <= 0.68",
        )

        call(sock, "Runtime.evaluate", {"expression": "window.__TERRAIN_DEBUG__.loadLocation('kusinara');"})
        wait_frames(sock, 2)
        check_move(
            "kusinara_shallow_ford_wadeable",
            "window.__TERRAIN_DEBUG__.testMove(12.0, 2.0, 42.0, 2.0)",
            "!r.collided || r.x > 38.0",
        )

        call(
            sock,
            "Runtime.evaluate",
            {
                "expression": (
                    "window.__TERRAIN_DEBUG__.loadLocation('savatthi', {"
                    "x: -16.8, z: -40.0, cameraMode: 'third_person', distance: 8.0, "
                    "cameraYaw: -1.5708, cameraPitch: 0.08, timeOfDay: 0.34"
                    "});"
                )
            },
        )
        wait_frames(sock, 3)
        check_move(
            "camera_follow_occlusion",
            "window.__TERRAIN_DEBUG__.getState()",
            "r.cameraOccluded === true && r.effectiveFollowDistance < 6.0",
        )
        check_move(
            "audio_toggle_clean",
            "(() => { const a0 = window.__TERRAIN_DEBUG__.getAudioState(); const m1 = window.__TERRAIN_DEBUG__.toggleAudio(); const m2 = window.__TERRAIN_DEBUG__.toggleAudio(); return { a0, m1, m2 }; })()",
            "typeof r.a0 === 'object' && r.m1 === !r.a0.muted && r.m2 === r.a0.muted",
        )
        print(f"COLLISION_CHECKS_FAILED={len(collision_failures)}")

        for filename, place_slug, x, z, cam_mode, dist, cam_yaw, tod in BIOME_VIEWS:
            call(
                sock,
                "Runtime.evaluate",
                {
                    "expression": (
                        f"window.__TERRAIN_DEBUG__.loadLocation('{place_slug}', {{"
                        f"x: {x}, z: {z}, cameraMode: '{cam_mode}', distance: {dist}, "
                        f"cameraYaw: {cam_yaw}, timeOfDay: {tod}"
                        f"}});"
                    )
                },
            )
            wait_frames(sock, 3)
            shot = call(sock, "Page.captureScreenshot", {"format": "png"})
            out_path = OUT_DIR / filename
            out_path.write_bytes(base64.b64decode(shot["result"]["data"]))
            st = call(
                sock,
                "Runtime.evaluate",
                {"expression": "window.__TERRAIN_DEBUG__.getState()", "returnByValue": True},
            )["result"]["result"]["value"]
            print(
                f"CAPTURED {filename}  loc={st['placeSlug']}  "
                f"arch={st['archetypeId']}  pos=({st['x']}, {st['y']}, {st['z']})"
            )

        # Architecture & settlement close-up captures (Iteration verification)
        for old_png in ARCH_OUT_DIR.glob("*.png"):
            old_png.unlink()
        for arch_name, place_slug, ax, az, dist, cam_yaw, cam_pitch, tod in ARCH_VIEWS:
            call(
                sock,
                "Runtime.evaluate",
                {
                    "expression": (
                        f"window.__TERRAIN_DEBUG__.loadLocation('{place_slug}', {{"
                        f"x: {ax}, z: {az}, cameraMode: 'isometric', distance: {dist}, "
                        f"cameraYaw: {cam_yaw}, cameraPitch: {cam_pitch}, timeOfDay: {tod}"
                        f"}});"
                    )
                },
            )
            wait_frames(sock, 3)
            shot = call(sock, "Page.captureScreenshot", {"format": "png"})
            out_path = ARCH_OUT_DIR / arch_name
            out_path.write_bytes(base64.b64decode(shot["result"]["data"]))
            print(f"CAPTURED architecture/{arch_name}  loc={place_slug}")

        # Eye-level Follow-mode (0 deg pitch) perimeter forest checks (High & Low)
        for q_mode, fname in [("high", "08_follow_perimeter_trees_high.png"), ("low", "09_follow_perimeter_trees_low.png")]:
            call(
                sock,
                "Runtime.evaluate",
                {
                    "expression": (
                        f"window.__TERRAIN_DEBUG__.setQuality('{q_mode}');"
                        f"window.__TERRAIN_DEBUG__.loadLocation('savatthi', {{"
                        f"x: -76, z: 22, cameraMode: 'third_person', distance: 10.5, "
                        f"cameraYaw: 1.9, cameraPitch: 0, facingYaw: 1.9, timeOfDay: 0.34"
                        f"}});"
                    )
                },
            )
            wait_frames(sock, 3)
            shot = call(sock, "Page.captureScreenshot", {"format": "png"})
            out_path = ARCH_OUT_DIR / fname
            out_path.write_bytes(base64.b64decode(shot["result"]["data"]))
            print(f"CAPTURED architecture/{fname}  quality={q_mode}")
        call(sock, "Runtime.evaluate", {"expression": "window.__TERRAIN_DEBUG__.setQuality('high');"})

        # Close-up Fauna inspection captures framed dynamically on live animal positions
        for old_png in FAUNA_OUT_DIR.glob("*.png"):
            old_png.unlink()
        fauna_specs = [
            ("01_chital_stag_savatthi.png", "savatthi", "chital", 0, 7.2, 0.28, 0.16, 0.36),
            ("02_peafowl_savatthi.png", "savatthi", "peafowl", 0, 4.6, 1.35, 0.22, 0.36),
            ("03_sarus_crane_lumbini.png", "lumbini", "sarus_crane", 0, 5.8, -1.65, 0.20, 0.34),
            ("04_egret_lumbini.png", "lumbini", "egret", 0, 4.4, 0.65, 0.20, 0.34),
            ("05_parileyyaka_elephant.png", "palileyya", "elephant", 0, 10.5, 0.45, 0.14, 0.36),
            ("06_zebu_cattle_savatthi.png", "savatthi", "zebu", 0, 7.6, 0.28, 0.16, 0.38),
        ]
        for fname, slug, species, idx, dist, cam_yaw, cam_pitch, tod in fauna_specs:
            call(
                sock,
                "Runtime.evaluate",
                {
                    "expression": f"window.__TERRAIN_DEBUG__.loadLocation('{slug}', {{ timeOfDay: {tod} }});"
                },
            )
            wait_frames(sock, 2)
            pos_res = call(
                sock,
                "Runtime.evaluate",
                {
                    "expression": f"(window.__TERRAIN_DEBUG__.getFaunaPositions()['{species}'] || [])[{idx}] || null",
                    "returnByValue": True,
                },
            )["result"]["result"]["value"]
            if not pos_res:
                print(f"SKIP fauna/{fname} (none spawned)")
                continue
            ox = 0.0
            oz = 0.0
            if species == "elephant":
                ox, oz = 2.6, 1.4
            elif species in ("chital", "zebu"):
                ox, oz = 1.6, 0.9
            elif species in ("peafowl", "egret", "sarus_crane"):
                ox, oz = 1.3, 0.7
            call(
                sock,
                "Runtime.evaluate",
                {
                    "expression": (
                        f"window.__TERRAIN_DEBUG__.jumpTo({pos_res['x'] + ox}, {pos_res['z'] + oz}, {{"
                        f"cameraMode: 'isometric', distance: {dist}, "
                        f"cameraYaw: {cam_yaw}, cameraPitch: {cam_pitch}, timeOfDay: {tod}"
                        f"}});"
                    )
                },
            )
            wait_frames(sock, 3)
            shot = call(sock, "Page.captureScreenshot", {"format": "png"})
            (FAUNA_OUT_DIR / fname).write_bytes(base64.b64decode(shot["result"]["data"]))
            print(f"CAPTURED fauna/{fname}  loc={slug}  pos=({pos_res['x']:.2f}, {pos_res['z']:.2f})")

        # Avatar turnaround, run & posture close-ups on a clear sunlit Savatthi patch
        # (camera sits along cameraYaw direction, so facingYaw = cam_yaw + rel_yaw keeps exact 3/4 angles)
        for old_png in AVATAR_OUT_DIR.glob("*.png"):
            old_png.unlink()
        call(sock, "Runtime.evaluate", {"expression": "window.__TERRAIN_DEBUG__.loadLocation('savatthi');"})
        wait_frames(sock, 2)
        call(sock, "Runtime.evaluate", {"expression": "document.querySelector('.hint-pill')?.style.setProperty('display','none');"})
        av_cam_yaw = 2.35
        crop_box = (380, 95, 900, 655)  # clean 520x560 portrait frame (no HUD top/black bottom bar)
        for av_name, role, rel_yaw, dist, cam_pitch, pose_opts in AVATAR_VIEWS:
            pose_js = json.dumps(pose_opts)
            facing_yaw = round(av_cam_yaw + rel_yaw, 3)
            call(
                sock,
                "Runtime.evaluate",
                {
                    "expression": (
                        f"window.__TERRAIN_DEBUG__.setRole('{role}');"
                        f"window.__TERRAIN_DEBUG__.jumpTo(-49.0, -14.0, {{"
                        f"facingYaw: {facing_yaw}, cameraMode: 'isometric', distance: {dist}, "
                        f"cameraYaw: {av_cam_yaw}, cameraPitch: {cam_pitch}, timeOfDay: 0.44"
                        f"}});"
                        f"window.__TERRAIN_DEBUG__.setAvatarPose({pose_js});"
                    )
                },
            )
            wait_frames(sock, 4)
            shot = call(sock, "Page.captureScreenshot", {"format": "png"})
            img = Image.open(BytesIO(base64.b64decode(shot["result"]["data"]))).crop(crop_box)
            img.save(AVATAR_OUT_DIR / av_name)
            print(f"CAPTURED avatars/{av_name}  role={role}  size={img.size}")
        call(sock, "Runtime.evaluate", {"expression": "document.querySelector('.hint-pill')?.style.removeProperty('display'); window.__TERRAIN_DEBUG__.setAvatarPose(null);"})

        # GPU memory leak check across 4 extra stops + round-trip back to savatthi
        call(sock, "Runtime.evaluate", {"expression": "window.__TERRAIN_DEBUG__.loadLocation('savatthi');"})
        wait_frames(sock, 2)
        mem_before = call(
            sock,
            "Runtime.evaluate",
            {"expression": "window.__TERRAIN_DEBUG__.getRendererInfo()", "returnByValue": True},
        )["result"]["result"]["value"]

        for extra_slug in EXTRA_SWITCH_CHECKS:
            call(sock, "Runtime.evaluate", {"expression": f"window.__TERRAIN_DEBUG__.loadLocation('{extra_slug}');"})
            wait_frames(sock, 2)
            st = call(
                sock,
                "Runtime.evaluate",
                {"expression": "window.__TERRAIN_DEBUG__.getState()", "returnByValue": True},
            )["result"]["result"]["value"]
            print(f"SWITCH_OK loc={st['placeSlug']}  arch={st['archetypeId']}")

        call(sock, "Runtime.evaluate", {"expression": "window.__TERRAIN_DEBUG__.loadLocation('savatthi');"})
        wait_frames(sock, 2)
        mem_after = call(
            sock,
            "Runtime.evaluate",
            {"expression": "window.__TERRAIN_DEBUG__.getRendererInfo()", "returnByValue": True},
        )["result"]["result"]["value"]
        # Quality switch leak check (high -> low -> high)
        call(sock, "Runtime.evaluate", {"expression": "window.__TERRAIN_DEBUG__.setQuality('low');"})
        wait_frames(sock, 2)
        call(sock, "Runtime.evaluate", {"expression": "window.__TERRAIN_DEBUG__.setQuality('high');"})
        wait_frames(sock, 2)
        mem_q_after = call(
            sock,
            "Runtime.evaluate",
            {"expression": "window.__TERRAIN_DEBUG__.getRendererInfo()", "returnByValue": True},
        )["result"]["result"]["value"]
        delta_geo = mem_q_after["geometries"] - mem_before["geometries"]
        delta_tex = mem_q_after["textures"] - mem_before["textures"]
        print(
            f"GPU_MEM before=({mem_before['geometries']}g, {mem_before['textures']}t) "
            f"after=({mem_after['geometries']}g, {mem_after['textures']}t) "
            f"after_q=({mem_q_after['geometries']}g, {mem_q_after['textures']}t) "
            f"delta=({delta_geo}g, {delta_tex}t)"
        )

        # Pose Studio load check
        call(sock, "Page.navigate", {"url": f"http://127.0.0.1:{port}/pose_editor.html?role=monk&posture=alms"})
        pose_ok = False
        for _ in range(40):
            time.sleep(0.25)
            r = call(
                sock,
                "Runtime.evaluate",
                {"expression": "document.getElementById('save-status')?.textContent || ''", "returnByValue": True},
            )
            txt = r.get("result", {}).get("result", {}).get("value") or ""
            if "Loaded assets/data/poses.json" in txt or "Editing alms" in txt:
                pose_ok = True
                break
        print(f"POSE_STUDIO_OK={pose_ok}")

        non_200 = [x for x in requests_log if x[1] != 200]
        print(f"HTTP_TOTAL={len(requests_log)}  NON_200={non_200}")
        print(f"CONSOLE_ERRORS={len(console_errors)}  EXCEPTIONS={len(exceptions)}")
        if console_errors:
            print("CONSOLE_ERROR_DETAIL:", console_errors[:3])
        if exceptions:
            print("EXCEPTION_DETAIL:", exceptions[:3])
        sock.close()

        ok = (
            counts["locations"] == 45
            and counts["biomes"] == 8
            and not start_failures
            and not collision_failures
            and delta_geo == 0
            and delta_tex == 0
            and pose_ok
            and not non_200
            and not console_errors
            and not exceptions
        )
        return 0 if ok else 1
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
        httpd.shutdown()
        shutil.rmtree(profile_dir, ignore_errors=True)
        if profile_dir.exists():
            time.sleep(0.5)
            shutil.rmtree(profile_dir, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
