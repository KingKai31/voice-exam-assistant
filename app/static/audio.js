/* Microphone capture as 16 kHz mono 16-bit PCM WAV (AudioWorklet).
 *  Mic.start()        ask for the mic, begin tapping audio; resolves true/false
 *  Mic.mark()/take()  browser-engine mode: take() = WAV of audio since mark() (null if none)
 *  Mic.vad(cb)        Wispr mode: energy VAD cuts utterances, calls cb(wavBlob)
 *  Mic.paused         true while the page is speaking, so it never records itself
 * Audio never leaves the page except to this server. */
(function () {
  const RATE = 16000, PRE = 0.3 * RATE, KEEP = 90 * RATE;
  const TAP = "class T extends AudioWorkletProcessor{process(i){const c=i[0]&&i[0][0];if(c)this.port.postMessage(c.slice(0));return true}}registerProcessor('pcm-tap',T)";
  let ctx = null, chunks = [], total = 0, base = 0, markAt = 0, frac = 0, step = 3;
  let vadCb = null, speaking = false, quiet = 0, voiced = 0, segStart = 0, floor = 0.01;

  function wav(samples) {
    const n = samples.length, b = new DataView(new ArrayBuffer(44 + n * 2));
    const s = (o, t) => { for (let i = 0; i < t.length; i++) b.setUint8(o + i, t.charCodeAt(i)); };
    s(0, "RIFF"); b.setUint32(4, 36 + n * 2, true); s(8, "WAVEfmt "); b.setUint32(16, 16, true);
    b.setUint16(20, 1, true); b.setUint16(22, 1, true); b.setUint32(24, RATE, true); b.setUint32(28, RATE * 2, true);
    b.setUint16(32, 2, true); b.setUint16(34, 16, true); s(36, "data"); b.setUint32(40, n * 2, true);
    for (let i = 0; i < n; i++) b.setInt16(44 + i * 2, samples[i], true);
    return new Blob([b], { type: "audio/wav" });
  }

  function slice(from, to) {           // samples with absolute index in [from, to)
    const out = new Int16Array(Math.max(0, to - from)); let pos = base;
    for (const c of chunks) {
      const a = Math.max(from, pos), z = Math.min(to, pos + c.length);
      if (z > a) out.set(c.subarray(a - pos, z - pos), a - from);
      pos += c.length;
    }
    return out;
  }

  function onBlock(f32) {              // resample ctx.sampleRate -> 16 kHz by averaging, store as Int16
    const out = []; let acc = 0, cnt = 0;
    for (let i = 0; i < f32.length; i++) {
      acc += f32[i]; cnt++; frac += 1;
      if (frac >= step) { frac -= step; out.push(Math.max(-1, Math.min(1, acc / cnt)) * 32767); acc = 0; cnt = 0; }
    }
    if (!out.length) return;
    const c = Int16Array.from(out); chunks.push(c); total += c.length;
    while (chunks.length > 1 && total - base > KEEP) base += chunks.shift().length;
    if (vadCb) vad(c);
  }

  function vad(c) {
    let e = 0; for (let i = 0; i < c.length; i++) e += c[i] * c[i];
    const rms = Math.sqrt(e / c.length) / 32768, now = total;
    if (Mic.paused) { speaking = false; voiced = quiet = 0; return; }
    const hot = rms > Math.max(0.02, floor * 3);
    if (!speaking) {
      if (!hot) floor = floor * 0.98 + rms * 0.02;   // track background noise only
      voiced = hot ? voiced + c.length : 0;
      if (voiced > 0.12 * RATE) { speaking = true; segStart = Math.max(0, now - voiced - PRE); quiet = 0; }
    } else {
      quiet = hot ? 0 : quiet + c.length;
      if (quiet > 0.9 * RATE || now - segStart > 30 * RATE) {
        speaking = false; voiced = 0;
        if (now - segStart - quiet > 0.3 * RATE) vadCb(wav(slice(segStart, now)));
      }
    }
  }

  const Mic = {
    paused: false,
    async start() {
      if (ctx) return true;
      try {
        if (!navigator.mediaDevices || !window.AudioWorklet) return false;
        const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
        ctx = new AudioContext(); step = ctx.sampleRate / RATE;
        await ctx.audioWorklet.addModule(URL.createObjectURL(new Blob([TAP], { type: "text/javascript" })));
        const node = new AudioWorkletNode(ctx, "pcm-tap"); node.port.onmessage = e => onBlock(e.data);
        const src = ctx.createMediaStreamSource(stream), mute = ctx.createGain(); mute.gain.value = 0;
        src.connect(node); node.connect(mute); mute.connect(ctx.destination);
        return true;
      } catch (_) { ctx = null; return false; }
    },
    get ready() { return !!ctx; },
    mark() { markAt = Math.max(0, total - PRE); },
    take() {
      if (!ctx || total - markAt < 0.2 * RATE) return null;
      return wav(slice(markAt, total));
    },
    vad(cb) { vadCb = cb; speaking = false; voiced = quiet = 0; },
  };
  window.Mic = Mic;
})();
