/* Offline hand tracking (MediaPipe Tasks Vision HandLandmarker, vendored locally). */
import { FilesetResolver, HandLandmarker } from "./vendor/vision_bundle.mjs";

const WASM_ROOT = new URL("./vendor/wasm", import.meta.url).href.replace(/\/$/, "");
const MODEL_URL = new URL("./vendor/hand_landmarker.task", import.meta.url).href;
// Throttle inference to ~15 fps so tracking does not starve CPU-bound STT/LLM/TTS.
const MIN_DETECT_INTERVAL_MS = 66;

const HAND_CONNECTIONS = [
  [0, 1], [1, 2], [2, 3], [3, 4],
  [0, 5], [5, 6], [6, 7], [7, 8],
  [5, 9], [9, 10], [10, 11], [11, 12],
  [9, 13], [13, 14], [14, 15], [15, 16],
  [13, 17], [17, 18], [18, 19], [19, 20],
  [0, 17],
];

function mapNormalizedToScreen(nx, ny, videoW, videoH, screenW, screenH) {
  // <video> uses object-fit: cover and is horizontally mirrored (scaleX(-1)).
  const scale = Math.max(screenW / videoW, screenH / videoH);
  const drawW = videoW * scale;
  const drawH = videoH * scale;
  const offsetX = (screenW - drawW) / 2;
  const offsetY = (screenH - drawH) / 2;
  return {
    x: offsetX + (1 - nx) * drawW,
    y: offsetY + ny * drawH,
  };
}

function rawPinchRatio(screen) {
  const pinch = Math.hypot(screen[4].x - screen[8].x, screen[4].y - screen[8].y);
  const palm = Math.hypot(screen[0].x - screen[9].x, screen[0].y - screen[9].y) || 1;
  return pinch / palm;
}

