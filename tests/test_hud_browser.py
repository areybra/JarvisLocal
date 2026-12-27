"""Browser-level regression tests for the J.A.R.V.I.S. HUD.

These tests launch a headless Chromium-family browser, serve the FastAPI app
with a fake engine (no STT/TTS/LLM models), and exercise the frontend hooks
exposed on ``window.__jarvis``. They are skipped automatically when no
supported browser or the ``websockets`` package is unavailable.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from websockets.sync.client import connect as ws_connect
except Exception:  # pragma: no cover - optional dependency
    ws_connect = None


def find_browser() -> str | None:
    env = os.environ.get("CHROME_PATH") or os.environ.get("JARVIS_TEST_BROWSER")
    candidates = [env] if env else []
    candidates += [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        "/usr/bin/google-chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    ]
    for path in candidates:
        if path and Path(path).is_file():
            return path
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class FakeEngine:
    """Minimal engine surface needed by ``server.create_app``."""

    def __init__(self) -> None:
        self.knowledge = {}
        self.global_knowledge = {"entries": []}
        self.transcribed: list[bytes] = []

    async def load(self) -> None:
        return None

    async def synthesize(self, text: str) -> tuple[bytes, int]:
        return b"", 22050

    async def transcribe(self, pcm: bytes) -> str:
        self.transcribed.append(pcm)
        return ""

    async def health(self) -> dict:
        return {
            "stt_loaded": True,
            "tts_loaded": True,
            "llm_warmed_up": True,
            "llm_reachable": True,
            "load_error": None,
        }

    async def aclose(self) -> None:
        return None


class CDP:
    def __init__(self, ws_url: str) -> None:
        self.ws = ws_connect(ws_url, max_size=None, open_timeout=15, legacy=True)
        self._id = 0

    def send(self, method: str, **params):
        self._id += 1
        msg_id = self._id
        self.ws.send(json.dumps({"id": msg_id, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv(timeout=30))
            if msg.get("id") == msg_id:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def eval(self, expression: str, await_promise: bool = True):
        result = self.send(
            "Runtime.evaluate",
            expression=expression,
            returnByValue=True,
            awaitPromise=await_promise,
        )
        if "exceptionDetails" in result:
            raise RuntimeError(f"JS exception: {result['exceptionDetails']}")
        return result.get("result", {}).get("value")

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass


SIM_HAND_SCRIPT = """
/* Deterministic fake webcam: Chromium's built-in fake capture device cannot
   be restarted after its first track is stopped, so camera on/off cycles get a
   fresh canvas-backed MediaStream on every getUserMedia call instead. */
window.__fakeCameraCalls = 0;
navigator.mediaDevices.getUserMedia = async (constraints) => {
  if (constraints && constraints.audio) {
    const AC = window.AudioContext || window.webkitAudioContext;
    const audioCtx = new AC();
    const osc = audioCtx.createOscillator();
    osc.frequency.value = 180;
    const gain = audioCtx.createGain();
    gain.gain.value = 0.25;
    const dest = audioCtx.createMediaStreamDestination();
    osc.connect(gain);
    gain.connect(dest);
    osc.start();
    const audioStream = dest.stream;
    const audioTrack = audioStream.getAudioTracks()[0];
    const nativeAudioStop = audioTrack.stop.bind(audioTrack);
    audioTrack.stop = () => {
      try {
        osc.stop();
        audioCtx.close();
      } catch (_) {}
      nativeAudioStop();
    };
    return audioStream;
  }
  window.__fakeCameraCalls += 1;
  const canvas = document.createElement("canvas");
  canvas.width = 640;
  canvas.height = 480;
  const ctx = canvas.getContext("2d");
  let tick = 0;
  const draw = () => {
    ctx.fillStyle = "#0a1420";
    ctx.fillRect(0, 0, 640, 480);
    ctx.fillStyle = "#39d0ff";
    ctx.fillRect((tick * 7) % 580, 180, 60, 80);
    tick += 1;
  };
  draw();
  const timer = setInterval(draw, 66);
  const stream = canvas.captureStream(15);
  const track = stream.getVideoTracks()[0];
  const nativeStop = track.stop.bind(track);
  track.stop = () => {
    clearInterval(timer);
    nativeStop();
  };
  return stream;
};

