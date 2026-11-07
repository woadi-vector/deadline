/**
 * Locally generated telephone sounds (Web Audio). No LiveKit, no Deepgram, no files.
 *
 * Browsers only allow an AudioContext to start from a user gesture, so ensureContext()
 * must be called inside a click handler. Everything here plays through that context.
 *
 *  - Test sound: North American dial tone (350 + 440 Hz), 1.2 s.
 *  - Ringback:   North American ringback (440 + 480 Hz), 2 s on / 4 s off.
 *
 * outputLevel() reports what this context is actually sending to its destination
 * (measured after the gain stage). That proves the tone was generated and handed to
 * the output device; only the listener can confirm it was audible.
 */

type SinkContext = AudioContext & { setSinkId?: (id: string) => Promise<void>; sinkId?: string };

let ctx: SinkContext | null = null;
let master: GainNode | null = null;
let meter: AnalyserNode | null = null;
let ringTimer: number | null = null;
let ringing = false;

export function ensureContext(): SinkContext {
  if (!ctx) {
    ctx = new AudioContext() as SinkContext;
    master = ctx.createGain();
    master.gain.value = 0.9;
    meter = ctx.createAnalyser();
    meter.fftSize = 1024;
    master.connect(meter);
    meter.connect(ctx.destination);
  }
  if (ctx.state === "suspended") void ctx.resume();
  return ctx;
}

export function contextState(): string {
  return ctx ? ctx.state : "not created";
}

/** RMS (0..1) of what the local tone graph is sending to the output right now. */
export function outputLevel(): number {
  if (!meter) return 0;
  const buf = new Float32Array(meter.fftSize);
  meter.getFloatTimeDomainData(buf);
  let s = 0;
  for (const v of buf) s += v * v;
  return Math.sqrt(s / buf.length);
}

function burst(freqs: number[], seconds: number, level = 0.18) {
  const c = ensureContext();
  if (!master) return;
  const t0 = c.currentTime + 0.02;
  const env = c.createGain();
  env.gain.setValueAtTime(0, t0);
  env.gain.linearRampToValueAtTime(level, t0 + 0.02);
  env.gain.setValueAtTime(level, t0 + seconds - 0.03);
  env.gain.linearRampToValueAtTime(0, t0 + seconds);
  env.connect(master);
  for (const f of freqs) {
    const o = c.createOscillator();
    o.type = "sine";
    o.frequency.value = f;
    o.connect(env);
    o.start(t0);
    o.stop(t0 + seconds + 0.05);
  }
}

/** Short dial tone. Call from a click. */
export function playTestTone(): void {
  burst([350, 440], 1.2);
}

/** Ringback cadence until stopRinging(). The context must already be unlocked by a click. */
export function startRinging(): void {
  if (ringing || !ctx) return;
  ringing = true;
  const ring = () => burst([440, 480], 2.0, 0.12);
  ring();
  ringTimer = window.setInterval(ring, 6000);
}

export function stopRinging(): void {
  ringing = false;
  if (ringTimer !== null) {
    window.clearInterval(ringTimer);
    ringTimer = null;
  }
}

export function isRinging(): boolean {
  return ringing;
}

/** Route local tones to a chosen output device where the browser supports it. */
export async function setToneSink(deviceId: string): Promise<boolean> {
  const c = ensureContext();
  if (typeof c.setSinkId !== "function") return false;
  await c.setSinkId(deviceId === "default" ? "" : deviceId);
  return true;
}

/**
 * Level meter for any audio track (your mic, or a received track). It taps the track's
 * MediaStream and is NOT connected to the destination: it measures signal, not what you
 * heard, and tapping your own mic never plays it back to you.
 */
export function trackLevelMeter(track: MediaStreamTrack): () => number {
  return remoteLevelMeter(track);
}

/** Level meter for a received remote track (see trackLevelMeter). */
export function remoteLevelMeter(track: MediaStreamTrack): () => number {
  const c = ensureContext();
  const src = c.createMediaStreamSource(new MediaStream([track]));
  const an = c.createAnalyser();
  an.fftSize = 1024;
  src.connect(an);
  const buf = new Float32Array(an.fftSize);
  return () => {
    an.getFloatTimeDomainData(buf);
    let s = 0;
    for (const v of buf) s += v * v;
    return Math.sqrt(s / buf.length);
  };
}
