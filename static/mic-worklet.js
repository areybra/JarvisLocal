/* Audio-thread microphone capture.
 *
 * Recording via ScriptProcessorNode happens on the page's main thread, so any
 * long main-thread task (e.g. MediaPipe hand-tracking inference) makes audio
 * blocks repeat or drop and garbles speech recognition. This worklet copies
 * input on the audio thread and only posts finished chunks to the page.
 */
const CHUNK_SIZE = 1024;

class JarvisMicProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.session = 0;
    this.recording = false;
    this.buffer = new Float32Array(CHUNK_SIZE);
    this.fill = 0;
    this.port.onmessage = (event) => {
      const message = event.data || {};
      if (message.type === "start") {
        this.session = Number(message.session) || 0;
        this.recording = true;
        this.fill = 0;
        this.buffer = new Float32Array(CHUNK_SIZE);
      } else if (message.type === "stop") {
        const session = Number(message.session);
        if (!this.recording || session !== this.session) return;
        this.flush();
        this.recording = false;
        this.port.postMessage({ type: "stopped", session: this.session });
      }
    };
  }

  flush() {
    if (this.fill <= 0) return;
    const samples = this.buffer.slice(0, this.fill);
    this.fill = 0;
    this.buffer = new Float32Array(CHUNK_SIZE);
    this.port.postMessage(
      { type: "chunk", session: this.session, samples },
      [samples.buffer]
    );
  }

  process(inputs, outputs) {
    const output = outputs[0];
    if (output) {
      for (let channel = 0; channel < output.length; channel++) {
        output[channel].fill(0);
      }
    }
    if (!this.recording) return true;
    const input = inputs[0] && inputs[0][0];
    if (!input || !input.length) return true;
    let offset = 0;
    while (offset < input.length) {
      const space = CHUNK_SIZE - this.fill;
      const take = Math.min(space, input.length - offset);
      this.buffer.set(input.subarray(offset, offset + take), this.fill);
      this.fill += take;
      offset += take;
      if (this.fill === CHUNK_SIZE) this.flush();
    }
    return true;
  }
}

registerProcessor("jarvis-mic", JarvisMicProcessor);
