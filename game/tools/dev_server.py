"""
Lightweight local dev server for The Awakened One: Path of the Buddha.

Serves static game files just like `python -m http.server`, plus handles
POST /api/save_poses so the Pose Studio's Save button writes directly to
game/assets/data/poses.json on disk.

Usage:
  python tools/dev_server.py --run
  python tools/dev_server.py -r --port 34271
"""

from __future__ import annotations

import argparse
import functools
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parent.parent
POSES_PATH = GAME_DIR / "assets" / "data" / "poses.json"


class GameDevHandler(SimpleHTTPRequestHandler):
    def do_POST(self) -> None:
        if self.path.split("?", 1)[0] != "/api/save_poses":
            self.send_error(404, "Endpoint not found")
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            if not isinstance(data, dict) or not isinstance(data.get("poses"), dict):
                raise ValueError("Invalid poses.json payload: missing 'poses' object")
            POSES_PATH.parent.mkdir(parents=True, exist_ok=True)
            POSES_PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            body = json.dumps({"ok": True, "path": str(POSES_PATH)}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except Exception as exc:
            body = json.dumps({"ok": False, "error": str(exc)}).encode("utf-8")
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def main() -> int:
    parser = argparse.ArgumentParser(description="Local dev server with Pose Studio save endpoint.")
    parser.add_argument("-r", "--run", action="store_true", help="Start the local dev server.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=34270, help="Port to listen on (default: 34270).")
    args = parser.parse_args()
    if not args.run:
        parser.print_help()
        return 0

    handler = functools.partial(GameDevHandler, directory=str(GAME_DIR))
    server = ThreadingHTTPServer((args.host, args.port), handler)
    print(f"Serving {GAME_DIR} at http://{args.host}:{args.port}/ (POST /api/save_poses -> {POSES_PATH})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
