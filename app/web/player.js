'use strict';
/* Audio data and playback. No interface code here. */

const SAMPLE_RATE = 24000;
const PEAK_STEP = 240; // one waveform peak every 10 ms

/** WAV file (16-bit mono) around the given samples. */
function wavBlob(int16, rate = SAMPLE_RATE) {
  const head = new DataView(new ArrayBuffer(44));
  const text = (at, s) => { for (let i = 0; i < s.length; i++) head.setUint8(at + i, s.charCodeAt(i)); };
  const bytes = int16.length * 2;
  text(0, 'RIFF'); head.setUint32(4, 36 + bytes, true); text(8, 'WAVEfmt ');
  head.setUint32(16, 16, true); head.setUint16(20, 1, true); head.setUint16(22, 1, true);
  head.setUint32(24, rate, true); head.setUint32(28, rate * 2, true);
  head.setUint16(32, 2, true); head.setUint16(34, 16, true);
  text(36, 'data'); head.setUint32(40, bytes, true);
  return new Blob([head, int16], { type: 'audio/wav' });
}

function floatToInt16(float) {
  const out = new Int16Array(float.length);
  for (let i = 0; i < out.length; i++) out[i] = Math.max(-1, Math.min(1, float[i])) * 32767;
  return out;
}

function base64ToInt16(b64) {
  const raw = atob(b64), bytes = new Uint8Array(raw.length & ~1);
  for (let i = 0; i < bytes.length; i++) bytes[i] = raw.charCodeAt(i);
  return new Int16Array(bytes.buffer);
}

function bytesToBase64(bytes) {
  let raw = '';
  for (let i = 0; i < bytes.length; i += 32768) raw += String.fromCharCode.apply(null, bytes.subarray(i, i + 32768));
  return btoa(raw);
}

/** One generated clip: samples, waveform peaks and word timings. Grows while it streams. */
class Clip {
  constructor(info) {
    Object.assign(this, info);
    this.rate = SAMPLE_RATE;
    this.data = new Int16Array(SAMPLE_RATE * 8);
    this.length = 0;
    this.peaks = [];
    this.loudest = 0;
    this.done = false;
    this.partial = false;
    this.segments = new Map();
    this.flat = null;
  }
  get duration() { return this.length / this.rate; }
  get bytes() { return this.data.byteLength; }
  append(samples) {
    const end = this.length + samples.length;
    if (end > this.data.length) {
      const bigger = new Int16Array(Math.max(end, this.data.length * 2));
      bigger.set(this.data.subarray(0, this.length));
      this.data = bigger;
    }
    this.data.set(samples, this.length);
    // Recompute from the last unfinished 10 ms block.
    let block = Math.floor(this.length / PEAK_STEP);
    this.length = end;
    for (; block * PEAK_STEP < end; block++) {
      let top = 0;
      for (let i = block * PEAK_STEP, stop = Math.min(end, i + PEAK_STEP); i < stop; i++) {
        const v = Math.abs(this.data[i]);
        if (v > top) top = v;
      }
      this.peaks[block] = top;
      if (top > this.loudest) this.loudest = top;
    }
  }
  finish() {
    this.done = true;
    this.data = this.data.slice(0, this.length);
  }
  setMarks(segment, marks) {
    this.segments.set(segment, marks);
    this.flat = null;
  }
  get marks() {
    if (!this.flat) this.flat = [...this.segments.values()].flat().sort((a, b) => a[2] - b[2]);
    return this.flat;
  }
  /** Index of the last word that has started at time s, or -1. */
  markAt(s) {
    const marks = this.marks;
    let lo = 0, hi = marks.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (marks[mid][2] <= s) lo = mid + 1; else hi = mid; }
    return lo - 1;
  }
  wav() { return wavBlob(this.data.subarray(0, this.length), this.rate); }
}

/**
 * One player for everything heard in the result card.
 * 'stream': chunks are scheduled back to back with Web Audio while they arrive.
 * 'file': the finished clip plays from an <audio> element, which keeps the pitch at other speeds.
 */
class Player {
  constructor(onchange) {
    this.onchange = onchange;
    this.mode = 'none';
    this.clip = null;
    this.rate = 1;
    this.pieces = [];
    this.run = 0;
    this.url = null;
    this.el = new Audio();
    this.el.preservesPitch = true;
    for (const name of ['play', 'pause', 'ended', 'seeked', 'loadedmetadata'])
      this.el.addEventListener(name, () => { if (this.mode === 'file') this.onchange(); });
  }

  /** Call inside a click or key press, so that the browser allows sound later. */
  unlock() {
    if (!this.ctx) this.ctx = new AudioContext({ sampleRate: SAMPLE_RATE, latencyHint: 'playback' });
    this.ctx.resume().catch(() => {});
  }

  get playing() {
    if (this.mode === 'stream') return this.wanted;
    return this.mode === 'file' && !this.el.paused && !this.el.ended;
  }

  get position() {
    if (this.mode === 'file') return Math.min(this.el.currentTime || 0, this.clip.duration);
    if (this.mode !== 'stream') return 0;
    const now = this.ctx.currentTime - (this.ctx.outputLatency || 0);
    let at = this.pieces.length ? this.pieces[0].pos : this.cursor / this.clip.rate;
    for (const p of this.pieces) if (now >= p.start) at = p.pos + Math.min(now - p.start, p.length);
    return at;
  }

  startStream(clip) {
    this.stop();
    this.mode = 'stream';
    this.clip = clip;
    this.cursor = 0;       // next sample to schedule
    this.nextTime = 0;     // when it should sound
    this.buffering = true; // waiting for enough audio to start without gaps
    this.reserve = 0.25;   // how much is enough, in seconds
    this.wanted = true;
    this.unlock();
    this.onchange();
  }

