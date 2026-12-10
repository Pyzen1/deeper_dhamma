"""
Consolidated opt-in headless browser E2E tests (run via `pytest -m browser`).
"""

from __future__ import annotations

import gzip
import http.server
import json
import mimetypes
import shutil
import sqlite3
import struct
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from deeper_dhamma.calibration import VBR_TRAILER_MAGIC
from deeper_dhamma.config import DIST_DIR, PROJECT_ROOT, TRANSCRIPTS_DB_PATH
from deeper_dhamma.export_web import StaticPreviewHandler
from deeper_dhamma.storage import TranscriptDatabase

pytestmark = pytest.mark.browser

CHROME_PATH = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
FIREFOX_PATH = Path(r"C:\Program Files\Mozilla Firefox\firefox.exe")
STATIC_DIR = PROJECT_ROOT / "deeper_dhamma" / "web" / "static"


def _require_chrome() -> Path:
    if not CHROME_PATH.exists():
        pytest.skip("Google Chrome not found")
    return CHROME_PATH


def _require_dist() -> Path:
    if not (DIST_DIR / "db_manifest.json").exists() or not (DIST_DIR / "index.html").exists():
        pytest.skip("Built static bundle not present in dist/")
    return DIST_DIR


def _run_headless_chrome(
    url: str,
    done_event: threading.Event,
    timeout_sec: float = 45.0,
    extra_args: tuple[str, ...] = (),
) -> None:
    """Launches headless Chrome on `url` and terminates immediately once `done_event` is set."""
    chrome = _require_chrome()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as user_dir:
        cmd = [
            str(chrome),
            "--headless=new",
            "--disable-gpu",
            "--no-sandbox",
            "--autoplay-policy=no-user-gesture-required",
            f"--user-data-dir={user_dir}",
            *extra_args,
            url,
        ]
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            done_event.wait(timeout=timeout_sec)
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
                try:
                    proc.wait(timeout=3)
                except Exception:
                    pass


