/* J.A.R.V.I.S. Booth HUD — Core Orb canvas, Web Audio API, WebSocket client. */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const TAO = Math.PI * 2;
  const TARGET_RATE = 16000;
  const BARS = 72;

  const ui = {
    canvas: $("hud"),
    statusLabel: $("statusLabel"),
    caption: $("stateCaption"),
    sub: $("stateSub"),
    label: $("boothLabel"),
    dock: $("subtitleDock"),
    questionRow: $("questionRow"),
    questionText: $("questionText"),
    answerRow: $("answerRow"),
    answerText: $("answerText"),
    hint: $("hudHint"),
    toast: $("toast"),
    connChip: $("connChip"),
    connText: $("connText"),
    clock: $("clock"),
    pttZone: $("pttZone"),
  };

  const STATE_COPY = {
    IDLE: {
      label: "SISTEM SIAGA",
      caption: "SISTEM SIAGA — TAHAN SPASI UNTUK BERTANYA",
      sub: "Tekan dan tahan tombol Spasi, lalu ajukan pertanyaan Anda",
    },
    LISTENING: {
      label: "MENDENGARKAN",
      caption: "MENDENGARKAN — SILAKAN BERBICARA",
      sub: "Lepaskan tombol Spasi untuk mengirim pertanyaan",
    },
    THINKING: {
      label: "MEMPROSES",
      caption: "MENGANALISIS PERTANYAAN",
      sub: "J.A.R.V.I.S. sedang menyiapkan jawaban",
    },
    SPEAKING: {
      label: "MENJAWAB",
      caption: "J.A.R.V.I.S. MENJAWAB",
      sub: "Ikuti jawaban melalui teks di bagian bawah layar",
    },
  };

  const PALETTES = {
    IDLE: {
      main: [0, 240, 255],
      second: [0, 120, 255],
      accent: [120, 248, 255],
      bright: [220, 253, 255],
      rate: 0.10,
      alpha: 0.45,
      glow: 0.26,
    },
    LISTENING: {
      main: [124, 255, 192],
      second: [255, 255, 255],
      accent: [200, 255, 226],
      bright: [255, 255, 255],
      rate: 0.30,
      alpha: 0.9,
      glow: 0.52,
    },
    THINKING: {
      main: [0, 240, 255],
      second: [108, 140, 255],
      accent: [160, 246, 255],
      bright: [232, 253, 255],
      rate: 3.4,
      alpha: 0.78,
      glow: 0.45,
    },
    SPEAKING: {
      main: [0, 240, 255],
      second: [255, 159, 28],
      accent: [255, 198, 125],
      bright: [255, 240, 214],
      rate: 0.42,
      alpha: 1.0,
      glow: 0.7,
    },
  };

  const clamp = (value, lo, hi) => Math.min(hi, Math.max(lo, value));
  const rgba = (color, alpha) => `rgba(${color[0]},${color[1]},${color[2]},${alpha})`;

  // ---------------------------------------------------------------------------
  // UI state
  // ---------------------------------------------------------------------------
  let state = "IDLE";
  let subtitleHideTimer = null;
  let toastTimer = null;

  function setState(next) {
    if (!STATE_COPY[next]) return;
    const changed = state !== next;
    state = next;
    if (document.body.dataset.state !== next) document.body.dataset.state = next;
    ui.statusLabel.textContent = STATE_COPY[next].label;
    ui.caption.textContent = STATE_COPY[next].caption;
    ui.sub.textContent = STATE_COPY[next].sub;
    if (!changed) return;
    if (next === "IDLE") {
      if (ui.dock.dataset.visible === "true") scheduleSubtitleHide(14000);
    } else {
      cancelSubtitleHide();
    }
  }

  function updateDock() {
    const q = ui.questionText.textContent.trim();
    const a = ui.answerText.textContent.trim();
    ui.questionRow.classList.toggle("hidden", !q);
    ui.answerRow.classList.toggle("hidden", !a);
    ui.dock.dataset.visible = q || a ? "true" : "false";
  }

  function scheduleSubtitleHide(ms = 14000) {
    clearTimeout(subtitleHideTimer);
    subtitleHideTimer = setTimeout(() => {
      subtitleHideTimer = null;
      if (state === "IDLE") {
        ui.questionText.textContent = "";
        ui.answerText.textContent = "";
        updateDock();
      }
    }, ms);
  }

  function cancelSubtitleHide() {
    clearTimeout(subtitleHideTimer);
    subtitleHideTimer = null;
  }

  function showToast(text, ms = 3400) {
    if (!text) return;
    ui.toast.textContent = text;
    ui.toast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => ui.toast.classList.remove("show"), ms);
  }

  function clearSubtitles() {
    cancelSubtitleHide();
    ui.questionText.textContent = "";
    ui.answerText.textContent = "";
    updateDock();
  }

  function updateClock() {
    try {
      ui.clock.textContent = new Date().toLocaleTimeString("id-ID", { hour12: false });
    } catch (_) {
      ui.clock.textContent = new Date().toTimeString().slice(0, 8);
    }
  }

  // ---------------------------------------------------------------------------
  // Web Audio: capture (mic) + playback (TTS) with AnalyserNodes
  // ---------------------------------------------------------------------------
  let micCtx = null;
  let micStream = null;
  let micSource = null;
  let micAnalyser = null;
  let micProc = null;
  let micGain = null;
  let micReady = false;
  let micStarting = false;
  let micSampleRate = TARGET_RATE;
  let spectrumMic = null;
  let timeMic = null;

  let captureChunks = [];
  let recording = false;
  let recordStart = 0;

  let playCtx = null;
  let speechGain = null;
  let voiceAnalyser = null;
  let spectrumVoice = null;
  let timeVoice = null;
  const activeSources = new Set();
  let playbackQueueEnd = 0;
  let audioSampleRate = 22050;
  let serverSpeakingDone = true;
  let hasAudioThisTurn = false;
  let playbackDoneSent = true;
  let playbackFallbackTimer = null;
  let displayQueue = [];
  let pendingFinalText = null;

  function makeAudioContext(preferredRate) {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) throw new Error("Web Audio API tidak tersedia");
    try {
      return preferredRate
        ? new AC({ sampleRate: preferredRate, latencyHint: "interactive" })
        : new AC({ latencyHint: "interactive" });
    } catch (_) {
      return new AC();
    }
  }

  function initPlayback() {
    if (playCtx) return;
    playCtx = makeAudioContext();
    speechGain = playCtx.createGain();
    speechGain.gain.value = 1.0;
    voiceAnalyser = playCtx.createAnalyser();
    voiceAnalyser.fftSize = 1024;
    voiceAnalyser.smoothingTimeConstant = 0.72;
    speechGain.connect(voiceAnalyser);
    voiceAnalyser.connect(playCtx.destination);
    spectrumVoice = new Uint8Array(voiceAnalyser.frequencyBinCount);
    timeVoice = new Uint8Array(voiceAnalyser.fftSize);
  }

  function primeAudioForGesture() {
    try {
      if (!playCtx) initPlayback();
      if (playCtx && playCtx.state === "suspended") playCtx.resume().catch(() => {});
      if (!micCtx) micCtx = makeAudioContext(TARGET_RATE);
      if (micCtx && micCtx.state === "suspended") micCtx.resume().catch(() => {});
    } catch (err) {
      console.warn("[Audio] Gagal menyiapkan audio:", err);
    }
  }

  async function ensureMic() {
    if (micReady) {
      if (micCtx && micCtx.state === "suspended") micCtx.resume().catch(() => {});
      return true;
    }
    if (micStarting) {
      while (micStarting) await new Promise((resolve) => setTimeout(resolve, 50));
      return micReady;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      return false;
    }
    micStarting = true;
    try {
      if (!micCtx) micCtx = makeAudioContext(TARGET_RATE);
      if (micCtx.state === "suspended") micCtx.resume().catch(() => {});
      micStream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
        video: false,
      });
      micSource = micCtx.createMediaStreamSource(micStream);
      micAnalyser = micCtx.createAnalyser();
      micAnalyser.fftSize = 1024;
      micAnalyser.smoothingTimeConstant = 0.7;
      spectrumMic = new Uint8Array(micAnalyser.frequencyBinCount);
      timeMic = new Uint8Array(micAnalyser.fftSize);
      micGain = micCtx.createGain();
      micGain.gain.value = 0; // avoid monitoring feedback
      micProc = micCtx.createScriptProcessor(1024, 1, 1);
      micProc.onaudioprocess = (event) => {
        if (!recording) return;
        const input = event.inputBuffer.getChannelData(0);
        captureChunks.push(new Float32Array(input));
      };
      micSource.connect(micAnalyser);
      micSource.connect(micProc);
      micProc.connect(micGain);
      micGain.connect(micCtx.destination);
      micSampleRate = micCtx.sampleRate;
      micReady = true;
      return true;
    } catch (err) {
      console.warn("[Mic] Gagal mengakses mikrofon:", err);
      return false;
    } finally {
      micStarting = false;
    }
  }

  function prewarmMicIfGranted() {
    if (!navigator.permissions || !navigator.permissions.query) return;
    navigator.permissions
      .query({ name: "microphone" })
      .then((status) => {
        if (status.state === "granted") {
          primeAudioForGesture();
          ensureMic();
        }
      })
      .catch(() => {});
  }

  function resampleFloat32(data, fromRate, toRate) {
    if (fromRate === toRate) return data;
    const ratio = fromRate / toRate;
    const outLen = Math.max(1, Math.round(data.length / ratio));
    const out = new Float32Array(outLen);
    for (let i = 0; i < outLen; i++) {
      const pos = i * ratio;
      const idx = Math.floor(pos);
      const frac = pos - idx;
      const a = data[idx] || 0;
      const b = data[Math.min(idx + 1, data.length - 1)] || 0;
      out[i] = a + (b - a) * frac;
    }
    return out;
  }

  function floatToInt16(samples) {
    const out = new Int16Array(samples.length);
    for (let i = 0; i < samples.length; i++) {
      let s = samples[i];
      if (s > 1) s = 1;
      else if (s < -1) s = -1;
      out[i] = s < 0 ? Math.round(s * 32768) : Math.round(s * 32767);
    }
    return out;
  }

  function resetTextSync() {
    for (const item of displayQueue) {
      if (item.timer) clearTimeout(item.timer);
    }
    displayQueue = [];
    pendingFinalText = null;
  }

  function flushDisplayQueue() {
    let changed = false;
    while (displayQueue.length && displayQueue[0].ready) {
      const item = displayQueue.shift();
      if (item.timer) {
        clearTimeout(item.timer);
        item.timer = null;
      }
      ui.answerText.textContent += item.text;
      changed = true;
    }
    if (changed) updateDock();
    if (!displayQueue.length && pendingFinalText !== null) {
      const finalText = pendingFinalText;
      pendingFinalText = null;
      ui.answerText.textContent = finalText;
      updateDock();
    }
  }

  function finalizeTextSync() {
    if (pendingFinalText !== null) {
      for (const item of displayQueue) {
        if (item.timer) clearTimeout(item.timer);
      }
      displayQueue = [];
      const finalText = pendingFinalText;
      pendingFinalText = null;
      ui.answerText.textContent = finalText;
      updateDock();
      return;
    }
    if (!displayQueue.length) return;
    let changed = false;
    for (const item of displayQueue) {
      if (item.timer) clearTimeout(item.timer);
      ui.answerText.textContent += item.text;
      changed = true;
    }
    displayQueue = [];
    if (changed) updateDock();
  }

  function queueSyncedTextForAudio(startAt) {
    const item = displayQueue.find(
      (entry) => entry.needsAudio && !entry.ready && entry.timer === null
    );
    if (!item || !playCtx) return;
    const delayMs = Math.max(0, (startAt - playCtx.currentTime) * 1000);
    item.timer = setTimeout(() => {
      item.timer = null;
      item.ready = true;
      flushDisplayQueue();
    }, delayMs);
  }

  function resetTurnPlayback() {
    serverSpeakingDone = false;
    hasAudioThisTurn = false;
    playbackDoneSent = false;
    playbackQueueEnd = 0;
    clearTimeout(playbackFallbackTimer);
    playbackFallbackTimer = null;
    resetTextSync();
  }

  function stopPlayback() {
    for (const source of activeSources) {
      try {
        source.onended = null;
        source.stop();
      } catch (_) {
        /* already ended */
      }
    }
    activeSources.clear();
    playbackQueueEnd = 0;
    resetTextSync();
  }

  function schedulePcm(arrayBuffer) {
    if (!(arrayBuffer instanceof ArrayBuffer) || arrayBuffer.byteLength < 2) return;
    if (!playCtx) initPlayback();
    if (playCtx.state === "suspended") playCtx.resume().catch(() => {});
    const pcm = new Int16Array(arrayBuffer);
    const samples = new Float32Array(pcm.length);
    for (let i = 0; i < pcm.length; i++) samples[i] = pcm[i] / 32768;
    let buffer;
    try {
      buffer = playCtx.createBuffer(1, samples.length, audioSampleRate);
    } catch (_) {
      buffer = playCtx.createBuffer(1, samples.length, playCtx.sampleRate);
    }
    buffer.copyToChannel(samples, 0);
    const source = playCtx.createBufferSource();
    source.buffer = buffer;
    source.connect(speechGain);
    const now = playCtx.currentTime;
    if (playbackQueueEnd < now + 0.04) playbackQueueEnd = now + 0.04;
    const startAt = playbackQueueEnd;
    source.start(startAt);
    playbackQueueEnd += buffer.duration;
    activeSources.add(source);
    source.onended = () => activeSources.delete(source);
    hasAudioThisTurn = true;
    if (state !== "SPEAKING") setState("SPEAKING");
    queueSyncedTextForAudio(startAt);
  }

  function onSpeakingEnd() {
    serverSpeakingDone = true;
    if (!hasAudioThisTurn) {
      finishPlayback(true);
      return;
    }
    const now = playCtx ? playCtx.currentTime : 0;
    const remainingMs = Math.max(0, (playbackQueueEnd - now) * 1000) + 1000;
    clearTimeout(playbackFallbackTimer);
    playbackFallbackTimer = setTimeout(() => finishPlayback(true), remainingMs);
  }

  function finishPlayback(sendAck) {
    if (playbackDoneSent) return;
    playbackDoneSent = true;
    clearTimeout(playbackFallbackTimer);
    playbackFallbackTimer = null;
    finalizeTextSync();
    if (state === "SPEAKING" || state === "THINKING") setState("IDLE");
    if (sendAck) sendJSON({ type: "playback_done" });
    scheduleSubtitleHide(14000);
  }

  // ---------------------------------------------------------------------------
  // WebSocket protocol
  // ---------------------------------------------------------------------------
  let ws = null;
  let reconnectTimer = null;
  let everConnected = false;
  let pttHeld = false;
  let pointerHeld = false;
  let pttPending = false;

  function setConnection(mode) {
    const copy = {
      connected: "TERHUBUNG LOKAL",
      connecting: "MENYAMBUNG LOKAL",
      offline: "KONEKSI TERPUTUS",
    };
    ui.connChip.dataset.mode = mode;
    ui.connText.textContent = copy[mode] || copy.connecting;
  }

  function sendJSON(payload) {
    if (!ws || ws.readyState !== WebSocket.OPEN) return false;
    try {
      ws.send(JSON.stringify(payload));
      return true;
    } catch (_) {
      return false;
    }
  }

  function handleDisconnect() {
    recording = false;
    captureChunks = [];
    pttHeld = false;
    pointerHeld = false;
    serverSpeakingDone = true;
    playbackDoneSent = true;
    clearTimeout(playbackFallbackTimer);
    playbackFallbackTimer = null;
    stopPlayback();
    if (state !== "IDLE") setState("IDLE");
    if (everConnected) showToast("KONEKSI LOKAL TERPUTUS — MENYAMBUNG ULANG...", 2600);
  }

  function connectWS() {
    clearTimeout(reconnectTimer);
    setConnection("connecting");
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    let socket;
    try {
      socket = new WebSocket(`${proto}//${location.host}/ws`);
    } catch (_) {
      setConnection("offline");
      reconnectTimer = setTimeout(connectWS, 1500);
      return;
    }
    ws = socket;
    socket.binaryType = "arraybuffer";
    socket.onopen = () => {
      if (socket !== ws) return;
      everConnected = true;
      setConnection("connected");
    };
    socket.onmessage = (event) => {
      if (socket !== ws) return;
      handleSocketMessage(event);
    };
    socket.onclose = () => {
      if (socket !== ws) return;
      setConnection("offline");
      handleDisconnect();
      reconnectTimer = setTimeout(connectWS, 1500);
    };
    socket.onerror = () => {
      try {
        socket.close();
      } catch (_) {
        /* noop */
      }
    };
  }

  function handleSocketMessage(event) {
    const data = event.data;
    if (typeof data !== "string") {
      schedulePcm(data);
      return;
    }
    let message;
    try {
      message = JSON.parse(data);
    } catch (_) {
      return;
    }
    switch (message.type) {
      case "config":
        if (message.booth_name) {
          ui.label.textContent = String(message.booth_name).toUpperCase();
        }
        if (message.idle_caption) {
          STATE_COPY.IDLE.caption = message.idle_caption;
          if (state === "IDLE") ui.caption.textContent = message.idle_caption;
        }
        break;
      case "state":
        applyServerState(message.state);
        break;
      case "transcript":
        ui.questionText.textContent = message.text || "";
        ui.answerText.textContent = "";
        updateDock();
        break;
      case "assistant_delta":
        displayQueue.push({
          text: message.text || "",
          needsAudio: Boolean(message.sync_audio),
          ready: !message.sync_audio,
          timer: null,
        });
        flushDisplayQueue();
        break;
      case "assistant_final":
        if (message.text) {
          pendingFinalText = message.text;
          flushDisplayQueue();
        }
        break;
      case "audio_format":
        audioSampleRate = Number(message.sample_rate) || 22050;
        break;
      case "speaking_end":
        onSpeakingEnd();
        break;
      case "notice":
        showToast(message.message || "");
        if (state === "LISTENING") {
          // Server menolak ptt_start (mis. giliran lain masih diproses): jangan stuck.
          recording = false;
          captureChunks = [];
          serverSpeakingDone = true;
          playbackDoneSent = true;
          setState("IDLE");
        }
        break;
      case "error":
        showToast(message.message || "Terjadi kendala pada sistem.");
        break;
      default:
        break;
    }
  }

  function applyServerState(next) {
    if (!STATE_COPY[next]) return;
    if (next === "IDLE") {
      if (!playbackDoneSent && (state === "SPEAKING" || state === "THINKING")) {
        playbackDoneSent = true;
        clearTimeout(playbackFallbackTimer);
        playbackFallbackTimer = null;
        stopPlayback();
        scheduleSubtitleHide(14000);
      }
      if (state !== "IDLE") setState("IDLE");
      return;
    }
    setState(next);
  }

  // ---------------------------------------------------------------------------
  // Push-to-talk
  // ---------------------------------------------------------------------------
  async function startPTT() {
    if (state !== "IDLE" || pttPending) return;
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      showToast("KONEKSI TERPUTUS — MENUNGGU SERVER LOKAL");
      return;
    }
    pttPending = true;
    try {
      primeAudioForGesture();
      const ok = await ensureMic();
      if (!ok) {
        showToast("MIKROFON TIDAK DAPAT DIAKSES — PERIKSA IZIN MIKROFON");
        return;
      }
      if (!pttHeld || state !== "IDLE") return;
      if (!ws || ws.readyState !== WebSocket.OPEN) return;
      clearSubtitles();
      resetTurnPlayback();
      captureChunks = [];
      recording = true;
      recordStart = performance.now();
      if (!sendJSON({ type: "ptt_start" })) {
        recording = false;
        return;
      }
      setState("LISTENING");
    } finally {
      pttPending = false;
    }
  }

  function stopPTT() {
    if (!recording || state !== "LISTENING") return;
    recording = false;
    const elapsed = (performance.now() - recordStart) / 1000;
    const chunks = captureChunks;
    captureChunks = [];
    let total = 0;
    for (const chunk of chunks) total += chunk.length;
    if (elapsed < 0.25 || total < 2000) {
      sendJSON({ type: "ptt_cancel" });
      serverSpeakingDone = true;
      playbackDoneSent = true;
      setState("IDLE");
      showToast("TAHAN TOMBOL SPASI SAAT BERBICARA");
      return;
    }
    let samples = new Float32Array(total);
    let offset = 0;
    for (const chunk of chunks) {
      samples.set(chunk, offset);
      offset += chunk.length;
    }
    if (micSampleRate !== TARGET_RATE) {
      samples = resampleFloat32(samples, micSampleRate, TARGET_RATE);
    }
    const pcm16 = floatToInt16(samples);
    ui.answerText.textContent = "";
    updateDock();
    setState("THINKING");
    const bytes = new Uint8Array(pcm16.buffer, pcm16.byteOffset, pcm16.byteLength);
    const CHUNK_SIZE = 8192;
    for (let i = 0; i < bytes.length; i += CHUNK_SIZE) {
      if (!ws || ws.readyState !== WebSocket.OPEN) break;
      ws.send(bytes.slice(i, i + CHUNK_SIZE));
    }
    if (!sendJSON({ type: "ptt_stop" })) {
      setState("IDLE");
      showToast("KONEKSI TERPUTUS — PERTANYAAN TIDAK TERKIRIM");
    }
  }

  function cancelListening() {
    if (!recording && state !== "LISTENING") return;
    recording = false;
    captureChunks = [];
    sendJSON({ type: "ptt_cancel" });
    serverSpeakingDone = true;
    playbackDoneSent = true;
    setState("IDLE");
  }

  document.addEventListener("keydown", (event) => {
    if (event.code !== "Space" && event.key !== " ") return;
    const target = event.target;
    if (target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA")) return;
    event.preventDefault();
    if (event.repeat) return;
    pttHeld = true;
    primeAudioForGesture();
    startPTT();
  });

  document.addEventListener("keyup", (event) => {
    if (event.code !== "Space" && event.key !== " ") return;
    event.preventDefault();
    pttHeld = false;
    stopPTT();
  });

  ui.pttZone.addEventListener("pointerdown", (event) => {
    if (event.pointerType === "mouse" && event.button !== 0) return;
    event.preventDefault();
    pointerHeld = true;
    pttHeld = true;
    try {
      ui.pttZone.setPointerCapture(event.pointerId);
    } catch (_) {
      /* noop */
    }
    primeAudioForGesture();
    startPTT();
  });

  const endPointer = (event) => {
    if (!pointerHeld) return;
    pointerHeld = false;
    pttHeld = false;
    event.preventDefault();
    stopPTT();
  };
  ui.pttZone.addEventListener("pointerup", endPointer);
  ui.pttZone.addEventListener("pointercancel", endPointer);
  ui.pttZone.addEventListener("lostpointercapture", () => {
    if (!pointerHeld) return;
    pointerHeld = false;
    pttHeld = false;
    stopPTT();
  });
  ui.pttZone.addEventListener("contextmenu", (event) => event.preventDefault());

  window.addEventListener("blur", () => {
    pttHeld = false;
    pointerHeld = false;
    if (state === "LISTENING" || recording) cancelListening();
  });
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && (state === "LISTENING" || recording)) cancelListening();
  });

  // ---------------------------------------------------------------------------
  // Canvas HUD renderer
  // ---------------------------------------------------------------------------
  const canvas = ui.canvas;
  const ctx = canvas.getContext("2d", { alpha: false });
  const view = { w: 0, h: 0, dpr: 1 };
  let energy = 0;
  let energySlow = 0;
  const energyBars = new Float32Array(BARS);

  const stars = Array.from({ length: 90 }, () => ({
    x: Math.random(),
    y: Math.random(),
    z: 0.25 + Math.random() * 0.75,
    phase: Math.random() * TAO,
    size: 0.5 + Math.random() * 1.4,
    vx: (Math.random() - 0.5) * 0.008,
    vy: -0.0015 - Math.random() * 0.0035,
  }));

  function resizeCanvas() {
    view.dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    view.w = window.innerWidth;
    view.h = window.innerHeight;
    canvas.width = Math.max(1, Math.floor(view.w * view.dpr));
    canvas.height = Math.max(1, Math.floor(view.h * view.dpr));
    canvas.style.width = `${view.w}px`;
    canvas.style.height = `${view.h}px`;
    ctx.setTransform(view.dpr, 0, 0, view.dpr, 0, 0);
  }

  function measureAnalyser(analyser, freq, time) {
    analyser.getByteFrequencyData(freq);
    analyser.getByteTimeDomainData(time);
    const bins = Math.min(freq.length, 140);
    let sum = 0;
    let weight = 0;
    for (let i = 1; i < bins; i++) {
      const w = 1 - i / bins;
      sum += (freq[i] / 255) * w;
      weight += w;
    }
    const freqAvg = weight ? sum / weight : 0;
    let timeSum = 0;
    for (let i = 0; i < time.length; i++) {
      const v = (time[i] - 128) / 128;
      timeSum += v * v;
    }
    const rms = Math.sqrt(timeSum / time.length);
    const freqCeil = Math.min(freq.length - 1, 160);
    for (let b = 0; b < BARS; b++) {
      const bin = Math.min(
        freq.length - 1,
        1 + Math.floor(Math.pow(b / BARS, 1.45) * freqCeil)
      );
      energyBars[b] = freq[bin] / 255;
    }
    return clamp(freqAvg * 1.9 + rms * 3.2, 0, 1);
  }

  function strokeArc(base, radiusFactor, start, length, lineWidth, color, alpha) {
    ctx.beginPath();
    ctx.arc(0, 0, base * radiusFactor, start, start + length);
    ctx.strokeStyle = rgba(color, alpha);
    ctx.lineWidth = lineWidth;
    ctx.lineCap = "round";
    ctx.stroke();
    ctx.lineCap = "butt";
  }

  function drawSegmentedRing(base, radiusFactor, start, fractions, gap, lineWidth, color, alpha) {
    let cursor = start;
    for (const fraction of fractions) {
      const length = fraction * TAO;
      strokeArc(base, radiusFactor, cursor, length, lineWidth, color, alpha);
      cursor += length + gap;
    }
  }

  function drawSpectrumBars(base, t, pal, currentState) {
    const radius = base * 0.98;
    for (let i = 0; i < BARS; i++) {
      const angle =
        (i / BARS) * TAO -
        Math.PI / 2 +
        (currentState === "THINKING" ? -t * 1.9 : t * 0.12);
      const value = energyBars[i] || 0;
      let length;
      let alpha;
      let color;
      if (currentState === "LISTENING") {
        length = base * (0.035 + Math.pow(value, 0.8) * 0.34);
        alpha = 0.35 + value * 0.6;
        color = i % 2 === 0 ? pal.main : pal.bright;
      } else if (currentState === "SPEAKING") {
        length = base * (0.04 + Math.pow(value, 0.85) * 0.36);
        alpha = 0.3 + value * 0.65;
        color = i % 3 === 0 ? pal.second : pal.main;
      } else if (currentState === "THINKING") {
        length = base * (0.03 + value * 0.16);
        alpha = 0.28 + value * 0.4;
        color = pal.main;
      } else {
        length = base * (0.018 + value * 0.06);
        alpha = 0.28;
        color = pal.main;
      }
      const cosA = Math.cos(angle);
      const sinA = Math.sin(angle);
      ctx.beginPath();
      ctx.moveTo(cosA * radius, sinA * radius);
      ctx.lineTo(cosA * (radius + length), sinA * (radius + length));
      ctx.strokeStyle = rgba(color, alpha * pal.alpha);
      ctx.lineWidth = Math.max(1.2, base * 0.012);
      ctx.lineCap = "round";
      ctx.stroke();
    }
    ctx.lineCap = "butt";
  }

  function renderFrame(now, dt) {
    const t = now / 1000;
    const w = view.w;
    const h = view.h;
    const cx = w / 2;
    const cy = h * 0.4;
    const base = Math.min(w, h) * 0.135;
    const pal = PALETTES[state] || PALETTES.IDLE;
    const e = energy;
    const eSlow = energySlow;

    ctx.fillStyle = "#050811";
    ctx.fillRect(0, 0, w, h);

    // ambient center glow
    const bg = ctx.createRadialGradient(cx, cy, base * 0.2, cx, cy, Math.min(w, h) * 0.64);
    bg.addColorStop(0, rgba(pal.main, 0.1 + e * 0.12));
    bg.addColorStop(0.45, rgba(pal.second, 0.045 + e * 0.03));
    bg.addColorStop(1, "rgba(5,8,17,0)");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);

    // drifting starfield
    for (const star of stars) {
      star.x += star.vx * dt;
      star.y += star.vy * dt;
      if (star.x < -0.02) star.x = 1.02;
      if (star.x > 1.02) star.x = -0.02;
      if (star.y < -0.02) star.y = 1.02;
      if (star.y > 1.02) star.y = -0.02;
      const twinkle = 0.5 + 0.5 * Math.sin(t * (0.4 + star.z) + star.phase);
      ctx.fillStyle = rgba(pal.bright, 0.08 + twinkle * 0.24 * star.z);
      ctx.beginPath();
      ctx.arc(star.x * w, star.y * h, star.size, 0, TAO);
      ctx.fill();
    }

    ctx.save();
    ctx.translate(cx, cy);
    ctx.globalCompositeOperation = "lighter";

    const rot = t * pal.rate;

    // outer calibration ring
    const outerR = base * 1.72 + e * base * 0.06;
    ctx.strokeStyle = rgba(pal.main, pal.alpha * 0.22);
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(0, 0, outerR, 0, TAO);
    ctx.stroke();

    ctx.setLineDash([base * 0.04, base * 0.06]);
    ctx.strokeStyle = rgba(pal.main, pal.alpha * 0.16);
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(0, 0, outerR - base * 0.1, 0, TAO);
    ctx.stroke();
    ctx.setLineDash([]);

    // rotating tick marks
    const tickCount = 96;
    for (let i = 0; i < tickCount; i++) {
      const angle = (i / tickCount) * TAO + rot * 0.22;
      const major = i % 8 === 0;
      const inner = outerR + base * 0.025;
      const len = major ? base * 0.085 : base * 0.034;
      const cosA = Math.cos(angle);
      const sinA = Math.sin(angle);
      ctx.beginPath();
      ctx.moveTo(cosA * inner, sinA * inner);
      ctx.lineTo(cosA * (inner + len), sinA * (inner + len));
      ctx.strokeStyle = rgba(pal.main, pal.alpha * (major ? 0.6 : 0.24));
      ctx.lineWidth = major ? 1.8 : 1;
      ctx.stroke();
    }

    // rotating segmented HUD rings
    drawSegmentedRing(
      base,
      1.58,
      rot * 0.9,
      [0.2, 0.12, 0.07],
      0.24,
      2.2,
      pal.main,
      pal.alpha * 0.58
    );
    const secondColor = state === "SPEAKING" ? pal.second : pal.second;
    drawSegmentedRing(
      base,
      1.43,
      -rot * 1.25 + 1.1,
      [0.16, 0.09],
      0.5,
      2.6,
      secondColor,
      pal.alpha * 0.62
    );

    // THINKING loading arcs
    if (state === "THINKING") {
      const fast = t * 4.6;
      strokeArc(base, 1.26, fast, 0.9, 2.6, pal.bright, 0.85);
      strokeArc(base, 1.26, fast + 2.1, 0.45, 2.1, pal.main, 0.7);
      strokeArc(base, 1.26, fast + 4.2, 0.22, 2.1, pal.second, 0.8);
      strokeArc(base, 0.88, -t * 6.0, 0.7, 1.9, pal.main, 0.65);
    }

    // SPEAKING expanding ripples
    if (state === "SPEAKING") {
      for (let k = 0; k < 3; k++) {
        const phase = (t * 0.7 + k / 3) % 1;
        const rippleR = base * (0.78 + phase * 1.05 + e * 0.25);
        ctx.beginPath();
        ctx.arc(0, 0, rippleR, 0, TAO);
        ctx.strokeStyle = rgba(pal.second, (1 - phase) * pal.alpha * (0.22 + e * 0.35));
        ctx.lineWidth = 1.5;
        ctx.stroke();
      }
    }

    drawSpectrumBars(base, t, pal, state);

    // audio-reactive pulse ring
    const pulseR = base * (0.74 + e * 0.42 + eSlow * 0.1);
    ctx.beginPath();
    ctx.arc(0, 0, pulseR, 0, TAO);
    ctx.strokeStyle = rgba(pal.main, pal.alpha * (0.22 + e * 0.6));
    ctx.lineWidth = 1.6;
    ctx.stroke();

    // core glow
    const glowR = base * (1.08 + e * 0.38);
    const coreGlow = ctx.createRadialGradient(0, 0, 0, 0, 0, glowR);
    coreGlow.addColorStop(0, rgba(pal.bright, pal.glow * (0.65 + e * 0.45)));
    coreGlow.addColorStop(0.32, rgba(pal.main, pal.glow * (0.5 + e * 0.4)));
    coreGlow.addColorStop(0.68, rgba(pal.second, pal.glow * 0.22));
    coreGlow.addColorStop(1, rgba(pal.main, 0));
    ctx.fillStyle = coreGlow;
    ctx.beginPath();
    ctx.arc(0, 0, glowR, 0, TAO);
    ctx.fill();

    // core disc
    const coreR = base * (0.4 + e * 0.13 + eSlow * 0.04);
    const disc = ctx.createRadialGradient(0, 0, 0, 0, 0, coreR);
    disc.addColorStop(0, rgba(pal.bright, 0.95));
    disc.addColorStop(0.5, rgba(pal.main, 0.78));
    disc.addColorStop(1, rgba(pal.second, 0.32));
    ctx.fillStyle = disc;
    ctx.beginPath();
    ctx.arc(0, 0, coreR, 0, TAO);
    ctx.fill();

    ctx.strokeStyle = rgba(pal.bright, 0.75);
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.arc(0, 0, coreR + base * 0.03, 0, TAO);
    ctx.stroke();

    ctx.fillStyle = "rgba(255,255,255,0.88)";
    ctx.beginPath();
    ctx.arc(0, 0, Math.max(1.5, base * 0.035), 0, TAO);
    ctx.fill();

    if (state === "THINKING") {
      const sweep = t * 5.2;
      ctx.strokeStyle = rgba(pal.main, 0.55);
      ctx.lineWidth = 1.4;
      ctx.beginPath();
      ctx.moveTo(Math.cos(sweep) * base * 0.82, Math.sin(sweep) * base * 0.82);
      ctx.lineTo(Math.cos(sweep) * base * 1.68, Math.sin(sweep) * base * 1.68);
      ctx.stroke();
      for (let k = 0; k < 3; k++) {
        const angle = sweep + (k * TAO) / 3;
        ctx.fillStyle = rgba(pal.bright, 0.85);
        ctx.beginPath();
        ctx.arc(
          Math.cos(angle) * base * 1.43,
          Math.sin(angle) * base * 1.43,
          Math.max(2, base * 0.028),
          0,
          TAO
        );
        ctx.fill();
      }
    }

    if (state === "LISTENING") {
      for (let k = 0; k < 2; k++) {
        const angle = -t * 1.1 + k * Math.PI;
        ctx.fillStyle = rgba(pal.bright, 0.72);
        ctx.beginPath();
        ctx.arc(
          Math.cos(angle) * base * 1.72,
          Math.sin(angle) * base * 1.72,
          Math.max(2, base * 0.022),
          0,
          TAO
        );
        ctx.fill();
      }
    }

    ctx.globalCompositeOperation = "source-over";
    ctx.restore();
  }

  let lastFrame = performance.now();

  function frame(now) {
    const dt = Math.min(0.05, Math.max(0.001, (now - lastFrame) / 1000));
    lastFrame = now;
    const t = now / 1000;

    let target = 0;
    if (state === "LISTENING" && micAnalyser && spectrumMic && timeMic) {
      target = measureAnalyser(micAnalyser, spectrumMic, timeMic);
    } else if (state === "SPEAKING" && voiceAnalyser && spectrumVoice && timeVoice) {
      target = measureAnalyser(voiceAnalyser, spectrumVoice, timeVoice);
      if (!hasAudioThisTurn) target *= 0.2;
    } else if (state === "THINKING") {
      target = 0.2 + 0.1 * (0.5 + 0.5 * Math.sin(t * 4.4)) + 0.05 * Math.sin(t * 7.7);
      for (let b = 0; b < BARS; b++) {
        energyBars[b] = 0.08 + 0.16 * Math.abs(Math.sin(b * 0.32 - t * 4.2));
      }
    } else {
      target = 0.05 + 0.025 * Math.sin(t * 1.3);
      for (let b = 0; b < BARS; b++) {
        energyBars[b] = 0.06 + 0.05 * (0.5 + 0.5 * Math.sin(b * 0.35 + t * 1.4));
      }
    }

    const rate = target > energy ? 10 : 3.5;
    energy += (target - energy) * (1 - Math.exp(-rate * dt));
    energy = clamp(energy, 0, 1);
    energySlow += (energy - energySlow) * (1 - Math.exp(-2 * dt));

    renderFrame(now, dt);

    if (
      state === "SPEAKING" &&
      serverSpeakingDone &&
      hasAudioThisTurn &&
      playCtx &&
      playCtx.state === "running" &&
      playCtx.currentTime >= playbackQueueEnd - 0.03
    ) {
      finishPlayback(true);
    }

    requestAnimationFrame(frame);
  }

  // ---------------------------------------------------------------------------
  // Boot
  // ---------------------------------------------------------------------------
  function boot() {
    resizeCanvas();
    window.addEventListener("resize", resizeCanvas);
    updateClock();
    setInterval(updateClock, 1000);
    setState("IDLE");
    updateDock();
    connectWS();
    prewarmMicIfGranted();
    lastFrame = performance.now();
    requestAnimationFrame(frame);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }

  // Read-only diagnostic hook for kiosk verification scripts.
  window.__jarvis = {
    get state() {
      return state;
    },
    get connected() {
      return ws ? ws.readyState === WebSocket.OPEN : false;
    },
    get micReady() {
      return micReady;
    },
    get hasAudio() {
      return hasAudioThisTurn;
    },
  };
})();