window.__simHand = (cx, cy, pinched) => {
  const s = Array.from({ length: 21 }, () => ({ x: cx, y: cy }));
  s[0] = { x: cx, y: cy + 45 };
  s[9] = { x: cx, y: cy + 10 };
  if (pinched) {
    s[4] = { x: cx, y: cy };
    s[8] = { x: cx + 3, y: cy };
  } else {
    s[4] = { x: cx - 25, y: cy };
    s[8] = { x: cx + 25, y: cy };
  }
  return { label: "Right", landmarks: [], screen: s, pinchRaw: pinched };
};

/* Synthetic clenched fist: every fingertip sits closer to the wrist than its
   PIP joint, while the thumb tip rests near the folded index finger. */
window.__simFist = (cx, cy) => {
  const s = Array.from({ length: 21 }, () => ({ x: cx, y: cy + 30 }));
  s[0] = { x: cx, y: cy + 60 };
  s[5] = { x: cx - 25, y: cy + 10 };
  s[6] = { x: cx - 25, y: cy + 5 };
  s[7] = { x: cx - 20, y: cy + 15 };
  s[8] = { x: cx - 15, y: cy + 25 };
  s[9] = { x: cx, y: cy };
  s[10] = { x: cx, y: cy + 5 };
  s[11] = { x: cx, y: cy + 12 };
  s[12] = { x: cx, y: cy + 20 };
  s[13] = { x: cx + 20, y: cy + 5 };
  s[14] = { x: cx + 20, y: cy + 10 };
  s[15] = { x: cx + 18, y: cy + 19 };
  s[16] = { x: cx + 15, y: cy + 28 };
  s[17] = { x: cx + 34, y: cy + 13 };
  s[18] = { x: cx + 35, y: cy + 20 };
  s[19] = { x: cx + 30, y: cy + 28 };
  s[20] = { x: cx + 25, y: cy + 35 };
  s[4] = { x: cx - 10, y: cy + 22 };
  return { label: "Right", landmarks: [], screen: s, pinchRaw: true };
};

/* Record PTT_start -> PTT_stop timing on the wire so tests can compare the
   captured audio duration against the real recording window. */