export async function createHandTracker({ video, overlayCanvas, onFrame }) {
  const fileset = await FilesetResolver.forVisionTasks(WASM_ROOT);
  const buildOptions = (delegate) => ({
    baseOptions: { modelAssetPath: MODEL_URL, delegate },
    runningMode: "VIDEO",
    numHands: 2,
    minHandDetectionConfidence: 0.55,
    minHandPresenceConfidence: 0.5,
    minTrackingConfidence: 0.5,
  });

  let landmarker;
  try {
    landmarker = await HandLandmarker.createFromOptions(fileset, buildOptions("GPU"));
  } catch (gpuError) {
    console.warn("[Hands] GPU delegate gagal, beralih ke CPU:", gpuError?.message || gpuError);
    landmarker = await HandLandmarker.createFromOptions(fileset, buildOptions("CPU"));
  }

  const ctx = overlayCanvas.getContext("2d");
  let stopped = false;
  let paused = false;
  let raf = 0;
  let lastDetectAt = 0;
  let lastVideoTime = -1;
  let lastResult = { landmarks: [], handedness: [] };
  let overlayW = 0;
  let overlayH = 0;
  let overlayDpr = 1;
  let emptyFrames = 0;

  function ensureOverlaySize() {
    const w = window.innerWidth;
    const h = window.innerHeight;
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    if (w !== overlayW || h !== overlayH || dpr !== overlayDpr) {
      overlayW = w;
      overlayH = h;
      overlayDpr = dpr;
      overlayCanvas.width = Math.max(1, Math.floor(w * dpr));
      overlayCanvas.height = Math.max(1, Math.floor(h * dpr));
      overlayCanvas.style.width = `${w}px`;
      overlayCanvas.style.height = `${h}px`;
    }
  }

  function clearOverlay() {
    ensureOverlaySize();
    ctx.setTransform(overlayDpr, 0, 0, overlayDpr, 0, 0);
    ctx.clearRect(0, 0, overlayW, overlayH);
  }

  function drawOverlay(hands) {
    ensureOverlaySize();
    ctx.setTransform(overlayDpr, 0, 0, overlayDpr, 0, 0);
    ctx.clearRect(0, 0, overlayW, overlayH);
    if (!hands.length) return;
    ctx.save();
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    for (const hand of hands) {
      const pts = hand.screen;
      const hot = hand.pinchRaw;
      ctx.beginPath();
      for (const [a, b] of HAND_CONNECTIONS) {
        ctx.moveTo(pts[a].x, pts[a].y);
        ctx.lineTo(pts[b].x, pts[b].y);
      }
      ctx.strokeStyle = hot ? "rgba(255, 179, 71, 0.8)" : "rgba(0, 240, 255, 0.42)";
      ctx.lineWidth = 1.6;
      ctx.shadowColor = hot ? "rgba(255, 179, 71, 0.9)" : "rgba(0, 240, 255, 0.8)";
      ctx.shadowBlur = 8;
      ctx.stroke();
      ctx.shadowBlur = 0;
      for (let i = 0; i < pts.length; i++) {
        const p = pts[i];
        const isTip = i === 4 || i === 8;
        ctx.beginPath();
        ctx.arc(p.x, p.y, isTip ? 4.2 : 2.2, 0, Math.PI * 2);
        ctx.fillStyle = isTip
          ? hot
            ? "rgba(255, 205, 130, 0.95)"
            : "rgba(190, 252, 255, 0.95)"
          : "rgba(0, 240, 255, 0.68)";
        ctx.fill();
      }
    }
    ctx.restore();
  }

  function loop() {
    if (stopped || paused) return;
    raf = requestAnimationFrame(loop);

    const hasFrame = video && video.readyState >= 2 && video.videoWidth > 0 && video.videoHeight > 0;
    if (!hasFrame) {
      if (emptyFrames < 2) {
        emptyFrames += 1;
        lastResult = { landmarks: [], handedness: [] };
        clearOverlay();
        onFrame([], { videoWidth: 0, videoHeight: 0 });
      }
      return;
    }
    emptyFrames = 0;

    if (video.currentTime === lastVideoTime) return;
    const now = performance.now();
    if (now - lastDetectAt < MIN_DETECT_INTERVAL_MS) return;
    lastDetectAt = now;
    lastVideoTime = video.currentTime;
    try {
      lastResult = landmarker.detectForVideo(video, now);
    } catch (error) {
      console.warn("[Hands] Deteksi gagal:", error?.message || error);
    }

    const w = window.innerWidth;
    const h = window.innerHeight;
    const vw = video.videoWidth;
    const vh = video.videoHeight;
    const rawLandmarks = lastResult?.landmarks || [];
    const handedness = lastResult?.handedness || lastResult?.handednesses || [];

    const hands = rawLandmarks.map((landmarks, index) => {
      const screen = landmarks.map((point) =>
        mapNormalizedToScreen(point.x, point.y, vw, vh, w, h)
      );
      const category = handedness[index]?.[0];
      const label = category?.categoryName || category?.displayName || `Hand ${index + 1}`;
      return {
        label,
        landmarks,
        screen,
        pinchRaw: rawPinchRatio(screen) < 0.5,
      };
    });

    drawOverlay(hands);
    onFrame(hands, { videoWidth: vw, videoHeight: vh });
  }

  raf = requestAnimationFrame(loop);

  return {
    get paused() {
      return paused;
    },
    pause() {
      if (paused || stopped) return;
      paused = true;
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
      lastVideoTime = -1;
      lastDetectAt = 0;
      emptyFrames = 0;
      lastResult = { landmarks: [], handedness: [] };
      clearOverlay();
      onFrame([], { videoWidth: 0, videoHeight: 0 });
    },
    resume() {
      if (!paused || stopped) return;
      paused = false;
      lastVideoTime = -1;
      lastDetectAt = 0;
      if (!raf) raf = requestAnimationFrame(loop);
    },
    stop() {
      stopped = true;
      paused = false;
      if (raf) cancelAnimationFrame(raf);
      raf = 0;
      try {
        landmarker.close();
      } catch (_) {
        /* noop */
      }
      clearOverlay();
    },
  };
}