  /** Schedule whatever has arrived since the last call. */
  pump() {
    if (this.mode !== 'stream') return;
    const { clip, ctx } = this, now = ctx.currentTime;
    if (!this.buffering && this.nextTime < now + 0.005) { // ran dry: keep more in reserve from now on
      this.buffering = true;
      this.reserve = Math.min(this.reserve * 2, 2);
    }
    const waiting = clip.length - this.cursor;
    if (this.buffering) {
      if (waiting < (clip.done ? 1 : clip.rate * this.reserve)) return;
      this.nextTime = now + 0.04;
      this.buffering = false;
    }
    if (waiting < 1) return;
    const buffer = ctx.createBuffer(1, waiting, clip.rate), out = buffer.getChannelData(0);
    for (let i = 0; i < waiting; i++) out[i] = clip.data[this.cursor + i] / 32768;
    const node = ctx.createBufferSource(), run = this.run;
    node.buffer = buffer;
    node.connect(ctx.destination);
    const piece = { node, start: this.nextTime, pos: this.cursor / clip.rate, length: waiting / clip.rate };
    node.onended = () => {
      if (run !== this.run) return;
      if (this.pieces.length > 1 && this.pieces[0] === piece) this.pieces.shift();
      this.checkEnd();
    };
    node.start(this.nextTime);
    this.pieces.push(piece);
    this.nextTime += piece.length;
    this.cursor = clip.length;
  }

  checkEnd() {
    if (this.mode === 'stream' && this.clip.done && this.cursor >= this.clip.length
      && this.ctx.currentTime >= this.nextTime - 0.02) this.toFile(this.clip.duration, false);
  }

  /** The clip is complete (clip.finish() was called). */
  endStream() {
    if (this.mode !== 'stream') return;
    if (this.rate !== 1) return this.toFile(this.position, this.playing);
    this.pump();
    this.checkEnd();
    this.onchange();
  }

  /** Hand over to the <audio> element at the given second. */
  toFile(at, play) {
    this.silence();
    this.mode = 'file';
    if (this.url) URL.revokeObjectURL(this.url);
    this.url = URL.createObjectURL(this.clip.wav());
    this.el.src = this.url;
    this.el.defaultPlaybackRate = this.el.playbackRate = this.rate;
    this.el.currentTime = at;
    if (play) this.play();
    this.onchange();
  }

  load(clip, play = false) {
    this.stop();
    this.clip = clip;
    this.toFile(0, play);
  }

  silence() {
    this.run++;
    for (const p of this.pieces) { try { p.node.stop(); } catch { /* not started */ } p.node.disconnect(); }
    this.pieces = [];
    this.wanted = false;
    if (this.ctx && this.ctx.state === 'running') this.ctx.suspend().catch(() => {});
  }

  stop() {
    this.silence();
    this.el.pause();
    if (this.url) { URL.revokeObjectURL(this.url); this.url = null; this.el.removeAttribute('src'); this.el.load(); }
    this.mode = 'none';
    this.clip = null;
  }

  play() {
    if (this.mode === 'stream') { this.wanted = true; this.ctx.resume().catch(() => {}); this.onchange(); }
    else if (this.mode === 'file') {
      if (this.el.currentTime >= this.clip.duration - 0.03) this.el.currentTime = 0;
      this.el.play().catch(() => this.onchange());
    }
  }

  pause() {
    if (this.mode === 'stream') { this.wanted = false; this.ctx.suspend().catch(() => {}); this.onchange(); }
    else this.el.pause();
  }

  toggle() { if (this.playing) this.pause(); else this.play(); }

  seek(s) {
    if (this.mode === 'none') return;
    s = Math.max(0, Math.min(s, this.clip.duration));
    if (this.mode === 'file') this.el.currentTime = s;
    else if (this.clip.done) this.toFile(s, this.playing);
    else {
      this.run++;
      for (const p of this.pieces) { p.node.stop(); p.node.disconnect(); }
      this.pieces = [];
      this.cursor = Math.floor(s * this.clip.rate);
      this.buffering = true;
      this.pump();
    }
    this.onchange();
  }

  setRate(rate) {
    this.rate = rate;
    this.el.defaultPlaybackRate = this.el.playbackRate = rate;
    if (this.mode === 'stream' && this.clip.done) this.toFile(this.position, this.playing);
  }
}

/** Draw a bar waveform. peaks are 0..loudest; span is the seconds the full width stands for. */
function drawWave(canvas, { peaks, loudest, duration, span, position, played, rest, empty }) {
  const w = canvas.clientWidth, h = canvas.clientHeight, dpr = Math.min(window.devicePixelRatio || 1, 2);
  if (!w || !h) return;
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr); canvas.height = Math.round(h * dpr);
  }
  const g = canvas.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);
  const bar = 3, step = 5, count = Math.floor((w + step - bar) / step), scale = loudest || 1;
  const perBar = (span * 100) / count; // peaks are 10 ms apart
  for (let i = 0; i < count; i++) {
    const from = Math.floor(i * perBar), to = Math.max(from + 1, Math.floor((i + 1) * perBar));
    const time = ((i + 0.5) / count) * span;
    let top = 0;
    const has = duration > 0 && time <= duration;
    if (has) for (let k = from; k < to && k < peaks.length; k++) if (peaks[k] > top) top = peaks[k];
    const size = has ? Math.max(3, Math.pow(top / scale, 0.8) * h) : 3;
    g.fillStyle = !has ? empty : time <= position ? played : rest;
    g.beginPath();
    g.roundRect(i * step, (h - size) / 2, bar, size, 1.5);
    g.fill();
  }
}