window.__pttLog = [];
const __nativeWsSend = WebSocket.prototype.send;
WebSocket.prototype.send = function (data) {
  if (typeof data === "string") {
    try {
      const message = JSON.parse(data);
      if (message.type === "ptt_start" || message.type === "ptt_stop" || message.type === "ptt_cancel") {
        window.__pttLog.push({ type: message.type, t: performance.now() });
      }
    } catch (_) {}
  }
  return __nativeWsSend.call(this, data);
};
"""


@unittest.skipIf(ws_connect is None, "websockets package is not installed")
@unittest.skipIf(find_browser() is None, "No Chromium-family browser available")
class HudBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.browser_path = find_browser()
        cls.port = free_port()
        cls.base_url = f"http://127.0.0.1:{cls.port}"

        from utils import load_config
        from server import create_app
        import uvicorn

        config = load_config()
        config["host"] = "127.0.0.1"
        config["port"] = cls.port
        config["faq_cache_enabled"] = False
        config["answer_cache_enabled"] = False
        cls.engine = FakeEngine()
        app = create_app(config, engine=cls.engine)
        cls._server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=cls.port, log_level="error", access_log=False)
        )
        cls._server_thread = threading.Thread(target=cls._server.run, daemon=True)
        cls._server_thread.start()
        deadline = time.time() + 20
        while not getattr(cls._server, "started", False) and time.time() < deadline:
            time.sleep(0.05)
        if not cls._server.started:
            raise RuntimeError("Test server failed to start")

    @classmethod
    def tearDownClass(cls) -> None:
        try:
            cls._server.should_exit = True
            cls._server_thread.join(timeout=5)
        except Exception:
            pass

    def _start_browser(self) -> None:
        # A fresh browser per test: Chromium's fake capture device stops
        # serving a second page after one page already consumed it.
        self.profile_dir = tempfile.mkdtemp(prefix="jarvis-hud-test-")
        self.debug_port = free_port()
        args = [
            self.browser_path,
            "--headless=new",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-component-update",
            "--disable-sync",
            "--mute-audio",
            f"--remote-debugging-port={self.debug_port}",
            f"--user-data-dir={self.profile_dir}",
            "--use-fake-ui-for-media-stream",
            "--use-fake-device-for-media-stream",
            "--enable-unsafe-swiftshader",
            "--autoplay-policy=no-user-gesture-required",
            "--window-size=1280,800",
            "about:blank",
        ]
        self._browser = subprocess.Popen(
            args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        ws_url = None
        deadline = time.time() + 20
        while time.time() < deadline and not ws_url:
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{self.debug_port}/json/list", timeout=1
                ) as response:
                    pages = [t for t in json.load(response) if t.get("type") == "page"]
                if pages:
                    ws_url = pages[0]["webSocketDebuggerUrl"]
                    break
            except Exception:
                pass
            time.sleep(0.15)
        if not ws_url:
            raise RuntimeError("Browser DevTools endpoint did not start")
        self.cdp = CDP(ws_url)
        self.cdp.send("Page.enable")
        self.cdp.send("Runtime.enable")
        self.cdp.send(
            "Emulation.setDeviceMetricsOverride",
            width=1280,
            height=800,
            deviceScaleFactor=1,
            mobile=False,
        )
        self.cdp.send("Page.addScriptToEvaluateOnNewDocument", source=SIM_HAND_SCRIPT)

    def setUp(self) -> None:
        self._start_browser()
        self.cdp.send("Page.navigate", url=self.base_url + "/")
        self.wait_for("document.readyState === 'complete' && !!window.__jarvis")

    def tearDown(self) -> None:
        try:
            self.cdp.close()
        except Exception:
            pass
        try:
            self._browser.terminate()
            self._browser.wait(timeout=5)
        except Exception:
            try:
                self._browser.kill()
            except Exception:
                pass
        shutil.rmtree(self.profile_dir, ignore_errors=True)

    def wait_for(self, expression: str, timeout: float = 15.0, interval: float = 0.1):
        deadline = time.time() + timeout
        last = None
        while time.time() < deadline:
            try:
                last = self.cdp.eval(expression)
                if last:
                    return last
            except Exception as exc:  # navigation in progress
                last = exc
            time.sleep(interval)
        self.fail(f"Timed out waiting for: {expression!r} (last={last!r})")

    def ensure_camera_on(self, timeout: float = 25.0) -> None:
        # The page auto-starts the camera on boot; only retry after that attempt
        # has settled and never re-click while a getUserMedia call is pending.
        deadline = time.time() + timeout
        last_click = time.time()
        while time.time() < deadline:
            state = json.loads(
                self.cdp.eval(
                    """JSON.stringify({
                        active: window.__jarvis.cameraActive,
                        text: document.getElementById('cameraText').textContent,
                    })"""
                )
            )
            if state["active"]:
                return
            now = time.time()
            if state["text"] == "KAMERA OFF" and now - last_click > 1.5:
                self.cdp.eval("document.getElementById('cameraToggle').click()")
                last_click = now
            time.sleep(0.2)
        self.fail("Camera did not become active with the fake capture device")

    def test_simulate_hands_moves_orb_while_camera_is_off(self) -> None:
        self.ensure_camera_on()
        self.cdp.eval("document.getElementById('cameraToggle').click()")
        self.wait_for("window.__jarvis.cameraActive === false")
        self.wait_for("window.__jarvis.handTrackerPaused === true", timeout=25)

        moved = self.cdp.eval(
            """(() => {
                const orb = window.__jarvis.orb;
                const cx = orb.x * innerWidth;
                const cy = orb.y * innerHeight;
                window.__jarvis.simulateHands([window.__simHand(cx, cy, true)]);
                window.__jarvis.simulateHands([window.__simHand(cx + 140, cy, true)]);
                window.__jarvis.simulateHands([]);
                return window.__jarvis.orb.x - orb.x;
            })()"""
        )
        self.assertGreater(abs(moved), 0.03)

    def test_hand_pinch_on_camera_toggle_clears_cursor_and_status(self) -> None:
        self.ensure_camera_on()
        center = json.loads(
            self.cdp.eval(
                """(() => {
                    const r = document.getElementById('cameraToggle').getBoundingClientRect();
                    return JSON.stringify({ x: r.left + r.width / 2, y: r.top + r.height / 2 });
                })()"""
            )
        )
        self.cdp.eval(
            f"window.__jarvis.simulateHands([window.__simHand({center['x']}, {center['y']}, true)])"
        )
        self.wait_for("window.__jarvis.cameraActive === false")
        state = json.loads(
            self.cdp.eval(
                """JSON.stringify({
                    cursor: document.getElementById('handCursor').dataset.visible,
                    handText: document.getElementById('handText').textContent,
                    bodyCamera: document.body.dataset.camera,
                })"""
            )
        )
        self.assertEqual(state["cursor"], "false")
        self.assertEqual(state["handText"], "TANGAN OFF")
        self.assertEqual(state["bodyCamera"], "off")

    def test_hand_tracker_pauses_and_resumes_with_camera(self) -> None:
        self.ensure_camera_on()
        self.wait_for("window.__jarvis.handTrackerReady === true", timeout=25)
        self.wait_for("window.__jarvis.handTrackerPaused === false")

        self.cdp.eval("document.getElementById('cameraToggle').click()")
        self.wait_for("window.__jarvis.cameraActive === false")
        self.assertTrue(self.cdp.eval("window.__jarvis.handTrackerPaused"))

        self.cdp.eval("document.getElementById('cameraToggle').click()")
        self.wait_for("window.__jarvis.cameraActive === true", timeout=15)
        self.assertFalse(self.cdp.eval("window.__jarvis.handTrackerPaused"))

    def test_mouse_wheel_and_two_hand_zoom_resize_orb(self) -> None:
        self.cdp.eval(
            "window.dispatchEvent(new WheelEvent('wheel', { deltaY: -100, cancelable: true, bubbles: true }))"
        )
        zoom_after_wheel = self.cdp.eval("window.__jarvis.orb.zoom")
        self.assertGreater(zoom_after_wheel, 1.0)
        zoom_after_hands = self.cdp.eval(
            """(() => {
                window.__jarvis.simulateHands([
                    window.__simHand(320, 320, false),
                    window.__simHand(520, 320, false),
                ]);
                window.__jarvis.simulateHands([
                    window.__simHand(280, 320, false),
                    window.__simHand(560, 320, false),
                ]);
                window.__jarvis.simulateHands([]);
                return window.__jarvis.orb.zoom;
            })()"""
        )
        self.assertGreater(zoom_after_hands, zoom_after_wheel)

    def test_no_props_3d_ui_or_module(self) -> None:
        self.assertTrue(
            self.cdp.eval(
                "document.getElementById('propStage') === null && document.querySelector('.props-panel') === null"
            )
        )
        resources = self.cdp.eval(
            "JSON.stringify(performance.getEntriesByType('resource').map((e) => e.name).filter((n) => /props3d|three\\.module/.test(n)))"
        )
        self.assertEqual(json.loads(resources), [])

    def test_fist_hold_to_talk_starts_and_stops_listening(self) -> None:
        self.wait_for("window.__jarvis.connected === true", timeout=15)
        # Turn the camera off so real (empty) tracker frames do not overwrite
        # the synthetic fist sequence.
        self.ensure_camera_on()
        self.cdp.eval("document.getElementById('cameraToggle').click()")
        self.wait_for("window.__jarvis.cameraActive === false")
        self.wait_for("window.__jarvis.handTrackerPaused === true", timeout=25)

        self.cdp.eval(
            """(() => {
                window.__jarvis.simulateHands([window.__simFist(400, 400)]);
                window.__jarvis.simulateHands([window.__simFist(400, 400)]);
            })()"""
        )
        self.assertTrue(self.cdp.eval("window.__jarvis.handFistActive"))
        self.assertTrue(self.cdp.eval("window.__jarvis.handTalking"))
        self.wait_for("window.__jarvis.state === 'LISTENING'", timeout=15)
        self.assertEqual(self.cdp.eval("document.getElementById('handText').textContent"), "KEPALKAN TANGAN · BICARA")

        # Keep holding the fist long enough to accumulate >0.25s of audio.
        time.sleep(0.7)
        self.cdp.eval("window.__jarvis.simulateHands([window.__simFist(400, 400)])")
        self.assertEqual(self.cdp.eval("window.__jarvis.state"), "LISTENING")

        # Opening the hand releases push-to-talk and leaves LISTENING.
        self.cdp.eval(
            """(() => {
                window.__jarvis.simulateHands([window.__simHand(400, 400, false)]);
                window.__jarvis.simulateHands([window.__simHand(400, 400, false)]);
            })()"""
        )
        self.assertFalse(self.cdp.eval("window.__jarvis.handFistActive"))
        self.assertFalse(self.cdp.eval("window.__jarvis.handTalking"))
        self.wait_for("window.__jarvis.state !== 'LISTENING'", timeout=15)
        self.cdp.eval("window.__jarvis.simulateHands([])")

    def test_audio_capture_stays_intact_when_main_thread_stalls(self) -> None:
        self.wait_for("window.__jarvis.connected === true", timeout=15)
        type(self).engine.transcribed.clear()
        # Warm up the microphone once so permission/context setup does not eat
        # into the measured recording window.
        self.cdp.send("Input.dispatchKeyEvent", type="rawKeyDown", key=" ", code="Space", windowsVirtualKeyCode=32, nativeVirtualKeyCode=32)
        self.wait_for("window.__jarvis.state === 'LISTENING'", timeout=15)
        self.cdp.send("Input.dispatchKeyEvent", type="keyUp", key=" ", code="Space", windowsVirtualKeyCode=32, nativeVirtualKeyCode=32)
        self.wait_for("window.__jarvis.state === 'IDLE'", timeout=15)
        self.wait_for("window.__jarvis.micReady === true", timeout=15)
        type(self).engine.transcribed.clear()

        self.cdp.eval(
            """(() => {
                window.__pttLog = [];
                window.__hammerUntil = performance.now() + 2400;
                window.__hammer = setInterval(() => {
                    if (performance.now() > window.__hammerUntil) {
                        clearInterval(window.__hammer);
                        return;
                    }
                    const until = performance.now() + 220;
                    while (performance.now() < until) {}
                }, 260);
            })()"""
        )
        self.cdp.send("Input.dispatchKeyEvent", type="rawKeyDown", key=" ", code="Space", windowsVirtualKeyCode=32, nativeVirtualKeyCode=32)
        self.wait_for("window.__jarvis.state === 'LISTENING'", timeout=15)
        time.sleep(2.5)
        self.cdp.send("Input.dispatchKeyEvent", type="keyUp", key=" ", code="Space", windowsVirtualKeyCode=32, nativeVirtualKeyCode=32)
        deadline = time.time() + 15
        while not type(self).engine.transcribed and time.time() < deadline:
            time.sleep(0.1)
        self.assertTrue(type(self).engine.transcribed, "Server never received audio")
        self.wait_for("window.__jarvis.state !== 'LISTENING'", timeout=15)
        pcm = type(self).engine.transcribed[-1]
        log = json.loads(self.cdp.eval("JSON.stringify(window.__pttLog)"))
        starts = [e for e in log if e["type"] == "ptt_start"]
        stops = [e for e in log if e["type"] == "ptt_stop"]
        self.assertTrue(starts and stops)
        elapsed = float(self.cdp.eval("window.__jarvis.lastPttSeconds"))
        captured = len(pcm) / (2.0 * 16000.0)
        self.assertEqual(self.cdp.eval("window.__jarvis.micMode"), "worklet")
        self.assertGreater(elapsed, 1.8)
        # Main-thread stalls must not shorten or stretch the recorded audio.
        self.assertAlmostEqual(captured, elapsed, delta=0.08)

    def test_fist_requires_confirmation_and_survives_single_frame_drop(self) -> None:
        self.wait_for("window.__jarvis.connected === true", timeout=15)
        self.ensure_camera_on()
        self.cdp.eval("document.getElementById('cameraToggle').click()")
        self.wait_for("window.__jarvis.cameraActive === false")
        self.wait_for("window.__jarvis.handTrackerPaused === true", timeout=25)

        # One stray fist frame must not start push-to-talk.
        self.cdp.eval("window.__jarvis.simulateHands([window.__simFist(400, 400)])")
        self.assertFalse(self.cdp.eval("window.__jarvis.handFistActive"))
        self.assertFalse(self.cdp.eval("window.__jarvis.handTalking"))

        self.cdp.eval("window.__jarvis.simulateHands([window.__simFist(400, 400)])")
        self.assertTrue(self.cdp.eval("window.__jarvis.handFistActive"))
        self.wait_for("window.__jarvis.state === 'LISTENING'", timeout=15)

        # A single dropped/open frame while talking must not end recording.
        self.cdp.eval("window.__jarvis.simulateHands([window.__simHand(400, 400, false)])")
        self.assertTrue(self.cdp.eval("window.__jarvis.handFistActive"))
        self.assertEqual(self.cdp.eval("window.__jarvis.state"), "LISTENING")
        self.cdp.eval("window.__jarvis.simulateHands([window.__simFist(400, 400)])")
        self.cdp.eval("window.__jarvis.simulateHands([window.__simHand(400, 400, false)])")
        self.cdp.eval("window.__jarvis.simulateHands([window.__simHand(400, 400, false)])")
        self.assertFalse(self.cdp.eval("window.__jarvis.handFistActive"))
        self.assertFalse(self.cdp.eval("window.__jarvis.handTalking"))
        self.wait_for("window.__jarvis.state !== 'LISTENING'", timeout=15)
        self.cdp.eval("window.__jarvis.simulateHands([])")

    def test_pinch_drag_still_works_without_triggering_talk(self) -> None:
        self.wait_for("window.__jarvis.connected === true", timeout=15)
        self.ensure_camera_on()
        self.cdp.eval("document.getElementById('cameraToggle').click()")
        self.wait_for("window.__jarvis.cameraActive === false")
        self.wait_for("window.__jarvis.handTrackerPaused === true", timeout=25)
        result = self.cdp.eval(
            """(() => {
                const orb = window.__jarvis.orb;
                const cx = orb.x * innerWidth;
                const cy = orb.y * innerHeight;
                window.__jarvis.simulateHands([window.__simHand(cx, cy, true)]);
                window.__jarvis.simulateHands([window.__simHand(cx + 140, cy, true)]);
                window.__jarvis.simulateHands([]);
                return JSON.stringify({ dx: window.__jarvis.orb.x - orb.x, talking: window.__jarvis.handTalking });
            })()"""
        )
        data = json.loads(result)
        self.assertGreater(abs(data["dx"]), 0.03)
        self.assertFalse(data["talking"])


if __name__ == "__main__":
    unittest.main()