def _run_headless_firefox(
    url: str,
    done_event: threading.Event,
    timeout_sec: float = 25.0,
) -> None:
    """Launches headless Firefox with autoplay enabled and terminates once `done_event` is set."""
    if not FIREFOX_PATH.exists():
        pytest.skip("Mozilla Firefox not found")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile_dir:
        Path(profile_dir, "user.js").write_text(
            'user_pref("media.autoplay.default", 0);\n'
            'user_pref("media.autoplay.blocking_policy", 0);\n',
            encoding="utf-8",
        )
        proc = subprocess.Popen(
            [str(FIREFOX_PATH), "-no-remote", "-headless", "-profile", profile_dir, url],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            done_event.wait(timeout=timeout_sec)
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
                try:
                    proc.wait(timeout=3)
                except Exception:
                    pass


def _decode_mp3_pcm_16k(
    mp3_path: Path,
    start_sec: float | None = None,
    duration_sec: float | None = None,
) -> np.ndarray:
    """Decodes mono 16kHz float32 reference PCM from an MP3 file."""
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        pytest.skip("ffmpeg not found")
    cmd = [ffmpeg_bin, "-nostdin", "-v", "error"]
    if start_sec is not None and start_sec > 0:
        cmd += ["-ss", f"{start_sec:.3f}"]
    if duration_sec is not None and duration_sec > 0:
        cmd += ["-t", f"{duration_sec:.3f}"]
    cmd += ["-i", str(mp3_path), "-f", "s16le", "-ac", "1", "-ar", "16000", "pipe:1"]
    pcm_raw = subprocess.check_output(cmd, stdin=subprocess.DEVNULL)
    return np.frombuffer(pcm_raw, dtype=np.int16).astype(np.float32)


def _match_pcm_timestamp_sec(
    full_pcm: np.ndarray,
    clip_b64: str,
    center_sec: float,
    pcm_offset_sec: float = 0.0,
    radius_sec: float = 25.0,
) -> float:
    """Finds the true physical timestamp (seconds) of captured WebAudio PCM via FFT cross-correlation."""
    import base64

    clip = np.frombuffer(base64.b64decode(clip_b64), dtype=np.int16).astype(np.float32)
    win = 8000
    assert len(clip) >= win, f"Captured WebAudio clip too short ({len(clip)} samples)"
    cs = np.cumsum(np.insert(clip.astype(np.float64) ** 2, 0, 0.0))
    energies = cs[win:] - cs[:-win]
    start_idx = int(np.argmax(energies))
    rms = float(np.sqrt(energies[start_idx] / win))
    assert rms > 100.0, f"Silent WebAudio capture (peak window RMS={rms:.1f})"
    clip_trim = clip[start_idx : start_idx + win]
    clip_trim = clip_trim - np.mean(clip_trim)

    rel_center = center_sec - pcm_offset_sec
    win_start = max(0, int((rel_center - radius_sec) * 16000))
    win_end = min(len(full_pcm), int((rel_center + radius_sec) * 16000))
    ref = full_pcm[win_start:win_end]
    assert len(ref) > len(clip_trim) + 100, "Reference PCM window too short for correlation"

    fft_len = 1 << int(np.ceil(np.log2(len(ref) + len(clip_trim))))
    cc = np.fft.irfft(np.fft.rfft(ref, fft_len) * np.conj(np.fft.rfft(clip_trim, fft_len)))[
        : len(ref) - len(clip_trim) + 1
    ]
    return pcm_offset_sec + (win_start + int(np.argmax(cc))) / 16000.0 - (start_idx / 16000.0)


def _find_episode_with_audio(prefer_ids: tuple[str, ...], require_vbr: bool) -> tuple[str, Path, bytes]:
    """
    Finds an episode in TRANSCRIPTS_DB_PATH with a valid words BLOB (with or without VBR1 trailer)
    whose local MP3 exists on disk, preferring `prefer_ids` first.
    """
    if not TRANSCRIPTS_DB_PATH.exists():
        pytest.skip("Transcript database not present")
    tdb = TranscriptDatabase(TRANSCRIPTS_DB_PATH)

    def _matches(ep_id: str) -> tuple[str, Path, bytes] | None:
        blob = tdb.get_episode_words(ep_id)
        if not blob or len(blob) < 10:
            return None
        wc = struct.unpack("<I", blob[:4])[0]
        if wc < 500:
            return None
        has_vbr = len(blob) > 4 + wc * 6 and blob[4 + wc * 6 : 8 + wc * 6] == VBR_TRAILER_MAGIC
        if has_vbr != require_vbr:
            return None
        fp = tdb.pipeline_db.get_filepath(ep_id)
        if not fp:
            return None
        p = Path(fp)
        if not p.exists() or p.suffix.lower() != ".mp3":
            return None
        return ep_id, p, blob

    for ep_id in prefer_ids:
        hit = _matches(ep_id)
        if hit is not None:
            return hit

    with tdb._get_connection() as conn:
        rows = conn.execute(
            "SELECT id FROM episodes WHERE is_transcribed = 1 ORDER BY created_at DESC LIMIT 200;"
        ).fetchall()
    for (ep_id,) in rows:
        hit = _matches(ep_id)
        if hit is not None:
            return hit

    pytest.skip(f"No suitable {'VBR' if require_vbr else 'CBR'} episode with local MP3 found")


def _run_dist_media_session(
    ep_id: str,
    mp3_path: Path,
    run_body_js: str,
    allow_range: bool = True,
    timeout_sec: float = 40.0,
    window_size: str = "1280,900",
) -> dict:
    """Serves built dist/ alongside a local archive MP3 and executes `run_body_js` in headless Chrome."""
    dist_dir = _require_dist()
    _require_chrome()
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not found")

    mp3_size = mp3_path.stat().st_size
    harness_js = f"""
<script>
(function() {{
  const origFetch = window.fetch.bind(window);
  window.fetch = function(input, init) {{
    if (typeof input === 'string' && input.includes('podbean.com')) {{
      input = location.origin + '/media/{ep_id}.mp3';
    }}
    return origFetch(input, init);
  }};
  const aProto = HTMLMediaElement.prototype;
  const srcDesc = Object.getOwnPropertyDescriptor(aProto, 'src');
  Object.defineProperty(aProto, 'src', {{
    get() {{ return srcDesc.get.call(this); }},
    set(v) {{
      if (typeof v === 'string' && v.includes('podbean.com')) {{
        v = location.origin + '/media/{ep_id}.mp3';
      }}
      return srcDesc.set.call(this, v);
    }}
  }});

  async function sleep(ms) {{ return new Promise(r => setTimeout(r, ms)); }}
  async function waitUntil(pred, timeoutMs = 12000, stepMs = 30) {{
    const deadline = performance.now() + timeoutMs;
    while (performance.now() < deadline) {{
      if (pred()) return true;
      await sleep(stepMs);
    }}
    return Boolean(pred());
  }}
  function encodePcmInt16Chunks(chunks) {{
    let total = 0;
    for (const c of chunks) total += c.length;
    const out = new Int16Array(total);
    let k = 0;
    for (const c of chunks) {{
      for (let i = 0; i < c.length; i++) {{
        out[k++] = Math.max(-32768, Math.min(32767, Math.round(c[i] * 32767)));
      }}
    }}
    let bin = '';
    const bytes = new Uint8Array(out.buffer);
    for (let i = 0; i < bytes.length; i += 8192) {{
      bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 8192));
    }}
    return btoa(bin);
  }}
  async function reportResult(payload) {{
    await origFetch('/__report', {{
      method: 'POST',
      headers: {{ 'Content-Type': 'application/json' }},
      body: JSON.stringify(payload),
    }});
  }}
  async function getMediaStats() {{
    const r = await origFetch('/__stats');
    return r.json();
  }}

  async function runTest() {{
    {run_body_js}
  }}

  window.addEventListener('load', () => setTimeout(() => {{
    runTest().catch(err => reportResult({{ error: String(err && err.stack || err) }}));
  }}, 350));
}})();
</script>
"""

    report: dict = {}
    done = threading.Event()
    stats_lock = threading.Lock()
    media_stats: dict = {"bytes": 0, "requests": []}

    class ThreadedHTTPServer(http.server.ThreadingHTTPServer):
        daemon_threads = True

    class DistTestHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            if self.path == "/__report":
                cl = int(self.headers.get("Content-Length", 0))
                report["data"] = json.loads(self.rfile.read(cl).decode("utf-8"))
                self.send_response(200)
                self.end_headers()
                done.set()

        def do_GET(self):
            p = self.path.split("?")[0]
            if p == "/__stats":
                with stats_lock:
                    body = json.dumps(media_stats).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if p == f"/media/{ep_id}.mp3":
                rng = self.headers.get("Range")
                start, end, status = 0, mp3_size - 1, 200
                if allow_range and rng and rng.startswith("bytes="):
                    ps = rng[6:].split(",")[0].split("-")
                    if ps[0]:
                        start = int(ps[0])
                    if len(ps) > 1 and ps[1]:
                        end = min(mp3_size - 1, int(ps[1]))
                    status = 206
                length = max(0, end - start + 1)
                self.send_response(status)
                self.send_header("Content-Type", "audio/mpeg")
                if allow_range:
                    self.send_header("Accept-Ranges", "bytes")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(length))
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{mp3_size}")
                self.end_headers()
                with stats_lock:
                    media_stats["requests"].append({"status": status, "range": rng, "length": length})
                try:
                    with open(mp3_path, "rb") as f:
                        f.seek(start)
                        rem = length
                        while rem > 0:
                            chunk = f.read(min(262144, rem))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            with stats_lock:
                                media_stats["bytes"] += len(chunk)
                            rem -= len(chunk)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass
                return

            if p in ("/", "/index.html"):
                html = (dist_dir / "index.html").read_text(encoding="utf-8").replace("</body>", harness_js + "</body>")
                data = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return

            fpath = dist_dir / p.lstrip("/")
            if fpath.is_file():
                data = fpath.read_bytes()
                ct, _ = mimetypes.guess_type(str(fpath))
                if p.endswith(".js"):
                    ct = "application/javascript"
                elif p.endswith(".wasm"):
                    ct = "application/wasm"
                elif p.endswith(".gz"):
                    ct = "application/gzip"
                self.send_response(200)
                self.send_header("Content-Type", ct or "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            self.send_error(404)

    server = ThreadedHTTPServer(("127.0.0.1", 0), DistTestHandler)
    port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        _run_headless_chrome(
            f"http://127.0.0.1:{port}/#talk/{ep_id}",
            done,
            timeout_sec=timeout_sec,
            extra_args=(f"--window-size={window_size}",),
        )
    finally:
        server.shutdown()
        server.server_close()

    assert "data" in report, f"Headless Chrome {ep_id} test did not report back"
    assert "error" not in report["data"], f"Headless Chrome JS error: {report['data'].get('error')}"
    report["data"]["serverMediaStats"] = media_stats
    return report["data"]


# ==============================================================================
# 1. Fast Pure-JS Logic Test (No dist/ Required)
# ==============================================================================

def test_browser_js_worker_and_word_sync_unit_logic(lexicon_db):
    """
    Executes real db_worker.js and word_sync.js in a single headless Chrome session (no dist/ needed):
    - db_worker.js: Pali diacritic folding, Damerau-Levenshtein, fuzzy thresholds/tie-breaking,
      quorum queries, stopword filtering, prefix term safety.
    - word_sync.js: triple-mode state machine, decoupled reader guard, greedy multi-word Pali
      phrase highlighting, decimal-preserving splitSentences, hyphenated compound coalescing.
    """
    _require_chrome()
    worker_js = (STATIC_DIR / "db_worker.js").read_text(encoding="utf-8")
    word_sync_js = (STATIC_DIR / "word_sync.js").read_text(encoding="utf-8")
    all_terms_json = json.dumps(lexicon_db.get_all_terms(), ensure_ascii=False)
    report: dict = {}
    done = threading.Event()

    class JsLogicHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            report.update(json.loads(self.rfile.read(length).decode("utf-8")))
            self.send_response(200)
            self.end_headers()
            done.set()

        def do_GET(self):
            if self.path == "/db_worker.js":
                raw = worker_js.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            if self.path == "/word_sync.js":
                raw = word_sync_js.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>
            <div id="container">
              <div id="transcript-sticky-toolbar">
                <div id="segmented-word-sync-control">
                  <button class="seg-btn" data-mode="off">Off</button>
                  <button class="seg-btn" data-mode="on">On</button>
                  <button class="seg-btn active" data-mode="track">Track</button>
                </div>
              </div>
            </div>
            <div id="phrase-box"></div>
            <script>if (typeof importScripts === 'undefined') {{ window.importScripts = () => {{}}; }}</script>
            <script src="/db_worker.js"></script>
            <script src="/word_sync.js"></script>
            <script>
            (async () => {{
                // --- Part A: db_worker.js fuzzy logic ---
                const f1 = foldDiacritics('ānāpānasati');
                const f2 = foldDiacritics('jhāna');
                const f3 = foldDiacritics('mettā');
                const f4 = foldDiacritics('Paṭiccasamuppāda');
                const f5 = foldDiacritics('Saṅgha');

                const d1 = damerauLevenshtein('breath', 'breathe', 2);
                const d2 = damerauLevenshtein('countng', 'counting', 2);
                const d3 = damerauLevenshtein('teh', 'the', 2);
                const d4 = damerauLevenshtein('samadhi', 'xyz123', 2);
                const d5 = damerauLevenshtein('nobel', 'noble', 2);

                const qCombos = generateQuorumQueries(['noble', 'eightfold', 'path']);

                vocabList = [
                    {{ word: 'breath', count: 150 }},
                    {{ word: 'breathing', count: 80 }},
                    {{ word: 'counting', count: 45 }},
                    {{ word: 'anapanasati', count: 25 }},
                    {{ word: 'samadhi', count: 90 }},
                    {{ word: 'noble', count: 110 }},
                    {{ word: 'truths', count: 85 }},
                    {{ word: 'meditation', count: 200 }},
                    {{ word: 'brave', count: 10 }},
                    {{ word: 'brake', count: 50 }},
                    {{ word: 'success', count: 100 }}
                ];
                vocabSet = new Set(vocabList.map(v => v.word));

                const c1 = correctFuzzyWord('countng');
                const c2 = correctFuzzyWord('anapanasaty');
                const c3 = correctFuzzyWord('nobel');
                const c4 = correctFuzzyWord('the');
                const c5 = correctFuzzyWord('meditaton');
                const c6 = correctFuzzyWord('brase');
                const c7 = correctFuzzyWord('succeed');
                const c8 = correctFuzzyWord('mind');

                const cw1 = getContentWords(['mindfulness', 'of', 'breathing']);
                const p1 = toPrefixTerm('of');
                const p2 = toPrefixTerm('4');
                const p3 = toPrefixTerm('breathing');

                // --- Part B: word_sync.js state machine & highlighting ---
                WordSync.init();
                const defaultMode = WordSync.mode;
                const defaultEnabled = WordSync.enabled;
                WordSync.setMode('on');
                const onMode = WordSync.mode;
                WordSync.setMode('off');
                const offMode = WordSync.mode;
                const offEnabled = WordSync.enabled;
                WordSync.cycleMode();
                const cycle1 = WordSync.mode;
                WordSync.cycleMode();
                const cycle2 = WordSync.mode;
                WordSync.cycleMode();
                const cycle3 = WordSync.mode;

                // Decoupled reader guard
                WordSync.setMode('on');
                WordSync.currentEpisodeId = 'talk_b';
                WordSync.playingEpisodeId = 'talk_a';
                WordSync.words = [{{ s: 0, e: 1, domId: 'test-w1' }}, {{ s: 1, e: 2, domId: 'test-w2' }}];
                const dummySpan = document.createElement('span');
                dummySpan.id = 'test-w2';
                document.body.appendChild(dummySpan);
                WordSync.update(1.5);
                const decoupledActiveSpan = WordSync.activeWordEl;
                WordSync.playingEpisodeId = 'talk_b';
                WordSync.update(1.5);
                const matchedActiveSpanId = WordSync.activeWordEl ? WordSync.activeWordEl.id : null;

                // Decimal sentence splitting
                const testSents = WordSync.splitSentences('Here from 6.15 onwards and 5.30 to 6.15. "Let it go." That is peace.');

                // Multi-word canonical Pali phrase highlighting
                const terms = {all_terms_json};
                WordSync.setPaliTerms(terms);
                const sampleText = "It is defined in the Sabbasava Sutta, which is the second sutta of the Majjhima Nikaya, explaining Yoniso Manasikara.";
                const rawTokens = sampleText.trim().split(/\\s+/);
                WordSync.words = rawTokens.map((t, i) => ({{
                    s: 100 + i * 0.5,
                    e: 100 + i * 0.5 + 0.4,
                    turnIdx: 18,
                    wordIdxInTurn: i,
                    id: 'tw-' + i
                }}));
                WordSync.turnWordMap[18] = WordSync.words;
                const phraseBox = document.getElementById('phrase-box');
                phraseBox.innerHTML = WordSync.formatTurnParagraphs(sampleText, 18);
                const paliSpans = Array.from(phraseBox.querySelectorAll('.pali-term')).map(el => ({{
                    text: el.textContent,
                    pali: el.dataset.pali,
                    isPhrase: el.classList.contains('pali-phrase'),
                    id: el.id,
                    start: parseFloat(el.dataset.start),
                    end: parseFloat(el.dataset.end)
                }}));
                const majjhimaDomId = WordSync.words[14].domId;
                const nikayaDomId = WordSync.words[15].domId;

                await fetch('/report', {{
                    method: 'POST',
                    headers: {{ 'Content-Type': 'application/json' }},
                    body: JSON.stringify({{
                        f1, f2, f3, f4, f5, d1, d2, d3, d4, d5, qCombos,
                        c1, c2, c3, c4, c5, c6, c7, c8, cw1, p1, p2, p3,
                        defaultMode, defaultEnabled, onMode, offMode, offEnabled,
                        cycle1, cycle2, cycle3, decoupledActiveSpan, matchedActiveSpanId,
                        testSents, paliSpans, majjhimaDomId, nikayaDomId
                    }})
                }});
            }})();
            </script></body></html>""".encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

    class ThreadedHTTPServer(http.server.ThreadingHTTPServer):
        daemon_threads = True

    server = ThreadedHTTPServer(("127.0.0.1", 0), JsLogicHandler)
    port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        _run_headless_chrome(f"http://127.0.0.1:{port}/", done, timeout_sec=20.0)
    finally:
        server.shutdown()
        server.server_close()

    assert report, "Headless JS logic runner did not report back"
    assert report["f1"] == "anapanasati"
    assert report["f2"] == "jhana"
    assert report["f3"] == "metta"
    assert report["f4"] == "paticcasamuppada"
    assert report["f5"] == "sangha"

    assert (report["d1"], report["d2"], report["d3"], report["d5"]) == (1, 1, 1, 1)
    assert report["d4"] >= 2
    assert "(noble* AND eightfold*)" in report["qCombos"]
    assert report["c1"] == "counting"
    assert report["c2"] == "anapanasati"
    assert report["c3"] == "noble"
    assert report["c4"] == "the"
    assert report["c5"] == "meditation"
    assert report["c6"] == "brake"
    assert report["c7"] == "succeed"
    assert report["c8"] == "mind"
    assert report["cw1"] == {"contentWords": ["mindfulness", "breathing"], "hasContentWords": True}
    assert (report["p1"], report["p2"], report["p3"]) == ("of", "4", "breathing*")

    assert report["defaultMode"] == "track" and report["defaultEnabled"] is True
    assert report["onMode"] == "on"
    assert report["offMode"] == "off" and report["offEnabled"] is False
    assert (report["cycle1"], report["cycle2"], report["cycle3"]) == ("on", "track", "off")
    assert report["decoupledActiveSpan"] is None
    assert report["matchedActiveSpanId"] == "test-w2"
    assert report["testSents"] == [
        "Here from 6.15 onwards and 5.30 to 6.15.",
        '"Let it go."',
        "That is peace.",
    ]

    pali_keys = [s["pali"] for s in report["paliSpans"]]
    assert {"sabbasava sutta", "sutta", "majjhima nikaya", "yoniso manasikara"}.issubset(pali_keys)
    assert "majjhima" not in pali_keys and "nikaya" not in pali_keys
    mn_span = next(s for s in report["paliSpans"] if s["pali"] == "majjhima nikaya")
    assert mn_span["isPhrase"] is True
    assert abs(mn_span["start"] - 107.0) < 0.01 and abs(mn_span["end"] - 107.9) < 0.01
    assert report["majjhimaDomId"] == mn_span["id"]
    assert report["nikayaDomId"] == mn_span["id"]


# ==============================================================================
# 2. Dist PWA Worker, Search, Browse & Archive Notes E2E
# ==============================================================================

def test_browser_dist_pwa_search_and_browse_e2e():
    """
    Consolidated E2E verification against built dist/ in headless Chrome:
    1. Standalone db_worker.js sharded load, FTS search, episode & words retrieval.
    2. #stat-episodes / #browse-count-badge parity and #notes view hydration.
    3. Multi-faceted Browse filtering (Any/All teachers, years/eras, title + whole-word + diacritic
       folding, duration buckets + custom min/max + sort, collection + chip removal, reset).
    4. Multi-faceted Search filtering, 50-per-page pagination, stopword suppression, and exact
       phrase jump into transcript drawer without toolbar/playerbar occlusion.
    """
    dist_dir = _require_dist()
    _require_chrome()
    report: dict = {}
    done = threading.Event()

    class ConsolidatedSearchBrowseHandler(StaticPreviewHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            if self.path == "/__e2e_report":
                length = int(self.headers.get("Content-Length", 0))
                report.update(json.loads(self.rfile.read(length).decode("utf-8")))
                self.send_response(200)
                self.end_headers()
                done.set()
                return
            self.send_error(404)

        def do_GET(self):
            if self.path == "/__pwa_sb_harness.html":
                raw_html = (dist_dir / "index.html").read_text(encoding="utf-8")
                harness_js = r"""
                <script>
                (async () => {
                  const res = { ok: false };
                  const wait = ms => new Promise(r => setTimeout(r, ms));
                  const waitFor = async (fn, msg, timeoutMs = 45000) => {
                    const start = Date.now();
                    while (Date.now() - start < timeoutMs) {
                      const val = fn();
                      if (val) return val;
                      await wait(60);
                    }
                    throw new Error('Timed out waiting for: ' + msg);
                  };
                  try {
                    HTMLMediaElement.prototype.play = function() { return Promise.resolve(); };

                    // 1. Direct worker verification
                    const worker = new Worker('./db_worker.js');
                    let seq = 0;
                    const pending = new Map();
                    worker.onmessage = (e) => {
                      const { id, success, data, error } = e.data || {};
                      if (pending.has(id)) {
                        const p = pending.get(id);
                        pending.delete(id);
                        if (success) p.resolve(data);
                        else p.reject(new Error(error || 'worker error'));
                      }
                    };
                    const call = (type, payload) => new Promise((resolve, reject) => {
                      const id = ++seq;
                      pending.set(id, { resolve, reject });
                      worker.postMessage({ id, type, payload });
                    });
                    res.workerInit = await call('init', { manifestUrl: './db_manifest.json' });
                    res.workerStats = await call('get_stats');
                    const wSearch = await call('search', { query: 'breath', limit: 20 });
                    const sampleId = wSearch.results[0].episode_id;
                    const wEp = await call('get_episode', { episodeId: sampleId });
                    const wWords = await call('get_episode_words', { episodeId: sampleId });
                    res.workerSearchCount = wSearch.results.length;
                    res.workerSegCount = wEp.segments.length;
                    res.workerWordsByteLen = wWords.byteLength;
                    worker.terminate();

                    // 2. Boot UI & Archive Notes parity
                    await waitFor(() => {
                      const b = document.getElementById('browse-count-badge')?.textContent?.trim();
                      const s = document.getElementById('stat-episodes')?.textContent?.trim();
                      const cards = document.querySelectorAll('#browse-episodes-grid .episode-card').length;
                      const teachers = document.querySelectorAll('#browse-teachers-list input[data-teacher-slug]').length;
                      return b && b !== '0' && s && !s.includes('Loading') && cards > 0 && teachers > 5;
                    }, 'UI boot');
                    res.statText = document.getElementById('stat-episodes').textContent.trim();
                    res.browseBadge = document.getElementById('browse-count-badge').textContent.trim();
                    res.hasBrowseToggle = Boolean(document.getElementById('browse-transcribed-only-btn'));

                    document.getElementById('tab-notes-btn').click();
                    await waitFor(() => document.getElementById('notes-view')?.classList.contains('active'), 'notes tab');
                    res.notesTranscribed = document.getElementById('notes-tbl-transcribed')?.textContent?.trim();
                    res.notesTableRows = document.querySelectorAll('#notes-view .notes-table tbody tr').length;

                    // 3. Browse multi-faceted filtering
                    const getBrowseCount = () => parseInt(document.getElementById('browse-count-badge')?.textContent?.trim() || '0', 10);
                    document.getElementById('tab-browse-btn').click();
                    await waitFor(() => document.getElementById('browse-view')?.classList.contains('active'), 'browse tab');
                    res.initialTotal = getBrowseCount();

                    const brahmCb = document.querySelector('#browse-teachers-list input[data-teacher-slug="ajahn_brahm"]');
                    const brahmaliCb = document.querySelector('#browse-teachers-list input[data-teacher-slug="ajahn_brahmali"]');
                    brahmCb.click();
                    await waitFor(() => getBrowseCount() < res.initialTotal && getBrowseCount() > 1000, 'brahm filter');
                    res.brahmOnlyCount = getBrowseCount();
                    brahmaliCb.click();
                    await waitFor(() => getBrowseCount() > res.brahmOnlyCount, 'brahm OR brahmali');
                    res.brahmOrBrahmaliCount = getBrowseCount();
                    document.getElementById('btn-teacher-mode-all').click();
                    await waitFor(() => getBrowseCount() > 0 && getBrowseCount() < 50, 'brahm AND brahmali');
                    res.brahmAndBrahmaliCount = getBrowseCount();

                    document.getElementById('browse-reset-filters-btn').click();
                    await waitFor(() => getBrowseCount() === res.initialTotal, 'browse reset 1');

                    const setInput = (el, val) => { el.value = val; el.dispatchEvent(new Event('input', { bubbles: true })); };
                    const titleInput = document.getElementById('browse-title-input');
                    setInput(titleInput, 'AN');
                    await waitFor(() => getBrowseCount() > 500, 'AN substr');
                    res.anSubstrCount = getBrowseCount();
                    document.getElementById('browse-title-word-checkbox').click();
                    await waitFor(() => getBrowseCount() > 20 && getBrowseCount() < 100, 'AN whole word');
                    res.anWholeWordCount = getBrowseCount();

                    document.getElementById('browse-reset-filters-btn').click();
                    await waitFor(() => getBrowseCount() === res.initialTotal, 'browse reset 2');
                    setInput(titleInput, 'dhatu');
                    await waitFor(() => getBrowseCount() > 0 && getBrowseCount() < 50, 'dhatu diacritic');
                    res.dhatuTitles = Array.from(document.querySelectorAll('#browse-episodes-grid .episode-title')).map(e => e.textContent.trim());

                    document.getElementById('browse-reset-filters-btn').click();
                    await waitFor(() => getBrowseCount() === res.initialTotal, 'browse reset 3');
                    document.querySelector('#browse-collections-list input[data-collection="mn"]').click();
                    await waitFor(() => getBrowseCount() > 100 && getBrowseCount() < 250, 'mn col');
                    res.mnCollectionCount = getBrowseCount();
                    document.querySelector('#browse-active-chips .browse-filter-chip[data-remove-col="mn"]').click();
                    await waitFor(() => getBrowseCount() === res.initialTotal, 'browse chip remove');

                    // 4. Search multi-faceted filtering, pagination, and exact phrase jump
                    document.getElementById('tab-search-btn').click();
                    await waitFor(() => document.getElementById('search-view')?.classList.contains('active'), 'search tab');
                    const searchInput = document.getElementById('search-input');
                    const getSearchCount = () => Number(document.getElementById('search-count-badge').textContent || '0');

                    setInput(searchInput, 'jhana');
                    await waitFor(() => getSearchCount() > 50, 'jhana search');
                    res.jhanaAllCount = getSearchCount();
                    document.querySelector('#search-teachers-list input[data-teacher-slug="ajahn_brahm"]').click();
                    await waitFor(() => getSearchCount() > 0 && getSearchCount() < res.jhanaAllCount, 'jhana brahm');
                    res.jhanaBrahmCount = getSearchCount();
                    document.getElementById('reset-filters-btn').click();
                    await waitFor(() => document.getElementById('search-empty-state').style.display === 'block', 'search reset');

                    setInput(searchInput, 'mindfulness of breathing');
                    await waitFor(() => {
                      const list = document.getElementById('search-results-list');
                      const cards = document.querySelectorAll('#search-results-list .result-card');
                      const firstCtx = document.querySelector('#search-results-list .sentence-context-text');
                      return list && list.style.display !== 'none' &&
                        cards.length === 50 &&
                        getSearchCount() > 50 &&
                        firstCtx && firstCtx.textContent.toLowerCase().includes('mindfulness');
                    }, 'search page 1');
                    const p1Bold = Array.from(document.querySelectorAll('#search-results-list .sentence-context-text b'))
                      .map(el => el.textContent.trim().toLowerCase());
                    res.p1Ids = Array.from(document.querySelectorAll('#search-results-list .result-card')).map(el => el.dataset.epId);
                    res.p1BadOfBold = p1Bold.filter(w => ['of', 'off', 'often', 'offer'].includes(w));
                    res.p1PhraseBoldCount = p1Bold.filter(w => w.includes('mindfulness of breathing')).length;

                    document.getElementById('btn-search-next').click();
                    await waitFor(() => (document.getElementById('search-page-indicator')?.textContent || '').includes('51'), 'search page 2');
                    res.p2Ids = Array.from(document.querySelectorAll('#search-results-list .result-card')).map(el => el.dataset.epId);
                    document.getElementById('btn-search-prev').click();
                    await waitFor(() => (document.getElementById('search-page-indicator')?.textContent || '').includes('1–50'), 'search back page 1');

                    // Jump to 3 consecutive exact phrase matches
                    const allRows = Array.from(document.querySelectorAll('#search-results-list .sentence-match-row'));
                    const seenEps = new Set();
                    const picked = [];
                    for (const r of allRows) {
                      if (!seenEps.has(r.dataset.epId)) {
                        seenEps.add(r.dataset.epId);
                        picked.push({ epId: r.dataset.epId, turnIdx: Number(r.dataset.turnIdx), wordOff: Number(r.dataset.wordOffset) });
                        if (picked.length >= 3) break;
                      }
                    }
                    res.jumps = [];
                    for (const p of picked) {
                      document.getElementById('tab-search-btn').click();
                      await wait(40);
                      const rowEl = document.querySelector(
                        `.sentence-match-row[data-ep-id="${p.epId}"][data-turn-idx="${p.turnIdx}"][data-word-offset="${p.wordOff}"]`
                      );
                      rowEl.click();
                      await waitFor(() =>
                        window.WordSync &&
                        window.WordSync.currentEpisodeId === p.epId &&
                        window.WordSync.turnWordMap &&
                        window.WordSync.turnWordMap[p.turnIdx] &&
                        document.querySelector('#drawer-turns-container .active-word'),
                        'jump ' + p.epId
                      );
                      await wait(200);
                      const activeWord = document.querySelector('#drawer-turns-container .active-word');
                      const flashedSent = document.querySelector('#drawer-turns-container .target-sentence-flash');
                      const toolbar = document.getElementById('transcript-sticky-toolbar');
                      const playerBar = document.getElementById('audio-player-bar');
                      const rect = (activeWord || flashedSent).getBoundingClientRect();
                      res.jumps.push({
                        hasActiveWord: Boolean(activeWord),
                        hasFlashedSent: Boolean(flashedSent),
                        sentContainsPhrase: flashedSent ? flashedSent.textContent.toLowerCase().includes('mindfulness of breathing') : false,
                        rectTop: Math.round(rect.top),
                        rectBottom: Math.round(rect.bottom),
                        toolbarBottom: Math.round(toolbar ? Math.max(0, toolbar.getBoundingClientRect().bottom) : 0),
                        playerTop: Math.round(playerBar ? Math.min(window.innerHeight, playerBar.getBoundingClientRect().top) : window.innerHeight),
                      });
                    }
                    res.ok = true;
                  } catch (err) {
                    res.error = err && err.stack ? err.stack : String(err);
                  }
                  await fetch('/__e2e_report', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(res),
                  });
                })();
                </script>
                """
                injected = raw_html.replace("</body>", harness_js + "\n</body>").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(injected)))
                self.end_headers()
                self.wfile.write(injected)
                return
            super().do_GET()

    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        lambda *args, **kwargs: ConsolidatedSearchBrowseHandler(*args, directory=str(dist_dir), **kwargs),
    )
    port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        _run_headless_chrome(
            f"http://127.0.0.1:{port}/__pwa_sb_harness.html",
            done,
            timeout_sec=90.0,
            extra_args=("--window-size=1280,850",),
        )
    finally:
        server.shutdown()
        server.server_close()

    assert report.get("ok") is True, f"Consolidated PWA/Search/Browse E2E failed: {report}"
    assert report["workerInit"]["sharded"] is True
    assert report["workerStats"]["transcribed_episodes"] >= 2500
    assert report["workerSearchCount"] > 0 and report["workerSegCount"] > 0 and report["workerWordsByteLen"] > 100

    manifest = json.loads((dist_dir / "db_manifest.json").read_text(encoding="utf-8"))
    expected_trans = str(manifest["transcribed_episodes"])
    assert report["hasBrowseToggle"] is False
    assert report["browseBadge"] == expected_trans
    assert f"{int(expected_trans):,} transcribed talks" in report["statText"]
    assert report["notesTranscribed"] == f"{int(expected_trans):,}"
    assert report["notesTableRows"] >= 8

    assert report["brahmOnlyCount"] < 2000
    assert report["brahmOrBrahmaliCount"] > report["brahmOnlyCount"]
    assert 1 <= report["brahmAndBrahmaliCount"] < 25
    assert report["anSubstrCount"] > 500 and 20 <= report["anWholeWordCount"] <= 80
    assert any("Dhātuvibhaṅga" in t or "Dhatu" in t for t in report["dhatuTitles"])
    assert 100 <= report["mnCollectionCount"] <= 250

    assert report["jhanaAllCount"] > report["jhanaBrahmCount"] > 0
    assert len(report["p1Ids"]) == 50 and len(report["p2Ids"]) >= 1
    assert set(report["p1Ids"]).isdisjoint(set(report["p2Ids"]))
    assert report["p1BadOfBold"] == [] and report["p1PhraseBoldCount"] > 0
    assert len(report["jumps"]) == 3
    for j in report["jumps"]:
        assert j["hasActiveWord"] and j["hasFlashedSent"] and j["sentContainsPhrase"]
        assert j["rectTop"] >= j["toolbarBottom"] - 2
        assert j["rectBottom"] <= j["playerTop"] + 2


# ==============================================================================
# 3. Dist Layout, Streaming, Quota Resilience & Continuous Shard Sync E2E
# ==============================================================================

def test_browser_dist_layout_streaming_and_shard_sync_e2e():
    """
    Consolidated E2E verification against built dist/ in headless Chrome:
    Part 1: App-shell grid layout (412x915 mobile + 1280x800 desktop), zero horizontal overflow
      across 320px/393px/768px/1280px, Lexicon Companion scroll/wheel isolation, and IDB quota abort resilience.
    Part 2: Fresh origin OPFS continuous background shard sync, foreground preemption/promotion,
      cached zero-network reads, and Non-OPFS IDB fallback continuous sync.
    """
    dist_dir = _require_dist()
    _require_chrome()

    # --- Part 1: Layout + Companion + Quota Worker ---
    report_layout: dict = {}
    done_layout = threading.Event()

    class LayoutQuotaHandler(StaticPreviewHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            if self.path == "/__layout_report":
                length = int(self.headers.get("Content-Length", 0))
                report_layout.update(json.loads(self.rfile.read(length).decode("utf-8")))
                self.send_response(200)
                self.end_headers()
                done_layout.set()
                return
            self.send_error(404)

        def do_GET(self):
            if self.path == "/__quota_worker.js":
                js = b"""
                const origPut = IDBObjectStore.prototype.put;
                IDBObjectStore.prototype.put = function (...args) {
                  const req = origPut.apply(this, args);
                  try { this.transaction.abort(); } catch (_) {}
                  return req;
                };
                const origImportScripts = self.importScripts;
                self.importScripts = function (...args) {
                  origImportScripts.apply(self, args);
                  if (typeof self.sqlite3InitModule === 'function' && !self.__hookedSqlite3) {
                    self.__hookedSqlite3 = true;
                    const origInit = self.sqlite3InitModule;
                    self.sqlite3InitModule = async (cfg) => {
                      const s3 = await origInit(cfg);
                      s3.installOpfsSAHPoolVfs = undefined;
                      return s3;
                    };
                  }
                };
                importScripts('./db_worker.js');
                """
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(js)))
                self.end_headers()
                self.wfile.write(js)
                return

            if self.path == "/__layout_host.html":
                html = r"""<!DOCTYPE html>
                <html><head><meta charset="utf-8"></head>
                <body style="margin:0;padding:0;">
                <iframe id="f" style="border:0;width:393px;height:851px;display:block;" src="about:blank"></iframe>
                <script>
                (async () => {
                  const wait = ms => new Promise(r => setTimeout(r, ms));
                  const waitFor = async (fn, msg, timeoutMs = 45000) => {
                    const start = Date.now();
                    while (Date.now() - start < timeoutMs) {
                      const val = fn();
                      if (val) return val;
                      await wait(60);
                    }
                    throw new Error('Timed out: ' + msg);
                  };
                  const out = { ok: false, viewports: {} };
                  try {
                    const frame = document.getElementById('f');
                    await new Promise(res => {
                      frame.onload = () => { if (frame.contentWindow.location.pathname === '/index.html') res(); };
                      frame.src = '/index.html#talk/pb9577355';
                    });
                    const doc = frame.contentDocument;
                    const win = frame.contentWindow;
                    await waitFor(() => doc.querySelectorAll('#drawer-turns-container .transcript-turn').length > 0 && doc.getElementById('app-loading-overlay')?.hidden === true, 'pb9577355 load');
                    await waitFor(() => doc.querySelectorAll('#transcript-lexicon-stack .lex-stack-card').length > 50, 'companion cards');

                    // Overflow & shell check across representative widths
                    for (const vp of [{ w: 320, h: 568 }, { w: 393, h: 851 }, { w: 768, h: 480 }, { w: 1280, h: 800 }]) {
                      frame.style.width = vp.w + 'px';
                      frame.style.height = vp.h + 'px';
                      await wait(140);
                      const mainEl = doc.getElementById('main-content');
                      const sbEl = doc.getElementById('app-sidebar');
                      const barEl = doc.getElementById('audio-player-bar');
                      const tbEl = doc.getElementById('transcript-sticky-toolbar');
                      out.viewports[vp.w] = {
                        docScrollW: doc.documentElement.scrollWidth,
                        docClientW: doc.documentElement.clientWidth,
                        docScrollH: doc.documentElement.scrollHeight,
                        docClientH: doc.documentElement.clientHeight,
                        winScrollY: win.scrollY,
                        sbRect: sbEl.getBoundingClientRect().toJSON(),
                        mainRect: mainEl.getBoundingClientRect().toJSON(),
                        barRect: barEl.getBoundingClientRect().toJSON(),
                        tbRect: tbEl.getBoundingClientRect().toJSON(),
                      };
                    }

                    // Companion wheel & scroll isolation on desktop
                    const mainEl = doc.getElementById('main-content');
                    const stack = doc.getElementById('transcript-lexicon-stack');
                    const ws = win.WordSync;
                    mainEl.scrollTop = 0;
                    stack.scrollTop = 0;
                    await wait(40);
                    ws.setMode('track');
                    ws.playingEpisodeId = ws.currentEpisodeId;
                    const paliWords = Array.from(doc.querySelectorAll('#drawer-turns-container .transcript-word.pali-term[data-pali]'));
                    const wordTarget = paliWords[Math.min(40, Math.max(0, paliWords.length - 1))];
                    if (wordTarget) {
                      ws.update(parseFloat(wordTarget.dataset.start) + 0.05);
                      await wait(450);
                    }
                    out.stackScrolledWithoutWindow = (Math.round(mainEl.scrollTop) === 0 && Math.round(win.scrollY) === 0 && stack.scrollTop > 0);
                    ws.setMode('on');
                    ws._userInteractedAt = 0;
                    stack.dispatchEvent(new win.WheelEvent('wheel', { bubbles: true, deltaY: 120 }));
                    out.wheelCompanionIgnored = (ws._userInteractedAt === 0);
                    doc.getElementById('drawer-turns-container').dispatchEvent(new win.WheelEvent('wheel', { bubbles: true, deltaY: 120 }));
                    out.wheelTranscriptPauses = (ws._userInteractedAt > 0);

                    // Quota-abort worker resilience
                    const qWorker = new Worker('/__quota_worker.js');
                    let seq = 0;
                    const pending = new Map();
                    const progressEvents = [];
                    qWorker.onmessage = (e) => {
                      const { id, success, data, error, type } = e.data || {};
                      if (type === 'db_load_progress') { progressEvents.push(data); return; }
                      if (pending.has(id)) {
                        const p = pending.get(id);
                        pending.delete(id);
                        if (success) p.resolve(data); else p.reject(new Error(error || 'worker err'));
                      }
                    };
                    const qCall = (type, payload) => new Promise((resolve, reject) => {
                      const id = ++seq;
                      pending.set(id, { resolve, reject });
                      qWorker.postMessage({ id, type, payload });
                    });
                    const qInit = await qCall('init', { manifestUrl: './db_manifest.json' });
                    const qEp = await qCall('get_episode', { episodeId: 'pb9577355' });
                    qWorker.terminate();
                    out.quotaInitSharded = Boolean(qInit && qInit.sharded);
                    out.quotaSegCount = qEp && Array.isArray(qEp.segments) ? qEp.segments.length : 0;
                    out.hasProgress = progressEvents.some(ev => ev && ev.active && ev.label);
                    out.ok = true;
                  } catch (err) {
                    out.error = err && err.stack ? err.stack : String(err);
                  }
                  await fetch('/__layout_report', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(out),
                  });
                })();
                </script></body></html>"""
                raw = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            super().do_GET()

    srv1 = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        lambda *args, **kwargs: LayoutQuotaHandler(*args, directory=str(dist_dir), **kwargs),
    )
    threading.Thread(target=srv1.serve_forever, daemon=True).start()
    try:
        _run_headless_chrome(
            f"http://127.0.0.1:{srv1.server_port}/__layout_host.html",
            done_layout,
            timeout_sec=60.0,
        )
    finally:
        srv1.shutdown()
        srv1.server_close()

    assert report_layout.get("ok") is True, f"Layout/Quota E2E failed: {report_layout}"
    for vw_str, st in report_layout["viewports"].items():
        assert st["docScrollW"] <= st["docClientW"], f"Horizontal overflow at {vw_str}px: {st}"
        assert st["docScrollH"] <= st["docClientH"], f"Outer document scrolled vertically at {vw_str}px: {st}"
        assert st["winScrollY"] == 0
    assert report_layout["stackScrolledWithoutWindow"] is True
    assert report_layout["wheelCompanionIgnored"] is True
    assert report_layout["wheelTranscriptPauses"] is True
    assert report_layout["quotaInitSharded"] is True
    assert report_layout["quotaSegCount"] > 0
    assert report_layout["hasProgress"] is True

    # --- Part 2: Fresh Origin Continuous Shard Sync + Preemption + IDB Fallback ---
    with tempfile.TemporaryDirectory() as tmp_core_dir:
        core_db_path = Path(tmp_core_dir) / "core.db"
        core_db_path.write_bytes(gzip.decompress((dist_dir / "core.db.gz").read_bytes()))
        conn = sqlite3.connect(core_db_path)
        try:
            ep_t1 = conn.execute(
                "SELECT id FROM episodes WHERE is_transcribed = 1 AND talks_shard = 1 AND words_shard IS NOT NULL LIMIT 1;"
            ).fetchone()[0]
            ep_t3 = conn.execute(
                "SELECT id FROM episodes WHERE is_transcribed = 1 AND talks_shard = 3 AND words_shard IS NOT NULL LIMIT 1;"
            ).fetchone()[0]
            ep_t4 = conn.execute(
                "SELECT id FROM episodes WHERE is_transcribed = 1 AND talks_shard = 4 AND words_shard IS NOT NULL LIMIT 1;"
            ).fetchone()[0]
        finally:
            conn.close()

    report_sync: dict = {}
    done_sync = threading.Event()
    shard_gets: dict[str, int] = {}
    shard_locks = {
        "talks_1.db.gz": {"armed": True, "started": threading.Event(), "release": threading.Event(), "active": 0},
        "talks_3.db.gz": {"armed": True, "started": threading.Event(), "release": threading.Event(), "active": 0},
    }
    state_lock = threading.Lock()

    class ContinuousSyncHandler(StaticPreviewHandler):
        def log_message(self, format, *args):
            pass

        def do_POST(self):
            if self.path == "/__sync_report":
                length = int(self.headers.get("Content-Length", 0))
                report_sync.update(json.loads(self.rfile.read(length).decode("utf-8")))
                self.send_response(200)
                self.end_headers()
                done_sync.set()
                return
            if self.path.startswith("/__release/"):
                shard_file = self.path.split("/__release/", 1)[1].split("?")[0]
                gate = shard_locks.get(shard_file)
                if gate:
                    gate["armed"] = False
                    gate["release"].set()
                self.send_response(200)
                self.end_headers()
                return
            self.send_error(404)

        def do_GET(self):
            clean_path = self.path.split("?", 1)[0].lstrip("/")
            if clean_path == "__idb_worker.js":
                js = b"""
                const origImportScripts = self.importScripts;
                self.importScripts = function (...args) {
                  origImportScripts.apply(self, args);
                  if (typeof self.sqlite3InitModule === 'function' && !self.__hookedSqlite3) {
                    self.__hookedSqlite3 = true;
                    const origInit = self.sqlite3InitModule;
                    self.sqlite3InitModule = async (cfg) => {
                      const s3 = await origInit(cfg);
                      s3.installOpfsSAHPoolVfs = undefined;
                      return s3;
                    };
                  }
                };
                importScripts('./db_worker.js');
                """
                self.send_response(200)
                self.send_header("Content-Type", "application/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(js)))
                self.end_headers()
                self.wfile.write(js)
                return

            if clean_path == "__sync_harness.html":
                html = f"""<!DOCTYPE html>
                <html><head><meta charset="utf-8"></head>
                <body style="margin:0;padding:0;">
                <iframe id="f" style="border:0;width:1280px;height:800px;display:block;" src="about:blank"></iframe>
                <script>
                (async () => {{
                  const EP_T1 = {json.dumps(ep_t1)};
                  const EP_T3 = {json.dumps(ep_t3)};
                  const EP_T4 = {json.dumps(ep_t4)};
                  const wait = ms => new Promise(r => setTimeout(r, ms));
                  const waitFor = async (fn, msg, timeoutMs = 45000) => {{
                    const start = Date.now();
                    while (Date.now() - start < timeoutMs) {{
                      const val = await fn();
                      if (val) return val;
                      await wait(30);
                    }}
                    throw new Error('Timed out: ' + msg);
                  }};

                  const out = {{ ok: false, errors: [] }};
                  try {{
                    const frame = document.getElementById('f');
                    await new Promise(res => {{
                      frame.onload = () => {{ if (frame.contentWindow.location.pathname === '/index.html') res(); }};
                      frame.src = '/index.html#home';
                    }});
                    const doc = frame.contentDocument;
                    const win = frame.contentWindow;
                    win.addEventListener('error', (e) => out.errors.push(String(e.message || e.error || e)));
                    win.addEventListener('unhandledrejection', (e) => out.errors.push(String(e.reason || e)));

                    await waitFor(() => {{
                      const ov = doc.getElementById('app-loading-overlay');
                      return ov && ov.hidden === true && doc.getElementById('home-view');
                    }}, 'home ready');

                    const initialT1State = await waitFor(async () => {{
                      const st = await (await fetch('/api/__shard_state', {{ cache: 'no-store' }})).json();
                      return st.started.includes('talks_1.db.gz') ? st : null;
                    }}, 'talks_1 start');
                    const initialT1Gets = initialT1State.gets['talks_1.db.gz'] || 0;

                    win.location.hash = '#talk/' + EP_T3;
                    out.t3PopupLabel = await waitFor(() => {{
                      const ov = doc.getElementById('app-loading-overlay');
                      const lbl = (doc.getElementById('app-overlay-label')?.textContent || '');
                      return (ov && ov.hidden === false && /downloading transcript shard 3/i.test(lbl)) ? lbl : null;
                    }}, 'talks_3 popup');

                    await fetch('/__release/talks_3.db.gz', {{ method: 'POST' }});
                    out.t3TurnCount = await waitFor(() => {{
                      const turns = doc.querySelectorAll('#drawer-turns-container .transcript-turn');
                      const words = doc.querySelectorAll('#drawer-turns-container .transcript-word');
                      const ov = doc.getElementById('app-loading-overlay');
                      return (turns.length > 0 && words.length > 0 && ov && ov.hidden === true) ? turns.length : null;
                    }}, 'talks_3 open');
                    await wait(150);

                    const activeState = await waitFor(async () => {{
                      const st = await (await fetch('/api/__shard_state', {{ cache: 'no-store' }})).json();
                      return ((st.gets['talks_1.db.gz'] || 0) > initialT1Gets && st.active.includes('talks_1.db.gz')) ? st : null;
                    }}, 'talks_1 resumed');
                    const getsBeforePromote = activeState.gets['talks_1.db.gz'];

                    win.location.hash = '#talk/' + EP_T1;
                    out.t1PopupLabel = await waitFor(() => {{
                      const ov = doc.getElementById('app-loading-overlay');
                      const lbl = (doc.getElementById('app-overlay-label')?.textContent || '');
                      return (ov && ov.hidden === false && /downloading transcript shard 1/i.test(lbl)) ? lbl : null;
                    }}, 'talks_1 promoted popup');

                    await fetch('/__release/talks_1.db.gz', {{ method: 'POST' }});
                    out.t1TurnCount = await waitFor(() => {{
                      const turns = doc.querySelectorAll('#drawer-turns-container .transcript-turn');
                      const ov = doc.getElementById('app-loading-overlay');
                      return (turns.length > 0 && ov && ov.hidden === true) ? turns.length : null;
                    }}, 'talks_1 open');
                    const getsAfterPromote = (await (await fetch('/api/__shard_state', {{ cache: 'no-store' }})).json()).gets['talks_1.db.gz'];
                    out.t1PromotedWithoutDuplicateGet = (getsAfterPromote === getsBeforePromote);

                    out.offlineReadyText = await waitFor(() => {{
                      const txt = (doc.getElementById('stat-offline-sync')?.textContent || '');
                      return /Offline PWA ready/i.test(txt) ? txt : null;
                    }}, 'Offline PWA ready');

                    let overlayOpened = false;
                    const ovEl = doc.getElementById('app-loading-overlay');
                    const obs = new MutationObserver(() => {{ if (ovEl && ovEl.hidden === false) overlayOpened = true; }});
                    obs.observe(ovEl, {{ attributes: true, attributeFilter: ['hidden'] }});
                    const t4GetsBefore = (await (await fetch('/api/__shard_state', {{ cache: 'no-store' }})).json()).gets['talks_4.db.gz'] || 0;
                    win.location.hash = '#talk/' + EP_T4;
                    out.t4TurnCount = await waitFor(() => {{
                      const turns = doc.querySelectorAll('#drawer-turns-container .transcript-turn');
                      return (turns.length > 0 && ovEl.hidden === true) ? turns.length : null;
                    }}, 'cached talks_4 open');
                    obs.disconnect();
                    const t4GetsAfter = (await (await fetch('/api/__shard_state', {{ cache: 'no-store' }})).json()).gets['talks_4.db.gz'] || 0;
                    out.t4NoPopup = !overlayOpened;
                    out.t4NoNetworkGet = (t4GetsAfter === t4GetsBefore);

                    // IDB fallback continuous background sync
                    frame.src = 'about:blank';
                    const idbWorker = new Worker('/__idb_worker.js');
                    let seq = 0;
                    const pending = new Map();
                    let fullOfflineSyncEv = null;
                    idbWorker.onmessage = (e) => {{
                      const {{ id, success, data, error, type }} = e.data || {{}};
                      if (type === 'db_sync_progress' && data && data.fullOfflineReady) {{ fullOfflineSyncEv = data; return; }}
                      if (pending.has(id)) {{
                        const p = pending.get(id);
                        pending.delete(id);
                        if (success) p.resolve(data); else p.reject(new Error(error || 'worker error'));
                      }}
                    }};
                    const call = (type, payload) => new Promise((resolve, reject) => {{
                      const id = ++seq;
                      pending.set(id, {{ resolve, reject }});
                      idbWorker.postMessage({{ id, type, payload }});
                    }});
                    const idbInit = await call('init', {{ manifestUrl: './db_manifest.json' }});
                    await waitFor(() => fullOfflineSyncEv, 'IDB full sync', 45000);
                    const getsAfterIdbSync = Object.assign({{}}, (await (await fetch('/api/__shard_state', {{ cache: 'no-store' }})).json()).gets);
                    const idbEp1 = await call('get_episode', {{ episodeId: EP_T1 }});
                    const idbWords1 = await call('get_episode_words', {{ episodeId: EP_T1 }});
                    const getsAfterIdbReads = Object.assign({{}}, (await (await fetch('/api/__shard_state', {{ cache: 'no-store' }})).json()).gets);
                    idbWorker.terminate();

                    out.idbInitSharded = Boolean(idbInit && idbInit.sharded);
                    out.idbEp1Segments = idbEp1 && Array.isArray(idbEp1.segments) ? idbEp1.segments.length : 0;
                    out.idbWordsByteLen = idbWords1 ? idbWords1.byteLength : 0;
                    out.idbZeroNetworkOnCachedReads = (JSON.stringify(getsAfterIdbReads) === JSON.stringify(getsAfterIdbSync));
                    out.ok = true;
                  }} catch (err) {{
                    out.error = err && err.message ? err.message : String(err);
                  }}
                  await fetch('/__sync_report', {{
                    method: 'POST',
                    headers: {{ 'Content-Type': 'application/json' }},
                    body: JSON.stringify(out),
                  }});
                }})();
                </script></body></html>""".encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
                return

            if clean_path == "api/__shard_state":
                with state_lock:
                    payload = json.dumps({
                        "gets": dict(shard_gets),
                        "started": [k for k, v in shard_locks.items() if v["started"].is_set()],
                        "active": [k for k, v in shard_locks.items() if v["active"] > 0],
                    }).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return

            if clean_path.endswith(".db.gz") and clean_path != "core.db.gz":
                with state_lock:
                    shard_gets[clean_path] = shard_gets.get(clean_path, 0) + 1
                gate = shard_locks.get(clean_path)
                if gate and gate["armed"]:
                    data = (dist_dir / clean_path).read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    try:
                        with state_lock:
                            gate["active"] += 1
                        chunk = min(65536, len(data))
                        self.wfile.write(data[:chunk])
                        self.wfile.flush()
                        gate["started"].set()
                        gate["release"].wait(timeout=15.0)
                        if chunk < len(data):
                            self.wfile.write(data[chunk:])
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, OSError):
                        pass
                    finally:
                        with state_lock:
                            gate["active"] = max(0, gate["active"] - 1)
                    return

            super().do_GET()

    srv2 = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0),
        lambda *args, **kwargs: ContinuousSyncHandler(*args, directory=str(dist_dir), **kwargs),
    )
    srv2.handle_error = lambda request, client_address: None
    threading.Thread(target=srv2.serve_forever, daemon=True).start()
    try:
        _run_headless_chrome(
            f"http://127.0.0.1:{srv2.server_port}/__sync_harness.html",
            done_sync,
            timeout_sec=90.0,
        )
    finally:
        srv2.shutdown()
        srv2.server_close()

    assert report_sync.get("ok") is True, f"Continuous sync Chrome E2E failed: {report_sync}"
    assert report_sync.get("errors") == []
    assert "transcript shard 3" in report_sync.get("t3PopupLabel", "").lower()
    assert report_sync.get("t3TurnCount", 0) > 0
    assert "transcript shard 1" in report_sync.get("t1PopupLabel", "").lower()
    assert report_sync.get("t1TurnCount", 0) > 0
    assert report_sync.get("t1PromotedWithoutDuplicateGet") is True
    assert "offline pwa ready" in report_sync.get("offlineReadyText", "").lower()
    assert report_sync.get("t4TurnCount", 0) > 0
    assert report_sync.get("t4NoPopup") is True and report_sync.get("t4NoNetworkGet") is True
    assert report_sync.get("idbInitSharded") is True and report_sync.get("idbEp1Segments", 0) > 0
    assert report_sync.get("idbWordsByteLen", 0) > 100 and report_sync.get("idbZeroNetworkOnCachedReads") is True


# ==============================================================================
# 4. VBR MSE / Range Fallback / Firefox WordSync E2E
# ==============================================================================

def test_browser_vbr_mse_and_fallback_word_sync_e2e():
    """
    Verifies VBR streaming & WordSync parity against a dynamically selected local VBR episode:
    1. Chrome `mse_vbr` O(1) Range seeking (`seekOffset == 0.0`, <4 MB across jumps) and
       real WebAudio PCM cross-correlation <= 0.65s.
    2. Chrome automatic downgrade from `mse_vbr` to `patched_blob` when server returns 200 OK
       (refusing Range requests), still matching real WebAudio PCM <= 0.65s.
    3. If Firefox is installed, verifies Firefox `patched_blob` & raw `cdn` fallback seeking.
    """
    ep_id, mp3_path, bin_bytes = _find_episode_with_audio(
        ("pb28769672", "pb27802310", "pb28140290", "pb27940021"),
        require_vbr=True,
    )

    run_mse_js = f"""
    const ready = await waitUntil(() => {{
      const ws = window.WordSync;
      const cards = document.querySelectorAll('#transcript-lexicon-stack .lex-stack-card');
      return document.getElementById('tw-500') && ws && ws.currentEpisodeId === '{ep_id}' && cards.length > 5;
    }}, 20000, 100);
    if (!ready) throw new Error('Timed out waiting for {ep_id} readiness');

    const a = document.getElementById('native-audio');
    const ws = window.WordSync;
    const ctx = new (window.AudioContext || window.webkitAudioContext)({{ sampleRate: 16000 }});
    const srcNode = ctx.createMediaElementSource(a);
    const proc = ctx.createScriptProcessor(4096, 1, 1);
    srcNode.connect(proc);
    proc.connect(ctx.destination);
    let captureBuf = null;
    proc.onaudioprocess = (e) => {{
      if (captureBuf) captureBuf.push(new Float32Array(e.inputBuffer.getChannelData(0)));
    }};

    const midIdx = Math.min(ws.words.length - 50, Math.floor(ws.words.length * 0.6));
    const cases = [
      {{ label: 'tw84', el: document.getElementById('tw-84') }},
      {{ label: 'twMid', el: document.getElementById('tw-' + midIdx) }},
    ];
    const results = [];
    for (const item of cases) {{
      if (ctx.state === 'suspended') await ctx.resume();
      item.el.click();
      await waitUntil(() => (
        ws.streamMode === 'mse_vbr' && !ws.isSeekLocked() && a.readyState >= 3 && !a.seeking && !ws._awaitingInitialSeek
      ), 8000, 30);
      captureBuf = [];
      const seekedPhys = ws.getPhysicalTime(a.currentTime);
      await sleep(1800);
      const chunks = captureBuf;
      captureBuf = null;
      results.push({{
        label: item.label,
        streamMode: ws.streamMode,
        seekOffset: Number((ws.seekOffset || 0).toFixed(4)),
        seekedPhys: Number(seekedPhys.toFixed(3)),
        b64pcm: encodePcmInt16Chunks(chunks),
      }});
    }}
    const stats = await getMediaStats();
    a.pause();
    await reportResult({{ results, bytesTransferred: stats.bytes }});
    """

    full_pcm = _decode_mp3_pcm_16k(mp3_path)

    mse_data = _run_dist_media_session(ep_id, mp3_path, run_mse_js, allow_range=True, timeout_sec=40.0)
    assert mse_data["bytesTransferred"] < 4_000_000
    for res in mse_data["results"]:
        assert res["streamMode"] == "mse_vbr"
        assert abs(res["seekOffset"]) < 0.001
        actual = _match_pcm_timestamp_sec(full_pcm, res["b64pcm"], res["seekedPhys"], pcm_offset_sec=0.0)
        assert abs(actual - res["seekedPhys"]) <= 0.65

    # Range refusal -> automatic patched_blob fallback
    run_fallback_js = f"""
    const ready = await waitUntil(() => {{
      const ws = window.WordSync;
      return document.getElementById('tw-200') && ws && ws.currentEpisodeId === '{ep_id}';
    }}, 20000, 100);
    if (!ready) throw new Error('Timed out waiting for {ep_id} fallback readiness');

    const a = document.getElementById('native-audio');
    const ws = window.WordSync;
    const ctx = new (window.AudioContext || window.webkitAudioContext)({{ sampleRate: 16000 }});
    const srcNode = ctx.createMediaElementSource(a);
    const proc = ctx.createScriptProcessor(4096, 1, 1);
    srcNode.connect(proc);
    proc.connect(ctx.destination);
    let captureBuf = [];
    proc.onaudioprocess = (e) => {{ if (captureBuf) captureBuf.push(new Float32Array(e.inputBuffer.getChannelData(0))); }};

    if (ctx.state === 'suspended') await ctx.resume();
    document.getElementById('tw-200').click();
    const settled = await waitUntil(() => (
      ws.streamMode === 'patched_blob' && !ws.isSeekLocked() && a.readyState >= 3 && !a.seeking && !ws._awaitingInitialSeek
    ), 12000, 50);
    if (!settled) throw new Error('Timed out waiting for patched_blob fallback');
    captureBuf = [];
    const seekedPhys = ws.getPhysicalTime(a.currentTime);
    await sleep(1600);
    const chunks = captureBuf;
    captureBuf = null;
    a.pause();
    const mediaUrl = ws.currentEpisode && ws.currentEpisode.media_url ? ws.currentEpisode.media_url : '';
    await reportResult({{
      streamMode: ws.streamMode,
      mseMarkedFailed: Boolean(mediaUrl && ws._mseFailed[mediaUrl]),
      seekedPhys: Number(seekedPhys.toFixed(3)),
      b64pcm: encodePcmInt16Chunks(chunks),
    }});
    """

    fb_data = _run_dist_media_session(ep_id, mp3_path, run_fallback_js, allow_range=False, timeout_sec=40.0)
    assert fb_data["streamMode"] == "patched_blob"
    assert fb_data["mseMarkedFailed"] is True
    actual_fb = _match_pcm_timestamp_sec(full_pcm, fb_data["b64pcm"], fb_data["seekedPhys"], pcm_offset_sec=0.0)
    assert abs(actual_fb - fb_data["seekedPhys"]) <= 0.65

    # Firefox progressive patched_blob & raw cdn fallback if Firefox is installed
    if FIREFOX_PATH.exists():
        word_sync_js = (STATIC_DIR / "word_sync.js").read_bytes()
        ff_report: dict = {}
        ff_done = threading.Event()
        mp3_size = mp3_path.stat().st_size

        class FirefoxHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                ff_report["data"] = json.loads(self.rfile.read(length).decode("utf-8"))
                self.send_response(200)
                self.end_headers()
                ff_done.set()

            def do_GET(self):
                if self.path == "/word_sync.js":
                    self.send_response(200)
                    self.send_header("Content-Type", "application/javascript")
                    self.send_header("Content-Length", str(len(word_sync_js)))
                    self.end_headers()
                    self.wfile.write(word_sync_js)
                    return
                if self.path in (f"/words/{ep_id}.bin", f"/api/episodes/{ep_id}/words"):
                    self.send_response(200)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Length", str(len(bin_bytes)))
                    self.end_headers()
                    self.wfile.write(bin_bytes)
                    return
                if self.path == f"/raw_cdn/{ep_id}.mp3":
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/mpeg")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Content-Length", str(mp3_size))
                    self.end_headers()
                    try:
                        with open(mp3_path, "rb") as f:
                            while True:
                                chunk = f.read(65536)
                                if not chunk:
                                    break
                                self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                        pass
                    return
                if self.path not in ("/", "/index.html"):
                    self.send_error(404)
                    return
                html = f"""<!DOCTYPE html><html><body>
                <div id="turn-0"></div><audio id="a"></audio>
                <script src="/word_sync.js"></script>
                <script>
                (async () => {{
                    try {{
                        await WordSync.ensureEpisodeLoaded('{ep_id}');
                        const c = document.getElementById('turn-0');
                        let targetIdx = WordSync.words.findIndex(w => w.s >= 5.0);
                        if (targetIdx < 1) targetIdx = Math.min(20, WordSync.words.length - 1);
                        const wt = WordSync.words[targetIdx];
                        for (let i = 0; i <= targetIdx + 20; i++) {{
                            const sp = document.createElement('span');
                            sp.id = 'tw-' + i;
                            c.appendChild(sp);
                        }}
                        WordSync.streamMode = 'cdn';
                        const seekCdn = WordSync.prepareSeek(Math.max(0, wt.s - 0.5), wt.s);
                        const landedPhysCdn = WordSync.getPhysicalTime(seekCdn);
                        WordSync.update(seekCdn);
                        const activeWordCdn = WordSync.activeWordIdx;

                        const blobUrl = await WordSync.waitForFirefoxBlobUrl('/raw_cdn/{ep_id}.mp3', wt.s + 2.0);
                        WordSync.streamMode = 'patched_blob';
                        const a = document.getElementById('a');
                        a.src = blobUrl;
                        await new Promise(r => a.addEventListener('loadedmetadata', r, {{once: true}}));
                        const sLinear = WordSync.prepareSeek(Math.max(0, wt.s - 0.5), wt.s);
                        if (Math.abs(a.currentTime - sLinear) > 0.01) {{
                            const seekedP = new Promise(r => a.addEventListener('seeked', r, {{once: true}}));
                            a.currentTime = sLinear;
                            await seekedP;
                        }}
                        WordSync.update(a.currentTime);
                        const activePatched = WordSync.activeWordIdx;
                        await fetch('/report', {{
                            method: 'POST',
                            body: JSON.stringify({{ targetIdx, wtStart: wt.s, landedPhysCdn, activeWordCdn, activePatched, hasBlob: Boolean(blobUrl) }})
                        }});
                    }} catch (err) {{
                        await fetch('/report', {{
                            method: 'POST',
                            body: JSON.stringify({{ error: String(err && err.stack ? err.stack : err) }})
                        }});
                    }}
                }})();
                </script></body></html>""".encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)

        class FFServer(http.server.ThreadingHTTPServer):
            daemon_threads = True

        ff_srv = FFServer(("127.0.0.1", 0), FirefoxHandler)
        threading.Thread(target=ff_srv.serve_forever, daemon=True).start()
        try:
            _run_headless_firefox(f"http://127.0.0.1:{ff_srv.server_port}/", ff_done, timeout_sec=35.0)
        finally:
            ff_srv.shutdown()
            ff_srv.server_close()

        assert "data" in ff_report, "Headless Firefox VBR runner did not report back"
        ffd = ff_report["data"]
        assert "error" not in ffd, f"Headless Firefox VBR runner JS error: {ffd}"
        assert ffd["hasBlob"] is True
        assert abs(ffd["landedPhysCdn"] - ffd["wtStart"]) <= 0.65
        assert abs(ffd["activeWordCdn"] - ffd["targetIdx"]) <= 3
        assert abs(ffd["activePatched"] - ffd["targetIdx"]) <= 3


# ==============================================================================
# 5. CBR Clock Lockstep & Cross-Episode State Machine E2E
# ==============================================================================

def test_browser_cbr_clock_and_cross_episode_state_e2e():
    """
    Verifies CBR playback clock/word-highlight lockstep and cross-episode state isolation:
    1. Dynamically selected CBR talk plays in `streamMode == 'cdn'` with `seekOffset == 0.0`
       and WebAudio PCM alignment <= 0.65s.
    2. Switching from a VBR talk to a CBR talk and calling ensureEpisodeLoaded() clears stale
       `turnWordMap` state, preserves `getPlayingVbrData()` while viewing another transcript,
       and restores tracking on return.
    """
    cbr_id, cbr_mp3, _ = _find_episode_with_audio(
        ("pb28585203", "pb28113880", "pb10641521"),
        require_vbr=False,
    )
    vbr_id, _, _ = _find_episode_with_audio(
        ("pb28140290", "pb28769672", "pb27802310"),
        require_vbr=True,
    )

    run_body_js = f"""
    const dd = window.DeeperDhamma;
    const ws = window.WordSync;
    const a = document.getElementById('native-audio');

    const ready = await waitUntil(() => (
      document.getElementById('tw-300') && ws && ws.currentEpisodeId === '{cbr_id}'
    ), 20000, 100);
    if (!ready) throw new Error('Timed out waiting for {cbr_id} readiness');

    const ctx = new (window.AudioContext || window.webkitAudioContext)({{ sampleRate: 16000 }});
    const srcNode = ctx.createMediaElementSource(a);
    const proc = ctx.createScriptProcessor(4096, 1, 1);
    srcNode.connect(proc);
    proc.connect(ctx.destination);
    let captureBuf = null;
    proc.onaudioprocess = (e) => {{ if (captureBuf) captureBuf.push(new Float32Array(e.inputBuffer.getChannelData(0))); }};

    // 1. CBR PCM alignment & cdn mode
    captureBuf = [];
    if (ctx.state === 'suspended') await ctx.resume();
    document.getElementById('tw-300').click();
    await waitUntil(() => !ws.isSeekLocked() && a.readyState >= 3 && !a.seeking && !ws._awaitingInitialSeek, 8000, 25);
    const cbrSeekedPhys = ws.getPhysicalTime(a.currentTime);
    const cbrStreamMode = ws.streamMode;
    const cbrSeekOffset = Number((ws.seekOffset || 0).toFixed(4));
    await sleep(1600);
    const cbrChunks = captureBuf;
    captureBuf = null;
    a.pause();

    // 2. Cross-episode turnWordMap invalidation & decoupled VBR/CBR state
    await dd.openTranscriptDrawer('{vbr_id}', null, {{ skipHistory: true }});
    await waitUntil(() => (
      ws.currentEpisodeId === '{vbr_id}' &&
      ws.wordsEpisodeId === '{vbr_id}' &&
      ws.turnWordMapEpisodeId === '{vbr_id}' &&
      ws.vbrData !== null
    ), 12000, 50);

    await ws.ensureEpisodeLoaded('{cbr_id}');
    const afterEnsure = {{
      currentEpisodeId: ws.currentEpisodeId,
      wordsEpisodeId: ws.wordsEpisodeId,
      turnWordMapEpisodeId: ws.turnWordMapEpisodeId,
      turnWordMapKeys: Object.keys(ws.turnWordMap || {{}}).length,
    }};

    await dd.openTranscriptDrawer('{vbr_id}', null, {{ skipHistory: true }});
    await waitUntil(() => ws.turnWordMapEpisodeId === '{vbr_id}', 10000, 50);
    const origVbrDur = ws.vbrData ? ws.vbrData.totalDurSec : 0;
    ws.playingEpisodeId = '{vbr_id}';
    await dd.openTranscriptDrawer('{cbr_id}', null, {{ skipHistory: true }});
    await waitUntil(() => ws.turnWordMapEpisodeId === '{cbr_id}', 10000, 50);

    const decoupled = {{
      viewedId: ws.currentEpisodeId,
      playingId: ws.playingEpisodeId,
      viewedVbrIsNull: ws.vbrData === null,
      playingVbrDur: ws.getPlayingVbrData() ? ws.getPlayingVbrData().totalDurSec : 0,
      origVbrDur,
    }};

    await reportResult({{
      cbrStreamMode,
      cbrSeekOffset,
      cbrSeekedPhys: Number(cbrSeekedPhys.toFixed(3)),
      b64pcm: encodePcmInt16Chunks(cbrChunks),
      afterEnsure,
      decoupled,
    }});
    """

    data = _run_dist_media_session(cbr_id, cbr_mp3, run_body_js, allow_range=True, timeout_sec=45.0)
    assert data["cbrStreamMode"] == "cdn"
    assert abs(data["cbrSeekOffset"]) < 0.001

    win_off = max(0.0, data["cbrSeekedPhys"] - 30.0)
    win_pcm = _decode_mp3_pcm_16k(cbr_mp3, start_sec=win_off, duration_sec=60.0)
    actual = _match_pcm_timestamp_sec(win_pcm, data["b64pcm"], data["cbrSeekedPhys"], pcm_offset_sec=win_off)
    assert abs(actual - data["cbrSeekedPhys"]) <= 0.65

    ens = data["afterEnsure"]
    assert ens["currentEpisodeId"] == cbr_id
    assert ens["wordsEpisodeId"] == cbr_id
    assert ens["turnWordMapEpisodeId"] is None
    assert ens["turnWordMapKeys"] == 0

    dec = data["decoupled"]
    assert dec["viewedId"] == cbr_id and dec["playingId"] == vbr_id
    assert dec["viewedVbrIsNull"] is True
    assert dec["playingVbrDur"] > 0 and abs(dec["playingVbrDur"] - dec["origVbrDur"]) < 0.1
